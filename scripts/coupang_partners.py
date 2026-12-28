"""쿠팡 파트너스 연동: CSV 수동 입력(승인 전) · Open API 수집/딥링크(승인 후) · 가이드라인 린터 · publish_pack 적용.

쿠팡 웹페이지 크롤링/스크래핑은 약관 위반이므로 구현하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import hmac
import html as html_lib
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

import requests

from schemas.product_pack import (
    ProductItem,
    ProductPack,
    ProductSource,
    is_official_affiliate_link,
    load_product_pack,
    save_product_pack,
)
from schemas.publish_pack import ChannelPost, PublishChannel, PublishPack, save_publish_pack
from scripts.config import (
    COUPANG_API_BASE,
    COUPANG_API_PREFIX,
    COUPANG_CACHE_DIR,
    COUPANG_DISCLOSURE,
    COUPANG_LINKS_PATH,
    COUPANG_PRICE_DISCLAIMER,
    INPOCK_BOARD_PATH,
    get_run_dir,
    load_config,
)

HOURLY_LIMITS = {"search": 10, "default": 100}
QUOTA_SAFETY_RATIO = 0.9  # 한도 초과 시 24시간/영구 차단되므로 90%에서 자체 중단
CACHE_TTL_SEC = 24 * 3600
PRODUCT_BLOCK_START = "<!-- coupang-products:start -->"
PRODUCT_BLOCK_END = "<!-- coupang-products:end -->"

URL_RE = re.compile(r"https?://[^\s)>\]]+")
SHORTENER_HOSTS = ("bit.ly", "tinyurl.com", "goo.gl", "t.ly", "is.gd", "cutt.ly", "me2.do")
PRICE_RE = re.compile(r"\d[\d,]*\s*원")
FAKE_REVIEW_RE = re.compile(r"내돈내산|직접 (써|사용|구매해|먹어)봤|체험단")
CONDITIONAL_DISCLOSURE_RE = re.compile(r"수수료를[^.\n]*받을 수 있")


class CoupangError(RuntimeError):
    """쿠팡 파트너스 연동 실패."""


class CoupangComplianceError(CoupangError):
    """쿠팡 가이드라인 위반."""


# ---------------------------------------------------------------- 가이드라인 린터
def check_compliance(text: str, *, allow_tested_claims: bool = False, max_affiliate_links: int = 6) -> list[str]:
    """쿠팡 파트너스/공정위 가이드라인 및 네이버 저품질 링크 과다 방어 검수."""
    errors: list[str] = []
    head = [ln for ln in text.splitlines() if ln.strip()][:3]
    if not any(COUPANG_DISCLOSURE in ln for ln in head):
        errors.append("대가성 문구가 제목/본문 최상단(첫 3줄)에 없습니다.")
    if CONDITIONAL_DISCLOSURE_RE.search(text):
        errors.append("조건부 대가성 문구('받을 수 있습니다')는 금지입니다. 확정 표현을 쓰세요.")
    if not allow_tested_claims and FAKE_REVIEW_RE.search(text):
        errors.append("직접 사용/체험단/내돈내산 표현은 실사용 검증(tested=True)된 상품에만 허용됩니다.")
    if PRICE_RE.search(text) and "변동될 수 있" not in text:
        errors.append("확정 가격 표기에는 '변동될 수 있습니다' 단서가 필요합니다.")
    official_links: set[str] = set()
    for url in URL_RE.findall(text):
        host = re.sub(r"^https?://", "", url).split("/")[0].lower()
        if any(host == s or host.endswith("." + s) for s in SHORTENER_HOSTS):
            errors.append(f"제3자 단축 URL은 금지입니다(집계 누락·스팸 차단): {url}")
        elif "coupang.com" in host and host != "link.coupang.com":
            errors.append(f"쿠팡 일반 URL은 금지입니다. 파트너스 공식 간편링크만 사용하세요: {url}")
        elif host in {"link.coupang.com", "coupa.ng"}:
            official_links.add(url)
    if len(official_links) > max_affiliate_links:
        errors.append(
            f"쿠팡 파트너스 링크가 과다합니다({len(official_links)}개 > {max_affiliate_links}개). "
            "네이버 저품질 방지를 위해 핵심 3~5개 + 인포크 허브 1개로 줄이세요."
        )
    return errors


# ---------------------------------------------------------------- CSV 수동 입력
def import_csv(run_id: str, csv_path: Path, *, runs_dir: Path | None = None) -> Path:
    """승인 전 수동 모드: CSV(name, affiliate_url, ...) → product_pack.json."""
    items: list[ProductItem] = []
    with csv_path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            fields = {k: (v or "").strip() for k, v in row.items() if k in ProductItem.model_fields}
            if "is_rocket" in fields:
                fields["is_rocket"] = fields["is_rocket"].lower() in {"1", "true", "y", "yes", "로켓"}
            if "tested" in fields:
                fields["tested"] = fields["tested"].lower() in {"1", "true", "y", "yes"}
            items.append(ProductItem(**fields))
    pack = ProductPack(run_id=run_id, items=items, sub_id=load_config().coupang_sub_id)
    return save_product_pack(get_run_dir(run_id, runs_dir=runs_dir), pack)


# ---------------------------------------------------------------- Open API (승인 후)
def build_authorization(method: str, path: str, query: str, access_key: str, secret_key: str, *, now: datetime | None = None) -> str:
    """쿠팡 파트너스 HMAC 서명 헤더. 서명 규격은 키 발급 후 공식 문서와 재대조한다."""
    signed_date = (now or datetime.now(timezone.utc)).strftime("%y%m%dT%H%M%SZ")
    message = signed_date + method.upper() + path + query
    signature = hmac.new(secret_key.encode(), message.encode(), hashlib.sha256).hexdigest()
    return f"CEA algorithm=HmacSHA256, access-key={access_key}, signed-date={signed_date}, signature={signature}"


def _http_request(method: str, url: str, headers: dict[str, str], body: dict[str, Any] | None) -> dict[str, Any]:
    resp = requests.request(method, url, headers=headers, json=body, timeout=15)
    resp.raise_for_status()
    return resp.json()


class QuotaGuard:
    """시간당 호출 한도를 로컬 원장으로 관리해 계정 차단을 예방한다."""

    def __init__(self, cache_dir: Path = COUPANG_CACHE_DIR) -> None:
        self.cache_dir = cache_dir
        self.ledger = cache_dir / "usage.json"

    def _load(self) -> dict[str, list[float]]:
        if not self.ledger.is_file():
            return {}
        return json.loads(self.ledger.read_text(encoding="utf-8"))

    def acquire(self, bucket: str) -> None:
        now = time.time()
        data = {k: [t for t in v if now - t < 3600] for k, v in self._load().items()}
        limit = int(HOURLY_LIMITS[bucket] * QUOTA_SAFETY_RATIO)
        if len(data.get(bucket, [])) >= limit:
            raise CoupangError(f"시간당 호출 한도 보호: {bucket} {limit}회 도달. 1시간 후 재시도하세요.")
        data.setdefault(bucket, []).append(now)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ledger.write_text(json.dumps(data), encoding="utf-8")


def call_api(
    method: str,
    endpoint: str,
    *,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
    bucket: str = "default",
    guard: QuotaGuard | None = None,
    use_cache: bool = True,
) -> dict[str, Any]:
    cfg = load_config()
    if not (cfg.coupang_access_key and cfg.coupang_secret_key):
        raise CoupangError("COUPANG_ACCESS_KEY/SECRET_KEY 미설정: 승인 전에는 import-csv 수동 모드를 사용하세요.")
    guard = guard or QuotaGuard()
    path = f"{COUPANG_API_PREFIX}/{endpoint}"
    query = urlencode(params or {}, quote_via=quote)
    cache_key = hashlib.sha1(f"{method}{path}{query}{json.dumps(body, sort_keys=True)}".encode()).hexdigest()
    cache_file = guard.cache_dir / f"{cache_key}.json"
    if use_cache and method == "GET" and cache_file.is_file() and time.time() - cache_file.stat().st_mtime < CACHE_TTL_SEC:
        return json.loads(cache_file.read_text(encoding="utf-8"))
    guard.acquire(bucket)
    headers = {
        "Authorization": build_authorization(method, path, query, cfg.coupang_access_key, cfg.coupang_secret_key),
        "Content-Type": "application/json;charset=UTF-8",
    }
    url = f"{COUPANG_API_BASE}{path}" + (f"?{query}" if query else "")
    result = _http_request(method, url, headers, body)
    if method == "GET":
        guard.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


def _extract_products(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data", [])
    if isinstance(data, dict):
        data = data.get("productData", [])
    return [p for p in data if isinstance(p, dict)]


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def load_link_ledger(ledger_path: Path = COUPANG_LINKS_PATH) -> dict[str, dict[str, Any]]:
    """중앙 쿠팡 링크 장부(data/coupang_links.json)를 로드한다."""
    if not ledger_path.is_file():
        return {}
    return json.loads(ledger_path.read_text(encoding="utf-8"))


def record_links(
    entries: dict[str, str],
    *,
    meta_by_url: dict[str, dict[str, Any]] | None = None,
    sub_id: str = "",
    run_id: str = "",
    ledger_path: Path = COUPANG_LINKS_PATH,
) -> Path:
    """발급·수집된 공식 파트너스 링크를 중앙 장부에 중복 없이 누적 기록한다."""
    ledger = load_link_ledger(ledger_path)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta_map = meta_by_url or {}
    for orig_url, short_url in entries.items():
        if not orig_url or not short_url:
            continue
        cur = ledger.get(orig_url, {"original_url": orig_url, "affiliate_url": short_url, "created_at": now, "run_ids": []})
        cur["affiliate_url"] = short_url
        cur["updated_at"] = now
        if sub_id:
            cur["sub_id"] = sub_id
        info = meta_map.get(orig_url, {})
        for key in ("name", "category", "is_rocket"):
            if info.get(key) not in (None, ""):
                cur[key] = info[key]
        if run_id and run_id not in cur.setdefault("run_ids", []):
            cur["run_ids"].append(run_id)
        ledger[orig_url] = cur
    return _atomic_write_json(ledger_path, ledger)


def create_deeplinks(
    urls: list[str],
    *,
    sub_id: str = "",
    run_id: str = "",
    ledger_path: Path = COUPANG_LINKS_PATH,
) -> dict[str, str]:
    """원본 쿠팡 URL → 파트너스 공식 단축 링크 매핑 (장부 중복 시 API 재호출 0)."""
    ledger = load_link_ledger(ledger_path)
    resolved: dict[str, str] = {}
    missing: list[str] = []
    for url in urls:
        clean = url.strip()
        if not clean:
            continue
        if clean in ledger and ledger[clean].get("affiliate_url"):
            resolved[clean] = ledger[clean]["affiliate_url"]
        else:
            missing.append(clean)
    if missing:
        body: dict[str, Any] = {"coupangUrls": missing}
        if sub_id:
            body["subId"] = sub_id
        payload = call_api("POST", "deeplink", body=body)
        fresh = {row["originalUrl"]: row["shortenUrl"] for row in payload.get("data", []) if row.get("shortenUrl")}
        resolved.update(fresh)
        record_links(fresh, sub_id=sub_id, run_id=run_id, ledger_path=ledger_path)
    return resolved


def collect_via_api(run_id: str, *, mode: str, keyword: str = "", category_id: str = "", limit: int = 5, runs_dir: Path | None = None) -> Path:
    """베스트셀러/골드박스/검색 → 딥링크 변환 → product_pack.json."""
    if mode == "search":
        payload = call_api("GET", "products/search", params={"keyword": keyword, "limit": limit}, bucket="search")
    elif mode == "goldbox":
        payload = call_api("GET", "products/goldbox")
    elif mode == "best":
        payload = call_api("GET", f"products/bestcategories/{category_id}", params={"limit": limit})
    else:
        raise CoupangError(f"지원하지 않는 mode: {mode}")
    products = _extract_products(payload)[:limit]
    if not products:
        raise CoupangError("API 응답에 상품이 없습니다.")
    sub_id = load_config().coupang_sub_id
    # goldbox/bestcategories/search 응답의 productUrl이 이미 공식 간편링크(link.coupang.com)면 deeplink 호출을 생략해 쿼터를 절약한다.
    raw_urls = [
        p["productUrl"]
        for p in products
        if p.get("productUrl") and not is_official_affiliate_link(str(p["productUrl"]))
    ]
    links = create_deeplinks(raw_urls, sub_id=sub_id) if raw_urls else {}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    items: list[ProductItem] = []
    for p in products:
        raw_url = str(p.get("productUrl", "")).strip()
        aff_url = raw_url if is_official_affiliate_link(raw_url) else links.get(raw_url, "")
        if not aff_url:
            continue
        price_val = p.get("productPrice")
        price_note = (
            f"약 {int(float(price_val)):,}원 (작성 시점 기준, 변동될 수 있음)"
            if isinstance(price_val, (int, float)) and price_val > 0
            else ""
        )
        items.append(
            ProductItem(
                name=p["productName"],
                affiliate_url=aff_url,
                category=str(p.get("categoryName", "")),
                image_path=str(p.get("productImage", p.get("imageUrl", ""))),
                is_rocket=bool(p.get("isRocket", False)),
                price_note=price_note,
                source=ProductSource.api,
                fetched_at=now,
            )
        )
    if not items:
        raise CoupangError("유효한 공식 파트너스 링크를 가진 상품이 없습니다.")
    record_links(
        {item.affiliate_url: item.affiliate_url for item in items},
        meta_by_url={item.affiliate_url: {"name": item.name, "category": item.category, "is_rocket": item.is_rocket} for item in items},
        sub_id=sub_id,
        run_id=run_id,
    )
    return save_product_pack(get_run_dir(run_id, runs_dir=runs_dir), ProductPack(run_id=run_id, items=items, sub_id=sub_id))


# ---------------------------------------------------------------- 인포크 보드 관리
def _make_inpock_label(item: ProductItem) -> str:
    prefix = "[로켓 인기]" if item.is_rocket else "[추천 꿀템]"
    short_name = item.name if len(item.name) <= 34 else item.name[:33].rstrip() + "…"
    return f"{prefix} {short_name}"


def sync_inpock_board(
    run_id: str,
    *,
    collection: str = "",
    max_slots: int = 10,
    ttl_hours: int | None = None,
    blog_url: str = "",
    board_path: Path = INPOCK_BOARD_PATH,
    runs_dir: Path | None = None,
) -> Path:
    """product_pack을 인포크링크 보드 JSON(컬렉션 단위 · 정순서)에 반영하고 만료/슬롯 초과 항목을 자동 정리한다."""
    pack = load_product_pack(get_run_dir(run_id, runs_dir=runs_dir))
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat(timespec="seconds")
    expires_iso = (now_dt + timedelta(hours=ttl_hours)).isoformat(timespec="seconds") if ttl_hours else ""

    if board_path.is_file():
        board = json.loads(board_path.read_text(encoding="utf-8"))
    else:
        board = {
            "channel_name": "추천템, 잇템줍줍",
            "bio": "기준대로 고른 실전 꿀템 비교",
            "disclosure": COUPANG_DISCLOSURE,
            "public_url": "https://link.inpock.co.kr/itjoop",
            "items": [],
        }

    existing: list[dict[str, Any]] = board.get("items", [])
    for entry in existing:
        exp = entry.get("expires_at", "")
        if exp and exp <= now_iso:
            entry["status"] = "archived"

    by_url = {e["affiliate_url"]: e for e in existing if e.get("affiliate_url")}
    next_no = int(board.get("next_item_no") or (max((int(e.get("item_no", 0)) for e in existing), default=0) + 1))
    new_order: list[dict[str, Any]] = []
    for item in pack.items:
        prev = by_url.get(item.affiliate_url, {})
        item_no = int(prev["item_no"]) if prev.get("item_no") else next_no
        if not prev.get("item_no"):
            next_no += 1
        code = f"{item_no:03d}"
        col_name = collection.strip() or f"{item.category or '추천'}(쿠팡)"
        cur = {
            "item_no": item_no,
            "code": code,
            "title": f"{code}. {_make_inpock_label(item)}",
            "name": item.name,
            "badge": "로켓" if item.is_rocket else "NEW",
            "category": item.category or "추천",
            "collection": col_name,
            "affiliate_url": item.affiliate_url,
            "blog_url": blog_url or prev.get("blog_url", ""),
            "target_user": item.target_user,
            "run_id": run_id,
            "status": "active",
            "updated_at": now_iso,
            "expires_at": expires_iso,
        }
        new_order.append(cur)
        by_url.pop(item.affiliate_url, None)

    board["next_item_no"] = next_no

    merged = new_order + [e for e in existing if e.get("affiliate_url") in by_url]
    active_count = 0
    for entry in merged:
        if entry.get("status") == "active":
            active_count += 1
            if active_count > max_slots:
                entry["status"] = "archived"

    board["updated_at"] = now_iso
    board["disclosure"] = COUPANG_DISCLOSURE
    board["items"] = merged
    return _atomic_write_json(board_path, board)


def render_inpock_preview_html(board: dict[str, Any]) -> str:
    """data/inpock_board.json을 실제 모바일 인포크링크 미리보기 HTML로 렌더링한다."""
    active = [i for i in board.get("items", []) if i.get("status") == "active"]
    archived_cnt = sum(1 for i in board.get("items", []) if i.get("status") != "active")
    categories = list(dict.fromkeys(i.get("category", "추천") for i in active))
    chips = "".join(f'<span class="chip">{html_lib.escape(c)}</span>' for c in categories)
    cards: list[str] = []
    for item in active:
        badge_cls = "rocket" if item.get("badge") == "로켓" else "new"
        sub = f'<div class="sub">{html_lib.escape(item["target_user"])}</div>' if item.get("target_user") else ""
        cards.append(
            f'<a class="link-card" href="{html_lib.escape(item["affiliate_url"])}" target="_blank" rel="noopener">'
            f'<span class="badge {badge_cls}">{html_lib.escape(item.get("badge", "추천"))}</span>'
            f'<div class="title">{html_lib.escape(item["title"])}</div>{sub}'
            f'</a>'
        )
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8" /><meta name="viewport" content="width=device-width, initial-scale=1" />
<title>인포크링크 미리보기</title>
<style>
  body {{ margin:0; padding:24px 12px; background:#f2f4f7; font-family:"Apple SD Gothic Neo","Pretendard",sans-serif; color:#191f28; }}
  .phone {{ max-width:390px; margin:0 auto; background:#fff; border-radius:28px; padding:24px 18px 28px; box-shadow:0 12px 32px rgba(17,24,39,.1); }}
  .avatar {{ width:72px; height:72px; border-radius:50%; background:#fee500; margin:0 auto 10px; display:flex; align-items:center; justify-content:center; font-weight:800; font-size:24px; }}
  h1 {{ text-align:center; font-size:18px; margin:0 0 6px; }}
  .bio {{ text-align:center; font-size:13px; color:#6b7684; margin:0 0 14px; }}
  .disclosure {{ background:#f4f8ff; border-left:3px solid #3182f6; border-radius:8px; padding:9px 11px; font-size:11.5px; color:#333d4b; line-height:1.5; margin-bottom:14px; }}
  .chips {{ display:flex; flex-wrap:wrap; gap:6px; justify-content:center; margin-bottom:14px; }}
  .chip {{ background:#f2f4f6; color:#333d4b; padding:4px 10px; border-radius:999px; font-size:11.5px; font-weight:600; }}
  .link-card {{ display:block; text-decoration:none; color:inherit; border:1px solid #e5e8eb; border-radius:14px; padding:13px 14px; margin-bottom:10px; background:#fafbfc; }}
  .link-card:hover {{ border-color:#191f28; }}
  .badge {{ display:inline-block; padding:2px 8px; border-radius:999px; font-size:10.5px; font-weight:700; margin-bottom:5px; }}
  .badge.rocket {{ background:#e6f0ff; color:#1b64da; }}
  .badge.new {{ background:#fff3bf; color:#8f5e00; }}
  .title {{ font-size:13.5px; font-weight:700; line-height:1.4; }}
  .sub {{ font-size:12px; color:#6b7684; margin-top:3px; }}
  .foot {{ text-align:center; font-size:11px; color:#8b95a1; margin-top:14px; }}
</style></head>
<body><div class="phone">
  <div class="avatar">김</div>
  <h1>{html_lib.escape(board.get("channel_name", ""))}</h1>
  <p class="bio">{html_lib.escape(board.get("bio", ""))}</p>
  <div class="disclosure">{html_lib.escape(board.get("disclosure", COUPANG_DISCLOSURE))}</div>
  <div class="chips">{chips}</div>
  {"".join(cards)}
  <div class="foot">번호 검색: 001, 002… · 활성 {len(active)}개 · 자동 만료/보관 {archived_cnt}개</div>
</div></body></html>
"""


# ---------------------------------------------------------------- publish_pack 적용
def _product_block(pack: ProductPack) -> str:
    lines = [PRODUCT_BLOCK_START, "## 이런 분께 추천하는 상품", ""]
    for item in pack.items:
        lines.append(f"### {item.name}")
        if item.target_user:
            lines.append(f"- **추천 대상**: {item.target_user}")
        if item.pros:
            lines.append(f"- **장점**: {item.pros}")
        if item.cons:
            lines.append(f"- **아쉬운 점**: {item.cons}")
        if item.price_note:
            lines.append(f"- **가격 참고**: {item.price_note}")
        lines.append(f"- [쿠팡에서 자세히 보기]({item.affiliate_url})")
        lines.append("")
    lines += [f"> {COUPANG_PRICE_DISCLAIMER}", PRODUCT_BLOCK_END]
    return "\n".join(lines)


def _insert_disclosure(markdown: str) -> str:
    lines = markdown.splitlines()
    head = [ln for ln in lines if ln.strip()][:3]
    if any(COUPANG_DISCLOSURE in ln for ln in head):
        return markdown
    insert_at = 1 if lines and lines[0].startswith("# ") else 0
    lines[insert_at:insert_at] = ["", f"> {COUPANG_DISCLOSURE}"] if insert_at else [f"> {COUPANG_DISCLOSURE}", ""]
    return "\n".join(lines)


def apply_to_publish_pack(run_dir: Path) -> Path:
    """product_pack을 publish_pack에 반영하고 가이드라인 위반 시 저장을 거부한다."""
    products = load_product_pack(run_dir)
    pub_path = run_dir / "06_publish" / "publish_pack.json"
    pack = PublishPack.model_validate_json(pub_path.read_text(encoding="utf-8"))
    tested = any(i.tested for i in products.items)

    body = re.sub(f"{re.escape(PRODUCT_BLOCK_START)}.*?{re.escape(PRODUCT_BLOCK_END)}", "", pack.blog_markdown, flags=re.S).rstrip()
    body = _insert_disclosure(body) + "\n\n" + _product_block(products) + "\n"
    errors = [f"blog: {e}" for e in check_compliance(body, allow_tested_claims=tested)]

    posts: list[ChannelPost] = []
    for post in pack.posts:
        if post.channel == PublishChannel.inpock:
            continue
        if COUPANG_DISCLOSURE not in post.caption.splitlines()[:1]:
            post.caption = f"{COUPANG_DISCLOSURE}\n\n{post.caption}".rstrip()
        errors += [f"{post.channel.value}: {e}" for e in check_compliance(post.caption, allow_tested_claims=tested)]
        posts.append(post)
    for item in products.items:
        caption = f"{COUPANG_DISCLOSURE}\n\n{item.target_user or item.name}".rstrip()
        posts.append(ChannelPost(channel=PublishChannel.inpock, title=item.name, caption=caption, cta_url=item.affiliate_url))

    if errors:
        raise CoupangComplianceError("쿠팡 가이드라인 위반으로 저장을 거부합니다:\n- " + "\n- ".join(errors))
    pack.posts = posts
    pack.blog_markdown = body
    save_publish_pack(run_dir, pack)
    return pub_path


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="쿠팡 파트너스 연동(상품 수집·링크·가이드라인 검수)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("import-csv", help="승인 전 수동 모드: CSV → product_pack.json")
    p.add_argument("--run-id", required=True)
    p.add_argument("--file", required=True, type=Path)
    p = sub.add_parser("collect", help="승인 후 API 모드: 수집 + 딥링크 → product_pack.json")
    p.add_argument("--run-id", required=True)
    p.add_argument("--mode", choices=["search", "goldbox", "best"], required=True)
    p.add_argument("--keyword", default="")
    p.add_argument("--category-id", default="")
    p.add_argument("--limit", type=int, default=5)
    p = sub.add_parser("apply", help="product_pack → publish_pack 반영(대가성 문구·링크·검수)")
    p.add_argument("--run-id", required=True)
    p = sub.add_parser("check", help="마크다운/텍스트 파일 가이드라인 검수")
    p.add_argument("--file", required=True, type=Path)
    p = sub.add_parser("deeplink", help="원본 쿠팡 URL → 공식 단축 링크 단독 발급(장부 누적)")
    p.add_argument("--urls", nargs="+", required=True)
    p.add_argument("--sub-id", default="")
    p.add_argument("--run-id", default="")
    sub.add_parser("list-links", help="중앙 링크 장부(data/coupang_links.json) 조회")
    p = sub.add_parser("inpock-sync", help="product_pack → 인포크 보드(data/inpock_board.json) 동기화")
    p.add_argument("--run-id", required=True)
    p.add_argument("--collection", default="")
    p.add_argument("--max-slots", type=int, default=10)
    p.add_argument("--ttl-hours", type=int, default=None)
    p.add_argument("--blog-url", default="")
    p = sub.add_parser("inpock-preview", help="인포크 보드 모바일 미리보기 HTML 생성")
    p.add_argument("--out", type=Path, default=INPOCK_BOARD_PATH.with_name("inpock_preview.html"))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.cmd == "import-csv":
            print(f"[OK] product_pack 저장: {import_csv(args.run_id, args.file)}")
        elif args.cmd == "collect":
            print(f"[OK] product_pack 저장: {collect_via_api(args.run_id, mode=args.mode, keyword=args.keyword, category_id=args.category_id, limit=args.limit)}")
        elif args.cmd == "apply":
            print(f"[OK] publish_pack 반영·검수 통과: {apply_to_publish_pack(get_run_dir(args.run_id))}")
        elif args.cmd == "deeplink":
            res = create_deeplinks(args.urls, sub_id=args.sub_id, run_id=args.run_id)
            print(json.dumps(res, ensure_ascii=False, indent=2))
        elif args.cmd == "list-links":
            ledger = load_link_ledger()
            if not ledger:
                print("[INFO] 저장된 쿠팡 링크가 없습니다.")
            for row in ledger.values():
                print(f"- {row.get('name') or '(수동 딥링크)'} | {row.get('affiliate_url')} | runs={row.get('run_ids', [])}")
        elif args.cmd == "inpock-sync":
            print(f"[OK] 인포크 보드 동기화: {sync_inpock_board(args.run_id, collection=args.collection, max_slots=args.max_slots, ttl_hours=args.ttl_hours, blog_url=args.blog_url)}")
        elif args.cmd == "inpock-preview":
            if not INPOCK_BOARD_PATH.is_file():
                raise FileNotFoundError(f"인포크 보드가 없습니다: {INPOCK_BOARD_PATH}")
            board = json.loads(INPOCK_BOARD_PATH.read_text(encoding="utf-8"))
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(render_inpock_preview_html(board), encoding="utf-8")
            print(f"[OK] 인포크 모바일 미리보기: {args.out}")
        else:
            errors = check_compliance(args.file.read_text(encoding="utf-8"))
            if errors:
                print("[FAIL] " + "\n- ".join(["가이드라인 위반:"] + errors), file=sys.stderr)
                return 1
            print("[ALL PASS] 쿠팡 가이드라인 검수 통과")
        return 0
    except (CoupangError, FileNotFoundError, ValueError, requests.RequestException) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

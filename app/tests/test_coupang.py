"""쿠팡 파트너스 연동(CSV 수동·API 서명/한도·가이드라인 린터·publish_pack 적용) 오프라인 단위 테스트."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from schemas.product_pack import ProductItem, is_official_affiliate_link, load_product_pack
from schemas.publish_pack import ChannelPost, PublishChannel, PublishPack, save_publish_pack
from scripts import coupang_partners as cp
from scripts.config import COUPANG_DISCLOSURE, COUPANG_PRICE_DISCLAIMER

OK_LINK = "https://link.coupang.com/a/testXYZ"


def test_official_link_validator() -> None:
    assert is_official_affiliate_link(OK_LINK)
    assert is_official_affiliate_link("https://coupa.ng/abc")
    assert not is_official_affiliate_link("https://www.coupang.com/vp/products/1")
    assert not is_official_affiliate_link("https://bit.ly/x")
    assert not is_official_affiliate_link("http://link.coupang.com/a/x")
    with pytest.raises(ValidationError):
        ProductItem(name="테스트", affiliate_url="https://www.coupang.com/vp/products/1")


def test_hmac_authorization_is_deterministic() -> None:
    fixed = datetime(2026, 12, 27, 6, 50, 0, tzinfo=timezone.utc)
    a = cp.build_authorization("GET", "/v2/p/search", "keyword=abc", "AK", "SK", now=fixed)
    b = cp.build_authorization("GET", "/v2/p/search", "keyword=abc", "AK", "SK", now=fixed)
    assert a == b
    assert a.startswith("CEA algorithm=HmacSHA256, access-key=AK, signed-date=261227T065000Z, signature=")
    assert a != cp.build_authorization("GET", "/v2/p/search", "keyword=abd", "AK", "SK", now=fixed)


def test_quota_guard_stops_at_90_percent(tmp_path: Path) -> None:
    guard = cp.QuotaGuard(tmp_path)
    for _ in range(9):  # search 한도 10 → 90% = 9회
        guard.acquire("search")
    with pytest.raises(cp.CoupangError, match="한도 보호"):
        guard.acquire("search")
    assert cp.QuotaGuard(tmp_path).ledger.is_file()  # 원장 영속화


def test_linter_catches_guideline_violations() -> None:
    good = f"# 제목\n\n> {COUPANG_DISCLOSURE}\n\n본문 {OK_LINK}\n"
    assert cp.check_compliance(good) == []

    bottom_only = f"# 제목\n\n본문 1\n\n본문 2\n\n본문 3\n\n{COUPANG_DISCLOSURE}\n"
    assert any("최상단" in e for e in cp.check_compliance(bottom_only))

    bad = (
        f"# 제목\n> {COUPANG_DISCLOSURE}\n"
        "수수료를 지급받을 수 있습니다. 체험단 후기, 가격 12,900원\n"
        "https://bit.ly/abc https://www.coupang.com/vp/products/1\n"
    )
    joined = " ".join(cp.check_compliance(bad))
    for key in ("조건부", "체험단", "변동될 수 있", "단축 URL", "쿠팡 일반 URL"):
        assert key in joined


def test_import_csv_and_apply_to_publish_pack(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "series" / "s1" / "ep01_gift"
    run_dir.mkdir(parents=True)
    csv_path = tmp_path / "p.csv"
    csv_path.write_text(
        "name,affiliate_url,category,target_user,pros,cons,price_note,is_rocket\n"
        f"테스트 상품,{OK_LINK},생활,자취 입문자,가볍다,배터리 짧음,링크에서 확인,true\n",
        encoding="utf-8",
    )
    saved = cp.import_csv("series/s1/ep01_gift", csv_path, runs_dir=runs_dir)
    assert saved.is_file()
    assert load_product_pack(run_dir).items[0].is_rocket is True

    pack = PublishPack(
        run_id="series/s1/ep01_gift",
        posts=[
            ChannelPost(channel=PublishChannel.blog, title="블로그", caption="요약"),
            ChannelPost(channel=PublishChannel.instagram, title="인스타", caption="오늘의 추천"),
        ],
        blog_markdown="# 자취템 추천\n\n도입부 문장입니다.\n",
    )
    save_publish_pack(run_dir, pack)
    cp.apply_to_publish_pack(run_dir)
    # 재적용해도 중복 삽입되지 않아야 함(멱등)
    cp.apply_to_publish_pack(run_dir)

    out = PublishPack.model_validate_json((run_dir / "06_publish" / "publish_pack.json").read_text(encoding="utf-8"))
    assert out.blog_markdown.count(COUPANG_DISCLOSURE) == 1
    assert OK_LINK in out.blog_markdown and COUPANG_PRICE_DISCLAIMER in out.blog_markdown
    assert out.blog_markdown.index(COUPANG_DISCLOSURE) < out.blog_markdown.index("도입부")
    inpock = [p for p in out.posts if p.channel == PublishChannel.inpock]
    assert len(inpock) == 1 and inpock[0].cta_url == OK_LINK
    assert all(p.caption.startswith(COUPANG_DISCLOSURE) for p in out.posts)
    assert cp.check_compliance(out.blog_markdown) == []


def test_apply_rejects_noncompliant_copy(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs" / "singles" / "bad"
    run_dir.mkdir(parents=True)
    csv_path = tmp_path / "p.csv"
    csv_path.write_text(f"name,affiliate_url\n상품,{OK_LINK}\n", encoding="utf-8")
    cp.import_csv("singles/bad", csv_path, runs_dir=tmp_path / "runs")
    save_publish_pack(
        run_dir,
        PublishPack(run_id="singles/bad", blog_markdown="# 제목\n\n내돈내산 후기! 가격 9,900원\n"),
    )
    with pytest.raises(cp.CoupangComplianceError):
        cp.apply_to_publish_pack(run_dir)


def test_collect_via_api_mocked_search_and_deeplink(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COUPANG_ACCESS_KEY", "AK")
    monkeypatch.setenv("COUPANG_SECRET_KEY", "SK")
    monkeypatch.setattr(cp, "COUPANG_CACHE_DIR", tmp_path / "cache")
    original = "https://www.coupang.com/vp/products/111"

    def fake_http(method: str, url: str, headers: dict, body: dict | None) -> dict:
        assert headers["Authorization"].startswith("CEA algorithm=HmacSHA256")
        if method == "POST":
            return {"data": [{"originalUrl": original, "shortenUrl": OK_LINK}]}
        return {"data": {"productData": [{"productName": "가짜 상품", "productUrl": original, "isRocket": True}]}}

    runs_dir = tmp_path / "runs"
    (runs_dir / "singles" / "api").mkdir(parents=True)
    with patch.object(cp, "_http_request", side_effect=fake_http), patch.object(
        cp.QuotaGuard, "__init__", lambda self, cache_dir=tmp_path / "cache": (setattr(self, "cache_dir", cache_dir), setattr(self, "ledger", cache_dir / "usage.json"))[0]
    ):
        path = cp.collect_via_api("singles/api", mode="search", keyword="테스트", limit=3, runs_dir=runs_dir)
    item = load_product_pack(path.parent.parent).items[0]
    assert item.affiliate_url == OK_LINK and item.source.value == "api" and item.is_rocket


def test_collect_via_api_skips_deeplink_when_product_url_already_official(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COUPANG_ACCESS_KEY", "AK")
    monkeypatch.setenv("COUPANG_SECRET_KEY", "SK")
    monkeypatch.setattr(cp, "COUPANG_CACHE_DIR", tmp_path / "cache")
    calls: list[str] = []

    def fake_http(method: str, url: str, headers: dict, body: dict | None) -> dict:
        calls.append(method)
        return {
            "rCode": "0",
            "data": [
                {
                    "productName": "골드박스 실전 상품",
                    "productPrice": 17900.0,
                    "productUrl": OK_LINK,
                    "categoryName": "생활용품",
                    "isRocket": True,
                }
            ],
        }

    runs_dir = tmp_path / "runs"
    (runs_dir / "singles" / "gb").mkdir(parents=True)
    with patch.object(cp, "_http_request", side_effect=fake_http), patch.object(
        cp.QuotaGuard,
        "__init__",
        lambda self, cache_dir=tmp_path / "cache": (setattr(self, "cache_dir", cache_dir), setattr(self, "ledger", cache_dir / "usage.json"))[0],
    ):
        path = cp.collect_via_api("singles/gb", mode="goldbox", limit=5, runs_dir=runs_dir)
    assert calls == ["GET"]  # 이미 공식 링크이므로 POST deeplink 생략
    item = load_product_pack(path.parent.parent).items[0]
    assert item.affiliate_url == OK_LINK and "17,900원" in item.price_note and "변동될 수 있" in item.price_note


def test_link_ledger_dedup_max_links_guard_and_inpock_board(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 1) 중앙 링크 장부 중복 재사용 (HTTP 1회만 호출)
    ledger_p = tmp_path / "links.json"
    calls: list[str] = []

    def fake_api(method: str, endpoint: str, **kwargs: object) -> dict:
        calls.append(endpoint)
        return {"data": [{"originalUrl": "https://www.coupang.com/vp/products/999", "shortenUrl": OK_LINK}]}

    with patch.object(cp, "call_api", side_effect=fake_api):
        r1 = cp.create_deeplinks(["https://www.coupang.com/vp/products/999"], run_id="r1", ledger_path=ledger_p)
        r2 = cp.create_deeplinks(["https://www.coupang.com/vp/products/999"], run_id="r2", ledger_path=ledger_p)
    assert calls == ["deeplink"]
    assert r1 == r2

    # 2) 네이버 저품질 방어: 공식 쿠팡 링크 7개(>6) 차단
    seven_links = " ".join(f"https://link.coupang.com/a/item{i}" for i in range(7))
    errs = cp.check_compliance(f"# 제목\n> {COUPANG_DISCLOSURE}\n{seven_links}\n")
    assert any("과다합니다" in e for e in errs)

    # 3) 인포크 보드 만료 자동 보관 + max_slots 제한 + 모바일 HTML 렌더
    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "singles" / "inp"
    run_dir.mkdir(parents=True)
    csv_p = tmp_path / "in.csv"
    csv_p.write_text(
        "name,affiliate_url,category,is_rocket\n"
        "신상 1,https://link.coupang.com/a/n1,가전,true\n"
        "신상 2,https://link.coupang.com/a/n2,생활,false\n",
        encoding="utf-8",
    )
    cp.import_csv("singles/inp", csv_p, runs_dir=runs_dir)
    board_p = tmp_path / "inpock_board.json"
    board_p.write_text(
        json.dumps(
            {
                "channel_name": "테스트",
                "bio": "소개",
                "disclosure": COUPANG_DISCLOSURE,
                "items": [
                    {
                        "title": "만료",
                        "affiliate_url": "https://link.coupang.com/a/old",
                        "status": "active",
                        "expires_at": "2020-01-01T00:00:00+00:00",
                    },
                    {
                        "title": "밀려날 상품",
                        "affiliate_url": "https://link.coupang.com/a/push",
                        "status": "active",
                        "expires_at": "",
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    cp.sync_inpock_board("singles/inp", max_slots=2, board_path=board_p, runs_dir=runs_dir)
    board = json.loads(board_p.read_text(encoding="utf-8"))
    statuses = {i["affiliate_url"]: i["status"] for i in board["items"]}
    assert statuses["https://link.coupang.com/a/n1"] == "active"
    assert statuses["https://link.coupang.com/a/n2"] == "active"
    assert statuses["https://link.coupang.com/a/old"] == "archived"
    assert statuses["https://link.coupang.com/a/push"] == "archived"
    by_url = {i["affiliate_url"]: i for i in board["items"]}
    assert by_url["https://link.coupang.com/a/n1"]["code"] == "001"
    assert by_url["https://link.coupang.com/a/n1"]["title"].startswith("001. ")
    assert by_url["https://link.coupang.com/a/n2"]["code"] == "002"
    # 재동기화 시 기존 번호 유지(멱등)
    cp.sync_inpock_board("singles/inp", max_slots=2, board_path=board_p, runs_dir=runs_dir)
    board2 = json.loads(board_p.read_text(encoding="utf-8"))
    assert {i["affiliate_url"]: i.get("code") for i in board2["items"]}["https://link.coupang.com/a/n1"] == "001"
    html_out = cp.render_inpock_preview_html(board2)
    assert COUPANG_DISCLOSURE in html_out and "신상 1" in html_out and "001" in html_out


def test_call_api_without_keys_gives_manual_mode_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COUPANG_ACCESS_KEY", raising=False)
    monkeypatch.delenv("COUPANG_SECRET_KEY", raising=False)
    with patch("scripts.coupang_partners.load_config") as mock_cfg:
        mock_cfg.return_value.coupang_access_key = ""
        mock_cfg.return_value.coupang_secret_key = ""
        with pytest.raises(cp.CoupangError, match="import-csv"):
            cp.call_api("GET", "products/goldbox")

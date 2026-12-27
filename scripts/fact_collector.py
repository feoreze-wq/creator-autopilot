"""OpenDART 기업 공시·재무 및 공공데이터포털 정책브리핑 정책뉴스 정밀 팩트 수집 CLI."""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import requests

from schemas.fact_pack import FactItem, FactPack, FactSource
from scripts.config import (
    DEFAULT_OPENDART_BASE_URL,
    DEFAULT_POLICY_RSS_URL,
    get_run_dir,
    load_config,
)

FACT_PACK_REL_PATH: Path = Path("01_collect") / "fact_pack.json"
HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
KEY_FINANCIAL_ACCOUNTS: tuple[str, ...] = (
    "매출액",
    "영업이익",
    "당기순이익",
    "자산총계",
    "부채총계",
    "자본총계",
)


class FactCollectError(RuntimeError):
    """OpenDART 또는 정책브리핑 API 수집/파싱 실패."""


def _strip_html(raw: str) -> str:
    return re.sub(r"\s+", " ", HTML_TAG_PATTERN.sub(" ", raw)).strip()


def _element_text(node: ET.Element, *tags: str) -> str:
    for tag in tags:
        child = node.find(tag)
        if child is not None:
            text = _strip_html(" ".join(child.itertext()))
            if text:
                return text
    return ""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fetch_opendart_disclosures(
    api_key: str,
    *,
    corp_code: str | None = None,
    bgn_de: str | None = None,
    end_de: str | None = None,
    pblntf_ty: str | None = None,
    page_count: int = 10,
) -> list[FactItem]:
    """OpenDART 공시검색(list.json)으로 최신 기업 공시 목록을 수집한다."""
    if not api_key.strip():
        raise FactCollectError("OPENDART_API_KEY가 비어 있습니다.")

    params: dict[str, str | int] = {"crtfc_key": api_key.strip(), "page_count": page_count}
    if corp_code:
        params["corp_code"] = corp_code
    if bgn_de:
        params["bgn_de"] = bgn_de
    if end_de:
        params["end_de"] = end_de
    if pblntf_ty:
        params["pblntf_ty"] = pblntf_ty

    try:
        resp = requests.get(f"{DEFAULT_OPENDART_BASE_URL}/list.json", params=params, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise FactCollectError(f"OpenDART 공시 조회 실패: {exc}") from exc

    status = str(payload.get("status", ""))
    if status == "013":
        return []
    if status != "000":
        raise FactCollectError(f"OpenDART API 오류({status}): {payload.get('message', '')}")

    items: list[FactItem] = []
    for row in payload.get("list") or []:
        rcept_no = str(row.get("rcept_no", "")).strip()
        report_nm = str(row.get("report_nm", "")).strip() or "공시 보고서"
        corp_name = str(row.get("corp_name", "")).strip()
        stock_code = str(row.get("stock_code", "")).strip()
        rcept_dt = str(row.get("rcept_dt", "")).strip()
        items.append(
            FactItem(
                source=FactSource.opendart,
                title=f"{corp_name} — {report_nm}" if corp_name else report_nm,
                published_date=rcept_dt,
                summary=f"제출인: {row.get('flr_nm', '')}".strip(),
                source_url=f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}" if rcept_no else "",
                metrics={
                    k: v
                    for k, v in {
                        "기업명": corp_name,
                        "종목코드": stock_code,
                        "접수번호": rcept_no,
                    }.items()
                    if v
                },
            )
        )
    return items


def fetch_opendart_financials(
    api_key: str,
    *,
    corp_code: str,
    bsns_year: str,
    reprt_code: str = "11011",
) -> FactItem | None:
    """OpenDART 단일회사 주요계정(fnlttSinglAcnt.json)에서 핵심 재무수치를 수집한다."""
    if not api_key.strip():
        raise FactCollectError("OPENDART_API_KEY가 비어 있습니다.")

    params = {
        "crtfc_key": api_key.strip(),
        "corp_code": corp_code,
        "bsns_year": bsns_year,
        "reprt_code": reprt_code,
    }
    try:
        resp = requests.get(
            f"{DEFAULT_OPENDART_BASE_URL}/fnlttSinglAcnt.json",
            params=params,
            timeout=15,
        )
        resp.raise_for_status()
        payload = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise FactCollectError(f"OpenDART 재무 조회 실패: {exc}") from exc

    status = str(payload.get("status", ""))
    if status == "013":
        return None
    if status != "000":
        raise FactCollectError(f"OpenDART 재무 API 오류({status}): {payload.get('message', '')}")

    metrics: dict[str, str] = {}
    for row in payload.get("list") or []:
        account = str(row.get("account_nm", "")).strip()
        if account in KEY_FINANCIAL_ACCOUNTS and account not in metrics:
            amount = str(row.get("thstrm_amount", "")).strip()
            currency = str(row.get("currency", "KRW")).strip()
            if amount:
                metrics[account] = f"{amount} {currency}".strip()

    if not metrics:
        return None

    return FactItem(
        source=FactSource.opendart,
        title=f"주요 재무계정 ({corp_code}, {bsns_year}년)",
        published_date=bsns_year,
        summary=f"보고서 코드: {reprt_code}",
        source_url="https://opendart.fss.or.kr",
        metrics=metrics,
    )


def fetch_policy_news(
    *,
    keyword: str = "정부 신규 정책",
    official_only: bool = False,
    limit: int = 10,
) -> list[FactItem]:
    """API 키 없이 Google News RSS 피드(ko/KR)에서 정부 신규 정책 뉴스를 수집한다."""
    cleaned = keyword.strip() or "정부 신규 정책"
    query = f"{cleaned} site:korea.kr" if official_only else cleaned
    params = {"q": query, "hl": "ko", "gl": "KR", "ceid": "KR:ko"}

    try:
        resp = requests.get(DEFAULT_POLICY_RSS_URL, params=params, timeout=15)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
    except (requests.RequestException, ET.ParseError) as exc:
        raise FactCollectError(f"Google News RSS 정책 뉴스 조회/파싱 실패: {exc}") from exc

    items: list[FactItem] = []
    for node in root.findall(".//item"):
        title = _element_text(node, "title")
        if not title:
            continue
        summary = _element_text(node, "description")[:280]
        pub_date = _element_text(node, "pubDate")
        link = _element_text(node, "link")
        source = _element_text(node, "source")

        metrics = {"언론사": source} if source else {}
        items.append(
            FactItem(
                source=FactSource.policy_news,
                title=title,
                published_date=pub_date,
                summary=summary,
                source_url=link,
                metrics=metrics,
            )
        )
        if len(items) >= limit:
            break

    return items


def save_fact_pack(pack: FactPack, runs_dir: Path | None = None) -> Path:
    """FactPack을 runs/{run_id}/01_collect/fact_pack.json에 atomic 저장한다."""
    target = get_run_dir(pack.run_id, runs_dir=runs_dir) / FACT_PACK_REL_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(".json.tmp")
    tmp_path.write_text(pack.model_dump_json(indent=2) + "\n", encoding="utf-8")
    tmp_path.replace(target)
    return target


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="OpenDART 및 정부 정책브리핑 정밀 팩트 수집 CLI")
    sub = parser.add_subparsers(dest="source", required=True)

    p_dart = sub.add_parser("opendart", help="OpenDART 공시 및 주요 재무계정 수집")
    p_dart.add_argument("--run-id", required=True)
    p_dart.add_argument("--corp-code")
    p_dart.add_argument("--bgn-de")
    p_dart.add_argument("--end-de")
    p_dart.add_argument("--pblntf-ty")
    p_dart.add_argument("--bsns-year")
    p_dart.add_argument("--page-count", type=int, default=10)

    p_policy = sub.add_parser("policy", help="Google News RSS 기반 정부 신규 정책 뉴스 수집 (키 불필요)")
    p_policy.add_argument("--run-id", required=True)
    p_policy.add_argument("--keyword", default="정부 신규 정책")
    p_policy.add_argument("--official-only", action="store_true", help="site:korea.kr 공식 발표만 검색")
    p_policy.add_argument("--limit", type=int, default=10)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    cfg = load_config()
    try:
        if args.source == "opendart":
            items = fetch_opendart_disclosures(
                cfg.opendart_api_key,
                corp_code=args.corp_code,
                bgn_de=args.bgn_de,
                end_de=args.end_de,
                pblntf_ty=args.pblntf_ty,
                page_count=args.page_count,
            )
            if args.corp_code and args.bsns_year:
                fin = fetch_opendart_financials(
                    cfg.opendart_api_key,
                    corp_code=args.corp_code,
                    bsns_year=args.bsns_year,
                )
                if fin is not None:
                    items.insert(0, fin)
            query = f"opendart:{args.corp_code or 'all'}"
        else:
            items = fetch_policy_news(
                keyword=args.keyword,
                official_only=args.official_only,
                limit=args.limit,
            )
            query = f"policy:{args.keyword or '정부 신규 정책'}"

        pack = FactPack(
            run_id=args.run_id,
            query=query,
            collected_at=_utc_now_iso(),
            items=items,
        )
        out_path = save_fact_pack(pack)
        print(f"[OK] fact_pack 저장 완료 ({len(items)}건): {out_path}")
        return 0
    except (FactCollectError, ValueError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

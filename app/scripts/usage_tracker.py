"""로컬 API 사용 요금 · 무료/월간 한도 추정 장부 (`data/api_usage_ledger.json`).

Google Gemini API 키는 실시간 Cloud Billing 잔액을 직접 반환하지 않으므로,
로컬 실행 시마다 추정 비용을 기록하고 MONTHLY_SOFT_CAP_USD 대비 남은 예산을 보여 준다.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.config import API_USAGE_LEDGER_PATH, load_config


def _load_entries(ledger_path: Path) -> list[dict[str, Any]]:
    if not ledger_path.is_file():
        return []
    text = ledger_path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    raw = json.loads(text)
    if isinstance(raw, list):
        return raw
    return list(raw.get("entries", []))


def _save_entries(entries: list[dict[str, Any]], ledger_path: Path) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = ledger_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps({"entries": entries}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp_path.replace(ledger_path)


def record_api_usage(
    kind: str,
    *,
    model: str,
    cost_usd: float,
    run_id: str = "",
    units: float = 1.0,
    detail: str = "",
    ledger_path: Path | None = None,
) -> dict[str, Any]:
    """API 호출 1건의 추정 비용을 장부에 atomic하게 누적 기록한다."""
    target = API_USAGE_LEDGER_PATH if ledger_path is None else ledger_path
    now = datetime.now(timezone.utc)
    entry = {
        "timestamp": now.isoformat(timespec="seconds"),
        "month": now.strftime("%Y-%m"),
        "run_id": run_id,
        "kind": kind,
        "model": model,
        "units": round(float(units), 3),
        "cost_usd": round(max(0.0, float(cost_usd)), 4),
        "detail": detail,
    }
    entries = _load_entries(target)
    entries.append(entry)
    _save_entries(entries, target)
    return entry


def summarize_usage(
    *,
    run_id: str | None = None,
    month: str | None = None,
    monthly_cap_usd: float | None = None,
    ledger_path: Path | None = None,
) -> dict[str, Any]:
    """실행(run_id)별·월간 누적 사용 요금과 로컬 예산 잔여액을 요약한다."""
    target = API_USAGE_LEDGER_PATH if ledger_path is None else ledger_path
    cap = load_config().monthly_soft_cap_usd if monthly_cap_usd is None else float(monthly_cap_usd)
    target_month = month or datetime.now(timezone.utc).strftime("%Y-%m")
    entries = _load_entries(target)

    month_entries = [e for e in entries if str(e.get("month") or "") == target_month]
    month_spent = round(sum(float(e.get("cost_usd") or 0.0) for e in month_entries), 4)
    month_remaining = round(max(0.0, cap - month_spent), 4)

    by_kind: dict[str, float] = {}
    for e in month_entries:
        k = str(e.get("kind") or "other")
        by_kind[k] = round(by_kind.get(k, 0.0) + float(e.get("cost_usd") or 0.0), 4)

    run_spent: float | None = None
    run_calls = 0
    if run_id is not None:
        matched = [e for e in entries if str(e.get("run_id") or "") == run_id]
        run_calls = len(matched)
        run_spent = round(sum(float(e.get("cost_usd") or 0.0) for e in matched), 4)

    return {
        "month": target_month,
        "monthly_cap_usd": round(cap, 2),
        "month_spent_usd": month_spent,
        "month_remaining_usd": month_remaining,
        "month_calls": len(month_entries),
        "by_kind_usd": by_kind,
        "run_id": run_id,
        "run_spent_usd": run_spent,
        "run_calls": run_calls,
    }


def format_usage_line(*, run_id: str | None = None, ledger_path: Path | None = None) -> str:
    """CLI 하단에 붙이는 1줄 추정 비용·잔여 예산 요약."""
    s = summarize_usage(run_id=run_id, ledger_path=ledger_path)
    run_part = f"이번 실행 ≈ ${s['run_spent_usd']:.2f} ({s['run_calls']}회) | " if run_id is not None else ""
    return (
        f"[COST] {run_part}이번 달({s['month']}) ≈ ${s['month_spent_usd']:.2f} / "
        f"상한 ${s['monthly_cap_usd']:.2f} (남은 추정 예산 ≈ ${s['month_remaining_usd']:.2f})"
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="로컬 API 사용 요금 · 잔여 예산 요약기")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_sum = sub.add_parser("summary", help="월간 및 특정 run_id 추정 사용량 출력")
    p_sum.add_argument("--run-id", default=None)
    p_sum.add_argument("--month", default=None, help="YYYY-MM")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.cmd == "summary":
        s = summarize_usage(run_id=args.run_id, month=args.month)
        print(f"=== API 사용량 추정 요약 ({s['month']}) ===")
        if s["run_id"] is not None:
            print(f"- 실행({s['run_id']}): ≈ ${s['run_spent_usd']:.2f} ({s['run_calls']}회 기록)")
        print(f"- 월 누적 추정 비용: ≈ ${s['month_spent_usd']:.2f} ({s['month_calls']}회 기록)")
        print(f"- 로컬 월 소프트 상한: ${s['monthly_cap_usd']:.2f}")
        print(f"- 남은 로컬 추정 예산: ≈ ${s['month_remaining_usd']:.2f}")
        if s["by_kind_usd"]:
            parts = ", ".join(f"{k}=${v:.2f}" for k, v in sorted(s["by_kind_usd"].items()))
            print(f"- 유형별: {parts}")
        print("- 무과금($0) 항목: edge-tts, FFmpeg, Pillow, YouTube Data API v3, Google News RSS")
        print("- 참고: 실제 Cloud Billing 잔액은 Google AI Studio Billing 콘솔에서 확인하세요.")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

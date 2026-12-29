"""인기 채널/쇼츠 훅·오프닝 자막 패턴 마이닝 및 누적 라이브러리(data/hook_library.json) CLI."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.config import DATA_DIR, load_config
from scripts.step1_collect import CollectError, collect_youtube_videos

HOOK_LIBRARY_PATH: Path = DATA_DIR / "hook_library.json"

HOOK_PATTERN_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("number", re.compile(r"\d+(?:[.,]\d+)?(?:조|억|만|천|원|년|월|일|세|가지|위|개|%|배|초)")),
    ("loss_aversion", re.compile(r"놓치|손해|모르면|날리|필수|절대|주의|금지|경고")),
    ("question", re.compile(r"\?|왜|어떻게|얼마|혹시|아세요|알고")),
    ("ranking", re.compile(r"1위|최고|TOP|베스트|추천|총정리", re.IGNORECASE)),
    ("urgency", re.compile(r"지금|당장|오늘|올해|내년|202\d")),
)


def classify_hook_patterns(text: str) -> list[str]:
    """제목·오프닝 자막에서 검증된 훅 유형 태그를 추출한다."""
    if not text:
        return []
    return [name for name, pattern in HOOK_PATTERN_RULES if pattern.search(text)]


def extract_opening_line(transcript: str, max_chars: int = 80) -> str:
    """자막 초반 1~2문장(0~5초 오프닝 훅)을 추출한다."""
    cleaned = re.sub(r"\s+", " ", (transcript or "")).strip()
    if not cleaned:
        return ""
    parts = re.split(r"(?<=[.?!])\s+", cleaned)
    opening = " ".join(parts[:2]).strip()
    return opening[:max_chars].strip()


def mine_hooks_from_videos(videos: list[dict[str, Any]], *, category: str) -> list[dict[str, Any]]:
    """수집된 인기 영상 목록에서 훅 패턴과 반응률 메타데이터를 추출한다."""
    entries: list[dict[str, Any]] = []
    for vid in videos:
        video_id = str(vid.get("video_id", "")).strip()
        title = str(vid.get("title", "")).strip()
        if not video_id or not title:
            continue
        views = int(vid.get("view_count", 0) or 0)
        likes = int(vid.get("like_count", 0) or 0)
        opening_line = extract_opening_line(str(vid.get("transcript", "")))
        patterns = classify_hook_patterns(f"{title} {opening_line}")
        entries.append(
            {
                "video_id": video_id,
                "category": category.strip(),
                "title": title,
                "channel_title": str(vid.get("channel_title", "")).strip(),
                "view_count": views,
                "like_count": likes,
                "engagement_rate": round(likes / max(views, 1), 4),
                "duration_sec": int(vid.get("duration_sec", 0) or 0),
                "hook_patterns": patterns,
                "opening_line": opening_line,
                "url": str(vid.get("url", "")).strip(),
            }
        )
    entries.sort(key=lambda item: item["view_count"], reverse=True)
    return entries


def load_hook_library(library_path: Path = HOOK_LIBRARY_PATH) -> dict[str, Any]:
    """누적 훅 패턴 라이브러리를 로드한다."""
    if not library_path.is_file():
        return {"updated_at": None, "entries": []}
    return json.loads(library_path.read_text(encoding="utf-8"))


def merge_and_save_hooks(
    new_entries: list[dict[str, Any]],
    *,
    library_path: Path = HOOK_LIBRARY_PATH,
) -> dict[str, Any]:
    """(category, video_id) 기준으로 중복을 병합하고 조회수 내림차순으로 atomic 저장한다."""
    existing = load_hook_library(library_path).get("entries") or []
    merged: dict[tuple[str, str], dict[str, Any]] = {
        (str(item.get("category", "")), str(item.get("video_id", ""))): item for item in existing
    }
    for entry in new_entries:
        key = (str(entry.get("category", "")), str(entry.get("video_id", "")))
        merged[key] = entry

    ordered = sorted(merged.values(), key=lambda item: int(item.get("view_count", 0)), reverse=True)
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "entries": ordered,
    }
    library_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = library_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp_path.replace(library_path)
    return payload


def get_top_hooks(
    *,
    category: str | None = None,
    limit: int = 5,
    library_path: Path = HOOK_LIBRARY_PATH,
) -> list[dict[str, Any]]:
    """카테고리(또는 전체) 기준 상위 조회수 훅 패턴을 반환한다."""
    entries = load_hook_library(library_path).get("entries") or []
    if category:
        target = category.strip().lower()
        entries = [item for item in entries if str(item.get("category", "")).strip().lower() == target]
    return entries[:limit]


def format_hooks_for_prompt(entries: list[dict[str, Any]]) -> str:
    """Step 2/3 프롬프트 주입용 검증 훅 참고 텍스트를 반환한다."""
    if not entries:
        return ""
    lines = ["[검증된 인기 쇼츠 훅·자막 패턴]"]
    for idx, item in enumerate(entries, start=1):
        tags = ", ".join(item.get("hook_patterns") or []) or "general"
        lines.append(
            f"{idx}. [{item.get('category', '')}] ({int(item.get('view_count', 0)):,}회 | 패턴: {tags}) {item.get('title', '')}"
        )
        if item.get("opening_line"):
            lines.append(f"   오프닝 자막: {item['opening_line']}")
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="인기 채널 쇼츠 훅·자막 패턴 마이닝 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_mine = sub.add_parser("mine", help="인기 채널/키워드 쇼츠에서 훅 패턴 추출 및 라이브러리 누적")
    p_mine.add_argument("--category", required=True, help="카테고리 태그 (예: senior, policy, finance)")
    p_mine.add_argument("--input", required=True, help="@핸들 | keyword:검색어 | YouTube URL")
    p_mine.add_argument("--max-results", type=int, default=10)
    p_mine.add_argument("--no-transcript", action="store_true")

    p_top = sub.add_parser("top", help="저장된 상위 훅 패턴 조회")
    p_top.add_argument("--category", help="필터할 카테고리 태그")
    p_top.add_argument("--limit", type=int, default=5)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "mine":
            cfg = load_config()
            collected = collect_youtube_videos(
                cfg.youtube_api_key,
                args.input,
                max_results=args.max_results,
                include_transcript=not args.no_transcript,
            )
            mined = mine_hooks_from_videos(collected.get("videos") or [], category=args.category)
            saved = merge_and_save_hooks(mined)
            print(
                f"[OK] 훅 패턴 {len(mined)}건 추출 및 병합 완료 (총 {len(saved['entries'])}건): {HOOK_LIBRARY_PATH}"
            )
            return 0
        top = get_top_hooks(category=args.category, limit=args.limit)
        print(format_hooks_for_prompt(top) or "[INFO] 저장된 훅 패턴이 없습니다.")
        return 0
    except (CollectError, ValueError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

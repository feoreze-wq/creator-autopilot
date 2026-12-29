"""Step 1: YouTube Shorts 3분기(@핸들 / keyword: / URL) 메타데이터 및 자막 수집기."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from youtube_transcript_api import YouTubeTranscriptApi

from schemas.run_state import load_run_state, save_run_state
from scripts.config import get_run_dir, load_config

COLLECT_REL_PATH: Path = Path("01_collect") / "videos.json"
ISO_DURATION_PATTERN = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")
VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
URL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"youtube\.com/shorts/([A-Za-z0-9_-]{11})"),
    re.compile(r"[?&]v=([A-Za-z0-9_-]{11})"),
    re.compile(r"youtu\.be/([A-Za-z0-9_-]{11})"),
)
MAX_SHORTS_DURATION_SEC: int = 65


class CollectError(RuntimeError):
    """YouTube 수집 실패."""


def parse_iso8601_duration_sec(iso_duration: str) -> int:
    """ISO-8601 duration 문자열(예: PT1M5S)을 초 단위 정수로 변환한다."""
    match = ISO_DURATION_PATTERN.match((iso_duration or "").strip())
    if not match:
        return 0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


def extract_youtube_video_id(raw_url: str) -> str | None:
    """YouTube URL 또는 11자 video_id에서 ID를 추출한다."""
    cleaned = raw_url.strip()
    if VIDEO_ID_PATTERN.match(cleaned):
        return cleaned
    for pattern in URL_PATTERNS:
        match = pattern.search(cleaned)
        if match:
            return match.group(1)
    return None


def detect_collect_branch(raw_input: str) -> tuple[str, str]:
    """입력을 handle / keyword / url 3분기로 판별한다."""
    cleaned = raw_input.strip()
    if not cleaned:
        raise CollectError("수집 입력값(--input)이 비어 있습니다.")
    if cleaned.startswith("@"):
        return ("handle", cleaned.lstrip("@"))
    if cleaned.lower().startswith("keyword:"):
        value = cleaned.split(":", 1)[1].strip()
        if not value:
            raise CollectError("keyword: 뒤에 검색어를 입력하세요.")
        return ("keyword", value)
    vid = extract_youtube_video_id(cleaned)
    if vid:
        return ("url", vid)
    return ("keyword", cleaned)


def _fetch_transcript(video_id: str) -> tuple[str, str | None]:
    try:
        fetched = YouTubeTranscriptApi().fetch(video_id, languages=("ko", "en"))
        text = " ".join(
            str(getattr(snippet, "text", snippet.get("text", "") if isinstance(snippet, dict) else "")).strip()
            for snippet in fetched
        ).strip()
        return (text, None)
    except Exception as exc:  # YouTube 자막 비활성/언어 미지원/네트워크 예외를 명시 기록
        return ("", f"{type(exc).__name__}: {exc}")


def collect_youtube_videos(
    api_key: str,
    raw_input: str,
    *,
    max_results: int = 5,
    include_transcript: bool = True,
    service: Any | None = None,
) -> dict[str, Any]:
    """3분기 입력으로 YouTube Shorts 메타데이터(및 선택적 자막)를 수집한다."""
    if service is None and not api_key.strip():
        raise CollectError("YOUTUBE_API_KEY가 비어 있습니다.")

    branch, target = detect_collect_branch(raw_input)
    yt = service if service is not None else build("youtube", "v3", developerKey=api_key.strip(), cache_discovery=False)

    try:
        if branch == "handle":
            ch_resp = yt.channels().list(part="contentDetails", forHandle=target).execute()
            ch_items = ch_resp.get("items") or []
            if not ch_items:
                raise CollectError(f"채널 핸들을 찾을 수 없습니다: @{target}")
            uploads_id = ch_items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
            pl_resp = (
                yt.playlistItems()
                .list(part="contentDetails", playlistId=uploads_id, maxResults=max_results * 3)
                .execute()
            )
            video_ids = [
                item["contentDetails"]["videoId"]
                for item in (pl_resp.get("items") or [])
                if item.get("contentDetails", {}).get("videoId")
            ]
        elif branch == "keyword":
            sr_resp = (
                yt.search()
                .list(
                    part="id",
                    q=target,
                    type="video",
                    videoDuration="short",
                    order="viewCount",
                    maxResults=max_results,
                )
                .execute()
            )
            video_ids = [
                item["id"]["videoId"]
                for item in (sr_resp.get("items") or [])
                if item.get("id", {}).get("videoId")
            ]
        else:
            video_ids = [target]

        if not video_ids:
            return {
                "branch": branch,
                "query": raw_input,
                "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "videos": [],
            }

        v_resp = (
            yt.videos()
            .list(part="snippet,contentDetails,statistics", id=",".join(video_ids[:50]))
            .execute()
        )
    except HttpError as exc:
        raise CollectError(f"YouTube API HTTP 오류: {exc.status_code} {exc.reason}") from exc

    videos: list[dict[str, Any]] = []
    for item in v_resp.get("items") or []:
        vid = str(item.get("id", "")).strip()
        snippet = item.get("snippet") or {}
        content = item.get("contentDetails") or {}
        stats = item.get("statistics") or {}
        duration_sec = parse_iso8601_duration_sec(str(content.get("duration", "")))
        if branch != "url" and duration_sec > MAX_SHORTS_DURATION_SEC:
            continue

        transcript = ""
        transcript_error: str | None = None
        if include_transcript and vid:
            transcript, transcript_error = _fetch_transcript(vid)

        videos.append(
            {
                "video_id": vid,
                "url": f"https://www.youtube.com/shorts/{vid}" if vid else "",
                "title": str(snippet.get("title", "")).strip(),
                "channel_title": str(snippet.get("channelTitle", "")).strip(),
                "published_at": str(snippet.get("publishedAt", "")).strip(),
                "duration_sec": duration_sec,
                "view_count": int(stats.get("viewCount", 0) or 0),
                "like_count": int(stats.get("likeCount", 0) or 0),
                "description": str(snippet.get("description", "")).strip()[:500],
                "transcript": transcript,
                "transcript_error": transcript_error,
            }
        )

    videos.sort(key=lambda v: v["view_count"], reverse=True)
    return {
        "branch": branch,
        "query": raw_input,
        "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "videos": videos[:max_results] if branch != "url" else videos,
    }


def save_collect_result(run_id: str, payload: dict[str, Any], runs_dir: Path | None = None) -> Path:
    """수집 결과를 runs/{run_id}/01_collect/videos.json에 atomic 저장한다."""
    out_path = get_run_dir(run_id, runs_dir=runs_dir) / COLLECT_REL_PATH
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp_path.replace(out_path)

    state = load_run_state(run_id, runs_dir=runs_dir)
    save_run_state(state.model_copy(update={"current_step": "step1_collect"}), runs_dir=runs_dir)
    return out_path


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Step 1 YouTube Shorts 3분기 수집기")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--input", required=True, help="@핸들 | keyword:검색어 | YouTube URL")
    parser.add_argument("--max-results", type=int, default=5)
    parser.add_argument("--no-transcript", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    cfg = load_config()
    try:
        payload = collect_youtube_videos(
            cfg.youtube_api_key,
            args.input,
            max_results=args.max_results,
            include_transcript=not args.no_transcript,
        )
        out_path = save_collect_result(args.run_id, payload)
        print(f"[OK] Step 1 수집 완료 ({len(payload['videos'])}건, branch={payload['branch']}): {out_path}")
        return 0
    except (CollectError, ValueError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Step 4 Gemini Omni API 영상 클립 생성기 (Style Bible · 마지막 프레임 체이닝 · 예산 가드)."""

from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import requests
from google import genai
from google.genai.errors import APIError

from schemas.storyboard import Storyboard
from scripts.config import (
    FULL_OMNI_MAX_CLIPS_PER_RUN,
    FULL_OMNI_MAX_RUN_BUDGET_USD,
    IMAGE_SUFFIXES,
    OMNI_MAX_INTERACTION_CHAIN_LEN,
    OMNI_MIN_CLIP_SEC,
    get_run_dir,
    load_config,
)
from scripts.usage_tracker import format_usage_line, record_api_usage

OMNI_INBOX_REL_PATH: Path = Path("04_assets") / "omni_inbox"


class OmniError(RuntimeError):
    """Omni API 영상 생성 또는 예산 가드 실패."""


def _probe_video_duration_sec(video_path: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    if result.returncode != 0:
        return 0.0
    try:
        return max(0.0, float(result.stdout.strip() or 0.0))
    except ValueError:
        return 0.0


def _trim_extended_tail(raw_video: Path, start_sec: float, out_path: Path) -> None:
    """previous_interaction_id 누적 연장 영상에서 새로 생성된 꼬리 구간만 추출한다."""
    result = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{start_sec:.3f}",
            "-i",
            str(raw_video),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-c:a",
            "aac",
            "-ar",
            "44100",
            "-ac",
            "2",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    if result.returncode != 0:
        raise OmniError(f"Omni 연장 구간 분리 실패({out_path}): {result.stderr.strip()}")


def extract_last_frame(video_path: Path, out_image_path: Path) -> Path:
    """직전 컷 영상의 마지막 프레임을 JPEG로 추출해 연속성 참조 이미지로 사용한다."""
    out_image_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-sseof",
            "-0.15",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(out_image_path),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0 or not out_image_path.is_file():
        raise OmniError(f"마지막 프레임 추출 실패({video_path}): {result.stderr.strip()}")
    return out_image_path


def compose_continuous_prompt(
    cut_prompt: str,
    *,
    style_bible: str = "",
    has_prev_frame: bool = False,
    voice_tone: str = "",
) -> str:
    """공통 화풍 바이블·직전 프레임 연속성·시나리오 말투/연기 톤 지시문을 결합한다."""
    parts: list[str] = []
    if style_bible.strip():
        parts.append(f"Consistent visual style bible: {style_bible.strip()}.")
    if has_prev_frame:
        parts.append(
            "Continue seamlessly from the attached previous frame maintaining exact character, lighting, palette, and camera mood."
        )
    if voice_tone.strip():
        parts.append(f"Voice acting & speech tone direction: {voice_tone.strip()}.")
    parts.append(cut_prompt.strip())
    return " ".join(parts)


def estimate_omni_cost_usd(cut_durations: list[float], cost_per_sec: float) -> float:
    """대상 컷 총 길이 기반 예상 Omni 비용(USD)을 계산한다."""
    return round(sum(max(0.0, d) for d in cut_durations) * cost_per_sec, 4)


def _find_keyframe_image(images_dir: Path, cut_id: str) -> Path | None:
    for ext in IMAGE_SUFFIXES:
        candidate = images_dir / f"{cut_id}{ext}"
        if candidate.is_file():
            return candidate
    return None


def _extract_bytes_from_video_obj(video_obj: Any, api_key: str = "") -> bytes | None:
    if video_obj is None:
        return None
    data = getattr(video_obj, "data", None)
    if data:
        if isinstance(data, bytes):
            return data
        if isinstance(data, str):
            return base64.b64decode(data)
    uri = getattr(video_obj, "uri", None)
    if uri:
        headers = {"x-goog-api-key": api_key} if api_key else {}
        resp = requests.get(str(uri), headers=headers, timeout=60)
        resp.raise_for_status()
        return resp.content
    return None


def _extract_video_bytes(interaction: Any, api_key: str = "") -> bytes:
    extracted = _extract_bytes_from_video_obj(getattr(interaction, "output_video", None), api_key=api_key)
    if extracted:
        return extracted
    for step in getattr(interaction, "steps", None) or []:
        extracted = _extract_bytes_from_video_obj(getattr(step, "output_video", None), api_key=api_key)
        if extracted:
            return extracted
        for output in getattr(step, "outputs", None) or []:
            out_type = str(getattr(output, "type", "") or "").lower()
            mime = str(getattr(output, "mime_type", "") or "").lower()
            if out_type == "video" or "video" in mime:
                extracted = _extract_bytes_from_video_obj(output, api_key=api_key)
                if extracted:
                    return extracted
    raise OmniError("Omni Interactions 응답에 비디오 데이터(output_video)가 포함되지 않았습니다.")


def generate_omni_clips(
    run_id: str,
    *,
    runs_dir: Path | None = None,
    api_key: str | None = None,
    model_name: str | None = None,
    only_cuts: list[str] | None = None,
    force: bool = False,
    allow_full_omni: bool = False,
    client: Any | None = None,
) -> list[Path]:
    """예산 가드·화풍 바이블·직전 프레임 체이닝을 적용해 Omni 클립을 생성한다."""
    cfg = load_config()
    resolved_key = (cfg.gemini_api_key if api_key is None else api_key).strip()
    resolved_model = (cfg.gemini_video_model if model_name is None else model_name).strip()
    target_set = {c.strip() for c in only_cuts if c.strip()} if only_cuts else None

    run_dir = get_run_dir(run_id, runs_dir=runs_dir)
    board_path = run_dir / "03_storyboard.json"
    if not board_path.is_file():
        raise OmniError(f"스토리보드 파일이 없습니다: {board_path}")
    board = Storyboard.model_validate(json.loads(board_path.read_text(encoding="utf-8")))

    omni_dir = run_dir / OMNI_INBOX_REL_PATH
    omni_dir.mkdir(parents=True, exist_ok=True)
    images_dir = run_dir / "04_assets" / "images"

    to_generate = []
    for cut in board.cuts:
        if target_set is not None and cut.cut_id not in target_set:
            continue
        out_path = omni_dir / f"{cut.cut_id}.mp4"
        if cut.locked and out_path.is_file():
            continue
        if not force and out_path.is_file():
            continue
        to_generate.append(cut)

    is_full_omni = allow_full_omni
    locked_anchor_ref: Path | None = None
    run_cfg_path = run_dir / "00_run_config.json"
    if run_cfg_path.is_file():
        run_cfg_data = json.loads(run_cfg_path.read_text(encoding="utf-8"))
        if not is_full_omni and str(run_cfg_data.get("engine_preset") or "") == "omni_api":
            is_full_omni = True
        anchor_id = str(run_cfg_data.get("locked_anchor_id") or "").strip()
        if anchor_id:
            from scripts.character_forge import resolve_anchor_image

            locked_anchor_ref = resolve_anchor_image(anchor_id)

    max_clips = (
        max(cfg.max_video_clips_per_run, FULL_OMNI_MAX_CLIPS_PER_RUN)
        if is_full_omni
        else cfg.max_video_clips_per_run
    )
    max_budget = (
        min(cfg.monthly_soft_cap_usd, max(cfg.max_run_budget_usd, FULL_OMNI_MAX_RUN_BUDGET_USD))
        if is_full_omni
        else cfg.max_run_budget_usd
    )

    if len(to_generate) > max_clips:
        raise OmniError(
            f"요청 클립 수({len(to_generate)}개)가 실행 상한(MAX_VIDEO_CLIPS_PER_RUN={max_clips})을 초과했습니다."
        )
    estimated_cost = estimate_omni_cost_usd(
        [c.duration_sec for c in to_generate],
        cfg.omni_cost_per_clip_usd,
    )
    if estimated_cost > max_budget:
        raise OmniError(
            f"예상 Omni 비용(${estimated_cost:.2f})이 실행 예산 상한(MAX_RUN_BUDGET_USD=${max_budget:.2f})을 초과했습니다."
        )

    if not to_generate:
        return []
    if client is None and not resolved_key:
        raise OmniError("GEMINI_API_KEY가 비어 있습니다.")

    genai_client = client if client is not None else genai.Client(api_key=resolved_key)
    generated: list[Path] = []
    prev_cut_id_map = {
        board.cuts[i].cut_id: (board.cuts[i - 1].cut_id if i > 0 else None)
        for i in range(len(board.cuts))
    }

    prev_interaction_id: str | None = None
    prev_cumulative_sec: float = 0.0
    chain_len: int = 0

    for cut in to_generate:
        if chain_len >= OMNI_MAX_INTERACTION_CHAIN_LEN:
            prev_interaction_id = None
            prev_cumulative_sec = 0.0
            chain_len = 0
        ref_image_path: Path | None = _find_keyframe_image(images_dir, cut.cut_id)
        prev_cut_id = prev_cut_id_map.get(cut.cut_id)
        has_prev_frame = False
        if ref_image_path is not None:
            # 컷별 승인 키프레임이 존재하면 이전 장면 연장 대신 해당 키프레임에서 직접 애니메이트한다
            prev_interaction_id = None
            prev_cumulative_sec = 0.0
            chain_len = 0
        elif cut.new_scene:
            # 장소·소품이 바뀌는 새 씬은 이전 컷 마지막 프레임 체이닝을 차단하고 캐릭터 앵커만 참조한다
            prev_interaction_id = None
            prev_cumulative_sec = 0.0
            chain_len = 0
            if locked_anchor_ref is not None:
                ref_image_path = locked_anchor_ref
        else:
            if prev_cut_id:
                prev_video = omni_dir / f"{prev_cut_id}.mp4"
                if prev_video.is_file():
                    ref_image_path = extract_last_frame(
                        prev_video,
                        omni_dir / f".{prev_cut_id}_last.jpg",
                    )
                    has_prev_frame = True
            if ref_image_path is None and locked_anchor_ref is not None:
                ref_image_path = locked_anchor_ref

        full_prompt = compose_continuous_prompt(
            cut.visual_prompt,
            style_bible=board.visual_style_bible,
            has_prev_frame=has_prev_frame or prev_interaction_id is not None,
            voice_tone=(cut.voice_tone or board.speech_tone or ""),
        )
        input_items: list[dict[str, Any]] = [{"type": "text", "text": full_prompt}]
        if ref_image_path is not None:
            mime = "image/jpeg" if ref_image_path.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
            input_items.append(
                {
                    "type": "image",
                    "data": base64.b64encode(ref_image_path.read_bytes()).decode("ascii"),
                    "mime_type": mime,
                }
            )

        kwargs: dict[str, Any] = {
            "model": resolved_model,
            "input": input_items,
            "response_format": {
                "type": "video",
                "aspect_ratio": "9:16",
                "resolution": cfg.omni_video_resolution,
                "duration": f"{max(OMNI_MIN_CLIP_SEC, int(round(cut.duration_sec)))}s",
            },
        }
        if prev_interaction_id:
            kwargs["previous_interaction_id"] = prev_interaction_id

        try:
            interaction = genai_client.interactions.create(**kwargs)
            deadline = time.monotonic() + 180.0
            while str(getattr(interaction, "status", "") or "").lower() in {"in_progress", "running", "pending"}:
                if time.monotonic() > deadline:
                    raise OmniError(f"Omni 클립 생성 타임아웃({cut.cut_id}): {getattr(interaction, 'id', '')}")
                time.sleep(3.0)
                interaction = genai_client.interactions.get(interaction.id)
        except (APIError, RuntimeError, OSError, requests.RequestException) as exc:
            raise OmniError(f"Omni 클립 생성 실패({cut.cut_id}, {resolved_model}): {exc}") from exc

        out_path = omni_dir / f"{cut.cut_id}.mp4"
        try:
            video_bytes = _extract_video_bytes(interaction, api_key=resolved_key)
        except (requests.RequestException, ValueError) as exc:
            raise OmniError(f"Omni 비디오 다운로드 실패({cut.cut_id}): {exc}") from exc
        used_prev_id = bool(kwargs.get("previous_interaction_id"))
        if used_prev_id and prev_cumulative_sec > 0.0:
            raw_path = omni_dir / f".{cut.cut_id}_cumulative.mp4"
            raw_path.write_bytes(video_bytes)
            total_sec = _probe_video_duration_sec(raw_path)
            if total_sec > prev_cumulative_sec + 1.0:
                _trim_extended_tail(raw_path, prev_cumulative_sec, out_path)
                prev_cumulative_sec = total_sec
            else:
                raw_path.replace(out_path)
                prev_cumulative_sec = total_sec or prev_cumulative_sec
            raw_path.unlink(missing_ok=True)
        else:
            out_path.write_bytes(video_bytes)
            prev_cumulative_sec = _probe_video_duration_sec(out_path)
        prev_interaction_id = getattr(interaction, "id", None) or prev_interaction_id
        chain_len += 1
        if client is None:
            clip_sec = max(OMNI_MIN_CLIP_SEC, int(round(cut.duration_sec)))
            record_api_usage(
                "omni",
                model=resolved_model,
                cost_usd=estimate_omni_cost_usd([float(clip_sec)], cfg.omni_cost_per_clip_usd),
                run_id=run_id,
                units=float(clip_sec),
                detail=cut.cut_id,
            )
        print(
            f"[OK] {cut.cut_id} Omni 생성 완료 (chaining={has_prev_frame}, prev_id={used_prev_id}): {out_path}"
        )
        generated.append(out_path)

    return generated


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Gemini Omni API 연속성 영상 클립 생성기")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--cuts", help="쉼표로 구분된 cut_id 목록 (예: cut_01,cut_02)")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--full-omni", action="store_true", help="전 컷 Omni 실행 상한(최대 10컷·$5.50) 허용")
    parser.add_argument("--model", help="Omni 모델명 오버라이드")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    only_cuts = [c.strip() for c in args.cuts.split(",") if c.strip()] if args.cuts else None
    try:
        paths = generate_omni_clips(
            args.run_id,
            model_name=args.model,
            only_cuts=only_cuts,
            force=args.force,
            allow_full_omni=args.full_omni,
        )
        print(f"[OK] 총 {len(paths)}컷 Omni 클립 생성 완료")
        print(format_usage_line(run_id=args.run_id))
        return 0
    except (OmniError, ValueError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

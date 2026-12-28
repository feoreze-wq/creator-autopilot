"""Step 4 GEMINI_API_KEY 기반 9:16 키프레임 이미지 생성기 (locked 컷 캐시 보호)."""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types
from google.genai.errors import APIError
from PIL import Image

from schemas.storyboard import Storyboard
from scripts.config import (
    DEFAULT_GEMINI_IMAGE_MODEL,
    FALLBACK_GEMINI_IMAGE_MODEL,
    IMAGE_COST_BY_MODEL_USD,
    IMAGE_SUFFIXES,
    get_run_dir,
    load_config,
)
from scripts.usage_tracker import format_usage_line, record_api_usage


class ImageGenError(RuntimeError):
    """Gemini API 이미지 생성 실패."""


def _existing_cut_image(images_dir: Path, cut_id: str) -> Path | None:
    for ext in IMAGE_SUFFIXES:
        candidate = images_dir / f"{cut_id}{ext}"
        if candidate.is_file():
            return candidate
    return None


def _extract_image_bytes(response: Any) -> bytes:
    candidates = getattr(response, "candidates", None) or []
    for candidate in candidates:
        content = getattr(candidate, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline = getattr(part, "inline_data", None)
            data = getattr(inline, "data", None) if inline is not None else None
            if data:
                return bytes(data)
    raise ImageGenError("Gemini 응답에 이미지 데이터(inline_data)가 포함되지 않았습니다.")


def generate_cut_image(
    prompt: str,
    out_path: Path,
    *,
    api_key: str,
    model_name: str = DEFAULT_GEMINI_IMAGE_MODEL,
    aspect_ratio: str = "9:16",
    ref_image_path: Path | None = None,
    ref_image_paths: list[Path] | None = None,
    run_id: str = "",
    track_usage: bool | None = None,
    client: Any | None = None,
) -> Path:
    """단일 컷 프롬프트를 GEMINI_API_KEY로 JPEG 이미지로 생성한다 (단일/다중 참조 이미지 지원)."""
    if client is None and not api_key.strip():
        raise ImageGenError("GEMINI_API_KEY가 비어 있습니다.")

    genai_client = client if client is not None else genai.Client(api_key=api_key.strip())
    config = types.GenerateContentConfig(
        response_modalities=["IMAGE"],
        image_config=types.ImageConfig(aspect_ratio=aspect_ratio),
    )
    resolved_refs: list[Path] = []
    seen_refs: set[Path] = set()
    for candidate in [ref_image_path, *(ref_image_paths or [])]:
        if candidate is not None and candidate.is_file():
            key = candidate.resolve()
            if key not in seen_refs:
                resolved_refs.append(candidate)
                seen_refs.add(key)

    contents: Any = prompt
    if resolved_refs:
        parts: list[Any] = [prompt]
        for ref_p in resolved_refs:
            mime = "image/jpeg" if ref_p.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
            parts.append(types.Part.from_bytes(data=ref_p.read_bytes(), mime_type=mime))
        contents = parts
    used_model = model_name
    try:
        response = genai_client.models.generate_content(
            model=model_name,
            contents=contents,
            config=config,
        )
    except (APIError, RuntimeError, OSError) as exc:
        if model_name != FALLBACK_GEMINI_IMAGE_MODEL:
            print(
                f"[WARN] {model_name} 실패({exc}), 폴백 모델({FALLBACK_GEMINI_IMAGE_MODEL})로 재시도합니다.",
                file=sys.stderr,
            )
            used_model = FALLBACK_GEMINI_IMAGE_MODEL
            try:
                response = genai_client.models.generate_content(
                    model=FALLBACK_GEMINI_IMAGE_MODEL,
                    contents=contents,
                    config=config,
                )
            except (APIError, RuntimeError, OSError) as fallback_exc:
                raise ImageGenError(
                    f"Gemini 이미지 생성 API 오류({model_name} → {FALLBACK_GEMINI_IMAGE_MODEL}): {fallback_exc}"
                ) from fallback_exc
        else:
            raise ImageGenError(f"Gemini 이미지 생성 API 오류({model_name}): {exc}") from exc

    raw_bytes = _extract_image_bytes(response)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(io.BytesIO(raw_bytes)) as img:
        img.convert("RGB").save(out_path, format="JPEG", quality=92)
    should_track = (client is None) if track_usage is None else track_usage
    if should_track:
        record_api_usage(
            "image",
            model=used_model,
            cost_usd=IMAGE_COST_BY_MODEL_USD.get(used_model, 0.04),
            run_id=run_id,
            detail=out_path.name,
        )
    return out_path


def generate_images_for_storyboard(
    run_id: str,
    *,
    runs_dir: Path | None = None,
    api_key: str | None = None,
    model_name: str | None = None,
    only_cuts: list[str] | None = None,
    force: bool = False,
    client: Any | None = None,
) -> list[Path]:
    """03_storyboard.json의 컷 이미지를 생성한다 (locked 컷 캐시 보호, --cuts 부분 패치 지원)."""
    cfg = load_config()
    resolved_key = (cfg.gemini_api_key if api_key is None else api_key).strip()
    resolved_model = (cfg.gemini_image_model if model_name is None else model_name).strip()
    target_set = {c.strip() for c in only_cuts if c.strip()} if only_cuts else None

    run_dir = get_run_dir(run_id, runs_dir=runs_dir)
    board_path = run_dir / "03_storyboard.json"
    if not board_path.is_file():
        raise ImageGenError(f"스토리보드 파일이 없습니다: {board_path}")

    board = Storyboard.model_validate(json.loads(board_path.read_text(encoding="utf-8")))
    images_dir = run_dir / "04_assets" / "images"
    images_dir.mkdir(parents=True, exist_ok=True)

    anchor_ref_path: Path | None = None
    run_cfg_path = run_dir / "00_run_config.json"
    if run_cfg_path.is_file():
        from scripts.character_forge import resolve_anchor_image

        anchor_id = str((json.loads(run_cfg_path.read_text(encoding="utf-8")) or {}).get("locked_anchor_id") or "").strip()
        if anchor_id:
            anchor_ref_path = resolve_anchor_image(anchor_id)

    genai_client = client if client is not None else genai.Client(api_key=resolved_key)
    generated: list[Path] = []

    for cut in board.cuts:
        if target_set is not None and cut.cut_id not in target_set:
            continue
        existing = _existing_cut_image(images_dir, cut.cut_id)
        if cut.locked and existing is not None:
            print(f"[SKIP] {cut.cut_id}: locked=true 기존 캐시 유지 ({existing.name})")
            continue
        if not force and existing is not None:
            print(f"[SKIP] {cut.cut_id}: 기존 이미지 유지 ({existing.name})")
            continue

        out_path = images_dir / f"{cut.cut_id}.jpg"
        generate_cut_image(
            cut.visual_prompt,
            out_path,
            api_key=resolved_key,
            model_name=resolved_model,
            ref_image_path=anchor_ref_path,
            run_id=run_id,
            track_usage=(client is None),
            client=genai_client,
        )
        print(f"[OK] {cut.cut_id} 생성 완료 ({resolved_model}): {out_path}")
        generated.append(out_path)

    return generated


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="GEMINI_API_KEY 기반 컷 이미지 생성기")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--cuts", help="쉼표로 구분된 생성 대상 cut_id 목록 (예: cut_02,cut_03)")
    parser.add_argument("--force", action="store_true", help="locked가 아닌 기존 이미지 덮어쓰기")
    parser.add_argument("--model", help="사용할 Gemini 이미지 모델명 오버라이드")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    only_cuts = [c.strip() for c in args.cuts.split(",") if c.strip()] if args.cuts else None
    try:
        paths = generate_images_for_storyboard(
            args.run_id,
            model_name=args.model,
            only_cuts=only_cuts,
            force=args.force,
        )
        print(f"[OK] 총 {len(paths)}컷 이미지 생성 완료")
        print(format_usage_line(run_id=args.run_id))
        return 0
    except (ImageGenError, ValueError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

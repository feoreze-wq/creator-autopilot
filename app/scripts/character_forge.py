"""텍스트 기반 채널 메인 캐릭터(IP) 생성·잠금 및 조회 CLI (assets/locked_anchors/)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from schemas.anchor import AnchorPack, AssetType, CharacterCard
from scripts.config import IMAGE_SUFFIXES, LOCKED_ANCHORS_DIR, PROJECT_ROOT, VisualStyle, load_config, resolve_visual_style_bible
from scripts.step4_image import ImageGenError, generate_cut_image

CHARACTER_CARD_FILENAME = "character_card.json"


class CharacterForgeError(RuntimeError):
    """메인 캐릭터 앵커 생성/잠금 실패."""


def _validate_anchor_id(anchor_id: str) -> str:
    cleaned = (anchor_id or "").strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned or cleaned in {".", ".."}:
        raise ValueError(f"유효하지 않은 anchor_id 입니다: {anchor_id!r}")
    return cleaned


def list_locked_characters(*, anchors_dir: Path | None = None) -> list[CharacterCard]:
    """잠긴 채널 메인 캐릭터 카드 목록을 반환한다."""
    base = LOCKED_ANCHORS_DIR if anchors_dir is None else anchors_dir
    if not base.is_dir():
        return []
    cards: list[CharacterCard] = []
    for card_path in sorted(base.glob(f"*/{CHARACTER_CARD_FILENAME}")):
        cards.append(CharacterCard.model_validate(json.loads(card_path.read_text(encoding="utf-8"))))
    return cards


def resolve_anchor_image(anchor_id: str, *, anchors_dir: Path | None = None) -> Path | None:
    """anchor_id에 해당하는 대표 참조 이미지 경로를 반환한다."""
    safe_id = _validate_anchor_id(anchor_id)
    base = LOCKED_ANCHORS_DIR if anchors_dir is None else anchors_dir
    anchor_folder = base / safe_id
    if not anchor_folder.is_dir():
        return None
    card_path = anchor_folder / CHARACTER_CARD_FILENAME
    if card_path.is_file():
        card = CharacterCard.model_validate(json.loads(card_path.read_text(encoding="utf-8")))
        raw_primary = Path(card.anchor_pack.original_image_path)
        primary = raw_primary if raw_primary.is_absolute() else (PROJECT_ROOT / raw_primary)
        if primary.is_file():
            return primary
        local_fallback = anchor_folder / raw_primary.name
        if local_fallback.is_file():
            return local_fallback
    for ext in IMAGE_SUFFIXES:
        for stem in ("sheet", "original"):
            candidate = anchor_folder / f"{stem}{ext}"
            if candidate.is_file():
                return candidate
    return None


def forge_character(
    anchor_id: str,
    *,
    name: str,
    appearance_prompt: str,
    role: str = "",
    personality: str = "",
    speech_style: str = "",
    visual_style: VisualStyle = VisualStyle.webtoon_2d,
    qa_score: int = 90,
    anchors_dir: Path | None = None,
    api_key: str | None = None,
    model_name: str | None = None,
    client: Any | None = None,
) -> CharacterCard:
    """텍스트 설명으로 채널 메인 캐릭터 시트 이미지를 생성하고 character_card.json과 함께 잠근다."""
    safe_id = _validate_anchor_id(anchor_id)
    cfg = load_config()
    resolved_key = (cfg.gemini_api_key if api_key is None else api_key).strip()
    resolved_model = (cfg.gemini_image_model if model_name is None else model_name).strip()

    base = LOCKED_ANCHORS_DIR if anchors_dir is None else anchors_dir
    anchor_folder = base / safe_id
    anchor_folder.mkdir(parents=True, exist_ok=True)
    sheet_path = anchor_folder / "sheet.jpg"

    style_bible = resolve_visual_style_bible(visual_style)
    full_prompt = (
        f"Clean character reference sheet on neutral pastel studio background showing front view and expressive reaction. "
        f"{style_bible}. {appearance_prompt.strip()}. No text, no labels, no watermarks."
    )
    try:
        generate_cut_image(
            full_prompt,
            sheet_path,
            api_key=resolved_key,
            model_name=resolved_model,
            aspect_ratio="1:1",
            client=client,
        )
    except ImageGenError as exc:
        raise CharacterForgeError(f"메인 캐릭터 시트 생성 실패({safe_id}): {exc}") from exc

    try:
        stored_sheet_path = str(sheet_path.resolve().relative_to(PROJECT_ROOT.resolve()))
    except ValueError:
        stored_sheet_path = str(sheet_path)
    pack = AnchorPack(
        anchor_id=safe_id,
        asset_type=AssetType.character,
        original_image_path=stored_sheet_path,
        generated_sheet_paths=[stored_sheet_path],
        qa_score=qa_score,
        locked=True,
        notes=f"{name} ({role})" if role else name,
    )
    card = CharacterCard(
        anchor_id=safe_id,
        name=name,
        role=role,
        appearance_prompt=appearance_prompt.strip(),
        personality=personality,
        speech_style=speech_style,
        visual_style=visual_style.value,
        anchor_pack=pack,
    )
    card_path = anchor_folder / CHARACTER_CARD_FILENAME
    tmp_path = card_path.with_suffix(".json.tmp")
    tmp_path.write_text(card.model_dump_json(indent=2) + "\n", encoding="utf-8")
    tmp_path.replace(card_path)
    return card


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="채널 메인 캐릭터(IP) 생성·잠금 관리자")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="잠긴 메인 캐릭터 목록 출력")

    p_create = sub.add_parser("create", help="텍스트로 새 메인 캐릭터 시트 생성 및 잠금")
    p_create.add_argument("--anchor-id", required=True)
    p_create.add_argument("--name", required=True)
    p_create.add_argument("--prompt", required=True, help="영문 캐릭터 외형 설명")
    p_create.add_argument("--role", default="")
    p_create.add_argument("--personality", default="")
    p_create.add_argument("--speech-style", default="")
    p_create.add_argument("--visual-style", choices=[v.value for v in VisualStyle], default=VisualStyle.webtoon_2d.value)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.cmd == "list":
            cards = list_locked_characters()
            if not cards:
                print("[INFO] 잠긴 메인 캐릭터가 없습니다. 'character_forge create'로 채널 IP를 먼저 만들어 보세요.")
                return 0
            for c in cards:
                print(f"- {c.anchor_id}: {c.name} ({c.visual_style}) — {c.role or '메인 캐릭터'}")
            return 0
        if args.cmd == "create":
            card = forge_character(
                args.anchor_id,
                name=args.name,
                appearance_prompt=args.prompt,
                role=args.role,
                personality=args.personality,
                speech_style=args.speech_style,
                visual_style=VisualStyle(args.visual_style),
            )
            print(f"[ALL PASS] 메인 캐릭터 잠금 완료: {card.anchor_id} -> {card.anchor_pack.original_image_path}")
            return 0
        return 1
    except (CharacterForgeError, ValueError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

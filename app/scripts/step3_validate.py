"""Step 3: 스토리보드(03_storyboard.json) 엄격 규격 검증기."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from pydantic import ValidationError

from schemas.anchor import AnchorPack, AssetType, CharacterCard
from schemas.run_config import RunConfig
from schemas.run_state import load_run_state, save_run_state
from schemas.series import ContentPurpose
from schemas.storyboard import Storyboard
from scripts.config import (
    CUT_MAX_EFFECTIVE_SEC,
    CUT_MIN_EFFECTIVE_SEC,
    LOCKED_ANCHORS_DIR,
    ContentStyle,
    get_run_dir,
)

STORYBOARD_FILENAME: str = "03_storyboard.json"
RUN_CONFIG_FILENAME: str = "00_run_config.json"
HANGUL_PATTERN = re.compile(r"[가-힣]")
INFO_KEYWORDS: tuple[str, ...] = ("주의", "조건", "신청", "확인", "방법", "한도", "기준", "절약", "혜택")
MARKETING_CTA_KEYWORDS: tuple[str, ...] = ("링크", "프로필", "신청", "문의", "댓글", "저장", "확인", "지금")


def validate_storyboard_file(
    run_id: str,
    *,
    runs_dir: Path | None = None,
    anchors_dir: Path | None = None,
) -> tuple[bool, list[str], list[str]]:
    """03_storyboard.json을 스키마·채널 규칙·앵커 제약 기준으로 검증한다."""
    errors: list[str] = []
    warnings: list[str] = []
    run_dir = get_run_dir(run_id, runs_dir=runs_dir)
    board_path = run_dir / STORYBOARD_FILENAME

    if not board_path.is_file():
        return (False, [f"스토리보드 파일이 없습니다: {board_path}"], [])

    try:
        raw_board = json.loads(board_path.read_text(encoding="utf-8"))
        board = Storyboard.model_validate(raw_board)
    except json.JSONDecodeError as exc:
        return (False, [f"JSON 파싱 실패({board_path}): {exc}"], [])
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", ()))
            errors.append(f"스키마 오류({loc}): {err.get('msg', '')}")
        return (False, errors, warnings)

    if board.run_id != run_id:
        errors.append(f"storyboard.run_id({board.run_id!r})가 요청 run_id({run_id!r})와 다릅니다.")

    if not board.hook_text.strip():
        errors.append("hook_text가 비어 있습니다(0~3초 훅 필수).")

    first_cut = board.cuts[0]
    if first_cut.duration_sec > CUT_MAX_EFFECTIVE_SEC:
        errors.append(
            f"첫 컷({first_cut.cut_id}) 길이({first_cut.duration_sec}초)는 훅 유지를 위해 "
            f"{CUT_MAX_EFFECTIVE_SEC}초 이하이어야 합니다."
        )

    if board.content_style == ContentStyle.breaking and "·" in board.hook_text:
        errors.append("breaking 스타일의 hook_text에 BlackHanSans 미지원 기호('·')가 포함되었습니다 ('/' 사용 권장).")

    forbidden_angles: list[str] = []
    run_cfg: RunConfig | None = None
    run_cfg_path = run_dir / RUN_CONFIG_FILENAME
    if run_cfg_path.is_file():
        try:
            run_cfg = RunConfig.model_validate(json.loads(run_cfg_path.read_text(encoding="utf-8")))
            if run_cfg.locked_anchor_id:
                anchor_base = LOCKED_ANCHORS_DIR if anchors_dir is None else anchors_dir
                anchor_path = anchor_base / f"{run_cfg.locked_anchor_id}.json"
                card_path = anchor_base / run_cfg.locked_anchor_id / "character_card.json"
                anchor: AnchorPack | None = None
                if anchor_path.is_file():
                    anchor = AnchorPack.model_validate(
                        json.loads(anchor_path.read_text(encoding="utf-8"))
                    )
                elif card_path.is_file():
                    anchor = CharacterCard.model_validate(
                        json.loads(card_path.read_text(encoding="utf-8"))
                    ).anchor_pack
                if anchor is not None and anchor.asset_type == AssetType.product:
                    forbidden_angles = [a.lower() for a in anchor.forbidden_angles]
        except (json.JSONDecodeError, ValidationError, OSError) as exc:
            warnings.append(f"참조 설정/앵커 로드 경고: {exc}")

    if run_cfg is not None and run_cfg.purpose is not None:
        all_script_text = " ".join(
            f"{c.narration} {' '.join(c.subtitle_lines)}" for c in board.cuts
        )
        if run_cfg.purpose == ContentPurpose.info:
            if not re.search(r"\d", all_script_text):
                errors.append("info 목적 영상에는 최소 1개 이상의 구체적 수치(숫자)가 포함되어야 합니다.")
            if not any(kw in all_script_text for kw in INFO_KEYWORDS):
                errors.append(f"info 목적 영상에는 실전 안내 키워드({', '.join(INFO_KEYWORDS)} 중 1개)가 필요합니다.")
        elif run_cfg.purpose == ContentPurpose.marketing:
            tail_text = " ".join(
                f"{c.narration} {' '.join(c.subtitle_lines)}" for c in board.cuts[-2:]
            )
            if not any(kw in tail_text for kw in MARKETING_CTA_KEYWORDS):
                errors.append("marketing 목적 영상의 마지막 2컷에는 행동 유도(CTA) 문구가 포함되어야 합니다.")
        elif run_cfg.purpose == ContentPurpose.story and len(board.cuts) < 8:
            errors.append(f"story 목적 영상은 기승전결 호흡을 위해 최소 8컷 이상 권장/필수입니다 (현재 {len(board.cuts)}컷).")

    for cut in board.cuts:
        if HANGUL_PATTERN.search(cut.visual_prompt):
            errors.append(
                f"{cut.cut_id}: visual_prompt에 한글이 포함되어 있습니다(영상 생성 모델 내 한글 렌더링 금지)."
            )

        lowered_prompt = cut.visual_prompt.lower()
        for angle in forbidden_angles:
            if angle in lowered_prompt:
                errors.append(
                    f"{cut.cut_id}: product 앵커 금지 각도({angle})가 visual_prompt에 포함되었습니다."
                )

        if not (CUT_MIN_EFFECTIVE_SEC <= cut.duration_sec <= CUT_MAX_EFFECTIVE_SEC):
            warnings.append(
                f"{cut.cut_id}: 길이({cut.duration_sec}초)가 권장 리듬({CUT_MIN_EFFECTIVE_SEC}~{CUT_MAX_EFFECTIVE_SEC}초)을 벗어납니다."
            )

    passed = not errors
    if passed:
        state = load_run_state(run_id, runs_dir=runs_dir)
        save_run_state(state.model_copy(update={"current_step": "step3_storyboard"}), runs_dir=runs_dir)

    return (passed, errors, warnings)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Step 3 스토리보드(03_storyboard.json) 검증기")
    parser.add_argument("--run-id", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    passed, errors, warnings = validate_storyboard_file(args.run_id)
    for warn in warnings:
        print(f"[WARN] {warn}")
    if passed:
        print(f"[ALL PASS] {args.run_id} 스토리보드 검증 통과")
        return 0
    for err in errors:
        print(f"[FAIL] {err}")
    print(f"\n총 {len(errors)}건 오류 발견")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

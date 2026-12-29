"""SNS 만화/카드뉴스(comic_storyboard.json) 콘텐츠 밀도·품질·글리프 검증기."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from pydantic import ValidationError

from schemas.comic import BubbleStyle, ComicStoryboard, ComicTrack
from scripts.config import get_run_dir

KOREAN_CHAR_RE = re.compile(r"[가-힣]")
TRAP_KEYWORDS: tuple[str, ...] = ("주의", "함정", "예외", "조건", "필수", "제외", "폭탄", "한도")
ACTION_KEYWORDS: tuple[str, ...] = ("신청", "확인", "신고", "보관", "조회", "복지로", "홈택스", "연말정산")


def validate_comic_storyboard(run_id: str, *, runs_dir: Path | None = None) -> list[str]:
    """트랙별 최소 밀도·연출·실전 키워드·폰트 글리프 안전성을 검증해 오류 목록을 반환한다."""
    run_dir = get_run_dir(run_id, runs_dir=runs_dir)
    board_path = run_dir / "comic_storyboard.json"
    if not board_path.is_file():
        return [f"comic_storyboard.json 파일이 없습니다: {board_path}"]

    try:
        board = ComicStoryboard.model_validate(json.loads(board_path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, ValidationError, ValueError) as exc:
        return [f"스키마 검증 실패: {exc}"]

    errors: list[str] = []

    # 공통 검증: 영문 프롬프트 내 한글 금지 + BlackHanSans 미지원 가운뎃점(·) 차단
    for panel in board.panels:
        if panel.visual_prompt and KOREAN_CHAR_RE.search(panel.visual_prompt):
            errors.append(f"{panel.panel_id}: visual_prompt에 한글이 포함되었습니다.")
        for field_name in ("headline_line1", "headline_line2", "hero_stat", "big_stat_value", "sfx_text"):
            if "·" in str(getattr(panel, field_name) or ""):
                errors.append(f"{panel.panel_id}: {field_name}에 BlackHanSans 미지원 기호('·')가 포함되었습니다 ('/' 사용 권장).")
        for sub in panel.sub_panels:
            if KOREAN_CHAR_RE.search(sub.visual_prompt):
                errors.append(f"{panel.panel_id}_{sub.sub_id}: visual_prompt에 한글이 포함되었습니다.")
            if "·" in (sub.sfx_text or ""):
                errors.append(f"{panel.panel_id}_{sub.sub_id}: sfx_text에 BlackHanSans 미지원 기호('·')가 포함되었습니다.")

    non_cover_panels = [p for p in board.panels if not p.is_cover]

    if board.track == ComicTrack.story_webtoon:
        if len(board.panels) < 6:
            errors.append(f"story_webtoon은 최소 6페이지 이상 필요합니다 (현재 {len(board.panels)}페이지).")
        total_cuts = sum(max(1, len(p.sub_panels)) for p in board.panels)
        if total_cuts < 10:
            errors.append(f"story_webtoon은 총 10컷 이상의 빌드업·반전 호흡이 필요합니다 (현재 {total_cuts}컷).")
        has_emotion_bubble = False
        has_sfx = False
        for p in board.panels:
            if p.bubble_style in {BubbleStyle.shout, BubbleStyle.thought}:
                has_emotion_bubble = True
            if p.sfx_text.strip():
                has_sfx = True
            for sub in p.sub_panels:
                if sub.bubble_style in {BubbleStyle.shout, BubbleStyle.thought}:
                    has_emotion_bubble = True
                if sub.sfx_text.strip():
                    has_sfx = True
        if not has_emotion_bubble:
            errors.append("story_webtoon은 감정 변주 말풍선(shout 또는 thought)이 최소 1회 필요합니다.")
        if not has_sfx:
            errors.append("story_webtoon은 웹툰 효과음(sfx_text)이 최소 1회 필요합니다.")
        for p in non_cover_panels:
            if not (p.next_hook.strip() or p.footer_note.strip()):
                errors.append(f"{p.panel_id}: 다음 장 브릿지(next_hook 또는 footer_note)가 비어 있습니다.")

    elif board.track == ComicTrack.info_cardnews:
        if len(board.panels) < 6:
            errors.append(f"info_cardnews는 최소 6페이지 이상 필요합니다 (현재 {len(board.panels)}페이지).")
        has_comparison = False
        all_card_chunks: list[str] = []
        for p in non_cover_panels:
            if not p.hero_stat.strip():
                errors.append(f"{p.panel_id}: 본문 카드뉴스에는 hero_stat(핵심 수치/헤드라인)이 필수입니다.")
            if len(p.info_rows) < 2:
                errors.append(f"{p.panel_id}: 본문 카드뉴스에는 info_rows가 최소 2개 이상 필요합니다 (현재 {len(p.info_rows)}개).")
            if not (p.next_hook.strip() or p.footer_note.strip()):
                errors.append(f"{p.panel_id}: 다음 장 브릿지(next_hook 또는 footer_note)가 비어 있습니다.")
            for row in p.info_rows:
                if row.before_text.strip() and row.after_text.strip():
                    has_comparison = True
                all_card_chunks.extend([row.tag, row.title, row.before_text, row.after_text, row.detail])
        merged_text = " ".join(all_card_chunks)
        if not has_comparison:
            errors.append("info_cardnews는 전/후 비교 행(before_text + after_text)이 최소 1개 필요합니다.")
        if not any(kw in merged_text for kw in TRAP_KEYWORDS):
            errors.append(f"info_cardnews에 주의·함정·조건 키워드가 없습니다 ({', '.join(TRAP_KEYWORDS)} 중 1개 이상 필수).")
        if not any(kw in merged_text for kw in ACTION_KEYWORDS):
            errors.append(f"info_cardnews에 실전 행동/신청 경로 키워드가 없습니다 ({', '.join(ACTION_KEYWORDS)} 중 1개 이상 필수).")

    return errors


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="SNS 만화/카드뉴스 스토리보드 품질 검증기")
    parser.add_argument("--run-id", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    errors = validate_comic_storyboard(args.run_id)
    if errors:
        print(f"[FAIL] {args.run_id} 만화 스토리보드 검증 실패 ({len(errors)}건):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print(f"[ALL PASS] {args.run_id} 만화 스토리보드 검증 통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

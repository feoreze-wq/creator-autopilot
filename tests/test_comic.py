"""SNS 인스타툰/캐러셀 만화 파이프라인 단위 테스트."""

from __future__ import annotations

import io
import json
from pathlib import Path
from unittest.mock import MagicMock

from PIL import Image

from scripts.config import FONTS_DIR
from scripts.step_comic import generate_comic


def test_generate_comic_mocked_and_character_reference(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "comic_t1"
    run_dir.mkdir(parents=True)
    board = {
        "run_id": "comic_t1",
        "title": "테스트 만화",
        "aspect": "4:5",
        "visual_style": "webtoon_2d",
        "accent_color_hex": "#FFE64C",
        "panels": [
            {
                "panel_id": "panel_01",
                "is_cover": True,
                "badge_text": "테스트 배지",
                "headline_line1": "2027년 핵심 정리",
                "headline_line2": "지금 확인하세요!",
                "footer_note": "넘겨서 보기 >>>",
                "visual_prompt": "cheerful webtoon character cover, no text",
            },
            {
                "panel_id": "panel_02",
                "badge_text": "충격 01",
                "hero_stat": "최저임금 10,700원!",
                "caption_text": "1. 첫 번째 변화",
                "speech_bubble": "오 정말 좋은\n정보네요!",
                "bubble_style": "shout",
                "bubble_position": "top_right",
                "sfx_text": "헉!!",
                "sfx_position": "top_left",
                "next_hook": "다음 장에서 반전 공개 >>",
                "panel_accent_hex": "#FF3B6B",
                "scroll_gap_before_px": 140,
                "visual_prompt": "same character smiling, no text",
            },
        ],
    }
    (run_dir / "comic_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    buf = io.BytesIO()
    Image.new("RGB", (600, 800), (180, 215, 240)).save(buf, format="PNG")
    fake_part = MagicMock()
    fake_part.inline_data.data = buf.getvalue()
    fake_resp = MagicMock(candidates=[MagicMock(content=MagicMock(parts=[fake_part]))])
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = fake_resp

    result = generate_comic(
        "comic_t1",
        runs_dir=runs_dir,
        api_key="dummy",
        fonts_dir=FONTS_DIR,
        client=fake_client,
    )
    assert len(result["final_panels"]) == 2
    assert Path(result["contact_sheet"]).is_file()
    assert Path(result["webtoon_scroll"]).is_file()
    with Image.open(result["final_panels"][0]) as img1:
        assert img1.size == (1080, 1350)
    with Image.open(result["webtoon_scroll"]) as scroll_img:
        assert scroll_img.width == 1080 and scroll_img.height == 1350 * 2 + 140
    # 2번째 컷은 1번째 컷 원화를 참조 이미지 리스트([prompt, Part])로 전달해야 함
    calls = fake_client.models.generate_content.call_args_list
    assert isinstance(calls[0].kwargs["contents"], str)
    assert isinstance(calls[1].kwargs["contents"], list)
    assert len(calls[1].kwargs["contents"]) == 2


def test_generate_comic_track_a_split_and_track_b_info(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    buf = io.BytesIO()
    Image.new("RGB", (640, 360), (200, 225, 245)).save(buf, format="PNG")
    fake_part = MagicMock()
    fake_part.inline_data.data = buf.getvalue()
    fake_resp = MagicMock(candidates=[MagicMock(content=MagicMock(parts=[fake_part]))])
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = fake_resp

    # Track A: 2-cut split webtoon
    dir_a = runs_dir / "comic_a"
    dir_a.mkdir(parents=True)
    board_a = {
        "run_id": "comic_a",
        "title": "트랙 A 테스트",
        "track": "story_webtoon",
        "panels": [
            {"panel_id": "panel_01", "is_cover": True, "headline_line1": "표지", "visual_prompt": "cover"},
            {
                "panel_id": "panel_02",
                "next_hook": "다음 화 >>",
                "sub_panels": [
                    {"sub_id": "a", "narration_box": "1월 1일", "speech_bubble": "완벽해!", "visual_prompt": "cut a"},
                    {"sub_id": "b", "speech_bubble": "작년에도 그랬음", "bubble_style": "shout", "sfx_text": "팩폭!", "visual_prompt": "cut b"},
                ],
            },
        ],
    }
    (dir_a / "comic_storyboard.json").write_text(json.dumps(board_a, ensure_ascii=False), encoding="utf-8")
    res_a = generate_comic("comic_a", runs_dir=runs_dir, api_key="dummy", fonts_dir=FONTS_DIR, client=fake_client)
    assert len(res_a["final_panels"]) == 2
    assert (dir_a / "01_raw_panels" / "panel_02_a.jpg").is_file()
    assert (dir_a / "01_raw_panels" / "panel_02_b.jpg").is_file()

    # Track B: structured info cardnews (no protagonist ref image)
    fake_client.models.generate_content.reset_mock()
    dir_b = runs_dir / "comic_b"
    dir_b.mkdir(parents=True)
    board_b = {
        "run_id": "comic_b",
        "title": "트랙 B 테스트",
        "track": "info_cardnews",
        "panels": [
            {"panel_id": "panel_01", "is_cover": True, "headline_line1": "정보 표지", "visual_prompt": "isometric"},
            {
                "panel_id": "panel_02",
                "badge_text": "CHECK 01",
                "hero_stat": "실수령액 비교",
                "caption_text": "2026 vs 2027",
                "visual_prompt": "isometric banner",
                "info_rows": [
                    {"title": "최저임금", "before_text": "215.6만", "after_text": "223.6만", "detail": "+79,420원"},
                    {"tag": "01", "title": "급여명세서 확인", "detail": "공제 항목 대조"},
                ],
            },
        ],
    }
    (dir_b / "comic_storyboard.json").write_text(json.dumps(board_b, ensure_ascii=False), encoding="utf-8")
    res_b = generate_comic("comic_b", runs_dir=runs_dir, api_key="dummy", fonts_dir=FONTS_DIR, client=fake_client)
    assert len(res_b["final_panels"]) == 2
    assert all(isinstance(c.kwargs["contents"], str) for c in fake_client.models.generate_content.call_args_list)


def test_step_comic_validate_enforces_track_depth_and_glyphs(tmp_path: Path) -> None:
    from scripts.step_comic_validate import validate_comic_storyboard

    runs_dir = tmp_path / "runs"

    # 1) 얕은 4페이지 + 한글 프롬프트 + BlackHanSans '·' 차단 확인
    bad_dir = runs_dir / "comic_bad"
    bad_dir.mkdir(parents=True)
    bad_board = {
        "run_id": "comic_bad",
        "title": "얕은 테스트",
        "track": "info_cardnews",
        "panels": [
            {"panel_id": "panel_01", "is_cover": True, "headline_line1": "월급·세금", "visual_prompt": "한글 프롬프트"},
            {"panel_id": "panel_02", "hero_stat": "요약", "info_rows": [{"title": "단순 요약"}], "visual_prompt": "clean icon"},
        ],
    }
    (bad_dir / "comic_storyboard.json").write_text(json.dumps(bad_board, ensure_ascii=False), encoding="utf-8")
    errs = validate_comic_storyboard("comic_bad", runs_dir=runs_dir)
    assert any("한글" in e for e in errs)
    assert any("·" in e for e in errs)
    assert any("최소 6페이지" in e for e in errs)
    assert any("before_text" in e for e in errs)
    assert any("함정" in e for e in errs)
    assert any("신청" in e for e in errs)

    # 2) 충실한 6페이지 story_webtoon 통과 확인
    good_story = runs_dir / "comic_story_ok"
    good_story.mkdir(parents=True)
    story_panels = [
        {"panel_id": "panel_01", "is_cover": True, "headline_line1": "반전 웹툰", "visual_prompt": "cover art"},
        *[
            {
                "panel_id": f"panel_{i:02d}",
                "next_hook": "다음 장 >>",
                "sub_panels": [
                    {"sub_id": "a", "speech_bubble": "대사 A", "visual_prompt": "scene a"},
                    {
                        "sub_id": "b",
                        "speech_bubble": "반전!",
                        "bubble_style": "shout" if i == 4 else "speech",
                        "sfx_text": "헉!!" if i == 4 else "",
                        "visual_prompt": "scene b",
                    },
                ],
            }
            for i in range(2, 7)
        ],
    ]
    (good_story / "comic_storyboard.json").write_text(
        json.dumps({"run_id": "comic_story_ok", "title": "스토리", "track": "story_webtoon", "panels": story_panels}, ensure_ascii=False),
        encoding="utf-8",
    )
    assert validate_comic_storyboard("comic_story_ok", runs_dir=runs_dir) == []

    # 3) 충실한 6페이지 info_cardnews 통과 확인
    good_info = runs_dir / "comic_info_ok"
    good_info.mkdir(parents=True)
    info_panels = [
        {"panel_id": "panel_01", "is_cover": True, "headline_line1": "2027 월급 / 세금", "visual_prompt": "isometric cover"},
        *[
            {
                "panel_id": f"panel_{i:02d}",
                "hero_stat": f"핵심 {i}",
                "next_hook": "다음 확인 >>",
                "visual_prompt": "clean icon",
                "info_rows": [
                    {"title": "비교 항목", "before_text": "전", "after_text": "후", "detail": "주의: 조건 필수"},
                    {"tag": "01", "title": "실전 액션", "detail": "홈택스 신청 및 확인"},
                ],
            }
            for i in range(2, 7)
        ],
    ]
    (good_info / "comic_storyboard.json").write_text(
        json.dumps({"run_id": "comic_info_ok", "title": "정보", "track": "info_cardnews", "panels": info_panels}, ensure_ascii=False),
        encoding="utf-8",
    )
    assert validate_comic_storyboard("comic_info_ok", runs_dir=runs_dir) == []


def test_info_cardnews_no_banner_skips_image_api_and_renders_all_layouts(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "comic_4layout"
    run_dir.mkdir(parents=True)
    board = {
        "run_id": "comic_4layout",
        "title": "4레이아웃 테스트",
        "track": "info_cardnews",
        "panels": [
            {
                "panel_id": "panel_01",
                "is_cover": True,
                "headline_line1": "표지",
                "visual_prompt": "cover",
            },
            {
                "panel_id": "panel_02",
                "card_layout": "warning_ox",
                "hero_stat": "함정 체크",
                "info_rows": [
                    {"tag": "X 함정", "title": "2.2%는 감면 아님", "detail": "5월 '종합소득세' 정산 주의"},
                    {"tag": "O 방어", "title": "1.1% '파킹통장' 분리", "detail": "매달 자동 이체 필수"},
                ],
            },
            {
                "panel_id": "panel_03",
                "card_layout": "big_stat",
                "hero_stat": "지원금",
                "big_stat_value": "최대 1,500만+",
                "big_stat_label": "셋째 이상 출산 시",
                "info_rows": [
                    {"tag": "혼인", "title": "100만 원 신설", "detail": "부부당 지급"},
                ],
            },
        ],
    }
    (run_dir / "comic_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    buf = io.BytesIO()
    Image.new("RGB", (600, 800), (30, 50, 80)).save(buf, format="PNG")
    fake_part = MagicMock()
    fake_part.inline_data.data = buf.getvalue()
    fake_resp = MagicMock(candidates=[MagicMock(content=MagicMock(parts=[fake_part]))])
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = fake_resp

    res = generate_comic("comic_4layout", runs_dir=runs_dir, api_key="dummy", fonts_dir=FONTS_DIR, client=fake_client)
    assert len(res["final_panels"]) == 3
    # 표지(panel_01) 1장만 이미지 API 호출 (본문 2장은 show_visual_banner=False로 비용 0원!)
    assert fake_client.models.generate_content.call_count == 1


def test_modern_card_themes_magazine_note_and_chat_ui_zero_api_cost(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    fake_client = MagicMock()

    for theme, run_id in (("magazine_note", "t_mag"), ("chat_ui", "t_chat")):
        run_dir = runs_dir / run_id
        run_dir.mkdir(parents=True)
        board = {
            "run_id": run_id,
            "title": f"{theme} 테스트",
            "track": "info_cardnews",
            "card_theme": theme,
            "panels": [
                {"panel_id": "panel_01", "is_cover": True, "badge_text": "테스트", "headline_line1": "제목 1", "headline_line2": "제목 2", "caption_text": "요약"},
                {"panel_id": "panel_02", "card_layout": "receipt", "hero_stat": "영수증", "big_stat_label": "합계", "big_stat_value": "직접 제출", "info_rows": [{"title": "항목", "after_text": "50만", "detail": "설명"}]},
                {"panel_id": "panel_03", "card_layout": "cheat_sheet", "hero_stat": "치트시트", "info_rows": [{"tag": "01", "title": "카드 1", "detail": "요약 1"}, {"tag": "02", "title": "카드 2", "detail": "요약 2"}]},
            ],
        }
        (run_dir / "comic_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
        res = generate_comic(run_id, runs_dir=runs_dir, api_key="", fonts_dir=FONTS_DIR, client=fake_client)
        assert len(res["final_panels"]) == 3
        with Image.open(res["final_panels"][0]) as img:
            assert img.size == (1080, 1350)

    # 두 모던 테마는 이미지 API를 전혀 호출하지 않아야 함 ($0)
    assert fake_client.models.generate_content.call_count == 0

    # locked_anchor_id 폴더의 아바타가 raw_dir에 없을 때 자동 참조되는지 검증
    anchor_dir = tmp_path / "anchor_ip"
    anchor_dir.mkdir()
    sheet_p = anchor_dir / "sheet.jpg"
    Image.new("RGB", (64, 64), (200, 200, 200)).save(sheet_p, format="JPEG")
    Image.new("RGB", (64, 64), (10, 120, 240)).save(anchor_dir / "avatar_left.png", format="PNG")
    Image.new("RGB", (64, 64), (240, 180, 10)).save(anchor_dir / "avatar_right.png", format="PNG")

    chat_dir = runs_dir / "t_chat_anchor"
    chat_dir.mkdir(parents=True)
    chat_board = {
        "run_id": "t_chat_anchor",
        "title": "아바타 승계 테스트",
        "track": "info_cardnews",
        "card_theme": "chat_ui",
        "locked_anchor_id": "anchor_ip",
        "panels": [
            {"panel_id": "panel_01", "is_cover": True, "headline_line1": "알림", "headline_line2": "테스트"},
            {"panel_id": "panel_02", "hero_stat": "대화", "info_rows": [{"speaker": "민수", "title": "질문"}]},
        ],
    }
    (chat_dir / "comic_storyboard.json").write_text(json.dumps(chat_board, ensure_ascii=False), encoding="utf-8")
    from unittest.mock import patch
    from scripts.comic_themes import render_chat_ui_panel as real_render_chat

    with patch("scripts.step_comic.resolve_anchor_image", return_value=sheet_p), patch(
        "scripts.step_comic.render_chat_ui_panel",
        wraps=real_render_chat,
    ) as mock_render:
        generate_comic("t_chat_anchor", runs_dir=runs_dir, api_key="", fonts_dir=FONTS_DIR, client=fake_client)
    assert mock_render.call_args.kwargs["avatar_left_path"] == anchor_dir / "avatar_left.png"
    assert mock_render.call_args.kwargs["avatar_right_path"] == anchor_dir / "avatar_right.png"


def test_generate_comic_multi_anchor_and_dynamic_per_cut_cast(tmp_path: Path) -> None:
    from unittest.mock import patch

    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "comic_cast"
    run_dir.mkdir(parents=True)

    hero_a = tmp_path / "hero_a.jpg"
    hero_b = tmp_path / "hero_b.jpg"
    hero_c = tmp_path / "hero_c.jpg"
    Image.new("RGB", (64, 64), (240, 120, 120)).save(hero_a, format="JPEG")
    Image.new("RGB", (64, 64), (120, 180, 240)).save(hero_b, format="JPEG")
    Image.new("RGB", (64, 64), (140, 220, 140)).save(hero_c, format="JPEG")

    anchor_map = {"hero_a": hero_a, "hero_b": hero_b, "hero_c": hero_c}
    board = {
        "run_id": "comic_cast",
        "title": "멀티 캐릭터 테스트",
        "track": "story_webtoon",
        "locked_anchor_ids": ["hero_a", "hero_b"],
        "panels": [
            {"panel_id": "panel_01", "is_cover": True, "headline_line1": "표지", "visual_prompt": "two heroes"},
            {
                "panel_id": "panel_02",
                "next_hook": "다음 화",
                "sub_panels": [
                    {"sub_id": "a", "speech_bubble": "둘이 대화", "visual_prompt": "both heroes"},
                    {"sub_id": "b", "speech_bubble": "새 주인공 등장", "cast_anchor_ids": ["hero_c"], "visual_prompt": "hero c solo"},
                ],
            },
        ],
    }
    (run_dir / "comic_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    buf = io.BytesIO()
    Image.new("RGB", (640, 360), (200, 225, 245)).save(buf, format="PNG")
    fake_part = MagicMock()
    fake_part.inline_data.data = buf.getvalue()
    fake_resp = MagicMock(candidates=[MagicMock(content=MagicMock(parts=[fake_part]))])
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = fake_resp

    with patch("scripts.step_comic.resolve_anchor_image", side_effect=lambda aid: anchor_map.get(aid)):
        generate_comic("comic_cast", runs_dir=runs_dir, api_key="dummy", fonts_dir=FONTS_DIR, client=fake_client)

    calls = fake_client.models.generate_content.call_args_list
    assert len(calls) == 3
    # 표지(panel_01): hero_a + hero_b → [prompt, part_a, part_b]
    assert len(calls[0].kwargs["contents"]) == 3
    # panel_02_a: 기본 2인 앵커 → [prompt, part_a, part_b]
    assert len(calls[1].kwargs["contents"]) == 3
    # panel_02_b: 컷 전용 cast_anchor_ids=["hero_c"] → [prompt, part_c]
    assert len(calls[2].kwargs["contents"]) == 2


def test_export_shorts_storyboard_reuses_raw_panels(tmp_path: Path) -> None:
    from schemas.storyboard import Storyboard
    from scripts.step_comic import export_shorts_storyboard

    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "comic_osmu"
    raw_dir = run_dir / "01_raw_panels"
    raw_dir.mkdir(parents=True)

    board = {
        "run_id": "comic_osmu",
        "title": "OSMU 테스트",
        "track": "story_webtoon",
        "locked_anchor_id": "bomi_human",
        "panels": [
            {"panel_id": "panel_01", "is_cover": True, "headline_line1": "회식 피하려다", "headline_line2": "팀장님 옆자리", "visual_prompt": "cover"},
            *[
                {
                    "panel_id": f"panel_{i:02d}",
                    "next_hook": "다음 컷",
                    "sub_panels": [
                        {"sub_id": "a", "narration_box": f"장면 {i}A", "speech_bubble": "도망가자", "visual_prompt": f"cut {i}a"},
                        {"sub_id": "b", "narration_box": f"장면 {i}B", "speech_bubble": "실패했다", "visual_prompt": f"cut {i}b"},
                    ],
                }
                for i in range(2, 6)
            ],
        ],
    }
    (run_dir / "comic_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
    Image.new("RGB", (64, 64), (200, 210, 220)).save(raw_dir / "panel_01.jpg", format="JPEG")
    Image.new("RGB", (64, 64), (210, 200, 220)).save(raw_dir / "panel_02_a.jpg", format="JPEG")

    out_sb = export_shorts_storyboard("comic_osmu", runs_dir=runs_dir)
    sb = Storyboard.model_validate(json.loads(out_sb.read_text(encoding="utf-8")))
    assert len(sb.cuts) == 9
    assert 30.0 <= sb.total_duration_sec <= 60.0
    assert sb.cuts[0].anchor_ids == ["bomi_human"]
    assert (run_dir / "04_assets" / "images" / "cut_01.jpg").is_file()
    assert (run_dir / "04_assets" / "images" / "cut_02.jpg").is_file()



"""스튜디오 코어(시리즈 관리자 · 메인 캐릭터 포지 · publish_pack) 단위 테스트."""

from __future__ import annotations

import io
import json
from pathlib import Path
from unittest.mock import MagicMock

from PIL import Image

from schemas.publish_pack import ChannelPost, PublishChannel, PublishPack, save_publish_pack
from schemas.series import ContentFormat, ContentPurpose
from scripts.character_forge import forge_character, list_locked_characters, resolve_anchor_image
from scripts.config import FONTS_DIR, VisualStyle
from scripts.series_manager import (
    append_episode,
    create_series,
    list_series,
    record_episode_metrics,
)
from scripts.step_comic import generate_comic


def test_series_manager_lifecycle_and_context(tmp_path: Path) -> None:
    series_dir = tmp_path / "series"
    plan = create_series(
        "tax_2027",
        title="2027 내 통장 지키기",
        purpose=ContentPurpose.marketing,
        default_format=ContentFormat.osmu_twin,
        visual_style=VisualStyle.webtoon_2d,
        anchor_ids=["minsu_cat"],
        cta_target="https://example.com/checklist",
        world_bible="민수와 팩트폭격 김세무(냥)의 티키타카",
        series_dir=series_dir,
    )
    assert plan.next_episode_no() == 1
    assert len(list_series(series_dir=series_dir)) == 1

    ep1 = append_episode(
        "tax_2027",
        run_id="run_ep1",
        fmt=ContentFormat.osmu_twin,
        topic="국민연금 10%와 2.2% 함정",
        summary="1.1% 파킹통장 분리 방법 소개",
        cliffhanger_hook="다음 화: 월세공제 탈락 피하는 법",
        covered_facts=["최저임금 10,700원", "국민연금 10%"],
        series_dir=series_dir,
    )
    assert ep1.ep_no == 1
    record_episode_metrics(
        "tax_2027",
        1,
        views=12500,
        saves=640,
        winner_note="2.2% 함정 컷 저장률 최고",
        series_dir=series_dir,
    )

    ctx = list_series(series_dir=series_dir)[0].to_prompt_context()
    assert "Ep.2" in ctx
    assert "다음 화: 월세공제 탈락 피하는 법" in ctx
    assert "최저임금 10,700원" in ctx
    assert "https://example.com/checklist" in ctx
    assert "2.2% 함정 컷 저장률 최고" in ctx

    from scripts.series_manager import next_episode_run_id

    assert next_episode_run_id("tax_2027", "rent_tip", sub_track="card_magazine", series_dir=series_dir) == (
        "series/tax_2027/ep02_rent_tip/card_magazine"
    )


def test_render_blog_preview_html_parses_table_tags_and_image_markers() -> None:
    from scripts.blog_preview_pdf import render_blog_preview_html

    md = (
        "# 테스트 제목\n\n"
        "본문 **강조** 문장\n\n"
        "<!-- [이미지 1] 표지: runs/series/money_clinic_2027/ep01_yearend/card_magazine/02_final_panels/panel_01.png -->\n\n"
        "| 항목 | 값 |\n| :--- | :--- |\n| A | 1 |\n\n"
        "> 예고 문구\n\n"
        "#태그1 #태그2\n"
    )
    html_doc = render_blog_preview_html(md, meta_badge="테스트")
    assert "<h1>테스트 제목</h1>" in html_doc
    assert "<strong>강조</strong>" in html_doc
    assert '<table class="info-table">' in html_doc
    assert "<blockquote>예고 문구</blockquote>" in html_doc
    assert '<span class="tag">#태그1</span>' in html_doc
    assert "file://" not in html_doc
    assert ('src="data:image/png;base64,' in html_doc) or ("missing-image" in html_doc)
    assert '<script type="application/ld+json">' in html_doc and '"@type": "Article"' in html_doc


def test_character_forge_and_comic_locked_anchor_reference(tmp_path: Path) -> None:
    anchors_dir = tmp_path / "locked_anchors"
    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "comic_ip"
    run_dir.mkdir(parents=True)

    buf = io.BytesIO()
    Image.new("RGB", (512, 512), (240, 220, 190)).save(buf, format="PNG")
    fake_part = MagicMock()
    fake_part.inline_data.data = buf.getvalue()
    fake_resp = MagicMock(candidates=[MagicMock(content=MagicMock(parts=[fake_part]))])
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = fake_resp

    card = forge_character(
        "kim_semu",
        name="김세무",
        appearance_prompt="sassy orange tabby cat wearing tiny round glasses",
        role="팩트폭격 세무 냥이",
        personality="시크하지만 정확함",
        speech_style="반말 팩트폭격",
        visual_style=VisualStyle.webtoon_2d,
        anchors_dir=anchors_dir,
        api_key="dummy",
        client=fake_client,
    )
    assert card.anchor_pack.locked is True
    assert len(list_locked_characters(anchors_dir=anchors_dir)) == 1
    sheet_path = resolve_anchor_image("kim_semu", anchors_dir=anchors_dir)
    assert sheet_path is not None and sheet_path.is_file()

    # generate_comic이 locked_anchor_id 이미지를 panel_01부터 참조 이미지로 넘기는지 검증
    fake_client.models.generate_content.reset_mock()
    board = {
        "run_id": "comic_ip",
        "title": "IP 고정 테스트",
        "locked_anchor_id": "kim_semu",
        "panels": [
            {"panel_id": "panel_01", "is_cover": True, "headline_line1": "테스트", "visual_prompt": "cover"},
            {"panel_id": "panel_02", "caption_text": "2컷", "visual_prompt": "cut 2"},
        ],
    }
    (run_dir / "comic_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    from unittest.mock import patch

    with patch("scripts.step_comic.resolve_anchor_image", return_value=sheet_path):
        generate_comic("comic_ip", runs_dir=runs_dir, api_key="dummy", fonts_dir=FONTS_DIR, client=fake_client)

    first_call_contents = fake_client.models.generate_content.call_args_list[0].kwargs["contents"]
    assert isinstance(first_call_contents, list) and len(first_call_contents) == 2


def test_publish_pack_save(tmp_path: Path) -> None:
    pack = PublishPack(
        run_id="run_pub",
        series_id="tax_2027",
        episode_no=1,
        purpose=ContentPurpose.marketing,
        posts=[
            ChannelPost(
                channel=PublishChannel.instagram,
                title="2027 내 통장 실화",
                caption="저장해 두고 1월에 꼭 확인하세요!",
                hashtags=["#2027년", "#연말정산", "#인스타툰"],
                pinned_comment="체크리스트는 프로필 링크!",
                cta_url="https://example.com/checklist",
                media_paths=["02_final_panels/panel_01.png"],
            )
        ],
        blog_markdown="# 2027 내 통장 실화\n\n핵심 정리 본문입니다.\n",
    )
    json_path, md_path = save_publish_pack(tmp_path, pack)
    assert json_path.is_file() and md_path.is_file()
    loaded = PublishPack.model_validate(json.loads(json_path.read_text(encoding="utf-8")))
    assert loaded.series_id == "tax_2027"
    assert loaded.posts[0].channel == PublishChannel.instagram
    assert "핵심 정리" in md_path.read_text(encoding="utf-8")


def test_step3_validate_purpose_and_breaking_glyph_and_omni_anchor(tmp_path: Path) -> None:
    import base64
    from unittest.mock import patch

    from scripts.step3_validate import validate_storyboard_file
    from scripts.step4_omni import generate_omni_clips

    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "run_mkt"
    run_dir.mkdir(parents=True)
    (run_dir / "00_run_config.json").write_text(
        json.dumps(
            {
                "run_id": "run_mkt",
                "topic_mode": "direct",
                "topic_input": "신제품 런칭",
                "engine_preset": "image_motion",
                "purpose": "marketing",
                "locked_anchor_id": "kim_semu",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    board = {
        "run_id": "run_mkt",
        "title": "마케팅 테스트",
        "hook_text": "2027·특가 공개",
        "content_style": "breaking",
        "cuts": [
            {"cut_id": f"cut_{i:02d}", "duration_sec": 4.0, "narration": "단순 설명", "subtitle_lines": ["설명"], "visual_prompt": "studio shot"}
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
    passed, errors, _ = validate_storyboard_file("run_mkt", runs_dir=runs_dir)
    assert passed is False
    assert any("·" in e for e in errors)
    assert any("CTA" in e for e in errors)

    # step4_omni가 locked_anchor_id 이미지를 cut_01 참조 이미지로 넘기는지 검증
    fake_anchor = tmp_path / "sheet.jpg"
    fake_anchor.write_bytes(b"jpeg-anchor")
    fake_client = MagicMock()
    fake_client.interactions.create.return_value = MagicMock(
        id="int_a1",
        status="completed",
        output_video=MagicMock(data=base64.b64encode(b"mp4-bytes").decode("ascii"), uri=None),
        steps=[],
    )
    with patch("scripts.character_forge.resolve_anchor_image", return_value=fake_anchor):
        generate_omni_clips(
            "run_mkt",
            runs_dir=runs_dir,
            api_key="dummy",
            only_cuts=["cut_01"],
            client=fake_client,
        )
    sent_input = fake_client.interactions.create.call_args.kwargs["input"]
    assert any(item.get("type") == "image" for item in sent_input)


def test_step0_check_onboarding_hints(tmp_path: Path) -> None:
    from scripts.step0_check import collect_onboarding_hints

    empty_anchors = tmp_path / "anchors"
    empty_series = tmp_path / "series"
    hints = collect_onboarding_hints(anchors_dir=empty_anchors, series_dir=empty_series)
    assert len(hints) == 2
    assert any("character_forge" in h for h in hints)
    assert any("series_manager" in h for h in hints)

    # 둘 다 채워지면 안내가 비어 있어야 함
    card_dir = empty_anchors / "hero_01"
    card_dir.mkdir(parents=True)
    sheet = card_dir / "sheet.jpg"
    sheet.write_bytes(b"img")
    (card_dir / "character_card.json").write_text(
        json.dumps(
            {
                "anchor_id": "hero_01",
                "name": "히어로",
                "appearance_prompt": "friendly hero",
                "anchor_pack": {
                    "anchor_id": "hero_01",
                    "asset_type": "character",
                    "original_image_path": str(sheet),
                    "qa_score": 90,
                    "locked": True,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    create_series(
        "s1",
        title="시리즈 1",
        purpose=ContentPurpose.info,
        default_format=ContentFormat.shorts,
        series_dir=empty_series,
    )
    assert collect_onboarding_hints(anchors_dir=empty_anchors, series_dir=empty_series) == []


def test_series_webnovel_rotating_protagonist_and_continuity(tmp_path: Path) -> None:
    series_dir = tmp_path / "series"
    plan = create_series(
        "novel_anthology",
        title="어느 날 고양이가 말했다",
        purpose=ContentPurpose.story,
        default_format=ContentFormat.webnovel,
        visual_style=VisualStyle.webtoon_2d,
        anchor_ids=["bomi"],
        story_tone="코믹 일상",
        protagonist_mode="rotating",
        series_dir=series_dir,
    )
    plan.open_foreshadowings.append("옥상에서 주운 황금 방울의 정체")
    plan.character_states["봄이"] = "집사 월급날마다 잔소리 레벨 상승"
    from scripts.series_manager import save_series

    save_series(plan, series_dir=series_dir)
    ctx = list_series(series_dir=series_dir)[0].to_prompt_context()
    assert "webnovel" in ctx
    assert "코믹 일상" in ctx
    assert "rotating" in ctx
    assert "황금 방울의 정체" in ctx
    assert "잔소리 레벨 상승" in ctx


def test_usage_tracker_records_and_summarizes_budget(tmp_path: Path) -> None:
    from scripts.usage_tracker import format_usage_line, record_api_usage, summarize_usage

    ledger = tmp_path / "api_usage_ledger.json"
    record_api_usage("image", model="gemini-nano-banana-3", cost_usd=0.04, run_id="r1", detail="cut_01.jpg", ledger_path=ledger)
    record_api_usage("omni", model="gemini-omni-1.2-flash", cost_usd=0.56, run_id="r1", units=8.0, detail="cut_01", ledger_path=ledger)
    record_api_usage("image", model="gemini-nano-banana-3", cost_usd=0.04, run_id="r2", detail="panel_01.jpg", ledger_path=ledger)

    s = summarize_usage(run_id="r1", monthly_cap_usd=9.0, ledger_path=ledger)
    assert s["run_spent_usd"] == 0.6
    assert s["run_calls"] == 2
    assert s["month_spent_usd"] == 0.64
    assert s["month_remaining_usd"] == 8.36
    assert s["by_kind_usd"] == {"image": 0.08, "omni": 0.56}
    line = format_usage_line(run_id="r1", ledger_path=ledger)
    assert "[COST]" in line and "$0.60" in line and "$0.64" in line

    # 빈 파일(공백만 있는 파일) 방어 확인
    empty_ledger = tmp_path / "empty_ledger.json"
    empty_ledger.write_text("   \n", encoding="utf-8")
    assert summarize_usage(ledger_path=empty_ledger)["month_calls"] == 0


def test_step4_image_and_comic_forward_usage_tracking(tmp_path: Path) -> None:
    from unittest.mock import patch
    from scripts.step4_image import generate_images_for_storyboard

    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "track_run"
    run_dir.mkdir(parents=True)
    sb = {
        "run_id": "track_run",
        "title": "과금 전달 테스트",
        "hook_text": "테스트",
        "cuts": [
            {"cut_id": f"cut_{i:02d}", "duration_sec": 4.0, "narration": "t", "subtitle_lines": ["t"], "visual_prompt": "shot"}
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(sb, ensure_ascii=False), encoding="utf-8")

    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (100, 120, 140)).save(buf, format="PNG")
    fake_part = MagicMock()
    fake_part.inline_data.data = buf.getvalue()
    fake_resp = MagicMock(candidates=[MagicMock(content=MagicMock(parts=[fake_part]))])
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = fake_resp

    with patch("scripts.step4_image.genai.Client", return_value=fake_client), patch(
        "scripts.step4_image.record_api_usage"
    ) as mock_rec:
        generate_images_for_storyboard("track_run", runs_dir=runs_dir, api_key="dummy", only_cuts=["cut_01"])
    assert mock_rec.call_count == 1
    assert mock_rec.call_args.kwargs["run_id"] == "track_run"

    comic_dir = runs_dir / "comic_track"
    comic_dir.mkdir(parents=True)
    board = {
        "run_id": "comic_track",
        "title": "코믹 run_id 전달",
        "track": "story_webtoon",
        "panels": [
            {"panel_id": "panel_01", "is_cover": True, "headline_line1": "표지", "visual_prompt": "cover"},
            {"panel_id": "panel_02", "caption_text": "2컷", "visual_prompt": "cut 2"},
        ],
    }
    (comic_dir / "comic_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
    with patch("scripts.step_comic.generate_cut_image") as mock_gen:
        generate_comic("comic_track", runs_dir=runs_dir, api_key="dummy", fonts_dir=FONTS_DIR, client=fake_client)
    assert all(c.kwargs["run_id"] == "comic_track" for c in mock_gen.call_args_list)



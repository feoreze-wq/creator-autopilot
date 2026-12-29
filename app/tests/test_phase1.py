"""Phase 1 파이프라인(step1_collect, step2_analyze, step3_validate) 단위 테스트."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from schemas.anchor import AnchorPack, AssetType
from schemas.fact_pack import FactItem, FactPack, FactSource
from schemas.run_config import EnginePreset, RunConfig, TopicMode
from schemas.run_state import load_run_state
from scripts.step1_collect import (
    collect_youtube_videos,
    detect_collect_branch,
    extract_youtube_video_id,
    parse_iso8601_duration_sec,
    save_collect_result,
)
from scripts.step2_analyze import analyze_run
from scripts.step3_validate import validate_storyboard_file


def test_step1_collect_helpers_and_mock_pipeline(tmp_path: Path) -> None:
    assert parse_iso8601_duration_sec("PT45S") == 45
    assert parse_iso8601_duration_sec("PT1M2S") == 62
    assert extract_youtube_video_id("https://www.youtube.com/shorts/abcdefghijk") == "abcdefghijk"
    assert extract_youtube_video_id("https://www.youtube.com/watch?v=abcdefghijk") == "abcdefghijk"
    assert extract_youtube_video_id("https://youtu.be/abcdefghijk") == "abcdefghijk"
    assert detect_collect_branch("@mychannel") == ("handle", "mychannel")
    assert detect_collect_branch("keyword:AI 쇼츠") == ("keyword", "AI 쇼츠")
    assert detect_collect_branch("https://youtu.be/abcdefghijk") == ("url", "abcdefghijk")

    mock_yt = MagicMock()
    mock_yt.search.return_value.list.return_value.execute.return_value = {
        "items": [{"id": {"videoId": "abcdefghijk"}}]
    }
    mock_yt.videos.return_value.list.return_value.execute.return_value = {
        "items": [
            {
                "id": "abcdefghijk",
                "snippet": {
                    "title": "AI 쇼츠 테스트",
                    "channelTitle": "테스트채널",
                    "publishedAt": "2026-12-27T00:00:00Z",
                    "description": "설명",
                },
                "contentDetails": {"duration": "PT42S"},
                "statistics": {"viewCount": "12345", "likeCount": "678"},
            }
        ]
    }

    with patch("scripts.step1_collect._fetch_transcript", return_value=("자막 내용", None)):
        payload = collect_youtube_videos(
            "dummy_key",
            "keyword:AI 쇼츠",
            max_results=3,
            service=mock_yt,
        )

    assert payload["branch"] == "keyword"
    assert len(payload["videos"]) == 1
    assert payload["videos"][0]["duration_sec"] == 42

    saved = save_collect_result("run_p1", payload, runs_dir=tmp_path)
    assert saved == tmp_path / "run_p1" / "01_collect" / "videos.json"
    assert load_run_state("run_p1", runs_dir=tmp_path).current_step == "step1_collect"


def test_step2_analyze_with_fact_pack_and_url_fallback(tmp_path: Path) -> None:
    run_dir = tmp_path / "run_p2"
    collect_dir = run_dir / "01_collect"
    collect_dir.mkdir(parents=True)

    (collect_dir / "videos.json").write_text(
        json.dumps(
            {
                "videos": [
                    {
                        "video_id": "abcdefghijk",
                        "url": "https://www.youtube.com/shorts/abcdefghijk",
                        "title": "인기 쇼츠",
                        "view_count": 50000,
                        "duration_sec": 38,
                        "transcript": "첫 3초에 주목하세요",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    pack = FactPack(
        run_id="run_p2",
        query="opendart:00126380",
        collected_at="2026-12-27T00:00:00+00:00",
        items=[FactItem(source=FactSource.opendart, title="테스트 공시", metrics={"매출액": "100 KRW"})],
    )
    (collect_dir / "fact_pack.json").write_text(pack.model_dump_json(indent=2), encoding="utf-8")

    ok_resp = MagicMock()
    ok_resp.text = """```json
    {"hook_patterns": ["질문형 훅"], "pacing_notes": "컷당 4초", "visual_style": "clean", "key_facts": ["매출액=100 KRW"], "recommended_angle": "수치 강조"}
    ```"""

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [RuntimeError("URL fetch unsupported"), ok_resp]

    result = analyze_run(
        "run_p2",
        api_key="dummy_key",
        model_name="gemini-3.1-flash-lite",
        runs_dir=tmp_path,
        client=mock_client,
        auto_mine_hooks=False,
    )
    assert result["fallback_used"] is True
    assert result["hook_patterns"] == ["질문형 훅"]
    assert (run_dir / "02_analyze" / "synthesis.json").is_file()
    assert load_run_state("run_p2", runs_dir=tmp_path).current_step == "step2_analyze"


def test_step3_validate_pass_and_failures(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    anchors_dir = tmp_path / "anchors"
    run_dir = runs_dir / "run_p3"
    run_dir.mkdir(parents=True)
    anchors_dir.mkdir(parents=True)

    run_cfg = RunConfig(
        run_id="run_p3",
        topic_mode=TopicMode.direct,
        topic_input="제품 소개",
        engine_preset=EnginePreset.image_motion,
        locked_anchor_id="prod_01",
    )
    (run_dir / "00_run_config.json").write_text(run_cfg.model_dump_json(indent=2), encoding="utf-8")

    anchor = AnchorPack(
        anchor_id="prod_01",
        asset_type=AssetType.product,
        original_image_path="orig.png",
        qa_score=90,
        locked=True,
    )
    (anchors_dir / "prod_01.json").write_text(anchor.model_dump_json(indent=2), encoding="utf-8")

    valid_board = {
        "run_id": "run_p3",
        "title": "정상 쇼츠",
        "hook_text": "3초만에 끝내는 핵심",
        "audio_strategy": "local_tts",
        "cuts": [
            {
                "cut_id": f"cut_{i:02d}",
                "duration_sec": 4.0,
                "narration": "테스트 나레이션",
                "subtitle_lines": ["짧은자막"],
                "visual_prompt": "vertical studio shot, no text",
            }
            for i in range(1, 10)
        ],
    }
    board_path = run_dir / "03_storyboard.json"
    board_path.write_text(json.dumps(valid_board, ensure_ascii=False), encoding="utf-8")

    passed, errors, warnings = validate_storyboard_file(
        "run_p3", runs_dir=runs_dir, anchors_dir=anchors_dir
    )
    assert passed is True and not errors and not warnings
    assert load_run_state("run_p3", runs_dir=runs_dir).current_step == "step3_storyboard"

    bad_hangul = json.loads(json.dumps(valid_board))
    bad_hangul["cuts"][0]["visual_prompt"] = "한글 포함 프롬프트"
    board_path.write_text(json.dumps(bad_hangul, ensure_ascii=False), encoding="utf-8")
    passed, errors, _ = validate_storyboard_file(
        "run_p3", runs_dir=runs_dir, anchors_dir=anchors_dir
    )
    assert passed is False and any("한글" in err for err in errors)

    bad_angle = json.loads(json.dumps(valid_board))
    bad_angle["cuts"][1]["visual_prompt"] = "product rear_view studio angle"
    board_path.write_text(json.dumps(bad_angle, ensure_ascii=False), encoding="utf-8")
    passed, errors, _ = validate_storyboard_file(
        "run_p3", runs_dir=runs_dir, anchors_dir=anchors_dir
    )
    assert passed is False and any("rear_view" in err for err in errors)


def test_hook_miner_classify_merge_and_top(tmp_path: Path) -> None:
    from scripts.hook_miner import (
        classify_hook_patterns,
        extract_opening_line,
        format_hooks_for_prompt,
        get_top_hooks,
        merge_and_save_hooks,
        mine_hooks_from_videos,
    )

    tags = classify_hook_patterns("65세 이상 놓치면 손해? 2027년 1위 혜택")
    assert {"number", "loss_aversion", "question", "ranking", "urgency"}.issubset(set(tags))
    assert extract_opening_line("첫 문장입니다. 두 번째 문장입니다. 세 번째 문장은 제외.") == "첫 문장입니다. 두 번째 문장입니다."

    videos = [
        {
            "video_id": "v1",
            "title": "65세 이상 놓치면 손해 3가지",
            "channel_title": "시니어채널",
            "view_count": 120000,
            "like_count": 3600,
            "duration_sec": 45,
            "transcript": "이거 모르면 진짜 손해봅니다. 지금 바로 확인하세요.",
            "url": "https://www.youtube.com/shorts/v1",
        },
        {
            "video_id": "v2",
            "title": "2027년 연금 1위 꿀팁",
            "channel_title": "연금연구소",
            "view_count": 85000,
            "like_count": 2100,
            "duration_sec": 40,
            "transcript": "연금 받기 전에 꼭 보세요.",
            "url": "https://www.youtube.com/shorts/v2",
        },
    ]
    lib_path = tmp_path / "hook_library.json"
    mined = mine_hooks_from_videos(videos, category="senior")
    merge_and_save_hooks(mined, library_path=lib_path)
    # 동일 video_id 재병합 시 조회수 갱신 및 중복 제거
    updated = [{**mined[1], "view_count": 200000}]
    saved = merge_and_save_hooks(updated, library_path=lib_path)
    assert len(saved["entries"]) == 2
    top = get_top_hooks(category="senior", limit=2, library_path=lib_path)
    assert top[0]["video_id"] == "v2" and top[0]["view_count"] == 200000
    prompt_text = format_hooks_for_prompt(top)
    assert "검증된 인기 쇼츠 훅·자막 패턴" in prompt_text
    assert "오프닝 자막:" in prompt_text


def test_step2_analyze_auto_mines_topic_popular_shorts(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "run_auto_hook"
    run_dir.mkdir(parents=True)
    run_cfg = RunConfig(
        run_id="run_auto_hook",
        topic_mode=TopicMode.fact_data,
        topic_input="policy:65세 기초연금 혜택",
        engine_preset=EnginePreset.image_motion,
    )
    (run_dir / "00_run_config.json").write_text(run_cfg.model_dump_json(indent=2), encoding="utf-8")

    mock_yt = MagicMock()
    mock_yt.search.return_value.list.return_value.execute.return_value = {
        "items": [{"id": {"videoId": "senior12345"}}]
    }
    mock_yt.videos.return_value.list.return_value.execute.return_value = {
        "items": [
            {
                "id": "senior12345",
                "snippet": {
                    "title": "65세 이상 놓치면 손해 기초연금 4가지",
                    "channelTitle": "시니어정보",
                    "publishedAt": "2026-12-27T00:00:00Z",
                    "description": "혜택",
                },
                "contentDetails": {"duration": "PT45S"},
                "statistics": {"viewCount": "9000000", "likeCount": "300000"},
            }
        ]
    }
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError("402 credits depleted")
    lib_path = tmp_path / "hook_library.json"

    with patch("scripts.step1_collect._fetch_transcript", return_value=("65세 이상이라면 꼭 확인하세요.", None)):
        result = analyze_run(
            "run_auto_hook",
            api_key="dummy_key",
            runs_dir=runs_dir,
            client=mock_client,
            library_path=lib_path,
            youtube_service=mock_yt,
        )

    assert result["content_style"] == "senior"
    assert result["fallback_used"] is True
    assert len(result["reference_hooks"]) == 1
    assert result["reference_hooks"][0]["view_count"] == 9000000
    assert lib_path.is_file()

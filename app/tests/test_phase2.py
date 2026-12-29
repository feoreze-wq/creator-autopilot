"""Phase 2 제작 엔진(step4_audio, step4_render) E2E 단위 테스트."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PIL import Image

from schemas.run_state import load_run_state
from scripts.config import FONTS_DIR
from scripts.step4_audio import build_ass_subtitles, generate_tts_for_storyboard
from scripts.step4_render import render_final_video


def _make_tone_wav(out_path: Path, freq: int, duration_sec: float) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={freq}:sample_rate=44100:duration={duration_sec:.2f}",
            "-ac",
            "2",
            str(out_path),
        ],
        check=True,
    )


def _mock_tts_fn(text: str, out_path: Path, voice: str, rate: str, pitch: str) -> None:
    _make_tone_wav(out_path.with_suffix(".wav"), freq=440, duration_sec=0.8)
    out_path.with_suffix(".wav").replace(out_path)


def test_step4_audio_and_ass_generation(tmp_path: Path) -> None:
    run_dir = tmp_path / "run_a1"
    run_dir.mkdir(parents=True)
    board = {
        "run_id": "run_a1",
        "title": "오디오 테스트",
        "hook_text": "훅 텍스트",
        "audio_strategy": "local_tts",
        "cuts": [
            {
                "cut_id": f"cut_{i:02d}",
                "duration_sec": 4.0,
                "narration": f"테스트 {i}번 문장입니다.",
                "subtitle_lines": ["짧은 자막", f"컷 {i}"],
                "visual_prompt": "studio shot, no text",
                "sfx_cue": "pop" if i == 1 else None,
            }
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    timeline = generate_tts_for_storyboard("run_a1", runs_dir=tmp_path, tts_fn=_mock_tts_fn)
    assert timeline["total_duration_sec"] == 32.0
    assert (run_dir / "04_assets" / "audio" / "narration_full.wav").is_file()

    ass_path = build_ass_subtitles("run_a1", runs_dir=tmp_path, use_whisper=False)
    ass_text = ass_path.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in ass_text
    assert ",380,1" in ass_text
    assert "짧은 자막\\N컷 1" in ass_text


def test_step4_render_end_to_end_with_image_motion_and_contact_sheet(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "run_r1"
    images_dir = run_dir / "04_assets" / "images"
    bgm_dir = tmp_path / "bgm"
    sfx_dir = tmp_path / "sfx"
    images_dir.mkdir(parents=True)
    bgm_dir.mkdir()
    sfx_dir.mkdir()

    Image.new("RGB", (1080, 1920), (30, 80, 160)).save(images_dir / "cut_01.png")
    Image.new("RGB", (1080, 1920), (160, 60, 80)).save(images_dir / "cut_02.png")
    _make_tone_wav(bgm_dir / "loop.wav", freq=220, duration_sec=3.0)
    _make_tone_wav(sfx_dir / "sfx_pop.wav", freq=660, duration_sec=0.2)

    board = {
        "run_id": "run_r1",
        "title": "렌더 E2E 테스트",
        "hook_text": "테스트 훅",
        "audio_strategy": "local_tts",
        "cuts": [
            {
                "cut_id": f"cut_{i:02d}",
                "duration_sec": 3.0 if i <= 2 else 4.0,
                "narration": f"컷 {i}",
                "subtitle_lines": [f"자막 {i}"],
                "visual_prompt": "clean frame",
                "sfx_cue": "pop" if i == 1 else None,
                "locked": i == 1,
            }
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    generate_tts_for_storyboard("run_r1", runs_dir=runs_dir, tts_fn=_mock_tts_fn)
    build_ass_subtitles("run_r1", runs_dir=runs_dir, use_whisper=False)

    result = render_final_video(
        "run_r1",
        runs_dir=runs_dir,
        bgm_dir=bgm_dir,
        sfx_dir=sfx_dir,
        fonts_dir=FONTS_DIR,
        allow_placeholder=True,
        min_qa_sec=20.0,
        max_qa_sec=40.0,
    )
    qa = result["qa_report"]
    assert qa["passed"] is True, qa["errors"]
    assert qa["width"] == 1080 and qa["height"] == 1920
    assert qa["has_audio"] is True
    assert Path(result["final_video"]).is_file()
    assert Path(result["contact_sheet"]).is_file()
    assert load_run_state("run_r1", runs_dir=runs_dir).current_step == "step4_render"

    # locked: true 컷 캐시 유지 확인
    cut1_norm = run_dir / "04_assets" / "normalized" / "cut_01.mp4"
    mtime_before = cut1_norm.stat().st_mtime
    render_final_video(
        "run_r1",
        runs_dir=runs_dir,
        bgm_dir=bgm_dir,
        sfx_dir=sfx_dir,
        fonts_dir=FONTS_DIR,
        allow_placeholder=True,
        min_qa_sec=20.0,
        max_qa_sec=40.0,
    )
    assert cut1_norm.stat().st_mtime == mtime_before


def test_content_style_auto_tts_prosody(tmp_path: Path) -> None:
    from schemas.run_config import EnginePreset, RunConfig, TopicMode
    from scripts.config import ContentStyle, resolve_tts_prosody

    assert resolve_tts_prosody(ContentStyle.info) == ("+15%", "+0Hz")
    assert resolve_tts_prosody(ContentStyle.breaking) == ("+18%", "+2Hz")
    assert resolve_tts_prosody(ContentStyle.story) == ("+0%", "+0Hz")

    cfg = RunConfig(
        run_id="run_style",
        topic_mode=TopicMode.fact_data,
        topic_input="policy:청년",
        engine_preset=EnginePreset.image_motion,
    )
    assert cfg.effective_content_style() == ContentStyle.info

    run_dir = tmp_path / "run_style"
    run_dir.mkdir(parents=True)
    (run_dir / "00_run_config.json").write_text(cfg.model_dump_json(indent=2), encoding="utf-8")
    board = {
        "run_id": "run_style",
        "title": "속도 자동 조절 테스트",
        "hook_text": "훅",
        "audio_strategy": "local_tts",
        "cuts": [
            {
                "cut_id": f"cut_{i:02d}",
                "duration_sec": 4.0,
                "narration": f"테스트 {i}",
                "subtitle_lines": [f"자막 {i}"],
                "visual_prompt": "clean frame",
            }
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    seen_rates: list[str] = []

    def _capture_tts(text: str, out_path: Path, voice: str, rate: str, pitch: str) -> None:
        seen_rates.append(rate)
        _mock_tts_fn(text, out_path, voice, rate, pitch)

    timeline = generate_tts_for_storyboard("run_style", runs_dir=tmp_path, tts_fn=_capture_tts)
    assert timeline["content_style"] == "info"
    assert timeline["tts_rate"] == "+15%"
    assert all(r == "+15%" for r in seen_rates)


def test_senior_preset_and_ass_visual_highlights(tmp_path: Path) -> None:
    from scripts.config import ContentStyle, resolve_style_visuals, resolve_tts_prosody

    assert resolve_tts_prosody(ContentStyle.senior) == ("-5%", "+0Hz")
    assert resolve_style_visuals(ContentStyle.senior) == (86, -24.0)

    run_dir = tmp_path / "run_senior"
    run_dir.mkdir(parents=True)
    board = {
        "run_id": "run_senior",
        "title": "시니어 테스트",
        "hook_text": "65세 이상 꼭 챙길 혜택",
        "audio_strategy": "local_tts",
        "content_style": "senior",
        "cuts": [
            {
                "cut_id": f"cut_{i:02d}",
                "duration_sec": 4.0,
                "narration": f"테스트 {i}",
                "subtitle_lines": ["43조 지원금", "‘모두의 카드’"],
                "visual_prompt": "clean warm shot",
            }
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    timeline = generate_tts_for_storyboard("run_senior", runs_dir=tmp_path, tts_fn=_mock_tts_fn)
    assert timeline["tts_rate"] == "-5%"
    assert timeline["subtitle_fontsize"] == 86
    assert timeline["bgm_ducking_db"] == -24.0

    ass_path = build_ass_subtitles("run_senior", runs_dir=tmp_path, use_whisper=False)
    ass_text = ass_path.read_text(encoding="utf-8")
    assert "Style: TopBanner," in ass_text
    assert ",86," in ass_text
    assert "65세 이상" in ass_text and "챙길 혜택" in ass_text and r"\N{\c&H00FFFFFF&}" in ass_text
    assert r"{\c&H0066F0FF&}43조{\c&H00FFFFFF&}" in ass_text
    assert r"{\c&H0066F0FF&}‘모두의 카드’{\c&H00FFFFFF&}" in ass_text
    assert r"\fscx92\fscy92\t(0,110,\fscx100\fscy100)" in ass_text


def test_dynamic_genre_inference_and_split_subtitles(tmp_path: Path) -> None:
    from scripts.config import ContentStyle, infer_content_style

    assert infer_content_style("65세 기초연금 혜택") == ContentStyle.senior
    assert infer_content_style("[속보] TOP 3 요약") == ContentStyle.breaking
    assert infer_content_style("아이폰 꿀팁 리뷰") == ContentStyle.review
    assert infer_content_style("감동 사연 이야기") == ContentStyle.story
    assert infer_content_style("삼성전자 공시", topic_mode="fact_data") == ContentStyle.info

    for style_name, expected_default_events in (("info", 16), ("senior", 8)):
        run_dir = tmp_path / f"run_{style_name}"
        run_dir.mkdir(parents=True)
        board = {
            "run_id": f"run_{style_name}",
            "title": "분할 테스트",
            "hook_text": "훅 문구",
            "audio_strategy": "local_tts",
            "content_style": style_name,
            "cuts": [
                {
                    "cut_id": f"cut_{i:02d}",
                    "duration_sec": 4.0,
                    "narration": f"테스트 {i}",
                    "subtitle_lines": ["첫 번째 줄", "두 번째 줄"],
                    "visual_prompt": "clean frame",
                }
                for i in range(1, 9)
            ],
        }
        (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
        generate_tts_for_storyboard(f"run_{style_name}", runs_dir=tmp_path, tts_fn=_mock_tts_fn)
        ass_text = build_ass_subtitles(f"run_{style_name}", runs_dir=tmp_path, use_whisper=False).read_text(encoding="utf-8")
        default_events = [line for line in ass_text.splitlines() if line.startswith("Dialogue: 0,")]
        assert len(default_events) == expected_default_events


def test_step4_image_generates_and_respects_locked_cache(tmp_path: Path) -> None:
    import io
    from unittest.mock import MagicMock

    from scripts.step4_image import generate_images_for_storyboard

    run_dir = tmp_path / "run_img"
    images_dir = run_dir / "04_assets" / "images"
    images_dir.mkdir(parents=True)
    # locked cut_01 기존 캐시 유지 대상
    Image.new("RGB", (64, 64), (10, 20, 30)).save(images_dir / "cut_01.jpg", format="JPEG")

    board = {
        "run_id": "run_img",
        "title": "이미지 생성 테스트",
        "hook_text": "훅",
        "audio_strategy": "local_tts",
        "cuts": [
            {
                "cut_id": f"cut_{i:02d}",
                "duration_sec": 4.0,
                "narration": f"테스트 {i}",
                "subtitle_lines": [f"자막 {i}"],
                "visual_prompt": f"vertical shot {i}, no text",
                "locked": i == 1,
            }
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    buf = io.BytesIO()
    Image.new("RGB", (108, 192), (40, 120, 200)).save(buf, format="PNG")
    fake_part = MagicMock()
    fake_part.inline_data.data = buf.getvalue()
    fake_resp = MagicMock()
    fake_resp.candidates = [MagicMock(content=MagicMock(parts=[fake_part]))]
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = fake_resp

    generated = generate_images_for_storyboard(
        "run_img",
        runs_dir=tmp_path,
        api_key="dummy_key",
        model_name="gemini-3.1-flash-image",
        only_cuts=["cut_01", "cut_02"],
        force=True,
        client=fake_client,
    )
    assert generated == [images_dir / "cut_02.jpg"]
    assert (images_dir / "cut_02.jpg").is_file()
    assert fake_client.models.generate_content.call_count == 1


def test_subtitle_theme_customization_and_hex_to_ass(tmp_path: Path) -> None:
    from scripts.config import hex_to_ass_color

    assert hex_to_ass_color("#FFE64C") == "&H004CE6FF&"
    assert hex_to_ass_color("#FF5252") == "&H005252FF&"

    run_dir = tmp_path / "run_theme"
    run_dir.mkdir(parents=True)
    board = {
        "run_id": "run_theme",
        "title": "자막 테마 테스트",
        "hook_text": "배너 숨김 테스트",
        "audio_strategy": "local_tts",
        "subtitle_font": "Pretendard",
        "subtitle_position": "center",
        "subtitle_primary_color": "#FFF5E0",
        "subtitle_accent_color": "#00FFAA",
        "subtitle_outline_color": "#111111",
        "show_top_banner": False,
        "cuts": [
            {
                "cut_id": f"cut_{i:02d}",
                "duration_sec": 4.0,
                "narration": f"테스트 {i}",
                "subtitle_lines": ["‘핵심’ 강조"],
                "visual_prompt": "clean shot",
            }
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
    generate_tts_for_storyboard("run_theme", runs_dir=tmp_path, tts_fn=_mock_tts_fn)
    ass_text = build_ass_subtitles("run_theme", runs_dir=tmp_path, use_whisper=False).read_text(encoding="utf-8")
    assert "&H00E0F5FF&" in ass_text
    assert "&H00AAFF00&" in ass_text
    assert ",5,80," in ass_text
    assert "Dialogue: 1," not in ass_text


def test_omni_native_audio_skips_tts_and_xfade_render(tmp_path: Path) -> None:
    from schemas.run_config import EnginePreset, RunConfig, TopicMode
    from schemas.storyboard import AudioStrategy

    cfg = RunConfig(
        run_id="run_omni",
        topic_mode=TopicMode.direct,
        topic_input="시네마틱 데모",
        engine_preset=EnginePreset.omni_api,
    )
    assert cfg.effective_audio_strategy() == AudioStrategy.native_clip_audio

    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "run_omni"
    omni_dir = run_dir / "04_assets" / "omni_inbox"
    omni_dir.mkdir(parents=True)
    (run_dir / "00_run_config.json").write_text(cfg.model_dump_json(indent=2), encoding="utf-8")

    # 오디오가 내장된 2개의 세로 테스트 클립 생성
    for idx, color in ((1, "0x203060"), (2, "0x602030")):
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"color=c={color}:s=1080x1920:r=30:d=2.0",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency={330 * idx}:sample_rate=44100:duration=2.0",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-c:a",
                "aac",
                "-shortest",
                str(omni_dir / f"cut_{idx:02d}.mp4"),
            ],
            check=True,
        )

    board = {
        "run_id": "run_omni",
        "title": "Omni 네이티브 테스트",
        "hook_text": "Omni 테스트",
        "audio_strategy": "local_tts",
        "cut_transition": "fade",
        "cuts": [
            {
                "cut_id": f"cut_{i:02d}",
                "duration_sec": 4.0,
                "narration": f"스킵되어야 하는 TTS {i}",
                "subtitle_lines": [f"클립 {i}"],
                "visual_prompt": "cinematic shot",
            }
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    def _fail_if_called(*args: object, **kwargs: object) -> None:
        raise AssertionError("native_clip_audio 모드에서는 TTS가 호출되면 안 됩니다.")

    timeline = generate_tts_for_storyboard("run_omni", runs_dir=runs_dir, tts_fn=_fail_if_called)
    assert timeline["audio_strategy"] == "native_clip_audio"
    assert timeline["narration_path"] is None

    build_ass_subtitles("run_omni", runs_dir=runs_dir, use_whisper=False)
    result = render_final_video(
        "run_omni",
        runs_dir=runs_dir,
        fonts_dir=FONTS_DIR,
        allow_placeholder=True,
        min_qa_sec=2.0,
        max_qa_sec=40.0,
    )
    assert result["qa_report"]["passed"] is True, result["qa_report"]["errors"]
    assert result["qa_report"]["has_audio"] is True


def test_native_clip_audio_auto_tail_trim_and_cutoff_warning(tmp_path: Path) -> None:
    import subprocess
    from scripts.step4_audio import compute_native_trimmed_duration, generate_tts_for_storyboard

    # 1) 순수 함수 경계값 검증
    assert compute_native_trimmed_duration(8.0, 4.6) == (5.2, False)
    assert compute_native_trimmed_duration(8.0, 1.0) == (2.5, False)
    assert compute_native_trimmed_duration(8.0, 7.9) == (8.0, True)
    assert compute_native_trimmed_duration(8.0, None) == (8.0, False)

    # 2) generate_tts_for_storyboard 연동 검증 (8s 클립 4개)
    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "run_trim"
    inbox_dir = run_dir / "04_assets" / "omni_inbox"
    inbox_dir.mkdir(parents=True, exist_ok=True)
    for idx in range(1, 5):
        clip = inbox_dir / f"cut_{idx:02d}.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=c=0x161925:s=360x640:r=30:d=8.0",
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-t", "8.0", "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "aac", "-shortest", str(clip),
            ],
            check=True,
        )
    board = {
        "run_id": "run_trim",
        "title": "자동 꼬리컷 테스트",
        "hook_text": "테스트",
        "audio_strategy": "native_clip_audio",
        "cuts": [
            {
                "cut_id": f"cut_{i:02d}",
                "duration_sec": 8.0,
                "narration": f"대사 {i}",
                "subtitle_lines": [f"자막 {i}"],
                "visual_prompt": "clean single shot",
            }
            for i in range(1, 5)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    fake_ends = {"cut_01.mp4": 4.6, "cut_02.mp4": 1.0, "cut_03.mp4": 7.9, "cut_04.mp4": None}
    timeline = generate_tts_for_storyboard(
        "run_trim",
        runs_dir=runs_dir,
        speech_end_fn=lambda path, _raw: fake_ends[path.name],
    )
    by_id = {c["cut_id"]: c for c in timeline["cuts"]}
    assert by_id["cut_01"]["duration_sec"] == 5.2
    assert by_id["cut_01"]["speech_cutoff_risk"] is False
    assert by_id["cut_02"]["duration_sec"] == 2.5
    assert by_id["cut_02"]["speech_cutoff_risk"] is False
    assert by_id["cut_03"]["duration_sec"] == 8.0
    assert by_id["cut_03"]["speech_cutoff_risk"] is True
    assert by_id["cut_04"]["duration_sec"] == 8.0
    assert by_id["cut_04"]["speech_cutoff_risk"] is False
    assert timeline["total_duration_sec"] == 23.7


def test_step4_omni_new_scene_breaks_last_frame_chaining(tmp_path: Path) -> None:
    import base64
    from unittest.mock import MagicMock, patch
    from scripts.step4_omni import generate_omni_clips

    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "run_new_scene"
    omni_dir = run_dir / "04_assets" / "omni_inbox"
    omni_dir.mkdir(parents=True, exist_ok=True)
    # cut_01이 이미 캐시된 상태
    (omni_dir / "cut_01.mp4").write_bytes(b"fake_prev_video")
    board = {
        "run_id": "run_new_scene",
        "title": "새 씬 차단 테스트",
        "hook_text": "테스트",
        "audio_strategy": "native_clip_audio",
        "cuts": [
            {
                "cut_id": f"cut_{i:02d}",
                "duration_sec": 4.0,
                "narration": f"대사 {i}",
                "subtitle_lines": [f"자막 {i}"],
                "visual_prompt": "clean shot",
                "new_scene": (i == 2),
            }
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    fake_resp = MagicMock()
    fake_resp.id = "int_new_scene"
    fake_resp.status = "completed"
    fake_resp.output_video = MagicMock(data=base64.b64encode(b"fake_mp4").decode("ascii"), uri=None)
    fake_client = MagicMock()
    fake_client.interactions.create.return_value = fake_resp

    with patch("scripts.step4_omni.extract_last_frame") as mock_extract:
        generate_omni_clips(
            "run_new_scene",
            runs_dir=runs_dir,
            api_key="test-key",
            only_cuts=["cut_02"],
            client=fake_client,
        )
        mock_extract.assert_not_called()

    call_kwargs = fake_client.interactions.create.call_args.kwargs
    assert "previous_interaction_id" not in call_kwargs


def test_step4_omni_injects_speech_tone_and_cut_override(tmp_path: Path) -> None:
    import base64
    from unittest.mock import MagicMock
    from scripts.step4_omni import compose_continuous_prompt, generate_omni_clips

    composed = compose_continuous_prompt("cat speaks", voice_tone="deadpan exhausted half-polite tone")
    assert "Voice acting & speech tone direction: deadpan exhausted half-polite tone." in composed

    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "run_tone"
    run_dir.mkdir(parents=True, exist_ok=True)
    board = {
        "run_id": "run_tone",
        "title": "말투 주입 테스트",
        "hook_text": "테스트",
        "audio_strategy": "native_clip_audio",
        "speech_tone": "cynical half-polite Korean office tone",
        "cuts": [
            {
                "cut_id": f"cut_{i:02d}",
                "duration_sec": 4.0,
                "narration": f"대사 {i}",
                "subtitle_lines": [f"자막 {i}"],
                "visual_prompt": "clean shot",
                "new_scene": (i == 2),
                "voice_tone": ("dramatic royal sageuk tone" if i == 2 else None),
            }
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    fake_resp = MagicMock()
    fake_resp.id = "int_tone"
    fake_resp.status = "completed"
    fake_resp.output_video = MagicMock(data=base64.b64encode(b"fake_mp4").decode("ascii"), uri=None)
    fake_client = MagicMock()
    fake_client.interactions.create.return_value = fake_resp

    generate_omni_clips(
        "run_tone",
        runs_dir=runs_dir,
        api_key="test-key",
        only_cuts=["cut_01", "cut_02"],
        client=fake_client,
    )
    calls = fake_client.interactions.create.call_args_list
    cut1_text = calls[0].kwargs["input"][0]["text"]
    cut2_text = calls[1].kwargs["input"][0]["text"]
    assert "Voice acting & speech tone direction: cynical half-polite Korean office tone." in cut1_text
    assert "Voice acting & speech tone direction: dramatic royal sageuk tone." in cut2_text
    assert "cynical half-polite Korean office tone" not in cut2_text


def test_step4_omni_budget_guard_and_last_frame_chaining(tmp_path: Path) -> None:
    from unittest.mock import MagicMock, patch

    import pytest

    from scripts.step4_omni import OmniError, compose_continuous_prompt, estimate_omni_cost_usd, generate_omni_clips

    assert estimate_omni_cost_usd([4.0, 4.0], 0.070) == 0.56
    prompt = compose_continuous_prompt("hero walks", style_bible="neon noir", has_prev_frame=True)
    assert "neon noir" in prompt and "previous frame" in prompt

    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "run_omni_g"
    omni_dir = run_dir / "04_assets" / "omni_inbox"
    omni_dir.mkdir(parents=True)
    (omni_dir / "cut_01.mp4").write_bytes(b"existing-clip")

    board = {
        "run_id": "run_omni_g",
        "title": "가드 테스트",
        "hook_text": "훅",
        "visual_style_bible": "neon noir cyberpunk",
        "cuts": [
            {"cut_id": f"cut_{i:02d}", "duration_sec": 4.0, "visual_prompt": f"scene {i}"}
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    # 클립 상한(3) 초과 시 차단
    with pytest.raises(OmniError, match="실행 상한"):
        generate_omni_clips("run_omni_g", runs_dir=runs_dir, api_key="dummy")

    import base64

    fake_frame = tmp_path / "last.jpg"
    fake_frame.write_bytes(b"jpeg-bytes")
    fake_interaction = MagicMock(
        id="int_1",
        status="completed",
        output_video=MagicMock(data=base64.b64encode(b"mp4-bytes").decode("ascii"), uri=None),
        steps=[],
    )
    fake_client = MagicMock()
    fake_client.interactions.create.return_value = fake_interaction

    with patch("scripts.step4_omni.extract_last_frame", return_value=fake_frame):
        generated = generate_omni_clips(
            "run_omni_g",
            runs_dir=runs_dir,
            api_key="dummy",
            only_cuts=["cut_02"],
            client=fake_client,
        )
    assert generated == [omni_dir / "cut_02.mp4"]
    sent_input = fake_client.interactions.create.call_args.kwargs["input"]
    assert "neon noir cyberpunk" in sent_input[0]["text"]
    assert "previous frame" in sent_input[0]["text"]


def test_two_tone_top_banner_safe_zone_and_genre_fonts(tmp_path: Path) -> None:
    from scripts.config import SAFE_ZONE_TOP_BANNER_PX

    for style_name, expected_font, expected_accent, expect_banner_box, expect_sub_box in (
        ("breaking", "Black Han Sans", "&H006B3BFF&", False, True),
        ("senior", "Pretendard", "&H0066F0FF&", True, True),
    ):
        run_dir = tmp_path / f"run_banner_{style_name}"
        run_dir.mkdir(parents=True)
        board = {
            "run_id": f"run_banner_{style_name}",
            "title": "투톤 배너 테스트",
            "hook_text": "혹시 나도 중독? 7일 리셋 가이드",
            "audio_strategy": "local_tts",
            "content_style": style_name,
            "cuts": [
                {
                    "cut_id": f"cut_{i:02d}",
                    "duration_sec": 4.0,
                    "narration": f"테스트 {i}",
                    "subtitle_lines": [f"자막 {i}"],
                    "visual_prompt": "clean frame",
                }
                for i in range(1, 9)
            ],
        }
        (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
        generate_tts_for_storyboard(f"run_banner_{style_name}", runs_dir=tmp_path, tts_fn=_mock_tts_fn)
        ass_text = build_ass_subtitles(f"run_banner_{style_name}", runs_dir=tmp_path, use_whisper=False).read_text(encoding="utf-8")

        banner_style = next(line for line in ass_text.splitlines() if line.startswith("Style: TopBanner,"))
        default_style = next(line for line in ass_text.splitlines() if line.startswith("Style: Default,"))
        banner_event = next(line for line in ass_text.splitlines() if line.startswith("Dialogue: 1,"))

        assert f"Style: TopBanner,{expected_font}," in banner_style
        assert f",{SAFE_ZONE_TOP_BANNER_PX},1" in banner_style
        assert (f",3,14,0," in banner_style) is expect_banner_box
        assert (f",3,12,0," in default_style) is expect_sub_box
        assert expected_accent in banner_event
        assert r"\N{\c&H00FFFFFF&}" in banner_event
        assert r"{\fscx88\fscy88\t(0,180,\fscx100\fscy100)}" in banner_event


def test_xfade_render_preserves_full_narration_duration(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "run_nopad"
    omni_dir = run_dir / "04_assets" / "omni_inbox"
    omni_dir.mkdir(parents=True)

    # 의도적으로 TTS/스토리보드(4.0s)보다 짧은 2.0s 클립을 cut_01에 배치
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=0x224466:s=1080x1920:r=30:d=2.0",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            str(omni_dir / "cut_01.mp4"),
        ],
        check=True,
    )
    board = {
        "run_id": "run_nopad",
        "title": "끝 끊김 방지 테스트",
        "hook_text": "끝까지 재생 확인",
        "audio_strategy": "local_tts",
        "cut_transition": "fade",
        "cuts": [
            {
                "cut_id": f"cut_{i:02d}",
                "duration_sec": 4.0,
                "narration": f"테스트 {i}",
                "subtitle_lines": [f"자막 {i}"],
                "visual_prompt": "clean frame",
            }
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
    generate_tts_for_storyboard("run_nopad", runs_dir=runs_dir, tts_fn=_mock_tts_fn)
    build_ass_subtitles("run_nopad", runs_dir=runs_dir, use_whisper=False)

    result = render_final_video(
        "run_nopad",
        runs_dir=runs_dir,
        fonts_dir=FONTS_DIR,
        allow_placeholder=True,
        min_qa_sec=20.0,
        max_qa_sec=40.0,
    )
    assert result["qa_report"]["passed"] is True, result["qa_report"]["errors"]
    assert result["qa_report"]["duration_sec"] >= 31.85


def test_step4_omni_full_omni_preset_allows_more_than_3_cuts_and_resets_chain(tmp_path: Path) -> None:
    import base64
    from unittest.mock import MagicMock, patch

    from scripts.step4_omni import generate_omni_clips

    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "run_full_omni"
    omni_dir = run_dir / "04_assets" / "omni_inbox"
    omni_dir.mkdir(parents=True)
    (run_dir / "00_run_config.json").write_text(
        json.dumps(
            {
                "run_id": "run_full_omni",
                "topic_mode": "direct",
                "topic_input": "전 컷 Omni 테스트",
                "engine_preset": "omni_api",
                "audio_strategy": "local_tts",
                "require_gate1_review": False,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    board = {
        "run_id": "run_full_omni",
        "title": "전 컷 Omni 테스트",
        "hook_text": "전 컷 테스트",
        "visual_style_bible": "pixar 3d cat",
        "cuts": [
            {"cut_id": f"cut_{i:02d}", "duration_sec": 4.0, "visual_prompt": f"scene {i}"}
            for i in range(1, 9)
        ],
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    fake_frame = tmp_path / "last.jpg"
    fake_frame.write_bytes(b"jpeg-bytes")
    fake_client = MagicMock()
    fake_client.interactions.create.side_effect = [
        MagicMock(
            id=f"int_{i}",
            status="completed",
            output_video=MagicMock(data=base64.b64encode(b"mp4-bytes").decode("ascii"), uri=None),
            steps=[],
        )
        for i in range(1, 5)
    ]

    with patch("scripts.step4_omni.extract_last_frame", return_value=fake_frame), patch(
        "scripts.step4_omni._probe_video_duration_sec", return_value=4.0
    ):
        generated = generate_omni_clips(
            "run_full_omni",
            runs_dir=runs_dir,
            api_key="dummy",
            only_cuts=["cut_01", "cut_02", "cut_03", "cut_04"],
            client=fake_client,
        )

    assert len(generated) == 4
    calls = fake_client.interactions.create.call_args_list
    assert "previous_interaction_id" not in calls[0].kwargs
    assert calls[1].kwargs["previous_interaction_id"] == "int_1"
    assert calls[2].kwargs["previous_interaction_id"] == "int_2"
    # 4번째 컷은 체인 리셋되어 previous_interaction_id 없이 마지막 프레임 참조로만 이어짐
    assert "previous_interaction_id" not in calls[3].kwargs
    assert "previous frame" in calls[3].kwargs["input"][0]["text"]


def test_per_cut_voice_context_badge_and_silence_beat(tmp_path: Path) -> None:
    run_dir = tmp_path / "run_dialogue"
    run_dir.mkdir(parents=True)
    cuts = [
        {
            "cut_id": "cut_01",
            "duration_sec": 4.0,
            "narration": "평화로운 오후",
            "subtitle_lines": ["평화로운 오후"],
            "voice_name": "ko-KR-SunHiNeural",
            "voice_pitch": "+20Hz",
            "context_badge": "소확행 중",
            "visual_prompt": "calm cat",
        },
        {
            "cut_id": "cut_02",
            "duration_sec": 4.0,
            "narration": "잠깐 얘기할까?",
            "subtitle_lines": ["잠깐 얘기할까?"],
            "voice_name": "ko-KR-InJoonNeural",
            "voice_pitch": "-10Hz",
            "subtitle_color_hex": "#FFE64C",
            "context_badge": "사망 플래그",
            "visual_prompt": "boss shadow",
        },
        {
            "cut_id": "cut_03",
            "duration_sec": 3.0,
            "narration": "",
            "subtitle_lines": ["..."],
            "context_badge": "인생 주마등",
            "visual_prompt": "frozen silence",
        },
        *[
            {
                "cut_id": f"cut_{i:02d}",
                "duration_sec": 4.0,
                "narration": f"대사 {i}",
                "subtitle_lines": [f"대사 {i}"],
                "visual_prompt": "shot",
            }
            for i in range(4, 9)
        ],
    ]
    board = {
        "run_id": "run_dialogue",
        "title": "2인 대화 테스트",
        "hook_text": "잠깐 시간 되세요?",
        "audio_strategy": "local_tts",
        "cuts": cuts,
    }
    (run_dir / "03_storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")

    captured_calls: list[tuple[str, str, str, str]] = []

    def _spy_tts(text: str, out_path: Path, voice: str, rate: str, pitch: str) -> None:
        captured_calls.append((text, voice, rate, pitch))
        _mock_tts_fn(text, out_path, voice, rate, pitch)

    generate_tts_for_storyboard("run_dialogue", runs_dir=tmp_path, tts_fn=_spy_tts)
    assert captured_calls[0][1] == "ko-KR-SunHiNeural" and captured_calls[0][3] == "+20Hz"
    assert captured_calls[1][1] == "ko-KR-InJoonNeural" and captured_calls[1][3] == "-10Hz"
    assert all(text != "" for text, *_ in captured_calls)

    ass_text = build_ass_subtitles("run_dialogue", runs_dir=tmp_path, use_whisper=False).read_text(encoding="utf-8")
    assert "Style: ContextBadge," in ass_text
    assert ",ContextBadge,,0,0,0,,소확행 중" in ass_text
    assert ",ContextBadge,,0,0,0,,사망 플래그" in ass_text
    assert ",ContextBadge,,0,0,0,,인생 주마등" in ass_text
    assert "{\\c&H004CE6FF&}잠깐 얘기할까?" in ass_text


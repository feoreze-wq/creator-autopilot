"""Phase 0 기반(config, schemas, flow_download_sync) 단위 테스트."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from schemas.anchor import ANCHOR_QA_MIN_SCORE, DEFAULT_PRODUCT_FORBIDDEN_ANGLES, AnchorPack, AssetType
from schemas.run_config import EnginePreset, RunConfig, TopicMode
from schemas.run_state import load_run_state, set_flow_login_confirmed
from schemas.storyboard import AudioStrategy, Cut, Storyboard
from scripts.config import (
    APP_ROOT,
    DOC_DIR,
    PROJECT_ROOT,
    ProductionMode,
    ensure_within_workspace,
    get_run_dir,
    load_config,
)
from scripts.flow_download_sync import (
    FlowSyncError,
    VideoMetadata,
    collect_clip,
    take_snapshot,
)


def test_ensure_within_workspace_allows_inside_and_blocks_outside() -> None:
    inside = ensure_within_workspace("app/scripts/config.py")
    assert inside == (APP_ROOT / "scripts" / "config.py").resolve()

    with pytest.raises(ValueError, match="워크스페이스 외부"):
        ensure_within_workspace(PROJECT_ROOT.parent / "outside.txt")


def test_get_run_dir_blocks_path_traversal() -> None:
    with pytest.raises(ValueError, match="유효하지 않은 run_id"):
        get_run_dir("../escape")
    with pytest.raises(ValueError, match="유효하지 않은 run_id"):
        get_run_dir("/abs/path")
    with pytest.raises(ValueError, match="유효하지 않은 run_id"):
        get_run_dir("series/s1/ep01/sub/too_deep")
    with pytest.raises(ValueError, match="유효하지 않은 run_id"):
        get_run_dir("singles/bad..name")


def test_get_run_dir_allows_singles_series_and_build_run_id(tmp_path: Path) -> None:
    from scripts.config import build_run_id

    single_id = build_run_id("20270115_cat")
    assert single_id == "singles/20270115_cat"
    assert get_run_dir(single_id, runs_dir=tmp_path) == (tmp_path / "singles" / "20270115_cat").resolve()

    series_id = build_run_id("yearend", series_id="money_clinic_2027", episode_no=2, sub_track="card_magazine")
    assert series_id == "series/money_clinic_2027/ep02_yearend/card_magazine"
    assert get_run_dir(series_id, runs_dir=tmp_path) == (
        tmp_path / "series" / "money_clinic_2027" / "ep02_yearend" / "card_magazine"
    ).resolve()


def test_load_config_reads_env_and_validates_budget(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    monkeypatch.setenv("FLOW_BATCH_SIZE", "3")
    monkeypatch.setenv("OMNI_VIDEO_RESOLUTION", "720p")
    monkeypatch.setenv("MAX_RUN_BUDGET_USD", "1.50")
    monkeypatch.setenv("MONTHLY_SOFT_CAP_USD", "9.00")

    cfg = load_config(env_file=env_file)
    assert cfg.flow_batch_size == 3
    assert cfg.omni_cost_per_clip_usd == 0.070

    monkeypatch.setenv("MONTHLY_SOFT_CAP_USD", "12.00")
    with pytest.raises(ValidationError):
        load_config(env_file=env_file)


def test_run_config_presets_and_requires_flow() -> None:
    flow_cfg = RunConfig(
        run_id="r1",
        topic_mode=TopicMode.direct,
        topic_input="AI 팁",
        engine_preset=EnginePreset.google_flow,
    )
    assert flow_cfg.requires_flow() is True
    assert flow_cfg.resolve_modes() == [ProductionMode.google_flow]

    hybrid_flow = flow_cfg.model_copy(update={"engine_preset": EnginePreset.hybrid_flow})
    assert hybrid_flow.requires_flow() is True
    assert hybrid_flow.resolve_modes() == [ProductionMode.google_flow, ProductionMode.image_motion]

    omni_cfg = flow_cfg.model_copy(update={"engine_preset": EnginePreset.omni_api})
    assert omni_cfg.requires_flow() is False
    assert omni_cfg.resolve_modes() == [ProductionMode.omni_api]

    from scripts.config import VisualStyle

    styled_cfg = flow_cfg.model_copy(update={"visual_style": VisualStyle.pixar_3d})
    assert "3D" in styled_cfg.effective_visual_style_bible()
    assert flow_cfg.effective_visual_style_bible() == ""


def test_run_config_mutually_exclusive_and_gate1_rule() -> None:
    with pytest.raises(ValidationError, match="상호 배타"):
        RunConfig(
            run_id="r2",
            topic_mode=TopicMode.direct,
            topic_input="제품 소개",
            engine_preset=EnginePreset.image_motion,
            raw_image_path="runs/r2/00_raw/item.png",
            locked_anchor_id="anchor_01",
        )

    with pytest.raises(ValidationError, match="Gate 1"):
        RunConfig(
            run_id="r3",
            topic_mode=TopicMode.benchmark,
            topic_input="@handle",
            engine_preset=EnginePreset.image_motion,
            benchmark_auto=True,
            require_gate1_review=False,
        )


def test_run_state_confirm_and_reset_login(tmp_path: Path) -> None:
    initial = load_run_state("run_01", runs_dir=tmp_path)
    assert initial.flow_login_confirmed is False
    assert initial.flow_login_confirmed_at is None

    confirmed = set_flow_login_confirmed("run_01", True, runs_dir=tmp_path)
    assert confirmed.flow_login_confirmed is True
    assert confirmed.flow_login_confirmed_at is not None

    reloaded = load_run_state("run_01", runs_dir=tmp_path)
    assert reloaded.flow_login_confirmed is True

    reset = set_flow_login_confirmed("run_01", False, runs_dir=tmp_path)
    assert reset.flow_login_confirmed is False
    assert reset.flow_login_confirmed_at is None


def test_anchor_pack_product_defaults_and_qa_lock() -> None:
    pack = AnchorPack(
        anchor_id="prod_1",
        asset_type=AssetType.product,
        original_image_path="orig.png",
        generated_sheet_paths=["sheet1.png", "orig.png"],
        qa_score=ANCHOR_QA_MIN_SCORE,
        locked=True,
    )
    assert pack.forbidden_angles == list(DEFAULT_PRODUCT_FORBIDDEN_ANGLES)
    assert pack.all_reference_paths() == ["orig.png", "sheet1.png"]

    with pytest.raises(ValidationError, match="최소 기준"):
        AnchorPack(
            anchor_id="prod_2",
            asset_type=AssetType.character,
            original_image_path="orig.png",
            qa_score=ANCHOR_QA_MIN_SCORE - 1,
            locked=True,
        )


def test_storyboard_validation() -> None:
    cuts = [
        Cut(
            cut_id=f"cut_{i:02d}",
            duration_sec=4.0,
            narration="테스트",
            subtitle_lines=["한글자막"],
            visual_prompt="no korean text, vertical shot",
        )
        for i in range(1, 10)
    ]
    board = Storyboard(
        run_id="r1",
        title="쇼츠 테스트",
        hook_text="3초 훅",
        audio_strategy=AudioStrategy.local_tts,
        cuts=cuts,
    )
    assert board.total_duration_sec == 36.0

    with pytest.raises(ValidationError, match="최대 12자"):
        Cut(
            cut_id="cut_01",
            duration_sec=4.0,
            subtitle_lines=["열두글자를초과하는긴자막임다"],
            visual_prompt="scene",
        )


def test_flow_download_sync_blocks_unconfirmed_login(tmp_path: Path) -> None:
    dl_dir = tmp_path / "downloads"
    runs_dir = tmp_path / "runs"
    dl_dir.mkdir()
    runs_dir.mkdir()

    with pytest.raises(FlowSyncError, match="로그인이 확인되지 않았습니다"):
        take_snapshot("run_x", download_dir=dl_dir, runs_dir=runs_dir)


def test_flow_download_sync_snapshot_and_collect_vertical_clip(tmp_path: Path) -> None:
    dl_dir = tmp_path / "downloads"
    runs_dir = tmp_path / "runs"
    dl_dir.mkdir()
    runs_dir.mkdir()
    (dl_dir / "old.mp4").write_bytes(b"old-data")

    set_flow_login_confirmed("run_y", True, runs_dir=runs_dir)
    snap_path = take_snapshot("run_y", download_dir=dl_dir, runs_dir=runs_dir)
    snap_data = json.loads(snap_path.read_text(encoding="utf-8"))
    assert snap_data["existing_mp4"] == ["old.mp4"]

    new_clip = dl_dir / "flow_new.mp4"
    new_clip.write_bytes(b"vertical-mp4-content")

    with patch(
        "scripts.flow_download_sync.probe_video_metadata",
        return_value=VideoMetadata(width=1080, height=1920, duration_sec=4.2),
    ):
        dest = collect_clip(
            "run_y",
            "cut_01",
            download_dir=dl_dir,
            runs_dir=runs_dir,
            timeout_sec=5.0,
            poll_interval_sec=0.01,
        )

    assert dest == runs_dir / "run_y" / "04_assets" / "flow_inbox" / "cut_01.mp4"
    assert dest.exists()
    assert not new_clip.exists()
    assert "cut_01" in load_run_state("run_y", runs_dir=runs_dir).completed_cuts


def test_edge_tts_installed_and_default_config(tmp_path: Path) -> None:
    import edge_tts

    assert edge_tts is not None
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    cfg = load_config(env_file=env_file)
    assert cfg.edge_tts_voice == "ko-KR-SunHiNeural"
    assert cfg.edge_tts_rate == "+0%"
    assert cfg.edge_tts_pitch == "+0Hz"


def test_localrule_bootstrap_prompt_and_wiki_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    localrule_path = PROJECT_ROOT / ".agents" / "rules" / "localrule.md"
    assert localrule_path.is_file()
    assert "trigger: always_on" in localrule_path.read_text(encoding="utf-8")
    assert not (PROJECT_ROOT / "localrule.md").exists()

    bootstrap_path = DOC_DIR / "bootstrap_prompt.md"
    assert bootstrap_path.is_file()
    bootstrap_text = bootstrap_path.read_text(encoding="utf-8")
    assert "<OBSIDIAN_WIKI_DIR>" in bootstrap_text
    assert "trigger: always_on" in bootstrap_text
    assert "/Users/" not in bootstrap_text
    assert "C:\\Users\\" not in bootstrap_text
    assert "AI_Video" not in bootstrap_text
    assert "ai-shorts" not in bootstrap_text

    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    monkeypatch.setenv("OBSIDIAN_WIKI_DIR", str(tmp_path / "obsidian-wiki"))
    cfg = load_config(env_file=env_file)
    assert cfg.obsidian_wiki_dir == (tmp_path / "obsidian-wiki").resolve()


def test_env_example_and_obsidian_wiki_check(tmp_path: Path) -> None:
    from scripts.step0_check import _check_obsidian_wiki

    env_example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "/Users/" not in env_example

    agents_md = (PROJECT_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "/Users/" not in agents_md
    assert "C:\\Users\\" not in agents_md

    gitignore_lines = {
        line.strip()
        for line in (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    for required_pattern in (".agents/rules/localrule.md", ".env.*", "!.env.example", ".DS_Store", "data/"):
        assert required_pattern in gitignore_lines

    assert _check_obsidian_wiki(None).passed is False
    assert _check_obsidian_wiki(Path("/path/to/your/obsidian/wiki")).passed is False

    empty_wiki = tmp_path / "empty_wiki"
    empty_wiki.mkdir()
    missing_index = _check_obsidian_wiki(empty_wiki)
    assert missing_index.passed is False
    assert "wiki/index.md" in missing_index.detail

    valid_wiki = tmp_path / "valid_wiki"
    (valid_wiki / "wiki").mkdir(parents=True)
    (valid_wiki / "wiki" / "index.md").write_text("# Index\n", encoding="utf-8")
    assert _check_obsidian_wiki(valid_wiki).passed is True


def test_flow_download_sync_rejects_horizontal_clip(tmp_path: Path) -> None:
    dl_dir = tmp_path / "downloads"
    runs_dir = tmp_path / "runs"
    dl_dir.mkdir()
    runs_dir.mkdir()

    set_flow_login_confirmed("run_z", True, runs_dir=runs_dir)
    take_snapshot("run_z", download_dir=dl_dir, runs_dir=runs_dir)

    bad_clip = dl_dir / "landscape.mp4"
    bad_clip.write_bytes(b"landscape-mp4")

    with patch(
        "scripts.flow_download_sync.probe_video_metadata",
        return_value=VideoMetadata(width=1920, height=1080, duration_sec=4.0),
    ):
        with pytest.raises(FlowSyncError, match="세로 비율"):
            collect_clip(
                "run_z",
                "cut_02",
                download_dir=dl_dir,
                runs_dir=runs_dir,
                timeout_sec=5.0,
                poll_interval_sec=0.01,
            )

    assert bad_clip.exists()


def test_flow_download_sync_macos_prepare_and_verify_inbox(tmp_path: Path) -> None:
    from scripts.flow_download_sync import prepare_inbox, verify_inbox_clips

    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    set_flow_login_confirmed("run_mac", True, runs_dir=runs_dir)

    inbox_dir = prepare_inbox("run_mac", ["cut_01", "cut_02"], runs_dir=runs_dir)
    assert inbox_dir == runs_dir / "run_mac" / "04_assets" / "flow_inbox"
    assert inbox_dir.is_dir()

    with pytest.raises(FlowSyncError, match="이동되지 않은 클립"):
        verify_inbox_clips("run_mac", ["cut_01", "cut_02"], runs_dir=runs_dir)

    (inbox_dir / "cut_01.mp4").write_bytes(b"clip-1")
    (inbox_dir / "cut_02.mp4").write_bytes(b"clip-2")

    with patch(
        "scripts.flow_download_sync.probe_video_metadata",
        return_value=VideoMetadata(width=1080, height=1920, duration_sec=4.0),
    ):
        verified = verify_inbox_clips("run_mac", ["cut_01", "cut_02"], runs_dir=runs_dir)

    assert len(verified) == 2
    assert load_run_state("run_mac", runs_dir=runs_dir).completed_cuts == ["cut_01", "cut_02"]

    with patch(
        "scripts.flow_download_sync.probe_video_metadata",
        return_value=VideoMetadata(width=1920, height=1080, duration_sec=4.0),
    ):
        with pytest.raises(FlowSyncError, match="세로 비율"):
            verify_inbox_clips("run_mac", ["cut_01", "cut_02"], runs_dir=runs_dir)


def test_step0_check_chrome_download_dir_os_branch(tmp_path: Path) -> None:
    from scripts.step0_check import _check_chrome_download_dir

    missing_dir = tmp_path / "nonexistent"
    assert _check_chrome_download_dir(missing_dir, platform_name="darwin").passed is True
    assert _check_chrome_download_dir(missing_dir, platform_name="win32").passed is False
    assert _check_chrome_download_dir(tmp_path, platform_name="win32").passed is True


def test_step0_check_bootstrap_local_assets_generates_bgm_sfx_and_skips_existing(tmp_path: Path) -> None:
    from scripts.step0_check import DEFAULT_FONT_SOURCES, bootstrap_local_assets

    fonts_dir = tmp_path / "fonts"
    bgm_dir = tmp_path / "bgm"
    sfx_dir = tmp_path / "sfx"
    fonts_dir.mkdir()
    for filename, _ in DEFAULT_FONT_SOURCES:
        (fonts_dir / filename).write_bytes(b"existing-font")

    first = bootstrap_local_assets(fonts_dir=fonts_dir, bgm_dir=bgm_dir, sfx_dir=sfx_dir)
    assert all(item.passed for item in first)
    assert "스킵" in first[0].detail
    assert (bgm_dir / "default_bgm_loop.wav").stat().st_size > 0
    for name in ("sfx_pop.wav", "sfx_ding.wav", "sfx_whoosh.wav"):
        assert (sfx_dir / name).stat().st_size > 0

    second = bootstrap_local_assets(fonts_dir=fonts_dir, bgm_dir=bgm_dir, sfx_dir=sfx_dir)
    assert all(item.passed and "스킵" in item.detail for item in second)


def test_flow_music_windows_collect_and_macos_verify(tmp_path: Path) -> None:
    from scripts.flow_download_sync import collect_music, prepare_bgm_inbox, verify_bgm

    dl_dir = tmp_path / "downloads"
    runs_dir = tmp_path / "runs"
    bgm_dir = tmp_path / "bgm"
    dl_dir.mkdir()
    runs_dir.mkdir()

    set_flow_login_confirmed("run_bgm", True, runs_dir=runs_dir)
    snap_path = take_snapshot("run_bgm", download_dir=dl_dir, runs_dir=runs_dir)
    snap_data = json.loads(snap_path.read_text(encoding="utf-8"))
    assert "existing_audio" in snap_data

    new_track = dl_dir / "lyria_track.wav"
    new_track.write_bytes(b"wav-audio-data")

    with patch("scripts.flow_download_sync.probe_audio_duration", return_value=35.0):
        dest = collect_music(
            "run_bgm",
            "theme_01",
            download_dir=dl_dir,
            runs_dir=runs_dir,
            bgm_dir=bgm_dir,
            timeout_sec=5.0,
            poll_interval_sec=0.01,
        )

    assert dest == bgm_dir / "theme_01.wav"
    assert dest.exists()
    assert not new_track.exists()

    prepared = prepare_bgm_inbox("run_bgm", "theme_02", runs_dir=runs_dir, bgm_dir=bgm_dir)
    assert prepared == bgm_dir

    with pytest.raises(FlowSyncError, match="이동된 BGM 파일"):
        verify_bgm("run_bgm", "theme_02", runs_dir=runs_dir, bgm_dir=bgm_dir)

    manual_track = bgm_dir / "theme_02.mp3"
    manual_track.write_bytes(b"mp3-audio-data")
    with patch("scripts.flow_download_sync.probe_audio_duration", return_value=42.0):
        verified = verify_bgm("run_bgm", "theme_02", runs_dir=runs_dir, bgm_dir=bgm_dir)
    assert verified == manual_track


def test_fact_pack_schema_and_prompt_context() -> None:
    from schemas.fact_pack import FactItem, FactPack, FactSource

    cfg = RunConfig(
        run_id="r_fact",
        topic_mode=TopicMode.fact_data,
        topic_input="opendart:00126380",
        engine_preset=EnginePreset.image_motion,
    )
    assert cfg.topic_mode == TopicMode.fact_data

    pack = FactPack(
        run_id="r_fact",
        query="opendart:00126380",
        collected_at="2026-12-27T00:00:00+00:00",
        items=[
            FactItem(
                source=FactSource.opendart,
                title="삼성전자 — 사업보고서",
                published_date="20260315",
                metrics={"매출액": "1000 KRW"},
                source_url="https://dart.fss.or.kr/dsaf001/main.do?rcpNo=123",
            )
        ],
    )
    ctx = pack.to_prompt_context()
    assert "삼성전자 — 사업보고서" in ctx
    assert "매출액=1000 KRW" in ctx


def test_fact_collector_opendart_and_policy_news_mock(tmp_path: Path) -> None:
    from unittest.mock import MagicMock

    from schemas.fact_pack import FactPack
    from scripts.fact_collector import (
        fetch_opendart_disclosures,
        fetch_opendart_financials,
        fetch_policy_news,
        save_fact_pack,
    )

    mock_list_resp = MagicMock()
    mock_list_resp.json.return_value = {
        "status": "000",
        "list": [
            {
                "corp_name": "테스트기업",
                "stock_code": "000001",
                "report_nm": "배당 결정",
                "rcept_no": "20261227000001",
                "rcept_dt": "20261227",
                "flr_nm": "테스트기업",
            }
        ],
    }
    mock_fin_resp = MagicMock()
    mock_fin_resp.json.return_value = {
        "status": "000",
        "list": [
            {"account_nm": "매출액", "thstrm_amount": "500,000", "currency": "KRW"},
            {"account_nm": "영업이익", "thstrm_amount": "80,000", "currency": "KRW"},
        ],
    }
    mock_xml_resp = MagicMock()
    mock_xml_resp.text = """<rss version="2.0"><channel><item>
        <title>청년 <b>주거</b> 지원 신규 정책</title>
        <link>https://news.google.com/rss/articles/policy1</link>
        <pubDate>Sun, 27 Dec 2026 01:00:00 GMT</pubDate>
        <description>&lt;p&gt;2027년 시행 예정&lt;/p&gt;</description>
        <source url="https://www.korea.kr">대한민국 정책브리핑</source>
    </item></channel></rss>"""

    with patch("scripts.fact_collector.requests.get", side_effect=[mock_list_resp, mock_fin_resp, mock_xml_resp]):
        disclosures = fetch_opendart_disclosures("dummy_key", corp_code="00126380")
        fin = fetch_opendart_financials("dummy_key", corp_code="00126380", bsns_year="2025")
        policies = fetch_policy_news(keyword="청년 주거", official_only=True, limit=5)

    assert len(disclosures) == 1
    assert disclosures[0].metrics["종목코드"] == "000001"
    assert fin is not None and fin.metrics["영업이익"] == "80,000 KRW"
    assert len(policies) == 1
    assert policies[0].title == "청년 주거 지원 신규 정책"
    assert policies[0].metrics["언론사"] == "대한민국 정책브리핑"

    saved = save_fact_pack(
        FactPack(
            run_id="run_fact",
            query="policy:주거",
            collected_at="2026-12-27T00:00:00+00:00",
            items=[*disclosures, fin, *policies],
        ),
        runs_dir=tmp_path,
    )
    assert saved == tmp_path / "run_fact" / "01_collect" / "fact_pack.json"
    assert saved.exists()


def test_step0_check_optional_fact_apis() -> None:
    from scripts.step0_check import _check_opendart_api

    dart_empty = _check_opendart_api("")
    dart_placeholder = _check_opendart_api("your_opendart_api_key")
    assert dart_empty.passed is True and "선택 미설정" in dart_empty.detail
    assert dart_placeholder.passed is True and "선택 미설정" in dart_placeholder.detail

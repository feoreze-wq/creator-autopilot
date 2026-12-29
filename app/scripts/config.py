"""AI_Video 워크스페이스 단일 출처(SSOT) 설정 및 경로 가드 모듈."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field, model_validator

# 모든 경로는 APP_ROOT(코드·문서·데이터)와 PROJECT_ROOT(루트 환경·보안·실행 산출물)에서 동적 계산한다.
APP_ROOT: Path = Path(__file__).resolve().parent.parent
PROJECT_ROOT: Path = APP_ROOT.parent
SECRETS_DIR: Path = PROJECT_ROOT
SCRIPTS_DIR: Path = APP_ROOT / "scripts"
SCHEMAS_DIR: Path = APP_ROOT / "schemas"
TESTS_DIR: Path = APP_ROOT / "tests"
DATA_DIR: Path = APP_ROOT / "data"
SERIES_DIR: Path = DATA_DIR / "series"
COUPANG_CACHE_DIR: Path = DATA_DIR / "coupang_cache"
COUPANG_LINKS_PATH: Path = DATA_DIR / "coupang_links.json"
INPOCK_BOARD_PATH: Path = DATA_DIR / "inpock_board.json"
RUNS_DIR: Path = PROJECT_ROOT / "runs"
SINGLES_RUNS_DIR: Path = RUNS_DIR / "singles"
SERIES_RUNS_DIR: Path = RUNS_DIR / "series"
DOC_DIR: Path = APP_ROOT / "doc"
ASSETS_DIR: Path = APP_ROOT / "assets"
FONTS_DIR: Path = ASSETS_DIR / "fonts"
BGM_DIR: Path = ASSETS_DIR / "audio" / "bgm"
SFX_DIR: Path = ASSETS_DIR / "audio" / "sfx"
LOCKED_ANCHORS_DIR: Path = ASSETS_DIR / "locked_anchors"
RULES_DIR: Path = PROJECT_ROOT / ".agents" / "rules"
SKILLS_DIR: Path = PROJECT_ROOT / ".agents" / "skills"

REQUIRED_DIRS: tuple[Path, ...] = (
    SCRIPTS_DIR,
    SCHEMAS_DIR,
    TESTS_DIR,
    DATA_DIR,
    RUNS_DIR,
    SINGLES_RUNS_DIR,
    SERIES_RUNS_DIR,
    DOC_DIR,
    ASSETS_DIR,
    FONTS_DIR,
    BGM_DIR,
    SFX_DIR,
    LOCKED_ANCHORS_DIR,
    RULES_DIR,
    SKILLS_DIR,
)

REQUIRED_RULE_FILES: tuple[Path, ...] = (
    PROJECT_ROOT / "AGENTS.md",
    RULES_DIR / "localrule.md",
    APP_ROOT / "channel_bible.md",
    DOC_DIR / "bootstrap_prompt.md",
    PROJECT_ROOT / ".env.example",
    PROJECT_ROOT / ".gitignore",
    PROJECT_ROOT / ".antigravityignore",
)

REQUIRED_SKILLS: tuple[str, ...] = (
    "auto-shorts",
    "auto-comic",
    "anchor-forge",
    "step3-storyboard",
    "flow-browser",
    "publish-browser",
)

# Shorts 규격 상수 (SSOT)
SHORTS_WIDTH: int = 1080
SHORTS_HEIGHT: int = 1920
SHORTS_FPS: int = 30
SHORTS_MIN_DURATION_SEC: int = 30
SHORTS_MAX_DURATION_SEC: int = 90
DEFAULT_TARGET_DURATION_SEC: int = 40
CUT_MIN_EFFECTIVE_SEC: float = 3.5
CUT_MAX_EFFECTIVE_SEC: float = 5.5
CUT_MIN_SCHEMA_SEC: float = 2.0
CUT_MAX_SCHEMA_SEC: float = 8.0
SUBTITLE_MAX_CHARS_PER_LINE: int = 12
SUBTITLE_MAX_LINES: int = 2
SAFE_ZONE_BOTTOM_PX: int = 360
SAFE_ZONE_RIGHT_PX: int = 120
SAFE_ZONE_TOP_BANNER_PX: int = 240
DEFAULT_SUBTITLE_FONT_NAME: str = "Pretendard"
DEFAULT_SUBTITLE_POSITION: str = "bottom"
DEFAULT_SUBTITLE_PRIMARY_COLOR: str = "#FFFFFF"
DEFAULT_SUBTITLE_ACCENT_COLOR: str = "#FFE64C"
DEFAULT_SUBTITLE_OUTLINE_COLOR: str = "#000000"
DEFAULT_SUBTITLE_SHOW_TOP_BANNER: bool = True
DEFAULT_CUT_TRANSITION: str = "fade"
DEFAULT_TRANSITION_DURATION_SEC: float = 0.25
NATIVE_AUDIO_EDGE_FADE_SEC: float = 0.05
NATIVE_SPEECH_TAIL_SEC: float = 0.6
NATIVE_MIN_TRIMMED_CUT_SEC: float = 2.5
ALLOWED_SUBTITLE_POSITIONS: tuple[str, ...] = ("bottom", "center", "upper")
ALLOWED_CUT_TRANSITIONS: tuple[str, ...] = ("none", "fade", "fadeblack")
HEX_COLOR_PATTERN = re.compile(r"^#?[0-9A-Fa-f]{6}$")

# Audio 3-track 기준
NARRATION_TARGET_LUFS: float = -14.0
BGM_DUCKING_DB: float = -20.0

# Flow 배치·대기·다운로드 검증 상수
FLOW_MIN_BATCH_SIZE: int = 1
FLOW_MAX_BATCH_SIZE: int = 4
DEFAULT_FLOW_BASE_URL: str = "https://flow.google.com"
DEFAULT_FLOW_MUSIC_URL: str = "https://flow.google.com"
DEFAULT_FLOW_BATCH_SIZE: int = 3
DEFAULT_FLOW_WAIT_SECONDS: int = 120
POLL_INTERVAL_SEC: float = 0.5
STABLE_CHECKS_REQUIRED: int = 2
MIN_FLOW_CLIP_SEC: float = 2.0
MAX_FLOW_CLIP_SEC: float = 20.0
MIN_FLOW_MUSIC_SEC: float = 5.0
MAX_FLOW_MUSIC_SEC: float = 600.0
DEFAULT_DOWNLOAD_TIMEOUT_SEC: float = 60.0

# 모델 및 예산 상수
DEFAULT_GEMINI_ANALYSIS_MODEL: str = "gemini-3.1-flash-lite"
DEFAULT_GEMINI_VIDEO_MODEL: str = "gemini-omni-1.2-flash"
DEFAULT_GEMINI_IMAGE_MODEL: str = "gemini-nano-banana-3"
FALLBACK_GEMINI_IMAGE_MODEL: str = "gemini-3.1-flash-image"
DEFAULT_GEMINI_MUSIC_MODEL: str = "lyria-4"
LYRIA_COST_PER_TRACK_USD: float = 0.10
DEFAULT_OPENDART_BASE_URL: str = "https://opendart.fss.or.kr/api"

# 쿠팡 파트너스 Open API (승인 후 키 발급 시 활성화). 경로는 키 발급 후 공식 문서와 대조해 확정한다.
COUPANG_API_BASE: str = "https://api-gateway.coupang.com"
COUPANG_API_PREFIX: str = "/v2/providers/affiliate_open_api/apis/openapi/v1"
COUPANG_DISCLOSURE: str = "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
COUPANG_PRICE_DISCLAIMER: str = "가격·재고는 작성 시점 기준이며 변동될 수 있습니다. 최신 정보는 링크에서 확인하세요."
DEFAULT_POLICY_RSS_URL: str = "https://news.google.com/rss/search"
DEFAULT_OMNI_VIDEO_RESOLUTION: str = "720p"
OMNI_RESOLUTION_COSTS_USD: dict[str, float] = {
    "360p": 0.023,
    "720p": 0.070,
    "1080p": 0.104,
    "4k": 0.209,
}
MONTHLY_HARD_CREDIT_USD: float = 10.00
DEFAULT_MONTHLY_SOFT_CAP_USD: float = 9.00
DEFAULT_MAX_RUN_BUDGET_USD: float = 1.50
DEFAULT_MAX_VIDEO_CLIPS_PER_RUN: int = 3
FULL_OMNI_MAX_CLIPS_PER_RUN: int = 10
FULL_OMNI_MAX_RUN_BUDGET_USD: float = 5.50
OMNI_MIN_CLIP_SEC: int = 3
OMNI_MAX_INTERACTION_CHAIN_LEN: int = 3
IMAGE_SUFFIXES: tuple[str, ...] = (".png", ".jpg", ".jpeg", ".webp")
AUDIO_SUFFIXES: tuple[str, ...] = (".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac")
FACT_PACK_REL_PATH: Path = Path("01_collect") / "fact_pack.json"
API_USAGE_LEDGER_PATH: Path = DATA_DIR / "api_usage_ledger.json"
IMAGE_COST_BY_MODEL_USD: dict[str, float] = {
    "gemini-nano-banana-3": 0.04,
    "gemini-3.1-flash-image": 0.08,
}
DEFAULT_CHROME_DOWNLOAD_DIR: str = "~/Downloads"
DEFAULT_AUDIO_STRATEGY: str = "local_tts"
DEFAULT_EDGE_TTS_VOICE: str = "ko-KR-SunHiNeural"
DEFAULT_EDGE_TTS_RATE: str = "+0%"
DEFAULT_EDGE_TTS_PITCH: str = "+0Hz"


class ProductionMode(str, Enum):
    """개별 컷에 할당할 수 있는 영상 생성 방식."""

    image_motion = "image_motion"
    google_flow = "google_flow"
    omni_api = "omni_api"
    raw_clip = "raw_clip"


class ContentStyle(str, Enum):
    """영상 성격별 풀스택 제작 프로필 식별자."""

    info = "info"
    story = "story"
    review = "review"
    breaking = "breaking"
    senior = "senior"


class VisualStyle(str, Enum):
    """Gate 0 이미지·영상 표현 화풍(Visual Style) 식별자."""

    photorealistic = "photorealistic"
    pixar_3d = "pixar_3d"
    webtoon_2d = "webtoon_2d"
    anime = "anime"
    clay_miniature = "clay_miniature"
    cyber_neon = "cyber_neon"


VISUAL_STYLE_BIBLES: dict[VisualStyle, str] = {
    VisualStyle.photorealistic: (
        "Photorealistic cinematic film still, natural lighting, shallow depth of field, "
        "35mm lens realism, authentic Korean setting, vertical 9:16 framing, no text, no watermarks"
    ),
    VisualStyle.pixar_3d: (
        "3D Pixar-style animated film look, expressive characters, soft global illumination, "
        "rich tactile textures, warm cinematic depth of field, vertical 9:16 framing, no text, no watermarks"
    ),
    VisualStyle.webtoon_2d: (
        "Modern Korean webtoon 2D digital illustration style, crisp clean line art, "
        "vibrant cel-shaded coloring, expressive comedic reactions, vertical 9:16 framing, no text, no watermarks"
    ),
    VisualStyle.anime: (
        "High-detail Japanese emotional anime film style, luminous sky and golden sunlight, "
        "painterly backgrounds, soft atmospheric glow, vertical 9:16 framing, no text, no watermarks"
    ),
    VisualStyle.clay_miniature: (
        "Handcrafted stop-motion clay miniature diorama style, subtle fingerprint clay textures, "
        "tilt-shift lens blur, cozy studio softbox lighting, vertical 9:16 framing, no text, no watermarks"
    ),
    VisualStyle.cyber_neon: (
        "Sleek futuristic 3D cyberpunk neon motion aesthetic, moody dark background with glowing cyan and magenta rim lights, "
        "volumetric fog, crisp modern visuals, vertical 9:16 framing, no text, no watermarks"
    ),
}


def resolve_visual_style_bible(visual_style: VisualStyle | str | None) -> str:
    """VisualStyle에 대응하는 공통 영문 화풍 바이블 문장을 반환한다."""
    if visual_style is None:
        return ""
    style = visual_style if isinstance(visual_style, VisualStyle) else VisualStyle(str(visual_style).strip())
    return VISUAL_STYLE_BIBLES[style]


@dataclass(frozen=True)
class GenreProfile:
    """장르별 TTS 속도/피치·자막·진행 바·모션 자동 최적화 프로필."""

    tts_rate: str
    tts_pitch: str
    subtitle_fontsize: int
    bgm_ducking_db: float
    trim_silence: bool
    split_subtitles: bool
    show_progress_bar: bool
    alternate_zoom: bool
    accent_color_hex: str = DEFAULT_SUBTITLE_ACCENT_COLOR
    banner_font: str = DEFAULT_SUBTITLE_FONT_NAME
    banner_fontsize: int = 86
    banner_line2_color_hex: str = "#FFFFFF"
    banner_use_box: bool = False
    subtitle_use_box: bool = False


DEFAULT_SUBTITLE_FONTSIZE: int = 74

GENRE_PROFILES: dict[ContentStyle, GenreProfile] = {
    ContentStyle.info: GenreProfile("+15%", "+0Hz", 74, -20.0, True, True, True, True, "#FFE64C", "Do Hyeon", 88, "#FFFFFF", False, True),
    ContentStyle.senior: GenreProfile("-5%", "+0Hz", 86, -24.0, True, False, True, False, "#FFF066", "Pretendard", 90, "#FFFFFF", True, True),
    ContentStyle.review: GenreProfile("+8%", "+0Hz", 74, -20.0, True, True, True, True, "#2EE59D", "Do Hyeon", 86, "#FFFFFF", False, True),
    ContentStyle.breaking: GenreProfile("+18%", "+2Hz", 78, -20.0, True, True, True, True, "#FF3B6B", "Black Han Sans", 94, "#FFFFFF", False, True),
    ContentStyle.story: GenreProfile("+0%", "+0Hz", 70, -18.0, False, False, False, False, "#FFB84D", "Pretendard", 82, "#FFFFFF", False, False),
}


def hex_to_ass_color(hex_color: str) -> str:
    """#RRGGBB HEX 색상을 ASS BGR 포맷(&H00BBGGRR&)으로 변환한다."""
    cleaned = (hex_color or "").strip()
    if not HEX_COLOR_PATTERN.match(cleaned):
        raise ValueError(f"유효한 HEX 색상이 아닙니다(예: #FFE64C): {hex_color!r}")
    digits = cleaned.lstrip("#").upper()
    rr, gg, bb = digits[0:2], digits[2:4], digits[4:6]
    return f"&H00{bb}{gg}{rr}&"

CONTENT_STYLE_TTS_PRESETS: dict[ContentStyle, tuple[str, str]] = {
    style: (profile.tts_rate, profile.tts_pitch) for style, profile in GENRE_PROFILES.items()
}

# (자막 폰트 크기px, BGM 덕킹 dB)
CONTENT_STYLE_VISUAL_PRESETS: dict[ContentStyle, tuple[int, float]] = {
    style: (profile.subtitle_fontsize, profile.bgm_ducking_db) for style, profile in GENRE_PROFILES.items()
}

_GENRE_KEYWORDS: tuple[tuple[ContentStyle, tuple[str, ...]], ...] = (
    (
        ContentStyle.senior,
        ("시니어", "어르신", "노년", "65세", "60세", "70세", "기초연금", "노령연금", "정년", "은퇴", "혈당", "혈압", "관절", "치매", "건강"),
    ),
    (
        ContentStyle.breaking,
        ("속보", "긴급", "충격", "top", "1위", "순위", "랭킹", "베스트"),
    ),
    (
        ContentStyle.review,
        ("리뷰", "후기", "추천템", "비교", "언박싱", "꿀팁", "사용법", "가성비"),
    ),
    (
        ContentStyle.story,
        ("이야기", "사연", "감동", "명언", "동기부여", "브이로그", "에세이", "일상"),
    ),
)


def infer_content_style(topic_text: str, *, topic_mode: str | None = None) -> ContentStyle:
    """주제 텍스트 키워드를 바탕으로 최적의 ContentStyle을 동적 판별한다."""
    lowered = (topic_text or "").lower()
    for style, keywords in _GENRE_KEYWORDS:
        if any(kw in lowered for kw in keywords):
            return style
    if topic_mode == "fact_data":
        return ContentStyle.info
    return ContentStyle.info


def resolve_genre_profile(content_style: ContentStyle | str | None) -> GenreProfile:
    """ContentStyle에 맞는 풀스택 GenreProfile을 반환한다."""
    if content_style is None:
        return GenreProfile(
            tts_rate=DEFAULT_EDGE_TTS_RATE,
            tts_pitch=DEFAULT_EDGE_TTS_PITCH,
            subtitle_fontsize=DEFAULT_SUBTITLE_FONTSIZE,
            bgm_ducking_db=BGM_DUCKING_DB,
            trim_silence=True,
            split_subtitles=False,
            show_progress_bar=False,
            alternate_zoom=False,
        )
    style = content_style if isinstance(content_style, ContentStyle) else ContentStyle(str(content_style).strip())
    return GENRE_PROFILES[style]


def resolve_tts_prosody(
    content_style: ContentStyle | str | None,
    *,
    default_rate: str = DEFAULT_EDGE_TTS_RATE,
    default_pitch: str = DEFAULT_EDGE_TTS_PITCH,
) -> tuple[str, str]:
    """ContentStyle에 맞는 (rate, pitch) 튜플을 반환한다."""
    if content_style is None:
        return (default_rate, default_pitch)
    style = content_style if isinstance(content_style, ContentStyle) else ContentStyle(str(content_style).strip())
    return CONTENT_STYLE_TTS_PRESETS[style]


def resolve_style_visuals(
    content_style: ContentStyle | str | None,
    *,
    default_fontsize: int = DEFAULT_SUBTITLE_FONTSIZE,
    default_bgm_ducking_db: float = BGM_DUCKING_DB,
) -> tuple[int, float]:
    """ContentStyle에 맞는 (자막 폰트 크기, BGM 덕킹 dB) 튜플을 반환한다."""
    if content_style is None:
        return (default_fontsize, default_bgm_ducking_db)
    style = content_style if isinstance(content_style, ContentStyle) else ContentStyle(str(content_style).strip())
    return CONTENT_STYLE_VISUAL_PRESETS[style]


def ensure_within_workspace(path: Path | str) -> Path:
    """주어진 경로가 PROJECT_ROOT 내부인지 검증하고 절대 경로로 반환한다."""
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    resolved = candidate.resolve()
    root_resolved = PROJECT_ROOT.resolve()
    if not resolved.is_relative_to(root_resolved):
        raise ValueError(
            f"워크스페이스 외부 경로 접근이 차단되었습니다: {resolved} (허용 루트: {root_resolved})"
        )
    return resolved


RUN_SEGMENT_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
MAX_RUN_ID_DEPTH = 4


def _validate_run_segment(segment: str, *, label: str = "run_id") -> str:
    cleaned = (segment or "").strip()
    if not cleaned or cleaned in {".", ".."} or ".." in cleaned or not RUN_SEGMENT_PATTERN.match(cleaned):
        raise ValueError(f"유효하지 않은 {label} 입니다: {segment!r}")
    return cleaned


def build_run_id(
    slug: str,
    *,
    series_id: str | None = None,
    episode_no: int | None = None,
    sub_track: str | None = None,
) -> str:
    """단편(singles/) 또는 시리즈(series/{series_id}/epNN_{slug}) 표준 run_id를 생성한다."""
    safe_slug = _validate_run_segment(slug, label="slug")
    if series_id:
        safe_series = _validate_run_segment(series_id, label="series_id")
        ep = 1 if episode_no is None else int(episode_no)
        if ep < 1:
            raise ValueError(f"episode_no는 1 이상이어야 합니다: {episode_no!r}")
        parts = ["series", safe_series, f"ep{ep:02d}_{safe_slug}"]
    else:
        parts = ["singles", safe_slug]
    if sub_track:
        parts.append(_validate_run_segment(sub_track, label="sub_track"))
    return "/".join(parts)


def get_run_dir(run_id: str, runs_dir: Path | None = None) -> Path:
    """run_id(평면 또는 singles/ · series/ 하위 최대 4단계)의 경로 순회를 차단하고 run 디렉터리를 반환한다."""
    if not run_id or "\\" in run_id or run_id.startswith("/") or run_id.endswith("/"):
        raise ValueError(f"유효하지 않은 run_id 입니다: {run_id!r}")
    segments = run_id.split("/")
    if len(segments) > MAX_RUN_ID_DEPTH:
        raise ValueError(f"유효하지 않은 run_id 입니다(깊이 초과): {run_id!r}")
    for seg in segments:
        _validate_run_segment(seg, label="run_id")
    base = RUNS_DIR if runs_dir is None else runs_dir
    run_path = (base / Path(*segments)).resolve()
    if runs_dir is None:
        return ensure_within_workspace(run_path)
    if not run_path.is_relative_to(base.resolve()):
        raise ValueError(f"run_id 경로가 runs_dir 범위를 벗어났습니다: {run_path}")
    return run_path


class AppConfig(BaseModel):
    """환경변수(.env)로부터 검증된 런타임 설정."""

    youtube_api_key: str = ""
    gemini_api_key: str = ""
    opendart_api_key: str = ""
    coupang_access_key: str = ""
    coupang_secret_key: str = ""
    coupang_sub_id: str = ""
    inpock_public_url: str = ""
    chrome_download_dir: Path = Field(
        default_factory=lambda: Path(DEFAULT_CHROME_DOWNLOAD_DIR).expanduser()
    )
    video_production_mode: ProductionMode = ProductionMode.google_flow
    shorts_min_duration_sec: int = SHORTS_MIN_DURATION_SEC
    shorts_max_duration_sec: int = SHORTS_MAX_DURATION_SEC
    default_target_duration_sec: int = DEFAULT_TARGET_DURATION_SEC
    default_audio_strategy: str = DEFAULT_AUDIO_STRATEGY
    edge_tts_voice: str = DEFAULT_EDGE_TTS_VOICE
    edge_tts_rate: str = DEFAULT_EDGE_TTS_RATE
    edge_tts_pitch: str = DEFAULT_EDGE_TTS_PITCH
    subtitle_font_name: str = DEFAULT_SUBTITLE_FONT_NAME
    subtitle_position: str = DEFAULT_SUBTITLE_POSITION
    subtitle_primary_color: str = DEFAULT_SUBTITLE_PRIMARY_COLOR
    subtitle_accent_color: str = DEFAULT_SUBTITLE_ACCENT_COLOR
    subtitle_outline_color: str = DEFAULT_SUBTITLE_OUTLINE_COLOR
    subtitle_show_top_banner: bool = DEFAULT_SUBTITLE_SHOW_TOP_BANNER
    cut_transition: str = DEFAULT_CUT_TRANSITION
    flow_base_url: str = DEFAULT_FLOW_BASE_URL
    flow_music_url: str = DEFAULT_FLOW_MUSIC_URL
    flow_batch_size: int = DEFAULT_FLOW_BATCH_SIZE
    flow_wait_seconds: int = DEFAULT_FLOW_WAIT_SECONDS
    gemini_analysis_model: str = DEFAULT_GEMINI_ANALYSIS_MODEL
    gemini_video_model: str = DEFAULT_GEMINI_VIDEO_MODEL
    gemini_image_model: str = DEFAULT_GEMINI_IMAGE_MODEL
    omni_video_resolution: str = DEFAULT_OMNI_VIDEO_RESOLUTION
    max_video_clips_per_run: int = DEFAULT_MAX_VIDEO_CLIPS_PER_RUN
    max_run_budget_usd: float = DEFAULT_MAX_RUN_BUDGET_USD
    monthly_soft_cap_usd: float = DEFAULT_MONTHLY_SOFT_CAP_USD
    obsidian_wiki_dir: Path | None = None

    @model_validator(mode="after")
    def validate_constraints(self) -> AppConfig:
        if not (SHORTS_MIN_DURATION_SEC <= self.shorts_min_duration_sec <= self.shorts_max_duration_sec <= SHORTS_MAX_DURATION_SEC):
            raise ValueError(
                f"쇼츠 길이 설정이 규격({SHORTS_MIN_DURATION_SEC}~{SHORTS_MAX_DURATION_SEC}초)을 벗어났습니다: "
                f"min={self.shorts_min_duration_sec}, max={self.shorts_max_duration_sec}"
            )
        if not (self.shorts_min_duration_sec <= self.default_target_duration_sec <= self.shorts_max_duration_sec):
            raise ValueError(
                f"기본 목표 길이({self.default_target_duration_sec}초)는 "
                f"{self.shorts_min_duration_sec}~{self.shorts_max_duration_sec}초 사이여야 합니다."
            )
        if not (FLOW_MIN_BATCH_SIZE <= self.flow_batch_size <= FLOW_MAX_BATCH_SIZE):
            raise ValueError(
                f"FLOW_BATCH_SIZE({self.flow_batch_size})는 {FLOW_MIN_BATCH_SIZE}~{FLOW_MAX_BATCH_SIZE} 범위여야 합니다."
            )
        if self.flow_wait_seconds < 1:
            raise ValueError(f"FLOW_WAIT_SECONDS({self.flow_wait_seconds})는 1초 이상이어야 합니다.")
        if self.omni_video_resolution not in OMNI_RESOLUTION_COSTS_USD:
            allowed = ", ".join(OMNI_RESOLUTION_COSTS_USD.keys())
            raise ValueError(
                f"지원하지 않는 OMNI_VIDEO_RESOLUTION입니다: {self.omni_video_resolution!r} (허용: {allowed})"
            )
        if self.max_video_clips_per_run < 1:
            raise ValueError("MAX_VIDEO_CLIPS_PER_RUN은 1 이상이어야 합니다.")
        if not (0.0 < self.max_run_budget_usd <= self.monthly_soft_cap_usd <= MONTHLY_HARD_CREDIT_USD):
            raise ValueError(
                f"예산 상한 설정이 잘못되었습니다: run={self.max_run_budget_usd}, "
                f"monthly_soft_cap={self.monthly_soft_cap_usd}, hard_limit={MONTHLY_HARD_CREDIT_USD}"
            )
        if not self.flow_base_url.startswith(("http://", "https://")):
            raise ValueError(f"유효한 FLOW_BASE_URL이 아닙니다: {self.flow_base_url!r}")
        if not self.flow_music_url.startswith(("http://", "https://")):
            raise ValueError(f"유효한 FLOW_MUSIC_URL이 아닙니다: {self.flow_music_url!r}")
        if self.default_audio_strategy not in {"local_tts", "native_clip_audio"}:
            raise ValueError(
                f"지원하지 않는 DEFAULT_AUDIO_STRATEGY입니다: {self.default_audio_strategy!r}"
            )
        if self.subtitle_position not in ALLOWED_SUBTITLE_POSITIONS:
            raise ValueError(
                f"지원하지 않는 SUBTITLE_POSITION입니다: {self.subtitle_position!r} (허용: {', '.join(ALLOWED_SUBTITLE_POSITIONS)})"
            )
        if self.cut_transition not in ALLOWED_CUT_TRANSITIONS:
            raise ValueError(
                f"지원하지 않는 CUT_TRANSITION입니다: {self.cut_transition!r} (허용: {', '.join(ALLOWED_CUT_TRANSITIONS)})"
            )
        for color_val in (
            self.subtitle_primary_color,
            self.subtitle_accent_color,
            self.subtitle_outline_color,
        ):
            hex_to_ass_color(color_val)
        return self

    @property
    def omni_cost_per_clip_usd(self) -> float:
        """현재 선택된 Omni 해상도의 단가(USD)를 반환한다."""
        return OMNI_RESOLUTION_COSTS_USD[self.omni_video_resolution]


def _parse_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"환경변수 {name}는 정수여야 합니다: {raw!r}") from exc


def _parse_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"환경변수 {name}는 숫자여야 합니다: {raw!r}") from exc


def _parse_production_mode(raw: str | None) -> ProductionMode:
    if raw is None or raw.strip() == "":
        return ProductionMode.google_flow
    cleaned = raw.strip()
    try:
        return ProductionMode(cleaned)
    except ValueError as exc:
        allowed = ", ".join(m.value for m in ProductionMode)
        raise ValueError(
            f"환경변수 VIDEO_PRODUCTION_MODE 값이 잘못되었습니다: {cleaned!r} (허용: {allowed})"
        ) from exc


def load_config(env_file: Path | None = None) -> AppConfig:
    """프로젝트 .env와 현재 환경변수를 읽어 검증된 AppConfig를 반환한다."""
    target_env = SECRETS_DIR / ".env" if env_file is None else env_file
    if target_env.exists():
        load_dotenv(dotenv_path=target_env, override=False)

    download_raw = os.getenv("CHROME_DOWNLOAD_DIR", DEFAULT_CHROME_DOWNLOAD_DIR).strip()
    wiki_raw = os.getenv("OBSIDIAN_WIKI_DIR", "").strip()
    return AppConfig(
        youtube_api_key=os.getenv("YOUTUBE_API_KEY", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        opendart_api_key=os.getenv("OPENDART_API_KEY", "").strip(),
        coupang_access_key=os.getenv("COUPANG_ACCESS_KEY", "").strip(),
        coupang_secret_key=os.getenv("COUPANG_SECRET_KEY", "").strip(),
        coupang_sub_id=os.getenv("COUPANG_SUB_ID", "").strip(),
        inpock_public_url=os.getenv("INPOCK_PUBLIC_URL", "").strip(),
        chrome_download_dir=Path(download_raw).expanduser(),
        video_production_mode=_parse_production_mode(os.getenv("VIDEO_PRODUCTION_MODE")),
        shorts_min_duration_sec=_parse_int("SHORTS_MIN_DURATION_SEC", SHORTS_MIN_DURATION_SEC),
        shorts_max_duration_sec=_parse_int("SHORTS_MAX_DURATION_SEC", SHORTS_MAX_DURATION_SEC),
        default_target_duration_sec=_parse_int(
            "DEFAULT_TARGET_DURATION_SEC", DEFAULT_TARGET_DURATION_SEC
        ),
        default_audio_strategy=os.getenv("DEFAULT_AUDIO_STRATEGY", DEFAULT_AUDIO_STRATEGY).strip(),
        edge_tts_voice=os.getenv("EDGE_TTS_VOICE", DEFAULT_EDGE_TTS_VOICE).strip(),
        edge_tts_rate=os.getenv("EDGE_TTS_RATE", DEFAULT_EDGE_TTS_RATE).strip(),
        edge_tts_pitch=os.getenv("EDGE_TTS_PITCH", DEFAULT_EDGE_TTS_PITCH).strip(),
        subtitle_font_name=os.getenv("SUBTITLE_FONT_NAME", DEFAULT_SUBTITLE_FONT_NAME).strip() or DEFAULT_SUBTITLE_FONT_NAME,
        subtitle_position=os.getenv("SUBTITLE_POSITION", DEFAULT_SUBTITLE_POSITION).strip().lower(),
        subtitle_primary_color=os.getenv("SUBTITLE_PRIMARY_COLOR", DEFAULT_SUBTITLE_PRIMARY_COLOR).strip(),
        subtitle_accent_color=os.getenv("SUBTITLE_ACCENT_COLOR", DEFAULT_SUBTITLE_ACCENT_COLOR).strip(),
        subtitle_outline_color=os.getenv("SUBTITLE_OUTLINE_COLOR", DEFAULT_SUBTITLE_OUTLINE_COLOR).strip(),
        subtitle_show_top_banner=os.getenv("SUBTITLE_SHOW_TOP_BANNER", "true").strip().lower() not in {"false", "0", "no", "off"},
        cut_transition=os.getenv("CUT_TRANSITION", DEFAULT_CUT_TRANSITION).strip().lower(),
        flow_base_url=os.getenv("FLOW_BASE_URL", DEFAULT_FLOW_BASE_URL).strip(),
        flow_music_url=os.getenv("FLOW_MUSIC_URL", DEFAULT_FLOW_MUSIC_URL).strip(),
        flow_batch_size=_parse_int("FLOW_BATCH_SIZE", DEFAULT_FLOW_BATCH_SIZE),
        flow_wait_seconds=_parse_int("FLOW_WAIT_SECONDS", DEFAULT_FLOW_WAIT_SECONDS),
        gemini_analysis_model=os.getenv(
            "GEMINI_ANALYSIS_MODEL", DEFAULT_GEMINI_ANALYSIS_MODEL
        ).strip(),
        gemini_video_model=os.getenv("GEMINI_VIDEO_MODEL", DEFAULT_GEMINI_VIDEO_MODEL).strip(),
        gemini_image_model=os.getenv("GEMINI_IMAGE_MODEL", DEFAULT_GEMINI_IMAGE_MODEL).strip(),
        omni_video_resolution=os.getenv(
            "OMNI_VIDEO_RESOLUTION", DEFAULT_OMNI_VIDEO_RESOLUTION
        ).strip(),
        max_video_clips_per_run=_parse_int(
            "MAX_VIDEO_CLIPS_PER_RUN", DEFAULT_MAX_VIDEO_CLIPS_PER_RUN
        ),
        max_run_budget_usd=_parse_float("MAX_RUN_BUDGET_USD", DEFAULT_MAX_RUN_BUDGET_USD),
        monthly_soft_cap_usd=_parse_float("MONTHLY_SOFT_CAP_USD", DEFAULT_MONTHLY_SOFT_CAP_USD),
        obsidian_wiki_dir=Path(wiki_raw).expanduser() if wiki_raw else None,
    )

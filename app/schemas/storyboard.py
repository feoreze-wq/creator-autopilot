"""Step 3 스토리보드(03_storyboard.json) 스키마."""

from __future__ import annotations

import re
from enum import Enum

from pydantic import BaseModel, Field, field_validator, model_validator

from scripts.config import (
    CUT_MAX_SCHEMA_SEC,
    CUT_MIN_SCHEMA_SEC,
    SHORTS_MAX_DURATION_SEC,
    SHORTS_MIN_DURATION_SEC,
    SUBTITLE_MAX_CHARS_PER_LINE,
    SUBTITLE_MAX_LINES,
    ContentStyle,
    ProductionMode,
)

CUT_ID_PATTERN = re.compile(r"^cut_\d{2,}$")


class AudioStrategy(str, Enum):
    """오디오 생성 전략."""

    local_tts = "local_tts"
    native_clip_audio = "native_clip_audio"


class Cut(BaseModel):
    """개별 쇼츠 컷 계약."""

    cut_id: str
    duration_sec: float = Field(..., ge=CUT_MIN_SCHEMA_SEC, le=CUT_MAX_SCHEMA_SEC)
    narration: str = Field(default="")
    subtitle_lines: list[str] = Field(default_factory=list, max_length=SUBTITLE_MAX_LINES)
    visual_prompt: str = Field(..., min_length=1)
    sfx_cue: str | None = None
    voice_name: str | None = None
    voice_rate: str | None = None
    voice_pitch: str | None = None
    voice_tone: str | None = None
    subtitle_color_hex: str | None = None
    context_badge: str | None = None
    anchor_ids: list[str] = Field(default_factory=list)
    mode_override: ProductionMode | None = None
    raw_source_path: str | None = None
    raw_trim_start_sec: float | None = Field(default=None, ge=0.0)
    new_scene: bool = False
    locked: bool = False

    @field_validator("cut_id")
    @classmethod
    def validate_cut_id(cls, value: str) -> str:
        if not CUT_ID_PATTERN.match(value):
            raise ValueError(f"cut_id 형식이 올바르지 않습니다(예: cut_01): {value!r}")
        return value

    @field_validator("subtitle_lines")
    @classmethod
    def validate_subtitle_lines(cls, lines: list[str]) -> list[str]:
        if len(lines) > SUBTITLE_MAX_LINES:
            raise ValueError(
                f"자막은 컷당 최대 {SUBTITLE_MAX_LINES}줄까지 허용됩니다 (현재 {len(lines)}줄)."
            )
        for line in lines:
            if len(line) > SUBTITLE_MAX_CHARS_PER_LINE:
                raise ValueError(
                    f"자막 한 줄은 최대 {SUBTITLE_MAX_CHARS_PER_LINE}자까지 허용됩니다: {line!r} ({len(line)}자)"
                )
        return lines

    @model_validator(mode="after")
    def validate_raw_clip_source(self) -> Cut:
        if self.mode_override == ProductionMode.raw_clip and not self.raw_source_path:
            raise ValueError(f"{self.cut_id}: raw_clip 모드는 raw_source_path가 필수입니다.")
        return self


class Storyboard(BaseModel):
    """전체 쇼츠 스토리보드 계약."""

    run_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    hook_text: str = Field(..., min_length=1)
    audio_strategy: AudioStrategy = AudioStrategy.local_tts
    content_style: ContentStyle | None = None
    bgm_track: str | None = None
    visual_style_bible: str = ""
    speech_tone: str | None = None
    subtitle_font: str | None = None
    subtitle_position: str | None = None
    subtitle_primary_color: str | None = None
    subtitle_accent_color: str | None = None
    subtitle_outline_color: str | None = None
    show_top_banner: bool | None = None
    cut_transition: str | None = None
    cuts: list[Cut] = Field(..., min_length=1)

    @property
    def total_duration_sec(self) -> float:
        return round(sum(cut.duration_sec for cut in self.cuts), 3)

    @model_validator(mode="after")
    def validate_storyboard(self) -> Storyboard:
        seen_ids: set[str] = set()
        for cut in self.cuts:
            if cut.cut_id in seen_ids:
                raise ValueError(f"중복된 cut_id가 있습니다: {cut.cut_id}")
            seen_ids.add(cut.cut_id)

        total = self.total_duration_sec
        if not (SHORTS_MIN_DURATION_SEC <= total <= SHORTS_MAX_DURATION_SEC):
            raise ValueError(
                f"총 영상 길이({total}초)는 {SHORTS_MIN_DURATION_SEC}~{SHORTS_MAX_DURATION_SEC}초 범위여야 합니다."
            )
        return self

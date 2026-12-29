"""Gate 0 확정용 RunConfig(00_run_config.json) 스키마."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, model_validator

from schemas.anchor import AssetType
from schemas.series import ContentPurpose
from schemas.storyboard import AudioStrategy
from scripts.config import (
    DEFAULT_TARGET_DURATION_SEC,
    SHORTS_MAX_DURATION_SEC,
    SHORTS_MIN_DURATION_SEC,
    ContentStyle,
    ProductionMode,
    VisualStyle,
    infer_content_style,
    resolve_visual_style_bible,
)


class TopicMode(str, Enum):
    """주제 선정 방식."""

    benchmark = "benchmark"
    direct = "direct"
    fact_data = "fact_data"


class EnginePreset(str, Enum):
    """Gate 0 영상 생성 방식 프리셋."""

    image_motion = "image_motion"
    google_flow = "google_flow"
    omni_api = "omni_api"
    hybrid_flow = "hybrid_flow"
    hybrid_omni = "hybrid_omni"


_PRESET_MODE_MAP: dict[EnginePreset, tuple[ProductionMode, ...]] = {
    EnginePreset.image_motion: (ProductionMode.image_motion,),
    EnginePreset.google_flow: (ProductionMode.google_flow,),
    EnginePreset.omni_api: (ProductionMode.omni_api,),
    EnginePreset.hybrid_flow: (ProductionMode.google_flow, ProductionMode.image_motion),
    EnginePreset.hybrid_omni: (ProductionMode.omni_api, ProductionMode.image_motion),
}


class RunConfig(BaseModel):
    """runs/{run_id}/00_run_config.json 계약."""

    run_id: str = Field(..., min_length=1)
    topic_mode: TopicMode
    topic_input: str = Field(..., min_length=1)
    engine_preset: EnginePreset
    target_duration_sec: int = Field(
        default=DEFAULT_TARGET_DURATION_SEC,
        ge=SHORTS_MIN_DURATION_SEC,
        le=SHORTS_MAX_DURATION_SEC,
    )
    audio_strategy: AudioStrategy | None = None
    content_style: ContentStyle | None = None
    visual_style: VisualStyle | None = None
    purpose: ContentPurpose | None = None
    series_id: str | None = None
    episode_no: int | None = None
    cta_target: str = ""
    benchmark_auto: bool = False
    require_gate1_review: bool = True
    raw_image_path: str | None = None
    raw_asset_type: AssetType | None = None
    locked_anchor_id: str | None = None

    @model_validator(mode="after")
    def validate_run_config(self) -> RunConfig:
        if self.raw_image_path and self.locked_anchor_id:
            raise ValueError(
                "raw_image_path와 locked_anchor_id는 동시에 지정할 수 없습니다(상호 배타)."
            )
        if self.benchmark_auto and not self.require_gate1_review:
            raise ValueError(
                "benchmark_auto 실행 시에는 Gate 1 확인(require_gate1_review=True)이 강제됩니다."
            )
        return self

    def resolve_modes(self) -> list[ProductionMode]:
        """프리셋에 해당하는 실제 ProductionMode 목록을 반환한다."""
        return list(_PRESET_MODE_MAP[self.engine_preset])

    def requires_flow(self) -> bool:
        """현재 프리셋이 Google Flow 로그인·브라우저 조작을 요구하는지 반환한다."""
        return ProductionMode.google_flow in _PRESET_MODE_MAP[self.engine_preset]

    def effective_content_style(self) -> ContentStyle:
        """명시된 스타일 또는 주제 키워드에서 동적으로 판별한 스타일을 반환한다."""
        if self.content_style is not None:
            return self.content_style
        return infer_content_style(self.topic_input, topic_mode=self.topic_mode.value)

    def effective_visual_style_bible(self) -> str:
        """선택된 화풍(visual_style)에 대응하는 공통 영문 화풍 바이블을 반환한다."""
        return resolve_visual_style_bible(self.visual_style)

    def effective_audio_strategy(self) -> AudioStrategy:
        """명시된 오디오 전략을 우선하며, 미지정 omni_api 모드는 네이티브 클립 오디오를 자동 적용한다."""
        if self.audio_strategy is not None:
            return self.audio_strategy
        if self.engine_preset == EnginePreset.omni_api:
            return AudioStrategy.native_clip_audio
        return AudioStrategy.local_tts

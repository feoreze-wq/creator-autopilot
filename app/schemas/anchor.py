"""Step A 앵커 팩(AnchorPack) 스키마."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, model_validator

ANCHOR_QA_MIN_SCORE: int = 85
MAX_ANCHOR_RETRIES: int = 2
DEFAULT_PRODUCT_FORBIDDEN_ANGLES: tuple[str, ...] = (
    "rear_view",
    "back_view",
    "bottom_view",
    "360_orbit",
)


class AssetType(str, Enum):
    """앵커 자산 유형."""

    character = "character"
    product = "product"


class AnchorPack(BaseModel):
    """원본 1순위 참조 규칙과 QA 잠금 상태를 보관하는 앵커 팩."""

    anchor_id: str = Field(..., min_length=1)
    asset_type: AssetType
    original_image_path: str = Field(..., min_length=1)
    generated_sheet_paths: list[str] = Field(default_factory=list)
    qa_score: int = Field(default=0, ge=0, le=100)
    retry_count: int = Field(default=0, ge=0, le=MAX_ANCHOR_RETRIES)
    locked: bool = False
    forbidden_angles: list[str] = Field(default_factory=list)
    notes: str = ""

    @model_validator(mode="after")
    def enforce_anchor_rules(self) -> AnchorPack:
        if self.asset_type == AssetType.product and not self.forbidden_angles:
            self.forbidden_angles = list(DEFAULT_PRODUCT_FORBIDDEN_ANGLES)
        if self.locked and self.qa_score < ANCHOR_QA_MIN_SCORE:
            raise ValueError(
                f"QA 점수({self.qa_score})가 최소 기준({ANCHOR_QA_MIN_SCORE}) 미만인 앵커는 잠글 수 없습니다."
            )
        return self

    def all_reference_paths(self) -> list[str]:
        """원본 이미지를 1순위로 두고 중복을 제거한 전체 참조 경로 목록을 반환한다."""
        ordered: list[str] = [self.original_image_path]
        seen: set[str] = {self.original_image_path}
        for path in self.generated_sheet_paths:
            if path not in seen:
                ordered.append(path)
                seen.add(path)
        return ordered


class CharacterCard(BaseModel):
    """채널 고정 메인 캐릭터(IP) 시트 + 말투·성격 카드."""

    anchor_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    role: str = ""
    appearance_prompt: str = Field(..., min_length=1)
    personality: str = ""
    speech_style: str = ""
    visual_style: str = "webtoon_2d"
    anchor_pack: AnchorPack

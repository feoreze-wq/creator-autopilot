"""SNS 인스타툰/캐러셀 만화(comic_storyboard.json) 스키마."""

from __future__ import annotations

import re
from enum import Enum

from pydantic import BaseModel, Field, field_validator, model_validator

from schemas.series import ContentPurpose
from scripts.config import VisualStyle, hex_to_ass_color

PANEL_ID_PATTERN = re.compile(r"^panel_\d{2,}$")


class ComicAspect(str, Enum):
    """SNS 만화 캔버스 비율."""

    portrait_4_5 = "4:5"
    square_1_1 = "1:1"

    @property
    def canvas_size(self) -> tuple[int, int]:
        return (1080, 1350) if self == ComicAspect.portrait_4_5 else (1080, 1080)

    @property
    def gemini_aspect_ratio(self) -> str:
        return "3:4" if self == ComicAspect.portrait_4_5 else "1:1"


class BubblePosition(str, Enum):
    """말풍선 및 효과음 배치 위치."""

    top_left = "top_left"
    top_right = "top_right"
    bottom_left = "bottom_left"
    bottom_right = "bottom_right"
    bottom_center = "bottom_center"


class BubbleStyle(str, Enum):
    """웹툰 감정별 말풍선 모양."""

    speech = "speech"
    shout = "shout"
    thought = "thought"


class ComicTrack(str, Enum):
    """콘텐츠 목적별 SNS 만화/카드뉴스 트랙."""

    hybrid = "hybrid"
    story_webtoon = "story_webtoon"
    info_cardnews = "info_cardnews"


class CardTheme(str, Enum):
    """트랙 B(실전 정보형 카드뉴스) 시각 테마."""

    dark_fintech = "dark_fintech"
    magazine_note = "magazine_note"
    chat_ui = "chat_ui"


class CardLayout(str, Enum):
    """트랙 B(실전 정보형 카드뉴스) 본문 레이아웃 변주."""

    checklist = "checklist"
    big_stat = "big_stat"
    compare = "compare"
    warning_ox = "warning_ox"
    receipt = "receipt"
    cheat_sheet = "cheat_sheet"


class SubPanel(BaseModel):
    """트랙 A(스토리 웹툰) 1페이지 내 분할 컷 계약."""

    sub_id: str = Field(..., min_length=1)
    visual_prompt: str = Field(..., min_length=1)
    speech_bubble: str = ""
    bubble_style: BubbleStyle = BubbleStyle.speech
    bubble_position: BubblePosition = BubblePosition.top_right
    sfx_text: str = ""
    sfx_position: BubblePosition = BubblePosition.top_left
    narration_box: str = ""
    cast_anchor_ids: list[str] = Field(default_factory=list)


class InfoRow(BaseModel):
    """트랙 B(실전 정보 카드뉴스) 비교표·체크리스트·대화형·영수증 행."""

    tag: str = ""
    speaker: str = ""
    title: str = Field(..., min_length=1)
    before_text: str = ""
    after_text: str = ""
    detail: str = ""
    highlight_hex: str | None = None

    @field_validator("highlight_hex")
    @classmethod
    def validate_highlight_hex(cls, value: str | None) -> str | None:
        if value is None:
            return None
        hex_to_ass_color(value)
        return value


class ComicPanel(BaseModel):
    """개별 인스타툰/웹툰 컷 계약."""

    panel_id: str
    is_cover: bool = False
    badge_text: str = ""
    headline_line1: str = ""
    headline_line2: str = ""
    hero_stat: str = ""
    caption_text: str = ""
    speech_bubble: str = ""
    bubble_style: BubbleStyle = BubbleStyle.speech
    bubble_position: BubblePosition = BubblePosition.top_right
    sfx_text: str = ""
    sfx_position: BubblePosition = BubblePosition.top_left
    next_hook: str = ""
    footer_note: str = ""
    panel_accent_hex: str | None = None
    scroll_gap_before_px: int = Field(default=60, ge=0, le=320)
    sub_panels: list[SubPanel] = Field(default_factory=list)
    info_rows: list[InfoRow] = Field(default_factory=list)
    card_layout: CardLayout = CardLayout.checklist
    big_stat_value: str = ""
    big_stat_label: str = ""
    show_visual_banner: bool = False
    visual_prompt: str = ""
    cast_anchor_ids: list[str] = Field(default_factory=list)
    locked: bool = False

    @field_validator("panel_id")
    @classmethod
    def validate_panel_id(cls, value: str) -> str:
        if not PANEL_ID_PATTERN.match(value):
            raise ValueError(f"panel_id 형식이 올바르지 않습니다(예: panel_01): {value!r}")
        return value

    @field_validator("panel_accent_hex")
    @classmethod
    def validate_panel_accent_hex(cls, value: str | None) -> str | None:
        if value is None:
            return None
        hex_to_ass_color(value)
        return value


class ComicStoryboard(BaseModel):
    """전체 SNS 만화 캐러셀 스토리보드 계약."""

    run_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    aspect: ComicAspect = ComicAspect.portrait_4_5
    track: ComicTrack = ComicTrack.hybrid
    card_theme: CardTheme = CardTheme.dark_fintech
    purpose: ContentPurpose | None = None
    series_id: str | None = None
    episode_no: int | None = None
    locked_anchor_id: str | None = None
    locked_anchor_ids: list[str] = Field(default_factory=list)
    cta_target: str = ""
    visual_style: VisualStyle = VisualStyle.webtoon_2d
    accent_color_hex: str = "#FFE64C"
    visual_style_bible: str = ""
    panels: list[ComicPanel] = Field(..., min_length=2, max_length=10)

    @field_validator("accent_color_hex")
    @classmethod
    def validate_accent_hex(cls, value: str) -> str:
        hex_to_ass_color(value)
        return value

    @model_validator(mode="after")
    def validate_unique_panels(self) -> ComicStoryboard:
        seen: set[str] = set()
        for panel in self.panels:
            if panel.panel_id in seen:
                raise ValueError(f"중복된 panel_id가 있습니다: {panel.panel_id}")
            seen.add(panel.panel_id)
        return self

    def effective_anchor_ids(self, cut_cast_ids: list[str] | None = None) -> list[str]:
        """컷 전용 cast_anchor_ids가 있으면 우선 사용하고, 없으면 스토리보드 기본 앵커 목록을 반환한다."""
        raw = cut_cast_ids if cut_cast_ids else [
            *([self.locked_anchor_id] if self.locked_anchor_id else []),
            *self.locked_anchor_ids,
        ]
        ordered: list[str] = []
        seen: set[str] = set()
        for aid in raw:
            cleaned = (aid or "").strip()
            if cleaned and cleaned not in seen:
                ordered.append(cleaned)
                seen.add(cleaned)
        return ordered

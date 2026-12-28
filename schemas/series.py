"""콘텐츠 목적·포맷·시리즈(연재 기억)·성과 피드백 스키마."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from scripts.config import VisualStyle


class ContentPurpose(str, Enum):
    """콘텐츠 제작 목적."""

    video = "video"
    story = "story"
    info = "info"
    marketing = "marketing"


class ContentFormat(str, Enum):
    """콘텐츠 출력 포맷."""

    shorts = "shorts"
    story_webtoon = "story_webtoon"
    info_cardnews = "info_cardnews"
    webnovel = "webnovel"
    osmu_twin = "osmu_twin"


class EpisodeMetrics(BaseModel):
    """에피소드 성과 피드백(선택 입력)."""

    views: int | None = None
    likes: int | None = None
    saves: int | None = None
    shares: int | None = None
    winner_note: str = ""


class EpisodeRecord(BaseModel):
    """시리즈 회차별 이력 기록."""

    ep_no: int = Field(..., ge=1)
    run_id: str = Field(..., min_length=1)
    format: ContentFormat
    topic: str = Field(..., min_length=1)
    summary: str = ""
    cliffhanger_hook: str = ""
    covered_facts: list[str] = Field(default_factory=list)
    created_at: str = ""
    metrics: EpisodeMetrics = Field(default_factory=EpisodeMetrics)


class SeriesPlan(BaseModel):
    """data/series/{series_id}.json — 쇼츠·웹툰·카드뉴스 공용 시리즈 허브."""

    series_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    purpose: ContentPurpose
    default_format: ContentFormat
    visual_style: VisualStyle = VisualStyle.webtoon_2d
    anchor_ids: list[str] = Field(default_factory=list)
    product_anchor_id: str | None = None
    cta_target: str = ""
    world_bible: str = ""
    story_tone: str = ""
    protagonist_mode: str = "fixed"
    open_foreshadowings: list[str] = Field(default_factory=list)
    character_states: dict[str, str] = Field(default_factory=dict)
    episodes: list[EpisodeRecord] = Field(default_factory=list)

    def next_episode_no(self) -> int:
        if not self.episodes:
            return 1
        return max(ep.ep_no for ep in self.episodes) + 1

    def to_prompt_context(self) -> str:
        """다음 화 기획 시 중복 방지 및 떡밥 연결을 위한 요약 컨텍스트를 반환한다."""
        lines = [
            f"시리즈: {self.title} ({self.series_id})",
            f"목적: {self.purpose.value} / 기본 포맷: {self.default_format.value} / 화풍: {self.visual_style.value}",
            f"다음 회차: Ep.{self.next_episode_no()}",
        ]
        if self.anchor_ids:
            lines.append(f"고정 캐릭터 앵커: {', '.join(self.anchor_ids)}")
        if self.product_anchor_id:
            lines.append(f"연결 제품 앵커: {self.product_anchor_id}")
        if self.cta_target:
            lines.append(f"마케팅 CTA 대상: {self.cta_target}")
        if self.world_bible:
            lines.append(f"세계관/말투: {self.world_bible}")
        if self.story_tone:
            lines.append(f"장르/톤: {self.story_tone}")
        if self.protagonist_mode != "fixed":
            lines.append(f"주인공 운영 방식: {self.protagonist_mode}")
        if self.character_states:
            state_txt = ", ".join(f"{name}: {state}" for name, state in self.character_states.items())
            lines.append(f"인물 상태: {state_txt}")
        if self.open_foreshadowings:
            lines.append(f"미회수 떡밥: {' / '.join(self.open_foreshadowings)}")

        if self.episodes:
            recent = self.episodes[-5:]
            lines.append("이전 회차 요약:")
            for ep in recent:
                metric_str = ""
                if ep.metrics.winner_note:
                    metric_str = f" [성과 메모: {ep.metrics.winner_note}]"
                elif ep.metrics.saves is not None or ep.metrics.views is not None:
                    metric_str = f" [조회 {ep.metrics.views or 0} / 저장 {ep.metrics.saves or 0}]"
                lines.append(f"  - Ep.{ep.ep_no} ({ep.format.value}): {ep.topic} — {ep.summary}{metric_str}")
            last_ep = self.episodes[-1]
            if last_ep.cliffhanger_hook:
                lines.append(f"직전 화 떡밥(이어받기 필수): {last_ep.cliffhanger_hook}")
            covered = sorted({f for ep in self.episodes for f in ep.covered_facts if f.strip()})
            if covered:
                lines.append(f"이미 다룬 팩트(중복 주의): {', '.join(covered)}")
        return "\n".join(lines)

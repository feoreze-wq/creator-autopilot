"""정밀 팩트 수집 결과(01_collect/fact_pack.json) 스키마."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class FactSource(str, Enum):
    """정밀 데이터 수집 출처."""

    opendart = "opendart"
    policy_news = "policy_news"


class FactItem(BaseModel):
    """단일 공시/재무/정책 팩트 항목."""

    source: FactSource
    title: str = Field(..., min_length=1)
    published_date: str = ""
    summary: str = ""
    source_url: str = ""
    metrics: dict[str, str] = Field(default_factory=dict)


class FactPack(BaseModel):
    """runs/{run_id}/01_collect/fact_pack.json 계약."""

    run_id: str = Field(..., min_length=1)
    query: str = Field(..., min_length=1)
    collected_at: str = Field(..., min_length=1)
    items: list[FactItem] = Field(default_factory=list)

    def to_prompt_context(self) -> str:
        """스토리보드·이미지·영상 프롬프트에 주입할 환각 방지용 팩트 요약 텍스트를 반환한다."""
        if not self.items:
            return f"[fact_pack] query={self.query} (수집된 항목 없음)"

        lines = [f"[fact_pack] query={self.query} (총 {len(self.items)}건, 수집시각={self.collected_at})"]
        for idx, item in enumerate(self.items, start=1):
            lines.append(
                f"{idx}. [{item.source.value}] ({item.published_date or '날짜미상'}) {item.title}"
            )
            if item.summary:
                lines.append(f"   요약: {item.summary}")
            if item.metrics:
                metrics_str = ", ".join(f"{k}={v}" for k, v in item.metrics.items())
                lines.append(f"   수치: {metrics_str}")
            if item.source_url:
                lines.append(f"   출처: {item.source_url}")
        return "\n".join(lines)

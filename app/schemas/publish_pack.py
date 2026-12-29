"""SNS·블로그 자동 배포 연동용 표준 publish_pack.json 스키마."""

from __future__ import annotations

from enum import Enum
from pathlib import Path

from pydantic import BaseModel, Field

from schemas.series import ContentPurpose


class PublishChannel(str, Enum):
    """배포 대상 채널."""

    youtube_shorts = "youtube_shorts"
    instagram = "instagram"
    threads = "threads"
    blog = "blog"
    inpock = "inpock"


class ChannelPost(BaseModel):
    """채널별 게시 페이로드."""

    channel: PublishChannel
    title: str = Field(..., min_length=1)
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)
    pinned_comment: str = ""
    cta_url: str = ""
    media_paths: list[str] = Field(default_factory=list)


class PublishPack(BaseModel):
    """run 산출물(06_publish/publish_pack.json + blog_post.md) 표준 계약."""

    run_id: str = Field(..., min_length=1)
    series_id: str | None = None
    episode_no: int | None = None
    purpose: ContentPurpose = ContentPurpose.info
    posts: list[ChannelPost] = Field(default_factory=list)
    blog_markdown: str = ""


def save_publish_pack(run_dir: Path, pack: PublishPack) -> tuple[Path, Path]:
    """run_dir/06_publish/에 publish_pack.json과 blog_post.md를 atomic하게 저장한다."""
    pub_dir = run_dir / "06_publish"
    pub_dir.mkdir(parents=True, exist_ok=True)
    json_path = pub_dir / "publish_pack.json"
    md_path = pub_dir / "blog_post.md"

    tmp_json = json_path.with_suffix(".json.tmp")
    tmp_json.write_text(pack.model_dump_json(indent=2) + "\n", encoding="utf-8")
    tmp_json.replace(json_path)

    tmp_md = md_path.with_suffix(".md.tmp")
    tmp_md.write_text(pack.blog_markdown, encoding="utf-8")
    tmp_md.replace(md_path)
    return (json_path, md_path)

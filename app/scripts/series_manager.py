"""시리즈(연재 기억) JSON 관리자 및 CLI (data/series/{series_id}.json)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from schemas.series import (
    ContentFormat,
    ContentPurpose,
    EpisodeMetrics,
    EpisodeRecord,
    SeriesPlan,
)
from scripts.config import SERIES_DIR, VisualStyle, build_run_id, ensure_within_workspace


class SeriesError(RuntimeError):
    """시리즈 파일 로드/저장/검증 실패."""


def _resolve_series_path(series_id: str, series_dir: Path | None = None) -> Path:
    if not series_id or "/" in series_id or "\\" in series_id or ".." in series_id or series_id in {".", ".."}:
        raise ValueError(f"유효하지 않은 series_id 입니다: {series_id!r}")
    base = SERIES_DIR if series_dir is None else series_dir
    path = (base / f"{series_id}.json").resolve()
    if series_dir is None:
        return ensure_within_workspace(path)
    if not path.is_relative_to(base.resolve()):
        raise ValueError(f"series_id 경로가 허용 범위를 벗어났습니다: {path}")
    return path


def save_series(plan: SeriesPlan, *, series_dir: Path | None = None) -> Path:
    """SeriesPlan을 atomic하게 저장한다."""
    path = _resolve_series_path(plan.series_id, series_dir=series_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(plan.model_dump_json(indent=2) + "\n", encoding="utf-8")
    tmp_path.replace(path)
    return path


def load_series(series_id: str, *, series_dir: Path | None = None) -> SeriesPlan:
    path = _resolve_series_path(series_id, series_dir=series_dir)
    if not path.is_file():
        raise SeriesError(f"시리즈 파일을 찾을 수 없습니다: {path}")
    return SeriesPlan.model_validate(json.loads(path.read_text(encoding="utf-8")))


def list_series(*, series_dir: Path | None = None) -> list[SeriesPlan]:
    base = SERIES_DIR if series_dir is None else series_dir
    if not base.is_dir():
        return []
    plans: list[SeriesPlan] = []
    for p in sorted(base.glob("*.json")):
        plans.append(SeriesPlan.model_validate(json.loads(p.read_text(encoding="utf-8"))))
    return plans


def create_series(
    series_id: str,
    *,
    title: str,
    purpose: ContentPurpose,
    default_format: ContentFormat,
    visual_style: VisualStyle = VisualStyle.webtoon_2d,
    anchor_ids: list[str] | None = None,
    product_anchor_id: str | None = None,
    cta_target: str = "",
    world_bible: str = "",
    story_tone: str = "",
    protagonist_mode: str = "fixed",
    series_dir: Path | None = None,
) -> SeriesPlan:
    path = _resolve_series_path(series_id, series_dir=series_dir)
    if path.is_file():
        raise SeriesError(f"이미 존재하는 series_id 입니다: {series_id}")
    plan = SeriesPlan(
        series_id=series_id,
        title=title,
        purpose=purpose,
        default_format=default_format,
        visual_style=visual_style,
        anchor_ids=list(anchor_ids or []),
        product_anchor_id=product_anchor_id,
        cta_target=cta_target,
        world_bible=world_bible,
        story_tone=story_tone,
        protagonist_mode=protagonist_mode,
    )
    save_series(plan, series_dir=series_dir)
    return plan


def append_episode(
    series_id: str,
    *,
    run_id: str,
    fmt: ContentFormat,
    topic: str,
    summary: str,
    cliffhanger_hook: str = "",
    covered_facts: list[str] | None = None,
    series_dir: Path | None = None,
) -> EpisodeRecord:
    plan = load_series(series_id, series_dir=series_dir)
    record = EpisodeRecord(
        ep_no=plan.next_episode_no(),
        run_id=run_id,
        format=fmt,
        topic=topic,
        summary=summary,
        cliffhanger_hook=cliffhanger_hook,
        covered_facts=list(covered_facts or []),
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    plan.episodes.append(record)
    save_series(plan, series_dir=series_dir)
    return record


def next_episode_run_id(
    series_id: str,
    slug: str,
    *,
    sub_track: str | None = None,
    series_dir: Path | None = None,
) -> str:
    """시리즈의 다음 회차 표준 run_id(series/{series_id}/epNN_{slug}[/{sub_track}])를 반환한다."""
    plan = load_series(series_id, series_dir=series_dir)
    return build_run_id(slug, series_id=plan.series_id, episode_no=plan.next_episode_no(), sub_track=sub_track)


def record_episode_metrics(
    series_id: str,
    ep_no: int,
    *,
    views: int | None = None,
    likes: int | None = None,
    saves: int | None = None,
    shares: int | None = None,
    winner_note: str = "",
    series_dir: Path | None = None,
) -> EpisodeRecord:
    plan = load_series(series_id, series_dir=series_dir)
    target = next((ep for ep in plan.episodes if ep.ep_no == ep_no), None)
    if target is None:
        raise SeriesError(f"{series_id}에 Ep.{ep_no}가 없습니다.")
    target.metrics = EpisodeMetrics(
        views=target.metrics.views if views is None else views,
        likes=target.metrics.likes if likes is None else likes,
        saves=target.metrics.saves if saves is None else saves,
        shares=target.metrics.shares if shares is None else shares,
        winner_note=winner_note or target.metrics.winner_note,
    )
    save_series(plan, series_dir=series_dir)
    return target


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="시리즈(연재 기억) 관리자")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="전체 시리즈 목록 출력")

    p_ctx = sub.add_parser("context", help="다음 화 기획용 시리즈 컨텍스트 출력")
    p_ctx.add_argument("--series-id", required=True)

    p_next = sub.add_parser("next-run-id", help="다음 화 표준 run_id 경로 출력")
    p_next.add_argument("--series-id", required=True)
    p_next.add_argument("--slug", required=True)
    p_next.add_argument("--sub-track", default=None)

    p_create = sub.add_parser("create", help="새 시리즈 생성")
    p_create.add_argument("--series-id", required=True)
    p_create.add_argument("--title", required=True)
    p_create.add_argument("--purpose", choices=[p.value for p in ContentPurpose], required=True)
    p_create.add_argument("--format", choices=[f.value for f in ContentFormat], required=True)
    p_create.add_argument("--visual-style", choices=[v.value for v in VisualStyle], default=VisualStyle.webtoon_2d.value)
    p_create.add_argument("--anchors", help="쉼표 구분 anchor_id")
    p_create.add_argument("--cta-target", default="")
    p_create.add_argument("--world-bible", default="")
    p_create.add_argument("--story-tone", default="")
    p_create.add_argument("--protagonist-mode", choices=["fixed", "rotating"], default="fixed")

    p_ep = sub.add_parser("add-episode", help="완료된 에피소드 이력 추가")
    p_ep.add_argument("--series-id", required=True)
    p_ep.add_argument("--run-id", required=True)
    p_ep.add_argument("--format", choices=[f.value for f in ContentFormat], required=True)
    p_ep.add_argument("--topic", required=True)
    p_ep.add_argument("--summary", required=True)
    p_ep.add_argument("--cliffhanger", default="")
    p_ep.add_argument("--facts", help="쉼표 구분 이미 다룬 팩트 키워드")

    p_met = sub.add_parser("record-metrics", help="에피소드 성과 피드백 기록")
    p_met.add_argument("--series-id", required=True)
    p_met.add_argument("--ep-no", type=int, required=True)
    p_met.add_argument("--views", type=int)
    p_met.add_argument("--likes", type=int)
    p_met.add_argument("--saves", type=int)
    p_met.add_argument("--shares", type=int)
    p_met.add_argument("--note", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.cmd == "list":
            plans = list_series()
            if not plans:
                print("[INFO] 등록된 시리즈가 없습니다.")
                return 0
            for p in plans:
                print(f"- {p.series_id}: {p.title} ({p.purpose.value}/{p.default_format.value}, {len(p.episodes)}화 완료)")
            return 0
        if args.cmd == "context":
            plan = load_series(args.series_id)
            print(plan.to_prompt_context())
            print(f"- 다음 회차 권장 경로: runs/series/{plan.series_id}/ep{plan.next_episode_no():02d}_<slug>/")
            return 0
        if args.cmd == "next-run-id":
            print(next_episode_run_id(args.series_id, args.slug, sub_track=args.sub_track))
            return 0
        if args.cmd == "create":
            anchors = [a.strip() for a in args.anchors.split(",") if a.strip()] if args.anchors else []
            plan = create_series(
                args.series_id,
                title=args.title,
                purpose=ContentPurpose(args.purpose),
                default_format=ContentFormat(args.format),
                visual_style=VisualStyle(args.visual_style),
                anchor_ids=anchors,
                cta_target=args.cta_target,
                world_bible=args.world_bible,
                story_tone=args.story_tone,
                protagonist_mode=args.protagonist_mode,
            )
            print(f"[OK] 시리즈 생성 완료: {plan.series_id} ({plan.title})")
            return 0
        if args.cmd == "add-episode":
            facts = [f.strip() for f in args.facts.split(",") if f.strip()] if args.facts else []
            ep = append_episode(
                args.series_id,
                run_id=args.run_id,
                fmt=ContentFormat(args.format),
                topic=args.topic,
                summary=args.summary,
                cliffhanger_hook=args.cliffhanger,
                covered_facts=facts,
            )
            print(f"[OK] 에피소드 추가 완료: {args.series_id} Ep.{ep.ep_no}")
            return 0
        if args.cmd == "record-metrics":
            ep = record_episode_metrics(
                args.series_id,
                args.ep_no,
                views=args.views,
                likes=args.likes,
                saves=args.saves,
                shares=args.shares,
                winner_note=args.note,
            )
            print(f"[OK] 성과 기록 완료: {args.series_id} Ep.{ep.ep_no}")
            return 0
        return 1
    except (SeriesError, ValueError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

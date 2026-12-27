"""Step 2: Gemini 벤치마크/정밀 팩트 분석 및 synthesis.json 생성기."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from google import genai
from google.genai.errors import APIError

from schemas.fact_pack import FactPack
from schemas.run_config import RunConfig
from schemas.run_state import load_run_state, save_run_state
from scripts.config import get_run_dir, infer_content_style, load_config
from scripts.hook_miner import (
    HOOK_LIBRARY_PATH,
    format_hooks_for_prompt,
    get_top_hooks,
    merge_and_save_hooks,
    mine_hooks_from_videos,
)
from scripts.step1_collect import CollectError, collect_youtube_videos

VIDEOS_REL_PATH: Path = Path("01_collect") / "videos.json"
FACT_PACK_REL_PATH: Path = Path("01_collect") / "fact_pack.json"
RUN_CONFIG_REL_PATH: Path = Path("00_run_config.json")
SYNTHESIS_REL_PATH: Path = Path("02_analyze") / "synthesis.json"
CODE_FENCE_PATTERN = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)


class AnalyzeError(RuntimeError):
    """Step 2 Gemini 분석 실패."""


def build_analysis_prompt(
    *,
    videos: list[dict[str, Any]] | None,
    fact_pack: FactPack | None,
    direct_topic: str | None,
    include_top_url: bool = False,
    hook_references: list[dict[str, Any]] | None = None,
) -> str:
    """수집 결과·정밀 팩트·직접 주제를 결합해 구조화된 JSON 분석 프롬프트를 생성한다."""
    sections: list[str] = [
        "당신은 30~60초(9:16) YouTube Shorts 기획 분석가입니다.",
        "아래 자료를 분석해 반드시 JSON 객체 하나만 반환하세요.",
        '필수 키: "hook_patterns"(list[str]), "pacing_notes"(str), "visual_style"(str), "key_facts"(list[str]), "recommended_angle"(str)',
        "규칙: 근거 없는 수치를 임의로 지어내지 말고, 정밀 팩트가 있으면 수치·날짜·출처를 원문 그대로 유지하세요.",
    ]

    if direct_topic:
        sections.append(f"\n[주제]\n{direct_topic}")

    if fact_pack is not None:
        sections.append(f"\n[정밀 팩트]\n{fact_pack.to_prompt_context()}")

    if hook_references:
        hook_text = format_hooks_for_prompt(hook_references)
        if hook_text:
            sections.append(f"\n{hook_text}")

    if videos:
        top_lines = ["\n[벤치마크 쇼츠 데이터]"]
        for idx, vid in enumerate(videos[:5], start=1):
            top_lines.append(
                f"{idx}. 제목: {vid.get('title', '')} | 조회수: {vid.get('view_count', 0)} | 길이: {vid.get('duration_sec', 0)}초"
            )
            if include_top_url and idx == 1 and vid.get("url"):
                top_lines.append(f"   분석 대상 URL (초반 5초 훅·전개 중점 분석): {vid['url']}")
            if vid.get("transcript"):
                top_lines.append(f"   자막: {str(vid['transcript'])[:600]}")
        sections.append("\n".join(top_lines))

    return "\n".join(sections)


def _parse_json_response(raw_text: str) -> dict[str, Any]:
    cleaned = CODE_FENCE_PATTERN.sub("", raw_text).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    return {
        "hook_patterns": [],
        "pacing_notes": "",
        "visual_style": "",
        "key_facts": [],
        "recommended_angle": "",
        "raw_analysis": raw_text.strip(),
    }


def _load_optional_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _clean_topic_for_search(raw_topic: str) -> str:
    cleaned = (raw_topic or "").strip()
    for prefix in ("policy:", "opendart:", "keyword:"):
        if cleaned.lower().startswith(prefix):
            return cleaned[len(prefix) :].strip()
    return cleaned


def _build_local_fallback_synthesis(
    *,
    hook_refs: list[dict[str, Any]],
    fact_pack: FactPack | None,
    topic: str | None,
) -> dict[str, Any]:
    hook_patterns = [
        f"[{', '.join(h.get('hook_patterns') or ['general'])}] {h.get('title', '')}"
        for h in hook_refs[:3]
    ]
    key_facts = [
        f"{item.title} ({item.published_date})" if item.published_date else item.title
        for item in (fact_pack.items[:5] if fact_pack else [])
    ]
    return {
        "hook_patterns": hook_patterns,
        "pacing_notes": "초반 1.5~2초 훅 배치, 중반(7~10초) 마이크로 훅, 마지막 컷 루프 엔딩",
        "visual_style": "vertical 9:16, high-contrast clean editorial style, zero text",
        "key_facts": key_facts,
        "recommended_angle": f"{topic or '핵심 주제'} — 검증된 인기 쇼츠 훅과 정밀 팩트 결합",
    }


def analyze_run(
    run_id: str,
    *,
    api_key: str | None = None,
    model_name: str | None = None,
    direct_topic: str | None = None,
    runs_dir: Path | None = None,
    client: Any | None = None,
    auto_mine_hooks: bool = True,
    youtube_api_key: str | None = None,
    library_path: Path = HOOK_LIBRARY_PATH,
    youtube_service: Any | None = None,
) -> dict[str, Any]:
    """수집 자료·실시간 인기 쇼츠 훅·정밀 팩트를 통합 분석하고 synthesis.json에 저장한다."""
    cfg = load_config()
    resolved_key = (cfg.gemini_api_key if api_key is None else api_key).strip()
    resolved_yt_key = (cfg.youtube_api_key if youtube_api_key is None else youtube_api_key).strip()
    resolved_model = (cfg.gemini_analysis_model if model_name is None else model_name).strip()
    if client is None and not resolved_key:
        raise AnalyzeError("GEMINI_API_KEY가 비어 있습니다.")

    run_dir = get_run_dir(run_id, runs_dir=runs_dir)
    videos_data = _load_optional_json(run_dir / VIDEOS_REL_PATH)
    fact_data = _load_optional_json(run_dir / FACT_PACK_REL_PATH)
    run_cfg_data = _load_optional_json(run_dir / RUN_CONFIG_REL_PATH)

    videos = (videos_data or {}).get("videos") if videos_data else None
    fact_pack = FactPack.model_validate(fact_data) if fact_data else None
    run_cfg = RunConfig.model_validate(run_cfg_data) if run_cfg_data else None
    topic = direct_topic or (run_cfg.topic_input if run_cfg else None)
    style = run_cfg.effective_content_style() if run_cfg else infer_content_style(topic or "")

    hook_mine_warning: str | None = None
    clean_topic = _clean_topic_for_search(topic or "")
    if auto_mine_hooks and clean_topic and (youtube_service is not None or resolved_yt_key):
        try:
            collected = collect_youtube_videos(
                resolved_yt_key,
                f"keyword:{clean_topic}",
                max_results=5,
                include_transcript=True,
                service=youtube_service,
            )
            mined = mine_hooks_from_videos(collected.get("videos") or [], category=style.value)
            if mined:
                merge_and_save_hooks(mined, library_path=library_path)
        except (CollectError, ValueError, OSError) as exc:
            hook_mine_warning = f"{type(exc).__name__}: {exc}"

    hook_refs = get_top_hooks(category=style.value, limit=5, library_path=library_path)
    if not hook_refs:
        hook_refs = get_top_hooks(limit=5, library_path=library_path)

    if not videos and fact_pack is None and not topic:
        raise AnalyzeError("분석할 입력(videos.json, fact_pack.json, 직접 주제)이 하나도 없습니다.")

    genai_client = client if client is not None else genai.Client(api_key=resolved_key)
    has_url = bool(videos and videos[0].get("url"))
    fallback_used = False
    fallback_reason: str | None = None
    parsed: dict[str, Any]

    try:
        if has_url:
            prompt = build_analysis_prompt(
                videos=videos,
                fact_pack=fact_pack,
                direct_topic=topic,
                include_top_url=True,
                hook_references=hook_refs,
            )
            try:
                response = genai_client.models.generate_content(model=resolved_model, contents=prompt)
            except (APIError, RuntimeError, OSError) as exc:
                fallback_used = True
                fallback_reason = f"{type(exc).__name__}: {exc}"
                fallback_prompt = build_analysis_prompt(
                    videos=videos,
                    fact_pack=fact_pack,
                    direct_topic=topic,
                    include_top_url=False,
                    hook_references=hook_refs,
                )
                response = genai_client.models.generate_content(model=resolved_model, contents=fallback_prompt)
        else:
            prompt = build_analysis_prompt(
                videos=videos,
                fact_pack=fact_pack,
                direct_topic=topic,
                include_top_url=False,
                hook_references=hook_refs,
            )
            response = genai_client.models.generate_content(model=resolved_model, contents=prompt)

        raw_text = str(getattr(response, "text", "") or "")
        parsed = _parse_json_response(raw_text)
    except (APIError, RuntimeError, OSError) as exc:
        fallback_used = True
        fallback_reason = f"{type(exc).__name__}: {exc}"
        parsed = _build_local_fallback_synthesis(
            hook_refs=hook_refs,
            fact_pack=fact_pack,
            topic=clean_topic or topic,
        )

    synthesis = {
        "run_id": run_id,
        "content_style": style.value,
        "model": resolved_model,
        "analyzed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
        "hook_mine_warning": hook_mine_warning,
        "reference_hooks": hook_refs,
        **parsed,
    }

    out_path = run_dir / SYNTHESIS_REL_PATH
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(synthesis, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp_path.replace(out_path)

    state = load_run_state(run_id, runs_dir=runs_dir)
    save_run_state(state.model_copy(update={"current_step": "step2_analyze"}), runs_dir=runs_dir)
    return synthesis


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Step 2 Gemini 벤치마크/팩트 분석기")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--topic", help="직접 주제(선택)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        result = analyze_run(args.run_id, direct_topic=args.topic)
        print(
            f"[OK] Step 2 분석 완료 (model={result['model']}, fallback_used={result['fallback_used']}): "
            f"{get_run_dir(args.run_id) / SYNTHESIS_REL_PATH}"
        )
        return 0
    except (AnalyzeError, ValueError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

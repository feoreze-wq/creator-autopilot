"""Step 4 Audio-First TTS 생성 및 ASS 한글 자막 타임라인 빌더."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import edge_tts

from schemas.run_config import RunConfig
from schemas.storyboard import AudioStrategy, Storyboard
from scripts.config import (
    DEFAULT_CUT_TRANSITION,
    DEFAULT_SUBTITLE_FONT_NAME,
    DEFAULT_SUBTITLE_FONTSIZE,
    DEFAULT_SUBTITLE_OUTLINE_COLOR,
    DEFAULT_SUBTITLE_POSITION,
    DEFAULT_SUBTITLE_PRIMARY_COLOR,
    NATIVE_MIN_TRIMMED_CUT_SEC,
    NATIVE_SPEECH_TAIL_SEC,
    SAFE_ZONE_BOTTOM_PX,
    SAFE_ZONE_RIGHT_PX,
    SAFE_ZONE_TOP_BANNER_PX,
    SHORTS_HEIGHT,
    SHORTS_WIDTH,
    ContentStyle,
    get_run_dir,
    hex_to_ass_color,
    load_config,
    resolve_genre_profile,
    resolve_style_visuals,
    resolve_tts_prosody,
)

HIGHLIGHT_COLOR_ASS: str = "&H004CE6FF&"
WHITE_COLOR_ASS: str = "&H00FFFFFF&"
HIGHLIGHT_PATTERN = re.compile(r"(‘[^’]+’|'[^']+'|\d+(?:[.,]\d+)?(?:조|억|만|천|원|년|월|일|세|가지|위|개|%|배))")
POP_IN_TAG: str = r"{\fscx92\fscy92\t(0,110,\fscx100\fscy100)}"
BANNER_POP_IN_TAG: str = r"{\fscx88\fscy88\t(0,180,\fscx100\fscy100)}"

AUDIO_REL_DIR: Path = Path("04_assets") / "audio"
SUBTITLE_REL_PATH: Path = Path("04_assets") / "subtitles.ass"
TIMELINE_FILENAME: str = "timeline.json"
NARRATION_FULL_FILENAME: str = "narration_full.wav"
CUT_TAIL_PADDING_SEC: float = 0.15


def compute_native_trimmed_duration(
    raw_sec: float,
    speech_end_sec: float | None,
    *,
    tail_sec: float = NATIVE_SPEECH_TAIL_SEC,
    min_sec: float = NATIVE_MIN_TRIMMED_CUT_SEC,
) -> tuple[float, bool]:
    """네이티브 발화 종료 시점 기준으로 꼬리 여백(+tail_sec)만 남긴 트림 길이와 말 끊김 위험 여부를 반환한다."""
    if speech_end_sec is None or speech_end_sec <= 0.0:
        return (round(raw_sec, 3), False)
    cutoff_risk = speech_end_sec >= raw_sec - 0.15
    if cutoff_risk:
        return (round(raw_sec, 3), True)
    target = min(raw_sec, max(min_sec, speech_end_sec + tail_sec))
    if target >= raw_sec - 0.25:
        return (round(raw_sec, 3), False)
    return (round(target, 3), False)


def _decode_audio_16k_mono(clip_path: Path) -> Any:
    """FFmpeg로 오디오를 16kHz mono float32 numpy 배열로 디코딩한다 (PyAV 버전 충돌 회피)."""
    import numpy as np

    result = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(clip_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "f32le",
            "pipe:1",
        ],
        capture_output=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0 or not result.stdout:
        raise RuntimeError(result.stderr.decode("utf-8", errors="ignore").strip() or "empty audio stream")
    return np.frombuffer(result.stdout, dtype=np.float32)


def _detect_native_speech_end_sec(
    clip_path: Path,
    raw_sec: float,
    whisper_cache: dict[str, Any],
) -> float | None:
    """faster-whisper(VAD)로 네이티브 클립 내 마지막 발화 종료 시각(초)을 감지한다."""
    try:
        model = whisper_cache.get("model")
        if model is None:
            from faster_whisper import WhisperModel

            model = WhisperModel("base", device="cpu", compute_type="int8")
            whisper_cache["model"] = model
        audio_arr = _decode_audio_16k_mono(clip_path)
        segments, _ = model.transcribe(audio_arr, language="ko", vad_filter=True)
        last_end = max(
            (float(seg.end) for seg in segments if (getattr(seg, "text", "") or "").strip()),
            default=0.0,
        )
        if last_end <= 0.0:
            return None
        return min(raw_sec, last_end)
    except (ImportError, RuntimeError, OSError, ValueError, TypeError) as exc:
        print(f"[WARN] 네이티브 발화 종료 감지 실패({clip_path.name}), 원본 길이 유지: {exc}", file=sys.stderr)
        return None


class AudioPipelineError(RuntimeError):
    """Step 4 오디오/자막 생성 실패."""


def probe_duration_sec(media_path: Path) -> float:
    """ffprobe로 오디오 또는 영상 파일의 길이(초)를 반환한다."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(media_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=15)
    if result.returncode != 0:
        raise AudioPipelineError(f"ffprobe 길이 조회 실패({media_path}): {result.stderr.strip()}")
    try:
        data = json.loads(result.stdout)
        return float(data["format"]["duration"])
    except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
        raise AudioPipelineError(f"ffprobe 출력 파싱 실패({media_path}): {exc}") from exc


def _run_ffmpeg(args: list[str], error_context: str) -> None:
    result = subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    if result.returncode != 0:
        raise AudioPipelineError(f"{error_context}: {result.stderr.strip()}")


def _synthesize_edge_tts(text: str, out_path: Path, voice: str, rate: str, pitch: str) -> None:
    async def _run() -> None:
        communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
        await communicate.save(str(out_path))

    asyncio.run(_run())


def _generate_silence_wav(duration_sec: float, out_path: Path) -> None:
    _run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo",
            "-t",
            f"{duration_sec:.3f}",
            "-c:a",
            "pcm_s16le",
            str(out_path),
        ],
        f"무음 WAV 생성 실패({out_path.name})",
    )


def _trim_silence(src_path: Path, out_path: Path) -> Path:
    """TTS 앞뒤 군더더기 무음을 제거한다 (과도하게 짧아지면 원본 유지)."""
    _run_ffmpeg(
        [
            "-i",
            str(src_path),
            "-af",
            "silenceremove=start_periods=1:start_silence=0.05:start_threshold=-45dB:"
            "stop_periods=-1:stop_silence=0.12:stop_threshold=-45dB",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_path),
        ],
        f"무음 제거 실패({src_path.name})",
    )
    if out_path.is_file() and probe_duration_sec(out_path) >= 0.3:
        return out_path
    return src_path


def _pad_to_wav(src_path: Path, target_duration_sec: float, out_path: Path) -> None:
    _run_ffmpeg(
        [
            "-i",
            str(src_path),
            "-af",
            f"apad=whole_dur={target_duration_sec:.3f}",
            "-t",
            f"{target_duration_sec:.3f}",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_path),
        ],
        f"오디오 정규화/패딩 실패({out_path.name})",
    )


def _find_native_clip(run_dir: Path, cut_id: str, raw_source_path: str | None) -> Path | None:
    for rel in (
        Path("04_assets") / "omni_inbox" / f"{cut_id}.mp4",
        Path("04_assets") / "flow_inbox" / f"{cut_id}.mp4",
    ):
        candidate = run_dir / rel
        if candidate.is_file():
            return candidate
    if raw_source_path:
        raw_path = Path(raw_source_path)
        if raw_path.is_file():
            return raw_path
    return None


def generate_tts_for_storyboard(
    run_id: str,
    *,
    runs_dir: Path | None = None,
    voice: str | None = None,
    rate: str | None = None,
    pitch: str | None = None,
    content_style: ContentStyle | str | None = None,
    tts_fn: Callable[[str, Path, str, str, str], None] | None = None,
    trim_native_tail: bool = True,
    speech_end_fn: Callable[[Path, float], float | None] | None = None,
) -> dict[str, Any]:
    """03_storyboard.json 기준 Audio-First TTS(또는 native_clip_audio 스킵)와 timeline.json을 확정한다."""
    cfg = load_config()
    run_dir = get_run_dir(run_id, runs_dir=runs_dir)
    board_path = run_dir / "03_storyboard.json"
    if not board_path.is_file():
        raise AudioPipelineError(f"스토리보드 파일이 없습니다: {board_path}")

    board = Storyboard.model_validate(json.loads(board_path.read_text(encoding="utf-8")))
    run_cfg: RunConfig | None = None
    run_cfg_path = run_dir / "00_run_config.json"
    if run_cfg_path.is_file():
        run_cfg = RunConfig.model_validate(json.loads(run_cfg_path.read_text(encoding="utf-8")))

    resolved_audio_strategy = board.audio_strategy
    if run_cfg is not None and run_cfg.effective_audio_strategy() == AudioStrategy.native_clip_audio:
        resolved_audio_strategy = AudioStrategy.native_clip_audio

    resolved_style: ContentStyle | str | None = content_style or board.content_style
    if resolved_style is None and run_cfg is not None:
        resolved_style = run_cfg.effective_content_style()

    profile = resolve_genre_profile(resolved_style)
    auto_rate, auto_pitch = resolve_tts_prosody(
        resolved_style,
        default_rate=cfg.edge_tts_rate,
        default_pitch=cfg.edge_tts_pitch,
    )
    subtitle_fontsize, bgm_ducking_db = resolve_style_visuals(resolved_style)
    resolved_voice = voice or cfg.edge_tts_voice
    resolved_rate = rate or auto_rate
    resolved_pitch = pitch or auto_pitch
    style_label = resolved_style.value if isinstance(resolved_style, ContentStyle) else (str(resolved_style) if resolved_style else None)

    subtitle_font = board.subtitle_font or cfg.subtitle_font_name or DEFAULT_SUBTITLE_FONT_NAME
    subtitle_position = (board.subtitle_position or cfg.subtitle_position or DEFAULT_SUBTITLE_POSITION).lower()
    subtitle_primary_color = board.subtitle_primary_color or cfg.subtitle_primary_color or DEFAULT_SUBTITLE_PRIMARY_COLOR
    subtitle_accent_color = board.subtitle_accent_color or (
        profile.accent_color_hex if resolved_style is not None else cfg.subtitle_accent_color
    )
    subtitle_outline_color = board.subtitle_outline_color or cfg.subtitle_outline_color or DEFAULT_SUBTITLE_OUTLINE_COLOR
    banner_font = board.subtitle_font or (profile.banner_font if resolved_style is not None else subtitle_font)
    show_top_banner = cfg.subtitle_show_top_banner if board.show_top_banner is None else board.show_top_banner
    cut_transition = (board.cut_transition or cfg.cut_transition or DEFAULT_CUT_TRANSITION).lower()

    audio_dir = run_dir / AUDIO_REL_DIR
    audio_dir.mkdir(parents=True, exist_ok=True)
    timeline_cuts: list[dict[str, Any]] = []
    cursor_sec = 0.0
    narration_path_str: str | None = None

    if resolved_audio_strategy == AudioStrategy.native_clip_audio:
        # Omni 등 네이티브 클립 오디오 사용 시 TTS·BGM 자동 스킵 + 발화 종료 자동 꼬리 트림(+0.6s)
        whisper_cache: dict[str, Any] = {}
        for cut in board.cuts:
            native_clip = _find_native_clip(run_dir, cut.cut_id, cut.raw_source_path)
            raw_sec = round(
                probe_duration_sec(native_clip) if native_clip is not None else cut.duration_sec,
                3,
            )
            speech_end: float | None = None
            cutoff_risk = False
            effective_sec = raw_sec
            if native_clip is not None and trim_native_tail:
                speech_end = (
                    speech_end_fn(native_clip, raw_sec)
                    if speech_end_fn is not None
                    else _detect_native_speech_end_sec(native_clip, raw_sec, whisper_cache)
                )
                effective_sec, cutoff_risk = compute_native_trimmed_duration(raw_sec, speech_end)
                if cutoff_risk and speech_end is not None:
                    print(
                        f"[WARN] {cut.cut_id}: 발화가 클립 끝({speech_end:.2f}s/{raw_sec:.2f}s)까지 이어져 "
                        "말 끊김 위험 — 대사를 15~25음절로 줄여 패치 권장",
                        file=sys.stderr,
                    )
                elif effective_sec < raw_sec and speech_end is not None:
                    print(
                        f"[TRIM] {cut.cut_id}: 발화 종료 {speech_end:.2f}s → {effective_sec:.2f}s "
                        f"(꼬리 {raw_sec - effective_sec:.2f}s 자동 컷)"
                    )
            start_sec = round(cursor_sec, 3)
            end_sec = round(cursor_sec + effective_sec, 3)
            cursor_sec = end_sec
            timeline_cuts.append(
                {
                    "cut_id": cut.cut_id,
                    "start_sec": start_sec,
                    "end_sec": end_sec,
                    "duration_sec": effective_sec,
                    "speech_end_sec": (round(speech_end, 3) if speech_end is not None else None),
                    "speech_cutoff_risk": cutoff_risk,
                    "narration": cut.narration,
                    "subtitle_lines": list(cut.subtitle_lines),
                    "sfx_cue": cut.sfx_cue,
                    "subtitle_color_hex": cut.subtitle_color_hex,
                    "context_badge": cut.context_badge,
                    "locked": cut.locked,
                    "mode_override": cut.mode_override.value if cut.mode_override else None,
                    "raw_source_path": cut.raw_source_path,
                    "raw_trim_start_sec": cut.raw_trim_start_sec,
                }
            )
    else:
        synth = _synthesize_edge_tts if tts_fn is None else tts_fn
        wav_paths: list[Path] = []

        for cut in board.cuts:
            cut_wav = audio_dir / f"{cut.cut_id}.wav"
            if cut.narration.strip():
                raw_tts = audio_dir / f"{cut.cut_id}_raw.mp3"
                cut_voice = cut.voice_name or resolved_voice
                cut_rate = cut.voice_rate or resolved_rate
                cut_pitch = cut.voice_pitch or resolved_pitch
                synth(cut.narration.strip(), raw_tts, cut_voice, cut_rate, cut_pitch)
                tts_source = raw_tts
                if profile.trim_silence:
                    trimmed = audio_dir / f"{cut.cut_id}_trimmed.wav"
                    tts_source = _trim_silence(raw_tts, trimmed)
                actual_sec = probe_duration_sec(tts_source)
                effective_sec = round(max(cut.duration_sec, actual_sec + CUT_TAIL_PADDING_SEC), 3)
                _pad_to_wav(tts_source, effective_sec, cut_wav)
            else:
                effective_sec = round(cut.duration_sec, 3)
                _generate_silence_wav(effective_sec, cut_wav)

            start_sec = round(cursor_sec, 3)
            end_sec = round(cursor_sec + effective_sec, 3)
            cursor_sec = end_sec
            wav_paths.append(cut_wav)
            timeline_cuts.append(
                {
                    "cut_id": cut.cut_id,
                    "start_sec": start_sec,
                    "end_sec": end_sec,
                    "duration_sec": effective_sec,
                    "narration": cut.narration,
                    "subtitle_lines": list(cut.subtitle_lines),
                    "sfx_cue": cut.sfx_cue,
                    "subtitle_color_hex": cut.subtitle_color_hex,
                    "context_badge": cut.context_badge,
                    "locked": cut.locked,
                    "mode_override": cut.mode_override.value if cut.mode_override else None,
                    "raw_source_path": cut.raw_source_path,
                    "raw_trim_start_sec": cut.raw_trim_start_sec,
                }
            )

        concat_list = audio_dir / "concat_audio.txt"
        concat_list.write_text("\n".join(f"file '{p.name}'" for p in wav_paths) + "\n", encoding="utf-8")

        narration_full = audio_dir / NARRATION_FULL_FILENAME
        _run_ffmpeg(
            [
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c:a",
                "pcm_s16le",
                str(narration_full),
            ],
            "전체 나레이션 결합 실패",
        )
        narration_path_str = str(narration_full)

    timeline = {
        "run_id": run_id,
        "hook_text": board.hook_text,
        "audio_strategy": resolved_audio_strategy.value,
        "content_style": style_label,
        "tts_rate": resolved_rate,
        "tts_pitch": resolved_pitch,
        "subtitle_fontsize": subtitle_fontsize,
        "subtitle_font": subtitle_font,
        "subtitle_position": subtitle_position,
        "subtitle_primary_color": subtitle_primary_color,
        "subtitle_accent_color": subtitle_accent_color,
        "subtitle_outline_color": subtitle_outline_color,
        "banner_font": banner_font,
        "banner_fontsize": profile.banner_fontsize,
        "banner_line2_color": profile.banner_line2_color_hex,
        "banner_use_box": profile.banner_use_box,
        "subtitle_use_box": profile.subtitle_use_box,
        "show_top_banner": show_top_banner,
        "cut_transition": cut_transition,
        "bgm_ducking_db": bgm_ducking_db,
        "trim_silence": profile.trim_silence,
        "split_subtitles": profile.split_subtitles,
        "show_progress_bar": profile.show_progress_bar,
        "alternate_zoom": profile.alternate_zoom,
        "bgm_track": board.bgm_track,
        "total_duration_sec": round(cursor_sec, 3),
        "narration_path": narration_path_str,
        "cuts": timeline_cuts,
    }
    timeline_path = audio_dir / TIMELINE_FILENAME
    tmp_path = timeline_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(timeline, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp_path.replace(timeline_path)
    return timeline


def _format_ass_time(sec: float) -> str:
    safe_sec = max(0.0, sec)
    hours = int(safe_sec // 3600)
    minutes = int((safe_sec % 3600) // 60)
    seconds = int(safe_sec % 60)
    centiseconds = int(round((safe_sec - int(safe_sec)) * 100))
    if centiseconds >= 100:
        seconds += 1
        centiseconds -= 100
    return f"{hours}:{minutes:02d}:{seconds:02d}.{centiseconds:02d}"


def _highlight_subtitle_text(
    text: str,
    *,
    primary_ass: str = WHITE_COLOR_ASS,
    accent_ass: str = HIGHLIGHT_COLOR_ASS,
) -> str:
    """핵심 숫자+단위 및 작은따옴표 강조어를 ASS 강조 색상으로 변환한다."""
    return HIGHLIGHT_PATTERN.sub(
        lambda m: f"{{\\c{accent_ass}}}{m.group(0)}{{\\c{primary_ass}}}",
        text,
    )


def _format_two_tone_banner(hook_text: str, *, accent_ass: str, line2_ass: str) -> str:
    """상단 후킹 제목을 2줄 투톤(1줄 강조색 + 2줄 화이트) + 팝인 태그로 포맷팅한다."""
    raw = (hook_text or "").strip()
    if "\n" in raw:
        parts = [p.strip() for p in raw.splitlines() if p.strip()][:2]
    else:
        text = raw[:28]
        if len(text) <= 10:
            parts = [text]
        else:
            lo = int(len(text) * 0.30)
            hi = int(len(text) * 0.75)
            punct_idx = max((i for i, ch in enumerate(text) if ch in "?!" and lo <= i <= hi), default=-1)
            if punct_idx != -1:
                parts = [text[: punct_idx + 1].strip(), text[punct_idx + 1 :].strip()]
            else:
                mid = len(text) // 2
                spaces = [i for i, ch in enumerate(text) if ch == " "]
                if spaces:
                    split_idx = min(spaces, key=lambda i: abs(i - mid))
                    parts = [text[:split_idx].strip(), text[split_idx + 1 :].strip()]
                else:
                    parts = [text[:mid], text[mid:]]
            parts = [p for p in parts if p]
    if len(parts) >= 2:
        return f"{BANNER_POP_IN_TAG}{{\\c{accent_ass}}}{parts[0]}\\N{{\\c{line2_ass}}}{parts[1]}"
    return f"{BANNER_POP_IN_TAG}{{\\c{accent_ass}}}{parts[0]}" if parts else ""


def _position_to_ass_alignment(position: str) -> tuple[int, int]:
    """bottom / center / upper 위치를 ASS (Alignment, MarginV)로 변환한다."""
    pos = (position or DEFAULT_SUBTITLE_POSITION).strip().lower()
    if pos == "center":
        return (5, 0)
    if pos == "upper":
        return (8, 420)
    return (2, SAFE_ZONE_BOTTOM_PX + 20)


def build_ass_subtitles(
    run_id: str,
    *,
    runs_dir: Path | None = None,
    use_whisper: bool = False,
    font_name: str | None = None,
) -> Path:
    """timeline.json의 폰트·위치·색상 설정을 반영해 ASS 자막을 생성한다."""
    run_dir = get_run_dir(run_id, runs_dir=runs_dir)
    audio_dir = run_dir / AUDIO_REL_DIR
    timeline_path = audio_dir / TIMELINE_FILENAME
    if not timeline_path.is_file():
        raise AudioPipelineError(f"timeline.json이 없습니다: {timeline_path}")

    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    resolved_font = font_name or str(timeline.get("subtitle_font") or DEFAULT_SUBTITLE_FONT_NAME)
    fontsize = int(timeline.get("subtitle_fontsize") or DEFAULT_SUBTITLE_FONTSIZE)
    alignment, margin_v = _position_to_ass_alignment(str(timeline.get("subtitle_position") or DEFAULT_SUBTITLE_POSITION))
    margin_r = SAFE_ZONE_RIGHT_PX + 10
    primary_ass = hex_to_ass_color(str(timeline.get("subtitle_primary_color") or DEFAULT_SUBTITLE_PRIMARY_COLOR))
    accent_ass = hex_to_ass_color(str(timeline.get("subtitle_accent_color") or "#FFE64C"))
    outline_ass = hex_to_ass_color(str(timeline.get("subtitle_outline_color") or DEFAULT_SUBTITLE_OUTLINE_COLOR))
    banner_font = str(timeline.get("banner_font") or resolved_font)
    banner_fontsize = int(timeline.get("banner_fontsize") or 86)
    banner_line2_ass = hex_to_ass_color(str(timeline.get("banner_line2_color") or DEFAULT_SUBTITLE_PRIMARY_COLOR))
    banner_use_box = bool(timeline.get("banner_use_box", False))
    subtitle_use_box = bool(timeline.get("subtitle_use_box", False))
    show_top_banner = bool(timeline.get("show_top_banner", True))

    default_back = "&H96000000&" if subtitle_use_box else "&H80000000&"
    default_border_style, default_outline, default_shadow = (3, 12, 0) if subtitle_use_box else (1, 5, 2)
    banner_border_style, banner_outline, banner_shadow = (3, 14, 0) if banner_use_box else (1, 7, 3)

    header = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {SHORTS_WIDTH}",
            f"PlayResY: {SHORTS_HEIGHT}",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
            "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
            "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: Default,{resolved_font},{fontsize},{primary_ass},&H000000FF&,{outline_ass},{default_back},"
            f"-1,0,0,0,100,100,0,0,{default_border_style},{default_outline},{default_shadow},{alignment},80,{margin_r},{margin_v},1",
            f"Style: TopBanner,{banner_font},{banner_fontsize},{accent_ass},&H000000FF&,{outline_ass},&H96000000&,"
            f"-1,0,0,0,100,100,0,0,{banner_border_style},{banner_outline},{banner_shadow},8,70,70,{SAFE_ZONE_TOP_BANNER_PX},1",
            f"Style: ContextBadge,{resolved_font},40,&H00141926&,&H000000FF&,&HD8FFFFFF&,&HD8FFFFFF&,"
            f"-1,0,0,0,100,100,0,0,3,10,0,{alignment},80,{margin_r},{margin_v + fontsize * 2 + 32},1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )

    events: list[str] = []
    hook_text = str(timeline.get("hook_text") or "").strip()
    total_dur = float(timeline.get("total_duration_sec") or 0.0)
    if show_top_banner and hook_text and total_dur > 0:
        banner_text = _format_two_tone_banner(
            hook_text,
            accent_ass=accent_ass,
            line2_ass=banner_line2_ass,
        )
        events.append(
            f"Dialogue: 1,0:00:00.00,{_format_ass_time(total_dur)},TopBanner,,0,0,0,,{banner_text}"
        )

    sub_events: list[str] = []
    narration_full = audio_dir / NARRATION_FULL_FILENAME
    if use_whisper and narration_full.is_file():
        try:
            from faster_whisper import WhisperModel

            model = WhisperModel("base", device="cpu", compute_type="int8")
            segments, _ = model.transcribe(str(narration_full), language="ko")
            for seg in segments:
                text = seg.text.strip().replace("\n", "\\N")
                if text:
                    styled = f"{POP_IN_TAG}{_highlight_subtitle_text(text, primary_ass=primary_ass, accent_ass=accent_ass)}"
                    sub_events.append(
                        f"Dialogue: 0,{_format_ass_time(seg.start)},{_format_ass_time(seg.end)},Default,,0,0,0,,{styled}"
                    )
        except Exception as exc:  # Whisper 모델 다운로드/추론 실패 시 명시 경고 후 timeline 폴백
            print(f"[WARN] Whisper 타임스탬프 추출 실패, timeline.json으로 폴백합니다: {exc}", file=sys.stderr)

    if not sub_events:
        split_subtitles = bool(timeline.get("split_subtitles", False))
        for cut in timeline.get("cuts") or []:
            lines = [line.strip() for line in (cut.get("subtitle_lines") or []) if line.strip()]
            start_f = float(cut["start_sec"])
            end_f = float(cut["end_sec"])
            dur_f = end_f - start_f
            cut_primary_ass = (
                hex_to_ass_color(str(cut["subtitle_color_hex"]))
                if cut.get("subtitle_color_hex")
                else primary_ass
            )
            color_prefix = f"{{\\c{cut_primary_ass}}}" if cut_primary_ass != primary_ass else ""
            badge_text = str(cut.get("context_badge") or "").strip()
            if badge_text:
                sub_events.append(
                    f"Dialogue: 1,{_format_ass_time(start_f)},{_format_ass_time(end_f)},ContextBadge,,0,0,0,,{badge_text}"
                )
            if split_subtitles and len(lines) == 2 and dur_f >= 2.2:
                mid_f = round(start_f + dur_f / 2.0, 3)
                for seg_start, seg_end, chunk in ((start_f, mid_f, lines[0]), (mid_f, end_f, lines[1])):
                    styled = f"{POP_IN_TAG}{color_prefix}{_highlight_subtitle_text(chunk, primary_ass=cut_primary_ass, accent_ass=accent_ass)}"
                    sub_events.append(
                        f"Dialogue: 0,{_format_ass_time(seg_start)},{_format_ass_time(seg_end)},Default,,0,0,0,,{styled}"
                    )
                continue

            text = "\\N".join(lines) if lines else str(cut.get("narration", "")).strip()[:12]
            if not text:
                continue
            start_str = _format_ass_time(start_f)
            end_str = _format_ass_time(end_f)
            styled = f"{POP_IN_TAG}{color_prefix}{_highlight_subtitle_text(text, primary_ass=cut_primary_ass, accent_ass=accent_ass)}"
            sub_events.append(f"Dialogue: 0,{start_str},{end_str},Default,,0,0,0,,{styled}")

    events.extend(sub_events)
    ass_path = run_dir / SUBTITLE_REL_PATH
    ass_path.parent.mkdir(parents=True, exist_ok=True)
    ass_path.write_text(header + "\n" + "\n".join(events) + "\n", encoding="utf-8")
    return ass_path


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Step 4 Audio-First TTS 및 ASS 자막 생성기")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--style", choices=[s.value for s in ContentStyle], help="영상 성격별 TTS 속도 자동 프리셋")
    parser.add_argument("--rate", help="TTS 속도 직접 지정 (예: +15%%)")
    parser.add_argument("--use-whisper", action="store_true", help="Whisper로 자막 타임스탬프 재추출")
    parser.add_argument("--no-trim-native-tail", action="store_true", help="네이티브 클립 발화 종료 자동 꼬리 트림 비활성화")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        timeline = generate_tts_for_storyboard(
            args.run_id,
            content_style=args.style,
            rate=args.rate,
            trim_native_tail=not args.no_trim_native_tail,
        )
        ass_path = build_ass_subtitles(args.run_id, use_whisper=args.use_whisper)
        print(
            f"[OK] Step 4 오디오/자막 완료 (style={timeline['content_style']}, rate={timeline['tts_rate']}, "
            f"총 {timeline['total_duration_sec']}초): {ass_path}"
        )
        return 0
    except (AudioPipelineError, ValueError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

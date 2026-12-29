"""Step 4 비주얼 정규화 · 3트랙 오디오 믹싱 · 최종 합성 · 2중 QA · 콘택트 시트 생성기."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image

from schemas.run_state import load_run_state, save_run_state
from scripts.config import (
    AUDIO_SUFFIXES,
    BGM_DIR,
    BGM_DUCKING_DB,
    DEFAULT_CUT_TRANSITION,
    DEFAULT_TRANSITION_DURATION_SEC,
    NATIVE_AUDIO_EDGE_FADE_SEC,
    FONTS_DIR,
    IMAGE_SUFFIXES,
    NARRATION_TARGET_LUFS,
    SFX_DIR,
    SHORTS_FPS,
    SHORTS_HEIGHT,
    SHORTS_MAX_DURATION_SEC,
    SHORTS_MIN_DURATION_SEC,
    SHORTS_WIDTH,
    get_run_dir,
)
from scripts.step4_audio import AUDIO_REL_DIR, NARRATION_FULL_FILENAME, SUBTITLE_REL_PATH, TIMELINE_FILENAME

OUTPUT_REL_DIR: Path = Path("05_output")


class RenderError(RuntimeError):
    """Step 4 FFmpeg 렌더링/합성/QA 실패."""


def _run_ffmpeg(args: list[str], error_context: str) -> None:
    result = subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )
    if result.returncode != 0:
        raise RenderError(f"{error_context}: {result.stderr.strip()}")


def _escape_ffmpeg_filter_path(path: Path) -> str:
    """FFmpeg ass/fontsdir 필터 인자용 경로 이스케이프."""
    return str(path.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _probe_duration_sec(media_path: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    if result.returncode != 0:
        raise RenderError(f"길이 측정 실패({media_path}): {result.stderr.strip()}")
    return max(0.1, float(result.stdout.strip() or 0.0))


def _has_audio_stream(media_path: Path) -> bool:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "json",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    if result.returncode != 0:
        return False
    return bool((json.loads(result.stdout) or {}).get("streams"))


def _resolve_cut_source(run_dir: Path, cut: dict[str, Any]) -> tuple[str, Path | None]:
    cut_id = str(cut["cut_id"])
    omni_clip = run_dir / "04_assets" / "omni_inbox" / f"{cut_id}.mp4"
    if omni_clip.is_file():
        return ("video", omni_clip)

    flow_clip = run_dir / "04_assets" / "flow_inbox" / f"{cut_id}.mp4"
    if flow_clip.is_file():
        return ("video", flow_clip)

    raw_source = cut.get("raw_source_path")
    if raw_source:
        candidate = Path(str(raw_source))
        if candidate.is_file():
            return ("video", candidate)

    images_dir = run_dir / "04_assets" / "images"
    for ext in IMAGE_SUFFIXES:
        img_path = images_dir / f"{cut_id}{ext}"
        if img_path.is_file():
            return ("image", img_path)

    return ("missing", None)


def normalize_cut_video(
    run_dir: Path,
    cut: dict[str, Any],
    *,
    allow_placeholder: bool = False,
    cut_index: int = 0,
    alternate_zoom: bool = False,
    keep_audio: bool = False,
    pad_extra_sec: float = 0.0,
) -> Path:
    """개별 컷 자산을 1080x1920 30fps mp4로 정규화한다 (locked 컷 캐시 재사용)."""
    cut_id = str(cut["cut_id"])
    duration_sec = float(cut["duration_sec"])
    target_sec = duration_sec + max(0.0, pad_extra_sec)
    norm_dir = run_dir / "04_assets" / "normalized"
    norm_dir.mkdir(parents=True, exist_ok=True)
    out_path = norm_dir / f"{cut_id}.mp4"

    if cut.get("locked") and out_path.is_file():
        return out_path

    kind, src_path = _resolve_cut_source(run_dir, cut)
    vf_base = (
        f"scale={SHORTS_WIDTH}:{SHORTS_HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={SHORTS_WIDTH}:{SHORTS_HEIGHT},fps={SHORTS_FPS},format=yuv420p"
    )

    if kind == "video" and src_path is not None:
        trim_start = float(cut.get("raw_trim_start_sec") or 0.0)
        vf_video = f"{vf_base},tpad=stop_mode=clone:stop_duration=15"
        args = ["-ss", f"{trim_start:.3f}", "-i", str(src_path)]
        if keep_audio and _has_audio_stream(src_path):
            args.extend(
                [
                    "-t",
                    f"{target_sec:.3f}",
                    "-vf",
                    vf_video,
                    "-af",
                    "apad",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "23",
                    "-c:a",
                    "aac",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    str(out_path),
                ]
            )
        elif keep_audio:
            args.extend(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "anullsrc=r=44100:cl=stereo",
                    "-t",
                    f"{target_sec:.3f}",
                    "-vf",
                    vf_video,
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "23",
                    "-c:a",
                    "aac",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    str(out_path),
                ]
            )
        else:
            args.extend(["-t", f"{target_sec:.3f}", "-vf", vf_video, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", str(out_path)])
        _run_ffmpeg(args, f"영상 컷 정규화 실패({cut_id})")
        return out_path

    if kind == "image" and src_path is not None:
        frames = max(1, int(round(target_sec * SHORTS_FPS)))
        if alternate_zoom and cut_index % 2 == 1:
            zoom_expr = "max(1.08-0.0012*on,1.0)"
        else:
            zoom_expr = "min(zoom+0.0012,1.08)"
        vf_img = (
            f"scale={SHORTS_WIDTH}:{SHORTS_HEIGHT}:force_original_aspect_ratio=increase,"
            f"crop={SHORTS_WIDTH}:{SHORTS_HEIGHT},"
            f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={SHORTS_WIDTH}x{SHORTS_HEIGHT}:fps={SHORTS_FPS},format=yuv420p"
        )
        args = ["-i", str(src_path)]
        if keep_audio:
            args.extend(
                [
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                    "-t", f"{target_sec:.3f}",
                    "-vf", vf_img,
                    "-map", "0:v:0", "-map", "1:a:0",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-c:a", "aac", "-ar", "44100", "-ac", "2",
                    str(out_path),
                ]
            )
        else:
            args.extend(["-t", f"{target_sec:.3f}", "-vf", vf_img, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", str(out_path)])
        _run_ffmpeg(args, f"이미지 모션 컷 생성 실패({cut_id})")
        return out_path

    if not allow_placeholder:
        raise RenderError(f"컷 미디어 소스를 찾을 수 없습니다: {cut_id}")

    args = [
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x161925:s={SHORTS_WIDTH}x{SHORTS_HEIGHT}:r={SHORTS_FPS}:d={target_sec:.3f}",
    ]
    if keep_audio:
        args.extend(
            [
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-t", f"{target_sec:.3f}",
                "-vf", "format=yuv420p",
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-c:a", "aac", "-ar", "44100", "-ac", "2",
                str(out_path),
            ]
        )
    else:
        args.extend(["-vf", "format=yuv420p", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", str(out_path)])
    _run_ffmpeg(args, f"플레이스홀더 컷 생성 실패({cut_id})")
    return out_path


def _find_bgm_file(bgm_track: str | None, bgm_dir: Path) -> Path | None:
    if not bgm_dir.is_dir():
        return None
    if bgm_track:
        direct = bgm_dir / bgm_track
        if direct.is_file():
            return direct
    for candidate in sorted(bgm_dir.iterdir()):
        if candidate.is_file() and candidate.suffix.lower() in AUDIO_SUFFIXES:
            return candidate
    return None


def _find_sfx_file(sfx_cue: str | None, sfx_dir: Path) -> Path | None:
    if not sfx_cue or not sfx_dir.is_dir():
        return None
    cue = sfx_cue.strip().lower()
    for candidate in sorted(sfx_dir.iterdir()):
        if candidate.is_file() and candidate.suffix.lower() in AUDIO_SUFFIXES:
            stem = candidate.stem.lower()
            if cue == stem or cue == candidate.name.lower() or stem.endswith(f"_{cue}"):
                return candidate
    return None


def mix_three_track_audio(
    run_dir: Path,
    timeline: dict[str, Any],
    *,
    bgm_track: str | None = None,
    bgm_dir: Path = BGM_DIR,
    sfx_dir: Path = SFX_DIR,
) -> Path:
    """나레이션(-14 LUFS) + SFX 큐 + BGM(-20dB 덕킹) 3트랙 오디오를 믹싱한다."""
    audio_dir = run_dir / AUDIO_REL_DIR
    narration_path = audio_dir / NARRATION_FULL_FILENAME
    if not narration_path.is_file():
        raise RenderError(f"나레이션 파일이 없습니다: {narration_path}")

    total_sec = float(timeline["total_duration_sec"])
    inputs: list[str] = ["-i", str(narration_path)]
    filter_parts: list[str] = [
        f"[0:a]loudnorm=I={NARRATION_TARGET_LUFS}:TP=-1.5:LRA=11[narr]"
    ]
    mix_labels: list[str] = ["[narr]"]
    next_idx = 1

    ducking_db = float(timeline.get("bgm_ducking_db", BGM_DUCKING_DB))
    bgm_file = _find_bgm_file(bgm_track, bgm_dir)
    if bgm_file is not None:
        inputs.extend(["-stream_loop", "-1", "-t", f"{total_sec:.3f}", "-i", str(bgm_file)])
        filter_parts.append(f"[{next_idx}:a]volume={ducking_db}dB[bgm]")
        mix_labels.append("[bgm]")
        next_idx += 1

    for cut in timeline.get("cuts") or []:
        sfx_file = _find_sfx_file(cut.get("sfx_cue"), sfx_dir)
        if sfx_file is not None:
            delay_ms = max(0, int(round(float(cut.get("start_sec", 0.0)) * 1000)))
            inputs.extend(["-i", str(sfx_file)])
            label = f"sfx{next_idx}"
            filter_parts.append(f"[{next_idx}:a]adelay={delay_ms}|{delay_ms},volume=0.8[{label}]")
            mix_labels.append(f"[{label}]")
            next_idx += 1

    filter_parts.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0[out]"
    )
    mixed_path = audio_dir / "mixed_master.wav"
    _run_ffmpeg(
        [
            *inputs,
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[out]",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(mixed_path),
        ],
        "3트랙 오디오 믹싱 실패",
    )
    return mixed_path


def qa_final_video(
    video_path: Path,
    *,
    min_sec: float = SHORTS_MIN_DURATION_SEC,
    max_sec: float = SHORTS_MAX_DURATION_SEC,
) -> dict[str, Any]:
    """ffprobe로 최종 영상 규격(1080x1920, 30fps, 오디오, 길이)을 검증한다."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        str(video_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=15)
    if result.returncode != 0:
        raise RenderError(f"QA ffprobe 실패({video_path}): {result.stderr.strip()}")

    data = json.loads(result.stdout)
    streams = data.get("streams") or []
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration_sec = float((data.get("format") or {}).get("duration", 0.0))

    width = int(video_stream.get("width", 0)) if video_stream else 0
    height = int(video_stream.get("height", 0)) if video_stream else 0
    fps = 0.0
    if video_stream and video_stream.get("r_frame_rate"):
        num, den = str(video_stream["r_frame_rate"]).split("/")
        fps = round(float(num) / float(den), 2) if float(den) else 0.0

    errors: list[str] = []
    if width != SHORTS_WIDTH or height != SHORTS_HEIGHT:
        errors.append(f"해상도 불일치: {width}x{height} (요구: {SHORTS_WIDTH}x{SHORTS_HEIGHT})")
    if abs(fps - SHORTS_FPS) > 1.0:
        errors.append(f"프레임레이트 불일치: {fps}fps (요구: {SHORTS_FPS}fps)")
    if audio_stream is None:
        errors.append("오디오 스트림 누락")
    if not (min_sec <= duration_sec <= max_sec):
        errors.append(f"영상 길이({duration_sec:.2f}초)가 허용 범위({min_sec}~{max_sec}초)를 벗어났습니다.")

    return {
        "passed": not errors,
        "width": width,
        "height": height,
        "fps": fps,
        "duration_sec": round(duration_sec, 3),
        "has_audio": audio_stream is not None,
        "errors": errors,
    }


def generate_contact_sheet(
    video_path: Path,
    out_path: Path,
    *,
    cols: int = 3,
    rows: int = 2,
) -> Path:
    """영상에서 균등 간격 썸네일을 추출해 3x2 콘택트 시트 JPEG로 저장한다."""
    qa = qa_final_video(video_path, min_sec=0.1, max_sec=3600.0)
    duration = max(0.5, float(qa["duration_sec"]))
    total_frames = cols * rows
    tmp_dir = out_path.parent / ".contact_frames"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    thumb_w, thumb_h = 360, 640
    sheet = Image.new("RGB", (thumb_w * cols, thumb_h * rows), color=(18, 20, 28))

    try:
        for idx in range(total_frames):
            ts = duration * (idx + 0.5) / total_frames
            frame_path = tmp_dir / f"frame_{idx:02d}.jpg"
            _run_ffmpeg(
                [
                    "-ss",
                    f"{ts:.3f}",
                    "-i",
                    str(video_path),
                    "-frames:v",
                    "1",
                    "-q:v",
                    "3",
                    str(frame_path),
                ],
                f"콘택트 프레임 추출 실패({idx})",
            )
            if frame_path.is_file():
                with Image.open(frame_path) as img:
                    resized = img.convert("RGB").resize((thumb_w, thumb_h))
                x = (idx % cols) * thumb_w
                y = (idx // cols) * thumb_h
                sheet.paste(resized, (x, y))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(out_path, format="JPEG", quality=90)
    finally:
        for p in tmp_dir.glob("*"):
            p.unlink(missing_ok=True)
        if tmp_dir.exists():
            tmp_dir.rmdir()

    return out_path


def _stitch_videos_with_transition(
    norm_paths: list[Path],
    cut_durations: list[float],
    out_path: Path,
    *,
    transition: str = DEFAULT_CUT_TRANSITION,
    transition_sec: float = DEFAULT_TRANSITION_DURATION_SEC,
    keep_audio: bool = False,
) -> None:
    """컷들을 concat 또는 xfade(+acrossfade) 부드러운 전환으로 연결한다."""
    if transition == "none" or len(norm_paths) <= 1 or transition_sec <= 0:
        if keep_audio and len(norm_paths) > 1:
            inputs_hc: list[str] = []
            for path in norm_paths:
                inputs_hc.extend(["-i", str(path)])
            hc_filters: list[str] = []
            v_labels: list[str] = []
            a_labels: list[str] = []
            n_cuts = len(norm_paths)
            for idx, dur in enumerate(cut_durations):
                v_labels.append(f"[{idx}:v]")
                fade = min(NATIVE_AUDIO_EDGE_FADE_SEC, max(0.01, dur / 4.0))
                af_parts: list[str] = []
                if idx > 0:
                    af_parts.append(f"afade=t=in:st=0:d={fade:.3f}")
                if idx < n_cuts - 1:
                    af_parts.append(f"afade=t=out:st={max(0.0, dur - fade):.3f}:d={fade:.3f}")
                af_chain = ",".join(af_parts) if af_parts else "anull"
                hc_filters.append(f"[{idx}:a]{af_chain}[a{idx}]")
                a_labels.append(f"[a{idx}]")
            hc_filters.append(f"{''.join(v_labels)}concat=n={n_cuts}:v=1:a=0[vout]")
            hc_filters.append(f"{''.join(a_labels)}concat=n={n_cuts}:v=0:a=1[aout]")
            _run_ffmpeg(
                [
                    *inputs_hc,
                    "-filter_complex",
                    ";".join(hc_filters),
                    "-map",
                    "[vout]",
                    "-map",
                    "[aout]",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "21",
                    "-c:a",
                    "aac",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    str(out_path),
                ],
                "네이티브 오디오 경계 페이드 결합 실패",
            )
            return
        concat_file = out_path.parent / "concat_video.txt"
        concat_file.write_text("\n".join(f"file '{p.name}'" for p in norm_paths) + "\n", encoding="utf-8")
        _run_ffmpeg(
            ["-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy", str(out_path)],
            "컷 영상 결합 실패",
        )
        return

    inputs: list[str] = []
    for path in norm_paths:
        inputs.extend(["-i", str(path)])

    filter_parts: list[str] = []
    xfade_mode = "fadeblack" if transition == "fadeblack" else "fade"
    prev_v = "0:v"
    prev_a = "0:a"
    offset = max(0.1, cut_durations[0] - transition_sec)

    for idx in range(1, len(norm_paths)):
        out_v = f"v{idx}"
        filter_parts.append(
            f"[{prev_v}][{idx}:v]xfade=transition={xfade_mode}:duration={transition_sec:.3f}:offset={offset:.3f}[{out_v}]"
        )
        prev_v = out_v
        if keep_audio:
            out_a = f"a{idx}"
            filter_parts.append(
                f"[{prev_a}][{idx}:a]acrossfade=d={transition_sec:.3f}[{out_a}]"
            )
            prev_a = out_a
        if idx < len(norm_paths) - 1:
            offset = max(offset + 0.1, offset + cut_durations[idx] - transition_sec)

    maps = ["-map", f"[{prev_v}]"]
    audio_args = ["-an"]
    if keep_audio:
        maps.extend(["-map", f"[{prev_a}]"])
        audio_args = ["-c:a", "aac", "-ar", "44100", "-ac", "2"]

    _run_ffmpeg(
        [
            *inputs,
            "-filter_complex",
            ";".join(filter_parts),
            *maps,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            *audio_args,
            str(out_path),
        ],
        "컷 전환(xfade) 결합 실패",
    )


def render_final_video(
    run_id: str,
    *,
    runs_dir: Path | None = None,
    bgm_dir: Path = BGM_DIR,
    sfx_dir: Path = SFX_DIR,
    fonts_dir: Path = FONTS_DIR,
    allow_placeholder: bool = False,
    min_qa_sec: float = SHORTS_MIN_DURATION_SEC,
    max_qa_sec: float = SHORTS_MAX_DURATION_SEC,
) -> dict[str, Any]:
    """모든 컷을 정규화·전환 결합하고 오디오(3트랙 또는 네이티브)·ASS 자막을 합성해 최종 쇼츠와 QA 리포트를 생성한다."""
    run_dir = get_run_dir(run_id, runs_dir=runs_dir)
    timeline_path = run_dir / AUDIO_REL_DIR / TIMELINE_FILENAME
    if not timeline_path.is_file():
        raise RenderError(f"timeline.json이 없습니다: {timeline_path}")
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))

    use_native_audio = timeline.get("audio_strategy") == "native_clip_audio"
    alternate_zoom = bool(timeline.get("alternate_zoom", False))
    transition = str(timeline.get("cut_transition") or DEFAULT_CUT_TRANSITION).lower()
    cuts = timeline.get("cuts") or []
    use_xfade = transition != "none" and len(cuts) > 1 and DEFAULT_TRANSITION_DURATION_SEC > 0
    norm_paths = [
        normalize_cut_video(
            run_dir,
            cut,
            allow_placeholder=allow_placeholder,
            cut_index=idx,
            alternate_zoom=alternate_zoom,
            keep_audio=use_native_audio,
            pad_extra_sec=(DEFAULT_TRANSITION_DURATION_SEC if (use_xfade and idx < len(cuts) - 1) else 0.0),
        )
        for idx, cut in enumerate(cuts)
    ]
    if not norm_paths:
        raise RenderError("렌더링할 컷이 없습니다.")

    norm_dir = run_dir / "04_assets" / "normalized"
    stitched_video = norm_dir / "stitched_master.mp4"
    actual_durations = [_probe_duration_sec(p) for p in norm_paths]
    _stitch_videos_with_transition(
        norm_paths,
        actual_durations,
        stitched_video,
        transition=transition,
        transition_sec=DEFAULT_TRANSITION_DURATION_SEC,
        keep_audio=use_native_audio,
    )

    output_dir = run_dir / OUTPUT_REL_DIR
    output_dir.mkdir(parents=True, exist_ok=True)
    final_video = output_dir / "final_shorts.mp4"

    ass_path = run_dir / SUBTITLE_REL_PATH
    cmd = ["-i", str(stitched_video)]
    vf_filters: list[str] = []
    if not use_native_audio:
        mixed_audio = mix_three_track_audio(
            run_dir,
            timeline,
            bgm_track=timeline.get("bgm_track"),
            bgm_dir=bgm_dir,
            sfx_dir=sfx_dir,
        )
        cmd.extend(["-i", str(mixed_audio)])
        audio_dur = _probe_duration_sec(mixed_audio)
        video_dur = _probe_duration_sec(stitched_video)
        if audio_dur > video_dur + 0.05:
            vf_filters.append(f"tpad=stop_mode=clone:stop_duration={audio_dur - video_dur + 0.2:.3f}")
    if ass_path.is_file():
        escaped_ass = _escape_ffmpeg_filter_path(ass_path)
        escaped_fonts = _escape_ffmpeg_filter_path(fonts_dir)
        vf_filters.append(f"ass='{escaped_ass}':fontsdir='{escaped_fonts}'")
    if timeline.get("show_progress_bar", False):
        total_dur = max(0.5, float(timeline.get("total_duration_sec") or 0.5))
        vf_filters.append(
            f"drawbox=x=0:y=0:w='iw*t/{total_dur:.3f}':h=12:color=0x4CE6FF@0.95:t=fill"
        )
    if vf_filters:
        cmd.extend(["-vf", ",".join(vf_filters)])

    if use_native_audio:
        cmd.extend(["-af", f"loudnorm=I={NARRATION_TARGET_LUFS}:TP=-1.5:LRA=11"])

    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "21",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(final_video),
        ]
    )
    _run_ffmpeg(cmd, "최종 쇼츠 합성 실패")

    qa_report = qa_final_video(final_video, min_sec=min_qa_sec, max_sec=max_qa_sec)
    qa_path = output_dir / "qa_report.json"
    qa_path.write_text(json.dumps(qa_report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    contact_sheet = generate_contact_sheet(final_video, output_dir / "05_contact_sheet.jpg")

    state = load_run_state(run_id, runs_dir=runs_dir)
    save_run_state(state.model_copy(update={"current_step": "step4_render"}), runs_dir=runs_dir)

    return {
        "final_video": str(final_video),
        "contact_sheet": str(contact_sheet),
        "qa_report": qa_report,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Step 4 최종 쇼츠 합성·QA·콘택트 시트 생성기")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--allow-placeholder", action="store_true", help="누락된 컷을 단색 플레이스홀더로 대체")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        result = render_final_video(args.run_id, allow_placeholder=args.allow_placeholder)
        qa = result["qa_report"]
        tag = "ALL PASS" if qa["passed"] else "FAIL"
        print(f"[{tag}] 최종 영상: {result['final_video']} ({qa['width']}x{qa['height']}, {qa['fps']}fps, {qa['duration_sec']}s)")
        print(f"[OK] 콘택트 시트: {result['contact_sheet']}")
        if not qa["passed"]:
            for err in qa["errors"]:
                print(f"[QA ERROR] {err}", file=sys.stderr)
            return 1
        return 0
    except (RenderError, ValueError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

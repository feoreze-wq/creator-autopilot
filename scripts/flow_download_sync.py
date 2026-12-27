"""Chrome 기본 다운로드 폴더(CHROME_DOWNLOAD_DIR)에서 신규 세로 Flow .mp4만 워크스페이스로 회수하는 CLI.

유일하게 워크스페이스 외부(CHROME_DOWNLOAD_DIR)를 읽어 신규 세로 .mp4를 이동(shutil.move)하는 허용 모듈이다.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from schemas.run_state import load_run_state, save_run_state, set_flow_login_confirmed
from scripts.config import (
    BGM_DIR,
    DEFAULT_DOWNLOAD_TIMEOUT_SEC,
    MAX_FLOW_CLIP_SEC,
    MAX_FLOW_MUSIC_SEC,
    MIN_FLOW_CLIP_SEC,
    MIN_FLOW_MUSIC_SEC,
    POLL_INTERVAL_SEC,
    STABLE_CHECKS_REQUIRED,
    get_run_dir,
    load_config,
)

SNAPSHOT_REL_PATH: Path = Path("04_assets") / ".dl_snapshot.json"
FLOW_INBOX_REL_PATH: Path = Path("04_assets") / "flow_inbox"
AUDIO_SUFFIXES: tuple[str, ...] = (".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac")


class FlowSyncError(RuntimeError):
    """Flow 다운로드 동기화 또는 로그인 게이트 검증 실패."""


@dataclass(frozen=True)
class VideoMetadata:
    width: int
    height: int
    duration_sec: float


def _require_flow_login(run_id: str, runs_dir: Path | None = None) -> None:
    """run_state.json의 flow_login_confirmed == True를 코드 레벨에서 이중 검증한다."""
    state = load_run_state(run_id, runs_dir=runs_dir)
    if not state.flow_login_confirmed:
        raise FlowSyncError(
            f"run_id={run_id!r}의 Flow 로그인이 확인되지 않았습니다(flow_login_confirmed=False). "
            f"먼저 로그인 및 CAPTCHA 통과 후 `python -m scripts.flow_download_sync confirm-login --run-id {run_id}`를 실행하세요."
        )


def _snapshot_path(run_id: str, runs_dir: Path | None = None) -> Path:
    return get_run_dir(run_id, runs_dir=runs_dir) / SNAPSHOT_REL_PATH


def is_macos(platform_name: str | None = None) -> bool:
    """현재 실행 OS가 macOS(darwin)인지 반환한다."""
    return (sys.platform if platform_name is None else platform_name) == "darwin"


def _validate_cut_id(cut_id: str) -> str:
    if not cut_id or "/" in cut_id or "\\" in cut_id or ".." in cut_id:
        raise FlowSyncError(f"유효하지 않은 cut_id 입니다: {cut_id!r}")
    return cut_id


def _parse_cut_ids(raw: str) -> list[str]:
    cut_ids = [item.strip() for item in raw.split(",") if item.strip()]
    if not cut_ids:
        raise FlowSyncError("최소 1개 이상의 cut_id가 필요합니다.")
    return [_validate_cut_id(cid) for cid in cut_ids]


def _flow_inbox_dir(run_id: str, runs_dir: Path | None = None) -> Path:
    return get_run_dir(run_id, runs_dir=runs_dir) / FLOW_INBOX_REL_PATH


def prepare_inbox(
    run_id: str,
    cut_ids: list[str],
    runs_dir: Path | None = None,
) -> Path:
    """macOS 수동 이동을 위해 flow_inbox 디렉터리를 생성하고 반환한다."""
    _require_flow_login(run_id, runs_dir=runs_dir)
    if not cut_ids:
        raise FlowSyncError("최소 1개 이상의 cut_id가 필요합니다.")
    for cut_id in cut_ids:
        _validate_cut_id(cut_id)
    inbox_dir = _flow_inbox_dir(run_id, runs_dir=runs_dir)
    inbox_dir.mkdir(parents=True, exist_ok=True)
    return inbox_dir


def verify_inbox_clips(
    run_id: str,
    cut_ids: list[str],
    runs_dir: Path | None = None,
) -> list[Path]:
    """사용자가 flow_inbox로 이동한 Flow 클립들의 존재·규격을 검증하고 상태를 기록한다."""
    _require_flow_login(run_id, runs_dir=runs_dir)
    if not cut_ids:
        raise FlowSyncError("최소 1개 이상의 cut_id가 필요합니다.")
    inbox_dir = _flow_inbox_dir(run_id, runs_dir=runs_dir)

    missing: list[str] = []
    targets: list[tuple[str, Path]] = []
    for cut_id in cut_ids:
        _validate_cut_id(cut_id)
        clip_path = inbox_dir / f"{cut_id}.mp4"
        if not clip_path.is_file():
            missing.append(f"{cut_id}.mp4")
        else:
            targets.append((cut_id, clip_path))

    if missing:
        raise FlowSyncError(
            f"이동되지 않은 클립이 있습니다({', '.join(missing)}). "
            f"다운로드한 파일을 {inbox_dir} 경로에 지정된 이름으로 이동한 뒤 다시 요청해 주세요."
        )

    verified_paths: list[Path] = []
    for _, clip_path in targets:
        meta = probe_video_metadata(clip_path)
        _validate_flow_clip(meta, clip_path)
        verified_paths.append(clip_path)

    state = load_run_state(run_id, runs_dir=runs_dir)
    completed = list(state.completed_cuts)
    for cut_id, _ in targets:
        if cut_id not in completed:
            completed.append(cut_id)
    if completed != state.completed_cuts:
        save_run_state(state.model_copy(update={"completed_cuts": completed}), runs_dir=runs_dir)

    return verified_paths


def take_snapshot(
    run_id: str,
    download_dir: Path | None = None,
    runs_dir: Path | None = None,
) -> Path:
    """로그인 확인 후 CHROME_DOWNLOAD_DIR의 기존 .mp4 파일 목록을 스냅샷으로 저장한다."""
    _require_flow_login(run_id, runs_dir=runs_dir)
    cfg = load_config()
    target_download_dir = (cfg.chrome_download_dir if download_dir is None else download_dir).expanduser()
    if not target_download_dir.is_dir():
        raise FlowSyncError(f"다운로드 폴더가 존재하지 않습니다: {target_download_dir}")

    try:
        entries = [p for p in target_download_dir.iterdir() if p.is_file()]
        existing_mp4 = sorted(p.name for p in entries if p.suffix.lower() == ".mp4")
        existing_audio = sorted(p.name for p in entries if p.suffix.lower() in AUDIO_SUFFIXES)
    except PermissionError as exc:
        raise FlowSyncError(f"다운로드 폴더 읽기 권한이 없습니다({target_download_dir}): {exc}") from exc

    snap_path = _snapshot_path(run_id, runs_dir=runs_dir)
    snap_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "run_id": run_id,
        "download_dir": str(target_download_dir),
        "existing_mp4": existing_mp4,
        "existing_audio": existing_audio,
    }
    snap_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return snap_path


def probe_video_metadata(video_path: Path) -> VideoMetadata:
    """ffprobe로 영상 해상도와 길이를 검사한다."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(video_path),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=15)
    except FileNotFoundError as exc:
        raise FlowSyncError("ffprobe 실행 파일을 찾을 수 없습니다.") from exc
    except subprocess.TimeoutExpired as exc:
        raise FlowSyncError(f"ffprobe 검사 시간 초과: {video_path}") from exc

    if result.returncode != 0:
        detail = result.stderr.strip() or "알 수 없는 ffprobe 오류"
        raise FlowSyncError(f"손상되었거나 읽을 수 없는 영상 파일입니다({video_path}): {detail}")

    try:
        data = json.loads(result.stdout)
        streams = data.get("streams") or []
        if not streams:
            raise FlowSyncError(f"비디오 스트림이 없습니다: {video_path}")
        width = int(streams[0]["width"])
        height = int(streams[0]["height"])
        duration = float(data["format"]["duration"])
    except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
        raise FlowSyncError(f"ffprobe 출력 파싱 실패({video_path}): {exc}") from exc

    return VideoMetadata(width=width, height=height, duration_sec=duration)


def _validate_flow_clip(meta: VideoMetadata, video_path: Path) -> None:
    if meta.height <= meta.width:
        raise FlowSyncError(
            f"세로 비율(9:16) 영상이 아닙니다({video_path.name}: {meta.width}x{meta.height})."
        )
    if not (MIN_FLOW_CLIP_SEC <= meta.duration_sec <= MAX_FLOW_CLIP_SEC):
        raise FlowSyncError(
            f"클립 길이({meta.duration_sec:.2f}초)가 허용 범위({MIN_FLOW_CLIP_SEC}~{MAX_FLOW_CLIP_SEC}초)를 벗어났습니다."
        )


def collect_clip(
    run_id: str,
    cut_id: str,
    download_dir: Path | None = None,
    runs_dir: Path | None = None,
    timeout_sec: float = DEFAULT_DOWNLOAD_TIMEOUT_SEC,
    poll_interval_sec: float = POLL_INTERVAL_SEC,
) -> Path:
    """스냅샷 이후 새로 완료된 세로 .mp4를 검증 후 flow_inbox/<cut_id>.mp4로 이동한다."""
    _require_flow_login(run_id, runs_dir=runs_dir)
    _validate_cut_id(cut_id)

    snap_path = _snapshot_path(run_id, runs_dir=runs_dir)
    if not snap_path.exists():
        raise FlowSyncError(
            f"스냅샷 파일이 없습니다({snap_path}). 먼저 snapshot 서브커맨드를 실행하세요."
        )

    try:
        snapshot = json.loads(snap_path.read_text(encoding="utf-8"))
        known_files = set(snapshot["existing_mp4"])
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise FlowSyncError(f"스냅샷 파일 파싱 실패({snap_path}): {exc}") from exc

    cfg = load_config()
    target_download_dir = (cfg.chrome_download_dir if download_dir is None else download_dir).expanduser()
    if not target_download_dir.is_dir():
        raise FlowSyncError(f"다운로드 폴더가 존재하지 않습니다: {target_download_dir}")

    deadline = time.monotonic() + timeout_sec
    last_sizes: dict[str, int] = {}
    stable_counts: dict[str, int] = {}
    candidate_path: Path | None = None

    while time.monotonic() <= deadline:
        try:
            entries = [p for p in target_download_dir.iterdir() if p.is_file()]
        except PermissionError as exc:
            raise FlowSyncError(f"다운로드 폴더 읽기 권한 오류({target_download_dir}): {exc}") from exc

        has_crdownload = any(p.suffix.lower() == ".crdownload" for p in entries)
        if not has_crdownload:
            new_mp4s = sorted(
                (p for p in entries if p.suffix.lower() == ".mp4" and p.name not in known_files),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if new_mp4s:
                newest = new_mp4s[0]
                size = newest.stat().st_size
                if size > 0 and last_sizes.get(newest.name) == size:
                    stable_counts[newest.name] = stable_counts.get(newest.name, 0) + 1
                else:
                    stable_counts[newest.name] = 0
                last_sizes[newest.name] = size

                if stable_counts[newest.name] >= STABLE_CHECKS_REQUIRED:
                    candidate_path = newest
                    break

        time.sleep(poll_interval_sec)

    if candidate_path is None:
        raise FlowSyncError(
            f"{timeout_sec:.1f}초 내에 안정화된 신규 Flow .mp4 다운로드를 감지하지 못했습니다 ({target_download_dir})."
        )

    meta = probe_video_metadata(candidate_path)
    _validate_flow_clip(meta, candidate_path)

    inbox_dir = _flow_inbox_dir(run_id, runs_dir=runs_dir)
    inbox_dir.mkdir(parents=True, exist_ok=True)
    dest_path = inbox_dir / f"{cut_id}.mp4"
    try:
        shutil.move(str(candidate_path), str(dest_path))
    except PermissionError as exc:
        raise FlowSyncError(
            f"파일 이동 권한이 거부되었습니다({candidate_path} -> {dest_path}). macOS 다운로드 폴더 쓰기 권한을 확인하세요: {exc}"
        ) from exc

    state = load_run_state(run_id, runs_dir=runs_dir)
    if cut_id not in state.completed_cuts:
        updated = state.model_copy(update={"completed_cuts": [*state.completed_cuts, cut_id]})
        save_run_state(updated, runs_dir=runs_dir)

    return dest_path


def probe_audio_duration(audio_path: Path) -> float:
    """ffprobe로 오디오 스트림 존재 여부와 길이(초)를 검증한다."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=codec_type",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(audio_path),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=15)
    except FileNotFoundError as exc:
        raise FlowSyncError("ffprobe 실행 파일을 찾을 수 없습니다.") from exc
    except subprocess.TimeoutExpired as exc:
        raise FlowSyncError(f"ffprobe 오디오 검사 시간 초과: {audio_path}") from exc

    if result.returncode != 0:
        detail = result.stderr.strip() or "알 수 없는 ffprobe 오류"
        raise FlowSyncError(f"손상되었거나 읽을 수 없는 오디오 파일입니다({audio_path}): {detail}")

    try:
        data = json.loads(result.stdout)
        streams = data.get("streams") or []
        if not streams:
            raise FlowSyncError(f"오디오 스트림이 없습니다: {audio_path}")
        duration = float(data["format"]["duration"])
    except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
        raise FlowSyncError(f"ffprobe 오디오 출력 파싱 실패({audio_path}): {exc}") from exc

    if not (MIN_FLOW_MUSIC_SEC <= duration <= MAX_FLOW_MUSIC_SEC):
        raise FlowSyncError(
            f"BGM 길이({duration:.2f}초)가 허용 범위({MIN_FLOW_MUSIC_SEC}~{MAX_FLOW_MUSIC_SEC}초)를 벗어났습니다."
        )
    return duration


def collect_music(
    run_id: str,
    track_name: str,
    download_dir: Path | None = None,
    runs_dir: Path | None = None,
    bgm_dir: Path | None = None,
    timeout_sec: float = DEFAULT_DOWNLOAD_TIMEOUT_SEC,
    poll_interval_sec: float = POLL_INTERVAL_SEC,
) -> Path:
    """스냅샷 이후 새로 완료된 Flow Music 오디오를 검증 후 assets/audio/bgm/<track_name>.<ext>로 이동한다."""
    _require_flow_login(run_id, runs_dir=runs_dir)
    _validate_cut_id(track_name)

    snap_path = _snapshot_path(run_id, runs_dir=runs_dir)
    if not snap_path.exists():
        raise FlowSyncError(
            f"스냅샷 파일이 없습니다({snap_path}). 먼저 snapshot 서브커맨드를 실행하세요."
        )

    try:
        snapshot = json.loads(snap_path.read_text(encoding="utf-8"))
        known_audio = set(snapshot.get("existing_audio", []))
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise FlowSyncError(f"스냅샷 파일 파싱 실패({snap_path}): {exc}") from exc

    cfg = load_config()
    target_download_dir = (cfg.chrome_download_dir if download_dir is None else download_dir).expanduser()
    if not target_download_dir.is_dir():
        raise FlowSyncError(f"다운로드 폴더가 존재하지 않습니다: {target_download_dir}")

    deadline = time.monotonic() + timeout_sec
    last_sizes: dict[str, int] = {}
    stable_counts: dict[str, int] = {}
    candidate_path: Path | None = None

    while time.monotonic() <= deadline:
        try:
            entries = [p for p in target_download_dir.iterdir() if p.is_file()]
        except PermissionError as exc:
            raise FlowSyncError(f"다운로드 폴더 읽기 권한 오류({target_download_dir}): {exc}") from exc

        has_crdownload = any(p.suffix.lower() == ".crdownload" for p in entries)
        if not has_crdownload:
            new_audios = sorted(
                (
                    p
                    for p in entries
                    if p.suffix.lower() in AUDIO_SUFFIXES and p.name not in known_audio
                ),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if new_audios:
                newest = new_audios[0]
                size = newest.stat().st_size
                if size > 0 and last_sizes.get(newest.name) == size:
                    stable_counts[newest.name] = stable_counts.get(newest.name, 0) + 1
                else:
                    stable_counts[newest.name] = 0
                last_sizes[newest.name] = size

                if stable_counts[newest.name] >= STABLE_CHECKS_REQUIRED:
                    candidate_path = newest
                    break

        time.sleep(poll_interval_sec)

    if candidate_path is None:
        raise FlowSyncError(
            f"{timeout_sec:.1f}초 내에 안정화된 신규 Flow Music 오디오 다운로드를 감지하지 못했습니다 ({target_download_dir})."
        )

    probe_audio_duration(candidate_path)

    target_bgm_dir = BGM_DIR if bgm_dir is None else bgm_dir
    target_bgm_dir.mkdir(parents=True, exist_ok=True)
    dest_path = target_bgm_dir / f"{track_name}{candidate_path.suffix.lower()}"
    try:
        shutil.move(str(candidate_path), str(dest_path))
    except PermissionError as exc:
        raise FlowSyncError(
            f"파일 이동 권한이 거부되었습니다({candidate_path} -> {dest_path}). 다운로드 폴더 쓰기 권한을 확인하세요: {exc}"
        ) from exc

    return dest_path


def prepare_bgm_inbox(
    run_id: str,
    track_name: str,
    runs_dir: Path | None = None,
    bgm_dir: Path | None = None,
) -> Path:
    """macOS 수동 이동을 위해 assets/audio/bgm 디렉터리를 생성하고 반환한다."""
    _require_flow_login(run_id, runs_dir=runs_dir)
    _validate_cut_id(track_name)
    target_bgm_dir = BGM_DIR if bgm_dir is None else bgm_dir
    target_bgm_dir.mkdir(parents=True, exist_ok=True)
    return target_bgm_dir


def verify_bgm(
    run_id: str,
    track_name: str,
    runs_dir: Path | None = None,
    bgm_dir: Path | None = None,
) -> Path:
    """macOS 수동 이동된 Flow Music BGM의 존재 및 길이를 검증한다."""
    _require_flow_login(run_id, runs_dir=runs_dir)
    _validate_cut_id(track_name)
    target_bgm_dir = BGM_DIR if bgm_dir is None else bgm_dir

    matches = [
        target_bgm_dir / f"{track_name}{ext}"
        for ext in AUDIO_SUFFIXES
        if (target_bgm_dir / f"{track_name}{ext}").is_file()
    ]
    if not matches:
        allowed = ", ".join(f"{track_name}{ext}" for ext in AUDIO_SUFFIXES)
        raise FlowSyncError(
            f"이동된 BGM 파일을 찾을 수 없습니다. {target_bgm_dir} 경로에 다음 중 하나의 이름으로 이동한 뒤 다시 요청해 주세요: {allowed}"
        )

    bgm_path = matches[0]
    probe_audio_duration(bgm_path)
    return bgm_path


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Flow 다운로드 동기화 및 로그인 상태 관리 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_confirm = sub.add_parser("confirm-login", help="Flow 로그인 완료 상태를 기록")
    p_confirm.add_argument("--run-id", required=True)

    p_reset = sub.add_parser("reset-login", help="Flow 로그인 상태를 False로 리셋")
    p_reset.add_argument("--run-id", required=True)

    p_snap = sub.add_parser("snapshot", help="다운로드 폴더 기존 .mp4 목록 스냅샷 저장")
    p_snap.add_argument("--run-id", required=True)

    p_collect = sub.add_parser("collect", help="신규 세로 .mp4 검증 및 flow_inbox로 이동")
    p_collect.add_argument("--run-id", required=True)
    p_collect.add_argument("--cut-id", required=True)
    p_collect.add_argument("--timeout", type=float, default=DEFAULT_DOWNLOAD_TIMEOUT_SEC)

    p_prep = sub.add_parser("prepare-inbox", help="macOS 수동 이동용 flow_inbox 준비 및 가이드 출력")
    p_prep.add_argument("--run-id", required=True)
    p_prep.add_argument("--cut-ids", required=True, help="쉼표로 구분된 cut_id 목록 (예: cut_01,cut_02)")

    p_verify = sub.add_parser("verify-inbox", help="flow_inbox에 수동 이동된 클립 검증 및 상태 기록")
    p_verify.add_argument("--run-id", required=True)
    p_verify.add_argument("--cut-ids", required=True, help="쉼표로 구분된 cut_id 목록 (예: cut_01,cut_02)")

    p_collect_music = sub.add_parser("collect-music", help="신규 Flow Music 오디오 검증 및 assets/audio/bgm 이동")
    p_collect_music.add_argument("--run-id", required=True)
    p_collect_music.add_argument("--track-name", required=True)
    p_collect_music.add_argument("--timeout", type=float, default=DEFAULT_DOWNLOAD_TIMEOUT_SEC)

    p_prep_bgm = sub.add_parser("prepare-bgm", help="macOS 수동 이동용 assets/audio/bgm 준비 및 가이드 출력")
    p_prep_bgm.add_argument("--run-id", required=True)
    p_prep_bgm.add_argument("--track-name", required=True)

    p_verify_bgm = sub.add_parser("verify-bgm", help="assets/audio/bgm에 수동 이동된 Flow Music BGM 검증")
    p_verify_bgm.add_argument("--run-id", required=True)
    p_verify_bgm.add_argument("--track-name", required=True)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "confirm-login":
            state = set_flow_login_confirmed(args.run_id, True)
            print(f"[OK] flow_login_confirmed=True ({state.run_id})")
            return 0
        if args.command == "reset-login":
            state = set_flow_login_confirmed(args.run_id, False)
            print(f"[OK] flow_login_confirmed=False ({state.run_id})")
            return 0
        if args.command == "snapshot":
            snap_path = take_snapshot(args.run_id)
            print(f"[OK] 스냅샷 저장 완료: {snap_path}")
            return 0
        if args.command == "collect":
            dest_path = collect_clip(args.run_id, args.cut_id, timeout_sec=args.timeout)
            print(f"[OK] 클립 회수 완료: {dest_path}")
            return 0
        if args.command == "prepare-inbox":
            cut_ids = _parse_cut_ids(args.cut_ids)
            inbox_dir = prepare_inbox(args.run_id, cut_ids)
            names = ", ".join(f"{cid}.mp4" for cid in cut_ids)
            print(f"[OK] flow_inbox 준비 완료: {inbox_dir}")
            print(f"이동 대상 파일명: {names}")
            print("다운로드한 파일을 위 폴더로 이동한 뒤 '진행해'라고 알려주세요.")
            return 0
        if args.command == "verify-inbox":
            cut_ids = _parse_cut_ids(args.cut_ids)
            verified = verify_inbox_clips(args.run_id, cut_ids)
            print(f"[OK] 수동 이동 클립 검증 완료 ({len(verified)}건): {', '.join(cut_ids)}")
            return 0
        if args.command == "collect-music":
            dest_path = collect_music(args.run_id, args.track_name, timeout_sec=args.timeout)
            print(f"[OK] Flow Music BGM 회수 완료: {dest_path}")
            return 0
        if args.command == "prepare-bgm":
            target_dir = prepare_bgm_inbox(args.run_id, args.track_name)
            print(f"[OK] BGM 폴더 준비 완료: {target_dir}")
            print(f"이동 대상 파일명: {args.track_name}.wav (또는 .mp3)")
            print("다운로드한 BGM 파일을 위 폴더로 이동한 뒤 '진행해'라고 알려주세요.")
            return 0
        if args.command == "verify-bgm":
            bgm_path = verify_bgm(args.run_id, args.track_name)
            print(f"[OK] 수동 이동 BGM 검증 완료: {bgm_path}")
            return 0
    except (FlowSyncError, ValueError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

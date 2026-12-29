"""runs/{run_id}/run_state.json 계약 및 atomic 읽기/쓰기 헬퍼."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field

from scripts.config import get_run_dir

RUN_STATE_FILENAME: str = "run_state.json"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RunState(BaseModel):
    """단일 실행(run_id)의 진행 상태와 Flow 로그인 확인 상태."""

    run_id: str = Field(..., min_length=1)
    current_step: str = "gate0"
    flow_login_confirmed: bool = False
    flow_login_confirmed_at: datetime | None = None
    completed_cuts: list[str] = Field(default_factory=list)
    updated_at: datetime = Field(default_factory=_utc_now)


def get_run_state_path(run_id: str, runs_dir: Path | None = None) -> Path:
    """run_state.json의 안전한 경로를 반환한다."""
    return get_run_dir(run_id, runs_dir=runs_dir) / RUN_STATE_FILENAME


def load_run_state(run_id: str, runs_dir: Path | None = None) -> RunState:
    """run_state.json을 읽는다. 파일이 없으면 기본 RunState를 반환한다."""
    state_path = get_run_state_path(run_id, runs_dir=runs_dir)
    if not state_path.exists():
        return RunState(run_id=run_id)
    raw = state_path.read_text(encoding="utf-8")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"run_state.json 파싱에 실패했습니다 ({state_path}): {exc}") from exc
    return RunState.model_validate(payload)


def save_run_state(state: RunState, runs_dir: Path | None = None) -> Path:
    """run_state.json을 임시 파일 + os.replace로 atomic하게 저장한다."""
    state_path = get_run_state_path(state.run_id, runs_dir=runs_dir)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    updated = state.model_copy(update={"updated_at": _utc_now()})
    serialized = updated.model_dump_json(indent=2) + "\n"

    fd, tmp_name = tempfile.mkstemp(
        prefix=".run_state_", suffix=".tmp", dir=str(state_path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, state_path)
    except OSError:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return state_path


def set_flow_login_confirmed(
    run_id: str,
    confirmed: bool,
    runs_dir: Path | None = None,
) -> RunState:
    """flow_login_confirmed 상태를 설정 또는 리셋하고 즉시 저장한다."""
    state = load_run_state(run_id, runs_dir=runs_dir)
    updated = state.model_copy(
        update={
            "flow_login_confirmed": confirmed,
            "flow_login_confirmed_at": _utc_now() if confirmed else None,
            "updated_at": _utc_now(),
        }
    )
    save_run_state(updated, runs_dir=runs_dir)
    return updated

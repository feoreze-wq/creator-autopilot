---
name: flow-browser
description: Google Flow 브라우저 배치 제출 및 신규 세로 .mp4 1건씩 순차 회수 스킬. 로그인 사전 확인 게이트를 코드와 이중으로 강제한다.
---

# flow-browser

## Phase 0 — 로그인 사전 확인 게이트 (생략 금지)
- `/browser` 호출 전 반드시 `runs/{run_id}/run_state.json`의 `flow_login_confirmed`를 확인한다.
- `False`이면 어떠한 브라우저 조작도 하지 않고 즉시 로그인(`FLOW_BASE_URL`·CAPTCHA 통과 + Chrome "다운로드 전에 저장 위치 확인" OFF)을 안내한 뒤 대기한다.
- `True`이면 동일 `run_id`의 후속 배치에서 재질문 없이 진행한다.
- 실행 중 로그인 화면·CAPTCHA가 재발생하면 **즉시** 아래 명령을 실행하고 중단한 뒤 재로그인을 요청한다:
  ```bash
  python -m scripts.flow_download_sync reset-login --run-id {run_id}
  ```

## Phase A — 배치 제출
1. `FLOW_BATCH_SIZE`(기본 `3`, 최대 `4`) 이하의 컷만 한 번에 제출한다.
2. 제출 직후 `/browser` 세션을 즉시 종료하고 화면 폴링을 하지 않는다.
3. 터미널에서 대기한다:
   ```bash
   sleep ${FLOW_WAIT_SECONDS}
   ```

## Phase B — OS별 클립 회수 분기

### macOS (`darwin`) — 다운로드 + 사용자 수동 이동 가이드 + `"진행해"` 후속 진행
1. `/browser`로 완료된 배치 컷들의 다운로드 버튼을 클릭해 Chrome 기본 다운로드 폴더에 저장한다.
2. 이동 대상 폴더 준비 및 안내 문구 생성:
   ```bash
   python -m scripts.flow_download_sync prepare-inbox --run-id {run_id} --cut-ids {cut_01,cut_02,...}
   ```
3. 사용자에게 이동 대상 폴더(`runs/{run_id}/04_assets/flow_inbox/` 절대 경로)와 컷별 파일명(`{cut_01}.mp4`, ...)을 안내하고, **이동 완료 후 `"진행해"` 요청이 올 때까지 대기**한다.
4. 사용자가 `"진행해"`라고 요청하면 아래 명령으로 세로 비율·길이를 검증하고 `run_state.json`에 기록한 뒤 다음 단계를 진행한다:
   ```bash
   python -m scripts.flow_download_sync verify-inbox --run-id {run_id} --cut-ids {cut_01,cut_02,...}
   ```

### Windows / 기타 OS — 1건씩 자동 순차 회수
각 완료 컷(`cut_XX`)마다 반드시 아래 순서를 지킨다:
1. 스냅샷 기록:
   ```bash
   python -m scripts.flow_download_sync snapshot --run-id {run_id}
   ```
2. `/browser`로 해당 컷 다운로드 버튼 **1건만** 클릭
3. 검증 및 워크스페이스 이동:
   ```bash
   python -m scripts.flow_download_sync collect --run-id {run_id} --cut-id {cut_XX}
   ```

## Phase C — Flow Music BGM 생성 및 회수 (Flow 영상과 병행 가능)
- Phase 0 로그인 게이트(`flow_login_confirmed == True`)를 그대로 공유한다.
- `FLOW_MUSIC_URL`에서 쇼츠 나레이션과 겹치지 않는 **인스트루멘탈(보컬 제외)** BGM을 생성·다운로드해 `assets/audio/bgm/`에 보관한다(후속 쇼츠 영구 재사용).
- **macOS (`darwin`)**:
  1. `/browser`로 BGM 다운로드 버튼 클릭
  2. 이동 대상 폴더 준비 및 가이드 출력:
     ```bash
     python -m scripts.flow_download_sync prepare-bgm --run-id {run_id} --track-name {track_name}
     ```
  3. 사용자에게 `assets/audio/bgm/` 이동 안내 후 **`"진행해"` 요청 대기**
  4. 검증:
     ```bash
     python -m scripts.flow_download_sync verify-bgm --run-id {run_id} --track-name {track_name}
     ```
- **Windows / 기타 OS**:
  1. 스냅샷 기록: `python -m scripts.flow_download_sync snapshot --run-id {run_id}`
  2. `/browser`로 BGM 다운로드 버튼 **1건만** 클릭
  3. 자동 회수·검증:
     ```bash
     python -m scripts.flow_download_sync collect-music --run-id {run_id} --track-name {track_name}
     ```

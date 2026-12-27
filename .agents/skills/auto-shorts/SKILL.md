---
name: auto-shorts
description: YouTube Shorts 분석 및 30~60초(9:16, 1080x1920, 30fps) 제작 파이프라인 오케스트레이션 스킬. Gate 0 선택 메뉴와 Flow 로그인 선행 확인 게이트를 강제한다.
---

# auto-shorts

## 1. 호출 즉시 규칙 (Step 0 캐릭터 온보딩 + Gate 0 선행)
- `/auto-shorts` 호출 시 **어떠한 제작 스크립트도 선행 실행하지 않는다.**
- 먼저 `python -m scripts.character_forge list`로 잠긴 메인 캐릭터(IP) 존재 여부를 확인하고, 비어 있으면 *"채널 메인 캐릭터를 먼저 생성·잠글까요? (건너뛰기 가능)"*를 안내한다.
- 아래 Gate 0 선택 메뉴를 사용자에게 출력하고 확정받는다:
  0. **콘텐츠 목적 & 전개 방식**: `영상` | `스토리` | `정보` | `마케팅` / **`단편`** | **`시리즈`**(`python -m scripts.series_manager list`로 기존 회차 확인·`context` 로드) / 마케팅 시 `cta_target`
  1. **주제 방식**: `A` 벤치마크(`@핸들` / `keyword:` / URL) | `B` 직접 주제 입력 | `C` 정밀 데이터(`opendart:` 기업 공시·재무 / `policy:` 정부 신규 정책 → `fact_data`)
  2. **영상 생성 방식**:
     - `1` `image_motion`
     - `2` `google_flow`
     - `3` `omni_api`
     - `4` `hybrid_flow`
     - `5` `hybrid_omni`
  3. **비주얼 화풍(이미지·영상 표현 스타일)** — 예시와 함께 선택(`00_run_config.json`의 `visual_style`에 저장):
     - `photorealistic` (실사화 — 시네마틱 다큐·뉴스·리뷰)
     - `pixar_3d` (3D 애니메이션 — Pixar풍 캐릭터·동물·공감)
     - `webtoon_2d` (한국 웹툰·2D 일러스트 — 썰·유머·사연)
     - `anime` (감성 애니 — 힐링·스토리·동기부여)
     - `clay_miniature` (클레이·미니어처 — 랭킹·재테크·기묘한 사실)
     - `cyber_neon` (사이버 네온 3D — AI·테크·도파민·게임)
     - 또는 `자동 추천` / `직접 입력`
  4. **Raw 참조 이미지**: 없음 | 신규 1장(`character` / `product`) | 기존 `locked_anchor`
  5. **진행 옵션**: `benchmark_auto`(선택 시 Gate 1 확인 강제) | `바로생성` 등
- 확정 결과를 `runs/{run_id}/00_run_config.json`(`schemas/run_config.py` 계약)에 저장한다.
- **엔진 임의 혼합 금지**: 사용자가 `omni_api`("Omni로 제작")를 요청하면 임의로 `hybrid_omni`(이미지 혼합)로 축소하지 않고, 전 컷 `omni_api` 예상 비용과 `hybrid_omni` 비용을 먼저 비교 안내한 뒤 확정받아 진행한다.

## 2. Flow 로그인 선행 확인 (생략 절대 금지)
- `config.requires_flow()`가 `True`(`google_flow`, `hybrid_flow`)이면 **자동 구간 A 진입 전 반드시** 아래 안내를 출력하고 대기한다. (`"바로생성"` 옵션 선택 시에도 생략 금지)
  - `FLOW_BASE_URL` 브라우저 로그인 및 CAPTCHA 통과 확인
  - Chrome **"다운로드 전에 저장 위치 확인"** 설정 OFF 확인
- 사용자가 `"로그인 완료"` 회신 시 즉시 실행:
  ```bash
  python -m scripts.flow_download_sync confirm-login --run-id {run_id}
  ```
- 동일 `run_id`의 후속 배치에서는 재질문하지 않는다.

## 3. 실행 구간
- **자동 구간 A**: Step A(`anchor-forge`, 참조 이미지 있을 때) → Step 1(`01_collect/`; `fact_data` 모드 시 `scripts/fact_collector.py`로 `fact_pack.json` 수집 + **동일 주제 키워드로 `scripts/hook_miner.py mine`을 실행해 실시간 인기 쇼츠 훅을 `data/hook_library.json`에 누적**) → Step 2(`02_analyze/`, `hook_library.json` 상위 훅 자동 참조 + `infer_content_style()` 장르별 동적 프로파일 자동 결정) → Step 3(`step3-storyboard`, 시리즈 실행 시 `series_manager context` 자동 반영)
- **Gate 1 (기본 필수 — \$0 대본 선검수)**: 이미지/Omni 생성 비용을 쓰기 전에 **10초 대본 요약 카드(훅·전개·반전·CTA)**를 먼저 확인받는다. (사용자가 `"바로생성"`을 명시한 경우에만 생략, `benchmark_auto=True`일 때는 생략 불가)
- **자동 구간 B**: Audio-First TTS 실측 길이 확정 → 모드별 생성/회수(`image_motion`: Antigravity 무료 `image-generator` 또는 `GEMINI_API_KEY` 선불 `python -m scripts.step4_image --run-id {run_id}`; `flow-browser`: Flow 영상 + Flow Music BGM Phase C 병행 가능; macOS: 다운로드 후 사용자 이동·`"진행해"` 시 `verify-inbox`/`verify-bgm` / Windows: 자동 `collect`/`collect-music`) → Whisper ASS 한글 자막 + 3트랙 믹싱 → 조립 전·후 2중 QA + `05_contact_sheet.jpg` → 시리즈 실행 시 `series_manager add-episode` 누적 + 필요 시 `06_publish/publish_pack.json` 저장

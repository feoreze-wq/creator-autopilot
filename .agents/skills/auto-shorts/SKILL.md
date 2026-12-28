---
name: auto-shorts
description: YouTube Shorts 분석 및 30~60초(9:16, 1080x1920, 30fps) 제작 파이프라인 오케스트레이션 스킬. Gate 0 선택 메뉴와 Flow 로그인 선행 확인 게이트를 강제한다.
---

# auto-shorts

## 1. 호출 즉시 규칙 — 통합 4단계 대화형 흐름 (Step 0 → Gate 0-A → Gate 0-B)
- `/auto-shorts` 호출 시 **어떠한 제작 스크립트도 선행 실행하지 않는다.**
- **단계별 순차 질문 원칙 (필수)**: 한 번에 여러 단계를 몰아 묻지 말고 현재 단계(`Step 0 → Gate 0-A → Gate 0-B → Gate 1`) **1개만 질문·확정한 뒤** 다음 단계로 넘어간다. (단, 사용자가 먼저 여러 항목을 한꺼번에 입력한 경우 이미 확정된 단계는 중복 질문 없이 건너뛴다.)
- **Step 0 (기본 메인 캐릭터 IP 확인)**: `python -m scripts.character_forge list`로 잠긴 캐릭터를 확인하고, 비어 있으면 *"채널 메인 캐릭터를 먼저 생성·잠글까요? (건너뛰기 가능)"*를 안내한다. 이미 있으면 바로 Gate 0-A로 진행한다.
- **Gate 0-A (공통 뼈대 확정 — 1턴)**:
  - 콘텐츠 목적(`영상` | `스토리` | `정보` | `마케팅`) & 전개 방식(**`단편` `runs/singles/{slug}`** | **`시리즈` `runs/series/{series_id}/ep{NN}_{slug}`**, `series_manager list`·`context`·`next-run-id` 활용)
  - **캐릭터 규칙**: 단편은 기본 메인 캐릭터 자동 적용. 시리즈는 기존 `anchor_ids` 자동 승계(신규 시리즈는 Gate 0-B에서 캐릭터 선택/신규 생성 후 진행).
  - 주제 방식: `A` 벤치마크(`@핸들` / `keyword:` / URL) | `B` 직접 주제 입력 | `C` 정밀 데이터(`opendart:` / `policy:` → `fact_data`) | `D` 상품 추천(쿠팡 파트너스 `product_pack.json`, 목적 `마케팅`, 영상 설명란·화면 상단에 대가성 문구 필수, `coupang_partners apply`/`check`로 검수)
- **Gate 0-B (쇼츠 맞춤 옵션 — 1턴)**:
  - **타겟 독자 · 말투 톤**(예: 2030 직장인 친근형 / 5060 시니어 큰 글씨형 / 직설 요약형) + **CTA 목표**(저장 / DM 공유 / 팔로우·다음 화 예고 / 마케팅 링크 `cta_target`)
  - 영상 생성 방식: `1` `image_motion` | `2` `google_flow` | `3` `omni_api` | `4` `hybrid_flow` | `5` `hybrid_omni`
  - 비주얼 화풍(`VisualStyle`): `photorealistic`(실사화) | `pixar_3d`(3D 애니) | `webtoon_2d`(한국 웹툰 2D) | `anime`(감성 애니) | `clay_miniature`(클레이) | `cyber_neon`(사이버 네온 3D) | `자동 추천`
  - Raw 참조 이미지: 없음 | 신규 1장(`character` / `product`) | 기존 `locked_anchor`
  - 공통 미리보기 옵션: Gate 1 대본 선검수(`$0`, 기본 ON) · `benchmark_auto`(선택 시 Gate 1 강제) · `바로생성` · 블로그 원고(`blog_post.md`) & Base64 HTML/PDF 미리보기(`blog_preview_pdf.py`) 생성 여부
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
- **자동 구간 B**: Audio-First TTS 실측 길이 확정 → 모드별 생성/회수(`image_motion`: Antigravity 무료 `image-generator` 또는 `GEMINI_API_KEY` 선불 `python -m scripts.step4_image --run-id {run_id}`; `flow-browser`: Flow 영상 + Flow Music BGM Phase C 병행 가능; macOS: 다운로드 후 사용자 이동·`"진행해"` 시 `verify-inbox`/`verify-bgm` / Windows: 자동 `collect`/`collect-music`) → Whisper ASS 한글 자막 + 3트랙 믹싱 → 조립 전·후 2중 QA + `05_contact_sheet.jpg` → 시리즈 실행 시 `series_manager add-episode` 누적 + 필요 시 `06_publish/publish_pack.json`·`blog_post.md` 및 `blog_preview_pdf.py`(Base64 HTML/PDF 미리보기) 생성 후 종료 (**SNS/블로그 `/browser` 배포는 제작 단계에서 자동 실행하지 않으며 별도 요청 시 진행**)

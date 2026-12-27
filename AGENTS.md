# AGENTS.md — AI 콘텐츠 스튜디오 워크스페이스 최상위 에이전트 규칙

이 워크스페이스는 **조사 → 분석 → YouTube Shorts(9:16, 1080x1920, 30fps) · SNS 인스타툰/웹툰 · 실전 카드뉴스(`/auto-comic`) 생성 → `publish_pack` 배포 표준화**까지 아우르는 올인원 AI 콘텐츠 스튜디오 전용 공간입니다. (유튜브/SNS 자동 업로드는 추후 연동)

## 1. 워크스페이스 로컬 격리 및 외부 쓰기 금지
- 글로벌 설치·전역 설정(`~/.gemini/`, 전역 `agy plugin install`, 전역 `pip`, Chrome 기본 다운로드 폴더 변경)을 절대 수행하지 않는다.
- 모든 가상환경(`.venv`), 규칙, 스킬, 코드, 데이터, 산출물은 현재 워크스페이스 루트(`.`) 내부에만 생성한다.
- **허용된 외부 접근 예외 (아래 2가지만 허용)**:
  1. Windows/기타 OS에서 `scripts/flow_download_sync.py`가 `CHROME_DOWNLOAD_DIR`(기본 `~/Downloads`)에서 방금 완료된 신규 세로 Flow `.mp4`를 감지·검증해 `runs/{run_id}/04_assets/flow_inbox/`로 자동 이동(`shutil.move`)하는 경우 (macOS는 브라우저 다운로드 후 사용자가 `flow_inbox/`로 수동 이동하고 `verify-inbox`로 검증)
  2. Obsidian LLM Wiki 동기화를 위해 `.env` 및 `.agents/rules/localrule.md`에 설정된 `OBSIDIAN_WIKI_DIR` 내부 마크다운 문서를 갱신하는 경우
- 모든 경로·상수·모델명·예산은 `scripts/config.py` 단일 출처(SSOT)에서 관리하며 `Path(__file__).resolve().parent.parent` 기준으로 동적 계산한다.

## 2. 리소스 및 비용 분업
- **Antigravity 구독 ($0)**: 기획, 대본, 코드 작성, 키프레임/앵커 시트(`generate_image`), `/browser` 조작
- **YouTube Data API v3 ($0)**: 채널·키워드·URL 영상 메타데이터 수집
- **AI Pro 월 $10 크레딧 (로컬 월 $9.00 소프트 컷)**: Gemini URL 프레임 해부, 일관성 QA, Omni 영상 생성
- **로컬 실행 ($0)**: TTS, Whisper 자막 타임스탬프, FFmpeg 합성, 규격 QA

## 3. Step 0(캐릭터 온보딩) & Gate 0 — 통합 4단계 순차 대화 필수
- `/auto-shorts` 또는 `/auto-comic` 호출 시 제작 스크립트를 선행 실행하지 않는다.
- **단계별 순차 질문 원칙 (필수)**: 한 번에 여러 단계를 몰아 묻지 말고 `Step 0 → Gate 0-A → Gate 0-B → Gate 1`을 **1턴 1단계씩** 질문·확정한 뒤 다음 단계로 넘어간다. (사용자가 먼저 여러 항목을 한꺼번에 입력한 경우 이미 확정된 단계는 중복 질문 없이 건너뛴다.)
- **Step 0 (기본 메인 캐릭터 IP 확인)**: `python -m scripts.character_forge list`로 잠긴 캐릭터 존재 여부를 확인한다. 비어 있으면 생성·잠금(`character_forge create`)을 먼저 유도한다 (`info_cardnews` 매거진/오브젝트 전용은 건너뛰기 가능). 이미 잠긴 캐릭터가 있으면 별도 질문 없이 Gate 0-A로 진행한다.
- **Gate 0-A (공통 뼈대 — 1턴)**:
  - 콘텐츠 목적(`영상` | `스토리` | `정보` | `마케팅`) & 전개 방식(**`단편` `runs/singles/{slug}`** | **`시리즈` `runs/series/{series_id}/ep{NN}_{slug}`**, `series_manager list`·`context`·`next-run-id`로 직전 화 떡밥 연결 및 중복 방지)
  - **캐릭터 자동 규칙**: **단편**은 잠긴 기본 메인 캐릭터를 자동 적용 (매거진/오브젝트 전용·명시 시만 제외). **시리즈**는 기존 시리즈면 `anchor_ids`를 자동 승계하고, 신규 시리즈면 Gate 0-B에서 잠긴 캐릭터 목록 선택 또는 신규 생성(`character_forge create`) 후 진행한다.
  - 제작 포맷: `쇼츠(auto-shorts)` | `스토리툰(story_webtoon)` | `카드뉴스(info_cardnews)` | `OSMU 세트(osmu_twin)`
  - 주제 방식: `A` 벤치마크(`@핸들` / `keyword:` / URL) / `B` 직접 주제 입력 / `C` 정밀 데이터(`opendart:` 기업 공시·재무 / `policy:` 정부 신규 정책 → `fact_data`)
- **Gate 0-B (포맷별 맞춤 옵션 — 1턴, 해당 항목만 질문)**:
  - 공통: **타겟 독자 · 말투 톤** · **CTA 목표**(`저장`/`공유`/`팔로우`/`cta_target`) · Gate 1 대본 선검수(`$0`, 기본 ON) · `blog_post.md` & Base64 HTML/PDF 미리보기(`blog_preview_pdf.py`) 여부
  - 쇼츠: 영상 생성 방식(`1` `image_motion` / `2` `google_flow` / `3` `omni_api` / `4` `hybrid_flow` / `5` `hybrid_omni`, **엔진 임의 혼합 금지**: `omni_api` 요청 시 임의로 `hybrid_omni`로 축소하지 않고 비용 비교 후 확정) · 비주얼 화풍 6종(`VisualStyle`: `photorealistic`/`pixar_3d`/`webtoon_2d`/`anime`/`clay_miniature`/`cyber_neon`) · Raw 참조 이미지 · `benchmark_auto`/`바로생성`
  - 스토리툰: 잠긴 캐릭터 IP(`locked_anchor_id`) · 화풍 · 비율(`4:5`/`1:1`) · 페이지 수(`6~8p`)
  - 카드뉴스: 테마(`magazine_note` 매거진·형광펜·포스트잇 `$0` | `chat_ui` 아이폰 알림·캐릭터 카톡방 `$0` | `dark_fintech`) · 킬러 컷(`receipt` 실물 영수증 + `cheat_sheet` 2×2 1장 요약) · 강조 포인트 컬러 · 비율(`4:5`/`1:1`)
- 확정 결과를 `runs/{run_id}/00_run_config.json` 또는 `comic_storyboard.json`에 저장한다.

## 4. Flow 로그인 선행 원칙 (절대 생략 금지)
- `google_flow`, `hybrid_flow` 또는 Flow 기반 부분 패치 명령을 받으면, 어떠한 `/browser` 조작이나 Flow 작업도 시작하기 전에 반드시 사용자에게 다음을 안내하고 대기한다.
  - `FLOW_BASE_URL` 로그인 및 CAPTCHA 통과 완료 여부
  - Chrome **"다운로드 전에 저장 위치 확인"** 설정 OFF 여부
- `"바로생성"` 옵션을 선택한 경우에도 이 1회 로그인 확인은 **절대 생략하지 않는다.**
- 사용자가 `"로그인 완료"`를 답하면 즉시 아래 명령으로 `runs/{run_id}/run_state.json`에 `flow_login_confirmed=true`를 기록하며, 동일 `run_id`의 후속 배치에서는 재질문하지 않는다.
  ```bash
  python -m scripts.flow_download_sync confirm-login --run-id {run_id}
  ```
- 실행 중 로그인 화면·CAPTCHA가 재노출되면 즉시 아래 명령으로 `flow_login_confirmed=false`로 되돌리고 모든 `/browser` 작업을 중단한 뒤 재로그인을 요청한다.
  ```bash
  python -m scripts.flow_download_sync reset-login --run-id {run_id}
  ```
- `scripts/flow_download_sync.py`의 `snapshot` / `collect`(Windows) 및 `prepare-inbox` / `verify-inbox`(macOS) 역시 코드 레벨에서 `flow_login_confirmed == True`를 이중 검증한다.

## 5. 전체 실행 순서
1. **Step 0 → Gate 0-A → Gate 0-B (순차 대화)**: 메인 캐릭터 확인 → 공통 뼈대(목적·단편/시리즈·포맷·주제) → 포맷별 맞춤 옵션(타겟·CTA·화풍/테마·미리보기) 확정 → `00_run_config.json` 또는 `comic_storyboard.json` 저장
2. **Flow 로그인 선행 확인** (`requires_flow()`가 `True`인 경우 필수)
3. **Step A (`anchor-forge` / `character_forge`)**: 단일 이미지 정규화 또는 텍스트 기반 메인 캐릭터(IP) 시트 생성·잠금(`assets/locked_anchors/`)
4. **Step 1 (`01_collect/`)**: 3분기 수집 (`@핸들` / `keyword:` / URL) 또는 정밀 데이터(`fact_collector.py`) + 심층 리서치
5. **Step 2 (`02_analyze/`)**: 인기 쇼츠 훅 마이닝(`hook_miner.py`) + Gemini 분석 및 텍스트 폴백
6. **Step 3 (`step3-storyboard` / `step_comic_validate`)**: 스토리보드 작성 및 검증기(`step3_validate` 또는 `step_comic_validate`) **ALL PASS** 확보 (시리즈 시 `series_manager context` 반영)
7. **Gate 1 (기본 필수 — `$0` 대본 선검수)**: 이미지/Omni 생성 비용 사용 전 대본·반전·팩트 표 확인 (`"바로생성"` 명시 시에만 생략, `benchmark_auto` 시 생략 불가)
8. **Step 4 (생성·시각 QA·미리보기 마감)**:
   - 쇼츠: Audio-First TTS(또는 `omni_api` 네이티브 오디오) → 영상/이미지 생성(`locked_anchor_id` 자동 참조) → `xfade`·`tpad` 끝 끊김 방지 + ASS 2줄 투톤 제목/반투명 자막 합성 → 2중 QA + `05_contact_sheet.jpg`
   - 웹툰/카드뉴스: `step_comic.py` (`story_webtoon` 2컷 분할 / `info_cardnews` 3종 테마 `magazine_note`·`chat_ui`·`dark_fintech` × 6종 레이아웃) → `contact_sheet.jpg` + `webtoon_scroll.jpg` 시각 검수
   - 공통 마감: 시리즈 실행 시 `series_manager add-episode` 누적 + 필요 시 `06_publish/publish_pack.json`·`blog_post.md` 및 `blog_preview_pdf.py`(Base64 내장 HTML/PDF 미리보기) 생성 (**`/browser` 자동 배포는 제작 단계에서 실행하지 않고 추후 별도 요청 시 진행**)

## 6. 운용 원칙
- **쇼츠 1편당 새 채팅 세션**을 사용한다.
- 수정 요청 시 `locked: true` 컷은 캐시를 재사용하고, 지정된 컷만 부분 패치한다.
- 예외를 `except Exception: pass`로 무음 처리하지 않는다. 예상 오류만 명시적으로 처리하고 실패 사유를 출력한다.

## 7. 보안 규칙(`.agents/rules/localrule.md`) · 신규 PC 자동 세팅 · 문서·위키 동기화 원칙
- **2계층 규칙 분리 원칙**:
  - `AGENTS.md`는 Git으로 공유되는 **공용 가이드**이며, 개인 PC 절대 경로·시크릿을 포함하지 않는다.
  - `.agents/rules/localrule.md`(`trigger: always_on`)는 **PC 전용 로컬 규칙**(`.gitignore` 제외)이며, 현재 PC의 외부 허용 경로(`OBSIDIAN_WIKI_DIR` 등)와 보안 규칙을 보관한다.
- **신규 PC 자동 세팅 가이드 (`git clone` 직후)**:
  - 현재 PC에 `.agents/rules/localrule.md`가 없다면, 에이전트는 `doc/bootstrap_prompt.md`를 먼저 읽고 실행 전 폴더·권한 사전 확인(Pre-flight Gate)을 거친 뒤 현재 PC에 맞는 `.agents/rules/localrule.md`(`trigger: always_on`) 생성, `.venv` 설치(`requirements.txt`), 로컬 기본 자산 자동 세팅 및 검증(`python -m scripts.step0_check --bootstrap-assets`: 무료 상업용 한글 폰트 다운로드 + 로컬 FFmpeg 기본 BGM/SFX 자동 생성)을 안내·수행한다.
  - `step0_check` 통과 직후에는 첫 영상/웹툰 제작 전에 **스튜디오 온보딩 3단계**(① 메인 캐릭터 IP 생성·잠금 `character_forge`, ② 선택적 첫 시리즈/채널 정체성 `series_manager`, ③ 선택적 주력 키워드 인기 훅 초기 시딩 `hook_miner`)를 먼저 유도한다.
- 에이전트는 Antigravity가 자동 로드하는 `.agents/rules/localrule.md`(`trigger: always_on`)의 보호 파일 접근 금지 규칙을 항상 준수한다:
  - `.env` 읽기·출력·커밋·수정 절대 금지 (`.env.example`만 참조/수정)
  - 사용자의 명시적 지시 없이 `AGENTS.md` 및 `.agents/rules/localrule.md` 수정·삭제 금지
  - API 키·시크릿을 코드·채팅·문서·위키에 노출 금지
- 아래 **세팅·설치·설정 변경 트리거** 중 하나라도 발생하면, 별도 요청 없이도 작업 완료 시 아래 2종을 반드시 함께 최신화한다:
  - 트리거: 패키지 설치/업그레이드/제거, `.env.example` 키 변경, 디렉터리·`config.py`·스키마 변경, 규칙·스킬·`step0_check.py` 변경, 외부 도구 설정
  1. `doc/bootstrap_prompt.md`: 어느 PC·새 프로젝트에서든 재현 가능하도록 **개인 절대 경로·현재 프로젝트 고유값·시크릿 없이** 범용 템플릿으로 최신화
  2. Obsidian LLM Wiki (`OBSIDIAN_WIKI_DIR`): Karpathy LLM Wiki 패턴에 따라 관련 `wiki/*.md`, `wiki/index.md` 갱신 및 `wiki/log.md` 이력 추가

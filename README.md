# creator-autopilot

**조사 → 분석 → YouTube Shorts(9:16) · SNS 인스타툰/웹툰 · 실전 정보 카드뉴스 생성 → `publish_pack` 배포 표준화**까지 아우르는 1인 AI 콘텐츠 스튜디오 자동화 파이프라인입니다.

> 유튜브·인스타그램·스레드·블로그 자동 업로드는 추후 연동을 위해 표준 계약(`06_publish/publish_pack.json`, `blog_post.md`)까지 구축되어 있습니다.

---

## 핵심 기능

### 1. YouTube Shorts 파이프라인 (`/auto-shorts`)
- **수집 & 팩트 체크**: YouTube 3분기(`@핸들` / `keyword:` / URL) 수집 + OpenDART 공시·재무 / 무료 정책 뉴스 RSS(`fact_collector.py`)
- **인기 훅 마이닝 & 장르 자동 판별**: `hook_miner.py`로 주제별 인기 쇼츠 훅을 누적·참조하고, `GenreProfile`(`info` / `senior` / `review` / `breaking` / `story`)로 TTS 속도·피치·자막 크기·BGM 덕킹·진행 게이지 바·줌 교차 모션을 자동 최적화
- **비주얼 화풍 6종(`VisualStyle`)**: `photorealistic`(실사화), `pixar_3d`(3D 애니), `webtoon_2d`(한국 웹툰 2D), `anime`(감성 애니), `clay_miniature`(클레이), `cyber_neon`(사이버 네온 3D)
- **생성 엔진**: `image_motion` (`gemini-nano-banana-3`, 폴백 `gemini-3.1-flash-image`), `google_flow` / `hybrid_flow` (OS별 분기 회수: macOS 수동 이동 / Windows 자동 회수), `omni_api` / `hybrid_omni` (`gemini-omni-1.2-flash` Interactions API 연속 영상 · 3컷 체인 리셋 · 끝 프레임 체이닝 · 엔진 임의 혼합 금지)
- **합성 & QA**: `xfade` 전환 + `tpad` 끝 끊김 방지 + YouTube Shorts 상단 Safe Zone(`240px`) 2줄 대형 투톤 `TopBanner` + 반투명 자막 박스(`BorderStyle=3`) + 3트랙 오디오 믹싱(또는 `omni_api` 네이티브 오디오) + `ffprobe` 2중 QA & `05_contact_sheet.jpg`

### 2. SNS 웹툰 & 실전 카드뉴스 파이프라인 (`/auto-comic`)
- **트랙 A — `story_webtoon` (공감·공유용)**: 6~8페이지(10컷+), 1페이지 2컷 수직 분할, 2인 티키타카, 감정별 말풍선(`speech` / `shout` / `thought`), 입체 효과음(`sfx_text`), 고대비 하단 티저 바(`NEXT >` / `SAVE!`)
- **트랙 B — `info_cardnews` (저장·유입용)**: 6~8페이지, **3종 테마(`CardTheme`)**(`magazine_note` 밝은 크림 종이·형광펜·포스트잇 **\$0** / `chat_ui` 아이폰 잠금화면 알림·캐릭터 카톡방 **\$0** / `dark_fintech` 다크 네이비 기본) × **6종 레이아웃(`CardLayout`)**(`compare` / `warning_ox` / `big_stat` / `checklist` / `receipt` 실물 영수증 / `cheat_sheet` 2×2 1장 요약표), 숫자·`'강조어'` 인라인 컬러 하이라이트
- **OSMU 트윈(`osmu_twin`) & 세로 스크롤본**: 동일 주제로 웹툰 + 카드뉴스 동시 제작 및 네이버/카카오 웹툰식 `webtoon_scroll.jpg` 자동 출력
- **품질 게이트**: `step_comic_validate.py` **`[ALL PASS]`** + Gate 1 대본 선검수(`$0`) 통과 전 이미지 생성 차단

### 3. 스튜디오 코어 (IP · 시리즈 기억 · 배포 표준)
- **메인 캐릭터(IP) 포지 (`character_forge.py`)**: 텍스트로 채널 고정 캐릭터 시트(`sheet.jpg`)와 말투·성격 카드(`character_card.json`)를 `assets/locked_anchors/`에 잠그고 쇼츠·웹툰·Omni 1컷에 자동 참조
- **시리즈 연재 기억 (`series_manager.py`)**: `data/series/{series_id}.json`에 목적(`video`/`story`/`info`/`marketing`), 포맷, 직전 화 떡밥, 이미 다룬 팩트, 마케팅 `cta_target`, 성과 피드백(`views`/`likes`/`saves`/`shares`)을 누적해 다음 화 기획 시 중복 방지·떡밥 연결
- **배포 표준 계약 (`schemas/publish_pack.py`)**: `runs/{run_id}/06_publish/publish_pack.json` 및 `blog_post.md` 규격 정의
- **블로그 미리보기 (`scripts/blog_preview_pdf.py`)**: `blog_post.md` 이미지 마커를 Base64 Data URI로 인라인 내장한 단일 `blog_preview.html` 및 Chrome headless 기반 `blog_preview.pdf` 생성 (외부 pip 0건)
- **2계층 보안 & 이식성**: `AGENTS.md`(Git 공용, 무경로/무시크릿) vs `.agents/rules/localrule.md`(PC 로컬 전용, `.gitignore` 제외)

---

## 제작 진행 가이드 (영상 · 웹툰 · 카드뉴스 공통 4단계)

> **순차 대화 원칙**: 한 번에 여러 단계를 몰아 묻지 않고 **현재 단계 1개씩** 질문·확정하며 진행합니다. (사용자가 먼저 여러 항목을 입력하면 확정된 단계는 건너뜁니다.)

| 단계 | 확정 항목 | 비고 |
| :--- | :--- | :--- |
| **Step 0** | 기본 메인 캐릭터(IP) 확인 (`character_forge list`) | 비어 있을 때만 생성 유도; 이미 있으면 바로 Gate 0-A 진행 |
| **Gate 0-A (공통)** | 목적 · 단편(`singles` = **기본 메인 캐릭터 자동**)/시리즈(`series` = **캐릭터 선택·승계**) · 포맷 · 주제 | `series_manager list`/`context`/`next-run-id` 연동 |
| **Gate 0-B (맞춤)** | **타겟 독자/말투 · CTA** + *(쇼츠)* 엔진·화풍·참조 / *(스토리툰)* IP·화풍·비율 / *(카드뉴스)* 테마(`magazine_note`·`chat_ui`·`dark_fintech`)·영수증/치트시트·포인트 컬러 + **PDF 미리보기 여부** | 선택한 포맷 항목만 질문 |
| **Gate 1 → 생성·마감** | **`$0` 대본 선검수** → 검증기 `ALL PASS` → 생성 → 콘택트 시트/`webtoon_scroll.jpg`/Base64 HTML·PDF 미리보기 검수 | **`/browser` 배포는 별도 요청 시 진행** |

---

## 디렉터리 구조

```text
.
├── .agents/
│   ├── rules/
│   │   └── localrule.md          # PC 전용 자동 로드 규칙 (.gitignore 제외)
│   └── skills/                   # 로컬 에이전트 스킬 6종
│       ├── auto-shorts/          # YouTube Shorts 오케스트레이션
│       ├── auto-comic/           # SNS 웹툰/카드뉴스 오케스트레이션
│       ├── anchor-forge/         # 단일 이미지 정규화·잠금
│       ├── step3-storyboard/     # 스토리보드 작성·검증 루프
│       ├── flow-browser/         # Google Flow / Flow Music 회수
│       └── publish-browser/      # /browser 선행 로그인 게이트 반자동 배포
├── doc/
│   └── bootstrap_prompt.md       # 신규 PC 범용 원샷 세팅 프롬프트
├── schemas/                      # Pydantic 데이터 계약 (SSOT)
│   ├── anchor.py                 # AnchorPack · CharacterCard
│   ├── comic.py                  # ComicStoryboard · SubPanel · InfoRow
│   ├── fact_pack.py              # OpenDART · 정책 뉴스 팩트 계약
│   ├── publish_pack.py           # SNS · 블로그 배포 표준 계약
│   ├── run_config.py             # Gate 0 RunConfig
│   ├── run_state.py              # 실행 상태 · Flow 로그인 잠금
│   ├── series.py                 # SeriesPlan · EpisodeRecord · Metrics
│   └── storyboard.py             # Shorts Storyboard 계약
├── scripts/                      # 실행 모듈 & 검증기
│   ├── config.py                 # 경로 · 상수 · GenreProfile · VisualStyle SSOT
│   ├── step0_check.py            # 무과금 환경 검증 · --bootstrap-assets · 온보딩 안내
│   ├── character_forge.py        # 메인 캐릭터(IP) 생성·잠금 CLI
│   ├── series_manager.py         # 시리즈(연재 기억) 관리자 CLI
│   ├── fact_collector.py         # OpenDART · 정책 뉴스 RSS 수집기
│   ├── hook_miner.py             # YouTube 인기 쇼츠 훅 마이너
│   ├── flow_download_sync.py     # OS별 Flow 영상/음악 회수 및 검증
│   ├── step1_collect.py          # Step 1 벤치마크 수집
│   ├── step2_analyze.py          # Step 2 인기 훅 + Gemini 분석
│   ├── step3_validate.py         # Step 3 쇼츠 스토리보드 엄격 검증기
│   ├── step4_audio.py            # Step 4 Audio-First TTS · ASS 투톤 자막
│   ├── step4_image.py            # Step 4 Gemini 이미지 생성기
│   ├── step4_omni.py             # Step 4 Gemini Omni Interactions API 생성기
│   ├── step4_render.py           # Step 4 FFmpeg 합성 · xfade/tpad · QA
│   ├── step_comic_validate.py    # 만화/카드뉴스 대본 밀도·글리프 검증기
│   ├── comic_themes.py           # 모던 카드뉴스 테마 렌더러 (magazine_note · chat_ui, $0)
│   ├── blog_preview_pdf.py       # blog_post.md → Base64 HTML + Chrome headless PDF 미리보기
│   └── step_comic.py             # 만화/카드뉴스 합성 · 세로 스크롤본 생성기
├── tests/                        # 단위 테스트 스위트
├── assets/                       # 로컬 폰트·BGM·SFX·잠긴 앵커 (.gitignore 제외)
├── data/                         # 시리즈 기억(series/)·훅 라이브러리 (.gitignore 제외)
├── runs/                         # 실행 산출물 (.gitignore 제외)
│   ├── singles/                  # 단편 산출물
│   └── series/{series_id}/       # 시리즈 회차별 연속 산출물 (ep01_..., ep02_...)
├── AGENTS.md                     # 워크스페이스 공용 에이전트 규칙
├── channel_bible.md              # 쇼츠 · 웹툰 · 카드뉴스 제작 규격
├── pyproject.toml                # pytest 설정
├── requirements.txt              # Python 의존성
└── .env.example                  # 환경변수 키 템플릿
```

---

## 빠른 시작 (macOS / Windows / Linux)

### 1. 저장소 클론 및 가상환경 설치
```bash
git clone https://github.com/feoreze-wq/creator-autopilot.git
cd creator-autopilot

python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. 환경변수 설정
`.env.example`을 `.env`로 복사한 뒤 사용하는 API 키와 `OBSIDIAN_WIKI_DIR` 경로를 입력합니다.
```bash
cp .env.example .env
```
- **필수**: `YOUTUBE_API_KEY`, `GEMINI_API_KEY`
- **선택**: `OPENDART_API_KEY` (기업 공시·재무 팩트 수집용), `OBSIDIAN_WIKI_DIR` (위키 자동 동기화용)

### 3. 기본 자산 자동 세팅 & 환경 검증 (1명령)
```bash
python -m scripts.step0_check --bootstrap-assets
```
- 무료 상업용(OFL) 한글 폰트 3종(`Pretendard-Bold`, `BlackHanSans`, `DoHyeon`) 자동 다운로드
- 로컬 FFmpeg 기본 BGM/SFX 자동 생성
- 환경 검증 **`18/18 PASS`** 후 `[NEXT ONBOARDING]`으로 메인 캐릭터·첫 시리즈 생성 안내

> 새 PC에서 폴더·권한 점검과 `.agents/rules/localrule.md` 생성까지 한 번에 진행하려면 `doc/bootstrap_prompt.md`를 에이전트에 그대로 전달하세요.

---

## 사용 예시

### Step 0 — 메인 캐릭터(IP) 및 시리즈 관리
```bash
# 잠긴 메인 캐릭터 확인 / 신규 생성
python -m scripts.character_forge list
python -m scripts.character_forge create \
  --anchor-id kim_semu --name "김세무" \
  --prompt "sassy chubby orange tabby cat wearing tiny round glasses" \
  --role "팩트폭격 세무 냥이" --visual-style webtoon_2d

# 시리즈 확인 / 생성 / 다음 화 컨텍스트 로드
python -m scripts.series_manager list
python -m scripts.series_manager create \
  --series-id tax_2027 --title "2027 내 통장 지키기" \
  --purpose info --format osmu_twin --anchors kim_semu
python -m scripts.series_manager context --series-id tax_2027
python -m scripts.series_manager next-run-id --series-id tax_2027 --slug card_25pct
```

### 쿠팡 파트너스 상품 마케팅 (`/auto-comic` · `/auto-shorts` 주제 `D`)
```bash
# 승인 전(수동 모드): CSV(name,affiliate_url,category,target_user,pros,cons,price_note,is_rocket,tested)
python -m scripts.coupang_partners import-csv --run-id singles/my_pick --file products.csv
# 승인 후(Open API, .env에 COUPANG_ACCESS_KEY/SECRET_KEY): 수집 + 공식 딥링크 변환
python -m scripts.coupang_partners collect --run-id singles/my_pick --mode search --keyword "무선청소기" --limit 5
# 대가성 문구·공식 링크·인포크 항목 반영 + 가이드라인 검수(위반 시 저장 거부)
python -m scripts.coupang_partners apply --run-id singles/my_pick
python -m scripts.coupang_partners check --file runs/singles/my_pick/06_publish/blog_post.md
```
> 쿠팡 페이지 크롤링은 약관 위반이라 지원하지 않습니다. Open API 키는 파트너스 실적 15만 원 승인 후 발급되며, 시간당 한도(검색 10회/기타 100회)는 90%에서 자체 중단합니다.

### YouTube Shorts 제작 (`/auto-shorts`)
```bash
python -m scripts.step1_collect --run-id <run_id>
python -m scripts.step2_analyze --run-id <run_id>
python -m scripts.step3_validate --run-id <run_id>
python -m scripts.step4_image --run-id <run_id>
python -m scripts.step4_omni --run-id <run_id>          # 또는 --full-omni
python -m scripts.step4_audio --run-id <run_id>
python -m scripts.step4_render --run-id <run_id>
```

### SNS 웹툰 · 실전 카드뉴스 제작 (`/auto-comic`)
```bash
python -m scripts.step_comic_validate --run-id <run_id>
python -m scripts.step_comic --run-id <run_id>
# 특정 컷 원화만 재성성 시:
python -m scripts.step_comic --run-id <run_id> --panels panel_03 --force
# 블로그 원고 → Base64 내장 HTML & PDF 미리보기 생성:
python -m scripts.blog_preview_pdf --run-id <run_id>
```

### 테스트 실행
```bash
pytest -v
```

---

## 향후 로드맵 (남은 개선사항 — 멀티채널 자동 배포)

현재 표준 계약(`06_publish/publish_pack.json`, `blog_post.md`) 및 `/browser` 선행 로그인 배포 스킬(`.agents/skills/publish-browser/SKILL.md`) 뼈대가 준비되어 있습니다.

| 단계 | 대상 채널 | 연동 방식 | 난이도 / 비고 |
| :--- | :--- | :--- | :--- |
| **Phase 3-A** | **YouTube Studio · Instagram · Threads · 네이버 블로그 · 티스토리** | `/browser` 선행 로그인 게이트 (`publish-browser` 스킬) | 🟢 즉시 가능 · 비용 `$0` (크롬 로그인 완료 → `"진행해"` → 자동 입력·`임시저장/비공개` 기본) |
| **Phase 3-B** | **YouTube Shorts · WordPress** (대량 스케일 시) | YouTube Data API v3 (`videos.insert`, 일 100건) · WordPress REST API | 🟢 공식 API 완전 자동 전환 |
| **Phase 3-B** | **Instagram · Threads** (대량 스케일 시) | Meta Graph/Threads API + 임시 공개 HTTPS URL(예: Cloudflare R2 무료 티어) | 🟡 비즈니스 계정 + Meta 앱 검수 필요 |
| **Phase 3-C** | **성과 루프 자동화** | 조회수·저장수 수집 → `series_manager record-metrics` | 🟢 고성과 훅·레이아웃 다음 화 기획에 자동 반영 |

---

## 보안 및 Git 정책
- `.env`, `.agents/rules/localrule.md`, `.venv/`, `runs/`, `data/`, `assets/fonts/`, `assets/audio/`, `assets/locked_anchors/` 및 미디어 확장자는 `.gitignore`로 엄격히 제외됩니다.
- 동일 채널 IP(`assets/locked_anchors/`, `data/series/`)를 다른 PC에서 이어 쓰려면 별도 비공개 백업/클라우드 드라이브로 동기화하세요.

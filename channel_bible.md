# Channel Bible — YouTube Shorts 제작 규격 (SSOT 참조)

이 문서는 모든 스토리보드·자막·오디오·QA 단계가 준수해야 하는 채널 공통 제작 규격입니다.
수치 상수의 코드 단일 출처(SSOT)는 `scripts/config.py`입니다.

## 0. 통합 제작 진행 가이드라인 (영상 · 웹툰 · 카드뉴스 공통)
- **단계별 순차 질문 원칙**: 한 번에 여러 단계를 몰아 묻지 말고 현재 단계(`Step 0 → Gate 0-A → Gate 0-B → Gate 1`) **1개만 질문·확정한 뒤** 다음 단계로 넘어간다. (사용자가 먼저 입력한 항목은 중복 질문 없이 스킵)
1. **Step 0 — 메인 캐릭터(IP) 확인**: `character_forge list` → 비어 있으면 생성·잠금 유도 (`info_cardnews` 매거진/오브젝트 전용은 생략 가능)
2. **Gate 0-A — 공통 뼈대 확정 (1턴)**: 목적(`영상`/`스토리`/`정보`/`마케팅`) · 전개(`단편 runs/singles/` vs `시리즈 runs/series/{series_id}/ep{NN}_{slug}/`) · 포맷 · 주제
3. **Gate 0-B — 포맷별 맞춤 옵션 (1턴)**:
   - 공통: **타겟 독자/말투 톤** · **CTA 목표** · Gate 1(`$0` 대본 선검수) · `blog_post.md` & Base64 HTML/PDF 미리보기(`blog_preview_pdf.py`) 여부
   - 쇼츠: 영상 엔진(임의 혼합 금지) · `VisualStyle` 화풍 · 참조 이미지 · (Flow 시 로그인 선행 확인)
   - 스토리툰: 잠긴 IP · 화풍 · 비율(`4:5`/`1:1`) · 페이지 수(`6~8p`)
   - 카드뉴스: 테마(`magazine_note` / `chat_ui` / `dark_fintech`) · 킬러 컷(`receipt` + `cheat_sheet`) · 포인트 컬러 · 비율
4. **Gate 1 (`$0` 대본 선검수) → 생성 & 미리보기 마감**: 검증기 **`ALL PASS`** + 사용자 승인 후 생성 → 콘택트 시트/스크롤본/PDF 미리보기 검수 → 시리즈 시 `series_manager add-episode` 누적 (**`/browser` 배포는 별도 단계로 분리**)

## 1. 영상 규격
- **해상도 / 비율**: 9:16 세로형 (`1080x1920`)
- **프레임레이트**: `30fps`
- **완성 길이**: `30~60초` (기본 목표 `40초`)
- **컷당 유효 길이**: `3.5~5.5초` (스키마 허용 범위 `2.0~8.0초`, 빠른 리듬 유지)
- **필수 훅**: `0~3초` 이내에 시선·질문·반전 중 하나로 이탈을 막는 강력한 훅 배치

## 2. 자막 및 텍스트 안전 규칙
- **언어 / 길이**: 한국어 자막 한 줄 최대 `12자`, 컷당 최대 `2줄`
- **세이프 존(Safe Zone)**:
  - 상단 `240px` 기준 2줄 대형 투톤 `TopBanner` 배치 (YouTube 상단 UI 회피, `0.18s` 팝인)
  - 하단 `360px` 영역 비움 (YouTube Shorts 제목/채널명/사운드 UI 회피)
  - 우측 `120px` 영역 비움 (좋아요/댓글/공유 버튼 UI 회피)
- **장르별 폰트 & 강조 규칙**: 무료 상업용 한글 폰트 3종(`Pretendard-Bold`, `Black Han Sans`, `Do Hyeon`)을 자동 매핑하며, `Black Han Sans` 배너·효과음에는 미지원 기호 가운뎃점(`·`) 대신 `/`를 사용한다. 본문 자막은 장르에 따라 반투명 다크 박스(`BorderStyle=3`)를 적용한다.
- **영상 생성 모델 내 한글 렌더링 금지**: Flow·Omni 등 영상 생성 프롬프트에는 한글 텍스트를 렌더링하지 않도록 명시하고, 모든 한글 자막은 로컬 Whisper 타임스탬프 기반 ASS 오버레이로 합성한다.
- **호감형 카피라이팅 & 강조**: 딱딱한 뉴스 문어체(`~라는 지적이 나옵니다`, `~할 예정입니다`)를 피하고, 친근한 구어체·공감 질문·손실회피 훅을 사용한다. 핵심 숫자+단위(`43조`, `2027년`)와 작은따옴표(`‘...’`) 키워드는 ASS에서 노란색으로 자동 하이라이트된다.
- **시니어 프리셋 (`senior`)**: TTS 속도 `-5%`, 초대형 자막 `86px`(한 줄 `8~10자` 권장), 잔잔한 BGM `-24dB` 덕킹을 자동 적용한다.
- **장르별 동적 자동 프로파일 (`GenreProfile`)**: 주제 키워드로 `info` / `senior` / `review` / `breaking` / `story`를 자동 판별해 TTS 속도·자막 분할(1.5~2초 리듬)·무음 제거·상단 진행 게이지 바·줌인/줌아웃 교차 모션을 자동 최적화한다.
- **고완시율 카피 공식**: 추상 정책명 대신 **내 지갑 숫자 환산**(*"월 100만 원 = 자산 3억 가치"*)을 쓰고, `7~10초` 지점에 **중반 마이크로 훅**(*"특히 마지막 혜택은 꼭 보세요"*), 마지막 컷은 첫 문장과 자연스럽게 이어지는 **루프 엔딩**으로 설계한다.

## 3. 오디오 3트랙 기준
1. **Track 1 — 나레이션(Narration)**: `-14 LUFS` 정규화
2. **Track 2 — 효과음(SFX)**: 스토리보드 `sfx_cue` 타임라인에 정확히 동기화
3. **Track 3 — 배경음악(BGM)**: 나레이션 구간 `-20dB` 자동 덕킹(sidechain/volume ducking)

## 4. 품질 및 일관성 기준
- 참조 이미지가 있는 경우 `Step A`에서 잠근 원본(`original_image_path`)과 앵커 팩(`locked_anchors`)을 1순위로 사용한다.
- `product` 자산은 미관측 각도(`rear_view`, `back_view`, `bottom_view`, `360_orbit`) 생성을 금지한다.
- 수정 요청 시 `locked: true` 컷은 재생성하지 않고 캐시를 재사용한다.

## 5. SNS 웹툰·카드뉴스 규격 (`/auto-comic`)
- **산출물 경로 분리**: 단편은 `runs/singles/{slug}/`, 시리즈는 `runs/series/{series_id}/ep{NN}_{slug}/` (하위 `story/` · `card_magazine/` · `card_chat/` + 회차 공통 `06_publish/`)로 관리한다.
- **캔버스 비율**: `4:5 (1080x1350, 인스타 피드 최적)` 또는 `1:1 (1080x1080)` + 네이버/카카오 웹툰식 세로 스크롤본(`webtoon_scroll.jpg`) 동시 출력
- **트랙 A (`story_webtoon` — 공감·공유용)**: 최소 `6페이지·10컷+`, 1페이지 2컷 수직 분할, 2인 티키타카, 감정 말풍선(`speech`/`shout`/`thought`) + 기울어진 효과음(`sfx_text`) + `NEXT >`/`SAVE!` 고대비 하단 티저 바, 훈계 엔딩 금지·반전 필수
- **트랙 B (`info_cardnews` — 저장·유입용)**: 최소 `6페이지`, **3종 테마(`CardTheme`)**(`magazine_note` 매거진·형광펜·포스트잇 \$0 / `chat_ui` 아이폰 알림·캐릭터 카톡방 \$0 / `dark_fintech` 다크 네이비 기본) × **6종 레이아웃(`CardLayout`)**(`compare`/`warning_ox`/`big_stat`/`checklist`/`receipt`/`cheat_sheet`), 숫자·`'강조어'` 인라인 컬러 하이라이트
- **품질 게이트**: 이미지 생성 전 `step_comic_validate` **`[ALL PASS]`** + Gate 1 대본 선검수(`$0`) 필수, 완료 후 `06_publish/publish_pack.json`·`blog_post.md` 및 `blog_preview_pdf.py`(Base64 인라인 HTML + PDF 미리보기) 연동 가능

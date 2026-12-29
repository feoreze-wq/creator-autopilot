---
name: auto-comic
description: SNS용 인스타툰/캐러셀 만화(4:5 1080x1350 또는 1:1 1080x1080) 제작 파이프라인 스킬. 심층 조사·대본 품질 검증(step_comic_validate)·Gate 1 선검수를 거친 뒤 AI 순수 그림 + Pillow 한글 말풍선/카드뉴스를 자동 합성한다.
---

# auto-comic

## 1. 호출 즉시 규칙 — 통합 4단계 대화형 흐름 (Step 0 → Gate 0-A → Gate 0-B)
- **단계별 순차 질문 원칙 (필수)**: 한 번에 여러 단계를 몰아 묻지 말고 현재 단계(`Step 0 → Gate 0-A → Gate 0-B → Gate 1`) **1개만 질문·확정한 뒤** 다음 단계로 넘어간다. (단, 사용자가 먼저 여러 항목을 한꺼번에 입력한 경우 이미 확정된 단계는 중복 질문 없이 건너뛴다.)
- **Step 0 (기본 메인 캐릭터 IP 확인)**: 먼저 `python -m scripts.character_forge list`로 채널 메인 캐릭터(IP) 존재 여부를 확인한다. 비어 있으면 `story_webtoon` / `chat_ui` 제작 전 **메인 캐릭터 생성·잠금(`character_forge create`)을 먼저 유도**한다 (`info_cardnews` 오브젝트·매거진 전용은 건너뛰기 가능). 이미 있으면 바로 Gate 0-A로 진행한다.
- **Gate 0-A (공통 뼈대 확정 — 1턴)**:
  - 콘텐츠 목적(`스토리` | `정보` | `마케팅`) & 전개 방식(**`단편` `runs/singles/{slug}`** | **`시리즈` `runs/series/{series_id}/ep{NN}_{slug}/{story|card_magazine|card_chat}`**, `series_manager list`·`context`·`next-run-id` 활용; 회차 공통 배포 팩은 `ep{NN}_{slug}/06_publish/`)
  - **캐릭터 규칙**: 단편은 기본 메인 캐릭터 자동 적용(`info_cardnews` 오브젝트/매거진 전용 제외). 시리즈는 기존 `anchor_ids` 자동 승계(신규 시리즈는 Gate 0-B에서 캐릭터 선택/신규 생성 후 진행).
  - 제작 트랙: `story_webtoon`(2컷 수직 분할 2인 티키타카) | `info_cardnews`(실전 정보형) | `osmu_twin`(동일 주제 웹툰+카드뉴스 세트) | `hybrid`
  - 주제 (일반 주제 또는 **`D` 상품 추천(쿠팡 파트너스)**: 승인 전 `python -m scripts.coupang_partners import-csv`, 승인 후 `collect`로 `product_pack.json` 확보 → 목적 `마케팅`, 카드뉴스 테마 `magazine_note`(`receipt`/`cheat_sheet`) 권장, 상품별 장점·**아쉬운 점**·추천 대상 포함, 가격 단정 금지. 제작 후 `coupang_partners apply`로 대가성 문구·공식 링크·인포크 항목 반영 및 가이드라인 검수 통과 필수. 쿠팡 페이지 크롤링·무단 캡처 금지)
- **Gate 0-B (트랙 맞춤 옵션 — 1턴, 해당 항목만 질문)**:
  - **타겟 독자 · 말투 톤**(예: 2030 직장인 / 신혼·육아 / 5060 시니어 / 직설 요약형) + **CTA 목표**(저장 / DM 공유 / 팔로우·다음 화 예고 / 마케팅 링크 `cta_target`)
  - **카드뉴스(`info_cardnews`/`osmu_twin`)**:
    - 테마(`card_theme`): `magazine_note`(매거진 노트 · 형광펜 · 포스트잇, **\$0**) | `chat_ui`(아이폰 잠금화면 알림 · 캐릭터 카톡방, **\$0**) | `dark_fintech`(다크 네이비 + 표지 3D 오브젝트)
    - 킬러 컷: **실물 영수증(`receipt`)** + **2×2 1장 요약 치트시트(`cheat_sheet`)** 포함 여부 (기본 ON 권장)
    - 강조 포인트 컬러(`accent_color_hex`: 자동 추천 또는 지정) · 비율(`4:5` `1080x1350` | `1:1` `1080x1080`) · 페이지 수(`6~8p`)
  - **스토리툰(`story_webtoon`)**: 잠긴 캐릭터 IP(`locked_anchor_id`) · 화풍(`webtoon_2d`/`pixar_3d`/`anime`/`clay_miniature`/`photorealistic`) · 비율(`4:5`/`1:1`) · 페이지 수(`6~8p`)
  - **공통 미리보기 옵션**: Gate 1 대본 선검수(`$0`, 기본 ON) · 블로그 원고(`blog_post.md`) & **Base64 HTML/PDF 미리보기(`blog_preview_pdf.py`)** 생성 여부
- 확정 결과를 `runs/{run_id}/comic_storyboard.json`(`schemas/comic.py` 계약)에 저장한다.

## 2. 필수 제작 흐름 (대본 실패 시 이미지 비용 \$0 차단)
1. **Step 1 (심층 조사 & 기획)**:
   - 모든 기획 전 **`app/doc/storycraft_guide.md`**(Part 1 공통 3대 나침반 + Part 3 Track B 웹툰 호흡형 + Part 5 `5줄 블루프린트` & `자가 탈락 필터 5문항`)를 먼저 통과한다.
   - `info_cardnews`: 헤드라인 요약 금지. 반드시 **구간별 실제 계산 수치 + 대부분이 놓치는 함정/예외 조건 + 자격 요건 + 정확한 신청 경로/서류**를 먼저 조사한다.
   - `story_webtoon`: 뻔한 클리셰·훈계성 엔딩 금지. 반드시 **소름 돋는 현실 디테일 3개 이상 + 예상 밖 반전(Plot Twist) 또는 댓글 논쟁 엔딩**을 설계한다.
2. **Step 2 (대본 작성 & 자동 검증)**:
   - `runs/{run_id}/comic_storyboard.json` 작성 후 아래 검증기를 실행해 **`[ALL PASS]`**를 확보한다:
     ```bash
     python -m scripts.step_comic_validate --run-id {run_id}
     ```
3. **Gate 1 (대본 선검수 — 필수)**:
   - **이미지를 1장도 생성하기 전에** 전체 6~8페이지 대본·반전·팩트 표를 사용자에게 텍스트로 먼저 보여주고 승인받는다. (사용자 OK 전 `step_comic` 실행 금지!)
4. **Step 3 (이미지 생성 & 시각 QA)**:
   ```bash
   python -m scripts.step_comic --run-id {run_id}
   ```
   - `runs/{run_id}/02_final_panels/contact_sheet.jpg` 및 `webtoon_scroll.jpg`를 열어 텍스트 겹침·글리프 깨짐·캐릭터 일관성을 검수한다.
   - 문구/레이아웃만 수정할 때는 `--force` 없이 **\$0 재합성**, 특정 컷 원화만 다시 뽑을 때는 `--panels panel_03 --force`로 부분 패치한다.
   - 블로그 원고(`blog_post.md`) 포함 시 `python -m scripts.blog_preview_pdf --run-id {run_id}`로 Base64 내장 `blog_preview.html` 및 `blog_preview.pdf`를 생성해 미리보기 검수 후 종료한다. 시리즈 실행 시 `series_manager add-episode`를 누적한다. (**SNS/블로그 `/browser` 자동 배포는 제작 단계에서 실행하지 않고 별도 요청 시 진행**)

## 3. 작성 원칙
- `visual_prompt`는 **영문 전용**, 텍스트/말풍선/워터마크 금지(`no text, no speech bubbles, no watermarks`).
- `headline_*`, `hero_stat`, `sfx_text`(`BlackHanSans`)에는 미지원 기호 가운뎃점(`·`) 대신 `/`를 사용한다 (`Pretendard-Bold` 본문은 `·` 정상 지원).
- `info_cardnews`는 주인공 아바타를 배제하고 오브젝트/아이소메트릭 비주얼에 집중하며, `story_webtoon`은 `panel_01` 참조 이미지로 2인 캐릭터 외형을 일관 유지한다.

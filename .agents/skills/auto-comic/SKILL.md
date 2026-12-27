---
name: auto-comic
description: SNS용 인스타툰/캐러셀 만화(4:5 1080x1350 또는 1:1 1080x1080) 제작 파이프라인 스킬. 심층 조사·대본 품질 검증(step_comic_validate)·Gate 1 선검수를 거친 뒤 AI 순수 그림 + Pillow 한글 말풍선/카드뉴스를 자동 합성한다.
---

# auto-comic

## 1. Gate 0 선택 메뉴 (Step 0 캐릭터 온보딩 포함)
- `/auto-comic` 요청 시 먼저 `python -m scripts.character_forge list`로 채널 메인 캐릭터(IP) 존재 여부를 확인한다. 비어 있으면 `story_webtoon` 등 캐릭터 기반 제작 전 **메인 캐릭터 생성·잠금(`character_forge create`)을 먼저 유도**한다 (`info_cardnews` 오브젝트 전용은 건너뛰기 가능).
- 주제 선정 전에 아래 항목을 확정하고 `runs/{run_id}/comic_storyboard.json`(`schemas/comic.py` 계약)에 저장한다:
  0. **콘텐츠 목적 & 전개 방식**: `스토리` | `정보` | `마케팅`(`cta_target` 지정) / **`단편`** | **`시리즈`**(`series_manager list`·`context`로 직전 화 떡밥 연결 및 중복 방지, 완료 후 `add-episode`로 누적)
  1. **제작 트랙** (목적 명확화):
     - `story_webtoon` (**트랙 A: 스토리·공감형 인스타툰** — 2인 티키타카 + 1페이지 2컷 수직 분할 `sub_panels`, 카드뉴스 헤더 제거)
     - `info_cardnews` (**트랙 B: 실전 정보형 비주얼 카드뉴스** — 상단 비주얼 배너 + Before/After 비교표·체크리스트·실행 단계 `info_rows`)
     - `osmu_twin` (**OSMU 세트**: 동일 주제로 `story_webtoon` + `info_cardnews` 동시 제작)
     - `hybrid` (기본 혼합형)
  2. **주제**: 공감 썰 / 정보 정리 / 브랜드 유머 / 마케팅 등
  3. **화풍**: `webtoon_2d` (한국 웹툰 2D) | `pixar_3d` (3D 애니/아이소메트릭) | `anime` (감성 애니) | `clay_miniature` (클레이) | `photorealistic` (실사)
  4. **비율**: `4:5` (`1080x1350`, 인스타 피드 최적) | `1:1` (`1080x1080`)
  5. **페이지 수**: 기본 **`6~8페이지`** (4페이지 이하 얕은 구성 금지)
- 제작 완료 후 추후 SNS/블로그 자동 연동을 위해 필요 시 `runs/{run_id}/06_publish/publish_pack.json` + `blog_post.md`(`schemas/publish_pack.py`)를 함께 저장한다.

## 2. 필수 제작 흐름 (대본 실패 시 이미지 비용 \$0 차단)
1. **Step 1 (심층 조사 & 기획)**:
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

## 3. 작성 원칙
- `visual_prompt`는 **영문 전용**, 텍스트/말풍선/워터마크 금지(`no text, no speech bubbles, no watermarks`).
- `headline_*`, `hero_stat`, `sfx_text`(`BlackHanSans`)에는 미지원 기호 가운뎃점(`·`) 대신 `/`를 사용한다 (`Pretendard-Bold` 본문은 `·` 정상 지원).
- `info_cardnews`는 주인공 아바타를 배제하고 오브젝트/아이소메트릭 비주얼에 집중하며, `story_webtoon`은 `panel_01` 참조 이미지로 2인 캐릭터 외형을 일관 유지한다.

---
name: publish-browser
description: YouTube Studio·Instagram·Threads·네이버 블로그·티스토리에 /browser로 사전 로그인 창을 먼저 띄우고 사용자 "진행해" 확인 후 publish_pack.json 기반으로 자동 작성·임시저장/비공개 배포하는 스킬.
---

# publish-browser

## 0. 배포 전 콘텐츠 사전 검수 (브라우저 실행 전 필수)
- 크롬(`/browser`)을 띄우기 전에 `runs/{run_id}/06_publish/publish_pack.json`과 `blog_post.md`를 먼저 검수·정리하고 사용자에게 채널별 요약을 제시한다.
- **`blog_post.md` SEO · 체류시간 표준 (토스피드 · 뉴닉형 5단계)**:
  - **호기심·손실회피형 제목** + 인사말 생략 **3초 후킹 오프닝** + 서두 **30초 3줄 요약 박스**
  - 본문 **1,800~2,300자** (모바일 기준 2~3줄 짧은 호흡, 질문형 소제목, 대화체)
  - **글-이미지 중복 금지**: 카드뉴스 전체 나열 대신 핵심 시각 자료 **3~4장 정예 배치**(`media_paths` 순서 1:1 일치) + 네이티브 비교표 1개 + FAQ 3선 + 다음 글 예고 고리 + 해시태그

## 1. 사전 로그인 게이트 (절대 생략 금지)
- 어떠한 업로드·작성 동작도 시작하기 전에 대상 플랫폼 로그인 페이지를 `/browser`로 크롬에 먼저 띄우고 대기한다:
  - **YouTube Studio**: `https://studio.youtube.com`
  - **Instagram**: `https://www.instagram.com`
  - **Threads**: `https://www.threads.net`
  - **네이버 블로그**: `https://blog.naver.com`
  - **티스토리**: `https://www.tistory.com`
  - **인포크링크(링크인바이오)**: `https://link.inpock.co.kr`
- 사용자에게 아래 내용을 안내하고 **`"진행해"`** 회신을 받을 때까지 대기한다:
  - 크롬 창에서 해당 채널 **로그인 · 2FA · CAPTCHA 통과** 완료 여부
- 아이디·비밀번호·쿠키는 코드·`.env`·문서에 절대 저장하지 않는다.
- 작업 중 로그인 화면·2FA·CAPTCHA가 재노출되면 **즉시 중단**하고 사용자가 직접 완료하도록 안내한다.

## 2. `"진행해"` 수신 후 자동 작성 (동일 브라우저 탭 재사용)
- `runs/{run_id}/06_publish/publish_pack.json` 및 `blog_post.md`를 읽는다.
- 대상 채널별 페이로드에 맞춰 미디어(`final_shorts.mp4` 또는 `02_final_panels/panel_*.png`) 첨부, 제목·본문·해시태그·고정댓글(또는 블로그 본문)을 자동 입력한다.

## 3. 안전 마감 원칙 (오발행 · 계정 제재 방어)
- 기본 마감 상태는 **`임시저장(Draft)` / `비공개(Unlisted/Private)` / `예약`**으로 저장한 뒤 화면 요약·스크린샷을 사용자에게 보고한다.
- 즉시 공개 발행은 사용자가 **`"발행해"`** 또는 **`"바로 발행"`**을 명시한 경우에만 수행한다.
- 배포 완료(또는 예약 완료) 후 시리즈 실행이면 `python -m scripts.series_manager add-episode ...` / 추후 `record-metrics`로 이력을 누적한다.

## 4. 쿠팡 파트너스 상품 게시 규칙 (`product_pack.json`이 있는 run)
- 입력 전 반드시 `python -m scripts.coupang_partners apply --run-id {run_id}`로 가이드라인 검수를 통과시킨다 (실패 시 발행 준비 중단).
- 대가성 문구는 제목/본문 **최상단**, 인스타·스레드는 캡션 **첫 줄**, 인포크링크는 링크 목록 근처에 표시한다. 하단·더보기 뒤 배치 금지.
- 링크는 파트너스 **공식 간편링크**(`link.coupang.com`/`coupa.ng`)만 사용하고 제3자 단축 URL·일반 쿠팡 URL은 금지한다. 가격 단정 표기 금지(변동 단서 필수).
- `inpock` 채널은 `publish_pack.json`의 `inpock` 항목(링크 제목 + `cta_url`)을 사용자 로그인 세션에서 입력만 하고 저장/임시 상태로 마감한다. **쿠팡 사이트 자체는 `/browser`로 조작·수집하지 않는다.**

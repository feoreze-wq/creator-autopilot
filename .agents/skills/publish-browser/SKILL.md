---
name: publish-browser
description: YouTube Studio·Instagram·Threads·네이버 블로그·티스토리에 /browser로 사전 로그인 창을 먼저 띄우고 사용자 "진행해" 확인 후 publish_pack.json 기반으로 자동 작성·임시저장/비공개 배포하는 스킬.
---

# publish-browser

## 0. 배포 전 콘텐츠 사전 검수 (브라우저 실행 전 필수)
- 크롬(`/browser`)을 띄우기 전에 `runs/{run_id}/06_publish/publish_pack.json`과 `blog_post.md`를 먼저 검수·정리하고 사용자에게 채널별 요약을 제시한다.
- **`blog_post.md` SEO 표준 (네이버 블로그 · 티스토리 기준)**:
  - 분량 **1,800~2,200자** (마크다운 기호·주석 제외 본문 기준)
  - 섹션별 이미지 첨부 위치 마커(`<!-- [이미지 N] ... -->`)를 `media_paths` 순서와 1:1 일치
  - **핵심 비교표 1개 이상**, **실전 FAQ Q&A 3개**, **체크리스트 · 추천 해시태그** 포함

## 1. 사전 로그인 게이트 (절대 생략 금지)
- 어떠한 업로드·작성 동작도 시작하기 전에 대상 플랫폼 로그인 페이지를 `/browser`로 크롬에 먼저 띄우고 대기한다:
  - **YouTube Studio**: `https://studio.youtube.com`
  - **Instagram**: `https://www.instagram.com`
  - **Threads**: `https://www.threads.net`
  - **네이버 블로그**: `https://blog.naver.com`
  - **티스토리**: `https://www.tistory.com`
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

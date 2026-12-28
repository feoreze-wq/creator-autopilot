---
name: step3-storyboard
description: 02_analyze/synthesis.json과 channel_bible.md, 잠긴 앵커 제약을 반영해 03_storyboard.json을 작성하고 step3_validate ALL PASS까지 최대 3회 자가 수정하는 스킬.
---

# step3-storyboard

## 입력
- `data/hook_library.json` (인기 채널 검증 훅·오프닝 자막 패턴 라이브러리, 존재 시)
- `runs/{run_id}/01_collect/fact_pack.json` (정밀 데이터 모드·존재 시)
- `runs/{run_id}/02_analyze/synthesis.json`
- `channel_bible.md`
- `runs/{run_id}/00_run_config.json`
- 잠긴 `AnchorPack` 제약(`anchor_ids`, `product`의 `forbidden_angles`)

## 작성 규칙 (`schemas/storyboard.py`)
- 총 길이: `30~90초` (일반 정보형 권장 `30~60초`, 코믹·서사형 연속 Omni 권장 `50~80초`; 컷당 스키마 허용 `2.0~8.0초`)
- `0~3초` 내 강력한 훅(`hook_text`) 필수
- 한국어 자막(`subtitle_lines`): 한 줄 최대 `12자`, 컷당 최대 `2줄`
- 영상 생성 프롬프트(`visual_prompt`) 내 한글 렌더링 금지 명시
- `sfx_cue`와 `anchor_ids`를 명확히 기재
- 영상 성격에 맞는 `content_style` 지정 (`info` +15% / `review` +8% / `story` +0% / `breaking` +18% / `senior` -5%·86px·-24dB)
- `breaking` 스타일 `hook_text`에는 `BlackHanSans` 미지원 기호 가운뎃점(`·`) 대신 `/`를 사용한다
- `00_run_config.json`에 `series_id`가 있으면 `series_manager context`로 직전 화 떡밥을 이어받고 이미 다룬 팩트 중복을 피한다
- `00_run_config.json`에 `visual_style`이 지정된 경우 `effective_visual_style_bible()` 문장을 `03_storyboard.json`의 `visual_style_bible` 및 각 컷 `visual_prompt`에 일관 반영한다
- 뉴스 문어체 대신 친근한 구어체·공감 질문·손실회피 훅·**내 지갑 숫자 환산**을 사용하고, 핵심어에 작은따옴표(`‘...’`)를 활용해 자막 컬러 하이라이트를 유도한다
- 7~10초 지점에 중반 마이크로 훅(재점화 문구)을 넣고, 마지막 컷은 첫 컷과 이어지는 루프 엔딩으로 마무리한다
- 감으로 훅을 작성하지 말고 `data/hook_library.json`의 고조회수 훅 유형(숫자·손실회피·질문·랭킹·오프닝 호흡)을 참고해 `hook_text`와 초반 2컷 자막을 설계한다
- 정밀 팩트(`fact_pack.json`)가 있으면 수치·날짜·출처를 원문 그대로 자막·나레이션·비주얼 프롬프트에 반영하고 임의 수치 추측(환각) 금지
- 수정 요청 시 기존 `locked: true` 컷은 내용·캐시 유지
- **Continuous Omni 1-Take 규칙 (`omni_api` 코믹·서사형 쇼츠, 50~80초 권장)**:
  - **단일 공간 · 8초 단위 연속 비트(7~10컷 = 56~80초)**로 설계하고, `audio_strategy: "native_clip_audio"` + `cut_transition: "none"`을 기본으로 사용한다.
  - 컷별 `04_assets/images/cut_XX.jpg`를 미리 만들지 않고 **`previous_interaction_id` + 마지막 프레임 체이닝**을 유지해 배경·조연 튐, 3초 대사 잘림, 정지 프레임(`tpad`)을 원천 차단한다.
  - 서사 구조는 **4단 에스컬레이션**(`① 결심/빌드업 → ② 1차 반전/유혹 → ③ 2차 폭주/시간 경과 → ④ 1.5초 침묵 + 예상 밖 대반전 롱샷 엔딩`) + `context_badge` 상황 캡슐로 설계한다.
- **립싱크 & 소품 연속성 필수 규칙**:
  - `local_tts` 사용 시 영상 프롬프트에 **입 다물고 표정·눈·귀·앞발로만 연기(`no speaking, mouth closed`)**를 강제하고, 입이 움직이는 발화 영상은 반드시 **`native_clip_audio`**만 사용한다 (템포 보정은 영상·오디오 동일 배속 적용).
  - 특정 컷에서 소품 상태(예: 음식→빈 박스, 조명 전환)가 바뀌면 **후속 컷 캐시까지 반드시 연쇄 재검증·재패치**한다.

## 4단계 스토리 공식 및 유형별 분기
- **공통 4단계 흐름**:
  1. **후킹 (`0~3초`)**: 인사말 생략, 결론 선제시 또는 통념을 깨는 강렬한 1문장으로 스크롤 정지
  2. **문제·상황 제시 (`3~15초`)**: 공감할 수 있는 갈등·위기·구체적 배경을 빠르게 제시
  3. **전개·반전 (`15~45초+`)**: 해결 과정 또는 예상 밖 반전 포인트 삽입으로 지루함 제거
  4. **결말·CTA (`마감 10~15초`)**: 깔끔한 교훈·여운(또는 블랙유머 펀치라인) + 가벼운 댓글·저장·구독 유도
- **작성 3원칙**: ① **1영상 1메시지** ② **짧은 구어체**(전체 8~10문장 내외) ③ **장면(Scene) 단위 대사↔화면 1:1 매핑**
- **유형별 분기**:
  - **정보·노하우형 (`info`/`senior`/`breaking`)**: 결론·손실회피 훅 → 흔한 실수 → 3가지 해결/팩트 → 저장·다음 편 CTA
  - **일상·경험(썰)형 (`story`)**: 공감·충격 1문장 훅 → 구체적 상황·갈등 → 예상 밖 반전/폭주 → 여운·블랙유머 펀치라인 + 댓글·구독 CTA *(단일 공간 `8초` 연속 Omni 50~80초 권장)*
  - **상품·비교형 (`review`/`marketing`)**: 실패·후회 훅 → 구매 함정 → 기준 3가지·스펙 비교 → 인포크 번호 검색 CTA

## 검증 루프
- `03_storyboard.json` 작성 후 `step3_validate`를 실행한다.
- 실패 시 오류 항목만 반영해 **최대 3회** 자가 수정하며 ALL PASS를 확보한다.

---
name: auto-webnovel
description: 연재형 웹소설(1화 3,500~5,000자) 기획·집필·series_manager 떡밥/캐릭터 상태 관리·Gate 1 선검수 스킬. app/doc/storycraft_guide.md Track C 기준을 강제한다.
---

# auto-webnovel

## 필수 참조 (작법 SSOT)
- 모든 기획·집필 전에 반드시 **`app/doc/storycraft_guide.md`**의 **Part 1(공통 3대 나침반) + Part 4(Track C 웹소설 전용) + Part 5(5줄 블루프린트 & 자가 탈락 필터)**를 먼저 적용한다.

## 실행 절차 (`$0` 대본 선검수 필수)
1. **시리즈 컨텍스트 확인**:
   - 시리즈 실행 시 `python -m scripts.series_manager context --series-id {series_id}`로 직전 화 결말, `character_states`, `open_foreshadowings`를 확인한다.
   - **미회수 떡밥이 3개 초과**면 이번 화에 새 떡밥을 추가하지 말고 기존 떡밥 회수를 우선한다.
2. **5줄 스토리 블루프린트 & 씬 설계 (2~3개 장면 상한)**:
   - 거대 플롯(로그라인)과 현재 에피소드 아크(10~20화 단위 목표) 안에서 **씬 최대 2~3개**, **핵심 비트 2~3개(`위기 → 계기/반전 → 행동 선언`)**만 배치한다.
   - 첫 3줄 안에 사건 한가운데(`In Media Res`)로 진입하며, 장황한 세계관 설명(인포덤프)을 금지한다.
3. **자가 탈락 필터 5문항 점검**:
   - `app/doc/storycraft_guide.md` Part 5 기준에 하나라도 걸리면 폐기 후 재설계한다.
4. **Gate 1 (아웃라인 선검수)**:
   - 본문 집필 전에 **5줄 블루프린트 + 씬 2~3개 요약 + 엔딩 절단신공**을 사용자에게 먼저 보여주고 승인을 받는다.
5. **본문 집필 & 저장**:
   - 목표 분량: **3,500~5,000자**(공백 포함), 오감 묘사·내면 심리·대화 티키타카 호흡 유지.
   - 진짜 단서가 남은 **결정적 순간에 절단신공**으로 마무리한다(낚시성 절단 금지).
   - 저장 경로:
     - 시리즈: `runs/series/{series_id}/ep{NN}_{slug}/novel_ep{NN}.md`
     - 단편: `runs/singles/{slug}/novel.md`
6. **시리즈 상태 누적**:
   - 완료 후 `series_manager add-episode`로 이번 화 요약, 신규/회수 떡밥(`open_foreshadowings`), 인물 상태 변화(`character_states`)를 기록한다.
   - 블로그·플랫폼 배포는 별도 요청 시 `/browser`(`publish-browser`)로 진행한다.

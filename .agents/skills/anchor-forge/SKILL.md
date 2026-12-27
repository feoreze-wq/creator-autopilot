---
name: anchor-forge
description: 00_raw 단일 이미지를 9:16 정규화·character/product 분기 생성·85점 QA·잠금하여 assets/locked_anchors에 보관하는 Step A 스킬.
---

# anchor-forge

## 실행 우선순위
- `runs/{run_id}/00_raw/`에 단일 참조 이미지가 감지되면 Step 3·4보다 **최우선**으로 실행한다.
- 기존 `locked_anchor_id`가 지정된 경우에는 재생성하지 않고 `assets/locked_anchors/`에서 그대로 로드한다.

## 분기 규칙
1. **9:16 정규화**: 원본 이미지를 `1080x1920` 기준으로 정규화하고 `original_image_path` 1순위로 고정한다.
2. **`character` 분기**:
   - 3면도 턴어라운드(정면·측면·후면) + 45도 앵커 시트를 생성한다.
3. **`product` 분기**:
   - **상상 각도 생성 금지**: `rear_view`, `back_view`, `bottom_view`, `360_orbit`을 `forbidden_angles`에 고정한다.
   - 클린 누끼 + 정면~45도 조명 변주 시트만 생성한다.

## QA 및 잠금 (`schemas/anchor.py`)
- 최소 통과 점수: `ANCHOR_QA_MIN_SCORE = 85`
- 최대 재시도: `MAX_ANCHOR_RETRIES = 2`
- 85점 이상 통과 시 `locked: true`로 설정하고 `assets/locked_anchors/`에 영구 보관한다.

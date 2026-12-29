# 새 프로젝트 범용 원샷 부트스트랩 프롬프트 (`bootstrap_prompt.md`)

- **마지막 업데이트**: `2026-12-29`
- **용도**: 어느 PC(macOS / Windows / Linux)에서나 새 워크스페이스에 **로컬 격리 · 자동 로드 보안 규칙(`trigger: always_on`) · SSOT 설정 · 무과금 검증기 · Karpathy LLM Wiki 연동 · 문서 자동 동기화 체계**를 프롬프트 한 번으로 구축하는 범용 템플릿입니다.
- **이식성 원칙**:
  - 개인 PC 절대 경로, 특정 OS 전용 경로, 현재 프로젝트 고유 이름·도메인 전용 패키지, 시크릿(`.env` 실제 값)을 **절대 포함하지 않습니다.**

---

## 2계층 규칙 분리 구조 (Git 공용 vs PC 로컬)

| 파일 | Git 포함 여부 | 역할 |
| :--- | :--- | :--- |
| `AGENTS.md` | **포함 (공용)** | 에이전트 동작 가이드. **개인 PC 절대 경로·시크릿 0%**. 신규 PC에서 `.agents/rules/localrule.md`가 없으면 `doc/bootstrap_prompt.md`를 읽고 세팅하도록 안내 |
| `.agents/rules/localrule.md` | **제외 (`.gitignore`)** | 현재 PC 전용 로컬 규칙 (`trigger: always_on`). 현재 PC의 외부 허용 경로(`<OBSIDIAN_WIKI_DIR>` 등)와 보호 파일 규칙 보관 |

### 사용 시나리오 2트랙 (Git 없이 단독 / `git clone` 직후)

#### 시나리오 A — Git 없이 `bootstrap_prompt.md` 파일 하나만으로 빈 폴더 원샷 세팅
빈 워크스페이스에 `doc/bootstrap_prompt.md`만 복사해 둔 뒤 아래 Placeholder 5개를 채워 원샷 프롬프트를 복사·실행하거나, 첫 채팅에 아래 한 줄만 입력하면 됩니다:
```text
doc/bootstrap_prompt.md 읽고 이 빈 폴더에 새 프로젝트 세팅해 줘
```
(Git 저장소 없이도 Pre-flight 폴더·권한 확인 → 디렉터리/코드/규칙 생성 → `.venv` 생성 및 패키지 설치 → `--bootstrap-assets`(무료 상업용 폰트 다운로드 + 로컬 FFmpeg 기본 BGM/SFX 생성) → Obsidian LLM Wiki 초기화 → 테스트·검증까지 **100% 동일하게 재현**됩니다.)

#### 시나리오 B — 기존 저장소 `git clone` 직후 새 PC 자동 세팅
새 PC에서 저장소를 내려받은 뒤 첫 채팅에 아래 한 줄만 입력하면 됩니다:
```text
doc/bootstrap_prompt.md 읽고 이 PC에 맞게 폴더·권한 확인 후 로컬 세팅해 줘
```
(에이전트가 Pre-flight 폴더·권한 확인 → `.venv` 생성 및 `requirements.txt` 설치 → `.agents/rules/localrule.md` 생성 → 로컬 기본 자산 자동 세팅(`step0_check --bootstrap-assets`: 무료 상업용 폰트 다운로드 + 로컬 FFmpeg 기본 BGM/SFX 생성) → `step0_check` 검증 순서로 자동 안내·수행합니다.)

---

## 실행 전 채울 항목 (Placeholder)

새 워크스페이스를 열고 아래 5개 값만 상황에 맞게 채운 뒤 복사해 실행하세요.

| Placeholder | 설명 | 예시 |
| :--- | :--- | :--- |
| `<PROJECT_NAME>` | 새 프로젝트 이름 | `my-automation-app` |
| `<PROJECT_GOAL>` | 프로젝트 목표 한 줄 요약 | `문서 수집 및 요약 자동화 파이프라인` |
| `<RUNTIME_AND_PACKAGES>` | 런타임 버전 및 로컬 설치 패키지 목록 | `Python 3.12+, pydantic, python-dotenv, pytest` |
| `<OBSIDIAN_WIKI_DIR>` | **현재 PC의** Obsidian LLM Wiki 볼트 경로 | 비워 두면 실행 시 에이전트가 먼저 질문 |
| `<OPTIONAL_EXTRA_EXTERNAL_PATHS>` | 위키 외 추가로 허용할 외부 경로 (없으면 `없음`) | `없음` |

---

## 복사해서 실행할 범용 원샷 프롬프트

```text
현재 IDE에 열려 있는 워크스페이스 루트(.) 전용으로 `<PROJECT_NAME>` 프로젝트의 기반 환경을 구축해 줘.

- 프로젝트 목표: <PROJECT_GOAL>
- 런타임 및 로컬 패키지: <RUNTIME_AND_PACKAGES>
- Obsidian LLM Wiki 경로: <OBSIDIAN_WIKI_DIR>
- 추가 허용 외부 경로: <OPTIONAL_EXTRA_EXTERNAL_PATHS>

[0. 실행 전 환경·폴더·권한 사전 확인 (Pre-flight Gate — 통과 전 본 작업 금지)]
- 현재 OS(macOS / Windows / Linux)와 사용 가능한 런타임 버전을 먼저 확인해.
- 아래 경로들의 **존재 여부**와 **실제 읽기·쓰기·삭제 권한**(임시 프로브 파일 생성/삭제)을 본 작업 전에 먼저 점검해:
  1) 현재 워크스페이스 루트(`.`)
  2) `<OBSIDIAN_WIKI_DIR>` (비어 있거나 플레이스홀더 상태이거나 없으면 임의 생성하지 말고 나에게 먼저 질문 후 대기)
  3) `<OPTIONAL_EXTRA_EXTERNAL_PATHS>` (`없음`이면 외부 쓰기 예외는 Obsidian LLM Wiki 경로 1곳만 허용)
- 필수 폴더가 없거나 OS 권한 거부(예: macOS 개인정보 보호 및 보안 → 파일 및 폴더, Windows UAC/Defender, Linux chmod)가 발생하면 **즉시 중단**하고, 부족한 폴더·권한 목록과 해결 방법을 안내한 뒤 사용자 확인을 받고 진행해.

[1. 표준 디렉터리 및 파일 트리 (보안·소스 분리 표준: 루트 `.env` + `app/` 일체형)]
현재 워크스페이스 루트(.) 내부에 아래 구조를 생성해. 외부 AI 앱(예: Gemini 앱)에는 `app/` 폴더 1개만 연결해 소스·문서·테스트·데이터를 함께 활용하면서도, 루트의 `.env` 시크릿 노출을 물리적으로 0% 차단한다:
.
├── .agents/
│   ├── rules/
│   │   └── localrule.md          # trigger: always_on (Antigravity 매 세션 자동 로드)
│   └── skills/                   # 프로젝트 전용 로컬 스킬 디렉터리
├── app/                          # ★ 외부 AI 앱 연결 전용 단일 폴더 (시크릿 0바이트)
│   ├── doc/
│   │   └── bootstrap_prompt.md   # 이 범용 템플릿 (개인 경로·시크릿·도메인 고유값 금지)
│   ├── scripts/
│   │   ├── __init__.py
│   │   ├── config.py             # SSOT 설정 (APP_ROOT + PROJECT_ROOT 경계 가드)
│   │   └── step0_check.py        # 무과금 환경·규칙·권한 검증기
│   ├── schemas/
│   │   └── __init__.py
│   ├── tests/
│   │   └── test_phase0.py        # 경로 격리·설정·규칙 자동 로드·이식성 단위 테스트
│   ├── data/
│   └── assets/                   # (선택 — 미디어 프로젝트용: fonts/, audio/bgm/, audio/sfx/)
├── runs/                         # 대용량 실행 산출물 (AI 앱 업로드 제외)
│   ├── singles/                  # 단편 실행 산출물
│   └── series/                   # 시리즈 회차별 연속 산출물
├── requirements.txt              # 로컬 의존성 목록 (pip install -r requirements.txt)
├── pyproject.toml                # pytest pythonpath = ["app"], testpaths = ["app/tests"]
├── AGENTS.md                     # 워크스페이스 최상위 에이전트 규칙
├── .env                          # 보안·환경변수 실제 값 (루트 전용 격리, Git/AI 앱 제외)
├── .env.example                  # 환경변수 키 템플릿 (플레이스홀더만 기록)
├── .gitignore
├── .antigravityignore
└── .geminiignore                 # 외부 Gemini 앱/CLI용 차단 목록 (.env, runs/, .venv/)

[2. 워크스페이스 로컬 격리 및 코드 품질 원칙]
- 글로벌 설치·전역 설정(전역 pip/npm, 전역 에이전트 플러그인/규칙, 시스템 기본 폴더 변경)을 절대 수행하지 마.
- 가상환경(.venv 또는 프로젝트 로컬 패키지 매니저)을 워크스페이스 루트 내부에만 생성하고 `<RUNTIME_AND_PACKAGES>`를 로컬 설치해.
- `pyproject.toml`에 `pythonpath = ["app"]`, `testpaths = ["app/tests"]`를 설정하고, `.venv`의 `site-packages/`에 `<project>_app.pth`(내용: `app/` 절대 경로)를 추가해 루트에서 `python -m scripts.xxx`와 `pytest`가 즉시 동작하도록 구성해.
- 모든 경로·상수·모델명·예산은 `app/scripts/config.py` 단일 출처(SSOT)에서 관리하고, 코드·문서·데이터는 `APP_ROOT = Path(__file__).resolve().parent.parent`, 루트 환경·보안·`runs/`는 `PROJECT_ROOT = APP_ROOT.parent` 기준으로 동적 계산해.
- 광범위한 예외 무음 처리(`except Exception: pass`) 금지. 예상 오류만 명시적으로 처리하고 실패 사유를 출력해.

[3. `.agents/rules/localrule.md` 상세 규격 — 매 세션 자동 적용 필수]
반드시 아래 YAML frontmatter로 시작하게 작성해 (루트가 아니라 `.agents/rules/localrule.md`에 두어야 Antigravity가 매 세션 자동 로드함):
---
trigger: always_on
description: 워크스페이스 로컬 보안, 보호 파일 접근 통제, 세팅·설치·설정 변경 시 문서·Obsidian LLM Wiki 자동 동기화 규칙
---

본문 필수 섹션:
1) 보호 파일 접근 금지:
   - `.env`: 읽기·출력·로그 기록·커밋·수정·삭제 절대 금지 (`.env.example`만 참조/수정)
   - `AGENTS.md`, `.agents/rules/localrule.md`: 사용자의 명시적 지시 없이 수정·약화·삭제 금지
2) 보안 및 외부 쓰기 통제:
   - API 키·토큰·비밀번호·인증 정보를 코드·채팅·`doc/`·위키 어디에도 기록/노출 금지
   - 허용된 외부 경로 예외(`<OBSIDIAN_WIKI_DIR>` 및 `<OPTIONAL_EXTRA_EXTERNAL_PATHS>`) 외 쓰기 금지
   - 파괴적 명령(재귀 삭제, 전역 설치, 허용되지 않은 외부 경로 편집) 전 사용자 확인 필수
3) 세팅·설치·설정 변경 시 자동 동기화 트리거 표:
   - 패키지 설치·업그레이드·제거
   - `.env.example` 키 추가/삭제/기본값 변경
   - 디렉터리·`scripts/config.py`·스키마 변경
   - `AGENTS.md`, `.agents/rules/*.md`, `.agents/skills/*`, `scripts/step0_check.py` 변경
   - 외부 도구·경로 설정 변경
   -> 위 트리거 중 하나라도 발생하면 별도 요청이 없어도 작업 완료 직전에 반드시 아래 2종을 자동 업데이트:
      (a) `doc/bootstrap_prompt.md` (개인 절대 경로·현재 프로젝트 고유값·시크릿 없이 범용 템플릿으로 유지)
      (b) Obsidian LLM Wiki (`<OBSIDIAN_WIKI_DIR>`: 관련 `wiki/*.md`, `wiki/index.md` 갱신 + `wiki/log.md` append)

[4. `AGENTS.md` 상세 규격]
- 워크스페이스 로컬 격리 및 허용된 외부 접근 예외 목록 명시
- 리소스/비용 분업(구독·무료 API·유료 API·로컬 실행) 및 실행 순서 명시
- `.agents/rules/localrule.md`(`trigger: always_on`) 준수 의무 명시
- 세팅·설치·설정 변경 트리거 발생 시 `doc/bootstrap_prompt.md` 및 Obsidian LLM Wiki 자동 동기화 의무 명시

[5. SSOT `scripts/config.py` 및 `.env.example` 상세 규격]
- `.env.example`: 플레이스홀더 값만 작성하고 `OBSIDIAN_WIKI_DIR=<OBSIDIAN_WIKI_DIR>` 키를 포함. (실제 `.env`는 사용자가 직접 복사·입력)
- `.gitignore` (Git에 깔끔한 코드·공용 규칙·문서·템플릿만 포함):
  - 시크릿 및 PC 로컬 규칙: `.env`, `.env.*`, `!.env.example`, `.agents/rules/localrule.md`
  - 가상환경/캐시: `.venv/`, `__pycache__/`, `*.py[cod]`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `*.egg-info/`
  - 런타임 데이터/로컬 자산: `runs/`, `data/`, `assets/audio/`, `assets/fonts/`, `assets/locked_anchors/`
  - 미디어·폰트·임시·로그: `*.mp4`, `*.mov`, `*.wav`, `*.mp3`, `*.m4a`, `*.ogg`, `*.flac`, `*.aac`, `*.png`, `*.jpg`, `*.webp`, `*.ttf`, `*.otf`, `*.ttc`, `*.crdownload`, `*.tmp`, `*.log`
  - OS 찌꺼기: `.DS_Store`, `._*`, `Thumbs.db`
- `.antigravityignore`: `.venv/`, `.env`, `runs/`, `assets/audio/`, `__pycache__/`, 미디어 확장자 제외.
- `scripts/config.py`:
  - `PROJECT_ROOT`, `SCRIPTS_DIR`, `SCHEMAS_DIR`, `TESTS_DIR`, `DATA_DIR`, `RUNS_DIR`, `DOC_DIR`, `RULES_DIR`(`.agents/rules`), `SKILLS_DIR`(`.agents/skills`)
  - `REQUIRED_DIRS`, `REQUIRED_RULE_FILES`(`AGENTS.md`, `.agents/rules/localrule.md`, `doc/bootstrap_prompt.md`, `.env.example`, `.gitignore`, `.antigravityignore`)
  - `ensure_within_workspace(path)`: `PROJECT_ROOT` 외부 경로 접근 시 `ValueError` 발생
  - Pydantic `AppConfig` + `load_config(env_file=None)`: `load_dotenv(..., override=False)`로 `.env`와 환경변수를 로드·검증하고 `obsidian_wiki_dir`를 동적 파싱

[6. Karpathy LLM Wiki 초기화 (`<OBSIDIAN_WIKI_DIR>`)]
Andrej Karpathy의 LLM Wiki 패턴(`https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f`)에 따라 확정된 `<OBSIDIAN_WIKI_DIR>` 아래에 7개 기본 파일을 `[[wikilinks]]` 기반으로 초기화해 (시크릿 기록 절대 금지):
- `WIKI_SCHEMA.md` (3계층 `raw/`·`wiki/`·스키마, 3연산 `Ingest/Sync · Query · Lint`, 보안 규칙)
- `raw/README.md` (불변 원본 자료 보관소 설명)
- `wiki/index.md` (전체 목차 및 한 줄 요약)
- `wiki/log.md` (Append-only 시간순 변경 로그: `## [YYYY-MM-DD] <action> | <요약>`)
- `wiki/overview.md` (프로젝트 목표·리소스·전체 흐름)
- `wiki/architecture.md` (디렉터리·SSOT `config.py`·자동 로드 규칙·스킬·검증기)
- `wiki/security-and-rules.md` (`localrule.md` 보호 파일·외부 예외·자동 동기화 트리거)

[7. 무과금 환경 검증기 및 단위 테스트]
- `scripts/step0_check.py`: PASS/FAIL 요약 출력
  1) 런타임 버전(Python 3.10+ 등)
  2) `REQUIRED_DIRS` 및 `REQUIRED_RULE_FILES` 존재 여부
  3) `.agents/rules/localrule.md` 내 `trigger: always_on` 선언 여부
  4) `config.py` 로드 및 유효성 검증
  5) 워크스페이스 산출물 폴더(`runs/`), `<OBSIDIAN_WIKI_DIR>`, `<OPTIONAL_EXTRA_EXTERNAL_PATHS>` 존재 및 읽기·쓰기/삭제 권한 점검 (OS 권한 거부 시 조치 방법 안내; OS별 외부 다운로드 폴더 권한 정책 분기 가능 — 예: macOS 수동 이동 정책 vs Windows 자동 이동 권한 점검)
  6) `<OBSIDIAN_WIKI_DIR>/wiki/index.md` 존재 확인
  7) `.env` API 키가 플레이스홀더인지 감지 (키 값 자체는 출력 금지; 선택형 외부 데이터 API 키는 미설정 시 PASS 안내 후 설정 시에만 연결 검증 가능)
  8) `--bootstrap-assets` 옵션(미디어 프로젝트용): `.gitignore`로 제외된 로컬 기본 자산(무료 상업용 한글 디스플레이·고딕 폰트 3종 누락분 자동 다운로드, 로컬 FFmpeg 기본 BGM/SFX 합성)이 비어 있을 때 1명령으로 자동 생성(기존 파일 존재 시 스킵)
  9) 통과 직후 `[NEXT ONBOARDING]` 안내: 본격 제작 전에 채널 메인 캐릭터(IP)·첫 시리즈·초기 참고 데이터가 비어 있으면 생성·등록을 먼저 유도 (실패 아님, exit code `0` 유지)
- `tests/test_phase0.py`:
  1) `ensure_within_workspace()` 내부 허용 및 외부 차단 테스트
  2) `load_config()` 환경변수 검증 및 `obsidian_wiki_dir` 파싱 테스트
  3) `.agents/rules/localrule.md` 존재·`trigger: always_on` 포함·루트 `localrule.md` 부재 테스트
  4) `doc/bootstrap_prompt.md` 이식성 회귀 테스트 (Placeholder 존재 확인 + 개인 절대 경로·특정 프로젝트 고유값·시크릿 패턴 미포함 검증)
  5) `.env.example` 내 개인 절대 경로 미포함 및 위키 경로 검증 함수 테스트

구축 직후 가상환경에서 pytest와 step0_check(미디어 프로젝트면 `--bootstrap-assets` 포함 실행해 무료 상업용 폰트 다운로드 및 로컬 FFmpeg 기본 BGM/SFX까지 자동 세팅)를 실행하고, pytest 결과, step0_check 결과, 생성된 위키 파일 목록, 내가 `.env`에 채워야 할 키 목록(키 이름만)을 요약해 줘.
```

---

## 프롬프트 실행 직후 사용자 확인 3단계

1. `.env.example`을 `.env`로 복사하고 필요한 API 키와 `OBSIDIAN_WIKI_DIR`을 현재 PC에 맞게 입력합니다.
2. 가상환경을 활성화하고 환경 검증기를 실행해 ALL PASS를 확인합니다 (미디어 자산 누락 시 `--bootstrap-assets` 추가):
   - macOS / Linux: `source .venv/bin/activate && python -m scripts.step0_check --bootstrap-assets`
   - Windows (PowerShell): `.venv\Scripts\Activate.ps1; python -m scripts.step0_check --bootstrap-assets`
3. 새 채팅 세션에서 `.agents/rules/localrule.md`(`trigger: always_on`)가 자동 적용되는지 확인하고 본 작업을 시작합니다.

---

## 변경 이력
- `2026-12-26`: 초기 생성
- `2026-12-26`: 개인 절대 경로 및 프로젝트 고유값을 제거한 범용 Placeholder 템플릿으로 개편
- `2026-12-26`: `.agents/rules/localrule.md`(`trigger: always_on`) 자동 로드 규격, 표준 디렉터리 트리, 세팅·설치·설정 변경 자동 동기화 트리거, `step0_check.py`/단위 테스트 명세 및 OS별 실행 가이드까지 상세 보강
- `2026-12-27`: 실행 전 폴더·권한 사전 확인(Pre-flight Gate), `requirements.txt`·`pyproject.toml`, `step0_check.py` 위키/산출물 폴더 권한 검증 명세 추가
- `2026-12-27`: 2계층 규칙 분리(`AGENTS.md` Git 공용·무경로 vs `.agents/rules/localrule.md` PC 로컬·`.gitignore` 제외), `git clone` 후 자동 세팅 가이드 및 강화된 `.gitignore` 명세 반영
- `2026-12-27`: `step0_check.py` 명세에 OS별 외부 다운로드 폴더 권한 정책 분기(예: macOS 수동 이동 vs Windows 자동 이동) 반영
- `2026-12-27`: `step0_check.py --bootstrap-assets` 명세 추가 (무료 상업용 폰트 다운로드 + 로컬 FFmpeg 기본 BGM/SFX 자동 생성)
- `2026-12-27`: Git 없이 `bootstrap_prompt.md` 단독으로 빈 폴더에서 동일 세팅(로컬 기본 자산 자동 생성 포함)을 재현할 수 있도록 시나리오 A/B 및 원샷 실행 지시 보강
- `2026-12-27`: `step0_check.py` 명세에 선택형 외부 데이터 API 키(미설정 PASS 안내 / 설정 시 연결 검증) 정책 반영

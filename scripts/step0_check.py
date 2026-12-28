"""무과금 Phase 0 환경 검증기 (PASS / FAIL 출력)."""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path

import requests
from google import genai
from google.genai.errors import APIError
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from PIL import ImageFont

from scripts.config import (
    BGM_DIR,
    DEFAULT_OPENDART_BASE_URL,
    FONTS_DIR,
    REQUIRED_DIRS,
    REQUIRED_RULE_FILES,
    REQUIRED_SKILLS,
    RULES_DIR,
    RUNS_DIR,
    SFX_DIR,
    SKILLS_DIR,
    AppConfig,
    load_config,
)
from scripts.flow_download_sync import is_macos

FONT_SUFFIXES: tuple[str, ...] = (".ttf", ".otf", ".ttc")
AUDIO_SUFFIXES: tuple[str, ...] = (".mp3", ".wav", ".m4a", ".ogg", ".flac")
PLACEHOLDER_KEY_MARKERS: tuple[str, ...] = ("your_", "placeholder", "replace_me")
PLACEHOLDER_PATH_MARKERS: tuple[str, ...] = ("/path/to/", "your_", "<", ">")
DEFAULT_FONT_SOURCES: tuple[tuple[str, str], ...] = (
    (
        "Pretendard-Bold.otf",
        "https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/packages/pretendard/dist/public/static/Pretendard-Bold.otf",
    ),
    (
        "BlackHanSans-Regular.ttf",
        "https://github.com/google/fonts/raw/main/ofl/blackhansans/BlackHanSans-Regular.ttf",
    ),
    (
        "DoHyeon-Regular.ttf",
        "https://github.com/google/fonts/raw/main/ofl/dohyeon/DoHyeon-Regular.ttf",
    ),
)


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    detail: str


def _is_placeholder_key(value: str) -> bool:
    lowered = value.strip().lower()
    return not lowered or any(marker in lowered for marker in PLACEHOLDER_KEY_MARKERS)


def _check_python() -> CheckResult:
    ver = sys.version_info
    ok = (ver.major, ver.minor) >= (3, 10)
    return CheckResult("python_version", ok, f"{ver.major}.{ver.minor}.{ver.micro} (요구: >=3.10)")


def _check_binary(name: str) -> CheckResult:
    found = shutil.which(name)
    return CheckResult(name, found is not None, found or f"{name} 실행 파일을 찾을 수 없음")


def _check_workspace_structure() -> list[CheckResult]:
    results: list[CheckResult] = []
    missing_dirs = [str(d.name) for d in REQUIRED_DIRS if not d.is_dir()]
    results.append(
        CheckResult(
            "required_dirs",
            not missing_dirs,
            "모두 존재" if not missing_dirs else f"누락 디렉터리: {', '.join(missing_dirs)}",
        )
    )
    missing_rules = [p.name for p in REQUIRED_RULE_FILES if not p.is_file()]
    results.append(
        CheckResult(
            "rule_files",
            not missing_rules,
            "모두 존재" if not missing_rules else f"누락 파일: {', '.join(missing_rules)}",
        )
    )
    localrule_path = RULES_DIR / "localrule.md"
    if not localrule_path.is_file():
        results.append(CheckResult("localrule_always_on", False, ".agents/rules/localrule.md 없음"))
    else:
        content = localrule_path.read_text(encoding="utf-8")
        has_always_on = "trigger: always_on" in content
        results.append(
            CheckResult(
                "localrule_always_on",
                has_always_on,
                "자동 로드 활성화 (trigger: always_on)"
                if has_always_on
                else ".agents/rules/localrule.md에 trigger: always_on frontmatter 누락",
            )
        )
    missing_skills = [
        skill for skill in REQUIRED_SKILLS if not (SKILLS_DIR / skill / "SKILL.md").is_file()
    ]
    results.append(
        CheckResult(
            "local_skills",
            not missing_skills,
            f"{len(REQUIRED_SKILLS)}종 인식 가능 ({', '.join(REQUIRED_SKILLS)})"
            if not missing_skills
            else f"누락 스킬: {', '.join(missing_skills)}",
        )
    )
    return results


def _check_asset_dir(name: str, directory: Path, suffixes: tuple[str, ...], hint: str) -> CheckResult:
    if not directory.is_dir():
        return CheckResult(name, False, f"디렉터리 없음: {directory}")
    files = sorted(p.name for p in directory.iterdir() if p.is_file() and p.suffix.lower() in suffixes)
    if files:
        return CheckResult(name, True, f"{len(files)}개 감지 ({files[0]})")
    return CheckResult(name, False, f"파일 없음 ({hint})")


def _is_placeholder_path(value: Path | None) -> bool:
    if value is None:
        return True
    raw = str(value).strip().lower()
    return not raw or any(marker in raw for marker in PLACEHOLDER_PATH_MARKERS)


def _check_dir_read_write(name: str, target_dir: Path, purpose: str) -> CheckResult:
    """폴더 존재 여부와 읽기·쓰기/삭제(shutil.move 가능) 권한을 점검한다."""
    target = target_dir.expanduser()
    if not target.is_dir():
        return CheckResult(name, False, f"폴더 없음 ({purpose}): {target}")
    try:
        _ = list(target.iterdir())
    except PermissionError as exc:
        return CheckResult(
            name,
            False,
            f"읽기 권한 거부 ({purpose}, OS 권한 허용 필요): {target} ({exc})",
        )
    except OSError as exc:
        return CheckResult(name, False, f"읽기 오류 ({purpose}): {target} ({exc})")

    probe_file = target / f".ai_video_perm_probe_{uuid.uuid4().hex}"
    try:
        probe_file.write_text("ok", encoding="utf-8")
        probe_file.unlink()
    except PermissionError as exc:
        return CheckResult(
            name,
            False,
            f"쓰기/삭제 권한 거부 ({purpose}, OS 권한 허용 필요): {target} ({exc})",
        )
    except OSError as exc:
        return CheckResult(name, False, f"쓰기 점검 오류 ({purpose}): {target} ({exc})")

    return CheckResult(name, True, f"읽기·쓰기/이동 권한 정상 ({target})")


def _check_chrome_download_dir(download_dir: Path, platform_name: str | None = None) -> CheckResult:
    """OS별 Flow 클립 회수 정책에 따라 다운로드 폴더 권한을 점검한다."""
    if is_macos(platform_name):
        return CheckResult(
            "chrome_download_dir",
            True,
            "macOS 수동 이동 정책 적용 (Flow 다운로드 후 runs/{run_id}/04_assets/flow_inbox/로 사용자 이동 → verify-inbox 검증)",
        )
    return _check_dir_read_write("chrome_download_dir", download_dir, "Flow 클립 이동(shutil.move)")


def _check_obsidian_wiki(wiki_dir: Path | None) -> CheckResult:
    if _is_placeholder_path(wiki_dir):
        return CheckResult(
            "obsidian_wiki",
            False,
            ".env의 OBSIDIAN_WIKI_DIR가 미설정/플레이스홀더 상태",
        )
    assert wiki_dir is not None
    perm = _check_dir_read_write("obsidian_wiki", wiki_dir, "Obsidian LLM Wiki 동기화")
    if not perm.passed:
        return perm
    index_path = wiki_dir.expanduser() / "wiki" / "index.md"
    if not index_path.is_file():
        return CheckResult(
            "obsidian_wiki",
            False,
            f"폴더 권한은 정상이나 wiki/index.md 없음 (Karpathy LLM Wiki 초기화 필요): {index_path}",
        )
    return CheckResult("obsidian_wiki", True, f"권한 및 wiki/index.md 정상 ({wiki_dir.expanduser()})")


def _check_edge_tts(voice: str) -> CheckResult:
    if importlib.util.find_spec("edge_tts") is None:
        return CheckResult("edge_tts", False, ".venv에 edge-tts 미설치 (.venv/bin/pip install edge-tts)")
    mod = importlib.import_module("edge_tts")
    version = getattr(mod, "__version__", "unknown")
    return CheckResult("edge_tts", True, f"설치됨 (v{version}, voice={voice})")


def _check_youtube_api(api_key: str) -> CheckResult:
    if _is_placeholder_key(api_key):
        return CheckResult("youtube_api", False, ".env의 YOUTUBE_API_KEY가 미설정/플레이스홀더 상태")
    try:
        service = build("youtube", "v3", developerKey=api_key, cache_discovery=False)
        response = service.videoCategories().list(part="snippet", regionCode="KR").execute()
        count = len(response.get("items", []))
        return CheckResult("youtube_api", count > 0, f"연결 정상 (KR 카테고리 {count}건)")
    except HttpError as exc:
        return CheckResult("youtube_api", False, f"YouTube API HTTP 오류: {exc.status_code} {exc.reason}")
    except OSError as exc:
        return CheckResult("youtube_api", False, f"네트워크 오류: {exc}")


def _check_gemini_model(api_key: str, model_name: str) -> CheckResult:
    if _is_placeholder_key(api_key):
        return CheckResult("gemini_model", False, ".env의 GEMINI_API_KEY가 미설정/플레이스홀더 상태")
    try:
        client = genai.Client(api_key=api_key)
        model_info = client.models.get(model=model_name)
        resolved_name = getattr(model_info, "name", model_name)
        return CheckResult("gemini_model", True, f"무과금 모델 조회 정상 ({resolved_name})")
    except APIError as exc:
        return CheckResult("gemini_model", False, f"Gemini API 오류({model_name}): {exc}")
    except OSError as exc:
        return CheckResult("gemini_model", False, f"네트워크 오류: {exc}")


def _check_opendart_api(api_key: str) -> CheckResult:
    if _is_placeholder_key(api_key):
        return CheckResult(
            "opendart_api",
            True,
            "선택 미설정 (기업 공시·재무 정밀 쇼츠 사용 시 .env에 OPENDART_API_KEY 입력)",
        )
    try:
        resp = requests.get(
            f"{DEFAULT_OPENDART_BASE_URL}/list.json",
            params={"crtfc_key": api_key.strip(), "page_count": 1},
            timeout=10,
        )
        resp.raise_for_status()
        status = str(resp.json().get("status", ""))
        if status in {"000", "013"}:
            return CheckResult("opendart_api", True, f"OpenDART 연결 정상 (status={status})")
        return CheckResult("opendart_api", False, f"OpenDART API 오류 (status={status})")
    except (requests.RequestException, ValueError) as exc:
        return CheckResult("opendart_api", False, f"OpenDART 연결 실패: {exc}")


def _check_coupang_partners(access_key: str, secret_key: str) -> CheckResult:
    """시간당 호출 한도 보호를 위해 실제 API 호출 없이 키 설정 여부만 확인한다."""
    if _is_placeholder_key(access_key) or _is_placeholder_key(secret_key):
        return CheckResult("coupang_partners", True, "선택 미설정 (승인 전 CSV 수동 모드: coupang_partners import-csv)")
    return CheckResult("coupang_partners", True, "키 감지 (호출 생략: 시간당 한도 보호)")


def run_all_checks(cfg: AppConfig | None = None) -> list[CheckResult]:
    results: list[CheckResult] = [
        _check_python(),
        _check_binary("ffmpeg"),
        _check_binary("ffprobe"),
    ]
    results.extend(_check_workspace_structure())
    results.append(
        _check_asset_dir("korean_font", FONTS_DIR, FONT_SUFFIXES, "assets/fonts/에 한글 폰트(.ttf/.otf) 배치 필요")
    )
    results.append(
        _check_asset_dir("bgm_audio", BGM_DIR, AUDIO_SUFFIXES, "assets/audio/bgm/에 무료 BGM 배치 필요")
    )
    results.append(
        _check_asset_dir("sfx_audio", SFX_DIR, AUDIO_SUFFIXES, "assets/audio/sfx/에 무료 SFX 배치 필요")
    )

    if cfg is None:
        try:
            cfg = load_config()
        except ValueError as exc:
            results.append(CheckResult("config", False, str(exc)))
            return results

    results.append(
        CheckResult(
            "production_mode_config",
            True,
            f"mode={cfg.video_production_mode.value}, batch={cfg.flow_batch_size}, "
            f"omni={cfg.omni_video_resolution}(${cfg.omni_cost_per_clip_usd:.3f}/s), "
            f"run_cap=${cfg.max_run_budget_usd:.2f}, month_soft_cap=${cfg.monthly_soft_cap_usd:.2f}",
        )
    )
    results.append(_check_edge_tts(cfg.edge_tts_voice))
    results.append(_check_dir_read_write("workspace_runs_dir", RUNS_DIR, "워크스페이스 산출물 저장"))
    results.append(_check_chrome_download_dir(cfg.chrome_download_dir))
    results.append(_check_obsidian_wiki(cfg.obsidian_wiki_dir))
    results.append(_check_youtube_api(cfg.youtube_api_key))
    results.append(_check_gemini_model(cfg.gemini_api_key, cfg.gemini_analysis_model))
    results.append(_check_opendart_api(cfg.opendart_api_key))
    results.append(_check_coupang_partners(cfg.coupang_access_key, cfg.coupang_secret_key))
    return results


def _has_files_with_suffix(directory: Path, suffixes: tuple[str, ...]) -> bool:
    if not directory.is_dir():
        return False
    return any(p.is_file() and p.suffix.lower() in suffixes for p in directory.iterdir())


def _bootstrap_korean_font(fonts_dir: Path) -> CheckResult:
    """기본 무료 상업용(OFL) 한글 폰트 3종을 누락분만 다운로드하고 무결성을 검증한다."""
    fonts_dir.mkdir(parents=True, exist_ok=True)
    installed: list[str] = []
    skipped: list[str] = []
    errors: list[str] = []

    for filename, url in DEFAULT_FONT_SOURCES:
        dest_path = fonts_dir / filename
        if dest_path.is_file():
            skipped.append(filename)
            continue
        tmp_path = fonts_dir / f".{filename}.tmp"
        try:
            with urllib.request.urlopen(url, timeout=20) as resp:
                data = resp.read()
            tmp_path.write_bytes(data)
            ImageFont.truetype(str(tmp_path), 48)
            tmp_path.replace(dest_path)
            installed.append(filename)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            errors.append(f"{filename}: {exc}")

    if installed:
        detail = f"무료 상업용 한글 폰트 {len(installed)}종 설치 완료 ({', '.join(installed)})"
        if errors:
            detail += f" / 일부 실패: {'; '.join(errors)}"
        return CheckResult("bootstrap_font", True, detail)
    if skipped or _has_files_with_suffix(fonts_dir, FONT_SUFFIXES):
        detail = f"기본 폰트 {len(skipped)}종 유지 (스킵)"
        if errors:
            detail += f" / 일부 실패: {'; '.join(errors)}"
        return CheckResult("bootstrap_font", True, detail)
    return CheckResult("bootstrap_font", False, f"한글 폰트 자동 다운로드 실패 ({'; '.join(errors)})")


def _run_ffmpeg(args: list[str], out_path: Path) -> None:
    result = subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args, str(out_path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or "알 수 없는 ffmpeg 오류"
        raise RuntimeError(f"{out_path.name} 생성 실패: {detail}")


def _bootstrap_bgm(bgm_dir: Path) -> CheckResult:
    """기본 BGM이 없으면 로컬 FFmpeg로 10초 앰비언트 코드 루프 WAV를 생성한다."""
    bgm_dir.mkdir(parents=True, exist_ok=True)
    if _has_files_with_suffix(bgm_dir, AUDIO_SUFFIXES):
        return CheckResult("bootstrap_bgm", True, "기존 BGM 유지 (스킵)")

    out_path = bgm_dir / "default_bgm_loop.wav"
    try:
        _run_ffmpeg(
            [
                "-f",
                "lavfi",
                "-i",
                "aevalsrc=0.08*sin(2*PI*220*t)+0.06*sin(2*PI*277.18*t)+0.06*sin(2*PI*329.63*t):s=44100:d=10",
                "-af",
                "lowpass=f=900,afade=t=in:st=0:d=1.0,afade=t=out:st=9.0:d=1.0",
                "-ac",
                "2",
            ],
            out_path,
        )
        return CheckResult("bootstrap_bgm", True, f"로컬 기본 BGM 자동 생성 완료 ({out_path.name})")
    except (RuntimeError, FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return CheckResult("bootstrap_bgm", False, str(exc))


def _bootstrap_sfx(sfx_dir: Path) -> CheckResult:
    """기본 SFX가 없으면 로컬 FFmpeg로 팝/딩/후쉬 기본 효과음 3종 WAV를 생성한다."""
    sfx_dir.mkdir(parents=True, exist_ok=True)
    if _has_files_with_suffix(sfx_dir, AUDIO_SUFFIXES):
        return CheckResult("bootstrap_sfx", True, "기존 SFX 유지 (스킵)")

    specs: tuple[tuple[str, list[str]], ...] = (
        (
            "sfx_pop.wav",
            [
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=520:sample_rate=44100:duration=0.18",
                "-af",
                "afade=t=in:st=0:d=0.01,afade=t=out:st=0.05:d=0.13,volume=0.35",
            ],
        ),
        (
            "sfx_ding.wav",
            [
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=1046.5:sample_rate=44100:duration=0.35",
                "-af",
                "afade=t=in:st=0:d=0.01,afade=t=out:st=0.08:d=0.27,volume=0.30",
            ],
        ),
        (
            "sfx_whoosh.wav",
            [
                "-f",
                "lavfi",
                "-i",
                "anoisesrc=color=pink:sample_rate=44100:duration=0.30",
                "-af",
                "bandpass=f=1200:width_type=h:w=800,afade=t=in:st=0:d=0.08,afade=t=out:st=0.14:d=0.16,volume=0.35",
            ],
        ),
    )
    created: list[str] = []
    try:
        for filename, args in specs:
            _run_ffmpeg(args, sfx_dir / filename)
            created.append(filename)
        return CheckResult("bootstrap_sfx", True, f"로컬 기본 SFX 3종 자동 생성 완료 ({', '.join(created)})")
    except (RuntimeError, FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return CheckResult("bootstrap_sfx", False, str(exc))


def bootstrap_local_assets(
    fonts_dir: Path = FONTS_DIR,
    bgm_dir: Path = BGM_DIR,
    sfx_dir: Path = SFX_DIR,
) -> list[CheckResult]:
    """누락된 로컬 기본 자산(한글 폰트, BGM, SFX)을 자동으로 다운로드·생성한다."""
    results = [_bootstrap_korean_font(fonts_dir)]
    if shutil.which("ffmpeg") is None:
        results.append(CheckResult("bootstrap_bgm", False, "ffmpeg 실행 파일을 찾을 수 없어 BGM 생성 불가"))
        results.append(CheckResult("bootstrap_sfx", False, "ffmpeg 실행 파일을 찾을 수 없어 SFX 생성 불가"))
        return results
    results.append(_bootstrap_bgm(bgm_dir))
    results.append(_bootstrap_sfx(sfx_dir))
    return results


def collect_onboarding_hints(
    *,
    anchors_dir: Path | None = None,
    series_dir: Path | None = None,
) -> list[str]:
    """기본 세팅 통과 후 제작 전 권장 온보딩(메인 캐릭터 IP · 첫 시리즈 · 훅 시딩) 안내를 수집한다."""
    from scripts.character_forge import list_locked_characters
    from scripts.series_manager import list_series

    hints: list[str] = []
    if not list_locked_characters(anchors_dir=anchors_dir):
        hints.append(
            "메인 캐릭터(IP) 미등록: 'python -m scripts.character_forge create ...'로 고정 캐릭터를 먼저 생성·잠그면 쇼츠/웹툰 일관성이 유지됩니다 (오브젝트 전용 카드뉴스는 건너뛰기 가능)."
        )
    if not list_series(series_dir=series_dir):
        hints.append(
            "첫 시리즈 미등록(선택): 'python -m scripts.series_manager create ...'로 목적/화풍/CTA를 미리 등록하거나 'python -m scripts.hook_miner mine'으로 주력 키워드 인기 훅을 시딩해 보세요."
        )
    return hints


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="무과금 Phase 0 환경 검증 및 로컬 기본 자산 자동 세팅")
    parser.add_argument(
        "--bootstrap-assets",
        action="store_true",
        help="누락된 한글 폰트(무료 상업용) 다운로드 및 로컬 FFmpeg 기본 BGM/SFX 자동 생성",
    )
    args = parser.parse_args(argv)

    if args.bootstrap_assets:
        for item in bootstrap_local_assets():
            tag = "PASS" if item.passed else "FAIL"
            print(f"[{tag}] {item.name}: {item.detail}")
        print()

    results = run_all_checks()
    failed = 0
    for item in results:
        tag = "PASS" if item.passed else "FAIL"
        if not item.passed:
            failed += 1
        print(f"[{tag}] {item.name}: {item.detail}")

    print(f"\n요약: {len(results) - failed}/{len(results)} PASS")
    if failed == 0:
        hints = collect_onboarding_hints()
        if hints:
            print("\n[NEXT ONBOARDING]")
            for hint in hints:
                print(f"  - {hint}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

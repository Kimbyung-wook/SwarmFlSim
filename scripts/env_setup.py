"""IMP-API-032: SwarmFlSim 이식 환경 자동 탐색·진단·설정 CLI 및 tkinter 설정 창.

핵심 UX: 대표 설치 경로 자동 탐색 → 미발견 항목만 사용자에게 질의/입력 요청 → swarm.env / CMakeUserPresets.json 저장.

사용법:
  python scripts/env_setup.py check
  python scripts/env_setup.py init [--out swarm.env] [--write-presets] [--presets-out CMakeUserPresets.json] [--ask-all] [--non-interactive]
  python scripts/env_setup.py gui

- Python 3.12 표준 라이브러리만 사용한다 (`tkinter`는 `gui` 모드에서만 지연 임포트).
- `swarm.env` 및 `CMakeUserPresets.json`은 `.gitignore` 대상이다.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from swarm_env import (  # noqa: E402
    ROOT,
    build_cmake_prefix_path,
    load_swarm_env,
    parse_env_file,
    resolve_build_dir,
    resolve_dds_build_dir,
    zenoh_lib_dirs,
)


@dataclass(frozen=True)
class FieldSpec:
    key: str
    desc: str
    is_dir: bool
    os_scope: str  # "all" | "windows" | "posix"
    prompt_when_missing: bool
    install_guide: str


FIELD_SPECS: list[FieldSpec] = [
    FieldSpec(
        "VCPKG_ROOT",
        "Windows vcpkg 루트 디렉터리",
        True,
        "windows",
        True,
        "git clone https://github.com/microsoft/vcpkg 후 bootstrap-vcpkg.bat 실행 (시그니처: scripts/buildsystems/vcpkg.cmake). 상세: docs/61_portable_setup.md",
    ),
    FieldSpec(
        "VCPKG_BUILDTREES_ROOT",
        "vcpkg 짧은 빌드 트리 경로 (선택, C1083 회피)",
        True,
        "windows",
        False,
        "Windows 경로 길이 제한(C1083) 회피용 짧은 디렉터리(예: C:/b/bt). 미설정 시 vcpkg 기본값 사용.",
    ),
    FieldSpec(
        "VS_VCVARS",
        "Visual Studio vcvars64.bat 경로 (비우면 vswhere 자동 탐지)",
        False,
        "windows",
        True,
        "Visual Studio 2022 Build Tools(C++ 데스크톱 개발 워크로드) 설치 후 VC/Auxiliary/Build/vcvars64.bat 경로 지정.",
    ),
    FieldSpec(
        "SWARM_ZENOH_PREFIX",
        "Zenoh C/C++ 접두 경로 (zenoh-c + zenoh-cpp 1.10.2)",
        True,
        "all",
        True,
        "zenoh-c 1.10.2 standalone + zenoh-cpp 1.10.2 헤더/CMake 패키지를 배치한 경로 (시그니처: lib/cmake/zenohc 또는 include/zenoh.hxx). 상세: docs/61_portable_setup.md",
    ),
    FieldSpec(
        "SWARM_ZENOH_LIB",
        "Zenoh 동적 라이브러리 디렉터리 (선택)",
        True,
        "all",
        False,
        "SWARM_ZENOH_PREFIX/lib 또는 bin에 zenohc.dll / libzenohc.so가 있으면 자동 탐지됩니다.",
    ),
    FieldSpec(
        "SWARM_MCAP_PREFIX",
        "MCAP v2.2.0 헤더 접두 경로 (Linux/MSYS2)",
        True,
        "posix",
        True,
        "git clone --depth 1 --branch releases/cpp/v2.2.0 https://github.com/foxglove/mcap 후 include/mcap/mcap.hpp 상위 경로 지정.",
    ),
    FieldSpec(
        "SWARM_CYCLONEDDS_PREFIX",
        "Cyclone DDS 0.10.x 접두 경로 (선택, --l1-bus dds 사용 시)",
        True,
        "all",
        True,
        "Ubuntu: sudo apt install cyclonedds-dev cyclonedds-tools (또는 ~/.local/cyclonedds 심볼릭 접두) / Windows: vcpkg feature dds. 미사용 시 Enter로 건너뛰기.",
    ),
    FieldSpec(
        "SWARM_CMAKE_PREFIX_PATH",
        "추가 CMake 탐색 경로 (선택)",
        False,
        "all",
        False,
        "추가 find_package 경로가 필요할 때 OS 구분자(';' 또는 ':')로 나열합니다.",
    ),
    FieldSpec(
        "SWARM_BUILD_DIR",
        "기본 C++ 빌드 디렉터리",
        True,
        "all",
        False,
        "비우면 build/msvc-debug 또는 build/linux-release 등 OS 기본 빌드 디렉터리를 자동 선택합니다.",
    ),
    FieldSpec(
        "SWARM_DDS_BUILD_DIR",
        "SWARM_BUS_WITH_DDS=ON C++ 빌드 디렉터리 (선택)",
        True,
        "all",
        False,
        "DDS L1 E2E(qa/test_dds_l1_e2e.py) 실행용 SWARM_BUS_WITH_DDS=ON 빌드 디렉터리.",
    ),
    FieldSpec(
        "SWARM_AGRA_LACAL",
        "agra_lacal 경로 (기본 third_party/agra_lacal)",
        True,
        "all",
        True,
        "저장소 루트에서 git submodule update --init --recursive 실행 (시그니처: schema/A-GRA_MessageDefinitions_v6_0_a.xsd).",
    ),
    FieldSpec(
        "SWARM_WSL_DISTRO",
        "WSL2 배포판 이름 (선택, 예: Ubuntu-26.04)",
        False,
        "windows",
        False,
        "비우면 설치된 WSL2 배포판 중 Ubuntu-26.04 → Ubuntu-24.04 순으로 자동 탐지합니다.",
    ),
    FieldSpec(
        "SWARM_WSL_PY",
        "WSL2 Python 실행 파일 경로 (선택)",
        False,
        "windows",
        False,
        "비우면 WSL2 내부 $HOME/swarm_wsl26_venv 또는 $HOME/swarm_wsl_venv에서 자동 탐지합니다.",
    ),
    FieldSpec(
        "SWARM_WSL_BUILD",
        "WSL2 Linux 빌드 디렉터리 (선택)",
        False,
        "windows",
        False,
        "비우면 WSL2 내부 $HOME/build-linux26-dds, $HOME/build-linux-release 등에서 자동 탐지합니다.",
    ),
]

SPEC_BY_KEY: dict[str, FieldSpec] = {spec.key: spec for spec in FIELD_SPECS}
ENV_FIELDS: list[tuple[str, str, bool]] = [(s.key, s.desc, s.is_dir) for s in FIELD_SPECS]


@dataclass
class CheckItem:
    name: str
    required: bool
    ok: bool
    detail: str
    hint: str


@dataclass
class DetectedField:
    key: str
    value: str
    source: str  # "env" | "swarm.env" | "auto" | "missing"
    detected: bool
    spec: FieldSpec


def _is_windows(target_os: str | None = None) -> bool:
    if target_os is not None:
        return target_os.lower().startswith("win")
    return os.name == "nt"


def _spec_active_for_os(spec: FieldSpec, *, is_win: bool) -> bool:
    if spec.os_scope == "all":
        return True
    return spec.os_scope == ("windows" if is_win else "posix")


def _first_line(cmd: list[str]) -> str:
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True, timeout=5)
        for line in out.splitlines():
            s = line.strip()
            if s:
                return s
    except Exception:  # noqa: BLE001
        pass
    return ""


def _resolve_path(raw: str, root: Path = ROOT) -> Path:
    p = Path(os.path.expanduser(raw.strip()))
    return p if p.is_absolute() else (root / p)


def validate_field_value(
    key: str,
    raw_value: str,
    *,
    root: Path = ROOT,
    target_os: str | None = None,
) -> tuple[bool, str]:
    """사용자 입력 또는 후보 경로를 시그니처 파일 존재 여부로 검증한다."""
    val = raw_value.strip()
    if not val:
        return False, "빈 값"
    is_win = _is_windows(target_os)
    p = _resolve_path(val, root)

    if key == "VCPKG_ROOT":
        sig = p / "scripts" / "buildsystems" / "vcpkg.cmake"
        return (True, str(sig)) if sig.is_file() else (False, f"시그니처 파일 없음: {sig}")

    if key == "VS_VCVARS":
        if p.is_file():
            return True, str(p)
        return False, f"vcvars64.bat 파일 없음: {p}"

    if key == "SWARM_ZENOH_PREFIX":
        sigs = (
            p / "lib" / "cmake" / "zenohc" / "zenohcConfig.cmake",
            p / "lib" / "cmake" / "zenohc",
            p / "include" / "zenoh.hxx",
        )
        for s in sigs:
            if s.exists():
                return True, str(s)
        return False, f"Zenoh 시그니처(lib/cmake/zenohc 또는 include/zenoh.hxx) 없음: {p}"

    if key == "SWARM_ZENOH_LIB":
        lib_name = "zenohc.dll" if is_win else "libzenohc.so"
        sig = p / lib_name
        return (True, str(sig)) if sig.is_file() else (False, f"라이브러리 없음: {sig}")

    if key == "SWARM_MCAP_PREFIX":
        sigs = (p / "include" / "mcap" / "mcap.hpp", p / "mcap" / "mcap.hpp")
        for s in sigs:
            if s.is_file():
                return True, str(s)
        return False, f"MCAP 헤더(include/mcap/mcap.hpp) 없음: {p}"

    if key == "SWARM_CYCLONEDDS_PREFIX":
        sigs = (
            p / "include" / "dds" / "dds.h",
            p / "lib" / "cmake" / "CycloneDDS" / "CycloneDDSConfig.cmake",
            p / "lib" / "cmake" / "CycloneDDS",
        )
        for s in sigs:
            if s.exists():
                return True, str(s)
        if not is_win and (p / "lib").is_dir():
            for match in (p / "lib").glob("*/cmake/CycloneDDS/CycloneDDSConfig.cmake"):
                return True, str(match)
        return False, f"CycloneDDS 시그니처(include/dds/dds.h 또는 lib/cmake/CycloneDDS) 없음: {p}"

    if key == "SWARM_AGRA_LACAL":
        sig = p / "schema" / "A-GRA_MessageDefinitions_v6_0_a.xsd"
        return (True, str(sig)) if sig.is_file() else (False, f"공개 A-GRA XSD 없음: {sig}")

    if key == "SWARM_DDS_BUILD_DIR":
        cache = p / "CMakeCache.txt"
        if cache.is_file() and "SWARM_BUS_WITH_DDS:BOOL=ON" in cache.read_text(encoding="utf-8", errors="ignore"):
            return True, str(cache)
        return False, f"SWARM_BUS_WITH_DDS=ON 빌드 캐시 없음: {cache}"

    return True, val


def _find_vs_vcvars(env: Mapping[str, str], *, is_win: bool) -> Path | None:
    if not is_win:
        return None
    explicit = env.get("VS_VCVARS", "").strip()
    if explicit:
        p = Path(os.path.expanduser(explicit))
        if p.is_file():
            return p
    for pf_var in ("ProgramFiles(x86)", "PROGRAMFILES(X86)", "ProgramFiles", "PROGRAMFILES"):
        pf = env.get(pf_var, "")
        if not pf:
            continue
        vswhere = Path(pf) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
        if vswhere.is_file():
            try:
                install = subprocess.check_output(
                    [
                        str(vswhere),
                        "-latest",
                        "-products",
                        "*",
                        "-requires",
                        "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                        "-property",
                        "installationPath",
                    ],
                    text=True,
                    timeout=10,
                ).strip()
                if install:
                    cand = Path(install) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
                    if cand.is_file():
                        return cand
            except Exception:  # noqa: BLE001
                pass
        # vswhere COM 조회가 제한된 셸에서도 설치 루트를 동적으로 탐색
        vs_root = Path(pf) / "Microsoft Visual Studio"
        if vs_root.is_dir():
            for cand in sorted(vs_root.glob("*/*/VC/Auxiliary/Build/vcvars64.bat"), reverse=True):
                if cand.is_file():
                    return cand
    return None


def _vcpkg_candidates(env: Mapping[str, str], *, is_win: bool) -> list[Path]:
    cands: list[Path] = []
    if env.get("VCPKG_ROOT"):
        cands.append(Path(os.path.expanduser(env["VCPKG_ROOT"])))
    exe = shutil.which("vcpkg")
    if exe:
        cands.append(Path(exe).resolve().parent)
    cands.append(Path.home() / "vcpkg")
    if is_win:
        cands.extend([
            Path("C:/vcpkg"),
            Path("C:/dev/vcpkg"),
            Path("D:/vcpkg"),
            Path("D:/dev/vcpkg"),
        ])
    return cands


def _find_vcpkg_root(env: Mapping[str, str], *, is_win: bool | None = None) -> Path | None:
    win = os.name == "nt" if is_win is None else is_win
    for c in _vcpkg_candidates(env, is_win=win):
        if (c / "scripts" / "buildsystems" / "vcpkg.cmake").is_file():
            return c
    return None


def _zenoh_candidates(env: Mapping[str, str], *, is_win: bool) -> list[Path]:
    cands: list[Path] = []
    if env.get("SWARM_ZENOH_PREFIX"):
        cands.append(Path(os.path.expanduser(env["SWARM_ZENOH_PREFIX"])))
    for part in build_cmake_prefix_path(env).split(os.pathsep):
        if part:
            cands.append(Path(part))
    cands.append(Path.home() / "zenoh")
    if is_win:
        cands.extend([
            Path("C:/dev/zenoh"),
            Path("C:/zenoh"),
            Path("D:/dev/zenoh"),
        ])
    else:
        cands.extend([
            Path("/usr/local"),
            Path("/opt/zenoh"),
        ])
    return cands


def _find_zenoh_prefix(env: Mapping[str, str], *, is_win: bool | None = None) -> Path | None:
    win = os.name == "nt" if is_win is None else is_win
    for c in _zenoh_candidates(env, is_win=win):
        if (
            (c / "lib" / "cmake" / "zenohc" / "zenohcConfig.cmake").is_file()
            or (c / "lib" / "cmake" / "zenohc").is_dir()
            or (c / "include" / "zenoh.hxx").is_file()
        ):
            return c
    return None


def _mcap_candidates(env: Mapping[str, str]) -> list[Path]:
    cands: list[Path] = []
    if env.get("SWARM_MCAP_PREFIX"):
        cands.append(Path(os.path.expanduser(env["SWARM_MCAP_PREFIX"])))
    if env.get("MCAP_INCLUDE_DIR"):
        p = Path(os.path.expanduser(env["MCAP_INCLUDE_DIR"]))
        cands.append(p.parent if p.name == "include" else p)
    for part in build_cmake_prefix_path(env).split(os.pathsep):
        if part:
            cands.append(Path(part))
    cands.extend([
        Path.home() / "mcap",
        Path("/usr/local"),
        Path("/opt/mcap"),
    ])
    return cands


def _find_mcap_prefix(env: Mapping[str, str]) -> Path | None:
    for c in _mcap_candidates(env):
        if (c / "include" / "mcap" / "mcap.hpp").is_file() or (c / "mcap" / "mcap.hpp").is_file():
            return c
    return None


def _cyclonedds_candidates(env: Mapping[str, str], *, is_win: bool) -> list[Path]:
    cands: list[Path] = []
    for k in ("SWARM_CYCLONEDDS_PREFIX", "CYCLONEDDS_HOME"):
        if env.get(k):
            cands.append(Path(os.path.expanduser(env[k])))
    if is_win:
        cands.extend([
            Path.home() / "cyclonedds",
            Path("C:/dev/cyclonedds"),
        ])
    else:
        cands.extend([
            Path.home() / ".local" / "cyclonedds",
            Path("/usr"),
            Path("/usr/local"),
        ])
    return cands


def _find_cyclonedds_prefix(env: Mapping[str, str], *, is_win: bool | None = None) -> Path | None:
    win = os.name == "nt" if is_win is None else is_win
    for c in _cyclonedds_candidates(env, is_win=win):
        if (
            (c / "include" / "dds" / "dds.h").is_file()
            or (c / "lib" / "cmake" / "CycloneDDS" / "CycloneDDSConfig.cmake").is_file()
            or (c / "lib" / "cmake" / "CycloneDDS").is_dir()
        ):
            return c
    if not win:
        for _p in Path("/usr/lib").glob("*/cmake/CycloneDDS/CycloneDDSConfig.cmake"):
            return Path("/usr")
    return None


def detect_environment(
    root: Path = ROOT,
    env: Mapping[str, str] | None = None,
    *,
    target_os: str | None = None,
) -> dict[str, DetectedField]:
    """우선순위(os.environ > 기존 swarm.env > OS별 관례 경로 후보)로 전체 설정 항목을 자동 탐색한다."""
    is_win = _is_windows(target_os)
    raw_env = dict(os.environ if env is None else env)
    file_env = parse_env_file(root / "swarm.env")
    merged = dict(raw_env)
    for k, v in file_env.items():
        if not merged.get(k):
            merged[k] = v

    results: dict[str, DetectedField] = {}

    def _explicit_source(key: str) -> tuple[str, str]:
        if raw_env.get(key, "").strip():
            return raw_env[key].strip(), "env"
        if file_env.get(key, "").strip():
            return file_env[key].strip(), "swarm.env"
        return "", "missing"

    def _record(spec: FieldSpec, val: str, source: str) -> None:
        results[spec.key] = DetectedField(
            key=spec.key,
            value=val,
            source=source if val else "missing",
            detected=bool(val),
            spec=spec,
        )
        if val and not merged.get(spec.key):
            merged[spec.key] = val

    for spec in FIELD_SPECS:
        key = spec.key
        explicit_val, explicit_src = _explicit_source(key)
        if explicit_val:
            ok, _ = validate_field_value(key, explicit_val, root=root, target_os=target_os)
            if ok:
                _record(spec, explicit_val, explicit_src)
                continue

        auto_val = ""
        if key == "VCPKG_ROOT" and is_win:
            vp = _find_vcpkg_root(merged, is_win=is_win)
            if vp is not None:
                auto_val = str(vp)
        elif key == "VS_VCVARS" and is_win:
            vc = _find_vs_vcvars(merged, is_win=is_win)
            if vc is not None:
                auto_val = str(vc)
        elif key == "SWARM_ZENOH_PREFIX":
            zp = _find_zenoh_prefix(merged, is_win=is_win)
            if zp is not None:
                auto_val = zp.as_posix()
        elif key == "SWARM_ZENOH_LIB":
            zlibs = zenoh_lib_dirs(merged)
            if zlibs:
                auto_val = zlibs[0].as_posix()
        elif key == "SWARM_MCAP_PREFIX" and not is_win:
            mp = _find_mcap_prefix(merged)
            if mp is not None:
                auto_val = mp.as_posix()
        elif key == "SWARM_CYCLONEDDS_PREFIX":
            cp = _find_cyclonedds_prefix(merged, is_win=is_win)
            if cp is not None:
                auto_val = cp.as_posix()
        elif key == "SWARM_BUILD_DIR":
            bd = resolve_build_dir(root, env=merged)
            ext = ".exe" if is_win else ""
            if (bd / "core" / f"swarm_core{ext}").is_file():
                try:
                    auto_val = bd.relative_to(root).as_posix()
                except ValueError:
                    auto_val = bd.as_posix()
        elif key == "SWARM_DDS_BUILD_DIR":
            dbd = resolve_dds_build_dir(root, env=merged)
            if dbd is not None:
                try:
                    auto_val = dbd.relative_to(root).as_posix()
                except ValueError:
                    auto_val = dbd.as_posix()
        elif key == "SWARM_AGRA_LACAL":
            lacal = root / "third_party" / "agra_lacal"
            if (lacal / "schema" / "A-GRA_MessageDefinitions_v6_0_a.xsd").is_file():
                auto_val = "third_party/agra_lacal"

        if auto_val:
            _record(spec, auto_val, "auto")
        else:
            _record(spec, "", "missing")

    return results


def detect_defaults(
    root: Path = ROOT,
    env: Mapping[str, str] | None = None,
    *,
    target_os: str | None = None,
) -> dict[str, str]:
    """현재 호스트에서 자동 탐지 가능한 swarm.env 기본값을 채워 반환한다."""
    detected = detect_environment(root, env=env, target_os=target_os)
    return {k: df.value for k, df in detected.items()}


def format_detection_summary(
    detected: Mapping[str, DetectedField],
    *,
    target_os: str | None = None,
) -> str:
    """자동 탐색 결과를 [자동 탐지] / [미발견] 표로 요약 포맷한다."""
    is_win = _is_windows(target_os)
    lines = [
        "-" * 96,
        f"{'항목':<26} {'상태':<12} {'출처':<10} {'탐지 값'}",
        "-" * 96,
    ]
    for spec in FIELD_SPECS:
        if not _spec_active_for_os(spec, is_win=is_win):
            continue
        df = detected[spec.key]
        if df.detected:
            badge = "[자동 탐지]"
            src = df.source
            val = df.value
        else:
            badge = "[미발견]" if spec.prompt_when_missing else "[선택/미설정]"
            src = "-"
            val = "(미설정)"
        lines.append(f"{spec.key:<26} {badge:<12} {src:<10} {val}")
    lines.append("-" * 96)
    return "\n".join(lines)


def run_checks(root: Path = ROOT, env: Mapping[str, str] | None = None) -> list[CheckItem]:
    """필수/선택 빌드·실행 도구와 외부 의존성 가용성을 점검한다."""
    merged = dict(os.environ if env is None else env)
    for k, v in parse_env_file(root / "swarm.env").items():
        if not merged.get(k):
            merged[k] = v

    items: list[CheckItem] = []

    cmake = shutil.which("cmake")
    items.append(CheckItem(
        "cmake", True, bool(cmake),
        f"{cmake} ({_first_line([cmake, '--version'])})" if cmake else "미설치",
        "CMake 3.24+ 설치 (winget install Kitware.CMake / sudo apt install cmake)",
    ))

    ninja = shutil.which("ninja")
    if not ninja and os.name == "nt":
        vc = _find_vs_vcvars(merged, is_win=True)
        if vc is not None:
            vs_ninja = vc.parents[3] / "Common7" / "IDE" / "CommonExtensions" / "Microsoft" / "CMake" / "Ninja" / "ninja.exe"
            if vs_ninja.is_file():
                ninja = str(vs_ninja)
    items.append(CheckItem(
        "ninja", True, bool(ninja),
        f"{ninja} ({_first_line([ninja, '--version'])})" if ninja else "미설치",
        "Ninja 설치 (winget install Ninja-build.Ninja / sudo apt install ninja-build)",
    ))

    if os.name == "nt":
        vcpkg = _find_vcpkg_root(merged, is_win=True)
        items.append(CheckItem(
            "vcpkg", True, vcpkg is not None,
            str(vcpkg) if vcpkg else "미탐지",
            SPEC_BY_KEY["VCPKG_ROOT"].install_guide,
        ))
        cl = shutil.which("cl")
        vcvars = _find_vs_vcvars(merged, is_win=True)
        items.append(CheckItem(
            "VS BuildTools", True, bool(cl or vcvars),
            str(cl or vcvars) if (cl or vcvars) else "미탐지",
            SPEC_BY_KEY["VS_VCVARS"].install_guide,
        ))
    else:
        gxx = shutil.which("g++")
        items.append(CheckItem(
            "g++", True, bool(gxx),
            f"{gxx} ({_first_line([gxx, '--version'])})" if gxx else "미설치",
            "sudo apt install build-essential",
        ))

    zenoh = _find_zenoh_prefix(merged)
    items.append(CheckItem(
        "zenoh (C/C++)", False, zenoh is not None,
        str(zenoh) if zenoh else "미탐지 (memory 백엔드만 빌드됨)",
        SPEC_BY_KEY["SWARM_ZENOH_PREFIX"].install_guide,
    ))

    if os.name == "nt":
        vcpkg = _find_vcpkg_root(merged, is_win=True)
        mcap = _find_mcap_prefix(merged)
        ok_mcap = (vcpkg is not None) or (mcap is not None)
        items.append(CheckItem(
            "mcap (Logger)", False, ok_mcap,
            str(mcap) if mcap else ("vcpkg.json 자동 제공" if vcpkg else "미탐지"),
            "MSVC는 vcpkg 자동 제공; MSYS2는 mcap v2.2.0 클론 후 SWARM_MCAP_PREFIX 지정",
        ))
    else:
        mcap = _find_mcap_prefix(merged)
        items.append(CheckItem(
            "mcap (Logger)", False, mcap is not None,
            str(mcap) if mcap else "미탐지 (logger/ 건너뜀)",
            SPEC_BY_KEY["SWARM_MCAP_PREFIX"].install_guide,
        ))

    dds = _find_cyclonedds_prefix(merged)
    items.append(CheckItem(
        "cyclonedds (선택)", False, dds is not None,
        str(dds) if dds else "미탐지 (기본 SWARM_BUS_WITH_DDS=OFF 사용 시 불필요)",
        SPEC_BY_KEY["SWARM_CYCLONEDDS_PREFIX"].install_guide,
    ))

    uv = shutil.which("uv") or (
        str(Path.home() / ".local" / "bin" / "uv") if (Path.home() / ".local" / "bin" / "uv").is_file() else None
    )
    items.append(CheckItem(
        "uv (Python)", True, bool(uv),
        f"{uv} ({_first_line([uv, '--version'])})" if uv else "미설치",
        "winget install astral-sh.uv / curl -LsSf https://astral.sh/uv/install.sh | sh",
    ))

    node = shutil.which("node")
    npm = shutil.which("npm")
    items.append(CheckItem(
        "node / npm (UI)", False, bool(node and npm),
        f"{node} ({_first_line([node, '--version'])})" if (node and npm) else "미설치 (UI 미실행 시 선택)",
        "Node.js 20 LTS 설치 (UI/Traffic Monitor 개발 시 필요)",
    ))

    lacal_raw = merged.get("SWARM_AGRA_LACAL", "").strip()
    lacal = _resolve_path(lacal_raw, root) if lacal_raw else (root / "third_party" / "agra_lacal")
    xsd = lacal / "schema" / "A-GRA_MessageDefinitions_v6_0_a.xsd"
    items.append(CheckItem(
        "agra_lacal (서브모듈)", False, xsd.is_file(),
        str(lacal) if xsd.is_file() else f"미초기화 ({lacal})",
        SPEC_BY_KEY["SWARM_AGRA_LACAL"].install_guide,
    ))

    return items


def format_check_report(items: list[CheckItem], root: Path = ROOT) -> str:
    lines = [
        f"SwarmFlSim 환경 점검 ({platform.system()} {platform.release()}, repo={root})",
        f"swarm.env: {'존재' if (root / 'swarm.env').is_file() else '없음 (scripts/env_setup.py init 으로 생성 가능)'}",
        "-" * 96,
        f"{'항목':<22} {'구분':<6} {'상태':<6} {'탐지 경로 / 정보'}",
        "-" * 96,
    ]
    missing_hints: list[tuple[str, str]] = []
    for it in items:
        kind = "필수" if it.required else "선택"
        status = "OK" if it.ok else ("MISS" if it.required else "NONE")
        lines.append(f"{it.name:<22} {kind:<6} {status:<6} {it.detail}")
        if not it.ok:
            missing_hints.append((it.name, it.hint))
    lines.append("-" * 96)
    req_ok = sum(1 for i in items if i.required and i.ok)
    req_all = sum(1 for i in items if i.required)
    opt_ok = sum(1 for i in items if not i.required and i.ok)
    opt_all = sum(1 for i in items if not i.required)
    lines.append(f"요약: 필수 {req_ok}/{req_all}, 선택 {opt_ok}/{opt_all}")
    if missing_hints:
        lines.append("\n누락/선택 항목 조치 안내:")
        for name, hint in missing_hints:
            lines.append(f"  - [{name}] {hint}")
    return "\n".join(lines)


def write_swarm_env(
    path: Path,
    values: Mapping[str, str],
    *,
    detected: Mapping[str, DetectedField] | None = None,
) -> None:
    """키-값 맵을 표준 `swarm.env` 파일로 저장한다(미발견 항목은 주석/안내로 기록)."""
    lines = [
        "# SwarmFlSim 로컬 환경 설정 (scripts/env_setup.py 생성, .gitignore 대상)",
        "# 우선순위: OS 환경 변수 > swarm.env > 자동 탐지 기본값",
        "",
    ]
    for spec in FIELD_SPECS:
        key = spec.key
        val = (values.get(key) or "").strip()
        lines.append(f"# {spec.desc}")
        if val:
            if any(ch.isspace() for ch in val) or "#" in val:
                lines.append(f'{key}="{val}"')
            else:
                lines.append(f"{key}={val}")
        else:
            df = detected.get(key) if detected else None
            if df is not None and not df.detected and spec.prompt_when_missing:
                lines.append(f"# [미발견] {spec.install_guide}")
            lines.append(f"# {key}=")
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def generate_user_presets(
    values: Mapping[str, str],
    *,
    target_os: str | None = None,
) -> dict:
    """`CMakePresets.json`을 상속하는 로컬 `CMakeUserPresets.json` 사전을 생성한다."""
    is_win = _is_windows(target_os)
    prefix_cmake = build_cmake_prefix_path(values, sep=";")

    configure_presets: list[dict] = []
    build_presets: list[dict] = []
    test_presets: list[dict] = []

    if is_win:
        common_env: dict[str, str] = {}
        if values.get("VCPKG_ROOT"):
            common_env["VCPKG_ROOT"] = values["VCPKG_ROOT"]
        common_cache: dict[str, str] = {}
        if prefix_cmake:
            common_cache["CMAKE_PREFIX_PATH"] = prefix_cmake
        if values.get("VCPKG_BUILDTREES_ROOT"):
            common_cache["VCPKG_INSTALL_OPTIONS"] = f"--x-buildtrees-root={values['VCPKG_BUILDTREES_ROOT']}"

        for name, base, dds in (
            ("local-msvc-debug", "msvc-debug", False),
            ("local-msvc-release", "msvc-release", False),
            ("local-msvc-dds", "msvc-release", True),
        ):
            cache = dict(common_cache)
            if dds:
                cache["SWARM_BUS_WITH_DDS"] = "ON"
                cache["VCPKG_MANIFEST_FEATURES"] = "dds"
            entry: dict = {
                "name": name,
                "displayName": f"Local {name} (swarm.env)",
                "inherits": base,
            }
            if common_env:
                entry["environment"] = dict(common_env)
            if cache:
                entry["cacheVariables"] = cache
            configure_presets.append(entry)
            build_presets.append({"name": name, "configurePreset": name})
            test_presets.append({"name": name, "configurePreset": name, "output": {"outputOnFailure": True}})
    else:
        common_cache = {}
        if prefix_cmake:
            common_cache["CMAKE_PREFIX_PATH"] = prefix_cmake
        zlibs = zenoh_lib_dirs(values)
        common_env = {}
        if zlibs:
            common_env["LD_LIBRARY_PATH"] = ":".join(str(p) for p in zlibs) + ":$penv{LD_LIBRARY_PATH}"

        for name, base, dds in (
            ("local-linux-debug", "linux-debug", False),
            ("local-linux-release", "linux-release", False),
            ("local-linux-dds", "linux-release", True),
        ):
            cache = dict(common_cache)
            if dds:
                cache["SWARM_BUS_WITH_DDS"] = "ON"
                if values.get("SWARM_ZENOH_PREFIX"):
                    cache["SWARM_REQUIRE_ZENOH"] = "ON"
            entry = {
                "name": name,
                "displayName": f"Local {name} (swarm.env)",
                "inherits": base,
            }
            if common_env:
                entry["environment"] = dict(common_env)
            if cache:
                entry["cacheVariables"] = cache
            configure_presets.append(entry)
            build_presets.append({"name": name, "configurePreset": name})
            test_presets.append({"name": name, "configurePreset": name, "output": {"outputOnFailure": True}})

    return {
        "version": 6,
        "configurePresets": configure_presets,
        "buildPresets": build_presets,
        "testPresets": test_presets,
    }


def write_user_presets(path: Path, values: Mapping[str, str], *, target_os: str | None = None) -> dict:
    doc = generate_user_presets(values, target_os=target_os)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return doc


def run_init(
    *,
    root: Path = ROOT,
    out: str | Path = "swarm.env",
    write_presets: bool = False,
    presets_out: str | Path = "CMakeUserPresets.json",
    non_interactive: bool = False,
    ask_all: bool = False,
    env: Mapping[str, str] | None = None,
    target_os: str | None = None,
    input_fn: Callable[[str], str] | None = None,
    is_tty: bool | None = None,
) -> dict[str, str]:
    """자동 탐색 → 미발견 항목만 질의·검증 → swarm.env / CMakeUserPresets.json 저장 흐름을 실행한다."""
    is_win = _is_windows(target_os)
    detected = detect_environment(root, env=env, target_os=target_os)
    values: dict[str, str] = {k: df.value for k, df in detected.items()}

    print("SwarmFlSim 로컬 환경 자동 탐색 결과:")
    print(format_detection_summary(detected, target_os=target_os))

    tty = sys.stdin.isatty() if is_tty is None else is_tty
    interactive = (not non_interactive) and (tty or input_fn is not None)
    reader = input if input_fn is None else input_fn

    if interactive:
        targets = [
            spec
            for spec in FIELD_SPECS
            if _spec_active_for_os(spec, is_win=is_win)
            and (ask_all or (spec.prompt_when_missing and not detected[spec.key].detected))
        ]
        if targets:
            mode_msg = "전체 항목 재확인(--ask-all)" if ask_all else f"미발견 {len(targets)}개 항목만 질의"
            print(f"\n[{mode_msg}] 경로 입력 / Enter=건너뛰기 / ?=설치 안내 / -=비움")
            for spec in targets:
                key = spec.key
                cur = values.get(key, "")
                cur_hint = f" [현재: {cur}]" if cur else ""
                prompt = f"  {key} ({spec.desc}){cur_hint} [경로 / Enter=건너뛰기 / ?=안내]: "
                while True:
                    try:
                        ans = reader(prompt).strip()
                    except EOFError:
                        ans = ""
                        break
                    if ans == "":
                        break
                    if ans == "?":
                        print(f"    [설치 안내] {spec.install_guide}")
                        continue
                    if ans == "-":
                        values[key] = ""
                        detected[key] = DetectedField(key, "", "missing", False, spec)
                        break
                    ok, detail = validate_field_value(key, ans, root=root, target_os=target_os)
                    if not ok:
                        print(f"    [검증 실패] {detail} — 다시 입력하거나 Enter로 건너뛰세요 ('?'=안내).")
                        continue
                    values[key] = ans
                    detected[key] = DetectedField(key, ans, "user", True, spec)
                    print(f"    [확인됨] {key}={ans}")
                    break
        else:
            print("\n모든 주요 항목이 자동 탐지되어 추가 질의 없이 채택합니다.")
    else:
        reason = "--non-interactive" if non_interactive else "비대화형 표준입력(pipe)"
        print(f"\n[{reason}] 대기 없이 자동 탐지 값만 저장하고 미발견 항목은 주석으로 기록합니다.")

    # 사용자가 SWARM_ZENOH_PREFIX를 방금 입력했다면 SWARM_ZENOH_LIB도 자동 보완
    if values.get("SWARM_ZENOH_PREFIX") and not values.get("SWARM_ZENOH_LIB"):
        zlibs = zenoh_lib_dirs({**(os.environ if env is None else env), **values})
        if zlibs:
            values["SWARM_ZENOH_LIB"] = zlibs[0].as_posix()

    out_path = Path(out)
    if not out_path.is_absolute():
        out_path = root / out_path
    write_swarm_env(out_path, values, detected=detected)
    print(f"[env_setup] 저장 완료: {out_path}")

    if write_presets:
        presets_path = Path(presets_out)
        if not presets_path.is_absolute():
            presets_path = root / presets_path
        doc = write_user_presets(presets_path, values, target_os=target_os)
        names = [p["name"] for p in doc["configurePresets"]]
        print(f"[env_setup] CMakeUserPresets.json 생성 완료: {presets_path} (프리셋: {', '.join(names)})")

    return values


def cmd_check(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve() if args.root else ROOT
    load_swarm_env(root)
    items = run_checks(root)
    print(format_check_report(items, root))
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve() if args.root else ROOT
    run_init(
        root=root,
        out=args.out,
        write_presets=args.write_presets,
        presets_out=args.presets_out,
        non_interactive=args.non_interactive,
        ask_all=args.ask_all,
    )
    return 0


def cmd_gui(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve() if args.root else ROOT
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
    except Exception as exc:  # noqa: BLE001
        print(
            f"[env_setup] tkinter GUI를 열 수 없습니다 ({exc}).\n"
            "CLI 모드를 사용하세요:\n"
            "  python scripts/env_setup.py check\n"
            "  python scripts/env_setup.py init --write-presets",
            file=sys.stderr,
        )
        return 1

    try:
        win = tk.Tk()
    except tk.TclError as exc:
        print(
            f"[env_setup] GUI 디스플레이를 열 수 없습니다 ({exc}).\n"
            "헤드리스 환경에서는 CLI 모드를 사용하세요:\n"
            "  python scripts/env_setup.py check\n"
            "  python scripts/env_setup.py init --write-presets",
            file=sys.stderr,
        )
        return 1

    win.title("SwarmFlSim 로컬 환경 설정 (자동 탐색 · swarm.env)")
    win.geometry("1040x740")

    frm = ttk.Frame(win, padding=10)
    frm.pack(fill=tk.BOTH, expand=True)

    vars_map: dict[str, tk.StringVar] = {}
    badge_map: dict[str, tk.Label] = {}
    grid = ttk.Frame(frm)
    grid.pack(fill=tk.X)

    is_win = os.name == "nt"
    detected_init = detect_environment(root)

    def _update_badge(key: str, *, source: str | None = None) -> None:
        lbl = badge_map.get(key)
        if lbl is None:
            return
        val = vars_map[key].get().strip()
        spec = SPEC_BY_KEY[key]
        if val:
            ok, _ = validate_field_value(key, val, root=root)
            if ok:
                txt = "[자동 탐지]" if source in ("auto", "env", "swarm.env") else "[확인됨]"
                lbl.configure(text=txt, fg="#1b7f37")
            else:
                lbl.configure(text="[경로 오류]", fg="#c62828")
        else:
            if spec.prompt_when_missing and _spec_active_for_os(spec, is_win=is_win):
                lbl.configure(text="[입력 필요]", fg="#c96a00")
            else:
                lbl.configure(text="[선택]", fg="#666666")

    def _browse(key: str, var: tk.StringVar, is_dir: bool) -> None:
        chosen = filedialog.askdirectory() if is_dir else filedialog.askopenfilename()
        if chosen:
            var.set(chosen)
            _update_badge(key, source="user")

    def _show_guide(spec: FieldSpec) -> None:
        messagebox.showinfo(f"{spec.key} 설치 안내", f"{spec.desc}\n\n{spec.install_guide}")

    row = 0
    for spec in FIELD_SPECS:
        if not _spec_active_for_os(spec, is_win=is_win):
            continue
        df = detected_init[spec.key]
        ttk.Label(grid, text=spec.key, width=24, anchor="w").grid(row=row, column=0, sticky="w", pady=2)
        badge = tk.Label(grid, text="", width=11, anchor="center", font=("TkDefaultFont", 9, "bold"))
        badge.grid(row=row, column=1, padx=4, pady=2)
        badge_map[spec.key] = badge

        var = tk.StringVar(value=df.value)
        vars_map[spec.key] = var
        entry = ttk.Entry(grid, textvariable=var, width=48)
        entry.grid(row=row, column=2, sticky="ew", padx=4, pady=2)
        entry.bind("<FocusOut>", lambda _e, k=spec.key: _update_badge(k, source="user"))

        ttk.Button(grid, text="찾아보기", width=9, command=lambda k=spec.key, v=var, d=spec.is_dir: _browse(k, v, d)).grid(
            row=row, column=3, padx=2, pady=2
        )
        ttk.Button(grid, text="?", width=3, command=lambda s=spec: _show_guide(s)).grid(
            row=row, column=4, padx=2, pady=2
        )
        ttk.Label(grid, text=spec.desc, anchor="w").grid(row=row, column=5, sticky="w", padx=4)
        _update_badge(spec.key, source=df.source)
        row += 1
    grid.columnconfigure(2, weight=1)

    output = tk.Text(frm, height=14, wrap="none")

    def _collect() -> dict[str, str]:
        return {k: v.get().strip() for k, v in vars_map.items()}

    def _set_output(text: str) -> None:
        output.configure(state="normal")
        output.delete("1.0", tk.END)
        output.insert(tk.END, text)
        output.configure(state="disabled")

    def _on_detect() -> None:
        det = detect_environment(root)
        for k, df in det.items():
            if k in vars_map:
                vars_map[k].set(df.value)
                _update_badge(k, source=df.source)
        _set_output(format_check_report(run_checks(root, {**os.environ, **{k: d.value for k, d in det.items()}}), root))

    def _on_check() -> None:
        vals = _collect()
        for k in vals:
            _update_badge(k, source="user" if vals[k] else "missing")
        _set_output(format_check_report(run_checks(root, {**os.environ, **vals}), root))

    def _on_save_env() -> None:
        out_path = root / "swarm.env"
        vals = _collect()
        write_swarm_env(out_path, vals, detected=detect_environment(root, {**os.environ, **vals}))
        messagebox.showinfo("저장 완료", f"swarm.env를 저장했습니다:\n{out_path}")
        _on_check()

    def _on_save_presets() -> None:
        presets_path = root / "CMakeUserPresets.json"
        doc = write_user_presets(presets_path, _collect())
        names = ", ".join(p["name"] for p in doc["configurePresets"])
        messagebox.showinfo("생성 완료", f"CMakeUserPresets.json을 생성했습니다:\n{presets_path}\n프리셋: {names}")

    btns = ttk.Frame(frm, padding=(0, 8))
    btns.pack(fill=tk.X)
    ttk.Button(btns, text="자동 탐지", command=_on_detect).pack(side=tk.LEFT, padx=4)
    ttk.Button(btns, text="환경 점검", command=_on_check).pack(side=tk.LEFT, padx=4)
    ttk.Button(btns, text="swarm.env 저장", command=_on_save_env).pack(side=tk.LEFT, padx=4)
    ttk.Button(btns, text="CMakeUserPresets.json 생성", command=_on_save_presets).pack(side=tk.LEFT, padx=4)

    output.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
    _set_output(format_check_report(run_checks(root, {**os.environ, **_collect()}), root))
    win.mainloop()
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="env_setup", description="SwarmFlSim 로컬 환경 자동 탐색·진단·설정 도구 (IMP-API-032)")
    ap.add_argument("--root", default="", help="저장소 루트 경로 재정의 (기본: 자동 감지)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check", help="빌드·실행 도구 및 외부 의존성 가용성 점검")

    p_init = sub.add_parser("init", help="자동 탐색 후 미발견 항목만 질의해 swarm.env 및 선택적 CMakeUserPresets.json 생성")
    p_init.add_argument("--out", default="swarm.env", help="저장할 swarm.env 경로 (기본: <repo>/swarm.env)")
    p_init.add_argument("--write-presets", action="store_true", help="CMakeUserPresets.json도 함께 생성")
    p_init.add_argument("--presets-out", default="CMakeUserPresets.json", help="저장할 CMakeUserPresets.json 경로")
    p_init.add_argument("--ask-all", action="store_true", help="자동 탐지된 항목을 포함해 전체 항목을 재확인")
    p_init.add_argument("--non-interactive", action="store_true", help="대화형 질의 없이 자동 탐지 값만 저장")

    sub.add_parser("gui", help="tkinter 로컬 환경 설정 창 실행")
    return ap


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "init":
        return cmd_init(args)
    if args.cmd == "gui":
        return cmd_gui(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

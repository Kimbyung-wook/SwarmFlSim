"""IMP-API-032: 로컬 환경 설정(swarm.env) 파싱 및 이식 경로 해석 공용 로더.

- Python 3.12 표준 라이브러리만 사용한다.
- 우선순위: 이미 설정된 os.environ > 저장소 루트 swarm.env > 자동 탐지 기본값.
- 하드코딩된 개인 사용자 절대경로를 두지 않는다.
"""
from __future__ import annotations

import os
import re
from collections.abc import Mapping, MutableMapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_VAR_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")
_KEY_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _strip_unquoted_comment(value: str) -> str:
    """따옴표 밖의 공백 뒤 `#` 주석만 제거한다."""
    in_single = False
    in_double = False
    for idx, ch in enumerate(value):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or value[idx - 1].isspace():
                return value[:idx].rstrip()
    return value.strip()


def _unquote(value: str) -> tuple[str, bool]:
    """양쪽 대응 따옴표를 벗기고 (값, 단일따옴표 여부)를 반환한다."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1], value[0] == "'"
    return value, False


def _expand_value(raw: str, lookup: Mapping[str, str], *, single_quoted: bool) -> str:
    val = raw
    if not single_quoted:
        def _repl(m: re.Match[str]) -> str:
            name = m.group(1) or m.group(2)
            if name in lookup:
                return lookup[name]
            return os.environ.get(name, m.group(0))

        val = _VAR_PATTERN.sub(_repl, val)
        if val.startswith("~") and (len(val) == 1 or val[1] in ("/", "\\")):
            val = os.path.expanduser(val)
    return val


def parse_env_file(path: str | Path) -> dict[str, str]:
    """KEY=VALUE 형식의 swarm.env 파일을 파싱해 딕셔너리로 돌려준다.

    - 빈 줄과 `#` 주석 줄을 건너뛴다.
    - 선택적 `export ` 접두어를 허용한다.
    - 따옴표(`'...'`, `"..."`)를 제거하고(단일 따옴표 밖에서) `~` 및 `$VAR`/`${VAR}`를 확장한다.
    """
    p = Path(path)
    if not p.is_file():
        return {}
    parsed: dict[str, str] = {}
    for raw_line in p.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export ") and len(line) > 7:
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        key, val_part = line.split("=", 1)
        key = key.strip()
        if not _KEY_PATTERN.match(key):
            continue
        val_part = _strip_unquoted_comment(val_part.strip())
        unquoted, is_single = _unquote(val_part)
        parsed[key] = _expand_value(unquoted, parsed, single_quoted=is_single)
    return parsed


def load_swarm_env(
    root: str | Path | None = None,
    *,
    override: bool = False,
    env: MutableMapping[str, str] | None = None,
) -> dict[str, str]:
    """저장소 루트의 `swarm.env`를 읽어 환경에 반영한다(기본 `override=False`: 기존 환경 변수 우선)."""
    base = Path(root) if root is not None else ROOT
    values = parse_env_file(base / "swarm.env")
    target: MutableMapping[str, str] = os.environ if env is None else env
    for k, v in values.items():
        if override or not target.get(k):
            target[k] = v
    return values


def _split_path_list(raw: str) -> list[str]:
    """세미콜론(`;`) 및 POSIX 콜론(`:`)으로 구분된 경로 목록을 분해한다(Windows 드라이브 문자 보존)."""
    if not raw:
        return []
    out: list[str] = []
    for semi_part in raw.split(";"):
        semi_part = semi_part.strip()
        if not semi_part:
            continue
        if os.name == "nt":
            out.append(semi_part)
        else:
            for colon_part in semi_part.split(":"):
                colon_part = colon_part.strip()
                if colon_part:
                    out.append(colon_part)
    return out


def build_cmake_prefix_path(
    env: Mapping[str, str] | None = None,
    *,
    sep: str | None = None,
) -> str:
    """`SWARM_ZENOH_PREFIX`, `SWARM_MCAP_PREFIX`, `SWARM_CYCLONEDDS_PREFIX`,
    `SWARM_CMAKE_PREFIX_PATH`, `CMAKE_PREFIX_PATH`를 중복 제거해 OS 구분자(`;`/`:`)로 결합한다.
    """
    src = os.environ if env is None else env
    joiner = os.pathsep if sep is None else sep
    keys = (
        "SWARM_ZENOH_PREFIX",
        "SWARM_MCAP_PREFIX",
        "SWARM_CYCLONEDDS_PREFIX",
        "SWARM_CMAKE_PREFIX_PATH",
        "CMAKE_PREFIX_PATH",
    )
    seen: set[str] = set()
    items: list[str] = []
    for key in keys:
        raw = src.get(key, "")
        for part in _split_path_list(raw):
            expanded = os.path.expanduser(part)
            norm = os.path.normcase(os.path.normpath(expanded))
            if norm not in seen:
                seen.add(norm)
                items.append(expanded)
    return joiner.join(items)


def _has_core_binaries(cand: Path, *, require_logger: bool = False) -> bool:
    ext = ".exe" if os.name == "nt" else ""
    ok = (cand / "core" / f"swarm_core{ext}").is_file() and (cand / "datalink" / f"swarm_datalink{ext}").is_file()
    if ok and require_logger:
        ok = (cand / "logger" / f"swarm_logger{ext}").is_file()
    return ok


def resolve_build_dir(
    root: str | Path | None = None,
    default_rel: str | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> Path:
    """C++ 빌드 디렉터리를 해석한다 (`SWARM_BUILD_DIR` > `default_rel`(존재 시) > `root/build/*` > 기본값)."""
    base = Path(root) if root is not None else ROOT
    src = os.environ if env is None else env

    env_val = src.get("SWARM_BUILD_DIR", "").strip()
    if env_val:
        p = Path(os.path.expanduser(env_val))
        return p if p.is_absolute() else (base / p)

    if default_rel:
        cand = base / default_rel
        if _has_core_binaries(cand):
            return cand

    order = (
        ("msvc-debug", "msvc-release", "mingw-debug", "mingw-release", "local-msvc-debug", "local-msvc-release")
        if os.name == "nt"
        else ("linux-release", "linux-debug", "linux-dds", "local-linux-release", "local-linux-dds")
    )
    for name in order:
        cand = base / "build" / name
        if _has_core_binaries(cand):
            return cand

    if default_rel:
        return base / default_rel
    return base / "build" / ("msvc-debug" if os.name == "nt" else "linux-debug")


def resolve_dds_build_dir(
    root: str | Path | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> Path | None:
    """`SWARM_BUS_WITH_DDS=ON`이 활성화된 C++ 빌드 디렉터리를 탐색한다(개인 홈 절대경로 하드코딩 금지)."""
    base = Path(root) if root is not None else ROOT
    src = os.environ if env is None else env
    candidates: list[Path] = []

    for key in ("SWARM_DDS_BUILD_DIR", "SWARM_BUILD_DIR"):
        raw = src.get(key, "").strip()
        if raw:
            p = Path(os.path.expanduser(raw))
            candidates.append(p if p.is_absolute() else (base / p))

    for name in (
        "local-linux-dds",
        "linux-dds",
        "linux-release",
        "linux-debug",
        "msvc-release-dds",
        "local-msvc-dds",
        "local-msvc-release",
        "local-msvc-debug",
        "msvc-release",
        "msvc-debug",
    ):
        candidates.append(base / "build" / name)

    home = Path.home()
    for name in ("build-linux26-dds", "build-linux-dds", "build-dds"):
        candidates.append(home / name)

    seen: set[str] = set()
    for cand in candidates:
        key = os.path.normcase(str(cand))
        if key in seen:
            continue
        seen.add(key)
        if not _has_core_binaries(cand, require_logger=True):
            continue
        cache = cand / "CMakeCache.txt"
        if cache.is_file() and "SWARM_BUS_WITH_DDS:BOOL=ON" in cache.read_text(encoding="utf-8", errors="ignore"):
            return cand
    return None


def zenoh_lib_dirs(env: Mapping[str, str] | None = None) -> list[Path]:
    """런타임 동적 라이브러리 탐색용 Zenoh `lib` 디렉터리 목록을 반환한다."""
    src = os.environ if env is None else env
    lib_name = "zenohc.dll" if os.name == "nt" else "libzenohc.so"
    candidates: list[Path] = []

    raw_lib = src.get("SWARM_ZENOH_LIB", "").strip()
    if raw_lib:
        candidates.append(Path(os.path.expanduser(raw_lib)))

    raw_prefix = src.get("SWARM_ZENOH_PREFIX", "").strip()
    if raw_prefix:
        p = Path(os.path.expanduser(raw_prefix))
        candidates.extend([p / "lib", p / "bin", p])

    for prefix in _split_path_list(build_cmake_prefix_path(src)):
        p = Path(prefix)
        candidates.extend([p / "lib", p / "bin"])

    if os.name != "nt":
        candidates.extend([
            Path.home() / "zenoh" / "lib",
            Path("/opt/zenoh/lib"),
            Path("/usr/local/lib"),
        ])

    found: list[Path] = []
    seen: set[str] = set()
    for cand in candidates:
        norm = os.path.normcase(str(cand))
        if norm in seen:
            continue
        seen.add(norm)
        if (cand / lib_name).is_file():
            found.append(cand)
    return found

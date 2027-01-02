"""MIT AVL 3.52 및 NASA OpenVSP/VSPAERO 포터블 바이너리 공통 탐색기.

탐색 우선순위:
1. `tools/avl/avl352.exe` (리팩토링 표준 위치) → 폴백 `avl/avl352.exe`
2. `tools/openvsp/` 하위 `vspscript.exe` 포함 디렉터리 → 폴백 `openvsp/` 하위
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def find_avl_exe(repo_root: Path | None = None) -> Path:
    """MIT AVL 3.52 실행 파일 경로를 반환한다 (`tools/avl/` 우선, `avl/` 폴백)."""
    root = repo_root or REPO_ROOT
    candidates = [
        root / "tools" / "avl" / "avl352.exe",
        root / "avl" / "avl352.exe",
    ]
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


def find_openvsp_dir(repo_root: Path | None = None) -> Path:
    """NASA OpenVSP 바이너리 디렉터리를 반환한다 (`tools/openvsp/` 우선, `openvsp/` 폴백)."""
    root = repo_root or REPO_ROOT
    search_roots = [root / "tools" / "openvsp", root / "openvsp"]
    for base in search_roots:
        if not base.exists():
            continue
        if (base / "vspscript.exe").exists():
            return base
        for sub in sorted(base.iterdir(), reverse=True):
            if sub.is_dir() and (sub / "vspscript.exe").exists():
                return sub
    return root / "tools" / "openvsp" / "OpenVSP-3.58.0-win64"


def find_vspscript_exe(repo_root: Path | None = None) -> Path:
    return find_openvsp_dir(repo_root) / "vspscript.exe"


def find_vspaero_exe(repo_root: Path | None = None) -> Path:
    return find_openvsp_dir(repo_root) / "vspaero.exe"

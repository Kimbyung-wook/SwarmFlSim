"""TC-API-017: 이식성 정비·swarm.env 로더·env_setup(CLI/자동 탐색/미발견 질의)·하드코딩 회귀 감시 (IMP-API-032)."""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import env_setup  # noqa: E402
import swarm_env  # noqa: E402


class _FakeTtyStringIO(io.StringIO):
    """대화형 TTY 표준입력을 흉내 내는 테스트용 StringIO."""

    def isatty(self) -> bool:
        return True


def test_parse_env_file_syntax_and_expansion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SWARM_TEST_BASE", "/opt/swarm-base")
    env_file = tmp_path / "swarm.env"
    env_file.write_text(
        "\n".join([
            "# 상단 주석",
            "",
            "export VCPKG_ROOT=~/vcpkg  # 인라인 주석",
            'SWARM_ZENOH_PREFIX="$SWARM_TEST_BASE/zenoh"',
            "SWARM_MCAP_PREFIX='${SWARM_TEST_BASE}/mcap#literal'",
            'SWARM_CMAKE_PREFIX_PATH="${SWARM_ZENOH_PREFIX};/extra/path"',
            "INVALID KEY=ignored",
            "EMPTY_VAL=",
        ]),
        encoding="utf-8",
    )

    parsed = swarm_env.parse_env_file(env_file)
    assert parsed["VCPKG_ROOT"] == os.path.expanduser("~/vcpkg")
    assert parsed["SWARM_ZENOH_PREFIX"] == "/opt/swarm-base/zenoh"
    assert parsed["SWARM_MCAP_PREFIX"] == "${SWARM_TEST_BASE}/mcap#literal"
    assert parsed["SWARM_CMAKE_PREFIX_PATH"] == "/opt/swarm-base/zenoh;/extra/path"
    assert "INVALID KEY" not in parsed
    assert parsed["EMPTY_VAL"] == ""


def test_load_swarm_env_priority_override(tmp_path: Path):
    (tmp_path / "swarm.env").write_text(
        "SWARM_BUILD_DIR=build/from-file\nSWARM_ZENOH_PREFIX=/from/file\n",
        encoding="utf-8",
    )
    target = {"SWARM_BUILD_DIR": "build/from-os-env"}

    swarm_env.load_swarm_env(tmp_path, override=False, env=target)
    assert target["SWARM_BUILD_DIR"] == "build/from-os-env"
    assert target["SWARM_ZENOH_PREFIX"] == "/from/file"

    swarm_env.load_swarm_env(tmp_path, override=True, env=target)
    assert target["SWARM_BUILD_DIR"] == "build/from-file"


def test_build_cmake_prefix_path_dedup_and_separator():
    env = {
        "SWARM_ZENOH_PREFIX": "/opt/zenoh",
        "SWARM_MCAP_PREFIX": "/opt/mcap",
        "SWARM_CYCLONEDDS_PREFIX": "/opt/zenoh",
        "SWARM_CMAKE_PREFIX_PATH": "/opt/extra;/opt/mcap",
        "CMAKE_PREFIX_PATH": "/opt/global",
    }
    joined = swarm_env.build_cmake_prefix_path(env, sep=";")
    parts = joined.split(";")
    assert parts == ["/opt/zenoh", "/opt/mcap", "/opt/extra", "/opt/global"]


def test_resolve_build_and_dds_dirs_and_zenoh_libs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "empty_home")
    ext = ".exe" if os.name == "nt" else ""
    bd = tmp_path / "custom_build"
    (bd / "core").mkdir(parents=True)
    (bd / "datalink").mkdir(parents=True)
    (bd / "logger").mkdir(parents=True)
    (bd / "core" / f"swarm_core{ext}").write_bytes(b"bin")
    (bd / "datalink" / f"swarm_datalink{ext}").write_bytes(b"bin")
    (bd / "logger" / f"swarm_logger{ext}").write_bytes(b"bin")
    (bd / "CMakeCache.txt").write_text("SWARM_BUS_WITH_DDS:BOOL=ON\n", encoding="utf-8")

    assert swarm_env.resolve_build_dir(tmp_path, env={"SWARM_BUILD_DIR": str(bd)}) == bd
    assert swarm_env.resolve_dds_build_dir(tmp_path, env={"SWARM_DDS_BUILD_DIR": str(bd)}) == bd

    # SWARM_BUS_WITH_DDS=OFF이면 None (호스트 홈 격리)
    (bd / "CMakeCache.txt").write_text("SWARM_BUS_WITH_DDS:BOOL=OFF\n", encoding="utf-8")
    assert swarm_env.resolve_dds_build_dir(tmp_path, env={"SWARM_DDS_BUILD_DIR": str(bd)}) is None

    # Zenoh lib 탐색
    zpref = tmp_path / "zenoh_pkg"
    zlib = zpref / "lib"
    zlib.mkdir(parents=True)
    lib_name = "zenohc.dll" if os.name == "nt" else "libzenohc.so"
    (zlib / lib_name).write_bytes(b"so")
    assert zlib in swarm_env.zenoh_lib_dirs({"SWARM_ZENOH_PREFIX": str(zpref)})


def test_env_setup_interactive_init_prompts_only_missing_and_validates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    """대화형 init: 자동 탐지 항목은 질문 없이 채택하고, 미발견 항목만 stdin으로 질의·검증·저장한다."""
    fake_root = tmp_path / "repo"
    # 1) agra_lacal은 자동 탐지되도록 시그니처 배치
    xsd = fake_root / "third_party" / "agra_lacal" / "schema" / "A-GRA_MessageDefinitions_v6_0_a.xsd"
    xsd.parent.mkdir(parents=True)
    xsd.write_text("<schema/>", encoding="utf-8")

    # 2) MCAP은 env에서 이미 유효하게 탐지되도록 배치
    mcap_dir = tmp_path / "mcap_pkg"
    (mcap_dir / "include" / "mcap").mkdir(parents=True)
    (mcap_dir / "include" / "mcap" / "mcap.hpp").write_text("// mcap\n", encoding="utf-8")

    # 3) Zenoh는 초기 자동 탐지에서는 미발견 → 사용자가 오타 경로 입력 후 유효 경로로 재입력
    valid_zenoh = tmp_path / "user_zenoh"
    (valid_zenoh / "lib" / "cmake" / "zenohc").mkdir(parents=True)
    (valid_zenoh / "lib" / "cmake" / "zenohc" / "zenohcConfig.cmake").write_text("# ok\n", encoding="utf-8")
    bad_zenoh = tmp_path / "wrong_zenoh"
    bad_zenoh.mkdir()

    # 호스트 실제 설치 경로가 간섭하지 않도록 후보 함수들을 격리
    monkeypatch.setattr(env_setup, "_find_zenoh_prefix", lambda _env, **_kw: None)
    monkeypatch.setattr(env_setup, "_find_cyclonedds_prefix", lambda _env, **_kw: None)
    monkeypatch.setattr(env_setup, "_find_mcap_prefix", lambda _env: None)
    monkeypatch.setattr(env_setup, "resolve_dds_build_dir", lambda _root, **_kw: None)

    prompted_keys: list[str] = []
    # 질의 순서는 POSIX 활성 prompt_when_missing 중 미발견인 SWARM_ZENOH_PREFIX, SWARM_CYCLONEDDS_PREFIX 2개뿐이어야 함
    answers = iter([
        "?",               # SWARM_ZENOH_PREFIX 설치 안내 요청
        str(bad_zenoh),    # 시그니처 없음 → 검증 실패 후 재질의
        str(valid_zenoh),  # 유효 시그니처 → 채택
        "",                # SWARM_CYCLONEDDS_PREFIX Enter 건너뛰기
    ])

    def _fake_input(prompt: str) -> str:
        key = prompt.strip().split()[0]
        prompted_keys.append(key)
        return next(answers)

    out_env = tmp_path / "out_swarm.env"
    out_presets = tmp_path / "out_CMakeUserPresets.json"

    result = env_setup.run_init(
        root=fake_root,
        out=out_env,
        write_presets=True,
        presets_out=out_presets,
        non_interactive=False,
        ask_all=False,
        env={"SWARM_MCAP_PREFIX": str(mcap_dir)},
        target_os="posix",
        input_fn=_fake_input,
        is_tty=True,
    )

    captured = capsys.readouterr().out
    assert "[자동 탐지]" in captured
    assert "[미발견]" in captured
    assert "[설치 안내]" in captured
    assert "[검증 실패]" in captured

    # 자동 탐지된 SWARM_MCAP_PREFIX, SWARM_AGRA_LACAL은 절대 질의하지 않는다
    assert "SWARM_MCAP_PREFIX" not in prompted_keys
    assert "SWARM_AGRA_LACAL" not in prompted_keys
    # 미발견 2종만 질의됨 (SWARM_ZENOH_PREFIX 3회 + SWARM_CYCLONEDDS_PREFIX 1회)
    assert prompted_keys == [
        "SWARM_ZENOH_PREFIX",
        "SWARM_ZENOH_PREFIX",
        "SWARM_ZENOH_PREFIX",
        "SWARM_CYCLONEDDS_PREFIX",
    ]

    assert result["SWARM_MCAP_PREFIX"] == str(mcap_dir)
    assert result["SWARM_AGRA_LACAL"] == "third_party/agra_lacal"
    assert result["SWARM_ZENOH_PREFIX"] == str(valid_zenoh)
    assert result["SWARM_CYCLONEDDS_PREFIX"] == ""

    saved = swarm_env.parse_env_file(out_env)
    assert saved["SWARM_ZENOH_PREFIX"] == str(valid_zenoh)
    assert saved["SWARM_MCAP_PREFIX"] == str(mcap_dir)
    assert saved["SWARM_AGRA_LACAL"] == "third_party/agra_lacal"
    raw_text = out_env.read_text(encoding="utf-8")
    assert "# [미발견]" in raw_text

    # stdin TTY 경로로 main() 직접 호출도 검증
    out_env2 = tmp_path / "out_swarm_tty.env"
    monkeypatch.setattr(sys, "stdin", _FakeTtyStringIO(f"{valid_zenoh}\n\n"))
    monkeypatch.setenv("SWARM_MCAP_PREFIX", str(mcap_dir))
    monkeypatch.setattr(env_setup, "_is_windows", lambda _os=None: False)
    rc = env_setup.main(["--root", str(fake_root), "init", "--out", str(out_env2)])
    assert rc == 0
    assert swarm_env.parse_env_file(out_env2)["SWARM_ZENOH_PREFIX"] == str(valid_zenoh)


def test_env_setup_cli_check_non_interactive_and_piped_init(tmp_path: Path):
    """CLI check(종료 0), init --non-interactive --write-presets, 비대화형 파이프 init 검증."""
    res_check = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "env_setup.py"), "check"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    assert res_check.returncode == 0, res_check.stderr
    assert "SwarmFlSim 환경 점검" in res_check.stdout
    assert "요약:" in res_check.stdout

    out_env = tmp_path / "swarm.env"
    out_presets = tmp_path / "CMakeUserPresets.json"
    res_init = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "env_setup.py"),
            "init",
            "--non-interactive",
            "--out",
            str(out_env),
            "--write-presets",
            "--presets-out",
            str(out_presets),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    assert res_init.returncode == 0, res_init.stderr
    assert out_env.is_file()
    assert out_presets.is_file()

    # 저장소 루트에 실제 swarm.env / CMakeUserPresets.json을 생성하지 않았는지 확인
    assert not (ROOT / "swarm.env").exists()
    assert not (ROOT / "CMakeUserPresets.json").exists()

    # CMakeUserPresets.json 구조 및 CMakePresets.json 상속 유효성 검증
    base_presets = json.loads((ROOT / "CMakePresets.json").read_text(encoding="utf-8"))
    base_names = {p["name"] for p in base_presets["configurePresets"]}
    user_presets = json.loads(out_presets.read_text(encoding="utf-8"))
    assert user_presets["version"] == 6
    assert len(user_presets["configurePresets"]) >= 3
    for p in user_presets["configurePresets"]:
        assert p["inherits"] in base_names, f"unknown inherits: {p['inherits']}"
    cfg_names = {p["name"] for p in user_presets["configurePresets"]}
    for bp in user_presets["buildPresets"]:
        assert bp["configurePreset"] in cfg_names
    for tp in user_presets["testPresets"]:
        assert tp["configurePreset"] in cfg_names

    # 비대화형 파이프(not isatty)에서는 --non-interactive 없이도 대기하지 않고 즉시 종료
    piped_env = tmp_path / "piped.env"
    res_pipe = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "env_setup.py"), "init", "--out", str(piped_env)],
        input="",
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    assert res_pipe.returncode == 0, res_pipe.stderr
    assert piped_env.is_file()


def test_no_hardcoded_absolute_paths_regression():
    """하드코딩 절대경로 회귀 감시 가드 (IMP-API-032)."""
    target_files = [
        ROOT / "qa" / "build_all.bat",
        ROOT / "qa" / "build_debug.bat",
        ROOT / "qa" / "test_dds_l1_e2e.py",
        ROOT / "qa" / "test_net_wsl_distributed.py",
    ]
    forbidden = [
        "/home/user",
        "C:/dev/zenoh",
        "C:\\dev\\zenoh",
        "C:/b/bt",
        "C:\\b\\bt",
        "Program Files (x86)\\Microsoft Visual Studio\\2022\\BuildTools\\VC\\Auxiliary\\Build\\vcvars64.bat",
    ]
    hits: list[str] = []
    for path in target_files:
        text = path.read_text(encoding="utf-8")
        for pat in forbidden:
            if pat in text:
                hits.append(f"{path.relative_to(ROOT)} contains {pat!r}")
    assert hits == [], f"하드코딩 절대경로 잔존:\n" + "\n".join(hits)

    # env_setup.py / swarm_env.py에도 개인 사용자명 경로(/home/user) 0건 유지
    for script in (SCRIPTS_DIR / "swarm_env.py", SCRIPTS_DIR / "env_setup.py"):
        assert "/home/user" not in script.read_text(encoding="utf-8")


def test_portable_setup_doc_links_exist():
    """docs/10_architecture/61_portable_setup.md 내 모든 상대 파일 링크가 실제 저장소 파일로 해석된다."""
    doc = ROOT / "docs" / "10_architecture" / "61_portable_setup.md"
    assert doc.is_file()
    text = doc.read_text(encoding="utf-8")
    for m in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", text):
        href = m.group(1).strip()
        if href.startswith(("http://", "https://", "#")):
            continue
        rel_part = href.split("#", 1)[0]
        if not rel_part:
            continue
        target = (doc.parent / rel_part).resolve()
        assert target.exists(), f"깨진 상대 링크: {href} -> {target}"

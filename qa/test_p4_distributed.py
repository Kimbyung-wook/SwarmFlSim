"""TC-QA-245a: P4-C 분산 런처(scripts/run_distributed.py) 매니페스트 검증·plan·doctor 단위 시험."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_distributed as rd  # noqa: E402

EXAMPLE_MANIFEST = ROOT / "simulator" / "scenario" / "cluster_4node.example.json"


def test_example_manifest_valid_and_plan_deterministic():
    """TC-QA-245a: 기본 4노드 예시 매니페스트 검증, 300기 6샤드 분할 및 plan 결정성."""
    m = rd.load_manifest(EXAMPLE_MANIFEST)
    assert rd.validate(m) == []

    p1 = rd.build_plan(m)
    p2 = rd.build_plan(m)
    assert p1 == p2

    assert p1["run_mode"] == "lockstep"
    assert p1["l1_bus"] == "zenoh"
    assert p1["nodes"]["node1"]["router"] is True
    assert p1["nodes"]["node2"]["router"] is False
    assert p1["nodes"]["node3"]["entities"] == 150
    assert p1["nodes"]["node4"]["entities"] == 150

    # Datalink는 기본 --outcome-mode auto
    dl_cmds = [p["cmd"] for p in p1["nodes"]["node2"]["processes"] if p["name"] == "datalink"]
    assert len(dl_cmds) == 1
    assert "--outcome-mode" in dl_cmds[0] and "auto" in dl_cmds[0]

    # Node 3/4 각 3개 에이전트 × 50기 중복 없이 300기 전수 커버
    assigned: list[str] = []
    for node_name in ("node3", "node4"):
        agents = [p for p in p1["nodes"][node_name]["processes"] if p["name"].startswith("agent-")]
        assert len(agents) == 3
        for ag in agents:
            idx = ag["cmd"].index("--entities") + 1
            ids = ag["cmd"][idx].split(",")
            assert len(ids) == 50
            assigned.extend(ids)
    assert len(assigned) == 300
    assert len(set(assigned)) == 300
    assert assigned[0] == "uav-001" and assigned[-1] == "uav-300"


def test_dds_mode_plan_and_ports():
    """TC-QA-245a: l1_bus=dds 선택 시 --l1-bus dds 옵션 및 UDP RTPS 포트 범위 표출."""
    m = rd.load_manifest(EXAMPLE_MANIFEST)
    m["l1_bus"] = "dds"
    m["dds_domain"] = 2
    assert rd.validate(m) == []

    plan = rd.build_plan(m)
    dl_cmd = next(p["cmd"] for p in plan["nodes"]["node2"]["processes"] if p["name"] == "datalink")
    assert "--l1-bus" in dl_cmd and "dds" in dl_cmd

    udp_ports = [pt for pt in plan["ports"] if pt["proto"] == "udp"]
    assert len(udp_ports) == 1
    assert udp_ports[0]["port"] == "7900-8050"


def test_validate_rejects_invalid_manifests():
    """TC-QA-245a: 중복 엔티티, 에이전트 50기 초과, 라우터 누락/중복, 잘못된 run_mode 차단."""
    base = rd.load_manifest(EXAMPLE_MANIFEST)

    # 중복 엔티티 배정
    m_dup = copy.deepcopy(base)
    m_dup["nodes"]["node4"]["entity_range"] = "uav-150..uav-299"
    errs = rd.validate(m_dup)
    assert any("중복" in e for e in errs)

    # 에이전트당 50기 초과
    m_cap = copy.deepcopy(base)
    m_cap["nodes"]["node3"]["processes"] = ["agent", "agent"]  # 최대 100기인데 150기 배정
    errs = rd.validate(m_cap)
    assert any("최대 100기" in e for e in errs)

    # 라우터 누락
    m_norouter = copy.deepcopy(base)
    m_norouter["nodes"]["node1"]["processes"] = ["core", "logger"]
    errs = rd.validate(m_norouter)
    assert any("router" in e for e in errs)

    # 잘못된 run_mode
    m_mode = copy.deepcopy(base)
    m_mode["run_mode"] = "freerun"
    errs = rd.validate(m_mode)
    assert any("run_mode" in e for e in errs)


def test_doctor_no_net_and_cli_subcommands():
    """TC-QA-245a: CLI plan --json 및 doctor --no-net 정상 종료(rc=0) 확인."""
    r_plan = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "run_distributed.py"), "plan", "--manifest", str(EXAMPLE_MANIFEST), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_plan.returncode == 0, r_plan.stderr
    data = json.loads(r_plan.stdout)
    assert data["nodes"]["node3"]["entities"] == 150
    assert data["nodes"]["node4"]["entities"] == 150

    r_doc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "run_distributed.py"), "doctor", "--manifest", str(EXAMPLE_MANIFEST), "--no-net"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_doc.returncode == 0, r_doc.stderr
    assert "[ok  ] manifest:" in r_doc.stdout
    assert "ntp:" in r_doc.stdout


def test_docker_compose_distributed_4node_profile_defined():
    """TC-QA-245a: docker-compose.yml에 distributed-4node 4노드 프로필이 정의되어 있다."""
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert 'profiles: ["distributed-4node"]' in text
    for svc in ("dist-node1:", "dist-node2:", "dist-node3:", "dist-node4:"):
        assert svc in text

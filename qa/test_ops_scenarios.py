"""운용 시나리오 S1~S6·적 MA(DEC-017)·다중 GCS·예제 시나리오 통합 검증 시험.

- 모든 운용 시나리오(qa/scenarios/ops_*.json)와 예제 시나리오(scenario/examples/*.json)의
  스키마·의미 검증, 페이로드 프로파일 정합성, AgentRuntime 적재·초기 실행(REJECTED 0건),
  적 MA / 다중 GCS 라우팅, 그리고 swarm_core 실기동을 검증한다.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from swarm.v1 import common_pb2
from swarm_agent.testing import Harness
from swarm_scenario import from_dict, to_proto, validate
from swarm_scenario.cli import main as scenario_cli_main

ROOT = Path(__file__).resolve().parent.parent
OPS_DIR = ROOT / "qa" / "scenarios"
EXAMPLES_DIR = ROOT / "simulator" / "scenario" / "examples"
PROFILES_DIR = ROOT / "simulator" / "payload" / "profiles"

EXPECTED_OPS = (
    "ops_s1_recon.json",
    "ops_s2_jam_infil.json",
    "ops_s3_strike_approval.json",
    "ops_s4_lost_link.json",
    "ops_s5_leader_loss.json",
    "ops_s6_multi_team.json",
    "ops_red_ma.json",
    "ops_multi_gcs.json",
)


def _find_core_exe() -> Path | None:
    roots = [ROOT]
    try:
        r = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=ROOT, capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            common = Path(r.stdout.strip())
            if not common.is_absolute():
                common = (ROOT / common).resolve()
            if common.parent not in roots:
                roots.append(common.parent)
    except OSError:
        pass
    for base in roots:
        for preset in ("msvc-debug", "msvc-release", "mingw-release", "mingw-debug", "linux-debug", "linux-release"):
            for name in ("swarm_core.exe", "swarm_core"):
                cand = base / "build" / preset / "core" / name
                if cand.exists():
                    return cand
    found = shutil.which("swarm_core")
    return Path(found) if found else None


def _all_scenario_paths() -> list[Path]:
    return [OPS_DIR / name for name in EXPECTED_OPS] + sorted(EXAMPLES_DIR.glob("*.json"))


def test_expected_ops_scenarios_exist():
    for name in EXPECTED_OPS:
        assert (OPS_DIR / name).is_file(), f"운용 시나리오 누락: {name}"


@pytest.mark.parametrize("path", _all_scenario_paths(), ids=lambda p: p.name)
def test_scenario_valid_and_profiles(path: Path):
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert validate(doc) == []
    assert scenario_cli_main(["validate", str(path)]) == 0

    lib = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in PROFILES_DIR.glob("*.json")}
    for ent in doc["entities"]:
        assert len(ent["id"]) <= 25, f"무장 ID 32자 제한(OPN-040) 초과 우려: {ent['id']}"
        for pl in ent.get("payloads", []):
            prof = pl.get("profile")
            if prof:
                assert prof in lib[pl["type"]]["profiles"], (path.name, ent["id"], pl)
            for k in pl.get("overrides", {}):
                assert k in lib[pl["type"]]["profiles"][prof], (path.name, ent["id"], k)


@pytest.mark.parametrize("path", _all_scenario_paths(), ids=lambda p: p.name)
def test_agent_runtime_accepts_without_rejection(path: Path):
    doc = json.loads(path.read_text(encoding="utf-8"))
    sc = to_proto(from_dict(doc))
    h = Harness(sc)
    h.core.step(10)
    rejected = [
        (m.header.source, m.task_id, m.reason)
        for m in h.gcs_rx
        if m.DESCRIPTOR.name == "TaskStatus" and m.state == common_pb2.COMMAND_STATE_REJECTED
    ]
    assert not rejected, f"{path.name}에서 작업 거부 발생: {rejected}"
    if doc.get("mission_plan", {}).get("tasks"):
        accepted = [
            (m.header.source, m.task_id)
            for m in h.gcs_rx
            if m.DESCRIPTOR.name == "TaskStatus" and m.state == common_pb2.COMMAND_STATE_ACCEPTED
        ]
        assert accepted or any(
            m.DESCRIPTOR.name == "ApprovalRequest" for m in h.gcs_rx
        ), f"{path.name}에서 수락 또는 승인 요청이 전혀 없음"


def _decode_env(sample):
    from swarm.v1 import link_pb2
    from swarm_agent.messages import decode
    env = link_pb2.LinkEnvelope.FromString(sample.payload)
    return decode(env.msg_type, env.payload)


def test_ops_red_ma_hosts_both_sides_and_routes_to_side_gcs():
    doc = json.loads((OPS_DIR / "ops_red_ma.json").read_text(encoding="utf-8"))
    sc = to_proto(from_dict(doc))
    h = Harness(sc)
    hosted = set(h.rt.vehicles)
    assert {"uav-001", "uav-002", "uav-003", "red-001", "red-002", "red-003", "red-004"} <= hosted
    assert h.rt._gcs["uav-001"] == "gcs-01"
    assert h.rt._gcs["red-001"] == "gcs-red-01"
    assert h.rt._gcs["red-004"] == "gcs-red-01"

    red_rx = []
    h.bus.subscribe("swarm/gcs-red-01/rx/**", lambda s: red_rx.append(_decode_env(s)))
    h.core.step(10)
    blue_sources = {m.header.source for m in h.gcs_rx if m.DESCRIPTOR.name == "TaskStatus"}
    red_sources = {m.header.source for m in red_rx if m.DESCRIPTOR.name == "TaskStatus"}
    assert "uav-001" in blue_sources
    assert {"red-001", "red-004"} <= red_sources


def test_ops_multi_gcs_independent_control():
    doc = json.loads((OPS_DIR / "ops_multi_gcs.json").read_text(encoding="utf-8"))
    sc = to_proto(from_dict(doc))
    h = Harness(sc)
    assert h.rt._gcs["uav-001"] == "gcs-01"
    assert h.rt._gcs["uav-004"] == "gcs-01"
    assert h.rt._gcs["uav-005"] == "gcs-02"
    assert h.rt._gcs["uav-008"] == "gcs-02"

    gcs2_rx = []
    h.bus.subscribe("swarm/gcs-02/rx/**", lambda s: gcs2_rx.append(_decode_env(s)))
    h.core.step(10)
    gcs1_sources = {m.header.source for m in h.gcs_rx if m.DESCRIPTOR.name == "TaskStatus"}
    gcs2_sources = {m.header.source for m in gcs2_rx if m.DESCRIPTOR.name == "TaskStatus"}
    assert {"uav-001", "uav-004"} <= gcs1_sources
    assert {"uav-005", "uav-008"} <= gcs2_sources
    assert gcs1_sources.isdisjoint(gcs2_sources)


@pytest.mark.parametrize("name", EXPECTED_OPS)
def test_ops_scenario_core_loads_and_runs(name: str, tmp_path: Path):
    exe = _find_core_exe()
    if exe is None:
        pytest.skip("swarm_core 빌드가 없다")
    src = OPS_DIR / name
    doc = json.loads(src.read_text(encoding="utf-8"))
    pb = tmp_path / f"{src.stem}.pb"
    assert scenario_cli_main(["export", str(src), "--out", str(pb)]) == 0
    r = subprocess.run(
        [str(exe), "--scenario", str(pb), "--bus", "memory", "--autostart",
         "--mode", "freerun", "--rate", "0", "--frames", "200"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, env=os.environ,
    )
    assert r.returncode == 0, r.stderr
    assert f"loaded scenario '{doc['name']}', {len(doc['entities'])} entities" in r.stderr
    assert "rejected" not in r.stderr.lower(), r.stderr
    assert "stopped at frame 200" in r.stderr

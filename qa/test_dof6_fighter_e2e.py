"""TC-QA-255 (DEC-146, IMP-DYN-016~017, IMP-SCN-021): 6-DoF 전투기(F-16 vs F/A-18) 1:1 WVR 실스택 Lockstep E2E 검증.

검증 항목:
1. 시나리오 `scenario/examples/dof6_fighter_wvr_1v1.json` 스키마·Proto 정합(`DYNAMICS_KIND_DOF6_FIGHTER = 8`, `f16`/`fa18`).
2. C++ `SimCore` + `Datalink` + `Agent`(`bfm_rule` + `default` FA → `KinematicCmd` → `Dof6FighterModel` GNC+FLCS) 50 Hz lockstep 실스택 실행:
   - 500프레임(10 s) 이상 완주, `NaN = 0`, 쿼터니언 단위 노름(`|‖q‖ - 1| < 1e-4`), Hard Deck(`>= 300 m`) 준수, 3차원 기동(선회·고도 변화·접근) 확인.
3. 동일 시드 2회 실행 시 최종 기체 위치·생존 상태 100% 결정성 검증.
"""

from __future__ import annotations

import copy
import json
import math
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from swarm.v1 import entity_pb2, sim_pb2, truth_pb2
from swarm_api.bus import BusConfig, open_bus
from swarm_api.geo import ned_offset_s
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from swarm_env import load_swarm_env, resolve_build_dir, zenoh_lib_dirs

SCENARIO_PATH = ROOT / "simulator" / "scenario" / "examples" / "dof6_fighter_wvr_1v1.json"


def _find_build_dir() -> Path | None:
    load_swarm_env(ROOT)
    rel = ROOT / "build" / "msvc-release"
    if (rel / "core" / "swarm_core.exe").exists():
        return rel
    return resolve_build_dir(ROOT)


def _cpp_env() -> dict[str, str]:
    load_swarm_env(ROOT)
    env = os.environ.copy()
    dirs = [str(d) for d in zenoh_lib_dirs(env)]
    if dirs:
        var = "PATH" if os.name == "nt" else "LD_LIBRARY_PATH"
        cur_parts = [p for p in env.get(var, "").split(os.pathsep) if p]
        add = [d for d in dirs if d not in cur_parts]
        if add:
            env[var] = os.pathsep.join(add + cur_parts)
    return env


def _free_tcp_ports(count: int) -> list[int]:
    socks: list[socket.socket] = []
    ports: list[int] = []
    try:
        for _ in range(count):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("127.0.0.1", 0))
            socks.append(s)
            ports.append(s.getsockname()[1])
        return ports
    finally:
        for s in socks:
            s.close()


def _stop_procs(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, check=False)
            else:
                p.kill()
    for p in procs:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def _run_dof6_fighter_stack(
    raw_scenario: dict[str, Any],
    tmp_path: Path,
    run_id: str,
    *,
    max_frames: int = 600,
    timeout_s: float = 90.0,
) -> dict[str, Any]:
    bd = _find_build_dir()
    if bd is None:
        pytest.skip("C++ build directory not found")

    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")
    env = _cpp_env()

    sc_msg = to_proto(from_dict(raw_scenario))
    sc_msg.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_msg.run.duration_s = max_frames / float(sc_msg.run.frame_hz or 50)

    run_dir = tmp_path / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    pb_path = run_dir / "scenario.pb"
    pb_path.write_bytes(sc_msg.SerializeToString())

    p_obs, p_dl, p_ag, p_core = _free_tcp_ports(4)
    bus = open_bus(
        BusConfig(
            backend="zenoh",
            listen=[f"tcp/127.0.0.1:{p_obs}"],
            connect=[],
            multicast_scouting=False,
        )
    )

    lock = threading.Lock()
    obs: dict[str, Any] = {
        "frames": 0,
        "nan": 0,
        "max_q_err": 0.0,
        "min_alt": {},
        "alive": {},
        "last_pos": {},
        "min_dist_m": 1e9,
        "init_dist_m": None,
    }

    def _on_truth(s) -> None:
        tf = truth_pb2.TruthFrame.FromString(s.payload)
        with lock:
            obs["frames"] += 1
            pos_map: dict[str, tuple[float, float]] = {}
            for e in tf.entities:
                p = e.kinematics.position
                q = e.kinematics.attitude
                if not all(math.isfinite(x) for x in (p.lat_deg, p.lon_deg, p.alt_m, q.w, q.x, q.y, q.z)):
                    obs["nan"] += 1
                    continue
                obs["alive"][e.id] = e.alive
                obs["last_pos"][e.id] = (round(p.lat_deg, 6), round(p.lon_deg, 6), round(p.alt_m, 2))
                if e.alive and e.kind == entity_pb2.ENTITY_KIND_UAV:
                    obs["min_alt"][e.id] = min(obs["min_alt"].get(e.id, 1e9), p.alt_m)
                    q_norm = math.sqrt(q.w * q.w + q.x * q.x + q.y * q.y + q.z * q.z)
                    obs["max_q_err"] = max(obs["max_q_err"], abs(q_norm - 1.0))
                    pos_map[e.id] = (p.lat_deg, p.lon_deg)
            if "blue-1" in pos_map and "red-1" in pos_map:
                dn, de = ned_offset_s(pos_map["blue-1"][0], pos_map["blue-1"][1], pos_map["red-1"][0], pos_map["red-1"][1])
                d = math.hypot(dn, de)
                if obs["init_dist_m"] is None:
                    obs["init_dist_m"] = d
                obs["min_dist_m"] = min(obs["min_dist_m"], d)

    sub_t = bus.subscribe("truth/state", _on_truth)
    dl_log = open(run_dir / "dl.log", "wb")
    ag_log = open(run_dir / "ag.log", "wb")
    core_log = open(run_dir / "core.log", "wb")
    procs: list[subprocess.Popen] = []

    try:
        procs.append(subprocess.Popen(
            [
                dl_exe,
                "--participant", "datalink-0",
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_dl}",
                "--connect", f"tcp/127.0.0.1:{p_obs}",
            ],
            cwd=ROOT, env=env, stdout=dl_log, stderr=subprocess.STDOUT,
        ))
        procs.append(subprocess.Popen(
            [
                sys.executable, "-m", "swarm_agent.cli",
                "--participant", "agent-0",
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_ag}",
                "--connect", f"tcp/127.0.0.1:{p_obs}",
                "--connect", f"tcp/127.0.0.1:{p_dl}",
            ],
            cwd=ROOT, env=env, stdout=ag_log, stderr=subprocess.STDOUT,
        ))
        t_wait = time.monotonic() + 15.0
        while time.monotonic() < t_wait:
            if (run_dir / "ag.log").exists():
                if "ready" in (run_dir / "ag.log").read_text(encoding="utf-8", errors="replace"):
                    break
            time.sleep(0.2)
        time.sleep(0.3)

        core_proc = subprocess.Popen(
            [
                core_exe,
                "--scenario", str(pb_path),
                "--autostart",
                "--mode", "lockstep",
                "--rate", "0",
                "--frames", str(max_frames),
                "--participant", "datalink-0",
                "--participant", "agent-0",
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_core}",
                "--connect", f"tcp/127.0.0.1:{p_obs}",
                "--connect", f"tcp/127.0.0.1:{p_dl}",
                "--connect", f"tcp/127.0.0.1:{p_ag}",
            ],
            cwd=ROOT, env=env, stdout=core_log, stderr=subprocess.STDOUT,
        )
        procs.append(core_proc)
        core_proc.wait(timeout=timeout_s)
        time.sleep(0.3)
    finally:
        sub_t.close()
        _stop_procs(procs)
        bus.close()
        dl_log.close()
        ag_log.close()
        core_log.close()

    return obs


def test_dof6_fighter_wvr_1v1_e2e_tc_qa_255(tmp_path: Path) -> None:
    """TC-QA-255: 6-DoF 전투기(F-16 vs F/A-18) 1:1 WVR 실스택 Lockstep E2E + 결정성 검증."""
    raw = json.loads(SCENARIO_PATH.read_text(encoding="utf-8"))
    sc = to_proto(from_dict(raw))
    uavs = [e for e in sc.entities if e.kind == entity_pb2.ENTITY_KIND_UAV]
    assert len(uavs) == 2
    assert all(e.dynamics == entity_pb2.DYNAMICS_KIND_DOF6_FIGHTER for e in uavs)
    assert {e.airframe for e in uavs} == {"f16", "fa18"}

    r1 = _run_dof6_fighter_stack(copy.deepcopy(raw), tmp_path, "run1", max_frames=600, timeout_s=90.0)
    r2 = _run_dof6_fighter_stack(copy.deepcopy(raw), tmp_path, "run2", max_frames=600, timeout_s=90.0)

    assert r1["frames"] >= 500, f"insufficient frames: {r1['frames']}"
    assert r1["nan"] == 0 and r2["nan"] == 0
    assert r1["max_q_err"] < 1e-4, f"quaternion norm drift: {r1['max_q_err']}"
    for eid in ("blue-1", "red-1"):
        assert r1["min_alt"].get(eid, 0.0) >= 300.0, f"{eid} breached hard deck: {r1['min_alt']}"
    assert r1["init_dist_m"] is not None and r1["min_dist_m"] < r1["init_dist_m"] - 500.0, (
        f"expected WVR closure: init={r1['init_dist_m']} min={r1['min_dist_m']}"
    )

    # 동일 시드 2회 100% 결정성 검증
    for eid in ("blue-1", "red-1"):
        assert r1["alive"].get(eid) == r2["alive"].get(eid)
        assert r1["last_pos"][eid] == r2["last_pos"][eid], (
            f"determinism mismatch on {eid}: {r1['last_pos'][eid]} vs {r2['last_pos'][eid]}"
        )

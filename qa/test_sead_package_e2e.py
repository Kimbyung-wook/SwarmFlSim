"""TC-QA-253 (IMP-PAY-016, IMP-AGT-098): SEAD / DEAD 패키지 교전 교리 실스택 Lockstep E2E 검증.

구성:
- `ea-1` (`sead_package_doctrine` `ea_jammer`): `JammerCommand` 선행 활성화 + P2P 재밍 창 송신
- `sead-1` (`sead_package_doctrine` `sead_shooter`): 재밍 창 수신 후 적 SAM WEZ(10 km) 외곽 Stand-off에서
  `agm_standoff` 발사 + 즉시 Breakaway 이탈
- `isr-1` (`sead_package_doctrine` `isr_bda`): EO/IR 탐지·`TrackShare` + 탄착 후 BDA 완료
- `sam-1` (`ground_target`): `agm_standoff` PN 탄착 격파 검증

검증 항목:
1. `JamZone` 이벤트 선행 활성화 (발사 시각 이전 또는 동시)
2. `agm_standoff` 발사 거리 > 10 km (SAM WEZ 외곽 Stand-off 유지)
3. `sam-1` 탄착 격파 (`kill` 이벤트) 및 아군 3기 전원 생존 (`ea-1`, `sead-1`, `isr-1`)
4. NaN 0건 및 동일 시드 2회 결정성 100% 일치
"""

from __future__ import annotations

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

from swarm.v1 import sim_pb2, truth_pb2
from swarm_api import keys
from swarm_api.bus import BusConfig, open_bus
from swarm_api.geo import ned_offset_s
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from swarm_env import load_swarm_env, resolve_build_dir, zenoh_lib_dirs

SEAD_DEMO_PATH = ROOT / "simulator" / "scenario" / "examples" / "sead_dead_package.json"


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


def _run_sead_lockstep(tmp_path: Path, run_id: str, max_frames: int = 2800) -> dict[str, Any]:
    bd = _find_build_dir()
    if bd is None:
        pytest.skip("C++ build directory not found")

    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")
    env = _cpp_env()

    raw = json.loads(SEAD_DEMO_PATH.read_text(encoding="utf-8"))
    sc_msg = to_proto(from_dict(raw))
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
    done_ev = threading.Event()
    latest_pos: dict[str, tuple[float, float, float]] = {}
    obs: dict[str, Any] = {
        "frames": 0,
        "nan": 0,
        "alive": {},
        "jam_active_s": None,
        "launch_s": None,
        "launch_dist_m": 0.0,
        "impact_s": None,
        "killed": [],
        "sead_min_dist_m": float("inf"),
        "final_pos": {},
    }

    def _on_truth(s) -> None:
        tf = truth_pb2.TruthFrame.FromString(s.payload)
        with lock:
            obs["frames"] += 1
            for e in tf.entities:
                p = e.kinematics.position
                v = e.kinematics.velocity_ned_mps
                vals = (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y, v.z)
                if any(not math.isfinite(x) for x in vals):
                    obs["nan"] += 1
                obs["alive"][e.id] = e.alive
                latest_pos[e.id] = (p.lat_deg, p.lon_deg, p.alt_m)
                obs["final_pos"][e.id] = (round(p.lat_deg, 6), round(p.lon_deg, 6), round(p.alt_m, 2))
            if "sead-1" in latest_pos and "sam-1" in latest_pos:
                dn, de = ned_offset_s(
                    latest_pos["sead-1"][0], latest_pos["sead-1"][1],
                    latest_pos["sam-1"][0], latest_pos["sam-1"][1],
                )
                d = math.hypot(dn, de)
                if d < obs["sead_min_dist_m"]:
                    obs["sead_min_dist_m"] = d
            if tf.header.frame >= max_frames:
                done_ev.set()

    def _on_event(s) -> None:
        ev = truth_pb2.TruthEvent.FromString(s.payload)
        t_s = ev.header.sim_time_us * 1e-6
        with lock:
            if ev.HasField("jam_zone") and ev.jam_zone.active and obs["jam_active_s"] is None:
                obs["jam_active_s"] = t_s
            elif ev.HasField("launch") and ev.launch.shooter == "sead-1" and obs["launch_s"] is None:
                obs["launch_s"] = t_s
                if "sead-1" in latest_pos and "sam-1" in latest_pos:
                    dn, de = ned_offset_s(
                        latest_pos["sead-1"][0], latest_pos["sead-1"][1],
                        latest_pos["sam-1"][0], latest_pos["sam-1"][1],
                    )
                    obs["launch_dist_m"] = math.hypot(dn, de)
            elif ev.HasField("impact") and obs["impact_s"] is None:
                obs["impact_s"] = t_s
            elif ev.HasField("kill"):
                obs["killed"].append(ev.kill.entity_id)

    subs = [
        bus.subscribe("truth/state", _on_truth),
        bus.subscribe("truth/event/**", _on_event),
    ]

    dl_log = open(run_dir / "datalink.log", "wb")
    ag_log = open(run_dir / "agent.log", "wb")
    core_log = open(run_dir / "core.log", "wb")
    logs = [dl_log, ag_log, core_log]
    procs: list[subprocess.Popen] = []
    try:
        dl_cmd = [
            dl_exe,
            "--participant", "datalink-0",
            "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_dl}",
            "--connect", f"tcp/127.0.0.1:{p_obs}",
            "--outcome-mode", "aggregate",
        ]
        procs.append(subprocess.Popen(dl_cmd, cwd=ROOT, env=env, stdout=dl_log, stderr=subprocess.STDOUT))

        ag_cmd = [
            sys.executable, "-m", "swarm_agent.cli",
            "--participant", "agent-0",
            "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_ag}",
            "--connect", f"tcp/127.0.0.1:{p_obs}",
            "--connect", f"tcp/127.0.0.1:{p_dl}",
        ]
        procs.append(subprocess.Popen(ag_cmd, cwd=ROOT, env=env, stdout=ag_log, stderr=subprocess.STDOUT))
        t_wait = time.monotonic() + 15.0
        while time.monotonic() < t_wait:
            if (run_dir / "agent.log").exists():
                txt = (run_dir / "agent.log").read_text(encoding="utf-8", errors="replace")
                if "ready" in txt:
                    break
            time.sleep(0.2)
        time.sleep(0.3)

        core_cmd = [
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
        ]
        core_proc = subprocess.Popen(core_cmd, cwd=ROOT, env=env, stdout=core_log, stderr=subprocess.STDOUT)
        procs.append(core_proc)
        core_proc.wait(timeout=120.0)
        done_ev.wait(timeout=5.0)
        time.sleep(0.3)
    finally:
        _stop_procs(procs)
        for sub in subs:
            sub.close()
        bus.close()
        for f in logs:
            f.close()

    return obs


def test_tc_qa_253_sead_dead_package_lockstep_e2e(tmp_path: Path) -> None:
    """TC-QA-253: SEAD/DEAD 패키지 실스택 Lockstep E2E (EA 선행 재밍 -> Stand-off agm_standoff -> SAM 격파 + 결정성)."""
    r1 = _run_sead_lockstep(tmp_path, "run1", max_frames=2800)
    r2 = _run_sead_lockstep(tmp_path, "run2", max_frames=2800)

    print(
        f"\n[TC-QA-253 SEAD/DEAD] frames={r1['frames']} jam_s={r1['jam_active_s']} "
        f"launch_s={r1['launch_s']} launch_dist={r1['launch_dist_m']:.1f}m "
        f"min_standoff={r1['sead_min_dist_m']:.1f}m impact_s={r1['impact_s']} killed={r1['killed']}"
    )

    assert r1["nan"] == 0 and r2["nan"] == 0
    assert r1["jam_active_s"] is not None, "EA jammer must activate JamZone"
    assert r1["launch_s"] is not None, "SEAD shooter must launch agm_standoff"
    assert r1["jam_active_s"] <= r1["launch_s"] + 0.5, "EA jamming window must precede/enable standoff launch"
    assert r1["launch_dist_m"] > 10000.0, f"Stand-off launch violated SAM WEZ: {r1['launch_dist_m']:.1f} m"
    assert r1["sead_min_dist_m"] > 9500.0, f"SEAD shooter entered SAM WEZ: {r1['sead_min_dist_m']:.1f} m"
    assert "sam-1" in r1["killed"], f"Expected sam-1 killed, got {r1['killed']}"
    for ally in ("ea-1", "sead-1", "isr-1"):
        assert r1["alive"].get(ally, False) is True, f"Ally {ally} should survive"

    # 동일 시드 2회 결정성 검증
    assert r1["killed"] == r2["killed"]
    assert r1["launch_s"] == r2["launch_s"]
    assert r1["impact_s"] == r2["impact_s"]
    assert r1["final_pos"] == r2["final_pos"]

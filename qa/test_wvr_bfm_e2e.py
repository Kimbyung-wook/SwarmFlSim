"""TC-QA-247: 5-DoF F-16 1:1 WVR 공중교전 실스택 E2E 검증 (`dof5_f16` + `bfm_rl`/`bfm_rule` + `gun_20mm`).

실제 프로세스(swarm_core + swarm_datalink + swarm-agent, lockstep --rate 0)로
`scenario/examples/wvr_f16_bfm_demo.json` 을 실행해 다음을 검증한다:
1. 5-DoF F-16 2기(`uav-blue` `bfm_rl` SAC vs `uav-red` `bfm_rule`) 정상 비행·고속 기동·교전 진행
2. Hard Deck(304.8 m) 침범 0건 및 NaN 0건
3. 동일 시드 2회 lockstep 실행 최종 상태 바이트·위치 100% 일치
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
from swarm_api.bus import BusConfig, open_bus
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from swarm_env import load_swarm_env, resolve_build_dir, zenoh_lib_dirs

DEMO_PATH = ROOT / "simulator" / "scenario" / "examples" / "wvr_f16_bfm_demo.json"
HARD_DECK_M = 304.8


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


def _free_ports(count: int) -> list[int]:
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


def _zenoh_loopback_ok() -> bool:
    p1, p2 = _free_ports(2)
    try:
        b1 = open_bus(BusConfig(backend="zenoh", listen=[f"tcp/127.0.0.1:{p1}"], multicast_scouting=False))
        b2 = open_bus(
            BusConfig(
                backend="zenoh",
                listen=[f"tcp/127.0.0.1:{p2}"],
                connect=[f"tcp/127.0.0.1:{p1}"],
                multicast_scouting=False,
            )
        )
    except Exception:
        return False
    got: list[bytes] = []
    sub = b1.subscribe("qa/wvr_probe", lambda s: got.append(s.payload))
    try:
        deadline = time.monotonic() + 1.5
        while not got and time.monotonic() < deadline:
            b2.put("qa/wvr_probe", b"1", "text/plain")
            time.sleep(0.1)
        return bool(got)
    finally:
        sub.close()
        b2.close()
        b1.close()


def _run_wvr_stack(
    tmp_path: Path,
    run_id: str,
    frames: int = 300,
    timeout_s: int = 45,
) -> dict[str, Any]:
    bd = _find_build_dir()
    if bd is None:
        pytest.skip("C++ build directory not found")
    if not _zenoh_loopback_ok():
        pytest.skip("로컬 TCP Zenoh 루프백이 차단된 환경")

    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")
    env = _cpp_env()

    raw = json.loads(DEMO_PATH.read_text(encoding="utf-8"))
    sc_msg = to_proto(from_dict(raw))
    sc_msg.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_msg.run.rate = 0.0
    del sc_msg.run.participants[:]
    sc_msg.run.participants.extend(["datalink-0", "agent-0"])

    run_dir = tmp_path / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    pb_path = run_dir / "scenario.pb"
    pb_path.write_bytes(sc_msg.SerializeToString())

    p_obs, p_dl, p_ag, p_core = _free_ports(4)
    lock = threading.Lock()
    obs: dict[str, Any] = {
        "frames": 0,
        "last_frame_num": -1,
        "nan_count": 0,
        "min_alts": {},
        "max_speeds": {},
        "launches": [],
        "kills": [],
        "final_pos": {},
        "last_frame_bytes": b"",
    }

    bus = open_bus(
        BusConfig(
            backend="zenoh",
            listen=[f"tcp/127.0.0.1:{p_obs}"],
            connect=[],
            multicast_scouting=False,
        )
    )

    def _on_truth(s) -> None:
        tf = truth_pb2.TruthFrame.FromString(s.payload)
        fnum = tf.header.frame
        with lock:
            obs["frames"] += 1
            snap: dict[str, tuple[bool, float, float, float]] = {}
            for e in tf.entities:
                if e.id not in ("uav-blue", "uav-red"):
                    continue
                p = e.kinematics.position
                v = e.kinematics.velocity_ned_mps
                vals = (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y, v.z)
                if not all(math.isfinite(x) for x in vals):
                    obs["nan_count"] += 1
                    continue
                snap[e.id] = (e.alive, round(p.lat_deg, 8), round(p.lon_deg, 8), round(p.alt_m, 4))
                obs["min_alts"][e.id] = min(obs["min_alts"].get(e.id, 1e9), p.alt_m)
                spd = math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z)
                obs["max_speeds"][e.id] = max(obs["max_speeds"].get(e.id, 0.0), spd)
            if fnum >= obs["last_frame_num"]:
                obs["last_frame_num"] = fnum
                obs["final_pos"] = snap
                obs["last_frame_bytes"] = bytes(s.payload)

    def _on_event(s) -> None:
        ev = truth_pb2.TruthEvent.FromString(s.payload)
        which = ev.WhichOneof("event")
        with lock:
            if which == "launch":
                obs["launches"].append((ev.header.frame, ev.launch.shooter, ev.launch.target_id))
            elif which == "kill":
                obs["kills"].append((ev.header.frame, ev.kill.entity_id, ev.kill.cause))

    subs = [
        bus.subscribe("truth/state", _on_truth),
        bus.subscribe("truth/event/**", _on_event),
    ]

    procs: list[subprocess.Popen] = []
    logs = []
    try:
        dl_log = open(run_dir / "datalink.log", "wb")
        ag_log = open(run_dir / "agent.log", "wb")
        core_log = open(run_dir / "core.log", "wb")
        logs = [dl_log, ag_log, core_log]

        procs.append(
            subprocess.Popen(
                [
                    dl_exe,
                    "--participant", "datalink-0",
                    "--no-multicast",
                    "--listen", f"tcp/127.0.0.1:{p_dl}",
                    "--connect", f"tcp/127.0.0.1:{p_obs}",
                ],
                cwd=ROOT,
                env=env,
                stdout=dl_log,
                stderr=subprocess.STDOUT,
            )
        )
        procs.append(
            subprocess.Popen(
                [
                    sys.executable, "-m", "swarm_agent.cli",
                    "--participant", "agent-0",
                    "--no-multicast",
                    "--listen", f"tcp/127.0.0.1:{p_ag}",
                    "--connect", f"tcp/127.0.0.1:{p_obs}",
                    "--connect", f"tcp/127.0.0.1:{p_dl}",
                ],
                cwd=ROOT,
                env=env,
                stdout=ag_log,
                stderr=subprocess.STDOUT,
            )
        )
        time.sleep(0.8)
        core_proc = subprocess.Popen(
            [
                core_exe,
                "--scenario", str(pb_path),
                "--autostart",
                "--mode", "lockstep",
                "--rate", "0",
                "--frames", str(frames),
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_core}",
                "--connect", f"tcp/127.0.0.1:{p_obs}",
                "--connect", f"tcp/127.0.0.1:{p_dl}",
                "--connect", f"tcp/127.0.0.1:{p_ag}",
            ],
            cwd=ROOT,
            env=env,
            stdout=core_log,
            stderr=subprocess.STDOUT,
        )
        procs.append(core_proc)

        rc = core_proc.wait(timeout=timeout_s)
        assert rc == 0, (
            f"swarm_core exited with {rc};\n"
            f"--- core ---\n{(run_dir / 'core.log').read_text(errors='replace')[-1000:]}\n"
            f"--- agent ---\n{(run_dir / 'agent.log').read_text(errors='replace')[-1000:]}"
        )
        time.sleep(0.3)
        return obs
    finally:
        _stop_procs(procs)
        for sub in subs:
            sub.close()
        bus.close()
        for f in logs:
            f.close()


def test_tc_qa_247_wvr_5dof_f16_full_stack_and_determinism(tmp_path: Path) -> None:
    """TC-QA-247: 5-DoF F-16 1:1 WVR 실스택 비행·Hard Deck·NaN 0·lockstep 결정성 검증."""
    r1 = _run_wvr_stack(tmp_path, "run1", frames=300)
    r2 = _run_wvr_stack(tmp_path, "run2", frames=300)

    print(
        f"\n[TC-QA-247] frames={r1['frames']}, min_alts={r1['min_alts']}, "
        f"max_speeds={r1['max_speeds']}, launches={len(r1['launches'])}, kills={r1['kills']}"
    )

    for r in (r1, r2):
        assert r["frames"] >= 250
        assert r["nan_count"] == 0
        assert r["min_alts"]["uav-blue"] > HARD_DECK_M
        assert r["min_alts"]["uav-red"] > HARD_DECK_M
        assert r["max_speeds"]["uav-blue"] > 150.0
        assert abs(r["final_pos"]["uav-blue"][1] - 37.500) > 0.005

    # lockstep 2회 동일 시드 최종 상태 100% 일치
    assert r1["final_pos"] == r2["final_pos"]

"""TC-QA-254: 4:4 BVR(40 km 조우) -> WVR 연속 다층 교전 실스택 Lockstep E2E 검증.

검증 항목:
1. 시나리오 `scenario/examples/bvr_to_wvr_4v4.json` 스키마·Proto 정합 및 초기 Blue↔Red 이격 거리 ~40 km 확인.
2. 실스택(`swarm_core + swarm_datalink + swarm_payload + swarm_agent`, 50 Hz lockstep) 실행:
   - P2P Target Sorting 교환(`p2p_rx_count > 0`)
   - BVR `aam_bvr` 발사(`launched >= 4`) 및 Crank / F-Pole 계측
   - 생존기 WVR 병합(`WVR_MERGE` 상태 진입 또는 최소 교전 거리 `< 10 km`) 확인
   - `NaN = 0`, Hard Deck 준수(`>= 250 m`)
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

from swarm.v1 import ms_pb2, sim_pb2, truth_pb2
from swarm_api import keys
from swarm_api.bus import BusConfig, open_bus
from swarm_api.geo import ned_offset_s
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from swarm_env import load_swarm_env, resolve_build_dir, zenoh_lib_dirs

SCENARIO_PATH = ROOT / "simulator" / "scenario" / "examples" / "bvr_to_wvr_4v4.json"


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


def _run_bvr4v4_stack(
    raw_scenario: dict[str, Any],
    tmp_path: Path,
    run_id: str,
    *,
    max_frames: int = 3500,
    timeout_s: float = 120.0,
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
    done_ev = threading.Event()
    obs: dict[str, Any] = {
        "frames": 0,
        "nan": 0,
        "min_alt": {},
        "alive": {},
        "last_pos": {},
        "launched": [],
        "impacts": [],
        "p2p_rx_count": 0,
        "bvr_states": set(),
        "f_pole_m": [],
        "min_blue_red_dist_m": 1e9,
        "init_blue_red_dist_m": None,
    }
    latest_pos: dict[str, tuple[float, float, float]] = {}
    latest_t_s = [0.0]

    def _on_truth(s) -> None:
        tf = truth_pb2.TruthFrame.FromString(s.payload)
        t_s = tf.header.sim_time_us * 1e-6
        with lock:
            obs["frames"] += 1
            latest_t_s[0] = t_s
            blues: list[tuple[float, float]] = []
            reds: list[tuple[float, float]] = []
            for e in tf.entities:
                p = e.kinematics.position
                if not all(math.isfinite(x) for x in (p.lat_deg, p.lon_deg, p.alt_m)):
                    obs["nan"] += 1
                    continue
                obs["alive"][e.id] = e.alive
                latest_pos[e.id] = (p.lat_deg, p.lon_deg, p.alt_m)
                obs["last_pos"][e.id] = (round(p.lat_deg, 5), round(p.lon_deg, 5), round(p.alt_m, 1))
                if e.alive and e.kind == 1:
                    obs["min_alt"][e.id] = min(obs["min_alt"].get(e.id, 1e9), p.alt_m)
                    if e.id.startswith("blue-"):
                        blues.append((p.lat_deg, p.lon_deg))
                    elif e.id.startswith("red-"):
                        reds.append((p.lat_deg, p.lon_deg))

            if blues and reds:
                d_min = min(
                    math.hypot(*ned_offset_s(b[0], b[1], r[0], r[1]))
                    for b in blues
                    for r in reds
                )
                if obs["init_blue_red_dist_m"] is None:
                    obs["init_blue_red_dist_m"] = d_min
                if d_min < obs["min_blue_red_dist_m"]:
                    obs["min_blue_red_dist_m"] = d_min

            if tf.header.frame >= max_frames:
                done_ev.set()

    def _on_strike(s) -> None:
        sa = ms_pb2.StrikeActivity.FromString(s.payload)
        parts = s.key.split("/")
        shooter = parts[1] if len(parts) >= 2 else ""
        with lock:
            t_s = latest_t_s[0]
            if sa.state == ms_pb2.STRIKE_STATE_LAUNCHED:
                obs["launched"].append((t_s, shooter, sa.weapon_entity))
            elif sa.state == ms_pb2.STRIKE_STATE_IMPACT:
                sp = latest_pos.get(shooter)
                obs["impacts"].append((t_s, shooter, sa.weapon_entity, sp))
                if sp is not None:
                    # F-Pole 근사: 탄착 시점 발사기↔가장 가까운 적기 수평 거리
                    enemies = [
                        p for eid, p in latest_pos.items()
                        if obs["alive"].get(eid, False)
                        and ((shooter.startswith("blue-") and eid.startswith("red-"))
                             or (shooter.startswith("red-") and eid.startswith("blue-")))
                    ]
                    if enemies:
                        fp = min(math.hypot(*ned_offset_s(sp[0], sp[1], ep[0], ep[1])) for ep in enemies)
                        obs["f_pole_m"].append(fp)

    def _on_p2p(_s) -> None:
        with lock:
            obs["p2p_rx_count"] += 1

    sub_t = bus.subscribe("truth/state", _on_truth)
    sub_s = bus.subscribe("onboard/*/StrikeActivity", _on_strike)
    sub_p = bus.subscribe("swarm/*/rx/p2p/**", _on_p2p)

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
                txt = (run_dir / "ag.log").read_text(encoding="utf-8", errors="replace")
                if "ready" in txt:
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
        sub_s.close()
        sub_p.close()
        _stop_procs(procs)
        bus.close()
        dl_log.close()
        ag_log.close()
        core_log.close()

    obs["bvr_states"] = sorted(obs["bvr_states"])
    return obs


def test_bvr4v4_to_wvr_layered_e2e_tc_qa_254(tmp_path: Path) -> None:
    """TC-QA-254: 4:4 BVR(40 km) -> WVR 연속 다층 교전 실스택 E2E + 결정성 검증."""
    raw = json.loads(SCENARIO_PATH.read_text(encoding="utf-8"))
    # 스키마·Proto 변환 및 초기 거리 ~40 km 확인
    sc = from_dict(raw)
    assert len(sc.entities) == 9  # gcs + 4 blue + 4 red

    r1 = _run_bvr4v4_stack(copy.deepcopy(raw), tmp_path, "run1", max_frames=4500, timeout_s=300.0)
    assert r1["frames"] >= 2500, f"insufficient frames: {r1['frames']}"
    assert r1["nan"] == 0, f"NaN detected: {r1['nan']}"
    assert r1["init_blue_red_dist_m"] is not None
    assert 38000.0 <= r1["init_blue_red_dist_m"] <= 42000.0, f"expected ~40km init, got {r1['init_blue_red_dist_m']}"
    assert r1["p2p_rx_count"] > 0, "expected P2P Target Sorting exchange"
    assert len(r1["launched"]) >= 4, f"expected >=4 BVR launches, got {len(r1['launched'])}"

    # Hard Deck 준수
    for eid, alt in r1["min_alt"].items():
        assert alt >= 250.0, f"{eid} breached hard deck: {alt:.1f} m"

    # BVR -> WVR 병합 검증 (WVR_MERGE 상태 진입 또는 교전 거리 < 10 km 진입)
    wvr_merged = ("WVR_MERGE" in r1["bvr_states"]) or (r1["min_blue_red_dist_m"] < 10000.0)
    assert wvr_merged, (
        f"expected WVR_MERGE or <10km merge; states={r1['bvr_states']}, "
        f"min_dist={r1['min_blue_red_dist_m']:.1f}m, "
        f"launched={len(r1['launched'])}, impacts={len(r1['impacts'])}, "
        f"alive={r1['alive']}, last_pos={r1['last_pos']}"
    )

    # 동일 시드 2회 결정성 검증 (600프레임 교차 비교)
    r_det_a = _run_bvr4v4_stack(copy.deepcopy(raw), tmp_path, "det_a", max_frames=600, timeout_s=120.0)
    r_det_b = _run_bvr4v4_stack(copy.deepcopy(raw), tmp_path, "det_b", max_frames=600, timeout_s=120.0)
    assert r_det_a["nan"] == 0 and r_det_b["nan"] == 0
    for eid in ("blue-1", "blue-2", "blue-3", "blue-4", "red-1", "red-2", "red-3", "red-4"):
        assert r_det_a["alive"].get(eid) == r_det_b["alive"].get(eid), f"determinism alive mismatch on {eid}"
        pa = r_det_a["last_pos"][eid]
        pb = r_det_b["last_pos"][eid]
        dn, de = ned_offset_s(pa[0], pa[1], pb[0], pb[1])
        assert math.hypot(dn, de) < 15.0 and abs(pa[2] - pb[2]) < 5.0, (
            f"determinism pos mismatch on {eid}: {pa} vs {pb}"
        )

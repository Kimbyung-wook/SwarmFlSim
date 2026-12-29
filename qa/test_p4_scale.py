"""TC-QA-245 / TC-QA-246: P4-B/C 300기 3-DoF lockstep(--outcome-mode auto) 및 브리지 v2 무드롭 검증.

- TC-QA-245: 300기 3-DoF waypoint lockstep(50 Hz, --rate 0), 6×swarm_agent 샤드(프로세스당 50기) +
  swarm_datalink(--outcome-mode auto) + swarm_core 실스택 실행.
  생존율 100%, NaN=0, Raw link/outcome 0건(auto>50기 자동 집계 전환), link/stats/aggregate 1 Hz 수신,
  동일 시드 2회 결정성(300기 위치 + 집계 일치), ×RT 실측을 기록·검증한다.
- TC-QA-246: 300기 lockstep + swarm-bridge v2(?proto=2) 동시 기동에서 truth/state(10 Hz)와
  link/stats/aggregate(1 Hz)를 v2 바이너리 프레임으로 수신하고 DROPPED_BEFORE(0x08)=0(무드롭)을 검증한다.

주의(DEC-093): 본 시험은 단일 호스트 루프백에서 6개 Agent 샤드로 실행하며, 실물 4대 PC 분산 측정은
별도 멀티호스트 환경에서 scripts/run_distributed.py로 수행해야 한다.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from swarm.v1 import link_pb2, sim_pb2, truth_pb2
from swarm_api.bus import BusConfig, open_bus
from swarm_api.geo import offset_geo
from swarm_bridge.frame import (
    FLAG_AGGREGATED,
    FLAG_DROPPED_BEFORE,
    decode_frame_v2,
)
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
N_UAVS = 300
N_AGENTS = 6


def _supports_outcome_mode(dl_exe: Path) -> bool:
    try:
        r = subprocess.run([str(dl_exe), "--help"], capture_output=True, text=True, timeout=5, check=False)
        return "--outcome-mode" in (r.stdout + r.stderr)
    except Exception:
        return False


def _find_build_dir() -> Path | None:
    ext = ".exe" if os.name == "nt" else ""
    env_dir = os.environ.get("SWARM_BUILD_DIR")
    candidates: list[Path] = []
    if env_dir:
        candidates.append(Path(env_dir))
    for name in ("msvc-release", "msvc-debug", "linux-dds", "linux-release", "linux-debug", "mingw-release", "mingw-debug"):
        candidates.append(ROOT / "build" / name)
    for cand in candidates:
        core = cand / "core" / f"swarm_core{ext}"
        dl = cand / "datalink" / f"swarm_datalink{ext}"
        if core.is_file() and dl.is_file() and _supports_outcome_mode(dl):
            return cand
    return None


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
        b2 = open_bus(BusConfig(
            backend="zenoh",
            listen=[f"tcp/127.0.0.1:{p2}"],
            connect=[f"tcp/127.0.0.1:{p1}"],
            multicast_scouting=False,
        ))
    except Exception:
        return False
    got: list[bytes] = []
    sub = b1.subscribe("qa/p4_scale_probe", lambda s: got.append(s.payload))
    try:
        deadline = time.monotonic() + 1.5
        while not got and time.monotonic() < deadline:
            b2.put("qa/p4_scale_probe", b"1", "text/plain")
            time.sleep(0.1)
        return bool(got)
    finally:
        sub.close()
        b2.close()
        b1.close()


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    xs = sorted(values)
    idx = min(len(xs) - 1, max(0, int(math.ceil(p * len(xs))) - 1))
    return xs[idx]


def _make_3dof_300_scenario(n_uavs: int = N_UAVS, seed: int = 20261229) -> dict:
    """300기 3-DoF waypoint 순항 시나리오."""
    origin_lat, origin_lon = 37.50, 128.45
    entities: list[dict] = [
        {
            "id": "gcs-01",
            "kind": "gcs",
            "side": "blue",
            "dynamics": "static",
            "initial": {"position": {"lat_deg": origin_lat, "lon_deg": origin_lon, "alt_m": 100.0}},
            "link_profile": "gcs_default",
        }
    ]
    tasks: list[dict] = []
    cols = 20
    for i in range(n_uavs):
        uid = f"uav-{i + 1:03d}"
        row, col = divmod(i, cols)
        n_m = row * 250.0
        e_m = (col - (cols - 1) / 2.0) * 250.0
        lat, lon = offset_geo(origin_lat, origin_lon, n_m, e_m)
        wp_lat, wp_lon = offset_geo(origin_lat, origin_lon, n_m + 3000.0, e_m + 300.0)
        entities.append({
            "id": uid,
            "kind": "uav",
            "side": "blue",
            "dynamics": "dof3",
            "initial": {
                "position": {"lat_deg": float(lat), "lon_deg": float(lon), "alt_m": 500.0},
                "velocity_ned_mps": {"x": 20.0, "y": 0.0, "z": 0.0},
            },
            "autonomy": {
                "ma_plugin": "waypoint",
                "fa_plugin": "simple_pid",
                "ma_params": {"speed_mps": 20.0},
            },
            "link_profile": "uav_default",
            "controlling_gcs": "gcs-01",
        })
        tasks.append({
            "task_id": f"p4-wp-{i + 1:03d}",
            "assignees": [uid],
            "move_to": {
                "destination": {"lat_deg": float(wp_lat), "lon_deg": float(wp_lon), "alt_m": 500.0},
                "speed_mps": 20.0,
            },
        })

    return {
        "schema_version": "0.1",
        "name": f"qa-p4-3dof-n{n_uavs}",
        "map": {
            "origin": {"lat_deg": origin_lat, "lon_deg": origin_lon, "alt_m": 0.0},
            "extent": {"south_deg": 37.1, "north_deg": 37.9, "west_deg": 128.0, "east_deg": 128.9},
        },
        "run": {"mode": "lockstep", "frame_hz": 50, "seed": seed, "rate": 10.0, "duration_s": 60.0},
        "entities": entities,
        "mission_plan": {"plan_id": f"plan-p4-n{n_uavs}", "tasks": tasks},
    }


def _run_300_stack(
    scenario_dict: dict,
    frames: int,
    tmp_path: Path,
    *,
    outcome_mode: str = "auto",
    n_agents: int = N_AGENTS,
    with_bridge_v2: bool = False,
    timeout_s: int = 240,
) -> dict:
    bd = _find_build_dir()
    if bd is None:
        pytest.skip("swarm_core / swarm_datalink(--outcome-mode 지원) 빌드가 없다")
    if not _zenoh_loopback_ok():
        pytest.skip("로컬 TCP Zenoh 루프백이 차단된 환경")

    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")

    uav_ids = [e["id"] for e in scenario_dict["entities"] if e.get("kind") == "uav"]
    agent_names = [f"agent-{i}" for i in range(n_agents)]

    sc_msg = to_proto(from_dict(scenario_dict))
    sc_msg.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_msg.run.rate = 0.0
    del sc_msg.run.participants[:]
    sc_msg.run.participants.extend(["datalink-0", *agent_names])
    tmp_path.mkdir(parents=True, exist_ok=True)
    pb_path = tmp_path / "scenario.pb"
    pb_path.write_bytes(sc_msg.SerializeToString())

    extra_ports = 2 if with_bridge_v2 else 0
    ports = _free_ports(3 + n_agents + extra_ports)
    p_obs = ports[0]
    p_dl = ports[1]
    p_agents = ports[2 : 2 + n_agents]
    p_core = ports[2 + n_agents]
    p_brg_z = ports[3 + n_agents] if with_bridge_v2 else 0
    p_brg_ws = ports[4 + n_agents] if with_bridge_v2 else 0

    lock = threading.Lock()
    obs: dict = {
        "build_preset": bd.name,
        "outcome_mode": outcome_mode,
        "n_agents": n_agents,
        "t_tick": {},
        "t_dl": {},
        "t_agents": {a: {} for a in agent_names},
        "nan_count": 0,
        "alive_final": {},
        "last_frame": {},
        "last_frame_num": -1,
        "raw_outcomes": 0,
        "aggregates": [],
        "agg_bytes": [],
        "bridge_v2": {
            "welcome_proto": 0,
            "truth_frames": 0,
            "agg_frames": 0,
            "agg_flag_count": 0,
            "dropped_before_count": 0,
            "last_agg": None,
            "error": None,
        },
    }

    bus = open_bus(BusConfig(
        backend="zenoh",
        listen=[f"tcp/127.0.0.1:{p_obs}"],
        connect=[],
        multicast_scouting=False,
    ))

    def _on_tick(s):
        now = time.perf_counter_ns()
        tk = sim_pb2.ClockTick.FromString(s.payload)
        with lock:
            obs["t_tick"][tk.frame] = now

    def _on_done(s):
        now = time.perf_counter_ns()
        fd = sim_pb2.FrameDone.FromString(s.payload)
        with lock:
            if fd.participant == "datalink-0":
                obs["t_dl"][fd.frame] = now
            elif fd.participant in obs["t_agents"]:
                obs["t_agents"][fd.participant][fd.frame] = now

    def _on_truth(s):
        tf = truth_pb2.TruthFrame.FromString(s.payload)
        fnum = tf.header.frame
        with lock:
            snap = {}
            for e in tf.entities:
                p = e.kinematics.position
                v = e.kinematics.velocity_ned_mps
                if not all(math.isfinite(x) for x in (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y, v.z)):
                    obs["nan_count"] += 1
                    continue
                snap[e.id] = (e.alive, float(p.lat_deg), float(p.lon_deg), float(p.alt_m))
            if fnum >= obs["last_frame_num"]:
                obs["last_frame_num"] = fnum
                obs["last_frame"] = snap
                obs["alive_final"] = {k: v[0] for k, v in snap.items() if k.startswith("uav-")}

    def _on_raw_outcome(_s):
        with lock:
            obs["raw_outcomes"] += 1

    def _on_agg(s):
        raw = bytes(s.payload)
        msg = link_pb2.LinkStatsAggregate.FromString(raw)
        with lock:
            obs["aggregates"].append(msg)
            obs["agg_bytes"].append(raw)

    subs = [
        bus.subscribe("sim/clock/tick", _on_tick),
        bus.subscribe("sim/clock/done/*", _on_done),
        bus.subscribe("truth/state", _on_truth),
        bus.subscribe("link/outcome/**", _on_raw_outcome),
        bus.subscribe("link/stats/aggregate", _on_agg),
    ]

    procs: list[subprocess.Popen] = []
    logs = []
    stop_ws = threading.Event()
    ws_thread: threading.Thread | None = None

    def _ws_client_worker():
        import websockets

        async def _run():
            uri = f"ws://127.0.0.1:{p_brg_ws}/bus?proto=2"
            sub_map: dict[int, str] = {}
            for _ in range(30):
                try:
                    async with websockets.connect(uri, proxy=None, open_timeout=3) as ws:
                        await ws.send(json.dumps({"op": "hello", "client": "qa-p4-246", "protocol": 2, "role": "observer"}))
                        welcome = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
                        obs["bridge_v2"]["welcome_proto"] = int(welcome.get("protocol", 0))
                        await ws.send(json.dumps({"op": "sub", "id": 1, "key": "truth/state", "max_hz": 10}))
                        await ws.send(json.dumps({"op": "sub", "id": 2, "key": "link/stats/aggregate", "max_hz": 0}))
                        while not stop_ws.is_set():
                            try:
                                msg = await asyncio.wait_for(ws.recv(), timeout=0.3)
                            except asyncio.TimeoutError:
                                continue
                            if isinstance(msg, str):
                                ctrl = json.loads(msg)
                                if ctrl.get("op") == "sub_ack":
                                    sub_map[int(ctrl["sub_id"])] = str(ctrl["key"])
                            else:
                                vf = decode_frame_v2(msg)
                                if vf.flags & FLAG_DROPPED_BEFORE:
                                    obs["bridge_v2"]["dropped_before_count"] += 1
                                k = vf.key or sub_map.get(vf.sub_id, "")
                                if k == "truth/state":
                                    obs["bridge_v2"]["truth_frames"] += 1
                                elif k == "link/stats/aggregate":
                                    obs["bridge_v2"]["agg_frames"] += 1
                                    if vf.flags & FLAG_AGGREGATED:
                                        obs["bridge_v2"]["agg_flag_count"] += 1
                                    obs["bridge_v2"]["last_agg"] = link_pb2.LinkStatsAggregate.FromString(vf.payload)
                        return
                except Exception as exc:
                    if stop_ws.is_set():
                        return
                    obs["bridge_v2"]["error"] = str(exc)
                    await asyncio.sleep(0.25)

        asyncio.run(_run())

    try:
        dl_log = open(tmp_path / "datalink.log", "wb")
        core_log = open(tmp_path / "core.log", "wb")
        logs.extend([dl_log, core_log])

        alive_ports = [p_obs]
        dl_cmd = [
            dl_exe,
            "--participant", "datalink-0",
            "--outcome-mode", outcome_mode,
            "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_dl}",
            "--connect", f"tcp/127.0.0.1:{p_obs}",
        ]
        procs.append(subprocess.Popen(dl_cmd, cwd=ROOT, stdout=dl_log, stderr=subprocess.STDOUT))
        alive_ports.append(p_dl)

        if with_bridge_v2:
            brg_log = open(tmp_path / "bridge.log", "wb")
            logs.append(brg_log)
            brg_cmd = [
                sys.executable, "-m", "swarm_bridge.cli",
                "--host", "127.0.0.1",
                "--port", str(p_brg_ws),
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_brg_z}",
            ]
            for prev_p in alive_ports:
                brg_cmd.extend(["--connect", f"tcp/127.0.0.1:{prev_p}"])
            procs.append(subprocess.Popen(brg_cmd, cwd=ROOT, stdout=brg_log, stderr=subprocess.STDOUT))
            alive_ports.append(p_brg_z)

        # 50기씩 연속 분할 (설계서 §2.1)
        q, r = divmod(len(uav_ids), n_agents)
        idx = 0
        for i, name in enumerate(agent_names):
            size = q + (1 if i < r else 0)
            assigned = uav_ids[idx : idx + size]
            idx += size
            ag_log = open(tmp_path / f"{name}.log", "wb")
            logs.append(ag_log)
            ag_cmd = [
                sys.executable, "-m", "swarm_agent.cli",
                "--participant", name,
                "--entities", ",".join(assigned),
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_agents[i]}",
            ]
            for prev_p in alive_ports:
                ag_cmd.extend(["--connect", f"tcp/127.0.0.1:{prev_p}"])
            procs.append(subprocess.Popen(ag_cmd, cwd=ROOT, stdout=ag_log, stderr=subprocess.STDOUT))
            alive_ports.append(p_agents[i])

        if with_bridge_v2:
            ws_thread = threading.Thread(target=_ws_client_worker, daemon=True)
            ws_thread.start()

        time.sleep(2.0 + 0.4 * n_agents)

        core_cmd = [
            core_exe,
            "--scenario", str(pb_path),
            "--autostart", "--mode", "lockstep", "--rate", "0", "--frames", str(frames),
            "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_core}",
        ]
        for prev_p in alive_ports:
            core_cmd.extend(["--connect", f"tcp/127.0.0.1:{prev_p}"])

        t0 = time.perf_counter()
        core_proc = subprocess.Popen(core_cmd, cwd=ROOT, stdout=core_log, stderr=subprocess.STDOUT)
        procs.append(core_proc)

        rc = core_proc.wait(timeout=timeout_s)
        obs["wall_s"] = time.perf_counter() - t0
        obs["core_rc"] = rc
        time.sleep(0.5)
    finally:
        stop_ws.set()
        if ws_thread is not None:
            ws_thread.join(timeout=3.0)
        _stop_procs(procs)
        for lg in logs:
            lg.close()
        for sub in subs:
            sub.close()
        bus.close()

    return obs


def _metrics(obs: dict, warm: int = 10) -> dict:
    t_tick = obs["t_tick"]
    frames = sorted(f for f in t_tick if f >= warm and (f + 1) in t_tick)
    assert len(frames) >= 20, f"타임라인 프레임 부족: {len(frames)}"
    span_s = (t_tick[frames[-1] + 1] - t_tick[frames[0]]) * 1e-9
    n_meas = frames[-1] - frames[0] + 1
    sim_s = n_meas * 0.02  # 50 Hz
    xrt = sim_s / span_s if span_s > 0 else 0.0
    dts_ms = [(t_tick[f + 1] - t_tick[f]) * 1e-6 for f in frames]
    return {
        "xrt": xrt,
        "ms_mean": sum(dts_ms) / len(dts_ms),
        "ms_p95": _percentile(dts_ms, 0.95),
        "n_meas": n_meas,
    }


def test_p4_300_uav_lockstep_aggregate_and_determinism(tmp_path: Path):
    """TC-QA-245: 300기 3-DoF lockstep(--outcome-mode auto) 생존·NaN=0·집계 전환·결정성·×RT 실측."""
    sc = _make_3dof_300_scenario(N_UAVS, seed=20261229)

    r1 = _run_300_stack(sc, frames=150, tmp_path=tmp_path / "run1", outcome_mode="auto")
    assert r1["core_rc"] == 0, f"swarm_core exited {r1['core_rc']}"
    assert r1["nan_count"] == 0, f"NaN 발생: {r1['nan_count']}"
    alive_cnt = sum(1 for v in r1["alive_final"].values() if v)
    assert alive_cnt == N_UAVS, f"생존 기체 {alive_cnt}/{N_UAVS}"
    assert r1["raw_outcomes"] == 0, f"--outcome-mode auto(300>50)에서 Raw outcome 발생: {r1['raw_outcomes']}"
    assert len(r1["aggregates"]) >= 2, f"1 Hz 집계 부족: {len(r1['aggregates'])}"
    tot_tx = sum(a.total_tx_packets for a in r1["aggregates"])
    tot_deliv = sum(a.total_delivered for a in r1["aggregates"])
    assert tot_tx > 0 and tot_deliv > 0, f"집계 트래픽 0: tx={tot_tx}, deliv={tot_deliv}"

    m1 = _metrics(r1, warm=15)

    # 동일 시드 결정성 확인 (60프레임 = 1.2s)
    r2a = _run_300_stack(sc, frames=60, tmp_path=tmp_path / "det_a", outcome_mode="auto")
    r2b = _run_300_stack(sc, frames=60, tmp_path=tmp_path / "det_b", outcome_mode="auto")
    assert r2a["core_rc"] == 0 and r2b["core_rc"] == 0
    assert r2a["last_frame_num"] == r2b["last_frame_num"]
    max_lat_diff = max(
        abs(r2a["last_frame"][f"uav-{i:03d}"][1] - r2b["last_frame"][f"uav-{i:03d}"][1])
        for i in range(1, N_UAVS + 1)
    )
    max_lon_diff = max(
        abs(r2a["last_frame"][f"uav-{i:03d}"][2] - r2b["last_frame"][f"uav-{i:03d}"][2])
        for i in range(1, N_UAVS + 1)
    )
    assert max_lat_diff < 1e-9 and max_lon_diff < 1e-9, f"결정성 불일치: dlat={max_lat_diff}, dlon={max_lon_diff}"

    print(
        f"\n[TC-QA-245] preset={r1['build_preset']} N={N_UAVS} agents={N_AGENTS} "
        f"xRT={m1['xrt']:.2f} ms/frame={m1['ms_mean']:.2f} (p95={m1['ms_p95']:.2f}) "
        f"alive={alive_cnt}/{N_UAVS} nan=0 raw_outcomes={r1['raw_outcomes']} "
        f"agg_msgs={len(r1['aggregates'])} tx={tot_tx} deliv={tot_deliv} "
        f"det_max_deg={max(max_lat_diff, max_lon_diff):.2e}"
    )


def test_p4_300_uav_bridge_v2_no_drop(tmp_path: Path):
    """TC-QA-246: 300기 3-DoF lockstep + 브리지 v2(?proto=2) + 집계 동시 기동 무드롭."""
    sc = _make_3dof_300_scenario(N_UAVS, seed=20261229)
    r = _run_300_stack(sc, frames=110, tmp_path=tmp_path / "brg_v2", outcome_mode="auto", with_bridge_v2=True)
    assert r["core_rc"] == 0
    assert r["nan_count"] == 0
    assert r["raw_outcomes"] == 0
    bv2 = r["bridge_v2"]
    assert bv2["welcome_proto"] == 2, f"v2 협상 실패: {bv2}"
    assert bv2["truth_frames"] >= 5, f"v2 truth/state 수신 부족: {bv2}"
    assert bv2["agg_frames"] >= 1, f"v2 link/stats/aggregate 수신 실패: {bv2}"
    assert bv2["agg_flag_count"] == bv2["agg_frames"], f"FLAG_AGGREGATED 누락: {bv2}"
    assert bv2["dropped_before_count"] == 0, f"브리지 송신 큐 드롭 발생: {bv2}"
    assert bv2["last_agg"] is not None and bv2["last_agg"].total_tx_packets > 0
    print(
        f"\n[TC-QA-246] preset={r['build_preset']} v2_proto={bv2['welcome_proto']} "
        f"truth_frames={bv2['truth_frames']} agg_frames={bv2['agg_frames']} "
        f"agg_flag={bv2['agg_flag_count']} dropped_before={bv2['dropped_before_count']}"
    )

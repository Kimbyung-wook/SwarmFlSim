"""TC-QA-241: REQ-PRF-002 대규모 6-DoF 군집(N=100/200/300) 실스택 lockstep 배속(>= 1.0xRT) 검증.

실제 프로세스(msvc-release swarm_core + swarm_datalink + swarm_agent×K, 50 Hz lockstep --rate 0)로
Aerosonde 6-DoF(dof6_pid / dof6_3loop 50:50 혼합, waypoint MA) N=100, 200, 300 규모에서
xRT, ms/frame, Core ms, Agent(max) ms, Datalink ms 병목 비중과 전원 생존·고도·비행 진행·NaN 0을 검증한다.
"""
from __future__ import annotations

import math
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from swarm.v1 import sim_pb2, truth_pb2
from swarm_api.bus import BusConfig, open_bus
from swarm_api.geo import offset_geo
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_K = int(os.environ.get("SWARM_PERF_AGENTS", "6"))


def _find_build_dir() -> Path | None:
    ext = ".exe" if os.name == "nt" else ""
    for name in ("msvc-release", "msvc-debug", "mingw-release", "mingw-debug", "linux-release", "linux-debug"):
        cand = ROOT / "build" / name
        if (cand / "core" / f"swarm_core{ext}").is_file() and (cand / "datalink" / f"swarm_datalink{ext}").is_file():
            return cand
    return None


def _free_ports(count: int) -> list[int]:
    socks = []
    ports = []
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
    got = []
    sub = b1.subscribe("qa/dof6_300_probe", lambda s: got.append(s.payload))
    try:
        deadline = time.monotonic() + 1.5
        while not got and time.monotonic() < deadline:
            b2.put("qa/dof6_300_probe", b"1", "text/plain")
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


def _make_dof6_perf_scenario(n_uavs: int, seed: int = 20261216) -> dict:
    """N대 Aerosonde 6-DoF(dof6_pid / dof6_3loop 50:50 혼합) 순항·항로 벤치마크 시나리오 생성."""
    origin_lat, origin_lon = 37.50, 128.45
    entities: list[dict] = [
        {
            "id": "gcs-01",
            "kind": "gcs",
            "side": "blue",
            "dynamics": "static",
            "initial": {"position": {"lat_deg": origin_lat, "lon_deg": origin_lon, "alt_m": 100.0}},
            "link_profile": "ideal",
        }
    ]
    tasks: list[dict] = []
    cols = 15
    for i in range(n_uavs):
        uid = f"uav-{i + 1:03d}"
        row, col = divmod(i, cols)
        n_m = row * 300.0
        e_m = (col - (cols - 1) / 2.0) * 300.0
        lat, lon = offset_geo(origin_lat, origin_lon, n_m, e_m)
        wp_lat, wp_lon = offset_geo(origin_lat, origin_lon, n_m + 3500.0, e_m + 400.0)
        fa = "dof6_pid" if i % 2 == 0 else "dof6_3loop"
        fa_params = (
            {"l1_dist_m": 100.0, "anti_windup": True}
            if fa == "dof6_pid"
            else {"guidance_law": "l1", "turn_mode": "bank", "anti_windup": True}
        )
        entities.append({
            "id": uid,
            "kind": "uav",
            "side": "blue",
            "dynamics": "dof6",
            "airframe": "aerosonde",
            "initial": {
                "position": {"lat_deg": float(lat), "lon_deg": float(lon), "alt_m": 1000.0},
                "velocity_ned_mps": {"x": 25.0, "y": 0.0, "z": 0.0},
            },
            "payloads": [{"id": "cam0", "type": "camera", "profile": "eo_wide"}],
            "autonomy": {
                "ma_plugin": "waypoint",
                "fa_plugin": fa,
                "ma_params": {"speed_mps": 25.0},
                "fa_params": fa_params,
            },
            "dynamics_params": {"act_bw_rps": 25.0, "engine_tau_s": 0.3},
            "link_profile": "ideal",
            "controlling_gcs": "gcs-01",
        })
        tasks.append({
            "task_id": f"d6-wp-{i + 1:03d}",
            "assignees": [uid],
            "move_to": {
                "destination": {"lat_deg": float(wp_lat), "lon_deg": float(wp_lon), "alt_m": 1000.0},
                "speed_mps": 25.0,
            },
        })

    return {
        "schema_version": "0.1",
        "name": f"qa-dof6-300-n{n_uavs}",
        "map": {
            "origin": {"lat_deg": origin_lat, "lon_deg": origin_lon, "alt_m": 0.0},
            "extent": {"south_deg": 37.1, "north_deg": 37.9, "west_deg": 128.0, "east_deg": 128.9},
        },
        "run": {"mode": "lockstep", "frame_hz": 50, "seed": seed, "rate": 10.0, "duration_s": 120.0},
        "entities": entities,
        "mission_plan": {"plan_id": f"plan-dof6-n{n_uavs}", "tasks": tasks},
    }


def _run_dof6_sharded_stack(
    scenario_dict: dict,
    frames: int,
    tmp_path: Path,
    *,
    n_agents: int = DEFAULT_K,
    timeout_s: int = 300,
) -> dict:
    """실제 swarm_core + swarm_datalink + swarm_agent×K를 50 Hz lockstep(--rate 0)으로 기동해 계측한다."""
    bd = _find_build_dir()
    if bd is None:
        pytest.skip("swarm_core / swarm_datalink 빌드가 없다")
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

    ports = _free_ports(3 + n_agents)
    p_obs = ports[0]
    p_dl = ports[1]
    p_agents = ports[2 : 2 + n_agents]
    p_core = ports[2 + n_agents]

    lock = threading.Lock()
    obs: dict = {
        "build_preset": bd.name,
        "n_agents": n_agents,
        "t_tick": {},
        "t_dl": {},
        "t_agents": {a: {} for a in agent_names},
        "nan_count": 0,
        "alt_bounds": {},
        "alive_final": {},
        "first_frame": {},
        "last_frame": {},
        "first_frame_num": None,
        "last_frame_num": -1,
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
                if e.id.startswith("uav-"):
                    ab = obs["alt_bounds"].get(e.id)
                    obs["alt_bounds"][e.id] = [p.alt_m, p.alt_m] if ab is None else [min(ab[0], p.alt_m), max(ab[1], p.alt_m)]
                snap[e.id] = (e.alive, float(p.lat_deg), float(p.lon_deg), float(p.alt_m))
            if obs["first_frame_num"] is None or fnum < obs["first_frame_num"]:
                obs["first_frame_num"] = fnum
                obs["first_frame"] = snap
            if fnum >= obs["last_frame_num"]:
                obs["last_frame_num"] = fnum
                obs["last_frame"] = snap
                obs["alive_final"] = {k: v[0] for k, v in snap.items()}

    subs = [
        bus.subscribe("sim/clock/tick", _on_tick),
        bus.subscribe("sim/clock/done/*", _on_done),
        bus.subscribe("truth/state", _on_truth),
    ]

    procs: list[subprocess.Popen] = []
    logs = []
    try:
        dl_log = open(tmp_path / "datalink.log", "wb")
        core_log = open(tmp_path / "core.log", "wb")
        logs.extend([dl_log, core_log])

        alive_ports = [p_obs]
        dl_cmd = [
            dl_exe, "--participant", "datalink-0", "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_dl}",
            "--connect", f"tcp/127.0.0.1:{p_obs}",
        ]
        dl_proc = subprocess.Popen(dl_cmd, cwd=ROOT, stdout=dl_log, stderr=subprocess.STDOUT)
        procs.append(dl_proc)
        alive_ports.append(p_dl)

        for i, name in enumerate(agent_names):
            ag_log = open(tmp_path / f"{name}.log", "wb")
            logs.append(ag_log)
            ag_cmd = [
                sys.executable, "-m", "swarm_agent.cli",
                "--participant", name,
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_agents[i]}",
            ]
            for prev_p in alive_ports:
                ag_cmd.extend(["--connect", f"tcp/127.0.0.1:{prev_p}"])
            if n_agents > 1:
                assigned = uav_ids[i::n_agents]
                ag_cmd.extend(["--entities", ",".join(assigned)])
            ag_proc = subprocess.Popen(ag_cmd, cwd=ROOT, stdout=ag_log, stderr=subprocess.STDOUT)
            procs.append(ag_proc)
            alive_ports.append(p_agents[i])

        time.sleep(2.0 + 0.45 * n_agents)

        core_cmd = [
            core_exe, "--scenario", str(pb_path),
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
        time.sleep(0.3)
    finally:
        _stop_procs(procs)
        for lg in logs:
            lg.close()
        for sub in subs:
            sub.close()
        bus.close()

    obs["core_log"] = (tmp_path / "core.log").read_text(encoding="utf-8", errors="replace")
    obs["dl_log"] = (tmp_path / "datalink.log").read_text(encoding="utf-8", errors="replace")
    return obs


def _analyze_timeline(obs: dict, warm: int, end_frame: int) -> dict:
    """lockstep 틱/완료 타임라인에서 배속·ms/frame·Core/Agent(max)/Datalink 병목 비율을 계산한다."""
    t_tick = obs["t_tick"]
    t_dl = obs["t_dl"]
    t_agents = obs["t_agents"]

    frames = sorted(f for f in t_tick if warm <= f < end_frame and (f + 1) in t_tick)
    assert len(frames) >= 100, f"타임라인 프레임 부족: {len(frames)}"

    span_s = (t_tick[frames[-1] + 1] - t_tick[frames[0]]) * 1e-9
    n_meas = frames[-1] - frames[0] + 1
    xrt = (n_meas / 50.0) / span_s if span_s > 0 else 0.0
    avg_total_ms = (span_s * 1000.0) / n_meas

    total_ms: list[float] = []
    core_ms_list: list[float] = []
    agent_ms_list: list[float] = []
    dl_ms_list: list[float] = []
    barrier_ms_list: list[float] = []

    for f in frames:
        tk0 = t_tick[f]
        tk1 = t_tick[f + 1]
        total_ms.append(max(0.0, (tk1 - tk0) * 1e-6))

        d_dl = t_dl.get(f)
        ag_done = [m.get(f) for m in t_agents.values()]
        if d_dl is None or any(x is None for x in ag_done):
            continue
        max_ag = max(ag_done)
        ag_ms = max(0.0, (max_ag - tk0) * 1e-6)
        dl_ms = max(0.0, (d_dl - tk0) * 1e-6)
        bar_ns = max(max_ag, d_dl)
        bar_ms = max(0.0, (bar_ns - tk0) * 1e-6)
        core_ms = max(0.0, (tk1 - bar_ns) * 1e-6)
        agent_ms_list.append(ag_ms)
        dl_ms_list.append(dl_ms)
        barrier_ms_list.append(bar_ms)
        core_ms_list.append(core_ms)

    avg_core = sum(core_ms_list) / len(core_ms_list) if core_ms_list else 0.0
    avg_agent = sum(agent_ms_list) / len(agent_ms_list) if agent_ms_list else 0.0
    avg_dl = sum(dl_ms_list) / len(dl_ms_list) if dl_ms_list else 0.0
    avg_bar = sum(barrier_ms_list) / len(barrier_ms_list) if barrier_ms_list else 0.0
    denom = avg_core + avg_bar if (avg_core + avg_bar) > 0 else 1.0

    return {
        "preset": obs["build_preset"],
        "n_agents": obs["n_agents"],
        "n_meas": n_meas,
        "xrt": xrt,
        "ms_per_frame": avg_total_ms,
        "p95_ms": _percentile(total_ms, 0.95),
        "core_ms": avg_core,
        "agent_ms": avg_agent,
        "dl_ms": avg_dl,
        "barrier_ms": avg_bar,
        "core_pct": 100.0 * avg_core / denom,
        "agent_pct": 100.0 * avg_agent / denom,
        "dl_pct": 100.0 * avg_dl / denom,
    }


@pytest.mark.parametrize("n_uavs", [100, 200, 300])
def test_tc_qa_241_dof6_300_perf(n_uavs: int, tmp_path: Path):
    """TC-QA-241: N=100/200/300 Aerosonde 6-DoF 50 Hz lockstep 배속 및 N=300 >= 1.0xRT 검증."""
    warm = 100
    meas = 500
    total_frames = warm + meas
    n_agents = DEFAULT_K

    sc = _make_dof6_perf_scenario(n_uavs)
    obs = _run_dof6_sharded_stack(
        sc,
        frames=total_frames,
        tmp_path=tmp_path / f"dof6_n{n_uavs}_k{n_agents}",
        n_agents=n_agents,
        timeout_s=300,
    )
    assert obs["core_rc"] == 0, obs["core_log"]
    assert obs["nan_count"] == 0, f"NaN 발생: {obs['nan_count']}"

    for i in range(n_uavs):
        uid = f"uav-{i + 1:03d}"
        assert obs["alive_final"].get(uid) is True, f"N={n_uavs}: {uid} crashed"
        lo, hi = obs["alt_bounds"][uid]
        assert lo > 600.0 and hi < 2000.0, f"N={n_uavs}: {uid} alt={[lo, hi]}"
        lat0 = obs["first_frame"][uid][1]
        lat1 = obs["last_frame"][uid][1]
        assert lat1 > lat0 + 0.001, f"N={n_uavs}: {uid} did not advance north ({lat0} -> {lat1})"

    m = _analyze_timeline(obs, warm=warm, end_frame=total_frames - 1)
    print(
        f"\n[TC-QA-241 6-DoF N={n_uavs} K={n_agents}] preset={m['preset']} | "
        f"speedup={m['xrt']:.2f}xRT | {m['ms_per_frame']:.2f} ms/frame (p95={m['p95_ms']:.2f}) | "
        f"Core={m['core_ms']:.2f} ms ({m['core_pct']:.1f}%) | "
        f"Agent(max)={m['agent_ms']:.2f} ms ({m['agent_pct']:.1f}%) | "
        f"Datalink={m['dl_ms']:.2f} ms ({m['dl_pct']:.1f}%)",
        flush=True,
    )

    if n_uavs == 300:
        min_xrt = 1.0
        if "debug" in m["preset"].lower():
            min_xrt *= 0.4
        assert m["xrt"] >= min_xrt, (
            f"N=300 6-DoF lockstep >= {min_xrt}xRT 미달: {m['xrt']:.2f}xRT "
            f"({m['ms_per_frame']:.2f} ms/frame, Core={m['core_ms']:.2f} ms, "
            f"Agent(max)={m['agent_ms']:.2f} ms, Datalink={m['dl_ms']:.2f} ms)"
        )

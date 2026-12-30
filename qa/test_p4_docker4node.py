"""TC-QA-245 / TC-QA-246 (Docker 4컨테이너): `distributed-4node` 300기 3-DoF lockstep 실증.

docker-compose.yml의 `distributed-4node` 프로필 4개 컨테이너를 자동 기동해 검증한다:
- dist-node1: swarm_core (300기 3-DoF lockstep --rate 0) + swarm_logger
- dist-node2: swarm_datalink (--outcome-mode auto) + swarm_bridge (WS v2)
- dist-node3: swarm_agent × 3 (uav-001..150, 프로세스당 50기)
- dist-node4: swarm_agent × 3 (uav-151..300, 프로세스당 50기)

호스트에서 dist-node2의 Bridge v2 WebSocket(`?proto=2`)으로 접속해
×RT, ms/frame(mean/p95), 300/300 생존, NaN=0, Raw link/outcome/**=0,
link/stats/aggregate(FLAG_AGGREGATED) 수신, DROPPED_BEFORE=0을 실측하고
종료 시 `docker compose --profile distributed-4node down`으로 깨끗이 정리한다.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from swarm.v1 import link_pb2, sim_pb2, truth_pb2
from swarm_api.geo import offset_geo
from swarm_bridge.frame import (
    FLAG_AGGREGATED,
    FLAG_DROPPED_BEFORE,
    decode_frame_v2,
)
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
N_UAVS = 300
FRAMES = 150  # 3.0 s @ 50 Hz -> 2~3개 1 Hz LinkStatsAggregate 창


def _docker_ready() -> tuple[bool, str]:
    try:
        r = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=8, check=False)
        if r.returncode != 0:
            return False, f"docker daemon unavailable: {r.stderr.strip()}"
        img = subprocess.run(
            ["docker", "run", "--rm", "swarmflsim:ubuntu26.04", "/app/build/linux-dds/datalink/swarm_datalink", "--help"],
            capture_output=True, text=True, timeout=20, check=False,
        )
        if img.returncode != 0 or "--outcome-mode" not in (img.stdout + img.stderr):
            return False, "swarmflsim:ubuntu26.04 image missing or outdated (--outcome-mode absent)"
        return True, r.stdout.strip()
    except Exception as exc:
        return False, str(exc)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    xs = sorted(values)
    idx = min(len(xs) - 1, max(0, int(math.ceil(p * len(xs))) - 1))
    return xs[idx]


def _make_3dof_300_pb(out_pb: Path, seed: int = 20261230) -> None:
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
    for i in range(N_UAVS):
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
            "task_id": f"p4d-wp-{i + 1:03d}",
            "assignees": [uid],
            "move_to": {
                "destination": {"lat_deg": float(wp_lat), "lon_deg": float(wp_lon), "alt_m": 500.0},
                "speed_mps": 20.0,
            },
        })

    sc_dict = {
        "schema_version": "0.1",
        "name": "qa-p4-docker-4node-300",
        "map": {
            "origin": {"lat_deg": origin_lat, "lon_deg": origin_lon, "alt_m": 0.0},
            "extent": {"south_deg": 37.1, "north_deg": 37.9, "west_deg": 128.0, "east_deg": 128.9},
        },
        "run": {"mode": "lockstep", "frame_hz": 50, "seed": seed, "rate": 10.0, "duration_s": 60.0},
        "entities": entities,
        "mission_plan": {"plan_id": "plan-p4-docker-300", "tasks": tasks},
    }
    sc_msg = to_proto(from_dict(sc_dict))
    sc_msg.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_msg.run.rate = 0.0
    del sc_msg.run.participants[:]
    sc_msg.run.participants.extend([
        "datalink-0",
        "agent-node3-0", "agent-node3-1", "agent-node3-2",
        "agent-node4-0", "agent-node4-1", "agent-node4-2",
    ])
    out_pb.parent.mkdir(parents=True, exist_ok=True)
    out_pb.write_bytes(sc_msg.SerializeToString())


def test_p4_docker_4node_300_uav_lockstep_and_bridge_v2():
    """TC-QA-245 / TC-QA-246 (Docker 4컨테이너): 300기 lockstep 실측 + 브리지 v2 무드롭."""
    ok, reason = _docker_ready()
    if not ok:
        pytest.skip(reason)

    pb_host = ROOT / "qa" / "out" / "p4_docker_4node_300.pb"
    _make_3dof_300_pb(pb_host)

    ws_port = _free_port()
    proj = f"swarmp4d{os.getpid()}"
    env = os.environ.copy()
    env.update({
        "SWARM_SCENARIO_PB": "/qa_out/p4_docker_4node_300.pb",
        "SWARM_RUN_MODE": "lockstep",
        "SWARM_RATE": "0",
        "SWARM_FRAMES": str(FRAMES),
        "SWARM_OUTCOME_MODE": "auto",
        "SWARM_L1_BUS": "zenoh",
        "SWARM_BRIDGE_PORT": str(ws_port),
    })

    base_cmd = ["docker", "compose", "-p", proj, "--profile", "distributed-4node"]
    obs: dict = {
        "welcome_proto": 0,
        "t_tick": {},
        "truth_frames": 0,
        "nan_count": 0,
        "alive_final": {},
        "last_frame_num": -1,
        "raw_outcomes": 0,
        "agg_frames": 0,
        "agg_flag_count": 0,
        "dropped_before_count": 0,
        "agg_tx": 0,
        "agg_deliv": 0,
        "error": None,
    }
    stop_ev = threading.Event()

    def _ws_observer():
        import websockets

        async def _run():
            uri = f"ws://127.0.0.1:{ws_port}/bus?proto=2"
            sub_map: dict[int, str] = {}
            topic_map: dict[int, str] = {}
            for _ in range(60):
                if stop_ev.is_set():
                    return
                try:
                    async with websockets.connect(uri, proxy=None, open_timeout=3) as ws:
                        await ws.send(json.dumps({"op": "hello", "client": "qa-p4-docker", "protocol": 2, "role": "observer"}))
                        welcome = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
                        obs["welcome_proto"] = int(welcome.get("protocol", 0))
                        await ws.send(json.dumps({"op": "sub", "id": 1, "key": "sim/clock/tick", "max_hz": 0}))
                        await ws.send(json.dumps({"op": "sub", "id": 2, "key": "truth/state", "max_hz": 10}))
                        await ws.send(json.dumps({"op": "sub", "id": 3, "key": "link/stats/aggregate", "max_hz": 0}))
                        await ws.send(json.dumps({"op": "sub", "id": 4, "key": "link/outcome/**", "max_hz": 0}))
                        while not stop_ev.is_set():
                            try:
                                msg = await asyncio.wait_for(ws.recv(), timeout=0.3)
                            except asyncio.TimeoutError:
                                continue
                            if isinstance(msg, str):
                                ctrl = json.loads(msg)
                                if ctrl.get("op") == "sub_ack":
                                    sub_map[int(ctrl["sub_id"])] = str(ctrl["key"])
                                elif ctrl.get("op") == "topic_def":
                                    topic_map[int(ctrl["topic_id"])] = str(ctrl["key"])
                            else:
                                now_ns = time.perf_counter_ns()
                                vf = decode_frame_v2(msg)
                                if vf.flags & FLAG_DROPPED_BEFORE:
                                    obs["dropped_before_count"] += 1
                                k = vf.key or (topic_map.get(vf.topic_id, "") if vf.topic_id else sub_map.get(vf.sub_id, ""))
                                if k == "sim/clock/tick":
                                    tk = sim_pb2.ClockTick.FromString(vf.payload)
                                    obs["t_tick"][tk.frame] = now_ns
                                elif k == "truth/state":
                                    obs["truth_frames"] += 1
                                    tf = truth_pb2.TruthFrame.FromString(vf.payload)
                                    fnum = tf.header.frame
                                    alive = {}
                                    for e in tf.entities:
                                        p = e.kinematics.position
                                        v = e.kinematics.velocity_ned_mps
                                        if not all(math.isfinite(x) for x in (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y, v.z)):
                                            obs["nan_count"] += 1
                                        if e.id.startswith("uav-"):
                                            alive[e.id] = bool(e.alive)
                                    if fnum >= obs["last_frame_num"]:
                                        obs["last_frame_num"] = fnum
                                        obs["alive_final"] = alive
                                elif k == "link/stats/aggregate":
                                    obs["agg_frames"] += 1
                                    if vf.flags & FLAG_AGGREGATED:
                                        obs["agg_flag_count"] += 1
                                    ag = link_pb2.LinkStatsAggregate.FromString(vf.payload)
                                    obs["agg_tx"] += int(ag.total_tx_packets)
                                    obs["agg_deliv"] += int(ag.total_delivered)
                                elif k.startswith("link/outcome/"):
                                    obs["raw_outcomes"] += 1
                        return
                except Exception as exc:
                    obs["error"] = str(exc)
                    await asyncio.sleep(0.5)

        asyncio.run(_run())

    ws_thread = threading.Thread(target=_ws_observer, daemon=True)
    node1_rc = -1
    node1_logs = ""
    try:
        up_r = subprocess.run(
            [*base_cmd, "up", "-d", "dist-node1", "dist-node2", "dist-node3", "dist-node4"],
            cwd=ROOT, env=env, capture_output=True, text=True, check=False,
        )
        assert up_r.returncode == 0, f"docker compose up failed:\nSTDOUT:\n{up_r.stdout}\nSTDERR:\n{up_r.stderr}"
        ws_thread.start()

        # dist-node1 (swarm_core --frames 150) 종료 대기
        cid = subprocess.check_output([*base_cmd, "ps", "-q", "dist-node1"], cwd=ROOT, env=env, text=True).strip()
        assert cid, "dist-node1 container not started"
        wait_r = subprocess.run(["docker", "wait", cid], capture_output=True, text=True, timeout=240, check=False)
        node1_rc = int(wait_r.stdout.strip() or "-1")
        time.sleep(0.8)
        node1_logs = subprocess.run([*base_cmd, "logs", "dist-node1"], cwd=ROOT, env=env, capture_output=True, text=True, check=False).stdout
    finally:
        stop_ev.set()
        if ws_thread.is_alive():
            ws_thread.join(timeout=4.0)
        subprocess.run([*base_cmd, "down", "-v", "--remove-orphans"], cwd=ROOT, env=env, capture_output=True, text=True, check=False)
        if pb_host.exists():
            pb_host.unlink(missing_ok=True)

    assert node1_rc == 0, f"dist-node1 exited {node1_rc}\n{node1_logs[-2000:]}"
    assert obs["welcome_proto"] == 2, f"Bridge v2 negotiation failed: {obs}"
    assert obs["nan_count"] == 0, f"NaN detected: {obs['nan_count']}"
    alive_cnt = sum(1 for v in obs["alive_final"].values() if v)
    assert alive_cnt == N_UAVS, f"Alive UAVs {alive_cnt}/{N_UAVS}"
    assert obs["raw_outcomes"] == 0, f"Raw link/outcome leaked under --outcome-mode auto: {obs['raw_outcomes']}"
    assert obs["agg_frames"] >= 2, f"Insufficient LinkStatsAggregate frames: {obs['agg_frames']}"
    assert obs["agg_flag_count"] == obs["agg_frames"], f"FLAG_AGGREGATED mismatch: {obs}"
    assert obs["agg_tx"] > 0 and obs["agg_deliv"] > 0, f"Zero aggregate traffic: {obs}"
    assert obs["dropped_before_count"] == 0, f"Bridge drops occurred: {obs['dropped_before_count']}"

    t_tick = obs["t_tick"]
    frames = sorted(f for f in t_tick if f >= 15 and (f + 1) in t_tick)
    assert len(frames) >= 50, f"Insufficient tick samples via bridge: {len(frames)}"
    span_s = (t_tick[frames[-1] + 1] - t_tick[frames[0]]) * 1e-9
    n_meas = frames[-1] - frames[0] + 1
    xrt = (n_meas * 0.02) / span_s if span_s > 0 else 0.0
    dts_ms = [(t_tick[f + 1] - t_tick[f]) * 1e-6 for f in frames]
    ms_mean = sum(dts_ms) / len(dts_ms)
    ms_p95 = _percentile(dts_ms, 0.95)

    print(
        f"\n[TC-QA-245/246 DOCKER-4NODE] containers=4 N={N_UAVS} agents=6 "
        f"xRT={xrt:.2f} ms/frame={ms_mean:.2f} (p95={ms_p95:.2f}) "
        f"alive={alive_cnt}/{N_UAVS} nan=0 raw_outcomes={obs['raw_outcomes']} "
        f"agg_frames={obs['agg_frames']} agg_flag={obs['agg_flag_count']} "
        f"tx={obs['agg_tx']} deliv={obs['agg_deliv']} "
        f"v2_proto={obs['welcome_proto']} dropped_before={obs['dropped_before_count']}"
    )

"""TC-QA-229: Aerosonde 6-DoF 군집·무장 실스택 통합 검증 및 다기체 6-DoF lockstep 성능 계측 (DEC-126, DEC-134).

실제 프로세스(msvc-release swarm_core + swarm_datalink + swarm_agent, lockstep --rate 0)로 다음을 검증한다:
1) `dof6_swarm_strike_demo.json` 실스택 통합 검증:
   - Aerosonde 6-DoF 4기(`dof6_pid` 편대 2기 + `dof6_3loop` 2기) 안정 비행(추락·NaN 0, 고도·속도 유지)
   - `KinematicState.acceleration_ned_mps2` 발행 확인 (`DEC-134`)
   - AGM/AAM 무장 발사·탄착/파괴 및 `StoreLoadout` 잔량 감소
   - 동일 시드 lockstep 2회 반복 결정성 확인
2) 다기체 6-DoF lockstep 최대 배속·성능 프로파일링 (`N=10`, `N=20`):
   - 프레임별 `sim/clock/tick` ↔ `sim/clock/done/{datalink-0,agent-0}` 타임라인으로
     실측 배속(xRT), 평균 ms/frame, Core/Agent/Datalink 병목 비율 측정 및 회귀 하한선 검증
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

import pytest

from swarm.v1 import c2_pb2, link_pb2, ms_pb2, sim_pb2, truth_pb2, vi_pb2
from swarm_api.bus import BusConfig, open_bus
from swarm_api.geo import offset_geo
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
DEMO_PATH = ROOT / "scenario" / "examples" / "dof6_swarm_strike_demo.json"


def _find_build_dir() -> Path | None:
    ext = ".exe" if os.name == "nt" else ""
    for name in ("msvc-release", "msvc-debug", "mingw-release", "mingw-debug", "linux-release", "linux-debug"):
        cand = ROOT / "build" / name
        if (cand / "core" / f"swarm_core{ext}").is_file() and (cand / "datalink" / f"swarm_datalink{ext}").is_file():
            return cand
    return None


def _free_port_block() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        base = s.getsockname()[1]
    return base if base < 60000 else 48200


def _stop_procs(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                p.kill()
    for p in procs:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def _zenoh_loopback_ok() -> bool:
    base = _free_port_block()
    try:
        b1 = open_bus(BusConfig(backend="zenoh", listen=[f"tcp/127.0.0.1:{base}"], multicast_scouting=False))
        b2 = open_bus(BusConfig(
            backend="zenoh",
            listen=[f"tcp/127.0.0.1:{base + 1}"],
            connect=[f"tcp/127.0.0.1:{base}"],
            multicast_scouting=False,
        ))
    except Exception:
        return False
    got = []
    sub = b1.subscribe("qa/dof6_probe", lambda s: got.append(s.payload))
    try:
        deadline = time.monotonic() + 1.5
        while not got and time.monotonic() < deadline:
            b2.put("qa/dof6_probe", b"1", "text/plain")
            time.sleep(0.1)
        return bool(got)
    finally:
        sub.close()
        b2.close()
        b1.close()


def _run_dof6_stack(
    scenario_dict: dict,
    frames: int,
    tmp_path: Path,
    *,
    measure_timeline: bool = False,
    subscribe_nav_batch: bool = True,
    timeout_s: int = 180,
) -> dict:
    """실제 swarm_core + swarm_datalink + swarm_agent를 lockstep(--rate 0)으로 기동해 관측·계측한다."""
    bd = _find_build_dir()
    if bd is None:
        pytest.skip("swarm_core / swarm_datalink 빌드가 없다")
    if not _zenoh_loopback_ok():
        pytest.skip("로컬 TCP Zenoh 루프백이 차단된 환경")

    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")

    sc_msg = to_proto(from_dict(scenario_dict))
    sc_msg.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_msg.run.rate = 0.0
    del sc_msg.run.participants[:]
    sc_msg.run.participants.extend(["datalink-0", "agent-0"])
    tmp_path.mkdir(parents=True, exist_ok=True)
    pb_path = tmp_path / "scenario.pb"
    pb_path.write_bytes(sc_msg.SerializeToString())

    base = _free_port_block()
    p_obs, p_dl, p_ag, p_core = base, base + 1, base + 2, base + 3

    lock = threading.Lock()
    obs: dict = {
        "build_preset": bd.name,
        "launches": [],
        "impacts": [],
        "kills": [],
        "loadouts": {},
        "task_status": [],
        "nan_count": 0,
        "alt_bounds": {},       # eid -> [min_alt, max_alt]
        "speed_bounds": {},     # eid -> [min_spd, max_spd]
        "alive_final": {},      # eid -> bool
        "last_frame": {},       # eid -> (alive, lat, lon, alt)
        "last_frame_num": -1,
        "acc_samples": 0,
        "acc_nonzero": 0,
        "t_tick": {},           # frame -> monotonic_ns
        "t_dl": {},             # frame -> monotonic_ns
        "t_agent": {},          # frame -> monotonic_ns
    }

    bus = open_bus(BusConfig(
        backend="zenoh",
        listen=[f"tcp/127.0.0.1:{p_obs}"],
        connect=[],
        multicast_scouting=False,
    ))

    def _on_truth(s):
        tf = truth_pb2.TruthFrame.FromString(s.payload)
        fnum = tf.header.frame
        with lock:
            snap = {}
            for e in tf.entities:
                p = e.kinematics.position
                v = e.kinematics.velocity_ned_mps
                vals = (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y, v.z)
                if not all(math.isfinite(x) for x in vals):
                    obs["nan_count"] += 1
                    continue
                if e.id.startswith("uav-"):
                    spd = math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z)
                    ab = obs["alt_bounds"].get(e.id)
                    obs["alt_bounds"][e.id] = [p.alt_m, p.alt_m] if ab is None else [min(ab[0], p.alt_m), max(ab[1], p.alt_m)]
                    sb = obs["speed_bounds"].get(e.id)
                    obs["speed_bounds"][e.id] = [spd, spd] if sb is None else [min(sb[0], spd), max(sb[1], spd)]
                if e.kinematics.HasField("acceleration_ned_mps2"):
                    a = e.kinematics.acceleration_ned_mps2
                    if all(math.isfinite(x) for x in (a.x, a.y, a.z)):
                        obs["acc_samples"] += 1
                        if abs(a.x) + abs(a.y) + abs(a.z) > 1e-6:
                            obs["acc_nonzero"] += 1
                snap[e.id] = (e.alive, round(p.lat_deg, 8), round(p.lon_deg, 8), round(p.alt_m, 5))
            if fnum >= obs["last_frame_num"]:
                obs["last_frame_num"] = fnum
                obs["last_frame"] = snap
                obs["alive_final"] = {k: v[0] for k, v in snap.items()}

    def _on_nav_batch(s):
        nb = vi_pb2.NavigationBatch.FromString(s.payload)
        with lock:
            for rep in nb.reports:
                if rep.kinematics.HasField("acceleration_ned_mps2"):
                    a = rep.kinematics.acceleration_ned_mps2
                    if all(math.isfinite(x) for x in (a.x, a.y, a.z)):
                        obs["acc_samples"] += 1
                        if abs(a.x) + abs(a.y) + abs(a.z) > 1e-6:
                            obs["acc_nonzero"] += 1

    def _on_event(s):
        ev = truth_pb2.TruthEvent.FromString(s.payload)
        which = ev.WhichOneof("event")
        fnum = ev.header.frame
        with lock:
            if which == "launch":
                v = ev.launch
                obs["launches"].append((fnum, v.shooter, v.weapon_entity, v.target_id))
            elif which == "impact":
                v = ev.impact
                obs["impacts"].append((fnum, v.weapon_entity, tuple(v.killed)))
            elif which == "kill":
                v = ev.kill
                obs["kills"].append((fnum, v.entity_id, v.cause))

    def _on_loadout(s):
        env = link_pb2.LinkEnvelope.FromString(s.payload)
        lo = ms_pb2.StoreLoadout.FromString(env.payload)
        counts = {st.id: st.count for st in lo.stores if st.type in ("aam_short", "agm_short", "fpv")}
        with lock:
            obs["loadouts"].setdefault(env.header.source, []).append(counts)

    def _on_task_status(s):
        env = link_pb2.LinkEnvelope.FromString(s.payload)
        st = c2_pb2.TaskStatus.FromString(env.payload)
        with lock:
            obs["task_status"].append((env.header.source, st.task_id, st.state))

    def _on_tick(s):
        now = time.perf_counter_ns()
        tk = sim_pb2.ClockTick.FromString(s.payload)
        with lock:
            obs["t_tick"][tk.frame] = now

    def _on_done_dl(s):
        now = time.perf_counter_ns()
        fd = sim_pb2.FrameDone.FromString(s.payload)
        with lock:
            obs["t_dl"][fd.frame] = now

    def _on_done_agent(s):
        now = time.perf_counter_ns()
        fd = sim_pb2.FrameDone.FromString(s.payload)
        with lock:
            obs["t_agent"][fd.frame] = now

    subs = [
        bus.subscribe("truth/state", _on_truth),
        bus.subscribe("truth/event/**", _on_event),
        bus.subscribe("swarm/gcs-01/rx/ms/StoreLoadout", _on_loadout),
        bus.subscribe("swarm/gcs-01/rx/c2/TaskStatus", _on_task_status),
    ]
    if subscribe_nav_batch:
        subs.append(bus.subscribe("onboard_batch/NavigationBatch", _on_nav_batch))
    if measure_timeline:
        subs.extend([
            bus.subscribe("sim/clock/tick", _on_tick),
            bus.subscribe("sim/clock/done/datalink-0", _on_done_dl),
            bus.subscribe("sim/clock/done/agent-0", _on_done_agent),
        ])

    procs: list[subprocess.Popen] = []
    logs = []
    try:
        dl_log = open(tmp_path / "datalink.log", "wb")
        ag_log = open(tmp_path / "agent.log", "wb")
        core_log = open(tmp_path / "core.log", "wb")
        logs = [dl_log, ag_log, core_log]

        dl_cmd = [
            dl_exe, "--participant", "datalink-0", "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_dl}",
            "--connect", f"tcp/127.0.0.1:{p_obs}",
        ]
        procs.append(subprocess.Popen(dl_cmd, cwd=ROOT, stdout=dl_log, stderr=subprocess.STDOUT))

        ag_cmd = [
            sys.executable, "-m", "swarm_agent.cli", "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_ag}",
            "--connect", f"tcp/127.0.0.1:{p_obs}",
            "--connect", f"tcp/127.0.0.1:{p_dl}",
        ]
        procs.append(subprocess.Popen(ag_cmd, cwd=ROOT, stdout=ag_log, stderr=subprocess.STDOUT))

        time.sleep(1.5)

        t0 = time.perf_counter()
        core_cmd = [
            core_exe, "--scenario", str(pb_path),
            "--autostart", "--mode", "lockstep", "--rate", "0", "--frames", str(frames),
            "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_core}",
            "--connect", f"tcp/127.0.0.1:{p_obs}",
            "--connect", f"tcp/127.0.0.1:{p_dl}",
            "--connect", f"tcp/127.0.0.1:{p_ag}",
        ]
        core_proc = subprocess.Popen(core_cmd, cwd=ROOT, stdout=core_log, stderr=subprocess.STDOUT)
        procs.append(core_proc)

        rc = core_proc.wait(timeout=timeout_s)
        obs["wall_s"] = time.perf_counter() - t0
        time.sleep(0.3)
        obs["core_rc"] = rc
        obs["core_log"] = (tmp_path / "core.log").read_text(encoding="utf-8", errors="replace")
        obs["dl_log"] = (tmp_path / "datalink.log").read_text(encoding="utf-8", errors="replace")
        obs["ag_log"] = (tmp_path / "agent.log").read_text(encoding="utf-8", errors="replace")
        return obs
    finally:
        _stop_procs(procs)
        for lg in logs:
            lg.close()
        for sub in subs:
            sub.close()
        bus.close()


def _make_dof6_perf_scenario(n_uavs: int, seed: int = 20261209) -> dict:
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
    for i in range(n_uavs):
        uid = f"uav-{i + 1:03d}"
        row, col = divmod(i, 5)
        n_m = row * 300.0
        e_m = (col - 2) * 300.0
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
            "payloads": [
                {"id": "cam0", "type": "camera", "profile": "eo_wide"},
            ],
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
            "task_id": f"perf-wp-{i + 1:03d}",
            "assignees": [uid],
            "move_to": {
                "destination": {"lat_deg": float(wp_lat), "lon_deg": float(wp_lon), "alt_m": 1000.0},
                "speed_mps": 25.0,
            },
        })

    return {
        "schema_version": "0.1",
        "name": f"qa-dof6-perf-{n_uavs}",
        "map": {
            "origin": {"lat_deg": origin_lat, "lon_deg": origin_lon, "alt_m": 0.0},
            "extent": {"south_deg": 37.2, "north_deg": 37.8, "west_deg": 128.1, "east_deg": 128.8},
        },
        "run": {"mode": "lockstep", "frame_hz": 50, "seed": seed, "rate": 10.0, "duration_s": 120.0},
        "entities": entities,
        "mission_plan": {"plan_id": f"plan-dof6-perf-{n_uavs}", "tasks": tasks},
    }


def _analyze_timeline(obs: dict, warm: int, end_frame: int) -> dict:
    """lockstep 틱/완료 타임라인에서 배속·ms/frame·Core/Agent/Datalink 병목 비율을 계산한다."""
    t_tick = obs["t_tick"]
    t_dl = obs["t_dl"]
    t_ag = obs["t_agent"]

    frames = sorted(f for f in t_tick if warm <= f < end_frame and (f + 1) in t_tick)
    assert len(frames) >= 100, f"타임라인 프레임 부족: {len(frames)}"

    span_s = (t_tick[frames[-1] + 1] - t_tick[frames[0]]) * 1e-9
    n_meas = frames[-1] - frames[0] + 1
    sim_s = n_meas / 50.0
    xrt = sim_s / span_s if span_s > 0 else 0.0
    avg_total_ms = (span_s * 1000.0) / n_meas

    core_ms_list: list[float] = []
    agent_ms_list: list[float] = []
    dl_ms_list: list[float] = []
    barrier_ms_list: list[float] = []
    for f in frames:
        tk0 = t_tick[f]
        tk1 = t_tick[f + 1]
        d_ag = t_ag.get(f)
        d_dl = t_dl.get(f)
        if d_ag is None or d_dl is None:
            continue
        ag_ms = max(0.0, (d_ag - tk0) * 1e-6)
        dl_ms = max(0.0, (d_dl - tk0) * 1e-6)
        bar_ns = max(d_ag, d_dl)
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
        "n_meas": n_meas,
        "span_s": span_s,
        "xrt": xrt,
        "ms_per_frame": avg_total_ms,
        "core_ms": avg_core,
        "agent_ms": avg_agent,
        "dl_ms": avg_dl,
        "barrier_ms": avg_bar,
        "core_pct": 100.0 * avg_core / denom,
        "agent_pct": 100.0 * avg_agent / denom,
    }


def test_tc_qa_229_part1_dof6_swarm_strike_e2e_and_determinism(tmp_path: Path):
    """TC-QA-229 (1/2): dof6_swarm_strike_demo.json 실스택 6-DoF 안정 비행·acceleration_ned·무장 교전·lockstep 결정성."""
    demo = json.loads(DEMO_PATH.read_text(encoding="utf-8"))
    frames = 2200  # 44 s sim time
    r1 = _run_dof6_stack(demo, frames=frames, tmp_path=tmp_path / "run1")
    r2 = _run_dof6_stack(demo, frames=frames, tmp_path=tmp_path / "run2")

    assert r1["core_rc"] == 0, r1["core_log"]
    assert r2["core_rc"] == 0, r2["core_log"]
    assert r1["nan_count"] == 0 and r2["nan_count"] == 0

    # 1) 4기 Aerosonde 6-DoF 전원 생존 + 안정 고도/속도 유지
    for uid in ("uav-d6-01", "uav-d6-02", "uav-d6-03", "uav-d6-04"):
        assert r1["alive_final"].get(uid) is True, f"{uid} crashed: {r1['alive_final']}"
        min_alt, max_alt = r1["alt_bounds"][uid]
        min_spd, max_spd = r1["speed_bounds"][uid]
        assert min_alt > 600.0 and max_alt < 2500.0, f"{uid} alt out of bounds: {r1['alt_bounds'][uid]}"
        assert min_spd > 12.0 and max_spd < 45.0, f"{uid} speed out of bounds: {r1['speed_bounds'][uid]}"

    # 2) DEC-134: acceleration_ned_mps2 발행 검증
    assert r1["acc_samples"] > 100 and r1["acc_nonzero"] > 100, (r1["acc_samples"], r1["acc_nonzero"])

    # 3) 무장 발사·탄착/파괴 및 StoreLoadout 잔량 감소
    assert len(r1["launches"]) >= 2, f"expected >=2 launches (AGM+AAM), got {r1['launches']}"
    launched_shooters = {sh for _, sh, _, _ in r1["launches"]}
    assert {"uav-d6-01", "uav-d6-03"} <= launched_shooters, launched_shooters
    killed = {eid for _, eid, _ in r1["kills"]}
    assert {"tgt-001", "air-001"} <= killed, f"kills={r1['kills']}"
    for uid in ("uav-d6-01", "uav-d6-03"):
        hist = [h.get("sta1") for h in r1["loadouts"].get(uid, []) if "sta1" in h]
        assert 2 in hist and 1 in hist, f"{uid} loadout history={hist}"

    # 4) 동일 시드 lockstep 결정성
    assert r1["launches"] == r2["launches"]
    assert r1["impacts"] == r2["impacts"]
    assert r1["kills"] == r2["kills"]
    assert r1["last_frame"] == r2["last_frame"]
    print(
        f"\n[TC-QA-229 Part1] preset={r1['build_preset']} frames={frames} wall={r1['wall_s']:.2f}s "
        f"launches={len(r1['launches'])} kills={sorted(killed)} acc_nonzero={r1['acc_nonzero']} det=EXACT"
    )


@pytest.mark.parametrize("n_uavs", [10, 20])
def test_tc_qa_229_part2_dof6_multi_aircraft_perf(n_uavs: int, tmp_path: Path):
    """TC-QA-229 (2/2): N=10 / N=20 Aerosonde 6-DoF 실스택 lockstep 배속 및 Core/Agent 병목 계측."""
    warm = 100
    meas = 600
    total_frames = warm + meas
    sc = _make_dof6_perf_scenario(n_uavs)
    obs = _run_dof6_stack(
        sc,
        frames=total_frames,
        tmp_path=tmp_path / f"perf_n{n_uavs}",
        measure_timeline=True,
        subscribe_nav_batch=False,
        timeout_s=180,
    )
    assert obs["core_rc"] == 0, obs["core_log"]
    assert obs["nan_count"] == 0

    for i in range(n_uavs):
        uid = f"uav-{i + 1:03d}"
        assert obs["alive_final"].get(uid) is True, f"{uid} crashed"
        min_alt, max_alt = obs["alt_bounds"][uid]
        assert min_alt > 600.0 and max_alt < 2000.0, f"{uid} alt={obs['alt_bounds'][uid]}"

    m = _analyze_timeline(obs, warm=warm, end_frame=total_frames - 1)
    print(
        f"\n[TC-QA-229 Perf N={n_uavs}] preset={m['preset']} | "
        f"speedup={m['xrt']:.2f}xRT | {m['ms_per_frame']:.2f} ms/frame | "
        f"Core={m['core_ms']:.2f} ms ({m['core_pct']:.1f}%) | "
        f"Agent={m['agent_ms']:.2f} ms ({m['agent_pct']:.1f}%) | "
        f"Datalink={m['dl_ms']:.2f} ms"
    )

    # 합리적 회귀 하한선: msvc-release 기준 N=10 >= 1.5xRT, N=20 >= 0.8xRT (debug 빌드 시 완화)
    min_xrt = 1.5 if n_uavs == 10 else 0.8
    if "debug" in m["preset"].lower():
        min_xrt *= 0.4
    assert m["xrt"] >= min_xrt, f"N={n_uavs} 6-DoF lockstep 배속 미달: {m['xrt']:.2f}xRT < {min_xrt}xRT ({m})"

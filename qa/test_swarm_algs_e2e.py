"""TC-QA-244: 2단계 본 프로젝트 편입 군집 알고리즘 실스택 E2E 검증 (cbba_strike · hybrid_flocking · acs_flocking).

실제 프로세스(swarm_core + swarm_datalink + swarm-agent, lockstep --rate 0)로 다음 4종을 검증한다:
1. `test_tc_qa_244_cbba_strike_full_stack`:
   3-DoF 4기 `cbba_strike` + 표적 4개 분산 경매·표적 분담·중복 교전 없음·전원 생존.
2. `test_tc_qa_244_hybrid_flocking_ca_trio_3dof`:
   3-DoF 대향 교차에서 `ca_mode ∈ ("orca", "apf", "cbf")` 각각 충돌 0건 및 군집 정렬 검증.
3. `test_tc_qa_244_hybrid_acs_6dof_racetrack_and_orbit`:
   6-DoF Aerosonde(`dof6_pid`)에서 `acs_flocking` (`mahalanobis=True`) 원형·레이스트랙 VFG 비행,
   전원 생존, NaN=0, 충돌 0건 검증.
4. `test_tc_qa_244_lockstep_determinism`:
   `swarm_cbba_hybrid_demo.json` 동일 시드 2회 실스택 `truth/state` 최종 상태 바이트·위치 100% 일치 검증.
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

DEMO_PATH = ROOT / "simulator" / "scenario" / "examples" / "swarm_cbba_hybrid_demo.json"
M_PER_DEG_LAT = 111_320.0
COLLISION_RADIUS_M = 12.0


def _find_build_dir() -> Path | None:
    load_swarm_env(ROOT)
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
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(p.pid)],
                    capture_output=True,
                    check=False,
                )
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
    sub = b1.subscribe("qa/swarm_algs_probe", lambda s: got.append(s.payload))
    try:
        deadline = time.monotonic() + 1.5
        while not got and time.monotonic() < deadline:
            b2.put("qa/swarm_algs_probe", b"1", "text/plain")
            time.sleep(0.1)
        return bool(got)
    finally:
        sub.close()
        b2.close()
        b1.close()


def _dist3_m(p1: tuple[float, float, float], p2: tuple[float, float, float]) -> float:
    lat0 = math.radians(0.5 * (p1[0] + p2[0]))
    dn = (p2[0] - p1[0]) * M_PER_DEG_LAT
    de = (p2[1] - p1[1]) * M_PER_DEG_LAT * math.cos(lat0)
    du = p2[2] - p1[2]
    return math.sqrt(dn * dn + de * de + du * du)


def _run_stack(
    scenario_dict: dict[str, Any],
    frames: int,
    tmp_path: Path,
    *,
    timeout_s: int = 180,
) -> dict[str, Any]:
    """실제 swarm_core + swarm_datalink + swarm_agent를 lockstep(--rate 0)으로 기동해 관측한다."""
    bd = _find_build_dir()
    if bd is None:
        pytest.skip("swarm_core / swarm_datalink 빌드가 없습니다 (SWARM_BUILD_DIR 또는 build/msvc-release 확인)")
    if not _zenoh_loopback_ok():
        pytest.skip("로컬 TCP Zenoh 루프백이 차단된 환경")

    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")
    env = _cpp_env()

    sc_msg = to_proto(from_dict(scenario_dict))
    sc_msg.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_msg.run.rate = 0.0
    del sc_msg.run.participants[:]
    sc_msg.run.participants.extend(["datalink-0", "agent-0"])
    tmp_path.mkdir(parents=True, exist_ok=True)
    pb_path = tmp_path / "scenario.pb"
    pb_path.write_bytes(sc_msg.SerializeToString())

    p_obs, p_dl, p_ag, p_core = _free_ports(4)
    lock = threading.Lock()
    obs: dict[str, Any] = {
        "nan_count": 0,
        "min_sep_m": math.inf,
        "collisions": 0,
        "launches": [],        # (frame, shooter, weapon, target_id)
        "kills": [],           # (frame, entity_id, cause)
        "alive_final": {},     # eid -> bool
        "alt_bounds": {},      # eid -> [min, max]
        "speed_bounds": {},    # eid -> [min, max]
        "final_vel": {},       # eid -> (vx, vy, vz)
        "last_frame": {},      # eid -> (alive, lat, lon, alt)
        "last_frame_bytes": b"",
        "last_frame_num": -1,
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
            uav_pos: list[tuple[str, tuple[float, float, float]]] = []
            snap: dict[str, tuple[bool, float, float, float]] = {}
            vels: dict[str, tuple[float, float, float]] = {}
            for e in tf.entities:
                p = e.kinematics.position
                v = e.kinematics.velocity_ned_mps
                vals = (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y, v.z)
                if not all(math.isfinite(x) for x in vals):
                    obs["nan_count"] += 1
                    continue
                snap[e.id] = (e.alive, round(p.lat_deg, 8), round(p.lon_deg, 8), round(p.alt_m, 5))
                if e.id.startswith("uav-") and e.alive:
                    uav_pos.append((e.id, (p.lat_deg, p.lon_deg, p.alt_m)))
                    spd = math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z)
                    ab = obs["alt_bounds"].get(e.id)
                    obs["alt_bounds"][e.id] = [p.alt_m, p.alt_m] if ab is None else [min(ab[0], p.alt_m), max(ab[1], p.alt_m)]
                    sb = obs["speed_bounds"].get(e.id)
                    obs["speed_bounds"][e.id] = [spd, spd] if sb is None else [min(sb[0], spd), max(sb[1], spd)]
                    vels[e.id] = (v.x, v.y, v.z)

            for i in range(len(uav_pos)):
                for j in range(i + 1, len(uav_pos)):
                    d = _dist3_m(uav_pos[i][1], uav_pos[j][1])
                    if d < obs["min_sep_m"]:
                        obs["min_sep_m"] = d
                    if d < COLLISION_RADIUS_M:
                        obs["collisions"] += 1

            if fnum >= obs["last_frame_num"]:
                obs["last_frame_num"] = fnum
                obs["last_frame"] = snap
                obs["alive_final"] = {k: v[0] for k, v in snap.items()}
                obs["final_vel"] = vels
                obs["last_frame_bytes"] = bytes(s.payload)

    def _on_event(s) -> None:
        ev = truth_pb2.TruthEvent.FromString(s.payload)
        which = ev.WhichOneof("event")
        fnum = ev.header.frame
        with lock:
            if which == "launch":
                v = ev.launch
                obs["launches"].append((fnum, v.shooter, v.weapon_entity, v.target_id))
            elif which == "kill":
                v = ev.kill
                obs["kills"].append((fnum, v.entity_id, v.cause))

    subs = [
        bus.subscribe("truth/state", _on_truth),
        bus.subscribe("truth/event/**", _on_event),
    ]

    procs: list[subprocess.Popen] = []
    logs = []
    try:
        dl_log = open(tmp_path / "datalink.log", "wb")
        ag_log = open(tmp_path / "agent.log", "wb")
        core_log = open(tmp_path / "core.log", "wb")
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
        assert rc == 0, f"swarm_core exited with {rc}; log:\n{(tmp_path / 'core.log').read_text(errors='replace')[-1500:]}"
        time.sleep(0.4)
        return obs
    finally:
        _stop_procs(procs)
        for sub in subs:
            sub.close()
        bus.close()
        for f in logs:
            f.close()


def _base_map() -> dict[str, Any]:
    return {
        "origin": {"lat_deg": 37.50, "lon_deg": 128.45, "alt_m": 0.0},
        "extent": {"south_deg": 37.20, "north_deg": 37.80, "west_deg": 128.10, "east_deg": 128.80},
    }


def _make_cbba_scenario() -> dict[str, Any]:
    uavs = []
    for i in range(4):
        uavs.append({
            "id": f"uav-c-{i + 1:02d}",
            "kind": "uav",
            "side": "blue",
            "dynamics": "dof3",
            "airframe": "skywalker_x8",
            "initial": {
                "position": {"lat_deg": 37.500, "lon_deg": 128.440 + i * 0.008, "alt_m": 1000.0},
                "velocity_ned_mps": {"x": 25.0, "y": 0.0, "z": 0.0},
            },
            "payloads": [
                {"id": "cam0", "type": "camera", "profile": "eo_wide", "overrides": {"max_range_m": 12000.0}},
                {"id": "sta1", "type": "agm_short", "profile": "agm_generic", "count": 2},
            ],
            "autonomy": {
                "ma_plugin": "cbba_strike",
                "ma_params": {
                    "max_bundle": 2,
                    "discount": 0.99,
                    "cbba_hz": 2.0,
                    "comm_range_m": 15000.0,
                    "peer_hz": 2.0,
                    "track_share_hz": 1.0,
                    "group": "bravo",
                },
            },
            "link_profile": "ideal",
            "controlling_gcs": "gcs-01",
        })
    tgts = [
        {
            "id": f"tgt-{i + 1:03d}",
            "kind": "ground_target",
            "side": "red",
            "dynamics": "static",
            "initial": {"position": {"lat_deg": 37.520, "lon_deg": 128.440 + i * 0.008, "alt_m": 0.0}},
        }
        for i in range(4)
    ]
    return {
        "schema_version": "0.1",
        "name": "tc-qa-244-cbba-strike",
        "map": _base_map(),
        "run": {"mode": "lockstep", "frame_hz": 50, "seed": 24401, "rate": 10.0, "duration_s": 180.0},
        "entities": [
            {
                "id": "gcs-01",
                "kind": "gcs",
                "side": "blue",
                "dynamics": "static",
                "initial": {"position": {"lat_deg": 37.50, "lon_deg": 128.45, "alt_m": 100.0}},
                "link_profile": "ideal",
            },
            *uavs,
            *tgts,
        ],
        "mission_plan": {
            "plan_id": "plan-cbba-244",
            "tasks": [
                {
                    "task_id": "task-cbba-search",
                    "assignees": [u["id"] for u in uavs],
                    "search_area": {
                        "area": {
                            "circle": {
                                "center": {"lat_deg": 37.520, "lon_deg": 128.452, "alt_m": 1000.0},
                                "radius_m": 3000.0,
                            }
                        }
                    },
                }
            ],
        },
        "engagement_criteria": {"hostile_sides": ["red"], "require_approval": False},
    }


def _make_ca_crossing_scenario(ca_mode: str) -> dict[str, Any]:
    # 대향·수렴 교차 4기(남→북 2기, 북→남 2기, 동일 고도 1000 m) -> 중앙 교차 후 동쪽 목표 합류
    specs = [
        ("uav-ca-01", 37.4975, 128.4495, 25.0),
        ("uav-ca-02", 37.4975, 128.4505, 25.0),
        ("uav-ca-03", 37.5025, 128.4495, -25.0),
        ("uav-ca-04", 37.5025, 128.4505, -25.0),
    ]
    uavs = []
    for eid, lat, lon, vx in specs:
        uavs.append({
            "id": eid,
            "kind": "uav",
            "side": "blue",
            "dynamics": "dof3",
            "airframe": "skywalker_x8",
            "initial": {
                "position": {"lat_deg": lat, "lon_deg": lon, "alt_m": 1000.0},
                "velocity_ned_mps": {"x": vx, "y": 0.0, "z": 0.0},
            },
            "autonomy": {
                "ma_plugin": "hybrid_flocking",
                "ma_params": {
                    "flocking_model": "hybrid_acs",
                    "ca_mode": ca_mode,
                    "mahalanobis": False,
                    "vfg_mode": "auto",
                    "safe_radius_m": 45.0,
                    "v_min_mps": 18.0,
                    "v_max_mps": 35.0,
                    "cruise_speed_mps": 25.0,
                    "cs_beta": 0.4,
                    "vfg_k_path": 0.015,
                    "vfg_k_orbit": 2.5,
                    "peer_broadcast_hz": 5.0,
                    "group": "alpha",
                },
            },
            "link_profile": "ideal",
            "controlling_gcs": "gcs-01",
        })
    return {
        "schema_version": "0.1",
        "name": f"tc-qa-244-ca-{ca_mode}",
        "map": _base_map(),
        "run": {"mode": "lockstep", "frame_hz": 50, "seed": 24402, "rate": 10.0, "duration_s": 120.0},
        "entities": [
            {
                "id": "gcs-01",
                "kind": "gcs",
                "side": "blue",
                "dynamics": "static",
                "initial": {"position": {"lat_deg": 37.50, "lon_deg": 128.45, "alt_m": 100.0}},
                "link_profile": "ideal",
            },
            *uavs,
        ],
        "mission_plan": {
            "plan_id": f"plan-ca-{ca_mode}",
            "tasks": [
                {
                    "task_id": "task-ca-merge",
                    "assignees": [u["id"] for u in uavs],
                    "move_to": {
                        "destination": {"lat_deg": 37.500, "lon_deg": 128.500, "alt_m": 1000.0},
                    },
                }
            ],
        },
    }


def _make_6dof_acs_scenario(vfg_mode: str) -> dict[str, Any]:
    uavs = []
    for i in range(4):
        uavs.append({
            "id": f"uav-d6-{i + 1:02d}",
            "kind": "uav",
            "side": "blue",
            "dynamics": "dof6",
            "airframe": "aerosonde",
            "initial": {
                "position": {"lat_deg": 37.500 + (i % 2) * 0.002, "lon_deg": 128.445 + (i // 2) * 0.003, "alt_m": 1000.0},
                "velocity_ned_mps": {"x": 25.0, "y": 0.0, "z": 0.0},
            },
            "autonomy": {
                "ma_plugin": "acs_flocking",
                "fa_plugin": "dof6_pid",
                "ma_params": {
                    "flocking_model": "hybrid_acs",
                    "ca_mode": "orca",
                    "mahalanobis": True,
                    "vfg_mode": vfg_mode,
                    "safe_radius_m": 45.0,
                    "v_min_mps": 18.0,
                    "v_max_mps": 35.0,
                    "cruise_speed_mps": 25.0,
                    "cs_beta": 0.4,
                    "vfg_k_path": 0.015,
                    "vfg_k_orbit": 2.5,
                    "peer_broadcast_hz": 5.0,
                    "group": "alpha",
                },
                "fa_params": {"l1_dist_m": 100.0, "anti_windup": True},
            },
            "dynamics_params": {"act_bw_rps": 25.0, "engine_tau_s": 0.3},
            "link_profile": "ideal",
            "controlling_gcs": "gcs-01",
        })
    hold: dict[str, Any] = {
        "center": {"lat_deg": 37.505, "lon_deg": 128.450, "alt_m": 1000.0},
        "radius_m": 450.0,
        "duration_s": 0.0,
        "direction": "cw",
    }
    if vfg_mode == "racetrack":
        hold["racetrack"] = {"leg_length_m": 800.0, "axis_heading_deg": 90.0}
    return {
        "schema_version": "0.1",
        "name": f"tc-qa-244-6dof-acs-{vfg_mode}",
        "map": _base_map(),
        "run": {"mode": "lockstep", "frame_hz": 50, "seed": 24403, "rate": 10.0, "duration_s": 120.0},
        "entities": [
            {
                "id": "gcs-01",
                "kind": "gcs",
                "side": "blue",
                "dynamics": "static",
                "initial": {"position": {"lat_deg": 37.50, "lon_deg": 128.45, "alt_m": 100.0}},
                "link_profile": "ideal",
            },
            *uavs,
        ],
        "mission_plan": {
            "plan_id": f"plan-6dof-acs-{vfg_mode}",
            "tasks": [{"task_id": f"task-6dof-{vfg_mode}", "assignees": [u["id"] for u in uavs], "hold": hold}],
        },
    }


def test_tc_qa_244_cbba_strike_full_stack(tmp_path: Path) -> None:
    """실제 3-DoF Core+Datalink+Agent에서 cbba_strike 4기 + 표적 4개 분산 경매·중복 교전 없음·전원 생존."""
    obs = _run_stack(_make_cbba_scenario(), frames=3000, tmp_path=tmp_path / "cbba")
    assert obs["nan_count"] == 0
    for i in range(1, 5):
        assert obs["alive_final"].get(f"uav-c-{i:02d}") is True

    launches = obs["launches"]
    assert len(launches) >= 2, f"CBBA 분산 경매 발사가 충분하지 않음: {launches}"
    # 동일 표적에 서로 다른 발사기가 동시 중복 발사하지 않음 검증
    target_shooters: dict[str, set[str]] = {}
    for _frame, shooter, _wpn, tgt in launches:
        if tgt:
            target_shooters.setdefault(tgt, set()).add(shooter)
    dup_targets = {t: s for t, s in target_shooters.items() if len(s) > 1}
    assert not dup_targets, f"CBBA 표적 중복 교전 발생: {dup_targets}"
    assert len(target_shooters) >= 2, f"표적 분담 부족: {target_shooters}"
    print(
        f"[TC-QA-244 cbba_strike] launches={len(launches)} | targets={len(target_shooters)} "
        f"({sorted(target_shooters)}) | kills={len(obs['kills'])} | min_sep={obs['min_sep_m']:.2f} m | nan={obs['nan_count']}"
    )


@pytest.mark.parametrize("ca_mode", ["orca", "apf", "cbf"])
def test_tc_qa_244_hybrid_flocking_ca_trio_3dof(ca_mode: str, tmp_path: Path) -> None:
    """실제 3-DoF 대향 교차에서 ca_mode ∈ (orca, apf, cbf) 각각 충돌 0건 및 군집 정렬 검증."""
    obs = _run_stack(_make_ca_crossing_scenario(ca_mode), frames=1500, tmp_path=tmp_path / f"ca_{ca_mode}")
    assert obs["nan_count"] == 0
    assert obs["collisions"] == 0, f"ca_mode={ca_mode} 충돌 발생 (min_sep={obs['min_sep_m']:.2f} m)"
    for i in range(1, 5):
        assert obs["alive_final"].get(f"uav-ca-{i:02d}") is True

    # 군집 정렬(최종 속도 벡터 단위합 평균 노름 > 0.3)
    vels = list(obs["final_vel"].values())
    assert len(vels) == 4
    ux = uy = 0.0
    for vx, vy, _vz in vels:
        n = math.hypot(vx, vy)
        if n > 1e-6:
            ux += vx / n
            uy += vy / n
    alignment = math.hypot(ux, uy) / len(vels)
    assert alignment > 0.3, f"ca_mode={ca_mode} 군집 정렬 저하: {alignment:.3f}"
    print(
        f"[TC-QA-244 3dof ca={ca_mode:<4s}] min_sep={obs['min_sep_m']:.2f} m | collisions={obs['collisions']} "
        f"| alignment={alignment:.4f} | nan={obs['nan_count']}"
    )


@pytest.mark.parametrize("vfg_mode", ["orbit", "racetrack"])
def test_tc_qa_244_hybrid_acs_6dof_racetrack_and_orbit(vfg_mode: str, tmp_path: Path) -> None:
    """실제 6-DoF Aerosonde(dof6_pid)에서 acs_flocking(mahalanobis=True) 원형·레이스트랙 VFG 안정 비행."""
    obs = _run_stack(_make_6dof_acs_scenario(vfg_mode), frames=1500, tmp_path=tmp_path / f"6dof_{vfg_mode}")
    assert obs["nan_count"] == 0
    assert obs["collisions"] == 0, f"6-DoF vfg_mode={vfg_mode} 충돌 발생 (min_sep={obs['min_sep_m']:.2f} m)"
    for i in range(1, 5):
        eid = f"uav-d6-{i:02d}"
        assert obs["alive_final"].get(eid) is True
        min_alt, max_alt = obs["alt_bounds"][eid]
        assert min_alt > 200.0 and max_alt < 2500.0, f"{eid} 고도 이탈: [{min_alt:.1f}, {max_alt:.1f}]"
    alt_min = min(v[0] for v in obs["alt_bounds"].values())
    alt_max = max(v[1] for v in obs["alt_bounds"].values())
    spd_min = min(v[0] for v in obs["speed_bounds"].values())
    spd_max = max(v[1] for v in obs["speed_bounds"].values())
    print(
        f"[TC-QA-244 6dof vfg={vfg_mode:<9s}] min_sep={obs['min_sep_m']:.2f} m | collisions={obs['collisions']} "
        f"| alt=[{alt_min:.1f}, {alt_max:.1f}] m | spd=[{spd_min:.1f}, {spd_max:.1f}] m/s | nan={obs['nan_count']}"
    )


def test_tc_qa_244_lockstep_determinism(tmp_path: Path) -> None:
    """swarm_cbba_hybrid_demo.json 동일 시드 2회 실스택 truth/state 최종 상태 바이트·위치 100% 일치."""
    demo = json.loads(DEMO_PATH.read_text(encoding="utf-8"))
    obs1 = _run_stack(demo, frames=400, tmp_path=tmp_path / "det_run1")
    obs2 = _run_stack(demo, frames=400, tmp_path=tmp_path / "det_run2")
    assert obs1["nan_count"] == 0 and obs2["nan_count"] == 0
    assert obs1["last_frame_num"] == obs2["last_frame_num"]
    assert obs1["last_frame"] == obs2["last_frame"]
    assert obs1["last_frame_bytes"] == obs2["last_frame_bytes"]
    print(
        f"[TC-QA-244 determinism] frame={obs1['last_frame_num']} | bytes={len(obs1['last_frame_bytes'])} B | "
        f"entities={len(obs1['last_frame'])} | exact_match=True"
    )

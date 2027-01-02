"""P8 Wave 2-A 실스택 E2E 검증 (`TC-SITL-003`, `TC-SITL-004`, `TC-SITL-005`, `TC-QA-250`).

실제 C++ `build/msvc-release` (`swarm_core` + `swarm_datalink`) + `swarm_agent` +
다기체 `MockPx4SihSwarm` (순수 Python MAVLink v2 UDP) 풀스택 `realtime` 기동으로:
- TC-SITL-003: 4기 PX4 SITL 군집 V-대형(WEDGE) 편대 비행 및 슬롯 오차 수렴·유지
- TC-SITL-004: 혼재 편대 (PX4 SITL 2기 + 내장 dof3 4기 = 6기) 동시 비행·생존
- TC-SITL-005 & TC-QA-250: 4기 PX4 SITL 리더 손실(FAULT_KILL) -> Raft 새 리더 자동 재선출 ->
  잔존 3기 편대 재형성 + GCS 링크 상실 -> MAVLink DO_ORBIT Loiter 전환 및 링크 복구 재개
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

from swarm.v1 import c2_pb2, common_pb2, link_pb2, p2p_pb2, sim_pb2, truth_pb2
from swarm_agent.mock_px4_sitl import MockPx4SihSwarm, MockVehicleConfig
from swarm_api import keys
from swarm_api.bus import BusConfig, open_bus
from swarm_api.geo import ned_offset_s
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from swarm_env import load_swarm_env, resolve_build_dir, zenoh_lib_dirs

DEMO_4UAV_PATH = ROOT / "simulator" / "scenario" / "examples" / "px4_sitl_swarm_formation_demo.json"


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


def _free_udp_ports(count: int) -> list[int]:
    socks: list[socket.socket] = []
    ports: list[int] = []
    try:
        for _ in range(count):
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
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


def _wedge_slot_error(
    positions: dict[str, tuple[float, float, float, float, float]],
    leader_id: str,
    member_ids: list[str],
    spacing_m: float = 120.0,
) -> float:
    """리더 기준 WEDGE(V-대형) 추종기들의 평균 슬롯 오차 [m]."""
    if leader_id not in positions:
        return 1e9
    l_lat, l_lon, _, l_vn, l_ve = positions[leader_id]
    psi = math.atan2(l_ve, l_vn) if math.hypot(l_vn, l_ve) > 1.0 else 0.0
    cp, sp = math.cos(psi), math.sin(psi)

    followers = [m for m in member_ids if m != leader_id]
    errs = []
    for k, m in enumerate(followers):
        if m not in positions:
            continue
        side = 1.0 if k % 2 == 0 else -1.0
        rank = k // 2 + 1
        ox, oy = -rank * spacing_m, side * rank * spacing_m
        slot_dn = cp * ox - sp * oy
        slot_de = sp * ox + cp * oy
        m_lat, m_lon, _, _, _ = positions[m]
        cur_dn, cur_de = ned_offset_s(l_lat, l_lon, m_lat, m_lon)
        errs.append(math.hypot(cur_dn - slot_dn, cur_de - slot_de))
    return sum(errs) / len(errs) if errs else 1e9


def _launch_sitl_stack(
    raw_scenario: dict[str, Any],
    sitl_configs: list[MockVehicleConfig],
    tmp_path: Path,
    run_id: str,
):
    bd = _find_build_dir()
    if bd is None:
        pytest.skip("C++ build directory not found")

    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")
    env = _cpp_env()

    sc_msg = to_proto(from_dict(raw_scenario))
    sc_msg.run.mode = sim_pb2.RUN_MODE_REALTIME
    sc_msg.run.rate = 1.0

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

    swarm = MockPx4SihSwarm(sitl_configs)
    swarm.start()

    dl_log = open(run_dir / "datalink.log", "wb")
    ag_log = open(run_dir / "agent.log", "wb")
    core_log = open(run_dir / "core.log", "wb")
    logs = [dl_log, ag_log, core_log]
    procs: list[subprocess.Popen] = []

    procs.append(
        subprocess.Popen(
            [
                dl_exe,
                "--no-frame-done",
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_dl}",
                "--connect", f"tcp/127.0.0.1:{p_obs}",
            ],
            cwd=ROOT, env=env, stdout=dl_log, stderr=subprocess.STDOUT,
        )
    )
    procs.append(
        subprocess.Popen(
            [
                sys.executable, "-m", "swarm_agent.cli",
                "--scenario", str(pb_path),
                "--participant", "agent-sitl-0",
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_ag}",
                "--connect", f"tcp/127.0.0.1:{p_obs}",
                "--connect", f"tcp/127.0.0.1:{p_dl}",
            ],
            cwd=ROOT, env=env, stdout=ag_log, stderr=subprocess.STDOUT,
        )
    )
    time.sleep(1.2)
    procs.append(
        subprocess.Popen(
            [
                core_exe,
                "--scenario", str(pb_path),
                "--autostart",
                "--mode", "realtime",
                "--rate", "1.0",
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_core}",
                "--connect", f"tcp/127.0.0.1:{p_obs}",
                "--connect", f"tcp/127.0.0.1:{p_dl}",
                "--connect", f"tcp/127.0.0.1:{p_ag}",
            ],
            cwd=ROOT, env=env, stdout=core_log, stderr=subprocess.STDOUT,
        )
    )
    return bus, swarm, procs, logs, run_dir


def _build_4uav_scenario_and_sitl(
    *, lost_link_policy: str = "resume_on_recovery"
) -> tuple[dict[str, Any], list[MockVehicleConfig]]:
    raw = json.loads(DEMO_4UAV_PATH.read_text(encoding="utf-8"))
    udp_ports = _free_udp_ports(8)
    sitl_cfgs: list[MockVehicleConfig] = []
    idx = 0
    for ent in raw["entities"]:
        if ent["kind"] != "uav":
            continue
        bind_p = udp_ports[2 * idx]
        sitl_p = udp_ports[2 * idx + 1]
        ent["autonomy"]["fa_params"]["sitl_bind_port"] = bind_p
        ent["autonomy"]["fa_params"]["sitl_target_port"] = sitl_p
        ent["autonomy"]["ma_params"]["lost_link_policy"] = lost_link_policy
        pos = ent["initial"]["position"]
        sitl_cfgs.append(
            MockVehicleConfig(
                instance_id=idx,
                lat_deg=pos["lat_deg"],
                lon_deg=pos["lon_deg"],
                alt_m=pos["alt_m"],
                heading_deg=0.0,
                speed_mps=22.0,
                listen_port=sitl_p,
                target_port=bind_p,
            )
        )
        idx += 1
    return raw, sitl_cfgs


def test_tc_sitl_003_4uav_px4_swarm_wedge_formation(tmp_path: Path) -> None:
    """TC-SITL-003: 4기 PX4 SITL 군집 V-대형 편대 비행 및 슬롯 오차 수렴·유지 정량 실측."""
    raw, sitl_cfgs = _build_4uav_scenario_and_sitl()
    members = ["uav-001", "uav-002", "uav-003", "uav-004"]

    bus, swarm, procs, logs, run_dir = _launch_sitl_stack(raw, sitl_cfgs, tmp_path, "tc_sitl_003")
    lock = threading.Lock()
    state: dict[str, Any] = {"frames": 0, "nan": 0, "err_hist": [], "alive": {}, "pos": {}}

    def _on_truth(s) -> None:
        tf = truth_pb2.TruthFrame.FromString(s.payload)
        with lock:
            state["frames"] += 1
            pos = {}
            for e in tf.entities:
                if e.id not in members:
                    continue
                p, v = e.kinematics.position, e.kinematics.velocity_ned_mps
                if not all(math.isfinite(x) for x in (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y, v.z)):
                    state["nan"] += 1
                    continue
                state["alive"][e.id] = e.alive
                pos[e.id] = (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y)
            if len(pos) == 4:
                state["pos"] = pos
                err = _wedge_slot_error(pos, "uav-001", members, spacing_m=120.0)
                state["err_hist"].append(err)

    sub = bus.subscribe("truth/state", _on_truth)
    try:
        time.sleep(24.0)
    finally:
        sub.close()
        _stop_procs(procs)
        swarm.stop()
        bus.close()
        for f in logs:
            f.close()

    assert state["frames"] >= 150, f"frames={state['frames']}"
    assert state["nan"] == 0
    assert all(state["alive"].get(m, False) for m in members)
    errs = state["err_hist"]
    assert len(errs) >= 100
    init_err = sum(errs[:10]) / 10.0
    final_err = sum(errs[-30:]) / 30.0
    print(f"\n[TC-SITL-003] frames={state['frames']}, init_slot_err={init_err:.1f}m -> final_slot_err={final_err:.1f}m")
    assert final_err < init_err
    assert final_err < 45.0


def test_tc_sitl_004_mixed_px4_sitl_and_dof3_swarm(tmp_path: Path) -> None:
    """TC-SITL-004: 혼재 편대 (PX4 SITL 2기 + 내장 dof3 4기 = 6기) 동시 비행 및 생존 검증."""
    raw = json.loads(DEMO_4UAV_PATH.read_text(encoding="utf-8"))
    raw["name"] = "px4-sitl-mixed-6uav"
    udp_ports = _free_udp_ports(4)
    members = [f"uav-{i:03d}" for i in range(1, 7)]
    raw["mission_plan"]["formations"][0]["members"] = members
    raw["mission_plan"]["tasks"][0]["assignees"] = members

    # 기존 4기 중 2기만 external(px4_sitl) 유지, 4기는 dof3(default)로 구성
    gcs = raw["entities"][0]
    base_uav = copy.deepcopy(raw["entities"][1])
    entities = [gcs]
    sitl_cfgs: list[MockVehicleConfig] = []

    for i, uid in enumerate(members):
        e = copy.deepcopy(base_uav)
        e["id"] = uid
        e["initial"]["position"]["lat_deg"] = 37.500 - 0.0012 * i
        e["initial"]["position"]["lon_deg"] = 128.450 + 0.0012 * ((i % 2) * 2 - 1) * (1 if i > 0 else 0)
        if i < 2:
            e["dynamics"] = "external"
            e["autonomy"]["fa_plugin"] = "px4_sitl"
            e["autonomy"]["fa_params"] = {
                "sitl_bind_port": udp_ports[2 * i],
                "sitl_target_host": "127.0.0.1",
                "sitl_target_port": udp_ports[2 * i + 1],
                "sitl_sysid": i + 1,
            }
            pos = e["initial"]["position"]
            sitl_cfgs.append(
                MockVehicleConfig(i, pos["lat_deg"], pos["lon_deg"], pos["alt_m"], 0.0, 22.0,
                                  listen_port=udp_ports[2 * i + 1], target_port=udp_ports[2 * i])
            )
        else:
            e["dynamics"] = "dof3"
            e["autonomy"]["fa_plugin"] = "default"
            e["autonomy"]["fa_params"] = {}
        entities.append(e)
    raw["entities"] = entities

    bus, swarm, procs, logs, _ = _launch_sitl_stack(raw, sitl_cfgs, tmp_path, "tc_sitl_004")
    lock = threading.Lock()
    state: dict[str, Any] = {"frames": 0, "nan": 0, "alive": {}, "init_lat": {}, "last_lat": {}}

    def _on_truth(s) -> None:
        tf = truth_pb2.TruthFrame.FromString(s.payload)
        with lock:
            state["frames"] += 1
            for e in tf.entities:
                if e.id not in members:
                    continue
                p = e.kinematics.position
                if not all(math.isfinite(x) for x in (p.lat_deg, p.lon_deg, p.alt_m)):
                    state["nan"] += 1
                    continue
                state["alive"][e.id] = e.alive
                state["init_lat"].setdefault(e.id, p.lat_deg)
                state["last_lat"][e.id] = p.lat_deg

    sub = bus.subscribe("truth/state", _on_truth)
    try:
        time.sleep(10.0)
    finally:
        sub.close()
        _stop_procs(procs)
        swarm.stop()
        bus.close()
        for f in logs:
            f.close()

    moved = {m: round((state["last_lat"][m] - state["init_lat"][m]) * 111000.0, 1) for m in members}
    print(f"\n[TC-SITL-004] frames={state['frames']}, moved_north_m={moved}")
    assert state["frames"] >= 100
    assert state["nan"] == 0
    assert all(state["alive"].get(m, False) for m in members)
    assert all(abs(d) > 80.0 for d in moved.values())


def test_tc_sitl_005_and_qa_250_leader_kill_reformation_and_lost_link_loiter(tmp_path: Path) -> None:
    """TC-SITL-005 & TC-QA-250: 리더 손실 -> Raft 재선출 -> 편대 재형성 + GCS 링크 상실 -> MAVLink DO_ORBIT & 복구."""
    raw, sitl_cfgs = _build_4uav_scenario_and_sitl(lost_link_policy="resume_on_recovery")
    members = ["uav-001", "uav-002", "uav-003", "uav-004"]

    bus, swarm, procs, logs, _ = _launch_sitl_stack(raw, sitl_cfgs, tmp_path, "tc_sitl_005")
    lock = threading.Lock()
    state: dict[str, Any] = {
        "alive": {},
        "pos": {},
        "leader_updates": [],  # (wall_t, leader_id, term)
        "reform_errs": [],
        "kill_wall_t": None,
        "new_leader": None,
    }

    def _on_truth(s) -> None:
        tf = truth_pb2.TruthFrame.FromString(s.payload)
        with lock:
            pos = {}
            for e in tf.entities:
                if e.id not in members:
                    continue
                state["alive"][e.id] = e.alive
                if e.alive:
                    p, v = e.kinematics.position, e.kinematics.velocity_ned_mps
                    pos[e.id] = (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y)
            state["pos"] = pos
            if state["new_leader"] and state["new_leader"] in pos and len(pos) == 3:
                state["reform_errs"].append(_wedge_slot_error(pos, state["new_leader"], members, spacing_m=120.0))

    def _on_leader_update(s) -> None:
        env = link_pb2.LinkEnvelope.FromString(s.payload)
        lu = p2p_pb2.LeaderUpdate.FromString(env.payload)
        now = time.monotonic()
        with lock:
            state["leader_updates"].append((now, lu.leader, lu.term))
            if state["kill_wall_t"] is not None and lu.leader != "uav-001" and state["new_leader"] is None:
                state["new_leader"] = lu.leader

    sub_t = bus.subscribe("truth/state", _on_truth)
    sub_l = bus.subscribe("swarm/*/tx/p2p/LeaderUpdate", _on_leader_update)
    rx_hb_cnt = [0]
    notifs: list[tuple[str, int, str]] = []
    sub_hb = bus.subscribe("swarm/*/rx/c2/GcsHeartbeat", lambda _s: rx_hb_cnt.__setitem__(0, rx_hb_cnt[0] + 1))

    def _on_notif(s) -> None:
        env = link_pb2.LinkEnvelope.FromString(s.payload)
        n = c2_pb2.Notification.FromString(env.payload)
        notifs.append((env.header.source, int(n.kind), n.message))

    sub_n = bus.subscribe("swarm/*/tx/c2/Notification", _on_notif)

    try:
        # Phase 1 (0..4.5s): 4기 정상 편대 비행 (swarm_core가 gcs-01 GcsHeartbeat 자동 송신)
        time.sleep(4.5)

        # Phase 2 (4.5s): 리더 uav-001 FAULT_KILL 주입 -> Raft 재선출 & 재형성
        kill_t = time.monotonic()
        with lock:
            state["kill_wall_t"] = kill_t
        cmd_kill = sim_pb2.SimCommand(
            issuer="qa-sitl",
            fault=sim_pb2.InjectFault(entity_id="uav-001", fault=sim_pb2.FAULT_KIND_KILL),
        )
        bus.put(keys.SIM_CTRL_CMD, cmd_kill.SerializeToString(), "application/x-protobuf")

        # 12초 동안 리더 재선출 및 3기 편대 재형성 관찰
        time.sleep(12.0)

        orbit_before_cut = sum(v.orbit_cmd_count for v in swarm.vehicles[1:])
        hb_before_cut = rx_hb_cnt[0]

        # Phase 3 (16.5..21.0s): 잔존 3기 GCS 링크 단절 고장 주입(5.0s) -> LostLinkGuard -> MAVLink DO_ORBIT Loiter 전환
        for uid in ("uav-002", "uav-003", "uav-004"):
            cmd_cut = sim_pb2.SimCommand(
                issuer="qa-sitl",
                fault=sim_pb2.InjectFault(
                    entity_id=uid,
                    fault=sim_pb2.FAULT_KIND_GCS_LINK_CUT,
                    duration_s=5.0,
                ),
            )
            bus.put(keys.SIM_CTRL_CMD, cmd_cut.SerializeToString(), "application/x-protobuf")
        time.sleep(4.5)
        orbit_after_cut = sum(v.orbit_cmd_count for v in swarm.vehicles[1:])
        hb_after_cut = rx_hb_cnt[0]
        modes_during_cut = [v.mode for v in swarm.vehicles[1:]]

        # Phase 4 (21.0..26.0s): GCS 링크 자동 복구(5.0s 만료 + recover_hold 1.0s) -> 편대 비행 재개 확인
        time.sleep(5.0)
        modes_after_recover = [v.mode for v in swarm.vehicles[1:]]
    finally:
        sub_t.close()
        sub_l.close()
        sub_hb.close()
        sub_n.close()
        _stop_procs(procs)
        swarm.stop()
        bus.close()
        for f in logs:
            f.close()

    assert state["alive"].get("uav-001") is False, "uav-001 should be killed"
    assert all(state["alive"].get(m) is True for m in ("uav-002", "uav-003", "uav-004"))
    assert state["new_leader"] in ("uav-002", "uav-003", "uav-004"), f"leader_updates={state['leader_updates']}"

    reelect_t = next(t for t, ldr, _ in state["leader_updates"] if ldr == state["new_leader"] and t >= state["kill_wall_t"])
    reelect_s = reelect_t - state["kill_wall_t"]
    reform_errs = state["reform_errs"]
    assert len(reform_errs) >= 10
    reform_final_err = sum(reform_errs[-20:]) / min(20, len(reform_errs))

    print(
        f"\n[TC-SITL-005/QA-250] new_leader={state['new_leader']} in {reelect_s:.2f}s | "
        f"reform_slot_err={reform_final_err:.1f}m | rx_hb={hb_before_cut}->{hb_after_cut}->{rx_hb_cnt[0]} | "
        f"notifs={notifs[-6:]} | "
        f"orbit_cmds: {orbit_before_cut} -> {orbit_after_cut} | "
        f"modes_cut={modes_during_cut} -> modes_rec={modes_after_recover}"
    )

    assert reelect_s < 8.0
    assert reform_final_err < 120.0
    assert orbit_after_cut > orbit_before_cut, "GCS link loss must trigger MAV_CMD_DO_ORBIT"
    assert any(m == "orbit" for m in modes_during_cut)
    assert any(m != "orbit" for m in modes_after_recover)

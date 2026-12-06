"""TC-AGT-185: 모기 발사 독립 FPV 종말 돌입 MA fpv_terminal 검증 (IMP-AGT-077, DEC-138, DEC-013, DEC-078)."""

import math

from swarm.v1 import c2_pb2, common_pb2, entity_pb2, link_pb2, mp_pb2, ms_pb2, p2p_pb2, sim_pb2
from swarm_agent.plugins import PluginRegistry
from swarm_agent.testing import Harness, make_scenario
from swarm_api import keys, protobuf_encoding
from swarm_api.geo import ned_offset, offset_geo
from swarm_algorithms.fpv_terminal import FpvTerminal

FPV = "uav-001"
GCS = "gcs-01"
TGT = "tgt-01"


def _make_fpv_scenario(plan: mp_pb2.MissionPlan | None = None, with_camera: bool = True,
                       ma_params: dict | None = None) -> sim_pb2.Scenario:
    sc = make_scenario(1, "fpv_terminal", ma_params or {})
    u = sc.entities[1]
    u.kind = entity_pb2.ENTITY_KIND_FPV
    u.initial.position.lat_deg = 37.5
    u.initial.position.lon_deg = 127.0
    u.initial.position.alt_m = 400.0
    u.initial.velocity_ned_mps.x = 25.0
    u.initial.velocity_ned_mps.y = 0.0
    if with_camera:
        u.payloads.add(id="cam0", type="camera", profile="eo_basic", count=0)
    if plan is not None:
        sc.mission_plan.CopyFrom(plan)
    return sc


def _send_c2(h: Harness, msg, src: str = GCS) -> None:
    env = link_pb2.LinkEnvelope(
        dst=[FPV],
        iface=0,
        msg_type=msg.DESCRIPTOR.full_name,
        payload=msg.SerializeToString(),
    )
    env.header.source = src
    env.header.frame = h.core.frame
    env.header.sim_time_us = h.core.frame * h.core.dt_us
    env.rx_time_us = h.core.frame * h.core.dt_us
    key = keys.rx(FPV, keys.Iface.C2, msg.DESCRIPTOR.name)
    h.bus.put(key, env.SerializeToString(), protobuf_encoding("swarm.v1.LinkEnvelope"))


def _send_p2p(h: Harness, msg, src: str = "uav-002") -> None:
    env = link_pb2.LinkEnvelope(
        dst=[FPV],
        iface=0,
        msg_type=msg.DESCRIPTOR.full_name,
        payload=msg.SerializeToString(),
    )
    env.header.source = src
    env.header.frame = h.core.frame
    env.header.sim_time_us = h.core.frame * h.core.dt_us
    env.rx_time_us = h.core.frame * h.core.dt_us
    key = keys.rx(FPV, keys.Iface.P2P, msg.DESCRIPTOR.name)
    h.bus.put(key, env.SerializeToString(), protobuf_encoding("swarm.v1.LinkEnvelope"))


def _send_detection(h: Harness, target_id: str, lat: float, lon: float, alt: float = 0.0) -> None:
    det = ms_pb2.Detection(payload_id="cam0", target_id=target_id,
                           kind=entity_pb2.ENTITY_KIND_GROUND_TARGET, side=entity_pb2.SIDE_RED)
    det.header.source = FPV
    det.header.frame = h.core.frame
    det.header.sim_time_us = h.core.frame * h.core.dt_us
    det.position.lat_deg = lat
    det.position.lon_deg = lon
    det.position.alt_m = alt
    h.bus.put(keys.onboard(FPV, "Detection"), det.SerializeToString(), protobuf_encoding("swarm.v1.Detection"))


def _dist_to(h: Harness, lat: float, lon: float) -> float:
    b = h.core.bodies[FPV]
    n, e = ned_offset(b.lat, b.lon, lat, lon)
    return math.hypot(float(n), float(e))


def _registry() -> PluginRegistry:
    return PluginRegistry(extra_ma={"fpv_terminal": FpvTerminal})


def test_tc_agt_185_entry_point_and_initial_mission_plan_dive():
    """entry point 자동 로딩 및 초기 MissionPlan(StrikeTask) 수신 시 3D 직선 돌입(고도 강하 포함) 검증."""
    assert PluginRegistry().ma_class("fpv_terminal") is FpvTerminal
    # 동쪽 1200 m, 고도 0 m 지상 표적
    t_lat, t_lon = offset_geo(37.5, 127.0, 0.0, 1200.0)
    plan = mp_pb2.MissionPlan(plan_id="fpv-init-1")
    t = plan.tasks.add(task_id="strike-1", assignees=[FPV])
    t.strike.target_id = TGT
    t.strike.aim_point.lat_deg = float(t_lat)
    t.strike.aim_point.lon_deg = float(t_lon)
    t.strike.aim_point.alt_m = 0.0

    sc = _make_fpv_scenario(plan=plan, with_camera=True)
    h = Harness(sc)
    sensor_cmds: list[ms_pb2.SensorCommand] = []
    h.bus.subscribe(keys.onboard(FPV, "SensorCommand"),
                    lambda s: sensor_cmds.append(ms_pb2.SensorCommand.FromString(s.payload)))

    d0 = _dist_to(h, float(t_lat), float(t_lon))
    alt0 = h.core.bodies[FPV].alt
    h.core.step(50 * 25)  # 25 s 비행
    d1 = _dist_to(h, float(t_lat), float(t_lon))
    alt1 = h.core.bodies[FPV].alt

    assert d1 < d0 - 400.0, f"expected terminal dive toward aim_point: d0={d0:.1f}, d1={d1:.1f}"
    assert alt1 < alt0 - 50.0, f"expected 3D descent toward ground target: alt0={alt0:.1f}, alt1={alt1:.1f}"
    assert any(c.enable and c.pointing.track_entity == TGT for c in sensor_cmds)
    h.rt.close()


def test_tc_agt_185_target_priority_detection_over_trackshare_over_aimpoint():
    """표적 위치 우선순위: (1) 자체 카메라 Detection > (2) P2P TrackShare > (3) StrikeTask.aim_point."""
    # aim_point는 남쪽 2000 m, TrackShare는 동쪽 2000 m, 자체 Detection은 서쪽 2000 m
    ap_lat, ap_lon = offset_geo(37.5, 127.0, -2000.0, 0.0)
    p2p_lat, p2p_lon = offset_geo(37.5, 127.0, 0.0, 2000.0)
    det_lat, det_lon = offset_geo(37.5, 127.0, 0.0, -2000.0)

    plan = mp_pb2.MissionPlan(plan_id="fpv-prio")
    t = plan.tasks.add(task_id="strike-prio", assignees=[FPV])
    t.strike.target_id = TGT
    t.strike.aim_point.lat_deg = float(ap_lat)
    t.strike.aim_point.lon_deg = float(ap_lon)
    t.strike.aim_point.alt_m = 50.0

    sc = _make_fpv_scenario(plan=plan, with_camera=True,
                            ma_params={"own_det_timeout_s": 1.0, "p2p_track_timeout_s": 2.0})
    h = Harness(sc, registry=_registry())
    v = h.rt.vehicles[FPV]

    # 1) 초기엔 aim_point만 있음 -> dive:aim_point
    h.core.step(3)
    modes = [val for _, name, val in v.ports.md.records if name == "fpv_mode"]
    assert modes[-1] == "dive:aim_point"

    # 2) P2P TrackShare 수신 -> TrackShare가 aim_point보다 우선
    ts = p2p_pb2.TrackShare(track_id=f"uav-002/{TGT}", target_id=TGT, kind=entity_pb2.ENTITY_KIND_GROUND_TARGET)
    ts.position.lat_deg, ts.position.lon_deg, ts.position.alt_m = float(p2p_lat), float(p2p_lon), 50.0
    _send_p2p(h, ts)
    h.core.step(4)
    modes = [val for _, name, val in v.ports.md.records if name == "fpv_mode"]
    assert modes[-1] == "dive:track_share"

    # 3) 자체 카메라 Detection 수신 -> Detection이 TrackShare보다 우선 (서쪽으로 방향 전환)
    _send_detection(h, TGT, float(det_lat), float(det_lon), 50.0)
    h.core.step(5)
    modes = [val for _, name, val in v.ports.md.records if name == "fpv_mode"]
    assert modes[-1] == "dive:detection"

    # 4) 자체 탐지 만료(> 1.0 s) 후 P2P 갱신 -> 다시 TrackShare로 폴백
    h.core.step(60)
    _send_p2p(h, ts)
    h.core.step(4)
    modes = [val for _, name, val in v.ports.md.records if name == "fpv_mode"]
    assert modes[-1] == "dive:track_share"
    h.rt.close()


def test_tc_agt_185_jamming_lost_link_continues_autonomous_dive():
    """재밍 구역 진입으로 GcsHeartbeat가 끊겨도 기본 continue 정책으로 자율 종말 돌입을 계속한다."""
    t_lat, t_lon = offset_geo(37.5, 127.0, 2000.0, 0.0)
    plan = mp_pb2.MissionPlan(plan_id="fpv-jam")
    t = plan.tasks.add(task_id="strike-jam", assignees=[FPV])
    t.strike.target_id = TGT
    t.strike.aim_point.lat_deg = float(t_lat)
    t.strike.aim_point.lon_deg = float(t_lon)
    t.strike.aim_point.alt_m = 0.0

    sc = _make_fpv_scenario(plan=plan, ma_params={"lost_link_timeout_s": 2.0})
    h = Harness(sc, registry=_registry())
    v = h.rt.vehicles[FPV]

    # Heartbeat 수신 시작 (감시 활성화)
    _send_c2(h, c2_pb2.GcsHeartbeat(sequence=1))
    h.core.step(5)
    d_before = _dist_to(h, float(t_lat), float(t_lon))

    # 재밍 구역 진입: Heartbeat 중단, 10 s(> lost_link_timeout_s 2 s) 경과
    h.core.step(50 * 10)
    d_after = _dist_to(h, float(t_lat), float(t_lon))

    md = [(name, val) for _, name, val in v.ports.md.records]
    assert ("link_state", "lost") in md
    assert ("lost_link_action", "continue") in md
    # 선회로 빠지지 않고 표적 방향으로 계속 접근해야 함
    assert d_after < d_before - 200.0, f"FPV should continue dive during lost link: {d_before:.1f} -> {d_after:.1f}"
    h.rt.close()


def test_tc_agt_185_c2_retarget_and_cancel_to_loiter():
    """링크 생존 중 C2 TaskCommand로 표적 재지정(strike/move_to) 및 취소(cancel -> 배회 전환) 검증."""
    north_lat, north_lon = offset_geo(37.5, 127.0, 3000.0, 0.0)
    east_lat, east_lon = offset_geo(37.5, 127.0, 0.0, 3000.0)

    plan = mp_pb2.MissionPlan(plan_id="fpv-c2")
    t = plan.tasks.add(task_id="strike-a", assignees=[FPV])
    t.strike.target_id = "tgt-a"
    t.strike.aim_point.lat_deg = float(north_lat)
    t.strike.aim_point.lon_deg = float(north_lon)
    t.strike.aim_point.alt_m = 100.0

    sc = _make_fpv_scenario(plan=plan)
    h = Harness(sc, registry=_registry())
    v = h.rt.vehicles[FPV]

    # 1) 초기 표적(북쪽)으로 비행
    h.core.step(50 * 5)
    d_east_before = _dist_to(h, float(east_lat), float(east_lon))

    # 2) C2로 동쪽 표적으로 재지정
    retarget = c2_pb2.TaskCommand(task_id="strike-b", assignees=[FPV])
    retarget.strike.target_id = "tgt-b"
    retarget.strike.aim_point.lat_deg = float(east_lat)
    retarget.strike.aim_point.lon_deg = float(east_lon)
    retarget.strike.aim_point.alt_m = 100.0
    _send_c2(h, retarget)
    h.core.step(50 * 15)
    d_east_after = _dist_to(h, float(east_lat), float(east_lon))
    assert d_east_after < d_east_before - 200.0

    # 3) C2 cancel 전송 -> 즉시 배회(loiter) 전환 및 TaskStatus(CANCELLED) 보고
    statuses: list[c2_pb2.TaskStatus] = []
    h.bus.subscribe(keys.tx(FPV, keys.Iface.C2, "TaskStatus"), lambda s: statuses.append(
        c2_pb2.TaskStatus.FromString(link_pb2.LinkEnvelope.FromString(s.payload).payload)
    ))
    _send_c2(h, c2_pb2.TaskCommand(task_id="strike-b", assignees=[FPV], cancel=True))
    h.core.step(5)

    modes = [val for _, name, val in v.ports.md.records if name == "fpv_mode"]
    assert modes[-1] == "loiter"
    assert any(st.task_id == "strike-b" and st.state == common_pb2.COMMAND_STATE_CANCELLED for st in statuses)
    h.rt.close()

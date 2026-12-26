"""TC-AGT-171~177: C-2 알고리즘 핵심 고도화 단위 시험 (DEC-115~119, DEC-121, DEC-122)."""

import time

import numpy as np

from swarm.v1 import c2_pb2, common_pb2, entity_pb2, link_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_agent.testing import Harness, make_scenario, send_c2
from swarm_algorithms.common import CopFusion, in_wez, lawnmower_waypoints
from swarm_api import keys, protobuf_encoding
from swarm_api.geo import ned_offset, offset_geo

S = common_pb2


def _collect_c2(h: Harness, msg_name: str):
    out = []

    def _cb(s):
        env = link_pb2.LinkEnvelope.FromString(s.payload)
        if env.msg_type == f"swarm.v1.{msg_name}":
            cls = getattr(c2_pb2, msg_name)
            out.append((env.header.source, cls.FromString(env.payload)))

    h.bus.subscribe(f"swarm/*/tx/c2/{msg_name}", _cb)
    return out


def _collect_p2p(h: Harness, msg_name: str):
    out = []

    def _cb(s):
        env = link_pb2.LinkEnvelope.FromString(s.payload)
        if env.msg_type == f"swarm.v1.{msg_name}":
            cls = getattr(p2p_pb2, msg_name)
            out.append((env.header.source, cls.FromString(env.payload)))

    h.bus.subscribe(f"swarm/*/tx/p2p/{msg_name}", _cb)
    return out


def test_tc_agt_171_formation_raft_leader_reelection():
    """DEC-115: formation 리더 상실 시 남은 편대원들이 Raft 투표로 새 리더를 자동 재선출하고 LeaderUpdate·알림을 발행한다."""
    sc = make_scenario(3, "formation", course_deg=0.0)
    f = sc.mission_plan.formations.add(group_id="alpha", leader="uav-001",
                                       shape=c2_pb2.FORMATION_SHAPE_WEDGE, spacing_m=150.0)
    f.members.extend(["uav-001", "uav-002", "uav-003"])
    for e in sc.entities:
        if e.kind == entity_pb2.ENTITY_KIND_UAV:
            e.autonomy.ma_params["leader_timeout_s"] = 1.0
    h = Harness(sc)

    votes_req = _collect_p2p(h, "RaftVoteRequest")
    votes_resp = _collect_p2p(h, "RaftVoteResponse")
    updates = _collect_p2p(h, "LeaderUpdate")
    notifs = _collect_c2(h, "SystemNotification")

    h.run_s(0.6)
    assert h.rt.vehicles["uav-002"].ma.leader == "uav-001"

    # 리더 uav-001 상실 시뮬레이션: uav-001을 런타임에서 제외(더 이상 PeerStatus 송신 안 함)
    h.rt.vehicles["uav-001"].ma.cmd = None
    h.run_s(3.0)

    assert len(votes_req) >= 1
    assert len(votes_resp) >= 1
    new_leader_2 = h.rt.vehicles["uav-002"].ma.leader
    new_leader_3 = h.rt.vehicles["uav-003"].ma.leader
    assert new_leader_2 in ("uav-002", "uav-003")
    assert new_leader_2 == new_leader_3
    assert any(u.leader == new_leader_2 and u.term >= 2 for _, u in updates)
    assert any(n.kind == c2_pb2.NOTIFICATION_KIND_LEADER_CHANGED for _, n in notifs)


def test_tc_agt_172_lawnmower_and_multi_uav_strip_split():
    """DEC-116: Lawnmower 탐색 패턴과 다기체 자동 스트립 분할 배정이 겹치지 않게 구역을 나눈다."""
    lat0, lon0 = 37.0, 127.0
    area = common_pb2.Area()
    area.circle.center.lat_deg, area.circle.center.lon_deg = lat0, lon0
    area.circle.radius_m = 1200.0

    pts_a = lawnmower_waypoints(area, alt_m=500.0, swath_m=300.0, assignees=["uav-001", "uav-002"], entity_id="uav-001")
    pts_b = lawnmower_waypoints(area, alt_m=500.0, swath_m=300.0, assignees=["uav-001", "uav-002"], entity_id="uav-002")
    assert len(pts_a) >= 4 and len(pts_b) >= 4
    ea = [float(ned_offset(lat0, lon0, lat, lon)[1]) for lat, lon in pts_a]
    eb = [float(ned_offset(lat0, lon0, lat, lon)[1]) for lat, lon in pts_b]
    assert max(ea) < 0.0 and min(eb) > 0.0  # 서쪽·동쪽 스트립 완전 분리

    # 다각형 영역도 생성
    poly = common_pb2.Area()
    for dn, de in ((-800, -800), (800, -800), (800, 800), (-800, 800)):
        lat, lon = offset_geo(lat0, lon0, dn, de)
        poly.polygon.vertices.add(lat_deg=lat, lon_deg=lon)
    pts_p = lawnmower_waypoints(poly, alt_m=400.0, swath_m=350.0)
    assert len(pts_p) >= 6


def test_tc_agt_173_cop_fusion_and_auto_retarget():
    """DEC-117: CopFusion이 Detection과 TrackShare를 융합·만료하고 auto_retarget이 적 표적으로 자율 전환한다."""
    cop = CopFusion(expiry_s=10.0)
    d = ms_pb2.Detection(target_id="red-001", kind=entity_pb2.ENTITY_KIND_GROUND_TARGET, side=entity_pb2.SIDE_RED)
    d.header.sim_time_us = 1_000_000
    d.position.lat_deg, d.position.lon_deg = 37.0, 127.0
    cop.ingest_detection(d, "uav-001")

    ts = p2p_pb2.TrackShare(track_id="uav-002/red-001", target_id="red-001",
                            kind=entity_pb2.ENTITY_KIND_GROUND_TARGET, observed_time_us=2_000_000)
    ts.header.source = "uav-002"
    ts.position.lat_deg, ts.position.lon_deg = 37.001, 127.001
    cop.ingest_track_share(ts)

    tr = cop.get("red-001")
    assert tr is not None
    assert tr.side == entity_pb2.SIDE_RED   # TrackShare에 side가 없어도 Detection 진영 유지
    assert tr.sources == {"uav-001", "uav-002"}
    assert tr.lat == 37.001

    cop.prune(15_000_000)
    assert cop.get("red-001") is None

    # auto_retarget 실기동: waypoint 기체에 P2P TrackShare(ENTITY_KIND_TARGET) 주입 → 자율 TrackTask 전환
    sc = make_scenario(1, "waypoint", course_deg=0.0)
    uav = next(e for e in sc.entities if e.id == "uav-001")
    uav.autonomy.ma_params["auto_retarget"] = True
    h = Harness(sc)
    h.run_s(0.2)
    env = link_pb2.LinkEnvelope(msg_type="swarm.v1.TrackShare", payload=ts.SerializeToString(), rx_time_us=200_000)
    env.header.source = "uav-002"
    h.bus.put(keys.rx("uav-001", "p2p", "TrackShare"), env.SerializeToString(),
              protobuf_encoding("swarm.v1.LinkEnvelope"))
    h.run_s(0.4)
    cur = h.rt.vehicles["uav-001"].ma.pilot.tracker.current
    assert cur is not None and cur.WhichOneof("task") == "track" and cur.track.target_id == "red-001"


def test_tc_agt_174_group_assignment_dynamic_formation_and_flocking():
    """DEC-118: GroupAssignment(MA_PackageManagementCommand)가 formation/flocking 소속을 동적 갱신하고 상태를 보고한다."""
    sc = make_scenario(2, "formation", course_deg=0.0)
    h = Harness(sc)
    statuses = _collect_c2(h, "GroupAssignmentStatus")

    # 빈 멤버 거부
    bad = c2_pb2.GroupAssignment(group_id="bravo", command_id="cmd-bad",
                                 change_type=c2_pb2.PACKAGE_CHANGE_TYPE_FORM_NEW)
    send_c2(h.bus, "gcs-01", bad, ["uav-001"])
    h.run_s(0.2)
    assert any(st.command_id == "cmd-bad" and st.state == S.COMMAND_STATE_REJECTED for _, st in statuses)

    # 정상 편성
    ok = c2_pb2.GroupAssignment(group_id="bravo", members=["uav-001", "uav-002"], command_id="cmd-ok",
                                change_type=c2_pb2.PACKAGE_CHANGE_TYPE_FORM_NEW, leader="uav-002")
    send_c2(h.bus, "gcs-01", ok, ["uav-001", "uav-002"])
    h.run_s(0.2)
    assert h.rt.vehicles["uav-001"].ma.cmd.group_id == "bravo"
    assert h.rt.vehicles["uav-001"].ma.leader == "uav-002"
    assert any(st.command_id == "cmd-ok" and st.state == S.COMMAND_STATE_ACCEPTED for _, st in statuses)

    # Flocking 동적 그룹 변경
    scf = make_scenario(2, "flocking", course_deg=0.0)
    hf = Harness(scf)
    stf = _collect_c2(hf, "GroupAssignmentStatus")
    gf = c2_pb2.GroupAssignment(group_id="delta", members=["uav-001"], command_id="cmd-flk",
                                change_type=c2_pb2.PACKAGE_CHANGE_TYPE_JOIN)
    send_c2(hf.bus, "gcs-01", gf, ["uav-001"])
    hf.run_s(0.2)
    flock = next(iter(hf.rt._batches.values()))[0]
    assert flock.agents["uav-001"].group == "delta"
    assert any(st.command_id == "cmd-flk" and st.state == S.COMMAND_STATE_ACCEPTED for _, st in stf)


def test_tc_agt_175_payload_tasker_uses_dynamic_wez():
    """DEC-119: PayloadTasker가 수신한 WeaponEngagementZone(MA_WEZ)으로 사거리·방위 교전 가능 여부를 판정한다."""
    nav = vi_pb2.NavigationReport()
    nav.kinematics.position.lat_deg, nav.kinematics.position.lon_deg = 37.0, 127.0
    nav.kinematics.velocity_ned_mps.x = 30.0  # 진북(0 rad)

    wez = ms_pb2.WeaponEngagementZone(wez_id="wez-1", payload_id="agm1", fov_half_angle_rad=0.5)
    for az, rmin, rmax in ((-0.5, 400.0, 2000.0), (0.0, 400.0, 3500.0), (0.5, 400.0, 2000.0)):
        wez.range_minimum.add(azimuth_rad=az, range_m=rmin)
        wez.range_max_aero.add(azimuth_rad=az, range_m=rmax)

    # 정면 2500 m → WEZ 안
    assert in_wez(wez, nav, *offset_geo(37.0, 127.0, 2500.0, 0.0))
    # 정면 4000 m → Rmax 밖
    assert not in_wez(wez, nav, *offset_geo(37.0, 127.0, 4000.0, 0.0))
    # 정면 200 m → Rmin 미만
    assert not in_wez(wez, nav, *offset_geo(37.0, 127.0, 200.0, 0.0))
    # 동쪽 90° 1500 m → FOV 밖
    assert not in_wez(wez, nav, *offset_geo(37.0, 127.0, 0.0, 1500.0))


def test_tc_agt_176_flocking_100_uav_speed_and_determinism():
    """DEC-121: 100대 flocking이 peer_broadcast_hz와 NumPy 벡터화로 ≥ 2배속 및 결정성을 달성한다."""
    from swarm_algorithms.flocking import Flocking
    from swarm_api import AgentContext, NavBatch

    class _DummyC2:
        def inbox(self): return ()
        def send(self, msg): pass

    class _DummyVI:
        def __init__(self, nav): self._nav = nav
        def nav(self): return self._nav
        def capability(self): return vi_pb2.FlightCapability()
        def system_status(self): return None
        def command(self, cmd): self.last = cmd
        def command_status(self): return ()

    class _DummyMS:
        def loadout(self): return ms_pb2.StoreLoadout()
        def detections(self): return ()
        def command(self, msg): pass
        def activities(self): return ()

    class _DummyMP:
        def mission_plan(self): return None
        def route_plans(self): return ()
        def engagement_criteria(self): return None

    class _DummyP2P:
        def __init__(self): self.sent = 0
        def send(self, msg, to=None): self.sent += 1
        def inbox(self): return ()

    class _DummyMD:
        def record(self, name, value): pass

    class _Ports:
        def __init__(self, nav):
            self.c2, self.vi, self.ms, self.mp, self.p2p, self.md = (
                _DummyC2(), _DummyVI(nav), _DummyMS(), _DummyMP(), _DummyP2P(), _DummyMD()
            )

    n = 100
    ctxs = []
    lla = np.zeros((n, 3), dtype=np.float64)
    vel = np.zeros((n, 3), dtype=np.float64)
    for i in range(n):
        eid = f"uav-{i + 1:03d}"
        lat, lon = offset_geo(37.0, 127.0, (i // 10) * 120.0, (i % 10) * 120.0)
        lla[i] = (lat, lon, 1000.0)
        vel[i] = (20.0, 0.0, 0.0)
        nav = vi_pb2.NavigationReport()
        nav.header.source = eid
        nav.kinematics.position.lat_deg, nav.kinematics.position.lon_deg, nav.kinematics.position.alt_m = lat, lon, 1000.0
        nav.kinematics.velocity_ned_mps.x = 20.0
        ctxs.append(AgentContext(
            entity_id=eid, frame=0, sim_time_s=0.0, dt_s=0.02,
            ports=_Ports(nav),
            params={"peer_broadcast_hz": 5.0, "neighbor_radius_m": 600.0, "separation_m": 80.0,
                    "w_sep": 1.5, "w_align": 0.5, "w_coh": 0.02, "cruise_mps": 22.0,
                    "stale_s": 2.0, "goal_radius_m": 300.0, "hold_radius_m": 300.0, "wander_deg": 0.0},
            rng=np.random.default_rng(42 + i),
        ))
    batch = NavBatch(ids=[c.entity_id for c in ctxs], lat_lon_alt=lla, velocity_ned=vel,
                     valid=np.ones(n, dtype=bool))
    flk = Flocking()
    flk.on_init(ctxs)
    # 100대 각 기체에 25대 이웃이 채워진 밀집 군집 상태 시뮬레이션
    for i, c in enumerate(ctxs):
        ag = flk.agents[c.entity_id]
        for j in range(25):
            k = (i + j + 1) % n
            ag.table[ctxs[k].entity_id] = (lla[k, 0], lla[k, 1], 20.0, 0.0, 0)

    # 50프레임(모의 1.0 s) 벤치마크: ≥ 2배속 (벽시계 ≤ 0.5 s)
    t0 = time.perf_counter()
    for f in range(50):
        t_s = f * 0.02
        for c in ctxs:
            c.frame = f
            c.sim_time_s = t_s
        flk.on_step_batch(ctxs, batch)
    dt_wall = time.perf_counter() - t0
    realtime_factor = 1.0 / max(dt_wall, 1e-6)
    assert realtime_factor >= 2.0, f"100-UAV flocking realtime_factor={realtime_factor:.2f}x < 2.0x"
    # peer_broadcast_hz=5.0 → 50프레임(1s) 동안 기체당 약 5회(매 프레임 50회가 아님!)
    assert all(4 <= c.ports.p2p.sent <= 6 for c in ctxs)

    # 동일 시드 Harness 재실행 결정성 검증 (10대)
    sc = make_scenario(10, "flocking", course_deg=0.0)
    for e in sc.entities:
        if e.kind == entity_pb2.ENTITY_KIND_UAV:
            e.autonomy.ma_params["peer_broadcast_hz"] = 5.0
    h1 = Harness(sc)
    h1.core.step(50)
    h2 = Harness(sc)
    h2.core.step(50)
    pos1 = np.array([[b.lat, b.lon, b.alt] for _, b in sorted(h1.core.bodies.items())])
    pos2 = np.array([[b.lat, b.lon, b.alt] for _, b in sorted(h2.core.bodies.items())])
    assert np.array_equal(pos1, pos2)


def test_tc_agt_177_system_notifications_only_for_operational_events():
    """DEC-122: 작업 거부·취소·링크 상실/복구 시 SystemNotification이 발행되고 일반 수락/완료에는 발행되지 않는다."""
    sc = make_scenario(1, "waypoint", course_deg=0.0)
    uav = next(e for e in sc.entities if e.id == "uav-001")
    uav.autonomy.ma_params["lost_link_timeout_s"] = 0.5
    uav.autonomy.ma_params["lost_link_recover_hold_s"] = 0.0
    h = Harness(sc)
    notifs = _collect_c2(h, "SystemNotification")

    # 정상 작업 수락 → 알림 0건
    t_ok = c2_pb2.TaskCommand(task_id="ok-1", assignees=["uav-001"])
    t_ok.hold.duration_s = 100.0
    send_c2(h.bus, "gcs-01", t_ok, ["uav-001"])
    h.run_s(0.2)
    assert notifs == []

    # 작업 취소 → TASK_CANCELLED 알림 1건
    send_c2(h.bus, "gcs-01", c2_pb2.TaskCommand(task_id="ok-1", assignees=["uav-001"], cancel=True), ["uav-001"])
    h.run_s(0.2)
    assert any(n.kind == c2_pb2.NOTIFICATION_KIND_TASK_CANCELLED and n.related_id == "ok-1" for _, n in notifs)

    # 잘못된 작업 → TASK_REJECTED 알림 1건
    bad = c2_pb2.TaskCommand(task_id="bad-1", assignees=["uav-001"])
    bad.track.target_id = ""  # target_id 누락 → REJECTED
    send_c2(h.bus, "gcs-01", bad, ["uav-001"])
    h.run_s(0.2)
    assert any(n.kind == c2_pb2.NOTIFICATION_KIND_TASK_REJECTED and n.related_id == "bad-1" for _, n in notifs)

    # GCS Heartbeat → 상실 → 복구 알림
    send_c2(h.bus, "gcs-01", c2_pb2.GcsHeartbeat(sequence=1), ["uav-001"])
    h.run_s(0.8)
    assert any(n.kind == c2_pb2.NOTIFICATION_KIND_LINK_LOST for _, n in notifs)
    send_c2(h.bus, "gcs-01", c2_pb2.GcsHeartbeat(sequence=2), ["uav-001"])
    h.run_s(0.2)
    assert any(n.kind == c2_pb2.NOTIFICATION_KIND_LINK_RECOVERED for _, n in notifs)

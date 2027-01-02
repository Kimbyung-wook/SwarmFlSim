"""TC-AGT-198: MA 자율 재계획(auto_retarget / lost_link) PlanModificationRequest 발행 및 수신 처리 검증 (IMP-AGT-089, DEC-130)."""

from swarm.v1 import c2_pb2, common_pb2, entity_pb2, link_pb2, mp_pb2, ms_pb2, options_pb2
from swarm_agent.testing import Harness, make_scenario, send_c2
from swarm_api import keys, protobuf_encoding
from swarm_api.geo import offset_geo

S = common_pb2


def _send_mp(bus, gcs: str, msg, dst: list[str]) -> None:
    short = msg.DESCRIPTOR.name
    env = link_pb2.LinkEnvelope(
        header=common_pb2.Header(source=gcs, seq=1),
        dst=dst,
        iface=options_pb2.L1_INTERFACE_MP,
        msg_type=msg.DESCRIPTOR.full_name,
        payload=msg.SerializeToString(),
    )
    bus.put(keys.tx(gcs, keys.Iface.MP, short), env.SerializeToString(), protobuf_encoding("swarm.v1.LinkEnvelope"))


def test_tc_agt_198_auto_retarget_emits_plan_modification_request():
    """DEC-117 auto_retarget 발동 시 MA가 MP 포트로 PlanModificationRequest(source=AUTO_RETARGET)를 보고한다."""
    sc = make_scenario(
        1,
        "waypoint",
        ma_params={"auto_retarget": True, "auto_retarget_mode": "track"},
        course_deg=0.0,
        seed=41,
    )
    sc.engagement_criteria.hostile_sides.append(entity_pb2.SIDE_RED)
    sc.mission_plan.plan_id = "plan-retarget-test"
    h = Harness(sc)
    h.run_s(0.5)

    # 적 표적 탐지 주입 -> auto_retarget 발동
    det = ms_pb2.Detection(
        payload_id="cam0",
        target_id="tgt-red-1",
        kind=entity_pb2.ENTITY_KIND_GROUND_TARGET,
        side=entity_pb2.SIDE_RED,
    )
    det.header.frame = h.core.frame
    det.header.sim_time_us = h.core.frame * h.core.dt_us
    det.position.lat_deg, det.position.lon_deg = offset_geo(37.5, 128.0, 1200.0, 800.0)
    h.bus.put(keys.onboard("uav-001", "Detection"), det.SerializeToString(), protobuf_encoding("swarm.v1.Detection"))
    h.run_s(1.0)

    pmrs = [m for m in h.gcs_rx if isinstance(m, mp_pb2.PlanModificationRequest)]
    assert len(pmrs) >= 1
    req = pmrs[0]
    assert req.source == "AUTO_RETARGET"
    assert req.entity_id == "uav-001"
    assert req.plan_id == "plan-retarget-test"
    assert len(req.added_tasks) == 1
    assert req.added_tasks[0].WhichOneof("task") == "track"
    assert req.added_tasks[0].track.target_id == "tgt-red-1"


def test_tc_agt_198_lost_link_hold_emits_plan_modification_request():
    """DEC-078 링크 상실 선회 진입 시 MA가 MP 포트로 PlanModificationRequest(source=LOST_LINK)를 보고한다."""
    sc = make_scenario(
        1,
        "waypoint",
        ma_params={"lost_link_timeout_s": 1.0, "lost_link_policy": "hold_until_command"},
        course_deg=0.0,
        seed=42,
    )
    sc.mission_plan.plan_id = "plan-ll-test"
    h = Harness(sc)

    # 첫 Heartbeat 전달 후 링크 두절(1.2 s) -> lost-link hold 진입
    h.datalink.heartbeat("gcs-01", ["uav-001"], rx_time_us=0, sequence=1)
    h.run_s(0.2)
    h.run_s(1.4)

    pmrs = [m for m in h.gcs_rx if isinstance(m, mp_pb2.PlanModificationRequest) and m.source == "LOST_LINK"]
    assert len(pmrs) == 1
    assert pmrs[0].entity_id == "uav-001"
    assert pmrs[0].plan_id == "plan-ll-test"
    assert "lost" in pmrs[0].reason.lower()


def test_tc_agt_198_inbound_plan_modification_request_apply_and_reject():
    """외부 PlanModificationRequest 수신 시 취소·추가 작업 적용 후 PlanModificationStatus(COMPLETED/REJECTED) 회신."""
    sc = make_scenario(1, "waypoint", course_deg=0.0, seed=43)
    sc.mission_plan.plan_id = "plan-in-test"
    h = Harness(sc)

    # 초기 Hold 작업 부여
    hold_t = c2_pb2.TaskCommand(task_id="t-hold-1", assignees=["uav-001"])
    hold_t.hold.radius_m = 400.0
    send_c2(h.bus, "gcs-01", hold_t, ["uav-001"])
    h.run_s(0.5)
    assert S.COMMAND_STATE_ACCEPTED in h.task_states("t-hold-1")

    # 1) 유효한 PlanModificationRequest: t-hold-1 취소 + t-move-new 추가 -> COMPLETED
    lat2, lon2 = offset_geo(37.5, 128.0, 2000.0, 2000.0)
    add_t = c2_pb2.TaskCommand(task_id="t-move-new", assignees=["uav-001"])
    add_t.move_to.destination.lat_deg = lat2
    add_t.move_to.destination.lon_deg = lon2
    add_t.move_to.destination.alt_m = 500.0
    pmr_ok = mp_pb2.PlanModificationRequest(
        request_id="pmr-op-1",
        plan_id="plan-in-test",
        entity_id="uav-001",
        source="OPERATOR",
        reason="replace hold with move_to",
        added_tasks=[add_t],
        cancelled_task_ids=["t-hold-1"],
    )
    _send_mp(h.bus, "gcs-01", pmr_ok, ["uav-001"])
    # 같은 request_id 중복 재전송 -> 터미널 중복 발행 금지 확인 (DEC-130)
    _send_mp(h.bus, "gcs-01", pmr_ok, ["uav-001"])
    h.run_s(0.6)

    assert S.COMMAND_STATE_CANCELLED in h.task_states("t-hold-1")
    assert S.COMMAND_STATE_ACCEPTED in h.task_states("t-move-new")
    st_ok = [m for m in h.gcs_rx if isinstance(m, mp_pb2.PlanModificationStatus) and m.request_id == "pmr-op-1"]
    assert len(st_ok) == 1
    assert st_ok[0].state == S.COMMAND_STATE_COMPLETED

    # 2) 잘못된 작업(범위 밖 위도)이 포함된 요청 -> REJECTED
    bad_t = c2_pb2.TaskCommand(task_id="t-bad-1", assignees=["uav-001"])
    bad_t.move_to.destination.lat_deg = 999.0
    bad_t.move_to.destination.lon_deg = 128.0
    bad_t.move_to.destination.alt_m = 500.0
    pmr_bad = mp_pb2.PlanModificationRequest(
        request_id="pmr-op-bad",
        plan_id="plan-in-test",
        entity_id="uav-001",
        source="OPERATOR",
        reason="invalid destination",
        added_tasks=[bad_t],
    )
    _send_mp(h.bus, "gcs-01", pmr_bad, ["uav-001"])
    h.run_s(0.5)

    st_bad = [m for m in h.gcs_rx if isinstance(m, mp_pb2.PlanModificationStatus) and m.request_id == "pmr-op-bad"]
    assert len(st_bad) == 1
    assert st_bad[0].state == S.COMMAND_STATE_REJECTED
    assert st_bad[0].reason

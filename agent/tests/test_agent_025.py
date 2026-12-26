"""TC-AGT-165~167: 계약 0.25.0 Agent 런타임 연동 검증 (DEC-115, DEC-118, DEC-119, DEC-122)."""

from swarm.v1 import c2_pb2, common_pb2, link_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_agent.testing import Harness, make_scenario
from swarm_api import keys, protobuf_encoding

A = "uav-001"
B = "uav-002"


def _put_onboard(h: Harness, eid: str, msg, frame: int) -> None:
    msg.header.source = eid
    msg.header.frame = frame
    msg.header.sim_time_us = frame * 20_000
    h.bus.put(keys.onboard(eid, msg.DESCRIPTOR.name), msg.SerializeToString(),
              protobuf_encoding(msg.DESCRIPTOR.full_name))


def test_tc_agt_165_wez_onboard_to_ms_and_gcs():
    """DEC-119: onboard/<id>/WeaponEngagementZone가 MSPort.activities()와 GCS tx/ms/WeaponEngagementZone로 전달된다."""
    h = Harness(make_scenario(1, "hold"))
    tx_wez: list[ms_pb2.WeaponEngagementZone] = []

    def _on_tx(s):
        env = link_pb2.LinkEnvelope.FromString(s.payload)
        if env.msg_type == "swarm.v1.WeaponEngagementZone":
            tx_wez.append(ms_pb2.WeaponEngagementZone.FromString(env.payload))

    h.bus.subscribe(keys.tx(A, "ms", "WeaponEngagementZone"), _on_tx)

    wez = ms_pb2.WeaponEngagementZone(
        wez_id="wez-uav-001-agm1",
        payload_id="agm1",
        time_to_release_s=2.5,
        fov_half_angle_rad=0.5,
    )
    wez.range_max_aero.add(azimuth_rad=0.0, range_m=6000.0)
    wez.range_minimum.add(azimuth_rad=0.0, range_m=400.0)
    _put_onboard(h, A, wez, frame=0)

    # ONBOARD_LAG_DEFAULT = 2 → tick 2에 적용 및 보고
    h.core.step(3)
    assert len(tx_wez) == 1
    assert tx_wez[0].wez_id == "wez-uav-001-agm1"
    assert tx_wez[0].payload_id == "agm1"
    assert tx_wez[0].range_max_aero[0].range_m == 6000.0


def test_tc_agt_166_fault_system_status_emits_notification():
    """DEC-122: SystemStatus가 DEGRADED/FAILED로 전이하면 SystemNotification(FAULT)을 1회 발행한다."""
    h = Harness(make_scenario(1, "hold"))
    notifs: list[c2_pb2.SystemNotification] = []

    def _on_notif(s):
        env = link_pb2.LinkEnvelope.FromString(s.payload)
        if env.msg_type == "swarm.v1.SystemNotification":
            notifs.append(c2_pb2.SystemNotification.FromString(env.payload))

    h.bus.subscribe(keys.tx(A, "c2", "SystemNotification"), _on_notif)

    # 정상 상태는 알림 없음
    _put_onboard(h, A, vi_pb2.SystemStatus(health=vi_pb2.HEALTH_NOMINAL, energy_frac=1.0), frame=0)
    h.core.step(2)
    assert notifs == []

    # 엔진 고장 전이 → WARNING 1회
    st = vi_pb2.SystemStatus(health=vi_pb2.HEALTH_FAILED, energy_frac=0.8)
    st.subsystems.add(name="engine", health=vi_pb2.HEALTH_FAILED)
    _put_onboard(h, A, st, frame=2)
    h.core.step(2)
    assert len(notifs) == 1
    assert notifs[0].kind == c2_pb2.NOTIFICATION_KIND_FAULT
    assert notifs[0].severity == c2_pb2.NOTIFICATION_SEVERITY_WARNING
    assert notifs[0].related_id == "engine"
    assert list(notifs[0].subject_ids) == [A]

    # 동일 고장 반복 보고에는 중복 발행하지 않는다
    _put_onboard(h, A, st, frame=4)
    h.core.step(2)
    assert len(notifs) == 1


def test_tc_agt_167_raft_and_group_status_routing():
    """DEC-115, DEC-118: P2P Raft 메시지와 C2 GroupAssignmentStatus가 정상 송수신·디코드된다."""
    h = Harness(make_scenario(2, "hold"))
    tx_p2p: list[tuple[str, str]] = []
    tx_c2: list[str] = []

    h.bus.subscribe(f"swarm/{A}/tx/p2p/**", lambda s: tx_p2p.append((s.key, link_pb2.LinkEnvelope.FromString(s.payload).msg_type)))
    h.bus.subscribe(f"swarm/{A}/tx/c2/**", lambda s: tx_c2.append(link_pb2.LinkEnvelope.FromString(s.payload).msg_type))

    va = h.rt.vehicles[A]
    va.ports.p2p.send(p2p_pb2.RaftVoteRequest(request_id="r1", group_id="alpha", candidate=A, term=2), [B])
    va.ports.p2p.send(p2p_pb2.RaftVoteResponse(request_id="r1", group_id="alpha", term=2, vote_granted=True,
                                               state=common_pb2.COMMAND_STATE_COMPLETED), [B])
    va.ports.p2p.send(p2p_pb2.RaftAppendEntries(request_id="ae1", group_id="alpha", leader=A, term=2), [B])
    va.ports.c2.send(c2_pb2.GroupAssignmentStatus(command_id="g1", group_id="alpha",
                                                  state=common_pb2.COMMAND_STATE_ACCEPTED))

    assert [t for _, t in tx_p2p] == [
        "swarm.v1.RaftVoteRequest",
        "swarm.v1.RaftVoteResponse",
        "swarm.v1.RaftAppendEntries",
    ]
    assert "swarm.v1.GroupAssignmentStatus" in tx_c2

"""TC-API-010/011/013/014/015/019/020/021/022: 모의 시각 기준 RunSpec.epoch_utc_us (DEC-098) 및 계약 0.25.0~0.32.0 스키마 검증"""
import swarm_api
from swarm.v1 import c2_pb2, common_pb2, entity_pb2, fa_pb2, link_pb2, mp_pb2, ms_pb2, options_pb2, p2p_pb2, sim_pb2, vi_pb2


def test_contract_version():
    assert swarm_api.CONTRACT_VERSION == "0.32.0"


def test_epoch_field_roundtrip_and_default():
    sc = sim_pb2.Scenario()
    assert sc.run.epoch_utc_us == 0  # 0 = 비어 있음, Core가 적재 때 채움
    sc.run.epoch_utc_us = 1_767_225_600_000_000  # 2026-01-01T00:00:00Z
    back = sim_pb2.Scenario.FromString(sc.SerializeToString())
    assert back.run.epoch_utc_us == 1_767_225_600_000_000


def test_contract_025_std_messages_and_options():
    expected = {
        p2p_pb2.RaftVoteRequest: "MA_RaftVoteRequest",
        p2p_pb2.RaftVoteResponse: "MA_RaftVoteRequestStatus",
        p2p_pb2.RaftAppendEntries: "MA_RaftAppendEntriesRequest",
        c2_pb2.GroupAssignment: "MA_PackageManagementCommand",
        c2_pb2.GroupAssignmentStatus: "MA_PackageManagementCommandStatus",
        c2_pb2.SystemNotification: "MA_SystemNotification",
        ms_pb2.WeaponEngagementZone: "MA_WEZ",
    }
    for cls, uci_name in expected.items():
        opts = cls.DESCRIPTOR.GetOptions()
        assert opts.Extensions[options_pb2.uci_name] == uci_name
        assert opts.Extensions[options_pb2.mapping] == options_pb2.MAPPING_CLASS_STD

    sa = ms_pb2.StrikeActivity(payload_id="wpn-1", weapon_entity="wpn-uav-001-01", time_to_impact_s=12.5)
    assert sa.HasField("time_to_impact_s")
    assert sa.time_to_impact_s == 12.5


def test_contract_026_kinematic_acceleration():
    ks = entity_pb2.KinematicState()
    assert not ks.HasField("acceleration_ned_mps2")
    assert (ks.acceleration_ned_mps2.x, ks.acceleration_ned_mps2.y, ks.acceleration_ned_mps2.z) == (0.0, 0.0, 0.0)

    nav = vi_pb2.NavigationReport()
    nav.kinematics.acceleration_ned_mps2.x = 1.25
    nav.kinematics.acceleration_ned_mps2.y = -3.5
    nav.kinematics.acceleration_ned_mps2.z = 0.5
    back = vi_pb2.NavigationReport.FromString(nav.SerializeToString())
    assert back.kinematics.HasField("acceleration_ned_mps2")
    assert back.kinematics.acceleration_ned_mps2.x == 1.25
    assert back.kinematics.acceleration_ned_mps2.y == -3.5
    assert back.kinematics.acceleration_ned_mps2.z == 0.5


def test_contract_027_deployed_fpv_and_stowed():
    """TC-API-014: 계약 0.27.0 PayloadSpec.deployed_* 및 EntitySpec.stowed/carrier_* 직렬화·하위호환 (DEC-138)"""
    # 미설정 시 기존 fire-and-forget 및 일반 엔티티 100% 하위 호환
    legacy_pay = entity_pb2.PayloadSpec(id="fpv0", type="fpv", profile="generic", count=2)
    assert not legacy_pay.HasField("deployed_autonomy")
    assert legacy_pay.deployed_link_profile == ""
    assert legacy_pay.deployed_dynamics == entity_pb2.DYNAMICS_KIND_UNSPECIFIED
    assert legacy_pay.deployed_airframe == ""
    assert len(legacy_pay.deployed_payloads) == 0

    legacy_ent = entity_pb2.EntitySpec(id="uav-001", kind=entity_pb2.ENTITY_KIND_UAV)
    assert legacy_ent.stowed is False
    assert legacy_ent.carrier_entity == ""
    assert legacy_ent.carrier_payload_id == ""

    # deployed_* 설정 및 stowed 예약 슬롯 왕복 직렬화
    pay = entity_pb2.PayloadSpec(
        id="bay1",
        type="fpv",
        profile="generic",
        count=2,
        deployed_autonomy=entity_pb2.AutonomySpec(ma_plugin="waypoint", fa_plugin="default"),
        deployed_link_profile="fpv_default",
        deployed_dynamics=entity_pb2.DYNAMICS_KIND_DOF3,
        deployed_airframe="skywalker_x8",
        deployed_payloads=[entity_pb2.PayloadSpec(id="cam0", type="camera", profile="eo_wide")],
    )
    pay_back = entity_pb2.PayloadSpec.FromString(pay.SerializeToString())
    assert pay_back.HasField("deployed_autonomy")
    assert pay_back.deployed_autonomy.ma_plugin == "waypoint"
    assert pay_back.deployed_link_profile == "fpv_default"
    assert pay_back.deployed_dynamics == entity_pb2.DYNAMICS_KIND_DOF3
    assert pay_back.deployed_airframe == "skywalker_x8"
    assert len(pay_back.deployed_payloads) == 1
    assert pay_back.deployed_payloads[0].id == "cam0"

    slot = entity_pb2.EntitySpec(
        id="wpn-uav-001-01",
        kind=entity_pb2.ENTITY_KIND_FPV,
        side=entity_pb2.SIDE_BLUE,
        dynamics=entity_pb2.DYNAMICS_KIND_DOF3,
        airframe="skywalker_x8",
        stowed=True,
        carrier_entity="uav-001",
        carrier_payload_id="bay1",
    )
    slot_back = entity_pb2.EntitySpec.FromString(slot.SerializeToString())
    assert slot_back.stowed is True
    assert slot_back.carrier_entity == "uav-001"
    assert slot_back.carrier_payload_id == "bay1"


def test_contract_028_dms_uci_also_and_agent_state():
    """TC-API-015: 계약 0.28.0 DMS·uci_also·AgentStateSnapshot·SIM_CTRL_AGENT_STATE 검증 (DEC-141)"""
    assert swarm_api.keys.SIM_CTRL_AGENT_STATE == "sim/ctrl/agent_state"

    # vi.proto uci_also 확장 확인
    assert list(vi_pb2.NavigationReport.DESCRIPTOR.GetOptions().Extensions[options_pb2.uci_also]) == [
        "MA_PositionReport",
        "PositionReport",
    ]
    assert list(vi_pb2.FlightCapability.DESCRIPTOR.GetOptions().Extensions[options_pb2.uci_also]) == [
        "MA_FlightCapabilityStatus",
    ]
    assert list(vi_pb2.SystemStatus.DESCRIPTOR.GetOptions().Extensions[options_pb2.uci_also]) == [
        "SubsystemStatus",
    ]

    # c2.proto DataPayloadTx / DataPayloadRx 옵션 및 왕복 직렬화
    for cls, uci_name in (
        (c2_pb2.DataPayloadTx, "MA_TxDataPayloadCommand"),
        (c2_pb2.DataPayloadRx, "MA_RxDataPayload"),
    ):
        opts = cls.DESCRIPTOR.GetOptions()
        assert opts.Extensions[options_pb2.uci_name] == uci_name
        assert opts.Extensions[options_pb2.mapping] == options_pb2.MAPPING_CLASS_STD
        assert opts.Extensions[options_pb2.l1] == options_pb2.L1_INTERFACE_C2

    dtx = c2_pb2.DataPayloadTx(
        header=common_pb2.Header(source="uav-001", sim_time_us=1000, seq=1),
        command_id="cmd-dms-1",
        content_type="application/octet-stream",
        payload=b"hello-dms",
        destinations=["gcs-01"],
        summary="status-blob",
    )
    dtx_back = c2_pb2.DataPayloadTx.FromString(dtx.SerializeToString())
    assert dtx_back.command_id == "cmd-dms-1"
    assert dtx_back.content_type == "application/octet-stream"
    assert dtx_back.payload == b"hello-dms"
    assert list(dtx_back.destinations) == ["gcs-01"]
    assert dtx_back.summary == "status-blob"

    drx = c2_pb2.DataPayloadRx(
        header=common_pb2.Header(source="gcs-01", sim_time_us=2000, seq=2),
        payload_id="pay-dms-1",
        originator="gcs-01",
        content_type="text/plain",
        payload=b"ack",
        summary="rx-blob",
    )
    drx_back = c2_pb2.DataPayloadRx.FromString(drx.SerializeToString())
    assert drx_back.payload_id == "pay-dms-1"
    assert drx_back.originator == "gcs-01"
    assert drx_back.content_type == "text/plain"
    assert drx_back.payload == b"ack"
    assert drx_back.summary == "rx-blob"

    # sim.proto AgentStateSnapshot 옵션 및 왕복 직렬화
    snap_opts = sim_pb2.AgentStateSnapshot.DESCRIPTOR.GetOptions()
    assert snap_opts.Extensions[options_pb2.mapping] == options_pb2.MAPPING_CLASS_SIM
    snap = sim_pb2.AgentStateSnapshot(
        envelopes=[
            link_pb2.LinkEnvelope(
                header=common_pb2.Header(source="uav-001", sim_time_us=3000, seq=3),
                msg_type="swarm.v1.TaskStatus",
            )
        ]
    )
    snap_back = sim_pb2.AgentStateSnapshot.FromString(snap.SerializeToString())
    assert len(snap_back.envelopes) == 1
    assert snap_back.envelopes[0].header.source == "uav-001"
    assert snap_back.envelopes[0].msg_type == "swarm.v1.TaskStatus"


def test_contract_029_plan_modification():
    """TC-API-019: 계약 0.29.0 PlanModificationRequest / PlanModificationStatus STD 옵션 및 왕복 직렬화 (DEC-130)."""
    for cls, uci_name in (
        (mp_pb2.PlanModificationRequest, "MA_PlanModificationRequest"),
        (mp_pb2.PlanModificationStatus, "MA_PlanModificationRequestStatus"),
    ):
        opts = cls.DESCRIPTOR.GetOptions()
        assert opts.Extensions[options_pb2.uci_name] == uci_name
        assert opts.Extensions[options_pb2.mapping] == options_pb2.MAPPING_CLASS_STD
        assert opts.Extensions[options_pb2.l1] == options_pb2.L1_INTERFACE_MP

    req = mp_pb2.PlanModificationRequest(
        header=common_pb2.Header(source="uav-001", sim_time_us=4000, seq=1),
        request_id="pmr-001",
        plan_id="plan-001",
        entity_id="uav-001",
        source="AUTO_RETARGET",
        reason="auto retarget to tgt-001",
        added_tasks=[
            c2_pb2.TaskCommand(
                task_id="t-retarget-1",
                assignees=["uav-001"],
                track=c2_pb2.TrackTask(target_id="tgt-001"),
            )
        ],
        cancelled_task_ids=["t-search-1"],
    )
    req_back = mp_pb2.PlanModificationRequest.FromString(req.SerializeToString())
    assert req_back.request_id == "pmr-001"
    assert req_back.plan_id == "plan-001"
    assert req_back.entity_id == "uav-001"
    assert req_back.source == "AUTO_RETARGET"
    assert req_back.reason == "auto retarget to tgt-001"
    assert len(req_back.added_tasks) == 1
    assert req_back.added_tasks[0].task_id == "t-retarget-1"
    assert list(req_back.cancelled_task_ids) == ["t-search-1"]

    st = mp_pb2.PlanModificationStatus(
        header=common_pb2.Header(source="uav-001", sim_time_us=4100, seq=2),
        request_id="pmr-001",
        plan_id="plan-001",
        entity_id="uav-001",
        state=common_pb2.COMMAND_STATE_COMPLETED,
        reason="applied",
    )
    st_back = mp_pb2.PlanModificationStatus.FromString(st.SerializeToString())
    assert st_back.request_id == "pmr-001"
    assert st_back.plan_id == "plan-001"
    assert st_back.entity_id == "uav-001"
    assert st_back.state == common_pb2.COMMAND_STATE_COMPLETED
    assert st_back.reason == "applied"


def test_contract_030_link_stats_aggregate():
    """TC-API-020: 계약 0.30.0 LinkStatsAggregate / EntityLinkStats / PairLinkStats 및 link/stats/aggregate 키 검증."""
    assert swarm_api.keys.LINK_STATS_AGGREGATE == "link/stats/aggregate"
    opts = link_pb2.LinkStatsAggregate.DESCRIPTOR.GetOptions()
    assert opts.Extensions[options_pb2.mapping] == options_pb2.MAPPING_CLASS_SIM

    agg = link_pb2.LinkStatsAggregate(
        header=common_pb2.Header(source="datalink-0", sim_time_us=1_000_000, frame=50, seq=1),
        window_us=1_000_000,
        total_tx_packets=100,
        total_delivered=250,
        total_dropped=15,
        total_drop_by_reason={int(link_pb2.DROP_REASON_JAMMED): 10, int(link_pb2.DROP_REASON_NO_LOS): 5},
        global_latency_p50_ms=8.5,
        global_latency_p95_ms=24.0,
        entities=[
            link_pb2.EntityLinkStats(
                entity_id="uav-001",
                tx_packets=10,
                delivered_outcomes=25,
                dropped_outcomes=2,
                tx_bytes=1200,
                drop_by_reason={int(link_pb2.DROP_REASON_JAMMED): 2},
                latency_p50_ms=7.0,
                latency_p95_ms=19.5,
                queue_depth_max=3,
            )
        ],
        hot_pairs=[
            link_pb2.PairLinkStats(
                src="uav-001",
                dst="uav-002",
                delivered=8,
                dropped=2,
                top_drop_reason=link_pb2.DROP_REASON_JAMMED,
                latency_p95_ms=22.0,
                snr_db_avg=14.5,
            )
        ],
    )
    back = link_pb2.LinkStatsAggregate.FromString(agg.SerializeToString())
    assert back.window_us == 1_000_000
    assert back.total_tx_packets == 100 and back.total_delivered == 250 and back.total_dropped == 15
    assert back.total_drop_by_reason[int(link_pb2.DROP_REASON_JAMMED)] == 10
    assert len(back.entities) == 1 and back.entities[0].entity_id == "uav-001"
    assert len(back.hot_pairs) == 1 and back.hot_pairs[0].top_drop_reason == link_pb2.DROP_REASON_JAMMED


def test_contract_031_external_dynamics_and_state():
    """TC-API-021: 계약 0.31.0 DYNAMICS_KIND_EXTERNAL 및 ExternalState / onboard/<id>/ExternalState 키 검증 (DEC-145)."""
    assert entity_pb2.DYNAMICS_KIND_EXTERNAL == 7
    assert swarm_api.keys.EXTERNAL_STATE_ALL == "onboard/*/ExternalState"
    assert swarm_api.keys.external_state("uav-001") == "onboard/uav-001/ExternalState"

    opts = fa_pb2.ExternalState.DESCRIPTOR.GetOptions()
    assert opts.Extensions[options_pb2.mapping] == options_pb2.MAPPING_CLASS_SIM

    es = fa_pb2.ExternalState(
        header=common_pb2.Header(source="uav-001", sim_time_us=100_000, frame=5, seq=1),
        kinematics=entity_pb2.KinematicState(
            position=common_pb2.Geodetic(lat_deg=37.5, lon_deg=127.0, alt_m=150.0),
            velocity_ned_mps=common_pb2.Vec3(x=15.0, y=2.0, z=-0.5),
            attitude=common_pb2.Quaternion(w=1.0, x=0.0, y=0.0, z=0.0),
        ),
        energy_frac=0.82,
        armed=True,
    )
    back = fa_pb2.ExternalState.FromString(es.SerializeToString())
    assert back.header.source == "uav-001"
    assert back.kinematics.position.alt_m == 150.0
    assert back.kinematics.velocity_ned_mps.x == 15.0
    assert back.energy_frac == 0.82
    assert back.armed is True


def test_contract_032_dof6_fighter_dynamics():
    """TC-API-022: 계약 0.32.0 DYNAMICS_KIND_DOF6_FIGHTER = 8 직렬화 검증 (DEC-146, IMP-API-038)."""
    assert entity_pb2.DYNAMICS_KIND_DOF6_FIGHTER == 8
    spec = entity_pb2.EntitySpec(
        id="blue-1",
        kind=entity_pb2.ENTITY_KIND_UAV,
        side=entity_pb2.SIDE_BLUE,
        dynamics=entity_pb2.DYNAMICS_KIND_DOF6_FIGHTER,
        airframe="f16",
    )
    back = entity_pb2.EntitySpec.FromString(spec.SerializeToString())
    assert back.dynamics == entity_pb2.DYNAMICS_KIND_DOF6_FIGHTER
    assert back.airframe == "f16"

"""TC-GW-087~091: 계약 0.28.0 Gateway 보강 단위 시험 (IMP-GW-052~056, DEC-141)."""
from __future__ import annotations

import datetime as dt
import uuid

import pytest
from lxml import etree
from swarm.v1 import c2_pb2, common_pb2, entity_pb2, link_pb2, options_pb2, sim_pb2, vi_pb2
from swarm_api import InMemoryBus, keys
from swarm_api.bus import Sample, protobuf_encoding

import swarm_gateway.__main__ as cli
from swarm_gateway.envelope import TX
from swarm_gateway.gateway import Gateway, GatewayConfig
from swarm_gateway.lacal import uci_timestamp
import samples as S


# ---------------------------------------------------------------------- TC-GW-087 (IMP-GW-052)
def test_tc_gw_087_lacal_profile_oms_da_cal_defaults_and_overrides():
    """--lacal-profile oms-da-cal 자동 적용 및 명시적 CLI 인자 우선."""
    p = cli.build_parser()

    # default 프로파일은 기존 동작 유지
    a_def = p.parse_args(["--gcs", "gcs-01"])
    assert a_def.lacal_profile == "default"
    assert a_def.envelope == "on"
    assert a_def.inbound_topic == ""
    assert a_def.lacal_admin == ""

    # oms-da-cal 프로파일: 미지정 시 envelope=on, inbound_topic=<prefix>.c2.in, lacal_admin=none
    a_oms = p.parse_args(["--gcs", "gcs-01", "--lacal-profile", "oms-da-cal", "--topic-prefix", "my"])
    assert a_oms.envelope == "on"
    assert a_oms.inbound_topic == "my.c2.in"
    assert a_oms.lacal_admin == "none"

    # 명시적 인자가 프로파일 기본값보다 우선
    a_ovr = p.parse_args([
        "--gcs", "gcs-01",
        "--lacal-profile", "oms-da-cal",
        "--envelope", "off",
        "--inbound-topic", "custom.in",
        "--lacal-admin", "ws://127.0.0.1:9999",
        "--rbac-enforce",
    ])
    assert a_ovr.envelope == "off"
    assert a_ovr.inbound_topic == "custom.in"
    assert a_ovr.lacal_admin == "ws://127.0.0.1:9999"
    assert cli.gateway_config(a_ovr).rbac_enforce is True


# ---------------------------------------------------------------------- TC-GW-088 (IMP-GW-053)
def test_tc_gw_088_status_and_capability_uci_also_exports(codec):
    """PositionReport · MA_FlightCapabilityStatus · SubsystemStatus(다중) XSD 검증 및 retain/latest 분리."""
    sent: list[tuple[str, dict]] = []
    bus = InMemoryBus()
    gw = Gateway(bus, GatewayConfig(gcs="gcs-01", agent_state_query_attempts=0), codec=codec,
                 sink=lambda t, o: sent.append((t, o)))

    # 1) NavigationReport → MA_NavigationReport + MA_PositionReport + PositionReport
    nav = vi_pb2.NavigationReport(
        header=common_pb2.Header(source="uav-001", sim_time_us=1_000_000, seq=1),
        kinematics=entity_pb2.KinematicState(
            position=common_pb2.Geodetic(lat_deg=37.5, lon_deg=127.0, alt_m=500.0),
            velocity_ned_mps=common_pb2.Vec3(x=20.0, y=5.0, z=0.0),
        ),
        position_sigma_m=2.0,
    )
    out_nav = gw.handle_rx(S.rx_key(nav), S.envelope(nav).SerializeToString())
    assert out_nav.status == "exported"
    also_names = [a.uci_name for a in out_nav.also if a.status == "exported"]
    assert set(also_names) == {"MA_PositionReport", "PositionReport"}
    pos_msgs = [o for _, o in sent if "PositionReport" in o]
    assert len(pos_msgs) == 1
    assert codec.to_xml_bytes(pos_msgs[0])

    # 2) FlightCapability → MA_FlightCapability + MA_FlightCapabilityStatus
    sent.clear()
    cap = vi_pb2.FlightCapability(
        header=common_pb2.Header(source="uav-001", sim_time_us=2_000_000, seq=2),
        min_speed_mps=10.0, max_speed_mps=35.0, supports_hsa=True, supports_waypoint=True,
    )
    out_cap = gw.handle_rx(S.rx_key(cap), S.envelope(cap).SerializeToString())
    assert out_cap.status == "exported"
    assert [a.uci_name for a in out_cap.also] == ["MA_FlightCapabilityStatus"]
    assert out_cap.also[0].status == "exported"
    cap_st = [o for _, o in sent if "MA_FlightCapabilityStatus" in o][0]
    assert cap_st["MA_FlightCapabilityStatus"]["MessageData"]["CapabilityStatus"][0]["AvailabilityInfo"]["Availability"] == "AVAILABLE"

    # 3) SystemStatus (3 subsystems) → SystemStatus + 3 SubsystemStatus, retain/latest 개별 유지
    sent.clear()
    st = vi_pb2.SystemStatus(
        header=common_pb2.Header(source="uav-001", sim_time_us=3_000_000, seq=3),
        health=vi_pb2.HEALTH_DEGRADED,
        energy_frac=0.8,
        subsystems=[
            vi_pb2.SubsystemStatus(name="engine", health=vi_pb2.HEALTH_NOMINAL),
            vi_pb2.SubsystemStatus(name="nav", health=vi_pb2.HEALTH_DEGRADED),
            vi_pb2.SubsystemStatus(name="link", health=vi_pb2.HEALTH_FAILED),
        ],
    )
    out_st = gw.handle_rx(S.rx_key(st), S.envelope(st).SerializeToString())
    assert out_st.status == "exported"
    assert out_st.also[0].status == "exported"
    sub_msgs = [o for _, o in sent if "SubsystemStatus" in o]
    assert len(sub_msgs) == 3
    states_by_model = {
        m["SubsystemStatus"]["MessageData"]["About"]["Model"]: m["SubsystemStatus"]["MessageData"]["SubsystemState"]
        for m in sub_msgs
    }
    assert states_by_model == {"engine": "OPERATE", "nav": "DEGRADED", "link": "OFF"}
    assert len(gw.retained.latest("SubsystemStatus", "swarm.vi")) == 3
    assert len(gw.latest.latest({"SubsystemStatus"})) == 3

    # 4) SystemStatus (subsystems 비어 있음) → 오류 없이 SubsystemStatus 생략
    sent.clear()
    st_empty = vi_pb2.SystemStatus(
        header=common_pb2.Header(source="uav-002", sim_time_us=4_000_000, seq=1),
        health=vi_pb2.HEALTH_NOMINAL,
    )
    out_empty = gw.handle_rx(S.rx_key(st_empty), S.envelope(st_empty).SerializeToString())
    assert out_empty.status == "exported"
    assert out_empty.also[0].status == "skipped_empty"
    assert not [o for _, o in sent if "SubsystemStatus" in o]
    assert gw.counters["invalid"] == 0


# ---------------------------------------------------------------------- TC-GW-089 (IMP-GW-054)
def test_tc_gw_089_data_payload_tx_and_no_double_wrap(codec):
    """DataPayloadTx → MA_TxDataPayloadCommand 변환, 내부 MA_SystemNotification XSD 통과, 이중 봉투 방지."""
    sent: list[tuple[str, dict]] = []
    bus = InMemoryBus()
    gw = Gateway(bus, GatewayConfig(gcs="gcs-01", envelope=True, agent_state_query_attempts=0), codec=codec,
                 sink=lambda t, o: sent.append((t, o)))

    dtx = c2_pb2.DataPayloadTx(
        header=common_pb2.Header(source="uav-001", sim_time_us=5_000_000, seq=1),
        command_id="dms-cmd-1",
        content_type="text/plain",
        payload=b"mission telemetry summary",
        destinations=["gcs-01"],
        summary="uav-001 dms report",
    )
    out = gw.handle_rx(S.rx_key(dtx), S.envelope(dtx).SerializeToString())
    assert out.status == "exported"
    assert len(sent) == 1
    topic, obj = sent[0]
    assert topic == "swarm.c2"
    assert list(obj.keys()) == [TX]
    # 이중 봉투 래핑이 발생하지 않아야 한다
    assert gw.counters["envelope_tx"] == 0

    md = obj[TX]["MessageData"]
    assert md["MessageType"] == "MA_SYSTEM_NOTIFICATION"
    assert md["CommandState"] == "NEW"
    assert len(md["SpecificDestinationID"]) == 1
    # EncodedPayload가 유효한 ASCII MA_SystemNotification XML이어야 한다
    inner_xml = bytes.fromhex(md["EncodedPayload"])
    assert inner_xml.isascii()
    root = etree.fromstring(inner_xml)
    codec.validate_xml(root)
    inner_json = codec.xml_to_json(root)
    assert "MA_SystemNotification" in inner_json
    assert "uav-001 dms report" in inner_json["MA_SystemNotification"]["MessageData"]["NotificationNarrative"]


# ---------------------------------------------------------------------- TC-GW-090 (IMP-GW-055)
def _make_role(gw: Gateway, role_uuid: str, sender_uuid: str, role_key: str = "QB") -> dict:
    return gw.envelope("MA_OperatorRole", {
        "OperatorRoleID": {"UUID": role_uuid, "DescriptiveLabel": role_key},
        "SystemID": [{"UUID": sender_uuid}],
        "Role": {"Key": role_key, "SystemName": "swarm-rbac"},
    })


def _make_auth(gw: Gateway, auth_uuid: str, target_sys_uuid: str, precedence: int, *,
               role_uuid: str = "", sender_uuid: str = "",
               req_allow: bool | None = None, pkg_allow: bool | None = None,
               time_range: dict | None = None) -> dict:
    user = {"OperatorRoleID": {"UUID": role_uuid}} if role_uuid else {"SystemID": {"UUID": sender_uuid}}
    data: dict = {
        "AuthorizationID": {"UUID": auth_uuid},
        "UserIdentifier": user,
        "SystemID": {"UUID": target_sys_uuid},
        "Precedence": precedence,
    }
    if req_allow is True:
        data["ByRequirementExecution"] = {"AuthorizedExceptFor": {}}
    elif req_allow is False:
        data["ByRequirementExecution"] = {"UnauthorizedExceptFor": {}}
    if pkg_allow is not None:
        data["PackageAuthorization"] = pkg_allow
    if time_range is not None:
        data["AuthorizedTime"] = time_range
    return gw.envelope("MA_Authorization", data)


def _make_hold_cmd(gw: Gateway, sender_uuid: str, entity: str = "uav-001", task_id: str = "t-rbac") -> dict:
    obj = gw.envelope("MA_TaskCommand", {
        "Command": [{
            "Capability": {
                "CommandID": gw.ids.ref("command", f"{task_id}/{entity}"),
                "CommandState": "NEW",
                "CapabilityID": gw.ids.ref("capability", f"{entity}/hold"),
                "Ranking": {"Rank": {"Priority": 0, "PrecedenceWithinPriority": 0}},
                "TaskID": gw.ids.ref("task", task_id),
            }
        }]
    })
    obj["MA_TaskCommand"]["MessageHeader"]["SystemID"] = {"UUID": sender_uuid}
    return obj


def test_tc_gw_090_rbac_cache_and_enforcement(codec):
    """MA_OperatorRole·MA_Authorization 캐싱, Precedence 평가, 미인가 시 rbac_denied + MA_CommErrorReport."""
    sent: list[tuple[str, dict]] = []
    bus = InMemoryBus()
    gw = Gateway(bus, GatewayConfig(gcs="gcs-01", envelope=False, rbac_enforce=False, agent_state_query_attempts=0),
                 codec=codec, sink=lambda t, o: sent.append((t, o)))
    gw.entities.on_report("uav-001")

    sender_a = str(uuid.uuid5(uuid.NAMESPACE_URL, "operator-a"))
    sender_b = str(uuid.uuid5(uuid.NAMESPACE_URL, "operator-b"))
    role_qb = str(uuid.uuid5(uuid.NAMESPACE_URL, "role-qb"))
    target_sys = gw.system_uuid

    # 1) MA_Authorization 미수신 & enforce=False → 하위 호환 허용
    out0 = gw.handle_external("MA_TaskCommand", _make_hold_cmd(gw, sender_a, task_id="t-0"))
    assert out0.status == "published"

    # 2) MA_OperatorRole + MA_Authorization 수신 → sender_a(QB 역할) 허용, sender_b 거부
    assert gw.handle_external("MA_OperatorRole", _make_role(gw, role_qb, sender_a)).status == "cached"
    auth1 = _make_auth(gw, str(uuid.uuid4()), target_sys, precedence=10, role_uuid=role_qb, req_allow=True, pkg_allow=False)
    assert gw.handle_external("MA_Authorization", auth1).status == "cached"
    assert gw.counters["rbac_cached"] == 2

    out_ok = gw.handle_external("MA_TaskCommand", _make_hold_cmd(gw, sender_a, task_id="t-1"))
    assert out_ok.status == "published"

    sent.clear()
    out_deny = gw.handle_external("MA_TaskCommand", _make_hold_cmd(gw, sender_b, task_id="t-2"))
    assert out_deny.status == "rejected" and "rbac denied" in out_deny.reason
    assert gw.counters["rbac_denied"] == 1
    assert any("MA_CommErrorReport" in o for _, o in sent)

    # 3) 더 높은 우선순위(precedence=1)의 거부 규칙이 precedence=10 허용 규칙을 덮어씀
    auth_deny_hi = _make_auth(gw, str(uuid.uuid4()), target_sys, precedence=1, sender_uuid=sender_a, req_allow=False)
    assert gw.handle_external("MA_Authorization", auth_deny_hi).status == "cached"
    out_hi = gw.handle_external("MA_TaskCommand", _make_hold_cmd(gw, sender_a, task_id="t-3"))
    assert out_hi.status == "rejected" and "rbac denied" in out_hi.reason

    # 4) rbac_enforce=True이면 MA_Authorization 없어도 거부
    gw_strict = Gateway(InMemoryBus(), GatewayConfig(gcs="gcs-01", rbac_enforce=True, agent_state_query_attempts=0),
                        codec=codec)
    gw_strict.entities.on_report("uav-001")
    out_s = gw_strict.handle_external("MA_TaskCommand", _make_hold_cmd(gw_strict, sender_a, task_id="t-4"))
    assert out_s.status == "rejected" and gw_strict.counters["rbac_denied"] == 1

    # 5) AuthorizedTime 만료 시 거부
    past_end = uci_timestamp(dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc))
    auth_exp = _make_auth(gw_strict, str(uuid.uuid4()), target_sys, precedence=1, sender_uuid=sender_a,
                          req_allow=True, time_range={"End": past_end})
    assert gw_strict.handle_external("MA_Authorization", auth_exp).status == "cached"
    out_exp = gw_strict.handle_external("MA_TaskCommand", _make_hold_cmd(gw_strict, sender_a, task_id="t-5"))
    assert out_exp.status == "rejected" and "AuthorizedTime" in out_exp.reason


# ---------------------------------------------------------------------- TC-GW-091 (IMP-GW-056)
def test_tc_gw_091_late_join_agent_state_query_and_dedup(codec):
    """sim/ctrl/agent_state 조회로 late-join 작업·승인 복구 및 중복 발행 방지 (O-54)."""
    bus = InMemoryBus()
    ts_msg = c2_pb2.TaskStatus(
        header=common_pb2.Header(source="uav-001", sim_time_us=10_000_000, seq=1),
        task_id="task-late-1",
        state=common_pb2.COMMAND_STATE_EXECUTING,
    )
    ap_msg = c2_pb2.ApprovalRequest(
        header=common_pb2.Header(source="uav-001", sim_time_us=10_000_000, seq=2),
        request_id="req-late-1",
        task_id="task-late-1",
        target_id="tgt-001",
        description="engage",
    )
    other_msg = c2_pb2.TaskStatus(
        header=common_pb2.Header(source="uav-002", sim_time_us=10_000_000, seq=1),
        task_id="task-other-gcs",
        state=common_pb2.COMMAND_STATE_EXECUTING,
    )
    snap = sim_pb2.AgentStateSnapshot(envelopes=[
        link_pb2.LinkEnvelope(
            header=common_pb2.Header(source="uav-001", sim_time_us=10_000_000, seq=1),
            dst=["gcs-01"], iface=options_pb2.L1_INTERFACE_C2,
            msg_type=ts_msg.DESCRIPTOR.full_name, payload=ts_msg.SerializeToString(),
        ),
        link_pb2.LinkEnvelope(
            header=common_pb2.Header(source="uav-001", sim_time_us=10_000_000, seq=2),
            dst=["gcs-01"], iface=options_pb2.L1_INTERFACE_C2,
            msg_type=ap_msg.DESCRIPTOR.full_name, payload=ap_msg.SerializeToString(),
        ),
        link_pb2.LinkEnvelope(
            header=common_pb2.Header(source="uav-002", sim_time_us=10_000_000, seq=1),
            dst=["gcs-99"], iface=options_pb2.L1_INTERFACE_C2,
            msg_type=other_msg.DESCRIPTOR.full_name, payload=other_msg.SerializeToString(),
        ),
    ])

    q = bus.serve(
        keys.SIM_CTRL_AGENT_STATE,
        lambda _k: [Sample(keys.SIM_CTRL_AGENT_STATE, snap.SerializeToString(),
                           protobuf_encoding(snap.DESCRIPTOR.full_name))],
    )
    try:
        sent: list[tuple[str, dict]] = []
        gw = Gateway(bus, GatewayConfig(gcs="gcs-01", scenario_query_attempts=0, agent_state_query_attempts=2,
                                        agent_state_query_timeout_s=0.5, agent_state_query_interval_s=0.05),
                     codec=codec, sink=lambda t, o: sent.append((t, o)))
        gw.start()
        gw.wait_agent_state_query(timeout=5.0)

        # gcs-01 대상 2건만 복구되고 gcs-99 대상 1건은 필터링됨
        names = [next(iter(o)) for _, o in sent]
        assert names == ["MA_TaskStatus", "MA_ApprovalRequest"]
        assert gw.counters["agent_state_applied"] == 2

        # 동일 스냅샷 재조회 시 ApprovalRequest 및 동일 상태 TaskStatus 중복 발행 방지
        sent.clear()
        applied_again = gw.query_agent_state()
        assert applied_again == 0
        assert sent == []
        assert gw.counters["agent_state_duplicate"] == 2
        gw.close()
    finally:
        q.close()

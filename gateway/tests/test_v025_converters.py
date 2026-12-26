"""TC-GW-074~081: 계약 0.25.0 신규/갱신 UCI 변환기 및 ApplicableToIDs 4분기 XSD 실검증 시험
(DEC-115, DEC-118, DEC-119, DEC-122, DEC-124, DEC-128)
"""
from __future__ import annotations

import math
import uuid

import pytest
from lxml import etree
from swarm.v1 import c2_pb2, common_pb2, entity_pb2, link_pb2, mp_pb2, ms_pb2, p2p_pb2, sim_pb2
from swarm_api import keys
from swarm_api.bus import protobuf_encoding
from swarm_gateway.converters.c2 import _NOTIF_PERSPECTIVE
from swarm_gateway.gateway import Gateway, GatewayConfig
from swarm_gateway.lacal import schema_path

import samples as S
from test_inbound_plans import capture, envelope_of, external, mission_data, route_data

XS = "{http://www.w3.org/2001/XMLSchema}"


@pytest.fixture(scope="module")
def xsd():
    """Gateway 코덱과 별도로 공개 6.0a XSD를 직접 적재해 재검증한다"""
    return etree.XMLSchema(etree.parse(str(schema_path())))


def _xsd_enum(name: str) -> set[str]:
    root = etree.parse(str(schema_path())).getroot()
    (st,) = root.findall(f"{XS}simpleType[@name='{name}']")
    return {e.get("value") for e in st.iter(f"{XS}enumeration")}


def _assert_valid(gateway, xsd, obj: dict) -> None:
    xml = gateway.to_xml(obj)
    root = etree.fromstring(xml)
    assert xsd.validate(root), xsd.error_log
    assert gateway.codec.xml_to_json(root) == obj


# ---------------------------------------------------------------- TC-GW-074 DEC-115 P2P Raft
def test_raft_vote_request_and_optional_log_fields(gateway, bus, sent, xsd):
    m_full = S.raft_vote_request()
    S.deliver(bus, m_full)
    m_min = p2p_pb2.RaftVoteRequest(request_id="rv-2", group_id="grp-a", candidate=S.UAV, term=4)
    m_min.header.source = S.UAV
    m_min.header.sim_time_us = 2_000_000
    S.deliver(bus, m_min)

    assert [next(iter(o)) for _, o in sent] == ["MA_RaftVoteRequest", "MA_RaftVoteRequest"]
    assert all(t == "swarm.p2p" for t, _ in sent)
    for _, obj in sent:
        _assert_valid(gateway, xsd, obj)

    d_full = sent[0][1]["MA_RaftVoteRequest"]["MessageData"]
    assert d_full["RequestState"] == "NEW"
    assert d_full["RequestID"]["DescriptiveLabel"] == "rv-1"
    assert d_full["PackageID"]["DescriptiveLabel"] == "grp-a"
    assert d_full["CandidateID"]["DescriptiveLabel"] == S.UAV
    assert d_full["Term"] == 3 and d_full["LastLogIndex"] == 5 and d_full["LastLogTerm"] == 2

    d_min = sent[1][1]["MA_RaftVoteRequest"]["MessageData"]
    assert d_min["Term"] == 4
    assert "LastLogIndex" not in d_min and "LastLogTerm" not in d_min


def test_raft_vote_response_states_and_reason(gateway, bus, sent, xsd):
    req_states = _xsd_enum("RequestProcessingStateEnum")
    cases = [
        (common_pb2.COMMAND_STATE_COMPLETED, True, "", "COMPLETED"),
        (common_pb2.COMMAND_STATE_REJECTED, False, "stale term", "REJECTED"),
        (common_pb2.COMMAND_STATE_ACCEPTED, False, "", "QUEUED"),
        (common_pb2.COMMAND_STATE_EXECUTING, False, "", "PROCESSING"),
        (common_pb2.COMMAND_STATE_FAILED, False, "io error", "FAILED"),
        (common_pb2.COMMAND_STATE_CANCELLED, False, "aborted", "CANCELED"),
    ]
    for idx, (st, granted, reason, want) in enumerate(cases):
        m = p2p_pb2.RaftVoteResponse(
            request_id=f"rv-{idx}", group_id="grp-a", term=3, vote_granted=granted, state=st, reason=reason)
        m.header.source = S.UAV
        m.header.sim_time_us = 1_000_000 + idx * 1000
        S.deliver(bus, m)
        topic, obj = sent[-1]
        assert topic == "swarm.p2p"
        _assert_valid(gateway, xsd, obj)
        md = obj["MA_RaftVoteRequestStatus"]["MessageData"]
        assert md["RequestProcessingState"] == want and want in req_states
        assert md["VoteGranted"] is granted and md["Term"] == 3
        if reason:
            assert md["RequestProcessingStateReason"]["Description"] == reason
        else:
            assert "RequestProcessingStateReason" not in md

    # request_id 비어 있으면 거부
    bad = p2p_pb2.RaftVoteResponse(term=1, vote_granted=True)
    bad.header.source = S.UAV
    S.deliver(bus, bad)
    assert gateway.counters["invalid"] == 1


def test_raft_append_entries_xsd(gateway, bus, sent, xsd):
    S.deliver(bus, S.raft_append_entries())
    hb = p2p_pb2.RaftAppendEntries(request_id="rae-hb", group_id="grp-a", leader="uav-002", term=5)
    hb.header.source = "uav-002"
    hb.header.sim_time_us = 2_000_000
    S.deliver(bus, hb)

    assert [next(iter(o)) for _, o in sent] == ["MA_RaftAppendEntriesRequest", "MA_RaftAppendEntriesRequest"]
    for topic, obj in sent:
        assert topic == "swarm.p2p"
        _assert_valid(gateway, xsd, obj)

    d1 = sent[0][1]["MA_RaftAppendEntriesRequest"]["MessageData"]
    assert d1["RequestState"] == "NEW" and d1["LeaderID"]["DescriptiveLabel"] == S.UAV
    assert d1["PackageID"]["DescriptiveLabel"] == "grp-a" and d1["Term"] == 3 and d1["LeaderCommit"] == 5
    d2 = sent[1][1]["MA_RaftAppendEntriesRequest"]["MessageData"]
    assert d2["LeaderID"]["DescriptiveLabel"] == "uav-002" and "LeaderCommit" not in d2


# ---------------------------------------------------------------- TC-GW-075~076 DEC-118 GroupAssignment
@pytest.mark.parametrize("pb_type,uci_type", [
    (c2_pb2.PACKAGE_CHANGE_TYPE_FORM_NEW, "FORM_NEW_PACKAGE"),
    (c2_pb2.PACKAGE_CHANGE_TYPE_JOIN, "JOIN_PACKAGE"),
    (c2_pb2.PACKAGE_CHANGE_TYPE_LEAVE, "LEAVE_PACKAGE"),
    (c2_pb2.PACKAGE_CHANGE_TYPE_UPDATE_LEADER, "UPDATE_PACKAGE_LEADER"),
    (c2_pb2.PACKAGE_CHANGE_TYPE_REQUEST_ELECTION, "REQUEST_PACKAGE_ELECTION"),
])
def test_group_assignment_bidirectional_all_5_change_types(gateway, bus, xsd, pb_type, uci_type):
    conv = gateway.converters["swarm.v1.GroupAssignment"]
    ga = c2_pb2.GroupAssignment(
        group_id="pkg-alpha",
        members=[S.UAV, "uav-002"],
        command_id=f"cmd-{uci_type}",
        change_type=pb_type,
        leader=S.UAV if pb_type == c2_pb2.PACKAGE_CHANGE_TYPE_UPDATE_LEADER else "",
    )
    ga.header.source = S.GCS
    data = conv.to_uci(ga, gateway.ctx)
    assert data["ChangeType"] == uci_type
    assert data["CommandState"] == "NEW"
    assert [s["DescriptiveLabel"] for s in data["SystemID"]] == [S.UAV, "uav-002"]

    obj = gateway.envelope("MA_PackageManagementCommand", data)
    _assert_valid(gateway, xsd, obj)

    got = capture(bus)
    out = gateway.handle_external("MA_PackageManagementCommand", obj)
    assert out.status == "published", out.reason
    assert [s.key for s in got] == ["swarm/gcs-01/tx/c2/GroupAssignment"]
    env = envelope_of(got[0])
    assert list(env.dst) == [S.UAV, "uav-002"]
    decoded = c2_pb2.GroupAssignment.FromString(env.payload)
    assert decoded.group_id == "pkg-alpha"
    assert list(decoded.members) == [S.UAV, "uav-002"]
    assert decoded.command_id == f"cmd-{uci_type}"
    assert decoded.change_type == pb_type
    if pb_type == c2_pb2.PACKAGE_CHANGE_TYPE_UPDATE_LEADER:
        assert decoded.leader == S.UAV


def test_group_assignment_validation_and_unknown_entity_rejection(gateway, bus, sent, xsd):
    conv = gateway.converters["swarm.v1.GroupAssignment"]
    # 빈 members(SystemID 1..∞) 거부
    empty_members = c2_pb2.GroupAssignment(group_id="pkg-alpha", command_id="cmd-empty")
    with pytest.raises(Exception, match="members is empty"):
        conv.to_uci(empty_members, gateway.ctx)

    # UNSPECIFIED는 FORM_NEW_PACKAGE로 변환
    unspec = c2_pb2.GroupAssignment(group_id="pkg-alpha", members=[S.UAV], command_id="cmd-def")
    data = conv.to_uci(unspec, gateway.ctx)
    assert data["ChangeType"] == "FORM_NEW_PACKAGE"
    _assert_valid(gateway, xsd, gateway.envelope("MA_PackageManagementCommand", data))

    # 알려지지 않은 기체 포함 시 거부 + MA_PackageManagementCommandStatus(REJECTED) + MA_CommErrorReport 통지
    bad = c2_pb2.GroupAssignment(group_id="pkg-bad", members=[S.UAV, "uav-999"], command_id="cmd-bad")
    got = capture(bus)
    out = external(gateway, "MA_PackageManagementCommand", conv.to_uci(bad, gateway.ctx))
    assert out.status == "rejected" and "uav-999" in out.reason and got == []
    by_name = {next(iter(o)): (t, o) for t, o in sent}
    assert set(by_name) == {"MA_PackageManagementCommandStatus", "MA_CommErrorReport"}
    topic, notice = by_name["MA_PackageManagementCommandStatus"]
    assert topic == "swarm.c2"
    assert notice["MA_PackageManagementCommandStatus"]["MessageData"]["CommandProcessingState"] == "REJECTED"
    _assert_valid(gateway, xsd, notice)


def test_group_assignment_status_xsd_and_command_state_gate(gateway, bus, sent, xsd):
    """MA_PackageManagementCommandStatus는 XSD를 통과하고 DEC-097 CommandStateGate 터미널 게이트를 적용받는다"""
    for i, st in enumerate((
        common_pb2.COMMAND_STATE_UNSPECIFIED,   # RECEIVED
        common_pb2.COMMAND_STATE_UNSPECIFIED,   # RECEIVED 반복 → 스킵
        common_pb2.COMMAND_STATE_ACCEPTED,      # ACCEPTED (끝 상태) → 송출
        common_pb2.COMMAND_STATE_COMPLETED,     # ACCEPTED 반복(끝 상태 뒤) → 스킵
        common_pb2.COMMAND_STATE_CANCELLED,     # CANCELED(끝 상태 뒤) → 스킵
    )):
        m = c2_pb2.GroupAssignmentStatus(command_id="pkg-gate-1", group_id="grp-a", state=st)
        m.header.source = S.UAV
        m.header.sim_time_us = 1_000_000 + i * 1000
        S.deliver(bus, m)

    assert len(sent) == 2
    states = [o["MA_PackageManagementCommandStatus"]["MessageData"]["CommandProcessingState"] for _, o in sent]
    assert states == ["RECEIVED", "ACCEPTED"]
    assert gateway.counters["skipped_command_state"] == 3
    for _, obj in sent:
        _assert_valid(gateway, xsd, obj)

    # REJECTED 사유 포함
    rej = c2_pb2.GroupAssignmentStatus(
        command_id="pkg-gate-2", group_id="grp-a", state=common_pb2.COMMAND_STATE_REJECTED, reason="invalid member")
    rej.header.source = S.UAV
    S.deliver(bus, rej)
    md = sent[-1][1]["MA_PackageManagementCommandStatus"]["MessageData"]
    assert md["CommandProcessingState"] == "REJECTED"
    assert md["CommandProcessingStateReason"]["Description"] == "invalid member"
    _assert_valid(gateway, xsd, sent[-1][1])


# ---------------------------------------------------------------- TC-GW-077 DEC-119 MA_WEZ
def test_wez_all_required_fields_and_deterministic_request_id(gateway, bus, sent, xsd):
    m1 = S.weapon_engagement_zone()
    m1.range_max_aero.add(azimuth_rad=math.radians(30), range_m=7200.0)
    m1.range_max_aero.add(azimuth_rad=math.radians(-30), range_m=7200.0)
    S.deliver(bus, m1)
    S.deliver(bus, S.weapon_engagement_zone())    # 같은 wez_id + payload_id → 같은 결정론적 WEZ_RequestID

    m_diff = S.weapon_engagement_zone()
    m_diff.payload_id = "sta2"
    S.deliver(bus, m_diff)

    m_explicit = S.weapon_engagement_zone()
    m_explicit.request_id = "req-wez-99"
    S.deliver(bus, m_explicit)

    assert len(sent) == 4
    for topic, obj in sent:
        assert topic == "swarm.ms"
        _assert_valid(gateway, xsd, obj)

    d1 = sent[0][1]["MA_WEZ"]["MessageData"]
    d2 = sent[1][1]["MA_WEZ"]["MessageData"]
    d3 = sent[2][1]["MA_WEZ"]["MessageData"]
    d4 = sent[3][1]["MA_WEZ"]["MessageData"]

    assert d1["WEZ_ID"]["DescriptiveLabel"] == "wez-1"
    assert d1["WEZ_RequestID"]["UUID"] == d2["WEZ_RequestID"]["UUID"]
    assert uuid.UUID(d1["WEZ_RequestID"]["UUID"]).version == 5
    assert d1["WEZ_RequestID"]["UUID"] != d3["WEZ_RequestID"]["UUID"]
    assert d4["WEZ_RequestID"]["DescriptiveLabel"] == "req-wez-99"
    assert d1["WEZ_Data"]["TimeToRelease"] == "00:00:04.500000Z"
    assert len(d1["WEZ_Data"]["RangeMaxAero"]) == 3
    for k in ("RangeMinimum", "RangeTurnAndRun", "RangeProbabilityOfIntercept",
              "RangeMaxGuidance", "RangeOptimal", "RangeMaxAero"):
        assert len(d1["WEZ_Data"][k]) >= 1
        assert "Range" in d1["WEZ_Data"][k][0] and "Azimuth" in d1["WEZ_Data"][k][0]


def test_wez_missing_range_or_bad_time_rejected(gateway, bus, sent):
    bad_empty = S.weapon_engagement_zone()
    del bad_empty.range_optimal[:]
    S.deliver(bus, bad_empty)

    bad_neg = S.weapon_engagement_zone()
    bad_neg.time_to_release_s = -1.0
    S.deliver(bus, bad_neg)

    assert sent == [] and gateway.counters["invalid"] == 2


# ---------------------------------------------------------------- TC-GW-078 DEC-122 SystemNotification
def test_system_notification_perspectives_severities_and_ascii(gateway, bus, sent, xsd):
    valid_perspectives = _xsd_enum("NotificationPerspectiveEnum")
    valid_severities = _xsd_enum("NotificationSeverityEnum")
    valid_states = _xsd_enum("NotificationStateEnum")

    # 1:1 매핑 검증 (중복 없이 모두 공개 6.0a XSD 열거 안)
    assert set(_NOTIF_PERSPECTIVE.values()) <= valid_perspectives
    assert len(set(_NOTIF_PERSPECTIVE.values())) == len(_NOTIF_PERSPECTIVE)

    kinds = [
        c2_pb2.NOTIFICATION_KIND_LINK_LOST,
        c2_pb2.NOTIFICATION_KIND_LINK_RECOVERED,
        c2_pb2.NOTIFICATION_KIND_TASK_REJECTED,
        c2_pb2.NOTIFICATION_KIND_TASK_CANCELLED,
        c2_pb2.NOTIFICATION_KIND_FAULT,
        c2_pb2.NOTIFICATION_KIND_LEADER_CHANGED,
    ]
    sevs = [
        c2_pb2.NOTIFICATION_SEVERITY_INFORMATIONAL,
        c2_pb2.NOTIFICATION_SEVERITY_ADVISORY,
        c2_pb2.NOTIFICATION_SEVERITY_CAUTION,
        c2_pb2.NOTIFICATION_SEVERITY_WARNING,
    ]
    for idx, kind in enumerate(kinds):
        m = c2_pb2.SystemNotification(
            notification_id=f"n-{idx}",
            kind=kind,
            severity=sevs[idx % len(sevs)],
            subject_ids=[S.UAV, "uav-002"] if kind == c2_pb2.NOTIFICATION_KIND_LEADER_CHANGED else ([S.UAV] if idx % 2 == 0 else []),
            message=f"사건 café #{idx}\nline2",
            related_id="grp-a" if kind == c2_pb2.NOTIFICATION_KIND_LEADER_CHANGED else f"rel-{idx}",
        )
        m.header.source = S.UAV
        m.header.sim_time_us = 1_000_000 + idx * 1000
        S.deliver(bus, m)
        topic, obj = sent[-1]
        assert topic == "swarm.c2"
        _assert_valid(gateway, xsd, obj)
        md = obj["MA_SystemNotification"]["MessageData"]
        assert md["NotificationState"] in valid_states
        assert md["Severity"] in valid_severities
        assert md["Source"]["SystemID"]["DescriptiveLabel"] == S.UAV
        assert md["SystemPerspective"] == [_NOTIF_PERSPECTIVE[kind]]
        assert md["NotificationNarrative"].isascii() and "\n" not in md["NotificationNarrative"]
        assert "cafe" in md["NotificationNarrative"]
        if kind == c2_pb2.NOTIFICATION_KIND_LEADER_CHANGED:
            assert md["SystemSubjectIDs"]["PackageID"]["DescriptiveLabel"] == "grp-a"
            assert len(md["AppliesTo"]) == 2
        else:
            assert md["SystemSubjectIDs"]["SystemID"]["DescriptiveLabel"] == S.UAV


# ---------------------------------------------------------------- TC-GW-079 DEC-124 StrikeActivity.MunitionInFlight
def test_strike_activity_munition_in_flight_xsd(gateway, bus, sent, xsd):
    no_tti = S.strike_activity()
    S.deliver(bus, no_tti)
    with_tti = S.strike_activity()
    with_tti.time_to_impact_s = 12.5
    S.deliver(bus, with_tti)
    zero_tti = S.strike_activity()
    zero_tti.time_to_impact_s = 0.0
    S.deliver(bus, zero_tti)

    assert len(sent) == 3
    for topic, obj in sent:
        assert topic == "swarm.ms"
        _assert_valid(gateway, xsd, obj)

    a0 = sent[0][1]["StrikeActivity"]["MessageData"]["Activity"][0]
    a1 = sent[1][1]["StrikeActivity"]["MessageData"]["Activity"][0]
    a2 = sent[2][1]["StrikeActivity"]["MessageData"]["Activity"][0]
    assert "MunitionInFlight" not in a0
    assert a1["MunitionInFlight"] == {"TimeToImpact": "PT12.5S"}
    assert a2["MunitionInFlight"] == {"TimeToImpact": "PT0S"}


# ---------------------------------------------------------------- TC-GW-080~081 DEC-128 ApplicableToIDs 4분기
def test_applicable_to_ids_all_expands_friendly_uavs_only(bus, codec, xsd):
    gw = Gateway(bus, GatewayConfig(S.GCS, scenario_query_attempts=0), codec=codec, sink=lambda t, o: None)
    gw.start()
    try:
        sc = sim_pb2.Scenario(name="mixed-sides")
        sc.entities.add(id=S.GCS, kind=entity_pb2.ENTITY_KIND_GCS, side=entity_pb2.SIDE_BLUE)
        sc.entities.add(id="uav-001", kind=entity_pb2.ENTITY_KIND_UAV, side=entity_pb2.SIDE_BLUE)
        sc.entities.add(id="uav-002", kind=entity_pb2.ENTITY_KIND_UAV, side=entity_pb2.SIDE_BLUE)
        sc.entities.add(id="red-uav", kind=entity_pb2.ENTITY_KIND_UAV, side=entity_pb2.SIDE_RED)
        sc.entities.add(id="tgt-001", kind=entity_pb2.ENTITY_KIND_GROUND_TARGET, side=entity_pb2.SIDE_RED)
        bus.put(keys.SIM_CTRL_SCENARIO, sc.SerializeToString(), protobuf_encoding("swarm.v1.Scenario"))

        got = capture(bus)
        rd = route_data()
        rd["Plan"]["Applicability"]["ApplicableToIDs"] = {"ALL": ""}
        _assert_valid(gw, xsd, gw.envelope("MA_RoutePlan", rd))
        out_r = external(gw, "MA_RoutePlan", rd)
        assert out_r.status == "published", out_r.reason
        assert list(envelope_of(got[-1]).dst) == ["uav-001", "uav-002"]

        md = mission_data()
        md["Applicability"]["ApplicableToIDs"] = {"ALL": ""}
        _assert_valid(gw, xsd, gw.envelope("MA_MissionPlan", md))
        out_m = external(gw, "MA_MissionPlan", md)
        assert out_m.status == "published", out_m.reason
        env_m = envelope_of(got[-1])
        assert list(env_m.dst) == ["uav-001", "uav-002"]
        mp_msg = mp_pb2.MissionPlan.FromString(env_m.payload)
        assert list(mp_msg.tasks[0].assignees) == ["uav-001", "uav-002"]
    finally:
        gw.close()


def test_applicable_to_ids_package_tracks_group_assignment_lifecycle(gateway, bus, xsd):
    conv = gateway.converters["swarm.v1.GroupAssignment"]
    pkg_ref = gateway.ids.ref("package", "team-red-fox")

    # 그룹 추적 전에는 거부
    rd = route_data()
    rd["Plan"]["Applicability"]["ApplicableToIDs"] = {"PackageID": pkg_ref}
    assert external(gateway, "MA_RoutePlan", rd).status == "rejected"

    # FORM_NEW_PACKAGE 수신 → uav-001, uav-002 추적
    ga_form = c2_pb2.GroupAssignment(
        group_id="team-red-fox", members=["uav-001", "uav-002"], command_id="ga-1",
        change_type=c2_pb2.PACKAGE_CHANGE_TYPE_FORM_NEW)
    assert external(gateway, "MA_PackageManagementCommand", conv.to_uci(ga_form, gateway.ctx)).status == "published"

    got = capture(bus)
    _assert_valid(gateway, xsd, gateway.envelope("MA_RoutePlan", rd))
    assert external(gateway, "MA_RoutePlan", rd).status == "published"
    assert list(envelope_of(got[-1]).dst) == ["uav-001", "uav-002"]

    md = mission_data()
    md["Applicability"]["ApplicableToIDs"] = {"PackageID": pkg_ref}
    _assert_valid(gateway, xsd, gateway.envelope("MA_MissionPlan", md))
    assert external(gateway, "MA_MissionPlan", md).status == "published"
    assert list(envelope_of(got[-1]).dst) == ["uav-001", "uav-002"]

    # JOIN uav-003 → 멤버 3대
    ga_join = c2_pb2.GroupAssignment(
        group_id="team-red-fox", members=["uav-003"], command_id="ga-2",
        change_type=c2_pb2.PACKAGE_CHANGE_TYPE_JOIN)
    assert external(gateway, "MA_PackageManagementCommand", conv.to_uci(ga_join, gateway.ctx)).status == "published"
    assert gateway.resolve_applicable({"PackageID": pkg_ref}) == ("PackageID", ["uav-001", "uav-002", "uav-003"])

    # LEAVE uav-001, uav-002, uav-003 → 빈 그룹 삭제 후 PackageID 거부
    ga_leave = c2_pb2.GroupAssignment(
        group_id="team-red-fox", members=["uav-001", "uav-002", "uav-003"], command_id="ga-3",
        change_type=c2_pb2.PACKAGE_CHANGE_TYPE_LEAVE)
    assert external(gateway, "MA_PackageManagementCommand", conv.to_uci(ga_leave, gateway.ctx)).status == "published"
    assert external(gateway, "MA_RoutePlan", rd).status == "rejected"


def test_applicable_to_ids_non_is_noop_accepted_without_bus_publish(gateway, bus, xsd):
    got = capture(bus)
    rd = route_data()
    rd["Plan"]["Applicability"]["ApplicableToIDs"] = {"NON": ""}
    _assert_valid(gateway, xsd, gateway.envelope("MA_RoutePlan", rd))
    out_r = external(gateway, "MA_RoutePlan", rd)
    assert out_r.status == "noop"

    md = mission_data()
    md["Applicability"]["ApplicableToIDs"] = {"NON": ""}
    _assert_valid(gateway, xsd, gateway.envelope("MA_MissionPlan", md))
    out_m = external(gateway, "MA_MissionPlan", md)
    assert out_m.status == "noop"

    assert got == []                                            # 버스로 빈 대상 전송 금지
    assert gateway.counters["ext_noop"] == 2
    assert gateway.counters["ext_rejected"] == 0
    assert gateway.counters["ext_published"] == 0
    assert len(gateway.rejections) == 0

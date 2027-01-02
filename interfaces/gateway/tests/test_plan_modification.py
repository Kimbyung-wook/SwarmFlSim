"""TC-GW-095: MA_PlanModificationRequest / MA_PlanModificationRequestStatus 양방향 변환·XSD·게이트 검증 (IMP-GW-060, DEC-130)."""
from __future__ import annotations

from pathlib import Path

from lxml import etree
from swarm.v1 import c2_pb2, common_pb2, link_pb2, mp_pb2, options_pb2
from swarm_api import InMemoryBus, keys

from swarm_gateway.gateway import Gateway, GatewayConfig
import samples as S

SCHEMA_PATH = Path(__file__).resolve().parents[3] / "third_party" / "agra_lacal" / "schema" / "A-GRA_MessageDefinitions_v6_0_a.xsd"


def _independent_xsd() -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(str(SCHEMA_PATH)))


def test_tc_gw_095_outbound_plan_modification_request_and_status_xsd(codec):
    """기체 자율 재계획(AUTO_RETARGET/LOST_LINK) 송신 및 상태(COMPLETED/REJECTED) XSD + 독립 XMLSchema 통과."""
    sent: list[tuple[str, dict]] = []
    bus = InMemoryBus()
    gw = Gateway(bus, GatewayConfig(gcs="gcs-01", envelope=False, agent_state_query_attempts=0),
                 codec=codec, sink=lambda t, o: sent.append((t, o)))
    xsd = _independent_xsd()

    # 1) AUTO_RETARGET PlanModificationRequest 송신
    req = mp_pb2.PlanModificationRequest(
        header=common_pb2.Header(source="uav-001", sim_time_us=1_000_000, seq=1),
        request_id="uav-001-retarget-pmr-tgt-1",
        plan_id="plan-alpha",
        entity_id="uav-001",
        source="AUTO_RETARGET",
        reason="auto retarget to tgt-1",
        added_tasks=[
            c2_pb2.TaskCommand(task_id="uav-001-auto-tgt-1", assignees=["uav-001"],
                               track=c2_pb2.TrackTask(target_id="tgt-1")),
        ],
        cancelled_task_ids=["task-search-1"],
    )
    out = gw.handle_rx(S.rx_key(req), S.envelope(req).SerializeToString())
    assert out.status == "exported", out.reason
    assert len(sent) == 1
    topic, obj = sent[0]
    assert topic == "swarm.mp"
    assert "MA_PlanModificationRequest" in obj
    xml_bytes = codec.to_xml_bytes(obj)
    xsd.assertValid(etree.fromstring(xml_bytes))
    md = obj["MA_PlanModificationRequest"]["MessageData"]
    assert md["Source"] == "PLANNER_SERVICE_AUTONOMOUS"
    assert md["RequestState"] == "NEW"
    assert md["PlanModificationDetails"]["ApplicabilityModification"]["ApplicabilityAdditions"]["ApplicableToID"]["DescriptiveLabel"] == "uav-001"
    assert len(md["PlanModificationDetails"]["SubPlansModification"]["SubPlansAdditions"]["TaskPlanID"]) == 1
    assert len(md["PlanModificationDetails"]["SubPlansModification"]["SubPlansRetractions"]["TaskPlanID"]) == 1

    # GCS 자기 에코는 루프 방지로 차단되어야 한다
    echo = mp_pb2.PlanModificationRequest()
    echo.CopyFrom(req)
    echo.header.source = "gcs-01"
    out_echo = gw.handle_rx(S.rx_key(echo), S.envelope(echo).SerializeToString())
    assert out_echo.status == "skipped_inbound_kind"

    # 2) PlanModificationStatus(COMPLETED / REJECTED) XSD + 독립 XMLSchema 통과
    sent.clear()
    st_ok = mp_pb2.PlanModificationStatus(
        header=common_pb2.Header(source="uav-001", sim_time_us=2_000_000, seq=2),
        request_id="pmr-1",
        plan_id="plan-alpha",
        entity_id="uav-001",
        state=common_pb2.COMMAND_STATE_COMPLETED,
        reason="applied",
    )
    out_st = gw.handle_rx(S.rx_key(st_ok), S.envelope(st_ok).SerializeToString())
    assert out_st.status == "exported", out_st.reason
    assert sent[-1][0] == "swarm.mp"
    assert "MA_PlanModificationRequestStatus" in sent[-1][1]
    assert sent[-1][1]["MA_PlanModificationRequestStatus"]["MessageData"]["RequestProcessingState"] == "COMPLETED"
    xsd.assertValid(etree.fromstring(codec.to_xml_bytes(sent[-1][1])))

    st_rej = mp_pb2.PlanModificationStatus(
        header=common_pb2.Header(source="uav-001", sim_time_us=2_500_000, seq=3),
        request_id="pmr-2",
        plan_id="plan-alpha",
        entity_id="uav-001",
        state=common_pb2.COMMAND_STATE_REJECTED,
        reason="unsupported task",
    )
    out_rej = gw.handle_rx(S.rx_key(st_rej), S.envelope(st_rej).SerializeToString())
    assert out_rej.status == "exported", out_rej.reason
    rej_md = sent[-1][1]["MA_PlanModificationRequestStatus"]["MessageData"]
    assert rej_md["RequestProcessingState"] == "REJECTED"
    assert rej_md["RequestProcessingStateReason"]["Description"] == "unsupported task"
    xsd.assertValid(etree.fromstring(codec.to_xml_bytes(sent[-1][1])))


def test_tc_gw_095_inbound_plan_modification_request_roundtrip_and_negatives(codec):
    """외부 MA_PlanModificationRequest → 내부 PlanModificationRequest 변환, 부정 입력·알 수 없는 기체 거부."""
    sent: list[tuple[str, dict]] = []
    bus = InMemoryBus()
    published: list[tuple[str, link_pb2.LinkEnvelope]] = []
    bus.subscribe(keys.tx("gcs-01", keys.Iface.MP, "PlanModificationRequest"),
                  lambda s: published.append((s.key, link_pb2.LinkEnvelope.FromString(s.payload))))

    gw = Gateway(bus, GatewayConfig(gcs="gcs-01", envelope=False, agent_state_query_attempts=0),
                 codec=codec, sink=lambda t, o: sent.append((t, o)))
    gw.entities.on_report("uav-001")

    # 1) 유효 입력 (SubPlansRetractions 취소 요청) -> swarm/gcs-01/tx/mp/PlanModificationRequest 발행
    valid_obj = gw.envelope("MA_PlanModificationRequest", {
        "RequestID": gw.ids.ref("request", "pmr-ext-1"),
        "RequestState": "NEW",
        "Source": "OPERATOR_EDITED",
        "Plans": {"MissionPlanID": [gw.ids.ref("mission_plan", "plan-alpha")]},
        "PlanModificationDetails": {
            "ForPlanningUseOnly": False,
            "ApplicabilityModification": {
                "ApplicabilityAdditions": {"ApplicableToID": gw.ids.ref("system", "uav-001")}
            },
            "SubPlansModification": {
                "SubPlansRetractions": {"TaskPlanID": [gw.ids.ref("task_plan", "task-old-1")]}
            },
        },
    })
    out = gw.handle_external("MA_PlanModificationRequest", valid_obj)
    assert out.status == "published", out.reason
    assert len(published) == 1
    key, env = published[0]
    assert key == "swarm/gcs-01/tx/mp/PlanModificationRequest"
    assert list(env.dst) == ["uav-001"]
    assert env.iface == options_pb2.L1_INTERFACE_MP
    inner = mp_pb2.PlanModificationRequest.FromString(env.payload)
    assert inner.request_id == "pmr-ext-1"
    assert inner.plan_id == "plan-alpha"
    assert inner.entity_id == "uav-001"
    assert inner.source == "OPERATOR"
    assert list(inner.cancelled_task_ids) == ["task-old-1"]

    # 2) 부정 입력 A: ForPlanningUseOnly=True 거부
    planning_only = gw.envelope("MA_PlanModificationRequest", {
        "RequestID": gw.ids.ref("request", "pmr-neg-planonly"),
        "RequestState": "NEW",
        "Source": "OPERATOR_EDITED",
        "Plans": {"MissionPlanID": [gw.ids.ref("mission_plan", "plan-alpha")]},
        "PlanModificationDetails": {
            "ForPlanningUseOnly": True,
            "ApplicabilityModification": {
                "ApplicabilityAdditions": {"ApplicableToID": gw.ids.ref("system", "uav-001")}
            },
        },
    })
    out_po = gw.handle_external("MA_PlanModificationRequest", planning_only)
    assert out_po.status == "rejected"
    assert "ForPlanningUseOnly" in out_po.reason

    # 3) 부정 입력 B: 알 수 없는 기체 uav-999 -> 거부 + MA_PlanModificationRequestStatus(REJECTED) 통지
    sent.clear()
    unk_obj = gw.envelope("MA_PlanModificationRequest", {
        "RequestID": gw.ids.ref("request", "pmr-neg-unk"),
        "RequestState": "NEW",
        "Source": "OPERATOR_EDITED",
        "Plans": {"MissionPlanID": [gw.ids.ref("mission_plan", "plan-alpha")]},
        "PlanModificationDetails": {
            "ApplicabilityModification": {
                "ApplicabilityAdditions": {"ApplicableToID": gw.ids.ref("system", "uav-999")}
            },
        },
    })
    out_unk = gw.handle_external("MA_PlanModificationRequest", unk_obj)
    assert out_unk.status == "rejected"
    assert any(
        "MA_PlanModificationRequestStatus" in o
        and o["MA_PlanModificationRequestStatus"]["MessageData"]["RequestProcessingState"] == "REJECTED"
        for _, o in sent
    )

    # 4) 부정 입력 C: ApplicableToID 누락 -> 거부
    no_target = gw.envelope("MA_PlanModificationRequest", {
        "RequestID": gw.ids.ref("request", "pmr-neg-notgt"),
        "RequestState": "NEW",
        "Source": "OPERATOR_EDITED",
        "Plans": {"MissionPlanID": [gw.ids.ref("mission_plan", "plan-alpha")]},
        "PlanModificationDetails": {},
    })
    out_nt = gw.handle_external("MA_PlanModificationRequest", no_target)
    assert out_nt.status == "rejected"


def test_tc_gw_095_action_request_2_terminal_gate(codec):
    """DEC-130 ActionRequest-2 터미널 불변식: COMPLETED 이후 중복·후속 상태 차단."""
    sent: list[tuple[str, dict]] = []
    bus = InMemoryBus()
    gw = Gateway(bus, GatewayConfig(gcs="gcs-01", envelope=False, agent_state_query_attempts=0),
                 codec=codec, sink=lambda t, o: sent.append((t, o)))

    def emit_status(state: int, seq: int):
        st = mp_pb2.PlanModificationStatus(
            header=common_pb2.Header(source="uav-001", sim_time_us=1_000_000 * seq, seq=seq),
            request_id="pmr-gate-1",
            plan_id="plan-alpha",
            entity_id="uav-001",
            state=state,
        )
        return gw.handle_rx(S.rx_key(st), S.envelope(st).SerializeToString())

    assert emit_status(common_pb2.COMMAND_STATE_EXECUTING, 1).status == "exported"
    assert emit_status(common_pb2.COMMAND_STATE_COMPLETED, 2).status == "exported"
    # 터미널 뒤 반복 COMPLETED 및 FAILED는 CommandStateGate에서 차단되어야 한다
    assert emit_status(common_pb2.COMMAND_STATE_COMPLETED, 3).status == "skipped_command_state"
    assert emit_status(common_pb2.COMMAND_STATE_FAILED, 4).status == "skipped_command_state"
    assert len(sent) == 2
    states = [o["MA_PlanModificationRequestStatus"]["MessageData"]["RequestProcessingState"] for _, o in sent]
    assert states == ["PROCESSING", "COMPLETED"]

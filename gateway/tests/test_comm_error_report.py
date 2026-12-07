"""TC-GW-086: 외부 입력 거부 시 Gateway 경계 MA_CommErrorReport 발행 (IMP-GW-051, DEC-140, OPN-086)"""
from __future__ import annotations

import uuid

import pytest
from lxml import etree

import samples as S
from swarm_gateway.__main__ import build_parser, gateway_config
from swarm_gateway.envelope import TX
from swarm_gateway.gateway import COMM_ERROR_UCI, Gateway, GatewayConfig
from test_inbound_plans import capture, route_data


@pytest.fixture(scope="module")
def xsd(codec):
    return codec.lxml_schema


def _make_gw(bus, codec, *, envelope: bool = False, emit: bool = True):
    emitted: list[tuple[str, dict]] = []
    gw = Gateway(
        bus,
        GatewayConfig(S.GCS, envelope=envelope, emit_comm_error_report=emit),
        codec=codec,
        sink=lambda topic, obj: emitted.append((topic, obj)),
    )
    gw.start()
    S.deliver(bus, S.nav())  # uav-001 known
    emitted.clear()
    return gw, emitted


def _assert_comm_error(xsd, gw: Gateway, topic: str, obj: dict, expected_mt: str | None = None, *, wrapped: bool = False):
    assert topic == "swarm.c2"
    xml_bytes = gw.to_xml(obj)
    assert xsd.validate(etree.fromstring(xml_bytes)), xsd.error_log
    if wrapped:
        assert next(iter(obj)) == TX
        name, inner = gw.envelopes.open_tx(obj)
        assert name == COMM_ERROR_UCI
        assert xsd.validate(etree.fromstring(gw.to_xml(inner))), xsd.error_log
        md = inner[COMM_ERROR_UCI]["MessageData"]
    else:
        assert next(iter(obj)) == COMM_ERROR_UCI
        md = obj[COMM_ERROR_UCI]["MessageData"]
    assert md["CommErrorReportID"]["UUID"]
    assert md["CommErrorReportID"]["DescriptiveLabel"].startswith("err-")
    assert md["SystemID"]["DescriptiveLabel"] == S.GCS
    assert md["ErrorDetail"] and md["ErrorDetail"].isascii()
    if expected_mt is not None:
        assert md["AssociatedMessage"] == [{"MessageType": expected_mt}]
    return md


def test_comm_error_report_emitted_on_rejected_external_inputs_with_xsd(bus, codec, xsd):
    """TC-GW-086: MA_RoutePlan·MA_Task·MA_TaskCommand·미지 메시지 거부 시 MA_CommErrorReport 발행 + 6.0a XSD 통과 + 내부 버스 미유출"""
    gw, emitted = _make_gw(bus, codec, envelope=False, emit=True)
    got_bus = capture(bus)
    try:
        # 1) MA_RoutePlan 거부 (알 수 없는 기체 uav-999)
        bad_route = gw.envelope("MA_RoutePlan", route_data(gw, "r-bad", "uav-999"))
        out1 = gw.handle_external("MA_RoutePlan", bad_route)
        assert out1.status == "rejected"
        assert len(emitted) == 1
        md1 = _assert_comm_error(xsd, gw, *emitted[-1], expected_mt="MA_ROUTE_PLAN")
        assert "uav-999" in md1["ErrorDetail"]

        # 2) MA_Task 거부 (XSD 위반)
        emitted.clear()
        bad_task = gw.envelope("MA_Task", {"TaskID": gw.ids.ref("task", "bad-t")})
        out2 = gw.handle_external("MA_Task", bad_task)
        assert out2.status == "rejected"
        assert len(emitted) == 1
        _assert_comm_error(xsd, gw, *emitted[-1], expected_mt="MA_TASK")

        # 3) MA_TaskCommand 거부 (캐시 없는 strike)
        emitted.clear()
        bad_tc = gw.envelope(
            "MA_TaskCommand",
            {
                "Command": [{
                    "Capability": {
                        "CommandID": gw.ids.ref("command", "bad-strike/uav-001"),
                        "CommandState": "NEW",
                        "CapabilityID": gw.ids.ref("capability", "uav-001/strike"),
                        "Ranking": {"Rank": {"Priority": 0, "PrecedenceWithinPriority": 0}},
                        "TaskID": gw.ids.ref("task", "bad-strike"),
                    }
                }]
            },
        )
        out3 = gw.handle_external("MA_TaskCommand", bad_tc)
        assert out3.status == "rejected"
        assert len(emitted) == 1
        md3 = _assert_comm_error(xsd, gw, *emitted[-1], expected_mt="MA_TASK_COMMAND")
        assert "strike" in md3["ErrorDetail"]

        # 4) 미지원 외부 메시지 거부
        emitted.clear()
        out4 = gw.handle_external("UnknownCustomMessage", {"UnknownCustomMessage": {}})
        assert out4.status == "rejected"
        assert len(emitted) == 1
        md4 = _assert_comm_error(xsd, gw, *emitted[-1], expected_mt=None)
        assert "AssociatedMessage" not in md4

        assert gw.counters["comm_error_emitted"] == 4
        assert got_bus == []  # 내부 버스(swarm/<gcs>/tx/**)에는 절대 발행하지 않음
    finally:
        gw.close()


def test_comm_error_report_envelope_mode_and_toggle_off(bus, codec, xsd):
    """TC-GW-086: 봉투 모드에서 MA_RxDataPayload 거부 시 MA_TxDataPayloadCommand(MA_CommErrorReport) 발행, 토글 OFF 시 미발행"""
    gw, emitted = _make_gw(bus, codec, envelope=True, emit=True)
    got_bus = capture(bus)
    try:
        # 1) 봉투 모드에서 잘못된 MA_RxDataPayload 거부 → MA_TxDataPayloadCommand 래핑
        bad_rx = gw.envelope(
            "MA_RxDataPayload",
            {
                "RxDataPayloadID": {"UUID": str(uuid.uuid4())},
                "DataPayloadOriginatorID": {"UUID": str(uuid.uuid4())},
                "EncodedPayload": "NOT_HEX",
                "Timestamp": "2026-01-01T00:00:00.000Z",
                "MessageType": "MA_TASK_COMMAND",
                "DestinationRouting": "TOPIC_AND_SPECIFIC_DESTINATION",
            },
        )
        out = gw.handle_incoming("MA_RxDataPayload", bad_rx)
        assert out.status == "rejected"
        assert len(emitted) == 1
        _assert_comm_error(xsd, gw, *emitted[-1], expected_mt="MA_RX_DATA_PAYLOAD", wrapped=True)
        assert got_bus == []
    finally:
        gw.close()

    # 2) emit_comm_error_report=False 및 CLI --no-comm-error-report 토글 OFF 검증
    gw_off, emitted_off = _make_gw(bus, codec, envelope=False, emit=False)
    try:
        out_off = gw_off.handle_external("MA_RoutePlan", gw_off.envelope("MA_RoutePlan", route_data(gw_off, "r-off", "uav-999")))
        assert out_off.status == "rejected"
        assert emitted_off == []
        assert gw_off.counters["comm_error_emitted"] == 0
    finally:
        gw_off.close()

    args_on = build_parser().parse_args(["--gcs", S.GCS])
    assert gateway_config(args_on).emit_comm_error_report is True
    args_off = build_parser().parse_args(["--gcs", S.GCS, "--no-comm-error-report"])
    assert gateway_config(args_off).emit_comm_error_report is False

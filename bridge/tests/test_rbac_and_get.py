"""TC-BRG-010~012: Bridge RBAC 인가 강제 및 get 조회 프록시 단위 시험 (IMP-BRG-001, IMP-BRG-002, DEC-020, DEC-109, DEC-141)."""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import Awaitable, Callable

import pytest
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from swarm.v1 import common_pb2, link_pb2, sim_pb2
from swarm_api import CONTRACT_VERSION, InMemoryBus, Sample, keys, protobuf_encoding
from swarm_bridge import (
    GET_ALLOWED_KEYS,
    ROLE_PERMISSIONS,
    BridgeServer,
    check_publish,
    encode_frame,
    get_allowed,
    publish_allowed,
)


def _run(fn: Callable[[BridgeServer, InMemoryBus], Awaitable[None]]) -> None:
    async def go() -> None:
        bus = InMemoryBus()
        server = BridgeServer(bus)
        await server.start("127.0.0.1", 0)
        try:
            await asyncio.wait_for(fn(server, bus), 10)
        finally:
            await server.close()

    asyncio.run(go())


def _url(server: BridgeServer, path: str = "/bus") -> str:
    return f"ws://127.0.0.1:{server.port}{path}"


async def _recv_json(ws: ClientConnection) -> dict:
    raw = await ws.recv()
    assert isinstance(raw, str), raw
    return json.loads(raw)


async def _hello(ws: ClientConnection, payload: dict) -> dict:
    await ws.send(json.dumps(payload))
    return await _recv_json(ws)


async def _settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0.01)


def _sim_cmd_bytes(kind: str) -> bytes:
    cmd = sim_pb2.SimCommand()
    if kind == "load":
        cmd.load.scenario.name = "sc-test"
    elif kind == "fault":
        cmd.fault.entity_id = "uav-001"
    elif kind == "reset":
        cmd.reset.SetInParent()
    elif kind == "shutdown":
        cmd.shutdown.SetInParent()
    elif kind == "start":
        cmd.start.seed = 1
    elif kind == "pause":
        cmd.pause.SetInParent()
    elif kind == "resume":
        cmd.resume.SetInParent()
    elif kind == "step":
        cmd.step.frames = 1
    elif kind == "set_rate":
        cmd.set_rate.rate = 2.0
    elif kind == "set_params":
        cmd.set_params.entity_id = "uav-001"
    else:
        raise ValueError(kind)
    return cmd.SerializeToString()


# ---------------------------------------------------------------------- TC-BRG-010: 핸드셰이크·역할·쿼리
@pytest.mark.parametrize(
    ("req_role", "expected_role"),
    [
        ("admin", "admin"),
        ("control", "admin"),
        ("operator", "operator"),
        ("approver", "approver"),
        ("observer", "observer"),
    ],
)
def test_tc_brg_010_roles_and_welcome_permissions(req_role: str, expected_role: str):
    """4종 역할 + control→admin 정규화 및 welcome.permissions 반환 검증."""

    async def t(server: BridgeServer, bus: InMemoryBus) -> None:
        async with connect(_url(server)) as ws:
            w = await _hello(ws, {
                "op": "hello",
                "client": "ui-01",
                "role": req_role,
                "gcs": "gcs-01",
                "operator": "op-alpha",
            })
            assert w == {
                "op": "welcome",
                "protocol": 1,
                "contract": CONTRACT_VERSION,
                "role": expected_role,
                "operator": "op-alpha",
                "gcs": "gcs-01",
                "permissions": list(ROLE_PERMISSIONS[expected_role]),
            }
            # status 조회 확인
            await ws.send(json.dumps({"op": "status"}))
            st = await _recv_json(ws)
            assert st["op"] == "status" and st["type"] == "status"
            assert st["role"] == expected_role
            assert st["operator"] == "op-alpha"
            assert st["gcs"] == "gcs-01"
            assert st["permissions"] == list(ROLE_PERMISSIONS[expected_role])

    _run(t)


def test_tc_brg_010_query_hints_and_empty_gcs_demotes_to_observer():
    """URL 쿼리 힌트 폴백, hello 명시 우선, gcs 공백 시 강제 observer 강등, operator 오류 차단."""

    async def t(server: BridgeServer, bus: InMemoryBus) -> None:
        # 1) URL 쿼리 role/operator/gcs 폴백
        async with connect(_url(server, "/bus?role=operator&operator=op-query&gcs=gcs-01")) as ws:
            w = await _hello(ws, {"op": "hello", "client": "ui-q1"})
            assert w["role"] == "operator"
            assert w["operator"] == "op-query"
            assert w["gcs"] == "gcs-01"
            assert w["permissions"] == list(ROLE_PERMISSIONS["operator"])

        # 2) hello 명시 필드가 URL 쿼리보다 우선
        async with connect(_url(server, "/bus?role=observer&operator=op-query&gcs=gcs-01")) as ws:
            w = await _hello(ws, {"op": "hello", "client": "ui-q2", "role": "approver", "operator": "op-hello"})
            assert w["role"] == "approver"
            assert w["operator"] == "op-hello"

        # 3) gcs 비어 있으면 admin/operator/approver 모두 강제 observer
        for req_role in ("admin", "control", "operator", "approver"):
            async with connect(_url(server)) as ws:
                w = await _hello(ws, {"op": "hello", "client": "ui-nogcs", "role": req_role, "gcs": ""})
                assert w["role"] == "observer"
                assert w["gcs"] == ""
                assert w["permissions"] == ["bus_get"]

        # 4) 잘못된 operator ID는 bad_request + 1008 종료
        async with connect(_url(server)) as ws:
            err = await _hello(ws, {"op": "hello", "client": "ui-01", "role": "operator", "gcs": "gcs-01", "operator": "bad op!"})
            assert err["op"] == "error" and err["type"] == "error" and err["code"] == "bad_request"
            with pytest.raises(ConnectionClosed):
                await ws.recv()

    _run(t)


# ---------------------------------------------------------------------- TC-BRG-011: 발행 권한 매트릭스
def test_tc_brg_011_publish_matrix_unit():
    """역할 4종 × SimCommand 10종 × C2/MP 키 전수 발행 허용/거부 매트릭스."""
    admin_only = ("load", "fault", "reset", "shutdown")
    op_allowed = ("start", "pause", "resume", "step", "set_rate", "set_params")

    for kind in admin_only:
        p = _sim_cmd_bytes(kind)
        assert publish_allowed("sim/ctrl/cmd", "admin", "gcs-01", p) is True
        assert publish_allowed("sim/ctrl/cmd", "control", "gcs-01", p) is True
        assert publish_allowed("sim/ctrl/cmd", "operator", "gcs-01", p) is False
        assert publish_allowed("sim/ctrl/cmd", "approver", "gcs-01", p) is False
        assert publish_allowed("sim/ctrl/cmd", "observer", "gcs-01", p) is False

    for kind in op_allowed:
        p = _sim_cmd_bytes(kind)
        assert publish_allowed("sim/ctrl/cmd", "admin", "gcs-01", p) is True
        assert publish_allowed("sim/ctrl/cmd", "operator", "gcs-01", p) is True
        assert publish_allowed("sim/ctrl/cmd", "approver", "gcs-01", p) is False
        assert publish_allowed("sim/ctrl/cmd", "observer", "gcs-01", p) is False

    # operator의 손상된 SimCommand 페이로드는 bad_request
    ok, code, _ = check_publish("sim/ctrl/cmd", "operator", "gcs-01", b"\xff\xff\xff")
    assert not ok and code == "bad_request"

    # ApprovalResponse: admin & approver 허용, operator & observer 거부
    k_appr = "swarm/gcs-01/tx/c2/ApprovalResponse"
    assert publish_allowed(k_appr, "admin", "gcs-01") is True
    assert publish_allowed(k_appr, "approver", "gcs-01") is True
    assert publish_allowed(k_appr, "operator", "gcs-01") is False
    assert publish_allowed(k_appr, "observer", "gcs-01") is False

    # C2 Task/Formation/GroupAssignment & MP: admin & operator 허용, approver & observer 거부
    op_keys = (
        "swarm/gcs-01/tx/c2/TaskCommand",
        "swarm/gcs-01/tx/c2/FormationCommand",
        "swarm/gcs-01/tx/c2/GroupAssignment",
        "swarm/gcs-01/tx/mp/MissionPlan",
        "swarm/gcs-01/tx/mp/RoutePlan",
        "swarm/gcs-01/tx/mp/EngagementCriteria",
        "swarm/gcs-01/tx/mp/PlanModificationRequest",
    )
    for k in op_keys:
        assert publish_allowed(k, "admin", "gcs-01") is True, k
        assert publish_allowed(k, "operator", "gcs-01") is True, k
        assert publish_allowed(k, "approver", "gcs-01") is False, k
        assert publish_allowed(k, "observer", "gcs-01") is False, k

    # 타 GCS·금지 키·와일드카드: 전 역할 차단
    for k in ("swarm/gcs-02/tx/c2/ApprovalResponse", "truth/state", "onboard/uav-001/StrikeCommand", "swarm/gcs-01/tx/**"):
        for role in ("admin", "operator", "approver", "observer"):
            assert publish_allowed(k, role, "gcs-01") is False, (role, k)


def test_tc_brg_011_ws_enforcement_and_structured_error():
    """WebSocket 경계에서 권한 밖 발행은 버스에 절대 미발행되고 구조화 forbidden 오류 JSON을 반환한다."""
    CENC = protobuf_encoding("swarm.v1.SimCommand")
    LENC = protobuf_encoding("swarm.v1.LinkEnvelope")

    async def t(server: BridgeServer, bus: InMemoryBus) -> None:
        seen: list[Sample] = []
        bus.subscribe("**", seen.append)

        # 1) operator: start·TaskCommand·MissionPlan 통과 / load·fault·ApprovalResponse 차단
        async with connect(_url(server)) as ws:
            await _hello(ws, {"op": "hello", "client": "ui-op", "role": "operator", "gcs": "gcs-01"})

            await ws.send(encode_frame("sim/ctrl/cmd", CENC, _sim_cmd_bytes("load")))
            err = await _recv_json(ws)
            assert err["op"] == "error" and err["type"] == "error" and err["code"] == "forbidden"
            assert err["role"] == "operator" and err["key"] == "sim/ctrl/cmd"

            await ws.send(encode_frame("sim/ctrl/cmd", CENC, _sim_cmd_bytes("fault")))
            err = await _recv_json(ws)
            assert err["code"] == "forbidden" and err["role"] == "operator" and err["key"] == "sim/ctrl/cmd"

            await ws.send(encode_frame("swarm/gcs-01/tx/c2/ApprovalResponse", LENC, b"appr"))
            err = await _recv_json(ws)
            assert err["code"] == "forbidden" and err["role"] == "operator"
            assert err["key"] == "swarm/gcs-01/tx/c2/ApprovalResponse"

            # 거부 후에도 연결 유지되어 허용 명령이 정상 통과해야 한다
            start_p = _sim_cmd_bytes("start")
            await ws.send(encode_frame("sim/ctrl/cmd", CENC, start_p))
            await ws.send(encode_frame("swarm/gcs-01/tx/c2/TaskCommand", LENC, b"task"))
            await ws.send(encode_frame("swarm/gcs-01/tx/mp/PlanModificationRequest", LENC, b"pmr"))
            await _settle()

        assert [(s.key, s.payload) for s in seen] == [
            ("sim/ctrl/cmd", start_p),
            ("swarm/gcs-01/tx/c2/TaskCommand", b"task"),
            ("swarm/gcs-01/tx/mp/PlanModificationRequest", b"pmr"),
        ]
        seen.clear()

        # 2) approver: ApprovalResponse만 통과 / TaskCommand·sim/ctrl/cmd 차단
        async with connect(_url(server)) as ws:
            await _hello(ws, {"op": "hello", "client": "ui-ap", "role": "approver", "gcs": "gcs-01"})

            await ws.send(encode_frame("swarm/gcs-01/tx/c2/TaskCommand", LENC, b"denied"))
            err = await _recv_json(ws)
            assert err["code"] == "forbidden" and err["role"] == "approver"

            await ws.send(encode_frame("sim/ctrl/cmd", CENC, _sim_cmd_bytes("pause")))
            err = await _recv_json(ws)
            assert err["code"] == "forbidden" and err["role"] == "approver"

            await ws.send(encode_frame("swarm/gcs-01/tx/c2/ApprovalResponse", LENC, b"approved"))
            await _settle()

        assert [(s.key, s.payload) for s in seen] == [("swarm/gcs-01/tx/c2/ApprovalResponse", b"approved")]
        seen.clear()

        # 3) observer: 전량 차단
        async with connect(_url(server)) as ws:
            await _hello(ws, {"op": "hello", "client": "ui-obs", "role": "observer", "gcs": "gcs-01"})
            await ws.send(encode_frame("swarm/gcs-01/tx/c2/ApprovalResponse", LENC, b"x"))
            err = await _recv_json(ws)
            assert err["code"] == "forbidden" and err["role"] == "observer"
            await _settle()

        assert seen == []
        assert server.rejected >= 6

    _run(t)


# ---------------------------------------------------------------------- TC-BRG-012: get 조회 프록시
def test_tc_brg_012_get_allowed_whitelist():
    assert GET_ALLOWED_KEYS == ("sim/ctrl/scenario", "sim/ctrl/agent_state")
    assert get_allowed("sim/ctrl/scenario") is True
    assert get_allowed("sim/ctrl/agent_state") is True
    for bad in ("truth/state", "truth/**", "sim/ctrl/**", "sim/ctrl/*", "onboard/uav-001/Detection", ""):
        assert get_allowed(bad) is False, bad


def test_tc_brg_012_get_proxy_roundtrip_whitelist_and_errors():
    """허용 키(scenario/agent_state) get_reply 왕복, 응답자 없음 빈 samples, 화이트리스트 거부, 예외 처리."""

    async def t(server: BridgeServer, bus: InMemoryBus) -> None:
        sc = sim_pb2.Scenario(schema_version="0.1", name="brg-get-sc")
        sc_bytes = sc.SerializeToString()
        sc_enc = protobuf_encoding(sc.DESCRIPTOR.full_name)
        q_sc = bus.serve(keys.SIM_CTRL_SCENARIO, lambda _k: [Sample(keys.SIM_CTRL_SCENARIO, sc_bytes, sc_enc)])

        snap = sim_pb2.AgentStateSnapshot(
            envelopes=[
                link_pb2.LinkEnvelope(
                    header=common_pb2.Header(source="uav-001", seq=1),
                    msg_type="swarm.v1.TaskStatus",
                )
            ]
        )
        snap_bytes = snap.SerializeToString()
        snap_enc = protobuf_encoding(snap.DESCRIPTOR.full_name)

        try:
            # observer 역할도 get 조회 가능
            async with connect(_url(server)) as ws:
                await _hello(ws, {"op": "hello", "client": "ui-obs", "role": "observer"})

                # 1) op=="get"로 sim/ctrl/scenario 조회
                await ws.send(json.dumps({"op": "get", "id": "req-1", "key": "sim/ctrl/scenario", "timeout_ms": 1500}))
                rep = await _recv_json(ws)
                assert rep["op"] == "get_reply" and rep["type"] == "get_reply"
                assert rep["id"] == "req-1" and rep["key"] == "sim/ctrl/scenario" and rep["ok"] is True
                assert len(rep["samples"]) == 1
                s0 = rep["samples"][0]
                assert s0["key"] == "sim/ctrl/scenario" and s0["encoding"] == sc_enc
                assert base64.b64decode(s0["payload_b64"]) == sc_bytes

                # 2) 응답자 없는 sim/ctrl/agent_state → ok=True, samples=[]
                await ws.send(json.dumps({"type": "get", "id": "req-2", "key": "sim/ctrl/agent_state", "timeout_ms": 50}))
                rep2 = await _recv_json(ws)
                assert rep2["id"] == "req-2" and rep2["ok"] is True and rep2["samples"] == []

                # 3) 응답자 등록 후 sim/ctrl/agent_state 조회
                q_st = bus.serve(
                    keys.SIM_CTRL_AGENT_STATE,
                    lambda _k: [Sample(keys.SIM_CTRL_AGENT_STATE, snap_bytes, snap_enc)],
                )
                try:
                    await ws.send(json.dumps({"op": "get", "id": 3, "key": "sim/ctrl/agent_state", "timeout_ms": 99999}))
                    rep3 = await _recv_json(ws)
                    assert rep3["id"] == 3 and rep3["ok"] is True and len(rep3["samples"]) == 1
                    assert base64.b64decode(rep3["samples"][0]["payload_b64"]) == snap_bytes
                finally:
                    q_st.close()

                # 4) 화이트리스트 밖 키(truth/**, 와일드카드 등) → forbidden
                for bad_key in ("truth/state", "truth/**", "sim/ctrl/**"):
                    await ws.send(json.dumps({"op": "get", "id": "req-bad", "key": bad_key}))
                    err = await _recv_json(ws)
                    assert err["op"] == "error" and err["type"] == "error"
                    assert err["code"] == "forbidden" and err["key"] == bad_key

                # 5) 잘못된 인자 → bad_request
                await ws.send(json.dumps({"op": "get", "id": "", "key": "sim/ctrl/scenario"}))
                assert (await _recv_json(ws))["code"] == "bad_request"
                await ws.send(json.dumps({"op": "get", "id": "req-tm", "key": "sim/ctrl/scenario", "timeout_ms": "fast"}))
                assert (await _recv_json(ws))["code"] == "bad_request"

                # 6) 버스 get 예외 시 ok=False + error 반환
                orig_get = bus.get

                def _failing_get(keyexpr: str, timeout_s: float = 1.0):
                    assert 0.1 <= timeout_s <= 10.0
                    raise TimeoutError("backend query timed out")

                bus.get = _failing_get  # type: ignore[method-assign]
                try:
                    await ws.send(json.dumps({"op": "get", "id": "req-err", "key": "sim/ctrl/scenario", "timeout_ms": 50}))
                    rep_err = await _recv_json(ws)
                    assert rep_err["op"] == "get_reply" and rep_err["type"] == "get_reply"
                    assert rep_err["id"] == "req-err" and rep_err["ok"] is False
                    assert "TimeoutError" in rep_err["error"] and rep_err["samples"] == []
                finally:
                    bus.get = orig_get  # type: ignore[method-assign]
        finally:
            q_sc.close()

    _run(t)

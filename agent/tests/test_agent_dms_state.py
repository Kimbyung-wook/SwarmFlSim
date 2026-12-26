"""TC-AGT-188, TC-AGT-190: 기체 측 DMS DataPayloadTx→DataPayloadRx 변환 및 O-54 sim/ctrl/agent_state Queryable (IMP-AGT-080, IMP-AGT-081, DEC-141)."""

import json
import threading
import time

import pytest

from swarm.v1 import c2_pb2, common_pb2, link_pb2, options_pb2, sim_pb2
from swarm_agent import AgentRuntime, RuntimeConfig
from swarm_agent.plugins import PluginRegistry
from swarm_agent.testing import Harness, load_command, make_scenario, put_sim_command, send_c2
from swarm_api import AgentContext, BusConfig, MissionAutonomy, keys, open_bus, zenoh_available

S = common_pb2


class _DmsEchoMA(MissionAutonomy):
    """시험 전용 MA: 첫 프레임에 P2P/C2로 DataPayloadTx를 1회 송신하고, 받은 DataPayloadRx를 기록한다."""

    def on_init(self, ctx: AgentContext) -> None:
        self.c2_rx: list[c2_pb2.DataPayloadRx] = []
        self.p2p_rx: list[c2_pb2.DataPayloadRx] = []
        self._sent = False

    def on_step(self, ctx: AgentContext) -> None:
        for m in ctx.ports.c2.inbox():
            if isinstance(m, c2_pb2.DataPayloadRx):
                self.c2_rx.append(m)
        for m in ctx.ports.p2p.inbox():
            if isinstance(m, c2_pb2.DataPayloadRx):
                self.p2p_rx.append(m)
        if not self._sent and ctx.entity_id == "uav-001":
            self._sent = True
            c2_tx = c2_pb2.DataPayloadTx(
                command_id="dms-c2-01",
                content_type="application/vnd.swarm.search-result+json",
                payload=json.dumps({"ok": True}).encode("utf-8"),
                summary="uav-001 c2 dms report",
            )
            ctx.ports.c2.send(c2_tx)
            p2p_tx = c2_pb2.DataPayloadTx(
                command_id="dms-p2p-01",
                content_type="application/octet-stream",
                payload=b"\x01\x02\x03",
                destinations=["uav-002"],
                summary="uav-001 to uav-002 payload",
            )
            ctx.ports.p2p.send(p2p_tx)


def test_tc_agt_188_dms_tx_to_rx_onboard_and_inbox():
    """TC-AGT-188: DataPayloadTx 송신(C2·P2P) 및 수신 측 DataPayloadRx 변환·onboard/<id>/DataPayloadRx 발행·MA inbox 전달."""
    reg = PluginRegistry(extra_ma={"dms_echo": _DmsEchoMA})
    sc = make_scenario(2, "dms_echo")
    h = Harness(sc, registry=reg)

    onboard_rx: dict[str, list[c2_pb2.DataPayloadRx]] = {"uav-001": [], "uav-002": []}
    for uid in ("uav-001", "uav-002"):
        def _mk(eid: str):
            def _cb(s):
                onboard_rx[eid].append(c2_pb2.DataPayloadRx.FromString(s.payload))
            return _cb
        h.bus.subscribe(keys.onboard(uid, "DataPayloadRx"), _mk(uid))

    # 1) uav-001 → gcs-01 (C2), uav-001 → uav-002 (P2P) 송신 및 수신 변환
    h.core.step(4)

    gcs_dms = [m for m in h.gcs_rx if m.DESCRIPTOR.name == "DataPayloadTx"]
    assert len(gcs_dms) == 1
    assert gcs_dms[0].command_id == "dms-c2-01"
    assert gcs_dms[0].header.source == "uav-001"
    assert gcs_dms[0].content_type == "application/vnd.swarm.search-result+json"
    assert json.loads(gcs_dms[0].payload.decode("utf-8")) == {"ok": True}

    # P2P 수신 측(uav-002): onboard/uav-002/DataPayloadRx 발행 + p2p.inbox() 전달
    assert len(onboard_rx["uav-002"]) == 1
    rx_p2p = onboard_rx["uav-002"][0]
    assert rx_p2p.payload_id == "dms-p2p-01"
    assert rx_p2p.originator == "uav-001"
    assert rx_p2p.content_type == "application/octet-stream"
    assert rx_p2p.payload == b"\x01\x02\x03"
    assert rx_p2p.summary == "uav-001 to uav-002 payload"
    assert rx_p2p.header.source == "uav-002"
    ma2: _DmsEchoMA = h.rt.vehicles["uav-002"].ma
    assert len(ma2.p2p_rx) == 1 and ma2.p2p_rx[0].payload_id == "dms-p2p-01"

    # 2) GCS → uav-001 (C2) DataPayloadTx 송신 → onboard/uav-001/DataPayloadRx + c2.inbox() 전달
    from_gcs = c2_pb2.DataPayloadTx(
        command_id="gcs-dms-99",
        content_type="text/plain",
        payload=b"mission-brief",
        summary="brief from gcs",
    )
    send_c2(h.bus, "gcs-01", from_gcs, ["uav-001"])
    h.core.step(3)

    assert len(onboard_rx["uav-001"]) == 1
    rx_c2 = onboard_rx["uav-001"][0]
    assert rx_c2.payload_id == "gcs-dms-99"
    assert rx_c2.originator == "gcs-01"
    assert rx_c2.content_type == "text/plain"
    assert rx_c2.payload == b"mission-brief"
    assert rx_c2.summary == "brief from gcs"
    ma1: _DmsEchoMA = h.rt.vehicles["uav-001"].ma
    assert len(ma1.c2_rx) == 1 and ma1.c2_rx[0].payload_id == "gcs-dms-99"

    # 3) command_id가 비어 있어도 rx-<seq>로 채워진다
    no_id = c2_pb2.DataPayloadTx(content_type="application/octet-stream", payload=b"abc", summary="no-id")
    send_c2(h.bus, "gcs-01", no_id, ["uav-001"])
    h.core.step(3)
    assert len(onboard_rx["uav-001"]) == 2
    assert onboard_rx["uav-001"][1].payload_id.startswith("rx-")


def _query_snapshot(bus) -> sim_pb2.AgentStateSnapshot:
    replies = bus.get(keys.SIM_CTRL_AGENT_STATE, timeout_s=2.0)
    assert len(replies) >= 1
    snap = sim_pb2.AgentStateSnapshot()
    for s in replies:
        part = sim_pb2.AgentStateSnapshot.FromString(s.payload)
        snap.envelopes.extend(part.envelopes)
    return snap


def test_tc_agt_190_agent_state_queryable_snapshot():
    """TC-AGT-190: sim/ctrl/agent_state Queryable이 진행 중 TaskStatus와 대기 중 ApprovalRequest를 반환하고 종료/응답 뒤 제거한다."""
    sc = make_scenario(2, "waypoint", ma_params={"approval_tasks": "move_to"})
    h = Harness(sc)
    h.core.step(2)

    # 초기에는 진행 중 작업·대기 승인 없음
    snap0 = _query_snapshot(h.bus)
    assert len(snap0.envelopes) == 0

    # uav-001: hold 작업(승인 불필요 → 진행 중 TaskStatus 유지)
    t_hold = c2_pb2.TaskCommand(task_id="t-hold-1", assignees=["uav-001"])
    t_hold.hold.radius_m = 300.0
    send_c2(h.bus, "gcs-01", t_hold, ["uav-001"])

    # uav-002: move_to 작업(approval_tasks에 포함 → ApprovalRequest 대기)
    t_move = c2_pb2.TaskCommand(task_id="t-move-2", assignees=["uav-002"])
    t_move.move_to.destination.lat_deg = 37.55
    t_move.move_to.destination.lon_deg = 128.05
    t_move.move_to.destination.alt_m = 1500.0
    send_c2(h.bus, "gcs-01", t_move, ["uav-002"])

    h.core.step(5)

    snap1 = _query_snapshot(h.bus)
    by_type = [(e.header.source, e.msg_type, e) for e in snap1.envelopes]
    task_envs = [e for src, mt, e in by_type if src == "uav-001" and mt == "swarm.v1.TaskStatus"]
    ap_envs = [e for src, mt, e in by_type if src == "uav-002" and mt == "swarm.v1.ApprovalRequest"]
    assert len(task_envs) == 1
    assert len(ap_envs) == 1

    te = task_envs[0]
    assert list(te.dst) == ["gcs-01"]
    assert te.iface == options_pb2.L1_INTERFACE_C2
    st = c2_pb2.TaskStatus.FromString(te.payload)
    assert st.task_id == "t-hold-1"
    assert st.state in (S.COMMAND_STATE_ACCEPTED, S.COMMAND_STATE_EXECUTING)
    assert te.header.sim_time_us == st.header.sim_time_us
    assert te.header.seq == st.header.seq

    ae = ap_envs[0]
    assert list(ae.dst) == ["gcs-01"]
    assert ae.iface == options_pb2.L1_INTERFACE_C2
    req = c2_pb2.ApprovalRequest.FromString(ae.payload)
    assert req.task_id == "t-move-2"
    assert req.request_id

    # uav-002 승인 응답 → ApprovalRequest는 스냅샷에서 제거되고, uav-002 TaskStatus가 들어온다
    resp = c2_pb2.ApprovalResponse(request_id=req.request_id, approved=True)
    send_c2(h.bus, "gcs-01", resp, ["uav-002"])
    h.core.step(5)

    snap2 = _query_snapshot(h.bus)
    assert not any(e.msg_type == "swarm.v1.ApprovalRequest" for e in snap2.envelopes)
    active_tasks = {
        c2_pb2.TaskStatus.FromString(e.payload).task_id
        for e in snap2.envelopes
        if e.msg_type == "swarm.v1.TaskStatus"
    }
    assert active_tasks == {"t-hold-1", "t-move-2"}

    # 두 작업 모두 취소(종료 상태) → 스냅샷이 다시 비어야 한다
    send_c2(h.bus, "gcs-01", c2_pb2.TaskCommand(task_id="t-hold-1", assignees=["uav-001"], cancel=True), ["uav-001"])
    send_c2(h.bus, "gcs-01", c2_pb2.TaskCommand(task_id="t-move-2", assignees=["uav-002"], cancel=True), ["uav-002"])
    h.core.step(5)

    snap3 = _query_snapshot(h.bus)
    assert len(snap3.envelopes) == 0

    # close() 후에는 더 이상 응답하지 않는다
    h.rt.close()
    assert h.bus.get(keys.SIM_CTRL_AGENT_STATE) == []


@pytest.mark.skipif(not zenoh_available(), reason="eclipse-zenoh not installed")
def test_tc_agt_190_zenoh_threaded_queryable():
    """TC-AGT-190 (Zenoh threaded): 별도 세션이 sim/ctrl/agent_state를 조회해 스냅샷을 안전하게 받는다."""
    b_agent = open_bus(BusConfig(backend="zenoh", zenoh_mode="peer", listen=["tcp/127.0.0.1:17495"], multicast_scouting=False))
    b_gw = open_bus(BusConfig(backend="zenoh", zenoh_mode="peer", connect=["tcp/127.0.0.1:17495"], multicast_scouting=False))
    rt = AgentRuntime(b_agent, RuntimeConfig(participant="agent-q", strict=True), threaded=True)
    sc = make_scenario(1, "waypoint")
    t = threading.Thread(target=rt.run, kwargs={"max_frames": 100}, daemon=True)
    try:
        t.start()
        put_sim_command(b_gw, load_command(sc))
        deadline = time.monotonic() + 5.0
        while not rt.vehicles and time.monotonic() < deadline:
            time.sleep(0.02)
        assert "uav-001" in rt.vehicles

        # 스레드 안전 스냅샷 조회 확인 (초기 빈 스냅샷)
        replies = []
        deadline = time.monotonic() + 5.0
        while not replies and time.monotonic() < deadline:
            replies = b_gw.get(keys.SIM_CTRL_AGENT_STATE, timeout_s=0.5)
        assert len(replies) >= 1
        snap = sim_pb2.AgentStateSnapshot.FromString(replies[0].payload)
        assert len(snap.envelopes) == 0

        # 상태 1건 주입 후 조회
        st = c2_pb2.TaskStatus(task_id="z-task-1", state=S.COMMAND_STATE_EXECUTING)
        st.header.source = "uav-001"
        st.header.sim_time_us = 123_000
        with rt._state_lock:
            rt.vehicles["uav-001"].task_reports["z-task-1"] = st
        replies2 = b_gw.get(keys.SIM_CTRL_AGENT_STATE, timeout_s=2.0)
        assert len(replies2) >= 1
        snap2 = sim_pb2.AgentStateSnapshot.FromString(replies2[0].payload)
        assert len(snap2.envelopes) == 1
        assert snap2.envelopes[0].msg_type == "swarm.v1.TaskStatus"
        assert c2_pb2.TaskStatus.FromString(snap2.envelopes[0].payload).task_id == "z-task-1"
    finally:
        put_sim_command(b_gw, sim_pb2.SimCommand(issuer="test", shutdown=sim_pb2.Shutdown()))
        t.join(timeout=3.0)
        rt.close()
        b_gw.close()
        b_agent.close()

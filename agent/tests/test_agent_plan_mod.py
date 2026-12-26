"""TC-AGT-197: MPPortImpl 양방향 PlanModificationRequest / PlanModificationStatus 송수신 검증 (IMP-AGT-088, DEC-130)."""

from swarm.v1 import common_pb2, link_pb2, mp_pb2, options_pb2
from swarm_agent.plugins import PluginRegistry
from swarm_agent.testing import Harness, make_scenario
from swarm_api import MissionAutonomy, keys, protobuf_encoding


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


class _EchoMPPlugin(MissionAutonomy):
    """수신한 PlanModificationRequest를 기록하고 PlanModificationStatus + 자율 요청을 MP 포트로 회신."""

    def __init__(self) -> None:
        self.received: list[mp_pb2.PlanModificationRequest] = []
        self._sent_auto = False

    def on_init(self, ctx) -> None:
        pass

    def on_step(self, ctx) -> None:
        if not self._sent_auto:
            self._sent_auto = True
            ctx.ports.mp.send(
                mp_pb2.PlanModificationRequest(
                    request_id=f"{ctx.entity_id}-auto-1",
                    plan_id="plan-0",
                    entity_id=ctx.entity_id,
                    source="AUTO_RETARGET",
                    reason="self-test",
                )
            )
        for req in ctx.ports.mp.plan_modification_requests():
            self.received.append(req)
            ctx.ports.mp.send(
                mp_pb2.PlanModificationStatus(
                    request_id=req.request_id,
                    plan_id=req.plan_id,
                    entity_id=ctx.entity_id,
                    state=common_pb2.COMMAND_STATE_COMPLETED,
                    reason="echo-applied",
                )
            )

    def on_shutdown(self, ctx) -> None:
        pass


def test_tc_agt_197_mp_port_bidirectional_plan_modification():
    """TC-AGT-197: MPPortImpl.send(tx/mp) 및 rx/mp PlanModificationRequest 이중 버퍼 전달·엔티티 필터 검증."""
    sc = make_scenario(2, "echo_mp", seed=19)
    plugs: list[_EchoMPPlugin] = []

    class _TrackedEcho(_EchoMPPlugin):
        def __init__(self) -> None:
            super().__init__()
            plugs.append(self)

    reg = PluginRegistry(extra_ma={"echo_mp": _TrackedEcho})
    h = Harness(sc, registry=reg)
    h.run_s(0.2)

    # 1) MA -> MPPortImpl.send -> GCS 수신 (swarm/<uav>/tx/mp/PlanModificationRequest)
    tx_reqs = [m for m in h.gcs_rx if isinstance(m, mp_pb2.PlanModificationRequest)]
    assert {m.entity_id for m in tx_reqs} == {"uav-001", "uav-002"}
    assert all(m.source == "AUTO_RETARGET" for m in tx_reqs)

    # 2) GCS -> swarm/gcs-01/tx/mp/PlanModificationRequest -> 대상 기체(uav-001)만 수신 & PlanModificationStatus 회신
    ext_req = mp_pb2.PlanModificationRequest(
        request_id="ext-pmr-1",
        plan_id="plan-0",
        entity_id="uav-001",
        source="OPERATOR",
        reason="operator update",
        cancelled_task_ids=["t-old"],
    )
    _send_mp(h.bus, "gcs-01", ext_req, ["uav-001", "uav-002"])
    h.run_s(0.4)

    assert [r.request_id for r in plugs[0].received] == ["ext-pmr-1"]
    assert plugs[1].received == []  # entity_id != uav-002 필터링 확인

    statuses = [m for m in h.gcs_rx if isinstance(m, mp_pb2.PlanModificationStatus)]
    assert len(statuses) == 1
    assert statuses[0].request_id == "ext-pmr-1"
    assert statuses[0].entity_id == "uav-001"
    assert statuses[0].state == common_pb2.COMMAND_STATE_COMPLETED
    assert statuses[0].reason == "echo-applied"

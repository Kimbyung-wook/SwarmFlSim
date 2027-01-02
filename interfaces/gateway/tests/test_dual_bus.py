"""TC-GW-094: Gateway 듀얼 버스(sim_bus / l1_bus) 격리 및 --l1-bus dds 미설치 종료 코드 검증 (IMP-GW-059, DEC-142)."""

import pytest

from swarm_api import InMemoryBus, keys
from swarm_api.bus import Sample, protobuf_encoding

import samples as S
from swarm_gateway import __main__ as gw_main
from swarm_gateway.gateway import Gateway, GatewayConfig
from test_import import _task_command


def test_gateway_dual_bus_isolation(codec):
    """sim/ctrl/scenario는 sim_bus, swarm/<gcs>/{rx,tx}/**는 l1_bus로 완전히 분리된다."""
    sim_bus = InMemoryBus()
    l1_bus = InMemoryBus()
    sent: list[dict] = []

    sim_published: list[str] = []
    l1_published: list[str] = []
    s_sim = sim_bus.subscribe("**", lambda s: sim_published.append(s.key))
    s_l1 = l1_bus.subscribe("**", lambda s: l1_published.append(s.key))

    sc_bytes = S.scenario_bytes("uav-001")
    srv = sim_bus.serve(
        keys.SIM_CTRL_SCENARIO,
        lambda _k: [Sample(keys.SIM_CTRL_SCENARIO, sc_bytes, protobuf_encoding("swarm.v1.Scenario"))],
    )

    gw = Gateway(
        sim_bus,
        GatewayConfig(S.GCS, scenario_query_interval_s=0.02, envelope=False),
        codec=codec,
        sink=lambda _t, obj: sent.append(obj),
        l1_bus=l1_bus,
    )
    gw.start()
    try:
        gw.wait_scenario_query(2.0)
        assert gw.entities.snapshot()["scenario"] == ["uav-001"]

        # sim_bus에 넣은 rx는 구독하지 않고, l1_bus에 넣은 rx만 변환·출력된다
        S.deliver(sim_bus, S.task_status())
        assert len(sent) == 0

        S.deliver(l1_bus, S.task_status())
        assert len(sent) == 1
        assert "MA_TaskStatus" in sent[0]

        # 외부 명령 수신 → swarm/<gcs>/tx/c2/TaskCommand는 l1_bus에만 발행된다
        sim_published.clear()
        l1_published.clear()
        out = gw.handle_external("MA_TaskCommand", _task_command(gw, assignees=("uav-001",)))
        assert out.status == "published"
        assert any(k == keys.tx(S.GCS, keys.Iface.C2, "TaskCommand") for k in l1_published)
        assert not any(k.startswith("swarm/") for k in sim_published)
    finally:
        gw.close()
        srv.close()
        s_sim.close()
        s_l1.close()


def test_gateway_cli_l1_bus_dds_unavailable_exits_no_fallback(monkeypatch, capsys):
    """cyclonedds 미설치 환경에서 --l1-bus dds 요청 시 Silent fallback 없이 EXIT_NO_BACKEND(1)로 종료한다."""
    monkeypatch.setattr(gw_main, "dds_available", lambda: False)
    with pytest.raises(SystemExit) as exc:
        gw_main.main(["--gcs", "gcs-01", "--bus", "memory", "--l1-bus", "dds"])
    assert exc.value.code == gw_main.EXIT_NO_BACKEND
    err = capsys.readouterr().err
    assert "Cyclone DDS" in err
    assert "api/python[dds]" in err

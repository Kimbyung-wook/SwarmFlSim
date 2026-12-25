"""TC-AGT-191: AgentRuntime 및 CLI --l1-bus 듀얼 버스 격리 검증 (IMP-AGT-083, DEC-142)."""

from swarm.v1 import c2_pb2, entity_pb2, link_pb2, options_pb2, sim_pb2, vi_pb2
from swarm_agent.cli import l1_bus_config, parse_args
from swarm_agent.runtime import AgentRuntime, RuntimeConfig
from swarm_api import InMemoryBus, keys
from swarm_api.bus import protobuf_encoding


def _scenario(mode: int = sim_pb2.RUN_MODE_LOCKSTEP) -> sim_pb2.Scenario:
    sc = sim_pb2.Scenario(name="dual-bus-test")
    sc.run.mode = mode
    sc.run.frame_hz = 50
    sc.run.seed = 7
    sc.run.participants.append("agent-0")

    gcs = sc.entities.add(id="gcs-01", kind=entity_pb2.ENTITY_KIND_GCS, side=entity_pb2.SIDE_BLUE)
    _ = gcs

    uav = sc.entities.add(
        id="uav-001",
        kind=entity_pb2.ENTITY_KIND_UAV,
        side=entity_pb2.SIDE_BLUE,
        controlling_gcs="gcs-01",
    )
    uav.autonomy.ma_plugin = "waypoint"
    uav.autonomy.fa_plugin = "default"
    return sc


def _put_pb(bus: InMemoryBus, key: str, msg) -> None:
    bus.put(key, msg.SerializeToString(), protobuf_encoding(msg.DESCRIPTOR.full_name))


def _task_cmd_env(task_id: str, dst: str, rx_time_us: int) -> link_pb2.LinkEnvelope:
    cmd = c2_pb2.TaskCommand(task_id=task_id, assignees=[dst])
    cmd.header.source = "gcs-01"
    cmd.header.sim_time_us = rx_time_us
    cmd.header.seq = 1
    cmd.hold.center.lat_deg = 37.5
    cmd.hold.center.lon_deg = 127.0
    cmd.hold.center.alt_m = 200.0
    cmd.hold.radius_m = 100.0
    env = link_pb2.LinkEnvelope(
        dst=[dst],
        iface=options_pb2.L1_INTERFACE_C2,
        msg_type=cmd.DESCRIPTOR.full_name,
        payload=cmd.SerializeToString(),
        rx_time_us=rx_time_us,
    )
    env.header.source = "gcs-01"
    env.header.sim_time_us = rx_time_us
    env.header.seq = 1
    return env


def test_agent_runtime_dual_bus_isolation():
    """sim_bus는 내부 제어/항법/FrameDone만, l1_bus는 swarm/<id>/{tx,rx}/**만 오간다."""
    sim_bus = InMemoryBus()
    l1_bus = InMemoryBus()

    sim_seen: list[str] = []
    l1_seen: list[str] = []
    s_sim = sim_bus.subscribe("**", lambda s: sim_seen.append(s.key))
    s_l1 = l1_bus.subscribe("**", lambda s: l1_seen.append(s.key))

    rt = AgentRuntime(
        sim_bus,
        RuntimeConfig(participant="agent-0", vi_report_hz=50.0),
        threaded=False,
        l1_bus=l1_bus,
    )
    try:
        rt.load(_scenario(sim_pb2.RUN_MODE_REALTIME))

        # sim_bus에 잘못 발행된 L1 rx는 무시되고 l1_bus의 L1 rx만 수신된다.
        _put_pb(sim_bus, keys.rx("uav-001", keys.Iface.C2, "TaskCommand"), _task_cmd_env("bad-sim", "uav-001", 0))
        _put_pb(l1_bus, keys.rx("uav-001", keys.Iface.C2, "TaskCommand"), _task_cmd_env("good-l1", "uav-001", 0))

        # NavigationBatch + ClockTick은 sim_bus로만 투입
        nb = vi_pb2.NavigationBatch()
        nb.header.frame = 1
        nb.header.sim_time_us = 20_000
        rep = nb.reports.add()
        rep.header.source = "uav-001"
        rep.header.frame = 1
        rep.header.sim_time_us = 20_000
        rep.kinematics.position.lat_deg = 37.5
        rep.kinematics.position.lon_deg = 127.0
        rep.kinematics.position.alt_m = 200.0
        _put_pb(sim_bus, keys.NAVIGATION_BATCH, nb)

        tk = sim_pb2.ClockTick(frame=1, sim_time_us=20_000, dt_us=20_000, mode=sim_pb2.RUN_MODE_REALTIME)
        _put_pb(sim_bus, keys.CLOCK_TICK, tk)

        # Agent가 발행한 ControlBatch·sim/param은 sim_bus에만, swarm/uav-001/tx/**는 l1_bus에만 존재
        assert any(k == keys.control_batch("agent-0") for k in sim_seen)
        assert not any(k.startswith("swarm/uav-001/tx/") for k in sim_seen)
        assert any(k.startswith("swarm/uav-001/tx/") for k in l1_seen)
        assert not any(k.startswith(("sim/", "onboard", "truth/")) for k in l1_seen)

        # l1_bus로 받은 good-l1 작업만 수락되고 sim_bus의 bad-sim은 수신되지 않아야 한다
        v = rt.vehicles["uav-001"]
        assert "good-l1" in v.task_reports
        assert "bad-sim" not in v.task_reports
    finally:
        rt.close()
        s_sim.close()
        s_l1.close()


def test_agent_cli_l1_bus_args_and_lockstep_reliable():
    """--l1-bus 및 --dds-* 옵션 파싱과 lockstep 시 dds_reliable_all 자동 활성화를 검증한다."""
    a_empty = parse_args(["--participant", "agent-0"])
    assert l1_bus_config(a_empty, lockstep=True) is None

    a_dds = parse_args([
        "--participant", "agent-0",
        "--bus", "zenoh",
        "--l1-bus", "dds",
        "--dds-domain", "7",
        "--dds-peer", "127.0.0.1",
        "--dds-format", "cal",
        "--no-multicast",
    ])
    cfg_rt = l1_bus_config(a_dds, lockstep=False)
    assert cfg_rt is not None
    assert cfg_rt.backend == "dds"
    assert cfg_rt.dds_domain == 7
    assert cfg_rt.dds_peers == ["127.0.0.1"]
    assert cfg_rt.dds_wire_format == "cal"
    assert cfg_rt.multicast_scouting is False
    assert cfg_rt.dds_reliable_all is False

    cfg_ls = l1_bus_config(a_dds, lockstep=True)
    assert cfg_ls is not None and cfg_ls.dds_reliable_all is True

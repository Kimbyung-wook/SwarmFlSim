"""실행 파일 swarm-agent (IMP-AGT-008, DEC-026).

시나리오는 sim/ctrl/cmd의 LoadScenario로 받는다. --scenario를 주면 시작할 때 파일에서도 읽는다
(swarm_core --scenario로 시작해 LoadScenario가 버스에 나오지 않는 경우).
"""

import argparse
import logging
import signal
import sys
import time
from pathlib import Path

from google.protobuf import json_format

from swarm.v1 import sim_pb2
from swarm_api import BusConfig, open_bus, open_l1_bus

from .plugins import PluginRegistry
from .runtime import AgentRuntime, RuntimeConfig

log = logging.getLogger("swarm_agent")


def add_bus_args(p: argparse.ArgumentParser) -> None:
    """공통 버스 옵션 (docs/10_contracts.md §3.4)"""
    g = p.add_argument_group("bus")
    g.add_argument("--bus", default="", help="zenoh | memory (기본: zenoh가 있으면 zenoh)")
    g.add_argument("--l1-bus", default="", choices=("", "zenoh", "dds", "memory"),
                   help="A-GRA MA L1 경계 백엔드 (비우면 --bus와 동일 세션 공유, DEC-142)")
    g.add_argument("--zenoh-config", default="", help="Zenoh 설정 파일")
    g.add_argument("--zenoh-mode", default="", help="peer | client | router")
    g.add_argument("--connect", action="append", default=[], help="연결 엔드포인트 (반복 가능)")
    g.add_argument("--listen", action="append", default=[], help="수신 엔드포인트 (반복 가능)")
    g.add_argument("--no-multicast", action="store_true", help="멀티캐스트 탐색을 끈다")
    g.add_argument("--dds-domain", type=int, default=0, help="Cyclone DDS 도메인 ID (0..232, 기본 0)")
    g.add_argument("--dds-config", default="", help="Cyclone DDS XML 설정 파일")
    g.add_argument("--dds-peer", action="append", default=[], help="Cyclone DDS 유니캐스트 피어 IP (반복 가능)")
    g.add_argument("--dds-format", choices=("swarm", "cal"), default="swarm", help="DDS 와이어 형식 (기본 swarm)")
    g.add_argument("--dds-reliable-all", action="store_true", help="DDS 전 채널 RELIABLE 강제 (lockstep용)")


def bus_config(a: argparse.Namespace) -> BusConfig:
    return BusConfig(backend=a.bus, zenoh_config_file=a.zenoh_config, zenoh_mode=a.zenoh_mode,
                     connect=a.connect, listen=a.listen, multicast_scouting=not a.no_multicast)


def l1_bus_config(a: argparse.Namespace, *, lockstep: bool = False) -> BusConfig | None:
    """--l1-bus가 지정되면 L1 전용 BusConfig를 반환한다 (IMP-AGT-083, DEC-142)."""
    if not getattr(a, "l1_bus", ""):
        return None
    return BusConfig(
        backend=a.l1_bus,
        zenoh_config_file=a.zenoh_config,
        zenoh_mode=a.zenoh_mode,
        connect=a.connect,
        listen=a.listen,
        multicast_scouting=not a.no_multicast,
        dds_domain=a.dds_domain,
        dds_config_file=a.dds_config,
        dds_peers=a.dds_peer,
        dds_wire_format=a.dds_format,
        dds_reliable_all=bool(a.dds_reliable_all or lockstep),
    )


def read_scenario(path: str) -> sim_pb2.Scenario:
    """.pb(swarm.v1.Scenario 바이너리), proto JSON, 또는 시나리오 JSON(swarm_scenario가 있을 때)"""
    p = Path(path)
    data = p.read_bytes()
    if p.suffix != ".json":
        return sim_pb2.Scenario.FromString(data)
    try:
        return json_format.Parse(data.decode("utf-8"), sim_pb2.Scenario())
    except json_format.ParseError:
        pass
    try:
        import swarm_scenario
    except ImportError as e:
        raise SystemExit(f"{path}: not proto JSON, and swarm_scenario is not installed") from e
    return swarm_scenario.to_proto(swarm_scenario.load(p))


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="swarm-agent", description="Vehicle Agent 런타임 (WP3)")
    p.add_argument("--participant", default="agent-0", help="lockstep 참여자 ID (sim/clock/done/<id>)")
    p.add_argument("--entities", action="append", default=[],
                   help="맡을 기체 ID, 쉼표 구분·반복 가능. 없으면 AutonomySpec이 있는 기체 전부")
    p.add_argument("--scenario", default="", help="시작할 때 읽을 시나리오 파일")
    p.add_argument("--frames", type=int, default=0, help="n 틱 처리 후 종료")
    p.add_argument("--activity-max-hz", type=float, default=10.0,
                   help="임무장비·VI 상태 변화 보고의 키별 최대 빈도(Hz, 모의 시간). 키는 Sensor·Jammer가 (메시지, payload_id), "
                        "Strike가 (메시지, payload_id, weapon_entity), SystemStatus가 기체당 하나, "
                        "FlightCommandStatus가 command_id별. 0 이하면 제한 없음. "
                        "임무장비 1 Hz 전체 보고와 NavigationReport 주기 보고는 이와 별개 (DEC-056, DEC-063, DEC-071)")
    p.add_argument("--vi-report-hz", type=float, default=1.0,
                   help="NavigationReport를 GCS에 보내는 빈도(Hz, 모의 시간). 0 이하면 끈다 (DEC-071)")
    p.add_argument("--profile", default="",
                   help="틱 단계별 계측 결과 JSON 경로(프레임 위상별, 기본 꺼짐). 환경 변수 SWARM_AGENT_PROFILE로도 켠다 (DEC-086)")
    p.add_argument("--list-plugins", action="store_true", help="등록된 MA/FA 플러그인 이름을 출력하고 종료")
    p.add_argument("-v", "--verbose", action="store_true")
    h = p.add_argument_group("test harness (DEC-113, 시험 전용, 기본 꺼짐)")
    h.add_argument("--harness-stomp", default="", metavar="HOST:PORT",
                   help="A-GRA 시험 하네스 STOMP 브로커. 주면 --harness-vehicle 기체의 VI·MS 포트를 onboard 대신 하네스로 주고받는다")
    h.add_argument("--harness-vehicle", default="", help="하네스로 돌릴 기체 ID (기본: 맡은 기체 중 첫 번째)")
    h.add_argument("--harness-system-uuid", default="c5a0850c-282d-3211-b852-b92eb618a4ad",
                   help="UCI MessageHeader.SystemID (하네스 platform_system_id)")
    h.add_argument("--harness-schema-version", default="005.0a.ASK", help="UCI MessageHeader.SchemaVersion")
    h.add_argument("--harness-no-inject", action="store_true", help="시작 신호에 시험 작업을 넣지 않는다")
    add_bus_args(p)
    return p.parse_args(argv)


def start_harness(a: argparse.Namespace, rt: AgentRuntime):
    """--harness-stomp가 있을 때만 swarm_gateway를 읽는다 (DEC-113)"""
    if not a.harness_stomp:
        return None
    from .harness_bridge import HarnessBridge, HarnessConfig
    host, _, port = a.harness_stomp.rpartition(":")
    bridge = HarnessBridge(HarnessConfig(host=host or "127.0.0.1", port=int(port), vehicle=a.harness_vehicle,
                                         system_uuid=a.harness_system_uuid, schema_version=a.harness_schema_version,
                                         inject=not a.harness_no_inject))
    bridge.start()
    rt.harness = bridge
    return bridge


def main(argv: list[str] | None = None) -> int:
    a = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    registry = PluginRegistry()
    if a.list_plugins:
        print("swarm.ma:", ", ".join(registry.names("swarm.ma")))
        print("swarm.fa:", ", ".join(registry.names("swarm.fa")))
        return 0
    entities = {e for arg in a.entities for e in arg.split(",") if e} or None
    initial_scenario = read_scenario(a.scenario) if a.scenario else None
    is_lockstep = bool(initial_scenario is not None and initial_scenario.run.mode == sim_pb2.RUN_MODE_LOCKSTEP)
    bus = open_bus(bus_config(a))
    try:
        l1_bus = open_l1_bus(bus, l1_bus_config(a, lockstep=is_lockstep))
    except Exception:
        bus.close()
        raise
    rt = AgentRuntime(bus, RuntimeConfig(participant=a.participant, entities=entities,
                                         activity_max_hz=a.activity_max_hz, vi_report_hz=a.vi_report_hz,
                                         profile=a.profile),
                      registry, threaded=True, l1_bus=l1_bus)
    harness = start_harness(a, rt)
    if initial_scenario is not None:
        rt.load(initial_scenario)

    stop = False

    def on_signal(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, on_signal)
    log.info("swarm-agent participant=%s l1_bus=%s ready", a.participant, a.l1_bus or "(shared)")
    t0 = time.perf_counter()
    try:
        rt.run(max_frames=a.frames, should_stop=lambda: stop)
    finally:
        s = rt.stats
        wall = time.perf_counter() - t0
        if s.ticks:
            fs = sorted(s.frame_s)
            log.info("ticks=%d vehicles=%d wall=%.1fs ma=%.3fms/tick fa=%.3fms/tick frame p50=%.3fms p99=%.3fms",
                     s.ticks, len(rt.vehicles), wall, 1e3 * s.ma_s / s.ticks, 1e3 * s.fa_s / s.ticks,
                     1e3 * fs[len(fs) // 2], 1e3 * fs[int(len(fs) * 0.99)])
        rt.close()
        if harness is not None:
            log.info("harness counters %s", dict(harness.counters))
            harness.close()
        if l1_bus is not bus:
            l1_bus.close()
        bus.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

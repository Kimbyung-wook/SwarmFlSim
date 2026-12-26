"""TC-API-016: 선택적 Eclipse Cyclone DDS 백엔드 단위 및 라이브 검증 (DEC-142)."""

import pathlib
import sys
import threading
import time

import pytest

from swarm_api import BusConfig, InMemoryBus, dds_available, keys, open_bus, open_l1_bus, protobuf_encoding
from swarm_api.dds_bus import (
    EndpointTarget,
    build_unicast_xml,
    cal_dds_topic,
    escape_cal_topic,
    resolve_put_target,
    resolve_subscribe_targets,
)
from swarm_api.keys import Iface

# ------------------------------------------------------------------ 순수 단위 시험 (cyclonedds 미설치 환경에서도 실행)


def test_escape_cal_topic_matches_agra_lacal_convention():
    assert escape_cal_topic("swarm.c2") == "swarm/c2"
    assert escape_cal_topic("my_topic-1.sub") == "my__topic_h1/sub"
    assert cal_dds_topic("swarm.c2", True) == "cal/r/swarm/c2"
    assert cal_dds_topic("swarm.vi", False) == "cal/b/swarm/vi"


def test_resolve_put_target_swarm_and_cal():
    t_cmd = resolve_put_target("swarm/uav-001/rx/c2/TaskCommand", wire_format="swarm")
    assert t_cmd == EndpointTarget("swarm/rx/r/c2", "swarm.uav-001", True)

    t_nav = resolve_put_target("swarm/uav-001/tx/vi/NavigationReport", wire_format="swarm", reliable_all=False)
    assert t_nav == EndpointTarget("swarm/tx/b/vi", "swarm.uav-001", False)

    t_nav_ls = resolve_put_target("swarm/uav-001/tx/vi/NavigationReport", wire_format="swarm", reliable_all=True)
    assert t_nav_ls == EndpointTarget("swarm/tx/r/vi", "swarm.uav-001", True)

    t_cal_ext = resolve_put_target("cal/swarm.c2/MA_TaskCommand", wire_format="cal")
    assert t_cal_ext == EndpointTarget("cal/r/swarm/c2", "", True)

    t_cal_swarm = resolve_put_target("swarm/uav-001/rx/c2/TaskCommand", wire_format="cal")
    assert t_cal_swarm == EndpointTarget("cal/r/swarm/rx/c2", "swarm.uav-001", True)

    with pytest.raises(ValueError, match="wildcard"):
        resolve_put_target("swarm/*/tx/c2/TaskCommand", wire_format="swarm")


def test_resolve_subscribe_targets_partition_and_qos():
    tx_all = resolve_subscribe_targets("swarm/*/tx/**", wire_format="swarm", reliable_all=False)
    assert len(tx_all) == 10  # 5 ifaces * 2 QoS
    assert all(ep.partition == "swarm.*" for ep in tx_all)
    assert all(ep.topic.startswith("swarm/tx/") for ep in tx_all)

    u1_rx_ls = resolve_subscribe_targets("swarm/uav-001/rx/**", wire_format="swarm", reliable_all=True)
    assert len(u1_rx_ls) == 5
    assert all(ep.partition == "swarm.uav-001" and ep.reliable for ep in u1_rx_ls)

    cal_c2 = resolve_subscribe_targets("cal/swarm.c2/*", wire_format="cal", reliable_all=False)
    assert cal_c2 == [
        EndpointTarget("cal/r/swarm/c2", "", True),
        EndpointTarget("cal/b/swarm/c2", "", False),
    ]


def test_build_unicast_xml_includes_participant_index_auto():
    xml_default = build_unicast_xml()
    assert '<NetworkInterface address="127.0.0.1"/>' in xml_default
    assert "<AllowMulticast>false</AllowMulticast>" in xml_default
    assert "<ParticipantIndex>auto</ParticipantIndex>" in xml_default
    assert "<MaxAutoParticipantIndex>64</MaxAutoParticipantIndex>" in xml_default
    assert '<Peer address="127.0.0.1"/>' in xml_default

    xml_multi = build_unicast_xml(["127.0.0.1", "10.0.0.5"])
    assert '<NetworkInterface address="127.0.0.1"/>' not in xml_multi
    assert '<Peer address="127.0.0.1"/>' in xml_multi
    assert '<Peer address="10.0.0.5"/>' in xml_multi


def test_open_l1_bus_and_no_silent_fallback(monkeypatch):
    from swarm_api import bus as bus_mod

    sim_bus = open_bus(BusConfig(backend="memory"))
    assert open_l1_bus(sim_bus, None) is sim_bus
    assert open_l1_bus(sim_bus, BusConfig(backend="")) is sim_bus
    alt = open_l1_bus(sim_bus, BusConfig(backend="memory"))
    assert isinstance(alt, InMemoryBus) and alt is not sim_bus

    monkeypatch.setattr(bus_mod, "dds_available", lambda: False)
    with pytest.raises(ValueError, match="uv sync --extra dds"):
        open_l1_bus(sim_bus, BusConfig(backend="dds"))


# ------------------------------------------------------------------ 라이브 Cyclone DDS 시험 (cyclonedds 설치 환경)


def _dds_cfg(wire_format: str = "swarm", domain: int = 43) -> BusConfig:
    return BusConfig(
        backend="dds",
        multicast_scouting=False,
        dds_domain=domain,
        dds_peers=["127.0.0.1"],
        dds_wire_format=wire_format,
        dds_reliable_all=True,
    )


@pytest.mark.skipif(not dds_available(), reason="cyclonedds not installed")
def test_dds_swarm_envelope_partition_isolation_and_ordered_200():
    """TC-API-016: SwarmEnvelope 두 세션 pub/sub + Partition 격리 + ordered 200건 순차성 + 무교착 close."""
    a = open_bus(_dds_cfg("swarm", domain=43))
    b = open_bus(_dds_cfg("swarm", domain=43))
    try:
        u1_got: list = []
        u2_got: list = []
        ready = threading.Event()
        done = threading.Event()
        lock = threading.Lock()
        n = 200

        def on_u1(s):
            if s.payload == b"PING":
                ready.set()
                return
            with lock:
                u1_got.append(s)
                if len(u1_got) >= n:
                    done.set()

        def on_u2(s):
            with lock:
                u2_got.append(s)

        sub1 = b.subscribe(keys.rx_all("uav-001"), on_u1, ordered=True)
        sub2 = b.subscribe(keys.rx_all("uav-002"), on_u2, ordered=True)

        k1 = keys.rx("uav-001", Iface.C2, "TaskCommand")
        enc = protobuf_encoding("swarm.v1.LinkEnvelope")

        deadline = time.monotonic() + 5.0
        while not ready.is_set() and time.monotonic() < deadline:
            a.put(k1, b"PING", enc)
            ready.wait(0.05)
        assert ready.is_set(), "DDS discovery/ready ping timed out"

        for i in range(n):
            a.put(k1, i.to_bytes(4, "big"), enc)

        assert done.wait(10.0), f"received {len(u1_got)}/{n} ordered samples"
        time.sleep(0.1)
        sub1.close()
        sub2.close()

        assert len(u1_got) == n
        assert [int.from_bytes(s.payload, "big") for s in u1_got] == list(range(n))
        assert all(s.key == k1 and s.encoding == enc for s in u1_got)
        assert u2_got == [], "Partition must isolate uav-001 from uav-002"
    finally:
        a.close()
        b.close()


@pytest.mark.skipif(not dds_available(), reason="cyclonedds not installed")
def test_dds_cal_envelope_roundtrip():
    """TC-API-016: CalEnvelope(dds_wire_format='cal') cal/swarm.c2/MA_TaskCommand 및 swarm/... 왕복."""
    a = open_bus(_dds_cfg("cal", domain=43))
    b = open_bus(_dds_cfg("cal", domain=43))
    try:
        cal_got: list = []
        swarm_got: list = []
        done_cal = threading.Event()
        done_swarm = threading.Event()

        def on_cal(s):
            cal_got.append(s)
            done_cal.set()

        def on_swarm(s):
            swarm_got.append(s)
            done_swarm.set()

        sub_cal = b.subscribe("cal/swarm.c2/*", on_cal, ordered=True)
        sub_swarm = b.subscribe(keys.rx_all("uav-001"), on_swarm, ordered=True)

        k_cal = "cal/swarm.c2/MA_TaskCommand"
        p_cal = b'{"CommandID":"abc"}'
        k_sw = keys.rx("uav-001", Iface.C2, "TaskCommand")
        p_sw = b"proto-bytes"
        enc_sw = protobuf_encoding("swarm.v1.LinkEnvelope")

        deadline = time.monotonic() + 5.0
        while not (done_cal.is_set() and done_swarm.is_set()) and time.monotonic() < deadline:
            if not done_cal.is_set():
                a.put(k_cal, p_cal, "application/json")
            if not done_swarm.is_set():
                a.put(k_sw, p_sw, enc_sw)
            time.sleep(0.05)

        sub_cal.close()
        sub_swarm.close()
        assert cal_got and cal_got[0].key == k_cal and cal_got[0].payload == p_cal
        assert cal_got[0].encoding == "application/json"
        assert swarm_got and swarm_got[0].key == k_sw and swarm_got[0].payload == p_sw
        assert swarm_got[0].encoding == enc_sw
    finally:
        a.close()
        b.close()


@pytest.mark.skipif(not dds_available(), reason="cyclonedds not installed")
def test_dds_cal_envelope_wire_compat_with_agra_lacal():
    """TC-API-016: third_party/agra_lacal/server/backend_dds.py의 실제 CalEnvelope 클래스와 양방향 와이어 호환."""
    repo_root = pathlib.Path(__file__).resolve().parents[3]
    lacal_root = repo_root / "third_party" / "agra_lacal"
    if not (lacal_root / "server" / "backend_dds.py").exists():
        pytest.skip("third_party/agra_lacal submodule not present")

    if str(lacal_root) not in sys.path:
        sys.path.insert(0, str(lacal_root))

    from cyclonedds.core import Policy, Qos
    from cyclonedds.domain import DomainParticipant
    from cyclonedds.pub import DataWriter
    from cyclonedds.sub import DataReader
    from cyclonedds.topic import Topic
    from cyclonedds.util import duration
    from server.backend_dds import CalEnvelope as LacalCalEnvelope, dds_topic_name

    bus = open_bus(_dds_cfg("cal", domain=43))
    dp = DomainParticipant(43)
    try:
        qos = Qos(Policy.Reliability.Reliable(duration(seconds=1)), Policy.History.KeepLast(100))
        t_c2 = Topic(dp, dds_topic_name("swarm.c2", True), LacalCalEnvelope)
        lacal_writer = DataWriter(dp, t_c2, qos=qos)
        lacal_reader = DataReader(dp, t_c2, qos=qos)

        # 1) agra_lacal -> DdsBus
        rx_from_lacal: list = []
        ev_in = threading.Event()
        sub = bus.subscribe("cal/swarm.c2/MA_TaskCommand", lambda s: (rx_from_lacal.append(s), ev_in.set()))

        payload_in = b'{"MessageHeader":{"SchemaVersion":"006.0.ASK"}}'
        deadline = time.monotonic() + 5.0
        while not ev_in.is_set() and time.monotonic() < deadline:
            lacal_writer.write(
                LacalCalEnvelope("MA_TaskCommand", "swarm.c2", "sys-1", "external_c2", "calsrv-1", 1, payload_in)
            )
            ev_in.wait(0.05)
        sub.close()
        assert rx_from_lacal, "DdsBus did not receive agra_lacal CalEnvelope"
        assert rx_from_lacal[0].key == "cal/swarm.c2/MA_TaskCommand"
        assert rx_from_lacal[0].payload == payload_in
        assert rx_from_lacal[0].encoding == "application/json"

        # 2) DdsBus -> agra_lacal
        payload_out = b'{"Status":"ACCEPTED"}'
        got_by_lacal: list = []
        deadline = time.monotonic() + 5.0
        while not got_by_lacal and time.monotonic() < deadline:
            bus.put("cal/swarm.c2/MA_TaskStatus", payload_out, "application/json")
            taken = lacal_reader.take(16)
            for item in taken:
                if getattr(item, "message_name", "") == "MA_TaskStatus" and bytes(item.payload) == payload_out:
                    got_by_lacal.append(item)
            if not got_by_lacal:
                time.sleep(0.05)

        assert got_by_lacal, "agra_lacal DataReader did not receive DdsBus CalEnvelope"
        assert got_by_lacal[0].cal_topic == "swarm.c2"
        assert got_by_lacal[0].encoding == 1
    finally:
        bus.close()
        dp = None


@pytest.mark.skipif(not dds_available(), reason="cyclonedds not installed")
def test_dds_serve_and_get_raise_not_implemented():
    bus = open_bus(_dds_cfg("swarm", domain=43))
    try:
        with pytest.raises(NotImplementedError):
            bus.serve(keys.SIM_CTRL_SCENARIO, lambda _: [])
        with pytest.raises(NotImplementedError):
            bus.get(keys.SIM_CTRL_SCENARIO, 0.1)
    finally:
        bus.close()

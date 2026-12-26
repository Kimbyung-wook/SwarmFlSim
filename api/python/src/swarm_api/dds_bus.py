"""IMP-API-031: swarm_api.Bus의 선택적 Eclipse Cyclone DDS 백엔드 (DEC-142).

- 공개 OMG DDS 1.4 / RTPS / Cyclone DDS Python API와 공개 OMG IDL 규칙만 사용한다.
- Cyclone DDS가 IdlStruct 필드 타입을 런타임에 해석하므로 ``from __future__ import annotations``를 쓰지 않는다.
- GIL 교착 방지: DDS Listener를 사용하지 않고 단일 ``dds-rx-worker`` 스레드 + ``WaitSet`` + ``ReadCondition`` +
  ``GuardCondition``으로 샘플을 회수·순차 전달한다.
"""

import logging
import pathlib
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .keys import keyexpr_matches

if TYPE_CHECKING:
    from .bus import BusConfig, QueryHandler, Sample, Subscription

log = logging.getLogger("swarm_api.dds_bus")

L1_IFACES = ("c2", "vi", "ms", "mp", "p2p")
L1_DIRS = ("tx", "rx")

BEST_EFFORT_MSGS = frozenset(
    {
        "NavigationReport",
        "PeerStatus",
        "TrackShare",
        "Detection",
        "PeerAlgorithmMessage",
        "MA_NavigationReport",
        "MA_PositionReport",
        "PositionReport",
        "MA_PackagePartnerStatusReport",
        "MA_Entity",
    }
)


def is_reliable_swarm(iface: str, msg: str, reliable_all: bool = False) -> bool:
    if reliable_all:
        return True
    if iface in ("c2", "mp"):
        return True
    return msg not in BEST_EFFORT_MSGS


def is_reliable_cal(msg: str, reliable_all: bool = False) -> bool:
    if reliable_all:
        return True
    return msg not in BEST_EFFORT_MSGS


def escape_cal_topic(cal_topic: str) -> str:
    """agra_lacal backend_dds.py와 동일한 가역 토픽 이스케이프."""
    return cal_topic.replace("_", "__").replace("-", "_h").replace(".", "/")


def cal_dds_topic(cal_topic: str, reliable: bool) -> str:
    return f"cal/{'r' if reliable else 'b'}/{escape_cal_topic(cal_topic)}"


def build_unicast_xml(peers: Sequence[str] = ()) -> str:
    """멀티캐스트 비활성(--no-multicast) 단일/다중 호스트 유니캐스트 디스커버리 XML."""
    peer_list = list(peers) if peers else ["127.0.0.1"]
    loopback_only = all(p in ("127.0.0.1", "localhost", "::1") for p in peer_list)
    iface_xml = '<Interfaces><NetworkInterface address="127.0.0.1"/></Interfaces>' if loopback_only else ""
    peer_xml = "".join(f'<Peer address="{p}"/>' for p in peer_list)
    return (
        f"<CycloneDDS><Domain><General>{iface_xml}<AllowMulticast>false</AllowMulticast></General>"
        "<Discovery><ParticipantIndex>auto</ParticipantIndex>"
        "<MaxAutoParticipantIndex>64</MaxAutoParticipantIndex>"
        f"<Peers>{peer_xml}</Peers></Discovery></Domain></CycloneDDS>"
    )


@dataclass(frozen=True)
class EndpointTarget:
    topic: str
    partition: str
    reliable: bool


def resolve_put_target(
    key: str,
    *,
    wire_format: str = "swarm",
    partition_prefix: str = "swarm",
    reliable_all: bool = False,
) -> EndpointTarget:
    """발행 키를 DDS (topic, partition, reliable)로 매핑한다."""
    if "*" in key:
        raise ValueError(f"wildcard in put key: {key!r}")
    segs = key.split("/")
    prefix = partition_prefix or "swarm"

    if wire_format == "cal":
        if len(segs) >= 3 and segs[0] == "cal":
            cal_topic, msg_name = segs[1], segs[2]
            rel = is_reliable_cal(msg_name, reliable_all)
            return EndpointTarget(cal_dds_topic(cal_topic, rel), "", rel)
        if len(segs) >= 5 and segs[0] == "swarm" and segs[2] in L1_DIRS and segs[3] in L1_IFACES:
            entity, direction, iface, msg_name = segs[1], segs[2], segs[3], segs[4]
            cal_topic = f"swarm.{direction}.{iface}"
            rel = is_reliable_swarm(iface, msg_name, reliable_all)
            return EndpointTarget(cal_dds_topic(cal_topic, rel), f"{prefix}.{entity}", rel)
        rel = reliable_all
        return EndpointTarget(cal_dds_topic("swarm.other", rel), f"{prefix}._other", rel)

    if wire_format == "swarm":
        if len(segs) >= 5 and segs[0] == "swarm" and segs[2] in L1_DIRS and segs[3] in L1_IFACES:
            entity, direction, iface, msg_name = segs[1], segs[2], segs[3], segs[4]
            rel = is_reliable_swarm(iface, msg_name, reliable_all)
            return EndpointTarget(f"swarm/{direction}/{'r' if rel else 'b'}/{iface}", f"{prefix}.{entity}", rel)
        rel = reliable_all
        return EndpointTarget(f"swarm/other/{'r' if rel else 'b'}", f"{prefix}._other", rel)

    raise ValueError(f"unsupported dds_wire_format: {wire_format!r} (expected 'swarm' or 'cal')")


def resolve_subscribe_targets(
    keyexpr: str,
    *,
    wire_format: str = "swarm",
    partition_prefix: str = "swarm",
    reliable_all: bool = False,
) -> list[EndpointTarget]:
    """구독 키 표현식을 대상 DDS (topic, partition, reliable) 목록으로 매핑한다."""
    segs = keyexpr.split("/")
    prefix = partition_prefix or "swarm"
    qoss = (True,) if reliable_all else (True, False)
    out: list[EndpointTarget] = []

    if wire_format == "cal":
        if segs and segs[0] == "cal" and len(segs) >= 2:
            for rel in qoss:
                out.append(EndpointTarget(cal_dds_topic(segs[1], rel), "", rel))
            return out
        if segs and segs[0] == "swarm":
            entity_seg = segs[1] if len(segs) > 1 else "**"
            dir_seg = segs[2] if len(segs) > 2 else "**"
            iface_seg = segs[3] if len(segs) > 3 else "**"
            part = f"{prefix}.*" if "*" in entity_seg else f"{prefix}.{entity_seg}"
            dirs = (dir_seg,) if dir_seg in L1_DIRS else L1_DIRS
            ifaces = (iface_seg,) if iface_seg in L1_IFACES else L1_IFACES
            for d in dirs:
                for i in ifaces:
                    cal_t = f"swarm.{d}.{i}"
                    for rel in qoss:
                        out.append(EndpointTarget(cal_dds_topic(cal_t, rel), part, rel))
            return out
        for rel in qoss:
            out.append(EndpointTarget(cal_dds_topic("swarm.other", rel), f"{prefix}._other", rel))
        return out

    if wire_format == "swarm":
        if segs and segs[0] == "swarm":
            entity_seg = segs[1] if len(segs) > 1 else "**"
            dir_seg = segs[2] if len(segs) > 2 else "**"
            iface_seg = segs[3] if len(segs) > 3 else "**"
            part = f"{prefix}.*" if "*" in entity_seg else f"{prefix}.{entity_seg}"
            dirs = (dir_seg,) if dir_seg in L1_DIRS else L1_DIRS
            ifaces = (iface_seg,) if iface_seg in L1_IFACES else L1_IFACES
            for d in dirs:
                for i in ifaces:
                    for rel in qoss:
                        out.append(EndpointTarget(f"swarm/{d}/{'r' if rel else 'b'}/{i}", part, rel))
            return out
        if keyexpr == "**":
            all_part = f"{prefix}.*"
            for d in L1_DIRS:
                for i in L1_IFACES:
                    for rel in qoss:
                        out.append(EndpointTarget(f"swarm/{d}/{'r' if rel else 'b'}/{i}", all_part, rel))
        for rel in qoss:
            out.append(EndpointTarget(f"swarm/other/{'r' if rel else 'b'}", f"{prefix}._other", rel))
        return out

    raise ValueError(f"unsupported dds_wire_format: {wire_format!r} (expected 'swarm' or 'cal')")


# ------------------------------------------------------------------ Cyclone DDS 런타임 바인딩 (지연 정의)

_DOMAIN_LOCK = threading.Lock()
_DOMAINS: dict[int, Any] = {}
_TYPES_CACHE: tuple[Any, Any] | None = None


def _idl_types() -> tuple[Any, Any]:
    global _TYPES_CACHE
    if _TYPES_CACHE is not None:
        return _TYPES_CACHE

    from cyclonedds.idl import IdlStruct
    from cyclonedds.idl.types import sequence, uint8

    @dataclass
    class SwarmEnvelope(IdlStruct, typename="swarm_dds::SwarmEnvelope"):
        key: str
        encoding: str
        payload: sequence[uint8]

    @dataclass
    class CalEnvelope(IdlStruct, typename="lacal::CalEnvelope"):
        message_name: str
        cal_topic: str
        src_system: str
        src_service: str
        server_id: str
        encoding: uint8
        payload: sequence[uint8]

    _TYPES_CACHE = (SwarmEnvelope, CalEnvelope)
    return _TYPES_CACHE


class _SubRecord:
    def __init__(self, keyexpr: str, callback: Callable[["Sample"], None]):
        self.keyexpr = keyexpr
        self.callback = callback
        self.active = True


class _DdsSubscription:
    def __init__(self, bus: "DdsBus", rec: _SubRecord):
        self._bus = bus
        self._rec: _SubRecord | None = rec

    def close(self) -> None:
        if self._rec is not None:
            self._bus._remove_sub(self._rec)
            self._rec = None


class DdsBus:
    """Eclipse Cyclone DDS 기반 ASB 백엔드 (DEC-142).

    - 인스턴스(프로세스)당 단일 DomainParticipant를 공유한다.
    - DDS Listener를 쓰지 않고 단일 WaitSet 스레드(``dds-rx-worker``)에서 콜백을 순차 호출한다.
    """

    def __init__(self, config: "BusConfig"):
        from cyclonedds.core import (
            DDSException,
            DDSStatus,
            GuardCondition,
            InstanceState,
            Policy,
            Qos,
            ReadCondition,
            SampleState,
            ViewState,
            WaitSet,
        )
        from cyclonedds.domain import Domain, DomainParticipant
        from cyclonedds.pub import DataWriter, Publisher
        from cyclonedds.sub import DataReader, Subscriber
        from cyclonedds.topic import Topic
        from cyclonedds.util import duration

        if not (0 <= config.dds_domain <= 232):
            raise ValueError(f"dds_domain must be in 0..232, got {config.dds_domain}")
        if config.dds_wire_format not in ("swarm", "cal"):
            raise ValueError(f"unsupported dds_wire_format: {config.dds_wire_format!r} (expected 'swarm' or 'cal')")

        self._config = config
        self._domain = int(config.dds_domain)
        self._prefix = config.dds_partition_prefix or "swarm"
        self._wire_format = config.dds_wire_format
        self._cal_format = self._wire_format == "cal"
        self._reliable_all = bool(config.dds_reliable_all)

        self._SwarmEnvelope, self._CalEnvelope = _idl_types()
        self._DDSStatus = DDSStatus
        self._Policy = Policy
        self._Qos = Qos
        self._ReadCondition = ReadCondition
        self._SampleState = SampleState
        self._ViewState = ViewState
        self._InstanceState = InstanceState
        self._Topic = Topic
        self._Publisher = Publisher
        self._Subscriber = Subscriber
        self._DataWriter = DataWriter
        self._DataReader = DataReader
        self._duration = duration

        xml = ""
        if config.dds_config_file:
            xml = pathlib.Path(config.dds_config_file).read_text(encoding="utf-8")
        elif not config.multicast_scouting:
            xml = build_unicast_xml(config.dds_peers)

        if xml:
            with _DOMAIN_LOCK:
                if self._domain not in _DOMAINS:
                    try:
                        _DOMAINS[self._domain] = Domain(self._domain, xml)
                    except DDSException:
                        pass

        self._dp: Any = DomainParticipant(self._domain)
        self._waitset: Any = WaitSet(self._dp)
        self._wakeup: Any = GuardCondition(self._dp)
        self._waitset.attach(self._wakeup)

        self._lock = threading.Lock()
        self._topics: dict[str, Any] = {}
        self._publishers: dict[str, Any] = {}
        self._writers: dict[tuple[str, str], Any] = {}
        self._subscribers: dict[str, Any] = {}
        self._readers: dict[tuple[str, str], Any] = {}
        self._cond_readers: list[tuple[Any, Any]] = []
        self._subs: list[_SubRecord] = []
        self._rx_by_entity: dict[str, list[_SubRecord]] = {}
        self._generic_subs: list[_SubRecord] = []

        self._running = True
        self._closed = False
        self._thread = threading.Thread(target=self._rx_loop, name="dds-rx-worker", daemon=True)
        self._thread.start()

    def _data_qos(self, reliable: bool) -> Any:
        Policy, Qos, duration = self._Policy, self._Qos, self._duration
        if reliable:
            if self._reliable_all:
                return Qos(
                    Policy.Reliability.Reliable(duration(seconds=1)),
                    Policy.History.KeepAll,
                    Policy.ResourceLimits(max_samples=4096),
                )
            return Qos(Policy.Reliability.Reliable(duration(seconds=1)), Policy.History.KeepLast(100))
        return Qos(Policy.Reliability.BestEffort, Policy.History.KeepLast(10))

    def _ensure_topic_locked(self, name: str) -> Any:
        t = self._topics.get(name)
        if t is None:
            dtype = self._CalEnvelope if self._cal_format else self._SwarmEnvelope
            t = self._Topic(self._dp, name, dtype)
            self._topics[name] = t
        return t

    def _ensure_publisher_locked(self, partition: str) -> Any:
        pub = self._publishers.get(partition)
        if pub is None:
            if partition:
                pub = self._Publisher(self._dp, qos=self._Qos(self._Policy.Partition([partition])))
            else:
                pub = self._Publisher(self._dp)
            self._publishers[partition] = pub
        return pub

    def _ensure_writer_locked(self, ep: EndpointTarget) -> tuple[Any, bool]:
        wkey = (ep.topic, ep.partition)
        w = self._writers.get(wkey)
        if w is not None:
            return w, False
        topic = self._ensure_topic_locked(ep.topic)
        pub = self._ensure_publisher_locked(ep.partition)
        w = self._DataWriter(pub, topic, qos=self._data_qos(ep.reliable))
        self._writers[wkey] = w
        return w, True

    def _wait_publication_matched(self, writer: Any) -> None:
        """lockstep 프레임 0 유실 방지 (DEC-142 Phase 2): 락 밖에서 최초 1회 SEDP 매칭 대기(최대 100 ms)."""
        deadline = time.monotonic() + 0.1
        pm_bit = self._DDSStatus.PublicationMatched
        while time.monotonic() < deadline:
            try:
                if writer.get_status_changes() & pm_bit:
                    return
            except Exception:  # noqa: BLE001
                return
            time.sleep(0.001)

    def _ensure_subscriber_locked(self, partition: str) -> Any:
        sub = self._subscribers.get(partition)
        if sub is None:
            if partition:
                sub = self._Subscriber(self._dp, qos=self._Qos(self._Policy.Partition([partition])))
            else:
                sub = self._Subscriber(self._dp)
            self._subscribers[partition] = sub
        return sub

    def _ensure_reader_locked(self, ep: EndpointTarget) -> None:
        rkey = (ep.topic, ep.partition)
        if rkey in self._readers:
            return
        topic = self._ensure_topic_locked(ep.topic)
        sub = self._ensure_subscriber_locked(ep.partition)
        reader = self._DataReader(sub, topic, qos=self._data_qos(ep.reliable))
        mask = self._SampleState.Any | self._ViewState.Any | self._InstanceState.Any
        cond = self._ReadCondition(reader, mask)
        self._readers[rkey] = reader
        self._cond_readers.append((cond, reader))
        self._waitset.attach(cond)

    def put(self, key: str, payload: bytes, encoding: str) -> None:
        ep = resolve_put_target(
            key,
            wire_format=self._wire_format,
            partition_prefix=self._prefix,
            reliable_all=self._reliable_all,
        )
        segs = key.split("/")
        if self._cal_format:
            if len(segs) >= 3 and segs[0] == "cal":
                cal_topic, msg_name = segs[1], segs[2]
                enc_byte = 1 if (not encoding or "json" in encoding) else 2
                env = self._CalEnvelope(msg_name, cal_topic, "", "", "", enc_byte, payload)
            elif len(segs) >= 5 and segs[0] == "swarm" and segs[2] in L1_DIRS and segs[3] in L1_IFACES:
                entity, direction, iface, msg_name = segs[1], segs[2], segs[3], segs[4]
                cal_topic = f"swarm.{direction}.{iface}"
                enc_byte = 1 if "json" in encoding else 2
                env = self._CalEnvelope(msg_name, cal_topic, entity, key, encoding, enc_byte, payload)
            else:
                enc_byte = 1 if "json" in encoding else 2
                env = self._CalEnvelope(segs[-1] if segs else key, "swarm.other", "", key, encoding, enc_byte, payload)
        else:
            env = self._SwarmEnvelope(key, encoding, payload)

        with self._lock:
            if self._closed:
                raise RuntimeError("DdsBus is closed")
            writer, created = self._ensure_writer_locked(ep)
        if created and self._reliable_all:
            self._wait_publication_matched(writer)
        writer.write(env)

    @staticmethod
    def _exact_rx_entity(keyexpr: str) -> str | None:
        """``swarm/<eid>/rx/**`` 패턴이면 ``<eid>``를 반환(O(1) 엔티티별 디스패치용)."""
        if keyexpr.startswith("swarm/") and keyexpr.endswith("/rx/**"):
            eid = keyexpr[6:-6]
            if eid and "/" not in eid and "*" not in eid:
                return eid
        return None

    def subscribe(self, keyexpr: str, callback: Callable[["Sample"], None], *, ordered: bool = False) -> "Subscription":
        # ordered=True 여부와 무관하게 단일 dds-rx-worker 스레드가 순차 전달한다 (DEC-083)
        _ = ordered
        targets = resolve_subscribe_targets(
            keyexpr,
            wire_format=self._wire_format,
            partition_prefix=self._prefix,
            reliable_all=self._reliable_all,
        )
        rec = _SubRecord(keyexpr, callback)
        rx_eid = self._exact_rx_entity(keyexpr)
        with self._lock:
            if self._closed:
                raise RuntimeError("DdsBus is closed")
            for ep in targets:
                self._ensure_reader_locked(ep)
            self._subs.append(rec)
            if rx_eid is not None:
                self._rx_by_entity.setdefault(rx_eid, []).append(rec)
            else:
                self._generic_subs.append(rec)
            self._wakeup.set(True)
        return _DdsSubscription(self, rec)

    def _remove_sub(self, rec: _SubRecord) -> None:
        rx_eid = self._exact_rx_entity(rec.keyexpr)
        with self._lock:
            rec.active = False
            try:
                self._subs.remove(rec)
            except ValueError:
                pass
            if rx_eid is not None:
                lst = self._rx_by_entity.get(rx_eid)
                if lst is not None:
                    try:
                        lst.remove(rec)
                    except ValueError:
                        pass
                    if not lst:
                        del self._rx_by_entity[rx_eid]
            else:
                try:
                    self._generic_subs.remove(rec)
                except ValueError:
                    pass
            if not self._closed and self._wakeup is not None:
                self._wakeup.set(True)

    def serve(self, keyexpr: str, handler: "QueryHandler") -> "Subscription":
        _ = (keyexpr, handler)
        raise NotImplementedError("dds backend does not support queryable; use zenoh for sim/ctrl/**")

    def get(self, keyexpr: str, timeout_s: float = 1.0) -> list["Sample"]:
        _ = (keyexpr, timeout_s)
        raise NotImplementedError("dds backend does not support queryable; use zenoh for sim/ctrl/**")

    def _decode_sample(self, env: Any) -> "Sample":
        from .bus import Sample

        raw_payload = bytes(env.payload)
        if self._cal_format:
            svc = env.src_service or ""
            if svc.startswith("swarm/"):
                return Sample(svc, raw_payload, env.server_id or "")
            key = f"cal/{env.cal_topic}/{env.message_name}"
            enc = "application/json" if env.encoding == 1 else ("application/protobuf" if env.encoding == 2 else "")
            return Sample(key, raw_payload, enc)
        return Sample(env.key, raw_payload, env.encoding)

    def _rx_loop(self) -> None:
        wait_dur = self._duration(milliseconds=100)
        while self._running:
            try:
                self._waitset.wait(wait_dur)
                self._wakeup.set(False)
            except Exception:  # noqa: BLE001
                if not self._running:
                    break
                continue
            if not self._running:
                break

            with self._lock:
                cond_readers = list(self._cond_readers)
                rx_by_entity = {k: list(v) for k, v in self._rx_by_entity.items()}
                generic_subs = list(self._generic_subs)

            batch: list[Any] = []
            for cond, reader in cond_readers:
                if not cond.triggered:
                    continue
                while self._running:
                    try:
                        taken = reader.take(64)
                    except Exception:  # noqa: BLE001
                        break
                    if not taken:
                        break
                    for env in taken:
                        # valid_data가 있는 실제 데이터 샘플만 전달 (InvalidSample 제외)
                        if hasattr(env, "payload"):
                            batch.append(self._decode_sample(env))
                    if len(taken) < 64:
                        break

            for sample in batch:
                key = sample.key
                if rx_by_entity and key.startswith("swarm/"):
                    p1 = key.find("/", 6)
                    if p1 != -1 and key.startswith("/rx/", p1):
                        e_subs = rx_by_entity.get(key[6:p1])
                        if e_subs:
                            for sub in e_subs:
                                if sub.active:
                                    try:
                                        sub.callback(sample)
                                    except Exception:  # noqa: BLE001
                                        log.exception("dds subscriber callback error on %s", key)
                for sub in generic_subs:
                    if not sub.active:
                        continue
                    if keyexpr_matches(sub.keyexpr, key):
                        try:
                            sub.callback(sample)
                        except Exception:  # noqa: BLE001
                            log.exception("dds subscriber callback error on %s", key)

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._running = False
            for s in self._subs:
                s.active = False
            self._subs.clear()
            self._rx_by_entity.clear()
            self._generic_subs.clear()
            if self._wakeup is not None:
                self._wakeup.set(True)

        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=2.0)

        with self._lock:
            self._cond_readers.clear()
            self._readers.clear()
            self._writers.clear()
            self._subscribers.clear()
            self._publishers.clear()
            self._topics.clear()
            self._waitset = None
            self._wakeup = None
            self._dp = None

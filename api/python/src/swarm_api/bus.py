"""ASB(Abstract Service Bus) 계약 (PRP-NET-001).

InMemoryBus는 각 WP의 단독 시험용이다. 프로세스 간 통신은 open_bus()로 Zenoh 백엔드를 연다 (DEC-026).
Zenoh 백엔드는 선택 의존성이다: uv sync --extra zenoh (eclipse-zenoh)
"""

import json
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from .keys import keyexpr_matches


@dataclass(frozen=True)
class Sample:
    key: str
    payload: bytes
    encoding: str  # 예: "application/protobuf;swarm.v1.LinkEnvelope"


class Subscription(Protocol):
    def close(self) -> None: ...


class Bus(Protocol):
    def put(self, key: str, payload: bytes, encoding: str) -> None: ...

    # ordered=True: 이 버스의 ordered 구독 콜백은 모두 수신 스레드 하나에서 링크 도착 순서대로 불린다 (DEC-083).
    # 콜백이 수신을 막으므로 큐에 넣기만 하는 짧은 콜백에만 쓴다
    def subscribe(self, keyexpr: str, callback: Callable[[Sample], None], *, ordered: bool = False) -> Subscription: ...

    # IMP-API-026 (DEC-109): keyexpr 조회에 답한다. handler는 요청 키 표현을 받아 답할 샘플 목록을 돌려준다.
    # 반환 객체의 close()로 응답을 멈춘다
    def serve(self, keyexpr: str, handler: Callable[[str], Sequence[Sample]]) -> Subscription: ...

    # IMP-API-026 (DEC-109): keyexpr을 조회해 timeout_s 안에 온 응답 샘플을 돌려준다. 응답자가 없으면 빈 목록
    def get(self, keyexpr: str, timeout_s: float = 1.0) -> list[Sample]: ...

    def close(self) -> None: ...


QueryHandler = Callable[[str], Sequence[Sample]]


def protobuf_encoding(full_name: str) -> str:
    return f"application/protobuf;{full_name}"


class _InMemorySubscription:
    def __init__(self, bus: "InMemoryBus", keyexpr: str, callback: Callable[[Sample], None]):
        self._bus = bus
        self.keyexpr = keyexpr
        self.callback = callback

    def close(self) -> None:
        self._bus._subs.discard(self)


class _InMemoryServer:
    def __init__(self, bus: "InMemoryBus", keyexpr: str, handler: QueryHandler):
        self._bus = bus
        self.keyexpr = keyexpr
        self.handler = handler

    def close(self) -> None:
        self._bus._servers.discard(self)


class InMemoryBus:
    """동기식 단일 프로세스 버스. put 안에서 일치하는 구독 콜백을 바로 호출한다."""

    def __init__(self) -> None:
        self._subs: set[_InMemorySubscription] = set()
        self._servers: set[_InMemoryServer] = set()

    def put(self, key: str, payload: bytes, encoding: str) -> None:
        if "*" in key:
            raise ValueError(f"wildcard in put key: {key!r}")
        sample = Sample(key, payload, encoding)
        for sub in list(self._subs):
            if keyexpr_matches(sub.keyexpr, key):
                sub.callback(sample)

    def subscribe(self, keyexpr: str, callback: Callable[[Sample], None], *, ordered: bool = False) -> Subscription:
        # put 안에서 바로 부르므로 늘 순서대로다. ordered는 받기만 한다
        sub = _InMemorySubscription(self, keyexpr, callback)
        self._subs.add(sub)
        return sub

    def serve(self, keyexpr: str, handler: QueryHandler) -> Subscription:
        srv = _InMemoryServer(self, keyexpr, handler)
        self._servers.add(srv)
        return srv

    def get(self, keyexpr: str, timeout_s: float = 1.0) -> list[Sample]:
        # 동기식: 키 표현이 겹치는(한쪽이 다른 쪽을 포함하는) 응답자를 바로 부른다. timeout_s는 쓰지 않는다
        out: list[Sample] = []
        for srv in list(self._servers):
            if keyexpr_matches(srv.keyexpr, keyexpr) or keyexpr_matches(keyexpr, srv.keyexpr):
                out.extend(s for s in srv.handler(keyexpr) if keyexpr_matches(keyexpr, s.key))
        return out

    def close(self) -> None:
        self._subs.clear()
        self._servers.clear()


class _ZenohSubscription:
    def __init__(self, sub: Any):
        self._sub = sub

    def close(self) -> None:
        if self._sub is not None:
            self._sub.undeclare()
            self._sub = None


# DEC-043: lockstep 장벽과 데이터링크 경로
LOCKSTEP_PATH_PREFIXES = ("sim/clock/", "swarm/")
# OPN-077(B): 세션 하나가 미리 선언해 두는 발행자 수 상한 (기체 100대 Agent의 발행 키 수보다 넉넉히)
MAX_DECLARED_PUBLISHERS = 16384


class ZenohBus:
    """Zenoh 백엔드. 구독 콜백은 Zenoh 내부 스레드에서 호출된다."""

    def __init__(self, config: "BusConfig"):
        import zenoh

        conf = zenoh.Config.from_file(config.zenoh_config_file) if config.zenoh_config_file else zenoh.Config()
        if config.zenoh_mode:
            conf.insert_json5("mode", json.dumps(config.zenoh_mode))
        if config.connect:
            conf.insert_json5("connect/endpoints", json.dumps(list(config.connect)))
        if config.listen:
            conf.insert_json5("listen/endpoints", json.dumps(list(config.listen)))
        if not config.multicast_scouting:
            conf.insert_json5("scouting/multicast/enabled", "false")
        self._session = zenoh.open(conf)
        self._zenoh = zenoh
        self._publishers: dict[str, Any] = {}
        self._pub_lock = threading.Lock()

    def _publisher(self, key: str) -> Any:
        # OPN-077(B): 키마다 발행자를 한 번 선언해 다시 쓴다. 세션 put은 매번 자기 세션의 구독까지 경로를 맞춰 보므로
        # 구독이 많은 세션(Agent, DEC-100)에서 put 비용이 커진다. QoS는 세션 put과 같고 같은 세션의 같은 우선순위
        # 큐로 나가므로 키 사이 송신 순서는 그대로다 (DEC-043, DEC-083). 상한을 넘는 키는 세션 put으로 보낸다
        pub = self._publishers.get(key)
        if pub is not None or len(self._publishers) >= MAX_DECLARED_PUBLISHERS:
            return pub
        with self._pub_lock:
            pub = self._publishers.get(key)
            if pub is None and len(self._publishers) < MAX_DECLARED_PUBLISHERS:
                pub = self._session.declare_publisher(
                    key,
                    priority=self._zenoh.Priority.DATA,
                    congestion_control=self._congestion(key),
                    express=False,
                )
                self._publishers[key] = pub
        return pub

    def _congestion(self, key: str) -> Any:
        # DEC-043: lockstep 경로 키는 같은 우선순위·BLOCK으로 보내 혼잡 시 버리지 않고 링크 큐 하나의 순서를 지킨다
        return (
            self._zenoh.CongestionControl.BLOCK
            if key.startswith(LOCKSTEP_PATH_PREFIXES)
            else self._zenoh.CongestionControl.DROP
        )

    def put(self, key: str, payload: bytes, encoding: str) -> None:
        if "*" in key:
            raise ValueError(f"wildcard in put key: {key!r}")
        pub = self._publisher(key)
        if pub is not None:
            pub.put(payload, encoding=encoding or None)
            return
        self._session.put(
            key,
            payload,
            encoding=encoding or None,
            priority=self._zenoh.Priority.DATA,
            congestion_control=self._congestion(key),
            express=False,
        )

    def subscribe(self, keyexpr: str, callback: Callable[[Sample], None], *, ordered: bool = False) -> Subscription:
        def on_sample(z: Any) -> None:
            callback(Sample(str(z.key_expr), z.payload.to_bytes(), str(z.encoding)))

        # zenoh-python 기본(indirect=True)은 구독마다 다른 스레드에서 콜백을 불러 구독 간 순서가 깨진다.
        # ordered면 수신 스레드에서 바로 불러 C++ 버스와 같은 순서를 지킨다 (DEC-083, D-33).
        # indirect는 zenoh-python에서 unstable 표시다. 버전을 올릴 때 TC-API-008로 확인한다
        handler = self._zenoh.handlers.Callback(on_sample, indirect=False) if ordered else on_sample
        return _ZenohSubscription(self._session.declare_subscriber(keyexpr, handler))

    def serve(self, keyexpr: str, handler: QueryHandler) -> Subscription:
        def on_query(q: Any) -> None:
            for s in handler(str(q.key_expr)):
                q.reply(s.key, s.payload, encoding=s.encoding or None)

        return _ZenohSubscription(self._session.declare_queryable(keyexpr, on_query))

    def get(self, keyexpr: str, timeout_s: float = 1.0) -> list[Sample]:
        out: list[Sample] = []
        for reply in self._session.get(keyexpr, timeout=max(timeout_s, 0.001)):
            ok = reply.ok
            if ok is not None:
                out.append(Sample(str(ok.key_expr), ok.payload.to_bytes(), str(ok.encoding)))
        return out

    def close(self) -> None:
        with self._pub_lock:
            pubs, self._publishers = list(self._publishers.values()), {}
        for pub in pubs:
            pub.undeclare()
        self._session.close()


@dataclass
class BusConfig:
    """C++ swarm::bus::BusConfig와 같은 항목 (DEC-026, DEC-142)"""

    backend: str = ""  # "zenoh" | "dds" | "memory". 비우면 default_backend()
    zenoh_config_file: str = ""
    zenoh_mode: str = ""  # peer | client | router
    connect: Sequence[str] = field(default_factory=list)
    listen: Sequence[str] = field(default_factory=list)
    multicast_scouting: bool = True
    # 선택적 Cyclone DDS 백엔드 옵션 (DEC-142)
    dds_domain: int = 0
    dds_config_file: str = ""
    dds_peers: Sequence[str] = field(default_factory=list)
    dds_partition_prefix: str = "swarm"
    dds_wire_format: str = "swarm"  # "swarm" | "cal"
    dds_reliable_all: bool = False


def zenoh_available() -> bool:
    try:
        import zenoh  # noqa: F401
    except ImportError:
        return False
    return True


def dds_available() -> bool:
    """선택 의존성 cyclonedds(DEC-142)가 설치·적재 가능한지 반환한다."""
    try:
        import cyclonedds  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def _available_backends() -> str:
    names: list[str] = []
    if zenoh_available():
        names.append("zenoh")
    if dds_available():
        names.append("dds")
    names.append("memory")
    return ", ".join(names)


def default_backend() -> str:
    return "zenoh" if zenoh_available() else "memory"


def open_bus(config: BusConfig | None = None) -> Bus:
    """버스를 연다. 지원하지 않는 백엔드(또는 미설치 dds 명시 요청)면 ValueError (Silent fallback 금지)."""
    config = config or BusConfig()
    backend = config.backend or default_backend()
    if backend == "memory":
        return InMemoryBus()
    if backend == "zenoh" and zenoh_available():
        return ZenohBus(config)
    if backend == "dds":
        if dds_available():
            from .dds_bus import DdsBus

            return DdsBus(config)
        raise ValueError(
            "bus backend 'dds' requested, but 'cyclonedds' is not installed. "
            f"Install with: uv sync --extra dds (available: {_available_backends()})"
        )
    raise ValueError(f"unsupported bus backend: {backend} (available: {_available_backends()})")


def open_l1_bus(sim_bus: Bus, l1_config: BusConfig | None = None) -> Bus:
    """듀얼 버스(B안, DEC-142) 헬퍼.

    l1_config가 None이거나 backend가 비어 있으면 기존 sim_bus를 그대로 재사용하고,
    명시적 l1_config(예: backend='dds')가 주어지면 별도 버스를 연다.
    """
    if l1_config is None or not l1_config.backend:
        return sim_bus
    return open_bus(l1_config)

"""IMP-UI-021, IMP-BRG-001, IMP-BRG-002: 브리지 프로토콜 v1 서버 (DEC-027, DEC-020, DEC-006, DEC-109, DEC-141).

- 한 WebSocket 연결이 한 클라이언트다. 첫 텍스트 프레임은 hello여야 한다.
- 역할 4종(admin/operator/approver/observer, control→admin 정규화)별 서버 측 발행 강제.
- 구독은 클라이언트별로 버스에 따로 선언하고, max_hz > 0이면 키마다 주기 안의 마지막 메시지만 보낸다.
- 허용 키 화이트리스트(sim/ctrl/scenario, sim/ctrl/agent_state)에 대해 get/get_reply 조회 프록시를 제공한다.
- 버스 콜백(Zenoh 스레드)은 call_soon_threadsafe로 이벤트 루프에 넘긴다. 송신은 클라이언트별 큐 하나로 순서를 지키고,
  큐가 넘치면 오래된 것부터 버린다(느린 브라우저가 다른 클라이언트와 버스를 막지 않게).
"""

import asyncio
import base64
import json
import logging
import threading
from collections import deque
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any
from urllib.parse import parse_qs, urlsplit

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response

from swarm_api import CONTRACT_VERSION, Bus, Sample, keys

from .frame import (
    FLAG_AGGREGATED,
    FLAG_DROPPED_BEFORE,
    FLAG_HAS_KEY,
    FLAG_HAS_TOPIC_ID,
    PROTO_V1,
    PROTO_V2,
    FrameError,
    decode_frame,
    decode_frame_v2,
    encode_frame,
    encode_frame_v2,
)
from .rbac import (
    ACCEPTED_ROLES,
    GET_TIMEOUT_DEFAULT_MS,
    GET_TIMEOUT_MAX_MS,
    GET_TIMEOUT_MIN_MS,
    check_operator_id,
    check_publish,
    get_allowed,
    permissions_for,
    publish_allowed,
    resolve_effective_role,
)

log = logging.getLogger("swarm_bridge")

PROTOCOL_VERSION = PROTO_V1
MAX_PROTOCOL_VERSION = PROTO_V2
DEFAULT_PORT = 8765
WS_PATH = "/bus"
ROLES = ACCEPTED_ROLES
DRAIN_BATCH = 512  # 이벤트 루프를 한 번에 잡고 처리하는 샘플 수 상한
DROP_LOG_PERIOD_S = 5.0
_MAX_U16 = 0xFFFF


class ProtocolError(Exception):
    def __init__(self, code: str, msg: str, *, key: str | None = None):
        super().__init__(msg)
        self.code = code
        self.msg = msg
        self.key = key


@dataclass
class BridgeOptions:
    queue_limit: int = 4096  # 클라이언트별 송신 대기 프레임 수
    hello_timeout_s: float = 10.0


def _query_hints(ws: ServerConnection) -> dict[str, str]:
    """접속 URL 쿼리(/bus?role=...&operator=...&gcs=...)에서 초기 힌트를 추출한다."""
    req = getattr(ws, "request", None)
    path = getattr(req, "path", "") if req is not None else ""
    if "?" not in path:
        return {}
    qs = parse_qs(urlsplit(path).query, keep_blank_values=False)
    return {k: vals[0] for k, vals in qs.items() if vals}


def _check_id(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise ProtocolError("bad_request", f"{field} must be a string")
    try:
        return keys.check_entity_id(value)
    except ValueError as e:
        raise ProtocolError("bad_request", f"{field}: {e}") from e


class _Subscription:
    """클라이언트 구독 하나. 키별 다운샘플 상태를 가진다 (같은 키는 주기 안에서 마지막 메시지만)"""

    def __init__(
        self,
        client: "_Client",
        sub_id: int,
        keyexpr: str,
        max_hz: float,
        *,
        wire_sub_id: int = 0,
        filter_entities: frozenset[str] = frozenset(),
    ):
        self.client = client
        self.id = sub_id
        self.wire_sub_id = wire_sub_id
        self.keyexpr = keyexpr
        self.wildcard = ("*" in keyexpr) or ("$" in keyexpr)
        self.filter_entities = filter_entities
        self.fixed_announced = False
        self.fixed_encoding = ""
        self.period = 1.0 / max_hz if max_hz > 0 else 0.0
        self._last_sent: dict[str, float] = {}
        self._pending: dict[str, Sample] = {}
        self._timers: dict[str, asyncio.TimerHandle] = {}
        self._bus_sub: Any = None
        self.closed = False

    def _passes_filter(self, key: str) -> bool:
        if not self.filter_entities:
            return True
        parts = key.split("/")
        # link/outcome/<src>/<dst>, link/state/<a>/<b>, swarm/<id>/... 등 엔티티 포함 여부 검사
        return any(p in self.filter_entities for p in parts[1:])

    def open(self, bus: Bus) -> None:
        def on_bus(sample: Sample) -> None:  # 버스 스레드
            self.client.post(self, sample)

        self._bus_sub = bus.subscribe(self.keyexpr, on_bus)

    def on_sample(self, sample: Sample) -> None:
        if self.closed or not self._passes_filter(sample.key):
            return
        if self.period == 0.0:
            self.client.send_sample(sample, self)
            return
        if sample.key in self._timers:  # 이미 대기 중이면 최신값만 바꾼다(순서 유지)
            self._pending[sample.key] = sample
            return
        now = self.client.loop.time()
        last = self._last_sent.get(sample.key)
        if last is None or now - last >= self.period:
            self._last_sent[sample.key] = now
            self.client.send_sample(sample, self)
            return
        self._pending[sample.key] = sample
        self._timers[sample.key] = self.client.loop.call_at(last + self.period, self._flush, sample.key)

    def _flush(self, key: str) -> None:
        self._timers.pop(key, None)
        sample = self._pending.pop(key, None)
        if sample is not None and not self.closed:
            self._last_sent[key] = self.client.loop.time()
            self.client.send_sample(sample, self)

    def close(self) -> None:
        self.closed = True
        for t in self._timers.values():
            t.cancel()
        self._timers.clear()
        self._pending.clear()
        if self._bus_sub is not None:
            self._bus_sub.close()
            self._bus_sub = None


class _Client:
    def __init__(self, server: "BridgeServer", ws: ServerConnection):
        self.server = server
        self.ws = ws
        self.loop = asyncio.get_running_loop()
        self.query_hints = _query_hints(ws)
        self.name = ""
        self.role = ""
        self.operator = ""
        self.gcs: str | None = None
        self.protocol = PROTO_V1
        self.subs: dict[int, _Subscription] = {}
        self._next_wire_sub_id = 1
        self._next_topic_id = 1
        self._topics: dict[tuple[str, str], int] = {}
        self._dropped_since_send = False
        self._queue: deque[str | bytes] = deque()
        self._wake = asyncio.Event()
        self._get_tasks: set[asyncio.Task[Any]] = set()
        self.published = 0
        self.rejected = 0
        self.dropped = 0
        self.closed = False
        # 버스 스레드 → 이벤트 루프 인수 대기열. 샘플마다 call_soon_threadsafe를 부르지 않고 묶어서 넘긴다 (IMP-UI-057)
        self._inbox: deque[tuple[_Subscription, Sample]] = deque()
        self._inbox_lock = threading.Lock()
        self._inbox_armed = False
        self._last_drop_log = 0.0

    # 버스 스레드에서 호출 ----------------------------------------------
    def post(self, sub: "_Subscription", sample: Sample) -> None:
        self._inbox.append((sub, sample))
        with self._inbox_lock:
            if self._inbox_armed:
                return
            self._inbox_armed = True
        try:
            self.loop.call_soon_threadsafe(self._drain)
        except RuntimeError:  # 루프 종료 중
            pass

    def _drain(self) -> None:
        for _ in range(DRAIN_BATCH):
            try:
                sub, sample = self._inbox.popleft()
            except IndexError:
                break
            sub.on_sample(sample)
        with self._inbox_lock:
            more = bool(self._inbox)
            self._inbox_armed = more
        if more:  # 송신 태스크가 돌 틈을 준다
            self.loop.call_soon(self._drain)

    # 송신 ------------------------------------------------------------
    def _enqueue(self, msg: str | bytes) -> None:
        if self.closed:
            return
        if len(self._queue) >= self.server.options.queue_limit:
            self._queue.popleft()
            self.dropped += 1
            self._dropped_since_send = True
            self._log_drop()
        self._queue.append(msg)
        self._wake.set()

    def _log_drop(self) -> None:
        now = self.loop.time()
        if now - self._last_drop_log >= DROP_LOG_PERIOD_S:
            self._last_drop_log = now
            log.warning("client %s: send queue full, dropped %d so far (slow consumer or overload)", self.name, self.dropped)

    def _alloc_wire_sub_id(self) -> int:
        used = {s.wire_sub_id for s in self.subs.values()}
        for _ in range(_MAX_U16):
            cand = self._next_wire_sub_id
            self._next_wire_sub_id = 1 if cand >= _MAX_U16 else cand + 1
            if cand not in used:
                return cand
        raise ProtocolError("bad_request", "maximum active subscriptions reached")

    def _intern_topic(self, key: str, encoding: str) -> int:
        tk = (key, encoding)
        tid = self._topics.get(tk)
        if tid is not None:
            return tid
        if self._next_topic_id > _MAX_U16:
            return 0
        tid = self._next_topic_id
        self._next_topic_id += 1
        self._topics[tk] = tid
        self.send_json({"op": "topic_def", "topic_id": tid, "key": key, "encoding": encoding})
        return tid

    def send_sample(self, sample: Sample, sub: _Subscription | None = None) -> None:
        if self.protocol < PROTO_V2 or sub is None:
            self._enqueue(encode_frame(sample.key, sample.encoding, sample.payload))
            return
        flags = 0
        if sample.key == keys.LINK_STATS_AGGREGATE:
            flags |= FLAG_AGGREGATED
        if self._dropped_since_send:
            flags |= FLAG_DROPPED_BEFORE
            self._dropped_since_send = False
        if not sub.wildcard:
            if not sub.fixed_announced or sub.fixed_encoding != sample.encoding:
                sub.fixed_announced = True
                sub.fixed_encoding = sample.encoding
                frame = encode_frame_v2(
                    sub.wire_sub_id,
                    sample.payload,
                    flags=flags | FLAG_HAS_KEY,
                    key=sample.key,
                    encoding=sample.encoding,
                )
            else:
                frame = encode_frame_v2(sub.wire_sub_id, sample.payload, flags=flags)
            self._enqueue(frame)
            return
        tid = self._intern_topic(sample.key, sample.encoding)
        if tid > 0:
            frame = encode_frame_v2(sub.wire_sub_id, sample.payload, flags=flags | FLAG_HAS_TOPIC_ID, topic_id=tid)
        else:
            frame = encode_frame_v2(
                sub.wire_sub_id,
                sample.payload,
                flags=flags | FLAG_HAS_KEY,
                key=sample.key,
                encoding=sample.encoding,
            )
        self._enqueue(frame)

    def send_json(self, obj: dict[str, Any]) -> None:
        self._enqueue(json.dumps(obj, separators=(",", ":")))

    def send_error(self, code: str, msg: str, *, key: str | None = None) -> None:
        err: dict[str, Any] = {"op": "error", "type": "error", "code": code, "msg": msg}
        if self.role:
            err["role"] = self.role
        if key is not None:
            err["key"] = key
        self.send_json(err)

    async def run_sender(self) -> None:
        try:
            while True:
                await self._wake.wait()
                self._wake.clear()
                while self._queue:
                    await self.ws.send(self._queue.popleft())
        except ConnectionClosed:
            pass

    # 수신 ------------------------------------------------------------
    def hello(self, msg: str | bytes) -> None:
        if not isinstance(msg, str):
            raise ProtocolError("bad_request", "first message must be a hello text frame")
        req = self._parse_json(msg)
        if req.get("op") != "hello":
            raise ProtocolError("bad_request", "first message must be hello")
        self.name = _check_id(req.get("client"), "client")

        if "gcs" in req:
            raw_gcs = req.get("gcs")
        else:
            raw_gcs = self.query_hints.get("gcs")
        self.gcs = None if raw_gcs in (None, "") else _check_id(raw_gcs, "gcs")

        if "role" in req and req.get("role") is not None:
            raw_role = req.get("role")
        elif "role" in self.query_hints:
            raw_role = self.query_hints["role"]
        else:
            raw_role = "admin" if self.gcs else "observer"
        try:
            self.role = resolve_effective_role(raw_role, self.gcs)
        except ValueError as e:
            raise ProtocolError("bad_request", str(e)) from e

        raw_operator = req.get("operator") if req.get("operator") not in (None, "") else self.query_hints.get("operator")
        try:
            self.operator = check_operator_id(raw_operator, self.name)
        except ValueError as e:
            raise ProtocolError("bad_request", str(e)) from e

        # 프로토콜 버전 협상 (OPN-033): hello.protocol 우선, URL ?proto= 폴백, 기본 1(하위 호환)
        if "protocol" in req and req.get("protocol") is not None:
            raw_proto = req.get("protocol")
            if isinstance(raw_proto, bool) or not isinstance(raw_proto, int):
                raise ProtocolError("bad_request", "protocol must be an integer >= 1")
            req_proto = raw_proto
        elif "proto" in self.query_hints:
            try:
                req_proto = int(self.query_hints["proto"])
            except ValueError as e:
                raise ProtocolError("bad_request", "proto query must be an integer >= 1") from e
        else:
            req_proto = PROTO_V1
        if req_proto < PROTO_V1:
            raise ProtocolError("bad_request", f"unsupported protocol version: {req_proto}")
        self.protocol = min(req_proto, MAX_PROTOCOL_VERSION)

        self.send_json({
            "op": "welcome",
            "protocol": self.protocol,
            "contract": CONTRACT_VERSION,
            "role": self.role,
            "operator": self.operator,
            "gcs": self.gcs or "",
            "permissions": permissions_for(self.role),
        })

    def handle(self, msg: str | bytes) -> None:
        if isinstance(msg, bytes):
            self._publish(msg)
            return
        req = self._parse_json(msg)
        op = req.get("op") or req.get("type")
        if op == "sub":
            self._sub(req)
        elif op == "unsub":
            self._unsub(req)
        elif op == "get":
            self._get(req)
        elif op == "status":
            self._status()
        elif op == "hello":
            raise ProtocolError("bad_request", "hello already received")
        else:
            raise ProtocolError("unsupported", f"unknown op: {op!r}")

    def _status(self) -> None:
        self.send_json({
            "op": "status",
            "type": "status",
            "role": self.role,
            "operator": self.operator,
            "gcs": self.gcs or "",
            "permissions": permissions_for(self.role),
            "published": self.published,
            "rejected": self.rejected,
            "dropped": self.dropped,
        })

    def _get(self, req: dict[str, Any]) -> None:
        """IMP-BRG-002: 허용 키(GET_ALLOWED_KEYS)에 대해 Bus.get을 비블로킹 스레드로 프록시한다."""
        req_id = req.get("id")
        if isinstance(req_id, bool) or not isinstance(req_id, (str, int)) or (isinstance(req_id, str) and not req_id):
            raise ProtocolError("bad_request", "get id must be a non-empty string or integer")
        key = req.get("key")
        if not isinstance(key, str) or not key:
            raise ProtocolError("bad_request", "get key must be a non-empty string")
        if not get_allowed(key):
            self.rejected += 1
            self.server.rejected += 1
            raise ProtocolError("forbidden", f"get not allowed: {key}", key=key)
        raw_timeout = req.get("timeout_ms", GET_TIMEOUT_DEFAULT_MS)
        if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, (int, float)):
            raise ProtocolError("bad_request", "timeout_ms must be a number")
        timeout_ms = max(GET_TIMEOUT_MIN_MS, min(GET_TIMEOUT_MAX_MS, int(raw_timeout)))

        async def _run_get() -> None:
            try:
                samples = await asyncio.to_thread(self.server.bus.get, key, timeout_ms / 1000.0)
            except asyncio.CancelledError:
                return
            except Exception as exc:  # noqa: BLE001
                if not self.closed:
                    self.send_json({
                        "op": "get_reply",
                        "type": "get_reply",
                        "id": req_id,
                        "key": key,
                        "ok": False,
                        "error": f"{type(exc).__name__}: {exc}",
                        "samples": [],
                    })
                return
            if self.closed:
                return
            self.send_json({
                "op": "get_reply",
                "type": "get_reply",
                "id": req_id,
                "key": key,
                "ok": True,
                "samples": [
                    {
                        "key": s.key,
                        "encoding": s.encoding,
                        "payload_b64": base64.b64encode(s.payload).decode("ascii"),
                    }
                    for s in samples
                ],
            })

        task = asyncio.create_task(_run_get())
        self._get_tasks.add(task)
        task.add_done_callback(self._get_tasks.discard)

    @staticmethod
    def _parse_json(msg: str) -> dict[str, Any]:
        try:
            req = json.loads(msg)
        except json.JSONDecodeError as e:
            raise ProtocolError("bad_request", f"invalid JSON: {e}") from e
        if not isinstance(req, dict):
            raise ProtocolError("bad_request", "control frame must be a JSON object")
        return req

    @staticmethod
    def _sub_id(req: dict[str, Any]) -> int:
        sub_id = req.get("id")
        if not isinstance(sub_id, int) or isinstance(sub_id, bool):
            raise ProtocolError("bad_request", "id must be an integer")
        return sub_id

    def _sub(self, req: dict[str, Any]) -> None:
        sub_id = self._sub_id(req)
        if sub_id in self.subs:
            raise ProtocolError("bad_request", f"subscription id {sub_id} already in use")
        key = req.get("key")
        if not isinstance(key, str) or not key:
            raise ProtocolError("bad_request", "key must be a non-empty string")
        max_hz = req.get("max_hz", 0)
        if not isinstance(max_hz, (int, float)) or isinstance(max_hz, bool) or max_hz < 0:
            raise ProtocolError("bad_request", "max_hz must be a number >= 0")
        raw_filter = req.get("filter_entities")
        filter_entities: frozenset[str] = frozenset()
        if raw_filter is not None:
            if not isinstance(raw_filter, list) or not all(isinstance(x, str) and x for x in raw_filter):
                raise ProtocolError("bad_request", "filter_entities must be a list of non-empty strings")
            filter_entities = frozenset(raw_filter)
        wire_sub_id = self._alloc_wire_sub_id() if self.protocol >= PROTO_V2 else 0
        sub = _Subscription(
            self,
            sub_id,
            key,
            float(max_hz),
            wire_sub_id=wire_sub_id,
            filter_entities=filter_entities,
        )
        try:
            sub.open(self.server.bus)
        except Exception as e:  # Zenoh가 잘못된 키 표현식을 거부한 경우 등
            raise ProtocolError("bad_request", f"cannot subscribe {key!r}: {e}") from e
        self.subs[sub_id] = sub
        if self.protocol >= PROTO_V2:
            self.send_json({
                "op": "sub_ack",
                "id": sub_id,
                "sub_id": wire_sub_id,
                "key": key,
                "wildcard": sub.wildcard,
            })

    def _unsub(self, req: dict[str, Any]) -> None:
        sub_id = self._sub_id(req)
        sub = self.subs.pop(sub_id, None)
        if sub is None:
            raise ProtocolError("bad_request", f"unknown subscription id {sub_id}")
        sub.close()

    def _publish(self, data: bytes) -> None:
        try:
            if self.protocol >= PROTO_V2:
                frame = decode_frame_v2(data)
                if frame.sub_id != 0 or not (frame.flags & FLAG_HAS_KEY):
                    raise ProtocolError("bad_request", "v2 client publish requires sub_id=0 and HAS_KEY")
                key, encoding, payload = frame.key, frame.encoding, frame.payload
            else:
                key, encoding, payload = decode_frame(data)
        except FrameError as e:
            raise ProtocolError("bad_request", str(e)) from e
        allowed, code, reason = check_publish(key, self.role, self.gcs, payload)
        if not allowed:
            self.rejected += 1
            self.server.rejected += 1
            raise ProtocolError(code, reason, key=key)
        self.server.bus.put(key, payload, encoding)
        self.published += 1
        self.server.published += 1

    def close(self) -> None:
        self.closed = True
        for task in list(self._get_tasks):
            task.cancel()
        self._get_tasks.clear()
        for s in self.subs.values():
            s.close()
        self.subs.clear()
        self._queue.clear()
        self._inbox.clear()


class BridgeServer:
    """버스 하나를 여러 WebSocket 클라이언트에 연결한다. 버스 수명은 호출자가 관리한다"""

    def __init__(self, bus: Bus, options: BridgeOptions | None = None):
        self.bus = bus
        self.options = options or BridgeOptions()
        self.clients: set[_Client] = set()
        self.published = 0
        self.rejected = 0
        self._server: Server | None = None

    @property
    def port(self) -> int:
        assert self._server is not None
        return self._server.sockets[0].getsockname()[1]

    async def start(self, host: str = "127.0.0.1", port: int = DEFAULT_PORT) -> int:
        self._server = await serve(
            self._handle,
            host,
            port,
            process_request=self._check_path,
            compression=None,
        )
        return self.port

    async def serve_forever(self) -> None:
        assert self._server is not None
        await self._server.serve_forever()

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    @staticmethod
    def _check_path(conn: ServerConnection, request: Request) -> Response | None:
        if request.path.split("?", 1)[0] != WS_PATH:
            return conn.respond(HTTPStatus.NOT_FOUND, f"bridge endpoint is {WS_PATH}\n")
        return None

    async def _handle(self, ws: ServerConnection) -> None:
        client = _Client(self, ws)
        sender = asyncio.create_task(client.run_sender())
        try:
            try:
                first = await asyncio.wait_for(ws.recv(), self.options.hello_timeout_s)
                client.hello(first)
            except (ProtocolError, TimeoutError) as e:
                code, msg = (e.code, e.msg) if isinstance(e, ProtocolError) else ("bad_request", "hello timeout")
                await ws.send(json.dumps({"op": "error", "type": "error", "code": code, "msg": msg}))
                await ws.close(1008, msg[:120])
                return
            self.clients.add(client)
            log.info("client %s connected (role=%s operator=%s gcs=%s)", client.name, client.role, client.operator, client.gcs)
            async for msg in ws:
                try:
                    client.handle(msg)
                except ProtocolError as e:
                    client.send_error(e.code, e.msg, key=e.key)
        except ConnectionClosed:
            pass
        finally:
            client.close()
            sender.cancel()
            if client in self.clients:
                self.clients.discard(client)
                log.info("client %s disconnected (dropped %d)", client.name, client.dropped)

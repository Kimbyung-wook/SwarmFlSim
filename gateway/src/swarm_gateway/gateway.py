"""A-GRA Gateway 본체 (IMP-GW-009, IMP-GW-010, DEC-068).

Gateway는 지상 참여자다. GCS 엔티티의 `swarm/<gcs>/rx/**`만 구독하고, `swarm/<gcs>/tx/c2/<msg>`와 `swarm/<gcs>/tx/mp/<msg>`에만 발행한다.
`truth/**`, `onboard/**`, `link/**`는 구독하지도 발행하지도 않는다.

- 1단계(발행): rx LinkEnvelope → 매핑 표(STD만) → 변환기 → UCI OMS JSON → XML → XSD 검증 → LA-CAL PUB
- 2단계(수신): LA-CAL MSG(외부 C2·MP, STD) → XSD 검증 → 변환기 → 내부 proto → tx/c2 또는 tx/mp LinkEnvelope
검증·변환에 실패한 메시지는 보내지 않고 로그와 카운터에 남긴다. Gateway는 계속 동작한다.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import logging
import queue
import threading
import uuid
from collections import Counter, deque
from dataclasses import dataclass, field, replace
from typing import Awaitable, Callable

from google.protobuf.message import DecodeError
from lxml import etree
from swarm.v1 import c2_pb2, common_pb2, link_pb2, mp_pb2, options_pb2, sim_pb2
from swarm_api import keys
from swarm_api.bus import Bus, InMemoryBus, Sample, protobuf_encoding

from .converters import (AlsoConverter, ConvContext, ConversionError, Converter, NoOp, load_also_converters,
                         load_converters, resolve_applicable)
from .converters.base import SimClock
from .command_state import CommandStateGate
from .entities import KnownEntities
from .envelope import RX, TX, EnvelopeError, Envelopes, NotAddressed, to_ascii
from .ids import IdMap
from .lacal import SCHEMA_VERSION, InvalidMessage, OmsJsonCodec, json_key, load_codec, uci_timestamp
from .mapping import EXT, SIM, STD, MappingEntry, MappingTable
from .codes import CodeTable
from .query import QUERY, QUERY_STATUS, LatestValues, QueryLedger
from .query import answer as query_answer
from .rbac import RBAC_AUTH_UCI, RBAC_CACHE_UCIS, RBAC_ROLE_UCI, RbacPolicy
from .retain import RetainedReports

log = logging.getLogger("swarm_gateway")

# LA-CAL에 연결하기 전(시험·오프라인 검증)에 쓰는 SystemID
OFFLINE_SYSTEM_UUID = "00000000-0000-4000-8000-000000000000"

DEFAULT_PARTICIPANT = "gateway-0"

# 외부 메시지를 받아 내부로 보낼 수 있는 L1 (DEC-068, DEC-076). 발행 키의 범위이기도 하다
INBOUND_L1 = (options_pb2.L1_INTERFACE_C2, options_pb2.L1_INTERFACE_MP)

# 외부에서 수신하여 XSD 검증 후 내부 캐시에만 저장하는 UCI 메시지 (버스 미발행, DEC-139, CR-GW-007)
TASK_UCI = "MA_Task"
TASK_PLAN_UCI = "MA_TaskPlan"
TASK_CACHE_UCIS = (TASK_UCI, TASK_PLAN_UCI)

# 외부 입력 거부 시 경계에서 발행하는 표준 오류 보고 UCI 메시지 (버스 미발행, DEC-140, OPN-086)
COMM_ERROR_UCI = "MA_CommErrorReport"


def inbound_entries(table: MappingTable, converters: dict[str, Converter]) -> list[MappingEntry]:
    """외부 C2·MP로 받을 수 있는 STD 메시지. XSD 없이 descriptor와 변환기로 정한다(준비 전 SUB, IMP-GW-034)"""
    return [e for e in table.exportable()
            if e.l1 in INBOUND_L1 and e.full_name in converters and converters[e.full_name].supports_import()]

_XML_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)


def _root_name(body: bytes) -> str:
    try:
        return etree.QName(etree.fromstring(body, parser=_XML_PARSER)).localname
    except (etree.XMLSyntaxError, ValueError):
        return ""


Sink = Callable[[str, dict], "Awaitable[None] | None"]


@dataclass
class GatewayConfig:
    gcs: str
    participant: str = DEFAULT_PARTICIPANT   # LinkEnvelope.publisher (DEC-077)
    topic_prefix: str = "swarm"      # LA-CAL 토픽 = <prefix>.<iface>  (예: swarm.vi)
    mode: str = "SIMULATION"         # MessageHeader.Mode
    classification: str = "U"
    owner_producer: str = "USA"      # 공개 스키마 예제 값 (SecurityInformation 필수 항목)
    # 시작 때 시나리오 조회 (DEC-109): 구독을 연 뒤 get. 응답이 없으면 interval 뒤 다시, 최대 attempts번.
    # 구독으로 먼저 받으면 멈춘다. attempts=0이면 조회하지 않는다
    scenario_query_attempts: int = 5
    scenario_query_timeout_s: float = 1.0
    scenario_query_interval_s: float = 0.5
    rejection_log: int = 200
    # 외부 인터페이스 봉투 (DEC-111): 켜면 송신을 MA_TxDataPayloadCommand로 싸고 MA_RxDataPayload를 받는다.
    # 라이브러리 기본은 끔(내부 메시지 그대로), 실행(CLI) 기본은 켬
    envelope: bool = False
    envelope_destinations: tuple[str, ...] = ()   # 송신 SpecificDestinationID (외부 시스템 UUID). 비우면 넣지 않는다
    schema_version: str = SCHEMA_VERSION          # MessageHeader.SchemaVersion (DEC-110: 5.0a 하네스면 005.0a.ASK)
    exclude_messages: tuple[str, ...] = ()        # 내보내지 않을 UCI 메시지 (DEC-110: 5.0a에 없는 MA_NavigationReport·MA_Entity)
    query_result_limit: int = 256                 # QueryDataRequest 응답 결과 수 상한 (DEC-112)
    codes: CodeTable = field(default_factory=CodeTable)   # 무장·플랫폼 종류 → MIL-STD-6016 번호 (IMP-GW-040). 비우면 싣지 않는다
    sim_epoch: dt.datetime | None = None   # 모의 시각 0의 UTC 명시 재정의. 비우면 시나리오 값, 그 전에는 첫 메시지 (DEC-098)
    emit_comm_error_report: bool = True    # 외부 입력 거부 시 MA_CommErrorReport 발행 (DEC-140, OPN-086, IMP-GW-051)
    rbac_enforce: bool = False             # 외부 C2 RBAC 강제 적용 (DEC-141, IMP-GW-055). False면 MA_Authorization 수신 시 자동 활성
    # 실행 중 합류 Gateway의 작업·승인 상태 조회 (O-54, DEC-141, IMP-GW-056)
    agent_state_query_attempts: int = 3
    agent_state_query_timeout_s: float = 1.0
    agent_state_query_interval_s: float = 0.5
    # 비블로킹 RX 워커 스레드 (IMP-GW-058, O-31): None이면 InMemoryBus 외 백엔드(Zenoh 등)에서 자동 활성
    rx_worker: bool | None = None

    def __post_init__(self) -> None:
        keys.check_entity_id(self.gcs)
        keys.check_entity_id(self.participant)

    def topic(self, iface: str) -> str:
        return f"{self.topic_prefix}.{iface}"


@dataclass
class Outcome:
    """메시지 한 건의 처리 결과 (시험·로그용)"""
    status: str                      # exported | skipped_ext | skipped_sim | unmapped | rejected | published
    proto: str = ""
    uci_name: str = ""
    reason: str = ""
    topic: str = ""
    key: str = ""
    message: dict | None = field(default=None, repr=False)
    also: list["Outcome"] = field(default_factory=list, repr=False)  # uci_also 결과 (DEC-072)


class Gateway:
    def __init__(self, bus: Bus, config: GatewayConfig, *, table: MappingTable | None = None,
                 converters: dict[str, Converter] | None = None,
                 also_converters: dict[str, AlsoConverter] | None = None, codec: OmsJsonCodec | None = None,
                 sink: Sink | None = None, ids: IdMap | None = None, l1_bus: Bus | None = None):
        self.bus = bus
        self.l1_bus = l1_bus if l1_bus is not None else bus
        self.config = config
        self.table = table or MappingTable.from_descriptors()
        self.converters = converters if converters is not None else load_converters()
        self.also_converters = also_converters if also_converters is not None else load_also_converters()
        self.codec = codec or load_codec()
        self.ids = ids or IdMap()
        self.clock = SimClock(config.sim_epoch)
        self.entities = KnownEntities(config.gcs)
        self.ctx = ConvContext(ids=self.ids, gcs=config.gcs, clock=self.clock,
                               codes=config.codes.check(self.codec), entities=self.entities,
                               codec=self.codec, schema_version=config.schema_version)
        self.commands = CommandStateGate()   # 외부 명령 상태 상태 기계 (DEC-097)   # 외부 명령이 가리킬 수 있는 기체 (D-35)
        self.rbac = RbacPolicy(enforce=config.rbac_enforce)   # 외부 C2 RBAC 정책 (DEC-141, IMP-GW-055)
        self.sink = sink
        self.system_uuid = OFFLINE_SYSTEM_UUID
        self.counters: Counter[str] = Counter()
        self.rejections: deque[Outcome] = deque(maxlen=config.rejection_log)
        self._subs: list = []
        self._tx_seq: dict[str, int] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._outbox: asyncio.Queue | None = None
        self.retained = RetainedReports()   # 변화 보고 키별 마지막 값 (DEC-089)
        self.latest = LatestValues()        # 내보낸 메시지의 기체별 최신 값, QueryDataRequest 응답용 (DEC-112)
        self.queries = QueryLedger()        # 받은 조회 RequestID → 끝 상태, CANCEL 응답용
        # 시나리오 조회·구독 (DEC-109): 마지막 반영한 시나리오 바이트, 받았는지, 조회 스레드
        self._scenario_lock = threading.Lock()
        self._scenario_payload: bytes | None = None
        self._scenario_seen = threading.Event()
        self._rx_scenario_queried = False
        self._rx_query_lock = threading.Lock()
        self._rx_use_worker = (not isinstance(self.l1_bus, InMemoryBus)) if config.rx_worker is None else bool(config.rx_worker)
        self._rx_queue: queue.Queue[Sample | None] = queue.Queue()
        self._rx_thread: threading.Thread | None = None
        self._rx_closed = threading.Event()
        self._query_stop = threading.Event()
        self._query_thread: threading.Thread | None = None
        self._agent_state_thread: threading.Thread | None = None
        self._state_dedup_lock = threading.Lock()
        self._seen_approvals: set[tuple[str, str]] = set()
        self._seen_task_states: dict[tuple[str, str], int] = {}
        self.envelopes = Envelopes(self.codec, list(config.envelope_destinations))
        if config.envelope:
            self.retained.envelope_name = TX
        self._check_converters()

    # ------------------------------------------------------------------ 매핑
    def _check_converters(self) -> None:
        """변환기는 있는데 매핑 표가 STD가 아니면 쓰지 않는다 (DEC-014)"""
        for name in list(self.converters):
            entry = self.table.by_full_name(name)
            if entry is None or not entry.exportable:
                log.warning("converter %s ignored: not an STD message in proto options", name)
                del self.converters[name]
            elif self.codec.global_element(entry.uci_name) is None:
                log.warning("converter %s ignored: %s not in XSD", name, entry.uci_name)
                del self.converters[name]
        used_also = {u for e in self.table.exportable() for u in e.uci_targets[1:]}
        for uci in list(self.also_converters):
            if uci not in used_also:
                log.info("uci_also converter %s unused: no proto lists it in (uci_also)", uci)
            if self.codec.global_element(uci) is None:
                log.warning("uci_also converter %s ignored: not in XSD", uci)
                del self.also_converters[uci]

    def export_entries(self) -> list[MappingEntry]:
        return [e for e in self.table.exportable()
                if e.full_name in self.converters and self.converters[e.full_name].supports_export()]

    def export_targets(self) -> list[tuple[MappingEntry, str]]:
        """(내부 메시지, UCI 메시지) 중 변환기가 있는 것: uci_name과 uci_also 모두 (DEC-072)"""
        return [(e, u) for e in self.table.exportable() for u in e.uci_targets if self.converter_for(e, u)]

    def import_entries(self) -> list[MappingEntry]:
        """외부 C2·MP로 받을 수 있는 STD 메시지 (2단계)"""
        return inbound_entries(self.table, self.converters)

    def import_names(self) -> list[str]:
        return sorted({e.uci_name for e in self.import_entries()})

    def is_bidirectional(self, entry: MappingEntry) -> bool:
        """외부→기체 수신과 기체→외부 송신을 모두 지원하는 메시지인가 (예: MA_PlanModificationRequest)."""
        conv = self.converters.get(entry.full_name)
        return bool(conv is not None and getattr(conv, "bidirectional", False))

    def exported_names(self) -> set[str]:
        """외부로 내보내는 UCI 메시지 (QueryDataRequest로 조회할 수 있는 것, DEC-112)"""
        inbound = set(self.import_names())
        return {
            u for e, u in self.export_targets()
            if (e.uci_name not in inbound or self.is_bidirectional(e)) and u not in self.config.exclude_messages
        }

    def query_flows(self) -> tuple[str, str]:
        """(받는 흐름, 내는 흐름) 조회 응답용 LA-CAL `<이름>@<토픽>` (봉투를 끈 실행, DEC-112)"""
        return f"{QUERY}@{self.config.topic('c2')}", f"{QUERY_STATUS}@{self.config.topic('c2')}"

    def task_cache_flows(self) -> tuple[str, ...]:
        """MA_Task·MA_TaskPlan 캐시 수신용 LA-CAL `<이름>@<토픽>` (봉투를 끈 실행, DEC-139)"""
        mp = self.config.topic("mp")
        return (f"{TASK_UCI}@{mp}", f"{TASK_PLAN_UCI}@{mp}")

    def rbac_cache_flows(self) -> tuple[str, ...]:
        """MA_OperatorRole·MA_Authorization RBAC 캐시 수신용 LA-CAL `<이름>@<토픽>` (DEC-141)"""
        c2 = self.config.topic("c2")
        return tuple(f"{u}@{c2}" for u in RBAC_CACHE_UCIS)

    def comm_error_flow(self) -> str:
        """외부 입력 거부 보고용 LA-CAL `<이름>@<토픽>` (봉투를 끈 실행, DEC-140, OPN-086)"""
        return f"{COMM_ERROR_UCI}@{self.config.topic('c2')}"

    def handle_query(self, obj: dict) -> Outcome:
        """외부 QueryDataRequest → QueryDataRequestStatus (DEC-112, IMP-GW-039).
        NEW·UPDATE는 PROCESSING 뒤 COMPLETED(쪽마다 하나), 거부·CANCEL은 상태 하나. ResultsInNative는 원형 메시지로 다시 낸다"""
        self.counters["query_rx"] += 1
        try:
            if set(obj) != {QUERY}:
                raise InvalidMessage(f"expected {QUERY}")
            self.to_xml(obj)
            emits = query_answer(obj[QUERY]["MessageData"], exported=self.exported_names(), store=self.latest,
                                 ledger=self.queries, limit=self.config.query_result_limit,
                                 type_key=lambda n: json_key(self.codec.global_element(n).type.name))
        except (InvalidMessage, ValueError, TypeError, KeyError) as exc:
            self.counters["query_invalid"] += 1
            return self._reject(Outcome("rejected", uci_name=QUERY, reason=f"{type(exc).__name__}: {exc}"))
        topic = self.config.topic("c2")
        state, status, n = "", None, 0
        for e in emits:
            if e.native is not None:          # 이미 검증해 내보냈던 메시지 그대로
                self.counters["query_native"] += 1
                self._emit(e.topic, e.native)
                continue
            state, data = e.state, e.data
            status = self.envelope(QUERY_STATUS, data)
            try:
                self.to_xml(status)
            except InvalidMessage as exc:   # 보관한 값은 이미 검증했다. 그래도 실패하면 결과 없이 FAILED
                log.warning("gateway: %s result invalid: %s", QUERY_STATUS, exc)
                status = self.envelope(QUERY_STATUS, {"RequestID": data["RequestID"], "RequestProcessingState": "FAILED"})
                state = "FAILED"
                self.queries.finish(data["RequestID"]["UUID"], state)
            self.counters[f"query.{state}"] += 1
            n += len(data.get("Result", {}).get("Message", []))
            self._emit(topic, status)
            if state == "FAILED":
                break
        md = status[QUERY_STATUS]["MessageData"]
        log.info("gateway: %s %s -> %s (%d results)%s", QUERY, md["RequestID"].get("UUID"), state, n,
                 f": {md['RequestProcessingStateReason']['Description']}" if "RequestProcessingStateReason" in md else "")
        return Outcome("answered", uci_name=QUERY, topic=topic, reason=state, message=status)

    # ------------------------------------------------------------------ 수명
    def start(self) -> None:
        """버스 구독: swarm/<gcs>/rx/**와 시나리오(sim/ctrl/scenario, 알려진 기체 목록용 D-35)"""
        try:
            self._loop = asyncio.get_running_loop()
            self._outbox = asyncio.Queue()
        except RuntimeError:
            self._loop = None
        self._rx_closed.clear()
        if self._rx_use_worker and (self._rx_thread is None or not self._rx_thread.is_alive()):
            self._rx_thread = threading.Thread(target=self._rx_worker_loop, name="gateway-rx-worker", daemon=True)
            self._rx_thread.start()
        self._subs.append(self.l1_bus.subscribe(keys.rx_all(self.config.gcs), self._on_sample))
        self._subs.append(self.bus.subscribe(keys.SIM_CTRL_SCENARIO, self._on_scenario))
        log.info("gateway %s: subscribed %s; export %d UCI targets, import %s", self.config.gcs,
                 keys.rx_all(self.config.gcs), len(self.export_targets()), self.import_names())
        # 구독을 연 다음 조회한다 (DEC-109). get은 막을 수 있어 스레드에서 한다
        self._query_stop.clear()
        if self.config.scenario_query_attempts > 0:
            self._query_thread = threading.Thread(target=self.query_scenario, name="gateway-scenario-query",
                                                  daemon=True)
            self._query_thread.start()
        if self.config.agent_state_query_attempts > 0:
            self._agent_state_thread = threading.Thread(target=self.query_agent_state, name="gateway-agent-state-query",
                                                        daemon=True)
            self._agent_state_thread.start()

    def query_scenario(self) -> bool:
        """`sim/ctrl/scenario` 조회. 응답이나 구독으로 시나리오를 받으면 True (IMP-GW-035, DEC-109)"""
        cfg = self.config
        for attempt in range(1, cfg.scenario_query_attempts + 1):
            if self._scenario_seen.is_set():
                log.info("gateway: scenario already received by subscription; query stopped (attempt %d)", attempt)
                return True
            if self._query_stop.is_set():
                return False
            self.counters["scenario_query"] += 1
            try:
                replies = self.bus.get(keys.SIM_CTRL_SCENARIO, cfg.scenario_query_timeout_s)
            except Exception as exc:   # 조회 실패도 구독은 그대로다
                self.counters["scenario_query_error"] += 1
                log.warning("gateway: scenario query %d failed: %s", attempt, exc)
                replies = []
            for s in replies:
                self._on_scenario(s, via="query")
            if replies:
                log.info("gateway: scenario received by query (attempt %d/%d)", attempt, cfg.scenario_query_attempts)
                return True
            if attempt < cfg.scenario_query_attempts and self._query_stop.wait(cfg.scenario_query_interval_s):
                return False
        if self._scenario_seen.is_set():
            return True
        log.warning("gateway: no scenario after %d queries; waiting for sim/ctrl/scenario publication "
                    "(known entities from reports only, UCI time from first message)", cfg.scenario_query_attempts)
        self.counters["scenario_query_none"] += 1
        return False

    def wait_scenario_query(self, timeout: float | None = None) -> None:
        """시험용: 조회 스레드가 끝날 때까지 기다린다"""
        if self._query_thread is not None:
            self._query_thread.join(timeout)

    def _ensure_scenario_once(self) -> None:
        """시나리오 미수신 상태에서 첫 rx가 왔을 때 first_message 폴백 전에 동기 1회 조회한다 (IMP-GW-057, DEC-109, O-53)."""
        if not self._subs or self.config.scenario_query_attempts <= 0 or self._scenario_seen.is_set():
            return
        with self._rx_query_lock:
            if self._rx_scenario_queried or self._scenario_seen.is_set():
                return
            self._rx_scenario_queried = True
            self.counters["scenario_query"] += 1
            try:
                replies = self.bus.get(keys.SIM_CTRL_SCENARIO, min(0.5, self.config.scenario_query_timeout_s))
            except Exception as exc:
                self.counters["scenario_query_error"] += 1
                log.warning("gateway: on-demand scenario query failed: %s", exc)
                return
            for s in replies:
                self._on_scenario(s, via="query")

    def query_agent_state(self) -> int:
        """`sim/ctrl/agent_state` 조회: 실행 중 합류 시 미결 승인·진행 작업 상태 복구 (O-54, DEC-141, IMP-GW-056)."""
        cfg = self.config
        applied = 0
        for attempt in range(1, cfg.agent_state_query_attempts + 1):
            if self._query_stop.is_set():
                return applied
            self.counters["agent_state_query"] += 1
            try:
                replies = self.bus.get(keys.SIM_CTRL_AGENT_STATE, cfg.agent_state_query_timeout_s)
            except Exception as exc:
                self.counters["agent_state_query_error"] += 1
                log.warning("gateway: agent_state query %d failed: %s", attempt, exc)
                replies = []
            if replies:
                for sample in replies:
                    snap = sim_pb2.AgentStateSnapshot()
                    try:
                        snap.ParseFromString(sample.payload)
                    except DecodeError:
                        self.counters["agent_state_bad"] += 1
                        continue
                    for env in snap.envelopes:
                        if env.dst and cfg.gcs not in env.dst:
                            continue
                        if self._is_duplicate_snapshot_envelope(env):
                            self.counters["agent_state_duplicate"] += 1
                            continue
                        short = env.msg_type.rsplit(".", 1)[-1]
                        rx_key = keys.rx(cfg.gcs, keys.Iface.C2, short)
                        self.handle_rx(rx_key, env.SerializeToString())
                        applied += 1
                        self.counters["agent_state_applied"] += 1
                log.info("gateway: agent_state snapshot applied %d envelope(s) (attempt %d/%d)",
                         applied, attempt, cfg.agent_state_query_attempts)
                return applied
            if attempt < cfg.agent_state_query_attempts and self._query_stop.wait(cfg.agent_state_query_interval_s):
                return applied
        return applied

    def _is_duplicate_snapshot_envelope(self, env: link_pb2.LinkEnvelope) -> bool:
        """스냅샷 복구 시 이미 수신한 ApprovalRequest·동일 상태 TaskStatus의 중복 발행을 막는다."""
        src = env.header.source
        if env.msg_type == c2_pb2.ApprovalRequest.DESCRIPTOR.full_name:
            req = c2_pb2.ApprovalRequest()
            try:
                req.ParseFromString(env.payload)
            except DecodeError:
                return False
            with self._state_dedup_lock:
                return (src or req.header.source, req.request_id) in self._seen_approvals
        if env.msg_type == c2_pb2.TaskStatus.DESCRIPTOR.full_name:
            ts = c2_pb2.TaskStatus()
            try:
                ts.ParseFromString(env.payload)
            except DecodeError:
                return False
            with self._state_dedup_lock:
                return self._seen_task_states.get((src or ts.header.source, ts.task_id)) == ts.state
        return False

    def wait_agent_state_query(self, timeout: float | None = None) -> None:
        """시험용: agent_state 조회 스레드가 끝날 때까지 기다린다"""
        if self._agent_state_thread is not None:
            self._agent_state_thread.join(timeout)

    def close(self) -> None:
        self._query_stop.set()
        self._rx_closed.set()
        for s in self._subs:
            s.close()
        self._subs.clear()
        if self._rx_thread is not None:
            if self._rx_thread.is_alive():
                self._rx_queue.put_nowait(None)
                self._rx_thread.join(timeout=2.0)
            self._rx_thread = None

    # ------------------------------------------------------------------ UCI 봉투·검증
    def envelope(self, uci_name: str, data: dict, at: dt.datetime | None = None) -> dict:
        """at: UCI 시각. 1단계는 메시지 모의 시각의 UTC(D-36), 비우면 마지막으로 본 모의 시각"""
        return {uci_name: {
            "SecurityInformation": {"Classification": self.config.classification,
                                    "OwnerProducer": [{"GovernmentIdentifier": self.config.owner_producer}]},
            "MessageHeader": {"SystemID": {"UUID": self.system_uuid}, "Timestamp": uci_timestamp(at or self.ctx.now()),
                              "SchemaVersion": self.config.schema_version, "Mode": self.config.mode},
            "MessageData": data,
        }}

    def outbound(self, obj: dict) -> dict:
        """전송 직전 모양. 봉투를 켜면 MA_TxDataPayloadCommand (DEC-111). 이미 TX 봉투면 이중 래핑하지 않는다 (DEC-141)"""
        if not self.config.envelope or next(iter(obj)) == TX:
            return obj
        env = self.envelopes.wrap(obj)
        self.counters["envelope_tx"] += 1
        return env

    def inbound_names(self) -> list[str]:
        """외부에서 받을 UCI 메시지 이름. 봉투를 켜면 MA_RxDataPayload 하나"""
        return [RX] if self.config.envelope else self.import_names()

    def to_xml(self, obj: dict) -> bytes:
        """OMS JSON → UCI XML. XSD 검증에 실패하면 InvalidMessage"""
        return self.codec.to_xml_bytes(obj)

    # ------------------------------------------------------------------ 1단계: 발행
    def _on_sample(self, sample: Sample) -> None:
        if self._rx_use_worker:
            if self._rx_closed.is_set():
                return
            self._rx_queue.put_nowait(sample)
            return
        self._process_sample(sample)

    def _process_sample(self, sample: Sample) -> None:
        try:
            self.handle_rx(sample.key, sample.payload)
        except Exception:  # 어떤 입력에도 Gateway는 계속 동작한다
            self.counters["internal_error"] += 1
            log.exception("gateway: unexpected error on %s", sample.key)

    def _rx_worker_loop(self) -> None:
        while True:
            sample = self._rx_queue.get()
            try:
                if sample is None:
                    return
                self._process_sample(sample)
            finally:
                self._rx_queue.task_done()

    def _on_scenario(self, sample: Sample, via: str = "subscription") -> None:
        """구독(버스 스레드)과 조회(조회 스레드)에서 온다. 같은 내용은 한 번만 반영한다 (DEC-109 멱등)"""
        with self._scenario_lock:
            if sample.payload == self._scenario_payload:
                self.counters["scenario_duplicate"] += 1
                return
            sc = sim_pb2.Scenario()
            try:
                sc.ParseFromString(sample.payload)
            except DecodeError:
                self.counters["bad_scenario"] += 1
                log.warning("gateway: cannot parse %s", sample.key)
                return
            self._scenario_payload = sample.payload
            self.counters[f"scenario_by_{via}"] += 1
            self._scenario_seen.set()
            log.info("gateway: scenario %r by %s (%d entities, epoch %d us)", sc.name, via, len(sc.entities),
                     sc.run.epoch_utc_us)
            self._apply_scenario(sc, via)

    def _apply_scenario(self, sc: sim_pb2.Scenario, via: str) -> None:
        self.entities.on_scenario(sc)
        what = self.clock.on_scenario_epoch(sc.run.epoch_utc_us, via)   # 계약 §1 시간 규칙 (DEC-098)
        if what:
            self.counters[f"epoch_{what}"] += 1

    def handle_rx(self, key: str, payload: bytes) -> Outcome:
        self.counters["rx"] += 1
        env = link_pb2.LinkEnvelope()
        try:
            env.ParseFromString(payload)
        except DecodeError as exc:
            return self._reject(Outcome("rejected", key=key, reason=f"bad LinkEnvelope: {exc}"))
        self.entities.on_report(env.header.source)   # 이 GCS에 보고를 보낸 기체 (D-35)
        entry = self.table.by_full_name(env.msg_type)
        if entry is None:
            return self._reject(Outcome("unmapped", proto=env.msg_type, key=key, reason="unknown msg_type"))
        if entry.mapping == EXT:
            self.counters["skipped_ext"] += 1
            return Outcome("skipped_ext", proto=entry.full_name, key=key)
        if entry.mapping != STD or not entry.uci_name:
            self.counters["skipped_sim" if entry.mapping == SIM else "unmapped"] += 1
            return Outcome("skipped_sim" if entry.mapping == SIM else "unmapped", proto=entry.full_name, key=key)
        if entry.uci_name in self.import_names() and (
            not self.is_bidirectional(entry) or env.header.source == self.config.gcs
        ):  # 외부에서 받는 단방향 명령 또는 GCS 자기 에코는 되돌려 보내지 않는다
            if entry.full_name == c2_pb2.GroupAssignment.DESCRIPTOR.full_name:
                try:
                    ga = c2_pb2.GroupAssignment()
                    ga.ParseFromString(env.payload)
                    if ga.group_id and ga.members:
                        self.entities.apply_group_assignment(ga)
                except DecodeError:
                    pass
            self.counters["skipped_inbound_kind"] += 1
            return Outcome("skipped_inbound_kind", proto=entry.full_name, uci_name=entry.uci_name, key=key)
        msg = entry.new_message()
        try:
            msg.ParseFromString(env.payload)
        except DecodeError as exc:
            return self._reject(Outcome("rejected", proto=entry.full_name, uci_name=entry.uci_name, key=key,
                                        reason=f"bad payload: {exc}"))
        if not msg.header.source:
            msg.header.source = env.header.source
        if isinstance(msg, c2_pb2.ApprovalRequest) and msg.request_id:
            with self._state_dedup_lock:
                self._seen_approvals.add((msg.header.source, msg.request_id))
        elif isinstance(msg, c2_pb2.TaskStatus) and msg.task_id:
            with self._state_dedup_lock:
                self._seen_task_states[(msg.header.source, msg.task_id)] = msg.state
        # 시나리오 미수신 상태에서 첫 rx 도착 시 벽시계 폴백 전 1회 동기 조회 (IMP-GW-057, DEC-109, O-53)
        self._ensure_scenario_once()
        # UCI 시각 = 메시지 모의 시각의 UTC (D-36). 메시지 머리가 비면 봉투 머리 시각
        at = self.clock.at(msg.header.sim_time_us or env.header.sim_time_us)
        ctx = replace(self.ctx, now=lambda: at)
        # uci_name과 uci_also 각각을 따로 변환·검증·발행한다 (DEC-072). 하나가 실패해도 나머지는 나간다
        outcomes = [self._export_one(entry, uci, msg, key, ctx, at) for uci in entry.uci_targets]
        first = outcomes[0]
        first.also = outcomes[1:]
        return first

    def converter_for(self, entry: MappingEntry, uci: str) -> Converter | None:
        if uci == entry.uci_name:
            conv = self.converters.get(entry.full_name)
        else:
            conv = self.also_converters.get(uci)
            if conv is not None and not conv.accepts(entry.full_name):
                conv = None
        return conv if conv is not None and conv.supports_export() else None

    def _export_one(self, entry: MappingEntry, uci: str, msg, key: str, ctx: ConvContext, at: dt.datetime) -> Outcome:
        if uci in self.config.exclude_messages:   # 상대 스키마 판에 없는 메시지 (DEC-110)
            self.counters[f"excluded.{uci}"] += 1
            return Outcome("excluded", proto=entry.full_name, uci_name=uci, key=key, reason="excluded by config")
        conv = self.converter_for(entry, uci)
        if conv is None:
            return self._reject(Outcome("unmapped", proto=entry.full_name, uci_name=uci, key=key,
                                        reason="no converter"))
        try:
            raw = conv.to_uci(msg, ctx)
        except (ConversionError, InvalidMessage, ValueError, TypeError, KeyError) as exc:
            self.counters["invalid"] += 1
            return self._reject(Outcome("rejected", proto=entry.full_name, uci_name=uci, key=key,
                                        reason=f"{type(exc).__name__}: {exc}"))
        items = raw if isinstance(raw, list) else [raw]
        if not items:
            return Outcome("skipped_empty", proto=entry.full_name, uci_name=uci, key=key, reason="empty list")
        topic = self.config.topic(entry.iface)
        last_obj: dict | None = None
        last_skip: Outcome | None = None
        exported_any = False
        for data in items:
            try:
                obj = self.envelope(uci, data, at)
                if self.config.envelope:   # 봉투 안 문자열은 ASCII (DEC-111). 공개 XSD 문자열 패턴도 [ -~]다
                    fixed = [0]
                    obj = to_ascii(obj, fixed)
                    if fixed[0]:
                        self.counters["envelope_ascii_replaced"] += fixed[0]
                        log.warning("gateway: %d non-ASCII strings replaced in %s", fixed[0], uci)
                self.to_xml(obj)
            except (ConversionError, InvalidMessage, ValueError, TypeError, KeyError) as exc:
                self.counters["invalid"] += 1
                return self._reject(Outcome("rejected", proto=entry.full_name, uci_name=uci, key=key,
                                            reason=f"{type(exc).__name__}: {exc}"))
            ok, why = self.commands.admit(uci, obj, msg.header.source)
            if not ok:   # 끝 상태를 낸 CommandID의 이후 상태, RECEIVED 반복 (DEC-097)
                self.counters["skipped_command_state"] += 1
                log.debug("gateway: %s %s from %s not sent: %s", uci, getattr(msg, "command_id", ""),
                          msg.header.source, why)
                last_skip = Outcome("skipped_command_state", proto=entry.full_name, uci_name=uci, key=key, reason=why)
                continue
            self.counters["exported"] += 1
            self.counters[f"exported.{uci}"] += 1
            self._emit(topic, obj)
            self.retained.note(entry.full_name, uci, topic, msg, obj)
            self.latest.note(entry.full_name, uci, topic, msg, obj)
            last_obj = obj
            exported_any = True
        if not exported_any and last_skip is not None:
            return last_skip
        return Outcome("exported", proto=entry.full_name, uci_name=uci, topic=topic, key=key, message=last_obj)

    def _emit(self, topic: str, obj: dict) -> None:
        if self._outbox is not None and self._loop is not None:
            self._loop.call_soon_threadsafe(self._outbox.put_nowait, (topic, obj))
        elif self.sink is not None:
            res = self.sink(topic, self.outbound(obj))
            if asyncio.iscoroutine(res):
                res.close()
                raise RuntimeError("async sink needs Gateway.start() inside an event loop")

    def replay(self, topic: str, obj: dict) -> None:
        """보관한 마지막 값을 늦게 붙은 구독자를 위해 다시 보낸다 (DEC-089). 이미 검증한 메시지다"""
        self.counters["replayed"] += 1
        self._emit(topic, obj)

    async def run_sender(self) -> None:
        """outbox → sink(LA-CAL PUB). 전송 오류는 세고 계속한다"""
        assert self._outbox is not None, "start() inside an event loop first"
        while True:
            topic, obj = await self._outbox.get()
            try:
                res = self.sink(topic, self.outbound(obj)) if self.sink else None
                if asyncio.iscoroutine(res):
                    await res
                self.counters["sent"] += 1
            except Exception as exc:  # CalError 포함
                self.counters["send_failed"] += 1
                self._reject(Outcome("send_failed", uci_name=next(iter(obj)), topic=topic, reason=str(exc)))

    async def drain(self) -> None:
        """시험용: RX 워커 큐와 outbox가 모두 빌 때까지 기다린다"""
        if self._rx_use_worker:
            while self._rx_queue.unfinished_tasks > 0:
                await asyncio.sleep(0.01)
            await asyncio.sleep(0)
        if self._outbox is None:
            return
        while not self._outbox.empty():
            await asyncio.sleep(0.01)

    # ------------------------------------------------------------------ 2단계: 수신
    def _reject_external(self, out: Outcome) -> Outcome:
        """외부 입력 거부 기록 후 표준 MA_CommErrorReport를 외부 경계(swarm.c2)로 발행한다 (DEC-140, OPN-086)."""
        self._emit_comm_error(out.uci_name, out.reason)
        return self._reject(out)

    def _emit_comm_error(self, uci_name: str, reason: str) -> None:
        """외부 입력 거부 시 MA_CommErrorReport를 생성·XSD 검증 후 swarm.c2로 발행한다 (내부 버스 미발행)."""
        if not self.config.emit_comm_error_report:
            return
        if COMM_ERROR_UCI in self.config.exclude_messages:
            return
        detail_raw = f"{uci_name}: {reason}" if uci_name else (reason or "external message rejected")
        detail = "".join(ch if 0x20 <= ord(ch) <= 0x7E else " " for ch in to_ascii(detail_raw)).strip()[:1024]
        if not detail:
            detail = "external message rejected"
        seq = self.counters["comm_error_emitted"] + 1
        data: dict = {
            "CommErrorReportID": self.ids.ref("comm_error", f"err-{seq}"),
            "SystemID": self.ctx.system(self.config.gcs),
            "ErrorDetail": detail,
        }
        if uci_name:
            try:
                mt = self.envelopes.message_type(uci_name)
            except EnvelopeError:
                mt = ""
            if mt:
                data["AssociatedMessage"] = [{"MessageType": mt}]
        obj = self.envelope(COMM_ERROR_UCI, data)
        try:
            self.to_xml(obj)
        except InvalidMessage as exc:
            log.warning("gateway: %s validation failed: %s", COMM_ERROR_UCI, exc)
            return
        self.counters["comm_error_emitted"] += 1
        self._emit(self.config.topic("c2"), obj)

    def handle_incoming(self, uci_name: str, obj: dict) -> Outcome:
        """전송 경로에서 받은 메시지. 봉투(MA_RxDataPayload)면 풀어서 handle_external로 (DEC-111)"""
        if uci_name != RX:
            if self.config.envelope:
                self.counters["ext_rx"] += 1
                return self._reject_external(Outcome("rejected", uci_name=uci_name, reason=f"envelope required ({RX})"))
            return self.handle_external(uci_name, obj)
        self.counters["envelope_rx"] += 1
        try:
            name, inner = self.envelopes.unwrap(obj, self.system_uuid)
        except NotAddressed as exc:
            self.counters["envelope_not_addressed"] += 1
            log.info("gateway: %s ignored: %s", RX, exc)
            return Outcome("ignored", uci_name=RX, reason=str(exc))
        except EnvelopeError as exc:
            self.counters["envelope_invalid"] += 1
            return self._reject_external(Outcome("rejected", uci_name=RX, reason=str(exc)))
        orig = str(((obj.get(RX) or {}).get("MessageData") or {}).get("DataPayloadOriginatorID", {}).get("UUID", ""))
        return self.handle_external(name, inner, sender_uuid=orig)

    def handle_xml(self, body: bytes) -> Outcome:
        """UCI XML 문서 한 건(STOMP 본문, DEC-110). XSD 검증 → OMS JSON → handle_incoming"""
        try:
            root = etree.fromstring(body, parser=_XML_PARSER)
            self.codec.validate_xml(root)
            obj = self.codec.xml_to_json(root)
        except (etree.XMLSyntaxError, InvalidMessage, ValueError, KeyError) as exc:
            self.counters["ext_rx"] += 1
            self.counters["ext_invalid"] += 1
            return self._reject_external(Outcome("rejected", uci_name=_root_name(body), reason=f"invalid XML: {exc}"))
        return self.handle_incoming(next(iter(obj)), obj)

    def signal_ack(self, body: bytes, start: bool) -> dict:
        """시험 하네스 시작·정지 신호(ServiceConfigurationChangeRequest)의 응답 (DEC-110).
        RequestID를 그대로 싣고 시작은 COMPLETED, 정지는 CANCELED. 신호는 검증하지 않고 RequestID만 읽는다"""
        rid: dict = {}
        try:
            root = etree.fromstring(body, parser=_XML_PARSER)
            node = root.find("{*}MessageData/{*}RequestID")
            if node is not None:
                u, label = node.findtext("{*}UUID"), node.findtext("{*}DescriptiveLabel")
                if u:
                    rid["UUID"] = str(uuid.UUID(u.strip()))
                if label:
                    rid["DescriptiveLabel"] = label
        except (etree.XMLSyntaxError, ValueError):
            pass
        if "UUID" not in rid:
            rid["UUID"] = str(uuid.uuid4())
        self.counters["signal_start" if start else "signal_stop"] += 1
        obj = self.envelope("ServiceConfigurationChangeRequestStatus",
                            {"RequestID": rid, "RequestProcessingState": "COMPLETED" if start else "CANCELED"})
        self.to_xml(obj)
        log.info("gateway: test harness %s signal %s acked", "start" if start else "stop",
                 rid.get("DescriptiveLabel", rid["UUID"]))
        return obj

    def resolve_applicable(self, applicable_to: dict, what: str = "message") -> tuple[str, list[str]]:
        """MA_PackageSystemType(ALL | NON | PackageID | SystemID) 공통 해석 (DEC-128, CR-GW-009)"""
        return resolve_applicable(applicable_to, self.ctx, what)

    def _handle_task_cache(self, uci_name: str, obj: dict) -> Outcome:
        """외부 MA_Task·MA_TaskPlan을 공개 XSD로 검증해 내부 캐시에만 저장한다 (버스 미발행, DEC-139)"""
        self.counters["ext_rx"] += 1
        try:
            if set(obj) != {uci_name}:
                raise InvalidMessage(f"message name mismatch: {sorted(obj)}")
            self.codec.validate_xml(self.codec.json_to_xml(obj))
        except (InvalidMessage, ValueError, TypeError, KeyError) as exc:
            self.counters["ext_invalid"] += 1
            return self._reject_external(Outcome("rejected", uci_name=uci_name, reason=f"invalid: {exc}"))
        data = obj[uci_name].get("MessageData", {})
        if uci_name == TASK_UCI:
            ref = data["TaskID"]
            key = str(ref.get("UUID", "")).lower()
            self.ctx.tasks.put(key, ref.get("Version"), data)
        else:
            ref = data["TaskPlanID"]
            key = str(ref.get("UUID", "")).lower()
            self.ctx.task_plans.put(key, ref.get("Version"), data)
        self.counters["ext_cached"] += 1
        return Outcome("cached", uci_name=uci_name)

    def _handle_rbac_cache(self, uci_name: str, obj: dict) -> Outcome:
        """외부 MA_OperatorRole·MA_Authorization을 공개 XSD로 검증해 RBAC 정책 캐시에 반영한다 (DEC-141, IMP-GW-055)."""
        self.counters["ext_rx"] += 1
        try:
            if set(obj) != {uci_name}:
                raise InvalidMessage(f"message name mismatch: {sorted(obj)}")
            self.codec.validate_xml(self.codec.json_to_xml(obj))
            if uci_name == RBAC_ROLE_UCI:
                self.rbac.update_role(obj)
            else:
                self.rbac.update_authorization(obj)
        except (InvalidMessage, ValueError, TypeError, KeyError) as exc:
            self.counters["ext_invalid"] += 1
            return self._reject_external(Outcome("rejected", uci_name=uci_name, reason=f"invalid: {exc}"))
        self.counters["rbac_cached"] += 1
        return Outcome("cached", uci_name=uci_name)

    def handle_external(self, uci_name: str, obj: dict, *, sender_uuid: str = "") -> Outcome:
        """LA-CAL에서 받은 외부 메시지. 검증 → RBAC 인가 → 변환 → swarm/<gcs>/tx/<c2|mp>/<msg>"""
        if uci_name in RBAC_CACHE_UCIS:   # 버스로 넘기지 않고 RBAC 캐시에 보관 (DEC-141)
            return self._handle_rbac_cache(uci_name, obj)
        if self.rbac.is_active:
            eff_sender = sender_uuid or str(((obj.get(uci_name) or {}).get("MessageHeader") or {})
                                            .get("SystemID", {}).get("UUID", ""))
            allowed, why = self.rbac.authorize(eff_sender, uci_name, now=self.ctx.now())
            if not allowed:
                self.counters["ext_rx"] += 1
                self.counters["rbac_denied"] += 1
                self.counters["ext_rejected"] += 1
                return self._reject_external(Outcome("rejected", uci_name=uci_name, reason=f"rbac denied: {why}"))
        if uci_name == QUERY:   # 버스로 넘기지 않고 Gateway가 답한다 (DEC-112)
            self.counters["ext_rx"] += 1
            return self.handle_query(obj)
        if uci_name in TASK_CACHE_UCIS:   # 버스로 넘기지 않고 내부 캐시에 보관 (DEC-139)
            return self._handle_task_cache(uci_name, obj)
        self.counters["ext_rx"] += 1
        candidates = [e for e in self.import_entries() if e.uci_name == uci_name]
        if not candidates:
            return self._reject_external(Outcome("rejected", uci_name=uci_name, reason="no inbound mapping (STD C2/MP)"))
        try:
            if set(obj) != {uci_name}:
                raise InvalidMessage(f"message name mismatch: {sorted(obj)}")
            self.codec.validate_xml(self.codec.json_to_xml(obj))
        except (InvalidMessage, ValueError, TypeError, KeyError) as exc:
            self.counters["ext_invalid"] += 1
            return self._reject_external(Outcome("rejected", uci_name=uci_name, reason=f"invalid: {exc}"))
        data = obj[uci_name].get("MessageData", {})
        errors = []
        for entry in candidates:
            try:
                result = self.converters[entry.full_name].from_uci(data, self.ctx)
            except (ConversionError, ValueError, TypeError, KeyError) as exc:
                errors.append(f"{entry.short_name}: {exc}")
                continue
            if result is None:
                continue
            if isinstance(result, NoOp):   # ApplicableToIDs/NON: 무동작 수락, 버스로 빈 대상 전송 금지 (DEC-128)
                self.counters["ext_noop"] += 1
                log.info("gateway: %s accepted as no-op (%s)", uci_name, result.reason)
                return Outcome("noop", proto=entry.full_name, uci_name=uci_name, reason=result.reason)
            msg, dst = result
            unknown = self.entities.unknown(dst)
            if unknown:   # 시나리오에도 수신 보고에도 없는 기체 (D-35). 버스에 내지 않는다
                reason = f"unknown entity {unknown} (not in scenario or reports to {self.config.gcs})"
                errors.append(f"{entry.short_name}: {reason}")
                self._notify_rejected(msg, unknown, reason)
                continue
            key = self.publish_inbound(entry, msg, dst)
            if isinstance(msg, c2_pb2.GroupAssignment):
                self.entities.apply_group_assignment(msg)
            self.counters["ext_published"] += 1
            return Outcome("published", proto=entry.full_name, uci_name=uci_name, key=key)
        self.counters["ext_rejected"] += 1
        return self._reject_external(Outcome("rejected", uci_name=uci_name, reason="; ".join(errors) or "not convertible"))

    def publish_inbound(self, entry: MappingEntry, msg, dst: list[str]) -> str:
        """GCS가 보내는 C2·MP처럼 tx에 싣는다. Datalink가 기체로 전달한다. seq는 발행자·키별이다 (DEC-077)"""
        if entry.l1 not in INBOUND_L1:
            raise ValueError(f"{entry.short_name}: gateway publishes only c2/mp")
        key = keys.tx(self.config.gcs, keys.Iface(entry.iface), entry.short_name)
        seq = self._tx_seq.get(key, 0)
        self._tx_seq[key] = seq + 1
        msg.header.source = self.config.gcs
        msg.header.seq = seq
        env = link_pb2.LinkEnvelope(dst=list(dst), iface=entry.l1, msg_type=entry.full_name,
                                    payload=msg.SerializeToString(), priority=0, publisher=self.config.participant)
        env.header.source = self.config.gcs
        env.header.seq = seq
        self.l1_bus.put(key, env.SerializeToString(), protobuf_encoding(env.DESCRIPTOR.full_name))
        return key

    def _notify_rejected(self, msg, entities: list[str], reason: str) -> None:
        """거부한 외부 작업 명령·임무 계획·패키지 명령을 외부에 알린다 (D-35, DEC-118).
        작업/패키지 명령은 각각 MA_TaskStatus(DROPPED) / MA_PackageManagementCommandStatus(REJECTED)를 낸다"""
        if isinstance(msg, mp_pb2.PlanModificationRequest) and msg.request_id:
            entry = self.table.by_full_name(mp_pb2.PlanModificationStatus.DESCRIPTOR.full_name)
            if entry is not None:
                at = self.ctx.now()
                ctx = replace(self.ctx, now=lambda: at)
                st = mp_pb2.PlanModificationStatus(
                    request_id=msg.request_id,
                    plan_id=msg.plan_id,
                    entity_id=msg.entity_id,
                    state=common_pb2.COMMAND_STATE_REJECTED,
                    reason=f"rejected by gateway: {reason}"[:200],
                )
                st.header.source = self.config.gcs
                if self.clock.last_us is not None:
                    st.header.sim_time_us = self.clock.last_us
                out = self._export_one(entry, entry.uci_name, st, "", ctx, at)
                if out.status == "exported":
                    self.counters["ext_rejected_notified"] += 1
            return
        if isinstance(msg, c2_pb2.GroupAssignment) and msg.command_id:
            entry = self.table.by_full_name(c2_pb2.GroupAssignmentStatus.DESCRIPTOR.full_name)
            if entry is not None:
                at = self.ctx.now()
                ctx = replace(self.ctx, now=lambda: at)
                st = c2_pb2.GroupAssignmentStatus(
                    command_id=msg.command_id, group_id=msg.group_id,
                    state=common_pb2.COMMAND_STATE_REJECTED,
                    reason=f"rejected by gateway: {reason}"[:200])
                st.header.source = self.config.gcs
                if self.clock.last_us is not None:
                    st.header.sim_time_us = self.clock.last_us
                out = self._export_one(entry, entry.uci_name, st, "", ctx, at)
                if out.status == "exported":
                    self.counters["ext_rejected_notified"] += 1
            return
        pairs: list[tuple[str, str]] = []
        unknown_set = set(entities)
        if isinstance(msg, c2_pb2.TaskCommand) and msg.task_id:
            pairs = [(eid, msg.task_id) for eid in entities]
        elif isinstance(msg, mp_pb2.MissionPlan):
            for task in msg.tasks:
                if not task.task_id:
                    continue
                for eid in task.assignees:
                    if eid in unknown_set:
                        pairs.append((eid, task.task_id))
        if not pairs:
            return
        entry = self.table.by_full_name(c2_pb2.TaskStatus.DESCRIPTOR.full_name)
        at = self.ctx.now()
        ctx = replace(self.ctx, now=lambda: at)
        for eid, task_id in pairs:
            st = c2_pb2.TaskStatus(task_id=task_id, state=common_pb2.COMMAND_STATE_REJECTED,
                                   reason=f"rejected by gateway: {reason}"[:200])
            st.header.source = eid
            if self.clock.last_us is not None:
                st.header.sim_time_us = self.clock.last_us
            out = self._export_one(entry, entry.uci_name, st, "", ctx, at)
            if out.status == "exported":
                self.counters["ext_rejected_notified"] += 1

    # ------------------------------------------------------------------
    def _reject(self, out: Outcome) -> Outcome:
        self.counters["rejected" if out.status != "unmapped" else "unmapped"] += 1
        self.rejections.append(out)
        log.warning("gateway %s: %s %s %s: %s", out.status, out.proto or "-", out.uci_name or "-",
                    out.key or out.topic, out.reason)
        return out

"""Agent 런타임 (IMP-AGT-006, DEC-005, DEC-013, DEC-014).

한 프로세스가 여러 기체를 호스팅한다. 프레임 처리 순서(sim/clock/tick 하나당):
  1. 기체마다 수신 버퍼를 넘기고 ctx(frame, 시각, dt)를 갱신한다
  2. MA: 기체별 on_step(ID 순), 일괄 MA on_step_batch(플러그인 이름 순)
  3. FA: 이번 프레임 NavigationBatch에 있는 기체만 step → 틱당 1건 onboard_batch/ControlBatch/<participant> (DEC-081)
  4. lockstep이면 sim/clock/done/<participant>에 FrameDone

구독하는 키: sim/clock/tick, sim/ctrl/cmd·sim/ctrl/scenario(런타임만, MA에 노출하지 않음, DEC-037),
onboard_batch/NavigationBatch(런타임만, MA에 노출하지 않음, DEC-013), 기체마다 ONBOARD_INBOUND의 onboard/<id>/<msg>,
swarm/<id>/rx/**. 맡은 기체마다 따로 열고 엔티티 자리 와일드카드는 쓰지 않는다 (DEC-100, IMP-AGT-052).
truth/**와 link/**는 구독하지 않는다 (PRP-SIM-003).
threaded면 모든 구독을 ordered로 열어 Core가 낸 순서대로 큐에 넣는다 (DEC-083, D-33).
"""

import logging
import os
import queue
import threading
import time
import traceback
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import numpy as np
from google.protobuf.message import Message

from swarm.v1 import c2_pb2, entity_pb2, fa_pb2, link_pb2, options_pb2, sim_pb2, vi_pb2
from swarm_api import BatchMissionAutonomy, Bus, NavBatch, Sample, keys
from swarm_api.keys import Iface

from .messages import decode, encoding, full_name, short_name
from .params import OWNER_KEY, ParamSet, param_defs
from .plugins import PluginRegistry
from .profiling import ENV as PROFILE_ENV, TickProfile, input_class
from .ports import C2_INBOUND
from .reporting import activity_key, vi_key
from .vehicle import Vehicle

log = logging.getLogger("swarm_agent")

L1_ENUM = {
    "c2": options_pb2.L1_INTERFACE_C2,
    "vi": options_pb2.L1_INTERFACE_VI,
    "ms": options_pb2.L1_INTERFACE_MS,
    "mp": options_pb2.L1_INTERFACE_MP,
    "md": options_pb2.L1_INTERFACE_MD,
    "p2p": options_pb2.L1_INTERFACE_P2P,
}
_PRIORITY = {"c2": 0, "p2p": 1}

# onboard/<id>/<msg> 중 런타임이 받는 것. 이 키만 구독하므로 자기가 낸 명령이 되돌아오지 않는다 (DEC-081, DEC-119, DEC-138)
ONBOARD_INBOUND = frozenset({"SystemStatus", "Detection", "SensorActivity", "JammerActivity", "StrikeActivity",
                             "WeaponEngagementZone", "StoreLoadout", "MissionPlan"})
LOST_LINK_TIMEOUT_S = 5.0  # MA 변수 lost_link_timeout_s가 없을 때 (DEC-078 기본값)


@dataclass
class RuntimeConfig:
    participant: str = "agent-0"
    entities: set[str] | None = None  # None이면 AutonomySpec이 있는 기체
    strict: bool = False              # 플러그인 예외를 다시 던진다 (시험용)
    vi_report_hz: float = 1.0         # NavigationReport GCS 보고 빈도(모의 시간). 0 이하면 끈다 (DEC-071)
    activity_max_hz: float = 10.0     # 임무장비·VI 상태 변화 보고의 키별 최대 빈도. 0 이하면 제한 없음 (DEC-056, DEC-071). 키는 reporting.activity_key·vi_key
    profile: str = ""                 # 틱 단계별 계측 결과 JSON 경로. 비우면 환경 변수 SWARM_AGENT_PROFILE, 그것도 없으면 끔 (DEC-086)


@dataclass
class RuntimeStats:
    ticks: int = 0
    late_onboard: int = 0   # lockstep에서 처리할 틱이 지난 뒤 도착한 onboard 입력 (D-30)
    ma_s: float = 0.0
    fa_s: float = 0.0
    frame_s: list[float] = field(default_factory=list)  # 틱 처리 시간 (최근 것만)


def _py_value(v):
    """Struct Value → Python. MessageToDict는 NaN·inf에서 예외를 내므로 직접 변환한다 (DEC-038)"""
    kind = v.WhichOneof("kind")
    if kind == "number_value":
        n = v.number_value
        return int(n) if n.is_integer() and abs(n) < 2**53 else n
    if kind == "string_value":
        return v.string_value
    if kind == "bool_value":
        return v.bool_value
    if kind == "struct_value":
        return {k: _py_value(x) for k, x in v.struct_value.fields.items()}
    if kind == "list_value":
        return [_py_value(x) for x in v.list_value.values]
    return None


def _struct_dict(s) -> dict:
    return {k: _py_value(x) for k, x in s.fields.items()}


def vehicle_rng(seed: int, entity_id: str) -> np.random.Generator:
    """시드와 기체 ID로 정해지는 난수 생성기 (lockstep 결정론)"""
    return np.random.default_rng([seed, zlib.crc32(entity_id.encode())])


# 적재 상태에서 EntityParams를 다시 발행하는 주기 (벽시계, DEC-035)
PARAM_PUBLISH_S = 1.0

# threaded 모드에서 틱을 받았는데 같은 프레임의 항법 보고가 덜 왔을 때 기다리는 최대 시간(벽시계)
NAV_WAIT_S = 0.05
ACTIVITY_PERIOD_US = 1_000_000  # 임무장비 상태 주기 보고 (DEC-051)
ACTIVITY_NAMES = frozenset({"SensorActivity", "JammerActivity", "StrikeActivity", "WeaponEngagementZone"})
# lockstep에서 onboard 입력을 처리하는 틱 = header.frame + 지연 (D-30, DEC-039).
# Core는 틱 P 직전에 입력을 몰아 내므로 그 틱에 도착이 보장되지 않고, 틱 P+1은 Agent의 FrameDone(P) 뒤에야 나온다.
# SystemStatus는 P에 찍히고(publish_frame), 임무장비 출력은 적분 프레임 P-1로 찍혀 틱 P 앞에 나온다(step_payload)
ONBOARD_LAG_FRAMES = {"SystemStatus": 1, "MissionPlan": 0}
ONBOARD_LAG_DEFAULT = 2
DATALINK_PREFIX = "datalink"  # run.participants 중 이 접두어로 시작하는 것이 Datalink (DEC-040)


class AgentRuntime:
    def __init__(self, bus: Bus, config: RuntimeConfig | None = None, registry: PluginRegistry | None = None,
                 threaded: bool = False, *, l1_bus: Bus | None = None) -> None:
        """threaded=True면 콜백은 큐에 넣기만 하고 run()이 처리한다(Zenoh). False면 콜백 안에서 바로 처리한다.
        l1_bus가 주어지면 A-GRA MA L1 경계(swarm/<id>/{tx,rx}/**)만 l1_bus로 분리한다 (IMP-AGT-083, DEC-142)."""
        self.bus = bus
        self.l1_bus = l1_bus if l1_bus is not None else bus
        self.config = config or RuntimeConfig()
        keys.check_entity_id(self.config.participant)
        self.registry = registry or PluginRegistry()
        self._queue: queue.Queue[Sample] | None = queue.Queue() if threaded else None
        # 항법 보고를 기다리는 틱과 기한 (threaded 모드만)
        self._pending_tick: tuple[sim_pb2.ClockTick, float] | None = None
        self._nav_timeout = False
        self._nav_frame: int | None = None          # 마지막으로 받은 NavigationBatch의 프레임 (DEC-081)
        self._control_seq = 0                       # ControlBatch 일련번호
        # lockstep 수신 결정성 (DEC-040): Datalink의 FrameDone(f)을 받은 뒤에 틱 f+1을 처리하고,
        # rx는 rx_time_us <= 틱 시각일 때만 소비한다
        self._lockstep = False
        self._dl_names: tuple[str, ...] = ()
        self._dl_done: dict[str, int] = {}          # 참여자 → 처리해도 되는 다음 틱 번호
        # 송신 개수 장벽 (DEC-044): 기체별 swarm/<e>/tx/** 누적 발행 수와 swarm/<e>/rx/** 누적 수신 수
        self._tx_count: dict[str, int] = {}
        self._rx_count: dict[str, int] = {}
        self._dl_sent: dict[str, dict[int, dict[str, int]]] = {}  # 참여자 → 프레임 → FrameDone.sent_count
        # 임무장비·VI 상태 보고(DEC-051, DEC-063, DEC-071)의 키별 상태는 Vehicle.activity_reports·vi_reports에 둔다
        self._gcs: dict[str, str] = {}
        self._ticks_seen = 0
        self._prev_tick_us: int | None = None
        self._rx_hold: dict[str, list] = {}         # 기체 → [(rx_time_us, source, seq, iface, msg)]
        self._onboard_hold: dict[str, list] = {}    # 기체 → [(처리할 틱, 메시지 이름, seq, msg)] (lockstep, D-30)
        self._last_frame: int | None = None         # 마지막으로 처리한 틱
        self._subs = [self._subscribe(keys.CLOCK_TICK), self._subscribe(keys.SIM_CTRL_CMD),
                      self._subscribe(keys.SIM_CTRL_SCENARIO)]
        self._vehicle_subs: list = []
        self._state_lock = threading.Lock()
        self.scenario: sim_pb2.Scenario | None = None
        self.vehicles: dict[str, Vehicle] = {}
        self._order: list[Vehicle] = []
        self._batches: dict[str, tuple[BatchMissionAutonomy, list[Vehicle]]] = {}
        self._initialized = False
        self._started = False
        self.seed = 0
        self.mode = sim_pb2.RUN_MODE_UNSPECIFIED
        self.stopped = False
        self.stats = RuntimeStats()
        self._tx_seq: dict[str, int] = {}
        self._warned: set[str] = set()
        self._pending_params: list[tuple[str, int, dict]] = []  # (entity, owner, 바꿀 값). 다음 프레임 시작에 적용
        self._param_due = 0.0
        self._sim_time_us = 0
        prof_path = self.config.profile or os.environ.get(PROFILE_ENV, "")
        self._prof: TickProfile | None = TickProfile(prof_path) if prof_path else None
        self._prof_tick_s = 0.0                     # handle() 안에서 틱 처리에 쓴 시간 (입력 처리 시간에서 뺀다)
        self.harness = None                         # 시험 하네스 어댑터 (harness_bridge.HarnessBridge, DEC-113). 기본 꺼짐
        self._state_srv = (
            self.bus.serve(keys.SIM_CTRL_AGENT_STATE, self._on_agent_state_query)
            if hasattr(self.bus, "serve") else None
        )

    # ---- 버스 입력 ----

    def _subscribe(self, keyexpr: str, *, bus: Bus | None = None):
        """런타임의 구독은 모두 여기서 연다. Zenoh 기본 콜백은 구독마다 스레드가 달라 구독 간 순서가 깨지므로
        (D-33) threaded면 ordered로 열어 수신 스레드 하나에서 도착 순서대로 큐에 넣는다. 이때 콜백은 큐에 넣기만 한다.
        threaded가 아니면 콜백이 처리와 발행까지 하므로 수신 스레드를 막지 않게 ordered로 열지 않는다 (DEC-083)"""
        target = bus if bus is not None else self.bus
        return target.subscribe(keyexpr, self._on_sample, ordered=self._queue is not None)

    def _on_sample(self, s: Sample) -> None:
        if self._queue is not None:
            self._queue.put(s)
        else:
            self.handle(s)

    def handle(self, s: Sample) -> None:
        """입력 하나를 처리한다. 어떤 입력도 프로세스를 죽이지 못한다 (DEC-038): 예외는 로그로 남기고 넘어간다"""
        try:
            if self._prof is None:
                self._handle(s)
            else:
                t0, tick0 = time.perf_counter(), self._prof_tick_s
                self._handle(s)
                self._prof.add_input(input_class(s.key), time.perf_counter() - t0 - (self._prof_tick_s - tick0))
        except Exception:
            if self.config.strict:
                raise
            self.warn(f"input on '{s.key}' dropped\n{traceback.format_exc()}")

    def _handle(self, s: Sample) -> None:
        key = s.key
        if key == keys.CLOCK_TICK:
            self._on_tick(sim_pb2.ClockTick.FromString(s.payload))
        elif key == keys.SIM_CTRL_CMD:
            self._on_command(sim_pb2.SimCommand.FromString(s.payload))
        elif key == keys.SIM_CTRL_SCENARIO:
            self._on_scenario(sim_pb2.Scenario.FromString(s.payload))
        elif key.startswith("sim/clock/done/"):
            self._on_done(sim_pb2.FrameDone.FromString(s.payload))
        elif key == keys.NAVIGATION_BATCH:
            self._on_nav_batch(s.payload)
        elif key.startswith("onboard/"):
            self._on_onboard(key, s.payload)
        elif key.startswith("swarm/"):
            self._on_rx(key, s.payload)
            if self._pending_tick is not None:  # 개수가 채워지면 보류한 틱을 푼다 (DEC-044)
                self._try_release()

    def run(self, max_frames: int = 0, should_stop: Callable[[], bool] | None = None) -> None:
        """threaded 모드 처리 루프. Shutdown, max_frames, should_stop()로 끝난다"""
        assert self._queue is not None, "run() needs threaded=True"
        while not self.stopped and not (should_stop and should_stop()):
            timeout = 0.2
            if self._pending_tick is not None and not self._nav_timeout:
                timeout = max(0.0, self._pending_tick[1] - time.monotonic())
            try:
                s = self._queue.get(timeout=timeout)
            except queue.Empty:
                s = None
            if s is not None:
                self.handle(s)
            if self._pending_tick is not None and time.monotonic() >= self._pending_tick[1]:
                self._nav_timeout = True
                self._try_release()
            self._publish_params_due()
            if max_frames and self.stats.ticks >= max_frames:
                break

    def close(self) -> None:
        if self._prof is not None:
            self._prof.flush()
        if self._state_srv is not None:
            self._state_srv.close()
            self._state_srv = None
        self._teardown()
        for sub in self._subs:
            sub.close()
        self._subs = []

    def _on_agent_state_query(self, _key: str) -> list[Sample]:
        """O-54 (DEC-141, IMP-AGT-081): 실행 중 합류 참여자용 최신 TaskStatus·ApprovalRequest 스냅샷 응답."""
        snap = sim_pb2.AgentStateSnapshot()
        entries: list[tuple[str, list[str], Message]] = []
        with self._state_lock:
            order = list(self._order)
            gcs_map = dict(self._gcs)
            for v in order:
                if v.dormant:
                    continue
                gcs = v.spec.controlling_gcs or gcs_map.get(v.entity_id, "")
                dst = [gcs] if gcs else []
                for tid in sorted(v.task_reports):
                    msg = c2_pb2.TaskStatus()
                    msg.CopyFrom(v.task_reports[tid])
                    entries.append((v.entity_id, dst, msg))
                for rid in sorted(v.pending_approvals):
                    msg = c2_pb2.ApprovalRequest()
                    msg.CopyFrom(v.pending_approvals[rid])
                    entries.append((v.entity_id, dst, msg))
        for eid, dst, msg in entries:
            env = snap.envelopes.add(
                dst=dst,
                iface=options_pb2.L1_INTERFACE_C2,
                msg_type=full_name(msg),
                payload=msg.SerializeToString(),
                priority=_PRIORITY["c2"],
                rx_time_us=msg.header.sim_time_us,
                publisher=self.config.participant,
            )
            env.header.source = eid
            env.header.frame = msg.header.frame
            env.header.sim_time_us = msg.header.sim_time_us
            env.header.seq = msg.header.seq
        return [Sample(keys.SIM_CTRL_AGENT_STATE, snap.SerializeToString(), encoding(snap))]

    # ---- sim/ctrl (런타임 전용) ----

    def _on_scenario(self, scenario: sim_pb2.Scenario) -> None:
        """Core가 재발행한 시나리오 (DEC-037). 이미 적재한 것과 name이 같으면 무시, 다르면 다시 적재"""
        if self.scenario is not None and self.scenario.name == scenario.name:
            return
        self.load(scenario)

    def _on_command(self, cmd: sim_pb2.SimCommand) -> None:
        which = cmd.WhichOneof("cmd")
        if which == "load":
            if cmd.load.HasField("scenario"):
                self.load(cmd.load.scenario)
            elif cmd.load.scenario_json:
                self.warn("LoadScenario.scenario_json is deprecated (DEC-024); ignored")
        elif which == "start":
            if cmd.start.seed and not self._started:
                self._reseed(cmd.start.seed)
            self._started = True
        elif which == "reset":
            if self.scenario is not None:
                self.load(self.scenario)
        elif which == "set_params":
            sp = cmd.set_params
            if sp.entity_id in self.vehicles and sp.owner in OWNER_KEY:
                self._pending_params.append((sp.entity_id, sp.owner, _struct_dict(sp.values)))
        elif which == "shutdown":
            self.stopped = True

    def load(self, scenario: sim_pb2.Scenario) -> None:
        self._teardown()
        self.scenario = scenario
        self.seed = scenario.run.seed
        self._started = False
        plan = scenario.mission_plan if scenario.HasField("mission_plan") else None
        criteria = scenario.engagement_criteria if scenario.HasField("engagement_criteria") else None
        new_vehicles: dict[str, Vehicle] = {}
        for spec in scenario.entities:
            if not self._hosts(spec):
                continue
            v = self._make_vehicle(spec, plan, criteria)
            if v is not None:
                new_vehicles[spec.id] = v
        new_order = [new_vehicles[k] for k in sorted(new_vehicles)]
        gcs_ids = sorted(e.id for e in scenario.entities if e.kind == entity_pb2.ENTITY_KIND_GCS)
        new_gcs: dict[str, str] = {}
        for v in new_order:
            gcs = v.spec.controlling_gcs or (gcs_ids[0] if gcs_ids else "")
            if gcs:
                new_gcs[v.entity_id] = gcs
        with self._state_lock:
            self.vehicles = new_vehicles
            self._order = new_order
            self._gcs = new_gcs
        if self._order:
            self._vehicle_subs.append(self._subscribe(keys.NAVIGATION_BATCH))
        # 맡은 기체마다 따로 구독한다. 엔티티 자리 와일드카드는 쓰지 않는다: 실제 기체처럼 자기 앞 수신만 받는다
        # (IMP-AGT-052, DEC-100. IMP-AGT-043의 와일드카드 구독을 대신함)
        for v in self._order:
            for name in sorted(ONBOARD_INBOUND):
                self._vehicle_subs.append(self._subscribe(keys.onboard(v.entity_id, name)))
            self._vehicle_subs.append(self._subscribe(keys.rx_all(v.entity_id), bus=self.l1_bus))
        self._lockstep = scenario.run.mode == sim_pb2.RUN_MODE_LOCKSTEP
        if self._lockstep:
            self._dl_names = tuple(p for p in scenario.run.participants if p.startswith(DATALINK_PREFIX))
        for name in self._dl_names:
            self._vehicle_subs.append(self._subscribe(keys.clock_done(name)))
        log.info("loaded '%s': hosting %d vehicles", scenario.name, len(self._order))
        if self.harness is not None:
            self.harness.bind(self)
        self._publish_params()
        if scenario.run.mode == sim_pb2.RUN_MODE_LOCKSTEP:  # 준비 신호: Core는 참여자 전원의 frame 0 뒤에 첫 틱을 낸다
            self._send_done(0)

    def _hosts(self, spec: entity_pb2.EntitySpec) -> bool:
        if self.config.entities is not None:
            return spec.id in self.config.entities
        a = spec.autonomy
        return bool(a.ma_plugin or a.fa_plugin)

    def _make_vehicle(self, spec, plan, criteria) -> Vehicle | None:
        fa_cls = self.registry.fa_class(spec.autonomy.fa_plugin)
        if fa_cls is None:
            self.warn(f"{spec.id}: FA plugin '{spec.autonomy.fa_plugin}' not found, using default")
            fa_cls = self.registry.fa_class("")
        if fa_cls is None:
            self.warn(f"{spec.id}: no FA plugin available; not hosted")
            return None
        fa_context = {"dynamics": entity_pb2.DynamicsKind.Name(spec.dynamics), "airframe": spec.airframe}
        fa_set = ParamSet.load("fa", spec.autonomy.fa_plugin or "default", param_defs(fa_cls),
                               _struct_dict(spec.autonomy.fa_params))
        ma_name = spec.autonomy.ma_plugin or "hold"
        ma_cls = self.registry.ma_class(ma_name)
        ma_set = ParamSet.load("ma", ma_name, param_defs(ma_cls), _struct_dict(spec.autonomy.ma_params))
        for ps in (fa_set, ma_set):
            for name, reason in ps.rejected.items():
                self.warn(f"{spec.id}: {ps.owner} param '{name}' rejected ({reason})")
        v = Vehicle(self, spec, fa_cls(), fa_set, fa_context, ma_name, ma_set,
                    vehicle_rng(self.seed, spec.id), plan, criteria)
        if ma_cls is None:
            self.warn(f"{spec.id}: MA plugin '{ma_name}' not found; FA holds")
        elif issubclass(ma_cls, BatchMissionAutonomy):
            if ma_name not in self._batches:
                self._batches[ma_name] = (ma_cls(), [])
            self._batches[ma_name][1].append(v)
        else:
            v.ma = ma_cls()
        return v

    def _reseed(self, seed: int) -> None:
        self.seed = seed
        for v in self._order:
            v.ctx.rng = vehicle_rng(seed, v.entity_id)

    def _teardown(self) -> None:
        self._pending_tick = None
        self._nav_timeout = False
        self._nav_frame = None
        self._control_seq = 0
        self._lockstep = False
        self._dl_names = ()
        self._dl_done = {}
        self._tx_count = {}
        self._rx_count = {}
        self._dl_sent = {}
        self._gcs = {}
        self._ticks_seen = 0
        self._prev_tick_us = None
        self._rx_hold = {}
        self._onboard_hold = {}
        self._last_frame = None
        self._pending_params = []
        if self._initialized:
            for v in self._order:
                if v.ma is not None and v.ma_initialized:
                    self._guard(v.entity_id, v.ma.on_shutdown, v.ctx)
            for name, (plugin, members) in sorted(self._batches.items()):
                active = [m.ctx for m in members if m.ma_initialized]
                if active:
                    self._guard(name, plugin.on_shutdown, active)
        for sub in self._vehicle_subs:
            sub.close()
        self._vehicle_subs = []
        with self._state_lock:
            self.vehicles = {}
            self._order = []
            self._gcs = {}
        self._batches = {}
        self._initialized = False

    # ---- onboard / rx ----

    def _on_nav_batch(self, payload: bytes) -> None:
        """배치에 있는 호스팅 기체만 이번 프레임 항법이 새로 왔다(nav_fresh). 다른 참여자의 기체는 건너뛴다 (DEC-081)"""
        batch = vi_pb2.NavigationBatch.FromString(payload)
        self._nav_frame = batch.header.frame
        for v in self._order:
            v.nav_fresh = False
        for report in batch.reports:
            v = self.vehicles.get(report.header.source)
            if v is not None:
                v.nav = report
                v.nav_fresh = True
        self._try_release()

    def _on_onboard(self, key: str, payload: bytes) -> None:
        _, eid, name = key.split("/", 2)
        v = self.vehicles.get(eid)
        if v is None or name not in ONBOARD_INBOUND:
            return
        msg = decode(f"swarm.v1.{name}", payload)
        if self._lockstep:
            self._hold_onboard(v, name, msg)
        else:
            self._apply_onboard(v, name, msg)

    def _hold_onboard(self, v: Vehicle, name: str, msg: Message) -> None:
        """도착 순서가 아니라 메시지의 프레임으로 처리할 틱을 정한다. NavigationBatch처럼 틱을 기다리게 할 수는 없다:
        SystemStatus·임무장비 출력은 바뀔 때만 나와 그 프레임에 메시지가 있는지 Agent가 알 수 없다 (D-30)"""
        due = msg.header.frame + ONBOARD_LAG_FRAMES.get(name, ONBOARD_LAG_DEFAULT)
        if self._last_frame is not None and due <= self._last_frame:
            self.stats.late_onboard += 1              # 처리할 틱을 이미 지났다. 다음 틱에 처리하므로 재현성이 깨질 수 있다
            if self.stats.late_onboard == 1:
                self.warn(f"{v.entity_id}: onboard {name} frame {msg.header.frame} arrived after tick {due}")
        self._onboard_hold.setdefault(v.entity_id, []).append((due, name, msg.header.seq, msg))

    def _release_onboard(self, frame: int) -> None:
        for v in self._order:
            held = self._onboard_hold.get(v.entity_id)
            if not held:
                continue
            due = sorted((e for e in held if e[0] <= frame), key=lambda e: e[:3])
            self._onboard_hold[v.entity_id] = [e for e in held if e[0] > frame]
            for _, name, _, msg in due:
                self._apply_onboard(v, name, msg)

    def _apply_onboard(self, v: Vehicle, name: str, msg: Message) -> None:
        if name == "SystemStatus":
            v.system_status = msg
            v.vi_reports.note(vi_key(name, msg), msg)   # GCS 변화 보고 (DEC-071)
            self._maybe_fault_notification(v, msg)      # 고장 전이 알림 (DEC-122)
        elif name == "Detection":
            v.ports.ms.detection_buffer.push(msg)
        elif name == "StoreLoadout":
            v.ports.ms.on_loadout(msg)               # GCS 보고 (DEC-088)
        elif name == "MissionPlan":
            v.ports.mp.on_message(msg)               # DEC-138: 모기 발사 FPV 초기 임무 수신
        else:
            v.ports.ms.on_activity(msg)
            if name in ACTIVITY_NAMES:
                v.activity_reports.note(activity_key(name, msg), msg)

    @staticmethod
    def _maybe_fault_notification(v: Vehicle, msg: vi_pb2.SystemStatus) -> None:
        """DEC-122: SystemStatus가 DEGRADED/FAILED로 전이하거나 고장 하위시스템이 바뀌면 SystemNotification(FAULT) 예약"""
        bad = tuple(sorted(
            (s.name, s.health) for s in msg.subsystems
            if s.health in (vi_pb2.HEALTH_DEGRADED, vi_pb2.HEALTH_FAILED)
        ))
        is_fault = msg.health in (vi_pb2.HEALTH_DEGRADED, vi_pb2.HEALTH_FAILED) or bool(bad)
        sig = (msg.health, bad)
        if not is_fault:
            v._last_fault_sig = sig
            return
        if v._last_fault_sig == sig:
            return
        v._last_fault_sig = sig
        v._fault_notif_seq += 1
        sev = (c2_pb2.NOTIFICATION_SEVERITY_WARNING
               if msg.health == vi_pb2.HEALTH_FAILED or any(h == vi_pb2.HEALTH_FAILED for _, h in bad)
               else c2_pb2.NOTIFICATION_SEVERITY_CAUTION)
        names = ",".join(n for n, _ in bad) if bad else "system"
        v._pending_notifications.append(c2_pb2.SystemNotification(
            notification_id=f"{v.entity_id}-fault-{v._fault_notif_seq}",
            kind=c2_pb2.NOTIFICATION_KIND_FAULT,
            severity=sev,
            subject_ids=[v.entity_id],
            message=f"fault detected: {names}",
            related_id=bad[0][0] if bad else "system",
        ))

    def _report_activity(self, sim_time_us: int) -> None:
        """GCS 자동 보고. 틱 시작(begin_frame 뒤, MA 전)에 부르므로 송신이 그 틱의 sent_count에 들어간다 (DEC-044).

        - 임무장비 상태(DEC-051): 바뀐 값은 이번 틱에, 전체는 모의 시간 1 s마다 `tx/ms/<Msg>`
        - VI 상태(DEC-071): `FlightCapability`는 첫 틱에 한 번, `NavigationReport`는 vi_report_hz 주기(0이면 끔),
          `SystemStatus`·`FlightCommandStatus`는 바뀔 때 `tx/vi/<Msg>`. 전체 주기 보고는 없다
        - 적재 구성(DEC-088): `StoreLoadout`은 시작할 때(적재가 있으면)와 바뀔 때 `tx/ms/StoreLoadout`
        - GCS 링크가 끊겼다 복구되면(DEC-089) 그 기체의 변화 보고 키 전체와 FlightCapability를 한 번 다시 보낸다.
          현재(마지막) FlightCommandStatus는 이미 보내 지운 종료 상태여도, 진행 중인 작업의 마지막 TaskStatus(`tx/c2`)도
          한 번 다시 보낸다 (DEC-101, DEC-071의 예외)
        - 변화 보고는 키별 최소 간격(activity_max_hz)을 지키고 미룬 변화는 최신 값으로 보낸다 (DEC-056).
          종료 상태(무장 IMPACT·MISSED·REJECTED, 비행 명령 REJECTED·COMPLETED·FAILED·CANCELLED)를 보낸 키는 지운다 (DEC-063)
        """
        period = sim_time_us // ACTIVITY_PERIOD_US
        hz = self.config.activity_max_hz
        min_gap_us = round(1e6 / hz) if hz > 0 else 0
        nav_hz = self.config.vi_report_hz
        nav_period = sim_time_us // round(1e6 / nav_hz) if nav_hz > 0 else None
        for v in self._order:
            if v.dormant:
                continue
            gcs = self._gcs.get(v.entity_id)
            if not gcs:
                continue
            resend_tasks = None
            if v.resync:                                 # GCS 링크 복구: 보고 상태 전체를 한 번 (DEC-089, DEC-101)
                v.resync = False
                cur = v.last_command_status
                if cur is not None:                      # 종료 상태로 지운 현재 명령도 한 번 더 (DEC-101)
                    k = vi_key("FlightCommandStatus", cur)
                    if k not in v.vi_reports.state:
                        v.vi_reports.note(k, cur)
                v.activity_reports.resend_all()
                v.vi_reports.resend_all()
                v.ms_reports.resend_all()
                v.capability_reported = False
                resend_tasks = [v.task_reports[t] for t in sorted(v.task_reports)]
            for msg in v.activity_reports.due(sim_time_us, min_gap_us, period):
                self.send_link(v, "ms", msg, [gcs])
            if not v.capability_reported:
                v.capability_reported = True
                cap = vi_pb2.FlightCapability()
                cap.CopyFrom(v.capability)
                v.stamp(cap)
                self.send_link(v, "vi", cap, [gcs])
            if nav_period is not None and v.nav_report_period != nav_period:
                v.nav_report_period = nav_period
                if v.nav is not None:
                    self.send_link(v, "vi", v.nav, [gcs])
            for msg in v.vi_reports.due(sim_time_us, min_gap_us):
                self.send_link(v, "vi", msg, [gcs])
            if v.ms_reports.dirty:                       # StoreLoadout (DEC-088). 종료 상태가 없어 dirty만 보면 된다
                for msg in v.ms_reports.due(sim_time_us, min_gap_us):
                    v.stamp(msg)
                    self.send_link(v, "ms", msg, [gcs])
            if resend_tasks:                             # 진행 중 작업의 TaskStatus (DEC-101). MA C2 포트와 같은 경로
                for st in resend_tasks:
                    msg = c2_pb2.TaskStatus()
                    msg.CopyFrom(st)
                    v.send_link("c2", msg, [gcs])
            if v._pending_notifications:                 # 고장 운용 사건 알림 (DEC-122)
                for notif in v._pending_notifications:
                    v.send_link("c2", notif, [gcs])
                v._pending_notifications.clear()

    def _on_rx(self, key: str, payload: bytes) -> None:
        parts = key.split("/")
        if len(parts) < 5 or parts[2] != "rx":
            return
        v = self.vehicles.get(parts[1])
        if v is None:
            return
        self._rx_count[v.entity_id] = self._rx_count.get(v.entity_id, 0) + 1
        env = link_pb2.LinkEnvelope.FromString(payload)
        if env.header.source == v.entity_id:
            return
        msg = decode(env.msg_type, env.payload)
        if msg is None:
            self.warn(f"{v.entity_id}: unknown msg_type '{env.msg_type}' on {key}")
            return
        iface = parts[3]
        if self._lockstep:  # 다음 틱에서 rx_time_us <= 틱 시각인 것만 소비한다 (DEC-040)
            self._rx_hold.setdefault(v.entity_id, []).append(
                (env.rx_time_us, env.header.source, env.header.seq, iface, msg))
            return
        self._deliver(v, iface, msg, env.header.source)

    def _deliver(self, v: Vehicle, iface: str, msg: Message, env_source: str = "") -> None:
        if isinstance(msg, c2_pb2.DataPayloadTx) and iface in ("c2", "p2p"):
            # IMP-AGT-080 (DEC-094, DEC-141): DMS 수신을 기체 내부 DataPayloadRx로 변환해 onboard 발행 + MA 포트 전달
            rx = c2_pb2.DataPayloadRx(
                originator=env_source or msg.header.source,
                content_type=msg.content_type,
                payload=msg.payload,
                summary=msg.summary,
            )
            v.stamp(rx)
            rx.payload_id = msg.command_id or f"rx-{rx.header.seq}"
            if msg.header.correlation_id:
                rx.header.correlation_id = msg.header.correlation_id
            elif msg.command_id:
                rx.header.correlation_id = msg.command_id
            self.publish_onboard(v, rx)
            if iface == "c2":
                v.ports.c2.buffer.push(rx)
            else:
                v.ports.p2p.buffer.push(rx)
            return
        if iface == "c2":
            if isinstance(msg, c2_pb2.GcsHeartbeat):
                self._on_heartbeat(v)
            elif isinstance(msg, c2_pb2.ApprovalResponse):
                with self._state_lock:
                    v.pending_approvals.pop(msg.request_id, None)
            if isinstance(msg, C2_INBOUND):
                v.ports.c2.buffer.push(msg)
            else:
                v.ports.mp.on_message(msg)
        elif iface == "p2p":
            v.ports.p2p.buffer.push(msg)
        elif iface == "mp":
            v.ports.mp.on_message(msg)

    def _on_heartbeat(self, v: Vehicle) -> None:
        """GCS 링크 복구 판단 (DEC-089). MA의 LinkMonitor(DEC-078)와 같은 규칙이다: 직전 Heartbeat 뒤 lost_link_timeout_s를
        넘겨 다시 받으면 상실 뒤 복구다. 시각은 처리 중인 틱의 모의 시간이라 lockstep에서 결정적이다"""
        now = self._sim_time_us
        timeout_us = round(float(v.ma_set.values.get("lost_link_timeout_s", LOST_LINK_TIMEOUT_S)) * 1e6)
        if v.hb_last_us is not None and now - v.hb_last_us > timeout_us:
            v.resync = True
        v.hb_last_us = now

    # ---- 프레임 ----

    def _navs_ready(self, frame: int) -> bool:
        """이 프레임의 NavigationBatch를 받았는가. 배치에서 빠진 기체는 기다리지 않는다 (DEC-081)"""
        return self._nav_frame is not None and self._nav_frame >= frame

    def _dl_ready(self, frame: int) -> bool:
        """틱 frame을 처리하려면 Datalink의 FrameDone(frame-1)이 와 있고, 그 sent_count만큼 rx가 도착해 있어야 한다
        (DEC-040, DEC-044)"""
        for n in self._dl_names:
            if self._dl_done.get(n, 0) < frame:
                return False
            sent = self._dl_sent.get(n, {}).get(frame - 1)
            if sent and any(c > self._rx_count.get(e, 0) for e, c in sent.items() if e in self.vehicles):
                return False
        return True

    def _on_done(self, d: sim_pb2.FrameDone) -> None:
        if d.participant not in self._dl_names:
            return
        # 첫 틱 전의 빈 frame 0은 준비 신호다. frame > 0 이거나 sent_count가 있으면 실제 틱 완료이므로 보존한다.
        if self._ticks_seen == 0 and d.frame == 0 and not d.sent_count:
            return
        self._dl_done[d.participant] = max(self._dl_done.get(d.participant, 0), d.frame + 1)
        sent = self._dl_sent.setdefault(d.participant, {})
        sent[d.frame] = dict(d.sent_count)
        for f in [f for f in sent if f < d.frame - 1]:
            del sent[f]
        self._try_release()

    def _try_release(self) -> None:
        if self._pending_tick is None:
            return
        frame = self._pending_tick[0].frame
        navs_ok = self._nav_timeout or self._queue is None or not self._order or self._navs_ready(frame)
        if navs_ok and self._dl_ready(frame):
            self._release_tick()

    def _release_tick(self) -> None:
        tick, _ = self._pending_tick
        self._pending_tick = None
        self._nav_timeout = False
        self._process_tick(tick)

    def _release_rx(self, sim_time_us: int | None) -> None:
        if sim_time_us is None:
            return
        for v in self._order:
            held = self._rx_hold.get(v.entity_id)
            if not held:
                continue
            due = sorted((e for e in held if e[0] <= sim_time_us), key=lambda e: e[:3])
            self._rx_hold[v.entity_id] = [e for e in held if e[0] > sim_time_us]
            for _, src, _, iface, msg in due:
                self._deliver(v, iface, msg, src)

    def _on_tick(self, tick: sim_pb2.ClockTick) -> None:
        # Zenoh는 키마다 다른 스레드에서 콜백을 부르므로 NavigationBatch(N)가 틱(N)보다 늦게 올 수 있다.
        # threaded 모드에서는 그 배치를 NAV_WAIT_S까지 기다린다
        if self._pending_tick is not None:
            self._release_tick()
        self._ticks_seen += 1
        navs_wait = self._queue is not None and self._order and not self._navs_ready(tick.frame)
        if navs_wait or (self._lockstep and not self._dl_ready(tick.frame)):
            self._pending_tick = (tick, time.monotonic() + NAV_WAIT_S)
            self._nav_timeout = False
            return
        self._process_tick(tick)

    def _send_done(self, frame: int) -> None:
        done = sim_pb2.FrameDone(participant=self.config.participant, frame=frame)
        done.sent_count.update(self._tx_count)
        self.bus.put(keys.clock_done(self.config.participant), done.SerializeToString(), encoding(done))

    def _process_tick(self, tick: sim_pb2.ClockTick) -> None:
        t_start = time.perf_counter()
        prof = self._prof
        if prof is not None:
            prof.begin_tick()
        self.mode = tick.mode
        self._sim_time_us = tick.sim_time_us
        self._apply_params()
        self._publish_params_due()
        if prof is not None:
            t = time.perf_counter()
            prof.add("params", t - t_start)
        if self._order:
            self._step(tick)
        if tick.mode == sim_pb2.RUN_MODE_LOCKSTEP:
            if prof is not None:
                t = time.perf_counter()
            self._send_done(tick.frame)
            if prof is not None:
                prof.add("send_done", time.perf_counter() - t)
        self.stats.ticks += 1
        elapsed = time.perf_counter() - t_start
        fs = self.stats.frame_s
        fs.append(elapsed)
        if len(fs) > 10000:
            del fs[:5000]
        if prof is not None:
            self._prof_tick_s += elapsed
            prof.end_tick(tick.frame, elapsed)

    def _step(self, tick: sim_pb2.ClockTick) -> None:
        dt = tick.dt_us * 1e-6
        prof = self._prof
        pc = time.perf_counter
        if prof is not None:
            ta = pc()
        if self._lockstep:
            # 이번 틱의 rx는 Datalink가 지금 내고 있을 수 있다. FrameDone이 보장된 이전 틱 시각까지만 소비한다
            self._release_rx(self._prev_tick_us)
            if prof is not None:
                tb = pc()
                prof.add("release_rx", tb - ta)
                ta = tb
            self._prev_tick_us = tick.sim_time_us
            self._release_onboard(tick.frame)
            self._last_frame = tick.frame
            if prof is not None:
                tb = pc()
                prof.add("release_onboard", tb - ta)
                ta = tb
        if self.harness is not None:                # 하네스에서 받은 VI·MS 입력과 시험 작업 (DEC-113)
            self.harness.drain()
        for v in self._order:
            v.begin_frame(tick.frame, tick.sim_time_us, dt)
            if v.dormant and v.nav_fresh:            # DEC-138: 첫 NavigationBatch 수신 프레임에 즉시 활성화
                v.dormant = False
        if prof is not None:
            tb = pc()
            prof.add("begin_frame", tb - ta)
            ta = tb
            tx0 = sum(self._tx_count.values())
        self._report_activity(tick.sim_time_us)
        if prof is not None:
            tb = pc()
            prof.add("report_activity", tb - ta, sum(self._tx_count.values()) - tx0)  # 횟수 = 이번 틱 GCS 보고 송신 수
            ta = tb
        if not self._initialized:
            self._initialized = True
            for v in self._order:
                if not v.dormant and v.ma is not None:
                    v.ma_initialized = True
                    self._guard(v.entity_id, v.ma.on_init, v.ctx)
            for name, (plugin, members) in sorted(self._batches.items()):
                active = [m for m in members if not m.dormant]
                for m in active:
                    m.ma_initialized = True
                if active:
                    self._guard(name, plugin.on_init, [m.ctx for m in active])
        for v in self._order:                        # DEC-138: 발사로 깨어난 기체의 지연된 MA.on_init 실행
            if not v.dormant and not v.ma_initialized:
                v.ma_initialized = True
                if v.ma is not None:
                    self._guard(v.entity_id, v.ma.on_init, v.ctx)
                elif v.ma_name in self._batches:
                    self._guard(v.ma_name, self._batches[v.ma_name][0].on_init, [v.ctx])

        t0 = time.perf_counter()
        for v in self._order:
            if not v.dormant and v.ma is not None:
                self._guard(v.entity_id, v.ma.on_step, v.ctx)
        for name, (plugin, members) in sorted(self._batches.items()):
            active = [m for m in members if not m.dormant]
            if active:
                self._guard(name, plugin.on_step_batch, [m.ctx for m in active], nav_batch(active))
        t1 = time.perf_counter()

        controls = fa_pb2.ControlBatch()
        for v in self._order:
            if v.dormant:
                v.nav_fresh = False
                continue
            if v.nav is not None and v.nav_fresh:
                out = self._guard(v.entity_id, v.fa.step, v.nav, dt)
                if out is not None:
                    out.header.source = v.entity_id    # Core는 이 값으로 기체를 찾는다
                    v.stamp(out)
                    controls.controls.append(out)
            # P8 SITL (IMP-AGT-095): 외부 상태 제공 FA면 onboard/<id>/ExternalState 발행
            poll_ext = getattr(v.fa, "poll_external_state", None)
            if poll_ext is not None:
                ext_state = self._guard(v.entity_id, poll_ext)
                if ext_state is not None:
                    v.stamp(ext_state)
                    self.bus.put(keys.external_state(v.entity_id), ext_state.SerializeToString(), encoding(ext_state))
            for st in v.fa.pending_status():
                v.ports.vi.push_status(st)
            v.nav_fresh = False
        if prof is not None:
            tb = pc()
            prof.add("ma", t1 - t0)
            prof.add("fa", tb - t1)
            prof.add("init", t0 - ta)
        self._publish_controls(controls, tick)
        t2 = time.perf_counter()
        if prof is not None:
            prof.add("publish_controls", t2 - tb)
        self.stats.ma_s += t1 - t0
        self.stats.fa_s += t2 - t1

    def _publish_controls(self, batch: fa_pb2.ControlBatch, tick: sim_pb2.ClockTick) -> None:
        """틱당 1건. 낼 제어가 없는 틱도 빈 배치를 낸다. FrameDone보다 먼저 나가야 한다 (DEC-081)"""
        h = batch.header
        h.source, h.frame, h.sim_time_us, h.seq = self.config.participant, tick.frame, tick.sim_time_us, self._control_seq
        self._control_seq += 1
        self.bus.put(keys.control_batch(self.config.participant), batch.SerializeToString(), encoding(batch))

    # ---- 매개변수 (DEC-035) ----

    def _apply_params(self) -> None:
        """대기 중인 SetParams를 프레임 시작에 적용하고 알린다. 적용·거부 결과는 바로 발행한다"""
        pending, self._pending_params = self._pending_params, []
        for eid, owner, values in pending:
            v = self.vehicles.get(eid)
            if v is None:
                continue
            ps = v.fa_set if OWNER_KEY[owner] == "fa" else v.ma_set
            changed = ps.change(values)
            for name, reason in ps.rejected.items():
                self.warn(f"{eid}: {ps.owner} param '{name}' rejected ({reason})")
            if changed:
                if ps is v.fa_set:
                    self._guard(eid, v.fa.on_params, ps.values, changed)
                else:
                    v.ctx.params = ps.values
                    if self._initialized and v.ma_initialized:  # on_init 전이면 on_init이 새 값을 읽는다
                        if v.ma is not None:
                            self._guard(eid, v.ma.on_params, v.ctx, changed)
                        elif v.ma_name in self._batches:
                            self._guard(eid, self._batches[v.ma_name][0].on_params, v.ctx, changed)
            self._publish_params(v, ps)

    def _publish_params(self, only: Vehicle | None = None, ps: ParamSet | None = None) -> None:
        targets = [only] if only is not None else self._order
        for v in targets:
            for s in ([ps] if ps is not None else [v.fa_set, v.ma_set]):
                msg = s.to_message(v.entity_id, self._sim_time_us)
                self.bus.put(keys.sim_param(v.entity_id, s.owner), msg.SerializeToString(), encoding(msg))
        self._param_due = time.monotonic() + PARAM_PUBLISH_S

    def _publish_params_due(self) -> None:
        if self._order and time.monotonic() >= self._param_due:
            self._publish_params()

    def _guard(self, who: str, fn, *args):
        try:
            return fn(*args)
        except Exception:
            if self.config.strict:
                raise
            tag = f"{who}:{getattr(fn, '__qualname__', fn)}"
            if tag not in self._warned:
                self._warned.add(tag)
                self.warn(f"plugin error in {tag}\n{traceback.format_exc()}")
            return None

    # ---- 버스 출력 ----

    def publish_onboard(self, v: Vehicle, msg: Message, stamp: bool = False) -> None:
        if stamp:
            v.stamp(msg)
        self.bus.put(keys.onboard(v.entity_id, short_name(msg)), msg.SerializeToString(), encoding(msg))

    def send_link(self, v: Vehicle, iface: str, msg: Message, dst: Iterable[str]) -> None:
        key = keys.tx(v.entity_id, Iface(iface), short_name(msg))
        seq = self._tx_seq.get(key, 0)
        self._tx_seq[key] = seq + 1
        self._tx_count[v.entity_id] = self._tx_count.get(v.entity_id, 0) + 1
        env = link_pb2.LinkEnvelope(dst=list(dst), iface=L1_ENUM[iface], msg_type=full_name(msg),
                                    payload=msg.SerializeToString(), priority=_PRIORITY.get(iface, 1))
        env.header.source = v.entity_id
        env.header.frame = v.frame
        env.header.sim_time_us = v.sim_time_us
        env.header.seq = seq
        self.l1_bus.put(key, env.SerializeToString(), encoding(env))

    def warn(self, text: str) -> None:
        log.warning(text)


def nav_batch(members: list[Vehicle]) -> NavBatch:
    n = len(members)
    lla = np.zeros((n, 3))
    vel = np.zeros((n, 3))
    valid = np.zeros(n, dtype=bool)
    for i, v in enumerate(members):
        if v.nav is None:
            continue
        k = v.nav.kinematics
        lla[i] = (k.position.lat_deg, k.position.lon_deg, k.position.alt_m)
        vel[i] = (k.velocity_ned_mps.x, k.velocity_ned_mps.y, k.velocity_ned_mps.z)
        valid[i] = v.nav_fresh
    return NavBatch(ids=[v.entity_id for v in members], lat_lon_alt=lla, velocity_ned=vel, valid=valid)

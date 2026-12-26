"""상호작용(메시지)별 변환기 플러그인 (IMP-GW-004, DEC-013).

변환기는 내부 proto 메시지 하나(전체 이름)를 맡는다. 대응 UCI 메시지명은 변환기가 정하지 않고
매핑 표(descriptor의 uci_name)에서 받는다.

- to_uci: 내부 메시지 → UCI MessageData(OMS JSON 객체). 1단계(발행)
- from_uci: UCI MessageData → (내부 메시지, 수신 엔티티 목록). 2단계(수신). 지원하지 않으면 None

추가 UCI 변환기(DEC-072): proto의 (uci_also)에 적힌 UCI 메시지는 그 UCI 메시지를 맡는 변환기가 채운다.
이 변환기는 `uci`(맡는 UCI 메시지명)와 `protos`(받을 수 있는 내부 메시지, 비우면 전부)를 갖는다.
어느 내부 메시지에 쓸지는 변환기가 아니라 descriptor의 uci_also가 정한다.

외부 패키지는 엔트리 포인트 그룹 `swarm_gateway.converters`로 변환기 클래스를 추가할 수 있다.
"""
from __future__ import annotations

import datetime as dt
import math
import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from typing import Callable, ClassVar

from google.protobuf.message import Message
from swarm_api.keys import ENTITY_ID_RE

from ..codes import CodeTable
from ..entities import KnownEntities
from ..ids import IdMap
from ..lacal import SCHEMA_VERSION, OmsJsonCodec, uci_timestamp

ENTRY_POINT_GROUP = "swarm_gateway.converters"


class ConversionError(ValueError):
    """변환할 수 없는 값(매핑 없음, 필수 값 없음)"""


@dataclass(frozen=True)
class NoOp:
    """유효한 외부 메시지이지만 대상이 없어(예: ApplicableToIDs/NON) 버스로 보내지 않고 수락한다 (DEC-128)"""
    reason: str = "no-op"


class BoundedStore:
    """오래된 항목부터 버리는 표. 수신 경로 계획과 승인 요청자를 기억한다 (프로세스 재기동 시 사라진다)"""

    def __init__(self, limit: int = 1024):
        self.limit = limit
        self._items: OrderedDict[str, tuple[int | None, object]] = OrderedDict()

    def put(self, key: str, version: int | None, value: object) -> None:
        self._items[key] = (version, value)
        self._items.move_to_end(key)
        while len(self._items) > self.limit:
            self._items.popitem(last=False)

    def get(self, key: str, version: int | None = None):
        """없거나, version을 지정했는데 저장한 판과 다르면 None"""
        found = self._items.get(key)
        if found is None or (version is not None and found[0] != version):
            return None
        return found[1]


def _wall() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class SimClock:
    """모의 시각(µs) → UCI 시각(UTC) (IMP-GW-030 D-36, IMP-GW-033 DEC-098).

    UTC = 기준 시각(epoch) + 모의 시각 (계약 §1). 기준 시각의 출처와 우선순위:
    1. `override`: `--sim-epoch`(명시 재정의, 재현 시험용). 시나리오 값이 와도 바꾸지 않는다.
    2. `scenario`: `sim/ctrl/scenario`의 `Scenario.run.epoch_utc_us`(0이 아닐 때). 새 시나리오가 다른 값을 실으면 다시 정한다.
    3. `first_message`: 시나리오를 받기 전 처음 받은 메시지에서 정한다(그때 벽시계 − 그 모의 시각, 로그).
       그 뒤 시나리오 값이 오면 시나리오 값으로 바꾼다(다른 참여자와 같은 기준). 바뀐 차이는 경고 로그에 남긴다.
    한 기준 안에서는 일시정지·배속에서도 (UCI 시각 − 모의 시각)이 일정하다.
    """
    OVERRIDE, SCENARIO, FIRST = "override", "scenario", "first_message"

    def __init__(self, epoch: dt.datetime | None = None, wall: Callable[[], dt.datetime] = _wall):
        self.epoch = epoch
        self.source: str | None = self.OVERRIDE if epoch is not None else None
        self.wall = wall
        self.last_us: int | None = None
        self.changes = 0                     # 기준을 바꾼 횟수 (첫 메시지 기준 → 시나리오, 시나리오 → 새 시나리오)
        self.mono: Callable[[], float] = time.monotonic
        self.since: float | None = None      # 지금 기준을 정한 단조 시각
        self.last_change: dict | None = None # 마지막 전환 (로그와 같은 값, 시험·진단용)
        self._lock = threading.Lock()

    def _anchor(self, sim_us: int) -> dt.datetime:
        if self.epoch is None:
            self.epoch = self.wall() - dt.timedelta(microseconds=sim_us)
            self.source = self.FIRST
            self.since = self.mono()
            logging.getLogger("swarm_gateway").warning(
                "gateway: no scenario epoch yet; UCI time = %s + sim time (wall clock at sim %.3f s)",
                uci_timestamp(self.epoch), sim_us / 1e6)
        return self.epoch

    def on_scenario_epoch(self, epoch_utc_us: int, via: str = "subscription") -> str | None:
        """시나리오의 기준 시각. 처음 정했으면 "set", 바꿨으면 "changed", 그대로면 None.
        `via`는 시나리오를 받은 길(subscription·query, DEC-109)로 로그에만 쓴다"""
        if epoch_utc_us <= 0:
            return None
        new = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(microseconds=epoch_utc_us)
        log = logging.getLogger("swarm_gateway")
        with self._lock:
            if self.source == self.OVERRIDE:
                if new != self.epoch:
                    log.info("gateway: scenario epoch %s ignored (--sim-epoch %s)", uci_timestamp(new),
                             uci_timestamp(self.epoch))
                return None
            if self.source == self.SCENARIO and new == self.epoch:
                return None
            old, old_source, old_since = self.epoch, self.source, self.since
            now = self.mono()
            self.epoch, self.source, self.since = new, self.SCENARIO, now
            if old is not None:
                self.changes += 1
                self.last_change = {
                    "old": old, "new": new, "old_source": old_source, "via": via,
                    "shift_s": (new - old).total_seconds(),
                    "after_s": None if old_since is None else now - old_since,   # 앞 기준으로 낸 시간
                    "sim_s": None if self.last_us is None else self.last_us / 1e6}
            change = self.last_change
        if old is None:
            log.info("gateway: UCI time = %s + sim time (scenario epoch by %s)", uci_timestamp(new), via)
            return "set"
        log.warning("gateway: UCI time base changed %s -> %s (%s -> scenario by %s, shift %+.3f s, "
                    "%s on %s base, last sim %s)", uci_timestamp(old), uci_timestamp(new), old_source, via,
                    change["shift_s"], "?" if change["after_s"] is None else f"{change['after_s']:.3f} s",
                    old_source, "-" if change["sim_s"] is None else f"{change['sim_s']:.3f} s")
        return "changed"

    def at(self, sim_us: int) -> dt.datetime:
        """메시지 모의 시각의 UTC. 현재 모의 시각으로 기억한다"""
        with self._lock:
            epoch = self._anchor(sim_us)
            self.last_us = sim_us
        return epoch + dt.timedelta(microseconds=sim_us)

    def utc(self, sim_us: int) -> dt.datetime:
        """다른 모의 시각(예: 관측 시각)의 UTC. 현재 모의 시각은 바꾸지 않는다"""
        with self._lock:
            epoch = self._anchor(sim_us)
        return epoch + dt.timedelta(microseconds=sim_us)

    def now(self) -> dt.datetime:
        """마지막으로 본 모의 시각의 UTC. 아직 메시지를 받지 않았으면 벽시계"""
        with self._lock:
            if self.epoch is None or self.last_us is None:
                return self.wall()
            return self.epoch + dt.timedelta(microseconds=self.last_us)


@dataclass
class ConvContext:
    ids: IdMap
    gcs: str
    clock: SimClock = field(default_factory=SimClock)
    now: Callable[[], dt.datetime] | None = None    # 비우면 clock.now. 1단계는 메시지마다 그 모의 시각으로 바꿔 쓴다
    routes: BoundedStore = field(default_factory=BoundedStore)      # 수신한 RoutePlan (UUID → 메시지, DEC-076)
    tasks: BoundedStore = field(default_factory=BoundedStore)       # 수신한 MA_Task (UUID → MessageData, DEC-139)
    task_plans: BoundedStore = field(default_factory=BoundedStore)  # 수신한 MA_TaskPlan (UUID → MessageData, DEC-139)
    approvals: BoundedStore = field(default_factory=BoundedStore)   # 내보낸 ApprovalRequest (request_id → 요청 기체)
    codes: CodeTable = field(default_factory=CodeTable)             # 운용자 6016 번호표 (IMP-GW-040, 기본 비어 있음)
    entities: KnownEntities | None = None                           # 알려진 기체·패키지 추적 (DEC-128)
    codec: OmsJsonCodec | None = None                               # DMS 내부 XML 직렬화·검증용 (DEC-141)
    schema_version: str = SCHEMA_VERSION                            # MessageHeader.SchemaVersion (DEC-141)

    def __post_init__(self) -> None:
        if self.now is None:
            self.now = self.clock.now

    def ts(self) -> str:
        return uci_timestamp(self.now())

    def sim_ts(self, sim_us: int) -> str:
        """메시지 안의 다른 모의 시각(예: TrackShare.observed_time_us)의 UCI 시각"""
        return uci_timestamp(self.clock.utc(sim_us))

    def system(self, entity_id: str) -> dict:
        return self.ids.ref("system", entity_id)


def resolve_applicable(applicability: dict, ctx: ConvContext, what: str) -> tuple[str, list[str]]:
    """MA_PackageSystemType(ALL | NON | PackageID | SystemID) 공통 해석 (DEC-128, CR-GW-009).

    `applicability`는 `{"ApplicableToIDs": {...}}` 또는 `MA_PackageSystemType` dict 자체를 받는다.
    반환 `(branch, targets)`:
      - `("NON", [])`: 무동작 수락 (버스로 빈 대상 전송 금지)
      - `("ALL", [...])`: 시나리오/보고 알려진 아군 UAV 전체 (비어 있으면 거부)
      - `("PackageID", [...])`: GroupAssignment 수신으로 추적 중인 해당 그룹 멤버 (없으면 거부)
      - `("SystemID", [entity])`: 단일 엔티티
    """
    to = applicability.get("ApplicableToIDs") if isinstance(applicability, dict) and "ApplicableToIDs" in applicability else applicability
    if not isinstance(to, dict) or not to:
        raise ConversionError(f"{what}: missing ApplicableToIDs")
    if "NON" in to:
        return "NON", []
    if "ALL" in to:
        targets = ctx.entities.all_uavs() if ctx.entities is not None else []
        if not targets:
            raise ConversionError(f"{what}: ApplicableToIDs/ALL has no known friendly UAVs")
        return "ALL", targets
    if "PackageID" in to:
        pkg_id = ctx.ids.internal(to["PackageID"])
        members = ctx.entities.package_members(pkg_id) if (ctx.entities is not None and pkg_id) else None
        if not members:
            raise ConversionError(f"{what}: unknown package {pkg_id!r} (no tracked GroupAssignment)")
        return "PackageID", members
    if "SystemID" in to:
        entity = ctx.ids.internal(to["SystemID"])
        if not ENTITY_ID_RE.match(entity):
            raise ConversionError(f"{what}: SystemID {entity!r} does not name an entity")
        return "SystemID", [entity]
    raise ConversionError(f"{what}: unsupported ApplicableToIDs {sorted(to)}")


class Converter:
    proto: ClassVar[str] = ""       # 내부 메시지 전체 이름. 예: swarm.v1.NavigationReport
    bidirectional: ClassVar[bool] = False  # True면 외부→기체 수신과 기체→외부 송신 모두 허용 (예: MA_PlanModificationRequest)

    def to_uci(self, msg: Message, ctx: ConvContext) -> dict:  # pragma: no cover - 기본은 미지원
        raise NotImplementedError

    def from_uci(self, data: dict, ctx: ConvContext) -> tuple[Message, list[str]] | NoOp | None:
        return None

    @classmethod
    def supports_export(cls) -> bool:
        return cls.to_uci is not Converter.to_uci

    @classmethod
    def supports_import(cls) -> bool:
        return cls.from_uci is not Converter.from_uci


class AlsoConverter(Converter):
    """uci_also 대상 UCI 메시지 하나를 맡는 변환기 (DEC-072). 내보내기만 한다"""
    uci: ClassVar[str] = ""                 # 맡는 UCI 메시지명. 예: MA_PositionReport
    protos: ClassVar[tuple[str, ...]] = ()  # 받을 수 있는 내부 메시지. 비우면 제한 없음

    def accepts(self, full_name: str) -> bool:
        return not self.protos or full_name in self.protos


_BUILTIN: dict[str, type[Converter]] = {}
_BUILTIN_ALSO: dict[str, type[AlsoConverter]] = {}


def register(cls: type[Converter]) -> type[Converter]:
    if not cls.proto:
        raise ValueError(f"{cls.__name__}: proto is empty")
    _BUILTIN[cls.proto] = cls
    return cls


def register_also(cls: type[AlsoConverter]) -> type[AlsoConverter]:
    if not cls.uci:
        raise ValueError(f"{cls.__name__}: uci is empty")
    _BUILTIN_ALSO[cls.uci] = cls
    return cls


def _load_builtin() -> None:
    from . import c2, mp, ms, p2p, position, vi  # noqa: F401  내장 변환기 등록


def _entry_point_classes(include: bool) -> list[type]:
    return [ep.load() for ep in entry_points(group=ENTRY_POINT_GROUP)] if include else []


def load_converters(include_entry_points: bool = True) -> dict[str, Converter]:
    """내부 메시지 → uci_name 변환기 (전체 이름 → 인스턴스)"""
    _load_builtin()
    found: dict[str, type[Converter]] = dict(_BUILTIN)
    for cls in _entry_point_classes(include_entry_points):
        if not issubclass(cls, AlsoConverter):
            found[cls.proto] = cls
    return {name: cls() for name, cls in found.items()}


def load_also_converters(include_entry_points: bool = True) -> dict[str, AlsoConverter]:
    """uci_also 대상 변환기 (UCI 메시지명 → 인스턴스, DEC-072)"""
    _load_builtin()
    found: dict[str, type[AlsoConverter]] = dict(_BUILTIN_ALSO)
    for cls in _entry_point_classes(include_entry_points):
        if issubclass(cls, AlsoConverter):
            found[cls.uci] = cls
    return {uci: cls() for uci, cls in found.items()}


# ---- 단위·값 도우미 (UCI 각도는 라디안, 거리·고도 m, 속력 m/s) ----

def rad(deg: float) -> float:
    return math.radians(deg)


def lon_rad(deg: float) -> float:
    """AngleType 범위 [-π, π]로 감는다"""
    r = math.radians(deg)
    return math.atan2(math.sin(r), math.cos(r))


def finite(*values: float) -> None:
    for v in values:
        if not math.isfinite(v):
            raise ConversionError(f"non-finite value: {v}")


def point(lat_deg: float, lon_deg: float, alt_m: float, ts: str | None = None) -> dict:
    """Point4D_Type/Point3D_Type 계열 (MSL 고도)"""
    finite(lat_deg, lon_deg, alt_m)
    p = {"Latitude": rad(lat_deg), "Longitude": lon_rad(lon_deg), "Altitude": float(alt_m),
         "AltitudeReference": "MSL"}
    if ts is not None:
        p["Timestamp"] = ts
    return p


def label_ok(text: str) -> str:
    return text[:1024]

"""MA "coop_strike" (IMP-AGT-078, DEC-013, DEC-106, DEC-117, DEC-119): 협동 군집 동적 표적 할당·SEAD/타격 MA.

L1 포트(vi, c2, mp, ms, p2p, md)만 사용하며 결정론적으로 동작한다.
- 역할 자동 식별(탑재물 기반):
  - `camera` 보유: 정찰·탐지 및 P2P `TrackShare`로 COP 공유.
  - `jammer` 보유: 적 표적/위협 구역 근접 시 `JamTask`/`JammerCommand(enable=True)`로 SEAD 재밍 엄호.
  - 무장(`aam_short`/`agm_short`/`fpv`) 보유: P2P `PeerStatus` + `CopFusion` 기반 결정론적 분산 경매로
    중복 없이 미할당 적 표적을 분담해 `StrikeTask` 자율 생성(`EngagementCriteria`·`no_strike`·`require_approval` 준수).
- C2에서 명시적 `TaskCommand`가 내려오면 C2 명령을 우선 수행하고, 유휴 시 협동 임무로 복귀한다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from swarm.v1 import c2_pb2, entity_pb2, mp_pb2, p2p_pb2, vi_pb2
from swarm_api import AgentContext, MissionAutonomy, ParamDef, ParamLayer
from swarm_api.geo import ned_offset

from .common import (
    APPROVAL_PARAMS,
    LOST_LINK_PARAMS,
    PAYLOAD_TASK_PARAMS,
    SEARCH_AND_COP_PARAMS,
    TaskPilot,
    TrackSharer,
    engagement_reason,
    every,
    first_payload,
    peer_status,
)

_WEAPON_TYPES = ("aam_short", "agm_short", "fpv")
_COOP_PREFIX = "coop-strike:"
_ROLE_SEP = "|"


@dataclass
class _PeerInfo:
    entity_id: str
    lat: float
    lon: float
    alt: float
    weapons: frozenset[str]
    role: str
    claimed_target: str
    t_us: int


def _available_weapons(ctx: AgentContext) -> frozenset[str]:
    return frozenset(
        s.type for s in ctx.ports.ms.loadout().stores
        if s.type in _WEAPON_TYPES and s.count > 0
    )


def _encode_role_group(role: str, weapons: frozenset[str]) -> str:
    w = ",".join(sorted(weapons))
    return f"coop{_ROLE_SEP}{role}{_ROLE_SEP}{w}"


def _decode_role_group(group_id: str) -> tuple[str, frozenset[str]]:
    if not group_id.startswith(f"coop{_ROLE_SEP}"):
        return "", frozenset()
    parts = group_id.split(_ROLE_SEP, 2)
    role = parts[1] if len(parts) > 1 else ""
    w_str = parts[2] if len(parts) > 2 else ""
    weapons = frozenset(x for x in w_str.split(",") if x in _WEAPON_TYPES)
    return role, weapons


def _extract_claimed_target(task_id: str) -> str:
    if task_id.startswith(_COOP_PREFIX):
        return task_id[len(_COOP_PREFIX):]
    return ""


def _weapon_match_for_target(weapons: frozenset[str], target_kind: int) -> tuple[str, float] | None:
    """표적 종류에 맞는 최적 무장과 적합도 가중치(> 0)를 돌려준다. 적합한 무장이 없으면 None."""
    if not weapons:
        return None
    if target_kind == entity_pb2.ENTITY_KIND_AIR_TARGET:
        if "aam_short" in weapons:
            return "aam_short", 2.0
        return None
    if target_kind == entity_pb2.ENTITY_KIND_GROUND_TARGET:
        if "agm_short" in weapons:
            return "agm_short", 2.0
        if "fpv" in weapons:
            return "fpv", 1.8
        return None
    # 종류 미상: 보유 무장 중 우선순위로 선택
    for wt in ("agm_short", "fpv", "aam_short"):
        if wt in weapons:
            return wt, 1.0
    return None


def assign_targets_auction(
    strikers: list[tuple[str, float, float, frozenset[str]]],
    targets: list[tuple[str, float, float, int]],
    horizon_m: float = 15000.0,
) -> dict[str, tuple[str, str]]:
    """결정론적 분산 경매(distance / weapon_match 최소 비용 1:1 매칭).

    strikers: [(entity_id, lat, lon, weapons), ...]
    targets: [(target_id, lat, lon, kind), ...]
    반환: {entity_id: (target_id, weapon_type)}
    """
    candidates: list[tuple[float, str, str, str]] = []
    for eid, slat, slon, weapons in sorted(strikers, key=lambda x: x[0]):
        for tid, tlat, tlon, tkind in sorted(targets, key=lambda x: x[0]):
            matched = _weapon_match_for_target(weapons, tkind)
            if matched is None:
                continue
            wtype, weight = matched
            n, e = ned_offset(slat, slon, tlat, tlon)
            dist = math.hypot(float(n), float(e))
            if horizon_m > 0.0 and dist > horizon_m:
                continue
            cost = max(dist, 1.0) / weight
            candidates.append((cost, eid, tid, wtype))

    candidates.sort(key=lambda item: (round(item[0], 3), item[1], item[2]))
    assigned_strikers: set[str] = set()
    assigned_targets: set[str] = set()
    out: dict[str, tuple[str, str]] = {}
    for _, eid, tid, wtype in candidates:
        if eid in assigned_strikers or tid in assigned_targets:
            continue
        assigned_strikers.add(eid)
        assigned_targets.add(tid)
        out[eid] = (tid, wtype)
    return out


class CoopStrike(MissionAutonomy):
    PARAMS = (
        ParamDef("coop_enabled", True, ParamLayer.DECISION,
                 description="협동 군집 분산 경매·SEAD 자동 임무 활성화"),
        ParamDef("auction_horizon_m", 15000.0, ParamLayer.DECISION, "m", 500.0, 200000.0,
                 "분산 경매에 포함할 적 표적 최대 거리"),
        ParamDef("jam_standoff_m", 2500.0, ParamLayer.BEHAVIOR, "m", 100.0, 50000.0,
                 "SEAD 재밍기가 적 표적 근처에서 재밍을 전개할 선회 반경"),
        ParamDef("peer_broadcast_hz", 2.0, ParamLayer.BEHAVIOR, "Hz", 0.0, 50.0,
                 "협동 상태(PeerStatus) P2P 방송 주기"),
        ParamDef("peer_timeout_s", 5.0, ParamLayer.DECISION, "s", 0.5, 60.0,
                 "피어 상태 만료 모의 시간"),
        ParamDef("acceptance_m", 80.0, ParamLayer.DECISION, "m", 1.0, 100000.0,
                 "경유점 도달 판정 반경"),
        ParamDef("hold_radius_m", 300.0, ParamLayer.BEHAVIOR, "m", 1.0, 100000.0,
                 "기본 선회 반경"),
        ParamDef("speed_mps", 0.0, ParamLayer.BEHAVIOR, "m/s", 0.0, 500.0,
                 "작업 속력 미지정 시 속력, 0 = 현재 속력"),
        ParamDef("track_share_hz", 1.0, ParamLayer.BEHAVIOR, "Hz", 0.0, 50.0,
                 "자기 탐지를 TrackShare로 피어·GCS에 공유하는 주기(기본 1 Hz, 0 = 끔)"),
        *LOST_LINK_PARAMS,
        *APPROVAL_PARAMS,
        *PAYLOAD_TASK_PARAMS,
        *SEARCH_AND_COP_PARAMS,
    )

    def on_init(self, ctx: AgentContext) -> None:
        self.ctx = ctx
        self._load_params(ctx)
        self.pilot = TaskPilot(
            ctx,
            self.acceptance_m,
            self.hold_radius_m,
            self.speed_mps,
            payload_tasks=True,
        )
        self.tracks = TrackSharer(ctx)
        self.peers: dict[str, _PeerInfo] = {}
        self._attempted_targets: set[str] = set()
        self._last_role: str = ""

    def _load_params(self, ctx: AgentContext) -> None:
        p = ctx.params
        self.coop_enabled = bool(p.get("coop_enabled", True))
        self.auction_horizon_m = float(p.get("auction_horizon_m", 15000.0))
        self.jam_standoff_m = float(p.get("jam_standoff_m", 2500.0))
        self.peer_broadcast_hz = float(p.get("peer_broadcast_hz", 2.0))
        self.peer_timeout_s = float(p.get("peer_timeout_s", 5.0))
        self.acceptance_m = float(p.get("acceptance_m", 80.0))
        self.hold_radius_m = float(p.get("hold_radius_m", 300.0))
        self.speed_mps = float(p.get("speed_mps", 0.0)) or None

    def on_params(self, ctx: AgentContext, changed: dict) -> None:
        self._load_params(ctx)
        self.pilot.acceptance_m = self.acceptance_m
        self.pilot.hold_radius_m = self.hold_radius_m
        self.pilot.speed_mps = self.speed_mps

    def _detect_role(self) -> tuple[str, frozenset[str]]:
        weapons = _available_weapons(self.ctx)
        if weapons:
            return "striker", weapons
        if first_payload(self.ctx, "jammer"):
            return "jammer", weapons
        if first_payload(self.ctx, "camera"):
            return "scout", weapons
        return "support", weapons

    def _current_task_tag(self) -> str:
        tr = self.pilot.tracker
        if tr.current is not None:
            if tr.current.WhichOneof("task") == "strike" and tr.current.strike.target_id:
                return f"{_COOP_PREFIX}{tr.current.strike.target_id}"
            return tr.current.task_id
        if tr.awaiting is not None:
            _, t, _ = tr.awaiting
            if t.WhichOneof("task") == "strike" and t.strike.target_id:
                return f"{_COOP_PREFIX}{t.strike.target_id}"
            return t.task_id
        return ""

    def _ingest_peers(self, p2p_msgs: list, now_us: int) -> None:
        for m in p2p_msgs:
            if not isinstance(m, p2p_pb2.PeerStatus):
                continue
            src = m.header.source
            if not src or src == self.ctx.entity_id:
                continue
            role, weapons = _decode_role_group(m.group_id)
            pos = m.kinematics.position
            self.peers[src] = _PeerInfo(
                entity_id=src,
                lat=pos.lat_deg,
                lon=pos.lon_deg,
                alt=pos.alt_m,
                weapons=weapons,
                role=role,
                claimed_target=_extract_claimed_target(m.current_task_id),
                t_us=now_us,
            )
        exp_us = round(self.peer_timeout_s * 1e6)
        for pid in [k for k, info in self.peers.items() if now_us - info.t_us > exp_us]:
            del self.peers[pid]

    def _broadcast_peer(self, nav: vi_pb2.NavigationReport, role: str, weapons: frozenset[str]) -> None:
        if self.peer_broadcast_hz <= 0.0 or not every(self.ctx, self.peer_broadcast_hz):
            return
        ps = peer_status(nav, group_id=_encode_role_group(role, weapons), task_id=self._current_task_tag())
        self.ctx.ports.p2p.send(ps)

    def _eligible_hostiles(self) -> list:
        """COP 적 표적 중 금지 구역(no_strike)·무기 허용 구역(weapons_free)·비적대 기준을 위반하지 않는 표적만 반환."""
        tasker = self.pilot.tasker
        if tasker is None:
            return []
        crit = self.ctx.ports.mp.engagement_criteria()
        out = []
        for tr in tasker.cop.hostile_targets(crit):
            reason = engagement_reason(crit, tr.target_id, tr.side, tr.lat, tr.lon)
            if reason and reason != "side unknown":
                continue
            out.append(tr)
        return out

    def _coop_step(self, nav: vi_pb2.NavigationReport, role: str, weapons: frozenset[str]) -> None:
        tr = self.pilot.tracker
        if not self.coop_enabled or self.pilot.link.held:
            return
        if tr.current is not None or tr.awaiting is not None or tr.queue:
            return

        hostiles = self._eligible_hostiles()
        if not hostiles:
            return

        p = nav.kinematics.position
        if role == "striker":
            claimed_by_peers = {
                info.claimed_target for info in self.peers.values() if info.claimed_target
            }
            targets = [
                (t.target_id, t.lat, t.lon, t.kind)
                for t in hostiles
                if t.target_id not in claimed_by_peers and t.target_id not in self._attempted_targets
            ]
            if not targets:
                return
            strikers: list[tuple[str, float, float, frozenset[str]]] = [
                (self.ctx.entity_id, p.lat_deg, p.lon_deg, weapons)
            ]
            for info in self.peers.values():
                if info.role == "striker" and info.weapons and not info.claimed_target:
                    strikers.append((info.entity_id, info.lat, info.lon, info.weapons))
            assignment = assign_targets_auction(strikers, targets, horizon_m=self.auction_horizon_m)
            mine = assignment.get(self.ctx.entity_id)
            if mine is None:
                return
            tid, wtype = mine
            self._attempted_targets.add(tid)
            cmd = c2_pb2.TaskCommand(
                task_id=f"{_COOP_PREFIX}{tid}",
                assignees=[self.ctx.entity_id],
            )
            cmd.strike.target_id = tid
            cmd.strike.weapon_type = wtype
            tr.handle(cmd)
            self.ctx.ports.md.record("coop_assigned", f"{tid}:{wtype}")
            return

        if role == "jammer":
            # 가장 가까운 적 표적(동률 시 target_id 사전순)에 SEAD 재밍 전개
            best = min(
                hostiles,
                key=lambda t: (
                    round(math.hypot(*(float(x) for x in ned_offset(p.lat_deg, p.lon_deg, t.lat, t.lon))), 3),
                    t.target_id,
                ),
            )
            n, e = ned_offset(p.lat_deg, p.lon_deg, best.lat, best.lon)
            dist = math.hypot(float(n), float(e))
            if dist > self.auction_horizon_m:
                return
            radius = max(300.0, min(self.jam_standoff_m, dist))
            cmd = c2_pb2.TaskCommand(
                task_id=f"coop-jam-{best.target_id}",
                assignees=[self.ctx.entity_id],
            )
            cmd.jam.area.circle.center.lat_deg = best.lat
            cmd.jam.area.circle.center.lon_deg = best.lon
            cmd.jam.area.circle.center.alt_m = p.alt_m
            cmd.jam.area.circle.radius_m = radius
            cmd.jam.duration_s = 0.0
            tr.handle(cmd)
            self.ctx.ports.md.record("coop_jam", best.target_id)

    def on_step(self, ctx: AgentContext) -> None:
        now_us = round(ctx.sim_time_s * 1e6)
        p2p_msgs = list(ctx.ports.p2p.inbox())
        self._ingest_peers(p2p_msgs, now_us)

        self.pilot.step(p2p_msgs=p2p_msgs)
        if self.pilot.tasker is not None:
            self.tracks.step(self.pilot.tasker.detections)

        nav = ctx.ports.vi.nav()
        if nav is None:
            return

        role, weapons = self._detect_role()
        if role != self._last_role:
            self._last_role = role
            ctx.ports.md.record("coop_role", role)

        self._coop_step(nav, role, weapons)
        self._broadcast_peer(nav, role, weapons)

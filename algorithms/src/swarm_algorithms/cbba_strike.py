"""MA "cbba_strike" (IMP-AGT-084, DEC-013, DEC-014, DEC-106, DEC-117, DEC-119): CBBA 분산 다중 라운드 번들 경매 타격 MA.

근거 문헌:
    Choi, H.-L., Brunet, L., & How, J. P. (2009).
    "Consensus-Based Decentralized Auctions for Robust Task Allocation."
    IEEE Transactions on Robotics, 25(4), 912-926.
    DOI: 10.1109/TRO.2009.2022523

A-GRA L1 경계 준수 (DEC-013, DEC-104):
    - 오직 L1 포트(`vi`, `c2`, `mp`, `ms`, `p2p`, `md`)만 사용한다.
    - `P2P` `PeerAlgorithmMessage`(topic `"cbba_bid"`, EXT)로 `(y, z, s)` 입찰·합의 패킷을 교환한다.
    - `TrackShare`/`CopFusion`으로 표적을 공유·융합하고 `PayloadTasker`/`StrikeLauncher`로
      교전 기준(`no_strike`, `weapons_free`, `require_approval`)과 WEZ를 준수해 타격한다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from swarm.v1 import c2_pb2, entity_pb2, p2p_pb2, vi_pb2
from swarm_api import AgentContext, MissionAutonomy, ParamDef, ParamLayer
from swarm_api.geo import ned_offset

from .cbba_core import CbbaNodeState, CbbaTaskSpec
from .common import (
    APPROVAL_PARAMS,
    LOST_LINK_PARAMS,
    PAYLOAD_TASK_PARAMS,
    SEARCH_AND_COP_PARAMS,
    TaskPilot,
    TrackSharer,
    engagement_reason,
    every,
    peer_status,
)

CBBA_BID_TOPIC = "cbba_bid"
_CBBA_PREFIX = "cbba-strike:"
_WEAPON_TYPES = ("aam_short", "agm_short", "fpv")


@dataclass
class _PeerPos:
    lat: float
    lon: float
    group_id: str
    t_us: int


def _available_weapons(ctx: AgentContext) -> frozenset[str]:
    return frozenset(
        s.type for s in ctx.ports.ms.loadout().stores
        if s.type in _WEAPON_TYPES and s.count > 0
    )


def _roles_from_weapons(weapons: frozenset[str]) -> frozenset[str]:
    roles: set[str] = set()
    if "aam_short" in weapons:
        roles.add("air")
    if "agm_short" in weapons or "fpv" in weapons:
        roles.add("ground")
    return frozenset(roles)


def _required_role_for_target(kind: int) -> str:
    if kind == entity_pb2.ENTITY_KIND_AIR_TARGET:
        return "air"
    if kind == entity_pb2.ENTITY_KIND_GROUND_TARGET:
        return "ground"
    return ""


def _pick_weapon(weapons: frozenset[str], target_kind: int) -> str:
    if target_kind == entity_pb2.ENTITY_KIND_AIR_TARGET:
        return "aam_short" if "aam_short" in weapons else ""
    if target_kind == entity_pb2.ENTITY_KIND_GROUND_TARGET:
        if "agm_short" in weapons:
            return "agm_short"
        if "fpv" in weapons:
            return "fpv"
        return ""
    for wt in ("agm_short", "fpv", "aam_short"):
        if wt in weapons:
            return wt
    return ""


class CbbaStrike(MissionAutonomy):
    """CBBA 다중 라운드 분산 번들 경매 타격 MA 플러그인 (IMP-AGT-084)."""

    PARAMS = (
        ParamDef("max_bundle", 3, ParamLayer.DECISION, "", 1, 10,
                 "에이전트당 최대 번들 크기 L_t"),
        ParamDef("discount", 0.99, ParamLayer.DECISION, "", 0.5, 1.0,
                 "시간 할인 계수 lambda (0.5..1.0)"),
        ParamDef("cbba_hz", 2.0, ParamLayer.DECISION, "Hz", 0.1, 50.0,
                 "CBBA 번들 구성·합의 라운드 및 입찰 방송 주기"),
        ParamDef("comm_range_m", 0.0, ParamLayer.DECISION, "m", 0.0, 500000.0,
                 "CBBA 이웃 필터 통신 반경 (0 = 수신된 모든 P2P 이웃 수용)"),
        ParamDef("peer_hz", 1.0, ParamLayer.BEHAVIOR, "Hz", 0.0, 50.0,
                 "PeerStatus P2P 방송 주기"),
        ParamDef("track_share_hz", 1.0, ParamLayer.BEHAVIOR, "Hz", 0.0, 50.0,
                 "자기 탐지를 TrackShare로 피어·GCS에 공유하는 주기 (0 = 끔)"),
        ParamDef("group", "", ParamLayer.DECISION,
                 description="CBBA 경매 참여 그룹 ID (비어 있으면 모든 그룹 참여)"),
        ParamDef("settle_rounds", 3, ParamLayer.DECISION, "", 1, 20,
                 "합의 무변화 유지 라운드 수 (도달 시 경로 선두 표적 교전 착수)"),
        ParamDef("acceptance_m", 80.0, ParamLayer.DECISION, "m", 1.0, 100000.0,
                 "경유점 도달 판정 반경"),
        ParamDef("hold_radius_m", 300.0, ParamLayer.BEHAVIOR, "m", 1.0, 100000.0,
                 "기본 선회 반경"),
        ParamDef("speed_mps", 0.0, ParamLayer.BEHAVIOR, "m/s", 0.0, 500.0,
                 "작업 속력 미지정 시 속력 (0 = 현재 속력)"),
        *PAYLOAD_TASK_PARAMS,
        *LOST_LINK_PARAMS,
        *APPROVAL_PARAMS,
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
        self.cbba = CbbaNodeState(ctx.entity_id, max_bundle=self.max_bundle)
        self.peers: dict[str, _PeerPos] = {}
        self._bid_inbox: dict[str, tuple[dict[str, float], dict[str, str], dict[str, int]]] = {}
        self._stable_rounds: int = 0
        self._round_tick: int = 0
        self._completed_targets: set[str] = set()
        self._dispatched_targets: set[str] = set()

    def _load_params(self, ctx: AgentContext) -> None:
        p = ctx.params
        self.max_bundle = int(p.get("max_bundle", 3))
        self.discount = float(p.get("discount", 0.99))
        self.cbba_hz = float(p.get("cbba_hz", 2.0))
        self.comm_range_m = float(p.get("comm_range_m", 0.0))
        self.peer_hz = float(p.get("peer_hz", 1.0))
        self.track_share_hz = float(p.get("track_share_hz", 1.0))
        self.group = str(p.get("group", ""))
        self.settle_rounds = int(p.get("settle_rounds", 3))
        self.acceptance_m = float(p.get("acceptance_m", 80.0))
        self.hold_radius_m = float(p.get("hold_radius_m", 300.0))
        self.speed_mps = float(p.get("speed_mps", 0.0)) or None

    def on_params(self, ctx: AgentContext, changed: dict) -> None:
        self._load_params(ctx)
        self.cbba.max_bundle = self.max_bundle
        self.pilot.acceptance_m = self.acceptance_m
        self.pilot.hold_radius_m = self.hold_radius_m
        self.pilot.speed_mps = self.speed_mps

    def _peer_in_scope(self, sender_id: str, nav: vi_pb2.NavigationReport) -> bool:
        info = self.peers.get(sender_id)
        if self.group and info is not None and info.group_id and info.group_id != self.group:
            return False
        if self.comm_range_m > 0.0 and info is not None:
            p = nav.kinematics.position
            n, e = ned_offset(p.lat_deg, p.lon_deg, info.lat, info.lon)
            if math.hypot(float(n), float(e)) > self.comm_range_m:
                return False
        return True

    def _ingest_p2p(self, p2p_msgs: list, now_us: int) -> None:
        for m in p2p_msgs:
            if isinstance(m, p2p_pb2.PeerStatus):
                src = m.header.source
                if src and src != self.ctx.entity_id:
                    pos = m.kinematics.position
                    self.peers[src] = _PeerPos(pos.lat_deg, pos.lon_deg, m.group_id, now_us)
            elif isinstance(m, p2p_pb2.PeerAlgorithmMessage) and m.topic == CBBA_BID_TOPIC:
                parsed = CbbaNodeState.decode_bid_packet(m.payload)
                if parsed is None:
                    continue
                sender, y_k, z_k, s_k = parsed
                if sender and sender != self.ctx.entity_id:
                    self._bid_inbox[sender] = (y_k, z_k, s_k)

    def _eligible_hostiles(self) -> dict[str, object]:
        tasker = self.pilot.tasker
        if tasker is None:
            return {}
        crit = self.ctx.ports.mp.engagement_criteria()
        out: dict[str, object] = {}
        for tr in tasker.cop.hostile_targets(crit):
            if tr.target_id in self._completed_targets:
                continue
            reason = engagement_reason(crit, tr.target_id, tr.side, tr.lat, tr.lon)
            if reason and reason != "side unknown":
                continue
            out[tr.target_id] = tr
        return out

    def _build_task_specs(
        self,
        nav: vi_pb2.NavigationReport,
        hostiles: dict[str, object],
    ) -> dict[str, CbbaTaskSpec]:
        p = nav.kinematics.position
        specs: dict[str, CbbaTaskSpec] = {}
        for tid in sorted(hostiles):
            tr = hostiles[tid]
            dn, de = ned_offset(p.lat_deg, p.lon_deg, tr.lat, tr.lon)
            specs[tid] = CbbaTaskSpec(
                task_id=tid,
                pos_xy=(float(dn), float(de)),
                reward=100.0,
                discount=self.discount,
                required_role=_required_role_for_target(tr.kind),
            )
        return specs

    def _cbba_step(self, nav: vi_pb2.NavigationReport) -> None:
        if not every(self.ctx, self.cbba_hz):
            return
        self._round_tick += 1
        self.cbba.clock = self._round_tick

        hostiles = self._eligible_hostiles()
        specs = self._build_task_specs(nav, hostiles)
        changed = self.cbba.prune_tasks(set(specs.keys()))

        # Phase 2: 수신한 이웃 입찰 패킷을 sender_id 사전순으로 결정론적 병합
        if self._bid_inbox:
            for sender in sorted(self._bid_inbox):
                if not self._peer_in_scope(sender, nav):
                    continue
                y_k, z_k, s_k = self._bid_inbox[sender]
                if self.cbba.merge_neighbor(sender, y_k, z_k, s_k, self._round_tick):
                    changed = True
            self._bid_inbox.clear()
            if self.cbba.release_outbid():
                changed = True

        # Phase 1: 링크 정상 & 무장 보유 시 번들 구성
        weapons = _available_weapons(self.ctx)
        roles = _roles_from_weapons(weapons)
        if not self.pilot.link.held and weapons and specs:
            vel = nav.kinematics.velocity_ned_mps
            cur_spd = math.hypot(vel.x, vel.y)
            eff_speed = max(5.0, self.speed_mps or (cur_spd if cur_spd > 1.0 else 25.0))
            if self.cbba.build_bundle((0.0, 0.0), eff_speed, roles, specs):
                changed = True

        if changed or not self.cbba.path:
            self._stable_rounds = 0
        else:
            self._stable_rounds += 1

        # P2P 입찰 패킷 방송 (EXT PeerAlgorithmMessage)
        if specs or self.cbba.y:
            pkt = p2p_pb2.PeerAlgorithmMessage(
                topic=CBBA_BID_TOPIC,
                payload=self.cbba.encode_bid_packet(),
            )
            self.ctx.ports.p2p.send(pkt)

        # 합의 안정화 후 경로 선두 표적에 StrikeTask 자율 발령 (SearchArea 탐색 중 표적 확보 시 자동 전환)
        if self._stable_rounds >= self.settle_rounds and self.cbba.path and not self.pilot.link.held:
            tr = self.pilot.tracker
            idle_or_search = (tr.current is None) or (tr.current.WhichOneof("task") == "search_area")
            if idle_or_search and tr.awaiting is None and not tr.queue:
                for tid in self.cbba.path:
                    if tid in self._dispatched_targets or tid not in hostiles:
                        continue
                    wtype = _pick_weapon(weapons, hostiles[tid].kind)
                    if not wtype:
                        continue
                    self._dispatched_targets.add(tid)
                    cmd = c2_pb2.TaskCommand(
                        task_id=f"{_CBBA_PREFIX}{tid}",
                        assignees=[self.ctx.entity_id],
                    )
                    cmd.strike.target_id = tid
                    cmd.strike.weapon_type = wtype
                    tr.handle(cmd)
                    self.ctx.ports.md.record("cbba_assigned", f"{tid}:{wtype}")
                    break

    def on_step(self, ctx: AgentContext) -> None:
        now_us = round(ctx.sim_time_s * 1e6)
        p2p_msgs = list(ctx.ports.p2p.inbox())
        self._ingest_p2p(p2p_msgs, now_us)

        self.pilot.step(p2p_msgs=p2p_msgs)
        if self.pilot.tasker is not None:
            self.tracks.step(self.pilot.tasker.detections)

        nav = ctx.ports.vi.nav()
        if nav is None:
            return

        if self.peer_hz > 0.0 and every(ctx, self.peer_hz):
            cur_id = ""
            if self.pilot.tracker.current is not None:
                cur_id = self.pilot.tracker.current.task_id
            ctx.ports.p2p.send(peer_status(nav, group_id=self.group, task_id=cur_id))

        self._cbba_step(nav)

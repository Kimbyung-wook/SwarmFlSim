"""MA "bvr_aam_doctrine" (IMP-AGT-096, DEC-013, DEC-119): BVR/WVR 공대공 미사일 교전 교리 MA.

공개(Distribution A) 근거 문헌:
    1. Shaw, R. L. (1985). *Fighter Combat: Tactics and Maneuvering*. Naval Institute Press, Annapolis, MD.
       (BVR/WVR 에너지-기동성, DLZ/NEZ, F-Pole, Crank/Notch/Drag 교전 기하 원전)
    2. Dantas, J. P. A., Costa, A. N., Geraldo, D., Máximo, M. R. O. A., & Yoneyama, T. (2021).
       "Weapon Engagement Zone Maximum Launch Range Estimation Using a Deep Neural Network."
       arXiv:2111.04474 / Springer LNCS. DOI: 10.48550/arXiv.2111.04474
    3. Dantas, J. P. A., Costa, A. N., Geraldo, D., Máximo, M. R. O. A., & Yoneyama, T. (2021).
       "Engagement Decision Support for Beyond Visual Range Air Combat." arXiv:2111.03059.
    4. Dantas, J. P. A., Máximo, M. R. O. A., & Yoneyama, T. (2023).
       "Autonomous Agent for Beyond Visual Range Air Combat: A Deep Reinforcement Learning Approach."
       Proceedings of ACM SIGSIM-PADS 2023 / arXiv:2304.09669. DOI: 10.1145/3573900.3593631
    5. Choi, H.-L., Brunet, L., & How, J. P. (2009).
       "Consensus-Based Decentralized Auctions for Robust Task Allocation."
       IEEE Transactions on Robotics, 25(4), 912-926. DOI: 10.1109/TRO.2009.2022523

A-GRA L1 경계 준수 (DEC-013):
    - 오직 L1 포트(`vi`, `ms`, `p2p`, `mp`, `c2`, `md`)만 사용하며 `truth/**` 및 런타임 내부에 접근하지 않는다.
    - 6상태 BVR FSM:
      PATROL -> COMMIT_SORT -> LAUNCH -> CRANK -> SKATE_OR_DEFEND -> COMMIT_SORT (Recommit)
      및 근접·무장 소진·Banzai 진입 시 WVR_MERGE (`bfm_rule` + `aam_short`/`gun_20mm` 자동 핸드오버).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

from swarm.v1 import c2_pb2, common_pb2, entity_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_api import AgentContext, MissionAutonomy, ParamDef, ParamLayer
from swarm_api.geo import ned_offset_s, wrap_pi_s

from .bfm_wvr import BfmRuleMA
from .common import CommandIds, engagement_reason, every, first_payload, peer_status

_B, _D, _G = ParamLayer.BEHAVIOR, ParamLayer.DECISION, ParamLayer.GUIDANCE
_DEG2RAD = math.pi / 180.0
_RAD2DEG = 180.0 / math.pi

BVR_SORT_TOPIC = "bvr_sort"

# 6상태 BVR FSM (Shaw 1985; Dantas et al. 2021b, 2023)
STATE_PATROL = "PATROL"
STATE_COMMIT_SORT = "COMMIT_SORT"
STATE_LAUNCH = "LAUNCH"
STATE_CRANK = "CRANK"
STATE_SKATE_OR_DEFEND = "SKATE_OR_DEFEND"
STATE_WVR_MERGE = "WVR_MERGE"

_BVR_WEAPONS = ("aam_bvr", "aam_short")
_WVR_WEAPONS = ("aam_short", "gun_20mm")


@dataclass
class _Track:
    target_id: str
    lat_deg: float
    lon_deg: float
    alt_m: float
    vn: float
    ve: float
    vd: float
    side: int
    sim_time_us: int


@dataclass
class _PeerInfo:
    peer_id: str
    lat_deg: float
    lon_deg: float
    alt_m: float
    vn: float
    ve: float
    sim_time_us: int


@dataclass
class _SortClaim:
    peer_id: str
    target_id: str
    score: float
    sim_time_s: float


def _wez_range_m(samples) -> float:
    """MA_WEZ repeated WezRangeSample에서 정면(최소 |azimuth_rad|) 사거리 [m]를 추출한다."""
    if not samples:
        return 0.0
    best = min(samples, key=lambda s: abs(float(s.azimuth_rad)))
    return float(best.range_m)


def _bearing_rad(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, float]:
    """수평 거리 [m]와 방위각 [rad, 북=0 시계방향]을 반환한다."""
    dn, de = ned_offset_s(lat1, lon1, lat2, lon2)
    return math.hypot(dn, de), math.atan2(de, dn)


def _friendly_in_safety_cone(
    own_lat: float,
    own_lon: float,
    tgt_range_m: float,
    tgt_bearing_rad: float,
    peers: dict[str, _PeerInfo],
    cone_deg: float,
    now_us: int,
    stale_us: int = 5_000_000,
) -> bool:
    """아군 안전각(Friendly Safety Cone) 내 아군기 존재 여부 판정 (Shaw 1985 Ch.8)."""
    cone_rad = cone_deg * _DEG2RAD
    for p in peers.values():
        if now_us - p.sim_time_us > stale_us:
            continue
        p_rng, p_brg = _bearing_rad(own_lat, own_lon, p.lat_deg, p.lon_deg)
        if p_rng <= 1.0 or p_rng >= tgt_range_m + 500.0:
            continue
        if abs(wrap_pi_s(p_brg - tgt_bearing_rad)) <= cone_rad:
            return True
    return False


class _WvrCtxProxy:
    """BfmRuleMA 핸드오버 시 AgentContext에 sim_time_us 및 spec.side를 보강하는 경량 프록시."""

    def __init__(self, ctx: AgentContext) -> None:
        self._ctx = ctx
        existing_spec = getattr(ctx, "spec", None)
        if existing_spec is not None and getattr(existing_spec, "side", 0):
            self._spec = existing_spec
        else:
            eid = str(getattr(ctx, "entity_id", "")).lower()
            side = (
                entity_pb2.SIDE_BLUE
                if eid.startswith("blue")
                else (entity_pb2.SIDE_RED if eid.startswith("red") else entity_pb2.SIDE_UNSPECIFIED)
            )
            self._spec = type("_Spec", (), {"side": side})()

    @property
    def sim_time_us(self) -> int:
        v = getattr(self._ctx, "sim_time_us", None)
        return int(v) if v is not None else round(float(self._ctx.sim_time_s) * 1_000_000)

    @property
    def spec(self):
        return self._spec

    def __getattr__(self, name: str):
        return getattr(self._ctx, name)


class BvrAamDoctrine(MissionAutonomy):
    """6상태 BVR/WVR AAM 교전 교리 MA 플러그인 (IMP-AGT-096).

    근거: Shaw (1985), Dantas et al. (2021a/2021b/2023), Choi et al. (2009 CBBA).
    """

    PARAMS = (
        ParamDef("doctrine", "skate", _D, description="BVR 교리 모드 (skate: A-Pole/MAR 이탈 재진입 | banzai: WVR 지속 압박)",
                 choices=("skate", "banzai")),
        ParamDef("launch_zone", "optimal", _D, description="DLZ 발사 기준 (optimal: R_opt | nez: R_tr)",
                 choices=("optimal", "nez")),
        ParamDef("patrol_heading_deg", 0.0, _B, "deg", -180.0, 360.0, "CAP 초계 기본 침로"),
        ParamDef("patrol_alt_m", 6000.0, _B, "m", 300.0, 20000.0, "CAP 초계 고도"),
        ParamDef("patrol_speed_mps", 240.0, _B, "m/s", 80.0, 600.0, "CAP 초계 속도"),
        ParamDef("cap_radius_m", 4000.0, _B, "m", 500.0, 50000.0, "CAP Racetrack 선회 반경"),
        ParamDef("cap_leg_m", 8000.0, _B, "m", 500.0, 100000.0, "CAP Racetrack 직선 구간 길이"),
        ParamDef("r_opt_fallback_m", 32000.0, _D, "m", 1000.0, 150000.0, "WEZ 미수신 시 BVR R_opt 폴백 거리"),
        ParamDef("r_tr_fallback_m", 18000.0, _D, "m", 500.0, 100000.0, "WEZ 미수신 시 BVR R_tr(NEZ) 폴백 거리"),
        ParamDef("r_min_fallback_m", 1800.0, _D, "m", 200.0, 20000.0, "WEZ 미수신 시 최소 발사 거리 R_min"),
        ParamDef("mar_m", 14000.0, _D, "m", 1000.0, 80000.0, "Minimum Abort Range (MAR) — 이내 진입 시 방어 이탈"),
        ParamDef("recommit_range_m", 24000.0, _D, "m", 2000.0, 120000.0, "Drag/Pump 이탈 후 재진입(Recommit) 거리"),
        ParamDef("wvr_merge_range_m", 4500.0, _D, "m", 500.0, 20000.0, "WVR BFM 핸드오버 전환 거리"),
        ParamDef("crank_angle_deg", 60.0, _G, "deg", 30.0, 70.0, "Crank 편각(±50~70°, F-Pole 극대화·짐벌 유지)"),
        ParamDef("crank_speed_mps", 260.0, _G, "m/s", 100.0, 600.0, "Crank 기동 속도"),
        ParamDef("t_active_s", 8.0, _D, "s", 0.5, 60.0, "미사일 능동 전환(A-Pole/Pitbull) 잔여 비행시간 기준"),
        ParamDef("crank_max_s", 22.0, _D, "s", 2.0, 120.0, "StrikeActivity 미수신 시 Crank 최대 유지 시간"),
        ParamDef("notch_duration_s", 4.0, _G, "s", 0.5, 30.0, "방어 1단계 90° Notch(Beaming) 유지 시간"),
        ParamDef("defend_duration_s", 12.0, _G, "s", 2.0, 60.0, "방어 2단계 180° Drag/Pump 최대 유지 시간"),
        ParamDef("drag_speed_mps", 310.0, _G, "m/s", 120.0, 650.0, "Drag/Pump 최대 이탈 속도"),
        ParamDef("drag_alt_m", 2200.0, _G, "m", 400.0, 15000.0, "Drag/Pump 하강 목표 고도 (고밀도 공기 항력 활용)"),
        ParamDef("friendly_cone_deg", 12.0, _D, "deg", 1.0, 45.0, "발사 시 아군 안전각 반각"),
        ParamDef("shot_cooldown_s", 5.0, _D, "s", 0.5, 60.0, "연속 발사 최소 간격"),
        ParamDef("peer_hz", 2.0, _B, "Hz", 0.2, 20.0, "P2P PeerStatus / Target Sorting 교환 주기"),
        ParamDef("group", "bvr", _D, description="편대 P2P 그룹 ID"),
        ParamDef("preferred_circle", "two_circle", _D, description="WVR_MERGE 전환 시 bfm_rule 선회 성향",
                 choices=("two_circle", "one_circle", "vertical")),
    )

    def on_init(self, ctx: AgentContext) -> None:
        self.ctx = ctx
        self._load_params(ctx)
        self.ids = CommandIds()
        self.sensor_id = first_payload(ctx, "camera") or first_payload(ctx, "radar")
        self.state: str = STATE_PATROL
        self.assigned_target: str = ""
        self.tracks: dict[str, _Track] = {}
        self.peers: dict[str, _PeerInfo] = {}
        self.sort_claims: dict[str, _SortClaim] = {}
        self.wez_by_payload: dict[str, ms_pb2.WeaponEngagementZone] = {}

        # 발사·Crank·방어 상태 변수
        self._last_shot_s: float = -1e9
        self._crank_start_s: float = -1e9
        self._crank_side: float = 1.0
        self._active_weapon_entity: str = ""
        self._active_tti_s: float | None = None
        self._launch_range_m: float = 0.0
        self.last_f_pole_m: float = 0.0
        self._defend_start_s: float = -1e9
        self._defend_bearing_rad: float = 0.0
        self._cap_sent: bool = False
        self._sensor_on: bool = False

        # WVR_MERGE 핸드오버용 내장 BFM 규칙 MA (Shaw 1985)
        self._wvr_ma = BfmRuleMA()
        self._wvr_inited = False

    def _load_params(self, ctx: AgentContext) -> None:
        p = ctx.params
        self.doctrine = str(p.get("doctrine", "skate"))
        self.launch_zone = str(p.get("launch_zone", "optimal"))
        self.patrol_heading_deg = float(p.get("patrol_heading_deg", 0.0))
        self.patrol_alt_m = float(p.get("patrol_alt_m", 6000.0))
        self.patrol_speed_mps = float(p.get("patrol_speed_mps", 240.0))
        self.cap_radius_m = float(p.get("cap_radius_m", 4000.0))
        self.cap_leg_m = float(p.get("cap_leg_m", 8000.0))
        self.r_opt_fallback_m = float(p.get("r_opt_fallback_m", 32000.0))
        self.r_tr_fallback_m = float(p.get("r_tr_fallback_m", 18000.0))
        self.r_min_fallback_m = float(p.get("r_min_fallback_m", 1800.0))
        self.mar_m = float(p.get("mar_m", 14000.0))
        self.recommit_range_m = float(p.get("recommit_range_m", 24000.0))
        self.wvr_merge_range_m = float(p.get("wvr_merge_range_m", 4500.0))
        self.crank_angle_deg = float(p.get("crank_angle_deg", 60.0))
        self.crank_speed_mps = float(p.get("crank_speed_mps", 260.0))
        self.t_active_s = float(p.get("t_active_s", 8.0))
        self.crank_max_s = float(p.get("crank_max_s", 22.0))
        self.notch_duration_s = float(p.get("notch_duration_s", 4.0))
        self.defend_duration_s = float(p.get("defend_duration_s", 12.0))
        self.drag_speed_mps = float(p.get("drag_speed_mps", 310.0))
        self.drag_alt_m = float(p.get("drag_alt_m", 2200.0))
        self.friendly_cone_deg = float(p.get("friendly_cone_deg", 12.0))
        self.shot_cooldown_s = float(p.get("shot_cooldown_s", 5.0))
        self.peer_hz = float(p.get("peer_hz", 2.0))
        self.group = str(p.get("group", "bvr"))

    def on_params(self, ctx: AgentContext, changed: dict) -> None:
        self._load_params(ctx)

    # ---- L1 입력 수집 ----

    def _ingest_inputs(self, ctx: AgentContext, nav: vi_pb2.NavigationReport) -> None:
        now_us = round(ctx.sim_time_s * 1e6)
        # 1) 자체 탐지
        for d in ctx.ports.ms.detections():
            if not d.target_id or d.target_id == ctx.entity_id:
                continue
            if d.side == entity_pb2.SIDE_BLUE and ctx.entity_id.startswith("blue"):
                continue
            if d.side == entity_pb2.SIDE_RED and ctx.entity_id.startswith("red"):
                continue
            self.tracks[d.target_id] = _Track(
                target_id=d.target_id,
                lat_deg=d.position.lat_deg,
                lon_deg=d.position.lon_deg,
                alt_m=d.position.alt_m,
                vn=d.velocity_ned_mps.x,
                ve=d.velocity_ned_mps.y,
                vd=d.velocity_ned_mps.z,
                side=int(d.side),
                sim_time_us=d.header.sim_time_us or now_us,
            )

        # 2) MS 활동: WeaponEngagementZone (MA_WEZ, DEC-119) & StrikeActivity (A-Pole/F-Pole)
        for act in ctx.ports.ms.activities():
            if isinstance(act, ms_pb2.WeaponEngagementZone) and act.payload_id:
                self.wez_by_payload[act.payload_id] = act
            elif isinstance(act, ms_pb2.StrikeActivity):
                if act.state == ms_pb2.STRIKE_STATE_LAUNCHED:
                    self._active_weapon_entity = act.weapon_entity or self._active_weapon_entity
                    if act.time_to_impact_s > 0.0:
                        self._active_tti_s = float(act.time_to_impact_s)
                elif act.state == ms_pb2.STRIKE_STATE_IMPACT:
                    # F-Pole 실측: 아군 미사일 명중 시점의 발사기-표적 거리 (Shaw 1985)
                    tgt = self.tracks.get(self.assigned_target)
                    if tgt is not None:
                        fp, _ = _bearing_rad(
                            nav.kinematics.position.lat_deg,
                            nav.kinematics.position.lon_deg,
                            tgt.lat_deg,
                            tgt.lon_deg,
                        )
                        self.last_f_pole_m = fp
                        ctx.ports.md.record("f_pole_m", fp)
                    self._active_tti_s = 0.0
                    self._active_weapon_entity = ""
                elif act.state in (ms_pb2.STRIKE_STATE_MISSED, ms_pb2.STRIKE_STATE_REJECTED):
                    self._active_tti_s = None
                    self._active_weapon_entity = ""

        # 3) P2P 수신: PeerStatus, TrackShare, bvr_sort (Target Sorting)
        for m in ctx.ports.p2p.inbox():
            if isinstance(m, p2p_pb2.PeerStatus):
                src = m.header.source
                if src and src != ctx.entity_id:
                    k = m.kinematics
                    self.peers[src] = _PeerInfo(
                        peer_id=src,
                        lat_deg=k.position.lat_deg,
                        lon_deg=k.position.lon_deg,
                        alt_m=k.position.alt_m,
                        vn=k.velocity_ned_mps.x,
                        ve=k.velocity_ned_mps.y,
                        sim_time_us=m.header.sim_time_us or now_us,
                    )
            elif isinstance(m, p2p_pb2.TrackShare):
                tid = m.target_id or m.track_id
                if not tid or tid == ctx.entity_id or tid in self.peers:
                    continue
                prev = self.tracks.get(tid)
                ts = m.header.sim_time_us or now_us
                if prev is None or ts >= prev.sim_time_us:
                    self.tracks[tid] = _Track(
                        target_id=tid,
                        lat_deg=m.position.lat_deg,
                        lon_deg=m.position.lon_deg,
                        alt_m=m.position.alt_m,
                        vn=m.velocity_ned_mps.x,
                        ve=m.velocity_ned_mps.y,
                        vd=m.velocity_ned_mps.z,
                        side=entity_pb2.SIDE_RED if ctx.entity_id.startswith("blue") else entity_pb2.SIDE_BLUE,
                        sim_time_us=ts,
                    )
            elif isinstance(m, p2p_pb2.PeerAlgorithmMessage) and m.topic == BVR_SORT_TOPIC:
                src = m.header.source
                if not src or src == ctx.entity_id:
                    continue
                try:
                    data = json.loads(m.payload.decode("utf-8"))
                    self.sort_claims[src] = _SortClaim(
                        peer_id=src,
                        target_id=str(data.get("target_id", "")),
                        score=float(data.get("score", 0.0)),
                        sim_time_s=float(data.get("t_s", ctx.sim_time_s)),
                    )
                except (ValueError, UnicodeDecodeError):
                    pass

        # 오래된 트랙 제거 (15초 초과)
        stale = [k for k, tr in self.tracks.items() if now_us - tr.sim_time_us > 15_000_000]
        for k in stale:
            self.tracks.pop(k, None)

    # ---- 무장 & DLZ/WEZ 조회 ----

    def _pick_bvr_station(self, ctx: AgentContext) -> tuple[str, str]:
        """잔량이 있는 BVR AAM 스테이션(`aam_bvr` 우선, 폴백 `aam_short`)을 반환한다."""
        stores = sorted((s for s in ctx.ports.ms.loadout().stores if s.count > 0), key=lambda s: s.id)
        for wt in _BVR_WEAPONS:
            for s in stores:
                if s.type == wt:
                    return s.id, s.type
        return "", ""

    def _dlz_bounds(self, payload_id: str, wtype: str) -> tuple[float, float, float]:
        """(R_min, R_tr, R_opt)를 동적 MA_WEZ(DEC-119) 우선, 미수신 시 공개 일반값 폴백으로 반환한다.

        근거: Dantas et al. (2021a arXiv:2111.04474), Shaw (1985).
        """
        wez = self.wez_by_payload.get(payload_id)
        r_aero = _wez_range_m(wez.range_max_aero) if wez is not None else 0.0
        if wez is not None and r_aero > 0.0:
            r_min_w = _wez_range_m(wez.range_minimum)
            r_tr_w = _wez_range_m(wez.range_turn_and_run)
            r_opt_w = _wez_range_m(wez.range_optimal)
            r_min = r_min_w if r_min_w > 0.0 else self.r_min_fallback_m
            r_tr = r_tr_w if r_tr_w > 0.0 else 0.55 * r_aero
            r_opt = r_opt_w if r_opt_w > 0.0 else 0.78 * r_aero
            return r_min, r_tr, r_opt
        if wtype == "aam_short":
            return 600.0, 5000.0, 8000.0
        return self.r_min_fallback_m, self.r_tr_fallback_m, self.r_opt_fallback_m

    # ---- 분산 Target Sorting (CBBA 유사 중복 배제, Choi et al. 2009) ----

    def _sort_target(self, ctx: AgentContext, nav: vi_pb2.NavigationReport) -> _Track | None:
        """P2P 클레임 기반 분산 Target Sorting: 아군이 이미 선점한 표적을 피하고 최근접 미할당 표적을 배정한다.

        근거: Shaw (1985) Target Sorting; Choi, Brunet, & How (2009) IEEE Trans. Robotics (CBBA).
        """
        if not self.tracks:
            return None
        own_lat = nav.kinematics.position.lat_deg
        own_lon = nav.kinematics.position.lon_deg

        # 후보 표적별 내 점수 (가까울수록 높은 점수: 1 / (1 + R_km))
        scored: list[tuple[float, str, _Track]] = []
        for tid, tr in sorted(self.tracks.items()):
            rng, _ = _bearing_rad(own_lat, own_lon, tr.lat_deg, tr.lon_deg)
            score = 1.0 / (1.0 + rng * 1e-3)
            scored.append((score, tid, tr))
        scored.sort(key=lambda x: (-x[0], x[1]))

        # 타 아군이 더 높은 점수(동점 시 사전순 앞선 ID)로 선점한 표적 제외
        claimed_by_better: set[str] = set()
        for cl in self.sort_claims.values():
            if ctx.sim_time_s - cl.sim_time_s > 6.0 or not cl.target_id:
                continue
            my_score = next((sc for sc, tid, _ in scored if tid == cl.target_id), -1.0)
            if cl.score > my_score + 1e-6 or (abs(cl.score - my_score) <= 1e-6 and cl.peer_id < ctx.entity_id):
                claimed_by_better.add(cl.target_id)

        for _, tid, tr in scored:
            if tid not in claimed_by_better:
                return tr
        # 모든 표적이 이미 배정된 경우(수적 우위) 최근접 표적 협동 지원
        return scored[0][2]

    # ---- 비행 명령 헬퍼 ----

    def _cmd_hsa(self, ctx: AgentContext, heading_rad: float, speed_mps: float, alt_m: float) -> None:
        cmd = vi_pb2.FlightCommand(command_id=self.ids.current(f"{ctx.entity_id}-bvr-hsa"))
        cmd.hsa.heading_deg = (heading_rad * _RAD2DEG) % 360.0
        cmd.hsa.speed_mps = max(90.0, speed_mps)
        cmd.hsa.altitude_m = max(400.0, alt_m)
        ctx.ports.vi.command(cmd)

    def _set_state(self, ctx: AgentContext, new_state: str) -> None:
        if new_state != self.state:
            self.state = new_state
            ctx.ports.md.record("bvr_state", new_state)

    # ---- 메인 틱 ----

    def on_step(self, ctx: AgentContext) -> None:
        nav = ctx.ports.vi.nav()
        if nav is None:
            return

        # ── 상태 6: WVR_MERGE (bfm_rule + aam_short / gun_20mm 자동 핸드오버) ──
        # _ingest_inputs()가 ms.detections()를 선소진하지 않도록 최우선 분기한다.
        if self.state == STATE_WVR_MERGE:
            wctx = _WvrCtxProxy(ctx)
            if not self._wvr_inited:
                self._wvr_ma.on_init(wctx)
                self._wvr_inited = True
            self._wvr_ma.on_step(wctx, float(getattr(ctx, "dt_s", 0.02)))
            return

        self._ingest_inputs(ctx, nav)

        # 센서 상시 탐색 가동
        if self.sensor_id and not self._sensor_on:
            ctx.ports.ms.command(ms_pb2.SensorCommand(payload_id=self.sensor_id, enable=True))
            self._sensor_on = True

        own_lat = nav.kinematics.position.lat_deg
        own_lon = nav.kinematics.position.lon_deg
        own_alt = nav.kinematics.position.alt_m
        now_s = ctx.sim_time_s
        now_us = round(now_s * 1e6)

        # P2P 상태 및 Target Sorting 클레임 주기 방송
        if every(ctx, self.peer_hz):
            ctx.ports.p2p.send(peer_status(nav, self.group, self.assigned_target))
            if self.assigned_target and self.assigned_target in self.tracks:
                tr = self.tracks[self.assigned_target]
                rng, _ = _bearing_rad(own_lat, own_lon, tr.lat_deg, tr.lon_deg)
                payload = json.dumps({
                    "target_id": self.assigned_target,
                    "score": round(1.0 / (1.0 + rng * 1e-3), 6),
                    "t_s": round(now_s, 3),
                }).encode("utf-8")
                ctx.ports.p2p.send(p2p_pb2.PeerAlgorithmMessage(topic=BVR_SORT_TOPIC, payload=payload))

        station_id, wtype = self._pick_bvr_station(ctx)

        # ── 상태 5: SKATE_OR_DEFEND (Notch ±90° -> Drag/Pump 180° -> Recommit) ──
        if self.state == STATE_SKATE_OR_DEFEND:
            elapsed = now_s - self._defend_start_s
            tgt = self.tracks.get(self.assigned_target) or self._sort_target(ctx, nav)
            cur_rng = self.recommit_range_m + 1.0
            if tgt is not None:
                cur_rng, brg = _bearing_rad(own_lat, own_lon, tgt.lat_deg, tgt.lon_deg)
                self._defend_bearing_rad = brg
            # 위협 해소(재진입 거리 확보 또는 방어 기동 시간 완료) -> COMMIT_SORT 복귀
            if elapsed >= self.defend_duration_s or (elapsed >= self.notch_duration_s and cur_rng >= self.recommit_range_m):
                self._set_state(ctx, STATE_COMMIT_SORT if self.tracks else STATE_PATROL)
            elif elapsed < self.notch_duration_s:
                # 1단계: 90° Notch / Beaming (도플러 상대속도 0 교란, Shaw 1985)
                notch_hdg = wrap_pi_s(self._defend_bearing_rad + self._crank_side * (0.5 * math.pi))
                self._cmd_hsa(ctx, notch_hdg, self.drag_speed_mps, max(self.drag_alt_m, own_alt - 400.0))
                return
            else:
                # 2단계: 180° Drag / Pump (저고도 고밀도 항력 에너지 소모 유도, Shaw 1985)
                drag_hdg = wrap_pi_s(self._defend_bearing_rad + math.pi)
                self._cmd_hsa(ctx, drag_hdg, self.drag_speed_mps, self.drag_alt_m)
                return

        # ── 상태 4: CRANK (발사 직후 ±60° 오프셋 선회, F-Pole 극대화·짐벌 유지) ──
        if self.state == STATE_CRANK:
            tgt = self.tracks.get(self.assigned_target)
            crank_elapsed = now_s - self._crank_start_s
            if tgt is None:
                self._set_state(ctx, STATE_COMMIT_SORT if self.tracks else STATE_PATROL)
                return
            rng, brg = _bearing_rad(own_lat, own_lon, tgt.lat_deg, tgt.lon_deg)
            a_pole_reached = (
                (self._active_tti_s is not None and self._active_tti_s <= self.t_active_s)
                or crank_elapsed >= self.crank_max_s
            )
            # MAR 침범 -> 즉시 방어 이탈 (Skate) 또는 WVR 압박 (Banzai)
            if rng <= self.mar_m:
                if self.doctrine == "banzai" or rng <= self.wvr_merge_range_m:
                    self._set_state(ctx, STATE_WVR_MERGE)
                    return
                self._defend_start_s = now_s
                self._defend_bearing_rad = brg
                self._set_state(ctx, STATE_SKATE_OR_DEFEND)
                return
            if a_pole_reached:
                # A-Pole 도달: F-Pole 기록 후 Skate 이탈 또는 Banzai 압박 (Dantas et al. 2021b, 2023)
                if self.last_f_pole_m <= 0.0:
                    self.last_f_pole_m = rng
                    ctx.ports.md.record("f_pole_m", rng)
                if self.doctrine == "banzai":
                    self._set_state(ctx, STATE_WVR_MERGE if rng <= self.wvr_merge_range_m else STATE_COMMIT_SORT)
                else:
                    self._defend_start_s = now_s
                    self._defend_bearing_rad = brg
                    self._set_state(ctx, STATE_SKATE_OR_DEFEND)
                return
            # Crank 유지: 표적 방위 ±crank_angle_deg 오프셋 선회 (짐벌 한계 내 중간유도 유지)
            crank_hdg = wrap_pi_s(brg + self._crank_side * (self.crank_angle_deg * _DEG2RAD))
            self._cmd_hsa(ctx, crank_hdg, self.crank_speed_mps, max(self.patrol_alt_m, own_alt))
            return

        # ── 상태 1: PATROL (CAP Racetrack 선회 + 탐색) ──
        target = self._sort_target(ctx, nav)
        if target is None:
            self._set_state(ctx, STATE_PATROL)
            if not self._cap_sent:
                self.ids.end()
                cmd = vi_pb2.FlightCommand(command_id=self.ids.new(f"{ctx.entity_id}-bvr-cap"))
                rt = cmd.curve.racetrack
                rt.center.CopyFrom(nav.kinematics.position)
                rt.center.alt_m = self.patrol_alt_m
                rt.radius_m = self.cap_radius_m
                rt.leg_length_m = self.cap_leg_m
                rt.axis_heading_deg = self.patrol_heading_deg
                rt.direction = vi_pb2.TURN_DIRECTION_CW
                rt.speed_mps = self.patrol_speed_mps
                ctx.ports.vi.command(cmd)
                self._cap_sent = True
            return

        self._cap_sent = False
        self.assigned_target = target.target_id
        ctx.ports.md.record("bvr_target", self.assigned_target)
        rng, brg = _bearing_rad(own_lat, own_lon, target.lat_deg, target.lon_deg)

        # BVR AAM 소진 또는 근접 WVR 거리 진입 -> WVR_MERGE 핸드오버
        if not station_id or rng <= self.wvr_merge_range_m:
            self._set_state(ctx, STATE_WVR_MERGE)
            wctx = _WvrCtxProxy(ctx)
            if not self._wvr_inited:
                self._wvr_ma.on_init(wctx)
                self._wvr_inited = True
            self._wvr_ma.on_step(wctx, float(getattr(ctx, "dt_s", 0.02)))
            return

        r_min, r_tr, r_opt = self._dlz_bounds(station_id, wtype)
        r_launch = r_tr if self.launch_zone == "nez" else r_opt

        # ── 상태 2: COMMIT_SORT (표적 접근 및 DLZ 진입 대기) ──
        if self.state == STATE_PATROL:
            self._set_state(ctx, STATE_COMMIT_SORT)

        # MAR 안쪽이고 발사 쿨다운 중이면 Skate 방어 이탈
        if rng <= self.mar_m and (now_s - self._last_shot_s) < self.shot_cooldown_s and self.doctrine == "skate":
            self._defend_start_s = now_s
            self._defend_bearing_rad = brg
            self._set_state(ctx, STATE_SKATE_OR_DEFEND)
            return

        # ── 상태 3: LAUNCH (DLZ + ROE + 아군 안전각 충족 시 발사 -> CRANK) ──
        if r_min <= rng <= r_launch and (now_s - self._last_shot_s) >= self.shot_cooldown_s:
            roe_block = engagement_reason(
                ctx.ports.mp.engagement_criteria(),
                target.target_id,
                target.side if target.side else None,
                target.lat_deg,
                target.lon_deg,
            )
            friendly_block = _friendly_in_safety_cone(
                own_lat, own_lon, rng, brg, self.peers, self.friendly_cone_deg, now_us
            )
            if not roe_block and not friendly_block:
                self._set_state(ctx, STATE_LAUNCH)
                ctx.ports.ms.command(
                    ms_pb2.StrikeCommand(
                        payload_id=station_id,
                        target_id=target.target_id,
                        aim_point=common_pb2.Geodetic(
                            lat_deg=target.lat_deg,
                            lon_deg=target.lon_deg,
                            alt_m=target.alt_m,
                        ),
                    )
                )
                self._last_shot_s = now_s
                self._crank_start_s = now_s
                self._launch_range_m = rng
                self._active_tti_s = None
                # 편대원 위치 반대 방향으로 Crank 방향 선택(양익 Bracket 형성)
                self._crank_side = 1.0 if (sum(ord(c) for c in ctx.entity_id) % 2 == 0) else -1.0
                self._set_state(ctx, STATE_CRANK)
                crank_hdg = wrap_pi_s(brg + self._crank_side * (self.crank_angle_deg * _DEG2RAD))
                self._cmd_hsa(ctx, crank_hdg, self.crank_speed_mps, max(self.patrol_alt_m, own_alt))
                return

        # COMMIT_SORT 접근 기동 (표적 정면 요격 침로)
        self._set_state(ctx, STATE_COMMIT_SORT)
        self._cmd_hsa(ctx, brg, self.patrol_speed_mps, max(self.patrol_alt_m, target.alt_m))

"""MA "fpv_swarm_doctrine" (IMP-AGT-097, DEC-013, DEC-075, DEC-138): Hunter-Killer·모기 투하·다방위 TOT 포화 공격 MA.

공개(Distribution A) 근거 문헌:
    1. Jeon, I.-S., Lee, J.-I., & Tahk, M.-J. (2006).
       "Impact-Time-Control Guidance Law for Anti-Ship Missiles."
       IEEE Transactions on Control Systems Technology, 14(2), 260-266. DOI: 10.1109/TCST.2005.863655
    2. Jeon, I.-S., Lee, J.-I., & Tahk, M.-J. (2010).
       "Homing Guidance Law for Cooperative Attack of Multiple Missiles."
       AIAA Journal of Guidance, Control, and Dynamics, 33(1), 275-280. DOI: 10.2514/1.40136
    3. Choi, H.-L., Brunet, L., & How, J. P. (2009).
       "Consensus-Based Decentralized Auctions for Robust Task Allocation."
       IEEE Transactions on Robotics, 25(4), 912-926. DOI: 10.1109/TRO.2009.2022523
    4. AIAA Infotech@Aerospace (2005).
       "Multiple UAV Dynamic Task Allocation Using Mixed Integer Linear Programming in a SEAD Mission."
       DOI: 10.2514/6.2005-7164
    5. IEEE Transactions on Aerospace and Electronic Systems (2023).
       "A Deadlock-Free Hybrid Estimation of Distribution Algorithm for Cooperative Multi-UAV Task Assignment
       With Temporally Coupled Constraints." DOI: 10.1109/TAES.2023.3262334

A-GRA L1 경계 준수 (DEC-013):
    - 오직 L1 포트(`vi`, `ms`, `p2p`, `mp`, `c2`, `md`)만 사용하며 `truth/**` 및 런타임 내부에 접근하지 않는다.
    - 4개 역할(`role`: `hunter` | `mothership` | `killer_fpv` | `decoy`):
      * hunter: 고고도 탐색, EO/IR 탐지 -> P2P TrackShare 공유 + 최초 교전 시 MA_ApprovalRequest 인간 승인 게이트(DEC-075)
      * mothership: 표적 외곽 Stand-off(4~8 km) 선회, 승인된 표적에 stowed FPV(DEC-138) 순차 투하 + 멀티홉 P2P(IMP-LNK-036) 중계 유지
      * killer_fpv: P2P로 t_go 교환 -> 합의 도달 시각 t_TOT = max_j t_go_j + margin 산출, 방위각 섹터 IP 경유 + ITCG 속도/경로곡률 보정으로 동시 도달
      * decoy: 선행 정면 경로 비행 + 재밍(JammerCommand)으로 방공 시선 유인
    - ROE/안전 불변식: EngagementCriteria의 no_strike 구역 또는 미승인 표적에 대해 투하·돌입 즉시 억제 및 안전 선회.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

from swarm.v1 import c2_pb2, common_pb2, entity_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_api import AgentContext, MissionAutonomy, ParamDef, ParamLayer
from swarm_api.geo import ned_offset_s, offset_geo, wrap_pi_s

from .common import CommandIds, engagement_reason, every, first_payload, peer_status

_B, _D, _G = ParamLayer.BEHAVIOR, ParamLayer.DECISION, ParamLayer.GUIDANCE
_RAD2DEG = 180.0 / math.pi

SWARM_CTRL_TOPIC = "fpv_swarm_ctrl"
SWARM_TOT_TOPIC = "fpv_tot"

ROLE_HUNTER = "hunter"
ROLE_MOTHERSHIP = "mothership"
ROLE_KILLER_FPV = "killer_fpv"
ROLE_DECOY = "decoy"


@dataclass
class _TargetInfo:
    target_id: str
    lat_deg: float
    lon_deg: float
    alt_m: float
    side: int
    sim_time_s: float


@dataclass
class _TotPeer:
    peer_id: str
    target_id: str
    t_go_s: float
    tot_s: float
    sim_time_s: float


class FpvSwarmDoctrine(MissionAutonomy):
    """Hunter-Killer · 모기 Stand-off 투하 · 다방위 TOT 포화 공격 MA (IMP-AGT-097).

    근거: Jeon, Lee, & Tahk (2006 IEEE TCST, 2010 AIAA JGCD), Choi et al. (2009 CBBA),
          AIAA 2005 (SEAD), IEEE TAES 2023.
    """

    PARAMS = (
        ParamDef("role", ROLE_KILLER_FPV, _D,
                 description="군집 내 역할 (hunter | mothership | killer_fpv | decoy)",
                 choices=(ROLE_HUNTER, ROLE_MOTHERSHIP, ROLE_KILLER_FPV, ROLE_DECOY)),
        ParamDef("group", "fpv-swarm", _D, description="군집 P2P 그룹 ID"),
        ParamDef("require_human_approval", True, _D,
                 description="최초 교전 전 C2 MA_ApprovalRequest 인간 승인 게이트 적용 여부 (DEC-075)"),
        ParamDef("patrol_alt_m", 800.0, _B, "m", 50.0, 15000.0, "Hunter/Mothership 기본 체공 고도"),
        ParamDef("patrol_speed_mps", 25.0, _B, "m/s", 8.0, 200.0, "Hunter/Mothership/Decoy 기본 순항 속도"),
        ParamDef("standoff_radius_m", 4500.0, _D, "m", 500.0, 25000.0, "Mothership Stand-off 안전 선회 반경(4~8 km)"),
        ParamDef("loiter_radius_m", 400.0, _B, "m", 50.0, 10000.0, "안전 대기 선회 반경"),
        ParamDef("release_interval_s", 1.5, _D, "s", 0.1, 30.0, "Mothership stowed FPV 순차 투하 간격"),
        ParamDef("max_releases", 8, _D, "", 1, 32, "Mothership당 최대 FPV 투하 수량"),
        ParamDef("fpv_speed_nom_mps", 30.0, _G, "m/s", 10.0, 120.0, "Killer FPV 기준 순항 속도"),
        ParamDef("fpv_speed_min_mps", 18.0, _G, "m/s", 8.0, 80.0, "Killer FPV TOT 감속 하한 속도"),
        ParamDef("fpv_speed_max_mps", 45.0, _G, "m/s", 15.0, 180.0, "Killer FPV TOT 가속 상한 속도"),
        ParamDef("ip_radius_m", 500.0, _G, "m", 50.0, 5000.0, "다방위 섹터 진입점(IP) 표적 이격 반경"),
        ParamDef("ip_capture_m", 120.0, _G, "m", 20.0, 1000.0, "진입점(IP) 통과 판정 반경"),
        ParamDef("tot_margin_s", 4.0, _G, "s", 0.0, 60.0, "합의 도달 시각 t_TOT 여유 시간 Delta t"),
        ParamDef("itcg_gain", 1.2, _G, "", 0.0, 4.0, "ITCG(Jeon et al. 2006) 경로 곡률 편각 보정 이득"),
        ParamDef("itcg_max_offset_deg", 45.0, _G, "deg", 0.0, 75.0, "ITCG 최대 측방 경로 곡률 편각"),
        ParamDef("terminal_direct_m", 180.0, _G, "m", 20.0, 1000.0, "종말 직선 돌입 전환 거리"),
        ParamDef("sector_index", -1, _D, "", -1, 64, "고정 방위각 섹터 인덱스 (-1 = P2P ID 기반 자동 분할)"),
        ParamDef("sector_count", 0, _D, "", 0, 64, "고정 섹터 총 개수 (0 = P2P 참여 FPV 수 기반 자동)"),
        ParamDef("jam_radius_m", 2000.0, _B, "m", 100.0, 20000.0, "Decoy 재밍 유효 반경"),
        ParamDef("peer_hz", 2.0, _B, "Hz", 0.2, 20.0, "P2P 상태·TOT 동기화 메시지 송신 주기"),
    )

    def on_init(self, ctx: AgentContext) -> None:
        self.ctx = ctx
        self._load_params(ctx)
        self.ids = CommandIds()
        self.camera_id = first_payload(ctx, "camera")
        self.jammer_id = first_payload(ctx, "jammer")

        self.targets: dict[str, _TargetInfo] = {}
        self.approved_targets: set[str] = set()
        self.pending_approvals: dict[str, str] = {}  # request_id -> target_id
        self.tot_peers: dict[str, _TotPeer] = {}
        self.consensus_tot_s: float = 0.0
        self.ip_reached: bool = False
        self.assigned_sector_rad: float = 0.0

        self._sensor_on = False
        self._jammer_on = False
        self._orbit_key: tuple[float, float, float, float] | None = None
        self._last_release_s = -1e9
        self._released_count = 0
        self._approval_seq = 0
        self._roe_suppressed = False
        self._shared_targets: set[str] = set()
        self._last_sent_tot_s: float = -1.0
        self._last_v_cmd: float = 0.0

        # MissionPlan의 StrikeTask가 있으면 초기 표적 후보로 등록
        plan = ctx.ports.mp.mission_plan()
        if plan is not None:
            for t in plan.tasks:
                if t.WhichOneof("task") == "strike":
                    st = t.strike
                    tid = st.target_id or t.task_id
                    if st.HasField("aim_point"):
                        self.targets[tid] = _TargetInfo(
                            target_id=tid,
                            lat_deg=st.aim_point.lat_deg,
                            lon_deg=st.aim_point.lon_deg,
                            alt_m=st.aim_point.alt_m,
                            side=entity_pb2.SIDE_RED,
                            sim_time_s=0.0,
                        )

    def _load_params(self, ctx: AgentContext) -> None:
        p = ctx.params
        self.role = str(p.get("role", ROLE_KILLER_FPV))
        self.group = str(p.get("group", "fpv-swarm"))
        self.require_human_approval = bool(p.get("require_human_approval", True))
        self.patrol_alt_m = float(p.get("patrol_alt_m", 800.0))
        self.patrol_speed_mps = float(p.get("patrol_speed_mps", 25.0))
        self.standoff_radius_m = float(p.get("standoff_radius_m", 4500.0))
        self.loiter_radius_m = float(p.get("loiter_radius_m", 400.0))
        self.release_interval_s = float(p.get("release_interval_s", 1.5))
        self.max_releases = int(p.get("max_releases", 8))
        self.fpv_speed_nom_mps = float(p.get("fpv_speed_nom_mps", 30.0))
        self.fpv_speed_min_mps = float(p.get("fpv_speed_min_mps", 18.0))
        self.fpv_speed_max_mps = float(p.get("fpv_speed_max_mps", 45.0))
        self.ip_radius_m = float(p.get("ip_radius_m", 500.0))
        self.ip_capture_m = float(p.get("ip_capture_m", 120.0))
        self.tot_margin_s = float(p.get("tot_margin_s", 4.0))
        self.itcg_gain = float(p.get("itcg_gain", 1.2))
        self.itcg_max_offset_rad = math.radians(float(p.get("itcg_max_offset_deg", 45.0)))
        self.terminal_direct_m = float(p.get("terminal_direct_m", 180.0))
        self.sector_index = int(p.get("sector_index", -1))
        self.sector_count = int(p.get("sector_count", 0))
        self.jam_radius_m = float(p.get("jam_radius_m", 2000.0))
        self.peer_hz = float(p.get("peer_hz", 2.0))

    def on_params(self, ctx: AgentContext, changed: dict) -> None:
        self._load_params(ctx)

    # ---- ROE 및 승인 게이트 (DEC-075, EngagementCriteria) ----

    def _needs_approval(self, ctx: AgentContext) -> bool:
        crit = ctx.ports.mp.engagement_criteria()
        return self.require_human_approval or bool(crit is not None and crit.require_approval)

    def _roe_violation(self, ctx: AgentContext, tgt: _TargetInfo) -> str:
        """no_strike / weapons_free / hostile_sides 및 인간 승인 게이트 검사."""
        reason = engagement_reason(
            ctx.ports.mp.engagement_criteria(),
            tgt.target_id,
            tgt.side if tgt.side else None,
            tgt.lat_deg,
            tgt.lon_deg,
        )
        if reason:
            return reason
        if self._needs_approval(ctx) and tgt.target_id not in self.approved_targets:
            return "unapproved target"
        return ""

    # ---- L1 입력 처리 ----

    def _ingest_inputs(self, ctx: AgentContext) -> None:
        now_s = ctx.sim_time_s
        # 1) C2 수신: ApprovalResponse (DEC-075)
        for m in ctx.ports.c2.inbox():
            if isinstance(m, c2_pb2.ApprovalResponse):
                tid = self.pending_approvals.pop(m.request_id, "")
                if m.approved and tid:
                    self.approved_targets.add(tid)
                    ctx.ports.md.record("fpv_approved", tid)
                    # 군집 전체에 승인 전파
                    tgt = self.targets.get(tid)
                    payload = json.dumps({
                        "approved": True,
                        "target_id": tid,
                        "lat": tgt.lat_deg if tgt else 0.0,
                        "lon": tgt.lon_deg if tgt else 0.0,
                        "alt": tgt.alt_m if tgt else 0.0,
                    }).encode("utf-8")
                    ctx.ports.p2p.send(p2p_pb2.PeerAlgorithmMessage(topic=SWARM_CTRL_TOPIC, payload=payload))

        # 2) 자체 EO/IR 탐지 및 StrikeActivity (투하 성공 확인)
        for act in ctx.ports.ms.activities():
            if isinstance(act, ms_pb2.StrikeActivity):
                if act.state == ms_pb2.STRIKE_STATE_LAUNCHED:
                    self._released_count += 1
                    ctx.ports.md.record("fpv_deployed_count", float(self._released_count))
        for d in ctx.ports.ms.detections():
            if not d.target_id or d.target_id == ctx.entity_id:
                continue
            if d.side == entity_pb2.SIDE_BLUE:
                continue
            self.targets[d.target_id] = _TargetInfo(
                target_id=d.target_id,
                lat_deg=d.position.lat_deg,
                lon_deg=d.position.lon_deg,
                alt_m=d.position.alt_m,
                side=int(d.side) or entity_pb2.SIDE_RED,
                sim_time_s=now_s,
            )

        # 3) P2P 수신: TrackShare, fpv_swarm_ctrl, fpv_tot
        for m in ctx.ports.p2p.inbox():
            if isinstance(m, p2p_pb2.TrackShare):
                tid = m.target_id or m.track_id
                if tid and tid != ctx.entity_id:
                    self.targets[tid] = _TargetInfo(
                        target_id=tid,
                        lat_deg=m.position.lat_deg,
                        lon_deg=m.position.lon_deg,
                        alt_m=m.position.alt_m,
                        side=entity_pb2.SIDE_RED,
                        sim_time_s=now_s,
                    )
            elif isinstance(m, p2p_pb2.PeerAlgorithmMessage):
                src = m.header.source
                if m.topic == SWARM_CTRL_TOPIC:
                    try:
                        data = json.loads(m.payload.decode("utf-8"))
                        tid = str(data.get("target_id", ""))
                        if tid:
                            if data.get("approved"):
                                self.approved_targets.add(tid)
                            lat = float(data.get("lat", 0.0))
                            lon = float(data.get("lon", 0.0))
                            alt = float(data.get("alt", 0.0))
                            if abs(lat) > 1e-6 or abs(lon) > 1e-6:
                                self.targets[tid] = _TargetInfo(
                                    target_id=tid, lat_deg=lat, lon_deg=lon, alt_m=alt,
                                    side=entity_pb2.SIDE_RED, sim_time_s=now_s,
                                )
                    except (ValueError, UnicodeDecodeError):
                        pass
                elif m.topic == SWARM_TOT_TOPIC and src and src != ctx.entity_id:
                    try:
                        data = json.loads(m.payload.decode("utf-8"))
                        self.tot_peers[src] = _TotPeer(
                            peer_id=src,
                            target_id=str(data.get("target_id", "")),
                            t_go_s=float(data.get("t_go_s", 0.0)),
                            tot_s=float(data.get("tot_s", 0.0)),
                            sim_time_s=now_s,
                        )
                    except (ValueError, UnicodeDecodeError):
                        pass

    # ---- 비행 명령 헬퍼 ----

    def _safe_orbit(self, ctx: AgentContext, lat: float, lon: float, alt: float, radius_m: float, speed_mps: float) -> None:
        key = (round(lat, 5), round(lon, 5), round(alt, 1), round(radius_m, 1))
        if self._orbit_key == key:
            return
        self._orbit_key = key
        cmd = vi_pb2.FlightCommand(command_id=self.ids.new(f"{ctx.entity_id}-fpv-orbit"))
        o = cmd.curve.orbit
        o.center.lat_deg = lat
        o.center.lon_deg = lon
        o.center.alt_m = alt
        o.radius_m = max(60.0, radius_m)
        o.direction = vi_pb2.TURN_DIRECTION_CW
        o.speed_mps = speed_mps
        ctx.ports.vi.command(cmd)

    def _cmd_hsa(self, ctx: AgentContext, heading_rad: float, speed_mps: float, alt_m: float) -> None:
        self._orbit_key = None
        cmd = vi_pb2.FlightCommand(command_id=self.ids.current(f"{ctx.entity_id}-fpv-hsa"))
        cmd.hsa.heading_deg = (heading_rad * _RAD2DEG) % 360.0
        cmd.hsa.speed_mps = speed_mps
        cmd.hsa.altitude_m = max(10.0, alt_m)
        ctx.ports.vi.command(cmd)

    def _primary_target(self) -> _TargetInfo | None:
        if not self.targets:
            return None
        return self.targets[sorted(self.targets)[0]]

    # ---- 역할별 실행 ----

    def _step_hunter(self, ctx: AgentContext, nav: vi_pb2.NavigationReport) -> None:
        if self.camera_id and not self._sensor_on:
            ctx.ports.ms.command(ms_pb2.SensorCommand(payload_id=self.camera_id, enable=True))
            self._sensor_on = True

        tgt = self._primary_target()
        pos = nav.kinematics.position
        if tgt is None:
            self._safe_orbit(ctx, pos.lat_deg, pos.lon_deg, self.patrol_alt_m, self.loiter_radius_m, self.patrol_speed_mps)
            return

        # 표적 외곽 고고도 감시 선회
        self._safe_orbit(ctx, tgt.lat_deg, tgt.lon_deg, self.patrol_alt_m, max(self.loiter_radius_m, 1500.0), self.patrol_speed_mps)

        # P2P TrackShare 최초 탐지 즉시 + 주기 공유
        if tgt.target_id not in self._shared_targets or every(ctx, self.peer_hz):
            self._shared_targets.add(tgt.target_id)
            ts = p2p_pb2.TrackShare(
                track_id=f"{ctx.entity_id}/{tgt.target_id}",
                target_id=tgt.target_id,
                position=common_pb2.Geodetic(lat_deg=tgt.lat_deg, lon_deg=tgt.lon_deg, alt_m=tgt.alt_m),
            )
            ctx.ports.p2p.send(ts)
            if tgt.target_id in self.approved_targets:
                payload = json.dumps({
                    "approved": True, "target_id": tgt.target_id,
                    "lat": tgt.lat_deg, "lon": tgt.lon_deg, "alt": tgt.alt_m,
                }).encode("utf-8")
                ctx.ports.p2p.send(p2p_pb2.PeerAlgorithmMessage(topic=SWARM_CTRL_TOPIC, payload=payload))

        # 최초 교전 시 인간 승인 요청 (DEC-075, no_strike 위반이 아닐 때만 요청)
        roe_basic = engagement_reason(
            ctx.ports.mp.engagement_criteria(), tgt.target_id, tgt.side, tgt.lat_deg, tgt.lon_deg
        )
        if not roe_basic and self._needs_approval(ctx):
            already_pending = tgt.target_id in self.pending_approvals.values()
            if tgt.target_id not in self.approved_targets and not already_pending:
                self._approval_seq += 1
                req_id = f"{ctx.entity_id}-appr-{self._approval_seq}"
                self.pending_approvals[req_id] = tgt.target_id
                ctx.ports.c2.send(
                    c2_pb2.ApprovalRequest(
                        request_id=req_id,
                        task_id=f"fpv-swarm-{tgt.target_id}",
                        target_id=tgt.target_id,
                        description=f"FPV swarm saturation approval for {tgt.target_id}",
                    )
                )
                ctx.ports.md.record("fpv_approval_requested", tgt.target_id)

    def _step_mothership(self, ctx: AgentContext, nav: vi_pb2.NavigationReport) -> None:
        pos = nav.kinematics.position
        tgt = self._primary_target()
        if tgt is None:
            self._safe_orbit(ctx, pos.lat_deg, pos.lon_deg, self.patrol_alt_m, self.loiter_radius_m, self.patrol_speed_mps)
            return

        # Stand-off 안전 선회 유지 (4~8 km 외곽 + 멀티홉 P2P 중계 노드, IMP-LNK-036)
        self._safe_orbit(ctx, tgt.lat_deg, tgt.lon_deg, self.patrol_alt_m, self.standoff_radius_m, self.patrol_speed_mps)

        # ROE / 승인 검사 (위반 시 투하 즉시 억제)
        roe_block = self._roe_violation(ctx, tgt)
        if roe_block:
            self._roe_suppressed = True
            ctx.ports.md.record("fpv_roe_blocked", roe_block)
            return
        self._roe_suppressed = False

        # 승인 전파 (후속 투하 FPV가 즉시 인식할 수 있도록 중계)
        if every(ctx, self.peer_hz):
            payload = json.dumps({
                "approved": True, "target_id": tgt.target_id,
                "lat": tgt.lat_deg, "lon": tgt.lon_deg, "alt": tgt.alt_m,
            }).encode("utf-8")
            ctx.ports.p2p.send(p2p_pb2.PeerAlgorithmMessage(topic=SWARM_CTRL_TOPIC, payload=payload))

        # stowed FPV 순차 투하 (DEC-138) — Stand-off 궤도 진입 거리(standoff_radius_m + 500 m) 이내에서 투하
        if self._released_count >= self.max_releases:
            return
        dn_m, de_m = ned_offset_s(pos.lat_deg, pos.lon_deg, tgt.lat_deg, tgt.lon_deg)
        if math.hypot(dn_m, de_m) > self.standoff_radius_m + 500.0:
            return
        if ctx.sim_time_s - self._last_release_s < self.release_interval_s:
            return
        fpv_stations = sorted(
            (s for s in ctx.ports.ms.loadout().stores if s.type == "fpv" and s.count > 0),
            key=lambda s: s.id,
        )
        if not fpv_stations:
            return
        st = fpv_stations[0]
        ctx.ports.ms.command(
            ms_pb2.StrikeCommand(
                payload_id=st.id,
                target_id=tgt.target_id,
                aim_point=common_pb2.Geodetic(lat_deg=tgt.lat_deg, lon_deg=tgt.lon_deg, alt_m=tgt.alt_m),
            )
        )
        self._last_release_s = ctx.sim_time_s

    def _compute_sector_rad(self, ctx: AgentContext, tgt_id: str) -> float:
        """다방위 섹터 방위각 theta_k = 2*pi*k/N 산출 (Jeon et al. 2010; AIAA 2005)."""
        if self.sector_index >= 0 and self.sector_count > 0:
            return 2.0 * math.pi * (self.sector_index % self.sector_count) / self.sector_count
        participants = sorted({ctx.entity_id, *(p.peer_id for p in self.tot_peers.values() if p.target_id == tgt_id)})
        n = max(1, len(participants))
        k = participants.index(ctx.entity_id)
        return 2.0 * math.pi * k / n

    def _step_killer_fpv(self, ctx: AgentContext, nav: vi_pb2.NavigationReport) -> None:
        pos = nav.kinematics.position
        tgt = self._primary_target()
        if tgt is None:
            self._safe_orbit(ctx, pos.lat_deg, pos.lon_deg, pos.alt_m or 150.0, self.loiter_radius_m, self.fpv_speed_nom_mps)
            return

        # ROE / 승인 안전 불변식: no_strike 구역 또는 미승인 표적 -> 돌입 즉시 억제 & 안전 선회
        roe_block = self._roe_violation(ctx, tgt)
        if roe_block:
            self._roe_suppressed = True
            ctx.ports.md.record("fpv_roe_blocked", roe_block)
            self._safe_orbit(ctx, pos.lat_deg, pos.lon_deg, max(pos.alt_m, 150.0), self.loiter_radius_m, self.fpv_speed_nom_mps)
            return
        self._roe_suppressed = False

        # 1) 다방위 진입점(IP) 계산
        theta_k = self._compute_sector_rad(ctx, tgt.target_id)
        self.assigned_sector_rad = theta_k
        ip_n = self.ip_radius_m * math.cos(theta_k)
        ip_e = self.ip_radius_m * math.sin(theta_k)
        ip_lat, ip_lon = offset_geo(tgt.lat_deg, tgt.lon_deg, ip_n, ip_e)

        dn_t, de_t = ned_offset_s(pos.lat_deg, pos.lon_deg, tgt.lat_deg, tgt.lon_deg)
        dist_t = math.hypot(dn_t, de_t)
        dn_ip, de_ip = ned_offset_s(pos.lat_deg, pos.lon_deg, ip_lat, ip_lon)
        dist_ip = math.hypot(dn_ip, de_ip)

        if dist_ip <= self.ip_capture_m:
            self.ip_reached = True

        # 잔여 경로 길이 L_i 및 명목·최단 잔여비행시간 t_go,i (풍속 여유 0.85 반영)
        rem_path_m = dist_t if self.ip_reached else (dist_ip + self.ip_radius_m)
        t_go_nom = rem_path_m / max(self.fpv_speed_nom_mps, 1.0)
        t_go_min = rem_path_m / max(0.82 * self.fpv_speed_max_mps, 1.0)
        now_s = ctx.sim_time_s

        # 2) 분산 합의 도달 시각 t_TOT = max_j (t + t_go_j + margin) (Jeon, Lee, & Tahk 2010 AIAA JGCD)
        #    역풍·비대칭 경로로 최단 도달시각이 기존 합의를 초과하면 합의를 상향 갱신해 전파한다.
        local_proposal = now_s + t_go_nom + self.tot_margin_s
        min_feasible_tot = (now_s + t_go_min + 2.0) if not self.ip_reached else 0.0
        peer_tots = [p.tot_s for p in self.tot_peers.values() if p.target_id == tgt.target_id and p.tot_s > 0.0]
        if self.consensus_tot_s <= 0.0:
            self.consensus_tot_s = max([local_proposal, min_feasible_tot, *peer_tots])
        else:
            self.consensus_tot_s = max([self.consensus_tot_s, min_feasible_tot, *peer_tots])

        if abs(self.consensus_tot_s - self._last_sent_tot_s) > 0.25 or every(ctx, self.peer_hz):
            self._last_sent_tot_s = self.consensus_tot_s
            payload = json.dumps({
                "target_id": tgt.target_id,
                "t_go_s": round(t_go_nom, 3),
                "tot_s": round(self.consensus_tot_s, 3),
            }).encode("utf-8")
            ctx.ports.p2p.send(p2p_pb2.PeerAlgorithmMessage(topic=SWARM_TOT_TOPIC, payload=payload))
            ctx.ports.md.record("fpv_tot_s", self.consensus_tot_s)

        # 3) IP 대기(Push-Time 동기화) + 표적 외곽 우회 + 풍속 보정 ITCG 유도 (Jeon et al. 2006/2010)
        t_rem = max(self.consensus_tot_s - now_s, 0.4)
        # 선행 기체가 IP에 조기 도달하고 최종 돌입 소요시간보다 여유가 크면 IP 부근 선회 대기(Push-Time 동기화)
        t_dash_nom = dist_t / max(self.fpv_speed_nom_mps, 1.0)
        if self.ip_reached and (t_rem - t_dash_nom) > 1.5 and dist_t > self.terminal_direct_m:
            self._safe_orbit(ctx, ip_lat, ip_lon, max(tgt.alt_m + 80.0, min(pos.alt_m, 220.0)),
                             max(70.0, min(120.0, 0.3 * self.ip_radius_m)), self.fpv_speed_min_mps)
            return

        # 실제 대지속도 대비 풍속 성분 추정 보정
        v_req = rem_path_m / t_rem
        v_gnd = math.hypot(nav.kinematics.velocity_ned_mps.x, nav.kinematics.velocity_ned_mps.y)
        wind_along = (v_gnd - self._last_v_cmd) if self._last_v_cmd > 1.0 else 0.0
        wind_along = max(-10.0, min(10.0, wind_along))
        v_cmd = max(self.fpv_speed_min_mps, min(self.fpv_speed_max_mps, v_req - 0.6 * wind_along))
        self._last_v_cmd = v_cmd

        # IP 미도달 상태에서 반대편 섹터로 이동 중 표적 근접 시에만 표적 외곽을 접선 우회해 조기 충돌 방지
        brg_from_t = math.atan2(-de_t, -dn_t)
        ang_diff = wrap_pi_s(theta_k - brg_from_t)
        if not self.ip_reached and dist_t < max(120.0, self.ip_radius_m - 40.0) and abs(ang_diff) > 0.6:
            turn_dir = 1.0 if ang_diff >= 0.0 else -1.0
            los_hdg = wrap_pi_s(brg_from_t + turn_dir * 0.45 * math.pi)
        else:
            aim_dn, aim_de = (dn_t, de_t) if self.ip_reached else (dn_ip, de_ip)
            los_hdg = math.atan2(aim_de, aim_dn)

        # 감속만으로 시간을 다 못 맞추면(epsilon_t > 0) ITCG 측방 경로 곡률 편각 추가
        eff_spd = max(v_cmd + wind_along, 10.0)
        eps_t = t_rem - (rem_path_m / eff_spd)
        if eps_t > 0.15 and dist_t > self.terminal_direct_m:
            ratio = min(1.0, eps_t / max(t_rem, 0.5))
            side = 1.0 if (sum(ord(c) for c in ctx.entity_id) % 2 == 0) else -1.0
            sigma_itcg = min(max(self.itcg_max_offset_rad, math.radians(65.0)), self.itcg_gain * math.sqrt(ratio))
            cmd_hdg = wrap_pi_s(los_hdg + side * sigma_itcg)
        else:
            cmd_hdg = los_hdg

        # 종말 구간에서는 표적 고도로 하강 돌입
        target_alt = tgt.alt_m if (self.ip_reached and dist_t < 400.0) else max(tgt.alt_m + 60.0, min(pos.alt_m, 200.0))
        self._cmd_hsa(ctx, cmd_hdg, v_cmd, target_alt)

    def _step_decoy(self, ctx: AgentContext, nav: vi_pb2.NavigationReport) -> None:
        pos = nav.kinematics.position
        tgt = self._primary_target()
        if self.jammer_id and not self._jammer_on:
            ctx.ports.ms.command(
                ms_pb2.JammerCommand(payload_id=self.jammer_id, enable=True, radius_m=self.jam_radius_m)
            )
            self._jammer_on = True
            ctx.ports.md.record("decoy_jamming", 1.0)
        if tgt is None:
            self._safe_orbit(ctx, pos.lat_deg, pos.lon_deg, self.patrol_alt_m, self.loiter_radius_m, self.patrol_speed_mps)
            return
        # 정면 선행 유인 비행 후 표적 전방 근접 선회
        dn, de = ned_offset_s(pos.lat_deg, pos.lon_deg, tgt.lat_deg, tgt.lon_deg)
        dist = math.hypot(dn, de)
        if dist > 1500.0:
            self._cmd_hsa(ctx, math.atan2(de, dn), self.patrol_speed_mps, self.patrol_alt_m)
        else:
            self._safe_orbit(ctx, tgt.lat_deg, tgt.lon_deg, self.patrol_alt_m, 1200.0, self.patrol_speed_mps)

    def on_step(self, ctx: AgentContext) -> None:
        nav = ctx.ports.vi.nav()
        if nav is None:
            return
        self._ingest_inputs(ctx)

        if every(ctx, self.peer_hz):
            ctx.ports.p2p.send(peer_status(nav, self.group, self.role))

        if self.role == ROLE_HUNTER:
            self._step_hunter(ctx, nav)
        elif self.role == ROLE_MOTHERSHIP:
            self._step_mothership(ctx, nav)
        elif self.role == ROLE_DECOY:
            self._step_decoy(ctx, nav)
        else:
            self._step_killer_fpv(ctx, nav)

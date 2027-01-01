"""MA "sead_package_doctrine" (IMP-AGT-098, DEC-013, DEC-119, DEC-130): 공대지 SEAD / DEAD 패키지 교전 교리 MA.

공개(Distribution A) 근거 문헌:
    1. Schumacher, C., Chandler, P., Pachter, M., & Pachter, L. (2005).
       "UAV Task Assignment with Timing Constraints via Mixed-Integer Linear Programming."
       AIAA Infotech@Aerospace 2005. DOI: 10.2514/6.2005-7164
    2. Kingston, D., & Schumacher, C. (2006).
       "Time-Dependent Cooperative Assignment." AIAA GNC 2006. DOI: 10.2514/6.2006-6588
    3. Zhang, Y., et al. (2020).
       "Cooperative Multi-UAV SEAD Mission Planning and Dynamic Task Allocation."
       IEEE Access, 8. DOI: 10.1109/ACCESS.2020.3033408
    4. He, Z., et al. (2023).
       "Cooperative Suppression of Enemy Air Defenses with Heterogeneous UAV Swarms."
       IEEE Transactions on Aerospace and Electronic Systems (TAES).
       DOI: 10.1109/TAES.2023.3262334

A-GRA L1 경계 준수 (DEC-013):
    - 오직 L1 포트(`vi`, `ms`, `p2p`, `mp`, `c2`, `md`)만 사용하며 시뮬레이터 진리 채널 및 런타임 내부에 접근하지 않는다.
    - 3역할 패키지 협동:
      * `ea_jammer`: 방공 위협 외곽 선회 + `JammerCommand` 선행 활성화 + P2P 재밍 창(Jamming Window) 브로드캐스트.
      * `sead_shooter`: 재밍 창 수신 + `MA_WEZ`/`range_optimal` 진입 시 적 방공 WEZ 바깥 Stand-off에서
        `StrikeCommand(agm_standoff)` 발사 후 즉시 이탈(Breakaway). BDA 생존 시 재공격(Reattack).
      * `isr_bda`: EO/IR 탐지(`Detection` -> `TrackShare`) 및 탄착 후 피해평가(BDA) 수행.
        표적 생존 시 P2P 재지정 + `MA_PlanModificationRequest`(DEC-130) 발행.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

from swarm.v1 import c2_pb2, common_pb2, entity_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_api import AgentContext, MissionAutonomy, ParamDef, ParamLayer
from swarm_api.geo import ned_offset_s, wrap_pi_s

from .common import (
    CommandIds,
    engagement_reason,
    every,
    first_payload,
    peer_status,
    send_plan_modification_request,
)

_B, _D, _G = ParamLayer.BEHAVIOR, ParamLayer.DECISION, ParamLayer.GUIDANCE
_RAD2DEG = 180.0 / math.pi

SEAD_JAM_TOPIC = "sead_jam_window"
SEAD_STRIKE_TOPIC = "sead_strike"
SEAD_BDA_TOPIC = "sead_bda"

_VALID_ROLES = ("ea_jammer", "sead_shooter", "isr_bda")
_STANDOFF_WEAPONS = ("agm_standoff", "agm_short")


@dataclass
class _GroundTrack:
    target_id: str
    lat_deg: float
    lon_deg: float
    alt_m: float
    sim_time_us: int


def _bearing_dist(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, float]:
    dn, de = ned_offset_s(lat1, lon1, lat2, lon2)
    return math.hypot(dn, de), math.atan2(de, dn)


def _orbit_heading(
    own_lat: float, own_lon: float, ctr_lat: float, ctr_lon: float, radius_m: float, cw: bool = True
) -> float:
    """중심 (ctr_lat, ctr_lon) 둘레 반경 radius_m 원형 궤도 진입·선회 침로 [rad]."""
    dist, brg_to_ctr = _bearing_dist(own_lat, own_lon, ctr_lat, ctr_lon)
    if dist < 1.0:
        return 0.0
    brg_from_ctr = wrap_pi_s(brg_to_ctr + math.pi)
    sign = 1.0 if cw else -1.0
    tangent = wrap_pi_s(brg_from_ctr + sign * 0.5 * math.pi)
    # 반경 오차 보정 (벡터장 수렴)
    err = dist - radius_m
    corr = math.atan2(err, max(radius_m * 0.5, 500.0))
    return wrap_pi_s(tangent - sign * corr)


def _now_us(ctx: AgentContext) -> int:
    if hasattr(ctx, "sim_time_s"):
        return int(round(float(ctx.sim_time_s) * 1e6))
    return int(getattr(ctx, "sim_time_us", 0))


def _wez_range_m(samples) -> float:
    if not samples:
        return 0.0
    best = min(samples, key=lambda s: abs(float(s.azimuth_rad)))
    return float(best.range_m)


class SeadPackageDoctrine(MissionAutonomy):
    """공대지 SEAD / DEAD 3역할 패키지 교전 교리 MA (`sead_package_doctrine`, IMP-AGT-098)."""

    PARAMS = (
        ParamDef("role", "sead_shooter", _B, "",
                 description="SEAD 패키지 역할 (ea_jammer | sead_shooter | isr_bda)",
                 choices=_VALID_ROLES),
        ParamDef("group", "sead-pkg", _B, "", description="패키지 협동 그룹명"),
        ParamDef("target_id", "", _D, "", description="사전 지정 지상 표적 ID (비어 있으면 탐지/공유 표적 자동 선택)"),
        ParamDef("target_lat_deg", 0.0, _G, "deg", -90.0, 90.0, "사전 브리핑 표적 위도 (0이면 탐지 대기)"),
        ParamDef("target_lon_deg", 0.0, _G, "deg", -180.0, 180.0, "사전 브리핑 표적 경도"),
        ParamDef("cruise_speed_mps", 180.0, _G, "m/s", 30.0, 400.0, "순항·접근 속도"),
        ParamDef("cruise_alt_m", 4500.0, _G, "m", 300.0, 15000.0, "순항·교전 고도"),
        ParamDef("sam_wez_m", 10000.0, _D, "m", 500.0, 50000.0, "적 방공 위협 WEZ 반경 (Stand-off 하한)"),
        ParamDef("standoff_orbit_m", 16000.0, _G, "m", 1000.0, 60000.0, "EA 재머 외곽 선회 반경"),
        ParamDef("jam_activate_range_m", 24000.0, _D, "m", 1000.0, 80000.0, "EA 재머 활성화 개시 거리"),
        ParamDef("isr_orbit_m", 6500.0, _G, "m", 500.0, 40000.0, "ISR/BDA EO/IR 관측 선회 반경"),
        ParamDef("require_jam_window", True, _D, "", description="타격기 발사 전 EA 재밍 창 수신 필수 여부"),
        ParamDef("weapon_type", "agm_standoff", _D, "", description="우선 사용 스탠드오프 무장 형식"),
        ParamDef("bda_delay_s", 1.5, _D, "s", 0.2, 60.0, "탄착 후 BDA 생존/파괴 판정 대기 시간"),
        ParamDef("track_stale_s", 6.0, _D, "s", 0.5, 60.0, "표적 트랙 만료 시간"),
    )

    def on_init(self, ctx: AgentContext) -> None:
        self.ctx = ctx
        self.ids = CommandIds()
        self._load_params(ctx)
        self.camera_id = first_payload(ctx, "camera")
        self.jammer_id = first_payload(ctx, "jammer")
        self.weapon_id = self._find_weapon_id(ctx)
        self._own_side = (
            ctx.spec.side if hasattr(ctx, "spec") and ctx.spec is not None else entity_pb2.SIDE_UNSPECIFIED
        )

        self.state = "INIT"
        self._tracks: dict[str, _GroundTrack] = {}
        self._direct_det_ids: set[str] = set()
        self._jam_enabled = False
        self._jam_window_active = False
        self._jam_window_ts_s = -1e9
        self._sensor_on = False
        self._sensor_target = ""

        # 타격·이탈·BDA 상태
        self._launched_count = 0
        self._last_launch_s = -1e9
        self._in_flight_weapon = ""
        self._breakaway_hdg = 0.0
        self._reattack_requested = False
        self._impact_seen_s: float | None = None
        self._bda_sent_for_impact = False
        self._bda_pmr_count = 0
        self._target_destroyed = False
        self._last_seen_after_impact_s = -1e9
        self._last_p2p_us = -10_000_000
        self._last_jam_tx_us = -10_000_000
        self._last_track_tx_us = -10_000_000

    def _load_params(self, ctx: AgentContext) -> None:
        p = ctx.params
        r = str(p.get("role", "sead_shooter"))
        self.role = r if r in _VALID_ROLES else "sead_shooter"
        self.group = str(p.get("group", "sead-pkg"))
        self.cfg_target_id = str(p.get("target_id", ""))
        self.cfg_target_lat = float(p.get("target_lat_deg", 0.0))
        self.cfg_target_lon = float(p.get("target_lon_deg", 0.0))
        self.cruise_speed_mps = float(p.get("cruise_speed_mps", 180.0))
        self.cruise_alt_m = float(p.get("cruise_alt_m", 4500.0))
        self.sam_wez_m = float(p.get("sam_wez_m", 10000.0))
        self.standoff_orbit_m = float(p.get("standoff_orbit_m", 16000.0))
        self.jam_activate_range_m = float(p.get("jam_activate_range_m", 24000.0))
        self.isr_orbit_m = float(p.get("isr_orbit_m", 6500.0))
        self.require_jam_window = bool(p.get("require_jam_window", True))
        self.weapon_type = str(p.get("weapon_type", "agm_standoff"))
        self.bda_delay_s = float(p.get("bda_delay_s", 1.5))
        self.track_stale_s = float(p.get("track_stale_s", 6.0))

    def on_params(self, ctx: AgentContext, changed: dict) -> None:
        self._load_params(ctx)

    def _find_weapon_id(self, ctx: AgentContext) -> str:
        wid = first_payload(ctx, self.weapon_type)
        if wid:
            return wid
        for wtype in _STANDOFF_WEAPONS:
            wid = first_payload(ctx, wtype)
            if wid:
                return wid
        return ""

    def _weapon_count(self, ctx: AgentContext, wid: str) -> int:
        if not wid:
            return 0
        for s in ctx.ports.ms.loadout().stores:
            if s.id == wid:
                return int(s.count)
        return 0

    def _send_hsa(self, ctx: AgentContext, heading_rad: float, speed_mps: float, alt_m: float) -> None:
        cmd = vi_pb2.FlightCommand(
            command_id=f"{ctx.entity_id}-sead-hsa",
            hsa=vi_pb2.HsaCommand(
                heading_deg=(heading_rad * _RAD2DEG) % 360.0,
                speed_mps=max(40.0, min(400.0, speed_mps)),
                altitude_m=max(300.0, min(15000.0, alt_m)),
            ),
        )
        ctx.ports.vi.command(cmd)

    def _send_p2p_algo(self, ctx: AgentContext, topic: str, payload_obj: dict) -> None:
        if not hasattr(ctx.ports.p2p, "send"):
            return
        ctx.ports.p2p.send(
            p2p_pb2.PeerAlgorithmMessage(
                topic=topic,
                payload=json.dumps(payload_obj, separators=(",", ":")).encode("utf-8"),
            )
        )

    def _ingest_l1_inputs(self, ctx: AgentContext, now_s: float) -> None:
        """L1 MS detections + P2P inbox(TrackShare, PeerAlgorithmMessage) 수신 처리."""
        now_us = _now_us(ctx)
        self._direct_det_ids.clear()

        for d in ctx.ports.ms.detections():
            if d.target_id == ctx.entity_id:
                continue
            if self._own_side and d.side == self._own_side:
                continue
            self._direct_det_ids.add(d.target_id)
            self._tracks[d.target_id] = _GroundTrack(
                target_id=d.target_id,
                lat_deg=d.position.lat_deg,
                lon_deg=d.position.lon_deg,
                alt_m=d.position.alt_m,
                sim_time_us=now_us,
            )

        for msg in ctx.ports.p2p.inbox():
            if isinstance(msg, p2p_pb2.TrackShare):
                tid = msg.target_id or msg.track_id
                if not tid or tid == ctx.entity_id:
                    continue
                msg_side = getattr(msg, "side", entity_pb2.SIDE_UNSPECIFIED)
                if self._own_side and msg_side == self._own_side:
                    continue
                self._tracks[tid] = _GroundTrack(
                    target_id=tid,
                    lat_deg=msg.position.lat_deg,
                    lon_deg=msg.position.lon_deg,
                    alt_m=msg.position.alt_m,
                    sim_time_us=now_us,
                )
            elif isinstance(msg, p2p_pb2.PeerAlgorithmMessage):
                try:
                    data = json.loads(msg.payload.decode("utf-8"))
                except Exception:
                    continue
                if msg.topic == SEAD_JAM_TOPIC and bool(data.get("active", False)):
                    self._jam_window_active = True
                    self._jam_window_ts_s = now_s
                elif msg.topic == SEAD_STRIKE_TOPIC:
                    st = str(data.get("state", ""))
                    if st == "impact" and self._impact_seen_s is None:
                        self._impact_seen_s = now_s
                        self._bda_sent_for_impact = False
                    elif st == "launched" and not self._in_flight_weapon:
                        self._in_flight_weapon = str(data.get("weapon_entity", "wpn"))
                elif msg.topic == SEAD_BDA_TOPIC:
                    status = str(data.get("status", ""))
                    tid = str(data.get("target_id", ""))
                    if status == "destroyed":
                        self._target_destroyed = True
                        if tid in self._tracks:
                            del self._tracks[tid]
                    elif status == "alive":
                        self._reattack_requested = True
                        if tid and "lat" in data and "lon" in data:
                            self._tracks[tid] = _GroundTrack(
                                target_id=tid,
                                lat_deg=float(data["lat"]),
                                lon_deg=float(data["lon"]),
                                alt_m=float(data.get("alt", 0.0)),
                                sim_time_us=now_us,
                            )

        # 만료 트랙 정리 (단, 사전 지정 좌표가 아닌 동적 트랙만)
        cutoff = now_us - int(self.track_stale_s * 1e6)
        self._tracks = {k: v for k, v in self._tracks.items() if v.sim_time_us >= cutoff}
        if now_s - self._jam_window_ts_s > 4.0:
            self._jam_window_active = False

    def _select_target(self, olat: float, olon: float) -> _GroundTrack | None:
        if self._target_destroyed:
            return None
        if self.cfg_target_id and self.cfg_target_id in self._tracks:
            return self._tracks[self.cfg_target_id]
        if self._tracks:
            return min(
                self._tracks.values(),
                key=lambda t: (_bearing_dist(olat, olon, t.lat_deg, t.lon_deg)[0], t.target_id),
            )
        if abs(self.cfg_target_lat) > 1e-6 or abs(self.cfg_target_lon) > 1e-6:
            return _GroundTrack(
                target_id=self.cfg_target_id or "sam-1",
                lat_deg=self.cfg_target_lat,
                lon_deg=self.cfg_target_lon,
                alt_m=0.0,
                sim_time_us=_now_us(self.ctx),
            )
        return None

    def _wez_release_range_m(self, ctx: AgentContext, wid: str) -> float:
        """L1 MA_WEZ에서 range_optimal(또는 range_max_guidance)을 읽는다."""
        wez_list = ctx.ports.ms.wez() if hasattr(ctx.ports.ms, "wez") else []
        for w in wez_list:
            if w.payload_id == wid:
                r_opt = _wez_range_m(w.range_optimal)
                r_guid = _wez_range_m(w.range_max_guidance)
                if r_opt > 0.0:
                    return r_opt
                if r_guid > 0.0:
                    return r_guid
        return 22000.0 if self.weapon_type == "agm_standoff" else 5500.0

    def _step_ea_jammer(self, ctx: AgentContext, olat: float, olon: float, now_s: float) -> None:
        tgt = self._select_target(olat, olon)
        if tgt is None:
            self.state = "PATROL"
            self._send_hsa(ctx, 0.0, self.cruise_speed_mps, self.cruise_alt_m)
            return

        dist, _ = _bearing_dist(olat, olon, tgt.lat_deg, tgt.lon_deg)
        hdg = _orbit_heading(olat, olon, tgt.lat_deg, tgt.lon_deg, self.standoff_orbit_m, cw=True)
        self._send_hsa(ctx, hdg, self.cruise_speed_mps, self.cruise_alt_m)

        if not self.jammer_id:
            self.jammer_id = first_payload(ctx, "jammer")
        if self.jammer_id and dist <= self.jam_activate_range_m:
            if not self._jam_enabled:
                ctx.ports.ms.command(ms_pb2.JammerCommand(payload_id=self.jammer_id, enable=True))
                self._jam_enabled = True
            self.state = "JAMMING"
            now_us = _now_us(ctx)
            if now_us - self._last_jam_tx_us >= 500_000:
                self._last_jam_tx_us = now_us
                self._send_p2p_algo(
                    ctx,
                    SEAD_JAM_TOPIC,
                    {
                        "sender": ctx.entity_id,
                        "group": self.group,
                        "active": True,
                        "lat": olat,
                        "lon": olon,
                        "sim_time_s": round(now_s, 3),
                    },
                )
        else:
            self.state = "APPROACH"

    def _step_sead_shooter(
        self, ctx: AgentContext, olat: float, olon: float, own_hdg: float, now_s: float
    ) -> None:
        if not self.weapon_id:
            self.weapon_id = self._find_weapon_id(ctx)

        # 탄착/미스/거부 상태 확인 및 P2P 통보
        acts_fn = getattr(ctx.ports.ms, "activities", None) or getattr(ctx.ports.ms, "strike_activities", None)
        for act in (acts_fn() if acts_fn is not None else ()):
            if not isinstance(act, ms_pb2.StrikeActivity):
                continue
            if act.state == ms_pb2.STRIKE_STATE_REJECTED:
                self._in_flight_weapon = ""
                if self.state == "BREAKAWAY":
                    self.state = "ALIGN_LAUNCH"
                self._last_launch_s = min(self._last_launch_s, now_s - 2.5)
            elif act.state == ms_pb2.STRIKE_STATE_IMPACT:
                self._in_flight_weapon = ""
                self._send_p2p_algo(
                    ctx,
                    SEAD_STRIKE_TOPIC,
                    {
                        "sender": ctx.entity_id,
                        "weapon_entity": act.weapon_entity,
                        "state": "impact",
                        "sim_time_s": round(now_s, 3),
                    },
                )
            elif act.state == ms_pb2.STRIKE_STATE_MISSED:
                self._in_flight_weapon = ""
                self._send_p2p_algo(
                    ctx,
                    SEAD_STRIKE_TOPIC,
                    {
                        "sender": ctx.entity_id,
                        "weapon_entity": act.weapon_entity,
                        "state": "missed",
                        "sim_time_s": round(now_s, 3),
                    },
                )

        tgt = self._select_target(olat, olon)
        stores = self._weapon_count(ctx, self.weapon_id)

        # 이탈(Breakaway) 상태 유지 (단, BDA 생존 재공격 요청 + 잔탄 존재 시 REATTACK 전환)
        if self.state == "BREAKAWAY":
            if self._reattack_requested and stores > 0 and tgt is not None and not self._target_destroyed:
                self._reattack_requested = False
                self.state = "REATTACK"
            else:
                self._send_hsa(ctx, self._breakaway_hdg, self.cruise_speed_mps + 25.0, self.cruise_alt_m)
                return

        if tgt is None or stores <= 0:
            self.state = "EGRESS"
            self._send_hsa(ctx, self._breakaway_hdg if self._launched_count > 0 else math.pi,
                           self.cruise_speed_mps, self.cruise_alt_m)
            return

        dist, brg_to_tgt = _bearing_dist(olat, olon, tgt.lat_deg, tgt.lon_deg)
        r_release = self._wez_release_range_m(ctx, self.weapon_id)
        jam_ok = (not self.require_jam_window) or self._jam_window_active

        # ROE 검증
        mp_crit = ctx.ports.mp.criteria() if hasattr(ctx.ports.mp, "criteria") else None
        c2_crit = ctx.ports.c2.criteria() if hasattr(ctx.ports.c2, "criteria") else None
        crit = mp_crit if mp_crit is not None else c2_crit
        roe_block = engagement_reason(
            crit, tgt.target_id, entity_pb2.SIDE_RED, tgt.lat_deg, tgt.lon_deg
        )

        # Stand-off 발사 조건: 적 방공 WEZ 바깥(dist > sam_wez_m) & 아군 무장 WEZ 이내(dist <= r_release) & 재밍 창 활성 & 기수 정렬(<= 40 deg)
        in_standoff_window = (dist > self.sam_wez_m) and (dist <= r_release)
        nose_aligned = abs(wrap_pi_s(brg_to_tgt - own_hdg)) <= math.radians(40.0)
        can_fire = (
            bool(self.weapon_id)
            and stores > 0
            and jam_ok
            and in_standoff_window
            and nose_aligned
            and not roe_block
            and (now_s - self._last_launch_s >= 3.0)
        )

        if can_fire:
            ctx.ports.ms.command(ms_pb2.StrikeCommand(payload_id=self.weapon_id, target_id=tgt.target_id))
            self._launched_count += 1
            self._last_launch_s = now_s
            self._in_flight_weapon = f"wpn-{ctx.entity_id}-{self._launched_count:02d}"
            self._breakaway_hdg = wrap_pi_s(brg_to_tgt + math.pi)
            self.state = "BREAKAWAY"
            self._send_p2p_algo(
                ctx,
                SEAD_STRIKE_TOPIC,
                {
                    "sender": ctx.entity_id,
                    "target_id": tgt.target_id,
                    "weapon_entity": self._in_flight_weapon,
                    "state": "launched",
                    "sim_time_s": round(now_s, 3),
                },
            )
            self._send_hsa(ctx, self._breakaway_hdg, self.cruise_speed_mps + 25.0, self.cruise_alt_m)
            return

        # 발사 전 접근 또는 재밍 창 대기(적 방공 WEZ 외곽 유지)
        if not jam_ok or dist <= self.sam_wez_m + 1500.0:
            self.state = "HOLD_OUTSIDE_WEZ"
            hdg = _orbit_heading(olat, olon, tgt.lat_deg, tgt.lon_deg, max(self.sam_wez_m + 3000.0, r_release * 0.85))
            self._send_hsa(ctx, hdg, self.cruise_speed_mps, self.cruise_alt_m)
        elif in_standoff_window and not nose_aligned:
            self.state = "ALIGN_LAUNCH"
            self._send_hsa(ctx, brg_to_tgt, self.cruise_speed_mps, self.cruise_alt_m)
        else:
            self.state = "INGRESS"
            self._send_hsa(ctx, brg_to_tgt, self.cruise_speed_mps, self.cruise_alt_m)

    def _step_isr_bda(self, ctx: AgentContext, olat: float, olon: float, now_s: float) -> None:
        tgt = self._select_target(olat, olon)
        if tgt is None:
            self.state = "BDA_COMPLETE" if self._target_destroyed else "SEARCH"
            self._send_hsa(ctx, 0.0, self.cruise_speed_mps * 0.8, self.cruise_alt_m)
            return

        # EO/IR 센서 지향 및 관측 궤도 유지
        if not self.camera_id:
            self.camera_id = first_payload(ctx, "camera")
        if self.camera_id:
            if not self._sensor_on or self._sensor_target != tgt.target_id:
                ctx.ports.ms.command(
                    ms_pb2.SensorCommand(
                        payload_id=self.camera_id,
                        enable=True,
                        pointing=ms_pb2.GimbalPointing(
                            geo_point=common_pb2.Geodetic(
                                lat_deg=tgt.lat_deg, lon_deg=tgt.lon_deg, alt_m=tgt.alt_m
                            )
                        ),
                    )
                )
                self._sensor_on = True
                self._sensor_target = tgt.target_id

        hdg = _orbit_heading(olat, olon, tgt.lat_deg, tgt.lon_deg, self.isr_orbit_m, cw=False)
        self._send_hsa(ctx, hdg, self.cruise_speed_mps * 0.85, self.cruise_alt_m)

        # 탐지된 표적을 P2P TrackShare로 2 Hz 공유
        now_us = _now_us(ctx)
        if tgt.target_id in self._direct_det_ids and now_us - self._last_track_tx_us >= 500_000:
            self._last_track_tx_us = now_us
            if hasattr(ctx.ports.p2p, "send"):
                ctx.ports.p2p.send(
                    p2p_pb2.TrackShare(
                        track_id=tgt.target_id,
                        target_id=tgt.target_id,
                        position=common_pb2.Geodetic(
                            lat_deg=tgt.lat_deg, lon_deg=tgt.lon_deg, alt_m=tgt.alt_m
                        ),
                    )
                )

        # 탄착 후 BDA 판정
        if self._impact_seen_s is not None and not self._bda_sent_for_impact:
            self.state = "BDA_ASSESS"
            if tgt.target_id in self._direct_det_ids:
                self._last_seen_after_impact_s = now_s
            elapsed = now_s - self._impact_seen_s
            if elapsed >= self.bda_delay_s:
                self._bda_sent_for_impact = True
                still_alive = (tgt.target_id in self._direct_det_ids) or (
                    self._last_seen_after_impact_s >= self._impact_seen_s + 0.2 * self.bda_delay_s
                )
                if still_alive:
                    self.state = "BDA_RETARGET"
                    self._send_p2p_algo(
                        ctx,
                        SEAD_BDA_TOPIC,
                        {
                            "sender": ctx.entity_id,
                            "target_id": tgt.target_id,
                            "status": "alive",
                            "lat": tgt.lat_deg,
                            "lon": tgt.lon_deg,
                            "alt": tgt.alt_m,
                            "sim_time_s": round(now_s, 3),
                        },
                    )
                    reattack_task = c2_pb2.TaskCommand(
                        task_id=f"sead-reattack-{tgt.target_id}-{ctx.frame}",
                        strike=c2_pb2.StrikeTask(
                            target_id=tgt.target_id,
                            weapon_type=self.weapon_type,
                            aim_point=common_pb2.Geodetic(
                                lat_deg=tgt.lat_deg, lon_deg=tgt.lon_deg, alt_m=tgt.alt_m
                            ),
                        ),
                    )
                    send_plan_modification_request(
                        ctx,
                        "AUTO_RETARGET",
                        f"SEAD BDA target {tgt.target_id} alive after impact; reattack requested",
                        added_tasks=[reattack_task],
                    )
                    self._bda_pmr_count += 1
                    self._impact_seen_s = None
                else:
                    self._target_destroyed = True
                    self.state = "BDA_COMPLETE"
                    self._send_p2p_algo(
                        ctx,
                        SEAD_BDA_TOPIC,
                        {
                            "sender": ctx.entity_id,
                            "target_id": tgt.target_id,
                            "status": "destroyed",
                            "sim_time_s": round(now_s, 3),
                        },
                    )
        else:
            self.state = "ISR_TRACKING" if tgt.target_id in self._direct_det_ids else "ISR_SEARCH"

    def on_step(self, ctx: AgentContext, dt_s: float = 0.02) -> None:
        nav = ctx.ports.vi.nav()
        if nav is None:
            return
        now_us = _now_us(ctx)
        now_s = now_us * 1e-6
        k = nav.kinematics
        olat, olon = k.position.lat_deg, k.position.lon_deg

        # 2 Hz P2P PeerStatus 송신
        if now_us - self._last_p2p_us >= 500_000:
            self._last_p2p_us = now_us
            if hasattr(ctx.ports.p2p, "send"):
                ctx.ports.p2p.send(peer_status(nav, self.group))

        self._ingest_l1_inputs(ctx, now_s)

        if self.role == "ea_jammer":
            self._step_ea_jammer(ctx, olat, olon, now_s)
        elif self.role == "isr_bda":
            self._step_isr_bda(ctx, olat, olon, now_s)
        else:
            vn, ve = k.velocity_ned_mps.x, k.velocity_ned_mps.y
            own_hdg = math.atan2(ve, vn) if math.hypot(vn, ve) > 1.0 else 0.0
            self._step_sead_shooter(ctx, olat, olon, own_hdg, now_s)

        ctx.ports.md.record("sead_role", self.role)
        ctx.ports.md.record("sead_state", self.state)
        ctx.ports.md.record("jam_window_active", 1.0 if self._jam_window_active or self._jam_enabled else 0.0)
        ctx.ports.md.record("sead_launched", float(self._launched_count))
        ctx.ports.md.record("bda_pmr_count", float(self._bda_pmr_count))

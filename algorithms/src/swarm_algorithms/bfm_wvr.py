"""WVR 1:1 · 2:2 · 4:4 공중교전 BFM MA 플러그인: `bfm_rule` (FSM+BT) & `bfm_rl` (순수 NumPy RL/MAPPO).

- IMP-AGT-091 (`bfm_rule`), IMP-AGT-092 (`bfm_rl` 1:1), IMP-AGT-093 (`bfm_rl` 2:2/4:4 MAPPO + `preferred_circle`),
  DEC-013 (A-GRA L1 경계 엄수).
- L1 포트(VI, MS, P2P, MD)만 사용하며, PyTorch 없이 순수 NumPy로 50 Hz 결정론적 추론을 수행한다.
- 적기 위치·속도는 `ctx.ports.ms.detections()` 및 `ctx.ports.p2p.inbox()`(`TrackShare`)로만,
  아군 윙맨 상태는 `ctx.ports.p2p.inbox()`(`PeerStatus`)로만 수신한다.
- 기동 명령은 `ctx.ports.vi.command(FlightCommand(hsa=...))`, 기총 발사는 `ctx.ports.ms.command(StrikeCommand)`로 발행한다.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from swarm.v1 import common_pb2, entity_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_api import AgentContext, MissionAutonomy, ParamDef, ParamLayer
from swarm_api.geo import G_MPS2, ned_offset_s, wrap_pi_s

from .cbf_rta import L1CbfConfig, L1CbfSafetyFilter, L1TrackState
from .common import CommandIds, first_payload

_B, _D, _G = ParamLayer.BEHAVIOR, ParamLayer.DECISION, ParamLayer.GUIDANCE
DEG2RAD = math.pi / 180.0
RAD2DEG = 180.0 / math.pi
_WEIGHTS_DIR = Path(__file__).resolve().parent / "weights"
_VALID_ALGOS = ("sac", "trpo", "ppo", "mappo_2v2", "mappo_4v4")
_VALID_CIRCLES = ("two_circle", "one_circle", "vertical")
_MULTI_OBS_DIM = 36


@dataclass
class _TargetTrack:
    target_id: str
    lat_deg: float
    lon_deg: float
    alt_m: float
    vn: float
    ve: float
    vd: float
    sim_time_us: int


@dataclass
class _PeerTrack:
    peer_id: str
    lat_deg: float
    lon_deg: float
    alt_m: float
    vn: float
    ve: float
    vd: float
    sim_time_us: int


def _quat_nose_ned(qw: float, qx: float, qy: float, qz: float) -> np.ndarray:
    """동체 기수(+x_b) 단위벡터를 NED로 변환한다."""
    if abs(qw) + abs(qx) + abs(qy) + abs(qz) < 1e-9:
        return np.array([1.0, 0.0, 0.0], dtype=float)
    r00 = 1.0 - 2.0 * (qy * qy + qz * qz)
    r10 = 2.0 * (qx * qy + qw * qz)
    r20 = 2.0 * (qx * qz - qw * qy)
    v = np.array([r00, r10, r20], dtype=float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else np.array([1.0, 0.0, 0.0], dtype=float)


def _quat_roll(qw: float, qx: float, qy: float, qz: float) -> float:
    return math.atan2(2.0 * (qw * qx + qy * qz), 1.0 - 2.0 * (qx * qx + qy * qy))


def _unit(v: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else fallback.copy()


def _angle(u: np.ndarray, v: np.ndarray) -> float:
    return math.acos(float(np.clip(np.dot(u, v), -1.0, 1.0)))


def _rel_az_el(chi: float, gamma: float, los: np.ndarray) -> tuple[float, float]:
    c_chi, s_chi = math.cos(chi), math.sin(chi)
    c_gam, s_gam = math.cos(gamma), math.sin(gamma)
    x0 = np.array([c_gam * c_chi, c_gam * s_chi, -s_gam])
    y0 = np.array([-s_chi, c_chi, 0.0])
    z0 = np.array([s_gam * c_chi, s_gam * s_chi, c_gam])
    lx = float(np.dot(los, x0))
    ly = float(np.dot(los, y0))
    lz = float(-np.dot(los, z0))
    return math.atan2(ly, lx), math.atan2(lz, math.hypot(lx, ly))


def _compute_geometry(
    own_lat: float,
    own_lon: float,
    own_alt: float,
    own_vel: np.ndarray,
    own_nose: np.ndarray,
    tgt: _TargetTrack,
) -> dict[str, float | np.ndarray]:
    """L1 항법·탐지 좌표로 Shaw(1985) WVR 기하학 및 장세아(2012) J_lambda 산출."""
    dn, de = ned_offset_s(own_lat, own_lon, tgt.lat_deg, tgt.lon_deg)
    dd = -(tgt.alt_m - own_alt)
    rel = np.array([dn, de, dd], dtype=float)
    rng = float(np.linalg.norm(rel))
    los = _unit(rel, np.array([1.0, 0.0, 0.0]))

    tgt_vel = np.array([tgt.vn, tgt.ve, tgt.vd], dtype=float)
    own_vu = _unit(own_vel, own_nose)
    tgt_vu = _unit(tgt_vel, los)
    own_nu = _unit(own_nose, own_vu)

    aa = _angle(tgt_vu, los)
    ata = _angle(own_nu, los)
    ata_tgt = _angle(tgt_vu, -los)
    hca = _angle(own_vu, tgt_vu)
    closing = float(np.dot(own_vel - tgt_vel, los))
    j_lambda = 50.0 * (1.0 - (ata * RAD2DEG) / 180.0) + 50.0 * (1.0 - (aa * RAD2DEG) / 180.0)

    return {
        "rel": rel,
        "los": los,
        "range_m": rng,
        "closing_mps": closing,
        "aa_rad": aa,
        "ata_rad": ata,
        "ata_tgt_rad": ata_tgt,
        "hca_rad": hca,
        "j_lambda": j_lambda,
        "tgt_vel": tgt_vel,
    }


def _find_gun_payload(ctx: AgentContext) -> str:
    """StoreLoadout(L1 MS 포트)에서 기총 스테이션 ID를 찾는다."""
    gid = first_payload(ctx, "gun_20mm")
    if gid:
        return gid
    for s in ctx.ports.ms.loadout().stores:
        if "gun" in s.type.lower() or "gun" in s.id.lower():
            return s.id
    return ""


def _gun_ammo_fraction(ctx: AgentContext, gun_id: str) -> float:
    if not gun_id:
        return 1.0
    for s in ctx.ports.ms.loadout().stores:
        if s.id == gun_id:
            return max(0.0, min(1.0, float(s.count) / 511.0))
    return 1.0


class _BfmBaseMA(MissionAutonomy):
    """공통 L1 센서/트랙·P2P 윙맨 관리·기총 발사·HSA 명령 발행 기반 클래스."""

    def _init_common(self, ctx: AgentContext) -> None:
        self.ctx = ctx
        self.ids = CommandIds()
        self.camera_id = first_payload(ctx, "camera")
        self.gun_id = _find_gun_payload(ctx)
        self._tracks: dict[str, _TargetTrack] = {}
        self._peers: dict[str, _PeerTrack] = {}
        self._last_fire_us: int = -10_000_000
        self._last_peer_tx_us: int = -10_000_000
        self._sensor_on = False
        self._sensor_target = ""
        self._own_side = ctx.spec.side if hasattr(ctx, "spec") and ctx.spec is not None else entity_pb2.SIDE_UNSPECIFIED
        self._cbf = L1CbfSafetyFilter(L1CbfConfig())
        self.cbf_enabled = True
        self.last_cbf_reason = "none"

    def _apply_cbf_hsa(
        self,
        ctx: AgentContext,
        olat: float,
        olon: float,
        oalt: float,
        own_vel: np.ndarray,
        nom_hdg: float,
        nom_spd: float,
        nom_alt: float,
        nom_fire: bool,
        enemies: list[_TargetTrack],
        peers: list[_PeerTrack],
        hard_deck_m: float,
    ) -> tuple[float, float, float, bool]:
        """IMP-AGT-099 (DEC-013): L1 트랙(Detection/TrackShare/PeerStatus) 전용 3대 CBF 안전 필터."""
        if not self.cbf_enabled:
            self.last_cbf_reason = "none"
            ctx.ports.md.record("cbf_intervened", 0.0)
            ctx.ports.md.record("cbf_reason", "none")
            return nom_hdg, nom_spd, nom_alt, nom_fire
        others: list[L1TrackState] = [
            L1TrackState(e.target_id, e.lat_deg, e.lon_deg, e.alt_m, e.vn, e.ve, e.vd)
            for e in enemies
        ]
        others.extend(
            L1TrackState(p.peer_id, p.lat_deg, p.lon_deg, p.alt_m, p.vn, p.ve, p.vd)
            for p in peers
        )
        dec = self._cbf.filter_hsa(
            own_id=ctx.entity_id,
            own_lat=olat,
            own_lon=olon,
            own_alt=oalt,
            own_vel_ned=own_vel,
            nom_heading_rad=nom_hdg,
            nom_speed_mps=nom_spd,
            nom_alt_m=nom_alt,
            nom_fire=nom_fire,
            other_tracks=others,
            hard_deck_m=hard_deck_m,
        )
        self.last_cbf_reason = dec.reason
        ctx.ports.md.record("cbf_intervened", 1.0 if dec.intervened else 0.0)
        ctx.ports.md.record("cbf_reason", dec.reason)
        return dec.heading_rad, dec.speed_mps, dec.alt_m, dec.fire

    @staticmethod
    def _now_us(ctx: AgentContext) -> int:
        v = getattr(ctx, "sim_time_us", None)
        return int(v) if v is not None else round(float(ctx.sim_time_s) * 1_000_000)

    def _broadcast_p2p_state(self, ctx: AgentContext, nav: vi_pb2.NavigationReport) -> None:
        """5 Hz 주기로 아군 P2P PeerStatus 및 최근 탐지 TrackShare를 송신한다."""
        now_us = self._now_us(ctx)
        if now_us - self._last_peer_tx_us < 200_000:
            return
        self._last_peer_tx_us = now_us
        if not hasattr(ctx.ports.p2p, "send"):
            return
        k = nav.kinematics
        peer_msg = p2p_pb2.PeerStatus(
            kinematics=entity_pb2.KinematicState(
                position=k.position,
                velocity_ned_mps=k.velocity_ned_mps,
                attitude=k.attitude,
            )
        )
        ctx.ports.p2p.send(peer_msg)

    def _update_tracks_and_peers(
        self, ctx: AgentContext, stale_s: float
    ) -> tuple[list[_TargetTrack], list[_PeerTrack]]:
        """L1 MS detections + P2P inbox(TrackShare, PeerStatus)로 적기·아군 트랙을 갱신·거리순 정렬한다."""
        now_us = self._now_us(ctx)
        for d in ctx.ports.ms.detections():
            if d.target_id == ctx.entity_id:
                continue
            if self._own_side and d.side == self._own_side:
                self._peers[d.target_id] = _PeerTrack(
                    peer_id=d.target_id,
                    lat_deg=d.position.lat_deg,
                    lon_deg=d.position.lon_deg,
                    alt_m=d.position.alt_m,
                    vn=d.velocity_ned_mps.x,
                    ve=d.velocity_ned_mps.y,
                    vd=d.velocity_ned_mps.z,
                    sim_time_us=now_us,
                )
                continue
            self._tracks[d.target_id] = _TargetTrack(
                target_id=d.target_id,
                lat_deg=d.position.lat_deg,
                lon_deg=d.position.lon_deg,
                alt_m=d.position.alt_m,
                vn=d.velocity_ned_mps.x,
                ve=d.velocity_ned_mps.y,
                vd=d.velocity_ned_mps.z,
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
                self._tracks[tid] = _TargetTrack(
                    target_id=tid,
                    lat_deg=msg.position.lat_deg,
                    lon_deg=msg.position.lon_deg,
                    alt_m=msg.position.alt_m,
                    vn=msg.velocity_ned_mps.x,
                    ve=msg.velocity_ned_mps.y,
                    vd=msg.velocity_ned_mps.z,
                    sim_time_us=now_us,
                )
            elif isinstance(msg, p2p_pb2.PeerStatus):
                pid = msg.header.source
                if not pid or pid == ctx.entity_id:
                    continue
                pk = msg.kinematics
                self._peers[pid] = _PeerTrack(
                    peer_id=pid,
                    lat_deg=pk.position.lat_deg,
                    lon_deg=pk.position.lon_deg,
                    alt_m=pk.position.alt_m,
                    vn=pk.velocity_ned_mps.x,
                    ve=pk.velocity_ned_mps.y,
                    vd=pk.velocity_ned_mps.z,
                    sim_time_us=now_us,
                )

        cutoff = now_us - int(stale_s * 1e6)
        self._tracks = {k: v for k, v in self._tracks.items() if v.sim_time_us >= cutoff}
        self._peers = {k: v for k, v in self._peers.items() if v.sim_time_us >= cutoff}

        nav = ctx.ports.vi.nav()
        if nav is None:
            return (
                [self._tracks[k] for k in sorted(self._tracks)],
                [self._peers[k] for k in sorted(self._peers)],
            )

        olat = nav.kinematics.position.lat_deg
        olon = nav.kinematics.position.lon_deg
        oalt = nav.kinematics.position.alt_m

        def _dist(lat: float, lon: float, alt: float) -> float:
            dn, de = ned_offset_s(olat, olon, lat, lon)
            return math.hypot(dn, de, alt - oalt)

        sorted_enemies = sorted(
            self._tracks.values(),
            key=lambda t: (_dist(t.lat_deg, t.lon_deg, t.alt_m), t.target_id),
        )
        sorted_peers = sorted(
            self._peers.values(),
            key=lambda p: (_dist(p.lat_deg, p.lon_deg, p.alt_m), p.peer_id),
        )
        return sorted_enemies, sorted_peers

    def _update_tracks(self, ctx: AgentContext, stale_s: float) -> _TargetTrack | None:
        enemies, _ = self._update_tracks_and_peers(ctx, stale_s)
        return enemies[0] if enemies else None

    def _point_sensor(self, ctx: AgentContext, tgt: _TargetTrack | None) -> None:
        if not self.camera_id:
            return
        if tgt is not None:
            if not self._sensor_on or self._sensor_target != tgt.target_id:
                ctx.ports.ms.command(
                    ms_pb2.SensorCommand(
                        payload_id=self.camera_id,
                        enable=True,
                        pointing=ms_pb2.GimbalPointing(track_entity=tgt.target_id),
                    )
                )
                self._sensor_on = True
                self._sensor_target = tgt.target_id
        elif not self._sensor_on:
            ctx.ports.ms.command(
                ms_pb2.SensorCommand(
                    payload_id=self.camera_id,
                    enable=True,
                    pointing=ms_pb2.GimbalPointing(az_el_deg=common_pb2.Vec3(x=0.0, y=0.0, z=0.0)),
                )
            )
            self._sensor_on = True
            self._sensor_target = ""

    def _send_hsa(self, ctx: AgentContext, heading_rad: float, speed_mps: float, alt_m: float, hard_deck_m: float) -> None:
        hdg_deg = (heading_rad * RAD2DEG) % 360.0
        safe_alt = max(hard_deck_m + 150.0, min(18000.0, alt_m))
        safe_spd = max(70.0, min(650.0, speed_mps))
        cmd = vi_pb2.FlightCommand(
            command_id=f"{ctx.entity_id}-bfm-hsa",
            hsa=vi_pb2.HsaCommand(heading_deg=hdg_deg, speed_mps=safe_spd, altitude_m=safe_alt),
        )
        ctx.ports.vi.command(cmd)

    def _maybe_fire_gun(
        self, ctx: AgentContext, tgt: _TargetTrack, rng: float, ata_deg: float, wez_r_max: float, wez_cone_deg: float
    ) -> bool:
        if not self.gun_id:
            self.gun_id = _find_gun_payload(ctx)
        if not self.gun_id:
            return False
        if rng <= wez_r_max and ata_deg <= wez_cone_deg + 1.0:
            now_us = self._now_us(ctx)
            if now_us - self._last_fire_us >= 200_000:
                ctx.ports.ms.command(ms_pb2.StrikeCommand(payload_id=self.gun_id, target_id=tgt.target_id))
                self._last_fire_us = now_us
            return True
        return False


class BfmRuleMA(_BfmBaseMA):
    """규칙 기반 4-상태 FSM + 결정론적 BT WVR BFM MA (`bfm_rule`, IMP-AGT-091, IMP-AGT-093)."""

    PARAMS = (
        ParamDef("corner_speed_mps", 230.0, _B, "m/s", 120.0, 350.0, "목표 코너 속도"),
        ParamDef("preferred_circle", "two_circle", _B, "",
                 description="선호 전술 성향 (two_circle: F-16 Rate | one_circle: F/A-18 Radius | vertical: F-15 Energy)",
                 choices=_VALID_CIRCLES),
        ParamDef("hard_deck_m", 304.8, _B, "m", 100.0, 3000.0, "최저 안전 고도"),
        ParamDef("wez_r_max_m", 610.0, _D, "m", 150.0, 2000.0, "기총 WEZ 최대 사거리 (jang_2012: 610 m)"),
        ParamDef("wez_cone_deg", 5.0, _D, "deg", 1.0, 20.0, "기총 WEZ 반각 (jang_2012: 5 deg)"),
        ParamDef("track_stale_s", 5.0, _D, "s", 0.5, 60.0, "표적 트랙 만료 시간"),
        ParamDef("search_heading_deg", 0.0, _G, "deg", -360.0, 360.0, "표적 미탐지 시 수색 침로"),
        ParamDef("cbf_enabled", True, _G, "", description="RL-CBF 3대 안전 필터(Hard Deck/실속/MAC) 활성 여부 (IMP-AGT-099)"),
    )

    def on_init(self, ctx: AgentContext) -> None:
        self._init_common(ctx)
        self._load_params(ctx)
        self.bfm_state = "NEUTRAL"
        self.sub_maneuver = "search"
        self._dwell_s = 0.0

    def _load_params(self, ctx: AgentContext) -> None:
        p = ctx.params
        self.corner_speed_mps = float(p.get("corner_speed_mps", 230.0))
        pc = str(p.get("preferred_circle", "two_circle"))
        self.preferred_circle = pc if pc in _VALID_CIRCLES else "two_circle"
        self.hard_deck_m = float(p.get("hard_deck_m", 304.8))
        self.wez_r_max_m = float(p.get("wez_r_max_m", 610.0))
        self.wez_cone_deg = float(p.get("wez_cone_deg", 5.0))
        self.track_stale_s = float(p.get("track_stale_s", 5.0))
        self.search_heading_rad = math.radians(float(p.get("search_heading_deg", 0.0)))
        self.cbf_enabled = bool(p.get("cbf_enabled", True))

    def on_params(self, ctx: AgentContext, changed: dict) -> None:
        self._load_params(ctx)

    def on_step(self, ctx: AgentContext, dt_s: float = 0.02) -> None:
        nav = ctx.ports.vi.nav()
        if nav is None:
            return
        self._broadcast_p2p_state(ctx, nav)
        k = nav.kinematics
        olat, olon, oalt = k.position.lat_deg, k.position.lon_deg, k.position.alt_m
        own_vel = np.array([k.velocity_ned_mps.x, k.velocity_ned_mps.y, k.velocity_ned_mps.z], dtype=float)
        own_nose = _quat_nose_ned(k.attitude.w, k.attitude.x, k.attitude.y, k.attitude.z)
        chi = math.atan2(own_vel[1], own_vel[0]) if math.hypot(own_vel[0], own_vel[1]) > 1.0 else self.search_heading_rad

        enemies, peers = self._update_tracks_and_peers(ctx, self.track_stale_s)
        tgt = enemies[0] if enemies else None
        self._point_sensor(ctx, tgt)

        if tgt is None:
            self.bfm_state = "NEUTRAL"
            self.sub_maneuver = "search"
            hdg_c, spd_c, alt_c, _ = self._apply_cbf_hsa(
                ctx, olat, olon, oalt, own_vel,
                self.search_heading_rad, self.corner_speed_mps, max(oalt, 2500.0), False,
                enemies, peers, self.hard_deck_m,
            )
            self._send_hsa(ctx, hdg_c, spd_c, alt_c, self.hard_deck_m)
            return

        g = _compute_geometry(olat, olon, oalt, own_vel, own_nose, tgt)
        rng = float(g["range_m"])
        aa_deg = float(g["aa_rad"]) * RAD2DEG
        ata_deg = float(g["ata_rad"]) * RAD2DEG
        ata_t_deg = float(g["ata_tgt_rad"]) * RAD2DEG
        vc = float(g["closing_mps"])
        los = g["los"]
        tgt_vel = g["tgt_vel"]

        # 4-상태 FSM 전이 (히스테리시스 + 최소 체류 0.5 s)
        self._dwell_s += dt_s
        if self._dwell_s >= 0.5:
            prev = self.bfm_state
            if self.bfm_state == "NEUTRAL":
                if aa_deg < 60.0 and ata_deg < 65.0 and rng < 4500.0:
                    self.bfm_state = "OFFENSIVE"
                elif aa_deg > 120.0 and ata_t_deg < 45.0 and rng < 3200.0:
                    self.bfm_state = "DEFENSIVE"
            elif self.bfm_state == "OFFENSIVE":
                if aa_deg > 125.0 and ata_t_deg < 45.0 and rng < 3000.0:
                    self.bfm_state = "DEFENSIVE"
                elif rng > 5500.0 or (aa_deg > 75.0 and ata_deg > 80.0):
                    self.bfm_state = "NEUTRAL"
            elif self.bfm_state == "DEFENSIVE":
                if aa_deg < 55.0 and ata_deg < 55.0 and rng < 4000.0:
                    self.bfm_state = "OFFENSIVE"
                elif rng > 3800.0 or ata_t_deg > 80.0:
                    self.bfm_state = "NEUTRAL"
            if self.bfm_state != prev:
                self._dwell_s = 0.0

        los_hdg = math.atan2(float(los[1]), float(los[0]))
        tgt_spd = max(120.0, float(np.linalg.norm(tgt_vel)))
        tgt_alt = tgt.alt_m

        if self.bfm_state == "OFFENSIVE":
            if rng < 750.0 and vc > 65.0:
                self.sub_maneuver = "high_yoyo"
                hdg_c, spd_c, alt_c = los_hdg, max(165.0, tgt_spd), tgt_alt + 350.0
            elif rng > 1500.0 and float(np.linalg.norm(own_vel)) < self.corner_speed_mps - 20.0 and oalt > 1400.0:
                self.sub_maneuver = "low_yoyo"
                hdg_c, spd_c, alt_c = los_hdg, self.corner_speed_mps + 25.0, tgt_alt - 250.0
            elif self.preferred_circle == "vertical" and rng > 900.0 and oalt < tgt_alt + 450.0:
                self.sub_maneuver = "vertical_yoyo"
                hdg_c, spd_c, alt_c = los_hdg, min(295.0, self.corner_speed_mps + 35.0), tgt_alt + 520.0
            else:
                self.sub_maneuver = "gun_pursuit"
                v_match = max(150.0, min(285.0, tgt_spd + max(-35.0, min(45.0, 0.08 * (rng - 420.0)))))
                if self.preferred_circle == "one_circle" and rng < 1200.0:
                    v_match = min(v_match, 185.0)
                hdg_c, spd_c, alt_c = los_hdg, v_match, tgt_alt
        elif self.bfm_state == "DEFENSIVE":
            y0 = np.array([-math.sin(chi), math.cos(chi), 0.0])
            turn_sign = 1.0 if float(np.dot(los, y0)) >= 0.0 else -1.0
            self.sub_maneuver = "break_turn" if rng < 1400.0 else "defensive_turn"
            hdg_c = wrap_pi_s(chi + turn_sign * 0.55 * math.pi)
            spd_c = 175.0 if self.preferred_circle == "one_circle" else self.corner_speed_mps
            alt_c = max(self.hard_deck_m + 350.0, oalt - 200.0 if oalt > 2200.0 else oalt + 150.0)
        else:
            if self.preferred_circle == "one_circle":
                self.sub_maneuver = "one_circle_radius"
                hdg_c, spd_c, alt_c = los_hdg, min(190.0, self.corner_speed_mps), tgt_alt
            elif self.preferred_circle == "vertical":
                self.sub_maneuver = "vertical_energy"
                hdg_c, spd_c, alt_c = los_hdg, min(280.0, self.corner_speed_mps + 25.0), tgt_alt + 450.0
            else:
                self.sub_maneuver = "two_circle_merge"
                hdg_c, spd_c, alt_c = los_hdg, self.corner_speed_mps, tgt_alt

        hdg_c, spd_c, alt_c, allow_fire = self._apply_cbf_hsa(
            ctx, olat, olon, oalt, own_vel,
            hdg_c, spd_c, alt_c, True,
            enemies, peers, self.hard_deck_m,
        )
        self._send_hsa(ctx, hdg_c, spd_c, alt_c, self.hard_deck_m)
        if allow_fire:
            self._maybe_fire_gun(ctx, tgt, rng, ata_deg, self.wez_r_max_m, self.wez_cone_deg)
        ctx.ports.md.record("bfm_state", self.bfm_state)
        ctx.ports.md.record("preferred_circle", self.preferred_circle)
        ctx.ports.md.record("j_lambda", float(g["j_lambda"]))
        ctx.ports.md.record("range_m", rng)


class _NumpyPolicy:
    """순수 NumPy `.npz` 체크포인트(SAC/TRPO/PPO/MAPPO 공용) 결정론적 추론기."""

    def __init__(self, path: Path) -> None:
        data = np.load(path, allow_pickle=False)
        self.meta: dict = json.loads(str(data["metadata_json"].item()))
        self.w1 = np.asarray(data["actor_w1"], dtype=np.float64)
        self.b1 = np.asarray(data["actor_b1"], dtype=np.float64)
        self.w2 = np.asarray(data["actor_w2"], dtype=np.float64)
        self.b2 = np.asarray(data["actor_b2"], dtype=np.float64)
        self.w3 = np.asarray(data["actor_w3"], dtype=np.float64)
        self.b3 = np.asarray(data["actor_b3"], dtype=np.float64)
        self.obs_mean = np.asarray(data["obs_mean"], dtype=np.float64)
        self.obs_std = np.sqrt(np.maximum(np.asarray(data["obs_var"], dtype=np.float64), 1e-6) + 1e-8)
        self.obs_dim = int(self.w1.shape[0])

    def predict(self, raw_obs: np.ndarray) -> np.ndarray:
        x = np.clip((np.asarray(raw_obs, dtype=np.float64) - self.obs_mean) / self.obs_std, -5.0, 5.0)
        h1 = np.tanh(x @ self.w1 + self.b1)
        h2 = np.tanh(h1 @ self.w2 + self.b2)
        return np.tanh(h2 @ self.w3 + self.b3)


class BfmRlMA(_BfmBaseMA):
    """순수 NumPy RL(`.npz`: SAC / TRPO / PPO / MAPPO 2v2·4v4) WVR BFM MA (`bfm_rl`, IMP-AGT-092, IMP-AGT-093)."""

    PARAMS = (
        ParamDef("policy_algo", "sac", _D, "",
                 description="내장 체크포인트 알고리즘 (sac | trpo | ppo | mappo_2v2 | mappo_4v4)",
                 choices=_VALID_ALGOS),
        ParamDef("weights_path", "", _D, "", description="외부 .npz 체크포인트 경로 (비어 있으면 내장 weights 사용)"),
        ParamDef("hard_deck_m", 304.8, _B, "m", 100.0, 3000.0, "최저 안전 고도"),
        ParamDef("wez_r_max_m", 610.0, _D, "m", 150.0, 2000.0, "기총 WEZ 최대 사거리"),
        ParamDef("wez_cone_deg", 5.0, _D, "deg", 1.0, 20.0, "기총 WEZ 반각"),
        ParamDef("track_stale_s", 5.0, _D, "s", 0.5, 60.0, "표적 트랙 만료 시간"),
        ParamDef("search_heading_deg", 0.0, _G, "deg", -360.0, 360.0, "표적 미탐지 시 수색 침로"),
        ParamDef("cbf_enabled", True, _G, "", description="RL-CBF 3대 안전 필터(Hard Deck/실속/MAC) 활성 여부 (IMP-AGT-099)"),
    )

    def on_init(self, ctx: AgentContext) -> None:
        self._init_common(ctx)
        self._policy: _NumpyPolicy | None = None
        self._loaded_path = ""
        self._load_params(ctx)

    def _resolve_weights_path(self) -> Path:
        if self.weights_path:
            return Path(self.weights_path)
        algo = self.policy_algo if self.policy_algo in _VALID_ALGOS else "sac"
        return _WEIGHTS_DIR / f"bfm_{algo}_jang2012.npz"

    def _load_params(self, ctx: AgentContext) -> None:
        p = ctx.params
        self.policy_algo = str(p.get("policy_algo", "sac"))
        self.weights_path = str(p.get("weights_path", ""))
        self.hard_deck_m = float(p.get("hard_deck_m", 304.8))
        self.wez_r_max_m = float(p.get("wez_r_max_m", 610.0))
        self.wez_cone_deg = float(p.get("wez_cone_deg", 5.0))
        self.track_stale_s = float(p.get("track_stale_s", 5.0))
        self.search_heading_rad = math.radians(float(p.get("search_heading_deg", 0.0)))
        self.cbf_enabled = bool(p.get("cbf_enabled", True))

        target_path = self._resolve_weights_path()
        if str(target_path) != self._loaded_path:
            self._policy = _NumpyPolicy(target_path)
            self._loaded_path = str(target_path)

    def on_params(self, ctx: AgentContext, changed: dict) -> None:
        self._load_params(ctx)

    def _build_multi_obs_36d(
        self,
        ctx: AgentContext,
        olat: float,
        olon: float,
        oalt: float,
        va: float,
        chi: float,
        gamma: float,
        mu: float,
        mach: float,
        own_vel: np.ndarray,
        own_nose: np.ndarray,
        enemies: list[_TargetTrack],
        peers: list[_PeerTrack],
    ) -> np.ndarray:
        """L1 포트 전용 CTDE 36D 분산 관측 조립 (2v2 / 4v4 MAPPO 공용).

        - Own (9D): alt, va, gamma, mu, nz, mach, health(1.0), ammo_frac, alive_diff
        - Nearest K=2 enemies (2 x 10D = 20D): zero-padding + 존재 마스크
        - Nearest M=1 wingman (1 x 7D = 7D): zero-padding + 존재 마스크 + 피격 위협 플래그
        """
        obs = np.zeros(_MULTI_OBS_DIM, dtype=np.float32)
        ammo_frac = _gun_ammo_fraction(ctx, self.gun_id)
        n_allies_est = 1 + len(peers)
        n_enemies_est = max(1, len(enemies))
        alive_diff = float(n_allies_est - len(enemies)) / float(max(n_allies_est, n_enemies_est))

        obs[0:9] = [
            oalt / 10000.0,
            va / 350.0,
            gamma / (0.5 * math.pi),
            mu / math.pi,
            1.0 / 9.0,
            mach / 2.0,
            1.0,
            ammo_frac,
            max(-1.0, min(1.0, alive_diff)),
        ]

        # 최근접 적기 K=2대 (slot 9..28)
        for k_idx in range(min(2, len(enemies))):
            e = enemies[k_idx]
            g = _compute_geometry(olat, olon, oalt, own_vel, own_nose, e)
            rel_az, rel_el = _rel_az_el(chi, gamma, g["los"])
            slot = 9 + k_idx * 10
            obs[slot : slot + 10] = [
                1.0,
                rel_az / math.pi,
                rel_el / (0.5 * math.pi),
                min(float(g["range_m"]), 15000.0) / 5000.0,
                max(-800.0, min(800.0, float(g["closing_mps"]))) / 400.0,
                float(g["aa_rad"]) / math.pi,
                float(g["ata_rad"]) / math.pi,
                float(g["ata_tgt_rad"]) / math.pi,
                (e.alt_m - oalt) / 3000.0,
                1.0,
            ]

        # 최근접 아군 M=1대 (slot 29..35)
        if peers:
            p = peers[0]
            dn, de = ned_offset_s(olat, olon, p.lat_deg, p.lon_deg)
            dd = -(p.alt_m - oalt)
            rel_p = np.array([dn, de, dd], dtype=float)
            dist_p = float(np.linalg.norm(rel_p))
            los_p = _unit(rel_p, np.array([1.0, 0.0, 0.0]))
            rel_az, rel_el = _rel_az_el(chi, gamma, los_p)

            # 아군 6시 위협 여부 추정 (수신된 적기 트랙 기준)
            under_threat = 0.0
            p_vel = np.array([p.vn, p.ve, p.vd], dtype=float)
            p_vu = _unit(p_vel, np.array([1.0, 0.0, 0.0]))
            for e in enemies:
                ge = _compute_geometry(p.lat_deg, p.lon_deg, p.alt_m, p_vel, p_vu, e)
                if (
                    float(ge["range_m"]) < 2500.0
                    and float(ge["aa_rad"]) * RAD2DEG > 115.0
                    and float(ge["ata_tgt_rad"]) * RAD2DEG < 45.0
                ):
                    under_threat = 1.0
                    break

            obs[29:36] = [
                1.0,
                rel_az / math.pi,
                rel_el / (0.5 * math.pi),
                min(dist_p, 15000.0) / 5000.0,
                (p.alt_m - oalt) / 3000.0,
                1.0,
                under_threat,
            ]

        return obs

    def on_step(self, ctx: AgentContext, dt_s: float = 0.02) -> None:
        nav = ctx.ports.vi.nav()
        if nav is None or self._policy is None:
            return
        self._broadcast_p2p_state(ctx, nav)
        k = nav.kinematics
        olat, olon, oalt = k.position.lat_deg, k.position.lon_deg, k.position.alt_m
        own_vel = np.array([k.velocity_ned_mps.x, k.velocity_ned_mps.y, k.velocity_ned_mps.z], dtype=float)
        own_nose = _quat_nose_ned(k.attitude.w, k.attitude.x, k.attitude.y, k.attitude.z)
        vh = math.hypot(own_vel[0], own_vel[1])
        va = max(30.0, float(np.linalg.norm(own_vel)))
        chi = math.atan2(own_vel[1], own_vel[0]) if vh > 1.0 else self.search_heading_rad
        gamma = math.asin(max(-0.999, min(0.999, -own_vel[2] / va)))
        mu = _quat_roll(k.attitude.w, k.attitude.x, k.attitude.y, k.attitude.z)

        enemies, peers = self._update_tracks_and_peers(ctx, self.track_stale_s)
        tgt = enemies[0] if enemies else None
        self._point_sensor(ctx, tgt)

        if tgt is None:
            hdg_c, spd_c, alt_c, _ = self._apply_cbf_hsa(
                ctx, olat, olon, oalt, own_vel,
                self.search_heading_rad, 230.0, max(oalt, 2500.0), False,
                enemies, peers, self.hard_deck_m,
            )
            self._send_hsa(ctx, hdg_c, spd_c, alt_c, self.hard_deck_m)
            return

        g = _compute_geometry(olat, olon, oalt, own_vel, own_nose, tgt)
        los = g["los"]
        rng = float(g["range_m"])
        ata_deg = float(g["ata_rad"]) * RAD2DEG

        a_sound = 340.3 - 0.004 * min(oalt, 11000.0)
        mach = va / max(a_sound, 290.0)

        if self._policy.obs_dim == _MULTI_OBS_DIM:
            obs = self._build_multi_obs_36d(
                ctx, olat, olon, oalt, va, chi, gamma, mu, mach, own_vel, own_nose, enemies, peers
            )
        else:
            rel_az, rel_el = _rel_az_el(chi, gamma, los)
            own_es = oalt + (va * va) / (2.0 * G_MPS2)
            tgt_va = float(np.linalg.norm(g["tgt_vel"]))
            tgt_es = tgt.alt_m + (tgt_va * tgt_va) / (2.0 * G_MPS2)
            obs = np.array([
                oalt / 10000.0,
                va / 350.0,
                gamma / (0.5 * math.pi),
                mu / math.pi,
                1.0 / 9.0,
                mach / 2.0,
                rel_az / math.pi,
                rel_el / (0.5 * math.pi),
                rng / 5000.0,
                float(g["closing_mps"]) / 400.0,
                float(g["aa_rad"]) / math.pi,
                float(g["ata_rad"]) / math.pi,
                float(g["ata_tgt_rad"]) / math.pi,
                float(g["hca_rad"]) / math.pi,
                (tgt.alt_m - oalt) / 3000.0,
                (own_es - tgt_es) / 5000.0,
                0.0,
                _gun_ammo_fraction(ctx, self.gun_id),
            ], dtype=np.float32)

        act = self._policy.predict(obs)
        d_az = (0.12 * act[0] + 0.88 * (act[0] ** 3)) * (75.0 * DEG2RAD)
        d_el = (0.12 * act[1] + 0.88 * (act[1] ** 3)) * (40.0 * DEG2RAD)
        los_az = math.atan2(float(los[1]), float(los[0]))
        los_el = math.atan2(float(-los[2]), math.hypot(float(los[0]), float(los[1])))

        des_hdg = wrap_pi_s(los_az + d_az)
        des_el = max(-1.1, min(1.1, los_el + d_el))
        des_alt = oalt + min(rng, 2500.0) * math.sin(des_el)
        des_spd = 150.0 + 160.0 * 0.5 * (float(act[3]) + 1.0)

        # 아군 근접 분리 안전 보정 (윙맨 140 m 미만 시 고도·침로 분리)
        if peers:
            p0 = peers[0]
            dn, de = ned_offset_s(olat, olon, p0.lat_deg, p0.lon_deg)
            dist_p = math.hypot(dn, de, p0.alt_m - oalt)
            if dist_p < 140.0:
                away_hdg = math.atan2(-de, -dn) if math.hypot(dn, de) > 1.0 else wrap_pi_s(chi + 0.5)
                des_hdg = away_hdg
                des_alt = oalt + (150.0 if ctx.entity_id > p0.peer_id else -150.0)

        des_hdg, des_spd, des_alt, allow_fire = self._apply_cbf_hsa(
            ctx, olat, olon, oalt, own_vel,
            des_hdg, des_spd, des_alt, True,
            enemies, peers, self.hard_deck_m,
        )
        self._send_hsa(ctx, des_hdg, des_spd, des_alt, self.hard_deck_m)
        if allow_fire:
            self._maybe_fire_gun(ctx, tgt, rng, ata_deg, self.wez_r_max_m, self.wez_cone_deg)
        ctx.ports.md.record("rl_algo", self.policy_algo)
        ctx.ports.md.record("obs_dim", float(self._policy.obs_dim))
        ctx.ports.md.record("j_lambda", float(g["j_lambda"]))
        ctx.ports.md.record("range_m", rng)

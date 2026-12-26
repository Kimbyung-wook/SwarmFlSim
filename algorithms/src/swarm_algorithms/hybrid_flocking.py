"""MA "hybrid_flocking" 계열 (IMP-AGT-086): 한국형 Hybrid ACS+APF+VFG 및 Olfati-Saber/C-S/Reynolds 통합 일괄 MA.

근거 문헌:
  - Hybrid Flocking (ACS + APF + VFG):
    Song, Y., Lim, S., Myung, H., Lee, H., Jeong, J., Lim, H., & Oh, H. (2023).
    "Swarm-based autonomous flight control for fixed-wing UAVs using augmented Cucker-Smale flocking,
     vector field guidance, and artificial potential fields."
    Expert Systems with Applications, 229, 120457. DOI: 10.1016/j.eswa.2023.120457
    (선행: Lim et al., 2019, RED-UAS, DOI: 10.1109/REDUAS47371.2019.8999710)
  - 증강 쿠커-스메일 ADD 마할라노비스 거리 변형:
    정재휘 (Jung, J.-H., 2020, ADD).
    "쿠커-스메일 모델을 이용한 군집 비행체 편대 제어 및 충돌 회피."
    한국항공우주학회지(JKSAS), 48(8), 573-580. DOI: 10.5139/JKSAS.2020.48.8.573
  - Cucker-Smale:
    Cucker, F., & Smale, S. (2007). IEEE TAC, 52(5), 852-862. DOI: 10.1109/TAC.2007.895842
  - Olfati-Saber α-lattice:
    Olfati-Saber, R. (2006). IEEE TAC, 51(3), 401-420. DOI: 10.1109/TAC.2005.864190
  - VFG: Nelson et al. (2007). IEEE T-RO, 23(3), 519-529. DOI: 10.1109/TRO.2007.898976
  - 충돌 회피 3종: ORCA (10.1007/978-3-642-19457-3_1), APF (10.1177/027836498600500106),
    CBF QP (10.1109/TRO.2017.2659727)

설계 원칙:
  - A-GRA L1 경계 엄수(DEC-013, DEC-104): 기체별 P2P inbox(PeerStatus)로만 이웃 표를 구축하고
    1 Hz 브로드캐스트(DEC-136)와 양립하도록 등속 외삽(dead reckoning)을 적용한다.
  - MP 포트 EngagementCriteria.no_strike 영역을 장애물로 자동 회피한다.
  - 6-DoF 및 2-DoF 안정 추종을 위해 침로·속도 변화율 스무딩 후 FlightCommand.hsa로 출력한다.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from typing import Any

import numpy as np

from swarm.v1 import c2_pb2, common_pb2, p2p_pb2, vi_pb2
from swarm_api import AgentContext, BatchMissionAutonomy, NavBatch, ParamDef, ParamLayer
from swarm_api.geo import ned_offset, wrap_pi

from .collision_avoidance import CA_MODES, CAParams, avoid_swarm
from .common import (
    APPROVAL_PARAMS,
    LOST_LINK_PARAMS,
    TRACK_SHARE_PARAMS,
    Goal,
    LostLinkGuard,
    TaskTracker,
    TrackSharer,
    apply_group_assignment,
    area_circle,
    every,
    peer_status,
)
from .vector_field import (
    circular_orbit_vf_geo,
    racetrack_path_error_ned,
    racetrack_vf_geo,
    straight_line_vf_geo,
)

S = common_pb2
_B, _D, _G = ParamLayer.BEHAVIOR, ParamLayer.DECISION, ParamLayer.GUIDANCE

FLOCKING_MODELS = ("reynolds", "olfati_saber", "cucker_smale", "hybrid_acs")
VFG_MODES = ("auto", "straight", "orbit", "racetrack")

PARAMS: tuple[ParamDef, ...] = (
    ParamDef("flocking_model", "hybrid_acs", _B, description="군집 모델 선택", choices=FLOCKING_MODELS),
    ParamDef("ca_mode", "apf", _G, description="충돌 회피 안전 필터", choices=CA_MODES),
    ParamDef("mahalanobis", False, _B, description="ADD 마할라노비스 비등방 거리 적용 (정재휘 2020)"),
    ParamDef("vfg_mode", "auto", _G, description="VFG 모드 (auto|straight|orbit|racetrack)", choices=VFG_MODES),
    ParamDef("safe_radius_m", 32.0, _G, "m", 5.0, 5000.0, "충돌 회피 기준 안전 이격 반경"),
    ParamDef("v_min_mps", 15.0, _G, "m/s", 1.0, 200.0, "고정익 최소 수평 속도"),
    ParamDef("v_max_mps", 30.0, _G, "m/s", 2.0, 500.0, "고정익 최대 수평 속도"),
    ParamDef("cruise_speed_mps", 22.0, _B, "m/s", 1.0, 500.0, "공칭 순항 속도"),
    ParamDef("neighbor_radius_m", 600.0, _B, "m", 10.0, 1e6, "이웃 인식 반경"),
    ParamDef("separation_m", 70.0, _B, "m", 5.0, 1e5, "편대 목표 간격 / 분리 거리"),
    ParamDef("cs_beta", 0.35, _B, "", 0.01, 2.0, "Cucker-Smale 감쇠 지수 beta (<=0.5 무조건 정렬)"),
    ParamDef("vfg_k_path", 0.025, _G, "1/m", 1e-4, 1.0, "VFG 직선 수렴 이득 k_path"),
    ParamDef("vfg_k_orbit", 2.5, _G, "", 0.1, 20.0, "VFG 원형 선회 수렴 이득 k_orbit"),
    ParamDef("peer_broadcast_hz", 1.0, _B, "Hz", 0.1, 50.0, "PeerStatus 브로드캐스트 주기 (DEC-136)"),
    ParamDef("stale_s", 3.0, _D, "s", 0.2, 600.0, "이웃 정보 유효 시간"),
    ParamDef("goal_radius_m", 150.0, _D, "m", 5.0, 1e5, "목표점 도달 판정 반경"),
    ParamDef("hold_radius_m", 250.0, _B, "m", 20.0, 1e5, "Hold 기본 선회 반경"),
    ParamDef("racetrack_leg_m", 400.0, _B, "m", 50.0, 1e5, "기본 레이스트랙 직선 구간 길이"),
    ParamDef("max_turn_rate_dps", 38.0, _G, "deg/s", 5.0, 180.0, "명령 침로 스무딩 상한 (6-DoF 안정성)"),
    ParamDef("group", "", _D, "", description="같은 group_id 이웃만 사용, 빈 값 = 전체", runtime=False),
    *LOST_LINK_PARAMS,
    *APPROVAL_PARAMS,
    *TRACK_SHARE_PARAMS,
)

_SHARED = (*LOST_LINK_PARAMS, *APPROVAL_PARAMS, *TRACK_SHARE_PARAMS)
_OWN_DEFAULTS: dict[str, Any] = {d.name: d.default for d in PARAMS if d not in _SHARED}
_SUPPORTED = ("move_to", "hold", "return_to_base", "search_area")


def _with_default_model(defs: tuple[ParamDef, ...], model: str) -> tuple[ParamDef, ...]:
    out = []
    for d in defs:
        if d.name == "flocking_model":
            out.append(
                ParamDef(
                    d.name, model, d.layer, d.unit, d.min, d.max,
                    d.description, d.runtime, d.choices,
                )
            )
        else:
            out.append(d)
    return tuple(out)


def _sigma_norm_1d(r2: np.ndarray, eps: float = 0.1) -> np.ndarray:
    return (np.sqrt(1.0 + eps * r2) - 1.0) / eps


def _bump_rho(z: np.ndarray, h: float = 0.2) -> np.ndarray:
    out = np.zeros_like(z, dtype=np.float64)
    in_flat = (z >= 0.0) & (z < h)
    in_trans = (z >= h) & (z <= 1.0)
    out[in_flat] = 1.0
    out[in_trans] = 0.5 * (1.0 + np.cos(math.pi * (z[in_trans] - h) / (1.0 - h)))
    return out


class _HybridAgent:
    def __init__(self, ctx: AgentContext, defaults: Mapping[str, Any]) -> None:
        self.p: dict[str, Any] = {k: ctx.params.get(k, v) for k, v in defaults.items()}
        self.group = str(self.p.get("group", ""))
        self.members: list[str] = []
        self.tracker = TaskTracker(ctx, _SUPPORTED)
        # 기체 자체 P2P 수신 이웃 표: entity_id -> (lat, lon, vn, ve, t_us, group_id)
        self.table: dict[str, tuple[float, float, float, float, int, str]] = {}
        self.alt0: float | None = None
        self.goal: Goal | None = None
        self.goal_start: tuple[float, float] | None = None
        self.hold_since: float | None = None
        self.link = LostLinkGuard(ctx, self.tracker)
        self.tracks = TrackSharer(ctx)
        self.suspended: tuple[Goal | None, tuple[float, float] | None, float | None, float] = (None, None, None, 0.0)
        self.cmd_task: object | None = None
        self.exec_task: object | None = None
        self.last_hdg_rad: float | None = None
        self.last_spd_mps: float | None = None


class HybridFlocking(BatchMissionAutonomy):
    """한국형 Hybrid ACS+APF+VFG 및 Olfati-Saber/C-S/Reynolds 통합 일괄 MA (IMP-AGT-086)."""

    PARAMS = PARAMS

    def _defaults_map(self) -> dict[str, Any]:
        return {d.name: d.default for d in self.PARAMS if d not in _SHARED}

    def on_init(self, ctxs: Sequence[AgentContext]) -> None:
        defaults = self._defaults_map()
        self.agents: dict[str, _HybridAgent] = {c.entity_id: _HybridAgent(c, defaults) for c in ctxs}

    def on_params(self, ctx: AgentContext, changed: Mapping[str, Any]) -> None:
        a = self.agents[ctx.entity_id]
        for k, v in changed.items():
            if k in a.p:
                a.p[k] = v

    def on_step_batch(self, ctxs: Sequence[AgentContext], nav: NavBatch) -> None:
        n = len(ctxs)
        agents = [self.agents[c.entity_id] for c in ctxs]
        now_us = np.fromiter((c.sim_time_s * 1e6 for c in ctxs), dtype=np.float64, count=n)

        # 1. 기체별 L1 포트 수신 처리 (자기 포트만 접근, DEC-013)
        for i, (c, a) in enumerate(zip(ctxs, agents)):
            msgs = list(c.ports.c2.inbox())
            for m in msgs:
                if isinstance(m, c2_pb2.GroupAssignment):
                    new_g, new_m, _, _, ok = apply_group_assignment(c, m, a.group, a.members, "")
                    if ok:
                        a.group = new_g
                        a.members = new_m
                        a.link.release()
                else:
                    a.tracker.handle(m)
            a.tracks.step()
            for m in c.ports.p2p.inbox():
                if isinstance(m, p2p_pb2.PeerStatus):
                    if m.header.source == c.entity_id:
                        continue
                    k = m.kinematics
                    pos = k.position
                    vel = k.velocity_ned_mps
                    a.table[m.header.source] = (
                        float(pos.lat_deg),
                        float(pos.lon_deg),
                        float(vel.x),
                        float(vel.y),
                        int(m.header.sim_time_us),
                        str(m.group_id),
                    )
            statuses = c.ports.vi.command_status()
            own = c.ports.vi.nav()
            a.tracker.update(own)
            action = a.link.update(msgs, own is not None)
            self._report_executing(c, a, statuses)
            if action == "hold" and own is not None:
                p = own.kinematics.position
                a.suspended = (a.goal, a.goal_start, a.hold_since, c.sim_time_s)
                a.goal = Goal("", "hold", p.lat_deg, p.lon_deg, p.alt_m, has_center=True)
                a.goal_start = (float(p.lat_deg), float(p.lon_deg))
                a.hold_since = None
            elif action == "resume":
                a.goal, a.goal_start, since, t0 = a.suspended
                a.hold_since = since + c.sim_time_s - t0 if since is not None else None
            if a.tracker.changed and not a.link.held:
                a.tracker.changed = False
                a.goal = a.tracker.goal()
                a.hold_since = None
                if nav.valid[i]:
                    a.goal_start = (float(nav.lat_lon_alt[i, 0]), float(nav.lat_lon_alt[i, 1]))
                else:
                    a.goal_start = None
            stale_us = float(a.p["stale_s"]) * 1e6
            t_now = c.sim_time_s * 1e6
            if a.table:
                expired = [k for k, tup in a.table.items() if t_now - tup[4] > stale_us]
                for k in expired:
                    del a.table[k]

        # 2. 기체별 이웃 표 -> 결정론적 정렬(ID 오름차순) + 등속 외삽 (DEC-005, DEC-136)
        #    충돌 회피(mask)는 타 그룹 포함 모든 P2P 기체를 대상으로 하고,
        #    군집 정렬·응집(same_group_mask)은 동일 그룹(또는 group="" 전체)만 결합한다.
        m_max = max((len(a.table) for a in agents), default=0)
        cols = max(m_max, 1)
        data = np.zeros((n, cols, 5), dtype=np.float64)
        mask = np.zeros((n, cols), dtype=bool)
        same_group_mask = np.zeros((n, cols), dtype=bool)
        for i, a in enumerate(agents):
            if a.table:
                keys_sorted = sorted(a.table)
                ordered = [a.table[k][:5] for k in keys_sorted]
                cnt_i = len(ordered)
                data[i, :cnt_i, :] = np.asarray(ordered, dtype=np.float64)
                mask[i, :cnt_i] = True
                for j, k in enumerate(keys_sorted):
                    peer_grp = a.table[k][5]
                    same_group_mask[i, j] = (not a.group) or (peer_grp == a.group)

        lat = data[:, :, 0]
        lon = data[:, :, 1]
        vn = data[:, :, 2]
        ve = data[:, :, 3]
        age = np.clip((now_us[:, None] - data[:, :, 4]) * 1e-6, 0.0, 10.0)

        own_lat = nav.lat_lon_alt[:, 0:1]
        own_lon = nav.lat_lon_alt[:, 1:2]
        own_v = nav.velocity_ned[:, :2]
        rn, re = ned_offset(own_lat, own_lon, lat, lon)
        # 1 Hz 브로드캐스트 보완용 등속 외삽 (dead reckoning)
        rn = rn + vn * age
        re = re + ve * age
        rel_ne = np.stack((rn, re), axis=2)          # (N, M, 2)
        nbr_vel_ne = np.stack((vn, ve), axis=2)      # (N, M, 2)
        dist = np.hypot(rn, re)

        # 3. 기체별 VFG 기준 속도장 + Flocking 모델 공칭 속도 + no_strike 장애물 수집
        v_nom_ne = np.zeros((n, 2), dtype=np.float64)
        obs_rel_list: list[np.ndarray] = []
        obs_rad_list: list[np.ndarray] = []
        ca_params_list: list[CAParams] = []
        ca_methods_list: list[str] = []
        nbr_counts = np.zeros(n, dtype=np.int64)

        for i, (c, a) in enumerate(zip(ctxs, agents)):
            v_cur = own_v[i]
            cruise = float(a.p["cruise_speed_mps"])
            v_min = float(a.p["v_min_mps"])
            v_max = max(float(a.p["v_max_mps"]), v_min + 1.0)
            cruise = max(v_min, min(v_max, cruise))

            v_vfg = self._compute_vfg(c, a, nav.lat_lon_alt[i, 0], nav.lat_lon_alt[i, 1], v_cur, cruise)

            r_nb = float(a.p["neighbor_radius_m"])
            valid_i = mask[i] & same_group_mask[i] & (dist[i] < r_nb) & (dist[i] > 1e-3)
            idx = np.flatnonzero(valid_i)
            nbr_counts[i] = int(idx.size)
            nbr_r = rel_ne[i, idx] if idx.size else np.empty((0, 2), dtype=np.float64)
            nbr_v = nbr_vel_ne[i, idx] if idx.size else np.empty((0, 2), dtype=np.float64)

            v_nom_ne[i] = self._compute_flocking_model(a, v_cur, v_vfg, nbr_r, nbr_v, cruise, v_min, v_max)

            # MP 포트 EngagementCriteria.no_strike -> 장애물 원 목록
            o_rel, o_rad = self._collect_no_strike_obstacles(c, nav.lat_lon_alt[i, 0], nav.lat_lon_alt[i, 1])
            obs_rel_list.append(o_rel)
            obs_rad_list.append(o_rad)

            ca_params_list.append(
                CAParams(
                    safe_radius_m=float(a.p["safe_radius_m"]),
                    v_min_mps=v_min,
                    v_max_mps=v_max,
                    v_nom_mps=cruise,
                    omega_max_rps=math.radians(float(a.p["max_turn_rate_dps"])),
                )
            )
            ca_methods_list.append(str(a.p["ca_mode"]))

        # 4. 공용 충돌 회피 안전 필터 적용 (ORCA / APF / CBF / none)
        ca_mask = mask & (dist > 1e-3)
        v_safe_ne = avoid_swarm(
            own_v,
            v_nom_ne,
            rel_ne,
            nbr_vel_ne,
            ca_mask,
            obs_rel_ne=obs_rel_list,
            obs_radii=obs_rad_list,
            params=ca_params_list,
            method=ca_methods_list,
        )

        # 5. 기체별 HSA 비행 명령 출력 (침로/속도 스무딩) 및 P2P/MD 기록
        for i, (c, a) in enumerate(zip(ctxs, agents)):
            if not nav.valid[i]:
                continue
            if a.alt0 is None:
                a.alt0 = float(nav.lat_lon_alt[i, 2])
            vn_c, ve_c = float(v_safe_ne[i, 0]), float(v_safe_ne[i, 1])
            spd_raw = math.hypot(vn_c, ve_c)
            v_min = float(a.p["v_min_mps"])
            v_max = max(float(a.p["v_max_mps"]), v_min + 1.0)
            spd_tgt = max(v_min, min(v_max, spd_raw))
            hdg_tgt = math.atan2(ve_c, vn_c) if spd_raw > 1e-4 else math.atan2(float(own_v[i, 1]), float(own_v[i, 0]))

            # 6-DoF/2-DoF 안정 추종을 위한 침로·속도 스무딩
            dt = max(float(c.dt_s), 1e-3)
            max_dpsi = math.radians(float(a.p["max_turn_rate_dps"])) * dt * 2.5
            if a.last_hdg_rad is None:
                hdg_out = hdg_tgt
                spd_out = spd_tgt
            else:
                dpsi = float(wrap_pi(hdg_tgt - a.last_hdg_rad))
                hdg_out = float(wrap_pi(a.last_hdg_rad + max(-max_dpsi, min(max_dpsi, dpsi))))
                max_dv = 6.0 * dt
                spd_out = a.last_spd_mps + max(-max_dv, min(max_dv, spd_tgt - a.last_spd_mps))
            a.last_hdg_rad = hdg_out
            a.last_spd_mps = spd_out

            cmd = vi_pb2.FlightCommand(command_id=f"{c.entity_id}-hflock")
            cmd.hsa.heading_deg = math.degrees(hdg_out)
            cmd.hsa.speed_mps = float(spd_out)
            g = a.goal
            cmd.hsa.altitude_m = g.alt if (g is not None and g.alt > 0.0) else a.alt0
            c.ports.vi.command(cmd)
            a.cmd_task = a.tracker.current if not a.link.held else None

            if every(c, float(a.p["peer_broadcast_hz"])):
                task = a.tracker.current
                ps = peer_status(c.ports.vi.nav(), a.group, task.task_id if task is not None else "")
                c.ports.p2p.send(ps)
            if every(c, 1.0):
                c.ports.md.record("neighbors", float(nbr_counts[i]))
                c.ports.md.record("flocking_model", str(a.p["flocking_model"]))
                c.ports.md.record("ca_mode", str(a.p["ca_mode"]))

    @staticmethod
    def _collect_no_strike_obstacles(c: AgentContext, lat: float, lon: float) -> tuple[np.ndarray, np.ndarray]:
        ec = c.ports.mp.engagement_criteria()
        if ec is None or not ec.no_strike:
            return np.empty((0, 2), dtype=np.float64), np.empty((0,), dtype=np.float64)
        rels: list[tuple[float, float]] = []
        rads: list[float] = []
        for area in ec.no_strike:
            c_lat, c_lon, r_m = area_circle(area)
            if r_m <= 0.0:
                continue
            dn, de = ned_offset(lat, lon, c_lat, c_lon)
            rels.append((float(dn), float(de)))
            rads.append(float(r_m))
        if not rels:
            return np.empty((0, 2), dtype=np.float64), np.empty((0,), dtype=np.float64)
        return np.asarray(rels, dtype=np.float64), np.asarray(rads, dtype=np.float64)

    @staticmethod
    def _compute_vfg(
        c: AgentContext,
        a: _HybridAgent,
        lat: float,
        lon: float,
        v_cur: np.ndarray,
        cruise: float,
    ) -> np.ndarray:
        g = a.goal
        vfg_mode = str(a.p["vfg_mode"])
        k_path = float(a.p["vfg_k_path"])
        k_orbit = float(a.p["vfg_k_orbit"])

        if g is None:
            # 목표 없으면 현재 기수 유지
            vh = float(np.hypot(v_cur[0], v_cur[1]))
            if vh > 1e-4:
                return v_cur * (cruise / vh)
            return np.array([cruise, 0.0], dtype=np.float64)

        spd = float(g.speed) if g.speed is not None and g.speed > 0.0 else cruise
        spd = max(float(a.p["v_min_mps"]), min(float(a.p["v_max_mps"]), spd))

        if g.kind == "hold" or vfg_mode in ("orbit", "racetrack"):
            if not g.has_center and g.kind == "hold":
                g.lat, g.lon, g.has_center = float(lat), float(lon), True
            r = g.radius or float(a.p["hold_radius_m"])
            d_flag = -1 if g.direction == vi_pb2.TURN_DIRECTION_CCW else 1
            use_rt = (vfg_mode == "racetrack") or (vfg_mode == "auto" and g.racetrack is not None)
            if use_rt:
                leg_m = g.racetrack[0] if g.racetrack is not None else float(a.p["racetrack_leg_m"])
                orient_deg = g.racetrack[1] if g.racetrack is not None else 0.0
                pn, pe = ned_offset(g.lat, g.lon, lat, lon)
                err = racetrack_path_error_ned(float(pn), float(pe), 0.0, 0.0, r, leg_m, math.radians(orient_deg))
                if err < max(0.25 * r, 50.0) and a.hold_since is None:
                    a.hold_since = c.sim_time_s
                HybridFlocking._maybe_finish(c, a, g)
                vn, ve = racetrack_vf_geo(
                    lat, lon, g.lat, g.lon, r, leg_m, orient_deg, spd,
                    direction=d_flag, k_path=k_path, k_orbit=k_orbit,
                )
                return np.array([vn, ve], dtype=np.float64)

            pn, pe = ned_offset(g.lat, g.lon, lat, lon)
            d = math.hypot(float(pn), float(pe))
            if abs(d - r) < max(0.25 * r, 50.0) and a.hold_since is None:
                a.hold_since = c.sim_time_s
            HybridFlocking._maybe_finish(c, a, g)
            vn, ve = circular_orbit_vf_geo(lat, lon, g.lat, g.lon, r, spd, direction=d_flag, k_orbit=k_orbit)
            return np.array([vn, ve], dtype=np.float64)

        # MoveTo / SearchArea / RTB: 직선 VFG
        gn, ge = ned_offset(lat, lon, g.lat, g.lon)
        d = math.hypot(float(gn), float(ge))
        if d < float(a.p["goal_radius_m"]) and a.tracker.current is not None:
            a.tracker.finish(S.COMMAND_STATE_COMPLETED)
            a.tracker.changed = False
        if a.goal_start is not None:
            s_lat, s_lon = a.goal_start
            sn, se = ned_offset(s_lat, s_lon, g.lat, g.lon)
            if math.hypot(float(sn), float(se)) > 20.0:
                vn, ve = straight_line_vf_geo(lat, lon, s_lat, s_lon, g.lat, g.lon, spd, k_path=k_path)
                return np.array([vn, ve], dtype=np.float64)
        if d > 1.0:
            return np.array([float(gn) / d * spd, float(ge) / d * spd], dtype=np.float64)
        return np.array([spd, 0.0], dtype=np.float64)

    @staticmethod
    def _compute_flocking_model(
        a: _HybridAgent,
        v_cur: np.ndarray,
        v_ref: np.ndarray,
        nbr_rel: np.ndarray,
        nbr_vel: np.ndarray,
        cruise: float,
        v_min: float,
        v_max: float,
    ) -> np.ndarray:
        model = str(a.p["flocking_model"])
        d0 = float(a.p["separation_m"])
        beta = float(a.p["cs_beta"])
        maha = bool(a.p["mahalanobis"])
        gain_dt = 0.35

        acc = np.zeros(2, dtype=np.float64)
        has_nbr = nbr_rel.shape[0] > 0

        if not has_nbr:
            v_cmd = v_ref.copy()
        elif model == "reynolds":
            dists = np.linalg.norm(nbr_rel, axis=1)
            close = (dists < d0) & (dists > 1e-6)
            if np.any(close):
                sep_vecs = -nbr_rel[close] / (dists[close, None] ** 2)
                acc += 1.6 * d0 * np.mean(sep_vecs, axis=0) * cruise
            acc += 1.8 * (np.mean(nbr_vel, axis=0) - v_cur)
            acc += 0.045 * np.mean(nbr_rel, axis=0)
            acc += 0.9 * (v_ref - v_cur)
            v_cmd = v_cur + acc
        elif model == "olfati_saber":
            eps = 0.1
            r_int = 2.4 * d0
            d_alpha = float(_sigma_norm_1d(np.array([d0 * d0]), eps)[0])
            r_alpha = float(_sigma_norm_1d(np.array([r_int * r_int]), eps)[0])
            r2 = np.sum(nbr_rel * nbr_rel, axis=1)
            sig_d = _sigma_norm_1d(r2, eps)
            a_s, b_s = 5.0, 5.0
            s = sig_d - d_alpha
            phi = 0.5 * (a_s + b_s) * (s / np.sqrt(1.0 + s * s))
            rho = _bump_rho(sig_d / max(r_alpha, 1e-9), 0.2)
            phi_alpha = rho * phi
            n_ij = nbr_rel / np.sqrt(1.0 + eps * r2[:, None])
            inv_deg = 1.0 / max(nbr_rel.shape[0], 1)
            f_grad = np.sum(phi_alpha[:, None] * n_ij, axis=0) * inv_deg
            f_cons = np.sum(rho[:, None] * (nbr_vel - v_cur[None, :]), axis=0) * inv_deg
            acc += 1.4 * f_grad + 1.8 * f_cons
            acc += 0.95 * (v_ref - v_cur)
            v_cmd = v_cur + gain_dt * acc
        else:
            # "cucker_smale" 또는 "hybrid_acs" (Song et al. 2023 + 정재휘 2020 ADD 마할라노비스)
            sigma = 140.0
            h_gain = 2.4
            k_pos = 0.06 if model == "hybrid_acs" else 0.045
            k_nav = 1.15 if model == "hybrid_acs" else 0.85
            if maha:
                hdg = math.atan2(float(v_cur[1]), float(v_cur[0]))
                ch, sh = math.cos(hdg), math.sin(hdg)
                # NED 기체 진행 방향(종방향) 및 우현(횡방향) 투영
                d_lon = ch * nbr_rel[:, 0] + sh * nbr_rel[:, 1]
                d_lat = -sh * nbr_rel[:, 0] + ch * nbr_rel[:, 1]
                r2 = (d_lon / 1.6) ** 2 + (d_lat / 1.0) ** 2
            else:
                r2 = np.sum(nbr_rel * nbr_rel, axis=1)
            psi = h_gain / np.power(1.0 + r2 / (sigma * sigma), beta)
            acc += np.mean(psi[:, None] * (nbr_vel - v_cur[None, :]), axis=0)
            r_metric = np.sqrt(np.maximum(r2, 1e-12))
            r_euclid = np.linalg.norm(nbr_rel, axis=1)
            dir_ij = nbr_rel / np.maximum(r_euclid[:, None], 1e-9)
            spring = k_pos * np.clip(r_metric - d0, -d0, 2.5 * d0)
            acc += np.mean((psi * spring)[:, None] * dir_ij, axis=0)
            acc += k_nav * (v_ref - v_cur)
            v_cmd = v_cur + gain_dt * acc

        vh = float(np.hypot(v_cmd[0], v_cmd[1]))
        if vh < 1e-6:
            return np.array([cruise, 0.0], dtype=np.float64)
        spd = max(v_min, min(v_max, vh))
        return v_cmd * (spd / vh)

    @staticmethod
    def _report_executing(c: AgentContext, a: _HybridAgent, statuses) -> None:
        task = a.tracker.current
        if task is None or a.cmd_task is not task or a.exec_task is task or a.link.held:
            return
        cid = f"{c.entity_id}-hflock"
        if any(st.command_id == cid and st.state == S.COMMAND_STATE_EXECUTING for st in statuses):
            a.exec_task = task
            a.tracker.status(task, S.COMMAND_STATE_EXECUTING)

    @staticmethod
    def _maybe_finish(c: AgentContext, a: _HybridAgent, g: Goal) -> None:
        if (
            g.duration is not None
            and a.hold_since is not None
            and a.tracker.current is not None
            and c.sim_time_s - a.hold_since >= g.duration
        ):
            a.tracker.finish(S.COMMAND_STATE_COMPLETED)
            a.tracker.changed = False


class OlfatiFlocking(HybridFlocking):
    """프리셋 MA: Olfati-Saber α-lattice Flocking (Olfati-Saber 2006)."""

    PARAMS = _with_default_model(PARAMS, "olfati_saber")


class AcsFlocking(HybridFlocking):
    """프리셋 MA: 한국형 Hybrid ACS + APF + VFG Flocking (Song et al. 2023)."""

    PARAMS = _with_default_model(PARAMS, "hybrid_acs")


__all__ = [
    "AcsFlocking",
    "FLOCKING_MODELS",
    "HybridFlocking",
    "OlfatiFlocking",
    "PARAMS",
    "VFG_MODES",
]

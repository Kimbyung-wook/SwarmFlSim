"""6-DoF Aerosonde FA 플러그인: Law 1 (`dof6_pid`) & Law 2 (`dof6_3loop`) (IMP-AGT-073, DEC-126).

- `Dof6PidFlightAutonomy` (`swarm.fa` entry point `dof6_pid`):
    Law 1 Cascade PID (고도 PI → γ PI → θ PI → q P → δe, 속도 PI → δt, L1 → 동체 YZ 투영 φ̃ → 롤 PI → p P → δa,
    요 wash-out 필터 → δr).
- `Dof6ThreeLoopFlightAutonomy` (`swarm.fa` entry point `dof6_3loop`):
    Law 2 Three-Loop Topology (L1 / PN / PNG 유도 → 가속도 명령 → 종·요 Three-Loop + 뱅크 롤 PID + 속도 PI).
- 두 플러그인 모두 실행 중 `control_law` 전환 시 bumpless transfer를 지원하며,
  표준 VI 제어 모드(HSA, Waypoint, Orbit, Racetrack)를 `ActuatorCmd`로 변환한다.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from swarm.v1 import common_pb2, fa_pb2, vi_pb2
from swarm_api import FlightAutonomy, ParamDef, ParamLayer
from swarm_api.geo import G_MPS2, ned_offset_s, wrap_pi_s

from .dof6_control import (
    AEROSONDE,
    CascadePidController,
    RHO_STD,
    SURF_LIM_RAD,
    ThreeLoopController,
    l1_loiter_accel,
    l1_point_accel,
    pn_accel,
    png_accel,
    quat_to_euler_and_rot,
    trim_for_speed,
)

_A, _C, _G = ParamLayer.AIRFRAME, ParamLayer.CONTROL, ParamLayer.GUIDANCE
_S = common_pb2

CONTROL_LAWS = ("pid", "three_loop")
GUIDANCE_LAWS = ("l1", "pn", "png")
TURN_MODES = ("bank", "flat")


def _racetrack_eval(s: float, radius_m: float, leg_m: float, lam: float) -> tuple[float, float, float]:
    """레이스트랙 폐경로 상 호길이 s → (x_tr, y_tr, curvature) (중심 원점, 축 = +x_tr)."""
    half = 0.5 * leg_m
    arc = math.pi * radius_m
    total = 2.0 * leg_m + 2.0 * arc
    s = s % total
    if s < leg_m:
        x_tr, y_s, kappa = -half + s, -radius_m, 0.0
    elif s < leg_m + arc:
        th = -0.5 * math.pi + (s - leg_m) / radius_m
        x_tr, y_s, kappa = half + radius_m * math.cos(th), radius_m * math.sin(th), lam / radius_m
    elif s < 2.0 * leg_m + arc:
        x_tr, y_s, kappa = half - (s - leg_m - arc), radius_m, 0.0
    else:
        th = 0.5 * math.pi + (s - 2.0 * leg_m - arc) / radius_m
        x_tr, y_s, kappa = -half + radius_m * math.cos(th), radius_m * math.sin(th), lam / radius_m
    return x_tr, lam * y_s, kappa


def _racetrack_lookahead(n: float, e: float, radius_m: float, leg_m: float, alpha: float, lam: float,
                         l1_dist: float) -> tuple[float, float, float]:
    """중심 기준 기체 위치 (n, e)에서 레이스트랙 위 L1 앞 기준점까지의 (dn, de) 및 곡률 κ."""
    ca, sa = math.cos(alpha), math.sin(alpha)
    x_tr = n * ca + e * sa
    y_tr = -n * sa + e * ca
    y_s = lam * y_tr
    half = 0.5 * leg_m
    arc = math.pi * radius_m
    total = 2.0 * leg_m + 2.0 * arc

    # 4개 구간별 최근접 호길이 후보
    cands: list[tuple[float, float]] = []
    # 구간 0: 직선 (-half, -R) → (+half, -R)
    if leg_m > 1e-6:
        t0 = max(0.0, min(leg_m, x_tr + half))
        d0 = math.hypot(x_tr - (-half + t0), y_s - (-radius_m))
        cands.append((d0, t0))
        # 구간 2: 직선 (+half, +R) → (-half, +R)
        t2 = max(0.0, min(leg_m, half - x_tr))
        d2 = math.hypot(x_tr - (half - t2), y_s - radius_m)
        cands.append((d2, leg_m + arc + t2))
    # 구간 1: 앞 반원 중심 (+half, 0), 각도 [-π/2, +π/2]
    ang1 = math.atan2(y_s, x_tr - half)
    ang1_c = max(-0.5 * math.pi, min(0.5 * math.pi, ang1))
    d1 = math.hypot(x_tr - (half + radius_m * math.cos(ang1_c)), y_s - radius_m * math.sin(ang1_c))
    cands.append((d1, leg_m + (ang1_c + 0.5 * math.pi) * radius_m))
    # 구간 3: 뒤 반원 중심 (-half, 0), 각도 [+π/2, +3π/2]
    ang3 = math.atan2(y_s, x_tr + half)
    if ang3 < 0.0:
        ang3 += 2.0 * math.pi
    ang3_c = max(0.5 * math.pi, min(1.5 * math.pi, ang3))
    d3 = math.hypot(x_tr - (-half + radius_m * math.cos(ang3_c)), y_s - radius_m * math.sin(ang3_c))
    cands.append((d3, 2.0 * leg_m + arc + (ang3_c - 0.5 * math.pi) * radius_m))

    _, s_best = min(cands, key=lambda c: c[0])
    # 기체가 경로에서 멀면 lookahead를 경로까지 거리에 비례해 키워 안정적 진입
    s_ref = (s_best + max(l1_dist, 20.0)) % total
    rx_tr, ry_tr, kappa = _racetrack_eval(s_ref, radius_m, leg_m, lam)
    ref_n = rx_tr * ca - ry_tr * sa
    ref_e = rx_tr * sa + ry_tr * ca
    return ref_n - n, ref_e - e, kappa


def _make_params(default_control_law: str, default_guidance_law: str) -> tuple[ParamDef, ...]:
    return (
        ParamDef("min_speed_mps", 18.0, _A, "m/s", 10.0, 100.0, "최소 대기속도 (Aerosonde)", runtime=False),
        ParamDef("max_speed_mps", 32.0, _A, "m/s", 15.0, 200.0, "최대 대기속도 (Aerosonde)", runtime=False),
        ParamDef("max_climb_mps", 5.0, _A, "m/s", 0.5, 50.0, "최대 상승·하강률", runtime=False),
        ParamDef("max_bank_deg", 35.0, _A, "deg", 5.0, 60.0, "최대 뱅크각 제한", runtime=False),
        ParamDef("max_altitude_m", 6000.0, _A, "m", 0.0, 30000.0, "최대 고도", runtime=False),
        ParamDef("control_law", default_control_law, _C, "", description="6-DoF 제어법칙: pid | three_loop (DEC-126)",
                 choices=CONTROL_LAWS),
        ParamDef("guidance_law", default_guidance_law, _G, "", description="유도법칙: l1 | pn | png (DEC-126)",
                 choices=GUIDANCE_LAWS),
        ParamDef("turn_mode", "bank", _C, "", description="Three-Loop 선회 방식: bank | flat",
                 choices=TURN_MODES),
        ParamDef("l1_dist_m", 100.0, _G, "m", 20.0, 1000.0, "L1 기준 거리"),
        ParamDef("pn_gain", 3.5, _G, "", 1.0, 10.0, "PN/PNG 항법 이득 N"),
        ParamDef("acceptance_radius_m", 60.0, _G, "m", 5.0, 5000.0, "Waypoint 수락 반경 기본값"),
        ParamDef("anti_windup", True, _C, "", description="적분기 anti-windup 활성화"),
        ParamDef("aw_tt_s", 0.0, _C, "s", 0.0, 5.0, "역계산 anti-windup 시정수 T_t (0이면 동적 클램핑)"),
        ParamDef("bumpless", True, _C, "", description="제어법칙 전환 시 bumpless transfer 활성화"),
        ParamDef("gain_schedule", True, _C, "", description="방식 B 물리변수 게인 스케줄링 활성화 (DEC-133)"),
        ParamDef("sched_tau_s", 0.3, _C, "s", 0.0, 2.0, "스케줄링 변수(q̄, Va) 1차 LPF 시정수"),
        ParamDef("yaw_damper_kr", 0.5, _C, "s", 0.0, 5.0, "방향축 wash-out 요 댐퍼 이득"),
        ParamDef("yaw_damper_tau_s", 0.5, _C, "s", 0.05, 10.0, "방향축 wash-out 필터 시정수"),
    )


class _Dof6FlightAutonomyBase(FlightAutonomy):
    """Aerosonde 6-DoF 이중 유도·제어법칙 공통 FA 기반 클래스."""

    _DEFAULT_CONTROL_LAW = "pid"
    _DEFAULT_GUIDANCE_LAW = "l1"

    def on_init(self, entity_id: str, params: Mapping[str, Any]) -> vi_pb2.FlightCapability:
        self.entity_id = entity_id
        defaults = {d.name: d.default for d in self.PARAMS}
        p = {**defaults, **{k: v for k, v in params.items() if k in defaults}}
        self.p = p

        self.v_min = float(p["min_speed_mps"])
        self.v_max = float(p["max_speed_mps"])
        self.climb_max = float(p["max_climb_mps"])
        self.bank_max = math.radians(float(p["max_bank_deg"]))
        self.control_law = str(p["control_law"]) if p["control_law"] in CONTROL_LAWS else self._DEFAULT_CONTROL_LAW
        self.guidance_law = str(p["guidance_law"]) if p["guidance_law"] in GUIDANCE_LAWS else self._DEFAULT_GUIDANCE_LAW
        self.turn_mode = str(p["turn_mode"]) if p["turn_mode"] in TURN_MODES else "bank"
        self.l1_dist_m = float(p["l1_dist_m"])
        self.pn_gain = float(p["pn_gain"])
        self.acceptance_radius_m = float(p["acceptance_radius_m"])
        self.anti_windup = bool(p["anti_windup"])
        self.aw_tt_s = float(p["aw_tt_s"])
        self.bumpless = bool(p["bumpless"])
        self.gain_schedule = bool(p["gain_schedule"])
        self.sched_tau_s = float(p["sched_tau_s"])

        self.pid_ctrl = CascadePidController(
            phi_max=min(self.bank_max + math.radians(10.0), math.radians(45.0)),
            aw_enable=self.anti_windup,
            aw_tt=self.aw_tt_s,
            gain_schedule=self.gain_schedule,
            sched_tau_s=self.sched_tau_s,
            k_r=float(p["yaw_damper_kr"]),
            tau_wo=float(p["yaw_damper_tau_s"]),
        )
        self.ap3_ctrl = ThreeLoopController(
            turn_mode=self.turn_mode,
            phi_max=min(self.bank_max + math.radians(10.0), math.radians(45.0)),
            aw_enable=self.anti_windup,
            aw_tt=self.aw_tt_s,
            gain_schedule=self.gain_schedule,
            sched_tau_s=self.sched_tau_s,
        )

        # VI 명령 상태
        self._cmd_id = ""
        self._kind = ""  # "" | hsa | waypoint | orbit | loiter
        self._executing = False
        self._pending: list[vi_pb2.FlightCommandStatus] = []
        self._hdg: float | None = None
        self._spd: float | None = None
        self._alt: float | None = None
        self._wps: list[vi_pb2.Waypoint] = []
        self._wp_idx = 0
        self._wp_prev_latlon: tuple[float, float] | None = None
        self._loop = False
        self._orbit: tuple[float, float, float, float] | None = None
        self._race: tuple[float, float, float, float, float, float] | None = None
        self._course = 0.0

        # 가속도 추정 및 직전 제어 출력 보관 (Three-Loop 가속도 되먹임·bumpless 전환용)
        self._prev_v_ned: tuple[float, float, float] | None = None
        self._prev_delta: tuple[float, float, float, float] | None = None
        self._a_lat_meas = 0.0
        self._a_body_meas = (0.0, 0.0, 0.0)
        self._last_a_lat_cmd = 0.0
        self._last_va = 25.0

        return vi_pb2.FlightCapability(
            min_speed_mps=self.v_min,
            max_speed_mps=self.v_max,
            max_climb_mps=self.climb_max,
            max_bank_deg=float(p["max_bank_deg"]),
            max_altitude_m=float(p["max_altitude_m"]),
            supports_hsa=True,
            supports_waypoint=True,
            supports_curve=True,
        )

    def on_params(self, values: Mapping[str, Any], changed: Mapping[str, Any]) -> None:
        old_law = self.control_law
        for k in changed:
            if k in self.p:
                self.p[k] = values[k]
        if "control_law" in changed and values["control_law"] in CONTROL_LAWS:
            self.control_law = str(values["control_law"])
        if "guidance_law" in changed and values["guidance_law"] in GUIDANCE_LAWS:
            self.guidance_law = str(values["guidance_law"])
        if "turn_mode" in changed and values["turn_mode"] in TURN_MODES:
            self.turn_mode = str(values["turn_mode"])
            self.ap3_ctrl.turn_mode = self.turn_mode
        if "l1_dist_m" in changed:
            self.l1_dist_m = float(values["l1_dist_m"])
        if "pn_gain" in changed:
            self.pn_gain = float(values["pn_gain"])
        if "acceptance_radius_m" in changed:
            self.acceptance_radius_m = float(values["acceptance_radius_m"])
        if "anti_windup" in changed:
            self.anti_windup = bool(values["anti_windup"])
            self.pid_ctrl.aw_enable = self.anti_windup
            self.ap3_ctrl.aw_enable = self.anti_windup
        if "aw_tt_s" in changed:
            self.aw_tt_s = float(values["aw_tt_s"])
            self.pid_ctrl.aw_tt = self.aw_tt_s
            self.ap3_ctrl.aw_tt = self.aw_tt_s
        if "bumpless" in changed:
            self.bumpless = bool(values["bumpless"])
        if "gain_schedule" in changed:
            self.gain_schedule = bool(values["gain_schedule"])
            self.pid_ctrl.gain_schedule = self.gain_schedule
            self.ap3_ctrl.gain_schedule = self.gain_schedule
        if "sched_tau_s" in changed:
            self.sched_tau_s = float(values["sched_tau_s"])
            self.pid_ctrl.sched_tau_s = self.sched_tau_s
            self.ap3_ctrl.sched_tau_s = self.sched_tau_s
        if "yaw_damper_kr" in changed:
            self.pid_ctrl.k_r = float(values["yaw_damper_kr"])
        if "yaw_damper_tau_s" in changed:
            self.pid_ctrl.tau_wo = float(values["yaw_damper_tau_s"])

        # 실행 중 제어법칙 전환 시 bumpless 초기화 (../bumpless/aerosonde/mode_switch.py)
        if self.control_law != old_law and self.bumpless:
            va_ref = max(self._last_va, 18.0)
            z_alpha = 0.5 * RHO_STD * va_ref * va_ref * AEROSONDE.S_wing * AEROSONDE.C_L_alpha / AEROSONDE.mass
            k_gam_aup = va_ref * 1.57  # Va * wc_gamma
            if self.control_law == "three_loop":
                a_f = self.pid_ctrl._a_f if math.isfinite(self.pid_ctrl._a_f) else self._a_lat_meas
                self.ap3_ctrl.arm_bumpless(seed_a_up=0.0, a_f=a_f)
            else:
                a_f = self.ap3_ctrl._a_f if math.isfinite(self.ap3_ctrl._a_f) else self._a_lat_meas
                seed_dgam = self.ap3_ctrl._a_up_cmd / max(k_gam_aup, 1.0)
                seed_dth = (self.ap3_ctrl._an_cmd - (-self._a_body_meas[2])) / max(z_alpha, 1.0)
                self.pid_ctrl.arm_bumpless(seed_dgam=seed_dgam, seed_dth=seed_dth, a_f=a_f)

    # ---- VI 명령 처리 (DefaultFlightAutonomy와 동일한 상태 기계) ----

    @staticmethod
    def _status(cmd_id: str, state: int, reason: str = "") -> vi_pb2.FlightCommandStatus:
        return vi_pb2.FlightCommandStatus(command_id=cmd_id, state=state, reason=reason)

    @staticmethod
    def _validate(cmd: vi_pb2.FlightCommand, mode: str | None) -> str:
        if mode is None:
            return "no mode"
        if mode == "waypoint" and not cmd.waypoint.waypoints:
            return "empty waypoint list"
        if mode == "curve":
            curve = cmd.curve.WhichOneof("curve")
            if curve == "racetrack":
                if cmd.curve.racetrack.radius_m <= 0:
                    return "racetrack radius must be > 0"
                if cmd.curve.racetrack.leg_length_m < 0:
                    return "racetrack leg_length_m must be >= 0"
            elif curve != "orbit":
                return "unsupported curve"
            elif cmd.curve.orbit.radius_m <= 0:
                return "orbit radius must be > 0"
        return ""

    def on_command(self, cmd: vi_pb2.FlightCommand) -> vi_pb2.FlightCommandStatus:
        mode = cmd.WhichOneof("mode")
        reason = self._validate(cmd, mode)
        if reason:
            return self._status(cmd.command_id, _S.COMMAND_STATE_REJECTED, reason)
        kind = "orbit" if mode == "curve" else mode
        update = cmd.command_id == self._cmd_id and kind == self._kind
        if not update and self._cmd_id and self._kind in ("hsa", "waypoint", "orbit"):
            self._pending.append(self._status(self._cmd_id, _S.COMMAND_STATE_CANCELLED, "superseded"))
        if mode == "hsa":
            h = cmd.hsa
            if h.HasField("heading_deg"):
                self._hdg = math.radians(h.heading_deg)
            if h.HasField("speed_mps"):
                self._spd = h.speed_mps
            if h.HasField("altitude_m"):
                self._alt = h.altitude_m
        elif mode == "waypoint":
            self._wps = list(cmd.waypoint.waypoints)
            self._loop = cmd.waypoint.loop
            if not update:
                self._wp_idx = 0
                self._wp_prev_latlon = None
            self._wp_idx = min(self._wp_idx, len(self._wps) - 1)
        elif cmd.curve.WhichOneof("curve") == "racetrack":
            r = cmd.curve.racetrack
            lam = -1.0 if r.direction == vi_pb2.TURN_DIRECTION_CCW else 1.0
            self._race = (r.center.lat_deg, r.center.lon_deg, r.radius_m, r.leg_length_m,
                          math.radians(r.axis_heading_deg), lam)
            self._orbit = None
            if r.HasField("speed_mps"):
                self._spd = r.speed_mps
            if r.center.alt_m > 0:
                self._alt = r.center.alt_m
        else:
            o = cmd.curve.orbit
            lam = -1.0 if o.direction == vi_pb2.TURN_DIRECTION_CCW else 1.0
            self._orbit = (o.center.lat_deg, o.center.lon_deg, o.radius_m, lam)
            self._race = None
            if o.HasField("speed_mps"):
                self._spd = o.speed_mps
            if o.center.alt_m > 0:
                self._alt = o.center.alt_m
        self._kind = kind
        if not update:
            self._cmd_id = cmd.command_id
            self._executing = False
        return self._status(cmd.command_id,
                            _S.COMMAND_STATE_EXECUTING if self._executing else _S.COMMAND_STATE_ACCEPTED)

    def pending_status(self) -> Sequence[vi_pb2.FlightCommandStatus]:
        out, self._pending = self._pending, []
        return out

    # ---- 유도 계산 (L1 / PN / PNG) ----

    def turn_radius(self, v: float) -> float:
        return v * v / (G_MPS2 * math.tan(self.bank_max))

    def _point_guidance(self, vn: float, ve: float, dn: float, de: float, a_max: float, curv_ff: float = 0.0) -> float:
        if self.guidance_law == "pn":
            return pn_accel(vn, ve, dn, de, self.pn_gain, a_max)
        if self.guidance_law == "png":
            return png_accel(vn, ve, dn, de, self.pn_gain, a_max, curv_ff=curv_ff)
        return l1_point_accel(vn, ve, dn, de, a_max)

    def _hsa_accel(self, vn: float, ve: float, chi_d: float, a_max: float) -> float:
        vh = math.hypot(vn, ve)
        if vh < 1e-3:
            return 0.0
        # 목표 침로 방향 L1 거리 앞 가상 기준점 (모든 유도법칙 공통 적용 가능)
        l_ref = max(self.l1_dist_m, 40.0)
        dchi = wrap_pi_s(chi_d - math.atan2(ve, vn))
        if self.guidance_law == "l1":
            # L1 소각 근사: sin(dchi) * 2 V^2 / L1 (|dchi| > 90°이면 최대 횡가속도로 선회)
            if abs(dchi) >= 0.5 * math.pi:
                return math.copysign(a_max, dchi)
            return max(-a_max, min(a_max, 2.0 * vh * vh * math.sin(dchi) / l_ref))
        # PN / PNG: 목표 침로 방향 가상 기준점
        dn = l_ref * math.cos(chi_d)
        de = l_ref * math.sin(chi_d)
        return self._point_guidance(vn, ve, dn, de, a_max)

    def _waypoint_guidance(self, lat: float, lon: float, vn: float, ve: float, a_max: float) -> tuple[float, float, float]:
        wp = self._wps[self._wp_idx]
        vh = max(math.hypot(vn, ve), self.v_min)
        acc = max(wp.acceptance_radius_m or self.acceptance_radius_m, self.turn_radius(vh))
        dn, de = ned_offset_s(lat, lon, wp.position.lat_deg, wp.position.lon_deg)
        dist = math.hypot(dn, de)
        if dist < acc:
            self._wp_prev_latlon = (wp.position.lat_deg, wp.position.lon_deg)
            if self._wp_idx + 1 < len(self._wps):
                self._wp_idx += 1
            elif self._loop:
                self._wp_idx = 0
            else:
                self._finish_waypoints(wp, vh)
                return self._orbit_accel(lat, lon, vn, ve, a_max), self._spd, self._alt
            wp = self._wps[self._wp_idx]
            dn, de = ned_offset_s(lat, lon, wp.position.lat_deg, wp.position.lon_deg)
            dist = math.hypot(dn, de)
        if wp.HasField("speed_mps"):
            self._spd = wp.speed_mps
        if wp.position.alt_m > 0:
            self._alt = wp.position.alt_m
        self._hdg = math.atan2(de, dn)

        # 경로 구간(prev → curr) 위 L1 lookahead 기준점 계산
        ref_dn, ref_de = dn, de
        if self._wp_prev_latlon is not None and dist > self.l1_dist_m:
            pn, pe = ned_offset_s(lat, lon, self._wp_prev_latlon[0], self._wp_prev_latlon[1])
            seg_n, seg_e = dn - pn, de - pe
            seg_len = math.hypot(seg_n, seg_e)
            if seg_len > 1.0:
                un, ue = seg_n / seg_len, seg_e / seg_len
                # 기체의 선분 위 투영점: t_proj = -(pn*un + pe*ue)
                t_proj = max(0.0, min(seg_len, -(pn * un + pe * ue)))
                t_ref = min(seg_len, t_proj + self.l1_dist_m)
                ref_dn = pn + t_ref * un
                ref_de = pe + t_ref * ue

        return self._point_guidance(vn, ve, ref_dn, ref_de, a_max), self._spd, self._alt

    def _finish_waypoints(self, wp: vi_pb2.Waypoint, v: float) -> None:
        self._pending.append(self._status(self._cmd_id, _S.COMMAND_STATE_COMPLETED))
        radius = max(2.0 * self.turn_radius(max(v, self.v_min)), wp.acceptance_radius_m, 150.0)
        self._orbit = (wp.position.lat_deg, wp.position.lon_deg, radius, 1.0)
        self._race = None
        if wp.position.alt_m > 0:
            self._alt = wp.position.alt_m
        self._kind = "loiter"

    def _orbit_accel(self, lat: float, lon: float, vn: float, ve: float, a_max: float) -> float:
        if self._race is not None:
            clat, clon, r, leg, alpha, lam = self._race
            n, e = ned_offset_s(clat, clon, lat, lon)
            dn, de, kappa = _racetrack_lookahead(n, e, r, leg, alpha, lam, self.l1_dist_m)
            return self._point_guidance(vn, ve, dn, de, a_max, curv_ff=kappa)

        clat, clon, r, lam = self._orbit
        # 기체 → 중심 벡터
        dn_c, de_c = ned_offset_s(lat, lon, clat, clon)
        if self.guidance_law == "l1":
            return l1_loiter_accel(vn, ve, dn_c, de_c, r, lam, a_max)

        # PN / PNG: 원 위 전방 L1 기준점(원 밖이면 접선 진입점)
        d = math.hypot(dn_c, de_c)
        ang_c_to_p = math.atan2(-de_c, -dn_c)
        if d > r + self.l1_dist_m:
            ang_ref = ang_c_to_p + lam * math.acos(max(0.0, min(1.0, r / max(d, 1e-6))))
            curv_ff = 0.0
        else:
            ang_ref = ang_c_to_p + lam * min(self.l1_dist_m / max(r, 1.0), 0.45 * math.pi)
            curv_ff = lam / max(r, 1.0)
        ref_dn = dn_c + r * math.cos(ang_ref)
        ref_de = de_c + r * math.sin(ang_ref)
        return self._point_guidance(vn, ve, ref_dn, ref_de, a_max, curv_ff=curv_ff)

    # ---- 메인 스텝 ----

    def step(self, nav: vi_pb2.NavigationReport, dt_s: float) -> fa_pb2.ControlOutput:
        k = nav.kinematics
        lat, lon, alt = k.position.lat_deg, k.position.lon_deg, k.position.alt_m
        vn, ve, vd = k.velocity_ned_mps.x, k.velocity_ned_mps.y, k.velocity_ned_mps.z
        vh = math.hypot(vn, ve)
        va = math.sqrt(vh * vh + vd * vd)
        self._last_va = va
        if vh > 1.0:
            self._course = math.atan2(ve, vn)
        chi = self._course
        if self._hdg is None:
            self._hdg = chi
        if self._spd is None:
            self._spd = min(max(va, self.v_min), self.v_max)
        if self._alt is None or self._alt <= 0.0:
            self._alt = alt
        if self._wp_prev_latlon is None and self._kind == "waypoint":
            self._wp_prev_latlon = (lat, lon)

        if self._cmd_id and not self._executing and self._kind in ("hsa", "waypoint", "orbit"):
            self._executing = True
            self._pending.append(self._status(self._cmd_id, _S.COMMAND_STATE_EXECUTING))

        quat = (k.attitude.w, k.attitude.x, k.attitude.y, k.attitude.z)
        if quat == (0.0, 0.0, 0.0, 0.0):
            quat = (1.0, 0.0, 0.0, 0.0)
        p_rate = k.angular_rate_frd_rps.x
        q_rate = k.angular_rate_frd_rps.y
        r_rate = k.angular_rate_frd_rps.z
        # IMP-AGT-082: 오일러각·회전행렬을 순수 스칼라로 1회 계산해 컨트롤러에 재사용 (NumPy 배열 할당 제거)
        er = quat_to_euler_and_rot(quat)
        r00, r01, r02, r10, r11, r12, r20, r21, r22 = er[3], er[4], er[5], er[6], er[7], er[8], er[9], er[10], er[11]

        # 항법 관성 가속도 직접 좌표변환 (DEC-134: a_b = R^T·a_ned); 미설정 구형 입력만 Δv_ned/Δt 폴백
        if k.HasField("acceleration_ned_mps2"):
            ax_n = k.acceleration_ned_mps2.x
            ay_n = k.acceleration_ned_mps2.y
            az_n = k.acceleration_ned_mps2.z
            self._a_body_meas = (
                r00 * ax_n + r10 * ay_n + r20 * az_n,
                r01 * ax_n + r11 * ay_n + r21 * az_n,
                r02 * ax_n + r12 * ay_n + r22 * az_n,
            )
            self._a_lat_meas = (vn * ay_n - ve * ax_n) / max(vh, 1e-3)
        elif self._prev_v_ned is not None and dt_s > 1e-6:
            ax_n = (vn - self._prev_v_ned[0]) / dt_s
            ay_n = (ve - self._prev_v_ned[1]) / dt_s
            az_n = (vd - self._prev_v_ned[2]) / dt_s
            self._a_body_meas = (
                r00 * ax_n + r10 * ay_n + r20 * az_n,
                r01 * ax_n + r11 * ay_n + r21 * az_n,
                r02 * ax_n + r12 * ay_n + r22 * az_n,
            )
            self._a_lat_meas = (vn * ay_n - ve * ax_n) / max(vh, 1e-3)
        else:
            self._a_body_meas = (0.0, 0.0, 0.0)
            self._a_lat_meas = 0.0
        self._prev_v_ned = (vn, ve, vd)

        a_max = G_MPS2 * math.tan(self.bank_max)
        v_d = max(self.v_min, min(self.v_max, self._spd))
        h_d = self._alt
        if self._kind == "waypoint":
            a_lat_cmd, v_d, h_d = self._waypoint_guidance(lat, lon, vn, ve, a_max)
            v_d = max(self.v_min, min(self.v_max, v_d))
        elif self._kind in ("orbit", "loiter"):
            a_lat_cmd = self._orbit_accel(lat, lon, vn, ve, a_max)
        else:
            a_lat_cmd = self._hsa_accel(vn, ve, self._hdg, a_max)
        self._last_a_lat_cmd = a_lat_cmd

        if self._prev_delta is None:
            tr = trim_for_speed(v_d, h_m=alt)
            self._prev_delta = (tr["aileron"], tr["elevator"], tr["rudder"], tr["throttle"])

        if self.control_law == "three_loop":
            da, de, dr, d_thr = self.ap3_ctrl.update(
                alt, vn, ve, vd, quat, p_rate, q_rate, r_rate,
                self._a_body_meas, h_d, v_d, a_lat_cmd, dt_s,
                delta_prev=self._prev_delta, a_lat_meas=self._a_lat_meas,
                _euler_rot=er,
            )
        else:
            da, de, dr, d_thr = self.pid_ctrl.update(
                alt, vn, ve, vd, quat, p_rate, q_rate, r_rate,
                h_d, v_d, a_lat_cmd, dt_s,
                delta_prev=self._prev_delta, a_lat_meas=self._a_lat_meas,
                _euler_rot=er,
            )

        da = max(-SURF_LIM_RAD, min(SURF_LIM_RAD, da))
        de = max(-SURF_LIM_RAD, min(SURF_LIM_RAD, de))
        dr = max(-SURF_LIM_RAD, min(SURF_LIM_RAD, dr))
        d_thr = max(0.0, min(1.0, d_thr))
        self._prev_delta = (da, de, dr, d_thr)

        out = fa_pb2.ControlOutput()
        ac = out.actuator
        ac.aileron = da
        ac.elevator = de
        ac.rudder = dr
        ac.throttle = d_thr
        return out


class Dof6PidFlightAutonomy(_Dof6FlightAutonomyBase):
    """Law 1: Cascade PID 6-DoF FA 플러그인 (`dof6_pid`)."""
    _DEFAULT_CONTROL_LAW = "pid"
    _DEFAULT_GUIDANCE_LAW = "l1"
    PARAMS = _make_params("pid", "l1")


class Dof6ThreeLoopFlightAutonomy(_Dof6FlightAutonomyBase):
    """Law 2: Three-Loop Topology 6-DoF FA 플러그인 (`dof6_3loop`)."""
    _DEFAULT_CONTROL_LAW = "three_loop"
    _DEFAULT_GUIDANCE_LAW = "l1"
    PARAMS = _make_params("three_loop", "l1")

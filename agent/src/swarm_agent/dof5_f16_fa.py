"""5-DoF F-16 FA 플러그인 (`dof5_f16`, IMP-AGT-090, OPN-098 A안, docs/67_dof5_f16_design.md).

FlightCommand(HSA / Waypoint / Curve[Orbit, Racetrack]) -> ControlOutput.attitude(AttitudeCmd):
- OPN-098 A안 규약 (C++ Dof5F16Model과 동일):
    * roll_rad     = mu_cmd      (속도축 뱅크각 명령 [rad])
    * pitch_rad    = alpha_cmd   (받음각 명령 [rad], [-10°, +20°] jang_2012 기준)
    * yaw_rate_rps = 0.0         (협조선회 beta=0)
    * throttle     = delta_th    ([0, 1.5]: MIL 0..1, A/B 1..1.5)
- 내부 제어: 5-DoF NDI(양력 역변환) + TECS/항력 보상 추력 제어 + AOA/9g 리미터 +
  Auto-GCAS Hard Deck RTA(h_min = 304.8 m / 1,000 ft).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from swarm.v1 import common_pb2, fa_pb2, vi_pb2
from swarm_api import FlightAutonomy, ParamDef, ParamLayer, racetrack
from swarm_api.geo import G_MPS2, ned_offset_s, wrap_pi_s

_A, _C, _G = ParamLayer.AIRFRAME, ParamLayer.CONTROL, ParamLayer.GUIDANCE
_S = common_pb2
DEG2RAD = math.pi / 180.0

# ISA 표준 대기 상수 (DEC-133 대류권 + 성층권)
_RHO_0 = 1.225
_T_0 = 288.15
_LAPSE = 0.0065
_TROPOPAUSE_M = 11000.0
_T_STRAT = 216.65
_R_AIR = 287.05
_GAMMA_AIR = 1.4


def _isa_atmosphere(alt_m: float) -> tuple[float, float]:
    h = max(0.0, min(20000.0, alt_m))
    if h <= _TROPOPAUSE_M:
        temp = _T_0 - _LAPSE * h
        rho = _RHO_0 * (temp / _T_0) ** (G_MPS2 / (_LAPSE * _R_AIR) - 1.0)
    else:
        temp = _T_STRAT
        rho_11 = _RHO_0 * (_T_STRAT / _T_0) ** (G_MPS2 / (_LAPSE * _R_AIR) - 1.0)
        rho = rho_11 * math.exp(-G_MPS2 * (h - _TROPOPAUSE_M) / (_R_AIR * _T_STRAT))
    return rho, math.sqrt(_GAMMA_AIR * _R_AIR * temp)


def _quat_roll_rad(qw: float, qx: float, qy: float, qz: float) -> float:
    sinr_cosp = 2.0 * (qw * qx + qy * qz)
    cosr_cosp = 1.0 - 2.0 * (qx * qx + qy * qy)
    return math.atan2(sinr_cosp, cosr_cosp)


PARAMS: tuple[ParamDef, ...] = (
    # 기체 계층 (jang_2012 원문 확정 기본값)
    ParamDef("min_speed_mps", 50.0, _A, "m/s", 20.0, 200.0, "최소 속력", runtime=False),
    ParamDef("max_speed_mps", 720.0, _A, "m/s", 100.0, 900.0, "최대 속력", runtime=False),
    ParamDef("max_climb_mps", 180.0, _A, "m/s", 10.0, 400.0, "최대 상승·하강률", runtime=False),
    ParamDef("max_bank_deg", 85.0, _A, "deg", 10.0, 89.0, "최대 뱅크각", runtime=False),
    ParamDef("max_altitude_m", 20000.0, _A, "m", 1000.0, 25000.0, "최대 고도", runtime=False),
    ParamDef("mass_kg", 8272.6, _A, "kg", 2000.0, 25000.0, "기체 질량 (jang_2012)", runtime=False),
    ParamDef("wing_area_m2", 27.87, _A, "m^2", 5.0, 100.0, "주익 면적", runtime=False),
    ParamDef("nz_max", 9.0, _A, "g", 2.0, 12.0, "최대 수직 하중배수", runtime=False),
    ParamDef("nz_min", -3.0, _A, "g", -6.0, 0.0, "최소 수직 하중배수", runtime=False),
    ParamDef("alpha_max_deg", 20.0, _A, "deg", 5.0, 45.0, "최대 받음각", runtime=False),
    ParamDef("alpha_min_deg", -10.0, _A, "deg", -20.0, 0.0, "최소 받음각", runtime=False),
    ParamDef("roll_rate_max_deg", 200.0, _A, "deg/s", 60.0, 360.0, "최대 롤 각속도", runtime=False),
    ParamDef("max_throttle", 1.5, _A, "", 1.0, 2.0, "최대 스로틀 (MIL 0..1, A/B 1..1.5)", runtime=False),
    ParamDef("hard_deck_m", 304.8, _A, "m", 0.0, 3000.0, "최저 안전 고도 (Hard Deck RTA)", runtime=False),
    # 제어·유도 계층
    ParamDef("rta_enabled", True, _C, "", description="Hard Deck Auto-GCAS RTA 활성화"),
    ParamDef("k_heading", 1.4, _C, "1/s", 0.1, 6.0, "침로 오차 → 횡가속도 이득"),
    ParamDef("k_alt", 0.0028, _C, "rad/m", 0.0005, 0.02, "고도 오차 → 목표 경로각 이득"),
    ParamDef("k_gamma", 2.0, _C, "1/s", 0.2, 6.0, "경로각 추종 이득"),
    ParamDef("k_speed", 0.6, _C, "1/s", 0.05, 3.0, "속도 오차 비례 이득"),
    ParamDef("ki_speed", 0.08, _C, "1/s^2", 0.0, 1.0, "속도 오차 적분 이득 (AW)"),
    ParamDef("acceptance_radius_m", 150.0, _G, "m", 10.0, 10000.0, "Waypoint 수락 반경 기본값"),
    ParamDef("k_orbit", 2.2, _G, "", 0.1, 10.0, "Orbit 선회 수렴 이득"),
    ParamDef("racetrack_guidance", "dubins", _G, "", description="레이스트랙 유도", choices=racetrack.GUIDANCE),
)
_FLOAT_DEFAULTS: dict[str, float] = {d.name: float(d.default) for d in PARAMS if isinstance(d.default, float)}

# 기종별 5-DoF 물리 파라미터 정합 테이블 (IMP-AGT-094, C++ dof5_f16 프리셋과 동일 상수)
AIRFRAME_PRESETS: dict[str, dict[str, float]] = {
    "f16": {
        "mass_kg": 8272.6,
        "wing_area_m2": 27.87,
        "nz_max": 9.0,
        "alpha_max_deg": 20.0,
        "roll_rate_max_deg": 200.0,
        "cl_max_sub": 1.92,
        "t_mil_sl_n": 58000.0,
        "t_max_sl_n": 108000.0,
    },
    "fa18": {
        "mass_kg": 14800.0,
        "wing_area_m2": 37.16,
        "nz_max": 7.5,
        "alpha_max_deg": 35.0,
        "roll_rate_max_deg": 220.0,
        "cl_max_sub": 2.35,
        "t_mil_sl_n": 98000.0,
        "t_max_sl_n": 156000.0,
    },
    "f15": {
        "mass_kg": 16500.0,
        "wing_area_m2": 56.50,
        "nz_max": 9.0,
        "alpha_max_deg": 22.0,
        "roll_rate_max_deg": 185.0,
        "cl_max_sub": 1.95,
        "t_mil_sl_n": 130000.0,
        "t_max_sl_n": 212000.0,
    },
    "red_degraded": {
        "mass_kg": 11500.0,
        "wing_area_m2": 27.87,
        "nz_max": 7.0,
        "alpha_max_deg": 18.0,
        "roll_rate_max_deg": 150.0,
        "cl_max_sub": 1.65,
        "t_mil_sl_n": 52000.0,
        "t_max_sl_n": 92000.0,
    },
}


class Dof5F16FlightAutonomy(FlightAutonomy):
    """5-DoF 전투기(F-16 / F/A-18 / F-15 / red_degraded) NDI + TECS + Hard Deck RTA FA 플러그인 (`dof5_f16`)."""

    PARAMS = PARAMS

    def on_init(self, entity_id: str, params: Mapping[str, Any]) -> vi_pb2.FlightCapability:
        self.entity_id = entity_id
        self.airframe = str(params.get("airframe", "f16")).lower()
        preset = AIRFRAME_PRESETS.get(self.airframe, AIRFRAME_PRESETS["f16"])

        self.p = dict(_FLOAT_DEFAULTS)
        for k, v in preset.items():
            if k in self.p:
                self.p[k] = float(v)
        # 사용자가 fa_params에서 명시적으로 F-16 기본값과 다른 값을 지정한 경우 우선 존중
        for k, v in params.items():
            if k in _FLOAT_DEFAULTS:
                fv = float(v)
                if self.airframe == "f16" or abs(fv - _FLOAT_DEFAULTS[k]) > 1e-9:
                    self.p[k] = fv

        self._cl_max_sub = float(preset["cl_max_sub"])
        self._t_mil_sl_n = float(preset["t_mil_sl_n"])
        self._t_max_sl_n = float(preset["t_max_sl_n"])
        self.rta_enabled = bool(params.get("rta_enabled", True))
        self.race_guidance = str(params.get("racetrack_guidance", "dubins"))
        if self.race_guidance not in racetrack.GUIDANCE:
            self.race_guidance = "dubins"

        self.v_min = self.p["min_speed_mps"]
        self.v_max = self.p["max_speed_mps"]
        self.bank_max = math.radians(self.p["max_bank_deg"])
        self.alpha_max = math.radians(self.p["alpha_max_deg"])
        self.alpha_min = math.radians(self.p["alpha_min_deg"])

        self._cmd_id = ""
        self._kind = ""
        self._executing = False
        self._pending: list[vi_pb2.FlightCommandStatus] = []
        self._hdg: float | None = None
        self._spd: float | None = None
        self._alt: float | None = None
        self._wps: list[vi_pb2.Waypoint] = []
        self._wp_idx = 0
        self._loop = False
        self._orbit: tuple[float, float, float, float] | None = None
        self._race: tuple[float, float, float, float, float, float] | None = None

        self._int_v = 0.0
        self._rta_active = False

        return vi_pb2.FlightCapability(
            min_speed_mps=self.v_min,
            max_speed_mps=self.v_max,
            max_climb_mps=self.p["max_climb_mps"],
            max_bank_deg=self.p["max_bank_deg"],
            max_altitude_m=self.p["max_altitude_m"],
            supports_hsa=True,
            supports_waypoint=True,
            supports_curve=True,
        )

    def on_params(self, values: Mapping[str, Any], changed: Mapping[str, Any]) -> None:
        for k in changed:
            if k in _FLOAT_DEFAULTS:
                self.p[k] = float(values[k])
        if "rta_enabled" in changed:
            self.rta_enabled = bool(values["rta_enabled"])
        if "racetrack_guidance" in changed and values["racetrack_guidance"] in racetrack.GUIDANCE:
            self.race_guidance = str(values["racetrack_guidance"])

    def _status(self, cmd_id: str, state: int, reason: str = "") -> vi_pb2.FlightCommandStatus:
        return vi_pb2.FlightCommandStatus(command_id=cmd_id, state=state, reason=reason)

    def _validate(self, cmd: vi_pb2.FlightCommand, mode: str | None) -> str:
        if mode is None:
            return "empty flight command"
        if mode == "hsa":
            h = cmd.hsa
            if h.HasField("speed_mps") and not math.isfinite(h.speed_mps):
                return "invalid speed_mps"
            if h.HasField("altitude_m") and not math.isfinite(h.altitude_m):
                return "invalid altitude_m"
            if h.HasField("heading_deg") and not math.isfinite(h.heading_deg):
                return "invalid heading_deg"
        elif mode == "waypoint":
            if not cmd.waypoint.waypoints:
                return "empty waypoints"
        elif mode == "curve":
            c = cmd.curve.WhichOneof("curve")
            if c == "orbit" and cmd.curve.orbit.radius_m <= 0.0:
                return "invalid orbit radius"
            if c == "racetrack" and cmd.curve.racetrack.radius_m <= 0.0:
                return "invalid racetrack radius"
            if c is None:
                return "empty curve"
        return ""

    def on_command(self, cmd: vi_pb2.FlightCommand) -> vi_pb2.FlightCommandStatus:
        mode = cmd.WhichOneof("mode")
        reason = self._validate(cmd, mode)
        if reason:
            return self._status(cmd.command_id, _S.COMMAND_STATE_REJECTED, reason)
        kind = "orbit" if mode == "curve" else str(mode)
        update = cmd.command_id == self._cmd_id and kind == self._kind
        if not update and self._cmd_id and self._kind:
            self._pending.append(self._status(self._cmd_id, _S.COMMAND_STATE_CANCELLED, "superseded"))

        if mode == "hsa":
            h = cmd.hsa
            if h.HasField("heading_deg"):
                self._hdg = math.radians(h.heading_deg)
            if h.HasField("speed_mps"):
                self._spd = max(self.v_min, min(self.v_max, h.speed_mps))
            if h.HasField("altitude_m") and h.altitude_m > 0.0:
                self._alt = h.altitude_m
        elif mode == "waypoint":
            self._wps = list(cmd.waypoint.waypoints)
            self._wp_idx = 0
            self._loop = cmd.waypoint.loop
        elif mode == "curve":
            c = cmd.curve.WhichOneof("curve")
            if c == "orbit":
                o = cmd.curve.orbit
                lam = -1.0 if o.direction == vi_pb2.TURN_DIRECTION_CCW else 1.0
                self._orbit = (o.center.lat_deg, o.center.lon_deg, o.radius_m, lam)
                self._race = None
                if o.center.alt_m > 0.0:
                    self._alt = o.center.alt_m
                if o.HasField("speed_mps"):
                    self._spd = max(self.v_min, min(self.v_max, o.speed_mps))
            else:
                r = cmd.curve.racetrack
                lam = -1.0 if r.direction == vi_pb2.TURN_DIRECTION_CCW else 1.0
                self._race = (
                    r.center.lat_deg, r.center.lon_deg, r.radius_m, r.leg_length_m,
                    math.radians(r.axis_heading_deg), lam,
                )
                self._orbit = None
                if r.center.alt_m > 0.0:
                    self._alt = r.center.alt_m
                if r.HasField("speed_mps"):
                    self._spd = max(self.v_min, min(self.v_max, r.speed_mps))

        self._cmd_id = cmd.command_id
        self._kind = kind
        if update and self._executing:
            return self._status(cmd.command_id, _S.COMMAND_STATE_EXECUTING)
        self._executing = False
        return self._status(cmd.command_id, _S.COMMAND_STATE_ACCEPTED)

    def pending_status(self) -> Sequence[vi_pb2.FlightCommandStatus]:
        out = self._pending
        self._pending = []
        return out

    def _guidance_targets(
        self, lat: float, lon: float, alt: float, chi: float, va: float
    ) -> tuple[float, float, float]:
        """(target_heading_rad, target_speed_mps, target_alt_m) 반환."""
        hdg = chi if self._hdg is None else self._hdg
        spd = max(self.v_min, min(self.v_max, va if self._spd is None else self._spd))
        tgt_alt = alt if self._alt is None else self._alt

        if self._kind == "waypoint" and self._wps:
            wp = self._wps[self._wp_idx]
            dn, de = ned_offset_s(lat, lon, wp.position.lat_deg, wp.position.lon_deg)
            dist = math.hypot(dn, de)
            acc_r = wp.acceptance_radius_m if wp.acceptance_radius_m > 0.0 else self.p["acceptance_radius_m"]
            if dist <= acc_r:
                if self._wp_idx + 1 < len(self._wps):
                    self._wp_idx += 1
                    wp = self._wps[self._wp_idx]
                    dn, de = ned_offset_s(lat, lon, wp.position.lat_deg, wp.position.lon_deg)
                elif self._loop:
                    self._wp_idx = 0
                    wp = self._wps[0]
                    dn, de = ned_offset_s(lat, lon, wp.position.lat_deg, wp.position.lon_deg)
                else:
                    self._pending.append(self._status(self._cmd_id, _S.COMMAND_STATE_COMPLETED))
                    self._kind = "hsa"
                    self._hdg = chi
                    self._executing = False
            hdg = math.atan2(de, dn)
            if wp.position.alt_m > 0.0:
                tgt_alt = wp.position.alt_m
            if wp.HasField("speed_mps"):
                spd = max(self.v_min, min(self.v_max, wp.speed_mps))

        elif self._kind == "orbit":
            if self._orbit is not None:
                clat, clon, rad, lam = self._orbit
                dn, de = ned_offset_s(clat, clon, lat, lon)
                d = max(math.hypot(dn, de), 1.0)
                phi_c = math.atan2(de, dn)
                hdg = wrap_pi_s(phi_c + lam * (0.5 * math.pi + math.atan(self.p["k_orbit"] * (d - rad) / max(rad, 1.0))))
            elif self._race is not None:
                clat, clon, rad, leg, axis, lam = self._race
                dn, de = ned_offset_s(clat, clon, lat, lon)
                hdg = racetrack.vector_field_course(dn, de, rad, leg, axis, lam, 0.3, 0.2)

        return hdg, spd, tgt_alt

    def step(self, nav: vi_pb2.NavigationReport, dt_s: float) -> fa_pb2.ControlOutput:
        k = nav.kinematics
        lat = k.position.lat_deg
        lon = k.position.lon_deg
        alt = max(0.0, k.position.alt_m)
        vn = k.velocity_ned_mps.x
        ve = k.velocity_ned_mps.y
        vd = k.velocity_ned_mps.z
        vh = math.hypot(vn, ve)
        va = max(30.0, math.hypot(vh, vd))
        chi = math.atan2(ve, vn) if vh > 1e-3 else 0.0
        gamma = math.asin(max(-0.999, min(0.999, -vd / va)))
        q = k.attitude
        mu_now = _quat_roll_rad(q.w, q.x, q.y, q.z) if (q.w or q.x or q.y or q.z) else 0.0

        if self._hdg is None:
            self._hdg = chi
        if self._spd is None:
            self._spd = max(self.v_min, min(self.v_max, va))
        if self._alt is None:
            self._alt = max(self.p["hard_deck_m"] + 200.0, alt)

        if self._cmd_id and self._kind and not self._executing:
            self._pending.append(self._status(self._cmd_id, _S.COMMAND_STATE_EXECUTING))
            self._executing = True

        hdg_c, spd_c, alt_c = self._guidance_targets(lat, lon, alt, chi, va)

        rho, a_sound = _isa_atmosphere(alt)
        mach = va / a_sound
        qbar = 0.5 * rho * va * va
        m = self.p["mass_kg"]
        s_wing = self.p["wing_area_m2"]
        w = m * G_MPS2
        q_s = max(qbar * s_wing, 1.0)

        # 공력 계수 (기종별 cl_max_sub 정합)
        cl_alpha = 4.0 if mach < 1.1 else max(2.2, 4.0 - 1.5 * (mach - 1.1))
        cl_max = self._cl_max_sub if mach < 0.85 else max(1.0, self._cl_max_sub - 0.8 * (mach - 0.85))
        cd0 = 0.025 if mach < 0.85 else 0.070
        nz_aero = max(0.5, (q_s * cl_max) / w)

        # 외부 유도: 방위각·고도 -> 직교 가속도 -> BTT (nz_c, mu_c)
        d_chi = wrap_pi_s(hdg_c - chi)
        a_lat = max(-self.p["nz_max"] * G_MPS2, min(self.p["nz_max"] * G_MPS2,
                    self.p["k_heading"] * va * max(-1.2, min(1.2, d_chi))))
        gamma_c = max(-0.75, min(0.75, self.p["k_alt"] * (alt_c - alt)))
        a_up = max(-3.0 * G_MPS2, min(self.p["nz_max"] * G_MPS2, self.p["k_gamma"] * va * (gamma_c - gamma)))

        f_up = a_up + G_MPS2 * math.cos(gamma)
        f_mag = math.hypot(a_lat, f_up)
        if f_mag < 0.25 * G_MPS2:
            nz_c, mu_c = 1.0, 0.0
        else:
            mu_c = math.atan2(a_lat, f_up)
            mu_c = max(-self.bank_max, min(self.bank_max, mu_c))
            nz_c = f_mag / G_MPS2

        # 실속 / 저속·고피치 에너지 보호 RTA / 과속 보호
        v_stall = math.sqrt(2.0 * w / max(rho * s_wing * cl_max, 1e-6))
        v_min_safe = max(self.v_min, 1.18 * v_stall)
        throttle_override: float | None = None
        self._rta_active = False

        if (va < 115.0 and gamma > math.radians(15.0)) or (va < 95.0 and gamma > 0.0):
            # 저속·고피치 에너지 보호: 날개 수평 + 기수 하강(언로드) + 최대 추력
            self._rta_active = True
            mu_c = 0.0
            nz_c = 0.25 if gamma > math.radians(25.0) else 0.55
            throttle_override = self.p["max_throttle"]
        elif va < max(v_min_safe, 105.0):
            nz_c = min(nz_c, max(0.8, min(1.8, 0.70 * nz_aero)))
            throttle_override = self.p["max_throttle"]
        elif va > self.v_max * 0.96 or mach > 1.92:
            throttle_override = 0.0

        # Hard Deck Auto-GCAS RTA (저고도 충돌 방지가 최우선)
        if self.rta_enabled:
            v_down = max(0.0, -va * math.sin(gamma))
            n_pull = max(2.0, min(7.0, 0.85 * nz_aero))
            h_stop = (v_down * v_down) / (2.0 * (n_pull - 1.0) * G_MPS2) + v_down * 1.8 + 165.0
            margin = alt - self.p["hard_deck_m"]
            if (margin < h_stop and gamma < 0.10) or (margin < 220.0 and gamma < 0.18):
                self._rta_active = True
                mu_c = 0.0
                nz_c = min(7.5, 0.90 * nz_aero) if abs(mu_now) < 0.95 else 0.4
                if va < 160.0 or gamma < -0.25:
                    throttle_override = self.p["max_throttle"]

        # g-Limiter & NDI 양력 역변환 -> alpha_cmd
        nz_c = max(self.p["nz_min"], min(min(self.p["nz_max"], 0.96 * nz_aero), nz_c))
        cl_req = (nz_c * w) / q_s
        alpha_cmd = (cl_req - 0.04) / max(cl_alpha, 1e-6)
        alpha_cmd = max(self.alpha_min, min(self.alpha_max, alpha_cmd))

        # TECS / 항력 보상 추력 NDI + 속도 PI (Anti-Windup)
        max_th = self.p["max_throttle"]
        if throttle_override is not None:
            throttle_cmd = max(0.0, min(max_th, throttle_override))
            self._int_v *= 0.95
        else:
            v_tgt = max(v_min_safe, min(self.v_max * 0.95, spd_c))
            e_v = v_tgt - va
            cl_est = max(-cl_max, min(cl_max, 0.04 + cl_alpha * alpha_cmd))
            drag_est = q_s * (cd0 + 0.145 * (cl_est - 0.05) ** 2)
            a_v_cmd = self.p["k_speed"] * e_v + self.p["ki_speed"] * self._int_v
            t_req = (drag_est + w * math.sin(gamma) + m * a_v_cmd) / max(math.cos(alpha_cmd), 0.3)
            # 기종별 추력 스케일 (해면 MIL/A/B 기준, 밀도비 보정)
            sigma = rho / _RHO_0
            t_mil = max(8000.0, self._t_mil_sl_n * (sigma ** 0.75) * (1.0 + 0.15 * min(mach, 1.2)))
            t_max = max(15000.0, self._t_max_sl_n * (sigma ** 0.75) * (1.0 + 0.25 * min(mach, 1.2)))
            if t_req <= 0.0:
                throttle_cmd = 0.0
            elif t_req <= t_mil:
                throttle_cmd = t_req / t_mil
            else:
                throttle_cmd = 1.0 + (max_th - 1.0) * min(1.0, (t_req - t_mil) / max(t_max - t_mil, 1.0))
            throttle_cmd = max(0.0, min(max_th, throttle_cmd))
            sat_hi = throttle_cmd >= max_th - 1e-3 and e_v > 0.0
            sat_lo = throttle_cmd <= 1e-3 and e_v < 0.0
            if not (sat_hi or sat_lo):
                self._int_v = max(-40.0, min(40.0, self._int_v + e_v * max(dt_s, 1e-3)))

        out = fa_pb2.ControlOutput()
        att = out.attitude
        att.roll_rad = mu_c
        att.pitch_rad = alpha_cmd
        att.yaw_rate_rps = 0.0
        att.throttle = throttle_cmd
        return out

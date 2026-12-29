"""5-DoF F-16 GNC 제어기: NDI + TECS + 비행영역 보호 + Hard Deck RTA (docs/67_dof5_f16_design.md §3).

- 외부 유도: HSA, 3D 추격(Lead/Pure/Lag Pursuit), 직접 기동(maneuver), 3D 가속도(accel)
- Bank-to-Turn(BTT) 변환: 임의 3D 가속도 명령 -> (n_z, mu)
- 내부 5-DoF NDI: 양력 역변환(alpha_c), 롤 PI+AW(pw_c), 항력 보상 추력 NDI+PI(throttle_c)
- Hard Deck Run-Time Assurance(RTA): Auto-GCAS 방식(배면 시 언로드+롤 복귀 후 최대 풀업)으로
  최저 고도(1,000 ft = 304.8 m) 침범을 원천 차단한다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .dof5_f16 import (
    ALPHA,
    ALT,
    F16Dof5Dynamics,
    G_MPS2,
    PA,
    VA,
    X_E,
    X_N,
    isa_atmosphere,
    wind_euler,
    wrap_pi,
)
from .gun_wez import compute_lead_aim_point


@dataclass(frozen=True)
class GncCommand:
    """5-DoF GNC 상위 명령."""

    mode: str = "hsa"  # "hsa" | "pursuit" | "maneuver" | "accel"

    # mode == "hsa"
    heading_rad: float = 0.0
    speed_mps: float = 220.0
    alt_m: float = 3000.0

    # mode == "pursuit"
    target_pos_ned: np.ndarray | None = None
    target_vel_ned: np.ndarray | None = None
    target_acc_ned: np.ndarray | None = None
    pursuit_type: str = "pure"  # "lead" | "pure" | "lag"
    lag_distance_m: float = 250.0
    muzzle_velocity_mps: float = 1030.0

    # mode == "maneuver" (직접 5-DoF 기동 또는 RL 연속 행동)
    nz_cmd: float = 1.0
    mu_cmd: float | None = None
    roll_rate_cmd: float | None = None
    throttle_cmd: float | None = None

    # mode == "accel"
    acc_cmd_ned: np.ndarray | None = None


class F16GncController:
    """5-DoF F-16 NDI + TECS + Hard Deck RTA 제어기."""

    def __init__(self, dyn: F16Dof5Dynamics, rta_enabled: bool = True) -> None:
        self.dyn = dyn
        self.p = dyn.p
        self.rta_enabled = rta_enabled
        self._int_v: float = 0.0
        self._int_mu: float = 0.0
        self.rta_active: bool = False

    def reset(self) -> None:
        self._int_v = 0.0
        self._int_mu = 0.0
        self.rta_active = False

    def _aero_nz_limit(self, qbar: float, mach: float) -> float:
        """현재 동압·마하수에서 공력 양력 한계로 발생 가능한 최대 하중배수."""
        cl_m = self.dyn.cl_max(mach)
        w = self.p.mass_kg * G_MPS2
        return max(0.5, (qbar * self.p.wing_area_m2 * cl_m) / w)

    def _accel_ned_to_btt(self, x: np.ndarray, acc_ned: np.ndarray) -> tuple[float, float]:
        """3D NED 가속도 명령 -> Bank-to-Turn (nz_cmd, mu_cmd) 정확 변환."""
        chi, gamma, _ = wind_euler(x)
        c_chi, s_chi = math.cos(chi), math.sin(chi)
        c_gam, s_gam = math.cos(gamma), math.sin(gamma)

        # 비력 벡터 f_c = a_c - g_ned (g_ned = [0, 0, +g])
        f_ned = acc_ned + np.array([0.0, 0.0, -G_MPS2], dtype=float)
        y0 = np.array([-s_chi, c_chi, 0.0], dtype=float)
        z0 = np.array([s_gam * c_chi, s_gam * s_chi, c_gam], dtype=float)

        f_right = float(np.dot(f_ned, y0))
        f_up = float(-np.dot(f_ned, z0))
        mag = math.hypot(f_right, f_up)

        # 요구 비력이 작고 수평 부근이면 불필요한 배면 롤을 피함
        if mag < 0.25 * G_MPS2:
            return 1.0, 0.0
        mu_c = math.atan2(f_right, f_up)
        nz_c = mag / G_MPS2
        return nz_c, mu_c

    def _pursuit_accel_ned(self, x: np.ndarray, cmd: GncCommand) -> np.ndarray:
        """3D Lead / Pure / Lag 추격 유도(비례항법 + 지향 보정) 가속도 명령."""
        pos = np.array([float(x[X_N]), float(x[X_E]), -float(x[ALT])], dtype=float)
        va = max(30.0, float(x[VA]))
        chi, gamma, _ = wind_euler(x)
        c_gam, s_gam = math.cos(gamma), math.sin(gamma)
        c_chi, s_chi = math.cos(chi), math.sin(chi)
        vel = np.array([va * c_gam * c_chi, va * c_gam * s_chi, -va * s_gam], dtype=float)
        v_unit = vel / va

        tgt_pos = np.zeros(3) if cmd.target_pos_ned is None else cmd.target_pos_ned
        tgt_vel = np.zeros(3) if cmd.target_vel_ned is None else cmd.target_vel_ned

        if cmd.pursuit_type == "lead":
            aim_pos, _ = compute_lead_aim_point(
                pos, vel, tgt_pos, tgt_vel, cmd.target_acc_ned, cmd.muzzle_velocity_mps
            )
            nav_gain = 4.2
        elif cmd.pursuit_type == "lag":
            tv_norm = float(np.linalg.norm(tgt_vel))
            tv_u = tgt_vel / tv_norm if tv_norm > 1.0 else v_unit
            aim_pos = tgt_pos - tv_u * cmd.lag_distance_m
            nav_gain = 3.2
        else:
            aim_pos = tgt_pos
            nav_gain = 3.6

        rel = aim_pos - pos
        rng = float(np.linalg.norm(rel))
        if rng < 1.0:
            return np.zeros(3, dtype=float)
        los_u = rel / rng

        # 근거리(<1.2 km) 기총 추종에서는 속도벡터 대신 실제 기수(nose) 벡터 오차를 사용해
        # 선회 중 받음각(alpha) 오프셋을 보상하고 기수를 WEZ 콘 안으로 정밀 정렬한다.
        ref_u = self.dyn.nose_unit_ned(x) if rng < 1200.0 and cmd.pursuit_type in ("pure", "lead") else v_unit
        perp = los_u - float(np.dot(los_u, ref_u)) * ref_u
        perp_norm = float(np.linalg.norm(perp))
        ang_err = math.acos(float(np.clip(np.dot(ref_u, los_u), -1.0, 1.0)))

        # 근거리·소각도에서는 정밀 추종, 대각도에서는 최대 선회
        if perp_norm > 1e-6:
            dir_u = perp / perp_norm
        else:
            # 정후방(180 deg) 특이점 해소: 우측 수평 선회
            dir_u = np.array([-s_chi, c_chi, 0.0], dtype=float)

        a_mag = min(self.p.nz_max * G_MPS2, nav_gain * va * min(ang_err, 1.2) / max(0.30, min(rng / va, 2.5)))

        # 3D 비례항법(PN) 항 추가 (Lead/Pure 정밀도 향상)
        v_rel = tgt_vel - vel
        omega_los = np.cross(rel, v_rel) / max(rng * rng, 100.0)
        a_pn = 3.0 * np.cross(omega_los, vel)

        a_total = dir_u * a_mag + (0.35 if rng < 1000.0 else 0.55) * a_pn
        # 속도 방향 성분 제거 (순수 직교 기동 가속도)
        a_total = a_total - float(np.dot(a_total, v_unit)) * v_unit
        return a_total

    def _hsa_accel_ned(self, x: np.ndarray, cmd: GncCommand) -> np.ndarray:
        """Heading / Speed / Altitude(HSA) 외부 유도 -> 3D 직교 가속도 명령."""
        va = max(30.0, float(x[VA]))
        alt = float(x[ALT])
        chi, gamma, _ = wind_euler(x)

        # 방위각 오차 -> 수평 우측 횡가속도
        d_chi = wrap_pi(cmd.heading_rad - chi)
        a_lat = max(-4.0 * G_MPS2, min(4.0 * G_MPS2, 1.2 * va * max(-0.8, min(0.8, d_chi))))

        # 고도 오차 -> 목표 경로각 -> 수직 가속도
        dh = cmd.alt_m - alt
        gamma_c = max(-0.45, min(0.45, 0.0025 * dh))
        a_up = max(-3.0 * G_MPS2, min(3.5 * G_MPS2, 1.8 * va * (gamma_c - gamma)))

        c_chi, s_chi = math.cos(chi), math.sin(chi)
        c_gam, s_gam = math.cos(gamma), math.sin(gamma)
        y0 = np.array([-s_chi, c_chi, 0.0], dtype=float)
        z0 = np.array([s_gam * c_chi, s_gam * s_chi, c_gam], dtype=float)
        return a_lat * y0 - a_up * z0

    def compute(self, x: np.ndarray, cmd: GncCommand, dt: float = 0.02) -> np.ndarray:
        """현재 상태 x 와 상위 명령 cmd 로부터 5-DoF 제어입력 [alpha_cmd, pw_cmd, throttle_cmd] 산출."""
        alt = max(0.0, float(x[ALT]))
        va = max(25.0, float(x[VA]))
        _, gamma, mu = wind_euler(x)
        alpha = float(x[ALPHA])
        pa = float(x[PA])

        rho, a_sound, _ = isa_atmosphere(alt)
        mach = va / a_sound
        qbar = 0.5 * rho * va * va
        nz_aero = self._aero_nz_limit(qbar, mach)

        # 1. 모드별 (nz_c, mu_c, pw_direct, v_cmd, throttle_direct) 생성
        pw_direct: float | None = None
        throttle_direct: float | None = cmd.throttle_cmd
        v_cmd = cmd.speed_mps

        if cmd.mode == "maneuver":
            nz_c = cmd.nz_cmd
            mu_c = mu if cmd.mu_cmd is None else cmd.mu_cmd
            pw_direct = cmd.roll_rate_cmd
        elif cmd.mode == "accel":
            acc = np.zeros(3) if cmd.acc_cmd_ned is None else cmd.acc_cmd_ned
            nz_c, mu_c = self._accel_ned_to_btt(x, acc)
        elif cmd.mode == "pursuit":
            acc = self._pursuit_accel_ned(x, cmd)
            nz_c, mu_c = self._accel_ned_to_btt(x, acc)
        else:  # "hsa"
            acc = self._hsa_accel_ned(x, cmd)
            nz_c, mu_c = self._accel_ned_to_btt(x, acc)

        # 2. 실속 / 저속·고피치 에너지 보호 RTA / 과속 비행영역 보호
        v_stall_1g = math.sqrt(
            2.0 * self.p.mass_kg * G_MPS2 / max(rho * self.p.wing_area_m2 * self.dyn.cl_max(mach), 1e-6)
        )
        v_min_safe = max(self.p.min_speed_mps, 1.18 * v_stall_1g)
        self.rta_active = False

        if self.rta_enabled and ((va < 115.0 and gamma > math.radians(15.0)) or (va < 95.0 and gamma > 0.0)):
            # 저속·고피치 에너지 보호: 날개 수평 + 기수 하강(언로드) + 최대 추력으로 실속 방지
            self.rta_active = True
            mu_c = 0.0
            pw_direct = max(
                -self.p.roll_rate_max_rps,
                min(self.p.roll_rate_max_rps, 5.0 * wrap_pi(0.0 - mu)),
            )
            nz_c = 0.25 if gamma > math.radians(25.0) else 0.55
            throttle_direct = self.p.max_throttle
        elif self.rta_enabled and va < max(v_min_safe, 105.0):
            # 저속 실속 보호: 하중배수 억제 및 최대 추력
            nz_c = min(nz_c, max(0.8, min(1.8, 0.70 * nz_aero)))
            throttle_direct = self.p.max_throttle
        elif mach > self.p.max_mach * 0.96 or qbar > self.p.max_qbar_pa * 0.95:
            throttle_direct = 0.0

        # 3. Hard Deck 안전 래퍼 (Auto-GCAS RTA) — 저고도 충돌 방지가 최우선
        if self.rta_enabled:
            v_down = -va * math.sin(gamma)
            n_pull = max(2.0, min(7.0, 0.85 * nz_aero))
            h_stop = (
                (max(0.0, v_down) ** 2) / (2.0 * (n_pull - 1.0) * G_MPS2)
                + max(0.0, v_down) * 1.8
                + 165.0
            )
            margin = alt - self.p.hard_deck_m
            if (margin < h_stop and gamma < 0.10) or (margin < 220.0 and gamma < 0.18):
                self.rta_active = True
                mu_c = 0.0
                pw_direct = max(
                    -self.p.roll_rate_max_rps,
                    min(self.p.roll_rate_max_rps, 6.0 * wrap_pi(0.0 - mu)),
                )
                if abs(mu) < 0.95:  # 날개가 대체로 수평(양력 상방) -> 최대 안전 풀업
                    nz_c = min(7.5, 0.90 * nz_aero)
                else:  # 배면 상태 -> 지면 방향 풀다운 방지를 위해 언로드
                    nz_c = 0.4
                if va < 160.0 or gamma < -0.25:
                    throttle_direct = self.p.max_throttle

        # 4. g-Limiter & AOA-Limiter (동시 포화)
        nz_upper = min(self.p.nz_max, 0.96 * nz_aero)
        nz_c = max(self.p.nz_min, min(nz_upper, nz_c))

        # 5. 내부 NDI: 하중배수 nz_c -> 받음각 명령 alpha_c
        thrust_now = self.dyn.thrust_from_pa(alt, mach, pa)
        w = self.p.mass_kg * G_MPS2
        lift_req = nz_c * w - thrust_now * math.sin(alpha)
        q_s = max(qbar * self.p.wing_area_m2, 1.0)
        cl_req = lift_req / q_s
        _, cd_now, cl0, cla = self.dyn.aero_coeffs(alpha, mach)
        cl_m = self.dyn.cl_max(mach)
        ratio = max(-0.97, min(0.97, cl_req / max(cl_m, 1e-6)))
        cl_lin_req = cl_m * math.atanh(ratio)
        alpha_cmd = (cl_lin_req - cl0) / max(cla, 1e-6)
        alpha_cmd = max(self.p.alpha_min_rad, min(self.p.alpha_max_rad, alpha_cmd))

        # 6. 롤 루프 (PI + Anti-Windup 또는 직접 롤율 명령)
        if pw_direct is not None:
            pw_cmd = max(-self.p.roll_rate_max_rps, min(self.p.roll_rate_max_rps, pw_direct))
            self._int_mu *= 0.9
        else:
            e_mu = wrap_pi(mu_c - mu)
            kp_mu = 4.2
            ki_mu = 0.4
            u_raw = kp_mu * e_mu + ki_mu * self._int_mu
            pw_cmd = max(-self.p.roll_rate_max_rps, min(self.p.roll_rate_max_rps, u_raw))
            if abs(u_raw - pw_cmd) < 1e-6 or e_mu * self._int_mu < 0.0:
                self._int_mu = max(-0.5, min(0.5, self._int_mu + e_mu * dt))

        # 7. TECS / 항력 보상 추력 NDI + 속도 PI (Anti-Windup)
        if throttle_direct is not None:
            throttle_cmd = max(0.0, min(self.p.max_throttle, throttle_direct))
            self._int_v *= 0.95
        else:
            v_target = max(v_min_safe, min(self.p.max_speed_mps * 0.95, self.p.max_mach * a_sound * 0.95, v_cmd))
            e_v = v_target - va
            drag_now = q_s * cd_now
            a_v_cmd = 0.55 * e_v + 0.08 * self._int_v
            t_req = (drag_now + w * math.sin(gamma) + self.p.mass_kg * a_v_cmd) / max(math.cos(alpha), 0.25)
            throttle_cmd = self.dyn.invert_thrust(alt, mach, t_req)
            saturated_hi = throttle_cmd >= self.p.max_throttle - 1e-3 and e_v > 0.0
            saturated_lo = throttle_cmd <= 0.001 and e_v < 0.0
            if not (saturated_hi or saturated_lo):
                self._int_v = max(-40.0, min(40.0, self._int_v + e_v * dt))

        return np.array([alpha_cmd, pw_cmd, throttle_cmd], dtype=float)

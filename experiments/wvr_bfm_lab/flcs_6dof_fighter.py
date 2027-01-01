"""6-DoF 전투기 내루프 FLCS/CAS + 외루프 GNC 제어법칙 (`F-16` · `F/A-18` · `F-15` 공용).

구조:
- **내루프 FLCS / CAS (`Fighter6DofFlcs`)**:
  - 종축: α / Nz 혼합 CAS + 피치댐퍼(q) + 정적안정성 보상 피드포워드(F-16 RSS 안정화) + 받음각 리미터(α_max).
  - 횡·방향축: 롤레이트(p) CAS + ARI(에일러론-러더 연동) + 요댐퍼(r) + 횡미끄럼각(β -> 0) 턴 코디네이션.
  - 추력: 오토스로틀(Va 추종).
- **외루프 GNC (`Fighter6DofGnc`)**:
  - 기존 5-DoF `GncCommand(mode="maneuver" | "hsa" | "accel")` 및 `(nz_cmd, roll_rate_cmd, throttle)`
    인터페이스와 100% 호환 + Hard Deck RTA 안전 래퍼 내장.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .dof5_f16 import G_MPS2, wrap_pi
from .dof6_fighter import (
    DE,
    Fighter6DofDynamics,
    INPUT_SIZE_6DOF,
    IN_DA,
    IN_DE,
    IN_DR,
    IN_THR,
    P_B,
    Q_B,
    R_B,
)
from .gnc_5dof import GncCommand

DEG2RAD = math.pi / 180.0


@dataclass(frozen=True)
class FlcsCommand:
    """내루프 FLCS/CAS 명령 (Nz, 롤레이트, 스로틀 또는 목표 대기속도)."""

    nz_cmd: float = 1.0
    roll_rate_cmd_rps: float = 0.0
    throttle_cmd: float | None = None
    speed_mps: float | None = None
    beta_cmd_rad: float = 0.0


class Fighter6DofFlcs:
    """3기종(F-16, F/A-18, F-15) 공용 게인 스케줄링 내루프 FLCS / CAS."""

    def __init__(self, dyn: Fighter6DofDynamics) -> None:
        self.dyn = dyn
        self.p = dyn.p
        self._int_nz: float = 0.0
        self._int_v: float = 0.0

    def reset(self) -> None:
        self._int_nz = 0.0
        self._int_v = 0.0

    def compute(self, x: np.ndarray, cmd: FlcsCommand, dt: float = 0.01) -> np.ndarray:
        """17상태 x와 내루프 FlcsCommand -> 4D 조종면/스로틀 명령 [de, da, dr, thr]."""
        p = self.p
        obs = self.dyn.observables(x)
        pr, qr, rr = float(x[P_B]), float(x[Q_B]), float(x[R_B])

        # 1) 종축 NDI 기반 α/Nz 혼합 CAS + 피치댐퍼(q) + 정적안정성 보상(F-16 RSS) + AOA 리미터
        nz_des = max(p.nz_min, min(p.nz_max, float(cmd.nz_cmd)))
        qbar_s = max(500.0, obs.qbar_pa * p.wing_area_m2)
        va_safe = max(35.0, obs.va_mps)

        # Nz 목표 -> 마하 보정 양력곡선 기반 목표 받음각 α_cmd + 느린 Nz 적분 보정 (정상상태 오차 0)
        m_cl = max(0.0, min(2.2, obs.mach))
        if m_cl < 0.85:
            cl_m_scale = min(1.18, 1.0 / math.sqrt(max(0.28, 1.0 - m_cl * m_cl)))
        elif m_cl < 1.15:
            cl_m_scale = 1.18 - 0.45 * (m_cl - 0.85)
        else:
            cl_m_scale = max(0.55, 1.045 / math.sqrt(max(0.5, m_cl * m_cl - 0.5)))

        cl_des = (nz_des * p.mass_kg * G_MPS2) / qbar_s
        alpha_ff = (cl_des - p.cl_0) / max(p.cl_alpha * cl_m_scale, 1.0)
        nz_err = nz_des - obs.nz
        aoa_sat = (alpha_ff >= p.alpha_flcs_max_rad and nz_err > 0.0) or (
            alpha_ff <= p.alpha_flcs_min_rad and nz_err < 0.0
        )
        if not aoa_sat:
            self._int_nz = max(-0.08, min(0.08, self._int_nz + 0.035 * nz_err * dt))
        alpha_cmd = max(p.alpha_flcs_min_rad, min(p.alpha_flcs_max_rad, alpha_ff + self._int_nz))

        # 2차 임계감쇠 받음각 추종 (α_dot = q - q_turn 감쇠 -> 수직 루프·고-G 선회 피치율 방해 제거)
        wn_p = 5.0
        zeta_p = 0.85
        from .dof6_fighter import Q0, Q3, quat_to_dcm_n_from_b
        R_nb = quat_to_dcm_n_from_b(x[Q0 : Q3 + 1])
        g_z_norm = float(R_nb[2, 2])  # 정립 수평 +1, 수직 0, 배면 -1
        q_turn = max(-0.8, min(0.8, ((obs.nz - g_z_norm) * G_MPS2) / va_safe))
        q_dot_des = (wn_p * wn_p) * (alpha_cmd - obs.alpha_rad) - (2.0 * zeta_p * wn_p) * (qr - q_turn)
        q_hat = (p.chord_m / (2.0 * va_safe)) * qr
        m_aero_base = p.cm_0 + p.cm_alpha * obs.alpha_rad + p.cm_q * q_hat
        cm_req = (p.iyy * q_dot_des) / (qbar_s * p.chord_m)
        de_cmd = (cm_req - m_aero_base) / p.cm_de
        de_cmd = max(p.de_min_rad, min(p.de_max_rad, de_cmd))

        # 2) 횡축 NDI 롤레이트(p) CAS (1차 시정수 tau_p = 0.14 s)
        p_des = max(-p.roll_rate_max_rps, min(p.roll_rate_max_rps, float(cmd.roll_rate_cmd_rps)))
        p_dot_des = (p_des - pr) / 0.14
        p_hat = (p.wing_span_m / (2.0 * va_safe)) * pr
        r_hat = (p.wing_span_m / (2.0 * va_safe)) * rr
        cl_base = p.cl_beta * obs.beta_rad + p.cl_p * p_hat + p.cl_r * r_hat
        cl_req = (p.ixx * p_dot_des) / (qbar_s * p.wing_span_m)
        da_cmd = (cl_req - cl_base) / p.cl_da
        da_cmd = max(p.da_min_rad, min(p.da_max_rad, da_cmd))

        # 3) 방향축 ARI + 요댐퍼(r) + 횡미끄럼각(β -> 0) 턴 코디네이션
        beta_err = obs.beta_rad - float(cmd.beta_cmd_rad)
        r_dot_des = -4.5 * rr + 6.0 * beta_err
        cn_base = p.cn_beta * obs.beta_rad + p.cn_da * da_cmd + p.cn_p * p_hat + p.cn_r * r_hat
        cn_req = (p.izz * r_dot_des) / (qbar_s * p.wing_span_m)
        dr_cmd = (cn_req - cn_base) / p.cn_dr
        dr_cmd = max(p.dr_min_rad, min(p.dr_max_rad, dr_cmd))

        # 4) 오토스로틀 (Va 추종 또는 직접 스로틀)
        if cmd.speed_mps is not None:
            v_err = float(cmd.speed_mps) - obs.va_mps
            self._int_v = max(-0.4, min(0.6, self._int_v + 0.04 * v_err * dt))
            thr_cmd = 0.45 + 0.025 * v_err + self._int_v
            # 기동 항력 보상 (고-G 선회 시 자동 추력 증대)
            thr_cmd += 0.05 * max(0.0, abs(obs.nz) - 1.5)
        elif cmd.throttle_cmd is not None:
            thr_cmd = float(cmd.throttle_cmd)
        else:
            thr_cmd = 0.5
        thr_cmd = max(0.0, min(1.0, thr_cmd))

        u_out = np.zeros(INPUT_SIZE_6DOF, dtype=float)
        u_out[IN_DE] = de_cmd
        u_out[IN_DA] = da_cmd
        u_out[IN_DR] = dr_cmd
        u_out[IN_THR] = thr_cmd
        return u_out


class Fighter6DofGnc:
    """외루프 GNC: 기존 5-DoF `GncCommand`(HSA/Maneuver/Accel) -> 내루프 `Fighter6DofFlcs`."""

    def __init__(self, dyn: Fighter6DofDynamics, rta_enabled: bool = True) -> None:
        self.dyn = dyn
        self.flcs = Fighter6DofFlcs(dyn)
        self.rta_enabled = rta_enabled
        self.rta_active = False

    def reset(self) -> None:
        self.flcs.reset()
        self.rta_active = False

    def compute_maneuver(
        self,
        x: np.ndarray,
        nz_cmd: float,
        roll_rate_cmd_rps: float,
        throttle: float | None = None,
        speed_mps: float | None = None,
        dt: float = 0.01,
    ) -> np.ndarray:
        """5-DoF/MA 호환 `(nz_cmd, roll_rate_cmd, throttle/speed)` 직접 호출 인터페이스."""
        cmd = GncCommand(
            mode="maneuver",
            nz_cmd=nz_cmd,
            roll_rate_cmd=roll_rate_cmd_rps,
            throttle_cmd=throttle,
            speed_mps=speed_mps,
        )
        return self.compute(x, cmd, dt)

    def compute(self, x: np.ndarray, cmd: GncCommand, dt: float = 0.01) -> np.ndarray:
        """`GncCommand` (maneuver / hsa / accel) -> 4D 6-DoF 조종면/스로틀 명령."""
        obs = self.dyn.observables(x)
        p = self.dyn.p

        if cmd.mode == "hsa":
            hdg_cmd = obs.psi_rad if cmd.heading_rad is None else float(cmd.heading_rad)
            alt_cmd = obs.alt_m if cmd.alt_m is None else float(cmd.alt_m)
            spd_cmd = obs.va_mps if cmd.speed_mps is None else float(cmd.speed_mps)

            # 고도 -> 경로각 -> Nz 명령
            h_err = alt_cmd - obs.alt_m
            vz_cmd = max(-60.0, min(60.0, 0.25 * h_err))
            gamma_cmd = math.asin(max(-0.55, min(0.55, vz_cmd / max(obs.va_mps, 80.0))))
            gamma_err = gamma_cmd - obs.gamma_rad

            # 방위각 -> 뱅크각 -> 롤레이트 명령
            hdg_err = wrap_pi(hdg_cmd - obs.psi_rad)
            phi_cmd = max(-1.15, min(1.15, 2.2 * hdg_err))
            phi_err = wrap_pi(phi_cmd - obs.phi_rad)
            p_cmd = max(-p.roll_rate_max_rps, min(p.roll_rate_max_rps, 3.0 * phi_err))

            cos_phi = max(0.35, math.cos(obs.phi_rad))
            nz_cmd = (math.cos(obs.gamma_rad) / cos_phi) + (obs.va_mps / G_MPS2) * (1.2 * gamma_err)
            flcs_cmd = FlcsCommand(nz_cmd=nz_cmd, roll_rate_cmd_rps=p_cmd, speed_mps=spd_cmd)

        elif cmd.mode == "accel" and cmd.acc_cmd_ned is not None:
            a_des = np.asarray(cmd.acc_cmd_ned, dtype=float)
            # 중력 보상 총 요구 양력 가속도 (NED, 위쪽이 -D)
            a_lift = a_des + np.array([0.0, 0.0, -G_MPS2], dtype=float)
            # 기체축 변환: a_lift_body = R_{b/n} @ a_lift
            from .dof6_fighter import Q0, Q3, quat_to_dcm_n_from_b
            R_nb = quat_to_dcm_n_from_b(x[Q0 : Q3 + 1])
            a_body = R_nb.T @ a_lift
            # 양력 방향(-z_body)과 요구 양력 벡터 간 뱅크 오차 (전방위 ±180° 허용)
            roll_err = math.atan2(float(a_body[1]), -float(a_body[2]))
            p_cmd = max(-p.roll_rate_max_rps, min(p.roll_rate_max_rps, 3.2 * roll_err))
            nz_mag = math.hypot(float(a_body[1]), float(a_body[2])) / G_MPS2
            nz_cmd = max(0.5, nz_mag * max(0.15, math.cos(roll_err)))
            flcs_cmd = FlcsCommand(
                nz_cmd=nz_cmd,
                roll_rate_cmd_rps=p_cmd,
                throttle_cmd=cmd.throttle_cmd,
                speed_mps=cmd.speed_mps,
            )

        else:  # "maneuver"
            flcs_cmd = FlcsCommand(
                nz_cmd=1.0 if cmd.nz_cmd is None else float(cmd.nz_cmd),
                roll_rate_cmd_rps=0.0 if cmd.roll_rate_cmd is None else float(cmd.roll_rate_cmd),
                throttle_cmd=cmd.throttle_cmd,
                speed_mps=cmd.speed_mps,
            )

        # Hard Deck RTA 안전 래퍼
        self.rta_active = False
        if self.rta_enabled:
            vz_down = float(obs.vel_ned[2])
            if obs.alt_m < p.hard_deck_m + 350.0 and vz_down > 15.0:
                self.rta_active = True
                p_recover = max(-p.roll_rate_max_rps, min(p.roll_rate_max_rps, -3.5 * obs.phi_rad))
                flcs_cmd = FlcsCommand(
                    nz_cmd=min(p.nz_max * 0.85, 6.0),
                    roll_rate_cmd_rps=p_recover,
                    throttle_cmd=1.0,
                )

        return self.flcs.compute(x, flcs_cmd, dt)

"""Aerosonde 6-DoF 유도·제어 법칙(Law 1 Cascade PID, Law 2 Three-Loop Topology) 및 공용 물리 유틸 (DEC-126).

참고 구현(`../bumpless/aerosonde_sim`) 정합:
- `pid_update`: 동적 적분 한계(clamping) 또는 역계산(back-calculation) anti-windup (D항 제외) + bumpless 전환
- `autopilot_update`: Three-Loop Topology (가속도 → 합성 안정 적분기 → 각속도) + anti-windup + bumpless 전환
- Law 1 (Cascade PID):
    종축: 고도(PI) → 비행경로각(PI) → 피치각(PI) → 피치각속도(P) → 엘리베이터 & 속도(PI) → 추력
    횡축: L1 유도 → 명령 비력 벡터의 동체 YZ 평면 투영(φ̃) → 롤각(PI) → 롤각속도(P) → 에일러론
    방향축: 요 각속도 wash-out 필터 → 러더
- Law 2 (Three-Loop Topology):
    유도(L1 / PN / PNG) → 가속도 명령 → Three-Loop Topology (종·요 채널) + 뱅크 롤 PID + 속도 PI → 조종면·추력
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass, field

import numpy as np

from swarm_api.geo import G_MPS2, wrap_pi_s

PITCH_SIGN = -1.0  # C_m_delta_e < 0 (양의 δe → 기수 내림)
YAW_SIGN = -1.0    # C_n_delta_r < 0 (양의 δr → 음의 요 모멘트)
SURF_LIM_RAD = math.radians(30.0)
ACT_BW_DEFAULT = 25.0
ENGINE_TAU_DEFAULT = 0.3
RHO_STD = 1.225


# ================================================================== Aerosonde 제원 및 6-DoF 기준 모델
@dataclass(frozen=True)
class AerosondeParams:
    """Beard & McLain Table E.2 (C++ Dof6Model::Params 및 ../bumpless/aerosonde/params.py와 동일)."""
    mass: float = 11.0
    Jx: float = 0.8244
    Jy: float = 1.135
    Jz: float = 1.759
    Jxz: float = 0.1204
    S_wing: float = 0.55
    b: float = 2.8956
    c: float = 0.18994
    e: float = 0.9
    C_L_0: float = 0.23
    C_D_0: float = 0.043
    C_m_0: float = 0.0135
    C_L_alpha: float = 5.61
    C_D_alpha: float = 0.03
    C_m_alpha: float = -2.74
    C_L_q: float = 7.95
    C_D_q: float = 0.0
    C_m_q: float = -38.21
    C_L_de: float = 0.13
    C_D_de: float = 0.0135
    C_m_de: float = -0.99
    M: float = 50.0
    alpha0: float = 0.47
    C_D_p: float = 0.0
    C_Y_0: float = 0.0
    C_ell_0: float = 0.0
    C_n_0: float = 0.0
    C_Y_beta: float = -0.98
    C_ell_beta: float = -0.13
    C_n_beta: float = 0.073
    C_Y_p: float = 0.0
    C_ell_p: float = -0.51
    C_n_p: float = -0.069
    C_Y_r: float = 0.0
    C_ell_r: float = 0.25
    C_n_r: float = -0.095
    C_Y_da: float = 0.075
    C_ell_da: float = 0.17
    C_n_da: float = -0.011
    C_Y_dr: float = 0.19
    C_ell_dr: float = 0.0024
    C_n_dr: float = -0.069
    D_prop: float = 20.0 * 0.0254
    KV_rpm_per_volt: float = 145.0
    R_motor: float = 0.042
    i0: float = 1.5
    V_max: float = 3.7 * 12.0
    C_Q2: float = -0.01664
    C_Q1: float = 0.004970
    C_Q0: float = 0.005230
    C_T2: float = -0.1079
    C_T1: float = -0.06044
    C_T0: float = 0.09357

    @property
    def AR(self) -> float:
        return self.b * self.b / self.S_wing

    @property
    def Gamma(self) -> float:
        return self.Jx * self.Jz - self.Jxz * self.Jxz

    @property
    def Gamma1(self) -> float:
        return (self.Jxz * (self.Jx - self.Jy + self.Jz)) / self.Gamma

    @property
    def Gamma2(self) -> float:
        return (self.Jz * (self.Jz - self.Jy) + self.Jxz * self.Jxz) / self.Gamma

    @property
    def Gamma3(self) -> float:
        return self.Jz / self.Gamma

    @property
    def Gamma4(self) -> float:
        return self.Jxz / self.Gamma

    @property
    def Gamma5(self) -> float:
        return (self.Jz - self.Jx) / self.Jy

    @property
    def Gamma6(self) -> float:
        return self.Jxz / self.Jy

    @property
    def Gamma7(self) -> float:
        return ((self.Jx - self.Jy) * self.Jx + self.Jxz * self.Jxz) / self.Gamma

    @property
    def Gamma8(self) -> float:
        return self.Jx / self.Gamma


AEROSONDE = AerosondeParams()


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def euler_to_quat(phi: float, theta: float, psi: float) -> tuple[float, float, float, float]:
    """ZYX 오일러각 (roll φ, pitch θ, yaw ψ) → 단위 쿼터니언 (w, x, y, z) (NED→FRD)."""
    cph, sph = math.cos(0.5 * phi), math.sin(0.5 * phi)
    cth, sth = math.cos(0.5 * theta), math.sin(0.5 * theta)
    cps, sps = math.cos(0.5 * psi), math.sin(0.5 * psi)
    return (
        cps * cth * cph + sps * sth * sph,
        cps * cth * sph - sps * sth * cph,
        cps * sth * cph + sps * cth * sph,
        sps * cth * cph - cps * sth * sph,
    )


def quat_to_euler(q: tuple[float, float, float, float] | np.ndarray) -> tuple[float, float, float]:
    """단위 쿼터니언 (w, x, y, z) → (roll φ, pitch θ, yaw ψ) [rad]."""
    e0, e1, e2, e3 = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    n = math.sqrt(e0 * e0 + e1 * e1 + e2 * e2 + e3 * e3)
    if n > 1e-12:
        e0, e1, e2, e3 = e0 / n, e1 / n, e2 / n, e3 / n
    phi = math.atan2(2.0 * (e0 * e1 + e2 * e3), e0 * e0 + e3 * e3 - e1 * e1 - e2 * e2)
    theta = math.asin(_clamp(2.0 * (e0 * e2 - e1 * e3), -1.0, 1.0))
    psi = math.atan2(2.0 * (e0 * e3 + e1 * e2), e0 * e0 + e1 * e1 - e2 * e2 - e3 * e3)
    return phi, theta, psi


def quat_to_rot(q: tuple[float, float, float, float] | np.ndarray) -> np.ndarray:
    """FRD(동체) → NED(관성) 3×3 회전행렬."""
    e0, e1, e2, e3 = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    n = math.sqrt(e0 * e0 + e1 * e1 + e2 * e2 + e3 * e3)
    if n > 1e-12:
        e0, e1, e2, e3 = e0 / n, e1 / n, e2 / n, e3 / n
    return np.array([
        [e1 * e1 + e0 * e0 - e2 * e2 - e3 * e3, 2.0 * (e1 * e2 - e3 * e0), 2.0 * (e1 * e3 + e2 * e0)],
        [2.0 * (e1 * e2 + e3 * e0), e2 * e2 + e0 * e0 - e1 * e1 - e3 * e3, 2.0 * (e2 * e3 - e1 * e0)],
        [2.0 * (e1 * e3 - e2 * e0), 2.0 * (e2 * e3 + e1 * e0), e3 * e3 + e0 * e0 - e1 * e1 - e2 * e2],
    ], dtype=float)


def motor_thrust_torque(va: float, delta_t: float, rho: float = RHO_STD,
                        P: AerosondeParams = AEROSONDE) -> tuple[float, float]:
    """프로펠러/모터 모델 (Beard & McLain 2판 §4.3). 반환: (추력 N, 반토크 N·m)."""
    v_in = P.V_max * _clamp(delta_t, 0.0, 1.0)
    D = P.D_prop
    kv = (1.0 / P.KV_rpm_per_volt) * 60.0 / (2.0 * math.pi)
    kq = kv
    two_pi = 2.0 * math.pi
    a = rho * (D ** 5) / (two_pi ** 2) * P.C_Q0
    b = rho * (D ** 4) / two_pi * P.C_Q1 * va + kq * kv / P.R_motor
    c = rho * (D ** 3) * P.C_Q2 * va * va - (kq / P.R_motor) * v_in + kq * P.i0
    omega = max((-b + math.sqrt(max(b * b - 4.0 * a * c, 0.0))) / (2.0 * a), 0.0)
    if omega < 1e-6:
        return 0.0, 0.0
    J = two_pi * va / (omega * D)
    ct = P.C_T2 * J * J + P.C_T1 * J + P.C_T0
    cq = P.C_Q2 * J * J + P.C_Q1 * J + P.C_Q0
    n = omega / two_pi
    return rho * n * n * (D ** 4) * ct, rho * n * n * (D ** 5) * cq


def forces_moments_6dof(x: np.ndarray, delta: np.ndarray, wind: tuple[float, float, float] = (0.0, 0.0, 0.0),
                        rho: float = RHO_STD, g: float = G_MPS2, P: AerosondeParams = AEROSONDE) -> tuple[np.ndarray, np.ndarray]:
    """x = [pn, pe, pd, u_r, v_r, w_r, e0..e3, p, q, r], delta = [da, de, dr, dt] → (f_body, m_body)."""
    da, de, dr, dt = float(delta[0]), float(delta[1]), float(delta[2]), float(delta[3])
    ur, vr, wr = float(x[3]), float(x[4]), float(x[5])
    p_r, q_r, r_r = float(x[10]), float(x[11]), float(x[12])
    R = quat_to_rot(x[6:10])
    va = math.sqrt(ur * ur + vr * vr + wr * wr)
    alpha = math.atan2(wr, ur) if va > 1e-6 else 0.0
    beta = math.asin(_clamp(vr / va, -1.0, 1.0)) if va > 1e-6 else 0.0
    va_s = max(va, 1e-3)

    qS = 0.5 * rho * va * va * P.S_wing
    z1 = _clamp(-P.M * (alpha - P.alpha0), -100.0, 100.0)
    z2 = _clamp(P.M * (alpha + P.alpha0), -100.0, 100.0)
    ex1, ex2 = math.exp(z1), math.exp(z2)
    sigma = (1.0 + ex1 + ex2) / ((1.0 + ex1) * (1.0 + ex2))
    cl_lin = P.C_L_0 + P.C_L_alpha * alpha
    sgn_a = 1.0 if alpha > 0.0 else (-1.0 if alpha < 0.0 else 0.0)
    ca, sa = math.cos(alpha), math.sin(alpha)
    cl_a = (1.0 - sigma) * cl_lin + sigma * 2.0 * sgn_a * sa * sa * ca
    cd_a = P.C_D_p + (cl_lin * cl_lin) / (math.pi * P.e * P.AR)

    cl = cl_a + P.C_L_q * P.c / (2.0 * va_s) * q_r + P.C_L_de * de
    cd = cd_a + P.C_D_q * P.c / (2.0 * va_s) * q_r + P.C_D_de * de
    fl, fd = qS * cl, qS * cd

    fx_a = -ca * fd + sa * fl
    fz_a = -sa * fd - ca * fl
    fy_a = qS * (P.C_Y_0 + P.C_Y_beta * beta + P.C_Y_p * P.b / (2.0 * va_s) * p_r
                 + P.C_Y_r * P.b / (2.0 * va_s) * r_r + P.C_Y_da * da + P.C_Y_dr * dr)
    l_a = qS * P.b * (P.C_ell_0 + P.C_ell_beta * beta + P.C_ell_p * P.b / (2.0 * va_s) * p_r
                      + P.C_ell_r * P.b / (2.0 * va_s) * r_r + P.C_ell_da * da + P.C_ell_dr * dr)
    m_a = qS * P.c * (P.C_m_0 + P.C_m_alpha * alpha + P.C_m_q * P.c / (2.0 * va_s) * q_r + P.C_m_de * de)
    n_a = qS * P.b * (P.C_n_0 + P.C_n_beta * beta + P.C_n_p * P.b / (2.0 * va_s) * p_r
                      + P.C_n_r * P.b / (2.0 * va_s) * r_r + P.C_n_da * da + P.C_n_dr * dr)

    T_p, Q_p = motor_thrust_torque(va, dt, rho=rho, P=P)
    mg = P.mass * g
    f_g = mg * R[2, :]
    f = f_g + np.array([fx_a + T_p, fy_a, fz_a], dtype=float)
    mom = np.array([l_a - Q_p, m_a, n_a], dtype=float)
    return f, mom


def f_dot_6dof(x: np.ndarray, delta: np.ndarray, wind: tuple[float, float, float] = (0.0, 0.0, 0.0),
               rho: float = RHO_STD, g: float = G_MPS2, P: AerosondeParams = AEROSONDE) -> np.ndarray:
    f, mom = forces_moments_6dof(x, delta, wind=wind, rho=rho, g=g, P=P)
    ur, vr, wr = x[3], x[4], x[5]
    e0, e1, e2, e3 = x[6], x[7], x[8], x[9]
    p_r, q_r, r_r = x[10], x[11], x[12]
    R = quat_to_rot(x[6:10])
    pos_dot = R @ x[3:6] + np.asarray(wind, dtype=float)
    u_dot = r_r * vr - q_r * wr + f[0] / P.mass
    v_dot = p_r * wr - r_r * ur + f[1] / P.mass
    w_dot = q_r * ur - p_r * vr + f[2] / P.mass
    lam = 20.0
    norm_err = 1.0 - (e0 * e0 + e1 * e1 + e2 * e2 + e3 * e3)
    e0_dot = 0.5 * (lam * norm_err * e0 - p_r * e1 - q_r * e2 - r_r * e3)
    e1_dot = 0.5 * (p_r * e0 + lam * norm_err * e1 + r_r * e2 - q_r * e3)
    e2_dot = 0.5 * (q_r * e0 - r_r * e1 + lam * norm_err * e2 + p_r * e3)
    e3_dot = 0.5 * (r_r * e0 + q_r * e1 - p_r * e2 + lam * norm_err * e3)
    p_dot = P.Gamma1 * p_r * q_r - P.Gamma2 * q_r * r_r + P.Gamma3 * mom[0] + P.Gamma4 * mom[2]
    q_dot = P.Gamma5 * p_r * r_r - P.Gamma6 * (p_r * p_r - r_r * r_r) + mom[1] / P.Jy
    r_dot = P.Gamma7 * p_r * q_r - P.Gamma1 * q_r * r_r + P.Gamma4 * mom[0] + P.Gamma8 * mom[2]
    return np.array([pos_dot[0], pos_dot[1], pos_dot[2], u_dot, v_dot, w_dot,
                     e0_dot, e1_dot, e2_dot, e3_dot, p_dot, q_dot, r_dot], dtype=float)


def rk4_step_6dof(x: np.ndarray, act: np.ndarray, cmd: np.ndarray, dt: float,
                  wind: tuple[float, float, float] = (0.0, 0.0, 0.0),
                  act_bw: float = ACT_BW_DEFAULT, engine_tau: float = ENGINE_TAU_DEFAULT,
                  rho: float = RHO_STD, g: float = G_MPS2, P: AerosondeParams = AEROSONDE) -> tuple[np.ndarray, np.ndarray]:
    """기체 13상태 + 구동기·엔진 4상태 [da, de, dr, dt] RK4 적분."""
    dc = np.array([
        _clamp(float(cmd[0]), -SURF_LIM_RAD, SURF_LIM_RAD),
        _clamp(float(cmd[1]), -SURF_LIM_RAD, SURF_LIM_RAD),
        _clamp(float(cmd[2]), -SURF_LIM_RAD, SURF_LIM_RAD),
        _clamp(float(cmd[3]), 0.0, 1.0),
    ], dtype=float)
    rates = np.array([act_bw, act_bw, act_bw, (1.0 / engine_tau) if engine_tau > 0.0 else 0.0], dtype=float)
    ds = np.array(act, dtype=float)
    ds[rates == 0.0] = dc[rates == 0.0]

    def rhs(xx: np.ndarray, dd: np.ndarray):
        return f_dot_6dof(xx, dd, wind=wind, rho=rho, g=g, P=P), rates * (dc - dd)

    k1x, k1d = rhs(x, ds)
    k2x, k2d = rhs(x + 0.5 * dt * k1x, ds + 0.5 * dt * k1d)
    k3x, k3d = rhs(x + 0.5 * dt * k2x, ds + 0.5 * dt * k2d)
    k4x, k4d = rhs(x + dt * k3x, ds + dt * k3d)
    xn = x + (dt / 6.0) * (k1x + 2.0 * k2x + 2.0 * k3x + k4x)
    qn = float(np.linalg.norm(xn[6:10]))
    if qn > 1e-12:
        xn[6:10] /= qn
    dn = ds + (dt / 6.0) * (k1d + 2.0 * k2d + 2.0 * k3d + k4d)
    dn[:3] = np.clip(dn[:3], -SURF_LIM_RAD, SURF_LIM_RAD)
    dn[3] = _clamp(float(dn[3]), 0.0, 1.0)
    return xn, dn


@functools.lru_cache(maxsize=64)
def compute_trim_6dof(va_mps: float, gamma_rad: float = 0.0, rho: float = RHO_STD, g: float = G_MPS2) -> dict[str, float]:
    """정상 직선 비행 트림 [alpha, theta, phi, aileron, elevator, rudder, throttle] (NumPy Levenberg-Marquardt)."""
    lo = np.array([-0.4, -1.2, -0.5, -SURF_LIM_RAD, -SURF_LIM_RAD, -SURF_LIM_RAD, 0.0])
    hi = np.array([0.4, 1.2, 0.5, SURF_LIM_RAD, SURF_LIM_RAD, SURF_LIM_RAD, 1.0])
    z = np.array([0.05, 0.05 + gamma_rad, 0.0, 0.0, -0.1, 0.0, 0.5], dtype=float)

    def resid(zv: np.ndarray) -> np.ndarray:
        alpha, theta, phi, da, de, dr, dt = zv
        q = euler_to_quat(phi, theta, 0.0)
        x = np.array([0.0, 0.0, -100.0, va_mps * math.cos(alpha), 0.0, va_mps * math.sin(alpha),
                      q[0], q[1], q[2], q[3], 0.0, 0.0, 0.0], dtype=float)
        xd = f_dot_6dof(x, np.array([da, de, dr, dt]), rho=rho, g=g)
        vn = float(np.linalg.norm(xd[0:3]))
        gam = math.asin(_clamp(-float(xd[2]) / max(vn, 1e-9), -1.0, 1.0))
        return np.array([xd[3], xd[4], xd[5], xd[10], xd[11], xd[12], 10.0 * (gam - gamma_rad)], dtype=float)

    r = resid(z)
    cost = float(r @ r)
    mu = 1e-8
    eps = 1e-6
    for _ in range(45):
        if math.sqrt(cost) < 1e-12:
            break
        J = np.zeros((7, 7), dtype=float)
        for j in range(7):
            zp, zm = z.copy(), z.copy()
            zp[j] = min(hi[j], z[j] + eps)
            zm[j] = max(lo[j], z[j] - eps)
            J[:, j] = (resid(zp) - resid(zm)) / (zp[j] - zm[j])
        H = J.T @ J + mu * np.eye(7)
        try:
            dz = np.linalg.solve(H, -(J.T @ r))
        except np.linalg.LinAlgError:
            mu *= 10.0
            continue
        zn = np.clip(z + dz, lo, hi)
        rn = resid(zn)
        cn = float(rn @ rn)
        if cn < cost:
            z, r, cost = zn, rn, cn
            mu = max(mu * 0.2, 1e-12)
        else:
            mu = min(mu * 10.0, 1e6)
    return {
        "alpha": float(z[0]), "theta": float(z[1]), "phi": float(z[2]),
        "aileron": float(z[3]), "elevator": float(z[4]), "rudder": float(z[5]),
        "throttle": float(z[6]), "residual": math.sqrt(cost),
    }


def trim_for_speed(va_mps: float) -> dict[str, float]:
    """속도 0.5 m/s 격자로 캐시된 트림 조회."""
    va_q = round(_clamp(va_mps, 15.0, 40.0) * 2.0) / 2.0
    return compute_trim_6dof(va_q)


# ================================================================== 기본 제어 블록 (Anti-windup + Bumpless)
@dataclass
class PidParam:
    """PID 파라미터 (../bumpless/aerosonde/pid_controller.py + back-calculation 옵션)."""
    Kp: float
    Ki: float
    Kd: float = 0.0
    Trim: float = 0.0
    u_min: float = -math.inf
    u_max: float = math.inf
    aw_enable: bool = True
    aw_tt: float = 0.0  # 0.0: 동적 적분 한계(clamping, T_t→0), >0: 역계산 시정수 T_t [s]


@dataclass
class PidInput:
    r: float
    y: float
    dydt: float
    dT: float
    bump: bool = False
    u_prev: float = 0.0


@dataclass
class PidState:
    I: float = 0.0
    u: float = 0.0
    sat: int = 0  # -1 / 0 / +1


def pid_update(s: PidState, p: PidParam, inp: PidInput) -> float:
    """PID 1스텝 연산: 비례·미분(측정값 미분) → 적분 / 무충돌 전환 → Anti-windup(D 제외) → 포화."""
    dT = inp.dT if (math.isfinite(inp.dT) and inp.dT > 0.0) else 0.0
    e = inp.r - inp.y
    P = p.Kp * e
    D = -p.Kd * inp.dydt

    if inp.bump:
        s.I = inp.u_prev - (P + p.Trim)
    else:
        s.I += p.Ki * e * dT

    # Anti-windup: D항 제외 (../bumpless/claude_work/ANTI_WINDUP.md §3.1)
    v = P + s.I + p.Trim
    s.sat = 0
    if p.aw_enable:
        if v > p.u_max:
            s.sat = +1
            if p.aw_tt > 0.0 and dT > 0.0:
                s.I += (1.0 - math.exp(-dT / p.aw_tt)) * (p.u_max - v)
            else:
                s.I = p.u_max - P - p.Trim
        elif v < p.u_min:
            s.sat = -1
            if p.aw_tt > 0.0 and dT > 0.0:
                s.I += (1.0 - math.exp(-dT / p.aw_tt)) * (p.u_min - v)
            else:
                s.I = p.u_min - P - p.Trim

    u = P + s.I + D + p.Trim
    s.u = _clamp(u, p.u_min, p.u_max)
    return s.u


@dataclass
class AutopilotParam:
    """Three-Loop Topology 파라미터 (../bumpless/aerosonde/ap3_controller.py)."""
    Kdc: float
    Kacc: float
    Ksyn: float
    Krate: float
    u_min: float = -math.inf
    u_max: float = math.inf
    aw_enable: bool = True
    aw_tt: float = 0.0


@dataclass
class AutopilotInput:
    acc_cmd: float
    acc: float
    rate: float
    dT: float
    bump: bool = False
    u_prev: float = 0.0


@dataclass
class AutopilotState:
    I: float = 0.0
    u: float = 0.0
    sat: int = 0


def autopilot_update(s: AutopilotState, p: AutopilotParam, inp: AutopilotInput) -> float:
    """Three-Loop Topology 1스텝: 가속도 루프 → 합성 안정 적분기 → 각속도 루프 + Anti-windup + Bumpless."""
    dT = inp.dT if (math.isfinite(inp.dT) and inp.dT > 0.0) else 0.0

    # 1. 가속도 루프
    e_acc = p.Kdc * inp.acc_cmd - inp.acc
    u_acc = p.Kacc * e_acc

    # 2. 합성 안정 적분기 / 무충돌 전환
    if inp.bump:
        s.I = inp.u_prev / p.Krate + inp.rate
    else:
        s.I += p.Ksyn * (u_acc - inp.rate) * dT

    # 3. 각속도 루프 및 Anti-windup
    u_rate = p.Krate * (s.I - inp.rate)
    s.sat = 0
    if p.aw_enable:
        if u_rate > p.u_max:
            s.sat = +1
            i_lim = p.u_max / p.Krate + inp.rate
            if p.aw_tt > 0.0 and dT > 0.0:
                s.I += (1.0 - math.exp(-dT / p.aw_tt)) * (i_lim - s.I)
            else:
                s.I = i_lim
        elif u_rate < p.u_min:
            s.sat = -1
            i_lim = p.u_min / p.Krate + inp.rate
            if p.aw_tt > 0.0 and dT > 0.0:
                s.I += (1.0 - math.exp(-dT / p.aw_tt)) * (i_lim - s.I)
            else:
                s.I = i_lim

    u_rate = p.Krate * (s.I - inp.rate)
    s.u = _clamp(u_rate, p.u_min, p.u_max)
    return s.u


@dataclass
class WashoutYawDamper:
    """방향축 요 각속도 wash-out 필터: r_hp = r − r_lp, δr = sat(δr_trim + k_r · r_hp)."""
    k_r: float = 0.5
    tau_wo: float = 0.5
    dr_trim: float = 0.0
    dr_lim: float = SURF_LIM_RAD
    _r_lp: float = 0.0
    _engaged: bool = False

    def reset(self) -> None:
        self._r_lp = 0.0
        self._engaged = False

    def update(self, r: float, dt: float, bump: bool = False) -> float:
        if not self._engaged or bump:
            self._r_lp = r
            self._engaged = True
        elif dt > 0.0 and self.tau_wo > 0.0:
            alpha = min(dt / self.tau_wo, 1.0)
            self._r_lp += alpha * (r - self._r_lp)
        dr = self.dr_trim + self.k_r * (r - self._r_lp)
        return _clamp(dr, -self.dr_lim, self.dr_lim)


def bank_angle_error(f_b: np.ndarray, f_min: float = 0.2 * G_MPS2) -> tuple[float, float]:
    """명령 비력 벡터 f_b의 동체 YZ 평면 투영과 양력축(−ẑ_b) 사이 각도 φ̃ (../bumpless/ap3_turn.py).

    반환: (φ̃ [rad], ‖f_yz‖ [m/s²]). 양의 φ̃는 오른쪽 뱅크 증가 방향(+p).
    """
    fy, fz = float(f_b[1]), float(f_b[2])
    nyz = math.hypot(fy, fz)
    if nyz < 1e-9:
        return 0.0, nyz
    c = _clamp(-fz / nyz, -1.0, 1.0)
    sg = 1.0 if fy >= 0.0 else -1.0
    ph = sg * math.acos(c)
    if c < 0.0:  # 양극 접기: |φ̃| ≤ 90°
        ph -= sg * math.pi
    return ph * min(1.0, nyz / max(f_min, 1e-6)), nyz


# ================================================================== 유도 법칙 (L1, PN, PNG)
def l1_point_accel(vn: float, ve: float, dn: float, de: float, a_max: float) -> float:
    """Park–Deyst–How L1 유도: 현재 위치에서 기준점까지 (dn, de) [m], 수평속도 (vn, ve) [m/s] → 횡가속도 (+우측)."""
    vh = math.hypot(vn, ve)
    ln2 = dn * dn + de * de
    if vh < 1e-6 or ln2 < 1e-9:
        return 0.0
    l_dist = math.sqrt(ln2)
    # sin(eta) = (e_V × e_L)_z = (vn*de - ve*dn) / (vh * l_dist)
    sin_eta = _clamp((vn * de - ve * dn) / (vh * l_dist), -1.0, 1.0)
    cos_eta = (vn * dn + ve * de) / (vh * l_dist)
    if cos_eta < 0.0:
        # 기준점이 기체 뒤쪽이면 최대 횡가속도로 선회 진입
        return _clamp(math.copysign(a_max, sin_eta if abs(sin_eta) > 1e-6 else 1.0), -a_max, a_max)
    a = 2.0 * vh * vh * sin_eta / l_dist
    return _clamp(a, -a_max, a_max)


def l1_loiter_accel(vn: float, ve: float, dn_to_center: float, de_to_center: float,
                    radius_m: float, direction_sign: float, a_max: float,
                    k_eta: float | None = None) -> float:
    """선회 유도 (../bumpless/guid_nlfp/guidance.py LoiterGuidance, 명시적 CW(+1)/CCW(-1) 방향 지원)."""
    vh = math.hypot(vn, ve)
    ln = math.hypot(dn_to_center, de_to_center)
    if vh < 1e-6 or ln < 1e-6 or radius_m <= 0.0:
        return 0.0
    c = 1.0 if direction_sign >= 0.0 else -1.0
    ev_n, ev_e = vn / vh, ve / vh
    el_n, el_e = dn_to_center / ln, de_to_center / ln
    # 선회 방향 법선 n_c = c * (e_D × e_V) = c * (-ev_e, ev_n)
    nc_n, nc_e = -c * ev_e, c * ev_n
    dot_v = ev_n * el_n + ev_e * el_e
    dot_nc = nc_n * el_n + nc_e * el_e

    # 원 밖에서 반대 방향으로 멀리 있을 때는 원의 접선 진입점으로 L1 유도
    if ln > 1.35 * radius_m and dot_nc < 0.0:
        # 중심에서 기체 방향 각도 θ_p; 접선점 각도 = θ_p + c * acos(R / d)
        ang_c_to_p = math.atan2(-de_to_center, -dn_to_center)
        ang_tan = ang_c_to_p + c * math.acos(_clamp(radius_m / ln, 0.0, 1.0))
        tan_dn = dn_to_center + radius_m * math.cos(ang_tan)
        tan_de = de_to_center + radius_m * math.sin(ang_tan)
        return l1_point_accel(vn, ve, tan_dn, tan_de, a_max)

    eta = math.atan2(-dot_v, dot_nc)
    ke = k_eta if k_eta is not None else math.sqrt(2.0) * vh * vh / radius_m
    a = c * (vh * vh / radius_m + ke * math.sin(eta))
    return _clamp(a, -a_max, a_max)


def pn_accel(vn: float, ve: float, dn: float, de: float, nav_gain: float, a_max: float,
             v_tgt_n: float = 0.0, v_tgt_e: float = 0.0) -> float:
    """순수 비례항법(PN): a_lat = N · V_h · λ̇ (정지/이동 기준점, 후방 표적 보호 포함)."""
    vh = math.hypot(vn, ve)
    r2 = dn * dn + de * de
    if vh < 1e-6 or r2 < 1e-6:
        return 0.0
    r = math.sqrt(r2)
    # 기준점이 기체 후방(V·R ≤ 0)이면 기준점 방향으로 최대 선회
    if vn * dn + ve * de <= 0.0:
        cross_z = vn * de - ve * dn
        return math.copysign(a_max, cross_z if abs(cross_z) > 1e-9 else 1.0)
    vr_n, vr_e = v_tgt_n - vn, v_tgt_e - ve
    lam_dot = (dn * vr_e - de * vr_n) / r2
    a = nav_gain * vh * lam_dot
    return _clamp(a, -a_max, a_max)


def png_accel(vn: float, ve: float, dn: float, de: float, nav_gain: float, a_max: float,
              v_tgt_n: float = 0.0, v_tgt_e: float = 0.0, curv_ff: float = 0.0) -> float:
    """진비례항법(PNG / Augmented PNG): a_lat = N · V_c · λ̇ + κ·V_h² (접근속도 기반 + 곡률 앞먹임)."""
    vh = math.hypot(vn, ve)
    r2 = dn * dn + de * de
    if vh < 1e-6 or r2 < 1e-6:
        return 0.0
    r = math.sqrt(r2)
    if vn * dn + ve * de <= 0.0:
        cross_z = vn * de - ve * dn
        return math.copysign(a_max, cross_z if abs(cross_z) > 1e-9 else 1.0)
    vr_n, vr_e = v_tgt_n - vn, v_tgt_e - ve
    v_close = max(-(dn * vr_n + de * vr_e) / r, 0.5 * vh)
    lam_dot = (dn * vr_e - de * vr_n) / r2
    a = nav_gain * v_close * lam_dot + curv_ff * vh * vh
    return _clamp(a, -a_max, a_max)


# ================================================================== 게인 설계 (Flight Envelope 대응)
def roll_pip_gains(va: float, w_act: float = ACT_BW_DEFAULT, zeta: float = 0.6,
                   w_phit: float = 5.0, w_i: float = 1.0, da_lim: float = SURF_LIM_RAD,
                   p_frac: float = 0.25, P: AerosondeParams = AEROSONDE, rho: float = RHO_STD) -> dict[str, float]:
    """동체 YZ 투영 φ̃ → 롤각(PI) → 롤각속도(P) → δa 게인 (../bumpless/ctrl_pid/control.py design_roll_pip 해석식)."""
    va_s = _clamp(va, 15.0, 40.0)
    qS = 0.5 * rho * va_s * va_s * P.S_wing
    c_pp = P.Gamma3 * P.C_ell_p + P.Gamma4 * P.C_n_p
    c_pda = P.Gamma3 * P.C_ell_da + P.Gamma4 * P.C_n_da
    a1 = -qS * P.b * c_pp * P.b / (2.0 * va_s)
    a2 = qS * P.b * c_pda
    w_n = (a1 + w_act) / (2.0 * zeta)
    kp_inner = max((w_n * w_n / w_act - a1) / a2, 0.03)
    t0 = kp_inner * a2 / (a1 + kp_inner * a2)
    p_max = p_frac * (a2 / a1) * da_lim
    # 바깥 PI 교차주파수 w_phit 근사 보정 (ZOH 포함, design_roll_pip(25) 결과와 정합)
    k_phit = w_phit / max(t0, 0.1)
    k_iphit = k_phit * w_i
    return {"kp_inner": kp_inner, "k_phit": k_phit, "k_iphit": k_iphit, "p_max": p_max, "T_p0": t0}


# ================================================================== Law 1: Cascade PID 제어기
@dataclass
class CascadePidController:
    """Law 1 (DEC-126):
    - 종축: 고도(PI) → 비행경로각(PI) → 피치각(PI) → 피치각속도(P) → δe & 속도(PI) → δt
    - 횡축: L1 횡가속도 명령 → 동체 YZ 평면 투영 φ̃ → 롤각(PI) → 롤각속도(P) → δa
    - 방향축: 요 각속도 wash-out 필터 → δr
    - 전 루프 anti-windup (clamping / back-calculation) + bumpless 전환 지원.
    """
    va_nom: float = 25.0
    phi_max: float = math.radians(40.0)
    gamma_max: float = math.radians(15.0)
    theta_max: float = math.radians(25.0)
    q_max: float = math.radians(60.0)
    da_lim: float = SURF_LIM_RAD
    de_lim: float = SURF_LIM_RAD
    dr_lim: float = SURF_LIM_RAD
    jerk_lim: float = G_MPS2 * math.radians(30.0)
    aw_enable: bool = True
    aw_tt: float = 0.0
    k_r: float = 0.5
    tau_wo: float = 0.5

    # 종축 캐스케이드 게인 (../bumpless/docs/design_pid.md §6.4, Va = 25 m/s 설계점)
    kp_h: float = 0.022302
    ki_h: float = 0.0017502
    kp_g: float = 0.71586
    ki_g: float = 0.56178
    kpo_th: float = 12.2771  # 피치각 PI 비례 [1/s]
    kio_th: float = 31.0090  # 피치각 PI 적분 [1/s²]
    kq_th: float = 0.1578    # 피치각속도 P [s]
    kp_v: float = 0.071795
    ki_v: float = 0.01252

    # 내부 상태
    _s_alt: PidState = field(default_factory=PidState)
    _s_gam: PidState = field(default_factory=PidState)
    _s_th: PidState = field(default_factory=PidState)
    _s_spd: PidState = field(default_factory=PidState)
    _s_roll: PidState = field(default_factory=PidState)
    _yaw: WashoutYawDamper = field(default_factory=WashoutYawDamper)
    _engaged: bool = False
    _a_f: float = math.nan
    _gamma_cmd: float = 0.0
    _theta_cmd: float = 0.0
    _phi_tilde: float = 0.0
    _p_cmd: float = 0.0
    _q_cmd: float = 0.0
    _seed_dgam: float = 0.0
    _seed_dth: float = 0.0

    def __post_init__(self) -> None:
        self._yaw = WashoutYawDamper(k_r=self.k_r, tau_wo=self.tau_wo, dr_lim=self.dr_lim)

    def arm_bumpless(self, seed_dgam: float = 0.0, seed_dth: float = 0.0, a_f: float | None = None) -> None:
        """모드 전환 직전 호출: 다음 step에서 bumpless 재초기화 수행."""
        self._engaged = False
        self._seed_dgam = seed_dgam
        self._seed_dth = seed_dth
        if a_f is not None and math.isfinite(a_f):
            self._a_f = a_f

    def update(self, h: float, vn: float, ve: float, vd: float,
               quat: tuple[float, float, float, float], p_rate: float, q_rate: float, r_rate: float,
               h_cmd: float, va_cmd: float, a_lat_cmd: float, dt: float,
               delta_prev: tuple[float, float, float, float] | None = None,
               a_lat_meas: float = 0.0) -> tuple[float, float, float, float]:
        """1스텝 연산 → (aileron, elevator, rudder, throttle)."""
        vh = math.hypot(vn, ve)
        va = math.sqrt(vh * vh + vd * vd)
        gamma = math.asin(_clamp(-vd / max(va, 1e-6), -1.0, 1.0)) if va > 1e-3 else 0.0
        phi, theta, _ = quat_to_euler(quat)
        R = quat_to_rot(quat)
        tr = trim_for_speed(va_cmd)

        bump = not self._engaged
        self._engaged = True
        if delta_prev is None:
            delta_prev = (tr["aileron"], tr["elevator"], tr["rudder"], tr["throttle"])
        da_prev, de_prev, dr_prev, dt_prev = delta_prev

        # ---- 1. 종축 캐스케이드: 고도(PI) → γ(PI) → θ(PI) → q(P) → δe
        p_alt = PidParam(self.kp_h, self.ki_h, 0.0, Trim=0.0,
                         u_min=-self.gamma_max, u_max=self.gamma_max,
                         aw_enable=self.aw_enable, aw_tt=self.aw_tt)
        gam_c = pid_update(self._s_alt, p_alt,
                           PidInput(h_cmd, h, 0.0, dt, bump=bump, u_prev=gamma + self._seed_dgam))
        self._seed_dgam = 0.0
        self._gamma_cmd = gam_c

        p_gam = PidParam(self.kp_g, self.ki_g, 0.0, Trim=tr["theta"],
                         u_min=-self.theta_max, u_max=self.theta_max,
                         aw_enable=self.aw_enable, aw_tt=self.aw_tt)
        th_c = pid_update(self._s_gam, p_gam,
                          PidInput(gam_c, gamma, 0.0, dt, bump=bump, u_prev=theta + self._seed_dth))
        self._seed_dth = 0.0
        self._theta_cmd = th_c

        # 피치각(PI) → q_cmd → 피치각속도(P) → δe = δe_trim − K_q·(q_cmd − q)
        # 엘리베이터 포화(±de_lim)를 q_cmd 동적 한계에 반영해 조종면 포화 시 피치 적분기 와인드업 차단
        q_lo_act = q_rate + (tr["elevator"] - self.de_lim) / self.kq_th
        q_hi_act = q_rate + (tr["elevator"] + self.de_lim) / self.kq_th
        q_min = max(-self.q_max, q_lo_act)
        q_max = min(self.q_max, q_hi_act)
        if q_min > q_max:
            q_min, q_max = -self.q_max, self.q_max
        # 무충돌 전환: δe_prev = δe_trim − K_q·(q_c_prev − q) ⇒ q_c_prev = q + (δe_trim − δe_prev)/K_q
        q_prev_eq = q_rate + (tr["elevator"] - de_prev) / self.kq_th
        p_th = PidParam(self.kpo_th, self.kio_th, 0.0, Trim=0.0,
                        u_min=q_min, u_max=q_max, aw_enable=self.aw_enable, aw_tt=self.aw_tt)
        q_c = pid_update(self._s_th, p_th, PidInput(th_c, theta, 0.0, dt, bump=bump, u_prev=q_prev_eq))
        self._q_cmd = q_c
        de = _clamp(tr["elevator"] + PITCH_SIGN * self.kq_th * (q_c - q_rate), -self.de_lim, self.de_lim)

        # ---- 2. 속도(PI) → 추력(δt)
        p_spd = PidParam(self.kp_v, self.ki_v, 0.0, Trim=tr["throttle"],
                         u_min=0.0, u_max=1.0, aw_enable=self.aw_enable, aw_tt=self.aw_tt)
        d_thr = pid_update(self._s_spd, p_spd, PidInput(va_cmd, va, 0.0, dt, bump=bump, u_prev=dt_prev))

        # ---- 3. 횡축: L1 횡가속도 명령 → 저크 제한 → 동체 YZ 평면 투영 φ̃ → 롤각(PI) → 롤각속도(P) → δa
        if not math.isfinite(self._a_f):
            self._a_f = a_lat_meas
        step_a = self.jerk_lim * dt if dt > 0.0 else math.inf
        self._a_f += _clamp(a_lat_cmd - self._a_f, -step_a, step_a)

        # 명령 비력 벡터 f_c = a_f · n_R − g · e_D (NED) → 동체축 R^T · f_c → YZ 평면 투영
        if vh > 1e-3:
            nr_n, nr_e = -ve / vh, vn / vh
        else:
            nr_n, nr_e = 0.0, 1.0
        f_c_ned = np.array([self._a_f * nr_n, self._a_f * nr_e, -G_MPS2], dtype=float)
        f_cb = R.T @ f_c_ned
        phit_raw, _ = bank_angle_error(f_cb)
        phit = _clamp(phit_raw, -self.phi_max - phi, self.phi_max - phi)
        self._phi_tilde = phit

        rg = roll_pip_gains(max(va, 18.0), da_lim=self.da_lim)
        kp_p = rg["kp_inner"]
        p_lo_act = p_rate + (-self.da_lim - tr["aileron"]) / kp_p
        p_hi_act = p_rate + (self.da_lim - tr["aileron"]) / kp_p
        p_min = max(-rg["p_max"], p_lo_act)
        p_max = min(rg["p_max"], p_hi_act)
        if p_min > p_max:
            p_min, p_max = -rg["p_max"], rg["p_max"]
        p_prev_eq = p_rate + (da_prev - tr["aileron"]) / kp_p
        p_roll = PidParam(rg["k_phit"], rg["k_iphit"], 0.0, Trim=0.0,
                          u_min=p_min, u_max=p_max, aw_enable=self.aw_enable, aw_tt=self.aw_tt)
        p_c = pid_update(self._s_roll, p_roll, PidInput(phit, 0.0, 0.0, dt, bump=bump, u_prev=p_prev_eq))
        self._p_cmd = p_c
        da = _clamp(tr["aileron"] + kp_p * (p_c - p_rate), -self.da_lim, self.da_lim)

        # ---- 4. 방향축: 요 각속도 wash-out 필터 → δr
        self._yaw.dr_trim = tr["rudder"]
        self._yaw.k_r = self.k_r
        self._yaw.tau_wo = self.tau_wo
        self._yaw.dr_lim = self.dr_lim
        dr = self._yaw.update(r_rate, dt, bump=bump)

        return da, de, dr, d_thr


# ================================================================== Law 2: Three-Loop Topology 제어기
@dataclass
class ThreeLoopController:
    """Law 2 (DEC-126, ../bumpless/aerosonde/ctrl_autopilot/ap3_turn.py 정합):
    - 유도기(L1 / PN / PNG) 횡가속도 명령 a_lat + 고도 PID 상향 가속도 명령 a_up → 동체축 가속도 명령 (a_n,c, a_y,c)
    - 종 채널: Three-Loop Topology (a_n → 합성 안정 적분기 → q → δe) + anti-windup + bumpless
    - 요 채널: Three-Loop Topology (a_y → 합성 안정 적분기 → r → δr) + anti-windup + bumpless
    - 롤 채널: 뱅크 선회(bank) φ_c = sat(atan(a_lat/g)) 또는 수평 선회(flat) φ_c = 0 → 롤 PID → δa
    - 속도 채널: 속도 PI → δt
    """
    turn_mode: str = "bank"  # "bank" (BTT) | "flat" (STT)
    phi_max: float = math.radians(40.0)
    a_up_lim: float = 0.3 * G_MPS2
    a_flat_max: float = 3.0
    da_lim: float = SURF_LIM_RAD
    de_lim: float = SURF_LIM_RAD
    dr_lim: float = SURF_LIM_RAD
    jerk_lim: float = G_MPS2 * math.radians(30.0)
    aw_enable: bool = True
    aw_tt: float = 0.0

    # Three-Loop 게인 (../bumpless/docs/design_autopilot3.md §4, Va = 25 m/s)
    kq_pitch: float = 0.1634
    kw_pitch: float = 5.0
    ka_pitch: float = 0.2146

    kr_yaw: float = 0.0737
    kw_yaw: float = 5.0
    ka_yaw: float = 0.2690

    # 롤 PID (design_pid.md §6.4), 고도 PID (design_autopilot3.md §3.5), 속도 PI
    kp_phi: float = 1.1368
    ki_phi: float = 0.94732
    kd_phi: float = 0.05
    kp_h: float = 0.3341
    ki_h: float = 0.0226
    kd_h: float = 0.7909
    kp_v: float = 0.071795
    ki_v: float = 0.01252

    # 내부 상태
    _s_p: AutopilotState = field(default_factory=AutopilotState)
    _s_y: AutopilotState = field(default_factory=AutopilotState)
    _s_roll: PidState = field(default_factory=PidState)
    _s_alt: PidState = field(default_factory=PidState)
    _s_spd: PidState = field(default_factory=PidState)
    _engaged: bool = False
    _a_f: float = math.nan
    _seed_a_up: float = 0.0
    _an_cmd: float = 0.0
    _ay_cmd: float = 0.0
    _a_up_cmd: float = 0.0

    def arm_bumpless(self, seed_a_up: float = 0.0, a_f: float | None = None) -> None:
        self._engaged = False
        self._seed_a_up = seed_a_up
        if a_f is not None and math.isfinite(a_f):
            self._a_f = a_f

    def update(self, h: float, vn: float, ve: float, vd: float,
               quat: tuple[float, float, float, float], p_rate: float, q_rate: float, r_rate: float,
               a_body: tuple[float, float, float],
               h_cmd: float, va_cmd: float, a_lat_cmd: float, dt: float,
               delta_prev: tuple[float, float, float, float] | None = None,
               a_lat_meas: float = 0.0) -> tuple[float, float, float, float]:
        """1스텝 연산 → (aileron, elevator, rudder, throttle). a_body = 운동학적 가속도 f/m (동체 FRD)."""
        vh = math.hypot(vn, ve)
        va = math.sqrt(vh * vh + vd * vd)
        va_ref = max(va, 15.0)
        hdot = -vd
        phi, _, _ = quat_to_euler(quat)
        R = quat_to_rot(quat)
        tr = trim_for_speed(va_cmd)

        bump = not self._engaged
        self._engaged = True
        if delta_prev is None:
            delta_prev = (tr["aileron"], tr["elevator"], tr["rudder"], tr["throttle"])
        da_prev, de_prev, dr_prev, dt_prev = delta_prev

        # 횡가속도 명령 저크 제한
        if not math.isfinite(self._a_f):
            self._a_f = a_lat_meas
        step_a = self.jerk_lim * dt if dt > 0.0 else math.inf
        self._a_f += _clamp(a_lat_cmd - self._a_f, -step_a, step_a)
        a_lat = self._a_f

        # 고도 PID → 상향 가속도 명령 a_up (D on hdot)
        p_alt = PidParam(self.kp_h, self.ki_h, self.kd_h, Trim=0.0,
                         u_min=-self.a_up_lim, u_max=self.a_up_lim,
                         aw_enable=self.aw_enable, aw_tt=self.aw_tt)
        u0_alt = (self._seed_a_up + self.kd_h * hdot) if bump else 0.0
        a_up = pid_update(self._s_alt, p_alt, PidInput(h_cmd, h, hdot, dt, bump=bump, u_prev=u0_alt))
        if bump:
            self._seed_a_up = 0.0
        self._a_up_cmd = a_up

        # NED 가속도 명령 → 동체축 투영
        if vh > 1e-3:
            nr_n, nr_e = -ve / vh, vn / vh
        else:
            nr_n, nr_e = 0.0, 1.0
        a_c = np.array([a_lat * nr_n, a_lat * nr_e, -a_up], dtype=float)
        f_c = a_c - np.array([0.0, 0.0, G_MPS2], dtype=float)
        a_cb = R.T @ a_c
        f_cb = R.T @ f_c
        an_c = float(-a_cb[2])
        if self.turn_mode == "flat":
            phi_c = 0.0
            ay_c = _clamp(float(a_cb[1]), -self.a_flat_max, self.a_flat_max)
        else:
            # 뱅크 선회(BTT): 롤은 협조선회 각, 요 채널은 동체 y 비력 0 (g_b,y) 추종
            phi_c = _clamp(math.atan2(a_lat, G_MPS2), -self.phi_max, self.phi_max)
            ay_c = float(a_cb[1] - f_cb[1])
        self._an_cmd, self._ay_cmd = an_c, ay_c

        # ---- 1. 롤 채널 (롤 PID → δa)
        p_roll = PidParam(self.kp_phi, self.ki_phi, self.kd_phi, Trim=tr["aileron"],
                          u_min=-self.da_lim, u_max=self.da_lim,
                          aw_enable=self.aw_enable, aw_tt=self.aw_tt)
        da = pid_update(self._s_roll, p_roll, PidInput(phi_c, phi, p_rate, dt, bump=bump, u_prev=da_prev))

        # ---- 2. 종 채널 Three-Loop (a_n → q → δe)
        kdc_p = 1.0 + 1.0 / (va_ref * self.ka_pitch)
        ap_p = AutopilotParam(kdc_p, self.ka_pitch, self.kw_pitch, self.kq_pitch,
                              u_min=-self.de_lim, u_max=self.de_lim,
                              aw_enable=self.aw_enable, aw_tt=self.aw_tt)
        u_p = autopilot_update(self._s_p, ap_p,
                               AutopilotInput(an_c, -a_body[2], q_rate, dt, bump=bump,
                                              u_prev=PITCH_SIGN * de_prev))
        de = PITCH_SIGN * u_p

        # ---- 3. 요 채널 Three-Loop (a_y → r → δr)
        kdc_y = 1.0 + 1.0 / (va_ref * self.ka_yaw)
        ap_y = AutopilotParam(kdc_y, self.ka_yaw, self.kw_yaw, self.kr_yaw,
                              u_min=-self.dr_lim, u_max=self.dr_lim,
                              aw_enable=self.aw_enable, aw_tt=self.aw_tt)
        u_y = autopilot_update(self._s_y, ap_y,
                               AutopilotInput(ay_c, a_body[1], r_rate, dt, bump=bump,
                                              u_prev=YAW_SIGN * dr_prev))
        dr = YAW_SIGN * u_y

        # ---- 4. 속도 PI → δt
        p_spd = PidParam(self.kp_v, self.ki_v, 0.0, Trim=tr["throttle"],
                         u_min=0.0, u_max=1.0, aw_enable=self.aw_enable, aw_tt=self.aw_tt)
        d_thr = pid_update(self._s_spd, p_spd, PidInput(va_cmd, va, 0.0, dt, bump=bump, u_prev=dt_prev))

        return da, de, dr, d_thr

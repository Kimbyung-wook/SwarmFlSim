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


def quat_to_euler_and_rot(
    q: tuple[float, float, float, float] | np.ndarray,
) -> tuple[float, float, float, float, float, float, float, float, float, float, float, float]:
    """IMP-AGT-082: 단위 쿼터니언 (w,x,y,z) → (phi, theta, psi, r00..r22) 순수 스칼라 1회 계산."""
    e0, e1, e2, e3 = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    n = math.sqrt(e0 * e0 + e1 * e1 + e2 * e2 + e3 * e3)
    if n > 1e-12:
        inv = 1.0 / n
        e0, e1, e2, e3 = e0 * inv, e1 * inv, e2 * inv, e3 * inv
    e00, e11, e22, e33 = e0 * e0, e1 * e1, e2 * e2, e3 * e3
    e01, e02, e03 = e0 * e1, e0 * e2, e0 * e3
    e12, e13, e23 = e1 * e2, e1 * e3, e2 * e3
    phi = math.atan2(2.0 * (e01 + e23), e00 + e33 - e11 - e22)
    theta = math.asin(_clamp(2.0 * (e02 - e13), -1.0, 1.0))
    psi = math.atan2(2.0 * (e03 + e12), e00 + e11 - e22 - e33)
    return (
        phi, theta, psi,
        e11 + e00 - e22 - e33, 2.0 * (e12 - e03), 2.0 * (e13 + e02),
        2.0 * (e12 + e03), e22 + e00 - e11 - e33, 2.0 * (e23 - e01),
        2.0 * (e13 - e02), 2.0 * (e23 + e01), e33 + e00 - e11 - e22,
    )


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


def isa_rho(h_m: float) -> float:
    """국제표준대기(ISA) 밀도 ρ(h) [kg/m³] (대류권 0 ≤ h ≤ 11,000 m)."""
    h_c = _clamp(h_m, 0.0, 11000.0)
    return RHO_STD * ((1.0 - 2.25577e-5 * h_c) ** 4.25588)


@functools.lru_cache(maxsize=256)
def _trim_quantized(va_q: float, h_q: float) -> dict[str, float]:
    return compute_trim_6dof(va_q, 0.0, rho=isa_rho(h_q))


def trim_for_speed(va_mps: float, h_m: float = 0.0) -> dict[str, float]:
    """속도 0.5 m/s, 고도 250 m 격자로 캐시된 ISA 트림 조회."""
    va_q = round(_clamp(va_mps, 15.0, 40.0) * 2.0) / 2.0
    h_q = round(_clamp(h_m, 0.0, 6000.0) / 250.0) * 250.0
    return _trim_quantized(va_q, h_q)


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


def _pid_step(
    s: PidState, kp: float, ki: float, kd: float, trim: float,
    u_min: float, u_max: float, aw_enable: bool, aw_tt: float,
    r: float, y: float, dydt: float, dt: float, bump: bool, u_prev: float,
) -> float:
    """IMP-AGT-082: 데이터클래스 할당 없는 PID 1스텝 스칼라 연산 (pid_update와 수치 동일)."""
    dT = dt if (math.isfinite(dt) and dt > 0.0) else 0.0
    e = r - y
    P = kp * e
    D = -kd * dydt
    if bump:
        s.I = u_prev - (P + trim)
    else:
        s.I += ki * e * dT
    v = P + s.I + trim
    s.sat = 0
    if aw_enable:
        if v > u_max:
            s.sat = 1
            if aw_tt > 0.0 and dT > 0.0:
                s.I += (1.0 - math.exp(-dT / aw_tt)) * (u_max - v)
            else:
                s.I = u_max - P - trim
        elif v < u_min:
            s.sat = -1
            if aw_tt > 0.0 and dT > 0.0:
                s.I += (1.0 - math.exp(-dT / aw_tt)) * (u_min - v)
            else:
                s.I = u_min - P - trim
    u = P + s.I + D + trim
    s.u = u_min if u < u_min else (u_max if u > u_max else u)
    return s.u


def pid_update(s: PidState, p: PidParam, inp: PidInput) -> float:
    """PID 1스텝 연산: 비례·미분(측정값 미분) → 적분 / 무충돌 전환 → Anti-windup(D 제외) → 포화."""
    return _pid_step(
        s, p.Kp, p.Ki, p.Kd, p.Trim, p.u_min, p.u_max, p.aw_enable, p.aw_tt,
        inp.r, inp.y, inp.dydt, inp.dT, inp.bump, inp.u_prev,
    )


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


def _ap3_step(
    s: AutopilotState, kdc: float, kacc: float, ksyn: float, krate: float,
    u_min: float, u_max: float, aw_enable: bool, aw_tt: float,
    acc_cmd: float, acc: float, rate: float, dt: float, bump: bool, u_prev: float,
) -> float:
    """IMP-AGT-082: 데이터클래스 할당 없는 Three-Loop 1스텝 스칼라 연산 (autopilot_update와 수치 동일)."""
    dT = dt if (math.isfinite(dt) and dt > 0.0) else 0.0
    u_acc = kacc * (kdc * acc_cmd - acc)
    if bump:
        s.I = u_prev / krate + rate
    else:
        s.I += ksyn * (u_acc - rate) * dT
    u_rate = krate * (s.I - rate)
    s.sat = 0
    if aw_enable:
        if u_rate > u_max:
            s.sat = 1
            i_lim = u_max / krate + rate
            if aw_tt > 0.0 and dT > 0.0:
                s.I += (1.0 - math.exp(-dT / aw_tt)) * (i_lim - s.I)
            else:
                s.I = i_lim
        elif u_rate < u_min:
            s.sat = -1
            i_lim = u_min / krate + rate
            if aw_tt > 0.0 and dT > 0.0:
                s.I += (1.0 - math.exp(-dT / aw_tt)) * (i_lim - s.I)
            else:
                s.I = i_lim
    u_rate = krate * (s.I - rate)
    s.u = u_min if u_rate < u_min else (u_max if u_rate > u_max else u_rate)
    return s.u


def autopilot_update(s: AutopilotState, p: AutopilotParam, inp: AutopilotInput) -> float:
    """Three-Loop Topology 1스텝: 가속도 루프 → 합성 안정 적분기 → 각속도 루프 + Anti-windup + Bumpless."""
    return _ap3_step(
        s, p.Kdc, p.Kacc, p.Ksyn, p.Krate, p.u_min, p.u_max, p.aw_enable, p.aw_tt,
        inp.acc_cmd, inp.acc, inp.rate, inp.dT, inp.bump, inp.u_prev,
    )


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


def bank_angle_error_s(fy: float, fz: float, f_min: float = 0.2 * G_MPS2) -> tuple[float, float]:
    """IMP-AGT-082: 순수 스칼라 bank_angle_error (NumPy 배열 할당 없음)."""
    nyz = math.hypot(fy, fz)
    if nyz < 1e-9:
        return 0.0, nyz
    c = _clamp(-fz / nyz, -1.0, 1.0)
    sg = 1.0 if fy >= 0.0 else -1.0
    ph = sg * math.acos(c)
    if c < 0.0:  # 양극 접기: |φ̃| ≤ 90°
        ph -= sg * math.pi
    return ph * min(1.0, nyz / max(f_min, 1e-6)), nyz


def bank_angle_error(f_b: np.ndarray, f_min: float = 0.2 * G_MPS2) -> tuple[float, float]:
    """명령 비력 벡터 f_b의 동체 YZ 평면 투영과 양력축(−ẑ_b) 사이 각도 φ̃ (../bumpless/ap3_turn.py).

    반환: (φ̃ [rad], ‖f_yz‖ [m/s²]). 양의 φ̃는 오른쪽 뱅크 증가 방향(+p).
    """
    return bank_angle_error_s(float(f_b[1]), float(f_b[2]), f_min)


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


# ================================================================== 방식 B 게인 스케줄러 (동압 q̄ 1D + Va 해석식)
# 5x5 비행영역(25개 설계점, h∈[0,3000]m, Va∈[18.5,32]m/s) 고전 Bode 설계 → 41개 지점(설계 25 + 중간 16) 전 지점 PASS
_QBAR_KNOTS = np.array([210.0, 250.0, 300.0, 360.0, 430.0, 520.0, 627.0], dtype=float)

_LAW1_QBAR_TABLE: dict[str, np.ndarray] = {
    "kq":     np.array([0.282930, 0.265932, 0.217799, 0.167623, 0.160067, 0.160000, 0.160000], dtype=float),
    "kp_th":  np.array([10.77750, 11.51858, 13.46364, 15.23825, 15.16571, 14.69355, 14.05208], dtype=float),
    "ki_th":  np.array([13.20244, 14.11026, 16.49296, 18.66686, 18.57800, 17.99960, 17.21379], dtype=float),
    "kp_g":   np.array([0.794703, 0.791549, 0.787165, 0.782495, 0.778380, 0.774638, 0.771163], dtype=float),
    "ki_g":   np.array([0.458941, 0.457120, 0.454588, 0.451891, 0.449514, 0.447353, 0.445346], dtype=float),
    "kp_v":   np.array([0.095645, 0.090275, 0.082446, 0.074631, 0.068447, 0.062472, 0.055998], dtype=float),
    "ki_v":   np.array([0.012912, 0.012187, 0.011130, 0.010075, 0.009240, 0.008434, 0.007560], dtype=float),
    "kp_phi": np.array([8.945389, 8.793453, 8.502186, 8.092123, 7.788330, 7.564993, 7.364933], dtype=float),
    "ki_phi": np.array([9.392658, 9.233126, 8.927295, 8.496729, 8.177747, 7.943242, 7.733179], dtype=float),
    "kr_wo":  np.array([0.150000, 0.150000, 0.150000, 0.150000, 0.150000, 0.150000, 0.150000], dtype=float),
}
_LAW1_ALT_CPH = 0.668914
_LAW1_ALT_CIH = 0.051848

_LAW2_QBAR_TABLE: dict[str, np.ndarray] = {
    "kq":     np.array([0.288307, 0.271625, 0.251895, 0.240690, 0.237761, 0.240884, 0.248281], dtype=float),
    "kw_p":   np.array([5.000000, 5.000000, 5.000000, 5.000000, 5.000000, 5.000000, 5.000000], dtype=float),
    "ka_p":   np.array([0.170887, 0.162263, 0.147775, 0.129101, 0.112078, 0.096786, 0.083346], dtype=float),
    "kr":     np.array([0.250000, 0.249996, 0.249728, 0.242959, 0.206871, 0.164802, 0.159829], dtype=float),
    "kw_y":   np.array([2.029740, 2.121233, 2.404292, 2.948156, 3.718347, 4.708760, 4.998937], dtype=float),
    "ka_y":   np.array([0.357865, 0.349415, 0.319749, 0.259969, 0.212515, 0.176513, 0.149435], dtype=float),
    "kp_phi": np.array([2.142130, 1.969851, 1.710462, 1.431700, 1.230123, 1.094807, 1.013493], dtype=float),
    "ki_phi": np.array([2.249237, 2.068343, 1.795985, 1.503285, 1.291629, 1.149547, 1.064168], dtype=float),
    "kd_phi": np.array([0.128493, 0.119628, 0.107113, 0.094797, 0.085354, 0.078878, 0.075660], dtype=float),
    "kp_h":   np.array([0.453523, 0.449871, 0.444793, 0.439784, 0.436102, 0.433656, 0.432283], dtype=float),
    "ki_h":   np.array([0.030477, 0.030231, 0.029890, 0.029553, 0.029306, 0.029142, 0.029049], dtype=float),
    "kd_h":   np.array([0.800000, 0.800000, 0.800000, 0.800000, 0.800000, 0.800000, 0.800000], dtype=float),
}


_QBAR_KNOTS_T = (210.0, 250.0, 300.0, 360.0, 430.0, 520.0, 627.0)
_LAW1_QBAR_T: dict[str, tuple[float, ...]] = {k: tuple(float(v) for v in arr) for k, arr in _LAW1_QBAR_TABLE.items()}
_LAW2_QBAR_T: dict[str, tuple[float, ...]] = {k: tuple(float(v) for v in arr) for k, arr in _LAW2_QBAR_TABLE.items()}
_L1_KQ = _LAW1_QBAR_T["kq"]
_L1_KP_TH = _LAW1_QBAR_T["kp_th"]
_L1_KI_TH = _LAW1_QBAR_T["ki_th"]
_L1_KP_G = _LAW1_QBAR_T["kp_g"]
_L1_KI_G = _LAW1_QBAR_T["ki_g"]
_L1_KP_V = _LAW1_QBAR_T["kp_v"]
_L1_KI_V = _LAW1_QBAR_T["ki_v"]
_L1_KP_PHI = _LAW1_QBAR_T["kp_phi"]
_L1_KI_PHI = _LAW1_QBAR_T["ki_phi"]
_L1_KR_WO = _LAW1_QBAR_T["kr_wo"]
_L2_KQ = _LAW2_QBAR_T["kq"]
_L2_KW_P = _LAW2_QBAR_T["kw_p"]
_L2_KA_P = _LAW2_QBAR_T["ka_p"]
_L2_KR = _LAW2_QBAR_T["kr"]
_L2_KW_Y = _LAW2_QBAR_T["kw_y"]
_L2_KA_Y = _LAW2_QBAR_T["ka_y"]
_L2_KP_PHI = _LAW2_QBAR_T["kp_phi"]
_L2_KI_PHI = _LAW2_QBAR_T["ki_phi"]
_L2_KD_PHI = _LAW2_QBAR_T["kd_phi"]
_L2_KP_H = _LAW2_QBAR_T["kp_h"]
_L2_KI_H = _LAW2_QBAR_T["ki_h"]
_L2_KD_H = _LAW2_QBAR_T["kd_h"]

_ROLL_CPP = AEROSONDE.Gamma3 * AEROSONDE.C_ell_p + AEROSONDE.Gamma4 * AEROSONDE.C_n_p
_ROLL_CPDA = AEROSONDE.Gamma3 * AEROSONDE.C_ell_da + AEROSONDE.Gamma4 * AEROSONDE.C_n_da
_ROLL_BS = AEROSONDE.S_wing * AEROSONDE.b


def _qbar_seg(qbar_pa: float) -> tuple[int, int, float]:
    """IMP-AGT-082: 7-knot _QBAR_KNOTS_T 1D 선형 보간 구간 (i0, i1, t) 스칼라 탐색 (np.interp 대체)."""
    if qbar_pa <= 210.0:
        return 0, 0, 0.0
    if qbar_pa >= 627.0:
        return 6, 6, 0.0
    if qbar_pa < 360.0:
        if qbar_pa < 250.0:
            return 0, 1, (qbar_pa - 210.0) / 40.0
        if qbar_pa < 300.0:
            return 1, 2, (qbar_pa - 250.0) / 50.0
        return 2, 3, (qbar_pa - 300.0) / 60.0
    if qbar_pa < 430.0:
        return 3, 4, (qbar_pa - 360.0) / 70.0
    if qbar_pa < 520.0:
        return 4, 5, (qbar_pa - 430.0) / 90.0
    return 5, 6, (qbar_pa - 520.0) / 107.0


def _roll_inner_pmax(va_ref: float, rho: float, da_lim: float, zeta: float = 0.65) -> tuple[float, float]:
    """IMP-AGT-082: roll_pip_gains 중 (kp_inner, p_max) 스칼라 계산 (dict 할당 없음)."""
    va_s = 15.0 if va_ref < 15.0 else (40.0 if va_ref > 40.0 else va_ref)
    qSb = 0.5 * rho * va_s * va_s * _ROLL_BS
    a1 = -qSb * _ROLL_CPP * AEROSONDE.b / (2.0 * va_s)
    a2 = qSb * _ROLL_CPDA
    w_n = (a1 + ACT_BW_DEFAULT) / (2.0 * zeta)
    kp_inner = (w_n * w_n / ACT_BW_DEFAULT - a1) / a2
    if kp_inner < 0.03:
        kp_inner = 0.03
    p_max = 0.25 * (a2 / a1) * da_lim
    return kp_inner, p_max


def schedule_law1_gains(qbar_pa: float, va_mps: float, rho: float = RHO_STD,
                        da_lim: float = SURF_LIM_RAD) -> dict[str, float]:
    """Law 1 방식 B 물리변수 게인 스케줄링: 공력 루프(동압 q̄ 1D 보간) + 고도 루프(1/Va 해석식)."""
    i0, i1, t = _qbar_seg(qbar_pa)
    g = {k: arr[i0] + t * (arr[i1] - arr[i0]) for k, arr in _LAW1_QBAR_T.items()}
    va_ref = max(va_mps, 15.0)
    g["kp_h"] = _LAW1_ALT_CPH / va_ref
    g["ki_h"] = _LAW1_ALT_CIH / va_ref
    kp_p, p_max = _roll_inner_pmax(va_ref, rho, da_lim, zeta=0.65)
    g["kp_p"] = kp_p
    g["p_max"] = p_max
    return g


def schedule_law2_gains(qbar_pa: float, va_mps: float) -> dict[str, float]:
    """Law 2 방식 B 물리변수 게인 스케줄링: 공력 루프(동압 q̄ 1D 보간) + K_DC(1 + 1/(Va·K_A) 해석식)."""
    i0, i1, t = _qbar_seg(qbar_pa)
    g = {k: arr[i0] + t * (arr[i1] - arr[i0]) for k, arr in _LAW2_QBAR_T.items()}
    va_ref = max(va_mps, 15.0)
    g["kdc_p"] = 1.0 + 1.0 / (va_ref * g["ka_p"])
    g["kdc_y"] = 1.0 + 1.0 / (va_ref * g["ka_y"])
    return g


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
    gain_schedule: bool = True   # 방식 B 물리변수(q̄ 1D + Va 해석식) 게인 스케줄링
    sched_tau_s: float = 0.3     # 스케줄링 변수(q̄, Va) 1차 저역통과 필터 시정수 [s]
    k_r: float = 0.5
    tau_wo: float = 0.5

    # 종축 캐스케이드 기본 고정 게인 (gain_schedule=False 시 사용, Va = 25 m/s 설계점)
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
    _qbar_lp: float = math.nan
    _va_lp: float = math.nan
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
               a_lat_meas: float = 0.0, rho: float | None = None,
               _euler_rot: tuple[float, ...] | None = None) -> tuple[float, float, float, float]:
        """1스텝 연산 → (aileron, elevator, rudder, throttle)."""
        vh = math.hypot(vn, ve)
        va = math.sqrt(vh * vh + vd * vd)
        gamma = math.asin(_clamp(-vd / max(va, 1e-6), -1.0, 1.0)) if va > 1e-3 else 0.0
        er = quat_to_euler_and_rot(quat) if _euler_rot is None else _euler_rot
        phi, theta = er[0], er[1]
        r01, r02, r11, r12, r21, r22 = er[4], er[5], er[7], er[8], er[10], er[11]
        rho_eff = isa_rho(h) if rho is None else float(rho)
        tr = trim_for_speed(va_cmd, h_m=h if rho is None else 0.0)

        # 스케줄링 변수(동압 q̄, 대기속도 Va) 1차 LPF 갱신 (난류·센서 잡음의 게인 지터 차단)
        qbar_raw = 0.5 * rho_eff * va * va
        va_raw = max(va, 15.0)
        if not math.isfinite(self._qbar_lp) or not math.isfinite(self._va_lp):
            self._qbar_lp = qbar_raw
            self._va_lp = va_raw
        elif dt > 0.0 and self.sched_tau_s > 0.0:
            alpha_lp = 1.0 - math.exp(-dt / self.sched_tau_s)
            self._qbar_lp += alpha_lp * (qbar_raw - self._qbar_lp)
            self._va_lp += alpha_lp * (va_raw - self._va_lp)
        else:
            self._qbar_lp = qbar_raw
            self._va_lp = va_raw

        if self.gain_schedule:
            i0, i1, t = _qbar_seg(self._qbar_lp)
            va_ref = max(self._va_lp, 15.0)
            kp_h = _LAW1_ALT_CPH / va_ref
            ki_h = _LAW1_ALT_CIH / va_ref
            kp_g = _L1_KP_G[i0] + t * (_L1_KP_G[i1] - _L1_KP_G[i0])
            ki_g = _L1_KI_G[i0] + t * (_L1_KI_G[i1] - _L1_KI_G[i0])
            kpo_th = _L1_KP_TH[i0] + t * (_L1_KP_TH[i1] - _L1_KP_TH[i0])
            kio_th = _L1_KI_TH[i0] + t * (_L1_KI_TH[i1] - _L1_KI_TH[i0])
            kq_th = _L1_KQ[i0] + t * (_L1_KQ[i1] - _L1_KQ[i0])
            kp_v = _L1_KP_V[i0] + t * (_L1_KP_V[i1] - _L1_KP_V[i0])
            ki_v = _L1_KI_V[i0] + t * (_L1_KI_V[i1] - _L1_KI_V[i0])
            k_phit = _L1_KP_PHI[i0] + t * (_L1_KP_PHI[i1] - _L1_KP_PHI[i0])
            k_iphit = _L1_KI_PHI[i0] + t * (_L1_KI_PHI[i1] - _L1_KI_PHI[i0])
            kr_wo = _L1_KR_WO[i0] + t * (_L1_KR_WO[i1] - _L1_KR_WO[i0])
            kp_p, p_max_roll = _roll_inner_pmax(va_ref, rho_eff, self.da_lim, zeta=0.65)
        else:
            kp_h, ki_h = self.kp_h, self.ki_h
            kp_g, ki_g = self.kp_g, self.ki_g
            kpo_th, kio_th, kq_th = self.kpo_th, self.kio_th, self.kq_th
            kp_v, ki_v = self.kp_v, self.ki_v
            rg = roll_pip_gains(max(self._va_lp, 18.0), da_lim=self.da_lim, rho=rho_eff)
            kp_p, k_phit, k_iphit, p_max_roll = rg["kp_inner"], rg["k_phit"], rg["k_iphit"], rg["p_max"]
            kr_wo = self.k_r

        bump = not self._engaged
        self._engaged = True
        tr_da, tr_de, tr_dr, tr_dt, tr_th = tr["aileron"], tr["elevator"], tr["rudder"], tr["throttle"], tr["theta"]
        if delta_prev is None:
            da_prev, de_prev, dr_prev, dt_prev = tr_da, tr_de, tr_dr, tr_dt
        else:
            da_prev, de_prev, dr_prev, dt_prev = delta_prev

        aw_en, aw_tt = self.aw_enable, self.aw_tt

        # ---- 1. 종축 캐스케이드: 고도(PI) → γ(PI) → θ(PI) → q(P) → δe
        gam_c = _pid_step(self._s_alt, kp_h, ki_h, 0.0, 0.0, -self.gamma_max, self.gamma_max,
                          aw_en, aw_tt, h_cmd, h, 0.0, dt, bump, gamma + self._seed_dgam)
        self._seed_dgam = 0.0
        self._gamma_cmd = gam_c

        th_c = _pid_step(self._s_gam, kp_g, ki_g, 0.0, tr_th, -self.theta_max, self.theta_max,
                         aw_en, aw_tt, gam_c, gamma, 0.0, dt, bump, theta + self._seed_dth)
        self._seed_dth = 0.0
        self._theta_cmd = th_c

        # 피치각(PI) → q_cmd → 피치각속도(P) → δe = δe_trim − K_q·(q_cmd − q)
        q_lo_act = q_rate + (tr_de - self.de_lim) / kq_th
        q_hi_act = q_rate + (tr_de + self.de_lim) / kq_th
        q_min = max(-self.q_max, q_lo_act)
        q_max = min(self.q_max, q_hi_act)
        if q_min > q_max:
            q_min, q_max = -self.q_max, self.q_max
        q_prev_eq = q_rate + (tr_de - de_prev) / kq_th
        q_c = _pid_step(self._s_th, kpo_th, kio_th, 0.0, 0.0, q_min, q_max,
                        aw_en, aw_tt, th_c, theta, 0.0, dt, bump, q_prev_eq)
        self._q_cmd = q_c
        de = _clamp(tr_de + PITCH_SIGN * kq_th * (q_c - q_rate), -self.de_lim, self.de_lim)

        # ---- 2. 속도(PI) → 추력(δt)
        d_thr = _pid_step(self._s_spd, kp_v, ki_v, 0.0, tr_dt, 0.0, 1.0,
                          aw_en, aw_tt, va_cmd, va, 0.0, dt, bump, dt_prev)

        # ---- 3. 횡축: L1 횡가속도 명령 → 저크 제한 → 동체 YZ 평면 투영 φ̃ → 롤각(PI) → 롤각속도(P) → δa
        if not math.isfinite(self._a_f):
            self._a_f = a_lat_meas
        step_a = self.jerk_lim * dt if dt > 0.0 else math.inf
        self._a_f += _clamp(a_lat_cmd - self._a_f, -step_a, step_a)

        # 명령 비력 벡터 f_c = a_f · n_R − g · e_D (NED) → 동체축 R^T · f_c (YZ 성분 스칼라 계산)
        if vh > 1e-3:
            nr_n, nr_e = -ve / vh, vn / vh
        else:
            nr_n, nr_e = 0.0, 1.0
        fcn, fce, fcd = self._a_f * nr_n, self._a_f * nr_e, -G_MPS2
        f_cb_y = r01 * fcn + r11 * fce + r21 * fcd
        f_cb_z = r02 * fcn + r12 * fce + r22 * fcd
        phit_raw, _ = bank_angle_error_s(f_cb_y, f_cb_z)
        phit = _clamp(phit_raw, -self.phi_max - phi, self.phi_max - phi)
        self._phi_tilde = phit

        p_lo_act = p_rate + (-self.da_lim - tr_da) / kp_p
        p_hi_act = p_rate + (self.da_lim - tr_da) / kp_p
        p_min = max(-p_max_roll, p_lo_act)
        p_max = min(p_max_roll, p_hi_act)
        if p_min > p_max:
            p_min, p_max = -p_max_roll, p_max_roll
        p_prev_eq = p_rate + (da_prev - tr_da) / kp_p
        p_c = _pid_step(self._s_roll, k_phit, k_iphit, 0.0, 0.0, p_min, p_max,
                        aw_en, aw_tt, phit, 0.0, 0.0, dt, bump, p_prev_eq)
        self._p_cmd = p_c
        da = _clamp(tr_da + kp_p * (p_c - p_rate), -self.da_lim, self.da_lim)

        # ---- 4. 방향축: 요 각속도 wash-out 필터 → δr
        self._yaw.dr_trim = tr_dr
        self._yaw.k_r = kr_wo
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
    gain_schedule: bool = True   # 방식 B 물리변수(q̄ 1D + Va 해석식) 게인 스케줄링
    sched_tau_s: float = 0.3     # 스케줄링 변수(q̄, Va) 1차 저역통과 필터 시정수 [s]

    # Three-Loop 기본 고정 게인 (gain_schedule=False 시 사용, Va = 25 m/s)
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
    _qbar_lp: float = math.nan
    _va_lp: float = math.nan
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
               a_lat_meas: float = 0.0, rho: float | None = None,
               _euler_rot: tuple[float, ...] | None = None) -> tuple[float, float, float, float]:
        """1스텝 연산 → (aileron, elevator, rudder, throttle). a_body = 운동학적 가속도 f/m (동체 FRD)."""
        vh = math.hypot(vn, ve)
        va = math.sqrt(vh * vh + vd * vd)
        hdot = -vd
        er = quat_to_euler_and_rot(quat) if _euler_rot is None else _euler_rot
        phi = er[0]
        r01, r02, r11, r12, r21, r22 = er[4], er[5], er[7], er[8], er[10], er[11]
        rho_eff = isa_rho(h) if rho is None else float(rho)
        tr = trim_for_speed(va_cmd, h_m=h if rho is None else 0.0)

        # 스케줄링 변수(동압 q̄, 대기속도 Va) 1차 LPF 갱신
        qbar_raw = 0.5 * rho_eff * va * va
        va_raw = max(va, 15.0)
        if not math.isfinite(self._qbar_lp) or not math.isfinite(self._va_lp):
            self._qbar_lp = qbar_raw
            self._va_lp = va_raw
        elif dt > 0.0 and self.sched_tau_s > 0.0:
            alpha_lp = 1.0 - math.exp(-dt / self.sched_tau_s)
            self._qbar_lp += alpha_lp * (qbar_raw - self._qbar_lp)
            self._va_lp += alpha_lp * (va_raw - self._va_lp)
        else:
            self._qbar_lp = qbar_raw
            self._va_lp = va_raw
        va_ref = max(self._va_lp, 15.0)

        if self.gain_schedule:
            i0, i1, t = _qbar_seg(self._qbar_lp)
            kq_p = _L2_KQ[i0] + t * (_L2_KQ[i1] - _L2_KQ[i0])
            kw_p = _L2_KW_P[i0] + t * (_L2_KW_P[i1] - _L2_KW_P[i0])
            ka_p = _L2_KA_P[i0] + t * (_L2_KA_P[i1] - _L2_KA_P[i0])
            kdc_p = 1.0 + 1.0 / (va_ref * ka_p)
            kr_y = _L2_KR[i0] + t * (_L2_KR[i1] - _L2_KR[i0])
            kw_y = _L2_KW_Y[i0] + t * (_L2_KW_Y[i1] - _L2_KW_Y[i0])
            ka_y = _L2_KA_Y[i0] + t * (_L2_KA_Y[i1] - _L2_KA_Y[i0])
            kdc_y = 1.0 + 1.0 / (va_ref * ka_y)
            kp_phi = _L2_KP_PHI[i0] + t * (_L2_KP_PHI[i1] - _L2_KP_PHI[i0])
            ki_phi = _L2_KI_PHI[i0] + t * (_L2_KI_PHI[i1] - _L2_KI_PHI[i0])
            kd_phi = _L2_KD_PHI[i0] + t * (_L2_KD_PHI[i1] - _L2_KD_PHI[i0])
            kp_h = _L2_KP_H[i0] + t * (_L2_KP_H[i1] - _L2_KP_H[i0])
            ki_h = _L2_KI_H[i0] + t * (_L2_KI_H[i1] - _L2_KI_H[i0])
            kd_h = _L2_KD_H[i0] + t * (_L2_KD_H[i1] - _L2_KD_H[i0])
            kp_v = _L1_KP_V[i0] + t * (_L1_KP_V[i1] - _L1_KP_V[i0])
            ki_v = _L1_KI_V[i0] + t * (_L1_KI_V[i1] - _L1_KI_V[i0])
        else:
            kq_p, kw_p, ka_p = self.kq_pitch, self.kw_pitch, self.ka_pitch
            kdc_p = 1.0 + 1.0 / (va_ref * ka_p)
            kr_y, kw_y, ka_y = self.kr_yaw, self.kw_yaw, self.ka_yaw
            kdc_y = 1.0 + 1.0 / (va_ref * ka_y)
            kp_phi, ki_phi, kd_phi = self.kp_phi, self.ki_phi, self.kd_phi
            kp_h, ki_h, kd_h = self.kp_h, self.ki_h, self.kd_h
            kp_v, ki_v = self.kp_v, self.ki_v

        bump = not self._engaged
        self._engaged = True
        tr_da, tr_de, tr_dr, tr_dt = tr["aileron"], tr["elevator"], tr["rudder"], tr["throttle"]
        if delta_prev is None:
            da_prev, de_prev, dr_prev, dt_prev = tr_da, tr_de, tr_dr, tr_dt
        else:
            da_prev, de_prev, dr_prev, dt_prev = delta_prev

        aw_en, aw_tt = self.aw_enable, self.aw_tt

        # 횡가속도 명령 저크 제한
        if not math.isfinite(self._a_f):
            self._a_f = a_lat_meas
        step_a = self.jerk_lim * dt if dt > 0.0 else math.inf
        self._a_f += _clamp(a_lat_cmd - self._a_f, -step_a, step_a)
        a_lat = self._a_f

        # 고도 PID → 상향 가속도 명령 a_up (D on hdot)
        u0_alt = (self._seed_a_up + kd_h * hdot) if bump else 0.0
        a_up = _pid_step(self._s_alt, kp_h, ki_h, kd_h, 0.0, -self.a_up_lim, self.a_up_lim,
                         aw_en, aw_tt, h_cmd, h, hdot, dt, bump, u0_alt)
        if bump:
            self._seed_a_up = 0.0
        self._a_up_cmd = a_up

        # NED 가속도 명령 → 동체축 투영 (순수 스칼라 R^T · a_c, R^T · f_c)
        if vh > 1e-3:
            nr_n, nr_e = -ve / vh, vn / vh
        else:
            nr_n, nr_e = 0.0, 1.0
        ac_n, ac_e, ac_d = a_lat * nr_n, a_lat * nr_e, -a_up
        a_cb_y = r01 * ac_n + r11 * ac_e + r21 * ac_d
        a_cb_z = r02 * ac_n + r12 * ac_e + r22 * ac_d
        an_c = -a_cb_z
        if self.turn_mode == "flat":
            phi_c = 0.0
            ay_c = _clamp(a_cb_y, -self.a_flat_max, self.a_flat_max)
        else:
            # 뱅크 선회(BTT): 롤은 협조선회 각, 요 채널은 동체 y 비력 0 (g_b,y) 추종
            f_cb_y = r01 * ac_n + r11 * ac_e + r21 * (ac_d - G_MPS2)
            phi_c = _clamp(math.atan2(a_lat, G_MPS2), -self.phi_max, self.phi_max)
            ay_c = a_cb_y - f_cb_y
        self._an_cmd, self._ay_cmd = an_c, ay_c

        # ---- 1. 롤 채널 (롤 PID → δa)
        da = _pid_step(self._s_roll, kp_phi, ki_phi, kd_phi, tr_da, -self.da_lim, self.da_lim,
                       aw_en, aw_tt, phi_c, phi, p_rate, dt, bump, da_prev)

        # ---- 2. 종 채널 Three-Loop (a_n → q → δe)
        u_p = _ap3_step(self._s_p, kdc_p, ka_p, kw_p, kq_p, -self.de_lim, self.de_lim,
                        aw_en, aw_tt, an_c, -a_body[2], q_rate, dt, bump, PITCH_SIGN * de_prev)
        de = PITCH_SIGN * u_p

        # ---- 3. 요 채널 Three-Loop (a_y → r → δr)
        u_y = _ap3_step(self._s_y, kdc_y, ka_y, kw_y, kr_y, -self.dr_lim, self.dr_lim,
                        aw_en, aw_tt, ay_c, a_body[1], r_rate, dt, bump, YAW_SIGN * dr_prev)
        dr = YAW_SIGN * u_y

        # ---- 4. 속도 PI → δt
        d_thr = _pid_step(self._s_spd, kp_v, ki_v, 0.0, tr_dt, 0.0, 1.0,
                          aw_en, aw_tt, va_cmd, va, 0.0, dt, bump, dt_prev)

        return da, de, dr, d_thr

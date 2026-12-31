"""5-DoF F-16 동역학 모델 (12상태 Wind-Quaternion, docs/67_dof5_f16_design.md §2).

상태벡터 x (12):
    [x_N, x_E, alt, V_a, qw, qx, qy, qz, alpha, p_w, P_a, alpha_dot]
    - x_N, x_E: 지역 NED 평면 북·동 위치 [m]
    - alt: 고도(MSL, +위) [m]
    - V_a: 진대기속도 [m/s]
    - qw, qx, qy, qz: Wind→NED 단위 쿼터니언 q_{n/w} (짐벌락·1/cos(gamma) 특이점 완전 제거)
    - alpha: 받음각 [rad]
    - p_w: 속도축 롤각속도 [rad/s]
    - P_a: F-16 무차원 엔진 출력 상태 [0, 100]
    - alpha_dot: 받음각 변화율 [rad/s] (2차 받음각 동역학)

제어입력 u (3):
    [alpha_cmd (rad), pw_cmd (rad/s), throttle_cmd (0..max_throttle)]
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from .f16_params import F16Params

G_MPS2 = 9.80665
RHO_0 = 1.225
T_0 = 288.15
LAPSE_RATE = 0.0065
TROPOPAUSE_M = 11000.0
T_STRAT = 216.65
R_AIR = 287.05
GAMMA_AIR = 1.4

# 상태 인덱스 (12상태 Wind-Quaternion)
X_N = 0
X_E = 1
ALT = 2
VA = 3
QW = 4
QX = 5
QY = 6
QZ = 7
ALPHA = 8
PW = 9
PA = 10
ALPHA_DOT = 11
STATE_SIZE = 12

# 입력 인덱스
U_ALPHA = 0
U_PW = 1
U_THROTTLE = 2
INPUT_SIZE = 3


def wrap_pi(angle: float) -> float:
    """각도를 [-pi, pi] 범위로 정규화한다."""
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def euler_to_quat(chi: float, gamma: float, mu: float) -> np.ndarray:
    """ZYX 오일러각 (yaw=chi, pitch=gamma, roll=mu) -> 단위 쿼터니언 [qw, qx, qy, qz]."""
    cy, sy = math.cos(0.5 * chi), math.sin(0.5 * chi)
    cp, sp = math.cos(0.5 * gamma), math.sin(0.5 * gamma)
    cr, sr = math.cos(0.5 * mu), math.sin(0.5 * mu)
    return np.array([
        cr * cp * cy + sr * sp * sy,
        sr * cp * cy - cr * sp * sy,
        cr * sp * cy + sr * cp * sy,
        cr * cp * sy - sr * sp * cy,
    ], dtype=float)


def norm_quat(q: np.ndarray) -> np.ndarray:
    """쿼터니언 단위 정규화."""
    n = float(math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3]))
    if n > 1e-12:
        return q / n
    return np.array([1.0, 0.0, 0.0, 0.0], dtype=float)


def quat_mul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """해밀턴 쿼터니언 곱 a ⊗ b."""
    return np.array([
        a[0] * b[0] - a[1] * b[1] - a[2] * b[2] - a[3] * b[3],
        a[0] * b[1] + a[1] * b[0] + a[2] * b[3] - a[3] * b[2],
        a[0] * b[2] - a[1] * b[3] + a[2] * b[0] + a[3] * b[1],
        a[0] * b[3] + a[1] * b[2] - a[2] * b[1] + a[3] * b[0],
    ], dtype=float)


def quat_to_wind_axes(q: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """단위 쿼터니언 q_{n/w} -> 회전행렬 R_{n/w} 의 열벡터 (xw, yw, zw)."""
    w, x, y, z = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    xw = np.array([1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y)], dtype=float)
    yw = np.array([2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x)], dtype=float)
    zw = np.array([2.0 * (x * z + w * y), 2.0 * (y * z - w * x), 1.0 - 2.0 * (x * x + y * y)], dtype=float)
    return xw, yw, zw


def wind_euler(x: np.ndarray) -> tuple[float, float, float]:
    """12상태 Wind-Quaternion 벡터로부터 사람·외부 표시용 오일러각 (chi, gamma, mu) [rad] 추출."""
    q = norm_quat(x[QW : QZ + 1])
    xw, yw, zw = quat_to_wind_axes(q)
    gamma = math.asin(max(-1.0, min(1.0, float(-xw[2]))))
    chi = math.atan2(float(xw[1]), float(xw[0]))
    mu = math.atan2(float(yw[2]), float(zw[2]))
    return chi, gamma, mu


def quat_norm(x: np.ndarray) -> float:
    """상태 벡터 내 Wind-Quaternion 노름 ||q_{n/w}||."""
    return float(math.sqrt(x[QW] * x[QW] + x[QX] * x[QX] + x[QY] * x[QY] + x[QZ] * x[QZ]))


def isa_atmosphere(alt_m: float) -> tuple[float, float, float]:
    """대류권(<=11 km) + 성층권(11~20 km) ISA 표준 대기모델 (DEC-133 정합).

    Returns:
        (rho [kg/m^3], speed_of_sound [m/s], temperature [K])
    """
    h = max(0.0, min(20000.0, float(alt_m)))
    if h <= TROPOPAUSE_M:
        temp = T_0 - LAPSE_RATE * h
        rho = RHO_0 * (temp / T_0) ** (G_MPS2 / (LAPSE_RATE * R_AIR) - 1.0)
    else:
        temp = T_STRAT
        rho_11 = RHO_0 * (T_STRAT / T_0) ** (G_MPS2 / (LAPSE_RATE * R_AIR) - 1.0)
        rho = rho_11 * math.exp(-G_MPS2 * (h - TROPOPAUSE_M) / (R_AIR * T_STRAT))
    a_sound = math.sqrt(GAMMA_AIR * R_AIR * temp)
    return rho, a_sound, temp


def _interp1d(x: float, xs: Any, ys: Any) -> float:
    n = len(xs)
    if x <= xs[0]:
        return float(ys[0])
    if x >= xs[n - 1]:
        return float(ys[n - 1])
    i = 0
    while i < n - 2 and xs[i + 1] <= x:
        i += 1
    t = (x - xs[i]) / (xs[i + 1] - xs[i])
    return float(ys[i] + t * (ys[i + 1] - ys[i]))


def _interp2d(y: float, x: float, ys: Any, xs: Any, grid: Any) -> float:
    """간단한 이중 선형 보간 (클램핑 포함, 순수 스칼라 고속화)."""
    ny = len(ys)
    nx = len(xs)
    if y <= ys[0]:
        iy, ty = 0, 0.0
    elif y >= ys[ny - 1]:
        iy, ty = ny - 2, 1.0
    else:
        iy = 0
        while iy < ny - 2 and ys[iy + 1] <= y:
            iy += 1
        ty = (y - ys[iy]) / (ys[iy + 1] - ys[iy])
    if x <= xs[0]:
        ix, tx = 0, 0.0
    elif x >= xs[nx - 1]:
        ix, tx = nx - 2, 1.0
    else:
        ix = 0
        while ix < nx - 2 and xs[ix + 1] <= x:
            ix += 1
        tx = (x - xs[ix]) / (xs[ix + 1] - xs[ix])
    r0 = grid[iy]
    r1 = grid[iy + 1]
    return float((1.0 - ty) * (r0[ix] + tx * (r0[ix + 1] - r0[ix])) + ty * (r1[ix] + tx * (r1[ix + 1] - r1[ix])))


@dataclass(frozen=True)
class Observables5Dof:
    """현재 5-DoF 상태에서 유도되는 물리 관측량."""

    rho: float
    mach: float
    qbar: float
    cl: float
    cd: float
    lift_n: float
    drag_n: float
    thrust_n: float
    nz: float
    specific_energy_m: float
    specific_excess_power_mps: float
    corner_speed_mps: float
    pos_ned: np.ndarray
    vel_ned: np.ndarray
    nose_ned: np.ndarray
    acc_ned: np.ndarray


@dataclass(frozen=True)
class TrimResult5Dof:
    """정상 직선/상승 트림 계산 결과."""

    alpha_rad: float
    throttle: float
    pa: float
    thrust_n: float
    drag_n: float
    residual: float
    ok: bool


class F16Dof5Dynamics:
    """5-DoF F-16 동역학 플랜트 (협조선회 beta=0)."""

    def __init__(self, params: F16Params | None = None) -> None:
        self.p = params or F16Params()
        self._aero_m = np.asarray(self.p.aero_mach_grid, dtype=float)
        self._cl0 = np.asarray(self.p.cl_0_table, dtype=float)
        self._cla = np.asarray(self.p.cl_alpha_table, dtype=float)
        self._clmax = np.asarray(self.p.cl_max_table, dtype=float)
        self._cd0 = np.asarray(self.p.cd_0_table, dtype=float)
        self._k_ind = np.asarray(self.p.k_induced_table, dtype=float)

        self._t_alt = np.asarray(self.p.thrust_alt_grid_m, dtype=float)
        self._t_mach = np.asarray(self.p.thrust_mach_grid, dtype=float)
        self._t_idle = np.asarray(self.p.thrust_idle_n, dtype=float)
        self._t_mil = np.asarray(self.p.thrust_mil_n, dtype=float)
        self._t_max = np.asarray(self.p.thrust_max_n, dtype=float)

        # 스칼라 고속 보간용 순수 Python 튜플 캐시
        self._am_t = tuple(float(v) for v in self.p.aero_mach_grid)
        self._cl0_t = tuple(float(v) for v in self.p.cl_0_table)
        self._cla_t = tuple(float(v) for v in self.p.cl_alpha_table)
        self._clmax_t = tuple(float(v) for v in self.p.cl_max_table)
        self._cd0_t = tuple(float(v) for v in self.p.cd_0_table)
        self._kind_t = tuple(float(v) for v in self.p.k_induced_table)
        self._ta_t = tuple(float(v) for v in self.p.thrust_alt_grid_m)
        self._tm_t = tuple(float(v) for v in self.p.thrust_mach_grid)
        self._ti_t = tuple(tuple(float(v) for v in row) for row in self.p.thrust_idle_n)
        self._tmil_t = tuple(tuple(float(v) for v in row) for row in self.p.thrust_mil_n)
        self._tmax_t = tuple(tuple(float(v) for v in row) for row in self.p.thrust_max_n)

    def aero_coeffs(self, alpha_rad: float, mach: float) -> tuple[float, float, float, float]:
        """(C_L, C_D, C_L0, C_L_alpha) 를 반환한다."""
        xs = self._am_t
        n = len(xs)
        if mach <= xs[0]:
            i, t = 0, 0.0
        elif mach >= xs[n - 1]:
            i, t = n - 2, 1.0
        else:
            i = 0
            while i < n - 2 and xs[i + 1] <= mach:
                i += 1
            t = (mach - xs[i]) / (xs[i + 1] - xs[i])
        i1 = i + 1
        cl0 = self._cl0_t[i] + t * (self._cl0_t[i1] - self._cl0_t[i])
        cla = self._cla_t[i] + t * (self._cla_t[i1] - self._cla_t[i])
        cl_max = self._clmax_t[i] + t * (self._clmax_t[i1] - self._clmax_t[i])
        cd0 = self._cd0_t[i] + t * (self._cd0_t[i1] - self._cd0_t[i])
        k_ind = self._kind_t[i] + t * (self._kind_t[i1] - self._kind_t[i])

        cl_lin = cl0 + cla * alpha_rad
        # 고받음각 부드러운 실속 포화 (tanh 블렌딩)
        cl = cl_max * math.tanh(cl_lin / (cl_max if cl_max > 1e-6 else 1e-6))
        dcl = cl - self.p.cl_min_drag
        cd = cd0 + k_ind * dcl * dcl
        return cl, cd, cl0, cla

    def cl_max(self, mach: float) -> float:
        return _interp1d(mach, self._am_t, self._clmax_t)

    def thrust_bounds(self, alt_m: float, mach: float) -> tuple[float, float, float]:
        """(T_idle, T_mil, T_max) [N] 을 반환한다."""
        ys = self._ta_t
        xs = self._tm_t
        ny = len(ys)
        nx = len(xs)
        if alt_m <= ys[0]:
            iy, ty = 0, 0.0
        elif alt_m >= ys[ny - 1]:
            iy, ty = ny - 2, 1.0
        else:
            iy = 0
            while iy < ny - 2 and ys[iy + 1] <= alt_m:
                iy += 1
            ty = (alt_m - ys[iy]) / (ys[iy + 1] - ys[iy])
        if mach <= xs[0]:
            ix, tx = 0, 0.0
        elif mach >= xs[nx - 1]:
            ix, tx = nx - 2, 1.0
        else:
            ix = 0
            while ix < nx - 2 and xs[ix + 1] <= mach:
                ix += 1
            tx = (mach - xs[ix]) / (xs[ix + 1] - xs[ix])
        omt = 1.0 - ty
        iy1 = iy + 1
        ix1 = ix + 1
        r0 = self._ti_t[iy]; r1 = self._ti_t[iy1]
        t_idle = omt * (r0[ix] + tx * (r0[ix1] - r0[ix])) + ty * (r1[ix] + tx * (r1[ix1] - r1[ix]))
        r0 = self._tmil_t[iy]; r1 = self._tmil_t[iy1]
        t_mil = omt * (r0[ix] + tx * (r0[ix1] - r0[ix])) + ty * (r1[ix] + tx * (r1[ix1] - r1[ix]))
        r0 = self._tmax_t[iy]; r1 = self._tmax_t[iy1]
        t_max = omt * (r0[ix] + tx * (r0[ix1] - r0[ix])) + ty * (r1[ix] + tx * (r1[ix1] - r1[ix]))
        return t_idle, t_mil, t_max

    def thrust_from_pa(self, alt_m: float, mach: float, pa: float) -> float:
        """Stevens & Lewis P_a in [0, 100] 추력 보간식."""
        pa_c = max(0.0, min(100.0, float(pa)))
        t_idle, t_mil, t_max = self.thrust_bounds(alt_m, mach)
        if pa_c < 50.0:
            return t_idle + (t_mil - t_idle) * (pa_c / 50.0)
        return t_mil + (t_max - t_mil) * ((pa_c - 50.0) / 50.0)

    def throttle_to_pc(self, throttle: float) -> float:
        """스로틀 [0, max_throttle] -> 목표 엔진 출력 P_c [0, 100]."""
        th = max(0.0, min(self.p.max_throttle, float(throttle)))
        split = self.p.mil_throttle_split
        if th <= split:
            return 50.0 * (th / max(split, 1e-6))
        return 50.0 + 50.0 * ((th - split) / max(self.p.max_throttle - split, 1e-6))

    def pc_to_throttle(self, pc: float) -> float:
        """목표 엔진 출력 P_c [0, 100] -> 스로틀 [0, max_throttle]."""
        pc_c = max(0.0, min(100.0, float(pc)))
        split = self.p.mil_throttle_split
        if pc_c <= 50.0:
            return split * (pc_c / 50.0)
        return split + (self.p.max_throttle - split) * ((pc_c - 50.0) / 50.0)

    def invert_thrust(self, alt_m: float, mach: float, thrust_cmd_n: float) -> float:
        """요구 추력 [N] 을 스로틀 [0, max_throttle] 로 역보간한다."""
        t_idle, t_mil, t_max = self.thrust_bounds(alt_m, mach)
        if thrust_cmd_n <= t_idle:
            return 0.0
        if thrust_cmd_n >= t_max:
            return self.p.max_throttle
        if thrust_cmd_n <= t_mil:
            pc = 50.0 * (thrust_cmd_n - t_idle) / max(t_mil - t_idle, 1e-6)
        else:
            pc = 50.0 + 50.0 * (thrust_cmd_n - t_mil) / max(t_max - t_mil, 1e-6)
        return self.pc_to_throttle(pc)

    def corner_speed(self, alt_m: float, mach_hint: float = 0.7) -> float:
        """주어진 고도에서의 F-16 코너 속도 V_c(h) [m/s]."""
        rho, _, _ = isa_atmosphere(alt_m)
        cl_m = self.cl_max(mach_hint)
        w = self.p.mass_kg * G_MPS2
        return math.sqrt(2.0 * self.p.nz_max * w / max(rho * self.p.wing_area_m2 * cl_m, 1e-6))

    @staticmethod
    def wind_to_ned_matrix(chi: float, gamma: float, mu: float) -> np.ndarray:
        """속도(Wind) 좌표계 -> NED 회전행렬 R_{n/w}."""
        c_chi, s_chi = math.cos(chi), math.sin(chi)
        c_gam, s_gam = math.cos(gamma), math.sin(gamma)
        c_mu, s_mu = math.cos(mu), math.sin(mu)

        # x_w (속도 방향), y_w (우측), z_w (하방)
        xw = np.array([c_gam * c_chi, c_gam * s_chi, -s_gam], dtype=float)
        # mu=0 일 때 수평 우측 벡터
        y0 = np.array([-s_chi, c_chi, 0.0], dtype=float)
        z0 = np.array([s_gam * c_chi, s_gam * s_chi, c_gam], dtype=float)
        yw = c_mu * y0 + s_mu * z0
        zw = -s_mu * y0 + c_mu * z0
        return np.column_stack((xw, yw, zw))

    def nose_unit_ned(self, x: np.ndarray) -> np.ndarray:
        """동체 기수(+x_b) 단위벡터를 NED로 반환한다 (q_{n/b} = q_{n/w} ⊗ q_y(alpha))."""
        q = norm_quat(x[QW : QZ + 1])
        xw, _, zw = quat_to_wind_axes(q)
        ca, sa = math.cos(float(x[ALPHA])), math.sin(float(x[ALPHA]))
        return ca * xw - sa * zw

    def derivatives(self, x: np.ndarray, u: np.ndarray) -> np.ndarray:
        """특이점 없는 12상태 Wind-Quaternion 상태 미분 dx/dt 를 계산한다."""
        alt = max(0.0, float(x[ALT]))
        va = max(5.0, float(x[VA]))
        q_raw = np.array([float(x[QW]), float(x[QX]), float(x[QY]), float(x[QZ])], dtype=float)
        q_sq = float(np.dot(q_raw, q_raw))
        q = norm_quat(q_raw)
        xw, yw, zw = quat_to_wind_axes(q)

        alpha = float(x[ALPHA])
        pw = float(x[PW])
        pa = float(x[PA])
        alpha_dot = float(x[ALPHA_DOT]) if len(x) > ALPHA_DOT else 0.0

        alpha_cmd = max(self.p.alpha_min_rad, min(self.p.alpha_max_rad, float(u[U_ALPHA])))
        pw_cmd = max(-self.p.roll_rate_max_rps, min(self.p.roll_rate_max_rps, float(u[U_PW])))
        throttle_cmd = max(0.0, min(self.p.max_throttle, float(u[U_THROTTLE])))

        rho, a_sound, _ = isa_atmosphere(alt)
        mach = va / a_sound
        qbar = 0.5 * rho * va * va

        cl, cd, _, _ = self.aero_coeffs(alpha, mach)
        lift = qbar * self.p.wing_area_m2 * cl
        drag = qbar * self.p.wing_area_m2 * cd
        thrust = self.thrust_from_pa(alt, mach, pa)

        m = self.p.mass_kg
        c_alp, s_alp = math.cos(alpha), math.sin(alpha)

        # 저속 실속(V < 75 m/s) 양력 급감 및 실속 항력 증가
        stall_ratio = min(1.0, max(0.0, (va - 35.0) / 40.0))
        stall_lift_scale = stall_ratio * stall_ratio
        lift_eff = lift * stall_lift_scale
        drag_eff = drag + qbar * self.p.wing_area_m2 * 0.4 * (1.0 - stall_ratio)

        # 수직 하중배수 구조 포화 (안전 클램핑)
        normal_force = lift_eff + thrust * s_alp * stall_ratio
        max_nf = self.p.nz_max * m * G_MPS2
        min_nf = self.p.nz_min * m * G_MPS2
        normal_force = max(min_nf, min(max_nf, normal_force))

        dn = va * float(xw[0])
        de = va * float(xw[1])
        dalt = -va * float(xw[2])

        # Wind 좌표계 중력 성분 g_w = R_{n/w}^T * [0, 0, g]^T
        g_wx = G_MPS2 * float(xw[2])
        g_wy = G_MPS2 * float(yw[2])
        g_wz = G_MPS2 * float(zw[2])

        dva = (thrust * c_alp - drag_eff) / m + g_wx
        if x[VA] <= 5.0 and dva < 0.0:
            dva = 0.0

        # 특이점 없는 Wind 각속도 (p_w, q_w, r_w) — 1/cos(gamma) 완전 제거
        qw_rate = (normal_force / m - g_wz) / va
        if stall_ratio < 1.0 and float(xw[2]) < 0.0:
            # 깊은 실속 시 중력에 의한 자연 기수 하강(Nose-over)
            qw_rate -= (1.0 - stall_ratio) * (G_MPS2 / max(va, 15.0)) * (0.35 + 0.65 * (-float(xw[2])))
        rw_rate = g_wy / va

        # Wind-Quaternion 미분 + Baumgarte 정규화 (k_q = 10.0)
        q_dot = 0.5 * quat_mul(q_raw, np.array([0.0, pw, qw_rate, rw_rate], dtype=float))
        q_dot = q_dot + 10.0 * (1.0 - q_sq) * q_raw

        if self.p.alpha_dynamics_order >= 2:
            wn = self.p.omega_n_alpha
            zeta = self.p.zeta_alpha
            dalpha = max(-self.p.alpha_rate_max_rps, min(self.p.alpha_rate_max_rps, alpha_dot))
            dalpha_dot = wn * wn * (alpha_cmd - alpha) - 2.0 * zeta * wn * alpha_dot
        else:
            dalpha = (alpha_cmd - alpha) / max(self.p.tau_alpha_s, 1e-3)
            dalpha = max(-self.p.alpha_rate_max_rps, min(self.p.alpha_rate_max_rps, dalpha))
            dalpha_dot = 0.0

        dpw = (pw_cmd - pw) / max(self.p.tau_roll_s, 1e-3)

        pc = self.throttle_to_pc(throttle_cmd)
        dpa = (pc - pa) / max(self.p.tau_power_s, 1e-3)

        return np.array(
            [dn, de, dalt, dva, q_dot[0], q_dot[1], q_dot[2], q_dot[3], dalpha, dpw, dpa, dalpha_dot],
            dtype=float,
        )

    def step_rk4(self, x: np.ndarray, u: np.ndarray, dt: float = 0.02, substeps: int = 1) -> np.ndarray:
        """고정 스텝 RK4 적분 (기본 50 Hz, 매 스텝 단위 쿼터니언 정규화)."""
        h = dt / max(1, substeps)
        s = np.array(x, dtype=float, copy=True)
        for _ in range(max(1, substeps)):
            k1 = self.derivatives(s, u)
            k2 = self.derivatives(s + 0.5 * h * k1, u)
            k3 = self.derivatives(s + 0.5 * h * k2, u)
            k4 = self.derivatives(s + h * k3, u)
            s = s + (h / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
            s[ALT] = max(0.0, s[ALT])
            s[VA] = max(5.0, s[VA])
            s[QW : QZ + 1] = norm_quat(s[QW : QZ + 1])
            s[ALPHA] = max(self.p.alpha_min_rad, min(self.p.alpha_max_rad, s[ALPHA]))
            if s[ALPHA] <= self.p.alpha_min_rad or s[ALPHA] >= self.p.alpha_max_rad:
                s[ALPHA_DOT] = 0.0
            s[PA] = max(0.0, min(100.0, s[PA]))
        return s

    def observables(self, x: np.ndarray, u: np.ndarray | None = None) -> Observables5Dof:
        """현재 상태의 물리량 및 해석적 관성 가속도(DEC-134)를 반환한다."""
        alt = max(0.0, float(x[ALT]))
        va = max(5.0, float(x[VA]))
        q = norm_quat(x[QW : QZ + 1])
        xw, yw, zw = quat_to_wind_axes(q)
        alpha = float(x[ALPHA])
        pa = float(x[PA])

        rho, a_sound, _ = isa_atmosphere(alt)
        mach = va / a_sound
        qbar = 0.5 * rho * va * va
        cl, cd, _, _ = self.aero_coeffs(alpha, mach)
        stall_ratio = min(1.0, max(0.0, (va - 35.0) / 40.0))
        lift = qbar * self.p.wing_area_m2 * cl * (stall_ratio * stall_ratio)
        drag = qbar * self.p.wing_area_m2 * (cd + 0.4 * (1.0 - stall_ratio))
        thrust = self.thrust_from_pa(alt, mach, pa)
        w = self.p.mass_kg * G_MPS2
        normal_force = max(self.p.nz_min * w, min(self.p.nz_max * w, lift + thrust * math.sin(alpha) * stall_ratio))
        nz = normal_force / w

        es = alt + (va * va) / (2.0 * G_MPS2)
        ps = (thrust - drag) * va / w
        vc = self.corner_speed(alt, mach)

        pos_ned = np.array([float(x[X_N]), float(x[X_E]), -alt], dtype=float)
        vel_ned = va * xw
        nose_ned = math.cos(alpha) * xw - math.sin(alpha) * zw

        m = self.p.mass_kg
        ax_w = (thrust * math.cos(alpha) - drag) / m + G_MPS2 * float(xw[2])
        ay_w = G_MPS2 * float(yw[2])
        az_w = -normal_force / m + G_MPS2 * float(zw[2])
        acc_ned = ax_w * xw + ay_w * yw + az_w * zw

        return Observables5Dof(
            rho=rho,
            mach=mach,
            qbar=qbar,
            cl=cl,
            cd=cd,
            lift_n=lift,
            drag_n=drag,
            thrust_n=thrust,
            nz=nz,
            specific_energy_m=es,
            specific_excess_power_mps=ps,
            corner_speed_mps=vc,
            pos_ned=pos_ned,
            vel_ned=vel_ned,
            nose_ned=nose_ned,
            acc_ned=acc_ned,
        )

    def compute_trim(self, va_mps: float, alt_m: float, gamma_rad: float = 0.0) -> TrimResult5Dof:
        """정상 직선/일정 경로각 트림 (alpha, throttle, P_a) 을 반복 계산한다."""
        rho, a_sound, _ = isa_atmosphere(alt_m)
        mach = va_mps / a_sound
        qbar = 0.5 * rho * va_mps * va_mps
        w = self.p.mass_kg * G_MPS2
        q_s = max(qbar * self.p.wing_area_m2, 1e-6)

        alpha = 0.05
        thrust = 0.2 * w
        for _ in range(30):
            cl_req = (w * math.cos(gamma_rad) - thrust * math.sin(alpha)) / q_s
            _, cd, cl0, cla = self.aero_coeffs(alpha, mach)
            cl_m = self.cl_max(mach)
            ratio = max(-0.98, min(0.98, cl_req / max(cl_m, 1e-6)))
            cl_lin_req = cl_m * math.atanh(ratio)
            alpha_new = (cl_lin_req - cl0) / max(cla, 1e-6)
            alpha_new = max(self.p.alpha_min_rad, min(self.p.alpha_max_rad, alpha_new))
            _, cd_new, _, _ = self.aero_coeffs(alpha_new, mach)
            drag_new = q_s * cd_new
            thrust_new = (drag_new + w * math.sin(gamma_rad)) / max(math.cos(alpha_new), 0.2)
            if abs(alpha_new - alpha) < 1e-10 and abs(thrust_new - thrust) < 1e-6:
                alpha, thrust = alpha_new, thrust_new
                break
            alpha, thrust = alpha_new, thrust_new

        throttle = self.invert_thrust(alt_m, mach, thrust)
        pa = self.throttle_to_pc(throttle)
        t_actual = self.thrust_from_pa(alt_m, mach, pa)
        cl, cd, _, _ = self.aero_coeffs(alpha, mach)
        lift = q_s * cl
        drag = q_s * cd
        res_v = abs((t_actual * math.cos(alpha) - drag) / self.p.mass_kg - G_MPS2 * math.sin(gamma_rad))
        res_g = abs((lift + t_actual * math.sin(alpha) - w * math.cos(gamma_rad)) / (self.p.mass_kg * va_mps))
        residual = math.hypot(res_v, res_g * va_mps)
        return TrimResult5Dof(
            alpha_rad=alpha,
            throttle=throttle,
            pa=pa,
            thrust_n=t_actual,
            drag_n=drag,
            residual=residual,
            ok=residual < 1e-3,
        )

    def make_state(
        self,
        north_m: float,
        east_m: float,
        alt_m: float,
        va_mps: float,
        chi_rad: float,
        gamma_rad: float = 0.0,
        mu_rad: float = 0.0,
    ) -> np.ndarray:
        """트림 받음각·엔진 출력·Wind-Quaternion 으로 초기화된 12상태 벡터를 생성한다."""
        trim = self.compute_trim(va_mps, alt_m, gamma_rad)
        q = euler_to_quat(wrap_pi(chi_rad), gamma_rad, wrap_pi(mu_rad))
        return np.array(
            [north_m, east_m, alt_m, va_mps, q[0], q[1], q[2], q[3], trim.alpha_rad, 0.0, trim.pa, 0.0],
            dtype=float,
        )

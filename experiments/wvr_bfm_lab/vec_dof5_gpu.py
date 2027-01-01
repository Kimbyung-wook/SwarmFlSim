"""PyTorch GPU 배치 벡터화 5-DoF F-16 동역학, GNC/RTA 및 광역 DR 1:1 WVR 환경.

공개(Distribution A) 근거 문헌:
1. Seo, Y., Sferrazza, C., Geng, H., Nauman, M., Yin, Z.-H., & Abbeel, P. (2025).
   "FastTD3: Simple, Fast, and Capable Reinforcement Learning for Humanoid Control."
   arXiv:2505.22642 (대규모 병렬 시뮬레이션 + 대형 배치 + Distributional C51 Critic).
2. Seo, Y., Sferrazza, C., Chen, J., Shi, G., Duan, R., & Abbeel, P. (2025).
   "Learning Sim-to-Real Humanoid Locomotion in 15 Minutes (FastSAC & FastTD3)."
   arXiv:2512.01996 (수천 병렬 환경 + 강한 Domain Randomization 단일 GPU 고속 수렴).
3. Lee, H., et al. (2025). "SimBa: Simplicity Bias for Scaling Up Parameters in Deep
   Reinforcement Learning." ICLR 2025 / arXiv:2410.09754.
4. Kim, D., Lee, Y., et al. (2026). "FlashSAC: Fast and Stable Off-Policy Reinforcement
   Learning for High-Dimensional Robot Control." arXiv:2604.04539.
5. Jang, S.-A. (2012). "Study of Intelligent Pilot Model Based on Basic Fighter
   Maneuvering for Air Combat Simulation." Inha Univ. PhD Dissertation (5-DoF F-16).

설계 원칙:
- 기존 NumPy ``F16Dof5Dynamics``(12상태 Wind-Quaternion)와 1:1 수학적 정합성 보장.
- GPU VRAM 공유 안전: 호출 측에서 ``torch.cuda.set_per_process_memory_fraction(0.45)`` 적용 가능.
"""

from __future__ import annotations

import math
from typing import Any

import torch

from .dof5_f16 import (
    ALPHA,
    ALPHA_DOT,
    ALT,
    G_MPS2,
    GAMMA_AIR,
    LAPSE_RATE,
    PA,
    PW,
    QW,
    QX,
    QY,
    QZ,
    R_AIR,
    RHO_0,
    STATE_SIZE,
    T_0,
    T_STRAT,
    TROPOPAUSE_M,
    U_ALPHA,
    U_PW,
    U_THROTTLE,
    VA,
    X_E,
    X_N,
)
from .f16_params import F16Params
from .gun_wez import GunWezConfig

DEG2RAD = math.pi / 180.0
RAD2DEG = 180.0 / math.pi
_RHO_EXP = G_MPS2 / (LAPSE_RATE * R_AIR) - 1.0
_RHO_11 = RHO_0 * ((T_STRAT / T_0) ** _RHO_EXP)


def wrap_pi_t(angle: torch.Tensor) -> torch.Tensor:
    """각도 텐서를 [-pi, pi]로 정규화한다."""
    return torch.remainder(angle + math.pi, 2.0 * math.pi) - math.pi


def euler_to_quat_t(chi: torch.Tensor, gamma: torch.Tensor, mu: torch.Tensor) -> torch.Tensor:
    """배치 ZYX 오일러각 (chi, gamma, mu) [B] -> 단위 쿼터니언 [B, 4]."""
    cy, sy = torch.cos(0.5 * chi), torch.sin(0.5 * chi)
    cp, sp = torch.cos(0.5 * gamma), torch.sin(0.5 * gamma)
    cr, sr = torch.cos(0.5 * mu), torch.sin(0.5 * mu)
    qw = cr * cp * cy + sr * sp * sy
    qx = sr * cp * cy - cr * sp * sy
    qy = cr * sp * cy + sr * cp * sy
    qz = cr * cp * sy - sr * sp * cy
    return torch.stack((qw, qx, qy, qz), dim=-1)


def norm_quat_t(q: torch.Tensor) -> torch.Tensor:
    """배치 쿼터니언 [..., 4] 단위 정규화."""
    n = torch.linalg.norm(q, dim=-1, keepdim=True)
    fallback = torch.zeros_like(q)
    fallback[..., 0] = 1.0
    return torch.where(n > 1e-12, q / n.clamp(min=1e-12), fallback)


def quat_mul_t(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    """배치 해밀턴 쿼터니언 곱 a ⊗ b ([..., 4])."""
    aw, ax, ay, az = a[..., 0], a[..., 1], a[..., 2], a[..., 3]
    bw, bx, by, bz = b[..., 0], b[..., 1], b[..., 2], b[..., 3]
    return torch.stack(
        (
            aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
        ),
        dim=-1,
    )


def quat_to_wind_axes_t(q: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """단위 쿼터니언 [..., 4] -> (xw, yw, zw) 각각 [..., 3]."""
    w, x, y, z = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
    xw = torch.stack((1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y)), dim=-1)
    yw = torch.stack((2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x)), dim=-1)
    zw = torch.stack((2.0 * (x * z + w * y), 2.0 * (y * z - w * x), 1.0 - 2.0 * (x * x + y * y)), dim=-1)
    return xw, yw, zw


def wind_euler_t(x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """12상태 배치 [B, 12] -> (chi, gamma, mu) 각 [B]."""
    q = norm_quat_t(x[..., QW : QZ + 1])
    xw, yw, zw = quat_to_wind_axes_t(q)
    gamma = torch.asin((-xw[..., 2]).clamp(-1.0, 1.0))
    chi = torch.atan2(xw[..., 1], xw[..., 0])
    mu = torch.atan2(yw[..., 2], zw[..., 2])
    return chi, gamma, mu


def isa_atmosphere_t(alt_m: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """배치 ISA 표준 대기 (<=11 km 대류권 + 11~20 km 성층권) -> (rho, a_sound)."""
    h = alt_m.clamp(0.0, 20000.0)
    tropo = h <= TROPOPAUSE_M
    temp_tr = T_0 - LAPSE_RATE * h
    rho_tr = RHO_0 * torch.pow((temp_tr / T_0).clamp(min=1e-6), _RHO_EXP)
    rho_st = _RHO_11 * torch.exp(-G_MPS2 * (h - TROPOPAUSE_M) / (R_AIR * T_STRAT))
    temp = torch.where(tropo, temp_tr, torch.full_like(h, T_STRAT))
    rho = torch.where(tropo, rho_tr, rho_st)
    a_sound = torch.sqrt(GAMMA_AIR * R_AIR * temp)
    return rho, a_sound


def _interp1d_t(x: torch.Tensor, xs: torch.Tensor, ys: torch.Tensor, lo: float, hi: float) -> torch.Tensor:
    """배치 1D 선형 보간 (클램핑 포함, CPU-GPU 동기화 0건)."""
    n = xs.shape[0]
    xc = x.clamp(lo, hi)
    idx = (torch.searchsorted(xs, xc, right=True) - 1).clamp(0, n - 2)
    x0 = xs[idx]
    x1 = xs[idx + 1]
    t = (xc - x0) / (x1 - x0).clamp(min=1e-12)
    return ys[idx] + t * (ys[idx + 1] - ys[idx])


def _interp2d_t(
    y: torch.Tensor,
    x: torch.Tensor,
    ys: torch.Tensor,
    xs: torch.Tensor,
    grid: torch.Tensor,
    y_lo: float,
    y_hi: float,
    x_lo: float,
    x_hi: float,
) -> torch.Tensor:
    """배치 2D 이중 선형 보간 (grid: [Ny, Nx], CPU-GPU 동기화 0건)."""
    ny, nx = ys.shape[0], xs.shape[0]
    yc = y.clamp(y_lo, y_hi)
    xc = x.clamp(x_lo, x_hi)
    iy = (torch.searchsorted(ys, yc, right=True) - 1).clamp(0, ny - 2)
    ix = (torch.searchsorted(xs, xc, right=True) - 1).clamp(0, nx - 2)
    ty = (yc - ys[iy]) / (ys[iy + 1] - ys[iy]).clamp(min=1e-12)
    tx = (xc - xs[ix]) / (xs[ix + 1] - xs[ix]).clamp(min=1e-12)
    g00 = grid[iy, ix]
    g01 = grid[iy, ix + 1]
    g10 = grid[iy + 1, ix]
    g11 = grid[iy + 1, ix + 1]
    return (1.0 - ty) * (g00 + tx * (g01 - g00)) + ty * (g10 + tx * (g11 - g10))


class TorchDof5Dynamics:
    """PyTorch 배치 벡터화 12상태 Wind-Quaternion 5-DoF 동역학 (``F16Dof5Dynamics`` 정합)."""

    def __init__(
        self,
        params: F16Params | None = None,
        device: torch.device | str = "cpu",
        dtype: torch.dtype = torch.float32,
    ) -> None:
        self.p = params or F16Params.jang_2012()
        self.device = torch.device(device)
        self.dtype = dtype

        def _t(v: Any) -> torch.Tensor:
            return torch.tensor(v, device=self.device, dtype=self.dtype)

        self.aero_m = _t(self.p.aero_mach_grid)
        self.aero_m_lo = float(self.p.aero_mach_grid[0])
        self.aero_m_hi = float(self.p.aero_mach_grid[-1])
        self.cl0 = _t(self.p.cl_0_table)
        self.cla = _t(self.p.cl_alpha_table)
        self.clmax = _t(self.p.cl_max_table)
        self.cd0 = _t(self.p.cd_0_table)
        self.k_ind = _t(self.p.k_induced_table)

        self.t_alt = _t(self.p.thrust_alt_grid_m)
        self.t_alt_lo = float(self.p.thrust_alt_grid_m[0])
        self.t_alt_hi = float(self.p.thrust_alt_grid_m[-1])
        self.t_mach = _t(self.p.thrust_mach_grid)
        self.t_mach_lo = float(self.p.thrust_mach_grid[0])
        self.t_mach_hi = float(self.p.thrust_mach_grid[-1])
        self.t_idle = _t(self.p.thrust_idle_n)
        self.t_mil = _t(self.p.thrust_mil_n)
        self.t_max = _t(self.p.thrust_max_n)

    def aero_coeffs(
        self, alpha_rad: torch.Tensor, mach: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        """배치 (C_L, C_D, C_L0, C_L_alpha) 산출."""
        cl0 = _interp1d_t(mach, self.aero_m, self.cl0, self.aero_m_lo, self.aero_m_hi)
        cla = _interp1d_t(mach, self.aero_m, self.cla, self.aero_m_lo, self.aero_m_hi)
        cl_max = _interp1d_t(mach, self.aero_m, self.clmax, self.aero_m_lo, self.aero_m_hi)
        cd0 = _interp1d_t(mach, self.aero_m, self.cd0, self.aero_m_lo, self.aero_m_hi)
        k_ind = _interp1d_t(mach, self.aero_m, self.k_ind, self.aero_m_lo, self.aero_m_hi)
        cl_lin = cl0 + cla * alpha_rad
        cl = cl_max * torch.tanh(cl_lin / cl_max.clamp(min=1e-6))
        dcl = cl - self.p.cl_min_drag
        cd = cd0 + k_ind * dcl * dcl
        return cl, cd, cl0, cla

    def cl_max(self, mach: torch.Tensor) -> torch.Tensor:
        return _interp1d_t(mach, self.aero_m, self.clmax, self.aero_m_lo, self.aero_m_hi)

    def thrust_bounds(
        self, alt_m: torch.Tensor, mach: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        ti = _interp2d_t(alt_m, mach, self.t_alt, self.t_mach, self.t_idle, self.t_alt_lo, self.t_alt_hi, self.t_mach_lo, self.t_mach_hi)
        tm = _interp2d_t(alt_m, mach, self.t_alt, self.t_mach, self.t_mil, self.t_alt_lo, self.t_alt_hi, self.t_mach_lo, self.t_mach_hi)
        tx = _interp2d_t(alt_m, mach, self.t_alt, self.t_mach, self.t_max, self.t_alt_lo, self.t_alt_hi, self.t_mach_lo, self.t_mach_hi)
        return ti, tm, tx

    def thrust_from_pa(self, alt_m: torch.Tensor, mach: torch.Tensor, pa: torch.Tensor) -> torch.Tensor:
        pa_c = pa.clamp(0.0, 100.0)
        t_idle, t_mil, t_max = self.thrust_bounds(alt_m, mach)
        low = t_idle + (t_mil - t_idle) * (pa_c / 50.0)
        high = t_mil + (t_max - t_mil) * ((pa_c - 50.0) / 50.0)
        return torch.where(pa_c < 50.0, low, high)

    def throttle_to_pc(self, throttle: torch.Tensor) -> torch.Tensor:
        th = throttle.clamp(0.0, self.p.max_throttle)
        split = self.p.mil_throttle_split
        low = 50.0 * (th / max(split, 1e-6))
        high = 50.0 + 50.0 * ((th - split) / max(self.p.max_throttle - split, 1e-6))
        return torch.where(th <= split, low, high)

    def invert_thrust(self, alt_m: torch.Tensor, mach: torch.Tensor, thrust_cmd_n: torch.Tensor) -> torch.Tensor:
        t_idle, t_mil, t_max = self.thrust_bounds(alt_m, mach)
        pc_lo = 50.0 * (thrust_cmd_n - t_idle) / (t_mil - t_idle).clamp(min=1e-6)
        pc_hi = 50.0 + 50.0 * (thrust_cmd_n - t_mil) / (t_max - t_mil).clamp(min=1e-6)
        pc = torch.where(thrust_cmd_n <= t_mil, pc_lo, pc_hi).clamp(0.0, 100.0)
        split = self.p.mil_throttle_split
        th_lo = split * (pc / 50.0)
        th_hi = split + (self.p.max_throttle - split) * ((pc - 50.0) / 50.0)
        return torch.where(pc <= 50.0, th_lo, th_hi).clamp(0.0, self.p.max_throttle)

    def derivatives(self, x: torch.Tensor, u: torch.Tensor) -> torch.Tensor:
        """배치 12상태 미분 dx/dt ([B, 12]). ``F16Dof5Dynamics.derivatives``와 1:1 동치."""
        alt = x[..., ALT].clamp(min=0.0)
        va = x[..., VA].clamp(min=5.0)
        q_raw = x[..., QW : QZ + 1]
        q_sq = (q_raw * q_raw).sum(dim=-1, keepdim=True)
        q = norm_quat_t(q_raw)
        xw, yw, zw = quat_to_wind_axes_t(q)

        alpha = x[..., ALPHA]
        pw = x[..., PW]
        pa = x[..., PA]
        alpha_dot = x[..., ALPHA_DOT]

        alpha_cmd = u[..., U_ALPHA].clamp(self.p.alpha_min_rad, self.p.alpha_max_rad)
        pw_cmd = u[..., U_PW].clamp(-self.p.roll_rate_max_rps, self.p.roll_rate_max_rps)
        throttle_cmd = u[..., U_THROTTLE].clamp(0.0, self.p.max_throttle)

        rho, a_sound = isa_atmosphere_t(alt)
        mach = va / a_sound
        qbar = 0.5 * rho * va * va

        cl, cd, _, _ = self.aero_coeffs(alpha, mach)
        lift = qbar * self.p.wing_area_m2 * cl
        drag = qbar * self.p.wing_area_m2 * cd
        thrust = self.thrust_from_pa(alt, mach, pa)

        m = self.p.mass_kg
        c_alp = torch.cos(alpha)
        s_alp = torch.sin(alpha)

        stall_ratio = ((va - 35.0) / 40.0).clamp(0.0, 1.0)
        lift_eff = lift * (stall_ratio * stall_ratio)
        drag_eff = drag + qbar * self.p.wing_area_m2 * 0.4 * (1.0 - stall_ratio)

        w_n = m * G_MPS2
        normal_force = (lift_eff + thrust * s_alp * stall_ratio).clamp(
            self.p.nz_min * w_n, self.p.nz_max * w_n
        )

        dn = va * xw[..., 0]
        de = va * xw[..., 1]
        dalt = -va * xw[..., 2]

        g_wx = G_MPS2 * xw[..., 2]
        g_wy = G_MPS2 * yw[..., 2]
        g_wz = G_MPS2 * zw[..., 2]

        dva = (thrust * c_alp - drag_eff) / m + g_wx
        dva = torch.where((x[..., VA] <= 5.0) & (dva < 0.0), torch.zeros_like(dva), dva)

        qw_rate = (normal_force / m - g_wz) / va
        nose_over = (1.0 - stall_ratio) * (G_MPS2 / va.clamp(min=15.0)) * (0.35 + 0.65 * (-xw[..., 2]))
        qw_rate = torch.where((stall_ratio < 1.0) & (xw[..., 2] < 0.0), qw_rate - nose_over, qw_rate)
        rw_rate = g_wy / va

        omega_q = torch.stack((torch.zeros_like(pw), pw, qw_rate, rw_rate), dim=-1)
        q_dot = 0.5 * quat_mul_t(q_raw, omega_q) + 10.0 * (1.0 - q_sq) * q_raw

        if self.p.alpha_dynamics_order >= 2:
            wn = self.p.omega_n_alpha
            zeta = self.p.zeta_alpha
            dalpha = alpha_dot.clamp(-self.p.alpha_rate_max_rps, self.p.alpha_rate_max_rps)
            dalpha_dot = wn * wn * (alpha_cmd - alpha) - 2.0 * zeta * wn * alpha_dot
        else:
            dalpha = ((alpha_cmd - alpha) / max(self.p.tau_alpha_s, 1e-3)).clamp(
                -self.p.alpha_rate_max_rps, self.p.alpha_rate_max_rps
            )
            dalpha_dot = torch.zeros_like(alpha_dot)

        dpw = (pw_cmd - pw) / max(self.p.tau_roll_s, 1e-3)
        pc = self.throttle_to_pc(throttle_cmd)
        dpa = (pc - pa) / max(self.p.tau_power_s, 1e-3)

        return torch.stack(
            (dn, de, dalt, dva, q_dot[..., 0], q_dot[..., 1], q_dot[..., 2], q_dot[..., 3], dalpha, dpw, dpa, dalpha_dot),
            dim=-1,
        )

    def step_rk4(self, x: torch.Tensor, u: torch.Tensor, dt: float = 0.02, substeps: int = 1) -> torch.Tensor:
        """배치 고정 스텝 RK4 적분 ([B, 12])."""
        h = dt / max(1, substeps)
        s = x.clone()
        for _ in range(max(1, substeps)):
            k1 = self.derivatives(s, u)
            k2 = self.derivatives(s + 0.5 * h * k1, u)
            k3 = self.derivatives(s + 0.5 * h * k2, u)
            k4 = self.derivatives(s + h * k3, u)
            s = s + (h / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
            s[..., ALT] = s[..., ALT].clamp(min=0.0)
            s[..., VA] = s[..., VA].clamp(min=5.0)
            s[..., QW : QZ + 1] = norm_quat_t(s[..., QW : QZ + 1])
            alpha_raw = s[..., ALPHA]
            alpha_clamped = alpha_raw.clamp(self.p.alpha_min_rad, self.p.alpha_max_rad)
            s[..., ALPHA] = alpha_clamped
            at_bound = (alpha_clamped <= self.p.alpha_min_rad) | (alpha_clamped >= self.p.alpha_max_rad)
            s[..., ALPHA_DOT] = torch.where(at_bound, torch.zeros_like(s[..., ALPHA_DOT]), s[..., ALPHA_DOT])
            s[..., PA] = s[..., PA].clamp(0.0, 100.0)
        return s

    def observables_batch(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        """배치 물리 관측량 (pos_ned, vel_ned, nose_ned, nz, mach, es, rho, a_sound, qbar)."""
        alt = x[..., ALT].clamp(min=0.0)
        va = x[..., VA].clamp(min=5.0)
        q = norm_quat_t(x[..., QW : QZ + 1])
        xw, yw, zw = quat_to_wind_axes_t(q)
        alpha = x[..., ALPHA]
        pa = x[..., PA]

        rho, a_sound = isa_atmosphere_t(alt)
        mach = va / a_sound
        qbar = 0.5 * rho * va * va
        cl, cd, _, _ = self.aero_coeffs(alpha, mach)
        stall_ratio = ((va - 35.0) / 40.0).clamp(0.0, 1.0)
        lift = qbar * self.p.wing_area_m2 * cl * (stall_ratio * stall_ratio)
        thrust = self.thrust_from_pa(alt, mach, pa)
        w_n = self.p.mass_kg * G_MPS2
        normal_force = (lift + thrust * torch.sin(alpha) * stall_ratio).clamp(
            self.p.nz_min * w_n, self.p.nz_max * w_n
        )
        nz = normal_force / w_n
        es = alt + (va * va) / (2.0 * G_MPS2)

        pos_ned = torch.stack((x[..., X_N], x[..., X_E], -alt), dim=-1)
        vel_ned = va.unsqueeze(-1) * xw
        nose_ned = torch.cos(alpha).unsqueeze(-1) * xw - torch.sin(alpha).unsqueeze(-1) * zw
        return {
            "pos_ned": pos_ned,
            "vel_ned": vel_ned,
            "nose_ned": nose_ned,
            "xw": xw,
            "yw": yw,
            "zw": zw,
            "nz": nz,
            "mach": mach,
            "es": es,
            "rho": rho,
            "a_sound": a_sound,
            "qbar": qbar,
            "cd": cd,
        }


def compute_wvr_geometry_t(
    pos_o: torch.Tensor,
    vel_o: torch.Tensor,
    nose_o: torch.Tensor,
    pos_t: torch.Tensor,
    vel_t: torch.Tensor,
    nose_t: torch.Tensor,
) -> dict[str, torch.Tensor]:
    """배치 WVR 기하 (range, los_unit, closing_speed, aa, ata, ata_tgt, hca)."""
    rel = pos_t - pos_o
    rng = torch.linalg.norm(rel, dim=-1).clamp(min=1e-6)
    los = rel / rng.unsqueeze(-1)

    vo_n = torch.linalg.norm(vel_o, dim=-1, keepdim=True).clamp(min=1e-6)
    vt_n = torch.linalg.norm(vel_t, dim=-1, keepdim=True).clamp(min=1e-6)
    vo_u = vel_o / vo_n
    vt_u = vel_t / vt_n
    no_u = nose_o / torch.linalg.norm(nose_o, dim=-1, keepdim=True).clamp(min=1e-6)
    nt_u = nose_t / torch.linalg.norm(nose_t, dim=-1, keepdim=True).clamp(min=1e-6)

    closing = -((vel_t - vel_o) * los).sum(dim=-1)
    aa = torch.acos((vt_u * los).sum(dim=-1).clamp(-1.0, 1.0))
    ata = torch.acos((no_u * los).sum(dim=-1).clamp(-1.0, 1.0))
    ata_tgt = torch.acos((nt_u * (-los)).sum(dim=-1).clamp(-1.0, 1.0))
    hca = torch.acos((vo_u * vt_u).sum(dim=-1).clamp(-1.0, 1.0))
    return {
        "range_m": rng,
        "los_unit": los,
        "closing_speed_mps": closing,
        "aa_rad": aa,
        "ata_rad": ata,
        "ata_tgt_rad": ata_tgt,
        "hca_rad": hca,
    }


def gnc_accel_to_u_t(
    dyn: TorchDof5Dynamics,
    x: torch.Tensor,
    acc_cmd_ned: torch.Tensor,
    v_cmd: torch.Tensor,
    rta_enabled: bool = True,
) -> torch.Tensor:
    """배치 3D 가속도 명령 + 속도 명령 -> 5-DoF 제어입력 [B, 3] (NDI + Hard Deck/저속 RTA)."""
    p = dyn.p
    alt = x[..., ALT].clamp(min=0.0)
    va = x[..., VA].clamp(min=25.0)
    chi, gamma, mu = wind_euler_t(x)
    alpha = x[..., ALPHA]
    pa = x[..., PA]

    rho, a_sound = isa_atmosphere_t(alt)
    mach = va / a_sound
    qbar = 0.5 * rho * va * va
    cl_m = dyn.cl_max(mach)
    w_n = p.mass_kg * G_MPS2
    nz_aero = (qbar * p.wing_area_m2 * cl_m / w_n).clamp(min=0.5)

    # BTT 변환: acc_cmd_ned -> (nz_c, mu_c)
    c_chi, s_chi = torch.cos(chi), torch.sin(chi)
    c_gam, s_gam = torch.cos(gamma), torch.sin(gamma)
    g_vec = torch.zeros_like(acc_cmd_ned)
    g_vec[..., 2] = -G_MPS2
    f_ned = acc_cmd_ned + g_vec
    y0 = torch.stack((-s_chi, c_chi, torch.zeros_like(chi)), dim=-1)
    z0 = torch.stack((s_gam * c_chi, s_gam * s_chi, c_gam), dim=-1)
    f_right = (f_ned * y0).sum(dim=-1)
    f_up = -(f_ned * z0).sum(dim=-1)
    mag = torch.hypot(f_right, f_up)
    small = mag < (0.25 * G_MPS2)
    mu_c = torch.where(small, torch.zeros_like(mu), torch.atan2(f_right, f_up))
    nz_c = torch.where(small, torch.ones_like(va), mag / G_MPS2)

    pw_direct_mask = torch.zeros_like(va, dtype=torch.bool)
    pw_direct = torch.zeros_like(va)
    th_direct_mask = torch.zeros_like(va, dtype=torch.bool)
    th_direct = torch.zeros_like(va)

    v_stall_1g = torch.sqrt(2.0 * w_n / (rho * p.wing_area_m2 * cl_m).clamp(min=1e-6))
    v_min_safe = torch.clamp(1.18 * v_stall_1g, min=p.min_speed_mps)

    if rta_enabled:
        low_energy = ((va < 115.0) & (gamma > math.radians(15.0))) | ((va < 95.0) & (gamma > 0.0))
        mu_c = torch.where(low_energy, torch.zeros_like(mu_c), mu_c)
        pw_le = (5.0 * wrap_pi_t(-mu)).clamp(-p.roll_rate_max_rps, p.roll_rate_max_rps)
        pw_direct = torch.where(low_energy, pw_le, pw_direct)
        pw_direct_mask = pw_direct_mask | low_energy
        nz_le = torch.where(gamma > math.radians(25.0), torch.full_like(nz_c, 0.25), torch.full_like(nz_c, 0.55))
        nz_c = torch.where(low_energy, nz_le, nz_c)
        th_direct = torch.where(low_energy, torch.full_like(th_direct, p.max_throttle), th_direct)
        th_direct_mask = th_direct_mask | low_energy

        low_spd = (~low_energy) & (va < torch.clamp(v_min_safe, min=105.0))
        nz_ls = torch.minimum(nz_c, (0.70 * nz_aero).clamp(0.8, 1.8))
        nz_c = torch.where(low_spd, nz_ls, nz_c)
        th_direct = torch.where(low_spd, torch.full_like(th_direct, p.max_throttle), th_direct)
        th_direct_mask = th_direct_mask | low_spd

        # Hard Deck Auto-GCAS RTA
        v_down = (-va * torch.sin(gamma)).clamp(min=0.0)
        n_pull = (0.85 * nz_aero).clamp(2.0, 7.0)
        h_stop = (v_down * v_down) / (2.0 * (n_pull - 1.0) * G_MPS2) + v_down * 1.8 + 165.0
        margin = alt - p.hard_deck_m
        deck_trig = ((margin < h_stop) & (gamma < 0.10)) | ((margin < 220.0) & (gamma < 0.18))
        mu_c = torch.where(deck_trig, torch.zeros_like(mu_c), mu_c)
        pw_hd = (6.0 * wrap_pi_t(-mu)).clamp(-p.roll_rate_max_rps, p.roll_rate_max_rps)
        pw_direct = torch.where(deck_trig, pw_hd, pw_direct)
        pw_direct_mask = pw_direct_mask | deck_trig
        nz_hd = torch.where(
            torch.abs(mu) < 0.95,
            torch.minimum(torch.full_like(nz_aero, 7.5), 0.90 * nz_aero),
            torch.full_like(nz_aero, 0.4),
        )
        nz_c = torch.where(deck_trig, nz_hd, nz_c)
        hd_th = deck_trig & ((va < 160.0) | (gamma < -0.25))
        th_direct = torch.where(hd_th, torch.full_like(th_direct, p.max_throttle), th_direct)
        th_direct_mask = th_direct_mask | hd_th

    # g-limiter & NDI alpha
    nz_upper = torch.minimum(torch.full_like(nz_aero, p.nz_max), 0.96 * nz_aero)
    nz_c = torch.maximum(torch.full_like(nz_c, p.nz_min), torch.minimum(nz_upper, nz_c))

    thrust_now = dyn.thrust_from_pa(alt, mach, pa)
    lift_req = nz_c * w_n - thrust_now * torch.sin(alpha)
    q_s = (qbar * p.wing_area_m2).clamp(min=1.0)
    cl_req = lift_req / q_s
    _, cd_now, cl0, cla = dyn.aero_coeffs(alpha, mach)
    ratio = (cl_req / cl_m.clamp(min=1e-6)).clamp(-0.97, 0.97)
    cl_lin_req = cl_m * torch.atanh(ratio)
    alpha_cmd = ((cl_lin_req - cl0) / cla.clamp(min=1e-6)).clamp(p.alpha_min_rad, p.alpha_max_rad)

    # 롤 루프
    e_mu = wrap_pi_t(mu_c - mu)
    pw_loop = (4.2 * e_mu).clamp(-p.roll_rate_max_rps, p.roll_rate_max_rps)
    pw_cmd = torch.where(pw_direct_mask, pw_direct, pw_loop)

    # 속도 P + 항력 보상 추력 NDI
    v_target = torch.maximum(
        v_min_safe,
        torch.minimum(torch.full_like(v_cmd, p.max_speed_mps * 0.95), v_cmd),
    )
    e_v = v_target - va
    drag_now = q_s * cd_now
    t_req = (drag_now + w_n * torch.sin(gamma) + p.mass_kg * (0.55 * e_v)) / torch.cos(alpha).clamp(min=0.25)
    th_loop = dyn.invert_thrust(alt, mach, t_req)
    throttle_cmd = torch.where(th_direct_mask, th_direct, th_loop).clamp(0.0, p.max_throttle)

    return torch.stack((alpha_cmd, pw_cmd, throttle_cmd), dim=-1)


def decode_tactical_action_t(
    dyn: TorchDof5Dynamics,
    own_x: torch.Tensor,
    tgt_x: torch.Tensor,
    own_obs: dict[str, torch.Tensor],
    tgt_obs: dict[str, torch.Tensor],
    action: torch.Tensor,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """배치 계층 전술 행동 [B, 4] -> (acc_cmd_ned [B, 3], v_cmd [B], fire [B])."""
    a = action.clamp(-1.0, 1.0)
    geom = compute_wvr_geometry_t(
        own_obs["pos_ned"], own_obs["vel_ned"], own_obs["nose_ned"],
        tgt_obs["pos_ned"], tgt_obs["vel_ned"], tgt_obs["nose_ned"],
    )
    los = geom["los_unit"]
    los_az = torch.atan2(los[..., 1], los[..., 0])
    los_el = torch.atan2(-los[..., 2], torch.hypot(los[..., 0], los[..., 1]).clamp(min=1e-6))

    d_az = (0.12 * a[..., 0] + 0.88 * (a[..., 0] ** 3)) * (75.0 * DEG2RAD)
    d_el = (0.12 * a[..., 1] + 0.88 * (a[..., 1] ** 3)) * (40.0 * DEG2RAD)
    des_az = los_az + d_az
    des_el = (los_el + d_el).clamp(-1.25, 1.25)
    des_dir = torch.stack(
        (torch.cos(des_el) * torch.cos(des_az), torch.cos(des_el) * torch.sin(des_az), -torch.sin(des_el)),
        dim=-1,
    )

    va = own_x[..., VA].clamp(min=35.0)
    v_u = own_obs["vel_ned"] / torch.linalg.norm(own_obs["vel_ned"], dim=-1, keepdim=True).clamp(min=1e-6)
    use_nose = (geom["range_m"] < 1300.0) & (torch.abs(a[..., 0]) < 0.45) & (torch.abs(a[..., 1]) < 0.45)
    ref_u = torch.where(use_nose.unsqueeze(-1), own_obs["nose_ned"], v_u)

    dot_rd = (des_dir * ref_u).sum(dim=-1, keepdim=True)
    perp = des_dir - dot_rd * ref_u
    p_norm = torch.linalg.norm(perp, dim=-1, keepdim=True)
    chi, _, _ = wind_euler_t(own_x)
    fallback_dir = torch.stack((-torch.sin(chi), torch.cos(chi), torch.zeros_like(chi)), dim=-1)
    dir_u = torch.where(p_norm > 1e-6, perp / p_norm.clamp(min=1e-6), fallback_dir)

    ang_err = torch.acos(dot_rd.squeeze(-1).clamp(-1.0, 1.0))
    g_scale = 0.35 + 0.65 * 0.5 * (a[..., 2] + 1.0)
    a_max = g_scale * dyn.p.nz_max * G_MPS2
    denom = (geom["range_m"] / va).clamp(0.30, 2.2)
    a_mag = torch.minimum(a_max, 4.2 * va * ang_err.clamp(max=1.2) / denom)

    rel_vec = tgt_obs["pos_ned"] - own_obs["pos_ned"]
    v_rel = tgt_obs["vel_ned"] - own_obs["vel_ned"]
    omega_los = torch.cross(rel_vec, v_rel, dim=-1) / (geom["range_m"] ** 2).clamp(min=100.0).unsqueeze(-1)
    a_pn = 2.0 * torch.cross(omega_los, own_obs["vel_ned"], dim=-1)

    acc_cmd = dir_u * a_mag.unsqueeze(-1) + 0.30 * a_pn
    acc_cmd = acc_cmd - (acc_cmd * v_u).sum(dim=-1, keepdim=True) * v_u
    v_cmd = 150.0 + 160.0 * 0.5 * (a[..., 3] + 1.0)
    fire = (geom["range_m"] >= 152.4) & (geom["range_m"] <= 950.0) & (geom["ata_rad"] <= 4.5 * DEG2RAD)
    return acc_cmd, v_cmd, fire


def extract_bfm_obs_t(
    own_x: torch.Tensor,
    tgt_x: torch.Tensor,
    own_obs: dict[str, torch.Tensor],
    tgt_obs: dict[str, torch.Tensor],
    own_health: torch.Tensor,
    tgt_health: torch.Tensor,
    own_ammo: torch.Tensor,
    ammo_cap: float = 511.0,
) -> torch.Tensor:
    """배치 18D BFM 관측 벡터 ([B, 18], ``rl_policy.extract_bfm_obs`` 정합)."""
    geom = compute_wvr_geometry_t(
        own_obs["pos_ned"], own_obs["vel_ned"], own_obs["nose_ned"],
        tgt_obs["pos_ned"], tgt_obs["vel_ned"], tgt_obs["nose_ned"],
    )
    chi, gamma, mu = wind_euler_t(own_x)
    c_chi, s_chi = torch.cos(chi), torch.sin(chi)
    c_gam, s_gam = torch.cos(gamma), torch.sin(gamma)
    x0 = torch.stack((c_gam * c_chi, c_gam * s_chi, -s_gam), dim=-1)
    y0 = torch.stack((-s_chi, c_chi, torch.zeros_like(chi)), dim=-1)
    z0 = torch.stack((s_gam * c_chi, s_gam * s_chi, c_gam), dim=-1)

    lx = (geom["los_unit"] * x0).sum(dim=-1)
    ly = (geom["los_unit"] * y0).sum(dim=-1)
    lz = -(geom["los_unit"] * z0).sum(dim=-1)
    rel_az = torch.atan2(ly, lx)
    rel_el = torch.atan2(lz, torch.hypot(lx, ly).clamp(min=1e-6))

    return torch.stack(
        (
            own_x[..., ALT] / 10000.0,
            own_x[..., VA] / 350.0,
            gamma / (0.5 * math.pi),
            mu / math.pi,
            own_obs["nz"] / 9.0,
            own_obs["mach"] / 2.0,
            rel_az / math.pi,
            rel_el / (0.5 * math.pi),
            geom["range_m"] / 5000.0,
            geom["closing_speed_mps"] / 400.0,
            geom["aa_rad"] / math.pi,
            geom["ata_rad"] / math.pi,
            geom["ata_tgt_rad"] / math.pi,
            geom["hca_rad"] / math.pi,
            (tgt_x[..., ALT] - own_x[..., ALT]) / 3000.0,
            (own_obs["es"] - tgt_obs["es"]) / 5000.0,
            own_health - tgt_health,
            own_ammo / max(1.0, ammo_cap),
        ),
        dim=-1,
    )


class VecWvrBfmEnvGpu:
    """PyTorch GPU 배치 벡터화 1:1 5-DoF WVR 환경 (FastSAC / FlashSAC / FastTD3용).

    광역 Domain Randomization (1~20 km 확장):
    - 거리 1~20 km (기본), 속도 160~320 m/s, 고도 1,500~6,500 m, 방위 0~360 deg, 롤/피치 ±30 deg
    - 정책 입력 전용 가우시안 항법 잡음 (pos <= 12 m, vel <= 1.2 m/s)
    """

    obs_dim: int = 18
    act_dim: int = 4

    def __init__(
        self,
        num_envs: int = 512,
        blue_params: F16Params | None = None,
        red_params: F16Params | None = None,
        wez_cfg: GunWezConfig | None = None,
        dt: float = 0.02,
        action_repeat: int = 5,
        max_time_s: float = 160.0,
        wide_dr: bool = True,
        dr_dist_min_m: float = 1000.0,
        dr_dist_max_m: float = 20000.0,
        obs_pos_sigma_max_m: float = 12.0,
        obs_vel_sigma_max_mps: float = 1.2,
        device: torch.device | str = "cuda",
        seed: int = 20261231,
    ) -> None:
        self.num_envs = int(num_envs)
        self.device = torch.device(device if (str(device) == "cpu" or torch.cuda.is_available()) else "cpu")
        self.blue_dyn = TorchDof5Dynamics(blue_params or F16Params.jang_2012(), device=self.device)
        self.red_dyn = TorchDof5Dynamics(red_params or F16Params.red_degraded(), device=self.device)
        self.wez_cfg = wez_cfg or GunWezConfig.jang_2012()
        self.dt = float(dt)
        self.action_repeat = max(1, int(action_repeat))
        self.max_time_s = float(max_time_s)
        self.max_steps = int(round(max_time_s / (self.dt * self.action_repeat)))
        self.wide_dr = bool(wide_dr)
        self.dr_dist_min_m = float(dr_dist_min_m)
        self.dr_dist_max_m = float(dr_dist_max_m)
        self.obs_pos_sigma_max_m = float(obs_pos_sigma_max_m)
        self.obs_vel_sigma_max_mps = float(obs_vel_sigma_max_mps)

        self.gen = torch.Generator(device=self.device)
        self.gen.manual_seed(seed)

        self.blue_x = torch.zeros((self.num_envs, STATE_SIZE), device=self.device)
        self.red_x = torch.zeros((self.num_envs, STATE_SIZE), device=self.device)
        self.blue_health = torch.ones(self.num_envs, device=self.device)
        self.red_health = torch.ones(self.num_envs, device=self.device)
        self.blue_ammo = torch.full((self.num_envs,), float(self.wez_cfg.ammo_capacity), device=self.device)
        self.red_ammo = torch.full((self.num_envs,), float(self.wez_cfg.ammo_capacity), device=self.device)
        self.step_count = torch.zeros(self.num_envs, dtype=torch.int64, device=self.device)
        self.blue_wez_time = torch.zeros(self.num_envs, device=self.device)
        self.ep_pos_sigma = torch.zeros(self.num_envs, device=self.device)
        self.ep_vel_sigma = torch.zeros(self.num_envs, device=self.device)

        # 사전 할당 버퍼 (50 Hz 스텝당 불필요한 할당 제거)
        self._all_idx = torch.arange(self.num_envs, device=self.device)
        self._red_act = torch.zeros((self.num_envs, 4), device=self.device)
        self._red_act[:, 2] = 0.7
        self._red_act[:, 3] = 0.4
        self._zero_n = torch.zeros(self.num_envs, device=self.device)

    def _rand_u(self, n: int, lo: float, hi: float) -> torch.Tensor:
        return lo + (hi - lo) * torch.rand(n, device=self.device, generator=self.gen)

    def _reset_indices(self, idx: torch.Tensor) -> None:
        n = int(idx.numel())
        if n == 0:
            return
        if self.wide_dr:
            dist = self._rand_u(n, self.dr_dist_min_m, self.dr_dist_max_m)
            bearing = self._rand_u(n, 0.0, 2.0 * math.pi)
            b_alt = self._rand_u(n, 1500.0, 6500.0)
            r_alt = self._rand_u(n, 1500.0, 6500.0)
            b_va = self._rand_u(n, 160.0, 320.0)
            r_va = self._rand_u(n, 160.0, 320.0)
            b_chi = self._rand_u(n, 0.0, 2.0 * math.pi)
            r_chi = self._rand_u(n, 0.0, 2.0 * math.pi)
            att = 30.0 * DEG2RAD
            b_gam = self._rand_u(n, -att, att)
            b_mu = self._rand_u(n, -att, att)
            r_gam = self._rand_u(n, -att, att)
            r_mu = self._rand_u(n, -att, att)
        else:
            dist = self._rand_u(n, 1200.0, 3600.0)
            bearing = self._rand_u(n, -0.5, 0.5)
            b_alt = self._rand_u(n, 2600.0, 3600.0)
            r_alt = self._rand_u(n, 2600.0, 3600.0)
            b_va = self._rand_u(n, 190.0, 255.0)
            r_va = self._rand_u(n, 190.0, 255.0)
            b_chi = self._rand_u(n, -0.35, 0.35)
            r_chi = self._rand_u(n, 0.0, 2.0 * math.pi)
            b_gam = torch.zeros(n, device=self.device)
            b_mu = torch.zeros(n, device=self.device)
            r_gam = torch.zeros(n, device=self.device)
            r_mu = torch.zeros(n, device=self.device)

        bx = torch.zeros((n, STATE_SIZE), device=self.device)
        bx[:, ALT] = b_alt
        bx[:, VA] = b_va
        bx[:, QW : QZ + 1] = euler_to_quat_t(b_chi, b_gam, b_mu)
        bx[:, ALPHA] = 0.04
        bx[:, PA] = 45.0

        rx = torch.zeros((n, STATE_SIZE), device=self.device)
        rx[:, X_N] = dist * torch.cos(bearing)
        rx[:, X_E] = dist * torch.sin(bearing)
        rx[:, ALT] = r_alt
        rx[:, VA] = r_va
        rx[:, QW : QZ + 1] = euler_to_quat_t(r_chi, r_gam, r_mu)
        rx[:, ALPHA] = 0.04
        rx[:, PA] = 45.0

        self.blue_x[idx] = bx
        self.red_x[idx] = rx
        self.blue_health[idx] = 1.0
        self.red_health[idx] = 1.0
        self.blue_ammo[idx] = float(self.wez_cfg.ammo_capacity)
        self.red_ammo[idx] = float(self.wez_cfg.ammo_capacity)
        self.step_count[idx] = 0
        self.blue_wez_time[idx] = 0.0
        self.ep_pos_sigma[idx] = self._rand_u(n, 0.0, self.obs_pos_sigma_max_m)
        self.ep_vel_sigma[idx] = self._rand_u(n, 0.0, self.obs_vel_sigma_max_mps)

    def _noisy_obs(self) -> torch.Tensor:
        bx = self.blue_x.clone()
        rx = self.red_x.clone()
        if self.obs_pos_sigma_max_m > 0.0:
            ps = self.ep_pos_sigma
            bx[:, X_N] += torch.randn(self.num_envs, device=self.device, generator=self.gen) * ps
            bx[:, X_E] += torch.randn(self.num_envs, device=self.device, generator=self.gen) * ps
            bx[:, ALT] = (bx[:, ALT] + torch.randn(self.num_envs, device=self.device, generator=self.gen) * ps).clamp(min=100.0)
            rx[:, X_N] += torch.randn(self.num_envs, device=self.device, generator=self.gen) * ps
            rx[:, X_E] += torch.randn(self.num_envs, device=self.device, generator=self.gen) * ps
            rx[:, ALT] = (rx[:, ALT] + torch.randn(self.num_envs, device=self.device, generator=self.gen) * ps).clamp(min=100.0)
        if self.obs_vel_sigma_max_mps > 0.0:
            vs = self.ep_vel_sigma
            bx[:, VA] = (bx[:, VA] + torch.randn(self.num_envs, device=self.device, generator=self.gen) * vs).clamp(min=50.0)
            rx[:, VA] = (rx[:, VA] + torch.randn(self.num_envs, device=self.device, generator=self.gen) * vs).clamp(min=50.0)
        b_obs = self.blue_dyn.observables_batch(bx)
        r_obs = self.red_dyn.observables_batch(rx)
        return extract_bfm_obs_t(
            bx, rx, b_obs, r_obs, self.blue_health, self.red_health, self.blue_ammo, float(self.wez_cfg.ammo_capacity)
        )

    def reset(self) -> torch.Tensor:
        self._reset_indices(self._all_idx)
        return self._noisy_obs()

    @torch.no_grad()
    def step(
        self, action: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, dict[str, torch.Tensor]]:
        """배치 1 스텝 (내부 ``action_repeat``회 50 Hz RK4 진행 + 자동 리셋, 관측 캐싱 가속)."""
        total_reward = torch.zeros(self.num_envs, device=self.device)
        zeros_n = self._zero_n

        r_min = self.wez_cfg.r_min_m
        r_max = self.wez_cfg.r_max_m
        cone_rad = self.wez_cfg.cone_half_angle_deg * DEG2RAD
        dmg_rate = self.wez_cfg.max_damage_rate_per_s
        ammo_rate = self.wez_cfg.rate_of_fire_rps
        red_act = self._red_act

        # 서브스텝 간 observables_batch 캐싱 (호출 10회 -> 6회로 40% 절감)
        b_obs = self.blue_dyn.observables_batch(self.blue_x)
        r_obs = self.red_dyn.observables_batch(self.red_x)

        for _ in range(self.action_repeat):
            b_acc, b_vc, b_fire = decode_tactical_action_t(self.blue_dyn, self.blue_x, self.red_x, b_obs, r_obs, action)
            r_acc, r_vc, r_fire = decode_tactical_action_t(self.red_dyn, self.red_x, self.blue_x, r_obs, b_obs, red_act)

            u_b = gnc_accel_to_u_t(self.blue_dyn, self.blue_x, b_acc, b_vc, rta_enabled=True)
            u_r = gnc_accel_to_u_t(self.red_dyn, self.red_x, r_acc, r_vc, rta_enabled=True)

            self.blue_x = self.blue_dyn.step_rk4(self.blue_x, u_b, self.dt)
            self.red_x = self.red_dyn.step_rk4(self.red_x, u_r, self.dt)

            b_obs = self.blue_dyn.observables_batch(self.blue_x)
            r_obs = self.red_dyn.observables_batch(self.red_x)
            geom = compute_wvr_geometry_t(
                b_obs["pos_ned"], b_obs["vel_ned"], b_obs["nose_ned"],
                r_obs["pos_ned"], r_obs["vel_ned"], r_obs["nose_ned"],
            )

            # 기총 WEZ 피해 판정
            in_rng = (geom["range_m"] >= r_min) & (geom["range_m"] <= r_max)
            rng_fac = ((r_max - geom["range_m"]) / max(r_max - r_min, 1.0)).clamp(0.0, 1.0)
            b_in_wez = in_rng & (geom["ata_rad"] <= cone_rad) & (self.blue_ammo > 0.0)
            r_in_wez = in_rng & (geom["ata_tgt_rad"] <= cone_rad) & (self.red_ammo > 0.0)
            b_dmg = torch.where(b_in_wez & b_fire, dmg_rate * rng_fac * self.dt, zeros_n)
            r_dmg = torch.where(r_in_wez & r_fire, dmg_rate * rng_fac * self.dt, zeros_n)

            self.blue_ammo = (self.blue_ammo - torch.where(b_fire, ammo_rate * self.dt, zeros_n)).clamp(min=0.0)
            self.red_ammo = (self.red_ammo - torch.where(r_fire, ammo_rate * self.dt, zeros_n)).clamp(min=0.0)
            self.red_health = (self.red_health - b_dmg).clamp(min=0.0)
            self.blue_health = (self.blue_health - r_dmg).clamp(min=0.0)
            self.blue_wez_time += torch.where(b_in_wez, self.dt, zeros_n)

            # 보상: 피해 + 각도/장거리 접근 셰이핑 + WEZ
            orient = 0.015 * ((1.0 - geom["ata_rad"] / math.pi) - (1.0 - geom["ata_tgt_rad"] / math.pi))
            far_close = torch.where(
                geom["range_m"] > 2200.0,
                0.008 * (geom["closing_speed_mps"] / 300.0).clamp(-1.0, 1.5),
                zeros_n,
            )
            wez_bonus = torch.where(b_in_wez, 0.25, zeros_n)
            total_reward += 15.0 * b_dmg - 15.0 * r_dmg + orient + far_close + wez_bonus

        self.step_count += 1
        b_deck = self.blue_x[:, ALT] < self.blue_dyn.p.hard_deck_m
        r_deck = self.red_x[:, ALT] < self.red_dyn.p.hard_deck_m
        b_stall = self.blue_x[:, VA] < self.blue_dyn.p.min_speed_mps
        r_stall = self.red_x[:, VA] < self.red_dyn.p.min_speed_mps
        r_dead = self.red_health <= 0.0
        b_dead = self.blue_health <= 0.0
        timeout = self.step_count >= self.max_steps

        b_crash = b_deck | b_stall
        r_crash = r_deck | r_stall
        term = b_crash | r_crash | r_dead | b_dead
        done = term | timeout

        won = (r_dead & ~b_dead & ~b_crash) | (r_crash & ~b_crash)
        lost = b_crash | (b_dead & ~r_dead)
        total_reward += torch.where(b_crash, -80.0, zeros_n)
        total_reward += torch.where(won, 30.0, zeros_n)
        total_reward += torch.where(b_dead & ~b_crash, -25.0, zeros_n)

        info = {
            "won": won,
            "lost": lost,
            "done": done,
            "blue_stall": b_stall,
            "blue_deck": b_deck,
            "blue_wez_time": self.blue_wez_time.clone(),
            "nan_any": torch.isnan(self.blue_x).any() | torch.isnan(self.red_x).any(),
        }

        done_idx = torch.nonzero(done, as_tuple=False).squeeze(-1)
        if done_idx.numel() > 0:
            self._reset_indices(done_idx)

        return self._noisy_obs(), total_reward, done.to(torch.float32), info

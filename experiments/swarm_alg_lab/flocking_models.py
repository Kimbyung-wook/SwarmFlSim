"""군집 Flocking 모델 4종 (Reynolds, Olfati-Saber α-lattice, Cucker-Smale/ACS, ADD 마할라노비스 변형).

근거 문헌:
  - Olfati-Saber α-lattice Flocking:
    Olfati-Saber, R. (2006).
    "Flocking for Multi-Agent Dynamic Systems: Algorithms and Theory."
    IEEE Transactions on Automatic Control, 51(3), 401-420.
    DOI: 10.1109/TAC.2005.864190
  - Cucker-Smale Flocking:
    Cucker, F., & Smale, S. (2007).
    "Emergent Behavior in Flocks."
    IEEE Transactions on Automatic Control, 52(5), 852-862.
    DOI: 10.1109/TAC.2007.895842
  - ADD 마할라노비스 거리 기반 증강 쿠커-스메일(Mahalanobis Cucker-Smale):
    정재휘 (Jung, J.-H., 2020, ADD).
    "쿠커-스메일 모델을 이용한 군집 비행체 편대 제어 및 충돌 회피."
    한국항공우주학회지(JKSAS), 48(8), 573-580.
    DOI: 10.5139/JKSAS.2020.48.8.573
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np

from .sim_env import FixedWingParams, SwarmState


def _clamp_vel_batch(v_cmd: np.ndarray, params: FixedWingParams, fallback_vel: np.ndarray) -> np.ndarray:
    vh = np.hypot(v_cmd[:, 0], v_cmd[:, 1])
    fb_h = np.hypot(fallback_vel[:, 0], fallback_vel[:, 1])
    fb_dir = np.where(
        fb_h[:, None] > 1e-6,
        fallback_vel[:, :2] / np.maximum(fb_h[:, None], 1e-6),
        np.array([[1.0, 0.0]]),
    )
    dir_xy = np.where(vh[:, None] > 1e-6, v_cmd[:, :2] / np.maximum(vh[:, None], 1e-6), fb_dir)
    speed_xy = np.clip(vh, params.v_min, params.v_max)
    vz = np.clip(v_cmd[:, 2], -params.vz_max, params.vz_max)
    return np.column_stack((dir_xy[:, 0] * speed_xy, dir_xy[:, 1] * speed_xy, vz))


# ---------------------------------------------------------------------------
# 1. Reynolds Flocking (분리 · 정렬 · 응집 + 기준 유도)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ReynoldsParams:
    r_sep: float = 55.0
    w_sep: float = 1.6
    w_align: float = 1.8
    w_coh: float = 0.045
    w_nav: float = 0.9


def reynolds_flocking_cmd(
    state: SwarmState,
    adj: np.ndarray,
    params: FixedWingParams,
    *,
    v_ref: np.ndarray | None = None,
    p_ref: np.ndarray | None = None,
    rp: ReynoldsParams = ReynoldsParams(),
) -> np.ndarray:
    """Reynolds 3규칙(분리·정렬·응집) 공칭 속도 명령 (N, 3)."""
    n = state.n
    pos = state.pos
    vel = state.vel
    out = np.zeros((n, 3), dtype=np.float64)

    for i in range(n):
        nbrs = np.flatnonzero(adj[i])
        u = np.zeros(3, dtype=np.float64)
        if nbrs.size > 0:
            diff = pos[i][None, :] - pos[nbrs]  # 이웃 -> 나
            dists = np.linalg.norm(diff, axis=1)
            # 분리
            close = (dists < rp.r_sep) & (dists > 1e-6)
            if np.any(close):
                sep_vecs = diff[close] / (dists[close, None] ** 2)
                u += rp.w_sep * rp.r_sep * np.mean(sep_vecs, axis=0) * params.v_nom
            # 정렬
            u += rp.w_align * (np.mean(vel[nbrs], axis=0) - vel[i])
            # 응집
            u += rp.w_coh * (np.mean(pos[nbrs], axis=0) - pos[i])
        if v_ref is not None:
            vr = v_ref[i] if v_ref.ndim == 2 else v_ref
            u += rp.w_nav * (vr - vel[i])
        if p_ref is not None:
            pr = p_ref[i] if p_ref.ndim == 2 else p_ref
            u += 0.025 * (pr - pos[i])
        out[i] = vel[i] + u
    return _clamp_vel_batch(out, params, vel)


# ---------------------------------------------------------------------------
# 2. Olfati-Saber α-lattice Flocking (Olfati-Saber 2006, IEEE TAC)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OlfatiSaberParams:
    d: float = 65.0             # 목표 격자 간격 d [m]
    r_factor: float = 2.4       # 상호작용 반경 r = r_factor * d [m]
    epsilon: float = 0.1        # sigma-norm 완화 계수
    h_bump: float = 0.2         # 범프 함수 rho_h 전환 지점
    a: float = 5.0              # phi(z) 파라미터 a
    b: float = 5.0              # phi(z) 파라미터 b
    c1_alpha: float = 1.4       # 격자 잠재력 이득
    c2_alpha: float = 1.8       # 속도 합의 이득
    c1_gamma: float = 0.03      # gamma-agent 위치 유도 이득
    c2_gamma: float = 0.85      # gamma-agent 속도 유도 이득


def _sigma_norm(z: np.ndarray, eps: float) -> np.ndarray:
    """||z||_sigma = (1/eps) * (sqrt(1 + eps * ||z||^2) - 1)."""
    return (np.sqrt(1.0 + eps * np.sum(z * z, axis=-1)) - 1.0) / eps


def _sigma_grad(z: np.ndarray, eps: float) -> np.ndarray:
    """grad(||z||_sigma) = z / sqrt(1 + eps * ||z||^2)."""
    return z / np.sqrt(1.0 + eps * np.sum(z * z, axis=-1, keepdims=True))


def _bump_rho(z: np.ndarray, h: float) -> np.ndarray:
    """Olfati-Saber (2006) Eq. (10) 매끄러운 범프 함수 rho_h(z) in [0, 1]."""
    out = np.zeros_like(z, dtype=np.float64)
    in_flat = (z >= 0.0) & (z < h)
    in_trans = (z >= h) & (z <= 1.0)
    out[in_flat] = 1.0
    out[in_trans] = 0.5 * (1.0 + np.cos(math.pi * (z[in_trans] - h) / (1.0 - h)))
    return out


def _phi_alpha(z: np.ndarray, d_alpha: float, r_alpha: float, op: OlfatiSaberParams) -> np.ndarray:
    """Olfati-Saber (2006) Eq. (15) 쌍대 작용 함수 phi_alpha(z)."""
    c = abs(op.a - op.b) / math.sqrt(4.0 * op.a * op.b)
    s = z - d_alpha + c
    phi = 0.5 * ((op.a + op.b) * (s / np.sqrt(1.0 + s * s)) + (op.a - op.b))
    return _bump_rho(z / max(r_alpha, 1e-9), op.h_bump) * phi


def olfati_saber_cmd(
    state: SwarmState,
    adj: np.ndarray,
    params: FixedWingParams,
    *,
    q_ref: np.ndarray | None = None,
    v_ref: np.ndarray | None = None,
    op: OlfatiSaberParams = OlfatiSaberParams(),
    gain_dt: float = 0.35,
) -> np.ndarray:
    """Olfati-Saber (2006) α-lattice Flocking (Algorithm 2: f_alpha + f_gamma) 속도 명령 (N, 3)."""
    n = state.n
    pos = state.pos
    vel = state.vel
    r_int = op.r_factor * op.d
    d_alpha = float(_sigma_norm(np.array([op.d, 0.0, 0.0]), op.epsilon))
    r_alpha = float(_sigma_norm(np.array([r_int, 0.0, 0.0]), op.epsilon))

    acc = np.zeros((n, 3), dtype=np.float64)
    for i in range(n):
        nbrs = np.flatnonzero(adj[i])
        if nbrs.size > 0:
            q_ji = pos[nbrs] - pos[i][None, :]  # i -> j
            sig_dist = _sigma_norm(q_ji, op.epsilon)
            # 상호작용 반경 내 이웃만 기여
            phi_val = _phi_alpha(sig_dist, d_alpha, r_alpha, op)
            n_ij = _sigma_grad(q_ji, op.epsilon)
            a_ij = _bump_rho(sig_dist / max(r_alpha, 1e-9), op.h_bump)

            # 이웃 수에 무관한 스케일 불변성: 합의·인력은 평균, 근거리 척력은 유지
            inv_deg = 1.0 / max(nbrs.size, 1)
            f_grad = np.sum(phi_val[:, None] * n_ij, axis=0) * inv_deg
            f_cons = np.sum(a_ij[:, None] * (vel[nbrs] - vel[i][None, :]), axis=0) * inv_deg
            acc[i] += op.c1_alpha * f_grad + op.c2_alpha * f_cons

        # gamma-agent 항법 피드백
        if q_ref is not None:
            qr = q_ref[i] if q_ref.ndim == 2 else q_ref
            acc[i] += -op.c1_gamma * (pos[i] - qr)
        if v_ref is not None:
            vr = v_ref[i] if v_ref.ndim == 2 else v_ref
            acc[i] += -op.c2_gamma * (vel[i] - vr)

    v_cmd = vel + gain_dt * acc
    return _clamp_vel_batch(v_cmd, params, vel)


# ---------------------------------------------------------------------------
# 3. Cucker-Smale / Augmented C-S + ADD 마할라노비스 변형 (Jung 2020, ADD)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CuckerSmaleParams:
    H: float = 2.4              # 통신 가중치 진폭 H
    sigma: float = 120.0        # 특성 거리 sigma [m]
    beta: float = 0.35          # 감쇠 지수 beta (beta <= 0.5이면 무조건 Flocking)
    augmented: bool = True      # True면 목표 간격 d0 응집/이격 항 포함 (ACS)
    d0: float = 60.0            # 증강 C-S 목표 편대 간격 [m]
    k_pos: float = 0.08         # 증강 위치 응집/이격 이득
    mahalanobis: bool = False   # True면 정재휘(2020, ADD) 마할라노비스 비등방 거리 적용
    maha_scale_lon: float = 1.6  # 기체 진행 방향(종방향) 안전 타원체 스케일
    maha_scale_lat: float = 1.0  # 횡방향 안전 타원체 스케일
    maha_scale_z: float = 0.7    # 수직 방향 스케일
    k_nav: float = 0.85         # 기준 속도/유도 추종 이득


def _mahalanobis_distance_sq(
    dp: np.ndarray,
    heading_i: float,
    scale_lon: float,
    scale_lat: float,
    scale_z: float,
) -> np.ndarray:
    """기체 i의 진행 방향(heading_i) 좌표계로 회전한 마할라노비스 거리 제곱 (정재휘 2020, ADD).

    종방향(앞뒤)은 고정익 선회·추월 여유를 반영해 scale_lon만큼 비등방 스케일링한다.
    """
    c = math.cos(heading_i)
    s = math.sin(heading_i)
    dx_b = c * dp[:, 0] + s * dp[:, 1]
    dy_b = -s * dp[:, 0] + c * dp[:, 1]
    dz_b = dp[:, 2]
    # M = diag(1/s_lon^2, 1/s_lat^2, 1/s_z^2): 종방향을 길게 볼수록 같은 물리 거리에서 더 강하게 반응
    # 안전 타원체 반경이 종방향으로 길어지도록 d_M = sqrt((dx/s_lon)^2 + (dy/s_lat)^2 + (dz/s_z)^2)
    return (dx_b / scale_lon) ** 2 + (dy_b / scale_lat) ** 2 + (dz_b / scale_z) ** 2


def cucker_smale_cmd(
    state: SwarmState,
    adj: np.ndarray,
    params: FixedWingParams,
    *,
    v_ref: np.ndarray | None = None,
    cs: CuckerSmaleParams = CuckerSmaleParams(),
    gain_dt: float = 0.35,
) -> np.ndarray:
    """Cucker-Smale (2007) / 증강형 C-S / ADD 마할라노비스 변형(2020) 속도 명령 (N, 3)."""
    n = state.n
    pos = state.pos
    vel = state.vel
    acc = np.zeros((n, 3), dtype=np.float64)

    for i in range(n):
        nbrs = np.flatnonzero(adj[i])
        if nbrs.size > 0:
            dp = pos[nbrs] - pos[i][None, :]  # i -> j
            if cs.mahalanobis:
                r2 = _mahalanobis_distance_sq(
                    dp,
                    float(state.heading[i]),
                    cs.maha_scale_lon,
                    cs.maha_scale_lat,
                    cs.maha_scale_z,
                )
            else:
                r2 = np.sum(dp * dp, axis=1)

            # 통신 가중치 psi(r) = H / (1 + r^2 / sigma^2)^beta
            psi = cs.H / np.power(1.0 + r2 / (cs.sigma * cs.sigma), cs.beta)
            # 속도 합의 항
            acc[i] += np.mean(psi[:, None] * (vel[nbrs] - vel[i][None, :]), axis=0)

            # 증강형 C-S: 목표 간격 d0 응집/이격 탄성 항
            if cs.augmented:
                r_metric = np.sqrt(np.maximum(r2, 1e-12))
                r_euclid = np.linalg.norm(dp, axis=1)
                dir_ij = dp / np.maximum(r_euclid[:, None], 1e-9)
                # r_metric > d0 이면 인력(+dir_ij), r_metric < d0 이면 척력(-dir_ij)
                spring = cs.k_pos * np.clip(r_metric - cs.d0, -cs.d0, 2.5 * cs.d0)
                acc[i] += np.mean((psi * spring)[:, None] * dir_ij, axis=0)

        if v_ref is not None:
            vr = v_ref[i] if v_ref.ndim == 2 else v_ref
            acc[i] += cs.k_nav * (vr - vel[i])

    v_cmd = vel + gain_dt * acc
    return _clamp_vel_batch(v_cmd, params, vel)

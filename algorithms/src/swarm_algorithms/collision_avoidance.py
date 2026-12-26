"""공용 고정익 충돌 회피 부품 3종: ORCA / 3D APF+접선 / CBF 안전 필터 QP (IMP-AGT-085).

근거 문헌:
  - CA-1 (ORCA / RVO2):
    van den Berg, J., Guy, S. J., Lin, M., & Manocha, D. (2011).
    "Reciprocal n-Body Collision Avoidance."
    Robotics Research (ISRR 2009), Springer Tracts in Advanced Robotics, 70, 3-19.
    DOI: 10.1007/978-3-642-19457-3_1
  - CA-2 (3D APF + 접선/컬 교착 해소):
    Khatib, O. (1986).
    "Real-Time Obstacle Avoidance for Manipulators and Mobile Robots."
    The International Journal of Robotics Research, 5(1), 90-98.
    DOI: 10.1177/027836498600500106
  - CA-3 (CBF 안전 필터 QP — 순수 NumPy Dykstra 투영, Eq. 10 제동·선회 여유 반영):
    Wang, L., Ames, A. D., & Egerstedt, M. (2017).
    "Safety Barrier Certificates for Collisions-Free Multirobot Systems."
    IEEE Transactions on Robotics, 33(3), 661-674.
    DOI: 10.1109/TRO.2017.2659727

좌표계:
  - swarm_api.geo 표준 NED 평면 (축 0 = North [m], 축 1 = East [m]).
  - 침로는 진북 기준 시계 방향(rad): vn = v*cos(psi), ve = v*sin(psi).
  - 우현(starboard)은 상대 방향 벡터 (dn, de) 기준 시계 90도 단위 벡터 (-de, +dn) / ||(dn, de)||.
  - A-GRA L1 경계 준수(DEC-013): 순수 수리 계산 부품으로 외부 상태에 접근하지 않는다.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np

CA_MODES = ("none", "apf", "orca", "cbf")


@dataclass(frozen=True)
class CAParams:
    safe_radius_m: float = 32.0        # 기준 안전 이격 반경 [m]
    v_min_mps: float = 15.0            # 고정익 최소 수평 속도 [m/s] (> 0)
    v_max_mps: float = 30.0            # 고정익 최대 수평 속도 [m/s]
    v_nom_mps: float = 22.0            # 공칭 순항 속도 [m/s]
    omega_max_rps: float = 0.65        # 최대 선회율 [rad/s]
    r_detect_m: float = 200.0          # 충돌 회피 이웃 고려 반경 [m]
    z_sep_margin_m: float = 25.0       # 수직 분리 여유 [m]
    # CA-1 ORCA
    orca_tau_s: float = 5.0            # 기체 간 예측 시간 지평 [s]
    orca_tau_obs_s: float = 7.0        # 장애물 예측 시간 지평 [s] (고정익 선회 여유)
    orca_radius_factor: float = 1.45   # 고정익 선회 반경 완충 배수
    # CA-2 APF + 우현 접선/컬
    apf_d0_m: float = 135.0            # 기체 간 척력 영향 반경 [m]
    apf_d0_obs_m: float = 145.0        # 장애물 척력 영향 반경 [m]
    apf_eta: float = 3.2e5             # 기체 간 척력 이득
    apf_eta_obs: float = 5.5e5         # 장애물 척력 이득
    apf_curl_gain: float = 2.4         # 우현 접선 와류 교착 해소 배수
    apf_r_core_m: float = 20.0         # 핵심 배제 반경 [m]
    # CA-3 CBF 안전 필터 QP
    cbf_ds_factor: float = 1.25        # D_s = safe_radius_m * cbf_ds_factor
    cbf_ds_obs_margin_m: float = 32.0  # 장애물 반경 추가 여유 [m]
    cbf_gamma: float = 0.65            # 클래스-K 이득 [1/s]
    cbf_starboard_rad: float = 0.42    # 대향 접근 우현 대칭 깨기 회전각 [rad]
    cbf_dykstra_iters: int = 40        # Dykstra 투영 반복 횟수


def _starboard_ne(rel_ne: np.ndarray) -> np.ndarray:
    """NED (N, E)에서 rel_ne(자기->상대) 기준 우현(시계 90도) 단위 벡터 [-de, +dn]/norm."""
    n = float(np.hypot(rel_ne[0], rel_ne[1]))
    if n < 1e-9:
        return np.array([0.0, 1.0], dtype=np.float64)
    return np.array([-rel_ne[1] / n, rel_ne[0] / n], dtype=np.float64)


def _clamp_ne(v_ne: np.ndarray, params: CAParams, fallback_ne: np.ndarray) -> np.ndarray:
    vh = float(np.hypot(v_ne[0], v_ne[1]))
    if vh < 1e-6:
        fn = float(np.hypot(fallback_ne[0], fallback_ne[1]))
        d = fallback_ne / fn if fn > 1e-6 else np.array([1.0, 0.0], dtype=np.float64)
        return d * params.v_min_mps
    if vh < params.v_min_mps:
        return v_ne * (params.v_min_mps / vh)
    if vh > params.v_max_mps:
        return v_ne * (params.v_max_mps / vh)
    return v_ne.copy()


def _enforce_annulus(
    v_opt: np.ndarray,
    v_des: np.ndarray,
    normals: list[np.ndarray],
    offsets: list[float],
    v_min: float,
    v_max: float,
) -> np.ndarray:
    """반평면 집합 {n_k . v >= c_k}과 고정익 속도 도넛 v_min <= ||v|| <= v_max 교집합에서 v_des에 최적인 해."""
    n_c = len(normals)

    def max_viol(v: np.ndarray) -> float:
        if n_c == 0:
            return 0.0
        mv = 0.0
        for n_k, c_k in zip(normals, offsets):
            viol = c_k - float(np.dot(n_k, v))
            if viol > mv:
                mv = viol
        return mv

    n_opt = float(np.hypot(v_opt[0], v_opt[1]))
    if v_min - 1e-6 <= n_opt <= v_max + 1e-6 and max_viol(v_opt) <= 1e-4:
        return v_opt

    cands: list[np.ndarray] = []
    for rad in (v_min, v_max):
        for ref in (v_des, v_opt):
            rn = float(np.hypot(ref[0], ref[1]))
            if rn > 1e-6:
                cands.append(ref * (rad / rn))
        for n_k, c_k in zip(normals, offsets):
            if abs(c_k) <= rad:
                t_dir = np.array([-n_k[1], n_k[0]], dtype=np.float64)
                base = c_k * n_k
                s = math.sqrt(max(0.0, rad * rad - c_k * c_k))
                cands.append(base + s * t_dir)
                cands.append(base - s * t_dir)

    angles = np.linspace(-math.pi, math.pi, 36, endpoint=False)
    for rad in (v_min, 0.5 * (v_min + v_max), v_max):
        for ang in angles:
            cands.append(np.array([rad * math.cos(ang), rad * math.sin(ang)], dtype=np.float64))

    best_feas: np.ndarray | None = None
    best_feas_cost = float("inf")
    best_soft = cands[0]
    best_soft_key = (float("inf"), float("inf"))

    for v in cands:
        viol = max_viol(v)
        cost = float(np.sum((v - v_des) ** 2))
        if viol <= 1e-4:
            if cost < best_feas_cost:
                best_feas_cost = cost
                best_feas = v
        else:
            key = (viol, cost)
            if key < best_soft_key:
                best_soft_key = key
                best_soft = v
    return best_feas if best_feas is not None else best_soft


def _deflect_v_des_obstacles(
    v_des_ne: np.ndarray,
    obs_rel_ne: np.ndarray,
    obs_radii: np.ndarray,
    safe_margin_m: float,
    infl_range_m: float = 150.0,
) -> np.ndarray:
    """정적 장애물(no_strike) 정면 접근·직선 VFG 복귀 시 우현 접선으로 공칭 속도를 편향해 교착을 해소한다."""
    if obs_rel_ne.shape[0] == 0:
        return v_des_ne
    v_mag = float(np.hypot(v_des_ne[0], v_des_ne[1]))
    if v_mag < 1e-6:
        return v_des_ne
    v_dir = v_des_ne / v_mag
    v_out = v_des_ne.copy()
    for k in range(obs_rel_ne.shape[0]):
        rel_p = obs_rel_ne[k]
        dist = float(np.linalg.norm(rel_p))
        r_safe = float(obs_radii[k]) + safe_margin_m
        if dist < 1e-6 or dist >= r_safe + infl_range_m:
            continue
        inward = float(np.dot(v_dir, rel_p / dist))
        if inward <= -0.15:
            continue
        prox = min(1.0, max(0.0, (r_safe + infl_range_m - dist) / max(infl_range_m, 1.0)))
        inward_pos = max(0.0, inward + 0.15) / 1.15
        w = min(1.0, 1.35 * prox * (0.25 + 0.75 * inward_pos))
        t_dir = _starboard_ne(rel_p)
        r_away = -rel_p / dist
        out_push = max(0.0, (r_safe + 25.0 - dist) / 45.0)
        steer = t_dir + min(0.8, 0.45 * out_push) * r_away
        steer_n = float(np.hypot(steer[0], steer[1]))
        if steer_n > 1e-9:
            steer = steer / steer_n
        v_out = (1.0 - w) * v_out + w * (v_mag * steer)
    return v_out


# ---------------------------------------------------------------------------
# CA-1: ORCA / RVO2 (van den Berg et al., 2011) — NED (N, E)
# ---------------------------------------------------------------------------

def _lp1_2d(
    lines_p: list[np.ndarray],
    lines_d: list[np.ndarray],
    line_no: int,
    radius: float,
    opt_v: np.ndarray,
) -> tuple[bool, np.ndarray]:
    p = lines_p[line_no]
    d = lines_d[line_no]
    dot_p = float(np.dot(p, d))
    disc = dot_p * dot_p + radius * radius - float(np.dot(p, p))
    if disc < 0.0:
        return False, np.zeros(2, dtype=np.float64)
    sq = math.sqrt(disc)
    t_left = -dot_p - sq
    t_right = -dot_p + sq
    for i in range(line_no):
        denom = d[0] * lines_d[i][1] - d[1] * lines_d[i][0]
        diff = p - lines_p[i]
        numer = lines_d[i][0] * diff[1] - lines_d[i][1] * diff[0]
        if abs(denom) <= 1e-9:
            if numer < 0.0:
                return False, np.zeros(2, dtype=np.float64)
            continue
        t = numer / denom
        if denom >= 0.0:
            t_right = min(t_right, t)
        else:
            t_left = max(t_left, t)
        if t_left > t_right:
            return False, np.zeros(2, dtype=np.float64)
    t = float(np.clip(np.dot(d, opt_v - p), t_left, t_right))
    return True, p + t * d


def _lp2_2d(
    lines_p: list[np.ndarray],
    lines_d: list[np.ndarray],
    radius: float,
    opt_v: np.ndarray,
) -> np.ndarray:
    if float(np.dot(opt_v, opt_v)) > radius * radius:
        res = opt_v * (radius / max(float(np.linalg.norm(opt_v)), 1e-9))
    else:
        res = opt_v.copy()
    for i in range(len(lines_p)):
        diff = lines_p[i] - res
        if lines_d[i][0] * diff[1] - lines_d[i][1] * diff[0] > 0.0:
            ok, cand = _lp1_2d(lines_p, lines_d, i, radius, opt_v)
            if not ok:
                return res
            res = cand
    return res


def _orca_halfplane_ned(
    rel_ne: np.ndarray,
    rel_vel: np.ndarray,
    v_self: np.ndarray,
    comb_radius: float,
    tau: float,
    responsibility: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """NED (N, E) 기준 ORCA 반평면 생성. 정면 대향 시 우현(starboard = +det 방향)으로 대칭 깨기."""
    dist_sq = float(np.dot(rel_ne, rel_ne))
    r_sq = comb_radius * comb_radius

    if dist_sq > r_sq:
        w = rel_vel - rel_ne / tau
        w_len_sq = float(np.dot(w, w))
        dot_p = float(np.dot(w, rel_ne))
        if dot_p < 0.0 and dot_p * dot_p > r_sq * w_len_sq:
            w_len = math.sqrt(max(w_len_sq, 1e-12))
            unit_w = _starboard_ne(rel_ne) if w_len < 1e-6 else (w / w_len)
            # 고정익(v_min > 0)이 정면 접근 시 후진 불가 교착을 피하도록 우현 대칭 깨기 회전 적용
            det_rw = rel_ne[0] * unit_w[1] - rel_ne[1] * unit_w[0]
            if abs(det_rw) < 0.25 * math.sqrt(dist_sq):
                stb = _starboard_ne(rel_ne)
                rot = 0.45 if responsibility >= 0.99 else 0.30
                normal = math.cos(rot) * unit_w + math.sin(rot) * stb
                normal = normal / max(float(np.linalg.norm(normal)), 1e-9)
                line_d = np.array([normal[1], -normal[0]], dtype=np.float64)
                u = (comb_radius / tau - w_len) * normal
            else:
                line_d = np.array([unit_w[1], -unit_w[0]], dtype=np.float64)
                u = (comb_radius / tau - w_len) * unit_w
                normal = unit_w
        else:
            leg = math.sqrt(max(dist_sq - r_sq, 1e-12))
            det_pv = rel_ne[0] * w[1] - rel_ne[1] * w[0]
            # NED(N, E)에서 det_pv > 0 이 우현(시계) 방향: 정면(det_pv ≈ 0) 시 우현 다리 선택
            if det_pv >= -1e-2 * math.sqrt(dist_sq):
                line_d = np.array(
                    [rel_ne[0] * leg - rel_ne[1] * comb_radius, rel_ne[0] * comb_radius + rel_ne[1] * leg],
                    dtype=np.float64,
                ) / dist_sq
            else:
                line_d = -np.array(
                    [rel_ne[0] * leg + rel_ne[1] * comb_radius, -rel_ne[0] * comb_radius + rel_ne[1] * leg],
                    dtype=np.float64,
                ) / dist_sq
            u = float(np.dot(rel_vel, line_d)) * line_d - rel_vel
            normal = np.array([-line_d[1], line_d[0]], dtype=np.float64)
    else:
        inv_step = 2.0
        w = rel_vel - rel_ne * inv_step
        w_len = float(np.linalg.norm(w))
        unit_w = _starboard_ne(rel_ne) if w_len < 1e-6 else (w / w_len)
        line_d = np.array([unit_w[1], -unit_w[0]], dtype=np.float64)
        u = (comb_radius * inv_step - w_len) * unit_w
        normal = unit_w

    line_p = v_self + responsibility * u
    offset = float(np.dot(normal, line_p))
    return line_p, line_d, normal, offset


def _avoid_orca(
    vel_ne: np.ndarray,
    v_des_ne: np.ndarray,
    nbr_rel_ne: np.ndarray,
    nbr_vel_ne: np.ndarray,
    obs_rel_ne: np.ndarray,
    obs_radii: np.ndarray,
    params: CAParams,
) -> np.ndarray:
    lines_p: list[np.ndarray] = []
    lines_d: list[np.ndarray] = []
    normals: list[np.ndarray] = []
    offsets: list[float] = []
    comb_r = params.safe_radius_m * params.orca_radius_factor
    r_det2 = params.r_detect_m * params.r_detect_m

    for k in range(nbr_rel_ne.shape[0]):
        rel_p = nbr_rel_ne[k]
        if float(np.dot(rel_p, rel_p)) > r_det2:
            continue
        rel_v = vel_ne - nbr_vel_ne[k]
        lp, ld, nrm, off = _orca_halfplane_ned(rel_p, rel_v, vel_ne, comb_r, params.orca_tau_s, 0.5)
        lines_p.append(lp)
        lines_d.append(ld)
        normals.append(nrm)
        offsets.append(off)

    for k in range(obs_rel_ne.shape[0]):
        rel_p = obs_rel_ne[k]
        r_obs = float(obs_radii[k]) + params.safe_radius_m * 1.4
        if float(np.linalg.norm(rel_p)) > r_obs + params.r_detect_m:
            continue
        lp, ld, nrm, off = _orca_halfplane_ned(rel_p, vel_ne, vel_ne, r_obs, params.orca_tau_obs_s, 1.0)
        lines_p.append(lp)
        lines_d.append(ld)
        normals.append(nrm)
        offsets.append(off)

    if not lines_p:
        return _clamp_ne(v_des_ne, params, vel_ne)
    v_des_eff = _deflect_v_des_obstacles(v_des_ne, obs_rel_ne, obs_radii, params.safe_radius_m * 1.4)
    v_lp = _lp2_2d(lines_p, lines_d, params.v_max_mps, v_des_eff)
    v_ne = _enforce_annulus(v_lp, v_des_eff, normals, offsets, params.v_min_mps, params.v_max_mps)
    return _clamp_ne(v_ne, params, vel_ne)


# ---------------------------------------------------------------------------
# CA-2: 3D APF + 우현 접선/컬 교착 해소 (Khatib, 1986) — NED (N, E)
# ---------------------------------------------------------------------------

def _avoid_apf(
    vel_ne: np.ndarray,
    v_des_ne: np.ndarray,
    nbr_rel_ne: np.ndarray,
    nbr_vel_ne: np.ndarray,
    obs_rel_ne: np.ndarray,
    obs_radii: np.ndarray,
    params: CAParams,
) -> np.ndarray:
    f_ne = np.zeros(2, dtype=np.float64)
    a_lat = max(params.v_nom_mps * params.omega_max_rps, 1.0)
    d0_eff = max(params.apf_d0_m - params.apf_r_core_m, 5.0)

    for k in range(nbr_rel_ne.shape[0]):
        rel_p = nbr_rel_ne[k]  # 자기 -> 이웃
        dist = float(np.linalg.norm(rel_p))
        if dist >= params.apf_d0_m or dist < 1e-6:
            continue
        r_away = -rel_p / dist  # 이웃 -> 자기 (척력 방향)
        closing = max(0.0, float(-np.dot(vel_ne - nbr_vel_ne[k], r_away)))
        turn_buf = min(38.0, (closing * closing) / (4.0 * a_lat))
        d_eff = max(dist - params.apf_r_core_m - turn_buf, 2.0)
        if d_eff >= d0_eff:
            continue
        rep_mag = min(params.apf_eta * (1.0 / d_eff - 1.0 / d0_eff) / (d_eff * d_eff), 3.5 * params.v_max_mps)
        f_ne += rep_mag * r_away
        if closing > 0.5:
            t_ne = _starboard_ne(rel_p)
            curl_mag = min(params.apf_curl_gain * rep_mag * (0.5 + closing / max(params.v_nom_mps, 1.0)), 4.0 * params.v_max_mps)
            f_ne += curl_mag * t_ne

    d0_obs_eff = max(params.apf_d0_obs_m - 8.0, 5.0)
    for k in range(obs_rel_ne.shape[0]):
        rel_p = obs_rel_ne[k]
        dist = float(np.linalg.norm(rel_p))
        clearance = dist - float(obs_radii[k])
        if clearance >= params.apf_d0_obs_m or dist < 1e-6:
            continue
        r_away = -rel_p / dist
        closing = max(0.0, float(-np.dot(vel_ne, r_away)))
        turn_buf = min(36.0, (closing * closing) / (2.0 * a_lat))
        d_eff = max(clearance - 8.0 - turn_buf, 2.0)
        if d_eff >= d0_obs_eff:
            continue
        rep_mag = min(params.apf_eta_obs * (1.0 / d_eff - 1.0 / d0_obs_eff) / (d_eff * d_eff), 4.5 * params.v_max_mps)
        f_ne += rep_mag * r_away
        t_ne = _starboard_ne(rel_p)
        curl_mag = min(params.apf_curl_gain * rep_mag * (0.6 + closing / max(params.v_nom_mps, 1.0)), 4.5 * params.v_max_mps)
        f_ne += curl_mag * t_ne

    return _clamp_ne(v_des_ne + f_ne, params, vel_ne)


# ---------------------------------------------------------------------------
# CA-3: CBF 안전 필터 QP (Wang, Ames & Egerstedt, 2017) — NED (N, E)
# ---------------------------------------------------------------------------

def _dykstra_qp(
    v_des: np.ndarray,
    normals: list[np.ndarray],
    offsets: list[float],
    v_max: float,
    max_iters: int,
) -> np.ndarray:
    m = len(normals)
    x = v_des.copy()
    incs = [np.zeros(2, dtype=np.float64) for _ in range(m + 1)]
    for _ in range(max_iters):
        max_chg = 0.0
        for k in range(m):
            y = x + incs[k]
            n_k = normals[k]
            c_k = offsets[k]
            dv = float(np.dot(n_k, y))
            proj = y + (c_k - dv) * n_k if dv < c_k else y
            max_chg = max(max_chg, float(np.linalg.norm(proj - x)))
            incs[k] = y - proj
            x = proj
        y = x + incs[m]
        yn = float(np.linalg.norm(y))
        proj = y * (v_max / yn) if yn > v_max else y
        max_chg = max(max_chg, float(np.linalg.norm(proj - x)))
        incs[m] = y - proj
        x = proj
        if max_chg < 1e-5:
            break
    return x


def _avoid_cbf(
    vel_ne: np.ndarray,
    v_des_ne: np.ndarray,
    nbr_rel_ne: np.ndarray,
    nbr_vel_ne: np.ndarray,
    obs_rel_ne: np.ndarray,
    obs_radii: np.ndarray,
    params: CAParams,
) -> np.ndarray:
    normals: list[np.ndarray] = []
    offsets: list[float] = []
    a_lat = max(params.v_nom_mps * params.omega_max_rps, 1.0)
    ds_base = params.safe_radius_m * params.cbf_ds_factor

    for k in range(nbr_rel_ne.shape[0]):
        rel_p = nbr_rel_ne[k]  # 자기 -> 이웃
        dist = float(np.linalg.norm(rel_p))
        if dist > params.r_detect_m or dist < 1e-6:
            continue
        n_radial = -rel_p / dist  # 이웃 -> 자기
        closing = max(0.0, float(-np.dot(vel_ne - nbr_vel_ne[k], n_radial)))
        d_eff = ds_base + min(45.0, (closing * closing) / (4.0 * a_lat))
        h_val = dist * dist - d_eff * d_eff

        if closing > 2.0 and dist < d_eff * 2.2:
            starboard = _starboard_ne(rel_p)
            rot = params.cbf_starboard_rad * min(1.0, closing / max(params.v_nom_mps, 1.0))
            n_eff = math.cos(rot) * n_radial + math.sin(rot) * starboard
            n_eff = n_eff / max(float(np.linalg.norm(n_eff)), 1e-9)
        else:
            n_eff = n_radial

        v_mid = 0.5 * (vel_ne + nbr_vel_ne[k])
        rhs = float(np.dot(n_eff, v_mid)) - (params.cbf_gamma * h_val) / (4.0 * dist)
        normals.append(n_eff)
        offsets.append(rhs)

    for k in range(obs_rel_ne.shape[0]):
        rel_p = obs_rel_ne[k]
        dist = float(np.linalg.norm(rel_p))
        if dist < 1e-6:
            continue
        n_radial = -rel_p / dist
        closing_cur = max(0.0, float(-np.dot(vel_ne, n_radial)))
        closing_des = max(0.0, float(-np.dot(v_des_ne, n_radial)))
        closing_eff = max(closing_cur, closing_des)
        d_safe = float(obs_radii[k]) + params.cbf_ds_obs_margin_m + min(36.0, (closing_eff * closing_eff) / (2.0 * a_lat))
        if dist > d_safe + params.r_detect_m:
            continue
        h_val = dist * dist - d_safe * d_safe
        # 고정익 선회 지연을 감안해 완만한 class-K 이득과 연속적 우현 접선 회전 적용 (채터링 방지)
        gamma_obs = min(params.cbf_gamma, 0.28)
        if closing_eff > 0.5 and dist < d_safe + 140.0:
            starboard = _starboard_ne(rel_p)
            rot = params.cbf_starboard_rad * min(1.0, closing_eff / max(params.v_nom_mps, 1.0))
            n_eff = math.cos(rot) * n_radial + math.sin(rot) * starboard
            n_eff = n_eff / max(float(np.linalg.norm(n_eff)), 1e-9)
        else:
            n_eff = n_radial
        rhs = -(gamma_obs * h_val) / (2.0 * dist)
        normals.append(n_eff)
        offsets.append(rhs)

    if not normals:
        return _clamp_ne(v_des_ne, params, vel_ne)
    v_des_eff = _deflect_v_des_obstacles(v_des_ne, obs_rel_ne, obs_radii, params.cbf_ds_obs_margin_m + 18.0)
    v_qp = _dykstra_qp(v_des_eff, normals, offsets, params.v_max_mps, params.cbf_dykstra_iters)
    v_ne = _enforce_annulus(v_qp, v_des_eff, normals, offsets, params.v_min_mps, params.v_max_mps)
    return _clamp_ne(v_ne, params, vel_ne)


def avoid(
    vel_ne: np.ndarray,
    v_des_ne: np.ndarray,
    nbr_rel_ne: np.ndarray,
    nbr_vel_ne: np.ndarray,
    *,
    obs_rel_ne: np.ndarray | None = None,
    obs_radii: np.ndarray | None = None,
    params: CAParams = CAParams(),
    method: str = "apf",
) -> np.ndarray:
    """단일 기체 NED 평면 충돌 회피 ('none' | 'apf' | 'orca' | 'cbf')."""
    v_cur = np.asarray(vel_ne, dtype=np.float64).reshape(2)
    v_des = np.asarray(v_des_ne, dtype=np.float64).reshape(2)
    n_rel = np.asarray(nbr_rel_ne, dtype=np.float64).reshape(-1, 2)
    n_vel = np.asarray(nbr_vel_ne, dtype=np.float64).reshape(-1, 2)
    o_rel = np.empty((0, 2), dtype=np.float64) if obs_rel_ne is None else np.asarray(obs_rel_ne, dtype=np.float64).reshape(-1, 2)
    o_rad = np.empty((0,), dtype=np.float64) if obs_radii is None else np.asarray(obs_radii, dtype=np.float64).reshape(-1)

    m = method.lower()
    if m == "none":
        return _clamp_ne(v_des, params, v_cur)
    if m == "apf":
        return _avoid_apf(v_cur, v_des, n_rel, n_vel, o_rel, o_rad, params)
    if m == "orca":
        return _avoid_orca(v_cur, v_des, n_rel, n_vel, o_rel, o_rad, params)
    if m == "cbf":
        return _avoid_cbf(v_cur, v_des, n_rel, n_vel, o_rel, o_rad, params)
    raise ValueError(f"unsupported ca_mode: {method!r} (expected one of {CA_MODES})")


def avoid_swarm(
    own_vel_ne: np.ndarray,
    v_des_ne: np.ndarray,
    rel_ne: np.ndarray,
    nbr_vel_ne: np.ndarray,
    mask: np.ndarray,
    *,
    obs_rel_ne: list[np.ndarray] | np.ndarray | None = None,
    obs_radii: list[np.ndarray] | np.ndarray | None = None,
    params: CAParams | list[CAParams] = CAParams(),
    method: str | list[str] = "apf",
) -> np.ndarray:
    """일괄 MA(flocking / hybrid_flocking) 호환 배치 충돌 회피.

    Args:
        own_vel_ne: (N, 2) 자기 수평 속도 [vn, ve]
        v_des_ne:   (N, 2) 공칭 목표 수평 속도 [vn, ve]
        rel_ne:     (N, M, 2) 자기 기준 이웃 상대 위치 [dn, de]
        nbr_vel_ne: (N, M, 2) 이웃 수평 속도 [vn, ve]
        mask:       (N, M) bool 유효 이웃 마스크
        obs_rel_ne: 선택적 기체별 장애물 상대 위치 목록 또는 (N, K, 2) 배열
        obs_radii:  선택적 장애물 반경 목록 또는 (K,) / (N, K) 배열
        params:     CAParams 또는 기체별 CAParams 목록
        method:     'none'|'apf'|'orca'|'cbf' 또는 기체별 문자열 목록
    """
    n = own_vel_ne.shape[0]
    out = np.zeros((n, 2), dtype=np.float64)
    for i in range(n):
        p_i = params[i] if isinstance(params, list) else params
        m_i = method[i] if isinstance(method, list) else method
        idx = np.flatnonzero(mask[i])
        n_rel_i = rel_ne[i, idx] if idx.size else np.empty((0, 2), dtype=np.float64)
        n_vel_i = nbr_vel_ne[i, idx] if idx.size else np.empty((0, 2), dtype=np.float64)
        if obs_rel_ne is None:
            o_rel_i = None
            o_rad_i = None
        elif isinstance(obs_rel_ne, list):
            o_rel_i = obs_rel_ne[i]
            o_rad_i = obs_radii[i] if isinstance(obs_radii, list) else obs_radii
        else:
            o_rel_i = obs_rel_ne[i]
            o_rad_i = obs_radii[i] if (obs_radii is not None and np.asarray(obs_radii).ndim == 2) else obs_radii
        out[i] = avoid(
            own_vel_ne[i],
            v_des_ne[i],
            n_rel_i,
            n_vel_i,
            obs_rel_ne=o_rel_i,
            obs_radii=o_rad_i,
            params=p_i,
            method=m_i,
        )
    return out


__all__ = ["CA_MODES", "CAParams", "avoid", "avoid_swarm"]

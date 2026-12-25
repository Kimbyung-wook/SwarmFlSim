"""고정익 군집 충돌 회피 3종 (ORCA, 3D APF+접선, CBF 안전 필터 QP).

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
  - CA-3 (CBF 안전 필터 QP — 순수 NumPy Dykstra 투영):
    Wang, L., Ames, A. D., & Egerstedt, M. (2017).
    "Safety Barrier Certificates for Collisions-Free Multirobot Systems."
    IEEE Transactions on Robotics, 33(3), 661-674.
    DOI: 10.1109/TRO.2017.2659727

공통 인터페이스:
  avoid(pos, vel, v_des, neighbors, obstacles, params, method="orca", ca_params=None) -> np.ndarray (3,)
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import math
import numpy as np

from .sim_env import FixedWingParams, Obstacle, SwarmState


@dataclass(frozen=True)
class CAParams:
    # 공통 수직 회피/감지 파라미터
    r_detect: float = 180.0        # 충돌 회피 이웃 고려 반경 [m]
    z_sep_margin: float = 25.0     # 수직 분리 여유(고도 차가 이보다 크면 수평 충돌 무시) [m]
    # CA-1 ORCA
    orca_tau: float = 5.0          # 충돌 예측 시간 지평 [s]
    orca_tau_obs: float = 4.5      # 장애물 예측 시간 지평 [s]
    orca_radius_factor: float = 1.6  # r_safe 대비 유효 ORCA 반경 배수(고정익 선회 반경 완충)
    # CA-2 3D APF + 접선/컬 (고정익 V_nom=22 m/s, R_min=34 m 스케일 보정)
    apf_d0: float = 135.0          # 기체 간 척력 영향 반경 [m]
    apf_d0_obs: float = 145.0      # 장애물 척력 영향 반경 [m]
    apf_eta: float = 3.2e5         # 척력 이득
    apf_eta_obs: float = 5.5e5     # 장애물 척력 이득
    apf_curl_gain: float = 2.4     # 접선(우현) 와류 교착 해소 배수
    apf_r_core: float = 20.0       # 핵심 배제 반경 [m]
    # CA-3 CBF 안전 필터 QP (Wang, Ames & Egerstedt 2017 Eq. 10 제동/선회 여유 반영)
    cbf_ds: float = 38.0           # 정적 기본 안전 반경 D_s [m]
    cbf_ds_obs_margin: float = 32.0  # 장애물 반경 추가 여유 [m]
    cbf_gamma: float = 0.65        # 클래스-K 이득 gamma [1/s]
    cbf_starboard_rad: float = 0.42  # 대향 접근 시 우현 대칭 깨기 회전각 [rad]
    cbf_dykstra_iters: int = 40    # Dykstra 투영 반복 횟수


def _starboard_unit(rel_xy: np.ndarray) -> np.ndarray:
    """rel_xy(나->상대)에 대해 우현(시계 90도) 단위 벡터 [ry, -rx]를 반환한다."""
    n = float(np.hypot(rel_xy[0], rel_xy[1]))
    if n < 1e-9:
        return np.array([0.0, -1.0], dtype=np.float64)
    return np.array([rel_xy[1] / n, -rel_xy[0] / n], dtype=np.float64)


def _clamp_fixed_wing_vel(v: np.ndarray, params: FixedWingParams, fallback_xy: np.ndarray) -> np.ndarray:
    vh = float(np.hypot(v[0], v[1]))
    if vh < 1e-6:
        fn = float(np.hypot(fallback_xy[0], fallback_xy[1]))
        dir_xy = fallback_xy / fn if fn > 1e-6 else np.array([1.0, 0.0], dtype=np.float64)
        v_xy = dir_xy * params.v_min
    elif vh < params.v_min:
        v_xy = v[:2] * (params.v_min / vh)
    elif vh > params.v_max:
        v_xy = v[:2] * (params.v_max / vh)
    else:
        v_xy = v[:2]
    vz = float(np.clip(v[2], -params.vz_max, params.vz_max))
    return np.array([v_xy[0], v_xy[1], vz], dtype=np.float64)


def _enforce_annulus_constraints(
    v_opt_xy: np.ndarray,
    v_des_xy: np.ndarray,
    normals: list[np.ndarray],
    offsets: list[float],
    v_min: float,
    v_max: float,
) -> np.ndarray:
    """선형 반평면 집합 {n_k . v >= c_k}과 고정익 속도 도넛 v_min <= ||v|| <= v_max 교집합에서 v_des에 가장 가까운 해."""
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

    norm_opt = float(np.hypot(v_opt_xy[0], v_opt_xy[1]))
    if v_min - 1e-6 <= norm_opt <= v_max + 1e-6 and max_viol(v_opt_xy) <= 1e-4:
        return v_opt_xy

    # 후보점 수집: 반평면 경계와 ||v||=v_min 및 ||v||=v_max 원의 교점 + 균일 각도 그리드
    cands: list[np.ndarray] = []
    for rad in (v_min, v_max):
        for ref in (v_des_xy, v_opt_xy):
            rn = float(np.hypot(ref[0], ref[1]))
            if rn > 1e-6:
                cands.append(ref * (rad / rn))
        for n_k, c_k in zip(normals, offsets):
            # n_k . v = c_k 와 ||v|| = rad 교점
            if abs(c_k) <= rad:
                t_dir = np.array([-n_k[1], n_k[0]], dtype=np.float64)
                base = c_k * n_k
                s = math.sqrt(max(0.0, rad * rad - c_k * c_k))
                cands.append(base + s * t_dir)
                cands.append(base - s * t_dir)

    # 36방위 각도 보강(다중 제약 교차점에서도 전역 준최적 보장)
    angles = np.linspace(-math.pi, math.pi, 36, endpoint=False)
    for rad in (v_min, 0.5 * (v_min + v_max), v_max):
        for ang in angles:
            cands.append(np.array([rad * math.cos(ang), rad * math.sin(ang)], dtype=np.float64))

    best_feas: np.ndarray | None = None
    best_feas_cost = float("inf")
    best_soft: np.ndarray = cands[0]
    best_soft_key = (float("inf"), float("inf"))

    for v in cands:
        viol = max_viol(v)
        cost = float(np.sum((v - v_des_xy) ** 2))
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


# ---------------------------------------------------------------------------
# CA-1: ORCA / RVO2 (van den Berg et al., 2011)
# ---------------------------------------------------------------------------

def _lp1_2d(
    lines_p: list[np.ndarray],
    lines_d: list[np.ndarray],
    line_no: int,
    radius: float,
    opt_v: np.ndarray,
    direction_opt: bool,
) -> tuple[bool, np.ndarray]:
    """van den Berg et al. (2011) LinearProgram1: 직선 line_no 위에서 이전 제약과 원 ||v||<=radius 충족."""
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

    if direction_opt:
        t = t_right if float(np.dot(opt_v, d)) > 0.0 else t_left
    else:
        t = float(np.clip(np.dot(d, opt_v - p), t_left, t_right))
    return True, p + t * d


def _lp2_2d(
    lines_p: list[np.ndarray],
    lines_d: list[np.ndarray],
    radius: float,
    opt_v: np.ndarray,
    direction_opt: bool = False,
) -> tuple[int, np.ndarray]:
    """van den Berg et al. (2011) LinearProgram2: 2D 반평면 LP (방향 d의 좌측이 허용 영역)."""
    if direction_opt:
        res = opt_v * radius
    elif float(np.dot(opt_v, opt_v)) > radius * radius:
        res = opt_v * (radius / max(float(np.linalg.norm(opt_v)), 1e-9))
    else:
        res = opt_v.copy()

    for i in range(len(lines_p)):
        diff = lines_p[i] - res
        # det(d_i, p_i - res) > 0 이면 res가 반평면 밖
        if lines_d[i][0] * diff[1] - lines_d[i][1] * diff[0] > 0.0:
            ok, cand = _lp1_2d(lines_p, lines_d, i, radius, opt_v, direction_opt)
            if not ok:
                return i, res
            res = cand
    return len(lines_p), res


def _orca_halfplane(
    rel_pos: np.ndarray,
    rel_vel: np.ndarray,
    v_self: np.ndarray,
    comb_radius: float,
    tau: float,
    responsibility: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """단일 상대(이웃/장애물)에 대한 ORCA 반평면 (line_p, line_d, outward_normal, offset) 생성."""
    dist_sq = float(np.dot(rel_pos, rel_pos))
    r_sq = comb_radius * comb_radius

    if dist_sq > r_sq:
        # 비충돌 상태: 시간 지평 tau로 절단된 속도 장애물 경계까지 최단 벡터 u 계산
        w = rel_vel - rel_pos / tau
        w_len_sq = float(np.dot(w, w))
        dot_p = float(np.dot(w, rel_pos))

        if dot_p < 0.0 and dot_p * dot_p > r_sq * w_len_sq:
            # 절단 원(cutoff circle) 투영
            w_len = math.sqrt(max(w_len_sq, 1e-12))
            unit_w = w / w_len
            if w_len < 1e-6:
                unit_w = _starboard_unit(rel_pos)
            line_d = np.array([unit_w[1], -unit_w[0]], dtype=np.float64)
            u = (comb_radius / tau - w_len) * unit_w
            normal = unit_w
        else:
            # 원뿔 다리(leg) 투영 — 대향 정면 접근 시 우현(starboard) 우선으로 대칭 깨기
            leg = math.sqrt(max(dist_sq - r_sq, 1e-12))
            det_pv = rel_pos[0] * w[1] - rel_pos[1] * w[0]
            # det_pv == 0 근처 정면 충돌은 우현 회피(det_pv < 0 쪽 다리 선택)로 고정
            if det_pv > 1e-2 * math.sqrt(dist_sq):
                # 좌측 다리
                line_d = np.array(
                    [rel_pos[0] * leg - rel_pos[1] * comb_radius, rel_pos[0] * comb_radius + rel_pos[1] * leg],
                    dtype=np.float64,
                ) / dist_sq
            else:
                # 우측(우현) 다리
                line_d = -np.array(
                    [rel_pos[0] * leg + rel_pos[1] * comb_radius, -rel_pos[0] * comb_radius + rel_pos[1] * leg],
                    dtype=np.float64,
                ) / dist_sq
            u = float(np.dot(rel_vel, line_d)) * line_d - rel_vel
            # 반평면 허용 영역은 line_d의 좌측 → outward normal = [-d_y, d_x]
            normal = np.array([-line_d[1], line_d[0]], dtype=np.float64)
    else:
        # 이미 안전 반경 내부: 즉각 이격(dt_step 기준) + 우현 바이어스
        inv_step = 1.0 / 0.5
        w = rel_vel - rel_pos * inv_step
        w_len = float(np.linalg.norm(w))
        if w_len < 1e-6:
            unit_w = _starboard_unit(rel_pos)
        else:
            unit_w = w / w_len
        line_d = np.array([unit_w[1], -unit_w[0]], dtype=np.float64)
        u = (comb_radius * inv_step - w_len) * unit_w
        normal = unit_w

    line_p = v_self + responsibility * u
    offset = float(np.dot(normal, line_p))
    return line_p, line_d, normal, offset


def avoid_orca(
    pos: np.ndarray,
    vel: np.ndarray,
    v_des: np.ndarray,
    neighbors: Sequence[tuple[np.ndarray, np.ndarray]],
    obstacles: Sequence[Obstacle],
    params: FixedWingParams,
    ca: CAParams = CAParams(),
) -> np.ndarray:
    """CA-1: ORCA / RVO2 기반 고정익 충돌 회피."""
    lines_p: list[np.ndarray] = []
    lines_d: list[np.ndarray] = []
    normals: list[np.ndarray] = []
    offsets: list[float] = []

    comb_r = params.r_safe * ca.orca_radius_factor
    v_self_xy = vel[:2]
    v_des_xy = v_des[:2]

    for n_pos, n_vel in neighbors:
        if abs(float(n_pos[2] - pos[2])) > ca.z_sep_margin:
            continue
        rel_p = n_pos[:2] - pos[:2]
        if float(np.dot(rel_p, rel_p)) > ca.r_detect * ca.r_detect:
            continue
        rel_v = v_self_xy - n_vel[:2]
        lp, ld, nrm, off = _orca_halfplane(rel_p, rel_v, v_self_xy, comb_r, ca.orca_tau, 0.5)
        lines_p.append(lp)
        lines_d.append(ld)
        normals.append(nrm)
        offsets.append(off)

    for obs in obstacles:
        if not obs.spherical and not (obs.z_min - ca.z_sep_margin <= pos[2] <= obs.z_max + ca.z_sep_margin):
            continue
        rel_p = obs.center[:2] - pos[:2]
        r_obs = obs.radius + params.r_safe * 1.15
        if float(np.linalg.norm(rel_p)) > r_obs + ca.r_detect:
            continue
        lp, ld, nrm, off = _orca_halfplane(rel_p, v_self_xy, v_self_xy, r_obs, ca.orca_tau_obs, 1.0)
        lines_p.append(lp)
        lines_d.append(ld)
        normals.append(nrm)
        offsets.append(off)

    if not lines_p:
        return _clamp_fixed_wing_vel(v_des, params, v_self_xy)

    failed_idx, v_lp = _lp2_2d(lines_p, lines_d, params.v_max, v_des_xy, direction_opt=False)
    v_xy = _enforce_annulus_constraints(v_lp, v_des_xy, normals, offsets, params.v_min, params.v_max)
    # LP 실패 시에도 _enforce_annulus_constraints가 최대 위반 최소화 해를 선택
    _ = failed_idx
    return _clamp_fixed_wing_vel(np.array([v_xy[0], v_xy[1], v_des[2]], dtype=np.float64), params, v_self_xy)


# ---------------------------------------------------------------------------
# CA-2: 3D APF (유한 반경 척력 + 접선/컬 교착 해소, Khatib 1986)
# ---------------------------------------------------------------------------

def avoid_apf(
    pos: np.ndarray,
    vel: np.ndarray,
    v_des: np.ndarray,
    neighbors: Sequence[tuple[np.ndarray, np.ndarray]],
    obstacles: Sequence[Obstacle],
    params: FixedWingParams,
    ca: CAParams = CAParams(),
) -> np.ndarray:
    """CA-2: Khatib (1986) 유한 반경 3D 척력장 + 고정익 접근속도 연동 우현 접선/컬 교착 해소."""
    f_total = np.zeros(3, dtype=np.float64)
    a_lat = max(params.v_nom * params.omega_max, 1.0)

    for n_pos, n_vel in neighbors:
        diff = pos - n_pos  # 상대 -> 나 (척력 방향)
        dist = float(np.linalg.norm(diff))
        if dist >= ca.apf_d0 or dist < 1e-6:
            continue
        if abs(float(diff[2])) > ca.z_sep_margin * 1.5:
            continue
        r_hat = diff / dist
        rel_v = vel - n_vel
        closing = max(0.0, float(-np.dot(rel_v, r_hat)))
        # 고정익 선회 완충: 대향 접근 속도가 클수록 유효 반발 시작 거리 확대
        turn_buf = min(38.0, (closing * closing) / (4.0 * a_lat))
        d_eff = max(dist - ca.apf_r_core - turn_buf, 2.0)
        d0_eff = max(ca.apf_d0 - ca.apf_r_core, 5.0)
        if d_eff >= d0_eff:
            continue
        rep_mag = ca.apf_eta * (1.0 / d_eff - 1.0 / d0_eff) / (d_eff * d_eff)
        rep_mag = min(rep_mag, 3.5 * params.v_max)
        f_total += rep_mag * r_hat

        # 접근 상대속도에 비례하는 우현 접선 와류 항(대향 교착·최소속도 제동 방지)
        if closing > 0.5:
            t_xy = _starboard_unit(-diff[:2])  # 나->상대 벡터 기준 우현
            curl_mag = min(ca.apf_curl_gain * rep_mag * (0.5 + closing / max(params.v_nom, 1.0)), 4.0 * params.v_max)
            f_total[0] += curl_mag * t_xy[0]
            f_total[1] += curl_mag * t_xy[1]

    for obs in obstacles:
        if not obs.spherical and not (obs.z_min - ca.z_sep_margin <= pos[2] <= obs.z_max + ca.z_sep_margin):
            continue
        diff_xy = pos[:2] - obs.center[:2]
        dist_xy = float(np.linalg.norm(diff_xy))
        clearance = dist_xy - obs.radius
        if clearance >= ca.apf_d0_obs or dist_xy < 1e-6:
            continue
        r_hat_xy = diff_xy / dist_xy
        closing = max(0.0, float(-np.dot(vel[:2], r_hat_xy)))
        turn_buf = min(36.0, (closing * closing) / (2.0 * a_lat))
        d_eff = max(clearance - 8.0 - turn_buf, 2.0)
        d0_eff = max(ca.apf_d0_obs - 8.0, 5.0)
        if d_eff >= d0_eff:
            continue
        rep_mag = min(ca.apf_eta_obs * (1.0 / d_eff - 1.0 / d0_eff) / (d_eff * d_eff), 4.5 * params.v_max)
        f_total[0] += rep_mag * r_hat_xy[0]
        f_total[1] += rep_mag * r_hat_xy[1]

        t_xy = _starboard_unit(-diff_xy)
        curl_mag = min(ca.apf_curl_gain * rep_mag * (0.6 + closing / max(params.v_nom, 1.0)), 4.5 * params.v_max)
        f_total[0] += curl_mag * t_xy[0]
        f_total[1] += curl_mag * t_xy[1]

    v_out = v_des + f_total
    return _clamp_fixed_wing_vel(v_out, params, vel[:2])


# ---------------------------------------------------------------------------
# CA-3: CBF 안전 필터 (순수 NumPy Dykstra QP 투영, Wang, Ames & Egerstedt 2017)
# ---------------------------------------------------------------------------

def _dykstra_halfspace_ball_qp(
    v_des: np.ndarray,
    normals: list[np.ndarray],
    offsets: list[float],
    v_max: float,
    max_iters: int = 40,
) -> np.ndarray:
    """min 0.5 ||v - v_des||^2  s.t.  n_k . v >= c_k, ||v|| <= v_max (순수 NumPy Dykstra 투영)."""
    m = len(normals)
    x = v_des.copy()
    # m개 반평면 + 1개 속도 원판(||v|| <= v_max)
    increments = [np.zeros(2, dtype=np.float64) for _ in range(m + 1)]
    for _ in range(max_iters):
        max_change = 0.0
        for k in range(m):
            y = x + increments[k]
            n_k = normals[k]
            c_k = offsets[k]
            dot_val = float(np.dot(n_k, y))
            if dot_val < c_k:
                proj = y + (c_k - dot_val) * n_k
            else:
                proj = y
            new_inc = y - proj
            max_change = max(max_change, float(np.linalg.norm(proj - x)))
            increments[k] = new_inc
            x = proj
        # 원판 ||v|| <= v_max 투영
        y = x + increments[m]
        yn = float(np.linalg.norm(y))
        proj = y * (v_max / yn) if yn > v_max else y
        max_change = max(max_change, float(np.linalg.norm(proj - x)))
        increments[m] = y - proj
        x = proj
        if max_change < 1e-5:
            break
    return x


def avoid_cbf(
    pos: np.ndarray,
    vel: np.ndarray,
    v_des: np.ndarray,
    neighbors: Sequence[tuple[np.ndarray, np.ndarray]],
    obstacles: Sequence[Obstacle],
    params: FixedWingParams,
    ca: CAParams = CAParams(),
) -> np.ndarray:
    """CA-3: Wang, Ames, & Egerstedt (2017) 제동·선회 여유 반영 제어 장벽 함수(CBF) 안전 필터 QP."""
    normals: list[np.ndarray] = []
    offsets: list[float] = []
    v_self_xy = vel[:2]
    v_des_xy = v_des[:2]
    a_lat = max(params.v_nom * params.omega_max, 1.0)

    for n_pos, n_vel in neighbors:
        if abs(float(n_pos[2] - pos[2])) > ca.z_sep_margin:
            continue
        dp = pos[:2] - n_pos[:2]  # 상대 -> 나
        dist = float(np.linalg.norm(dp))
        if dist > ca.r_detect or dist < 1e-6:
            continue

        n_radial = dp / dist
        rel_v = v_self_xy - n_vel[:2]
        closing = max(0.0, float(-np.dot(rel_v, n_radial)))
        # Wang et al. (2017) Eq. (10) 제동/선회 거리 확장: D_eff = D_s + v_close^2 / (4 * a_lat)
        d_eff = ca.cbf_ds + min(45.0, (closing * closing) / (4.0 * a_lat))
        h_val = dist * dist - d_eff * d_eff

        # 고정익 대향 접근 시 우현(시계)으로 장벽 법선을 회전해 정면 제동 교착 방지
        if closing > 2.0 and dist < d_eff * 2.2:
            starboard = np.array([-n_radial[1], n_radial[0]], dtype=np.float64)
            rot = ca.cbf_starboard_rad * min(1.0, closing / max(params.v_nom, 1.0))
            n_eff = math.cos(rot) * n_radial + math.sin(rot) * starboard
            n_eff = n_eff / max(float(np.linalg.norm(n_eff)), 1e-9)
        else:
            n_eff = n_radial

        v_mid = 0.5 * (v_self_xy + n_vel[:2])
        rhs = float(np.dot(n_eff, v_mid)) - (ca.cbf_gamma * h_val) / (4.0 * dist)
        normals.append(n_eff)
        offsets.append(rhs)

    for obs in obstacles:
        if not obs.spherical and not (obs.z_min - ca.z_sep_margin <= pos[2] <= obs.z_max + ca.z_sep_margin):
            continue
        dp = pos[:2] - obs.center[:2]
        dist = float(np.linalg.norm(dp))
        n_radial = dp / max(dist, 1e-6)
        closing = max(0.0, float(-np.dot(v_self_xy, n_radial)))
        d_safe = obs.radius + ca.cbf_ds_obs_margin + min(30.0, (closing * closing) / (2.0 * a_lat))
        if dist > d_safe + ca.r_detect or dist < 1e-6:
            continue
        h_val = dist * dist - d_safe * d_safe
        if closing > 2.0 and dist < d_safe * 2.2:
            starboard = np.array([-n_radial[1], n_radial[0]], dtype=np.float64)
            rot = ca.cbf_starboard_rad * min(1.0, closing / max(params.v_nom, 1.0))
            n_eff = math.cos(rot) * n_radial + math.sin(rot) * starboard
            n_eff = n_eff / max(float(np.linalg.norm(n_eff)), 1e-9)
        else:
            n_eff = n_radial
        rhs = -(ca.cbf_gamma * h_val) / (2.0 * dist)
        normals.append(n_eff)
        offsets.append(rhs)

    if not normals:
        return _clamp_fixed_wing_vel(v_des, params, v_self_xy)

    v_qp = _dykstra_halfspace_ball_qp(v_des_xy, normals, offsets, params.v_max, max_iters=ca.cbf_dykstra_iters)
    v_xy = _enforce_annulus_constraints(v_qp, v_des_xy, normals, offsets, params.v_min, params.v_max)
    return _clamp_fixed_wing_vel(np.array([v_xy[0], v_xy[1], v_des[2]], dtype=np.float64), params, v_self_xy)


def avoid(
    pos: np.ndarray,
    vel: np.ndarray,
    v_des: np.ndarray,
    neighbors: Sequence[tuple[np.ndarray, np.ndarray]],
    obstacles: Sequence[Obstacle],
    params: FixedWingParams,
    *,
    method: str = "orca",
    ca_params: CAParams | None = None,
) -> np.ndarray:
    """충돌 회피 3종 공통 진입점 ('orca' | 'apf' | 'cbf' | 'none')."""
    ca = CAParams() if ca_params is None else ca_params
    m = method.lower()
    if m == "orca":
        return avoid_orca(pos, vel, v_des, neighbors, obstacles, params, ca)
    if m == "apf":
        return avoid_apf(pos, vel, v_des, neighbors, obstacles, params, ca)
    if m == "cbf":
        return avoid_cbf(pos, vel, v_des, neighbors, obstacles, params, ca)
    if m == "none":
        return _clamp_fixed_wing_vel(v_des, params, vel[:2])
    raise ValueError(f"unknown collision avoidance method: {method!r}")


def avoid_swarm(
    state: SwarmState,
    v_des_all: np.ndarray,
    adj: np.ndarray | None,
    obstacles: Sequence[Obstacle],
    params: FixedWingParams,
    *,
    method: str = "orca",
    ca_params: CAParams | None = None,
) -> np.ndarray:
    """전체 군집 (N, 3)에 충돌 회피 안전 필터를 적용한다."""
    n = state.n
    vel = state.vel
    out = np.zeros((n, 3), dtype=np.float64)
    ca = CAParams() if ca_params is None else ca_params
    for i in range(n):
        if adj is None:
            nbrs = [(state.pos[j], vel[j]) for j in range(n) if j != i]
        else:
            nbrs = [(state.pos[int(j)], vel[int(j)]) for j in np.flatnonzero(adj[i]) if int(j) != i]
        out[i] = avoid(state.pos[i], vel[i], v_des_all[i], nbrs, obstacles, params, method=method, ca_params=ca)
    return out

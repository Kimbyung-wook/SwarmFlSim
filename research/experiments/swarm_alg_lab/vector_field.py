"""벡터 필드 경로 추종 유도 (VFG: Vector Field Guidance) 3종.

근거 문헌:
  Nelson, D. R., Barber, D. B., McLain, T. W., & Beard, R. W. (2007).
  "Vector Field Path Following for Miniature Air Vehicles."
  IEEE Transactions on Robotics, 23(3), 519-529.
  DOI: 10.1109/TRO.2007.898976

구현 범위:
  1. straight_line_vf : 직선 경로 및 다중 경유점 반평면 전환 (Section III)
  2. circular_orbit_vf: 원형 선회 유도 CW(-1) / CCW(+1) (Section IV)
  3. racetrack_vf     : 4구간(2 직선 + 2 반원) C1 연속 폐경로 레이스트랙 유도
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import math
import numpy as np


def _heading_to_vel(
    chi_d: np.ndarray,
    pos_z: np.ndarray,
    z_ref: float,
    speed: float,
    altitude_gain: float = 0.4,
    vz_max: float = 5.0,
) -> np.ndarray:
    vx = speed * np.cos(chi_d)
    vy = speed * np.sin(chi_d)
    vz = np.clip(altitude_gain * (z_ref - pos_z), -vz_max, vz_max)
    return np.column_stack((vx, vy, vz))


def straight_line_segment_vf(
    pos: np.ndarray,
    start: np.ndarray,
    end: np.ndarray,
    speed: float,
    *,
    chi_inf: float = math.pi * 0.48,
    k_path: float = 0.025,
    altitude_gain: float = 0.4,
    vz_max: float = 5.0,
) -> np.ndarray:
    """단일 직선 구간 [start -> end]에 대한 Nelson et al. (2007) Eq. (10) 벡터 필드 속도 (N, 3)."""
    pts = np.asarray(pos, dtype=np.float64)
    single = pts.ndim == 1
    if single:
        pts = pts[None, :]

    w_a = np.asarray(start, dtype=np.float64)
    w_b = np.asarray(end, dtype=np.float64)
    seg = w_b[:2] - w_a[:2]
    seg_len = max(float(np.linalg.norm(seg)), 1e-9)
    q = seg / seg_len
    chi_q = math.atan2(q[1], q[0])

    rel = pts[:, :2] - w_a[:2][None, :]
    # 부호 있는 횡오차 e_py (경로 진행 방향 좌측이 양수)
    e_py = -math.sin(chi_q) * rel[:, 0] + math.cos(chi_q) * rel[:, 1]
    chi_d = chi_q - chi_inf * (2.0 / math.pi) * np.arctan(k_path * e_py)

    # 구간 진행 비율에 따른 선형 보간 고도 추종
    s_proj = np.clip(np.sum(rel * q[None, :], axis=1) / seg_len, 0.0, 1.0)
    z_ref = w_a[2] + s_proj * (w_b[2] - w_a[2])
    vz = np.clip(altitude_gain * (z_ref - pts[:, 2]), -vz_max, vz_max)
    vel = np.column_stack((speed * np.cos(chi_d), speed * np.sin(chi_d), vz))
    return vel[0] if single else vel


@dataclass
class MultiWaypointVF:
    """다중 경유점 반평면 전환기 (Nelson et al. 2007 Section III-B)."""

    waypoints: np.ndarray        # (M, 3), M >= 2
    speed: float = 22.0
    chi_inf: float = math.pi * 0.48
    k_path: float = 0.025
    altitude_gain: float = 0.4
    vz_max: float = 5.0
    loop: bool = False
    _seg_idx: np.ndarray | None = None

    def __post_init__(self) -> None:
        self.waypoints = np.asarray(self.waypoints, dtype=np.float64)
        if self.waypoints.ndim != 2 or self.waypoints.shape[0] < 2:
            raise ValueError("waypoints must have shape (M, 3) with M >= 2")

    def reset(self, n_agents: int) -> None:
        self._seg_idx = np.zeros(n_agents, dtype=np.int64)

    def _halfplane_normal(self, seg_idx: int) -> np.ndarray:
        m = self.waypoints.shape[0]
        w_a = self.waypoints[seg_idx, :2]
        w_b = self.waypoints[(seg_idx + 1) % m, :2]
        q_cur = w_b - w_a
        q_cur = q_cur / max(float(np.linalg.norm(q_cur)), 1e-9)

        has_next = self.loop or (seg_idx + 2 < m)
        if not has_next:
            return q_cur
        w_c = self.waypoints[(seg_idx + 2) % m, :2]
        q_nxt = w_c - w_b
        q_nxt = q_nxt / max(float(np.linalg.norm(q_nxt)), 1e-9)
        bis = q_cur + q_nxt
        bn = float(np.linalg.norm(bis))
        return bis / bn if bn > 1e-6 else q_cur

    def velocity(self, pos: np.ndarray) -> np.ndarray:
        pts = np.asarray(pos, dtype=np.float64)
        single = pts.ndim == 1
        if single:
            pts = pts[None, :]
        n = pts.shape[0]
        if self._seg_idx is None or self._seg_idx.shape[0] != n:
            self._seg_idx = np.zeros(n, dtype=np.int64)

        m = self.waypoints.shape[0]
        max_seg = m if self.loop else (m - 1)
        out = np.zeros((n, 3), dtype=np.float64)

        for i in range(n):
            idx = int(self._seg_idx[i])
            w_b = self.waypoints[(idx + 1) % m, :2]
            normal = self._halfplane_normal(idx)
            # 반평면 통과 판정: (p - w_b) . n >= 0
            if float(np.dot(pts[i, :2] - w_b, normal)) >= 0.0:
                if self.loop:
                    idx = (idx + 1) % m
                elif idx + 1 < max_seg:
                    idx += 1
                self._seg_idx[i] = idx

            w_a3 = self.waypoints[idx]
            w_b3 = self.waypoints[(idx + 1) % m]
            out[i] = straight_line_segment_vf(
                pts[i],
                w_a3,
                w_b3,
                self.speed,
                chi_inf=self.chi_inf,
                k_path=self.k_path,
                altitude_gain=self.altitude_gain,
                vz_max=self.vz_max,
            )
        return out[0] if single else out


def straight_line_vf(
    pos: np.ndarray,
    waypoints: Sequence[Sequence[float]] | np.ndarray,
    speed: float = 22.0,
    *,
    chi_inf: float = math.pi * 0.48,
    k_path: float = 0.025,
    altitude_gain: float = 0.4,
    vz_max: float = 5.0,
) -> np.ndarray:
    """상태 비보존 직선/다중 경유점 벡터 필드(가장 가까운 구간 기준)."""
    wps = np.asarray(waypoints, dtype=np.float64)
    if wps.shape[0] == 2:
        return straight_line_segment_vf(
            pos, wps[0], wps[1], speed,
            chi_inf=chi_inf, k_path=k_path, altitude_gain=altitude_gain, vz_max=vz_max,
        )
    pts = np.asarray(pos, dtype=np.float64)
    single = pts.ndim == 1
    if single:
        pts = pts[None, :]
    out = np.zeros((pts.shape[0], 3), dtype=np.float64)
    for i in range(pts.shape[0]):
        best_seg = 0
        best_d = float("inf")
        for s in range(wps.shape[0] - 1):
            a = wps[s, :2]
            b = wps[s + 1, :2]
            ab = b - a
            ab2 = max(float(np.dot(ab, ab)), 1e-9)
            t = float(np.clip(np.dot(pts[i, :2] - a, ab) / ab2, 0.0, 1.0))
            proj = a + t * ab
            d = float(np.linalg.norm(pts[i, :2] - proj))
            if d < best_d:
                best_d = d
                best_seg = s
        out[i] = straight_line_segment_vf(
            pts[i], wps[best_seg], wps[best_seg + 1], speed,
            chi_inf=chi_inf, k_path=k_path, altitude_gain=altitude_gain, vz_max=vz_max,
        )
    return out[0] if single else out


def circular_orbit_vf(
    pos: np.ndarray,
    center: np.ndarray | Sequence[float],
    radius: float,
    speed: float = 22.0,
    *,
    direction: int = 1,
    k_orbit: float = 2.5,
    altitude_gain: float = 0.4,
    vz_max: float = 5.0,
) -> np.ndarray:
    """원형 선회 벡터 필드 (Nelson et al. 2007 Eq. (17)).

    direction: +1 = 반시계(CCW), -1 = 시계(CW).
    """
    pts = np.asarray(pos, dtype=np.float64)
    single = pts.ndim == 1
    if single:
        pts = pts[None, :]
    c = np.asarray(center, dtype=np.float64)
    lam = 1.0 if direction >= 0 else -1.0

    dx = pts[:, 0] - c[0]
    dy = pts[:, 1] - c[1]
    d = np.hypot(dx, dy)
    gamma = np.arctan2(dy, dx)
    chi_d = gamma + lam * (0.5 * math.pi + np.arctan(k_orbit * (d - radius) / max(radius, 1e-6)))
    vel = _heading_to_vel(chi_d, pts[:, 2], float(c[2]), speed, altitude_gain=altitude_gain, vz_max=vz_max)
    return vel[0] if single else vel


def racetrack_vf(
    pos: np.ndarray,
    c1: np.ndarray | Sequence[float],
    c2: np.ndarray | Sequence[float],
    radius: float,
    speed: float = 22.0,
    *,
    direction: int = 1,
    chi_inf: float = math.pi * 0.48,
    k_path: float = 0.025,
    k_orbit: float = 2.5,
    altitude_gain: float = 0.4,
    vz_max: float = 5.0,
) -> np.ndarray:
    """4구간(2 직선 + 2 반원) C1 연속 폐경로 레이스트랙 벡터 필드.

    - c1, c2: 양 끝 반원 중심 [x, y, z]
    - radius: 선회 반경 [m]
    - direction: +1 = CCW, -1 = CW
    """
    pts = np.asarray(pos, dtype=np.float64)
    single = pts.ndim == 1
    if single:
        pts = pts[None, :]
    p1 = np.asarray(c1, dtype=np.float64)
    p2 = np.asarray(c2, dtype=np.float64)
    axis = p2[:2] - p1[:2]
    axis_len = float(np.linalg.norm(axis))
    if axis_len < 1e-6:
        return circular_orbit_vf(
            pos, p1, radius, speed, direction=direction, k_orbit=k_orbit, altitude_gain=altitude_gain, vz_max=vz_max
        )
    u = axis / axis_len
    n_left = np.array([-u[1], u[0]], dtype=np.float64)
    z_ref = 0.5 * (float(p1[2]) + float(p2[2]))
    ccw = direction >= 0

    # 직선 접선 구간 끝점 (CCW 기준: 우측(-n_left)은 c1->c2, 좌측(+n_left)은 c2->c1; CW는 반대)
    r_offset = radius * n_left
    s1_right = np.array([p1[0] - r_offset[0], p1[1] - r_offset[1], z_ref])
    s2_right = np.array([p2[0] - r_offset[0], p2[1] - r_offset[1], z_ref])
    s1_left = np.array([p1[0] + r_offset[0], p1[1] + r_offset[1], z_ref])
    s2_left = np.array([p2[0] + r_offset[0], p2[1] + r_offset[1], z_ref])

    out = np.zeros((pts.shape[0], 3), dtype=np.float64)
    for i in range(pts.shape[0]):
        rel1 = pts[i, :2] - p1[:2]
        s_along = float(np.dot(rel1, u))
        if s_along >= axis_len:
            # c2 반원 구간
            out[i] = circular_orbit_vf(
                pts[i], np.array([p2[0], p2[1], z_ref]), radius, speed,
                direction=direction, k_orbit=k_orbit, altitude_gain=altitude_gain, vz_max=vz_max,
            )
        elif s_along <= 0.0:
            # c1 반원 구간
            out[i] = circular_orbit_vf(
                pts[i], np.array([p1[0], p1[1], z_ref]), radius, speed,
                direction=direction, k_orbit=k_orbit, altitude_gain=altitude_gain, vz_max=vz_max,
            )
        else:
            # 중간 직선 구간: 좌/우 반평면으로 해당 직선 레그 선택
            lat = float(np.dot(rel1, n_left))
            if lat >= 0.0:
                a_pt, b_pt = (s2_left, s1_left) if ccw else (s1_left, s2_left)
            else:
                a_pt, b_pt = (s1_right, s2_right) if ccw else (s2_right, s1_right)
            out[i] = straight_line_segment_vf(
                pts[i], a_pt, b_pt, speed,
                chi_inf=chi_inf, k_path=k_path, altitude_gain=altitude_gain, vz_max=vz_max,
            )
    return out[0] if single else out

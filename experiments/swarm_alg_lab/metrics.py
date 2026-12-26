"""군집 알고리즘 정량 평가 지표 모듈.

- 안전성: 최소 이격 거리(min_sep_m), 기체 간 충돌 쌍 수(collisions), 장애물 충돌 수
- 군집 형성: 속도 정렬도(polarization Φ ∈ [0, 1]), 응집 반경(spread_m), 통신 연결 성분 수
- 경로 추종: 횡오차(mean_cte_m, max_cte_m), 선회 반경 오차(mean_rad_err_m, max_rad_err_m)
- 임무 할당: CBBA 수렴 라운드, 중복 할당 수, 중앙최적 대비 점수 비율
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import numpy as np

from .sim_env import Obstacle


def pairwise_distances(pos: np.ndarray) -> np.ndarray:
    """(N, N) 유클리드 거리 행렬 (대각선 = +inf)."""
    diff = pos[:, None, :] - pos[None, :, :]
    d = np.linalg.norm(diff, axis=2)
    np.fill_diagonal(d, np.inf)
    return d


def min_separation(pos: np.ndarray) -> float:
    """현재 스텝의 최소 기체 간 거리 [m]."""
    if pos.shape[0] < 2:
        return float("inf")
    return float(np.min(pairwise_distances(pos)))


def count_collisions(pos: np.ndarray, r_collision: float) -> int:
    """현재 스텝에서 dist < r_collision 인 고유 기체 쌍 수를 반환한다."""
    if pos.shape[0] < 2:
        return 0
    d = pairwise_distances(pos)
    return int(np.sum(np.triu(d < r_collision, 1)))


def count_obstacle_collisions(
    pos: np.ndarray,
    obstacles: Sequence[Obstacle],
    margin: float = 0.0,
) -> int:
    """현재 스텝에서 장애물 영역(radius + margin)을 침범한 기체-장애물 쌍 수를 반환한다."""
    if not obstacles or pos.shape[0] == 0:
        return 0
    hits = 0
    for obs in obstacles:
        if obs.spherical:
            d = np.linalg.norm(pos - obs.center[None, :], axis=1)
            hits += int(np.sum(d < (obs.radius + margin)))
        else:
            in_z = (pos[:, 2] >= obs.z_min - margin) & (pos[:, 2] <= obs.z_max + margin)
            d_xy = np.hypot(pos[:, 0] - obs.center[0], pos[:, 1] - obs.center[1])
            hits += int(np.sum(in_z & (d_xy < (obs.radius + margin))))
    return hits


def polarization(vel: np.ndarray) -> float:
    """속도 정렬도 Φ ∈ [0, 1]. 전 기체가 같은 방향으로 비행하면 1.0."""
    if vel.shape[0] == 0:
        return 0.0
    norms = np.linalg.norm(vel, axis=1, keepdims=True)
    unit = np.where(norms > 1e-9, vel / np.maximum(norms, 1e-9), 0.0)
    return float(np.linalg.norm(np.mean(unit, axis=0)))


def cohesion_spread(pos: np.ndarray) -> float:
    """군집 중심으로부터의 평균 거리(응집 반경, spread_m) [m]."""
    if pos.shape[0] == 0:
        return 0.0
    centroid = np.mean(pos, axis=0, keepdims=True)
    return float(np.mean(np.linalg.norm(pos - centroid, axis=1)))


def connected_components(adj: np.ndarray) -> int:
    """무방향 인접 행렬의 연결 성분 수를 반환한다."""
    n = adj.shape[0]
    visited = [False] * n
    comps = 0
    sym = adj | adj.T
    for start in range(n):
        if visited[start]:
            continue
        comps += 1
        stack = [start]
        visited[start] = True
        while stack:
            u = stack.pop()
            for v in np.flatnonzero(sym[u]):
                vi = int(v)
                if not visited[vi]:
                    visited[vi] = True
                    stack.append(vi)
    return comps


def line_cross_track_errors(
    pos_hist: np.ndarray,
    origin: np.ndarray,
    direction: np.ndarray,
) -> tuple[float, float]:
    """직선 경로에 대한 수평 횡오차 (mean_cte_m, max_cte_m).

    pos_hist: (T, N, 3) 또는 (T, 3)
    """
    pts = pos_hist.reshape(-1, 3)
    d_xy = np.asarray(direction[:2], dtype=np.float64)
    d_norm = np.linalg.norm(d_xy)
    q = d_xy / max(d_norm, 1e-9)
    rel = pts[:, :2] - np.asarray(origin[:2], dtype=np.float64)[None, :]
    # 2D 외적 크기 = 직선까지의 수직 거리
    cte = np.abs(rel[:, 0] * q[1] - rel[:, 1] * q[0])
    return float(np.mean(cte)), float(np.max(cte))


def orbit_radius_errors(
    pos_hist: np.ndarray,
    center: np.ndarray,
    radius: float,
) -> tuple[float, float]:
    """원형 선회 경로에 대한 반경 오차 (mean_rad_err_m, max_rad_err_m)."""
    pts = pos_hist.reshape(-1, 3)
    r = np.hypot(pts[:, 0] - center[0], pts[:, 1] - center[1])
    err = np.abs(r - radius)
    return float(np.mean(err)), float(np.max(err))


def racetrack_errors(
    pos_hist: np.ndarray,
    c1: np.ndarray,
    c2: np.ndarray,
    radius: float,
) -> tuple[float, float]:
    """레이스트랙 폐경로까지의 최단 수평 거리 오차 (mean_err_m, max_err_m).

    레이스트랙은 선분 [c1, c2]로부터 거리 radius에 있는 캡슐(stadium) 경계다.
    """
    pts = pos_hist.reshape(-1, 3)[:, :2]
    a = np.asarray(c1[:2], dtype=np.float64)
    b = np.asarray(c2[:2], dtype=np.float64)
    ab = b - a
    ab2 = float(np.dot(ab, ab))
    if ab2 < 1e-12:
        d_seg = np.linalg.norm(pts - a[None, :], axis=1)
    else:
        t = np.clip(np.sum((pts - a[None, :]) * ab[None, :], axis=1) / ab2, 0.0, 1.0)
        proj = a[None, :] + t[:, None] * ab[None, :]
        d_seg = np.linalg.norm(pts - proj, axis=1)
    err = np.abs(d_seg - radius)
    return float(np.mean(err)), float(np.max(err))


@dataclass
class TrajectorySummary:
    min_sep_m: float
    collisions: int
    obstacle_collisions: int
    final_polarization: float
    mean_tail_polarization: float
    final_spread_m: float
    final_components: int
    wall_ms: float

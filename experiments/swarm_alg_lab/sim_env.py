"""초경량 고정익 3D 비홀로노믹 군집 시뮬레이션 커널.

- 순수 Python 3.12 + NumPy (C++/Zenoh/DDS 무의존).
- 좌표계: ENU [m] (x=동, y=북, z=고도 상향).
- 고정익 운동학 제약: 최소/최대 수평 속도 [v_min, v_max], 최대 선회율 omega_max,
  최대 상승/하강률 vz_max, 최대 수평/수직 가속도 제한.
- 거리 기반 P2P 통신 그래프(R_comm, drop_rate, 시드 결정성) 지원.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import numpy as np


def wrap_pi(angle: np.ndarray | float) -> np.ndarray | float:
    """각도를 (-pi, pi] 범위로 정규화한다."""
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


@dataclass(frozen=True)
class FixedWingParams:
    v_min: float = 15.0          # 최소 수평 비행 속도 [m/s] (> 0)
    v_max: float = 30.0          # 최대 수평 비행 속도 [m/s]
    v_nom: float = 22.0          # 공칭 순항 속도 [m/s]
    omega_max: float = 0.65      # 최대 선회율 [rad/s] (~37.2 deg/s, R_min ~ 33.8 m @ 22 m/s)
    vz_max: float = 5.0          # 최대 상승/하강률 [m/s]
    a_max: float = 6.0           # 최대 수평 가속도 [m/s^2]
    az_max: float = 4.0          # 최대 수직 가속도 [m/s^2]
    r_collision: float = 12.0    # 충돌 판정 거리 [m]
    r_safe: float = 28.0         # 안전 이격 목표 거리 [m]
    dt: float = 0.1              # 시뮬레이션 스텝 [s]

    @property
    def min_turn_radius(self) -> float:
        return self.v_nom / self.omega_max


@dataclass(frozen=True)
class Obstacle:
    """3D 원통형/구형 장애물."""

    center: np.ndarray           # (3,) [x, y, z]
    radius: float                # 수평 반경 [m]
    z_min: float = -1e6          # 하한 고도 [m]
    z_max: float = 1e6           # 상한 고도 [m]
    spherical: bool = False      # True면 3D 구, False면 수직 원통


@dataclass
class SwarmState:
    pos: np.ndarray              # (N, 3) [x, y, z]
    heading: np.ndarray          # (N,) [rad]
    speed: np.ndarray            # (N,) [m/s]
    climb_rate: np.ndarray       # (N,) [m/s]
    time: float = 0.0

    @property
    def n(self) -> int:
        return int(self.pos.shape[0])

    @property
    def vel(self) -> np.ndarray:
        """(N, 3) 3D 속도 벡터 [vx, vy, vz]."""
        vx = self.speed * np.cos(self.heading)
        vy = self.speed * np.sin(self.heading)
        return np.column_stack((vx, vy, self.climb_rate))

    def copy(self) -> "SwarmState":
        return SwarmState(
            pos=self.pos.copy(),
            heading=self.heading.copy(),
            speed=self.speed.copy(),
            climb_rate=self.climb_rate.copy(),
            time=self.time,
        )


def make_state(
    pos: np.ndarray,
    heading: np.ndarray,
    speed: np.ndarray | float,
    climb_rate: np.ndarray | float = 0.0,
) -> SwarmState:
    p = np.asarray(pos, dtype=np.float64).copy()
    n = p.shape[0]
    h = np.asarray(heading, dtype=np.float64).reshape(n).copy()
    v = np.full(n, float(speed), dtype=np.float64) if np.isscalar(speed) else np.asarray(speed, dtype=np.float64).reshape(n).copy()
    vz = np.full(n, float(climb_rate), dtype=np.float64) if np.isscalar(climb_rate) else np.asarray(climb_rate, dtype=np.float64).reshape(n).copy()
    return SwarmState(pos=p, heading=h, speed=v, climb_rate=vz, time=0.0)


def step_fixed_wing(
    state: SwarmState,
    v_cmd: np.ndarray,
    params: FixedWingParams,
    dt: float | None = None,
) -> SwarmState:
    """목표 3D 속도 명령 v_cmd (N, 3)을 고정익 비홀로노믹 제약 하에서 1 스텝 적분한다."""
    h_dt = params.dt if dt is None else dt
    cmd = np.asarray(v_cmd, dtype=np.float64)

    vh_cmd = np.hypot(cmd[:, 0], cmd[:, 1])
    v_target = np.clip(vh_cmd, params.v_min, params.v_max)
    # 수평 명령 크기가 매우 작으면 현재 기수를 유지
    psi_target = np.where(vh_cmd > 1e-6, np.arctan2(cmd[:, 1], cmd[:, 0]), state.heading)
    vz_target = np.clip(cmd[:, 2], -params.vz_max, params.vz_max)

    dpsi = np.clip(wrap_pi(psi_target - state.heading), -params.omega_max * h_dt, params.omega_max * h_dt)
    dv = np.clip(v_target - state.speed, -params.a_max * h_dt, params.a_max * h_dt)
    dvz = np.clip(vz_target - state.climb_rate, -params.az_max * h_dt, params.az_max * h_dt)

    psi_next = wrap_pi(state.heading + dpsi)
    v_next = np.clip(state.speed + dv, params.v_min, params.v_max)
    vz_next = np.clip(state.climb_rate + dvz, -params.vz_max, params.vz_max)

    # 중점 적분(RK2)으로 선회 호(arc) 오차 최소화
    psi_mid = state.heading + 0.5 * dpsi
    v_mid = 0.5 * (state.speed + v_next)
    vz_mid = 0.5 * (state.climb_rate + vz_next)

    dx = v_mid * np.cos(psi_mid) * h_dt
    dy = v_mid * np.sin(psi_mid) * h_dt
    dz = vz_mid * h_dt

    pos_next = state.pos + np.column_stack((dx, dy, dz))
    return SwarmState(
        pos=pos_next,
        heading=psi_next,
        speed=v_next,
        climb_rate=vz_next,
        time=state.time + h_dt,
    )


@dataclass
class CommGraph:
    """거리 기반 P2P 통신 그래프 (시드 결정적 패킷 드롭 지원)."""

    r_comm: float = 400.0
    drop_rate: float = 0.0
    seed: int = 42
    _rng: np.random.Generator = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._rng = np.random.default_rng(self.seed)

    def adjacency(self, pos: np.ndarray) -> np.ndarray:
        """(N, N) bool 대칭 인접 행렬(자기 자신 제외)."""
        n = pos.shape[0]
        diff = pos[:, None, :] - pos[None, :, :]
        dist2 = np.sum(diff * diff, axis=2)
        adj = dist2 <= (self.r_comm * self.r_comm)
        np.fill_diagonal(adj, False)
        if self.drop_rate > 0.0:
            # 대칭 링크 드롭
            upper = self._rng.random((n, n)) >= self.drop_rate
            keep = np.triu(upper, 1)
            keep = keep | keep.T
            adj = adj & keep
        return adj


def topology_adjacency(n: int, kind: str) -> np.ndarray:
    """표준 테스트 토폴로지(complete, ring, chain, star)의 (N, N) 인접 행렬을 생성한다."""
    adj = np.zeros((n, n), dtype=bool)
    if kind == "complete":
        adj[:, :] = True
        np.fill_diagonal(adj, False)
    elif kind == "ring":
        for i in range(n):
            adj[i, (i + 1) % n] = True
            adj[(i + 1) % n, i] = True
    elif kind == "chain":
        for i in range(n - 1):
            adj[i, i + 1] = True
            adj[i + 1, i] = True
    elif kind == "star":
        for i in range(1, n):
            adj[0, i] = True
            adj[i, 0] = True
    else:
        raise ValueError(f"unknown topology: {kind!r}")
    return adj

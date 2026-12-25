"""한국형 하이브리드 통합 유도 (Hybrid ACS + APF + VFG) 및 안전 필터 조합.

근거 문헌:
  - Song, Y., Lim, S., Myung, H., Lee, H., Jeong, J., Lim, H., & Oh, H. (2023).
    "Swarm-based autonomous flight control for fixed-wing UAVs using augmented Cucker-Smale flocking,
     vector field guidance, and artificial potential fields."
    Expert Systems with Applications, 229, 120457.
    DOI: 10.1016/j.eswa.2023.120457
  - Lim, S.-H., Song, Y., Choi, J., Myung, H., Lim, H., & Oh, H. (2019).
    "Fixed-wing UAV swarm guidance using augmented Cucker-Smale flocking and vector field."
    Workshop on Research, Education and Development of Unmanned Aerial Systems (RED-UAS).
    DOI: 10.1109/REDUAS47371.2019.8999710
  - 정재휘 (Jung, J.-H., 2020, ADD).
    "쿠커-스메일 모델을 이용한 군집 비행체 편대 제어 및 충돌 회피."
    한국항공우주학회지(JKSAS), 48(8), 573-580.
    DOI: 10.5139/JKSAS.2020.48.8.573
  - Nelson et al. (2007) VFG (DOI: 10.1109/TRO.2007.898976)

구조:
  1) VFG (직선/다중경유점 · 원형 · 레이스트랙)가 군집의 공칭 임무 속도장 v_vfg 를 생성.
  2) 증강형 Cucker-Smale (선택적 ADD 마할라노비스 거리)가 v_vfg 를 기준 유도로 삼아
     군집 속도 정렬과 편대 간격(d0) 응집을 결합해 v_nom 을 산출.
  3) 선택 가능한 충돌 회피 안전 필터(기본 APF, 비교용 ORCA / CBF)가 v_nom 을 감싸
     기체 간 및 장애물 충돌 0건을 보장하는 최종 고정익 명령 v_cmd 를 산출.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
import numpy as np

from .collision_avoidance import CAParams, avoid_swarm
from .flocking_models import CuckerSmaleParams, cucker_smale_cmd
from .sim_env import FixedWingParams, Obstacle, SwarmState
from .vector_field import MultiWaypointVF, circular_orbit_vf, racetrack_vf


@dataclass
class HybridAcsVfgApf:
    """한국형 증강 Cucker-Smale + VFG + APF(또는 ORCA/CBF) 통합 군집 유도기."""

    vfg_mode: str = "orbit"  # "straight" | "orbit" | "racetrack"
    # straight 파라미터
    waypoints: np.ndarray | None = None
    loop_waypoints: bool = False
    # orbit 파라미터
    orbit_center: np.ndarray = field(default_factory=lambda: np.array([0.0, 0.0, 500.0]))
    orbit_radius: float = 220.0
    # racetrack 파라미터
    racetrack_c1: np.ndarray = field(default_factory=lambda: np.array([-250.0, 0.0, 500.0]))
    racetrack_c2: np.ndarray = field(default_factory=lambda: np.array([250.0, 0.0, 500.0]))
    racetrack_radius: float = 160.0
    direction: int = 1  # +1 CCW, -1 CW
    # VFG / ACS / CA 파라미터
    k_path: float = 0.025
    k_orbit: float = 2.5
    cs_params: CuckerSmaleParams = field(
        default_factory=lambda: CuckerSmaleParams(
            H=2.4,
            sigma=130.0,
            beta=0.35,
            augmented=True,
            d0=65.0,
            k_pos=0.06,
            mahalanobis=False,
            k_nav=1.15,
        )
    )
    safety_filter: str = "apf"  # "apf" | "orca" | "cbf" | "none"
    ca_params: CAParams = field(default_factory=CAParams)
    _mw_vf: MultiWaypointVF | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.vfg_mode == "straight":
            if self.waypoints is None:
                self.waypoints = np.array([[0.0, 0.0, 500.0], [1500.0, 0.0, 500.0]], dtype=np.float64)
            self._mw_vf = MultiWaypointVF(
                waypoints=self.waypoints,
                k_path=self.k_path,
                loop=self.loop_waypoints,
            )

    def reset(self, n_agents: int) -> None:
        if self._mw_vf is not None:
            self._mw_vf.reset(n_agents)

    def vfg_velocity(self, state: SwarmState, params: FixedWingParams) -> np.ndarray:
        mode = self.vfg_mode.lower()
        if mode == "straight":
            assert self._mw_vf is not None
            self._mw_vf.speed = params.v_nom
            self._mw_vf.vz_max = params.vz_max
            return self._mw_vf.velocity(state.pos)
        if mode == "orbit":
            return circular_orbit_vf(
                state.pos,
                self.orbit_center,
                self.orbit_radius,
                params.v_nom,
                direction=self.direction,
                k_orbit=self.k_orbit,
                vz_max=params.vz_max,
            )
        if mode == "racetrack":
            return racetrack_vf(
                state.pos,
                self.racetrack_c1,
                self.racetrack_c2,
                self.racetrack_radius,
                params.v_nom,
                direction=self.direction,
                k_path=self.k_path,
                k_orbit=self.k_orbit,
                vz_max=params.vz_max,
            )
        raise ValueError(f"unknown vfg_mode: {self.vfg_mode!r}")

    def compute_cmd(
        self,
        state: SwarmState,
        adj: np.ndarray,
        obstacles: Sequence[Obstacle],
        params: FixedWingParams,
    ) -> np.ndarray:
        """1) VFG 기준 유도 → 2) 증강 C-S 편대·정렬 → 3) 안전 필터(APF/ORCA/CBF) 적용."""
        v_vfg = self.vfg_velocity(state, params)
        v_nom = cucker_smale_cmd(state, adj, params, v_ref=v_vfg, cs=self.cs_params)
        return avoid_swarm(
            state,
            v_nom,
            adj,
            obstacles,
            params,
            method=self.safety_filter,
            ca_params=self.ca_params,
        )

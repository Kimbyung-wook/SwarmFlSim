"""트랙 A 단위·통합 시험: 커널·충돌회피 3종·VFG 3종·Flocking 4종·한국형 Hybrid ACS+APF+VFG."""
from __future__ import annotations

import math
import time
import numpy as np
import pytest

from experiments.swarm_alg_lab.collision_avoidance import CAParams, avoid_swarm
from experiments.swarm_alg_lab.flocking_models import (
    CuckerSmaleParams,
    OlfatiSaberParams,
    ReynoldsParams,
    cucker_smale_cmd,
    olfati_saber_cmd,
    reynolds_flocking_cmd,
)
from experiments.swarm_alg_lab.hybrid_acs import HybridAcsVfgApf
from experiments.swarm_alg_lab.metrics import (
    cohesion_spread,
    connected_components,
    count_collisions,
    count_obstacle_collisions,
    line_cross_track_errors,
    min_separation,
    orbit_radius_errors,
    polarization,
    racetrack_errors,
)
from experiments.swarm_alg_lab.sim_env import (
    CommGraph,
    FixedWingParams,
    Obstacle,
    make_state,
    step_fixed_wing,
    wrap_pi,
)
from experiments.swarm_alg_lab.vector_field import (
    MultiWaypointVF,
    circular_orbit_vf,
    racetrack_vf,
    straight_line_segment_vf,
)


# ---------------------------------------------------------------------------
# 1. 초경량 고정익 커널 성능·운동학 제약·결정성
# ---------------------------------------------------------------------------

def test_kernel_speed_kinematics_and_determinism():
    params = FixedWingParams()
    rng = np.random.default_rng(101)
    n = 50
    pos = np.column_stack((rng.uniform(-300, 300, n), rng.uniform(-300, 300, n), np.full(n, 500.0)))
    hdg = rng.uniform(-math.pi, math.pi, n)
    st1 = make_state(pos, hdg, params.v_nom)
    st2 = st1.copy()

    g1 = CommGraph(r_comm=400.0, drop_rate=0.1, seed=777)
    g2 = CommGraph(r_comm=400.0, drop_rate=0.1, seed=777)

    v_cmd = np.tile(np.array([params.v_max * 1.5, 0.0, 12.0]), (n, 1))
    t0 = time.perf_counter()
    for _ in range(1200):  # 120 s @ dt=0.1 s
        a1 = g1.adjacency(st1.pos)
        a2 = g2.adjacency(st2.pos)
        assert np.array_equal(a1, a2)
        prev_hdg = st1.heading.copy()
        st1 = step_fixed_wing(st1, v_cmd, params)
        st2 = step_fixed_wing(st2, v_cmd, params)
        dpsi = np.abs(wrap_pi(st1.heading - prev_hdg))
        assert np.all(dpsi <= params.omega_max * params.dt + 1e-9)
        assert np.all((st1.speed >= params.v_min - 1e-9) & (st1.speed <= params.v_max + 1e-9))
        assert np.all(np.abs(st1.climb_rate) <= params.vz_max + 1e-9)
    elapsed = time.perf_counter() - t0
    assert np.array_equal(st1.pos, st2.pos)
    assert elapsed < 1.0, f"50기 120s 커널 실행이 1s 초과: {elapsed:.3f}s"
    print(f"\n[Kernel 50-UAV 120s] elapsed={elapsed*1000:.1f} ms, deterministic=True")


# ---------------------------------------------------------------------------
# 2. 충돌 회피 3종(ORCA, 3D APF+접선, CBF QP) × 고정익 V_min>0 대향 교차 + Flocking
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("method", ["orca", "apf", "cbf"])
def test_ca_fixed_wing_head_on_crossing_and_flocking_merge(method: str):
    """고정익 최소 속도(V_min=15>0) 대향 교차 + Flocking 합류: 충돌 0건 + 정렬도 Φ > 0.85."""
    params = FixedWingParams()
    ca = CAParams()
    # 좌측 6기(동향 heading=0)와 우측 6기(서향 heading=pi)가 동일 y라인·동일 고도로 정면 대향 배치
    ys = np.array([-150.0, -90.0, -30.0, 30.0, 90.0, 150.0])
    left_pos = np.column_stack((np.full(6, -280.0), ys, np.full(6, 500.0)))
    right_pos = np.column_stack((np.full(6, 280.0), ys, np.full(6, 500.0)))
    pos0 = np.vstack((left_pos, right_pos))
    hdg0 = np.concatenate((np.zeros(6), np.full(6, math.pi)))
    state = make_state(pos0, hdg0, params.v_nom)

    graph = CommGraph(r_comm=450.0, drop_rate=0.0, seed=42)
    cs_p = CuckerSmaleParams(H=2.2, sigma=180.0, beta=0.3, augmented=True, d0=70.0, k_pos=0.05, k_nav=0.55)
    v_cruise = np.array([params.v_nom, 0.0, 0.0])

    min_sep = float("inf")
    total_cols = 0
    tail_pols: list[float] = []

    steps = 550  # 55 s
    for step in range(steps):
        adj = graph.adjacency(state.pos)
        if step < 180:
            # 1단계(0~18s): 정면 대향 교차(좌측은 +x, 우측은 -x로 정면 돌진) + 군집 상호작용
            v_ref = np.vstack((
                np.tile(np.array([params.v_nom, 0.0, 0.0]), (6, 1)),
                np.tile(np.array([-params.v_nom, 0.0, 0.0]), (6, 1)),
            ))
            # 각 진영 내부 Flocking + 대향 교차 통과
            sub_adj = adj.copy()
            sub_adj[:6, 6:] = False
            sub_adj[6:, :6] = False
            v_nom = cucker_smale_cmd(state, sub_adj, params, v_ref=v_ref, cs=cs_p)
        else:
            # 2단계(18~55s): 교차 통과 후 전체 12기 단일 군집 합류·정렬(Olfati-Saber/ACS)
            v_nom = cucker_smale_cmd(state, adj, params, v_ref=v_cruise, cs=cs_p)

        # 전 기체(통신 범위 내 대향 기체 포함)에 충돌 회피 안전 필터 적용
        v_safe = avoid_swarm(state, v_nom, adj=None, obstacles=[], params=params, method=method, ca_params=ca)
        state = step_fixed_wing(state, v_safe, params)

        ms = min_separation(state.pos)
        if ms < min_sep:
            min_sep = ms
        total_cols += count_collisions(state.pos, params.r_collision)
        if step >= steps - 80:
            tail_pols.append(polarization(state.vel))

    final_pol = polarization(state.vel)
    mean_tail_pol = float(np.mean(tail_pols))
    spread = cohesion_spread(state.pos)
    comps = connected_components(graph.adjacency(state.pos))

    print(
        f"\n[Head-On + Merge | {method.upper()}] min_sep={min_sep:.2f} m, collisions={total_cols}, "
        f"pol={final_pol:.4f} (tail={mean_tail_pol:.4f}), spread={spread:.1f} m, comps={comps}"
    )
    assert total_cols == 0, f"{method}: 대향 교차 충돌 발생 ({total_cols}건, min_sep={min_sep:.2f} m)"
    assert min_sep >= params.r_collision, f"{method}: min_sep={min_sep:.2f} < {params.r_collision}"
    assert mean_tail_pol > 0.85, f"{method}: 정렬도 미달 ({mean_tail_pol:.4f} <= 0.85)"
    assert spread < 360.0, f"{method}: 응집 반경 과다 ({spread:.1f} m)"


@pytest.mark.parametrize("method", ["orca", "apf", "cbf"])
def test_ca_flocking_obstacle_avoidance(method: str):
    """10기 고정익 Flocking + 원통 장애물 2기 회피: 기체·장애물 충돌 0건 + 정렬도 > 0.85."""
    params = FixedWingParams()
    ca = CAParams()
    xs = np.array([-360.0, -300.0])
    ys = np.array([-120.0, -60.0, 0.0, 60.0, 120.0])
    gx, gy = np.meshgrid(xs, ys)
    pos0 = np.column_stack((gx.ravel(), gy.ravel(), np.full(10, 500.0)))
    state = make_state(pos0, np.zeros(10), params.v_nom)

    obstacles = [
        Obstacle(center=np.array([0.0, -25.0, 500.0]), radius=55.0, z_min=0.0, z_max=1000.0),
        Obstacle(center=np.array([220.0, 60.0, 500.0]), radius=50.0, z_min=0.0, z_max=1000.0),
    ]
    graph = CommGraph(r_comm=450.0, drop_rate=0.0, seed=7)
    op = OlfatiSaberParams(d=65.0, r_factor=2.5, c1_alpha=1.2, c2_alpha=1.8, c2_gamma=1.1)
    v_ref = np.array([params.v_nom, 0.0, 0.0])

    min_sep = float("inf")
    uav_cols = 0
    obs_cols = 0
    for _ in range(450):  # 45 s
        adj = graph.adjacency(state.pos)
        v_nom = olfati_saber_cmd(state, adj, params, v_ref=v_ref, op=op)
        v_safe = avoid_swarm(state, v_nom, adj=None, obstacles=obstacles, params=params, method=method, ca_params=ca)
        state = step_fixed_wing(state, v_safe, params)
        min_sep = min(min_sep, min_separation(state.pos))
        uav_cols += count_collisions(state.pos, params.r_collision)
        obs_cols += count_obstacle_collisions(state.pos, obstacles)

    pol = polarization(state.vel)
    spread = cohesion_spread(state.pos)
    print(
        f"\n[Obstacle + Olfati-Saber | {method.upper()}] min_sep={min_sep:.2f} m, "
        f"uav_cols={uav_cols}, obs_cols={obs_cols}, pol={pol:.4f}, spread={spread:.1f} m"
    )
    assert uav_cols == 0
    assert obs_cols == 0
    assert pol > 0.85
    assert float(np.mean(state.pos[:, 0])) > 450.0  # 장애물 통과 후 전진 확인


# ---------------------------------------------------------------------------
# 3. 벡터 필드 유도 3종 (Nelson et al. 2007)
# ---------------------------------------------------------------------------

def test_vfg_straight_line_and_multi_waypoint():
    params = FixedWingParams()
    # 단일 직선 수렴 오차
    start = np.array([0.0, 0.0, 500.0])
    end = np.array([1500.0, 0.0, 500.0])
    state = make_state(np.array([[0.0, 120.0, 460.0]]), np.array([-0.5]), params.v_nom)
    hist = []
    for _ in range(350):  # 35 s
        v_cmd = straight_line_segment_vf(state.pos, start, end, params.v_nom)
        state = step_fixed_wing(state, v_cmd, params)
        hist.append(state.pos.copy())
    hist_arr = np.array(hist)
    mean_cte, max_cte = line_cross_track_errors(hist_arr[-120:], start, end - start)
    z_err = float(np.max(np.abs(hist_arr[-120:, 0, 2] - 500.0)))
    print(f"\n[VFG Straight] tail_mean_cte={mean_cte:.3f} m, tail_max_cte={max_cte:.3f} m, z_err={z_err:.3f} m")
    assert mean_cte < 1.5
    assert max_cte < 3.0
    assert z_err < 1.0

    # 다중 경유점 반평면 전환
    wps = np.array([
        [0.0, 0.0, 500.0],
        [400.0, 0.0, 500.0],
        [400.0, 400.0, 520.0],
        [0.0, 400.0, 500.0],
    ])
    mw = MultiWaypointVF(waypoints=wps, speed=params.v_nom, loop=False)
    mw.reset(1)
    st = make_state(np.array([[0.0, -50.0, 500.0]]), np.array([0.3]), params.v_nom)
    for _ in range(550):
        st = step_fixed_wing(st, mw.velocity(st.pos), params)
    assert int(mw._seg_idx[0]) == 2  # 마지막 구간(wp2->wp3) 전환 도달
    assert st.pos[0, 1] > 370.0


@pytest.mark.parametrize("direction", [1, -1])
def test_vfg_circular_orbit_cw_ccw(direction: int):
    params = FixedWingParams()
    center = np.array([0.0, 0.0, 500.0])
    radius = 200.0
    state = make_state(np.array([[340.0, -80.0, 470.0]]), np.array([1.2 if direction > 0 else -1.2]), params.v_nom)
    hist = []
    for _ in range(500):  # 50 s
        v_cmd = circular_orbit_vf(state.pos, center, radius, params.v_nom, direction=direction)
        state = step_fixed_wing(state, v_cmd, params)
        hist.append(state.pos.copy())
    hist_arr = np.array(hist)
    mean_err, max_err = orbit_radius_errors(hist_arr[-200:], center, radius)
    # 회전 방향 부호 검증: r x v 의 z성분 부호가 direction과 일치
    rel = hist_arr[-1, 0, :2] - center[:2]
    vel_xy = state.vel[0, :2]
    cross_z = float(rel[0] * vel_xy[1] - rel[1] * vel_xy[0])
    label = "CCW" if direction > 0 else "CW"
    print(f"\n[VFG Orbit {label}] mean_rad_err={mean_err:.3f} m, max_rad_err={max_err:.3f} m")
    assert mean_err < 2.0
    assert max_err < 4.0
    assert (cross_z > 0.0) == (direction > 0)


@pytest.mark.parametrize("direction", [1, -1])
def test_vfg_racetrack_4segment(direction: int):
    params = FixedWingParams()
    c1 = np.array([-220.0, 0.0, 500.0])
    c2 = np.array([220.0, 0.0, 500.0])
    radius = 150.0
    state = make_state(np.array([[0.0, -260.0, 500.0]]), np.array([0.0 if direction > 0 else math.pi]), params.v_nom)
    hist = []
    for _ in range(1150):  # 115 s (1바퀴 1822m / 22m/s ≈ 83s 이상)
        v_cmd = racetrack_vf(state.pos, c1, c2, radius, params.v_nom, direction=direction)
        state = step_fixed_wing(state, v_cmd, params)
        hist.append(state.pos.copy())
    hist_arr = np.array(hist)
    mean_err, max_err = racetrack_errors(hist_arr[-860:], c1, c2, radius)
    xs = hist_arr[-860:, 0, 0]
    ys = hist_arr[-860:, 0, 1]
    label = "CCW" if direction > 0 else "CW"
    print(f"\n[VFG Racetrack {label}] mean_err={mean_err:.3f} m, max_err={max_err:.3f} m")
    assert mean_err < 3.5
    assert max_err < 10.0
    # 양 끝 반원(c1, c2) 및 상하 직선 레그 모두 통과 확인
    assert float(np.min(xs)) < -300.0 and float(np.max(xs)) > 300.0
    assert float(np.min(ys)) < -120.0 and float(np.max(ys)) > 120.0


# ---------------------------------------------------------------------------
# 4. Flocking 4종 비교 (Reynolds, Olfati-Saber, Cucker-Smale, ADD 마할라노비스)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("model", ["reynolds", "olfati_saber", "cucker_smale", "add_mahalanobis"])
def test_flocking_models_convergence_and_safety(model: str):
    params = FixedWingParams()
    rng = np.random.default_rng(2026)
    n = 12
    # 초기 분산 배치(최소 이격 >= 35 m 보장) + 무작위 기수
    grid_x, grid_y = np.meshgrid(np.linspace(-150, 150, 4), np.linspace(-100, 100, 3))
    pos0 = np.column_stack((
        grid_x.ravel() + rng.uniform(-12, 12, n),
        grid_y.ravel() + rng.uniform(-12, 12, n),
        np.full(n, 500.0),
    ))
    hdg0 = rng.uniform(-math.pi, math.pi, n)
    state = make_state(pos0, hdg0, params.v_nom)

    graph = CommGraph(r_comm=450.0, drop_rate=0.0, seed=12)
    v_ref = np.array([params.v_nom, 0.0, 0.0])
    min_sep = float("inf")
    cols = 0

    for _ in range(350):  # 35 s
        adj = graph.adjacency(state.pos)
        if model == "reynolds":
            v_nom = reynolds_flocking_cmd(state, adj, params, v_ref=v_ref, rp=ReynoldsParams())
        elif model == "olfati_saber":
            v_nom = olfati_saber_cmd(state, adj, params, v_ref=v_ref, op=OlfatiSaberParams())
        elif model == "cucker_smale":
            v_nom = cucker_smale_cmd(state, adj, params, v_ref=v_ref, cs=CuckerSmaleParams(mahalanobis=False))
        else:
            v_nom = cucker_smale_cmd(state, adj, params, v_ref=v_ref, cs=CuckerSmaleParams(mahalanobis=True))
        v_safe = avoid_swarm(state, v_nom, adj=adj, obstacles=[], params=params, method="apf")
        state = step_fixed_wing(state, v_safe, params)
        min_sep = min(min_sep, min_separation(state.pos))
        cols += count_collisions(state.pos, params.r_collision)

    pol = polarization(state.vel)
    spread = cohesion_spread(state.pos)
    print(f"\n[Flocking | {model}] min_sep={min_sep:.2f} m, cols={cols}, pol={pol:.4f}, spread={spread:.1f} m")
    assert cols == 0
    assert pol > 0.90
    assert spread < 260.0


# ---------------------------------------------------------------------------
# 5. 한국형 하이브리드 통합 유도 (Hybrid ACS + APF/ORCA/CBF + VFG + ADD 마할라노비스)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "vfg_mode,mahalanobis,safety_filter",
    [
        ("straight", False, "apf"),
        ("orbit", False, "apf"),
        ("racetrack", False, "apf"),
        ("orbit", True, "apf"),       # ADD 마할라노비스 거리 활성화
        ("orbit", False, "orca"),     # ORCA 안전 필터 조합
        ("orbit", False, "cbf"),      # CBF 안전 필터 조합
    ],
)
def test_hybrid_acs_vfg_apf_variants(vfg_mode: str, mahalanobis: bool, safety_filter: str):
    params = FixedWingParams()
    n = 10
    gx, gy = np.meshgrid(np.linspace(-140, 140, 5), np.linspace(-50, 50, 2))
    if vfg_mode == "straight":
        pos0 = np.column_stack((gx.ravel() - 250.0, gy.ravel() + 90.0, np.full(n, 500.0)))
        obstacles = [Obstacle(center=np.array([150.0, 0.0, 500.0]), radius=50.0, z_min=0.0, z_max=1000.0)]
    elif vfg_mode == "orbit":
        pos0 = np.column_stack((gx.ravel() + 260.0, gy.ravel() - 60.0, np.full(n, 500.0)))
        obstacles = [Obstacle(center=np.array([0.0, 0.0, 500.0]), radius=60.0, z_min=0.0, z_max=1000.0)]
    else:
        pos0 = np.column_stack((gx.ravel(), gy.ravel() - 220.0, np.full(n, 500.0)))
        obstacles = [Obstacle(center=np.array([0.0, 0.0, 500.0]), radius=50.0, z_min=0.0, z_max=1000.0)]

    state = make_state(pos0, np.zeros(n), params.v_nom)
    graph = CommGraph(r_comm=500.0, drop_rate=0.0, seed=99)

    cs_p = CuckerSmaleParams(
        H=2.4, sigma=130.0, beta=0.35, augmented=True, d0=65.0, k_pos=0.055,
        mahalanobis=mahalanobis, k_nav=1.2,
    )
    ctrl = HybridAcsVfgApf(
        vfg_mode=vfg_mode,
        waypoints=np.array([[-300.0, 0.0, 500.0], [1200.0, 0.0, 500.0]]),
        orbit_center=np.array([0.0, 0.0, 500.0]),
        orbit_radius=220.0,
        racetrack_c1=np.array([-240.0, 0.0, 500.0]),
        racetrack_c2=np.array([240.0, 0.0, 500.0]),
        racetrack_radius=160.0,
        direction=1,
        cs_params=cs_p,
        safety_filter=safety_filter,
    )
    ctrl.reset(n)

    min_sep = float("inf")
    uav_cols = 0
    obs_cols = 0
    tail_pos: list[np.ndarray] = []

    steps = 550  # 55 s
    for step in range(steps):
        adj = graph.adjacency(state.pos)
        v_cmd = ctrl.compute_cmd(state, adj, obstacles, params)
        state = step_fixed_wing(state, v_cmd, params)
        min_sep = min(min_sep, min_separation(state.pos))
        uav_cols += count_collisions(state.pos, params.r_collision)
        obs_cols += count_obstacle_collisions(state.pos, obstacles)
        if step >= steps - 150:
            tail_pos.append(state.pos.copy())

    tail_arr = np.array(tail_pos)
    pol = polarization(state.vel)
    spread = cohesion_spread(state.pos)

    if vfg_mode == "straight":
        m_err, _ = line_cross_track_errors(tail_arr, np.array([-300.0, 0.0, 500.0]), np.array([1500.0, 0.0, 0.0]))
    elif vfg_mode == "orbit":
        m_err, _ = orbit_radius_errors(tail_arr, np.array([0.0, 0.0, 500.0]), 220.0)
    else:
        m_err, _ = racetrack_errors(tail_arr, np.array([-240.0, 0.0, 500.0]), np.array([240.0, 0.0, 500.0]), 160.0)

    print(
        f"\n[Hybrid ACS | mode={vfg_mode} maha={mahalanobis} ca={safety_filter}] "
        f"min_sep={min_sep:.2f} m, uav_cols={uav_cols}, obs_cols={obs_cols}, "
        f"path_err={m_err:.2f} m, pol={pol:.4f}, spread={spread:.1f} m"
    )
    assert uav_cols == 0
    assert obs_cols == 0
    assert min_sep >= params.r_collision
    # 편대 폭(10기, d0=65 m)을 감안한 경로/궤도 추종 수렴 확인
    assert m_err < 65.0
    if vfg_mode == "straight":
        assert pol > 0.90

"""경량 군집 알고리즘 실험실 4대 비교 벤치마크 실행기.

사용법:
  python experiments/swarm_alg_lab/run_benchmarks.py [--json out.json]

4대 벤치마크:
  1) CBBA 토폴로지(complete/ring/chain)·링크 단절/복구(partitioned->ring)
  2) 고정익(V_min>0) 대향 교차(12기) 및 장애물 2기 회피(10기) × 충돌회피 3종(ORCA·APF·CBF)
  3) Flocking 4종(Reynolds·Olfati-Saber·Cucker-Smale·ADD 마할라노비스) + VFG 3종(직선·원형·레이스트랙)
  4) 한국형 Hybrid ACS+APF+VFG (직선/원형/레이스트랙 × ADD 마할라노비스 × 안전필터 3종)
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
import time
import numpy as np

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from experiments.swarm_alg_lab.cbba import (  # noqa: E402
    CbbaAgent,
    CbbaSolver,
    CbbaTask,
    centralized_greedy_baseline,
    centralized_optimal_score,
    make_topology,
    optimality_ratio,
    run_cbba,
)
from experiments.swarm_alg_lab.collision_avoidance import CAParams, avoid_swarm  # noqa: E402
from experiments.swarm_alg_lab.flocking_models import (  # noqa: E402
    CuckerSmaleParams,
    OlfatiSaberParams,
    ReynoldsParams,
    cucker_smale_cmd,
    olfati_saber_cmd,
    reynolds_flocking_cmd,
)
from experiments.swarm_alg_lab.hybrid_acs import HybridAcsVfgApf  # noqa: E402
from experiments.swarm_alg_lab.metrics import (  # noqa: E402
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
from experiments.swarm_alg_lab.sim_env import (  # noqa: E402
    CommGraph,
    FixedWingParams,
    Obstacle,
    make_state,
    step_fixed_wing,
)
from experiments.swarm_alg_lab.vector_field import (  # noqa: E402
    circular_orbit_vf,
    racetrack_vf,
    straight_line_segment_vf,
)


def _cbba_scenario(n_agents: int, n_tasks: int, seed: int) -> tuple[list[CbbaAgent], list[CbbaTask]]:
    rng = np.random.default_rng(seed)
    agents = [
        CbbaAgent(
            agent_id=i,
            pos=(float(rng.uniform(0, 1000)), float(rng.uniform(0, 1000))),
            speed=25.0,
            max_bundle=3,
            name=f"uav-{i:03d}",
        )
        for i in range(n_agents)
    ]
    tasks = [
        CbbaTask(
            task_id=j,
            pos=(float(rng.uniform(0, 1000)), float(rng.uniform(0, 1000))),
            reward=float(rng.uniform(60, 150)),
            discount=0.99,
            name=f"tgt-{j:03d}",
        )
        for j in range(n_tasks)
    ]
    return agents, tasks


def bench_cbba() -> list[dict]:
    rows: list[dict] = []
    seeds = list(range(10))
    for n_ag, n_tk, do_opt in ((4, 6, True), (8, 16, False)):
        for topo in ("complete", "ring", "chain"):
            rounds_l, dups_l, greedy_r, opt_r = [], [], [], []
            adj = make_topology(n_ag, topo)
            for sd in seeds:
                ag, tk = _cbba_scenario(n_ag, n_tk, 100 + sd)
                res = run_cbba(ag, tk, adj=adj)
                rounds_l.append(res.rounds)
                dups_l.append(res.duplicate_count)
                _, g_sc = centralized_greedy_baseline(ag, tk)
                greedy_r.append(optimality_ratio(res.total_score, g_sc))
                if do_opt:
                    o_sc = centralized_optimal_score(ag, tk)
                    opt_r.append(optimality_ratio(res.total_score, o_sc))
            rows.append({
                "scenario": f"{topo} (N={n_ag}, M={n_tk})",
                "mean_rounds": round(float(np.mean(rounds_l)), 2),
                "max_rounds": int(np.max(rounds_l)),
                "dup_total": int(np.sum(dups_l)),
                "greedy_ratio": round(float(np.mean(greedy_r)), 4),
                "opt_ratio": round(float(np.mean(opt_r)), 4) if opt_r else None,
            })

    # 링크 단절 -> 복구 재합의 (N=8, M=16)
    cut_dups, rec_dups, rec_rounds, greedy_r = [], [], [], []
    adj_cut = make_topology(8, "partitioned")
    adj_rec = make_topology(8, "ring")
    for sd in seeds:
        ag, tk = _cbba_scenario(8, 16, 100 + sd)
        solver = CbbaSolver(ag, tk)
        r_cut = solver.run(adj_cut)
        r_rec = solver.replan(adj_rec)
        cut_dups.append(r_cut.duplicate_count)
        rec_dups.append(r_rec.duplicate_count)
        rec_rounds.append(r_rec.rounds)
        _, g_sc = centralized_greedy_baseline(ag, tk)
        greedy_r.append(optimality_ratio(r_rec.total_score, g_sc))
    rows.append({
        "scenario": "partitioned -> ring (N=8, M=16)",
        "mean_rounds": round(float(np.mean(rec_rounds)), 2),
        "max_rounds": int(np.max(rec_rounds)),
        "cut_mean_dup": round(float(np.mean(cut_dups)), 1),
        "dup_total": int(np.sum(rec_dups)),
        "greedy_ratio": round(float(np.mean(greedy_r)), 4),
        "opt_ratio": None,
    })
    return rows


def bench_collision_avoidance() -> list[dict]:
    params = FixedWingParams()
    ca = CAParams()
    rows: list[dict] = []

    # 2-A) 12기 고정익(V_min=15>0) 대향 교차 + Flocking 합류
    ys = np.array([-150.0, -90.0, -30.0, 30.0, 90.0, 150.0])
    pos0_ho = np.vstack((
        np.column_stack((np.full(6, -280.0), ys, np.full(6, 500.0))),
        np.column_stack((np.full(6, 280.0), ys, np.full(6, 500.0))),
    ))
    hdg0_ho = np.concatenate((np.zeros(6), np.full(6, math.pi)))
    cs_p = CuckerSmaleParams(H=2.2, sigma=180.0, beta=0.3, augmented=True, d0=70.0, k_pos=0.05, k_nav=0.55)
    v_cruise = np.array([params.v_nom, 0.0, 0.0])

    for method in ("orca", "apf", "cbf"):
        state = make_state(pos0_ho, hdg0_ho, params.v_nom)
        graph = CommGraph(r_comm=450.0, drop_rate=0.0, seed=42)
        min_sep = float("inf")
        uav_cols = 0
        tail_pol: list[float] = []
        t0 = time.perf_counter()
        for step in range(550):
            adj = graph.adjacency(state.pos)
            if step < 180:
                v_ref = np.vstack((
                    np.tile(np.array([params.v_nom, 0.0, 0.0]), (6, 1)),
                    np.tile(np.array([-params.v_nom, 0.0, 0.0]), (6, 1)),
                ))
                sub_adj = adj.copy()
                sub_adj[:6, 6:] = False
                sub_adj[6:, :6] = False
                v_nom = cucker_smale_cmd(state, sub_adj, params, v_ref=v_ref, cs=cs_p)
            else:
                v_nom = cucker_smale_cmd(state, adj, params, v_ref=v_cruise, cs=cs_p)
            v_safe = avoid_swarm(state, v_nom, adj=None, obstacles=[], params=params, method=method, ca_params=ca)
            state = step_fixed_wing(state, v_safe, params)
            min_sep = min(min_sep, min_separation(state.pos))
            uav_cols += count_collisions(state.pos, params.r_collision)
            if step >= 470:
                tail_pol.append(polarization(state.vel))
        wall_ms = (time.perf_counter() - t0) * 1000.0
        rows.append({
            "scenario": "Head-On + Merge (12 UAV)",
            "method": method.upper(),
            "min_sep_m": round(min_sep, 2),
            "uav_cols": uav_cols,
            "obs_cols": 0,
            "pol": round(float(np.mean(tail_pol)), 4),
            "spread_m": round(cohesion_spread(state.pos), 1),
            "comps": connected_components(graph.adjacency(state.pos)),
            "wall_ms": round(wall_ms, 1),
        })

    # 2-B) 10기 Olfati-Saber Flocking + 원통 장애물 2기 회피
    gx, gy = np.meshgrid(np.array([-360.0, -300.0]), np.array([-120.0, -60.0, 0.0, 60.0, 120.0]))
    pos0_obs = np.column_stack((gx.ravel(), gy.ravel(), np.full(10, 500.0)))
    obstacles = [
        Obstacle(center=np.array([0.0, -25.0, 500.0]), radius=55.0, z_min=0.0, z_max=1000.0),
        Obstacle(center=np.array([220.0, 60.0, 500.0]), radius=50.0, z_min=0.0, z_max=1000.0),
    ]
    op = OlfatiSaberParams(d=65.0, r_factor=2.5, c1_alpha=1.2, c2_alpha=1.8, c2_gamma=1.1)

    for method in ("orca", "apf", "cbf"):
        state = make_state(pos0_obs, np.zeros(10), params.v_nom)
        graph = CommGraph(r_comm=450.0, drop_rate=0.0, seed=7)
        min_sep = float("inf")
        uav_cols = 0
        obs_cols = 0
        t0 = time.perf_counter()
        for _ in range(450):
            adj = graph.adjacency(state.pos)
            v_nom = olfati_saber_cmd(state, adj, params, v_ref=v_cruise, op=op)
            v_safe = avoid_swarm(state, v_nom, adj=None, obstacles=obstacles, params=params, method=method, ca_params=ca)
            state = step_fixed_wing(state, v_safe, params)
            min_sep = min(min_sep, min_separation(state.pos))
            uav_cols += count_collisions(state.pos, params.r_collision)
            obs_cols += count_obstacle_collisions(state.pos, obstacles)
        wall_ms = (time.perf_counter() - t0) * 1000.0
        rows.append({
            "scenario": "Obstacle + Olfati-Saber (10 UAV)",
            "method": method.upper(),
            "min_sep_m": round(min_sep, 2),
            "uav_cols": uav_cols,
            "obs_cols": obs_cols,
            "pol": round(polarization(state.vel), 4),
            "spread_m": round(cohesion_spread(state.pos), 1),
            "comps": connected_components(graph.adjacency(state.pos)),
            "wall_ms": round(wall_ms, 1),
        })
    return rows


def bench_flocking_and_vfg() -> tuple[list[dict], list[dict]]:
    params = FixedWingParams()
    rng = np.random.default_rng(2026)
    n = 12
    gx, gy = np.meshgrid(np.linspace(-150, 150, 4), np.linspace(-100, 100, 3))
    pos0 = np.column_stack((
        gx.ravel() + rng.uniform(-12, 12, n),
        gy.ravel() + rng.uniform(-12, 12, n),
        np.full(n, 500.0),
    ))
    hdg0 = rng.uniform(-math.pi, math.pi, n)
    v_ref = np.array([params.v_nom, 0.0, 0.0])

    flock_rows: list[dict] = []
    for model in ("reynolds", "olfati_saber", "cucker_smale", "add_mahalanobis"):
        state = make_state(pos0, hdg0, params.v_nom)
        graph = CommGraph(r_comm=450.0, drop_rate=0.0, seed=12)
        min_sep = float("inf")
        cols = 0
        t0 = time.perf_counter()
        for _ in range(350):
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
        wall_ms = (time.perf_counter() - t0) * 1000.0
        flock_rows.append({
            "model": model,
            "min_sep_m": round(min_sep, 2),
            "collisions": cols,
            "pol": round(polarization(state.vel), 4),
            "spread_m": round(cohesion_spread(state.pos), 1),
            "wall_ms": round(wall_ms, 1),
        })

    # VFG 3종 단일 기체 수렴 정밀도
    vfg_rows: list[dict] = []
    # 1) 직선
    st = make_state(np.array([[0.0, 120.0, 460.0]]), np.array([-0.5]), params.v_nom)
    s0, s1 = np.array([0.0, 0.0, 500.0]), np.array([1500.0, 0.0, 500.0])
    hist = []
    for _ in range(350):
        st = step_fixed_wing(st, straight_line_segment_vf(st.pos, s0, s1, params.v_nom), params)
        hist.append(st.pos.copy())
    m_e, x_e = line_cross_track_errors(np.array(hist)[-120:], s0, s1 - s0)
    vfg_rows.append({"mode": "straight_line_vf", "mean_err_m": round(m_e, 3), "max_err_m": round(x_e, 3)})

    # 2) 원형 CCW/CW
    center = np.array([0.0, 0.0, 500.0])
    for d_flag, lbl in ((1, "circular_orbit_vf (CCW)"), (-1, "circular_orbit_vf (CW)")):
        st = make_state(np.array([[340.0, -80.0, 470.0]]), np.array([1.2 if d_flag > 0 else -1.2]), params.v_nom)
        hist = []
        for _ in range(500):
            st = step_fixed_wing(st, circular_orbit_vf(st.pos, center, 200.0, params.v_nom, direction=d_flag), params)
            hist.append(st.pos.copy())
        m_e, x_e = orbit_radius_errors(np.array(hist)[-200:], center, 200.0)
        vfg_rows.append({"mode": lbl, "mean_err_m": round(m_e, 3), "max_err_m": round(x_e, 3)})

    # 3) 레이스트랙 CCW/CW
    c1, c2 = np.array([-220.0, 0.0, 500.0]), np.array([220.0, 0.0, 500.0])
    for d_flag, lbl in ((1, "racetrack_vf (CCW)"), (-1, "racetrack_vf (CW)")):
        st = make_state(np.array([[0.0, -260.0, 500.0]]), np.array([0.0 if d_flag > 0 else math.pi]), params.v_nom)
        hist = []
        for _ in range(1150):
            st = step_fixed_wing(st, racetrack_vf(st.pos, c1, c2, 150.0, params.v_nom, direction=d_flag), params)
            hist.append(st.pos.copy())
        m_e, x_e = racetrack_errors(np.array(hist)[-860:], c1, c2, 150.0)
        vfg_rows.append({"mode": lbl, "mean_err_m": round(m_e, 3), "max_err_m": round(x_e, 3)})

    return flock_rows, vfg_rows


def bench_hybrid_acs() -> list[dict]:
    params = FixedWingParams()
    n = 10
    gx, gy = np.meshgrid(np.linspace(-140, 140, 5), np.linspace(-50, 50, 2))
    configs = [
        ("straight", False, "apf"),
        ("orbit", False, "apf"),
        ("racetrack", False, "apf"),
        ("orbit", True, "apf"),
        ("orbit", False, "orca"),
        ("orbit", False, "cbf"),
    ]
    rows: list[dict] = []
    for vfg_mode, maha, ca_m in configs:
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
        ctrl = HybridAcsVfgApf(
            vfg_mode=vfg_mode,
            waypoints=np.array([[-300.0, 0.0, 500.0], [1200.0, 0.0, 500.0]]),
            orbit_center=np.array([0.0, 0.0, 500.0]),
            orbit_radius=220.0,
            racetrack_c1=np.array([-240.0, 0.0, 500.0]),
            racetrack_c2=np.array([240.0, 0.0, 500.0]),
            racetrack_radius=160.0,
            direction=1,
            cs_params=CuckerSmaleParams(
                H=2.4, sigma=130.0, beta=0.35, augmented=True, d0=65.0, k_pos=0.055,
                mahalanobis=maha, k_nav=1.2,
            ),
            safety_filter=ca_m,
        )
        ctrl.reset(n)

        min_sep = float("inf")
        uav_cols = 0
        obs_cols = 0
        tail_pos = []
        t0 = time.perf_counter()
        for step in range(550):
            adj = graph.adjacency(state.pos)
            v_cmd = ctrl.compute_cmd(state, adj, obstacles, params)
            state = step_fixed_wing(state, v_cmd, params)
            min_sep = min(min_sep, min_separation(state.pos))
            uav_cols += count_collisions(state.pos, params.r_collision)
            obs_cols += count_obstacle_collisions(state.pos, obstacles)
            if step >= 400:
                tail_pos.append(state.pos.copy())
        wall_ms = (time.perf_counter() - t0) * 1000.0

        tail_arr = np.array(tail_pos)
        if vfg_mode == "straight":
            m_err, _ = line_cross_track_errors(tail_arr, np.array([-300.0, 0.0, 500.0]), np.array([1500.0, 0.0, 0.0]))
        elif vfg_mode == "orbit":
            m_err, _ = orbit_radius_errors(tail_arr, np.array([0.0, 0.0, 500.0]), 220.0)
        else:
            m_err, _ = racetrack_errors(tail_arr, np.array([-240.0, 0.0, 500.0]), np.array([240.0, 0.0, 500.0]), 160.0)

        rows.append({
            "vfg_mode": vfg_mode,
            "mahalanobis": maha,
            "safety_filter": ca_m.upper(),
            "min_sep_m": round(min_sep, 2),
            "uav_cols": uav_cols,
            "obs_cols": obs_cols,
            "path_err_m": round(m_err, 2),
            "pol": round(polarization(state.vel), 4),
            "spread_m": round(cohesion_spread(state.pos), 1),
            "wall_ms": round(wall_ms, 1),
        })
    return rows


def format_markdown(results: dict) -> str:
    lines: list[str] = []
    lines.append("### 1) CBBA 분산 다중 라운드 경매 (10시드 평균)")
    lines.append("| 시나리오 / 토폴로지 | 평균 라운드 (최대) | 중복 합계 | 중앙 탐욕 대비 | 중앙 최적 대비 |")
    lines.append("|---|---:|---:|---:|---:|")
    for r in results["cbba"]:
        opt = f"`{r['opt_ratio']:.4f}`" if r["opt_ratio"] is not None else "—"
        dup_txt = f"단절 평균 `{r['cut_mean_dup']}` → 복구 `{r['dup_total']}`" if "cut_mean_dup" in r else f"`{r['dup_total']}`"
        lines.append(f"| {r['scenario']} | `{r['mean_rounds']:.2f}` (`{r['max_rounds']}`) | {dup_txt} | `{r['greedy_ratio']:.4f}` | {opt} |")

    lines.append("\n### 2) 충돌 회피 3종 × 고정익($V_{\\min}=15\\text{ m/s}$) 대향 교차 & 장애물 회피")
    lines.append("| 시나리오 | 안전 필터 | `min_sep_m` | 기체 충돌 | 장애물 충돌 | 정렬도 `Φ` | `spread_m` | 연결성분 | 소요(ms) |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for r in results["collision_avoidance"]:
        lines.append(
            f"| {r['scenario']} | **{r['method']}** | `{r['min_sep_m']:.2f}` | `{r['uav_cols']}` | `{r['obs_cols']}` | "
            f"`{r['pol']:.4f}` | `{r['spread_m']:.1f}` | `{r['comps']}` | `{r['wall_ms']:.1f}` |"
        )

    lines.append("\n### 3) Flocking 4종 비교 (12기) & VFG 3종 수렴 정밀도")
    lines.append("| Flocking 모델 | `min_sep_m` | 충돌 | 정렬도 `Φ` | `spread_m` | 소요(ms) |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for r in results["flocking"]:
        lines.append(
            f"| `{r['model']}` | `{r['min_sep_m']:.2f}` | `{r['collisions']}` | `{r['pol']:.4f}` | `{r['spread_m']:.1f}` | `{r['wall_ms']:.1f}` |"
        )
    lines.append("")
    lines.append("| VFG 유도 모드 (Nelson et al. 2007) | 평균 횡/반경 오차(m) | 최대 오차(m) |")
    lines.append("|---|---:|---:|")
    for r in results["vfg"]:
        lines.append(f"| `{r['mode']}` | `{r['mean_err_m']:.3f}` | `{r['max_err_m']:.3f}` |")

    lines.append("\n### 4) 한국형 Hybrid ACS + APF + VFG 통합 유도 (10기 + 장애물)")
    lines.append("| VFG 모드 | ADD 마할라노비스 | 안전 필터 | `min_sep_m` | 기체 충돌 | 장애물 충돌 | 평균 경로/궤도 오차(m) | 정렬도 `Φ` | `spread_m` | 소요(ms) |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for r in results["hybrid_acs"]:
        lines.append(
            f"| `{r['vfg_mode']}` | `{r['mahalanobis']}` | **{r['safety_filter']}** | `{r['min_sep_m']:.2f}` | "
            f"`{r['uav_cols']}` | `{r['obs_cols']}` | `{r['path_err_m']:.2f}` | `{r['pol']:.4f}` | `{r['spread_m']:.1f}` | `{r['wall_ms']:.1f}` |"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        reconf = getattr(s, "reconfigure", None)
        if reconf is not None:
            reconf(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser(description="SwarmFlSim 경량 군집 알고리즘 실험실 4대 비교 벤치마크")
    ap.add_argument("--json", default="", help="벤치마크 결과를 저장할 JSON 경로 (선택)")
    args = ap.parse_args(argv)

    flock_rows, vfg_rows = bench_flocking_and_vfg()
    results = {
        "cbba": bench_cbba(),
        "collision_avoidance": bench_collision_avoidance(),
        "flocking": flock_rows,
        "vfg": vfg_rows,
        "hybrid_acs": bench_hybrid_acs(),
    }
    print(format_markdown(results))
    if args.json:
        out_p = Path(args.json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\n[run_benchmarks] JSON 저장: {out_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

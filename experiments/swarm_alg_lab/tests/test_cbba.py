"""CBBA 분산 다중 라운드 경매 단위·통합 검증 (Choi, Brunet, & How 2009)."""
from __future__ import annotations

import numpy as np
import pytest

from experiments.swarm_alg_lab.cbba import (
    CbbaAgent,
    CbbaSolver,
    CbbaTask,
    centralized_greedy_baseline,
    centralized_optimal_score,
    make_topology,
    optimality_ratio,
    run_cbba,
)


def _sample_scenario(n_agents: int = 5, n_tasks: int = 8, max_bundle: int = 3, seed: int = 42):
    rng = np.random.default_rng(seed)
    agents = [
        CbbaAgent(
            agent_id=i,
            pos=(float(rng.uniform(0, 1000)), float(rng.uniform(0, 1000))),
            speed=25.0,
            max_bundle=max_bundle,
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


@pytest.mark.parametrize("topo", ["complete", "ring", "chain"])
def test_topology_convergence_and_zero_duplicates(topo: str):
    """완전연결 · 링 · 체인(직경 D) 토폴로지 모두 합의 수렴 및 중복 할당 0건."""
    agents, tasks = _sample_scenario(n_agents=6, n_tasks=10, max_bundle=3, seed=7)
    adj = make_topology(len(agents), topo)
    res = run_cbba(agents, tasks, adj=adj)

    assert res.converged is True
    assert res.duplicate_count == 0
    assert res.assigned_count == len(tasks)
    # 모든 에이전트가 동일한 승자 벡터 z에 합의해야 한다
    for i in range(1, len(agents)):
        assert np.array_equal(res.winning_agents[0], res.winning_agents[i])
    _, greedy_score = centralized_greedy_baseline(agents, tasks)
    assert optimality_ratio(res.total_score, greedy_score) >= 0.90


def test_complete_vs_chain_rounds_ordering():
    """통신 직경이 큰 체인 토폴로지는 완전연결보다 수렴 라운드 수가 크거나 같다."""
    agents, tasks = _sample_scenario(n_agents=6, n_tasks=10, max_bundle=3, seed=11)
    r_comp = run_cbba(agents, tasks, adj=make_topology(len(agents), "complete"))
    r_ring = run_cbba(agents, tasks, adj=make_topology(len(agents), "ring"))
    r_chain = run_cbba(agents, tasks, adj=make_topology(len(agents), "chain"))

    assert r_comp.converged and r_ring.converged and r_chain.converged
    assert r_comp.duplicate_count == 0
    assert r_ring.duplicate_count == 0
    assert r_chain.duplicate_count == 0
    assert r_chain.rounds >= r_comp.rounds
    # 연결 토폴로지에서는 동일한 최종 할당/점수에 수렴
    assert r_comp.total_score == pytest.approx(r_chain.total_score, rel=1e-6)


def test_link_partition_and_recovery_reconsensus():
    """링크 단절 중 분리 할당(중복 발생 가능) → 링크 복구 후 재합의로 중복 0건 해소."""
    agents, tasks = _sample_scenario(n_agents=6, n_tasks=8, max_bundle=3, seed=21)
    solver = CbbaSolver(agents, tasks)

    # 1) 네트워크 2분할 상태에서 실행 (양측이 독립 입찰하므로 중복 발생 가능)
    adj_cut = make_topology(len(agents), "partitioned")
    res_cut = solver.run(adj_cut)
    assert res_cut.converged is True
    assert res_cut.duplicate_count > 0  # 단절 시 두 컴포넌트가 같은 표적을 중복 입찰

    # 2) 통신 복구(링 토폴로지) 후 재합의 → 중복 0건 해소
    adj_recovered = make_topology(len(agents), "ring")
    res_rec = solver.replan(adj_recovered)
    assert res_rec.converged is True
    assert res_rec.duplicate_count == 0
    assert res_rec.assigned_count == len(tasks)
    for i in range(1, len(agents)):
        assert np.array_equal(res_rec.winning_agents[0], res_rec.winning_agents[i])


def test_dynamic_target_addition():
    """초기 합의 완료 후 동적 표적 추가 시 기존 상태 유지하며 신규 표적까지 중복 0건 할당."""
    agents, tasks = _sample_scenario(n_agents=4, n_tasks=5, max_bundle=3, seed=31)
    adj = make_topology(len(agents), "ring")
    solver = CbbaSolver(agents, tasks)
    r1 = solver.run(adj)
    assert r1.converged and r1.duplicate_count == 0 and r1.assigned_count == 5

    new_tasks = [
        CbbaTask(task_id=5, pos=(200.0, 800.0), reward=200.0, discount=0.99, name="tgt-dyn-1"),
        CbbaTask(task_id=6, pos=(850.0, 150.0), reward=180.0, discount=0.99, name="tgt-dyn-2"),
    ]
    r2 = solver.replan(adj, new_tasks=new_tasks)
    assert r2.converged is True
    assert r2.duplicate_count == 0
    assert r2.assigned_count == 7
    assert r2.total_score > r1.total_score


def test_role_and_weapon_compatibility_filter():
    """역할/무장 호환성 필터: striker/ew/isr 역할에 맞는 작업만 할당된다."""
    agents = [
        CbbaAgent(agent_id=0, pos=(0.0, 0.0), speed=25.0, roles=frozenset({"isr"}), max_bundle=3),
        CbbaAgent(agent_id=1, pos=(50.0, 0.0), speed=25.0, roles=frozenset({"strike"}), max_bundle=3),
        CbbaAgent(agent_id=2, pos=(100.0, 0.0), speed=25.0, roles=frozenset({"ew"}), max_bundle=3),
    ]
    tasks = [
        CbbaTask(task_id=0, pos=(10.0, 100.0), reward=100.0, required_role="strike"),
        CbbaTask(task_id=1, pos=(50.0, 100.0), reward=100.0, required_role="isr"),
        CbbaTask(task_id=2, pos=(90.0, 100.0), reward=100.0, required_role="ew"),
        CbbaTask(task_id=3, pos=(120.0, 100.0), reward=100.0, required_role="sead"),  # 호환 에이전트 없음
    ]
    res = run_cbba(agents, tasks, adj=make_topology(3, "complete"))
    assert res.converged is True
    assert res.duplicate_count == 0
    assert res.paths[0] == [1]
    assert res.paths[1] == [0]
    assert res.paths[2] == [2]
    assert res.assigned_count == 3  # task 3(sead)는 미할당


def test_determinism_and_optimality_vs_centralized():
    """동일 입력 반복 실행 시 완전 결정성 및 소규모 중앙 최적해 대비 효율 >= 0.85 확인."""
    agents, tasks = _sample_scenario(n_agents=3, n_tasks=6, max_bundle=3, seed=99)
    adj = make_topology(3, "chain")
    r1 = run_cbba(agents, tasks, adj=adj)
    r2 = run_cbba(agents, tasks, adj=adj)

    assert r1.paths == r2.paths
    assert r1.rounds == r2.rounds
    assert r1.total_score == r2.total_score

    opt = centralized_optimal_score(agents, tasks)
    _, greedy = centralized_greedy_baseline(agents, tasks)
    assert optimality_ratio(r1.total_score, opt) >= 0.85
    assert optimality_ratio(r1.total_score, greedy) >= 0.95

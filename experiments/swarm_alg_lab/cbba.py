"""분산 다중 라운드 경매 CBBA (Consensus-Based Bundle Algorithm).

근거 문헌:
    Choi, H.-L., Brunet, L., & How, J. P. (2009).
    "Consensus-Based Decentralized Auctions for Robust Task Allocation."
    IEEE Transactions on Robotics, 25(4), 912-926.
    DOI: 10.1109/TRO.2009.2022523

특징:
    - 순수 Python 3.12 + NumPy 독립 모듈 (sim_env.py 비의존)
    - Phase 1 (Bundle Construction): 최대 번들 크기 L_t, 시간 할인 보상
      S_i(p_i) = sum_{j in p_i} c_j * lambda_j^{tau_{ij}}, 역할/무장 호환성 필터, 최적 삽입 위치 탐색
    - Phase 2 (Conflict Resolution): 이웃 간 (y_ij, z_ij, s_ik) 교환 및 원논문 Table I
      타임스탬프 기반 합의 규칙 (Update / Reset / Leave) + 번들 후속 작업 연쇄 리셋
    - 동적 표적 추가 및 통신 링크 단절·복구 재합의 지원
    - 중앙 비교 기준(소규모 완전탐색 / 범용 탐욕 기준선) 대비 보상 효율 계산
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import permutations
from typing import Iterable, Sequence

import numpy as np

UNASSIGNED = -1


@dataclass(frozen=True)
class CbbaAgent:
    """CBBA 참여 에이전트 상태."""

    agent_id: int
    pos: tuple[float, float]
    speed: float = 20.0
    roles: frozenset[str] = frozenset()
    max_bundle: int = 3
    name: str = ""

    def __post_init__(self) -> None:
        if self.speed <= 0.0:
            raise ValueError(f"speed must be positive, got {self.speed}")
        if self.max_bundle < 0:
            raise ValueError(f"max_bundle must be >= 0, got {self.max_bundle}")

    def can_perform(self, task: CbbaTask) -> bool:
        """역할/무장 호환성 판정. task.required_role이 비어 있으면 모든 에이전트 허용."""
        if not task.required_role:
            return True
        return task.required_role in self.roles


@dataclass(frozen=True)
class CbbaTask:
    """CBBA 할당 대상 작업(표적/임무)."""

    task_id: int
    pos: tuple[float, float]
    reward: float = 100.0
    discount: float = 0.99
    required_role: str = ""
    duration: float = 0.0
    name: str = ""

    def __post_init__(self) -> None:
        if not (0.0 < self.discount <= 1.0):
            raise ValueError(f"discount must be in (0, 1], got {self.discount}")
        if self.reward < 0.0:
            raise ValueError(f"reward must be >= 0, got {self.reward}")
        if self.duration < 0.0:
            raise ValueError(f"duration must be >= 0, got {self.duration}")


@dataclass
class CbbaResult:
    """CBBA 실행 결과 요약."""

    paths: dict[int, list[int]]
    bundles: dict[int, list[int]]
    winning_agents: np.ndarray
    winning_bids: np.ndarray
    rounds: int
    converged: bool
    total_score: float
    duplicate_count: int
    assigned_count: int
    score_history: list[float] = field(default_factory=list)


def path_score(agent: CbbaAgent, path: Sequence[int], tasks_by_id: dict[int, CbbaTask]) -> float:
    """시간 할인 경로 보상 S_i(p_i) = sum_{j in p_i} c_j * lambda_j^{tau_{ij}}."""
    if not path:
        return 0.0
    total = 0.0
    cur_x, cur_y = float(agent.pos[0]), float(agent.pos[1])
    elapsed = 0.0
    inv_speed = 1.0 / agent.speed
    for tid in path:
        t = tasks_by_id[tid]
        dx = float(t.pos[0]) - cur_x
        dy = float(t.pos[1]) - cur_y
        elapsed += float(np.hypot(dx, dy)) * inv_speed
        total += t.reward * (t.discount ** elapsed)
        elapsed += t.duration
        cur_x, cur_y = float(t.pos[0]), float(t.pos[1])
    return total


def best_insertion(
    agent: CbbaAgent,
    path: Sequence[int],
    task_id: int,
    tasks_by_id: dict[int, CbbaTask],
    bundle: Sequence[int] | None = None,
) -> tuple[float, int]:
    """경로 p_i에 task_id를 삽입했을 때 최대 한계 이득과 최적 삽입 위치를 반환한다.

    Choi, Brunet, & How (2009) §IV-A에 따라 시간 할인 경로 점수의 비-DMG 진동을
    방지하기 위해, 번들 접두사(빈 번들 포함) 대비 한계 이득으로 상한을 제한하여
    DMG(Diminishing Marginal Gain) 조건을 엄격히 보증한다.
    """
    base = path_score(agent, path, tasks_by_id)
    best_gain = -1.0
    best_pos = 0
    for idx in range(len(path) + 1):
        cand = [*path[:idx], task_id, *path[idx:]]
        gain = path_score(agent, cand, tasks_by_id) - base
        if gain > best_gain + 1e-12:
            best_gain = gain
            best_pos = idx
    gain_out = max(0.0, best_gain)
    if path and gain_out > 0.0:
        # DMG 보증: 빈 번들 및 번들 접두사(bundle[:k]) 경로에서의 최대 한계 이득으로 상한 제한
        empty_gain = path_score(agent, (task_id,), tasks_by_id)
        if empty_gain < gain_out:
            gain_out = empty_gain
        order = bundle if bundle is not None else path
        for k in range(1, len(order)):
            prefix_set = set(order[:k])
            sub = [t for t in path if t in prefix_set]
            sub_base = path_score(agent, sub, tasks_by_id)
            sub_best = max(
                path_score(agent, [*sub[:idx], task_id, *sub[idx:]], tasks_by_id) - sub_base
                for idx in range(len(sub) + 1)
            )
            if sub_best < gain_out:
                gain_out = max(0.0, sub_best)
    return gain_out, best_pos


def make_topology(n: int, kind: str = "complete") -> np.ndarray:
    """통신 그래프 인접 행렬(N x N, 대칭, 대각선 0) 생성.

    kind:
        - "complete": 완전연결 (직경 1)
        - "ring": 링 (직경 floor(N/2))
        - "chain": 체인/선형 (직경 N-1)
        - "star": 성형 (0번 허브, 직경 2)
        - "partitioned": 전반부/후반부 단절 2개 컴포넌트
    """
    adj = np.zeros((n, n), dtype=np.int8)
    if n <= 1:
        return adj
    if kind == "complete":
        adj[:, :] = 1
        np.fill_diagonal(adj, 0)
    elif kind == "chain":
        for i in range(n - 1):
            adj[i, i + 1] = 1
            adj[i + 1, i] = 1
    elif kind == "ring":
        for i in range(n):
            j = (i + 1) % n
            adj[i, j] = 1
            adj[j, i] = 1
    elif kind == "star":
        for i in range(1, n):
            adj[0, i] = 1
            adj[i, 0] = 1
    elif kind == "partitioned":
        mid = n // 2
        for i in range(mid):
            for j in range(i + 1, mid):
                adj[i, j] = adj[j, i] = 1
        for i in range(mid, n):
            for j in range(i + 1, n):
                adj[i, j] = adj[j, i] = 1
    else:
        raise ValueError(f"unknown topology kind: {kind!r}")
    return adj


def _bid_beats(bid_a: float, agent_a: int, bid_b: float, agent_b: int, eps: float = 1e-12) -> bool:
    """입찰 비교: 높은 입찰이 우선, 동점이면 작은 agent_id가 결정론적으로 우선."""
    if bid_a > bid_b + eps:
        return True
    if abs(bid_a - bid_b) <= eps and agent_a != UNASSIGNED and (agent_b == UNASSIGNED or agent_a < agent_b):
        return True
    return False


class CbbaSolver:
    """상태 유지형 CBBA 솔버 (동적 표적 추가 및 링크 단절·복구 재합의 지원)."""

    def __init__(self, agents: Sequence[CbbaAgent], tasks: Sequence[CbbaTask]) -> None:
        self.agents: list[CbbaAgent] = list(agents)
        self.tasks: list[CbbaTask] = list(tasks)
        self._agent_idx: dict[int, int] = {a.agent_id: idx for idx, a in enumerate(self.agents)}
        self._task_idx: dict[int, int] = {t.task_id: idx for idx, t in enumerate(self.tasks)}
        self._tasks_by_id: dict[int, CbbaTask] = {t.task_id: t for t in self.tasks}

        n = len(self.agents)
        m = len(self.tasks)
        self.y: np.ndarray = np.zeros((n, m), dtype=np.float64)
        self.z: np.ndarray = np.full((n, m), UNASSIGNED, dtype=np.int64)
        self.s: np.ndarray = np.zeros((n, n), dtype=np.int64)
        self.bundles: list[list[int]] = [[] for _ in range(n)]
        self.paths: list[list[int]] = [[] for _ in range(n)]
        self.clock: int = 0

    def add_tasks(self, new_tasks: Iterable[CbbaTask]) -> None:
        """실행 중 신규 표적/작업을 동적으로 추가한다."""
        added = [t for t in new_tasks if t.task_id not in self._task_idx]
        if not added:
            return
        n = len(self.agents)
        k = len(added)
        base = len(self.tasks)
        for offset, t in enumerate(added):
            self.tasks.append(t)
            self._task_idx[t.task_id] = base + offset
            self._tasks_by_id[t.task_id] = t
        self.y = np.hstack([self.y, np.zeros((n, k), dtype=np.float64)]) if self.y.size else np.zeros((n, k), dtype=np.float64)
        self.z = np.hstack([self.z, np.full((n, k), UNASSIGNED, dtype=np.int64)]) if self.z.size else np.full((n, k), UNASSIGNED, dtype=np.int64)

    def _phase1_build_bundle(self, i: int) -> bool:
        """Phase 1 (Choi et al. 2009 Algorithm 3): 에이전트 i의 번들/경로 구성."""
        agent = self.agents[i]
        changed = False
        while len(self.bundles[i]) < agent.max_bundle:
            best_j_idx = -1
            best_tid = -1
            best_gain = 0.0
            best_pos = 0

            for j_idx, task in enumerate(self.tasks):
                tid = task.task_id
                if tid in self.bundles[i] or not agent.can_perform(task):
                    continue
                gain, pos = best_insertion(agent, self.paths[i], tid, self._tasks_by_id, bundle=self.bundles[i])
                if gain <= 1e-12:
                    continue
                cur_bid = float(self.y[i, j_idx])
                cur_win = int(self.z[i, j_idx])
                if not _bid_beats(gain, i, cur_bid, cur_win):
                    continue
                if gain > best_gain + 1e-12 or (
                    abs(gain - best_gain) <= 1e-12 and best_j_idx != -1 and tid < best_tid
                ):
                    best_j_idx = j_idx
                    best_tid = tid
                    best_gain = gain
                    best_pos = pos

            if best_j_idx == -1:
                break

            self.bundles[i].append(best_tid)
            self.paths[i].insert(best_pos, best_tid)
            self.y[i, best_j_idx] = best_gain
            self.z[i, best_j_idx] = i
            changed = True
        return changed

    def _phase2_consensus_round(self, adj: np.ndarray) -> bool:
        """Phase 2 (Choi et al. 2009 Table I): 이웃 간 입찰·승자·타임스탬프 합의 및 번들 연쇄 리셋."""
        n = len(self.agents)
        m = len(self.tasks)
        self.clock += 1
        t_now = self.clock

        y_prev = self.y.copy()
        z_prev = self.z.copy()
        s_prev = self.s.copy()
        for i in range(n):
            s_prev[i, i] = t_now

        y_new = y_prev.copy()
        z_new = z_prev.copy()
        s_new = s_prev.copy()

        for i in range(n):
            neighbors = np.flatnonzero(adj[i])
            for k in neighbors:
                k = int(k)
                for j in range(m):
                    zk = int(z_prev[k, j])
                    yk = float(y_prev[k, j])
                    zi = int(z_new[i, j])
                    yi = float(y_new[i, j])

                    action = self._table1_action(i, k, zi, yi, zk, yk, s_new[i], s_prev[k])
                    if action == "update":
                        y_new[i, j] = yk
                        z_new[i, j] = zk
                    elif action == "reset":
                        y_new[i, j] = 0.0
                        z_new[i, j] = UNASSIGNED

                # 타임스탬프 갱신: 직접 수신한 이웃 k는 현재 시각, 제3자 m은 최신값 채택
                s_new[i, k] = t_now
                for m_idx in range(n):
                    if m_idx != i and m_idx != k:
                        if s_prev[k, m_idx] > s_new[i, m_idx]:
                            s_new[i, m_idx] = s_prev[k, m_idx]

        changed = bool(np.any(z_new != self.z) or np.any(np.abs(y_new - self.y) > 1e-12))
        self.y = y_new
        self.z = z_new
        self.s = s_new

        # 번들 연쇄 리셋 (outbid된 최초 작업 이후 번들·경로 제거 및 후속 작업 입찰 초기화)
        for i in range(n):
            release_from: int | None = None
            for pos, tid in enumerate(self.bundles[i]):
                j_idx = self._task_idx[tid]
                if int(self.z[i, j_idx]) != i:
                    release_from = pos
                    break
            if release_from is not None:
                removed = self.bundles[i][release_from:]
                self.bundles[i] = self.bundles[i][:release_from]
                removed_set = set(removed)
                self.paths[i] = [tid for tid in self.paths[i] if tid not in removed_set]
                # release_from 이후(n > n_bar) 작업만 y=0, z=UNASSIGNED로 초기화
                for tid in removed[1:]:
                    j_idx = self._task_idx[tid]
                    self.y[i, j_idx] = 0.0
                    self.z[i, j_idx] = UNASSIGNED
                changed = True

        return changed

    @staticmethod
    def _table1_action(
        i: int,
        k: int,
        zi: int,
        yi: float,
        zk: int,
        yk: float,
        si: np.ndarray,
        sk: np.ndarray,
    ) -> str:
        """Choi, Brunet, & How (2009) Table I 합의 규칙."""
        # Case 1: sender k thinks k wins
        if zk == k:
            if zi == i:
                return "update" if _bid_beats(yk, k, yi, i) else "leave"
            if zi == k:
                return "update"
            if zi == UNASSIGNED:
                return "update"
            # zi == m (third agent)
            if sk[zi] > si[zi] or _bid_beats(yk, k, yi, zi):
                return "update"
            return "leave"

        # Case 2: sender k thinks receiver i wins
        if zk == i:
            if zi == i or zi == UNASSIGNED:
                return "leave"
            if zi == k:
                return "reset"
            # zi == m (third agent)
            return "reset" if sk[zi] > si[zi] else "leave"

        # Case 3: sender k thinks nobody wins
        if zk == UNASSIGNED:
            if zi == i or zi == UNASSIGNED:
                return "leave"
            if zi == k:
                return "update"  # reset to UNASSIGNED
            # zi == m
            return "update" if sk[zi] > si[zi] else "leave"

        # Case 4: sender k thinks third agent m (zk == m, m not in {i, k, -1}) wins
        m = zk
        if zi == i:
            if sk[m] > si[m] and _bid_beats(yk, m, yi, i):
                return "update"
            return "leave"
        if zi == k:
            return "update" if sk[m] > si[m] else "reset"
        if zi == m:
            return "update" if sk[m] > si[m] else "leave"
        if zi == UNASSIGNED:
            return "update" if sk[m] > si[m] else "leave"
        # zi == n (another third agent, n != m)
        n = zi
        if sk[m] > si[m] and sk[n] > si[n]:
            return "update"
        if sk[m] > si[m] and _bid_beats(yk, m, yi, n):
            return "update"
        if sk[n] > si[n] and si[m] > sk[m]:
            return "reset"
        return "leave"

    def run(self, adj: np.ndarray, max_rounds: int | None = None) -> CbbaResult:
        """주어진 통신 토폴로지 adj에서 합의 수렴까지 CBBA를 실행한다."""
        n = len(self.agents)
        m = len(self.tasks)
        if adj.shape != (n, n):
            raise ValueError(f"adj shape {adj.shape} != ({n}, {n})")

        if max_rounds is None:
            # 이론 상한 N * L_t * D + 여유분
            max_l = max((a.max_bundle for a in self.agents), default=1)
            max_rounds = max(20, (n + 1) * max(1, max_l) * max(2, n) + 10)

        score_history: list[float] = []
        stable_rounds = 0
        # 그래프 직경 이하의 무변화 라운드 지속 시 완전 합의 판정 (최대 N 라운드 확인)
        need_stable = max(2, n)
        converged = False
        rounds_done = 0

        for r in range(1, max_rounds + 1):
            rounds_done = r
            c1 = False
            for i in range(n):
                if self._phase1_build_bundle(i):
                    c1 = True
            c2 = self._phase2_consensus_round(adj)
            score_history.append(self._current_total_score())

            if not c1 and not c2:
                stable_rounds += 1
                if stable_rounds >= need_stable:
                    converged = True
                    break
            else:
                stable_rounds = 0

        # 수렴 시 불필요한 확인 라운드를 뺀 실질 수렴 라운드 수
        effective_rounds = max(1, rounds_done - (need_stable - 1)) if converged else rounds_done
        return self._snapshot(effective_rounds, converged, score_history)

    def replan(self, adj: np.ndarray, new_tasks: Iterable[CbbaTask] = (), max_rounds: int | None = None) -> CbbaResult:
        """동적 표적 추가 또는 링크 토폴로지 변경(단절/복구) 후 CBBA 재실행."""
        self.add_tasks(new_tasks)
        return self.run(adj, max_rounds=max_rounds)

    def _current_total_score(self) -> float:
        return sum(path_score(self.agents[i], self.paths[i], self._tasks_by_id) for i in range(len(self.agents)))

    def _snapshot(self, rounds: int, converged: bool, score_history: list[float]) -> CbbaResult:
        paths_out = {self.agents[i].agent_id: list(self.paths[i]) for i in range(len(self.agents))}
        bundles_out = {self.agents[i].agent_id: list(self.bundles[i]) for i in range(len(self.agents))}
        seen: dict[int, int] = {}
        for p in paths_out.values():
            for tid in p:
                seen[tid] = seen.get(tid, 0) + 1
        duplicates = sum(1 for cnt in seen.values() if cnt > 1)
        return CbbaResult(
            paths=paths_out,
            bundles=bundles_out,
            winning_agents=self.z.copy(),
            winning_bids=self.y.copy(),
            rounds=rounds,
            converged=converged,
            total_score=self._current_total_score(),
            duplicate_count=duplicates,
            assigned_count=len(seen),
            score_history=score_history,
        )


def run_cbba(
    agents: Sequence[CbbaAgent],
    tasks: Sequence[CbbaTask],
    adj: np.ndarray | None = None,
    max_rounds: int | None = None,
) -> CbbaResult:
    """단발성 CBBA 실행 편의 함수."""
    if adj is None:
        adj = make_topology(len(agents), "complete")
    solver = CbbaSolver(agents, tasks)
    return solver.run(adj, max_rounds=max_rounds)


def centralized_greedy_baseline(
    agents: Sequence[CbbaAgent],
    tasks: Sequence[CbbaTask],
) -> tuple[dict[int, list[int]], float]:
    """중앙 집중식 순차 탐욕 할당(Sequential Greedy Assignment) 기준선."""
    tasks_by_id = {t.task_id: t for t in tasks}
    paths: dict[int, list[int]] = {a.agent_id: [] for a in agents}
    remaining = {t.task_id for t in tasks}

    while remaining:
        best_gain = 0.0
        best_aid = -1
        best_tid = -1
        best_pos = 0
        for agent in agents:
            if len(paths[agent.agent_id]) >= agent.max_bundle:
                continue
            for tid in sorted(remaining):
                task = tasks_by_id[tid]
                if not agent.can_perform(task):
                    continue
                gain, pos = best_insertion(agent, paths[agent.agent_id], tid, tasks_by_id)
                if gain > best_gain + 1e-12:
                    best_gain = gain
                    best_aid = agent.agent_id
                    best_tid = tid
                    best_pos = pos
        if best_aid == -1:
            break
        paths[best_aid].insert(best_pos, best_tid)
        remaining.remove(best_tid)

    total = sum(path_score(a, paths[a.agent_id], tasks_by_id) for a in agents)
    return paths, total


def centralized_optimal_score(
    agents: Sequence[CbbaAgent],
    tasks: Sequence[CbbaTask],
) -> float:
    """소규모 문제(len(tasks) <= 7)용 중앙 완전탐색 최적 보상."""
    if len(tasks) > 7:
        raise ValueError("centralized_optimal_score supports at most 7 tasks")
    tasks_by_id = {t.task_id: t for t in tasks}
    agent_list = list(agents)
    task_list = list(tasks)
    n = len(agent_list)
    m = len(task_list)
    best_total = 0.0

    # 각 작업을 어느 에이전트(또는 미할당 -1)에 배정할지 분기 탐색 후 에이전트별 최적 순열 평가
    buckets: list[list[int]] = [[] for _ in range(n)]

    def best_order_score(a_idx: int, tids: list[int]) -> float:
        if not tids:
            return 0.0
        ag = agent_list[a_idx]
        return max(path_score(ag, perm, tasks_by_id) for perm in permutations(tids))

    def dfs(t_idx: int) -> None:
        nonlocal best_total
        if t_idx == m:
            score = sum(best_order_score(i, buckets[i]) for i in range(n))
            if score > best_total:
                best_total = score
            return
        task = task_list[t_idx]
        # 미할당 분기
        dfs(t_idx + 1)
        # 각 호환 에이전트 할당 분기
        for i, ag in enumerate(agent_list):
            if len(buckets[i]) < ag.max_bundle and ag.can_perform(task):
                buckets[i].append(task.task_id)
                dfs(t_idx + 1)
                buckets[i].pop()

    dfs(0)
    return best_total


def optimality_ratio(cbba_score: float, baseline_score: float) -> float:
    """중앙 기준선 대비 CBBA 보상 비율."""
    if baseline_score <= 1e-12:
        return 1.0 if cbba_score <= 1e-12 else float("inf")
    return cbba_score / baseline_score

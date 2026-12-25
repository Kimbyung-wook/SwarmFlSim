"""CBBA (Consensus-Based Bundle Algorithm) 순수 Python+NumPy 핵심 모듈 (IMP-AGT-084).

근거 문헌:
    Choi, H.-L., Brunet, L., & How, J. P. (2009).
    "Consensus-Based Decentralized Auctions for Robust Task Allocation."
    IEEE Transactions on Robotics, 25(4), 912-926.
    DOI: 10.1109/TRO.2009.2022523

특징:
    - 문자열 엔티티/표적 ID(`agent_id`, `task_id`) 직접 지원 및 사전순 결정론적 동률 처리
    - Phase 1 (Bundle Construction): 최대 번들 크기 L_t, 시간 할인 보상, 역할 호환성 필터,
      최적 삽입 위치 탐색, 원논문 §IV-A 비-DMG 진동 방지용 번들 접두사 DMG 상한
    - Phase 2 (Conflict Resolution): 이웃 간 (y, z, s) 교환, 원논문 Table I 합의 규칙
      (Update / Reset / Leave), 번들 후속 작업 연쇄 리셋
    - 결정론적 JSON 직렬화 (`PeerAlgorithmMessage` topic `"cbba_bid"` 전송용)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Mapping, Sequence

import numpy as np


@dataclass(frozen=True)
class CbbaTaskSpec:
    """CBBA 할당 대상 작업(표적)."""

    task_id: str
    pos_xy: tuple[float, float]
    reward: float = 100.0
    discount: float = 0.99
    required_role: str = ""
    duration: float = 0.0


def path_score(
    pos_xy: tuple[float, float],
    speed: float,
    path: Sequence[str],
    tasks: Mapping[str, CbbaTaskSpec],
) -> float:
    """시간 할인 경로 보상 S_i(p_i) = sum_{j in p_i} c_j * lambda_j^{tau_{ij}}."""
    if not path or speed <= 0.0:
        return 0.0
    total = 0.0
    cur_x, cur_y = float(pos_xy[0]), float(pos_xy[1])
    elapsed = 0.0
    inv_speed = 1.0 / speed
    for tid in path:
        t = tasks.get(tid)
        if t is None:
            continue
        dx = float(t.pos_xy[0]) - cur_x
        dy = float(t.pos_xy[1]) - cur_y
        elapsed += float(np.hypot(dx, dy)) * inv_speed
        total += t.reward * (t.discount ** elapsed)
        elapsed += t.duration
        cur_x, cur_y = float(t.pos_xy[0]), float(t.pos_xy[1])
    return total


def best_insertion_dmg(
    pos_xy: tuple[float, float],
    speed: float,
    path: Sequence[str],
    bundle: Sequence[str],
    task_id: str,
    tasks: Mapping[str, CbbaTaskSpec],
) -> tuple[float, int]:
    """경로 p_i에 task_id를 삽입할 때의 DMG-보증 최대 한계 이득과 최적 삽입 위치."""
    base = path_score(pos_xy, speed, path, tasks)
    best_gain = -1.0
    best_pos = 0
    for idx in range(len(path) + 1):
        cand = [*path[:idx], task_id, *path[idx:]]
        gain = path_score(pos_xy, speed, cand, tasks) - base
        if gain > best_gain + 1e-12:
            best_gain = gain
            best_pos = idx
    gain_out = max(0.0, best_gain)
    if path and gain_out > 0.0:
        empty_gain = path_score(pos_xy, speed, (task_id,), tasks)
        if empty_gain < gain_out:
            gain_out = empty_gain
        for k in range(1, len(bundle)):
            prefix_set = set(bundle[:k])
            sub = [t for t in path if t in prefix_set]
            sub_base = path_score(pos_xy, speed, sub, tasks)
            sub_best = max(
                path_score(pos_xy, speed, [*sub[:idx], task_id, *sub[idx:]], tasks) - sub_base
                for idx in range(len(sub) + 1)
            )
            if sub_best < gain_out:
                gain_out = max(0.0, sub_best)
    return round(gain_out, 6), best_pos


def _bid_beats(bid_a: float, agent_a: str, bid_b: float, agent_b: str, eps: float = 1e-9) -> bool:
    """입찰 비교: 높은 입찰 우선, 동률이면 사전순으로 작은 agent_id 우선."""
    if bid_a > bid_b + eps:
        return True
    if abs(bid_a - bid_b) <= eps and agent_a and (not agent_b or agent_a < agent_b):
        return True
    return False


class CbbaNodeState:
    """단일 기체(MA)용 분산 CBBA 상태 기계."""

    def __init__(self, agent_id: str, max_bundle: int = 3) -> None:
        self.agent_id: str = agent_id
        self.max_bundle: int = max(0, int(max_bundle))
        self.bundle: list[str] = []
        self.path: list[str] = []
        self.y: dict[str, float] = {}   # task_id -> winning bid
        self.z: dict[str, str] = {}     # task_id -> winning agent_id ("" = unassigned)
        self.s: dict[str, int] = {}     # agent_id -> last timestamp tick
        self.clock: int = 0

    def prune_tasks(self, active_task_ids: set[str]) -> bool:
        """더 이상 유효하지 않은(소멸·금지·완료) 작업을 번들/경로/입찰표에서 제거한다."""
        changed = False
        stale_b = [t for t in self.bundle if t not in active_task_ids]
        if stale_b:
            self.bundle = [t for t in self.bundle if t in active_task_ids]
            self.path = [t for t in self.path if t in active_task_ids]
            changed = True
        for tid in list(self.y):
            if tid not in active_task_ids:
                del self.y[tid]
                self.z.pop(tid, None)
                changed = True
        return changed

    def build_bundle(
        self,
        pos_xy: tuple[float, float],
        speed: float,
        roles: frozenset[str],
        tasks: Mapping[str, CbbaTaskSpec],
    ) -> bool:
        """Phase 1 (Choi et al. 2009 Algorithm 3): 호환 작업 중 최대 한계 이득 작업을 번들에 추가."""
        changed = False
        sorted_tids = sorted(tasks.keys())
        while len(self.bundle) < self.max_bundle:
            best_tid = ""
            best_gain = 0.0
            best_pos = 0
            for tid in sorted_tids:
                if tid in self.bundle:
                    continue
                spec = tasks[tid]
                if spec.required_role and spec.required_role not in roles:
                    continue
                gain, pos = best_insertion_dmg(pos_xy, speed, self.path, self.bundle, tid, tasks)
                if gain <= 1e-9:
                    continue
                cur_bid = self.y.get(tid, 0.0)
                cur_win = self.z.get(tid, "")
                if not _bid_beats(gain, self.agent_id, cur_bid, cur_win):
                    continue
                if gain > best_gain + 1e-9 or (
                    abs(gain - best_gain) <= 1e-9 and best_tid and tid < best_tid
                ):
                    best_tid = tid
                    best_gain = gain
                    best_pos = pos
            if not best_tid:
                break
            self.bundle.append(best_tid)
            self.path.insert(best_pos, best_tid)
            self.y[best_tid] = best_gain
            self.z[best_tid] = self.agent_id
            changed = True
        return changed

    def merge_neighbor(
        self,
        sender_id: str,
        y_k: Mapping[str, float],
        z_k: Mapping[str, str],
        s_k: Mapping[str, int],
        now_tick: int,
    ) -> bool:
        """Phase 2 (Choi et al. 2009 Table I): 이웃 sender_id의 (y_k, z_k, s_k) 반영."""
        if not sender_id or sender_id == self.agent_id:
            return False
        changed = False
        self.clock = max(self.clock, now_tick)
        self.s[self.agent_id] = self.clock

        all_tasks = sorted(set(self.y.keys()) | set(y_k.keys()) | set(z_k.keys()))
        for tid in all_tasks:
            zi = self.z.get(tid, "")
            yi = self.y.get(tid, 0.0)
            zk = str(z_k.get(tid, ""))
            yk = float(y_k.get(tid, 0.0))

            action = self._table1_action(self.agent_id, sender_id, zi, yi, zk, yk, self.s, s_k)
            if action == "update":
                if zk != zi or abs(yk - yi) > 1e-9:
                    changed = True
                self.y[tid] = round(yk, 6)
                self.z[tid] = zk
            elif action == "reset":
                if zi != "" or yi != 0.0:
                    changed = True
                self.y[tid] = 0.0
                self.z[tid] = ""

        # 타임스탬프 갱신
        self.s[sender_id] = self.clock
        for m_id, ts in s_k.items():
            if m_id != self.agent_id and m_id != sender_id:
                if int(ts) > self.s.get(m_id, 0):
                    self.s[m_id] = int(ts)
        return changed

    def release_outbid(self) -> bool:
        """번들 내 최초로 아웃비드된 위치 이후의 모든 작업을 번들·경로에서 연쇄 해제한다."""
        release_from: int | None = None
        for idx, tid in enumerate(self.bundle):
            if self.z.get(tid, "") != self.agent_id:
                release_from = idx
                break
        if release_from is None:
            return False
        removed = self.bundle[release_from:]
        self.bundle = self.bundle[:release_from]
        removed_set = set(removed)
        self.path = [tid for tid in self.path if tid not in removed_set]
        for tid in removed[1:]:
            self.y[tid] = 0.0
            self.z[tid] = ""
        return True

    def encode_bid_packet(self) -> bytes:
        """결정론적 JSON 직렬화 (PeerAlgorithmMessage payload)."""
        self.s[self.agent_id] = self.clock
        data = {
            "a": self.agent_id,
            "t": int(self.clock),
            "y": {k: round(float(v), 6) for k, v in sorted(self.y.items()) if v > 0.0 or self.z.get(k, "")},
            "z": {k: v for k, v in sorted(self.z.items()) if v},
            "s": {k: int(v) for k, v in sorted(self.s.items())},
        }
        return json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")

    @staticmethod
    def decode_bid_packet(payload: bytes) -> tuple[str, dict[str, float], dict[str, str], dict[str, int]] | None:
        """PeerAlgorithmMessage payload 역직렬화."""
        try:
            obj = json.loads(payload.decode("utf-8"))
            if not isinstance(obj, dict) or "a" not in obj:
                return None
            sender = str(obj["a"])
            y_k = {str(k): float(v) for k, v in (obj.get("y") or {}).items()}
            z_k = {str(k): str(v) for k, v in (obj.get("z") or {}).items()}
            s_k = {str(k): int(v) for k, v in (obj.get("s") or {}).items()}
            return sender, y_k, z_k, s_k
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError):
            return None

    @staticmethod
    def _table1_action(
        i: str,
        k: str,
        zi: str,
        yi: float,
        zk: str,
        yk: float,
        si: Mapping[str, int],
        sk: Mapping[str, int],
    ) -> str:
        """Choi, Brunet, & How (2009) Table I 합의 규칙 (문자열 ID 버전)."""
        if zk == k:
            if zi == i:
                return "update" if _bid_beats(yk, k, yi, i) else "leave"
            if zi == k or zi == "":
                return "update"
            if sk.get(zi, 0) > si.get(zi, 0) or _bid_beats(yk, k, yi, zi):
                return "update"
            return "leave"

        if zk == i:
            if zi == i or zi == "":
                return "leave"
            if zi == k:
                return "reset"
            return "reset" if sk.get(zi, 0) > si.get(zi, 0) else "leave"

        if zk == "":
            if zi == i or zi == "":
                return "leave"
            if zi == k:
                return "update"
            return "update" if sk.get(zi, 0) > si.get(zi, 0) else "leave"

        # zk == m (third agent)
        m = zk
        if zi == i:
            if sk.get(m, 0) > si.get(m, 0) and _bid_beats(yk, m, yi, i):
                return "update"
            return "leave"
        if zi == k:
            return "update" if sk.get(m, 0) > si.get(m, 0) else "reset"
        if zi == m or zi == "":
            return "update" if sk.get(m, 0) > si.get(m, 0) else "leave"
        # zi == n (another third agent)
        n = zi
        if sk.get(m, 0) > si.get(m, 0) and sk.get(n, 0) > si.get(n, 0):
            return "update"
        if sk.get(m, 0) > si.get(m, 0) and _bid_beats(yk, m, yi, n):
            return "update"
        if sk.get(n, 0) > si.get(n, 0) and si.get(m, 0) > sk.get(m, 0):
            return "reset"
        return "leave"

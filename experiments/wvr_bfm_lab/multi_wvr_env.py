"""2:2 / 4:4 다기체 WVR BFM 시뮬레이터, CTDE 분산 관측, 규칙 기반 편대 및 순수 NumPy RL 추론기.

- 물리: 12상태 Wind-Quaternion 5-DoF F-16 (`F16Dof5Dynamics`, `jang_2012`), `GunWezConfig.jang_2012()`.
- 안전/종료: 실속 사망(V < 50 m/s, -200 페널티), Hard Deck(304.8 m, -200 페널티),
  다기체 공중충돌(MAC < 30 m, -200 페널티), 저속·고피치 RTA 내장.
- CTDE 분산 관측(고정 36D — 2:2 / 4:4 공용):
  자체 상태(9D) + 최근접 생존 적기 K=2대 상대 관측(20D) + 최근접 생존 아군 M=1대 상대 관측(7D).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from .bfm_pilot import RuleBasedBfmPilot
from .dof5_f16 import ALT, F16Dof5Dynamics, QW, QZ, STATE_SIZE, VA, X_E, X_N, euler_to_quat, wind_euler
from .f16_params import F16Params
from .gnc_5dof import F16GncController, GncCommand
from .gun_wez import GunWezConfig, GunWezModel, compute_wvr_geometry
from .rl_policy import (
    ACT_DIM,
    MlpActorCritic,
    RunningMeanStd,
    decode_tactical_action,
)

DEG2RAD = math.pi / 180.0
RAD2DEG = 180.0 / math.pi

K_ENEMIES = 2
M_ALLIES = 1
OWN_OBS_DIM = 9
ENEMY_OBS_DIM = 10
ALLY_OBS_DIM = 7
MULTI_OBS_DIM = OWN_OBS_DIM + K_ENEMIES * ENEMY_OBS_DIM + M_ALLIES * ALLY_OBS_DIM  # 36
GLOBAL_EXTRA_DIM = 8
CENTRAL_STATE_DIM = MULTI_OBS_DIM + GLOBAL_EXTRA_DIM  # 44

MAC_DIST_M = 30.0
MAC_WARN_DIST_M = 140.0
MAC_AVOID_DIST_M = 250.0
MAC_ENEMY_AVOID_DIST_M = 175.0

ACM_PATTERNS: tuple[str, ...] = (
    "Drag & Bag",
    "Bracket / Pincer",
    "Engaged / Free Fighter",
    "Defensive Split",
    "Mutual Support",
)


def classify_acm_pattern(
    dyn: F16Dof5Dynamics,
    own_states: list[np.ndarray],
    own_alive: np.ndarray,
    opp_states: list[np.ndarray],
    opp_alive: np.ndarray,
) -> tuple[str, list[str], str]:
    """공개 ACM 전술(Shaw 1985 Ch.8-9) 기준 5대 다기체 편대 교전 패턴 분류기.

    Returns:
        (pattern_name, per_agent_roles, short_detail)
    """
    n_own = len(own_states)
    roles = ["DEAD" if not own_alive[i] else "SUPPORT" for i in range(n_own)]
    alive_own = [i for i in range(n_own) if own_alive[i]]
    alive_opp = [j for j in range(len(opp_states)) if opp_alive[j]]

    if not alive_own or not alive_opp:
        return "Mutual Support", roles, "Engagement concluded"
    if len(alive_own) == 1:
        roles[alive_own[0]] = "ENGAGED"
        return "Engaged / Free Fighter", roles, f"B{alive_own[0]+1} solo BFM"

    own_obs = {i: dyn.observables(own_states[i]) for i in alive_own}
    opp_obs = {j: dyn.observables(opp_states[j]) for j in alive_opp}

    # 기하학 행렬 사전 계산: geom_map[(i, j)] = own i -> opp j
    geom_map: dict[tuple[int, int], Any] = {}
    for i in alive_own:
        for j in alive_opp:
            geom_map[(i, j)] = compute_wvr_geometry(
                own_obs[i].pos_ned, own_obs[i].vel_ned, own_obs[i].nose_ned,
                opp_obs[j].pos_ned, opp_obs[j].vel_ned, opp_obs[j].nose_ned,
            )

    # 1) Drag & Bag: 아군 i가 적기 j의 전방 유인(DRAG), 다른 아군 k가 적기 j의 6시 후방 공격(BAG)
    for j in alive_opp:
        draggers = [
            i for i in alive_own
            if geom_map[(i, j)].range_m < 2400.0
            and geom_map[(i, j)].aa_rad * RAD2DEG > 110.0
            and geom_map[(i, j)].ata_tgt_rad * RAD2DEG < 55.0
        ]
        baggers = [
            k for k in alive_own
            if geom_map[(k, j)].range_m < 2600.0
            and geom_map[(k, j)].aa_rad * RAD2DEG < 65.0
            and geom_map[(k, j)].ata_rad * RAD2DEG < 55.0
        ]
        for i in draggers:
            for k in baggers:
                if i != k:
                    for m in alive_own:
                        roles[m] = "FREE"
                    roles[i] = "DRAG"
                    roles[k] = "BAG"
                    return "Drag & Bag", roles, f"B{i+1} drags R{j+1}, B{k+1} bags 6-o'clock"

    # 2) Defensive Split: 위협받는 아군이 존재하고 편대 속도 벡터/고도가 분리 기동
    threatened = [
        i for i in alive_own
        if any(
            geom_map[(i, j)].range_m < 2500.0
            and geom_map[(i, j)].aa_rad * RAD2DEG > 115.0
            and geom_map[(i, j)].ata_tgt_rad * RAD2DEG < 45.0
            for j in alive_opp
        )
    ]
    if threatened:
        for i in threatened:
            vi = own_obs[i].vel_ned / max(float(np.linalg.norm(own_obs[i].vel_ned)), 1e-6)
            for k in alive_own:
                if k == i:
                    continue
                vk = own_obs[k].vel_ned / max(float(np.linalg.norm(own_obs[k].vel_ned)), 1e-6)
                cos_ang = float(np.dot(vi, vk))
                d_alt = abs(float(own_states[i][ALT]) - float(own_states[k][ALT]))
                if cos_ang < 0.35 or d_alt > 450.0:
                    for m in alive_own:
                        roles[m] = "DEF-SPLIT" if m in threatened else "SPLIT-SUP"
                    return "Defensive Split", roles, f"B{i+1} threatened, formation splits"

    # 3) Bracket / Pincer: 두 아군이 적기 기준 양익(>=55 deg 사잇각)에서 동시 압박
    for j in alive_opp:
        attackers = [
            i for i in alive_own
            if geom_map[(i, j)].range_m < 3600.0
            and geom_map[(i, j)].ata_rad * RAD2DEG < 75.0
        ]
        if len(attackers) >= 2:
            e_pos = opp_obs[j].pos_ned
            best_pair: tuple[float, int, int] | None = None
            for idx_a in range(len(attackers)):
                for idx_b in range(idx_a + 1, len(attackers)):
                    ia, ib = attackers[idx_a], attackers[idx_b]
                    va = own_obs[ia].pos_ned - e_pos
                    vb = own_obs[ib].pos_ned - e_pos
                    na = max(float(np.linalg.norm(va)), 1e-6)
                    nb = max(float(np.linalg.norm(vb)), 1e-6)
                    ang_deg = math.degrees(math.acos(float(np.clip(np.dot(va, vb) / (na * nb), -1.0, 1.0))))
                    if ang_deg >= 55.0:
                        if best_pair is None or ang_deg > best_pair[0]:
                            best_pair = (ang_deg, ia, ib)
            if best_pair is not None:
                ang_deg, ia, ib = best_pair
                for m in alive_own:
                    roles[m] = "FREE"
                roles[ia] = "PINCER-L"
                roles[ib] = "PINCER-R"
                return "Bracket / Pincer", roles, f"B{ia+1}/B{ib+1} bracket R{j+1} ({ang_deg:.0f} deg)"

    # 4) Engaged / Free Fighter: 최소 1기 근접 BFM 교전(< 1800 m) + 다른 기체 거리/에너지 여유 대기
    min_rng = {i: min(geom_map[(i, j)].range_m for j in alive_opp) for i in alive_own}
    engaged = [i for i in alive_own if min_rng[i] < 1800.0]
    if engaged:
        closest_eng = min(engaged, key=lambda i: min_rng[i])
        free_candidates = [
            k for k in alive_own
            if k != closest_eng and (min_rng[k] >= 1700.0 or min_rng[k] > min_rng[closest_eng] + 450.0)
        ]
        if free_candidates:
            for m in alive_own:
                roles[m] = "FREE" if m in free_candidates else "ENGAGED"
            return "Engaged / Free Fighter", roles, f"B{closest_eng+1} engaged, B{free_candidates[0]+1} free support"

    # 5) Mutual Support: 편대 진입 전/재정비/상호 6시 엄호
    for m in alive_own:
        roles[m] = "SUPPORT"
    return "Mutual Support", roles, "Tactical formation mutual support"


class TeamPilotProtocol(Protocol):
    """다기체 편대 제어 프로토콜."""

    def reset(self) -> None: ...

    def decide_team(
        self,
        own_states: list[np.ndarray],
        own_alive: np.ndarray,
        own_health: np.ndarray,
        own_ammo: np.ndarray,
        opp_states: list[np.ndarray],
        opp_alive: np.ndarray,
        opp_health: np.ndarray,
        dt: float = 0.02,
    ) -> tuple[list[GncCommand], list[bool], list[int]]: ...


@dataclass(frozen=True)
class MultiEpisodeSummary:
    """다기체 WVR 교전 에피소드 결과 요약."""

    n_blue: int
    n_red: int
    setup: str
    winner: str  # "blue" | "red" | "draw"
    reason: str
    duration_s: float
    steps: int
    blue_alive: int
    red_alive: int
    blue_total_health: float
    red_total_health: float
    blue_wez_time_s: float
    red_wez_time_s: float
    blue_avg_j_lambda: float
    red_avg_j_lambda: float
    blue_min_alt_m: float
    blue_min_speed_mps: float
    red_min_alt_m: float
    red_min_speed_mps: float
    blue_stalls: int
    red_stalls: int
    blue_deck_deaths: int
    red_deck_deaths: int
    mac_count: int
    nan_detected: bool


def _rel_az_el(own_x: np.ndarray, los_unit: np.ndarray) -> tuple[float, float]:
    """자기 속도(Wind, mu=0) 기준 부호 있는 상대 방위각(우+)·고각(상+)."""
    chi, gamma, _ = wind_euler(own_x)
    c_chi, s_chi = math.cos(chi), math.sin(chi)
    c_gam, s_gam = math.cos(gamma), math.sin(gamma)
    x0 = np.array([c_gam * c_chi, c_gam * s_chi, -s_gam], dtype=float)
    y0 = np.array([-s_chi, c_chi, 0.0], dtype=float)
    z0 = np.array([s_gam * c_chi, s_gam * s_chi, c_gam], dtype=float)

    lx = float(np.dot(los_unit, x0))
    ly = float(np.dot(los_unit, y0))
    lz = float(-np.dot(los_unit, z0))
    return math.atan2(ly, lx), math.atan2(lz, math.hypot(lx, ly))


def _is_under_threat(
    dyn: F16Dof5Dynamics,
    ally_x: np.ndarray,
    opp_states: list[np.ndarray],
    opp_alive: np.ndarray,
) -> bool:
    """아군 기체가 생존 적기의 6시 위협권(range<2500m, AA>115°, ATA_tgt<45°)에 있는지 판정."""
    a_obs = dyn.observables(ally_x)
    for j, alive in enumerate(opp_alive):
        if not alive:
            continue
        e_obs = dyn.observables(opp_states[j])
        geom = compute_wvr_geometry(
            a_obs.pos_ned, a_obs.vel_ned, a_obs.nose_ned,
            e_obs.pos_ned, e_obs.vel_ned, e_obs.nose_ned,
        )
        if (
            geom.range_m < 2500.0
            and geom.aa_rad * RAD2DEG > 115.0
            and geom.ata_tgt_rad * RAD2DEG < 45.0
        ):
            return True
    return False


def extract_multi_agent_obs(
    dyn: F16Dof5Dynamics,
    agent_idx: int,
    own_states: list[np.ndarray],
    own_alive: np.ndarray,
    own_health: np.ndarray,
    own_ammo: np.ndarray,
    opp_states: list[np.ndarray],
    opp_alive: np.ndarray,
    opp_health: np.ndarray,
    ammo_capacity: float = 511.0,
) -> tuple[np.ndarray, int]:
    """CTDE 분산 관측 36D 벡터 및 1순위 표적(최근접 생존 적기 인덱스, 없으면 -1)을 반환한다.

    구성 (2:2 / 4:4 완전 동일 차원):
    - Own (9D): alt, va, gamma, mu, nz, mach, health, ammo_frac, alive_ratio_diff
    - Nearest K=2 alive enemies (2 x 10D = 20D):
      [present, rel_az/pi, rel_el/(pi/2), range/5000, vc/400, aa/pi, ata/pi, ata_tgt/pi, d_alt/3000, health]
    - Nearest M=1 alive ally (1 x 7D = 7D):
      [present, rel_az/pi, rel_el/(pi/2), range/5000, d_alt/3000, health, under_threat]
    """
    obs = np.zeros(MULTI_OBS_DIM, dtype=np.float32)
    if not own_alive[agent_idx]:
        return obs, -1

    own_x = own_states[agent_idx]
    own_o = dyn.observables(own_x)
    _, gamma, mu = wind_euler(own_x)

    n_own = max(1, len(own_states))
    n_opp = max(1, len(opp_states))
    alive_diff = (float(np.sum(own_alive)) / n_own) - (float(np.sum(opp_alive)) / n_opp)

    obs[0:9] = [
        float(own_x[ALT]) / 10000.0,
        float(own_x[VA]) / 350.0,
        gamma / (0.5 * math.pi),
        mu / math.pi,
        own_o.nz / 9.0,
        own_o.mach / 2.0,
        float(own_health[agent_idx]),
        float(own_ammo[agent_idx]) / max(1.0, ammo_capacity),
        alive_diff,
    ]

    # 생존 적기를 거리순 정렬 후 상위 K=2대 추출
    enemy_entries: list[tuple[float, int, Any, Any]] = []
    for j in range(len(opp_states)):
        if not opp_alive[j]:
            continue
        e_o = dyn.observables(opp_states[j])
        geom = compute_wvr_geometry(
            own_o.pos_ned, own_o.vel_ned, own_o.nose_ned,
            e_o.pos_ned, e_o.vel_ned, e_o.nose_ned,
        )
        enemy_entries.append((geom.range_m, j, e_o, geom))
    enemy_entries.sort(key=lambda item: item[0])

    primary_target = enemy_entries[0][1] if enemy_entries else -1
    base = OWN_OBS_DIM
    for k in range(min(K_ENEMIES, len(enemy_entries))):
        _, j, _, geom = enemy_entries[k]
        rel_az, rel_el = _rel_az_el(own_x, geom.los_unit)
        slot = base + k * ENEMY_OBS_DIM
        obs[slot : slot + ENEMY_OBS_DIM] = [
            1.0,
            rel_az / math.pi,
            rel_el / (0.5 * math.pi),
            min(geom.range_m, 15000.0) / 5000.0,
            max(-800.0, min(800.0, geom.closing_speed_mps)) / 400.0,
            geom.aa_rad / math.pi,
            geom.ata_rad / math.pi,
            geom.ata_tgt_rad / math.pi,
            (float(opp_states[j][ALT]) - float(own_x[ALT])) / 3000.0,
            float(opp_health[j]),
        ]

    # 생존 아군(자기 제외) 중 최근접 M=1대 추출
    ally_entries: list[tuple[float, int, Any]] = []
    for k in range(len(own_states)):
        if k == agent_idx or not own_alive[k]:
            continue
        a_o = dyn.observables(own_states[k])
        rel = a_o.pos_ned - own_o.pos_ned
        dist = float(np.linalg.norm(rel))
        los = rel / max(dist, 1e-6)
        ally_entries.append((dist, k, los))
    ally_entries.sort(key=lambda item: item[0])

    ally_base = OWN_OBS_DIM + K_ENEMIES * ENEMY_OBS_DIM
    for m in range(min(M_ALLIES, len(ally_entries))):
        dist, k, los = ally_entries[m]
        rel_az, rel_el = _rel_az_el(own_x, los)
        threat = 1.0 if _is_under_threat(dyn, own_states[k], opp_states, opp_alive) else 0.0
        slot = ally_base + m * ALLY_OBS_DIM
        obs[slot : slot + ALLY_OBS_DIM] = [
            1.0,
            rel_az / math.pi,
            rel_el / (0.5 * math.pi),
            min(dist, 15000.0) / 5000.0,
            (float(own_states[k][ALT]) - float(own_x[ALT])) / 3000.0,
            float(own_health[k]),
            threat,
        ]

    return obs, primary_target


def extract_global_summary(
    own_states: list[np.ndarray],
    own_alive: np.ndarray,
    own_health: np.ndarray,
    opp_states: list[np.ndarray],
    opp_alive: np.ndarray,
    opp_health: np.ndarray,
    sim_time_s: float,
    max_time_s: float,
) -> np.ndarray:
    """CTDE Centralized Critic용 8D 팀 전역 상태 요약."""
    n_own = max(1, len(own_states))
    n_opp = max(1, len(opp_states))
    own_alive_idx = [i for i in range(len(own_states)) if own_alive[i]]
    opp_alive_idx = [j for j in range(len(opp_states)) if opp_alive[j]]

    own_alt = float(np.mean([own_states[i][ALT] for i in own_alive_idx])) if own_alive_idx else 0.0
    opp_alt = float(np.mean([opp_states[j][ALT] for j in opp_alive_idx])) if opp_alive_idx else 0.0
    own_va = float(np.mean([own_states[i][VA] for i in own_alive_idx])) if own_alive_idx else 0.0
    opp_va = float(np.mean([opp_states[j][VA] for j in opp_alive_idx])) if opp_alive_idx else 0.0

    return np.array([
        float(len(own_alive_idx)) / n_own,
        float(len(opp_alive_idx)) / n_opp,
        float(np.sum(own_health)) / n_own,
        float(np.sum(opp_health)) / n_opp,
        own_alt / 10000.0,
        opp_alt / 10000.0,
        (own_va - opp_va) / 350.0,
        min(1.0, sim_time_s / max(1.0, max_time_s)),
    ], dtype=np.float32)


def _apply_ally_separation(
    dyn: F16Dof5Dynamics,
    agent_idx: int,
    own_states: list[np.ndarray],
    own_alive: np.ndarray,
    cmd: GncCommand,
    opp_states: list[np.ndarray] | None = None,
    opp_alive: np.ndarray | None = None,
) -> GncCommand:
    """아군(< 250 m) 및 적기(< 175 m) 근접 시 반발 가속도를 주입해 공중충돌(MAC < 30 m)을 회피한다."""
    own_x = own_states[agent_idx]
    own_o = dyn.observables(own_x)
    repulse = np.zeros(3, dtype=float)
    min_dist = 1e9
    for k in range(len(own_states)):
        if k == agent_idx or not own_alive[k]:
            continue
        other_o = dyn.observables(own_states[k])
        diff = own_o.pos_ned - other_o.pos_ned
        dist = float(np.linalg.norm(diff))
        if dist < MAC_AVOID_DIST_M:
            min_dist = min(min_dist, dist)
            away = diff / max(dist, 1.0)
            # 수평·수직 약간의 비대칭을 주어 정면 교착 방지
            if abs(float(away[2])) < 0.2:
                away[2] += 0.30 if agent_idx % 2 == 0 else -0.30
                away /= max(float(np.linalg.norm(away)), 1e-6)
            weight = ((MAC_AVOID_DIST_M - dist) / MAC_AVOID_DIST_M) ** 2
            repulse += away * (85.0 * weight)

    if opp_states is not None and opp_alive is not None:
        for j in range(len(opp_states)):
            if not opp_alive[j]:
                continue
            opp_o = dyn.observables(opp_states[j])
            diff = own_o.pos_ned - opp_o.pos_ned
            dist = float(np.linalg.norm(diff))
            if dist < MAC_ENEMY_AVOID_DIST_M:
                min_dist = min(min_dist, dist)
                away = diff / max(dist, 1.0)
                # 접근속도가 양수(충돌 코스)일 때 수직·횡방향 이탈 가중
                v_rel = own_o.vel_ned - opp_o.vel_ned
                closing = -float(np.dot(v_rel, away))
                close_boost = 1.0 + max(0.0, closing) / 150.0
                if abs(float(away[2])) < 0.2:
                    away[2] += 0.35 if agent_idx % 2 == 0 else -0.35
                    away /= max(float(np.linalg.norm(away)), 1e-6)
                weight = ((MAC_ENEMY_AVOID_DIST_M - dist) / MAC_ENEMY_AVOID_DIST_M) ** 2
                repulse += away * (90.0 * weight * close_boost)

    if min_dist >= MAC_AVOID_DIST_M:
        return cmd

    v_u = own_o.vel_ned / max(float(np.linalg.norm(own_o.vel_ned)), 1e-6)
    repulse = repulse - float(np.dot(repulse, v_u)) * v_u
    if cmd.mode == "accel" and cmd.acc_cmd_ned is not None:
        if min_dist < 100.0:
            # 초근접 충돌 임박 시 추격 가속도 감쇠 후 회피 가속도 우선
            blend = max(0.15, (min_dist - 35.0) / 65.0)
            return GncCommand(
                mode="accel",
                acc_cmd_ned=blend * cmd.acc_cmd_ned + 1.35 * repulse,
                speed_mps=cmd.speed_mps,
                throttle_cmd=cmd.throttle_cmd,
            )
        return GncCommand(
            mode="accel",
            acc_cmd_ned=cmd.acc_cmd_ned + repulse,
            speed_mps=cmd.speed_mps,
            throttle_cmd=cmd.throttle_cmd,
        )
    # 비-accel 명령일 때 근접(< 95 m)하면 긴급 회피 accel 모드로 전환
    if min_dist < 95.0:
        return GncCommand(
            mode="accel",
            acc_cmd_ned=repulse * 1.5,
            speed_mps=max(185.0, float(own_x[VA])),
        )
    return cmd


class MultiRuleBfmTeam:
    """Engaged / Free Fighter 역할 분화 기반 다기체 규칙 편대 (`2v2`, `4v4` 공용).

    1) 아군 6시 위협 적기를 최우선 탐지해 유휴 Free Fighter를 구원 요격에 배정한다.
    2) 나머지 아군은 생존 적기에 대해 중복을 최소화하며 최근접 분산 배정한다.
    3) 각 기체는 개별 `RuleBasedBfmPilot` + 아군 충돌 회피 분리를 수행한다.
    """

    def __init__(
        self,
        dyn: F16Dof5Dynamics,
        n_agents: int,
        wez_cfg: GunWezConfig | None = None,
    ) -> None:
        self.dyn = dyn
        self.n_agents = n_agents
        self.wez_cfg = wez_cfg or GunWezConfig.jang_2012()
        self.pilots = [RuleBasedBfmPilot(dyn, self.wez_cfg) for _ in range(n_agents)]

    def reset(self) -> None:
        for p in self.pilots:
            p.reset()

    def _assign_targets(
        self,
        own_states: list[np.ndarray],
        own_alive: np.ndarray,
        opp_states: list[np.ndarray],
        opp_alive: np.ndarray,
    ) -> list[int]:
        alive_own = [i for i in range(len(own_states)) if own_alive[i]]
        alive_opp = [j for j in range(len(opp_states)) if opp_alive[j]]
        assignments = [-1] * len(own_states)
        if not alive_own or not alive_opp:
            return assignments

        own_obs = {i: self.dyn.observables(own_states[i]) for i in alive_own}
        opp_obs = {j: self.dyn.observables(opp_states[j]) for j in alive_opp}

        # 1) 아군 6시 위협 적기 식별: (위협받는 아군, 위협하는 적기, 거리)
        threats: list[tuple[float, int, int]] = []
        threatened_allies: set[int] = set()
        for i in alive_own:
            for j in alive_opp:
                geom = compute_wvr_geometry(
                    own_obs[i].pos_ned, own_obs[i].vel_ned, own_obs[i].nose_ned,
                    opp_obs[j].pos_ned, opp_obs[j].vel_ned, opp_obs[j].nose_ned,
                )
                if (
                    geom.range_m < 2400.0
                    and geom.aa_rad * RAD2DEG > 115.0
                    and geom.ata_tgt_rad * RAD2DEG < 45.0
                ):
                    threats.append((geom.range_m, i, j))
                    threatened_allies.add(i)
        threats.sort(key=lambda item: item[0])

        assigned_opp_count: dict[int, int] = {j: 0 for j in alive_opp}

        # Free Fighter(위협받지 않은 아군)를 위협 적기 요격에 최우선 배정
        for _, victim_i, threat_j in threats:
            candidates = [
                i for i in alive_own
                if assignments[i] == -1 and i != victim_i and i not in threatened_allies
            ]
            if not candidates:
                continue
            best_helper = min(
                candidates,
                key=lambda idx: float(np.linalg.norm(own_obs[idx].pos_ned - opp_obs[threat_j].pos_ned)),
            )
            assignments[best_helper] = threat_j
            assigned_opp_count[threat_j] += 1

        # 2) 미배정 아군들을 적기 분산 배정 (이미 배정된 적기에 페널티 부여)
        for i in alive_own:
            if assignments[i] != -1:
                continue
            best_j = min(
                alive_opp,
                key=lambda j: (
                    float(np.linalg.norm(own_obs[i].pos_ned - opp_obs[j].pos_ned))
                    + 1800.0 * assigned_opp_count[j]
                ),
            )
            assignments[i] = best_j
            assigned_opp_count[best_j] += 1

        return assignments

    def decide_team(
        self,
        own_states: list[np.ndarray],
        own_alive: np.ndarray,
        own_health: np.ndarray,
        own_ammo: np.ndarray,
        opp_states: list[np.ndarray],
        opp_alive: np.ndarray,
        opp_health: np.ndarray,
        dt: float = 0.02,
    ) -> tuple[list[GncCommand], list[bool], list[int]]:
        targets = self._assign_targets(own_states, own_alive, opp_states, opp_alive)
        cmds: list[GncCommand] = []
        fires: list[bool] = []
        for i in range(len(own_states)):
            tgt_j = targets[i]
            if not own_alive[i] or tgt_j < 0:
                cmds.append(GncCommand(mode="hsa", heading_rad=0.0, speed_mps=210.0, alt_m=3000.0))
                fires.append(False)
                continue
            cmd, fire, _ = self.pilots[i].decide(
                own_states[i], opp_states[tgt_j], float(own_health[i]), float(own_ammo[i]), dt
            )
            cmd = _apply_ally_separation(self.dyn, i, own_states, own_alive, cmd)
            cmds.append(cmd)
            fires.append(fire)
        return cmds, fires, targets


class MultiRlBfmPilot:
    """파라미터 공유 순수 NumPy 다기체 분산 RL 추론기 (`2v2`, `4v4` 공용).

    - `.npz` 체크포인트 로드(PyTorch 불필요) -> 기체별 36D 로컬 관측 -> 공유 Actor 추론.
    - 아군 근접 분리 보정 및 Hard Deck & 저속 RTA 적용.
    """

    def __init__(
        self,
        dyn: F16Dof5Dynamics,
        policy: MlpActorCritic,
        obs_rms: RunningMeanStd | None = None,
        wez_cfg: GunWezConfig | None = None,
        deterministic: bool = True,
        seed: int = 0,
    ) -> None:
        self.dyn = dyn
        self.policy = policy
        self.obs_rms = obs_rms
        self.wez_cfg = wez_cfg or GunWezConfig.jang_2012()
        self.deterministic = deterministic
        self._seed = seed
        self._rng = np.random.default_rng(seed)

    @classmethod
    def from_npz(
        cls,
        dyn: F16Dof5Dynamics,
        path: str | Path,
        wez_cfg: GunWezConfig | None = None,
        deterministic: bool = True,
    ) -> MultiRlBfmPilot:
        policy, rms, _ = MlpActorCritic.load_npz(path)
        return cls(dyn=dyn, policy=policy, obs_rms=rms, wez_cfg=wez_cfg, deterministic=deterministic)

    def reset(self) -> None:
        self._rng = np.random.default_rng(self._seed)

    def decide_team(
        self,
        own_states: list[np.ndarray],
        own_alive: np.ndarray,
        own_health: np.ndarray,
        own_ammo: np.ndarray,
        opp_states: list[np.ndarray],
        opp_alive: np.ndarray,
        opp_health: np.ndarray,
        dt: float = 0.02,
    ) -> tuple[list[GncCommand], list[bool], list[int]]:
        cmds: list[GncCommand] = []
        fires: list[bool] = []
        targets: list[int] = []
        ammo_cap = float(self.wez_cfg.ammo_capacity)

        for i in range(len(own_states)):
            if not own_alive[i]:
                cmds.append(GncCommand(mode="hsa", heading_rad=0.0, speed_mps=210.0, alt_m=3000.0))
                fires.append(False)
                targets.append(-1)
                continue
            raw_obs, tgt_j = extract_multi_agent_obs(
                self.dyn, i, own_states, own_alive, own_health, own_ammo,
                opp_states, opp_alive, opp_health, ammo_cap,
            )
            if tgt_j < 0:
                cmds.append(GncCommand(mode="hsa", heading_rad=0.0, speed_mps=210.0, alt_m=3000.0))
                fires.append(False)
                targets.append(-1)
                continue
            norm_obs = self.obs_rms.normalize(raw_obs) if self.obs_rms is not None else raw_obs
            action, _, _ = self.policy.act(norm_obs, rng=self._rng, deterministic=self.deterministic)
            cmd, fire = decode_tactical_action(
                self.dyn, own_states[i], opp_states[tgt_j], action, self.wez_cfg, float(own_ammo[i])
            )
            cmd = _apply_ally_separation(self.dyn, i, own_states, own_alive, cmd, opp_states, opp_alive)
            cmds.append(cmd)
            fires.append(fire)
            targets.append(tgt_j)
        return cmds, fires, targets


class MultiRandomTeam:
    """미학습 랜덤 가중치 MLP 다기체 기준 팀."""

    def __init__(self, dyn: F16Dof5Dynamics, wez_cfg: GunWezConfig | None = None, seed: int = 0) -> None:
        pol = MlpActorCritic(obs_dim=MULTI_OBS_DIM, act_dim=ACT_DIM, hidden=64, seed=seed + 777)
        rng = np.random.default_rng(seed + 777)
        pol.actor_params["w3"] = rng.standard_normal(pol.actor_params["w3"].shape) * 0.8
        pol.actor_params["b3"] = rng.uniform(-0.85, 0.85, size=pol.actor_params["b3"].shape)
        self._pilot = MultiRlBfmPilot(dyn, pol, obs_rms=None, wez_cfg=wez_cfg, deterministic=True, seed=seed)

    def reset(self) -> None:
        self._pilot.reset()

    def decide_team(
        self, own_states, own_alive, own_health, own_ammo, opp_states, opp_alive, opp_health, dt=0.02
    ):
        return self._pilot.decide_team(
            own_states, own_alive, own_health, own_ammo, opp_states, opp_alive, opp_health, dt
        )


class MultiWvrBfmEnv:
    """2:2 / 4:4 다기체 F-16 WVR 공중교전 환경 (CTDE MAPPO 및 편대 평가 공용)."""

    obs_dim: int = MULTI_OBS_DIM
    act_dim: int = ACT_DIM
    central_state_dim: int = CENTRAL_STATE_DIM

    def __init__(
        self,
        n_blue: int = 2,
        n_red: int = 2,
        params: F16Params | None = None,
        wez_cfg: GunWezConfig | None = None,
        dt: float = 0.02,
        max_time_s: float | None = None,
        rta_enabled: bool = True,
        domain_rand: bool = False,
        obs_pos_sigma_max_m: float = 12.0,
        obs_vel_sigma_max_mps: float = 1.2,
        wide_range_bounds_m: tuple[float, float] = (1000.0, 20000.0),
        wide_speed_bounds_mps: tuple[float, float] = (160.0, 320.0),
        wide_alt_bounds_m: tuple[float, float] = (1500.0, 6500.0),
        wide_att_max_deg: float = 30.0,
    ) -> None:
        self.n_blue = int(n_blue)
        self.n_red = int(n_red)
        self.params = params or F16Params.jang_2012()
        self.dyn = F16Dof5Dynamics(self.params)
        self.wez_cfg = wez_cfg or GunWezConfig.jang_2012()
        self.dt = dt
        self.max_time_s = (160.0 if domain_rand else 75.0) if max_time_s is None else float(max_time_s)
        self.rta_enabled = rta_enabled
        self.domain_rand = bool(domain_rand)
        self.obs_pos_sigma_max_m = float(obs_pos_sigma_max_m)
        self.obs_vel_sigma_max_mps = float(obs_vel_sigma_max_mps)
        self.wide_range_bounds_m = (float(wide_range_bounds_m[0]), float(wide_range_bounds_m[1]))
        self.wide_speed_bounds_mps = (float(wide_speed_bounds_mps[0]), float(wide_speed_bounds_mps[1]))
        self.wide_alt_bounds_m = (float(wide_alt_bounds_m[0]), float(wide_alt_bounds_m[1]))
        self.wide_att_max_deg = float(wide_att_max_deg)
        self.ep_obs_pos_sigma_m = 0.0
        self.ep_obs_vel_sigma_mps = 0.0

        self.blue_gnc = [F16GncController(self.dyn, rta_enabled=rta_enabled) for _ in range(self.n_blue)]
        self.red_gnc = [F16GncController(self.dyn, rta_enabled=rta_enabled) for _ in range(self.n_red)]
        self.blue_gun = [GunWezModel(self.wez_cfg) for _ in range(self.n_blue)]
        self.red_gun = [GunWezModel(self.wez_cfg) for _ in range(self.n_red)]

        self.rng = np.random.default_rng(0)
        self.blue_x: list[np.ndarray] = [np.zeros(STATE_SIZE) for _ in range(self.n_blue)]
        self.red_x: list[np.ndarray] = [np.zeros(STATE_SIZE) for _ in range(self.n_red)]
        self.blue_health = np.ones(self.n_blue, dtype=float)
        self.red_health = np.ones(self.n_red, dtype=float)
        self.blue_alive = np.ones(self.n_blue, dtype=bool)
        self.red_alive = np.ones(self.n_red, dtype=bool)
        self.blue_death_reason = [""] * self.n_blue
        self.red_death_reason = [""] * self.n_red

        self.sim_time = 0.0
        self.step_count = 0
        self.setup_name = "neutral"
        self.blue_wez_time = 0.0
        self.red_wez_time = 0.0
        self.blue_j_sum = 0.0
        self.red_j_sum = 0.0
        self.blue_j_cnt = 0
        self.red_j_cnt = 0
        self.blue_min_alt = 1e9
        self.red_min_alt = 1e9
        self.blue_min_speed = 1e9
        self.red_min_speed = 1e9
        self.blue_stalls = 0
        self.red_stalls = 0
        self.blue_deck_deaths = 0
        self.red_deck_deaths = 0
        self.mac_count = 0

    def _formation_offsets(self, n: int) -> list[tuple[float, float, float]]:
        """충돌 안전 편대 초기 오프셋 (dN, dE, dAlt) [m]."""
        if n == 1:
            return [(0.0, 0.0, 0.0)]
        if n == 2:
            return [(0.0, -320.0, 0.0), (-150.0, 320.0, 140.0)]
        # 4기 finger-four / box 편대
        offsets: list[tuple[float, float, float]] = []
        for idx in range(n):
            row = idx // 2
            col = idx % 2
            dn = -260.0 * row - 120.0 * col
            de = (-450.0 if col == 0 else 450.0) + (180.0 if row % 2 == 1 else -180.0)
            dalt = 120.0 * (idx % 3 - 1)
            offsets.append((dn, de, dalt))
        return offsets

    def _init_states(self, setup: str, domain_rand: bool | None = None) -> None:
        use_dr = self.domain_rand if domain_rand is None else bool(domain_rand)
        b_offs = self._formation_offsets(self.n_blue)
        r_offs = self._formation_offsets(self.n_red)

        if use_dr or setup == "wide_dr":
            self.setup_name = "wide_dr"
            dist = float(self.rng.uniform(self.wide_range_bounds_m[0], self.wide_range_bounds_m[1]))
            bearing = float(self.rng.uniform(0.0, 2.0 * math.pi))
            b_alt = float(self.rng.uniform(self.wide_alt_bounds_m[0], self.wide_alt_bounds_m[1]))
            r_alt = float(self.rng.uniform(self.wide_alt_bounds_m[0], self.wide_alt_bounds_m[1]))
            b_hdg = float(self.rng.uniform(0.0, 2.0 * math.pi))
            r_hdg = float(self.rng.uniform(0.0, 2.0 * math.pi))
            att_rad = self.wide_att_max_deg * DEG2RAD

            r_center = (dist * math.cos(bearing), dist * math.sin(bearing), r_alt)
            cb, sb = math.cos(b_hdg), math.sin(b_hdg)
            cr, sr = math.cos(r_hdg), math.sin(r_hdg)

            self.blue_x = []
            for dn, de, dalt in b_offs:
                rn = dn * cb - de * sb
                re = dn * sb + de * cb
                alt = float(np.clip(b_alt + dalt + float(self.rng.uniform(-120.0, 120.0)), self.wide_alt_bounds_m[0], self.wide_alt_bounds_m[1]))
                va = float(self.rng.uniform(self.wide_speed_bounds_mps[0], self.wide_speed_bounds_mps[1]))
                chi = b_hdg + float(self.rng.uniform(-10.0, 10.0)) * DEG2RAD
                gamma = float(self.rng.uniform(-att_rad, att_rad))
                mu = float(self.rng.uniform(-att_rad, att_rad))
                st = self.dyn.make_state(rn, re, alt, va, chi)
                st[QW : QZ + 1] = euler_to_quat(chi, gamma, mu)
                self.blue_x.append(st)

            self.red_x = []
            for dn, de, dalt in r_offs:
                rn = dn * cr - de * sr
                re = dn * sr + de * cr
                alt = float(np.clip(r_center[2] + dalt + float(self.rng.uniform(-120.0, 120.0)), self.wide_alt_bounds_m[0], self.wide_alt_bounds_m[1]))
                va = float(self.rng.uniform(self.wide_speed_bounds_mps[0], self.wide_speed_bounds_mps[1]))
                chi = r_hdg + float(self.rng.uniform(-10.0, 10.0)) * DEG2RAD
                gamma = float(self.rng.uniform(-att_rad, att_rad))
                mu = float(self.rng.uniform(-att_rad, att_rad))
                st = self.dyn.make_state(r_center[0] + rn, r_center[1] + re, alt, va, chi)
                st[QW : QZ + 1] = euler_to_quat(chi, gamma, mu)
                self.red_x.append(st)
            return

        if setup == "random":
            setup = str(self.rng.choice(["offensive", "neutral", "defensive", "head_on"]))
        self.setup_name = setup

        if setup == "offensive":
            b_center, b_hdg, b_va = (0.0, 0.0, 3250.0), 0.0, 235.0
            r_center, r_hdg, r_va = (1550.0, 120.0, 3000.0), 0.0, 215.0
        elif setup == "defensive":
            b_center, b_hdg, b_va = (1550.0, 120.0, 3000.0), 0.0, 215.0
            r_center, r_hdg, r_va = (0.0, 0.0, 3250.0), 0.0, 235.0
        elif setup == "head_on":
            b_center, b_hdg, b_va = (0.0, 0.0, 3000.0), 0.0, 230.0
            r_center, r_hdg, r_va = (3400.0, 160.0, 3000.0), math.pi, 230.0
        else:  # neutral
            b_center, b_hdg, b_va = (0.0, -450.0, 3050.0), 0.0, 230.0
            r_center, r_hdg, r_va = (2700.0, 450.0, 3050.0), math.pi, 230.0

        self.blue_x = []
        for dn, de, dalt in b_offs:
            j_alt = float(self.rng.uniform(-90.0, 90.0))
            j_hdg = float(self.rng.uniform(-4.0, 4.0)) * DEG2RAD
            self.blue_x.append(
                self.dyn.make_state(
                    b_center[0] + dn,
                    b_center[1] + de,
                    b_center[2] + dalt + j_alt,
                    b_va,
                    b_hdg + j_hdg,
                )
            )
        self.red_x = []
        for dn, de, dalt in r_offs:
            j_alt = float(self.rng.uniform(-90.0, 90.0))
            j_hdg = float(self.rng.uniform(-4.0, 4.0)) * DEG2RAD
            # Red가 남향(pi)일 때는 오프셋 부호 반전
            sgn = -1.0 if abs(r_hdg) > 1.5 else 1.0
            self.red_x.append(
                self.dyn.make_state(
                    r_center[0] + sgn * dn,
                    r_center[1] + sgn * de,
                    r_center[2] + dalt + j_alt,
                    r_va,
                    r_hdg + j_hdg,
                )
            )

    def noisy_state(self, x: np.ndarray) -> np.ndarray:
        """정책 관측 전용 항법 가우시안 잡음 주입 (진리 동역학 무오염)."""
        if self.ep_obs_pos_sigma_m <= 0.0 and self.ep_obs_vel_sigma_mps <= 0.0:
            return x
        out = x.copy()
        if self.ep_obs_pos_sigma_m > 0.0:
            out[X_N] += float(self.rng.normal(0.0, self.ep_obs_pos_sigma_m))
            out[X_E] += float(self.rng.normal(0.0, self.ep_obs_pos_sigma_m))
            out[ALT] = max(100.0, float(out[ALT]) + float(self.rng.normal(0.0, self.ep_obs_pos_sigma_m)))
        if self.ep_obs_vel_sigma_mps > 0.0:
            out[VA] = max(50.0, float(out[VA]) + float(self.rng.normal(0.0, self.ep_obs_vel_sigma_mps)))
        return out

    def reset(
        self,
        *,
        seed: int | None = None,
        options: dict[str, Any] | None = None,
    ) -> tuple[np.ndarray, dict[str, Any]]:
        if seed is not None:
            self.rng = np.random.default_rng(seed)
        setup = "neutral" if options is None else str(options.get("setup", "neutral"))
        use_dr = self.domain_rand if options is None else bool(options.get("domain_rand", self.domain_rand))
        self._init_states(setup, domain_rand=use_dr)
        if use_dr or setup == "wide_dr":
            if options is not None and "obs_pos_sigma_m" in options:
                self.ep_obs_pos_sigma_m = float(options["obs_pos_sigma_m"])
            else:
                self.ep_obs_pos_sigma_m = float(self.rng.uniform(0.0, self.obs_pos_sigma_max_m))
            if options is not None and "obs_vel_sigma_mps" in options:
                self.ep_obs_vel_sigma_mps = float(options["obs_vel_sigma_mps"])
            else:
                self.ep_obs_vel_sigma_mps = float(self.rng.uniform(0.0, self.obs_vel_sigma_max_mps))
        else:
            self.ep_obs_pos_sigma_m = 0.0 if options is None else float(options.get("obs_pos_sigma_m", 0.0))
            self.ep_obs_vel_sigma_mps = 0.0 if options is None else float(options.get("obs_vel_sigma_mps", 0.0))

        for g in self.blue_gnc + self.red_gnc:
            g.reset()
        for gun in self.blue_gun + self.red_gun:
            gun.reset()

        self.blue_health = np.ones(self.n_blue, dtype=float)
        self.red_health = np.ones(self.n_red, dtype=float)
        self.blue_alive = np.ones(self.n_blue, dtype=bool)
        self.red_alive = np.ones(self.n_red, dtype=bool)
        self.blue_death_reason = [""] * self.n_blue
        self.red_death_reason = [""] * self.n_red

        self.sim_time = 0.0
        self.step_count = 0
        self.blue_wez_time = 0.0
        self.red_wez_time = 0.0
        self.blue_j_sum = 0.0
        self.red_j_sum = 0.0
        self.blue_j_cnt = 0
        self.red_j_cnt = 0
        self.blue_min_alt = min(float(x[ALT]) for x in self.blue_x)
        self.red_min_alt = min(float(x[ALT]) for x in self.red_x)
        self.blue_min_speed = min(float(x[VA]) for x in self.blue_x)
        self.red_min_speed = min(float(x[VA]) for x in self.red_x)
        self.blue_stalls = 0
        self.red_stalls = 0
        self.blue_deck_deaths = 0
        self.red_deck_deaths = 0
        self.mac_count = 0

        obs, targets = self.get_blue_obs()
        return obs, {"setup": self.setup_name, "blue_targets": targets}

    def get_blue_ammo(self) -> np.ndarray:
        return np.array([g.ammo for g in self.blue_gun], dtype=float)

    def get_red_ammo(self) -> np.ndarray:
        return np.array([g.ammo for g in self.red_gun], dtype=float)

    def get_blue_obs(self) -> tuple[np.ndarray, list[int]]:
        """Blue 팀 전체의 분산 관측 (n_blue, 36) 및 1순위 표적 목록."""
        obs_mat = np.zeros((self.n_blue, MULTI_OBS_DIM), dtype=np.float32)
        targets: list[int] = []
        ammo = self.get_blue_ammo()
        cap = float(self.wez_cfg.ammo_capacity)
        b_states = [self.noisy_state(x) for x in self.blue_x] if (self.ep_obs_pos_sigma_m > 0.0 or self.ep_obs_vel_sigma_mps > 0.0) else self.blue_x
        r_states = [self.noisy_state(x) for x in self.red_x] if (self.ep_obs_pos_sigma_m > 0.0 or self.ep_obs_vel_sigma_mps > 0.0) else self.red_x
        for i in range(self.n_blue):
            o, tgt = extract_multi_agent_obs(
                self.dyn, i, b_states, self.blue_alive, self.blue_health, ammo,
                r_states, self.red_alive, self.red_health, cap,
            )
            obs_mat[i] = o
            targets.append(tgt)
        return obs_mat, targets

    def get_central_states(self, blue_obs: np.ndarray) -> np.ndarray:
        """CTDE Centralized Critic 입력 (n_blue, 44)."""
        gs = extract_global_summary(
            self.blue_x, self.blue_alive, self.blue_health,
            self.red_x, self.red_alive, self.red_health,
            self.sim_time, self.max_time_s,
        )
        out = np.zeros((self.n_blue, CENTRAL_STATE_DIM), dtype=np.float32)
        for i in range(self.n_blue):
            out[i, :MULTI_OBS_DIM] = blue_obs[i]
            out[i, MULTI_OBS_DIM:] = gs
        return out

    def _select_best_wez_target(
        self,
        shooter_obs: Any,
        opp_obs_list: list[Any],
        opp_alive: np.ndarray,
        preferred_idx: int,
    ) -> int:
        """사격 판정 대상: 생존 적기 중 ATA가 가장 작고 WEZ 거리권에 가까운 기체."""
        best_j = -1
        best_score = 1e9
        for j in range(len(opp_obs_list)):
            if not opp_alive[j]:
                continue
            geom = compute_wvr_geometry(
                shooter_obs.pos_ned, shooter_obs.vel_ned, shooter_obs.nose_ned,
                opp_obs_list[j].pos_ned, opp_obs_list[j].vel_ned, opp_obs_list[j].nose_ned,
            )
            score = geom.ata_rad + 0.0002 * geom.range_m
            if j == preferred_idx:
                score -= 0.02
            if score < best_score:
                best_score = score
                best_j = j
        return best_j

    def step_team_commands(
        self,
        blue_cmds: list[GncCommand],
        blue_fires: list[bool],
        red_cmds: list[GncCommand],
        red_fires: list[bool],
        blue_targets: list[int] | None = None,
        red_targets: list[int] | None = None,
    ) -> tuple[np.ndarray, np.ndarray, bool, bool, dict[str, Any]]:
        """양 팀 명령으로 1 물리 스텝(dt=0.02s) 진행한다.

        Returns:
            (next_blue_obs, blue_rewards [n_blue], terminated, truncated, info)
        """
        blue_rewards = np.zeros(self.n_blue, dtype=np.float64)
        b_targets = blue_targets if blue_targets is not None else [-1] * self.n_blue
        r_targets = red_targets if red_targets is not None else [-1] * self.n_red

        # 1) 물리 적분 (생존 기체만)
        b_obs_list: list[Any] = [None] * self.n_blue
        r_obs_list: list[Any] = [None] * self.n_red
        for i in range(self.n_blue):
            if self.blue_alive[i]:
                u = self.blue_gnc[i].compute(self.blue_x[i], blue_cmds[i], self.dt)
                self.blue_x[i] = self.dyn.step_rk4(self.blue_x[i], u, self.dt)
                self.blue_min_alt = min(self.blue_min_alt, float(self.blue_x[i][ALT]))
                self.blue_min_speed = min(self.blue_min_speed, float(self.blue_x[i][VA]))
                b_obs_list[i] = self.dyn.observables(self.blue_x[i], u)
            else:
                b_obs_list[i] = self.dyn.observables(self.blue_x[i])

        for j in range(self.n_red):
            if self.red_alive[j]:
                u = self.red_gnc[j].compute(self.red_x[j], red_cmds[j], self.dt)
                self.red_x[j] = self.dyn.step_rk4(self.red_x[j], u, self.dt)
                self.red_min_alt = min(self.red_min_alt, float(self.red_x[j][ALT]))
                self.red_min_speed = min(self.red_min_speed, float(self.red_x[j][VA]))
                r_obs_list[j] = self.dyn.observables(self.red_x[j], u)
            else:
                r_obs_list[j] = self.dyn.observables(self.red_x[j])

        self.sim_time += self.dt
        self.step_count += 1

        # 2) 기총 WEZ 평가 및 피해 누적
        blue_in_wez_flags = [False] * self.n_blue
        red_in_wez_flags = [False] * self.n_red
        red_dmg_taken = np.zeros(self.n_red, dtype=float)
        blue_dmg_taken = np.zeros(self.n_blue, dtype=float)
        blue_dmg_dealt = np.zeros(self.n_blue, dtype=float)

        for i in range(self.n_blue):
            if not self.blue_alive[i]:
                continue
            tgt_j = self._select_best_wez_target(b_obs_list[i], r_obs_list, self.red_alive, b_targets[i])
            if tgt_j < 0:
                continue
            res = self.blue_gun[i].evaluate(
                b_obs_list[i].pos_ned, b_obs_list[i].vel_ned, b_obs_list[i].nose_ned,
                r_obs_list[tgt_j].pos_ned, r_obs_list[tgt_j].vel_ned,
                bool(blue_fires[i]), self.dt, r_obs_list[tgt_j].acc_ned,
            )
            if res.in_wez:
                blue_in_wez_flags[i] = True
                self.blue_wez_time += self.dt
                blue_rewards[i] += 0.45
            if res.damage > 0.0:
                red_dmg_taken[tgt_j] += res.damage
                blue_dmg_dealt[i] += res.damage
                blue_rewards[i] += 12.0 * res.damage

        for j in range(self.n_red):
            if not self.red_alive[j]:
                continue
            tgt_i = self._select_best_wez_target(r_obs_list[j], b_obs_list, self.blue_alive, r_targets[j])
            if tgt_i < 0:
                continue
            res = self.red_gun[j].evaluate(
                r_obs_list[j].pos_ned, r_obs_list[j].vel_ned, r_obs_list[j].nose_ned,
                b_obs_list[tgt_i].pos_ned, b_obs_list[tgt_i].vel_ned,
                bool(red_fires[j]), self.dt, b_obs_list[tgt_i].acc_ned,
            )
            if res.in_wez:
                red_in_wez_flags[j] = True
                self.red_wez_time += self.dt
                blue_rewards[tgt_i] -= 0.45
            if res.damage > 0.0:
                blue_dmg_taken[tgt_i] += res.damage
                blue_rewards[tgt_i] -= 12.0 * res.damage

        # 피해 반영 및 격추 판정
        kills_by_blue = 0
        kills_by_red = 0
        for j in range(self.n_red):
            if self.red_alive[j]:
                self.red_health[j] = max(0.0, self.red_health[j] - red_dmg_taken[j])
                if self.red_health[j] <= 0.0:
                    self.red_alive[j] = False
                    self.red_death_reason[j] = "killed"
                    kills_by_blue += 1
        for i in range(self.n_blue):
            if self.blue_alive[i]:
                self.blue_health[i] = max(0.0, self.blue_health[i] - blue_dmg_taken[i])
                if self.blue_health[i] <= 0.0:
                    self.blue_alive[i] = False
                    self.blue_death_reason[i] = "killed"
                    kills_by_red += 1
                    blue_rewards[i] -= 25.0

        # 팀 협동 격추 보너스 (생존 아군 공유)
        if kills_by_blue > 0:
            for i in range(self.n_blue):
                if self.blue_alive[i]:
                    blue_rewards[i] += 22.0 * kills_by_blue

        # 3) Hard Deck & 실속 사망 판정
        stall_speed = self.params.min_speed_mps
        for i in range(self.n_blue):
            if not self.blue_alive[i]:
                continue
            if float(self.blue_x[i][ALT]) < self.params.hard_deck_m:
                self.blue_alive[i] = False
                self.blue_health[i] = 0.0
                self.blue_death_reason[i] = "hard_deck"
                self.blue_deck_deaths += 1
                blue_rewards[i] -= 200.0
            elif float(self.blue_x[i][VA]) < stall_speed:
                self.blue_alive[i] = False
                self.blue_health[i] = 0.0
                self.blue_death_reason[i] = "stalled"
                self.blue_stalls += 1
                blue_rewards[i] -= 200.0

        for j in range(self.n_red):
            if not self.red_alive[j]:
                continue
            if float(self.red_x[j][ALT]) < self.params.hard_deck_m:
                self.red_alive[j] = False
                self.red_health[j] = 0.0
                self.red_death_reason[j] = "hard_deck"
                self.red_deck_deaths += 1
                for i in range(self.n_blue):
                    if self.blue_alive[i]:
                        blue_rewards[i] += 10.0
            elif float(self.red_x[j][VA]) < stall_speed:
                self.red_alive[j] = False
                self.red_health[j] = 0.0
                self.red_death_reason[j] = "stalled"
                self.red_stalls += 1
                for i in range(self.n_blue):
                    if self.blue_alive[i]:
                        blue_rewards[i] += 10.0

        # 4) 다기체 공중충돌 (MAC < 30 m) 검사 (아군-아군, 적군-적군, 아군-적군)
        mac_blue_hit: set[int] = set()
        mac_red_hit: set[int] = set()
        for i1 in range(self.n_blue):
            if not self.blue_alive[i1]:
                continue
            for i2 in range(i1 + 1, self.n_blue):
                if not self.blue_alive[i2]:
                    continue
                d = float(np.linalg.norm(b_obs_list[i1].pos_ned - b_obs_list[i2].pos_ned))
                if d < MAC_DIST_M:
                    mac_blue_hit.add(i1)
                    mac_blue_hit.add(i2)
                    self.mac_count += 1
                elif d < MAC_AVOID_DIST_M:
                    pen = -1.2 * ((MAC_AVOID_DIST_M - d) / (MAC_AVOID_DIST_M - MAC_DIST_M)) ** 2
                    blue_rewards[i1] += pen
                    blue_rewards[i2] += pen

        for j1 in range(self.n_red):
            if not self.red_alive[j1]:
                continue
            for j2 in range(j1 + 1, self.n_red):
                if not self.red_alive[j2]:
                    continue
                d = float(np.linalg.norm(r_obs_list[j1].pos_ned - r_obs_list[j2].pos_ned))
                if d < MAC_DIST_M:
                    mac_red_hit.add(j1)
                    mac_red_hit.add(j2)
                    self.mac_count += 1

        for i in range(self.n_blue):
            if not self.blue_alive[i]:
                continue
            for j in range(self.n_red):
                if not self.red_alive[j]:
                    continue
                d = float(np.linalg.norm(b_obs_list[i].pos_ned - r_obs_list[j].pos_ned))
                if d < MAC_DIST_M:
                    mac_blue_hit.add(i)
                    mac_red_hit.add(j)
                    self.mac_count += 1
                elif d < 220.0:
                    blue_rewards[i] -= 1.0 * ((220.0 - d) / (220.0 - MAC_DIST_M)) ** 2

        for i in mac_blue_hit:
            self.blue_alive[i] = False
            self.blue_health[i] = 0.0
            self.blue_death_reason[i] = "mac"
            blue_rewards[i] -= 250.0
        for j in mac_red_hit:
            self.red_alive[j] = False
            self.red_health[j] = 0.0
            self.red_death_reason[j] = "mac"

        # 5) 장세아(2012) J_lambda 평균 통계 누적 (각 생존 기체의 최근접 생존 적기 기준)
        for i in range(self.n_blue):
            if not self.blue_alive[i]:
                continue
            best_j = self._select_best_wez_target(b_obs_list[i], r_obs_list, self.red_alive, -1)
            if best_j >= 0:
                g = compute_wvr_geometry(
                    b_obs_list[i].pos_ned, b_obs_list[i].vel_ned, b_obs_list[i].nose_ned,
                    r_obs_list[best_j].pos_ned, r_obs_list[best_j].vel_ned, r_obs_list[best_j].nose_ned,
                )
                self.blue_j_sum += g.j_lambda
                self.blue_j_cnt += 1

        for j in range(self.n_red):
            if not self.red_alive[j]:
                continue
            best_i = self._select_best_wez_target(r_obs_list[j], b_obs_list, self.blue_alive, -1)
            if best_i >= 0:
                g = compute_wvr_geometry(
                    r_obs_list[j].pos_ned, r_obs_list[j].vel_ned, r_obs_list[j].nose_ned,
                    b_obs_list[best_i].pos_ned, b_obs_list[best_i].vel_ned, b_obs_list[best_i].nose_ned,
                )
                self.red_j_sum += g.j_lambda
                self.red_j_cnt += 1

        # 6) 종료 판정
        n_b_alive = int(np.sum(self.blue_alive))
        n_r_alive = int(np.sum(self.red_alive))
        terminated = False
        truncated = False
        winner = "draw"
        reason = "running"

        if n_b_alive == 0 and n_r_alive == 0:
            terminated, winner, reason = True, "draw", "mutual_elimination"
        elif n_r_alive == 0:
            terminated, winner, reason = True, "blue", "red_eliminated"
            for i in range(self.n_blue):
                if self.blue_alive[i]:
                    blue_rewards[i] += 25.0
        elif n_b_alive == 0:
            terminated, winner, reason = True, "red", "blue_eliminated"
        elif self.sim_time >= self.max_time_s - 1e-9:
            truncated = True
            reason = "timeout"
            b_hp = float(np.sum(self.blue_health))
            r_hp = float(np.sum(self.red_health))
            if n_b_alive > n_r_alive or (n_b_alive == n_r_alive and b_hp > r_hp + 0.05):
                winner = "blue"
            elif n_r_alive > n_b_alive or (n_b_alive == n_r_alive and r_hp > b_hp + 0.05):
                winner = "red"

        nan_detected = any(bool(np.isnan(x).any()) for x in self.blue_x + self.red_x)
        next_obs, next_targets = self.get_blue_obs()
        info: dict[str, Any] = {
            "winner": winner,
            "reason": reason,
            "sim_time_s": self.sim_time,
            "blue_alive": n_b_alive,
            "red_alive": n_r_alive,
            "blue_in_wez": blue_in_wez_flags,
            "red_in_wez": red_in_wez_flags,
            "blue_targets": next_targets,
            "mac_count": self.mac_count,
            "nan_detected": nan_detected,
        }
        return next_obs, blue_rewards, terminated, truncated, info

    def run_episode(
        self,
        blue_team: TeamPilotProtocol,
        red_team: TeamPilotProtocol,
        *,
        setup: str = "neutral",
        seed: int = 42,
    ) -> MultiEpisodeSummary:
        """양 팀 다기체 교전 에피소드를 끝까지 실행하고 요약을 반환한다."""
        self.reset(seed=seed, options={"setup": setup})
        blue_team.reset()
        red_team.reset()

        nan_any = False
        winner = "draw"
        reason = "running"
        while True:
            b_ammo = self.get_blue_ammo()
            r_ammo = self.get_red_ammo()
            b_cmds, b_fires, b_tgts = blue_team.decide_team(
                self.blue_x, self.blue_alive, self.blue_health, b_ammo,
                self.red_x, self.red_alive, self.red_health, self.dt,
            )
            r_cmds, r_fires, r_tgts = red_team.decide_team(
                self.red_x, self.red_alive, self.red_health, r_ammo,
                self.blue_x, self.blue_alive, self.blue_health, self.dt,
            )
            _, _, terminated, truncated, info = self.step_team_commands(
                b_cmds, b_fires, r_cmds, r_fires, b_tgts, r_tgts
            )
            nan_any = nan_any or bool(info["nan_detected"])
            if terminated or truncated or nan_any:
                winner = str(info["winner"])
                reason = str(info["reason"])
                break

        return MultiEpisodeSummary(
            n_blue=self.n_blue,
            n_red=self.n_red,
            setup=self.setup_name,
            winner=winner,
            reason=reason,
            duration_s=self.sim_time,
            steps=self.step_count,
            blue_alive=int(np.sum(self.blue_alive)),
            red_alive=int(np.sum(self.red_alive)),
            blue_total_health=float(np.sum(self.blue_health)),
            red_total_health=float(np.sum(self.red_health)),
            blue_wez_time_s=self.blue_wez_time,
            red_wez_time_s=self.red_wez_time,
            blue_avg_j_lambda=self.blue_j_sum / max(1, self.blue_j_cnt),
            red_avg_j_lambda=self.red_j_sum / max(1, self.red_j_cnt),
            blue_min_alt_m=self.blue_min_alt,
            blue_min_speed_mps=self.blue_min_speed,
            red_min_alt_m=self.red_min_alt,
            red_min_speed_mps=self.red_min_speed,
            blue_stalls=self.blue_stalls,
            red_stalls=self.red_stalls,
            blue_deck_deaths=self.blue_deck_deaths,
            red_deck_deaths=self.red_deck_deaths,
            mac_count=self.mac_count,
            nan_detected=nan_any,
        )

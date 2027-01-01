"""WVR 1:1 및 2:2 몬테카를로 통계 검증 스크립트 (`N=100` × 6매치업 = 600 에피소드).

순수 NumPy 기반으로 마스터 시드를 고정해 100% 재현 가능하며,
매 시드마다 초기 위치(±300 m)·고도(±400 m)·방위각(±20°)·속도(±20 m/s) 교란 및
정책 입력 전용 항법 가우시안 잡음(위치 σ=10 m, 속도 σ=1.0 m/s)을 적용한다.
진리 동역학(truth state)은 무오염으로 물리 연속성을 유지한다.

사용법:
    .venv/Scripts/python.exe -m experiments.wvr_bfm_lab.run_monte_carlo
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

# 멀티프로세스 병렬 실행 시 OpenBLAS/MKL 스레드 과구독 방지
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")

import numpy as np

from .bfm_pilot import RuleBasedBfmPilot
from .dof5_f16 import (
    ALT,
    F16Dof5Dynamics,
    QW,
    QZ,
    VA,
    X_E,
    X_N,
    euler_to_quat,
    wind_euler,
)
from .f16_params import F16Params
from .gnc_5dof import F16GncController, GncCommand
from .gun_wez import GunWezConfig, GunWezModel, compute_wvr_geometry
from .multi_wvr_env import (
    MAC_DIST_M,
    MultiRlBfmPilot,
    MultiRuleBfmTeam,
    MultiWvrBfmEnv,
)
from .rl_policy import RlBfmPilot
from .wvr_env import WvrBfmEnv

DEG2RAD = math.pi / 180.0
MASTER_SEED = 20261231
SETUPS: tuple[str, ...] = ("offensive", "neutral", "defensive", "head_on")

REPO_ROOT = Path(__file__).resolve().parents[2]
WEIGHTS_DIR = REPO_ROOT / "algorithms" / "src" / "swarm_algorithms" / "weights"
DEFAULT_OUT = Path(__file__).resolve().parent / "results" / "monte_carlo_wvr.json"

# 교란 및 항법 잡음 파라미터 (과제 명세)
INIT_POS_JITTER_M = 300.0
INIT_ALT_JITTER_M = 400.0
INIT_HDG_JITTER_DEG = 20.0
INIT_SPEED_JITTER_MPS = 20.0
OBS_POS_NOISE_SIGMA_M = 10.0
OBS_VEL_NOISE_SIGMA_MPS = 1.0


@dataclass(frozen=True)
class EpisodeRecord:
    matchup: str
    seed_idx: int
    seed: int
    setup: str
    winner: str  # "blue" | "red" | "draw"
    reason: str
    duration_s: float
    blue_survived_frac: float
    red_survived_frac: float
    blue_wez_time_s: float
    blue_stalled: bool
    blue_hard_deck: bool
    mac_count: int
    nan_detected: bool


def perturb_initial_state(x: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """초기 상태에 수평 위치(±300m)·고도(±400m)·방위(±20°)·속도(±20m/s) 교란 적용."""
    out = x.copy()
    out[X_N] += float(rng.uniform(-INIT_POS_JITTER_M, INIT_POS_JITTER_M))
    out[X_E] += float(rng.uniform(-INIT_POS_JITTER_M, INIT_POS_JITTER_M))
    out[ALT] = max(1200.0, float(out[ALT]) + float(rng.uniform(-INIT_ALT_JITTER_M, INIT_ALT_JITTER_M)))
    out[VA] = float(np.clip(float(out[VA]) + float(rng.uniform(-INIT_SPEED_JITTER_MPS, INIT_SPEED_JITTER_MPS)), 140.0, 340.0))
    chi, gamma, mu = wind_euler(out)
    chi_new = chi + float(rng.uniform(-INIT_HDG_JITTER_DEG, INIT_HDG_JITTER_DEG)) * DEG2RAD
    out[QW : QZ + 1] = euler_to_quat(chi_new, gamma, mu)
    return out


def inject_nav_noise(x: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """정책 관측 입력 전용 가우시안 항법 잡음 (위치 σ=10m, 속도 σ=1.0m/s). 진리 상태 무오염."""
    noisy = x.copy()
    noisy[X_N] += float(rng.normal(0.0, OBS_POS_NOISE_SIGMA_M))
    noisy[X_E] += float(rng.normal(0.0, OBS_POS_NOISE_SIGMA_M))
    noisy[ALT] = max(100.0, float(noisy[ALT]) + float(rng.normal(0.0, OBS_POS_NOISE_SIGMA_M)))
    noisy[VA] = max(50.0, float(noisy[VA]) + float(rng.normal(0.0, OBS_VEL_NOISE_SIGMA_MPS)))
    return noisy


def wilson_ci95(wins: int, n: int) -> tuple[float, float]:
    """95% Wilson score 신뢰구간 (% 단위 반환)."""
    if n <= 0:
        return 0.0, 0.0
    z = 1.959963984540054
    p = wins / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return max(0.0, (center - half) * 100.0), min(100.0, (center + half) * 100.0)


def _make_1v1_blue_pilot(kind: str, dyn: F16Dof5Dynamics, wez_cfg: GunWezConfig) -> Any:
    if kind == "1v1_bfm_rule":
        return RuleBasedBfmPilot(dyn, wez_cfg)
    if kind == "1v1_bfm_rl_ppo":
        return RlBfmPilot.from_npz(dyn, WEIGHTS_DIR / "bfm_ppo_jang2012.npz", wez_cfg, deterministic=True)
    if kind == "1v1_bfm_rl_trpo":
        return RlBfmPilot.from_npz(dyn, WEIGHTS_DIR / "bfm_trpo_jang2012.npz", wez_cfg, deterministic=True)
    if kind == "1v1_bfm_rl_sac":
        return RlBfmPilot.from_npz(dyn, WEIGHTS_DIR / "bfm_sac_jang2012.npz", wez_cfg, deterministic=True)
    raise ValueError(f"Unknown 1v1 matchup: {kind}")


def _run_1v1_episode(matchup: str, seed_idx: int, wide_dr: bool = False) -> EpisodeRecord:
    seed = MASTER_SEED + seed_idx * 1009
    setup = "wide_dr" if wide_dr else SETUPS[seed_idx % len(SETUPS)]
    blue_params = F16Params.jang_2012()
    red_params = F16Params.red_degraded()
    wez_cfg = GunWezConfig.jang_2012()
    max_time_s = 120.0 if wide_dr else 90.0

    blue_dyn = F16Dof5Dynamics(blue_params)
    red_dyn = F16Dof5Dynamics(red_params)
    blue_pilot = _make_1v1_blue_pilot(matchup, blue_dyn, wez_cfg)
    red_pilot = RuleBasedBfmPilot(red_dyn, wez_cfg)

    env = WvrBfmEnv(
        params=blue_params,
        wez_cfg=wez_cfg,
        dt=0.02,
        max_time_s=max_time_s,
        red_pilot=red_pilot,
        rta_enabled=True,
        red_params=red_params,
        domain_rand=wide_dr,
    )
    env.reset(seed=seed, options={"setup": setup, "domain_rand": wide_dr})

    # 시드별 동일 초기 교란 적용 (매치업 간 페어드 비교)
    init_rng = np.random.default_rng(seed + 17)
    blue_gnc = F16GncController(blue_dyn, rta_enabled=True)
    red_gnc = F16GncController(red_dyn, rta_enabled=True)
    blue_gun = GunWezModel(wez_cfg)
    red_gun = GunWezModel(wez_cfg)

    if wide_dr:
        blue_x = env.blue_x.copy()
        red_x = env.red_x.copy()
    else:
        blue_x = perturb_initial_state(env.blue_x, init_rng)
        red_x = perturb_initial_state(env.red_x, init_rng)
    blue_health = 1.0
    red_health = 1.0
    blue_wez_time = 0.0
    dt = 0.02
    sim_time = 0.0

    obs_rng = np.random.default_rng(seed + 97)
    blue_pilot.reset()
    red_pilot.reset()

    nan_any = False
    winner = "draw"
    reason = "running"
    while True:
        b_own_obs = inject_nav_noise(blue_x, obs_rng)
        b_tgt_obs = inject_nav_noise(red_x, obs_rng)
        r_own_obs = inject_nav_noise(red_x, obs_rng)
        r_tgt_obs = inject_nav_noise(blue_x, obs_rng)

        b_cmd, b_fire, _ = blue_pilot.decide(b_own_obs, b_tgt_obs, blue_health, blue_gun.ammo, dt)
        r_cmd, r_fire, _ = red_pilot.decide(r_own_obs, r_tgt_obs, red_health, red_gun.ammo, dt)

        u_blue = blue_gnc.compute(blue_x, b_cmd, dt)
        u_red = red_gnc.compute(red_x, r_cmd, dt)
        blue_x = blue_dyn.step_rk4(blue_x, u_blue, dt)
        red_x = red_dyn.step_rk4(red_x, u_red, dt)
        sim_time += dt

        b_obs = blue_dyn.observables(blue_x, u_blue)
        r_obs = red_dyn.observables(red_x, u_red)
        b_gun_res = blue_gun.evaluate(
            b_obs.pos_ned, b_obs.vel_ned, b_obs.nose_ned,
            r_obs.pos_ned, r_obs.vel_ned, b_fire, dt, r_obs.acc_ned,
        )
        r_gun_res = red_gun.evaluate(
            r_obs.pos_ned, r_obs.vel_ned, r_obs.nose_ned,
            b_obs.pos_ned, b_obs.vel_ned, r_fire, dt, b_obs.acc_ned,
        )
        if b_gun_res.in_wez:
            blue_wez_time += dt
        red_health = max(0.0, red_health - b_gun_res.damage)
        blue_health = max(0.0, blue_health - r_gun_res.damage)

        blue_deck = float(blue_x[ALT]) < blue_params.hard_deck_m
        red_deck = float(red_x[ALT]) < red_params.hard_deck_m
        blue_stall = float(blue_x[VA]) < blue_params.min_speed_mps
        red_stall = float(red_x[VA]) < red_params.min_speed_mps
        nan_any = bool(np.isnan(blue_x).any() or np.isnan(red_x).any())

        if nan_any:
            winner, reason = "draw", "nan"
            break
        if blue_deck and not red_deck:
            winner, reason = "red", "blue_hard_deck"
            break
        if red_deck and not blue_deck:
            winner, reason = "blue", "red_hard_deck"
            break
        if blue_deck and red_deck:
            winner, reason = "draw", "both_hard_deck"
            break
        if blue_stall and not red_stall:
            winner, reason = "red", "blue_stalled"
            break
        if red_stall and not blue_stall:
            winner, reason = "blue", "red_stalled"
            break
        if blue_stall and red_stall:
            winner, reason = "draw", "both_stalled"
            break
        if red_health <= 0.0 and blue_health > 0.0:
            winner, reason = "blue", "red_killed"
            break
        if blue_health <= 0.0 and red_health > 0.0:
            winner, reason = "red", "blue_killed"
            break
        if blue_health <= 0.0 and red_health <= 0.0:
            winner, reason = "draw", "mutual_kill"
            break
        if sim_time >= max_time_s - 1e-9:
            reason = "timeout"
            if blue_health > red_health + 1e-3:
                winner = "blue"
            elif red_health > blue_health + 1e-3:
                winner = "red"
            else:
                winner = "draw"
            break

    blue_stalled = reason in ("blue_stalled", "both_stalled")
    blue_deck = reason in ("blue_hard_deck", "both_hard_deck")
    blue_alive = not (blue_stalled or blue_deck or blue_health <= 0.0)
    red_alive = not (reason in ("red_stalled", "both_stalled", "red_hard_deck", "both_hard_deck") or red_health <= 0.0)

    return EpisodeRecord(
        matchup=matchup,
        seed_idx=seed_idx,
        seed=seed,
        setup=setup,
        winner=winner,
        reason=reason,
        duration_s=float(sim_time),
        blue_survived_frac=1.0 if blue_alive else 0.0,
        red_survived_frac=1.0 if red_alive else 0.0,
        blue_wez_time_s=float(blue_wez_time),
        blue_stalled=blue_stalled,
        blue_hard_deck=blue_deck,
        mac_count=0,
        nan_detected=nan_any,
    )


def _run_2v2_episode(matchup: str, seed_idx: int, wide_dr: bool = False) -> EpisodeRecord:
    seed = MASTER_SEED + seed_idx * 1009
    setup = "wide_dr" if wide_dr else SETUPS[seed_idx % len(SETUPS)]
    blue_params = F16Params.jang_2012()
    red_params = F16Params.red_degraded()
    wez_cfg = GunWezConfig.jang_2012()
    max_time_s = 120.0 if wide_dr else 75.0

    blue_dyn = F16Dof5Dynamics(blue_params)
    red_dyn = F16Dof5Dynamics(red_params)

    if matchup == "2v2_rule_team":
        blue_team: Any = MultiRuleBfmTeam(blue_dyn, 2, wez_cfg)
    elif matchup == "2v2_mappo":
        blue_team = MultiRlBfmPilot.from_npz(blue_dyn, WEIGHTS_DIR / "bfm_mappo_2v2_jang2012.npz", wez_cfg, deterministic=True)
    else:
        raise ValueError(f"Unknown 2v2 matchup: {matchup}")

    red_team = MultiRuleBfmTeam(red_dyn, 2, wez_cfg)

    # 초기 배치는 MultiWvrBfmEnv 규약 그대로 생성 후 교란 적용
    env = MultiWvrBfmEnv(
        n_blue=2, n_red=2, params=blue_params, wez_cfg=wez_cfg, dt=0.02, max_time_s=max_time_s, rta_enabled=True, domain_rand=wide_dr
    )
    env.reset(seed=seed, options={"setup": setup, "domain_rand": wide_dr})

    init_rng = np.random.default_rng(seed + 17)
    if wide_dr:
        blue_x = [x.copy() for x in env.blue_x]
        red_x = [x.copy() for x in env.red_x]
    else:
        blue_x = [perturb_initial_state(x, init_rng) for x in env.blue_x]
        red_x = [perturb_initial_state(x, init_rng) for x in env.red_x]

    blue_gnc = [F16GncController(blue_dyn, rta_enabled=True) for _ in range(2)]
    red_gnc = [F16GncController(red_dyn, rta_enabled=True) for _ in range(2)]
    blue_gun = [GunWezModel(wez_cfg) for _ in range(2)]
    red_gun = [GunWezModel(wez_cfg) for _ in range(2)]

    blue_alive = np.ones(2, dtype=bool)
    red_alive = np.ones(2, dtype=bool)
    blue_health = np.ones(2, dtype=float)
    red_health = np.ones(2, dtype=float)

    obs_rng = np.random.default_rng(seed + 97)
    blue_team.reset()
    red_team.reset()

    dt = 0.02
    sim_time = 0.0
    blue_wez_time = 0.0
    blue_stalls = 0
    blue_deck_deaths = 0
    mac_count = 0
    nan_any = False
    winner = "draw"
    reason = "running"

    def _select_best_wez_target(shooter_obs: Any, opp_obs_list: list[Any], opp_alive: np.ndarray, pref: int) -> int:
        best_j = -1
        best_score = 1e9
        for j in range(len(opp_obs_list)):
            if not opp_alive[j]:
                continue
            g = compute_wvr_geometry(
                shooter_obs.pos_ned, shooter_obs.vel_ned, shooter_obs.nose_ned,
                opp_obs_list[j].pos_ned, opp_obs_list[j].vel_ned, opp_obs_list[j].nose_ned,
            )
            sc = g.ata_rad + 0.0002 * g.range_m - (0.02 if j == pref else 0.0)
            if sc < best_score:
                best_score = sc
                best_j = j
        return best_j

    while True:
        b_ammo = np.array([g.ammo for g in blue_gun], dtype=float)
        r_ammo = np.array([g.ammo for g in red_gun], dtype=float)

        # 정책 입력에만 항법 잡음 주입 (진리 blue_x / red_x 무오염)
        b_own_noisy = [inject_nav_noise(x, obs_rng) for x in blue_x]
        b_opp_noisy = [inject_nav_noise(x, obs_rng) for x in red_x]
        r_own_noisy = [inject_nav_noise(x, obs_rng) for x in red_x]
        r_opp_noisy = [inject_nav_noise(x, obs_rng) for x in blue_x]

        b_cmds, b_fires, b_tgts = blue_team.decide_team(
            b_own_noisy, blue_alive, blue_health, b_ammo, b_opp_noisy, red_alive, red_health, dt
        )
        r_cmds, r_fires, r_tgts = red_team.decide_team(
            r_own_noisy, red_alive, red_health, r_ammo, r_opp_noisy, blue_alive, blue_health, dt
        )

        # 1) 진리 동역학 적분 (Blue=jang_2012, Red=red_degraded)
        b_obs_list: list[Any] = [None, None]
        r_obs_list: list[Any] = [None, None]
        for i in range(2):
            if blue_alive[i]:
                u = blue_gnc[i].compute(blue_x[i], b_cmds[i], dt)
                blue_x[i] = blue_dyn.step_rk4(blue_x[i], u, dt)
                b_obs_list[i] = blue_dyn.observables(blue_x[i], u)
            else:
                b_obs_list[i] = blue_dyn.observables(blue_x[i])

        for j in range(2):
            if red_alive[j]:
                u = red_gnc[j].compute(red_x[j], r_cmds[j], dt)
                red_x[j] = red_dyn.step_rk4(red_x[j], u, dt)
                r_obs_list[j] = red_dyn.observables(red_x[j], u)
            else:
                r_obs_list[j] = red_dyn.observables(red_x[j])

        sim_time += dt

        # 2) 기총 WEZ 및 피해 판정
        for i in range(2):
            if not blue_alive[i]:
                continue
            j = _select_best_wez_target(b_obs_list[i], r_obs_list, red_alive, b_tgts[i])
            if j < 0:
                continue
            res = blue_gun[i].evaluate(
                b_obs_list[i].pos_ned, b_obs_list[i].vel_ned, b_obs_list[i].nose_ned,
                r_obs_list[j].pos_ned, r_obs_list[j].vel_ned, b_fires[i], dt, r_obs_list[j].acc_ned,
            )
            if res.in_wez:
                blue_wez_time += dt
            if res.damage > 0.0:
                red_health[j] = max(0.0, red_health[j] - res.damage)

        for j in range(2):
            if not red_alive[j]:
                continue
            i = _select_best_wez_target(r_obs_list[j], b_obs_list, blue_alive, r_tgts[j])
            if i < 0:
                continue
            res = red_gun[j].evaluate(
                r_obs_list[j].pos_ned, r_obs_list[j].vel_ned, r_obs_list[j].nose_ned,
                b_obs_list[i].pos_ned, b_obs_list[i].vel_ned, r_fires[j], dt, b_obs_list[i].acc_ned,
            )
            if res.damage > 0.0:
                blue_health[i] = max(0.0, blue_health[i] - res.damage)

        for i in range(2):
            if blue_alive[i] and blue_health[i] <= 0.0:
                blue_alive[i] = False
        for j in range(2):
            if red_alive[j] and red_health[j] <= 0.0:
                red_alive[j] = False

        # 3) Hard Deck & 실속 사망 판정
        for i in range(2):
            if not blue_alive[i]:
                continue
            if float(blue_x[i][ALT]) < blue_params.hard_deck_m:
                blue_alive[i] = False
                blue_health[i] = 0.0
                blue_deck_deaths += 1
            elif float(blue_x[i][VA]) < blue_params.min_speed_mps:
                blue_alive[i] = False
                blue_health[i] = 0.0
                blue_stalls += 1

        for j in range(2):
            if not red_alive[j]:
                continue
            if float(red_x[j][ALT]) < red_params.hard_deck_m:
                red_alive[j] = False
                red_health[j] = 0.0
            elif float(red_x[j][VA]) < red_params.min_speed_mps:
                red_alive[j] = False
                red_health[j] = 0.0

        # 4) 공중충돌 (MAC < 30 m)
        mac_b: set[int] = set()
        mac_r: set[int] = set()
        if blue_alive[0] and blue_alive[1]:
            if float(np.linalg.norm(b_obs_list[0].pos_ned - b_obs_list[1].pos_ned)) < MAC_DIST_M:
                mac_b.update((0, 1))
                mac_count += 1
        if red_alive[0] and red_alive[1]:
            if float(np.linalg.norm(r_obs_list[0].pos_ned - r_obs_list[1].pos_ned)) < MAC_DIST_M:
                mac_r.update((0, 1))
                mac_count += 1
        for i in range(2):
            if not blue_alive[i]:
                continue
            for j in range(2):
                if not red_alive[j]:
                    continue
                if float(np.linalg.norm(b_obs_list[i].pos_ned - r_obs_list[j].pos_ned)) < MAC_DIST_M:
                    mac_b.add(i)
                    mac_r.add(j)
                    mac_count += 1
        for i in mac_b:
            blue_alive[i] = False
            blue_health[i] = 0.0
        for j in mac_r:
            red_alive[j] = False
            red_health[j] = 0.0

        # 5) 종료 판정
        nan_any = nan_any or any(bool(np.isnan(x).any()) for x in blue_x + red_x)
        n_b = int(np.sum(blue_alive))
        n_r = int(np.sum(red_alive))
        if nan_any:
            winner, reason = "draw", "nan"
            break
        if n_b == 0 and n_r == 0:
            winner, reason = "draw", "mutual_elimination"
            break
        if n_r == 0:
            winner, reason = "blue", "red_eliminated"
            break
        if n_b == 0:
            winner, reason = "red", "blue_eliminated"
            break
        if sim_time >= max_time_s - 1e-9:
            reason = "timeout"
            b_hp = float(np.sum(blue_health))
            r_hp = float(np.sum(red_health))
            if n_b > n_r or (n_b == n_r and b_hp > r_hp + 0.05):
                winner = "blue"
            elif n_r > n_b or (n_b == n_r and r_hp > b_hp + 0.05):
                winner = "red"
            else:
                winner = "draw"
            break

    return EpisodeRecord(
        matchup=matchup,
        seed_idx=seed_idx,
        seed=seed,
        setup=setup,
        winner=winner,
        reason=reason,
        duration_s=float(sim_time),
        blue_survived_frac=float(np.sum(blue_alive)) / 2.0,
        red_survived_frac=float(np.sum(red_alive)) / 2.0,
        blue_wez_time_s=float(blue_wez_time),
        blue_stalled=(blue_stalls > 0),
        blue_hard_deck=(blue_deck_deaths > 0),
        mac_count=mac_count,
        nan_detected=nan_any,
    )


def run_single_task(task: tuple[str, int, bool] | tuple[str, int]) -> EpisodeRecord:
    if len(task) == 3:
        matchup, seed_idx, wide_dr = task
    else:
        matchup, seed_idx = task
        wide_dr = False
    if matchup.startswith("1v1_"):
        return _run_1v1_episode(matchup, seed_idx, wide_dr=wide_dr)
    return _run_2v2_episode(matchup, seed_idx, wide_dr=wide_dr)


def summarize_matchup(matchup: str, records: list[EpisodeRecord]) -> dict[str, Any]:
    records = sorted(records, key=lambda r: r.seed_idx)
    n = len(records)
    wins = sum(1 for r in records if r.winner == "blue")
    losses = sum(1 for r in records if r.winner == "red")
    draws = sum(1 for r in records if r.winner == "draw")
    ci_lo, ci_hi = wilson_ci95(wins, n)

    wez = np.array([r.blue_wez_time_s for r in records], dtype=float)
    dur = np.array([r.duration_s for r in records], dtype=float)
    surv = np.array([r.blue_survived_frac for r in records], dtype=float)
    stalls = sum(1 for r in records if r.blue_stalled)
    decks = sum(1 for r in records if r.blue_hard_deck)
    macs = sum(1 for r in records if r.mac_count > 0)
    nans = sum(1 for r in records if r.nan_detected)

    half = n // 2
    first_half = records[:half]
    second_half = records[half:]
    first_win_pct = 100.0 * sum(1 for r in first_half if r.winner == "blue") / max(1, len(first_half))
    second_win_pct = 100.0 * sum(1 for r in second_half if r.winner == "blue") / max(1, len(second_half))

    by_setup: dict[str, dict[str, Any]] = {}
    for s in SETUPS:
        sub = [r for r in records if r.setup == s]
        sw = sum(1 for r in sub if r.winner == "blue")
        by_setup[s] = {
            "n": len(sub),
            "wins": sw,
            "win_rate_pct": round(100.0 * sw / max(1, len(sub)), 2),
        }

    return {
        "matchup": matchup,
        "n": n,
        "wins": wins,
        "losses": losses,
        "draws": draws,
        "win_rate_pct": round(100.0 * wins / max(1, n), 2),
        "win_ci95_wilson_pct": [round(ci_lo, 2), round(ci_hi, 2)],
        "loss_rate_pct": round(100.0 * losses / max(1, n), 2),
        "draw_rate_pct": round(100.0 * draws / max(1, n), 2),
        "blue_survival_rate_pct": round(float(np.mean(surv)) * 100.0, 2),
        "wez_time_mean_s": round(float(np.mean(wez)), 3),
        "wez_time_std_s": round(float(np.std(wez, ddof=1)) if n > 1 else 0.0, 3),
        "blue_stall_death_rate_pct": round(100.0 * stalls / max(1, n), 2),
        "blue_hard_deck_rate_pct": round(100.0 * decks / max(1, n), 2),
        "mac_episode_rate_pct": round(100.0 * macs / max(1, n), 2),
        "duration_mean_s": round(float(np.mean(dur)), 2),
        "duration_std_s": round(float(np.std(dur, ddof=1)) if n > 1 else 0.0, 2),
        "first_half_win_pct": round(first_win_pct, 2),
        "second_half_win_pct": round(second_win_pct, 2),
        "abs_delta_win_pct": round(abs(first_win_pct - second_win_pct), 2),
        "nan_episodes": nans,
        "by_setup": by_setup,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="WVR 1:1 & 2:2 Monte Carlo statistical validation")
    parser.add_argument("--n", type=int, default=1000, help="Episodes per matchup (default: 1000)")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) - 2), help="Parallel worker processes")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output JSON path")
    parser.add_argument(
        "--wide-dr",
        action="store_true",
        help="광역 DR 조건(거리 1~10 km, 속도 160~320 m/s, 고도 1,500~6,500 m, 방위 0~360°, 롤/피치 ±30°, 항법 잡음 σ_pos=10m/σ_vel=1.0m/s, max_time=120s)",
    )
    parser.add_argument("--matchups", type=str, default="", help="쉼표 구분 매치업 필터 (비우면 전체 6매치업)")
    args = parser.parse_args()

    all_matchups = [
        "1v1_bfm_rule",
        "1v1_bfm_rl_ppo",
        "1v1_bfm_rl_trpo",
        "1v1_bfm_rl_sac",
        "2v2_rule_team",
        "2v2_mappo",
    ]
    matchups = [m.strip() for m in args.matchups.split(",") if m.strip()] if args.matchups else all_matchups
    tasks = [(m, i, bool(args.wide_dr)) for m in matchups for i in range(args.n)]
    t0 = time.perf_counter()

    grouped: dict[str, list[EpisodeRecord]] = {m: [] for m in matchups}
    done = 0
    if args.workers <= 1:
        for task in tasks:
            rec = run_single_task(task)
            grouped[rec.matchup].append(rec)
            done += 1
            if done % 50 == 0 or done == len(tasks):
                print(f"  progress: {done}/{len(tasks)} ({time.perf_counter() - t0:.1f}s)", flush=True)
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as ex:
            futures = [ex.submit(run_single_task, task) for task in tasks]
            for fut in concurrent.futures.as_completed(futures):
                rec = fut.result()
                grouped[rec.matchup].append(rec)
                done += 1
                if done % 100 == 0 or done == len(tasks):
                    print(f"  progress: {done}/{len(tasks)} ({time.perf_counter() - t0:.1f}s)", flush=True)

    wall_s = time.perf_counter() - t0
    summaries = {m: summarize_matchup(m, grouped[m]) for m in matchups}

    perturbation_meta = (
        {
            "mode": "wide_dr",
            "range_m": [1000.0, 10000.0],
            "speed_mps": [160.0, 320.0],
            "alt_m": [1500.0, 6500.0],
            "azimuth_heading_deg": [0.0, 360.0],
            "roll_pitch_deg": [-30.0, 30.0],
            "max_time_s": 120.0,
            "obs_pos_sigma_m": OBS_POS_NOISE_SIGMA_M,
            "obs_vel_sigma_mps": OBS_VEL_NOISE_SIGMA_MPS,
        }
        if args.wide_dr
        else {
            "mode": "standard",
            "init_pos_xy_m": INIT_POS_JITTER_M,
            "init_alt_m": INIT_ALT_JITTER_M,
            "init_hdg_deg": INIT_HDG_JITTER_DEG,
            "init_speed_mps": INIT_SPEED_JITTER_MPS,
            "obs_pos_sigma_m": OBS_POS_NOISE_SIGMA_M,
            "obs_vel_sigma_mps": OBS_VEL_NOISE_SIGMA_MPS,
        }
    )

    payload = {
        "meta": {
            "master_seed": MASTER_SEED,
            "wide_dr": bool(args.wide_dr),
            "n_per_matchup": args.n,
            "total_episodes": len(tasks),
            "wall_time_s": round(wall_s, 2),
            "workers": args.workers,
            "setups_balanced": ["wide_dr"] if args.wide_dr else list(SETUPS),
            "perturbation": perturbation_meta,
            "airframes": {
                "blue": "f16 (jang_2012)",
                "red": "red_degraded",
                "opponent_policy": "RuleBasedBfmPilot (1v1) / MultiRuleBfmTeam (2v2)",
            },
        },
        "summaries": summaries,
        "episodes": {m: [asdict(r) for r in sorted(grouped[m], key=lambda x: x.seed_idx)] for m in matchups},
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"Completed {len(tasks)} episodes (wide_dr={args.wide_dr}) in {wall_s:.2f}s (workers={args.workers}) -> {args.out}")
    print(f"{'Matchup':<18} {'Win%':>6} {'95% Wilson CI':>16} {'Loss%':>6} {'Draw%':>6} {'Surv%':>6} {'WEZ(s)':>13} {'Stall%':>7} {'MAC%':>6} {'Dur(s)':>11} {'|dWin%|':>8}")
    for m in matchups:
        s = summaries[m]
        ci = s["win_ci95_wilson_pct"]
        print(
            f"{m:<18} {s['win_rate_pct']:6.1f} [{ci[0]:5.1f}, {ci[1]:5.1f}] "
            f"{s['loss_rate_pct']:6.1f} {s['draw_rate_pct']:6.1f} {s['blue_survival_rate_pct']:6.1f} "
            f"{s['wez_time_mean_s']:5.2f}±{s['wez_time_std_s']:<5.2f}  "
            f"{s['blue_stall_death_rate_pct']:6.1f} {s['mac_episode_rate_pct']:5.1f} {s['duration_mean_s']:5.1f}±{s['duration_std_s']:<4.1f} {s['abs_delta_win_pct']:7.1f}"
        )


if __name__ == "__main__":
    main()

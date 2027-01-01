"""RL-CBF 안전 필터(RTA 래퍼) 광역 DR 몬테카를로 Before vs After 비교 검증기.

광역 DR 조건(거리 1~10 km, 속도 160~320 m/s, 고도 1,500~6,500 m, 방위 0~360°,
롤/피치 ±30°, 항법 잡음 σ_pos=10 m / σ_vel=1.0 m/s, max_time=120 s)에서
동일 페어드 시드로 3개 매치업의 CBF 적용 전(Before) vs 적용 후(After)를 비교한다:
  1. 1v1_bfm_rule
  2. 2v2_rule_team
  3. 2v2_mappo

실행 예:
    .venv/Scripts/python.exe -m experiments.wvr_bfm_lab.eval_cbf_rta --n 300 --workers 10
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import time
from pathlib import Path
from typing import Any

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")

import numpy as np

from .bfm_pilot import RuleBasedBfmPilot
from .cbf_rta import CbfConfig, CbfWrappedPilot, CbfWrappedTeam
from .dof5_f16 import ALT, F16Dof5Dynamics, VA
from .f16_params import F16Params
from .gnc_5dof import F16GncController
from .gun_wez import GunWezConfig, GunWezModel, compute_wvr_geometry
from .multi_wvr_env import (
    MAC_DIST_M,
    MultiRlBfmPilot,
    MultiRuleBfmTeam,
    MultiWvrBfmEnv,
)
from .run_monte_carlo import MASTER_SEED, WEIGHTS_DIR, inject_nav_noise, wilson_ci95
from .wvr_env import WvrBfmEnv

DEFAULT_OUT = Path(__file__).resolve().parent / "results" / "cbf_rta_eval.json"


def _run_1v1_wide_dr(seed_idx: int, use_cbf: bool) -> dict[str, Any]:
    seed = MASTER_SEED + seed_idx * 1009
    blue_params = F16Params.jang_2012()
    red_params = F16Params.red_degraded()
    wez_cfg = GunWezConfig.jang_2012()
    blue_dyn = F16Dof5Dynamics(blue_params)
    red_dyn = F16Dof5Dynamics(red_params)

    base_blue = RuleBasedBfmPilot(blue_dyn, wez_cfg)
    blue_pilot: Any = CbfWrappedPilot(base_blue, blue_dyn, CbfConfig()) if use_cbf else base_blue
    red_pilot = RuleBasedBfmPilot(red_dyn, wez_cfg)

    env = WvrBfmEnv(
        params=blue_params, wez_cfg=wez_cfg, dt=0.02, max_time_s=120.0,
        red_pilot=red_pilot, rta_enabled=True, red_params=red_params, domain_rand=True,
    )
    env.reset(seed=seed, options={"setup": "wide_dr", "domain_rand": True})

    blue_gnc = F16GncController(blue_dyn, rta_enabled=True)
    red_gnc = F16GncController(red_dyn, rta_enabled=True)
    blue_gun = GunWezModel(wez_cfg)
    red_gun = GunWezModel(wez_cfg)
    blue_x = env.blue_x.copy()
    red_x = env.red_x.copy()

    blue_health = 1.0
    red_health = 1.0
    blue_wez_time = 0.0
    dt = 0.02
    sim_time = 0.0
    obs_rng = np.random.default_rng(seed + 97)
    blue_pilot.reset()
    red_pilot.reset()

    winner = "draw"
    reason = "running"
    mac_hit = False
    nan_any = False

    while True:
        b_own = inject_nav_noise(blue_x, obs_rng)
        b_tgt = inject_nav_noise(red_x, obs_rng)
        r_own = inject_nav_noise(red_x, obs_rng)
        r_tgt = inject_nav_noise(blue_x, obs_rng)

        b_cmd, b_fire, _ = blue_pilot.decide(b_own, b_tgt, blue_health, blue_gun.ammo, dt)
        r_cmd, r_fire, _ = red_pilot.decide(r_own, r_tgt, red_health, red_gun.ammo, dt)

        ub = blue_gnc.compute(blue_x, b_cmd, dt)
        ur = red_gnc.compute(red_x, r_cmd, dt)
        blue_x = blue_dyn.step_rk4(blue_x, ub, dt)
        red_x = red_dyn.step_rk4(red_x, ur, dt)
        sim_time += dt

        b_obs = blue_dyn.observables(blue_x, ub)
        r_obs = red_dyn.observables(red_x, ur)
        if float(np.linalg.norm(b_obs.pos_ned - r_obs.pos_ned)) < MAC_DIST_M:
            mac_hit = True
            winner, reason = "draw", "mac"
            break

        bg = blue_gun.evaluate(b_obs.pos_ned, b_obs.vel_ned, b_obs.nose_ned, r_obs.pos_ned, r_obs.vel_ned, b_fire, dt, r_obs.acc_ned)
        rg = red_gun.evaluate(r_obs.pos_ned, r_obs.vel_ned, r_obs.nose_ned, b_obs.pos_ned, b_obs.vel_ned, r_fire, dt, b_obs.acc_ned)
        if bg.in_wez:
            blue_wez_time += dt
        red_health = max(0.0, red_health - bg.damage)
        blue_health = max(0.0, blue_health - rg.damage)

        b_deck = float(blue_x[ALT]) < blue_params.hard_deck_m
        r_deck = float(red_x[ALT]) < red_params.hard_deck_m
        b_stall = float(blue_x[VA]) < blue_params.min_speed_mps
        r_stall = float(red_x[VA]) < red_params.min_speed_mps
        nan_any = bool(np.isnan(blue_x).any() or np.isnan(red_x).any())

        if nan_any:
            winner, reason = "draw", "nan"
            break
        if b_deck and not r_deck:
            winner, reason = "red", "blue_hard_deck"
            break
        if r_deck and not b_deck:
            winner, reason = "blue", "red_hard_deck"
            break
        if b_deck and r_deck:
            winner, reason = "draw", "both_hard_deck"
            break
        if b_stall and not r_stall:
            winner, reason = "red", "blue_stalled"
            break
        if r_stall and not b_stall:
            winner, reason = "blue", "red_stalled"
            break
        if b_stall and r_stall:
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
        if sim_time >= 120.0 - 1e-9:
            reason = "timeout"
            if blue_health > red_health + 1e-3:
                winner = "blue"
            elif red_health > blue_health + 1e-3:
                winner = "red"
            break

    b_stalled = reason in ("blue_stalled", "both_stalled")
    b_deck_d = reason in ("blue_hard_deck", "both_hard_deck")
    b_alive = not (b_stalled or b_deck_d or mac_hit or blue_health <= 0.0)
    return {
        "winner": winner, "reason": reason, "duration_s": sim_time,
        "blue_survived_frac": 1.0 if b_alive else 0.0,
        "blue_wez_time_s": blue_wez_time,
        "blue_stalled": b_stalled, "blue_hard_deck": b_deck_d,
        "mac_hit": mac_hit, "nan_detected": nan_any,
    }


def _run_2v2_wide_dr(matchup: str, seed_idx: int, use_cbf: bool) -> dict[str, Any]:
    seed = MASTER_SEED + seed_idx * 1009
    blue_params = F16Params.jang_2012()
    red_params = F16Params.red_degraded()
    wez_cfg = GunWezConfig.jang_2012()
    blue_dyn = F16Dof5Dynamics(blue_params)
    red_dyn = F16Dof5Dynamics(red_params)

    if matchup == "2v2_rule_team":
        base_blue: Any = MultiRuleBfmTeam(blue_dyn, 2, wez_cfg)
    else:
        base_blue = MultiRlBfmPilot.from_npz(blue_dyn, WEIGHTS_DIR / "bfm_mappo_2v2_jang2012.npz", wez_cfg, deterministic=True)
    blue_team: Any = CbfWrappedTeam(base_blue, blue_dyn, CbfConfig()) if use_cbf else base_blue
    red_team = MultiRuleBfmTeam(red_dyn, 2, wez_cfg)

    env = MultiWvrBfmEnv(
        n_blue=2, n_red=2, params=blue_params, wez_cfg=wez_cfg,
        dt=0.02, max_time_s=120.0, rta_enabled=True, domain_rand=True,
    )
    env.reset(seed=seed, options={"setup": "wide_dr", "domain_rand": True})

    blue_x = [x.copy() for x in env.blue_x]
    red_x = [x.copy() for x in env.red_x]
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

    def _best_tgt(s_obs: Any, opp_list: list[Any], opp_a: np.ndarray, pref: int) -> int:
        bj, bsc = -1, 1e9
        for j in range(len(opp_list)):
            if not opp_a[j]:
                continue
            g = compute_wvr_geometry(s_obs.pos_ned, s_obs.vel_ned, s_obs.nose_ned, opp_list[j].pos_ned, opp_list[j].vel_ned, opp_list[j].nose_ned)
            sc = g.ata_rad + 0.0002 * g.range_m - (0.02 if j == pref else 0.0)
            if sc < bsc:
                bsc, bj = sc, j
        return bj

    while True:
        b_ammo = np.array([g.ammo for g in blue_gun], dtype=float)
        r_ammo = np.array([g.ammo for g in red_gun], dtype=float)
        b_own_n = [inject_nav_noise(x, obs_rng) for x in blue_x]
        b_opp_n = [inject_nav_noise(x, obs_rng) for x in red_x]
        r_own_n = [inject_nav_noise(x, obs_rng) for x in red_x]
        r_opp_n = [inject_nav_noise(x, obs_rng) for x in blue_x]

        b_cmds, b_fires, b_tgts = blue_team.decide_team(b_own_n, blue_alive, blue_health, b_ammo, b_opp_n, red_alive, red_health, dt)
        r_cmds, r_fires, r_tgts = red_team.decide_team(r_own_n, red_alive, red_health, r_ammo, r_opp_n, blue_alive, blue_health, dt)

        b_obs_l: list[Any] = [None, None]
        r_obs_l: list[Any] = [None, None]
        for i in range(2):
            if blue_alive[i]:
                u = blue_gnc[i].compute(blue_x[i], b_cmds[i], dt)
                blue_x[i] = blue_dyn.step_rk4(blue_x[i], u, dt)
                b_obs_l[i] = blue_dyn.observables(blue_x[i], u)
            else:
                b_obs_l[i] = blue_dyn.observables(blue_x[i])
        for j in range(2):
            if red_alive[j]:
                u = red_gnc[j].compute(red_x[j], r_cmds[j], dt)
                red_x[j] = red_dyn.step_rk4(red_x[j], u, dt)
                r_obs_l[j] = red_dyn.observables(red_x[j], u)
            else:
                r_obs_l[j] = red_dyn.observables(red_x[j])

        sim_time += dt

        for i in range(2):
            if not blue_alive[i]:
                continue
            j = _best_tgt(b_obs_l[i], r_obs_l, red_alive, b_tgts[i])
            if j >= 0:
                res = blue_gun[i].evaluate(b_obs_l[i].pos_ned, b_obs_l[i].vel_ned, b_obs_l[i].nose_ned, r_obs_l[j].pos_ned, r_obs_l[j].vel_ned, b_fires[i], dt, r_obs_l[j].acc_ned)
                if res.in_wez:
                    blue_wez_time += dt
                if res.damage > 0.0:
                    red_health[j] = max(0.0, red_health[j] - res.damage)
        for j in range(2):
            if not red_alive[j]:
                continue
            i = _best_tgt(r_obs_l[j], b_obs_l, blue_alive, r_tgts[j])
            if i >= 0:
                res = red_gun[j].evaluate(r_obs_l[j].pos_ned, r_obs_l[j].vel_ned, r_obs_l[j].nose_ned, b_obs_l[i].pos_ned, b_obs_l[i].vel_ned, r_fires[j], dt, b_obs_l[i].acc_ned)
                if res.damage > 0.0:
                    blue_health[i] = max(0.0, blue_health[i] - res.damage)

        for i in range(2):
            if blue_alive[i] and blue_health[i] <= 0.0:
                blue_alive[i] = False
        for j in range(2):
            if red_alive[j] and red_health[j] <= 0.0:
                red_alive[j] = False

        for i in range(2):
            if not blue_alive[i]:
                continue
            if float(blue_x[i][ALT]) < blue_params.hard_deck_m:
                blue_alive[i] = False; blue_health[i] = 0.0; blue_deck_deaths += 1
            elif float(blue_x[i][VA]) < blue_params.min_speed_mps:
                blue_alive[i] = False; blue_health[i] = 0.0; blue_stalls += 1
        for j in range(2):
            if not red_alive[j]:
                continue
            if float(red_x[j][ALT]) < red_params.hard_deck_m or float(red_x[j][VA]) < red_params.min_speed_mps:
                red_alive[j] = False; red_health[j] = 0.0

        mac_b, mac_r = set(), set()
        if blue_alive[0] and blue_alive[1] and float(np.linalg.norm(b_obs_l[0].pos_ned - b_obs_l[1].pos_ned)) < MAC_DIST_M:
            mac_b.update((0, 1)); mac_count += 1
        if red_alive[0] and red_alive[1] and float(np.linalg.norm(r_obs_l[0].pos_ned - r_obs_l[1].pos_ned)) < MAC_DIST_M:
            mac_r.update((0, 1)); mac_count += 1
        for i in range(2):
            if not blue_alive[i]:
                continue
            for j in range(2):
                if red_alive[j] and float(np.linalg.norm(b_obs_l[i].pos_ned - r_obs_l[j].pos_ned)) < MAC_DIST_M:
                    mac_b.add(i); mac_r.add(j); mac_count += 1
        for i in mac_b:
            blue_alive[i] = False; blue_health[i] = 0.0
        for j in mac_r:
            red_alive[j] = False; red_health[j] = 0.0

        nan_any = nan_any or any(bool(np.isnan(x).any()) for x in blue_x + red_x)
        nb, nr = int(np.sum(blue_alive)), int(np.sum(red_alive))
        if nan_any:
            winner, reason = "draw", "nan"; break
        if nb == 0 and nr == 0:
            winner, reason = "draw", "mutual_elimination"; break
        if nr == 0:
            winner, reason = "blue", "red_eliminated"; break
        if nb == 0:
            winner, reason = "red", "blue_eliminated"; break
        if sim_time >= 120.0 - 1e-9:
            reason = "timeout"
            bhp, rhp = float(np.sum(blue_health)), float(np.sum(red_health))
            if nb > nr or (nb == nr and bhp > rhp + 0.05):
                winner = "blue"
            elif nr > nb or (nb == nr and rhp > bhp + 0.05):
                winner = "red"
            break

    return {
        "winner": winner, "reason": reason, "duration_s": sim_time,
        "blue_survived_frac": float(np.sum(blue_alive)) / 2.0,
        "blue_wez_time_s": blue_wez_time,
        "blue_stalled": blue_stalls > 0,
        "blue_hard_deck": blue_deck_deaths > 0,
        "mac_hit": mac_count > 0,
        "nan_detected": nan_any,
    }


def _worker(task: tuple[str, int, bool]) -> tuple[str, bool, int, dict[str, Any]]:
    matchup, seed_idx, use_cbf = task
    if matchup == "1v1_bfm_rule":
        res = _run_1v1_wide_dr(seed_idx, use_cbf)
    else:
        res = _run_2v2_wide_dr(matchup, seed_idx, use_cbf)
    return matchup, use_cbf, seed_idx, res


def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    wins = sum(1 for r in rows if r["winner"] == "blue")
    losses = sum(1 for r in rows if r["winner"] == "red")
    draws = sum(1 for r in rows if r["winner"] == "draw")
    ci_lo, ci_hi = wilson_ci95(wins, n)
    surv = 100.0 * float(np.mean([r["blue_survived_frac"] for r in rows]))
    wez = np.array([r["blue_wez_time_s"] for r in rows], dtype=float)
    stalls = 100.0 * sum(1 for r in rows if r["blue_stalled"]) / max(1, n)
    decks = 100.0 * sum(1 for r in rows if r["blue_hard_deck"]) / max(1, n)
    macs = 100.0 * sum(1 for r in rows if r["mac_hit"]) / max(1, n)
    nans = sum(1 for r in rows if r["nan_detected"])
    return {
        "n": n,
        "win_rate_pct": round(100.0 * wins / max(1, n), 2),
        "win_ci95_wilson_pct": [round(ci_lo, 2), round(ci_hi, 2)],
        "loss_rate_pct": round(100.0 * losses / max(1, n), 2),
        "draw_rate_pct": round(100.0 * draws / max(1, n), 2),
        "blue_survival_rate_pct": round(surv, 2),
        "wez_time_mean_s": round(float(np.mean(wez)), 2),
        "blue_stall_rate_pct": round(stalls, 2),
        "blue_hard_deck_rate_pct": round(decks, 2),
        "mac_rate_pct": round(macs, 2),
        "nan_episodes": nans,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="RL-CBF RTA Wide-DR Before vs After Evaluation")
    ap.add_argument("--n", type=int, default=300, help="Episodes per matchup per mode (default: 300)")
    ap.add_argument("--workers", type=int, default=12, help="Parallel CPU workers (<=12 to share host)")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    matchups = ["1v1_bfm_rule", "2v2_rule_team", "2v2_mappo"]
    tasks = [(m, i, cbf) for m in matchups for cbf in (False, True) for i in range(args.n)]
    t0 = time.perf_counter()

    grouped: dict[tuple[str, bool], list[dict[str, Any]]] = {(m, c): [] for m in matchups for c in (False, True)}
    done = 0
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(_worker, t) for t in tasks]
        for fut in concurrent.futures.as_completed(futs):
            m, cbf, _, res = fut.result()
            grouped[(m, cbf)].append(res)
            done += 1
            if done % 100 == 0 or done == len(tasks):
                print(f"  progress: {done}/{len(tasks)} ({time.perf_counter() - t0:.1f}s)", flush=True)

    wall_s = time.perf_counter() - t0
    summary = {
        m: {
            "before_no_cbf": _summarize(grouped[(m, False)]),
            "after_with_cbf": _summarize(grouped[(m, True)]),
        }
        for m in matchups
    }
    payload = {
        "meta": {
            "master_seed": MASTER_SEED,
            "wide_dr": True,
            "n_per_mode": args.n,
            "total_episodes": len(tasks),
            "workers": args.workers,
            "wall_time_s": round(wall_s, 2),
            "cbf_config": CbfConfig().__dict__,
        },
        "results": summary,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"\nCompleted {len(tasks)} episodes in {wall_s:.2f}s -> {args.out}")
    for m in matchups:
        b = summary[m]["before_no_cbf"]
        a = summary[m]["after_with_cbf"]
        print(f"  {m:14s} BEFORE: Win={b['win_rate_pct']:5.1f}% Surv={b['blue_survival_rate_pct']:5.1f}% Stall={b['blue_stall_rate_pct']:4.1f}% Deck={b['blue_hard_deck_rate_pct']:4.1f}% MAC={b['mac_rate_pct']:5.1f}% WEZ={b['wez_time_mean_s']:5.2f}s")
        print(f"  {m:14s}  AFTER: Win={a['win_rate_pct']:5.1f}% Surv={a['blue_survival_rate_pct']:5.1f}% Stall={a['blue_stall_rate_pct']:4.1f}% Deck={a['blue_hard_deck_rate_pct']:4.1f}% MAC={a['mac_rate_pct']:5.1f}% WEZ={a['wez_time_mean_s']:5.2f}s")


if __name__ == "__main__":
    main()

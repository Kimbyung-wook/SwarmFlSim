"""GPU 학습용 경량 순수-NumPy 병렬 워커 모듈 (PyTorch 미임포트 -> Windows spawn 0.3초 기동)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np

from experiments.wvr_bfm_lab.bfm_pilot import BaselineOpponent, RuleBasedBfmPilot
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig, compute_wvr_geometry
from experiments.wvr_bfm_lab.multi_wvr_env import (
    MULTI_OBS_DIM,
    MultiRandomTeam,
    MultiRlBfmPilot,
    MultiRuleBfmTeam,
    MultiWvrBfmEnv,
    _apply_ally_separation,
)
from experiments.wvr_bfm_lab.rl_policy import (
    ACT_DIM,
    OBS_DIM,
    MlpActorCritic,
    RlBfmPilot,
    RunningMeanStd,
    decode_tactical_action,
    extract_bfm_obs,
)
from experiments.wvr_bfm_lab.train_rl import EVAL_CASES
from experiments.wvr_bfm_lab.wvr_env import WvrBfmEnv


def worker_eval_1v1_case(args: tuple[int, str, str, str, str, float]) -> dict[str, Any]:
    """1:1 7대진 중 1개 케이스를 병렬 평가한다."""
    idx, setup, opp_mode, wez_preset, ckpt_str, max_time_s = args
    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012() if wez_preset == "jang_2012" else GunWezConfig.darpa_adt()
    env = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=max_time_s)
    opp = RuleBasedBfmPilot(env.dyn, wez) if opp_mode == "rule" else BaselineOpponent(env.dyn, mode=opp_mode)
    pilot = RlBfmPilot.from_checkpoint(env.dyn, Path(ckpt_str), wez_cfg=wez, deterministic=True)
    s = env.run_episode(pilot, opp, setup=setup, seed=100 + idx)
    return {
        "winner": s.winner,
        "wez_s": s.blue_wez_time_s,
        "j_lambda": s.blue_avg_j_lambda,
        "min_alt_m": s.blue_min_alt_m,
        "min_speed_mps": s.blue_min_speed_mps,
        "stalled": s.stalled,
        "nan_detected": s.nan_detected,
    }


def worker_eval_multi_case(args: tuple[int, int, str, str, str, float, int]) -> dict[str, Any]:
    """다기체 1개 대진을 병렬 평가한다."""
    idx, n_agents, setup, team_name, ckpt_str, max_time_s, seed_base = args
    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()
    env = MultiWvrBfmEnv(n_blue=n_agents, n_red=n_agents, params=params, wez_cfg=wez, max_time_s=max_time_s)
    if team_name == "random":
        blue_t: Any = MultiRandomTeam(env.dyn, wez, seed=seed_base + idx)
    elif team_name == "mappo":
        blue_t = MultiRlBfmPilot.from_npz(env.dyn, Path(ckpt_str), wez_cfg=wez, deterministic=True)
    else:
        blue_t = MultiRuleBfmTeam(env.dyn, n_agents, wez)
    red_t = MultiRuleBfmTeam(env.dyn, n_agents, wez)
    s = env.run_episode(blue_t, red_t, setup=setup, seed=seed_base + idx)
    return {
        "winner": s.winner,
        "blue_alive": s.blue_alive,
        "red_alive": s.red_alive,
        "wez_s": s.blue_wez_time_s,
        "j_lambda": s.blue_avg_j_lambda,
        "min_alt_m": s.blue_min_alt_m,
        "min_speed_mps": s.blue_min_speed_mps,
        "blue_stalls": s.blue_stalls,
        "mac_count": s.mac_count,
        "nan_detected": s.nan_detected,
    }


def worker_1v1_episode(task: dict[str, Any]) -> dict[str, Any]:
    """1:1 에피소드 수집 워커 (순수 NumPy 추론, 광역 DR + 관측 잡음 지원)."""
    seed = int(task["seed"])
    setup = str(task["setup"])
    opp_kind = str(task["opp_kind"])
    max_time_s = float(task["max_time_s"])
    action_repeat = int(task["action_repeat"])
    stochastic = bool(task["stochastic"])
    domain_rand = bool(task.get("domain_rand", False))
    red_preset = str(task.get("red_preset", "jang_2012"))
    kill_focused = bool(task.get("kill_focused_reward", domain_rand))

    rng = np.random.default_rng(seed)
    params = F16Params.jang_2012()
    red_params = F16Params.red_degraded() if red_preset == "red_degraded" else params
    wez = GunWezConfig.jang_2012()
    env = WvrBfmEnv(
        params=params,
        wez_cfg=wez,
        dt=0.02,
        max_time_s=max_time_s,
        red_params=red_params,
        domain_rand=domain_rand,
    )

    pol = MlpActorCritic(obs_dim=OBS_DIM, act_dim=ACT_DIM, hidden=64)
    pol.load_weights(task["weights"])
    rms = RunningMeanStd((OBS_DIM,))
    rms.mean = task["rms_mean"].copy()
    rms.var = task["rms_var"].copy()
    rms.count = float(task["rms_count"])

    if opp_kind in ("level", "orbit", "evasive_turn"):
        red_pilot: Any = BaselineOpponent(env.red_dyn, mode=opp_kind)
    elif opp_kind == "rule":
        red_pilot = RuleBasedBfmPilot(env.red_dyn, wez)
    else:
        opp_pol = MlpActorCritic(obs_dim=OBS_DIM, act_dim=ACT_DIM, hidden=64)
        opp_pol.load_weights(task["opp_weights"])
        red_pilot = RlBfmPilot(env.red_dyn, opp_pol, obs_rms=rms, wez_cfg=wez, deterministic=True)

    env.red_pilot = red_pilot
    env.reset(seed=seed, options={"setup": setup, "domain_rand": domain_rand})
    red_pilot.reset()

    raw_obs_list, obs_list, act_list, lp_list, val_list, rew_list, done_list, next_obs_list = (
        [], [], [], [], [], [], [], []
    )

    b0 = env.dyn.observables(env.blue_x)
    r0 = env.red_dyn.observables(env.red_x)
    g0 = compute_wvr_geometry(b0.pos_ned, b0.vel_ned, b0.nose_ned, r0.pos_ned, r0.vel_ned, r0.nose_ned)
    prev_j, prev_rng = g0.j_lambda, g0.range_m
    ep_ret, j_sum, n_macro = 0.0, 0.0, 0
    winner = "draw"
    done = False

    while not done:
        bx_obs = env.noisy_state(env.blue_x) if domain_rand else env.blue_x
        rx_obs = env.noisy_state(env.red_x) if domain_rand else env.red_x
        raw_obs = extract_bfm_obs(
            env.dyn, bx_obs, rx_obs, env.blue_health, env.red_health,
            env.blue_gun.ammo, float(env.wez_cfg.ammo_capacity),
        )
        norm_obs = rms.normalize(raw_obs)
        action, log_prob, value = pol.act(norm_obs, rng=rng, deterministic=not stochastic)

        macro_rew = 0.0
        for _ in range(action_repeat):
            bx_dec = env.noisy_state(env.blue_x) if domain_rand else env.blue_x
            rx_dec = env.noisy_state(env.red_x) if domain_rand else env.red_x
            b_cmd, b_fire = decode_tactical_action(
                env.dyn, bx_dec, rx_dec, action, env.wez_cfg, env.blue_gun.ammo
            )
            r_cmd, r_fire, _ = red_pilot.decide(
                env.red_x, env.blue_x, env.red_health, env.red_gun.ammo, 0.02
            )
            _, _, terminated, truncated, info = env.step_commands(b_cmd, b_fire, r_cmd, r_fire)
            if kill_focused:
                if info["blue_in_wez"] and env.blue_gun.ammo > 0.0:
                    macro_rew += 0.08 + 0.40 * env.blue_gun.continuous_wez_s
                elif env.blue_gun.ammo <= 0.0:
                    macro_rew -= 0.02
                if info["red_in_wez"]:
                    macro_rew -= 0.45
            else:
                if info["blue_in_wez"]:
                    macro_rew += 0.45
                if info["red_in_wez"]:
                    macro_rew -= 0.45
            if terminated or truncated or info["nan_detected"]:
                done = True
                winner = str(info["winner"])
                reason = str(info["reason"])
                if reason in ("blue_hard_deck", "blue_stalled", "both_hard_deck", "both_stalled"):
                    macro_rew -= 200.0
                elif winner == "blue":
                    if kill_focused:
                        bonus = 150.0 + 0.8 * max(0.0, max_time_s - env.sim_time) if reason == "red_killed" else 70.0
                        macro_rew += bonus
                    else:
                        macro_rew += 30.0
                elif winner == "red":
                    macro_rew -= 60.0 if kill_focused else 25.0
                break

        bo = env.dyn.observables(env.blue_x)
        ro = env.red_dyn.observables(env.red_x)
        geom = compute_wvr_geometry(bo.pos_ned, bo.vel_ned, bo.nose_ned, ro.pos_ned, ro.vel_ned, ro.nose_ned)
        ata_deg = geom.ata_rad * (180.0 / math.pi)
        if kill_focused:
            macro_rew += 0.06 * (geom.j_lambda - prev_j)
            macro_rew += 0.010 * (geom.j_lambda - 50.0)
            if geom.range_m < 1400.0 and env.blue_gun.ammo > 0.0:
                macro_rew += 0.35 * math.exp(-((ata_deg / 8.0) ** 2))
            if prev_rng > 500.0:
                macro_rew += 0.004 * (prev_rng - geom.range_m)
            elif geom.range_m < 180.0:
                macro_rew -= 0.25
        else:
            macro_rew += 0.08 * (geom.j_lambda - prev_j)
            macro_rew += 0.015 * (geom.j_lambda - 50.0)
            if geom.range_m < 1400.0:
                macro_rew += 0.50 * math.exp(-((ata_deg / 11.0) ** 2))
            if prev_rng > 500.0:
                macro_rew += 0.003 * (prev_rng - geom.range_m)
            elif geom.range_m < 180.0:
                macro_rew -= 0.15
        prev_j, prev_rng = geom.j_lambda, geom.range_m

        bx_next = env.noisy_state(env.blue_x) if domain_rand else env.blue_x
        rx_next = env.noisy_state(env.red_x) if domain_rand else env.red_x
        next_raw = extract_bfm_obs(
            env.dyn, bx_next, rx_next, env.blue_health, env.red_health,
            env.blue_gun.ammo, float(env.wez_cfg.ammo_capacity),
        )
        next_norm = rms.normalize(next_raw)

        raw_obs_list.append(raw_obs)
        obs_list.append(norm_obs)
        next_obs_list.append(next_norm)
        act_list.append(action)
        lp_list.append(log_prob)
        val_list.append(value)
        rew_list.append(macro_rew)
        done_list.append(done)
        ep_ret += macro_rew
        j_sum += geom.j_lambda
        n_macro += 1

    return {
        "raw_obs": np.asarray(raw_obs_list, dtype=np.float32),
        "obs": np.asarray(obs_list, dtype=np.float32),
        "next_obs": np.asarray(next_obs_list, dtype=np.float32),
        "actions": np.asarray(act_list, dtype=np.float32),
        "log_probs": np.asarray(lp_list, dtype=np.float32),
        "values": np.asarray(val_list, dtype=np.float32),
        "rewards": np.asarray(rew_list, dtype=np.float32),
        "dones": np.asarray(done_list, dtype=bool),
        "return": ep_ret,
        "win": 1.0 if winner == "blue" else 0.0,
        "wez_s": env.blue_wez_time,
        "avg_j": j_sum / max(1, n_macro),
        "env_steps": env.step_count,
    }


def worker_multi_episode(task: dict[str, Any]) -> dict[str, Any]:
    """2:2 / 4:4 다기체 CTDE MAPPO 에피소드 수집 워커 (광역 DR + MAC 회피 지원)."""
    n_agents = int(task["n_agents"])
    seed = int(task["seed"])
    setup = str(task["setup"])
    opp_kind = str(task["opp_kind"])
    max_time_s = float(task["max_time_s"])
    action_repeat = int(task["action_repeat"])
    hidden = int(task["hidden"])
    domain_rand = bool(task.get("domain_rand", False))

    rng = np.random.default_rng(seed)
    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()
    env = MultiWvrBfmEnv(
        n_blue=n_agents,
        n_red=n_agents,
        params=params,
        wez_cfg=wez,
        max_time_s=max_time_s,
        domain_rand=domain_rand,
    )

    pol = MlpActorCritic(obs_dim=MULTI_OBS_DIM, act_dim=ACT_DIM, hidden=hidden)
    pol.load_weights(task["weights"])
    rms = RunningMeanStd((MULTI_OBS_DIM,))
    rms.mean = task["rms_mean"].copy()
    rms.var = task["rms_var"].copy()
    rms.count = float(task["rms_count"])

    if opp_kind == "rule":
        red_team: Any = MultiRuleBfmTeam(env.dyn, n_agents, wez)
    elif opp_kind == "random":
        red_team = MultiRandomTeam(env.dyn, wez, seed=seed + 13)
    else:
        opp_pol = MlpActorCritic(obs_dim=MULTI_OBS_DIM, act_dim=ACT_DIM, hidden=hidden)
        opp_pol.load_weights(task["opp_weights"])
        red_team = MultiRlBfmPilot(env.dyn, opp_pol, obs_rms=rms, wez_cfg=wez, deterministic=True)

    blue_obs, reset_info = env.reset(seed=seed, options={"setup": setup, "domain_rand": domain_rand})
    blue_tgts = list(reset_info["blue_targets"])
    red_team.reset()

    per_agent: list[dict[str, list[Any]]] = [
        {"raw_obs": [], "obs": [], "cstate": [], "act": [], "lp": [], "rew": [], "done": []}
        for _ in range(n_agents)
    ]

    prev_j = np.full(n_agents, 50.0, dtype=float)
    prev_rng = np.full(n_agents, 2500.0, dtype=float)
    done = False
    winner = "draw"

    while not done:
        alive_before = env.blue_alive.copy()
        cstates = env.get_central_states(blue_obs)
        actions = np.zeros((n_agents, ACT_DIM), dtype=np.float32)
        lps = np.zeros(n_agents, dtype=np.float32)
        norm_obs_mat = np.zeros((n_agents, MULTI_OBS_DIM), dtype=np.float32)

        for i in range(n_agents):
            if not alive_before[i]:
                continue
            no = rms.normalize(blue_obs[i])
            norm_obs_mat[i] = no
            act, lp, _ = pol.act(no, rng=rng, deterministic=False)
            actions[i] = act
            lps[i] = float(lp)

        macro_rews = np.zeros(n_agents, dtype=np.float64)
        for _ in range(action_repeat):
            b_ammo = env.get_blue_ammo()
            r_ammo = env.get_red_ammo()
            b_noisy = [env.noisy_state(x) for x in env.blue_x] if domain_rand else env.blue_x
            r_noisy = [env.noisy_state(x) for x in env.red_x] if domain_rand else env.red_x
            b_cmds, b_fires = [], []
            for i in range(n_agents):
                tgt_j = blue_tgts[i]
                if not env.blue_alive[i] or tgt_j < 0 or not env.red_alive[tgt_j]:
                    alive_r = [j for j in range(n_agents) if env.red_alive[j]]
                    if env.blue_alive[i] and alive_r:
                        bo = env.dyn.observables(b_noisy[i])
                        tgt_j = min(
                            alive_r,
                            key=lambda j: float(np.linalg.norm(bo.pos_ned - env.dyn.observables(r_noisy[j]).pos_ned)),
                        )
                        blue_tgts[i] = tgt_j
                    else:
                        b_cmds.append(
                            decode_tactical_action(env.dyn, b_noisy[i], r_noisy[0], np.zeros(4), wez, 0.0)[0]
                        )
                        b_fires.append(False)
                        continue
                cmd, fire = decode_tactical_action(
                    env.dyn, b_noisy[i], r_noisy[tgt_j], actions[i], wez, float(b_ammo[i])
                )
                cmd = _apply_ally_separation(env.dyn, i, b_noisy, env.blue_alive, cmd, r_noisy, env.red_alive)
                b_cmds.append(cmd)
                b_fires.append(fire)

            r_cmds, r_fires, r_tgts = red_team.decide_team(
                env.red_x, env.red_alive, env.red_health, r_ammo,
                env.blue_x, env.blue_alive, env.blue_health, 0.02,
            )
            next_obs, step_rews, terminated, truncated, info = env.step_team_commands(
                b_cmds, b_fires, r_cmds, r_fires, blue_tgts, r_tgts
            )
            macro_rews += step_rews
            if domain_rand:
                for i in range(n_agents):
                    if env.blue_alive[i] and env.blue_gun[i].continuous_wez_s > 0.0:
                        macro_rews[i] += 0.35 * env.blue_gun[i].continuous_wez_s
            blue_obs = next_obs
            blue_tgts = info["blue_targets"]
            if terminated or truncated or info["nan_detected"]:
                done = True
                winner = str(info["winner"])
                if domain_rand and winner == "blue":
                    for i in range(n_agents):
                        if env.blue_alive[i]:
                            macro_rews[i] += 60.0
                break

        for i in range(n_agents):
            if not alive_before[i]:
                continue
            tgt_j = blue_tgts[i]
            if env.blue_alive[i] and tgt_j >= 0 and env.red_alive[tgt_j]:
                bo = env.dyn.observables(env.blue_x[i])
                ro = env.dyn.observables(env.red_x[tgt_j])
                g = compute_wvr_geometry(bo.pos_ned, bo.vel_ned, bo.nose_ned, ro.pos_ned, ro.vel_ned, ro.nose_ned)
                ata_deg = g.ata_rad * (180.0 / math.pi)
                macro_rews[i] += 0.07 * (g.j_lambda - prev_j[i]) + 0.012 * (g.j_lambda - 50.0)
                if g.range_m < 1400.0:
                    macro_rews[i] += 0.45 * math.exp(-((ata_deg / 12.0) ** 2))
                if prev_rng[i] > 500.0:
                    macro_rews[i] += 0.0025 * (prev_rng[i] - g.range_m)
                prev_j[i] = g.j_lambda
                prev_rng[i] = g.range_m

            agent_done = bool(done or (not env.blue_alive[i]))
            buf = per_agent[i]
            buf["raw_obs"].append(blue_obs[i])
            buf["obs"].append(norm_obs_mat[i])
            buf["cstate"].append(cstates[i])
            buf["act"].append(actions[i])
            buf["lp"].append(lps[i])
            buf["rew"].append(float(macro_rews[i]))
            buf["done"].append(agent_done)

    agent_trajs = []
    for i in range(n_agents):
        b = per_agent[i]
        if not b["obs"]:
            continue
        agent_trajs.append({
            "raw_obs": np.asarray(b["raw_obs"], dtype=np.float32),
            "obs": np.asarray(b["obs"], dtype=np.float32),
            "cstate": np.asarray(b["cstate"], dtype=np.float32),
            "act": np.asarray(b["act"], dtype=np.float32),
            "lp": np.asarray(b["lp"], dtype=np.float32),
            "rew": np.asarray(b["rew"], dtype=np.float32),
            "done": np.asarray(b["done"], dtype=bool),
        })

    return {
        "trajs": agent_trajs,
        "win": 1.0 if winner == "blue" else 0.0,
        "blue_alive": int(np.sum(env.blue_alive)),
        "red_alive": int(np.sum(env.red_alive)),
        "wez_s": env.blue_wez_time,
        "avg_j": env.blue_j_sum / max(1, env.blue_j_cnt),
        "mac": env.mac_count,
        "stalls": env.blue_stalls,
        "env_steps": env.step_count * n_agents,
    }


def eval_cases_spec() -> list[tuple[str, str, str, str]]:
    return list(EVAL_CASES)


def worker_eval_1v1_noisy(args: tuple[int, str, bool]) -> dict[str, Any]:
    """1:1 항법 잡음(σ_pos=10m, σ_vel=1.0m/s) + 광역 DR/표준 대진 고속 평가 워커."""
    idx, ckpt_str, wide_dr = args
    seed = 20261231 + idx * 1009
    setup = "wide_dr" if wide_dr else ("offensive", "neutral", "defensive", "head_on")[idx % 4]
    params = F16Params.jang_2012()
    red_params = F16Params.red_degraded()
    wez = GunWezConfig.jang_2012()
    max_time_s = 120.0 if wide_dr else 90.0

    env = WvrBfmEnv(
        params=params, wez_cfg=wez, dt=0.02, max_time_s=max_time_s, red_params=red_params, domain_rand=wide_dr
    )
    env.reset(seed=seed, options={"setup": setup, "domain_rand": wide_dr, "obs_pos_sigma_m": 10.0, "obs_vel_sigma_mps": 1.0})
    blue_pilot = RlBfmPilot.from_checkpoint(env.dyn, Path(ckpt_str), wez_cfg=wez, deterministic=True)
    red_pilot = RuleBasedBfmPilot(env.red_dyn, wez)
    blue_pilot.reset()
    red_pilot.reset()

    nan_any = False
    winner = "draw"
    reason = "running"
    while True:
        b_cmd, b_fire, _ = blue_pilot.decide(
            env.noisy_state(env.blue_x), env.noisy_state(env.red_x), env.blue_health, env.blue_gun.ammo, 0.02
        )
        r_cmd, r_fire, _ = red_pilot.decide(
            env.noisy_state(env.red_x), env.noisy_state(env.blue_x), env.red_health, env.red_gun.ammo, 0.02
        )
        _, _, terminated, truncated, info = env.step_commands(b_cmd, b_fire, r_cmd, r_fire)
        nan_any = nan_any or bool(info["nan_detected"])
        if terminated or truncated or nan_any:
            winner = str(info["winner"])
            reason = str(info["reason"])
            break

    return {
        "winner": winner,
        "reason": reason,
        "wez_s": env.blue_wez_time,
        "stalled": reason in ("blue_stalled", "both_stalled"),
        "hard_deck": reason in ("blue_hard_deck", "both_hard_deck"),
        "nan_detected": nan_any,
    }


def worker_eval_2v2_noisy(args: tuple[int, str, bool]) -> dict[str, Any]:
    """2:2 항법 잡음(σ_pos=10m, σ_vel=1.0m/s) + 광역 DR/표준 대진 고속 평가 워커."""
    idx, ckpt_str, wide_dr = args
    seed = 20261231 + idx * 1009
    setup = "wide_dr" if wide_dr else ("offensive", "neutral", "defensive", "head_on")[idx % 4]
    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()
    max_time_s = 120.0 if wide_dr else 75.0

    env = MultiWvrBfmEnv(
        n_blue=2, n_red=2, params=params, wez_cfg=wez, dt=0.02, max_time_s=max_time_s, domain_rand=wide_dr
    )
    env.reset(seed=seed, options={"setup": setup, "domain_rand": wide_dr, "obs_pos_sigma_m": 10.0, "obs_vel_sigma_mps": 1.0})
    blue_team = MultiRlBfmPilot.from_npz(env.dyn, Path(ckpt_str), wez_cfg=wez, deterministic=True)
    red_team = MultiRuleBfmTeam(env.dyn, 2, wez)
    blue_team.reset()
    red_team.reset()

    nan_any = False
    winner = "draw"
    while True:
        b_ammo = env.get_blue_ammo()
        r_ammo = env.get_red_ammo()
        b_own_n = [env.noisy_state(x) for x in env.blue_x]
        b_opp_n = [env.noisy_state(x) for x in env.red_x]
        r_own_n = [env.noisy_state(x) for x in env.red_x]
        r_opp_n = [env.noisy_state(x) for x in env.blue_x]
        b_cmds, b_fires, b_tgts = blue_team.decide_team(
            b_own_n, env.blue_alive, env.blue_health, b_ammo, b_opp_n, env.red_alive, env.red_health, 0.02
        )
        r_cmds, r_fires, r_tgts = red_team.decide_team(
            r_own_n, env.red_alive, env.red_health, r_ammo, r_opp_n, env.blue_alive, env.blue_health, 0.02
        )
        _, _, terminated, truncated, info = env.step_team_commands(b_cmds, b_fires, r_cmds, r_fires, b_tgts, r_tgts)
        nan_any = nan_any or bool(info["nan_detected"])
        if terminated or truncated or nan_any:
            winner = str(info["winner"])
            break

    return {
        "winner": winner,
        "blue_alive": int(np.sum(env.blue_alive)),
        "wez_s": env.blue_wez_time,
        "blue_stalls": env.blue_stalls,
        "mac_count": env.mac_count,
        "nan_detected": nan_any,
    }

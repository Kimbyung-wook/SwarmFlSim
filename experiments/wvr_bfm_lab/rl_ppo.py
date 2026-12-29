"""순수 NumPy PPO-Clip + GAE + DARPA ACE 3단계 커리큘럼 + Self-Play 학습기.

근거: docs/69_darpa_ace_research.md (계층적 행동공간, 3단계 커리큘럼, Self-Play, Hard Deck RTA).
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .bfm_pilot import BaselineOpponent, RuleBasedBfmPilot
from .dof5_f16 import ALT
from .f16_params import F16Params
from .gun_wez import GunWezConfig, compute_wvr_geometry
from .rl_policy import (
    ACT_DIM,
    OBS_DIM,
    MlpActorCritic,
    RlBfmPilot,
    RunningMeanStd,
    _AdamOptimizer,
    decode_tactical_action,
    extract_bfm_obs,
)
from .wvr_env import PilotProtocol, WvrBfmEnv


@dataclass(frozen=True)
class PpoConfig:
    """PPO-Clip + 3단계 커리큘럼 하이퍼파라미터."""

    gamma: float = 0.99
    gae_lambda: float = 0.95
    clip_eps: float = 0.2
    lr_actor: float = 6e-4
    lr_critic: float = 1.5e-3
    entropy_coef: float = 0.008
    ppo_epochs: int = 4
    minibatch_size: int = 64
    max_grad_norm: float = 0.5

    dt: float = 0.02
    action_repeat: int = 5          # 10 Hz 정책 결정 x 50 Hz 물리 적분
    train_max_time_s: float = 30.0  # 학습 에피소드 상한(빠른 수렴)

    # 3단계 커리큘럼 반복 횟수 및 반복당 수집 에피소드 수
    phase1_iters: int = 10
    phase2_iters: int = 8
    phase3_iters: int = 6
    episodes_per_iter: int = 4

    airframe_preset: str = "jang_2012"
    wez_preset: str = "jang_2012"


@dataclass
class TrainHistory:
    phase_logs: list[dict[str, Any]] = field(default_factory=list)
    elapsed_s: float = 0.0
    total_env_steps: int = 0


def compute_gae(
    rewards: np.ndarray,
    values: np.ndarray,
    dones: np.ndarray,
    last_value: float,
    gamma: float,
    gae_lambda: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Generalized Advantage Estimation (GAE)."""
    n = len(rewards)
    adv = np.zeros(n, dtype=np.float64)
    last_gae = 0.0
    for t in reversed(range(n)):
        next_non_term = 0.0 if dones[t] else 1.0
        next_val = last_value if t == n - 1 else values[t + 1]
        delta = rewards[t] + gamma * next_val * next_non_term - values[t]
        last_gae = delta + gamma * gae_lambda * next_non_term * last_gae
        adv[t] = last_gae
    returns = adv + values
    return adv, returns


def ppo_update(
    policy: MlpActorCritic,
    opt_actor: _AdamOptimizer,
    opt_critic: _AdamOptimizer,
    obs: np.ndarray,
    actions: np.ndarray,
    old_log_probs: np.ndarray,
    advantages: np.ndarray,
    returns: np.ndarray,
    cfg: PpoConfig,
    rng: np.random.Generator,
) -> dict[str, float]:
    """순수 NumPy 해석적 역전파 기반 PPO-Clip 미니배치 업데이트."""
    n = obs.shape[0]
    adv_norm = (advantages - np.mean(advantages)) / (np.std(advantages) + 1e-8)

    pi_losses: list[float] = []
    vf_losses: list[float] = []

    for _ in range(cfg.ppo_epochs):
        idx = rng.permutation(n)
        for start in range(0, n, cfg.minibatch_size):
            mb = idx[start : start + cfg.minibatch_size]
            if len(mb) < 8:
                continue
            mb_obs = obs[mb].astype(np.float64)
            mb_act = actions[mb].astype(np.float64)
            mb_old_lp = old_log_probs[mb].astype(np.float64)
            mb_adv = adv_norm[mb].astype(np.float64)
            mb_ret = returns[mb].astype(np.float64)
            bsz = float(len(mb))

            # --- Actor forward & PPO-Clip gradient ---
            mean, (x, h1, h2) = policy.actor_forward(mb_obs)
            log_std = np.clip(policy.actor_params["log_std"], -2.2, 0.5)
            std = np.exp(log_std)
            diff = (mb_act - mean) / std
            log_prob = -0.5 * np.sum(diff * diff + 2.0 * log_std + math.log(2.0 * math.pi), axis=1)

            ratio = np.exp(np.clip(log_prob - mb_old_lp, -10.0, 10.0))
            surr1 = ratio * mb_adv
            surr2 = np.clip(ratio, 1.0 - cfg.clip_eps, 1.0 + cfg.clip_eps) * mb_adv
            pi_loss = -float(np.mean(np.minimum(surr1, surr2)))
            pi_losses.append(pi_loss)

            # dL_pi / d(log_prob): 클리핑 내부 샘플만 활성
            unclipped = (
                ((mb_adv >= 0.0) & (ratio <= 1.0 + cfg.clip_eps))
                | ((mb_adv < 0.0) & (ratio >= 1.0 - cfg.clip_eps))
            ).astype(np.float64)
            d_lp = -(ratio * mb_adv * unclipped) / bsz  # (B,)

            # d(log_prob) / d(mean) = (act - mean) / std^2 = diff / std
            d_mean = (d_lp[:, None] * (diff / std))
            # tanh 출력층 미분: d(mean)/dz3 = 1 - mean^2
            dz3 = d_mean * (1.0 - mean * mean)
            g_w3 = h2.T @ dz3
            g_b3 = np.sum(dz3, axis=0)
            dh2 = dz3 @ policy.actor_params["w3"].T
            dz2 = dh2 * (1.0 - h2 * h2)
            g_w2 = h1.T @ dz2
            g_b2 = np.sum(dz2, axis=0)
            dh1 = dz2 @ policy.actor_params["w2"].T
            dz1 = dh1 * (1.0 - h1 * h1)
            g_w1 = x.T @ dz1
            g_b1 = np.sum(dz1, axis=0)

            # d(log_prob)/d(log_std) = diff^2 - 1, 엔트로피 보너스: -entropy_coef * d(H)/d(log_std) = -entropy_coef
            g_log_std = np.sum(d_lp[:, None] * (diff * diff - 1.0), axis=0) - cfg.entropy_coef

            opt_actor.step(
                policy.actor_params,
                {"w1": g_w1, "b1": g_b1, "w2": g_w2, "b2": g_b2, "w3": g_w3, "b3": g_b3, "log_std": g_log_std},
                max_grad_norm=cfg.max_grad_norm,
            )

            # --- Critic forward & MSE gradient ---
            val, (cx, ch1, ch2) = policy.critic_forward(mb_obs)
            err = val - mb_ret
            vf_loss = 0.5 * float(np.mean(err * err))
            vf_losses.append(vf_loss)

            dv = (err / bsz)[:, None]
            cg_w3 = ch2.T @ dv
            cg_b3 = np.sum(dv, axis=0)
            cdh2 = dv @ policy.critic_params["w3"].T
            cdz2 = cdh2 * (1.0 - ch2 * ch2)
            cg_w2 = ch1.T @ cdz2
            cg_b2 = np.sum(cdz2, axis=0)
            cdh1 = cdz2 @ policy.critic_params["w2"].T
            cdz1 = cdh1 * (1.0 - ch1 * ch1)
            cg_w1 = cx.T @ cdz1
            cg_b1 = np.sum(cdz1, axis=0)

            opt_critic.step(
                policy.critic_params,
                {"w1": cg_w1, "b1": cg_b1, "w2": cg_w2, "b2": cg_b2, "w3": cg_w3, "b3": cg_b3},
                max_grad_norm=cfg.max_grad_norm,
            )

    return {
        "pi_loss": float(np.mean(pi_losses)) if pi_losses else 0.0,
        "vf_loss": float(np.mean(vf_losses)) if vf_losses else 0.0,
    }


def _collect_episode(
    env: WvrBfmEnv,
    policy: MlpActorCritic,
    obs_rms: RunningMeanStd,
    red_pilot: PilotProtocol,
    setup: str,
    cfg: PpoConfig,
    rng: np.random.Generator,
) -> tuple[dict[str, np.ndarray], dict[str, float]]:
    """action_repeat=5 (10 Hz) 매크로 스텝으로 1 에피소드 궤적을 수집한다."""
    env.red_pilot = red_pilot
    env.reset(seed=int(rng.integers(0, 1_000_000)), options={"setup": setup})
    red_pilot.reset()

    obs_list: list[np.ndarray] = []
    act_list: list[np.ndarray] = []
    lp_list: list[float] = []
    val_list: list[float] = []
    rew_list: list[float] = []
    done_list: list[bool] = []

    b_obs0 = env.dyn.observables(env.blue_x)
    r_obs0 = env.dyn.observables(env.red_x)
    prev_geom = compute_wvr_geometry(
        b_obs0.pos_ned, b_obs0.vel_ned, b_obs0.nose_ned,
        r_obs0.pos_ned, r_obs0.vel_ned, r_obs0.nose_ned,
    )
    prev_j = prev_geom.j_lambda
    prev_rng = prev_geom.range_m
    ep_ret = 0.0
    j_sum = 0.0
    n_macro = 0
    winner = "draw"

    done = False
    while not done:
        raw_obs = extract_bfm_obs(
            env.dyn, env.blue_x, env.red_x, env.blue_health, env.red_health,
            env.blue_gun.ammo, float(env.wez_cfg.ammo_capacity),
        )
        obs_rms.update(raw_obs)
        norm_obs = obs_rms.normalize(raw_obs)
        action, log_prob, value = policy.act(norm_obs, rng=rng, deterministic=False)

        macro_rew = 0.0
        for _ in range(cfg.action_repeat):
            b_cmd, b_fire = decode_tactical_action(
                env.dyn, env.blue_x, env.red_x, action, env.wez_cfg, env.blue_gun.ammo
            )
            r_cmd, r_fire, _ = red_pilot.decide(
                env.red_x, env.blue_x, env.red_health, env.red_gun.ammo, cfg.dt
            )
            _, _, terminated, truncated, info = env.step_commands(b_cmd, b_fire, r_cmd, r_fire)

            # 매 스텝 WEZ 보너스
            if info["blue_in_wez"]:
                macro_rew += 0.40
            if info["red_in_wez"]:
                macro_rew -= 0.40

            if terminated or truncated or info["nan_detected"]:
                done = True
                winner = str(info["winner"])
                reason = str(info["reason"])
                if reason in ("blue_hard_deck", "blue_stalled", "both_hard_deck", "both_stalled"):
                    macro_rew -= 200.0
                elif winner == "blue":
                    macro_rew += 25.0
                elif winner == "red":
                    macro_rew -= 25.0
                break

        # 매크로 스텝 종료 시점 밀집 보상 (J_lambda 진전 + 정밀 기총 조준 셰이핑 + 거리 유지)
        b_obs = env.dyn.observables(env.blue_x)
        r_obs = env.dyn.observables(env.red_x)
        geom = compute_wvr_geometry(
            b_obs.pos_ned, b_obs.vel_ned, b_obs.nose_ned,
            r_obs.pos_ned, r_obs.vel_ned, r_obs.nose_ned,
        )
        ata_deg = geom.ata_rad * (180.0 / math.pi)
        macro_rew += 0.08 * (geom.j_lambda - prev_j)
        macro_rew += 0.015 * (geom.j_lambda - 50.0)
        if geom.range_m < 1400.0:
            macro_rew += 0.45 * math.exp(-((ata_deg / 12.0) ** 2))
        if prev_rng > 500.0:
            macro_rew += 0.003 * (prev_rng - geom.range_m)
        elif geom.range_m < 180.0:
            macro_rew -= 0.15  # 과도한 근접(오버슈트) 억제
        prev_j = geom.j_lambda
        prev_rng = geom.range_m

        obs_list.append(norm_obs)
        act_list.append(action)
        lp_list.append(log_prob)
        val_list.append(value)
        rew_list.append(macro_rew)
        done_list.append(done)
        ep_ret += macro_rew
        j_sum += geom.j_lambda
        n_macro += 1

    traj = {
        "obs": np.asarray(obs_list, dtype=np.float32),
        "actions": np.asarray(act_list, dtype=np.float32),
        "log_probs": np.asarray(lp_list, dtype=np.float64),
        "values": np.asarray(val_list, dtype=np.float64),
        "rewards": np.asarray(rew_list, dtype=np.float64),
        "dones": np.asarray(done_list, dtype=bool),
    }
    stats = {
        "return": ep_ret,
        "win": 1.0 if winner == "blue" else 0.0,
        "wez_s": env.blue_wez_time,
        "avg_j": j_sum / max(1, n_macro),
        "env_steps": float(env.step_count),
    }
    return traj, stats


def train_ppo_curriculum(
    cfg: PpoConfig | None = None,
    seed: int = 42,
    save_path: str | Path | None = None,
) -> tuple[MlpActorCritic, RunningMeanStd, TrainHistory]:
    """DARPA ACE 3단계 커리큘럼 + Self-Play PPO 학습 실행."""
    cfg = cfg or PpoConfig()
    rng = np.random.default_rng(seed)
    t0 = time.perf_counter()

    params = F16Params.jang_2012() if cfg.airframe_preset == "jang_2012" else F16Params.nasa_tp1538_approx()
    wez = GunWezConfig.jang_2012() if cfg.wez_preset == "jang_2012" else GunWezConfig.darpa_adt()
    env = WvrBfmEnv(params=params, wez_cfg=wez, dt=cfg.dt, max_time_s=cfg.train_max_time_s)

    policy = MlpActorCritic(obs_dim=OBS_DIM, act_dim=ACT_DIM, hidden=64, seed=seed)
    obs_rms = RunningMeanStd((OBS_DIM,))
    opt_actor = _AdamOptimizer(policy.actor_params, lr=cfg.lr_actor)
    opt_critic = _AdamOptimizer(policy.critic_params, lr=cfg.lr_critic)

    selfplay_pool: list[dict[str, np.ndarray]] = [policy.clone_weights()]
    history = TrainHistory()

    phases: list[tuple[str, int]] = [
        ("phase1_basic", cfg.phase1_iters),
        ("phase2_tactical", cfg.phase2_iters),
        ("phase3_selfplay", cfg.phase3_iters),
    ]

    for phase_name, n_iters in phases:
        for it in range(n_iters):
            batch_obs: list[np.ndarray] = []
            batch_act: list[np.ndarray] = []
            batch_lp: list[np.ndarray] = []
            batch_adv: list[np.ndarray] = []
            batch_ret: list[np.ndarray] = []
            ep_stats: list[dict[str, float]] = []

            for ep in range(cfg.episodes_per_iter):
                if phase_name == "phase1_basic":
                    opp: PilotProtocol = BaselineOpponent(env.dyn, mode="level" if ep % 2 == 0 else "orbit")
                    setup = "offensive" if ep < 3 else "neutral"
                elif phase_name == "phase2_tactical":
                    if ep % 2 == 0:
                        opp = BaselineOpponent(env.dyn, mode="evasive_turn")
                        setup = "offensive" if ep == 0 else "neutral"
                    else:
                        opp = RuleBasedBfmPilot(env.dyn, wez)
                        setup = "offensive" if ep == 1 else "defensive"
                else:  # phase3_selfplay
                    if ep % 2 == 0 and selfplay_pool:
                        snap = selfplay_pool[int(rng.integers(0, len(selfplay_pool)))]
                        opp_pol = MlpActorCritic(OBS_DIM, ACT_DIM, 64)
                        opp_pol.load_weights(snap)
                        opp = RlBfmPilot(env.dyn, opp_pol, obs_rms=obs_rms, wez_cfg=wez, deterministic=True)
                        setup = "neutral" if ep == 0 else "offensive"
                    else:
                        opp = RuleBasedBfmPilot(env.dyn, wez)
                        setup = "offensive" if ep == 1 else "neutral"

                traj, st = _collect_episode(env, policy, obs_rms, opp, setup, cfg, rng)
                adv, ret = compute_gae(
                    traj["rewards"], traj["values"], traj["dones"], 0.0, cfg.gamma, cfg.gae_lambda
                )
                batch_obs.append(traj["obs"])
                batch_act.append(traj["actions"])
                batch_lp.append(traj["log_probs"])
                batch_adv.append(adv)
                batch_ret.append(ret)
                ep_stats.append(st)
                history.total_env_steps += int(st["env_steps"])

            losses = ppo_update(
                policy,
                opt_actor,
                opt_critic,
                np.concatenate(batch_obs, axis=0),
                np.concatenate(batch_act, axis=0),
                np.concatenate(batch_lp, axis=0),
                np.concatenate(batch_adv, axis=0),
                np.concatenate(batch_ret, axis=0),
                cfg,
                rng,
            )

            if phase_name == "phase3_selfplay" and (it + 1) % 2 == 0:
                selfplay_pool.append(policy.clone_weights())
                if len(selfplay_pool) > 6:
                    selfplay_pool.pop(0)

            history.phase_logs.append({
                "phase": phase_name,
                "iter": it + 1,
                "mean_return": float(np.mean([s["return"] for s in ep_stats])),
                "win_rate": float(np.mean([s["win"] for s in ep_stats])),
                "mean_wez_s": float(np.mean([s["wez_s"] for s in ep_stats])),
                "mean_j_lambda": float(np.mean([s["avg_j"] for s in ep_stats])),
                **losses,
            })

    history.elapsed_s = time.perf_counter() - t0
    if save_path is not None:
        policy.save_npz(
            save_path,
            obs_rms=obs_rms,
            metadata={
                "airframe_preset": cfg.airframe_preset,
                "wez_preset": cfg.wez_preset,
                "total_env_steps": history.total_env_steps,
                "elapsed_s": round(history.elapsed_s, 2),
                "seed": seed,
            },
        )
    return policy, obs_rms, history

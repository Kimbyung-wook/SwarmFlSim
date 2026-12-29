"""순수 NumPy TRPO (Trust Region Policy Optimization, Schulman et al. 2015).

- Fisher-Vector Product (FVP) + Conjugate Gradient (CG, 10 iters, damping 1e-2)
- KL 제약 Backtracking Line Search (max_kl = 0.01, surrogate improvement 검증)
- GAE + Critic Adam 업데이트
- PPO와 동일한 3단계 커리큘럼 + Self-Play, `RlBfmPilot.from_checkpoint(*.npz)` 100% 호환.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .bfm_pilot import BaselineOpponent, RuleBasedBfmPilot
from .f16_params import F16Params
from .gun_wez import GunWezConfig
from .rl_policy import (
    ACT_DIM,
    OBS_DIM,
    MlpActorCritic,
    RlBfmPilot,
    RunningMeanStd,
    _AdamOptimizer,
)
from .rl_ppo import PpoConfig, TrainHistory, _collect_episode, compute_gae
from .wvr_env import PilotProtocol, WvrBfmEnv

ACTOR_KEYS = ("w1", "b1", "w2", "b2", "w3", "b3", "log_std")


@dataclass(frozen=True)
class TrpoConfig:
    """TRPO + 3단계 커리큘럼 하이퍼파라미터."""

    gamma: float = 0.99
    gae_lambda: float = 0.95
    max_kl: float = 0.01
    cg_iters: int = 10
    cg_damping: float = 1e-2
    backtrack_iters: int = 10
    backtrack_coeff: float = 0.5
    lr_critic: float = 1.5e-3
    critic_epochs: int = 4
    minibatch_size: int = 64

    dt: float = 0.02
    action_repeat: int = 5
    train_max_time_s: float = 30.0

    phase1_iters: int = 10
    phase2_iters: int = 8
    phase3_iters: int = 6
    episodes_per_iter: int = 4

    airframe_preset: str = "jang_2012"
    wez_preset: str = "jang_2012"


def _flatten_actor(params: dict[str, np.ndarray]) -> np.ndarray:
    return np.concatenate([params[k].ravel() for k in ACTOR_KEYS]).astype(np.float64)


def _unflatten_actor(flat: np.ndarray, template: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = {}
    offset = 0
    for k in ACTOR_KEYS:
        sz = template[k].size
        out[k] = flat[offset : offset + sz].reshape(template[k].shape).copy()
        offset += sz
    return out


def _actor_backprop_from_dmean_dlogstd(
    policy: MlpActorCritic,
    cache: tuple[np.ndarray, np.ndarray, np.ndarray],
    mean: np.ndarray,
    d_mean: np.ndarray,
    d_log_std: np.ndarray,
) -> np.ndarray:
    x, h1, h2 = cache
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
    grads = {
        "w1": g_w1, "b1": g_b1, "w2": g_w2, "b2": g_b2,
        "w3": g_w3, "b3": g_b3, "log_std": d_log_std,
    }
    return _flatten_actor(grads)


def _surrogate_and_kl(
    policy: MlpActorCritic,
    obs: np.ndarray,
    actions: np.ndarray,
    old_log_probs: np.ndarray,
    old_mean: np.ndarray,
    old_log_std: np.ndarray,
    adv_norm: np.ndarray,
) -> tuple[float, float]:
    mean, _ = policy.actor_forward(obs)
    log_std = np.clip(policy.actor_params["log_std"], -2.2, 0.5)
    std = np.exp(log_std)
    old_std = np.exp(old_log_std)

    diff = (actions - mean) / std
    log_prob = -0.5 * np.sum(diff * diff + 2.0 * log_std + math.log(2.0 * math.pi), axis=1)
    ratio = np.exp(np.clip(log_prob - old_log_probs, -10.0, 10.0))
    surr = float(np.mean(ratio * adv_norm))

    kl = float(
        np.mean(
            np.sum(
                (log_std - old_log_std)
                + (old_std * old_std + (old_mean - mean) ** 2) / (2.0 * std * std)
                - 0.5,
                axis=1,
            )
        )
    )
    return surr, kl


def _kl_grad(
    policy: MlpActorCritic,
    obs: np.ndarray,
    old_mean: np.ndarray,
    old_log_std: np.ndarray,
) -> np.ndarray:
    """해석적 KL 발산 그래디언트 ∇_θ D_KL(π_old || π_θ)."""
    bsz = float(obs.shape[0])
    mean, cache = policy.actor_forward(obs)
    log_std = np.clip(policy.actor_params["log_std"], -2.2, 0.5)
    std = np.exp(log_std)
    old_std = np.exp(old_log_std)

    # d(KL)/d(mean) = (mean - old_mean) / (B * std^2)
    d_mean = (mean - old_mean) / (bsz * std * std)
    # d(KL)/d(log_std) = mean_B(1 - (old_std^2 + (old_mean - mean)^2) / std^2)
    d_log_std = np.mean(1.0 - (old_std * old_std + (old_mean - mean) ** 2) / (std * std), axis=0)
    return _actor_backprop_from_dmean_dlogstd(policy, cache, mean, d_mean, d_log_std)


def _conjugate_gradient(fvp_fn, b: np.ndarray, n_iters: int = 10, residual_tol: float = 1e-10) -> np.ndarray:
    x = np.zeros_like(b)
    r = b.copy()
    p = b.copy()
    rdotr = float(np.dot(r, r))
    for _ in range(n_iters):
        if rdotr < residual_tol:
            break
        z = fvp_fn(p)
        pdotz = float(np.dot(p, z))
        if pdotz <= 1e-12:
            break
        alpha = rdotr / pdotz
        x += alpha * p
        r -= alpha * z
        new_rdotr = float(np.dot(r, r))
        beta = new_rdotr / max(rdotr, 1e-12)
        p = r + beta * p
        rdotr = new_rdotr
    return x


def trpo_update(
    policy: MlpActorCritic,
    opt_critic: _AdamOptimizer,
    obs: np.ndarray,
    actions: np.ndarray,
    old_log_probs: np.ndarray,
    advantages: np.ndarray,
    returns: np.ndarray,
    cfg: TrpoConfig,
    rng: np.random.Generator,
) -> dict[str, float]:
    """TRPO 자연 그래디언트(FVP+CG) + KL 제약 Backtracking Line Search + Critic Adam."""
    obs64 = obs.astype(np.float64)
    act64 = actions.astype(np.float64)
    old_lp64 = old_log_probs.astype(np.float64)
    adv_norm = (advantages - np.mean(advantages)) / (np.std(advantages) + 1e-8)
    bsz = float(obs64.shape[0])

    # 1. 현재 정책 기준 (old_mean, old_log_std) 및 정책 그래디언트 g 계산
    old_mean, cache = policy.actor_forward(obs64)
    old_log_std = np.clip(policy.actor_params["log_std"], -2.2, 0.5).copy()
    std = np.exp(old_log_std)
    diff = (act64 - old_mean) / std

    # θ=θ_old에서 ratio=1 -> d(surr)/d(log_prob) = adv_norm / B
    d_lp = adv_norm / bsz
    d_mean = d_lp[:, None] * (diff / std)
    d_log_std = np.sum(d_lp[:, None] * (diff * diff - 1.0), axis=0)
    g = _actor_backprop_from_dmean_dlogstd(policy, cache, old_mean, d_mean, d_log_std)

    theta_old = _flatten_actor(policy.actor_params)
    surr_old, _ = _surrogate_and_kl(policy, obs64, act64, old_lp64, old_mean, old_log_std, adv_norm)

    # 2. FVP: 중앙 유한차분 기반 해석적 KL 그래디언트 방향 도함수 + damping
    eps_fd = 1e-5

    def fvp(v: np.ndarray) -> np.ndarray:
        v_norm = float(np.linalg.norm(v))
        if v_norm < 1e-12:
            return np.zeros_like(v)
        step = eps_fd / v_norm
        policy.actor_params = _unflatten_actor(theta_old + step * v, policy.actor_params)
        g_plus = _kl_grad(policy, obs64, old_mean, old_log_std)
        policy.actor_params = _unflatten_actor(theta_old - step * v, policy.actor_params)
        g_minus = _kl_grad(policy, obs64, old_mean, old_log_std)
        policy.actor_params = _unflatten_actor(theta_old, policy.actor_params)
        return (g_plus - g_minus) / (2.0 * step) + cfg.cg_damping * v

    # 3. CG로 H x = g 풀이
    step_dir = _conjugate_gradient(fvp, g, n_iters=cfg.cg_iters)
    shs = float(np.dot(step_dir, fvp(step_dir)))
    accepted = 0.0
    final_kl = 0.0
    surr_imp = 0.0

    if shs > 1e-12 and float(np.dot(g, step_dir)) > 0.0:
        max_step = math.sqrt(2.0 * cfg.max_kl / shs) * step_dir
        # 4. Backtracking Line Search
        for k in range(cfg.backtrack_iters):
            step_frac = cfg.backtrack_coeff ** k
            theta_new = theta_old + step_frac * max_step
            policy.actor_params = _unflatten_actor(theta_new, policy.actor_params)
            surr_new, kl_new = _surrogate_and_kl(policy, obs64, act64, old_lp64, old_mean, old_log_std, adv_norm)
            if kl_new <= cfg.max_kl and surr_new > surr_old:
                accepted = 1.0
                final_kl = kl_new
                surr_imp = surr_new - surr_old
                break
        if accepted < 0.5:
            policy.actor_params = _unflatten_actor(theta_old, policy.actor_params)

    # 5. Critic 미니배치 Adam 업데이트
    vf_losses: list[float] = []
    n = obs64.shape[0]
    for _ in range(cfg.critic_epochs):
        idx = rng.permutation(n)
        for start in range(0, n, cfg.minibatch_size):
            mb = idx[start : start + cfg.minibatch_size]
            if len(mb) < 8:
                continue
            mb_obs = obs64[mb]
            mb_ret = returns[mb].astype(np.float64)
            mbs = float(len(mb))
            val, (cx, ch1, ch2) = policy.critic_forward(mb_obs)
            err = val - mb_ret
            vf_losses.append(0.5 * float(np.mean(err * err)))
            dv = (err / mbs)[:, None]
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
                max_grad_norm=0.5,
            )

    return {
        "kl": final_kl,
        "surr_imp": surr_imp,
        "line_search_ok": accepted,
        "vf_loss": float(np.mean(vf_losses)) if vf_losses else 0.0,
    }


def train_trpo_curriculum(
    cfg: TrpoConfig | None = None,
    seed: int = 42,
    save_path: str | Path | None = None,
) -> tuple[MlpActorCritic, RunningMeanStd, TrainHistory]:
    """DARPA ACE 3단계 커리큘럼 + Self-Play TRPO 학습 실행."""
    cfg = cfg or TrpoConfig()
    rng = np.random.default_rng(seed)
    t0 = time.perf_counter()

    params = F16Params.jang_2012() if cfg.airframe_preset == "jang_2012" else F16Params.nasa_tp1538_approx()
    wez = GunWezConfig.jang_2012() if cfg.wez_preset == "jang_2012" else GunWezConfig.darpa_adt()
    env = WvrBfmEnv(params=params, wez_cfg=wez, dt=cfg.dt, max_time_s=cfg.train_max_time_s)

    policy = MlpActorCritic(obs_dim=OBS_DIM, act_dim=ACT_DIM, hidden=64, seed=seed)
    obs_rms = RunningMeanStd((OBS_DIM,))
    opt_critic = _AdamOptimizer(policy.critic_params, lr=cfg.lr_critic)

    rollout_cfg = PpoConfig(dt=cfg.dt, action_repeat=cfg.action_repeat, train_max_time_s=cfg.train_max_time_s)
    selfplay_pool: list[dict[str, np.ndarray]] = [policy.clone_weights()]
    history = TrainHistory()

    phases = [
        ("phase1_basic", cfg.phase1_iters),
        ("phase2_tactical", cfg.phase2_iters),
        ("phase3_selfplay", cfg.phase3_iters),
    ]

    for phase_name, n_iters in phases:
        for it in range(n_iters):
            b_obs, b_act, b_lp, b_adv, b_ret = [], [], [], [], []
            ep_stats = []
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
                else:
                    if ep % 2 == 0 and selfplay_pool:
                        snap = selfplay_pool[int(rng.integers(0, len(selfplay_pool)))]
                        opp_pol = MlpActorCritic(OBS_DIM, ACT_DIM, 64)
                        opp_pol.load_weights(snap)
                        opp = RlBfmPilot(env.dyn, opp_pol, obs_rms=obs_rms, wez_cfg=wez, deterministic=True)
                        setup = "neutral" if ep == 0 else "offensive"
                    else:
                        opp = RuleBasedBfmPilot(env.dyn, wez)
                        setup = "offensive" if ep == 1 else "neutral"

                traj, st = _collect_episode(env, policy, obs_rms, opp, setup, rollout_cfg, rng)
                adv, ret = compute_gae(
                    traj["rewards"], traj["values"], traj["dones"], 0.0, cfg.gamma, cfg.gae_lambda
                )
                b_obs.append(traj["obs"])
                b_act.append(traj["actions"])
                b_lp.append(traj["log_probs"])
                b_adv.append(adv)
                b_ret.append(ret)
                ep_stats.append(st)
                history.total_env_steps += int(st["env_steps"])

            info = trpo_update(
                policy,
                opt_critic,
                np.concatenate(b_obs, axis=0),
                np.concatenate(b_act, axis=0),
                np.concatenate(b_lp, axis=0),
                np.concatenate(b_adv, axis=0),
                np.concatenate(b_ret, axis=0),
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
                **info,
            })

    history.elapsed_s = time.perf_counter() - t0
    if save_path is not None:
        policy.save_npz(
            save_path,
            obs_rms=obs_rms,
            metadata={
                "algo": "trpo",
                "airframe_preset": cfg.airframe_preset,
                "wez_preset": cfg.wez_preset,
                "total_env_steps": history.total_env_steps,
                "elapsed_s": round(history.elapsed_s, 2),
                "seed": seed,
            },
        )
    return policy, obs_rms, history

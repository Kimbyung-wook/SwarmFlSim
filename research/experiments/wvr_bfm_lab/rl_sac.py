"""순수 NumPy SAC (Soft Actor-Critic, Haarnoja et al. 2018 — Lockheed Martin DARPA ACE 핵심 알고리즘).

- Twin-Q Critic (Q1, Q2 + Polyak target tau=0.005)
- Replay Buffer (오프폴리시 샘플 효율 극대화)
- Squashed Gaussian Actor (tanh + Jacobian log-prob 보정)
- 자동 엔트로피 온도 alpha 튜닝 (target_entropy = -4.0)
- Actor 가중치 + obs_rms 를 기존 `RlBfmPilot.from_checkpoint(*.npz)` 100% 호환 형식으로 저장.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .bfm_pilot import BaselineOpponent, RuleBasedBfmPilot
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
from .rl_ppo import TrainHistory
from .wvr_env import PilotProtocol, WvrBfmEnv


@dataclass(frozen=True)
class SacConfig:
    """SAC + 3단계 커리큘럼 하이퍼파라미터."""

    gamma: float = 0.99
    tau: float = 0.005
    lr_actor: float = 4e-4
    lr_critic: float = 1e-3
    lr_alpha: float = 3e-4
    target_entropy: float = -4.0
    init_alpha: float = 0.15
    batch_size: int = 64
    buffer_capacity: int = 40000
    warmup_steps: int = 256
    updates_per_episode: int = 28

    dt: float = 0.02
    action_repeat: int = 5
    train_max_time_s: float = 30.0

    # PPO/TRPO와 동일 에피소드 예산(96 에피소드: 40 + 32 + 24)
    phase1_episodes: int = 40
    phase2_episodes: int = 32
    phase3_episodes: int = 24

    airframe_preset: str = "jang_2012"
    wez_preset: str = "jang_2012"


class ReplayBuffer:
    """순수 NumPy 원형 리플레이 버퍼."""

    def __init__(self, capacity: int = 40000, obs_dim: int = OBS_DIM, act_dim: int = ACT_DIM) -> None:
        self.capacity = capacity
        self.obs = np.zeros((capacity, obs_dim), dtype=np.float32)
        self.act = np.zeros((capacity, act_dim), dtype=np.float32)
        self.rew = np.zeros(capacity, dtype=np.float32)
        self.next_obs = np.zeros((capacity, obs_dim), dtype=np.float32)
        self.done = np.zeros(capacity, dtype=np.float32)
        self.ptr = 0
        self.size = 0

    def add(self, obs: np.ndarray, act: np.ndarray, rew: float, next_obs: np.ndarray, done: bool) -> None:
        self.obs[self.ptr] = obs
        self.act[self.ptr] = act
        self.rew[self.ptr] = rew
        self.next_obs[self.ptr] = next_obs
        self.done[self.ptr] = 1.0 if done else 0.0
        self.ptr = (self.ptr + 1) % self.capacity
        self.size = min(self.size + 1, self.capacity)

    def sample(self, batch_size: int, rng: np.random.Generator) -> tuple[np.ndarray, ...]:
        idx = rng.integers(0, self.size, size=batch_size)
        return (
            self.obs[idx].astype(np.float64),
            self.act[idx].astype(np.float64),
            self.rew[idx].astype(np.float64),
            self.next_obs[idx].astype(np.float64),
            self.done[idx].astype(np.float64),
        )


class _QNetwork:
    """단일 Q(s, a) 2-은닉층 tanh MLP (순수 NumPy forward/backward)."""

    def __init__(self, obs_dim: int = OBS_DIM, act_dim: int = ACT_DIM, hidden: int = 64, seed: int = 0) -> None:
        rng = np.random.default_rng(seed)
        din = obs_dim + act_dim

        def _w(a: int, b: int, scale: float) -> np.ndarray:
            return (rng.standard_normal((a, b)) * (scale / math.sqrt(a))).astype(np.float64)

        self.params: dict[str, np.ndarray] = {
            "w1": _w(din, hidden, math.sqrt(2.0)),
            "b1": np.zeros(hidden, dtype=np.float64),
            "w2": _w(hidden, hidden, math.sqrt(2.0)),
            "b2": np.zeros(hidden, dtype=np.float64),
            "w3": _w(hidden, 1, 0.5),
            "b3": np.zeros(1, dtype=np.float64),
        }

    def forward(self, obs: np.ndarray, act: np.ndarray) -> tuple[np.ndarray, tuple[np.ndarray, np.ndarray, np.ndarray]]:
        sa = np.concatenate([obs, act], axis=1)
        p = self.params
        h1 = np.tanh(sa @ p["w1"] + p["b1"])
        h2 = np.tanh(h1 @ p["w2"] + p["b2"])
        q = (h2 @ p["w3"] + p["b3"]).squeeze(-1)
        return q, (sa, h1, h2)

    def backward(
        self, cache: tuple[np.ndarray, np.ndarray, np.ndarray], dq: np.ndarray
    ) -> tuple[dict[str, np.ndarray], np.ndarray]:
        """(파라미터 그래디언트, 입력 [s, a] 그래디언트) 반환."""
        sa, h1, h2 = cache
        dv = dq[:, None]
        g_w3 = h2.T @ dv
        g_b3 = np.sum(dv, axis=0)
        dh2 = dv @ self.params["w3"].T
        dz2 = dh2 * (1.0 - h2 * h2)
        g_w2 = h1.T @ dz2
        g_b2 = np.sum(dz2, axis=0)
        dh1 = dz2 @ self.params["w2"].T
        dz1 = dh1 * (1.0 - h1 * h1)
        g_w1 = sa.T @ dz1
        g_b1 = np.sum(dz1, axis=0)
        dsa = dz1 @ self.params["w1"].T
        grads = {"w1": g_w1, "b1": g_b1, "w2": g_w2, "b2": g_b2, "w3": g_w3, "b3": g_b3}
        return grads, dsa

    def copy_from(self, other: _QNetwork) -> None:
        for k in self.params:
            self.params[k] = other.params[k].copy()

    def polyak_update(self, other: _QNetwork, tau: float) -> None:
        for k in self.params:
            self.params[k] = (1.0 - tau) * self.params[k] + tau * other.params[k]


def _squashed_actor_sample(
    policy: MlpActorCritic,
    obs: np.ndarray,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Squashed Gaussian 샘플링: u = mu + std*eps, a = tanh(u), Jacobian log-prob 보정.

    주의: 결정론적 추론 시 tanh(mu) = tanh(h2 @ w3 + b3) 이므로
    `MlpActorCritic.actor_forward` 및 `RlBfmPilot.from_checkpoint` 와 100% 일치한다.
    """
    x = np.asarray(obs, dtype=np.float64)
    p = policy.actor_params
    h1 = np.tanh(x @ p["w1"] + p["b1"])
    h2 = np.tanh(h1 @ p["w2"] + p["b2"])
    mu = h2 @ p["w3"] + p["b3"]  # pre-squash mean
    log_std = np.clip(p["log_std"], -2.5, 0.5)
    std = np.exp(log_std)
    eps = rng.standard_normal(mu.shape)
    u = mu + std * eps
    a = np.tanh(u)

    # Jacobian 보정: log pi(a|s) = log N(u|mu,std) - sum log(1 - tanh^2(u) + 1e-6)
    log_prob_u = -0.5 * np.sum(eps * eps + 2.0 * log_std + math.log(2.0 * math.pi), axis=1)
    log_det = np.sum(np.log(np.maximum(1.0 - a * a, 1e-6)), axis=1)
    log_prob = log_prob_u - log_det
    return a, log_prob, mu, eps, std, (x, h1, h2)


def sac_update_step(
    policy: MlpActorCritic,
    q1: _QNetwork,
    q2: _QNetwork,
    q1_targ: _QNetwork,
    q2_targ: _QNetwork,
    log_alpha: np.ndarray,
    opt_actor: _AdamOptimizer,
    opt_q1: _AdamOptimizer,
    opt_q2: _AdamOptimizer,
    opt_alpha: _AdamOptimizer,
    buf: ReplayBuffer,
    cfg: SacConfig,
    rng: np.random.Generator,
) -> dict[str, float]:
    """단일 SAC 오프폴리시 미니배치 업데이트 (Twin-Q + Squashed Actor + Auto-alpha + Polyak)."""
    obs, act, rew, next_obs, done = buf.sample(cfg.batch_size, rng)
    bsz = float(cfg.batch_size)
    alpha = float(np.exp(np.clip(log_alpha[0], -5.0, 2.0)))

    # 1. Twin-Q 타깃 계산: y = r + gamma*(1-d)*(min(Q1_t, Q2_t) - alpha*log_pi(a'|s'))
    next_a, next_lp, _, _, _, _ = _squashed_actor_sample(policy, next_obs, rng)
    q1_next, _ = q1_targ.forward(next_obs, next_a)
    q2_next, _ = q2_targ.forward(next_obs, next_a)
    min_q_next = np.minimum(q1_next, q2_next)
    target_q = rew + cfg.gamma * (1.0 - done) * (min_q_next - alpha * next_lp)

    # 2. Q1, Q2 MSE 업데이트
    q1_val, c1 = q1.forward(obs, act)
    q2_val, c2 = q2.forward(obs, act)
    err1 = q1_val - target_q
    err2 = q2_val - target_q
    q1_loss = 0.5 * float(np.mean(err1 * err1))
    q2_loss = 0.5 * float(np.mean(err2 * err2))

    g_q1, _ = q1.backward(c1, err1 / bsz)
    g_q2, _ = q2.backward(c2, err2 / bsz)
    opt_q1.step(q1.params, g_q1, max_grad_norm=1.0)
    opt_q2.step(q2.params, g_q2, max_grad_norm=1.0)

    # 3. Squashed Gaussian Actor 업데이트: J_pi = E[alpha * log_pi(a|s) - min(Q1, Q2)]
    a_pi, lp_pi, _, eps, std, (ax, ah1, ah2) = _squashed_actor_sample(policy, obs, rng)
    q1_pi, c1_pi = q1.forward(obs, a_pi)
    q2_pi, c2_pi = q2.forward(obs, a_pi)
    use_q1 = (q1_pi <= q2_pi).astype(np.float64)
    min_q_pi = np.minimum(q1_pi, q2_pi)
    actor_loss = float(np.mean(alpha * lp_pi - min_q_pi))

    # d(-min_Q)/d(a)
    _, dsa1 = q1.backward(c1_pi, -(use_q1 / bsz))
    _, dsa2 = q2.backward(c2_pi, -((1.0 - use_q1) / bsz))
    da_q = dsa1[:, OBS_DIM:] + dsa2[:, OBS_DIM:]  # (B, ACT_DIM)

    # d(alpha * log_pi)/d(u) = (alpha / B) * (2 * a_pi)  (from -log(1 - tanh^2(u)) Jacobian)
    # d(a)/d(u) = 1 - a^2
    one_minus_a2 = np.maximum(1.0 - a_pi * a_pi, 1e-6)
    du = da_q * one_minus_a2 + (alpha / bsz) * (2.0 * a_pi)

    # d(u)/d(mu) = 1, d(u)/d(log_std) = std * eps, + direct d(alpha * log_prob_u)/d(log_std) = -alpha / B
    g_w3 = ah2.T @ du
    g_b3 = np.sum(du, axis=0)
    dh2 = du @ policy.actor_params["w3"].T
    dz2 = dh2 * (1.0 - ah2 * ah2)
    g_w2 = ah1.T @ dz2
    g_b2 = np.sum(dz2, axis=0)
    dh1 = dz2 @ policy.actor_params["w2"].T
    dz1 = dh1 * (1.0 - ah1 * ah1)
    g_w1 = ax.T @ dz1
    g_b1 = np.sum(dz1, axis=0)
    g_log_std = np.sum(du * (std * eps), axis=0) - alpha

    opt_actor.step(
        policy.actor_params,
        {"w1": g_w1, "b1": g_b1, "w2": g_w2, "b2": g_b2, "w3": g_w3, "b3": g_b3, "log_std": g_log_std},
        max_grad_norm=1.0,
    )

    # 4. 자동 엔트로피 온도 alpha 업데이트: d/d(log_alpha) [-alpha * (log_pi + target_H)]
    g_alpha = np.array([-alpha * float(np.mean(lp_pi + cfg.target_entropy))], dtype=np.float64)
    alpha_param = {"log_alpha": log_alpha}
    opt_alpha.step(alpha_param, {"log_alpha": g_alpha}, max_grad_norm=1.0)
    log_alpha[0] = float(np.clip(alpha_param["log_alpha"][0], -5.0, 1.5))

    # 5. Polyak 타깃 Q 네트워크 갱신
    q1_targ.polyak_update(q1, cfg.tau)
    q2_targ.polyak_update(q2, cfg.tau)

    return {
        "q_loss": 0.5 * (q1_loss + q2_loss),
        "actor_loss": actor_loss,
        "alpha": float(np.exp(log_alpha[0])),
    }


def train_sac_curriculum(
    cfg: SacConfig | None = None,
    seed: int = 42,
    save_path: str | Path | None = None,
) -> tuple[MlpActorCritic, RunningMeanStd, TrainHistory]:
    """DARPA ACE 3단계 커리큘럼 + Self-Play SAC 학습 실행."""
    cfg = cfg or SacConfig()
    rng = np.random.default_rng(seed)
    t0 = time.perf_counter()

    params = F16Params.jang_2012() if cfg.airframe_preset == "jang_2012" else F16Params.nasa_tp1538_approx()
    wez = GunWezConfig.jang_2012() if cfg.wez_preset == "jang_2012" else GunWezConfig.darpa_adt()
    env = WvrBfmEnv(params=params, wez_cfg=wez, dt=cfg.dt, max_time_s=cfg.train_max_time_s)

    policy = MlpActorCritic(obs_dim=OBS_DIM, act_dim=ACT_DIM, hidden=64, seed=seed, init_log_std=-0.7)
    obs_rms = RunningMeanStd((OBS_DIM,))
    q1 = _QNetwork(OBS_DIM, ACT_DIM, 64, seed=seed + 101)
    q2 = _QNetwork(OBS_DIM, ACT_DIM, 64, seed=seed + 202)
    q1_targ = _QNetwork(OBS_DIM, ACT_DIM, 64, seed=seed + 101)
    q2_targ = _QNetwork(OBS_DIM, ACT_DIM, 64, seed=seed + 202)
    q1_targ.copy_from(q1)
    q2_targ.copy_from(q2)

    log_alpha = np.array([math.log(cfg.init_alpha)], dtype=np.float64)
    opt_actor = _AdamOptimizer(policy.actor_params, lr=cfg.lr_actor)
    opt_q1 = _AdamOptimizer(q1.params, lr=cfg.lr_critic)
    opt_q2 = _AdamOptimizer(q2.params, lr=cfg.lr_critic)
    opt_alpha = _AdamOptimizer({"log_alpha": log_alpha}, lr=cfg.lr_alpha)

    buf = ReplayBuffer(cfg.buffer_capacity, OBS_DIM, ACT_DIM)
    selfplay_pool: list[dict[str, np.ndarray]] = [policy.clone_weights()]
    history = TrainHistory()

    phases = [
        ("phase1_basic", cfg.phase1_episodes),
        ("phase2_tactical", cfg.phase2_episodes),
        ("phase3_selfplay", cfg.phase3_episodes),
    ]

    for phase_name, n_eps in phases:
        phase_rets, phase_wins, phase_wez, phase_j = [], [], [], []
        last_losses = {"q_loss": 0.0, "actor_loss": 0.0, "alpha": float(np.exp(log_alpha[0]))}

        for ep in range(n_eps):
            if phase_name == "phase1_basic":
                opp: PilotProtocol = BaselineOpponent(env.dyn, mode="level" if ep % 2 == 0 else "orbit")
                setup = "offensive" if (ep % 4) < 3 else "neutral"
            elif phase_name == "phase2_tactical":
                if ep % 2 == 0:
                    opp = BaselineOpponent(env.dyn, mode="evasive_turn")
                    setup = "offensive" if (ep % 4) == 0 else "neutral"
                else:
                    opp = RuleBasedBfmPilot(env.dyn, wez)
                    setup = "offensive" if (ep % 4) == 1 else "defensive"
            else:
                if ep % 2 == 0 and selfplay_pool:
                    snap = selfplay_pool[int(rng.integers(0, len(selfplay_pool)))]
                    opp_pol = MlpActorCritic(OBS_DIM, ACT_DIM, 64)
                    opp_pol.load_weights(snap)
                    opp = RlBfmPilot(env.dyn, opp_pol, obs_rms=obs_rms, wez_cfg=wez, deterministic=True)
                    setup = "neutral" if (ep % 4) == 0 else "offensive"
                else:
                    opp = RuleBasedBfmPilot(env.dyn, wez)
                    setup = "offensive" if (ep % 4) == 1 else "neutral"

            env.red_pilot = opp
            env.reset(seed=int(rng.integers(0, 1_000_000)), options={"setup": setup})
            opp.reset()

            raw_obs = extract_bfm_obs(
                env.dyn, env.blue_x, env.red_x, env.blue_health, env.red_health,
                env.blue_gun.ammo, float(env.wez_cfg.ammo_capacity),
            )
            obs_rms.update(raw_obs)
            norm_obs = obs_rms.normalize(raw_obs)

            b_obs0 = env.dyn.observables(env.blue_x)
            r_obs0 = env.dyn.observables(env.red_x)
            prev_geom = compute_wvr_geometry(
                b_obs0.pos_ned, b_obs0.vel_ned, b_obs0.nose_ned,
                r_obs0.pos_ned, r_obs0.vel_ned, r_obs0.nose_ned,
            )
            prev_j = prev_geom.j_lambda
            prev_rng = prev_geom.range_m

            done = False
            ep_ret = 0.0
            j_sum = 0.0
            n_macro = 0
            winner = "draw"

            while not done:
                a_batch, _, _, _, _, _ = _squashed_actor_sample(policy, norm_obs[None, :], rng)
                action = a_batch[0].astype(np.float32)

                macro_rew = 0.0
                terminated_real = False
                for _ in range(cfg.action_repeat):
                    b_cmd, b_fire = decode_tactical_action(
                        env.dyn, env.blue_x, env.red_x, action, env.wez_cfg, env.blue_gun.ammo
                    )
                    r_cmd, r_fire, _ = opp.decide(
                        env.red_x, env.blue_x, env.red_health, env.red_gun.ammo, cfg.dt
                    )
                    _, _, terminated, truncated, info = env.step_commands(b_cmd, b_fire, r_cmd, r_fire)
                    if info["blue_in_wez"]:
                        macro_rew += 0.40
                    if info["red_in_wez"]:
                        macro_rew -= 0.40
                    if terminated or truncated or info["nan_detected"]:
                        done = True
                        terminated_real = bool(terminated)
                        winner = str(info["winner"])
                        reason = str(info["reason"])
                        if reason in ("blue_hard_deck", "blue_stalled", "both_hard_deck", "both_stalled"):
                            macro_rew -= 200.0
                        elif winner == "blue":
                            macro_rew += 25.0
                        elif winner == "red":
                            macro_rew -= 25.0
                        break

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
                    macro_rew -= 0.15
                prev_j = geom.j_lambda
                prev_rng = geom.range_m

                next_raw = extract_bfm_obs(
                    env.dyn, env.blue_x, env.red_x, env.blue_health, env.red_health,
                    env.blue_gun.ammo, float(env.wez_cfg.ammo_capacity),
                )
                obs_rms.update(next_raw)
                next_norm = obs_rms.normalize(next_raw)

                buf.add(norm_obs, action, macro_rew, next_norm, terminated_real)
                norm_obs = next_norm
                ep_ret += macro_rew
                j_sum += geom.j_lambda
                n_macro += 1

            history.total_env_steps += env.step_count
            phase_rets.append(ep_ret)
            phase_wins.append(1.0 if winner == "blue" else 0.0)
            phase_wez.append(env.blue_wez_time)
            phase_j.append(j_sum / max(1, n_macro))

            if buf.size >= cfg.warmup_steps:
                for _ in range(cfg.updates_per_episode):
                    last_losses = sac_update_step(
                        policy, q1, q2, q1_targ, q2_targ, log_alpha,
                        opt_actor, opt_q1, opt_q2, opt_alpha, buf, cfg, rng,
                    )

            if phase_name == "phase3_selfplay" and (ep + 1) % 6 == 0:
                selfplay_pool.append(policy.clone_weights())
                if len(selfplay_pool) > 6:
                    selfplay_pool.pop(0)

            if (ep + 1) % 8 == 0 or (ep + 1) == n_eps:
                history.phase_logs.append({
                    "phase": phase_name,
                    "iter": ep + 1,
                    "mean_return": float(np.mean(phase_rets[-8:])),
                    "win_rate": float(np.mean(phase_wins[-8:])),
                    "mean_wez_s": float(np.mean(phase_wez[-8:])),
                    "mean_j_lambda": float(np.mean(phase_j[-8:])),
                    **last_losses,
                })

    history.elapsed_s = time.perf_counter() - t0
    if save_path is not None:
        policy.save_npz(
            save_path,
            obs_rms=obs_rms,
            metadata={
                "algo": "sac",
                "airframe_preset": cfg.airframe_preset,
                "wez_preset": cfg.wez_preset,
                "total_env_steps": history.total_env_steps,
                "elapsed_s": round(history.elapsed_s, 2),
                "final_alpha": round(float(np.exp(log_alpha[0])), 4),
                "seed": seed,
            },
        )
    return policy, obs_rms, history

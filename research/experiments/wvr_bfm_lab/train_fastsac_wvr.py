"""PyTorch GPU 벡터화 5-DoF WVR 환경 + FastSAC (SimBa + Distributional C51 + FlashSAC Norm Bound) 파일럿.

공개(Distribution A) 근거 문헌:
1. Seo, Y., Sferrazza, C., Geng, H., Nauman, M., Yin, Z.-H., & Abbeel, P. (2025).
   "FastTD3: Simple, Fast, and Capable Reinforcement Learning for Humanoid Control."
   arXiv:2505.22642 (병렬 시뮬레이션 + 대형 배치 + Distributional C51 Critic).
2. Seo, Y., Sferrazza, C., Chen, J., Shi, G., Duan, R., & Abbeel, P. (2025).
   "Learning Sim-to-Real Humanoid Locomotion in 15 Minutes (FastSAC & FastTD3)."
   arXiv:2512.01996 (수천 병렬 환경 + 강한 DR 단일 GPU 초고속 수렴).
3. Lee, H., et al. (2025). "SimBa: Simplicity Bias for Scaling Up Parameters in Deep
   Reinforcement Learning." ICLR 2025 / arXiv:2410.09754 (Running ObsNorm + Residual LN + WD).
4. Kim, D., Lee, Y., et al. (2026). "FlashSAC: Fast and Stable Off-Policy Reinforcement
   Learning for High-Dimensional Robot Control." arXiv:2604.04539 (저 UTD + Norm 유계).
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from .f16_params import F16Params
from .gun_wez import GunWezConfig
from .vec_dof5_gpu import VecWvrBfmEnvGpu


class TorchRunningObsNorm:
    """SimBa 스타일 Running Observation Normalization (Welford GPU 텐서 버전)."""

    def __init__(self, obs_dim: int, device: torch.device, eps: float = 1e-4) -> None:
        self.mean = torch.zeros(obs_dim, device=device, dtype=torch.float32)
        self.var = torch.ones(obs_dim, device=device, dtype=torch.float32)
        self.count = float(eps)

    @torch.no_grad()
    def update(self, x: torch.Tensor) -> None:
        if x.ndim == 1:
            x = x.unsqueeze(0)
        b_mean = x.mean(dim=0)
        b_var = x.var(dim=0, unbiased=False)
        b_cnt = float(x.shape[0])
        delta = b_mean - self.mean
        tot = self.count + b_cnt
        new_mean = self.mean + delta * (b_cnt / tot)
        m2 = self.var * self.count + b_var * b_cnt + (delta * delta) * (self.count * b_cnt / tot)
        self.mean = new_mean
        self.var = (m2 / tot).clamp(min=1e-6)
        self.count = tot

    def normalize(self, x: torch.Tensor) -> torch.Tensor:
        return ((x - self.mean) / torch.sqrt(self.var + 1e-8)).clamp(-5.0, 5.0)


class SimBaResidualBlock(nn.Module):
    """SimBa Pre-LayerNorm Residual Feedforward Block (Lee et al., ICLR 2025)."""

    def __init__(self, dim: int, hidden_mult: int = 2) -> None:
        super().__init__()
        self.ln = nn.LayerNorm(dim)
        self.fc1 = nn.Linear(dim, dim * hidden_mult)
        self.fc2 = nn.Linear(dim * hidden_mult, dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.fc2(F.silu(self.fc1(self.ln(x))))
        return x + h


def _bound_feature_norm(h: torch.Tensor, max_norm: float = 10.0) -> torch.Tensor:
    """FlashSAC 스타일 피처 노름 명시적 유계 (Kim et al. 2026)."""
    n = torch.linalg.norm(h, dim=-1, keepdim=True).clamp(min=1e-6)
    scale = torch.clamp(max_norm / n, max=1.0)
    return h * scale


class FastSacSimBaActor(nn.Module):
    """SimBa + FlashSAC Norm-Bounded Gaussian Tanh Actor."""

    def __init__(self, obs_dim: int = 18, act_dim: int = 4, hidden: int = 128) -> None:
        super().__init__()
        self.obs_dim = obs_dim
        self.act_dim = act_dim
        self.hidden = hidden
        self.in_fc = nn.Linear(obs_dim, hidden)
        self.block = SimBaResidualBlock(hidden, hidden_mult=2)
        self.out_ln = nn.LayerNorm(hidden)
        self.mu_head = nn.Linear(hidden, act_dim)
        self.log_std_head = nn.Linear(hidden, act_dim)

    def forward(self, obs: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        h = _bound_feature_norm(self.in_fc(obs))
        h = self.out_ln(self.block(h))
        mu = self.mu_head(h)
        log_std = self.log_std_head(h).clamp(-5.0, 1.5)
        return mu, log_std

    def sample(self, obs: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        mu, log_std = self.forward(obs)
        std = torch.exp(log_std)
        u = mu + std * torch.randn_like(mu)
        a = torch.tanh(u)
        log_prob = -0.5 * (((u - mu) / std.clamp(min=1e-6)) ** 2 + 2.0 * log_std + math.log(2.0 * math.pi))
        log_prob = log_prob - torch.log((1.0 - a * a).clamp(min=1e-6))
        return a, log_prob.sum(dim=-1, keepdim=True)

    @torch.no_grad()
    def act_deterministic(self, obs: torch.Tensor) -> torch.Tensor:
        mu, _ = self.forward(obs)
        return torch.tanh(mu)

    def save_npz(self, path: str | Path, obs_norm: TorchRunningObsNorm, meta: dict[str, Any]) -> None:
        """순수 NumPy 추론용 `.npz` 저장."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        arrays: dict[str, Any] = {
            "arch": np.array("fastsac_simba"),
            "obs_dim": np.array(self.obs_dim, dtype=np.int32),
            "act_dim": np.array(self.act_dim, dtype=np.int32),
            "hidden": np.array(self.hidden, dtype=np.int32),
            "obs_rms_mean": obs_norm.mean.detach().cpu().numpy().astype(np.float64),
            "obs_rms_var": obs_norm.var.detach().cpu().numpy().astype(np.float64),
            "obs_rms_count": np.array(obs_norm.count, dtype=np.float64),
            "meta_json": np.array(json.dumps(meta, ensure_ascii=False)),
        }
        for name, param in self.named_parameters():
            arrays[f"actor_{name.replace('.', '_')}"] = param.detach().cpu().numpy().astype(np.float32)
        np.savez_compressed(p, **arrays)


class NumpyFastSacPolicy:
    """PyTorch 없이 `.npz`에서 로드해 50 Hz 결정론적 추론을 수행하는 순수 NumPy SimBa Actor."""

    def __init__(self, weights: dict[str, np.ndarray]) -> None:
        self.w = weights
        self.mean = weights["obs_rms_mean"].astype(np.float64)
        self.var = weights["obs_rms_var"].astype(np.float64)

    @classmethod
    def load_npz(cls, path: str | Path) -> NumpyFastSacPolicy:
        data = np.load(path, allow_pickle=False)
        return cls({k: data[k] for k in data.files})

    @staticmethod
    def _ln(x: np.ndarray, g: np.ndarray, b: np.ndarray, eps: float = 1e-5) -> np.ndarray:
        m = np.mean(x, axis=-1, keepdims=True)
        v = np.var(x, axis=-1, keepdims=True)
        return ((x - m) / np.sqrt(v + eps)) * g + b

    @staticmethod
    def _silu(x: np.ndarray) -> np.ndarray:
        return x / (1.0 + np.exp(-np.clip(x, -30.0, 30.0)))

    def act(self, raw_obs: np.ndarray) -> np.ndarray:
        x = np.clip((np.asarray(raw_obs, dtype=np.float64) - self.mean) / np.sqrt(self.var + 1e-8), -5.0, 5.0).astype(np.float32)
        h = x @ self.w["actor_in_fc_weight"].T + self.w["actor_in_fc_bias"]
        n = np.maximum(np.linalg.norm(h, axis=-1, keepdims=True), 1e-6)
        h = h * np.minimum(10.0 / n, 1.0)
        r = self._ln(h, self.w["actor_block_ln_weight"], self.w["actor_block_ln_bias"])
        r = self._silu(r @ self.w["actor_block_fc1_weight"].T + self.w["actor_block_fc1_bias"])
        r = r @ self.w["actor_block_fc2_weight"].T + self.w["actor_block_fc2_bias"]
        h = self._ln(h + r, self.w["actor_out_ln_weight"], self.w["actor_out_ln_bias"])
        mu = h @ self.w["actor_mu_head_weight"].T + self.w["actor_mu_head_bias"]
        return np.tanh(mu).astype(np.float32)


def c51_project_distribution(
    next_probs: torch.Tensor,
    rewards: torch.Tensor,
    dones: torch.Tensor,
    support: torch.Tensor,
    gamma: float,
) -> torch.Tensor:
    """Distributional C51 카테고리형 벨만 투영 (Bellemare et al. 2017; FastTD3/FastSAC 2025)."""
    num_atoms = support.shape[0]
    v_min = float(support[0].item())
    v_max = float(support[-1].item())
    delta_z = (v_max - v_min) / max(1, num_atoms - 1)

    tz = rewards.unsqueeze(-1) + (1.0 - dones.unsqueeze(-1)) * gamma * support.unsqueeze(0)
    tz = tz.clamp(v_min, v_max)
    b = (tz - v_min) / delta_z
    lo = b.floor().long().clamp(0, num_atoms - 1)
    hi = b.ceil().long().clamp(0, num_atoms - 1)

    # 동일 인덱스 경계 보정
    eq_mask = (lo == hi) & (lo > 0)
    lo = torch.where(eq_mask, lo - 1, lo)

    proj = torch.zeros_like(next_probs)
    proj.scatter_add_(1, lo, next_probs * (hi.to(next_probs.dtype) - b))
    proj.scatter_add_(1, hi, next_probs * (b - lo.to(next_probs.dtype)))
    proj = proj / proj.sum(dim=-1, keepdim=True).clamp(min=1e-8)
    return proj


class DistributionalC51Critic(nn.Module):
    """FastTD3/FastSAC 스타일 Twin Distributional C51 Q-Network (SimBa Residual)."""

    def __init__(
        self,
        obs_dim: int = 18,
        act_dim: int = 4,
        hidden: int = 192,
        num_atoms: int = 51,
        v_min: float = -120.0,
        v_max: float = 80.0,
    ) -> None:
        super().__init__()
        self.num_atoms = num_atoms
        self.register_buffer("support", torch.linspace(v_min, v_max, num_atoms))

        def _make_net() -> nn.Sequential:
            return nn.Sequential(
                nn.Linear(obs_dim + act_dim, hidden),
                SimBaResidualBlock(hidden, hidden_mult=2),
                nn.LayerNorm(hidden),
                nn.Linear(hidden, num_atoms),
            )

        self.q1 = _make_net()
        self.q2 = _make_net()

    def forward(self, obs: torch.Tensor, act: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        x = torch.cat((obs, act), dim=-1)
        return self.q1(x), self.q2(x)

    def q_values(self, obs: torch.Tensor, act: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        l1, l2 = self.forward(obs, act)
        p1 = F.softmax(l1, dim=-1)
        p2 = F.softmax(l2, dim=-1)
        v1 = (p1 * self.support.unsqueeze(0)).sum(dim=-1, keepdim=True)
        v2 = (p2 * self.support.unsqueeze(0)).sum(dim=-1, keepdim=True)
        return v1, v2


class GpuReplayBuffer:
    """단일 GPU 상주 경량 링 버퍼 (VRAM < 150 MB)."""

    def __init__(self, capacity: int, obs_dim: int, act_dim: int, device: torch.device) -> None:
        self.capacity = int(capacity)
        self.obs = torch.zeros((capacity, obs_dim), device=device, dtype=torch.float32)
        self.next_obs = torch.zeros((capacity, obs_dim), device=device, dtype=torch.float32)
        self.act = torch.zeros((capacity, act_dim), device=device, dtype=torch.float32)
        self.rew = torch.zeros(capacity, device=device, dtype=torch.float32)
        self.done = torch.zeros(capacity, device=device, dtype=torch.float32)
        self.ptr = 0
        self.size = 0

    def add_batch(
        self, obs: torch.Tensor, act: torch.Tensor, rew: torch.Tensor, next_obs: torch.Tensor, done: torch.Tensor
    ) -> None:
        n = obs.shape[0]
        idx = (torch.arange(n, device=obs.device) + self.ptr) % self.capacity
        self.obs[idx] = obs
        self.act[idx] = act
        self.rew[idx] = rew
        self.next_obs[idx] = next_obs
        self.done[idx] = done
        self.ptr = (self.ptr + n) % self.capacity
        self.size = min(self.capacity, self.size + n)

    def sample(self, batch_size: int) -> tuple[torch.Tensor, ...]:
        idx = torch.randint(0, self.size, (batch_size,), device=self.obs.device)
        return self.obs[idx], self.act[idx], self.rew[idx], self.next_obs[idx], self.done[idx]


def _clamp_weight_norms(module: nn.Module, max_norm: float = 5.0) -> None:
    """FlashSAC 스타일 가중치 노름 명시적 유계."""
    with torch.no_grad():
        for name, p in module.named_parameters():
            if "weight" in name and p.ndim >= 2:
                n = torch.linalg.norm(p)
                if n > max_norm:
                    p.mul_(max_norm / n.clamp(min=1e-6))


def train_fastsac(
    num_envs: int = 512,
    total_env_iters: int = 900,
    batch_size: int = 1024,
    utd: int = 2,
    eval_episodes: int = 250,
    dr_dist_min_m: float = 1000.0,
    dr_dist_max_m: float = 20000.0,
    max_time_s: float = 160.0,
    seed: int = 20261231,
    out_ckpt: Path | None = None,
) -> dict[str, Any]:
    """GPU 벡터 5-DoF WVR 환경(1~20 km 광역 DR)에서 FastSAC(SimBa+C51+NormBound) 장기 학습 및 평가."""
    torch.set_num_threads(4)
    use_cuda = torch.cuda.is_available()
    device = torch.device("cuda" if use_cuda else "cpu")
    if use_cuda:
        torch.cuda.set_per_process_memory_fraction(0.45)

    torch.manual_seed(seed)
    np.random.seed(seed)

    env = VecWvrBfmEnvGpu(
        num_envs=num_envs,
        blue_params=F16Params.jang_2012(),
        red_params=F16Params.red_degraded(),
        wez_cfg=GunWezConfig.jang_2012(),
        action_repeat=5,
        max_time_s=max_time_s,
        wide_dr=True,
        dr_dist_min_m=dr_dist_min_m,
        dr_dist_max_m=dr_dist_max_m,
        obs_pos_sigma_max_m=12.0,
        obs_vel_sigma_max_mps=1.2,
        device=device,
        seed=seed,
    )

    obs_norm = TorchRunningObsNorm(env.obs_dim, device=device)
    actor = FastSacSimBaActor(env.obs_dim, env.act_dim, hidden=128).to(device)
    critic = DistributionalC51Critic(env.obs_dim, env.act_dim, hidden=192, num_atoms=51, v_min=-120.0, v_max=80.0).to(device)
    target_critic = DistributionalC51Critic(env.obs_dim, env.act_dim, hidden=192, num_atoms=51, v_min=-120.0, v_max=80.0).to(device)
    target_critic.load_state_dict(critic.state_dict())

    log_alpha = torch.tensor(math.log(0.15), device=device, requires_grad=True)
    target_entropy = -float(env.act_dim)

    actor_opt = torch.optim.AdamW(actor.parameters(), lr=3e-4, weight_decay=1e-4)
    critic_opt = torch.optim.AdamW(critic.parameters(), lr=3e-4, weight_decay=1e-4)
    alpha_opt = torch.optim.Adam([log_alpha], lr=3e-4)

    buf = GpuReplayBuffer(capacity=400_000, obs_dim=env.obs_dim, act_dim=env.act_dim, device=device)
    gamma = 0.99
    tau = 0.005

    # 순수 GPU 환경 처리량(SPS) 워밍업 계측
    obs = env.reset()
    obs_norm.update(obs)
    t_bench0 = time.perf_counter()
    bench_iters = 40
    with torch.no_grad():
        zero_a = torch.zeros((num_envs, env.act_dim), device=device)
        for _ in range(bench_iters):
            obs, _, _, _ = env.step(zero_a)
    if use_cuda:
        torch.cuda.synchronize()
    bench_dt = max(time.perf_counter() - t_bench0, 1e-6)
    sim_steps_per_sec = (bench_iters * num_envs * env.action_repeat) / bench_dt
    rl_steps_per_sec = (bench_iters * num_envs) / bench_dt

    obs = env.reset()
    obs_norm.update(obs)
    t0 = time.perf_counter()
    train_wins = 0
    train_dones = 0
    last_critic_loss = 0.0
    last_actor_loss = 0.0

    for it in range(total_env_iters):
        with torch.no_grad():
            n_obs = obs_norm.normalize(obs)
            if it < 12:
                act = torch.empty((num_envs, env.act_dim), device=device).uniform_(-1.0, 1.0)
            else:
                act, _ = actor.sample(n_obs)
            next_obs, rew, done, info = env.step(act)
            obs_norm.update(next_obs)
            buf.add_batch(obs, act, rew, next_obs, done)
            obs = next_obs
            train_wins += int(info["won"].sum().item())
            train_dones += int(info["done"].sum().item())

        if buf.size >= batch_size * 2:
            for _ in range(utd):
                b_obs, b_act, b_rew, b_nobs, b_done = buf.sample(batch_size)
                nb_obs = obs_norm.normalize(b_obs)
                nb_nobs = obs_norm.normalize(b_nobs)
                alpha = log_alpha.exp().detach()

                with torch.no_grad():
                    na, nlogp = actor.sample(nb_nobs)
                    nl1, nl2 = target_critic(nb_nobs, na)
                    np1 = F.softmax(nl1, dim=-1)
                    np2 = F.softmax(nl2, dim=-1)
                    nq1 = (np1 * target_critic.support.unsqueeze(0)).sum(dim=-1, keepdim=True)
                    nq2 = (np2 * target_critic.support.unsqueeze(0)).sum(dim=-1, keepdim=True)
                    use_q1 = nq1 <= nq2
                    n_probs = torch.where(use_q1, np1, np2)
                    adj_rew = b_rew - alpha.item() * nlogp.squeeze(-1)
                    target_dist = c51_project_distribution(n_probs, adj_rew, b_done, critic.support, gamma)

                l1, l2 = critic(nb_obs, b_act)
                c_loss = (
                    -(target_dist * F.log_softmax(l1, dim=-1)).sum(dim=-1).mean()
                    - (target_dist * F.log_softmax(l2, dim=-1)).sum(dim=-1).mean()
                )
                critic_opt.zero_grad(set_to_none=True)
                c_loss.backward()
                torch.nn.utils.clip_grad_norm_(critic.parameters(), 10.0)
                critic_opt.step()
                _clamp_weight_norms(critic, max_norm=8.0)

                pi_a, pi_logp = actor.sample(nb_obs)
                q1_pi, q2_pi = critic.q_values(nb_obs, pi_a)
                q_min = torch.minimum(q1_pi, q2_pi)
                a_loss = (alpha * pi_logp - q_min).mean()
                actor_opt.zero_grad(set_to_none=True)
                a_loss.backward()
                torch.nn.utils.clip_grad_norm_(actor.parameters(), 5.0)
                actor_opt.step()
                _clamp_weight_norms(actor, max_norm=6.0)

                alpha_loss = -(log_alpha * (pi_logp.detach() + target_entropy)).mean()
                alpha_opt.zero_grad(set_to_none=True)
                alpha_loss.backward()
                alpha_opt.step()

                with torch.no_grad():
                    for p, tp in zip(critic.parameters(), target_critic.parameters()):
                        tp.data.mul_(1.0 - tau).add_(p.data, alpha=tau)

                last_critic_loss = float(c_loss.item())
                last_actor_loss = float(a_loss.item())

        if (it + 1) % 100 == 0 or it == 0:
            print(
                f"[FastSAC] iter {it + 1}/{total_env_iters} | rl_steps={(it + 1) * num_envs} "
                f"| dt={time.perf_counter() - t0:.1f}s | wins={train_wins}/{train_dones} "
                f"| c_loss={last_critic_loss:.3f}",
                flush=True,
            )

    if use_cuda:
        torch.cuda.synchronize()
    train_wall_s = time.perf_counter() - t0

    # 광역 DR 평가 (결정론적 정책, N = eval_episodes, 1~20 km)
    eval_env = VecWvrBfmEnvGpu(
        num_envs=eval_episodes,
        blue_params=F16Params.jang_2012(),
        red_params=F16Params.red_degraded(),
        wez_cfg=GunWezConfig.jang_2012(),
        action_repeat=5,
        max_time_s=max_time_s,
        wide_dr=True,
        dr_dist_min_m=dr_dist_min_m,
        dr_dist_max_m=dr_dist_max_m,
        obs_pos_sigma_max_m=10.0,
        obs_vel_sigma_max_mps=1.0,
        device=device,
        seed=seed + 999,
    )
    e_obs = eval_env.reset()
    finished = torch.zeros(eval_episodes, dtype=torch.bool, device=device)
    e_won = torch.zeros(eval_episodes, dtype=torch.bool, device=device)
    e_lost = torch.zeros(eval_episodes, dtype=torch.bool, device=device)
    e_stall = torch.zeros(eval_episodes, dtype=torch.bool, device=device)
    e_deck = torch.zeros(eval_episodes, dtype=torch.bool, device=device)
    e_wez = torch.zeros(eval_episodes, device=device)
    nan_detected = False

    with torch.no_grad():
        for _ in range(eval_env.max_steps + 2):
            if finished.all():
                break
            a_det = actor.act_deterministic(obs_norm.normalize(e_obs))
            e_obs, _, _, e_info = eval_env.step(a_det)
            nan_detected = nan_detected or bool(e_info["nan_any"].item())
            newly = e_info["done"] & (~finished)
            e_won = e_won | (newly & e_info["won"])
            e_lost = e_lost | (newly & e_info["lost"])
            e_stall = e_stall | (newly & e_info["blue_stall"])
            e_deck = e_deck | (newly & e_info["blue_deck"])
            e_wez = torch.where(newly, e_info["blue_wez_time"], e_wez)
            finished = finished | newly

    n_done = max(1, int(finished.sum().item()))
    win_rate = 100.0 * float(e_won.sum().item()) / n_done
    loss_rate = 100.0 * float(e_lost.sum().item()) / n_done
    draw_rate = max(0.0, 100.0 - win_rate - loss_rate)
    surv_rate = 100.0 - loss_rate
    stall_rate = 100.0 * float(e_stall.sum().item()) / n_done
    deck_rate = 100.0 * float(e_deck.sum().item()) / n_done
    wez_mean = float(e_wez[finished].mean().item()) if int(finished.sum().item()) > 0 else 0.0
    vram_peak_mb = (torch.cuda.max_memory_allocated(device) / (1024 * 1024)) if use_cuda else 0.0

    result = {
        "algorithm": "FastSAC (SimBa + Distributional C51 + FlashSAC Norm Bound)",
        "device": str(device),
        "dr_dist_range_m": [dr_dist_min_m, dr_dist_max_m],
        "max_time_s": max_time_s,
        "num_envs": num_envs,
        "total_env_iters": total_env_iters,
        "total_rl_steps": total_env_iters * num_envs,
        "total_sim_50hz_steps": total_env_iters * num_envs * env.action_repeat,
        "sim_50hz_sps": round(sim_steps_per_sec, 1),
        "rl_sps": round(rl_steps_per_sec, 1),
        "train_wall_s": round(train_wall_s, 2),
        "vram_peak_mb": round(vram_peak_mb, 1),
        "eval_wide_dr_n": n_done,
        "eval_wide_dr_win_rate_pct": round(win_rate, 2),
        "eval_wide_dr_loss_rate_pct": round(loss_rate, 2),
        "eval_wide_dr_draw_rate_pct": round(draw_rate, 2),
        "eval_wide_dr_survival_rate_pct": round(surv_rate, 2),
        "eval_wide_dr_stall_rate_pct": round(stall_rate, 2),
        "eval_wide_dr_deck_rate_pct": round(deck_rate, 2),
        "eval_wide_dr_wez_mean_s": round(wez_mean, 3),
        "nan_detected": nan_detected,
        "last_critic_loss": round(last_critic_loss, 4),
        "last_actor_loss": round(last_actor_loss, 4),
    }

    ckpt_path = out_ckpt or (Path(__file__).resolve().parent / "checkpoints" / "bfm_fastsac_jang2012.npz")
    actor.save_npz(ckpt_path, obs_norm, result)
    result["checkpoint"] = str(ckpt_path)
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="Train FastSAC (SimBa+C51) on GPU vectorized 5-DoF WVR (1~20 km).")
    ap.add_argument("--num-envs", type=int, default=512)
    ap.add_argument("--iters", type=int, default=900)
    ap.add_argument("--batch-size", type=int, default=1024)
    ap.add_argument("--utd", type=int, default=2)
    ap.add_argument("--eval-episodes", type=int, default=250)
    ap.add_argument("--dr-dist-min-m", type=float, default=1000.0)
    ap.add_argument("--dr-dist-max-m", type=float, default=20000.0)
    ap.add_argument("--max-time-s", type=float, default=160.0)
    ap.add_argument("--seed", type=int, default=20261231)
    ap.add_argument("--out-json", type=str, default="")
    args = ap.parse_args()

    res = train_fastsac(
        num_envs=args.num_envs,
        total_env_iters=args.iters,
        batch_size=args.batch_size,
        utd=args.utd,
        eval_episodes=args.eval_episodes,
        dr_dist_min_m=args.dr_dist_min_m,
        dr_dist_max_m=args.dr_dist_max_m,
        max_time_s=args.max_time_s,
        seed=args.seed,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    if args.out_json:
        p = Path(args.out_json)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()

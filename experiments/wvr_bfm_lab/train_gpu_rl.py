"""RTX 4070 GPU(PyTorch CUDA) 격리 학습기: 1:1 장기 학습(PPO/SAC) + 2:2/4:4 CTDE MAPPO.

- 학습은 격리 환경 `build/wvr-rl-venv` (PyTorch CUDA)에서 수행한다.
- 병렬 롤아웃 워커는 `_rl_workers.py`(PyTorch 미임포트)로 분리해 Windows spawn 오버헤드를 최소화했다.
- 모든 체크포인트는 순수 NumPy `.npz` (< 250 KB)로 내보내 루트 `.venv`(PyTorch 없음)에서
  50 Hz 결정론적 추론 및 `pytest`가 100% 통과하도록 보장한다.
- 1:1 PPO/SAC는 기존 7대진 평가 대비 실제로 개선된 모델만 체크포인트와 `weights/`를 갱신한다.

실행:
    build\\wvr-rl-venv\\Scripts\\python.exe -m experiments.wvr_bfm_lab.train_gpu_rl --mode all
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.wvr_bfm_lab._rl_workers import (
    eval_cases_spec,
    worker_1v1_episode,
    worker_eval_1v1_case,
    worker_eval_multi_case,
    worker_multi_episode,
)
from experiments.wvr_bfm_lab.bfm_pilot import BaselineOpponent
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig
from experiments.wvr_bfm_lab.multi_wvr_env import CENTRAL_STATE_DIM, MULTI_OBS_DIM
from experiments.wvr_bfm_lab.rl_policy import (
    ACT_DIM,
    OBS_DIM,
    MlpActorCritic,
    RlBfmPilot,
    RunningMeanStd,
)
from experiments.wvr_bfm_lab.train_rl import CKPT_DIR, DEFAULT_CKPT, SAC_CKPT, TRPO_CKPT
from experiments.wvr_bfm_lab.wvr_env import WvrBfmEnv

WEIGHTS_DIR = ROOT / "algorithms" / "src" / "swarm_algorithms" / "weights"
MAPPO_2V2_CKPT = CKPT_DIR / "bfm_mappo_2v2_jang2012.npz"
MAPPO_4V4_CKPT = CKPT_DIR / "bfm_mappo_4v4_jang2012.npz"
RESULTS_JSON = CKPT_DIR / "gpu_train_results.json"


class TorchActor(nn.Module):
    def __init__(self, obs_dim: int, act_dim: int, hidden: int = 64, init_log_std: float = -0.65) -> None:
        super().__init__()
        self.obs_dim = obs_dim
        self.act_dim = act_dim
        self.hidden = hidden
        self.fc1 = nn.Linear(obs_dim, hidden)
        self.fc2 = nn.Linear(hidden, hidden)
        self.fc3 = nn.Linear(hidden, act_dim)
        self.log_std = nn.Parameter(torch.full((act_dim,), init_log_std, dtype=torch.float32))
        for layer, gain in ((self.fc1, math.sqrt(2.0)), (self.fc2, math.sqrt(2.0)), (self.fc3, 0.15)):
            nn.init.orthogonal_(layer.weight, gain=gain)
            nn.init.zeros_(layer.bias)

    def forward(self, obs: torch.Tensor) -> torch.Tensor:
        return torch.tanh(self.fc3(torch.tanh(self.fc2(torch.tanh(self.fc1(obs))))))

    def evaluate_actions(self, obs: torch.Tensor, actions: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        mean = self.forward(obs)
        log_std = torch.clamp(self.log_std, -2.2, 0.5)
        std = torch.exp(log_std)
        diff = (actions - mean) / std
        log_prob = -0.5 * torch.sum(diff * diff + 2.0 * log_std + math.log(2.0 * math.pi), dim=-1)
        entropy = torch.sum(log_std + 0.5 * math.log(2.0 * math.pi * math.e))
        return log_prob, entropy

    def export_numpy(self) -> dict[str, np.ndarray]:
        with torch.no_grad():
            return {
                "actor_w1": self.fc1.weight.detach().cpu().numpy().T.astype(np.float64),
                "actor_b1": self.fc1.bias.detach().cpu().numpy().astype(np.float64),
                "actor_w2": self.fc2.weight.detach().cpu().numpy().T.astype(np.float64),
                "actor_b2": self.fc2.bias.detach().cpu().numpy().astype(np.float64),
                "actor_w3": self.fc3.weight.detach().cpu().numpy().T.astype(np.float64),
                "actor_b3": self.fc3.bias.detach().cpu().numpy().astype(np.float64),
                "actor_log_std": self.log_std.detach().cpu().numpy().astype(np.float64),
            }

    def load_numpy(self, w: dict[str, np.ndarray]) -> None:
        with torch.no_grad():
            self.fc1.weight.copy_(torch.from_numpy(w["actor_w1"].T.astype(np.float32)))
            self.fc1.bias.copy_(torch.from_numpy(w["actor_b1"].astype(np.float32)))
            self.fc2.weight.copy_(torch.from_numpy(w["actor_w2"].T.astype(np.float32)))
            self.fc2.bias.copy_(torch.from_numpy(w["actor_b2"].astype(np.float32)))
            self.fc3.weight.copy_(torch.from_numpy(w["actor_w3"].T.astype(np.float32)))
            self.fc3.bias.copy_(torch.from_numpy(w["actor_b3"].astype(np.float32)))
            self.log_std.copy_(torch.from_numpy(w["actor_log_std"].astype(np.float32)))


class TorchCritic(nn.Module):
    def __init__(self, in_dim: int, hidden: int = 64) -> None:
        super().__init__()
        self.in_dim = in_dim
        self.hidden = hidden
        self.fc1 = nn.Linear(in_dim, hidden)
        self.fc2 = nn.Linear(hidden, hidden)
        self.fc3 = nn.Linear(hidden, 1)
        for layer, gain in ((self.fc1, math.sqrt(2.0)), (self.fc2, math.sqrt(2.0)), (self.fc3, 0.5)):
            nn.init.orthogonal_(layer.weight, gain=gain)
            nn.init.zeros_(layer.bias)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.fc3(torch.tanh(self.fc2(torch.tanh(self.fc1(x))))).squeeze(-1)

    def export_numpy(self) -> dict[str, np.ndarray]:
        with torch.no_grad():
            return {
                "critic_w1": self.fc1.weight.detach().cpu().numpy().T.astype(np.float64),
                "critic_b1": self.fc1.bias.detach().cpu().numpy().astype(np.float64),
                "critic_w2": self.fc2.weight.detach().cpu().numpy().T.astype(np.float64),
                "critic_b2": self.fc2.bias.detach().cpu().numpy().astype(np.float64),
                "critic_w3": self.fc3.weight.detach().cpu().numpy().T.astype(np.float64),
                "critic_b3": self.fc3.bias.detach().cpu().numpy().astype(np.float64),
            }

    def load_numpy(self, w: dict[str, np.ndarray]) -> None:
        with torch.no_grad():
            self.fc1.weight.copy_(torch.from_numpy(w["critic_w1"].T.astype(np.float32)))
            self.fc1.bias.copy_(torch.from_numpy(w["critic_b1"].astype(np.float32)))
            self.fc2.weight.copy_(torch.from_numpy(w["critic_w2"].T.astype(np.float32)))
            self.fc2.bias.copy_(torch.from_numpy(w["critic_b2"].astype(np.float32)))
            self.fc3.weight.copy_(torch.from_numpy(w["critic_w3"].T.astype(np.float32)))
            self.fc3.bias.copy_(torch.from_numpy(w["critic_b3"].astype(np.float32)))


class TorchTwinQ(nn.Module):
    def __init__(self, obs_dim: int, act_dim: int, hidden: int = 128) -> None:
        super().__init__()
        self.q1 = nn.Sequential(
            nn.Linear(obs_dim + act_dim, hidden), nn.Tanh(),
            nn.Linear(hidden, hidden), nn.Tanh(),
            nn.Linear(hidden, 1),
        )
        self.q2 = nn.Sequential(
            nn.Linear(obs_dim + act_dim, hidden), nn.Tanh(),
            nn.Linear(hidden, hidden), nn.Tanh(),
            nn.Linear(hidden, 1),
        )

    def forward(self, obs: torch.Tensor, act: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        x = torch.cat([obs, act], dim=-1)
        return self.q1(x).squeeze(-1), self.q2(x).squeeze(-1)


def _export_to_mlp_npz(
    actor: TorchActor,
    obs_rms: RunningMeanStd,
    save_path: Path,
    metadata: dict[str, Any],
    critic_for_export: TorchCritic | None = None,
) -> None:
    pol = MlpActorCritic(obs_dim=actor.obs_dim, act_dim=actor.act_dim, hidden=actor.hidden)
    weights = pol.clone_weights()
    weights.update(actor.export_numpy())
    if critic_for_export is not None and critic_for_export.in_dim == actor.obs_dim and critic_for_export.hidden == actor.hidden:
        weights.update(critic_for_export.export_numpy())
    pol.load_weights(weights)
    pol.save_npz(save_path, obs_rms=obs_rms, metadata=metadata)


def _compute_gae(
    rewards: np.ndarray, values: np.ndarray, dones: np.ndarray, gamma: float = 0.99, lam: float = 0.95
) -> tuple[np.ndarray, np.ndarray]:
    n = len(rewards)
    adv = np.zeros(n, dtype=np.float32)
    last_gae = 0.0
    for t in reversed(range(n)):
        non_term = 0.0 if dones[t] else 1.0
        next_val = 0.0 if t == n - 1 else float(values[t + 1])
        delta = float(rewards[t]) + gamma * next_val * non_term - float(values[t])
        last_gae = delta + gamma * lam * non_term * last_gae
        adv[t] = last_gae
    return adv, adv + values.astype(np.float32)


def eval_1v1_parallel(ex: ProcessPoolExecutor, ckpt_path: Path, max_time_s: float = 60.0) -> dict[str, Any]:
    cases = eval_cases_spec()
    jobs = [(idx, setup, opp, wez, str(ckpt_path), max_time_s) for idx, (_, setup, opp, wez) in enumerate(cases)]
    res = list(ex.map(worker_eval_1v1_case, jobs))
    return {
        "wins": sum(1 for r in res if r["winner"] == "blue"),
        "avg_wez_s": round(float(np.mean([r["wez_s"] for r in res])), 3),
        "avg_j_lambda": round(float(np.mean([r["j_lambda"] for r in res])), 2),
        "min_alt_m": round(float(min(r["min_alt_m"] for r in res)), 1),
        "min_speed_mps": round(float(min(r["min_speed_mps"] for r in res)), 1),
        "stalls": sum(1 for r in res if r["stalled"]),
        "nans": sum(1 for r in res if r["nan_detected"]),
    }


def eval_multi_parallel(
    ex: ProcessPoolExecutor,
    n_agents: int,
    mappo_ckpt: Path,
    *,
    teams: tuple[str, ...] = ("random", "mappo", "rule"),
    max_time_s: float = 65.0,
    seed_base: int = 300,
) -> dict[str, Any]:
    setups = ["offensive", "offensive", "neutral", "neutral", "head_on", "defensive"]
    out: dict[str, Any] = {"n_agents": n_agents, "n_episodes": len(setups), "teams": {}}
    for team_name in teams:
        jobs = [(idx, n_agents, setup, team_name, str(mappo_ckpt), max_time_s, seed_base) for idx, setup in enumerate(setups)]
        res = list(ex.map(worker_eval_multi_case, jobs))
        wins = sum(1 for r in res if r["winner"] == "blue")
        draws = sum(1 for r in res if r["winner"] == "draw")
        out["teams"][team_name] = {
            "wins": wins,
            "draws": draws,
            "win_rate": round(wins / len(res), 3),
            "avg_blue_alive": round(float(np.mean([r["blue_alive"] for r in res])), 2),
            "avg_red_alive": round(float(np.mean([r["red_alive"] for r in res])), 2),
            "avg_wez_s": round(float(np.mean([r["wez_s"] for r in res])), 2),
            "avg_j_lambda": round(float(np.mean([r["j_lambda"] for r in res])), 2),
            "min_alt_m": round(float(min(r["min_alt_m"] for r in res)), 1),
            "min_speed_mps": round(float(min(r["min_speed_mps"] for r in res)), 1),
            "blue_stalls": sum(int(r["blue_stalls"]) for r in res),
            "mac_count": sum(int(r["mac_count"]) for r in res),
            "nans": sum(1 for r in res if r["nan_detected"]),
        }
    return out


def _check_1v1_regression_gate(ckpt_path: Path, *, require_evasive_kill: bool = True) -> bool:
    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()
    if require_evasive_kill:
        env_ev = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=60.0)
        s_ev = env_ev.run_episode(
            RlBfmPilot.from_npz(env_ev.dyn, ckpt_path, wez_cfg=wez, deterministic=True),
            BaselineOpponent(env_ev.dyn, mode="evasive_turn"),
            setup="neutral",
            seed=102,
        )
        if s_ev.nan_detected or s_ev.stalled or s_ev.blue_min_alt_m <= params.hard_deck_m:
            return False
        if s_ev.winner != "blue" or s_ev.blue_wez_time_s < 2.0:
            return False
    env_ob = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=20.0)
    s_ob = env_ob.run_episode(
        RlBfmPilot.from_npz(env_ob.dyn, ckpt_path, wez_cfg=wez, deterministic=True),
        BaselineOpponent(env_ob.dyn, mode="orbit"),
        setup="offensive",
        seed=77,
    )
    return (
        not s_ob.nan_detected
        and not s_ob.stalled
        and s_ob.blue_min_alt_m > params.hard_deck_m
        and s_ob.blue_avg_j_lambda > 75.0
    )


def _is_1v1_improved(cand: dict[str, Any], base: dict[str, Any]) -> bool:
    if cand["stalls"] > 0 or cand["nans"] > 0 or cand["min_alt_m"] <= 304.8:
        return False
    if cand["wins"] > base["wins"]:
        return True
    if cand["wins"] == base["wins"]:
        if cand["avg_wez_s"] > base["avg_wez_s"] + 0.05:
            return True
        if abs(cand["avg_wez_s"] - base["avg_wez_s"]) <= 0.05 and cand["avg_j_lambda"] > base["avg_j_lambda"] + 0.3:
            return True
    return False


def _eval_1v1_noisy_mc_score(ex: ProcessPoolExecutor, ckpt_path: Path, n_eps: int = 16) -> dict[str, Any]:
    """광역 DR + 항법 잡음(σ_pos=10m, σ_vel=1.0m/s) + 표준 대진 혼합 고속 평가."""
    from experiments.wvr_bfm_lab._rl_workers import worker_eval_1v1_noisy
    jobs = [(i, str(ckpt_path), i >= n_eps // 2) for i in range(n_eps)]
    res = list(ex.map(worker_eval_1v1_noisy, jobs))
    wins = sum(1 for r in res if r["winner"] == "blue")
    losses = sum(1 for r in res if r["winner"] == "red")
    stalls = sum(1 for r in res if r["stalled"])
    decks = sum(1 for r in res if r["hard_deck"])
    nans = sum(1 for r in res if r["nan_detected"])
    return {
        "n": len(res),
        "wins": wins,
        "losses": losses,
        "win_rate": round(wins / max(1, len(res)), 3),
        "avg_wez_s": round(float(np.mean([r["wez_s"] for r in res])), 2),
        "stalls": stalls,
        "decks": decks,
        "nans": nans,
    }


def _eval_2v2_noisy_mc_score(ex: ProcessPoolExecutor, ckpt_path: Path, n_eps: int = 16) -> dict[str, Any]:
    """2:2 광역 DR + 항법 잡음(σ_pos=10m, σ_vel=1.0m/s) + 표준 대진 혼합 고속 평가."""
    from experiments.wvr_bfm_lab._rl_workers import worker_eval_2v2_noisy
    jobs = [(i, str(ckpt_path), i >= n_eps // 2) for i in range(n_eps)]
    res = list(ex.map(worker_eval_2v2_noisy, jobs))
    wins = sum(1 for r in res if r["winner"] == "blue")
    macs = sum(1 for r in res if r["mac_count"] > 0)
    stalls = sum(1 for r in res if r["blue_stalls"] > 0)
    nans = sum(1 for r in res if r["nan_detected"])
    return {
        "n": len(res),
        "wins": wins,
        "win_rate": round(wins / max(1, len(res)), 3),
        "mac_rate": round(macs / max(1, len(res)), 3),
        "avg_surv": round(float(np.mean([r["blue_alive"] / 2.0 for r in res])), 3),
        "avg_wez_s": round(float(np.mean([r["wez_s"] for r in res])), 2),
        "stalls": stalls,
        "nans": nans,
    }


# ---------------------------------------------------------------------------
# ① 1:1 GPU 장기 학습 (PPO / TRPO / SAC)
# ---------------------------------------------------------------------------
def train_1v1_ppo_gpu(
    ex: ProcessPoolExecutor,
    device: torch.device,
    total_iters: int = 24,
    episodes_per_iter: int = 6,
    seed: int = 2026,
    domain_rand: bool = False,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)

    actor = TorchActor(OBS_DIM, ACT_DIM, hidden=64, init_log_std=-0.75).to(device)
    critic = TorchCritic(OBS_DIM, hidden=64).to(device)
    obs_rms = RunningMeanStd((OBS_DIM,))

    if DEFAULT_CKPT.exists():
        base_pol, base_rms, _ = MlpActorCritic.load_npz(DEFAULT_CKPT)
        w = base_pol.clone_weights()
        actor.load_numpy(w)
        critic.load_numpy(w)
        obs_rms = base_rms
        with torch.no_grad():
            actor.log_std.fill_(-0.75 if domain_rand else -0.9)

    opt_a = torch.optim.Adam(actor.parameters(), lr=3.0e-4 if domain_rand else 2.5e-4)
    opt_c = torch.optim.Adam(critic.parameters(), lr=1.0e-3 if domain_rand else 7.5e-4)

    selfplay_pool: list[dict[str, np.ndarray]] = []
    total_env_steps = 0
    best_cand_path = CKPT_DIR / "_tmp_ppo_gpu_cand.npz"
    best_score = (-1.0, -1, -1.0)
    base_metrics = eval_1v1_parallel(ex, DEFAULT_CKPT)
    base_mc = _eval_1v1_noisy_mc_score(ex, DEFAULT_CKPT) if domain_rand else None
    print(f"[1v1 PPO GPU | dr={domain_rand}] Baseline: {base_metrics} | noisy_mc={base_mc}", flush=True)

    for it in range(total_iters):
        w_np = {**actor.export_numpy(), **critic.export_numpy()}
        tasks = []
        for ep in range(episodes_per_iter):
            use_ep_dr = domain_rand and (ep % 4 != 3)  # 75% 광역 DR, 25% 표준 배치 유지
            if domain_rand:
                if ep % 5 == 4 and selfplay_pool and it >= total_iters // 3:
                    opp = "selfplay"
                    opp_w = selfplay_pool[int(rng.integers(0, len(selfplay_pool)))]
                    red_preset = "jang_2012"
                else:
                    opp = ("rule", "rule", "evasive_turn", "rule", "orbit", "rule")[ep % 6]
                    opp_w = None
                    red_preset = "red_degraded" if opp == "rule" else "jang_2012"
                setup = "wide_dr" if use_ep_dr else ("offensive", "neutral", "defensive", "head_on")[ep % 4]
                ep_max_t = 90.0 if use_ep_dr else 60.0
            elif it < total_iters // 2:
                opp = ("level", "orbit", "evasive_turn", "rule", "evasive_turn", "orbit")[ep % 6]
                setup = ("offensive", "offensive", "neutral", "offensive", "defensive", "neutral")[ep % 6]
                opp_w = None
                red_preset = "jang_2012"
                ep_max_t = 40.0
            else:
                if ep % 3 == 0 and selfplay_pool:
                    opp = "selfplay"
                    opp_w = selfplay_pool[int(rng.integers(0, len(selfplay_pool)))]
                    setup = "neutral" if ep == 0 else "offensive"
                else:
                    opp = ("rule", "evasive_turn", "orbit", "level")[ep % 4]
                    setup = ("offensive", "neutral", "offensive", "defensive")[ep % 4]
                    opp_w = None
                red_preset = "jang_2012"
                ep_max_t = 40.0
            tasks.append({
                "seed": int(rng.integers(0, 1_000_000)),
                "setup": setup,
                "opp_kind": opp,
                "max_time_s": ep_max_t,
                "action_repeat": 5,
                "stochastic": True,
                "domain_rand": use_ep_dr,
                "red_preset": red_preset,
                "kill_focused_reward": domain_rand,
                "weights": w_np,
                "opp_weights": opp_w,
                "rms_mean": obs_rms.mean,
                "rms_var": obs_rms.var,
                "rms_count": obs_rms.count,
            })

        results = list(ex.map(worker_1v1_episode, tasks))
        b_obs, b_act, b_lp, b_adv, b_ret = [], [], [], [], []
        for r in results:
            obs_rms.update(r["raw_obs"])
            adv, ret = _compute_gae(r["rewards"], r["values"], r["dones"])
            b_obs.append(r["obs"])
            b_act.append(r["actions"])
            b_lp.append(r["log_probs"])
            b_adv.append(adv)
            b_ret.append(ret)
            total_env_steps += int(r["env_steps"])

        obs_t = torch.from_numpy(np.concatenate(b_obs)).to(device)
        act_t = torch.from_numpy(np.concatenate(b_act)).to(device)
        old_lp_t = torch.from_numpy(np.concatenate(b_lp)).to(device)
        adv_t = torch.from_numpy(np.concatenate(b_adv)).to(device)
        ret_t = torch.from_numpy(np.concatenate(b_ret)).to(device)
        adv_t = (adv_t - adv_t.mean()) / (adv_t.std() + 1e-8)

        n = obs_t.shape[0]
        for _ in range(6):
            perm = torch.randperm(n, device=device)
            for s in range(0, n, 128):
                mb = perm[s : s + 128]
                if len(mb) < 16:
                    continue
                lp, ent = actor.evaluate_actions(obs_t[mb], act_t[mb])
                ratio = torch.exp(torch.clamp(lp - old_lp_t[mb], -10.0, 10.0))
                pi_loss = -torch.min(ratio * adv_t[mb], torch.clamp(ratio, 0.8, 1.2) * adv_t[mb]).mean() - 0.004 * ent
                opt_a.zero_grad()
                pi_loss.backward()
                nn.utils.clip_grad_norm_(actor.parameters(), 0.5)
                opt_a.step()

                vf_loss = 0.5 * F.mse_loss(critic(obs_t[mb]), ret_t[mb])
                opt_c.zero_grad()
                vf_loss.backward()
                nn.utils.clip_grad_norm_(critic.parameters(), 0.5)
                opt_c.step()

        if (it + 1) % 4 == 0 or it == total_iters - 1:
            selfplay_pool.append({**actor.export_numpy(), **critic.export_numpy()})
            if len(selfplay_pool) > 6:
                selfplay_pool.pop(0)
            tmp_eval = CKPT_DIR / "_tmp_ppo_eval.npz"
            _export_to_mlp_npz(actor, obs_rms, tmp_eval, {"algo": "ppo", "airframe_preset": "jang_2012"}, critic)
            cm = eval_1v1_parallel(ex, tmp_eval)
            mc = _eval_1v1_noisy_mc_score(ex, tmp_eval) if domain_rand else None
            if domain_rand and mc is not None:
                sc = (mc["win_rate"], cm["wins"], cm["avg_j_lambda"])
                print(
                    f"  [1v1 PPO GPU DR] iter={it+1:2d}/{total_iters} steps={total_env_steps} "
                    f"mc_win={mc['win_rate']*100:.1f}% ({mc['wins']}/{mc['n']}) "
                    f"std_wins={cm['wins']}/7 wez={cm['avg_wez_s']:.2f}s J={cm['avg_j_lambda']:.1f}",
                    flush=True,
                )
                ok = cm["stalls"] == 0 and cm["nans"] == 0 and cm["min_alt_m"] > 304.8 and mc["nans"] == 0 and mc["stalls"] == 0
            else:
                sc = (float(cm["wins"]), cm["avg_wez_s"], cm["avg_j_lambda"])
                print(
                    f"  [1v1 PPO GPU] iter={it+1:2d}/{total_iters} steps={total_env_steps} "
                    f"wins={cm['wins']}/7 wez={cm['avg_wez_s']:.2f}s J={cm['avg_j_lambda']:.1f}",
                    flush=True,
                )
                ok = cm["stalls"] == 0 and cm["nans"] == 0 and cm["min_alt_m"] > 304.8
            if ok and sc > best_score:
                best_score = sc
                shutil.copy2(tmp_eval, best_cand_path)
            tmp_eval.unlink(missing_ok=True)

    elapsed_s = time.perf_counter() - t0
    updated = False
    cand_metrics = base_metrics
    cand_mc = base_mc
    if best_cand_path.exists():
        cand_metrics = eval_1v1_parallel(ex, best_cand_path)
        cand_mc = _eval_1v1_noisy_mc_score(ex, best_cand_path) if domain_rand else None
        improved = (
            (cand_mc is not None and base_mc is not None and cand_mc["win_rate"] >= base_mc["win_rate"] and cand_metrics["stalls"] == 0 and cand_metrics["nans"] == 0)
            if domain_rand
            else _is_1v1_improved(cand_metrics, base_metrics)
        )
        gate_ok = _check_1v1_regression_gate(best_cand_path, require_evasive_kill=True)
        if improved and gate_ok:
            pol, rms, _ = MlpActorCritic.load_npz(best_cand_path)
            pol.save_npz(
                DEFAULT_CKPT,
                obs_rms=rms,
                metadata={
                    "algo": "ppo",
                    "trainer": "pytorch_cuda_rtx4070_wide_dr" if domain_rand else "pytorch_cuda_rtx4070",
                    "airframe_preset": "jang_2012",
                    "wez_preset": "jang_2012",
                    "domain_rand": domain_rand,
                    "total_env_steps": total_env_steps,
                    "elapsed_s": round(elapsed_s, 2),
                    "seed": seed,
                },
            )
            shutil.copy2(DEFAULT_CKPT, WEIGHTS_DIR / DEFAULT_CKPT.name)
            updated = True
        best_cand_path.unlink(missing_ok=True)

    print(f"[1v1 PPO GPU DONE] steps={total_env_steps}, elapsed={elapsed_s:.1f}s, updated={updated}, cand={cand_metrics}, mc={cand_mc}", flush=True)
    return {
        "algo": "ppo",
        "domain_rand": domain_rand,
        "total_env_steps": total_env_steps,
        "elapsed_s": round(elapsed_s, 2),
        "baseline": base_metrics,
        "baseline_mc": base_mc,
        "candidate": cand_metrics,
        "candidate_mc": cand_mc,
        "updated": updated,
    }


def _flat_params(model: nn.Module) -> torch.Tensor:
    return torch.cat([p.data.view(-1) for p in model.parameters()])


def _set_flat_params(model: nn.Module, flat: torch.Tensor) -> None:
    idx = 0
    with torch.no_grad():
        for p in model.parameters():
            n = p.numel()
            p.data.copy_(flat[idx : idx + n].view_as(p))
            idx += n


def _torch_trpo_step(
    actor: TorchActor,
    obs_t: torch.Tensor,
    act_t: torch.Tensor,
    old_lp_t: torch.Tensor,
    adv_t: torch.Tensor,
    max_kl: float = 0.015,
    damping: float = 1e-2,
    cg_iters: int = 10,
) -> tuple[float, float, bool]:
    """PyTorch CUDA autograd 기반 TRPO (FVP + CG + KL Backtracking Line Search)."""
    params = list(actor.parameters())
    with torch.no_grad():
        old_mean = actor(obs_t).detach()
        old_log_std = torch.clamp(actor.log_std, -2.2, 0.5).detach()
        old_std = torch.exp(old_log_std)

    def _get_surr_and_kl() -> tuple[torch.Tensor, torch.Tensor]:
        mean = actor(obs_t)
        log_std = torch.clamp(actor.log_std, -2.2, 0.5)
        std = torch.exp(log_std)
        diff = (act_t - mean) / std
        lp = -0.5 * torch.sum(diff * diff + 2.0 * log_std + math.log(2.0 * math.pi), dim=-1)
        ratio = torch.exp(torch.clamp(lp - old_lp_t, -10.0, 10.0))
        surr = (ratio * adv_t).mean()
        kl = (
            (log_std - old_log_std)
            + (old_std * old_std + (old_mean - mean) ** 2) / (2.0 * std * std)
            - 0.5
        ).sum(dim=-1).mean()
        return surr, kl

    surr_old, _ = _get_surr_and_kl()
    grads = torch.autograd.grad(surr_old, params)
    g = torch.cat([gr.contiguous().view(-1) for gr in grads]).detach()

    def _fvp(v: torch.Tensor) -> torch.Tensor:
        _, kl = _get_surr_and_kl()
        kl_grads = torch.autograd.grad(kl, params, create_graph=True)
        flat_kl_g = torch.cat([gr.contiguous().view(-1) for gr in kl_grads])
        kl_v = (flat_kl_g * v).sum()
        hvp = torch.autograd.grad(kl_v, params)
        return torch.cat([gr.contiguous().view(-1) for gr in hvp]).detach() + damping * v

    # Conjugate Gradient
    x = torch.zeros_like(g)
    r = g.clone()
    p = g.clone()
    rdotr = torch.dot(r, r)
    for _ in range(cg_iters):
        if rdotr.item() < 1e-10:
            break
        z = _fvp(p)
        pdotz = torch.dot(p, z)
        if pdotz.item() <= 1e-12:
            break
        alpha = rdotr / pdotz
        x = x + alpha * p
        r = r - alpha * z
        new_rdotr = torch.dot(r, r)
        p = r + (new_rdotr / (rdotr + 1e-12)) * p
        rdotr = new_rdotr

    shs = 0.5 * torch.dot(x, _fvp(x)).item()
    if shs <= 1e-12 or torch.dot(g, x).item() <= 0.0:
        return 0.0, 0.0, False

    full_step = math.sqrt(max_kl / shs) * x
    theta_old = _flat_params(actor)
    surr_old_val = surr_old.item()

    for k in range(10):
        step_frac = 0.5 ** k
        _set_flat_params(actor, theta_old + step_frac * full_step)
        with torch.no_grad():
            surr_new, kl_new = _get_surr_and_kl()
        if kl_new.item() <= max_kl and surr_new.item() > surr_old_val:
            return surr_new.item() - surr_old_val, kl_new.item(), True

    _set_flat_params(actor, theta_old)
    return 0.0, 0.0, False


def train_1v1_trpo_gpu(
    ex: ProcessPoolExecutor,
    device: torch.device,
    total_iters: int = 24,
    episodes_per_iter: int = 8,
    seed: int = 2028,
    domain_rand: bool = True,
) -> dict[str, Any]:
    """RTX 4070 CUDA TRPO 1:1 광역 DR 재학습."""
    t0 = time.perf_counter()
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)

    actor = TorchActor(OBS_DIM, ACT_DIM, hidden=64, init_log_std=-0.75).to(device)
    critic = TorchCritic(OBS_DIM, hidden=64).to(device)
    obs_rms = RunningMeanStd((OBS_DIM,))

    if TRPO_CKPT.exists():
        base_pol, base_rms, _ = MlpActorCritic.load_npz(TRPO_CKPT)
        w = base_pol.clone_weights()
        actor.load_numpy(w)
        critic.load_numpy(w)
        obs_rms = base_rms
        with torch.no_grad():
            actor.log_std.fill_(-0.75)

    opt_c = torch.optim.Adam(critic.parameters(), lr=1.0e-3)
    selfplay_pool: list[dict[str, np.ndarray]] = []
    total_env_steps = 0
    best_cand_path = CKPT_DIR / "_tmp_trpo_gpu_cand.npz"
    best_score = (-1.0, -1, -1.0)
    base_metrics = eval_1v1_parallel(ex, TRPO_CKPT)
    base_mc = _eval_1v1_noisy_mc_score(ex, TRPO_CKPT)
    print(f"[1v1 TRPO GPU | dr={domain_rand}] Baseline: {base_metrics} | noisy_mc={base_mc}", flush=True)

    for it in range(total_iters):
        w_np = {**actor.export_numpy(), **critic.export_numpy()}
        tasks = []
        for ep in range(episodes_per_iter):
            use_ep_dr = domain_rand and (ep % 4 != 3)
            if ep % 5 == 4 and selfplay_pool and it >= total_iters // 3:
                opp = "selfplay"
                opp_w = selfplay_pool[int(rng.integers(0, len(selfplay_pool)))]
                red_preset = "jang_2012"
            else:
                opp = ("rule", "rule", "evasive_turn", "rule", "orbit", "rule")[ep % 6]
                opp_w = None
                red_preset = "red_degraded" if opp == "rule" else "jang_2012"
            setup = "wide_dr" if use_ep_dr else ("offensive", "neutral", "defensive", "head_on")[ep % 4]
            tasks.append({
                "seed": int(rng.integers(0, 1_000_000)),
                "setup": setup,
                "opp_kind": opp,
                "max_time_s": 90.0 if use_ep_dr else 60.0,
                "action_repeat": 5,
                "stochastic": True,
                "domain_rand": use_ep_dr,
                "red_preset": red_preset,
                "kill_focused_reward": True,
                "weights": w_np,
                "opp_weights": opp_w,
                "rms_mean": obs_rms.mean,
                "rms_var": obs_rms.var,
                "rms_count": obs_rms.count,
            })

        results = list(ex.map(worker_1v1_episode, tasks))
        b_obs, b_act, b_lp, b_adv, b_ret = [], [], [], [], []
        for r in results:
            obs_rms.update(r["raw_obs"])
            adv, ret = _compute_gae(r["rewards"], r["values"], r["dones"])
            b_obs.append(r["obs"])
            b_act.append(r["actions"])
            b_lp.append(r["log_probs"])
            b_adv.append(adv)
            b_ret.append(ret)
            total_env_steps += int(r["env_steps"])

        obs_t = torch.from_numpy(np.concatenate(b_obs)).to(device)
        act_t = torch.from_numpy(np.concatenate(b_act)).to(device)
        old_lp_t = torch.from_numpy(np.concatenate(b_lp)).to(device)
        adv_t = torch.from_numpy(np.concatenate(b_adv)).to(device)
        ret_t = torch.from_numpy(np.concatenate(b_ret)).to(device)
        adv_t = (adv_t - adv_t.mean()) / (adv_t.std() + 1e-8)

        _torch_trpo_step(actor, obs_t, act_t, old_lp_t, adv_t, max_kl=0.015)

        n = obs_t.shape[0]
        for _ in range(5):
            perm = torch.randperm(n, device=device)
            for s in range(0, n, 128):
                mb = perm[s : s + 128]
                if len(mb) < 16:
                    continue
                vf_loss = 0.5 * F.mse_loss(critic(obs_t[mb]), ret_t[mb])
                opt_c.zero_grad()
                vf_loss.backward()
                nn.utils.clip_grad_norm_(critic.parameters(), 0.5)
                opt_c.step()

        if (it + 1) % 4 == 0 or it == total_iters - 1:
            selfplay_pool.append({**actor.export_numpy(), **critic.export_numpy()})
            if len(selfplay_pool) > 6:
                selfplay_pool.pop(0)
            tmp_eval = CKPT_DIR / "_tmp_trpo_eval.npz"
            _export_to_mlp_npz(actor, obs_rms, tmp_eval, {"algo": "trpo", "airframe_preset": "jang_2012"}, critic)
            cm = eval_1v1_parallel(ex, tmp_eval)
            mc = _eval_1v1_noisy_mc_score(ex, tmp_eval)
            sc = (mc["win_rate"], cm["wins"], cm["avg_j_lambda"])
            print(
                f"  [1v1 TRPO GPU DR] iter={it+1:2d}/{total_iters} steps={total_env_steps} "
                f"mc_win={mc['win_rate']*100:.1f}% ({mc['wins']}/{mc['n']}) "
                f"std_wins={cm['wins']}/7 wez={cm['avg_wez_s']:.2f}s J={cm['avg_j_lambda']:.1f}",
                flush=True,
            )
            if cm["stalls"] == 0 and cm["nans"] == 0 and cm["min_alt_m"] > 304.8 and mc["nans"] == 0 and mc["stalls"] == 0 and sc > best_score:
                best_score = sc
                shutil.copy2(tmp_eval, best_cand_path)
            tmp_eval.unlink(missing_ok=True)

    elapsed_s = time.perf_counter() - t0
    updated = False
    cand_metrics = base_metrics
    cand_mc = base_mc
    if best_cand_path.exists():
        cand_metrics = eval_1v1_parallel(ex, best_cand_path)
        cand_mc = _eval_1v1_noisy_mc_score(ex, best_cand_path)
        improved = cand_mc["win_rate"] >= base_mc["win_rate"] and cand_metrics["stalls"] == 0 and cand_metrics["nans"] == 0
        gate_ok = _check_1v1_regression_gate(best_cand_path, require_evasive_kill=False)
        if improved and gate_ok:
            pol, rms, _ = MlpActorCritic.load_npz(best_cand_path)
            pol.save_npz(
                TRPO_CKPT,
                obs_rms=rms,
                metadata={
                    "algo": "trpo",
                    "trainer": "pytorch_cuda_rtx4070_wide_dr",
                    "airframe_preset": "jang_2012",
                    "wez_preset": "jang_2012",
                    "domain_rand": domain_rand,
                    "total_env_steps": total_env_steps,
                    "elapsed_s": round(elapsed_s, 2),
                    "seed": seed,
                },
            )
            shutil.copy2(TRPO_CKPT, WEIGHTS_DIR / TRPO_CKPT.name)
            updated = True
        best_cand_path.unlink(missing_ok=True)

    print(f"[1v1 TRPO GPU DONE] steps={total_env_steps}, elapsed={elapsed_s:.1f}s, updated={updated}, cand={cand_metrics}, mc={cand_mc}", flush=True)
    return {
        "algo": "trpo",
        "domain_rand": domain_rand,
        "total_env_steps": total_env_steps,
        "elapsed_s": round(elapsed_s, 2),
        "baseline": base_metrics,
        "baseline_mc": base_mc,
        "candidate": cand_metrics,
        "candidate_mc": cand_mc,
        "updated": updated,
    }


def train_1v1_sac_gpu(
    ex: ProcessPoolExecutor,
    device: torch.device,
    total_rounds: int = 24,
    episodes_per_round: int = 6,
    seed: int = 2027,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)

    actor = TorchActor(OBS_DIM, ACT_DIM, hidden=64, init_log_std=-0.8).to(device)
    twin_q = TorchTwinQ(OBS_DIM, ACT_DIM, hidden=128).to(device)
    target_q = TorchTwinQ(OBS_DIM, ACT_DIM, hidden=128).to(device)
    target_q.load_state_dict(twin_q.state_dict())
    critic_dummy = TorchCritic(OBS_DIM, hidden=64).to(device)
    obs_rms = RunningMeanStd((OBS_DIM,))

    if SAC_CKPT.exists():
        base_pol, base_rms, _ = MlpActorCritic.load_npz(SAC_CKPT)
        actor.load_numpy(base_pol.clone_weights())
        obs_rms = base_rms
        with torch.no_grad():
            actor.log_std.fill_(-0.95)

    log_alpha = torch.tensor(math.log(0.05), dtype=torch.float32, device=device, requires_grad=True)
    target_entropy = -float(ACT_DIM) * 0.8
    opt_a = torch.optim.Adam(actor.parameters(), lr=2.0e-4)
    opt_q = torch.optim.Adam(twin_q.parameters(), lr=5.0e-4)
    opt_alpha = torch.optim.Adam([log_alpha], lr=3.0e-4)

    cap = 150_000
    buf_o = np.zeros((cap, OBS_DIM), dtype=np.float32)
    buf_a = np.zeros((cap, ACT_DIM), dtype=np.float32)
    buf_r = np.zeros(cap, dtype=np.float32)
    buf_no = np.zeros((cap, OBS_DIM), dtype=np.float32)
    buf_d = np.zeros(cap, dtype=np.float32)
    ptr, size = 0, 0

    total_env_steps = 0
    best_cand_path = CKPT_DIR / "_tmp_sac_gpu_cand.npz"
    best_score = (-1, -1.0, -1.0)
    base_metrics = eval_1v1_parallel(ex, SAC_CKPT)
    print(f"[1v1 SAC GPU] Baseline: {base_metrics}", flush=True)

    for rd in range(total_rounds):
        w_np = {**actor.export_numpy(), **critic_dummy.export_numpy()}
        tasks = []
        for ep in range(episodes_per_round):
            opp = ("level", "orbit", "evasive_turn", "rule", "evasive_turn", "orbit")[ep % 6]
            setup = ("offensive", "offensive", "neutral", "offensive", "defensive", "neutral")[ep % 6]
            tasks.append({
                "seed": int(rng.integers(0, 1_000_000)),
                "setup": setup,
                "opp_kind": opp,
                "max_time_s": 40.0,
                "action_repeat": 5,
                "stochastic": True,
                "weights": w_np,
                "opp_weights": None,
                "rms_mean": obs_rms.mean,
                "rms_var": obs_rms.var,
                "rms_count": obs_rms.count,
            })

        results = list(ex.map(worker_1v1_episode, tasks))
        for r in results:
            obs_rms.update(r["raw_obs"])
            k = len(r["rewards"])
            idx = (np.arange(k) + ptr) % cap
            buf_o[idx] = r["obs"]
            buf_a[idx] = r["actions"]
            buf_r[idx] = r["rewards"]
            buf_no[idx] = r["next_obs"]
            buf_d[idx] = r["dones"].astype(np.float32)
            ptr = (ptr + k) % cap
            size = min(cap, size + k)
            total_env_steps += int(r["env_steps"])

        if size >= 512:
            for _ in range(128):
                mb = rng.integers(0, size, size=256)
                o_t = torch.from_numpy(buf_o[mb]).to(device)
                a_t = torch.from_numpy(buf_a[mb]).to(device)
                r_t = torch.from_numpy(buf_r[mb]).to(device)
                no_t = torch.from_numpy(buf_no[mb]).to(device)
                d_t = torch.from_numpy(buf_d[mb]).to(device)

                alpha = log_alpha.exp().detach()
                with torch.no_grad():
                    n_mean = actor(no_t)
                    n_std = torch.exp(torch.clamp(actor.log_std, -2.2, 0.5))
                    n_act = torch.clamp(n_mean + n_std * torch.randn_like(n_mean), -1.0, 1.0)
                    n_lp, _ = actor.evaluate_actions(no_t, n_act)
                    tq1, tq2 = target_q(no_t, n_act)
                    y = r_t + 0.99 * (1.0 - d_t) * (torch.minimum(tq1, tq2) - alpha * n_lp)

                q1, q2 = twin_q(o_t, a_t)
                q_loss = F.mse_loss(q1, y) + F.mse_loss(q2, y)
                opt_q.zero_grad()
                q_loss.backward()
                nn.utils.clip_grad_norm_(twin_q.parameters(), 1.0)
                opt_q.step()

                mean = actor(o_t)
                std = torch.exp(torch.clamp(actor.log_std, -2.2, 0.5))
                pi_act = torch.clamp(mean + std * torch.randn_like(mean), -1.0, 1.0)
                pi_lp, _ = actor.evaluate_actions(o_t, pi_act)
                q1_pi, q2_pi = twin_q(o_t, pi_act)
                a_loss = (alpha * pi_lp - torch.minimum(q1_pi, q2_pi)).mean()
                opt_a.zero_grad()
                a_loss.backward()
                nn.utils.clip_grad_norm_(actor.parameters(), 0.5)
                opt_a.step()

                alpha_loss = -(log_alpha * (pi_lp.detach() + target_entropy)).mean()
                opt_alpha.zero_grad()
                alpha_loss.backward()
                opt_alpha.step()

                with torch.no_grad():
                    for p, tp in zip(twin_q.parameters(), target_q.parameters()):
                        tp.data.mul_(0.995).add_(p.data, alpha=0.005)

        if (rd + 1) % 6 == 0:
            tmp_eval = CKPT_DIR / "_tmp_sac_eval.npz"
            _export_to_mlp_npz(actor, obs_rms, tmp_eval, {"algo": "sac", "airframe_preset": "jang_2012"}, critic_dummy)
            cm = eval_1v1_parallel(ex, tmp_eval)
            sc = (cm["wins"], cm["avg_wez_s"], cm["avg_j_lambda"])
            print(
                f"  [1v1 SAC GPU] round={rd+1:2d}/{total_rounds} steps={total_env_steps} "
                f"wins={cm['wins']}/7 wez={cm['avg_wez_s']:.2f}s J={cm['avg_j_lambda']:.1f}",
                flush=True,
            )
            if cm["stalls"] == 0 and cm["nans"] == 0 and cm["min_alt_m"] > 304.8 and sc > best_score:
                best_score = sc
                shutil.copy2(tmp_eval, best_cand_path)
            tmp_eval.unlink(missing_ok=True)

    elapsed_s = time.perf_counter() - t0
    updated = False
    cand_metrics = base_metrics
    if best_cand_path.exists():
        cand_metrics = eval_1v1_parallel(ex, best_cand_path)
        if _is_1v1_improved(cand_metrics, base_metrics) and _check_1v1_regression_gate(best_cand_path, require_evasive_kill=False):
            pol, rms, _ = MlpActorCritic.load_npz(best_cand_path)
            pol.save_npz(
                SAC_CKPT,
                obs_rms=rms,
                metadata={
                    "algo": "sac",
                    "trainer": "pytorch_cuda_rtx4070",
                    "airframe_preset": "jang_2012",
                    "wez_preset": "jang_2012",
                    "total_env_steps": total_env_steps,
                    "elapsed_s": round(elapsed_s, 2),
                    "seed": seed,
                },
            )
            shutil.copy2(SAC_CKPT, WEIGHTS_DIR / SAC_CKPT.name)
            updated = True
        best_cand_path.unlink(missing_ok=True)

    print(f"[1v1 SAC GPU DONE] steps={total_env_steps}, elapsed={elapsed_s:.1f}s, updated={updated}, cand={cand_metrics}", flush=True)
    return {
        "algo": "sac",
        "total_env_steps": total_env_steps,
        "elapsed_s": round(elapsed_s, 2),
        "baseline": base_metrics,
        "candidate": cand_metrics,
        "updated": updated,
    }


# ---------------------------------------------------------------------------
# ② / ③ 2:2 및 4:4 CTDE MAPPO GPU 학습
# ---------------------------------------------------------------------------
def train_mappo_gpu(
    ex: ProcessPoolExecutor,
    n_agents: int,
    device: torch.device,
    save_path: Path,
    *,
    init_from_ckpt: Path | None = None,
    stage1_iters: int = 12,
    stage2_iters: int = 8,
    episodes_per_iter: int = 6,
    hidden: int = 96,
    seed: int = 42,
    domain_rand: bool = False,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)

    actor = TorchActor(MULTI_OBS_DIM, ACT_DIM, hidden=hidden, init_log_std=-0.65).to(device)
    central_critic = TorchCritic(CENTRAL_STATE_DIM, hidden=128).to(device)
    obs_rms = RunningMeanStd((MULTI_OBS_DIM,))

    transferred = False
    if init_from_ckpt is not None and init_from_ckpt.exists():
        src_pol, src_rms, _ = MlpActorCritic.load_npz(init_from_ckpt)
        if src_pol.obs_dim == MULTI_OBS_DIM and src_pol.hidden == hidden:
            actor.load_numpy(src_pol.clone_weights())
            obs_rms = src_rms
            with torch.no_grad():
                actor.log_std.fill_(-0.75)
            transferred = True
            print(f"[MAPPO {n_agents}v{n_agents}] Transferred actor + obs_rms from {init_from_ckpt.name}", flush=True)

    opt_a = torch.optim.Adam(actor.parameters(), lr=3.5e-4 if not transferred else 2.5e-4)
    opt_c = torch.optim.Adam(central_critic.parameters(), lr=1.0e-3)

    selfplay_pool: list[dict[str, np.ndarray]] = []
    total_agent_steps = 0
    history_logs: list[dict[str, Any]] = []
    best_win_score = (-1.0, -1.0, -1.0)
    best_tmp = CKPT_DIR / f"_tmp_mappo_{n_agents}v{n_agents}_best.npz"
    dummy_local_critic = TorchCritic(MULTI_OBS_DIM, hidden=hidden)

    total_iters = stage1_iters + stage2_iters
    for it in range(total_iters):
        stage = "stage1_vs_rule" if it < stage1_iters else "stage2_selfplay"
        w_np = {**actor.export_numpy(), **dummy_local_critic.export_numpy()}
        tasks = []
        for ep in range(episodes_per_iter):
            use_ep_dr = domain_rand and (ep % 4 != 3)
            if stage == "stage1_vs_rule":
                opp_kind = "rule" if (domain_rand or ep < max(1, episodes_per_iter - 1)) else "random"
                setup = "wide_dr" if use_ep_dr else ("offensive", "offensive", "neutral", "neutral", "head_on", "offensive")[ep % 6]
                opp_w = None
            else:
                if ep % 2 == 0 and selfplay_pool:
                    opp_kind = "selfplay"
                    opp_w = selfplay_pool[int(rng.integers(0, len(selfplay_pool)))]
                    setup = "wide_dr" if use_ep_dr else ("neutral", "offensive", "head_on")[ep // 2 % 3]
                else:
                    opp_kind = "rule"
                    opp_w = None
                    setup = "wide_dr" if use_ep_dr else ("offensive", "neutral", "head_on")[ep // 2 % 3]
            tasks.append({
                "n_agents": n_agents,
                "seed": int(rng.integers(0, 1_000_000)),
                "setup": setup,
                "opp_kind": opp_kind,
                "max_time_s": (85.0 if use_ep_dr else 55.0) if domain_rand else (40.0 if n_agents == 2 else 32.0),
                "action_repeat": 5,
                "hidden": hidden,
                "domain_rand": use_ep_dr,
                "weights": w_np,
                "opp_weights": opp_w,
                "rms_mean": obs_rms.mean,
                "rms_var": obs_rms.var,
                "rms_count": obs_rms.count,
            })

        results = list(ex.map(worker_multi_episode, tasks))
        b_obs, b_cs, b_act, b_lp, b_adv, b_ret = [], [], [], [], [], []
        for r in results:
            total_agent_steps += int(r["env_steps"])
            for tr in r["trajs"]:
                obs_rms.update(tr["raw_obs"])
                with torch.no_grad():
                    vals = central_critic(torch.from_numpy(tr["cstate"]).to(device)).cpu().numpy()
                adv, ret = _compute_gae(tr["rew"], vals, tr["done"])
                b_obs.append(tr["obs"])
                b_cs.append(tr["cstate"])
                b_act.append(tr["act"])
                b_lp.append(tr["lp"])
                b_adv.append(adv)
                b_ret.append(ret)

        obs_t = torch.from_numpy(np.concatenate(b_obs)).to(device)
        cs_t = torch.from_numpy(np.concatenate(b_cs)).to(device)
        act_t = torch.from_numpy(np.concatenate(b_act)).to(device)
        old_lp_t = torch.from_numpy(np.concatenate(b_lp)).to(device)
        adv_t = torch.from_numpy(np.concatenate(b_adv)).to(device)
        ret_t = torch.from_numpy(np.concatenate(b_ret)).to(device)
        adv_t = (adv_t - adv_t.mean()) / (adv_t.std() + 1e-8)

        n = obs_t.shape[0]
        for _ in range(5):
            perm = torch.randperm(n, device=device)
            for s in range(0, n, 256):
                mb = perm[s : s + 256]
                if len(mb) < 16:
                    continue
                lp, ent = actor.evaluate_actions(obs_t[mb], act_t[mb])
                ratio = torch.exp(torch.clamp(lp - old_lp_t[mb], -10.0, 10.0))
                pi_loss = -torch.min(ratio * adv_t[mb], torch.clamp(ratio, 0.8, 1.2) * adv_t[mb]).mean() - 0.005 * ent
                opt_a.zero_grad()
                pi_loss.backward()
                nn.utils.clip_grad_norm_(actor.parameters(), 0.5)
                opt_a.step()

                vf_loss = 0.5 * F.mse_loss(central_critic(cs_t[mb]), ret_t[mb])
                opt_c.zero_grad()
                vf_loss.backward()
                nn.utils.clip_grad_norm_(central_critic.parameters(), 0.5)
                opt_c.step()

        history_logs.append({
            "iter": it + 1,
            "stage": stage,
            "win_rate": round(float(np.mean([r["win"] for r in results])), 3),
            "wez_s": round(float(np.mean([r["wez_s"] for r in results])), 2),
            "avg_j": round(float(np.mean([r["avg_j"] for r in results])), 2),
            "mac": int(sum(r["mac"] for r in results)),
            "stalls": int(sum(r["stalls"] for r in results)),
        })

        if (it + 1) % 4 == 0:
            selfplay_pool.append({**actor.export_numpy(), **dummy_local_critic.export_numpy()})
            if len(selfplay_pool) > 6:
                selfplay_pool.pop(0)

        if (it + 1) % 4 == 0 or it == total_iters - 1:
            tmp_eval = CKPT_DIR / f"_tmp_mappo_{n_agents}v{n_agents}_eval.npz"
            _export_to_mlp_npz(
                actor,
                obs_rms,
                tmp_eval,
                {"algo": "mappo_ctde", "formation": f"{n_agents}v{n_agents}", "airframe_preset": "jang_2012", "domain_rand": domain_rand},
            )
            ev = eval_multi_parallel(ex, n_agents, tmp_eval, teams=("mappo",), max_time_s=60.0)
            m = ev["teams"]["mappo"]
            if domain_rand and n_agents == 2:
                mc = _eval_2v2_noisy_mc_score(ex, tmp_eval)
                sc = (mc["win_rate"] - 0.5 * mc["mac_rate"], mc["avg_surv"], float(m["wins"]))
                print(
                    f"  [MAPPO 2v2 DR] iter={it+1:2d}/{total_iters} ({stage}) steps={total_agent_steps} "
                    f"mc_win={mc['win_rate']*100:.1f}% MAC={mc['mac_rate']*100:.1f}% surv={mc['avg_surv']*100:.1f}% "
                    f"std_wins={m['wins']}/6 std_MAC={m['mac_count']} stalls={m['blue_stalls']}",
                    flush=True,
                )
                ok = m["blue_stalls"] == 0 and m["nans"] == 0 and mc["nans"] == 0 and mc["stalls"] == 0
            else:
                sc = (float(m["wins"]), float(m["avg_wez_s"]), float(m["avg_j_lambda"]))
                print(
                    f"  [MAPPO {n_agents}v{n_agents}] iter={it+1:2d}/{total_iters} ({stage}) "
                    f"steps={total_agent_steps} eval_wins={m['wins']}/6 alive={m['avg_blue_alive']:.2f} "
                    f"wez={m['avg_wez_s']:.2f}s J={m['avg_j_lambda']:.1f} MAC={m['mac_count']} stalls={m['blue_stalls']}",
                    flush=True,
                )
                ok = m["blue_stalls"] == 0 and m["nans"] == 0
            if ok and sc >= best_win_score:
                best_win_score = sc
                shutil.copy2(tmp_eval, best_tmp)
            tmp_eval.unlink(missing_ok=True)

    elapsed_s = time.perf_counter() - t0
    meta = {
        "algo": "mappo_ctde",
        "formation": f"{n_agents}v{n_agents}",
        "trainer": "pytorch_cuda_rtx4070",
        "airframe_preset": "jang_2012",
        "wez_preset": "jang_2012",
        "transferred_from_2v2": transferred,
        "total_agent_steps": total_agent_steps,
        "elapsed_s": round(elapsed_s, 2),
        "seed": seed,
    }
    if best_tmp.exists():
        pol, rms, _ = MlpActorCritic.load_npz(best_tmp)
        pol.save_npz(save_path, obs_rms=rms, metadata=meta)
        best_tmp.unlink(missing_ok=True)
    else:
        _export_to_mlp_npz(actor, obs_rms, save_path, meta)

    shutil.copy2(save_path, WEIGHTS_DIR / save_path.name)
    final_eval = eval_multi_parallel(ex, n_agents, save_path, teams=("random", "mappo", "rule"), max_time_s=65.0)
    kb = save_path.stat().st_size / 1024.0
    print(
        f"[MAPPO {n_agents}v{n_agents} DONE] steps={total_agent_steps}, elapsed={elapsed_s:.1f}s, "
        f"ckpt={save_path.name} ({kb:.1f} KB), eval={final_eval['teams']}",
        flush=True,
    )
    return {
        "formation": f"{n_agents}v{n_agents}",
        "transferred_from_2v2": transferred,
        "total_agent_steps": total_agent_steps,
        "elapsed_s": round(elapsed_s, 2),
        "ckpt_kb": round(kb, 1),
        "eval": final_eval,
        "history": history_logs,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="RTX 4070 GPU WVR RL (1v1 + 2v2/4v4 CTDE MAPPO) 학습기")
    ap.add_argument(
        "--mode",
        choices=("1v1", "ppo", "trpo", "sac", "2v2", "4v4", "sac_multi", "wide_dr_all", "all"),
        default="all",
    )
    ap.add_argument("--workers", type=int, default=min(12, os.cpu_count() or 4))
    ap.add_argument("--wide-dr", action="store_true", help="광역 초기 조건(1~10 km, 160~320 m/s, 롤/피치 ±30°) + 관측 잡음 DR 활성화")
    ap.add_argument("--iters", type=int, default=20, help="학습 이터레이션 수 (wide_dr_all / ppo / trpo)")
    args = ap.parse_args()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
    use_dr = bool(args.wide_dr or args.mode == "wide_dr_all")
    print(f"=== GPU RL Trainer | device={device} ({gpu_name}) | workers={args.workers} | wide_dr={use_dr} ===", flush=True)

    summary: dict[str, Any] = {
        "device": str(device),
        "gpu_name": gpu_name,
        "torch_version": torch.__version__,
        "cuda_available": bool(torch.cuda.is_available()),
        "wide_dr": use_dr,
    }
    if RESULTS_JSON.exists():
        try:
            prev = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
            summary.update({k: v for k, v in prev.items() if k not in summary})
        except Exception:
            pass

    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        if args.mode in ("ppo", "wide_dr_all"):
            summary["1v1_ppo_dr"] = train_1v1_ppo_gpu(
                ex, device, total_iters=args.iters, episodes_per_iter=8, seed=2026, domain_rand=use_dr
            )
        if args.mode in ("trpo", "wide_dr_all"):
            summary["1v1_trpo_dr"] = train_1v1_trpo_gpu(
                ex, device, total_iters=args.iters, episodes_per_iter=8, seed=2028, domain_rand=use_dr
            )
        if args.mode in ("1v1", "all"):
            summary["1v1_ppo"] = train_1v1_ppo_gpu(ex, device, domain_rand=use_dr)
            summary["1v1_sac"] = train_1v1_sac_gpu(ex, device)
        elif args.mode in ("sac", "sac_multi"):
            summary["1v1_sac"] = train_1v1_sac_gpu(ex, device, total_rounds=12)

        if args.mode in ("2v2", "sac_multi", "wide_dr_all", "all"):
            summary["mappo_2v2_dr" if use_dr else "mappo_2v2"] = train_mappo_gpu(
                ex,
                2,
                device,
                MAPPO_2V2_CKPT,
                init_from_ckpt=MAPPO_2V2_CKPT if use_dr else None,
                stage1_iters=max(8, args.iters // 2 + 2) if use_dr else 12,
                stage2_iters=max(6, args.iters // 2 - 2) if use_dr else 8,
                episodes_per_iter=8 if use_dr else 6,
                seed=142 if use_dr else 42,
                domain_rand=use_dr,
            )

        if args.mode in ("4v4", "sac_multi", "all"):
            summary["mappo_4v4"] = train_mappo_gpu(
                ex, 4, device, MAPPO_4V4_CKPT,
                init_from_ckpt=MAPPO_2V2_CKPT, stage1_iters=8, stage2_iters=6, episodes_per_iter=6, seed=84
            )

    RESULTS_JSON.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved results -> {RESULTS_JSON}", flush=True)


if __name__ == "__main__":
    main()

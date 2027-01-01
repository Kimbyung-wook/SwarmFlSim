"""2:2 이기종(f16 + fa18 vs f15 + red_degraded) HAPPO + PSRO 리그 파일럿 (RTX 4070 CUDA).

공개(Distribution A) 근거 문헌:
1. Kuba, J. G., Chen, R., Wen, M., Wen, Y., Sun, F., Wang, J., & Yang, Y. (2022).
   "Trust Region Policy Optimisation in Multi-Agent Reinforcement Learning (HATRPO & HAPPO)."
   ICLR 2022 / arXiv:2109.11251 (다중 에이전트 이득 분해 + 비공유 순차 업데이트 M^{i_{1:m}}).
2. Lanctot, M., Zambaldi, V., Gruslys, A., Lazaridou, A., Tuyls, K., Perolat, J.,
   Silver, D., & Graepel, T. (2017). "A Unified Game-Theoretic Approach to Multiagent
   Reinforcement Learning (PSRO)." NeurIPS 2017 / arXiv:1711.00832.
3. Zhong, Y., Kuba, J. G., Feng, X., Hu, S., Ji, J., & Yang, Y. (2024).
   "Heterogeneous-Agent Reinforcement Learning (HARL)." JMLR / arXiv:2304.09870.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn

from .dof5_f16 import ALT, ALPHA, PA, QW, QZ, STATE_SIZE, VA, X_E, X_N
from .f16_params import F16Params
from .gun_wez import GunWezConfig
from .vec_dof5_gpu import (
    DEG2RAD,
    TorchDof5Dynamics,
    compute_wvr_geometry_t,
    decode_tactical_action_t,
    euler_to_quat_t,
    extract_bfm_obs_t,
    gnc_accel_to_u_t,
)

HETERO_OBS_DIM = 24  # 18D (최근접 적) + 6D (아군 편대기 상대 기하/생존)
CENTRAL_STATE_DIM = HETERO_OBS_DIM * 2 + 4  # 52D
ACT_DIM = 4


class AgentActor(nn.Module):
    """에이전트별 비공유 Gaussian Tanh Actor (이기종 f16 / fa18 개별 정책)."""

    def __init__(self, obs_dim: int = HETERO_OBS_DIM, act_dim: int = ACT_DIM, hidden: int = 96) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(obs_dim, hidden),
            nn.LayerNorm(hidden),
            nn.Tanh(),
            nn.Linear(hidden, hidden),
            nn.LayerNorm(hidden),
            nn.Tanh(),
            nn.Linear(hidden, act_dim),
        )
        self.log_std = nn.Parameter(torch.full((act_dim,), -0.5))

    def forward(self, obs: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        mu = torch.tanh(self.net(obs))
        std = torch.exp(self.log_std.clamp(-3.0, 0.5))
        return mu, std

    def sample_and_logprob(self, obs: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        mu, std = self.forward(obs)
        a = (mu + std * torch.randn_like(mu)).clamp(-1.0, 1.0)
        lp = -0.5 * (((a - mu) / std.clamp(min=1e-6)) ** 2 + 2.0 * torch.log(std.clamp(min=1e-6)) + math.log(2.0 * math.pi))
        return a, lp.sum(dim=-1)

    def logprob(self, obs: torch.Tensor, act: torch.Tensor) -> torch.Tensor:
        mu, std = self.forward(obs)
        lp = -0.5 * (((act - mu) / std.clamp(min=1e-6)) ** 2 + 2.0 * torch.log(std.clamp(min=1e-6)) + math.log(2.0 * math.pi))
        return lp.sum(dim=-1)


class CentralCritic(nn.Module):
    """CTDE 중앙 가치함수 V(s_central)."""

    def __init__(self, state_dim: int = CENTRAL_STATE_DIM, hidden: int = 128) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(state_dim, hidden),
            nn.LayerNorm(hidden),
            nn.Tanh(),
            nn.Linear(hidden, hidden),
            nn.LayerNorm(hidden),
            nn.Tanh(),
            nn.Linear(hidden, 1),
        )

    def forward(self, s: torch.Tensor) -> torch.Tensor:
        return self.net(s).squeeze(-1)


def compute_happo_factor(
    old_factor: torch.Tensor,
    new_logp: torch.Tensor,
    old_logp: torch.Tensor,
    clip_ratio: float = 0.2,
) -> torch.Tensor:
    """HAPPO 순차 누적 중요도 비율 M^{i_{1:m+1}} = M^{i_{1:m}} * clip(pi_new / pi_old).

    Kuba et al. (ICLR 2022, arXiv:2109.11251) Algorithm 1.
    """
    ratio = torch.exp((new_logp - old_logp).clamp(-5.0, 5.0))
    return old_factor * ratio.clamp(1.0 - clip_ratio, 1.0 + clip_ratio)


class PsroLeague:
    """PSRO / PFSP 경험적 메타전략 상대 풀 (Lanctot et al., NeurIPS 2017, arXiv:1711.00832)."""

    def __init__(self, temperature: float = 2.5, max_pool: int = 6) -> None:
        self.temperature = float(temperature)
        self.max_pool = int(max_pool)
        # 엔트리: {"name": str, "kind": "rule"|"banzai"|"snapshot", "state": tuple|None, "wins": float, "games": float}
        self.pool: list[dict[str, Any]] = [
            {"name": "rule_pursuit", "kind": "rule", "state": None, "wins": 1.0, "games": 2.0},
            {"name": "aggressive_banzai", "kind": "banzai", "state": None, "wins": 1.0, "games": 2.0},
        ]

    def add_snapshot(self, name: str, actors: list[AgentActor]) -> None:
        snap = tuple(copy.deepcopy(a.state_dict()) for a in actors)
        entry = {"name": name, "kind": "snapshot", "state": snap, "wins": 1.0, "games": 2.0}
        if len(self.pool) >= self.max_pool:
            # 고정 규칙 2종은 보존하고 가장 오래된 스냅샷 교체
            self.pool.pop(2)
        self.pool.append(entry)

    def record_outcome(self, idx: int, blue_win_rate: float, weight: float = 1.0) -> None:
        self.pool[idx]["wins"] += float(blue_win_rate) * weight
        self.pool[idx]["games"] += weight

    def meta_strategy_probs(self) -> np.ndarray:
        """PFSP/PSRO 메타전략 분포: 아군 승률이 낮은(어려운) 상대에 더 높은 확률 배정."""
        win_rates = np.array([e["wins"] / max(e["games"], 1e-6) for e in self.pool], dtype=np.float64)
        difficulty = 1.0 - np.clip(win_rates, 0.0, 1.0)
        logits = self.temperature * difficulty
        logits -= np.max(logits)
        probs = np.exp(logits)
        return probs / np.sum(probs)

    def sample_opponent_index(self, rng: np.random.Generator) -> int:
        probs = self.meta_strategy_probs()
        return int(rng.choice(len(self.pool), p=probs))


class VecHetero2v2EnvGpu:
    """2:2 이기종 GPU 벡터 WVR 환경 (Blue: f16 + fa18 vs Red: f15 + red_degraded)."""

    def __init__(
        self,
        num_envs: int = 128,
        action_repeat: int = 5,
        max_time_s: float = 75.0,
        wide_dr: bool = True,
        device: torch.device | str = "cuda",
        seed: int = 20261231,
    ) -> None:
        self.num_envs = int(num_envs)
        self.device = torch.device(device if (str(device) == "cpu" or torch.cuda.is_available()) else "cpu")
        self.dt = 0.02
        self.action_repeat = max(1, int(action_repeat))
        self.max_steps = int(round(max_time_s / (self.dt * self.action_repeat)))
        self.wide_dr = bool(wide_dr)
        self.wez_cfg = GunWezConfig.jang_2012()

        self.blue_dyns = [
            TorchDof5Dynamics(F16Params.jang_2012(), device=self.device),
            TorchDof5Dynamics(F16Params.fa18_radius(), device=self.device),
        ]
        self.red_dyns = [
            TorchDof5Dynamics(F16Params.f15_energy(), device=self.device),
            TorchDof5Dynamics(F16Params.red_degraded(), device=self.device),
        ]

        self.gen = torch.Generator(device=self.device)
        self.gen.manual_seed(seed)

        self.bx = [torch.zeros((self.num_envs, STATE_SIZE), device=self.device) for _ in range(2)]
        self.rx = [torch.zeros((self.num_envs, STATE_SIZE), device=self.device) for _ in range(2)]
        self.bh = torch.ones((self.num_envs, 2), device=self.device)
        self.rh = torch.ones((self.num_envs, 2), device=self.device)
        self.ba = torch.full((self.num_envs, 2), float(self.wez_cfg.ammo_capacity), device=self.device)
        self.ra = torch.full((self.num_envs, 2), float(self.wez_cfg.ammo_capacity), device=self.device)
        self.b_alive = torch.ones((self.num_envs, 2), dtype=torch.bool, device=self.device)
        self.r_alive = torch.ones((self.num_envs, 2), dtype=torch.bool, device=self.device)
        self.step_count = torch.zeros(self.num_envs, dtype=torch.int64, device=self.device)
        self.mac_happened = torch.zeros(self.num_envs, dtype=torch.bool, device=self.device)

    def _ru(self, n: int, lo: float, hi: float) -> torch.Tensor:
        return lo + (hi - lo) * torch.rand(n, device=self.device, generator=self.gen)

    def _reset_indices(self, idx: torch.Tensor) -> None:
        n = int(idx.numel())
        if n == 0:
            return
        dist = self._ru(n, 1500.0, 9000.0) if self.wide_dr else self._ru(n, 1800.0, 3500.0)
        brg = self._ru(n, 0.0, 2.0 * math.pi)
        b_alt = self._ru(n, 1800.0, 6200.0) if self.wide_dr else self._ru(n, 2800.0, 3400.0)
        r_alt = self._ru(n, 1800.0, 6200.0) if self.wide_dr else self._ru(n, 2800.0, 3400.0)
        b_va = self._ru(n, 170.0, 310.0) if self.wide_dr else self._ru(n, 205.0, 245.0)
        r_va = self._ru(n, 170.0, 310.0) if self.wide_dr else self._ru(n, 205.0, 245.0)
        b_chi = self._ru(n, 0.0, 2.0 * math.pi)
        r_chi = self._ru(n, 0.0, 2.0 * math.pi)
        att = (25.0 if self.wide_dr else 5.0) * DEG2RAD

        offsets = [(0.0, -350.0, 0.0), (-150.0, 350.0, 150.0)]
        for i, (dn, de, da) in enumerate(offsets):
            s = torch.zeros((n, STATE_SIZE), device=self.device)
            s[:, X_N] = dn
            s[:, X_E] = de
            s[:, ALT] = (b_alt + da).clamp(1200.0, 7000.0)
            s[:, VA] = b_va
            s[:, QW : QZ + 1] = euler_to_quat_t(b_chi, self._ru(n, -att, att), self._ru(n, -att, att))
            s[:, ALPHA] = 0.04
            s[:, PA] = 45.0
            self.bx[i][idx] = s

            rs = torch.zeros((n, STATE_SIZE), device=self.device)
            rs[:, X_N] = dist * torch.cos(brg) + dn
            rs[:, X_E] = dist * torch.sin(brg) + de
            rs[:, ALT] = (r_alt + da).clamp(1200.0, 7000.0)
            rs[:, VA] = r_va
            rs[:, QW : QZ + 1] = euler_to_quat_t(r_chi, self._ru(n, -att, att), self._ru(n, -att, att))
            rs[:, ALPHA] = 0.04
            rs[:, PA] = 45.0
            self.rx[i][idx] = rs

        self.bh[idx] = 1.0
        self.rh[idx] = 1.0
        self.ba[idx] = float(self.wez_cfg.ammo_capacity)
        self.ra[idx] = float(self.wez_cfg.ammo_capacity)
        self.b_alive[idx] = True
        self.r_alive[idx] = True
        self.step_count[idx] = 0
        self.mac_happened[idx] = False

    def _get_obs_and_state(self) -> tuple[list[torch.Tensor], torch.Tensor]:
        b_obs_d = [self.blue_dyns[i].observables_batch(self.bx[i]) for i in range(2)]
        r_obs_d = [self.red_dyns[j].observables_batch(self.rx[j]) for j in range(2)]

        agent_obs: list[torch.Tensor] = []
        for i in range(2):
            ally = 1 - i
            d0 = torch.linalg.norm(r_obs_d[0]["pos_ned"] - b_obs_d[i]["pos_ned"], dim=-1) + torch.where(self.r_alive[:, 0], 0.0, 1e6)
            d1 = torch.linalg.norm(r_obs_d[1]["pos_ned"] - b_obs_d[i]["pos_ned"], dim=-1) + torch.where(self.r_alive[:, 1], 0.0, 1e6)
            pick0 = d0 <= d1
            tx = torch.where(pick0.unsqueeze(-1), self.rx[0], self.rx[1])
            t_obs = {k: torch.where(pick0.unsqueeze(-1) if r_obs_d[0][k].ndim == 2 else pick0, r_obs_d[0][k], r_obs_d[1][k]) for k in r_obs_d[0]}
            th = torch.where(pick0, self.rh[:, 0], self.rh[:, 1])

            base18 = extract_bfm_obs_t(self.bx[i], tx, b_obs_d[i], t_obs, self.bh[:, i], th, self.ba[:, i])
            rel_ally = b_obs_d[ally]["pos_ned"] - b_obs_d[i]["pos_ned"]
            ally_rng = torch.linalg.norm(rel_ally, dim=-1).clamp(min=1e-6)
            ally_feat = torch.stack(
                (
                    rel_ally[:, 0] / 3000.0,
                    rel_ally[:, 1] / 3000.0,
                    rel_ally[:, 2] / 2000.0,
                    ally_rng / 3000.0,
                    self.b_alive[:, ally].to(torch.float32),
                    torch.full((self.num_envs,), float(i), device=self.device),  # 기종 역할 ID (0=f16, 1=fa18)
                ),
                dim=-1,
            )
            agent_obs.append(torch.cat((base18, ally_feat), dim=-1))

        extra = torch.stack(
            (
                self.b_alive[:, 0].to(torch.float32),
                self.b_alive[:, 1].to(torch.float32),
                self.r_alive[:, 0].to(torch.float32),
                self.r_alive[:, 1].to(torch.float32),
            ),
            dim=-1,
        )
        central = torch.cat((agent_obs[0], agent_obs[1], extra), dim=-1)
        return agent_obs, central

    def reset(self) -> tuple[list[torch.Tensor], torch.Tensor]:
        self._reset_indices(torch.arange(self.num_envs, device=self.device))
        return self._get_obs_and_state()

    @torch.no_grad()
    def step(
        self,
        blue_actions: list[torch.Tensor],
        red_mode: str = "rule",
        red_actors: list[AgentActor] | None = None,
    ) -> tuple[list[torch.Tensor], torch.Tensor, torch.Tensor, torch.Tensor, dict[str, Any]]:
        rew = torch.zeros(self.num_envs, device=self.device)
        r_min, r_max = self.wez_cfg.r_min_m, self.wez_cfg.r_max_m
        cone_rad = self.wez_cfg.cone_half_angle_deg * DEG2RAD
        dmg_rate = self.wez_cfg.max_damage_rate_per_s

        # Red 행동 결정
        red_actions: list[torch.Tensor] = []
        if red_mode == "snapshot" and red_actors is not None:
            # Red 관점에서 간단 대칭 관측으로 추론
            b_obs_d = [self.blue_dyns[i].observables_batch(self.bx[i]) for i in range(2)]
            r_obs_d = [self.red_dyns[j].observables_batch(self.rx[j]) for j in range(2)]
            for j in range(2):
                ally = 1 - j
                base18 = extract_bfm_obs_t(self.rx[j], self.bx[j], r_obs_d[j], b_obs_d[j], self.rh[:, j], self.bh[:, j], self.ra[:, j])
                rel_a = r_obs_d[ally]["pos_ned"] - r_obs_d[j]["pos_ned"]
                a_feat = torch.stack(
                    (rel_a[:, 0] / 3000.0, rel_a[:, 1] / 3000.0, rel_a[:, 2] / 2000.0,
                     torch.linalg.norm(rel_a, dim=-1) / 3000.0, self.r_alive[:, ally].to(torch.float32),
                     torch.full((self.num_envs,), float(j), device=self.device)),
                    dim=-1,
                )
                mu, _ = red_actors[j](torch.cat((base18, a_feat), dim=-1))
                red_actions.append(mu)
        else:
            for _ in range(2):
                ra = torch.zeros((self.num_envs, 4), device=self.device)
                ra[:, 2] = 0.85 if red_mode == "banzai" else 0.65
                ra[:, 3] = 0.7 if red_mode == "banzai" else 0.4
                red_actions.append(ra)

        for _ in range(self.action_repeat):
            b_obs_d = [self.blue_dyns[i].observables_batch(self.bx[i]) for i in range(2)]
            r_obs_d = [self.red_dyns[j].observables_batch(self.rx[j]) for j in range(2)]

            for i in range(2):
                d0 = torch.linalg.norm(r_obs_d[0]["pos_ned"] - b_obs_d[i]["pos_ned"], dim=-1) + torch.where(self.r_alive[:, 0], 0.0, 1e6)
                d1 = torch.linalg.norm(r_obs_d[1]["pos_ned"] - b_obs_d[i]["pos_ned"], dim=-1) + torch.where(self.r_alive[:, 1], 0.0, 1e6)
                pick0 = d0 <= d1
                tx = torch.where(pick0.unsqueeze(-1), self.rx[0], self.rx[1])
                t_obs = {k: torch.where(pick0.unsqueeze(-1) if r_obs_d[0][k].ndim == 2 else pick0, r_obs_d[0][k], r_obs_d[1][k]) for k in r_obs_d[0]}
                acc, vc, fire = decode_tactical_action_t(self.blue_dyns[i], self.bx[i], tx, b_obs_d[i], t_obs, blue_actions[i])
                # 아군 근접 분리 반발(MAC < 180 m 방지 보조)
                ally = 1 - i
                rel_a = b_obs_d[i]["pos_ned"] - b_obs_d[ally]["pos_ned"]
                da = torch.linalg.norm(rel_a, dim=-1).clamp(min=1.0)
                sep_mask = self.b_alive[:, i] & self.b_alive[:, ally] & (da < 180.0)
                acc = torch.where(sep_mask.unsqueeze(-1), acc + (rel_a / da.unsqueeze(-1)) * (45.0 * (180.0 - da).clamp(min=0.0) / 180.0).unsqueeze(-1), acc)
                u = gnc_accel_to_u_t(self.blue_dyns[i], self.bx[i], acc, vc, rta_enabled=True)
                nx = self.blue_dyns[i].step_rk4(self.bx[i], u, self.dt)
                self.bx[i] = torch.where(self.b_alive[:, i].unsqueeze(-1), nx, self.bx[i])

                geom = compute_wvr_geometry_t(
                    b_obs_d[i]["pos_ned"], b_obs_d[i]["vel_ned"], b_obs_d[i]["nose_ned"],
                    t_obs["pos_ned"], t_obs["vel_ned"], t_obs["nose_ned"],
                )
                in_wez = self.b_alive[:, i] & (geom["range_m"] >= r_min) & (geom["range_m"] <= r_max) & (geom["ata_rad"] <= cone_rad) & (self.ba[:, i] > 0.0)
                dmg = torch.where(in_wez & fire, dmg_rate * ((r_max - geom["range_m"]) / (r_max - r_min)).clamp(0.0, 1.0) * self.dt, 0.0)
                self.rh[:, 0] = (self.rh[:, 0] - torch.where(pick0, dmg, 0.0)).clamp(min=0.0)
                self.rh[:, 1] = (self.rh[:, 1] - torch.where(~pick0, dmg, 0.0)).clamp(min=0.0)
                rew += 12.0 * dmg + torch.where(in_wez, 0.15, 0.0) + 0.008 * (1.0 - geom["ata_rad"] / math.pi)

            for j in range(2):
                d0 = torch.linalg.norm(b_obs_d[0]["pos_ned"] - r_obs_d[j]["pos_ned"], dim=-1) + torch.where(self.b_alive[:, 0], 0.0, 1e6)
                d1 = torch.linalg.norm(b_obs_d[1]["pos_ned"] - r_obs_d[j]["pos_ned"], dim=-1) + torch.where(self.b_alive[:, 1], 0.0, 1e6)
                pick0 = d0 <= d1
                tx = torch.where(pick0.unsqueeze(-1), self.bx[0], self.bx[1])
                t_obs = {k: torch.where(pick0.unsqueeze(-1) if b_obs_d[0][k].ndim == 2 else pick0, b_obs_d[0][k], b_obs_d[1][k]) for k in b_obs_d[0]}
                acc, vc, fire = decode_tactical_action_t(self.red_dyns[j], self.rx[j], tx, r_obs_d[j], t_obs, red_actions[j])
                u = gnc_accel_to_u_t(self.red_dyns[j], self.rx[j], acc, vc, rta_enabled=True)
                nx = self.red_dyns[j].step_rk4(self.rx[j], u, self.dt)
                self.rx[j] = torch.where(self.r_alive[:, j].unsqueeze(-1), nx, self.rx[j])

                geom = compute_wvr_geometry_t(
                    r_obs_d[j]["pos_ned"], r_obs_d[j]["vel_ned"], r_obs_d[j]["nose_ned"],
                    t_obs["pos_ned"], t_obs["vel_ned"], t_obs["nose_ned"],
                )
                in_wez = self.r_alive[:, j] & (geom["range_m"] >= r_min) & (geom["range_m"] <= r_max) & (geom["ata_rad"] <= cone_rad)
                dmg = torch.where(in_wez & fire, dmg_rate * ((r_max - geom["range_m"]) / (r_max - r_min)).clamp(0.0, 1.0) * self.dt, 0.0)
                self.bh[:, 0] = (self.bh[:, 0] - torch.where(pick0, dmg, 0.0)).clamp(min=0.0)
                self.bh[:, 1] = (self.bh[:, 1] - torch.where(~pick0, dmg, 0.0)).clamp(min=0.0)
                rew -= 12.0 * dmg

            # MAC(<30 m) & 실속/Hard Deck 생존 갱신
            p_b0 = torch.stack((self.bx[0][:, X_N], self.bx[0][:, X_E], -self.bx[0][:, ALT]), dim=-1)
            p_b1 = torch.stack((self.bx[1][:, X_N], self.bx[1][:, X_E], -self.bx[1][:, ALT]), dim=-1)
            ally_mac = self.b_alive[:, 0] & self.b_alive[:, 1] & (torch.linalg.norm(p_b0 - p_b1, dim=-1) < 30.0)
            self.mac_happened = self.mac_happened | ally_mac
            rew -= torch.where(ally_mac, 40.0, 0.0)
            self.b_alive[:, 0] &= (~ally_mac) & (self.bh[:, 0] > 0.0) & (self.bx[0][:, ALT] >= 304.8) & (self.bx[0][:, VA] >= 50.0)
            self.b_alive[:, 1] &= (~ally_mac) & (self.bh[:, 1] > 0.0) & (self.bx[1][:, ALT] >= 304.8) & (self.bx[1][:, VA] >= 50.0)
            self.r_alive[:, 0] &= (self.rh[:, 0] > 0.0) & (self.rx[0][:, ALT] >= 304.8) & (self.rx[0][:, VA] >= 50.0)
            self.r_alive[:, 1] &= (self.rh[:, 1] > 0.0) & (self.rx[1][:, ALT] >= 304.8) & (self.rx[1][:, VA] >= 50.0)

        self.step_count += 1
        b_cnt = self.b_alive.sum(dim=-1)
        r_cnt = self.r_alive.sum(dim=-1)
        done = (b_cnt == 0) | (r_cnt == 0) | (self.step_count >= self.max_steps)
        won = done & (r_cnt == 0) & (b_cnt > 0)
        lost = done & (b_cnt == 0) & (r_cnt > 0)
        rew += torch.where(won, 30.0, 0.0) - torch.where(lost, 25.0, 0.0)

        info = {
            "done": done,
            "won": won,
            "lost": lost,
            "blue_surv_frac": b_cnt.to(torch.float32) / 2.0,
            "mac": self.mac_happened.clone(),
            "nan_any": any(torch.isnan(t).any() for t in self.bx + self.rx),
        }
        done_idx = torch.nonzero(done, as_tuple=False).squeeze(-1)
        if done_idx.numel() > 0:
            self._reset_indices(done_idx)

        n_obs, n_state = self._get_obs_and_state()
        return n_obs, n_state, rew, done.to(torch.float32), info


def save_happo_npz(path: str | Path, actors: list[AgentActor], meta: dict[str, Any]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    arrays: dict[str, Any] = {
        "arch": np.array("happo_hetero_2v2"),
        "obs_dim": np.array(HETERO_OBS_DIM, dtype=np.int32),
        "act_dim": np.array(ACT_DIM, dtype=np.int32),
        "meta_json": np.array(json.dumps(meta, ensure_ascii=False)),
    }
    for i, a in enumerate(actors):
        for name, param in a.named_parameters():
            arrays[f"agent{i}_{name.replace('.', '_')}"] = param.detach().cpu().numpy().astype(np.float32)
    np.savez_compressed(p, **arrays)


def train_happo_psro(
    num_envs: int = 128,
    rounds: int = 12,
    rollout_len: int = 48,
    ppo_epochs: int = 4,
    eval_episodes: int = 200,
    seed: int = 20261231,
    out_ckpt: Path | None = None,
) -> dict[str, Any]:
    """2:2 이기종(f16+fa18 vs f15+red_degraded) HAPPO + PSRO 리그 학습 및 광역 DR 평가."""
    use_cuda = torch.cuda.is_available()
    device = torch.device("cuda" if use_cuda else "cpu")
    if use_cuda:
        torch.cuda.set_per_process_memory_fraction(0.45)

    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)

    env = VecHetero2v2EnvGpu(num_envs=num_envs, wide_dr=True, device=device, seed=seed)
    actors = [AgentActor(HETERO_OBS_DIM, ACT_DIM, hidden=96).to(device) for _ in range(2)]
    critic = CentralCritic(CENTRAL_STATE_DIM, hidden=128).to(device)
    actor_opts = [torch.optim.Adam(a.parameters(), lr=3e-4) for a in actors]
    critic_opt = torch.optim.Adam(critic.parameters(), lr=5e-4)
    league = PsroLeague(temperature=2.5, max_pool=6)

    gamma, lam, clip_eps = 0.99, 0.95, 0.2
    obs_list, state = env.reset()
    t0 = time.perf_counter()

    for rnd in range(rounds):
        opp_idx = league.sample_opponent_index(rng)
        opp_entry = league.pool[opp_idx]
        opp_actors: list[AgentActor] | None = None
        if opp_entry["kind"] == "snapshot":
            opp_actors = [AgentActor(HETERO_OBS_DIM, ACT_DIM, hidden=96).to(device) for _ in range(2)]
            for oa, sd in zip(opp_actors, opp_entry["state"]):
                oa.load_state_dict(sd)

        buf_obs: list[list[torch.Tensor]] = [[], []]
        buf_act: list[list[torch.Tensor]] = [[], []]
        buf_logp: list[list[torch.Tensor]] = [[], []]
        buf_state: list[torch.Tensor] = []
        buf_rew: list[torch.Tensor] = []
        buf_done: list[torch.Tensor] = []
        buf_val: list[torch.Tensor] = []

        rnd_wins = 0
        rnd_dones = 0
        for _ in range(rollout_len):
            with torch.no_grad():
                acts = []
                lps = []
                for i in range(2):
                    a, lp = actors[i].sample_and_logprob(obs_list[i])
                    acts.append(a)
                    lps.append(lp)
                    buf_obs[i].append(obs_list[i])
                    buf_act[i].append(a)
                    buf_logp[i].append(lp)
                buf_state.append(state)
                buf_val.append(critic(state))
                n_obs, n_state, r, d, info = env.step(acts, red_mode=opp_entry["kind"], red_actors=opp_actors)
                buf_rew.append(r)
                buf_done.append(d)
                obs_list, state = n_obs, n_state
                rnd_wins += int(info["won"].sum().item())
                rnd_dones += int(info["done"].sum().item())

        if rnd_dones > 0:
            league.record_outcome(opp_idx, rnd_wins / rnd_dones, weight=1.0)

        with torch.no_grad():
            last_val = critic(state)
            rews = torch.stack(buf_rew)  # [T, B]
            dones = torch.stack(buf_done)
            vals = torch.stack(buf_val)
            adv = torch.zeros_like(rews)
            gae = torch.zeros(num_envs, device=device)
            for t in reversed(range(rollout_len)):
                nv = last_val if t == rollout_len - 1 else vals[t + 1]
                delta = rews[t] + gamma * nv * (1.0 - dones[t]) - vals[t]
                gae = delta + gamma * lam * (1.0 - dones[t]) * gae
                adv[t] = gae
            returns = adv + vals
            adv_flat = adv.reshape(-1)
            adv_flat = (adv_flat - adv_flat.mean()) / (adv_flat.std() + 1e-8)
            ret_flat = returns.reshape(-1)
            state_flat = torch.stack(buf_state).reshape(-1, CENTRAL_STATE_DIM)

        # HAPPO 비공유 순차 업데이트: 무작위 에이전트 순열
        perm = rng.permutation(2).tolist()
        factor = torch.ones_like(adv_flat)
        for ag_i in perm:
            o_f = torch.stack(buf_obs[ag_i]).reshape(-1, HETERO_OBS_DIM)
            a_f = torch.stack(buf_act[ag_i]).reshape(-1, ACT_DIM)
            olp_f = torch.stack(buf_logp[ag_i]).reshape(-1)
            m_adv = (factor * adv_flat).detach()

            for _ in range(ppo_epochs):
                nlp = actors[ag_i].logprob(o_f, a_f)
                ratio = torch.exp((nlp - olp_f).clamp(-5.0, 5.0))
                surr1 = ratio * m_adv
                surr2 = ratio.clamp(1.0 - clip_eps, 1.0 + clip_eps) * m_adv
                a_loss = -torch.minimum(surr1, surr2).mean()
                actor_opts[ag_i].zero_grad(set_to_none=True)
                a_loss.backward()
                torch.nn.utils.clip_grad_norm_(actors[ag_i].parameters(), 1.0)
                actor_opts[ag_i].step()

            with torch.no_grad():
                updated_lp = actors[ag_i].logprob(o_f, a_f)
                factor = compute_happo_factor(factor, updated_lp, olp_f, clip_ratio=clip_eps)

        # 중앙 Critic 업데이트
        for _ in range(ppo_epochs):
            v_pred = critic(state_flat)
            c_loss = 0.5 * ((v_pred - ret_flat) ** 2).mean()
            critic_opt.zero_grad(set_to_none=True)
            c_loss.backward()
            torch.nn.utils.clip_grad_norm_(critic.parameters(), 1.0)
            critic_opt.step()

        if (rnd + 1) % 3 == 0:
            league.add_snapshot(f"happo_r{rnd+1}", actors)

    if use_cuda:
        torch.cuda.synchronize()
    train_wall_s = time.perf_counter() - t0

    # 광역 DR 평가 (N = eval_episodes vs rule_pursuit)
    eval_env = VecHetero2v2EnvGpu(num_envs=eval_episodes, wide_dr=True, device=device, seed=seed + 777)
    e_obs, _ = eval_env.reset()
    finished = torch.zeros(eval_episodes, dtype=torch.bool, device=device)
    e_won = torch.zeros(eval_episodes, dtype=torch.bool, device=device)
    e_lost = torch.zeros(eval_episodes, dtype=torch.bool, device=device)
    e_surv = torch.zeros(eval_episodes, device=device)
    e_mac = torch.zeros(eval_episodes, dtype=torch.bool, device=device)
    nan_any = False

    with torch.no_grad():
        for _ in range(eval_env.max_steps + 2):
            if finished.all():
                break
            det_acts = [actors[i](e_obs[i])[0] for i in range(2)]
            e_obs, _, _, _, e_info = eval_env.step(det_acts, red_mode="rule")
            nan_any = nan_any or bool(e_info["nan_any"])
            newly = e_info["done"] & (~finished)
            e_won |= newly & e_info["won"]
            e_lost |= newly & e_info["lost"]
            e_surv = torch.where(newly, e_info["blue_surv_frac"], e_surv)
            e_mac |= newly & e_info["mac"]
            finished |= newly

    n_done = max(1, int(finished.sum().item()))
    vram_peak_mb = (torch.cuda.max_memory_allocated(device) / (1024 * 1024)) if use_cuda else 0.0
    result = {
        "algorithm": "HAPPO (Non-Shared Hetero f16+fa18 vs f15+red_degraded) + PSRO League",
        "device": str(device),
        "num_envs": num_envs,
        "rounds": rounds,
        "psro_pool_size": len(league.pool),
        "psro_meta_probs": [round(float(x), 4) for x in league.meta_strategy_probs()],
        "train_wall_s": round(train_wall_s, 2),
        "vram_peak_mb": round(vram_peak_mb, 1),
        "eval_wide_dr_n": n_done,
        "eval_wide_dr_win_rate_pct": round(100.0 * float(e_won.sum().item()) / n_done, 2),
        "eval_wide_dr_loss_rate_pct": round(100.0 * float(e_lost.sum().item()) / n_done, 2),
        "eval_wide_dr_survival_rate_pct": round(100.0 * float(e_surv[finished].mean().item()), 2),
        "eval_wide_dr_mac_rate_pct": round(100.0 * float(e_mac.sum().item()) / n_done, 2),
        "nan_detected": nan_any,
    }

    ckpt_path = out_ckpt or (Path(__file__).resolve().parent / "checkpoints" / "bfm_happo_2v2_hetero.npz")
    save_happo_npz(ckpt_path, actors, result)
    result["checkpoint"] = str(ckpt_path)
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="Train 2:2 Hetero HAPPO + PSRO League on GPU.")
    ap.add_argument("--num-envs", type=int, default=128)
    ap.add_argument("--rounds", type=int, default=12)
    ap.add_argument("--rollout-len", type=int, default=48)
    ap.add_argument("--eval-episodes", type=int, default=200)
    ap.add_argument("--seed", type=int, default=20261231)
    ap.add_argument("--out-json", type=str, default="")
    args = ap.parse_args()

    res = train_happo_psro(
        num_envs=args.num_envs,
        rounds=args.rounds,
        rollout_len=args.rollout_len,
        eval_episodes=args.eval_episodes,
        seed=args.seed,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    if args.out_json:
        p = Path(args.out_json)
        p.parent.mkdir(parents=True, exist_ok=True)
        existing = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        existing["happo_psro_2v2_hetero_wide_dr"] = res
        p.write_text(json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()

"""2순위: IQL 오프라인 사전학습 + GRPO 희소 격추 보상 파인튜닝 (1:1 WVR, RTX 4070 CUDA).

근거 문헌:
- Kostrikov, I., Nair, A., & Levine, S. (2022). *Offline Reinforcement Learning with Implicit Q-Learning (IQL)*.
  ICLR 2022. `arXiv:2110.06169`.
- Shao, Z., Wang, P., Zhu, Q., Xu, R., Song, J., Zhang, M., Li, Y. K., Wu, Y., & Guo, D. (2024).
  *DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models (GRPO)*.
  `arXiv:2402.03300`.
- Khanda, A., et al. (2025). *Continuous-Control GRPO*. `arXiv:2507.19555`.

설계 요약:
- Stage 2A (IQL): `RuleBasedBfmPilot`을 광역 DR 조건(거리 1~10 km, 속도 160~320 m/s, 고도 1,500~6,500 m,
  방위 0~360°, 롤/피치 ±30°, 관측 잡음 σ_pos ∈ [0, 12] m, σ_vel ∈ [0, 1.2] m/s)에서 실행해 오프라인
  데이터셋을 수집하고, Expectile 회귀(τ = 0.7)로 V_ψ(s), Q_θ(s, a)를 학습한 뒤 Advantage-Weighted
  Regression(exp(β(Q - V)))으로 액터를 학습해 순수 NumPy `.npz`로 저장한다.
- Stage 2B (GRPO): IQL 정책(π_ref)에서 Warm-start 후 Critic 없이 동일 초기 시드 s_0에서 G = 8개
  병렬 롤아웃을 수행해 그룹 상대 정규화 이득 Â_i = (R_i - μ_G) / (σ_G + 1e-6) + PPO-clip +
  β_KL · D_KL(π_θ || π_ref)로 파인튜닝한다.
- 자원 공유: RTX 4070 8GB 공유를 위해 `torch.cuda.set_per_process_memory_fraction(0.45)` 및
  CPU 워커 <= 8을 사용한다.

실행:
    build\\wvr-rl-venv\\Scripts\\python.exe -m experiments.wvr_bfm_lab.train_iql_grpo_wvr
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any

# 멀티프로세스 병렬 실행 시 OpenBLAS/MKL 스레드 과구독 방지
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.wvr_bfm_lab.bfm_pilot import RuleBasedBfmPilot
from experiments.wvr_bfm_lab.dof5_f16 import ALT, F16Dof5Dynamics, VA, wrap_pi
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gnc_5dof import F16GncController, GncCommand
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig, compute_wvr_geometry
from experiments.wvr_bfm_lab.rl_policy import (
    ACT_DIM,
    OBS_DIM,
    MlpActorCritic,
    RlBfmPilot,
    RunningMeanStd,
    decode_tactical_action,
    extract_bfm_obs,
)
from experiments.wvr_bfm_lab.wvr_env import WvrBfmEnv

DEG2RAD = math.pi / 180.0
RAD2DEG = 180.0 / math.pi

CKPT_DIR = Path(__file__).resolve().parent / "checkpoints"
RESULTS_DIR = Path(__file__).resolve().parent / "results"
WEIGHTS_DIR = ROOT / "algorithms" / "src" / "swarm_algorithms" / "weights"

IQL_CKPT = CKPT_DIR / "bfm_iql_jang2012.npz"
IQL_GRPO_CKPT = CKPT_DIR / "bfm_iql_grpo_jang2012.npz"
TRPO_GRPO_CKPT = CKPT_DIR / "bfm_trpo_grpo_jang2012.npz"
EVAL_JSON = RESULTS_DIR / "iql_grpo_eval.json"


# ---------------------------------------------------------------------------
# 순수 NumPy 수학 코어 (루트 .venv 단위 시험 및 워커에서 PyTorch 없이 직접 사용)
# ---------------------------------------------------------------------------
def expectile_loss_np(diff: np.ndarray, tau: float = 0.7) -> float:
    """IQL Expectile 회귀 손실 L_2^τ(u) = |τ - 1(u < 0)| · u^2 (Kostrikov et al., 2022)."""
    u = np.asarray(diff, dtype=np.float64)
    w = np.where(u < 0.0, 1.0 - tau, tau)
    return float(np.mean(w * (u * u)))


def awr_weights_np(
    q_vals: np.ndarray,
    v_vals: np.ndarray,
    beta: float = 3.0,
    max_weight: float = 100.0,
) -> np.ndarray:
    """IQL Advantage-Weighted Regression 가중치 min(exp(β(Q - V)), max_weight)."""
    adv = np.asarray(q_vals, dtype=np.float64) - np.asarray(v_vals, dtype=np.float64)
    w = np.exp(np.clip(beta * adv, -20.0, math.log(max_weight)))
    return np.minimum(w, max_weight).astype(np.float64)


def grpo_group_advantages(returns: np.ndarray, eps: float = 1e-6) -> np.ndarray:
    """GRPO 그룹 상대 정규화 이득 Â_i = (R_i - μ_G) / (σ_G + ε) (Shao et al., 2024)."""
    r = np.asarray(returns, dtype=np.float64)
    mean = float(np.mean(r))
    std = float(np.std(r))
    return ((r - mean) / (std + eps)).astype(np.float64)


def gaussian_kl_np(
    mean_p: np.ndarray,
    log_std_p: np.ndarray,
    mean_q: np.ndarray,
    log_std_q: np.ndarray,
) -> float:
    """대각 가우시안 정책 간 해석적 KL 발산 D_KL(π_p || π_q) 배치 평균."""
    mp = np.asarray(mean_p, dtype=np.float64)
    mq = np.asarray(mean_q, dtype=np.float64)
    lsp = np.asarray(log_std_p, dtype=np.float64)
    lsq = np.asarray(log_std_q, dtype=np.float64)
    vp = np.exp(2.0 * lsp)
    vq = np.exp(2.0 * lsq)
    kl_elem = (lsq - lsp) + (vp + (mp - mq) ** 2) / (2.0 * vq) - 0.5
    return float(np.mean(np.sum(kl_elem, axis=-1)))


def _invert_cubic_map(y: float) -> float:
    """y = 0.12*x + 0.88*x^3 의 단조 역함수 x ∈ [-1, 1] (Newton-Raphson)."""
    yc = max(-1.0, min(1.0, float(y)))
    x = yc
    for _ in range(5):
        fx = 0.12 * x + 0.88 * (x ** 3) - yc
        dfx = 0.12 + 2.64 * (x * x)
        x = max(-1.0, min(1.0, x - fx / max(dfx, 1e-6)))
    return float(x)


def inverse_tactical_action(
    dyn: F16Dof5Dynamics,
    gnc: F16GncController,
    own_x: np.ndarray,
    tgt_x: np.ndarray,
    cmd: GncCommand,
    dt: float = 0.02,
) -> np.ndarray:
    """규칙 기반 BFM GncCommand -> 계층적 전술 RL 행동 4D `[-1, 1]^4` 역매핑."""
    own_obs = dyn.observables(own_x)
    tgt_obs = dyn.observables(tgt_x)
    geom = compute_wvr_geometry(
        own_obs.pos_ned, own_obs.vel_ned, own_obs.nose_ned,
        tgt_obs.pos_ned, tgt_obs.vel_ned, tgt_obs.nose_ned,
    )
    los = geom.los_unit
    los_az = math.atan2(float(los[1]), float(los[0]))
    los_el = math.atan2(float(-los[2]), math.hypot(float(los[0]), float(los[1])))

    if cmd.mode == "accel" and cmd.acc_cmd_ned is not None:
        acc_vec = np.asarray(cmd.acc_cmd_ned, dtype=float)
        acc_mag = float(np.linalg.norm(acc_vec))
        v_cmd = float(cmd.speed_mps) if cmd.speed_mps is not None else float(own_x[VA])
    else:
        u = gnc.compute(own_x, cmd, dt)
        obs_u = dyn.observables(own_x, u)
        acc_vec = obs_u.acc_ned
        acc_mag = float(np.linalg.norm(acc_vec))
        v_cmd = float(cmd.speed_mps) if cmd.speed_mps is not None else float(own_x[VA])

    # 0.45초 후 예상 속도 방향을 가상 조준 방향으로 환산
    des_v = own_obs.vel_ned + 0.45 * acc_vec
    dn = float(np.linalg.norm(des_v))
    des_dir = des_v / dn if dn > 1e-6 else los
    des_az = math.atan2(float(des_dir[1]), float(des_dir[0]))
    des_el = math.atan2(float(-des_dir[2]), math.hypot(float(des_dir[0]), float(des_dir[1])))

    d_az = wrap_pi(des_az - los_az)
    d_el = max(-40.0 * DEG2RAD, min(40.0 * DEG2RAD, des_el - los_el))

    a0 = _invert_cubic_map(d_az / (75.0 * DEG2RAD))
    a1 = _invert_cubic_map(d_el / (40.0 * DEG2RAD))
    g_scale = min(1.0, max(0.35, acc_mag / max(dyn.p.nz_max * 9.80665, 1.0)))
    a2 = max(-1.0, min(1.0, 2.0 * (g_scale - 0.35) / 0.65 - 1.0))
    a3 = max(-1.0, min(1.0, 2.0 * (v_cmd - 150.0) / 160.0 - 1.0))
    return np.array([a0, a1, a2, a3], dtype=np.float32)


# ---------------------------------------------------------------------------
# 병렬 CPU 워커 (PyTorch 미임포트, Windows spawn 고속 기동)
# ---------------------------------------------------------------------------
def _worker_collect_expert_episode(task: dict[str, Any]) -> dict[str, Any]:
    """광역 DR + 항법 잡음 환경에서 RuleBasedBfmPilot 오프라인 궤적 1에피소드 수집."""
    seed = int(task["seed"])
    use_wide_dr = bool(task["wide_dr"])
    action_repeat = int(task["action_repeat"])
    max_time_s = float(task["max_time_s"])
    explore_sigma = float(task.get("explore_sigma", 0.0))

    rng = np.random.default_rng(seed + 555)
    blue_params = F16Params.jang_2012()
    red_params = F16Params.red_degraded()
    wez = GunWezConfig.jang_2012()

    env = WvrBfmEnv(
        params=blue_params,
        wez_cfg=wez,
        dt=0.02,
        max_time_s=max_time_s,
        red_params=red_params,
        domain_rand=use_wide_dr,
    )
    setup = "wide_dr" if use_wide_dr else ("offensive", "neutral", "defensive", "head_on")[seed % 4]
    env.reset(seed=seed, options={"setup": setup, "domain_rand": use_wide_dr})
    if not use_wide_dr:
        env.ep_obs_pos_sigma_m = float(rng.uniform(0.0, 12.0))
        env.ep_obs_vel_sigma_mps = float(rng.uniform(0.0, 1.2))

    blue_expert = RuleBasedBfmPilot(env.dyn, wez)
    red_pilot = RuleBasedBfmPilot(env.red_dyn, wez)
    blue_expert.reset()
    red_pilot.reset()
    aux_gnc = F16GncController(env.dyn, rta_enabled=True)

    obs_l, act_l, rew_l, next_obs_l, done_l = [], [], [], [], []
    b0 = env.dyn.observables(env.blue_x)
    r0 = env.red_dyn.observables(env.red_x)
    g0 = compute_wvr_geometry(b0.pos_ned, b0.vel_ned, b0.nose_ned, r0.pos_ned, r0.vel_ned, r0.nose_ned)
    prev_j, prev_rng = g0.j_lambda, g0.range_m

    done = False
    winner = "draw"
    reason = "running"
    while not done:
        bx_n = env.noisy_state(env.blue_x)
        rx_n = env.noisy_state(env.red_x)
        raw_obs = extract_bfm_obs(
            env.dyn, bx_n, rx_n, env.blue_health, env.red_health,
            env.blue_gun.ammo, float(wez.ammo_capacity),
        )
        e_cmd, _, _ = blue_expert.decide(bx_n, rx_n, env.blue_health, env.blue_gun.ammo, 0.02)
        act = inverse_tactical_action(env.dyn, aux_gnc, bx_n, rx_n, e_cmd, 0.02)
        if explore_sigma > 0.0:
            act = np.clip(act + rng.normal(0.0, explore_sigma, size=ACT_DIM), -1.0, 1.0).astype(np.float32)

        macro_rew = 0.0
        for _ in range(action_repeat):
            bx_d = env.noisy_state(env.blue_x)
            rx_d = env.noisy_state(env.red_x)
            if explore_sigma > 0.0:
                b_cmd, b_fire = decode_tactical_action(env.dyn, bx_d, rx_d, act, wez, env.blue_gun.ammo)
            else:
                b_cmd, b_fire, _ = blue_expert.decide(bx_d, rx_d, env.blue_health, env.blue_gun.ammo, 0.02)
            r_cmd, r_fire, _ = red_pilot.decide(
                env.noisy_state(env.red_x), env.noisy_state(env.blue_x), env.red_health, env.red_gun.ammo, 0.02
            )
            _, _, terminated, truncated, info = env.step_commands(b_cmd, b_fire, r_cmd, r_fire)
            if info["blue_in_wez"] and env.blue_gun.ammo > 0.0:
                macro_rew += 0.12 + 0.50 * env.blue_gun.continuous_wez_s
            if info["red_in_wez"]:
                macro_rew -= 0.40
            if terminated or truncated or info["nan_detected"]:
                done = True
                winner = str(info["winner"])
                reason = str(info["reason"])
                if reason in ("blue_hard_deck", "blue_stalled", "both_hard_deck", "both_stalled", "blue_killed"):
                    macro_rew -= 200.0
                elif winner == "blue":
                    macro_rew += 200.0 if reason == "red_killed" else 80.0
                break

        bo = env.dyn.observables(env.blue_x)
        ro = env.red_dyn.observables(env.red_x)
        geom = compute_wvr_geometry(bo.pos_ned, bo.vel_ned, bo.nose_ned, ro.pos_ned, ro.vel_ned, ro.nose_ned)
        macro_rew += 0.05 * (geom.j_lambda - prev_j) + 0.008 * (geom.j_lambda - 50.0)
        if prev_rng > 500.0:
            macro_rew += 0.003 * (prev_rng - geom.range_m)
        prev_j, prev_rng = geom.j_lambda, geom.range_m

        next_raw = extract_bfm_obs(
            env.dyn, env.noisy_state(env.blue_x), env.noisy_state(env.red_x),
            env.blue_health, env.red_health, env.blue_gun.ammo, float(wez.ammo_capacity),
        )
        obs_l.append(raw_obs)
        act_l.append(act)
        rew_l.append(float(macro_rew))
        next_obs_l.append(next_raw)
        done_l.append(done)

    return {
        "obs": np.asarray(obs_l, dtype=np.float32),
        "actions": np.asarray(act_l, dtype=np.float32),
        "rewards": np.asarray(rew_l, dtype=np.float32),
        "next_obs": np.asarray(next_obs_l, dtype=np.float32),
        "dones": np.asarray(done_l, dtype=bool),
        "winner": winner,
        "reason": reason,
        "wez_s": env.blue_wez_time,
        "steps": env.step_count,
    }


def _worker_grpo_rollout(task: dict[str, Any]) -> dict[str, Any]:
    """GRPO 그룹 내 1개 롤아웃 워커 (동일 초기 시드 env_seed, 개별 행동 시드 act_seed)."""
    env_seed = int(task["env_seed"])
    act_seed = int(task["act_seed"])
    max_time_s = float(task["max_time_s"])
    action_repeat = int(task["action_repeat"])
    use_wide_dr = bool(task["wide_dr"])

    act_rng = np.random.default_rng(act_seed)
    blue_params = F16Params.jang_2012()
    red_params = F16Params.red_degraded()
    wez = GunWezConfig.jang_2012()

    env = WvrBfmEnv(
        params=blue_params,
        wez_cfg=wez,
        dt=0.02,
        max_time_s=max_time_s,
        red_params=red_params,
        domain_rand=use_wide_dr,
    )
    setup = "wide_dr" if use_wide_dr else ("offensive", "neutral", "defensive", "head_on")[env_seed % 4]
    env.reset(
        seed=env_seed,
        options={"setup": setup, "domain_rand": use_wide_dr, "obs_pos_sigma_m": 10.0, "obs_vel_sigma_mps": 1.0},
    )

    pol = MlpActorCritic(obs_dim=OBS_DIM, act_dim=ACT_DIM, hidden=64)
    pol.load_weights(task["weights"])
    rms = RunningMeanStd((OBS_DIM,))
    rms.mean = task["rms_mean"].copy()
    rms.var = task["rms_var"].copy()
    rms.count = float(task["rms_count"])

    red_pilot = RuleBasedBfmPilot(env.red_dyn, wez)
    red_pilot.reset()

    obs_l, act_l, lp_l = [], [], []
    b0 = env.dyn.observables(env.blue_x)
    r0 = env.red_dyn.observables(env.red_x)
    g0 = compute_wvr_geometry(b0.pos_ned, b0.vel_ned, b0.nose_ned, r0.pos_ned, r0.vel_ned, r0.nose_ned)
    prev_rng = g0.range_m
    max_cont_wez = 0.0
    total_return = 0.0
    done = False
    winner = "draw"
    reason = "running"

    while not done:
        bx_n = env.noisy_state(env.blue_x)
        rx_n = env.noisy_state(env.red_x)
        raw_obs = extract_bfm_obs(
            env.dyn, bx_n, rx_n, env.blue_health, env.red_health,
            env.blue_gun.ammo, float(wez.ammo_capacity),
        )
        norm_obs = rms.normalize(raw_obs)
        action, log_prob, _ = pol.act(norm_obs, rng=act_rng, deterministic=False)

        for _ in range(action_repeat):
            bx_d = env.noisy_state(env.blue_x)
            rx_d = env.noisy_state(env.red_x)
            b_cmd, b_fire = decode_tactical_action(env.dyn, bx_d, rx_d, action, wez, env.blue_gun.ammo)
            r_cmd, r_fire, _ = red_pilot.decide(
                env.noisy_state(env.red_x), env.noisy_state(env.blue_x), env.red_health, env.red_gun.ammo, 0.02
            )
            _, _, terminated, truncated, info = env.step_commands(b_cmd, b_fire, r_cmd, r_fire)
            max_cont_wez = max(max_cont_wez, env.blue_gun.continuous_wez_s)
            if info["blue_in_wez"] and env.blue_gun.ammo > 0.0:
                total_return += 0.06 + 0.45 * env.blue_gun.continuous_wez_s
            if info["red_in_wez"]:
                total_return -= 0.35
            if terminated or truncated or info["nan_detected"]:
                done = True
                winner = str(info["winner"])
                reason = str(info["reason"])
                if reason in ("blue_hard_deck", "blue_stalled", "both_hard_deck", "both_stalled", "blue_killed"):
                    total_return -= 200.0
                elif winner == "blue":
                    if reason == "red_killed":
                        total_return += 200.0 + 0.5 * max(0.0, max_time_s - env.sim_time)
                    else:
                        total_return += 100.0
                elif winner == "red":
                    total_return -= 200.0
                break

        bo = env.dyn.observables(env.blue_x)
        ro = env.red_dyn.observables(env.red_x)
        geom = compute_wvr_geometry(bo.pos_ned, bo.vel_ned, bo.nose_ned, ro.pos_ned, ro.vel_ned, ro.nose_ned)
        if prev_rng > 500.0:
            total_return += 0.002 * (prev_rng - geom.range_m)
        elif geom.range_m < 180.0:
            total_return -= 0.20
        prev_rng = geom.range_m

        obs_l.append(norm_obs)
        act_l.append(action)
        lp_l.append(float(log_prob))

    # 연속 WEZ 최대 체류 보너스 (2.0s 격추 직전 궤적 변별)
    total_return += 25.0 * max_cont_wez

    return {
        "group_id": int(task["group_id"]),
        "obs": np.asarray(obs_l, dtype=np.float32),
        "actions": np.asarray(act_l, dtype=np.float32),
        "log_probs": np.asarray(lp_l, dtype=np.float32),
        "total_return": float(total_return),
        "winner": winner,
        "reason": reason,
        "wez_s": float(env.blue_wez_time),
        "max_cont_wez_s": float(max_cont_wez),
        "env_steps": int(env.step_count),
    }


def _worker_eval_wide_dr(args: tuple[str, int, str]) -> dict[str, Any]:
    """광역 DR + 항법 잡음(σ_pos=10m, σ_vel=1.0m/s) 1:1 공정 비교 워커."""
    policy_name, seed_idx, ckpt_str = args
    seed = 20261231 + seed_idx * 1009
    blue_params = F16Params.jang_2012()
    red_params = F16Params.red_degraded()
    wez = GunWezConfig.jang_2012()
    max_time_s = 120.0

    env = WvrBfmEnv(
        params=blue_params,
        wez_cfg=wez,
        dt=0.02,
        max_time_s=max_time_s,
        red_params=red_params,
        domain_rand=True,
    )
    env.reset(
        seed=seed,
        options={"setup": "wide_dr", "domain_rand": True, "obs_pos_sigma_m": 10.0, "obs_vel_sigma_mps": 1.0},
    )
    if policy_name == "bfm_rule":
        blue_pilot: Any = RuleBasedBfmPilot(env.dyn, wez)
    else:
        blue_pilot = RlBfmPilot.from_npz(env.dyn, Path(ckpt_str), wez_cfg=wez, deterministic=True)
    red_pilot = RuleBasedBfmPilot(env.red_dyn, wez)
    blue_pilot.reset()
    red_pilot.reset()

    obs_rng = np.random.default_rng(seed + 97)

    def _noisy(x: np.ndarray) -> np.ndarray:
        out = x.copy()
        out[0] += float(obs_rng.normal(0.0, 10.0))
        out[1] += float(obs_rng.normal(0.0, 10.0))
        out[ALT] = max(100.0, float(out[ALT]) + float(obs_rng.normal(0.0, 10.0)))
        out[VA] = max(50.0, float(out[VA]) + float(obs_rng.normal(0.0, 1.0)))
        return out

    nan_any = False
    winner = "draw"
    reason = "running"
    while True:
        b_cmd, b_fire, _ = blue_pilot.decide(_noisy(env.blue_x), _noisy(env.red_x), env.blue_health, env.blue_gun.ammo, 0.02)
        r_cmd, r_fire, _ = red_pilot.decide(_noisy(env.red_x), _noisy(env.blue_x), env.red_health, env.red_gun.ammo, 0.02)
        _, _, terminated, truncated, info = env.step_commands(b_cmd, b_fire, r_cmd, r_fire)
        nan_any = nan_any or bool(info["nan_detected"])
        if terminated or truncated or nan_any:
            winner = str(info["winner"])
            reason = str(info["reason"])
            break

    blue_stalled = reason in ("blue_stalled", "both_stalled")
    blue_deck = reason in ("blue_hard_deck", "both_hard_deck")
    blue_alive = not (blue_stalled or blue_deck or env.blue_health <= 0.0)
    return {
        "policy": policy_name,
        "seed_idx": seed_idx,
        "winner": winner,
        "reason": reason,
        "survived": 1.0 if blue_alive else 0.0,
        "wez_s": float(env.blue_wez_time),
        "stalled": blue_stalled,
        "hard_deck": blue_deck,
        "duration_s": float(env.sim_time),
        "nan_detected": nan_any,
    }


def _wilson_ci95(wins: int, n: int) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 0.0
    z = 1.959963984540054
    p = wins / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return max(0.0, (center - half) * 100.0), min(100.0, (center + half) * 100.0)


def _summarize_eval(name: str, recs: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(recs)
    wins = sum(1 for r in recs if r["winner"] == "blue")
    losses = sum(1 for r in recs if r["winner"] == "red")
    draws = sum(1 for r in recs if r["winner"] == "draw")
    ci_lo, ci_hi = _wilson_ci95(wins, n)
    return {
        "policy": name,
        "n": n,
        "wins": wins,
        "losses": losses,
        "draws": draws,
        "win_rate_pct": round(100.0 * wins / max(1, n), 2),
        "win_ci95_wilson_pct": [round(ci_lo, 2), round(ci_hi, 2)],
        "loss_rate_pct": round(100.0 * losses / max(1, n), 2),
        "draw_rate_pct": round(100.0 * draws / max(1, n), 2),
        "survival_rate_pct": round(100.0 * float(np.mean([r["survived"] for r in recs])), 2),
        "wez_time_mean_s": round(float(np.mean([r["wez_s"] for r in recs])), 2),
        "stall_rate_pct": round(100.0 * sum(1 for r in recs if r["stalled"]) / max(1, n), 2),
        "hard_deck_rate_pct": round(100.0 * sum(1 for r in recs if r["hard_deck"]) / max(1, n), 2),
        "duration_mean_s": round(float(np.mean([r["duration_s"] for r in recs])), 1),
        "nan_episodes": sum(1 for r in recs if r["nan_detected"]),
    }


# ---------------------------------------------------------------------------
# PyTorch CUDA 학습부 (build/wvr-rl-venv 전용, 지연 임포트)
# ---------------------------------------------------------------------------
def _setup_torch_cuda() -> tuple[Any, Any]:
    import torch
    if torch.cuda.is_available():
        torch.cuda.set_per_process_memory_fraction(0.45)
        device = torch.device("cuda")
    else:
        device = torch.device("cpu")
    return torch, device


def _build_iql_models(torch_mod: Any, device: Any):
    import torch.nn as nn

    class ActorNet(nn.Module):
        def __init__(self, obs_dim: int = OBS_DIM, act_dim: int = ACT_DIM, hidden: int = 64) -> None:
            super().__init__()
            self.fc1 = nn.Linear(obs_dim, hidden)
            self.fc2 = nn.Linear(hidden, hidden)
            self.fc3 = nn.Linear(hidden, act_dim)
            self.log_std = nn.Parameter(torch_mod.full((act_dim,), -0.85, dtype=torch_mod.float32))
            for layer, gain in ((self.fc1, math.sqrt(2.0)), (self.fc2, math.sqrt(2.0)), (self.fc3, 0.15)):
                nn.init.orthogonal_(layer.weight, gain=gain)
                nn.init.zeros_(layer.bias)

        def forward(self, obs: Any) -> Any:
            return torch_mod.tanh(self.fc3(torch_mod.tanh(self.fc2(torch_mod.tanh(self.fc1(obs))))))

        def evaluate_actions(self, obs: Any, actions: Any) -> tuple[Any, Any]:
            mean = self.forward(obs)
            log_std = torch_mod.clamp(self.log_std, -2.2, 0.5)
            std = torch_mod.exp(log_std)
            diff = (actions - mean) / std
            lp = -0.5 * torch_mod.sum(diff * diff + 2.0 * log_std + math.log(2.0 * math.pi), dim=-1)
            ent = torch_mod.sum(log_std + 0.5 * math.log(2.0 * math.pi * math.e))
            return lp, ent

        def export_numpy(self) -> dict[str, np.ndarray]:
            with torch_mod.no_grad():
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
            with torch_mod.no_grad():
                self.fc1.weight.copy_(torch_mod.from_numpy(w["actor_w1"].T.astype(np.float32)))
                self.fc1.bias.copy_(torch_mod.from_numpy(w["actor_b1"].astype(np.float32)))
                self.fc2.weight.copy_(torch_mod.from_numpy(w["actor_w2"].T.astype(np.float32)))
                self.fc2.bias.copy_(torch_mod.from_numpy(w["actor_b2"].astype(np.float32)))
                self.fc3.weight.copy_(torch_mod.from_numpy(w["actor_w3"].T.astype(np.float32)))
                self.fc3.bias.copy_(torch_mod.from_numpy(w["actor_b3"].astype(np.float32)))
                self.log_std.copy_(torch_mod.from_numpy(w["actor_log_std"].astype(np.float32)))

    class ValueNet(nn.Module):
        def __init__(self, obs_dim: int = OBS_DIM, hidden: int = 128) -> None:
            super().__init__()
            self.net = nn.Sequential(
                nn.Linear(obs_dim, hidden), nn.Tanh(),
                nn.Linear(hidden, hidden), nn.Tanh(),
                nn.Linear(hidden, 1),
            )

        def forward(self, obs: Any) -> Any:
            return self.net(obs).squeeze(-1)

    class TwinQNet(nn.Module):
        def __init__(self, obs_dim: int = OBS_DIM, act_dim: int = ACT_DIM, hidden: int = 128) -> None:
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

        def forward(self, obs: Any, act: Any) -> tuple[Any, Any]:
            x = torch_mod.cat([obs, act], dim=-1)
            return self.q1(x).squeeze(-1), self.q2(x).squeeze(-1)

    actor = ActorNet().to(device)
    v_net = ValueNet().to(device)
    q_net = TwinQNet().to(device)
    q_target = TwinQNet().to(device)
    q_target.load_state_dict(q_net.state_dict())
    return actor, v_net, q_net, q_target


def _save_actor_npz(actor: Any, obs_rms: RunningMeanStd, path: Path, metadata: dict[str, Any]) -> None:
    pol = MlpActorCritic(obs_dim=OBS_DIM, act_dim=ACT_DIM, hidden=64)
    w = pol.clone_weights()
    w.update(actor.export_numpy())
    pol.load_weights(w)
    pol.save_npz(path, obs_rms=obs_rms, metadata=metadata)


def train_stage2a_iql(
    ex: ProcessPoolExecutor,
    n_episodes: int = 180,
    n_grad_steps: int = 4000,
    batch_size: int = 256,
    tau_expectile: float = 0.7,
    beta_awr: float = 3.0,
    gamma: float = 0.99,
    seed: int = 2026,
) -> dict[str, Any]:
    """Stage 2A: 광역 DR 오프라인 데이터셋 수집 + IQL (Expectile τ=0.7 + AWR) 사전학습."""
    torch, device = _setup_torch_cuda()
    import torch.nn as nn
    import torch.nn.functional as F

    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    t0 = time.perf_counter()

    # 1) 오프라인 전문가 + 경미 탐색 데이터셋 수집 (80% 순수 전문가, 20% σ=0.10 탐색 혼합)
    tasks = []
    for i in range(n_episodes):
        tasks.append({
            "seed": 50000 + i * 37,
            "wide_dr": (i % 5 != 4),  # 80% 광역 DR, 20% 표준 4대진
            "action_repeat": 5,
            "max_time_s": 100.0 if (i % 5 != 4) else 75.0,
            "explore_sigma": 0.0 if i < int(n_episodes * 0.8) else 0.10,
        })
    print(f"[Stage 2A IQL] Collecting {n_episodes} offline expert/noisy episodes...", flush=True)
    ep_results = list(ex.map(_worker_collect_expert_episode, tasks))

    all_obs = np.concatenate([r["obs"] for r in ep_results], axis=0)
    all_act = np.concatenate([r["actions"] for r in ep_results], axis=0)
    all_rew = np.concatenate([r["rewards"] for r in ep_results], axis=0)
    all_next = np.concatenate([r["next_obs"] for r in ep_results], axis=0)
    all_done = np.concatenate([r["dones"] for r in ep_results], axis=0).astype(np.float32)

    expert_wins = sum(1 for r in ep_results if r["winner"] == "blue")
    avg_wez = float(np.mean([r["wez_s"] for r in ep_results]))
    n_trans = len(all_rew)
    print(
        f"[Stage 2A IQL] Collected {n_trans:,} transitions ({n_episodes} eps, "
        f"expert_wins={expert_wins}/{n_episodes} ({100.0*expert_wins/n_episodes:.1f}%), "
        f"avg_wez={avg_wez:.2f}s) in {time.perf_counter()-t0:.1f}s",
        flush=True,
    )

    obs_rms = RunningMeanStd((OBS_DIM,))
    obs_rms.update(all_obs)
    norm_obs = obs_rms.normalize(all_obs)
    norm_next = obs_rms.normalize(all_next)

    # 보상 스케일 정규화 (IQL V/Q 수치 안정성)
    rew_scale = max(1.0, float(np.std(all_rew)))
    scaled_rew = (all_rew / rew_scale).astype(np.float32)

    obs_t_all = torch.from_numpy(norm_obs).to(device)
    act_t_all = torch.from_numpy(all_act).to(device)
    rew_t_all = torch.from_numpy(scaled_rew).to(device)
    next_t_all = torch.from_numpy(norm_next).to(device)
    done_t_all = torch.from_numpy(all_done).to(device)

    actor, v_net, q_net, q_target = _build_iql_models(torch, device)
    opt_v = torch.optim.Adam(v_net.parameters(), lr=3e-4)
    opt_q = torch.optim.Adam(q_net.parameters(), lr=3e-4)
    opt_a = torch.optim.Adam(actor.parameters(), lr=3e-4)

    v_loss_val, q_loss_val, a_loss_val = 0.0, 0.0, 0.0
    t_train = time.perf_counter()
    for step in range(1, n_grad_steps + 1):
        idx = torch.randint(0, n_trans, (batch_size,), device=device)
        o_b = obs_t_all[idx]
        a_b = act_t_all[idx]
        r_b = rew_t_all[idx]
        no_b = next_t_all[idx]
        d_b = done_t_all[idx]

        # 1) Expectile 회귀로 V_ψ(s) 업데이트: L_2^τ(Q_target(s,a) - V(s))
        with torch.no_grad():
            q1_t, q2_t = q_target(o_b, a_b)
            q_min_t = torch.minimum(q1_t, q2_t)
        v_pred = v_net(o_b)
        diff = q_min_t - v_pred
        weight_exp = torch.where(diff < 0.0, 1.0 - tau_expectile, tau_expectile)
        v_loss = torch.mean(weight_exp * (diff * diff))
        opt_v.zero_grad()
        v_loss.backward()
        nn.utils.clip_grad_norm_(v_net.parameters(), 1.0)
        opt_v.step()

        # 2) TD 백업으로 Q_θ(s, a) 업데이트 (OOD 행동 쿼리 없음!)
        with torch.no_grad():
            v_next = v_net(no_b)
            q_backup = r_b + gamma * (1.0 - d_b) * v_next
        q1, q2 = q_net(o_b, a_b)
        q_loss = F.mse_loss(q1, q_backup) + F.mse_loss(q2, q_backup)
        opt_q.zero_grad()
        q_loss.backward()
        nn.utils.clip_grad_norm_(q_net.parameters(), 1.0)
        opt_q.step()

        # Soft target update
        with torch.no_grad():
            for p, tp in zip(q_net.parameters(), q_target.parameters()):
                tp.data.mul_(0.995).add_(p.data, alpha=0.005)

        # 3) Advantage-Weighted Regression(AWR)으로 액터 업데이트
        with torch.no_grad():
            adv = q_min_t - v_net(o_b)
            awr_w = torch.clamp(torch.exp(torch.clamp(beta_awr * adv, -20.0, math.log(100.0))), max=100.0)
            awr_w = awr_w / (awr_w.mean() + 1e-8)
        lp, _ = actor.evaluate_actions(o_b, a_b)
        mean_pred = actor(o_b)
        # Gaussian NLL + 결정론적 평균 MSE 보조항으로 정밀 기총 조준 안정화
        a_loss = -(awr_w * lp).mean() + 0.5 * (awr_w * torch.sum((mean_pred - a_b) ** 2, dim=-1)).mean()
        opt_a.zero_grad()
        a_loss.backward()
        nn.utils.clip_grad_norm_(actor.parameters(), 0.5)
        opt_a.step()

        v_loss_val, q_loss_val, a_loss_val = float(v_loss.item()), float(q_loss.item()), float(a_loss.item())
        if step % 1000 == 0 or step == n_grad_steps:
            print(
                f"  [Stage 2A IQL] step={step:4d}/{n_grad_steps} "
                f"v_loss={v_loss_val:.4f} q_loss={q_loss_val:.4f} a_loss={a_loss_val:.4f}",
                flush=True,
            )

    elapsed_s = time.perf_counter() - t0
    _save_actor_npz(
        actor,
        obs_rms,
        IQL_CKPT,
        {
            "algo": "iql_offline",
            "paper": "Kostrikov et al. (2022) arXiv:2110.06169",
            "airframe_preset": "jang_2012",
            "wez_preset": "jang_2012",
            "tau_expectile": tau_expectile,
            "beta_awr": beta_awr,
            "n_offline_episodes": n_episodes,
            "n_transitions": n_trans,
            "n_grad_steps": n_grad_steps,
            "elapsed_s": round(elapsed_s, 2),
        },
    )
    print(
        f"[Stage 2A IQL DONE] saved={IQL_CKPT.name} ({IQL_CKPT.stat().st_size/1024:.1f} KB) "
        f"train={time.perf_counter()-t_train:.1f}s total={elapsed_s:.1f}s",
        flush=True,
    )
    return {
        "n_episodes": n_episodes,
        "n_transitions": n_trans,
        "expert_win_rate_pct": round(100.0 * expert_wins / max(1, n_episodes), 2),
        "n_grad_steps": n_grad_steps,
        "final_v_loss": round(v_loss_val, 5),
        "final_q_loss": round(q_loss_val, 5),
        "final_a_loss": round(a_loss_val, 5),
        "elapsed_s": round(elapsed_s, 2),
        "ckpt": str(IQL_CKPT),
    }


def train_stage2b_grpo(
    ex: ProcessPoolExecutor,
    init_ckpt: Path = IQL_CKPT,
    save_ckpt: Path = IQL_GRPO_CKPT,
    total_iters: int = 18,
    groups_per_iter: int = 2,
    group_size: int = 8,
    beta_kl: float = 0.04,
    clip_eps: float = 0.2,
    rollout_max_time_s: float = 90.0,
    eval_max_time_s: float = 120.0,
    seed: int = 2027,
) -> dict[str, Any]:
    """Stage 2B: Critic-free GRPO (G=8 동일 시드 그룹 상대 정규화 + PPO-clip + KL(π||π_ref))."""
    torch, device = _setup_torch_cuda()
    import torch.nn as nn

    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    t0 = time.perf_counter()

    actor, _, _, _ = _build_iql_models(torch, device)
    ref_actor, _, _, _ = _build_iql_models(torch, device)

    base_pol, obs_rms, _ = MlpActorCritic.load_npz(init_ckpt)
    base_w = base_pol.clone_weights()
    actor.load_numpy(base_w)
    ref_actor.load_numpy(base_w)
    with torch.no_grad():
        actor.log_std.fill_(-0.90)
        ref_actor.log_std.fill_(-0.90)
    for p in ref_actor.parameters():
        p.requires_grad_(False)

    opt_a = torch.optim.Adam(actor.parameters(), lr=1.5e-4)
    dummy_pol = MlpActorCritic(obs_dim=OBS_DIM, act_dim=ACT_DIM, hidden=64)

    best_win = -1.0
    best_tmp = CKPT_DIR / "_tmp_iql_grpo_best.npz"
    total_env_steps = 0
    history: list[dict[str, Any]] = []

    print(
        f"[Stage 2B GRPO] Warm-start={init_ckpt.name} | iters={total_iters} "
        f"| groups/iter={groups_per_iter} x G={group_size} | beta_kl={beta_kl}",
        flush=True,
    )

    for it in range(1, total_iters + 1):
        w_np = dummy_pol.clone_weights()
        w_np.update(actor.export_numpy())

        tasks = []
        for g_idx in range(groups_per_iter):
            env_seed = int(rng.integers(1000, 900_000))
            use_dr = True
            for k in range(group_size):
                tasks.append({
                    "group_id": g_idx,
                    "env_seed": env_seed,
                    "act_seed": env_seed * 13 + k + it * 997,
                    "max_time_s": rollout_max_time_s,
                    "action_repeat": 5,
                    "wide_dr": use_dr,
                    "weights": w_np,
                    "rms_mean": obs_rms.mean,
                    "rms_var": obs_rms.var,
                    "rms_count": obs_rms.count,
                })

        rollouts = list(ex.map(_worker_grpo_rollout, tasks))

        # 그룹별 상대 정규화 이득 Â_i = (R_i - μ_G) / (σ_G + 1e-6)
        b_obs, b_act, b_lp, b_adv = [], [], [], []
        by_group: dict[int, list[dict[str, Any]]] = {g: [] for g in range(groups_per_iter)}
        for r in rollouts:
            by_group[r["group_id"]].append(r)
            total_env_steps += r["env_steps"]

        for g_idx in range(groups_per_iter):
            grp = by_group[g_idx]
            rets = np.array([r["total_return"] for r in grp], dtype=np.float64)
            advs = grpo_group_advantages(rets, eps=1e-6)
            for r, a_val in zip(grp, advs):
                n_t = len(r["obs"])
                b_obs.append(r["obs"])
                b_act.append(r["actions"])
                b_lp.append(r["log_probs"])
                b_adv.append(np.full(n_t, float(a_val), dtype=np.float32))

        obs_t = torch.from_numpy(np.concatenate(b_obs)).to(device)
        act_t = torch.from_numpy(np.concatenate(b_act)).to(device)
        old_lp_t = torch.from_numpy(np.concatenate(b_lp)).to(device)
        adv_t = torch.from_numpy(np.concatenate(b_adv)).to(device)

        with torch.no_grad():
            ref_mean_all = ref_actor(obs_t)
            ref_ls = torch.clamp(ref_actor.log_std, -2.2, 0.5)
            ref_var = torch.exp(2.0 * ref_ls)

        n = obs_t.shape[0]
        kl_val = 0.0
        for _ in range(4):
            perm = torch.randperm(n, device=device)
            for s in range(0, n, 256):
                mb = perm[s : s + 256]
                if len(mb) < 16:
                    continue
                lp, ent = actor.evaluate_actions(obs_t[mb], act_t[mb])
                ratio = torch.exp(torch.clamp(lp - old_lp_t[mb], -10.0, 10.0))
                surr1 = ratio * adv_t[mb]
                surr2 = torch.clamp(ratio, 1.0 - clip_eps, 1.0 + clip_eps) * adv_t[mb]

                # 해석적 D_KL(π_θ || π_ref)
                cur_mean = actor(obs_t[mb])
                cur_ls = torch.clamp(actor.log_std, -2.2, 0.5)
                cur_var = torch.exp(2.0 * cur_ls)
                kl = torch.mean(
                    torch.sum(
                        (ref_ls - cur_ls) + (cur_var + (cur_mean - ref_mean_all[mb]) ** 2) / (2.0 * ref_var) - 0.5,
                        dim=-1,
                    )
                )
                loss = -torch.min(surr1, surr2).mean() + beta_kl * kl - 0.002 * ent
                opt_a.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(actor.parameters(), 0.5)
                opt_a.step()
                kl_val = float(kl.item())

        grp_wins = sum(1 for r in rollouts if r["winner"] == "blue")
        grp_win_pct = 100.0 * grp_wins / max(1, len(rollouts))
        avg_ret = float(np.mean([r["total_return"] for r in rollouts]))
        avg_wez = float(np.mean([r["wez_s"] for r in rollouts]))
        history.append({
            "iter": it,
            "win_rate_pct": round(grp_win_pct, 1),
            "avg_return": round(avg_ret, 1),
            "avg_wez_s": round(avg_wez, 2),
            "kl_ref": round(kl_val, 5),
        })

        if it % 3 == 0 or it == total_iters:
            tmp_ev = CKPT_DIR / "_tmp_iql_grpo_ev.npz"
            _save_actor_npz(actor, obs_rms, tmp_ev, {"algo": "iql_grpo", "airframe_preset": "jang_2012"})
            ev_jobs = [("bfm_iql_grpo", i, str(tmp_ev)) for i in range(16)]
            ev_res = list(ex.map(_worker_eval_wide_dr, ev_jobs))
            ev_sum = _summarize_eval("bfm_iql_grpo", ev_res)
            print(
                f"  [Stage 2B GRPO] iter={it:2d}/{total_iters} steps={total_env_steps:,} "
                f"rollout_win={grp_win_pct:4.1f}% kl={kl_val:.4f} | "
                f"eval16_win={ev_sum['win_rate_pct']:4.1f}% surv={ev_sum['survival_rate_pct']:5.1f}% "
                f"stall={ev_sum['stall_rate_pct']:4.1f}% wez={ev_sum['wez_time_mean_s']:.2f}s",
                flush=True,
            )
            score = ev_sum["win_rate_pct"] + 0.1 * ev_sum["survival_rate_pct"] - 2.0 * ev_sum["stall_rate_pct"]
            if ev_sum["nan_episodes"] == 0 and score >= best_win:
                best_win = score
                import shutil
                shutil.copy2(tmp_ev, best_tmp)
            tmp_ev.unlink(missing_ok=True)

    elapsed_s = time.perf_counter() - t0
    meta = {
        "algo": "iql_grpo",
        "papers": [
            "Kostrikov et al. (2022) arXiv:2110.06169",
            "Shao et al. (2024) arXiv:2402.03300",
            "Khanda et al. (2025) arXiv:2507.19555",
        ],
        "airframe_preset": "jang_2012",
        "wez_preset": "jang_2012",
        "group_size": group_size,
        "beta_kl": beta_kl,
        "total_iters": total_iters,
        "total_env_steps": total_env_steps,
        "elapsed_s": round(elapsed_s, 2),
    }
    if best_tmp.exists():
        best_pol, best_rms, _ = MlpActorCritic.load_npz(best_tmp)
        best_pol.save_npz(save_ckpt, obs_rms=best_rms, metadata=meta)
        best_tmp.unlink(missing_ok=True)
    else:
        _save_actor_npz(actor, obs_rms, save_ckpt, meta)

    print(
        f"[Stage 2B GRPO DONE] saved={save_ckpt.name} ({save_ckpt.stat().st_size/1024:.1f} KB) "
        f"steps={total_env_steps:,} elapsed={elapsed_s:.1f}s",
        flush=True,
    )
    return {
        "total_iters": total_iters,
        "group_size": group_size,
        "beta_kl": beta_kl,
        "total_env_steps": total_env_steps,
        "elapsed_s": round(elapsed_s, 2),
        "ckpt": str(save_ckpt),
        "history": history,
    }


def evaluate_wide_dr_comparison(ex: ProcessPoolExecutor, n_eps: int = 200) -> dict[str, Any]:
    """광역 DR(1~10 km, 160~320 m/s, 롤/피치 ±30°, 잡음 σ_pos=10m) 5종 정책 공정 비교."""
    policies = [
        ("bfm_iql", str(IQL_CKPT)),
        ("bfm_iql_grpo", str(IQL_GRPO_CKPT)),
        ("bfm_ppo", str(WEIGHTS_DIR / "bfm_ppo_jang2012.npz")),
        ("bfm_trpo", str(WEIGHTS_DIR / "bfm_trpo_jang2012.npz")),
        ("bfm_rule", ""),
    ]
    t0 = time.perf_counter()
    jobs = [(name, i, ckpt) for name, ckpt in policies for i in range(n_eps)]
    print(f"[Wide-DR Eval] Running {len(jobs)} episodes ({n_eps} x {len(policies)} policies)...", flush=True)
    results = list(ex.map(_worker_eval_wide_dr, jobs))
    grouped: dict[str, list[dict[str, Any]]] = {name: [] for name, _ in policies}
    for r in results:
        grouped[r["policy"]].append(r)

    summaries = {name: _summarize_eval(name, grouped[name]) for name, _ in policies}
    wall_s = time.perf_counter() - t0
    print(f"[Wide-DR Eval DONE] {len(jobs)} episodes in {wall_s:.1f}s", flush=True)
    print(f"{'Policy':<15} {'Win%':>6} {'95% Wilson CI':>16} {'Loss%':>6} {'Draw%':>6} {'Surv%':>6} {'WEZ(s)':>7} {'Stall%':>7}")
    for name, _ in policies:
        s = summaries[name]
        ci = s["win_ci95_wilson_pct"]
        print(
            f"{name:<15} {s['win_rate_pct']:6.1f} [{ci[0]:5.1f}, {ci[1]:5.1f}] "
            f"{s['loss_rate_pct']:6.1f} {s['draw_rate_pct']:6.1f} {s['survival_rate_pct']:6.1f} "
            f"{s['wez_time_mean_s']:7.2f} {s['stall_rate_pct']:7.1f}"
        )
    return {
        "n_per_policy": n_eps,
        "wall_time_s": round(wall_s, 2),
        "wide_dr_conditions": {
            "range_m": [1000.0, 10000.0],
            "speed_mps": [160.0, 320.0],
            "alt_m": [1500.0, 6500.0],
            "azimuth_heading_deg": [0.0, 360.0],
            "roll_pitch_deg": [-30.0, 30.0],
            "obs_pos_sigma_m": 10.0,
            "obs_vel_sigma_mps": 1.0,
            "max_time_s": 120.0,
        },
        "summaries": summaries,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="IQL Offline Pretraining + GRPO Finetuning (1:1 WVR, CUDA)")
    ap.add_argument("--workers", type=int, default=8, help="Parallel CPU workers (<= 8)")
    ap.add_argument("--offline-eps", type=int, default=180, help="Stage 2A offline dataset episodes")
    ap.add_argument("--iql-steps", type=int, default=4000, help="Stage 2A IQL gradient steps")
    ap.add_argument("--grpo-iters", type=int, default=18, help="Stage 2B GRPO iterations")
    ap.add_argument("--eval-n", type=int, default=200, help="Wide-DR evaluation episodes per policy")
    ap.add_argument("--skip-iql", action="store_true")
    ap.add_argument("--skip-grpo", action="store_true")
    ap.add_argument("--eval-only", action="store_true")
    ap.add_argument(
        "--warm-start-trpo",
        action="store_true",
        help="bfm_trpo_jang2012.npz에서 직접 1~20 km GRPO 파인튜닝 → bfm_trpo_grpo_jang2012.npz 저장",
    )
    args = ap.parse_args()

    workers = min(8, max(1, int(args.workers)))
    if args.warm_start_trpo:
        trpo_src = WEIGHTS_DIR / "bfm_trpo_jang2012.npz"
        with ProcessPoolExecutor(max_workers=workers) as ex:
            res = train_stage2b_grpo(
                ex,
                init_ckpt=trpo_src,
                save_ckpt=TRPO_GRPO_CKPT,
                total_iters=args.grpo_iters,
                groups_per_iter=2,
                group_size=8,
                beta_kl=0.03,
                rollout_max_time_s=140.0,
                eval_max_time_s=160.0,
                seed=2029,
            )
        print(f"[TRPO->GRPO DONE] {res['ckpt']} ({res['total_env_steps']:,} steps, {res['elapsed_s']}s)", flush=True)
        return
    out: dict[str, Any] = {
        "meta": {
            "workers": workers,
            "papers": [
                "Kostrikov et al. (2022) IQL arXiv:2110.06169",
                "Shao et al. (2024) DeepSeekMath GRPO arXiv:2402.03300",
                "Khanda et al. (2025) Continuous-Control GRPO arXiv:2507.19555",
            ],
        }
    }
    if EVAL_JSON.exists():
        try:
            prev = json.loads(EVAL_JSON.read_text(encoding="utf-8"))
            for k in ("stage2a_iql", "stage2b_grpo"):
                if k in prev:
                    out[k] = prev[k]
        except Exception:
            pass

    with ProcessPoolExecutor(max_workers=workers) as ex:
        if not args.eval_only and not args.skip_iql:
            out["stage2a_iql"] = train_stage2a_iql(
                ex, n_episodes=args.offline_eps, n_grad_steps=args.iql_steps
            )
        if not args.eval_only and not args.skip_grpo:
            out["stage2b_grpo"] = train_stage2b_grpo(
                ex, init_ckpt=IQL_CKPT, total_iters=args.grpo_iters, groups_per_iter=2, group_size=8
            )
        out["wide_dr_eval"] = evaluate_wide_dr_comparison(ex, n_eps=args.eval_n)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    EVAL_JSON.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved IQL+GRPO evaluation -> {EVAL_JSON}", flush=True)


if __name__ == "__main__":
    main()

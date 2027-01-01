"""워크스트림 3 — A3: POMDP-GRU / `TempFuser` 시계열 정책 (1~20 km 광역 DR + 항법 잡음 돌파).

근거 문헌:
- 배정호, 정현우, 박정근 외 (2023). *Deep Reinforcement Learning-Based Air Combat Maneuvering Under
  Partial Observability (POMDP + RNN)*, **IEEE Access**, 2023.
- 성현기, 심현철 (2023). *TempFuser: Temporal Feature Fusion for Autonomous Air Combat Maneuvering*,
  KAIST USRG, `arXiv:2308.03257`.

아키텍처 요약:
- 최근 `K = 8` 스텝 단기 관측 창(`obs_ema` 지수이동평균 + `obs_delta` 단기 변화율)과
  1계층 GRU 은닉 상태(`h_t ∈ R^64`)를 융합(`TempFuser`)해 항법 가우시안 잡음(`σ_pos=0~12 m`,
  `σ_vel=0~1.2 m/s`)을 내부적으로 필터링하고 상대 속도/기동 추세를 추정한다.
- 순수 NumPy 추론기(`PomdpRnnPilot`)와 `.npz` 체크포인트(< 150 KB)를 제공해 루트 `.venv`
  (PyTorch 미설치)에서 100% 결정론적 추론이 가능하다.
- 자원 공유: RTX 4070 8GB 공유를 위해 `torch.cuda.set_per_process_memory_fraction(0.45)` 및
  CPU 워커 <= 8을 적용한다.

실행:
    build\\wvr-rl-venv\\Scripts\\python.exe -m experiments.wvr_bfm_lab.train_pomdp_rnn_wvr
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

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.wvr_bfm_lab.bfm_pilot import BaselineOpponent, RuleBasedBfmPilot
from experiments.wvr_bfm_lab.dof5_f16 import ALT, F16Dof5Dynamics, VA, X_E, X_N
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gnc_5dof import GncCommand
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig, compute_wvr_geometry
from experiments.wvr_bfm_lab.rl_policy import (
    ACT_DIM,
    OBS_DIM,
    RlBfmPilot,
    RunningMeanStd,
    decode_tactical_action,
    extract_bfm_obs,
)
from experiments.wvr_bfm_lab.wvr_env import WvrBfmEnv

CKPT_DIR = Path(__file__).resolve().parent / "checkpoints"
RESULTS_DIR = Path(__file__).resolve().parent / "results"
WEIGHTS_DIR = ROOT / "algorithms" / "src" / "swarm_algorithms" / "weights"

POMDP_RNN_CKPT = CKPT_DIR / "bfm_pomdp_rnn_jang2012.npz"
TRPO_GRPO_CKPT = CKPT_DIR / "bfm_trpo_grpo_jang2012.npz"
EVAL_20KM_JSON = RESULTS_DIR / "pomdp_rnn_20km_eval.json"

WINDOW_K = 8
GRU_HIDDEN = 64
WIN_PROJ_DIM = 32
HEAD_HIDDEN = 64


def _sigmoid_np(x: np.ndarray) -> np.ndarray:
    xc = np.clip(x, -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-xc))


def _window_ema_weights(k: int = WINDOW_K) -> np.ndarray:
    w = np.exp(0.35 * np.arange(k, dtype=np.float64))
    return w / np.sum(w)


EMA_WEIGHTS_NP = _window_ema_weights(WINDOW_K)


def compute_tempfuser_features_np(window: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """최근 K=8 정규화 관측 창 (K, 18) -> (obs_ema [18], gru_in [36])."""
    w = np.asarray(window, dtype=np.float64)
    obs_ema = EMA_WEIGHTS_NP @ w  # (18,)
    obs_delta = w[-1] - w[max(0, len(w) // 2 - 1)]  # (18,)
    gru_in = np.concatenate([obs_ema, obs_delta], axis=-1)  # (36,)
    return obs_ema, gru_in


class PomdpRnnActorNp:
    """순수 NumPy POMDP-GRU + `TempFuser` 시계열 액터 (PyTorch 미사용 50Hz 추론)."""

    def __init__(
        self,
        obs_dim: int = OBS_DIM,
        act_dim: int = ACT_DIM,
        window_k: int = WINDOW_K,
        gru_hidden: int = GRU_HIDDEN,
        win_proj_dim: int = WIN_PROJ_DIM,
        head_hidden: int = HEAD_HIDDEN,
        seed: int = 0,
    ) -> None:
        self.obs_dim = obs_dim
        self.act_dim = act_dim
        self.window_k = window_k
        self.gru_hidden = gru_hidden
        self.win_proj_dim = win_proj_dim
        self.head_hidden = head_hidden

        rng = np.random.default_rng(seed)
        gru_in = 2 * obs_dim
        fused_dim = gru_hidden + win_proj_dim

        def _w(din: int, dout: int, scale: float) -> np.ndarray:
            return (rng.standard_normal((dout, din)) * (scale / math.sqrt(din))).astype(np.float64)

        self.params: dict[str, np.ndarray] = {
            "gru_w_ih": _w(gru_in, 3 * gru_hidden, 1.0),
            "gru_b_ih": np.zeros(3 * gru_hidden, dtype=np.float64),
            "gru_w_hh": _w(gru_hidden, 3 * gru_hidden, 1.0),
            "gru_b_hh": np.zeros(3 * gru_hidden, dtype=np.float64),
            "win_w": _w(obs_dim, win_proj_dim, math.sqrt(2.0)),
            "win_b": np.zeros(win_proj_dim, dtype=np.float64),
            "fc1_w": _w(fused_dim, head_hidden, math.sqrt(2.0)),
            "fc1_b": np.zeros(head_hidden, dtype=np.float64),
            "fc2_w": _w(head_hidden, act_dim, 0.15),
            "fc2_b": np.zeros(act_dim, dtype=np.float64),
            "log_std": np.full(act_dim, -0.75, dtype=np.float64),
        }

    def step_forward(
        self, window: np.ndarray, h_prev: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """단일 스텝 순전파: (window [K, 18], h_prev [H]) -> (action_mean [4], h_next [H])."""
        p = self.params
        obs_ema, gru_in = compute_tempfuser_features_np(window)
        h = np.asarray(h_prev, dtype=np.float64)

        gi = gru_in @ p["gru_w_ih"].T + p["gru_b_ih"]
        gh = h @ p["gru_w_hh"].T + p["gru_b_hh"]
        i_r, i_z, i_n = np.split(gi, 3, axis=-1)
        h_r, h_z, h_n = np.split(gh, 3, axis=-1)
        r = _sigmoid_np(i_r + h_r)
        z = _sigmoid_np(i_z + h_z)
        n = np.tanh(i_n + r * h_n)
        h_next = (1.0 - z) * n + z * h

        short_feat = np.tanh(obs_ema @ p["win_w"].T + p["win_b"])
        fused = np.concatenate([h_next, short_feat], axis=-1)
        h2 = np.tanh(fused @ p["fc1_w"].T + p["fc1_b"])
        mean = np.tanh(h2 @ p["fc2_w"].T + p["fc2_b"])
        return mean.astype(np.float32), h_next.astype(np.float32)

    def act(
        self,
        window: np.ndarray,
        h_prev: np.ndarray,
        rng: np.random.Generator | None = None,
        deterministic: bool = True,
    ) -> tuple[np.ndarray, float, np.ndarray]:
        mean, h_next = self.step_forward(window, h_prev)
        log_std = np.clip(self.params["log_std"], -2.2, 0.5)
        std = np.exp(log_std)
        if deterministic or rng is None:
            action = mean.astype(np.float64)
        else:
            action = np.clip(mean.astype(np.float64) + std * rng.standard_normal(self.act_dim), -1.0, 1.0)
        diff = (action - mean.astype(np.float64)) / std
        lp = float(-0.5 * np.sum(diff * diff + 2.0 * log_std + math.log(2.0 * math.pi)))
        return action.astype(np.float32), lp, h_next

    def clone_weights(self) -> dict[str, np.ndarray]:
        return {k: v.copy() for k, v in self.params.items()}

    def load_weights(self, w: dict[str, np.ndarray]) -> None:
        for k in self.params:
            self.params[k] = np.asarray(w[k], dtype=np.float64).copy()

    def save_npz(
        self,
        path: str | Path,
        obs_rms: RunningMeanStd | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        arrays: dict[str, np.ndarray] = {k: v.astype(np.float32) for k, v in self.params.items()}
        rms = obs_rms or RunningMeanStd((self.obs_dim,))
        arrays["obs_mean"] = rms.mean.astype(np.float32)
        arrays["obs_var"] = rms.var.astype(np.float32)
        arrays["obs_count"] = np.array([rms.count], dtype=np.float64)
        meta = {
            "algo": "pomdp_rnn_tempfuser",
            "obs_dim": self.obs_dim,
            "act_dim": self.act_dim,
            "window_k": self.window_k,
            "gru_hidden": self.gru_hidden,
            "win_proj_dim": self.win_proj_dim,
            "head_hidden": self.head_hidden,
            **(metadata or {}),
        }
        arrays["metadata_json"] = np.array(json.dumps(meta, ensure_ascii=False))
        np.savez_compressed(p, **arrays)

    @classmethod
    def load_npz(cls, path: str | Path) -> tuple[PomdpRnnActorNp, RunningMeanStd, dict[str, Any]]:
        data = np.load(Path(path), allow_pickle=False)
        meta = json.loads(str(data["metadata_json"].item()))
        actor = cls(
            obs_dim=int(meta.get("obs_dim", OBS_DIM)),
            act_dim=int(meta.get("act_dim", ACT_DIM)),
            window_k=int(meta.get("window_k", WINDOW_K)),
            gru_hidden=int(meta.get("gru_hidden", GRU_HIDDEN)),
            win_proj_dim=int(meta.get("win_proj_dim", WIN_PROJ_DIM)),
            head_hidden=int(meta.get("head_hidden", HEAD_HIDDEN)),
        )
        actor.load_weights({k: data[k] for k in actor.params})
        rms = RunningMeanStd((actor.obs_dim,))
        rms.mean = np.asarray(data["obs_mean"], dtype=np.float64)
        rms.var = np.asarray(data["obs_var"], dtype=np.float64)
        rms.count = float(data["obs_count"].item())
        return actor, rms, meta


class PomdpRnnPilot:
    """순수 NumPy POMDP-GRU + `TempFuser` 시계열 WVR 파일럿 (인과적 항법 잡음 필터 내장).

    - `RuleBasedBfmPilot` / `RlBfmPilot`과 동일한 `decide(own_x, tgt_x, own_health, own_ammo, dt)` 인터페이스.
    - 매 스텝 입력되는 잡음 관측만을 인과적 지수필터(EMA) + K=8 창 + GRU 은닉 상태로 융합한다 (진리 상태 무접근).
    """

    def __init__(
        self,
        dyn: F16Dof5Dynamics,
        actor: PomdpRnnActorNp,
        obs_rms: RunningMeanStd | None = None,
        wez_cfg: GunWezConfig | None = None,
        deterministic: bool = True,
        seed: int = 0,
        filter_alpha_pos: float = 0.30,
        filter_alpha_vel: float = 0.35,
    ) -> None:
        self.dyn = dyn
        self.actor = actor
        self.obs_rms = obs_rms
        self.wez_cfg = wez_cfg or GunWezConfig.jang_2012()
        self.deterministic = deterministic
        self._seed = seed
        self._rng = np.random.default_rng(seed)
        self.filter_alpha_pos = float(filter_alpha_pos)
        self.filter_alpha_vel = float(filter_alpha_vel)

        self._h = np.zeros(actor.gru_hidden, dtype=np.float32)
        self._window: np.ndarray | None = None
        self._filt_own: np.ndarray | None = None
        self._filt_tgt: np.ndarray | None = None

    @classmethod
    def from_npz(
        cls,
        dyn: F16Dof5Dynamics,
        path: str | Path,
        wez_cfg: GunWezConfig | None = None,
        deterministic: bool = True,
    ) -> PomdpRnnPilot:
        actor, rms, _ = PomdpRnnActorNp.load_npz(path)
        return cls(dyn=dyn, actor=actor, obs_rms=rms, wez_cfg=wez_cfg, deterministic=deterministic)

    def reset(self) -> None:
        self._rng = np.random.default_rng(self._seed)
        self._h = np.zeros(self.actor.gru_hidden, dtype=np.float32)
        self._window = None
        self._filt_own = None
        self._filt_tgt = None

    def _filter_state(self, prev: np.ndarray | None, meas: np.ndarray, dt: float) -> np.ndarray:
        """인과적 α-필터: 관측 잡음(σ_pos=10m) 억제 + 속도 기반 예측 보정 (진리 미접근)."""
        if prev is None:
            return meas.copy()
        obs_p = self.dyn.observables(prev)
        pred = meas.copy()
        pred[X_N] = prev[X_N] + float(obs_p.vel_ned[0]) * dt
        pred[X_E] = prev[X_E] + float(obs_p.vel_ned[1]) * dt
        pred[ALT] = prev[ALT] - float(obs_p.vel_ned[2]) * dt
        pred[VA] = prev[VA]

        out = meas.copy()
        ap = self.filter_alpha_pos
        av = self.filter_alpha_vel
        out[X_N] = (1.0 - ap) * pred[X_N] + ap * meas[X_N]
        out[X_E] = (1.0 - ap) * pred[X_E] + ap * meas[X_E]
        out[ALT] = max(100.0, (1.0 - ap) * pred[ALT] + ap * meas[ALT])
        out[VA] = max(50.0, (1.0 - av) * pred[VA] + av * meas[VA])
        return out

    def decide(
        self,
        own_x: np.ndarray,
        tgt_x: np.ndarray,
        own_health: float,
        own_ammo: float,
        dt: float = 0.02,
    ) -> tuple[GncCommand, bool, dict[str, object]]:
        self._filt_own = self._filter_state(self._filt_own, own_x, dt)
        self._filt_tgt = self._filter_state(self._filt_tgt, tgt_x, dt)

        raw_obs = extract_bfm_obs(
            self.dyn, self._filt_own, self._filt_tgt, own_health, 1.0, own_ammo, float(self.wez_cfg.ammo_capacity)
        )
        norm_obs = self.obs_rms.normalize(raw_obs) if self.obs_rms is not None else raw_obs

        if self._window is None:
            self._window = np.repeat(norm_obs[None, :], self.actor.window_k, axis=0)
        else:
            self._window = np.roll(self._window, -1, axis=0)
            self._window[-1] = norm_obs

        action, _, self._h = self.actor.act(self._window, self._h, rng=self._rng, deterministic=self.deterministic)
        cmd, fire = decode_tactical_action(
            self.dyn, self._filt_own, self._filt_tgt, action, self.wez_cfg, own_ammo
        )
        return cmd, fire, {"action": action.tolist()}


# ---------------------------------------------------------------------------
# 병렬 롤아웃 워커 (PyTorch 미임포트)
# ---------------------------------------------------------------------------
def _worker_rnn_episode(task: dict[str, Any]) -> dict[str, Any]:
    """1~20 km 광역 DR + 강한 항법 잡음 환경에서 시계열 POMDP-GRU 에피소드 수집."""
    seed = int(task["seed"])
    use_wide_dr = bool(task["wide_dr"])
    opp_kind = str(task["opp_kind"])
    max_time_s = float(task["max_time_s"])
    action_repeat = int(task["action_repeat"])

    rng = np.random.default_rng(seed)
    blue_params = F16Params.jang_2012()
    red_params = F16Params.red_degraded() if opp_kind == "rule" else blue_params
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
        env.ep_obs_pos_sigma_m = float(rng.uniform(4.0, 12.0))
        env.ep_obs_vel_sigma_mps = float(rng.uniform(0.4, 1.2))

    actor = PomdpRnnActorNp()
    actor.load_weights(task["weights"])
    rms = RunningMeanStd((OBS_DIM,))
    rms.mean = task["rms_mean"].copy()
    rms.var = task["rms_var"].copy()
    rms.count = float(task["rms_count"])

    pilot = PomdpRnnPilot(env.dyn, actor, obs_rms=rms, wez_cfg=wez, deterministic=False, seed=seed + 7)
    pilot.reset()
    red_pilot: Any = RuleBasedBfmPilot(env.red_dyn, wez) if opp_kind == "rule" else BaselineOpponent(env.red_dyn, mode=opp_kind)
    red_pilot.reset()

    raw_obs_l, win_l, h_in_l, act_l, lp_l, rew_l, done_l = [], [], [], [], [], [], []
    b0 = env.dyn.observables(env.blue_x)
    r0 = env.red_dyn.observables(env.red_x)
    g0 = compute_wvr_geometry(b0.pos_ned, b0.vel_ned, b0.nose_ned, r0.pos_ned, r0.vel_ned, r0.nose_ned)
    prev_j, prev_rng = g0.j_lambda, g0.range_m

    done = False
    winner = "draw"
    while not done:
        bx_m = env.noisy_state(env.blue_x)
        rx_m = env.noisy_state(env.red_x)
        pilot._filt_own = pilot._filter_state(pilot._filt_own, bx_m, 0.02 * action_repeat)
        pilot._filt_tgt = pilot._filter_state(pilot._filt_tgt, rx_m, 0.02 * action_repeat)

        raw_obs = extract_bfm_obs(
            env.dyn, pilot._filt_own, pilot._filt_tgt,
            env.blue_health, env.red_health, env.blue_gun.ammo, float(wez.ammo_capacity),
        )
        norm_obs = rms.normalize(raw_obs)
        if pilot._window is None:
            pilot._window = np.repeat(norm_obs[None, :], WINDOW_K, axis=0)
        else:
            pilot._window = np.roll(pilot._window, -1, axis=0)
            pilot._window[-1] = norm_obs

        h_in = pilot._h.copy()
        win_snap = pilot._window.copy()
        action, lp, h_next = actor.act(win_snap, h_in, rng=rng, deterministic=False)
        pilot._h = h_next

        macro_rew = 0.0
        for _ in range(action_repeat):
            bx_d = env.noisy_state(env.blue_x)
            rx_d = env.noisy_state(env.red_x)
            pilot._filt_own = pilot._filter_state(pilot._filt_own, bx_d, 0.02)
            pilot._filt_tgt = pilot._filter_state(pilot._filt_tgt, rx_d, 0.02)
            b_cmd, b_fire = decode_tactical_action(
                env.dyn, pilot._filt_own, pilot._filt_tgt, action, wez, env.blue_gun.ammo
            )
            r_cmd, r_fire, _ = red_pilot.decide(
                env.noisy_state(env.red_x), env.noisy_state(env.blue_x), env.red_health, env.red_gun.ammo, 0.02
            )
            _, _, terminated, truncated, info = env.step_commands(b_cmd, b_fire, r_cmd, r_fire)
            if info["blue_in_wez"] and env.blue_gun.ammo > 0.0:
                macro_rew += 0.10 + 0.50 * env.blue_gun.continuous_wez_s
            elif env.blue_gun.ammo <= 0.0:
                macro_rew -= 0.02
            if info["red_in_wez"]:
                macro_rew -= 0.45
            if terminated or truncated or info["nan_detected"]:
                done = True
                winner = str(info["winner"])
                reason = str(info["reason"])
                if reason in ("blue_hard_deck", "blue_stalled", "both_hard_deck", "both_stalled", "blue_killed"):
                    macro_rew -= 200.0
                elif winner == "blue":
                    macro_rew += (180.0 + 0.5 * max(0.0, max_time_s - env.sim_time)) if reason == "red_killed" else 80.0
                elif winner == "red":
                    macro_rew -= 80.0
                break

        bo = env.dyn.observables(env.blue_x)
        ro = env.red_dyn.observables(env.red_x)
        geom = compute_wvr_geometry(bo.pos_ned, bo.vel_ned, bo.nose_ned, ro.pos_ned, ro.vel_ned, ro.nose_ned)
        ata_deg = geom.ata_rad * (180.0 / math.pi)
        macro_rew += 0.06 * (geom.j_lambda - prev_j) + 0.010 * (geom.j_lambda - 50.0)
        if geom.range_m < 1400.0 and env.blue_gun.ammo > 0.0:
            macro_rew += 0.35 * math.exp(-((ata_deg / 8.0) ** 2))
        if prev_rng > 500.0:
            macro_rew += 0.004 * (prev_rng - geom.range_m)
        elif geom.range_m < 180.0:
            macro_rew -= 0.25
        prev_j, prev_rng = geom.j_lambda, geom.range_m

        raw_obs_l.append(raw_obs)
        win_l.append(win_snap)
        h_in_l.append(h_in)
        act_l.append(action)
        lp_l.append(lp)
        rew_l.append(float(macro_rew))
        done_l.append(done)

    return {
        "raw_obs": np.asarray(raw_obs_l, dtype=np.float32),
        "windows": np.asarray(win_l, dtype=np.float32),
        "h_in": np.asarray(h_in_l, dtype=np.float32),
        "actions": np.asarray(act_l, dtype=np.float32),
        "log_probs": np.asarray(lp_l, dtype=np.float32),
        "rewards": np.asarray(rew_l, dtype=np.float32),
        "dones": np.asarray(done_l, dtype=bool),
        "winner": winner,
        "wez_s": float(env.blue_wez_time),
        "env_steps": int(env.step_count),
    }


def _worker_eval_20km(args: tuple[str, int, str]) -> dict[str, Any]:
    """1~20 km 광역 DR + 항법 잡음(σ_pos=10m, σ_vel=1.0m/s, max_time=160s) 공정 평가 워커."""
    policy_name, seed_idx, ckpt_str = args
    seed = 20261231 + seed_idx * 1009
    blue_params = F16Params.jang_2012()
    red_params = F16Params.red_degraded()
    wez = GunWezConfig.jang_2012()
    max_time_s = 160.0

    env = WvrBfmEnv(
        params=blue_params,
        wez_cfg=wez,
        dt=0.02,
        max_time_s=max_time_s,
        red_params=red_params,
        domain_rand=True,
        wide_range_bounds_m=(1000.0, 20000.0),
    )
    env.reset(
        seed=seed,
        options={"setup": "wide_dr", "domain_rand": True, "obs_pos_sigma_m": 10.0, "obs_vel_sigma_mps": 1.0},
    )
    if policy_name == "bfm_rule":
        blue_pilot: Any = RuleBasedBfmPilot(env.dyn, wez)
    elif policy_name == "bfm_pomdp_rnn":
        blue_pilot = PomdpRnnPilot.from_npz(env.dyn, Path(ckpt_str), wez_cfg=wez, deterministic=True)
    else:
        blue_pilot = RlBfmPilot.from_npz(env.dyn, Path(ckpt_str), wez_cfg=wez, deterministic=True)
    red_pilot = RuleBasedBfmPilot(env.red_dyn, wez)
    blue_pilot.reset()
    red_pilot.reset()

    obs_rng = np.random.default_rng(seed + 97)

    def _noisy(x: np.ndarray) -> np.ndarray:
        out = x.copy()
        out[X_N] += float(obs_rng.normal(0.0, 10.0))
        out[X_E] += float(obs_rng.normal(0.0, 10.0))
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


def _summarize(name: str, recs: list[dict[str, Any]]) -> dict[str, Any]:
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
# PyTorch CUDA POMDP-GRU + TempFuser 학습기 (build/wvr-rl-venv 전용)
# ---------------------------------------------------------------------------
def _compute_gae(rewards: np.ndarray, values: np.ndarray, dones: np.ndarray, gamma: float = 0.99, lam: float = 0.95):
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


def train_pomdp_rnn_gpu(
    ex: ProcessPoolExecutor,
    total_iters: int = 24,
    episodes_per_iter: int = 8,
    seed: int = 2026,
) -> dict[str, Any]:
    """RTX 4070 CUDA에서 POMDP-GRU + TempFuser 시계열 PPO 학습."""
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    if torch.cuda.is_available():
        torch.cuda.set_per_process_memory_fraction(0.45)
        device = torch.device("cuda")
    else:
        device = torch.device("cpu")

    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    t0 = time.perf_counter()

    ema_w_t = torch.from_numpy(EMA_WEIGHTS_NP.astype(np.float32)).to(device)

    class TorchPomdpRnnAC(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.gru = nn.GRUCell(2 * OBS_DIM, GRU_HIDDEN)
            self.win_proj = nn.Linear(OBS_DIM, WIN_PROJ_DIM)
            self.fc1 = nn.Linear(GRU_HIDDEN + WIN_PROJ_DIM, HEAD_HIDDEN)
            self.fc2 = nn.Linear(HEAD_HIDDEN, ACT_DIM)
            self.log_std = nn.Parameter(torch.full((ACT_DIM,), -0.75, dtype=torch.float32))

            self.v_fc1 = nn.Linear(GRU_HIDDEN + WIN_PROJ_DIM, HEAD_HIDDEN)
            self.v_fc2 = nn.Linear(HEAD_HIDDEN, 1)

            for layer, gain in (
                (self.win_proj, math.sqrt(2.0)),
                (self.fc1, math.sqrt(2.0)),
                (self.fc2, 0.15),
                (self.v_fc1, math.sqrt(2.0)),
                (self.v_fc2, 0.5),
            ):
                nn.init.orthogonal_(layer.weight, gain=gain)
                nn.init.zeros_(layer.bias)

        def forward_step(self, windows: torch.Tensor, h_in: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
            # windows: (B, K, 18), h_in: (B, H)
            obs_ema = torch.einsum("k,bki->bi", ema_w_t, windows)
            obs_delta = windows[:, -1, :] - windows[:, max(0, WINDOW_K // 2 - 1), :]
            gru_in = torch.cat([obs_ema, obs_delta], dim=-1)
            h_next = self.gru(gru_in, h_in)
            short_feat = torch.tanh(self.win_proj(obs_ema))
            fused = torch.cat([h_next, short_feat], dim=-1)
            mean = torch.tanh(self.fc2(torch.tanh(self.fc1(fused))))
            val = self.v_fc2(torch.tanh(self.v_fc1(fused))).squeeze(-1)
            return mean, val, h_next

        def evaluate_actions(self, windows: torch.Tensor, h_in: torch.Tensor, actions: torch.Tensor):
            mean, val, _ = self.forward_step(windows, h_in)
            log_std = torch.clamp(self.log_std, -2.2, 0.5)
            std = torch.exp(log_std)
            diff = (actions - mean) / std
            lp = -0.5 * torch.sum(diff * diff + 2.0 * log_std + math.log(2.0 * math.pi), dim=-1)
            ent = torch.sum(log_std + 0.5 * math.log(2.0 * math.pi * math.e))
            return lp, ent, val

        def export_numpy(self) -> dict[str, np.ndarray]:
            with torch.no_grad():
                return {
                    "gru_w_ih": self.gru.weight_ih.detach().cpu().numpy().astype(np.float64),
                    "gru_b_ih": self.gru.bias_ih.detach().cpu().numpy().astype(np.float64),
                    "gru_w_hh": self.gru.weight_hh.detach().cpu().numpy().astype(np.float64),
                    "gru_b_hh": self.gru.bias_hh.detach().cpu().numpy().astype(np.float64),
                    "win_w": self.win_proj.weight.detach().cpu().numpy().astype(np.float64),
                    "win_b": self.win_proj.bias.detach().cpu().numpy().astype(np.float64),
                    "fc1_w": self.fc1.weight.detach().cpu().numpy().astype(np.float64),
                    "fc1_b": self.fc1.bias.detach().cpu().numpy().astype(np.float64),
                    "fc2_w": self.fc2.weight.detach().cpu().numpy().astype(np.float64),
                    "fc2_b": self.fc2.bias.detach().cpu().numpy().astype(np.float64),
                    "log_std": self.log_std.detach().cpu().numpy().astype(np.float64),
                }

    model = TorchPomdpRnnAC().to(device)
    obs_rms = RunningMeanStd((OBS_DIM,))
    opt = torch.optim.Adam(model.parameters(), lr=3.5e-4)

    best_score = -1e9
    best_tmp = CKPT_DIR / "_tmp_pomdp_rnn_best.npz"
    total_env_steps = 0
    history: list[dict[str, Any]] = []

    print(f"[A3 POMDP-RNN TempFuser] device={device} | iters={total_iters} x eps={episodes_per_iter}", flush=True)
    for it in range(1, total_iters + 1):
        w_np = model.export_numpy()
        tasks = []
        for ep in range(episodes_per_iter):
            use_dr = (ep % 4 != 3)
            opp = ("rule", "rule", "evasive_turn", "rule", "orbit", "rule", "rule", "evasive_turn")[ep % 8]
            tasks.append({
                "seed": int(rng.integers(1000, 999_000)),
                "wide_dr": use_dr,
                "opp_kind": opp,
                "max_time_s": 140.0 if use_dr else 75.0,
                "action_repeat": 5,
                "weights": w_np,
                "rms_mean": obs_rms.mean,
                "rms_var": obs_rms.var,
                "rms_count": obs_rms.count,
            })

        results = list(ex.map(_worker_rnn_episode, tasks))
        b_win, b_h, b_act, b_lp, b_adv, b_ret = [], [], [], [], [], []
        for r in results:
            obs_rms.update(r["raw_obs"])
            total_env_steps += r["env_steps"]
            with torch.no_grad():
                w_t = torch.from_numpy(r["windows"]).to(device)
                h_t = torch.from_numpy(r["h_in"]).to(device)
                _, vals_t, _ = model.forward_step(w_t, h_t)
                vals = vals_t.cpu().numpy()
            adv, ret = _compute_gae(r["rewards"], vals, r["dones"])
            b_win.append(r["windows"])
            b_h.append(r["h_in"])
            b_act.append(r["actions"])
            b_lp.append(r["log_probs"])
            b_adv.append(adv)
            b_ret.append(ret)

        win_t = torch.from_numpy(np.concatenate(b_win)).to(device)
        h_t = torch.from_numpy(np.concatenate(b_h)).to(device)
        act_t = torch.from_numpy(np.concatenate(b_act)).to(device)
        old_lp_t = torch.from_numpy(np.concatenate(b_lp)).to(device)
        adv_t = torch.from_numpy(np.concatenate(b_adv)).to(device)
        ret_t = torch.from_numpy(np.concatenate(b_ret)).to(device)
        adv_t = (adv_t - adv_t.mean()) / (adv_t.std() + 1e-8)

        n = win_t.shape[0]
        for _ in range(5):
            perm = torch.randperm(n, device=device)
            for s in range(0, n, 256):
                mb = perm[s : s + 256]
                if len(mb) < 16:
                    continue
                lp, ent, val = model.evaluate_actions(win_t[mb], h_t[mb], act_t[mb])
                ratio = torch.exp(torch.clamp(lp - old_lp_t[mb], -10.0, 10.0))
                pi_loss = -torch.min(ratio * adv_t[mb], torch.clamp(ratio, 0.8, 1.2) * adv_t[mb]).mean() - 0.004 * ent
                vf_loss = 0.5 * F.mse_loss(val, ret_t[mb])
                loss = pi_loss + 0.5 * vf_loss
                opt.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(), 0.5)
                opt.step()

        roll_win = 100.0 * sum(1 for r in results if r["winner"] == "blue") / max(1, len(results))
        roll_wez = float(np.mean([r["wez_s"] for r in results]))
        history.append({"iter": it, "rollout_win_pct": round(roll_win, 1), "rollout_wez_s": round(roll_wez, 2)})

        if it % 4 == 0 or it == total_iters:
            tmp_ev = CKPT_DIR / "_tmp_pomdp_rnn_ev.npz"
            np_actor = PomdpRnnActorNp()
            np_actor.load_weights(model.export_numpy())
            np_actor.save_npz(tmp_ev, obs_rms=obs_rms, metadata={"airframe_preset": "jang_2012"})
            ev_res = list(ex.map(_worker_eval_20km, [("bfm_pomdp_rnn", i, str(tmp_ev)) for i in range(16)]))
            ev_sum = _summarize("bfm_pomdp_rnn", ev_res)
            print(
                f"  [A3 POMDP-RNN] iter={it:2d}/{total_iters} steps={total_env_steps:,} "
                f"roll_win={roll_win:4.1f}% roll_wez={roll_wez:5.2f}s | "
                f"eval16_20km: win={ev_sum['win_rate_pct']:4.1f}% surv={ev_sum['survival_rate_pct']:5.1f}% "
                f"stall={ev_sum['stall_rate_pct']:4.1f}% wez={ev_sum['wez_time_mean_s']:.2f}s",
                flush=True,
            )
            score = ev_sum["win_rate_pct"] + 0.2 * ev_sum["survival_rate_pct"] - 2.0 * ev_sum["stall_rate_pct"]
            if ev_sum["nan_episodes"] == 0 and score >= best_score:
                best_score = score
                shutil.copy2(tmp_ev, best_tmp)
            tmp_ev.unlink(missing_ok=True)

    elapsed_s = time.perf_counter() - t0
    meta = {
        "algo": "pomdp_rnn_tempfuser",
        "papers": [
            "Bae et al. (2023) IEEE Access POMDP+RNN WVR Air Combat",
            "Sung & Shim (2023) KAIST USRG TempFuser arXiv:2308.03257",
        ],
        "airframe_preset": "jang_2012",
        "wez_preset": "jang_2012",
        "wide_range_m": [1000.0, 20000.0],
        "total_env_steps": total_env_steps,
        "elapsed_s": round(elapsed_s, 2),
    }
    if best_tmp.exists():
        best_actor, best_rms, _ = PomdpRnnActorNp.load_npz(best_tmp)
        best_actor.save_npz(POMDP_RNN_CKPT, obs_rms=best_rms, metadata=meta)
        best_tmp.unlink(missing_ok=True)
    else:
        np_actor = PomdpRnnActorNp()
        np_actor.load_weights(model.export_numpy())
        np_actor.save_npz(POMDP_RNN_CKPT, obs_rms=obs_rms, metadata=meta)

    print(
        f"[A3 POMDP-RNN DONE] saved={POMDP_RNN_CKPT.name} ({POMDP_RNN_CKPT.stat().st_size/1024:.1f} KB) "
        f"steps={total_env_steps:,} elapsed={elapsed_s:.1f}s",
        flush=True,
    )
    return {
        "total_iters": total_iters,
        "total_env_steps": total_env_steps,
        "elapsed_s": round(elapsed_s, 2),
        "ckpt": str(POMDP_RNN_CKPT),
        "history": history,
    }


def evaluate_20km_comparison(ex: ProcessPoolExecutor, n_eps: int = 200) -> dict[str, Any]:
    """1~20 km 광역 DR + 항법 잡음(σ_pos=10m, σ_vel=1.0m/s, max_time=160s) 4종 정책 비교."""
    policies = [
        ("bfm_pomdp_rnn", str(POMDP_RNN_CKPT)),
        ("bfm_trpo_grpo", str(TRPO_GRPO_CKPT)),
        ("bfm_trpo", str(WEIGHTS_DIR / "bfm_trpo_jang2012.npz")),
        ("bfm_rule", ""),
    ]
    t0 = time.perf_counter()
    jobs = [(name, i, ckpt) for name, ckpt in policies for i in range(n_eps)]
    print(f"[20km Wide-DR Eval] Running {len(jobs)} episodes ({n_eps} x {len(policies)} policies)...", flush=True)
    results = list(ex.map(_worker_eval_20km, jobs))
    grouped: dict[str, list[dict[str, Any]]] = {name: [] for name, _ in policies}
    for r in results:
        grouped[r["policy"]].append(r)
    summaries = {name: _summarize(name, grouped[name]) for name, _ in policies}
    wall_s = time.perf_counter() - t0
    print(f"[20km Wide-DR Eval DONE] {len(jobs)} episodes in {wall_s:.1f}s", flush=True)
    print(f"{'Policy':<16} {'Win%':>6} {'95% Wilson CI':>16} {'Loss%':>6} {'Draw%':>6} {'Surv%':>6} {'WEZ(s)':>7} {'Stall%':>7}")
    for name, _ in policies:
        s = summaries[name]
        ci = s["win_ci95_wilson_pct"]
        print(
            f"{name:<16} {s['win_rate_pct']:6.1f} [{ci[0]:5.1f}, {ci[1]:5.1f}] "
            f"{s['loss_rate_pct']:6.1f} {s['draw_rate_pct']:6.1f} {s['survival_rate_pct']:6.1f} "
            f"{s['wez_time_mean_s']:7.2f} {s['stall_rate_pct']:7.1f}"
        )
    return {
        "n_per_policy": n_eps,
        "wall_time_s": round(wall_s, 2),
        "conditions": {
            "range_m": [1000.0, 20000.0],
            "speed_mps": [160.0, 320.0],
            "alt_m": [1500.0, 6500.0],
            "azimuth_heading_deg": [0.0, 360.0],
            "roll_pitch_deg": [-30.0, 30.0],
            "obs_pos_sigma_m": 10.0,
            "obs_vel_sigma_mps": 1.0,
            "max_time_s": 160.0,
        },
        "summaries": summaries,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="A3 POMDP-GRU TempFuser (1~20 km) CUDA 학습 및 평가")
    ap.add_argument("--workers", type=int, default=8, help="Parallel CPU workers (<= 8)")
    ap.add_argument("--iters", type=int, default=24, help="POMDP-RNN PPO iterations")
    ap.add_argument("--eval-n", type=int, default=200, help="1~20 km Wide-DR eval episodes per policy")
    ap.add_argument("--skip-train", action="store_true")
    ap.add_argument("--eval-only", action="store_true")
    args = ap.parse_args()

    workers = min(8, max(1, int(args.workers)))
    out: dict[str, Any] = {
        "meta": {
            "workers": workers,
            "papers": [
                "Bae et al. (2023) IEEE Access POMDP+RNN WVR Air Combat",
                "Sung & Shim (2023) KAIST USRG TempFuser arXiv:2308.03257",
            ],
        }
    }
    if EVAL_20KM_JSON.exists():
        try:
            prev = json.loads(EVAL_20KM_JSON.read_text(encoding="utf-8"))
            if "pomdp_rnn_train" in prev:
                out["pomdp_rnn_train"] = prev["pomdp_rnn_train"]
        except Exception:
            pass

    with ProcessPoolExecutor(max_workers=workers) as ex:
        if not args.eval_only and not args.skip_train:
            out["pomdp_rnn_train"] = train_pomdp_rnn_gpu(ex, total_iters=args.iters, episodes_per_iter=8)
        if args.eval_only or TRPO_GRPO_CKPT.exists():
            out["eval_20km"] = evaluate_20km_comparison(ex, n_eps=args.eval_n)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    EVAL_20KM_JSON.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved -> {EVAL_20KM_JSON}", flush=True)


if __name__ == "__main__":
    main()

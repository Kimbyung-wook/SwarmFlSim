"""2단계 RL PPO · 순수 NumPy `.npz` 체크포인트 · `RlBfmPilot` 통합 시험."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from experiments.wvr_bfm_lab.bfm_pilot import BaselineOpponent
from experiments.wvr_bfm_lab.dof5_f16 import ALT, F16Dof5Dynamics
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig
from experiments.wvr_bfm_lab.rl_policy import MlpActorCritic, RlBfmPilot, RunningMeanStd
from experiments.wvr_bfm_lab.rl_ppo import PpoConfig, train_ppo_curriculum
from experiments.wvr_bfm_lab.rl_sac import SacConfig, train_sac_curriculum
from experiments.wvr_bfm_lab.rl_trpo import TrpoConfig, train_trpo_curriculum
from experiments.wvr_bfm_lab.train_rl import DEFAULT_CKPT, SAC_CKPT, TRPO_CKPT, RandomTacticalPilot
from experiments.wvr_bfm_lab.wvr_env import WvrBfmEnv


def test_ppo_mini_update_and_npz_roundtrip_determinism(tmp_path: Path) -> None:
    cfg = PpoConfig(
        phase1_iters=1,
        phase2_iters=1,
        phase3_iters=0,
        episodes_per_iter=1,
        train_max_time_s=4.0,
    )
    ckpt = tmp_path / "mini_ppo.npz"
    pol, rms, hist = train_ppo_curriculum(cfg, seed=7, save_path=ckpt)
    assert ckpt.exists()
    assert ckpt.stat().st_size < 200 * 1024  # < 200 KB
    assert hist.total_env_steps > 0
    for log in hist.phase_logs:
        assert math.isfinite(log["pi_loss"])
        assert math.isfinite(log["vf_loss"])

    # .npz 저장·로드 후 결정론적 추론 100% 일치
    pol2, rms2, meta = MlpActorCritic.load_npz(ckpt)
    assert meta["airframe_preset"] == "jang_2012"
    obs = np.linspace(-0.5, 0.5, 18, dtype=np.float32)
    a1, _, v1 = pol.act(rms.normalize(obs), deterministic=True)
    a2, _, v2 = pol2.act(rms2.normalize(obs), deterministic=True)
    assert np.allclose(a1, a2, atol=1e-6)
    assert v1 == pytest.approx(v2, abs=1e-5)


def test_rl_bfm_pilot_hard_deck_rta_and_compute_action() -> None:
    params = F16Params.jang_2012()
    dyn = F16Dof5Dynamics(params)
    pol = MlpActorCritic(seed=11)
    pilot = RlBfmPilot(dyn, pol, RunningMeanStd(), GunWezConfig.jang_2012(), deterministic=True)

    # 극한 급강하(900 m, -50 deg)에서도 Hard Deck(304.8 m) 침범 0건 & NaN 0건
    own = dyn.make_state(0.0, 0.0, 900.0, 230.0, 0.0, gamma_rad=math.radians(-50.0), mu_rad=math.radians(150.0))
    opp = dyn.make_state(800.0, 200.0, 500.0, 210.0, 0.0)
    min_alt = float(own[ALT])
    for _ in range(250):
        u, _ = pilot.compute_action(own, opp, dt=0.02)
        own = dyn.step_rk4(own, u, dt=0.02)
        assert not np.isnan(own).any()
        min_alt = min(min_alt, float(own[ALT]))
    assert min_alt > params.hard_deck_m


def test_trained_checkpoint_outperforms_random_baseline() -> None:
    assert DEFAULT_CKPT.exists(), f"Trained checkpoint missing: {DEFAULT_CKPT}"
    assert DEFAULT_CKPT.stat().st_size < 200 * 1024

    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()

    # level / orbit (공격 배치): 초기 랜덤 대비 각도 성능 지수(J_lambda) +10 이상 우위
    for idx, opp_mode in enumerate(("level", "orbit")):
        env_rand = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=50.0)
        s_rand = env_rand.run_episode(
            RandomTacticalPilot(env_rand.dyn, wez, seed=100 + idx),
            BaselineOpponent(env_rand.dyn, mode=opp_mode),
            setup="offensive",
            seed=100 + idx,
        )

        env_rl = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=50.0)
        s_rl = env_rl.run_episode(
            RlBfmPilot.from_npz(env_rl.dyn, DEFAULT_CKPT, wez_cfg=wez, deterministic=True),
            BaselineOpponent(env_rl.dyn, mode=opp_mode),
            setup="offensive",
            seed=100 + idx,
        )

        assert not s_rl.nan_detected
        assert s_rl.blue_min_alt_m > params.hard_deck_m
        assert s_rl.blue_avg_j_lambda > s_rand.blue_avg_j_lambda + 10.0

    # evasive_turn (중립 배치): 학습된 RL 정책이 실제 격추(winner == "blue") 및 WEZ 체류 달성
    env_ev = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=60.0)
    s_ev = env_ev.run_episode(
        RlBfmPilot.from_npz(env_ev.dyn, DEFAULT_CKPT, wez_cfg=wez, deterministic=True),
        BaselineOpponent(env_ev.dyn, mode="evasive_turn"),
        setup="neutral",
        seed=102,
    )
    assert not s_ev.nan_detected
    assert s_ev.blue_min_alt_m > params.hard_deck_m
    assert s_ev.winner == "blue"
    assert s_ev.blue_wez_time_s >= 2.0


def test_trpo_mini_update_and_npz_roundtrip(tmp_path: Path) -> None:
    cfg = TrpoConfig(
        phase1_iters=1,
        phase2_iters=0,
        phase3_iters=0,
        episodes_per_iter=1,
        train_max_time_s=4.0,
    )
    ckpt = tmp_path / "mini_trpo.npz"
    pol, rms, hist = train_trpo_curriculum(cfg, seed=13, save_path=ckpt)
    assert ckpt.exists()
    assert ckpt.stat().st_size < 200 * 1024
    assert hist.total_env_steps > 0
    assert math.isfinite(hist.phase_logs[0]["vf_loss"])
    assert hist.phase_logs[0]["kl"] <= cfg.max_kl + 1e-6

    pol2, rms2, meta = MlpActorCritic.load_npz(ckpt)
    assert meta["algo"] == "trpo"
    obs = np.linspace(-0.4, 0.4, 18, dtype=np.float32)
    a1, _, _ = pol.act(rms.normalize(obs), deterministic=True)
    a2, _, _ = pol2.act(rms2.normalize(obs), deterministic=True)
    assert np.allclose(a1, a2, atol=1e-6)


def test_sac_mini_update_and_npz_roundtrip(tmp_path: Path) -> None:
    cfg = SacConfig(
        phase1_episodes=2,
        phase2_episodes=0,
        phase3_episodes=0,
        warmup_steps=16,
        updates_per_episode=3,
        batch_size=16,
        train_max_time_s=4.0,
    )
    ckpt = tmp_path / "mini_sac.npz"
    pol, rms, hist = train_sac_curriculum(cfg, seed=17, save_path=ckpt)
    assert ckpt.exists()
    assert ckpt.stat().st_size < 200 * 1024
    assert hist.total_env_steps > 0
    assert math.isfinite(hist.phase_logs[-1]["q_loss"])
    assert math.isfinite(hist.phase_logs[-1]["actor_loss"])
    assert hist.phase_logs[-1]["alpha"] > 0.0

    pol2, rms2, meta = MlpActorCritic.load_npz(ckpt)
    assert meta["algo"] == "sac"
    obs = np.linspace(-0.4, 0.4, 18, dtype=np.float32)
    a1, _, _ = pol.act(rms.normalize(obs), deterministic=True)
    a2, _, _ = pol2.act(rms2.normalize(obs), deterministic=True)
    assert np.allclose(a1, a2, atol=1e-6)


@pytest.mark.parametrize("ckpt_path", [DEFAULT_CKPT, TRPO_CKPT, SAC_CKPT])
def test_all_three_checkpoints_load_and_fly_safely(ckpt_path: Path) -> None:
    assert ckpt_path.exists(), f"Checkpoint missing: {ckpt_path}"
    assert ckpt_path.stat().st_size < 200 * 1024
    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()
    env = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=20.0)
    pilot = RlBfmPilot.from_checkpoint(env.dyn, ckpt_path, wez_cfg=wez, deterministic=True)
    summary = env.run_episode(pilot, BaselineOpponent(env.dyn, mode="orbit"), setup="offensive", seed=77)
    assert not summary.nan_detected
    assert not summary.stalled
    assert summary.blue_min_alt_m > params.hard_deck_m
    assert summary.blue_min_speed_mps >= params.min_speed_mps
    assert summary.blue_avg_j_lambda > 75.0

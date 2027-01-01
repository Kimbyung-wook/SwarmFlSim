"""2순위 IQL(Expectile + AWR) 및 GRPO(그룹 상대 정규화 이득 + KL 페널티) 단위 시험.

루트 `.venv`(PyTorch 미설치)에서 100% 통과해야 한다.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from experiments.wvr_bfm_lab.bfm_pilot import BaselineOpponent, RuleBasedBfmPilot
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gnc_5dof import F16GncController
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig
from experiments.wvr_bfm_lab.rl_policy import ACT_DIM, OBS_DIM, MlpActorCritic, RlBfmPilot, RunningMeanStd
from experiments.wvr_bfm_lab.train_iql_grpo_wvr import (
    IQL_CKPT,
    IQL_GRPO_CKPT,
    awr_weights_np,
    expectile_loss_np,
    gaussian_kl_np,
    grpo_group_advantages,
    inverse_tactical_action,
)
from experiments.wvr_bfm_lab.wvr_env import WvrBfmEnv


def test_iql_expectile_loss_asymmetry() -> None:
    """IQL Expectile 회귀(τ=0.7)는 양(+)의 오차에 0.7, 음(-)의 오차에 0.3 가중치를 부여한다."""
    pos_loss = expectile_loss_np(np.array([2.0, 2.0]), tau=0.7)
    neg_loss = expectile_loss_np(np.array([-2.0, -2.0]), tau=0.7)
    assert pos_loss == pytest.approx(0.7 * 4.0, abs=1e-9)
    assert neg_loss == pytest.approx(0.3 * 4.0, abs=1e-9)
    assert pos_loss > neg_loss


def test_iql_awr_weights_monotonic_and_clipped() -> None:
    """AWR 가중치 exp(β(Q - V))는 이득에 대해 단조 증가하며 max_weight로 상한 클리핑된다."""
    q = np.array([-2.0, 0.0, 1.0, 50.0])
    v = np.zeros_like(q)
    w = awr_weights_np(q, v, beta=3.0, max_weight=100.0)
    assert np.all(np.diff(w) >= 0.0)
    assert w[0] < 1.0
    assert w[1] == pytest.approx(1.0, abs=1e-9)
    assert w[2] == pytest.approx(math.exp(3.0), rel=1e-6)
    assert w[3] == pytest.approx(100.0, abs=1e-9)


def test_grpo_group_relative_advantages_zero_mean_unit_var() -> None:
    """GRPO 그룹 상대 이득 Â_i = (R_i - μ_G)/(σ_G + 1e-6)은 평균 0, 분산 ≈ 1로 정규화된다."""
    returns = np.array([200.0, -200.0, 15.0, 40.0, 210.0, -180.0, 5.0, 25.0])
    adv = grpo_group_advantages(returns, eps=1e-6)
    assert adv.shape == (8,)
    assert float(np.mean(adv)) == pytest.approx(0.0, abs=1e-6)
    assert float(np.var(adv)) == pytest.approx(1.0, abs=1e-4)
    # 최고 수익 롤아웃이 최고 이득, 최저 수익 롤아웃이 최저 이득
    assert int(np.argmax(adv)) == int(np.argmax(returns))
    assert int(np.argmin(adv)) == int(np.argmin(returns))


def test_grpo_gaussian_kl_nonnegative_and_zero_when_identical() -> None:
    """대각 가우시안 KL 발산 D_KL(π_θ || π_ref)는 동일 정책에서 0, 이동 시 양수다."""
    mean_ref = np.zeros((16, ACT_DIM), dtype=np.float64)
    ls_ref = np.full(ACT_DIM, -0.8, dtype=np.float64)
    assert gaussian_kl_np(mean_ref, ls_ref, mean_ref, ls_ref) == pytest.approx(0.0, abs=1e-12)
    kl_shifted = gaussian_kl_np(mean_ref + 0.25, ls_ref + 0.1, mean_ref, ls_ref)
    assert kl_shifted > 0.0
    assert math.isfinite(kl_shifted)


def test_inverse_tactical_action_bounds_and_finite() -> None:
    """RuleBasedBfmPilot 명령의 전술 행동 4D 역매핑은 [-1, 1]^4 유한 벡터를 반환한다."""
    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()
    env = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=30.0, domain_rand=True)
    env.reset(seed=101, options={"setup": "wide_dr", "domain_rand": True})
    pilot = RuleBasedBfmPilot(env.dyn, wez)
    gnc = F16GncController(env.dyn, rta_enabled=True)
    cmd, _, _ = pilot.decide(env.blue_x, env.red_x, 1.0, 511.0, 0.02)
    act = inverse_tactical_action(env.dyn, gnc, env.blue_x, env.red_x, cmd, 0.02)
    assert act.shape == (ACT_DIM,)
    assert np.all(np.isfinite(act))
    assert np.all(act >= -1.0) and np.all(act <= 1.0)


def test_iql_grpo_npz_roundtrip_with_rl_bfm_pilot(tmp_path: Path) -> None:
    """순수 NumPy `.npz` 저장·로드 및 `RlBfmPilot` 추론 호환성을 검증한다."""
    pol = MlpActorCritic(obs_dim=OBS_DIM, act_dim=ACT_DIM, hidden=64, seed=21)
    rms = RunningMeanStd((OBS_DIM,))
    rms.update(np.random.default_rng(21).normal(0.0, 0.4, size=(32, OBS_DIM)))
    ckpt = tmp_path / "dummy_iql_grpo.npz"
    pol.save_npz(ckpt, obs_rms=rms, metadata={"algo": "iql_grpo", "airframe_preset": "jang_2012"})
    assert ckpt.stat().st_size < 200 * 1024

    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()
    env = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=10.0)
    pilot = RlBfmPilot.from_npz(env.dyn, ckpt, wez_cfg=wez, deterministic=True)
    summary = env.run_episode(pilot, BaselineOpponent(env.dyn, mode="orbit"), setup="offensive", seed=77)
    assert not summary.nan_detected
    assert summary.blue_min_alt_m > params.hard_deck_m


@pytest.mark.parametrize("ckpt_path", [IQL_CKPT, IQL_GRPO_CKPT])
def test_trained_iql_and_grpo_checkpoints_fly_safely(ckpt_path: Path) -> None:
    """학습된 IQL 및 IQL+GRPO `.npz` 체크포인트 존재, < 200 KB, 순수 NumPy 안전 추론 검증."""
    if not ckpt_path.exists():
        pytest.skip(f"Checkpoint not yet generated: {ckpt_path}")
    assert ckpt_path.stat().st_size < 200 * 1024
    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()
    env = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=25.0, domain_rand=True)
    pilot = RlBfmPilot.from_npz(env.dyn, ckpt_path, wez_cfg=wez, deterministic=True)
    summary = env.run_episode(pilot, RuleBasedBfmPilot(env.dyn, wez), setup="wide_dr", seed=88)
    assert not summary.nan_detected
    assert summary.blue_min_alt_m > params.hard_deck_m
    assert summary.blue_min_speed_mps >= params.min_speed_mps

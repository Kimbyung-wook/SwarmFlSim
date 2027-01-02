"""워크스트림 3 — A3 POMDP-GRU / `TempFuser` 시계열 정책 및 1~20 km 환경 단위 시험.

루트 `.venv`(PyTorch 미설치)에서 100% 통과해야 한다.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from experiments.wvr_bfm_lab.bfm_pilot import RuleBasedBfmPilot
from experiments.wvr_bfm_lab.dof5_f16 import ALT, F16Dof5Dynamics, VA, X_E, X_N
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig
from experiments.wvr_bfm_lab.multi_wvr_env import MultiWvrBfmEnv
from experiments.wvr_bfm_lab.rl_policy import OBS_DIM, RunningMeanStd
from experiments.wvr_bfm_lab.train_pomdp_rnn_wvr import (
    GRU_HIDDEN,
    POMDP_RNN_CKPT,
    TRPO_GRPO_CKPT,
    WINDOW_K,
    PomdpRnnActorNp,
    PomdpRnnPilot,
    compute_tempfuser_features_np,
)
from experiments.wvr_bfm_lab.wvr_env import WvrBfmEnv


def test_wvr_env_wide_dr_1_to_20km_reset_and_backward_compat() -> None:
    """domain_rand=True 시 1~20 km 범위 초기화 및 기본 max_time_s=160s, False 시 기존 호환 유지."""
    env_std = WvrBfmEnv()
    assert env_std.max_time_s == pytest.approx(90.0)
    env_std.reset(seed=7, options={"setup": "offensive"})
    d_std = float(np.linalg.norm(env_std.red_x[:2] - env_std.blue_x[:2]))
    assert 1000.0 <= d_std <= 2000.0

    env_wide = WvrBfmEnv(domain_rand=True)
    assert env_wide.max_time_s == pytest.approx(160.0)
    dists = []
    for s in range(40):
        env_wide.reset(seed=100 + s)
        d = float(np.linalg.norm(env_wide.red_x[:2] - env_wide.blue_x[:2]))
        assert 1000.0 - 1e-6 <= d <= 20000.0 + 1e-6
        assert 1500.0 <= float(env_wide.blue_x[ALT]) <= 6500.0
        assert 160.0 <= float(env_wide.blue_x[VA]) <= 320.0
        dists.append(d)
    assert max(dists) > 12000.0

    env_multi = MultiWvrBfmEnv(n_blue=2, n_red=2, domain_rand=True)
    assert env_multi.max_time_s == pytest.approx(160.0)
    env_multi.reset(seed=42)
    b_ctr = np.mean([x[:2] for x in env_multi.blue_x], axis=0)
    r_ctr = np.mean([x[:2] for x in env_multi.red_x], axis=0)
    d_m = float(np.linalg.norm(r_ctr - b_ctr))
    assert 800.0 <= d_m <= 21000.0


def test_pomdp_rnn_gru_window_npz_roundtrip_under_1e5(tmp_path: Path) -> None:
    """순수 NumPy GRU + K=8 Window `.npz` 저장·복원 왕복 추론 오차 < 1e-5 검증."""
    actor = PomdpRnnActorNp(seed=17)
    rms = RunningMeanStd((OBS_DIM,))
    rng = np.random.default_rng(17)
    rms.update(rng.normal(0.0, 0.5, size=(64, OBS_DIM)))

    ckpt = tmp_path / "pomdp_rnn_test.npz"
    actor.save_npz(ckpt, obs_rms=rms, metadata={"airframe_preset": "jang_2012"})
    assert ckpt.stat().st_size < 150 * 1024

    actor2, rms2, meta = PomdpRnnActorNp.load_npz(ckpt)
    assert meta["algo"] == "pomdp_rnn_tempfuser"

    h1 = np.zeros(GRU_HIDDEN, dtype=np.float32)
    h2 = np.zeros(GRU_HIDDEN, dtype=np.float32)
    win = np.zeros((WINDOW_K, OBS_DIM), dtype=np.float32)
    for step in range(12):
        raw = rng.normal(0.0, 0.4, size=OBS_DIM).astype(np.float32)
        n1 = rms.normalize(raw)
        n2 = rms2.normalize(raw)
        win = np.roll(win, -1, axis=0)
        win[-1] = n1
        a1, _, h1 = actor.act(win, h1, deterministic=True)
        win2 = win.copy()
        win2[-1] = n2
        a2, _, h2 = actor2.act(win2, h2, deterministic=True)
        assert np.allclose(a1, a2, atol=1e-5)
        assert np.allclose(h1, h2, atol=1e-5)


def test_pomdp_rnn_noise_filtering_stability() -> None:
    """인과적 α-필터 + TempFuser 창이 σ_pos=10m 가우시안 관측 잡음 분산을 유의미하게 억제한다."""
    params = F16Params.jang_2012()
    dyn = F16Dof5Dynamics(params)
    pilot = PomdpRnnPilot(dyn, PomdpRnnActorNp(seed=5), RunningMeanStd((OBS_DIM,)), deterministic=True)
    pilot.reset()

    rng = np.random.default_rng(123)
    true_own = dyn.make_state(0.0, 0.0, 3000.0, 220.0, 0.0)
    true_tgt = dyn.make_state(800.0, 0.0, 3000.0, 220.0, 0.0)

    raw_errs, filt_errs = [], []
    for step in range(100):
        true_own[X_N] = 220.0 * 0.02 * step
        true_tgt[X_N] = 800.0 + 220.0 * 0.02 * step
        noisy_own = true_own.copy()
        noisy_tgt = true_tgt.copy()
        for st in (noisy_own, noisy_tgt):
            st[X_N] += float(rng.normal(0.0, 10.0))
            st[X_E] += float(rng.normal(0.0, 10.0))
            st[ALT] += float(rng.normal(0.0, 10.0))
            st[VA] += float(rng.normal(0.0, 1.0))
        pilot.decide(noisy_own, noisy_tgt, 1.0, 511.0, 0.02)
        raw_errs.append(float(np.linalg.norm(noisy_tgt[:2] - true_tgt[:2])))
        filt_errs.append(float(np.linalg.norm(pilot._filt_tgt[:2] - true_tgt[:2])))

    # 인과적 필터링 후 위치 오차 평균이 원시 잡음 대비 30% 이상 감소
    assert float(np.mean(filt_errs[15:])) < 0.70 * float(np.mean(raw_errs[15:]))

    # TempFuser 창 특징 유한성 확인
    ema, gru_in = compute_tempfuser_features_np(pilot._window)
    assert ema.shape == (OBS_DIM,)
    assert gru_in.shape == (2 * OBS_DIM,)
    assert np.all(np.isfinite(gru_in))


def test_trained_pomdp_rnn_checkpoint_flies_safely_in_20km_noisy_env() -> None:
    """학습된 POMDP-RNN 체크포인트가 1~20 km + 잡음 환경에서 NaN/실속 없이 안전 비행한다."""
    if not POMDP_RNN_CKPT.exists():
        pytest.skip(f"Checkpoint not yet generated: {POMDP_RNN_CKPT}")
    assert POMDP_RNN_CKPT.stat().st_size < 150 * 1024
    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()
    env = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=30.0, domain_rand=True)
    pilot = PomdpRnnPilot.from_npz(env.dyn, POMDP_RNN_CKPT, wez_cfg=wez, deterministic=True)
    s = env.run_episode(pilot, RuleBasedBfmPilot(env.dyn, wez), setup="wide_dr", seed=77)
    assert not s.nan_detected
    assert s.blue_min_alt_m > params.hard_deck_m
    assert s.blue_min_speed_mps >= params.min_speed_mps

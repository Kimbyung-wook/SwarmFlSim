"""단위 시험: PyTorch GPU/CPU 벡터화 5-DoF 정합성, FastSAC(SimBa+C51), HAPPO+PSRO 리그."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import torch
import torch.nn.functional as F

from experiments.wvr_bfm_lab.dof5_f16 import F16Dof5Dynamics, euler_to_quat
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.train_fastsac_wvr import (
    DistributionalC51Critic,
    FastSacSimBaActor,
    NumpyFastSacPolicy,
    TorchRunningObsNorm,
    c51_project_distribution,
)
from experiments.wvr_bfm_lab.train_happo_psro import (
    AgentActor,
    PsroLeague,
    compute_happo_factor,
)
from experiments.wvr_bfm_lab.vec_dof5_gpu import TorchDof5Dynamics, VecWvrBfmEnvGpu


@pytest.mark.parametrize(
    "preset_fn",
    [F16Params.jang_2012, F16Params.fa18_radius, F16Params.f15_energy, F16Params.red_degraded],
)
def test_torch_dof5_matches_numpy_exact(preset_fn) -> None:
    """TorchDof5Dynamics(float64 & float32)가 기존 NumPy F16Dof5Dynamics와 수치 일치하는지 검증."""
    params = preset_fn()
    np_dyn = F16Dof5Dynamics(params)
    t_dyn64 = TorchDof5Dynamics(params, device="cpu", dtype=torch.float64)
    t_dyn32 = TorchDof5Dynamics(params, device="cpu", dtype=torch.float32)

    rng = np.random.default_rng(42)
    B = 8
    xs_np = np.zeros((B, 12), dtype=np.float64)
    us_np = np.zeros((B, 3), dtype=np.float64)
    for i in range(B):
        xs_np[i, 0] = rng.uniform(-2000.0, 2000.0)
        xs_np[i, 1] = rng.uniform(-2000.0, 2000.0)
        xs_np[i, 2] = rng.uniform(1200.0, 14000.0)  # 대류권 + 성층권 포함
        xs_np[i, 3] = rng.uniform(60.0, 320.0)      # 저속 실속 구간 포함
        xs_np[i, 4:8] = euler_to_quat(
            rng.uniform(-math.pi, math.pi),
            rng.uniform(-0.8, 0.8),
            rng.uniform(-1.5, 1.5),
        )
        xs_np[i, 8] = rng.uniform(-0.08, 0.25)
        xs_np[i, 9] = rng.uniform(-1.5, 1.5)
        xs_np[i, 10] = rng.uniform(10.0, 95.0)
        xs_np[i, 11] = rng.uniform(-0.3, 0.3)
        us_np[i] = [rng.uniform(-0.05, 0.28), rng.uniform(-2.0, 2.0), rng.uniform(0.1, params.max_throttle)]

    # 1스텝 및 10스텝 RK4 비교
    s_np = xs_np.copy()
    s_t64 = torch.tensor(xs_np, dtype=torch.float64)
    s_t32 = torch.tensor(xs_np, dtype=torch.float32)
    u_t64 = torch.tensor(us_np, dtype=torch.float64)
    u_t32 = torch.tensor(us_np, dtype=torch.float32)

    for _ in range(10):
        for i in range(B):
            s_np[i] = np_dyn.step_rk4(s_np[i], us_np[i], dt=0.02)
        s_t64 = t_dyn64.step_rk4(s_t64, u_t64, dt=0.02)
        s_t32 = t_dyn32.step_rk4(s_t32, u_t32, dt=0.02)

    err64 = float(np.max(np.abs(s_np - s_t64.numpy())))
    # 위치(수천 m) 스케일 감안해 상대/절대 오차 모두 확인
    scale = np.maximum(1.0, np.abs(s_np))
    rel_err32 = float(np.max(np.abs(s_np - s_t32.numpy()) / scale))
    assert err64 < 1e-10, f"float64 mismatch: {err64}"
    assert rel_err32 < 1e-4, f"float32 relative mismatch: {rel_err32}"


def test_vec_env_wide_dr_no_nan() -> None:
    """VecWvrBfmEnvGpu 광역 DR 리셋 및 다중 스텝에서 NaN 0건 검증."""
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    env = VecWvrBfmEnvGpu(num_envs=32, wide_dr=True, device=dev, seed=123)
    obs = env.reset()
    assert obs.shape == (32, 18)
    assert not torch.isnan(obs).any()
    for _ in range(15):
        act = torch.empty((32, 4), device=env.device).uniform_(-1.0, 1.0)
        obs, rew, done, info = env.step(act)
        assert obs.shape == (32, 18)
        assert rew.shape == (32,)
        assert done.shape == (32,)
        assert not bool(info["nan_any"].item())
        assert not torch.isnan(obs).any()


def test_c51_distributional_projection_and_loss() -> None:
    """C51 카테고리형 벨만 투영 확률 합=1 및 크로스엔트로피 역전파 검증."""
    critic = DistributionalC51Critic(obs_dim=18, act_dim=4, hidden=64, num_atoms=51, v_min=-100.0, v_max=50.0)
    B = 16
    obs = torch.randn(B, 18)
    act = torch.randn(B, 4).clamp(-1.0, 1.0)
    rew = torch.linspace(-50.0, 30.0, B)
    done = torch.zeros(B)
    done[0] = 1.0

    l1, l2 = critic(obs, act)
    next_probs = F.softmax(l2.detach(), dim=-1)
    proj = c51_project_distribution(next_probs, rew, done, critic.support, gamma=0.99)
    assert proj.shape == (B, 51)
    assert torch.allclose(proj.sum(dim=-1), torch.ones(B), atol=1e-5)
    assert (proj >= 0.0).all()

    loss = -(proj * F.log_softmax(l1, dim=-1)).sum(dim=-1).mean()
    assert torch.isfinite(loss)
    loss.backward()
    assert any(p.grad is not None and torch.isfinite(p.grad).all() for p in critic.parameters())


def test_simba_fastsac_npz_roundtrip(tmp_path: Path) -> None:
    """FastSacSimBaActor `.npz` 저장 후 순수 NumPy 추론기 출력이 PyTorch와 일치하는지 검증."""
    actor = FastSacSimBaActor(obs_dim=18, act_dim=4, hidden=64)
    obs_norm = TorchRunningObsNorm(18, device=torch.device("cpu"))
    raw = torch.randn(10, 18)
    obs_norm.update(raw)

    ckpt = tmp_path / "test_fastsac.npz"
    actor.save_npz(ckpt, obs_norm, {"test": True})

    np_pol = NumpyFastSacPolicy.load_npz(ckpt)
    with torch.no_grad():
        t_out = actor.act_deterministic(obs_norm.normalize(raw)).numpy()
    n_out = np_pol.act(raw.numpy())
    assert float(np.max(np.abs(t_out - n_out))) < 1e-5


def test_happo_sequential_factor_and_non_shared() -> None:
    """HAPPO 순차 누적 중요도 비율 M^{i_{1:m}} 및 비공유 파라미터 독립성 검증."""
    old_factor = torch.ones(8)
    old_lp = torch.zeros(8)
    new_lp = torch.tensor([0.0, 0.1, -0.1, 0.5, -0.5, 0.05, -0.05, 0.2])
    m_next = compute_happo_factor(old_factor, new_lp, old_lp, clip_ratio=0.2)
    assert (m_next >= 0.8 - 1e-6).all() and (m_next <= 1.2 + 1e-6).all()
    assert abs(float(m_next[0].item()) - 1.0) < 1e-6

    a0 = AgentActor()
    a1 = AgentActor()
    assert a0.net[0].weight is not a1.net[0].weight


def test_psro_meta_strategy_sampling() -> None:
    """PSRO/PFSP 메타전략 분포 합=1 및 어려운(낮은 승률) 상대 가중치 증가 검증."""
    league = PsroLeague(temperature=3.0)
    league.record_outcome(0, blue_win_rate=0.9, weight=10.0)  # 쉬운 상대
    league.record_outcome(1, blue_win_rate=0.1, weight=10.0)  # 어려운 상대
    probs = league.meta_strategy_probs()
    assert abs(float(np.sum(probs)) - 1.0) < 1e-9
    assert probs[1] > probs[0]
    rng = np.random.default_rng(7)
    samples = [league.sample_opponent_index(rng) for _ in range(100)]
    assert samples.count(1) > samples.count(0)

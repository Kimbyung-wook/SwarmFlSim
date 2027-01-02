"""2:2 / 4:4 다기체 WVR 환경·물리·실속·공중충돌·순수 NumPy `.npz` 추론 통합 시험.

루트 `.venv`(PyTorch 미설치)에서 100% 통과해야 한다.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from experiments.wvr_bfm_lab.dof5_f16 import ALT, VA
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig
from experiments.wvr_bfm_lab.multi_wvr_env import (
    ACM_PATTERNS,
    CENTRAL_STATE_DIM,
    MAC_DIST_M,
    MULTI_OBS_DIM,
    MultiRandomTeam,
    MultiRlBfmPilot,
    MultiRuleBfmTeam,
    MultiWvrBfmEnv,
    classify_acm_pattern,
)
from experiments.wvr_bfm_lab.rl_policy import ACT_DIM, MlpActorCritic, RunningMeanStd

CKPT_DIR = Path(__file__).resolve().parents[1] / "checkpoints"
MAPPO_2V2_CKPT = CKPT_DIR / "bfm_mappo_2v2_jang2012.npz"
MAPPO_4V4_CKPT = CKPT_DIR / "bfm_mappo_4v4_jang2012.npz"


@pytest.mark.parametrize("n_agents", [2, 4])
def test_multi_env_obs_shape_and_zero_padding(n_agents: int) -> None:
    """2:2 / 4:4 공용 고정 36D 분산 관측 + 생존자 부족 시 zero-padding 검증."""
    env = MultiWvrBfmEnv(n_blue=n_agents, n_red=n_agents, max_time_s=20.0)
    obs, info = env.reset(seed=11, options={"setup": "neutral"})
    assert obs.shape == (n_agents, MULTI_OBS_DIM)
    assert obs.dtype == np.float32
    assert len(info["blue_targets"]) == n_agents

    cs = env.get_central_states(obs)
    assert cs.shape == (n_agents, CENTRAL_STATE_DIM)

    # 적기 1대만 생존시키고 아군도 1대만 생존시켰을 때 2번째 적기 슬롯 및 아군 슬롯이 zero-padding
    env.red_alive[:] = False
    env.red_alive[0] = True
    env.blue_alive[:] = False
    env.blue_alive[0] = True
    obs2, tgts2 = env.get_blue_obs()
    assert tgts2[0] == 0
    # Enemy slot 0 present=1, Enemy slot 1 present=0, Ally slot 0 present=0
    assert obs2[0, 9] == pytest.approx(1.0)
    assert obs2[0, 19] == pytest.approx(0.0)
    assert np.allclose(obs2[0, 19:29], 0.0)
    assert obs2[0, 29] == pytest.approx(0.0)
    assert np.allclose(obs2[0, 29:36], 0.0)


def test_multi_env_stall_death_and_hard_deck_penalty() -> None:
    """실속(V < 50 m/s) 및 Hard Deck(304.8 m) 침범 시 즉시 사망 + -200 페널티."""
    env = MultiWvrBfmEnv(n_blue=2, n_red=2, max_time_s=10.0, rta_enabled=False)
    env.reset(seed=5, options={"setup": "neutral"})

    # Blue 0: 실속 속도(42 m/s) 강제 주입, Blue 1: Hard Deck 미만(250 m) 강제 주입
    env.blue_x[0][VA] = 42.0
    env.blue_x[1][ALT] = 250.0

    rule_b = MultiRuleBfmTeam(env.dyn, 2)
    rule_r = MultiRuleBfmTeam(env.dyn, 2)
    b_cmds, b_fires, b_tgts = rule_b.decide_team(
        env.blue_x, env.blue_alive, env.blue_health, env.get_blue_ammo(),
        env.red_x, env.red_alive, env.red_health, env.dt,
    )
    r_cmds, r_fires, r_tgts = rule_r.decide_team(
        env.red_x, env.red_alive, env.red_health, env.get_red_ammo(),
        env.blue_x, env.blue_alive, env.blue_health, env.dt,
    )
    _, rews, terminated, _, info = env.step_team_commands(b_cmds, b_fires, r_cmds, r_fires, b_tgts, r_tgts)

    assert not env.blue_alive[0]
    assert not env.blue_alive[1]
    assert env.blue_death_reason[0] == "stalled"
    assert env.blue_death_reason[1] == "hard_deck"
    assert rews[0] <= -195.0
    assert rews[1] <= -195.0
    assert env.blue_stalls == 1
    assert env.blue_deck_deaths == 1
    assert terminated
    assert info["winner"] == "red"


def test_multi_env_mac_collision_detection() -> None:
    """기체 간 거리 < 30 m 시 공중충돌(MAC) 감지, 즉시 사망 및 -200 페널티."""
    env = MultiWvrBfmEnv(n_blue=2, n_red=2, max_time_s=10.0)
    env.reset(seed=9, options={"setup": "neutral"})

    # Blue 0과 Blue 1을 10 m 간격으로 강제 배치
    env.blue_x[1] = env.blue_x[0].copy()
    env.blue_x[1][1] += 10.0  # East +10 m (< 30 m)
    assert MAC_DIST_M == 30.0

    rule_b = MultiRuleBfmTeam(env.dyn, 2)
    rule_r = MultiRuleBfmTeam(env.dyn, 2)
    b_cmds, b_fires, b_tgts = rule_b.decide_team(
        env.blue_x, env.blue_alive, env.blue_health, env.get_blue_ammo(),
        env.red_x, env.red_alive, env.red_health, env.dt,
    )
    r_cmds, r_fires, r_tgts = rule_r.decide_team(
        env.red_x, env.red_alive, env.red_health, env.get_red_ammo(),
        env.blue_x, env.blue_alive, env.blue_health, env.dt,
    )
    _, rews, _, _, info = env.step_team_commands(b_cmds, b_fires, r_cmds, r_fires, b_tgts, r_tgts)

    assert env.mac_count >= 1
    assert info["mac_count"] >= 1
    assert env.blue_death_reason[0] == "mac"
    assert env.blue_death_reason[1] == "mac"
    assert rews[0] <= -195.0
    assert rews[1] <= -195.0


@pytest.mark.parametrize("n_agents", [2, 4])
def test_multi_rule_team_determinism_and_safety(n_agents: int) -> None:
    """동일 시드 2회 실행 100% 결정성 + NaN 0건 + Hard Deck 준수."""
    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()

    env1 = MultiWvrBfmEnv(n_blue=n_agents, n_red=n_agents, params=params, wez_cfg=wez, max_time_s=15.0)
    s1 = env1.run_episode(
        MultiRuleBfmTeam(env1.dyn, n_agents, wez),
        MultiRandomTeam(env1.dyn, wez, seed=10),
        setup="offensive",
        seed=21,
    )

    env2 = MultiWvrBfmEnv(n_blue=n_agents, n_red=n_agents, params=params, wez_cfg=wez, max_time_s=15.0)
    s2 = env2.run_episode(
        MultiRuleBfmTeam(env2.dyn, n_agents, wez),
        MultiRandomTeam(env2.dyn, wez, seed=10),
        setup="offensive",
        seed=21,
    )

    assert not s1.nan_detected
    assert s1.blue_min_alt_m > params.hard_deck_m
    assert s1.blue_min_speed_mps >= params.min_speed_mps
    assert s1.steps == s2.steps
    assert s1.winner == s2.winner
    assert s1.blue_wez_time_s == pytest.approx(s2.blue_wez_time_s, abs=1e-9)
    assert s1.blue_avg_j_lambda == pytest.approx(s2.blue_avg_j_lambda, abs=1e-9)


def test_multi_rl_npz_roundtrip_pure_numpy(tmp_path: Path) -> None:
    """순수 NumPy `.npz` 저장·복원 후 다기체 분산 추론 100% 일치 검증."""
    pol = MlpActorCritic(obs_dim=MULTI_OBS_DIM, act_dim=ACT_DIM, hidden=96, seed=33)
    rms = RunningMeanStd((MULTI_OBS_DIM,))
    rms.update(np.random.default_rng(33).normal(0.0, 0.5, size=(32, MULTI_OBS_DIM)))
    ckpt = tmp_path / "mappo_test.npz"
    pol.save_npz(ckpt, obs_rms=rms, metadata={"algo": "mappo_ctde", "formation": "2v2"})
    assert ckpt.stat().st_size < 250 * 1024

    env = MultiWvrBfmEnv(n_blue=2, n_red=2, max_time_s=6.0)
    p1 = MultiRlBfmPilot(env.dyn, pol, rms, deterministic=True)
    p2 = MultiRlBfmPilot.from_npz(env.dyn, ckpt, deterministic=True)
    r1 = MultiRuleBfmTeam(env.dyn, 2)
    r2 = MultiRuleBfmTeam(env.dyn, 2)

    s1 = env.run_episode(p1, r1, setup="neutral", seed=55)
    s2 = env.run_episode(p2, r2, setup="neutral", seed=55)
    assert not s1.nan_detected
    assert s1.steps == s2.steps
    assert s1.blue_avg_j_lambda == pytest.approx(s2.blue_avg_j_lambda, abs=1e-6)


@pytest.mark.parametrize(
    ("n_agents", "ckpt_path"),
    [(2, MAPPO_2V2_CKPT), (4, MAPPO_4V4_CKPT)],
)
def test_trained_mappo_checkpoints_pure_numpy_inference(n_agents: int, ckpt_path: Path) -> None:
    """학습된 2:2 / 4:4 MAPPO `.npz` 체크포인트 존재, < 250 KB, 순수 NumPy 안전 추론."""
    assert ckpt_path.exists(), f"Missing MAPPO checkpoint: {ckpt_path}"
    assert ckpt_path.stat().st_size < 250 * 1024

    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()
    env = MultiWvrBfmEnv(n_blue=n_agents, n_red=n_agents, params=params, wez_cfg=wez, max_time_s=25.0)
    blue = MultiRlBfmPilot.from_npz(env.dyn, ckpt_path, wez_cfg=wez, deterministic=True)
    red = MultiRuleBfmTeam(env.dyn, n_agents, wez)
    s = env.run_episode(blue, red, setup="offensive", seed=123)

    assert not s.nan_detected
    assert s.blue_stalls == 0
    assert s.blue_deck_deaths == 0
    assert s.blue_min_alt_m > params.hard_deck_m
    assert s.blue_min_speed_mps >= params.min_speed_mps
    assert math.isfinite(s.blue_avg_j_lambda)


def test_classify_acm_five_patterns() -> None:
    """Shaw(1985) 5대 ACM 편대 교전 패턴 분류기 정합성 검증."""
    env = MultiWvrBfmEnv(n_blue=2, n_red=2)
    dyn = env.dyn
    alive2 = np.array([True, True], dtype=bool)
    alive1 = np.array([True, False], dtype=bool)

    # 1) Drag & Bag: B1이 R1 전방으로 유인(R1이 B1 6시 추격), B2가 R1 6시 후방 진입
    r1 = dyn.make_state(0.0, 0.0, 3000.0, 220.0, 0.0)  # 북향
    b1 = dyn.make_state(1200.0, 0.0, 3000.0, 230.0, 0.0)  # R1 정면 1.2 km 북향 (DRAG)
    b2 = dyn.make_state(-1000.0, 50.0, 3100.0, 240.0, 0.0)  # R1 후방 1.0 km 북향 (BAG)
    p1, roles1, _ = classify_acm_pattern(dyn, [b1, b2], alive2, [r1, r1], alive1)
    assert p1 == "Drag & Bag"
    assert roles1 == ["DRAG", "BAG"]

    # 2) Defensive Split: B1이 R1에게 6시 위협 중, B2는 반대/직각 방향으로 분리
    b1_d = dyn.make_state(1200.0, 0.0, 3000.0, 220.0, 0.0)
    b2_d = dyn.make_state(1200.0, 900.0, 3600.0, 220.0, math.pi * 0.5)
    p2, roles2, _ = classify_acm_pattern(dyn, [b1_d, b2_d], alive2, [r1, r1], alive1)
    assert p2 == "Defensive Split"
    assert "DEF-SPLIT" in roles2

    # 3) Bracket / Pincer: B1(좌익), B2(우익)가 R1을 90도 사잇각으로 동시 압박
    r_c = dyn.make_state(2000.0, 0.0, 3000.0, 220.0, math.pi)
    b1_p = dyn.make_state(1000.0, -1200.0, 3000.0, 230.0, math.radians(45.0))
    b2_p = dyn.make_state(1000.0, 1200.0, 3000.0, 230.0, math.radians(-45.0))
    p3, roles3, _ = classify_acm_pattern(dyn, [b1_p, b2_p], alive2, [r_c, r_c], alive1)
    assert p3 == "Bracket / Pincer"
    assert "PINCER-L" in roles3 and "PINCER-R" in roles3

    # 4) Engaged / Free Fighter: B1 근접 교전(<1.8 km), B2 원거리(>2.5 km) 에너지 여유 지원
    r_e = dyn.make_state(2000.0, 0.0, 3000.0, 220.0, math.radians(90.0))
    b1_e = dyn.make_state(1200.0, 0.0, 3000.0, 230.0, 0.0)
    b2_f = dyn.make_state(-1500.0, 200.0, 3400.0, 240.0, math.radians(90.0))
    p4, roles4, _ = classify_acm_pattern(dyn, [b1_e, b2_f], alive2, [r_e, r_e], alive1)
    assert p4 == "Engaged / Free Fighter"
    assert roles4 == ["ENGAGED", "FREE"]

    # 5) Mutual Support: 원거리 교전 진입 전 편대 산개
    b1_m = dyn.make_state(-2500.0, -300.0, 3000.0, 230.0, 0.0)
    b2_m = dyn.make_state(-2600.0, 300.0, 3100.0, 230.0, 0.0)
    p5, roles5, _ = classify_acm_pattern(dyn, [b1_m, b2_m], alive2, [r_c, r_c], alive1)
    assert p5 == "Mutual Support"
    assert roles5 == ["SUPPORT", "SUPPORT"]
    assert all(p in ACM_PATTERNS for p in (p1, p2, p3, p4, p5))

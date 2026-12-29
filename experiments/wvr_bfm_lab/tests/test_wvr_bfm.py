"""5-DoF F-16 · 기총 WEZ · 규칙 기반 BFM 실험실 통합 시험."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from experiments.wvr_bfm_lab.bfm_pilot import BaselineOpponent, RuleBasedBfmPilot
from experiments.wvr_bfm_lab.dof5_f16 import (
    ALPHA,
    ALT,
    F16Dof5Dynamics,
    VA,
    isa_atmosphere,
    quat_norm,
    wind_euler,
)
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gnc_5dof import F16GncController, GncCommand
from experiments.wvr_bfm_lab.gun_wez import (
    GunWezConfig,
    GunWezModel,
    compute_lead_aim_point,
    compute_wvr_geometry,
)
from experiments.wvr_bfm_lab.run_bfm_demo import run_benchmark_suite
from experiments.wvr_bfm_lab.wvr_env import WvrBfmEnv


def test_f16_params_json_roundtrip_and_override(tmp_path: Path) -> None:
    p = F16Params().with_overrides(mass_kg=9500.0, tau_alpha_s=0.22)
    out = tmp_path / "f16_custom.json"
    p.to_json(out)
    loaded = F16Params.from_json(out)
    assert loaded == p
    assert loaded.mass_kg == pytest.approx(9500.0)
    assert loaded.tau_alpha_s == pytest.approx(0.22)


def test_isa_atmosphere_continuity_and_stratosphere() -> None:
    rho0, a0, t0 = isa_atmosphere(0.0)
    assert rho0 == pytest.approx(1.225, rel=1e-4)
    assert a0 == pytest.approx(340.29, rel=1e-3)
    assert t0 == pytest.approx(288.15)

    rho_lo, a_lo, t_lo = isa_atmosphere(10999.9)
    rho_hi, a_hi, t_hi = isa_atmosphere(11000.1)
    assert abs(rho_lo - rho_hi) < 1e-4
    assert abs(a_lo - a_hi) < 1e-2
    assert t_hi == pytest.approx(216.65)

    rho_15k, a_15k, _ = isa_atmosphere(15000.0)
    assert 0.18 < rho_15k < 0.21
    assert a_15k == pytest.approx(295.07, rel=1e-3)


@pytest.mark.parametrize("alt_m,va_mps", [(0.0, 200.0), (3000.0, 230.0), (9000.0, 270.0), (12000.0, 290.0)])
def test_trim_and_free_flight_hold(alt_m: float, va_mps: float) -> None:
    dyn = F16Dof5Dynamics()
    trim = dyn.compute_trim(va_mps, alt_m, 0.0)
    assert trim.ok
    assert trim.residual < 1e-4

    x = dyn.make_state(0.0, 0.0, alt_m, va_mps, 0.0)
    u = np.array([trim.alpha_rad, 0.0, trim.throttle], dtype=float)
    for _ in range(250):  # 5 s
        x = dyn.step_rk4(x, u, dt=0.02)
    assert abs(x[ALT] - alt_m) < 0.2
    assert abs(x[VA] - va_mps) < 0.1
    assert abs(wind_euler(x)[1]) < 1e-3
    assert abs(quat_norm(x) - 1.0) < 1e-6


def test_aoa_and_g_limiter() -> None:
    dyn = F16Dof5Dynamics()
    gnc = F16GncController(dyn, rta_enabled=True)
    x = dyn.make_state(0.0, 0.0, 3000.0, 280.0, 0.0)
    # 과도한 15g 명령 인가 -> 9g 및 alpha_max 이내로 포화
    cmd = GncCommand(mode="maneuver", nz_cmd=15.0, mu_cmd=math.radians(60.0), throttle_cmd=1.0)
    max_nz = 0.0
    max_alpha = -1.0
    for _ in range(200):
        u = gnc.compute(x, cmd, dt=0.02)
        x = dyn.step_rk4(x, u, dt=0.02)
        obs = dyn.observables(x, u)
        max_nz = max(max_nz, obs.nz)
        max_alpha = max(max_alpha, float(x[ALPHA]))
    assert max_nz <= dyn.p.nz_max + 1e-6
    assert max_alpha <= dyn.p.alpha_max_rad + 1e-6


def test_hard_deck_rta_prevents_ground_crash() -> None:
    dyn = F16Dof5Dynamics()
    gnc = F16GncController(dyn, rta_enabled=True)
    # 고도 950 m, -50 deg 급강하 + 배면(160 deg) 극한 상황에서 계속 하강 명령을 주어도 Hard Deck(304.8 m) 사수
    x = dyn.make_state(0.0, 0.0, 950.0, 240.0, 0.0, gamma_rad=math.radians(-50.0), mu_rad=math.radians(160.0))
    dive_cmd = GncCommand(mode="maneuver", nz_cmd=5.0, mu_cmd=math.radians(180.0), throttle_cmd=1.0)
    min_alt = float(x[ALT])
    rta_triggered = False
    for _ in range(300):  # 6 s
        u = gnc.compute(x, dive_cmd, dt=0.02)
        rta_triggered = rta_triggered or gnc.rta_active
        x = dyn.step_rk4(x, u, dt=0.02)
        min_alt = min(min_alt, float(x[ALT]))
    assert rta_triggered
    assert min_alt > dyn.p.hard_deck_m


def test_gun_wez_geometry_damage_and_ammo() -> None:
    cfg = GunWezConfig()
    gun = GunWezModel(cfg)
    own_pos = np.array([0.0, 0.0, -3000.0])
    own_vel = np.array([220.0, 0.0, 0.0])
    own_nose = np.array([1.0, 0.0, 0.0])

    # 적기 정전방 400 m (6시 추격, AA=0, ATA=0) -> WEZ 내부
    tgt_pos = np.array([400.0, 0.0, -3000.0])
    tgt_vel = np.array([210.0, 0.0, 0.0])
    tgt_nose = np.array([1.0, 0.0, 0.0])

    geom = compute_wvr_geometry(own_pos, own_vel, own_nose, tgt_pos, tgt_vel, tgt_nose)
    assert geom.range_m == pytest.approx(400.0)
    assert geom.aa_rad == pytest.approx(0.0, abs=1e-6)
    assert geom.ata_rad == pytest.approx(0.0, abs=1e-6)
    assert geom.j_lambda == pytest.approx(100.0, abs=1e-4)

    # 정면(AA=180, ATA=0) -> J_lambda = 50
    geom_headon = compute_wvr_geometry(own_pos, own_vel, own_nose, tgt_pos, -tgt_vel, -tgt_nose)
    assert geom_headon.j_lambda == pytest.approx(50.0, abs=1e-4)

    res = gun.evaluate(own_pos, own_vel, own_nose, tgt_pos, tgt_vel, fire_cmd=True, dt=0.1)
    assert res.in_wez
    assert res.firing
    assert res.damage > 0.0
    assert res.ammo_remaining == pytest.approx(511.0 - 10.0)

    # 사거리 초과(1200 m) -> WEZ 밖
    res_far = gun.evaluate(own_pos, own_vel, own_nose, np.array([1200.0, 0.0, -3000.0]), tgt_vel, True, 0.1)
    assert not res_far.in_wez
    assert res_far.damage == 0.0

    # 리드 조준점 계산 검증 (측방 이동 표적)
    aim, tof = compute_lead_aim_point(own_pos, own_vel, np.array([500.0, 0.0, -3000.0]), np.array([0.0, 200.0, 0.0]))
    assert tof > 0.3
    assert aim[1] > 50.0  # 동쪽 리드 오프셋


def test_wvr_env_gym_contract_and_determinism() -> None:
    env1 = WvrBfmEnv(max_time_s=10.0)
    env2 = WvrBfmEnv(max_time_s=10.0)
    obs1, info1 = env1.reset(seed=123, options={"setup": "neutral"})
    obs2, info2 = env2.reset(seed=123, options={"setup": "neutral"})
    assert obs1.shape == env1.observation_space_shape
    assert np.array_equal(obs1, obs2)
    assert info1["setup"] == info2["setup"] == "neutral"

    action = np.array([0.4, 0.2, 0.6, -1.0], dtype=np.float32)
    for _ in range(50):
        o1, r1, t1, tr1, _ = env1.step(action)
        o2, r2, t2, tr2, _ = env2.step(action)
        assert np.array_equal(o1, o2)
        assert r1 == r2 and t1 == t2 and tr1 == tr2
        assert not np.isnan(o1).any()


def test_jang_2012_preset_second_order_alpha_and_wez_kill() -> None:
    p = F16Params.jang_2012()
    assert p.mass_kg == pytest.approx(8272.6)
    assert p.alpha_dynamics_order == 2
    assert p.omega_n_alpha == pytest.approx(4.0)
    assert p.zeta_alpha == pytest.approx(1.0)
    assert p.max_throttle == pytest.approx(1.5)

    # 2차 임계감쇠 받음각 응답 검증 (wn=4, zeta=1 -> 오버슈트 없이 목표 받음각 수렴)
    dyn = F16Dof5Dynamics(p)
    x = dyn.make_state(0.0, 0.0, 3000.0, 220.0, 0.0)
    alpha_target = math.radians(10.0)
    u = np.array([alpha_target, 0.0, 1.0], dtype=float)
    alphas = []
    for _ in range(150):  # 3.0 s
        x = dyn.step_rk4(x, u, dt=0.02)
        alphas.append(float(x[ALPHA]))
    assert alphas[-1] == pytest.approx(alpha_target, abs=1e-3)
    assert max(alphas) <= alpha_target + 1e-3  # 임계감쇠: 오버슈트 없음

    # jang_2012 WEZ (R < 610 m, 5 deg, 연속 2.0 s 체류 시 격추, 이탈 시 리셋)
    wez = GunWezModel(GunWezConfig.jang_2012())
    own_pos = np.array([0.0, 0.0, -3000.0])
    own_vel = np.array([220.0, 0.0, 0.0])
    own_nose = np.array([1.0, 0.0, 0.0])
    tgt_pos = np.array([500.0, 0.0, -3000.0])
    tgt_vel = np.array([210.0, 0.0, 0.0])

    # 1.0 s 체류 후 이탈 -> 리셋 확인
    for _ in range(50):
        r = wez.evaluate(own_pos, own_vel, own_nose, tgt_pos, tgt_vel, True, 0.02)
        assert r.damage == 0.0
    r_out = wez.evaluate(own_pos, own_vel, own_nose, np.array([700.0, 0.0, -3000.0]), tgt_vel, True, 0.02)
    assert not r_out.in_wez
    assert r_out.continuous_wez_s == 0.0

    # 연속 2.0 s 체류 -> 격추(damage == 1.0)
    killed = False
    for _ in range(100):
        r = wez.evaluate(own_pos, own_vel, own_nose, tgt_pos, tgt_vel, True, 0.02)
        if r.damage >= 1.0:
            killed = True
            break
    assert killed


def test_rule_based_bfm_benchmark_suite() -> None:
    results = run_benchmark_suite(seed=42, max_time_s=75.0)
    assert len(results) == 9
    for label, s in results:
        assert not s.nan_detected, f"NaN detected in {label}"
        assert s.blue_min_alt_m > 304.8, f"Blue breached hard deck in {label}: {s.blue_min_alt_m}"
        assert s.red_min_alt_m > 304.8, f"Red breached hard deck in {label}: {s.red_min_alt_m}"
        assert 0.0 <= s.blue_avg_j_lambda <= 100.0

    by_label = dict(results)
    assert by_label["ADT  | RuleBFM vs Level (off)"].winner == "blue"
    assert by_label["ADT  | RuleBFM vs Level (off)"].blue_wez_time_s > 0.5
    assert by_label["JANG | RuleBFM vs Level (off)"].winner == "blue"
    assert by_label["JANG | RuleBFM vs Orbit (off)"].blue_wez_time_s > 0.2


def test_vertical_stall_natural_nose_over_no_25mps_lockup() -> None:
    """수직 상승 저속 실속 시 25 m/s 무한 상승 고착 없이 자연 기수 하강(Nose-over) 발생 검증."""
    dyn = F16Dof5Dynamics(F16Params.jang_2012())
    # 고도 4000 m, 수직(+85 deg) 저속(65 m/s)에서 아이들·고받음각 인가
    x = dyn.make_state(0.0, 0.0, 4000.0, 65.0, 0.0, gamma_rad=math.radians(85.0), mu_rad=0.0)
    u = np.array([math.radians(20.0), 0.0, 0.0], dtype=float)
    min_va = float(x[VA])
    gammas = []
    for _ in range(300):  # 6 s
        x = dyn.step_rk4(x, u, dt=0.02)
        min_va = min(min_va, float(x[VA]))
        gammas.append(wind_euler(x)[1])
    # 25 m/s 인위적 하한에 걸려 +85°에 고착되지 않고 기수가 수평 이하로 자연 하강해야 함
    assert min_va < 50.0
    assert min(gammas) < math.radians(30.0)


def test_vertical_360_loop_quaternion_singularity_free() -> None:
    """수직 360° 루프(Vertical Loop, +90° 수직 통과 + 배면 역방향 비행): NaN=0, ||q||=1±1e-6 검증."""
    dyn = F16Dof5Dynamics(F16Params.jang_2012())
    x = dyn.make_state(0.0, 0.0, 4000.0, 320.0, 0.0, gamma_rad=0.0, mu_rad=0.0)
    u = np.array([math.radians(12.0), 0.0, 1.5], dtype=float)
    max_q_err = 0.0
    max_climb_sin = 0.0
    min_vn = 1e9
    for _ in range(450):  # 9 s
        x = dyn.step_rk4(x, u, dt=0.02)
        assert not np.isnan(x).any()
        max_q_err = max(max_q_err, abs(quat_norm(x) - 1.0))
        obs = dyn.observables(x, u)
        max_climb_sin = max(max_climb_sin, float(-obs.vel_ned[2]) / max(1.0, float(x[VA])))
        min_vn = min(min_vn, float(obs.vel_ned[0]))
    assert max_q_err < 1e-6
    assert max_climb_sin > 0.99      # +90° 수직 통과
    assert min_vn < -100.0           # 상단 배면 역방향 비행 통과


def test_stall_speed_instant_death_and_large_negative_penalty() -> None:
    """실속 임계속도(50 m/s) 이하 진입 시 즉시 사망(blue_stalled) 및 대형 음수 페널티 검증."""
    params = F16Params.jang_2012()
    env = WvrBfmEnv(params=params, wez_cfg=GunWezConfig.jang_2012(), max_time_s=20.0, rta_enabled=False)
    env.reset(seed=7, options={"setup": "offensive"})
    # Blue를 고도 4000 m, 수직(+80 deg) 저속(58 m/s)에 배치하고 아이들 스로틀 강제 -> 실속 유도
    env.blue_x = env.dyn.make_state(0.0, 0.0, 4000.0, 58.0, 0.0, gamma_rad=math.radians(80.0))
    terminated = False
    last_info: dict = {}
    last_rew = 0.0
    for _ in range(200):
        _, last_rew, terminated, _, last_info = env.step(np.array([0.8, 0.0, -1.0, -1.0], dtype=np.float32))
        if terminated:
            break
    assert terminated
    assert last_info["reason"] == "blue_stalled"
    assert last_info["winner"] == "red"
    assert last_info["stalled"] is True
    assert last_info["blue_min_speed_mps"] < params.min_speed_mps
    assert last_rew <= -150.0

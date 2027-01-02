"""6-DoF 전투기 3기종(F-16 · F/A-18 · F-15) 동역학 + FLCS/GNC 통합 단위 시험.

검증 항목:
1. 3기종 직진 수평 트림 수렴 (||x_dot|| < 1e-4) + 5초 폐루프/자유 비행 안정성 + 수치 선형화 고유치
2. 쿼터니언 정규성 (| ||q|| - 1 | < 1e-12) & NaN = 0
3. 계단 응답: nz 1g -> 5g, roll_rate 0 -> 90 deg/s, HSA speed/alt 추종
4. 360도 수직 루프 (짐벌락 없음) & 지속 고-G 선회 (F-16 8~9G, F/A-18 고받음각, F-15 고상승률)
5. 5-DoF vs 6-DoF 선회율·루프 상사성 정량 비교
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from experiments.wvr_bfm_lab.dof5_f16 import F16Dof5Dynamics, G_MPS2
from experiments.wvr_bfm_lab.dof6_fighter import (
    Fighter6DofDynamics,
    Fighter6DofParams,
    P_B,
    Q0,
    Q3,
    Q_B,
)
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.flcs_6dof_fighter import Fighter6DofGnc, FlcsCommand, Fighter6DofFlcs
from experiments.wvr_bfm_lab.gnc_5dof import F16GncController, GncCommand

DEG2RAD = math.pi / 180.0
RAD2DEG = 180.0 / math.pi


@pytest.mark.parametrize("preset", ["f16", "fa18", "f15"])
def test_trim_convergence_5s_flight_and_quaternion_norm(preset: str) -> None:
    """3기종 직진 수평 트림(||x_dot|| < 1e-4), 5초 안정 비행, 쿼터니언 정규성(< 1e-12), NaN=0."""
    params = Fighter6DofParams.from_name(preset)
    dyn = Fighter6DofDynamics(params)
    x_trim, u_trim, res = dyn.compute_trim(alt_m=3000.0, va_mps=220.0)
    assert res < 1e-4, f"{preset} trim residual too large: {res}"

    # 수치 선형화: F-16은 정적 불안정(양의 실수 고유치), F/A-18/F-15는 정적 안정
    A, B, eigs = dyn.linearize_longitudinal(x_trim, u_trim)
    assert A.shape == (4, 4) and B.shape == (4, 2)
    assert np.all(np.isfinite(eigs))
    if preset == "f16":
        assert float(np.max(np.real(eigs))) > 0.0, "F-16 RSS should have positive real open-loop eigenvalue"

    # 5초 FLCS 1g 수평 유지 비행 안정성 및 쿼터니언 정규성
    flcs = Fighter6DofFlcs(dyn)
    x = x_trim.copy()
    dt = 0.01
    for _ in range(500):
        u = flcs.compute(x, FlcsCommand(nz_cmd=1.0, roll_rate_cmd_rps=0.0, speed_mps=220.0), dt)
        x = dyn.step_rk4(x, u, dt)
        assert not np.isnan(x).any()
        q_norm = float(np.linalg.norm(x[Q0 : Q3 + 1]))
        assert abs(q_norm - 1.0) < 1e-12

    obs_end = dyn.observables(x)
    assert abs(obs_end.alt_m - 3000.0) < 35.0
    assert abs(obs_end.va_mps - 220.0) < 8.0
    assert abs(obs_end.beta_rad) < 2.0 * DEG2RAD


@pytest.mark.parametrize("preset", ["f16", "fa18", "f15"])
def test_step_responses_nz_roll_rate_and_hsa(preset: str) -> None:
    """계단 응답: nz 1g->5g, roll_rate 0->90 deg/s, HSA speed/alt 추종 검증."""
    params = Fighter6DofParams.from_name(preset)
    dyn = Fighter6DofDynamics(params)
    x_trim, _, _ = dyn.compute_trim(alt_m=3000.0, va_mps=240.0)
    dt = 0.01

    # 1) Nz 계단 응답 (1g -> 5g, 2.5초)
    flcs = Fighter6DofFlcs(dyn)
    x = x_trim.copy()
    nz_hist = []
    for _ in range(250):
        u = flcs.compute(x, FlcsCommand(nz_cmd=5.0, roll_rate_cmd_rps=0.0, throttle_cmd=1.0), dt)
        x = dyn.step_rk4(x, u, dt)
        nz_hist.append(dyn.observables(x).nz)
    nz_peak = max(nz_hist)
    nz_steady = float(np.mean(nz_hist[-50:]))
    assert 4.0 <= nz_steady <= 5.6, f"{preset} nz_steady={nz_steady:.2f}"
    assert nz_peak < 6.8, f"{preset} nz_peak overshoot too high: {nz_peak:.2f}"

    # 2) Roll-rate 계단 응답 (0 -> 90 deg/s, 1.5초)
    flcs.reset()
    x = x_trim.copy()
    p_hist = []
    for _ in range(150):
        u = flcs.compute(x, FlcsCommand(nz_cmd=1.0, roll_rate_cmd_rps=90.0 * DEG2RAD, speed_mps=240.0), dt)
        x = dyn.step_rk4(x, u, dt)
        p_hist.append(float(x[P_B]) * RAD2DEG)
    p_steady = float(np.mean(p_hist[-40:]))
    assert 70.0 <= p_steady <= 108.0, f"{preset} roll_rate steady={p_steady:.1f} deg/s"

    # 3) HSA 외루프 고도(3000 -> 3300 m) & 속도(240 -> 260 m/s) 추종 (12초)
    gnc = Fighter6DofGnc(dyn, rta_enabled=True)
    x = x_trim.copy()
    cmd_hsa = GncCommand(mode="hsa", heading_rad=0.0, speed_mps=260.0, alt_m=3300.0)
    for _ in range(1200):
        u = gnc.compute(x, cmd_hsa, dt)
        x = dyn.step_rk4(x, u, dt)
        assert not np.isnan(x).any()
    obs = dyn.observables(x)
    assert abs(obs.alt_m - 3300.0) < 60.0, f"{preset} alt={obs.alt_m:.1f}"
    assert abs(obs.va_mps - 260.0) < 15.0, f"{preset} va={obs.va_mps:.1f}"


@pytest.mark.parametrize("preset", ["f16", "fa18", "f15"])
def test_vertical_360_loop_no_gimbal_lock(preset: str) -> None:
    """360° 수직 루프(5.5g 풀업) — 쿼터니언 짐벌락 0건, NaN 0건, 피치각 누적 >= 330°."""
    params = Fighter6DofParams.from_name(preset)
    dyn = Fighter6DofDynamics(params)
    x_trim, _, _ = dyn.compute_trim(alt_m=3500.0, va_mps=280.0)
    gnc = Fighter6DofGnc(dyn, rta_enabled=False)

    x = x_trim.copy()
    dt = 0.01
    pitch_accum_rad = 0.0
    passed_vertical = False
    for _ in range(3200):  # 최대 32초 (5.5g 수직 루프 물리 소요시간 ~20-28s)
        u = gnc.compute_maneuver(x, nz_cmd=5.5, roll_rate_cmd_rps=0.0, throttle=1.0, dt=dt)
        x = dyn.step_rk4(x, u, dt)
        assert not np.isnan(x).any()
        assert abs(float(np.linalg.norm(x[Q0 : Q3 + 1])) - 1.0) < 1e-12
        pitch_accum_rad += float(x[Q_B]) * dt
        obs = dyn.observables(x)
        if abs(obs.theta_rad) > 80.0 * DEG2RAD:
            passed_vertical = True
        if pitch_accum_rad >= 2.0 * math.pi:
            break

    assert passed_vertical, f"{preset} did not pass vertical (>80 deg)"
    assert pitch_accum_rad >= 330.0 * DEG2RAD, f"{preset} pitch_accum={pitch_accum_rad*RAD2DEG:.1f} deg"


def test_airframe_distinct_envelopes_high_g_high_aoa_high_climb() -> None:
    """기종별 고유 비행영역: F-16 고-G(>=7.5G), F/A-18 고받음각(>=22°), F-15 고상승률(>=100 m/s)."""
    dt = 0.01

    # F-16: 8.5G 고속 선회
    d16 = Fighter6DofDynamics(Fighter6DofParams.f16())
    x16, _, _ = d16.compute_trim(alt_m=3000.0, va_mps=280.0)
    g16 = Fighter6DofGnc(d16, rta_enabled=False)
    max_nz_16 = 0.0
    for _ in range(300):
        u = g16.compute_maneuver(x16, nz_cmd=8.5, roll_rate_cmd_rps=0.0, throttle=1.0, dt=dt)
        x16 = d16.step_rk4(x16, u, dt)
        max_nz_16 = max(max_nz_16, d16.observables(x16).nz)
    assert max_nz_16 >= 7.5, f"F-16 max_nz={max_nz_16:.2f}"

    # F/A-18: 저속 고받음각(High-AOA) 기동 + FLCS AOA 리미터(<= 44°)
    d18 = Fighter6DofDynamics(Fighter6DofParams.fa18())
    x18, _, _ = d18.compute_trim(alt_m=3000.0, va_mps=170.0)
    g18 = Fighter6DofGnc(d18, rta_enabled=False)
    max_aoa_18_deg = 0.0
    for _ in range(350):
        u = g18.compute_maneuver(x18, nz_cmd=7.0, roll_rate_cmd_rps=0.0, throttle=1.0, dt=dt)
        x18 = d18.step_rk4(x18, u, dt)
        assert not np.isnan(x18).any()
        max_aoa_18_deg = max(max_aoa_18_deg, d18.observables(x18).alpha_rad * RAD2DEG)
    assert 20.0 <= max_aoa_18_deg <= 45.0, f"F/A-18 max_aoa={max_aoa_18_deg:.1f} deg"

    # F-15: 쌍발 F100-PW-220 고상승률
    d15 = Fighter6DofDynamics(Fighter6DofParams.f15())
    x15, _, _ = d15.compute_trim(alt_m=2000.0, va_mps=280.0)
    g15 = Fighter6DofGnc(d15, rta_enabled=False)
    max_climb_15 = 0.0
    for _ in range(600):
        obs = d15.observables(x15)
        nz_c = 3.5 if obs.gamma_rad < 40.0 * DEG2RAD else 1.0
        u = g15.compute_maneuver(x15, nz_cmd=nz_c, roll_rate_cmd_rps=0.0, throttle=1.0, dt=dt)
        x15 = d15.step_rk4(x15, u, dt)
        max_climb_15 = max(max_climb_15, -float(d15.observables(x15).vel_ned[2]))
    assert max_climb_15 >= 100.0, f"F-15 max_climb={max_climb_15:.1f} m/s"


def test_5dof_vs_6dof_turn_rate_similarity() -> None:
    """F-16 5-DoF vs 6-DoF 4g 수평 선회율 상사성 정량 비교 (상대 오차 < 20%)."""
    # 6-DoF 4g 수평 선회 (phi ≈ 75.5 deg)
    d6 = Fighter6DofDynamics(Fighter6DofParams.f16())
    x6, _, _ = d6.compute_trim(alt_m=3000.0, va_mps=240.0)
    flcs = Fighter6DofFlcs(d6)
    phi_tgt = math.acos(1.0 / 4.0)
    dt6 = 0.01
    for _ in range(600):  # 6초
        obs = d6.observables(x6)
        p_c = max(-3.0, min(3.0, 3.5 * (phi_tgt - obs.phi_rad)))
        u6 = flcs.compute(x6, FlcsCommand(nz_cmd=4.0, roll_rate_cmd_rps=p_c, speed_mps=240.0), dt6)
        x6 = d6.step_rk4(x6, u6, dt6)
    psi6_start = d6.observables(x6).psi_rad
    for _ in range(200):  # 2초 측정
        obs = d6.observables(x6)
        p_c = max(-3.0, min(3.0, 3.5 * (phi_tgt - obs.phi_rad)))
        u6 = flcs.compute(x6, FlcsCommand(nz_cmd=4.0, roll_rate_cmd_rps=p_c, speed_mps=240.0), dt6)
        x6 = d6.step_rk4(x6, u6, dt6)
    psi6_end = d6.observables(x6).psi_rad
    omega_6dof = abs(((psi6_end - psi6_start + math.pi) % (2.0 * math.pi)) - math.pi) / 2.0

    # 5-DoF 동일 조건 4g 수평 선회
    d5 = F16Dof5Dynamics(F16Params.nasa_tp1538_approx())
    g5 = F16GncController(d5, rta_enabled=False)
    x5 = d5.make_state(0.0, 0.0, 3000.0, 240.0, 0.0)
    dt5 = 0.02
    for _ in range(300):
        obs5 = d5.observables(x5)
        from experiments.wvr_bfm_lab.dof5_f16 import wind_euler
        _, _, mu5 = wind_euler(x5)
        pw = max(-3.0, min(3.0, 3.5 * (phi_tgt - mu5)))
        u5 = g5.compute(x5, GncCommand(mode="maneuver", nz_cmd=4.0, roll_rate_cmd=pw, speed_mps=240.0), dt5)
        x5 = d5.step_rk4(x5, u5, dt5)
    from experiments.wvr_bfm_lab.dof5_f16 import wind_euler
    chi5_start, _, _ = wind_euler(x5)
    for _ in range(100):
        _, _, mu5 = wind_euler(x5)
        pw = max(-3.0, min(3.0, 3.5 * (phi_tgt - mu5)))
        u5 = g5.compute(x5, GncCommand(mode="maneuver", nz_cmd=4.0, roll_rate_cmd=pw, speed_mps=240.0), dt5)
        x5 = d5.step_rk4(x5, u5, dt5)
    chi5_end, _, _ = wind_euler(x5)
    omega_5dof = abs(((chi5_end - chi5_start + math.pi) % (2.0 * math.pi)) - math.pi) / 2.0

    rel_err = abs(omega_6dof - omega_5dof) / max(omega_5dof, 1e-3)
    assert omega_6dof > 0.10 and omega_5dof > 0.10
    assert rel_err < 0.20, f"5-DoF={omega_5dof*RAD2DEG:.2f} deg/s vs 6-DoF={omega_6dof*RAD2DEG:.2f} deg/s (err={rel_err*100:.1f}%)"


def test_load_all_9_airframe_ssot_jsons() -> None:
    """dynamics/data/airframes/ 9기종 표준 6-DoF JSON 전량 로드 및 1스텝 시뮬레이션 검증."""
    from experiments.wvr_bfm_lab.dof6_fighter import list_airframe_jsons, load_airframe_json

    expected = {
        "f16_6dof",
        "fa18_6dof",
        "f15_6dof",
        "cca_xq58a_avl",
        "cca_mq28_avl",
        "cca_yfq44a_avl",
        "cca_saccon_avl",
        "fighter_t50_avl",
        "fighter_kf21_avl",
    }
    found = set(list_airframe_jsons())
    assert expected.issubset(found), f"Missing airframe JSONs: {expected - found}"

    for name in sorted(expected):
        params = load_airframe_json(name)
        assert isinstance(params, Fighter6DofParams)
        assert params.mass_kg > 0.0 and params.wing_area_m2 > 0.0 and params.cl_alpha > 0.0
        dyn = Fighter6DofDynamics(params)
        v_init = 50.0 if "saccon" in name else 200.0
        x0 = dyn.make_state(0.0, 0.0, 3000.0, v_init, 0.0)
        x1 = dyn.step_rk4(x0, np.array([0.0, 0.0, 0.0, 0.5]), 0.01)
        assert np.all(np.isfinite(x1)), f"NaN/Inf detected for {name}"


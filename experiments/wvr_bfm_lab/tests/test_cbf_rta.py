"""RL-CBF 안전 필터 (`cbf_rta.py`) 단위 시험.

검증 항목:
1. 정상 안전 영역에서는 원 조종기 명령을 무개입(통과)함.
2. 정면 근접 충돌(MAC 임박) 시 CBF가 즉각 회피 개입해 MAC(< 30 m) 0% 달성.
3. 저속 실속 임박(V_a = 80 m/s, gamma = +30 deg) 시 노즈다운 언로드 + 최대 추력으로 실속(< 50 m/s) 0% 달성.
4. 저고도 급강하(z = 550 m, gamma = -30 deg) 시 윙레벨 + 풀업으로 Hard Deck(< 304.8 m) 0% 달성.
5. `CbfWrappedPilot` / `CbfWrappedTeam` 범용 래퍼 인터페이스 동작 확인.
"""

from __future__ import annotations

import math

import numpy as np

from experiments.wvr_bfm_lab.bfm_pilot import RuleBasedBfmPilot
from experiments.wvr_bfm_lab.cbf_rta import (
    CbfConfig,
    CbfSafetyFilter,
    CbfWrappedPilot,
    CbfWrappedTeam,
)
from experiments.wvr_bfm_lab.dof5_f16 import ALT, F16Dof5Dynamics, VA, X_E, X_N
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gnc_5dof import F16GncController, GncCommand
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig
from experiments.wvr_bfm_lab.multi_wvr_env import MultiRuleBfmTeam

DEG2RAD = math.pi / 180.0


def test_cbf_passthrough_in_safe_region() -> None:
    """정상 안전 영역에서는 원 조종기 명령과 사격 신호가 무개입 통과한다."""
    dyn = F16Dof5Dynamics(F16Params.jang_2012())
    cbf = CbfSafetyFilter(dyn, CbfConfig())

    own_x = dyn.make_state(0.0, 0.0, 3500.0, 230.0, 0.0)
    other_x = dyn.make_state(2000.0, 500.0, 3600.0, 220.0, math.pi)
    nom_cmd = GncCommand(mode="accel", acc_cmd_ned=np.array([0.0, 15.0, -5.0]), speed_mps=230.0)

    dec = cbf.filter(own_x, nom_cmd, True, [other_x])
    assert not dec.intervened
    assert dec.reason == "none"
    assert dec.cmd == nom_cmd
    assert dec.fire is True


def test_cbf_prevents_head_on_mac() -> None:
    """정면 근접 대향 충돌(MAC 임박) 시 CBF가 즉각 회피 개입해 최소 거리 >= 30 m를 유지한다."""
    dyn = F16Dof5Dynamics(F16Params.jang_2012())
    cbf = CbfSafetyFilter(dyn, CbfConfig())
    gnc_a = F16GncController(dyn, rta_enabled=True)
    gnc_b = F16GncController(dyn, rta_enabled=True)

    # 600 m 정면 대향 (상대 폐쇄속도 460 m/s -> 무개입 시 ~1.3 s 후 정면 충돌)
    xa = dyn.make_state(0.0, 0.0, 3000.0, 230.0, 0.0)
    xb = dyn.make_state(600.0, 0.0, 3000.0, 230.0, math.pi)

    nom_a = GncCommand(mode="hsa", heading_rad=0.0, speed_mps=230.0, alt_m=3000.0)
    nom_b = GncCommand(mode="hsa", heading_rad=math.pi, speed_mps=230.0, alt_m=3000.0)

    min_dist = 1e9
    intervened_any = False
    for _ in range(150):  # 3.0 s
        dec_a = cbf.filter(xa, nom_a, True, [xb], own_id_bias=0)
        if dec_a.intervened and dec_a.reason == "mac":
            intervened_any = True
            assert dec_a.fire is False
        ua = gnc_a.compute(xa, dec_a.cmd, 0.02)
        ub = gnc_b.compute(xb, nom_b, 0.02)
        xa = dyn.step_rk4(xa, ua, 0.02)
        xb = dyn.step_rk4(xb, ub, 0.02)
        d = math.hypot(float(xa[X_N] - xb[X_N]), float(xa[X_E] - xb[X_E]), float(xa[ALT] - xb[ALT]))
        min_dist = min(min_dist, d)

    assert intervened_any, "MAC CBF must trigger on head-on collision course"
    assert min_dist >= 30.0, f"MAC occurred: min_dist={min_dist:.1f} m < 30 m"


def test_cbf_prevents_low_speed_high_pitch_stall() -> None:
    """저속 실속 임박(V_a=80 m/s, gamma=+30 deg) 시 노즈다운 언로드+최대 추력으로 실속(V<50 m/s)을 차단한다."""
    dyn = F16Dof5Dynamics(F16Params.jang_2012())
    cbf = CbfSafetyFilter(dyn, CbfConfig())
    gnc = F16GncController(dyn, rta_enabled=False)  # 순수 CBF 개입 효과만 검증

    x = dyn.make_state(0.0, 0.0, 3500.0, 80.0, 0.0, gamma_rad=30.0 * DEG2RAD)
    # 원 조종기는 계속 6G 풀업 + 공회전 스로틀(위험 명령)을 요구
    bad_cmd = GncCommand(mode="maneuver", nz_cmd=6.0, mu_cmd=0.0, throttle_cmd=0.1)

    min_va = float(x[VA])
    triggered = False
    for _ in range(300):  # 6.0 s
        dec = cbf.filter(x, bad_cmd, True, [])
        if dec.intervened and dec.reason == "stall":
            triggered = True
            assert dec.cmd.nz_cmd <= 0.5
            assert dec.cmd.throttle_cmd == dyn.p.max_throttle
        u = gnc.compute(x, dec.cmd, 0.02)
        x = dyn.step_rk4(x, u, 0.02)
        min_va = min(min_va, float(x[VA]))

    assert triggered, "Stall CBF must trigger at Va=80 m/s, gamma=+30 deg"
    assert min_va >= 50.0, f"Stall occurred: min_va={min_va:.1f} m/s < 50 m/s"
    assert float(x[VA]) > 95.0, f"Aircraft failed to recover airspeed: final Va={float(x[VA]):.1f} m/s"


def test_cbf_prevents_hard_deck_violation() -> None:
    """저고도 급강하(z=550 m, gamma=-30 deg) 시 윙레벨+풀업으로 Hard Deck(304.8 m) 침범을 차단한다."""
    dyn = F16Dof5Dynamics(F16Params.jang_2012())
    cbf = CbfSafetyFilter(dyn, CbfConfig())
    gnc = F16GncController(dyn, rta_enabled=False)  # 순수 CBF 개입 효과만 검증

    x = dyn.make_state(0.0, 0.0, 550.0, 210.0, 0.0, gamma_rad=-30.0 * DEG2RAD, mu_rad=20.0 * DEG2RAD)
    # 원 조종기는 계속 강하 유지(위험 명령)
    bad_cmd = GncCommand(mode="maneuver", nz_cmd=0.5, mu_cmd=0.0, throttle_cmd=0.5)

    min_alt = float(x[ALT])
    triggered = False
    for _ in range(250):  # 5.0 s
        dec = cbf.filter(x, bad_cmd, True, [])
        if dec.intervened and dec.reason == "hard_deck":
            triggered = True
            assert dec.fire is False
        u = gnc.compute(x, dec.cmd, 0.02)
        x = dyn.step_rk4(x, u, 0.02)
        min_alt = min(min_alt, float(x[ALT]))

    assert triggered, "Hard Deck CBF must trigger at z=550 m, gamma=-30 deg"
    assert min_alt >= 304.8, f"Hard Deck violated: min_alt={min_alt:.1f} m < 304.8 m"


def test_cbf_wrapped_pilot_and_team_interfaces() -> None:
    """`CbfWrappedPilot` 및 `CbfWrappedTeam`이 기존 1:1 / 2:2 프로토콜과 100% 호환된다."""
    dyn = F16Dof5Dynamics(F16Params.jang_2012())
    wez = GunWezConfig.jang_2012()

    pilot = CbfWrappedPilot(RuleBasedBfmPilot(dyn, wez), dyn)
    pilot.reset()
    x1 = dyn.make_state(0.0, 0.0, 3000.0, 230.0, 0.0)
    x2 = dyn.make_state(1500.0, 0.0, 3000.0, 220.0, math.pi)
    cmd, fire, info = pilot.decide(x1, x2, 1.0, 511.0, 0.02)
    assert isinstance(cmd, GncCommand)
    assert isinstance(fire, bool)
    assert "cbf_intervened" in info

    team = CbfWrappedTeam(MultiRuleBfmTeam(dyn, 2, wez), dyn)
    team.reset()
    own_s = [dyn.make_state(0.0, -300.0, 3000.0, 230.0, 0.0), dyn.make_state(0.0, 300.0, 3100.0, 230.0, 0.0)]
    opp_s = [dyn.make_state(2500.0, -300.0, 3000.0, 220.0, math.pi), dyn.make_state(2500.0, 300.0, 3100.0, 220.0, math.pi)]
    cmds, fires, tgts = team.decide_team(
        own_s, np.ones(2, dtype=bool), np.ones(2), np.full(2, 511.0),
        opp_s, np.ones(2, dtype=bool), np.ones(2), 0.02,
    )
    assert len(cmds) == 2 and len(fires) == 2 and len(tgts) == 2

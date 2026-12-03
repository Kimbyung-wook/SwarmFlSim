"""TC-AGT-178~181: Aerosonde 6-DoF 이중 유도·제어법칙(Law 1 Cascade PID, Law 2 Three-Loop Topology),
Anti-windup, Bumpless 전환 및 AgentRuntime 연동 시험 (IMP-AGT-073, DEC-126).
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from swarm.v1 import common_pb2, entity_pb2, sim_pb2, vi_pb2
from swarm_agent.dof6_control import (
    AutopilotInput,
    AutopilotParam,
    AutopilotState,
    PidInput,
    PidParam,
    PidState,
    autopilot_update,
    bank_angle_error,
    compute_trim_6dof,
    euler_to_quat,
    pid_update,
    quat_to_euler,
    quat_to_rot,
    rk4_step_6dof,
)
from swarm_agent.dof6_fa import Dof6PidFlightAutonomy, Dof6ThreeLoopFlightAutonomy
from swarm_agent.fa import DefaultFlightAutonomy
from swarm_agent.plugins import PluginRegistry
from swarm_agent.testing import Harness, make_scenario, put_sim_command
from swarm_api import keys, racetrack
from swarm_api.geo import G_MPS2, ned_offset, offset_geo, wrap_pi_s

S = common_pb2
LAT0, LON0 = 37.5, 128.0


class AerosondeBody:
    """폐루프 6-DoF Aerosonde 플랜트 (구동기 25 rad/s + 엔진 0.3 s 포함, 50 Hz RK4)."""

    def __init__(self, va: float = 25.0, alt: float = 500.0, course_deg: float = 0.0,
                 wind: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> None:
        self.origin_lat, self.origin_lon = LAT0, LON0
        self.wind = wind
        tr = compute_trim_6dof(va)
        psi = math.radians(course_deg)
        q = euler_to_quat(tr["phi"], tr["theta"], psi)
        self.x = np.array([
            0.0, 0.0, -alt,
            va * math.cos(tr["alpha"]), 0.0, va * math.sin(tr["alpha"]),
            q[0], q[1], q[2], q[3],
            0.0, 0.0, 0.0,
        ], dtype=float)
        self.act = np.array([tr["aileron"], tr["elevator"], tr["rudder"], tr["throttle"]], dtype=float)
        self.frame = 0

    @property
    def lat_lon_alt(self) -> tuple[float, float, float]:
        lat, lon = offset_geo(self.origin_lat, self.origin_lon, float(self.x[0]), float(self.x[1]))
        return float(lat), float(lon), float(-self.x[2])

    @property
    def v_ned(self) -> np.ndarray:
        return quat_to_rot(self.x[6:10]) @ self.x[3:6] + np.asarray(self.wind, dtype=float)

    @property
    def airspeed(self) -> float:
        return float(np.linalg.norm(self.x[3:6]))

    @property
    def course(self) -> float:
        v = self.v_ned
        return math.atan2(float(v[1]), float(v[0]))

    @property
    def euler(self) -> tuple[float, float, float]:
        return quat_to_euler(self.x[6:10])

    def nav(self) -> vi_pb2.NavigationReport:
        n = vi_pb2.NavigationReport()
        n.header.frame = self.frame
        k = n.kinematics
        lat, lon, alt = self.lat_lon_alt
        k.position.lat_deg, k.position.lon_deg, k.position.alt_m = lat, lon, alt
        v = self.v_ned
        k.velocity_ned_mps.x, k.velocity_ned_mps.y, k.velocity_ned_mps.z = float(v[0]), float(v[1]), float(v[2])
        k.attitude.w, k.attitude.x, k.attitude.y, k.attitude.z = (
            float(self.x[6]), float(self.x[7]), float(self.x[8]), float(self.x[9]))
        k.angular_rate_frd_rps.x, k.angular_rate_frd_rps.y, k.angular_rate_frd_rps.z = (
            float(self.x[10]), float(self.x[11]), float(self.x[12]))
        return n

    def apply(self, out, dt: float) -> None:
        assert out.WhichOneof("cmd") == "actuator"
        ac = out.actuator
        cmd = np.array([ac.aileron, ac.elevator, ac.rudder, ac.throttle], dtype=float)
        self.x, self.act = rk4_step_6dof(self.x, self.act, cmd, dt, wind=self.wind)
        assert np.all(np.isfinite(self.x))
        self.frame += 1


def _fly(fa, body: AerosondeBody, seconds: float, dt: float = 0.02):
    statuses = []
    for _ in range(round(seconds / dt)):
        out = fa.step(body.nav(), dt)
        body.apply(out, dt)
        statuses.extend(fa.pending_status())
    return statuses


# ================================================================== TC-AGT-178: Law 1 (Cascade PID)
def test_tc_agt_178_law1_cascade_pid_hsa():
    """Law 1 Cascade PID: HSA 침로·속도·고도 동시 수렴 + YZ 평면 투영 φ̃ 부호 검증."""
    # 동체 YZ 투영: 오른쪽 횡가속도 명령(f_y > 0, f_z < 0) → 양의 φ̃ (우측 뱅크)
    phit_r, _ = bank_angle_error(np.array([0.0, 5.0, -G_MPS2]))
    phit_l, _ = bank_angle_error(np.array([0.0, -5.0, -G_MPS2]))
    assert phit_r > 0.4 and phit_l < -0.4 and phit_r == pytest.approx(-phit_l, abs=1e-9)

    fa = Dof6PidFlightAutonomy()
    cap = fa.on_init("uav-001", {})
    assert cap.supports_hsa and cap.supports_waypoint and cap.supports_curve
    body = AerosondeBody(va=25.0, alt=500.0, course_deg=0.0)
    cmd = vi_pb2.FlightCommand(command_id="hsa-1")
    cmd.hsa.heading_deg = 90.0
    cmd.hsa.speed_mps = 28.0
    cmd.hsa.altitude_m = 535.0
    assert fa.on_command(cmd).state == S.COMMAND_STATE_ACCEPTED

    st = _fly(fa, body, 60.0)
    assert [s.state for s in st] == [S.COMMAND_STATE_EXECUTING]
    assert abs(math.degrees(wrap_pi_s(body.course - math.radians(90.0)))) < 2.5
    assert body.airspeed == pytest.approx(28.0, abs=0.4)
    assert body.lat_lon_alt[2] == pytest.approx(535.0, abs=1.5)


def test_tc_agt_178_law1_cascade_pid_waypoint_and_orbit_and_racetrack():
    """Law 1 Cascade PID: Waypoint 순차 통과·완료 후 선회, Orbit CW/CCW, Racetrack 추종."""
    # 1) Waypoint 3점 통과
    fa = Dof6PidFlightAutonomy()
    fa.on_init("uav-001", {})
    body = AerosondeBody(va=25.0, alt=500.0, course_deg=0.0)
    cmd = vi_pb2.FlightCommand(command_id="wp-1")
    pts = [(700.0, 0.0), (700.0, 700.0), (0.0, 700.0)]
    for n, e in pts:
        wp = cmd.waypoint.waypoints.add(acceptance_radius_m=80.0, speed_mps=25.0)
        la, lo = offset_geo(LAT0, LON0, n, e)
        wp.position.lat_deg, wp.position.lon_deg, wp.position.alt_m = float(la), float(lo), 520.0
    fa.on_command(cmd)
    closest = [math.inf] * 3
    statuses = []
    for _ in range(round(160.0 / 0.02)):
        body.apply(fa.step(body.nav(), 0.02), 0.02)
        statuses.extend(fa.pending_status())
        for i, (n, e) in enumerate(pts):
            closest[i] = min(closest[i], math.hypot(float(body.x[0]) - n, float(body.x[1]) - e))
    assert [s.state for s in statuses] == [S.COMMAND_STATE_EXECUTING, S.COMMAND_STATE_COMPLETED]
    assert all(c < 130.0 for c in closest), closest
    assert body.lat_lon_alt[2] == pytest.approx(520.0, abs=3.0)

    # 2) Orbit CW & CCW
    for direction, sign in ((vi_pb2.TURN_DIRECTION_CW, 1.0), (vi_pb2.TURN_DIRECTION_CCW, -1.0)):
        fa_o = Dof6PidFlightAutonomy()
        fa_o.on_init("uav-001", {})
        body_o = AerosondeBody(va=25.0, alt=500.0, course_deg=0.0)
        ocmd = vi_pb2.FlightCommand(command_id="orb-1")
        o = ocmd.curve.orbit
        la, lo = offset_geo(LAT0, LON0, 500.0, 300.0)
        o.center.lat_deg, o.center.lon_deg, o.center.alt_m = float(la), float(lo), 500.0
        o.radius_m, o.direction = 250.0, direction
        fa_o.on_command(ocmd)
        _fly(fa_o, body_o, 75.0)
        radii, dchi_sum = [], 0.0
        for _ in range(round(30.0 / 0.02)):
            c0 = body_o.course
            body_o.apply(fa_o.step(body_o.nav(), 0.02), 0.02)
            dchi_sum += wrap_pi_s(body_o.course - c0)
            radii.append(math.hypot(float(body_o.x[0]) - 500.0, float(body_o.x[1]) - 300.0))
        assert max(abs(r - 250.0) for r in radii) < 25.0
        assert math.copysign(1.0, dchi_sum) == sign

    # 3) Racetrack
    fa_r = Dof6PidFlightAutonomy()
    fa_r.on_init("uav-001", {})
    body_r = AerosondeBody(va=25.0, alt=500.0, course_deg=0.0)
    rcmd = vi_pb2.FlightCommand(command_id="rt-1")
    rt = rcmd.curve.racetrack
    la, lo = offset_geo(LAT0, LON0, 400.0, 250.0)
    rt.center.lat_deg, rt.center.lon_deg, rt.center.alt_m = float(la), float(lo), 510.0
    rt.radius_m, rt.leg_length_m, rt.axis_heading_deg = 220.0, 400.0, 0.0
    rt.direction = vi_pb2.TURN_DIRECTION_CW
    fa_r.on_command(rcmd)
    _fly(fa_r, body_r, 80.0)
    errs = []
    for _ in range(round(40.0 / 0.02)):
        body_r.apply(fa_r.step(body_r.nav(), 0.02), 0.02)
        errs.append(racetrack.path_error(float(body_r.x[0]) - 400.0, float(body_r.x[1]) - 250.0,
                                         220.0, 400.0, 0.0))
    assert max(errs) < 35.0
    assert body_r.lat_lon_alt[2] == pytest.approx(510.0, abs=3.0)


# ================================================================== TC-AGT-179: Law 2 (Three-Loop Topology, L1/PN/PNG)
@pytest.mark.parametrize("guidance_law", ["l1", "pn", "png"])
def test_tc_agt_179_law2_three_loop_all_guidance_laws(guidance_law):
    """Law 2 Three-Loop Topology: L1 / PN / PNG 3종 유도법칙으로 HSA·Waypoint·Orbit 추종."""
    # HSA
    fa = Dof6ThreeLoopFlightAutonomy()
    fa.on_init("uav-001", {"guidance_law": guidance_law, "turn_mode": "bank"})
    body = AerosondeBody(va=25.0, alt=500.0, course_deg=0.0)
    cmd = vi_pb2.FlightCommand(command_id="hsa-ap3")
    cmd.hsa.heading_deg, cmd.hsa.speed_mps, cmd.hsa.altitude_m = 60.0, 27.0, 530.0
    fa.on_command(cmd)
    _fly(fa, body, 55.0)
    assert abs(math.degrees(wrap_pi_s(body.course - math.radians(60.0)))) < 3.0
    assert body.airspeed == pytest.approx(27.0, abs=0.5)
    assert body.lat_lon_alt[2] == pytest.approx(530.0, abs=2.0)

    # Waypoint 2점
    fa_w = Dof6ThreeLoopFlightAutonomy()
    fa_w.on_init("uav-001", {"guidance_law": guidance_law})
    body_w = AerosondeBody(va=25.0, alt=500.0, course_deg=0.0)
    wcmd = vi_pb2.FlightCommand(command_id="wp-ap3")
    for n, e in [(650.0, 0.0), (650.0, 650.0)]:
        wp = wcmd.waypoint.waypoints.add(acceptance_radius_m=90.0)
        la, lo = offset_geo(LAT0, LON0, n, e)
        wp.position.lat_deg, wp.position.lon_deg, wp.position.alt_m = float(la), float(lo), 500.0
    fa_w.on_command(wcmd)
    st = _fly(fa_w, body_w, 110.0)
    assert [s.state for s in st] == [S.COMMAND_STATE_EXECUTING, S.COMMAND_STATE_COMPLETED]

    # Orbit R=250 m
    fa_o = Dof6ThreeLoopFlightAutonomy()
    fa_o.on_init("uav-001", {"guidance_law": guidance_law})
    body_o = AerosondeBody(va=25.0, alt=500.0, course_deg=0.0)
    ocmd = vi_pb2.FlightCommand(command_id="orb-ap3")
    o = ocmd.curve.orbit
    la, lo = offset_geo(LAT0, LON0, 450.0, 250.0)
    o.center.lat_deg, o.center.lon_deg, o.center.alt_m = float(la), float(lo), 500.0
    o.radius_m, o.direction = 250.0, vi_pb2.TURN_DIRECTION_CW
    fa_o.on_command(ocmd)
    _fly(fa_o, body_o, 80.0)
    radii = []
    for _ in range(round(30.0 / 0.02)):
        body_o.apply(fa_o.step(body_o.nav(), 0.02), 0.02)
        radii.append(math.hypot(float(body_o.x[0]) - 450.0, float(body_o.x[1]) - 250.0))
    assert max(abs(r - 250.0) for r in radii) < 35.0


def test_tc_agt_179_law2_flat_skid_to_turn_and_racetrack():
    """Law 2 Three-Loop: 수평 선회(flat, STT)는 |φ|<5° 유지, 뱅크 선회 레이스트랙 추종."""
    # Flat (skid-to-turn) on wide orbit R=350 m (V^2/R = 1.79 m/s^2 < a_flat_max = 3.0)
    fa_f = Dof6ThreeLoopFlightAutonomy()
    fa_f.on_init("uav-001", {"guidance_law": "l1", "turn_mode": "flat"})
    body_f = AerosondeBody(va=25.0, alt=500.0, course_deg=0.0)
    ocmd = vi_pb2.FlightCommand(command_id="flat-orb")
    o = ocmd.curve.orbit
    la, lo = offset_geo(LAT0, LON0, 0.0, 350.0)
    o.center.lat_deg, o.center.lon_deg, o.center.alt_m = float(la), float(lo), 500.0
    o.radius_m, o.direction = 350.0, vi_pb2.TURN_DIRECTION_CW
    fa_f.on_command(ocmd)
    max_phi = 0.0
    c0 = body_f.course
    dchi = 0.0
    for _ in range(round(50.0 / 0.02)):
        prev_c = body_f.course
        body_f.apply(fa_f.step(body_f.nav(), 0.02), 0.02)
        dchi += wrap_pi_s(body_f.course - prev_c)
        max_phi = max(max_phi, abs(math.degrees(body_f.euler[0])))
    assert max_phi < 5.0, f"flat turn bank too large: {max_phi:.2f} deg"
    assert dchi > math.radians(100.0)  # 요 채널로 실제 시계 선회

    # Racetrack with PNG + Three-Loop
    fa_r = Dof6ThreeLoopFlightAutonomy()
    fa_r.on_init("uav-001", {"guidance_law": "png", "turn_mode": "bank"})
    body_r = AerosondeBody(va=25.0, alt=500.0, course_deg=0.0)
    rcmd = vi_pb2.FlightCommand(command_id="rt-ap3")
    rt = rcmd.curve.racetrack
    la, lo = offset_geo(LAT0, LON0, 400.0, 250.0)
    rt.center.lat_deg, rt.center.lon_deg, rt.center.alt_m = float(la), float(lo), 500.0
    rt.radius_m, rt.leg_length_m, rt.axis_heading_deg = 220.0, 400.0, 0.0
    rt.direction = vi_pb2.TURN_DIRECTION_CW
    fa_r.on_command(rcmd)
    _fly(fa_r, body_r, 80.0)
    errs = []
    for _ in range(round(40.0 / 0.02)):
        body_r.apply(fa_r.step(body_r.nav(), 0.02), 0.02)
        errs.append(racetrack.path_error(float(body_r.x[0]) - 400.0, float(body_r.x[1]) - 250.0,
                                         220.0, 400.0, 0.0))
    assert max(errs) < 35.0


# ================================================================== TC-AGT-180: Anti-windup 회복 비교
def test_tc_agt_180_anti_windup_unit_pid_and_three_loop():
    """포화 후 명령 반전 시 AW ON(clamping / back-calculation)이 AW OFF보다 즉시 포화 이탈·낮은 IAE."""
    dt = 0.01

    def run_pid(aw_enable: bool, aw_tt: float = 0.0):
        # ../bumpless/claude_work/ANTI_WINDUP.md §6 검증 플랜트
        p = PidParam(Kp=1.0, Ki=2.0, Kd=0.1, u_min=-3.0, u_max=3.0, aw_enable=aw_enable, aw_tt=aw_tt)
        s = PidState()
        x, y_prev = 0.0, 0.0
        exit_t = None
        iae = 0.0
        for k in range(2000):
            t = k * dt
            r = 5.0 if t < 6.0 else 0.0
            y = 0.5 * x
            dydt = (y - y_prev) / dt if k > 0 else 0.0
            y_prev = y
            u = pid_update(s, p, PidInput(r, y, dydt, dt))
            if t >= 6.0:
                iae += abs(r - y) * dt
                if exit_t is None and u < p.u_max - 1e-6:
                    exit_t = t - 6.0
            x = 0.99 * x + 0.01 * u
        return exit_t, iae, s.I

    exit_off, iae_off, _ = run_pid(False)
    exit_clamp, iae_clamp, _ = run_pid(True, 0.0)
    exit_bc, iae_bc, _ = run_pid(True, 0.05)
    assert exit_clamp is not None and exit_bc is not None
    assert exit_clamp < 0.05 and exit_bc < 0.15
    assert exit_off is None or exit_off > 0.5
    assert iae_clamp < iae_off * 0.7 and iae_bc < iae_off * 0.75

    # D항 제외 검증 (ANTI_WINDUP.md §8)
    s_d = PidState()
    p_d = PidParam(Kp=1.0, Ki=2.0, Kd=0.5, Trim=0.0, u_min=-3.0, u_max=3.0, aw_enable=True)
    pid_update(s_d, p_d, PidInput(r=5.0, y=0.0, dydt=20.0, dT=0.01))
    assert s_d.sat == +1 and s_d.I == pytest.approx(3.0 - 5.0, abs=1e-9)  # D=-10이 I에 섞이지 않음

    # Three-Loop Topology anti-windup: 포화 유지 후 명령 반전 시 즉시 포화 이탈
    def run_ap3(aw_enable: bool, aw_tt: float = 0.0):
        p = AutopilotParam(Kdc=1.18, Kacc=0.22, Ksyn=5.0, Krate=0.16,
                           u_min=-0.5, u_max=0.5, aw_enable=aw_enable, aw_tt=aw_tt)
        s = AutopilotState()
        for _ in range(300):  # 3 s 포화 유지
            autopilot_update(s, p, AutopilotInput(acc_cmd=50.0, acc=0.0, rate=0.0, dT=dt))
        i_sat = s.I
        # 명령 반전 후 포화 이탈까지 소요 스텝
        steps_to_exit: int | None = None
        for k in range(300):
            u = autopilot_update(s, p, AutopilotInput(acc_cmd=-20.0, acc=0.0, rate=0.0, dT=dt))
            if u < p.u_max - 1e-6:
                steps_to_exit = k + 1
                break
        return i_sat, steps_to_exit

    i_off, ex_off = run_ap3(False)
    i_on, ex_on = run_ap3(True, 0.0)
    i_bc, ex_bc = run_ap3(True, 0.05)
    assert i_on < i_off * 0.1 and i_bc < i_off * 0.15
    assert ex_on == 1 and ex_bc is not None and ex_bc <= 10
    assert ex_off is None or ex_off > 100


def test_tc_agt_180_closed_loop_6dof_saturation_recovery():
    """6-DoF 폐루프 대고도 명령(+80 m, γ_cmd 포화)에서 AW ON이 AW OFF보다 오버슈트를 억제한다."""
    def run_alt_step(aw_enable: bool):
        fa = Dof6PidFlightAutonomy()
        fa.on_init("uav-001", {"anti_windup": aw_enable})
        body = AerosondeBody(va=25.0, alt=500.0, course_deg=0.0)
        # 먼저 1초 수평 트림 유지로 제어기 투입 완료 (bumpless 초기 조건 해소)
        _fly(fa, body, 1.0)
        cmd = vi_pb2.FlightCommand(command_id="big-alt")
        cmd.hsa.heading_deg, cmd.hsa.speed_mps, cmd.hsa.altitude_m = 0.0, 25.0, 580.0
        fa.on_command(cmd)
        alts = []
        for _ in range(round(50.0 / 0.02)):
            body.apply(fa.step(body.nav(), 0.02), 0.02)
            alts.append(body.lat_lon_alt[2])
        return max(alts) - 580.0, abs(alts[-1] - 580.0)

    os_on, err_on = run_alt_step(True)
    os_off, _ = run_alt_step(False)
    assert err_on < 2.0
    assert os_on < os_off, f"expected AW ON overshoot ({os_on:.2f}m) < AW OFF ({os_off:.2f}m)"


# ================================================================== TC-AGT-181: Bumpless 전환 & Runtime 통합
def test_tc_agt_181_bumpless_mode_switch_pid_and_three_loop():
    """선회 중 실행 중 제어법칙 전환(pid → three_loop → pid)에서 bumpless=True가 조종면 점프를 억제한다."""
    def run_switch(bumpless: bool):
        fa = Dof6PidFlightAutonomy()
        fa.on_init("uav-001", {"bumpless": bumpless})
        body = AerosondeBody(va=25.0, alt=500.0, course_deg=0.0)
        ocmd = vi_pb2.FlightCommand(command_id="sw-orb")
        o = ocmd.curve.orbit
        la, lo = offset_geo(LAT0, LON0, 400.0, 250.0)
        o.center.lat_deg, o.center.lon_deg, o.center.alt_m = float(la), float(lo), 500.0
        o.radius_m, o.direction = 250.0, vi_pb2.TURN_DIRECTION_CW
        fa.on_command(ocmd)
        jumps = []
        prev_out = None
        for k in range(round(60.0 / 0.02)):
            if k == 1000:  # t = 20 s: 선회 중 pid → three_loop
                fa.on_params({"control_law": "three_loop"}, {"control_law": "three_loop"})
            elif k == 2000:  # t = 40 s: 선회 중 three_loop → pid
                fa.on_params({"control_law": "pid"}, {"control_law": "pid"})
            out = fa.step(body.nav(), 0.02)
            ac = out.actuator
            cur = np.array([ac.aileron, ac.elevator, ac.rudder, ac.throttle])
            if k in (1000, 2000) and prev_out is not None:
                jumps.append(float(np.max(np.abs(cur[:3] - prev_out[:3]))))
            prev_out = cur
            body.apply(out, 0.02)
        return jumps, abs(body.lat_lon_alt[2] - 500.0)

    jumps_bump, alt_err_bump = run_switch(True)
    jumps_nobump, _ = run_switch(False)
    assert max(jumps_bump) < max(jumps_nobump)
    assert max(jumps_bump) < math.radians(3.0)
    assert alt_err_bump < 3.0


def test_tc_agt_181_runtime_entry_points_default_fa_and_determinism():
    """AgentRuntime에서 dof6_pid·dof6_3loop·default(6-DoF 자동 위임) 플러그인 실행 및 lockstep 결정론."""
    reg = PluginRegistry()
    fa_names = reg.names("swarm.fa")
    assert {"default", "dof6_pid", "dof6_3loop"} <= set(fa_names)

    for fa_plugin in ("", "dof6_pid", "dof6_3loop"):
        def run_once():
            sc = make_scenario(1, ma_plugin="waypoint", speed_mps=25.0, course_deg=0.0,
                               dynamics=entity_pb2.DYNAMICS_KIND_DOF6)
            sc.entities[1].airframe = "aerosonde"
            if fa_plugin:
                sc.entities[1].autonomy.fa_plugin = fa_plugin
            h = Harness(sc)
            controls = []
            h.bus.subscribe(keys.CONTROL_BATCH_ALL, lambda s: controls.append(s.payload))
            h.run_s(3.0)
            b = h.core.bodies["uav-001"]
            return controls, b.lat, b.lon, b.alt

        c1, lat1, lon1, alt1 = run_once()
        c2, lat2, lon2, alt2 = run_once()
        assert c1 == c2  # lockstep 바이트 결정론
        assert len(c1) == 150
        assert abs(alt1 - 1500.0) < 5.0
        assert math.hypot(*ned_offset(37.5, 128.0, lat1, lon1)) > 50.0

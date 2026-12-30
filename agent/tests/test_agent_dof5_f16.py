"""TC-AGT-199: 5-DoF F-16 FA 플러그인 (`dof5_f16`, IMP-AGT-090, OPN-098 A안) 단위 시험."""

from __future__ import annotations

import math

import pytest

from swarm.v1 import common_pb2, entity_pb2, vi_pb2
from swarm_agent.dof5_f16_fa import Dof5F16FlightAutonomy
from swarm_agent.fa import DefaultFlightAutonomy
from swarm_agent.plugins import PluginRegistry


def _make_nav(
    lat: float = 37.5,
    lon: float = 128.45,
    alt: float = 3000.0,
    vn: float = 230.0,
    ve: float = 0.0,
    vd: float = 0.0,
    roll_rad: float = 0.0,
) -> vi_pb2.NavigationReport:
    half = 0.5 * roll_rad
    return vi_pb2.NavigationReport(
        kinematics=entity_pb2.KinematicState(
            position=common_pb2.Geodetic(lat_deg=lat, lon_deg=lon, alt_m=alt),
            velocity_ned_mps=common_pb2.Vec3(x=vn, y=ve, z=vd),
            attitude=common_pb2.Quaternion(w=math.cos(half), x=math.sin(half), y=0.0, z=0.0),
        )
    )


def test_tc_agt_199_entry_point_and_attitude_cmd_contract() -> None:
    reg = PluginRegistry()
    fa_cls = reg.fa_class("dof5_f16")
    assert fa_cls is Dof5F16FlightAutonomy
    fa = fa_cls()
    cap = fa.on_init("uav-f16-01", {})
    assert cap.max_speed_mps == pytest.approx(720.0)
    assert cap.max_altitude_m == pytest.approx(20000.0)
    assert cap.supports_hsa and cap.supports_waypoint and cap.supports_curve

    # HSA 명령 -> OPN-098 A안 AttitudeCmd 출력 및 범위 검증
    st = fa.on_command(
        vi_pb2.FlightCommand(
            command_id="cmd-1",
            hsa=vi_pb2.HsaCommand(heading_deg=90.0, speed_mps=250.0, altitude_m=3200.0),
        )
    )
    assert st.state == common_pb2.COMMAND_STATE_ACCEPTED

    out = fa.step(_make_nav(), dt_s=0.02)
    assert out.WhichOneof("cmd") == "attitude"
    att = out.attitude
    assert math.isfinite(att.roll_rad) and abs(att.roll_rad) <= math.radians(85.0) + 1e-6
    assert math.radians(-10.0) - 1e-6 <= att.pitch_rad <= math.radians(20.0) + 1e-6
    assert att.yaw_rate_rps == 0.0
    assert 0.0 <= att.throttle <= 1.5
    # 우측(+90 deg) 선회 -> 양(+) 뱅크각
    assert att.roll_rad > 0.2


def test_tc_agt_199_hard_deck_rta_and_default_delegation() -> None:
    fa = Dof5F16FlightAutonomy()
    fa.on_init("uav-f16-02", {"hard_deck_m": 304.8, "rta_enabled": True})
    fa.on_command(
        vi_pb2.FlightCommand(
            command_id="dive",
            hsa=vi_pb2.HsaCommand(heading_deg=90.0, speed_mps=230.0, altitude_m=100.0),
        )
    )
    # 저고도(450 m) 급강하(-120 m/s 하강 -> vd=+120) -> RTA 발동: 날개 수평(roll=0) + 양(+) 받음각 풀업
    out = fa.step(_make_nav(alt=450.0, vn=200.0, ve=0.0, vd=120.0, roll_rad=0.1), dt_s=0.02)
    assert out.attitude.roll_rad == pytest.approx(0.0, abs=1e-6)
    assert out.attitude.pitch_rad > math.radians(5.0)

    # DefaultFlightAutonomy도 DYNAMICS_KIND_DOF5 전달 시 자동 위임
    dfa = DefaultFlightAutonomy()
    cap = dfa.on_init("uav-f16-03", {"dynamics": "DYNAMICS_KIND_DOF5"})
    assert cap.max_speed_mps == pytest.approx(720.0)
    out2 = dfa.step(_make_nav(), dt_s=0.02)
    assert out2.WhichOneof("cmd") == "attitude"

    # 저속·고피치(95 m/s, +35 deg 상승) 에너지 보호 RTA: 날개 수평(roll=0) + 최대 추력(1.5) + 언로드(저받음각)
    fa2 = Dof5F16FlightAutonomy()
    fa2.on_init("uav-f16-04", {"hard_deck_m": 304.8, "rta_enabled": True})
    fa2.on_command(
        vi_pb2.FlightCommand(
            command_id="climb",
            hsa=vi_pb2.HsaCommand(heading_deg=90.0, speed_mps=230.0, altitude_m=8000.0),
        )
    )
    v_up = 95.0 * math.sin(math.radians(35.0))
    v_hor = 95.0 * math.cos(math.radians(35.0))
    out3 = fa2.step(_make_nav(alt=3000.0, vn=v_hor, ve=0.0, vd=-v_up, roll_rad=0.4), dt_s=0.02)
    assert out3.attitude.roll_rad == pytest.approx(0.0, abs=1e-6)
    assert out3.attitude.throttle == pytest.approx(1.5, abs=1e-6)


@pytest.mark.parametrize(
    ("airframe", "exp_mass", "exp_wing", "exp_nz", "exp_alpha_deg"),
    [
        ("f16", 8272.6, 27.87, 9.0, 20.0),
        ("fa18", 14800.0, 37.16, 7.5, 35.0),
        ("f15", 16500.0, 56.50, 9.0, 22.0),
        ("red_degraded", 11500.0, 27.87, 7.0, 18.0),
    ],
)
def test_tc_agt_203_dof5_fa_multi_airframe_presets(
    airframe: str, exp_mass: float, exp_wing: float, exp_nz: float, exp_alpha_deg: float
) -> None:
    """TC-AGT-203: airframe(f16/fa18/f15/red_degraded)별 기체 파라미터 자동 정합 및 비행 제어."""
    fa = Dof5F16FlightAutonomy()
    fa.on_init(f"uav-{airframe}", {"airframe": airframe})
    assert fa.p["mass_kg"] == pytest.approx(exp_mass)
    assert fa.p["wing_area_m2"] == pytest.approx(exp_wing)
    assert fa.p["nz_max"] == pytest.approx(exp_nz)
    assert fa.p["alpha_max_deg"] == pytest.approx(exp_alpha_deg)

    fa.on_command(
        vi_pb2.FlightCommand(
            command_id="turn",
            hsa=vi_pb2.HsaCommand(heading_deg=90.0, speed_mps=230.0, altitude_m=3200.0),
        )
    )
    out = fa.step(_make_nav(), dt_s=0.02)
    assert out.WhichOneof("cmd") == "attitude"
    assert math.isfinite(out.attitude.pitch_rad)
    assert math.radians(-10.0) - 1e-6 <= out.attitude.pitch_rad <= math.radians(exp_alpha_deg) + 1e-6
    assert 0.0 <= out.attitude.throttle <= 1.5

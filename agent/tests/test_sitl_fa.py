"""TC-SITL-002: 순수 Python MAVLink v2 코덱 · PX4/ArduPilot SITL FA · Mock PX4 SIH 양방향 왕복 시험."""

from __future__ import annotations

import math
import socket
import time

import pytest

from swarm.v1 import common_pb2, entity_pb2, vi_pb2
from swarm_agent.mavlink_v2 import (
    MAV_CMD_DO_ORBIT,
    MAV_CMD_DO_REPOSITION,
    MAV_CMD_NAV_LOITER_UNLIM,
    MSG_ATTITUDE_QUATERNION,
    MSG_COMMAND_LONG,
    MSG_GLOBAL_POSITION_INT,
    MSG_HEARTBEAT,
    MSG_SYS_STATUS,
    decode_message,
    encode_message,
)
from swarm_agent.mock_px4_sitl import MockPx4SihSwarm, MockVehicleConfig
from swarm_agent.plugins import PluginRegistry
from swarm_agent.sitl_fa import ArduPilotSitlFlightAutonomy, Px4SitlFlightAutonomy


def _free_udp_ports(n: int) -> list[int]:
    socks = []
    ports = []
    try:
        for _ in range(n):
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(("127.0.0.1", 0))
            socks.append(s)
            ports.append(s.getsockname()[1])
        return ports
    finally:
        for s in socks:
            s.close()


def _dummy_nav(lat: float = 37.5, lon: float = 128.45, alt: float = 500.0) -> vi_pb2.NavigationReport:
    return vi_pb2.NavigationReport(
        kinematics=entity_pb2.KinematicState(
            position=common_pb2.Geodetic(lat_deg=lat, lon_deg=lon, alt_m=alt),
            velocity_ned_mps=common_pb2.Vec3(x=22.0, y=0.0, z=0.0),
            attitude=common_pb2.Quaternion(w=1.0, x=0.0, y=0.0, z=0.0),
        )
    )


def test_tc_sitl_002_mavlink_v2_codec_crc_and_zero_trim() -> None:
    """MAVLink v2 0xFD 헤더 · zero-trimming · X.25 CRC16+CRC_EXTRA 정합 및 변조 거부."""
    pkt = encode_message(
        MSG_GLOBAL_POSITION_INT,
        {
            "time_boot_ms": 12345,
            "lat": int(37.5123456 * 1e7),
            "lon": int(128.4567890 * 1e7),
            "alt": 1234500,
            "relative_alt": 500000,
            "vx": 2250,
            "vy": -350,
            "vz": -120,
            "hdg": 9025,
        },
        sysid=1,
        compid=1,
        seq=7,
    )
    assert pkt[0] == 0xFD
    frame = decode_message(pkt)
    assert frame is not None
    assert frame.msgid == MSG_GLOBAL_POSITION_INT
    assert frame.sysid == 1
    assert frame.fields["lat"] == int(37.5123456 * 1e7)
    assert frame.fields["alt"] == 1234500
    assert frame.fields["vx"] == 2250
    assert frame.fields["vy"] == -350

    # CRC 1비트 변조 시 거부
    bad = bytearray(pkt)
    bad[-1] ^= 0x01
    assert decode_message(bytes(bad)) is None

    # ATTITUDE_QUATERNION + HEARTBEAT + SYS_STATUS 왕복
    q_pkt = encode_message(
        MSG_ATTITUDE_QUATERNION,
        {"time_boot_ms": 100, "q1": 0.92388, "q2": 0.0, "q3": 0.0, "q4": 0.38268, "yawspeed": 0.15},
    )
    qf = decode_message(q_pkt)
    assert qf is not None
    assert qf.fields["q1"] == pytest.approx(0.92388, abs=1e-4)
    assert qf.fields["yawspeed"] == pytest.approx(0.15, abs=1e-5)

    hb = decode_message(encode_message(MSG_HEARTBEAT, {"type": 1, "autopilot": 12, "base_mode": 0x81}))
    assert hb is not None and hb.fields["base_mode"] == 0x81
    ss = decode_message(encode_message(MSG_SYS_STATUS, {"battery_remaining": 88}))
    assert ss is not None and ss.fields["battery_remaining"] == 88


def test_tc_sitl_002_px4_and_ardupilot_fa_vi_roundtrip() -> None:
    """PX4/ArduPilot SITL FA 플러그인 등록 · VI 4종 명령 MAVLink UDP 왕복 · ExternalState 좌표/단위 정합."""
    reg = PluginRegistry()
    assert reg.fa_class("px4_sitl") is Px4SitlFlightAutonomy
    assert reg.fa_class("ardupilot_sitl") is ArduPilotSitlFlightAutonomy

    bind_p, sitl_p, bind_a, sitl_a = _free_udp_ports(4)
    swarm = MockPx4SihSwarm([
        MockVehicleConfig(0, 37.500, 128.450, 500.0, heading_deg=0.0, speed_mps=22.0,
                          listen_port=sitl_p, target_port=bind_p),
        MockVehicleConfig(1, 37.500, 128.460, 500.0, heading_deg=0.0, speed_mps=22.0,
                          listen_port=sitl_a, target_port=bind_a),
    ])
    fa_px4 = Px4SitlFlightAutonomy()
    fa_ap = ArduPilotSitlFlightAutonomy()
    try:
        cap = fa_px4.on_init("uav-001", {
            "sitl_bind_port": bind_p, "sitl_target_host": "127.0.0.1", "sitl_target_port": sitl_p, "sitl_sysid": 1,
        })
        assert cap.supports_hsa and cap.supports_waypoint and cap.supports_curve
        fa_ap.on_init("uav-002", {
            "sitl_bind_port": bind_a, "sitl_target_host": "127.0.0.1", "sitl_target_port": sitl_a, "sitl_sysid": 2,
        })
        swarm.start()

        # 1) ExternalState 수신 대기 및 좌표·단위·쿼터니언 정규화 검증
        ext = None
        deadline = time.monotonic() + 2.0
        while ext is None and time.monotonic() < deadline:
            ext = fa_px4.poll_external_state()
            time.sleep(0.02)
        assert ext is not None
        assert ext.kinematics.position.lat_deg == pytest.approx(37.500, abs=0.01)
        assert ext.kinematics.position.lon_deg == pytest.approx(128.450, abs=0.01)
        assert ext.kinematics.position.alt_m == pytest.approx(500.0, abs=5.0)
        q = ext.kinematics.attitude
        assert math.sqrt(q.w * q.w + q.x * q.x + q.y * q.y + q.z * q.z) == pytest.approx(1.0, abs=1e-4)
        assert 0.0 < ext.energy_frac <= 1.0
        assert ext.armed

        # 2) VI 4종 명령 (HSA, Waypoint, Orbit, Racetrack) 송신·ACK 왕복
        st_hsa = fa_px4.on_command(vi_pb2.FlightCommand(
            command_id="c-hsa",
            hsa=vi_pb2.HsaCommand(heading_deg=90.0, speed_mps=25.0, altitude_m=520.0),
        ))
        assert st_hsa.state == common_pb2.COMMAND_STATE_ACCEPTED

        st_wp = fa_px4.on_command(vi_pb2.FlightCommand(
            command_id="c-wp",
            waypoint=vi_pb2.WaypointCommand(waypoints=[
                vi_pb2.Waypoint(position=common_pb2.Geodetic(lat_deg=37.51, lon_deg=128.45, alt_m=520.0))
            ]),
        ))
        assert st_wp.state == common_pb2.COMMAND_STATE_ACCEPTED

        st_orb = fa_px4.on_command(vi_pb2.FlightCommand(
            command_id="c-orb",
            curve=vi_pb2.CurveCommand(orbit=vi_pb2.OrbitCurve(
                center=common_pb2.Geodetic(lat_deg=37.50, lon_deg=128.45, alt_m=500.0),
                radius_m=300.0, direction=vi_pb2.TURN_DIRECTION_CW, speed_mps=22.0,
            )),
        ))
        assert st_orb.state == common_pb2.COMMAND_STATE_ACCEPTED

        st_race = fa_px4.on_command(vi_pb2.FlightCommand(
            command_id="c-race",
            curve=vi_pb2.CurveCommand(racetrack=vi_pb2.RacetrackCurve(
                center=common_pb2.Geodetic(lat_deg=37.50, lon_deg=128.45, alt_m=500.0),
                radius_m=250.0, leg_length_m=400.0, axis_heading_deg=0.0,
            )),
        ))
        assert st_race.state == common_pb2.COMMAND_STATE_ACCEPTED
        assert fa_px4.step(_dummy_nav(), 0.02) is None

        # ArduPilot Orbit -> MAV_CMD_NAV_LOITER_UNLIM 매핑 확인
        fa_ap.on_command(vi_pb2.FlightCommand(
            command_id="ap-orb",
            curve=vi_pb2.CurveCommand(orbit=vi_pb2.OrbitCurve(
                center=common_pb2.Geodetic(lat_deg=37.50, lon_deg=128.46, alt_m=500.0),
                radius_m=300.0, direction=vi_pb2.TURN_DIRECTION_CCW,
            )),
        ))

        time.sleep(0.15)
        fa_px4.poll_external_state()
        fa_ap.poll_external_state()

        px4_cmds = [f["command"] for mid, f in swarm.vehicles[0].received_commands if mid == MSG_COMMAND_LONG]
        ap_cmds = [f["command"] for mid, f in swarm.vehicles[1].received_commands if mid == MSG_COMMAND_LONG]
        assert MAV_CMD_DO_REPOSITION in px4_cmds
        assert MAV_CMD_DO_ORBIT in px4_cmds
        assert MAV_CMD_NAV_LOITER_UNLIM in ap_cmds
        assert fa_px4._ack_count >= 2
    finally:
        fa_px4.on_shutdown()
        fa_ap.on_shutdown()
        swarm.stop()

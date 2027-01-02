"""다기체 Mock PX4 SIH 고정익 SITL 서버 (`MockPx4SihSwarm`, IMP-AGT-095).

실제 PX4 SITL의 UDP 포트 공식(`14580+i` 수신 / `14540+i` 송신)과 동일한 MAVLink v2
바이너리 패킷으로 통신하며, 50 Hz 고정익 협조선회 물리(속도·고도·선회율 한계)를 적분해
`GLOBAL_POSITION_INT`, `ATTITUDE_QUATERNION`, `SYS_STATUS`, `HEARTBEAT`, `COMMAND_ACK`,
`MISSION_ACK`를 반환한다.
"""

from __future__ import annotations

import math
import socket
import threading
import time
from dataclasses import dataclass

from swarm_api.geo import G_MPS2, ned_offset_s, offset_geo, wrap_pi_s

from .mavlink_v2 import (
    MAV_CMD_DO_CHANGE_SPEED,
    MAV_CMD_DO_ORBIT,
    MAV_CMD_DO_REPOSITION,
    MAV_CMD_NAV_LOITER_UNLIM,
    MAV_CMD_NAV_WAYPOINT,
    MAV_MISSION_ACCEPTED,
    MAV_RESULT_ACCEPTED,
    MSG_ATTITUDE_QUATERNION,
    MSG_COMMAND_ACK,
    MSG_COMMAND_LONG,
    MSG_GLOBAL_POSITION_INT,
    MSG_HEARTBEAT,
    MSG_MISSION_ACK,
    MSG_MISSION_ITEM_INT,
    MSG_SET_POSITION_TARGET_LOCAL_NED,
    MSG_SYS_STATUS,
    decode_message,
    encode_message,
)


def _euler_to_quat(roll: float, pitch: float, yaw: float) -> tuple[float, float, float, float]:
    cr, sr = math.cos(0.5 * roll), math.sin(0.5 * roll)
    cp, sp = math.cos(0.5 * pitch), math.sin(0.5 * pitch)
    cy, sy = math.cos(0.5 * yaw), math.sin(0.5 * yaw)
    w = cr * cp * cy + sr * sp * sy
    x = sr * cp * cy - cr * sp * sy
    y = cr * sp * cy + sr * cp * sy
    z = cr * cp * sy - sr * sp * cy
    return w, x, y, z


@dataclass
class MockVehicleConfig:
    instance_id: int
    lat_deg: float
    lon_deg: float
    alt_m: float
    heading_deg: float = 0.0
    speed_mps: float = 22.0
    listen_port: int | None = None   # PX4 수신 포트 (기본 14580 + i)
    target_port: int | None = None   # Adapter 수신 포트 (기본 14540 + i)
    target_host: str = "127.0.0.1"
    min_speed_mps: float = 12.0
    max_speed_mps: float = 40.0
    max_bank_deg: float = 35.0
    max_climb_mps: float = 6.0


class MockPx4SihVehicle:
    """단일 Mock PX4 SIH 고정익 기체 (MAVLink v2 UDP 50 Hz)."""

    def __init__(self, cfg: MockVehicleConfig) -> None:
        self.cfg = cfg
        self.sysid = cfg.instance_id + 1
        self.listen_port = cfg.listen_port if cfg.listen_port is not None else 14580 + cfg.instance_id
        self.target_port = cfg.target_port if cfg.target_port is not None else 14540 + cfg.instance_id
        self.target_addr = (cfg.target_host, self.target_port)

        self.lat_deg = float(cfg.lat_deg)
        self.lon_deg = float(cfg.lon_deg)
        self.alt_m = float(cfg.alt_m)
        self.home_alt_m = float(cfg.alt_m)
        self.psi = math.radians(cfg.heading_deg)
        self.speed = float(cfg.speed_mps)
        self.roll = 0.0
        self.pitch = 0.0
        self.yaw_rate = 0.0

        # 현재 유도 모드: "hsa" | "waypoint" | "orbit"
        self.mode = "hsa"
        self.cmd_hdg = self.psi
        self.cmd_speed = self.speed
        self.cmd_alt = self.alt_m
        self.wp_lat = self.lat_deg
        self.wp_lon = self.lon_deg
        self.orbit_lat = self.lat_deg
        self.orbit_lon = self.lon_deg
        self.orbit_radius_m = 300.0
        self.orbit_dir = 1.0  # +1 CW, -1 CCW

        self.received_commands: list[tuple[int, dict]] = []
        self.orbit_cmd_count = 0

        self._seq = 0
        self._t0 = time.monotonic()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", self.listen_port))
        self._sock.setblocking(False)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run_loop, name=f"mock-px4-{cfg.instance_id}", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)
        try:
            self._sock.close()
        except OSError:
            pass

    def _send(self, msgid: int, fields: dict) -> None:
        pkt = encode_message(msgid, fields, sysid=self.sysid, compid=1, seq=self._seq)
        self._seq = (self._seq + 1) & 0xFF
        try:
            self._sock.sendto(pkt, self.target_addr)
        except OSError:
            pass

    def _handle_packet(self, data: bytes) -> None:
        frame = decode_message(data)
        if frame is None:
            return
        f = frame.fields
        self.received_commands.append((frame.msgid, dict(f)))

        if frame.msgid == MSG_COMMAND_LONG:
            cmd = int(f["command"])
            if cmd == MAV_CMD_DO_REPOSITION:
                spd = float(f["param1"])
                if spd > 0.5:
                    self.cmd_speed = max(self.cfg.min_speed_mps, min(self.cfg.max_speed_mps, spd))
                lat_d = float(f["param5"])
                lon_d = float(f["param6"])
                alt_m = float(f["param7"])
                if math.isfinite(alt_m) and alt_m > 0.0:
                    self.cmd_alt = alt_m
                if math.isfinite(lat_d) and math.isfinite(lon_d) and (abs(lat_d) > 1e-6 or abs(lon_d) > 1e-6):
                    self.mode = "waypoint"
                    self.wp_lat = lat_d
                    self.wp_lon = lon_d
                elif math.isfinite(float(f["param4"])):
                    self.mode = "hsa"
                    self.cmd_hdg = float(f["param4"])
                self._send(MSG_COMMAND_ACK, {"command": cmd, "result": MAV_RESULT_ACCEPTED})
            elif cmd == MAV_CMD_DO_CHANGE_SPEED:
                spd = float(f["param2"])
                if spd > 0.5:
                    self.cmd_speed = max(self.cfg.min_speed_mps, min(self.cfg.max_speed_mps, spd))
                self._send(MSG_COMMAND_ACK, {"command": cmd, "result": MAV_RESULT_ACCEPTED})
            elif cmd in (MAV_CMD_DO_ORBIT, MAV_CMD_NAV_LOITER_UNLIM):
                rad = float(f["param1"]) if cmd == MAV_CMD_DO_ORBIT else float(f["param3"])
                self.orbit_dir = -1.0 if rad < 0.0 else 1.0
                self.orbit_radius_m = max(50.0, abs(rad) if abs(rad) > 1.0 else 300.0)
                spd = float(f["param2"]) if cmd == MAV_CMD_DO_ORBIT else 0.0
                if spd > 0.5:
                    self.cmd_speed = max(self.cfg.min_speed_mps, min(self.cfg.max_speed_mps, spd))
                lat_d = float(f["param5"])
                lon_d = float(f["param6"])
                alt_m = float(f["param7"])
                if math.isfinite(lat_d) and math.isfinite(lon_d) and (abs(lat_d) > 1e-6 or abs(lon_d) > 1e-6):
                    self.orbit_lat, self.orbit_lon = lat_d, lon_d
                else:
                    self.orbit_lat, self.orbit_lon = self.lat_deg, self.lon_deg
                if math.isfinite(alt_m) and alt_m > 0.0:
                    self.cmd_alt = alt_m
                self.mode = "orbit"
                self.orbit_cmd_count += 1
                self._send(MSG_COMMAND_ACK, {"command": cmd, "result": MAV_RESULT_ACCEPTED})
            else:
                self._send(MSG_COMMAND_ACK, {"command": cmd, "result": MAV_RESULT_ACCEPTED})

        elif frame.msgid == MSG_MISSION_ITEM_INT:
            cmd = int(f["command"])
            if cmd == MAV_CMD_NAV_WAYPOINT:
                self.wp_lat = int(f["x"]) * 1e-7
                self.wp_lon = int(f["y"]) * 1e-7
                z = float(f["z"])
                if math.isfinite(z) and z > 0.0:
                    self.cmd_alt = z
                self.mode = "waypoint"
            self._send(
                MSG_MISSION_ACK,
                {"target_system": frame.sysid, "target_component": frame.compid, "type": MAV_MISSION_ACCEPTED},
            )

        elif frame.msgid == MSG_SET_POSITION_TARGET_LOCAL_NED:
            vx, vy, vz = float(f["vx"]), float(f["vy"]), float(f["vz"])
            vh = math.hypot(vx, vy)
            if vh > 0.5:
                self.mode = "hsa"
                self.cmd_hdg = math.atan2(vy, vx)
                self.cmd_speed = max(self.cfg.min_speed_mps, min(self.cfg.max_speed_mps, vh))
            if abs(vz) > 1e-3:
                self.cmd_alt = max(50.0, self.alt_m - vz * 2.0)

    def _step_physics(self, dt: float) -> None:
        # 유도 목표 침로 산출
        if self.mode == "waypoint":
            dn, de = ned_offset_s(self.lat_deg, self.lon_deg, self.wp_lat, self.wp_lon)
            if math.hypot(dn, de) > 5.0:
                des_hdg = math.atan2(de, dn)
            else:
                des_hdg = self.psi
        elif self.mode == "orbit":
            dn, de = ned_offset_s(self.orbit_lat, self.orbit_lon, self.lat_deg, self.lon_deg)
            d = max(math.hypot(dn, de), 1.0)
            phi_c = math.atan2(de, dn)
            des_hdg = wrap_pi_s(
                phi_c + self.orbit_dir * (0.5 * math.pi + math.atan(2.0 * (d - self.orbit_radius_m) / max(self.orbit_radius_m, 1.0)))
            )
        else:
            des_hdg = self.cmd_hdg

        # 협조선회 3-DoF 물리 적분
        bank_max = math.radians(self.cfg.max_bank_deg)
        max_rate = G_MPS2 * math.tan(bank_max) / max(self.speed, 10.0)
        err_psi = wrap_pi_s(des_hdg - self.psi)
        self.yaw_rate = max(-max_rate, min(max_rate, 1.2 * err_psi))
        self.psi = wrap_pi_s(self.psi + self.yaw_rate * dt)
        self.roll = math.atan2(self.speed * self.yaw_rate, G_MPS2)

        # 속도·고도 1차 추종
        dv = max(-4.0, min(4.0, 1.0 * (self.cmd_speed - self.speed)))
        self.speed = max(self.cfg.min_speed_mps, min(self.cfg.max_speed_mps, self.speed + dv * dt))

        climb = max(-self.cfg.max_climb_mps, min(self.cfg.max_climb_mps, 0.5 * (self.cmd_alt - self.alt_m)))
        self.alt_m = max(10.0, self.alt_m + climb * dt)
        self.pitch = math.asin(max(-0.5, min(0.5, climb / max(self.speed, 10.0))))

        vn = self.speed * math.cos(self.pitch) * math.cos(self.psi)
        ve = self.speed * math.cos(self.pitch) * math.sin(self.psi)
        self.lat_deg, self.lon_deg = offset_geo(self.lat_deg, self.lon_deg, vn * dt, ve * dt)

    def _emit_telemetry(self, tick_idx: int) -> None:
        t_ms = int((time.monotonic() - self._t0) * 1000.0) & 0xFFFFFFFF
        vn = self.speed * math.cos(self.pitch) * math.cos(self.psi)
        ve = self.speed * math.cos(self.pitch) * math.sin(self.psi)
        vd = -self.speed * math.sin(self.pitch)
        hdg_cdeg = int(round(((math.degrees(self.psi) % 360.0) * 100.0))) % 36000

        self._send(
            MSG_GLOBAL_POSITION_INT,
            {
                "time_boot_ms": t_ms,
                "lat": int(round(self.lat_deg * 1e7)),
                "lon": int(round(self.lon_deg * 1e7)),
                "alt": int(round(self.alt_m * 1000.0)),
                "relative_alt": int(round((self.alt_m - self.home_alt_m) * 1000.0)),
                "vx": int(round(vn * 100.0)),
                "vy": int(round(ve * 100.0)),
                "vz": int(round(vd * 100.0)),
                "hdg": hdg_cdeg,
            },
        )
        qw, qx, qy, qz = _euler_to_quat(self.roll, self.pitch, self.psi)
        self._send(
            MSG_ATTITUDE_QUATERNION,
            {
                "time_boot_ms": t_ms,
                "q1": qw,
                "q2": qx,
                "q3": qy,
                "q4": qz,
                "rollspeed": 0.0,
                "pitchspeed": 0.0,
                "yawspeed": self.yaw_rate,
            },
        )
        if tick_idx % 25 == 0:
            self._send(
                MSG_HEARTBEAT,
                {
                    "custom_mode": 0,
                    "type": 1,        # MAV_TYPE_FIXED_WING
                    "autopilot": 12,  # MAV_AUTOPILOT_PX4
                    "base_mode": 0x81,  # ARMED
                    "system_status": 4,  # MAV_STATE_ACTIVE
                    "mavlink_version": 3,
                },
            )
            self._send(
                MSG_SYS_STATUS,
                {
                    "onboard_control_sensors_present": 0x3F,
                    "onboard_control_sensors_enabled": 0x3F,
                    "onboard_control_sensors_health": 0x3F,
                    "voltage_battery": 16200,
                    "current_battery": 1500,
                    "battery_remaining": 95,
                },
            )

    def _run_loop(self) -> None:
        dt = 0.02
        tick_idx = 0
        next_t = time.monotonic()
        while not self._stop.is_set():
            # 수신 큐 비우기
            while True:
                try:
                    data, _ = self._sock.recvfrom(4096)
                except BlockingIOError:
                    break
                except ConnectionResetError:
                    # Windows UDP: 상대 포트가 아직 열리기 전 송신 시 발생하는 WSAECONNRESET(10054) 무시
                    continue
                except OSError:
                    if self._stop.is_set():
                        return
                    break
                self._handle_packet(data)

            self._step_physics(dt)
            self._emit_telemetry(tick_idx)
            tick_idx += 1

            next_t += dt
            rem = next_t - time.monotonic()
            if rem > 0.0:
                time.sleep(rem)
            else:
                next_t = time.monotonic()


class MockPx4SihSwarm:
    """다기체(M대) Mock PX4 SIH 서버 관리자."""

    def __init__(self, configs: list[MockVehicleConfig]) -> None:
        self.vehicles = [MockPx4SihVehicle(c) for c in configs]

    def start(self) -> None:
        for v in self.vehicles:
            v.start()

    def stop(self) -> None:
        for v in self.vehicles:
            v.stop()

    def __enter__(self) -> MockPx4SihSwarm:
        self.start()
        return self

    def __exit__(self, *args) -> None:
        self.stop()

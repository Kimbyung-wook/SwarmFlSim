"""PX4 / ArduPilot SITL FA 플러그인 (`px4_sitl`, `ardupilot_sitl`, IMP-AGT-095, docs/66_p8_sitl_design.md).

- A-GRA L1 VI 경계(`DEC-013`)를 유지하면서 `FlightCommand`(HSA/Waypoint/Orbit/Racetrack)를
  순수 Python MAVLink v2 UDP 패킷으로 변환·송신한다.
- SITL로부터 수신한 `GLOBAL_POSITION_INT` + `ATTITUDE_QUATERNION` + `SYS_STATUS` + `HEARTBEAT`를
  `fa_pb2.ExternalState`로 조립해 `AgentRuntime`이 `onboard/<id>/ExternalState`로 발행하게 한다.
"""

from __future__ import annotations

import math
import socket
from collections.abc import Mapping, Sequence
from typing import Any

from swarm.v1 import common_pb2, entity_pb2, fa_pb2, vi_pb2
from swarm_api import FlightAutonomy, ParamDef, ParamLayer, racetrack
from swarm_api.geo import ned_offset_s

from .mavlink_v2 import (
    MAV_CMD_DO_CHANGE_SPEED,
    MAV_CMD_DO_ORBIT,
    MAV_CMD_DO_REPOSITION,
    MAV_CMD_NAV_LOITER_UNLIM,
    MAV_CMD_NAV_WAYPOINT,
    MAV_FRAME_GLOBAL_INT,
    MAV_FRAME_LOCAL_NED,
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

_A, _C, _G = ParamLayer.AIRFRAME, ParamLayer.CONTROL, ParamLayer.GUIDANCE
_S = common_pb2

PARAMS: tuple[ParamDef, ...] = (
    ParamDef("sitl_bind_port", 14540.0, _C, "", 1024.0, 65535.0, "Adapter MAVLink UDP 수신 포트 (14540+i)", runtime=False),
    ParamDef("sitl_target_host", "127.0.0.1", _C, "", description="SITL 대상 호스트", runtime=False),
    ParamDef("sitl_target_port", 14580.0, _C, "", 1024.0, 65535.0, "SITL MAVLink UDP 수신 포트 (14580+i)", runtime=False),
    ParamDef("sitl_sysid", 1.0, _C, "", 1.0, 255.0, "대상 MAVLink 시스템 ID (i+1)", runtime=False),
    ParamDef("min_speed_mps", 12.0, _A, "m/s", 1.0, 200.0, "최소 속력", runtime=False),
    ParamDef("max_speed_mps", 40.0, _A, "m/s", 5.0, 500.0, "최대 속력", runtime=False),
    ParamDef("max_climb_mps", 6.0, _A, "m/s", 0.5, 100.0, "최대 상승·하강률", runtime=False),
    ParamDef("max_bank_deg", 35.0, _A, "deg", 5.0, 85.0, "최대 뱅크각", runtime=False),
    ParamDef("max_altitude_m", 6000.0, _A, "m", 100.0, 30000.0, "최대 고도", runtime=False),
    ParamDef("acceptance_radius_m", 60.0, _G, "m", 5.0, 10000.0, "Waypoint 수락 반경", runtime=False),
)


class Px4SitlFlightAutonomy(FlightAutonomy):
    """PX4 SITL MAVLink v2 UDP 어댑터 FA 플러그인 (`px4_sitl`)."""

    PARAMS = PARAMS
    _USE_ARDUPILOT_LOITER: bool = False

    def on_init(self, entity_id: str, params: Mapping[str, Any]) -> vi_pb2.FlightCapability:
        self.entity_id = entity_id
        self.bind_port = int(params.get("sitl_bind_port", 14540))
        self.target_host = str(params.get("sitl_target_host", "127.0.0.1"))
        self.target_port = int(params.get("sitl_target_port", 14580))
        self.target_sysid = int(params.get("sitl_sysid", 1))
        self.target_addr = (self.target_host, self.target_port)

        self.v_min = float(params.get("min_speed_mps", 12.0))
        self.v_max = float(params.get("max_speed_mps", 40.0))
        self.climb_max = float(params.get("max_climb_mps", 6.0))
        self.bank_max_deg = float(params.get("max_bank_deg", 35.0))
        self.alt_max = float(params.get("max_altitude_m", 6000.0))
        self.acceptance_m = float(params.get("acceptance_radius_m", 60.0))

        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("0.0.0.0", self.bind_port))
        self._sock.setblocking(False)
        self._seq = 0

        self._cmd_id = ""
        self._kind = ""
        self._executing = False
        self._pending: list[vi_pb2.FlightCommandStatus] = []

        self._hdg: float | None = None
        self._spd: float | None = None
        self._alt: float | None = None
        self._wps: list[vi_pb2.Waypoint] = []
        self._wp_idx = 0
        self._loop = False
        self._race: tuple[float, float, float, float, float, float] | None = None

        # SITL 텔레메트리 최신 상태
        self._has_pos = False
        self._lat_deg = 0.0
        self._lon_deg = 0.0
        self._alt_m = 0.0
        self._vn = 0.0
        self._ve = 0.0
        self._vd = 0.0
        self._qw = 1.0
        self._qx = 0.0
        self._qy = 0.0
        self._qz = 0.0
        self._wx = 0.0
        self._wy = 0.0
        self._wz = 0.0
        self._energy_frac = 1.0
        self._armed = True
        self._rx_count = 0
        self._ack_count = 0

        return vi_pb2.FlightCapability(
            min_speed_mps=self.v_min,
            max_speed_mps=self.v_max,
            max_climb_mps=self.climb_max,
            max_bank_deg=self.bank_max_deg,
            max_altitude_m=self.alt_max,
            supports_hsa=True,
            supports_waypoint=True,
            supports_curve=True,
        )

    def on_shutdown(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass

    def _send_mav(self, msgid: int, fields: dict[str, Any]) -> None:
        pkt = encode_message(msgid, fields, sysid=255, compid=190, seq=self._seq)
        self._seq = (self._seq + 1) & 0xFF
        try:
            self._sock.sendto(pkt, self.target_addr)
        except OSError:
            pass

    def _drain_udp(self) -> None:
        while True:
            try:
                data, _ = self._sock.recvfrom(4096)
            except BlockingIOError:
                break
            except ConnectionResetError:
                continue
            except OSError:
                break
            frame = decode_message(data)
            if frame is None:
                continue
            self._rx_count += 1
            f = frame.fields
            if frame.msgid == MSG_GLOBAL_POSITION_INT:
                self._lat_deg = int(f["lat"]) * 1e-7
                self._lon_deg = int(f["lon"]) * 1e-7
                self._alt_m = int(f["alt"]) * 1e-3  # AMSL [m]
                self._vn = int(f["vx"]) * 1e-2
                self._ve = int(f["vy"]) * 1e-2
                self._vd = int(f["vz"]) * 1e-2
                self._has_pos = True
            elif frame.msgid == MSG_ATTITUDE_QUATERNION:
                q1, q2, q3, q4 = float(f["q1"]), float(f["q2"]), float(f["q3"]), float(f["q4"])
                n = math.sqrt(q1 * q1 + q2 * q2 + q3 * q3 + q4 * q4)
                if n > 1e-9:
                    self._qw, self._qx, self._qy, self._qz = q1 / n, q2 / n, q3 / n, q4 / n
                self._wx = float(f["rollspeed"])
                self._wy = float(f["pitchspeed"])
                self._wz = float(f["yawspeed"])
            elif frame.msgid == MSG_SYS_STATUS:
                rem = int(f["battery_remaining"])
                if rem >= 0:
                    self._energy_frac = max(0.0, min(1.0, rem / 100.0))
            elif frame.msgid == MSG_HEARTBEAT:
                self._armed = bool(int(f["base_mode"]) & 0x80)
            elif frame.msgid == MSG_COMMAND_ACK:
                self._ack_count += 1
                res = int(f["result"])
                if self._cmd_id and res != MAV_RESULT_ACCEPTED:
                    self._pending.append(self._status(self._cmd_id, _S.COMMAND_STATE_REJECTED, f"mav_result={res}"))
                    self._executing = False
            elif frame.msgid == MSG_MISSION_ACK:
                self._ack_count += 1
                mtype = int(f["type"])
                if self._cmd_id and mtype != MAV_MISSION_ACCEPTED:
                    self._pending.append(self._status(self._cmd_id, _S.COMMAND_STATE_REJECTED, f"mission_ack={mtype}"))
                    self._executing = False

    def poll_external_state(self) -> fa_pb2.ExternalState | None:
        """수신된 최신 MAVLink 텔레메트리를 `fa_pb2.ExternalState`로 조립해 반환한다."""
        self._drain_udp()
        if not self._has_pos:
            return None
        return fa_pb2.ExternalState(
            kinematics=entity_pb2.KinematicState(
                position=common_pb2.Geodetic(
                    lat_deg=self._lat_deg,
                    lon_deg=self._lon_deg,
                    alt_m=self._alt_m,
                ),
                velocity_ned_mps=common_pb2.Vec3(x=self._vn, y=self._ve, z=self._vd),
                attitude=common_pb2.Quaternion(w=self._qw, x=self._qx, y=self._qy, z=self._qz),
                angular_rate_frd_rps=common_pb2.Vec3(x=self._wx, y=self._wy, z=self._wz),
            ),
            energy_frac=self._energy_frac,
            armed=self._armed,
        )

    def _status(self, cmd_id: str, state: int, reason: str = "") -> vi_pb2.FlightCommandStatus:
        return vi_pb2.FlightCommandStatus(command_id=cmd_id, state=state, reason=reason)

    @staticmethod
    def _validate(cmd: vi_pb2.FlightCommand, mode: str | None) -> str:
        if mode is None:
            return "empty flight command"
        if mode == "hsa":
            h = cmd.hsa
            if h.HasField("speed_mps") and not math.isfinite(h.speed_mps):
                return "invalid speed_mps"
            if h.HasField("altitude_m") and not math.isfinite(h.altitude_m):
                return "invalid altitude_m"
            if h.HasField("heading_deg") and not math.isfinite(h.heading_deg):
                return "invalid heading_deg"
        elif mode == "waypoint":
            if not cmd.waypoint.waypoints:
                return "empty waypoints"
        elif mode == "curve":
            c = cmd.curve.WhichOneof("curve")
            if c == "orbit" and cmd.curve.orbit.radius_m <= 0.0:
                return "invalid orbit radius"
            if c == "racetrack" and cmd.curve.racetrack.radius_m <= 0.0:
                return "invalid racetrack radius"
            if c is None:
                return "empty curve"
        return ""

    def _send_hsa_mav(self, hdg_rad: float, spd_mps: float, alt_m: float) -> None:
        spd = max(self.v_min, min(self.v_max, spd_mps))
        self._send_mav(
            MSG_COMMAND_LONG,
            {
                "param1": spd,
                "param2": 0.0,
                "param3": 0.0,
                "param4": hdg_rad,
                "param5": 0.0,
                "param6": 0.0,
                "param7": alt_m if alt_m > 0.0 else self._alt_m,
                "command": MAV_CMD_DO_REPOSITION,
                "target_system": self.target_sysid,
                "target_component": 1,
                "confirmation": 0,
            },
        )
        self._send_mav(
            MSG_SET_POSITION_TARGET_LOCAL_NED,
            {
                "time_boot_ms": 0,
                "vx": spd * math.cos(hdg_rad),
                "vy": spd * math.sin(hdg_rad),
                "vz": 0.0,
                "yaw": hdg_rad,
                "type_mask": 0x0DC7,
                "target_system": self.target_sysid,
                "target_component": 1,
                "coordinate_frame": MAV_FRAME_LOCAL_NED,
            },
        )

    def _send_waypoint_mav(self, wp: vi_pb2.Waypoint, seq: int) -> None:
        alt = wp.position.alt_m if wp.position.alt_m > 0.0 else (self._alt or self._alt_m or 200.0)
        acc = wp.acceptance_radius_m if wp.acceptance_radius_m > 0.0 else self.acceptance_m
        self._send_mav(
            MSG_MISSION_ITEM_INT,
            {
                "param1": 0.0,
                "param2": acc,
                "param3": 0.0,
                "param4": 0.0,
                "x": int(round(wp.position.lat_deg * 1e7)),
                "y": int(round(wp.position.lon_deg * 1e7)),
                "z": float(alt),
                "seq": seq,
                "command": MAV_CMD_NAV_WAYPOINT,
                "target_system": self.target_sysid,
                "target_component": 1,
                "frame": MAV_FRAME_GLOBAL_INT,
                "current": 1,
                "autocontinue": 1,
            },
        )
        if wp.HasField("speed_mps") and wp.speed_mps > 0.0:
            self._send_mav(
                MSG_COMMAND_LONG,
                {
                    "param1": 0.0,
                    "param2": max(self.v_min, min(self.v_max, wp.speed_mps)),
                    "param3": -1.0,
                    "command": MAV_CMD_DO_CHANGE_SPEED,
                    "target_system": self.target_sysid,
                    "target_component": 1,
                },
            )

    def on_command(self, cmd: vi_pb2.FlightCommand) -> vi_pb2.FlightCommandStatus:
        mode = cmd.WhichOneof("mode")
        reason = self._validate(cmd, mode)
        if reason:
            return self._status(cmd.command_id, _S.COMMAND_STATE_REJECTED, reason)
        kind = "orbit" if mode == "curve" else str(mode)
        update = cmd.command_id == self._cmd_id and kind == self._kind
        if not update and self._cmd_id and self._kind:
            self._pending.append(self._status(self._cmd_id, _S.COMMAND_STATE_CANCELLED, "superseded"))

        self._race = None
        if mode == "hsa":
            h = cmd.hsa
            if h.HasField("heading_deg"):
                self._hdg = math.radians(h.heading_deg)
            if h.HasField("speed_mps"):
                self._spd = max(self.v_min, min(self.v_max, h.speed_mps))
            if h.HasField("altitude_m") and h.altitude_m > 0.0:
                self._alt = h.altitude_m
            hdg = self._hdg if self._hdg is not None else 0.0
            spd = self._spd if self._spd is not None else 20.0
            alt = self._alt if self._alt is not None else self._alt_m
            self._send_hsa_mav(hdg, spd, alt)

        elif mode == "waypoint":
            self._wps = list(cmd.waypoint.waypoints)
            self._wp_idx = 0
            self._loop = cmd.waypoint.loop
            self._send_waypoint_mav(self._wps[0], 0)

        elif mode == "curve":
            c = cmd.curve.WhichOneof("curve")
            if c == "orbit":
                o = cmd.curve.orbit
                lam = -1.0 if o.direction == vi_pb2.TURN_DIRECTION_CCW else 1.0
                signed_r = lam * o.radius_m
                spd = o.speed_mps if o.HasField("speed_mps") else (self._spd or 20.0)
                alt = o.center.alt_m if o.center.alt_m > 0.0 else (self._alt or self._alt_m or 200.0)
                if self._USE_ARDUPILOT_LOITER:
                    self._send_mav(
                        MSG_COMMAND_LONG,
                        {
                            "param3": signed_r,
                            "param5": o.center.lat_deg,
                            "param6": o.center.lon_deg,
                            "param7": alt,
                            "command": MAV_CMD_NAV_LOITER_UNLIM,
                            "target_system": self.target_sysid,
                            "target_component": 1,
                        },
                    )
                else:
                    self._send_mav(
                        MSG_COMMAND_LONG,
                        {
                            "param1": signed_r,
                            "param2": max(self.v_min, min(self.v_max, spd)),
                            "param5": o.center.lat_deg,
                            "param6": o.center.lon_deg,
                            "param7": alt,
                            "command": MAV_CMD_DO_ORBIT,
                            "target_system": self.target_sysid,
                            "target_component": 1,
                        },
                    )
            else:
                r = cmd.curve.racetrack
                lam = -1.0 if r.direction == vi_pb2.TURN_DIRECTION_CCW else 1.0
                self._race = (
                    r.center.lat_deg, r.center.lon_deg, r.radius_m, r.leg_length_m,
                    math.radians(r.axis_heading_deg), lam,
                )
                if r.center.alt_m > 0.0:
                    self._alt = r.center.alt_m
                if r.HasField("speed_mps"):
                    self._spd = max(self.v_min, min(self.v_max, r.speed_mps))

        self._cmd_id = cmd.command_id
        self._kind = kind
        if update and self._executing:
            return self._status(cmd.command_id, _S.COMMAND_STATE_EXECUTING)
        self._executing = False
        return self._status(cmd.command_id, _S.COMMAND_STATE_ACCEPTED)

    def pending_status(self) -> Sequence[vi_pb2.FlightCommandStatus]:
        out = self._pending
        self._pending = []
        return out

    def step(self, nav: vi_pb2.NavigationReport, dt_s: float) -> fa_pb2.ControlOutput | None:
        self._drain_udp()
        if self._cmd_id and self._kind and not self._executing:
            self._pending.append(self._status(self._cmd_id, _S.COMMAND_STATE_EXECUTING))
            self._executing = True

        # Waypoint 진행 감시 및 Racetrack 벡터장 유도 갱신
        lat = self._lat_deg if self._has_pos else nav.kinematics.position.lat_deg
        lon = self._lon_deg if self._has_pos else nav.kinematics.position.lon_deg
        if self._kind == "waypoint" and self._wps:
            wp = self._wps[self._wp_idx]
            dn, de = ned_offset_s(lat, lon, wp.position.lat_deg, wp.position.lon_deg)
            acc = wp.acceptance_radius_m if wp.acceptance_radius_m > 0.0 else self.acceptance_m
            if math.hypot(dn, de) <= acc:
                if self._wp_idx + 1 < len(self._wps):
                    self._wp_idx += 1
                    self._send_waypoint_mav(self._wps[self._wp_idx], self._wp_idx)
                elif self._loop:
                    self._wp_idx = 0
                    self._send_waypoint_mav(self._wps[0], 0)
                else:
                    self._pending.append(self._status(self._cmd_id, _S.COMMAND_STATE_COMPLETED))
                    self._kind = "hsa"
                    self._executing = False
        elif self._race is not None:
            clat, clon, rad, leg, axis, lam = self._race
            dn, de = ned_offset_s(clat, clon, lat, lon)
            hdg = racetrack.vector_field_course(dn, de, rad, leg, axis, lam, 0.3, 0.2)
            self._send_hsa_mav(hdg, self._spd or 20.0, self._alt or self._alt_m or 200.0)

        # 외부 물리(DYNAMICS_KIND_EXTERNAL) 기체는 ExternalState로 SimCore를 갱신하므로 ControlOutput 불필요
        return None


class ArduPilotSitlFlightAutonomy(Px4SitlFlightAutonomy):
    """ArduPilot SITL MAVLink v2 어댑터 FA 플러그인 (`ardupilot_sitl`, LOITER_UNLIM 매핑)."""

    _USE_ARDUPILOT_LOITER: bool = True

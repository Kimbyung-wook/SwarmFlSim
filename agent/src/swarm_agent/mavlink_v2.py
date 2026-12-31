"""순수 Python MAVLink v2 바이너리 와이어 코덱 (IMP-AGT-095, docs/66_p8_sitl_design.md).

외부 `pymavlink` 없이 표준 MAVLink v2 프레임(`0xFD` STX, 24-bit msgid, payload zero-trimming,
X.25 CRC-16 + 공식 `CRC_EXTRA`)을 인코딩·디코딩해 실제 PX4/ArduPilot SITL UDP 소켓과
와이어 호환 통신을 수행한다.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any

MAVLINK_V2_STX = 0xFD
MAVLINK_V2_HEADER_LEN = 10

# MAVLink v2 메시지 ID
MSG_HEARTBEAT = 0
MSG_SYS_STATUS = 1
MSG_ATTITUDE_QUATERNION = 31
MSG_GLOBAL_POSITION_INT = 33
MSG_MISSION_ACK = 47
MSG_MISSION_ITEM_INT = 73
MSG_COMMAND_LONG = 76
MSG_COMMAND_ACK = 77
MSG_SET_POSITION_TARGET_LOCAL_NED = 84

# 표준 MAV_CMD
MAV_CMD_NAV_WAYPOINT = 16
MAV_CMD_NAV_LOITER_UNLIM = 17
MAV_CMD_DO_ORBIT = 34
MAV_CMD_DO_CHANGE_SPEED = 178
MAV_CMD_DO_REPOSITION = 192

# 표준 MAV_RESULT / MAV_MISSION_RESULT / MAV_FRAME
MAV_RESULT_ACCEPTED = 0
MAV_RESULT_TEMPORARILY_REJECTED = 1
MAV_RESULT_DENIED = 2
MAV_RESULT_UNSUPPORTED = 3
MAV_RESULT_FAILED = 4

MAV_MISSION_ACCEPTED = 0
MAV_FRAME_GLOBAL_INT = 5
MAV_FRAME_LOCAL_NED = 1

# 공식 common.xml / minimal.xml CRC_EXTRA 및 리틀엔디안 struct 포맷
_SPECS: dict[int, tuple[int, str, tuple[str, ...]]] = {
    MSG_HEARTBEAT: (
        50,
        "<IBBBBB",
        ("custom_mode", "type", "autopilot", "base_mode", "system_status", "mavlink_version"),
    ),
    MSG_SYS_STATUS: (
        124,
        "<IIIHHhHHHHHHb",
        (
            "onboard_control_sensors_present",
            "onboard_control_sensors_enabled",
            "onboard_control_sensors_health",
            "load",
            "voltage_battery",
            "current_battery",
            "drop_rate_comm",
            "errors_comm",
            "errors_count1",
            "errors_count2",
            "errors_count3",
            "errors_count4",
            "battery_remaining",
        ),
    ),
    MSG_ATTITUDE_QUATERNION: (
        246,
        "<Ifffffff",
        ("time_boot_ms", "q1", "q2", "q3", "q4", "rollspeed", "pitchspeed", "yawspeed"),
    ),
    MSG_GLOBAL_POSITION_INT: (
        104,
        "<IiiiihhhH",
        ("time_boot_ms", "lat", "lon", "alt", "relative_alt", "vx", "vy", "vz", "hdg"),
    ),
    MSG_MISSION_ACK: (
        153,
        "<BBB",
        ("target_system", "target_component", "type"),
    ),
    MSG_MISSION_ITEM_INT: (
        38,
        "<ffffiifHHBBBBB",
        (
            "param1",
            "param2",
            "param3",
            "param4",
            "x",
            "y",
            "z",
            "seq",
            "command",
            "target_system",
            "target_component",
            "frame",
            "current",
            "autocontinue",
        ),
    ),
    MSG_COMMAND_LONG: (
        152,
        "<fffffffHBBB",
        (
            "param1",
            "param2",
            "param3",
            "param4",
            "param5",
            "param6",
            "param7",
            "command",
            "target_system",
            "target_component",
            "confirmation",
        ),
    ),
    MSG_COMMAND_ACK: (
        143,
        "<HB",
        ("command", "result"),
    ),
    MSG_SET_POSITION_TARGET_LOCAL_NED: (
        143,
        "<IfffffffffffHBBB",
        (
            "time_boot_ms",
            "x",
            "y",
            "z",
            "vx",
            "vy",
            "vz",
            "afx",
            "afy",
            "afz",
            "yaw",
            "yaw_rate",
            "type_mask",
            "target_system",
            "target_component",
            "coordinate_frame",
        ),
    ),
}


def x25_crc_accumulate(byte: int, crc: int) -> int:
    tmp = (byte ^ (crc & 0xFF)) & 0xFF
    tmp = (tmp ^ ((tmp << 4) & 0xFF)) & 0xFF
    return ((crc >> 8) ^ (tmp << 8) ^ (tmp << 3) ^ (tmp >> 4)) & 0xFFFF


def x25_crc(data: bytes, crc_extra: int) -> int:
    crc = 0xFFFF
    for b in data:
        crc = x25_crc_accumulate(b, crc)
    return x25_crc_accumulate(crc_extra, crc)


def _trim_v2_payload(payload: bytes) -> bytes:
    """MAVLink v2 규약: 끝부분 연속 0 바이트 제거 (최소 1바이트 유지)."""
    end = len(payload)
    while end > 1 and payload[end - 1] == 0:
        end -= 1
    return payload[:end]


@dataclass(frozen=True)
class MavlinkFrame:
    msgid: int
    sysid: int
    compid: int
    seq: int
    fields: dict[str, Any]


def encode_message(
    msgid: int,
    fields: dict[str, Any],
    *,
    sysid: int = 255,
    compid: int = 190,
    seq: int = 0,
) -> bytes:
    """MAVLink v2 바이너리 패킷(0xFD + header + trimmed payload + X.25 CRC16)을 인코딩한다."""
    if msgid not in _SPECS:
        raise ValueError(f"Unsupported MAVLink msgid: {msgid}")
    crc_extra, fmt, names = _SPECS[msgid]
    vals = [fields.get(n, 0) for n in names]
    raw_payload = struct.pack(fmt, *vals)
    payload = _trim_v2_payload(raw_payload)
    header = bytes([
        MAVLINK_V2_STX,
        len(payload),
        0,
        0,
        seq & 0xFF,
        sysid & 0xFF,
        compid & 0xFF,
        msgid & 0xFF,
        (msgid >> 8) & 0xFF,
        (msgid >> 16) & 0xFF,
    ])
    crc = x25_crc(header[1:] + payload, crc_extra)
    return header + payload + struct.pack("<H", crc)


def decode_message(packet: bytes) -> MavlinkFrame | None:
    """MAVLink v2 단일 패킷을 검증·디코딩한다. CRC 불일치 또는 미지원 메시지는 None."""
    if len(packet) < MAVLINK_V2_HEADER_LEN + 2 or packet[0] != MAVLINK_V2_STX:
        return None
    plen = packet[1]
    expected_len = MAVLINK_V2_HEADER_LEN + plen + 2
    if len(packet) < expected_len:
        return None
    seq = packet[4]
    sysid = packet[5]
    compid = packet[6]
    msgid = packet[7] | (packet[8] << 8) | (packet[9] << 16)
    if msgid not in _SPECS:
        return None

    crc_extra, fmt, names = _SPECS[msgid]
    payload = packet[MAVLINK_V2_HEADER_LEN : MAVLINK_V2_HEADER_LEN + plen]
    crc_got = struct.unpack_from("<H", packet, MAVLINK_V2_HEADER_LEN + plen)[0]
    crc_exp = x25_crc(packet[1 : MAVLINK_V2_HEADER_LEN + plen], crc_extra)
    if crc_got != crc_exp:
        return None

    full_size = struct.calcsize(fmt)
    if len(payload) < full_size:
        payload = payload + bytes(full_size - len(payload))
    else:
        payload = payload[:full_size]
    unpacked = struct.unpack(fmt, payload)
    return MavlinkFrame(
        msgid=msgid,
        sysid=sysid,
        compid=compid,
        seq=seq,
        fields=dict(zip(names, unpacked)),
    )

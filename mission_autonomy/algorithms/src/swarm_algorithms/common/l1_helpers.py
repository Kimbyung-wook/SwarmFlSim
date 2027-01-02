"""A-GRA L1 경계 준수 MA 공통 헬퍼 (`common/l1_helpers.py`, DEC-013).

모든 함수는 오직 `AgentContext` 및 L1 Protobuf 메시지(`vi`, `ms`, `p2p`, `c2`)만 다루며,
시뮬레이터 내부 상태나 `truth/**` 채널에 접근하지 않는다.
"""

from __future__ import annotations

import json
import math
from typing import Any

from swarm.v1 import c2_pb2, p2p_pb2, vi_pb2
from swarm_api import AgentContext
from swarm_api.geo import ned_offset_s

_RAD2DEG = 180.0 / math.pi


def now_us(ctx: AgentContext) -> int:
    """현재 모의 시각을 마이크로초(int)로 반환한다."""
    if hasattr(ctx, "sim_time_s"):
        return int(round(float(ctx.sim_time_s) * 1e6))
    return int(getattr(ctx, "sim_time_us", 0))


def now_s(ctx: AgentContext) -> float:
    """현재 모의 시각을 초(float)로 반환한다."""
    if hasattr(ctx, "sim_time_s"):
        return float(ctx.sim_time_s)
    return float(getattr(ctx, "sim_time_us", 0)) * 1e-6


def nav_to_ned_pos_vel(
    nav: vi_pb2.NavigationReport,
    origin: tuple[float, float, float],
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """L1 `NavigationReport`를 기준점 `(lat_deg, lon_deg, alt_m)` 대비 NED `(pos_m, vel_mps)`로 변환한다."""
    origin_lat, origin_lon, origin_alt = origin
    k = nav.kinematics
    dn, de = ned_offset_s(origin_lat, origin_lon, float(k.position.lat_deg), float(k.position.lon_deg))
    dd = -(float(k.position.alt_m) - origin_alt)
    vn = float(k.velocity_ned_mps.x)
    ve = float(k.velocity_ned_mps.y)
    vd = float(k.velocity_ned_mps.z)
    return (dn, de, dd), (vn, ve, vd)


def bearing_dist_m(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, float]:
    """두 위경도 점 사이의 수평 거리 [m]와 방위각 [rad, 북=0 시계방향]을 반환한다."""
    dn, de = ned_offset_s(lat1, lon1, lat2, lon2)
    return math.hypot(dn, de), math.atan2(de, dn)


def wez_front_range_m(samples) -> float:
    """`MA_WEZ` repeated `WezRangeSample`에서 정면(최소 `|azimuth_rad|`) 사거리 [m]를 추출한다."""
    if not samples:
        return 0.0
    best = min(samples, key=lambda s: abs(float(s.azimuth_rad)))
    return float(best.range_m)


def make_hsa_cmd(
    heading_rad: float,
    speed_mps: float,
    alt_m: float,
    command_id: str = "",
) -> vi_pb2.FlightCommand:
    """Heading(rad) · Speed(m/s) · Altitude(m)를 L1 `FlightCommand(hsa=HsaCommand)`로 생성한다."""
    hdg_deg = (heading_rad * _RAD2DEG) % 360.0
    return vi_pb2.FlightCommand(
        command_id=command_id,
        hsa=vi_pb2.HsaCommand(
            heading_deg=hdg_deg,
            speed_mps=float(speed_mps),
            altitude_m=float(alt_m),
        ),
    )


def p2p_encode_json(
    kind: str,
    payload: dict[str, Any],
) -> p2p_pb2.PeerAlgorithmMessage:
    """JSON 딕셔너리를 L1 `p2p_pb2.PeerAlgorithmMessage` (`topic=kind`)로 직렬화한다."""
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return p2p_pb2.PeerAlgorithmMessage(topic=kind, payload=raw)


def p2p_decode_json(
    msg: p2p_pb2.PeerAlgorithmMessage,
    expected_kind: str | None = None,
) -> dict[str, Any] | None:
    """L1 `p2p_pb2.PeerAlgorithmMessage`의 JSON 페이로드를 파싱한다. 실패·토픽 불일치 시 `None`."""
    if expected_kind is not None and msg.topic != expected_kind:
        return None
    if not msg.payload:
        return None
    try:
        data = json.loads(msg.payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _point_in_polygon(x: float, y: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def is_in_no_strike(
    lat_deg: float,
    lon_deg: float,
    criteria: c2_pb2.EngagementCriteria | None,
) -> bool:
    """`(lat_deg, lon_deg)`가 `EngagementCriteria.no_strike` 금지 구역 내부인지 판정한다."""
    if criteria is None:
        return False
    for zone in getattr(criteria, "no_strike", ()):
        kind = zone.WhichOneof("shape") if hasattr(zone, "WhichOneof") else ""
        if kind == "circle":
            dn, de = ned_offset_s(zone.circle.center.lat_deg, zone.circle.center.lon_deg, lat_deg, lon_deg)
            if math.hypot(dn, de) <= float(zone.circle.radius_m):
                return True
        elif kind == "polygon":
            pts = list(zone.polygon.vertices)
            if len(pts) >= 3:
                lat0, lon0 = pts[0].lat_deg, pts[0].lon_deg
                poly = [ned_offset_s(lat0, lon0, p.lat_deg, p.lon_deg) for p in pts]
                px, py = ned_offset_s(lat0, lon0, lat_deg, lon_deg)
                if _point_in_polygon(px, py, poly):
                    return True
    return False

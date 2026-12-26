"""공용 벡터 필드 경로 추종 유도 (VFG) 3종: 직선 · 원형 · 4구간 레이스트랙 (IMP-AGT-085).

근거 문헌:
  Nelson, D. R., Barber, D. B., McLain, T. W., & Beard, R. W. (2007).
  "Vector Field Path Following for Miniature Air Vehicles."
  IEEE Transactions on Robotics, 23(3), 519-529.
  DOI: 10.1109/TRO.2007.898976

좌표계:
  - swarm_api.geo 표준 NED 평면 (North [m], East [m]).
  - 침로 chi 는 진북 기준 시계 방향 [rad]: vn = speed * cos(chi), ve = speed * sin(chi).
  - 선회 방향 direction: +1 = 시계(CW), -1 = 반시계(CCW) (swarm_api.racetrack 및 vi_pb2 규칙과 동일).
"""
from __future__ import annotations

import math
import numpy as np

from swarm_api.geo import ned_offset


def _course_to_ne(course_rad: float, speed_mps: float) -> tuple[float, float]:
    return speed_mps * math.cos(course_rad), speed_mps * math.sin(course_rad)


def straight_line_vf(
    pos_n: float,
    pos_e: float,
    start_n: float,
    start_e: float,
    end_n: float,
    end_e: float,
    speed_mps: float,
    *,
    chi_inf: float = math.pi * 0.48,
    k_path: float = 0.025,
) -> tuple[float, float]:
    """직선 경로 [start -> end]에 대한 Nelson et al. (2007) Eq. (10) NED 수평 속도 (vn, ve)."""
    dn = end_n - start_n
    de = end_e - start_e
    seg_len = math.hypot(dn, de)
    if seg_len < 1e-6:
        return 0.0, 0.0
    chi_q = math.atan2(de, dn)
    # 진행 방향 오른쪽으로 벗어난 부호 있는 횡오차 e_y
    rel_n = pos_n - start_n
    rel_e = pos_e - start_e
    e_y = -math.sin(chi_q) * rel_n + math.cos(chi_q) * rel_e
    chi_d = chi_q - chi_inf * (2.0 / math.pi) * math.atan(k_path * e_y)
    return _course_to_ne(chi_d, speed_mps)


def straight_line_vf_geo(
    lat_deg: float,
    lon_deg: float,
    start_lat_deg: float,
    start_lon_deg: float,
    end_lat_deg: float,
    end_lon_deg: float,
    speed_mps: float,
    *,
    chi_inf: float = math.pi * 0.48,
    k_path: float = 0.025,
) -> tuple[float, float]:
    """위경도 좌표로 지정된 직선 경로의 NED 수평 벡터 필드 속도 (vn, ve)."""
    pn, pe = ned_offset(start_lat_deg, start_lon_deg, lat_deg, lon_deg)
    en, ee = ned_offset(start_lat_deg, start_lon_deg, end_lat_deg, end_lon_deg)
    return straight_line_vf(
        float(pn), float(pe), 0.0, 0.0, float(en), float(ee), speed_mps,
        chi_inf=chi_inf, k_path=k_path,
    )


def circular_orbit_vf(
    pos_n: float,
    pos_e: float,
    center_n: float,
    center_e: float,
    radius_m: float,
    speed_mps: float,
    *,
    direction: int = 1,
    k_orbit: float = 2.5,
) -> tuple[float, float]:
    """원형 선회 경로에 대한 Nelson et al. (2007) Eq. (17) NED 수평 속도 (vn, ve).

    direction: +1 = 시계(CW), -1 = 반시계(CCW).
    """
    dn = pos_n - center_n
    de = pos_e - center_e
    d = math.hypot(dn, de)
    if d < 1e-6:
        return speed_mps, 0.0
    lam = 1.0 if direction >= 0 else -1.0
    gamma = math.atan2(de, dn)
    r = max(float(radius_m), 1.0)
    chi_d = gamma + lam * (0.5 * math.pi + math.atan(k_orbit * (d - r) / r))
    return _course_to_ne(chi_d, speed_mps)


def circular_orbit_vf_geo(
    lat_deg: float,
    lon_deg: float,
    center_lat_deg: float,
    center_lon_deg: float,
    radius_m: float,
    speed_mps: float,
    *,
    direction: int = 1,
    k_orbit: float = 2.5,
) -> tuple[float, float]:
    """위경도 중심 원형 선회의 NED 수평 벡터 필드 속도 (vn, ve)."""
    pn, pe = ned_offset(center_lat_deg, center_lon_deg, lat_deg, lon_deg)
    return circular_orbit_vf(
        float(pn), float(pe), 0.0, 0.0, radius_m, speed_mps, direction=direction, k_orbit=k_orbit
    )


def racetrack_vf(
    pos_n: float,
    pos_e: float,
    center_n: float,
    center_e: float,
    radius_m: float,
    leg_length_m: float,
    orientation_rad: float,
    speed_mps: float,
    *,
    direction: int = 1,
    chi_inf: float = math.pi * 0.48,
    k_path: float = 0.025,
    k_orbit: float = 2.5,
) -> tuple[float, float]:
    """4구간(2 직선 + 2 반원) C1 연속 레이스트랙 폐경로의 NED 수평 속도 (vn, ve).

    - center_n, center_e: 레이스트랙 중점 [m]
    - leg_length_m: 직선 구간 길이 L [m] (두 반원 중심은 중점 ± (L/2)·축)
    - orientation_rad: 축 방위각 alpha (진북 기준 시계 방향, rad)
    - direction: +1 = 시계(CW), -1 = 반시계(CCW)
    """
    r = max(float(radius_m), 1.0)
    if leg_length_m < 1e-3:
        return circular_orbit_vf(
            pos_n, pos_e, center_n, center_e, r, speed_mps, direction=direction, k_orbit=k_orbit
        )

    rel_n = pos_n - center_n
    rel_e = pos_e - center_e
    ca = math.cos(orientation_rad)
    sa = math.sin(orientation_rad)
    # 축 방향 투영 s, 축 오른쪽 투영 q
    s = rel_n * ca + rel_e * sa
    q = -rel_n * sa + rel_e * ca
    half = 0.5 * leg_length_m

    if s > half:
        return circular_orbit_vf(
            pos_n, pos_e, center_n + half * ca, center_e + half * sa, r, speed_mps,
            direction=direction, k_orbit=k_orbit,
        )
    if s < -half:
        return circular_orbit_vf(
            pos_n, pos_e, center_n - half * ca, center_e - half * sa, r, speed_mps,
            direction=direction, k_orbit=k_orbit,
        )

    # 중간 직선 레그 2종 (CW: q>=0 레그는 -축 방향, q<0 레그는 +축 방향; CCW는 반대)
    lam = 1.0 if direction >= 0 else -1.0
    sgn_q = 1.0 if q >= 0.0 else -1.0
    # 레그 중심선 위치: center ± r * n_right (n_right = (-sa, ca))
    leg_off_n = sgn_q * r * (-sa)
    leg_off_e = sgn_q * r * ca
    p_plus_n, p_plus_e = center_n + half * ca + leg_off_n, center_e + half * sa + leg_off_e
    p_minus_n, p_minus_e = center_n - half * ca + leg_off_n, center_e - half * sa + leg_off_e

    forward_axis = (-lam * sgn_q) > 0.0
    if forward_axis:
        return straight_line_vf(
            pos_n, pos_e, p_minus_n, p_minus_e, p_plus_n, p_plus_e, speed_mps,
            chi_inf=chi_inf, k_path=k_path,
        )
    return straight_line_vf(
        pos_n, pos_e, p_plus_n, p_plus_e, p_minus_n, p_minus_e, speed_mps,
        chi_inf=chi_inf, k_path=k_path,
    )


def racetrack_vf_geo(
    lat_deg: float,
    lon_deg: float,
    center_lat_deg: float,
    center_lon_deg: float,
    radius_m: float,
    leg_length_m: float,
    orientation_deg: float,
    speed_mps: float,
    *,
    direction: int = 1,
    chi_inf: float = math.pi * 0.48,
    k_path: float = 0.025,
    k_orbit: float = 2.5,
) -> tuple[float, float]:
    """위경도 중심 4구간 레이스트랙의 NED 수평 벡터 필드 속도 (vn, ve)."""
    pn, pe = ned_offset(center_lat_deg, center_lon_deg, lat_deg, lon_deg)
    return racetrack_vf(
        float(pn), float(pe), 0.0, 0.0, radius_m, leg_length_m, math.radians(orientation_deg), speed_mps,
        direction=direction, chi_inf=chi_inf, k_path=k_path, k_orbit=k_orbit,
    )


def racetrack_path_error_ned(
    pos_n: float,
    pos_e: float,
    center_n: float,
    center_e: float,
    radius_m: float,
    leg_length_m: float,
    orientation_rad: float,
) -> float:
    """레이스트랙 폐경로 경계까지의 최단 수평 거리 [m]."""
    rel_n = pos_n - center_n
    rel_e = pos_e - center_e
    ca = math.cos(orientation_rad)
    sa = math.sin(orientation_rad)
    s = rel_n * ca + rel_e * sa
    q = -rel_n * sa + rel_e * ca
    half = 0.5 * leg_length_m
    if abs(s) > half:
        return abs(math.hypot(abs(s) - half, q) - radius_m)
    return abs(radius_m - abs(q))


__all__ = [
    "circular_orbit_vf",
    "circular_orbit_vf_geo",
    "racetrack_path_error_ned",
    "racetrack_vf",
    "racetrack_vf_geo",
    "straight_line_vf",
    "straight_line_vf_geo",
]

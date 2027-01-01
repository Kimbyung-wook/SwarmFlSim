"""본체 MA용 RL-CBF 안전 필터 (IMP-AGT-099, DEC-013 A-GRA L1 경계 엄수, 순수 NumPy).

근거 문헌 (공개 Distribution A):
- Cheng, R., Orosz, G., Murray, R. M., & Burdick, J. W. (2019).
  "End-to-End Safe Reinforcement Learning through Barrier Functions for
  Safety-Critical Continuous Control Tasks." AAAI 2019, arXiv:1903.08792.
- Hobbs, K. L., Mote, M. L., Abate, M. C., Coogan, S. D., & Feron, E. M. (2021).
  "Run Time Assurance for Safety-Critical Systems." AFRL-2021-2407 (Distro A),
  arXiv:2110.03506.

A-GRA L1 경계 준수 (DEC-013):
- 자기는 `NavigationReport`(VI 포트), 타기체는 `Detection`(MS 포트)·`TrackShare`/`PeerStatus`(P2P 포트)의
  L1 트랙만 입력으로 받으며 시뮬레이터 내부 상태에 일절 접근하지 않는다.
- 3대 제어장벽함수(CBF) 최소 개입 필터:
  1. Hard Deck 장벽: h_deck = z - z_deck
  2. 실속 방지 장벽: h_stall = V_a - V_safe (저속·고피치 시 노즈다운 언로드 + 최대 가속)
  3. MAC 근접 충돌 방지 장벽: h_mac = ||p_i - p_j||^2 - R_safe^2
     (closed-form CBF-QP, 저속 V_a < 130 m/s 구간 수평 편향 + G-캡 제한)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np

from swarm_api.geo import G_MPS2, ned_offset_s, wrap_pi_s

_DEG2RAD = math.pi / 180.0


@dataclass(frozen=True)
class L1CbfConfig:
    """L1 HSA 명령용 3대 CBF 안전 장벽 파라미터."""

    # 1. MAC 근접 충돌 방지 장벽
    r_safe_m: float = 280.0
    r_cpa_m: float = 180.0
    t_cpa_horizon_s: float = 3.0
    mac_detect_range_m: float = 950.0
    alpha_mac: float = 1.8
    mac_max_avoid_g: float = 7.5
    low_speed_mps: float = 130.0

    # 2. 실속 방지 장벽
    v_safe_mps: float = 95.0
    v_high_pitch_mps: float = 135.0
    high_pitch_deg: float = 35.0
    alpha_stall: float = 0.8

    # 3. Hard Deck 장벽
    z_deck_m: float = 304.8
    z_margin_m: float = 600.0
    alpha_deck: float = 0.65


@dataclass(frozen=True)
class L1TrackState:
    """L1 센서/P2P에서 얻은 타기체(적기 또는 아군) 상태."""

    entity_id: str
    lat_deg: float
    lon_deg: float
    alt_m: float
    vn: float
    ve: float
    vd: float


@dataclass(frozen=True)
class L1CbfDecision:
    """L1 HSA 안전 필터 판정 결과."""

    heading_rad: float
    speed_mps: float
    alt_m: float
    fire: bool
    intervened: bool
    reason: str  # "none" | "hard_deck" | "stall" | "mac"
    h_min: float


class L1CbfSafetyFilter:
    """본체 MA(`bfm_rule`, `bfm_rl` 등)용 L1 HSA 3대 CBF 안전 필터."""

    def __init__(self, cfg: L1CbfConfig | None = None) -> None:
        self.cfg = cfg or L1CbfConfig()

    def filter_hsa(
        self,
        *,
        own_id: str,
        own_lat: float,
        own_lon: float,
        own_alt: float,
        own_vel_ned: np.ndarray,
        nom_heading_rad: float,
        nom_speed_mps: float,
        nom_alt_m: float,
        nom_fire: bool,
        other_tracks: Sequence[L1TrackState],
        hard_deck_m: float | None = None,
    ) -> L1CbfDecision:
        """명목 HSA 명령과 사격 의도에 3대 CBF 안전 장벽을 최소 개입으로 적용한다."""
        cfg = self.cfg
        z_deck = cfg.z_deck_m if hard_deck_m is None else float(hard_deck_m)
        z_margin = max(cfg.z_margin_m, z_deck + 295.0)

        v_ned = np.asarray(own_vel_ned, dtype=float)
        va = max(10.0, float(np.linalg.norm(v_ned)))
        vh = math.hypot(float(v_ned[0]), float(v_ned[1]))
        chi = math.atan2(float(v_ned[1]), float(v_ned[0])) if vh > 1.0 else nom_heading_rad
        gamma = math.asin(max(-0.999, min(0.999, -float(v_ned[2]) / va)))
        v_down = float(v_ned[2])  # NED +z = 하강

        # --- 1) Hard Deck 장벽: h_deck = z - z_deck ---
        h_deck = own_alt - z_deck
        h_deck_dot = -v_down
        n_pull = 5.5
        h_stop = (
            (max(0.0, v_down) ** 2) / (2.0 * (n_pull - 1.0) * G_MPS2)
            + max(0.0, v_down) * 1.5
            + 180.0
        )
        deck_cbf_val = h_deck_dot + cfg.alpha_deck * (own_alt - z_margin)
        deck_triggered = (
            own_alt < z_margin and (v_down > 10.0 or h_deck < 180.0)
        ) or (
            h_deck < h_stop and v_down > 5.0
        ) or (
            deck_cbf_val < 0.0 and own_alt < z_margin + 350.0 and v_down > 15.0
        )
        if deck_triggered:
            safe_alt = max(nom_alt_m, z_deck + 650.0, own_alt + 450.0)
            safe_spd = max(nom_speed_mps, 215.0)
            return L1CbfDecision(
                heading_rad=chi,
                speed_mps=safe_spd,
                alt_m=safe_alt,
                fire=False,
                intervened=True,
                reason="hard_deck",
                h_min=h_deck,
            )

        # --- 2) 실속 방지 장벽: h_stall = V_a - V_safe ---
        h_stall = va - cfg.v_safe_mps
        v_dot_est = -G_MPS2 * math.sin(gamma)
        stall_cbf_val = v_dot_est + cfg.alpha_stall * h_stall
        high_pitch_rad = cfg.high_pitch_deg * _DEG2RAD
        stall_triggered = (
            va < cfg.v_safe_mps
            or (va < cfg.v_high_pitch_mps and gamma > high_pitch_rad)
            or (va < cfg.v_safe_mps + 25.0 and gamma > math.radians(15.0) and stall_cbf_val < 0.0)
        )
        if stall_triggered:
            # 노즈다운 언로드 + 윙레벨(현재 침로 유지) + 최대 가속
            safe_alt = max(z_deck + 260.0, own_alt - 350.0)
            safe_spd = max(nom_speed_mps, 250.0)
            return L1CbfDecision(
                heading_rad=chi,
                speed_mps=safe_spd,
                alt_m=safe_alt,
                fire=False,
                intervened=True,
                reason="stall",
                h_min=h_stall,
            )

        # --- 3) MAC 근접 충돌 방지 장벽: h_mac = ||p_i - p_j||^2 - R_safe^2 ---
        if other_tracks:
            v_u = v_ned / va
            a_proj = np.zeros(3, dtype=float)
            mac_intervened = False
            h_mac_min = float("inf")
            r_safe_sq = cfg.r_safe_m * cfg.r_safe_m
            low_speed = va < cfg.low_speed_mps

            for idx_other, ot in enumerate(other_tracks):
                if ot.entity_id == own_id:
                    continue
                # dp = p_i - p_j (NED: own - other)
                dn_to_other, de_to_other = ned_offset_s(own_lat, own_lon, ot.lat_deg, ot.lon_deg)
                dd_to_other = -(ot.alt_m - own_alt)
                dp = np.array([-dn_to_other, -de_to_other, -dd_to_other], dtype=float)
                dist_sq = float(np.dot(dp, dp))
                dist = math.sqrt(max(dist_sq, 1e-9))
                if dist > cfg.mac_detect_range_m:
                    continue

                v_j = np.array([ot.vn, ot.ve, ot.vd], dtype=float)
                dv = v_ned - v_j
                dv_sq = float(np.dot(dv, dv))
                h_mac = dist_sq - r_safe_sq
                h_dot = 2.0 * float(np.dot(dp, dv))
                cbf_lhs = h_dot + cfg.alpha_mac * h_mac

                t_cpa = 0.0
                if dv_sq > 1.0:
                    t_cpa = max(0.0, min(cfg.t_cpa_horizon_s, -float(np.dot(dp, dv)) / dv_sq))
                dp_cpa = dp + dv * t_cpa
                d_cpa = float(np.linalg.norm(dp_cpa))

                closing = float(np.dot(dp, dv)) < 0.0
                violated = (
                    (cbf_lhs < 0.0 and closing)
                    or (dist < cfg.r_safe_m)
                    or (closing and t_cpa > 0.0 and d_cpa < cfg.r_cpa_m)
                )
                if not violated:
                    continue

                mac_intervened = True
                h_mac_min = min(h_mac_min, h_mac)

                sep_vec = dp_cpa if d_cpa > 5.0 else dp
                sep_norm = float(np.linalg.norm(sep_vec))
                if sep_norm > 1e-3:
                    n_hat = sep_vec / sep_norm
                else:
                    n_hat = np.array([-math.sin(chi), math.cos(chi), 0.0], dtype=float)

                n_perp = n_hat - float(np.dot(n_hat, v_u)) * v_u
                if low_speed and n_perp[2] < 0.0:
                    n_perp[2] = 0.0
                np_norm = float(np.linalg.norm(n_perp))
                if np_norm < 0.35:
                    right_u = np.array([-math.sin(chi), math.cos(chi), 0.0], dtype=float)
                    bias = 1.0 if own_id >= ot.entity_id else -1.0
                    if low_speed:
                        v_dir = 0.15 if own_alt > z_margin + 300.0 else 0.0
                        n_perp = bias * right_u + np.array([0.0, 0.0, v_dir], dtype=float)
                    else:
                        v_dir = -0.85 if (own_alt < 1500.0 or idx_other % 2 == 0) else 0.65
                        n_perp = 0.6 * bias * right_u + np.array([0.0, 0.0, v_dir], dtype=float)
                    n_perp = n_perp - float(np.dot(n_perp, v_u)) * v_u
                    if low_speed and n_perp[2] < 0.0:
                        n_perp[2] = 0.0
                    np_norm = max(float(np.linalg.norm(n_perp)), 1e-6)
                n_dir = n_perp / np_norm

                if low_speed:
                    g_cap = 2.0 + 3.0 * max(0.0, min(1.0, (va - cfg.v_safe_mps) / max(cfg.low_speed_mps - cfg.v_safe_mps, 1.0)))
                    base_g = min(2.0, g_cap)
                else:
                    g_cap = cfg.mac_max_avoid_g
                    base_g = 3.5

                urgency_dist = max(0.0, (cfg.r_safe_m * 1.5 - dist) / (cfg.r_safe_m * 1.5))
                urgency_cpa = max(0.0, (cfg.r_cpa_m - d_cpa) / max(cfg.r_cpa_m, 1.0)) if closing else 0.0
                urgency = min(1.0, max(urgency_dist, urgency_cpa, 0.45 if cbf_lhs < 0.0 else 0.0))
                a_req = (base_g + (g_cap - base_g) * urgency) * G_MPS2

                proj_val = float(np.dot(n_dir, a_proj))
                if proj_val < a_req:
                    a_proj = a_proj + (a_req - proj_val) * n_dir

            if mac_intervened:
                # 회피 가속도 벡터를 HSA(침로·속도·고도)로 변환
                lat_n, lat_e = float(a_proj[0]), float(a_proj[1])
                if math.hypot(lat_n, lat_e) > 1.0:
                    safe_hdg = math.atan2(lat_e, lat_n)
                else:
                    safe_hdg = wrap_pi_s(chi + 0.75)
                # NED -z가 상승(+alt)
                alt_delta = max(-250.0, min(350.0, -float(a_proj[2]) * 4.5))
                if low_speed:
                    alt_delta = min(0.0, alt_delta)
                safe_alt = max(z_deck + 260.0, min(18000.0, own_alt + alt_delta))
                safe_spd = max(210.0, min(285.0, va + 25.0))
                return L1CbfDecision(
                    heading_rad=safe_hdg,
                    speed_mps=safe_spd,
                    alt_m=safe_alt,
                    fire=False,
                    intervened=True,
                    reason="mac",
                    h_min=h_mac_min,
                )

        # 모든 장벽 안전 -> 원 명령 무개입 통과
        return L1CbfDecision(
            heading_rad=nom_heading_rad,
            speed_mps=nom_speed_mps,
            alt_m=nom_alt_m,
            fire=nom_fire,
            intervened=False,
            reason="none",
            h_min=1.0,
        )

"""RL-CBF 안전 필터 및 Run-Time Assurance(RTA) 범용 래퍼 (순수 NumPy, 5-DoF F-16 호환).

근거 문헌 (공개 Distribution A):
- Cheng, R., Orosz, G., Murray, R. M., & Burdick, J. W. (2019).
  "End-to-End Safe Reinforcement Learning through Barrier Functions for
  Safety-Critical Continuous Control Tasks." AAAI 2019, arXiv:1903.08792.
- Hobbs, K. L., Mote, M. L., Abate, M. C., Coogan, S. D., & Feron, E. M. (2021).
  "Run Time Assurance for Safety-Critical Systems." AFRL-2021-2407 (Distro A),
  arXiv:2110.03506.

3대 제어장벽함수(CBF) 최소 개입 안전 필터:
1. Hard Deck 장벽: h_deck = z - z_deck (z_deck = 304.8 m, 안전 마진 600 m)
2. 실속 방지 장벽: h_stall = V_a - V_safe (V_safe = 95 m/s, 실속 50 m/s 대비 여유)
3. MAC 근접 충돌 방지 장벽: h_mac = ||p_i - p_j||^2 - R_safe^2 (closed-form CBF-QP)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from .dof5_f16 import ALT, F16Dof5Dynamics, G_MPS2, VA, wind_euler, wrap_pi
from .gnc_5dof import GncCommand

DEG2RAD = math.pi / 180.0


@dataclass(frozen=True)
class CbfConfig:
    """3대 CBF 안전 장벽 파라미터."""

    # 1. MAC 근접 충돌 방지 장벽 (아군 + 적기 전원 대상)
    r_safe_m: float = 280.0          # 장벽 안전 반경 R_safe [m]
    r_cpa_m: float = 180.0           # 예측 최접근 거리(CPA) 경고 반경 [m]
    t_cpa_horizon_s: float = 3.0     # CPA 예측 시간 지평 [s]
    mac_detect_range_m: float = 950.0
    alpha_mac: float = 1.8           # CBF 클래스-K 감쇠 계수 [1/s]
    mac_max_avoid_g: float = 8.5     # 최대 회피 기동 가속도 [g]

    # 2. 실속 방지 장벽 (실속 50 m/s 대비 충분한 에너지 여유)
    v_safe_mps: float = 95.0         # 기본 실속 안전 속도 [m/s]
    v_high_pitch_mps: float = 135.0  # 고피치 에너지 보호 진입 속도 [m/s]
    high_pitch_deg: float = 35.0     # 고피치 기준각 [deg]
    alpha_stall: float = 0.8         # 실속 CBF 클래스-K 계수 [1/s]

    # 3. Hard Deck 장벽 (1,000 ft = 304.8 m)
    z_deck_m: float = 304.8
    z_margin_m: float = 600.0
    alpha_deck: float = 0.65         # Hard Deck CBF 클래스-K 계수 [1/s]


@dataclass(frozen=True)
class CbfDecision:
    """CBF 안전 필터 판정 결과."""

    cmd: GncCommand
    fire: bool
    intervened: bool
    reason: str  # "none" | "hard_deck" | "stall" | "mac"
    h_min: float


class CbfSafetyFilter:
    """3대 CBF(Hard Deck / Stall / MAC) 최소 개입 안전 필터 (Closed-Form CBF-QP)."""

    def __init__(self, dyn: F16Dof5Dynamics, cfg: CbfConfig | None = None) -> None:
        self.dyn = dyn
        self.p = dyn.p
        self.cfg = cfg or CbfConfig()

    def _nominal_accel_ned(self, own_x: np.ndarray, cmd: GncCommand) -> np.ndarray:
        """상위 GncCommand로부터 대략적 희망 직교 가속도(NED)를 추출한다."""
        if cmd.mode == "accel" and cmd.acc_cmd_ned is not None:
            return np.asarray(cmd.acc_cmd_ned, dtype=float)
        return np.zeros(3, dtype=float)

    def filter(
        self,
        own_x: np.ndarray,
        nom_cmd: GncCommand,
        nom_fire: bool,
        other_states: list[np.ndarray],
        own_id_bias: int = 0,
    ) -> CbfDecision:
        """원 조종기 명령에 3대 CBF 안전 장벽을 최소 개입으로 적용한다.

        안전 영역에서는 원 명령을 그대로(무변경) 통과시킨다.
        """
        cfg = self.cfg
        alt = float(own_x[ALT])
        va = max(10.0, float(own_x[VA]))
        chi, gamma, mu = wind_euler(own_x)
        v_down = -va * math.sin(gamma)  # 하강 양(+)

        # --- 1) Hard Deck 장벽: h_deck = z - z_deck ---
        h_deck = alt - cfg.z_deck_m
        h_deck_dot = -v_down
        n_pull = max(4.0, min(7.0, 0.80 * self.p.nz_max))
        # 정지 고도 여유 (하강 속도 제동 + 롤 복귀 시간)
        h_stop = (
            (max(0.0, v_down) ** 2) / (2.0 * (n_pull - 1.0) * G_MPS2)
            + max(0.0, v_down) * 1.5
            + 180.0
        )
        deck_cbf_val = h_deck_dot + cfg.alpha_deck * (alt - cfg.z_margin_m)
        deck_triggered = (
            alt < cfg.z_margin_m and (v_down > 10.0 or h_deck < 180.0)
        ) or (
            h_deck < h_stop and v_down > 5.0
        ) or (
            deck_cbf_val < 0.0 and alt < cfg.z_margin_m + 350.0 and v_down > 15.0
        )
        if deck_triggered:
            # 윙레벨 + 풀업 (배면 시 언로드 후 즉시 롤 복귀)
            roll_err = wrap_pi(0.0 - mu)
            pw_cmd = max(
                -self.p.roll_rate_max_rps,
                min(self.p.roll_rate_max_rps, 5.5 * roll_err),
            )
            nz_safe = 0.6 if abs(mu) > math.radians(55.0) else max(4.5, min(7.5, n_pull))
            safe_cmd = GncCommand(
                mode="maneuver",
                nz_cmd=float(nz_safe),
                mu_cmd=0.0,
                roll_rate_cmd=float(pw_cmd),
                throttle_cmd=float(self.p.max_throttle),
            )
            return CbfDecision(safe_cmd, False, True, "hard_deck", h_deck)

        # --- 2) 실속 방지 장벽: h_stall = V_a - V_safe ---
        h_stall = va - cfg.v_safe_mps
        # 근사 종방향 가속도 추정 (중력 감속 항 중심)
        v_dot_est = -G_MPS2 * math.sin(gamma)
        stall_cbf_val = v_dot_est + cfg.alpha_stall * h_stall
        high_pitch_rad = cfg.high_pitch_deg * DEG2RAD
        stall_triggered = (
            va < cfg.v_safe_mps
            or (va < cfg.v_high_pitch_mps and gamma > high_pitch_rad)
            or (va < cfg.v_safe_mps + 25.0 and gamma > math.radians(15.0) and stall_cbf_val < 0.0)
        )
        if stall_triggered:
            # 노즈다운 언로드(nz <= 0.5) + 윙레벨 + 최대 추력
            roll_err = wrap_pi(0.0 - mu)
            pw_cmd = max(
                -self.p.roll_rate_max_rps,
                min(self.p.roll_rate_max_rps, 5.0 * roll_err),
            )
            if va < 85.0 and gamma > math.radians(10.0):
                nz_safe = -0.2
            elif gamma > math.radians(20.0):
                nz_safe = 0.2
            else:
                nz_safe = 0.45
            safe_cmd = GncCommand(
                mode="maneuver",
                nz_cmd=float(nz_safe),
                mu_cmd=0.0,
                roll_rate_cmd=float(pw_cmd),
                throttle_cmd=float(self.p.max_throttle),
            )
            return CbfDecision(safe_cmd, False, True, "stall", h_stall)

        # --- 3) MAC 근접 충돌 방지 장벽: h_mac = ||p_i - p_j||^2 - R_safe^2 ---
        if other_states:
            own_obs = self.dyn.observables(own_x)
            p_i = own_obs.pos_ned
            v_i = own_obs.vel_ned
            v_norm = max(float(np.linalg.norm(v_i)), 1.0)
            v_u = v_i / v_norm

            a_nom = self._nominal_accel_ned(own_x, nom_cmd)
            a_proj = a_nom.copy()
            mac_intervened = False
            h_mac_min = float("inf")
            r_safe_sq = cfg.r_safe_m * cfg.r_safe_m

            for idx_other, ox in enumerate(other_states):
                opp_obs = self.dyn.observables(ox)
                dp = p_i - opp_obs.pos_ned
                dist_sq = float(np.dot(dp, dp))
                dist = math.sqrt(max(dist_sq, 1e-9))
                if dist > cfg.mac_detect_range_m:
                    continue

                dv = v_i - opp_obs.vel_ned
                dv_sq = float(np.dot(dv, dv))
                h_mac = dist_sq - r_safe_sq
                h_dot = 2.0 * float(np.dot(dp, dv))
                cbf_lhs = h_dot + cfg.alpha_mac * h_mac

                # 예측 최접근 거리(CPA)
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

                # 반발 법선: CPA 시점의 상대 위치 벡터 우선 (정면 충돌 시 수평 우현+수직 분리)
                sep_vec = dp_cpa if d_cpa > 5.0 else dp
                sep_norm = float(np.linalg.norm(sep_vec))
                if sep_norm > 1e-3:
                    n_hat = sep_vec / sep_norm
                else:
                    n_hat = np.array([-math.sin(chi), math.cos(chi), 0.0], dtype=float)

                # 속도 직교 평면 투영
                n_perp = n_hat - float(np.dot(n_hat, v_u)) * v_u
                # 저속 구간(V_a < 130 m/s)에서는 수직 풀업(-z) 에너지 고갈·실속을 방지하기 위해 수평 편향
                low_speed = va < 130.0
                if low_speed and n_perp[2] < 0.0:
                    n_perp[2] = 0.0
                np_norm = float(np.linalg.norm(n_perp))
                if np_norm < 0.35:
                    # 정면 정충돌 특이점 해소: 저속 시 순수 수평(+약하강) 회피, 정상 속도 시 수직+우현 복합 회피
                    right_u = np.array([-math.sin(chi), math.cos(chi), 0.0], dtype=float)
                    if low_speed:
                        h_dir = 1.0 if (own_id_bias % 2 == 0) else -1.0
                        v_dir = 0.15 if alt > cfg.z_margin_m + 300.0 else 0.0
                    else:
                        # NED에서 -z가 상승(풀업). 윙레벨에서 롤 지연 없이 즉각 고-G 양력 생성
                        v_dir = -1.0 if (alt < 1500.0 or (own_id_bias + idx_other) % 2 == 0) else -0.65
                        h_dir = 0.45 if (own_id_bias % 2 == 0) else -0.45
                    n_perp = h_dir * right_u + np.array([0.0, 0.0, v_dir], dtype=float)
                    n_perp = n_perp - float(np.dot(n_perp, v_u)) * v_u
                    if low_speed and n_perp[2] < 0.0:
                        n_perp[2] = 0.0
                    np_norm = max(float(np.linalg.norm(n_perp)), 1e-6)
                n_dir = n_perp / np_norm

                # 저속 구간 G-캡 제한: 유도항력 과다에 따른 실속 전이 방지
                if low_speed:
                    g_cap = 2.0 + 3.0 * max(0.0, min(1.0, (va - cfg.v_safe_mps) / max(130.0 - cfg.v_safe_mps, 1.0)))
                    base_g = min(2.0, g_cap)
                else:
                    g_cap = cfg.mac_max_avoid_g
                    base_g = 3.5

                # Closed-form CBF-QP 최소 개입 반공간 투영: n_dir · a >= a_req
                # 거리가 가까울수록·CPA가 짧을수록 요구 회피 가속도 증가
                urgency_dist = max(0.0, (cfg.r_safe_m * 1.5 - dist) / (cfg.r_safe_m * 1.5))
                urgency_cpa = max(0.0, (cfg.r_cpa_m - d_cpa) / max(cfg.r_cpa_m, 1.0)) if closing else 0.0
                urgency = min(1.0, max(urgency_dist, urgency_cpa, 0.45 if cbf_lhs < 0.0 else 0.0))
                a_req = (base_g + (g_cap - base_g) * urgency) * G_MPS2

                proj_val = float(np.dot(n_dir, a_proj))
                if proj_val < a_req:
                    a_proj = a_proj + (a_req - proj_val) * n_dir

            if mac_intervened:
                # 직교 성분 유지 및 최대 회피 하중 클램프 (저속 G-캡 반영)
                a_proj = a_proj - float(np.dot(a_proj, v_u)) * v_u
                if va < 130.0 and a_proj[2] < 0.0:
                    a_proj[2] = 0.0
                a_mag = float(np.linalg.norm(a_proj))
                g_lim = (
                    2.0 + 3.0 * max(0.0, min(1.0, (va - cfg.v_safe_mps) / max(130.0 - cfg.v_safe_mps, 1.0)))
                    if va < 130.0
                    else cfg.mac_max_avoid_g
                )
                a_lim = g_lim * G_MPS2
                if a_mag > a_lim:
                    a_proj = a_proj * (a_lim / a_mag)
                v_cmd = max(210.0, min(280.0, va + 30.0))
                safe_cmd = GncCommand(mode="accel", acc_cmd_ned=a_proj, speed_mps=float(v_cmd))
                return CbfDecision(safe_cmd, False, True, "mac", h_mac_min)

        # 모든 장벽 안전 -> 원 명령 무개입 통과
        return CbfDecision(nom_cmd, nom_fire, False, "none", 1.0)


class CbfWrappedPilot:
    """1:1 `PilotProtocol` (`RuleBasedBfmPilot`, `RlBfmPilot`)용 CBF-RTA 안전 래퍼."""

    def __init__(
        self,
        pilot: Any,
        dyn: F16Dof5Dynamics,
        cfg: CbfConfig | None = None,
    ) -> None:
        self.pilot = pilot
        self.cbf = CbfSafetyFilter(dyn, cfg)
        self.interventions = {"hard_deck": 0, "stall": 0, "mac": 0}

    def reset(self) -> None:
        self.pilot.reset()
        self.interventions = {"hard_deck": 0, "stall": 0, "mac": 0}

    def decide(
        self,
        own_x: np.ndarray,
        tgt_x: np.ndarray,
        own_health: float,
        own_ammo: float,
        dt: float = 0.02,
    ) -> tuple[GncCommand, bool, dict[str, object]]:
        cmd, fire, info = self.pilot.decide(own_x, tgt_x, own_health, own_ammo, dt)
        dec = self.cbf.filter(own_x, cmd, fire, [tgt_x], own_id_bias=0)
        if dec.intervened:
            self.interventions[dec.reason] += 1
        out_info = dict(info) if isinstance(info, dict) else {}
        out_info["cbf_intervened"] = dec.intervened
        out_info["cbf_reason"] = dec.reason
        return dec.cmd, dec.fire, out_info


class CbfWrappedTeam:
    """다기체 `TeamPilotProtocol` (`MultiRuleBfmTeam`, `MultiRlBfmPilot`)용 CBF-RTA 안전 래퍼."""

    def __init__(
        self,
        team: Any,
        dyn: F16Dof5Dynamics,
        cfg: CbfConfig | None = None,
    ) -> None:
        self.team = team
        self.cbf = CbfSafetyFilter(dyn, cfg)
        self.interventions = {"hard_deck": 0, "stall": 0, "mac": 0}

    def reset(self) -> None:
        self.team.reset()
        self.interventions = {"hard_deck": 0, "stall": 0, "mac": 0}

    def decide_team(
        self,
        own_states: list[np.ndarray],
        own_alive: np.ndarray,
        own_health: np.ndarray,
        own_ammo: np.ndarray,
        opp_states: list[np.ndarray],
        opp_alive: np.ndarray,
        opp_health: np.ndarray,
        dt: float = 0.02,
    ) -> tuple[list[GncCommand], list[bool], list[int]]:
        cmds, fires, targets = self.team.decide_team(
            own_states, own_alive, own_health, own_ammo,
            opp_states, opp_alive, opp_health, dt,
        )
        safe_cmds: list[GncCommand] = []
        safe_fires: list[bool] = []
        for i in range(len(own_states)):
            if not own_alive[i]:
                safe_cmds.append(cmds[i])
                safe_fires.append(False)
                continue
            others: list[np.ndarray] = []
            for k in range(len(own_states)):
                if k != i and own_alive[k]:
                    others.append(own_states[k])
            for j in range(len(opp_states)):
                if opp_alive[j]:
                    others.append(opp_states[j])
            dec = self.cbf.filter(own_states[i], cmds[i], fires[i], others, own_id_bias=i)
            if dec.intervened:
                self.interventions[dec.reason] += 1
            safe_cmds.append(dec.cmd)
            safe_fires.append(dec.fire)
        return safe_cmds, safe_fires, targets

"""규칙 기반 BFM 파일럿(4-상태 FSM + 결정론적 BT) 및 기준 상대기(BaselineOpponent).

근거: docs/68_f16_bfm_wvr_research.md §4 (Shaw 1985, Yang et al. 2024, 장세아 2012 연계).
"""

from __future__ import annotations

import math
from enum import Enum

import numpy as np

from .dof5_f16 import ALT, F16Dof5Dynamics, VA, X_E, X_N, wind_euler, wrap_pi
from .gnc_5dof import GncCommand
from .gun_wez import GunWezConfig, compute_wvr_geometry

RAD2DEG = 180.0 / math.pi
DEG2RAD = math.pi / 180.0


class BfmState(str, Enum):
    OFFENSIVE = "OFFENSIVE"
    DEFENSIVE = "DEFENSIVE"
    NEUTRAL = "NEUTRAL"
    DISENGAGE = "DISENGAGE"


class RuleBasedBfmPilot:
    """상위 4-상태 FSM + 내부 결정론적 BT 기반 F-16 WVR BFM 파일럿."""

    def __init__(
        self,
        dyn: F16Dof5Dynamics,
        wez_cfg: GunWezConfig | None = None,
        min_dwell_s: float = 0.5,
    ) -> None:
        self.dyn = dyn
        self.wez_cfg = wez_cfg or GunWezConfig()
        self.min_dwell_s = min_dwell_s
        self.state: BfmState = BfmState.NEUTRAL
        self.sub_maneuver: str = "init"
        self._dwell_s: float = 0.0

    def reset(self) -> None:
        self.state = BfmState.NEUTRAL
        self.sub_maneuver = "init"
        self._dwell_s = 0.0

    def _update_fsm(
        self,
        aa_deg: float,
        ata_deg: float,
        ata_t_deg: float,
        rng: float,
        ammo: float,
        health: float,
        d_es: float,
        dt: float,
    ) -> None:
        self._dwell_s += dt
        if ammo <= 0.0 or (health < 0.15 and d_es > 200.0):
            self.state = BfmState.DISENGAGE
            self._dwell_s = 0.0
            return

        if self._dwell_s < self.min_dwell_s:
            return

        prev = self.state
        if self.state == BfmState.NEUTRAL:
            if aa_deg < 60.0 and ata_deg < 65.0 and rng < 4200.0:
                self.state = BfmState.OFFENSIVE
            elif aa_deg > 120.0 and ata_t_deg < 45.0 and rng < 3200.0:
                self.state = BfmState.DEFENSIVE
        elif self.state == BfmState.OFFENSIVE:
            if aa_deg > 125.0 and ata_t_deg < 45.0 and rng < 3000.0:
                self.state = BfmState.DEFENSIVE
            elif rng > 5200.0 or (aa_deg > 75.0 and ata_deg > 80.0):
                self.state = BfmState.NEUTRAL
        elif self.state == BfmState.DEFENSIVE:
            if aa_deg < 55.0 and ata_deg < 55.0 and rng < 4000.0:
                self.state = BfmState.OFFENSIVE
            elif rng > 3700.0 or ata_t_deg > 80.0:
                self.state = BfmState.NEUTRAL

        if self.state != prev:
            self._dwell_s = 0.0

    def decide(
        self,
        own_x: np.ndarray,
        tgt_x: np.ndarray,
        own_health: float,
        own_ammo: float,
        dt: float = 0.02,
    ) -> tuple[GncCommand, bool, dict[str, object]]:
        """현재 교전 상태에서 (GncCommand, fire_gun, debug_info) 를 결정한다."""
        own_obs = self.dyn.observables(own_x)
        tgt_obs = self.dyn.observables(tgt_x)
        geom = compute_wvr_geometry(
            own_obs.pos_ned,
            own_obs.vel_ned,
            own_obs.nose_ned,
            tgt_obs.pos_ned,
            tgt_obs.vel_ned,
            tgt_obs.nose_ned,
        )

        aa_deg = geom.aa_rad * RAD2DEG
        ata_deg = geom.ata_rad * RAD2DEG
        ata_t_deg = geom.ata_tgt_rad * RAD2DEG
        rng = geom.range_m
        vc = geom.closing_speed_mps
        d_es = own_obs.specific_energy_m - tgt_obs.specific_energy_m
        v_corner = min(270.0, max(195.0, own_obs.corner_speed_mps))

        self._update_fsm(aa_deg, ata_deg, ata_t_deg, rng, own_ammo, own_health, d_es, dt)

        # 기총 사격 판단 (실제 WEZ 콘 내부에서만 사격해 탄약 보존)
        fire_gun = (
            own_ammo > 0.0
            and self.wez_cfg.r_min_m <= rng <= self.wez_cfg.r_max_m
            and ata_deg <= self.wez_cfg.cone_half_angle_deg + 0.4
        )

        # 상태별 결정론적 BT 기동 선택
        if self.state == BfmState.OFFENSIVE:
            cmd = self._bt_offensive(own_x, tgt_x, own_obs, tgt_obs, rng, vc, aa_deg, ata_deg, v_corner)
        elif self.state == BfmState.DEFENSIVE:
            cmd = self._bt_defensive(own_x, tgt_x, own_obs, tgt_obs, rng, vc, ata_t_deg, v_corner)
        elif self.state == BfmState.NEUTRAL:
            cmd = self._bt_neutral(own_x, tgt_x, own_obs, tgt_obs, rng, v_corner, d_es)
        else:
            cmd = self._bt_disengage(own_x, tgt_x, own_obs)

        info: dict[str, object] = {
            "state": self.state.value,
            "maneuver": self.sub_maneuver,
            "range_m": rng,
            "aa_deg": aa_deg,
            "ata_deg": ata_deg,
            "ata_t_deg": ata_t_deg,
            "d_es_m": d_es,
            "j_lambda": geom.j_lambda,
        }
        return cmd, fire_gun, info

    def _bt_offensive(
        self,
        own_x: np.ndarray,
        tgt_x: np.ndarray,
        own_obs,
        tgt_obs,
        rng: float,
        vc: float,
        aa_deg: float,
        ata_deg: float,
        v_corner: float,
    ) -> GncCommand:
        tgt_va = float(tgt_x[VA])
        # 1) WEZ 사격권: WEZ 판정 방식에 맞춰 정밀 조준 + 속도 매칭
        if rng <= self.wez_cfg.r_max_m * 1.35 and ata_deg < 30.0:
            self.sub_maneuver = "gun_track"
            v_des = max(145.0, min(280.0, tgt_va + max(-35.0, min(40.0, 0.08 * (rng - 450.0)))))
            return GncCommand(
                mode="pursuit",
                target_pos_ned=tgt_obs.pos_ned,
                target_vel_ned=tgt_obs.vel_ned,
                target_acc_ned=tgt_obs.acc_ned,
                pursuit_type="lead" if self.wez_cfg.use_lead_compensation else "pure",
                speed_mps=v_des,
            )

        # 2) 근거리 고속 접근(오버슈트 위험): High Yo-Yo (상승하며 감속 + 선회반경 축소)
        if rng < 750.0 and vc > 65.0:
            self.sub_maneuver = "high_yoyo"
            yoyo_pos = tgt_obs.pos_ned + np.array([0.0, 0.0, -350.0], dtype=float)
            return GncCommand(
                mode="pursuit",
                target_pos_ned=yoyo_pos,
                target_vel_ned=tgt_obs.vel_ned,
                pursuit_type="lag",
                lag_distance_m=220.0,
                speed_mps=max(160.0, tgt_va),
            )

        # 3) 중거리 저속: Low Yo-Yo (하강해 코너 속도 회복)
        if rng > 1500.0 and float(own_x[VA]) < v_corner - 20.0 and float(own_x[ALT]) > 1400.0:
            self.sub_maneuver = "low_yoyo"
            yoyo_pos = tgt_obs.pos_ned + np.array([0.0, 0.0, +250.0], dtype=float)
            return GncCommand(
                mode="pursuit",
                target_pos_ned=yoyo_pos,
                target_vel_ned=tgt_obs.vel_ned,
                pursuit_type="pure",
                speed_mps=v_corner + 25.0,
            )

        # 4) 기본 공격 추격: AA가 크면 Lag, 작으면 Lead/Pure
        if aa_deg > 40.0 and rng < 1200.0:
            self.sub_maneuver = "lag_pursuit"
            return GncCommand(
                mode="pursuit",
                target_pos_ned=tgt_obs.pos_ned,
                target_vel_ned=tgt_obs.vel_ned,
                pursuit_type="lag",
                lag_distance_m=240.0,
                speed_mps=v_corner,
            )

        self.sub_maneuver = "pure_pursuit"
        return GncCommand(
            mode="pursuit",
            target_pos_ned=tgt_obs.pos_ned,
            target_vel_ned=tgt_obs.vel_ned,
            pursuit_type="pure",
            speed_mps=max(v_corner, tgt_va + 25.0),
        )

    def _bt_defensive(
        self,
        own_x: np.ndarray,
        tgt_x: np.ndarray,
        own_obs,
        tgt_obs,
        rng: float,
        vc: float,
        ata_t_deg: float,
        v_corner: float,
    ) -> GncCommand:
        # 적기 방향 벡터로 좌/우 판별
        chi, _, _ = wind_euler(own_x)
        y0 = np.array([-math.sin(chi), math.cos(chi), 0.0], dtype=float)
        rel = tgt_obs.pos_ned - own_obs.pos_ned
        turn_sign = 1.0 if float(np.dot(rel, y0)) >= 0.0 else -1.0

        # 1) 적 기총 WEZ 임박: Break Turn (적기 쪽 최대 순간 선회)
        if rng < 1300.0 and ata_t_deg < 20.0:
            self.sub_maneuver = "break_turn"
            return GncCommand(
                mode="maneuver",
                nz_cmd=8.0,
                mu_cmd=turn_sign * 82.0 * DEG2RAD,
                throttle_cmd=self.dyn.p.max_throttle,
            )

        # 2) 근거리 고속 추격자: Flat/Rolling Scissors (급반전 선회로 오버슈트 유도)
        if rng < 700.0 and vc > 40.0:
            self.sub_maneuver = "scissors"
            return GncCommand(
                mode="maneuver",
                nz_cmd=6.5,
                mu_cmd=turn_sign * 78.0 * DEG2RAD,
                throttle_cmd=0.45,
            )

        # 3) 고도 여유 + 저속: Split-S (하강 선회로 에너지 회복)
        if float(own_x[ALT]) > 2200.0 and float(own_x[VA]) < v_corner - 30.0:
            self.sub_maneuver = "split_s"
            return GncCommand(
                mode="maneuver",
                nz_cmd=5.5,
                mu_cmd=turn_sign * 135.0 * DEG2RAD,
                throttle_cmd=self.dyn.p.max_throttle,
            )

        # 4) 기본 방어 급선회 (코너 속도 유지)
        self.sub_maneuver = "defensive_turn"
        return GncCommand(
            mode="maneuver",
            nz_cmd=6.5,
            mu_cmd=turn_sign * 75.0 * DEG2RAD,
            speed_mps=v_corner,
        )

    def _bt_neutral(
        self,
        own_x: np.ndarray,
        tgt_x: np.ndarray,
        own_obs,
        tgt_obs,
        rng: float,
        v_corner: float,
        d_es: float,
    ) -> GncCommand:
        # 교차 전: 코너 속도로 Lead Turn 진입
        if rng > 1800.0:
            self.sub_maneuver = "merge_lead_turn"
            return GncCommand(
                mode="pursuit",
                target_pos_ned=tgt_obs.pos_ned,
                target_vel_ned=tgt_obs.vel_ned,
                pursuit_type="lead",
                speed_mps=v_corner,
            )
        # 교차 직후: F-16 에너지 우위 시 Two-Circle Rate Fight, 저속 시 Pure 추격
        self.sub_maneuver = "two_circle_rate" if d_es >= -150.0 else "one_circle_turn"
        return GncCommand(
            mode="pursuit",
            target_pos_ned=tgt_obs.pos_ned,
            target_vel_ned=tgt_obs.vel_ned,
            pursuit_type="pure",
            speed_mps=v_corner,
        )

    def _bt_disengage(self, own_x: np.ndarray, tgt_x: np.ndarray, own_obs) -> GncCommand:
        self.sub_maneuver = "vertical_extension_disengage"
        rel = own_obs.pos_ned - np.array([float(tgt_x[X_N]), float(tgt_x[X_E]), -float(tgt_x[ALT])])
        away_chi = math.atan2(float(rel[1]), float(rel[0]))
        return GncCommand(
            mode="hsa",
            heading_rad=away_chi,
            speed_mps=310.0,
            alt_m=max(1500.0, float(own_x[ALT]) + 400.0),
            throttle_cmd=self.dyn.p.max_throttle,
        )


class BaselineOpponent:
    """1단계 검증 및 2단계 RL 커리큘럼용 기준 상대기 3종 (`level`, `orbit`, `evasive_turn`)."""

    def __init__(
        self,
        dyn: F16Dof5Dynamics,
        mode: str = "orbit",
        cruise_speed_mps: float = 210.0,
        cruise_alt_m: float = 3000.0,
        orbit_bank_deg: float = 45.0,
    ) -> None:
        self.dyn = dyn
        self.mode = mode
        self.cruise_speed_mps = cruise_speed_mps
        self.cruise_alt_m = cruise_alt_m
        self.orbit_bank_rad = orbit_bank_deg * DEG2RAD
        self._init_heading: float | None = None

    def reset(self) -> None:
        self._init_heading = None

    def decide(
        self,
        own_x: np.ndarray,
        tgt_x: np.ndarray,
        own_health: float,
        own_ammo: float,
        dt: float = 0.02,
    ) -> tuple[GncCommand, bool, dict[str, object]]:
        if self._init_heading is None:
            self._init_heading = wind_euler(own_x)[0]

        if self.mode == "level":
            cmd = GncCommand(
                mode="hsa",
                heading_rad=self._init_heading,
                speed_mps=self.cruise_speed_mps,
                alt_m=self.cruise_alt_m,
            )
            return cmd, False, {"mode": "level"}

        if self.mode == "orbit":
            nz_turn = 1.0 / max(math.cos(self.orbit_bank_rad), 0.25)
            # 고도 유지 미세 보정
            dh = self.cruise_alt_m - float(own_x[ALT])
            _, gamma_now, _ = wind_euler(own_x)
            nz_cmd = max(1.0, min(4.5, nz_turn + 0.002 * dh - 1.5 * gamma_now))
            cmd = GncCommand(
                mode="maneuver",
                nz_cmd=nz_cmd,
                mu_cmd=self.orbit_bank_rad,
                speed_mps=self.cruise_speed_mps,
            )
            return cmd, False, {"mode": "orbit"}

        # "evasive_turn": 적이 2.5 km 이내로 접근하면 수평 고기동 회피 선회 (수직 상승 폭주 방지)
        own_pos = np.array([float(own_x[X_N]), float(own_x[X_E]), -float(own_x[ALT])])
        tgt_pos = np.array([float(tgt_x[X_N]), float(tgt_x[X_E]), -float(tgt_x[ALT])])
        rel = tgt_pos - own_pos
        rng = float(np.linalg.norm(rel))
        if rng < 2500.0:
            chi, gamma, _ = wind_euler(own_x)
            y0 = np.array([-math.sin(chi), math.cos(chi), 0.0])
            turn_sign = 1.0 if float(np.dot(rel, y0)) >= 0.0 else -1.0
            # 고도·경로각을 수평 부근으로 유지하도록 뱅크각을 cos(mu) ≈ (cos(gamma) + d_gamma)/nz 로 정합
            nz_ev = 4.5 if float(own_x[VA]) > 170.0 else 2.5
            dh = self.cruise_alt_m - float(own_x[ALT])
            gamma_des = max(-0.20, min(0.20, 0.0012 * dh))
            cos_mu_req = max(0.05, min(0.95, (math.cos(gamma) + 2.2 * (gamma_des - gamma)) / nz_ev))
            mu_ev = turn_sign * math.acos(cos_mu_req)
            cmd = GncCommand(
                mode="maneuver",
                nz_cmd=nz_ev,
                mu_cmd=mu_ev,
                speed_mps=230.0,
            )
            return cmd, False, {"mode": "evasive_turn", "evading": True}

        cmd = GncCommand(
            mode="hsa",
            heading_rad=wrap_pi(self._init_heading),
            speed_mps=self.cruise_speed_mps,
            alt_m=self.cruise_alt_m,
        )
        return cmd, False, {"mode": "evasive_turn", "evading": False}

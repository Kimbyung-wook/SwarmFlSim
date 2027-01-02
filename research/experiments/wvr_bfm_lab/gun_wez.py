"""DARPA ADT 기반 기총(M61A1 Vulcan 20mm) WEZ 및 WVR 교전 기하학 모델.

근거: docs/68_f16_bfm_wvr_research.md §2.2, §3.1~3.2
- Pope et al. (2021, arXiv:2105.00990): R in [500, 3000] ft (152.4 ~ 914.4 m),
  기수 콘 각도, 거리 반비례 연속 손상률 누적.
- GD-OTS M61A1 공개 제원: 6,000 rpm (100 rps), 포구초속 1,030 m/s, F-16 511발.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .dof5_f16 import G_MPS2

RAD2DEG = 180.0 / math.pi
DEG2RAD = math.pi / 180.0


@dataclass(frozen=True)
class WvrGeometry:
    """아군(ownship) 기준 적기(target)와의 WVR 상대 기하학 지표."""

    range_m: float
    closing_speed_mps: float
    aa_rad: float        # Aspect Angle [0, pi]: 0 = 적기 6시 정후방, pi = 정면
    ata_rad: float       # Antenna Train Angle [0, pi]: 아군 기수 vs LOS
    ata_tgt_rad: float   # 적기 입장 ATA [0, pi]: 적기 기수 vs (적->아군 LOS)
    hca_rad: float       # Heading Crossing Angle [0, pi]
    tca_rad: float       # 수평 Track Crossing Angle [0, pi]
    los_unit: np.ndarray
    j_lambda: float      # 장세아(2012) 각도 성능 지수 J_lambda in [0, 100]


def _safe_unit(v: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    if n < 1e-9:
        return fallback.copy()
    return v / n


def _angle_between(u: np.ndarray, v: np.ndarray) -> float:
    dot = float(np.clip(np.dot(u, v), -1.0, 1.0))
    return math.acos(dot)


def compute_wvr_geometry(
    own_pos: np.ndarray,
    own_vel: np.ndarray,
    own_nose: np.ndarray,
    tgt_pos: np.ndarray,
    tgt_vel: np.ndarray,
    tgt_nose: np.ndarray,
) -> WvrGeometry:
    """Shaw(1985) 정의에 따라 AA, ATA, ATA_t, HCA, TCA, 거리, 접근속도를 계산한다."""
    rel = tgt_pos - own_pos
    rng = float(np.linalg.norm(rel))
    los = _safe_unit(rel, np.array([1.0, 0.0, 0.0], dtype=float))

    own_v_u = _safe_unit(own_vel, own_nose)
    tgt_v_u = _safe_unit(tgt_vel, tgt_nose)
    own_n_u = _safe_unit(own_nose, own_v_u)
    tgt_n_u = _safe_unit(tgt_nose, tgt_v_u)

    # AA: 적기 꼬리(-tgt_v_u)와 적->아군 시선(-los) 사잇각 = angle(tgt_v_u, los)
    aa = _angle_between(tgt_v_u, los)
    # ATA: 아군 기수(own_n_u)와 아군->적 시선(los) 사잇각
    ata = _angle_between(own_n_u, los)
    # 적기 입장 ATA: 적기 기수(tgt_n_u)와 적->아군 시선(-los) 사잇각
    ata_tgt = _angle_between(tgt_n_u, -los)
    # HCA: 두 속도벡터 사잇각
    hca = _angle_between(own_v_u, tgt_v_u)
    # TCA: 수평 속도벡터 사잇각
    own_vh = _safe_unit(np.array([own_vel[0], own_vel[1], 0.0]), np.array([1.0, 0.0, 0.0]))
    tgt_vh = _safe_unit(np.array([tgt_vel[0], tgt_vel[1], 0.0]), np.array([1.0, 0.0, 0.0]))
    tca = _angle_between(own_vh, tgt_vh)

    # 접근속도 V_c = -(v_t - v_o) . los = (v_o - v_t) . los
    closing = float(np.dot(own_vel - tgt_vel, los))
    # 장세아(2012) 각도 성능 지수: J_lambda = 50*(1 - lambda/180) + 50*(1 - epsilon/180)
    j_lambda = 50.0 * (1.0 - (ata * RAD2DEG) / 180.0) + 50.0 * (1.0 - (aa * RAD2DEG) / 180.0)

    return WvrGeometry(
        range_m=rng,
        closing_speed_mps=closing,
        aa_rad=aa,
        ata_rad=ata,
        ata_tgt_rad=ata_tgt,
        hca_rad=hca,
        tca_rad=tca,
        los_unit=los,
        j_lambda=j_lambda,
    )


def compute_lead_aim_point(
    own_pos: np.ndarray,
    own_vel: np.ndarray,
    tgt_pos: np.ndarray,
    tgt_vel: np.ndarray,
    tgt_acc: np.ndarray | None = None,
    muzzle_velocity_mps: float = 1030.0,
) -> tuple[np.ndarray, float]:
    """1차 탄도 비행시간 및 중력 낙하를 반영한 기총 리드 조준점(NED)을 계산한다."""
    rel = tgt_pos - own_pos
    rng = float(np.linalg.norm(rel))
    own_speed = float(np.linalg.norm(own_vel))
    tof = rng / max(muzzle_velocity_mps + own_speed, 100.0)
    # 1회 반복 보정
    acc = np.zeros(3, dtype=float) if tgt_acc is None else tgt_acc
    grav_comp = np.array([0.0, 0.0, -0.5 * G_MPS2 * tof * tof], dtype=float)  # NED에서 위쪽은 -D
    aim = tgt_pos + tgt_vel * tof + 0.5 * acc * (tof * tof) + grav_comp
    rng2 = float(np.linalg.norm(aim - own_pos))
    tof = rng2 / max(muzzle_velocity_mps + own_speed, 100.0)
    grav_comp = np.array([0.0, 0.0, -0.5 * G_MPS2 * tof * tof], dtype=float)
    aim = tgt_pos + tgt_vel * tof + 0.5 * acc * (tof * tof) + grav_comp
    return aim, tof


@dataclass(frozen=True)
class GunWezConfig:
    """DARPA ADT / 장세아(2012) M61A1 기총 WEZ 설정."""

    preset: str = "darpa_adt"          # "darpa_adt" | "jang_2012"
    r_min_m: float = 152.4             # 500 ft (jang_2012: 0.0)
    r_max_m: float = 914.4             # 3,000 ft (jang_2012: 610.0 m)
    cone_half_angle_deg: float = 2.0   # DARPA ADT: 2 deg, jang_2012: 5 deg
    kill_mode: str = "health_gauge"    # "health_gauge" | "continuous_dwell"
    max_damage_rate_per_s: float = 0.65  # health_gauge 모드: r_min 부근 초당 내구도 감소율
    continuous_kill_s: float = 2.0     # continuous_dwell 모드: 연속 체류 격추 시간 [s]
    muzzle_velocity_mps: float = 1030.0
    rate_of_fire_rps: float = 100.0    # 6,000 rpm
    ammo_capacity: int = 511           # F-16 M61A1 탑재 탄수
    use_lead_compensation: bool = False  # True이면 리드 조준각으로 WEZ 판정

    @classmethod
    def darpa_adt(cls) -> GunWezConfig:
        """DARPA ADT 표준 기총 WEZ 프리셋 (R in [152.4, 914.4] m, 반각 2 deg, 연속 health gauge)."""
        return cls()

    @classmethod
    def jang_2012(cls) -> GunWezConfig:
        """장세아(2012) 원문 기총 WEZ 프리셋 (R < 610 m, 반각 5 deg, 연속 2.0 s 체류 시 격추)."""
        return cls(
            preset="jang_2012",
            r_min_m=0.0,
            r_max_m=610.0,
            cone_half_angle_deg=5.0,
            kill_mode="continuous_dwell",
            continuous_kill_s=2.0,
        )


@dataclass(frozen=True)
class GunStepResult:
    """한 스텝 기총 평가 결과."""

    in_wez: bool
    firing: bool
    damage: float
    range_m: float
    angle_deg: float
    ammo_remaining: float
    continuous_wez_s: float = 0.0


class GunWezModel:
    """기체 1대의 M61A1 기총 WEZ 및 탄약 상태기."""

    def __init__(self, config: GunWezConfig | None = None) -> None:
        self.cfg = config or GunWezConfig()
        self.ammo: float = float(self.cfg.ammo_capacity)
        self.continuous_wez_s: float = 0.0

    def reset(self) -> None:
        self.ammo = float(self.cfg.ammo_capacity)
        self.continuous_wez_s = 0.0

    def evaluate(
        self,
        own_pos: np.ndarray,
        own_vel: np.ndarray,
        own_nose: np.ndarray,
        tgt_pos: np.ndarray,
        tgt_vel: np.ndarray,
        fire_cmd: bool,
        dt: float,
        tgt_acc: np.ndarray | None = None,
    ) -> GunStepResult:
        """WEZ 체류 여부, 사격·탄약 차감, 손상/연속체류 격추를 계산한다."""
        rel = tgt_pos - own_pos
        rng = float(np.linalg.norm(rel))
        own_n_u = _safe_unit(own_nose, np.array([1.0, 0.0, 0.0]))

        if self.cfg.use_lead_compensation:
            aim, _ = compute_lead_aim_point(
                own_pos, own_vel, tgt_pos, tgt_vel, tgt_acc, self.cfg.muzzle_velocity_mps
            )
            aim_u = _safe_unit(aim - own_pos, own_n_u)
            ang_deg = _angle_between(own_n_u, aim_u) * RAD2DEG
        else:
            los_u = _safe_unit(rel, own_n_u)
            ang_deg = _angle_between(own_n_u, los_u) * RAD2DEG

        in_range = self.cfg.r_min_m <= rng <= self.cfg.r_max_m
        in_cone = ang_deg <= self.cfg.cone_half_angle_deg
        in_wez = in_range and in_cone

        firing = bool(fire_cmd) and (self.ammo > 0.0)
        if firing:
            self.ammo = max(0.0, self.ammo - self.cfg.rate_of_fire_rps * dt)

        if in_wez and firing:
            self.continuous_wez_s += dt
            if self.cfg.kill_mode == "continuous_dwell":
                damage = 1.0 if self.continuous_wez_s >= self.cfg.continuous_kill_s - 1e-9 else 0.0
            else:
                span = max(self.cfg.r_max_m - self.cfg.r_min_m, 1.0)
                dist_factor = (self.cfg.r_max_m - rng) / span
                rate = self.cfg.max_damage_rate_per_s * (0.25 + 0.75 * dist_factor)
                damage = rate * dt
        else:
            self.continuous_wez_s = 0.0
            damage = 0.0

        return GunStepResult(
            in_wez=in_wez,
            firing=firing,
            damage=damage,
            range_m=rng,
            angle_deg=ang_deg,
            ammo_remaining=self.ammo,
            continuous_wez_s=self.continuous_wez_s,
        )

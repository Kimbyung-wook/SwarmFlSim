"""6-DoF 전투기 강체 동역학 모델 (17상태 쿼터니언, F-16 · F/A-18 · F-15 3기종).

근거 문서: `ref/dof6_fighters/DATA_SPEC.md` (계약 `0.32.0` `DYNAMICS_KIND_DOF6_FIGHTER` 대비).
- 1차 공개 원전 (Distribution A / Open-Source):
  - F-16C (`f16`, Tier A): NASA TP-1538 (Nguyen et al. 1979), Stevens & Lewis, `jsbsim_f16.xml`.
  - F/A-18C (`fa18`, Tier A-): NASA TM-110216 (HARV), NASA TM-107601, Chakraborty et al. (2011 JGCD).
  - F-15C (`f15`, Tier B): `jsbsim_f15.xml`, NASA TM-104252 (HIDEC), 쌍발 F100-PW-220 제원.

상태벡터 x (17, SI / NED):
    [pN, pE, pD, u, v, w, q0, q1, q2, q3, p, q, r, Ta, de, da, dr]
    - pN, pE, pD: NED 위치 [m] (고도 alt = -pD)
    - u, v, w: 기체축(body) 속도 [m/s]
    - q0, q1, q2, q3: Body -> NED 단위 쿼터니언 (짐벌락 0, 매 스텝 정규화)
    - p, q, r: 기체축 각속도 [rad/s]
    - Ta: 실제 엔진 추력 [N] (1차 지연 + 변화율 제한)
    - de, da, dr: 실제 엘리베이터/에일러론/러더 변위 [rad] (포화 + 1차 지연 + 속도 제한)

제어입력 u (4):
    [de_cmd (rad), da_cmd (rad), dr_cmd (rad), throttle (0..1)]
    부호 규약:
    - +de (후연 하강) -> 기수 하강 피치모멘트 (Cm_de < 0)
    - +da -> 우측 롤모멘트 (Cl_da > 0, +p)
    - +dr -> 좌측 요모멘트 (Cn_dr < 0, -r)

C++20 `dynamics/src/dof6_fighter.cpp` 1:1 포팅 호환 설계.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import numpy as np

from .dof5_f16 import G_MPS2, RHO_0, isa_atmosphere, norm_quat, quat_mul, wrap_pi

DEG2RAD = math.pi / 180.0
RAD2DEG = 180.0 / math.pi

# 17-상태 인덱스
PN = 0
PE = 1
PD = 2
U_B = 3
V_B = 4
W_B = 5
Q0 = 6
Q1 = 7
Q2 = 8
Q3 = 9
P_B = 10
Q_B = 11
R_B = 12
TA = 13
DE = 14
DA = 15
DR = 16
STATE_SIZE_6DOF = 17

# 4-입력 인덱스
IN_DE = 0
IN_DA = 1
IN_DR = 2
IN_THR = 3
INPUT_SIZE_6DOF = 4


def body_euler_to_quat(psi: float, theta: float, phi: float) -> np.ndarray:
    """ZYX 오일러각 (yaw=psi, pitch=theta, roll=phi) -> Body->NED 단위 쿼터니언 [q0, q1, q2, q3]."""
    cy, sy = math.cos(0.5 * psi), math.sin(0.5 * psi)
    cp, sp = math.cos(0.5 * theta), math.sin(0.5 * theta)
    cr, sr = math.cos(0.5 * phi), math.sin(0.5 * phi)
    return np.array([
        cr * cp * cy + sr * sp * sy,
        sr * cp * cy - cr * sp * sy,
        cr * sp * cy + sr * cp * sy,
        cr * cp * sy - sr * sp * cy,
    ], dtype=float)


def quat_to_dcm_n_from_b(q: np.ndarray) -> np.ndarray:
    """단위 쿼터니언 q_{n/b} -> 회전행렬 R_{n/b} (Body -> NED)."""
    w, x, y, z = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    return np.array([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
        [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
        [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)],
    ], dtype=float)


def quat_to_body_euler(q: np.ndarray) -> tuple[float, float, float]:
    """단위 쿼터니언 q_{n/b} -> 표시/외루프용 (psi, theta, phi) [rad]."""
    qn = norm_quat(q)
    R = quat_to_dcm_n_from_b(qn)
    theta = math.asin(max(-1.0, min(1.0, -float(R[2, 0]))))
    psi = math.atan2(float(R[1, 0]), float(R[0, 0]))
    phi = math.atan2(float(R[2, 1]), float(R[2, 2]))
    return psi, theta, phi


@dataclass(frozen=True)
class Fighter6DofParams:
    """6-DoF 전투기 기하·질량·관성·공력·추력·구동기 파라미터 (SI 단위, C++20 포팅 호환)."""

    preset: str
    data_tier: str

    # 기하 및 질량·관성 (SI)
    mass_kg: float
    wing_area_m2: float
    wing_span_m: float
    chord_m: float
    ixx: float
    iyy: float
    izz: float
    ixz: float
    x_cg_ref: float
    x_cg: float
    h_eng: float

    # 종축 공력 계수
    cl_0: float
    cl_alpha: float
    cl_max: float
    alpha_stall_rad: float
    cd_0: float
    k_induced: float
    cd_wave_peak: float
    cz_de: float
    cz_q: float
    cm_0: float
    cm_alpha: float   # 양수(+) = 정적 불안정(RSS, F-16), 음수(-) = 정적 안정(F/A-18, F-15)
    cm_de: float      # 음수(-) = +de 시 기수 하강
    cm_q: float

    # 횡·방향축 공력 계수
    cy_beta: float
    cy_dr: float
    cy_p: float
    cy_r: float
    cl_beta: float
    cl_da: float      # 양수(+) = +da 시 우측 롤
    cl_dr: float
    cl_p: float
    cl_r: float
    cn_beta: float
    cn_da: float
    cn_dr: float      # 음수(-) = +dr 시 좌측 요
    cn_p: float
    cn_r: float

    # 엔진 추력 (해면 기준 [N]) 및 지연
    t_idle_sl_n: float
    t_mil_sl_n: float
    t_max_sl_n: float
    tau_thrust_s: float
    thrust_rate_max_nps: float

    # 조종면 포화 [rad], 속도제한 [rad/s], 시정수 [s]
    de_min_rad: float
    de_max_rad: float
    de_rate_rad: float
    da_min_rad: float
    da_max_rad: float
    da_rate_rad: float
    dr_min_rad: float
    dr_max_rad: float
    dr_rate_rad: float
    tau_act_s: float

    # 비행영역 제한
    alpha_flcs_max_rad: float
    alpha_flcs_min_rad: float
    nz_min: float
    nz_max: float
    roll_rate_max_rps: float
    min_speed_mps: float
    hard_deck_m: float

    @classmethod
    def f16(cls) -> Fighter6DofParams:
        """F-16C (Tier A: NASA TP-1538 / Stevens & Lewis, 정적 불안정 RSS)."""
        return cls(
            preset="f16",
            data_tier="Tier A (NASA TP-1538 / Stevens & Lewis)",
            mass_kg=9298.6,
            wing_area_m2=27.871,
            wing_span_m=9.144,
            chord_m=3.4503,
            ixx=12874.8,
            iyy=75673.6,
            izz=85552.1,
            ixz=1331.4,
            x_cg_ref=0.35,
            x_cg=0.35,
            h_eng=216.93,
            cl_0=0.05,
            cl_alpha=4.35,
            cl_max=1.78,
            alpha_stall_rad=28.0 * DEG2RAD,
            cd_0=0.019,
            k_induced=0.145,
            cd_wave_peak=0.028,
            cz_de=-0.52,
            cz_q=-5.2,
            cm_0=0.015,
            cm_alpha=+0.08,   # Relaxed Static Stability (개루프 정적 불안정!)
            cm_de=-1.15,
            cm_q=-9.5,
            cy_beta=-0.98,
            cy_dr=0.18,
            cy_p=-0.05,
            cy_r=0.25,
            cl_beta=-0.095,
            cl_da=0.145,
            cl_dr=0.022,
            cl_p=-0.42,
            cl_r=0.14,
            cn_beta=0.18,
            cn_da=-0.025,
            cn_dr=-0.095,
            cn_p=-0.04,
            cn_r=-0.38,
            t_idle_sl_n=4450.0,
            t_mil_sl_n=57800.0,
            t_max_sl_n=118000.0,
            tau_thrust_s=0.45,
            thrust_rate_max_nps=55000.0,
            de_min_rad=-25.0 * DEG2RAD,
            de_max_rad=25.0 * DEG2RAD,
            de_rate_rad=60.0 * DEG2RAD,
            da_min_rad=-21.5 * DEG2RAD,
            da_max_rad=21.5 * DEG2RAD,
            da_rate_rad=80.0 * DEG2RAD,
            dr_min_rad=-30.0 * DEG2RAD,
            dr_max_rad=30.0 * DEG2RAD,
            dr_rate_rad=120.0 * DEG2RAD,
            tau_act_s=0.05,
            alpha_flcs_max_rad=25.0 * DEG2RAD,
            alpha_flcs_min_rad=-10.0 * DEG2RAD,
            nz_min=-3.0,
            nz_max=9.0,
            roll_rate_max_rps=240.0 * DEG2RAD,
            min_speed_mps=65.0,
            hard_deck_m=304.8,
        )

    @classmethod
    def fa18(cls) -> Fighter6DofParams:
        """F/A-18C HARV (Tier A-: NASA TM-110216 / TM-107601, High-AOA <= 55 deg, 쌍발 F404)."""
        return cls(
            preset="fa18",
            data_tier="Tier A- (NASA TM-110216 / TM-107601 HARV)",
            mass_kg=15059.3,
            wing_area_m2=37.161,
            wing_span_m=11.406,
            chord_m=3.5113,
            ixx=31183.8,
            iyy=205125.8,
            izz=230414.5,
            ixz=-4028.1,
            x_cg_ref=0.27,
            x_cg=0.27,
            h_eng=220.0,
            cl_0=0.06,
            cl_alpha=4.20,
            cl_max=2.25,
            alpha_stall_rad=42.0 * DEG2RAD,  # LEX 와류 고받음각 특성
            cd_0=0.023,
            k_induced=0.125,
            cd_wave_peak=0.032,
            cz_de=-0.62,
            cz_q=-6.0,
            cm_0=0.02,
            cm_alpha=-0.22,
            cm_de=-1.30,
            cm_q=-11.0,
            cy_beta=-1.05,
            cy_dr=0.24,
            cy_p=-0.06,
            cy_r=0.30,
            cl_beta=-0.11,
            cl_da=0.155,
            cl_dr=0.025,
            cl_p=-0.46,
            cl_r=0.16,
            cn_beta=0.21,
            cn_da=-0.02,
            cn_dr=-0.115,
            cn_p=-0.04,
            cn_r=-0.42,
            t_idle_sl_n=6800.0,
            t_mil_sl_n=97800.0,
            t_max_sl_n=142400.0,
            tau_thrust_s=0.40,
            thrust_rate_max_nps=70000.0,
            de_min_rad=-24.0 * DEG2RAD,
            de_max_rad=10.5 * DEG2RAD,
            de_rate_rad=40.0 * DEG2RAD,
            da_min_rad=-25.0 * DEG2RAD,
            da_max_rad=25.0 * DEG2RAD,
            da_rate_rad=100.0 * DEG2RAD,
            dr_min_rad=-30.0 * DEG2RAD,
            dr_max_rad=30.0 * DEG2RAD,
            dr_rate_rad=61.0 * DEG2RAD,
            tau_act_s=0.05,
            alpha_flcs_max_rad=40.0 * DEG2RAD,
            alpha_flcs_min_rad=-10.0 * DEG2RAD,
            nz_min=-3.0,
            nz_max=7.5,
            roll_rate_max_rps=220.0 * DEG2RAD,
            min_speed_mps=55.0,
            hard_deck_m=304.8,
        )

    @classmethod
    def f15(cls) -> Fighter6DofParams:
        """F-15C (Tier B: JSBSim f15.xml + NASA TM-104252 HIDEC, 쌍발 F100-PW-220 고상승/에너지)."""
        return cls(
            preset="f15",
            data_tier="Tier B (JSBSim f15.xml + NASA TM-104252)",
            mass_kg=16556.0,
            wing_area_m2=56.485,
            wing_span_m=13.055,
            chord_m=4.8616,
            ixx=38912.0,
            iyy=223845.5,
            izz=254758.2,
            ixz=705.0,
            x_cg_ref=0.28,
            x_cg=0.28,
            h_eng=320.0,
            cl_0=0.04,
            cl_alpha=4.05,
            cl_max=1.82,
            alpha_stall_rad=26.0 * DEG2RAD,
            cd_0=0.020,
            k_induced=0.140,
            cd_wave_peak=0.026,
            cz_de=-0.50,
            cz_q=-5.5,
            cm_0=0.015,
            cm_alpha=-0.35,
            cm_de=-1.10,
            cm_q=-10.5,
            cy_beta=-0.95,
            cy_dr=0.22,
            cy_p=-0.05,
            cy_r=0.28,
            cl_beta=-0.09,
            cl_da=0.135,
            cl_dr=0.020,
            cl_p=-0.44,
            cl_r=0.15,
            cn_beta=0.22,
            cn_da=-0.018,
            cn_dr=-0.105,
            cn_p=-0.035,
            cn_r=-0.40,
            t_idle_sl_n=8900.0,
            t_mil_sl_n=129800.0,
            t_max_sl_n=211400.0,
            tau_thrust_s=0.45,
            thrust_rate_max_nps=95000.0,
            de_min_rad=-29.0 * DEG2RAD,
            de_max_rad=15.0 * DEG2RAD,
            de_rate_rad=50.0 * DEG2RAD,
            da_min_rad=-20.0 * DEG2RAD,
            da_max_rad=20.0 * DEG2RAD,
            da_rate_rad=80.0 * DEG2RAD,
            dr_min_rad=-30.0 * DEG2RAD,
            dr_max_rad=30.0 * DEG2RAD,
            dr_rate_rad=90.0 * DEG2RAD,
            tau_act_s=0.05,
            alpha_flcs_max_rad=28.0 * DEG2RAD,
            alpha_flcs_min_rad=-10.0 * DEG2RAD,
            nz_min=-3.0,
            nz_max=9.0,
            roll_rate_max_rps=195.0 * DEG2RAD,
            min_speed_mps=65.0,
            hard_deck_m=304.8,
        )

    @classmethod
    def from_name(cls, name: str) -> Fighter6DofParams:
        k = name.strip().lower()
        if k in ("f16", "f16c", "f16_dof6", "f16_6dof"):
            return cls.f16()
        if k in ("fa18", "fa18c", "f18", "fa18_dof6", "fa18_6dof"):
            return cls.fa18()
        if k in ("f15", "f15c", "f15_dof6", "f15_6dof"):
            return cls.f15()
        # dynamics/data/airframes/<name>.json SSOT 폴백 로드
        try:
            return load_airframe_json(k)
        except FileNotFoundError as exc:
            raise ValueError(f"Unknown 6-DoF fighter preset: {name}") from exc


AIRFRAMES_DIR = Path(__file__).resolve().parents[3] / "simulator" / "dynamics" / "data" / "airframes"


def list_airframe_jsons(airframes_dir: Path | None = None) -> list[str]:
    """`dynamics/data/airframes/`에 등록된 표준 6-DoF 기체 ID 목록을 반환한다."""
    base = airframes_dir or AIRFRAMES_DIR
    if not base.exists():
        return []
    return sorted(p.stem for p in base.glob("*.json"))


def load_airframe_json(name: str, airframes_dir: Path | None = None) -> Fighter6DofParams:
    """`dynamics/data/airframes/<name>.json` SSOT에서 `Fighter6DofParams`를 로드한다."""
    base = airframes_dir or AIRFRAMES_DIR
    stem = name.strip().lower()
    if stem.endswith(".json"):
        stem = stem[:-5]
    candidates = [base / f"{stem}.json", base / f"{stem}_6dof.json"]
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        raise FileNotFoundError(f"Airframe JSON not found for '{name}' in {base}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    params_map = raw.get("fighter_6dof_params", raw)
    valid_keys = {f.name for f in fields(Fighter6DofParams)}
    filtered = {k: v for k, v in params_map.items() if k in valid_keys}
    return Fighter6DofParams(**filtered)


@dataclass(frozen=True)
class Fighter6DofObservables:
    pos_ned: np.ndarray
    vel_ned: np.ndarray
    nose_ned: np.ndarray
    alt_m: float
    va_mps: float
    mach: float
    qbar_pa: float
    alpha_rad: float
    beta_rad: float
    psi_rad: float
    theta_rad: float
    phi_rad: float
    gamma_rad: float
    nz: float
    thrust_n: float
    specific_energy_m: float


class Fighter6DofDynamics:
    """17상태 쿼터니언 6-DoF 전투기 동역학 (RK4 100 Hz, 트림, 수치 선형화)."""

    def __init__(self, params: Fighter6DofParams | None = None) -> None:
        self.p = params or Fighter6DofParams.f16()
        self._gamma_i = self.p.ixx * self.p.izz - self.p.ixz * self.p.ixz

    def thrust_available(self, alt_m: float, mach: float, throttle: float) -> float:
        """고도·마하 보정 추력 명령 [N] (idle -> mil -> max A/B)."""
        rho, _, _ = isa_atmosphere(alt_m)
        sigma = max(0.05, rho / RHO_0)
        alt_fac = sigma ** 0.72
        m_cl = max(0.0, min(2.2, mach))
        ram_fac = 1.0 + 0.16 * m_cl + 0.06 * (m_cl * m_cl)
        if m_cl > 1.3:
            ram_fac *= max(0.65, 1.0 - 0.18 * (m_cl - 1.3))

        t_idle = self.p.t_idle_sl_n * alt_fac * max(0.4, 1.0 - 0.25 * m_cl)
        t_mil = self.p.t_mil_sl_n * alt_fac * ram_fac
        t_max = self.p.t_max_sl_n * alt_fac * (ram_fac * (1.0 + 0.12 * m_cl))

        thr = max(0.0, min(1.0, float(throttle)))
        if thr <= 0.77:
            frac = thr / 0.77
            return t_idle + frac * (t_mil - t_idle)
        frac = (thr - 0.77) / 0.23
        return t_mil + frac * (t_max - t_mil)

    def aero_coefficients(
        self,
        alpha: float,
        beta: float,
        va: float,
        mach: float,
        p_rate: float,
        q_rate: float,
        r_rate: float,
        de: float,
        da: float,
        dr: float,
    ) -> tuple[float, float, float, float, float, float]:
        """비선형 6-DoF 공력 힘/모멘트 계수 (CX, CY, CZ, Cl, Cm, Cn) 계산."""
        p = self.p
        va_safe = max(25.0, va)
        q_hat = (p.chord_m / (2.0 * va_safe)) * q_rate
        p_hat = (p.wing_span_m / (2.0 * va_safe)) * p_rate
        r_hat = (p.wing_span_m / (2.0 * va_safe)) * r_rate

        # 마하 보정 (Prandtl-Glauert / 초음속 감소)
        m_cl = max(0.0, min(2.2, mach))
        if m_cl < 0.85:
            cl_m_scale = 1.0 / math.sqrt(max(0.28, 1.0 - m_cl * m_cl))
            cl_m_scale = min(1.18, cl_m_scale)
        elif m_cl < 1.15:
            cl_m_scale = 1.18 - 0.45 * (m_cl - 0.85)
        else:
            cl_m_scale = max(0.55, 1.045 / math.sqrt(max(0.5, m_cl * m_cl - 0.5)))

        # 천음속 파동항력
        cd_wave = p.cd_wave_peak * math.exp(-((m_cl - 1.05) / 0.16) ** 2)

        # 부착유동 양력 + 부드러운 실속/포스트스톨 블렌딩 (α ∈ [-90°, +90°] NaN 0)
        cl_att = p.cl_0 + (p.cl_alpha * cl_m_scale) * alpha
        cl_att = max(-p.cl_max * 0.8, min(p.cl_max, cl_att))
        cl_post = 1.15 * math.sin(2.0 * alpha)
        s_stall = 1.0 / (1.0 + math.exp(-12.0 * (abs(alpha) - p.alpha_stall_rad)))
        cl_tot = (1.0 - s_stall) * cl_att + s_stall * cl_post

        # 항력 (유도항력 + 박리항력 + 파동항력)
        cd_tot = p.cd_0 + cd_wave + p.k_induced * (cl_tot * cl_tot) + 1.15 * (math.sin(alpha) ** 2) * s_stall

        ca, sa = math.cos(alpha), math.sin(alpha)
        cx = -cd_tot * ca + cl_tot * sa
        cz = -cl_tot * ca - cd_tot * sa + p.cz_de * de + p.cz_q * q_hat

        # 고받음각 피치다운 복원 모멘트 보강 (딥스톨 방지)
        cm_post = -0.55 * s_stall * math.sin(alpha)
        cm = p.cm_0 + p.cm_alpha * alpha + cm_post + p.cm_de * de + p.cm_q * q_hat + cz * (p.x_cg_ref - p.x_cg)

        # 횡·방향축 (고받음각 시 에일러론/방향 안정성 점진 감쇠)
        hi_aoa_att = max(0.35, 1.0 - 0.55 * s_stall)
        cy = p.cy_beta * beta + p.cy_dr * dr + p.cy_p * p_hat + p.cy_r * r_hat
        cl_m = p.cl_beta * beta + (p.cl_da * hi_aoa_att) * da + p.cl_dr * dr + (p.cl_p * hi_aoa_att) * p_hat + p.cl_r * r_hat
        cn_m = (p.cn_beta * hi_aoa_att) * beta + p.cn_da * da + (p.cn_dr * hi_aoa_att) * dr + p.cn_p * p_hat + p.cn_r * r_hat
        return cx, cy, cz, cl_m, cm, cn_m

    def derivatives(self, x: np.ndarray, u_cmd: np.ndarray) -> np.ndarray:
        """17상태 미분 방정식 dx/dt = f(x, u_cmd)."""
        p = self.p
        alt = max(0.0, -float(x[PD]))
        u, v, w = float(x[U_B]), float(x[V_B]), float(x[W_B])
        q_quat = norm_quat(x[Q0 : Q3 + 1])
        pr, qr, rr = float(x[P_B]), float(x[Q_B]), float(x[R_B])
        ta = float(x[TA])
        de, da, dr = float(x[DE]), float(x[DA]), float(x[DR])

        va = math.sqrt(u * u + v * v + w * w)
        va_safe = max(1.0, va)
        alpha = math.atan2(w, u if abs(u) > 1e-3 else (1e-3 if u >= 0.0 else -1e-3))
        beta = math.asin(max(-1.0, min(1.0, v / va_safe)))

        rho, a_sound, _ = isa_atmosphere(alt)
        mach = va / max(a_sound, 1.0)
        qbar = 0.5 * rho * va * va

        cx, cy, cz, cl_m, cm, cn_m = self.aero_coefficients(
            alpha, beta, va, mach, pr, qr, rr, de, da, dr
        )

        # 기체축 힘 및 모멘트
        qbar_s = qbar * p.wing_area_m2
        fx = qbar_s * cx + ta
        fy = qbar_s * cy
        fz = qbar_s * cz

        L = qbar_s * p.wing_span_m * cl_m
        M = qbar_s * p.chord_m * cm
        N = qbar_s * p.wing_span_m * cn_m

        # 중력 (NED -> Body: R^T * [0, 0, g]^T)
        R_nb = quat_to_dcm_n_from_b(q_quat)
        g_body = R_nb[2, :] * G_MPS2

        # 1) 병진 가속도 (기체축)
        u_dot = fx / p.mass_kg + g_body[0] + rr * v - qr * w
        v_dot = fy / p.mass_kg + g_body[1] + pr * w - rr * u
        w_dot = fz / p.mass_kg + g_body[2] + qr * u - pr * v

        # 2) 위치 변화율 (NED)
        vel_ned = R_nb @ np.array([u, v, w], dtype=float)

        # 3) 쿼터니언 운동학: q_dot = 0.5 * q ⊗ [0, p, q, r]
        q_dot = 0.5 * quat_mul(q_quat, np.array([0.0, pr, qr, rr], dtype=float))

        # 4) 비대칭 관성 커플링(Ixz) + 엔진 자이로(H_eng) 오일러 방정식
        gam = self._gamma_i
        c1 = ((p.iyy - p.izz) * p.izz - p.ixz * p.ixz) / gam
        c2 = ((p.ixx - p.iyy + p.izz) * p.ixz) / gam
        c3 = p.izz / gam
        c4 = p.ixz / gam
        c5 = (p.izz - p.ixx) / p.iyy
        c6 = p.ixz / p.iyy
        c7 = 1.0 / p.iyy
        c8 = (p.ixx * (p.ixx - p.iyy) + p.ixz * p.ixz) / gam
        c9 = p.ixx / gam

        p_dot = (c1 * rr + c2 * pr) * qr + c3 * L + c4 * N - c4 * qr * p.h_eng
        q_dot_r = c5 * pr * rr - c6 * (pr * pr - rr * rr) + c7 * (M - rr * p.h_eng)
        r_dot = (c8 * pr - c2 * rr) * qr + c4 * L + c9 * N + c9 * qr * p.h_eng

        # 5) 추력 및 조종면 구동기 1차 지연 + 속도 제한
        t_cmd = self.thrust_available(alt, mach, float(u_cmd[IN_THR]))
        ta_dot = max(-p.thrust_rate_max_nps, min(p.thrust_rate_max_nps, (t_cmd - ta) / p.tau_thrust_s))

        de_c = max(p.de_min_rad, min(p.de_max_rad, float(u_cmd[IN_DE])))
        da_c = max(p.da_min_rad, min(p.da_max_rad, float(u_cmd[IN_DA])))
        dr_c = max(p.dr_min_rad, min(p.dr_max_rad, float(u_cmd[IN_DR])))

        de_dot = max(-p.de_rate_rad, min(p.de_rate_rad, (de_c - de) / p.tau_act_s))
        da_dot = max(-p.da_rate_rad, min(p.da_rate_rad, (da_c - da) / p.tau_act_s))
        dr_dot = max(-p.dr_rate_rad, min(p.dr_rate_rad, (dr_c - dr) / p.tau_act_s))

        dx = np.zeros(STATE_SIZE_6DOF, dtype=float)
        dx[PN : PD + 1] = vel_ned
        dx[U_B], dx[V_B], dx[W_B] = u_dot, v_dot, w_dot
        dx[Q0 : Q3 + 1] = q_dot
        dx[P_B], dx[Q_B], dx[R_B] = p_dot, q_dot_r, r_dot
        dx[TA] = ta_dot
        dx[DE], dx[DA], dx[DR] = de_dot, da_dot, dr_dot
        return dx

    def step_rk4(self, x: np.ndarray, u_cmd: np.ndarray, dt: float = 0.01) -> np.ndarray:
        """4차 Runge-Kutta (100 Hz, dt=0.01 s) 적분 + 쿼터니언 정규화 + 조종면 포화."""
        u_arr = np.asarray(u_cmd, dtype=float)
        k1 = self.derivatives(x, u_arr)
        k2 = self.derivatives(x + 0.5 * dt * k1, u_arr)
        k3 = self.derivatives(x + 0.5 * dt * k2, u_arr)
        k4 = self.derivatives(x + dt * k3, u_arr)
        xn = x + (dt / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
        xn[Q0 : Q3 + 1] = norm_quat(xn[Q0 : Q3 + 1])
        xn[DE] = max(self.p.de_min_rad, min(self.p.de_max_rad, float(xn[DE])))
        xn[DA] = max(self.p.da_min_rad, min(self.p.da_max_rad, float(xn[DA])))
        xn[DR] = max(self.p.dr_min_rad, min(self.p.dr_max_rad, float(xn[DR])))
        xn[TA] = max(0.0, float(xn[TA]))
        return xn

    def observables(self, x: np.ndarray) -> Fighter6DofObservables:
        """현재 17상태로부터 비행 관측량(NED 위치·속도, 마하, 받음각, 하중배수 등)을 산출한다."""
        alt = -float(x[PD])
        u, v, w = float(x[U_B]), float(x[V_B]), float(x[W_B])
        va = math.sqrt(u * u + v * v + w * w)
        va_safe = max(1.0, va)
        alpha = math.atan2(w, u if abs(u) > 1e-3 else 1e-3)
        beta = math.asin(max(-1.0, min(1.0, v / va_safe)))

        q_quat = norm_quat(x[Q0 : Q3 + 1])
        R_nb = quat_to_dcm_n_from_b(q_quat)
        vel_ned = R_nb @ np.array([u, v, w], dtype=float)
        nose_ned = R_nb[:, 0].copy()
        psi, theta, phi = quat_to_body_euler(q_quat)
        gamma = math.asin(max(-1.0, min(1.0, -float(vel_ned[2]) / va_safe)))

        rho, a_sound, _ = isa_atmosphere(max(0.0, alt))
        mach = va / max(a_sound, 1.0)
        qbar = 0.5 * rho * va * va
        _, _, cz, _, _, _ = self.aero_coefficients(
            alpha, beta, va, mach, float(x[P_B]), float(x[Q_B]), float(x[R_B]),
            float(x[DE]), float(x[DA]), float(x[DR]),
        )
        fz = qbar * self.p.wing_area_m2 * cz
        nz = -fz / (self.p.mass_kg * G_MPS2)
        es = alt + (va * va) / (2.0 * G_MPS2)

        return Fighter6DofObservables(
            pos_ned=x[PN : PD + 1].copy(),
            vel_ned=vel_ned,
            nose_ned=nose_ned,
            alt_m=alt,
            va_mps=va,
            mach=mach,
            qbar_pa=qbar,
            alpha_rad=alpha,
            beta_rad=beta,
            psi_rad=psi,
            theta_rad=theta,
            phi_rad=phi,
            gamma_rad=gamma,
            nz=nz,
            thrust_n=float(x[TA]),
            specific_energy_m=es,
        )

    def make_state(
        self,
        pn: float,
        pe: float,
        alt_m: float,
        va_mps: float,
        psi_rad: float = 0.0,
        gamma_rad: float = 0.0,
        phi_rad: float = 0.0,
        alpha_rad: float = 0.04,
        de_rad: float = 0.0,
        throttle: float = 0.5,
    ) -> np.ndarray:
        """초기 17상태 벡터 생성."""
        theta = gamma_rad + alpha_rad
        x = np.zeros(STATE_SIZE_6DOF, dtype=float)
        x[PN], x[PE], x[PD] = pn, pe, -alt_m
        x[U_B] = va_mps * math.cos(alpha_rad)
        x[V_B] = 0.0
        x[W_B] = va_mps * math.sin(alpha_rad)
        x[Q0 : Q3 + 1] = norm_quat(body_euler_to_quat(psi_rad, theta, phi_rad))
        _, a_sound, _ = isa_atmosphere(max(0.0, alt_m))
        x[TA] = self.thrust_available(alt_m, va_mps / max(a_sound, 1.0), throttle)
        x[DE] = de_rad
        return x

    def compute_trim(
        self,
        alt_m: float = 3000.0,
        va_mps: float = 220.0,
        psi_rad: float = 0.0,
        gamma_rad: float = 0.0,
    ) -> tuple[np.ndarray, np.ndarray, float]:
        """직진 수평(또는 등각 상승) 트림 해 (x_trim, u_trim, residual_norm) 수치 탐색."""
        _, a_sound, _ = isa_atmosphere(max(0.0, alt_m))
        mach = va_mps / max(a_sound, 1.0)

        # 미지수 z = [alpha, de, throttle]
        z = np.array([0.05, -0.02, 0.45], dtype=float)

        def _build(zv: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            a, de, thr = float(zv[0]), float(zv[1]), float(zv[2])
            x_t = self.make_state(0.0, 0.0, alt_m, va_mps, psi_rad, gamma_rad, 0.0, a, de, thr)
            u_t = np.array([de, 0.0, 0.0, thr], dtype=float)
            return x_t, u_t

        def _res(zv: np.ndarray) -> np.ndarray:
            x_t, u_t = _build(zv)
            dx = self.derivatives(x_t, u_t)
            return np.array([dx[U_B], dx[W_B], dx[Q_B]], dtype=float)

        for _ in range(30):
            r0 = _res(z)
            if float(np.linalg.norm(r0)) < 1e-10:
                break
            J = np.zeros((3, 3), dtype=float)
            for j in range(3):
                eps = 1e-6
                zp = z.copy()
                zp[j] += eps
                zm = z.copy()
                zm[j] -= eps
                J[:, j] = (_res(zp) - _res(zm)) / (2.0 * eps)
            try:
                dz = np.linalg.solve(J, -r0)
            except np.linalg.LinAlgError:
                break
            z = z + 0.8 * dz
            z[0] = max(-0.25, min(0.50, z[0]))
            z[1] = max(self.p.de_min_rad, min(self.p.de_max_rad, z[1]))
            z[2] = max(0.01, min(0.99, z[2]))

        x_trim, u_trim = _build(z)
        dx_trim = self.derivatives(x_trim, u_trim)
        # 위치 미분(PN_dot, PE_dot) 제외한 동역학 잔차
        dyn_res = float(np.linalg.norm(dx_trim[U_B:]))
        return x_trim, u_trim, dyn_res

    def linearize_longitudinal(
        self, x_trim: np.ndarray, u_trim: np.ndarray, eps: float = 1e-5
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """트림점 기준 종축 4상태 [u, w, q, theta] 수치 선형화 (A_lon, B_lon, eigvals)."""
        psi0, theta0, phi0 = quat_to_body_euler(x_trim[Q0 : Q3 + 1])

        def _f_lon(s4: np.ndarray, de_val: float, thr_val: float) -> np.ndarray:
            x = x_trim.copy()
            x[U_B], x[W_B], x[Q_B] = float(s4[0]), float(s4[1]), float(s4[2])
            x[Q0 : Q3 + 1] = norm_quat(body_euler_to_quat(psi0, float(s4[3]), phi0))
            x[DE] = de_val
            u = u_trim.copy()
            u[IN_DE] = de_val
            u[IN_THR] = thr_val
            dx = self.derivatives(x, u)
            return np.array([dx[U_B], dx[W_B], dx[Q_B], float(s4[2])], dtype=float)

        s0 = np.array([float(x_trim[U_B]), float(x_trim[W_B]), float(x_trim[Q_B]), theta0], dtype=float)
        de0, thr0 = float(u_trim[IN_DE]), float(u_trim[IN_THR])

        A = np.zeros((4, 4), dtype=float)
        for j in range(4):
            sp, sm = s0.copy(), s0.copy()
            sp[j] += eps
            sm[j] -= eps
            A[:, j] = (_f_lon(sp, de0, thr0) - _f_lon(sm, de0, thr0)) / (2.0 * eps)

        B = np.zeros((4, 2), dtype=float)
        B[:, 0] = (_f_lon(s0, de0 + eps, thr0) - _f_lon(s0, de0 - eps, thr0)) / (2.0 * eps)
        B[:, 1] = (_f_lon(s0, de0, thr0 + eps) - _f_lon(s0, de0, thr0 - eps)) / (2.0 * eps)
        eigvals = np.linalg.eigvals(A)
        return A, B, eigvals

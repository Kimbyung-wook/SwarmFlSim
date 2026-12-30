"""F-16 5-DoF 동역학 파라미터 정의 및 프리셋 로더.

비날조 원칙(docs/67_dof5_f16_design.md §2.6):
- 기본 프리셋 ``nasa_tp1538_approx`` 는 공개 원전(NASA TP-1538, Stevens & Lewis)에
  근거한 기준 제원·아음속~천음속 근사 공력/추력 테이블을 사용한다.
- 추후 장세아(2012) 박사학위논문 원문 PDF 확보 시 ``SLOT-01``~``SLOT-06`` 수치를
  코드 수정 없이 JSON 파일(``F16Params.from_json``) 또는 ``with_overrides`` 로 대입한다.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

DEG2RAD = math.pi / 180.0


@dataclass(frozen=True)
class F16Params:
    """5-DoF F-16 파라미터 집합 (SI 단위).

    SLOT 매핑은 docs/67_dof5_f16_design.md §2.6을 따른다.
    """

    preset: str = "nasa_tp1538_approx"

    # SLOT-02: 기체 질량·기하 상수 (NASA TP-1538 / Stevens & Lewis 공개 기준)
    mass_kg: float = 9298.6       # 20,500 lb
    wing_area_m2: float = 27.87   # 300 ft^2
    wing_span_m: float = 9.144    # 30 ft
    chord_m: float = 3.450        # 11.32 ft

    # SLOT-03: 간략화 공력계수 (Mach 격자별 선형 보간; 공개 아음속~천음속 근사)
    aero_mach_grid: tuple[float, ...] = (0.0, 0.6, 0.85, 1.0, 1.2, 1.6, 2.0)
    cl_0_table: tuple[float, ...] = (0.05, 0.05, 0.05, 0.04, 0.03, 0.02, 0.015)
    cl_alpha_table: tuple[float, ...] = (4.15, 4.35, 4.70, 4.80, 4.10, 3.10, 2.40)  # [1/rad]
    cl_max_table: tuple[float, ...] = (1.60, 1.60, 1.50, 1.40, 1.25, 1.05, 0.90)
    cd_0_table: tuple[float, ...] = (0.018, 0.019, 0.024, 0.046, 0.044, 0.038, 0.034)
    k_induced_table: tuple[float, ...] = (0.145, 0.145, 0.155, 0.185, 0.210, 0.250, 0.290)
    cl_min_drag: float = 0.05

    # SLOT-04: F-16 터보팬 추력 테이블 (Stevens & Lewis P_a in [0, 100] 구조, SI [N])
    # 행: alt_grid [m], 열: mach_grid
    thrust_alt_grid_m: tuple[float, ...] = (0.0, 3048.0, 6096.0, 9144.0, 12192.0, 15240.0)
    thrust_mach_grid: tuple[float, ...] = (0.0, 0.4, 0.8, 1.2, 1.6, 2.0)
    thrust_idle_n: tuple[tuple[float, ...], ...] = (
        (4450.0, 3100.0, 2200.0, 1800.0, 1500.0, 1200.0),
        (3300.0, 2400.0, 1800.0, 1450.0, 1200.0, 1000.0),
        (2400.0, 1800.0, 1350.0, 1100.0, 900.0, 750.0),
        (1700.0, 1300.0, 1000.0, 800.0, 650.0, 550.0),
        (1150.0, 900.0, 700.0, 580.0, 480.0, 400.0),
        (750.0, 600.0, 480.0, 400.0, 340.0, 280.0),
    )
    thrust_mil_n: tuple[tuple[float, ...], ...] = (
        (57800.0, 56000.0, 61000.0, 64000.0, 55000.0, 45000.0),
        (45000.0, 44500.0, 49500.0, 54000.0, 48000.0, 40000.0),
        (34000.0, 34500.0, 39500.0, 44500.0, 41000.0, 35000.0),
        (24500.0, 25500.0, 30000.0, 35500.0, 34000.0, 29500.0),
        (16500.0, 17500.0, 21500.0, 26500.0, 26500.0, 23500.0),
        (10500.0, 11500.0, 14500.0, 18500.0, 19500.0, 17500.0),
    )
    thrust_max_n: tuple[tuple[float, ...], ...] = (
        (106000.0, 109000.0, 122000.0, 135000.0, 128000.0, 112000.0),
        (84000.0, 87000.0, 99000.0, 114000.0, 112000.0, 100000.0),
        (64000.0, 67000.0, 78000.0, 93000.0, 95000.0, 86000.0),
        (47000.0, 50000.0, 59500.0, 74000.0, 78000.0, 72000.0),
        (32000.0, 34500.0, 42500.0, 55000.0, 60000.0, 56000.0),
        (20500.0, 22500.0, 28500.0, 38500.0, 43500.0, 41500.0),
    )
    mil_throttle_split: float = 0.77  # throttle <= 0.77 -> P_c in [0, 50], > 0.77 -> [50, 100]
    max_throttle: float = 1.0         # nasa_tp1538_approx: 1.0, jang_2012: 1.5 (MIL 0..1, A/B 1..1.5)
    tau_power_s: float = 0.45         # 엔진 출력 1차 지연 시정수 [s]

    # SLOT-05: 비행성(Flying Quality) 동역학 (1차 tau_alpha 또는 2차 omega_n_alpha, zeta_alpha)
    alpha_dynamics_order: int = 1     # 1: 1차 지연, 2: 2차 감쇠 (jang_2012: wn=4.0, zeta=1.0)
    tau_alpha_s: float = 0.18
    omega_n_alpha: float = 4.0        # [rad/s] (2차 모델)
    zeta_alpha: float = 1.0           # [-] (2차 모델, 임계감쇠)
    tau_roll_s: float = 0.12

    # SLOT-06: 비행영역 및 구동기 포화/변화율 제한
    alpha_min_rad: float = -10.0 * DEG2RAD
    alpha_max_rad: float = 25.0 * DEG2RAD
    alpha_rate_max_rps: float = 60.0 * DEG2RAD
    nz_min: float = -3.0
    nz_max: float = 9.0
    roll_rate_max_rps: float = 240.0 * DEG2RAD
    min_speed_mps: float = 70.0
    max_speed_mps: float = 720.0
    max_mach: float = 2.0
    max_qbar_pa: float = 78000.0
    max_alt_m: float = 15240.0
    hard_deck_m: float = 304.8  # 1,000 ft

    # 추적 메타데이터
    notes: str = field(
        default="Public NASA TP-1538 / Stevens & Lewis baseline approximation; replace SLOT-01..06 from Jang(2012) PDF when available."
    )

    @classmethod
    def nasa_tp1538_approx(cls) -> F16Params:
        """NASA TP-1538 / Stevens & Lewis 공개 기준 근사 프리셋."""
        return cls()

    @classmethod
    def jang_2012(cls) -> F16Params:
        """장세아(2012) 박사학위논문 원문 확정 5-DoF F-16 프리셋 (docs/67_dof5_f16_design.md)."""
        return cls(
            preset="jang_2012",
            mass_kg=8272.6,
            wing_area_m2=27.87,
            cl_0_table=(0.04, 0.04, 0.04, 0.03, 0.025, 0.02, 0.015),
            cl_alpha_table=(4.0, 4.0, 4.0, 4.0, 3.6, 2.9, 2.3),
            cl_max_table=(1.92, 1.92, 1.80, 1.65, 1.45, 1.20, 1.00),
            cd_0_table=(0.025, 0.025, 0.032, 0.070, 0.070, 0.068, 0.065),
            k_induced_table=(0.145, 0.145, 0.155, 0.185, 0.210, 0.245, 0.280),
            mil_throttle_split=1.0,
            max_throttle=1.5,
            tau_power_s=0.20,
            alpha_dynamics_order=2,
            omega_n_alpha=4.0,
            zeta_alpha=1.0,
            tau_roll_s=0.10,
            alpha_min_rad=-10.0 * DEG2RAD,
            alpha_max_rad=20.0 * DEG2RAD,
            nz_min=-3.0,
            nz_max=9.0,
            roll_rate_max_rps=200.0 * DEG2RAD,
            min_speed_mps=50.0,
            max_speed_mps=720.0,
            max_alt_m=20000.0,
            notes="Jang Se-Ah (2012) PhD dissertation confirmed 5-DoF F-16 preset.",
        )

    @staticmethod
    def _scale_table(
        table: tuple[tuple[float, ...], ...], scale: float
    ) -> tuple[tuple[float, ...], ...]:
        return tuple(tuple(round(v * scale, 1) for v in row) for row in table)

    @classmethod
    def fa18_radius(cls) -> F16Params:
        """F/A-18C Radius / High-AOA (1-Circle) 다기종 프리셋 (C++ dof5_f16 'fa18' 정합)."""
        base = cls.jang_2012()
        return replace(
            base,
            preset="fa18_radius",
            mass_kg=14800.0,
            wing_area_m2=37.16,
            cl_max_table=(2.35, 2.35, 2.15, 1.90, 1.60, 1.30, 1.05),
            cd_0_table=(0.025, 0.025, 0.033, 0.072, 0.072, 0.068, 0.065),
            k_induced_table=(0.115, 0.115, 0.125, 0.155, 0.180, 0.215, 0.250),
            thrust_idle_n=cls._scale_table(base.thrust_idle_n, 1.50),
            thrust_mil_n=cls._scale_table(base.thrust_mil_n, 1.75),
            thrust_max_n=cls._scale_table(base.thrust_max_n, 1.58),
            alpha_max_rad=32.0 * DEG2RAD,
            nz_max=7.5,
            roll_rate_max_rps=220.0 * DEG2RAD,
            notes="F/A-18C Radius / High-AOA (1-Circle) preset aligned with C++ dof5_f16 'fa18'.",
        )

    @classmethod
    def f15_energy(cls) -> F16Params:
        """F-15C Energy / Vertical 다기종 프리셋 (C++ dof5_f16 'f15' 정합)."""
        base = cls.jang_2012()
        return replace(
            base,
            preset="f15_energy",
            mass_kg=16500.0,
            wing_area_m2=56.50,
            cl_max_table=(1.95, 1.95, 1.82, 1.68, 1.48, 1.25, 1.05),
            cd_0_table=(0.024, 0.024, 0.030, 0.064, 0.062, 0.058, 0.055),
            thrust_idle_n=cls._scale_table(base.thrust_idle_n, 1.95),
            thrust_mil_n=cls._scale_table(base.thrust_mil_n, 2.25),
            thrust_max_n=cls._scale_table(base.thrust_max_n, 2.00),
            alpha_max_rad=22.0 * DEG2RAD,
            nz_max=9.0,
            roll_rate_max_rps=185.0 * DEG2RAD,
            notes="F-15C Energy / Vertical preset aligned with C++ dof5_f16 'f15'.",
        )

    @classmethod
    def red_degraded(cls) -> F16Params:
        """열세 적기 프리셋 (C++ dof5_f16 'red_degraded' 정합)."""
        base = cls.jang_2012()
        return replace(
            base,
            preset="red_degraded",
            mass_kg=11500.0,
            wing_area_m2=27.87,
            cl_max_table=(1.65, 1.65, 1.55, 1.42, 1.25, 1.05, 0.90),
            thrust_idle_n=cls._scale_table(base.thrust_idle_n, 0.88),
            thrust_mil_n=cls._scale_table(base.thrust_mil_n, 0.90),
            thrust_max_n=cls._scale_table(base.thrust_max_n, 0.87),
            alpha_max_rad=18.0 * DEG2RAD,
            nz_max=7.0,
            roll_rate_max_rps=150.0 * DEG2RAD,
            notes="Degraded red airframe preset aligned with C++ dof5_f16 'red_degraded'.",
        )

    def with_overrides(self, **kwargs: Any) -> F16Params:
        """일부 슬롯 값만 교체한 새 ``F16Params`` 인스턴스를 반환한다."""
        return replace(self, **kwargs)

    def to_json(self, path: str | Path) -> None:
        """파라미터를 JSON 파일로 저장한다."""
        Path(path).write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def from_json(cls, path: str | Path) -> F16Params:
        """JSON 파일에서 파라미터를 로드해 ``F16Params`` 를 생성한다."""
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        for key in ("aero_mach_grid", "cl_0_table", "cl_alpha_table", "cl_max_table",
                    "cd_0_table", "k_induced_table", "thrust_alt_grid_m", "thrust_mach_grid"):
            if key in raw and isinstance(raw[key], list):
                raw[key] = tuple(float(v) for v in raw[key])
        for key in ("thrust_idle_n", "thrust_mil_n", "thrust_max_n"):
            if key in raw and isinstance(raw[key], list):
                raw[key] = tuple(tuple(float(v) for v in row) for row in raw[key])
        return cls(**raw)

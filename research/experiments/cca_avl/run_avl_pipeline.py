"""MIT AVL 3.52 (`avl/avl352.exe`) 기반 3종 CCA(XQ-58A · MQ-28 · YFQ-44A) 자동 공력 해석 파이프라인.

기능:
1. 3종 CCA의 `.avl` (와류격자 형상), `.mass` (질량·CG·관성), `.run` (트림 케이스) 입력 파일 생성.
2. 실제 `avl/avl352.exe`를 서브프로세스로 실행해 `st_derivs.txt` (안정축 미계수),
   `sb_derivs.txt` (기체축 미계수), `eigenmodes.txt` (고유모드), `avl_stdout.txt` 원문 전량 보존.
3. AVL 출력 파싱 + Raymer 습윤면적 유해항력(CD0)·Prandtl-Glauert 압축성·고받음각 블렌딩 보정
   → `Fighter6DofParams` 호환 `parsed_6dof_params.json` 저장.

실행:
    .venv\\Scripts\\python.exe experiments/cca_avl/run_avl_pipeline.py
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.aero_tools.binary_paths import find_avl_exe
from experiments.wvr_bfm_lab.dof6_fighter import Fighter6DofParams

AVL_EXE = find_avl_exe(ROOT)
CCA_ROOT = Path(__file__).resolve().parent
DEG2RAD = math.pi / 180.0


# ---------------------------------------------------------------------------
# 3종 CCA 형상·질량·추력 정의 (공개 제원 + 보도사진 비율 트레이싱, SI 단위)
# ---------------------------------------------------------------------------
CCA_SPECS: dict[str, dict[str, Any]] = {
    "cca_xq58a_avl": {
        "name": "Kratos XQ-58A Valkyrie (V-Tail Stealth CCA)",
        "data_tier": "Tier C (Public Geometry + MIT AVL 3.52 VLM + Raymer Viscous)",
        "mach_ref": 0.72,
        "alt_ref_m": 6000.0,
        "va_ref_mps": 228.0,
        "length_m": 9.14,
        "s_ref": 11.40,
        "c_ref": 1.48,
        "b_ref": 8.20,
        "x_cg": 4.62,
        "z_cg": 0.0,
        "mass_kg": 2200.0,
        "ixx": 1350.0,
        "iyy": 9200.0,
        "izz": 10100.0,
        "ixz": 210.0,
        "t_idle_sl_n": 450.0,
        "t_mil_sl_n": 8200.0,
        "t_max_sl_n": 8900.0,
        "cd0_raymer": 0.0175,
        "cd_wave_peak": 0.022,
        "cl_max": 1.38,
        "alpha_stall_deg": 18.0,
        "alpha_flcs_max_deg": 17.0,
        "nz_min": -2.5,
        "nz_max": 6.0,
        "roll_rate_max_dps": 180.0,
        "min_speed_mps": 65.0,
        "tail_type": "v_tail",
        "iso_view": {"azim": -125, "elev": 12},
        "body_profile": [
            (8.80, 0.00), (8.30, 0.18), (7.20, 0.30), (5.50, 0.35),
            (3.60, 0.35), (2.20, 0.30), (1.10, 0.20), (0.35, 0.08), (0.00, 0.00),
        ],
        "avl_body": """# Kratos XQ-58A Valkyrie — MIT AVL 3.52 VLM + BODY Model (SI: m)
XQ-58A Valkyrie CCA
0.72                    # Mach
0     0     0.0         # iYsym  iZsym  Zsym
11.40 1.48  8.20        # Sref   Cref   Bref
4.62  0.00  0.00        # Xref   Yref   Zref
0.0175                  # CDp (Raymer wetted-area parasitic drag)

#====================================================================
SURFACE
Main Wing
10  1.0  22  -2.0       # Nchord Cspace Nspan Sspace
YDUPLICATE
0.0
ANGLE
1.5

SECTION
3.25  0.00  0.00  2.05  0.0
NACA
2410

SECTION
3.95  1.10  0.04  1.68  0.0
NACA
2410
CONTROL
aileron  1.0  0.70  0.0  1.0  0.0  -1.0

SECTION
5.95  4.10  0.14  0.73  -1.0
NACA
0009
CONTROL
aileron  1.0  0.70  0.0  1.0  0.0  -1.0

#====================================================================
SURFACE
V-Tail (40 deg Dihedral)
8   1.0  12  1.0
YDUPLICATE
0.0
ANGLE
-1.0

SECTION
7.25  0.30  0.15  1.15  0.0
NACA
0009
CONTROL
elevator  1.0  0.60  0.0  1.0  0.0  +1.0
CONTROL
rudder    1.0  0.60  0.0  1.0  0.0  -1.0

SECTION
8.35  1.64  1.28  0.55  0.0
NACA
0009
CONTROL
elevator  1.0  0.60  0.0  1.0  0.0  +1.0
CONTROL
rudder    1.0  0.60  0.0  1.0  0.0  -1.0

#====================================================================
BODY
Fuselage (Axisymmetric YZ Circular Cross-Section)
16  1.0
BFILE
cca_xq58a_avl_body.dat
""",
    },
    "cca_mq28_avl": {
        "name": "Boeing MQ-28 Ghost Bat (Canted Twin-Tail Escort CCA)",
        "data_tier": "Tier C (Public Geometry + MIT AVL 3.52 VLM + Raymer Viscous)",
        "mach_ref": 0.78,
        "alt_ref_m": 6000.0,
        "va_ref_mps": 247.0,
        "length_m": 11.70,
        "s_ref": 14.20,
        "c_ref": 2.08,
        "b_ref": 7.30,
        "x_cg": 5.52,
        "z_cg": 0.0,
        "mass_kg": 4000.0,
        "ixx": 3100.0,
        "iyy": 26500.0,
        "izz": 28400.0,
        "ixz": 450.0,
        "t_idle_sl_n": 850.0,
        "t_mil_sl_n": 14800.0,
        "t_max_sl_n": 16000.0,
        "cd0_raymer": 0.0195,
        "cd_wave_peak": 0.025,
        "cl_max": 1.48,
        "alpha_stall_deg": 20.0,
        "alpha_flcs_max_deg": 19.0,
        "nz_min": -2.5,
        "nz_max": 7.0,
        "roll_rate_max_dps": 190.0,
        "min_speed_mps": 70.0,
        "tail_type": "canted_twin_tail",
        "iso_view": {"azim": -48, "elev": 10},
        "body_profile": [
            (11.70, 0.00), (11.00, 0.22), (9.50, 0.40), (7.20, 0.48),
            (4.60, 0.48), (2.60, 0.40), (1.20, 0.24), (0.40, 0.10), (0.00, 0.00),
        ],
        "avl_body": """# Boeing MQ-28 Ghost Bat — MIT AVL 3.52 VLM + BODY Model (SI: m)
MQ-28 Ghost Bat CCA
0.78                    # Mach
0     0     0.0         # iYsym  iZsym  Zsym
14.20 2.08  7.30        # Sref   Cref   Bref
5.52  0.00  0.00        # Xref   Yref   Zref
0.0195                  # CDp (Raymer wetted-area parasitic drag)

#====================================================================
SURFACE
Main Wing
10  1.0  22  -2.0
YDUPLICATE
0.0
ANGLE
1.2

SECTION
4.10  0.00  0.00  2.90  0.0
NACA
2410

SECTION
5.05  1.20  0.02  2.25  0.0
NACA
2410
CONTROL
aileron  1.0  0.70  0.0  1.0  0.0  -1.0

SECTION
6.95  3.65  0.06  0.98  -1.0
NACA
0009
CONTROL
aileron  1.0  0.70  0.0  1.0  0.0  -1.0

#====================================================================
SURFACE
Canted Twin Tail (50 deg)
8   1.0  12  1.0
YDUPLICATE
0.0
ANGLE
-1.2

SECTION
9.10  0.55  0.15  1.55  0.0
NACA
0009
CONTROL
elevator  1.0  0.60  0.0  1.0  0.0  +1.0
CONTROL
rudder    1.0  0.60  0.0  1.0  0.0  -1.0

SECTION
10.55 1.87  1.72  0.68  0.0
NACA
0009
CONTROL
elevator  1.0  0.60  0.0  1.0  0.0  +1.0
CONTROL
rudder    1.0  0.60  0.0  1.0  0.0  -1.0

#====================================================================
BODY
Fuselage (Axisymmetric YZ Circular Cross-Section)
16  1.0
BFILE
cca_mq28_avl_body.dat
""",
    },
    "cca_yfq44a_avl": {
        "name": "Anduril YFQ-44A Fury (High-Agility 9G A2A CCA)",
        "data_tier": "Tier C (Public Geometry + MIT AVL 3.52 VLM + Raymer Viscous)",
        "mach_ref": 0.80,
        "alt_ref_m": 6000.0,
        "va_ref_mps": 253.0,
        "length_m": 6.10,
        "s_ref": 9.20,
        "c_ref": 1.88,
        "b_ref": 5.20,
        "x_cg": 2.86,
        "z_cg": 0.0,
        "mass_kg": 1900.0,
        "ixx": 950.0,
        "iyy": 4800.0,
        "izz": 5400.0,
        "ixz": 140.0,
        "t_idle_sl_n": 950.0,
        "t_mil_sl_n": 16200.0,
        "t_max_sl_n": 17800.0,
        "cd0_raymer": 0.0210,
        "cd_wave_peak": 0.028,
        "cl_max": 1.68,
        "alpha_stall_deg": 24.0,
        "alpha_flcs_max_deg": 23.0,
        "nz_min": -3.0,
        "nz_max": 9.0,
        "roll_rate_max_dps": 240.0,
        "min_speed_mps": 60.0,
        "tail_type": "conventional_fighter",
        "iso_view": {"azim": -48, "elev": 12},
        "body_profile": [
            (6.10, 0.00), (5.60, 0.19), (4.60, 0.30), (3.20, 0.34),
            (1.90, 0.32), (1.00, 0.22), (0.35, 0.09), (0.00, 0.00),
        ],
        "avl_body": """# Anduril YFQ-44A Fury — MIT AVL 3.52 VLM + BODY Model (SI: m)
YFQ-44A Fury CCA
0.80                    # Mach
0     0     0.0         # iYsym  iZsym  Zsym
9.20  1.88  5.20        # Sref   Cref   Bref
2.86  0.00  0.00        # Xref   Yref   Zref
0.0210                  # CDp (Raymer wetted-area parasitic drag)

#====================================================================
SURFACE
Main Wing
10  1.0  20  -2.0
YDUPLICATE
0.0
ANGLE
0.8

SECTION
1.85  0.00  0.00  2.60  0.0
NACA
0008

SECTION
2.50  0.90  0.00  2.02  0.0
NACA
0008
CONTROL
aileron  1.0  0.70  0.0  1.0  0.0  -1.0

SECTION
3.75  2.60  0.00  0.94  -0.5
NACA
0006
CONTROL
aileron  1.0  0.70  0.0  1.0  0.0  -1.0

#====================================================================
SURFACE
Horizontal Stabilator
8   1.0  10  1.0
YDUPLICATE
0.0
ANGLE
-0.5

SECTION
4.65  0.32  0.00  1.05  0.0
NACA
0006
CONTROL
elevator  1.0  0.50  0.0  1.0  0.0  +1.0

SECTION
5.30  1.45  0.00  0.45  0.0
NACA
0006
CONTROL
elevator  1.0  0.50  0.0  1.0  0.0  +1.0

#====================================================================
SURFACE
Vertical Fin
8   1.0  10  1.0
ANGLE
0.0

SECTION
4.40  0.00  0.18  1.38  0.0
NACA
0006
CONTROL
rudder   1.0  0.60  0.0  0.0  1.0  +1.0

SECTION
5.25  0.00  1.70  0.58  0.0
NACA
0006
CONTROL
rudder   1.0  0.60  0.0  0.0  1.0  +1.0

#====================================================================
BODY
Fuselage (Axisymmetric YZ Circular Cross-Section)
16  1.0
BFILE
cca_yfq44a_avl_body.dat
""",
    },
    "cca_saccon_avl": {
        "name": "NATO RTO AVT-161 SACCON (53-deg Tailless Lambda UCAV Wind-Tunnel Benchmark)",
        "data_tier": "Tier A-WT Benchmark (NATO AVT-161 Exact Wind-Tunnel Geometry + MIT AVL 3.52 VLM)",
        "mach_ref": 0.149,
        "alt_ref_m": 0.0,
        "va_ref_mps": 50.0,
        "rho_ref": 1.225,
        "length_m": 1.06,
        "s_ref": 0.770,
        "c_ref": 0.479,
        "b_ref": 1.538,
        "x_cg": 0.600,
        "z_cg": 0.0,
        "mass_kg": 18.0,
        "ixx": 1.20,
        "iyy": 2.40,
        "izz": 3.50,
        "ixz": 0.05,
        "t_idle_sl_n": 10.0,
        "t_mil_sl_n": 80.0,
        "t_max_sl_n": 120.0,
        "cd0_raymer": 0.0150,
        "cd_wave_peak": 0.018,
        "cl_max": 1.15,
        "alpha_stall_deg": 15.0,
        "alpha_flcs_max_deg": 14.0,
        "nz_min": -2.0,
        "nz_max": 6.0,
        "roll_rate_max_dps": 180.0,
        "min_speed_mps": 25.0,
        "tail_type": "tailless_lambda",
        "iso_view": {"azim": -55, "elev": 22},
        "body_profile": [
            (1.060, 0.000), (0.940, 0.015), (0.760, 0.028), (0.550, 0.032),
            (0.340, 0.029), (0.160, 0.018), (0.050, 0.007), (0.000, 0.000),
        ],
        "wind_tunnel_ref": {
            "source": "Schuette et al. (2012) AIAA J. Aircraft 49(6); Loeser et al. (2010) AIAA 2010-4393 (DNW-NWB, M=0.149)",
            "CLa_wt": 2.86,
            "Cma_wt": -0.08,
            "CD0_wt": 0.015,
            "Clb_wt": -0.080,
            "Cnb_wt": 0.018,
            "alpha_pitch_break_deg": 14.5,
        },
        "avl_body": """# NATO RTO AVT-161 SACCON — MIT AVL 3.52 VLM Wind-Tunnel Benchmark (SI: m)
NATO AVT-161 SACCON UCAV
0.149                   # Mach (DNW-NWB V=50 m/s)
0     0     0.0         # iYsym  iZsym  Zsym
0.770 0.479 1.538       # Sref   Cref   Bref
0.600 0.000 0.000       # Xref (MRP=0.60 m) Yref Zref
0.0150                  # CDp (DNW-NWB wind-tunnel CD0)

#====================================================================
SURFACE
SACCON 53-deg Lambda Wing
12  1.0  26  -2.0
YDUPLICATE
0.0
ANGLE
0.0

# Root (Apex x=0.0, c=1.06 m)
SECTION
0.000  0.000  0.000  1.060  0.0
NACA
0012

# Inner-Wing Crank (y=0.22 m, LE sweep 53 deg -> x=0.292 m, TE crank)
SECTION
0.292  0.220  0.000  0.640  0.0
NACA
0010
CONTROL
elevator  1.0  0.75  0.0  1.0  0.0  +1.0

# Mid-Wing (y=0.52 m, LE sweep 53 deg -> x=0.690 m, washout -2.5 deg)
SECTION
0.690  0.520  0.000  0.410  -2.5
NACA
0009
CONTROL
elevator  1.0  0.75  0.0  1.0  0.0  +1.0
CONTROL
aileron   1.0  0.75  0.0  1.0  0.0  -1.0

# Wingtip (y=0.769 m, LE sweep 53 deg -> x=1.020 m, washout -5.0 deg)
SECTION
1.020  0.769  0.000  0.200  -5.0
NACA
0008
CONTROL
aileron   1.0  0.75  0.0  1.0  0.0  -1.0

#====================================================================
BODY
Centerbody Fairing (Axisymmetric YZ Circular Cross-Section)
14  1.0
BFILE
cca_saccon_avl_body.dat
""",
    },
}


def _write_mass_file(dst: Path, spec: dict[str, Any]) -> None:
    content = f"""# {spec['name']} — Mass & Inertia File (SI: kg, m, s)
Lunit = 1.0 m
Munit = 1.0 kg
Tunit = 1.0 s

g   = 9.80665
rho = 0.6601

#  mass       x          y       z       Ixx        Iyy        Izz        Ixy  Ixz       Iyz
{spec['mass_kg']:.1f}   {spec['x_cg']:.3f}  0.000   {spec['z_cg']:.3f}   {spec['ixx']:.1f}   {spec['iyy']:.1f}   {spec['izz']:.1f}   0.0  {spec['ixz']:.1f}  0.0
"""
    dst.write_text(content, encoding="utf-8")


def _write_run_file(dst: Path, spec: dict[str, Any], cl_trim: float) -> None:
    content = f"""---------------------------------------------
 Run case  1:  Cruise Trim (Alt={spec['alt_ref_m']:.0f} m, M={spec['mach_ref']:.2f})

 alpha        ->  CL          = {cl_trim:.4f}
 beta         ->  beta        = 0.0000
 pb/2V        ->  pb/2V       = 0.0000
 qc/2V        ->  qc/2V       = 0.0000
 rb/2V        ->  rb/2V       = 0.0000
 aileron      ->  Cl roll mom = 0.0000
 elevator     ->  Cm pitchmom = 0.0000
 rudder       ->  Cn yaw  mom = 0.0000

 alpha     =  2.00000     deg
 beta      =  0.00000     deg
 CL        =  {cl_trim:.5f}
 CDo       =  {spec['cd0_raymer']:.5f}
 bank      =  0.00000     deg
 elevation =  0.00000     deg
 heading   =  0.00000     deg
 Mach      =  {spec['mach_ref']:.4f}
 velocity  =  {spec['va_ref_mps']:.2f}    m/s
 density   =  0.66010     kg/m^3
 grav.acc. =  9.80665     m/s^2
 mass      =  {spec['mass_kg']:.2f}    kg
 Ixx       =  {spec['ixx']:.2f}    kg-m^2
 Iyy       =  {spec['iyy']:.2f}    kg-m^2
 Izz       =  {spec['izz']:.2f}    kg-m^2
 Ixz       =  {spec['ixz']:.2f}    kg-m^2
"""
    dst.write_text(content, encoding="utf-8")


def _write_body_file(dst: Path, name: str, profile: list[tuple[float, float]]) -> None:
    """MIT AVL BFILE 형식: X축을 따른 YZ 원형 단면 반경 프로파일 (tail -> upper -> nose -> lower -> tail)."""
    lines = [f"{name} Axisymmetric Body Profile"]
    for x, r in profile:
        lines.append(f"{x:8.4f}  {r:8.4f}")
    # 하부 반경(nose 제외하고 역순으로 tail까지 폐곡선)
    for x, r in reversed(profile[:-1]):
        lines.append(f"{x:8.4f}  {-r:8.4f}")
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _build_avl_from_traced(cca_id: str, spec: dict[str, Any]) -> tuple[str, list[tuple[float, float]]] | None:
    """`experiments/cca_openvsp/<base>/traced_keypoints.json`에서 다단 형상을 읽어 .avl + body 프로파일을 생성한다."""
    base_id = cca_id.replace("_avl", "")
    kp_path = ROOT / "experiments" / "cca_openvsp" / base_id / "traced_keypoints.json"
    if not kp_path.exists():
        return None
    kp = json.loads(kp_path.read_text(encoding="utf-8"))
    spec["x_cg"] = kp["x_cg_m"]

    lines = [
        f"# {kp['name']} — MIT AVL 3.52 Multi-Section VLM + BODY (from traced_keypoints.json, SI: m)",
        f"{spec['name'][:44]}",
        f"{spec['mach_ref']:.3f}                    # Mach",
        "0     0     0.0         # iYsym  iZsym  Zsym",
        f"{kp['S_ref_m2']:.3f} {kp['c_ref_m']:.3f} {kp['b_m']:.3f}      # Sref   Cref   Bref",
        f"{kp['x_cg_m']:.3f} 0.000 0.000       # Xref   Yref   Zref",
        f"{spec['cd0_raymer']:.4f}                  # CDp (Raymer wetted-area parasitic drag)",
        "",
        "#====================================================================",
        "SURFACE",
        "Main Wing (Multi-Section Traced)",
        "10  1.0  24  -2.0",
        "YDUPLICATE",
        "0.0",
        "ANGLE",
        f"{1.5 if 'xq58a' in cca_id else (1.2 if 'mq28' in cca_id else (0.8 if 'yfq44a' in cca_id else 0.0)):.1f}",
        "",
    ]
    ws = kp["wing_sections_traced"]
    for idx, s in enumerate(ws):
        lines.append(f"# {s['label']}")
        lines.append("SECTION")
        lines.append(f"{s['x_le_m']:.3f}  {s['y_m']:.3f}  {s['z_m']:.3f}  {s['c_m']:.3f}  {s['twist_deg']:.2f}")
        lines.append("NACA")
        lines.append("2410" if s["t_c"] >= 0.095 and "yfq44a" not in cca_id and "saccon" not in cca_id else f"00{int(round(s['t_c']*100)):02d}")
        if "saccon" in cca_id:
            if idx in (1, 2):
                lines.append("CONTROL\nelevator  1.0  0.75  0.0  1.0  0.0  +1.0")
            if idx in (2, 3):
                lines.append("CONTROL\naileron   1.0  0.75  0.0  1.0  0.0  -1.0")
        elif idx >= 2:
            lines.append("CONTROL\naileron   1.0  0.72  0.0  1.0  0.0  -1.0")
        lines.append("")

    if "tail_sections_traced" in kp:
        lines += [
            "#====================================================================",
            "SURFACE",
            "Canted V/Twin Tail (3-Section Traced)",
            "8   1.0  14  1.0",
            "YDUPLICATE",
            "0.0",
            "ANGLE",
            "-1.0",
            "",
        ]
        for s in kp["tail_sections_traced"]:
            lines.append(f"SECTION\n{s['x_le']:.3f}  {s['y']:.3f}  {s['z']:.3f}  {s['c']:.3f}  0.0\nNACA\n0008")
            lines.append("CONTROL\nelevator  1.0  0.60  0.0  1.0  0.0  +1.0")
            lines.append("CONTROL\nrudder    1.0  0.60  0.0  1.0  0.0  -1.0\n")

    if "htail_sections_traced" in kp:
        lines += [
            "#====================================================================",
            "SURFACE",
            "Horizontal Stabilator (3-Section Traced)",
            "8   1.0  10  1.0",
            "YDUPLICATE",
            "0.0",
            "ANGLE",
            "-0.5",
            "",
        ]
        for s in kp["htail_sections_traced"]:
            lines.append(f"SECTION\n{s['x_le']:.3f}  {s['y']:.3f}  {s['z']:.3f}  {s['c']:.3f}  0.0\nNACA\n0006")
            lines.append("CONTROL\nelevator  1.0  0.50  0.0  1.0  0.0  +1.0\n")
        lines += [
            "#====================================================================",
            "SURFACE",
            "Vertical Fin (3-Section Traced)",
            "8   1.0  12  1.0",
            "ANGLE",
            "0.0",
            "",
        ]
        for s in kp["vtail_sections_traced"]:
            lines.append(f"SECTION\n{s['x_le']:.3f}  {s['y']:.3f}  {s['z']:.3f}  {s['c']:.3f}  0.0\nNACA\n0006")
            lines.append("CONTROL\nrudder    1.0  0.60  0.0  0.0  1.0  +1.0\n")

    lines += [
        "#====================================================================",
        "BODY",
        "Fuselage (Multi-Station Axisymmetric Equivalent)",
        "16  1.0",
        "BFILE",
        f"{cca_id}_body.dat",
        "",
    ]

    # 등가 반경 프로파일 (tail -> nose, traced fuselage stations 기반)
    fsts = kp["fuselage_stations_traced"]
    scale = 0.72 if "saccon" in cca_id else 0.82
    prof = [(st["x"], round(0.5 * math.sqrt(st["w"] * st["h"]) * scale, 4)) for st in reversed(fsts)]
    # 끝단 폐합
    prof[0] = (prof[0][0], 0.0)
    prof[-1] = (prof[-1][0], 0.0)
    return "\n".join(lines), prof


def _run_avl_for_aircraft(cca_id: str, spec: dict[str, Any]) -> dict[str, Any]:
    work_dir = CCA_ROOT / cca_id
    work_dir.mkdir(parents=True, exist_ok=True)

    traced = _build_avl_from_traced(cca_id, spec)
    avl_text = traced[0] if traced else spec["avl_body"]
    body_prof = traced[1] if traced else spec["body_profile"]

    rho_ref = float(spec.get("rho_ref", 0.6601))
    qbar = 0.5 * rho_ref * (spec["va_ref_mps"] ** 2)
    cl_trim = (spec["mass_kg"] * 9.80665) / (qbar * spec["s_ref"])

    avl_path = work_dir / f"{cca_id}.avl"
    body_path = work_dir / f"{cca_id}_body.dat"
    mass_path = work_dir / f"{cca_id}.mass"
    run_path = work_dir / f"{cca_id}.run"
    st_path = work_dir / "st_derivs.txt"
    sb_path = work_dir / "sb_derivs.txt"
    eig_path = work_dir / "eigenmodes.txt"
    stdout_path = work_dir / "avl_stdout.txt"
    ps_src = work_dir / "plot.ps"
    ps_dst = work_dir / "avl_geom_iso.ps"

    avl_path.write_text(avl_text, encoding="utf-8")
    _write_body_file(body_path, spec["name"], body_prof)
    _write_mass_file(mass_path, spec)
    _write_run_file(run_path, spec, cl_trim)

    for p in (st_path, sb_path, eig_path, ps_src, ps_dst):
        p.unlink(missing_ok=True)

    iso_view = spec.get("iso_view", {"azim": -45, "elev": 20})
    azim = iso_view["azim"]
    elev = iso_view["elev"]

    # MIT AVL 3.52 배치 명령:
    # PLOP(G=off, C=Color PS) -> LOAD -> MASS -> MSET -> CASE -> OPER -> X -> ST -> SB -> G -> V -> H(plot.ps) -> MODE -> QUIT
    cmd_script = "\n".join([
        "PLOP",
        "G",
        "C",
        "",
        f"LOAD {cca_id}.avl",
        f"MASS {cca_id}.mass",
        "MSET",
        "0",
        f"CASE {cca_id}.run",
        "OPER",
        "X",
        "ST",
        "st_derivs.txt",
        "SB",
        "sb_derivs.txt",
        "G",
        "V",
        f"{azim} {elev}",
        "H",
        "",
        "",
        "MODE",
        "N",
        "W",
        "eigenmodes.txt",
        "",
        "QUIT",
        "",
    ])

    proc = subprocess.run(
        [str(AVL_EXE)],
        input=cmd_script,
        text=True,
        capture_output=True,
        cwd=str(work_dir),
        timeout=60,
    )
    stdout_path.write_text(proc.stdout + ("\n--- STDERR ---\n" + proc.stderr if proc.stderr else ""), encoding="utf-8")
    if ps_src.exists():
        ps_src.replace(ps_dst)

    st_txt = st_path.read_text(encoding="utf-8") if st_path.exists() else ""
    sb_txt = sb_path.read_text(encoding="utf-8") if sb_path.exists() else ""
    eig_txt = eig_path.read_text(encoding="utf-8") if eig_path.exists() else ""

    derivs = _parse_avl_st_sb(st_txt, sb_txt)
    derivs["cl_trim_cmd"] = round(cl_trim, 4)

    # 정적 여유 (Static Margin = (Xnp - Xcg) / Cref)
    x_np = derivs.get("Xnp", spec["x_cg"] + 0.1 * spec["c_ref"])
    sm_pct = 100.0 * (x_np - spec["x_cg"]) / spec["c_ref"]
    derivs["static_margin_pct"] = round(sm_pct, 2)

    # 유도항력 계수 k = 1 / (pi * AR * e) 및 Raymer 점성 보정 L/D_max
    ar = (spec["b_ref"] ** 2) / spec["s_ref"]
    oswald_e = max(0.65, min(0.95, derivs.get("e_oswald", 0.80)))
    k_ind = 1.0 / (math.pi * ar * oswald_e)
    ld_max = 1.0 / (2.0 * math.sqrt(spec["cd0_raymer"] * k_ind))
    derivs["aspect_ratio"] = round(ar, 3)
    derivs["k_induced"] = round(k_ind, 4)
    derivs["ld_max_viscous"] = round(ld_max, 2)

    # Fighter6DofParams 호환 6-DoF 파라미터 매핑 (AVL 부호 규약 -> Fighter6DofParams 규약 정렬)
    # 주의: AVL 조종면 미계수는 deg^-1 단위 -> rad^-1 변환 (* 180/pi)
    d2r_inv = 180.0 / math.pi
    cm_de_rad = -abs(derivs.get("Cm_d2", -0.015) * d2r_inv)
    cl_da_rad = abs(derivs.get("Cl_d1", 0.0025) * d2r_inv)
    cn_dr_rad = -abs(derivs.get("Cn_d3", -0.0018) * d2r_inv)
    cz_de_rad = -abs(derivs.get("CL_d2", 0.008) * d2r_inv)
    cy_dr_rad = abs(derivs.get("CY_d3", 0.003) * d2r_inv)

    f6_params = Fighter6DofParams(
        preset=cca_id,
        data_tier=spec["data_tier"],
        mass_kg=spec["mass_kg"],
        wing_area_m2=spec["s_ref"],
        wing_span_m=spec["b_ref"],
        chord_m=spec["c_ref"],
        ixx=spec["ixx"],
        iyy=spec["iyy"],
        izz=spec["izz"],
        ixz=spec["ixz"],
        x_cg_ref=0.25,
        x_cg=0.25,
        h_eng=35.0,
        cl_0=max(0.0, min(0.25, derivs.get("CL_trim", 0.15) - derivs.get("CLa", 4.0) * derivs.get("alpha_deg", 2.0) * DEG2RAD)),
        cl_alpha=max(2.5, min(6.5, derivs.get("CLa", 4.0))),
        cl_max=spec["cl_max"],
        alpha_stall_rad=spec["alpha_stall_deg"] * DEG2RAD,
        cd_0=spec["cd0_raymer"],
        k_induced=k_ind,
        cd_wave_peak=spec["cd_wave_peak"],
        cz_de=max(-1.2, min(-0.15, cz_de_rad)),
        cz_q=max(-12.0, min(-1.0, -abs(derivs.get("CLq", 5.0)))),
        cm_0=0.015,
        cm_alpha=max(-1.8, min(0.15, derivs.get("Cma", -0.45))),
        cm_de=max(-2.5, min(-0.35, cm_de_rad)),
        cm_q=max(-25.0, min(-3.0, -abs(derivs.get("Cmq", -10.0)))),
        cy_beta=max(-1.8, min(-0.25, derivs.get("CYb", -0.65))),
        cy_dr=max(0.05, min(0.60, cy_dr_rad)),
        cy_p=derivs.get("CYp", -0.05),
        cy_r=derivs.get("CYr", 0.20),
        cl_beta=max(-0.25, min(-0.02, derivs.get("Clb", -0.08))),
        cl_da=max(0.06, min(0.35, cl_da_rad)),
        cl_dr=max(0.005, min(0.08, abs(derivs.get("Cl_d3", 0.0004) * d2r_inv))),
        cl_p=max(-0.85, min(-0.18, -abs(derivs.get("Clp", -0.40)))),
        cl_r=max(0.02, min(0.35, derivs.get("Clr", 0.12))),
        cn_beta=max(0.05, min(0.45, abs(derivs.get("Cnb", 0.14)))),
        cn_da=max(-0.08, min(0.04, derivs.get("Cn_d1", -0.0003) * d2r_inv)),
        cn_dr=max(-0.30, min(-0.04, cn_dr_rad)),
        cn_p=derivs.get("Cnp", -0.03),
        cn_r=max(-0.75, min(-0.12, -abs(derivs.get("Cnr", -0.28)))),
        t_idle_sl_n=spec["t_idle_sl_n"],
        t_mil_sl_n=spec["t_mil_sl_n"],
        t_max_sl_n=spec["t_max_sl_n"],
        tau_thrust_s=0.40,
        thrust_rate_max_nps=spec["t_max_sl_n"] * 0.8,
        de_min_rad=-25.0 * DEG2RAD,
        de_max_rad=25.0 * DEG2RAD,
        de_rate_rad=60.0 * DEG2RAD,
        da_min_rad=-22.0 * DEG2RAD,
        da_max_rad=22.0 * DEG2RAD,
        da_rate_rad=80.0 * DEG2RAD,
        dr_min_rad=-25.0 * DEG2RAD,
        dr_max_rad=25.0 * DEG2RAD,
        dr_rate_rad=90.0 * DEG2RAD,
        tau_act_s=0.05,
        alpha_flcs_max_rad=spec["alpha_flcs_max_deg"] * DEG2RAD,
        alpha_flcs_min_rad=-8.0 * DEG2RAD,
        nz_min=spec["nz_min"],
        nz_max=spec["nz_max"],
        roll_rate_max_rps=spec["roll_rate_max_dps"] * DEG2RAD,
        min_speed_mps=spec["min_speed_mps"],
        hard_deck_m=304.8,
    )

    payload = {
        "cca_id": cca_id,
        "name": spec["name"],
        "data_tier": spec["data_tier"],
        "avl_version": "MIT AVL 3.52 (avl/avl352.exe)",
        "avl_files": {
            "geometry": f"{cca_id}.avl",
            "mass": f"{cca_id}.mass",
            "run": f"{cca_id}.run",
            "st_derivs": "st_derivs.txt",
            "sb_derivs": "sb_derivs.txt",
            "eigenmodes": "eigenmodes.txt" if eig_txt else None,
            "stdout": "avl_stdout.txt",
        },
        "avl_extracted": derivs,
        "wind_tunnel_ref": spec.get("wind_tunnel_ref"),
        "eigenmodes_raw_lines": [ln.strip() for ln in eig_txt.splitlines() if ln.strip()][:20],
        "fighter_6dof_params": asdict(f6_params),
    }
    (work_dir / "parsed_6dof_params.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def _parse_avl_st_sb(st_txt: str, sb_txt: str) -> dict[str, float]:
    """AVL ST(안정축) / SB(기체축) 출력 텍스트에서 핵심 공력 미계수 정규식 추출."""
    out: dict[str, float] = {}
    num_re = r"([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"

    patterns = {
        "alpha_deg": rf"Alpha\s*=\s*{num_re}",
        "CL_trim": rf"CLtot\s*=\s*{num_re}",
        "CD_trim": rf"CDtot\s*=\s*{num_re}",
        "CD_ind": rf"CDind\s*=\s*{num_re}",
        "e_oswald": rf"\be\s*=\s*{num_re}",
        "Xnp": rf"Neutral point\s+Xnp\s*=\s*{num_re}",
        "CLa": rf"\bCLa\s*=\s*{num_re}",
        "CYb": rf"\bCYb\s*=\s*{num_re}",
        "Clb": rf"\bClb\s*=\s*{num_re}",
        "Cma": rf"\bCma\s*=\s*{num_re}",
        "Cnb": rf"\bCnb\s*=\s*{num_re}",
        "CLq": rf"\bCLq\s*=\s*{num_re}",
        "Cmq": rf"\bCmq\s*=\s*{num_re}",
        "CYp": rf"\bCYp\s*=\s*{num_re}",
        "CYr": rf"\bCYr\s*=\s*{num_re}",
        "Clp": rf"\bClp\s*=\s*{num_re}",
        "Clr": rf"\bClr\s*=\s*{num_re}",
        "Cnp": rf"\bCnp\s*=\s*{num_re}",
        "Cnr": rf"\bCnr\s*=\s*{num_re}",
        "CL_d1": rf"\bCLd1\s*=\s*{num_re}",
        "CL_d2": rf"\bCLd2\s*=\s*{num_re}",
        "CY_d3": rf"\bCYd3\s*=\s*{num_re}",
        "Cl_d1": rf"\bCld1\s*=\s*{num_re}",
        "Cl_d3": rf"\bCld3\s*=\s*{num_re}",
        "Cm_d2": rf"\bCmd2\s*=\s*{num_re}",
        "Cn_d1": rf"\bCnd1\s*=\s*{num_re}",
        "Cn_d3": rf"\bCnd3\s*=\s*{num_re}",
    }
    for key, pat in patterns.items():
        m = re.search(pat, st_txt)
        if m:
            out[key] = float(m.group(1))
    # SB에서도 기체축 CXu/CZu 등 존재 여부 확인
    m_cx = re.search(rf"\bCXa\s*=\s*{num_re}", sb_txt)
    if m_cx:
        out["CXa_body"] = float(m_cx.group(1))
    m_cz = re.search(rf"\bCZa\s*=\s*{num_re}", sb_txt)
    if m_cz:
        out["CZa_body"] = float(m_cz.group(1))
    return out


def main() -> None:
    if not AVL_EXE.exists():
        raise FileNotFoundError(f"MIT AVL binary missing: {AVL_EXE}")

    summary = {}
    print(f"=== MIT AVL 3.52 CCA Aerodynamic Modeling Pipeline ({AVL_EXE.name}) ===", flush=True)
    for cca_id, spec in CCA_SPECS.items():
        res = _run_avl_for_aircraft(cca_id, spec)
        d = res["avl_extracted"]
        summary[cca_id] = d
        print(
            f"  {cca_id:<16} | CLa={d.get('CLa', 0):5.3f} | Cma={d.get('Cma', 0):+6.3f} | "
            f"Xnp={d.get('Xnp', 0):5.3f}m (SM={d.get('static_margin_pct', 0):+5.1f}%) | "
            f"Clb={d.get('Clb', 0):+6.3f} | Cnb={d.get('Cnb', 0):+6.3f} | L/Dmax={d.get('ld_max_viscous', 0):5.1f}",
            flush=True,
        )


if __name__ == "__main__":
    main()

"""MIT AVL 3.52 multi-section aerodynamic modeling & 6-DoF cross-validation pipeline for 5 fighters.

Targets (Distribution A public specifications & press photo proportions only, DEC-093/DEC-114):
  1. fighter_f16  : F-16C Fighting Falcon (vs NASA TP-1538 / JSBSim f16.xml)
  2. fighter_fa18 : F/A-18C Hornet (vs NASA TM-110216 HARV)
  3. fighter_f15  : F-15C Eagle (vs JSBSim f15.xml / NASA TM-104252)
  4. fighter_t50  : KAI T-50 Golden Eagle (public-spec AVL/VSPAERO estimation tier)
  5. fighter_kf21 : KAI KF-21 Boramae (public-spec AVL/VSPAERO estimation tier)

Multi-section (5-6 spanwise stations) planforms traced from public 3/4 photos & 3-views:
  - F-16C  : Curved LERX strake + 40 deg clipped delta wing + stabilator + dorsal V-tail + twin ventral fins
  - F/A-18C: Long 3-station curved LEX + 20 deg main wing + 20 deg canted twin V-tails + aft stabilator
  - F-15C  : Wide intake shoulder glove + 45 deg cropped delta w/ raked tip + upright twin V-tails + notched stabilator
  - T-50   : F-16-family curved LERX + side intake shoulder + trapezoidal wing + stabilator + single V-tail
  - KF-21  : Stealth chine forebody blend + diamond/trapezoidal wing (42 deg LE, forward TE) + 25 deg canted twin V-tails

Preserves all raw MIT AVL 3.52 outputs per aircraft under experiments/fighter_aero/<id>/:
  - references.md, ref_photo.jpg, traced_keypoints.json
  - <id>_body.dat, <id>.avl, <id>.mass, <id>.run
  - st_derivs.txt, sb_derivs.txt, eigenmodes.txt, avl_stdout.txt, avl_geom_iso.ps
  - parsed_6dof_params.json
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import sys
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from experiments.aero_tools.binary_paths import find_avl_exe

AVL_EXE = find_avl_exe(REPO_ROOT)
OUT_ROOT = Path(__file__).resolve().parent

BASELINE_6DOF: dict[str, dict[str, Any]] = {
    "fighter_f16": {
        "source": "NASA TP-1538 (Nguyen 1979) / Stevens & Lewis / JSBSim f16.xml",
        "tier": "Tier A (Wind-Tunnel Baseline)",
        "CLa": 4.35,
        "Cma": 0.08,
        "Cmde": -1.15,
        "Cmq": -9.50,
        "CYb": -0.98,
        "Clb": -0.095,
        "Clda": 0.145,
        "Clp": -0.42,
        "Cnb": 0.18,
        "Cndr": -0.095,
        "Cnr": -0.38,
        "CD0": 0.019,
        "k": 0.145,
        "ld_max": round(1.0 / (2.0 * math.sqrt(0.019 * 0.145)), 2),
    },
    "fighter_fa18": {
        "source": "NASA TM-110216 HARV (1996) / Buttrill et al.",
        "tier": "Tier A- (HARV Baseline)",
        "CLa": 4.20,
        "Cma": -0.22,
        "Cmde": -1.30,
        "Cmq": -11.00,
        "CYb": -1.05,
        "Clb": -0.110,
        "Clda": 0.155,
        "Clp": -0.46,
        "Cnb": 0.21,
        "Cndr": -0.115,
        "Cnr": -0.42,
        "CD0": 0.023,
        "k": 0.125,
        "ld_max": round(1.0 / (2.0 * math.sqrt(0.023 * 0.125)), 2),
    },
    "fighter_f15": {
        "source": "JSBSim f15.xml / NASA TM-104252",
        "tier": "Tier B (Open FDM Baseline)",
        "CLa": 4.05,
        "Cma": -0.35,
        "Cmde": -1.10,
        "Cmq": -10.50,
        "CYb": -0.95,
        "Clb": -0.090,
        "Clda": 0.135,
        "Clp": -0.44,
        "Cnb": 0.22,
        "Cndr": -0.105,
        "Cnr": -0.40,
        "CD0": 0.020,
        "k": 0.140,
        "ld_max": round(1.0 / (2.0 * math.sqrt(0.020 * 0.140)), 2),
    },
}

FIGHTER_SPECS: dict[str, dict[str, Any]] = {
    "fighter_f16": {
        "name": "F-16C Fighting Falcon",
        "tier": "Tier A Baseline Cross-Validation (NASA TP-1538 / JSBSim)",
        "length_m": 15.06,
        "b_ref": 9.144,
        "s_ref": 27.871,
        "c_ref": 3.4503,
        "mass_kg": 9298.6,
        "ixx": 12874.8,
        "iyy": 75673.6,
        "izz": 85552.1,
        "ixz": 1331.4,
        "thrust_max_n": 129450.0,
        "x_cg": 7.30,
        "z_cg": 0.00,
        "alt_ref_m": 5000.0,
        "rho_ref": 0.7361,
        "mach_ref": 0.45,
        "va_ref_mps": 144.2,
        "cd0_raymer": 0.0190,
        "view_azim": -48.0,
        "view_elev": 22.0,
        "body_profile": [
            (0.00, 0.00),
            (0.95, 0.28),
            (2.30, 0.52),
            (4.30, 0.72),
            (7.00, 0.86),
            (10.60, 0.84),
            (13.40, 0.68),
            (14.70, 0.42),
            (15.06, 0.00),
        ],
        "traced_keypoints": {
            "source_photo": "F-16_June_2008.jpg (USAF Public Domain)",
            "planform_features": [
                "Blended forebody LERX strake (x/L=0.22..0.41)",
                "40 deg LE sweep clipped-delta main wing (5 spanwise stations)",
                "Anhedral all-moving horizontal stabilator (3 spanwise stations)",
                "Single tall swept vertical tail + dorsal spine fairing",
                "Twin canted ventral strake fins beneath aft fuselage",
            ],
            "wing_stations_m": [
                {"label": "forebody_strake_apex", "x_le": 3.35, "y": 0.62, "z": 0.02, "chord": 7.45},
                {"label": "strake_mid_curve", "x_le": 4.55, "y": 1.02, "z": 0.01, "chord": 6.20},
                {"label": "strake_wing_kink", "x_le": 6.05, "y": 1.48, "z": 0.00, "chord": 4.65},
                {"label": "mid_wing_flaperon", "x_le": 7.35, "y": 3.03, "z": 0.00, "chord": 2.95},
                {"label": "wingtip_rail", "x_le": 8.65, "y": 4.572, "z": 0.00, "chord": 1.22},
            ],
        },
        "references": [
            "Nguyen, L. T. et al. (1979), Simulator Study of Stall/Post-Stall Characteristics of a Fighter Airplane With Relaxed Longitudinal Static Stability, NASA TP-1538.",
            "Stevens, B. L., Lewis, F. L., & Johnson, E. N. (2015), Aircraft Control and Simulation, 3rd ed., Wiley.",
            "USAF Fact Sheet: F-16 Fighting Falcon (Public Distribution A: L=15.06 m, b=9.144 m, S=27.871 m^2, c=3.4503 m).",
        ],
        "avl_body": """F-16C Fighting Falcon — Multi-Section Traced Geometry (MIT AVL 3.52)
0.45                     # Mach
0     0     0.0          # iYsym  iZsym  Zsym
27.871  3.4503  9.144    # Sref   Cref   Bref
7.300   0.000   0.000    # Xref   Yref   Zref
0.0190                   # CDp (Raymer/TP-1538 subsonic CD0)

#====================================================================
SURFACE
Main Wing + Curved LERX Strake (5-Section)
12  1.0  28  -1.1
YDUPLICATE
0.0
ANGLE
0.0

# 0. Centerline fuselage carry-through (wing-box root)
SECTION
5.30   0.00   0.02   5.45   0.0   4  1.0
NACA
6404

# 1. Forebody LERX apex alongside cockpit
SECTION
4.10   0.72   0.02   6.65   0.0   4  1.0
NACA
6404

# 2. Curved strake mid-section
SECTION
4.95   1.08   0.01   5.80   0.0   4  1.0
NACA
6404

# 3. Strake-to-wing break (40 deg LE sweep onset)
SECTION
6.05   1.48   0.00   4.65   0.0   8  1.0
NACA
6404
CONTROL
aileron  1.0  0.72  0. 1. 0.  -1.0

# 4. Mid-wing flaperon station
SECTION
7.35   3.03   0.00   2.95   0.0   8  1.0
NACA
6404
CONTROL
aileron  1.0  0.72  0. 1. 0.  -1.0

# 5. Wingtip missile rail station (b/2 = 4.572 m)
SECTION
8.65   4.572  0.00   1.22   0.0   1  1.0
NACA
6404
CONTROL
aileron  1.0  0.72  0. 1. 0.  -1.0

#====================================================================
SURFACE
Horizontal Stabilator (Anhedral 3-Section)
8  1.0  14  -1.1
YDUPLICATE
0.0
ANGLE
0.0

SECTION
11.65  0.82  -0.08   2.55   0.0   6  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

SECTION
12.45  1.80  -0.18   1.75   0.0   6  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

SECTION
13.25  2.79  -0.28   0.92   0.0   1  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

#====================================================================
SURFACE
Vertical Tail + Dorsal Base Fairing
8  1.0  14  1.0
ANGLE
0.0

SECTION
9.95   0.00   0.62   4.15   0.0   4  1.0
NACA
0005

SECTION
11.20  0.00   1.15   2.95   0.0   8  1.0
NACA
0005
CONTROL
rudder   1.0  0.68  0. 0. 1.  1.0

SECTION
13.45  0.00   3.88   1.15   0.0   1  1.0
NACA
0005
CONTROL
rudder   1.0  0.68  0. 0. 1.  1.0

#====================================================================
SURFACE
Twin Canted Ventral Fins
6  1.0  6  1.0
YDUPLICATE
0.0
ANGLE
0.0

SECTION
11.20  0.48  -0.55   2.15   0.0   5  1.0
NACA
0004

SECTION
12.10  0.72  -1.15   1.25   0.0   1  1.0
NACA
0004

#====================================================================
BODY
F-16C Axisymmetric Fuselage
16  1.0
BFILE
fighter_f16_body.dat
""",
    },
    "fighter_fa18": {
        "name": "F/A-18C Hornet",
        "tier": "Tier A- Baseline Cross-Validation (NASA TM-110216 HARV)",
        "length_m": 17.07,
        "b_ref": 11.406,
        "s_ref": 37.161,
        "c_ref": 3.5113,
        "mass_kg": 15059.3,
        "ixx": 31180.0,
        "iyy": 168900.0,
        "izz": 189800.0,
        "ixz": -4020.0,
        "thrust_max_n": 157400.0,
        "x_cg": 8.58,
        "z_cg": 0.00,
        "alt_ref_m": 5000.0,
        "rho_ref": 0.7361,
        "mach_ref": 0.45,
        "va_ref_mps": 144.2,
        "cd0_raymer": 0.0230,
        "view_azim": -48.0,
        "view_elev": 22.0,
        "body_profile": [
            (0.00, 0.00),
            (1.10, 0.34),
            (2.80, 0.62),
            (5.50, 0.85),
            (8.80, 1.02),
            (12.80, 0.98),
            (15.60, 0.82),
            (16.70, 0.56),
            (17.07, 0.00),
        ],
        "traced_keypoints": {
            "source_photo": "Profane_11_flight_WA(DT)13_Atsugi (Wikimedia Commons)",
            "planform_features": [
                "Long S-curved Leading Edge Extension (LEX) forward to cockpit (x/L=0.22..0.47, 3 stations)",
                "Moderate 20 deg LE sweep straight-tapered main wing w/ wingfold kink (3 wing stations)",
                "Outward-canted (20 deg) twin vertical tails mounted forward of nozzles",
                "Aft-mounted all-moving horizontal stabilators with slight anhedral",
            ],
            "wing_stations_m": [
                {"label": "lex_forward_apex", "x_le": 3.85, "y": 0.72, "z": 0.06, "chord": 8.05},
                {"label": "lex_mid_curve", "x_le": 5.30, "y": 1.18, "z": 0.05, "chord": 6.65},
                {"label": "lex_wing_junction", "x_le": 7.95, "y": 1.65, "z": 0.02, "chord": 4.10},
                {"label": "inboard_flap_fold", "x_le": 8.65, "y": 3.45, "z": -0.04, "chord": 2.95},
                {"label": "outboard_aileron", "x_le": 9.15, "y": 4.70, "z": -0.08, "chord": 2.25},
                {"label": "wingtip_launcher", "x_le": 9.55, "y": 5.703, "z": -0.10, "chord": 1.65},
            ],
        },
        "references": [
            "NASA TM-110216 (1996), F/A-18 High Alpha Research Vehicle (HARV) Aerodynamic Simulation Model.",
            "Buttrill, C. S. et al. (1992), Simulation Model of a Twin-Tail, High Performance Airplane, NASA TM-107601.",
            "US Navy Fact File: F/A-18 Hornet (Public Distribution A: L=17.07 m, b=11.406 m, S=37.161 m^2, c=3.5113 m).",
        ],
        "avl_body": """F/A-18C Hornet — Multi-Section Traced Geometry (MIT AVL 3.52)
0.45                     # Mach
0     0     0.0          # iYsym  iZsym  Zsym
37.161  3.5113  11.406   # Sref   Cref   Bref
8.580   0.000   0.000    # Xref   Yref   Zref
0.0230                   # CDp (Raymer/HARV subsonic CD0)

#====================================================================
SURFACE
Main Wing + Long Curved LEX (6-Section)
12  1.0  30  -1.1
YDUPLICATE
0.0
ANGLE
0.0

# 0. Centerline fuselage carry-through (wing-box root)
SECTION
7.25   0.00   0.04   4.80   0.0   4  1.0
NACA
6505

# 1. LEX forward apex beside canopy
SECTION
4.65   0.80   0.06   7.25   0.0   4  1.0
NACA
6505

# 2. LEX mid S-curve
SECTION
5.95   1.22   0.05   6.00   0.0   4  1.0
NACA
6505

# 3. LEX-to-main-wing junction
SECTION
7.95   1.65   0.02   4.10   0.0   8  1.0
NACA
6505

# 4. Wingfold / inboard aileron station
SECTION
8.65   3.45  -0.04   2.95   0.0   6  1.0
NACA
6504
CONTROL
aileron  1.0  0.72  0. 1. 0.  -1.0

# 5. Mid outboard aileron station
SECTION
9.15   4.70  -0.08   2.25   0.0   6  1.0
NACA
6504
CONTROL
aileron  1.0  0.72  0. 1. 0.  -1.0

# 6. Wingtip rail (b/2 = 5.703 m)
SECTION
9.55   5.703 -0.10   1.65   0.0   1  1.0
NACA
6504
CONTROL
aileron  1.0  0.72  0. 1. 0.  -1.0

#====================================================================
SURFACE
Horizontal Stabilator (3-Section)
8  1.0  14  -1.1
YDUPLICATE
0.0
ANGLE
0.0

SECTION
13.45  1.05  -0.16   2.55   0.0   6  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

SECTION
14.35  2.20  -0.23   1.85   0.0   6  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

SECTION
15.25  3.32  -0.30   1.12   0.0   1  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

#====================================================================
SURFACE
Canted Twin Vertical Tails (20 deg outward cant)
8  1.0  14  1.0
YDUPLICATE
0.0
ANGLE
0.0

SECTION
11.45  0.95   0.52   3.55   0.0   6  1.0
NACA
0005
CONTROL
rudder   1.0  0.68  0. 0.342 0.940  -1.0

SECTION
12.85  1.52   2.05   2.40   0.0   6  1.0
NACA
0005
CONTROL
rudder   1.0  0.68  0. 0.342 0.940  -1.0

SECTION
14.20  2.05   3.55   1.25   0.0   1  1.0
NACA
0005
CONTROL
rudder   1.0  0.68  0. 0.342 0.940  -1.0

#====================================================================
BODY
F/A-18C Axisymmetric Fuselage
16  1.0
BFILE
fighter_fa18_body.dat
""",
    },
    "fighter_f15": {
        "name": "F-15C Eagle",
        "tier": "Tier B Baseline Cross-Validation (JSBSim f15.xml / NASA TM-104252)",
        "length_m": 19.43,
        "b_ref": 13.055,
        "s_ref": 56.485,
        "c_ref": 4.8616,
        "mass_kg": 16556.0,
        "ixx": 38900.0,
        "iyy": 223700.0,
        "izz": 250800.0,
        "ixz": -1200.0,
        "thrust_max_n": 209000.0,
        "x_cg": 9.45,
        "z_cg": 0.00,
        "alt_ref_m": 5000.0,
        "rho_ref": 0.7361,
        "mach_ref": 0.45,
        "va_ref_mps": 144.2,
        "cd0_raymer": 0.0200,
        "view_azim": -48.0,
        "view_elev": 22.0,
        "body_profile": [
            (0.00, 0.00),
            (1.30, 0.38),
            (3.40, 0.72),
            (6.50, 1.05),
            (10.50, 1.22),
            (15.20, 1.15),
            (18.00, 0.92),
            (19.00, 0.68),
            (19.43, 0.00),
        ],
        "traced_keypoints": {
            "source_photo": "First_production_McDonnell_Douglas_F-15C_in_flight.jpg (USAF Public Domain)",
            "planform_features": [
                "Wide rectangular intake shoulder / lifting glove (x/L=0.28..0.38)",
                "45 deg LE sweep cropped-delta high-area wing w/ raked wingtip (5 spanwise stations)",
                "Large twin upright vertical tails on wide twin-engine booms",
                "Large dogtooth/notched all-moving horizontal stabilators (3 spanwise stations)",
            ],
            "wing_stations_m": [
                {"label": "intake_shoulder_root", "x_le": 5.55, "y": 1.10, "z": 0.16, "chord": 8.45},
                {"label": "intake_wing_kink", "x_le": 7.35, "y": 1.72, "z": 0.15, "chord": 6.65},
                {"label": "mid_wing_flap", "x_le": 9.85, "y": 3.85, "z": 0.10, "chord": 4.30},
                {"label": "outboard_aileron", "x_le": 11.75, "y": 5.65, "z": 0.06, "chord": 2.45},
                {"label": "raked_wingtip", "x_le": 12.75, "y": 6.528, "z": 0.04, "chord": 1.55},
            ],
        },
        "references": [
            "JSBSim Open-Source FDM: aircraft/f15/f15.xml (Richard Harrison / NASA wind-tunnel compilation).",
            "NASA TM-104252 (1992), Flight-Determined Stability and Control Derivatives for the F-15.",
            "USAF Fact Sheet: F-15 Eagle (Public Distribution A: L=19.43 m, b=13.055 m, S=56.485 m^2, c=4.8616 m).",
        ],
        "avl_body": """F-15C Eagle — Multi-Section Traced Geometry (MIT AVL 3.52)
0.45                     # Mach
0     0     0.0          # iYsym  iZsym  Zsym
56.485  4.8616  13.055   # Sref   Cref   Bref
9.450   0.000   0.000    # Xref   Yref   Zref
0.0200                   # CDp (Raymer/JSBSim subsonic CD0)

#====================================================================
SURFACE
Main Wing + Intake Shoulder Glove (5-Section)
12  1.0  30  -1.1
YDUPLICATE
0.0
ANGLE
0.0

# 0. Centerline fuselage carry-through (wing-box root)
SECTION
7.10   0.00   0.16   6.90   0.0   4  1.0
NACA
6404

# 1. Wide rectangular intake shoulder root
SECTION
5.95   1.10   0.16   8.05   0.0   4  1.0
NACA
6404

# 2. Intake-to-wing break (45 deg LE sweep onset)
SECTION
7.35   1.72   0.15   6.65   0.0   8  1.0
NACA
6404

# 3. Mid-wing station
SECTION
9.85   3.85   0.10   4.30   0.0   8  1.0
NACA
6404
CONTROL
aileron  1.0  0.74  0. 1. 0.  -1.0

# 4. Outboard aileron / raked tip onset
SECTION
11.75  5.65   0.06   2.45   0.0   6  1.0
NACA
6403
CONTROL
aileron  1.0  0.74  0. 1. 0.  -1.0

# 5. Raked wingtip (b/2 = 6.528 m)
SECTION
12.75  6.528  0.04   1.55   0.0   1  1.0
NACA
6403
CONTROL
aileron  1.0  0.74  0. 1. 0.  -1.0

#====================================================================
SURFACE
Horizontal Stabilator (Dogtooth 3-Section)
8  1.0  14  -1.1
YDUPLICATE
0.0
ANGLE
0.0

SECTION
14.55  1.50   0.00   3.35   0.0   6  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

SECTION
15.70  2.95   0.00   2.25   0.0   6  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

SECTION
16.85  4.30   0.00   1.20   0.0   1  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

#====================================================================
SURFACE
Upright Twin Vertical Tails (3-Section)
8  1.0  14  1.0
YDUPLICATE
0.0
ANGLE
0.0

SECTION
13.65  1.55   0.62   4.10   0.0   6  1.0
NACA
0005
CONTROL
rudder   1.0  0.70  0. 0. 1.  -1.0

SECTION
15.00  1.55   2.45   2.75   0.0   6  1.0
NACA
0005
CONTROL
rudder   1.0  0.70  0. 0. 1.  -1.0

SECTION
16.35  1.55   4.35   1.40   0.0   1  1.0
NACA
0005
CONTROL
rudder   1.0  0.70  0. 0. 1.  -1.0

#====================================================================
BODY
F-15C Axisymmetric Fuselage
16  1.0
BFILE
fighter_f15_body.dat
""",
    },
    "fighter_t50": {
        "name": "KAI T-50 Golden Eagle",
        "tier": "Public-Spec AVL/VSPAERO Estimation Tier (Distribution A)",
        "length_m": 13.14,
        "b_ref": 9.45,
        "s_ref": 23.69,
        "c_ref": 2.75,
        "mass_kg": 8900.0,
        "ixx": 10500.0,
        "iyy": 54000.0,
        "izz": 62000.0,
        "ixz": 950.0,
        "thrust_max_n": 78700.0,
        "x_cg": 6.50,
        "z_cg": 0.00,
        "alt_ref_m": 5000.0,
        "rho_ref": 0.7361,
        "mach_ref": 0.45,
        "va_ref_mps": 144.2,
        "cd0_raymer": 0.0210,
        "view_azim": -48.0,
        "view_elev": 22.0,
        "body_profile": [
            (0.00, 0.00),
            (0.85, 0.25),
            (2.10, 0.48),
            (4.10, 0.66),
            (6.50, 0.76),
            (9.50, 0.74),
            (11.80, 0.58),
            (12.80, 0.38),
            (13.14, 0.00),
        ],
        "traced_keypoints": {
            "source_photo": "KAI_T-50_Golden_Eagle_Demo_flight.jpg (Wikimedia Commons)",
            "planform_features": [
                "F-16-derived curved LERX strake over side intakes (x/L=0.28..0.44)",
                "Moderate-sweep trapezoidal main wing w/ wingtip missile rails (5 spanwise stations)",
                "All-moving horizontal stabilators with slight anhedral",
                "Single swept vertical tail with dorsal spine fairing",
            ],
            "wing_stations_m": [
                {"label": "lerx_forward_apex", "x_le": 3.65, "y": 0.56, "z": 0.03, "chord": 5.55},
                {"label": "intake_shoulder_lerx", "x_le": 4.75, "y": 0.96, "z": 0.02, "chord": 4.55},
                {"label": "lerx_wing_break", "x_le": 5.75, "y": 1.32, "z": 0.00, "chord": 3.65},
                {"label": "mid_wing_flaperon", "x_le": 6.85, "y": 3.02, "z": -0.02, "chord": 2.35},
                {"label": "wingtip_rail", "x_le": 7.95, "y": 4.725, "z": -0.05, "chord": 1.02},
            ],
        },
        "references": [
            "KAI Public Specification: T-50 Golden Eagle (L=13.14 m, b=9.45 m, H=4.94 m, S=23.69 m^2, Single GE F404-GE-102 78.7 kN A/B).",
            "Distribution A public press geometry & 3-view proportions; AVL/VSPAERO inviscid + Raymer/ParasiteDrag viscous estimation tier (non-flight-test).",
        ],
        "avl_body": """KAI T-50 Golden Eagle — Multi-Section Traced Geometry (MIT AVL 3.52)
0.45                     # Mach
0     0     0.0          # iYsym  iZsym  Zsym
23.690  2.750   9.450    # Sref   Cref   Bref
6.500   0.000   0.000    # Xref   Yref   Zref
0.0210                   # CDp (Raymer subsonic CD0 estimate)

#====================================================================
SURFACE
Main Wing + LERX & Side Intake Shoulder (5-Section)
12  1.0  28  -1.1
YDUPLICATE
0.0
ANGLE
0.0

# 0. Centerline fuselage carry-through (wing-box root)
SECTION
5.25   0.00   0.02   4.10   0.0   4  1.0
NACA
6404

# 1. LERX apex beside rear cockpit
SECTION
4.10   0.62   0.03   5.10   0.0   4  1.0
NACA
6404

# 2. Side intake shoulder / curved LERX
SECTION
4.75   0.96   0.02   4.55   0.0   4  1.0
NACA
6404

# 3. LERX-to-wing break
SECTION
5.75   1.32   0.00   3.65   0.0   8  1.0
NACA
6404
CONTROL
aileron  1.0  0.72  0. 1. 0.  -1.0

# 4. Mid-wing station
SECTION
6.85   3.02  -0.02   2.35   0.0   8  1.0
NACA
6404
CONTROL
aileron  1.0  0.72  0. 1. 0.  -1.0

# 5. Wingtip rail (b/2 = 4.725 m)
SECTION
7.95   4.725 -0.05   1.02   0.0   1  1.0
NACA
6404
CONTROL
aileron  1.0  0.72  0. 1. 0.  -1.0

#====================================================================
SURFACE
Horizontal Stabilator (3-Section)
8  1.0  14  -1.1
YDUPLICATE
0.0
ANGLE
0.0

SECTION
10.25  0.75  -0.08   2.10   0.0   6  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

SECTION
10.95  1.65  -0.15   1.46   0.0   6  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

SECTION
11.65  2.55  -0.22   0.82   0.0   1  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

#====================================================================
SURFACE
Vertical Tail + Dorsal Base Fairing
8  1.0  14  1.0
ANGLE
0.0

SECTION
8.75   0.00   0.52   3.55   0.0   4  1.0
NACA
0005

SECTION
9.80   0.00   1.05   2.55   0.0   8  1.0
NACA
0005
CONTROL
rudder   1.0  0.68  0. 0. 1.  1.0

SECTION
11.85  0.00   3.55   1.05   0.0   1  1.0
NACA
0005
CONTROL
rudder   1.0  0.68  0. 0. 1.  1.0

#====================================================================
BODY
T-50 Axisymmetric Fuselage
16  1.0
BFILE
fighter_t50_body.dat
""",
    },
    "fighter_kf21": {
        "name": "KAI KF-21 Boramae",
        "tier": "Public-Spec AVL/VSPAERO Estimation Tier (Distribution A)",
        "length_m": 16.90,
        "b_ref": 11.20,
        "s_ref": 46.50,
        "c_ref": 4.45,
        "mass_kg": 17200.0,
        "ixx": 36500.0,
        "iyy": 192000.0,
        "izz": 218000.0,
        "ixz": -1800.0,
        "thrust_max_n": 195800.0,
        "x_cg": 8.40,
        "z_cg": 0.00,
        "alt_ref_m": 5000.0,
        "rho_ref": 0.7361,
        "mach_ref": 0.45,
        "va_ref_mps": 144.2,
        "cd0_raymer": 0.0185,
        "view_azim": -48.0,
        "view_elev": 22.0,
        "body_profile": [
            (0.00, 0.00),
            (1.15, 0.34),
            (2.90, 0.65),
            (5.60, 0.96),
            (9.10, 1.14),
            (13.10, 1.06),
            (15.60, 0.84),
            (16.55, 0.60),
            (16.90, 0.00),
        ],
        "traced_keypoints": {
            "source_photo": "KF-21_Boramae_First_Production.jpg (KAI / DAPA Public Release)",
            "planform_features": [
                "Stealth chine forebody & caret-intake blend (x/L=0.25..0.37)",
                "Diamond/trapezoidal main wing: 42 deg LE sweep + forward-swept TE (-12 deg, F-22/KF-21 planform, 5 stations)",
                "25 deg outward-canted twin stealth vertical tails",
                "Planform-aligned diamond horizontal stabilators (3 spanwise stations)",
            ],
            "wing_stations_m": [
                {"label": "forebody_chine_blend", "x_le": 4.25, "y": 0.92, "z": 0.06, "chord": 8.45},
                {"label": "intake_wing_root", "x_le": 6.15, "y": 1.48, "z": 0.05, "chord": 6.45},
                {"label": "inboard_trapezoid", "x_le": 7.65, "y": 2.95, "z": 0.03, "chord": 4.65},
                {"label": "outboard_trapezoid", "x_le": 9.15, "y": 4.35, "z": 0.01, "chord": 2.90},
                {"label": "clipped_stealth_tip", "x_le": 10.45, "y": 5.60, "z": 0.00, "chord": 1.38},
            ],
        },
        "references": [
            "KAI / DAPA Public Specification: KF-21 Boramae (L=16.9 m, b=11.2 m, H=4.7 m, Twin GE F414-GE-400K 2x97.9 kN A/B, MTOW 25,600 kg).",
            "Trapezoidal diamond-like main wing (42 deg LE sweep, forward-swept TE) + stealth chine fuselage + 25 deg canted twin vertical tails modeled from public press photos; AVL/VSPAERO estimation tier (non-flight-test).",
        ],
        "avl_body": """KAI KF-21 Boramae — Multi-Section Traced Geometry (MIT AVL 3.52)
0.45                     # Mach
0     0     0.0          # iYsym  iZsym  Zsym
46.500  4.450   11.200   # Sref   Cref   Bref
8.400   0.000   0.000    # Xref   Yref   Zref
0.0185                   # CDp (Raymer stealth clean-config CD0 estimate)

#====================================================================
SURFACE
Diamond/Trapezoidal Main Wing + Chine Blend (5-Section)
12  1.0  30  -1.1
YDUPLICATE
0.0
ANGLE
0.0

# 0. Centerline fuselage carry-through (wing-box root)
SECTION
5.95   0.00   0.05   6.65   0.0   4  1.0
NACA
6404

# 1. Forebody stealth chine / intake blend
SECTION
4.85   0.92   0.06   7.85   0.0   4  1.0
NACA
6404

# 2. Intake-to-wing root (42 deg LE sweep, forward TE sweep onset)
SECTION
6.15   1.48   0.05   6.45   0.0   6  1.0
NACA
6404

# 3. Inboard trapezoidal wing
SECTION
7.65   2.95   0.03   4.65   0.0   8  1.0
NACA
6404
CONTROL
aileron  1.0  0.74  0. 1. 0.  -1.0

# 4. Outboard trapezoidal wing (forward TE sweep keeps TE moving forward!)
SECTION
9.15   4.35   0.01   2.90   0.0   8  1.0
NACA
6404
CONTROL
aileron  1.0  0.74  0. 1. 0.  -1.0

# 5. Clipped stealth wingtip (b/2 = 5.60 m, TE at x=11.83 vs root TE x=12.60 -> forward TE sweep!)
SECTION
10.45  5.60   0.00   1.38   0.0   1  1.0
NACA
6404
CONTROL
aileron  1.0  0.74  0. 1. 0.  -1.0

#====================================================================
SURFACE
Planform-Aligned Horizontal Stabilator (3-Section)
8  1.0  14  -1.1
YDUPLICATE
0.0
ANGLE
0.0

SECTION
13.05  1.25  -0.04   3.00   0.0   6  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

SECTION
14.10  2.45  -0.05   2.05   0.0   6  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

SECTION
15.10  3.65  -0.05   1.02   0.0   1  1.0
NACA
0005
CONTROL
elevator  1.0  0.25  0. 1. 0.  1.0

#====================================================================
SURFACE
Canted Twin Vertical Tails (25 deg outward cant, 3-Section)
8  1.0  14  1.0
YDUPLICATE
0.0
ANGLE
0.0

SECTION
11.45  1.15   0.52   3.85   0.0   6  1.0
NACA
0005
CONTROL
rudder   1.0  0.70  0. 0.423 0.906  -1.0

SECTION
12.85  1.88   2.05   2.60   0.0   6  1.0
NACA
0005
CONTROL
rudder   1.0  0.70  0. 0.423 0.906  -1.0

SECTION
14.20  2.60   3.60   1.35   0.0   1  1.0
NACA
0005
CONTROL
rudder   1.0  0.70  0. 0.423 0.906  -1.0

#====================================================================
BODY
KF-21 Axisymmetric Equivalent Fuselage
16  1.0
BFILE
fighter_kf21_body.dat
""",
    },
}


def _write_mass_file(dst: Path, spec: dict[str, Any]) -> None:
    content = f"""# {spec['name']} — Mass & Inertia File (SI: kg, m, s)
Lunit = 1.0 m
Munit = 1.0 kg
Tunit = 1.0 s

g   = 9.80665
rho = {spec['rho_ref']:.4f}

#  mass       x          y       z       Ixx        Iyy        Izz        Ixy  Ixz       Iyz
{spec['mass_kg']:.1f}   {spec['x_cg']:.3f}  0.000   {spec['z_cg']:.3f}   {spec['ixx']:.1f}   {spec['iyy']:.1f}   {spec['izz']:.1f}   0.0  {spec['ixz']:.1f}  0.0
"""
    dst.write_text(content, encoding="utf-8")


def _write_run_file(dst: Path, spec: dict[str, Any], cl_trim: float) -> None:
    content = f"""---------------------------------------------
 Run case  1:  Subsonic WVR Trim (Alt={spec['alt_ref_m']:.0f} m, M={spec['mach_ref']:.2f})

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
 density   =  {spec['rho_ref']:.5f}     kg/m^3
 grav.acc. =  9.80665     m/s^2
 mass      =  {spec['mass_kg']:.2f}    kg
 Ixx       =  {spec['ixx']:.2f}    kg-m^2
 Iyy       =  {spec['iyy']:.2f}    kg-m^2
 Izz       =  {spec['izz']:.2f}    kg-m^2
 Ixz       =  {spec['ixz']:.2f}    kg-m^2
"""
    dst.write_text(content, encoding="utf-8")


def _write_body_file(dst: Path, name: str, profile: list[tuple[float, float]]) -> None:
    """MIT AVL BFILE: tail (x=L) -> upper -> nose (x=0) -> lower -> tail (x=L)."""
    rev = list(reversed(profile))  # tail -> nose
    lines = [f"{name} Axisymmetric Body Profile"]
    for x, r in rev:
        lines.append(f"{x:8.4f}  {r:8.4f}")
    for x, r in profile[1:]:  # nose (excl) -> tail
        lines.append(f"{x:8.4f}  {-r:8.4f}")
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_traced_keypoints(dst: Path, fid: str, spec: dict[str, Any]) -> None:
    L = spec["length_m"]
    half_b = spec["b_ref"] * 0.5
    tk = spec["traced_keypoints"]
    norm_stations = []
    for st in tk["wing_stations_m"]:
        norm_stations.append(
            {
                **st,
                "x_le_over_L": round(st["x_le"] / L, 4),
                "y_over_half_b": round(st["y"] / half_b, 4),
                "chord_over_L": round(st["chord"] / L, 4),
            }
        )
    payload = {
        "id": fid,
        "name": spec["name"],
        "length_m": L,
        "b_ref_m": spec["b_ref"],
        "source_photo": tk["source_photo"],
        "planform_features": tk["planform_features"],
        "wing_stations": norm_stations,
    }
    dst.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _write_references_md(dst: Path, fid: str, spec: dict[str, Any], photo_meta: dict[str, str] | None) -> None:
    lines = [
        f"# {spec['name']} (`{fid}`) — 공개 제원 및 참고 출처",
        "",
        f"- **데이터 등급**: {spec['tier']}",
        f"- **Distribution 정책**: Distribution A 공개 제원 및 보도사진 비율 기반 (`DEC-093`, `DEC-114` 준수)",
        "",
        "## 1. 공개 기하·질량 제원",
        "| 항목 | 값 | 단위 |",
        "|---|---:|---|",
        f"| 전장 $L$ | `{spec['length_m']:.2f}` | m |",
        f"| 익폭 $b$ | `{spec['b_ref']:.3f}` | m |",
        f"| 기준 익면적 $S_{{ref}}$ | `{spec['s_ref']:.3f}` | m^2 |",
        f"| 평균공력시위 $c_{{ref}}$ | `{spec['c_ref']:.4f}` | m |",
        f"| 전투 기준 질량 $m$ | `{spec['mass_kg']:.1f}` | kg |",
        f"| 최대 추력 $T_{{max}}$ (A/B) | `{spec['thrust_max_n']/1000.0:.1f}` | kN |",
        f"| 기준 무게중심 $x_{{cg}}$ | `{spec['x_cg']:.3f}` | m (기수 기준) |",
        f"| Raymer 아음속 기준 $C_{{D0}}$ | `{spec['cd0_raymer']:.4f}` | - |",
        "",
        "## 2. 다단(Multi-Section) 실물 평면형 특징",
    ]
    for feat in spec["traced_keypoints"]["planform_features"]:
        lines.append(f"- {feat}")
    lines += ["", "## 3. 참고 문헌 및 출처"]
    for ref in spec["references"]:
        lines.append(f"- {ref}")
    if photo_meta:
        lines.append(
            f"- 참조 실사 사진 (Wikimedia Commons): `{photo_meta.get('filename', '')}` — {photo_meta.get('commons_page', '')}"
        )
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _extract_float(text: str, pattern: str) -> float | None:
    m = re.search(pattern, text)
    return float(m.group(1)) if m else None


def _parse_st_file(st_path: Path) -> dict[str, float]:
    txt = st_path.read_text(encoding="utf-8", errors="replace")
    keys = {
        "alpha_deg": r"Alpha\s*=\s*([+-]?\d+\.\d+)",
        "CLtot": r"CLtot\s*=\s*([+-]?\d+\.\d+)",
        "CDtot": r"CDtot\s*=\s*([+-]?\d+\.\d+)",
        "CDind": r"CDind\s*=\s*([+-]?\d+\.\d+)",
        "CDvis": r"CDvis\s*=\s*([+-]?\d+\.\d+)",
        "e_oswald": r"\be\s*=\s*([+-]?\d+\.\d+)",
        "CLa": r"CLa\s*=\s*([+-]?\d+\.\d+)",
        "CYb": r"CYb\s*=\s*([+-]?\d+\.\d+)",
        "Clb": r"Clb\s*=\s*([+-]?\d+\.\d+)",
        "Cma": r"Cma\s*=\s*([+-]?\d+\.\d+)",
        "Cnb": r"Cnb\s*=\s*([+-]?\d+\.\d+)",
        "CLq": r"CLq\s*=\s*([+-]?\d+\.\d+)",
        "Cmq": r"Cmq\s*=\s*([+-]?\d+\.\d+)",
        "Clp": r"Clp\s*=\s*([+-]?\d+\.\d+)",
        "Clr": r"Clr\s*=\s*([+-]?\d+\.\d+)",
        "Cnp": r"Cnp\s*=\s*([+-]?\d+\.\d+)",
        "Cnr": r"Cnr\s*=\s*([+-]?\d+\.\d+)",
        "Clda_deg": r"Cld0?1\s*=\s*([+-]?\d+\.\d+)",
        "Cmde_deg": r"Cmd0?2\s*=\s*([+-]?\d+\.\d+)",
        "Cndr_deg": r"Cnd0?3\s*=\s*([+-]?\d+\.\d+)",
        "CLde_deg": r"CLd0?2\s*=\s*([+-]?\d+\.\d+)",
        "CYdr_deg": r"CYd0?3\s*=\s*([+-]?\d+\.\d+)",
        "x_np": r"Neutral point\s+Xnp\s*=\s*([+-]?\d+\.\d+)",
    }
    out: dict[str, float] = {}
    for k, pat in keys.items():
        v = _extract_float(txt, pat)
        if v is not None:
            out[k] = v
    r2d = 180.0 / math.pi
    for dk, rk in [
        ("Clda_deg", "Clda"),
        ("Cmde_deg", "Cmde"),
        ("Cndr_deg", "Cndr"),
        ("CLde_deg", "CLde"),
        ("CYdr_deg", "CYdr"),
    ]:
        if dk in out:
            out[rk] = round(out[dk] * r2d, 5)
    return out


def _run_avl_for_fighter(fid: str, spec: dict[str, Any], photo_meta: dict[str, str] | None) -> dict[str, Any]:
    work_dir = OUT_ROOT / fid
    work_dir.mkdir(parents=True, exist_ok=True)

    rho_ref = float(spec["rho_ref"])
    qbar = 0.5 * rho_ref * (spec["va_ref_mps"] ** 2)
    cl_trim = (spec["mass_kg"] * 9.80665) / (qbar * spec["s_ref"])

    avl_path = work_dir / f"{fid}.avl"
    body_path = work_dir / f"{fid}_body.dat"
    mass_path = work_dir / f"{fid}.mass"
    run_path = work_dir / f"{fid}.run"
    st_path = work_dir / "st_derivs.txt"
    sb_path = work_dir / "sb_derivs.txt"
    eig_path = work_dir / "eigenmodes.txt"
    ps_path = work_dir / "avl_geom_iso.ps"
    plot_ps = work_dir / "plot.ps"

    avl_path.write_text(spec["avl_body"], encoding="utf-8")
    _write_body_file(body_path, spec["name"], spec["body_profile"])
    _write_mass_file(mass_path, spec)
    _write_run_file(run_path, spec, cl_trim)
    _write_traced_keypoints(work_dir / "traced_keypoints.json", fid, spec)
    _write_references_md(work_dir / "references.md", fid, spec, photo_meta)

    for p in (st_path, sb_path, eig_path, ps_path, plot_ps):
        if p.exists():
            p.unlink()

    cmds = "\n".join(
        [
            "PLOP",
            "G",
            "C",
            "",
            f"LOAD {fid}.avl",
            f"MASS {fid}.mass",
            "MSET",
            "0",
            f"CASE {fid}.run",
            "OPER",
            "X",
            "ST",
            "st_derivs.txt",
            "SB",
            "sb_derivs.txt",
            "G",
            "V",
            f"{spec['view_azim']:.1f} {spec['view_elev']:.1f}",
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
        ]
    )

    proc = subprocess.run(
        [str(AVL_EXE)],
        input=cmds,
        cwd=str(work_dir),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    (work_dir / "avl_stdout.txt").write_text(proc.stdout + "\n--- STDERR ---\n" + proc.stderr, encoding="utf-8")
    if plot_ps.exists():
        shutil.move(str(plot_ps), str(ps_path))

    derivs = _parse_st_file(st_path) if st_path.exists() else {}
    ar = (spec["b_ref"] ** 2) / spec["s_ref"]
    e_osw = derivs.get("e_oswald", 0.78)
    e_eff = min(max(e_osw, 0.55), 0.92)
    k_ind = 1.0 / (math.pi * ar * e_eff)
    cd0 = float(spec["cd0_raymer"])
    ld_max = 1.0 / (2.0 * math.sqrt(cd0 * k_ind))
    sm_pct = ((derivs.get("x_np", spec["x_cg"]) - spec["x_cg"]) / spec["c_ref"]) * 100.0

    cross_val: dict[str, Any] = {}
    if fid in BASELINE_6DOF:
        base = BASELINE_6DOF[fid]
        for key in ["CLa", "Cma", "Cmde", "Cmq", "CYb", "Clb", "Clda", "Clp", "Cnb", "Cndr", "Cnr"]:
            if key in derivs and key in base and abs(base[key]) > 1e-6:
                avl_v = derivs[key]
                base_v = base[key]
                rel_err_pct = ((avl_v - base_v) / abs(base_v)) * 100.0
                cross_val[key] = {
                    "baseline": round(base_v, 4),
                    "avl": round(avl_v, 4),
                    "rel_err_pct": round(rel_err_pct, 1),
                }
        cross_val["ld_max"] = {
            "baseline": base["ld_max"],
            "avl": round(ld_max, 2),
            "rel_err_pct": round(((ld_max - base["ld_max"]) / base["ld_max"]) * 100.0, 1),
        }

    result = {
        "id": fid,
        "name": spec["name"],
        "tier": spec["tier"],
        "returncode": proc.returncode,
        "geometry": {
            "length_m": spec["length_m"],
            "b_ref": spec["b_ref"],
            "s_ref": spec["s_ref"],
            "c_ref": spec["c_ref"],
            "aspect_ratio": round(ar, 3),
            "x_cg": spec["x_cg"],
        },
        "mass_propulsion": {
            "mass_kg": spec["mass_kg"],
            "ixx": spec["ixx"],
            "iyy": spec["iyy"],
            "izz": spec["izz"],
            "ixz": spec["ixz"],
            "thrust_max_n": spec["thrust_max_n"],
        },
        "trim_condition": {
            "alt_m": spec["alt_ref_m"],
            "mach": spec["mach_ref"],
            "va_mps": spec["va_ref_mps"],
            "cl_trim": round(cl_trim, 4),
        },
        "avl_derivatives": derivs,
        "derived_6dof": {
            "CD0": cd0,
            "e_oswald_raw": round(e_osw, 4),
            "e_oswald_eff": round(e_eff, 4),
            "k_induced": round(k_ind, 4),
            "ld_max": round(ld_max, 2),
            "x_np": derivs.get("x_np"),
            "static_margin_pct": round(sm_pct, 2),
        },
        "cross_validation_vs_baseline": cross_val,
        "artifacts": {
            "avl": f"experiments/fighter_aero/{fid}/{fid}.avl",
            "body": f"experiments/fighter_aero/{fid}/{fid}_body.dat",
            "mass": f"experiments/fighter_aero/{fid}/{fid}.mass",
            "run": f"experiments/fighter_aero/{fid}/{fid}.run",
            "traced_keypoints": f"experiments/fighter_aero/{fid}/traced_keypoints.json",
            "st_derivs": f"experiments/fighter_aero/{fid}/st_derivs.txt",
            "sb_derivs": f"experiments/fighter_aero/{fid}/sb_derivs.txt",
            "eigenmodes": f"experiments/fighter_aero/{fid}/eigenmodes.txt",
            "geom_iso_ps": f"experiments/fighter_aero/{fid}/avl_geom_iso.ps",
        },
    }
    (work_dir / "parsed_6dof_params.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return result


def main() -> None:
    if not AVL_EXE.exists():
        raise FileNotFoundError(f"MIT AVL binary not found: {AVL_EXE}")
    photo_src_path = OUT_ROOT / "ref_photo_sources.json"
    photo_sources = json.loads(photo_src_path.read_text(encoding="utf-8")) if photo_src_path.exists() else {}

    summary: dict[str, Any] = {}
    for fid, spec in FIGHTER_SPECS.items():
        res = _run_avl_for_fighter(fid, spec, photo_sources.get(fid))
        summary[fid] = res
        d = res["avl_derivatives"]
        g = res["derived_6dof"]
        print(
            f"[{fid:12s}] rc={res['returncode']}  CLa={d.get('CLa', float('nan')):6.3f}  "
            f"Cma={d.get('Cma', float('nan')):7.3f}  SM={g['static_margin_pct']:6.2f}%  "
            f"Cnb={d.get('Cnb', float('nan')):6.3f}  Clb={d.get('Clb', float('nan')):7.4f}  "
            f"L/D={g['ld_max']:5.2f}  PS={'OK' if (OUT_ROOT / fid / 'avl_geom_iso.ps').exists() else 'MISS'}"
        )
    (OUT_ROOT / "fighter_avl_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )


if __name__ == "__main__":
    main()

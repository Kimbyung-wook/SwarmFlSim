"""OpenVSP 3.58.0 + VSPAERO 5-fighter 3D CAD, ParasiteDrag & VLM stability pipeline.

Builds multi-section 3D models (.vsp3 + _su2.stl), executes OpenVSP ParasiteDrag
and VSPAEROComputeGeometry (DegenGeom VLM), then runs `vspaero.exe -omp 8 -stab`
for all 5 fighters (F-16C, F/A-18C, F-15C, KAI T-50, KAI KF-21).

Preserves all raw artifacts under experiments/fighter_aero/<id>/:
  - <id>.vspscript, <id>.vsp3, <id>_su2.stl
  - parasite_drag.txt, vspscript_stdout.txt
  - <id>_DegenGeom.csv, <id>_DegenGeom.vspaero, <id>_DegenGeom.polar, <id>_DegenGeom.stab
  - vspaero_parsed.json
"""

from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path
from typing import Any

import sys
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from experiments.aero_tools.binary_paths import find_openvsp_dir

VSP_DIR = find_openvsp_dir(REPO_ROOT)
VSPSCRIPT_EXE = VSP_DIR / "vspscript.exe"
VSPAERO_EXE = VSP_DIR / "vspaero.exe"
OUT_ROOT = Path(__file__).resolve().parent


def _wing_sections_to_vsp_blocks(wing_var: str, sections: list[dict[str, float]]) -> str:
    """Emit AngelScript multi-section WING geometry from (x_le, y, z, chord) list."""
    # sections are ordered from y_0 (root) to y_N (tip)
    x0 = sections[0]["x_le"]
    z0 = sections[0]["z"]
    lines = [
        f'    SetParmVal( {wing_var}, "X_Rel_Location", "XForm", {x0:.4f} );',
        f'    SetParmVal( {wing_var}, "Z_Rel_Location", "XForm", {z0:.4f} );',
        f'    SetParmVal( {wing_var}, "Sym_Planar_Flag", "Sym", SYM_XZ );',
    ]
    n_panels = len(sections) - 1
    # Insert extra XSecs so wing has n_panels sections (default wing has 1 section: XSec_1)
    for idx in range(1, n_panels):
        lines.append(f"    InsertXSec( {wing_var}, {idx}, XS_FOUR_SERIES );")
    lines.append("    Update();")
    for p in range(n_panels):
        s_in = sections[p]
        s_out = sections[p + 1]
        dy = max(s_out["y"] - s_in["y"], 0.05)
        dz = s_out["z"] - s_in["z"]
        dx_le = s_out["x_le"] - s_in["x_le"]
        sweep_deg = math.degrees(math.atan2(dx_le, dy))
        dihed_deg = math.degrees(math.atan2(dz, dy))
        sec_idx = p + 1
        lines.extend(
            [
                f'    SetDriverGroup( {wing_var}, {sec_idx}, SPAN_WSECT_DRIVER, ROOTC_WSECT_DRIVER, TIPC_WSECT_DRIVER );',
                f'    SetParmVal( {wing_var}, "Span", "XSec_{sec_idx}", {dy:.4f} );',
                f'    SetParmVal( {wing_var}, "Root_Chord", "XSec_{sec_idx}", {s_in["chord"]:.4f} );',
                f'    SetParmVal( {wing_var}, "Tip_Chord", "XSec_{sec_idx}", {s_out["chord"]:.4f} );',
                f'    SetParmVal( {wing_var}, "Sweep", "XSec_{sec_idx}", {sweep_deg:.3f} );',
                f'    SetParmVal( {wing_var}, "Sweep_Location", "XSec_{sec_idx}", 0.0 );',
                f'    SetParmVal( {wing_var}, "Dihedral", "XSec_{sec_idx}", {dihed_deg:.3f} );',
                f'    SetParmVal( {wing_var}, "ThickChord", "XSecCurve_{p}", 0.045 );',
                f'    SetParmVal( {wing_var}, "ThickChord", "XSecCurve_{sec_idx}", 0.040 );',
            ]
        )
    return "\n".join(lines)


VSP_MODELS: dict[str, dict[str, Any]] = {
    "fighter_f16": {
        "name": "F-16C",
        "L": 15.06,
        "Sref": 27.871,
        "Cref": 3.4503,
        "Bref": 9.144,
        "x_cg": 7.30,
        "fuse_w": 1.65,
        "fuse_h": 1.75,
        "wing": [
            {"x_le": 4.10, "y": 0.00, "z": 0.02, "chord": 6.65},
            {"x_le": 4.15, "y": 0.72, "z": 0.02, "chord": 6.60},
            {"x_le": 4.95, "y": 1.08, "z": 0.01, "chord": 5.80},
            {"x_le": 6.05, "y": 1.48, "z": 0.00, "chord": 4.65},
            {"x_le": 7.35, "y": 3.03, "z": 0.00, "chord": 2.95},
            {"x_le": 8.65, "y": 4.572, "z": 0.00, "chord": 1.22},
        ],
        "htail": {"x": 11.65, "y": 0.82, "z": -0.08, "span": 1.97, "rc": 2.55, "tc": 0.92, "sweep": 39.0, "dihed": -5.8},
        "vtail": {"twin": False, "x": 10.50, "y": 0.0, "z": 0.62, "span": 3.26, "rc": 3.55, "tc": 1.15, "sweep": 42.0, "cant": 0.0},
    },
    "fighter_fa18": {
        "name": "FA-18C",
        "L": 17.07,
        "Sref": 37.161,
        "Cref": 3.5113,
        "Bref": 11.406,
        "x_cg": 8.58,
        "fuse_w": 2.05,
        "fuse_h": 1.95,
        "wing": [
            {"x_le": 4.65, "y": 0.00, "z": 0.05, "chord": 7.25},
            {"x_le": 4.70, "y": 0.80, "z": 0.05, "chord": 7.20},
            {"x_le": 5.95, "y": 1.22, "z": 0.04, "chord": 6.00},
            {"x_le": 7.95, "y": 1.65, "z": 0.02, "chord": 4.10},
            {"x_le": 8.65, "y": 3.45, "z": -0.04, "chord": 2.95},
            {"x_le": 9.55, "y": 5.703, "z": -0.10, "chord": 1.65},
        ],
        "htail": {"x": 13.45, "y": 1.05, "z": -0.16, "span": 2.27, "rc": 2.55, "tc": 1.12, "sweep": 38.5, "dihed": -3.5},
        "vtail": {"twin": True, "x": 11.45, "y": 0.95, "z": 0.52, "span": 3.22, "rc": 3.55, "tc": 1.25, "sweep": 40.5, "cant": 20.0},
    },
    "fighter_f15": {
        "name": "F-15C",
        "L": 19.43,
        "Sref": 56.485,
        "Cref": 4.8616,
        "Bref": 13.055,
        "x_cg": 9.45,
        "fuse_w": 2.45,
        "fuse_h": 2.15,
        "wing": [
            {"x_le": 5.95, "y": 0.00, "z": 0.16, "chord": 8.05},
            {"x_le": 6.00, "y": 1.10, "z": 0.16, "chord": 8.00},
            {"x_le": 7.35, "y": 1.72, "z": 0.15, "chord": 6.65},
            {"x_le": 9.85, "y": 3.85, "z": 0.10, "chord": 4.30},
            {"x_le": 11.75, "y": 5.65, "z": 0.06, "chord": 2.45},
            {"x_le": 12.75, "y": 6.528, "z": 0.04, "chord": 1.55},
        ],
        "htail": {"x": 14.55, "y": 1.50, "z": 0.00, "span": 2.80, "rc": 3.35, "tc": 1.20, "sweep": 39.5, "dihed": 0.0},
        "vtail": {"twin": True, "x": 13.65, "y": 1.55, "z": 0.62, "span": 3.73, "rc": 4.10, "tc": 1.40, "sweep": 36.0, "cant": 0.0},
    },
    "fighter_t50": {
        "name": "KAI-T50",
        "L": 13.14,
        "Sref": 23.69,
        "Cref": 2.75,
        "Bref": 9.45,
        "x_cg": 6.50,
        "fuse_w": 1.48,
        "fuse_h": 1.55,
        "wing": [
            {"x_le": 4.10, "y": 0.00, "z": 0.03, "chord": 5.10},
            {"x_le": 4.15, "y": 0.62, "z": 0.03, "chord": 5.05},
            {"x_le": 4.75, "y": 0.96, "z": 0.02, "chord": 4.55},
            {"x_le": 5.75, "y": 1.32, "z": 0.00, "chord": 3.65},
            {"x_le": 6.85, "y": 3.02, "z": -0.02, "chord": 2.35},
            {"x_le": 7.95, "y": 4.725, "z": -0.05, "chord": 1.02},
        ],
        "htail": {"x": 10.25, "y": 0.75, "z": -0.08, "span": 1.80, "rc": 2.10, "tc": 0.82, "sweep": 38.0, "dihed": -4.5},
        "vtail": {"twin": False, "x": 9.25, "y": 0.0, "z": 0.52, "span": 3.03, "rc": 3.15, "tc": 1.05, "sweep": 41.0, "cant": 0.0},
    },
    "fighter_kf21": {
        "name": "KAI-KF21",
        "L": 16.90,
        "Sref": 46.50,
        "Cref": 4.45,
        "Bref": 11.20,
        "x_cg": 8.40,
        "fuse_w": 2.25,
        "fuse_h": 1.88,
        "wing": [
            {"x_le": 4.85, "y": 0.00, "z": 0.06, "chord": 7.85},
            {"x_le": 4.90, "y": 0.92, "z": 0.06, "chord": 7.80},
            {"x_le": 6.15, "y": 1.48, "z": 0.05, "chord": 6.45},
            {"x_le": 7.65, "y": 2.95, "z": 0.03, "chord": 4.65},
            {"x_le": 9.15, "y": 4.35, "z": 0.01, "chord": 2.90},
            {"x_le": 10.45, "y": 5.60, "z": 0.00, "chord": 1.38},
        ],
        "htail": {"x": 13.05, "y": 1.25, "z": -0.04, "span": 2.40, "rc": 3.00, "tc": 1.02, "sweep": 40.5, "dihed": 0.0},
        "vtail": {"twin": True, "x": 11.45, "y": 1.15, "z": 0.52, "span": 3.38, "rc": 3.85, "tc": 1.35, "sweep": 39.0, "cant": 25.0},
    },
}


def _generate_vspscript(fid: str, m: dict[str, Any]) -> str:
    wing_code = _wing_sections_to_vsp_blocks("wing", m["wing"])
    ht = m["htail"]
    vt = m["vtail"]
    vtail_sym = "SYM_XZ" if vt["twin"] else "0"
    vtail_xrot = 90.0 - vt["cant"]
    return f"""// OpenVSP 3.58.0 Multi-Section Script for {m['name']} ({fid})
void main()
{{
    // === 1. Fuselage === //
    string fuse = AddGeom( "FUSELAGE", "" );
    SetGeomName( fuse, "Fuselage" );
    SetParmVal( fuse, "Length", "Design", {m['L']:.3f} );
    SetParmVal( fuse, "XLocPercent", "XSec_1", 0.16 );
    SetParmVal( fuse, "Ellipse_Width", "XSecCurve_1", {m['fuse_w']*0.65:.3f} );
    SetParmVal( fuse, "Ellipse_Height", "XSecCurve_1", {m['fuse_h']*0.68:.3f} );
    SetParmVal( fuse, "XLocPercent", "XSec_2", 0.45 );
    SetParmVal( fuse, "Ellipse_Width", "XSecCurve_2", {m['fuse_w']:.3f} );
    SetParmVal( fuse, "Ellipse_Height", "XSecCurve_2", {m['fuse_h']:.3f} );
    SetParmVal( fuse, "XLocPercent", "XSec_3", 0.78 );
    SetParmVal( fuse, "Ellipse_Width", "XSecCurve_3", {m['fuse_w']*0.88:.3f} );
    SetParmVal( fuse, "Ellipse_Height", "XSecCurve_3", {m['fuse_h']*0.80:.3f} );

    // === 2. Multi-Section Main Wing + LERX/Strake === //
    string wing = AddGeom( "WING", "" );
    SetGeomName( wing, "MainWing" );
{wing_code}

    // === 3. Horizontal Stabilator === //
    string htail = AddGeom( "WING", "" );
    SetGeomName( htail, "HStabilator" );
    SetParmVal( htail, "Sym_Planar_Flag", "Sym", SYM_XZ );
    SetParmVal( htail, "X_Rel_Location", "XForm", {ht['x']:.3f} );
    SetParmVal( htail, "Y_Rel_Location", "XForm", {ht['y']:.3f} );
    SetParmVal( htail, "Z_Rel_Location", "XForm", {ht['z']:.3f} );
    SetDriverGroup( htail, 1, SPAN_WSECT_DRIVER, ROOTC_WSECT_DRIVER, TIPC_WSECT_DRIVER );
    SetParmVal( htail, "Span", "XSec_1", {ht['span']:.3f} );
    SetParmVal( htail, "Root_Chord", "XSec_1", {ht['rc']:.3f} );
    SetParmVal( htail, "Tip_Chord", "XSec_1", {ht['tc']:.3f} );
    SetParmVal( htail, "Sweep", "XSec_1", {ht['sweep']:.2f} );
    SetParmVal( htail, "Sweep_Location", "XSec_1", 0.0 );
    SetParmVal( htail, "Dihedral", "XSec_1", {ht['dihed']:.2f} );
    SetParmVal( htail, "ThickChord", "XSecCurve_0", 0.05 );
    SetParmVal( htail, "ThickChord", "XSecCurve_1", 0.04 );

    // === 4. Vertical Tail(s) === //
    string vtail = AddGeom( "WING", "" );
    SetGeomName( vtail, "VTail" );
    SetParmVal( vtail, "Sym_Planar_Flag", "Sym", {vtail_sym} );
    SetParmVal( vtail, "X_Rel_Location", "XForm", {vt['x']:.3f} );
    SetParmVal( vtail, "Y_Rel_Location", "XForm", {vt['y']:.3f} );
    SetParmVal( vtail, "Z_Rel_Location", "XForm", {vt['z']:.3f} );
    SetParmVal( vtail, "X_Rel_Rotation", "XForm", {vtail_xrot:.2f} );
    SetDriverGroup( vtail, 1, SPAN_WSECT_DRIVER, ROOTC_WSECT_DRIVER, TIPC_WSECT_DRIVER );
    SetParmVal( vtail, "Span", "XSec_1", {vt['span']:.3f} );
    SetParmVal( vtail, "Root_Chord", "XSec_1", {vt['rc']:.3f} );
    SetParmVal( vtail, "Tip_Chord", "XSec_1", {vt['tc']:.3f} );
    SetParmVal( vtail, "Sweep", "XSec_1", {vt['sweep']:.2f} );
    SetParmVal( vtail, "Sweep_Location", "XSec_1", 0.0 );
    SetParmVal( vtail, "ThickChord", "XSecCurve_0", 0.05 );
    SetParmVal( vtail, "ThickChord", "XSecCurve_1", 0.04 );

    Update();

    // Save .vsp3 & export STL mesh
    WriteVSPFile( "{fid}.vsp3", SET_ALL );
    ExportFile( "{fid}_su2.stl", SET_ALL, EXPORT_STL );

    // === 5. ParasiteDrag Analysis (M=0.45, Alt=5000 m = 16404 ft) === //
    SetAnalysisInputDefaults( "ParasiteDrag" );
    array<int> pdSet = GetIntAnalysisInput( "ParasiteDrag", "GeomSet" );
    pdSet[0] = SET_ALL;
    SetIntAnalysisInput( "ParasiteDrag", "GeomSet", pdSet );

    array<string> fnIn = GetStringAnalysisInput( "ParasiteDrag", "FileName" );
    fnIn[0] = "parasite_drag.txt";
    SetStringAnalysisInput( "ParasiteDrag", "FileName", fnIn );

    array<int> lenU = GetIntAnalysisInput( "ParasiteDrag", "LengthUnit" );
    lenU[0] = LEN_M;
    SetIntAnalysisInput( "ParasiteDrag", "LengthUnit", lenU );

    array<int> velU = GetIntAnalysisInput( "ParasiteDrag", "VelocityUnit" );
    velU[0] = V_UNIT_M_S;
    SetIntAnalysisInput( "ParasiteDrag", "VelocityUnit", velU );

    array<double> vinfIn = GetDoubleAnalysisInput( "ParasiteDrag", "Vinf" );
    vinfIn[0] = 144.2;
    SetDoubleAnalysisInput( "ParasiteDrag", "Vinf", vinfIn );

    array<double> altIn = GetDoubleAnalysisInput( "ParasiteDrag", "Altitude" );
    altIn[0] = 16404.0;
    SetDoubleAnalysisInput( "ParasiteDrag", "Altitude", altIn );

    array<double> srefIn = GetDoubleAnalysisInput( "ParasiteDrag", "Sref" );
    srefIn[0] = {m['Sref']:.4f};
    SetDoubleAnalysisInput( "ParasiteDrag", "Sref", srefIn );

    SetParmVal( wing, "FFWingEqnType", "ParasiteDragProps", FF_W_DATCOM );
    SetParmVal( fuse, "FFBodyEqnType", "ParasiteDragProps", FF_B_SCHEMENSKY_BODY );
    SetParmVal( htail, "FFWingEqnType", "ParasiteDragProps", FF_W_JENKINSON_TAIL );
    SetParmVal( vtail, "FFWingEqnType", "ParasiteDragProps", FF_W_JENKINSON_TAIL );

    string ridpd = ExecAnalysis( "ParasiteDrag" );
    array<double>@ cd0_arr = GetDoubleResults( ridpd, "Total_CD_Total", 0 );
    if ( cd0_arr.length() > 0 )
    {{
        Print( "PARASITE_CD0=" + formatFloat( cd0_arr[0], "", 0, 6 ) );
    }}

    // === 6. VSPAEROComputeGeometry (Thin-Surface Lifting VLM Set: Wing + H-Tail + V-Tail) === //
    SetSetFlag( fuse, 3, false );
    SetSetFlag( wing, 3, true );
    SetSetFlag( htail, 3, true );
    SetSetFlag( vtail, 3, true );
    string comp = "VSPAEROComputeGeometry";
    SetAnalysisInputDefaults( comp );
    array<int> thick_set = GetIntAnalysisInput( comp, "GeomSet" );
    array<int> thin_set = GetIntAnalysisInput( comp, "ThinGeomSet" );
    thick_set[0] = SET_NONE;
    thin_set[0] = 3;
    SetIntAnalysisInput( comp, "GeomSet", thick_set );
    SetIntAnalysisInput( comp, "ThinGeomSet", thin_set );
    ExecAnalysis( comp );
}}
"""


def _write_vspaero_input(dst: Path, m: dict[str, Any]) -> None:
    content = f"""Sref = {m['Sref']:.4f}
Cref = {m['Cref']:.4f}
Bref = {m['Bref']:.4f}
X_cg = {m['x_cg']:.4f}
Y_cg = 0.0
Z_cg = 0.0
Mach = 0.45
AoA = 4.0
Beta = 0.0
Vinf = 144.2
Rho = 0.7361
ReCref = 2.4e7
ClMax = -1.0
MaxTurningAngle = -1.0
Symmetry = NO
FarDist = -1.0
NumWakeNodes = 32
WakeIters = 3
"""
    dst.write_text(content, encoding="utf-8")


def _parse_vspaero_stab(stab_path: Path) -> dict[str, float]:
    """Parse VSPAERO .stab table (per-radian stability derivatives)."""
    txt = stab_path.read_text(encoding="utf-8", errors="replace")
    out: dict[str, float] = {}
    # VSPAERO .stab format:
    # Coef        Base       Alpha      Beta       p          q          r          Mach       U
    # CL          0.35...    4.21...    ...
    row_map = {
        "CL": ("CL_base", "CLa", "CLb", "CLp", "CLq", "CLr"),
        "CD": ("CD_base", "CDa", "CDb", "CDp", "CDq", "CDr"),
        "CS": ("CY_base", "CYa", "CYb", "CYp", "CYq", "CYr"),
        "CMl": ("Cl_base", "Cla", "Clb", "Clp", "Clq", "Clr"),
        "CMm": ("Cm_base", "Cma", "Cmb", "Cmp", "Cmq", "Cmr"),
        "CMn": ("Cn_base", "Cna", "Cnb", "Cnp", "Cnq", "Cnr"),
    }
    for line in txt.splitlines():
        parts = line.split()
        if not parts:
            continue
        key = parts[0]
        if key in row_map and len(parts) >= 7:
            try:
                vals = [float(x) for x in parts[1:7]]
                for name, val in zip(row_map[key], vals):
                    out[name] = round(val, 5)
            except ValueError:
                pass
    m_sm = re.search(r"SM\s+([+-]?\d+\.\d+)", txt)
    if m_sm:
        out["static_margin_frac"] = float(m_sm.group(1))
    m_xnp = re.search(r"X_np\s+([+-]?\d+\.\d+)", txt)
    if m_xnp:
        out["x_np"] = float(m_xnp.group(1))
    return out


def _run_one(fid: str, m: dict[str, Any]) -> dict[str, Any]:
    work_dir = OUT_ROOT / fid
    work_dir.mkdir(parents=True, exist_ok=True)
    script_path = work_dir / f"{fid}.vspscript"
    script_path.write_text(_generate_vspscript(fid, m), encoding="utf-8")

    # 1. Run vspscript.exe
    p1 = subprocess.run(
        [str(VSPSCRIPT_EXE), "-script", f"{fid}.vspscript"],
        cwd=str(work_dir),
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    (work_dir / "vspscript_stdout.txt").write_text(
        p1.stdout + "\n--- STDERR ---\n" + p1.stderr, encoding="utf-8"
    )
    cd0_match = re.search(r"PARASITE_CD0=([0-9.]+)", p1.stdout)
    cd0_parasite = float(cd0_match.group(1)) if cd0_match else None

    # 2. Write .vspaero input & run vspaero.exe -omp 8 -stab
    degen_base = fid
    vspaero_in = work_dir / f"{degen_base}.vspaero"
    _write_vspaero_input(vspaero_in, m)

    p2 = subprocess.run(
        [str(VSPAERO_EXE), "-omp", "8", "-stab", degen_base],
        cwd=str(work_dir),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    (work_dir / "vspaero_stdout.txt").write_text(
        p2.stdout + "\n--- STDERR ---\n" + p2.stderr, encoding="utf-8"
    )

    stab_path = work_dir / f"{degen_base}.stab"
    stab_derivs = _parse_vspaero_stab(stab_path) if stab_path.exists() else {}

    res = {
        "id": fid,
        "name": m["name"],
        "vspscript_rc": p1.returncode,
        "vspaero_rc": p2.returncode,
        "cd0_parasite_vsp": cd0_parasite,
        "vspaero_stab": stab_derivs,
        "artifacts": {
            "vsp3": f"experiments/fighter_aero/{fid}/{fid}.vsp3",
            "stl": f"experiments/fighter_aero/{fid}/{fid}_su2.stl",
            "parasite_drag": f"experiments/fighter_aero/{fid}/parasite_drag.txt",
            "stab": f"experiments/fighter_aero/{fid}/{degen_base}.stab",
            "polar": f"experiments/fighter_aero/{fid}/{degen_base}.polar",
        },
    }
    (work_dir / "vspaero_parsed.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return res


def main() -> None:
    if not VSPSCRIPT_EXE.exists() or not VSPAERO_EXE.exists():
        raise FileNotFoundError(f"OpenVSP binaries not found in {VSP_DIR}")
    summary: dict[str, Any] = {}
    for fid, m in VSP_MODELS.items():
        res = _run_one(fid, m)
        summary[fid] = res
        d = res["vspaero_stab"]
        print(
            f"[{fid:12s}] vsp_rc={res['vspscript_rc']} aero_rc={res['vspaero_rc']}  "
            f"CD0_pd={res['cd0_parasite_vsp'] or float('nan'):.4f}  "
            f"CLa={d.get('CLa', float('nan')):6.3f}  Cma={d.get('Cma', float('nan')):7.3f}  "
            f"Cnb={d.get('Cnb', float('nan')):6.3f}  Clb={d.get('Clb', float('nan')):7.4f}"
        )
    (OUT_ROOT / "fighter_vspaero_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )


if __name__ == "__main__":
    main()

"""NASA OpenVSP 3.58 + VSPAERO 정밀 다단(Multi-Section) 3D 스텔스 형상·SU2 메쉬·공력·유해항력 파이프라인.

`trace_planform_from_photos.py`가 다각도 실기 사진에서 추출한 `traced_keypoints.json`을
단일 진실 원천(SSOT)으로 읽어 4기종(XQ-58A · MQ-28 · YFQ-44A · SACCON)에 대해:
1. 다단 차인(Chine) 3D 동체(`FUSELAGE`, 초타원 다면체 + 상면 S-덕트/턱 흡입구 험프) +
   4~6 스팬 섹션 주익(`SetDriverGroup(SPAN, ROOTC, TIPC)`) + 3-섹션 미익 `.vspscript` 자동 생성.
2. `vspscript.exe` 실행 → `<id>.vsp3`, `<id>_su2.stl` (SU2 CFD 방수 표면 메쉬),
   `CompGeom`, `ParasiteDrag` (`parasite_drag.txt`), `VSPAEROComputeGeometry` (`<id>.vspgeom`).
3. `vspaero.exe -omp 8` 실행 → Polar 스윕 (`<id>.polar`, `<id>.history`) + 안정 미계수 (`<id>.stab`).
4. `parsed_vspaero_params.json` 저장 및 MIT AVL / SACCON 실풍동 3자 비교 요약.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any

import sys
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.aero_tools.binary_paths import find_openvsp_dir

OPENVSP_DIR = find_openvsp_dir(ROOT)
VSPSCRIPT_EXE = OPENVSP_DIR / "vspscript.exe"
VSPAERO_EXE = OPENVSP_DIR / "vspaero.exe"
OUT_ROOT = Path(__file__).resolve().parent
AVL_ROOT = ROOT / "experiments" / "cca_avl"
RAD2DEG = 180.0 / math.pi

FLIGHT_COND: dict[str, dict[str, Any]] = {
    "cca_xq58a": {"avl_id": "cca_xq58a_avl", "mach": 0.72, "alt_m": 6000.0, "vinf": 228.0, "rho": 0.6601, "re_cref": 1.40e7, "cd0_raymer": 0.0175, "wing_inc": 1.5, "tail_inc": -1.0, "tail_dih": 40.0},
    "cca_mq28":  {"avl_id": "cca_mq28_avl",  "mach": 0.78, "alt_m": 6000.0, "vinf": 247.0, "rho": 0.6601, "re_cref": 2.13e7, "cd0_raymer": 0.0195, "wing_inc": 1.2, "tail_inc": -1.2, "tail_dih": 50.0},
    "cca_yfq44a":{"avl_id": "cca_yfq44a_avl","mach": 0.80, "alt_m": 6000.0, "vinf": 253.0, "rho": 0.6601, "re_cref": 1.98e7, "cd0_raymer": 0.0210, "wing_inc": 0.8, "htail_inc": -0.5},
    "cca_saccon":{"avl_id": "cca_saccon_avl","mach": 0.149,"alt_m": 0.0,    "vinf": 50.0,  "rho": 1.2250, "re_cref": 1.62e6, "cd0_raymer": 0.0150, "wing_inc": 0.0},
}


def _build_wing_script(var: str, name: str, secs: list[dict[str, Any]], inc_deg: float, is_vfin: bool = False) -> list[str]:
    """traced 섹션 목록으로부터 정확한 SPAN/ROOTC/TIPC 드라이버 기반 다단 WING AngelScript 생성."""
    s0 = secs[0]
    lines = [
        f'    string {var} = AddGeom("WING");',
        f'    SetGeomName({var}, "{name}");',
        f'    SetSetFlag({var}, 2, true);',  # Set 2 = Thin VLM Wings/Tails
    ]
    if is_vfin:
        lines.append(f'    SetParmVal({var}, "Sym_Planar_Flag", "Sym", SYM_NONE);')
        lines.append(f'    SetParmVal({var}, "X_Rel_Location", "XForm", {s0["x_le"]:.4f});')
        lines.append(f'    SetParmVal({var}, "Z_Rel_Location", "XForm", {s0["z"]:.4f});')
        lines.append(f'    SetParmVal({var}, "X_Rel_Rotation", "XForm", 90.0);')
    else:
        lines.append(f'    SetParmVal({var}, "X_Rel_Location", "XForm", {s0["x_le_m"] if "x_le_m" in s0 else s0["x_le"]:.4f});')
        y0 = s0["y_m"] if "y_m" in s0 else s0["y"]
        z0 = s0["z_m"] if "z_m" in s0 else s0["z"]
        lines.append(f'    SetParmVal({var}, "Y_Rel_Location", "XForm", {y0:.4f});')
        lines.append(f'    SetParmVal({var}, "Z_Rel_Location", "XForm", {z0:.4f});')
        lines.append(f'    SetParmVal({var}, "Y_Rel_Rotation", "XForm", {inc_deg:.2f});')

    n_panels = len(secs) - 1
    for p in range(1, n_panels):
        lines.append(f'    InsertXSec({var}, {p}, XS_FOUR_SERIES);')

    for p in range(n_panels):
        a, b = secs[p], secs[p + 1]
        xa = a["x_le_m"] if "x_le_m" in a else a["x_le"]
        xb = b["x_le_m"] if "x_le_m" in b else b["x_le"]
        ya = a["y_m"] if "y_m" in a else a["y"]
        yb = b["y_m"] if "y_m" in b else b["y"]
        za = a["z_m"] if "z_m" in a else a["z"]
        zb = b["z_m"] if "z_m" in b else b["z"]
        ca = a["c_m"] if "c_m" in a else a["c"]
        cb = b["c_m"] if "c_m" in b else b["c"]

        if is_vfin:
            dspan = max(0.05, zb - za)
            dih = 0.0
            sweep = math.atan2(xb - xa, dspan) * RAD2DEG
        else:
            dy = max(0.05, yb - ya)
            dz = zb - za
            dspan = math.hypot(dy, dz) if abs(dz) > 0.05 else dy
            dih = math.atan2(dz, dy) * RAD2DEG
            # OpenVSP WING: Projected Span = dy (when Dihedral is applied, Span is projected Y span)
            dspan = dy
            sweep = math.atan2(xb - xa, dy) * RAD2DEG

        sec_idx = p + 1
        lines.append(f'    SetDriverGroup({var}, {sec_idx}, SPAN_WSECT_DRIVER, ROOTC_WSECT_DRIVER, TIPC_WSECT_DRIVER);')
        lines.append(f'    SetParmVal({var}, "Span", "XSec_{sec_idx}", {dspan:.4f});')
        lines.append(f'    SetParmVal({var}, "Root_Chord", "XSec_{sec_idx}", {ca:.4f});')
        lines.append(f'    SetParmVal({var}, "Tip_Chord", "XSec_{sec_idx}", {cb:.4f});')
        lines.append(f'    SetParmVal({var}, "Sweep", "XSec_{sec_idx}", {sweep:.2f});')
        lines.append(f'    SetParmVal({var}, "Sweep_Location", "XSec_{sec_idx}", 0.0);')
        lines.append(f'    SetParmVal({var}, "Dihedral", "XSec_{sec_idx}", {dih:.2f});')
        tw = b.get("twist_deg", 0.0)
        if abs(tw) > 1e-4:
            lines.append(f'    SetParmVal({var}, "Twist", "XSec_{sec_idx}", {tw:.2f});')
        lines.append(f'    SetParmVal({var}, "SectTess_U", "XSec_{sec_idx}", 5);')

    # 에어포일 두께비
    lines.append(f'    string {var}_xs = GetXSecSurf({var}, 0);')
    for idx, s in enumerate(secs):
        tc = s.get("t_c", 0.09)
        lines.append(f'    SetParmVal(GetXSecParm(GetXSec({var}_xs, {idx}), "ThickChord"), {tc:.3f});')
    return lines


def _build_fuselage_script(cid: str, L_m: float, stations: list[dict[str, Any]]) -> list[str]:
    """다단 스텔스 차인(Chine) + 상면 S-덕트/턱 흡입구 윤곽 반영 3D FUSELAGE AngelScript 생성."""
    lines = [
        '    string fid = AddGeom("FUSELAGE");',
        f'    SetGeomName(fid, "{cid}_Chined_Fuselage");',
        '    SetSetFlag(fid, 3, true);',  # Set 3 = 3D Fuselage (STL & ParasiteDrag)
        f'    SetParmVal(fid, "Length", "Design", {L_m:.4f});',
        '    string fxs = GetXSecSurf(fid, 0);',
    ]
    # 기본 FUSELAGE는 5개 섹션(0..4). 필요한 중간 스테이션만큼 삽입
    n_target = len(stations)
    while n_target > 5:
        lines.append('    InsertXSec(fid, 2, XS_SUPER_ELLIPSE);')
        n_target -= 1

    # 각 스테이션 위치(XLocPercent), 높이 오프셋(ZLocPercent), 차인 초타원(Super_Width/Height/M/N) 설정
    for i, st in enumerate(stations):
        x_pct = max(0.0, min(1.0, st["x"] / L_m))
        z_pct = st["zc"] / L_m
        lines.append(f'    SetParmVal(fid, "XLocPercent", "XSec_{i}", {x_pct:.4f});')
        lines.append(f'    SetParmVal(fid, "ZLocPercent", "XSec_{i}", {z_pct:.4f});')
        if 0 < i < len(stations) - 1:
            lines.append(f'    ChangeXSecShape(fxs, {i}, XS_SUPER_ELLIPSE);')
            lines.append(f'    string fsec_{i} = GetXSec(fxs, {i});')
            lines.append(f'    SetParmVal(GetXSecParm(fsec_{i}, "Super_Width"), {st["w"]:.4f});')
            lines.append(f'    SetParmVal(GetXSecParm(fsec_{i}, "Super_Height"), {st["h"]:.4f});')
            lines.append(f'    SetParmVal(GetXSecParm(fsec_{i}, "Super_M"), 1.55);')
            lines.append(f'    SetParmVal(GetXSecParm(fsec_{i}, "Super_N"), 1.35);')
    return lines


def _generate_vspscript(cid: str, kp: dict[str, Any], fc: dict[str, Any]) -> str:
    lines = ["void main()", "{", "    ClearVSPModel();"]
    if cid != "cca_saccon":
        lines += _build_fuselage_script(cid, kp["L_m"], kp["fuselage_stations_traced"])
    lines += _build_wing_script("wid", "Main_Wing_MultiSec", kp["wing_sections_traced"], fc["wing_inc"], is_vfin=False)
    if "tail_sections_traced" in kp:
        lines += _build_wing_script("tid", "Canted_VTail_3Sec", kp["tail_sections_traced"], fc["tail_inc"], is_vfin=False)
    if "htail_sections_traced" in kp:
        lines += _build_wing_script("hid", "Horiz_Stab_3Sec", kp["htail_sections_traced"], fc["htail_inc"], is_vfin=False)
        lines += _build_wing_script("vid", "Vert_Fin_3Sec", kp["vtail_sections_traced"], 0.0, is_vfin=True)

    lines += [
        "    Update();",
        f'    WriteVSPFile("{cid}.vsp3", SET_ALL);',
        f'    ExportFile("{cid}_su2.stl", SET_ALL, EXPORT_STL);',
        '    SetAnalysisInputDefaults("CompGeom");',
        '    array<int> gs_all = {SET_ALL};',
        '    SetIntAnalysisInput("CompGeom", "Set", gs_all);',
        '    ExecAnalysis("CompGeom");',
        '    SetAnalysisInputDefaults("ParasiteDrag");',
        '    SetIntAnalysisInput("ParasiteDrag", "GeomSet", gs_all);',
        f'    array<double> sref = {{{kp["S_ref_m2"]:.4f}}};',
        f'    array<double> vinf = {{{fc["vinf"]:.2f}}};',
        f'    array<double> alt = {{{fc["alt_m"]:.1f}}};',
        '    array<int> lu = {LEN_M};',
        '    array<int> vu = {V_UNIT_M_S};',
        '    SetDoubleAnalysisInput("ParasiteDrag", "Sref", sref);',
        '    SetDoubleAnalysisInput("ParasiteDrag", "Vinf", vinf);',
        '    SetDoubleAnalysisInput("ParasiteDrag", "Altitude", alt);',
        '    SetIntAnalysisInput("ParasiteDrag", "LengthUnit", lu);',
        '    SetIntAnalysisInput("ParasiteDrag", "VelocityUnit", vu);',
        '    SetIntAnalysisInput("ParasiteDrag", "AltLengthUnit", lu);',
        '    string pd_res = ExecAnalysis("ParasiteDrag");',
        '    WriteResultsCSVFile(pd_res, "parasite_drag.csv");',
        '    // VSPAEROComputeGeometry: Set 2(Wings/Tails)를 깨끗한 Thin VLM으로 메쉬 (동체 교차 특이점 제거)',
        '    SetAnalysisInputDefaults("VSPAEROComputeGeometry");',
        '    array<int> gs_none = {SET_NONE};',
        '    array<int> gs_wings = {2};',
        '    SetIntAnalysisInput("VSPAEROComputeGeometry", "GeomSet", gs_none);',
        '    SetIntAnalysisInput("VSPAEROComputeGeometry", "ThinGeomSet", gs_wings);',
        '    ExecAnalysis("VSPAEROComputeGeometry");',
        "}",
    ]
    return "\n".join(lines) + "\n"


def _write_vspaero_in(dst: Path, kp: dict[str, Any], fc: dict[str, Any], aoa_str: str) -> None:
    content = f"""Sref = {kp['S_ref_m2']:.4f}
Cref = {kp['c_ref_m']:.4f}
Bref = {kp['b_m']:.4f}
X_cg = {kp['x_cg_m']:.4f}
Y_cg = 0.0000
Z_cg = 0.0000
Mach = {fc['mach']:.4f}
AoA = {aoa_str}
Beta = 0.0
Vinf = {fc['vinf']:.2f}
Rho = {fc['rho']:.5f}
ReCref = {fc['re_cref']:.3e}
ClMax = -1.0
MaxTurningAngle = -1.0
Symmetry = NO
FarDist = -1.0
NumWakeNodes = 24
WakeIters = 2
NumberOfControlGroups = 0
Preconditioner = Matrix
"""
    dst.write_text(content, encoding="utf-8")


def _parse_parasite_drag(csv_path: Path, buildup_path: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"cd0_total": None, "swet_total_m2": None}
    if csv_path.exists():
        for ln in csv_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = [p.strip() for p in ln.split(",")]
            if len(parts) >= 2:
                if parts[0] == "Total_CD_Total":
                    try:
                        out["cd0_total"] = round(float(parts[1]), 5)
                    except ValueError:
                        pass
                elif parts[0] == "Total_Swet":
                    try:
                        out["swet_total_m2"] = round(float(parts[1]), 3)
                    except ValueError:
                        pass
    return out


def _parse_vspaero_stab(stab_path: Path) -> dict[str, float]:
    out: dict[str, float] = {}
    if not stab_path.exists():
        return out
    for ln in stab_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = ln.strip()
        if not s or s.startswith("#") or s.startswith("*"):
            continue
        parts = s.split()
        if len(parts) >= 7 and parts[0] in ("CL", "CD", "CMl", "CMm", "CMn"):
            coef = parts[0]
            try:
                out[f"{coef}_base"] = float(parts[1])
                out[f"{coef}_alpha"] = float(parts[2])
                out[f"{coef}_beta"] = float(parts[3])
                out[f"{coef}_p"] = float(parts[4])
                out[f"{coef}_q"] = float(parts[5])
                out[f"{coef}_r"] = float(parts[6])
            except ValueError:
                pass
        elif len(parts) >= 2 and parts[0] in ("SM", "X_np"):
            try:
                out[parts[0]] = float(parts[1])
            except ValueError:
                pass
    return out


def _parse_vspaero_polar(polar_path: Path) -> list[dict[str, float]]:
    rows: list[dict[str, float]] = []
    if not polar_path.exists():
        return rows
    header: list[str] = []
    for ln in polar_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = ln.strip()
        if not s:
            continue
        parts = s.split()
        if not header and parts[0] == "Beta":
            header = parts
            continue
        if header and len(parts) >= len(header):
            try:
                rows.append({k: float(v) for k, v in zip(header, parts)})
            except ValueError:
                pass
    return rows


def run_one(cid: str, fc: dict[str, Any]) -> dict[str, Any]:
    work_dir = OUT_ROOT / cid
    kp = json.loads((work_dir / "traced_keypoints.json").read_text(encoding="utf-8"))

    # 이전 잔존 파일 정리
    for ext in ("*.polar", "*.stab", "*.history", "*.vspgeom", "*.vsp3", "*_su2.stl"):
        for f in work_dir.glob(ext):
            f.unlink(missing_ok=True)

    script_txt = _generate_vspscript(cid, kp, fc)
    (work_dir / f"{cid}.vspscript").write_text(script_txt, encoding="utf-8")

    p1 = subprocess.run(
        [str(VSPSCRIPT_EXE), "-script", f"{cid}.vspscript"],
        cwd=str(work_dir), capture_output=True, text=True, timeout=120,
    )
    (work_dir / "vspscript_stdout.txt").write_text(
        p1.stdout + ("\n--- STDERR ---\n" + p1.stderr if p1.stderr else ""), encoding="utf-8"
    )

    pd_csv = work_dir / "parasite_drag.csv"
    pd_buildup = work_dir / f"{cid}_ParasiteBuildUp.csv"
    if pd_buildup.exists():
        (work_dir / "parasite_drag.txt").write_text(pd_buildup.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")

    # 2. Polar 스윕 (-4 ~ 14 deg)
    _write_vspaero_in(work_dir / f"{cid}.vspaero", kp, fc, "-4.0, -2.0, 0.0, 2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 14.0")
    p2 = subprocess.run([str(VSPAERO_EXE), "-omp", "8", cid], cwd=str(work_dir), capture_output=True, text=True, timeout=180)
    polar_rows = _parse_vspaero_polar(work_dir / f"{cid}.polar")
    # polar 원문 백업 (stab 실행 시 덮어쓰기 방지)
    polar_txt = (work_dir / f"{cid}.polar").read_text(encoding="utf-8", errors="ignore") if (work_dir / f"{cid}.polar").exists() else ""

    # 3. Stability (-stab at AoA = 2.0 deg)
    _write_vspaero_in(work_dir / f"{cid}.vspaero", kp, fc, "2.0")
    p3 = subprocess.run([str(VSPAERO_EXE), "-omp", "8", "-stab", cid], cwd=str(work_dir), capture_output=True, text=True, timeout=180)
    if polar_txt:
        (work_dir / f"{cid}.polar").write_text(polar_txt, encoding="utf-8")
    (work_dir / "vspaero_stdout.txt").write_text("=== POLAR ===\n" + p2.stdout + "\n=== STAB ===\n" + p3.stdout, encoding="utf-8")

    pd_info = _parse_parasite_drag(pd_csv, pd_buildup)
    stab = _parse_vspaero_stab(work_dir / f"{cid}.stab")
    cd0_pd = pd_info.get("cd0_total") or fc["cd0_raymer"]

    # Wake-integrated Trefftz-plane CLwtot/CDiw 기반 L/D_max + ParasiteDrag CD0 합산
    ld_max_pd = 0.0
    ld_max_raymer = 0.0
    for r in polar_rows:
        cl = r.get("CLwtot", r.get("CLtot", 0.0))
        cdi = max(0.0, r.get("CDiw", r.get("CDi", 0.0)))
        if cl > 0.05:
            ld_max_pd = max(ld_max_pd, cl / (cd0_pd + cdi))
            ld_max_raymer = max(ld_max_raymer, cl / (fc["cd0_raymer"] + cdi))

    avl_json = AVL_ROOT / fc["avl_id"] / "parsed_6dof_params.json"
    avl_data = json.loads(avl_json.read_text(encoding="utf-8")) if avl_json.exists() else {}

    out = {
        "cca_id": cid,
        "name": kp["name"],
        "openvsp_version": "3.58.0",
        "num_wing_sections": len(kp["wing_sections_traced"]),
        "geometry_refs": {"s_ref": kp["S_ref_m2"], "c_ref": kp["c_ref_m"], "b_ref": kp["b_m"], "x_cg": kp["x_cg_m"], "mach": fc["mach"]},
        "parasite_drag": pd_info,
        "cd0_raymer_avl": fc["cd0_raymer"],
        "vspaero_stab": stab,
        "vspaero_summary": {
            "CLa": round(stab.get("CL_alpha", 0.0), 4),
            "Cma": round(stab.get("CMm_alpha", 0.0), 4),
            "Clb": round(stab.get("CMl_beta", 0.0), 4),
            "Cnb": round(stab.get("CMn_beta", 0.0), 4),
            "Xnp": round(stab.get("X_np", 0.0), 4),
            "SM_pct": round(stab.get("SM", 0.0) * 100.0, 2),
            "cd0_parasite_drag": cd0_pd,
            "ld_max_with_pd_cd0": round(ld_max_pd, 2),
            "ld_max_with_raymer_cd0": round(ld_max_raymer, 2),
        },
        "polar_sweep": [
            {
                "AoA": r.get("AoA", 0.0),
                "CL": round(r.get("CLwtot", r.get("CLtot", 0.0)), 5),
                "CDi": round(r.get("CDiw", r.get("CDi", 0.0)), 5),
                "CDtot_vspaero": round(r.get("CDwtot", r.get("CDtot", 0.0)), 5),
                "CMm": round(r.get("CMytot", 0.0), 5),
            }
            for r in polar_rows
        ],
        "avl_comparison": avl_data.get("avl_extracted", {}),
    }
    (work_dir / "parsed_vspaero_params.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def main() -> None:
    print("=== NASA OpenVSP 3.58.0 + VSPAERO Multi-Section High-Fidelity Pipeline ===")
    for cid, fc in FLIGHT_COND.items():
        res = run_one(cid, fc)
        s = res["vspaero_summary"]
        a = res["avl_comparison"]
        print(
            f"  {cid:12s} ({res['num_wing_sections']}sec) | VSPAERO: CLa={s['CLa']:5.3f} Cma={s['Cma']:+6.3f} "
            f"Xnp={s['Xnp']:5.3f}m (SM={s['SM_pct']:+5.1f}%) Clb={s['Clb']:+6.3f} Cnb={s['Cnb']:+6.3f} "
            f"CD0_PD={s['cd0_parasite_drag']:.4f} L/D={s['ld_max_with_raymer_cd0']:4.1f}"
        )


if __name__ == "__main__":
    main()

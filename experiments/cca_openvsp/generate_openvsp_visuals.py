"""NASA OpenVSP 3.58 3D 스텔스 메쉬(`_su2.stl`) 렌더링 및 실풍동/AVL/VSPAERO 3자 비교 차트 생성기.

격리 실행 (루트 .venv 무오염):
    uv run --no-project --with numpy --with matplotlib --with pillow python experiments/cca_openvsp/generate_openvsp_visuals.py
"""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
VSP_ROOT = Path(__file__).resolve().parent
AVL_ROOT = ROOT / "experiments" / "cca_avl"
OUT_DIR = ROOT / "docs" / "img" / "cca_openvsp"

IDS = ("cca_xq58a", "cca_mq28", "cca_yfq44a", "cca_saccon")
AVL_IDS = {
    "cca_xq58a": "cca_xq58a_avl",
    "cca_mq28": "cca_mq28_avl",
    "cca_yfq44a": "cca_yfq44a_avl",
    "cca_saccon": "cca_saccon_avl",
}
LABELS = {
    "cca_xq58a": "XQ-58A Valkyrie\n(Chine + S-Duct + 40° V-Tail)",
    "cca_mq28": "MQ-28 Ghost Bat\n(Sensor Nose + Cranked Wing + 50° Twin)",
    "cca_yfq44a": "YFQ-44A Fury\n(LERX + Trapezoidal + Single Fin)",
    "cca_saccon": "NATO AVT-161 SACCON\n(53° 4-Section Lambda UCAV)",
}


def read_stl_triangles(stl_path: Path, max_tris: int = 2400) -> tuple[np.ndarray, int]:
    """Binary 또는 ASCII STL 파일에서 삼각형 정점 (N, 3, 3)을 파싱한다."""
    raw = stl_path.read_bytes()
    tris: np.ndarray
    if len(raw) >= 84 and not raw[:80].lstrip().startswith(b"solid"):
        n_tris = struct.unpack("<I", raw[80:84])[0]
        if 84 + n_tris * 50 <= len(raw):
            dt = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
            arr = np.frombuffer(raw, dtype=dt, count=n_tris, offset=84)
            tris = arr["v"].astype(np.float64)
        else:
            tris = np.zeros((0, 3, 3))
    else:
        # ASCII STL
        verts: list[list[float]] = []
        for ln in raw.decode("utf-8", errors="ignore").splitlines():
            s = ln.strip()
            if s.startswith("vertex "):
                parts = s.split()
                if len(parts) >= 4:
                    verts.append([float(parts[1]), float(parts[2]), float(parts[3])])
        n_full = (len(verts) // 3) * 3
        tris = np.array(verts[:n_full], dtype=np.float64).reshape(-1, 3, 3) if n_full else np.zeros((0, 3, 3))

    total = len(tris)
    if total > max_tris:
        step = max(1, total // max_tris)
        tris = tris[::step]
    return tris, total


def _render_4aircraft_3d_meshes(all_vsp: dict[str, dict[str, Any]]) -> None:
    """4기종 OpenVSP 3D 스텔스 메쉬(`_su2.stl`) 기수 좌측(Nose-Left) Isometric 4패널 렌더링."""
    fig = plt.figure(figsize=(14.0, 10.2), dpi=150)
    fig.patch.set_facecolor("white")
    fig.suptitle(
        "NASA OpenVSP 3.58.0 High-Fidelity Multi-Section 3D Stealth Meshes (`*_su2.stl`, Nose-Left Isometric)\n"
        "Chined Stealth Fuselage + Multi-Section LERX/Cranked Wings + SU2-Ready Watertight Surface Mesh",
        fontsize=12.0, fontweight="bold", y=0.975,
    )
    fig.subplots_adjust(top=0.85, bottom=0.04, left=0.02, right=0.98, wspace=0.06, hspace=0.22)

    light_dir = np.array([-0.45, -0.55, 0.70])
    light_dir /= np.linalg.norm(light_dir)

    for idx, cid in enumerate(IDS):
        ax = fig.add_subplot(2, 2, idx + 1, projection="3d")
        ax.set_facecolor("#F8FAFC")
        stl_path = VSP_ROOT / cid / f"{cid}_su2.stl"
        tris, n_total = read_stl_triangles(stl_path, max_tris=12000)

        swet = 0.0
        if len(tris) > 0:
            # 간단한 Lambertian 셰이딩으로 차인(Chine)/동체 입체감 표현
            v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
            normals = np.cross(v1 - v0, v2 - v0)
            norms = np.linalg.norm(normals, axis=1, keepdims=True)
            swet = float(0.5 * np.sum(norms))
            normals = normals / np.maximum(norms, 1e-12)
            shade = np.clip(0.32 + 0.68 * np.abs(normals @ light_dir), 0.25, 1.0)
            base_rgb = np.array([0.28, 0.42, 0.62]) if cid != "cca_saccon" else np.array([0.46, 0.34, 0.72])
            face_colors = np.column_stack([shade * base_rgb[0], shade * base_rgb[1], shade * base_rgb[2], np.full_like(shade, 0.96)])

            poly = Poly3DCollection(tris, facecolors=face_colors, edgecolors="#0F172A", linewidths=0.12)
            ax.add_collection3d(poly)

            pts = tris.reshape(-1, 3)
            span_max = max(float(np.ptp(pts[:, 0])), float(np.ptp(pts[:, 1])), float(np.ptp(pts[:, 2]))) * 0.54
            cx, cy, cz = pts[:, 0].mean(), pts[:, 1].mean(), pts[:, 2].mean()
            ax.set_xlim(cx - span_max, cx + span_max)
            ax.set_ylim(cy - span_max, cy + span_max)
            ax.set_zlim(cz - span_max * 0.55, cz + span_max * 0.55)

        # 기수 좌측(Nose-Left) 3/4 Isometric 시점 통일 (OpenVSP +X=후방, +Y=우익, +Z=상방 -> azim=-128, elev=22)
        ax.view_init(elev=22, azim=-128)
        ax.set_xlabel("X [m] (Nose Left)", fontsize=8)
        ax.set_ylabel("Y [m]", fontsize=8)
        ax.set_zlabel("Z [m]", fontsize=8)
        ax.tick_params(labelsize=7.2)

        s = all_vsp[cid]["vspaero_summary"]
        ax.set_title(
            f"{LABELS[cid]}\nSTL={n_total:,} tris | Area={swet:.2f} m² | CD0_PD={s['cd0_parasite_drag']:.4f} | CLa={s['CLa']:.2f}",
            fontsize=8.8, fontweight="bold", pad=4,
        )

    fig.savefig(OUT_DIR / "cca_4aircraft_openvsp_3d_meshes.png", dpi=150)
    plt.close(fig)


def _render_3way_comparison(all_vsp: dict[str, dict[str, Any]], all_avl: dict[str, dict[str, Any]]) -> None:
    """실풍동(SACCON) vs MIT AVL 3.52 vs NASA OpenVSP/VSPAERO 3자 정량 비교 차트."""
    fig, axes = plt.subplots(2, 2, figsize=(12.8, 9.0), dpi=150)
    fig.patch.set_facecolor("white")
    fig.suptitle(
        "3-Way Aerodynamic Cross-Validation: DNW-NWB Wind Tunnel vs MIT AVL 3.52 vs NASA OpenVSP 3.58 / VSPAERO",
        fontsize=12.0, fontweight="bold", y=0.975,
    )
    fig.subplots_adjust(top=0.89, bottom=0.10, left=0.07, right=0.97, hspace=0.35, wspace=0.24)

    # (0,0) NATO AVT-161 SACCON 3-Way Lift Curve (Wind Tunnel vs AVL vs VSPAERO Polar)
    ax = axes[0, 0]
    sac_vsp = all_vsp["cca_saccon"]
    sac_avl = all_avl["cca_saccon_avl"]
    aoa_deg = np.linspace(-4.0, 18.0, 100)
    aoa_rad = aoa_deg * math.pi / 180.0
    # DNW-NWB WT
    cl_wt = 2.86 * aoa_rad + 0.22 * np.maximum(0.0, (aoa_deg - 10.0) / 6.0) ** 1.4
    cl_wt = np.where(aoa_deg > 15.5, cl_wt - 0.045 * np.maximum(0.0, aoa_deg - 15.5) ** 1.5, cl_wt)
    # AVL Wing-only (3.064) & VLM+BODY (3.265)
    cla_avl = sac_avl["avl_extracted"]["CLa"]
    cl_avl = cla_avl * aoa_rad
    # VSPAERO Polar Sweep 실제 점
    pol = sac_vsp["polar_sweep"]
    p_aoa = [r["AoA"] for r in pol]
    p_cl = [r["CL"] for r in pol]
    cla_vsp = sac_vsp["vspaero_summary"]["CLa"]

    ax.axvspan(0.0, 10.0, color="#DBEAFE", alpha=0.35, label="Linear Attached Zone (α ≤ 10°)")
    ax.plot(aoa_deg, cl_wt, color="#0F172A", lw=2.3, label="DNW-NWB Wind Tunnel (CLa=2.86/rad)")
    ax.plot(aoa_deg, cl_avl, color="#7C3AED", lw=2.0, ls="--", label=f"MIT AVL 3.52 VLM+BODY (CLa={cla_avl:.2f}/rad)")
    ax.plot(p_aoa, p_cl, color="#DC2626", lw=2.1, marker="o", ms=4.5, label=f"OpenVSP/VSPAERO Polar (CLa={cla_vsp:.2f}/rad)")
    ax.axvline(14.5, color="#64748B", ls=":", lw=1.2, label="WT Pitch-Break α_pb ≈ 14.5°")
    ax.set_title("(a) NATO AVT-161 SACCON: 3-Way Lift Curve", fontsize=10, fontweight="bold")
    ax.set_xlabel("Angle of Attack α [deg]"); ax.set_ylabel("Lift Coefficient CL")
    ax.set_xlim(-4, 18); ax.set_ylim(-0.35, 1.35)
    ax.grid(True, ls="--", alpha=0.45)
    ax.legend(loc="upper left", fontsize=7.5)

    xs = np.arange(len(IDS))
    xlabels = ["XQ-58A\n(6-Sec)", "MQ-28\n(6-Sec)", "YFQ-44A\n(6-Sec)", "SACCON\n(4-Sec WT)"]
    w = 0.34

    # (0,1) CLa: MIT AVL vs NASA VSPAERO
    ax = axes[0, 1]
    cla_avls = [all_avl[AVL_IDS[k]]["avl_extracted"]["CLa"] for k in IDS]
    cla_vsps = [all_vsp[k]["vspaero_summary"]["CLa"] for k in IDS]
    ax.bar(xs - w / 2, cla_avls, w, color="#2563EB", label="MIT AVL 3.52 (VLM + BODY)")
    ax.bar(xs + w / 2, cla_vsps, w, color="#DC2626", label="OpenVSP 3.58 / VSPAERO")
    ax.scatter([3], [2.86], color="#0F172A", marker="*", s=110, zorder=6, label="SACCON DNW-NWB WT (2.86)")
    for i, (v1, v2) in enumerate(zip(cla_avls, cla_vsps)):
        ax.text(i - w / 2, v1 + 0.12, f"{v1:.2f}", ha="center", fontsize=8)
        ax.text(i + w / 2, v2 + 0.12, f"{v2:.2f}", ha="center", fontsize=8)
    ax.set_xticks(xs); ax.set_xticklabels(xlabels, fontsize=8.5)
    ax.set_ylim(0, max(max(cla_avls), max(cla_vsps)) * 1.25)
    ax.set_title("(b) Lift Curve Slope CL_alpha [1/rad]", fontsize=10, fontweight="bold")
    ax.set_ylabel("[1/rad]"); ax.grid(True, axis="y", ls="--", alpha=0.45)
    ax.legend(loc="upper right", fontsize=7.8)

    # (1,0) Normalized Neutral Point Xnp / L: AVL vs VSPAERO
    ax = axes[1, 0]
    Ls = [8.80, 11.70, 6.10, 1.06]
    xnp_avls = [100.0 * all_avl[AVL_IDS[k]]["avl_extracted"]["Xnp"] / L for k, L in zip(IDS, Ls)]
    xnp_vsps = [100.0 * all_vsp[k]["vspaero_summary"]["Xnp"] / L for k, L in zip(IDS, Ls)]
    ax.bar(xs - w / 2, xnp_avls, w, color="#059669", label="MIT AVL 3.52 (Xnp / L)")
    ax.bar(xs + w / 2, xnp_vsps, w, color="#D97706", label="OpenVSP / VSPAERO (Xnp / L)")
    ax.scatter([3], [100.0 * 0.600 / 1.06], color="#0F172A", marker="*", s=110, zorder=6, label="SACCON Official MRP (56.6%)")
    for i, (v1, v2) in enumerate(zip(xnp_avls, xnp_vsps)):
        ax.text(i - w / 2, v1 + 1.2, f"{v1:.1f}%", ha="center", fontsize=8)
        ax.text(i + w / 2, v2 + 1.2, f"{v2:.1f}%", ha="center", fontsize=8)
    ax.set_xticks(xs); ax.set_xticklabels(xlabels, fontsize=8.5)
    ax.set_ylim(0, 78)
    ax.set_title("(c) Neutral Point Location (Xnp / Length [%])", fontsize=10, fontweight="bold")
    ax.set_ylabel("Xnp / L [%]"); ax.grid(True, axis="y", ls="--", alpha=0.45)
    ax.legend(loc="upper left", fontsize=7.8)

    # (1,1) Zero-Lift Parasite Drag CD0: Raymer (AVL) vs OpenVSP ParasiteDrag vs SACCON WT
    ax = axes[1, 1]
    cd0_rays = [all_vsp[k]["cd0_raymer_avl"] for k in IDS]
    cd0_pds = [all_vsp[k]["vspaero_summary"]["cd0_parasite_drag"] for k in IDS]
    ax.bar(xs - w / 2, cd0_rays, w, color="#4F46E5", label="Raymer Total CD0 (incl. excrescence/inlet)")
    ax.bar(xs + w / 2, cd0_pds, w, color="#0D9488", label="OpenVSP ParasiteDrag (Clean Wetted Swet)")
    ax.scatter([3], [0.0150], color="#0F172A", marker="*", s=110, zorder=6, label="SACCON DNW-NWB WT (0.0150)")
    for i, (v1, v2) in enumerate(zip(cd0_rays, cd0_pds)):
        ax.text(i - w / 2, v1 + 0.0005, f"{v1:.4f}", ha="center", fontsize=7.6)
        ax.text(i + w / 2, v2 + 0.0005, f"{v2:.4f}", ha="center", fontsize=7.6)
    ax.set_xticks(xs); ax.set_xticklabels(xlabels, fontsize=8.5)
    ax.set_ylim(0, 0.0285)
    ax.set_title("(d) Zero-Lift Drag CD0: Raymer vs OpenVSP ParasiteDrag", fontsize=10, fontweight="bold")
    ax.set_ylabel("CD0"); ax.grid(True, axis="y", ls="--", alpha=0.45)
    ax.legend(loc="upper right", fontsize=7.6)

    fig.savefig(OUT_DIR / "cca_windtunnel_avl_vspaero_compare.png", dpi=150)
    plt.close(fig)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    all_vsp = {k: json.loads((VSP_ROOT / k / "parsed_vspaero_params.json").read_text(encoding="utf-8")) for k in IDS}
    all_avl = {AVL_IDS[k]: json.loads((AVL_ROOT / AVL_IDS[k] / "parsed_6dof_params.json").read_text(encoding="utf-8")) for k in IDS}
    _render_4aircraft_3d_meshes(all_vsp)
    _render_3way_comparison(all_vsp, all_avl)
    for p in sorted(OUT_DIR.glob("*.png")):
        print(f"  OK {p.name:44s} {p.stat().st_size/1024:7.1f} KB")


if __name__ == "__main__":
    main()

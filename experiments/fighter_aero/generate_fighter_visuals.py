"""Generate Nose-Left unified 5-fighter photo-vs-AVL comparisons & aero validation charts.

Run isolated (zero root .venv pollution):
  uv run --offline --no-project --with numpy --with matplotlib --with pillow python experiments/fighter_aero/generate_fighter_visuals.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageOps

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(__file__).resolve().parent
IMG_DIR = REPO_ROOT / "docs" / "img" / "fighter_aero"
IMG_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams["font.sans-serif"] = ["Malgun Gothic", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

# Nose-Left unification config (verified by visual inspection of ref_photo.jpg)
PHOTO_CFG: dict[str, dict[str, Any]] = {
    "fighter_f16": {"mirror_photo": False, "mirror_avl": False, "title": "F-16C Fighting Falcon"},
    "fighter_fa18": {"mirror_photo": True, "mirror_avl": False, "title": "F/A-18C Hornet"},
    "fighter_f15": {"mirror_photo": True, "mirror_avl": False, "title": "F-15C Eagle"},
    "fighter_t50": {"mirror_photo": False, "mirror_avl": False, "title": "KAI T-50 Golden Eagle"},
    "fighter_kf21": {"mirror_photo": True, "mirror_avl": False, "title": "KAI KF-21 Boramae"},
}

BASELINE_6DOF: dict[str, dict[str, float]] = {
    "fighter_f16": {"CLa": 4.35, "Cma": 0.08, "Cnb": 0.18, "Clb": -0.095, "ld_max": 9.52, "CD0": 0.019},
    "fighter_fa18": {"CLa": 4.20, "Cma": -0.22, "Cnb": 0.21, "Clb": -0.110, "ld_max": 9.33, "CD0": 0.023},
    "fighter_f15": {"CLa": 4.05, "Cma": -0.35, "Cnb": 0.22, "Clb": -0.090, "ld_max": 9.45, "CD0": 0.020},
}


def _parse_avl_ps(ps_path: Path) -> list[tuple[list[tuple[float, float]], tuple[float, float, float]]]:
    """Parse MIT AVL PostScript vector geometry strokes (moveto/lineto/rlineto + RGB color)."""
    text = ps_path.read_text(encoding="utf-8", errors="replace")
    # Remove text-label sections if any, keep geometric paths
    segments: list[tuple[list[tuple[float, float]], tuple[float, float, float]]] = []
    cur_color = (0.12, 0.24, 0.48)
    cur_path: list[tuple[float, float]] = []
    cx, cy = 0.0, 0.0

    # Strip PS comments & split tokens
    lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("%")]
    joined = " ".join(lines)
    # Remove PostScript string literals (...) so text labels don't pollute coordinates
    joined = re.sub(r"\([^)]*\)", " ", joined)
    tokens = joined.split()

    stack: list[float] = []
    for tok in tokens:
        if tok in ("M", "moveto"):
            if len(cur_path) >= 2:
                segments.append((cur_path, cur_color))
            if len(stack) >= 2:
                cx, cy = stack[-2], stack[-1]
                cur_path = [(cx, cy)]
            stack.clear()
        elif tok in ("L", "lineto"):
            if len(stack) >= 2:
                cx, cy = stack[-2], stack[-1]
                cur_path.append((cx, cy))
            stack.clear()
        elif tok in ("RL", "rlineto"):
            if len(stack) >= 2:
                cx += stack[-2]
                cy += stack[-1]
                cur_path.append((cx, cy))
            stack.clear()
        elif tok in ("RM", "rmoveto"):
            if len(cur_path) >= 2:
                segments.append((cur_path, cur_color))
            if len(stack) >= 2:
                cx += stack[-2]
                cy += stack[-1]
                cur_path = [(cx, cy)]
            stack.clear()
        elif tok in ("S", "stroke", "closepath"):
            if len(cur_path) >= 2:
                segments.append((cur_path, cur_color))
            cur_path = []
            stack.clear()
        elif tok in ("SC", "setrgbcolor"):
            if len(stack) >= 3:
                r, g, b = stack[-3], stack[-2], stack[-1]
                if 0.0 <= r <= 1.0 and 0.0 <= g <= 1.0 and 0.0 <= b <= 1.0:
                    cur_color = (r, g, b)
            stack.clear()
        else:
            try:
                stack.append(float(tok))
            except ValueError:
                stack.clear()

    if len(cur_path) >= 2:
        segments.append((cur_path, cur_color))
    return segments


def _render_photo_vs_avl(
    fid: str,
    avl_rec: dict[str, Any],
    vsp_rec: dict[str, Any] | None,
) -> Path:
    cfg = PHOTO_CFG[fid]
    work_dir = DATA_ROOT / fid
    photo_path = work_dir / "ref_photo.jpg"
    ps_path = work_dir / "avl_geom_iso.ps"

    img = Image.open(photo_path).convert("RGB")
    if cfg["mirror_photo"]:
        img = ImageOps.mirror(img)

    segs = _parse_avl_ps(ps_path)

    fig = plt.figure(figsize=(14.0, 6.2), dpi=160, facecolor="#0e141f")
    gs = fig.add_gridspec(1, 2, left=0.03, right=0.97, top=0.79, bottom=0.14, wspace=0.08)
    ax_l = fig.add_subplot(gs[0, 0])
    ax_r = fig.add_subplot(gs[0, 1])

    # Left: Real 3/4 Isometric Photo (Nose-Left unified)
    ax_l.imshow(img)
    ax_l.set_xticks([])
    ax_l.set_yticks([])
    for sp in ax_l.spines.values():
        sp.set_color("#3a4b66")
        sp.set_linewidth(1.2)
    mirror_tag = " [Horiz. Mirrored -> Nose-Left]" if cfg["mirror_photo"] else " [Nose-Left]"
    ax_l.set_title(
        f"Public Reference Photo (3/4 Iso){mirror_tag}",
        color="#e2e8f0",
        fontsize=11.5,
        fontweight="bold",
        pad=8,
    )

    # Right: MIT AVL 3.52 built-in vector geometry (avl_geom_iso.ps)
    ax_r.set_facecolor("#f8fafc")
    xs_all: list[float] = []
    ys_all: list[float] = []
    # Filter out outer page border box (large rectangular frame near page edges)
    filtered_segs = []
    for pts, col in segs:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if len(pts) <= 5 and (max(xs) - min(xs) > 500 or max(ys) - min(ys) > 400):
            continue
        # Exclude tiny legend/axis text strokes at far left/bottom corner (x < 40 or y < 35)
        if max(xs) < 120 and max(ys) < 120:
            continue
        filtered_segs.append((pts, col))
        xs_all.extend(xs)
        ys_all.extend(ys)

    if not filtered_segs:
        filtered_segs = segs
        for pts, _ in segs:
            xs_all.extend([p[0] for p in pts])
            ys_all.extend([p[1] for p in pts])

    x_min, x_max = min(xs_all), max(xs_all)
    y_min, y_max = min(ys_all), max(ys_all)
    x_mid = 0.5 * (x_min + x_max)

    for pts, col in filtered_segs:
        xs = np.array([p[0] for p in pts], dtype=float)
        ys = np.array([p[1] for p in pts], dtype=float)
        if cfg["mirror_avl"]:
            xs = 2.0 * x_mid - xs
        # Make faint yellow/cyan lines high-contrast on light canvas
        r, g, b = col
        if r + g + b > 2.2:
            col = (0.12, 0.32, 0.62)
        ax_r.plot(xs, ys, color=col, linewidth=0.95, alpha=0.92)

    dx = max(x_max - x_min, 1.0)
    dy = max(y_max - y_min, 1.0)
    ax_r.set_xlim(x_min - 0.06 * dx, x_max + 0.06 * dx)
    ax_r.set_ylim(y_min - 0.08 * dy, y_max + 0.08 * dy)
    ax_r.set_aspect("equal", adjustable="box")
    ax_r.set_xticks([])
    ax_r.set_yticks([])
    for sp in ax_r.spines.values():
        sp.set_color("#3a4b66")
        sp.set_linewidth(1.2)
    ax_r.set_title(
        "MIT AVL 3.52 Multi-Section Geometry (avl_geom_iso.ps, Nose-Left)",
        color="#e2e8f0",
        fontsize=11.5,
        fontweight="bold",
        pad=8,
    )

    # Top title banner
    g = avl_rec["geometry"]
    d = avl_rec["avl_derivatives"]
    der = avl_rec["derived_6dof"]
    fig.suptitle(
        f"{cfg['title']} ({fid}) — Same-Viewpoint Geometry & VLM Model Comparison",
        color="#f8fafc",
        fontsize=14.5,
        fontweight="bold",
        y=0.95,
    )
    fig.text(
        0.5,
        0.895,
        f"L={g['length_m']:.2f} m | b={g['b_ref']:.3f} m | Sref={g['s_ref']:.2f} m^2 | "
        f"AR={g['aspect_ratio']:.2f} | Tier: {avl_rec['tier']}",
        ha="center",
        va="center",
        color="#94a3b8",
        fontsize=10.0,
    )

    # Bottom HUD bar (non-overlapping)
    vsp_txt = ""
    if vsp_rec and vsp_rec.get("vspaero_stab"):
        vs = vsp_rec["vspaero_stab"]
        cd0_v = vsp_rec.get("cd0_parasite_vsp")
        cd0_s = f", CD0_VSP={cd0_v:.4f}" if cd0_v and cd0_v > 0 else ""
        vsp_txt = f"   |   VSPAERO: CLa={vs.get('CLa', float('nan')):.2f}, Cma={vs.get('Cma', float('nan')):+.3f}, Cnb={vs.get('Cnb', float('nan')):+.3f}{cd0_s}"

    hud = (
        f"MIT AVL (M=0.45): CLa={d.get('CLa', float('nan')):.2f}/rad | "
        f"Cma={d.get('Cma', float('nan')):+.3f}/rad (SM={der['static_margin_pct']:+.1f}%) | "
        f"Cnb={d.get('Cnb', float('nan')):+.3f} | Clb={d.get('Clb', float('nan')):+.3f} | "
        f"L/D_max={der['ld_max']:.2f}{vsp_txt}"
    )
    fig.text(
        0.5,
        0.055,
        hud,
        ha="center",
        va="center",
        color="#e2e8f0",
        fontsize=9.6,
        bbox=dict(boxstyle="round,pad=0.45", facecolor="#1e293b", edgecolor="#475569", linewidth=1.0),
    )

    out_path = IMG_DIR / f"{fid}_photo_vs_avl.png"
    fig.savefig(out_path, dpi=160, facecolor=fig.get_facecolor())
    plt.close(fig)
    return out_path


def _render_validation_dashboard(
    avl_summary: dict[str, Any],
    vsp_summary: dict[str, Any],
) -> Path:
    fig, axes = plt.subplots(2, 2, figsize=(15.5, 10.5), dpi=160, facecolor="#0e141f")
    fig.subplots_adjust(left=0.07, right=0.96, top=0.89, bottom=0.08, wspace=0.25, hspace=0.32)

    for ax in axes.flat:
        ax.set_facecolor("#151e2e")
        ax.tick_params(colors="#cbd5e1", labelsize=9.5)
        for sp in ax.spines.values():
            sp.set_color("#334155")
        ax.grid(True, linestyle="--", alpha=0.25, color="#64748b")

    fig.suptitle(
        "5-Fighter Aerodynamic Modeling (MIT AVL 3.52 + OpenVSP/VSPAERO) & 6-DoF Baseline Cross-Validation",
        color="#f8fafc",
        fontsize=14.5,
        fontweight="bold",
        y=0.96,
    )
    fig.text(
        0.5,
        0.922,
        "Subsonic WVR Reference (M=0.45, Alt=5,000 m) | Baseline: NASA TP-1538 (F-16), TM-110216 HARV (F/A-18), JSBSim (F-15) | New: KAI T-50 & KF-21",
        ha="center",
        color="#94a3b8",
        fontsize=10.0,
    )

    # Panel (a): F-16 / F/A-18 / F-15 CLa comparison (Baseline vs AVL vs VSPAERO)
    ax = axes[0, 0]
    ref_ids = ["fighter_f16", "fighter_fa18", "fighter_f15"]
    ref_labels = ["F-16C\n(TP-1538)", "F/A-18C\n(HARV)", "F-15C\n(JSBSim)"]
    x = np.arange(len(ref_ids))
    w = 0.25
    base_cla = [BASELINE_6DOF[i]["CLa"] for i in ref_ids]
    avl_cla = [avl_summary[i]["avl_derivatives"]["CLa"] for i in ref_ids]
    vsp_cla = [vsp_summary.get(i, {}).get("vspaero_stab", {}).get("CLa", np.nan) for i in ref_ids]

    b1 = ax.bar(x - w, base_cla, width=w, color="#38bdf8", label="6-DoF Baseline (Wind Tunnel/FDM)")
    b2 = ax.bar(x, avl_cla, width=w, color="#f59e0b", label="MIT AVL 3.52 (Multi-Section VLM)")
    b3 = ax.bar(x + w, vsp_cla, width=w, color="#34d399", label="OpenVSP/VSPAERO (VLM)")
    for bars in (b1, b2, b3):
        for bar in bars:
            h = bar.get_height()
            if np.isfinite(h):
                ax.text(bar.get_x() + bar.get_width() / 2, h + 0.08, f"{h:.2f}", ha="center", va="bottom", color="#e2e8f0", fontsize=8.5)
    ax.set_xticks(x)
    ax.set_xticklabels(ref_labels)
    ax.set_ylabel("CL_alpha (1/rad)", color="#e2e8f0", fontsize=10)
    ax.set_ylim(0, 6.2)
    ax.set_title("(a) Lift-Curve Slope Cross-Validation (F-16 / F/A-18 / F-15)", color="#f1f5f9", fontsize=11, fontweight="bold", pad=8)
    ax.legend(loc="upper right", facecolor="#1e293b", edgecolor="#475569", labelcolor="#e2e8f0", fontsize=8.5)

    # Panel (b): Baseline vs AVL Relative Error (%) across key derivatives
    ax = axes[0, 1]
    metrics = ["CLa", "Cnb", "Clb", "ld_max"]
    m_labels = ["CL_a", "Cn_b", "Cl_b", "L/D_max"]
    xm = np.arange(len(metrics))
    wm = 0.25
    colors = ["#38bdf8", "#a78bfa", "#fb7185"]
    for idx, (fid, lbl) in enumerate(zip(ref_ids, ["F-16C", "F/A-18C", "F-15C"])):
        cv = avl_summary[fid]["cross_validation_vs_baseline"]
        errs = [cv[m]["rel_err_pct"] if m in cv else 0.0 for m in metrics]
        bars = ax.bar(xm + (idx - 1) * wm, errs, width=wm, color=colors[idx], label=lbl)
        for bar, val in zip(bars, errs):
            y_pos = val + (1.5 if val >= 0 else -1.5)
            va = "bottom" if val >= 0 else "top"
            ax.text(bar.get_x() + bar.get_width() / 2, y_pos, f"{val:+.0f}%", ha="center", va=va, color="#e2e8f0", fontsize=7.8)
    ax.axhline(0, color="#e2e8f0", linewidth=0.9)
    ax.axhspan(-20, 20, color="#22c55e", alpha=0.09, label="VLM +/-20% Engineering Band")
    ax.set_xticks(xm)
    ax.set_xticklabels(m_labels)
    ax.set_ylabel("MIT AVL vs 6-DoF Baseline Error (%)", color="#e2e8f0", fontsize=10)
    ax.set_ylim(-68, 48)
    ax.set_title("(b) MIT AVL vs 6-DoF Baseline Relative Error (%)", color="#f1f5f9", fontsize=11, fontweight="bold", pad=8)
    ax.legend(loc="upper right", facecolor="#1e293b", edgecolor="#475569", labelcolor="#e2e8f0", fontsize=8.3, ncol=2)

    # Panel (c): All 5 Fighters Longitudinal Stability Map (CLa vs Static Margin %)
    ax = axes[1, 0]
    all_ids = ["fighter_f16", "fighter_fa18", "fighter_f15", "fighter_t50", "fighter_kf21"]
    short_names = ["F-16C", "F/A-18C", "F-15C", "KAI T-50", "KAI KF-21"]
    pt_colors = ["#38bdf8", "#a78bfa", "#fb7185", "#f59e0b", "#34d399"]
    ax.axvline(0.0, color="#f43f5e", linestyle="--", linewidth=1.2, alpha=0.8)
    ax.axvspan(-8, 0, color="#f43f5e", alpha=0.08, label="RSS (FBW Relaxed Stability)")
    ax.axvspan(0, 14, color="#38bdf8", alpha=0.06, label="Conventional Positive Stability")

    offsets = [(0.4, 0.08), (0.4, 0.08), (0.4, -0.14), (0.4, 0.06), (0.4, -0.16)]
    for fid, sname, col, (dx_t, dy_t) in zip(all_ids, short_names, pt_colors, offsets):
        sm = avl_summary[fid]["derived_6dof"]["static_margin_pct"]
        cla = avl_summary[fid]["avl_derivatives"]["CLa"]
        ax.scatter(sm, cla, s=140, color=col, edgecolor="#f8fafc", linewidth=1.2, zorder=5)
        ax.text(sm + dx_t, cla + dy_t, f"{sname}\n(SM={sm:+.1f}%)", color="#f8fafc", fontsize=8.8, fontweight="bold")
    ax.set_xlabel("Static Margin SM = (Xnp - Xcg) / c_ref (%)", color="#e2e8f0", fontsize=10)
    ax.set_ylabel("Lift-Curve Slope CL_alpha (1/rad)", color="#e2e8f0", fontsize=10)
    ax.set_xlim(-6.5, 13.5)
    ax.set_ylim(4.2, 5.75)
    ax.set_title("(c) All 5 Fighters Longitudinal Stability Map (MIT AVL)", color="#f1f5f9", fontsize=11, fontweight="bold", pad=8)
    ax.legend(loc="lower right", facecolor="#1e293b", edgecolor="#475569", labelcolor="#e2e8f0", fontsize=8.5)

    # Panel (d): All 5 Fighters Cnb, -Clb, and L/D_max comparison
    ax = axes[1, 1]
    x5 = np.arange(len(all_ids))
    w5 = 0.28
    cnb_v = [avl_summary[i]["avl_derivatives"]["Cnb"] for i in all_ids]
    clb_neg = [-avl_summary[i]["avl_derivatives"]["Clb"] for i in all_ids]
    ld_v = [avl_summary[i]["derived_6dof"]["ld_max"] for i in all_ids]

    ax.bar(x5 - w5 / 2, cnb_v, width=w5, color="#38bdf8", label="Cn_beta (Weathercock)")
    ax.bar(x5 + w5 / 2, clb_neg, width=w5, color="#f59e0b", label="-Cl_beta (Dihedral Effect)")
    ax.set_xticks(x5)
    ax.set_xticklabels(short_names)
    ax.set_ylabel("Lateral-Directional Derivatives (1/rad)", color="#e2e8f0", fontsize=10)
    ax.set_ylim(0, 0.24)

    ax2 = ax.twinx()
    ax2.plot(x5, ld_v, color="#34d399", marker="o", linewidth=2.2, markersize=7, label="L/D_max (Subsonic)")
    for xi, lv in zip(x5, ld_v):
        ax2.text(
            xi,
            lv + 0.28,
            f"{lv:.2f}",
            ha="center",
            color="#34d399",
            fontsize=8.6,
            fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.18", facecolor="#0e141f", edgecolor="none", alpha=0.82),
        )
    ax2.set_ylabel("Subsonic L/D_max", color="#34d399", fontsize=10)
    ax2.set_ylim(5.2, 10.4)
    ax2.tick_params(axis="y", colors="#34d399")
    ax2.spines["right"].set_color("#34d399")

    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", facecolor="#1e293b", edgecolor="#475569", labelcolor="#e2e8f0", fontsize=8.2)
    ax.set_title("(d) All 5 Fighters Directional Stability & L/D_max", color="#f1f5f9", fontsize=11, fontweight="bold", pad=8)

    out_path = IMG_DIR / "fighter_5aircraft_aero_validation.png"
    fig.savefig(out_path, dpi=160, facecolor=fig.get_facecolor())
    plt.close(fig)
    return out_path


def main() -> None:
    avl_summary = json.loads((DATA_ROOT / "fighter_avl_summary.json").read_text(encoding="utf-8"))
    vsp_path = DATA_ROOT / "fighter_vspaero_summary.json"
    vsp_summary = json.loads(vsp_path.read_text(encoding="utf-8")) if vsp_path.exists() else {}

    for fid in PHOTO_CFG:
        p = _render_photo_vs_avl(fid, avl_summary[fid], vsp_summary.get(fid))
        print(f"[PNG] {p.relative_to(REPO_ROOT)}")

    dash = _render_validation_dashboard(avl_summary, vsp_summary)
    print(f"[PNG] {dash.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()

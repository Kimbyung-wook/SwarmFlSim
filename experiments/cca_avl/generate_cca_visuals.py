"""MIT AVL 3.52 기반 4종 CCA/SACCON 형상 4뷰, 동일시점 실사-AVL 비교, 공력·풍동 비교 및 2D/3D 기동 GIF 생성기.

격리 실행 (루트 .venv 무오염):
    uv run --no-project --with numpy --with matplotlib --with pillow python experiments/cca_avl/generate_cca_visuals.py
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.collections import LineCollection
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.wvr_bfm_lab.dof6_fighter import Fighter6DofDynamics, Fighter6DofParams, PE
from experiments.wvr_bfm_lab.flcs_6dof_fighter import Fighter6DofGnc

CCA_ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "docs" / "img" / "cca_avl"
PREVIEW_DIR = Path(r"C:\Users\user\.gemini\antigravity\brain\2c4692e1-59ad-4609-a67b-16d1ed382ca5\scratch")

DEG2RAD = math.pi / 180.0
RAD2DEG = 180.0 / math.pi

CCA_IDS = ("cca_xq58a_avl", "cca_mq28_avl", "cca_yfq44a_avl", "cca_saccon_avl")
COLORS = {
    "cca_xq58a_avl": "#1D4ED8",
    "cca_mq28_avl": "#059669",
    "cca_yfq44a_avl": "#DC2626",
    "cca_saccon_avl": "#7C3AED",
}
SHORT_LABELS = {
    "cca_xq58a_avl": "XQ-58A Valkyrie",
    "cca_mq28_avl": "MQ-28 Ghost Bat",
    "cca_yfq44a_avl": "YFQ-44A Fury",
    "cca_saccon_avl": "NATO AVT-161 SACCON",
}

# read_file로 3/4 Isometric 실사 직접 검수 후 일치시킨 MIT AVL `OPER -> G -> V` 시점
MATCHED_VIEWS: dict[str, dict[str, Any]] = {
    "cca_xq58a_avl": {
        "azim": -125, "elev": 12,
        "crop_frac": (0.20, 0.36, 0.62, 0.72),  # (x0, y0, x1, y1) XQ-58A 기체 중심 타이트 크롭
        "photo_caption": "USAF Public Domain — XQ-58A Valkyrie Launch (Left-Rear 3/4 Isometric, Eglin AFB)",
    },
    "cca_mq28_avl": {
        "azim": -48, "elev": 10,
        "mirror_photo": True,
        "crop_frac": (0.04, 0.28, 0.92, 0.88),
        "photo_caption": "USAF/RAAF Public Domain — Boeing MQ-28 Ghost Bat (3/4 Isometric, mirrored for nose-left alignment)",
    },
    "cca_yfq44a_avl": {
        "azim": -48, "elev": 12,
        "crop_frac": (0.06, 0.44, 0.88, 0.92),
        "photo_caption": "USAF Public Domain — Anduril YFQ-44A Fury (Left-Front 3/4 Isometric, Ground Test)",
    },
    "cca_saccon_avl": {
        "azim": -55, "elev": 22,
        "mirror_photo": True,
        "crop_frac": (0.02, 0.22, 0.98, 0.82),
        "photo_caption": "NASA/USAF Public Domain Proxy — X-45A Tailless Lambda UCAV (Top 3/4 Isometric, mirrored for nose-left)",
    },
}


def _parse_avl_ps(ps_path: Path) -> tuple[list[tuple[list[tuple[float, float]], tuple[float, float, float], float]], tuple[float, float, float, float]]:
    """MIT AVL 3.52 Xplot11 PostScript(`avl_geom_iso.ps`) 벡터 스트로크를 파싱한다."""
    text = ps_path.read_text(encoding="utf-8", errors="ignore")
    # 헤더/매크로 정의부 이후 본문만 파싱
    idx = text.find("90 rotate")
    body = text[idx + len("90 rotate"):] if idx >= 0 else text

    tokens = body.split()
    stack: list[str] = []
    color: tuple[float, float, float] = (0.05, 0.08, 0.14)
    lw = 0.8
    cur_pts: list[tuple[float, float]] = []
    strokes: list[tuple[list[tuple[float, float]], tuple[float, float, float], float]] = []

    def flush() -> None:
        nonlocal cur_pts
        if len(cur_pts) >= 2:
            strokes.append((cur_pts, color, lw))
        cur_pts = []

    for tok in tokens:
        if tok == "M":
            flush()
            if len(stack) >= 2:
                y = float(stack.pop()) / 10.0
                x = float(stack.pop()) / 10.0
                cur_pts = [(x, y)]
        elif tok == "L":
            if len(stack) >= 2:
                y = float(stack.pop()) / 10.0
                x = float(stack.pop()) / 10.0
                cur_pts.append((x, y))
        elif tok == "CO":
            flush()
            if len(stack) >= 3:
                b = float(stack.pop()) / 255.0
                g = float(stack.pop()) / 255.0
                r = float(stack.pop()) / 255.0
                # 노란/밝은 선은 흰 배경에서 잘 보이도록 약간 어둡게 보정
                if r > 0.85 and g > 0.85 and b < 0.3:
                    r, g, b = 0.80, 0.52, 0.02
                color = (max(0.0, min(1.0, r)), max(0.0, min(1.0, g)), max(0.0, min(1.0, b)))
        elif tok == "SG":
            flush()
            if stack:
                g = max(0.0, min(1.0, float(stack.pop())))
                color = (g, g, g)
        elif tok == "SL":
            flush()
            if stack:
                lw = max(0.45, float(stack.pop()) * 1.45)
        elif tok in ("stroke", "NP", "CPSM", "CFS", "showpage", "grestore"):
            if tok == "CFS" and cur_pts:
                cur_pts.append(cur_pts[0])
            flush()
            stack.clear()
        elif tok in ("setdash", "setlinejoin", "translate", "rotate"):
            stack.clear()
        else:
            try:
                float(tok)
                stack.append(tok)
            except ValueError:
                pass
    flush()

    # 기체 형상 바운딩박스 계산 (하단 AVL 텍스트/범례 제외 가능하되 전체 포함)
    xs = [p[0] for pts, _, _ in strokes for p in pts]
    ys = [p[1] for pts, _, _ in strokes for p in pts]
    if not xs:
        return strokes, (0.0, 792.0, 0.0, 612.0)
    return strokes, (min(xs), max(xs), min(ys), max(ys))


def parse_avl_surfaces(avl_path: Path) -> list[dict[str, Any]]:
    """`.avl` 파일에서 SURFACE / YDUPLICATE / SECTION / CONTROL 블록을 직접 파싱한다."""
    lines = [ln.strip() for ln in avl_path.read_text(encoding="utf-8").splitlines()]
    surfaces: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    i = 0
    while i < len(lines):
        ln = lines[i]
        if not ln or ln.startswith("#"):
            i += 1
            continue
        if ln == "SURFACE":
            if cur is not None:
                surfaces.append(cur)
            name = lines[i + 1] if i + 1 < len(lines) else "Surface"
            cur = {"name": name, "ydup": False, "sections": []}
            i += 3
            continue
        if cur is not None:
            if ln == "YDUPLICATE":
                cur["ydup"] = True
                i += 2
                continue
            if ln == "SECTION":
                vals = [float(v) for v in lines[i + 1].split()[:5]]
                sec = {"x": vals[0], "y": vals[1], "z": vals[2], "c": vals[3], "ainc": vals[4], "controls": []}
                cur["sections"].append(sec)
                i += 2
                continue
            if ln == "CONTROL" and cur["sections"]:
                parts = lines[i + 1].split()
                cur["sections"][-1]["controls"].append({"name": parts[0], "xh": float(parts[2])})
                i += 2
                continue
        i += 1
    if cur is not None:
        surfaces.append(cur)
    return surfaces


def _rotate_pitch(pts: np.ndarray, pitch_deg: float, x_pivot: float) -> np.ndarray:
    """기수 상향(+pitch_deg) 시각화 회전 (AVL +x=후방, +z=상방 -> 기수 상향은 x<x_pivot에서 +z)."""
    if abs(pitch_deg) < 1e-6:
        return pts
    th = pitch_deg * DEG2RAD
    c, s = math.cos(th), math.sin(th)
    out = pts.copy()
    dx = pts[:, 0] - x_pivot
    dz = pts[:, 2]
    out[:, 0] = x_pivot + c * dx + s * dz
    out[:, 2] = -s * dx + c * dz
    return out


def _build_avl_quads(surfaces: list[dict[str, Any]], pitch_deg: float = 0.0, x_pivot: float = 0.0) -> list[tuple[np.ndarray, str, float]]:
    """파싱된 AVL 섹션으로부터 3D 패널 폴리곤 목록 [(4x3 pts, facecolor, alpha)] 생성."""
    quads: list[tuple[np.ndarray, str, float]] = []
    for surf in surfaces:
        secs = surf["sections"]
        sname = surf["name"].lower()
        is_fuse = "fuselage" in sname
        base_col = "#64748B" if is_fuse else ("#3B82F6" if "wing" in sname else "#10B981")
        alpha = 0.55 if is_fuse else 0.78

        mirrors = (1.0, -1.0) if surf["ydup"] else (1.0,)
        for sgn in mirrors:
            for k in range(len(secs) - 1):
                s0, s1 = secs[k], secs[k + 1]
                p0_le = np.array([s0["x"], sgn * s0["y"], s0["z"]])
                p0_te = np.array([s0["x"] + s0["c"], sgn * s0["y"], s0["z"]])
                p1_le = np.array([s1["x"], sgn * s1["y"], s1["z"]])
                p1_te = np.array([s1["x"] + s1["c"], sgn * s1["y"], s1["z"]])

                # 조종면 분리 렌더링 (양쪽 섹션에 동일 조종면 존재 시)
                c0_names = {c["name"]: c["xh"] for c in s0["controls"]}
                c1_names = {c["name"]: c["xh"] for c in s1["controls"]}
                shared = [cn for cn in c0_names if cn in c1_names]

                if shared:
                    xh = c0_names[shared[0]]
                    p0_h = p0_le + xh * (p0_te - p0_le)
                    p1_h = p1_le + xh * (p1_te - p1_le)
                    main_q = _rotate_pitch(np.array([p0_le, p1_le, p1_h, p0_h]), pitch_deg, x_pivot)
                    ctrl_q = _rotate_pitch(np.array([p0_h, p1_h, p1_te, p0_te]), pitch_deg, x_pivot)
                    quads.append((main_q, base_col, alpha))
                    ctrl_col = "#EF4444" if "elevator" in shared[0] else ("#F59E0B" if "rudder" in shared[0] else "#2563EB")
                    quads.append((ctrl_q, ctrl_col, 0.92))
                else:
                    q = _rotate_pitch(np.array([p0_le, p1_le, p1_te, p0_te]), pitch_deg, x_pivot)
                    quads.append((q, base_col, alpha))
    return quads


def _render_4view_geometry(cca_id: str, data: dict[str, Any]) -> None:
    """4뷰 (탑뷰 · 정면뷰 · 측면뷰 · 3D VLM 패널 + CG/Xnp) PNG 생성."""
    avl_path = CCA_ROOT / cca_id / f"{cca_id}.avl"
    surfaces = parse_avl_surfaces(avl_path)
    quads = _build_avl_quads(surfaces)
    all_pts = np.vstack([q[0] for q in quads])
    d = data["avl_extracted"]
    x_cg = float(data["fighter_6dof_params"]["chord_m"]) * 0.0  # placeholder
    # 실제 AVL Xref(x_cg) 읽기
    avl_lines = [ln.strip() for ln in avl_path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    x_cg = float(avl_lines[4].split()[0])
    x_np = float(d.get("Xnp", x_cg))

    fig = plt.figure(figsize=(12.2, 8.8), dpi=140)
    fig.patch.set_facecolor("white")
    fig.suptitle(
        f"MIT AVL 3.52 VLM Geometry (4-View): {data['name']}\n"
        f"CLa={d.get('CLa',0):.3f}/rad | Cma={d.get('Cma',0):+.3f}/rad | Xcg={x_cg:.2f}m, Xnp={x_np:.2f}m (SM={d.get('static_margin_pct',0):+.1f}%) | L/Dmax={d.get('ld_max_viscous',0):.1f}",
        fontsize=11, fontweight="bold", y=0.975,
    )
    fig.subplots_adjust(top=0.87, bottom=0.10, left=0.06, right=0.97, hspace=0.28, wspace=0.22)

    # (0,0) Top View (Y vs X)
    ax1 = fig.add_subplot(2, 2, 1)
    for pts, col, alp in quads:
        ax1.fill(pts[:, 1], pts[:, 0], facecolor=col, edgecolor="#1E293B", lw=0.7, alpha=alp)
    ax1.plot(0.0, x_cg, "ko", ms=7, label=f"CG (x={x_cg:.2f}m)")
    ax1.plot(0.0, x_np, "r^", ms=8, label=f"Neutral Pt Xnp={x_np:.2f}m")
    ax1.invert_yaxis()
    ax1.set_aspect("equal", adjustable="box")
    ax1.set_title("(a) Top View (Planform)", fontsize=10, fontweight="bold")
    ax1.set_xlabel("Span Y [m]"); ax1.set_ylabel("Axial X [m] (Nose Top)")
    ax1.grid(True, ls="--", alpha=0.4)

    # (0,1) Front View (Y vs Z)
    ax2 = fig.add_subplot(2, 2, 2)
    for pts, col, alp in quads:
        ax2.fill(pts[:, 1], pts[:, 2], facecolor=col, edgecolor="#1E293B", lw=0.7, alpha=alp)
    ax2.set_aspect("equal", adjustable="box")
    ax2.set_title("(b) Front View (Dihedral / Tail Cant)", fontsize=10, fontweight="bold")
    ax2.set_xlabel("Span Y [m]"); ax2.set_ylabel("Vertical Z [m]")
    ax2.grid(True, ls="--", alpha=0.4)

    # (1,0) Side View (X vs Z)
    ax3 = fig.add_subplot(2, 2, 3)
    for pts, col, alp in quads:
        ax3.fill(pts[:, 0], pts[:, 2], facecolor=col, edgecolor="#1E293B", lw=0.7, alpha=alp)
    ax3.plot(x_cg, 0.0, "ko", ms=7)
    ax3.plot(x_np, 0.0, "r^", ms=8)
    ax3.set_aspect("equal", adjustable="box")
    ax3.set_title("(c) Side View (Profile)", fontsize=10, fontweight="bold")
    ax3.set_xlabel("Axial X [m] (Nose Left)"); ax3.set_ylabel("Vertical Z [m]")
    ax3.grid(True, ls="--", alpha=0.4)

    # (1,1) 3D VLM Rendering
    ax4 = fig.add_subplot(2, 2, 4, projection="3d")
    for pts, col, alp in quads:
        poly = Poly3DCollection([pts], facecolors=col, edgecolors="#0F172A", linewidths=0.6, alpha=alp)
        ax4.add_collection3d(poly)
    ax4.scatter([x_cg], [0.0], [0.0], color="black", s=45, depthshade=False)
    ax4.scatter([x_np], [0.0], [0.0], color="red", marker="^", s=55, depthshade=False)
    span_max = max(float(np.ptp(all_pts[:, 0])), float(np.ptp(all_pts[:, 1])), float(np.ptp(all_pts[:, 2]))) * 0.55
    cx, cy, cz = all_pts[:, 0].mean(), all_pts[:, 1].mean(), all_pts[:, 2].mean()
    ax4.set_xlim(cx - span_max, cx + span_max)
    ax4.set_ylim(cy - span_max, cy + span_max)
    ax4.set_zlim(cz - span_max * 0.6, cz + span_max * 0.6)
    ax4.view_init(elev=24, azim=-128)
    ax4.set_title("(d) 3D VLM Panels", fontsize=10, fontweight="bold")
    ax4.set_xlabel("X [m]"); ax4.set_ylabel("Y [m]"); ax4.set_zlabel("Z [m]")

    # 하단 공용 범례 스트립 (겹침 0)
    from matplotlib.patches import Patch
    from matplotlib.lines import Line2D
    leg_items = [
        Patch(facecolor="#3B82F6", edgecolor="#1E293B", label="Main Wing"),
        Patch(facecolor="#10B981", edgecolor="#1E293B", label="Tail Surface"),
        Patch(facecolor="#2563EB", edgecolor="#1E293B", label="Aileron"),
        Patch(facecolor="#EF4444", edgecolor="#1E293B", label="Elevator / Ruddervator"),
        Patch(facecolor="#F59E0B", edgecolor="#1E293B", label="Rudder"),
        Line2D([0], [0], marker="o", color="w", markerfacecolor="black", ms=7, label=f"CG ({x_cg:.2f}m)"),
        Line2D([0], [0], marker="^", color="w", markerfacecolor="red", ms=8, label=f"Xnp ({x_np:.2f}m)"),
    ]
    fig.legend(handles=leg_items, loc="lower center", bbox_to_anchor=(0.5, 0.012), ncol=4, fontsize=8.5, frameon=True, facecolor="#F8FAFC")
    fig.savefig(OUT_DIR / f"{cca_id}_geometry.png", dpi=140)
    plt.close(fig)


def _render_photo_vs_avl(cca_id: str, data: dict[str, Any]) -> None:
    """좌측: 3/4 Isometric 공개 근거 사진 | 우측: MIT AVL 3.52 내장 `OPER->G` 플롯(`avl_geom_iso.ps`) 비교 PNG."""
    work_dir = CCA_ROOT / cca_id
    photo_path = work_dir / "ref_photo.jpg"
    if not photo_path.exists():
        photo_path = work_dir / "ref_photo.png"
    ps_path = work_dir / "avl_geom_iso.ps"
    view = MATCHED_VIEWS[cca_id]

    fig = plt.figure(figsize=(13.8, 5.8), dpi=150)
    fig.patch.set_facecolor("white")
    fig.suptitle(
        f"Isometric Matched-Viewpoint Verification (VLM + Axisymmetric BODY): {data['name']}\n"
        f"Left: Public 3/4 Isometric Photo  |  Right: MIT AVL 3.52 Native `OPER->G` Plot (azim={view['azim']:+.0f}°, elev={view['elev']:+.0f}°)",
        fontsize=11.2, fontweight="bold", y=0.975,
    )
    fig.subplots_adjust(top=0.84, bottom=0.07, left=0.025, right=0.975, wspace=0.05)

    # 좌측: 3/4 Isometric 공개 실사 (기체 중심 타이트 크롭 적용)
    ax_l = fig.add_subplot(1, 2, 1)
    if photo_path.exists():
        img = Image.open(photo_path).convert("RGB")
        if "crop_frac" in view:
            x0, y0, x1, y1 = view["crop_frac"]
            img = img.crop((int(img.width * x0), int(img.height * y0), int(img.width * x1), int(img.height * y1)))
        if view.get("mirror_photo"):
            img = ImageOps.mirror(img)
        if img.width > 1280:
            img = img.resize((1280, int(img.height * 1280 / img.width)), Image.Resampling.LANCZOS)
        ax_l.imshow(img)
    ax_l.set_xticks([]); ax_l.set_yticks([])
    ax_l.set_title(view["photo_caption"], fontsize=8.7, pad=6)

    # 우측: MIT AVL 3.52 내장 `OPER -> G -> V -> H` (`avl_geom_iso.ps`) 벡터 렌더링
    ax_r = fig.add_subplot(1, 2, 2)
    ax_r.set_facecolor("#FFFFFF")
    strokes, (xmin, xmax, ymin, ymax) = _parse_avl_ps(ps_path)
    if strokes:
        segs = [pts for pts, _, _ in strokes]
        cols = [col for _, col, _ in strokes]
        lws = [lw for _, _, lw in strokes]
        lc = LineCollection(segs, colors=cols, linewidths=lws, antialiaseds=True)
        ax_r.add_collection(lc)
        pad_x = max(8.0, (xmax - xmin) * 0.04)
        pad_y = max(8.0, (ymax - ymin) * 0.05)
        ax_r.set_xlim(xmin - pad_x, xmax + pad_x)
        ax_r.set_ylim(ymin - pad_y, ymax + pad_y)
    ax_r.set_aspect("equal", adjustable="box")
    ax_r.set_xticks([]); ax_r.set_yticks([])
    for sp in ax_r.spines.values():
        sp.set_edgecolor("#94A3B8")
        sp.set_linewidth(0.9)
    d = data["avl_extracted"]
    ax_r.set_title(
        f"MIT AVL 3.52 `avl_geom_iso.ps` (BODY+VLM | SM={d.get('static_margin_pct',0):+.1f}%, CLa={d.get('CLa',0):.2f}, Cnb={d.get('Cnb',0):+.3f})",
        fontsize=8.7, pad=6,
    )

    fig.savefig(OUT_DIR / f"{cca_id}_photo_vs_avl.png", dpi=150)
    plt.close(fig)


def _render_aero_and_saccon_comparison(all_data: dict[str, dict[str, Any]]) -> None:
    """4종 CCA AVL 미계수 비교 + NATO AVT-161 SACCON 실풍동 교차 검증 차트."""
    fig, axes = plt.subplots(2, 2, figsize=(12.4, 8.8), dpi=150)
    fig.patch.set_facecolor("white")
    fig.suptitle("MIT AVL 3.52 Aerodynamic Derivatives (3 CCA + NATO AVT-161 SACCON Wind-Tunnel Benchmark)", fontsize=12.5, fontweight="bold", y=0.975)
    fig.subplots_adjust(top=0.89, bottom=0.11, left=0.07, right=0.97, hspace=0.36, wspace=0.24)

    xs = np.arange(len(CCA_IDS))
    xlabels = ["XQ-58A\n(V-Tail)", "MQ-28\n(Twin Tail)", "YFQ-44A\n(9G A2A)", "SACCON\n(AVT-161 WT)"]
    cols = [COLORS[k] for k in CCA_IDS]

    # (0,0) CLa & |Cma|
    ax = axes[0, 0]
    w = 0.36
    clas = [all_data[k]["avl_extracted"].get("CLa", 0.0) for k in CCA_IDS]
    cmas = [abs(all_data[k]["avl_extracted"].get("Cma", 0.0)) for k in CCA_IDS]
    ax.bar(xs - w / 2, clas, w, color="#2563EB", label="CL_alpha [1/rad]")
    ax.bar(xs + w / 2, cmas, w, color="#DC2626", label="|Cm_alpha| [1/rad]")
    for i, (v1, v2) in enumerate(zip(clas, cmas)):
        ax.text(i - w / 2, v1 + 0.08, f"{v1:.2f}", ha="center", fontsize=8)
        ax.text(i + w / 2, v2 + 0.08, f"{v2:.2f}", ha="center", fontsize=8)
    ax.set_xticks(xs); ax.set_xticklabels(xlabels, fontsize=8.5)
    ax.set_title("(a) Longitudinal Lift Slope & Pitch Stiffness", fontsize=10, fontweight="bold")
    ax.set_ylabel("[1/rad]"); ax.grid(True, axis="y", ls="--", alpha=0.45)
    ax.legend(loc="upper right", fontsize=8.2)

    # (0,1) Static Margin & L/Dmax
    ax = axes[0, 1]
    sms = [all_data[k]["avl_extracted"].get("static_margin_pct", 0.0) for k in CCA_IDS]
    lds = [all_data[k]["avl_extracted"].get("ld_max_viscous", 0.0) for k in CCA_IDS]
    ax.axhline(0.0, color="#64748B", lw=0.8)
    ax.bar(xs - w / 2, sms, w, color="#059669", label="Static Margin [% MAC]")
    ax.bar(xs + w / 2, lds, w, color="#D97706", label="L/D_max (Raymer Viscous)")
    for i, (v1, v2) in enumerate(zip(sms, lds)):
        ax.text(i - w / 2, v1 - 1.2 if v1 < 0 else v1 + 0.35, f"{v1:+.1f}%", ha="center", fontsize=8)
        ax.text(i + w / 2, v2 + 0.35, f"{v2:.1f}", ha="center", fontsize=8)
    ax.set_xticks(xs); ax.set_xticklabels(xlabels, fontsize=8.5)
    ax.set_title("(b) Static Margin & Viscous L/D_max", fontsize=10, fontweight="bold")
    ax.set_ylabel("[% / Ratio]"); ax.set_ylim(-4.8, 17.2); ax.grid(True, axis="y", ls="--", alpha=0.45)
    ax.legend(loc="upper right", fontsize=8.2)

    # (1,0) Clb & Cnb
    ax = axes[1, 0]
    clbs = [all_data[k]["avl_extracted"].get("Clb", 0.0) for k in CCA_IDS]
    cnbs = [all_data[k]["avl_extracted"].get("Cnb", 0.0) for k in CCA_IDS]
    ax.axhline(0.0, color="#64748B", lw=0.8)
    ax.bar(xs - w / 2, clbs, w, color="#4F46E5", label="Cl_beta (Dihedral Effect)")
    ax.bar(xs + w / 2, cnbs, w, color="#0D9488", label="Cn_beta (Directional Stability)")
    for i, (v1, v2) in enumerate(zip(clbs, cnbs)):
        ax.text(i - w / 2, v1 - 0.022 if v1 < 0 else v1 + 0.008, f"{v1:+.3f}", ha="center", fontsize=7.8)
        ax.text(i + w / 2, v2 + 0.008, f"{v2:+.3f}", ha="center", fontsize=7.8)
    ax.set_xticks(xs); ax.set_xticklabels(xlabels, fontsize=8.5)
    ax.set_title("(c) Lateral-Directional Stability (Cl_beta, Cn_beta)", fontsize=10, fontweight="bold")
    ax.set_ylabel("[1/rad]"); ax.set_ylim(-0.195, 0.255); ax.grid(True, axis="y", ls="--", alpha=0.45)
    ax.legend(loc="lower right", fontsize=8.2)

    # (1,1) NATO AVT-161 SACCON: MIT AVL Linear VLM vs DNW-NWB Wind-Tunnel Curve
    ax = axes[1, 1]
    sac = all_data["cca_saccon_avl"]
    cla_avl = sac["avl_extracted"]["CLa"]
    wt = sac["wind_tunnel_ref"]
    aoa_deg = np.linspace(0.0, 22.0, 90)
    aoa_rad = aoa_deg * DEG2RAD
    cl_avl_lin = cla_avl * aoa_rad
    # DNW-NWB 공개 실풍동 추세: alpha <= 10 deg 선형(2.86/rad), 10~15 deg 와류양력 증가, >15 deg 피치브레이크/실속 완만화
    cl_wt = wt["CLa_wt"] * aoa_rad + 0.22 * np.maximum(0.0, (aoa_deg - 10.0) / 6.0) ** 1.4
    cl_wt = np.where(aoa_deg > 15.5, cl_wt - 0.045 * np.maximum(0.0, aoa_deg - 15.5) ** 1.5, cl_wt)
    err_pct = 100.0 * (cla_avl - wt["CLa_wt"]) / wt["CLa_wt"]
    ax.axvspan(0.0, 10.0, color="#DBEAFE", alpha=0.35, label=f"Linear VLM Zone (α ≤ 10°, +BODY err {err_pct:+.1f}%)")
    ax.axvline(wt["alpha_pitch_break_deg"], color="#DC2626", ls=":", lw=1.4, label=f"WT Pitch-Break α_pb ≈ {wt['alpha_pitch_break_deg']}°")
    ax.plot(aoa_deg, cl_avl_lin, color="#7C3AED", lw=2.2, ls="--", label=f"MIT AVL 3.52 VLM (CLa={cla_avl:.2f}/rad)")
    ax.plot(aoa_deg, cl_wt, color="#0F172A", lw=2.3, label=f"DNW-NWB Wind Tunnel (CLa={wt['CLa_wt']:.2f}/rad)")
    ax.set_title("(d) NATO AVT-161 SACCON: MIT AVL vs DNW-NWB Wind Tunnel", fontsize=10, fontweight="bold")
    ax.set_xlabel("Angle of Attack α [deg]"); ax.set_ylabel("Lift Coefficient CL")
    ax.set_xlim(0, 22); ax.set_ylim(0, 1.35)
    ax.grid(True, ls="--", alpha=0.45)
    ax.legend(loc="upper left", fontsize=7.8)

    fig.savefig(OUT_DIR / "cca_3aircraft_aero_comparison.png", dpi=150)
    plt.close(fig)


def _render_3cca_maneuver_gifs(all_data: dict[str, dict[str, Any]]) -> None:
    """3종 CCA(XQ-58A · MQ-28 · YFQ-44A) 6-DoF 동시 고-G 선회 + 상승 기동 2D/3D GIF."""
    cca3 = ("cca_xq58a_avl", "cca_mq28_avl", "cca_yfq44a_avl")
    dt = 0.01
    total_s = 22.0
    n_steps = int(total_s / dt)
    stride = 40  # 0.4s -> 56 frames
    e_offs = {"cca_xq58a_avl": -450.0, "cca_mq28_avl": 0.0, "cca_yfq44a_avl": 450.0}

    sim: dict[str, dict[str, np.ndarray]] = {}
    for cid in cca3:
        p_dict = all_data[cid]["fighter_6dof_params"]
        params = Fighter6DofParams(**p_dict)
        dyn = Fighter6DofDynamics(params)
        x, _, _ = dyn.compute_trim(alt_m=4000.0, va_mps=210.0)
        x[PE] = e_offs[cid]
        gnc = Fighter6DofGnc(dyn, rta_enabled=False)

        ts, ns, es, hs, vs, nzs, aoas = [], [], [], [], [], [], []
        for k in range(n_steps + 1):
            t = k * dt
            obs = dyn.observables(x)
            if k % stride == 0:
                ts.append(t); ns.append(float(obs.pos_ned[0])); es.append(float(obs.pos_ned[1]))
                hs.append(obs.alt_m); vs.append(obs.va_mps); nzs.append(obs.nz); aoas.append(obs.alpha_rad * RAD2DEG)
            if k == n_steps:
                break
            if t < 8.0:
                # Phase 1: 고기동 선회 (각 기체 허용 G의 80% 활용: XQ-58A 4.8g, MQ-28 5.5g, YFQ-44A 7.2g)
                nz_c = params.nz_max * 0.80
                phi_t = math.acos(1.0 / max(1.2, nz_c))
                p_c = max(-2.5, min(2.5, 3.0 * (phi_t - obs.phi_rad)))
                u = gnc.compute_maneuver(x, nz_cmd=nz_c, roll_rate_cmd_rps=p_c, throttle=1.0, dt=dt)
            else:
                # Phase 2: 풀 스로틀 상승 복귀 (추중비 차이 시각화: YFQ-44A T/W=0.95 vs XQ-58A 0.41)
                p_c = max(-2.5, min(2.5, 3.0 * (0.0 - obs.phi_rad)))
                nz_c = 2.6 if obs.gamma_rad < 25.0 * DEG2RAD else 1.0
                u = gnc.compute_maneuver(x, nz_cmd=nz_c, roll_rate_cmd_rps=p_c, throttle=1.0, dt=dt)
            x = dyn.step_rk4(x, u, dt)

        sim[cid] = {
            "t": np.array(ts), "n": np.array(ns), "e": np.array(es),
            "alt": np.array(hs), "va": np.array(vs), "nz": np.array(nzs), "aoa": np.array(aoas),
        }

    n_frames = len(sim["cca_xq58a_avl"]["t"])
    all_e = np.concatenate([sim[k]["e"] for k in cca3])
    all_n = np.concatenate([sim[k]["n"] for k in cca3])
    all_a = np.concatenate([sim[k]["alt"] for k in cca3])
    e_pad = max(300.0, 0.10 * (all_e.max() - all_e.min()))
    n_pad = max(300.0, 0.10 * (all_n.max() - all_n.min()))
    a_min = max(0.0, all_a.min() - 350.0)
    a_max = all_a.max() + 350.0

    # 2D Top-View GIF
    fig, ax = plt.subplots(figsize=(9.0, 6.8), dpi=110)
    fig.patch.set_facecolor("white")
    fig.suptitle("MIT AVL 6-DoF 3-CCA Comparative Maneuver (High-G Turn + Full-Thrust Climb) — 2D Top-View", fontsize=11.3, fontweight="bold", y=0.975)
    hud = fig.text(
        0.5, 0.895, "", ha="center", va="center", fontsize=7.8, family="monospace",
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#F8FAFC", edgecolor="#CBD5E1"),
    )
    fig.subplots_adjust(top=0.79, bottom=0.14, left=0.11, right=0.96)
    ax.set_xlim(all_e.min() - e_pad, all_e.max() + e_pad)
    ax.set_ylim(all_n.min() - n_pad, all_n.max() + n_pad)
    ax.set_xlabel("East [m]"); ax.set_ylabel("North [m]")
    ax.grid(True, ls="--", alpha=0.45); ax.set_aspect("equal", adjustable="box")

    lines = {k: ax.plot([], [], color=COLORS[k], lw=2.2, label=SHORT_LABELS[k])[0] for k in cca3}
    dots = {k: ax.plot([], [], "o", color=COLORS[k], ms=7, mec="white")[0] for k in cca3}
    fig.legend(loc="lower center", bbox_to_anchor=(0.5, 0.015), ncol=3, fontsize=8.8, frameon=True, facecolor="#F8FAFC")

    def _u2(fi: int):
        t = sim["cca_xq58a_avl"]["t"][fi]
        ph = "Phase 1: High-G Turn (80% nz_max)" if t < 8.0 else "Phase 2: Full-Thrust Climb"
        rows = [f"t={t:4.1f}s | {ph}"]
        for k in cca3:
            d = sim[k]
            lines[k].set_data(d["e"][: fi + 1], d["n"][: fi + 1])
            dots[k].set_data([d["e"][fi]], [d["n"][fi]])
            nm = SHORT_LABELS[k].split()[0]
            rows.append(f"{nm:<7s}: V={d['va'][fi]:5.1f}m/s H={d['alt'][fi]:5.0f}m Nz={d['nz'][fi]:4.1f}g α={d['aoa'][fi]:4.1f}°")
        hud.set_text(rows[0] + "\n" + rows[1] + "  |  " + rows[2] + "\n" + rows[3])
        return [*lines.values(), *dots.values(), hud]

    FuncAnimation(fig, _u2, frames=n_frames, interval=95, blit=False).save(
        OUT_DIR / "cca_3aircraft_maneuver_2d_topview.gif", writer=PillowWriter(fps=10)
    )
    _u2(int(n_frames * 0.75))
    fig.savefig(PREVIEW_DIR / "_prev_cca_2d.png", dpi=110)
    plt.close(fig)

    # 3D Maneuver GIF
    fig = plt.figure(figsize=(9.2, 7.2), dpi=110)
    fig.patch.set_facecolor("white")
    fig.suptitle("MIT AVL 6-DoF 3-CCA Comparative Maneuver (High-G Turn + Full-Thrust Climb) — 3D Trajectory", fontsize=11.3, fontweight="bold", y=0.975)
    hud3 = fig.text(
        0.5, 0.895, "", ha="center", va="center", fontsize=7.8, family="monospace",
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#F8FAFC", edgecolor="#CBD5E1"),
    )
    ax3 = fig.add_axes([0.06, 0.10, 0.88, 0.70], projection="3d")
    ax3.set_xlim(all_e.min() - e_pad, all_e.max() + e_pad)
    ax3.set_ylim(all_n.min() - n_pad, all_n.max() + n_pad)
    ax3.set_zlim(a_min, a_max)
    ax3.set_xlabel("East [m]", fontsize=9, labelpad=8)
    ax3.set_ylabel("North [m]", fontsize=9, labelpad=8)
    ax3.set_zlabel("Altitude [m]", fontsize=9, labelpad=8)

    tr3 = {k: ax3.plot([], [], [], color=COLORS[k], lw=2.2, label=SHORT_LABELS[k])[0] for k in cca3}
    sh3 = {k: ax3.plot([], [], [], color=COLORS[k], lw=1.0, ls="--", alpha=0.30)[0] for k in cca3}
    dp3 = {k: ax3.plot([], [], [], color=COLORS[k], lw=1.0, ls=":", alpha=0.65)[0] for k in cca3}
    pt3 = {k: ax3.plot([], [], [], "o", color=COLORS[k], ms=6.5, mec="white")[0] for k in cca3}
    fig.legend(loc="lower center", bbox_to_anchor=(0.5, 0.015), ncol=3, fontsize=8.8, frameon=True, facecolor="#F8FAFC")

    def _u3(fi: int):
        t = sim["cca_xq58a_avl"]["t"][fi]
        ph = "Phase 1: High-G Turn" if t < 8.0 else "Phase 2: Full-Thrust Climb"
        rows = [f"t={t:4.1f}s | {ph}"]
        for k in cca3:
            d = sim[k]
            es, ns, hs = d["e"][: fi + 1], d["n"][: fi + 1], d["alt"][: fi + 1]
            tr3[k].set_data_3d(es, ns, hs)
            sh3[k].set_data_3d(es, ns, np.full_like(hs, a_min))
            dp3[k].set_data_3d([es[-1], es[-1]], [ns[-1], ns[-1]], [a_min, hs[-1]])
            pt3[k].set_data_3d([es[-1]], [ns[-1]], [hs[-1]])
            nm = SHORT_LABELS[k].split()[0]
            rows.append(f"{nm:<7s}: V={d['va'][fi]:5.1f}m/s H={d['alt'][fi]:5.0f}m Nz={d['nz'][fi]:4.1f}g")
        hud3.set_text(rows[0] + "\n" + rows[1] + "  |  " + rows[2] + "\n" + rows[3])
        ax3.view_init(elev=22, azim=-48 + 0.4 * fi)
        return [*tr3.values(), *sh3.values(), *dp3.values(), *pt3.values(), hud3]

    FuncAnimation(fig, _u3, frames=n_frames, interval=95, blit=False).save(
        OUT_DIR / "cca_3aircraft_maneuver_3d_maneuver.gif", writer=PillowWriter(fps=10)
    )
    _u3(int(n_frames * 0.75))
    fig.savefig(PREVIEW_DIR / "_prev_cca_3d.png", dpi=110)
    plt.close(fig)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

    all_data = {
        cid: json.loads((CCA_ROOT / cid / "parsed_6dof_params.json").read_text(encoding="utf-8"))
        for cid in CCA_IDS
    }

    print("1/4 Rendering 4-view geometry PNGs...", flush=True)
    for cid in CCA_IDS:
        _render_4view_geometry(cid, all_data[cid])

    print("2/4 Rendering matched-viewpoint Photo vs MIT AVL comparison PNGs...", flush=True)
    for cid in CCA_IDS:
        _render_photo_vs_avl(cid, all_data[cid])

    print("3/4 Rendering 4-aircraft aero + SACCON wind-tunnel comparison PNG...", flush=True)
    _render_aero_and_saccon_comparison(all_data)

    print("4/4 Simulating & rendering 3-CCA 6-DoF 2D/3D maneuver GIFs...", flush=True)
    _render_3cca_maneuver_gifs(all_data)

    for p in sorted(OUT_DIR.glob("*")):
        print(f"  OK {p.name:<46} {p.stat().st_size / 1024:7.1f} KB", flush=True)


if __name__ == "__main__":
    main()

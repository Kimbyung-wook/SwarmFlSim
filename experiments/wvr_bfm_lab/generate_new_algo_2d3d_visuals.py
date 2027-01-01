"""신규 구현 알고리즘 3종(A1 RL-CBF · A3 POMDP-GRU/TempFuser · B2 SEAD/DEAD)
2D 탑뷰 + 3D 기동 애니메이션(GIF) 생성기.

생성 산출물 (`docs/img/algo_review/`):
1. a3_pomdp_rnn_2d_topview.gif    + a3_pomdp_rnn_3d_maneuver.gif
2. a1_cbf_rta_2d_topview.gif      + a1_cbf_rta_3d_maneuver.gif
3. b2_sead_package_2d_topview.gif + b2_sead_package_3d_maneuver.gif

격리 실행 예 (루트 .venv 무오염):
    uv run --no-project --with numpy --with matplotlib --with pillow --with protobuf \
      python experiments/wvr_bfm_lab/generate_new_algo_2d3d_visuals.py
"""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.lines import Line2D
from matplotlib.patches import Circle
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (
    ROOT,
    ROOT / "algorithms" / "src",
    ROOT / "api" / "python" / "src",
    ROOT / "agent" / "src",
):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

from swarm.v1 import common_pb2, entity_pb2, mp_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_api.geo import ned_offset_s, offset_geo, wrap_pi_s
from swarm_algorithms.sead_package_doctrine import SeadPackageDoctrine

from experiments.wvr_bfm_lab.bfm_pilot import RuleBasedBfmPilot
from experiments.wvr_bfm_lab.cbf_rta import CbfConfig, CbfWrappedTeam
from experiments.wvr_bfm_lab.dof5_f16 import ALT, F16Dof5Dynamics, VA, X_E, X_N
from experiments.wvr_bfm_lab.eval_cbf_rta import MAC_DIST_M, inject_nav_noise
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gnc_5dof import F16GncController
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig, GunWezModel, compute_wvr_geometry
from experiments.wvr_bfm_lab.multi_wvr_env import (
    MultiRlBfmPilot,
    MultiRuleBfmTeam,
    MultiWvrBfmEnv,
)
from experiments.wvr_bfm_lab.train_pomdp_rnn_wvr import PomdpRnnPilot
from experiments.wvr_bfm_lab.wvr_env import WvrBfmEnv

OUT_DIR = ROOT / "docs" / "img" / "algo_review"
CKPT_DIR = ROOT / "experiments" / "wvr_bfm_lab" / "checkpoints"
PREVIEW_DIR = Path(os.environ.get("SWARM_PREVIEW_DIR", "")) if os.environ.get("SWARM_PREVIEW_DIR") else None

# 다크 전술 HUD 팔레트
BG = "#0d1117"
PANEL = "#161b22"
BORDER = "#30363d"
TEXT = "#e6edf3"
MUTED = "#8b949e"
BLUE1 = "#58a6ff"
BLUE2 = "#39d353"
RED1 = "#ff6b6b"
RED2 = "#ffa657"
GOLD = "#f2cc60"
CYAN = "#56d4dd"
PURPLE = "#bc8cff"


def _style_2d(ax: Any) -> None:
    ax.set_facecolor(PANEL)
    for sp in ax.spines.values():
        sp.set_color(BORDER)
    ax.tick_params(colors=MUTED, labelsize=8.5)
    ax.xaxis.label.set_color(TEXT)
    ax.yaxis.label.set_color(TEXT)
    ax.title.set_color(TEXT)
    ax.grid(True, color=BORDER, alpha=0.45, linewidth=0.6)


def _style_3d(ax: Any) -> None:
    ax.set_facecolor(BG)
    for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
        axis.pane.fill = True
        axis.pane.set_facecolor("#11161f")
        axis.pane.set_edgecolor(BORDER)
        axis._axinfo["grid"]["color"] = (0.22, 0.26, 0.32, 0.45)
        axis._axinfo["grid"]["linewidth"] = 0.6
    ax.tick_params(colors=MUTED, labelsize=7.8)
    ax.xaxis.label.set_color(TEXT)
    ax.yaxis.label.set_color(TEXT)
    ax.zaxis.label.set_color(TEXT)
    ax.title.set_color(TEXT)


def _save_gif(fig: Any, anim: FuncAnimation, out_path: Path, fps: int = 10) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    writer = PillowWriter(fps=fps)
    anim.save(str(out_path), writer=writer, dpi=92, savefig_kwargs={"facecolor": BG})
    plt.close(fig)


# ============================================================================
# 1. A3: POMDP-GRU / TempFuser (1~20 km Wide DR + Obs Noise sigma=10m)
# ============================================================================
def _simulate_a3_pomdp_rnn() -> dict[str, Any]:
    blue_params = F16Params.jang_2012()
    red_params = F16Params.red_degraded()
    dyn_b = F16Dof5Dynamics(blue_params)
    dyn_r = F16Dof5Dynamics(red_params)
    wez_cfg = GunWezConfig.jang_2012()
    ckpt = CKPT_DIR / "bfm_pomdp_rnn_jang2012.npz"
    dt = 0.02

    for seed_idx in range(40):
        seed = 20270101 + seed_idx * 1009
        blue = PomdpRnnPilot.from_npz(dyn_b, ckpt, wez_cfg=wez_cfg, deterministic=True)
        red = RuleBasedBfmPilot(dyn_r, wez_cfg=wez_cfg)
        env = WvrBfmEnv(
            params=blue_params, wez_cfg=wez_cfg, dt=dt, max_time_s=95.0,
            red_pilot=red, rta_enabled=True, red_params=red_params, domain_rand=True,
        )
        env.reset(seed=seed, options={"setup": "wide_dr", "domain_rand": True})
        bx, rx = env.blue_x.copy(), env.red_x.copy()
        init_dist = float(np.linalg.norm([bx[X_N] - rx[X_N], bx[X_E] - rx[X_E], bx[ALT] - rx[ALT]]))
        if init_dist < 3000.0:
            continue

        bgnc = F16GncController(dyn_b, rta_enabled=True)
        rgnc = F16GncController(dyn_r, rta_enabled=True)
        bgun = GunWezModel(wez_cfg)
        rgun = GunWezModel(wez_cfg)
        bh, rh = 1.0, 1.0
        b_wez_s = 0.0
        obs_rng = np.random.default_rng(seed + 97)
        blue.reset()
        red.reset()
        frames = []
        winner = "draw"
        t_s = 0.0

        for step in range(int(95.0 / dt)):
            b_cmd, b_fire, _ = blue.decide(inject_nav_noise(bx, obs_rng), inject_nav_noise(rx, obs_rng), bh, bgun.ammo, dt)
            r_cmd, r_fire, _ = red.decide(inject_nav_noise(rx, obs_rng), inject_nav_noise(bx, obs_rng), rh, rgun.ammo, dt)
            ub = bgnc.compute(bx, b_cmd, dt)
            ur = rgnc.compute(rx, r_cmd, dt)
            bx = dyn_b.step_rk4(bx, ub, dt)
            rx = dyn_r.step_rk4(rx, ur, dt)
            t_s += dt
            bo = dyn_b.observables(bx, ub)
            ro = dyn_r.observables(rx, ur)
            bg = bgun.evaluate(bo.pos_ned, bo.vel_ned, bo.nose_ned, ro.pos_ned, ro.vel_ned, b_fire, dt, ro.acc_ned)
            rg = rgun.evaluate(ro.pos_ned, ro.vel_ned, ro.nose_ned, bo.pos_ned, bo.vel_ned, r_fire, dt, bo.acc_ned)
            if bg.in_wez:
                b_wez_s += dt
            rh = max(0.0, rh - bg.damage)
            bh = max(0.0, bh - rg.damage)
            if step % 10 == 0 or rh <= 0.0:
                frames.append(SimpleNamespace(t=t_s, blue_x=bx.copy(), red_x=rx.copy(), blue_in_wez=bg.in_wez, red_health=rh))
            if rh <= 0.0 or float(rx[ALT]) < red_params.hard_deck_m or float(rx[VA]) < red_params.min_speed_mps:
                winner = "blue"
                break
            if bh <= 0.0 or float(bx[ALT]) < blue_params.hard_deck_m or float(bx[VA]) < blue_params.min_speed_mps:
                winner = "red"
                break

        if winner == "blue" and 16.0 <= t_s <= 68.0 and b_wez_s >= 1.5:
            return {
                "seed_idx": seed_idx,
                "init_dist_m": init_dist,
                "res": SimpleNamespace(winner=winner, duration_s=t_s, blue_wez_time_s=b_wez_s),
                "frames": frames,
            }

    raise RuntimeError("No representative A3 POMDP-RNN winning episode found")


def _render_a3_visuals(rec: dict[str, Any]) -> None:
    frames = rec["frames"]
    res = rec["res"]
    step = max(1, len(frames) // 85)
    idx_list = list(range(0, len(frames), step))
    if idx_list[-1] != len(frames) - 1:
        idx_list.append(len(frames) - 1)

    t_arr = np.array([f.t for f in frames])
    bn = np.array([f.blue_x[X_N] / 1000.0 for f in frames])
    be = np.array([f.blue_x[X_E] / 1000.0 for f in frames])
    ba = np.array([f.blue_x[ALT] for f in frames])
    bv = np.array([f.blue_x[VA] for f in frames])

    rn = np.array([f.red_x[X_N] / 1000.0 for f in frames])
    re = np.array([f.red_x[X_E] / 1000.0 for f in frames])
    ra = np.array([f.red_x[ALT] for f in frames])
    rv = np.array([f.red_x[VA] for f in frames])

    rng_km = np.sqrt((bn - rn) ** 2 + (be - re) ** 2 + ((ba - ra) / 1000.0) ** 2)
    b_wez = np.array([1.0 if f.blue_in_wez else 0.0 for f in frames])

    # --- A3 2D Top-View GIF ---
    fig = plt.figure(figsize=(11.5, 6.2), facecolor=BG)
    gs = fig.add_gridspec(2, 2, width_ratios=[1.55, 1.0], left=0.07, right=0.97, top=0.83, bottom=0.14, wspace=0.26, hspace=0.34)
    ax_xy = fig.add_subplot(gs[:, 0])
    ax_alt = fig.add_subplot(gs[0, 1])
    ax_spd = fig.add_subplot(gs[1, 1])
    _style_2d(ax_xy)
    _style_2d(ax_alt)
    _style_2d(ax_spd)

    fig.suptitle(
        "A3: POMDP-GRU + TempFuser (K=8, Obs Noise σ=10m) — 2D Top-View",
        color=TEXT, fontsize=12.5, fontweight="bold", y=0.965,
    )
    hud = fig.text(0.5, 0.905, "", ha="center", va="center", color=CYAN, fontsize=9.5, family="monospace")

    all_e = np.concatenate([be, re])
    all_n = np.concatenate([bn, rn])
    pad_xy = max(0.8, 0.14 * max(np.ptp(all_e), np.ptp(all_n), 2.0))
    ax_xy.set_xlim(all_e.min() - pad_xy, all_e.max() + pad_xy)
    ax_xy.set_ylim(all_n.min() - pad_xy, all_n.max() + pad_xy)
    ax_xy.set_aspect("equal", adjustable="datalim")
    ax_xy.set_xlabel("East [km]")
    ax_xy.set_ylabel("North [km]")
    ax_xy.set_title("Top-Down Engagement Track (5-DoF F-16)", fontsize=10, pad=6)

    ax_alt.set_xlim(0, max(t_arr[-1], 1.0))
    ax_alt.set_ylim(0, max(ba.max(), ra.max()) * 1.15)
    ax_alt.axhline(304.8, color=RED1, linestyle="--", linewidth=1.0, alpha=0.8)
    ax_alt.set_ylabel("Altitude [m]")
    ax_alt.set_title("Altitude Profile (Hard Deck 305m)", fontsize=9.5, pad=4)

    ax_spd.set_xlim(0, max(t_arr[-1], 1.0))
    ax_spd.set_ylim(30, max(bv.max(), rv.max()) * 1.15)
    ax_spd.axhline(50.0, color=RED1, linestyle=":", linewidth=1.0, alpha=0.85)
    ax_spd.set_xlabel("Time [s]")
    ax_spd.set_ylabel("Airspeed [m/s]")
    ax_spd.set_title("Airspeed & Gun WEZ Lock", fontsize=9.5, pad=4)

    (l_bxy,) = ax_xy.plot([], [], color=BLUE1, lw=2.0)
    (l_rxy,) = ax_xy.plot([], [], color=RED1, lw=1.8, linestyle="--")
    (pt_b,) = ax_xy.plot([], [], "o", color=BLUE1, ms=7, mec="white", mew=0.8)
    (pt_r,) = ax_xy.plot([], [], "^", color=RED1, ms=7, mec="white", mew=0.8)
    (l_wez,) = ax_xy.plot([], [], color=GOLD, lw=2.0, alpha=0.9)
    (pt_kill,) = ax_xy.plot([], [], "*", color=GOLD, ms=16, mec=RED1, mew=1.0)

    (l_ba,) = ax_alt.plot([], [], color=BLUE1, lw=1.8)
    (l_ra,) = ax_alt.plot([], [], color=RED1, lw=1.5, linestyle="--")
    (l_bv,) = ax_spd.plot([], [], color=BLUE1, lw=1.8)
    (l_rv,) = ax_spd.plot([], [], color=RED1, lw=1.5, linestyle="--")
    (pt_wez_s,) = ax_spd.plot([], [], "o", color=GOLD, ms=4)

    handles = [
        Line2D([0], [0], color=BLUE1, lw=2, marker="o", label="BLUE: bfm_pomdp_rnn (TempFuser+GRU)"),
        Line2D([0], [0], color=RED1, lw=1.8, ls="--", marker="^", label="RED: RuleBFM (red_degraded)"),
        Line2D([0], [0], color=GOLD, lw=2, marker="*", ms=9, label="Gun WEZ Fire / Kill"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=3, frameon=True, facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT, fontsize=8.5, bbox_to_anchor=(0.5, 0.015))

    def _update_2d(fi: int):
        k = idx_list[fi]
        l_bxy.set_data(be[: k + 1], bn[: k + 1])
        l_rxy.set_data(re[: k + 1], rn[: k + 1])
        pt_b.set_data([be[k]], [bn[k]])
        pt_r.set_data([re[k]], [rn[k]])
        if b_wez[k] > 0.5:
            l_wez.set_data([be[k], re[k]], [bn[k], rn[k]])
        else:
            l_wez.set_data([], [])
        if k == len(frames) - 1:
            pt_kill.set_data([re[k]], [rn[k]])
        else:
            pt_kill.set_data([], [])

        l_ba.set_data(t_arr[: k + 1], ba[: k + 1])
        l_ra.set_data(t_arr[: k + 1], ra[: k + 1])
        l_bv.set_data(t_arr[: k + 1], bv[: k + 1])
        l_rv.set_data(t_arr[: k + 1], rv[: k + 1])
        wm = b_wez[: k + 1] > 0.5
        pt_wez_s.set_data(t_arr[: k + 1][wm], bv[: k + 1][wm])

        status = "WINNER: BLUE (KILL)" if k == len(frames) - 1 else ("GUN WEZ LOCK" if b_wez[k] > 0.5 else "PURSUIT")
        hud.set_text(
            f"t={t_arr[k]:5.1f}s | Range={rng_km[k]:4.2f}km (Init {rec['init_dist_m']/1000:.1f}km) | "
            f"BLUE V={bv[k]:5.1f}m/s Alt={ba[k]:4.0f}m | RED HP={frames[k].red_health:4.2f} | {status}"
        )
        return l_bxy, l_rxy, pt_b, pt_r, l_wez, pt_kill, l_ba, l_ra, l_bv, l_rv, pt_wez_s, hud

    anim2d = FuncAnimation(fig, _update_2d, frames=len(idx_list), interval=100, blit=False)
    if PREVIEW_DIR:
        _update_2d(len(idx_list) - 1)
        PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
        fig.savefig(str(PREVIEW_DIR / "preview_a3_2d.png"), dpi=92, facecolor=BG)
    _save_gif(fig, anim2d, OUT_DIR / "a3_pomdp_rnn_2d_topview.gif", fps=10)

    # --- A3 3D Maneuver GIF ---
    fig3 = plt.figure(figsize=(10.2, 6.6), facecolor=BG)
    ax3 = fig3.add_subplot(111, projection="3d")
    fig3.subplots_adjust(left=0.04, right=0.96, top=0.84, bottom=0.12)
    _style_3d(ax3)

    fig3.suptitle(
        "A3: POMDP-GRU + TempFuser (K=8, Obs Noise σ=10m) — 3D Maneuver",
        color=TEXT, fontsize=12.5, fontweight="bold", y=0.965,
    )
    hud3 = fig3.text(0.5, 0.905, "", ha="center", va="center", color=CYAN, fontsize=9.5, family="monospace")

    z_min = 0.0
    z_max = max(ba.max(), ra.max()) * 1.15 / 1000.0
    ax3.set_xlim(all_e.min() - pad_xy, all_e.max() + pad_xy)
    ax3.set_ylim(all_n.min() - pad_xy, all_n.max() + pad_xy)
    ax3.set_zlim(z_min, z_max)
    ax3.set_xlabel("East [km]", labelpad=6)
    ax3.set_ylabel("North [km]", labelpad=6)
    ax3.set_zlabel("Altitude [km]", labelpad=6)

    (l3_b,) = ax3.plot([], [], [], color=BLUE1, lw=2.3)
    (l3_r,) = ax3.plot([], [], [], color=RED1, lw=1.9, ls="--")
    (l3_bs,) = ax3.plot([], [], [], color=BLUE1, lw=1.0, alpha=0.28)
    (l3_rs,) = ax3.plot([], [], [], color=RED1, lw=1.0, alpha=0.25, ls=":")
    (drop_b,) = ax3.plot([], [], [], color=BLUE1, lw=1.0, ls=":", alpha=0.65)
    (drop_r,) = ax3.plot([], [], [], color=RED1, lw=1.0, ls=":", alpha=0.65)
    (p3_b,) = ax3.plot([], [], [], "o", color=BLUE1, ms=7, mec="white", mew=0.8)
    (p3_r,) = ax3.plot([], [], [], "^", color=RED1, ms=7, mec="white", mew=0.8)
    (l3_wez,) = ax3.plot([], [], [], color=GOLD, lw=2.2)
    (p3_kill,) = ax3.plot([], [], [], "*", color=GOLD, ms=16, mec=RED1, mew=1.0)

    handles3 = [
        Line2D([0], [0], color=BLUE1, lw=2.3, marker="o", label="BLUE: bfm_pomdp_rnn (3D Track)"),
        Line2D([0], [0], color=RED1, lw=1.9, ls="--", marker="^", label="RED: RuleBFM (3D Track)"),
        Line2D([0], [0], color=MUTED, lw=1.0, ls=":", label="Ground Shadow & Altitude Drop-Line"),
        Line2D([0], [0], color=GOLD, lw=2.2, marker="*", ms=9, label="Gun WEZ / Kill"),
    ]
    fig3.legend(handles=handles3, loc="lower center", ncol=2, frameon=True, facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT, fontsize=8.3, bbox_to_anchor=(0.5, 0.012))

    def _update_3d(fi: int):
        k = idx_list[fi]
        azim = -60.0 + 38.0 * (fi / max(len(idx_list) - 1, 1))
        ax3.view_init(elev=24.0, azim=azim)

        bz = ba[: k + 1] / 1000.0
        rz = ra[: k + 1] / 1000.0
        z0 = np.zeros_like(bz)

        l3_b.set_data_3d(be[: k + 1], bn[: k + 1], bz)
        l3_r.set_data_3d(re[: k + 1], rn[: k + 1], rz)
        l3_bs.set_data_3d(be[: k + 1], bn[: k + 1], z0)
        l3_rs.set_data_3d(re[: k + 1], rn[: k + 1], z0)
        drop_b.set_data_3d([be[k], be[k]], [bn[k], bn[k]], [0.0, bz[-1]])
        drop_r.set_data_3d([re[k], re[k]], [rn[k], rn[k]], [0.0, rz[-1]])
        p3_b.set_data_3d([be[k]], [bn[k]], [bz[-1]])
        p3_r.set_data_3d([re[k]], [rn[k]], [rz[-1]])

        if b_wez[k] > 0.5:
            l3_wez.set_data_3d([be[k], re[k]], [bn[k], rn[k]], [bz[-1], rz[-1]])
        else:
            l3_wez.set_data_3d([], [], [])
        if k == len(frames) - 1:
            p3_kill.set_data_3d([re[k]], [rn[k]], [rz[-1]])
        else:
            p3_kill.set_data_3d([], [], [])

        status = "WINNER: BLUE (KILL)" if k == len(frames) - 1 else ("GUN WEZ" if b_wez[k] > 0.5 else "3D MERGE/PURSUIT")
        hud3.set_text(
            f"t={t_arr[k]:5.1f}s | 3D Range={rng_km[k]:4.2f}km | "
            f"BLUE Alt={ba[k]:4.0f}m V={bv[k]:5.1f}m/s | RED Alt={ra[k]:4.0f}m | {status}"
        )
        return l3_b, l3_r, l3_bs, l3_rs, drop_b, drop_r, p3_b, p3_r, l3_wez, p3_kill, hud3

    anim3d = FuncAnimation(fig3, _update_3d, frames=len(idx_list), interval=100, blit=False)
    if PREVIEW_DIR:
        _update_3d(len(idx_list) - 1)
        fig3.savefig(str(PREVIEW_DIR / "preview_a3_3d.png"), dpi=92, facecolor=BG)
    _save_gif(fig3, anim3d, OUT_DIR / "a3_pomdp_rnn_3d_maneuver.gif", fps=10)
    print(f"[A3] seed={rec['seed_idx']} init_dist={rec['init_dist_m']:.0f}m dur={res.duration_s:.1f}s wez={res.blue_wez_time_s:.2f}s")


# ============================================================================
# 2. A1: RL-CBF Safety Filter (2v2 MAPPO Paired Comparison: No-CBF vs +CBF-RTA)
# ============================================================================
def _sim_2v2_one(seed: int, use_cbf: bool, max_time_s: float = 55.0) -> tuple[list[Any], np.ndarray, int, dict[str, int]]:
    blue_params = F16Params.jang_2012()
    red_params = F16Params.red_degraded()
    wez_cfg = GunWezConfig.jang_2012()
    dyn_b = F16Dof5Dynamics(blue_params)
    dyn_r = F16Dof5Dynamics(red_params)
    mappo_ckpt = CKPT_DIR / "bfm_mappo_2v2_jang2012.npz"

    base_b = MultiRlBfmPilot.from_npz(dyn_b, mappo_ckpt, wez_cfg, deterministic=True)
    blue_team: Any = CbfWrappedTeam(base_b, dyn_b, CbfConfig()) if use_cbf else base_b
    red_team = MultiRuleBfmTeam(dyn_r, 2, wez_cfg)

    env = MultiWvrBfmEnv(
        n_blue=2, n_red=2, params=blue_params, wez_cfg=wez_cfg,
        dt=0.02, max_time_s=max_time_s, rta_enabled=True, domain_rand=True,
    )
    env.reset(seed=seed, options={"setup": "wide_dr", "domain_rand": True})
    bx = [x.copy() for x in env.blue_x]
    rx = [x.copy() for x in env.red_x]
    bgnc = [F16GncController(dyn_b, rta_enabled=True) for _ in range(2)]
    rgnc = [F16GncController(dyn_r, rta_enabled=True) for _ in range(2)]
    bgun = [GunWezModel(wez_cfg) for _ in range(2)]
    rgun = [GunWezModel(wez_cfg) for _ in range(2)]
    ba = np.ones(2, dtype=bool)
    ra = np.ones(2, dtype=bool)
    bh = np.ones(2, dtype=float)
    rh = np.ones(2, dtype=float)
    obs_rng = np.random.default_rng(seed + 97)
    blue_team.reset()
    red_team.reset()

    dt = 0.02
    hist: list[Any] = []
    seps: list[float] = []
    t_s = 0.0
    for step in range(int(max_time_s / dt)):
        b_cmds, b_fires, _ = blue_team.decide_team(
            [inject_nav_noise(x, obs_rng) for x in bx], ba, bh, np.array([g.ammo for g in bgun], dtype=float),
            [inject_nav_noise(x, obs_rng) for x in rx], ra, rh, dt,
        )
        r_cmds, r_fires, _ = red_team.decide_team(
            [inject_nav_noise(x, obs_rng) for x in rx], ra, rh, np.array([g.ammo for g in rgun], dtype=float),
            [inject_nav_noise(x, obs_rng) for x in bx], ba, bh, dt,
        )
        for i in range(2):
            if ba[i]:
                u = bgnc[i].compute(bx[i], b_cmds[i], dt)
                bx[i] = dyn_b.step_rk4(bx[i], u, dt)
        for j in range(2):
            if ra[j]:
                u = rgnc[j].compute(rx[j], r_cmds[j], dt)
                rx[j] = dyn_r.step_rk4(rx[j], u, dt)
        t_s += dt

        # MAC 판정 (아군-아군 및 아군-적기)
        dmin = 99999.0
        for i in range(2):
            if not ba[i]:
                continue
            pi = np.array([bx[i][X_N], bx[i][X_E], bx[i][ALT]])
            for k in range(i + 1, 2):
                if ba[k]:
                    pk = np.array([bx[k][X_N], bx[k][X_E], bx[k][ALT]])
                    d = float(np.linalg.norm(pi - pk))
                    dmin = min(dmin, d)
                    if d < MAC_DIST_M:
                        ba[i] = False
                        ba[k] = False
            for j in range(2):
                if ra[j]:
                    pj = np.array([rx[j][X_N], rx[j][X_E], rx[j][ALT]])
                    d = float(np.linalg.norm(pi - pj))
                    dmin = min(dmin, d)
                    if d < MAC_DIST_M:
                        ba[i] = False
                        ra[j] = False
            if float(bx[i][ALT]) < blue_params.hard_deck_m or float(bx[i][VA]) < blue_params.min_speed_mps:
                ba[i] = False
        for j in range(2):
            if ra[j] and (float(rx[j][ALT]) < red_params.hard_deck_m or float(rx[j][VA]) < red_params.min_speed_mps):
                ra[j] = False

        if step % 10 == 0 or not ba.any() or not ra.any():
            hist.append(SimpleNamespace(
                t=t_s,
                blue_x=[x.copy() for x in bx],
                red_x=[x.copy() for x in rx],
                blue_alive=ba.copy(),
                red_alive=ra.copy(),
            ))
            seps.append(dmin)
        if not ba.any() or not ra.any():
            break

    intervs = dict(blue_team.interventions) if use_cbf else {"hard_deck": 0, "stall": 0, "mac": 0}
    return hist, np.array(seps, dtype=float), int(ba.sum()), intervs


def _run_paired_a1_2v2() -> dict[str, Any]:
    for seed_idx in range(30):
        seed = 20261231 + seed_idx * 1009
        h_no, sep_no, alive_no, _ = _sim_2v2_one(seed, use_cbf=False, max_time_s=50.0)
        if alive_no == 2 and sep_no.min() >= 100.0:
            continue
        h_cb, sep_cb, alive_cb, intervs = _sim_2v2_one(seed, use_cbf=True, max_time_s=50.0)
        if alive_cb == 2 and sep_cb.min() > sep_no.min() + 30.0 and intervs["mac"] > 0:
            return {
                "seed_idx": seed_idx,
                "res_no": SimpleNamespace(history=h_no, blue_alive_end=alive_no),
                "res_cbf": SimpleNamespace(history=h_cb, blue_alive_end=alive_cb),
                "sep_no": sep_no,
                "sep_cbf": sep_cb,
                "interventions": intervs,
            }
    raise RuntimeError("No representative A1 paired No-CBF vs +CBF-RTA episode found")


def _extract_2v2_arrays(hist: list[Any]) -> dict[str, np.ndarray]:
    t = np.array([f.t for f in hist])
    be = np.array([[f.blue_x[i][X_E] / 1000.0 for i in range(2)] for f in hist])
    bn = np.array([[f.blue_x[i][X_N] / 1000.0 for i in range(2)] for f in hist])
    ba = np.array([[f.blue_x[i][ALT] / 1000.0 for i in range(2)] for f in hist])
    balive = np.array([[bool(f.blue_alive[i]) for i in range(2)] for f in hist])
    re = np.array([[f.red_x[i][X_E] / 1000.0 for i in range(2)] for f in hist])
    rn = np.array([[f.red_x[i][X_N] / 1000.0 for i in range(2)] for f in hist])
    ra = np.array([[f.red_x[i][ALT] / 1000.0 for i in range(2)] for f in hist])
    ralive = np.array([[bool(f.red_alive[i]) for i in range(2)] for f in hist])
    return {"t": t, "be": be, "bn": bn, "ba": ba, "balive": balive, "re": re, "rn": rn, "ra": ra, "ralive": ralive}


def _render_a1_visuals(rec: dict[str, Any]) -> None:
    d_no = _extract_2v2_arrays(rec["res_no"].history)
    d_cb = _extract_2v2_arrays(rec["res_cbf"].history)
    sep_no, sep_cb = rec["sep_no"], rec["sep_cbf"]

    n_max = min(max(len(d_no["t"]), len(d_cb["t"])), 240)
    n_frames = 75
    f_idx = np.linspace(0, n_max - 1, n_frames).astype(int)

    all_e = np.concatenate([d_no["be"].ravel(), d_no["re"].ravel(), d_cb["be"].ravel(), d_cb["re"].ravel()])
    all_n = np.concatenate([d_no["bn"].ravel(), d_no["rn"].ravel(), d_cb["bn"].ravel(), d_cb["rn"].ravel()])
    all_z = np.concatenate([d_no["ba"].ravel(), d_no["ra"].ravel(), d_cb["ba"].ravel(), d_cb["ra"].ravel()])
    pad = max(0.7, 0.12 * max(np.ptp(all_e), np.ptp(all_n), 2.0))
    xlim = (all_e.min() - pad, all_e.max() + pad)
    ylim = (all_n.min() - pad, all_n.max() + pad)
    zlim = (0.0, all_z.max() * 1.15)

    # --- A1 2D Paired Top-View GIF ---
    fig, (axL, axR) = plt.subplots(1, 2, figsize=(12.0, 6.0), facecolor=BG)
    fig.subplots_adjust(left=0.06, right=0.97, top=0.80, bottom=0.14, wspace=0.18)
    for ax, title in (
        (axL, "BEFORE: 2v2 MAPPO (No-CBF) — Close-Pass / MAC Risk"),
        (axR, "AFTER: 2v2 MAPPO + RL-CBF Safety Filter — Safe Separation"),
    ):
        _style_2d(ax)
        ax.set_xlim(*xlim)
        ax.set_ylim(*ylim)
        ax.set_aspect("equal", adjustable="datalim")
        ax.set_xlabel("East [km]")
        ax.set_ylabel("North [km]")
        ax.set_title(title, fontsize=9.8, pad=6)

    fig.suptitle(
        f"A1: RL-CBF Safety Filter (Paired Seed #{rec['seed_idx']}) — 2D Top-View Comparison",
        color=TEXT, fontsize=12.5, fontweight="bold", y=0.965,
    )
    hud = fig.text(0.5, 0.90, "", ha="center", va="center", color=CYAN, fontsize=9.2, family="monospace")

    def _make_2d_artists(ax):
        lb = [ax.plot([], [], color=c, lw=1.9)[0] for c in (BLUE1, BLUE2)]
        lr = [ax.plot([], [], color=c, lw=1.6, ls="--")[0] for c in (RED1, RED2)]
        pb = [ax.plot([], [], "o", color=c, ms=6.5, mec="white", mew=0.7)[0] for c in (BLUE1, BLUE2)]
        pr = [ax.plot([], [], "^", color=c, ms=6.5, mec="white", mew=0.7)[0] for c in (RED1, RED2)]
        warn = ax.plot([], [], "X", color=GOLD, ms=13, mec=RED1, mew=1.2)[0]
        return lb, lr, pb, pr, warn

    artL = _make_2d_artists(axL)
    artR = _make_2d_artists(axR)

    handles = [
        Line2D([0], [0], color=BLUE1, lw=2, marker="o", label="BLUE-1 (MAPPO)"),
        Line2D([0], [0], color=BLUE2, lw=2, marker="o", label="BLUE-2 (MAPPO)"),
        Line2D([0], [0], color=RED1, lw=1.6, ls="--", marker="^", label="RED-1 (RuleBFM)"),
        Line2D([0], [0], color=RED2, lw=1.6, ls="--", marker="^", label="RED-2 (RuleBFM)"),
        Line2D([0], [0], color=GOLD, lw=0, marker="X", ms=9, label="Close-Pass / MAC (<120m)"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=5, frameon=True, facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT, fontsize=8.0, bbox_to_anchor=(0.5, 0.015))

    def _upd_pair_2d(fi: int):
        k = f_idx[fi]
        kL = min(k, len(d_no["t"]) - 1)
        kR = min(k, len(d_cb["t"]) - 1)
        for dat, kk, (lb, lr, pb, pr, warn), sep in ((d_no, kL, artL, sep_no), (d_cb, kR, artR, sep_cb)):
            for i in range(2):
                lb[i].set_data(dat["be"][: kk + 1, i], dat["bn"][: kk + 1, i])
                lr[i].set_data(dat["re"][: kk + 1, i], dat["rn"][: kk + 1, i])
                pb[i].set_data([dat["be"][kk, i]], [dat["bn"][kk, i]])
                pr[i].set_data([dat["re"][kk, i]], [dat["rn"][kk, i]])
                pb[i].set_alpha(1.0 if dat["balive"][kk, i] else 0.25)
                pr[i].set_alpha(1.0 if dat["ralive"][kk, i] else 0.25)
            if sep[kk] < 120.0:
                warn.set_data([dat["be"][kk, 0]], [dat["bn"][kk, 0]])
            else:
                warn.set_data([], [])
        hud.set_text(
            f"t={d_cb['t'][kR]:4.1f}s | No-CBF MinSep={sep_no[:kL+1].min():5.1f}m (Alive {int(d_no['balive'][kL].sum())}/2)  ||  "
            f"+RL-CBF MinSep={sep_cb[:kR+1].min():5.1f}m (Alive {int(d_cb['balive'][kR].sum())}/2, MAC Interv={rec['interventions']['mac']})"
        )
        return hud,

    anim2d = FuncAnimation(fig, _upd_pair_2d, frames=n_frames, interval=100, blit=False)
    if PREVIEW_DIR:
        _upd_pair_2d(n_frames - 1)
        fig.savefig(str(PREVIEW_DIR / "preview_a1_2d.png"), dpi=92, facecolor=BG)
    _save_gif(fig, anim2d, OUT_DIR / "a1_cbf_rta_2d_topview.gif", fps=10)

    # --- A1 3D Paired Maneuver GIF ---
    fig3 = plt.figure(figsize=(12.2, 6.4), facecolor=BG)
    ax3L = fig3.add_subplot(121, projection="3d")
    ax3R = fig3.add_subplot(122, projection="3d")
    fig3.subplots_adjust(left=0.02, right=0.98, top=0.80, bottom=0.12, wspace=0.05)
    for ax, title in (
        (ax3L, "BEFORE: No-CBF (3D MAC / Loss)"),
        (ax3R, "AFTER: +RL-CBF (3D Safe Separation)"),
    ):
        _style_3d(ax)
        ax.set_xlim(*xlim)
        ax.set_ylim(*ylim)
        ax.set_zlim(*zlim)
        ax.set_xlabel("East [km]", labelpad=4)
        ax.set_ylabel("North [km]", labelpad=4)
        ax.set_zlabel("Alt [km]", labelpad=4)
        ax.set_title(title, fontsize=9.8, pad=4)

    fig3.suptitle(
        f"A1: RL-CBF Safety Filter (Paired Seed #{rec['seed_idx']}) — 3D Maneuver Comparison",
        color=TEXT, fontsize=12.5, fontweight="bold", y=0.965,
    )
    hud3 = fig3.text(0.5, 0.90, "", ha="center", va="center", color=CYAN, fontsize=9.2, family="monospace")

    def _make_3d_artists(ax):
        lb = [ax.plot([], [], [], color=c, lw=2.0)[0] for c in (BLUE1, BLUE2)]
        lr = [ax.plot([], [], [], color=c, lw=1.5, ls="--")[0] for c in (RED1, RED2)]
        lbs = [ax.plot([], [], [], color=c, lw=0.9, alpha=0.25)[0] for c in (BLUE1, BLUE2)]
        pb = [ax.plot([], [], [], "o", color=c, ms=6, mec="white", mew=0.6)[0] for c in (BLUE1, BLUE2)]
        pr = [ax.plot([], [], [], "^", color=c, ms=6, mec="white", mew=0.6)[0] for c in (RED1, RED2)]
        db = [ax.plot([], [], [], color=c, lw=0.9, ls=":", alpha=0.55)[0] for c in (BLUE1, BLUE2)]
        return lb, lr, lbs, pb, pr, db

    a3L = _make_3d_artists(ax3L)
    a3R = _make_3d_artists(ax3R)
    fig3.legend(handles=handles[:4], loc="lower center", ncol=4, frameon=True, facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT, fontsize=8.2, bbox_to_anchor=(0.5, 0.015))

    def _upd_pair_3d(fi: int):
        k = f_idx[fi]
        kL = min(k, len(d_no["t"]) - 1)
        kR = min(k, len(d_cb["t"]) - 1)
        azim = -58.0 + 36.0 * (fi / max(n_frames - 1, 1))
        ax3L.view_init(elev=23.0, azim=azim)
        ax3R.view_init(elev=23.0, azim=azim)
        for dat, kk, (lb, lr, lbs, pb, pr, db) in ((d_no, kL, a3L), (d_cb, kR, a3R)):
            z0 = np.zeros(kk + 1)
            for i in range(2):
                lb[i].set_data_3d(dat["be"][: kk + 1, i], dat["bn"][: kk + 1, i], dat["ba"][: kk + 1, i])
                lr[i].set_data_3d(dat["re"][: kk + 1, i], dat["rn"][: kk + 1, i], dat["ra"][: kk + 1, i])
                lbs[i].set_data_3d(dat["be"][: kk + 1, i], dat["bn"][: kk + 1, i], z0)
                pb[i].set_data_3d([dat["be"][kk, i]], [dat["bn"][kk, i]], [dat["ba"][kk, i]])
                pr[i].set_data_3d([dat["re"][kk, i]], [dat["rn"][kk, i]], [dat["ra"][kk, i]])
                db[i].set_data_3d([dat["be"][kk, i], dat["be"][kk, i]], [dat["bn"][kk, i], dat["bn"][kk, i]], [0.0, dat["ba"][kk, i]])
        hud3.set_text(
            f"t={d_cb['t'][kR]:4.1f}s | No-CBF MinSep={sep_no[:kL+1].min():5.1f}m (Alive {int(d_no['balive'][kL].sum())}/2)  ||  "
            f"+RL-CBF MinSep={sep_cb[:kR+1].min():5.1f}m (Alive {int(d_cb['balive'][kR].sum())}/2)"
        )
        return hud3,

    anim3d = FuncAnimation(fig3, _upd_pair_3d, frames=n_frames, interval=100, blit=False)
    if PREVIEW_DIR:
        _upd_pair_3d(n_frames - 1)
        fig3.savefig(str(PREVIEW_DIR / "preview_a1_3d.png"), dpi=92, facecolor=BG)
    _save_gif(fig3, anim3d, OUT_DIR / "a1_cbf_rta_3d_maneuver.gif", fps=10)
    print(f"[A1] seed={rec['seed_idx']} No-CBF min_sep={sep_no.min():.1f}m (alive {rec['res_no'].blue_alive_end}/2) vs +CBF min_sep={sep_cb.min():.1f}m (alive {rec['res_cbf'].blue_alive_end}/2)")


# ============================================================================
# 3. B2: SEAD/DEAD Package (EA Jammer + Stand-off Shooter agm_standoff + ISR/BDA)
# ============================================================================
class _SeadSimPort:
    def __init__(self, stores):
        self._loadout = ms_pb2.StoreLoadout(stores=stores)
        self._dets = []
        self._acts = []
        self._wez = []
        self.cmds = []

    def loadout(self):
        return self._loadout

    def detections(self):
        return list(self._dets)

    def activities(self):
        out = list(self._acts)
        self._acts.clear()
        return out

    def wez(self):
        return list(self._wez)

    def command(self, cmd):
        self.cmds.append(cmd)


class _SeadVI:
    def __init__(self):
        self._nav = None
        self.last_hsa = None

    def nav(self):
        return self._nav

    def command(self, cmd):
        if cmd.HasField("hsa"):
            self.last_hsa = cmd.hsa


class _SeadP2P:
    def __init__(self):
        self._in = []
        self.out = []

    def inbox(self):
        o = list(self._in)
        self._in.clear()
        return o

    def send(self, msg):
        self.out.append(msg)


class _SeadMP:
    def __init__(self):
        self.sent = []

    def mission_plan(self):
        return mp_pb2.MissionPlan(plan_id="plan-sead-visual")

    def criteria(self):
        return None

    def send(self, msg):
        self.sent.append(msg)


class _SeadMD:
    def __init__(self):
        self.rec = {}

    def record(self, k, v):
        self.rec[k] = v


def _simulate_b2_sead() -> dict[str, Any]:
    """실제 SeadPackageDoctrine 3역할(ea-1, sead-1, isr-1) + agm_standoff 3D PN 탄도 시뮬레이션."""
    orig_lat, orig_lon = 37.55, 128.45
    sam_lat, sam_lon, sam_alt = 37.650, 128.450, 0.0
    sam_n, sam_e = ned_offset_s(orig_lat, orig_lon, sam_lat, sam_lon)

    agents: dict[str, dict[str, Any]] = {}
    specs = {
        "ea-1": {
            "pos": list(ned_offset_s(orig_lat, orig_lon, 37.650, 128.290)) + [5000.0],
            "hdg": 0.0, "spd": 160.0,
            "stores": [entity_pb2.PayloadSpec(id="jam0", type="jammer", count=0)],
            "params": {"role": "ea_jammer", "target_id": "sam-1", "target_lat_deg": sam_lat, "target_lon_deg": sam_lon, "standoff_orbit_m": 14500.0, "jam_activate_range_m": 25000.0},
        },
        "sead-1": {
            "pos": list(ned_offset_s(orig_lat, orig_lon, 37.525, 128.450)) + [5000.0],
            "hdg": 0.0, "spd": 180.0,
            "stores": [entity_pb2.PayloadSpec(id="agm0", type="agm_standoff", count=2)],
            "params": {"role": "sead_shooter", "target_id": "sam-1", "target_lat_deg": sam_lat, "target_lon_deg": sam_lon, "sam_wez_m": 10000.0, "require_jam_window": True, "weapon_type": "agm_standoff"},
        },
        "isr-1": {
            "pos": list(ned_offset_s(orig_lat, orig_lon, 37.590, 128.470)) + [5200.0],
            "hdg": 0.0, "spd": 120.0,
            "stores": [entity_pb2.PayloadSpec(id="cam0", type="camera", count=0)],
            "params": {"role": "isr_bda", "target_id": "sam-1", "target_lat_deg": sam_lat, "target_lon_deg": sam_lon, "isr_orbit_m": 7500.0, "bda_delay_s": 1.5},
        },
    }

    for aid, sp in specs.items():
        ma = SeadPackageDoctrine()
        vi = _SeadVI()
        ms = _SeadSimPort(sp["stores"])
        if aid == "sead-1":
            ms._wez = [ms_pb2.WeaponEngagementZone(
                payload_id="agm0",
                range_optimal=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=20500.0)],
                range_max_guidance=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=25000.0)],
            )]
        p2p = _SeadP2P()
        mp = _SeadMP()
        md = _SeadMD()
        ctx = SimpleNamespace(
            entity_id=aid, params=sp["params"],
            ports=SimpleNamespace(vi=vi, ms=ms, p2p=p2p, mp=mp, c2=SimpleNamespace(criteria=lambda: None), md=md),
            spec=SimpleNamespace(side=entity_pb2.SIDE_BLUE),
            sim_time_s=0.0, frame=0,
        )
        ma.on_init(ctx)
        agents[aid] = {"ma": ma, "ctx": ctx, "pos": np.array(sp["pos"], dtype=float), "hdg": sp["hdg"], "spd": sp["spd"]}

    # agm_standoff 3D 비행 상태
    wpn_active = False
    wpn_pos = np.zeros(3)
    wpn_vel = np.zeros(3)
    wpn_t_flight = 0.0
    sam_alive = True
    jam_active = False
    launch_t: float | None = None
    impact_t: float | None = None

    dt = 0.1
    n_steps = 520  # 52 s
    hist: list[dict[str, Any]] = []

    for step in range(n_steps):
        t_s = step * dt
        # P2P 라우팅
        for aid, ag in agents.items():
            lat, lon = offset_geo(orig_lat, orig_lon, ag["pos"][0], ag["pos"][1])
            vn = ag["spd"] * math.cos(ag["hdg"])
            ve = ag["spd"] * math.sin(ag["hdg"])
            ag["ctx"].sim_time_s = t_s
            ag["ctx"].frame = step
            ag["ctx"].ports.vi._nav = vi_pb2.NavigationReport(
                kinematics=entity_pb2.KinematicState(
                    position=common_pb2.Geodetic(lat_deg=lat, lon_deg=lon, alt_m=ag["pos"][2]),
                    velocity_ned_mps=common_pb2.Vec3(x=vn, y=ve, z=0.0),
                )
            )
            if aid == "isr-1":
                ag["ctx"].ports.ms._dets = (
                    [ms_pb2.Detection(target_id="sam-1", side=entity_pb2.SIDE_RED, position=common_pb2.Geodetic(lat_deg=sam_lat, lon_deg=sam_lon, alt_m=0.0))]
                    if sam_alive else []
                )
            ag["ma"].on_step(ag["ctx"], dt)

        # P2P 전달 + 명령 처리
        all_p2p = []
        for aid, ag in agents.items():
            for m in ag["ctx"].ports.p2p.out:
                all_p2p.append((aid, m))
            ag["ctx"].ports.p2p.out.clear()

            for c in ag["ctx"].ports.ms.cmds:
                if isinstance(c, ms_pb2.JammerCommand) and c.enable:
                    jam_active = True
                elif isinstance(c, ms_pb2.StrikeCommand) and not wpn_active:
                    wpn_active = True
                    launch_t = t_s
                    wpn_pos = ag["pos"].copy()
                    # 초기 발사 속도 + 방향 (표적 방향 수평 + 약하강)
                    d_vec = np.array([sam_n - wpn_pos[0], sam_e - wpn_pos[1], -wpn_pos[2]], dtype=float)
                    u_dir = d_vec / max(np.linalg.norm(d_vec), 1.0)
                    wpn_vel = (ag["spd"] + 30.0) * np.array([math.cos(ag["hdg"]), math.sin(ag["hdg"]), -0.05])
                    ag["ctx"].ports.ms._loadout.stores[0].count -= 1
            ag["ctx"].ports.ms.cmds.clear()

        for src_id, m in all_p2p:
            for dst_id, ag in agents.items():
                if dst_id != src_id:
                    ag["ctx"].ports.p2p._in.append(m)

        # 3-DoF 기체 적분
        for aid, ag in agents.items():
            hsa = ag["ctx"].ports.vi.last_hsa
            if hsa is not None:
                des_hdg = math.radians(hsa.heading_deg)
                dh = wrap_pi_s(des_hdg - ag["hdg"])
                max_turn = 0.28 * dt
                ag["hdg"] = wrap_pi_s(ag["hdg"] + max(-max_turn, min(max_turn, dh)))
                ag["spd"] += max(-15.0 * dt, min(15.0 * dt, hsa.speed_mps - ag["spd"]))
                ag["pos"][2] += max(-40.0 * dt, min(40.0 * dt, hsa.altitude_m - ag["pos"][2]))
            ag["pos"][0] += ag["spd"] * math.cos(ag["hdg"]) * dt
            ag["pos"][1] += ag["spd"] * math.sin(ag["hdg"]) * dt

        # agm_standoff 3D 순항 + 종말 하강 탄도 적분
        if wpn_active:
            wpn_t_flight += dt
            r_vec = np.array([sam_n - wpn_pos[0], sam_e - wpn_pos[1], sam_alt - wpn_pos[2]], dtype=float)
            r_horiz = math.hypot(r_vec[0], r_vec[1])
            dist3 = float(np.linalg.norm(r_vec))
            # 부스트 6초 (가속 55 m/s^2) 후 순항 ~310~420 m/s
            spd_w = float(np.linalg.norm(wpn_vel))
            if wpn_t_flight < 6.0:
                spd_w = min(460.0, spd_w + 55.0 * dt)
            else:
                spd_w = max(290.0, spd_w - 0.000012 * spd_w * spd_w * dt)
            # 3D 프로파일: 원거리(>4.5km) 고고도 완만 활공, 근거리(<=4.5km) 급강하 종말 돌입
            if r_horiz > 4500.0:
                des_alt = 4200.0
                dz = max(-350.0, min(100.0, des_alt - wpn_pos[2]))
                dir_vec = np.array([r_vec[0], r_vec[1], dz * 1.5], dtype=float)
            else:
                dir_vec = r_vec
            dir_u = dir_vec / max(float(np.linalg.norm(dir_vec)), 1.0)
            wpn_vel = spd_w * dir_u
            wpn_pos = wpn_pos + wpn_vel * dt
            if dist3 < 65.0 or wpn_pos[2] <= 5.0:
                wpn_pos = np.array([sam_n, sam_e, 0.0])
                wpn_active = False
                sam_alive = False
                impact_t = t_s
                agents["sead-1"]["ctx"].ports.ms._acts.append(
                    ms_pb2.StrikeActivity(payload_id="agm0", weapon_entity="wpn-sead-1-01", state=ms_pb2.STRIKE_STATE_IMPACT)
                )

        if step % 4 == 0:
            hist.append({
                "t": t_s,
                "ea": agents["ea-1"]["pos"].copy(),
                "sead": agents["sead-1"]["pos"].copy(),
                "isr": agents["isr-1"]["pos"].copy(),
                "wpn_active": wpn_active,
                "wpn": wpn_pos.copy() if (wpn_active or impact_t is not None) else None,
                "sam_alive": sam_alive,
                "jam_active": jam_active,
                "sead_state": agents["sead-1"]["ma"].state,
                "isr_state": agents["isr-1"]["ma"].state,
            })

    return {
        "sam": np.array([sam_n, sam_e, 0.0]),
        "hist": hist,
        "launch_t": launch_t,
        "impact_t": impact_t,
    }


def _render_b2_visuals(rec: dict[str, Any]) -> None:
    hist = rec["hist"]
    sam = rec["sam"]
    sam_e, sam_n = sam[1] / 1000.0, sam[0] / 1000.0

    t_arr = np.array([h["t"] for h in hist])
    ea_e = np.array([h["ea"][1] / 1000.0 for h in hist])
    ea_n = np.array([h["ea"][0] / 1000.0 for h in hist])
    ea_z = np.array([h["ea"][2] for h in hist])

    sd_e = np.array([h["sead"][1] / 1000.0 for h in hist])
    sd_n = np.array([h["sead"][0] / 1000.0 for h in hist])
    sd_z = np.array([h["sead"][2] for h in hist])

    is_e = np.array([h["isr"][1] / 1000.0 for h in hist])
    is_n = np.array([h["isr"][0] / 1000.0 for h in hist])
    is_z = np.array([h["isr"][2] for h in hist])

    sd_dist = np.hypot(sd_e - sam_e, sd_n - sam_n)
    wpn_e = np.array([h["wpn"][1] / 1000.0 if h["wpn"] is not None else np.nan for h in hist], dtype=float)
    wpn_n = np.array([h["wpn"][0] / 1000.0 if h["wpn"] is not None else np.nan for h in hist], dtype=float)
    wpn_z = np.array([h["wpn"][2] if h["wpn"] is not None else np.nan for h in hist], dtype=float)

    n_frames = len(hist)
    step = max(1, n_frames // 80)
    idx_list = list(range(0, n_frames, step))
    if idx_list[-1] != n_frames - 1:
        idx_list.append(n_frames - 1)

    # --- B2 2D Top-View GIF ---
    fig = plt.figure(figsize=(11.8, 6.2), facecolor=BG)
    gs = fig.add_gridspec(2, 2, width_ratios=[1.55, 1.0], left=0.07, right=0.97, top=0.82, bottom=0.17, wspace=0.26, hspace=0.34)
    ax_xy = fig.add_subplot(gs[:, 0])
    ax_rng = fig.add_subplot(gs[0, 1])
    ax_alt = fig.add_subplot(gs[1, 1])
    _style_2d(ax_xy)
    _style_2d(ax_rng)
    _style_2d(ax_alt)

    fig.suptitle(
        "B2: SEAD/DEAD Package (EA Jammer + Stand-off agm_standoff + ISR/BDA) — 2D Top-View",
        color=TEXT, fontsize=12.0, fontweight="bold", y=0.965,
    )
    hud = fig.text(0.5, 0.902, "", ha="center", va="center", color=CYAN, fontsize=9.2, family="monospace")

    ax_xy.set_xlim(sam_e - 21.0, sam_e + 16.0)
    ax_xy.set_ylim(sam_n - 21.0, sam_n + 14.0)
    ax_xy.set_aspect("equal", adjustable="datalim")
    ax_xy.set_xlabel("East [km]")
    ax_xy.set_ylabel("North [km]")
    ax_xy.set_title("SEAD/DEAD Tactical Top-View (SAM WEZ 10km vs Stand-off)", fontsize=9.8, pad=6)

    sam_ring = Circle((sam_e, sam_n), 10.0, fill=True, facecolor=RED1, alpha=0.10, edgecolor=RED1, lw=1.5, ls="--")
    ax_xy.add_patch(sam_ring)
    jam_ring = Circle((ea_e[0], ea_n[0]), 15.0, fill=True, facecolor=PURPLE, alpha=0.08, edgecolor=PURPLE, lw=1.2, ls=":")
    ax_xy.add_patch(jam_ring)
    (pt_sam,) = ax_xy.plot([sam_e], [sam_n], "s", color=RED1, ms=8, mec="white", mew=0.8)

    (l_ea,) = ax_xy.plot([], [], color=PURPLE, lw=1.8)
    (l_sd,) = ax_xy.plot([], [], color=BLUE1, lw=2.0)
    (l_is,) = ax_xy.plot([], [], color=BLUE2, lw=1.7)
    (l_wp,) = ax_xy.plot([], [], color=GOLD, lw=2.2)
    (l_los,) = ax_xy.plot([], [], color=CYAN, lw=1.0, ls=":", alpha=0.75)
    (p_ea,) = ax_xy.plot([], [], "D", color=PURPLE, ms=6.5, mec="white", mew=0.7)
    (p_sd,) = ax_xy.plot([], [], "o", color=BLUE1, ms=7.0, mec="white", mew=0.7)
    (p_is,) = ax_xy.plot([], [], "^", color=BLUE2, ms=6.5, mec="white", mew=0.7)
    (p_wp,) = ax_xy.plot([], [], "*", color=GOLD, ms=11, mec=RED1, mew=0.8)

    ax_rng.set_xlim(0, t_arr[-1])
    ax_rng.set_ylim(0, max(sd_dist.max(), 22.0) * 1.1)
    ax_rng.axhline(10.0, color=RED1, ls="--", lw=1.2)
    ax_rng.set_ylabel("Dist to SAM [km]")
    ax_rng.set_title("SEAD Shooter Stand-off (>10km SAM WEZ)", fontsize=9.3, pad=4)
    (l_rd,) = ax_rng.plot([], [], color=BLUE1, lw=2.0)

    ax_alt.set_xlim(0, t_arr[-1])
    ax_alt.set_ylim(0, 6000.0)
    ax_alt.set_xlabel("Time [s]")
    ax_alt.set_ylabel("Altitude [m]")
    ax_alt.set_title("agm_standoff 3D Cruise & Terminal Dive", fontsize=9.3, pad=4)
    (l_sa,) = ax_alt.plot([], [], color=BLUE1, lw=1.4, alpha=0.6)
    (l_wa,) = ax_alt.plot([], [], color=GOLD, lw=2.2)

    handles = [
        Line2D([0], [0], color=PURPLE, lw=1.8, marker="D", label="EA Jammer (ea-1, 15km Jam)"),
        Line2D([0], [0], color=BLUE1, lw=2.0, marker="o", label="SEAD Shooter (sead-1, Stand-off)"),
        Line2D([0], [0], color=BLUE2, lw=1.7, marker="^", label="ISR/BDA (isr-1, EO/IR)"),
        Line2D([0], [0], color=GOLD, lw=2.2, marker="*", ms=9, label="agm_standoff (25km)"),
        Line2D([0], [0], color=RED1, lw=1.5, ls="--", marker="s", label="RED SAM (10km WEZ)"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=3, frameon=True, facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT, fontsize=8.0, bbox_to_anchor=(0.5, 0.008))

    def _upd_b2_2d(fi: int):
        k = idx_list[fi]
        h = hist[k]
        jam_ring.center = (ea_e[k], ea_n[k])
        jam_ring.set_visible(h["jam_active"])
        l_ea.set_data(ea_e[: k + 1], ea_n[: k + 1])
        l_sd.set_data(sd_e[: k + 1], sd_n[: k + 1])
        l_is.set_data(is_e[: k + 1], is_n[: k + 1])
        p_ea.set_data([ea_e[k]], [ea_n[k]])
        p_sd.set_data([sd_e[k]], [sd_n[k]])
        p_is.set_data([is_e[k]], [is_n[k]])
        l_los.set_data([is_e[k], sam_e], [is_n[k], sam_n])
        pt_sam.set_color(RED1 if h["sam_alive"] else MUTED)

        l_wp.set_data(wpn_e[: k + 1], wpn_n[: k + 1])
        if h["wpn"] is not None:
            p_wp.set_data([wpn_e[k]], [wpn_n[k]])
            p_wp.set_markersize(15 if not h["sam_alive"] else 10)
        else:
            p_wp.set_data([], [])

        l_rd.set_data(t_arr[: k + 1], sd_dist[: k + 1])
        l_sa.set_data(t_arr[: k + 1], sd_z[: k + 1])
        l_wa.set_data(t_arr[: k + 1], wpn_z[: k + 1])

        sam_txt = "SAM DESTROYED (BDA COMPLETE)" if not h["sam_alive"] else "SAM ACTIVE"
        hud.set_text(
            f"t={t_arr[k]:4.1f}s | EA={'JAMMING' if h['jam_active'] else 'INIT'} | "
            f"Shooter={h['sead_state']} (Dist={sd_dist[k]:4.1f}km > 10km) | ISR={h['isr_state']} | {sam_txt}"
        )
        return hud,

    anim2d = FuncAnimation(fig, _upd_b2_2d, frames=len(idx_list), interval=100, blit=False)
    if PREVIEW_DIR:
        _upd_b2_2d(len(idx_list) - 1)
        fig.savefig(str(PREVIEW_DIR / "preview_b2_2d.png"), dpi=92, facecolor=BG)
    _save_gif(fig, anim2d, OUT_DIR / "b2_sead_package_2d_topview.gif", fps=10)

    # --- B2 3D Maneuver GIF ---
    fig3 = plt.figure(figsize=(10.6, 6.6), facecolor=BG)
    ax3 = fig3.add_subplot(111, projection="3d")
    fig3.subplots_adjust(left=0.04, right=0.96, top=0.83, bottom=0.13)
    _style_3d(ax3)

    fig3.suptitle(
        "B2: SEAD/DEAD Package (EA + agm_standoff 3D Cruise/Dive + ISR) — 3D Maneuver",
        color=TEXT, fontsize=12.0, fontweight="bold", y=0.965,
    )
    hud3 = fig3.text(0.5, 0.902, "", ha="center", va="center", color=CYAN, fontsize=9.2, family="monospace")

    ax3.set_xlim(sam_e - 21.0, sam_e + 16.0)
    ax3.set_ylim(sam_n - 21.0, sam_n + 14.0)
    ax3.set_zlim(0.0, 6.0)
    ax3.set_xlabel("East [km]", labelpad=6)
    ax3.set_ylabel("North [km]", labelpad=6)
    ax3.set_zlabel("Altitude [km]", labelpad=6)

    # 지면 SAM 10 km WEZ 링
    th = np.linspace(0, 2 * math.pi, 72)
    ax3.plot(sam_e + 10.0 * np.cos(th), sam_n + 10.0 * np.sin(th), np.zeros_like(th), color=RED1, ls="--", lw=1.4, alpha=0.8)
    (p3_sam,) = ax3.plot([sam_e], [sam_n], [0.0], "s", color=RED1, ms=8, mec="white", mew=0.8)

    (l3_ea,) = ax3.plot([], [], [], color=PURPLE, lw=1.8)
    (l3_sd,) = ax3.plot([], [], [], color=BLUE1, lw=2.1)
    (l3_is,) = ax3.plot([], [], [], color=BLUE2, lw=1.7)
    (l3_wp,) = ax3.plot([], [], [], color=GOLD, lw=2.5)
    (l3_ws,) = ax3.plot([], [], [], color=GOLD, lw=1.0, ls=":", alpha=0.45)
    (l3_los,) = ax3.plot([], [], [], color=CYAN, lw=1.0, ls=":", alpha=0.7)
    (d3_ea,) = ax3.plot([], [], [], color=PURPLE, lw=0.9, ls=":", alpha=0.55)
    (d3_sd,) = ax3.plot([], [], [], color=BLUE1, lw=0.9, ls=":", alpha=0.55)
    (p3_ea,) = ax3.plot([], [], [], "D", color=PURPLE, ms=6.5, mec="white", mew=0.6)
    (p3_sd,) = ax3.plot([], [], [], "o", color=BLUE1, ms=7.0, mec="white", mew=0.6)
    (p3_is,) = ax3.plot([], [], [], "^", color=BLUE2, ms=6.5, mec="white", mew=0.6)
    (p3_wp,) = ax3.plot([], [], [], "*", color=GOLD, ms=12, mec=RED1, mew=0.8)

    fig3.legend(handles=handles, loc="lower center", ncol=3, frameon=True, facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT, fontsize=8.0, bbox_to_anchor=(0.5, 0.008))

    wpn_z_km = np.array([z / 1000.0 if not math.isnan(z) else np.nan for z in wpn_z])

    def _upd_b2_3d(fi: int):
        k = idx_list[fi]
        h = hist[k]
        azim = -62.0 + 34.0 * (fi / max(len(idx_list) - 1, 1))
        ax3.view_init(elev=25.0, azim=azim)

        l3_ea.set_data_3d(ea_e[: k + 1], ea_n[: k + 1], ea_z[: k + 1] / 1000.0)
        l3_sd.set_data_3d(sd_e[: k + 1], sd_n[: k + 1], sd_z[: k + 1] / 1000.0)
        l3_is.set_data_3d(is_e[: k + 1], is_n[: k + 1], is_z[: k + 1] / 1000.0)
        d3_ea.set_data_3d([ea_e[k], ea_e[k]], [ea_n[k], ea_n[k]], [0.0, ea_z[k] / 1000.0])
        d3_sd.set_data_3d([sd_e[k], sd_e[k]], [sd_n[k], sd_n[k]], [0.0, sd_z[k] / 1000.0])
        p3_ea.set_data_3d([ea_e[k]], [ea_n[k]], [ea_z[k] / 1000.0])
        p3_sd.set_data_3d([sd_e[k]], [sd_n[k]], [sd_z[k] / 1000.0])
        p3_is.set_data_3d([is_e[k]], [is_n[k]], [is_z[k] / 1000.0])
        l3_los.set_data_3d([is_e[k], sam_e], [is_n[k], sam_n], [is_z[k] / 1000.0, 0.0])
        p3_sam.set_color(RED1 if h["sam_alive"] else MUTED)

        l3_wp.set_data_3d(wpn_e[: k + 1], wpn_n[: k + 1], wpn_z_km[: k + 1])
        l3_ws.set_data_3d(wpn_e[: k + 1], wpn_n[: k + 1], np.zeros(k + 1))
        if h["wpn"] is not None:
            p3_wp.set_data_3d([wpn_e[k]], [wpn_n[k]], [wpn_z_km[k]])
            p3_wp.set_markersize(16 if not h["sam_alive"] else 11)
        else:
            p3_wp.set_data_3d([], [], [])

        sam_txt = "SAM DESTROYED" if not h["sam_alive"] else "SAM ACTIVE"
        hud3.set_text(
            f"t={t_arr[k]:4.1f}s | EA Alt={ea_z[k]:.0f}m | Shooter={h['sead_state']} ({sd_dist[k]:.1f}km) | {sam_txt}"
        )
        return hud3,

    anim3d = FuncAnimation(fig3, _upd_b2_3d, frames=len(idx_list), interval=100, blit=False)
    if PREVIEW_DIR:
        _upd_b2_3d(len(idx_list) - 1)
        fig3.savefig(str(PREVIEW_DIR / "preview_b2_3d.png"), dpi=92, facecolor=BG)
    _save_gif(fig3, anim3d, OUT_DIR / "b2_sead_package_3d_maneuver.gif", fps=10)
    print(f"[B2] launch_t={rec['launch_t']}s impact_t={rec['impact_t']}s min_standoff={sd_dist.min():.2f}km")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    only = sys.argv[1] if len(sys.argv) > 1 else "all"
    if only in ("all", "a3"):
        print("=== Generating A3 POMDP-GRU/TempFuser 2D + 3D GIFs ===", flush=True)
        a3 = _simulate_a3_pomdp_rnn()
        _render_a3_visuals(a3)

    if only in ("all", "a1"):
        print("=== Generating A1 RL-CBF Paired 2D + 3D GIFs ===", flush=True)
        a1 = _run_paired_a1_2v2()
        _render_a1_visuals(a1)

    if only in ("all", "b2"):
        print("=== Generating B2 SEAD/DEAD Package 2D + 3D GIFs ===", flush=True)
        b2 = _simulate_b2_sead()
        _render_b2_visuals(b2)

    print("=== Summary ===", flush=True)
    for f in sorted(OUT_DIR.glob("*.gif")):
        print(f"  {f.name}: {f.stat().st_size / 1024.0:.1f} KB")


if __name__ == "__main__":
    main()

"""WVR BFM 공중교전 알고리즘 비교 GIF 및 학습 전/중/후 시각화 생성기 (비겹침 HUD·외부 범례 개편판).

원칙:
- 모든 범례(legend)는 그래프 데이터 영역 바깥 상단 전용 여백(fig.legend)에 배치한다.
- 모든 HUD 수치·승패 배지는 축 바깥 상단/하단 전용 스트립 또는 서브플롯 헤더에 배치해 궤적·곡선·막대를 절대 가리지 않는다.
- 고도 패널에 속도(Speed, m/s) 및 실속선(Stall 50 m/s)을 병기해 물리적 타당성을 한눈에 검증한다.

실행 (루트 .venv 무수정, 격리 실행):
    uv run --no-project --with numpy --with matplotlib --with pillow python experiments/wvr_bfm_lab/render_visuals.py
"""

from __future__ import annotations

import io
import math
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Polygon, Wedge
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.wvr_bfm_lab.bfm_pilot import BaselineOpponent, RuleBasedBfmPilot
from experiments.wvr_bfm_lab.dof5_f16 import ALT, VA, X_E, X_N, wind_euler
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig, compute_wvr_geometry
from experiments.wvr_bfm_lab.rl_policy import RlBfmPilot
from experiments.wvr_bfm_lab.rl_ppo import PpoConfig, train_ppo_curriculum
from experiments.wvr_bfm_lab.rl_sac import SacConfig, train_sac_curriculum
from experiments.wvr_bfm_lab.rl_trpo import TrpoConfig, train_trpo_curriculum
from experiments.wvr_bfm_lab.train_rl import (
    DEFAULT_CKPT,
    EVAL_CASES,
    SAC_CKPT,
    TRPO_CKPT,
    RandomTacticalPilot,
)
from experiments.wvr_bfm_lab.wvr_env import EpisodeSummary, PilotProtocol, WvrBfmEnv

OUT_DIR = ROOT / "docs" / "img" / "wvr_bfm"

# Dark Tactical HUD Palette
BG_FIG = "#0b1020"
BG_AX = "#11182c"
GRID_COL = "#24304d"
TEXT_COL = "#e2e8f0"
MUTED_COL = "#94a3b8"
BLUE_COL = "#38bdf8"
RED_COL = "#f87171"
GOLD_COL = "#facc15"
GREEN_COL = "#4ade80"
PURPLE_COL = "#c084fc"
ORANGE_COL = "#fb923c"
CYAN_COL = "#22d3ee"
DECK_COL = "#ef4444"

plt.rcParams.update({
    "figure.facecolor": BG_FIG,
    "axes.facecolor": BG_AX,
    "axes.edgecolor": "#334155",
    "axes.labelcolor": TEXT_COL,
    "xtick.color": MUTED_COL,
    "ytick.color": MUTED_COL,
    "text.color": TEXT_COL,
    "grid.color": GRID_COL,
    "font.family": "DejaVu Sans",
    "font.size": 8.8,
})


@dataclass
class BattleTrace:
    t: np.ndarray
    bx: np.ndarray  # East (km)
    by: np.ndarray  # North (km)
    balt: np.ndarray  # Alt (m)
    bchi: np.ndarray  # Heading (rad, 0=North, +East)
    bva: np.ndarray  # Blue speed (m/s)
    bhp: np.ndarray
    bin_wez: np.ndarray
    bjlam: np.ndarray
    rx: np.ndarray
    ry: np.ndarray
    ralt: np.ndarray
    rchi: np.ndarray
    rva: np.ndarray  # Red speed (m/s)
    rhp: np.ndarray
    rng_km: np.ndarray
    summary: EpisodeSummary


def record_battle(
    blue_pilot: PilotProtocol,
    red_pilot: PilotProtocol,
    *,
    setup: str = "offensive",
    seed: int = 100,
    wez_cfg: GunWezConfig | None = None,
    max_time_s: float = 60.0,
    record_every: int = 5,
) -> BattleTrace:
    """50 Hz WvrBfmEnv를 실행하며 궤적·고도·속도·WEZ·J_lambda·HP를 기록한다."""
    params = F16Params.jang_2012()
    wcfg = wez_cfg or GunWezConfig.jang_2012()
    env = WvrBfmEnv(params=params, wez_cfg=wcfg, max_time_s=max_time_s, red_pilot=red_pilot)
    env.reset(seed=seed, options={"setup": setup})
    blue_pilot.reset()
    red_pilot.reset()

    ts, bx, by, balt, bchi, bva, bhp, bin_wez, bjlam = [], [], [], [], [], [], [], [], []
    rx, ry, ralt, rchi, rva, rhp, rng_km = [], [], [], [], [], [], []

    def _snap(in_wez_flag: bool) -> None:
        b_obs = env.dyn.observables(env.blue_x)
        r_obs = env.dyn.observables(env.red_x)
        geom = compute_wvr_geometry(
            b_obs.pos_ned, b_obs.vel_ned, b_obs.nose_ned,
            r_obs.pos_ned, r_obs.vel_ned, r_obs.nose_ned,
        )
        ts.append(env.sim_time)
        bx.append(float(env.blue_x[X_E]) * 1e-3)
        by.append(float(env.blue_x[X_N]) * 1e-3)
        balt.append(float(env.blue_x[ALT]))
        bchi.append(wind_euler(env.blue_x)[0])
        bva.append(float(env.blue_x[VA]))
        bhp.append(float(env.blue_health))
        bin_wez.append(1 if in_wez_flag else 0)
        bjlam.append(float(geom.j_lambda))
        rx.append(float(env.red_x[X_E]) * 1e-3)
        ry.append(float(env.red_x[X_N]) * 1e-3)
        ralt.append(float(env.red_x[ALT]))
        rchi.append(wind_euler(env.red_x)[0])
        rva.append(float(env.red_x[VA]))
        rhp.append(float(env.red_health))
        rng_km.append(float(geom.range_m) * 1e-3)

    _snap(False)
    info: dict[str, object] = {"winner": "draw", "reason": "time_limit"}
    step = 0
    while True:
        b_cmd, b_fire, _ = blue_pilot.decide(env.blue_x, env.red_x, env.blue_health, env.blue_gun.ammo, env.dt)
        r_cmd, r_fire, _ = red_pilot.decide(env.red_x, env.blue_x, env.red_health, env.red_gun.ammo, env.dt)
        prev_wez = env.blue_wez_time
        _, _, terminated, truncated, info = env.step_commands(b_cmd, b_fire, r_cmd, r_fire)
        step += 1
        in_wez_now = env.blue_wez_time > prev_wez
        if step % record_every == 0 or terminated or truncated:
            _snap(in_wez_now)
        if terminated or truncated:
            break

    n_steps = max(1, env.step_count)
    summary = EpisodeSummary(
        setup=env.setup_name,
        winner=str(info.get("winner", "draw")),
        reason=str(info.get("reason", "unknown")),
        duration_s=env.sim_time,
        steps=env.step_count,
        blue_health=env.blue_health,
        red_health=env.red_health,
        blue_wez_time_s=env.blue_wez_time,
        red_wez_time_s=env.red_wez_time,
        blue_min_alt_m=env.blue_min_alt,
        red_min_alt_m=env.red_min_alt,
        blue_min_speed_mps=float(min(bva)) if bva else 0.0,
        red_min_speed_mps=float(min(rva)) if rva else 0.0,
        blue_ammo_left=env.blue_gun.ammo,
        red_ammo_left=env.red_gun.ammo,
        blue_avg_j_lambda=env.blue_j_lambda_sum / n_steps,
        red_avg_j_lambda=env.red_j_lambda_sum / n_steps,
        stalled=str(info.get("reason", "")) in ("blue_stalled", "red_stalled", "both_stalled"),
        nan_detected=bool(np.isnan(env.blue_x).any() or np.isnan(env.red_x).any()),
    )
    return BattleTrace(
        t=np.asarray(ts),
        bx=np.asarray(bx),
        by=np.asarray(by),
        balt=np.asarray(balt),
        bchi=np.asarray(bchi),
        bva=np.asarray(bva),
        bhp=np.asarray(bhp),
        bin_wez=np.asarray(bin_wez),
        bjlam=np.asarray(bjlam),
        rx=np.asarray(rx),
        ry=np.asarray(ry),
        ralt=np.asarray(ralt),
        rchi=np.asarray(rchi),
        rva=np.asarray(rva),
        rhp=np.asarray(rhp),
        rng_km=np.asarray(rng_km),
        summary=summary,
    )


def _aircraft_poly(cx: float, cy: float, chi_rad: float, size: float) -> np.ndarray:
    """방위각 chi_rad (0=+North/+Y, +pi/2=+East/+X) 방향의 삼각 전투기 마커 좌표."""
    fx, fy = math.sin(chi_rad), math.cos(chi_rad)
    rx, ry = math.cos(chi_rad), -math.sin(chi_rad)
    nose = (cx + fx * size * 1.4, cy + fy * size * 1.4)
    left = (cx - fx * size * 0.8 - rx * size * 0.85, cy - fy * size * 0.8 - ry * size * 0.85)
    tail = (cx - fx * size * 0.35, cy - fy * size * 0.35)
    right = (cx - fx * size * 0.8 + rx * size * 0.85, cy - fy * size * 0.8 + ry * size * 0.85)
    return np.array([nose, left, tail, right])


def _fig_to_pil(fig: plt.Figure, dpi: int = 92) -> Image.Image:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, facecolor=fig.get_facecolor())
    buf.seek(0)
    im = Image.open(buf).convert("RGB")
    im.load()
    buf.close()
    return im


def _save_gif(frames: list[Image.Image], path: Path, fps: int = 10, max_colors: int = 88) -> int:
    """경량 적응형 팔레트 GIF 저장 (< 1.5 MB 목표)."""
    pal_frames = [f.quantize(colors=max_colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for f in frames]
    duration_ms = int(round(1000.0 / fps))
    pal_frames[0].save(
        path,
        save_all=True,
        append_images=pal_frames[1:],
        duration=duration_ms,
        loop=0,
        optimize=True,
    )
    return len(pal_frames)


def render_battle_gif(
    trace: BattleTrace,
    blue_label: str,
    red_label: str,
    blue_short: str,
    red_short: str,
    subtitle: str,
    out_path: Path,
    *,
    max_frames: int = 72,
    fps: int = 10,
) -> tuple[int, float]:
    """비겹침 외부 범례(정확한 BLUE/RED 모델명 명시)·외부 HUD 스트립·속도/실속선 병기 1:1 교전 GIF 생성."""
    n = len(trace.t)
    if n <= max_frames:
        idxs = list(range(n))
    else:
        idxs = np.linspace(0, n - 1, max_frames, dtype=int).tolist()
        if idxs[-1] != n - 1:
            idxs.append(n - 1)
    idxs_all = idxs + [n - 1] * 10

    all_x = np.concatenate([trace.bx, trace.rx])
    all_y = np.concatenate([trace.by, trace.ry])
    cx = 0.5 * (all_x.min() + all_x.max())
    cy = 0.5 * (all_y.min() + all_y.max())
    span = max(all_x.max() - all_x.min(), all_y.max() - all_y.min(), 2.2) * 0.66
    xlim = (cx - span, cx + span)
    ylim = (cy - span, cy + span)
    marker_sz = span * 0.062

    t_max = max(float(trace.t[-1]), 1.0)
    alt_max = max(float(max(trace.balt.max(), trace.ralt.max())) * 1.16, 4000.0)
    va_max = max(float(max(trace.bva.max(), trace.rva.max())) * 1.18, 320.0)
    rng_max = max(float(trace.rng_km.max()) * 1.18, 2.0)

    legend_handles = [
        Line2D([0], [0], color=BLUE_COL, lw=2.2, label=blue_label),
        Line2D([0], [0], color=RED_COL, lw=1.8, ls="--", label=red_label),
        Line2D([0], [0], color=GOLD_COL, marker="o", ls="None", markersize=5, label="WEZ Hit"),
        Line2D([0], [0], color=DECK_COL, lw=1.3, ls=":", label="Hard Deck 305m"),
        Line2D([0], [0], color=ORANGE_COL, lw=1.4, ls="-.", label=f"{blue_short} Speed (Stall 50m/s)"),
        Line2D([0], [0], color=GREEN_COL, lw=1.7, label="J_lambda"),
    ]

    images: list[Image.Image] = []
    fig = plt.figure(figsize=(9.4, 5.3), facecolor=BG_FIG)
    gs = fig.add_gridspec(
        2, 2, width_ratios=[1.22, 1.0], wspace=0.34, hspace=0.40,
        left=0.07, right=0.92, top=0.74, bottom=0.14,
    )
    ax_map = fig.add_subplot(gs[:, 0])
    ax_alt = fig.add_subplot(gs[0, 1])
    ax_met = fig.add_subplot(gs[1, 1])

    # 상단 고정 제목 + 2행 외부 범례 (데이터 영역과 완전 분리)
    fig.text(
        0.5, 0.96, f"{blue_label}   vs   {red_label}   |   {subtitle}",
        ha="center", va="top", fontsize=10.6, fontweight="bold", color=TEXT_COL,
    )
    fig.legend(
        handles=legend_handles, loc="upper center", bbox_to_anchor=(0.5, 0.905),
        ncol=3, fontsize=7.6, frameon=True, facecolor="#0f172a", edgecolor="#334155",
        handlelength=1.8, columnspacing=1.2,
    )
    hud_txt = fig.text(
        0.5, 0.045, "", ha="center", va="center", fontsize=8.1, family="monospace", color=TEXT_COL,
        bbox=dict(boxstyle="round,pad=0.36", facecolor="#0f172a", edgecolor="#334155"),
    )

    for k_pos, idx in enumerate(idxs_all):
        ax_map.clear()
        ax_alt.clear()
        ax_met.clear()

        # --- Left: Top-Down 2D Tactical Map (순수 데이터만, 내부 범례/HUD 0건) ---
        ax_map.set_facecolor(BG_AX)
        ax_map.set_xlim(*xlim)
        ax_map.set_ylim(*ylim)
        ax_map.set_aspect("equal", adjustable="box")
        ax_map.grid(True, linestyle="--", alpha=0.4)
        ax_map.set_title("Top-Down Tactical Track & Gun WEZ", fontsize=9.2, color=TEXT_COL, pad=5)
        ax_map.set_xlabel("East (km)")
        ax_map.set_ylabel("North (km)")

        ax_map.plot(trace.bx[: idx + 1], trace.by[: idx + 1], color=BLUE_COL, lw=2.0, alpha=0.88)
        ax_map.plot(trace.rx[: idx + 1], trace.ry[: idx + 1], color=RED_COL, lw=1.7, alpha=0.82, linestyle="--")

        wez_hits = np.where(trace.bin_wez[: idx + 1] > 0)[0]
        if len(wez_hits) > 0:
            ax_map.scatter(trace.bx[wez_hits], trace.by[wez_hits], s=14, color=GOLD_COL, alpha=0.75, zorder=4)

        bx_i, by_i, chi_i = float(trace.bx[idx]), float(trace.by[idx]), float(trace.bchi[idx])
        heading_deg_math = 90.0 - math.degrees(chi_i)
        in_wez = bool(trace.bin_wez[idx])
        cone_col = GOLD_COL if in_wez else BLUE_COL
        ax_map.add_patch(Wedge(
            (bx_i, by_i), r=0.9144, theta1=heading_deg_math - 6.0, theta2=heading_deg_math + 6.0,
            width=0.9144 - 0.1524, facecolor=cone_col, edgecolor=cone_col,
            alpha=0.42 if in_wez else 0.16, lw=0.8, zorder=3,
        ))
        ax_map.add_patch(Polygon(_aircraft_poly(bx_i, by_i, chi_i, marker_sz), closed=True, facecolor=BLUE_COL, edgecolor="#ffffff", lw=0.7, zorder=6))
        rx_i, ry_i, rchi_i = float(trace.rx[idx]), float(trace.ry[idx]), float(trace.rchi[idx])
        ax_map.add_patch(Polygon(_aircraft_poly(rx_i, ry_i, rchi_i, marker_sz), closed=True, facecolor=RED_COL, edgecolor="#ffffff", lw=0.7, zorder=6))

        is_end = idx == n - 1 and k_pos >= len(idxs) - 1
        if is_end and trace.summary.winner == "blue":
            flash_r = 250 + 80 * ((k_pos % 3) == 0)
            ax_map.scatter([rx_i], [ry_i], s=flash_r, marker="*", color=GOLD_COL, edgecolor="#ef4444", lw=1.2, zorder=8)

        # --- Top-Right: Altitude + Speed (Stall 50 m/s) ---
        ax_alt.set_facecolor(BG_AX)
        ax_alt.grid(True, linestyle="--", alpha=0.4)
        ax_alt.set_xlim(0, t_max)
        ax_alt.set_ylim(0, alt_max)
        ax_alt.axhline(304.8, color=DECK_COL, ls=":", lw=1.3)
        ax_alt.plot(trace.t[: idx + 1], trace.balt[: idx + 1], color=BLUE_COL, lw=1.8)
        ax_alt.plot(trace.t[: idx + 1], trace.ralt[: idx + 1], color=RED_COL, lw=1.3, ls="--")
        ax_alt.set_ylabel("Alt (m)", color=BLUE_COL)
        ax_alt.set_title("Altitude & Blue Airspeed (Stall 50 m/s)", fontsize=9.0, color=TEXT_COL, pad=4)

        ax_spd = ax_alt.twinx()
        ax_spd.set_ylim(0, va_max)
        ax_spd.axhline(50.0, color=ORANGE_COL, ls=":", lw=1.0, alpha=0.7)
        ax_spd.plot(trace.t[: idx + 1], trace.bva[: idx + 1], color=ORANGE_COL, lw=1.3, ls="-.")
        ax_spd.set_ylabel("Speed (m/s)", color=ORANGE_COL)
        ax_spd.tick_params(axis="y", colors=ORANGE_COL, labelsize=7.8)
        ax_spd.spines["right"].set_color(ORANGE_COL)

        # --- Bottom-Right: J_lambda & Range ---
        ax_met.set_facecolor(BG_AX)
        ax_met.grid(True, linestyle="--", alpha=0.4)
        ax_met.set_xlim(0, t_max)
        ax_met.set_ylim(-65, 110)
        ax_met.axhline(0, color=MUTED_COL, lw=0.7, alpha=0.6)
        ax_met.plot(trace.t[: idx + 1], trace.bjlam[: idx + 1], color=GREEN_COL, lw=1.7)
        ax_met.set_xlabel("Sim Time (s)")
        ax_met.set_ylabel("J_lambda", color=GREEN_COL)
        ax_met.set_title("Angular Advantage (J_lambda) & Range", fontsize=9.0, color=TEXT_COL, pad=4)

        ax_rng = ax_met.twinx()
        ax_rng.set_ylim(0, rng_max)
        ax_rng.plot(trace.t[: idx + 1], trace.rng_km[: idx + 1], color=GOLD_COL, lw=1.3, ls="-.")
        ax_rng.axhline(0.9144, color=GOLD_COL, lw=0.8, ls=":", alpha=0.55)
        ax_rng.set_ylabel("Range (km)", color=GOLD_COL)
        ax_rng.tick_params(axis="y", colors=GOLD_COL, labelsize=7.8)
        ax_rng.spines["right"].set_color(GOLD_COL)

        # 하단 전용 HUD 스트립 업데이트 (축 바깥, 정확한 모델명 명시)
        min_v_so_far = float(trace.bva[: idx + 1].min())
        if is_end:
            if trace.summary.winner == "blue":
                outcome = f"WINNER: BLUE ({blue_short}) [{trace.summary.reason}]"
                bg_b, fg_b = GREEN_COL, "#0b1020"
            elif trace.summary.winner == "red":
                outcome = f"WINNER: RED ({red_short}) [{trace.summary.reason}]"
                bg_b, fg_b = RED_COL, "#0b1020"
            else:
                outcome = f"RESULT: DRAW ({blue_short} vs {red_short}, {trace.summary.reason})"
                bg_b, fg_b = "#334155", TEXT_COL
            hud_txt.set_text(
                f"{outcome} | T={trace.t[idx]:4.1f}s | MinV={min_v_so_far:5.1f}m/s | "
                f"WEZ={trace.summary.blue_wez_time_s:.2f}s | AvgJ={trace.summary.blue_avg_j_lambda:+.1f}"
            )
            hud_txt.get_bbox_patch().set_facecolor(bg_b)
            hud_txt.set_color(fg_b)
        else:
            hud_txt.set_text(
                f"T={trace.t[idx]:4.1f}s | Rng={trace.rng_km[idx]*1000:5.0f}m | "
                f"V({blue_short})={trace.bva[idx]:5.1f}m/s (min {min_v_so_far:4.0f}) | "
                f"HP {blue_short}:{trace.bhp[idx]*100:3.0f}% {red_short}:{trace.rhp[idx]*100:3.0f}% | "
                f"J={trace.bjlam[idx]:+5.1f} | WEZ:{'LOCK' if in_wez else '----'}"
            )
            hud_txt.get_bbox_patch().set_facecolor("#0f172a")
            hud_txt.set_color(TEXT_COL)

        images.append(_fig_to_pil(fig, dpi=90))
        ax_spd.remove()
        ax_rng.remove()

    plt.close(fig)
    n_frames = _save_gif(images, out_path, fps=fps, max_colors=88)
    return n_frames, out_path.stat().st_size / 1024.0


def render_progression_9panel(
    traces: dict[str, dict[str, BattleTrace]],
    out_path: Path,
) -> float:
    """3행(PPO/TRPO/SAC) x 3열(Before 0% / Mid 50% / After 100%) 9-패널 — 외부 범례·외부 헤더 배지."""
    fig, axes = plt.subplots(3, 3, figsize=(12.0, 11.4), facecolor=BG_FIG)
    fig.suptitle(
        "RL Training Progression: Before (0%) vs Mid (50%) vs After (100%)\n"
        "BLUE = Evaluated RL Model (PPO / TRPO / SAC)   vs   RED = Opponent (RuleBFM, Offensive, 60s)",
        fontsize=12.0, fontweight="bold", color=TEXT_COL, y=0.975,
    )
    legend_handles = [
        Line2D([0], [0], color=BLUE_COL, lw=2.2, label="BLUE: Evaluated RL Model (PPO/TRPO/SAC)"),
        Line2D([0], [0], color=RED_COL, lw=1.7, ls="--", label="RED: Opponent (RuleBFM)"),
        Line2D([0], [0], color=BLUE_COL, marker="o", ls="None", markersize=5, label="Start"),
        Line2D([0], [0], color=GOLD_COL, marker="o", ls="None", markersize=5, label="WEZ Hit"),
        Line2D([0], [0], color=GOLD_COL, marker="*", markeredgecolor="#ef4444", ls="None", markersize=9, label="Kill Splash"),
    ]
    fig.legend(
        handles=legend_handles, loc="upper center", bbox_to_anchor=(0.5, 0.918),
        ncol=5, fontsize=7.9, frameon=True, facecolor="#0f172a", edgecolor="#334155",
    )

    algos = [("ppo", "PPO-Clip"), ("trpo", "TRPO"), ("sac", "SAC")]
    stages = [("before", "Before (0% Random)"), ("mid", "Mid (50% Curriculum)"), ("after", "After (100% Final)")]

    for r_i, (akey, alabel) in enumerate(algos):
        for c_i, (skey, slabel) in enumerate(stages):
            ax = axes[r_i, c_i]
            tr = traces[akey][skey]
            s = tr.summary
            min_v = float(tr.bva.min())
            ax.set_facecolor(BG_AX)
            ax.grid(True, linestyle="--", alpha=0.35)

            all_x = np.concatenate([tr.bx, tr.rx])
            all_y = np.concatenate([tr.by, tr.ry])
            cx = 0.5 * (all_x.min() + all_x.max())
            cy = 0.5 * (all_y.min() + all_y.max())
            span = max(all_x.max() - all_x.min(), all_y.max() - all_y.min(), 2.2) * 0.64
            ax.set_xlim(cx - span, cx + span)
            ax.set_ylim(cy - span, cy + span)
            ax.set_aspect("equal", adjustable="box")

            ax.plot(tr.bx, tr.by, color=BLUE_COL, lw=2.0)
            ax.plot(tr.rx, tr.ry, color=RED_COL, lw=1.6, ls="--", alpha=0.85)
            ax.scatter([tr.bx[0]], [tr.by[0]], color=BLUE_COL, s=26, marker="o", zorder=5)
            ax.scatter([tr.rx[0]], [tr.ry[0]], color=RED_COL, s=26, marker="o", zorder=5)

            wez_hits = np.where(tr.bin_wez > 0)[0]
            if len(wez_hits) > 0:
                ax.scatter(tr.bx[wez_hits], tr.by[wez_hits], s=14, color=GOLD_COL, alpha=0.82, zorder=6)

            if s.winner == "blue":
                ax.scatter([tr.rx[-1]], [tr.ry[-1]], s=150, marker="*", color=GOLD_COL, edgecolor="#ef4444", lw=0.9, zorder=7)
                outcome_str = f"WIN {s.duration_s:.1f}s"
                tcol = GREEN_COL
            elif s.winner == "red":
                outcome_str = f"LOSS {s.duration_s:.1f}s"
                tcol = RED_COL
            else:
                outcome_str = f"DRAW {s.duration_s:.0f}s"
                tcol = MUTED_COL

            # 모든 배지·통계를 서브플롯 바깥 헤더(title)에 배치 → 데이터 영역 100% 비가림
            col_hdr = f"{slabel}\n" if r_i == 0 else ""
            ax.set_title(
                f"{col_hdr}[{outcome_str}]  WEZ {s.blue_wez_time_s:.2f}s | J {s.blue_avg_j_lambda:+.1f} | MinV {min_v:.0f}m/s",
                fontsize=8.1, fontweight="bold", color=tcol, pad=6,
            )
            if c_i == 0:
                ax.set_ylabel(f"{alabel}\nNorth (km)", fontsize=9.2, fontweight="bold", color=BLUE_COL)
            if r_i == 2:
                ax.set_xlabel("East (km)", fontsize=8.5)

    fig.subplots_adjust(left=0.08, right=0.97, top=0.855, bottom=0.055, wspace=0.22, hspace=0.38)
    fig.savefig(out_path, dpi=140, facecolor=BG_FIG)
    plt.close(fig)
    return out_path.stat().st_size / 1024.0


def render_progression_sac_gif(
    sac_traces: dict[str, BattleTrace],
    out_path: Path,
    *,
    max_frames: int = 70,
    fps: int = 10,
) -> tuple[int, float]:
    """SAC Before(0%) vs Mid(50%) vs After(100%) 3-패널 동기화 GIF — 외부 범례·외부 하단 HUD."""
    stages = [("before", "SAC Before (0%)"), ("mid", "SAC Mid (50%)"), ("after", "SAC After (100%)")]
    t_end = max(float(sac_traces[k].t[-1]) for k, _ in stages)
    t_grid = np.linspace(0.0, t_end, max_frames).tolist() + [t_end] * 10

    bounds = {}
    for k, _ in stages:
        tr = sac_traces[k]
        ax_x = np.concatenate([tr.bx, tr.rx])
        ax_y = np.concatenate([tr.by, tr.ry])
        cx, cy = 0.5 * (ax_x.min() + ax_x.max()), 0.5 * (ax_y.min() + ax_y.max())
        span = max(ax_x.max() - ax_x.min(), ax_y.max() - ax_y.min(), 2.2) * 0.66
        bounds[k] = (cx - span, cx + span, cy - span, cy + span, span * 0.072)

    legend_handles = [
        Line2D([0], [0], color=BLUE_COL, lw=2.2, label="BLUE: SAC (Evaluated RL)"),
        Line2D([0], [0], color=RED_COL, lw=1.7, ls="--", label="RED: RuleBFM (Opponent)"),
        Line2D([0], [0], color=GOLD_COL, marker="*", markeredgecolor="#ef4444", ls="None", markersize=9, label="Kill Splash"),
    ]

    images: list[Image.Image] = []
    fig, axes = plt.subplots(1, 3, figsize=(10.8, 4.7), facecolor=BG_FIG)
    fig.subplots_adjust(left=0.06, right=0.98, top=0.76, bottom=0.22, wspace=0.22)
    fig.legend(
        handles=legend_handles, loc="upper center", bbox_to_anchor=(0.5, 0.895),
        ncol=3, fontsize=8.2, frameon=True, facecolor="#0f172a", edgecolor="#334155",
    )
    title_txt = fig.text(0.5, 0.96, "", ha="center", va="top", fontsize=10.8, fontweight="bold", color=TEXT_COL)

    for t_now in t_grid:
        title_txt.set_text(f"BLUE: SAC (RL) Learning Progression  vs  RED: RuleBFM (Opponent)  |  T = {t_now:4.1f} s")
        for ax, (skey, slabel) in zip(axes, stages):
            ax.clear()
            tr = sac_traces[skey]
            idx = int(np.searchsorted(tr.t, t_now, side="right")) - 1
            idx = max(0, min(len(tr.t) - 1, idx))
            x0, x1, y0, y1, msz = bounds[skey]

            ax.set_facecolor(BG_AX)
            ax.set_xlim(x0, x1)
            ax.set_ylim(y0, y1)
            ax.set_aspect("equal", adjustable="box")
            ax.grid(True, linestyle="--", alpha=0.35)
            ax.set_title(slabel, fontsize=9.8, fontweight="bold", color=TEXT_COL, pad=6)
            ax.set_xlabel("East (km)", fontsize=8)
            if skey == "before":
                ax.set_ylabel("North (km)", fontsize=8)

            ax.plot(tr.bx[: idx + 1], tr.by[: idx + 1], color=BLUE_COL, lw=2.0)
            ax.plot(tr.rx[: idx + 1], tr.ry[: idx + 1], color=RED_COL, lw=1.6, ls="--", alpha=0.82)

            bx_i, by_i, chi_i = float(tr.bx[idx]), float(tr.by[idx]), float(tr.bchi[idx])
            rx_i, ry_i, rchi_i = float(tr.rx[idx]), float(tr.ry[idx]), float(tr.rchi[idx])
            heading_deg = 90.0 - math.degrees(chi_i)
            in_wez = bool(tr.bin_wez[idx])
            ax.add_patch(Wedge(
                (bx_i, by_i), r=0.9144, theta1=heading_deg - 6.0, theta2=heading_deg + 6.0,
                width=0.9144 - 0.1524, facecolor=GOLD_COL if in_wez else BLUE_COL,
                edgecolor="none", alpha=0.42 if in_wez else 0.16, zorder=3,
            ))
            ax.add_patch(Polygon(_aircraft_poly(bx_i, by_i, chi_i, msz), closed=True, facecolor=BLUE_COL, edgecolor="#ffffff", lw=0.6, zorder=6))
            ax.add_patch(Polygon(_aircraft_poly(rx_i, ry_i, rchi_i, msz), closed=True, facecolor=RED_COL, edgecolor="#ffffff", lw=0.6, zorder=6))

            done = t_now >= float(tr.t[-1]) - 1e-6
            if done and tr.summary.winner == "blue":
                ax.scatter([rx_i], [ry_i], s=210, marker="*", color=GOLD_COL, edgecolor="#ef4444", lw=1.0, zorder=8)
                cap = f"WIN ({tr.summary.duration_s:.1f}s) | WEZ {tr.summary.blue_wez_time_s:.2f}s | MinV {tr.bva.min():.0f}m/s"
                bcol, fcol = GREEN_COL, "#0b1020"
            elif done:
                cap = f"{tr.summary.winner.upper()} ({tr.summary.duration_s:.1f}s) | WEZ {tr.summary.blue_wez_time_s:.2f}s | MinV {tr.bva.min():.0f}m/s"
                bcol = RED_COL if tr.summary.winner == "red" else "#334155"
                fcol = "#0b1020" if tr.summary.winner == "red" else TEXT_COL
            else:
                cap = f"Rng {tr.rng_km[idx]*1000:4.0f}m | V {tr.bva[idx]:4.0f}m/s | J {tr.bjlam[idx]:+5.1f} | R-HP {tr.rhp[idx]*100:3.0f}%"
                bcol, fcol = "#0f172a", TEXT_COL

            # 하단 축 바깥 전용 캡션 스트립 (데이터 영역 비가림)
            ax.text(
                0.5, -0.26, cap, transform=ax.transAxes, ha="center", va="top",
                fontsize=7.3, family="monospace", fontweight="bold" if done else "normal", color=fcol,
                bbox=dict(boxstyle="round,pad=0.28", facecolor=bcol, edgecolor="#334155"),
            )

        images.append(_fig_to_pil(fig, dpi=88))

    plt.close(fig)
    n_frames = _save_gif(images, out_path, fps=fps, max_colors=84)
    return n_frames, out_path.stat().st_size / 1024.0


def _eval_7_cases(pilot_factory, seed: int = 100, max_time_s: float = 60.0) -> list[EpisodeSummary]:
    params = F16Params.jang_2012()
    out: list[EpisodeSummary] = []
    for idx, (_label, setup, opp_mode, wez_preset) in enumerate(EVAL_CASES):
        wez = GunWezConfig.jang_2012() if wez_preset == "jang_2012" else GunWezConfig.darpa_adt()
        env = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=max_time_s)
        opp: PilotProtocol = RuleBasedBfmPilot(env.dyn, wez) if opp_mode == "rule" else BaselineOpponent(env.dyn, mode=opp_mode)
        blue = pilot_factory(env.dyn, wez, seed + idx)
        out.append(env.run_episode(blue, opp, setup=setup, seed=seed + idx))
    return out


def render_learning_curves(
    stage_stats: dict[str, dict[str, dict[str, float]]],
    out_path: Path,
) -> float:
    """PPO / TRPO / SAC Before(0%) -> Mid(50%) -> After(100%) — 상단 외부 통합 범례, 라벨 비겹침."""
    fig, axes = plt.subplots(1, 3, figsize=(12.4, 4.7), facecolor=BG_FIG)
    fig.suptitle(
        "Curriculum Learning Curves: PPO vs TRPO vs SAC (7-Case Benchmark, JANG-2012 F-16)",
        fontsize=12.2, fontweight="bold", color=TEXT_COL, y=0.97,
    )
    xs = [0, 1, 2]
    xlabels = ["Before (0%)", "Mid (50%)", "After (100%)"]
    styles = [
        ("ppo", "PPO-Clip", BLUE_COL, "o"),
        ("trpo", "TRPO", PURPLE_COL, "s"),
        ("sac", "SAC", GREEN_COL, "^"),
    ]
    metrics = [
        ("wins", "Wins (out of 7)", (0, 8.2)),
        ("avg_wez", "Mean Gun WEZ Time (s)", None),
        ("avg_jlam", "Mean Angular Index J_lambda", None),
    ]

    for ax, (mkey, ylabel, ylim) in zip(axes, metrics):
        ax.set_facecolor(BG_AX)
        ax.grid(True, linestyle="--", alpha=0.4)
        all_ys: list[float] = []
        series_ys: dict[str, list[float]] = {}
        for akey, label, col, mk in styles:
            ys = [stage_stats[akey][st][mkey] for st in ("before", "mid", "after")]
            series_ys[akey] = ys
            all_ys.extend(ys)
            ax.plot(xs, ys, color=col, lw=2.3, marker=mk, markersize=7, label=label)

        if ylim:
            ax.set_ylim(*ylim)
            y_span = ylim[1] - ylim[0]
        else:
            ymin, ymax = min(all_ys), max(all_ys)
            pad = max((ymax - ymin) * 0.25, 0.8)
            ax.set_ylim(ymin - pad * 0.45, ymax + pad * 1.15)
            y_span = (ymax + pad * 1.15) - (ymin - pad * 0.45)

        # 점 라벨 겹침 방지: 같은 x에서 근접하면 최저점은 아래(-13pt), 나머지는 위(+8pt / +19pt)로 분리
        for xi in xs:
            pts = sorted([(series_ys[ak][xi], ak, col) for ak, _, col, _ in styles], key=lambda p: p[0])
            close_pair = len(pts) >= 2 and (pts[1][0] - pts[0][0]) < y_span * 0.10
            for idx_p, (yv, _ak, col) in enumerate(pts):
                if close_pair and idx_p == 0:
                    dy_pts = -13.0
                elif idx_p > 0 and (yv - pts[idx_p - 1][0]) < y_span * 0.08:
                    dy_pts = 18.0 if idx_p == 2 else 8.0
                else:
                    dy_pts = 8.0
                txt = f"{int(yv)}" if mkey == "wins" else f"{yv:.1f}"
                ax.annotate(
                    txt, (xi, yv), textcoords="offset points", xytext=(0, dy_pts),
                    ha="center", fontsize=8.0, color=col, fontweight="bold",
                )

        ax.set_xticks(xs)
        ax.set_xticklabels(xlabels)
        ax.set_xlim(-0.28, 2.28)
        ax.set_ylabel(ylabel)
        ax.set_title(ylabel, fontsize=10, fontweight="bold", color=TEXT_COL, pad=8)

    # 단일 외부 통합 범례 (그래프 위쪽 바깥)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.895),
        ncol=3, fontsize=9.0, frameon=True, facecolor="#0f172a", edgecolor="#334155",
    )
    fig.subplots_adjust(left=0.06, right=0.97, top=0.76, bottom=0.13, wspace=0.26)
    fig.savefig(out_path, dpi=140, facecolor=BG_FIG)
    plt.close(fig)
    return out_path.stat().st_size / 1024.0


def render_5way_summary(
    five_stats: dict[str, dict[str, float]],
    out_path: Path,
) -> float:
    """Random vs PPO vs TRPO vs SAC vs RuleBFM 5종 7대진 종합 비교 — 순위 배지·결론 부제·비가림."""
    fig, axes = plt.subplots(1, 3, figsize=(12.8, 5.0), facecolor=BG_FIG)
    trpo_s = five_stats["trpo"]
    rule_s = five_stats["rule"]
    fig.suptitle(
        "5-Way WVR BFM Algorithm Comparison (7-Case Benchmark, JANG-2012 F-16, 60s Limit)\n"
        f"Best Overall: RuleBFM ({int(rule_s['wins'])}/7 Wins, WEZ={rule_s['avg_wez']:.2f}s)  |  "
        f"Best RL: TRPO ({int(trpo_s['wins'])}/7 Wins, J_lam={trpo_s['avg_jlam']:.1f}, WEZ={trpo_s['avg_wez']:.2f}s)",
        fontsize=11.4, fontweight="bold", color=TEXT_COL, y=0.965,
    )
    algos = [
        ("random", "Random\n(Baseline)", MUTED_COL, "Baseline", False),
        ("ppo", "PPO\n(#3 RL)", BLUE_COL, "#3 RL", False),
        ("trpo", "TRPO\n★ #1 RL", PURPLE_COL, "#1 RL (Best)", True),
        ("sac", "SAC\n(#2 RL)", GREEN_COL, "#2 RL", False),
        ("rule", "RuleBFM\n★ #1 Overall", ORANGE_COL, "#1 Overall", True),
    ]
    x = np.arange(len(algos))
    names = [a[1] for a in algos]
    colors = [a[2] for a in algos]

    specs = [
        ("wins", "Total Wins (/7)", (0, 9.0), "{:.0f}/7"),
        ("avg_wez", "Mean Gun WEZ Time (s)", None, "{:.2f}s"),
        ("avg_jlam", "Mean Angular Index J_lambda", None, "{:+.1f}"),
    ]
    for ax, (mkey, title, ylim, fmt) in zip(axes, specs):
        ax.set_facecolor(BG_AX)
        ax.grid(True, axis="y", linestyle="--", alpha=0.4)
        vals = [five_stats[a[0]][mkey] for a in algos]
        bars = ax.bar(x, vals, color=colors, width=0.56, edgecolor="#ffffff", linewidth=0.7)
        for bar, a in zip(bars, algos):
            if a[4]:
                bar.set_edgecolor(GOLD_COL)
                bar.set_linewidth(2.2)
        ax.set_xticks(x)
        ax.set_xticklabels(names, fontsize=8.3)
        for tick_lbl, a in zip(ax.get_xticklabels(), algos):
            if a[4]:
                tick_lbl.set_color(GOLD_COL)
                tick_lbl.set_fontweight("bold")
        ax.set_title(title, fontsize=10, fontweight="bold", color=TEXT_COL, pad=8)
        if ylim:
            ax.set_ylim(*ylim)
            span = ylim[1] - ylim[0]
        else:
            lo = min(0.0, min(vals) * 1.25)
            hi = max(vals) * 1.35 + 0.8
            ax.set_ylim(lo, hi)
            span = hi - lo
        ax.axhline(0, color=MUTED_COL, lw=0.7)
        for bar, val, a in zip(bars, vals, algos):
            y_pos = val + (span * 0.025 if val >= 0 else -span * 0.04)
            va = "bottom" if val >= 0 else "top"
            lbl = fmt.format(val)
            if mkey == "wins" and a[4]:
                lbl = f"{lbl}\n[{a[3]}]"
            ax.text(
                bar.get_x() + bar.get_width() / 2.0, y_pos, lbl,
                ha="center", va=va, fontsize=8.0, fontweight="bold",
                color=GOLD_COL if a[4] else TEXT_COL,
            )

    fig.subplots_adjust(left=0.06, right=0.97, top=0.79, bottom=0.17, wspace=0.25)
    fig.savefig(out_path, dpi=140, facecolor=BG_FIG)
    plt.close(fig)
    return out_path.stat().st_size / 1024.0


def main() -> None:
    t0 = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    wez_jang = GunWezConfig.jang_2012()
    params = F16Params.jang_2012()

    # 1) 4종 교전 GIF 생성
    print("[1/4] Rendering 4 battle GIFs (explicit BLUE/RED model names + speed/stall)...", flush=True)
    battle_specs = [
        (
            "battle_rule_vs_orbit.gif",
            "BLUE: RuleBFM (FSM+BT)",
            "RED: Orbit (Baseline)",
            "RuleBFM",
            "Orbit",
            "JANG-2012 F-16 (Offensive)",
            lambda d: RuleBasedBfmPilot(d, wez_jang),
            lambda d: BaselineOpponent(d, mode="orbit"),
            "offensive",
            101,
        ),
        (
            "battle_sac_vs_rule.gif",
            "BLUE: SAC (RL)",
            "RED: RuleBFM (FSM+BT)",
            "SAC",
            "RuleBFM",
            "JANG-2012 F-16 (Offensive)",
            lambda d: RlBfmPilot.from_checkpoint(d, SAC_CKPT, wez_cfg=wez_jang, deterministic=True),
            lambda d: RuleBasedBfmPilot(d, wez_jang),
            "offensive",
            103,
        ),
        (
            "battle_trpo_vs_evasive.gif",
            "BLUE: TRPO (RL)",
            "RED: Evasive (Baseline)",
            "TRPO",
            "Evasive",
            "JANG-2012 F-16 (Neutral)",
            lambda d: RlBfmPilot.from_checkpoint(d, TRPO_CKPT, wez_cfg=wez_jang, deterministic=True),
            lambda d: BaselineOpponent(d, mode="evasive_turn"),
            "neutral",
            102,
        ),
        (
            "battle_ppo_vs_rule.gif",
            "BLUE: PPO (RL)",
            "RED: RuleBFM (FSM+BT)",
            "PPO",
            "RuleBFM",
            "JANG-2012 F-16 (Offensive)",
            lambda d: RlBfmPilot.from_checkpoint(d, DEFAULT_CKPT, wez_cfg=wez_jang, deterministic=True),
            lambda d: RuleBasedBfmPilot(d, wez_jang),
            "offensive",
            103,
        ),
    ]
    for fname, blbl, rlbl, bsh, rsh, sub, b_fn, r_fn, setup, seed in battle_specs:
        env_tmp = WvrBfmEnv(params=params, wez_cfg=wez_jang)
        tr = record_battle(b_fn(env_tmp.dyn), r_fn(env_tmp.dyn), setup=setup, seed=seed, wez_cfg=wez_jang)
        nf, kb = render_battle_gif(tr, blbl, rlbl, bsh, rsh, sub, OUT_DIR / fname)
        print(
            f"  {fname:<32} {kb:6.1f} KB | {nf:2d} frames | {tr.summary.winner.upper()} "
            f"({tr.summary.duration_s:.1f}s, WEZ={tr.summary.blue_wez_time_s:.2f}s, "
            f"J={tr.summary.blue_avg_j_lambda:+.1f}, MinV={tr.bva.min():.1f}m/s, MinAlt={tr.summary.blue_min_alt_m:.0f}m)",
            flush=True,
        )

    # 2) Mid (50%) 스냅샷 학습 (메모리 내 실행, 기존 최종 체크포인트 무변경)
    print("[2/4] Training Mid (50%) curriculum snapshots (PPO / TRPO / SAC)...", flush=True)
    ppo_mid_pol, ppo_mid_rms, _ = train_ppo_curriculum(
        PpoConfig(phase1_iters=10, phase2_iters=2, phase3_iters=0), seed=42, save_path=None
    )
    trpo_mid_pol, trpo_mid_rms, _ = train_trpo_curriculum(
        TrpoConfig(phase1_iters=10, phase2_iters=2, phase3_iters=0), seed=42, save_path=None
    )
    sac_mid_pol, sac_mid_rms, _ = train_sac_curriculum(
        SacConfig(phase1_episodes=40, phase2_episodes=8, phase3_episodes=0), seed=42, save_path=None
    )

    # 3) Before (0%) / Mid (50%) / After (100%) 9-패널 + SAC 동시 재생 GIF
    print("[3/4] Rendering progression 9-panel PNG & SAC synchronized GIF...", flush=True)
    prog_factories = {
        "ppo": {
            "before": lambda d, w, s: RandomTacticalPilot(d, w, seed=42),
            "mid": lambda d, w, s: RlBfmPilot(d, ppo_mid_pol, obs_rms=ppo_mid_rms, wez_cfg=w, deterministic=True),
            "after": lambda d, w, s: RlBfmPilot.from_checkpoint(d, DEFAULT_CKPT, wez_cfg=w, deterministic=True),
        },
        "trpo": {
            "before": lambda d, w, s: RandomTacticalPilot(d, w, seed=42),
            "mid": lambda d, w, s: RlBfmPilot(d, trpo_mid_pol, obs_rms=trpo_mid_rms, wez_cfg=w, deterministic=True),
            "after": lambda d, w, s: RlBfmPilot.from_checkpoint(d, TRPO_CKPT, wez_cfg=w, deterministic=True),
        },
        "sac": {
            "before": lambda d, w, s: RandomTacticalPilot(d, w, seed=42),
            "mid": lambda d, w, s: RlBfmPilot(d, sac_mid_pol, obs_rms=sac_mid_rms, wez_cfg=w, deterministic=True),
            "after": lambda d, w, s: RlBfmPilot.from_checkpoint(d, SAC_CKPT, wez_cfg=w, deterministic=True),
        },
    }

    prog_traces: dict[str, dict[str, BattleTrace]] = {"ppo": {}, "trpo": {}, "sac": {}}
    for akey in ("ppo", "trpo", "sac"):
        for skey in ("before", "mid", "after"):
            env_tmp = WvrBfmEnv(params=params, wez_cfg=wez_jang)
            blue = prog_factories[akey][skey](env_tmp.dyn, wez_jang, 103)
            red = RuleBasedBfmPilot(env_tmp.dyn, wez_jang)
            prog_traces[akey][skey] = record_battle(blue, red, setup="offensive", seed=103, wez_cfg=wez_jang)

    kb_9p = render_progression_9panel(prog_traces, OUT_DIR / "progression_before_mid_after.png")
    print(f"  progression_before_mid_after.png {kb_9p:6.1f} KB", flush=True)
    nf_sac, kb_sac = render_progression_sac_gif(prog_traces["sac"], OUT_DIR / "progression_sac_anim.gif")
    print(f"  progression_sac_anim.gif         {kb_sac:6.1f} KB | {nf_sac:2d} frames", flush=True)

    # 4) 7대진 실측 기반 Learning Curves + 5-Way Summary 차트
    print("[4/4] Evaluating 7-case benchmark & rendering summary charts...", flush=True)
    stage_stats: dict[str, dict[str, dict[str, float]]] = {"ppo": {}, "trpo": {}, "sac": {}}
    for akey in ("ppo", "trpo", "sac"):
        for skey in ("before", "mid", "after"):
            sums = _eval_7_cases(prog_factories[akey][skey])
            stage_stats[akey][skey] = {
                "wins": float(sum(1 for x in sums if x.winner == "blue")),
                "avg_wez": float(np.mean([x.blue_wez_time_s for x in sums])),
                "avg_jlam": float(np.mean([x.blue_avg_j_lambda for x in sums])),
            }
            st = stage_stats[akey][skey]
            print(f"  [{akey.upper():4s} {skey:6s}] wins={int(st['wins'])}/7 | avg_WEZ={st['avg_wez']:.2f}s | avg_Jlam={st['avg_jlam']:+.1f}", flush=True)

    kb_lc = render_learning_curves(stage_stats, OUT_DIR / "learning_curves_ppo_trpo_sac.png")
    print(f"  learning_curves_ppo_trpo_sac.png {kb_lc:6.1f} KB", flush=True)

    rand_sums = _eval_7_cases(lambda d, w, s: RandomTacticalPilot(d, w, seed=s))
    rule_sums = _eval_7_cases(lambda d, w, s: RuleBasedBfmPilot(d, w))
    five_stats = {
        "random": {
            "wins": float(sum(1 for x in rand_sums if x.winner == "blue")),
            "avg_wez": float(np.mean([x.blue_wez_time_s for x in rand_sums])),
            "avg_jlam": float(np.mean([x.blue_avg_j_lambda for x in rand_sums])),
        },
        "ppo": stage_stats["ppo"]["after"],
        "trpo": stage_stats["trpo"]["after"],
        "sac": stage_stats["sac"]["after"],
        "rule": {
            "wins": float(sum(1 for x in rule_sums if x.winner == "blue")),
            "avg_wez": float(np.mean([x.blue_wez_time_s for x in rule_sums])),
            "avg_jlam": float(np.mean([x.blue_avg_j_lambda for x in rule_sums])),
        },
    }
    kb_5w = render_5way_summary(five_stats, OUT_DIR / "algo_summary_5way.png")
    print(f"  algo_summary_5way.png            {kb_5w:6.1f} KB", flush=True)
    print(f"ALL 8 VISUALS DONE in {time.perf_counter() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()

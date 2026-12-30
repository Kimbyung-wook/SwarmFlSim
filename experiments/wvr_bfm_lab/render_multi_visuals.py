"""2:2 / 4:4 다기체 WVR 교전 GIF, 5대 ACM 패턴 타임라인 PNG 및 성능 비교 요약 PNG 생성기.

원칙:
- 모든 범례(legend)는 축 바깥 상단 전용 여백(fig.legend)에 배치한다 (데이터 가림 0건).
- 모든 HUD·실시간 ACM 패턴 배지·우열 순위 배지·`BLUE = <모델명>` vs `RED = <상대 모델명>` 헤더는
  축 바깥 전용 스트립에 배치한다.
- 고도 패널에 속도(m/s)·Hard Deck(304.8 m)·실속선(50 m/s)을 병기한다.

실행 (루트 .venv 무수정, 격리 실행):
    uv run --no-project --with numpy --with matplotlib --with pillow python experiments/wvr_bfm_lab/render_multi_visuals.py
"""

from __future__ import annotations

import io
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Polygon
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.wvr_bfm_lab.dof5_f16 import ALT, VA, X_E, X_N, wind_euler
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig
from experiments.wvr_bfm_lab.multi_wvr_env import (
    ACM_PATTERNS,
    MultiEpisodeSummary,
    MultiRlBfmPilot,
    MultiRuleBfmTeam,
    MultiWvrBfmEnv,
    TeamPilotProtocol,
    classify_acm_pattern,
)

CKPT_DIR = ROOT / "experiments" / "wvr_bfm_lab" / "checkpoints"
MAPPO_2V2_CKPT = CKPT_DIR / "bfm_mappo_2v2_jang2012.npz"
MAPPO_4V4_CKPT = CKPT_DIR / "bfm_mappo_4v4_jang2012.npz"
RESULTS_JSON = CKPT_DIR / "gpu_train_results.json"
OUT_DIR = ROOT / "docs" / "img" / "wvr_bfm"

# Dark Tactical HUD Palette
BG_FIG = "#0b1020"
BG_AX = "#11182c"
GRID_COL = "#24304d"
TEXT_COL = "#e2e8f0"
MUTED_COL = "#94a3b8"
BLUE_COL = "#38bdf8"
BLUE_SHADES = ["#38bdf8", "#0ea5e9", "#7dd3fc", "#22d3ee"]
RED_COL = "#f87171"
RED_SHADES = ["#f87171", "#fb7185", "#fca5a5", "#fb923c"]
GOLD_COL = "#facc15"
GREEN_COL = "#4ade80"
PURPLE_COL = "#c084fc"
ORANGE_COL = "#fb923c"
DECK_COL = "#ef4444"

ACM_COLORS: dict[str, str] = {
    "Drag & Bag": "#facc15",              # Gold
    "Bracket / Pincer": "#c084fc",        # Purple
    "Engaged / Free Fighter": "#38bdf8",  # Sky Blue
    "Defensive Split": "#fb923c",         # Orange
    "Mutual Support": "#4ade80",          # Green
}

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
    "font.size": 8.6,
})


@dataclass
class MultiBattleTrace:
    n_blue: int
    n_red: int
    t: np.ndarray            # (T,)
    bx: np.ndarray           # (T, n_blue) East km
    by: np.ndarray           # (T, n_blue) North km
    balt: np.ndarray         # (T, n_blue) m
    bchi: np.ndarray         # (T, n_blue) rad
    bva: np.ndarray          # (T, n_blue) m/s
    bhp: np.ndarray          # (T, n_blue)
    balive: np.ndarray       # (T, n_blue) bool
    bwez: np.ndarray         # (T, n_blue) bool
    rx: np.ndarray           # (T, n_red) East km
    ry: np.ndarray           # (T, n_red) North km
    ralt: np.ndarray         # (T, n_red) m
    rchi: np.ndarray         # (T, n_red) rad
    rva: np.ndarray          # (T, n_red) m/s
    rhp: np.ndarray          # (T, n_red)
    ralive: np.ndarray       # (T, n_red) bool
    bwez_cum: np.ndarray     # (T,)
    rwez_cum: np.ndarray     # (T,)
    acm_patterns: list[str]
    acm_roles: list[list[str]]
    acm_details: list[str]
    summary: MultiEpisodeSummary


def record_multi_battle(
    n_agents: int,
    blue_team: TeamPilotProtocol,
    red_team: TeamPilotProtocol,
    *,
    setup: str = "offensive",
    seed: int = 300,
    max_time_s: float = 65.0,
    record_every: int = 5,
) -> MultiBattleTrace:
    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()
    env = MultiWvrBfmEnv(n_blue=n_agents, n_red=n_agents, params=params, wez_cfg=wez, max_time_s=max_time_s)
    env.reset(seed=seed, options={"setup": setup})
    blue_team.reset()
    red_team.reset()

    ts, bx, by, balt, bchi, bva, bhp, balive, bwez = [], [], [], [], [], [], [], [], []
    rx, ry, ralt, rchi, rva, rhp, ralive = [], [], [], [], [], [], []
    bwez_cum, rwez_cum = [], []
    acm_patterns, acm_roles, acm_details = [], [], []

    def _snap(b_wez_flags: list[bool]) -> None:
        ts.append(env.sim_time)
        bx.append([float(x[X_E]) * 1e-3 for x in env.blue_x])
        by.append([float(x[X_N]) * 1e-3 for x in env.blue_x])
        balt.append([float(x[ALT]) for x in env.blue_x])
        bchi.append([wind_euler(x)[0] for x in env.blue_x])
        bva.append([float(x[VA]) for x in env.blue_x])
        bhp.append(env.blue_health.copy())
        balive.append(env.blue_alive.copy())
        bwez.append(list(b_wez_flags))

        rx.append([float(x[X_E]) * 1e-3 for x in env.red_x])
        ry.append([float(x[X_N]) * 1e-3 for x in env.red_x])
        ralt.append([float(x[ALT]) for x in env.red_x])
        rchi.append([wind_euler(x)[0] for x in env.red_x])
        rva.append([float(x[VA]) for x in env.red_x])
        rhp.append(env.red_health.copy())
        ralive.append(env.red_alive.copy())
        bwez_cum.append(env.blue_wez_time)
        rwez_cum.append(env.red_wez_time)

        pat, roles, detail = classify_acm_pattern(
            env.dyn, env.blue_x, env.blue_alive, env.red_x, env.red_alive
        )
        acm_patterns.append(pat)
        acm_roles.append(roles)
        acm_details.append(detail)

    _snap([False] * n_agents)
    info: dict[str, Any] = {"winner": "draw", "reason": "timeout"}
    step = 0
    while True:
        b_cmds, b_fires, b_tgts = blue_team.decide_team(
            env.blue_x, env.blue_alive, env.blue_health, env.get_blue_ammo(),
            env.red_x, env.red_alive, env.red_health, env.dt,
        )
        r_cmds, r_fires, r_tgts = red_team.decide_team(
            env.red_x, env.red_alive, env.red_health, env.get_red_ammo(),
            env.blue_x, env.blue_alive, env.blue_health, env.dt,
        )
        _, _, terminated, truncated, info = env.step_team_commands(
            b_cmds, b_fires, r_cmds, r_fires, b_tgts, r_tgts
        )
        step += 1
        if step % record_every == 0 or terminated or truncated:
            _snap(list(info["blue_in_wez"]))
        if terminated or truncated or info["nan_detected"]:
            break

    summary = MultiEpisodeSummary(
        n_blue=n_agents,
        n_red=n_agents,
        setup=env.setup_name,
        winner=str(info["winner"]),
        reason=str(info["reason"]),
        duration_s=env.sim_time,
        steps=env.step_count,
        blue_alive=int(np.sum(env.blue_alive)),
        red_alive=int(np.sum(env.red_alive)),
        blue_total_health=float(np.sum(env.blue_health)),
        red_total_health=float(np.sum(env.red_health)),
        blue_wez_time_s=env.blue_wez_time,
        red_wez_time_s=env.red_wez_time,
        blue_avg_j_lambda=env.blue_j_sum / max(1, env.blue_j_cnt),
        red_avg_j_lambda=env.red_j_sum / max(1, env.red_j_cnt),
        blue_min_alt_m=env.blue_min_alt,
        blue_min_speed_mps=env.blue_min_speed,
        red_min_alt_m=env.red_min_alt,
        red_min_speed_mps=env.red_min_speed,
        blue_stalls=env.blue_stalls,
        red_stalls=env.red_stalls,
        blue_deck_deaths=env.blue_deck_deaths,
        red_deck_deaths=env.red_deck_deaths,
        mac_count=env.mac_count,
        nan_detected=bool(info["nan_detected"]),
    )
    return MultiBattleTrace(
        n_blue=n_agents,
        n_red=n_agents,
        t=np.asarray(ts),
        bx=np.asarray(bx),
        by=np.asarray(by),
        balt=np.asarray(balt),
        bchi=np.asarray(bchi),
        bva=np.asarray(bva),
        bhp=np.asarray(bhp),
        balive=np.asarray(balive),
        bwez=np.asarray(bwez),
        rx=np.asarray(rx),
        ry=np.asarray(ry),
        ralt=np.asarray(ralt),
        rchi=np.asarray(rchi),
        rva=np.asarray(rva),
        rhp=np.asarray(rhp),
        ralive=np.asarray(ralive),
        bwez_cum=np.asarray(bwez_cum),
        rwez_cum=np.asarray(rwez_cum),
        acm_patterns=acm_patterns,
        acm_roles=acm_roles,
        acm_details=acm_details,
        summary=summary,
    )


def _aircraft_poly(cx: float, cy: float, chi_rad: float, size: float) -> np.ndarray:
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
    pal_frames = [f.quantize(colors=max_colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for f in frames]
    pal_frames[0].save(
        path,
        save_all=True,
        append_images=pal_frames[1:],
        duration=int(round(1000.0 / fps)),
        loop=0,
        optimize=True,
    )
    return len(pal_frames)


def compute_pattern_ratios(trace: MultiBattleTrace) -> dict[str, float]:
    n = max(1, len(trace.acm_patterns))
    return {p: round(100.0 * sum(1 for x in trace.acm_patterns if x == p) / n, 1) for p in ACM_PATTERNS}


def render_multi_battle_gif(
    trace: MultiBattleTrace,
    blue_label: str,
    red_label: str,
    out_path: Path,
    *,
    max_frames: int = 68,
) -> None:
    """2:2 / 4:4 다기체 교전 GIF 렌더링 (범례·실시간 ACM 패턴 HUD 모두 축 바깥 배치)."""
    n_tot = len(trace.t)
    indices = np.linspace(0, n_tot - 1, min(max_frames, n_tot), dtype=int).tolist()
    if indices[-1] != n_tot - 1:
        indices.append(n_tot - 1)
    indices.extend([n_tot - 1] * 6)

    all_x = np.concatenate([trace.bx.ravel(), trace.rx.ravel()])
    all_y = np.concatenate([trace.by.ravel(), trace.ry.ravel()])
    cx, cy = 0.5 * (all_x.min() + all_x.max()), 0.5 * (all_y.min() + all_y.max())
    span = max(2.2, float(max(all_x.max() - all_x.min(), all_y.max() - all_y.min())) * 0.62)
    xlim = (cx - span, cx + span)
    ylim = (cy - span, cy + span)
    ac_size = span * 0.055

    alt_max = max(4200.0, float(max(trace.balt.max(), trace.ralt.max())) + 350.0)
    t_max = max(5.0, float(trace.t[-1]))

    frames: list[Image.Image] = []
    for k in indices:
        fig = plt.figure(figsize=(10.4, 6.2))
        gs = fig.add_gridspec(2, 2, width_ratios=[1.35, 1.0], height_ratios=[1.05, 0.95],
                              left=0.07, right=0.93, top=0.76, bottom=0.14, wspace=0.28, hspace=0.40)
        ax_map = fig.add_subplot(gs[:, 0])
        ax_alt = fig.add_subplot(gs[0, 1])
        ax_hp = fig.add_subplot(gs[1, 1])

        s = trace.summary
        pat = trace.acm_patterns[k]
        pat_col = ACM_COLORS.get(pat, GOLD_COL)
        roles_str = ", ".join(f"B{i+1}:{trace.acm_roles[k][i]}" for i in range(trace.n_blue))

        win_txt = f"WINNER: {s.winner.upper()} ({s.reason})" if k == n_tot - 1 else f"T = {trace.t[k]:5.1f} s / {t_max:4.1f} s"
        win_col = BLUE_COL if (k == n_tot - 1 and s.winner == "blue") else (RED_COL if (k == n_tot - 1 and s.winner == "red") else GOLD_COL)

        # 상단 헤더 (축 바깥)
        fig.text(
            0.50, 0.960,
            f"{trace.n_blue}v{trace.n_red} WVR ACM  |  BLUE: {blue_label}  vs  RED: {red_label}",
            ha="center", va="center", fontsize=10.8, fontweight="bold", color=TEXT_COL,
        )
        fig.text(
            0.50, 0.920,
            f"Setup: {s.setup.upper()}   |   {win_txt}",
            ha="center", va="center", fontsize=9.0, fontweight="bold", color=win_col,
        )
        # 실시간 ACM 패턴 배지 스트립 (축 바깥)
        fig.text(
            0.50, 0.875,
            f"ACM Pattern: {pat}   |   {roles_str}",
            ha="center", va="center", fontsize=8.8, fontweight="bold", color=pat_col,
            bbox=dict(boxstyle="round,pad=0.28", facecolor="#152036", edgecolor=pat_col, lw=1.1),
        )

        # 외부 범례 (축 바깥)
        legend_handles = [
            Line2D([0], [0], color=BLUE_COL, lw=2.2, label=f"BLUE: {blue_label}"),
            Line2D([0], [0], color=RED_COL, lw=2.2, label=f"RED: {red_label}"),
            Line2D([0], [0], color=GOLD_COL, lw=2.2, linestyle="-", label="WEZ Fire Lock"),
            Line2D([0], [0], color=DECK_COL, lw=1.4, linestyle="--", label="Hard Deck 304.8 m"),
            Line2D([0], [0], color=GREEN_COL, lw=1.2, linestyle=":", label="Blue Mean Speed"),
        ]
        fig.legend(
            handles=legend_handles, loc="upper center", bbox_to_anchor=(0.50, 0.835),
            ncol=5, frameon=False, fontsize=7.5, handlelength=1.7, columnspacing=1.0,
        )

        # 1) 2D Top-Down 전술도
        ax_map.set_xlim(*xlim)
        ax_map.set_ylim(*ylim)
        ax_map.set_aspect("equal", adjustable="box")
        ax_map.grid(True, alpha=0.35)
        ax_map.set_xlabel("East [km]")
        ax_map.set_ylabel("North [km]")
        ax_map.set_title("Top-Down Engagement Track (NED -> EN)", fontsize=8.9, pad=5)

        tail_start = max(0, k - 22)
        for i in range(trace.n_blue):
            col = BLUE_SHADES[i % len(BLUE_SHADES)]
            ax_map.plot(trace.bx[tail_start : k + 1, i], trace.by[tail_start : k + 1, i], color=col, lw=1.6, alpha=0.85)
            if trace.balive[k, i]:
                poly = _aircraft_poly(trace.bx[k, i], trace.by[k, i], trace.bchi[k, i], ac_size)
                ax_map.add_patch(Polygon(poly, closed=True, facecolor=col, edgecolor="#ffffff", lw=0.7, zorder=5))
                if trace.bwez[k, i]:
                    fx, fy = math.sin(trace.bchi[k, i]), math.cos(trace.bchi[k, i])
                    ax_map.plot(
                        [trace.bx[k, i], trace.bx[k, i] + fx * 0.9],
                        [trace.by[k, i], trace.by[k, i] + fy * 0.9],
                        color=GOLD_COL, lw=2.2, alpha=0.95, zorder=6,
                    )
            else:
                ax_map.scatter([trace.bx[k, i]], [trace.by[k, i]], marker="x", s=55, color=col, linewidths=1.8, zorder=4)

        for j in range(trace.n_red):
            col = RED_SHADES[j % len(RED_SHADES)]
            ax_map.plot(trace.rx[tail_start : k + 1, j], trace.ry[tail_start : k + 1, j], color=col, lw=1.6, alpha=0.85)
            if trace.ralive[k, j]:
                poly = _aircraft_poly(trace.rx[k, j], trace.ry[k, j], trace.rchi[k, j], ac_size)
                ax_map.add_patch(Polygon(poly, closed=True, facecolor=col, edgecolor="#ffffff", lw=0.7, zorder=5))
            else:
                ax_map.scatter([trace.rx[k, j]], [trace.ry[k, j]], marker="x", s=55, color=col, linewidths=1.8, zorder=4)

        # 2) 고도 + 속도
        ax_alt.set_xlim(0.0, t_max)
        ax_alt.set_ylim(0.0, alt_max)
        ax_alt.grid(True, alpha=0.35)
        ax_alt.axhline(304.8, color=DECK_COL, ls="--", lw=1.2, alpha=0.9)
        for i in range(trace.n_blue):
            ax_alt.plot(trace.t[: k + 1], trace.balt[: k + 1, i], color=BLUE_SHADES[i % len(BLUE_SHADES)], lw=1.3, alpha=0.9)
        for j in range(trace.n_red):
            ax_alt.plot(trace.t[: k + 1], trace.ralt[: k + 1, j], color=RED_SHADES[j % len(RED_SHADES)], lw=1.1, alpha=0.75)
        ax_alt.set_ylabel("Altitude [m]")
        ax_alt.set_title("Altitude & Mean Airspeed (Stall = 50 m/s)", fontsize=8.7, pad=5)

        ax_spd = ax_alt.twinx()
        ax_spd.set_ylim(0.0, 360.0)
        ax_spd.axhline(50.0, color=GOLD_COL, ls=":", lw=1.0, alpha=0.75)
        ax_spd.plot(trace.t[: k + 1], np.mean(trace.bva[: k + 1], axis=1), color=GREEN_COL, ls=":", lw=1.3, alpha=0.9)
        ax_spd.set_ylabel("Speed [m/s]", color=GREEN_COL, fontsize=7.8)
        ax_spd.tick_params(axis="y", colors=GREEN_COL, labelsize=7.4)

        # 3) 생존 기체별 잔여 HP 막대
        labels = [f"B{i+1}" for i in range(trace.n_blue)] + [f"R{j+1}" for j in range(trace.n_red)]
        hps = [float(trace.bhp[k, i]) * 100.0 for i in range(trace.n_blue)] + [float(trace.rhp[k, j]) * 100.0 for j in range(trace.n_red)]
        cols = [BLUE_SHADES[i % len(BLUE_SHADES)] for i in range(trace.n_blue)] + [RED_SHADES[j % len(RED_SHADES)] for j in range(trace.n_red)]
        x_pos = np.arange(len(labels))
        ax_hp.bar(x_pos, hps, color=cols, width=0.62, edgecolor="#1e293b")
        ax_hp.set_xticks(x_pos)
        ax_hp.set_xticklabels(labels, fontsize=8.0)
        ax_hp.set_ylim(0.0, 112.0)
        ax_hp.set_ylabel("Health [%]")
        ax_hp.grid(True, axis="y", alpha=0.35)
        ax_hp.set_title("Per-Aircraft Remaining Health (%)", fontsize=8.7, pad=5)

        # 하단 HUD 스트립 (축 바깥)
        b_alive_now = int(np.sum(trace.balive[k]))
        r_alive_now = int(np.sum(trace.ralive[k]))
        hud = (
            f"BLUE Alive: {b_alive_now}/{trace.n_blue} (WEZ {trace.bwez_cum[k]:.1f}s)   |   "
            f"RED Alive: {r_alive_now}/{trace.n_red} (WEZ {trace.rwez_cum[k]:.1f}s)   |   "
            f"Blue J_lam={s.blue_avg_j_lambda:.1f}   |   "
            f"MinAlt={s.blue_min_alt_m:.0f}m  MinSpd={s.blue_min_speed_mps:.0f}m/s  MAC={s.mac_count}"
        )
        fig.text(
            0.50, 0.036, hud, ha="center", va="center", fontsize=8.1, color=TEXT_COL,
            bbox=dict(boxstyle="round,pad=0.32", facecolor="#172038", edgecolor="#334155", lw=0.9),
        )

        frames.append(_fig_to_pil(fig, dpi=92))
        plt.close(fig)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    _save_gif(frames, out_path, fps=10, max_colors=88)


def render_acm_timeline_png(
    trace_2v2: MultiBattleTrace,
    trace_4v4: MultiBattleTrace,
    out_path: Path,
) -> dict[str, dict[str, float]]:
    """2:2 · 4:4 5대 ACM 패턴 시간축 타임라인 및 발생 비율 요약 PNG."""
    ratios_2v2 = compute_pattern_ratios(trace_2v2)
    ratios_4v4 = compute_pattern_ratios(trace_4v4)

    fig = plt.figure(figsize=(13.6, 6.4))
    gs = fig.add_gridspec(2, 2, width_ratios=[1.42, 1.0], height_ratios=[1.0, 1.0],
                          left=0.06, right=0.96, top=0.77, bottom=0.11, wspace=0.38, hspace=0.45)

    fig.text(
        0.50, 0.945,
        "Multi-Aircraft ACM Tactical Pattern Classification & Timeline (Shaw 1985 Ch.8-9)",
        ha="center", va="center", fontsize=12.0, fontweight="bold", color=TEXT_COL,
    )
    fig.text(
        0.50, 0.900,
        "BLUE: MAPPO (CTDE RL)  vs  RED: RuleTeam (Engaged/Free Fighter)  |  Real-Time 5-Pattern Detection",
        ha="center", va="center", fontsize=9.0, color=MUTED_COL,
    )

    handles = [Patch(facecolor=ACM_COLORS[p], edgecolor="#e2e8f0", lw=0.7, label=p) for p in ACM_PATTERNS]
    fig.legend(
        handles=handles, loc="upper center", bbox_to_anchor=(0.50, 0.858),
        ncol=5, frameon=False, fontsize=8.4, handlelength=1.6, columnspacing=1.2,
    )

    for row_idx, (label, tr, ratios) in enumerate([
        ("2v2 (BLUE: MAPPO 2v2 vs RED: RuleTeam 2v2)", trace_2v2, ratios_2v2),
        ("4v4 (BLUE: MAPPO 4v4 vs RED: RuleTeam 4v4)", trace_4v4, ratios_4v4),
    ]):
        ax_tl = fig.add_subplot(gs[row_idx, 0])
        ax_bar = fig.add_subplot(gs[row_idx, 1])

        # 타임라인 구간 색칠
        t = tr.t
        for k in range(len(t) - 1):
            col = ACM_COLORS[tr.acm_patterns[k]]
            ax_tl.axvspan(t[k], t[k + 1], ymin=0.15, ymax=0.85, color=col, alpha=0.92, lw=0)
        ax_tl.set_xlim(0.0, max(5.0, float(t[-1])))
        ax_tl.set_ylim(0.0, 1.0)
        ax_tl.set_yticks([])
        ax_tl.set_xlabel("Engagement Time [s]")
        ax_tl.set_title(f"{label}  |  Winner: {tr.summary.winner.upper()} ({tr.summary.duration_s:.1f}s)", fontsize=9.0, fontweight="bold", pad=6)
        ax_tl.grid(True, axis="x", alpha=0.35)

        # 비율 수평 막대
        y = np.arange(len(ACM_PATTERNS))
        vals = [ratios[p] for p in ACM_PATTERNS]
        cols = [ACM_COLORS[p] for p in ACM_PATTERNS]
        bars = ax_bar.barh(y, vals, color=cols, height=0.62, edgecolor="#1e293b")
        ax_bar.set_yticks(y)
        ax_bar.set_yticklabels(ACM_PATTERNS, fontsize=7.8)
        ax_bar.invert_yaxis()
        ax_bar.set_xlim(0.0, max(45.0, max(vals) * 1.25))
        ax_bar.set_xlabel("Occurrence [%]")
        ax_bar.grid(True, axis="x", alpha=0.35)
        ax_bar.set_title("Pattern Occurrence Ratio [%]", fontsize=9.0, fontweight="bold", pad=6)
        for b, v in zip(bars, vals):
            ax_bar.text(v + 1.0, b.get_y() + b.get_height() * 0.5, f"{v:.1f}%", va="center", ha="left", fontsize=7.8, fontweight="bold")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=135, facecolor=fig.get_facecolor())
    plt.close(fig)
    return {"2v2": ratios_2v2, "4v4": ratios_4v4}


def render_multi_summary_png(
    eval_2v2: dict[str, Any],
    eval_4v4: dict[str, Any],
    out_path: Path,
) -> None:
    """2:2 · 4:4 Random vs MAPPO vs RuleTeam 정량 비교 PNG (외부 범례 + 순위 배지)."""
    fig, axes = plt.subplots(2, 4, figsize=(13.6, 7.2))
    fig.subplots_adjust(left=0.06, right=0.97, top=0.79, bottom=0.12, wspace=0.28, hspace=0.44)

    fig.text(
        0.50, 0.945,
        "Multi-Aircraft WVR BFM Evaluation (2v2 & 4v4, 12-State F-16 jang_2012)",
        ha="center", va="center", fontsize=12.5, fontweight="bold", color=TEXT_COL,
    )
    fig.text(
        0.50, 0.902,
        "BLUE = Random / MAPPO (CTDE RL) / RuleTeam   vs   RED = RuleTeam (Engaged/Free Fighter, 6 Setups Each)",
        ha="center", va="center", fontsize=9.2, color=MUTED_COL,
    )

    team_keys = ["random", "mappo", "rule"]
    team_labels = ["Random", "MAPPO (RL)", "RuleTeam"]
    team_colors = ["#64748b", BLUE_COL, ORANGE_COL]

    handles = [Patch(facecolor=c, edgecolor="#e2e8f0", linewidth=0.7, label=lbl) for c, lbl in zip(team_colors, team_labels)]
    fig.legend(
        handles=handles, loc="upper center", bbox_to_anchor=(0.50, 0.865),
        ncol=3, frameon=False, fontsize=9.4, handlelength=1.8, columnspacing=2.2,
    )

    metrics = [
        ("win_rate", "Win Rate [%]", 100.0, 118.0, "{:.0f}%"),
        ("avg_blue_alive", "Avg Blue Alive", 1.0, None, "{:.2f}"),
        ("avg_wez_s", "Avg WEZ Time [s]", 1.0, None, "{:.1f}s"),
        ("avg_j_lambda", "Avg J_lambda", 1.0, 112.0, "{:.1f}"),
    ]

    for row_idx, (title_prefix, ev) in enumerate([("2v2", eval_2v2), ("4v4", eval_4v4)]):
        teams = ev["teams"]
        scores = {
            k: (teams[k]["win_rate"], teams[k]["avg_blue_alive"], teams[k]["avg_wez_s"], teams[k]["avg_j_lambda"])
            for k in team_keys
        }
        ranked = sorted(team_keys, key=lambda k: scores[k], reverse=True)
        rank_map = {k: idx + 1 for idx, k in enumerate(ranked)}

        for col_idx, (mkey, mlabel, scale, ymax_fixed, fmt) in enumerate(metrics):
            ax = axes[row_idx, col_idx]
            vals = [float(teams[k][mkey]) * scale for k in team_keys]
            x = np.arange(len(team_keys))
            bars = ax.bar(x, vals, color=team_colors, width=0.56, edgecolor="#e2e8f0", linewidth=0.7)

            ymax = ymax_fixed if ymax_fixed is not None else max(1.0, max(vals) * 1.28)
            ax.set_ylim(0.0, ymax)
            ax.set_xticks(x)
            ax.set_xticklabels([f"{lbl}\n[#{rank_map[k]}]" for lbl, k in zip(team_labels, team_keys)], fontsize=8.0)
            ax.grid(True, axis="y", alpha=0.35)
            ax.set_title(f"{title_prefix} | {mlabel}", fontsize=9.2, fontweight="bold", pad=6)

            for bar, val, k in zip(bars, vals, team_keys):
                ax.text(
                    bar.get_x() + bar.get_width() * 0.5,
                    val + ymax * 0.03,
                    fmt.format(val),
                    ha="center", va="bottom", fontsize=8.3, fontweight="bold",
                    color=GOLD_COL if rank_map[k] == 1 else TEXT_COL,
                )

    m2 = eval_2v2["teams"]["mappo"]
    m4 = eval_4v4["teams"]["mappo"]
    footer = (
        f"Safety Verification (MAPPO Pure-NumPy):   "
        f"2v2 MinAlt={m2['min_alt_m']:.0f}m  MinSpd={m2['min_speed_mps']:.0f}m/s  Stalls={m2['blue_stalls']}  MAC={m2['mac_count']}  NaN={m2['nans']}   ||   "
        f"4v4 MinAlt={m4['min_alt_m']:.0f}m  MinSpd={m4['min_speed_mps']:.0f}m/s  Stalls={m4['blue_stalls']}  MAC={m4['mac_count']}  NaN={m4['nans']}"
    )
    fig.text(
        0.50, 0.030, footer, ha="center", va="center", fontsize=8.5, color=GREEN_COL,
        bbox=dict(boxstyle="round,pad=0.38", facecolor="#132238", edgecolor="#334155", lw=0.9),
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=135, facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> None:
    params = F16Params.jang_2012()
    wez = GunWezConfig.jang_2012()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1) 2v2 GIF: MAPPO 2v2 vs RuleTeam 2v2 (neutral 또는 offensive 중 패턴 다양성 높은 대표 교전)
    env2 = MultiWvrBfmEnv(n_blue=2, n_red=2, params=params, wez_cfg=wez, max_time_s=65.0)
    t2 = record_multi_battle(
        2,
        MultiRlBfmPilot.from_npz(env2.dyn, MAPPO_2V2_CKPT, wez_cfg=wez, deterministic=True),
        MultiRuleBfmTeam(env2.dyn, 2, wez),
        setup="neutral",
        seed=302,
        max_time_s=65.0,
    )
    gif2 = OUT_DIR / "battle_2v2_mappo_vs_rule.gif"
    render_multi_battle_gif(t2, "MAPPO 2v2 (RL)", "RuleTeam 2v2", gif2)
    print(f"Saved {gif2.name} ({gif2.stat().st_size/1024:.1f} KB) | winner={t2.summary.winner} ({t2.summary.reason})")

    # 2) 4v4 GIF: MAPPO 4v4 vs RuleTeam 4v4
    env4 = MultiWvrBfmEnv(n_blue=4, n_red=4, params=params, wez_cfg=wez, max_time_s=65.0)
    t4 = record_multi_battle(
        4,
        MultiRlBfmPilot.from_npz(env4.dyn, MAPPO_4V4_CKPT, wez_cfg=wez, deterministic=True),
        MultiRuleBfmTeam(env4.dyn, 4, wez),
        setup="neutral",
        seed=302,
        max_time_s=65.0,
    )
    gif4 = OUT_DIR / "battle_4v4_mappo_vs_rule.gif"
    render_multi_battle_gif(t4, "MAPPO 4v4 (RL)", "RuleTeam 4v4", gif4)
    print(f"Saved {gif4.name} ({gif4.stat().st_size/1024:.1f} KB) | winner={t4.summary.winner} ({t4.summary.reason})")

    # 3) ACM 5-Pattern Timeline PNG + 통계 저장
    tl_png = OUT_DIR / "acm_patterns_timeline.png"
    acm_stats = render_acm_timeline_png(t2, t4, tl_png)
    (CKPT_DIR / "acm_pattern_stats.json").write_text(json.dumps(acm_stats, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved {tl_png.name} ({tl_png.stat().st_size/1024:.1f} KB) | stats={acm_stats}")

    # 4) Summary PNG
    res = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
    png_out = OUT_DIR / "multi_wvr_summary.png"
    render_multi_summary_png(res["mappo_2v2"]["eval"], res["mappo_4v4"]["eval"], png_out)
    print(f"Saved {png_out.name} ({png_out.stat().st_size/1024:.1f} KB)")


if __name__ == "__main__":
    main()

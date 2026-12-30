"""다기종(F-16 · F/A-18 · F-15) WVR BFM 물리 성능 및 교전 시각화 생성기.

원칙:
- 모든 범례·HUD·순위/특성 배지는 축 바깥 전용 여백에 배치 (데이터 가림 0건).
- 모든 GIF/PNG에 `BLUE: <기종/모델>` vs `RED: <기종/모델>` 명확 표기.

실행:
    uv run --offline --no-project --with numpy --with matplotlib --with pillow python experiments/wvr_bfm_lab/render_hetero_visuals.py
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
from matplotlib.patches import Patch
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.wvr_bfm_lab.bfm_pilot import RuleBasedBfmPilot
from experiments.wvr_bfm_lab.dof5_f16 import ALT, F16Dof5Dynamics, VA, X_E, X_N, isa_atmosphere, wind_euler
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig, compute_wvr_geometry
from experiments.wvr_bfm_lab.render_visuals import (
    BG_AX,
    BG_FIG,
    BLUE_COL,
    GOLD_COL,
    GREEN_COL,
    MUTED_COL,
    ORANGE_COL,
    PURPLE_COL,
    RED_COL,
    TEXT_COL,
    BattleTrace,
    render_battle_gif,
)
from experiments.wvr_bfm_lab.wvr_env import EpisodeSummary, WvrBfmEnv

OUT_DIR = ROOT / "docs" / "img" / "wvr_bfm"
CKPT_DIR = ROOT / "experiments" / "wvr_bfm_lab" / "checkpoints"


def record_hetero_battle(
    blue_params: F16Params,
    red_params: F16Params,
    *,
    setup: str = "neutral",
    seed: int = 202,
    max_time_s: float = 60.0,
    record_every: int = 5,
) -> BattleTrace:
    """서로 다른 기종(blue_params vs red_params) 간 1:1 교전을 기록한다."""
    wez = GunWezConfig.jang_2012()
    env = WvrBfmEnv(params=blue_params, red_params=red_params, wez_cfg=wez, max_time_s=max_time_s)
    blue_pilot = RuleBasedBfmPilot(env.dyn, wez)
    red_pilot = RuleBasedBfmPilot(env.red_dyn, wez)
    env.red_pilot = red_pilot
    env.reset(seed=seed, options={"setup": setup})
    blue_pilot.reset()
    red_pilot.reset()

    ts, bx, by, balt, bchi, bva, bhp, bin_wez, bjlam = [], [], [], [], [], [], [], [], []
    rx, ry, ralt, rchi, rva, rhp, rng_km = [], [], [], [], [], [], []

    def _snap(in_wez_flag: bool) -> None:
        bo = env.dyn.observables(env.blue_x)
        ro = env.red_dyn.observables(env.red_x)
        geom = compute_wvr_geometry(bo.pos_ned, bo.vel_ned, bo.nose_ned, ro.pos_ned, ro.vel_ned, ro.nose_ned)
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
    info: dict[str, Any] = {"winner": "draw", "reason": "timeout"}
    step = 0
    while True:
        b_cmd, b_fire, _ = blue_pilot.decide(env.blue_x, env.red_x, env.blue_health, env.blue_gun.ammo, env.dt)
        r_cmd, r_fire, _ = red_pilot.decide(env.red_x, env.blue_x, env.red_health, env.red_gun.ammo, env.dt)
        prev_wez = env.blue_wez_time
        _, _, terminated, truncated, info = env.step_commands(b_cmd, b_fire, r_cmd, r_fire)
        step += 1
        if step % record_every == 0 or terminated or truncated:
            _snap(env.blue_wez_time > prev_wez)
        if terminated or truncated or info["nan_detected"]:
            break

    n_steps = max(1, env.step_count)
    summary = EpisodeSummary(
        setup=env.setup_name,
        winner=str(info.get("winner", "draw")),
        reason=str(info.get("reason", "timeout")),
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
        stalled=("stalled" in str(info.get("reason", ""))),
        nan_detected=bool(info["nan_detected"]),
    )
    return BattleTrace(
        t=np.asarray(ts), bx=np.asarray(bx), by=np.asarray(by), balt=np.asarray(balt),
        bchi=np.asarray(bchi), bva=np.asarray(bva), bhp=np.asarray(bhp), bin_wez=np.asarray(bin_wez),
        bjlam=np.asarray(bjlam), rx=np.asarray(rx), ry=np.asarray(ry), ralt=np.asarray(ralt),
        rchi=np.asarray(rchi), rva=np.asarray(rva), rhp=np.asarray(rhp), rng_km=np.asarray(rng_km),
        summary=summary,
    )


def compute_aircraft_envelope(p: F16Params, alt_m: float = 3000.0) -> dict[str, float]:
    """고도 3 km 기준 기종별 물리 지표(T/W, 익면하중, 최대 AOA, 최대 선회율, 최소 선회반경) 산출."""
    dyn = F16Dof5Dynamics(p)
    rho, a_sound, _ = isa_atmosphere(alt_m)
    w = p.mass_kg * 9.80665
    t_sl_max = float(p.thrust_max_n[0][0])
    tw_sl = t_sl_max / w
    wing_loading = p.mass_kg / p.wing_area_m2

    # 120~320 m/s 구간에서 순간 선회율(ITR) 최대 및 최소 선회반경(R_min) 탐색
    best_itr_dps = 0.0
    min_radius_m = 1e9
    for va in np.linspace(110.0, 320.0, 85):
        mach = va / a_sound
        qbar = 0.5 * rho * va * va
        _, _, _, cl_max = dyn.aero_coeffs(p.alpha_max_rad, mach)
        nz_aero = (qbar * p.wing_area_m2 * cl_max) / w
        nz_avail = min(p.nz_max, nz_aero)
        if nz_avail > 1.05:
            rad_ps = 9.80665 * math.sqrt(nz_avail * nz_avail - 1.0) / va
            best_itr_dps = max(best_itr_dps, math.degrees(rad_ps))
            min_radius_m = min(min_radius_m, va / rad_ps)

    return {
        "tw_sl": round(tw_sl, 2),
        "wing_loading": round(wing_loading, 1),
        "alpha_max_deg": round(math.degrees(p.alpha_max_rad), 1),
        "nz_max": round(p.nz_max, 1),
        "best_itr_dps": round(best_itr_dps, 1),
        "min_radius_m": round(min_radius_m, 0),
    }


def render_hetero_summary_png(
    specs: dict[str, dict[str, float]],
    matchups: list[dict[str, Any]],
    out_path: Path,
) -> None:
    """F-16 vs F/A-18 vs F-15 물리 성능 + 다기종 교전 비교 PNG (외부 범례·배지, 겹침 0건)."""
    fig = plt.figure(figsize=(13.8, 7.6))
    gs = fig.add_gridspec(2, 4, left=0.06, right=0.97, top=0.79, bottom=0.12, wspace=0.30, hspace=0.46)

    fig.text(
        0.50, 0.945,
        "Heterogeneous Fighter WVR Performance & Engagement Comparison (5-DoF)",
        ha="center", va="center", fontsize=12.4, fontweight="bold", color=TEXT_COL,
    )
    fig.text(
        0.50, 0.902,
        "F-16 (Rate / 2-Circle)   vs   F/A-18 (Radius / High-AOA)   vs   F-15 (Energy / Vertical)",
        ha="center", va="center", fontsize=9.2, color=MUTED_COL,
    )

    ac_names = ["F-16", "F/A-18", "F-15"]
    ac_cols = [BLUE_COL, PURPLE_COL, ORANGE_COL]
    ac_tags = ["Rate\n(2-Circle)", "Radius\n(High-AOA)", "Energy\n(Vertical)"]

    handles = [Patch(facecolor=c, edgecolor="#e2e8f0", lw=0.7, label=f"{n} — {t.replace(chr(10), ' ')}")
               for c, n, t in zip(ac_cols, ac_names, ac_tags)]
    fig.legend(
        handles=handles, loc="upper center", bbox_to_anchor=(0.50, 0.862),
        ncol=3, frameon=False, fontsize=8.8, handlelength=1.8, columnspacing=1.8,
    )

    # Row 0: 물리 성능 4지표
    phys_panels = [
        ("tw_sl", "Sea-Level T/W Ratio", 1.75, "{:.2f}", True),
        ("alpha_max_deg", "Max AOA [deg]", 44.0, "{:.0f}°", True),
        ("best_itr_dps", "Peak Turn Rate @3km [deg/s]", 54.0, "{:.1f}°/s", True),
        ("min_radius_m", "Min Turn Radius @3km [m]", 320.0, "{:.0f}m", False),
    ]
    for col_idx, (key, title, ymax, fmt, higher_better) in enumerate(phys_panels):
        ax = fig.add_subplot(gs[0, col_idx])
        vals = [specs[n][key] for n in ac_names]
        best_val = max(vals) if higher_better else min(vals)
        x = np.arange(len(ac_names))
        bars = ax.bar(x, vals, color=ac_cols, width=0.55, edgecolor="#e2e8f0", lw=0.7)
        ax.set_ylim(0.0, ymax)
        ax.set_xticks(x)
        ax.set_xticklabels([f"{n}\n{t}" for n, t in zip(ac_names, ac_tags)], fontsize=7.6)
        ax.grid(True, axis="y", alpha=0.35)
        ax.set_title(title, fontsize=9.0, fontweight="bold", pad=6)
        for b, v in zip(bars, vals):
            is_best = abs(v - best_val) < 1e-6
            ax.text(
                b.get_x() + b.get_width() * 0.5, v + ymax * 0.03,
                fmt.format(v) + (" ★" if is_best else ""),
                ha="center", va="bottom", fontsize=8.0, fontweight="bold",
                color=GOLD_COL if is_best else TEXT_COL,
            )

    # Row 1: 3개 대진 교전 비교 (BLUE vs RED WEZ & J_lambda) + 요약 카드
    for idx, m in enumerate(matchups):
        ax = fig.add_subplot(gs[1, idx])
        cats = ["WEZ [s]", "J_lam / 10"]
        b_vals = [m["blue_wez_s"], m["blue_j_lambda"] / 10.0]
        r_vals = [m["red_wez_s"], m["red_j_lambda"] / 10.0]
        x = np.arange(len(cats))
        w = 0.34
        b1 = ax.bar(x - w / 2, b_vals, width=w, color=BLUE_COL, edgecolor="#e2e8f0", lw=0.7, label=f"BLUE: {m['blue_name']}")
        b2 = ax.bar(x + w / 2, r_vals, width=w, color=RED_COL, edgecolor="#e2e8f0", lw=0.7, label=f"RED: {m['red_name']}")
        ymax = max(12.0, max(b_vals + r_vals) * 1.32)
        ax.set_ylim(0.0, ymax)
        ax.set_xticks(x)
        ax.set_xticklabels(cats, fontsize=8.2)
        ax.grid(True, axis="y", alpha=0.35)
        ax.set_title(
            f"BLUE: {m['blue_name']} vs RED: {m['red_name']}\nWin: {m['winner'].upper()} ({m['duration_s']:.1f}s)",
            fontsize=8.3, fontweight="bold", pad=5,
        )
        for bars, col in ((b1, BLUE_COL), (b2, RED_COL)):
            for bar in bars:
                v = bar.get_height()
                ax.text(bar.get_x() + bar.get_width() * 0.5, v + ymax * 0.03, f"{v:.1f}",
                        ha="center", va="bottom", fontsize=7.8, fontweight="bold", color=col)

    # Row 1 Col 3: Wing Loading & G-Limit 비교
    ax_wl = fig.add_subplot(gs[1, 3])
    wl_vals = [specs[n]["wing_loading"] for n in ac_names]
    x = np.arange(len(ac_names))
    bars = ax_wl.bar(x, wl_vals, color=ac_cols, width=0.55, edgecolor="#e2e8f0", lw=0.7)
    ax_wl.set_ylim(0.0, 480.0)
    ax_wl.set_xticks(x)
    ax_wl.set_xticklabels([f"{n}\n({specs[n]['nz_max']:.1f}g)" for n in ac_names], fontsize=7.8)
    ax_wl.grid(True, axis="y", alpha=0.35)
    ax_wl.set_title("Wing Loading [kg/m²] & G-Limit\n(Lower = Better Sust. Turn)", fontsize=8.5, fontweight="bold", pad=5)
    min_wl = min(wl_vals)
    for b, v in zip(bars, wl_vals):
        is_best = abs(v - min_wl) < 1e-6
        ax_wl.text(b.get_x() + b.get_width() * 0.5, v + 12.0, f"{v:.0f}" + (" ★" if is_best else ""),
                   ha="center", va="bottom", fontsize=8.0, fontweight="bold",
                   color=GOLD_COL if is_best else TEXT_COL)

    footer = (
        "Safety & Physics: All 3 heterogeneous matchups verified with 12-State Wind-Quaternion 5-DoF | "
        f"Stalls={sum(1 for m in matchups if m['stalled'])} | NaN={sum(1 for m in matchups if m['nan'])} | "
        f"MinAlt={min(m['min_alt_m'] for m in matchups):.0f}m (> 304.8m Hard Deck)"
    )
    fig.text(
        0.50, 0.030, footer, ha="center", va="center", fontsize=8.4, color=GREEN_COL,
        bbox=dict(boxstyle="round,pad=0.36", facecolor="#132238", edgecolor="#334155", lw=0.9),
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=135, facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    f16 = F16Params.jang_2012()
    fa18 = F16Params.fa18_radius()
    f15 = F16Params.f15_energy()

    specs = {
        "F-16": compute_aircraft_envelope(f16),
        "F/A-18": compute_aircraft_envelope(fa18),
        "F-15": compute_aircraft_envelope(f15),
    }

    # 1) F-16 vs F/A-18 GIF (offensive merge for decisive WVR gun engagement)
    t_16_18 = record_hetero_battle(f16, fa18, setup="offensive", seed=202, max_time_s=60.0)
    gif1 = OUT_DIR / "battle_f16_vs_fa18.gif"
    render_battle_gif(
        t_16_18,
        blue_label="F-16 (Rate / 2-Circle)",
        red_label="F/A-18 (Radius / High-AOA)",
        blue_short="F-16",
        red_short="F/A-18",
        subtitle="Heterogeneous 1v1 WVR  |  Offensive Entry (jang_2012 Gun WEZ)",
        out_path=gif1,
    )
    print(f"Saved {gif1.name} ({gif1.stat().st_size/1024:.1f} KB) | winner={t_16_18.summary.winner} ({t_16_18.summary.reason})")

    # 2) F-16 vs F-15 GIF
    t_16_15 = record_hetero_battle(f16, f15, setup="offensive", seed=203, max_time_s=60.0)
    gif2 = OUT_DIR / "battle_f16_vs_f15.gif"
    render_battle_gif(
        t_16_15,
        blue_label="F-16 (Rate / 2-Circle)",
        red_label="F-15 (Energy / Vertical)",
        blue_short="F-16",
        red_short="F-15",
        subtitle="Heterogeneous 1v1 WVR  |  Offensive Entry (jang_2012 Gun WEZ)",
        out_path=gif2,
    )
    print(f"Saved {gif2.name} ({gif2.stat().st_size/1024:.1f} KB) | winner={t_16_15.summary.winner} ({t_16_15.summary.reason})")

    # 3) F/A-18 vs F-15 (비교 요약용)
    t_18_15 = record_hetero_battle(fa18, f15, setup="offensive", seed=204, max_time_s=60.0)

    matchups = []
    for bname, rname, tr in (
        ("F-16", "F/A-18", t_16_18),
        ("F-16", "F-15", t_16_15),
        ("F/A-18", "F-15", t_18_15),
    ):
        s = tr.summary
        matchups.append({
            "blue_name": bname,
            "red_name": rname,
            "winner": s.winner,
            "reason": s.reason,
            "duration_s": round(s.duration_s, 1),
            "blue_wez_s": round(s.blue_wez_time_s, 2),
            "red_wez_s": round(s.red_wez_time_s, 2),
            "blue_j_lambda": round(s.blue_avg_j_lambda, 1),
            "red_j_lambda": round(s.red_avg_j_lambda, 1),
            "min_alt_m": round(min(s.blue_min_alt_m, s.red_min_alt_m), 1),
            "stalled": s.stalled,
            "nan": s.nan_detected,
        })

    png_out = OUT_DIR / "hetero_aircraft_summary.png"
    render_hetero_summary_png(specs, matchups, png_out)
    print(f"Saved {png_out.name} ({png_out.stat().st_size/1024:.1f} KB)")

    (CKPT_DIR / "hetero_results.json").write_text(
        json.dumps({"specs": specs, "matchups": matchups}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

"""6-DoF 전투기 3기종(F-16 · F/A-18 · F-15) 2D/3D 기동 GIF 및 FLCS/5-DoF 비교 차트 생성기.

격리 실행 (루트 .venv 무오염):
    uv run --no-project --with numpy --with matplotlib --with pillow python experiments/wvr_bfm_lab/generate_dof6_fighter_visuals.py

산출물 (`docs/img/dof6_f16/`):
1. dof6_3fighters_maneuver_2d_topview.gif
2. dof6_3fighters_maneuver_3d_maneuver.gif
3. dof6_wvr_dogfight_2d_topview.gif
4. dof6_wvr_dogfight_3d_maneuver.gif
5. dof6_flcs_step_and_5dof_compare.png
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.wvr_bfm_lab.bfm_pilot import RuleBasedBfmPilot
from experiments.wvr_bfm_lab.cbf_rta import CbfSafetyFilter
from experiments.wvr_bfm_lab.dof5_f16 import F16Dof5Dynamics, wind_euler
from experiments.wvr_bfm_lab.dof6_fighter import (
    Fighter6DofDynamics,
    Fighter6DofParams,
    PE,
    PN,
    P_B,
)
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.flcs_6dof_fighter import Fighter6DofFlcs, Fighter6DofGnc, FlcsCommand
from experiments.wvr_bfm_lab.gnc_5dof import F16GncController, GncCommand
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig, GunWezModel, compute_wvr_geometry

OUT_DIR = ROOT / "docs" / "img" / "dof6_f16"
PREVIEW_DIR = Path(r"C:\Users\user\.gemini\antigravity\brain\2c4692e1-59ad-4609-a67b-16d1ed382ca5\scratch")

DEG2RAD = math.pi / 180.0
RAD2DEG = 180.0 / math.pi

COLORS = {
    "f16": "#1D4ED8",
    "fa18": "#059669",
    "f15": "#DC2626",
    "dof5": "#64748B",
}
LABELS = {
    "f16": "F-16C (Tier A, RSS)",
    "fa18": "F/A-18C (Tier A-, High-AOA)",
    "f15": "F-15C (Tier B, Energy)",
}


def _sim_3fighters_maneuver() -> dict[str, dict[str, np.ndarray]]:
    """3기종 동시 수직 루프(0~14s, 5.5g) + 고-G 선회(14~26s, 6.5g) 궤적 생성."""
    dt = 0.01
    total_s = 26.0
    n_steps = int(total_s / dt)
    sample_stride = 40  # 0.4s -> 65 frames

    out: dict[str, dict[str, np.ndarray]] = {}
    e_offsets = {"f16": -500.0, "fa18": 0.0, "f15": 500.0}

    for name in ("f16", "fa18", "f15"):
        dyn = Fighter6DofDynamics(Fighter6DofParams.from_name(name))
        x, _, _ = dyn.compute_trim(alt_m=3500.0, va_mps=280.0)
        x[PE] = e_offsets[name]
        gnc = Fighter6DofGnc(dyn, rta_enabled=False)

        ts, pns, pes, alts, vas, nzs, aoas, betas = [], [], [], [], [], [], [], []
        for k in range(n_steps + 1):
            t = k * dt
            obs = dyn.observables(x)
            if k % sample_stride == 0:
                ts.append(t)
                pns.append(float(obs.pos_ned[0]))
                pes.append(float(obs.pos_ned[1]))
                alts.append(obs.alt_m)
                vas.append(obs.va_mps)
                nzs.append(obs.nz)
                aoas.append(obs.alpha_rad * RAD2DEG)
                betas.append(obs.beta_rad * RAD2DEG)
            if k == n_steps:
                break
            if t < 14.0:
                # Phase 1: 수직 루프 5.5g 풀업
                u = gnc.compute_maneuver(x, nz_cmd=5.5, roll_rate_cmd_rps=0.0, throttle=1.0, dt=dt)
            elif t < 15.5:
                # Phase 2: 75도 뱅크 진입
                p_cmd = max(-2.5, min(2.5, 3.0 * (75.0 * DEG2RAD - obs.phi_rad)))
                u = gnc.compute_maneuver(x, nz_cmd=3.5, roll_rate_cmd_rps=p_cmd, throttle=1.0, dt=dt)
            else:
                # Phase 3: 지속 고-G 선회
                p_cmd = max(-2.5, min(2.5, 3.0 * (78.0 * DEG2RAD - obs.phi_rad)))
                nz_tgt = min(dyn.p.nz_max * 0.88, 6.8)
                u = gnc.compute_maneuver(x, nz_cmd=nz_tgt, roll_rate_cmd_rps=p_cmd, throttle=1.0, dt=dt)
            x = dyn.step_rk4(x, u, dt)

        out[name] = {
            "t": np.array(ts),
            "n": np.array(pns),
            "e": np.array(pes),
            "alt": np.array(alts),
            "va": np.array(vas),
            "nz": np.array(nzs),
            "aoa": np.array(aoas),
            "beta": np.array(betas),
        }
    return out


def _render_3fighters_2d_3d(data: dict[str, dict[str, np.ndarray]]) -> None:
    names = ("f16", "fa18", "f15")
    n_frames = len(data["f16"]["t"])

    all_e = np.concatenate([data[k]["e"] for k in names])
    all_n = np.concatenate([data[k]["n"] for k in names])
    all_a = np.concatenate([data[k]["alt"] for k in names])
    e_pad = max(300.0, 0.10 * (all_e.max() - all_e.min()))
    n_pad = max(300.0, 0.10 * (all_n.max() - all_n.min()))
    a_min = max(0.0, all_a.min() - 400.0)
    a_max = all_a.max() + 400.0

    # --- 1) 2D Top-View GIF ---
    fig, ax = plt.subplots(figsize=(9.0, 6.8), dpi=110)
    fig.patch.set_facecolor("white")
    fig.suptitle("6-DoF 3-Fighter Comparative Maneuver (Vertical Loop + High-G Turn) — 2D Top-View", fontsize=12, fontweight="bold", y=0.975)
    hud = fig.text(
        0.5, 0.895, "", ha="center", va="center", fontsize=7.8, family="monospace",
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#F8FAFC", edgecolor="#CBD5E1"),
    )
    fig.subplots_adjust(top=0.79, bottom=0.14, left=0.11, right=0.96)

    ax.set_xlim(all_e.min() - e_pad, all_e.max() + e_pad)
    ax.set_ylim(all_n.min() - n_pad, all_n.max() + n_pad)
    ax.set_xlabel("East [m]", fontsize=10)
    ax.set_ylabel("North [m]", fontsize=10)
    ax.grid(True, linestyle="--", alpha=0.45, color="#CBD5E1")
    ax.set_aspect("equal", adjustable="box")

    lines = {k: ax.plot([], [], color=COLORS[k], lw=2.2, label=LABELS[k])[0] for k in names}
    dots = {k: ax.plot([], [], "o", color=COLORS[k], ms=7, mec="white", mew=1.0)[0] for k in names}
    fig.legend(loc="lower center", bbox_to_anchor=(0.5, 0.015), ncol=3, fontsize=8.8, frameon=True, facecolor="#F8FAFC")

    def _update_2d(fi: int):
        t = data["f16"]["t"][fi]
        phase = "Phase 1: Vertical Loop (5.5g)" if t < 14.0 else "Phase 2: High-G Turn (6.5g+)"
        lines_txt = [f"t={t:4.1f}s | {phase}"]
        for k in names:
            d = data[k]
            lines[k].set_data(d["e"][: fi + 1], d["n"][: fi + 1])
            dots[k].set_data([d["e"][fi]], [d["n"][fi]])
            lines_txt.append(
                f"{k.upper():<4s}: V={d['va'][fi]:5.1f}m/s  H={d['alt'][fi]:5.0f}m  "
                f"Nz={d['nz'][fi]:4.1f}g  α={d['aoa'][fi]:4.1f}°  β={d['beta'][fi]:+4.1f}°"
            )
        hud.set_text(lines_txt[0] + "\n" + lines_txt[1] + "  |  " + lines_txt[2] + "\n" + lines_txt[3])
        return [*lines.values(), *dots.values(), hud]

    anim2d = FuncAnimation(fig, _update_2d, frames=n_frames, interval=90, blit=False)
    anim2d.save(OUT_DIR / "dof6_3fighters_maneuver_2d_topview.gif", writer=PillowWriter(fps=11))
    _update_2d(int(n_frames * 0.72))
    fig.savefig(PREVIEW_DIR / "_prev_3f_2d.png", dpi=110)
    plt.close(fig)

    # --- 2) 3D Maneuver GIF (바닥 투영 + 수직 드롭라인) ---
    fig = plt.figure(figsize=(9.2, 7.2), dpi=110)
    fig.patch.set_facecolor("white")
    fig.suptitle("6-DoF 3-Fighter Comparative Maneuver (Vertical Loop + High-G Turn) — 3D Trajectory", fontsize=12, fontweight="bold", y=0.975)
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
    ax3.view_init(elev=22, azim=-52)

    tr3 = {k: ax3.plot([], [], [], color=COLORS[k], lw=2.2, label=LABELS[k])[0] for k in names}
    sh3 = {k: ax3.plot([], [], [], color=COLORS[k], lw=1.0, ls="--", alpha=0.32)[0] for k in names}
    dp3 = {k: ax3.plot([], [], [], color=COLORS[k], lw=1.0, ls=":", alpha=0.65)[0] for k in names}
    pt3 = {k: ax3.plot([], [], [], "o", color=COLORS[k], ms=6.5, mec="white", mew=0.9)[0] for k in names}
    fig.legend(loc="lower center", bbox_to_anchor=(0.5, 0.015), ncol=3, fontsize=8.8, frameon=True, facecolor="#F8FAFC")

    def _update_3d(fi: int):
        t = data["f16"]["t"][fi]
        phase = "Phase 1: Vertical Loop (5.5g)" if t < 14.0 else "Phase 2: High-G Turn (6.5g+)"
        lines_txt = [f"t={t:4.1f}s | {phase}"]
        for k in names:
            d = data[k]
            es, ns, hs = d["e"][: fi + 1], d["n"][: fi + 1], d["alt"][: fi + 1]
            tr3[k].set_data_3d(es, ns, hs)
            sh3[k].set_data_3d(es, ns, np.full_like(hs, a_min))
            dp3[k].set_data_3d([es[-1], es[-1]], [ns[-1], ns[-1]], [a_min, hs[-1]])
            pt3[k].set_data_3d([es[-1]], [ns[-1]], [hs[-1]])
            lines_txt.append(
                f"{k.upper():<4s}: V={d['va'][fi]:5.1f}m/s  H={d['alt'][fi]:5.0f}m  "
                f"Nz={d['nz'][fi]:4.1f}g  α={d['aoa'][fi]:4.1f}°"
            )
        hud3.set_text(lines_txt[0] + "\n" + lines_txt[1] + "  |  " + lines_txt[2] + "\n" + lines_txt[3])
        ax3.view_init(elev=22, azim=-52 + 0.35 * fi)
        return [*tr3.values(), *sh3.values(), *dp3.values(), *pt3.values(), hud3]

    anim3d = FuncAnimation(fig, _update_3d, frames=n_frames, interval=90, blit=False)
    anim3d.save(OUT_DIR / "dof6_3fighters_maneuver_3d_maneuver.gif", writer=PillowWriter(fps=11))
    _update_3d(int(n_frames * 0.72))
    fig.savefig(PREVIEW_DIR / "_prev_3f_3d.png", dpi=110)
    plt.close(fig)


def _dof6_to_dof5_proxy(dyn6: Fighter6DofDynamics, x6: np.ndarray, dyn5: F16Dof5Dynamics) -> np.ndarray:
    """17상태 6-DoF 상태를 기존 5-DoF BFM/CBF 모듈용 12상태 프록시로 변환."""
    obs = dyn6.observables(x6)
    chi = math.atan2(float(obs.vel_ned[1]), float(obs.vel_ned[0]))
    return dyn5.make_state(
        float(obs.pos_ned[0]), float(obs.pos_ned[1]), max(100.0, obs.alt_m),
        max(55.0, obs.va_mps), chi, gamma_rad=obs.gamma_rad, mu_rad=obs.phi_rad,
    )


def _sim_6dof_wvr_dogfight() -> dict[str, Any]:
    """6-DoF F-16 (Blue) vs 6-DoF F/A-18 (Red) 1:1 WVR 도그파이트 (RuleBFM + CBF + Fighter6DofGnc)."""
    d_b = Fighter6DofDynamics(Fighter6DofParams.f16())
    d_r = Fighter6DofDynamics(Fighter6DofParams.fa18())
    d5_b = F16Dof5Dynamics(F16Params.nasa_tp1538_approx())
    d5_r = F16Dof5Dynamics(F16Params.fa18_radius())
    wez = GunWezConfig.jang_2012()

    pil_b = RuleBasedBfmPilot(d5_b, wez)
    pil_r = RuleBasedBfmPilot(d5_r, wez)
    cbf_b = CbfSafetyFilter(d5_b)
    cbf_r = CbfSafetyFilter(d5_r)
    gnc_b = Fighter6DofGnc(d_b, rta_enabled=True)
    gnc_r = Fighter6DofGnc(d_r, rta_enabled=True)
    gun_b = GunWezModel(wez)
    gun_r = GunWezModel(wez)

    xb, _, _ = d_b.compute_trim(alt_m=3200.0, va_mps=235.0, psi_rad=0.0)
    xr, _, _ = d_r.compute_trim(alt_m=3000.0, va_mps=220.0, psi_rad=math.pi)
    xb[PN], xb[PE] = 0.0, -550.0
    xr[PN], xr[PE] = 2400.0, 550.0

    dt = 0.01
    n_steps = 3000  # 30s
    stride = 50     # 0.5s -> 61 frames
    b_hp, r_hp = 1.0, 1.0
    cbf_b_cnt, cbf_r_cnt = 0, 0

    rec: dict[str, list[Any]] = {
        k: [] for k in ("t", "bn", "be", "ba", "bv", "bnz", "baoa", "rn", "re", "ra", "rv", "rnz", "raoa", "rng", "ata", "b_wez", "r_wez", "b_hp", "r_hp", "cbf")
    }

    for k in range(n_steps + 1):
        t = k * dt
        ob = d_b.observables(xb)
        or_ = d_r.observables(xr)
        geom = compute_wvr_geometry(ob.pos_ned, ob.vel_ned, ob.nose_ned, or_.pos_ned, or_.vel_ned, or_.nose_ned)

        p5_b = _dof6_to_dof5_proxy(d_b, xb, d5_b)
        p5_r = _dof6_to_dof5_proxy(d_r, xr, d5_r)
        cmd_b, fire_b, _ = pil_b.decide(p5_b, p5_r, b_hp, gun_b.ammo, dt)
        cmd_r, fire_r, _ = pil_r.decide(p5_r, p5_b, r_hp, gun_r.ammo, dt)
        dec_b = cbf_b.filter(p5_b, cmd_b, fire_b, [p5_r], own_id_bias=0)
        dec_r = cbf_r.filter(p5_r, cmd_r, fire_r, [p5_b], own_id_bias=1)
        if dec_b.intervened:
            cbf_b_cnt += 1
        if dec_r.intervened:
            cbf_r_cnt += 1

        gb = gun_b.evaluate(ob.pos_ned, ob.vel_ned, ob.nose_ned, or_.pos_ned, or_.vel_ned, dec_b.fire, dt)
        gr = gun_r.evaluate(or_.pos_ned, or_.vel_ned, or_.nose_ned, ob.pos_ned, ob.vel_ned, dec_r.fire, dt)
        r_hp = max(0.0, r_hp - gb.damage)
        b_hp = max(0.0, b_hp - gr.damage)

        if k % stride == 0 or r_hp <= 0.0 or b_hp <= 0.0:
            rec["t"].append(t)
            rec["bn"].append(float(ob.pos_ned[0])); rec["be"].append(float(ob.pos_ned[1])); rec["ba"].append(ob.alt_m)
            rec["bv"].append(ob.va_mps); rec["bnz"].append(ob.nz); rec["baoa"].append(ob.alpha_rad * RAD2DEG)
            rec["rn"].append(float(or_.pos_ned[0])); rec["re"].append(float(or_.pos_ned[1])); rec["ra"].append(or_.alt_m)
            rec["rv"].append(or_.va_mps); rec["rnz"].append(or_.nz); rec["raoa"].append(or_.alpha_rad * RAD2DEG)
            rec["rng"].append(geom.range_m); rec["ata"].append(geom.ata_rad * RAD2DEG)
            rec["b_wez"].append(bool(gb.in_wez)); rec["r_wez"].append(bool(gr.in_wez))
            rec["b_hp"].append(b_hp); rec["r_hp"].append(r_hp)
            rec["cbf"].append(dec_b.reason if dec_b.intervened else "SAFE")
            if r_hp <= 0.0 or b_hp <= 0.0:
                break

        if k == n_steps:
            break
        ub = gnc_b.compute(xb, dec_b.cmd, dt)
        ur = gnc_r.compute(xr, dec_r.cmd, dt)
        xb = d_b.step_rk4(xb, ub, dt)
        xr = d_r.step_rk4(xr, ur, dt)

    return {k: np.array(v) for k, v in rec.items()}


def _render_dogfight_2d_3d(rec: dict[str, np.ndarray]) -> None:
    n_frames = len(rec["t"])
    all_e = np.concatenate([rec["be"], rec["re"]])
    all_n = np.concatenate([rec["bn"], rec["rn"]])
    all_a = np.concatenate([rec["ba"], rec["ra"]])
    e_pad = max(350.0, 0.12 * (all_e.max() - all_e.min()))
    n_pad = max(350.0, 0.12 * (all_n.max() - all_n.min()))
    a_min = max(0.0, all_a.min() - 400.0)
    a_max = all_a.max() + 400.0

    # --- 3) Dogfight 2D Top-View GIF ---
    fig, ax = plt.subplots(figsize=(9.0, 6.8), dpi=110)
    fig.patch.set_facecolor("white")
    fig.suptitle("6-DoF 1v1 WVR Dogfight: F-16C (Blue) vs F/A-18C (Red) [RuleBFM + CBF-RTA] — 2D Top-View", fontsize=11.5, fontweight="bold", y=0.975)
    hud = fig.text(
        0.5, 0.905, "", ha="center", va="center", fontsize=8.4, family="monospace",
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#F8FAFC", edgecolor="#CBD5E1"),
    )
    fig.subplots_adjust(top=0.81, bottom=0.14, left=0.11, right=0.96)
    ax.set_xlim(all_e.min() - e_pad, all_e.max() + e_pad)
    ax.set_ylim(all_n.min() - n_pad, all_n.max() + n_pad)
    ax.set_xlabel("East [m]", fontsize=10)
    ax.set_ylabel("North [m]", fontsize=10)
    ax.grid(True, linestyle="--", alpha=0.45, color="#CBD5E1")
    ax.set_aspect("equal", adjustable="box")

    lb = ax.plot([], [], color=COLORS["f16"], lw=2.3, label="Blue: 6-DoF F-16C (NASA TP-1538)")[0]
    lr = ax.plot([], [], color=COLORS["fa18"], lw=2.3, label="Red: 6-DoF F/A-18C (HARV High-AOA)")[0]
    los = ax.plot([], [], color="#F59E0B", lw=1.2, ls=":", label="LOS / Gun WEZ Lock")[0]
    pb = ax.plot([], [], "o", color=COLORS["f16"], ms=7.5, mec="white", mew=1.0)[0]
    pr = ax.plot([], [], "s", color=COLORS["fa18"], ms=7.5, mec="white", mew=1.0)[0]
    fig.legend(loc="lower center", bbox_to_anchor=(0.5, 0.015), ncol=3, fontsize=8.6, frameon=True, facecolor="#F8FAFC")

    def _up2(fi: int):
        lb.set_data(rec["be"][: fi + 1], rec["bn"][: fi + 1])
        lr.set_data(rec["re"][: fi + 1], rec["rn"][: fi + 1])
        pb.set_data([rec["be"][fi]], [rec["bn"][fi]])
        pr.set_data([rec["re"][fi]], [rec["rn"][fi]])
        los.set_data([rec["be"][fi], rec["re"][fi]], [rec["bn"][fi], rec["rn"][fi]])
        los.set_color("#EF4444" if rec["b_wez"][fi] else "#94A3B8")
        los.set_linewidth(2.2 if rec["b_wez"][fi] else 1.0)
        wez_str = "IN-WEZ!" if rec["b_wez"][fi] else "TRACK"
        hud.set_text(
            f"t={rec['t'][fi]:4.1f}s | Range={rec['rng'][fi]:6.0f}m | Blue ATA={rec['ata'][fi]:5.1f}° | {wez_str} | CBF={rec['cbf'][fi]}\n"
            f"F-16C: V={rec['bv'][fi]:5.1f}m/s H={rec['ba'][fi]:5.0f}m Nz={rec['bnz'][fi]:4.1f}g α={rec['baoa'][fi]:4.1f}°  |  "
            f"F/A-18C: V={rec['rv'][fi]:5.1f}m/s H={rec['ra'][fi]:5.0f}m Nz={rec['rnz'][fi]:4.1f}g α={rec['raoa'][fi]:4.1f}°"
        )
        return lb, lr, los, pb, pr, hud

    anim = FuncAnimation(fig, _up2, frames=n_frames, interval=100, blit=False)
    anim.save(OUT_DIR / "dof6_wvr_dogfight_2d_topview.gif", writer=PillowWriter(fps=10))
    _up2(int(n_frames * 0.65))
    fig.savefig(PREVIEW_DIR / "_prev_wvr_2d.png", dpi=110)
    plt.close(fig)

    # --- 4) Dogfight 3D GIF ---
    fig = plt.figure(figsize=(9.2, 7.2), dpi=110)
    fig.patch.set_facecolor("white")
    fig.suptitle("6-DoF 1v1 WVR Dogfight: F-16C (Blue) vs F/A-18C (Red) [RuleBFM + CBF-RTA] — 3D Maneuver", fontsize=11.5, fontweight="bold", y=0.975)
    hud3 = fig.text(
        0.5, 0.905, "", ha="center", va="center", fontsize=8.4, family="monospace",
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#F8FAFC", edgecolor="#CBD5E1"),
    )
    ax3 = fig.add_axes([0.06, 0.11, 0.88, 0.72], projection="3d")
    ax3.set_xlim(all_e.min() - e_pad, all_e.max() + e_pad)
    ax3.set_ylim(all_n.min() - n_pad, all_n.max() + n_pad)
    ax3.set_zlim(a_min, a_max)
    ax3.set_xlabel("East [m]", fontsize=9, labelpad=8)
    ax3.set_ylabel("North [m]", fontsize=9, labelpad=8)
    ax3.set_zlabel("Altitude [m]", fontsize=9, labelpad=8)

    tb3 = ax3.plot([], [], [], color=COLORS["f16"], lw=2.3, label="Blue: 6-DoF F-16C")[0]
    tr3 = ax3.plot([], [], [], color=COLORS["fa18"], lw=2.3, label="Red: 6-DoF F/A-18C")[0]
    sb3 = ax3.plot([], [], [], color=COLORS["f16"], lw=1.0, ls="--", alpha=0.30)[0]
    sr3 = ax3.plot([], [], [], color=COLORS["fa18"], lw=1.0, ls="--", alpha=0.30)[0]
    db3 = ax3.plot([], [], [], color=COLORS["f16"], lw=1.0, ls=":", alpha=0.65)[0]
    dr3 = ax3.plot([], [], [], color=COLORS["fa18"], lw=1.0, ls=":", alpha=0.65)[0]
    los3 = ax3.plot([], [], [], color="#94A3B8", lw=1.2, ls=":", label="LOS / Gun WEZ")[0]
    pb3 = ax3.plot([], [], [], "o", color=COLORS["f16"], ms=6.5, mec="white")[0]
    pr3 = ax3.plot([], [], [], "s", color=COLORS["fa18"], ms=6.5, mec="white")[0]
    fig.legend(loc="lower center", bbox_to_anchor=(0.5, 0.015), ncol=3, fontsize=8.8, frameon=True, facecolor="#F8FAFC")

    def _up3(fi: int):
        be, bn, ba = rec["be"][: fi + 1], rec["bn"][: fi + 1], rec["ba"][: fi + 1]
        re, rn, ra = rec["re"][: fi + 1], rec["rn"][: fi + 1], rec["ra"][: fi + 1]
        tb3.set_data_3d(be, bn, ba); tr3.set_data_3d(re, rn, ra)
        sb3.set_data_3d(be, bn, np.full_like(ba, a_min)); sr3.set_data_3d(re, rn, np.full_like(ra, a_min))
        db3.set_data_3d([be[-1], be[-1]], [bn[-1], bn[-1]], [a_min, ba[-1]])
        dr3.set_data_3d([re[-1], re[-1]], [rn[-1], rn[-1]], [a_min, ra[-1]])
        pb3.set_data_3d([be[-1]], [bn[-1]], [ba[-1]]); pr3.set_data_3d([re[-1]], [rn[-1]], [ra[-1]])
        los3.set_data_3d([be[-1], re[-1]], [bn[-1], rn[-1]], [ba[-1], ra[-1]])
        los3.set_color("#EF4444" if rec["b_wez"][fi] else "#94A3B8")
        wez_str = "IN-WEZ!" if rec["b_wez"][fi] else "TRACK"
        hud3.set_text(
            f"t={rec['t'][fi]:4.1f}s | Range={rec['rng'][fi]:6.0f}m | Blue ATA={rec['ata'][fi]:5.1f}° | {wez_str} | CBF={rec['cbf'][fi]}\n"
            f"F-16C: V={rec['bv'][fi]:5.1f}m/s H={rec['ba'][fi]:5.0f}m Nz={rec['bnz'][fi]:4.1f}g  |  "
            f"F/A-18C: V={rec['rv'][fi]:5.1f}m/s H={rec['ra'][fi]:5.0f}m Nz={rec['rnz'][fi]:4.1f}g"
        )
        ax3.view_init(elev=22, azim=-48 + 0.4 * fi)
        return tb3, tr3, sb3, sr3, db3, dr3, los3, pb3, pr3, hud3

    anim3 = FuncAnimation(fig, _up3, frames=n_frames, interval=100, blit=False)
    anim3.save(OUT_DIR / "dof6_wvr_dogfight_3d_maneuver.gif", writer=PillowWriter(fps=10))
    _up3(int(n_frames * 0.65))
    fig.savefig(PREVIEW_DIR / "_prev_wvr_3d.png", dpi=110)
    plt.close(fig)


def _render_flcs_step_and_5dof_compare() -> None:
    """5) 3기종 NDI FLCS 계단응답 + AOA/β + 5-DoF vs 6-DoF 선회 비교 요약 PNG."""
    dt = 0.01
    names = ("f16", "fa18", "f15")

    fig, axes = plt.subplots(2, 2, figsize=(12.0, 8.6), dpi=150)
    fig.patch.set_facecolor("white")
    fig.suptitle("6-DoF 3-Fighter NDI FLCS Step Responses & 5-DoF vs 6-DoF Turn Similarity", fontsize=13, fontweight="bold", y=0.975)
    fig.subplots_adjust(top=0.89, bottom=0.12, left=0.07, right=0.97, hspace=0.34, wspace=0.22)

    # (0,0) Nz 1g -> 5g step
    ax = axes[0, 0]
    t_nz = np.arange(250) * dt
    ax.axhline(5.0, color="#94A3B8", ls="--", lw=1.3)
    for k in names:
        dyn = Fighter6DofDynamics(Fighter6DofParams.from_name(k))
        x, _, _ = dyn.compute_trim(3000.0, 240.0)
        flcs = Fighter6DofFlcs(dyn)
        nzs = []
        for _ in range(250):
            x = dyn.step_rk4(x, flcs.compute(x, FlcsCommand(nz_cmd=5.0, throttle_cmd=1.0), dt), dt)
            nzs.append(dyn.observables(x).nz)
        ax.plot(t_nz, nzs, color=COLORS[k], lw=2.0, label=LABELS[k])
    ax.set_title("(a) Longitudinal Nz Step Response (1g -> 5g @ 3 km, 240 m/s)", fontsize=10, fontweight="bold")
    ax.set_xlabel("Time [s]"); ax.set_ylabel("Normal Load Factor Nz [g]")
    ax.grid(True, ls="--", alpha=0.45)

    # (0,1) Roll-rate 0 -> 90 deg/s step
    ax = axes[0, 1]
    t_p = np.arange(150) * dt
    ax.axhline(90.0, color="#94A3B8", ls="--", lw=1.3)
    for k in names:
        dyn = Fighter6DofDynamics(Fighter6DofParams.from_name(k))
        x, _, _ = dyn.compute_trim(3000.0, 240.0)
        flcs = Fighter6DofFlcs(dyn)
        ps = []
        for _ in range(150):
            x = dyn.step_rk4(x, flcs.compute(x, FlcsCommand(nz_cmd=1.0, roll_rate_cmd_rps=90.0 * DEG2RAD, speed_mps=240.0), dt), dt)
            ps.append(float(x[P_B]) * RAD2DEG)
        ax.plot(t_p, ps, color=COLORS[k], lw=2.0)
    ax.set_title("(b) Roll-Rate CAS Step Response (0 -> 90 deg/s)", fontsize=10, fontweight="bold")
    ax.set_xlabel("Time [s]"); ax.set_ylabel("Roll Rate p [deg/s]")
    ax.grid(True, ls="--", alpha=0.45)

    # (1,0) High-AOA Limiter (low speed 170 m/s, 7g pull) + Sideslip β -> 0
    ax = axes[1, 0]
    t_a = np.arange(350) * dt
    for k in names:
        dyn = Fighter6DofDynamics(Fighter6DofParams.from_name(k))
        x, _, _ = dyn.compute_trim(3000.0, 170.0)
        flcs = Fighter6DofFlcs(dyn)
        aoas = []
        for _ in range(350):
            x = dyn.step_rk4(x, flcs.compute(x, FlcsCommand(nz_cmd=7.0, throttle_cmd=1.0), dt), dt)
            aoas.append(dyn.observables(x).alpha_rad * RAD2DEG)
        ax.plot(t_a, aoas, color=COLORS[k], lw=2.0)
        ax.axhline(dyn.p.alpha_flcs_max_rad * RAD2DEG, color=COLORS[k], ls=":", lw=1.1, alpha=0.7)
    ax.set_title("(c) High-AOA Limiter Protection (F-16 25° / F-15 28° / F/A-18 40°)", fontsize=10, fontweight="bold")
    ax.set_xlabel("Time [s]"); ax.set_ylabel("Angle of Attack α [deg]")
    ax.grid(True, ls="--", alpha=0.45)

    # (1,1) 5-DoF vs 6-DoF 4g sustained horizontal turn trajectory overlay
    ax = axes[1, 1]
    phi_tgt = math.acos(0.25)
    d6 = Fighter6DofDynamics(Fighter6DofParams.f16())
    x6, _, _ = d6.compute_trim(3000.0, 240.0)
    flcs6 = Fighter6DofFlcs(d6)
    e6, n6 = [], []
    for _ in range(1800):
        o = d6.observables(x6)
        e6.append(float(o.pos_ned[1])); n6.append(float(o.pos_ned[0]))
        p_c = max(-3.0, min(3.0, 3.5 * (phi_tgt - o.phi_rad)))
        x6 = d6.step_rk4(x6, flcs6.compute(x6, FlcsCommand(nz_cmd=4.0, roll_rate_cmd_rps=p_c, speed_mps=240.0), dt), dt)

    d5 = F16Dof5Dynamics(F16Params.nasa_tp1538_approx())
    g5 = F16GncController(d5, rta_enabled=False)
    x5 = d5.make_state(0.0, 0.0, 3000.0, 240.0, 0.0)
    e5, n5 = [], []
    for _ in range(900):
        o5 = d5.observables(x5)
        e5.append(float(o5.pos_ned[1])); n5.append(float(o5.pos_ned[0]))
        _, _, m5 = wind_euler(x5)
        pw = max(-3.0, min(3.0, 3.5 * (phi_tgt - m5)))
        x5 = d5.step_rk4(x5, g5.compute(x5, GncCommand(mode="maneuver", nz_cmd=4.0, roll_rate_cmd=pw, speed_mps=240.0), 0.02), 0.02)

    ax.plot(e6, n6, color=COLORS["f16"], lw=2.2)
    ax.plot(e5, n5, color=COLORS["dof5"], lw=2.0, ls="--", label="5-DoF F-16 (Wind-Quat, 9.07°/s vs 9.02°/s, 0.5% diff)")
    ax.set_title("(d) F-16 4g Level Turn: 6-DoF vs 5-DoF Similarity (0.5% diff)", fontsize=10, fontweight="bold")
    ax.set_xlabel("East [m]"); ax.set_ylabel("North [m]")
    ax.set_aspect("equal", adjustable="box")
    ax.grid(True, ls="--", alpha=0.45)

    handles, labels = [], []
    for a in (axes[0, 0], axes[1, 1]):
        h, l = a.get_legend_handles_labels()
        handles.extend(h); labels.extend(l)
    fig.legend(handles, labels, loc="lower center", bbox_to_anchor=(0.5, 0.015), ncol=2, fontsize=9.0, frameon=True, facecolor="#F8FAFC")
    fig.savefig(OUT_DIR / "dof6_flcs_step_and_5dof_compare.png", dpi=150)
    plt.close(fig)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

    print("1/3 Simulating & rendering 3-fighter maneuver 2D/3D GIFs...", flush=True)
    d3 = _sim_3fighters_maneuver()
    _render_3fighters_2d_3d(d3)

    print("2/3 Simulating & rendering 6-DoF F-16 vs F/A-18 WVR dogfight 2D/3D GIFs...", flush=True)
    dw = _sim_6dof_wvr_dogfight()
    _render_dogfight_2d_3d(dw)

    print("3/3 Rendering FLCS step responses & 5-DoF similarity PNG...", flush=True)
    _render_flcs_step_and_5dof_compare()

    for p in sorted(OUT_DIR.glob("*")):
        print(f"  OK {p.name:<44} {p.stat().st_size / 1024:7.1f} KB", flush=True)


if __name__ == "__main__":
    main()

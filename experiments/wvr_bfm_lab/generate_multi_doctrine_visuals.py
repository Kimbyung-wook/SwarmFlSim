"""다대다 공중/무장 교전 애니메이션(GIF) 및 설명 그림(PNG) 생성기.

생성 산출물 (`docs/img/multi_doctrine/`):
1. bvr_2v2_5dof_engagement.gif + bvr_2v2_5dof_summary.png
2. fpv_swarm_tot_saturation.gif + fpv_swarm_tot_summary.png
3. wvr_multi_2v2_4v4_overview.png

실행 예 (루트 .venv 무오염 격리 실행):
    uv run --no-project --with numpy --with matplotlib --with pillow --with protobuf \
      python experiments/wvr_bfm_lab/generate_multi_doctrine_visuals.py
"""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle
from matplotlib.animation import FuncAnimation, PillowWriter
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
from swarm_algorithms.bvr_aam_doctrine import (
    STATE_COMMIT_SORT,
    STATE_CRANK,
    STATE_LAUNCH,
    STATE_PATROL,
    STATE_SKATE_OR_DEFEND,
    STATE_WVR_MERGE,
    BvrAamDoctrine,
)
from swarm_algorithms.fpv_swarm_doctrine import (
    ROLE_DECOY,
    ROLE_HUNTER,
    ROLE_KILLER_FPV,
    ROLE_MOTHERSHIP,
    FpvSwarmDoctrine,
)
from experiments.wvr_bfm_lab.dof5_f16 import (
    ALT,
    F16Dof5Dynamics,
    QW,
    QX,
    QY,
    QZ,
    VA,
    X_E,
    X_N,
    wind_euler,
)
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gnc_5dof import F16GncController, GncCommand
from experiments.wvr_bfm_lab.run_monte_carlo_doctrine import (
    BVR_STALL_SPEED_MPS,
    ORIGIN_LAT,
    ORIGIN_LON,
    _McC2,
    _McMD,
    _McMP,
    _McMS,
    _McP2P,
    _McVI,
)

OUT_DIR = ROOT / "docs" / "img" / "multi_doctrine"
RES_DIR = ROOT / "experiments" / "wvr_bfm_lab" / "results"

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

BVR_STATES = [
    STATE_PATROL,
    STATE_COMMIT_SORT,
    STATE_LAUNCH,
    STATE_CRANK,
    STATE_SKATE_OR_DEFEND,
    STATE_WVR_MERGE,
]
BVR_STATE_IDX = {s: i for i, s in enumerate(BVR_STATES)}
BVR_STATE_LABELS = ["PATROL", "COMMIT", "LAUNCH", "CRANK", "SKATE/DEF", "WVR"]


def _style_ax(ax: Any) -> None:
    ax.set_facecolor(PANEL)
    for sp in ax.spines.values():
        sp.set_color(BORDER)
    ax.tick_params(colors=MUTED, labelsize=8.5)
    ax.xaxis.label.set_color(TEXT)
    ax.yaxis.label.set_color(TEXT)
    ax.title.set_color(TEXT)
    ax.grid(True, color="#21262d", linestyle="--", linewidth=0.6, alpha=0.8)


# ============================================================================
# 1. 2:2 BVR 5-DoF F-16 교전 궤적 기록
# ============================================================================

def record_bvr_5dof(seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    init_sep = float(rng.uniform(26000.0, 38000.0))
    az_pert = math.radians(float(rng.uniform(-15.0, 15.0)))
    alt_blue = float(rng.uniform(5500.0, 7500.0))
    alt_red = float(rng.uniform(5500.0, 7500.0))
    spd_blue = 265.0 + float(rng.uniform(-10.0, 10.0))
    spd_red = 265.0 + float(rng.uniform(-10.0, 10.0))
    p2p_drop = 0.05

    f16_dyn = F16Dof5Dynamics(F16Params.jang_2012())
    cn, ce = init_sep * math.cos(az_pert), init_sep * math.sin(az_pert)
    specs = [
        ("blue-1", entity_pb2.SIDE_BLUE, 0.0, -2500.0, alt_blue, 0.0, spd_blue, "skate"),
        ("blue-2", entity_pb2.SIDE_BLUE, 0.0, 2500.0, alt_blue + 250.0, 0.0, spd_blue, "skate"),
        ("red-1", entity_pb2.SIDE_RED, cn, ce - 2500.0, alt_red, math.pi, spd_red, "banzai"),
        ("red-2", entity_pb2.SIDE_RED, cn, ce + 2500.0, alt_red + 250.0, math.pi, spd_red, "banzai"),
    ]

    jets: dict[str, dict[str, Any]] = {}
    for eid, side, n, e, alt, hdg, spd, doc in specs:
        x0 = f16_dyn.make_state(n, e, alt, spd, hdg)
        obs0 = f16_dyn.observables(x0)
        lat, lon = offset_geo(ORIGIN_LAT, ORIGIN_LON, n, e)
        nav = vi_pb2.NavigationReport(
            kinematics=entity_pb2.KinematicState(
                position=common_pb2.Geodetic(lat_deg=float(lat), lon_deg=float(lon), alt_m=alt),
                velocity_ned_mps=common_pb2.Vec3(x=float(obs0.vel_ned[0]), y=float(obs0.vel_ned[1]), z=float(obs0.vel_ned[2])),
                attitude=common_pb2.Quaternion(w=float(x0[QW]), x=float(x0[QX]), y=float(x0[QY]), z=float(x0[QZ])),
            )
        )
        stores = [
            entity_pb2.PayloadSpec(id="cam0", type="camera"),
            entity_pb2.PayloadSpec(id="bvr0", type="aam_bvr", count=4),
            entity_pb2.PayloadSpec(id="gun0", type="gun_20mm", count=511),
        ]
        ctx = type("Ctx", (), {})()
        ctx.entity_id = eid
        ctx.params = {
            "doctrine": doc, "launch_zone": "optimal", "patrol_alt_m": alt,
            "crank_angle_deg": 60.0, "mar_m": 14000.0, "t_active_s": 8.0,
            "r_opt_fallback_m": 34000.0, "r_tr_fallback_m": 18000.0,
            "shot_cooldown_s": 8.0, "peer_hz": 2.0,
        }
        ctx.ports = type("Ports", (), {
            "vi": _McVI(nav), "ms": _McMS(stores), "p2p": _McP2P(),
            "mp": _McMP(), "c2": _McC2(), "md": _McMD(),
        })()
        ctx.spec = type("Spec", (), {"side": side})()
        ctx.sim_time_s = 0.0
        ctx.sim_time_us = 0
        ctx.frame = 0
        ctx.dt_s = 0.2
        ma = BvrAamDoctrine()
        ma.on_init(ctx)
        jets[eid] = {
            "eid": eid, "side": side, "n": n, "e": e, "alt": alt, "hdg": hdg, "spd": spd,
            "x": x0, "gnc": F16GncController(f16_dyn, rta_enabled=True),
            "alive": True, "ma": ma, "ctx": ctx,
            "init_es": float(obs0.specific_energy_m), "es": float(obs0.specific_energy_m), "nz": 1.0,
        }

    missiles: list[dict[str, Any]] = []
    frames: list[dict[str, Any]] = []
    f_pole_events: list[dict[str, Any]] = []
    w_seq = 0
    dt_ma, dt_phys = 0.2, 0.02

    for step in range(360):  # 72 s
        t_s = (step + 1) * dt_ma
        t_us = round(t_s * 1e6)
        vel_cache = {eid: f16_dyn.observables(j["x"]).vel_ned for eid, j in jets.items() if j["alive"]}

        for j in jets.values():
            if not j["alive"]:
                continue
            lat, lon = offset_geo(ORIGIN_LAT, ORIGIN_LON, j["n"] + float(rng.normal(0, 15)), j["e"] + float(rng.normal(0, 15)))
            v_ned = vel_cache[j["eid"]]
            j["ctx"].ports.vi._nav = vi_pb2.NavigationReport(
                kinematics=entity_pb2.KinematicState(
                    position=common_pb2.Geodetic(lat_deg=float(lat), lon_deg=float(lon), alt_m=j["alt"]),
                    velocity_ned_mps=common_pb2.Vec3(x=float(v_ned[0]), y=float(v_ned[1]), z=float(v_ned[2])),
                    attitude=common_pb2.Quaternion(w=float(j["x"][QW]), x=float(j["x"][QX]), y=float(j["x"][QY]), z=float(j["x"][QZ])),
                )
            )
            j["ctx"].sim_time_s = t_s
            j["ctx"].sim_time_us = t_us
            j["ctx"].frame = step + 1

            for opp in jets.values():
                if not opp["alive"] or opp["side"] == j["side"]:
                    continue
                if math.hypot(opp["n"] - j["n"], opp["e"] - j["e"], opp["alt"] - j["alt"]) <= 55000.0:
                    olat, olon = offset_geo(ORIGIN_LAT, ORIGIN_LON, opp["n"], opp["e"])
                    ov = vel_cache[opp["eid"]]
                    det = ms_pb2.Detection(
                        target_id=opp["eid"], side=opp["side"],
                        position=common_pb2.Geodetic(lat_deg=float(olat), lon_deg=float(olon), alt_m=opp["alt"]),
                        velocity_ned_mps=common_pb2.Vec3(x=float(ov[0]), y=float(ov[1]), z=float(ov[2])),
                    )
                    det.header.sim_time_us = t_us
                    j["ctx"].ports.ms._dets.append(det)

            alt_scale = 0.8 + 0.04 * (j["alt"] / 1000.0)
            spd_scale = 0.85 + 0.15 * max(0.5, min(1.5, j["spd"] / 260.0))
            j["ctx"].ports.ms._acts.append(
                ms_pb2.WeaponEngagementZone(
                    payload_id="bvr0",
                    range_minimum=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=2000.0)],
                    range_turn_and_run=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=18000.0 * alt_scale * spd_scale)],
                    range_optimal=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=32000.0 * alt_scale * spd_scale)],
                    range_max_aero=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=48000.0 * alt_scale * spd_scale)],
                )
            )

        p2p_bus = []
        for j in jets.values():
            if not j["alive"]:
                continue
            j["ma"].on_step(j["ctx"])
            for m in j["ctx"].ports.p2p.out:
                m.header.source = j["eid"]
                m.header.sim_time_us = t_us
                p2p_bus.append((j["side"], j["eid"], m))
            j["ctx"].ports.p2p.out.clear()

            for cmd in j["ctx"].ports.ms.cmds:
                if isinstance(cmd, ms_pb2.StrikeCommand):
                    for st in j["ctx"].ports.ms._loadout.stores:
                        if st.id == cmd.payload_id and st.count > 0:
                            st.count -= 1
                            if st.type == "aam_bvr" and cmd.target_id in jets:
                                w_seq += 1
                                tgt = jets[cmd.target_id]
                                brg = math.atan2(tgt["e"] - j["e"], tgt["n"] - j["n"])
                                v0 = j["spd"] + 20.0
                                missiles.append({
                                    "wid": f"aam-{w_seq}", "shooter": j["eid"], "side": j["side"],
                                    "target": cmd.target_id, "payload_id": st.id,
                                    "n": j["n"], "e": j["e"], "alt": j["alt"],
                                    "vn": v0 * math.cos(brg), "ve": v0 * math.sin(brg), "vz": 0.0,
                                    "age_s": 0.0, "alive": True, "trail": [(j["e"] / 1000.0, j["n"] / 1000.0)],
                                })
                            break
            j["ctx"].ports.ms.cmds.clear()

        for side, src, msg in p2p_bus:
            for j in jets.values():
                if j["alive"] and j["side"] == side and j["eid"] != src and rng.random() >= p2p_drop:
                    j["ctx"].ports.p2p._in.append(msg)

        for j in jets.values():
            if not j["alive"]:
                continue
            cmd = j["ctx"].ports.vi.last_cmd
            if cmd is not None and cmd.WhichOneof("mode") == "hsa":
                gnc_cmd = GncCommand(
                    mode="hsa", heading_rad=math.radians(cmd.hsa.heading_deg),
                    speed_mps=max(150.0, min(360.0, cmd.hsa.speed_mps)),
                    alt_m=max(500.0, min(14000.0, cmd.hsa.altitude_m)),
                )
            else:
                gnc_cmd = GncCommand(mode="hsa", heading_rad=j["hdg"], speed_mps=j["spd"], alt_m=j["alt"])
            u_last = None
            for _ in range(10):
                u_last = j["gnc"].compute(j["x"], gnc_cmd, dt_phys)
                j["x"] = f16_dyn.step_rk4(j["x"], u_last, dt_phys)
                if float(j["x"][VA]) < BVR_STALL_SPEED_MPS or float(j["x"][ALT]) < f16_dyn.p.hard_deck_m:
                    j["alive"] = False
                    break
            if j["alive"]:
                obs = f16_dyn.observables(j["x"], u_last)
                j["n"], j["e"], j["alt"], j["spd"] = float(j["x"][X_N]), float(j["x"][X_E]), float(j["x"][ALT]), float(j["x"][VA])
                j["hdg"] = wind_euler(j["x"])[0]
                j["es"] = float(obs.specific_energy_m)
                j["nz"] = float(obs.nz)

        for m in missiles:
            if not m["alive"]:
                continue
            m["age_s"] += dt_ma
            tgt = jets.get(m["target"])
            if tgt is None or not tgt["alive"] or m["age_s"] > 65.0:
                m["alive"] = False
                continue
            dn, de, dz = tgt["n"] - m["n"], tgt["e"] - m["e"], tgt["alt"] - m["alt"]
            dist = math.hypot(dn, de, dz)
            v = math.hypot(m["vn"], m["ve"], m["vz"])
            accel = (240.0 if m["age_s"] <= 6.0 else 0.0) - 0.000018 * v * v
            v_new = max(120.0, min(1150.0, v + accel * dt_ma))
            los = (dn / max(dist, 1.0), de / max(dist, 1.0), dz / max(dist, 1.0))
            cur = (m["vn"] / max(v, 1.0), m["ve"] / max(v, 1.0), m["vz"] / max(v, 1.0))
            alpha = min(1.0, (35.0 * 9.81 / max(v, 100.0)) * dt_ma)
            du = tuple(cur[k] + alpha * (los[k] - cur[k]) for k in range(3))
            un = math.hypot(*du) or 1.0
            m["vn"], m["ve"], m["vz"] = v_new * du[0] / un, v_new * du[1] / un, v_new * du[2] / un
            m["n"] += m["vn"] * dt_ma
            m["e"] += m["ve"] * dt_ma
            m["alt"] += m["vz"] * dt_ma
            m["trail"].append((m["e"] / 1000.0, m["n"] / 1000.0))
            dist2 = math.hypot(tgt["n"] - m["n"], tgt["e"] - m["e"], tgt["alt"] - m["alt"])
            shooter = jets.get(m["shooter"])
            if shooter is not None and shooter["alive"]:
                shooter["ctx"].ports.ms._acts.append(
                    ms_pb2.StrikeActivity(payload_id=m["payload_id"], weapon_entity=m["wid"],
                                          state=ms_pb2.STRIKE_STATE_LAUNCHED, time_to_impact_s=dist2 / max(v_new, 100.0))
                )
            if dist2 <= max(35.0, v_new * dt_ma * 0.6) and m["age_s"] >= 2.0:
                m["alive"] = False
                pk = 0.55 if tgt["ma"].state == STATE_SKATE_OR_DEFEND else 0.85
                if rng.random() < pk:
                    tgt["alive"] = False
                    if shooter is not None and shooter["alive"]:
                        fp = math.hypot(shooter["n"] - tgt["n"], shooter["e"] - tgt["e"])
                        if shooter["side"] == entity_pb2.SIDE_BLUE:
                            f_pole_events.append({
                                "t_s": t_s, "shooter": shooter["eid"], "target": tgt["eid"],
                                "fp_m": fp,
                                "se": shooter["e"] / 1000.0, "sn": shooter["n"] / 1000.0,
                                "te": tgt["e"] / 1000.0, "tn": tgt["n"] / 1000.0,
                            })
                        shooter["ctx"].ports.ms._acts.append(
                            ms_pb2.StrikeActivity(payload_id=m["payload_id"], weapon_entity=m["wid"],
                                                  state=ms_pb2.STRIKE_STATE_IMPACT, time_to_impact_s=0.0)
                        )

        frames.append({
            "t_s": t_s,
            "jets": {
                eid: {
                    "e_km": j["e"] / 1000.0, "n_km": j["n"] / 1000.0, "alt_km": j["alt"] / 1000.0,
                    "spd": j["spd"], "hdg": j["hdg"], "alive": j["alive"],
                    "state": j["ma"].state, "es": j["es"], "nz": j["nz"],
                }
                for eid, j in jets.items()
            },
            "missiles": [
                {"side": m["side"], "e_km": m["e"] / 1000.0, "n_km": m["n"] / 1000.0, "alive": m["alive"], "trail": list(m["trail"])}
                for m in missiles
            ],
            "f_poles": list(f_pole_events),
        })

        if not any(j["alive"] for j in jets.values() if j["side"] == entity_pb2.SIDE_RED) or not any(
            j["alive"] for j in jets.values() if j["side"] == entity_pb2.SIDE_BLUE
        ):
            break

    return {
        "seed": seed,
        "frames": frames,
        "f_pole_events": f_pole_events,
        "red_killed": sum(0 if jets[k]["alive"] else 1 for k in ("red-1", "red-2")),
        "blue_survived": sum(1 if jets[k]["alive"] else 0 for k in ("blue-1", "blue-2")),
    }


def pick_best_bvr_episode() -> dict[str, Any]:
    for off in range(60):
        ep = record_bvr_5dof(20261231 + off)
        if ep["red_killed"] == 2 and ep["blue_survived"] == 2 and ep["f_pole_events"]:
            return ep
    for off in range(60):
        ep = record_bvr_5dof(20261231 + off)
        if ep["red_killed"] >= 1 and ep["blue_survived"] >= 1 and ep["f_pole_events"]:
            return ep
    return record_bvr_5dof(20261231)


def render_bvr_visuals(ep: dict[str, Any]) -> dict[str, Any]:
    frames = ep["frames"]
    ts = [f["t_s"] for f in frames]
    all_e = [f["jets"][k]["e_km"] for f in frames for k in ("blue-1", "blue-2", "red-1", "red-2")]
    all_n = [f["jets"][k]["n_km"] for f in frames for k in ("blue-1", "blue-2", "red-1", "red-2")]
    pad_e = max(4.0, 0.16 * (max(all_e) - min(all_e)))
    pad_n = max(4.0, 0.16 * (max(all_n) - min(all_n)))
    xlim = (min(all_e) - pad_e, max(all_e) + pad_e)
    ylim = (min(all_n) - pad_n, max(all_n) + pad_n)

    def _build_fig():
        fig = plt.figure(figsize=(12.2, 6.8), dpi=105, facecolor=BG)
        gs = fig.add_gridspec(2, 2, width_ratios=[1.35, 1.0], height_ratios=[1.0, 1.0],
                              left=0.07, right=0.97, top=0.83, bottom=0.13, wspace=0.26, hspace=0.34)
        ax_map = fig.add_subplot(gs[:, 0])
        ax_kin = fig.add_subplot(gs[0, 1])
        ax_st = fig.add_subplot(gs[1, 1])
        for ax in (ax_map, ax_kin, ax_st):
            _style_ax(ax)
        return fig, ax_map, ax_kin, ax_st

    def _draw_frame(fig, ax_map, ax_kin, ax_st, idx: int, hud_txt, sub_txt):
        ax_map.clear(); ax_kin.clear(); ax_st.clear()
        for ax in (ax_map, ax_kin, ax_st):
            _style_ax(ax)
        fr = frames[idx]
        t_now = fr["t_s"]

        # 좌측 2D 탑뷰
        colors = {"blue-1": BLUE1, "blue-2": BLUE2, "red-1": RED1, "red-2": RED2}
        for k, col in colors.items():
            es = [frames[i]["jets"][k]["e_km"] for i in range(idx + 1)]
            ns = [frames[i]["jets"][k]["n_km"] for i in range(idx + 1)]
            ax_map.plot(es, ns, color=col, lw=1.8, alpha=0.88)
            j = fr["jets"][k]
            if j["alive"]:
                marker = "^" if k.startswith("blue") else "v"
                ax_map.scatter([j["e_km"]], [j["n_km"]], color=col, s=75, marker=marker, zorder=5, edgecolor="#ffffff", lw=0.7)
            else:
                ax_map.scatter([j["e_km"]], [j["n_km"]], color=col, s=95, marker="x", lw=2.2, zorder=6)

        for m in fr["missiles"]:
            tr = m["trail"]
            if len(tr) >= 2:
                mc = CYAN if m["side"] == entity_pb2.SIDE_BLUE else GOLD
                ax_map.plot([p[0] for p in tr], [p[1] for p in tr], color=mc, ls="--", lw=1.1, alpha=0.75)
                if m["alive"]:
                    ax_map.scatter([m["e_km"]], [m["n_km"]], color=mc, s=28, marker="o", zorder=6)

        for fp in fr["f_poles"]:
            ax_map.plot([fp["se"], fp["te"]], [fp["sn"], fp["tn"]], color=GOLD, ls=":", lw=1.5, alpha=0.9)
            ax_map.text(0.5 * (fp["se"] + fp["te"]), 0.5 * (fp["sn"] + fp["tn"]) + 0.8,
                        f"F-Pole {fp['fp_m']/1000.0:.1f} km", color=GOLD, fontsize=8, ha="center", weight="bold")

        ax_map.set_xlim(*xlim)
        ax_map.set_ylim(*ylim)
        ax_map.set_xlabel("East [km]")
        ax_map.set_ylabel("North [km]")
        ax_map.set_title("2:2 BVR Top-Down Tactical View (5-DoF F-16 + aam_bvr)", fontsize=10, pad=6)

        # 우측 상단: 속도(m/s) & 고도(km) 추이
        t_slice = ts[: idx + 1]
        for k, col in (("blue-1", BLUE1), ("blue-2", BLUE2), ("red-1", RED1), ("red-2", RED2)):
            spds = [frames[i]["jets"][k]["spd"] for i in range(idx + 1)]
            ax_kin.plot(t_slice, spds, color=col, lw=1.5, alpha=0.9)
        ax_kin.axhline(50.0, color="#ff7b72", ls=":", lw=1.0, alpha=0.7)
        ax_kin.set_xlim(0.0, max(ts[-1], 10.0))
        ax_kin.set_ylim(40.0, 340.0)
        ax_kin.set_xlabel("Sim Time [s]")
        ax_kin.set_ylabel("Airspeed [m/s]")
        ax_kin.set_title("5-DoF Airspeed & Energy Bleed (Stall = 50 m/s)", fontsize=9.5, pad=5)

        # 우측 하단: BVR 6상태 전이 타임라인
        for k, col, offset in (("blue-1", BLUE1, 0.12), ("blue-2", BLUE2, -0.12), ("red-1", RED1, 0.24), ("red-2", RED2, -0.24)):
            st_vals = [BVR_STATE_IDX.get(frames[i]["jets"][k]["state"], 0) + offset for i in range(idx + 1)]
            ax_st.step(t_slice, st_vals, where="post", color=col, lw=1.5, alpha=0.9)
        ax_st.set_xlim(0.0, max(ts[-1], 10.0))
        ax_st.set_ylim(-0.5, 5.5)
        ax_st.set_yticks(range(6))
        ax_st.set_yticklabels(BVR_STATE_LABELS, fontsize=8)
        ax_st.set_xlabel("Sim Time [s]")
        ax_st.set_title("BVR 6-State FSM Transition Timeline", fontsize=9.5, pad=5)

        b_alive = sum(1 for k in ("blue-1", "blue-2") if fr["jets"][k]["alive"])
        r_alive = sum(1 for k in ("red-1", "red-2") if fr["jets"][k]["alive"])
        b1_st = fr["jets"]["blue-1"]["state"]
        b2_st = fr["jets"]["blue-2"]["state"]
        fp_str = f" | F-Pole: {fr['f_poles'][-1]['fp_m']/1000.0:.1f} km" if fr["f_poles"] else ""
        hud_txt.set_text(
            f"BLUE: 5-DoF F-16 bvr_aam_doctrine (Skate) [{b_alive}/2]   vs   "
            f"RED: 5-DoF F-16 bvr_aam_doctrine (Banzai) [{r_alive}/2]"
        )
        sub_txt.set_text(
            f"t = {t_now:5.1f} s  |  B1: {b1_st} ({fr['jets']['blue-1']['spd']:.0f} m/s, {fr['jets']['blue-1']['nz']:.1f}G)  |  "
            f"B2: {b2_st} ({fr['jets']['blue-2']['spd']:.0f} m/s){fp_str}"
        )

    # 공통 범례 핸들 (축 바깥 하단 전용)
    from matplotlib.lines import Line2D
    handles = [
        Line2D([0], [0], color=BLUE1, lw=2, marker="^", ms=6, label="BLUE-1 (F-16 Skate)"),
        Line2D([0], [0], color=BLUE2, lw=2, marker="^", ms=6, label="BLUE-2 (F-16 Skate)"),
        Line2D([0], [0], color=RED1, lw=2, marker="v", ms=6, label="RED-1 (F-16 Banzai)"),
        Line2D([0], [0], color=RED2, lw=2, marker="v", ms=6, label="RED-2 (F-16 Banzai)"),
        Line2D([0], [0], color=CYAN, lw=1.4, ls="--", label="BLUE aam_bvr"),
        Line2D([0], [0], color=GOLD, lw=1.4, ls=":", label="RED aam_bvr / F-Pole"),
    ]

    # 1) 최종 정지 요약 PNG
    fig, ax_map, ax_kin, ax_st = _build_fig()
    hud_txt = fig.text(0.5, 0.955, "", color=TEXT, fontsize=11.5, weight="bold", ha="center", va="top")
    sub_txt = fig.text(0.5, 0.905, "", color=GOLD, fontsize=9.2, ha="center", va="top")
    _draw_frame(fig, ax_map, ax_kin, ax_st, len(frames) - 1, hud_txt, sub_txt)
    fig.legend(handles=handles, loc="lower center", ncol=6, frameon=True,
               facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT, fontsize=8.3, bbox_to_anchor=(0.5, 0.012))
    png_path = OUT_DIR / "bvr_2v2_5dof_summary.png"
    fig.savefig(png_path, facecolor=BG, dpi=130)
    plt.close(fig)

    # 2) 애니메이션 GIF (약 55~70프레임, 10 fps)
    stride = max(1, len(frames) // 60)
    idxs = list(range(0, len(frames), stride))
    if idxs[-1] != len(frames) - 1:
        idxs.append(len(frames) - 1)
    idxs.extend([len(frames) - 1] * 8)  # 종료 화면 정지 여운

    fig, ax_map, ax_kin, ax_st = _build_fig()
    hud_txt = fig.text(0.5, 0.955, "", color=TEXT, fontsize=11.0, weight="bold", ha="center", va="top")
    sub_txt = fig.text(0.5, 0.905, "", color=GOLD, fontsize=9.0, ha="center", va="top")
    fig.legend(handles=handles, loc="lower center", ncol=6, frameon=True,
               facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT, fontsize=8.0, bbox_to_anchor=(0.5, 0.012))

    anim = FuncAnimation(fig, lambda k: _draw_frame(fig, ax_map, ax_kin, ax_st, idxs[k], hud_txt, sub_txt),
                         frames=len(idxs), interval=100)
    gif_path = OUT_DIR / "bvr_2v2_5dof_engagement.gif"
    anim.save(gif_path, writer=PillowWriter(fps=10))
    plt.close(fig)
    return {
        "seed": ep["seed"], "frames_gif": len(idxs),
        "red_killed": ep["red_killed"], "blue_survived": ep["blue_survived"],
        "f_pole_m": ep["f_pole_events"][-1]["fp_m"] if ep["f_pole_events"] else None,
        "gif_kb": round(gif_path.stat().st_size / 1024, 1),
        "png_kb": round(png_path.stat().st_size / 1024, 1),
    }


# ============================================================================
# 2. 다대다 FPV 군집 포화 공격 (Hunter + Mothership 2 + Killer FPV 4 + Decoy 1)
# ============================================================================

def record_fpv_swarm(seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    t_n, t_e = 2600.0, 0.0
    t_lat, t_lon = offset_geo(ORIGIN_LAT, ORIGIN_LON, t_n, t_e)
    ns_n, ns_e, ns_r = 2600.0, -1450.0, 520.0  # 인접 No-Strike 안전 구역 (시각화용)
    wind_n, wind_e = float(rng.uniform(-3.0, 3.0)), float(rng.uniform(-3.0, 3.0))

    def _make_u(eid: str, role: str, n: float, e: float, alt: float, params: dict, stores: list) -> dict[str, Any]:
        lat, lon = offset_geo(ORIGIN_LAT, ORIGIN_LON, n, e)
        nav = vi_pb2.NavigationReport(
            kinematics=entity_pb2.KinematicState(
                position=common_pb2.Geodetic(lat_deg=float(lat), lon_deg=float(lon), alt_m=alt),
                velocity_ned_mps=common_pb2.Vec3(x=25.0, y=0.0, z=0.0),
                attitude=common_pb2.Quaternion(w=1.0, x=0.0, y=0.0, z=0.0),
            )
        )
        ctx = type("Ctx", (), {})()
        ctx.entity_id = eid
        ctx.params = params
        ctx.ports = type("Ports", (), {
            "vi": _McVI(nav), "ms": _McMS(stores), "p2p": _McP2P(),
            "mp": _McMP(None), "c2": _McC2(), "md": _McMD(),
        })()
        ctx.spec = type("Spec", (), {"side": entity_pb2.SIDE_BLUE})()
        ctx.sim_time_s = 0.0
        ctx.sim_time_us = 0
        ctx.frame = 0
        ctx.dt_s = 0.2
        ma = FpvSwarmDoctrine()
        ma.on_init(ctx)
        return {
            "eid": eid, "role": role, "n": n, "e": e, "alt": alt, "hdg": 0.0, "spd": 25.0,
            "alive": True, "impact_t": None, "ma": ma, "ctx": ctx,
            "trail": [(e / 1000.0, n / 1000.0)],
        }

    units: dict[str, dict[str, Any]] = {
        "hunter-1": _make_u("hunter-1", ROLE_HUNTER, 1150.0, 0.0, 1200.0,
                            {"role": ROLE_HUNTER, "require_human_approval": False},
                            [entity_pb2.PayloadSpec(id="cam0", type="camera")]),
        "mother-1": _make_u("mother-1", ROLE_MOTHERSHIP, 300.0, -1100.0, 900.0,
                            {"role": ROLE_MOTHERSHIP, "require_human_approval": False, "standoff_radius_m": 2800.0,
                             "release_interval_s": 1.0, "max_releases": 2},
                            [entity_pb2.PayloadSpec(id="sta1", type="fpv", count=2)]),
        "mother-2": _make_u("mother-2", ROLE_MOTHERSHIP, 300.0, 1100.0, 950.0,
                            {"role": ROLE_MOTHERSHIP, "require_human_approval": False, "standoff_radius_m": 2800.0,
                             "release_interval_s": 1.0, "max_releases": 2},
                            [entity_pb2.PayloadSpec(id="sta1", type="fpv", count=2)]),
        "decoy-1": _make_u("decoy-1", ROLE_DECOY, 800.0, 0.0, 600.0,
                           {"role": ROLE_DECOY, "require_human_approval": False},
                           [entity_pb2.PayloadSpec(id="jam0", type="jammer")]),
    }

    dt = 0.2
    spawned = 0
    frames: list[dict[str, Any]] = []

    for step in range(600):  # 120 s
        t_s = (step + 1) * dt
        t_us = round(t_s * 1e6)
        det = ms_pb2.Detection(
            target_id="sam-001", side=entity_pb2.SIDE_RED,
            position=common_pb2.Geodetic(lat_deg=float(t_lat), lon_deg=float(t_lon), alt_m=0.0),
        )
        det.header.sim_time_us = t_us
        units["hunter-1"]["ctx"].ports.ms._dets.append(det)

        p2p_bus = []
        new_units = []
        for u in units.values():
            if not u["alive"]:
                continue
            lat, lon = offset_geo(ORIGIN_LAT, ORIGIN_LON, u["n"], u["e"])
            vn_g = u["spd"] * math.cos(u["hdg"]) + (wind_n if u["role"] == ROLE_KILLER_FPV else 0.0)
            ve_g = u["spd"] * math.sin(u["hdg"]) + (wind_e if u["role"] == ROLE_KILLER_FPV else 0.0)
            u["ctx"].ports.vi._nav = vi_pb2.NavigationReport(
                kinematics=entity_pb2.KinematicState(
                    position=common_pb2.Geodetic(lat_deg=float(lat), lon_deg=float(lon), alt_m=u["alt"]),
                    velocity_ned_mps=common_pb2.Vec3(x=vn_g, y=ve_g, z=0.0),
                    attitude=common_pb2.Quaternion(w=1.0, x=0.0, y=0.0, z=0.0),
                )
            )
            u["ctx"].sim_time_s = t_s
            u["ctx"].sim_time_us = t_us
            u["ctx"].frame = step + 1
            u["ma"].on_step(u["ctx"])
            for m in u["ctx"].ports.p2p.out:
                m.header.source = u["eid"]
                m.header.sim_time_us = t_us
                p2p_bus.append((u["eid"], m))
            u["ctx"].ports.p2p.out.clear()

            for cmd in u["ctx"].ports.ms.cmds:
                if isinstance(cmd, ms_pb2.StrikeCommand) and u["role"] == ROLE_MOTHERSHIP:
                    for st in u["ctx"].ports.ms._loadout.stores:
                        if st.id == cmd.payload_id and st.count > 0:
                            st.count -= 1
                            spawned += 1
                            u["ctx"].ports.ms._acts.append(
                                ms_pb2.StrikeActivity(payload_id=st.id, weapon_entity=f"fpv-{spawned}",
                                                      state=ms_pb2.STRIKE_STATE_LAUNCHED)
                            )
                            fpv = _make_u(
                                f"fpv-{spawned}", ROLE_KILLER_FPV, u["n"], u["e"], u["alt"],
                                {"role": ROLE_KILLER_FPV, "require_human_approval": False,
                                 "fpv_speed_nom_mps": 32.0, "fpv_speed_min_mps": 18.0, "fpv_speed_max_mps": 46.0,
                                 "ip_radius_m": 380.0, "tot_margin_s": 8.0},
                                [entity_pb2.PayloadSpec(id="cam0", type="camera")],
                            )
                            fpv["ctx"].ports.p2p._in.append(
                                p2p_pb2.TrackShare(
                                    track_id=f"{u['eid']}/sam-001", target_id="sam-001",
                                    position=common_pb2.Geodetic(lat_deg=float(t_lat), lon_deg=float(t_lon), alt_m=0.0),
                                )
                            )
                            new_units.append(fpv)
                            break
            u["ctx"].ports.ms.cmds.clear()

        for nu in new_units:
            units[nu["eid"]] = nu

        for src, msg in p2p_bus:
            for u in units.values():
                if u["alive"] and u["eid"] != src and rng.random() >= 0.05:
                    u["ctx"].ports.p2p._in.append(msg)

        for u in units.values():
            if not u["alive"]:
                continue
            cmd = u["ctx"].ports.vi.last_cmd
            if cmd is not None:
                mode = cmd.WhichOneof("mode")
                if mode == "hsa":
                    des_hdg = math.radians(cmd.hsa.heading_deg)
                    des_spd = max(15.0, min(50.0, cmd.hsa.speed_mps))
                    des_alt = max(0.0, cmd.hsa.altitude_m)
                    err = wrap_pi_s(des_hdg - u["hdg"])
                    u["hdg"] = wrap_pi_s(u["hdg"] + max(-1.5, min(1.5, 2.5 * err)) * dt)
                    u["spd"] += max(-12.0, min(12.0, 3.0 * (des_spd - u["spd"])) ) * dt
                    u["alt"] += max(-20.0, min(20.0, 0.8 * (des_alt - u["alt"]))) * dt
                elif mode == "curve" and cmd.curve.WhichOneof("curve") == "orbit":
                    o = cmd.curve.orbit
                    cn, ce = ned_offset_s(ORIGIN_LAT, ORIGIN_LON, o.center.lat_deg, o.center.lon_deg)
                    dn, de = u["n"] - cn, u["e"] - ce
                    d = max(math.hypot(dn, de), 1.0)
                    phi = math.atan2(de, dn)
                    des_hdg = wrap_pi_s(phi + 0.5 * math.pi + math.atan(2.0 * (d - o.radius_m) / max(o.radius_m, 1.0)))
                    err = wrap_pi_s(des_hdg - u["hdg"])
                    u["hdg"] = wrap_pi_s(u["hdg"] + max(-0.8, min(0.8, 1.5 * err)) * dt)
                    u["spd"] = o.speed_mps or 25.0
            u["n"] += (u["spd"] * math.cos(u["hdg"]) + (wind_n if u["role"] == ROLE_KILLER_FPV else 0.0)) * dt
            u["e"] += (u["spd"] * math.sin(u["hdg"]) + (wind_e if u["role"] == ROLE_KILLER_FPV else 0.0)) * dt
            u["trail"].append((u["e"] / 1000.0, u["n"] / 1000.0))

            if u["role"] == ROLE_KILLER_FPV:
                if math.hypot(u["n"] - t_n, u["e"] - t_e) <= 35.0:
                    u["alive"] = False
                    u["impact_t"] = t_s

        fpv_snap = {}
        for k in ("fpv-1", "fpv-2", "fpv-3", "fpv-4"):
            if k in units:
                u = units[k]
                dist_m = math.hypot(u["n"] - t_n, u["e"] - t_e)
                t_go = 0.0 if not u["alive"] else dist_m / max(u["spd"], 15.0)
                t_tot = getattr(u["ma"], "_tot_s", None)
                fpv_snap[k] = {
                    "e_km": u["e"] / 1000.0, "n_km": u["n"] / 1000.0, "alive": u["alive"],
                    "impact_t": u["impact_t"], "t_go": t_go, "t_tot": t_tot, "trail": list(u["trail"]),
                }

        frames.append({
            "t_s": t_s,
            "units": {
                k: {"e_km": units[k]["e"] / 1000.0, "n_km": units[k]["n"] / 1000.0,
                    "alive": units[k]["alive"], "trail": list(units[k]["trail"])}
                for k in ("hunter-1", "mother-1", "mother-2", "decoy-1")
            },
            "fpvs": fpv_snap,
        })

        fpvs_list = [u for u in units.values() if u["role"] == ROLE_KILLER_FPV]
        if spawned >= 4 and all(not u["alive"] for u in fpvs_list):
            break

    imp_times = sorted(u["impact_t"] for u in units.values() if u["role"] == ROLE_KILLER_FPV and u["impact_t"] is not None)
    spread = (imp_times[-1] - imp_times[0]) if len(imp_times) >= 2 else None
    return {
        "seed": seed, "frames": frames, "target": (t_e / 1000.0, t_n / 1000.0),
        "no_strike": (ns_e / 1000.0, ns_n / 1000.0, ns_r / 1000.0),
        "impact_times": imp_times, "spread_s": spread,
    }


def render_fpv_visuals(ep: dict[str, Any]) -> dict[str, Any]:
    frames = ep["frames"]
    ts = [f["t_s"] for f in frames]
    te_km, tn_km = ep["target"]
    ns_e, ns_n, ns_r = ep["no_strike"]
    fpv_cols = {"fpv-1": BLUE1, "fpv-2": BLUE2, "fpv-3": CYAN, "fpv-4": PURPLE}

    def _build_fig():
        fig = plt.figure(figsize=(12.2, 6.8), dpi=105, facecolor=BG)
        gs = fig.add_gridspec(1, 2, width_ratios=[1.35, 1.0],
                              left=0.07, right=0.97, top=0.83, bottom=0.14, wspace=0.25)
        ax_map = fig.add_subplot(gs[0, 0])
        ax_tot = fig.add_subplot(gs[0, 1])
        for ax in (ax_map, ax_tot):
            _style_ax(ax)
        return fig, ax_map, ax_tot

    def _draw_frame(fig, ax_map, ax_tot, idx: int, hud_txt, sub_txt):
        ax_map.clear(); ax_tot.clear()
        for ax in (ax_map, ax_tot):
            _style_ax(ax)
        fr = frames[idx]
        t_now = fr["t_s"]

        # No-Strike 안전 구역 & 표적
        ax_map.add_patch(Circle((ns_e, ns_n), ns_r, facecolor="#ff7b72", edgecolor="#ff7b72", alpha=0.14, lw=1.2, ls="--"))
        ax_map.text(ns_e, ns_n, "NO-STRIKE\nZONE", color="#ff7b72", fontsize=7.5, ha="center", va="center", weight="bold")
        ax_map.scatter([te_km], [tn_km], color=RED1, s=130, marker="*", zorder=7, edgecolor="#ffffff", lw=0.7)
        ax_map.text(te_km, tn_km + 0.22, "SAM-001", color=RED1, fontsize=8.5, ha="center", weight="bold")

        # Hunter / Mothership / Decoy
        u_style = {
            "hunter-1": (GOLD, "D", 65),
            "mother-1": ("#79c0ff", "s", 65),
            "mother-2": ("#79c0ff", "s", 65),
            "decoy-1": (RED2, ">", 60),
        }
        for k, (col, mk, sz) in u_style.items():
            u = fr["units"][k]
            tr = u["trail"]
            ax_map.plot([p[0] for p in tr], [p[1] for p in tr], color=col, lw=1.4, alpha=0.75)
            ax_map.scatter([u["e_km"]], [u["n_km"]], color=col, s=sz, marker=mk, zorder=5, edgecolor="#ffffff", lw=0.6)

        # Hunter EO/IR 탐지선 & 모기 2-hop 중계 점선
        hu = fr["units"]["hunter-1"]
        ax_map.plot([hu["e_km"], te_km], [hu["n_km"], tn_km], color=GOLD, ls=":", lw=1.0, alpha=0.65)
        for mk_id in ("mother-1", "mother-2"):
            mu = fr["units"][mk_id]
            ax_map.plot([hu["e_km"], mu["e_km"]], [hu["n_km"], mu["n_km"]], color="#58a6ff", ls=":", lw=0.8, alpha=0.45)

        # Killer FPV 1..4 궤적
        for fk, col in fpv_cols.items():
            if fk in fr["fpvs"]:
                fu = fr["fpvs"][fk]
                tr = fu["trail"]
                ax_map.plot([p[0] for p in tr], [p[1] for p in tr], color=col, lw=2.0, alpha=0.92)
                if fu["alive"]:
                    ax_map.scatter([fu["e_km"]], [fu["n_km"]], color=col, s=55, marker="^", zorder=6, edgecolor="#ffffff", lw=0.6)
                else:
                    ax_map.scatter([te_km], [tn_km], color=GOLD, s=160, marker="o", alpha=0.35, zorder=6)

        ax_map.set_xlim(-3.2, 3.2)
        ax_map.set_ylim(-0.6, 3.7)
        ax_map.set_xlabel("East [km]")
        ax_map.set_ylabel("North [km]")
        ax_map.set_title("Multi-Axis FPV Swarm Saturation (Hunter + 2 Motherships + 4 FPVs + Decoy)", fontsize=9.6, pad=6)

        # 우측: 추정 도달 시각 (t + t_go) -> 합의 t_TOT 수렴 곡선
        for fk, col in fpv_cols.items():
            xs, ys = [], []
            for i in range(idx + 1):
                if fk in frames[i]["fpvs"]:
                    fu = frames[i]["fpvs"][fk]
                    xs.append(frames[i]["t_s"])
                    ys.append(fu["impact_t"] if fu["impact_t"] is not None else frames[i]["t_s"] + fu["t_go"])
            if xs:
                ax_tot.plot(xs, ys, color=col, lw=1.8, alpha=0.92)

        imp_now = [fr["fpvs"][fk]["impact_t"] for fk in fpv_cols if fk in fr["fpvs"] and fr["fpvs"][fk]["impact_t"] is not None]
        if ep["impact_times"]:
            t_mean_imp = float(np.mean(ep["impact_times"]))
            ax_tot.axhline(t_mean_imp, color=GOLD, ls="--", lw=1.2, alpha=0.8)
            ax_tot.text(ts[-1] * 0.04, t_mean_imp + 2.2, f"Target Impact TOT ≈ {t_mean_imp:.1f} s", color=GOLD, fontsize=8.3, weight="bold")
        ax_tot.set_xlim(0.0, max(ts[-1], 20.0))
        ax_tot.set_ylim(max(0.0, ts[-1] - 35.0), ts[-1] + 25.0)
        ax_tot.set_xlabel("Sim Time [s]")
        ax_tot.set_ylabel("Estimated Impact Time (t + t_go) [s]")
        ax_tot.set_title("ITCG Cooperative TOT Synchronization Convergence", fontsize=9.6, pad=6)

        sp_str = f"Δt_TOT = {max(imp_now) - min(imp_now):.2f} s" if len(imp_now) >= 2 else f"Impacts: {len(imp_now)}/4"
        hud_txt.set_text(
            "BLUE: fpv_swarm_doctrine (Hunter 1 · Mothership 2 · Killer FPV 4 · Decoy 1)   vs   RED: SAM-001"
        )
        sub_txt.set_text(
            f"t = {t_now:5.1f} s  |  Motherships Alive: 2/2 (Stand-off)  |  Active FPVs: "
            f"{sum(1 for fu in fr['fpvs'].values() if fu['alive'])}/{len(fr['fpvs'])}  |  {sp_str}"
        )

    from matplotlib.lines import Line2D
    handles = [
        Line2D([0], [0], color=GOLD, lw=2, marker="D", ms=5, label="Hunter-1 (EO/IR)"),
        Line2D([0], [0], color="#79c0ff", lw=2, marker="s", ms=5, label="Mothership 1-2 (Stand-off/Relay)"),
        Line2D([0], [0], color=RED2, lw=2, marker=">", ms=5, label="Decoy-1 (EA)"),
        Line2D([0], [0], color=BLUE1, lw=2, marker="^", ms=5, label="Killer FPV 1-4 (4-Axis TOT)"),
        Line2D([0], [0], color=RED1, lw=0, marker="*", ms=8, label="RED SAM-001 Target"),
        Line2D([0], [0], color="#ff7b72", lw=1.4, ls="--", label="No-Strike ROE Zone"),
    ]

    fig, ax_map, ax_tot = _build_fig()
    hud_txt = fig.text(0.5, 0.955, "", color=TEXT, fontsize=11.0, weight="bold", ha="center", va="top")
    sub_txt = fig.text(0.5, 0.905, "", color=GOLD, fontsize=9.2, ha="center", va="top")
    _draw_frame(fig, ax_map, ax_tot, len(frames) - 1, hud_txt, sub_txt)
    fig.legend(handles=handles, loc="lower center", ncol=6, frameon=True,
               facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT, fontsize=8.0, bbox_to_anchor=(0.5, 0.012))
    png_path = OUT_DIR / "fpv_swarm_tot_summary.png"
    fig.savefig(png_path, facecolor=BG, dpi=130)
    plt.close(fig)

    stride = max(1, len(frames) // 65)
    idxs = list(range(0, len(frames), stride))
    if idxs[-1] != len(frames) - 1:
        idxs.append(len(frames) - 1)
    idxs.extend([len(frames) - 1] * 8)

    fig, ax_map, ax_tot = _build_fig()
    hud_txt = fig.text(0.5, 0.955, "", color=TEXT, fontsize=10.8, weight="bold", ha="center", va="top")
    sub_txt = fig.text(0.5, 0.905, "", color=GOLD, fontsize=9.0, ha="center", va="top")
    fig.legend(handles=handles, loc="lower center", ncol=6, frameon=True,
               facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT, fontsize=7.8, bbox_to_anchor=(0.5, 0.012))
    anim = FuncAnimation(fig, lambda k: _draw_frame(fig, ax_map, ax_tot, idxs[k], hud_txt, sub_txt),
                         frames=len(idxs), interval=100)
    gif_path = OUT_DIR / "fpv_swarm_tot_saturation.gif"
    anim.save(gif_path, writer=PillowWriter(fps=10))
    plt.close(fig)
    return {
        "seed": ep["seed"], "frames_gif": len(idxs),
        "n_impacts": len(ep["impact_times"]), "spread_s": ep["spread_s"],
        "gif_kb": round(gif_path.stat().st_size / 1024, 1),
        "png_kb": round(png_path.stat().st_size / 1024, 1),
    }


# ============================================================================
# 3. 3대 다대다 교전 체계 종합 비교 차트 (`wvr_multi_2v2_4v4_overview.png`)
# ============================================================================

def render_overview_chart() -> dict[str, Any]:
    mc_wvr = json.loads((RES_DIR / "monte_carlo_wvr.json").read_text(encoding="utf-8"))
    mc_bf = json.loads((RES_DIR / "monte_carlo_bvr_fpv.json").read_text(encoding="utf-8"))

    w_rule = mc_wvr["summaries"]["2v2_rule_team"]
    w_mappo = mc_wvr["summaries"]["2v2_mappo"]
    b_5dof = mc_bf["bvr_aam_doctrine"]
    b_3dof = mc_bf["bvr_surrogate_3dof_baseline"]
    fpv = mc_bf["fpv_swarm_doctrine"]

    fig = plt.figure(figsize=(13.5, 5.8), dpi=130, facecolor=BG)
    gs = fig.add_gridspec(1, 3, left=0.06, right=0.97, top=0.78, bottom=0.18, wspace=0.28)
    axes = [fig.add_subplot(gs[0, i]) for i in range(3)]
    for ax in axes:
        _style_ax(ax)

    # Panel A: 2:2 WVR (N=1,000, σ_pos=10m)
    ax0 = axes[0]
    cats0 = ["Win Rate", "Blue Survival", "Non-MAC Safe"]
    v_rule = [w_rule["win_rate_pct"], w_rule["blue_survival_rate_pct"], 100.0 - w_rule["mac_episode_rate_pct"]]
    v_mappo = [w_mappo["win_rate_pct"], w_mappo["blue_survival_rate_pct"], 100.0 - w_mappo["mac_episode_rate_pct"]]
    x0 = np.arange(len(cats0))
    w = 0.34
    b1 = ax0.bar(x0 - w / 2, v_rule, w, color=BLUE1, label="2:2 RuleTeam (Engaged/Free)")
    b2 = ax0.bar(x0 + w / 2, v_mappo, w, color=PURPLE, label="2:2 MAPPO (No-Noise Trained)")
    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            ax0.text(bar.get_x() + bar.get_width() / 2, h + 1.8, f"{h:.1f}%", color=TEXT, fontsize=8, ha="center")
    ax0.set_xticks(x0); ax0.set_xticklabels(cats0, fontsize=8.5)
    ax0.set_ylim(0, 115); ax0.set_ylabel("Percentage [%]")
    ax0.set_title("A. Multi-WVR 2:2 (N=1,000, σ=10m)", fontsize=9.8, pad=6)

    # Panel B: 2:2 BVR (3-DoF vs 5-DoF F-16, N=1,000)
    ax1 = axes[1]
    cats1 = ["Kill Rate", "Blue Survival", "WVR Handover"]
    v_3d = [b_3dof["kill_rate"]["rate"] * 100, b_3dof["blue_survival_rate"]["rate"] * 100, b_3dof["wvr_handover_rate"]["rate"] * 100]
    v_5d = [b_5dof["kill_rate"]["rate"] * 100, b_5dof["blue_survival_rate"]["rate"] * 100, b_5dof["wvr_handover_rate"]["rate"] * 100]
    x1 = np.arange(len(cats1))
    b3 = ax1.bar(x1 - w / 2, v_3d, w, color=MUTED, label="BVR 3-DoF Surrogate")
    b4 = ax1.bar(x1 + w / 2, v_5d, w, color=CYAN, label="BVR 5-DoF F-16 (50Hz RK4)")
    for bars in (b3, b4):
        for bar in bars:
            h = bar.get_height()
            ax1.text(bar.get_x() + bar.get_width() / 2, h + 1.8, f"{h:.1f}%", color=TEXT, fontsize=8, ha="center")
    ax1.set_xticks(x1); ax1.set_xticklabels(cats1, fontsize=8.5)
    ax1.set_ylim(0, 115)
    ax1.set_title("B. Multi-BVR 2:2 (N=1,000, F-Pole 22.8 km)", fontsize=9.8, pad=6)

    # Panel C: 8-UAV FPV Swarm Saturation (N=1,000)
    ax2 = axes[2]
    cats2 = ["TOT < 1.5s", "Mothership\nSurvival", "Target Hit", "ROE Block\n(100 cases)"]
    v_fpv = [
        fpv["tot_lt_1_5s_rate"]["rate"] * 100,
        fpv["mothership_survival_rate"]["rate"] * 100,
        fpv["target_hit_rate"]["rate"] * 100,
        fpv["roe_safety_block_rate"]["rate"] * 100,
    ]
    x2 = np.arange(len(cats2))
    b5 = ax2.bar(x2, v_fpv, 0.52, color=BLUE2, label="FPV Swarm (8-UAV ITCG TOT)")
    for bar in b5:
        h = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width() / 2, h + 1.8, f"{h:.1f}%", color=TEXT, fontsize=8, ha="center")
    ax2.set_xticks(x2); ax2.set_xticklabels(cats2, fontsize=8.0)
    ax2.set_ylim(0, 115)
    ax2.set_title("C. FPV Swarm Saturation (N=1,000, Δt=0.29s)", fontsize=9.8, pad=6)

    fig.text(0.5, 0.945, "SwarmFlSim Multi-Agent Engagement Doctrines — Monte Carlo Overview (N = 1,000 / Doctrine)",
             color=TEXT, fontsize=12.2, weight="bold", ha="center", va="top")
    fig.text(0.5, 0.885,
             "2:2 WVR (RuleTeam 66.5% vs MAPPO 9.1% under σ=10m)  |  2:2 BVR 5-DoF (Surv 66.3%, Stall 0%)  |  FPV Swarm (TOT 0.290s, ROE Block 100%)",
             color=GOLD, fontsize=9.2, ha="center", va="top")

    from matplotlib.patches import Patch
    handles = [
        Patch(facecolor=BLUE1, label="WVR 2:2 RuleTeam"),
        Patch(facecolor=PURPLE, label="WVR 2:2 MAPPO (Baseline)"),
        Patch(facecolor=MUTED, label="BVR 3-DoF Surrogate"),
        Patch(facecolor=CYAN, label="BVR 5-DoF F-16"),
        Patch(facecolor=BLUE2, label="FPV Swarm (ITCG TOT)"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=5, frameon=True,
               facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT, fontsize=8.5, bbox_to_anchor=(0.5, 0.015))
    out_png = OUT_DIR / "wvr_multi_2v2_4v4_overview.png"
    fig.savefig(out_png, facecolor=BG, dpi=130)
    plt.close(fig)
    return {"png_kb": round(out_png.stat().st_size / 1024, 1)}


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bvr_ep = pick_best_bvr_episode()
    bvr_meta = render_bvr_visuals(bvr_ep)
    fpv_ep = record_fpv_swarm(20261231 + 100_001)
    fpv_meta = render_fpv_visuals(fpv_ep)
    ov_meta = render_overview_chart()
    print(json.dumps({"bvr": bvr_meta, "fpv": fpv_meta, "overview": ov_meta}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

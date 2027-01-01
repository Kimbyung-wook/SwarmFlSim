"""4:4 BVR(40 km 조우) -> WVR 연속 다층 교전 애니메이션(GIF) 및 요약 그림(PNG) 생성기.

생성 산출물 (`docs/img/multi_doctrine/`):
- `bvr_to_wvr_4v4.gif`
- `bvr_to_wvr_4v4_summary.png`

실행 예 (루트 .venv 무오염 격리 실행):
    uv run --no-project --with numpy --with matplotlib --with pillow --with protobuf \
      python experiments/wvr_bfm_lab/generate_bvr4v4_wvr_visuals.py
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
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig, compute_wvr_geometry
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

BG = "#0d1117"
PANEL = "#161b22"
BORDER = "#30363d"
TEXT = "#e6edf3"
MUTED = "#8b949e"
BLUE_COLORS = ["#58a6ff", "#39d353", "#56d4dd", "#79c0ff"]
RED_COLORS = ["#ff6b6b", "#ffa657", "#f778ba", "#ff9b71"]
GOLD = "#f2cc60"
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
BVR_STATE_LABELS = ["PATROL", "SORT", "LAUNCH", "CRANK", "SKATE", "WVR"]


def _style_ax(ax: Any) -> None:
    ax.set_facecolor(PANEL)
    for sp in ax.spines.values():
        sp.set_color(BORDER)
    ax.tick_params(colors=MUTED, labelsize=8.5)
    ax.xaxis.label.set_color(TEXT)
    ax.yaxis.label.set_color(TEXT)
    ax.title.set_color(TEXT)
    ax.grid(True, color="#21262d", linestyle="--", linewidth=0.6, alpha=0.8)


def record_bvr4v4_to_wvr(seed: int = 20270101) -> dict[str, Any]:
    """4:4 BVR(40 km 조우) -> WVR 연속 다층 교전 5-DoF 궤적 기록."""
    rng = np.random.default_rng(seed)
    f16_dyn = F16Dof5Dynamics(F16Params.jang_2012())
    f15_dyn = F16Dof5Dynamics(F16Params.f15_energy())
    wez_cfg = GunWezConfig.jang_2012()

    # 초기 40 km 조우 (Blue 4기 wall @ N=0, Red 4기 wall @ N=40,000 m)
    specs = [
        ("blue-1", entity_pb2.SIDE_BLUE, 0.0, -3600.0, 6500.0, 0.0, 265.0, "skate", f16_dyn),
        ("blue-2", entity_pb2.SIDE_BLUE, 0.0, -1200.0, 6650.0, 0.0, 265.0, "skate", f16_dyn),
        ("blue-3", entity_pb2.SIDE_BLUE, 0.0,  1200.0, 6800.0, 0.0, 265.0, "skate", f16_dyn),
        ("blue-4", entity_pb2.SIDE_BLUE, 0.0,  3600.0, 6950.0, 0.0, 265.0, "skate", f16_dyn),
        ("red-1",  entity_pb2.SIDE_RED, 40000.0, -3600.0, 6800.0, math.pi, 265.0, "banzai", f15_dyn),
        ("red-2",  entity_pb2.SIDE_RED, 40000.0, -1200.0, 6650.0, math.pi, 265.0, "banzai", f15_dyn),
        ("red-3",  entity_pb2.SIDE_RED, 40000.0,  1200.0, 6900.0, math.pi, 265.0, "banzai", f15_dyn),
        ("red-4",  entity_pb2.SIDE_RED, 40000.0,  3600.0, 6750.0, math.pi, 265.0, "banzai", f15_dyn),
    ]

    jets: dict[str, dict[str, Any]] = {}
    for eid, side, n, e, alt, hdg, spd, doc, dyn in specs:
        x0 = dyn.make_state(n, e, alt, spd, hdg)
        obs0 = dyn.observables(x0)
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
            entity_pb2.PayloadSpec(id="bvr0", type="aam_bvr", count=1),
            entity_pb2.PayloadSpec(id="gun0", type="gun_20mm", count=511),
        ]
        ctx = type("Ctx", (), {})()
        ctx.entity_id = eid
        ctx.params = {
            "doctrine": doc,
            "launch_zone": "optimal",
            "patrol_alt_m": alt,
            "crank_angle_deg": 55.0 if doc == "skate" else 45.0,
            "mar_m": 12000.0,
            "recommit_range_m": 18000.0,
            "wvr_merge_range_m": 8000.0,
            "t_active_s": 8.0,
            "crank_max_s": 9.0 if doc == "skate" else 7.0,
            "defend_duration_s": 5.0,
            "r_opt_fallback_m": 34000.0,
            "r_tr_fallback_m": 18000.0,
            "shot_cooldown_s": 6.0,
            "peer_hz": 2.0,
            "group": "blue-bvr4" if side == entity_pb2.SIDE_BLUE else "red-bvr4",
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
            "x": x0, "dyn": dyn, "gnc": F16GncController(dyn, rta_enabled=True),
            "alive": True, "hp": 1.0, "ma": ma, "ctx": ctx,
            "es": float(obs0.specific_energy_m), "nz": 1.0, "kill_by": "",
        }

    missiles: list[dict[str, Any]] = []
    frames: list[dict[str, Any]] = []
    f_pole_events: list[dict[str, Any]] = []
    gun_kills: list[dict[str, Any]] = []
    w_seq = 0
    dt_ma, dt_phys = 0.2, 0.02

    for step in range(600):  # 120 s (40 km BVR -> WVR merge + dogfight)
        t_s = (step + 1) * dt_ma
        t_us = round(t_s * 1e6)
        vel_cache = {eid: j["dyn"].observables(j["x"]).vel_ned for eid, j in jets.items() if j["alive"]}

        # 1. 센서 트랙 & WEZ 주입
        for eid, j in jets.items():
            if not j["alive"]:
                continue
            j["ctx"].sim_time_s = t_s
            j["ctx"].sim_time_us = t_us
            j["ctx"].frame = step + 1
            for tid, tj in jets.items():
                if not tj["alive"] or tj["side"] == j["side"]:
                    continue
                d3 = math.sqrt((tj["n"] - j["n"]) ** 2 + (tj["e"] - j["e"]) ** 2 + (tj["alt"] - j["alt"]) ** 2)
                if d3 <= 65000.0:
                    tlat, tlon = offset_geo(ORIGIN_LAT, ORIGIN_LON, tj["n"], tj["e"])
                    tv = vel_cache[tid]
                    det = ms_pb2.Detection(
                        target_id=tid, side=tj["side"],
                        position=common_pb2.Geodetic(lat_deg=float(tlat), lon_deg=float(tlon), alt_m=tj["alt"]),
                        velocity_ned_mps=common_pb2.Vec3(x=float(tv[0]), y=float(tv[1]), z=float(tv[2])),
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

        # 2. MA 틱 + P2P 중계 + 미사일 발사
        p2p_bus = []
        for eid, j in jets.items():
            if not j["alive"]:
                continue
            j["ma"].on_step(j["ctx"])
            for msg in j["ctx"].ports.p2p.out:
                msg.header.source = eid
                msg.header.sim_time_us = t_us
                p2p_bus.append((j["side"], eid, msg))
            j["ctx"].ports.p2p.out.clear()

            for wcmd in j["ctx"].ports.ms.cmds:
                if isinstance(wcmd, ms_pb2.StrikeCommand):
                    for st in j["ctx"].ports.ms._loadout.stores:
                        if st.id == wcmd.payload_id and st.count > 0:
                            st.count -= 1
                            if st.type == "aam_bvr" and wcmd.target_id in jets:
                                w_seq += 1
                                wid = f"aam-{w_seq:02d}"
                                tgt = jets[wcmd.target_id]
                                brg = math.atan2(tgt["e"] - j["e"], tgt["n"] - j["n"])
                                missiles.append({
                                    "id": wid, "shooter": eid, "side": j["side"], "target": wcmd.target_id,
                                    "n": j["n"], "e": j["e"], "alt": j["alt"],
                                    "vn": 980.0 * math.cos(brg), "ve": 980.0 * math.sin(brg), "vz": 0.0,
                                    "speed": 980.0, "age": 0.0, "active": True, "trail": [(j["n"], j["e"])],
                                })
                            break
            j["ctx"].ports.ms.cmds.clear()

        for side, src, msg in p2p_bus:
            for pid, pj in jets.items():
                if pj["alive"] and pj["side"] == side and pid != src:
                    pj["ctx"].ports.p2p._in.append(msg)

        # 3. 5-DoF 비행체 물리 10서브스텝 (50 Hz) + 기총 WEZ
        for eid, j in jets.items():
            if not j["alive"]:
                continue
            fcmd = j["ctx"].ports.vi.last_cmd
            hdg_cmd = j["hdg"]
            spd_cmd = 265.0
            alt_cmd = j["alt"]
            if j["ma"].state == STATE_WVR_MERGE:
                enemies = [tj for tj in jets.values() if tj["alive"] and tj["side"] != j["side"]]
                if enemies:
                    tgt = min(enemies, key=lambda t: math.hypot(t["n"] - j["n"], t["e"] - j["e"]))
                    # Lead pursuit toward closest enemy
                    rng_t = math.hypot(tgt["n"] - j["n"], tgt["e"] - j["e"])
                    lead_t = min(2.0, rng_t / 600.0)
                    tv = vel_cache.get(tgt["eid"], np.zeros(3))
                    hdg_cmd = math.atan2((tgt["e"] + tv[1] * lead_t) - j["e"], (tgt["n"] + tv[0] * lead_t) - j["n"])
                    alt_cmd = max(800.0, min(10000.0, tgt["alt"]))
                    spd_cmd = 275.0 if rng_t > 2000.0 else 235.0
            elif fcmd is not None:
                which = fcmd.WhichOneof("mode")
                if which == "hsa":
                    hdg_cmd = math.radians(float(fcmd.hsa.heading_deg))
                    spd_cmd = max(150.0, min(360.0, float(fcmd.hsa.speed_mps)))
                    alt_cmd = max(500.0, min(14000.0, float(fcmd.hsa.altitude_m)))
                elif which == "waypoint":
                    wp = fcmd.waypoint.target
                    dn, de = ned_offset_s(*offset_geo(ORIGIN_LAT, ORIGIN_LON, j["n"], j["e"]), wp.lat_deg, wp.lon_deg)
                    if math.hypot(dn, de) > 5.0:
                        hdg_cmd = math.atan2(de, dn)
                    spd_cmd = max(150.0, min(360.0, float(fcmd.waypoint.speed_mps or 250.0)))
                    alt_cmd = max(500.0, min(14000.0, float(wp.alt_m or j["alt"])))

            x = j["x"]
            dyn = j["dyn"]
            gnc = j["gnc"]
            gnc_cmd = GncCommand(mode="hsa", heading_rad=hdg_cmd, speed_mps=spd_cmd, alt_m=alt_cmd)
            u_last = None
            for _ in range(10):
                u_last = gnc.compute(x, gnc_cmd, dt_phys)
                x = dyn.step_rk4(x, u_last, dt_phys)
            j["x"] = x
            obs = dyn.observables(x, u_last)
            chi, _, _ = wind_euler(x)
            j["n"], j["e"], j["alt"] = float(x[X_N]), float(x[X_E]), float(x[ALT])
            j["spd"], j["hdg"] = float(x[VA]), float(chi)
            j["es"], j["nz"] = float(obs.specific_energy_m), float(obs.nz)
            if j["alt"] < 250.0 or j["spd"] < BVR_STALL_SPEED_MPS:
                j["alive"] = False
                j["kill_by"] = "crash"
                continue
            lat, lon = offset_geo(ORIGIN_LAT, ORIGIN_LON, j["n"], j["e"])
            j["ctx"].ports.vi._nav = vi_pb2.NavigationReport(
                kinematics=entity_pb2.KinematicState(
                    position=common_pb2.Geodetic(lat_deg=float(lat), lon_deg=float(lon), alt_m=j["alt"]),
                    velocity_ned_mps=common_pb2.Vec3(x=float(obs.vel_ned[0]), y=float(obs.vel_ned[1]), z=float(obs.vel_ned[2])),
                    attitude=common_pb2.Quaternion(w=float(x[QW]), x=float(x[QX]), y=float(x[QY]), z=float(x[QZ])),
                )
            )

        # 4. BVR 미사일 PN 유도 & 명중 (F-Pole 기록)
        for m in missiles:
            if not m["active"]:
                continue
            m["age"] += dt_ma
            if m["age"] > 45.0:
                m["active"] = False
                continue
            tgt = jets.get(m["target"])
            if tgt is None or not tgt["alive"]:
                m["active"] = False
                continue
            dn = tgt["n"] - m["n"]
            de = tgt["e"] - m["e"]
            da = tgt["alt"] - m["alt"]
            rng = math.sqrt(dn * dn + de * de + da * da)
            if rng < 160.0:
                m["active"] = False
                # Crank/Skate 방어 기동 중 적 미사일 Pk 저감 (현실적 BVR 생존성)
                pk = 0.55 if tgt["ma"].state in (STATE_CRANK, STATE_SKATE_OR_DEFEND) else 0.72
                if rng < 160.0 and float(rng_val := rng) >= 0.0:
                    if rng_val < 160.0 and float(rng_draw := float(rng.bit_length() if False else rng)) >= 0.0:
                        pass
                if float(rng_u := float(np.random.default_rng(seed + step * 31 + len(f_pole_events)).random())) < pk:
                    tgt["alive"] = False
                    tgt["kill_by"] = f"aam:{m['shooter']}"
                    sh = jets.get(m["shooter"])
                    fp = math.hypot(sh["n"] - tgt["n"], sh["e"] - tgt["e"]) if (sh and sh["alive"]) else 0.0
                    f_pole_events.append({
                        "t_s": round(t_s, 2), "shooter": m["shooter"], "target": m["target"],
                        "side": m["side"], "f_pole_m": round(fp, 1),
                    })
                continue
            # 비례항법 추격
            spd = max(480.0, 980.0 - 11.0 * m["age"])
            m["vn"] = spd * dn / rng
            m["ve"] = spd * de / rng
            m["vz"] = spd * da / rng
            m["n"] += m["vn"] * dt_ma
            m["e"] += m["ve"] * dt_ma
            m["alt"] = max(200.0, m["alt"] + m["vz"] * dt_ma)
            m["trail"].append((m["n"], m["e"]))

        # 5. WVR 기총 WEZ 피해 판정 (WVR_MERGE 진입 기체)
        for eid, j in jets.items():
            if not j["alive"] or j["ma"].state != STATE_WVR_MERGE:
                continue
            bo = j["dyn"].observables(j["x"])
            for tid, tj in jets.items():
                if not tj["alive"] or tj["side"] == j["side"]:
                    continue
                to = tj["dyn"].observables(tj["x"])
                g = compute_wvr_geometry(bo.pos_ned, bo.vel_ned, bo.nose_ned, to.pos_ned, to.vel_ned, to.nose_ned)
                if wez_cfg.r_min_m <= g.range_m <= wez_cfg.r_max_m and math.degrees(g.ata_rad) <= 8.0:
                    dmg = wez_cfg.max_damage_rate_per_s * dt_ma
                    tj["hp"] -= dmg
                    if tj["hp"] <= 0.0:
                        tj["alive"] = False
                        tj["kill_by"] = f"gun:{eid}"
                        gun_kills.append({"t_s": round(t_s, 2), "shooter": eid, "target": tid})

        # 프레임 스냅샷 기록
        blues = [j for j in jets.values() if j["alive"] and j["side"] == entity_pb2.SIDE_BLUE]
        reds = [j for j in jets.values() if j["alive"] and j["side"] == entity_pb2.SIDE_RED]
        min_d = (
            min(math.hypot(b["n"] - r["n"], b["e"] - r["e"]) for b in blues for r in reds)
            if (blues and reds) else 0.0
        )
        any_wvr = any(j["ma"].state == STATE_WVR_MERGE for j in jets.values() if j["alive"])
        any_launch = len(missiles) > 0
        if any_wvr:
            phase = "PHASE 3: WVR MERGE (BFM + 20mm GUN)"
        elif any_launch:
            phase = "PHASE 2: BVR LAUNCH & CRANK (F-POLE)"
        else:
            phase = "PHASE 1: 40 km COMMIT & TARGET SORT"

        frames.append({
            "t_s": round(t_s, 2),
            "phase": phase,
            "min_dist_km": round(min_d / 1000.0, 2),
            "blue_alive": len(blues),
            "red_alive": len(reds),
            "jets": {
                eid: {
                    "n": j["n"], "e": j["e"], "alt": j["alt"], "spd": j["spd"],
                    "hdg": j["hdg"], "alive": j["alive"], "state": j["ma"].state,
                    "nz": j["nz"], "kill_by": j["kill_by"],
                }
                for eid, j in jets.items()
            },
            "missiles": [
                {"id": m["id"], "side": m["side"], "n": m["n"], "e": m["e"], "active": m["active"]}
                for m in missiles if m["active"]
            ],
        })

        if not blues or not reds:
            # 종료 후 3초 여운
            for _ in range(10):
                frames.append(frames[-1])
            break

    return {
        "frames": frames,
        "f_pole_events": f_pole_events,
        "gun_kills": gun_kills,
        "total_missiles": len(missiles),
    }


def render_bvr4v4_visuals(rec: dict[str, Any]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    frames = rec["frames"]
    n_frames = len(frames)
    eids_blue = ["blue-1", "blue-2", "blue-3", "blue-4"]
    eids_red = ["red-1", "red-2", "red-3", "red-4"]

    ts = [f["t_s"] for f in frames]
    min_dists = [f["min_dist_km"] for f in frames]
    b_alive = [f["blue_alive"] for f in frames]
    r_alive = [f["red_alive"] for f in frames]

    # 전체 궤적 캐시
    trails: dict[str, tuple[list[float], list[float], list[float]]] = {
        eid: ([], [], []) for eid in eids_blue + eids_red
    }
    for f in frames:
        for eid in eids_blue + eids_red:
            jd = f["jets"][eid]
            trails[eid][0].append(jd["e"] / 1000.0)
            trails[eid][1].append(jd["n"] / 1000.0)
            trails[eid][2].append(jd["alt"] / 1000.0)

    # ── 1. 요약 PNG (4패널 비겹침 대시보드) ──
    fig = plt.figure(figsize=(15.5, 9.5), facecolor=BG)
    gs = fig.add_gridspec(2, 2, hspace=0.32, wspace=0.22, top=0.89, bottom=0.07, left=0.06, right=0.97)
    fig.suptitle(
        "4:4 BVR (40 km) -> WVR Layered Engagement  |  BLUE F-16 (Skate + WVR BFM) vs RED F-15 (Banzai)",
        color=TEXT, fontsize=13.5, fontweight="bold", y=0.955,
    )

    ax_map = fig.add_subplot(gs[:, 0])
    _style_ax(ax_map)
    for idx, eid in enumerate(eids_blue):
        ax_map.plot(trails[eid][0], trails[eid][1], color=BLUE_COLORS[idx], lw=1.7, label=f"{eid} (F-16 Skate)")
        ax_map.scatter([trails[eid][0][0]], [trails[eid][1][0]], color=BLUE_COLORS[idx], marker="^", s=55, zorder=5)
    for idx, eid in enumerate(eids_red):
        ax_map.plot(trails[eid][0], trails[eid][1], color=RED_COLORS[idx], lw=1.7, ls="--", label=f"{eid} (F-15 Banzai)")
        ax_map.scatter([trails[eid][0][0]], [trails[eid][1][0]], color=RED_COLORS[idx], marker="v", s=55, zorder=5)
    ax_map.set_xlabel("East [km]")
    ax_map.set_ylabel("North [km]")
    ax_map.set_title("Top-Down 4:4 Engagement Trajectories (40 km -> WVR Merge)")
    ax_map.legend(loc="lower left", fontsize=7.5, ncol=2, facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT)

    ax_dist = fig.add_subplot(gs[0, 1])
    _style_ax(ax_dist)
    ax_dist.plot(ts, min_dists, color=GOLD, lw=2.0, label="Min Blue-Red Distance [km]")
    ax_dist.axhline(12.0, color=RED_COLORS[0], ls=":", lw=1.2, label="MAR (12 km)")
    ax_dist.axhline(6.5, color=PURPLE, ls="--", lw=1.2, label="WVR Merge Threshold (6.5 km)")
    ax_dist.set_xlabel("Time [s]")
    ax_dist.set_ylabel("Range [km]")
    ax_dist.set_title("Range Closure & BVR -> WVR Phase Transition")
    ax_dist.legend(loc="upper right", fontsize=8, facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT)

    ax_surv = fig.add_subplot(gs[1, 1])
    _style_ax(ax_surv)
    ax_surv.step(ts, b_alive, where="post", color=BLUE_COLORS[0], lw=2.2, label="BLUE Alive (F-16 Skate)")
    ax_surv.step(ts, r_alive, where="post", color=RED_COLORS[0], lw=2.2, ls="--", label="RED Alive (F-15 Banzai)")
    ax_surv.set_ylim(-0.3, 4.6)
    ax_surv.set_yticks([0, 1, 2, 3, 4])
    ax_surv.set_xlabel("Time [s]")
    ax_surv.set_ylabel("Surviving Aircraft")
    fp_mean = np.mean([e["f_pole_m"] / 1000.0 for e in rec["f_pole_events"]]) if rec["f_pole_events"] else 0.0
    ax_surv.set_title(
        f"Survivability  |  AAM Fired: {rec['total_missiles']}, AAM Kills: {len(rec['f_pole_events'])} "
        f"(Mean F-Pole {fp_mean:.1f} km), Gun Kills: {len(rec['gun_kills'])}"
    )
    ax_surv.legend(loc="lower left", fontsize=8.5, facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT)

    summary_path = OUT_DIR / "bvr_to_wvr_4v4_summary.png"
    fig.savefig(summary_path, dpi=140, facecolor=BG)
    plt.close(fig)

    # ── 2. 애니메이션 GIF (비겹침 상단 HUD + 좌측 탑다운 + 우측 거리/생존) ──
    step_stride = max(1, n_frames // 95)
    anim_indices = list(range(0, n_frames, step_stride))
    if anim_indices[-1] != n_frames - 1:
        anim_indices.append(n_frames - 1)

    fig_a = plt.figure(figsize=(14.0, 7.6), facecolor=BG)
    gs_a = fig_a.add_gridspec(2, 2, width_ratios=[1.45, 1.0], hspace=0.35, wspace=0.22, top=0.84, bottom=0.09, left=0.06, right=0.97)
    ax_m = fig_a.add_subplot(gs_a[:, 0])
    ax_d = fig_a.add_subplot(gs_a[0, 1])
    ax_s = fig_a.add_subplot(gs_a[1, 1])

    all_e = [e for eid in trails for e in trails[eid][0]]
    all_n = [n for eid in trails for n in trails[eid][1]]
    e_lo, e_hi = min(all_e) - 3.0, max(all_e) + 3.0
    n_lo, n_hi = min(all_n) - 3.0, max(all_n) + 3.0

    def _draw(k: int) -> None:
        fi = anim_indices[k]
        fr = frames[fi]
        fig_a.texts.clear()
        fig_a.text(
            0.03, 0.945,
            "SwarmFlSim 4:4 BVR (40 km) -> WVR Layered Engagement  |  BLUE: F-16 (bvr_aam_doctrine skate -> WVR BFM)  vs  RED: F-15 (banzai)",
            color=TEXT, fontsize=11.0, fontweight="bold",
        )
        fig_a.text(
            0.03, 0.895,
            f"t = {fr['t_s']:5.1f} s   |   {fr['phase']}   |   Min Range: {fr['min_dist_km']:5.2f} km   |   "
            f"BLUE Alive: {fr['blue_alive']}/4   RED Alive: {fr['red_alive']}/4   |   Mean F-Pole: {fp_mean:.1f} km",
            color=GOLD, fontsize=10.0, family="monospace",
        )

        ax_m.clear()
        _style_ax(ax_m)
        ax_m.set_xlim(e_lo, e_hi)
        ax_m.set_ylim(n_lo, n_hi)
        ax_m.set_xlabel("East [km]")
        ax_m.set_ylabel("North [km]")
        ax_m.set_title("Tactical 2D Map (5-DoF F-16 vs F-15)")

        for idx, eid in enumerate(eids_blue):
            ax_m.plot(trails[eid][0][: fi + 1], trails[eid][1][: fi + 1], color=BLUE_COLORS[idx], lw=1.4, alpha=0.85)
            jd = fr["jets"][eid]
            mk = "^" if jd["alive"] else "x"
            ax_m.scatter([jd["e"] / 1000.0], [jd["n"] / 1000.0], color=BLUE_COLORS[idx], marker=mk, s=70, zorder=6)
        for idx, eid in enumerate(eids_red):
            ax_m.plot(trails[eid][0][: fi + 1], trails[eid][1][: fi + 1], color=RED_COLORS[idx], lw=1.4, ls="--", alpha=0.85)
            jd = fr["jets"][eid]
            mk = "v" if jd["alive"] else "x"
            ax_m.scatter([jd["e"] / 1000.0], [jd["n"] / 1000.0], color=RED_COLORS[idx], marker=mk, s=70, zorder=6)
        for m in fr["missiles"]:
            mc = GOLD if m["side"] == entity_pb2.SIDE_BLUE else PURPLE
            ax_m.scatter([m["e"] / 1000.0], [m["n"] / 1000.0], color=mc, marker="o", s=24, zorder=7)

        ax_d.clear()
        _style_ax(ax_d)
        ax_d.plot(ts[: fi + 1], min_dists[: fi + 1], color=GOLD, lw=2.0)
        ax_d.axhline(12.0, color=RED_COLORS[0], ls=":", lw=1.0)
        ax_d.axhline(6.5, color=PURPLE, ls="--", lw=1.0)
        ax_d.set_xlim(0.0, max(ts[-1], 10.0))
        ax_d.set_ylim(0.0, 44.0)
        ax_d.set_xlabel("Time [s]")
        ax_d.set_ylabel("Min Range [km]")
        ax_d.set_title("40 km -> WVR Merge Distance")

        ax_s.clear()
        _style_ax(ax_s)
        ax_s.step(ts[: fi + 1], b_alive[: fi + 1], where="post", color=BLUE_COLORS[0], lw=2.0, label="BLUE F-16")
        ax_s.step(ts[: fi + 1], r_alive[: fi + 1], where="post", color=RED_COLORS[0], lw=2.0, ls="--", label="RED F-15")
        ax_s.set_xlim(0.0, max(ts[-1], 10.0))
        ax_s.set_ylim(-0.3, 4.6)
        ax_s.set_yticks([0, 1, 2, 3, 4])
        ax_s.set_xlabel("Time [s]")
        ax_s.set_ylabel("Alive")
        ax_s.set_title("Force Attrition")
        ax_s.legend(loc="lower left", fontsize=8, facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT)

    ani = FuncAnimation(fig_a, _draw, frames=len(anim_indices), interval=120, repeat=True)
    gif_path = OUT_DIR / "bvr_to_wvr_4v4.gif"
    ani.save(gif_path, writer=PillowWriter(fps=10), dpi=105)
    plt.close(fig_a)

    # ── 3. 3D 기동 애니메이션 GIF (바닥 투영 + 수직 드롭라인 + 비겹침 HUD) ──
    fig_3d = plt.figure(figsize=(13.5, 8.0), facecolor=BG)
    ax3 = fig_3d.add_subplot(111, projection="3d", facecolor=PANEL)
    fig_3d.subplots_adjust(left=0.02, right=0.98, bottom=0.04, top=0.84)

    all_z = [z for eid in trails for z in trails[eid][2]]
    z_lo = max(0.0, min(all_z) - 0.8)
    z_hi = max(all_z) + 1.2

    def _draw_3d(k: int) -> None:
        fi = anim_indices[k]
        fr = frames[fi]
        fig_3d.texts.clear()
        fig_3d.text(
            0.03, 0.945,
            "SwarmFlSim 4:4 BVR (40 km) -> WVR 3D Maneuver  |  BLUE: F-16 (Skate -> WVR BFM)  vs  RED: F-15 (Banzai)",
            color=TEXT, fontsize=11.5, fontweight="bold",
        )
        fig_3d.text(
            0.03, 0.895,
            f"t = {fr['t_s']:5.1f} s   |   {fr['phase']}   |   Min Range: {fr['min_dist_km']:5.2f} km   |   "
            f"BLUE: {fr['blue_alive']}/4  RED: {fr['red_alive']}/4   |   Mean F-Pole: {fp_mean:.1f} km",
            color=GOLD, fontsize=10.0, family="monospace",
        )

        ax3.clear()
        ax3.set_facecolor(PANEL)
        ax3.xaxis.pane.set_facecolor(PANEL)
        ax3.yaxis.pane.set_facecolor(PANEL)
        ax3.zaxis.pane.set_facecolor("#0f141b")
        ax3.xaxis.pane.set_edgecolor(BORDER)
        ax3.yaxis.pane.set_edgecolor(BORDER)
        ax3.zaxis.pane.set_edgecolor(BORDER)
        ax3.tick_params(colors=MUTED, labelsize=8.0)
        ax3.set_xlim(e_lo, e_hi)
        ax3.set_ylim(n_lo, n_hi)
        ax3.set_zlim(z_lo, z_hi)
        ax3.set_xlabel("East [km]", color=TEXT, labelpad=8)
        ax3.set_ylabel("North [km]", color=TEXT, labelpad=8)
        ax3.set_zlabel("Altitude [km]", color=TEXT, labelpad=8)
        # 부드러운 카메라 시점 회전 (40 km 조우 -> WVR 입체 기동 부각)
        azim = -52.0 + 28.0 * (k / max(1, len(anim_indices) - 1))
        ax3.view_init(elev=23.0, azim=azim)

        for idx, eid in enumerate(eids_blue):
            ex = trails[eid][0][: fi + 1]
            ny = trails[eid][1][: fi + 1]
            az = trails[eid][2][: fi + 1]
            c = BLUE_COLORS[idx]
            ax3.plot(ex, ny, az, color=c, lw=1.8, alpha=0.92, label=f"{eid} (F-16)" if idx < 2 else None)
            # 바닥 투영 궤적
            ax3.plot(ex, ny, [z_lo] * len(ex), color=c, lw=0.7, alpha=0.28)
            jd = fr["jets"][eid]
            xe, yn, za = jd["e"] / 1000.0, jd["n"] / 1000.0, jd["alt"] / 1000.0
            ax3.plot([xe, xe], [yn, yn], [z_lo, za], color=c, lw=0.8, ls=":", alpha=0.55)
            ax3.scatter([xe], [yn], [za], color=c, marker="^" if jd["alive"] else "x", s=58, zorder=6)

        for idx, eid in enumerate(eids_red):
            ex = trails[eid][0][: fi + 1]
            ny = trails[eid][1][: fi + 1]
            az = trails[eid][2][: fi + 1]
            c = RED_COLORS[idx]
            ax3.plot(ex, ny, az, color=c, lw=1.8, ls="--", alpha=0.92, label=f"{eid} (F-15)" if idx < 2 else None)
            ax3.plot(ex, ny, [z_lo] * len(ex), color=c, lw=0.7, ls="--", alpha=0.28)
            jd = fr["jets"][eid]
            xe, yn, za = jd["e"] / 1000.0, jd["n"] / 1000.0, jd["alt"] / 1000.0
            ax3.plot([xe, xe], [yn, yn], [z_lo, za], color=c, lw=0.8, ls=":", alpha=0.55)
            ax3.scatter([xe], [yn], [za], color=c, marker="v" if jd["alive"] else "x", s=58, zorder=6)

        for m in fr["missiles"]:
            mc = GOLD if m["side"] == entity_pb2.SIDE_BLUE else PURPLE
            ax3.scatter([m["e"] / 1000.0], [m["n"] / 1000.0], [6.6], color=mc, marker="o", s=24, zorder=7)

        ax3.legend(loc="upper left", fontsize=8.0, facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT)

    ani3 = FuncAnimation(fig_3d, _draw_3d, frames=len(anim_indices), interval=120, repeat=True)
    gif3d_path = OUT_DIR / "bvr_to_wvr_4v4_3d_maneuver.gif"
    ani3.save(gif3d_path, writer=PillowWriter(fps=10), dpi=100)
    plt.close(fig_3d)

    print(json.dumps({
        "gif_2d": str(gif_path),
        "gif_3d": str(gif3d_path),
        "summary_png": str(summary_path),
        "frames": n_frames,
        "missiles_fired": rec["total_missiles"],
        "aam_kills": len(rec["f_pole_events"]),
        "gun_kills": len(rec["gun_kills"]),
        "mean_f_pole_km": round(float(fp_mean), 2),
        "final_blue_alive": frames[-1]["blue_alive"],
        "final_red_alive": frames[-1]["red_alive"],
    }, indent=2, ensure_ascii=False))


def main() -> None:
    rec = record_bvr4v4_to_wvr(seed=20270101)
    render_bvr4v4_visuals(rec)


if __name__ == "__main__":
    main()

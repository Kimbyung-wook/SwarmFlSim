"""BVR (`bvr_aam_doctrine`) + FPV 군집 (`fpv_swarm_doctrine`) 몬테카를로 N=1,000회 병렬 검증.

실제 `BvrAamDoctrine` (IMP-AGT-096) 및 `FpvSwarmDoctrine` (IMP-AGT-097) MA 클래스를
L1 포트 스텁으로 직접 구동하며 `ProcessPoolExecutor` 병렬 실행·마스터 시드 고정으로
표본 평균·표준편차·95% 신뢰구간(Wilson / 정규)·전반 500 vs 후반 500 수렴성을 산출한다.

실행 예:
    .venv\\Scripts\\python.exe experiments/wvr_bfm_lab/run_monte_carlo_doctrine.py --n 1000
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

# 멀티프로세스 병렬 실행 시 OpenBLAS/MKL 스레드 과구독 방지
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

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

from swarm.v1 import c2_pb2, common_pb2, entity_pb2, mp_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_api.geo import ned_offset_s, offset_geo, wrap_pi_s
from swarm_algorithms.bvr_aam_doctrine import (
    STATE_CRANK,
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

OUT_PATH = ROOT / "experiments" / "wvr_bfm_lab" / "results" / "monte_carlo_bvr_fpv.json"
ORIGIN_LAT, ORIGIN_LON = 37.50, 128.45
BVR_STALL_SPEED_MPS = 50.0


# ---- 통계 헬퍼 ----

def wilson_ci95(k: int, n: int) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 0.0
    z = 1.959963984540054
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n))
    return max(0.0, center - half), min(1.0, center + half)


def mean_std_ci95(vals: list[float]) -> dict[str, float]:
    if not vals:
        return {"n": 0, "mean": 0.0, "std": 0.0, "ci95_lo": 0.0, "ci95_hi": 0.0}
    arr = np.asarray(vals, dtype=float)
    n = len(arr)
    m = float(np.mean(arr))
    s = float(np.std(arr, ddof=1)) if n > 1 else 0.0
    half = 1.959963984540054 * s / math.sqrt(n) if n > 1 else 0.0
    return {"n": n, "mean": m, "std": s, "ci95_lo": m - half, "ci95_hi": m + half}


# ---- 경량 L1 포트 스텁 ----

class _McVI:
    def __init__(self, nav: vi_pb2.NavigationReport) -> None:
        self._nav = nav
        self.last_cmd: vi_pb2.FlightCommand | None = None

    def nav(self) -> vi_pb2.NavigationReport:
        return self._nav

    def command(self, cmd: vi_pb2.FlightCommand) -> None:
        self.last_cmd = cmd


class _McMS:
    def __init__(self, stores: list[entity_pb2.PayloadSpec]) -> None:
        self._loadout = ms_pb2.StoreLoadout(stores=stores)
        self._dets: list[ms_pb2.Detection] = []
        self._acts: list[object] = []
        self.cmds: list[object] = []

    def loadout(self) -> ms_pb2.StoreLoadout:
        return self._loadout

    def detections(self) -> list[ms_pb2.Detection]:
        out = list(self._dets)
        self._dets.clear()
        return out

    def activities(self) -> list[object]:
        out = list(self._acts)
        self._acts.clear()
        return out

    def command(self, msg: object) -> None:
        self.cmds.append(msg)


class _McP2P:
    def __init__(self) -> None:
        self._in: list[object] = []
        self.out: list[object] = []

    def inbox(self) -> list[object]:
        out = list(self._in)
        self._in.clear()
        return out

    def send(self, msg: object, to: list[str] | None = None) -> None:
        self.out.append(msg)


class _McC2:
    def __init__(self) -> None:
        self._in: list[object] = []
        self.out: list[object] = []

    def inbox(self) -> list[object]:
        out = list(self._in)
        self._in.clear()
        return out

    def send(self, msg: object) -> None:
        self.out.append(msg)


class _McMP:
    def __init__(self, criteria: mp_pb2.EngagementCriteria | None = None) -> None:
        self._criteria = criteria

    def mission_plan(self):
        return None

    def engagement_criteria(self):
        return self._criteria


class _McMD:
    def __init__(self) -> None:
        self.records: list[tuple[str, object]] = []

    def record(self, name: str, value: object) -> None:
        self.records.append((name, value))


# ---- 트랙 1: BVR (`bvr_aam_doctrine`) 5-DoF F-16 1회 시뮬레이션 ----

@dataclass
class _BvrJet:
    eid: str
    side: int
    n: float
    e: float
    alt: float
    hdg: float
    spd: float
    dyn: F16Dof5Dynamics
    gnc: F16GncController
    x: np.ndarray
    init_energy_m: float
    min_energy_m: float
    min_speed_mps: float
    max_g: float = 1.0
    alive: bool = True
    stalled: bool = False
    hard_deck: bool = False
    ma: BvrAamDoctrine = field(default_factory=BvrAamDoctrine)
    ctx: Any = None
    saw_crank: bool = False
    saw_defend: bool = False
    saw_wvr: bool = False


@dataclass
class _BvrMissile:
    wid: str
    shooter: str
    side: int
    target: str
    payload_id: str
    n: float
    e: float
    alt: float
    vn: float
    ve: float
    vz: float
    age_s: float = 0.0
    alive: bool = True


def _run_bvr_trial(seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    init_sep = float(rng.uniform(20000.0, 45000.0))
    az_pert = math.radians(float(rng.uniform(-30.0, 30.0)))
    alt_blue = float(rng.uniform(4500.0, 8500.0))
    alt_red = float(rng.uniform(4500.0, 8500.0))
    spd_blue = 260.0 + float(rng.uniform(-25.0, 25.0))
    spd_red = 260.0 + float(rng.uniform(-25.0, 25.0))
    p2p_drop = float(rng.uniform(0.0, 0.15))

    f16_params = F16Params.jang_2012()
    f16_dyn = F16Dof5Dynamics(f16_params)

    cn, ce = init_sep * math.cos(az_pert), init_sep * math.sin(az_pert)
    specs = [
        ("blue-1", entity_pb2.SIDE_BLUE, 0.0, -2500.0, alt_blue, 0.0, spd_blue, "skate"),
        ("blue-2", entity_pb2.SIDE_BLUE, 0.0, 2500.0, alt_blue + 200.0, 0.0, spd_blue, "skate"),
        ("red-1", entity_pb2.SIDE_RED, cn, ce - 2500.0, alt_red, math.pi, spd_red, "banzai"),
        ("red-2", entity_pb2.SIDE_RED, cn, ce + 2500.0, alt_red + 200.0, math.pi, spd_red, "banzai"),
    ]
    jets: dict[str, _BvrJet] = {}
    for eid, side, n, e, alt, hdg, spd, doc in specs:
        x0 = f16_dyn.make_state(n, e, alt, spd, hdg)
        obs0 = f16_dyn.observables(x0)
        lat, lon = offset_geo(ORIGIN_LAT, ORIGIN_LON, n, e)
        nav = vi_pb2.NavigationReport(
            kinematics=entity_pb2.KinematicState(
                position=common_pb2.Geodetic(lat_deg=float(lat), lon_deg=float(lon), alt_m=alt),
                velocity_ned_mps=common_pb2.Vec3(
                    x=float(obs0.vel_ned[0]), y=float(obs0.vel_ned[1]), z=float(obs0.vel_ned[2])
                ),
                attitude=common_pb2.Quaternion(
                    w=float(x0[QW]), x=float(x0[QX]), y=float(x0[QY]), z=float(x0[QZ])
                ),
            )
        )
        stores = [
            entity_pb2.PayloadSpec(id="cam0", type="camera"),
            entity_pb2.PayloadSpec(id="bvr0", type="aam_bvr", count=4),
            entity_pb2.PayloadSpec(id="gun0", type="gun_20mm", count=511),
        ]
        ctx = SimpleNamespace(
            entity_id=eid,
            params={
                "doctrine": doc,
                "launch_zone": "optimal",
                "patrol_alt_m": alt,
                "crank_angle_deg": 60.0,
                "mar_m": 14000.0,
                "t_active_s": 8.0,
                "r_opt_fallback_m": 34000.0,
                "r_tr_fallback_m": 18000.0,
                "shot_cooldown_s": 8.0,
                "peer_hz": 2.0,
            },
            ports=SimpleNamespace(vi=_McVI(nav), ms=_McMS(stores), p2p=_McP2P(), mp=_McMP(), c2=_McC2(), md=_McMD()),
            spec=SimpleNamespace(side=side),
            sim_time_s=0.0,
            sim_time_us=0,
            frame=0,
            dt_s=0.2,
        )
        ma = BvrAamDoctrine()
        ma.on_init(ctx)
        jets[eid] = _BvrJet(
            eid=eid,
            side=side,
            n=n,
            e=e,
            alt=alt,
            hdg=hdg,
            spd=spd,
            dyn=f16_dyn,
            gnc=F16GncController(f16_dyn, rta_enabled=True),
            x=x0,
            init_energy_m=float(obs0.specific_energy_m),
            min_energy_m=float(obs0.specific_energy_m),
            min_speed_mps=spd,
            ma=ma,
            ctx=ctx,
        )

    missiles: list[_BvrMissile] = []
    f_poles: list[float] = []
    dt_ma = 0.2
    dt_phys = 0.02
    substeps = 10
    w_seq = 0
    nan_any = False

    for step in range(420):  # 84 s (5 Hz MA, 50 Hz 5-DoF F-16 RK4)
        t_s = (step + 1) * dt_ma
        t_us = round(t_s * 1e6)

        # 1) 항법 갱신(잡음 포함) + 탐지·WEZ 주입
        vel_cache = {eid: j.dyn.observables(j.x).vel_ned for eid, j in jets.items() if j.alive}
        for j in jets.values():
            if not j.alive:
                continue
            jn = j.n + float(rng.normal(0.0, 15.0))
            je = j.e + float(rng.normal(0.0, 15.0))
            lat, lon = offset_geo(ORIGIN_LAT, ORIGIN_LON, jn, je)
            v_ned = vel_cache[j.eid]
            vn = float(v_ned[0]) + float(rng.normal(0.0, 1.5))
            ve = float(v_ned[1]) + float(rng.normal(0.0, 1.5))
            vz = float(v_ned[2]) + float(rng.normal(0.0, 0.5))
            j.ctx.ports.vi._nav = vi_pb2.NavigationReport(
                kinematics=entity_pb2.KinematicState(
                    position=common_pb2.Geodetic(lat_deg=float(lat), lon_deg=float(lon), alt_m=j.alt),
                    velocity_ned_mps=common_pb2.Vec3(x=vn, y=ve, z=vz),
                    attitude=common_pb2.Quaternion(
                        w=float(j.x[QW]), x=float(j.x[QX]), y=float(j.x[QY]), z=float(j.x[QZ])
                    ),
                )
            )
            j.ctx.sim_time_s = t_s
            j.ctx.sim_time_us = t_us
            j.ctx.frame = step + 1

            # 적기 탐지 주입 (사거리 55 km 이내)
            for opp in jets.values():
                if not opp.alive or opp.side == j.side:
                    continue
                d3 = math.hypot(opp.n - j.n, opp.e - j.e, opp.alt - j.alt)
                if d3 <= 55000.0:
                    olat, olon = offset_geo(ORIGIN_LAT, ORIGIN_LON, opp.n, opp.e)
                    ov = vel_cache[opp.eid]
                    det = ms_pb2.Detection(
                        target_id=opp.eid, side=opp.side,
                        position=common_pb2.Geodetic(lat_deg=float(olat), lon_deg=float(olon), alt_m=opp.alt),
                        velocity_ned_mps=common_pb2.Vec3(x=float(ov[0]), y=float(ov[1]), z=float(ov[2])),
                    )
                    det.header.sim_time_us = t_us
                    j.ctx.ports.ms._dets.append(det)

            # 동적 MA_WEZ 주입 (고도·속도 반영)
            alt_scale = 0.8 + 0.04 * (j.alt / 1000.0)
            spd_scale = 0.85 + 0.15 * max(0.5, min(1.5, j.spd / 260.0))
            j.ctx.ports.ms._acts.append(
                ms_pb2.WeaponEngagementZone(
                    payload_id="bvr0",
                    range_minimum=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=2000.0)],
                    range_turn_and_run=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=18000.0 * alt_scale * spd_scale)],
                    range_optimal=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=32000.0 * alt_scale * spd_scale)],
                    range_max_aero=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=48000.0 * alt_scale * spd_scale)],
                )
            )

        # 2) MA 스텝 + 발사 명령 처리
        p2p_bus: list[tuple[int, str, object]] = []
        for j in jets.values():
            if not j.alive:
                continue
            j.ma.on_step(j.ctx)
            if j.ma.state == STATE_CRANK:
                j.saw_crank = True
            elif j.ma.state == STATE_SKATE_OR_DEFEND:
                j.saw_defend = True
            elif j.ma.state == STATE_WVR_MERGE:
                j.saw_wvr = True

            for m in j.ctx.ports.p2p.out:
                m.header.source = j.eid
                m.header.sim_time_us = t_us
                p2p_bus.append((j.side, j.eid, m))
            j.ctx.ports.p2p.out.clear()

            for cmd in j.ctx.ports.ms.cmds:
                if isinstance(cmd, ms_pb2.StrikeCommand):
                    for st in j.ctx.ports.ms._loadout.stores:
                        if st.id == cmd.payload_id and st.count > 0:
                            st.count -= 1
                            if st.type == "aam_bvr" and cmd.target_id in jets:
                                w_seq += 1
                                tgt = jets[cmd.target_id]
                                brg = math.atan2(tgt.e - j.e, tgt.n - j.n)
                                v0 = j.spd + 20.0
                                missiles.append(
                                    _BvrMissile(
                                        wid=f"aam-{w_seq}", shooter=j.eid, side=j.side,
                                        target=cmd.target_id, payload_id=st.id,
                                        n=j.n, e=j.e, alt=j.alt,
                                        vn=v0 * math.cos(brg), ve=v0 * math.sin(brg), vz=0.0,
                                    )
                                )
                            break
            j.ctx.ports.ms.cmds.clear()

        # P2P 전달 (같은 진영, 패킷 손실 적용)
        for side, src, msg in p2p_bus:
            for j in jets.values():
                if j.alive and j.side == side and j.eid != src:
                    if rng.random() >= p2p_drop:
                        j.ctx.ports.p2p._in.append(msg)

        # 3) 실제 5-DoF F-16 동역학 적분 (50 Hz 내부 스텝, Wind-Quaternion + 유도항력 + 롤 관성 + 고고도 추력/밀도)
        for j in jets.values():
            if not j.alive:
                continue
            cmd = j.ctx.ports.vi.last_cmd
            if cmd is not None and cmd.WhichOneof("mode") == "hsa":
                gnc_cmd = GncCommand(
                    mode="hsa",
                    heading_rad=math.radians(cmd.hsa.heading_deg),
                    speed_mps=max(150.0, min(360.0, cmd.hsa.speed_mps)),
                    alt_m=max(500.0, min(14000.0, cmd.hsa.altitude_m)),
                )
            else:
                gnc_cmd = GncCommand(mode="hsa", heading_rad=j.hdg, speed_mps=j.spd, alt_m=j.alt)

            u_last = None
            for _ in range(substeps):
                u_last = j.gnc.compute(j.x, gnc_cmd, dt_phys)
                j.x = j.dyn.step_rk4(j.x, u_last, dt_phys)
                if np.isnan(j.x).any():
                    nan_any = True
                    j.alive = False
                    break
                va_cur = float(j.x[VA])
                alt_cur = float(j.x[ALT])
                if va_cur < j.min_speed_mps:
                    j.min_speed_mps = va_cur
                if va_cur < BVR_STALL_SPEED_MPS:
                    j.alive = False
                    j.stalled = True
                    break
                if alt_cur < j.dyn.p.hard_deck_m:
                    j.alive = False
                    j.hard_deck = True
                    break

            if j.alive:
                obs = j.dyn.observables(j.x, u_last)
                j.n = float(j.x[X_N])
                j.e = float(j.x[X_E])
                j.alt = float(j.x[ALT])
                j.spd = float(j.x[VA])
                chi, _, _ = wind_euler(j.x)
                j.hdg = chi
                if obs.specific_energy_m < j.min_energy_m:
                    j.min_energy_m = float(obs.specific_energy_m)
                if abs(obs.nz) > j.max_g:
                    j.max_g = float(abs(obs.nz))

        # 4) BVR AAM 비행 적분 (`aam_bvr_generic` 추력·항력·비례항법)
        dt = dt_ma
        for m in missiles:
            if not m.alive:
                continue
            m.age_s += dt
            tgt = jets.get(m.target)
            if tgt is None or not tgt.alive or m.age_s > 65.0:
                m.alive = False
                continue
            dn, de, dz = tgt.n - m.n, tgt.e - m.e, tgt.alt - m.alt
            dist = math.hypot(dn, de, dz)
            v = math.hypot(m.vn, m.ve, m.vz)
            if v < 180.0 and m.age_s > 6.0:
                m.alive = False
                continue
            # 추력(6s) + 항력
            accel = (240.0 if m.age_s <= 6.0 else 0.0) - 0.000018 * v * v
            v_new = max(120.0, min(1150.0, v + accel * dt))
            # 목표 지향 유도 (PN 근사, 최대 35G 선회)
            los_n, los_e, los_z = dn / max(dist, 1.0), de / max(dist, 1.0), dz / max(dist, 1.0)
            cur_n, cur_e, cur_z = m.vn / max(v, 1.0), m.ve / max(v, 1.0), m.vz / max(v, 1.0)
            alpha = min(1.0, (35.0 * 9.81 / max(v, 100.0)) * dt)
            dn_u = cur_n + alpha * (los_n - cur_n)
            de_u = cur_e + alpha * (los_e - cur_e)
            dz_u = cur_z + alpha * (los_z - cur_z)
            un = math.hypot(dn_u, de_u, dz_u) or 1.0
            m.vn, m.ve, m.vz = v_new * dn_u / un, v_new * de_u / un, v_new * dz_u / un
            m.n += m.vn * dt
            m.e += m.ve * dt
            m.alt += m.vz * dt

            dist2 = math.hypot(tgt.n - m.n, tgt.e - m.e, tgt.alt - m.alt)
            tti = dist2 / max(v_new, 100.0)
            shooter = jets.get(m.shooter)
            if shooter is not None and shooter.alive:
                shooter.ctx.ports.ms._acts.append(
                    ms_pb2.StrikeActivity(
                        payload_id=m.payload_id, weapon_entity=m.wid,
                        state=ms_pb2.STRIKE_STATE_LAUNCHED, time_to_impact_s=tti,
                    )
                )

            # 근접 신관 명중 판정 (Notch/Drag 회피 시 유효 Pk 반영)
            if dist2 <= max(35.0, v_new * dt * 0.6) and m.age_s >= 2.0:
                m.alive = False
                # 표적이 방어 기동(Notch/Drag) 중이면 회피 확률 상승
                pk = 0.55 if tgt.ma.state == STATE_SKATE_OR_DEFEND else 0.85
                if rng.random() < pk:
                    tgt.alive = False
                    if shooter is not None and shooter.alive:
                        fp = math.hypot(shooter.n - tgt.n, shooter.e - tgt.e)
                        if shooter.side == entity_pb2.SIDE_BLUE:
                            f_poles.append(fp)
                        shooter.ctx.ports.ms._acts.append(
                            ms_pb2.StrikeActivity(
                                payload_id=m.payload_id, weapon_entity=m.wid,
                                state=ms_pb2.STRIKE_STATE_IMPACT, time_to_impact_s=0.0,
                            )
                        )

        if not any(j.alive for j in jets.values() if j.side == entity_pb2.SIDE_RED) or not any(
            j.alive for j in jets.values() if j.side == entity_pb2.SIDE_BLUE
        ):
            break

    blue = [jets["blue-1"], jets["blue-2"]]
    red = [jets["red-1"], jets["red-2"]]
    return {
        "red_killed": sum(0 if r.alive else 1 for r in red),
        "blue_survived": sum(1 if b.alive else 0 for b in blue),
        "f_pole_m": float(np.mean(f_poles)) if f_poles else None,
        "crank": any(b.saw_crank for b in blue),
        "defend": any(b.saw_defend for b in blue),
        "wvr": any(b.saw_wvr for b in blue),
        "blue_min_speed_mps": min(b.min_speed_mps for b in blue),
        "blue_energy_loss_m": float(np.mean([max(0.0, b.init_energy_m - b.min_energy_m) for b in blue])),
        "blue_max_g": max(b.max_g for b in blue),
        "blue_stalled": any(b.stalled for b in blue),
        "blue_hard_deck": any(b.hard_deck for b in blue),
        "nan_detected": nan_any,
    }


# ---- 트랙 2: FPV 군집 (`fpv_swarm_doctrine`) 1회 시뮬레이션 ----

@dataclass
class _FpvUnit:
    eid: str
    role: str
    n: float
    e: float
    alt: float
    hdg: float
    spd: float
    alive: bool = True
    impact_t_s: float | None = None
    ma: FpvSwarmDoctrine = field(default_factory=FpvSwarmDoctrine)
    ctx: Any = None


def _run_fpv_trial(seed: int, idx: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    roe_mode = "normal"
    if idx % 20 == 0:
        roe_mode = "no_strike"
    elif idx % 20 == 10:
        roe_mode = "unapproved"

    t_n = 2600.0 + float(rng.uniform(-400.0, 400.0))
    t_e = float(rng.uniform(-400.0, 400.0))
    t_lat, t_lon = offset_geo(ORIGIN_LAT, ORIGIN_LON, t_n, t_e)
    wind_n = float(rng.uniform(-6.0, 6.0))
    wind_e = float(rng.uniform(-6.0, 6.0))
    p2p_drop = float(rng.uniform(0.0, 0.15))

    crit: mp_pb2.EngagementCriteria | None = None
    req_appr = False
    if roe_mode == "no_strike":
        crit = mp_pb2.EngagementCriteria(
            no_strike=[
                common_pb2.Area(
                    circle=common_pb2.Circle(
                        center=common_pb2.Geodetic(lat_deg=float(t_lat), lon_deg=float(t_lon), alt_m=0.0),
                        radius_m=800.0,
                    )
                )
            ]
        )
    elif roe_mode == "unapproved":
        crit = mp_pb2.EngagementCriteria(require_approval=True)
        req_appr = True

    def _make_unit(eid: str, role: str, n: float, e: float, alt: float, params: dict, stores: list) -> _FpvUnit:
        lat, lon = offset_geo(ORIGIN_LAT, ORIGIN_LON, n, e)
        nav = vi_pb2.NavigationReport(
            kinematics=entity_pb2.KinematicState(
                position=common_pb2.Geodetic(lat_deg=float(lat), lon_deg=float(lon), alt_m=alt),
                velocity_ned_mps=common_pb2.Vec3(x=25.0, y=0.0, z=0.0),
                attitude=common_pb2.Quaternion(w=1.0, x=0.0, y=0.0, z=0.0),
            )
        )
        ctx = SimpleNamespace(
            entity_id=eid,
            params=params,
            ports=SimpleNamespace(vi=_McVI(nav), ms=_McMS(stores), p2p=_McP2P(), mp=_McMP(crit), c2=_McC2(), md=_McMD()),
            spec=SimpleNamespace(side=entity_pb2.SIDE_BLUE),
            sim_time_s=0.0,
            sim_time_us=0,
            frame=0,
            dt_s=0.2,
        )
        ma = FpvSwarmDoctrine()
        ma.on_init(ctx)
        return _FpvUnit(eid=eid, role=role, n=n, e=e, alt=alt, hdg=0.0, spd=25.0, ma=ma, ctx=ctx)

    m1_n = 300.0 + float(rng.uniform(-400.0, 400.0))
    m1_e = -1100.0 + float(rng.uniform(-300.0, 300.0))
    m2_n = 300.0 + float(rng.uniform(-400.0, 400.0))
    m2_e = 1100.0 + float(rng.uniform(-300.0, 300.0))
    m_alt = float(rng.uniform(600.0, 1200.0))

    units: dict[str, _FpvUnit] = {
        "hunter-1": _make_unit(
            "hunter-1", ROLE_HUNTER, 1200.0, 0.0, 1200.0,
            {"role": ROLE_HUNTER, "require_human_approval": req_appr},
            [entity_pb2.PayloadSpec(id="cam0", type="camera")],
        ),
        "mother-1": _make_unit(
            "mother-1", ROLE_MOTHERSHIP, m1_n, m1_e, m_alt,
            {"role": ROLE_MOTHERSHIP, "require_human_approval": req_appr, "standoff_radius_m": 2800.0,
             "release_interval_s": 1.0, "max_releases": 2},
            [entity_pb2.PayloadSpec(id="sta1", type="fpv", count=2)],
        ),
        "mother-2": _make_unit(
            "mother-2", ROLE_MOTHERSHIP, m2_n, m2_e, m_alt + 50.0,
            {"role": ROLE_MOTHERSHIP, "require_human_approval": req_appr, "standoff_radius_m": 2800.0,
             "release_interval_s": 1.0, "max_releases": 2},
            [entity_pb2.PayloadSpec(id="sta1", type="fpv", count=2)],
        ),
        "decoy-1": _make_unit(
            "decoy-1", ROLE_DECOY, 800.0, 0.0, 600.0,
            {"role": ROLE_DECOY, "require_human_approval": False},
            [entity_pb2.PayloadSpec(id="jam0", type="jammer")],
        ),
    }

    dt = 0.2
    spawned = 0
    total_releases = 0

    for step in range(650):  # 130 s
        t_s = (step + 1) * dt
        t_us = round(t_s * 1e6)

        # Hunter EO/IR 탐지 주입
        det = ms_pb2.Detection(
            target_id="sam-001", side=entity_pb2.SIDE_RED,
            position=common_pb2.Geodetic(lat_deg=float(t_lat), lon_deg=float(t_lon), alt_m=0.0),
        )
        det.header.sim_time_us = t_us
        units["hunter-1"].ctx.ports.ms._dets.append(det)

        p2p_bus: list[tuple[str, object]] = []
        new_units: list[_FpvUnit] = []

        for u in units.values():
            if not u.alive:
                continue
            lat, lon = offset_geo(ORIGIN_LAT, ORIGIN_LON, u.n, u.e)
            vn_g = u.spd * math.cos(u.hdg) + (wind_n if u.role == ROLE_KILLER_FPV else 0.0)
            ve_g = u.spd * math.sin(u.hdg) + (wind_e if u.role == ROLE_KILLER_FPV else 0.0)
            u.ctx.ports.vi._nav = vi_pb2.NavigationReport(
                kinematics=entity_pb2.KinematicState(
                    position=common_pb2.Geodetic(lat_deg=float(lat), lon_deg=float(lon), alt_m=u.alt),
                    velocity_ned_mps=common_pb2.Vec3(x=vn_g, y=ve_g, z=0.0),
                    attitude=common_pb2.Quaternion(w=1.0, x=0.0, y=0.0, z=0.0),
                )
            )
            u.ctx.sim_time_s = t_s
            u.ctx.sim_time_us = t_us
            u.ctx.frame = step + 1
            u.ma.on_step(u.ctx)

            for m in u.ctx.ports.p2p.out:
                m.header.source = u.eid
                m.header.sim_time_us = t_us
                p2p_bus.append((u.eid, m))
            u.ctx.ports.p2p.out.clear()

            # 모기 stowed FPV 투하 처리
            for cmd in u.ctx.ports.ms.cmds:
                if isinstance(cmd, ms_pb2.StrikeCommand) and u.role == ROLE_MOTHERSHIP:
                    for st in u.ctx.ports.ms._loadout.stores:
                        if st.id == cmd.payload_id and st.count > 0:
                            st.count -= 1
                            spawned += 1
                            total_releases += 1
                            u.ctx.ports.ms._acts.append(
                                ms_pb2.StrikeActivity(
                                    payload_id=st.id, weapon_entity=f"fpv-{spawned}",
                                    state=ms_pb2.STRIKE_STATE_LAUNCHED,
                                )
                            )
                            fpv = _make_unit(
                                f"fpv-{spawned}", ROLE_KILLER_FPV, u.n, u.e, u.alt,
                                {
                                    "role": ROLE_KILLER_FPV,
                                    "require_human_approval": req_appr,
                                    "fpv_speed_nom_mps": 32.0,
                                    "fpv_speed_min_mps": 18.0,
                                    "fpv_speed_max_mps": 46.0,
                                    "ip_radius_m": 380.0,
                                    "tot_margin_s": 8.0,
                                },
                                [entity_pb2.PayloadSpec(id="cam0", type="camera")],
                            )
                            fpv.ctx.ports.p2p._in.append(
                                p2p_pb2.TrackShare(
                                    track_id=f"{u.eid}/sam-001", target_id="sam-001",
                                    position=common_pb2.Geodetic(lat_deg=float(t_lat), lon_deg=float(t_lon), alt_m=0.0),
                                )
                            )
                            new_units.append(fpv)
                            break
            u.ctx.ports.ms.cmds.clear()

        for nu in new_units:
            units[nu.eid] = nu

        # 멀티홉 P2P 전달 (모기/헌터 중계 포함, 패킷 손실 적용)
        for src, msg in p2p_bus:
            for u in units.values():
                if u.alive and u.eid != src:
                    if rng.random() >= p2p_drop:
                        u.ctx.ports.p2p._in.append(msg)

        # 운동 적분 (풍속 포함)
        for u in units.values():
            if not u.alive:
                continue
            cmd = u.ctx.ports.vi.last_cmd
            if cmd is not None:
                mode = cmd.WhichOneof("mode")
                if mode == "hsa":
                    des_hdg = math.radians(cmd.hsa.heading_deg)
                    des_spd = max(15.0, min(50.0, cmd.hsa.speed_mps))
                    des_alt = max(0.0, cmd.hsa.altitude_m)
                    err = wrap_pi_s(des_hdg - u.hdg)
                    u.hdg = wrap_pi_s(u.hdg + max(-1.5, min(1.5, 2.5 * err)) * dt)
                    u.spd += max(-12.0, min(12.0, 3.0 * (des_spd - u.spd))) * dt
                    u.alt += max(-20.0, min(20.0, 0.8 * (des_alt - u.alt))) * dt
                elif mode == "curve" and cmd.curve.WhichOneof("curve") == "orbit":
                    o = cmd.curve.orbit
                    cn, ce = ned_offset_s(ORIGIN_LAT, ORIGIN_LON, o.center.lat_deg, o.center.lon_deg)
                    dn, de = u.n - cn, u.e - ce
                    d = max(math.hypot(dn, de), 1.0)
                    phi = math.atan2(de, dn)
                    des_hdg = wrap_pi_s(phi + 0.5 * math.pi + math.atan(2.0 * (d - o.radius_m) / max(o.radius_m, 1.0)))
                    err = wrap_pi_s(des_hdg - u.hdg)
                    u.hdg = wrap_pi_s(u.hdg + max(-0.8, min(0.8, 1.5 * err)) * dt)
                    u.spd = o.speed_mps or 25.0
            u.n += (u.spd * math.cos(u.hdg) + (wind_n if u.role == ROLE_KILLER_FPV else 0.0)) * dt
            u.e += (u.spd * math.sin(u.hdg) + (wind_e if u.role == ROLE_KILLER_FPV else 0.0)) * dt

            # Killer FPV 표적 도달 판정
            if u.role == ROLE_KILLER_FPV:
                if math.hypot(u.n - t_n, u.e - t_e) <= 35.0:
                    u.impact_t_s = t_s
                    u.alive = False

        if roe_mode != "normal" and step >= 60:
            break
        killers = [u for u in units.values() if u.role == ROLE_KILLER_FPV]
        if len(killers) == 4 and all(k.impact_t_s is not None for k in killers):
            break

    killers = [u for u in units.values() if u.role == ROLE_KILLER_FPV]
    imp_times = sorted(k.impact_t_s for k in killers if k.impact_t_s is not None)
    spread = (max(imp_times) - min(imp_times)) if len(imp_times) >= 2 else None
    mothers_ok = all(
        units[m].alive and math.hypot(units[m].n - t_n, units[m].e - t_e) >= 1200.0
        for m in ("mother-1", "mother-2")
    )
    return {
        "roe_mode": roe_mode,
        "roe_blocked": (total_releases == 0 and len(imp_times) == 0),
        "mothers_survived": mothers_ok,
        "target_hit": len(imp_times) >= 1,
        "n_impacts": len(imp_times),
        "spread_s": spread,
    }


def _bvr_worker(arg: tuple[int, int]) -> dict[str, Any]:
    return _run_bvr_trial(arg[0])


def _fpv_worker(arg: tuple[int, int]) -> dict[str, Any]:
    return _run_fpv_trial(arg[0], arg[1])


def summarize_bvr(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    half = n // 2
    kills = sum(r["red_killed"] for r in rows)
    surv = sum(r["blue_survived"] for r in rows)
    crank = sum(1 for r in rows if r["crank"])
    defend = sum(1 for r in rows if r["defend"])
    wvr = sum(1 for r in rows if r["wvr"])
    stalls = sum(1 for r in rows if r.get("blue_stalled"))
    decks = sum(1 for r in rows if r.get("blue_hard_deck"))
    nans = sum(1 for r in rows if r.get("nan_detected"))
    fp_all = [r["f_pole_m"] for r in rows if r["f_pole_m"] is not None]
    fp_h1 = [r["f_pole_m"] for r in rows[:half] if r["f_pole_m"] is not None]
    fp_h2 = [r["f_pole_m"] for r in rows[half:] if r["f_pole_m"] is not None]
    min_spds = [r["blue_min_speed_mps"] for r in rows if "blue_min_speed_mps" in r]
    e_losses = [r["blue_energy_loss_m"] for r in rows if "blue_energy_loss_m" in r]
    max_gs = [r["blue_max_g"] for r in rows if "blue_max_g" in r]
    kr_h1 = sum(r["red_killed"] for r in rows[:half]) / (2 * half)
    kr_h2 = sum(r["red_killed"] for r in rows[half:]) / (2 * (n - half))
    return {
        "dynamics_model": "5-DoF F-16 Wind-Quaternion (F16Dof5Dynamics + F16GncController, 50 Hz RK4, 5 Hz MA)",
        "airframes": {"blue": "f16 (jang_2012, skate)", "red": "f16 (jang_2012, banzai)"},
        "stall_speed_mps": BVR_STALL_SPEED_MPS,
        "n_trials": n,
        "kill_rate": {"rate": kills / (2 * n), "ci95": list(wilson_ci95(kills, 2 * n))},
        "blue_survival_rate": {"rate": surv / (2 * n), "ci95": list(wilson_ci95(surv, 2 * n))},
        "f_pole_m": mean_std_ci95(fp_all),
        "crank_entry_rate": {"rate": crank / n, "ci95": list(wilson_ci95(crank, n))},
        "mar_defend_rate": {"rate": defend / n, "ci95": list(wilson_ci95(defend, n))},
        "wvr_handover_rate": {"rate": wvr / n, "ci95": list(wilson_ci95(wvr, n))},
        "blue_min_speed_mps": mean_std_ci95(min_spds),
        "blue_energy_loss_m": mean_std_ci95(e_losses),
        "blue_max_g": mean_std_ci95(max_gs),
        "blue_stall_rate": {"rate": stalls / n, "ci95": list(wilson_ci95(stalls, n))},
        "blue_hard_deck_rate": {"rate": decks / n, "ci95": list(wilson_ci95(decks, n))},
        "nan_trials": nans,
        "convergence_first500_vs_second500": {
            "kill_rate_h1": kr_h1,
            "kill_rate_h2": kr_h2,
            "kill_rate_diff": abs(kr_h1 - kr_h2),
            "f_pole_h1_m": float(np.mean(fp_h1)) if fp_h1 else 0.0,
            "f_pole_h2_m": float(np.mean(fp_h2)) if fp_h2 else 0.0,
            "f_pole_diff_m": abs((float(np.mean(fp_h1)) if fp_h1 else 0.0) - (float(np.mean(fp_h2)) if fp_h2 else 0.0)),
        },
    }


def summarize_fpv(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    normal = [r for r in rows if r["roe_mode"] == "normal"]
    roe_cases = [r for r in rows if r["roe_mode"] != "normal"]
    spreads = [r["spread_s"] for r in normal if r["spread_s"] is not None]
    lt15 = sum(1 for s in spreads if s < 1.5)
    hits = sum(1 for r in normal if r["target_hit"])
    msurv = sum(1 for r in normal if r["mothers_survived"])
    roe_blk = sum(1 for r in roe_cases if r["roe_blocked"])

    half = len(normal) // 2
    sp_h1 = [r["spread_s"] for r in normal[:half] if r["spread_s"] is not None]
    sp_h2 = [r["spread_s"] for r in normal[half:] if r["spread_s"] is not None]
    lt15_h1 = sum(1 for s in sp_h1 if s < 1.5) / max(len(sp_h1), 1)
    lt15_h2 = sum(1 for s in sp_h2 if s < 1.5) / max(len(sp_h2), 1)
    return {
        "n_trials_total": n,
        "n_normal": len(normal),
        "n_roe_blocked_cases": len(roe_cases),
        "delta_tot_s": mean_std_ci95(spreads),
        "tot_lt_1_5s_rate": {"rate": lt15 / max(len(spreads), 1), "ci95": list(wilson_ci95(lt15, len(spreads)))},
        "mothership_survival_rate": {"rate": msurv / max(len(normal), 1), "ci95": list(wilson_ci95(msurv, len(normal)))},
        "target_hit_rate": {"rate": hits / max(len(normal), 1), "ci95": list(wilson_ci95(hits, len(normal)))},
        "roe_safety_block_rate": {"rate": roe_blk / max(len(roe_cases), 1), "ci95": list(wilson_ci95(roe_blk, len(roe_cases)))},
        "convergence_first500_vs_second500": {
            "delta_tot_h1_s": float(np.mean(sp_h1)) if sp_h1 else 0.0,
            "delta_tot_h2_s": float(np.mean(sp_h2)) if sp_h2 else 0.0,
            "delta_tot_diff_s": abs((float(np.mean(sp_h1)) if sp_h1 else 0.0) - (float(np.mean(sp_h2)) if sp_h2 else 0.0)),
            "lt15_rate_h1": lt15_h1,
            "lt15_rate_h2": lt15_h2,
            "lt15_rate_diff": abs(lt15_h1 - lt15_h2),
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=20261231)
    ap.add_argument("--workers", type=int, default=max(1, min(os.cpu_count() or 4, 28)))
    ap.add_argument("--bvr-only", action="store_true", help="Run 5-DoF BVR only and preserve existing FPV & 3-DoF baseline")
    args = ap.parse_args()

    existing: dict[str, Any] = {}
    if OUT_PATH.exists():
        existing = json.loads(OUT_PATH.read_text(encoding="utf-8"))

    t0 = time.perf_counter()
    bvr_args = [(args.seed + i, i) for i in range(args.n)]
    fpv_args = [(args.seed + 100_000 + i, i) for i in range(args.n)]

    bvr_rows: list[dict[str, Any]] = []
    fpv_rows: list[dict[str, Any]] = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(_bvr_worker, a) for a in bvr_args]
        ordered: list[dict[str, Any] | None] = [None] * len(bvr_args)
        fut_to_idx = {f: idx for idx, f in enumerate(futs)}
        done = 0
        for f in concurrent.futures.as_completed(futs):
            ordered[fut_to_idx[f]] = f.result()
            done += 1
            if done % 100 == 0 or done == len(bvr_args):
                print(f"  bvr 5-DoF progress: {done}/{len(bvr_args)} ({time.perf_counter() - t0:.1f}s)", flush=True)
        bvr_rows = [r for r in ordered if r is not None]
        if not args.bvr_only:
            fpv_rows = list(ex.map(_fpv_worker, fpv_args, chunksize=25))

    elapsed = time.perf_counter() - t0

    # 이전 3-DoF 대리 기준선 보존
    baseline_3dof = existing.get("bvr_surrogate_3dof_baseline")
    if baseline_3dof is None and "bvr_aam_doctrine" in existing and "dynamics_model" not in existing["bvr_aam_doctrine"]:
        baseline_3dof = existing["bvr_aam_doctrine"]

    out: dict[str, Any] = {
        "master_seed": args.seed,
        "n_per_doctrine": args.n,
        "workers": args.workers,
        "elapsed_s": round(elapsed, 2),
        "bvr_aam_doctrine": summarize_bvr(bvr_rows),
        "fpv_swarm_doctrine": existing["fpv_swarm_doctrine"] if (args.bvr_only and "fpv_swarm_doctrine" in existing) else summarize_fpv(fpv_rows),
    }
    if baseline_3dof is not None:
        out["bvr_surrogate_3dof_baseline"] = baseline_3dof

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

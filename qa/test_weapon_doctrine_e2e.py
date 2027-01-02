"""TC-QA-251 & TC-QA-252: 무장 교전 교리 실스택 Lockstep E2E 검증.

- TC-QA-251 (`bvr_aam_doctrine`, IMP-AGT-096):
  2:2 BVR 공대공 교전 실스택 (`swarm_core + swarm_datalink + swarm_payload + swarm_agent`, lockstep)
  - F-Pole 거리 실측, NaN 0건, Hard Deck 준수, 동일 시드 2회 결정성 검증
  - `scenario.schema.json`에 `aam_bvr`가 등록되어 있으면 `aam_bvr_generic` 사용,
    미등록 상태에서는 `aam_short` 폴백으로 교리 파이프라인(Target Sorting·Launch·Crank·F-Pole) 검증
- TC-QA-252 (`fpv_swarm_doctrine`, IMP-AGT-097):
  Hunter 1 + Stand-off 모기 2(stowed FPV 8기) + Decoy 1 포화 공격 실스택 (lockstep + `--multihop-max-hops 2`)
  - 모기 생존(Stand-off 유지), 멀티홉 P2P 중계(`rx` 전달), 투하 FPV 동시 도달/탄착 분산 `< 1.5 s` 검증
"""

from __future__ import annotations

import copy
import json
import math
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from swarm.v1 import link_pb2, ms_pb2, sim_pb2, truth_pb2
from swarm_api import keys
from swarm_api.bus import BusConfig, open_bus
from swarm_api.geo import ned_offset_s
from swarm_scenario import ScenarioError, from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from swarm_env import load_swarm_env, resolve_build_dir, zenoh_lib_dirs

BVR_DEMO_PATH = ROOT / "simulator" / "scenario" / "examples" / "bvr_2v2_aam.json"
FPV_DEMO_PATH = ROOT / "simulator" / "scenario" / "examples" / "fpv_swarm_saturation.json"


def _find_build_dir() -> Path | None:
    load_swarm_env(ROOT)
    rel = ROOT / "build" / "msvc-release"
    if (rel / "core" / "swarm_core.exe").exists():
        return rel
    return resolve_build_dir(ROOT)


def _cpp_env() -> dict[str, str]:
    load_swarm_env(ROOT)
    env = os.environ.copy()
    dirs = [str(d) for d in zenoh_lib_dirs(env)]
    if dirs:
        var = "PATH" if os.name == "nt" else "LD_LIBRARY_PATH"
        cur_parts = [p for p in env.get(var, "").split(os.pathsep) if p]
        add = [d for d in dirs if d not in cur_parts]
        if add:
            env[var] = os.pathsep.join(add + cur_parts)
    return env


def _free_tcp_ports(count: int) -> list[int]:
    socks: list[socket.socket] = []
    ports: list[int] = []
    try:
        for _ in range(count):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("127.0.0.1", 0))
            socks.append(s)
            ports.append(s.getsockname()[1])
        return ports
    finally:
        for s in socks:
            s.close()


def _stop_procs(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, check=False)
            else:
                p.kill()
    for p in procs:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def _run_lockstep_stack(
    raw_scenario: dict[str, Any],
    tmp_path: Path,
    run_id: str,
    *,
    max_frames: int,
    multihop_max_hops: int = 1,
    timeout_s: float = 90.0,
) -> dict[str, Any]:
    bd = _find_build_dir()
    if bd is None:
        pytest.skip("C++ build directory not found")

    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")
    env = _cpp_env()

    sc_msg = to_proto(from_dict(raw_scenario))
    sc_msg.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_msg.run.duration_s = max_frames / float(sc_msg.run.frame_hz or 50)

    run_dir = tmp_path / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    pb_path = run_dir / "scenario.pb"
    pb_path.write_bytes(sc_msg.SerializeToString())

    p_obs, p_dl, p_ag, p_core = _free_tcp_ports(4)
    bus = open_bus(
        BusConfig(
            backend="zenoh",
            listen=[f"tcp/127.0.0.1:{p_obs}"],
            connect=[],
            multicast_scouting=False,
        )
    )

    lock = threading.Lock()
    done_ev = threading.Event()
    obs: dict[str, Any] = {
        "frames": 0,
        "nan": 0,
        "min_alt": {},
        "alive": {},
        "last_pos": {},
        "launched": [],       # (sim_t_s, shooter, weapon_entity)
        "impacts": [],        # (sim_t_s, shooter, weapon_entity, shooter_pos, target_pos)
        "p2p_rx_count": 0,
        "fpv_min_dist": {},   # fpv_id -> (min_dist_m, time_at_min_s)
        "fpv_impact_s": {},   # fpv_id -> impact_sim_time_s
        "final_hash_items": [],
    }
    latest_pos: dict[str, tuple[float, float, float]] = {}
    latest_t_s = [0.0]

    def _on_truth(s) -> None:
        tf = truth_pb2.TruthFrame.FromString(s.payload)
        t_s = tf.header.sim_time_us * 1e-6
        with lock:
            obs["frames"] += 1
            latest_t_s[0] = t_s
            for e in tf.entities:
                p = e.kinematics.position
                if not all(math.isfinite(x) for x in (p.lat_deg, p.lon_deg, p.alt_m)):
                    obs["nan"] += 1
                    continue
                obs["alive"][e.id] = e.alive
                latest_pos[e.id] = (p.lat_deg, p.lon_deg, p.alt_m)
                obs["last_pos"][e.id] = (round(p.lat_deg, 6), round(p.lon_deg, 6), round(p.alt_m, 2))
                if e.alive and e.kind == 1:  # UAV
                    obs["min_alt"][e.id] = min(obs["min_alt"].get(e.id, 1e9), p.alt_m)

            # FPV와 sam-001 간 최소 거리 / 탄착 시각 기록
            if "sam-001" in latest_pos:
                tlat, tlon, _ = latest_pos["sam-001"]
                for eid, (lat, lon, _) in latest_pos.items():
                    if eid.startswith("wpn-"):
                        dn, de = ned_offset_s(lat, lon, tlat, tlon)
                        d = math.hypot(dn, de)
                        prev = obs["fpv_min_dist"].get(eid)
                        if prev is None or d < prev[0]:
                            obs["fpv_min_dist"][eid] = (d, t_s)
                        if d < 120.0 and eid not in obs["fpv_impact_s"]:
                            obs["fpv_impact_s"][eid] = t_s

            if tf.header.frame >= max_frames:
                done_ev.set()

    def _on_strike(s) -> None:
        sa = ms_pb2.StrikeActivity.FromString(s.payload)
        parts = s.key.split("/")
        shooter = parts[1] if len(parts) >= 2 else ""
        with lock:
            t_s = latest_t_s[0]
            if sa.state == ms_pb2.STRIKE_STATE_LAUNCHED:
                obs["launched"].append((t_s, shooter, sa.weapon_entity))
            elif sa.state == ms_pb2.STRIKE_STATE_IMPACT:
                sp = latest_pos.get(shooter)
                obs["impacts"].append((t_s, shooter, sa.weapon_entity, sp, dict(latest_pos)))

    def _on_p2p_rx(_s) -> None:
        with lock:
            obs["p2p_rx_count"] += 1

    sub_t = bus.subscribe("truth/state", _on_truth)
    sub_s = bus.subscribe("onboard/*/StrikeActivity", _on_strike)
    sub_p = bus.subscribe("swarm/*/rx/p2p/**", _on_p2p_rx)

    dl_log = open(run_dir / "datalink.log", "wb")
    ag_log = open(run_dir / "agent.log", "wb")
    core_log = open(run_dir / "core.log", "wb")
    logs = [dl_log, ag_log, core_log]
    procs: list[subprocess.Popen] = []

    try:
        dl_cmd = [
            dl_exe,
            "--participant", "datalink-0",
            "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_dl}",
            "--connect", f"tcp/127.0.0.1:{p_obs}",
        ]
        if multihop_max_hops > 1:
            dl_cmd += ["--multihop-max-hops", str(multihop_max_hops)]
        procs.append(subprocess.Popen(dl_cmd, cwd=ROOT, env=env, stdout=dl_log, stderr=subprocess.STDOUT))

        procs.append(
            subprocess.Popen(
                [
                    sys.executable, "-m", "swarm_agent.cli",
                    "--participant", "agent-0",
                    "--no-multicast",
                    "--listen", f"tcp/127.0.0.1:{p_ag}",
                    "--connect", f"tcp/127.0.0.1:{p_obs}",
                    "--connect", f"tcp/127.0.0.1:{p_dl}",
                ],
                cwd=ROOT, env=env, stdout=ag_log, stderr=subprocess.STDOUT,
            )
        )
        # swarm_agent 준비 완료 대기 ("ready" 로그 확인)
        t_wait = time.monotonic() + 15.0
        while time.monotonic() < t_wait:
            if (run_dir / "agent.log").exists():
                txt = (run_dir / "agent.log").read_text(encoding="utf-8", errors="replace")
                if "ready" in txt:
                    break
            time.sleep(0.2)
        time.sleep(0.3)

        core_proc = subprocess.Popen(
            [
                core_exe,
                "--scenario", str(pb_path),
                "--autostart",
                "--mode", "lockstep",
                "--rate", "0",
                "--frames", str(max_frames),
                "--participant", "datalink-0",
                "--participant", "agent-0",
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_core}",
                "--connect", f"tcp/127.0.0.1:{p_obs}",
                "--connect", f"tcp/127.0.0.1:{p_dl}",
                "--connect", f"tcp/127.0.0.1:{p_ag}",
            ],
            cwd=ROOT, env=env, stdout=core_log, stderr=subprocess.STDOUT,
        )
        procs.append(core_proc)
        core_proc.wait(timeout=timeout_s)
        time.sleep(0.3)
    finally:
        sub_t.close()
        sub_s.close()
        sub_p.close()
        _stop_procs(procs)
        bus.close()
        for f in logs:
            f.close()

    return obs


def test_tc_qa_251_bvr_2v2_aam_doctrine_e2e(tmp_path: Path) -> None:
    """TC-QA-251: 2:2 BVR AAM 교리 실스택 lockstep E2E (F-Pole 측정, Hard Deck, NaN 0, 결정성)."""
    raw = json.loads(BVR_DEMO_PATH.read_text(encoding="utf-8"))
    used_profile = "aam_bvr"
    try:
        from_dict(raw)
    except ScenarioError:
        # scenario.schema.json에 aam_bvr 반영 전에는 aam_short 폴백 + 11 km 초기 간격으로 교리 전 과정 검증
        used_profile = "aam_short_fallback"
        for e in raw["entities"]:
            if e["kind"] != "uav":
                continue
            for pl in e.get("payloads", []):
                if pl["type"] == "aam_bvr":
                    pl["type"] = "aam_short"
                    pl["profile"] = "aam_generic"
            if e["id"].startswith("red"):
                e["initial"]["position"]["lat_deg"] = 37.590
            e["autonomy"]["ma_params"]["mar_m"] = 4000.0
            e["autonomy"]["ma_params"]["recommit_range_m"] = 8000.0

    obs1 = _run_lockstep_stack(copy.deepcopy(raw), tmp_path, "tc_qa_251_run1", max_frames=1200)
    obs2 = _run_lockstep_stack(copy.deepcopy(raw), tmp_path, "tc_qa_251_run2", max_frames=1200)

    # F-Pole 계산 (발사 후 명중 시점 거리, 미명중 시 발사 시점 최소 이격 거리)
    f_poles: list[float] = []
    for _t, shooter, _wpn, sp, all_pos in obs1["impacts"]:
        if sp is None:
            continue
        enemy_prefix = "red" if shooter.startswith("blue") else "blue"
        dists = [
            math.hypot(*ned_offset_s(sp[0], sp[1], p[0], p[1]))
            for eid, p in all_pos.items()
            if eid.startswith(enemy_prefix)
        ]
        if dists:
            f_poles.append(min(dists))

    print(
        f"\n[TC-QA-251] profile={used_profile} | frames={obs1['frames']} | nan={obs1['nan']} | "
        f"launched={len(obs1['launched'])} | impacts={len(obs1['impacts'])} | "
        f"f_poles_m={[round(x, 1) for x in f_poles]} | p2p_rx={obs1['p2p_rx_count']}"
    )

    assert obs1["frames"] >= 500
    assert obs1["nan"] == 0
    assert len(obs1["launched"]) >= 1, "BVR doctrine must fire at least one AAM"
    assert obs1["p2p_rx_count"] > 0, "P2P Target Sorting / PeerStatus must flow"
    for uid in ("blue-1", "blue-2", "red-1", "red-2"):
        assert obs1["min_alt"].get(uid, 0.0) >= 304.8, f"Hard Deck violated by {uid}"
    # 동일 시드 2회 실행 결정성 확인
    assert obs1["last_pos"] == obs2["last_pos"], "Lockstep determinism mismatch"


def test_tc_qa_252_fpv_swarm_saturation_e2e(tmp_path: Path) -> None:
    """TC-QA-252: Hunter + Stand-off 모기 2(stowed FPV) + Decoy 실스택 E2E (TOT 분산 < 1.5 s, 모기 생존, 멀티홉 중계)."""
    raw = json.loads(FPV_DEMO_PATH.read_text(encoding="utf-8"))
    # E2E 실행 시간 단축을 위해 모기별 2발씩(총 4기 FPV) + 표적 거리 ~2.4 km (fpv_generic lock_range 3 km 이내) 설정
    for e in raw["entities"]:
        if e["id"] == "mother-1":
            e["initial"]["position"] = {"lat_deg": 37.526, "lon_deg": 128.442, "alt_m": 800.0}
        elif e["id"] == "mother-2":
            e["initial"]["position"] = {"lat_deg": 37.526, "lon_deg": 128.458, "alt_m": 850.0}
        if e["id"] in ("mother-1", "mother-2"):
            e["autonomy"]["ma_params"]["standoff_radius_m"] = 2200.0
            e["autonomy"]["ma_params"]["release_interval_s"] = 0.8
            e["autonomy"]["ma_params"]["max_releases"] = 2
            for pl in e.get("payloads", []):
                if pl["type"] == "fpv":
                    pl["count"] = 2
                    pl["deployed_autonomy"]["ma_params"]["ip_radius_m"] = 350.0
                    pl["deployed_autonomy"]["ma_params"]["tot_margin_s"] = 4.0

    obs = _run_lockstep_stack(
        raw, tmp_path, "tc_qa_252", max_frames=5400, multihop_max_hops=2, timeout_s=150.0
    )

    impact_times = sorted(obs["fpv_impact_s"].values())
    spread_s = (max(impact_times) - min(impact_times)) if len(impact_times) >= 2 else 0.0

    print(
        f"\n[TC-QA-252] frames={obs['frames']} | nan={obs['nan']} | launched={len(obs['launched'])} | "
        f"p2p_rx={obs['p2p_rx_count']} | mothers_alive={(obs['alive'].get('mother-1'), obs['alive'].get('mother-2'))} | "
        f"fpv_impact_s={obs['fpv_impact_s']} | spread_s={spread_s:.2f}s"
    )

    assert obs["frames"] >= 1000
    assert obs["nan"] == 0
    assert obs["alive"].get("mother-1") is True and obs["alive"].get("mother-2") is True
    assert obs["p2p_rx_count"] > 0
    assert len(obs["launched"]) >= 4, f"Expected >=4 stowed FPV releases, got {len(obs['launched'])}"
    assert len(impact_times) >= 2, f"Expected >=2 FPVs reaching target, got {obs['fpv_min_dist']}"
    assert spread_s < 1.5, f"Simultaneous TOT impact spread {spread_s:.2f}s >= 1.5s"

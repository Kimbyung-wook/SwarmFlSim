"""TC-QA-230, TC-QA-231: 42차 QA 실스택 재계측 (O-43·O-44 50프레임 분산 해소 검증 + 대규모 6-DoF 다중 Agent 분할 배속 실측).

실제 프로세스(msvc-release swarm_core + swarm_datalink + swarm_agent×K, lockstep --rate 0)로 다음을 검증한다:
- TC-QA-230 (`DEC-136`, `IMP-CORE-035`, `IMP-LNK-032`):
  3-DoF 100대 `waypoint` 및 100대 `flocking`(1 Hz) 실스택에서 `SWARM_AGENT_PROFILE`과 프레임 타임라인으로
  1 Hz 경계 위상(`phase0`: Core SystemStatus, `phase4`: Datalink GcsHeartbeat) 대 비경계(`other`)의
  메시지 분산 건수, `outside_agent`, 평균/p95/max ms/frame, 스파이크 비율 및 전체 배속(`xRT`)을 계측하고
  `O-43`·`O-44` 해소를 검증한다.
- TC-QA-231 (`REQ-PRF-002`, `DEC-126`):
  Aerosonde 6-DoF(`dof6_pid`/`dof6_3loop` 50:50 혼합) 다중 Python Agent 분할(`--participant`, `--entities`)로
  `N=20`(1/2/4분할), `N=40`(4분할), `N=50`(4분할) 실스택 lockstep 최대 배속(`xRT`, `ms/frame`, Core/Agent/Datalink 비중)과
  단일 Agent 대비 배속 향상 및 분할 간 lockstep 결정성 일치를 검증한다.
"""
from __future__ import annotations

import ctypes
import json
import math
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from swarm.v1 import sim_pb2, truth_pb2
from swarm_api.bus import BusConfig, open_bus
from swarm_api.geo import offset_geo
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
LOAD100_WP = ROOT / "qa" / "scenarios" / "qa_s6_load100.json"
LOAD100_FLOCK = ROOT / "qa" / "scenarios" / "qa_s6_load100_flock.json"


def _find_build_dir() -> Path | None:
    ext = ".exe" if os.name == "nt" else ""
    for name in ("msvc-release", "msvc-debug", "mingw-release", "mingw-debug", "linux-release", "linux-debug"):
        cand = ROOT / "build" / name
        if (cand / "core" / f"swarm_core{ext}").is_file() and (cand / "datalink" / f"swarm_datalink{ext}").is_file():
            return cand
    return None


def _free_ports(count: int) -> list[int]:
    socks = []
    ports = []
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


def _pin_pcores_if_hybrid(proc: subprocess.Popen) -> None:
    """Windows 하이브리드 CPU(논리 코어 ≥20, O-42)에서 E-코어 스케줄링 왜곡을 막기 위해 P-코어(0..15)에 고정한다."""
    if os.name != "nt" or (os.cpu_count() or 0) < 20:
        return
    try:
        ctypes.windll.kernel32.SetProcessAffinityMask(int(proc._handle), 0xFFFF)
    except Exception:
        pass


def _stop_procs(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                p.kill()
    for p in procs:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def _zenoh_loopback_ok() -> bool:
    p1, p2 = _free_ports(2)
    try:
        b1 = open_bus(BusConfig(backend="zenoh", listen=[f"tcp/127.0.0.1:{p1}"], multicast_scouting=False))
        b2 = open_bus(BusConfig(
            backend="zenoh",
            listen=[f"tcp/127.0.0.1:{p2}"],
            connect=[f"tcp/127.0.0.1:{p1}"],
            multicast_scouting=False,
        ))
    except Exception:
        return False
    got = []
    sub = b1.subscribe("qa/qa42_probe", lambda s: got.append(s.payload))
    try:
        deadline = time.monotonic() + 1.5
        while not got and time.monotonic() < deadline:
            b2.put("qa/qa42_probe", b"1", "text/plain")
            time.sleep(0.1)
        return bool(got)
    finally:
        sub.close()
        b2.close()
        b1.close()


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    xs = sorted(values)
    idx = min(len(xs) - 1, max(0, int(math.ceil(p * len(xs))) - 1))
    return xs[idx]


def _run_stack(
    scenario_dict: dict,
    frames: int,
    tmp_path: Path,
    *,
    n_agents: int = 1,
    profile_agent0: bool = False,
    track_truth: bool = False,
    timeout_s: int = 240,
) -> dict:
    """실제 swarm_core + swarm_datalink + swarm_agent×n_agents를 lockstep(--rate 0)으로 기동해 계측한다."""
    bd = _find_build_dir()
    if bd is None:
        pytest.skip("swarm_core / swarm_datalink 빌드가 없다")
    if not _zenoh_loopback_ok():
        pytest.skip("로컬 TCP Zenoh 루프백이 차단된 환경")

    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")

    uav_ids = [e["id"] for e in scenario_dict["entities"] if e.get("kind") == "uav"]
    agent_names = [f"agent-{i}" for i in range(n_agents)]

    sc_msg = to_proto(from_dict(scenario_dict))
    sc_msg.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_msg.run.rate = 0.0
    del sc_msg.run.participants[:]
    sc_msg.run.participants.extend(["datalink-0", *agent_names])
    tmp_path.mkdir(parents=True, exist_ok=True)
    pb_path = tmp_path / "scenario.pb"
    pb_path.write_bytes(sc_msg.SerializeToString())

    # 포트 할당: obs, datalink, agent-0..K-1, core
    ports = _free_ports(3 + n_agents)
    p_obs = ports[0]
    p_dl = ports[1]
    p_agents = ports[2 : 2 + n_agents]
    p_core = ports[2 + n_agents]

    lock = threading.Lock()
    obs: dict = {
        "build_preset": bd.name,
        "n_agents": n_agents,
        "t_tick": {},        # frame -> perf_counter_ns
        "t_dl": {},          # frame -> perf_counter_ns
        "t_agents": {a: {} for a in agent_names},
        "nan_count": 0,
        "alt_bounds": {},
        "alive_final": {},
        "last_frame": {},
        "last_frame_num": -1,
    }

    bus = open_bus(BusConfig(
        backend="zenoh",
        listen=[f"tcp/127.0.0.1:{p_obs}"],
        connect=[],
        multicast_scouting=False,
    ))

    def _on_tick(s):
        now = time.perf_counter_ns()
        tk = sim_pb2.ClockTick.FromString(s.payload)
        with lock:
            obs["t_tick"][tk.frame] = now

    def _on_done(s):
        now = time.perf_counter_ns()
        fd = sim_pb2.FrameDone.FromString(s.payload)
        with lock:
            if fd.participant == "datalink-0":
                obs["t_dl"][fd.frame] = now
            elif fd.participant in obs["t_agents"]:
                obs["t_agents"][fd.participant][fd.frame] = now

    def _on_truth(s):
        tf = truth_pb2.TruthFrame.FromString(s.payload)
        fnum = tf.header.frame
        with lock:
            snap = {}
            for e in tf.entities:
                p = e.kinematics.position
                v = e.kinematics.velocity_ned_mps
                if not all(math.isfinite(x) for x in (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y, v.z)):
                    obs["nan_count"] += 1
                    continue
                if e.id.startswith("uav-"):
                    ab = obs["alt_bounds"].get(e.id)
                    obs["alt_bounds"][e.id] = [p.alt_m, p.alt_m] if ab is None else [min(ab[0], p.alt_m), max(ab[1], p.alt_m)]
                snap[e.id] = (e.alive, round(p.lat_deg, 8), round(p.lon_deg, 8), round(p.alt_m, 5))
            if fnum >= obs["last_frame_num"]:
                obs["last_frame_num"] = fnum
                obs["last_frame"] = snap
                obs["alive_final"] = {k: v[0] for k, v in snap.items()}

    subs = [
        bus.subscribe("sim/clock/tick", _on_tick),
        bus.subscribe("sim/clock/done/*", _on_done),
    ]
    if track_truth:
        subs.append(bus.subscribe("truth/state", _on_truth))

    procs: list[subprocess.Popen] = []
    logs = []
    profile_path = tmp_path / "agent-0_profile.json"
    try:
        dl_log = open(tmp_path / "datalink.log", "wb")
        core_log = open(tmp_path / "core.log", "wb")
        logs.extend([dl_log, core_log])

        # 완전 연결 메시 토폴로지 구성 (obs <- dl <- agents <- core)
        alive_ports = [p_obs]
        dl_cmd = [
            dl_exe, "--participant", "datalink-0", "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_dl}",
            "--connect", f"tcp/127.0.0.1:{p_obs}",
        ]
        dl_proc = subprocess.Popen(dl_cmd, cwd=ROOT, stdout=dl_log, stderr=subprocess.STDOUT)
        _pin_pcores_if_hybrid(dl_proc)
        procs.append(dl_proc)
        alive_ports.append(p_dl)

        for i, name in enumerate(agent_names):
            ag_log = open(tmp_path / f"{name}.log", "wb")
            logs.append(ag_log)
            ag_cmd = [
                sys.executable, "-m", "swarm_agent.cli",
                "--participant", name,
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_agents[i]}",
            ]
            for prev_p in alive_ports:
                ag_cmd.extend(["--connect", f"tcp/127.0.0.1:{prev_p}"])
            if n_agents > 1:
                assigned = uav_ids[i::n_agents]
                ag_cmd.extend(["--entities", ",".join(assigned)])
            if profile_agent0 and i == 0:
                ag_cmd.extend(["--profile", str(profile_path)])
            ag_proc = subprocess.Popen(ag_cmd, cwd=ROOT, stdout=ag_log, stderr=subprocess.STDOUT)
            _pin_pcores_if_hybrid(ag_proc)
            procs.append(ag_proc)
            alive_ports.append(p_agents[i])

        # 다중 Agent 기동 및 Zenoh 피어 연결 정착 대기
        time.sleep(1.5 + 0.45 * n_agents)

        core_cmd = [
            core_exe, "--scenario", str(pb_path),
            "--autostart", "--mode", "lockstep", "--rate", "0", "--frames", str(frames),
            "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_core}",
        ]
        for prev_p in alive_ports:
            core_cmd.extend(["--connect", f"tcp/127.0.0.1:{prev_p}"])

        t0 = time.perf_counter()
        core_proc = subprocess.Popen(core_cmd, cwd=ROOT, stdout=core_log, stderr=subprocess.STDOUT)
        _pin_pcores_if_hybrid(core_proc)
        procs.append(core_proc)

        rc = core_proc.wait(timeout=timeout_s)
        obs["wall_s"] = time.perf_counter() - t0
        obs["core_rc"] = rc
        # Agent가 --profile JSON을 정상 기록할 수 있도록 정상 종료 유도
        if profile_agent0:
            time.sleep(0.5)
            # agent-0가 SIGINT로 profile을 flush하도록 먼저 종료하지 않고,
            # core 종료 후에는 SIGINT/terminate로 정리 불가한 Windows 환경을 고려해
            # --frames 옵션 없이 끝난 경우 SIGINT(CTRL_C_EVENT)는 콘솔 공유 위험이 있으므로
            # 대신 --frames 로 정확히 맞춰 실행하는 경로를 아래에서 별도 지원한다.
    finally:
        _stop_procs(procs)
        for lg in logs:
            lg.close()
        for sub in subs:
            sub.close()
        bus.close()

    obs["core_log"] = (tmp_path / "core.log").read_text(encoding="utf-8", errors="replace")
    obs["dl_log"] = (tmp_path / "datalink.log").read_text(encoding="utf-8", errors="replace")
    if profile_path.is_file():
        obs["profile"] = json.loads(profile_path.read_text(encoding="utf-8"))
    return obs


def _run_stack_with_profile(
    scenario_dict: dict,
    frames: int,
    tmp_path: Path,
    *,
    timeout_s: int = 240,
) -> dict:
    """단일 Agent에 --frames와 --profile을 함께 주어 깔끔하게 종료·저장하며 타임라인까지 계측한다."""
    bd = _find_build_dir()
    if bd is None:
        pytest.skip("swarm_core / swarm_datalink 빌드가 없다")
    if not _zenoh_loopback_ok():
        pytest.skip("로컬 TCP Zenoh 루프백이 차단된 환경")

    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")

    sc_msg = to_proto(from_dict(scenario_dict))
    sc_msg.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_msg.run.rate = 0.0
    del sc_msg.run.participants[:]
    sc_msg.run.participants.extend(["datalink-0", "agent-0"])
    tmp_path.mkdir(parents=True, exist_ok=True)
    pb_path = tmp_path / "scenario.pb"
    pb_path.write_bytes(sc_msg.SerializeToString())

    p_obs, p_dl, p_ag, p_core = _free_ports(4)
    profile_path = tmp_path / "agent-0_profile.json"

    lock = threading.Lock()
    obs: dict = {
        "build_preset": bd.name,
        "n_agents": 1,
        "t_tick": {},
        "t_dl": {},
        "t_agents": {"agent-0": {}},
    }

    bus = open_bus(BusConfig(
        backend="zenoh",
        listen=[f"tcp/127.0.0.1:{p_obs}"],
        connect=[],
        multicast_scouting=False,
    ))

    def _on_tick(s):
        now = time.perf_counter_ns()
        tk = sim_pb2.ClockTick.FromString(s.payload)
        with lock:
            obs["t_tick"][tk.frame] = now

    def _on_done(s):
        now = time.perf_counter_ns()
        fd = sim_pb2.FrameDone.FromString(s.payload)
        with lock:
            if fd.participant == "datalink-0":
                obs["t_dl"][fd.frame] = now
            elif fd.participant == "agent-0":
                obs["t_agents"]["agent-0"][fd.frame] = now

    subs = [
        bus.subscribe("sim/clock/tick", _on_tick),
        bus.subscribe("sim/clock/done/*", _on_done),
    ]

    procs: list[subprocess.Popen] = []
    logs = []
    try:
        dl_log = open(tmp_path / "datalink.log", "wb")
        ag_log = open(tmp_path / "agent-0.log", "wb")
        core_log = open(tmp_path / "core.log", "wb")
        logs = [dl_log, ag_log, core_log]

        dl_proc = subprocess.Popen(
            [
                dl_exe, "--participant", "datalink-0", "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_dl}",
                "--connect", f"tcp/127.0.0.1:{p_obs}",
            ],
            cwd=ROOT, stdout=dl_log, stderr=subprocess.STDOUT,
        )
        _pin_pcores_if_hybrid(dl_proc)
        procs.append(dl_proc)
        ag_proc = subprocess.Popen(
            [
                sys.executable, "-m", "swarm_agent.cli",
                "--participant", "agent-0",
                "--frames", str(frames),
                "--profile", str(profile_path),
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_ag}",
                "--connect", f"tcp/127.0.0.1:{p_obs}",
                "--connect", f"tcp/127.0.0.1:{p_dl}",
            ],
            cwd=ROOT, stdout=ag_log, stderr=subprocess.STDOUT,
        )
        _pin_pcores_if_hybrid(ag_proc)
        procs.append(ag_proc)
        time.sleep(1.8)

        core_proc = subprocess.Popen(
            [
                core_exe, "--scenario", str(pb_path),
                "--autostart", "--mode", "lockstep", "--rate", "0", "--frames", str(frames),
                "--no-multicast",
                "--listen", f"tcp/127.0.0.1:{p_core}",
                "--connect", f"tcp/127.0.0.1:{p_obs}",
                "--connect", f"tcp/127.0.0.1:{p_dl}",
                "--connect", f"tcp/127.0.0.1:{p_ag}",
            ],
            cwd=ROOT, stdout=core_log, stderr=subprocess.STDOUT,
        )
        _pin_pcores_if_hybrid(core_proc)
        procs.append(core_proc)

        obs["core_rc"] = core_proc.wait(timeout=timeout_s)
        obs["agent_rc"] = ag_proc.wait(timeout=30)
        time.sleep(0.2)
    finally:
        _stop_procs(procs)
        for lg in logs:
            lg.close()
        for sub in subs:
            sub.close()
        bus.close()

    obs["core_log"] = (tmp_path / "core.log").read_text(encoding="utf-8", errors="replace")
    obs["ag_log"] = (tmp_path / "agent-0.log").read_text(encoding="utf-8", errors="replace")
    assert profile_path.is_file(), f"profile JSON 미생성:\n{obs['ag_log']}"
    obs["profile"] = json.loads(profile_path.read_text(encoding="utf-8"))
    return obs


def _analyze_timeline(obs: dict, warm: int, end_frame: int) -> dict:
    """lockstep 틱/완료 타임라인에서 배속·ms/frame·Core/Agent/Datalink 비중 및 위상별 분포를 계산한다."""
    t_tick = obs["t_tick"]
    t_dl = obs["t_dl"]
    t_agents = obs["t_agents"]

    frames = sorted(f for f in t_tick if warm <= f < end_frame and (f + 1) in t_tick)
    assert len(frames) >= 100, f"타임라인 프레임 부족: {len(frames)}"

    span_s = (t_tick[frames[-1] + 1] - t_tick[frames[0]]) * 1e-9
    n_meas = frames[-1] - frames[0] + 1
    xrt = (n_meas / 50.0) / span_s if span_s > 0 else 0.0
    avg_total_ms = (span_s * 1000.0) / n_meas

    total_ms: list[float] = []
    phase0_ms: list[float] = []
    phase4_ms: list[float] = []
    other_ms: list[float] = []
    core_ms_list: list[float] = []
    agent_ms_list: list[float] = []
    dl_ms_list: list[float] = []
    barrier_ms_list: list[float] = []

    for f in frames:
        tk0 = t_tick[f]
        tk1 = t_tick[f + 1]
        dt_ms = max(0.0, (tk1 - tk0) * 1e-6)
        total_ms.append(dt_ms)
        ph = f % 50
        if ph == 0:
            phase0_ms.append(dt_ms)
        elif ph == 4:
            phase4_ms.append(dt_ms)
        else:
            other_ms.append(dt_ms)

        d_dl = t_dl.get(f)
        ag_done = [m.get(f) for m in t_agents.values()]
        if d_dl is None or any(x is None for x in ag_done):
            continue
        max_ag = max(ag_done)
        ag_ms = max(0.0, (max_ag - tk0) * 1e-6)
        dl_ms = max(0.0, (d_dl - tk0) * 1e-6)
        bar_ns = max(max_ag, d_dl)
        bar_ms = max(0.0, (bar_ns - tk0) * 1e-6)
        core_ms = max(0.0, (tk1 - bar_ns) * 1e-6)
        agent_ms_list.append(ag_ms)
        dl_ms_list.append(dl_ms)
        barrier_ms_list.append(bar_ms)
        core_ms_list.append(core_ms)

    avg_core = sum(core_ms_list) / len(core_ms_list) if core_ms_list else 0.0
    avg_agent = sum(agent_ms_list) / len(agent_ms_list) if agent_ms_list else 0.0
    avg_dl = sum(dl_ms_list) / len(dl_ms_list) if dl_ms_list else 0.0
    avg_bar = sum(barrier_ms_list) / len(barrier_ms_list) if barrier_ms_list else 0.0
    denom = avg_core + avg_bar if (avg_core + avg_bar) > 0 else 1.0

    def _stats(xs: list[float]) -> dict:
        if not xs:
            return {"mean": 0.0, "p95": 0.0, "max": 0.0}
        return {
            "mean": sum(xs) / len(xs),
            "p95": _percentile(xs, 0.95),
            "max": max(xs),
        }

    return {
        "preset": obs["build_preset"],
        "n_agents": obs["n_agents"],
        "n_meas": n_meas,
        "xrt": xrt,
        "ms_per_frame": avg_total_ms,
        "all": _stats(total_ms),
        "phase0": _stats(phase0_ms),
        "phase4": _stats(phase4_ms),
        "other": _stats(other_ms),
        "core_ms": avg_core,
        "agent_ms": avg_agent,
        "dl_ms": avg_dl,
        "barrier_ms": avg_bar,
        "core_pct": 100.0 * avg_core / denom,
        "agent_pct": 100.0 * avg_agent / denom,
        "dl_pct": 100.0 * avg_dl / denom,
    }


def _extract_profile_phase(prof: dict, group: str) -> dict:
    s = prof["summary"][group]
    m = s["ms_per_frame"]
    n = s.get("n_per_frame", {})
    done = m.get("done_to_done", 0.0)
    tick = m.get("tick_total", 0.0)
    inp = m.get("inputs_total", 0.0)
    return {
        "done_to_done": done,
        "tick_total": tick,
        "inputs_total": inp,
        "outside_agent": done - tick - inp,
        "report_activity": m.get("report_activity", 0.0),
        "n_ss": n.get("in:onboard:SystemStatus", 0.0),
        "n_hb": n.get("in:rx:c2:GcsHeartbeat", 0.0),
        "ss_ms": m.get("in:onboard:SystemStatus", 0.0),
        "hb_ms": m.get("in:rx:c2:GcsHeartbeat", 0.0),
    }


def _load_100_dof3(path: Path, *, peer_broadcast_hz: float | None = None) -> dict:
    d = json.loads(path.read_text(encoding="utf-8"))
    for e in d["entities"]:
        if e.get("kind") != "uav":
            continue
        e["dynamics"] = "dof3"
        if peer_broadcast_hz is not None:
            e.setdefault("autonomy", {}).setdefault("ma_params", {})["peer_broadcast_hz"] = peer_broadcast_hz
    return d


def _make_dof6_scenario(n_uavs: int, seed: int = 20261210) -> dict:
    """N대 Aerosonde 6-DoF(dof6_pid / dof6_3loop 50:50 혼합) 순항·항로 벤치마크 시나리오 생성."""
    origin_lat, origin_lon = 37.50, 128.45
    entities: list[dict] = [
        {
            "id": "gcs-01",
            "kind": "gcs",
            "side": "blue",
            "dynamics": "static",
            "initial": {"position": {"lat_deg": origin_lat, "lon_deg": origin_lon, "alt_m": 100.0}},
            "link_profile": "ideal",
        }
    ]
    tasks: list[dict] = []
    cols = 10
    for i in range(n_uavs):
        uid = f"uav-{i + 1:03d}"
        row, col = divmod(i, cols)
        n_m = row * 300.0
        e_m = (col - (cols - 1) / 2.0) * 300.0
        lat, lon = offset_geo(origin_lat, origin_lon, n_m, e_m)
        wp_lat, wp_lon = offset_geo(origin_lat, origin_lon, n_m + 3500.0, e_m + 400.0)
        fa = "dof6_pid" if i % 2 == 0 else "dof6_3loop"
        fa_params = (
            {"l1_dist_m": 100.0, "anti_windup": True}
            if fa == "dof6_pid"
            else {"guidance_law": "l1", "turn_mode": "bank", "anti_windup": True}
        )
        entities.append({
            "id": uid,
            "kind": "uav",
            "side": "blue",
            "dynamics": "dof6",
            "airframe": "aerosonde",
            "initial": {
                "position": {"lat_deg": float(lat), "lon_deg": float(lon), "alt_m": 1000.0},
                "velocity_ned_mps": {"x": 25.0, "y": 0.0, "z": 0.0},
            },
            "payloads": [{"id": "cam0", "type": "camera", "profile": "eo_wide"}],
            "autonomy": {
                "ma_plugin": "waypoint",
                "fa_plugin": fa,
                "ma_params": {"speed_mps": 25.0},
                "fa_params": fa_params,
            },
            "dynamics_params": {"act_bw_rps": 25.0, "engine_tau_s": 0.3},
            "link_profile": "ideal",
            "controlling_gcs": "gcs-01",
        })
        tasks.append({
            "task_id": f"d6-wp-{i + 1:03d}",
            "assignees": [uid],
            "move_to": {
                "destination": {"lat_deg": float(wp_lat), "lon_deg": float(wp_lon), "alt_m": 1000.0},
                "speed_mps": 25.0,
            },
        })

    return {
        "schema_version": "0.1",
        "name": f"qa42-dof6-n{n_uavs}",
        "map": {
            "origin": {"lat_deg": origin_lat, "lon_deg": origin_lon, "alt_m": 0.0},
            "extent": {"south_deg": 37.1, "north_deg": 37.9, "west_deg": 128.0, "east_deg": 128.9},
        },
        "run": {"mode": "lockstep", "frame_hz": 50, "seed": seed, "rate": 10.0, "duration_s": 120.0},
        "entities": entities,
        "mission_plan": {"plan_id": f"plan-qa42-dof6-n{n_uavs}", "tasks": tasks},
    }


def test_tc_qa_230_o43_o44_50frame_spread_resolution(tmp_path: Path):
    """TC-QA-230: 100대 3-DoF waypoint 및 flocking(1 Hz)에서 1 Hz 50프레임 분산으로 O-43·O-44 스파이크 해소 검증."""
    # 1) 100대 3-DoF waypoint (41차 O-43·O-44 직접 비교 대상: warm=250, meas=1250 -> 총 1500프레임 = 30 s)
    sc_wp = _load_100_dof3(LOAD100_WP)
    obs_wp = _run_stack_with_profile(sc_wp, frames=1500, tmp_path=tmp_path / "wp100")
    assert obs_wp["core_rc"] == 0, obs_wp["core_log"]
    assert obs_wp["agent_rc"] == 0, obs_wp["ag_log"]

    tl_wp = _analyze_timeline(obs_wp, warm=250, end_frame=1499)
    p0 = _extract_profile_phase(obs_wp["profile"], "phase0")
    p4 = _extract_profile_phase(obs_wp["profile"], "phase4")
    po = _extract_profile_phase(obs_wp["profile"], "other")
    pa = _extract_profile_phase(obs_wp["profile"], "all")

    ratio_p0 = tl_wp["phase0"]["mean"] / tl_wp["other"]["mean"] if tl_wp["other"]["mean"] > 0 else 0.0
    ratio_p4 = tl_wp["phase4"]["mean"] / tl_wp["other"]["mean"] if tl_wp["other"]["mean"] > 0 else 0.0
    out_ratio_p0 = p0["outside_agent"] / max(po["outside_agent"], 0.4)
    out_ratio_p4 = p4["outside_agent"] / max(po["outside_agent"], 0.4)

    print(
        f"\n[TC-QA-230 waypoint 100] preset={tl_wp['preset']} | speedup={tl_wp['xrt']:.2f}xRT "
        f"| all mean={tl_wp['all']['mean']:.3f} p95={tl_wp['all']['p95']:.3f} max={tl_wp['all']['max']:.3f} ms"
        f"\n  phase0 (O-44): tl_mean={tl_wp['phase0']['mean']:.3f} p95={tl_wp['phase0']['p95']:.3f} max={tl_wp['phase0']['max']:.3f} ms "
        f"(ratio={ratio_p0:.2f}x) | prof done={p0['done_to_done']:.3f} tick={p0['tick_total']:.3f} rep_act={p0['report_activity']:.3f} "
        f"outside={p0['outside_agent']:.3f} ms (out_ratio={out_ratio_p0:.2f}x) | n_ss={p0['n_ss']:.2f} ({p0['ss_ms']:.3f} ms)"
        f"\n  phase4 (O-43): tl_mean={tl_wp['phase4']['mean']:.3f} p95={tl_wp['phase4']['p95']:.3f} max={tl_wp['phase4']['max']:.3f} ms "
        f"(ratio={ratio_p4:.2f}x) | prof done={p4['done_to_done']:.3f} tick={p4['tick_total']:.3f} "
        f"outside={p4['outside_agent']:.3f} ms (out_ratio={out_ratio_p4:.2f}x) | n_hb={p4['n_hb']:.2f} ({p4['hb_ms']:.3f} ms)"
        f"\n  other        : tl_mean={tl_wp['other']['mean']:.3f} p95={tl_wp['other']['p95']:.3f} max={tl_wp['other']['max']:.3f} ms "
        f"| prof done={po['done_to_done']:.3f} tick={po['tick_total']:.3f} outside={po['outside_agent']:.3f} ms "
        f"| n_ss={po['n_ss']:.2f} n_hb={po['n_hb']:.2f}"
        f"\n  profile all  : done={pa['done_to_done']:.3f} tick={pa['tick_total']:.3f} outside={pa['outside_agent']:.3f} ms"
    )

    # DEC-136 / IMP-CORE-035 (O-44): SystemStatus 100건 몰림 해소 (기존 100건/frame -> 2건/frame 분산)
    assert p0["n_ss"] <= 5.0, f"O-44 미해소: phase0 SystemStatus가 분산되지 않음 (n_ss={p0['n_ss']})"
    assert po["n_ss"] >= 1.5, f"O-44 미해소: other 위상 SystemStatus 분산 건수 부족 (n_ss={po['n_ss']})"
    # 기존 41차 phase0/other ~6.5x, outside_agent 비율 ~16x(9.02 vs ~0.56 ms) -> 대폭 평탄화
    assert ratio_p0 <= 2.2, f"O-44 phase0/other 스파이크 비율 과다: {ratio_p0:.2f}x"
    assert out_ratio_p0 <= 3.0, f"O-44 phase0/other outside_agent 비율 과다: {out_ratio_p0:.2f}x ({p0['outside_agent']:.3f} vs {po['outside_agent']:.3f} ms)"

    # DEC-136 / IMP-LNK-032 (O-43): GcsHeartbeat 1 Hz 몰림 해소 (기존 ~68.8건/frame -> ~2건/frame 분산)
    assert p4["n_hb"] <= 5.0, f"O-43 미해소: phase4 GcsHeartbeat가 분산되지 않음 (n_hb={p4['n_hb']})"
    assert po["n_hb"] >= 0.8, f"O-43 미해소: other 위상 GcsHeartbeat 분산 건수 부족 (n_hb={po['n_hb']})"
    # 기존 41차 phase4/other ~2.9x, outside_agent 비율 ~5.8x(3.25 vs ~0.56 ms) -> 비경계와 동등 수준
    assert ratio_p4 <= 1.6, f"O-43 phase4/other 스파이크 비율 과다: {ratio_p4:.2f}x"
    assert out_ratio_p4 <= 2.0, f"O-43 phase4/other outside_agent 비율 과다: {out_ratio_p4:.2f}x ({p4['outside_agent']:.3f} vs {po['outside_agent']:.3f} ms)"

    # 2) 100대 3-DoF flocking 1 Hz (warm=150, meas=600 -> 총 750프레임 = 15 s)
    sc_fl = _load_100_dof3(LOAD100_FLOCK, peer_broadcast_hz=1.0)
    obs_fl = _run_stack_with_profile(sc_fl, frames=750, tmp_path=tmp_path / "flock100_1hz")
    assert obs_fl["core_rc"] == 0, obs_fl["core_log"]
    assert obs_fl["agent_rc"] == 0, obs_fl["ag_log"]

    tl_fl = _analyze_timeline(obs_fl, warm=150, end_frame=749)
    fp0 = _extract_profile_phase(obs_fl["profile"], "phase0")
    fp4 = _extract_profile_phase(obs_fl["profile"], "phase4")
    fpo = _extract_profile_phase(obs_fl["profile"], "other")
    fpa = _extract_profile_phase(obs_fl["profile"], "all")

    fl_ratio_p0 = tl_fl["phase0"]["mean"] / tl_fl["other"]["mean"] if tl_fl["other"]["mean"] > 0 else 0.0
    fl_ratio_p4 = tl_fl["phase4"]["mean"] / tl_fl["other"]["mean"] if tl_fl["other"]["mean"] > 0 else 0.0

    print(
        f"\n[TC-QA-230 flocking 100 (1 Hz)] preset={tl_fl['preset']} | speedup={tl_fl['xrt']:.2f}xRT "
        f"| all mean={tl_fl['all']['mean']:.3f} p95={tl_fl['all']['p95']:.3f} max={tl_fl['all']['max']:.3f} ms"
        f"\n  phase0: tl_mean={tl_fl['phase0']['mean']:.3f} (ratio={fl_ratio_p0:.2f}x) | outside={fp0['outside_agent']:.3f} ms | n_ss={fp0['n_ss']:.2f}"
        f"\n  phase4: tl_mean={tl_fl['phase4']['mean']:.3f} (ratio={fl_ratio_p4:.2f}x) | outside={fp4['outside_agent']:.3f} ms | n_hb={fp4['n_hb']:.2f}"
        f"\n  other : tl_mean={tl_fl['other']['mean']:.3f} | outside={fpo['outside_agent']:.3f} ms | n_ss={fpo['n_ss']:.2f} n_hb={fpo['n_hb']:.2f}"
        f"\n  all   : done={fpa['done_to_done']:.3f} tick={fpa['tick_total']:.3f} outside={fpa['outside_agent']:.3f} ms"
    )
    assert fp0["n_ss"] <= 5.0 and fp4["n_hb"] <= 5.0
    assert tl_fl["xrt"] >= 1.0, f"100대 flocking 1 Hz 실시간(1.0xRT) 미달: {tl_fl['xrt']:.2f}xRT"


def test_tc_qa_231_dof6_multi_agent_split_speedup_and_determinism(tmp_path: Path):
    """TC-QA-231: 대규모 Aerosonde 6-DoF 다중 Python Agent 분할(K=1/2/4) 배속 계측 및 분할 간 lockstep 결정성."""
    warm = 100
    meas = 500
    total_frames = warm + meas

    # --- 1) N=20: K=1 vs K=2 vs K=4 스케일링 + 분할 간 lockstep 완전 결정성 ---
    sc_20 = _make_dof6_scenario(20, seed=20261220)
    results_20: dict[int, dict] = {}
    snapshots_20: dict[int, dict] = {}

    for k in (1, 2, 4):
        obs = _run_stack(
            sc_20,
            frames=total_frames,
            tmp_path=tmp_path / f"dof6_n20_k{k}",
            n_agents=k,
            track_truth=True,
            timeout_s=240,
        )
        assert obs["core_rc"] == 0, obs["core_log"]
        assert obs["nan_count"] == 0
        for i in range(20):
            uid = f"uav-{i + 1:03d}"
            assert obs["alive_final"].get(uid) is True, f"N=20 K={k}: {uid} crashed"
            lo, hi = obs["alt_bounds"][uid]
            assert lo > 600.0 and hi < 2000.0, f"N=20 K={k}: {uid} alt={[lo, hi]}"
        m = _analyze_timeline(obs, warm=warm, end_frame=total_frames - 1)
        results_20[k] = m
        snapshots_20[k] = obs["last_frame"]
        gain = m["xrt"] / results_20[1]["xrt"] if 1 in results_20 and results_20[1]["xrt"] > 0 else 1.0
        print(
            f"\n[TC-QA-231 6-DoF N=20 K={k}] preset={m['preset']} | speedup={m['xrt']:.2f}xRT ({gain:.2f}x vs K=1) "
            f"| {m['ms_per_frame']:.2f} ms/frame (p95={m['all']['p95']:.2f}) "
            f"| Core={m['core_ms']:.2f} ms ({m['core_pct']:.1f}%) "
            f"| Agent={m['agent_ms']:.2f} ms ({m['agent_pct']:.1f}%) "
            f"| Datalink={m['dl_ms']:.2f} ms"
        )

    # 분할 수(K=1 vs K=2 vs K=4)와 무관하게 최종 엔티티 상태 완전 일치(lockstep 결정성)
    assert snapshots_20[1] == snapshots_20[2], "N=20 K=1 vs K=2 lockstep 결정성 불일치"
    assert snapshots_20[1] == snapshots_20[4], "N=20 K=1 vs K=4 lockstep 결정성 불일치"

    # 다중 Agent 분할 배속 향상 확인 (K=4가 K=1 대비 최소 1.5배 이상 가속)
    assert results_20[2]["xrt"] > results_20[1]["xrt"] * 1.25, (results_20[1], results_20[2])
    assert results_20[4]["xrt"] > results_20[1]["xrt"] * 1.50, (results_20[1], results_20[4])

    # --- 2) N=40 (K=4) 및 N=50 (K=4) 대규모 6-DoF 실측 ---
    for n_uavs, min_xrt in ((40, 1.5), (50, 1.0)):
        sc_n = _make_dof6_scenario(n_uavs, seed=20261200 + n_uavs)
        obs = _run_stack(
            sc_n,
            frames=total_frames,
            tmp_path=tmp_path / f"dof6_n{n_uavs}_k4",
            n_agents=4,
            track_truth=True,
            timeout_s=240,
        )
        assert obs["core_rc"] == 0, obs["core_log"]
        assert obs["nan_count"] == 0
        for i in range(n_uavs):
            uid = f"uav-{i + 1:03d}"
            assert obs["alive_final"].get(uid) is True, f"N={n_uavs} K=4: {uid} crashed"
            lo, hi = obs["alt_bounds"][uid]
            assert lo > 600.0 and hi < 2000.0, f"N={n_uavs} K=4: {uid} alt={[lo, hi]}"
        m = _analyze_timeline(obs, warm=warm, end_frame=total_frames - 1)
        print(
            f"\n[TC-QA-231 6-DoF N={n_uavs} K=4] preset={m['preset']} | speedup={m['xrt']:.2f}xRT "
            f"| {m['ms_per_frame']:.2f} ms/frame (p95={m['all']['p95']:.2f}) "
            f"| Core={m['core_ms']:.2f} ms ({m['core_pct']:.1f}%) "
            f"| Agent={m['agent_ms']:.2f} ms ({m['agent_pct']:.1f}%) "
            f"| Datalink={m['dl_ms']:.2f} ms"
        )
        if "debug" in m["preset"].lower():
            min_xrt *= 0.4
        assert m["xrt"] >= min_xrt, f"N={n_uavs} K=4 6-DoF 배속 미달: {m['xrt']:.2f}xRT < {min_xrt}xRT"

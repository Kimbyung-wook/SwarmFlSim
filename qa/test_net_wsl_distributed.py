"""TC-QA-240: REQ-NET-001 Windows ↔ WSL2 이종 OS 양방향 분산 연산 E2E 검증 (DEC-010, DEC-027, DEC-109, DEC-141).

실제 Windows(msvc-release)와 WSL2 Ubuntu(26.04/24.04 LTS, linux 네이티브 C++ 및 Linux Python venv) 프로세스를
TCP/IP 경계(`tcp/<wsl_ip>:<port>`, `--no-multicast`)로 연결해 양방향 분산 실행을 검증한다:
- 시나리오 A: Windows(Core + Datalink + C2/WS 클라이언트) ↔ WSL2(Agent + Bridge + LA-CAL + late-join Gateway)
  · lockstep 완료(전원 생존, NaN=0)
  · Windows C2 TaskCommand → WSL2 Agent 수행 및 TaskStatus(EXECUTING/COMPLETED) 왕복
  · WSL2 late-join Gateway의 Windows Core `sim/ctrl/scenario`(DEC-109) + WSL2 Agent `sim/ctrl/agent_state`(O-54) 조회 복구
  · Windows WebSocket 클라이언트 ↔ WSL2 Bridge `ws://<wsl_ip>:<port>/bus` 실시간 `TruthFrame` 바이너리 수신
- 시나리오 B: WSL2 네이티브 Linux C++(Core + Datalink) ↔ Windows(Agent)
  · lockstep 완료(전원 생존, NaN=0), Windows Agent `NavigationReport`·`TaskStatus` 보고 및 `MoveTo` 임무 완료
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import re
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

from swarm.v1 import c2_pb2, common_pb2, link_pb2, options_pb2, sim_pb2, truth_pb2, vi_pb2
from swarm_api import BusConfig, keys, open_bus, protobuf_encoding
from swarm_api.geo import offset_geo
from swarm_bridge.frame import decode_frame
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from swarm_env import load_swarm_env, resolve_build_dir

load_swarm_env(ROOT)
S = common_pb2

_WSL_CFG_CACHE: tuple[str, str, str] | None = None


def _list_wsl_distros() -> list[str]:
    """설치된 WSL2 배포판 목록을 조회한다(UTF-16LE/ASCII 출력 모두 대응)."""
    try:
        res = subprocess.run(["wsl", "--list", "--quiet"], capture_output=True, timeout=10)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    if res.returncode != 0:
        return []
    raw = res.stdout
    if b"\x00" in raw:
        text = raw.decode("utf-16-le", errors="ignore")
    else:
        text = raw.decode("utf-8", errors="ignore")
    return [line.strip().lstrip("\ufeff") for line in text.splitlines() if line.strip().lstrip("\ufeff")]


def _pick_wsl_distro() -> str | None:
    load_swarm_env(ROOT)
    configured = os.environ.get("SWARM_WSL_DISTRO", "").strip()
    if configured:
        return configured
    distros = _list_wsl_distros()
    for preferred in ("Ubuntu-26.04", "Ubuntu-24.04"):
        if preferred in distros:
            return preferred
    for d in distros:
        if d.lower().startswith("ubuntu"):
            return d
    return distros[0] if distros else None


def _resolve_wsl_config() -> tuple[str, str, str]:
    """(distro, wsl_venv_py, wsl_build_dir)를 환경 변수 > swarm.env > 자동 탐지 순으로 해석한다."""
    global _WSL_CFG_CACHE
    if _WSL_CFG_CACHE is not None:
        return _WSL_CFG_CACHE

    load_swarm_env(ROOT)
    distro = _pick_wsl_distro()
    if not distro:
        pytest.skip("사용 가능한 WSL2 배포판이 없습니다 (SWARM_WSL_DISTRO 설정 필요)")

    env_py = os.environ.get("SWARM_WSL_PY", "").strip()
    env_build = os.environ.get("SWARM_WSL_BUILD", "").strip()
    wsl_repo = _win_to_wsl_path(ROOT)

    if env_py and env_build:
        _WSL_CFG_CACHE = (distro, env_py, env_build)
        return _WSL_CFG_CACHE

    detect_script = (
        f'PY="{env_py}"; '
        'if [ -z "$PY" ]; then '
        '  for c in "$HOME/swarm_wsl26_venv/bin/python" "$HOME/swarm_wsl_venv/bin/python" '
        f'"{wsl_repo}/.venv-linux/bin/python" "{wsl_repo}/.venv/bin/python"; do '
        '    if [ -x "$c" ]; then PY="$c"; break; fi; '
        '  done; '
        'fi; '
        f'BD="{env_build}"; '
        'if [ -z "$BD" ]; then '
        '  for c in "$HOME/build-linux26-dds" "$HOME/build-linux-release" '
        f'"{wsl_repo}/build/linux-release" "{wsl_repo}/build/linux-debug"; do '
        '    if [ -x "$c/core/swarm_core" ] && [ -x "$c/datalink/swarm_datalink" ]; then BD="$c"; break; fi; '
        '  done; '
        'fi; '
        'printf "PY=%s\nBD=%s\n" "$PY" "$BD"'
    )
    try:
        res = subprocess.run(
            ["wsl", "-d", distro, "--", "bash", "-lc", detect_script],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pytest.skip(f"WSL2({distro})를 실행할 수 없습니다")
    if res.returncode != 0:
        pytest.skip(f"WSL2({distro}) 경로 탐지 실패: {res.stderr.strip()}")

    found: dict[str, str] = {}
    for line in res.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            found[k.strip()] = v.strip()
    wsl_py = found.get("PY", "")
    wsl_build = found.get("BD", "")
    if not wsl_py or not wsl_build:
        pytest.skip(
            f"WSL2({distro}) Python venv 또는 Linux 빌드를 찾지 못했습니다 "
            f"(SWARM_WSL_PY={wsl_py!r}, SWARM_WSL_BUILD={wsl_build!r}; swarm.env 확인)"
        )
    _WSL_CFG_CACHE = (distro, wsl_py, wsl_build)
    return _WSL_CFG_CACHE


def _win_to_wsl_path(p: Path) -> str:
    resolved = p.resolve()
    drive = resolved.drive.rstrip(":").lower()
    rest = resolved.as_posix().split(":", 1)[-1].lstrip("/")
    return f"/mnt/{drive}/{rest}"


def _free_ports(count: int) -> list[int]:
    """Windows에서 동시 소켓 바인딩으로 충돌·제외 대역 없는 포트 count개를 확보한다."""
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


def _wsl_free_ports(count: int) -> list[int]:
    """WSL2 내부에서 동시 바인딩으로 충돌 없는 포트 count개를 확보한다."""
    wsl_distro, wsl_py, _ = _resolve_wsl_config()
    code = (
        "import socket, json; "
        f"ss=[socket.socket() for _ in range({count})]; "
        "[s.bind(('0.0.0.0', 0)) for s in ss]; "
        "ps=[s.getsockname()[1] for s in ss]; "
        "[s.close() for s in ss]; "
        "print(json.dumps(ps))"
    )
    out = subprocess.check_output(
        ["wsl", "-d", wsl_distro, "--", wsl_py, "-c", code],
        text=True,
        timeout=15,
    )
    return [int(x) for x in json.loads(out.strip())]


def _detect_win_wsl_env() -> tuple[Path, str]:
    """Windows 빌드·WSL2 배포판·Linux 빌드·eth0 IP 존재를 확인하고 (win_build_dir, wsl_ip)를 돌려준다."""
    if os.name != "nt":
        pytest.skip("Windows 호스트 전용 Win↔WSL2 분산 E2E 시험")

    load_swarm_env(ROOT)
    win_bd = resolve_build_dir(ROOT, default_rel="build/msvc-release")
    if not (
        (win_bd / "core" / "swarm_core.exe").is_file()
        and (win_bd / "datalink" / "swarm_datalink.exe").is_file()
    ):
        pytest.skip("Windows swarm_core.exe / swarm_datalink.exe 빌드가 없습니다")

    wsl_distro, wsl_py, wsl_build = _resolve_wsl_config()
    probe_cmd = (
        f"test -x {wsl_build}/core/swarm_core && "
        f"test -x {wsl_build}/datalink/swarm_datalink && "
        f"test -x {wsl_py} && "
        "ip -4 -o addr show dev eth0"
    )
    try:
        res = subprocess.run(
            ["wsl", "-d", wsl_distro, "--", "bash", "-lc", probe_cmd],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pytest.skip(f"WSL2({wsl_distro})를 실행할 수 없습니다")
    if res.returncode != 0:
        pytest.skip(f"WSL2({wsl_distro}) Linux 빌드/venv/eth0 미구성: {res.stderr.strip()}")

    m = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)/", res.stdout)
    if not m:
        pytest.skip(f"WSL2 eth0 IPv4 추출 실패: {res.stdout.strip()}")
    wsl_ip = m.group(1)
    if wsl_ip.startswith("127."):
        pytest.skip(f"WSL2 eth0 IPv4가 loopback입니다: {wsl_ip}")
    return win_bd, wsl_ip


def _stop_win_procs(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    for p in procs:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def _stop_wsl_run(wsl_tmp: str, wsl_procs: list[subprocess.Popen]) -> None:
    """WSL2 측 기록된 PID 전체를 SIGKILL 정리하고 임시 디렉터리를 삭제한다."""
    wsl_distro, _, _ = _resolve_wsl_config()
    cleanup = (
        f"if [ -f {wsl_tmp}/pids ]; then "
        f"xargs -r kill -9 < {wsl_tmp}/pids 2>/dev/null || true; "
        f"fi; rm -rf {wsl_tmp}"
    )
    subprocess.run(["wsl", "-d", wsl_distro, "--", "bash", "-lc", cleanup], capture_output=True, timeout=15)
    _stop_win_procs(wsl_procs)


def _spawn_wsl(wsl_tmp: str, log_path: Path, cmd_body: str, cwd_wsl: str | None = None) -> subprocess.Popen:
    """WSL2 프로세스를 실행하고 Linux PID를 wsl_tmp/pids에 기록한다."""
    wsl_distro, _, _ = _resolve_wsl_config()
    cd_part = f"cd {cwd_wsl} && " if cwd_wsl else ""
    ld_part = 'if [ -d "$HOME/zenoh/lib" ]; then export LD_LIBRARY_PATH="$HOME/zenoh/lib:${LD_LIBRARY_PATH:-}"; fi; '
    script = f"{ld_part}mkdir -p {wsl_tmp} && echo $$ >> {wsl_tmp}/pids && {cd_part}exec {cmd_body}"
    log_f = open(log_path, "wb")
    proc = subprocess.Popen(
        ["wsl", "-d", wsl_distro, "--", "bash", "-lc", script],
        stdin=subprocess.DEVNULL,
        stdout=log_f,
        stderr=subprocess.STDOUT,
    )
    proc._log_handle = log_f  # type: ignore[attr-defined]
    return proc


def _spawn_wsl_router(wsl_tmp: str, log_path: Path, listen_port: int) -> subprocess.Popen:
    """WSL2 측 Zenoh Router 프로세스 기동 (tcp/0.0.0.0:<listen_port>, --no-multicast)."""
    wsl_distro, wsl_py, _ = _resolve_wsl_config()
    router_py = (
        "import signal, time; "
        "from swarm_api import BusConfig, open_bus; "
        f"b = open_bus(BusConfig(backend='zenoh', zenoh_mode='router', listen=['tcp/0.0.0.0:{listen_port}'], multicast_scouting=False)); "
        "print('ROUTER_READY', flush=True); "
        "stop = False\n"
        "def _h(*_): global stop; stop = True\n"
        "signal.signal(signal.SIGTERM, _h); signal.signal(signal.SIGINT, _h)\n"
        "while not stop: time.sleep(0.1)\n"
        "b.close()\n"
    )
    script_path = f"{wsl_tmp}/router.py"
    subprocess.run(
        ["wsl", "-d", wsl_distro, "--", "bash", "-lc", f"mkdir -p {wsl_tmp} && cat <<'EOF' > {script_path}\n{router_py}EOF"],
        check=True,
        timeout=15,
    )
    return _spawn_wsl(wsl_tmp, log_path, f"{wsl_py} {script_path}")


def _wait_tcp(host: str, port: int, timeout_s: float = 15.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError(f"TCP endpoint {host}:{port} not reachable within {timeout_s}s")


def _wait_log_contains(log_path: Path, needle: str, timeout_s: float = 15.0) -> str:
    deadline = time.monotonic() + timeout_s
    last = ""
    while time.monotonic() < deadline:
        if log_path.is_file():
            last = log_path.read_text(encoding="utf-8", errors="replace")
            if needle in last:
                return last
        time.sleep(0.1)
    raise TimeoutError(f"{log_path.name} did not contain {needle!r} within {timeout_s}s:\n{last}")


def _make_distributed_scenario(name: str, *, with_initial_move: bool = False) -> dict:
    """2기 UAV + 1 GCS 분산 검증 시나리오."""
    lat0, lon0 = 37.50, 128.45
    lat_u2, lon_u2 = offset_geo(lat0, lon0, 0.0, 250.0)
    wp_lat, wp_lon = offset_geo(lat0, lon0, 110.0, 0.0)
    tasks: list[dict] = [
        {
            "task_id": "hold-u2-active",
            "assignees": ["uav-002"],
            "hold": {"radius_m": 250.0},
        }
    ]
    if with_initial_move:
        tasks.insert(
            0,
            {
                "task_id": "wsl-core-move",
                "assignees": ["uav-001"],
                "move_to": {
                    "destination": {"lat_deg": float(wp_lat), "lon_deg": float(wp_lon), "alt_m": 1000.0},
                    "speed_mps": 25.0,
                },
            },
        )
    return {
        "schema_version": "0.1",
        "name": name,
        "map": {
            "origin": {"lat_deg": lat0, "lon_deg": lon0, "alt_m": 0.0},
            "extent": {"south_deg": 37.2, "north_deg": 37.8, "west_deg": 128.1, "east_deg": 128.8},
        },
        "run": {"mode": "lockstep", "frame_hz": 50, "seed": 20261225, "rate": 1.0, "duration_s": 60.0},
        "entities": [
            {
                "id": "gcs-01",
                "kind": "gcs",
                "side": "blue",
                "dynamics": "static",
                "initial": {"position": {"lat_deg": lat0, "lon_deg": lon0, "alt_m": 100.0}},
                "link_profile": "ideal",
            },
            {
                "id": "uav-001",
                "kind": "uav",
                "side": "blue",
                "dynamics": "dof2",
                "airframe": "skywalker_x8",
                "initial": {
                    "position": {"lat_deg": lat0, "lon_deg": lon0, "alt_m": 1000.0},
                    "velocity_ned_mps": {"x": 25.0, "y": 0.0, "z": 0.0},
                },
                "autonomy": {"ma_plugin": "waypoint", "ma_params": {"acceptance_m": 60.0, "speed_mps": 25.0}},
                "link_profile": "ideal",
                "controlling_gcs": "gcs-01",
            },
            {
                "id": "uav-002",
                "kind": "uav",
                "side": "blue",
                "dynamics": "dof2",
                "airframe": "skywalker_x8",
                "initial": {
                    "position": {"lat_deg": float(lat_u2), "lon_deg": float(lon_u2), "alt_m": 1000.0},
                    "velocity_ned_mps": {"x": 25.0, "y": 0.0, "z": 0.0},
                },
                "autonomy": {"ma_plugin": "waypoint", "ma_params": {"hold_radius_m": 250.0, "speed_mps": 25.0}},
                "link_profile": "ideal",
                "controlling_gcs": "gcs-01",
            },
        ],
        "mission_plan": {"plan_id": f"plan-{name}", "tasks": tasks},
    }


async def _ws_collect_truth(ws_url: str, target_count: int = 5, timeout_s: float = 15.0) -> tuple[dict, list[int]]:
    """Windows WebSocket 클라이언트로 WSL2 Bridge(/bus)에 접속해 welcome과 TruthFrame 프레임을 수집한다."""
    import websockets

    frames: list[int] = []
    async with websockets.connect(ws_url, open_timeout=5.0) as ws:
        await ws.send(json.dumps({"op": "hello", "client": "win-ws-1", "role": "observer"}))
        welcome = json.loads(await asyncio.wait_for(ws.recv(), timeout=5.0))
        await ws.send(json.dumps({"op": "sub", "id": 1, "key": "truth/state", "max_hz": 10}))
        deadline = time.monotonic() + timeout_s
        while len(frames) < target_count and time.monotonic() < deadline:
            rem = max(0.1, deadline - time.monotonic())
            raw = await asyncio.wait_for(ws.recv(), timeout=rem)
            if isinstance(raw, bytes):
                key, _enc, payload = decode_frame(raw)
                if key == "truth/state":
                    tf = truth_pb2.TruthFrame.FromString(payload)
                    if len(tf.entities) >= 3:
                        frames.append(tf.header.frame)
    return welcome, frames


# ---------------------------------------------------------------------------
# 시나리오 A: Windows(Core + Datalink + C2/WS) ↔ WSL2(Agent + Bridge + LA-CAL + late-join Gateway)
# ---------------------------------------------------------------------------

def test_tc_qa_240_win_core_wsl_agent_bridge_gateway(tmp_path: Path):
    """TC-QA-240 (A): Windows Core/Datalink ↔ WSL2 Agent/Bridge/LA-CAL/late-join Gateway 양방향 분산 E2E."""
    win_bd, wsl_ip = _detect_win_wsl_env()
    _, wsl_py, _ = _resolve_wsl_config()
    core_exe = str(win_bd / "core" / "swarm_core.exe")
    dl_exe = str(win_bd / "datalink" / "swarm_datalink.exe")

    p_router, p_ws, p_lacal_ws, p_lacal_adm = _wsl_free_ports(4)
    _ = _free_ports(2)  # Windows 소켓 헬스 확인
    wsl_tmp = f"/tmp/tc_qa_240_a_{uuid.uuid4().hex[:8]}"
    wsl_repo = _win_to_wsl_path(ROOT)
    wsl_lacal_root = f"{wsl_repo}/third_party/agra_lacal"

    sc_dict = _make_distributed_scenario("tc-qa-240-a", with_initial_move=False)
    sc_msg = to_proto(from_dict(sc_dict))
    sc_msg.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_msg.run.rate = 1.0
    del sc_msg.run.participants[:]
    sc_msg.run.participants.extend(["datalink-0", "agent-0"])
    pb_path = tmp_path / "scenario_a.pb"
    pb_path.write_bytes(sc_msg.SerializeToString())

    # WSL2 LA-CAL 서버 설정 생성
    lacal_yaml = (
        f"server_id: calsrv-wsl-e2e\n"
        f"system_uuid: 2a7d4c1e-6b0f-4e3a-9c55-0d8e7f1a2b30\n"
        f"system_label: SWARM-WSL-GW\n"
        f"listen: {{host: 127.0.0.1, port: {p_lacal_ws}}}\n"
        f"admin: {{host: 127.0.0.1, port: {p_lacal_adm}}}\n"
        f"schema:\n"
        f"  path: schema/A-GRA_MessageDefinitions_v6_0_a.xsd\n"
        f"  versions: [\"006.0.ASK\"]\n"
        f"owp_versions: [\"1.0\"]\n"
        f"allowed_topics: [\"swarm.*\"]\n"
        f"accept_unknown_services: false\n"
        f"backend: {{type: local}}\n"
        f"graph: {{inactive_after_s: 10}}\n"
        f"services:\n"
        f"  swarm_gateway:\n"
        f"    service: 6c0b0f8e-3d2a-4f1b-8e47-91a3c5d7e201\n"
        f"    declared:\n"
        f"      pub: [MA_TxDataPayloadCommand@swarm.vi, MA_TxDataPayloadCommand@swarm.c2, "
        f"MA_TxDataPayloadCommand@swarm.p2p, MA_TxDataPayloadCommand@swarm.ms]\n"
        f"      sub: [MA_RxDataPayload@swarm.c2, MA_RxDataPayload@swarm.mp]\n"
    )
    lacal_cfg_win = tmp_path / "lacal_a.yaml"
    lacal_cfg_win.write_text(lacal_yaml, encoding="utf-8")
    lacal_cfg_wsl = _win_to_wsl_path(lacal_cfg_win)

    win_procs: list[subprocess.Popen] = []
    wsl_procs: list[subprocess.Popen] = []
    win_logs = []
    bus = None
    subs = []

    lock = threading.Lock()
    obs = {
        "nan_count": 0,
        "last_frame": -1,
        "alive_final": {},
        "task_states": {},
        "nav_count": 0,
    }
    frame_ready = threading.Event()

    try:
        # 1) WSL2 Zenoh Router 기동 및 Windows → WSL2 TCP 도달 확인
        wsl_procs.append(_spawn_wsl_router(wsl_tmp, tmp_path / "wsl_router.log", p_router))
        _wait_tcp(wsl_ip, p_router, timeout_s=15.0)

        # 2) WSL2 Agent, Bridge, LA-CAL Server 기동
        wsl_procs.append(_spawn_wsl(
            wsl_tmp, tmp_path / "wsl_agent.log",
            f"{wsl_py} -u -m swarm_agent.cli --participant agent-0 --no-multicast --connect tcp/127.0.0.1:{p_router}",
        ))
        wsl_procs.append(_spawn_wsl(
            wsl_tmp, tmp_path / "wsl_bridge.log",
            f"{wsl_py} -u -m swarm_bridge.cli --host 0.0.0.0 --port {p_ws} --no-multicast --connect tcp/127.0.0.1:{p_router}",
        ))
        wsl_procs.append(_spawn_wsl(
            wsl_tmp, tmp_path / "wsl_lacal.log",
            f"{wsl_py} -u -m swarm_gateway.lacal_server --config {lacal_cfg_wsl}",
            cwd_wsl=wsl_lacal_root,
        ))
        _wait_tcp(wsl_ip, p_ws, timeout_s=15.0)
        _wait_log_contains(tmp_path / "wsl_agent.log", "participant=agent-0 ready", timeout_s=20.0)
        _wait_log_contains(tmp_path / "wsl_lacal.log", "CAL Server", timeout_s=25.0)
        time.sleep(0.5)  # Zenoh 라우터 구독 전파 안정화

        # 3) Windows Observer Bus → WSL2 Router 접속
        bus = open_bus(BusConfig(
            backend="zenoh",
            zenoh_mode="peer",
            connect=[f"tcp/{wsl_ip}:{p_router}"],
            multicast_scouting=False,
        ))

        def _on_truth(s):
            tf = truth_pb2.TruthFrame.FromString(s.payload)
            with lock:
                alive = {}
                for e in tf.entities:
                    p = e.kinematics.position
                    v = e.kinematics.velocity_ned_mps
                    if not all(math.isfinite(x) for x in (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y, v.z)):
                        obs["nan_count"] += 1
                    alive[e.id] = e.alive
                if tf.header.frame >= obs["last_frame"]:
                    obs["last_frame"] = tf.header.frame
                    obs["alive_final"] = alive
                if tf.header.frame >= 40:
                    frame_ready.set()

        def _on_task_status(s):
            env = link_pb2.LinkEnvelope.FromString(s.payload)
            st = c2_pb2.TaskStatus.FromString(env.payload)
            with lock:
                obs["task_states"].setdefault(st.task_id, []).append(st.state)

        def _on_nav(s):
            with lock:
                obs["nav_count"] += 1

        subs = [
            bus.subscribe("truth/state", _on_truth),
            bus.subscribe("swarm/gcs-01/rx/c2/TaskStatus", _on_task_status),
            bus.subscribe("swarm/gcs-01/rx/vi/NavigationReport", _on_nav),
        ]

        # 4) Windows Datalink + Windows Core 기동 (lockstep 1xRT, 550 프레임 = 11초)
        dl_log = open(tmp_path / "win_datalink.log", "wb")
        core_log = open(tmp_path / "win_core.log", "wb")
        win_logs.extend([dl_log, core_log])

        win_procs.append(subprocess.Popen(
            [dl_exe, "--participant", "datalink-0", "--no-multicast", "--connect", f"tcp/{wsl_ip}:{p_router}"],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=dl_log, stderr=subprocess.STDOUT,
        ))
        time.sleep(0.8)

        core_proc = subprocess.Popen(
            [
                core_exe, "--scenario", str(pb_path),
                "--autostart", "--mode", "lockstep", "--rate", "1.0", "--frames", "550",
                "--no-multicast", "--connect", f"tcp/{wsl_ip}:{p_router}",
            ],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=core_log, stderr=subprocess.STDOUT,
        )
        win_procs.append(core_proc)

        # 5) 실행 중(frame >= 40) Windows C2 TaskCommand 송신 + WSL2 late-join Gateway 기동
        assert frame_ready.wait(timeout=25.0), (
            f"Windows Core ↔ WSL2 Agent lockstep 미진행\n"
            f"CORE:\n{(tmp_path / 'win_core.log').read_text(encoding='utf-8', errors='replace')}\n"
            f"AGENT:\n{(tmp_path / 'wsl_agent.log').read_text(encoding='utf-8', errors='replace')}"
        )

        # Windows C2 → WSL2 Agent TaskCommand(MoveTo 110m 북쪽) 송신
        wp_lat, wp_lon = offset_geo(37.50, 128.45, 130.0, 0.0)
        cmd = c2_pb2.TaskCommand(task_id="win-c2-move", assignees=["uav-001"])
        cmd.move_to.destination.lat_deg = float(wp_lat)
        cmd.move_to.destination.lon_deg = float(wp_lon)
        cmd.move_to.destination.alt_m = 1000.0
        cmd.move_to.speed_mps = 25.0
        cmd.header.source = "gcs-01"
        env = link_pb2.LinkEnvelope(
            dst=["uav-001"],
            iface=options_pb2.L1_INTERFACE_C2,
            msg_type=cmd.DESCRIPTOR.full_name,
            payload=cmd.SerializeToString(),
        )
        env.header.source = "gcs-01"
        bus.put(
            keys.tx("gcs-01", keys.Iface.C2, "TaskCommand"),
            env.SerializeToString(),
            protobuf_encoding(env.DESCRIPTOR.full_name),
        )

        # WSL2 late-join Gateway 기동 → Windows Core sim/ctrl/scenario(DEC-109) + WSL2 Agent sim/ctrl/agent_state(O-54) 조회
        wsl_procs.append(_spawn_wsl(
            wsl_tmp, tmp_path / "wsl_gateway.log",
            f"{wsl_py} -m swarm_gateway --transport lacal --gcs gcs-01 "
            f"--lacal ws://127.0.0.1:{p_lacal_ws} --lacal-admin http://127.0.0.1:{p_lacal_adm} "
            f"--no-multicast --connect tcp/127.0.0.1:{p_router} "
            f"--scenario-query-attempts 10 --scenario-query-interval 0.5",
        ))

        # 6) Windows WebSocket 클라이언트 → WSL2 Bridge 실시간 TruthFrame 수신
        welcome, ws_frames = asyncio.run(_ws_collect_truth(f"ws://{wsl_ip}:{p_ws}/bus", target_count=5, timeout_s=15.0))

        # 7) Windows Core 정상 종료 대기
        rc = core_proc.wait(timeout=60)
        time.sleep(0.5)
    finally:
        for sub in subs:
            sub.close()
        if bus is not None:
            bus.close()
        _stop_win_procs(win_procs)
        _stop_wsl_run(wsl_tmp, wsl_procs)
        for lg in win_logs:
            lg.close()
        for p in wsl_procs:
            lh = getattr(p, "_log_handle", None)
            if lh is not None:
                lh.close()

    core_log_txt = (tmp_path / "win_core.log").read_text(encoding="utf-8", errors="replace")
    gw_log_txt = (tmp_path / "wsl_gateway.log").read_text(encoding="utf-8", errors="replace")

    assert rc == 0, core_log_txt
    assert obs["nan_count"] == 0, f"NaN 발생: {obs['nan_count']}"
    assert obs["alive_final"].get("uav-001") is True and obs["alive_final"].get("uav-002") is True, obs["alive_final"]

    # Windows C2 TaskCommand → WSL2 Agent 왕복 검증
    move_states = obs["task_states"].get("win-c2-move", [])
    assert S.COMMAND_STATE_EXECUTING in move_states, f"win-c2-move EXECUTING 미관측: {obs['task_states']}"
    assert S.COMMAND_STATE_COMPLETED in move_states, f"win-c2-move COMPLETED 미관측: {obs['task_states']}"

    # WSL2 late-join Gateway의 DEC-109(sim/ctrl/scenario) & O-54(sim/ctrl/agent_state) 복구 검증
    assert "by query" in gw_log_txt and "scenario 'tc-qa-240-a'" in gw_log_txt, (
        f"WSL2 Gateway sim/ctrl/scenario query 미관측:\n{gw_log_txt}"
    )
    m_snap = re.search(r"agent_state snapshot applied (\d+) envelope\(s\)", gw_log_txt)
    assert m_snap is not None and int(m_snap.group(1)) >= 1, (
        f"WSL2 Gateway sim/ctrl/agent_state 스냅샷 복구 미관측:\n{gw_log_txt}"
    )

    # Windows WebSocket 클라이언트 ↔ WSL2 Bridge 실시간 TruthFrame 검증
    assert welcome.get("op") == "welcome" and welcome.get("protocol") == 1, welcome
    assert len(ws_frames) >= 5, f"Bridge TruthFrame 수신 부족: {ws_frames}"

    print(
        f"\n[TC-QA-240 Scenario A] Win(Core+DL+WS) <-> WSL2({wsl_ip}, Agent+Bridge+LA-CAL+GW) | "
        f"last_frame={obs['last_frame']} nav={obs['nav_count']} win_c2_states={move_states} "
        f"gw_agent_state_envelopes={m_snap.group(1)} ws_truth_frames={len(ws_frames)}({ws_frames[:5]})",
        flush=True,
    )


# ---------------------------------------------------------------------------
# 시나리오 B: WSL2 네이티브 Linux C++(Core + Datalink) ↔ Windows(Agent)
# ---------------------------------------------------------------------------

def test_tc_qa_240_wsl_core_datalink_win_agent(tmp_path: Path):
    """TC-QA-240 (B): WSL2 Linux C++ Core/Datalink ↔ Windows Agent 역방향 이종 OS 분산 E2E."""
    _, wsl_ip = _detect_win_wsl_env()
    _, _, wsl_build = _resolve_wsl_config()

    (p_router,) = _wsl_free_ports(1)
    _ = _free_ports(1)
    wsl_tmp = f"/tmp/tc_qa_240_b_{uuid.uuid4().hex[:8]}"

    sc_dict = _make_distributed_scenario("tc-qa-240-b", with_initial_move=True)
    sc_msg = to_proto(from_dict(sc_dict))
    sc_msg.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_msg.run.rate = 0.0
    del sc_msg.run.participants[:]
    sc_msg.run.participants.extend(["datalink-0", "agent-0"])
    pb_win = tmp_path / "scenario_b.pb"
    pb_win.write_bytes(sc_msg.SerializeToString())
    pb_wsl = _win_to_wsl_path(pb_win)

    win_procs: list[subprocess.Popen] = []
    wsl_procs: list[subprocess.Popen] = []
    win_logs = []
    bus = None
    subs = []

    lock = threading.Lock()
    obs = {
        "nan_count": 0,
        "first_frame": None,
        "last_frame": -1,
        "first_lat": {},
        "last_lat": {},
        "alive_final": {},
        "task_states": {},
        "nav_reports": 0,
    }

    try:
        # 1) WSL2 Zenoh Router 기동
        wsl_procs.append(_spawn_wsl_router(wsl_tmp, tmp_path / "wsl_router.log", p_router))
        _wait_tcp(wsl_ip, p_router, timeout_s=15.0)

        # 2) Windows Observer Bus → WSL2 Router 접속
        bus = open_bus(BusConfig(
            backend="zenoh",
            zenoh_mode="peer",
            connect=[f"tcp/{wsl_ip}:{p_router}"],
            multicast_scouting=False,
        ))

        def _on_truth(s):
            tf = truth_pb2.TruthFrame.FromString(s.payload)
            fnum = tf.header.frame
            with lock:
                alive = {}
                lats = {}
                for e in tf.entities:
                    p = e.kinematics.position
                    v = e.kinematics.velocity_ned_mps
                    if not all(math.isfinite(x) for x in (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y, v.z)):
                        obs["nan_count"] += 1
                    alive[e.id] = e.alive
                    lats[e.id] = float(p.lat_deg)
                if obs["first_frame"] is None or fnum < obs["first_frame"]:
                    obs["first_frame"] = fnum
                    obs["first_lat"] = lats
                if fnum >= obs["last_frame"]:
                    obs["last_frame"] = fnum
                    obs["last_lat"] = lats
                    obs["alive_final"] = alive

        def _on_task_status(s):
            env = link_pb2.LinkEnvelope.FromString(s.payload)
            st = c2_pb2.TaskStatus.FromString(env.payload)
            with lock:
                obs["task_states"].setdefault(st.task_id, []).append(st.state)

        def _on_nav(s):
            env = link_pb2.LinkEnvelope.FromString(s.payload)
            _ = vi_pb2.NavigationReport.FromString(env.payload)
            with lock:
                obs["nav_reports"] += 1

        subs = [
            bus.subscribe("truth/state", _on_truth),
            bus.subscribe("swarm/gcs-01/rx/c2/TaskStatus", _on_task_status),
            bus.subscribe("swarm/gcs-01/rx/vi/NavigationReport", _on_nav),
        ]

        # 3) WSL2 네이티브 Linux C++ Datalink + Windows Python Agent 기동
        wsl_procs.append(_spawn_wsl(
            wsl_tmp, tmp_path / "wsl_datalink.log",
            f"{wsl_build}/datalink/swarm_datalink --participant datalink-0 --no-multicast --connect tcp/127.0.0.1:{p_router}",
        ))
        ag_log = open(tmp_path / "win_agent.log", "wb")
        win_logs.append(ag_log)
        ag_env = dict(os.environ)
        ag_env["PYTHONUNBUFFERED"] = "1"
        win_procs.append(subprocess.Popen(
            [
                sys.executable, "-u", "-m", "swarm_agent.cli",
                "--participant", "agent-0", "--no-multicast",
                "--connect", f"tcp/{wsl_ip}:{p_router}",
            ],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=ag_log, stderr=subprocess.STDOUT, env=ag_env,
        ))
        _wait_log_contains(tmp_path / "wsl_datalink.log", "waiting for sim/clock/tick", timeout_s=15.0)
        _wait_log_contains(tmp_path / "win_agent.log", "participant=agent-0 ready", timeout_s=20.0)
        time.sleep(0.5)  # Zenoh 라우터 구독 전파 안정화

        # 4) WSL2 네이티브 Linux C++ Core 기동 (50 Hz lockstep --rate 0, 400 프레임 = 8 s)
        t0 = time.perf_counter()
        wsl_core_proc = _spawn_wsl(
            wsl_tmp, tmp_path / "wsl_core.log",
            f"{wsl_build}/core/swarm_core --scenario {pb_wsl} "
            f"--autostart --mode lockstep --rate 0 --frames 400 "
            f"--no-multicast --connect tcp/127.0.0.1:{p_router}",
        )
        wsl_procs.append(wsl_core_proc)

        try:
            rc = wsl_core_proc.wait(timeout=60)
        except subprocess.TimeoutExpired as exc:
            raise AssertionError(
                f"WSL2 swarm_core timeout\n"
                f"CORE:\n{(tmp_path / 'wsl_core.log').read_text(encoding='utf-8', errors='replace')}\n"
                f"DL:\n{(tmp_path / 'wsl_datalink.log').read_text(encoding='utf-8', errors='replace')}\n"
                f"AGENT:\n{(tmp_path / 'win_agent.log').read_text(encoding='utf-8', errors='replace')}"
            ) from exc
        wall_s = time.perf_counter() - t0
        time.sleep(0.5)
    finally:
        for sub in subs:
            sub.close()
        if bus is not None:
            bus.close()
        _stop_win_procs(win_procs)
        _stop_wsl_run(wsl_tmp, wsl_procs)
        for lg in win_logs:
            lg.close()
        for p in wsl_procs:
            lh = getattr(p, "_log_handle", None)
            if lh is not None:
                lh.close()

    wsl_core_log = (tmp_path / "wsl_core.log").read_text(encoding="utf-8", errors="replace")
    win_agent_log = (tmp_path / "win_agent.log").read_text(encoding="utf-8", errors="replace")

    assert rc == 0, f"WSL2 swarm_core rc={rc}\nCORE:\n{wsl_core_log}\nAGENT:\n{win_agent_log}"
    assert obs["nan_count"] == 0, f"NaN 발생: {obs['nan_count']}"
    assert obs["alive_final"].get("uav-001") is True and obs["alive_final"].get("uav-002") is True, obs["alive_final"]
    assert obs["nav_reports"] >= 2, f"Windows Agent NavigationReport 부족: {obs['nav_reports']}"

    move_states = obs["task_states"].get("wsl-core-move", [])
    assert S.COMMAND_STATE_EXECUTING in move_states and S.COMMAND_STATE_COMPLETED in move_states, (
        f"wsl-core-move 미완료: {obs['task_states']}"
    )
    assert obs["last_lat"]["uav-001"] > obs["first_lat"]["uav-001"] + 0.0005, (
        f"uav-001 북진 미관측: {obs['first_lat']['uav-001']} -> {obs['last_lat']['uav-001']}"
    )

    print(
        f"\n[TC-QA-240 Scenario B] WSL2({wsl_ip}, Linux Core+DL) <-> Win(Agent) | "
        f"frames={obs['last_frame']} wall={wall_s:.2f}s nav_reports={obs['nav_reports']} "
        f"move_states={move_states} uav1_lat={obs['first_lat']['uav-001']:.5f}->{obs['last_lat']['uav-001']:.5f}",
        flush=True,
    )

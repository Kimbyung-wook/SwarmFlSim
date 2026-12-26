"""TC-QA-243: Windows ↔ Linux(WSL2 Ubuntu 26.04 LTS) 크로스 OS `--l1-bus dds` 분산 E2E 검증 (IMP-API-033, DEC-142).

내부 버스(`truth/**`, `sim/**`, `onboard_batch/**`, `link/**`)는 Zenoh TCP(`--no-multicast`)로 연결하고,
A-GRA MA L1 경계(`swarm/*/tx/**`, `swarm/*/rx/**`)는 이종 OS 간 Cyclone DDS UDP RTPS(유니캐스트 XML `--dds-config`)로
양방향 분산 실행을 검증한다:
- 시나리오 A: Windows `Core + Datalink (--l1-bus dds --dds-reliable-all)` ↔
  WSL2 `Agent (--l1-bus dds --dds-reliable-all) + Gateway (--l1-bus dds) + agra_lacal`
  · lockstep 완료(전원 생존, NaN=0)
  · 외부 C2 → LA-CAL → Linux Gateway → DDS L1(Linux↔Win) → Windows Datalink → Linux Agent →
    `MA_TaskStatus` & `MA_PositionReport` 수신 및 공개 A-GRA 6.0a XSD 검증 통과
- 시나리오 B: WSL2 `Core + Datalink (--l1-bus dds --dds-reliable-all)` ↔
  Windows `Agent` (`build/win-dds-venv`, `--l1-bus dds --dds-reliable-all`)
  · lockstep 완료(전원 생존, NaN=0), 이종 OS DDS L1 경유 `NavigationReport`·`TaskStatus` 및 임무 수행 확인
"""
from __future__ import annotations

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

from swarm.v1 import c2_pb2, common_pb2, link_pb2, sim_pb2, truth_pb2, vi_pb2
from swarm_api import BusConfig, dds_available, open_bus
from swarm_api.geo import offset_geo
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from swarm_env import load_swarm_env, resolve_dds_build_dir  # noqa: E402

load_swarm_env(ROOT)
S = common_pb2

_ENV_CACHE: dict | None = None


def _win_to_wsl_path(p: Path) -> str:
    resolved = p.resolve()
    drive = resolved.drive.rstrip(":").lower()
    rest = resolved.as_posix().split(":", 1)[-1].lstrip("/")
    return f"/mnt/{drive}/{rest}"


def _list_wsl_distros() -> list[str]:
    try:
        res = subprocess.run(["wsl", "--list", "--quiet"], capture_output=True, timeout=10)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    if res.returncode != 0:
        return []
    raw = res.stdout
    text = raw.decode("utf-16-le", errors="ignore") if b"\x00" in raw else raw.decode("utf-8", errors="ignore")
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


def _make_dds_xml(local_ip: str, remote_ip: str) -> str:
    return (
        "<CycloneDDS><Domain><General>"
        f'<Interfaces><NetworkInterface address="{local_ip}"/></Interfaces>'
        "<AllowMulticast>false</AllowMulticast>"
        "</General><Discovery>"
        "<ParticipantIndex>auto</ParticipantIndex>"
        "<MaxAutoParticipantIndex>64</MaxAutoParticipantIndex>"
        "<Peers>"
        f'<Peer address="{local_ip}"/>'
        f'<Peer address="{remote_ip}"/>'
        "</Peers></Discovery></Domain></CycloneDDS>\n"
    )


def _detect_cross_os_dds_env() -> dict:
    """Windows DDS 빌드·win-dds-venv·WSL2 DDS 빌드·WSL2 venv·양측 IP를 자동 탐지한다."""
    global _ENV_CACHE
    if _ENV_CACHE is not None:
        return _ENV_CACHE

    if os.name != "nt":
        pytest.skip("Windows 호스트 전용 Win↔Linux 크로스 OS DDS E2E 시험")

    load_swarm_env(ROOT)
    win_bd = resolve_dds_build_dir(ROOT)
    if win_bd is None:
        pytest.skip("Windows SWARM_BUS_WITH_DDS=ON 빌드가 없습니다 (cmake --preset msvc-release-dds)")

    win_dds_py = ROOT / "build" / "win-dds-venv" / "Scripts" / "python.exe"
    if not win_dds_py.is_file():
        if dds_available():
            win_dds_py = Path(sys.executable)
        else:
            pytest.skip("Windows DDS Python 가상환경(build/win-dds-venv)이 없습니다")

    distro = _pick_wsl_distro()
    if not distro:
        pytest.skip("사용 가능한 WSL2 배포판이 없습니다")

    wsl_repo = _win_to_wsl_path(ROOT)
    env_py = os.environ.get("SWARM_WSL_PY", "").strip()
    env_bd = os.environ.get("SWARM_WSL_BUILD", "").strip()

    probe_py = (
        "import json, os, re, subprocess; from pathlib import Path\n"
        "home = Path.home()\n"
        f"wsl_repo = Path({wsl_repo!r})\n"
        f"py = {env_py!r}\n"
        "if not py:\n"
        "    for c in (home/'swarm_wsl26_venv/bin/python', home/'swarm_wsl_venv/bin/python', wsl_repo/'.venv-linux/bin/python'):\n"
        "        if c.is_file() and os.access(c, os.X_OK):\n"
        "            py = str(c); break\n"
        f"bd = {env_bd!r}\n"
        "if not bd:\n"
        "    for c in (home/'build-linux26-dds', home/'build-linux-dds', wsl_repo/'build/linux-dds', wsl_repo/'build/linux-release'):\n"
        "        cache = c/'CMakeCache.txt'\n"
        "        if (c/'core/swarm_core').is_file() and (c/'datalink/swarm_datalink').is_file() and cache.is_file() and 'SWARM_BUS_WITH_DDS:BOOL=ON' in cache.read_text(encoding='utf-8', errors='ignore'):\n"
        "            bd = str(c); break\n"
        "addr_out = subprocess.check_output(['ip', '-4', '-o', 'addr', 'show', 'dev', 'eth0'], text=True)\n"
        "m_wsl = re.search(r'inet\\s+(\\d+\\.\\d+\\.\\d+\\.\\d+)/', addr_out)\n"
        "rt_out = subprocess.check_output(['ip', 'route', 'show', 'default'], text=True)\n"
        "m_win = re.search(r'default\\s+via\\s+(\\d+\\.\\d+\\.\\d+\\.\\d+)', rt_out)\n"
        "print(json.dumps({'PY': py, 'BD': bd, 'WSL_IP': m_wsl.group(1) if m_wsl else '', 'WIN_IP': m_win.group(1) if m_win else ''}))\n"
    )
    try:
        res = subprocess.run(
            ["wsl", "-d", distro, "--", "python3", "-c", probe_py],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pytest.skip(f"WSL2({distro})를 실행할 수 없습니다")
    if res.returncode != 0:
        pytest.skip(f"WSL2({distro}) 환경 탐지 실패: {res.stderr.strip()}")

    kv = json.loads(res.stdout.strip())

    wsl_py = kv.get("PY", "")
    wsl_bd = kv.get("BD", "")
    wsl_ip = kv.get("WSL_IP", "")
    win_ip = kv.get("WIN_IP", "")
    if not (wsl_py and wsl_bd and wsl_ip and win_ip):
        pytest.skip(f"WSL2({distro}) DDS 환경 미구성: {kv}")
    if wsl_ip.startswith("127.") or win_ip.startswith("127."):
        pytest.skip(f"비루프백 WSL2/vEthernet IP 필요: wsl={wsl_ip}, win={win_ip}")

    _ENV_CACHE = {
        "win_bd": win_bd,
        "win_dds_py": win_dds_py,
        "distro": distro,
        "wsl_py": wsl_py,
        "wsl_bd": wsl_bd,
        "wsl_ip": wsl_ip,
        "win_ip": win_ip,
        "wsl_repo": wsl_repo,
    }
    return _ENV_CACHE


def _wsl_free_ports(env_info: dict, count: int) -> list[int]:
    code = (
        "import socket, json; "
        f"ss=[socket.socket() for _ in range({count})]; "
        "[s.bind(('0.0.0.0', 0)) for s in ss]; "
        "ps=[s.getsockname()[1] for s in ss]; "
        "[s.close() for s in ss]; "
        "print(json.dumps(ps))"
    )
    out = subprocess.check_output(
        ["wsl", "-d", env_info["distro"], "--", env_info["wsl_py"], "-c", code],
        text=True,
        timeout=15,
    )
    return [int(x) for x in json.loads(out.strip())]


def _stop_win_procs(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    for p in procs:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def _stop_wsl_run(env_info: dict, wsl_tmp: str, wsl_procs: list[subprocess.Popen]) -> None:
    cleanup = (
        f"if [ -f {wsl_tmp}/pids ]; then "
        f"xargs -r kill -9 < {wsl_tmp}/pids 2>/dev/null || true; "
        f"fi; rm -rf {wsl_tmp}"
    )
    subprocess.run(["wsl", "-d", env_info["distro"], "--", "bash", "-lc", cleanup], capture_output=True, timeout=15)
    _stop_win_procs(wsl_procs)


def _spawn_wsl(
    env_info: dict,
    wsl_tmp: str,
    log_path: Path,
    cmd_body: str,
    cwd_wsl: str | None = None,
) -> subprocess.Popen:
    cd_part = f"cd {cwd_wsl} && " if cwd_wsl else ""
    ld_part = 'if [ -d "$HOME/zenoh/lib" ]; then export LD_LIBRARY_PATH="$HOME/zenoh/lib:${LD_LIBRARY_PATH:-}"; fi; '
    script = f"{ld_part}mkdir -p {wsl_tmp} && echo $$ >> {wsl_tmp}/pids && {cd_part}exec {cmd_body}"
    log_f = open(log_path, "wb")
    proc = subprocess.Popen(
        ["wsl", "-d", env_info["distro"], "--", "bash", "-lc", script],
        stdin=subprocess.DEVNULL,
        stdout=log_f,
        stderr=subprocess.STDOUT,
    )
    proc._log_handle = log_f  # type: ignore[attr-defined]
    return proc


def _spawn_wsl_router(env_info: dict, wsl_tmp: str, log_path: Path, listen_port: int) -> subprocess.Popen:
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
        ["wsl", "-d", env_info["distro"], "--", "bash", "-lc", f"mkdir -p {wsl_tmp} && cat <<'EOF' > {script_path}\n{router_py}EOF"],
        check=True,
        timeout=15,
    )
    return _spawn_wsl(env_info, wsl_tmp, log_path, f"{env_info['wsl_py']} {script_path}")


def _wait_tcp(host: str, port: int, timeout_s: float = 15.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError(f"TCP endpoint {host}:{port} not reachable within {timeout_s}s")


def _wait_log_contains(log_path: Path, needle: str, timeout_s: float = 20.0) -> str:
    deadline = time.monotonic() + timeout_s
    last = ""
    while time.monotonic() < deadline:
        if log_path.is_file():
            last = log_path.read_text(encoding="utf-8", errors="replace")
            if needle in last:
                return last
        time.sleep(0.1)
    raise TimeoutError(f"{log_path.name} did not contain {needle!r} within {timeout_s}s:\n{last}")


def _make_scenario(name: str, *, with_initial_move: bool = False) -> dict:
    lat0, lon0 = 37.50, 128.45
    lat_u2, lon_u2 = offset_geo(lat0, lon0, 0.0, 250.0)
    wp_lat, wp_lon = offset_geo(lat0, lon0, 110.0, 0.0)
    tasks: list[dict] = [
        {
            "task_id": "hold-u2-dds",
            "assignees": ["uav-002"],
            "hold": {"radius_m": 250.0},
        }
    ]
    if with_initial_move:
        tasks.insert(
            0,
            {
                "task_id": "cross-os-b-move",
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


# ---------------------------------------------------------------------------
# 시나리오 A: Windows(Core + Datalink DDS) ↔ WSL2(Agent DDS + Gateway DDS + LA-CAL)
# ---------------------------------------------------------------------------

def test_tc_qa_243_win_core_datalink_wsl_agent_gateway_dds(tmp_path: Path):
    """TC-QA-243 (A): Windows Core+Datalink(--l1-bus dds) ↔ WSL2 Agent+Gateway(--l1-bus dds)+LA-CAL 크로스 OS E2E."""
    env_info = _detect_cross_os_dds_env()
    win_bd: Path = env_info["win_bd"]
    wsl_ip: str = env_info["wsl_ip"]
    win_ip: str = env_info["win_ip"]
    wsl_py: str = env_info["wsl_py"]
    wsl_repo: str = env_info["wsl_repo"]
    wsl_lacal_root = f"{wsl_repo}/third_party/agra_lacal"

    core_exe = str(win_bd / "core" / "swarm_core.exe")
    dl_exe = str(win_bd / "datalink" / "swarm_datalink.exe")
    p_router, p_lacal_ws, p_lacal_adm = _wsl_free_ports(env_info, 3)
    dds_domain = 81
    wsl_tmp = f"/tmp/tc_qa_243_a_{uuid.uuid4().hex[:8]}"

    win_xml = tmp_path / "win_dds_a.xml"
    wsl_xml_win = tmp_path / "wsl_dds_a.xml"
    win_xml.write_text(_make_dds_xml(win_ip, wsl_ip), encoding="utf-8")
    wsl_xml_win.write_text(_make_dds_xml(wsl_ip, win_ip), encoding="utf-8")
    wsl_xml = _win_to_wsl_path(wsl_xml_win)

    sc_dict = _make_scenario("tc-qa-243-a", with_initial_move=False)
    sc_pb = to_proto(from_dict(sc_dict))
    sc_pb.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_pb.run.rate = 1.0
    del sc_pb.run.participants[:]
    sc_pb.run.participants.extend(["datalink-0", "agent-0"])
    pb_path = tmp_path / "scenario_a.pb"
    pb_path.write_bytes(sc_pb.SerializeToString())

    lacal_yaml = (
        f"server_id: calsrv-cross-dds\n"
        f"system_uuid: 2a7d4c1e-6b0f-4e3a-9c55-0d8e7f1a2b81\n"
        f"system_label: SWARM-CROSS-DDS\n"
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
        f"      pub: [MA_TaskStatus@swarm.c2, MA_NavigationReport@swarm.vi, MA_PositionReport@swarm.vi, "
        f"PositionReport@swarm.vi, SystemStatus@swarm.vi, SubsystemStatus@swarm.vi, MA_FlightCommandStatus@swarm.vi, "
        f"MA_FlightCapability@swarm.vi, MA_FlightCapabilityStatus@swarm.vi, MA_CommErrorReport@swarm.c2]\n"
        f"      sub: [MA_TaskCommand@swarm.c2, MA_MissionPlan@swarm.mp, MA_RoutePlan@swarm.mp, "
        f"MA_ApprovalRequestStatus@swarm.c2, MA_PackageManagementCommand@swarm.c2, QueryDataRequest@swarm.c2, "
        f"MA_Task@swarm.mp, MA_TaskPlan@swarm.mp, MA_OperatorRole@swarm.c2, MA_Authorization@swarm.c2]\n"
        f"  external_c2:\n"
        f"    service: 7d1c1e9f-4e3b-4c2a-9f58-02b4d6e8f302\n"
        f"    declared:\n"
        f"      pub: [MA_TaskCommand@swarm.c2]\n"
        f"      sub: [MA_TaskStatus@swarm.c2, MA_PositionReport@swarm.vi]\n"
    )
    lacal_cfg_win = tmp_path / "lacal_a.yaml"
    lacal_cfg_win.write_text(lacal_yaml, encoding="utf-8")
    lacal_cfg_wsl = _win_to_wsl_path(lacal_cfg_win)

    ext_task_id = "cross-os-dds-hold-01"
    c2_result_win = tmp_path / "ext_c2_result.json"
    c2_result_wsl = _win_to_wsl_path(c2_result_win)
    ext_c2_script = f"""
import asyncio, datetime as dt, json, sys, time, uuid
from pathlib import Path
sys.path.insert(0, "{wsl_lacal_root}")
from client.lacal_client import LaCalClient
from server.omsjson import OmsJsonCodec

xsd = Path("{wsl_lacal_root}/schema/A-GRA_MessageDefinitions_v6_0_a.xsd")
codec = OmsJsonCodec(xsd)
ext_task_id = "{ext_task_id}"

def make_cmd(system_uuid):
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    ref = lambda label: {{"UUID": str(uuid.uuid4()), "DescriptiveLabel": label}}
    return {{
        "MA_TaskCommand": {{
            "SecurityInformation": {{"Classification": "U", "OwnerProducer": [{{"GovernmentIdentifier": "USA"}}]}},
            "MessageHeader": {{
                "SystemID": {{"UUID": system_uuid}},
                "Timestamp": ts,
                "SchemaVersion": "006.0.ASK",
                "Mode": "SIMULATION",
            }},
            "MessageData": {{
                "Command": [{{
                    "Capability": {{
                        "CommandID": ref(f"{{ext_task_id}}/uav-001"),
                        "CommandState": "NEW",
                        "CapabilityID": ref("uav-001/hold"),
                        "Ranking": {{"Rank": {{"Priority": 0, "PrecedenceWithinPriority": 0}}}},
                        "TaskID": ref(ext_task_id),
                    }}
                }}]
            }},
        }}
    }}

async def main():
    rx_status, rx_pos = [], []
    client = LaCalClient("ws://127.0.0.1:{p_lacal_ws}", "external_c2")
    await client.connect()
    try:
        await client.subscribe("MA_TaskStatus", "swarm.c2", lambda _n, o: rx_status.append(o))
        await client.subscribe("MA_PositionReport", "swarm.vi", lambda _n, o: rx_pos.append(o))
        await asyncio.sleep(1.5)
        await client.publish("swarm.c2", make_cmd(client.system_uuid))
        deadline = time.monotonic() + 14.0
        while time.monotonic() < deadline:
            if any(ext_task_id in str(o) for o in rx_status) and len(rx_pos) > 0:
                break
            await asyncio.sleep(0.1)
    finally:
        await client.close()

    matched = [o for o in rx_status if ext_task_id in str(o)]
    xsd_ok = 0
    for sample_obj in matched[:3] + rx_pos[:3]:
        codec.validate_xml(codec.json_to_xml(sample_obj))
        xsd_ok += 1
    Path("{c2_result_wsl}").write_text(json.dumps({{
        "matched_status": len(matched),
        "total_status": len(rx_status),
        "pos_reports": len(rx_pos),
        "xsd_validated": xsd_ok,
    }}), encoding="utf-8")

asyncio.run(main())
"""
    ext_c2_win = tmp_path / "ext_c2.py"
    ext_c2_win.write_text(ext_c2_script, encoding="utf-8")
    ext_c2_wsl = _win_to_wsl_path(ext_c2_win)

    win_procs: list[subprocess.Popen] = []
    wsl_procs: list[subprocess.Popen] = []
    win_logs = []
    obs_bus = None
    sub = None
    lock = threading.Lock()
    obs = {"nan": 0, "last_frame": -1, "alive": {}}
    frame_ready = threading.Event()

    try:
        # 1) WSL2 Zenoh Router + LA-CAL Server + Agent(DDS L1)
        wsl_procs.append(_spawn_wsl_router(env_info, wsl_tmp, tmp_path / "wsl_router.log", p_router))
        _wait_tcp(wsl_ip, p_router, timeout_s=15.0)

        wsl_procs.append(_spawn_wsl(
            env_info, wsl_tmp, tmp_path / "wsl_lacal.log",
            f"{wsl_py} -u -m swarm_gateway.lacal_server --config {lacal_cfg_wsl}",
            cwd_wsl=wsl_lacal_root,
        ))
        _wait_log_contains(tmp_path / "wsl_lacal.log", "CAL Server", timeout_s=25.0)

        wsl_procs.append(_spawn_wsl(
            env_info, wsl_tmp, tmp_path / "wsl_agent.log",
            f"{wsl_py} -u -m swarm_agent.cli --participant agent-0 --vi-report-hz 2.0 "
            f"--bus zenoh --connect tcp/127.0.0.1:{p_router} --no-multicast "
            f"--l1-bus dds --dds-domain {dds_domain} --dds-config {wsl_xml} --dds-reliable-all",
        ))
        _wait_log_contains(tmp_path / "wsl_agent.log", "participant=agent-0", timeout_s=20.0)

        # 2) Windows Zenoh Observer + Windows Datalink(DDS L1)
        obs_bus = open_bus(BusConfig(
            backend="zenoh", zenoh_mode="peer", connect=[f"tcp/{wsl_ip}:{p_router}"], multicast_scouting=False
        ))

        def _on_truth(s):
            tf = truth_pb2.TruthFrame.FromString(s.payload)
            with lock:
                alive = {}
                for e in tf.entities:
                    p = e.kinematics.position
                    v = e.kinematics.velocity_ned_mps
                    if not all(math.isfinite(x) for x in (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y, v.z)):
                        obs["nan"] += 1
                    alive[e.id] = e.alive
                if tf.header.frame >= obs["last_frame"]:
                    obs["last_frame"] = tf.header.frame
                    obs["alive"] = alive
                if tf.header.frame >= 30:
                    frame_ready.set()

        sub = obs_bus.subscribe("truth/state", _on_truth)

        dl_log_path = tmp_path / "win_datalink.log"
        core_log_path = tmp_path / "win_core.log"
        dl_f = open(dl_log_path, "wb")
        core_f = open(core_log_path, "wb")
        win_logs.extend([dl_f, core_f])

        win_procs.append(subprocess.Popen(
            [
                dl_exe, "--participant", "datalink-0",
                "--bus", "zenoh", "--connect", f"tcp/{wsl_ip}:{p_router}", "--no-multicast",
                "--l1-bus", "dds", "--dds-domain", str(dds_domain),
                "--dds-config", str(win_xml), "--dds-reliable-all",
            ],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=dl_f, stderr=subprocess.STDOUT,
        ))
        _wait_log_contains(dl_log_path, "waiting for sim/clock/tick", timeout_s=15.0)
        time.sleep(0.6)  # Win↔WSL2 DDS SEDP 디스커버리 안정화

        # 3) Windows Core 기동 (50 Hz lockstep 1.0xRT, 1500 프레임 = 30 s: late-join Gateway + ext_c2 XSD 로드 여유 확보)
        core_proc = subprocess.Popen(
            [
                core_exe, "--scenario", str(pb_path),
                "--autostart", "--mode", "lockstep", "--rate", "1.0", "--frames", "1500",
                "--bus", "zenoh", "--connect", f"tcp/{wsl_ip}:{p_router}", "--no-multicast",
            ],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=core_f, stderr=subprocess.STDOUT,
        )
        win_procs.append(core_proc)

        assert frame_ready.wait(timeout=25.0), (
            f"Win Core ↔ WSL2 Agent lockstep 미진행\n"
            f"CORE:\n{core_log_path.read_text(encoding='utf-8', errors='replace')}\n"
            f"DL:\n{dl_log_path.read_text(encoding='utf-8', errors='replace')}\n"
            f"AG:\n{(tmp_path / 'wsl_agent.log').read_text(encoding='utf-8', errors='replace')}"
        )

        # 4) WSL2 Gateway(--l1-bus dds) 기동 → 외부 C2 왕복
        wsl_procs.append(_spawn_wsl(
            env_info, wsl_tmp, tmp_path / "wsl_gateway.log",
            f"{wsl_py} -u -m swarm_gateway --transport lacal --gcs gcs-01 "
            f"--bus zenoh --connect tcp/127.0.0.1:{p_router} --no-multicast "
            f"--l1-bus dds --dds-domain {dds_domain} --dds-config {wsl_xml} --dds-reliable-all "
            f"--lacal ws://127.0.0.1:{p_lacal_ws} --lacal-admin none --envelope off "
            f"--scenario-query-attempts 10 --scenario-query-interval 0.5",
        ))
        _wait_log_contains(tmp_path / "wsl_gateway.log", "gateway: ready", timeout_s=25.0)

        c2_proc = _spawn_wsl(env_info, wsl_tmp, tmp_path / "wsl_ext_c2.log", f"{wsl_py} -u {ext_c2_wsl}")
        wsl_procs.append(c2_proc)
        rc_c2 = c2_proc.wait(timeout=30)
        assert rc_c2 == 0, f"ext_c2 failed ({rc_c2}):\n{(tmp_path / 'wsl_ext_c2.log').read_text(encoding='utf-8', errors='replace')}"

        rc_core = core_proc.wait(timeout=60)
        assert rc_core == 0, core_log_path.read_text(encoding="utf-8", errors="replace")
    finally:
        if sub is not None:
            sub.close()
        if obs_bus is not None:
            obs_bus.close()
        _stop_win_procs(win_procs)
        _stop_wsl_run(env_info, wsl_tmp, wsl_procs)
        for f in win_logs:
            f.close()
        for p in wsl_procs:
            lh = getattr(p, "_log_handle", None)
            if lh is not None:
                lh.close()

    assert obs["nan"] == 0, f"NaN 발생: {obs['nan']}"
    assert obs["alive"].get("uav-001") is True and obs["alive"].get("uav-002") is True, obs["alive"]

    c2_res = json.loads(c2_result_win.read_text(encoding="utf-8"))
    gw_log = (tmp_path / "wsl_gateway.log").read_text(encoding="utf-8", errors="replace")
    assert c2_res["matched_status"] >= 1, f"MA_TaskStatus({ext_task_id}) 미수신: {c2_res}\nGW:\n{gw_log[-2000:]}"
    assert c2_res["pos_reports"] >= 1, f"MA_PositionReport 미수신: {c2_res}\nGW:\n{gw_log[-2000:]}"
    assert c2_res["xsd_validated"] >= 2, c2_res

    print(
        f"\n[TC-QA-243 Scenario A] Win({win_ip}, Core+DL DDS) <-> WSL2({wsl_ip}, Agent+GW DDS+LA-CAL) | "
        f"last_frame={obs['last_frame']} matched_status={c2_res['matched_status']} "
        f"pos_reports={c2_res['pos_reports']} xsd_validated={c2_res['xsd_validated']}",
        flush=True,
    )


# ---------------------------------------------------------------------------
# 시나리오 B: WSL2(Core + Datalink DDS) ↔ Windows(Agent build/win-dds-venv DDS)
# ---------------------------------------------------------------------------

def test_tc_qa_243_wsl_core_datalink_win_agent_dds(tmp_path: Path):
    """TC-QA-243 (B): WSL2 Linux Core+Datalink(--l1-bus dds) ↔ Windows Agent(--l1-bus dds) 역방향 크로스 OS E2E."""
    env_info = _detect_cross_os_dds_env()
    wsl_ip: str = env_info["wsl_ip"]
    win_ip: str = env_info["win_ip"]
    wsl_bd: str = env_info["wsl_bd"]
    win_dds_py: Path = env_info["win_dds_py"]

    (p_router,) = _wsl_free_ports(env_info, 1)
    dds_domain = 82
    wsl_tmp = f"/tmp/tc_qa_243_b_{uuid.uuid4().hex[:8]}"

    win_xml = tmp_path / "win_dds_b.xml"
    wsl_xml_win = tmp_path / "wsl_dds_b.xml"
    win_xml.write_text(_make_dds_xml(win_ip, wsl_ip), encoding="utf-8")
    wsl_xml_win.write_text(_make_dds_xml(wsl_ip, win_ip), encoding="utf-8")
    wsl_xml = _win_to_wsl_path(wsl_xml_win)

    sc_dict = _make_scenario("tc-qa-243-b", with_initial_move=True)
    sc_pb = to_proto(from_dict(sc_dict))
    sc_pb.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_pb.run.rate = 0.0
    del sc_pb.run.participants[:]
    sc_pb.run.participants.extend(["datalink-0", "agent-0"])
    pb_win = tmp_path / "scenario_b.pb"
    pb_win.write_bytes(sc_pb.SerializeToString())
    pb_wsl = _win_to_wsl_path(pb_win)

    # Windows 측 DDS 관측기(build/win-dds-venv)로 이종 OS DDS L1 경유 NavigationReport/TaskStatus 수신 검증
    dds_obs_out = tmp_path / "win_dds_obs.json"
    dds_obs_stop = tmp_path / "win_dds_obs.stop"
    dds_obs_py = tmp_path / "win_dds_obs.py"
    dds_obs_py.write_text(
        f"""
import json, time
from pathlib import Path
from swarm.v1 import c2_pb2, link_pb2, vi_pb2
from swarm_api import BusConfig, open_bus

bus = open_bus(BusConfig(
    backend="dds",
    dds_domain={dds_domain},
    dds_config_file={str(win_xml)!r},
    dds_reliable_all=True,
    multicast_scouting=False,
))
stats = {{"nav": 0, "task_states": {{}}}}

def on_nav(s):
    env = link_pb2.LinkEnvelope.FromString(s.payload)
    _ = vi_pb2.NavigationReport.FromString(env.payload)
    stats["nav"] += 1

def on_st(s):
    env = link_pb2.LinkEnvelope.FromString(s.payload)
    st = c2_pb2.TaskStatus.FromString(env.payload)
    stats["task_states"].setdefault(st.task_id, []).append(st.state)

s1 = bus.subscribe("swarm/gcs-01/rx/vi/NavigationReport", on_nav)
s2 = bus.subscribe("swarm/gcs-01/rx/c2/TaskStatus", on_st)
print("DDS_OBS_READY", flush=True)
try:
    deadline = time.monotonic() + 60.0
    while not Path({str(dds_obs_stop)!r}).exists() and time.monotonic() < deadline:
        time.sleep(0.05)
finally:
    s1.close()
    s2.close()
    bus.close()
    Path({str(dds_obs_out)!r}).write_text(json.dumps(stats), encoding="utf-8")
""",
        encoding="utf-8",
    )

    win_procs: list[subprocess.Popen] = []
    wsl_procs: list[subprocess.Popen] = []
    win_logs = []
    z_bus = None
    z_sub = None
    lock = threading.Lock()
    obs = {"nan": 0, "first_frame": None, "last_frame": -1, "first_lat": {}, "last_lat": {}, "alive": {}}

    try:
        # 1) WSL2 Zenoh Router + WSL2 Linux C++ Datalink(--l1-bus dds)
        wsl_procs.append(_spawn_wsl_router(env_info, wsl_tmp, tmp_path / "wsl_router_b.log", p_router))
        _wait_tcp(wsl_ip, p_router, timeout_s=15.0)

        wsl_procs.append(_spawn_wsl(
            env_info, wsl_tmp, tmp_path / "wsl_dl_b.log",
            f"{wsl_bd}/datalink/swarm_datalink --participant datalink-0 "
            f"--bus zenoh --connect tcp/127.0.0.1:{p_router} --no-multicast "
            f"--l1-bus dds --dds-domain {dds_domain} --dds-config {wsl_xml} --dds-reliable-all",
        ))
        _wait_log_contains(tmp_path / "wsl_dl_b.log", "waiting for sim/clock/tick", timeout_s=15.0)

        # 2) Windows Zenoh TruthFrame 관측기 + Windows DDS 관측기 + Windows Agent(build/win-dds-venv, --l1-bus dds)
        z_bus = open_bus(BusConfig(
            backend="zenoh", zenoh_mode="peer", connect=[f"tcp/{wsl_ip}:{p_router}"], multicast_scouting=False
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
                        obs["nan"] += 1
                    alive[e.id] = e.alive
                    lats[e.id] = float(p.lat_deg)
                if obs["first_frame"] is None or fnum < obs["first_frame"]:
                    obs["first_frame"] = fnum
                    obs["first_lat"] = lats
                if fnum >= obs["last_frame"]:
                    obs["last_frame"] = fnum
                    obs["last_lat"] = lats
                    obs["alive"] = alive

        z_sub = z_bus.subscribe("truth/state", _on_truth)

        obs_log_p = tmp_path / "win_dds_obs.log"
        ag_log_p = tmp_path / "win_agent_b.log"
        obs_f = open(obs_log_p, "wb")
        ag_f = open(ag_log_p, "wb")
        win_logs.extend([obs_f, ag_f])

        dds_obs_proc = subprocess.Popen(
            [str(win_dds_py), "-u", str(dds_obs_py)],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=obs_f, stderr=subprocess.STDOUT,
        )
        win_procs.append(dds_obs_proc)
        _wait_log_contains(obs_log_p, "DDS_OBS_READY", timeout_s=15.0)

        win_procs.append(subprocess.Popen(
            [
                str(win_dds_py), "-u", "-m", "swarm_agent.cli",
                "--participant", "agent-0", "--vi-report-hz", "2.0",
                "--bus", "zenoh", "--connect", f"tcp/{wsl_ip}:{p_router}", "--no-multicast",
                "--l1-bus", "dds", "--dds-domain", str(dds_domain),
                "--dds-config", str(win_xml), "--dds-reliable-all",
            ],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=ag_f, stderr=subprocess.STDOUT,
        ))
        _wait_log_contains(ag_log_p, "participant=agent-0", timeout_s=20.0)
        time.sleep(0.8)  # Win↔WSL2 DDS SEDP 디스커버리 안정화

        # 3) WSL2 Linux C++ Core 기동 (50 Hz lockstep --rate 0, 400 프레임 = 8 s)
        t0 = time.perf_counter()
        wsl_core = _spawn_wsl(
            env_info, wsl_tmp, tmp_path / "wsl_core_b.log",
            f"{wsl_bd}/core/swarm_core --scenario {pb_wsl} "
            f"--autostart --mode lockstep --rate 0 --frames 400 "
            f"--bus zenoh --connect tcp/127.0.0.1:{p_router} --no-multicast",
        )
        wsl_procs.append(wsl_core)
        rc = wsl_core.wait(timeout=60)
        wall_s = time.perf_counter() - t0
        time.sleep(0.5)
        dds_obs_stop.write_text("stop", encoding="utf-8")
        dds_obs_proc.wait(timeout=10)
    finally:
        if z_sub is not None:
            z_sub.close()
        if z_bus is not None:
            z_bus.close()
        _stop_win_procs(win_procs)
        _stop_wsl_run(env_info, wsl_tmp, wsl_procs)
        for f in win_logs:
            f.close()
        for p in wsl_procs:
            lh = getattr(p, "_log_handle", None)
            if lh is not None:
                lh.close()

    assert rc == 0, f"WSL2 core rc={rc}\n{(tmp_path / 'wsl_core_b.log').read_text(encoding='utf-8', errors='replace')}"
    assert obs["nan"] == 0, f"NaN 발생: {obs['nan']}"
    assert obs["alive"].get("uav-001") is True and obs["alive"].get("uav-002") is True, obs["alive"]
    assert obs["last_lat"]["uav-001"] > obs["first_lat"]["uav-001"] + 0.0005, (
        f"uav-001 북진 미관측: {obs['first_lat']['uav-001']} -> {obs['last_lat']['uav-001']}"
    )

    dds_stats = json.loads(dds_obs_out.read_text(encoding="utf-8"))
    assert dds_stats["nav"] >= 2, f"크로스 OS DDS NavigationReport 부족: {dds_stats}"
    move_states = dds_stats["task_states"].get("cross-os-b-move", [])
    assert S.COMMAND_STATE_EXECUTING in move_states and S.COMMAND_STATE_COMPLETED in move_states, (
        f"크로스 OS DDS TaskStatus 미완료: {dds_stats}"
    )

    print(
        f"\n[TC-QA-243 Scenario B] WSL2({wsl_ip}, Linux Core+DL DDS) <-> Win({win_ip}, Agent DDS) | "
        f"frames={obs['last_frame']} wall={wall_s:.2f}s dds_nav={dds_stats['nav']} "
        f"dds_move_states={move_states} uav1_lat={obs['first_lat']['uav-001']:.5f}->{obs['last_lat']['uav-001']:.5f}",
        flush=True,
    )

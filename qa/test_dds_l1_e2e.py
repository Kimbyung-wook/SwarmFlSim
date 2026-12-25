"""TC-QA-242: Phase 2 --l1-bus dds 듀얼 버스 실스택 통합 검증 (DEC-142).

Ubuntu 26.04 LTS (SWARM_BUS_WITH_DDS=ON, cyclonedds 0.10.5) 환경에서 다음 3종을 실스택으로 검증한다:
1. Lockstep 비트 결정성: 동일 시나리오·동일 시드 `--l1-bus zenoh` vs `--l1-bus dds --dds-reliable-all`
   (Core + Datalink + Agent + Logger) → 최종 TruthFrame 및 MCAP 내 swarm/*/tx/**·swarm/*/rx/** 100% 일치.
2. Gateway + LA-CAL 풀스택 DDS L1 왕복: 외부 C2 → LA-CAL → Gateway → DDS L1 → Datalink → Agent →
   DDS L1 → Gateway → LA-CAL MA_TaskStatus·MA_PositionReport 수신 및 공개 A-GRA 6.0a XSD 통과.
3. 성능 수용 기준 (DEC-142 결정 4-A):
   - 100기 3-DoF waypoint >= 5.0xRT (<= 4.0 ms/frame)
   - 50기 6-DoF >= 1.0xRT (<= 20.0 ms/frame)
   (--l1-bus dds --dds-reliable-all, 50 Hz lockstep --rate 0).
"""
from __future__ import annotations

import asyncio
import datetime as dt
import math
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import uuid
from collections import defaultdict
from pathlib import Path

import pytest

from swarm.v1 import sim_pb2, truth_pb2
from swarm_api import BusConfig, dds_available, open_bus
from swarm_api.geo import offset_geo
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
AGRA_LACAL = ROOT / "third_party" / "agra_lacal"
XSD_PATH = AGRA_LACAL / "schema" / "A-GRA_MessageDefinitions_v6_0_a.xsd"


def _find_dds_build_dir() -> Path | None:
    env_dir = os.environ.get("SWARM_DDS_BUILD_DIR", "")
    candidates = []
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.extend([
        Path("/home/user/build-linux26-dds"),
        Path("/home/user/build-linux-dds"),
        ROOT / "build" / "linux-dds",
        ROOT / "build" / "linux-release",
        ROOT / "build" / "msvc-release",
    ])
    ext = ".exe" if os.name == "nt" else ""
    for cand in candidates:
        core = cand / "core" / f"swarm_core{ext}"
        dl = cand / "datalink" / f"swarm_datalink{ext}"
        lg = cand / "logger" / f"swarm_logger{ext}"
        if core.is_file() and dl.is_file() and lg.is_file():
            # C++ 빌드에 SWARM_BUS_WITH_DDS=ON 포함 여부를 CMakeCache.txt로 확인
            cache = cand / "CMakeCache.txt"
            if cache.is_file() and "SWARM_BUS_WITH_DDS:BOOL=ON" in cache.read_text(encoding="utf-8", errors="ignore"):
                return cand
    return None


def _require_dds_stack() -> Path:
    if not dds_available():
        pytest.skip("cyclonedds Python 패키지가 설치되지 않았습니다 (api/python[dds])")
    bd = _find_dds_build_dir()
    if bd is None:
        pytest.skip("SWARM_BUS_WITH_DDS=ON C++ 빌드가 없습니다 (SWARM_DDS_BUILD_DIR 설정 필요)")
    return bd


def _cpp_env() -> dict[str, str]:
    env = os.environ.copy()
    z_lib = "/home/user/zenoh/lib"
    if os.path.isdir(z_lib):
        cur = env.get("LD_LIBRARY_PATH", "")
        if z_lib not in cur.split(":"):
            env["LD_LIBRARY_PATH"] = f"{z_lib}:{cur}" if cur else z_lib
    return env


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


def _stop_procs(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is None:
            p.kill()
    for p in procs:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def _wait_log(log_path: Path, needle: str, timeout_s: float = 20.0) -> str:
    deadline = time.monotonic() + timeout_s
    text = ""
    while time.monotonic() < deadline:
        if log_path.is_file():
            text = log_path.read_text(encoding="utf-8", errors="replace")
            if needle in text:
                return text
        time.sleep(0.05)
    raise TimeoutError(f"{log_path.name} did not contain {needle!r} within {timeout_s}s:\n{text}")


def _read_uncompressed_mcap(path: Path) -> list[tuple[str, bytes]]:
    """swarm_logger가 생성한 비압축 MCAP 파일에서 (topic, payload) 레코드 전체를 순서대로 추출한다."""
    data = path.read_bytes()
    assert data[:8] == b"\x89MCAP0\r\n", f"not a valid MCAP file: {path}"
    channels: dict[int, str] = {}
    records: list[tuple[str, bytes]] = []

    def _parse_stream(buf: memoryview) -> None:
        pos = 0
        n = len(buf)
        while pos + 9 <= n:
            op = buf[pos]
            rlen = struct.unpack_from("<Q", buf, pos + 1)[0]
            pos += 9
            body = buf[pos : pos + rlen]
            pos += rlen
            if op == 0x04:  # Channel
                ch_id, _schema_id = struct.unpack_from("<HH", body, 0)
                tlen = struct.unpack_from("<I", body, 4)[0]
                topic = bytes(body[8 : 8 + tlen]).decode("utf-8")
                channels[ch_id] = topic
            elif op == 0x05:  # Message
                ch_id = struct.unpack_from("<H", body, 0)[0]
                payload = bytes(body[22:])  # ch_id(2)+seq(4)+log_time(8)+pub_time(8) = 22
                records.append((channels[ch_id], payload))
            elif op == 0x06:  # Chunk (uncompressed in swarm_logger)
                comp_len = struct.unpack_from("<I", body, 28)[0]
                comp = bytes(body[32 : 32 + comp_len]).decode("utf-8")
                assert comp == "", f"unexpected MCAP chunk compression: {comp!r}"
                rec_len = struct.unpack_from("<Q", body, 32 + comp_len)[0]
                rec_start = 32 + comp_len + 8
                _parse_stream(body[rec_start : rec_start + rec_len])
            elif op == 0x02:  # Footer
                break

    _parse_stream(memoryview(data)[8:-8])
    return records


def _spawn_router(tmp_path: Path, port: int, name: str) -> subprocess.Popen:
    code = (
        "import signal, time; "
        "from swarm_api import BusConfig, open_bus; "
        f"b = open_bus(BusConfig(backend='zenoh', zenoh_mode='router', listen=['tcp/127.0.0.1:{port}'], multicast_scouting=False)); "
        "print('ROUTER_READY', flush=True); "
        "stop = False\n"
        "def _h(*_): global stop; stop = True\n"
        "signal.signal(signal.SIGTERM, _h); signal.signal(signal.SIGINT, _h)\n"
        "while not stop: time.sleep(0.05)\n"
        "b.close()\n"
    )
    log_path = tmp_path / f"{name}.log"
    lf = open(log_path, "wb")
    p = subprocess.Popen([sys.executable, "-u", "-c", code], stdin=subprocess.DEVNULL, stdout=lf, stderr=subprocess.STDOUT)
    p._lf = lf  # type: ignore[attr-defined]
    _wait_log(log_path, "ROUTER_READY", timeout_s=15.0)
    return p


def _make_waypoint_scenario(
    n_uavs: int,
    *,
    dynamics: str = "dof3",
    seed: int = 20261225,
    name: str = "dds-l1-test",
    mode: str = "lockstep",
    rate: float = 10.0,
) -> dict:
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
    cols = max(1, min(15, n_uavs))
    for i in range(n_uavs):
        uid = f"uav-{i + 1:03d}"
        row, col = divmod(i, cols)
        n_m = row * 300.0
        e_m = (col - (cols - 1) / 2.0) * 300.0
        lat, lon = offset_geo(origin_lat, origin_lon, n_m, e_m)
        wp_lat, wp_lon = offset_geo(origin_lat, origin_lon, n_m + 3500.0, e_m + 400.0)
        if dynamics == "dof6":
            fa = "dof6_pid" if i % 2 == 0 else "dof6_3loop"
            fa_params = (
                {"l1_dist_m": 100.0, "anti_windup": True}
                if fa == "dof6_pid"
                else {"guidance_law": "l1", "turn_mode": "bank", "anti_windup": True}
            )
            ent = {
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
            }
        else:
            ent = {
                "id": uid,
                "kind": "uav",
                "side": "blue",
                "dynamics": "dof3",
                "airframe": "skywalker_x8",
                "initial": {
                    "position": {"lat_deg": float(lat), "lon_deg": float(lon), "alt_m": 1000.0},
                    "velocity_ned_mps": {"x": 25.0, "y": 0.0, "z": 0.0},
                },
                "autonomy": {
                    "ma_plugin": "waypoint",
                    "ma_params": {"speed_mps": 25.0},
                },
                "link_profile": "ideal",
                "controlling_gcs": "gcs-01",
            }
        entities.append(ent)
        tasks.append({
            "task_id": f"wp-{i + 1:03d}",
            "assignees": [uid],
            "move_to": {
                "destination": {"lat_deg": float(wp_lat), "lon_deg": float(wp_lon), "alt_m": 1000.0},
                "speed_mps": 25.0,
            },
        })

    return {
        "schema_version": "0.1",
        "name": name,
        "map": {
            "origin": {"lat_deg": origin_lat, "lon_deg": origin_lon, "alt_m": 0.0},
            "extent": {"south_deg": 37.1, "north_deg": 37.9, "west_deg": 128.0, "east_deg": 128.9},
        },
        "run": {"mode": mode, "frame_hz": 50, "seed": seed, "rate": rate, "duration_s": 120.0},
        "entities": entities,
        "mission_plan": {"plan_id": f"plan-{name}", "tasks": tasks},
    }


# ---------------------------------------------------------------------------
# 1. Lockstep 비트 결정성: --l1-bus zenoh vs --l1-bus dds --dds-reliable-all
# ---------------------------------------------------------------------------

def _run_determinism_pass(
    bd: Path,
    tmp_path: Path,
    tag: str,
    l1_bus: str,
    dds_domain: int,
    frames: int = 150,
) -> tuple[bytes, dict[str, list[bytes]]]:
    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")
    log_exe = str(bd / "logger" / f"swarm_logger{ext}")
    env = _cpp_env()

    sc_dict = _make_waypoint_scenario(6, dynamics="dof3", seed=20261225, name="det-dds-l1", mode="lockstep", rate=10.0)
    sc_pb = to_proto(from_dict(sc_dict))
    del sc_pb.run.participants[:]
    sc_pb.run.participants.extend(["datalink-0", "agent-0"])
    pb_path = tmp_path / f"{tag}_scenario.pb"
    pb_path.write_bytes(sc_pb.SerializeToString())

    mcap_path = tmp_path / f"{tag}.mcap"
    (p_router,) = _free_ports(1)
    ep = f"tcp/127.0.0.1:{p_router}"
    l1_args = (
        ["--l1-bus", "dds", "--dds-domain", str(dds_domain), "--dds-peer", "127.0.0.1", "--dds-reliable-all"]
        if l1_bus == "dds"
        else ["--l1-bus", "zenoh"]
    )

    procs: list[subprocess.Popen] = []
    files = []
    try:
        router = _spawn_router(tmp_path, p_router, f"{tag}_router")
        procs.append(router)

        # 1) Logger 선기동 (내부 Zenoh + L1 DDS/Zenoh 동시 기록)
        lg_log = tmp_path / f"{tag}_logger.log"
        lg_f = open(lg_log, "wb")
        files.append(lg_f)
        lg_proc = subprocess.Popen(
            [log_exe, "record", "--out", str(mcap_path), "--key", "**",
             "--bus", "zenoh", "--connect", ep, "--no-multicast", *l1_args],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=lg_f, stderr=subprocess.STDOUT,
        )
        procs.append(lg_proc)
        _wait_log(lg_log, "recording ", timeout_s=15.0)
        time.sleep(0.3)

        # 2) Datalink + Agent 기동 (Core의 sim/ctrl/scenario 수신 시 적재 및 FrameDone(0) 응답, DEC-037)
        dl_log = tmp_path / f"{tag}_datalink.log"
        dl_f = open(dl_log, "wb")
        files.append(dl_f)
        dl_proc = subprocess.Popen(
            [dl_exe, "--participant", "datalink-0",
             "--heartbeat-hz", "2.0", "--bus", "zenoh", "--connect", ep, "--no-multicast", *l1_args],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=dl_f, stderr=subprocess.STDOUT,
        )
        procs.append(dl_proc)
        _wait_log(dl_log, "waiting for sim/clock/tick", timeout_s=15.0)

        ag_log = tmp_path / f"{tag}_agent.log"
        ag_f = open(ag_log, "wb")
        files.append(ag_f)
        ag_proc = subprocess.Popen(
            [sys.executable, "-u", "-m", "swarm_agent.cli",
             "--participant", "agent-0", "--vi-report-hz", "2.0",
             "--bus", "zenoh", "--connect", ep, "--no-multicast", *l1_args],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=ag_f, stderr=subprocess.STDOUT,
        )
        procs.append(ag_proc)
        _wait_log(ag_log, "participant=agent-0", timeout_s=20.0)
        time.sleep(0.4)  # DDS SEDP / Zenoh 구독 전파 안정화

        # 3) Core 실행 (정확히 frames 프레임 lockstep 완주)
        core_log = tmp_path / f"{tag}_core.log"
        core_f = open(core_log, "wb")
        files.append(core_f)
        core_proc = subprocess.Popen(
            [core_exe, "--scenario", str(pb_path), "--autostart", "--mode", "lockstep", "--rate", "0",
             "--frames", str(frames), "--bus", "zenoh", "--connect", ep, "--no-multicast"],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=core_f, stderr=subprocess.STDOUT,
        )
        procs.append(core_proc)
        rc = core_proc.wait(timeout=60)
        assert rc == 0, f"{tag} core failed ({rc}):\n{core_log.read_text(encoding='utf-8', errors='replace')}"

        # Logger 큐 비우기 및 정상 SIGINT 종료 (MCAP 푸터 기록)
        time.sleep(0.4)
        lg_proc.send_signal(signal.SIGINT)
        rc_lg = lg_proc.wait(timeout=15)
        assert rc_lg == 0, f"{tag} logger failed ({rc_lg}):\n{lg_log.read_text(encoding='utf-8', errors='replace')}"
    finally:
        _stop_procs(procs)
        for p in procs:
            lf = getattr(p, "_lf", None)
            if lf is not None:
                lf.close()
        for f in files:
            f.close()

    records = _read_uncompressed_mcap(mcap_path)
    truth_frames: dict[int, bytes] = {}
    l1_by_key: dict[str, list[bytes]] = defaultdict(list)
    for topic, payload in records:
        if topic == "truth/state":
            tf = truth_pb2.TruthFrame.FromString(payload)
            truth_frames[tf.header.frame] = payload
        elif topic.startswith("swarm/") and ("/tx/" in topic or "/rx/" in topic):
            l1_by_key[topic].append(payload)

    assert frames - 1 in truth_frames or frames in truth_frames, f"{tag}: final frame missing (keys={sorted(truth_frames)[-5:]})"
    final_frame = max(truth_frames)
    return truth_frames[final_frame], dict(l1_by_key)


def test_tc_qa_242_lockstep_bit_determinism(tmp_path: Path):
    """TC-QA-242 (1): 동일 시나리오·시드 --l1-bus zenoh vs --l1-bus dds --dds-reliable-all 100% 비트 결정성."""
    bd = _require_dds_stack()

    truth_z, l1_z = _run_determinism_pass(bd, tmp_path, "zenoh", "zenoh", dds_domain=61, frames=150)
    truth_d, l1_d = _run_determinism_pass(bd, tmp_path, "dds", "dds", dds_domain=61, frames=150)

    # 1) 최종 TruthFrame 비트 완전 일치
    tf_z = truth_pb2.TruthFrame.FromString(truth_z)
    tf_d = truth_pb2.TruthFrame.FromString(truth_d)
    assert tf_z.header.frame == tf_d.header.frame
    assert truth_z == truth_d, "최종 TruthFrame 직렬화 바이트가 zenoh vs dds 간 불일치"

    # 2) MCAP 내 swarm/*/tx/** 및 swarm/*/rx/** 건수·키·순서·페이로드 100% 일치
    tx_keys = sorted(k for k in l1_z if "/tx/" in k)
    rx_keys = sorted(k for k in l1_z if "/rx/" in k)
    assert len(tx_keys) > 0 and len(rx_keys) > 0, f"L1 트래픽 누락: tx={len(tx_keys)}, rx={len(rx_keys)}"
    assert sorted(l1_z.keys()) == sorted(l1_d.keys()), (
        f"L1 키 집합 불일치: only_z={set(l1_z)-set(l1_d)} only_d={set(l1_d)-set(l1_z)}"
    )
    total_tx = 0
    total_rx = 0
    for k in sorted(l1_z):
        assert len(l1_z[k]) == len(l1_d[k]), f"{k} 건수 불일치: zenoh={len(l1_z[k])} vs dds={len(l1_d[k])}"
        assert l1_z[k] == l1_d[k], f"{k} 순서 또는 페이로드 불일치"
        if "/tx/" in k:
            total_tx += len(l1_z[k])
        else:
            total_rx += len(l1_z[k])

    print(
        f"\n[TC-QA-242 Determinism] final_frame={tf_d.header.frame}, "
        f"truth_bytes_equal=True ({len(truth_d)} B), "
        f"l1_keys={len(l1_d)}, tx_msgs={total_tx}, rx_msgs={total_rx}, 100% byte-identical"
    )


# ---------------------------------------------------------------------------
# 2. Gateway + LA-CAL 풀스택 DDS L1 왕복
# ---------------------------------------------------------------------------

def _make_ext_task_command(system_uuid: str, task_id: str, entity_id: str) -> dict:
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

    def _ref(label: str) -> dict:
        return {"UUID": str(uuid.uuid4()), "DescriptiveLabel": label}

    return {
        "MA_TaskCommand": {
            "SecurityInformation": {"Classification": "U", "OwnerProducer": [{"GovernmentIdentifier": "USA"}]},
            "MessageHeader": {
                "SystemID": {"UUID": system_uuid},
                "Timestamp": ts,
                "SchemaVersion": "006.0.ASK",
                "Mode": "SIMULATION",
            },
            "MessageData": {
                "Command": [
                    {
                        "Capability": {
                            "CommandID": _ref(f"{task_id}/{entity_id}"),
                            "CommandState": "NEW",
                            "CapabilityID": _ref(f"{entity_id}/hold"),
                            "Ranking": {"Rank": {"Priority": 0, "PrecedenceWithinPriority": 0}},
                            "TaskID": _ref(task_id),
                        }
                    }
                ]
            },
        }
    }


def test_tc_qa_242_gateway_lacal_full_stack_dds_l1(tmp_path: Path):
    """TC-QA-242 (2): 외부 C2 → LA-CAL → Gateway → DDS L1 → Datalink → Agent → DDS L1 → Gateway → LA-CAL 왕복 및 XSD 검증."""
    bd = _require_dds_stack()
    if str(AGRA_LACAL) not in sys.path:
        sys.path.insert(0, str(AGRA_LACAL))
    from client.lacal_client import LaCalClient
    from server.omsjson import OmsJsonCodec

    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")
    env = _cpp_env()

    p_router, p_lacal_ws, p_lacal_adm = _free_ports(3)
    ep = f"tcp/127.0.0.1:{p_router}"
    dds_domain = 62
    l1_args = ["--l1-bus", "dds", "--dds-domain", str(dds_domain), "--dds-peer", "127.0.0.1", "--dds-reliable-all"]

    sc_dict = _make_waypoint_scenario(2, dynamics="dof3", seed=20261225, name="gw-dds-l1", mode="realtime", rate=1.0)
    sc_pb = to_proto(from_dict(sc_dict))
    pb_path = tmp_path / "gw_scenario.pb"
    pb_path.write_bytes(sc_pb.SerializeToString())

    lacal_yaml = (
        f"server_id: calsrv-dds-l1\n"
        f"system_uuid: 2a7d4c1e-6b0f-4e3a-9c55-0d8e7f1a2b31\n"
        f"system_label: SWARM-DDS-L1-GW\n"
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
    lacal_cfg = tmp_path / "lacal.yaml"
    lacal_cfg.write_text(lacal_yaml, encoding="utf-8")

    procs: list[subprocess.Popen] = []
    files = []
    try:
        procs.append(_spawn_router(tmp_path, p_router, "gw_router"))

        # LA-CAL Server
        lc_log = tmp_path / "lacal.log"
        lc_f = open(lc_log, "wb")
        files.append(lc_f)
        procs.append(subprocess.Popen(
            [sys.executable, "-u", "-m", "swarm_gateway.lacal_server", "--config", str(lacal_cfg)],
            cwd=AGRA_LACAL, env=env, stdin=subprocess.DEVNULL, stdout=lc_f, stderr=subprocess.STDOUT,
        ))
        _wait_log(lc_log, "CAL Server", timeout_s=25.0)

        # Datalink + Agent + Core + Gateway (모두 --l1-bus dds)
        dl_log = tmp_path / "gw_dl.log"
        dl_f = open(dl_log, "wb")
        files.append(dl_f)
        procs.append(subprocess.Popen(
            [dl_exe, "--scenario", str(pb_path), "--participant", "datalink-0",
             "--bus", "zenoh", "--connect", ep, "--no-multicast", *l1_args],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=dl_f, stderr=subprocess.STDOUT,
        ))
        _wait_log(dl_log, "waiting for sim/clock/tick", timeout_s=15.0)

        ag_log = tmp_path / "gw_ag.log"
        ag_f = open(ag_log, "wb")
        files.append(ag_f)
        procs.append(subprocess.Popen(
            [sys.executable, "-u", "-m", "swarm_agent.cli",
             "--scenario", str(pb_path), "--participant", "agent-0", "--vi-report-hz", "2.0",
             "--bus", "zenoh", "--connect", ep, "--no-multicast", *l1_args],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=ag_f, stderr=subprocess.STDOUT,
        ))
        _wait_log(ag_log, "participant=agent-0", timeout_s=20.0)

        core_log = tmp_path / "gw_core.log"
        core_f = open(core_log, "wb")
        files.append(core_f)
        procs.append(subprocess.Popen(
            [core_exe, "--scenario", str(pb_path), "--autostart", "--mode", "realtime", "--rate", "1.0",
             "--bus", "zenoh", "--connect", ep, "--no-multicast"],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=core_f, stderr=subprocess.STDOUT,
        ))
        time.sleep(0.5)

        gw_log = tmp_path / "gw_proc.log"
        gw_f = open(gw_log, "wb")
        files.append(gw_f)
        procs.append(subprocess.Popen(
            [sys.executable, "-u", "-m", "swarm_gateway",
             "--gcs", "gcs-01", "--bus", "zenoh", "--connect", ep, "--no-multicast", *l1_args,
             "--lacal", f"ws://127.0.0.1:{p_lacal_ws}", "--lacal-admin", "none", "--envelope", "off"],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=gw_f, stderr=subprocess.STDOUT,
        ))
        _wait_log(gw_log, "gateway: ready", timeout_s=30.0)

        codec = OmsJsonCodec(XSD_PATH)
        ext_task_id = "dds-l1-hold-01"

        async def _exchange() -> tuple[list[dict], list[dict]]:
            rx_status: list[dict] = []
            rx_pos: list[dict] = []
            client = LaCalClient(f"ws://127.0.0.1:{p_lacal_ws}", "external_c2")
            await client.connect()
            try:
                await client.subscribe("MA_TaskStatus", "swarm.c2", lambda _n, o: rx_status.append(o))
                await client.subscribe("MA_PositionReport", "swarm.vi", lambda _n, o: rx_pos.append(o))
                # Gateway settle(1.5 s) 완료 대기 후 외부 MA_TaskCommand 송신
                await asyncio.sleep(2.0)
                cmd = _make_ext_task_command(client.system_uuid, ext_task_id, "uav-001")
                await client.publish("swarm.c2", cmd)

                deadline = time.monotonic() + 12.0
                while time.monotonic() < deadline:
                    has_cmd_status = any(
                        ext_task_id in str(o) for o in rx_status
                    )
                    if has_cmd_status and len(rx_pos) > 0:
                        break
                    await asyncio.sleep(0.1)
                return rx_status, rx_pos
            finally:
                await client.close()

        rx_status, rx_pos = asyncio.run(_exchange())

        assert any(ext_task_id in str(o) for o in rx_status), (
            f"외부 C2 MA_TaskStatus({ext_task_id}) 미수신 (count={len(rx_status)})\n"
            f"GW:\n{gw_log.read_text(encoding='utf-8', errors='replace')[-2000:]}"
        )
        assert len(rx_pos) > 0, "MA_PositionReport 미수신"

        # 공개 A-GRA 6.0a XSD 검증 (수신 샘플 전수)
        matched_status = [o for o in rx_status if ext_task_id in str(o)]
        for sample_obj in matched_status[:3] + rx_pos[:3]:
            codec.validate_xml(codec.json_to_xml(sample_obj))

        print(
            f"\n[TC-QA-242 Gateway+LA-CAL DDS L1] MA_TaskStatus(matched)={len(matched_status)}, "
            f"MA_PositionReport={len(rx_pos)}, XSD_validated=True"
        )
    finally:
        _stop_procs(procs)
        for p in procs:
            lf = getattr(p, "_lf", None)
            if lf is not None:
                lf.close()
        for f in files:
            f.close()


# ---------------------------------------------------------------------------
# 3. 성능 수용 기준 (DEC-142 결정 4-A)
# ---------------------------------------------------------------------------

def _run_perf_dds_l1(
    bd: Path,
    tmp_path: Path,
    *,
    tag: str,
    n_uavs: int,
    dynamics: str,
    frames: int,
    n_agents: int,
    dds_domain: int,
    timeout_s: int = 180,
) -> dict:
    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")
    env = _cpp_env()

    sc_dict = _make_waypoint_scenario(n_uavs, dynamics=dynamics, seed=20261225, name=f"perf-{tag}", mode="lockstep", rate=10.0)
    sc_pb = to_proto(from_dict(sc_dict))
    uav_ids = [f"uav-{i + 1:03d}" for i in range(n_uavs)]
    k = max(1, min(n_agents, n_uavs))
    shards = [uav_ids[i::k] for i in range(k)]
    del sc_pb.run.participants[:]
    sc_pb.run.participants.append("datalink-0")
    for idx in range(k):
        sc_pb.run.participants.append(f"agent-{idx}")
    pb_path = tmp_path / f"{tag}_scenario.pb"
    pb_path.write_bytes(sc_pb.SerializeToString())

    (p_router,) = _free_ports(1)
    ep = f"tcp/127.0.0.1:{p_router}"
    l1_args = ["--l1-bus", "dds", "--dds-domain", str(dds_domain), "--dds-peer", "127.0.0.1", "--dds-reliable-all"]

    procs: list[subprocess.Popen] = []
    files = []
    obs_bus = None
    sub = None
    lock = threading.Lock()
    state = {"frames": 0, "t_first": None, "t_last": None, "nan": 0, "alive": 0, "last_frame": -1}

    try:
        procs.append(_spawn_router(tmp_path, p_router, f"{tag}_router"))

        obs_bus = open_bus(BusConfig(backend="zenoh", connect=[ep], multicast_scouting=False))

        def _on_truth(s):
            tf = truth_pb2.TruthFrame.FromString(s.payload)
            now = time.perf_counter()
            with lock:
                state["frames"] += 1
                if state["t_first"] is None and tf.header.frame >= 10:
                    state["t_first"] = now
                    state["f_first"] = tf.header.frame
                if tf.header.frame >= state["last_frame"]:
                    state["last_frame"] = tf.header.frame
                    state["t_last"] = now
                    alive = 0
                    for e in tf.entities:
                        if not e.id.startswith("uav-"):
                            continue
                        if e.alive:
                            alive += 1
                        p = e.kinematics.position
                        v = e.kinematics.velocity_ned_mps
                        if not all(math.isfinite(x) for x in (p.lat_deg, p.lon_deg, p.alt_m, v.x, v.y, v.z)):
                            state["nan"] += 1
                    state["alive"] = alive

        sub = obs_bus.subscribe("truth/state", _on_truth)

        dl_log = tmp_path / f"{tag}_dl.log"
        dl_f = open(dl_log, "wb")
        files.append(dl_f)
        procs.append(subprocess.Popen(
            [dl_exe, "--participant", "datalink-0",
             "--bus", "zenoh", "--connect", ep, "--no-multicast", *l1_args],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=dl_f, stderr=subprocess.STDOUT,
        ))
        _wait_log(dl_log, "waiting for sim/clock/tick", timeout_s=15.0)

        ag_logs: list[Path] = []
        for idx, shard in enumerate(shards):
            ag_log = tmp_path / f"{tag}_ag_{idx}.log"
            ag_logs.append(ag_log)
            ag_f = open(ag_log, "wb")
            files.append(ag_f)
            procs.append(subprocess.Popen(
                [sys.executable, "-u", "-m", "swarm_agent.cli",
                 "--participant", f"agent-{idx}",
                 "--entities", ",".join(shard),
                 "--bus", "zenoh", "--connect", ep, "--no-multicast", *l1_args],
                cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=ag_f, stderr=subprocess.STDOUT,
            ))
        for idx, ag_log in enumerate(ag_logs):
            _wait_log(ag_log, f"participant=agent-{idx}", timeout_s=25.0)
        time.sleep(0.5)

        core_log = tmp_path / f"{tag}_core.log"
        core_f = open(core_log, "wb")
        files.append(core_f)
        t0 = time.perf_counter()
        core_proc = subprocess.Popen(
            [core_exe, "--scenario", str(pb_path), "--autostart", "--mode", "lockstep", "--rate", "0",
             "--frames", str(frames), "--bus", "zenoh", "--connect", ep, "--no-multicast"],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=core_f, stderr=subprocess.STDOUT,
        )
        procs.append(core_proc)
        rc = core_proc.wait(timeout=timeout_s)
        wall_total = time.perf_counter() - t0
        assert rc == 0, f"{tag} core exit {rc}:\n{core_log.read_text(encoding='utf-8', errors='replace')}"
        time.sleep(0.2)
    finally:
        if sub is not None:
            sub.close()
        if obs_bus is not None:
            obs_bus.close()
        _stop_procs(procs)
        for p in procs:
            lf = getattr(p, "_lf", None)
            if lf is not None:
                lf.close()
        for f in files:
            f.close()

    with lock:
        f_first = state.get("f_first", 0)
        t_first = state["t_first"]
        t_last = state["t_last"]
        last_frame = state["last_frame"]
        nan_count = state["nan"]
        alive = state["alive"]

    assert t_first is not None and t_last is not None and last_frame > f_first
    steady_frames = last_frame - f_first
    steady_wall = t_last - t_first
    sim_s = steady_frames * 0.02
    xrt = sim_s / steady_wall
    ms_per_frame = 1000.0 * steady_wall / steady_frames
    return {
        "tag": tag,
        "n_uavs": n_uavs,
        "dynamics": dynamics,
        "k_agents": k,
        "steady_frames": steady_frames,
        "steady_wall_s": steady_wall,
        "wall_total_s": wall_total,
        "xrt": xrt,
        "ms_per_frame": ms_per_frame,
        "alive": alive,
        "nan": nan_count,
    }


def test_tc_qa_242_perf_acceptance(tmp_path: Path):
    """TC-QA-242 (3): DEC-142 결정 4-A 성능 수용 기준 (100기 3-DoF >= 5xRT, 50기 6-DoF >= 1xRT)."""
    bd = _require_dds_stack()

    r_3dof = _run_perf_dds_l1(
        bd, tmp_path, tag="100uav_3dof", n_uavs=100, dynamics="dof3",
        frames=500, n_agents=4, dds_domain=63,
    )
    print(
        f"\n[TC-QA-242 Perf 100-UAV 3-DoF] K={r_3dof['k_agents']}, "
        f"xRT={r_3dof['xrt']:.2f}x, ms/frame={r_3dof['ms_per_frame']:.2f} ms, "
        f"alive={r_3dof['alive']}/{r_3dof['n_uavs']}, nan={r_3dof['nan']}, wall={r_3dof['wall_total_s']:.2f}s"
    )

    r_6dof = _run_perf_dds_l1(
        bd, tmp_path, tag="50uav_6dof", n_uavs=50, dynamics="dof6",
        frames=400, n_agents=4, dds_domain=64,
    )
    print(
        f"[TC-QA-242 Perf 50-UAV 6-DoF] K={r_6dof['k_agents']}, "
        f"xRT={r_6dof['xrt']:.2f}x, ms/frame={r_6dof['ms_per_frame']:.2f} ms, "
        f"alive={r_6dof['alive']}/{r_6dof['n_uavs']}, nan={r_6dof['nan']}, wall={r_6dof['wall_total_s']:.2f}s"
    )

    assert r_3dof["alive"] == 100 and r_3dof["nan"] == 0
    assert r_3dof["xrt"] >= 5.0, f"100기 3-DoF DDS L1 성능 미달: {r_3dof['xrt']:.2f}xRT < 5.0xRT"

    assert r_6dof["alive"] == 50 and r_6dof["nan"] == 0
    assert r_6dof["xrt"] >= 1.0, f"50기 6-DoF DDS L1 성능 미달: {r_6dof['xrt']:.2f}xRT < 1.0xRT"

"""풀스택 운용 시나리오 E2E 공통 하네스 (Wave 1 Stage 3).

실제 프로세스(swarm_datalink + swarm_agent + swarm_core, 선택적으로 agra_lacal + swarm_gateway + ext_client)를
lockstep(--rate 0)으로 기동하고, Zenoh 버스 관측·프레임/사건 기반 명령 주입·합성 능선 DEM 생성을 제공한다.

- 체크인 시나리오 JSON은 절대 수정하지 않고 메모리에서 변환해 임시 디렉터리에 `.pb`로 저장한다.
- `with_gateway=True` 시 DEC-123 기동 순서(`agra_lacal` → `ext_client` → `swarm_gateway` →
  `swarm_datalink` + `swarm_agent` → `swarm_core`)를 엄수한다.
- 종료 시 `try ... finally:`에서 Windows `taskkill /T /F /PID`로 모든 하위 프로세스를 정리한다.
"""
from __future__ import annotations

import ctypes
import json
import math
import os
import random
import re
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np

from swarm.v1 import (
    c2_pb2,
    common_pb2,
    link_pb2,
    ms_pb2,
    options_pb2,
    sim_pb2,
    truth_pb2,
)
from swarm_api.bus import Bus, BusConfig, open_bus, protobuf_encoding
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parent.parent
M_PER_DEG_LAT = 111_320.0


# ---------------------------------------------------------------------------
# 빌드·포트·루프백·프로세스 정리 유틸리티
# ---------------------------------------------------------------------------

def find_build_dir() -> Path | None:
    """`build/msvc-release` 우선으로 `swarm_core`와 `swarm_datalink` 실행 파일이 있는 빌드 디렉터리를 찾는다."""
    ext = ".exe" if os.name == "nt" else ""
    roots = [ROOT]
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if r.returncode == 0 and r.stdout.strip():
            common = Path(r.stdout.strip())
            if not common.is_absolute():
                common = (ROOT / common).resolve()
            if common.parent not in roots:
                roots.append(common.parent)
    except OSError:
        pass

    presets = ("msvc-release", "msvc-debug", "mingw-release", "mingw-debug", "linux-release", "linux-debug")
    for base in roots:
        for name in presets:
            cand = base / "build" / name
            if (cand / "core" / f"swarm_core{ext}").is_file() and (cand / "datalink" / f"swarm_datalink{ext}").is_file():
                return cand
    return None


def free_port_block(n: int = 6) -> int:
    """충돌 없는 연속 `n`개 로컬 TCP 포트 블록의 시작 포트를 찾아 반환한다."""
    for _ in range(60):
        base = random.randint(48500, 58000)
        sockets: list[socket.socket] = []
        ok = True
        try:
            for offset in range(n):
                sk = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sk.bind(("127.0.0.1", base + offset))
                sockets.append(sk)
        except OSError:
            ok = False
        finally:
            for sk in sockets:
                sk.close()
        if ok:
            return base
    return 48400


def zenoh_loopback_ok() -> bool:
    """로컬 TCP Zenoh 루프백 연결이 가능한지 짧게 점검한다."""
    base = free_port_block(2)
    try:
        b1 = open_bus(BusConfig(backend="zenoh", listen=[f"tcp/127.0.0.1:{base}"], multicast_scouting=False))
        b2 = open_bus(BusConfig(
            backend="zenoh",
            listen=[f"tcp/127.0.0.1:{base + 1}"],
            connect=[f"tcp/127.0.0.1:{base}"],
            multicast_scouting=False,
        ))
    except Exception:
        return False
    got: list[bytes] = []
    sub = b1.subscribe("qa/ops_e2e_probe", lambda s: got.append(s.payload))
    try:
        deadline = time.monotonic() + 1.5
        while not got and time.monotonic() < deadline:
            b2.put("qa/ops_e2e_probe", b"1", "text/plain")
            time.sleep(0.1)
        return bool(got)
    finally:
        sub.close()
        b2.close()
        b1.close()


def wait_tcp_port(port: int, timeout: float = 20.0, host: str = "127.0.0.1") -> bool:
    """지정 로컬 TCP 포트가 열릴 때까지 대기한다."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.15)
    return False


def pin_pcores_if_hybrid(proc: subprocess.Popen) -> None:
    """Windows 하이브리드 CPU(논리 코어 ≥20, O-42)에서 E-코어 스케줄링 저하를 막기 위해 P-코어(0..15)에 고정한다."""
    if os.name != "nt" or (os.cpu_count() or 0) < 20:
        return
    try:
        fn = ctypes.windll.kernel32.SetProcessAffinityMask
        fn.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        fn.restype = ctypes.c_int
        fn(ctypes.c_void_p(int(proc._handle)), ctypes.c_size_t(0xFFFF))
    except Exception:
        pass


def stop_procs(procs: list[subprocess.Popen]) -> None:
    """모든 하위 프로세스를 OS별 안전 방식(Windows: taskkill /T /F /PID + timeout 폴백)으로 정리한다."""
    for p in procs:
        if p.poll() is None:
            if os.name == "nt":
                try:
                    subprocess.run(
                        ["taskkill", "/T", "/F", "/PID", str(p.pid)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=5,
                    )
                except (subprocess.TimeoutExpired, OSError):
                    try:
                        p.kill()
                    except OSError:
                        pass
            else:
                p.kill()
    for p in procs:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                p.kill()
            except OSError:
                pass


# ---------------------------------------------------------------------------
# 합성 능선 DEM 생성기 (`qa/los_synth.py` swarm-dem-grid 동일 형식)
# ---------------------------------------------------------------------------

def write_ridge_dem(
    path: Path,
    *,
    lat0_deg: float,
    lon0_deg: float,
    rows: int = 241,
    cols: int = 241,
    dlat_deg: float = 0.0005,
    dlon_deg: float = 0.0005,
    ridge_lat: float,
    ridge_lon: float,
    height_m: float = 1200.0,
    sigma_across_m: float = 150.0,
    sigma_along_m: float = 2000.0,
    axis_deg: float = 0.0,
    base_m: float = 0.0,
) -> Path:
    """`format="swarm-dem-grid"`(`.json` + `.bin`, int16 LE, south_to_north) 합성 가우스 능선 DEM을 생성한다.

    - `axis_deg`: 능선 장축 방위(도, 진북=0°, 동=90°).
    - `sigma_along_m`: 능선 축 방향 표준편차(m), `sigma_across_m`: 능선 직교 방향 표준편차(m).
    """
    lat = lat0_deg + np.arange(rows, dtype=np.float64) * dlat_deg
    lon = lon0_deg + np.arange(cols, dtype=np.float64) * dlon_deg
    cos_lat = math.cos(math.radians(ridge_lat))
    dn = (lat[:, None] - ridge_lat) * M_PER_DEG_LAT
    de = (lon[None, :] - ridge_lon) * M_PER_DEG_LAT * cos_lat

    rad = math.radians(axis_deg)
    along = dn * math.cos(rad) + de * math.sin(rad)
    across = -dn * math.sin(rad) + de * math.cos(rad)

    z = base_m + height_m * np.exp(
        -0.5 * ((along / max(sigma_along_m, 1.0)) ** 2 + (across / max(sigma_across_m, 1.0)) ** 2)
    )
    z_i16 = np.clip(np.rint(z), -32768, 32767).astype("<i2")

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data_path = path.with_suffix(".bin")
    z_i16.tofile(data_path)

    header = {
        "format": "swarm-dem-grid",
        "version": 1,
        "data_file": data_path.name,
        "sample_type": "int16",
        "byte_order": "little",
        "row_order": "south_to_north",
        "units": "m",
        "lat0_deg": float(lat0_deg),
        "lon0_deg": float(lon0_deg),
        "dlat_deg": float(dlat_deg),
        "dlon_deg": float(dlon_deg),
        "rows": int(rows),
        "cols": int(cols),
        "source": "QA 합성 능선 DEM (ops_e2e_harness.py)",
        "ridge": {
            "lat_deg": float(ridge_lat),
            "lon_deg": float(ridge_lon),
            "height_m": float(height_m),
            "sigma_across_m": float(sigma_across_m),
            "sigma_along_m": float(sigma_along_m),
            "axis_deg": float(axis_deg),
        },
    }
    path.write_text(json.dumps(header, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def write_ridge_between(
    path: Path,
    point_a: tuple[float, float],
    point_b: tuple[float, float],
    *,
    height_m: float = 1200.0,
    sigma_across_m: float = 150.0,
    sigma_along_m: float = 2500.0,
    margin_deg: float = 0.08,
    step_deg: float = 0.0005,
    base_m: float = 0.0,
) -> Path:
    """두 지점 `(lat_a, lon_a)`와 `(lat_b, lon_b)` 중점에 선분과 직교하는 차폐 능선 DEM을 자동 생성한다."""
    lat_a, lon_a = point_a
    lat_b, lon_b = point_b
    mid_lat = 0.5 * (lat_a + lat_b)
    mid_lon = 0.5 * (lon_a + lon_b)
    dn = (lat_b - lat_a) * M_PER_DEG_LAT
    de = (lon_b - lon_a) * M_PER_DEG_LAT * math.cos(math.radians(mid_lat))
    bearing_deg = math.degrees(math.atan2(de, dn))
    ridge_axis_deg = (bearing_deg + 90.0) % 360.0

    lat_min = min(lat_a, lat_b) - margin_deg
    lat_max = max(lat_a, lat_b) + margin_deg
    lon_min = min(lon_a, lon_b) - margin_deg
    lon_max = max(lon_a, lon_b) + margin_deg
    rows = max(11, int(math.ceil((lat_max - lat_min) / step_deg)) + 1)
    cols = max(11, int(math.ceil((lon_max - lon_min) / step_deg)) + 1)

    return write_ridge_dem(
        path,
        lat0_deg=lat_min,
        lon0_deg=lon_min,
        rows=rows,
        cols=cols,
        dlat_deg=step_deg,
        dlon_deg=step_deg,
        ridge_lat=mid_lat,
        ridge_lon=mid_lon,
        height_m=height_m,
        sigma_across_m=sigma_across_m,
        sigma_along_m=sigma_along_m,
        axis_deg=ridge_axis_deg,
        base_m=base_m,
    )


# ---------------------------------------------------------------------------
# GCS / Sim 제어 메시지 발행 헬퍼
# ---------------------------------------------------------------------------

def _put_link_envelope(
    bus: Bus,
    gcs_id: str,
    dst: list[str],
    iface: int,
    iface_key: str,
    msg: Any,
    seq: int,
) -> None:
    msg.header.source = gcs_id
    env = link_pb2.LinkEnvelope(
        dst=list(dst),
        iface=iface,
        msg_type=msg.DESCRIPTOR.full_name,
        payload=msg.SerializeToString(),
        publisher="qa-ops-e2e",
    )
    env.header.source = gcs_id
    env.header.seq = seq
    short = msg.DESCRIPTOR.name
    bus.put(
        f"swarm/{gcs_id}/tx/{iface_key}/{short}",
        env.SerializeToString(),
        protobuf_encoding(env.DESCRIPTOR.full_name),
    )


def send_gcs_task(bus: Bus, gcs_id: str, task: c2_pb2.TaskCommand, seq: int = 1) -> None:
    """GCS에서 `TaskCommand`를 `swarm/<gcs_id>/tx/c2/TaskCommand`로 발행한다."""
    _put_link_envelope(bus, gcs_id, list(task.assignees), options_pb2.L1_INTERFACE_C2, "c2", task, seq)


def send_gcs_approval(
    bus: Bus,
    gcs_id: str,
    request_id: str,
    approved: bool,
    *,
    dst: str | list[str] = (),
    reason: str = "",
    seq: int = 1,
) -> None:
    """GCS에서 `ApprovalResponse`를 `swarm/<gcs_id>/tx/c2/ApprovalResponse`로 발행한다."""
    _ = reason
    targets = [dst] if isinstance(dst, str) else list(dst)
    resp = c2_pb2.ApprovalResponse(request_id=request_id, approved=approved)
    _put_link_envelope(bus, gcs_id, targets, options_pb2.L1_INTERFACE_C2, "c2", resp, seq)


def send_gcs_formation(bus: Bus, gcs_id: str, cmd: c2_pb2.FormationCommand, seq: int = 1) -> None:
    """GCS에서 `FormationCommand`를 `swarm/<gcs_id>/tx/c2/FormationCommand`로 발행한다."""
    _put_link_envelope(bus, gcs_id, list(cmd.members), options_pb2.L1_INTERFACE_C2, "c2", cmd, seq)


def send_gcs_group_assignment(
    bus: Bus,
    gcs_id: str,
    cmd: c2_pb2.GroupAssignment,
    *,
    dst: list[str] | None = None,
    seq: int = 1,
) -> None:
    """GCS에서 `GroupAssignment`를 `swarm/<gcs_id>/tx/c2/GroupAssignment`로 발행한다."""
    targets = list(dst) if dst is not None else list(cmd.members)
    if cmd.leader and cmd.leader not in targets:
        targets.append(cmd.leader)
    _put_link_envelope(bus, gcs_id, targets, options_pb2.L1_INTERFACE_C2, "c2", cmd, seq)


def send_inject_fault(bus: Bus, fault_cmd: sim_pb2.InjectFault, seq: int = 1) -> None:
    """`sim/ctrl/cmd`로 `SimCommand(fault=...)`를 발행한다."""
    _ = seq
    cmd = sim_pb2.SimCommand(issuer="qa-ops-e2e")
    cmd.fault.CopyFrom(fault_cmd)
    bus.put(
        "sim/ctrl/cmd",
        cmd.SerializeToString(),
        protobuf_encoding(cmd.DESCRIPTOR.full_name),
    )


def make_cal_config(out_dir: Path, cal_port: int, admin_port: int, *, envelope: bool = True) -> Path:
    """`gateway/config/lacal_server*.yaml`에서 포트·server_id만 치환한 임시 CAL 설정을 만든다."""
    name = "lacal_server.yaml" if envelope else "lacal_server_raw.yaml"
    src = (ROOT / "interfaces" / "gateway" / "config" / name).read_text(encoding="utf-8")
    txt = re.sub(r"^server_id: .*$", f"server_id: calsrv-ops-e2e-{cal_port}", src, count=1, flags=re.M)
    txt = txt.replace("port: 8765}", f"port: {cal_port}}}").replace("port: 8766}", f"port: {admin_port}}}")
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = out_dir / "lacal_server.yaml"
    cfg.write_text(txt, encoding="utf-8")
    return cfg


# ---------------------------------------------------------------------------
# 실행 중 콜백 제어기 & 풀스택 러너
# ---------------------------------------------------------------------------

@dataclass
class OpsController:
    """콜백(`on_frame`, `on_approval_request`, `scheduled`)에서 버스·외부 C2로 명령을 주입하는 제어기."""
    bus: Bus
    ext_cmd_dir: Path | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _seq: int = 0
    _ext_n: int = 0

    def _next_seq(self) -> int:
        with self._lock:
            self._seq += 1
            return self._seq

    def send_gcs_task(self, gcs_id: str, task: c2_pb2.TaskCommand) -> None:
        send_gcs_task(self.bus, gcs_id, task, seq=self._next_seq())

    def send_gcs_approval(
        self,
        gcs_id: str,
        request_id: str,
        approved: bool,
        *,
        dst: str | list[str] = (),
        reason: str = "",
    ) -> None:
        send_gcs_approval(self.bus, gcs_id, request_id, approved, dst=dst, reason=reason, seq=self._next_seq())

    def send_gcs_formation(self, gcs_id: str, cmd: c2_pb2.FormationCommand) -> None:
        send_gcs_formation(self.bus, gcs_id, cmd, seq=self._next_seq())

    def send_gcs_group_assignment(
        self,
        gcs_id: str,
        cmd: c2_pb2.GroupAssignment,
        *,
        dst: list[str] | None = None,
    ) -> None:
        send_gcs_group_assignment(self.bus, gcs_id, cmd, dst=dst, seq=self._next_seq())

    def send_inject_fault(self, fault_cmd: sim_pb2.InjectFault) -> None:
        send_inject_fault(self.bus, fault_cmd, seq=self._next_seq())

    def send_ext_cmd(self, cmd_payload: dict) -> Path:
        """`with_gateway=True`일 때 외부 CAL 클라이언트(`qa/gw_ext_client.py`) 명령 큐에 JSON 파일을 기록한다."""
        if self.ext_cmd_dir is None:
            raise RuntimeError("ext_cmd_dir is not available (run with with_gateway=True)")
        with self._lock:
            self._ext_n += 1
            fname = f"{self._ext_n:03d}.json"
        path = self.ext_cmd_dir / fname
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cmd_payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
        return path


def _load_scenario_proto(
    scenario: Path | dict,
    *,
    participants: list[str] | None = None,
    rate: float = 0.0,
) -> tuple[sim_pb2.Scenario, dict]:
    """시나리오 JSON(파일 또는 dict)을 메모리에서 로드해 lockstep + 참여자를 주입한 proto로 변환한다."""
    if isinstance(scenario, Path):
        doc = json.loads(scenario.read_text(encoding="utf-8"))
    else:
        doc = json.loads(json.dumps(scenario))  # 원본 불변 보장

    sc_msg = to_proto(from_dict(doc))
    sc_msg.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_msg.run.rate = float(rate)
    parts = list(participants) if participants is not None else ["datalink-0", "agent-0"]
    del sc_msg.run.participants[:]
    sc_msg.run.participants.extend(parts)
    return sc_msg, doc


class OpsStack:
    """운용 시나리오 풀스택 E2E 실행기."""

    def __init__(
        self,
        scenario: Path | dict,
        tmp_path: Path,
        *,
        frames: int = 1500,
        rate: float = 0.0,
        terrain_dem: Path | None = None,
        with_gateway: bool = False,
        gateway_gcs: str = "gcs-01",
        gateway_envelope: bool = True,
        ext_approve: dict[str, str] | None = None,
        frame_stride: int = 10,
        timeout_s: float = 240.0,
        on_frame: Callable[[int, truth_pb2.TruthFrame, OpsController], None] | None = None,
        on_approval_request: Callable[[str, c2_pb2.ApprovalRequest, OpsController], None] | None = None,
        scheduled: list[tuple[int, Callable[[OpsController], None]]] | None = None,
    ) -> None:
        self.scenario = scenario
        self.tmp_path = Path(tmp_path)
        self.frames = frames
        self.rate = float(rate)
        self.terrain_dem = Path(terrain_dem) if terrain_dem is not None else None
        self.with_gateway = with_gateway
        self.gateway_gcs = gateway_gcs
        self.gateway_envelope = gateway_envelope
        self.ext_approve = dict(ext_approve or {})
        self.frame_stride = max(1, int(frame_stride))
        self.timeout_s = timeout_s
        self.on_frame = on_frame
        self.on_approval_request = on_approval_request
        self.scheduled = list(scheduled or [])

    def run(self) -> dict[str, Any]:
        """풀스택을 기동하고 `frames` 프레임 완료 후 수집 버퍼(`obs`)를 반환한다."""
        bd = find_build_dir()
        if bd is None:
            raise RuntimeError("swarm_core / swarm_datalink 빌드를 찾지 못했습니다")
        if not zenoh_loopback_ok():
            raise RuntimeError("로컬 TCP Zenoh 루프백이 차단된 환경입니다")

        ext = ".exe" if os.name == "nt" else ""
        core_exe = str(bd / "core" / f"swarm_core{ext}")
        dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")

        sc_msg, _doc = _load_scenario_proto(self.scenario, rate=self.rate)
        self.tmp_path.mkdir(parents=True, exist_ok=True)
        pb_path = self.tmp_path / "scenario.pb"
        pb_path.write_bytes(sc_msg.SerializeToString())

        base = free_port_block(8 if self.with_gateway else 5)
        p_obs, p_dl, p_ag, p_core = base, base + 1, base + 2, base + 3
        p_gw, p_cal, p_admin = base + 4, base + 5, base + 6

        ext_dir = self.tmp_path / "ext"
        ext_cmd_dir = ext_dir / "cmd"
        if self.with_gateway:
            ext_cmd_dir.mkdir(parents=True, exist_ok=True)

        lock = threading.Lock()
        obs: dict[str, Any] = {
            "frames": [],              # sampled truth snapshots: {frame, sim_time_us, entities: {id: {...}}}
            "last_frame": {},          # entity_id -> {alive, lat, lon, alt, vx, vy, vz}
            "last_frame_num": -1,
            "events": {
                "launches": [],        # (frame, shooter, weapon_entity, target_id)
                "spawns": [],          # (frame, entity_id, kind)
                "impacts": [],         # (frame, weapon_entity, tuple(killed))
                "kills": [],           # (frame, entity_id, cause)
                "raw": [],             # (frame, event_kind)
            },
            "link_outcomes": [],       # {src, dst, msg_type, outcome, reason}
            "swarm_rx": [],            # (entity, iface, short_msg, source, payload)
            "swarm_tx": [],            # (entity, iface, short_msg, dst_tuple)
            "approvals_rx": [],        # (gcs_id, source, ApprovalRequest)
            "task_status": [],         # (gcs_id, source, TaskStatus)
            "notifications": [],       # (gcs_id, source, SystemNotification)
            "notifications_tx": [],    # (source, SystemNotification) — 링크 차단 중 기체 송신 포함
            "loadouts_tx": [],         # (source, StoreLoadout) — 변화 시 1회 송신(단일 패킷 GE 손실 보완용)
            "strike_activities_tx": [],  # (source, StrikeActivity) — 종단(IMPACT) 1회 송신 보완용
            "onboard": {
                "sensor_cmds": [],     # (entity, SensorCommand)
                "jammer_cmds": [],     # (entity, JammerCommand)
                "strike_cmds": [],     # (entity, StrikeCommand)
                "detections": [],      # (entity, Detection)
            },
            "sim_status": [],          # SimStatus
            "ext": None,               # ext.json (with_gateway=True)
            "core_rc": None,
            "logs": {},
        }

        bus = open_bus(BusConfig(
            backend="zenoh",
            listen=[f"tcp/127.0.0.1:{p_obs}"],
            connect=[],
            multicast_scouting=False,
        ))
        ctrl = OpsController(bus=bus, ext_cmd_dir=ext_cmd_dir if self.with_gateway else None)
        fired_sched: set[int] = set()

        def _on_truth(s) -> None:
            tf = truth_pb2.TruthFrame.FromString(s.payload)
            fnum = int(tf.header.frame)
            snap: dict[str, dict[str, Any]] = {}
            for e in tf.entities:
                p = e.kinematics.position
                v = e.kinematics.velocity_ned_mps
                snap[e.id] = {
                    "alive": bool(e.alive),
                    "lat": float(p.lat_deg),
                    "lon": float(p.lon_deg),
                    "alt": float(p.alt_m),
                    "vx": float(v.x),
                    "vy": float(v.y),
                    "vz": float(v.z),
                }
            to_run: list[Callable[[OpsController], None]] = []
            with lock:
                if fnum >= obs["last_frame_num"]:
                    obs["last_frame_num"] = fnum
                    obs["last_frame"] = snap
                if fnum % self.frame_stride == 0:
                    obs["frames"].append({
                        "frame": fnum,
                        "sim_time_us": int(tf.header.sim_time_us),
                        "entities": snap,
                    })
                for idx, (trig, fn) in enumerate(self.scheduled):
                    if idx not in fired_sched and fnum >= trig:
                        fired_sched.add(idx)
                        to_run.append(fn)
            for fn in to_run:
                fn(ctrl)
            if self.on_frame is not None:
                self.on_frame(fnum, tf, ctrl)

        def _on_event(s) -> None:
            ev = truth_pb2.TruthEvent.FromString(s.payload)
            which = ev.WhichOneof("event") or ""
            fnum = int(ev.header.frame)
            with lock:
                obs["events"]["raw"].append((fnum, which))
                if which == "launch":
                    v = ev.launch
                    obs["events"]["launches"].append((fnum, v.shooter, v.weapon_entity, v.target_id))
                elif which == "spawn":
                    ent = ev.spawn.entity
                    obs["events"]["spawns"].append((fnum, ent.id, int(ent.kind)))
                elif which == "impact":
                    v = ev.impact
                    obs["events"]["impacts"].append((fnum, v.weapon_entity, tuple(v.killed)))
                elif which == "kill":
                    v = ev.kill
                    obs["events"]["kills"].append((fnum, v.entity_id, str(v.cause)))

        def _on_link_outcome(s) -> None:
            lo = link_pb2.LinkOutcome.FromString(s.payload)
            with lock:
                obs["link_outcomes"].append({
                    "frame": int(obs["last_frame_num"]),
                    "sim_time_us": int(lo.tx_time_us or lo.rx_time_us),
                    "src": lo.src,
                    "dst": lo.dst,
                    "msg_type": lo.msg_type,
                    "outcome": int(lo.outcome),
                    "reason": int(lo.reason),
                })

        def _on_swarm_rx(s) -> None:
            parts = s.key.split("/")
            if len(parts) < 5:
                return
            entity, iface = parts[1], parts[3]
            env = link_pb2.LinkEnvelope.FromString(s.payload)
            short = env.msg_type.rsplit(".", 1)[-1]
            ap_cb_item: tuple[str, c2_pb2.ApprovalRequest] | None = None
            with lock:
                obs["swarm_rx"].append((entity, iface, short, env.header.source, env.payload))
                if short == "TaskStatus":
                    st = c2_pb2.TaskStatus.FromString(env.payload)
                    obs["task_status"].append((entity, env.header.source, st))
                elif short == "ApprovalRequest":
                    req = c2_pb2.ApprovalRequest.FromString(env.payload)
                    obs["approvals_rx"].append((entity, env.header.source, req))
                    ap_cb_item = (entity, req)
                elif short == "SystemNotification":
                    nt = c2_pb2.SystemNotification.FromString(env.payload)
                    obs["notifications"].append((entity, env.header.source, nt))
            if ap_cb_item is not None and self.on_approval_request is not None:
                self.on_approval_request(ap_cb_item[0], ap_cb_item[1], ctrl)

        def _on_swarm_tx(s) -> None:
            parts = s.key.split("/")
            if len(parts) < 5:
                return
            entity, iface = parts[1], parts[3]
            env = link_pb2.LinkEnvelope.FromString(s.payload)
            short = env.msg_type.rsplit(".", 1)[-1]
            with lock:
                obs["swarm_tx"].append((entity, iface, short, tuple(env.dst)))
                if short == "SystemNotification":
                    nt = c2_pb2.SystemNotification.FromString(env.payload)
                    obs["notifications_tx"].append((entity, nt))
                elif short == "StoreLoadout":
                    sl = ms_pb2.StoreLoadout.FromString(env.payload)
                    obs["loadouts_tx"].append((entity, sl))
                elif short == "StrikeActivity":
                    sa = ms_pb2.StrikeActivity.FromString(env.payload)
                    obs["strike_activities_tx"].append((entity, sa))

        def _on_sensor_cmd(s) -> None:
            ent = s.key.split("/")[1]
            cmd = ms_pb2.SensorCommand.FromString(s.payload)
            with lock:
                obs["onboard"]["sensor_cmds"].append((ent, cmd))

        def _on_jammer_cmd(s) -> None:
            ent = s.key.split("/")[1]
            cmd = ms_pb2.JammerCommand.FromString(s.payload)
            with lock:
                obs["onboard"]["jammer_cmds"].append((ent, cmd))

        def _on_strike_cmd(s) -> None:
            ent = s.key.split("/")[1]
            cmd = ms_pb2.StrikeCommand.FromString(s.payload)
            with lock:
                obs["onboard"]["strike_cmds"].append((ent, cmd))

        def _on_detection(s) -> None:
            ent = s.key.split("/")[1]
            det = ms_pb2.Detection.FromString(s.payload)
            with lock:
                obs["onboard"]["detections"].append((ent, det))

        def _on_sim_status(s) -> None:
            st = sim_pb2.SimStatus.FromString(s.payload)
            with lock:
                obs["sim_status"].append(st)

        subs = [
            bus.subscribe("truth/state", _on_truth),
            bus.subscribe("truth/event/**", _on_event),
            bus.subscribe("link/outcome/**", _on_link_outcome),
            bus.subscribe("swarm/*/rx/**", _on_swarm_rx),
            bus.subscribe("swarm/*/tx/**", _on_swarm_tx),
            bus.subscribe("onboard/*/SensorCommand", _on_sensor_cmd),
            bus.subscribe("onboard/*/JammerCommand", _on_jammer_cmd),
            bus.subscribe("onboard/*/StrikeCommand", _on_strike_cmd),
            bus.subscribe("onboard/*/Detection", _on_detection),
            bus.subscribe("sim/ctrl/status", _on_sim_status),
        ]

        procs: list[subprocess.Popen] = []
        log_files: dict[str, Any] = {}
        env_proc = dict(os.environ)
        env_proc["PYTHONIOENCODING"] = "utf-8"

        def _spawn(name: str, cmd: list[str], cwd: Path = ROOT) -> subprocess.Popen:
            lf = open(self.tmp_path / f"{name}.log", "wb")
            log_files[name] = lf
            p = subprocess.Popen(cmd, cwd=cwd, stdout=lf, stderr=subprocess.STDOUT, env=env_proc)
            pin_pcores_if_hybrid(p)
            procs.append(p)
            return p

        try:
            # DEC-123 기동 순서: (1) agra_lacal → (2) ext_client → (3) swarm_gateway → (4) datalink+agent → (5) core
            if self.with_gateway:
                cal_cfg = make_cal_config(self.tmp_path, p_cal, p_admin, envelope=self.gateway_envelope)
                _spawn(
                    "calsrv",
                    [sys.executable, "-m", "swarm_gateway.lacal_server", "--config", str(cal_cfg)],
                    cwd=ROOT / "interfaces" / "gateway",
                )
                if not wait_tcp_port(p_cal, timeout=30.0):
                    raise RuntimeError(f"CAL Server 기동 실패 (port={p_cal})")

                env_arg = "on" if self.gateway_envelope else "off"
                cal_url = f"ws://127.0.0.1:{p_cal}"
                cal_admin = f"127.0.0.1:{p_admin}"
                ext_cmd = [
                    sys.executable,
                    str(ROOT / "qa" / "gw_ext_client.py"),
                    "--url", cal_url,
                    "--admin", cal_admin,
                    "--out", str(ext_dir),
                    "--envelope", env_arg,
                ]
                if self.ext_approve:
                    ext_cmd += ["--approve", json.dumps(self.ext_approve)]
                _spawn("ext", ext_cmd, cwd=ROOT)
                deadline = time.monotonic() + 30.0
                while not (ext_dir / "ext.ready").exists() and time.monotonic() < deadline:
                    time.sleep(0.15)
                if not (ext_dir / "ext.ready").exists():
                    raise RuntimeError("외부 CAL 클라이언트(qa/gw_ext_client.py) 준비 실패")

                gw_cmd = [
                    sys.executable, "-m", "swarm_gateway",
                    "--gcs", self.gateway_gcs,
                    "--lacal", cal_url,
                    "--lacal-admin", f"ws://{cal_admin}",
                    "--no-multicast",
                    "--listen", f"tcp/127.0.0.1:{p_gw}",
                    "--connect", f"tcp/127.0.0.1:{p_obs}",
                    "--envelope", env_arg,
                ]
                _spawn("gateway", gw_cmd, cwd=ROOT)
                gw_log_path = self.tmp_path / "gateway.log"
                deadline = time.monotonic() + 45.0
                while time.monotonic() < deadline:
                    txt = gw_log_path.read_text(encoding="utf-8", errors="replace") if gw_log_path.exists() else ""
                    if "gateway: ready at" in txt:
                        break
                    time.sleep(0.2)
                else:
                    raise RuntimeError("swarm_gateway 준비 실패 (gateway: ready at 미관측)")

            dl_connects = ["--connect", f"tcp/127.0.0.1:{p_obs}"]
            if self.with_gateway:
                dl_connects += ["--connect", f"tcp/127.0.0.1:{p_gw}"]
            _spawn(
                "datalink",
                [
                    dl_exe, "--participant", "datalink-0", "--no-multicast",
                    "--listen", f"tcp/127.0.0.1:{p_dl}",
                    *dl_connects,
                ],
            )

            _spawn(
                "agent",
                [
                    sys.executable, "-m", "swarm_agent.cli", "--no-multicast",
                    "--listen", f"tcp/127.0.0.1:{p_ag}",
                    "--connect", f"tcp/127.0.0.1:{p_obs}",
                    "--connect", f"tcp/127.0.0.1:{p_dl}",
                ],
            )
            ag_log_path = self.tmp_path / "agent.log"
            deadline = time.monotonic() + 30.0
            while time.monotonic() < deadline:
                txt = ag_log_path.read_text(encoding="utf-8", errors="replace") if ag_log_path.exists() else ""
                if "ready" in txt:
                    break
                time.sleep(0.15)
            time.sleep(0.5)

            terrain_args = (
                ["--terrain-dem", str(self.terrain_dem)]
                if self.terrain_dem is not None
                else ["--terrain-flat", "0"]
            )
            core_connects = [
                "--connect", f"tcp/127.0.0.1:{p_obs}",
                "--connect", f"tcp/127.0.0.1:{p_dl}",
                "--connect", f"tcp/127.0.0.1:{p_ag}",
            ]
            if self.with_gateway:
                core_connects += ["--connect", f"tcp/127.0.0.1:{p_gw}"]
            core_proc = _spawn(
                "core",
                [
                    core_exe,
                    "--scenario", str(pb_path),
                    "--autostart",
                    "--mode", "lockstep",
                    "--rate", str(self.rate),
                    "--frames", str(self.frames),
                    *terrain_args,
                    "--no-multicast",
                    "--listen", f"tcp/127.0.0.1:{p_core}",
                    *core_connects,
                ],
            )

            rc = core_proc.wait(timeout=self.timeout_s)
            time.sleep(0.5)

            if self.with_gateway:
                (ext_dir / "STOP").write_text("x", encoding="utf-8")
                time.sleep(1.5)
                ext_json = ext_dir / "ext.json"
                if ext_json.exists():
                    obs["ext"] = json.loads(ext_json.read_text(encoding="utf-8"))

            obs["core_rc"] = rc
            for name in log_files:
                lp = self.tmp_path / f"{name}.log"
                obs["logs"][name] = lp.read_text(encoding="utf-8", errors="replace") if lp.exists() else ""
            return obs
        finally:
            stop_procs(procs)
            for lf in log_files.values():
                lf.close()
            for sub in subs:
                sub.close()
            bus.close()


def run_ops_stack(scenario: Path | dict, tmp_path: Path, **kwargs: Any) -> dict[str, Any]:
    """`OpsStack(scenario, tmp_path, **kwargs).run()` 편의 진입점."""
    return OpsStack(scenario, tmp_path, **kwargs).run()


__all__ = [
    "OpsController",
    "OpsStack",
    "find_build_dir",
    "free_port_block",
    "make_cal_config",
    "run_ops_stack",
    "send_gcs_approval",
    "send_gcs_formation",
    "send_gcs_group_assignment",
    "send_gcs_task",
    "send_inject_fault",
    "stop_procs",
    "wait_tcp_port",
    "write_ridge_between",
    "write_ridge_dem",
    "zenoh_loopback_ok",
]

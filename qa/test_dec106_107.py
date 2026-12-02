"""DEC-106 / DEC-107 통합 시험 (InMemoryBus + 실스택 swarm_core·swarm_datalink·swarm-agent).

- DEC-106: 기본 MA(waypoint, formation 리더)의 Track·Jam·Strike 수행, 교전 기준(weapons_free/no_strike),
  및 MS SensorCommand(PO_Command) 지향·종료 해제를 검증한다.
- DEC-107: 재머 소유 기체 자신의 수신 면제 vs 동일 재밍 구역 내 타 기체 JAMMED 손실을 검증한다.

실행:
  pytest qa/test_dec106_107.py -v
  python qa/test_dec106_107.py
"""
from __future__ import annotations

import json
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from swarm.v1 import c2_pb2, common_pb2, entity_pb2, link_pb2, mp_pb2, ms_pb2, p2p_pb2, sim_pb2, truth_pb2
from swarm_agent.testing import Harness, make_scenario, send_c2
from swarm_api import BusConfig, keys, open_bus
from swarm_api.bus import protobuf_encoding
from swarm_api.geo import ned_offset, offset_geo
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parent.parent
S = common_pb2
ACC = S.COMMAND_STATE_ACCEPTED
REJ = S.COMMAND_STATE_REJECTED
EXE = S.COMMAND_STATE_EXECUTING
DONE = S.COMMAND_STATE_COMPLETED
CAN = S.COMMAND_STATE_CANCELLED
RED = entity_pb2.SIDE_RED

ORIGIN = (37.5, 128.0)


def _geo(n: float, e: float) -> tuple[float, float]:
    lat, lon = offset_geo(ORIGIN[0], ORIGIN[1], n, e)
    return float(lat), float(lon)


def _put_onboard(h: Harness, msg, who: str) -> None:
    msg.header.source = who
    msg.header.frame = max(0, h.core.frame - 2)
    msg.header.sim_time_us = msg.header.frame * h.core.dt_us
    h.bus.put(
        keys.onboard(who, msg.DESCRIPTOR.name),
        msg.SerializeToString(),
        protobuf_encoding(msg.DESCRIPTOR.full_name),
    )


def _detect(h: Harness, target: str, n: float, e: float, who: str = "uav-001", side: int = RED) -> None:
    d = ms_pb2.Detection(
        payload_id="cam0",
        target_id=target,
        kind=entity_pb2.ENTITY_KIND_GROUND_TARGET,
        side=side,
    )
    d.position.lat_deg, d.position.lon_deg = _geo(n, e)
    _put_onboard(h, d, who)


def _spy_ms(h: Harness, who: str) -> dict[str, list]:
    rec: dict[str, list] = {"sensor": [], "jammer": [], "strike": []}
    h.bus.subscribe(
        keys.onboard(who, "SensorCommand"),
        lambda s: rec["sensor"].append(ms_pb2.SensorCommand.FromString(s.payload)),
    )
    h.bus.subscribe(
        keys.onboard(who, "JammerCommand"),
        lambda s: rec["jammer"].append(ms_pb2.JammerCommand.FromString(s.payload)),
    )
    h.bus.subscribe(
        keys.onboard(who, "StrikeCommand"),
        lambda s: rec["strike"].append(ms_pb2.StrikeCommand.FromString(s.payload)),
    )
    return rec


def _task_states(h: Harness, who: str, task_id: str) -> list[tuple[int, str]]:
    return [
        (m.state, m.reason)
        for m in h.gcs_rx
        if m.DESCRIPTOR.name == "TaskStatus" and m.header.source == who and m.task_id == task_id
    ]


def _make_uav_scenario(n: int, ma: str, stores_by_id: dict[str, list[tuple[str, str, int]]],
                       params: dict | None = None, criteria: mp_pb2.EngagementCriteria | None = None):
    sc = make_scenario(n, ma, params or {}, course_deg=0.0)
    for e in sc.entities:
        for sid, typ, cnt in stores_by_id.get(e.id, []):
            e.payloads.add(id=sid, type=typ, profile="x", count=cnt)
    if criteria is not None:
        sc.engagement_criteria.CopyFrom(criteria)
    return sc


# ============================================================================
# Part A: InMemoryBus 통합 시험 (DEC-106 / DEC-107, 항상 실행)
# ============================================================================

def _send(h: Harness, msg, dst: list[str] | None = None) -> None:
    send_c2(h.bus, "gcs-01", msg, dst or [])


def test_dec106_waypoint_track_and_sensor_pointing():
    """DEC-106: waypoint MA가 Track 수행 중 SensorCommand(track_entity)를 지향하고 취소 시 끈다."""
    sc = _make_uav_scenario(1, "waypoint", {"uav-001": [("cam0", "camera", 0)]})
    h = Harness(sc)
    spy = _spy_ms(h, "uav-001")
    h.core.step(2)

    t = c2_pb2.TaskCommand(task_id="t-trk", assignees=["uav-001"])
    t.track.target_id = "tgt-001"
    _send(h, t)
    for _ in range(5):
        _detect(h, "tgt-001", 2000.0, 0.0)
        h.core.step(50)

    sts = [st for st, _ in _task_states(h, "uav-001", "t-trk")]
    assert ACC in sts and EXE in sts, sts
    assert any(c.enable and c.pointing.track_entity == "tgt-001" for c in spy["sensor"])

    _send(h, c2_pb2.TaskCommand(task_id="t-trk", assignees=["uav-001"], cancel=True))
    h.core.step(5)
    assert any(st == CAN for st, _ in _task_states(h, "uav-001", "t-trk"))
    assert spy["sensor"][-1].enable is False


def test_dec106_waypoint_jam_lifecycle():
    """DEC-106: waypoint MA가 Jam 영역 선회 진입 시 JammerCommand를 켜고 duration_s 후 끈다."""
    sc = _make_uav_scenario(1, "waypoint", {"uav-001": [("jam0", "jammer", 0)]})
    h = Harness(sc)
    spy = _spy_ms(h, "uav-001")
    h.core.step(2)

    t = c2_pb2.TaskCommand(task_id="t-jam", assignees=["uav-001"])
    lat, lon = _geo(0.0, 500.0)
    t.jam.area.circle.center.lat_deg, t.jam.area.circle.center.lon_deg = lat, lon
    t.jam.area.circle.radius_m = 500.0
    t.jam.duration_s = 8.0
    _send(h, t)
    h.core.step(50 * 20)

    sts = [st for st, _ in _task_states(h, "uav-001", "t-jam")]
    assert [st for st in (ACC, EXE, DONE) if st in sts] == [ACC, EXE, DONE], sts
    assert [(c.payload_id, c.enable) for c in spy["jammer"]] == [("jam0", True), ("jam0", False)]


def test_dec106_waypoint_strike_weapons_free_and_no_strike():
    """DEC-106: Strike가 weapons_free 표적은 지향·발사·완료, no_strike 표적은 REJECTED(발사 0건)."""
    crit = mp_pb2.EngagementCriteria(hostile_sides=[RED], require_approval=False)
    wf = crit.weapons_free.add().circle
    wf.center.lat_deg, wf.center.lon_deg = _geo(1500.0, 0.0)
    wf.radius_m = 5000.0
    ns = crit.no_strike.add().circle
    ns.center.lat_deg, ns.center.lon_deg = _geo(1500.0, 1000.0)
    ns.radius_m = 500.0

    sc = _make_uav_scenario(
        1, "waypoint",
        {"uav-001": [("cam0", "camera", 0), ("sta1", "agm_short", 2)]},
        criteria=crit,
    )
    h = Harness(sc)
    spy = _spy_ms(h, "uav-001")
    h.core.step(2)

    # 1) weapons_free 표적 타격
    t1 = c2_pb2.TaskCommand(task_id="t-stk-ok", assignees=["uav-001"])
    t1.strike.target_id, t1.strike.weapon_type = "tgt-001", "agm_short"
    _send(h, t1)
    for _ in range(4):
        _detect(h, "tgt-001", 1500.0, 0.0)
        h.core.step(25)
    assert len(spy["strike"]) == 1 and spy["strike"][0].target_id == "tgt-001"
    assert any(c.enable and c.pointing.track_entity == "tgt-001" for c in spy["sensor"])

    _put_onboard(
        h,
        ms_pb2.StrikeActivity(payload_id="sta1", weapon_entity="wpn-uav-001-01", state=ms_pb2.STRIKE_STATE_IMPACT),
        "uav-001",
    )
    h.core.step(3)
    sts1 = [st for st, _ in _task_states(h, "uav-001", "t-stk-ok")]
    assert DONE in sts1, sts1
    assert spy["sensor"][-1].enable is False

    # 2) no_strike 표적 거부
    t2 = c2_pb2.TaskCommand(task_id="t-stk-no", assignees=["uav-001"])
    t2.strike.target_id, t2.strike.weapon_type = "tgt-002", "agm_short"
    _send(h, t2)
    for _ in range(4):
        _detect(h, "tgt-002", 1500.0, 1000.0)
        h.core.step(25)
    sts2 = _task_states(h, "uav-001", "t-stk-no")
    assert any(st == REJ and "no strike" in reason for st, reason in sts2), sts2
    assert len(spy["strike"]) == 1  # 추가 발사 없음


def test_dec106_formation_leader_ms_tasks_and_sensor():
    """DEC-106: formation 리더가 Track·Jam·Strike와 센서 지향을 수행하는 동안 추종기가 편대를 따른다."""
    crit = mp_pb2.EngagementCriteria(hostile_sides=[RED], require_approval=False)
    sc = _make_uav_scenario(
        3, "formation",
        {
            "uav-001": [("cam0", "camera", 0), ("jam0", "jammer", 0), ("sta1", "agm_short", 2)],
            "uav-002": [("cam0", "camera", 0)],
            "uav-003": [("cam0", "camera", 0)],
        },
        params={"group": "alpha"},
        criteria=crit,
    )
    fm = sc.mission_plan.formations.add(
        group_id="alpha", leader="uav-001", shape=c2_pb2.FORMATION_SHAPE_WEDGE, spacing_m=150.0,
    )
    fm.members.extend(["uav-001", "uav-002", "uav-003"])
    sc.mission_plan.plan_id = "plan-fmn-ms"

    h = Harness(sc)
    spy = _spy_ms(h, "uav-001")
    h.core.step(5)

    # Track
    t_trk = c2_pb2.TaskCommand(task_id="f-trk", assignees=["uav-001"])
    t_trk.track.target_id = "tgt-001"
    _send(h, t_trk)
    for _ in range(3):
        _detect(h, "tgt-001", 1200.0, 0.0)
        h.core.step(50)
    assert EXE in [st for st, _ in _task_states(h, "uav-001", "f-trk")]
    assert any(c.enable and c.pointing.track_entity == "tgt-001" for c in spy["sensor"])

    # Jam
    t_jam = c2_pb2.TaskCommand(task_id="f-jam", assignees=["uav-001"])
    b = h.core.bodies["uav-001"]
    lat, lon = offset_geo(b.lat, b.lon, 0.0, 400.0)
    t_jam.jam.area.circle.center.lat_deg, t_jam.jam.area.circle.center.lon_deg = float(lat), float(lon)
    t_jam.jam.area.circle.radius_m = 400.0
    t_jam.jam.duration_s = 5.0
    _send(h, t_jam)
    h.core.step(50 * 15)
    assert DONE in [st for st, _ in _task_states(h, "uav-001", "f-jam")]
    assert any(c.enable for c in spy["jammer"]) and spy["jammer"][-1].enable is False

    # Strike
    t_stk = c2_pb2.TaskCommand(task_id="f-stk", assignees=["uav-001"])
    t_stk.strike.target_id, t_stk.strike.weapon_type = "tgt-002", "agm_short"
    _send(h, t_stk)
    b = h.core.bodies["uav-001"]
    tlat, tlon = offset_geo(b.lat, b.lon, 1000.0, 0.0)
    for _ in range(3):
        d = ms_pb2.Detection(payload_id="cam0", target_id="tgt-002",
                             kind=entity_pb2.ENTITY_KIND_GROUND_TARGET, side=RED)
        d.position.lat_deg, d.position.lon_deg = float(tlat), float(tlon)
        _put_onboard(h, d, "uav-001")
        h.core.step(25)
    assert len(spy["strike"]) == 1 and spy["strike"][0].target_id == "tgt-002"


def test_dec107_inmemory_owner_exempt_vs_other_jammed():
    """DEC-107(InMemoryBus): 소유 기체는 자기 재밍 구역 안에서 Heartbeat 수신 유지, 타 기체는 상실 선회."""
    jam_owner: dict[str, bool] = {"uav-001": False}

    def _drop_dec107(iface: str, src: str, dst: str) -> bool:
        if jam_owner["uav-001"] and dst in ("uav-001", "uav-002"):
            return dst != "uav-001"  # DEC-107: 소유 기체(uav-001) 면제, 타 기체(uav-002) 손실
        return False

    sc = _make_uav_scenario(
        2, "waypoint",
        {"uav-001": [("jam0", "jammer", 0)], "uav-002": [("cam0", "camera", 0)]},
        params={"lost_link_timeout_s": 3.0, "lost_link_policy": "hold_until_command"},
    )
    h = Harness(sc, drop=_drop_dec107)
    spy = _spy_ms(h, "uav-001")
    h.bus.subscribe(
        keys.onboard("uav-001", "JammerCommand"),
        lambda s: jam_owner.__setitem__("uav-001", ms_pb2.JammerCommand.FromString(s.payload).enable),
    )

    t_jam = c2_pb2.TaskCommand(task_id="j1", assignees=["uav-001"])
    lat, lon = _geo(0.0, 400.0)
    t_jam.jam.area.circle.center.lat_deg, t_jam.jam.area.circle.center.lon_deg = lat, lon
    t_jam.jam.area.circle.radius_m = 400.0
    t_jam.jam.duration_s = 0.0
    _send(h, t_jam)

    for seq in range(1, 16):
        _send(h, c2_pb2.GcsHeartbeat(sequence=seq), dst=["uav-001", "uav-002"])
        h.core.step(50)

    assert jam_owner["uav-001"] is True
    assert any(c.enable for c in spy["jammer"]) and spy["jammer"][-1].enable is True

    md1 = [r[2] for r in h.rt.vehicles["uav-001"].ports.md.records if r[1] == "link_state"]
    md2 = [r[2] for r in h.rt.vehicles["uav-002"].ports.md.records if r[1] == "link_state"]
    assert "lost" not in md1, f"재머 소유 기체는 자기 재밍으로 링크 상실되면 안 된다: {md1}"
    assert "lost" in md2, f"동일 재밍 구역 내 타 기체는 링크 상실되어야 한다: {md2}"


# ============================================================================
# Part B: 실스택 (swarm_core + swarm_datalink + swarm_agent) 통합 시험
# ============================================================================

def _find_build_dir() -> Path | None:
    roots = [ROOT]
    try:
        r = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=ROOT, capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            common = Path(r.stdout.strip())
            if not common.is_absolute():
                common = (ROOT / common).resolve()
            if common.parent not in roots:
                roots.append(common.parent)
    except OSError:
        pass
    ext = ".exe" if os.name == "nt" else ""
    for base in roots:
        for preset in ("msvc-debug", "msvc-release", "mingw-release", "mingw-debug", "linux-debug", "linux-release"):
            bd = base / "build" / preset
            if (bd / "core" / f"swarm_core{ext}").exists() and (bd / "datalink" / f"swarm_datalink{ext}").exists():
                return bd
    return None


def _free_port_block(n: int = 5) -> int:
    # 연속 포트 확보가 불가능할 수 있으므로 개별 자유 포트 대신 임시 소켓으로 여유 대역 탐색
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        base = s.getsockname()[1]
    return base if base < 60000 else 48100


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
    """로컬 TCP Zenoh 루프백이 가능한 환경인지 빠르게 확인한다(네트워크 차단 샌드박스 대응)."""
    base = _free_port_block()
    try:
        b1 = open_bus(BusConfig(backend="zenoh", listen=[f"tcp/127.0.0.1:{base}"], multicast_scouting=False))
        b2 = open_bus(BusConfig(backend="zenoh", listen=[f"tcp/127.0.0.1:{base + 1}"],
                                connect=[f"tcp/127.0.0.1:{base}"], multicast_scouting=False))
    except Exception:
        return False
    got = []
    sub = b1.subscribe("qa/probe", lambda s: got.append(s.payload))
    try:
        deadline = time.monotonic() + 1.5
        while not got and time.monotonic() < deadline:
            b2.put("qa/probe", b"1", "text/plain")
            time.sleep(0.1)
        return bool(got)
    finally:
        sub.close()
        b2.close()
        b1.close()


def _run_real_stack(scenario_dict: dict, frames: int, tmp_path: Path, extra_subs=None) -> dict:
    """실제 swarm_datalink + swarm_agent + swarm_core를 lockstep(--rate 0)으로 기동해 관측 결과를 반환한다."""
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
    pb_path = tmp_path / "scenario.pb"
    pb_path.write_bytes(sc_msg.SerializeToString())

    base = _free_port_block()
    p_obs, p_dl, p_ag, p_core = base, base + 1, base + 2, base + 3

    lock = threading.Lock()
    obs_data: dict = {
        "sensor_cmds": [],
        "jammer_cmds": [],
        "strike_cmds": [],
        "strike_acts": [],
        "jam_zones": [],
        "task_status": [],
        "outcomes": [],
    }

    bus = open_bus(BusConfig(
        backend="zenoh",
        listen=[f"tcp/127.0.0.1:{p_obs}"],
        connect=[],
        multicast_scouting=False,
    ))

    def _on_sensor(s):
        m = ms_pb2.SensorCommand.FromString(s.payload)
        with lock:
            obs_data["sensor_cmds"].append((s.key.split("/")[1], m))

    def _on_jammer(s):
        m = ms_pb2.JammerCommand.FromString(s.payload)
        with lock:
            obs_data["jammer_cmds"].append((s.key.split("/")[1], m))

    def _on_strike(s):
        m = ms_pb2.StrikeCommand.FromString(s.payload)
        with lock:
            obs_data["strike_cmds"].append((s.key.split("/")[1], m))

    def _on_sact(s):
        m = ms_pb2.StrikeActivity.FromString(s.payload)
        with lock:
            obs_data["strike_acts"].append((s.key.split("/")[1], m))

    def _on_jam_zone(s):
        ev = truth_pb2.TruthEvent.FromString(s.payload)
        if ev.WhichOneof("event") == "jam_zone":
            with lock:
                obs_data["jam_zones"].append((ev.header.sim_time_us, ev.jam_zone))

    def _on_task_status(s):
        env = link_pb2.LinkEnvelope.FromString(s.payload)
        st = c2_pb2.TaskStatus.FromString(env.payload)
        with lock:
            obs_data["task_status"].append((env.header.source, st))

    def _on_outcome(s):
        m = link_pb2.LinkOutcome.FromString(s.payload)
        with lock:
            obs_data["outcomes"].append(m)

    subs = [
        bus.subscribe("onboard/*/SensorCommand", _on_sensor),
        bus.subscribe("onboard/*/JammerCommand", _on_jammer),
        bus.subscribe("onboard/*/StrikeCommand", _on_strike),
        bus.subscribe("onboard/*/StrikeActivity", _on_sact),
        bus.subscribe("truth/event/jam_zone", _on_jam_zone),
        bus.subscribe("swarm/gcs-01/rx/c2/TaskStatus", _on_task_status),
        bus.subscribe("link/outcome/**", _on_outcome),
    ]
    if extra_subs:
        for kexpr, fn in extra_subs:
            subs.append(bus.subscribe(kexpr, fn))

    procs: list[subprocess.Popen] = []
    logs = []
    try:
        dl_log = open(tmp_path / "datalink.log", "wb")
        ag_log = open(tmp_path / "agent.log", "wb")
        core_log = open(tmp_path / "core.log", "wb")
        logs = [dl_log, ag_log, core_log]

        dl_cmd = [
            dl_exe, "--participant", "datalink-0", "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_dl}",
            "--connect", f"tcp/127.0.0.1:{p_obs}",
        ]
        procs.append(subprocess.Popen(dl_cmd, cwd=ROOT, stdout=dl_log, stderr=subprocess.STDOUT))

        ag_cmd = [
            sys.executable, "-m", "swarm_agent.cli", "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_ag}",
            "--connect", f"tcp/127.0.0.1:{p_obs}",
            "--connect", f"tcp/127.0.0.1:{p_dl}",
        ]
        procs.append(subprocess.Popen(ag_cmd, cwd=ROOT, stdout=ag_log, stderr=subprocess.STDOUT))

        time.sleep(1.5)

        core_cmd = [
            core_exe, "--scenario", str(pb_path),
            "--autostart", "--mode", "lockstep", "--rate", "0", "--frames", str(frames),
            "--no-multicast",
            "--listen", f"tcp/127.0.0.1:{p_core}",
            "--connect", f"tcp/127.0.0.1:{p_obs}",
            "--connect", f"tcp/127.0.0.1:{p_dl}",
            "--connect", f"tcp/127.0.0.1:{p_ag}",
        ]
        core_proc = subprocess.Popen(core_cmd, cwd=ROOT, stdout=core_log, stderr=subprocess.STDOUT)
        procs.append(core_proc)

        rc = core_proc.wait(timeout=90)
        time.sleep(0.3)
        obs_data["core_rc"] = rc
        obs_data["core_log"] = (tmp_path / "core.log").read_text(encoding="utf-8", errors="replace")
        obs_data["dl_log"] = (tmp_path / "datalink.log").read_text(encoding="utf-8", errors="replace")
        obs_data["ag_log"] = (tmp_path / "agent.log").read_text(encoding="utf-8", errors="replace")
        return obs_data
    finally:
        _stop_procs(procs)
        for lg in logs:
            lg.close()
        for sub in subs:
            sub.close()
        bus.close()


def _base_real_scenario(name: str, entities: list[dict], tasks: list[dict], formations: list[dict] | None = None,
                        criteria: dict | None = None) -> dict:
    doc = {
        "schema_version": "0.1",
        "name": name,
        "map": {
            "origin": {"lat_deg": 37.50, "lon_deg": 128.40, "alt_m": 0.0},
            "extent": {"south_deg": 37.2, "north_deg": 37.8, "west_deg": 128.1, "east_deg": 128.8},
        },
        "run": {"mode": "lockstep", "frame_hz": 50, "seed": 20261210, "rate": 10.0, "duration_s": 600.0},
        "entities": [
            {
                "id": "gcs-01", "kind": "gcs", "side": "blue", "dynamics": "static",
                "initial": {"position": {"lat_deg": 37.50, "lon_deg": 128.40, "alt_m": 100.0}},
                "link_profile": "ideal",
            },
            *entities,
        ],
        "mission_plan": {
            "plan_id": f"plan-{name}",
            "tasks": tasks,
            **({"formations": formations} if formations else {}),
        },
    }
    if criteria is not None:
        doc["engagement_criteria"] = criteria
    return doc


def test_dec106_real_stack_core_datalink_agent(tmp_path: Path):
    """DEC-106 실스택(swarm_core + swarm_datalink + swarm_agent): Track·Jam·Strike·no_strike·Formation 리더·센서 지향."""
    def _uav(eid, n, e, ma, payloads, ma_params=None):
        lat, lon = offset_geo(37.50, 128.40, n, e)
        return {
            "id": eid, "kind": "uav", "side": "blue", "dynamics": "dof2", "airframe": "skywalker_x8",
            "initial": {
                "position": {"lat_deg": float(lat), "lon_deg": float(lon), "alt_m": 1000.0},
                "velocity_ned_mps": {"x": 22.0, "y": 0.0, "z": 0.0},
            },
            "payloads": payloads,
            "autonomy": {"ma_plugin": ma, **({"ma_params": ma_params} if ma_params else {})},
            "link_profile": "ideal",
            "controlling_gcs": "gcs-01",
        }

    def _tgt(eid, n, e):
        lat, lon = offset_geo(37.50, 128.40, n, e)
        return {
            "id": eid, "kind": "ground_target", "side": "red", "dynamics": "static",
            "initial": {"position": {"lat_deg": float(lat), "lon_deg": float(lon), "alt_m": 0.0}},
        }

    # uav-002(재밍기)는 다른 기체와 10 km 이상 떨어뜨려 DEC-106 검증에 재밍 간섭이 없게 배치
    jam_center_lat, jam_center_lon = offset_geo(37.50, 128.40, 0.0, -12000.0 + 300.0)
    wf_lat, wf_lon = offset_geo(37.50, 128.40, 1800.0, 4000.0)
    ns_lat, ns_lon = offset_geo(37.50, 128.40, 1800.0, 8000.0)

    entities = [
        _uav("uav-001", 0.0, 0.0, "waypoint", [{"id": "cam0", "type": "camera", "profile": "eo_wide"}]),
        _uav("uav-002", 0.0, -12000.0, "waypoint", [{"id": "jam0", "type": "jammer", "profile": "ea_generic"}]),
        _uav("uav-003", 0.0, 4000.0, "waypoint", [
            {"id": "cam0", "type": "camera", "profile": "eo_wide"},
            {"id": "sta1", "type": "agm_short", "profile": "agm_generic", "count": 2},
        ]),
        _uav("uav-004", 0.0, 8000.0, "waypoint", [
            {"id": "cam0", "type": "camera", "profile": "eo_wide"},
            {"id": "sta1", "type": "agm_short", "profile": "agm_generic", "count": 2},
        ]),
        _uav("uav-005", 0.0, 12000.0, "formation", [{"id": "cam0", "type": "camera", "profile": "eo_wide"}],
             {"group": "f1"}),
        _uav("uav-006", -150.0, 12150.0, "formation", [{"id": "cam0", "type": "camera", "profile": "eo_wide"}],
             {"group": "f1"}),
        _tgt("tgt-001", 1500.0, 0.0),
        _tgt("tgt-002", 1800.0, 4000.0),
        _tgt("tgt-003", 1800.0, 8000.0),
        _tgt("tgt-004", 1500.0, 12000.0),
    ]
    tasks = [
        {"task_id": "rt-trk", "assignees": ["uav-001"], "track": {"target_id": "tgt-001"}},
        {
            "task_id": "rt-jam", "assignees": ["uav-002"],
            "jam": {
                "area": {"circle": {"center": {"lat_deg": float(jam_center_lat), "lon_deg": float(jam_center_lon)},
                                    "radius_m": 300.0}},
                "duration_s": 5.0,
            },
        },
        {"task_id": "rt-stk-ok", "assignees": ["uav-003"], "strike": {"target_id": "tgt-002", "weapon_type": "agm_short"}},
        {"task_id": "rt-stk-no", "assignees": ["uav-004"], "strike": {"target_id": "tgt-003", "weapon_type": "agm_short"}},
        {"task_id": "rt-fmn-trk", "assignees": ["uav-005"], "track": {"target_id": "tgt-004"}},
    ]
    formations = [{
        "group_id": "f1", "members": ["uav-005", "uav-006"], "leader": "uav-005",
        "shape": "wedge", "spacing_m": 150.0,
    }]
    criteria = {
        "hostile_sides": ["red"],
        "require_approval": False,
        "weapons_free": [{"circle": {"center": {"lat_deg": float(wf_lat), "lon_deg": float(wf_lon)}, "radius_m": 1500.0}}],
        "no_strike": [{"circle": {"center": {"lat_deg": float(ns_lat), "lon_deg": float(ns_lon)}, "radius_m": 800.0}}],
    }

    sc = _base_real_scenario("qa-dec106-real", entities, tasks, formations, criteria)
    res = _run_real_stack(sc, frames=1500, tmp_path=tmp_path)  # 30 s sim time
    assert res["core_rc"] == 0, res["core_log"]
    assert "stopped at frame 1500" in res["core_log"], res["core_log"]

    def _sts(who, tid):
        return [(st.state, st.reason) for src, st in res["task_status"] if src == who and st.task_id == tid]

    # 1. uav-001 Track + SensorCommand
    assert any(st == EXE for st, _ in _sts("uav-001", "rt-trk")), _sts("uav-001", "rt-trk")
    assert any(who == "uav-001" and c.enable and c.pointing.track_entity == "tgt-001" for who, c in res["sensor_cmds"])

    # 2. uav-002 Jam + JammerCommand + JamZoneEvent + COMPLETED
    jam_sts = [st for st, _ in _sts("uav-002", "rt-jam")]
    assert EXE in jam_sts and DONE in jam_sts, jam_sts
    jam_cmds = [c.enable for who, c in res["jammer_cmds"] if who == "uav-002"]
    assert jam_cmds == [True, False], jam_cmds
    assert any(jz.owner == "uav-002" and jz.active for _, jz in res["jam_zones"])

    # 3. uav-003 Strike(weapons_free) + SensorCommand + StrikeCommand + StrikeActivity(IMPACT) + COMPLETED
    assert any(who == "uav-003" and c.enable and c.pointing.track_entity == "tgt-002" for who, c in res["sensor_cmds"])
    assert any(who == "uav-003" and c.target_id == "tgt-002" for who, c in res["strike_cmds"])
    u3_acts = [a.state for who, a in res["strike_acts"] if who == "uav-003"]
    assert ms_pb2.STRIKE_STATE_LAUNCHED in u3_acts and ms_pb2.STRIKE_STATE_IMPACT in u3_acts, u3_acts
    assert any(st == DONE for st, _ in _sts("uav-003", "rt-stk-ok")), _sts("uav-003", "rt-stk-ok")

    # 4. uav-004 Strike(no_strike) -> REJECTED + 0 StrikeCommand
    assert any(st == REJ for st, _ in _sts("uav-004", "rt-stk-no")), _sts("uav-004", "rt-stk-no")
    assert not any(who == "uav-004" for who, _ in res["strike_cmds"])

    # 5. uav-005 Formation leader Track + SensorCommand
    assert any(st == EXE for st, _ in _sts("uav-005", "rt-fmn-trk")), _sts("uav-005", "rt-fmn-trk")
    assert any(who == "uav-005" and c.enable and c.pointing.track_entity == "tgt-004" for who, c in res["sensor_cmds"])


def test_dec107_real_stack_owner_exempt_vs_other_jammed(tmp_path: Path):
    """DEC-107 실스택(swarm_core + swarm_datalink + swarm_agent): 재머 소유 기체 수신 면제 vs 타 기체 JAMMED."""
    c_lat, c_lon = offset_geo(37.50, 128.40, 0.0, 300.0)
    u2_lat, u2_lon = offset_geo(37.50, 128.40, 200.0, 300.0)

    entities = [
        {
            "id": "uav-001", "kind": "uav", "side": "blue", "dynamics": "dof2", "airframe": "skywalker_x8",
            "initial": {
                "position": {"lat_deg": 37.50, "lon_deg": 128.40, "alt_m": 1000.0},
                "velocity_ned_mps": {"x": 22.0, "y": 0.0, "z": 0.0},
            },
            "payloads": [{"id": "jam0", "type": "jammer", "profile": "ea_generic"}],  # radius 2000 m
            "autonomy": {"ma_plugin": "waypoint", "ma_params": {"lost_link_policy": "hold_until_command",
                                                                 "lost_link_timeout_s": 3.0}},
            "link_profile": "ideal",
            "controlling_gcs": "gcs-01",
        },
        {
            "id": "uav-002", "kind": "uav", "side": "blue", "dynamics": "dof2", "airframe": "skywalker_x8",
            "initial": {
                "position": {"lat_deg": float(u2_lat), "lon_deg": float(u2_lon), "alt_m": 1000.0},
                "velocity_ned_mps": {"x": 22.0, "y": 0.0, "z": 0.0},
            },
            "payloads": [{"id": "cam0", "type": "camera", "profile": "eo_wide"}],
            "autonomy": {"ma_plugin": "waypoint", "ma_params": {"lost_link_policy": "hold_until_command",
                                                                 "lost_link_timeout_s": 3.0}},
            "link_profile": "ideal",
            "controlling_gcs": "gcs-01",
        },
    ]
    tasks = [
        {
            "task_id": "j-owner", "assignees": ["uav-001"],
            "jam": {
                "area": {"circle": {"center": {"lat_deg": float(c_lat), "lon_deg": float(c_lon)}, "radius_m": 300.0}},
                "duration_s": 20.0,
            },
        },
        {
            "task_id": "h-other", "assignees": ["uav-002"],
            "hold": {"center": {"lat_deg": float(c_lat), "lon_deg": float(c_lon)}, "radius_m": 300.0},
        },
    ]
    sc = _base_real_scenario("qa-dec107-real", entities, tasks)
    res = _run_real_stack(sc, frames=750, tmp_path=tmp_path)  # 15 s sim time
    assert res["core_rc"] == 0, res["core_log"]
    assert "stopped at frame 750" in res["core_log"], res["core_log"]

    # 1. 재머 활성화 확인 (uav-001 소유, 2000 m 반경)
    active_jzs = [(t_us, jz) for t_us, jz in res["jam_zones"] if jz.owner == "uav-001" and jz.active]
    assert active_jzs, "uav-001 JamZoneEvent(active=True)가 발행되어야 한다"
    jam_on_us = min(t_us for t_us, _ in active_jzs)

    # 2. 재밍 활성 구간 동안 link/outcome 판정 비교
    after_jam = [o for o in res["outcomes"] if o.tx_time_us > jam_on_us + 200_000 and o.src == "gcs-01"]
    u1_delivered = [o for o in after_jam if o.dst == "uav-001" and o.outcome == link_pb2.LINK_OUTCOME_KIND_DELIVERED]
    u1_jammed = [o for o in after_jam if o.dst == "uav-001" and o.reason == link_pb2.DROP_REASON_JAMMED]
    u2_jammed = [o for o in after_jam if o.dst == "uav-002" and o.reason == link_pb2.DROP_REASON_JAMMED]

    assert len(u1_delivered) >= 5, f"DEC-107 위반: 소유 기체 uav-001의 GCS 수신이 면제되어야 한다 (delivered={len(u1_delivered)})"
    assert len(u1_jammed) == 0, f"DEC-107 위반: 소유 기체 uav-001이 자기 재밍으로 JAMMED됨 ({len(u1_jammed)}건)"
    assert len(u2_jammed) >= 5, f"DEC-028/107 위반: 동일 구역 내 타 기체 uav-002는 JAMMED되어야 한다 (jammed={len(u2_jammed)})"

    # 3. 소유 기체는 자기 재밍으로 링크 상실 선회에 빠지지 않으므로 재머가 중간에 꺼지지 않는다
    u1_jam_cmds = [c.enable for who, c in res["jammer_cmds"] if who == "uav-001"]
    assert u1_jam_cmds == [True], f"소유 기체가 자기 재밍으로 재머를 껐다: {u1_jam_cmds}"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))

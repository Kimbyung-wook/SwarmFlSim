"""TC-QA-227, TC-QA-228: Phase 2 모기 발사 독립 FPV 에이전트 실스택 E2E 및 lockstep 결정성 시험 (DEC-138).

실제 프로세스(swarm_core + swarm_datalink + swarm_agent, lockstep --rate 0)로 다음을 검증한다:
- TC-QA-227:
  1) 시나리오 A: 모기 발사 독립 FPV(`fpv_terminal`)가 발사 전 TruthFrame에 미노출 → GCS Strike 명령으로 발사
     (`SpawnEvent`/`LaunchEvent`) → 재밍 구역 진입(`DROP_REASON_JAMMED`)에도 자율 종말 돌입 지속 →
     `ImpactEvent`·`KillEvent(tgt-001)`·`StrikeActivity(IMPACT)` 달성
  2) 시나리오 B: 비행 중 GCS C2 `TaskCommand(strike)`로 표적 재지정(`tgt-001` → `tgt-002` 명중, `tgt-001` 생존)
     및 C2 `TaskCommand(cancel=True)` 전송 시 돌입 중단·배회 전환(`TaskStatus(CANCELLED)`, `tgt-001` 생존)
- TC-QA-228:
  동일 시드 lockstep 2회 반복 실행에서 발사·탄착·파괴 프레임, 최종 `StoreLoadout`, 최종 엔티티 생존 상태 완전 일치
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from swarm.v1 import c2_pb2, common_pb2, link_pb2, ms_pb2, options_pb2, sim_pb2, truth_pb2
from swarm_api.bus import BusConfig, open_bus, protobuf_encoding
from swarm_api.geo import offset_geo
from swarm_scenario import from_dict, to_proto

ROOT = Path(__file__).resolve().parents[1]
S = common_pb2


def _find_build_dir() -> Path | None:
    ext = ".exe" if os.name == "nt" else ""
    for name in ("msvc-release", "msvc-debug", "mingw-release", "mingw-debug", "linux-release", "linux-debug"):
        cand = ROOT / "build" / name
        if (cand / "core" / f"swarm_core{ext}").is_file() and (cand / "datalink" / f"swarm_datalink{ext}").is_file():
            return cand
    return None


def _free_port_block() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        base = s.getsockname()[1]
    return base if base < 60000 else 48200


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
    base = _free_port_block()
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
    got = []
    sub = b1.subscribe("qa/fpv_probe", lambda s: got.append(s.payload))
    try:
        deadline = time.monotonic() + 1.5
        while not got and time.monotonic() < deadline:
            b2.put("qa/fpv_probe", b"1", "text/plain")
            time.sleep(0.1)
        return bool(got)
    finally:
        sub.close()
        b2.close()
        b1.close()


def _send_gcs_task(bus, task: c2_pb2.TaskCommand, seq: int, gcs_id: str = "gcs-01") -> None:
    task.header.source = gcs_id
    out_env = link_pb2.LinkEnvelope(
        dst=list(task.assignees),
        iface=options_pb2.L1_INTERFACE_C2,
        msg_type=task.DESCRIPTOR.full_name,
        payload=task.SerializeToString(),
        publisher="qa-gcs",
    )
    out_env.header.source = gcs_id
    out_env.header.seq = seq
    bus.put(
        f"swarm/{gcs_id}/tx/c2/TaskCommand",
        out_env.SerializeToString(),
        protobuf_encoding(out_env.DESCRIPTOR.full_name),
    )


def _run_fpv_stack(
    scenario_dict: dict,
    frames: int,
    tmp_path: Path,
    *,
    extra_proto_tasks: list[c2_pb2.TaskCommand] | None = None,
    scheduled_c2: list[tuple[int, c2_pb2.TaskCommand]] | None = None,
    on_launch_c2: list[tuple[int, c2_pb2.TaskCommand]] | None = None,
) -> dict:
    """실제 swarm_datalink + swarm_agent + swarm_core를 lockstep(--rate 0)으로 실행하고 관측 결과를 모은다.

    - scheduled_c2: [(trigger_frame, TaskCommand), ...] 해당 TruthFrame 도달 시 GCS가 1회 송신
    - on_launch_c2: [(delay_frames_after_first_launch, TaskCommand), ...] 첫 LaunchEvent 뒤 delay_frames 경과 시 송신
    """
    bd = _find_build_dir()
    if bd is None:
        pytest.skip("swarm_core / swarm_datalink 빌드가 없다")
    if not _zenoh_loopback_ok():
        pytest.skip("로컬 TCP Zenoh 루프백이 차단된 환경")

    ext = ".exe" if os.name == "nt" else ""
    core_exe = str(bd / "core" / f"swarm_core{ext}")
    dl_exe = str(bd / "datalink" / f"swarm_datalink{ext}")

    sc_msg = to_proto(from_dict(scenario_dict))
    if extra_proto_tasks:
        for t in extra_proto_tasks:
            sc_msg.mission_plan.tasks.add().CopyFrom(t)
    sc_msg.run.mode = sim_pb2.RUN_MODE_LOCKSTEP
    sc_msg.run.rate = 0.0
    del sc_msg.run.participants[:]
    sc_msg.run.participants.extend(["datalink-0", "agent-0"])
    tmp_path.mkdir(parents=True, exist_ok=True)
    pb_path = tmp_path / "scenario.pb"
    pb_path.write_bytes(sc_msg.SerializeToString())

    base = _free_port_block()
    p_obs, p_dl, p_ag, p_core = base, base + 1, base + 2, base + 3

    lock = threading.Lock()
    obs: dict = {
        "launches": [],             # (frame, shooter, weapon_entity, target_id)
        "spawns": [],               # (frame, entity_id, kind)
        "impacts": [],              # (frame, weapon_entity, tuple(killed))
        "kills": [],                # (frame, entity_id, cause)
        "strike_acts": [],          # (entity, StrikeActivity)
        "gcs_strike_acts": [],      # (source, StrikeActivity)
        "loadouts": {},             # source -> list[dict[store_id, count]]
        "task_status": [],          # (source, TaskStatus)
        "jammed_outcomes": [],      # (src, dst, msg_type)
        "pre_launch_fpv_alive": [], # 발사 전 TruthFrame에서 alive=True로 보인 wpn-* ID
        "weapon_frames": {},        # weapon_entity -> count of alive truth frames seen
        "last_frame": {},           # entity_id -> (alive, lat, lon, alt)
        "last_frame_num": -1,
    }
    tx_seq = [0]
    sent_sched: set[int] = set()
    sent_after_launch: set[int] = set()
    first_launch_frame: list[int | None] = [None]

    bus = open_bus(BusConfig(
        backend="zenoh",
        listen=[f"tcp/127.0.0.1:{p_obs}"],
        connect=[],
        multicast_scouting=False,
    ))

    def _on_truth(s):
        tf = truth_pb2.TruthFrame.FromString(s.payload)
        fnum = tf.header.frame
        to_send: list[c2_pb2.TaskCommand] = []
        with lock:
            if fnum >= obs["last_frame_num"]:
                obs["last_frame_num"] = fnum
                snap = {}
                for e in tf.entities:
                    p = e.kinematics.position
                    snap[e.id] = (e.alive, round(p.lat_deg, 9), round(p.lon_deg, 9), round(p.alt_m, 6))
                obs["last_frame"] = snap
            launched = first_launch_frame[0] is not None
            for e in tf.entities:
                if e.id.startswith("wpn-") and e.alive:
                    obs["weapon_frames"][e.id] = obs["weapon_frames"].get(e.id, 0) + 1
                    if not launched:
                        obs["pre_launch_fpv_alive"].append((fnum, e.id))
            if scheduled_c2:
                for idx, (trig, cmd) in enumerate(scheduled_c2):
                    if idx not in sent_sched and fnum >= trig:
                        sent_sched.add(idx)
                        to_send.append(cmd)
            if on_launch_c2 and first_launch_frame[0] is not None:
                for idx, (delay, cmd) in enumerate(on_launch_c2):
                    if idx not in sent_after_launch and fnum >= first_launch_frame[0] + delay:
                        sent_after_launch.add(idx)
                        to_send.append(cmd)
        for cmd in to_send:
            with lock:
                tx_seq[0] += 1
                seq = tx_seq[0]
            _send_gcs_task(bus, cmd, seq)

    def _on_event(s):
        ev = truth_pb2.TruthEvent.FromString(s.payload)
        which = ev.WhichOneof("event")
        fnum = ev.header.frame
        with lock:
            if which == "launch":
                v = ev.launch
                obs["launches"].append((fnum, v.shooter, v.weapon_entity, v.target_id))
                if first_launch_frame[0] is None:
                    first_launch_frame[0] = fnum
            elif which == "spawn":
                ent = ev.spawn.entity
                obs["spawns"].append((fnum, ent.id, ent.kind))
            elif which == "impact":
                v = ev.impact
                obs["impacts"].append((fnum, v.weapon_entity, tuple(v.killed)))
            elif which == "kill":
                v = ev.kill
                obs["kills"].append((fnum, v.entity_id, v.cause))

    def _on_strike_act(s):
        m = ms_pb2.StrikeActivity.FromString(s.payload)
        with lock:
            obs["strike_acts"].append((s.key.split("/")[1], m))

    def _on_gcs_strike_act(s):
        env = link_pb2.LinkEnvelope.FromString(s.payload)
        m = ms_pb2.StrikeActivity.FromString(env.payload)
        with lock:
            obs["gcs_strike_acts"].append((env.header.source, m))

    def _on_loadout(s):
        env = link_pb2.LinkEnvelope.FromString(s.payload)
        lo = ms_pb2.StoreLoadout.FromString(env.payload)
        counts = {st.id: st.count for st in lo.stores if st.type in ("aam_short", "agm_short", "fpv")}
        with lock:
            obs["loadouts"].setdefault(env.header.source, []).append(counts)

    def _on_task_status(s):
        env = link_pb2.LinkEnvelope.FromString(s.payload)
        st = c2_pb2.TaskStatus.FromString(env.payload)
        with lock:
            obs["task_status"].append((env.header.source, st))

    def _on_link_outcome(s):
        lo = link_pb2.LinkOutcome.FromString(s.payload)
        if lo.outcome == link_pb2.LINK_OUTCOME_KIND_DROPPED and lo.reason == link_pb2.DROP_REASON_JAMMED:
            with lock:
                obs["jammed_outcomes"].append((lo.src, lo.dst, lo.msg_type))

    subs = [
        bus.subscribe("truth/state", _on_truth),
        bus.subscribe("truth/event/**", _on_event),
        bus.subscribe("onboard/*/StrikeActivity", _on_strike_act),
        bus.subscribe("swarm/gcs-01/rx/ms/StrikeActivity", _on_gcs_strike_act),
        bus.subscribe("swarm/gcs-01/rx/ms/StoreLoadout", _on_loadout),
        bus.subscribe("swarm/gcs-01/rx/c2/TaskStatus", _on_task_status),
        bus.subscribe("link/outcome/**", _on_link_outcome),
    ]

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

        rc = core_proc.wait(timeout=180)
        time.sleep(0.3)
        obs["core_rc"] = rc
        obs["core_log"] = (tmp_path / "core.log").read_text(encoding="utf-8", errors="replace")
        obs["dl_log"] = (tmp_path / "datalink.log").read_text(encoding="utf-8", errors="replace")
        obs["ag_log"] = (tmp_path / "agent.log").read_text(encoding="utf-8", errors="replace")
        return obs
    finally:
        _stop_procs(procs)
        for lg in logs:
            lg.close()
        for sub in subs:
            sub.close()
        bus.close()


def _base_scenario(
    name: str,
    *,
    seed: int = 20261208,
    deployed_link_profile: str = "fpv_default",
    with_jammer: bool = True,
    targets: list[tuple[str, float, float]] | None = None,
) -> dict:
    """모기 UAV(uav-001, 독립 FPV 2발) + 지상 표적 + 선택적 재머 사이트 시나리오 생성."""
    origin_lat, origin_lon = 37.50, 128.40
    gcs_lat, gcs_lon = offset_geo(origin_lat, origin_lon, -1000.0, 0.0)
    entities: list[dict] = [
        {
            "id": "gcs-01",
            "kind": "gcs",
            "side": "blue",
            "dynamics": "static",
            "initial": {"position": {"lat_deg": float(gcs_lat), "lon_deg": float(gcs_lon), "alt_m": 100.0}},
            "link_profile": "ideal",
        },
        {
            "id": "uav-001",
            "kind": "uav",
            "side": "blue",
            "dynamics": "dof2",
            "airframe": "skywalker_x8",
            "initial": {
                "position": {"lat_deg": origin_lat, "lon_deg": origin_lon, "alt_m": 200.0},
                "velocity_ned_mps": {"x": 25.0, "y": 0.0, "z": 0.0},
            },
            "payloads": [
                {"id": "cam0", "type": "camera", "profile": "eo_wide"},
                {
                    "id": "sta1",
                    "type": "fpv",
                    "profile": "fpv_generic",
                    "count": 2,
                    "deployed_autonomy": {
                        "ma_plugin": "fpv_terminal",
                        "ma_params": {
                            "cruise_speed_mps": 28.0,
                            "loiter_radius_m": 200.0,
                            "lost_link_timeout_s": 2.0,
                            "lost_link_policy": "continue",
                        },
                        "fa_params": {
                            "max_climb_mps": 12.0,
                            "max_bank_deg": 45.0,
                        },
                    },
                    "deployed_link_profile": deployed_link_profile,
                    "deployed_dynamics": "dof3",
                    "deployed_airframe": "skywalker_x8",
                    "deployed_payloads": [
                        {"id": "cam0", "type": "camera", "profile": "eo_wide"},
                    ],
                },
            ],
            "autonomy": {"ma_plugin": "waypoint", "ma_params": {"strike_range_m": 4000.0}},
            "link_profile": "ideal",
            "controlling_gcs": "gcs-01",
        },
    ]
    for tid, n_m, e_m in (targets or [("tgt-001", 2200.0, 0.0)]):
        t_lat, t_lon = offset_geo(origin_lat, origin_lon, n_m, e_m)
        entities.append({
            "id": tid,
            "kind": "ground_target",
            "side": "red",
            "dynamics": "static",
            "initial": {"position": {"lat_deg": float(t_lat), "lon_deg": float(t_lon), "alt_m": 0.0}},
        })
    if with_jammer:
        j_lat, j_lon = offset_geo(origin_lat, origin_lon, 2000.0, 0.0)
        entities.append({
            "id": "jam-site-01",
            "kind": "jammer_site",
            "side": "red",
            "dynamics": "static",
            "initial": {"position": {"lat_deg": float(j_lat), "lon_deg": float(j_lon), "alt_m": 100.0}},
            "payloads": [{"id": "jam0", "type": "jammer", "profile": "site_generic", "overrides": {"radius_m": 1200.0}}],
        })

    return {
        "schema_version": "0.1",
        "name": name,
        "map": {
            "origin": {"lat_deg": origin_lat, "lon_deg": origin_lon, "alt_m": 0.0},
            "extent": {"south_deg": 37.2, "north_deg": 37.8, "west_deg": 128.1, "east_deg": 128.8},
        },
        "run": {"mode": "lockstep", "frame_hz": 50, "seed": seed, "rate": 10.0, "duration_s": 240.0},
        "entities": entities,
    }


def _strike_task(task_id: str, assignee: str, target_id: str, n_m: float, e_m: float,
                 weapon_type: str = "fpv") -> c2_pb2.TaskCommand:
    lat, lon = offset_geo(37.50, 128.40, n_m, e_m)
    cmd = c2_pb2.TaskCommand(task_id=task_id, assignees=[assignee])
    cmd.strike.target_id = target_id
    cmd.strike.weapon_type = weapon_type
    cmd.strike.aim_point.lat_deg = float(lat)
    cmd.strike.aim_point.lon_deg = float(lon)
    cmd.strike.aim_point.alt_m = 0.0
    return cmd


def test_tc_qa_227_phase2_deployed_fpv_jamming_and_retarget(tmp_path: Path):
    """TC-QA-227: 모기 발사 독립 FPV 재밍 자율 돌입(시나리오 A) + 비행 중 C2 표적 재지정 및 취소(시나리오 B)."""
    # ---- 시나리오 A: 발사 전 미노출 -> GCS Strike 발사 -> 재밍 구역 진입에도 자율 돌입 명중·파괴 ----
    sc_a = _base_scenario(
        "qa-phase2-fpv-jam",
        deployed_link_profile="fpv_default",
        with_jammer=True,
        targets=[("tgt-001", 2200.0, 0.0)],
    )
    launch_cmd = _strike_task("task-strike-a", "uav-001", "tgt-001", 2200.0, 0.0)
    obs_a = _run_fpv_stack(
        sc_a,
        frames=50 * 140,
        tmp_path=tmp_path / "scenario_a",
        scheduled_c2=[(10, launch_cmd)],
    )
    assert obs_a["core_rc"] == 0, f"core failed:\n{obs_a['core_log']}"
    # 발사 전 wpn-uav-001-01은 TruthFrame에 alive=True로 나타나지 않아야 함
    assert obs_a["pre_launch_fpv_alive"] == [], f"stowed FPV visible before launch: {obs_a['pre_launch_fpv_alive'][:5]}"
    assert any(shooter == "uav-001" and wpn == "wpn-uav-001-01" for _, shooter, wpn, _ in obs_a["launches"]), (
        f"no LaunchEvent for wpn-uav-001-01: {obs_a['launches']}"
    )
    assert any(eid == "wpn-uav-001-01" for _, eid, _ in obs_a["spawns"]), (
        f"no SpawnEvent for wpn-uav-001-01: {obs_a['spawns']}"
    )
    assert obs_a["weapon_frames"].get("wpn-uav-001-01", 0) > 10
    # 재밍 구역 진입 시 Datalink DROP_REASON_JAMMED 발생 확인
    assert any(
        src == "wpn-uav-001-01" or dst == "wpn-uav-001-01"
        for src, dst, _ in obs_a["jammed_outcomes"]
    ), f"expected DROP_REASON_JAMMED for wpn-uav-001-01, got {obs_a['jammed_outcomes'][:10]}"
    # 재밍에도 자율 종말 돌입 지속 -> ImpactEvent, KillEvent(tgt-001), StrikeActivity(IMPACT)
    assert any(wpn == "wpn-uav-001-01" for _, wpn, _ in obs_a["impacts"]), (
        f"no ImpactEvent for wpn-uav-001-01: {obs_a['impacts']}"
    )
    assert any(eid == "tgt-001" for _, eid, _ in obs_a["kills"]), f"tgt-001 not killed: {obs_a['kills']}"
    assert any(
        act.weapon_entity == "wpn-uav-001-01" and act.state == ms_pb2.STRIKE_STATE_IMPACT
        for _, act in obs_a["strike_acts"]
    ), "no StrikeActivity(IMPACT) for wpn-uav-001-01"

    # ---- 시나리오 B-1: 비행 중 C2 표적 재지정 (tgt-001 -> tgt-002 명중, tgt-001 생존) ----
    sc_b1 = _base_scenario(
        "qa-phase2-fpv-retarget",
        deployed_link_profile="ideal",
        with_jammer=False,
        targets=[("tgt-001", 2600.0, -500.0), ("tgt-002", 2600.0, 500.0)],
    )
    init_cmd = _strike_task("task-strike-b1", "uav-001", "tgt-001", 2600.0, -500.0)
    retarget_cmd = _strike_task("task-retarget-b1", "wpn-uav-001-01", "tgt-002", 2600.0, 500.0, weapon_type="")
    obs_b1 = _run_fpv_stack(
        sc_b1,
        frames=50 * 160,
        tmp_path=tmp_path / "scenario_b1",
        extra_proto_tasks=[init_cmd],
        on_launch_c2=[(100, retarget_cmd)],
    )
    assert obs_b1["core_rc"] == 0, f"core failed:\n{obs_b1['core_log']}"
    assert any(eid == "tgt-002" for _, eid, _ in obs_b1["kills"]), f"retargeted tgt-002 not killed: {obs_b1['kills']}"
    assert obs_b1["last_frame"]["tgt-001"][0] is True, "original tgt-001 should survive after retarget"

    # ---- 시나리오 B-2: 비행 중 C2 취소(cancel) -> 돌입 중단·배회 전환 (tgt-001 생존) ----
    sc_b2 = _base_scenario(
        "qa-phase2-fpv-cancel",
        deployed_link_profile="ideal",
        with_jammer=False,
        targets=[("tgt-001", 2600.0, 0.0)],
    )
    init_cmd_b2 = _strike_task("task-strike-b2", "uav-001", "tgt-001", 2600.0, 0.0)
    cancel_cmd = c2_pb2.TaskCommand(task_id="", assignees=["wpn-uav-001-01"], cancel=True)
    obs_b2 = _run_fpv_stack(
        sc_b2,
        frames=50 * 140,
        tmp_path=tmp_path / "scenario_b2",
        extra_proto_tasks=[init_cmd_b2],
        on_launch_c2=[(100, cancel_cmd)],
    )
    assert obs_b2["core_rc"] == 0, f"core failed:\n{obs_b2['core_log']}"
    assert any(
        src == "wpn-uav-001-01" and st.state == S.COMMAND_STATE_CANCELLED
        for src, st in obs_b2["task_status"]
    ), f"expected TaskStatus(CANCELLED) from wpn-uav-001-01: {obs_b2['task_status']}"
    assert obs_b2["last_frame"]["tgt-001"][0] is True, "tgt-001 should survive after FPV cancel"
    assert not any(wpn == "wpn-uav-001-01" for _, wpn, _ in obs_b2["impacts"]), (
        f"cancelled FPV should not impact: {obs_b2['impacts']}"
    )


def test_tc_qa_228_phase2_deployed_fpv_lockstep_determinism(tmp_path: Path):
    """TC-QA-228: 동일 시드 lockstep 2회 실행에서 발사·탄착·파괴 프레임, StoreLoadout, 최종 상태 완전 일치."""
    sc = _base_scenario(
        "qa-phase2-fpv-det",
        seed=20261208,
        deployed_link_profile="fpv_default",
        with_jammer=True,
        targets=[("tgt-001", 2200.0, 0.0)],
    )
    launch_cmd = _strike_task("task-strike-det", "uav-001", "tgt-001", 2200.0, 0.0)
    run1 = _run_fpv_stack(sc, frames=50 * 140, tmp_path=tmp_path / "det1", extra_proto_tasks=[launch_cmd])
    run2 = _run_fpv_stack(sc, frames=50 * 140, tmp_path=tmp_path / "det2", extra_proto_tasks=[launch_cmd])

    assert run1["core_rc"] == 0 and run2["core_rc"] == 0
    assert run1["launches"] and run1["launches"] == run2["launches"]
    assert run1["impacts"] and run1["impacts"] == run2["impacts"]
    assert run1["kills"] and run1["kills"] == run2["kills"]
    assert run1["loadouts"].get("uav-001") == run2["loadouts"].get("uav-001")
    assert run1["last_frame"] == run2["last_frame"]

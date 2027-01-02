"""TC-QA-225, TC-QA-226: Phase 1 무장 교전 실스택 E2E 및 lockstep 결정성 시험.

실제 프로세스(swarm_core + swarm_datalink + swarm_agent, lockstep --rate 0)로 다음을 검증한다:
- TC-QA-225:
  1) weapon_engage_demo.json: AAM→이동 공중표적(고도 매칭·격추), AGM→이동 지상표적(명중·파괴),
     FPV→이동 지상표적(명중·파괴), 발사→비행 궤적→탄착/파괴→StoreLoadout 잔량 감소→StrikeActivity 상태/TTI
  2) 조준점(aim_point) 타격 + require_approval=True 승인/거부 왕복
- TC-QA-226:
  동일 시드 lockstep 2회 반복 실행에서 발사·탄착·파괴 프레임 및 최종 엔티티 상태 완전 일치
"""
from __future__ import annotations

import json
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
DEMO_PATH = ROOT / "simulator" / "scenario" / "examples" / "weapon_engage_demo.json"

S = common_pb2
REJ, DONE = S.COMMAND_STATE_REJECTED, S.COMMAND_STATE_COMPLETED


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
    sub = b1.subscribe("qa/weapon_probe", lambda s: got.append(s.payload))
    try:
        deadline = time.monotonic() + 1.5
        while not got and time.monotonic() < deadline:
            b2.put("qa/weapon_probe", b"1", "text/plain")
            time.sleep(0.1)
        return bool(got)
    finally:
        sub.close()
        b2.close()
        b1.close()


def _run_weapon_stack(
    scenario_dict: dict,
    frames: int,
    tmp_path: Path,
    *,
    approve_fn=None,
    extra_proto_tasks: list[c2_pb2.TaskCommand] | None = None,
) -> dict:
    """실제 swarm_datalink + swarm_agent + swarm_core를 lockstep(--rate 0)으로 실행하고 무장 교전 관측 결과를 모은다."""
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
        "strike_cmds": [],       # (entity, StrikeCommand)
        "strike_acts": [],       # (entity, StrikeActivity)
        "gcs_strike_acts": [],   # (source, StrikeActivity)
        "loadouts": {},          # source -> list[(store_id, count)]
        "task_status": [],       # (source, TaskStatus)
        "approval_reqs": [],     # (source, ApprovalRequest)
        "launches": [],          # (frame, shooter, weapon_entity, target_id)
        "spawns": [],            # (frame, entity_id, kind)
        "impacts": [],           # (frame, weapon_entity, tuple(killed))
        "kills": [],             # (frame, entity_id, cause)
        "weapon_frames": {},     # weapon_entity -> count of truth frames seen
        "max_alt": {},           # entity_id -> max alt_m seen
        "last_frame": {},        # entity_id -> (alive, lat, lon, alt)
        "last_frame_num": -1,
    }
    tx_seq = [0]

    bus = open_bus(BusConfig(
        backend="zenoh",
        listen=[f"tcp/127.0.0.1:{p_obs}"],
        connect=[],
        multicast_scouting=False,
    ))

    def _on_truth(s):
        tf = truth_pb2.TruthFrame.FromString(s.payload)
        fnum = tf.header.frame
        with lock:
            if fnum >= obs["last_frame_num"]:
                obs["last_frame_num"] = fnum
                snap = {}
                for e in tf.entities:
                    p = e.kinematics.position
                    snap[e.id] = (e.alive, round(p.lat_deg, 9), round(p.lon_deg, 9), round(p.alt_m, 6))
                obs["last_frame"] = snap
            for e in tf.entities:
                alt = e.kinematics.position.alt_m
                prev = obs["max_alt"].get(e.id)
                if prev is None or alt > prev:
                    obs["max_alt"][e.id] = alt
                if e.id.startswith("wpn-"):
                    obs["weapon_frames"][e.id] = obs["weapon_frames"].get(e.id, 0) + 1

    def _on_event(s):
        ev = truth_pb2.TruthEvent.FromString(s.payload)
        which = ev.WhichOneof("event")
        fnum = ev.header.frame
        with lock:
            if which == "launch":
                v = ev.launch
                obs["launches"].append((fnum, v.shooter, v.weapon_entity, v.target_id))
            elif which == "spawn":
                ent = ev.spawn.entity
                obs["spawns"].append((fnum, ent.id, ent.kind))
            elif which == "impact":
                v = ev.impact
                obs["impacts"].append((fnum, v.weapon_entity, tuple(v.killed)))
            elif which == "kill":
                v = ev.kill
                obs["kills"].append((fnum, v.entity_id, v.cause))

    def _on_strike_cmd(s):
        m = ms_pb2.StrikeCommand.FromString(s.payload)
        with lock:
            obs["strike_cmds"].append((s.key.split("/")[1], m))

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

    def _on_approval_req(s):
        env = link_pb2.LinkEnvelope.FromString(s.payload)
        req = c2_pb2.ApprovalRequest.FromString(env.payload)
        src = env.header.source
        with lock:
            obs["approval_reqs"].append((src, req))
            tx_seq[0] += 1
            seq = tx_seq[0]
        if approve_fn is not None:
            ok = bool(approve_fn(src, req))
            resp = c2_pb2.ApprovalResponse(request_id=req.request_id, approved=ok)
            resp.header.source = "gcs-01"
            out_env = link_pb2.LinkEnvelope(
                dst=[src],
                iface=options_pb2.L1_INTERFACE_C2,
                msg_type=resp.DESCRIPTOR.full_name,
                payload=resp.SerializeToString(),
                publisher="qa-gcs",
            )
            out_env.header.source = "gcs-01"
            out_env.header.seq = seq
            bus.put(
                "swarm/gcs-01/tx/c2/ApprovalResponse",
                out_env.SerializeToString(),
                protobuf_encoding(out_env.DESCRIPTOR.full_name),
            )

    subs = [
        bus.subscribe("truth/state", _on_truth),
        bus.subscribe("truth/event/**", _on_event),
        bus.subscribe("onboard/*/StrikeCommand", _on_strike_cmd),
        bus.subscribe("onboard/*/StrikeActivity", _on_strike_act),
        bus.subscribe("swarm/gcs-01/rx/ms/StrikeActivity", _on_gcs_strike_act),
        bus.subscribe("swarm/gcs-01/rx/ms/StoreLoadout", _on_loadout),
        bus.subscribe("swarm/gcs-01/rx/c2/TaskStatus", _on_task_status),
        bus.subscribe("swarm/gcs-01/rx/c2/ApprovalRequest", _on_approval_req),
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

        rc = core_proc.wait(timeout=120)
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


def _approval_and_aimpoint_scenario() -> tuple[dict, list[c2_pb2.TaskCommand]]:
    """조준점(aim_point) 타격 + require_approval=True 승인/거부 왕복 시나리오."""
    def _uav(eid, n, e):
        lat, lon = offset_geo(37.50, 128.40, n, e)
        return {
            "id": eid, "kind": "uav", "side": "blue", "dynamics": "dof2", "airframe": "skywalker_x8",
            "initial": {
                "position": {"lat_deg": float(lat), "lon_deg": float(lon), "alt_m": 1000.0},
                "velocity_ned_mps": {"x": 25.0, "y": 0.0, "z": 0.0},
            },
            "payloads": [
                {"id": "cam0", "type": "camera", "profile": "eo_wide"},
                {"id": "sta1", "type": "agm_short", "profile": "agm_generic", "count": 2},
            ],
            "autonomy": {"ma_plugin": "waypoint"},
            "link_profile": "ideal",
            "controlling_gcs": "gcs-01",
        }

    def _tgt(eid, n, e):
        lat, lon = offset_geo(37.50, 128.40, n, e)
        return {
            "id": eid, "kind": "ground_target", "side": "red", "dynamics": "static",
            "initial": {"position": {"lat_deg": float(lat), "lon_deg": float(lon), "alt_m": 0.0}},
        }

    aim_lat, aim_lon = offset_geo(37.50, 128.40, 2200.0, 0.0)
    aim_task = c2_pb2.TaskCommand(task_id="task-aim", assignees=["uav-aim"])
    aim_task.strike.weapon_type = "agm_short"
    aim_task.strike.aim_point.lat_deg = float(aim_lat)
    aim_task.strike.aim_point.lon_deg = float(aim_lon)
    aim_task.strike.aim_point.alt_m = 0.0

    doc = {
        "schema_version": "0.1",
        "name": "qa-weapon-aim-approval",
        "map": {
            "origin": {"lat_deg": 37.50, "lon_deg": 128.40, "alt_m": 0.0},
            "extent": {"south_deg": 37.2, "north_deg": 37.8, "west_deg": 128.1, "east_deg": 128.8},
        },
        "run": {"mode": "lockstep", "frame_hz": 50, "seed": 20261207, "rate": 10.0, "duration_s": 300.0},
        "entities": [
            {
                "id": "gcs-01", "kind": "gcs", "side": "blue", "dynamics": "static",
                "initial": {"position": {"lat_deg": 37.50, "lon_deg": 128.40, "alt_m": 100.0}},
                "link_profile": "ideal",
            },
            _uav("uav-aim", 0.0, 0.0),
            _uav("uav-yes", 0.0, 4000.0),
            _uav("uav-no", 0.0, 8000.0),
            _tgt("tgt-yes", 2200.0, 4000.0),
            _tgt("tgt-no", 2200.0, 8000.0),
        ],
        "mission_plan": {
            "plan_id": "plan-aim-appr",
            "tasks": [
                {"task_id": "task-yes", "assignees": ["uav-yes"], "strike": {"target_id": "tgt-yes", "weapon_type": "agm_short"}},
                {"task_id": "task-no", "assignees": ["uav-no"], "strike": {"target_id": "tgt-no", "weapon_type": "agm_short"}},
            ],
        },
        "engagement_criteria": {"hostile_sides": ["red"], "require_approval": True},
    }
    return doc, [aim_task]


def test_tc_qa_225_weapon_e2e_aam_agm_fpv_aimpoint_and_approval(tmp_path: Path):
    """TC-QA-225: AAM·AGM·FPV 3종 실스택 교전 + 조준점 타격 + require_approval ON/OFF."""
    # --- Part A: weapon_engage_demo.json (require_approval=False, AAM·AGM·FPV 3종 교전) ---
    demo = json.loads(DEMO_PATH.read_text(encoding="utf-8"))
    res = _run_weapon_stack(demo, frames=2500, tmp_path=tmp_path / "demo")  # 50 s sim time
    assert res["core_rc"] == 0, res["core_log"]
    assert "stopped at frame 2500" in res["core_log"], res["core_log"]

    # 1) AAM 발사기 고도 매칭: 초기 1200 m → 공중표적 1800 m 방향으로 상승 확인
    assert res["max_alt"].get("uav-aam", 0.0) > 1250.0, res["max_alt"]

    # 2) 3기 모두 StrikeCommand → Launch/Spawn → 비행 궤적 → Impact/Kill → TaskStatus COMPLETED
    killed_ids = {eid for _, eid, _ in res["kills"]}
    assert {"air-001", "tgt-001", "tgt-002"} <= killed_ids, f"kills={res['kills']}"

    launched_shooters = {sh for _, sh, _, _ in res["launches"]}
    assert {"uav-aam", "uav-agm", "uav-fpv"} <= launched_shooters, res["launches"]
    assert len(res["spawns"]) >= 3, res["spawns"]
    for _, _, wid, _ in res["launches"]:
        assert res["weapon_frames"].get(wid, 0) >= 3, f"{wid} trajectory frames too few: {res['weapon_frames']}"

    # 3) StoreLoadout 잔량 감소 (2 -> 1)
    for uid in ("uav-aam", "uav-agm", "uav-fpv"):
        hist = [h.get("sta1") for h in res["loadouts"].get(uid, []) if "sta1" in h]
        assert 2 in hist and 1 in hist, f"{uid} loadout history={hist}"

    # 4) StrikeActivity LAUNCHED(time_to_impact_s 포함) & IMPACT, TaskStatus COMPLETED
    for uid, tid in (("uav-aam", "task-aam"), ("uav-agm", "task-agm"), ("uav-fpv", "task-fpv")):
        acts = [a for who, a in res["strike_acts"] if who == uid]
        launched_acts = [a for a in acts if a.state == ms_pb2.STRIKE_STATE_LAUNCHED]
        assert launched_acts, f"{uid} missing LAUNCHED: {acts}"
        assert any(a.HasField("time_to_impact_s") and a.time_to_impact_s >= 0.0 for a in launched_acts), launched_acts
        assert any(a.state == ms_pb2.STRIKE_STATE_IMPACT for a in acts), acts
        sts = [st.state for src, st in res["task_status"] if src == uid and st.task_id == tid]
        assert DONE in sts, f"{uid}/{tid} task_status={sts}"

    # --- Part B: 조준점(aim_point) 타격 + require_approval=True 승인/거부 왕복 ---
    def _approve(_src, req):
        return req.task_id in ("task-aim", "task-yes")

    ap_doc, ap_extra = _approval_and_aimpoint_scenario()
    res_ap = _run_weapon_stack(
        ap_doc,
        frames=2200,
        tmp_path=tmp_path / "appr",
        approve_fn=_approve,
        extra_proto_tasks=ap_extra,
    )
    assert res_ap["core_rc"] == 0, res_ap["core_log"]
    req_tids = {req.task_id for _, req in res_ap["approval_reqs"]}
    assert {"task-aim", "task-yes", "task-no"} <= req_tids, req_tids

    # task-aim (승인됨, aim_point 타격)
    aim_cmds = [c for who, c in res_ap["strike_cmds"] if who == "uav-aim"]
    assert len(aim_cmds) == 1 and aim_cmds[0].HasField("aim_point") and aim_cmds[0].target_id == ""
    assert any(st.state == DONE for src, st in res_ap["task_status"] if src == "uav-aim" and st.task_id == "task-aim")
    aim_lo = [h.get("sta1") for h in res_ap["loadouts"].get("uav-aim", []) if "sta1" in h]
    assert 2 in aim_lo and 1 in aim_lo, aim_lo

    # task-yes (승인됨, 표적 격파)
    assert any(eid == "tgt-yes" for _, eid, _ in res_ap["kills"]), res_ap["kills"]
    assert any(st.state == DONE for src, st in res_ap["task_status"] if src == "uav-yes" and st.task_id == "task-yes")

    # task-no (거부됨, 발사 0건, 표적 생존)
    assert not any(who == "uav-no" for who, _ in res_ap["strike_cmds"]), res_ap["strike_cmds"]
    assert not any(eid == "tgt-no" for _, eid, _ in res_ap["kills"]), res_ap["kills"]
    no_sts = [(st.state, st.reason) for src, st in res_ap["task_status"] if src == "uav-no" and st.task_id == "task-no"]
    assert any(st == REJ and "approval denied" in r for st, r in no_sts), no_sts


def test_tc_qa_226_weapon_e2e_lockstep_determinism(tmp_path: Path):
    """TC-QA-226: 동일 시드 lockstep 2회 반복 실행의 발사·탄착·파괴 프레임 및 최종 상태 완전 일치."""
    demo = json.loads(DEMO_PATH.read_text(encoding="utf-8"))
    r1 = _run_weapon_stack(demo, frames=2500, tmp_path=tmp_path / "run1")
    r2 = _run_weapon_stack(demo, frames=2500, tmp_path=tmp_path / "run2")
    assert r1["core_rc"] == 0 and r2["core_rc"] == 0

    assert r1["launches"] == r2["launches"] and len(r1["launches"]) == 3
    assert r1["impacts"] == r2["impacts"] and len(r1["impacts"]) == 3
    assert r1["kills"] == r2["kills"] and len(r1["kills"]) == 3
    assert r1["last_frame"] == r2["last_frame"]
    assert r1["loadouts"] == r2["loadouts"]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))

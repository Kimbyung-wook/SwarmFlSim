"""Wave 2 그룹 C — 운용 시나리오 S6 · ops_red_ma · ops_multi_gcs 풀스택 E2E 시험 (TC-QA-237, TC-QA-238, TC-QA-239).

실제 프로세스(`swarm_core` + `swarm_datalink` + `swarm_agent`, `lockstep --rate 0`)와
공용 하네스(`qa/ops_e2e_harness.py`)를 사용해 다음 3개 운용 시나리오를 검증한다:
- TC-QA-237: S6 (`ops_s6_multi_team.json`) 12기 3편대 다각형 Lawnmower 분할 탐색·GroupAssignment·TrackTask·RTB
- TC-QA-238: `ops_red_ma.json` 청/적 동일 AgentRuntime 동시 자율 운용(DEC-017)·GCS C2 격리·적 재밍·적기 탐지/추적
- TC-QA-239: `ops_multi_gcs.json` 다중 GCS 독립 통제·ApprovalRequest 라우팅·agm_short 격파·동서 편대 P2P TrackShare 교차 공유
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

QA_DIR = Path(__file__).resolve().parent
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

from ops_e2e_harness import (  # noqa: E402
    OpsController,
    find_build_dir,
    run_ops_stack,
    zenoh_loopback_ok,
)
from swarm.v1 import c2_pb2, common_pb2, p2p_pb2  # noqa: E402

SCENARIOS = QA_DIR / "scenarios"
S = common_pb2


def _require_stack() -> None:
    if find_build_dir() is None:
        pytest.skip("swarm_core / swarm_datalink 빌드가 없습니다")
    if not zenoh_loopback_ok():
        pytest.skip("로컬 TCP Zenoh 루프백이 차단된 환경입니다")


# ---------------------------------------------------------------------------
# TC-QA-237: S6 12기 3편대 분할 탐색 + GroupAssignment + TrackTask + RTB
# ---------------------------------------------------------------------------

def test_tc_qa_237_s6_multi_team(tmp_path: Path):
    """TC-QA-237: ops_s6_multi_team.json 풀스택 E2E."""
    _require_stack()

    def _send_group_assign(ctrl: OpsController) -> None:
        cmd = c2_pb2.GroupAssignment(
            command_id="s6-grp-join",
            group_id="grp-a",
            change_type=c2_pb2.PACKAGE_CHANGE_TYPE_JOIN,
            members=["uav-004"],
        )
        ctrl.send_gcs_group_assignment("gcs-01", cmd, dst=["uav-004"])

    def _send_rtb(ctrl: OpsController) -> None:
        rtb = c2_pb2.TaskCommand(task_id="s6-rtb-cmd", assignees=["uav-001"])
        rtb.return_to_base.SetInParent()
        ctrl.send_gcs_task("gcs-01", rtb)

    obs = run_ops_stack(
        SCENARIOS / "ops_s6_multi_team.json",
        tmp_path / "run",
        frames=45000,
        frame_stride=50,
        timeout_s=720.0,
        scheduled=[
            (10000, _send_group_assign),  # 200 s: 동적 편성 변경(DEC-118)
            (40000, _send_rtb),           # 800 s: 탐색 완료 후 GCS RTB 명령
        ],
    )
    assert obs["core_rc"] == 0, obs["logs"].get("core", "")[-1000:]

    statuses_by_task: dict[str, list[int]] = {}
    for gcs_id, _src, st in obs["task_status"]:
        if gcs_id == "gcs-01":
            statuses_by_task.setdefault(st.task_id, []).append(st.state)

    # 1) 3편대 분할 탐색 완료 + SensorCommand 지향 + 표적 탐지(tgt-001~006) + TrackShare 공유
    for tid in ("s6-search-a", "s6-search-b", "s6-search-c"):
        assert S.COMMAND_STATE_COMPLETED in statuses_by_task.get(tid, []), (
            f"{tid} 미완료: {statuses_by_task.get(tid)}"
        )

    sensor_on_entities = {ent for ent, cmd in obs["onboard"]["sensor_cmds"] if cmd.enable}
    assert {"uav-001", "uav-005", "uav-009"} <= sensor_on_entities, f"센서 지향 리더 부족: {sensor_on_entities}"

    expected_targets = {f"tgt-00{i}" for i in range(1, 7)}
    detected_targets = {det.target_id for _ent, det in obs["onboard"]["detections"] if det.target_id.startswith("tgt-")}
    assert expected_targets <= detected_targets, f"표적 탐지 부족: {detected_targets}"

    ts_gcs_targets: set[str] = set()
    ts_count = 0
    for ent, _iface, short, _src, payload in obs["swarm_rx"]:
        if short == "TrackShare":
            ts = p2p_pb2.TrackShare.FromString(payload)
            ts_count += 1
            if ent == "gcs-01" and ts.target_id.startswith("tgt-"):
                ts_gcs_targets.add(ts.target_id)
    assert len(ts_gcs_targets) >= 4, f"TrackShare 공유 표적 부족: {ts_gcs_targets}"

    # 2) GCS GroupAssignment → GroupAssignmentStatus 보고 (DEC-118)
    grp_statuses = []
    for ent, _iface, short, src, payload in obs["swarm_rx"]:
        if ent == "gcs-01" and short == "GroupAssignmentStatus":
            gs = c2_pb2.GroupAssignmentStatus.FromString(payload)
            grp_statuses.append((src, gs.command_id, gs.state))
    assert any(cid == "s6-grp-join" and st == S.COMMAND_STATE_ACCEPTED for _s, cid, st in grp_statuses), (
        f"GroupAssignmentStatus(ACCEPTED) 미관측: {grp_statuses}"
    )

    # 3) uav-005의 tgt-005 TrackTask(s6-track-b) EXECUTING 도달
    assert S.COMMAND_STATE_EXECUTING in statuses_by_task.get("s6-track-b", []), (
        f"s6-track-b EXECUTING 미도달: {statuses_by_task.get('s6-track-b')}"
    )

    # 4) GCS ReturnToBase 송신 → TaskStatus(ACCEPTED)
    rtb_states = statuses_by_task.get("s6-rtb-cmd", [])
    assert S.COMMAND_STATE_ACCEPTED in rtb_states or S.COMMAND_STATE_EXECUTING in rtb_states, (
        f"s6-rtb-cmd ACCEPTED 미관측: {rtb_states}"
    )

    # 5) S6-8 기체 DMS 탐색 결과 전송 (IMP-AGT-080, DEC-141): swarm/gcs-01/rx/c2/DataPayloadTx 검증
    dms_msgs: list[tuple[str, c2_pb2.DataPayloadTx, dict]] = []
    for ent, iface, short, src, payload in obs["swarm_rx"]:
        if ent == "gcs-01" and iface == "c2" and short == "DataPayloadTx":
            tx = c2_pb2.DataPayloadTx.FromString(payload)
            assert tx.content_type == "application/vnd.swarm.search-result+json", f"예상 외 content_type: {tx.content_type}"
            assert tx.summary and tx.summary.isascii(), f"ASCII summary 위반: {tx.summary!r}"
            parsed = json.loads(tx.payload.decode("utf-8"))
            assert isinstance(parsed, dict) and parsed.get("task_id") and parsed.get("entity_id") == src
            dms_msgs.append((src, tx, parsed))
    assert len(dms_msgs) >= 1, "gcs-01에서 DataPayloadTx(search-result) 미관측"
    dms_tasks = {p["task_id"] for _s, _t, p in dms_msgs}
    assert {"s6-search-a", "s6-search-b", "s6-search-c"} <= dms_tasks, f"일부 탐색 구역 DMS 보고 누락: {dms_tasks}"

    print(
        f"[TC-QA-237] frames={obs['last_frame_num']}, search_done=3/3, det_targets={sorted(detected_targets)}, "
        f"track_share_total={ts_count}(gcs={sorted(ts_gcs_targets)}), grp_status={grp_statuses}, "
        f"track_b={statuses_by_task.get('s6-track-b')}, rtb={rtb_states}, "
        f"dms_tx={len(dms_msgs)}(tasks={sorted(dms_tasks)})"
    )


# ---------------------------------------------------------------------------
# TC-QA-238: ops_red_ma.json 청/적 동일 AgentRuntime 동시 자율 운용 (DEC-017)
# ---------------------------------------------------------------------------

def test_tc_qa_238_red_ma_dual_side(tmp_path: Path):
    """TC-QA-238: ops_red_ma.json 풀스택 E2E."""
    _require_stack()

    obs = run_ops_stack(
        SCENARIOS / "ops_red_ma.json",
        tmp_path / "run",
        frames=35000,
        frame_stride=50,
        timeout_s=360.0,
    )
    assert obs["core_rc"] == 0, obs["logs"].get("core", "")[-1000:]

    blue_uavs = {"uav-001", "uav-002", "uav-003"}
    red_uavs = {"red-001", "red-002", "red-003", "red-004"}

    gcs1_sources: set[str] = set()
    gcs_red_sources: set[str] = set()
    statuses_by_gcs_task: dict[tuple[str, str], list[int]] = {}
    for gcs_id, src, st in obs["task_status"]:
        statuses_by_gcs_task.setdefault((gcs_id, st.task_id), []).append(st.state)
        if gcs_id == "gcs-01":
            gcs1_sources.add(src)
        elif gcs_id == "gcs-red-01":
            gcs_red_sources.add(src)

    # 1) 청/적 양측 동시 자율 운용 및 TaskStatus 정상 발행
    assert gcs1_sources, "gcs-01 TaskStatus 수신 없음"
    assert gcs_red_sources, "gcs-red-01 TaskStatus 수신 없음"

    # 2) gcs-01과 gcs-red-01 C2 수신 완전 격리
    assert gcs1_sources <= blue_uavs, f"gcs-01에 비청군 source 유입: {gcs1_sources}"
    assert gcs_red_sources <= red_uavs, f"gcs-red-01에 비적군 source 유입: {gcs_red_sources}"
    assert gcs1_sources.isdisjoint(gcs_red_sources)

    # 3) red-004 JammerCommand(enable=True) 및 red-jam-screen EXECUTING
    red4_jams = [cmd for ent, cmd in obs["onboard"]["jammer_cmds"] if ent == "red-004"]
    assert any(c.enable for c in red4_jams), f"red-004 JammerCommand(enable=True) 미관측: {red4_jams}"
    assert S.COMMAND_STATE_EXECUTING in statuses_by_gcs_task.get(("gcs-red-01", "red-jam-screen"), []), (
        f"red-jam-screen EXECUTING 미도달: {statuses_by_gcs_task}"
    )

    # 4) 청군(uav-001 포함) 적기 탐지 + 청군 TrackShare 공유 + blue-patrol 완료 → blue-track-red EXECUTING
    blue_red_dets = [
        (ent, det.target_id)
        for ent, det in obs["onboard"]["detections"]
        if ent in blue_uavs and det.target_id in red_uavs
    ]
    assert len(blue_red_dets) > 0, "청군의 적기(red-001~004) Detection 미관측"

    blue_ts_red = [
        (ent, src, p2p_pb2.TrackShare.FromString(payload).target_id)
        for ent, _iface, short, src, payload in obs["swarm_rx"]
        if short == "TrackShare" and src in blue_uavs
    ]
    blue_ts_red_targets = {tid for _e, _s, tid in blue_ts_red if tid in red_uavs}
    assert blue_ts_red_targets, f"청군 TrackShare에 적기 미포함: {len(blue_ts_red)}"

    assert S.COMMAND_STATE_COMPLETED in statuses_by_gcs_task.get(("gcs-01", "blue-patrol"), []), (
        f"blue-patrol 미완료: {statuses_by_gcs_task.get(('gcs-01', 'blue-patrol'))}"
    )
    assert S.COMMAND_STATE_EXECUTING in statuses_by_gcs_task.get(("gcs-01", "blue-track-red"), []), (
        f"blue-track-red EXECUTING 미도달: {statuses_by_gcs_task.get(('gcs-01', 'blue-track-red'))}"
    )

    print(
        f"[TC-QA-238] frames={obs['last_frame_num']}, gcs1_src={sorted(gcs1_sources)}, "
        f"gcs_red_src={sorted(gcs_red_sources)}, red4_jam_on={sum(1 for c in red4_jams if c.enable)}, "
        f"blue_red_dets={len(blue_red_dets)}, blue_ts_red_targets={sorted(blue_ts_red_targets)}"
    )


# ---------------------------------------------------------------------------
# TC-QA-239: ops_multi_gcs.json 다중 GCS 독립 통제·승인·격파·P2P 교차 공유
# ---------------------------------------------------------------------------

def test_tc_qa_239_multi_gcs_control_and_cross_p2p(tmp_path: Path):
    """TC-QA-239: ops_multi_gcs.json 풀스택 E2E."""
    _require_stack()

    approved_reqs: set[str] = set()

    def _on_approval(gcs_id: str, req: c2_pb2.ApprovalRequest, ctrl: OpsController) -> None:
        if gcs_id == "gcs-02" and req.task_id == "east-strike" and req.request_id not in approved_reqs:
            approved_reqs.add(req.request_id)
            ctrl.send_gcs_approval("gcs-02", req.request_id, True, dst="uav-008")

    obs = run_ops_stack(
        SCENARIOS / "ops_multi_gcs.json",
        tmp_path / "run",
        frames=25000,
        frame_stride=50,
        timeout_s=360.0,
        on_approval_request=_on_approval,
    )
    assert obs["core_rc"] == 0, obs["logs"].get("core", "")[-1000:]

    west_uavs = {"uav-001", "uav-002", "uav-003", "uav-004"}
    east_uavs = {"uav-005", "uav-006", "uav-007", "uav-008"}

    # 1) gcs-01(uav-001~004)과 gcs-02(uav-005~008) C2 TaskStatus 수신 source 집합 완전 독립
    gcs1_sources = {src for gcs_id, src, _st in obs["task_status"] if gcs_id == "gcs-01"}
    gcs2_sources = {src for gcs_id, src, _st in obs["task_status"] if gcs_id == "gcs-02"}
    assert gcs1_sources and gcs1_sources <= west_uavs, f"gcs-01 source 이상: {gcs1_sources}"
    assert gcs2_sources and gcs2_sources <= east_uavs, f"gcs-02 source 이상: {gcs2_sources}"
    assert gcs1_sources.isdisjoint(gcs2_sources)

    # 2) uav-004 west-jam JammerCommand(enable=True) 활성 확인
    uav4_jams = [cmd for ent, cmd in obs["onboard"]["jammer_cmds"] if ent == "uav-004"]
    assert any(c.enable for c in uav4_jams), f"uav-004 JammerCommand(enable=True) 미관측: {uav4_jams}"

    # 3) uav-008 ApprovalRequest가 gcs-02로만 전달(gcs-01 미수신) → 승인 → agm_short 발사·tgt-002 격파
    ap_gcs1 = [req for gcs_id, src, req in obs["approvals_rx"] if gcs_id == "gcs-01" and src == "uav-008"]
    ap_gcs2 = [req for gcs_id, src, req in obs["approvals_rx"] if gcs_id == "gcs-02" and src == "uav-008"]
    assert len(ap_gcs1) == 0, f"uav-008 ApprovalRequest가 gcs-01로 유출됨: {ap_gcs1}"
    assert len(ap_gcs2) >= 1, "uav-008 ApprovalRequest가 gcs-02에 미도달"
    assert approved_reqs, "gcs-02 승인 응답이 발행되지 않음"

    launches_uav8 = [ev for ev in obs["events"]["launches"] if ev[1] == "uav-008" and ev[3] == "tgt-002"]
    kills_tgt2 = [ev for ev in obs["events"]["kills"] if ev[1] == "tgt-002"]
    assert len(launches_uav8) >= 1, f"uav-008 agm_short 발사 미관측: {obs['events']['launches']}"
    assert len(kills_tgt2) >= 1, f"tgt-002 격파 미관측: {obs['events']['kills']}"

    # 4) 서부(uav-001~003)·동부(uav-005~007) 청군 편대 간 P2P TrackShare 교차 수신
    west_to_east = 0
    east_to_west = 0
    west_to_gcs2 = 0
    east_to_gcs1 = 0
    for ent, _iface, short, src, _payload in obs["swarm_rx"]:
        if short != "TrackShare":
            continue
        if src in west_uavs and ent in east_uavs:
            west_to_east += 1
        elif src in east_uavs and ent in west_uavs:
            east_to_west += 1
        elif src in west_uavs and ent == "gcs-02":
            west_to_gcs2 += 1
        elif src in east_uavs and ent == "gcs-01":
            east_to_gcs1 += 1
    assert west_to_east > 0 and east_to_west > 0, (
        f"동서 편대 P2P TrackShare 교차 수신 부족: w->e={west_to_east}, e->w={east_to_west}"
    )
    assert west_to_gcs2 > 0 and east_to_gcs1 > 0, (
        f"양측 GCS 교차 TrackShare 수신 부족: w->gcs2={west_to_gcs2}, e->gcs1={east_to_gcs1}"
    )

    print(
        f"[TC-QA-239] frames={obs['last_frame_num']}, gcs1_src={sorted(gcs1_sources)}, "
        f"gcs2_src={sorted(gcs2_sources)}, ap_gcs1={len(ap_gcs1)}/gcs2={len(ap_gcs2)}, "
        f"launch_frame={launches_uav8[0][0]}, kill_tgt2_frame={kills_tgt2[0][0]}({kills_tgt2[0][0]/50:.1f}s), "
        f"cross_ts(w->e={west_to_east}, e->w={east_to_west}, w->gcs2={west_to_gcs2}, e->gcs1={east_to_gcs1})"
    )

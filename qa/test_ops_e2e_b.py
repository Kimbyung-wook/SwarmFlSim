"""Wave 2 그룹 B — 운용 시나리오 S3 (Gateway+LA-CAL 포함) · S5 풀스택 E2E 시험 (TC-QA-234, TC-QA-236).

실제 프로세스(`swarm_core` + `swarm_datalink` + `swarm_agent`, S3은 `agra_lacal` + `swarm_gateway` + `gw_ext_client` 포함,
`lockstep --rate 0`)와 공용 하네스(`qa/ops_e2e_harness.py`)를 사용해 다음 2개 운용 시나리오를 검증한다:
- TC-QA-234: S3 (`ops_s3_strike_approval.json`) 정찰 탐지·공유 → Gateway+LA-CAL 외부 C2 승인 왕복 → AGM/FPV 발사·격파·잔량 감소 → `no_strike` 표적(`tgt-002`) 거부·생존
- TC-QA-236: S5 (`ops_s5_leader_loss.json`) 초기 리더 `InjectFault(KILL)` → Raft 자동 리더 선출(`term >= 2`, `LEADER_CHANGED`) → GCS 편대/항로 재구성 후 생존 4기 항로 지속
"""
from __future__ import annotations

import math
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
from swarm.v1 import c2_pb2, common_pb2, ms_pb2, p2p_pb2, sim_pb2  # noqa: E402

SCENARIOS = QA_DIR / "scenarios"
S = common_pb2
M_LAT = 111_320.0


def _require_stack() -> None:
    if find_build_dir() is None:
        pytest.skip("swarm_core / swarm_datalink 빌드가 없습니다")
    if not zenoh_loopback_ok():
        pytest.skip("로컬 TCP Zenoh 루프백이 차단된 환경입니다")


def _dist_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dn = (lat2 - lat1) * M_LAT
    de = (lon2 - lon1) * M_LAT * math.cos(math.radians(0.5 * (lat1 + lat2)))
    return math.hypot(dn, de)


# ---------------------------------------------------------------------------
# TC-QA-234: S3 승인 기반 타격 (Gateway + LA-CAL 외부 C2 왕복 + no_strike 거부)
# ---------------------------------------------------------------------------

def test_tc_qa_234_s3_strike_approval_gateway(tmp_path: Path):
    """TC-QA-234: ops_s3_strike_approval.json + Gateway/LA-CAL 풀스택 E2E."""
    _require_stack()

    # tgt-001 격파 확인 후 5초(250프레임) 뒤에 uav-001에게 no_strike 구역 표적 tgt-002 타격을 지시한다.
    # aim_point를 함께 지정해 uav-001이 접근·자체 탐지 후 교전 기준(no_strike) 검사에 확실히 진입하도록 한다.
    tgt1_dead_frame: list[int | None] = [None]
    nostrike_sent = [False]

    def _on_frame(fnum: int, tf, ctrl: OpsController) -> None:
        if nostrike_sent[0]:
            return
        if tgt1_dead_frame[0] is None:
            for e in tf.entities:
                if e.id == "tgt-001" and not e.alive:
                    tgt1_dead_frame[0] = fnum
                    break
            return
        if fnum >= tgt1_dead_frame[0] + 250:
            nostrike_sent[0] = True
            cmd = c2_pb2.TaskCommand(task_id="s3-strike-nostrike", assignees=["uav-001"])
            cmd.strike.target_id = "tgt-002"
            cmd.strike.weapon_type = "agm_short"
            cmd.strike.aim_point.lat_deg = 37.392
            cmd.strike.aim_point.lon_deg = 128.452
            cmd.strike.aim_point.alt_m = 320.0
            ctrl.send_gcs_task("gcs-01", cmd)

    obs = run_ops_stack(
        SCENARIOS / "ops_s3_strike_approval.json",
        tmp_path / "run",
        frames=17500,
        rate=8.0,
        with_gateway=True,
        gateway_gcs="gcs-01",
        gateway_envelope=True,
        ext_approve={
            "s3-strike-agm": "APPROVED",
            "s3-strike-fpv": "APPROVED",
            "s3-strike-nostrike": "APPROVED",
        },
        frame_stride=25,
        timeout_s=480.0,
        on_frame=_on_frame,
    )
    assert obs["core_rc"] == 0, obs["logs"].get("core", "")[-1000:]
    assert obs["ext"] is not None, "Gateway 외부 클라이언트 기록(ext.json)이 생성되지 않음"
    assert obs["ext"]["xsd_fail"] == [], f"외부 CAL XSD 검증 실패: {obs['ext']['xsd_fail']}"
    assert nostrike_sent[0], (
        f"tgt-001 격파 후 tgt-002 no_strike 타격 지시 조건에 도달하지 못함 "
        f"(tgt1_dead_frame={tgt1_dead_frame[0]}, kills={obs['events']['kills']}, "
        f"impacts={obs['events']['impacts']}, tgt1_last={obs['last_frame'].get('tgt-001')})"
    )

    # 1) 정찰기 uav-002가 tgt-001, tgt-003 탐지(Detection) 및 TrackShare 공유 확인
    uav2_dets = {det.target_id for ent, det in obs["onboard"]["detections"] if ent == "uav-002"}
    assert {"tgt-001", "tgt-003"} <= uav2_dets, f"uav-002 Detection 부족: {uav2_dets}"

    uav2_ts_gcs: set[str] = set()
    uav2_ts_peers: set[str] = set()
    for ent, _iface, short, src, payload in obs["swarm_rx"]:
        if short == "TrackShare" and src == "uav-002":
            ts = p2p_pb2.TrackShare.FromString(payload)
            if ent == "gcs-01":
                uav2_ts_gcs.add(ts.target_id)
            elif ent in ("uav-001", "uav-003"):
                uav2_ts_peers.add(ts.target_id)
    assert {"tgt-001", "tgt-003"} <= uav2_ts_gcs, f"gcs-01 uav-002 TrackShare 부족: {uav2_ts_gcs}"
    assert {"tgt-001", "tgt-003"} <= uav2_ts_peers, f"타격기 uav-002 TrackShare 부족: {uav2_ts_peers}"

    # 2) uav-001(s3-strike-agm) · uav-003(s3-strike-fpv) ApprovalRequest 발행 및 승인 전 발사 없음 확인
    ap_req_by_task: dict[str, tuple[str, c2_pb2.ApprovalRequest]] = {}
    for gcs_id, src, req in obs["approvals_rx"]:
        if gcs_id == "gcs-01" and req.task_id not in ap_req_by_task:
            ap_req_by_task[req.task_id] = (src, req)
    assert "s3-strike-agm" in ap_req_by_task and ap_req_by_task["s3-strike-agm"][0] == "uav-001", ap_req_by_task
    assert "s3-strike-fpv" in ap_req_by_task and ap_req_by_task["s3-strike-fpv"][0] == "uav-003", ap_req_by_task

    ap_resp_frame_by_req: dict[str, int] = {}
    for ent, _iface, short, _src, payload in obs["swarm_rx"]:
        if short == "ApprovalResponse" and ent in ("uav-001", "uav-003"):
            resp = c2_pb2.ApprovalResponse.FromString(payload)
            if resp.approved and resp.request_id not in ap_resp_frame_by_req:
                ap_resp_frame_by_req[resp.request_id] = int(resp.header.frame)

    launches = obs["events"]["launches"]  # (frame, shooter, weapon_entity, target_id)
    agm_launches = [x for x in launches if x[1] == "uav-001" and x[3] == "tgt-001"]
    fpv_launches = [x for x in launches if x[1] == "uav-003" and x[3] == "tgt-003"]
    assert len(agm_launches) == 1, f"uav-001 tgt-001 LaunchEvent 예상 1건, 실제: {agm_launches}"
    assert len(fpv_launches) == 1, f"uav-003 tgt-003 LaunchEvent 예상 1건, 실제: {fpv_launches}"

    req_agm = ap_req_by_task["s3-strike-agm"][1]
    req_fpv = ap_req_by_task["s3-strike-fpv"][1]
    assert req_agm.request_id in ap_resp_frame_by_req, "uav-001 ApprovalResponse 미수신"
    assert req_fpv.request_id in ap_resp_frame_by_req, "uav-003 ApprovalResponse 미수신"
    assert agm_launches[0][0] > int(req_agm.header.frame), "AGM이 ApprovalRequest 전에 발사됨"
    assert agm_launches[0][0] >= ap_resp_frame_by_req[req_agm.request_id], "AGM이 ApprovalResponse 전에 발사됨"
    assert fpv_launches[0][0] > int(req_fpv.header.frame), "FPV가 ApprovalRequest 전에 발사됨"
    assert fpv_launches[0][0] >= ap_resp_frame_by_req[req_fpv.request_id], "FPV가 ApprovalResponse 전에 발사됨"

    # 3) agra_lacal + swarm_gateway 외부 C2 경로: MA_ApprovalRequest 수신 → MA_ApprovalRequestStatus 송신 검증
    ext = obs["ext"]
    ext_ap_reqs = [row for row in ext["rx"] if len(row) >= 7 and row[1] == "MA_ApprovalRequest"]
    ext_ap_req_tasks = {row[6].get("task", "") for row in ext_ap_reqs}
    assert {"s3-strike-agm", "s3-strike-fpv"} <= ext_ap_req_tasks, (
        f"외부 C2 MA_ApprovalRequest 누락: {ext_ap_req_tasks}"
    )
    assert all(row[3] is True for row in ext_ap_reqs), f"MA_ApprovalRequest XSD 오류: {ext_ap_reqs}"

    ext_ap_resps = [c for c in ext["cmds"] if c.get("name") == "MA_ApprovalRequestStatus"]
    ext_ap_resp_tags = {c.get("tag", "") for c in ext_ap_resps}
    assert "approve s3-strike-agm APPROVED" in ext_ap_resp_tags, ext_ap_resp_tags
    assert "approve s3-strike-fpv APPROVED" in ext_ap_resp_tags, ext_ap_resp_tags
    assert all(c.get("pub") == "+OK" and c.get("xsd_ok") is True for c in ext_ap_resps), ext_ap_resps

    # 4) 승인 후 LaunchEvent · StrikeActivity · KillEvent(tgt-001, tgt-003) · StoreLoadout 잔량 감소 확인
    strike_states_by_src: dict[str, set[int]] = {}
    loadout_counts_by_src: dict[str, list[int]] = {}
    for ent, _iface, short, src, payload in obs["swarm_rx"]:
        if ent != "gcs-01":
            continue
        if short == "StrikeActivity":
            sa = ms_pb2.StrikeActivity.FromString(payload)
            strike_states_by_src.setdefault(src, set()).add(sa.state)
        elif short == "StoreLoadout":
            sl = ms_pb2.StoreLoadout.FromString(payload)
            for st in sl.stores:
                if (src == "uav-001" and st.id == "sta1") or (src == "uav-003" and st.id == "fpv1"):
                    loadout_counts_by_src.setdefault(src, []).append(int(st.count))

    strike_tx_by_src: dict[str, set[int]] = {}
    for src, sa in obs["strike_activities_tx"]:
        strike_tx_by_src.setdefault(src, set()).add(sa.state)

    assert {ms_pb2.STRIKE_STATE_LAUNCHED, ms_pb2.STRIKE_STATE_IMPACT} <= strike_tx_by_src.get("uav-001", set()), (
        strike_tx_by_src
    )
    assert {ms_pb2.STRIKE_STATE_LAUNCHED, ms_pb2.STRIKE_STATE_IMPACT} <= strike_tx_by_src.get("uav-003", set()), (
        strike_tx_by_src
    )
    assert ms_pb2.STRIKE_STATE_LAUNCHED in strike_states_by_src.get("uav-001", set()), strike_states_by_src
    assert ms_pb2.STRIKE_STATE_LAUNCHED in strike_states_by_src.get("uav-003", set()), strike_states_by_src

    kills_by_ent = {ent_id: frame for frame, ent_id, _cause in obs["events"]["kills"]}
    assert "tgt-001" in kills_by_ent, f"tgt-001 KillEvent 미관측: {obs['events']['kills']}"
    assert "tgt-003" in kills_by_ent, f"tgt-003 KillEvent 미관측: {obs['events']['kills']}"
    assert obs["last_frame"]["tgt-001"]["alive"] is False
    assert obs["last_frame"]["tgt-003"]["alive"] is False

    loadout_tx_by_src: dict[str, list[int]] = {}
    for src, sl in obs["loadouts_tx"]:
        for st in sl.stores:
            if (src == "uav-001" and st.id == "sta1") or (src == "uav-003" and st.id == "fpv1"):
                loadout_tx_by_src.setdefault(src, []).append(int(st.count))

    uav1_tx = loadout_tx_by_src.get("uav-001", [])
    uav3_tx = loadout_tx_by_src.get("uav-003", [])
    uav1_rx = loadout_counts_by_src.get("uav-001", [])
    uav3_rx = loadout_counts_by_src.get("uav-003", [])
    # StoreLoadout은 상태 변화 시 1회 송신되므로 tx/ms로 2→1 감소를 확정 검증하고,
    # rx/ms(gcs-01)에서도 Datalink 경유 StoreLoadout 수신 경로를 함께 검증한다(uav_default GE 단발 손실 내성).
    assert uav1_tx and uav1_tx[0] == 2 and uav1_tx[-1] == 1, (
        f"uav-001 StoreLoadout 송신 잔량 2->1 미관측: tx={uav1_tx}, rx={uav1_rx}"
    )
    assert uav3_tx and uav3_tx[0] == 2 and uav3_tx[-1] == 1, (
        f"uav-003 StoreLoadout 송신 잔량 2->1 미관측: tx={uav3_tx}, rx={uav3_rx}"
    )
    assert uav1_rx and uav3_rx, f"gcs-01 StoreLoadout 수신 경로 미관측: uav1_rx={uav1_rx}, uav3_rx={uav3_rx}"

    statuses_by_task: dict[str, list[tuple[int, str]]] = {}
    for gcs_id, _src, st in obs["task_status"]:
        if gcs_id == "gcs-01":
            statuses_by_task.setdefault(st.task_id, []).append((st.state, st.reason))
    assert any(st == S.COMMAND_STATE_COMPLETED for st, _ in statuses_by_task.get("s3-strike-agm", [])), statuses_by_task
    assert any(st == S.COMMAND_STATE_COMPLETED for st, _ in statuses_by_task.get("s3-strike-fpv", [])), statuses_by_task

    # 5) no_strike 구역 표적 tgt-002 타격 지시 → 교전 기준 REJECTED + 발사 0건 + tgt-002 생존 확인
    ns_states = statuses_by_task.get("s3-strike-nostrike", [])
    ns_rejects = [r for st, r in ns_states if st == S.COMMAND_STATE_REJECTED]
    assert ns_rejects, f"tgt-002 no_strike 타격이 REJECTED되지 않음: {ns_states}"
    assert any("no strike" in r.lower() for r in ns_rejects), f"예상 사유(no strike)와 다름: {ns_rejects}"
    assert not any(x[3] == "tgt-002" for x in launches), f"no_strike 표적 tgt-002에 발사 발생: {launches}"
    assert "tgt-002" not in kills_by_ent, f"no_strike 표적 tgt-002가 격파됨: {kills_by_ent}"
    assert obs["last_frame"]["tgt-002"]["alive"] is True, "no_strike 표적 tgt-002가 생존하지 않음"

    print(
        f"[TC-QA-234] frames={obs['last_frame_num']}, ext_MA_ApprovalRequest={len(ext_ap_reqs)}, "
        f"ext_MA_ApprovalRequestStatus={len(ext_ap_resps)}, "
        f"kill_tgt1={kills_by_ent['tgt-001']/50.0:.2f}s, kill_tgt3={kills_by_ent['tgt-003']/50.0:.2f}s, "
        f"loadout_uav1={uav1_tx[0]}->{uav1_tx[-1]}(rx={uav1_rx}), loadout_uav3={uav3_tx[0]}->{uav3_tx[-1]}(rx={uav3_rx}), "
        f"tgt2_reject={ns_rejects}, tgt2_alive={obs['last_frame']['tgt-002']['alive']}"
    )


# ---------------------------------------------------------------------------
# TC-QA-236: S5 리더 상실 → Raft 자동 리더 선출 → GCS 편대/항로 재구성
# ---------------------------------------------------------------------------

def test_tc_qa_236_s5_leader_loss_raft_reconfig(tmp_path: Path):
    """TC-QA-236: ops_s5_leader_loss.json + InjectFault(KILL) + Raft 선출 + GCS 재구성 풀스택 E2E."""
    _require_stack()

    def _kill_leader(ctrl: OpsController) -> None:
        ctrl.send_inject_fault(
            sim_pb2.InjectFault(entity_id="uav-001", fault=sim_pb2.FAULT_KIND_KILL, clear=False)
        )

    def _reconfig_formation(ctrl: OpsController) -> None:
        cmd = c2_pb2.FormationCommand(
            group_id="grp-3",
            members=["uav-002", "uav-003", "uav-004", "uav-005"],
            leader="uav-002",
            shape=c2_pb2.FORMATION_SHAPE_LINE,
            spacing_m=250.0,
        )
        ctrl.send_gcs_formation("gcs-01", cmd)

    def _assign_reconfig_route(ctrl: OpsController) -> None:
        cmd = c2_pb2.TaskCommand(task_id="s5-route-reconfig", assignees=["uav-002"])
        for lat, lon in ((37.45, 128.405), (37.50, 128.425)):
            wp = cmd.route.waypoints.add()
            wp.position.lat_deg = lat
            wp.position.lon_deg = lon
            wp.position.alt_m = 1500.0
            wp.speed_mps = 22.0
        ctrl.send_gcs_task("gcs-01", cmd)

    # 타임라인(50 Hz, 총 6000프레임 = 120 s):
    # - 0~15 s: 초기 리더 uav-001 s5-route 수행 + 5기 PeerStatus 교환
    # - 15 s (frame 750): InjectFault(uav-001, KILL) 주입
    # - ~18.4 s: leader_timeout_s(3.0 s) + stagger(0.35 s) 경과 → Raft 투표·새 리더(uav-002, term>=2) 선출
    # - 30 s (frame 1500): GCS FormationCommand 재지정 (생존 4기, 리더 uav-002)
    # - 32 s (frame 1600): GCS TaskCommand(s5-route-reconfig) 새 리더에게 부여
    # - 32~120 s: 생존 4기 새 편대 항로 추종·전진 확인
    obs = run_ops_stack(
        SCENARIOS / "ops_s5_leader_loss.json",
        tmp_path / "run",
        frames=6000,
        frame_stride=25,
        timeout_s=240.0,
        scheduled=[
            (750, _kill_leader),
            (1500, _reconfig_formation),
            (1600, _assign_reconfig_route),
        ],
    )
    assert obs["core_rc"] == 0, obs["logs"].get("core", "")[-1000:]

    # 1) 초기 리더 uav-001 s5-route EXECUTING 및 편대원 PeerStatus 교환 확인
    init_route_states = [
        st.state for gcs_id, src, st in obs["task_status"]
        if gcs_id == "gcs-01" and src == "uav-001" and st.task_id == "s5-route"
    ]
    assert S.COMMAND_STATE_EXECUTING in init_route_states, f"초기 리더 s5-route EXECUTING 미관측: {init_route_states}"

    peer_senders = {
        src for _ent, _iface, short, src, _pl in obs["swarm_rx"]
        if short == "PeerStatus"
    }
    assert {"uav-001", "uav-002", "uav-003", "uav-004", "uav-005"} <= peer_senders, (
        f"초기 5기 PeerStatus 송신자 부족: {peer_senders}"
    )

    # 2) InjectFault(uav-001, KILL) 이후 uav-001 두절(alive=False) 확인
    assert "uav-001" not in obs["last_frame"] or obs["last_frame"]["uav-001"]["alive"] is False, (
        f"uav-001 KILL 미반영: {obs['last_frame'].get('uav-001')}"
    )
    post_kill_frames = [fr for fr in obs["frames"] if fr["frame"] >= 800]
    assert post_kill_frames, "KILL 이후 프레임 표본 없음"
    assert all(
        ("uav-001" not in fr["entities"]) or (fr["entities"]["uav-001"]["alive"] is False)
        for fr in post_kill_frames
    ), "KILL 이후 uav-001이 다시 alive=True로 관측됨"

    # 3) Raft 투표(RaftVoteRequest/RaftVoteResponse/RaftAppendEntries/LeaderUpdate term>=2) + LEADER_CHANGED 알림 확인
    vote_reqs: list[p2p_pb2.RaftVoteRequest] = []
    vote_resps: list[p2p_pb2.RaftVoteResponse] = []
    append_entries: list[p2p_pb2.RaftAppendEntries] = []
    leader_updates: list[p2p_pb2.LeaderUpdate] = []
    for _ent, _iface, short, _src, payload in obs["swarm_rx"]:
        if short == "RaftVoteRequest":
            vote_reqs.append(p2p_pb2.RaftVoteRequest.FromString(payload))
        elif short == "RaftVoteResponse":
            vote_resps.append(p2p_pb2.RaftVoteResponse.FromString(payload))
        elif short == "RaftAppendEntries":
            append_entries.append(p2p_pb2.RaftAppendEntries.FromString(payload))
        elif short == "LeaderUpdate":
            leader_updates.append(p2p_pb2.LeaderUpdate.FromString(payload))

    assert len(vote_reqs) > 0, "RaftVoteRequest 미관측"
    assert any(r.vote_granted and r.term >= 2 for r in vote_resps), f"유효 RaftVoteResponse(term>=2) 미관측: {vote_resps[:5]}"
    elected_ae = [ae for ae in append_entries if ae.term >= 2 and ae.leader in ("uav-002", "uav-003", "uav-004", "uav-005")]
    elected_lu = [lu for lu in leader_updates if lu.term >= 2 and lu.leader in ("uav-002", "uav-003", "uav-004", "uav-005")]
    assert elected_ae, f"term>=2 RaftAppendEntries 미관측: {[(a.leader, a.term) for a in append_entries]}"
    assert elected_lu, f"term>=2 LeaderUpdate 미관측: {[(l.leader, l.term) for l in leader_updates]}"
    elected_leader = elected_lu[0].leader
    elected_term = elected_lu[0].term
    assert elected_leader == "uav-002", f"결정론적 1순위 후보 uav-002 대신 {elected_leader} 선출됨"

    leader_notifs = [
        (src, nt)
        for gcs_id, src, nt in obs["notifications"]
        if gcs_id == "gcs-01" and nt.kind == c2_pb2.NOTIFICATION_KIND_LEADER_CHANGED
    ]
    assert leader_notifs, f"SystemNotification(LEADER_CHANGED) 미관측: {obs['notifications']}"
    assert any(src == elected_leader for src, _nt in leader_notifs), leader_notifs

    # 4) GCS FormationCommand + TaskCommand(s5-route-reconfig) 재지정 후 생존 4기 항로 추종·지속 확인
    reconfig_states = [
        (st.state, st.reason)
        for gcs_id, src, st in obs["task_status"]
        if gcs_id == "gcs-01" and src == "uav-002" and st.task_id == "s5-route-reconfig"
    ]
    assert any(st == S.COMMAND_STATE_ACCEPTED for st, _ in reconfig_states), f"s5-route-reconfig ACCEPTED 미관측: {reconfig_states}"
    assert any(st == S.COMMAND_STATE_EXECUTING for st, _ in reconfig_states), f"s5-route-reconfig EXECUTING 미관측: {reconfig_states}"
    assert not any(st in (S.COMMAND_STATE_REJECTED, S.COMMAND_STATE_FAILED) for st, _ in reconfig_states), reconfig_states

    survivors = ("uav-002", "uav-003", "uav-004", "uav-005")
    for uid in survivors:
        assert obs["last_frame"][uid]["alive"] is True, f"생존 편대원 {uid} 이상 종료"

    snap_start = min(obs["frames"], key=lambda fr: abs(fr["frame"] - 1600))
    snap_end = obs["frames"][-1]
    advances: dict[str, float] = {}
    for uid in survivors:
        adv_m = (snap_end["entities"][uid]["lat"] - snap_start["entities"][uid]["lat"]) * M_LAT
        advances[uid] = round(adv_m, 1)
        assert adv_m > 1100.0, f"{uid} 재구성 항로 북진 부족: {adv_m:.1f} m"

    # LINE(spacing 250 m, 4기 최대 슬롯 거리 500 m) 편대 응집도 확인
    ldr_end = snap_end["entities"]["uav-002"]
    follower_dists: dict[str, float] = {}
    for uid in ("uav-003", "uav-004", "uav-005"):
        fe = snap_end["entities"][uid]
        d = _dist_m(ldr_end["lat"], ldr_end["lon"], fe["lat"], fe["lon"])
        follower_dists[uid] = round(d, 1)
        assert d < 900.0, f"추종기 {uid}가 새 리더 uav-002에서 이탈함: {d:.1f} m"

    print(
        f"[TC-QA-236] frames={obs['last_frame_num']}, elected={elected_leader}(term={elected_term}), "
        f"vote_reqs={len(vote_reqs)}, vote_resps={len(vote_resps)}, leader_notifs={len(leader_notifs)}, "
        f"reconfig_advance_m={advances}, final_leader_dist_m={follower_dists}"
    )

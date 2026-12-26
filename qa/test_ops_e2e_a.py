"""Wave 2 그룹 A — 운용 시나리오 S1 · S2 · S4 풀스택 E2E 시험 (TC-QA-232, TC-QA-233, TC-QA-235).

실제 프로세스(`swarm_core` + `swarm_datalink` + `swarm_agent`, `lockstep --rate 0`)와
공용 하네스(`qa/ops_e2e_harness.py`)를 사용해 다음 3개 운용 시나리오를 검증한다:
- TC-QA-232: S1 (`ops_s1_recon.json`) + 합성 능선 DEM (`--terrain-dem`) 정찰·센서 자동 지향·LOS 차폐·COP 공유
- TC-QA-233: S2 (`ops_s2_jam_infil.json`) 아군 재밍 전개·소유기 수신 면제(DEC-107)·적 재밍 구역 침투·GCS 재밍 취소
- TC-QA-235: S4 (`ops_s4_lost_link.json`) `InjectFault(GCS_LINK_CUT)` + 짧은 재수신 히스테리시스·링크 상실 정책 3종 비교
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
    write_ridge_dem,
    zenoh_loopback_ok,
)
from swarm.v1 import c2_pb2, common_pb2, link_pb2, p2p_pb2, sim_pb2  # noqa: E402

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
# TC-QA-232: S1 편대 정찰 + 합성 능선 DEM 차폐 + ReconAction 센서 자동 지향
# ---------------------------------------------------------------------------

def test_tc_qa_232_s1_recon_dem_shielding(tmp_path: Path):
    """TC-QA-232: ops_s1_recon.json + 합성 능선 DEM 풀스택 E2E."""
    _require_stack()

    # WP2(37.416, 128.418, 1500 m) 정찰 궤적과 tgt-003(37.416, 128.433, 320 m) 사이에
    # 남북 방향 2200 m 가우스 능선(128.430)을 배치한다. tgt-001(128.404)·tgt-002(128.417)는 완전 개활(지형 0 m).
    dem_path = write_ridge_dem(
        tmp_path / "s1_ridge.json",
        lat0_deg=37.34,
        lon0_deg=128.36,
        rows=301,
        cols=301,
        dlat_deg=0.0004,
        dlon_deg=0.0004,
        ridge_lat=37.416,
        ridge_lon=128.430,
        height_m=2200.0,
        sigma_across_m=110.0,
        sigma_along_m=4000.0,
        axis_deg=0.0,
    )

    obs = run_ops_stack(
        SCENARIOS / "ops_s1_recon.json",
        tmp_path / "run",
        frames=55000,
        terrain_dem=dem_path,
        frame_stride=25,
        timeout_s=480.0,
    )
    assert obs["core_rc"] == 0, obs["logs"].get("core", "")[-1000:]

    # 1) uav-001 LeaderUpdate 발행 + 편대원(uav-001~004) PeerStatus 교환
    leader_updates = [
        (ent, src) for ent, _iface, short, src, _pl in obs["swarm_rx"]
        if short == "LeaderUpdate" and src == "uav-001"
    ]
    assert leader_updates, "uav-001 LeaderUpdate 미관측"
    peer_senders = {
        src for _ent, _iface, short, src, _pl in obs["swarm_rx"]
        if short == "PeerStatus"
    }
    assert {"uav-001", "uav-002", "uav-003", "uav-004"} <= peer_senders, f"PeerStatus 송신자 부족: {peer_senders}"

    # 2) ReconAction 구간 SensorCommand(enable=True, geo_point) 발행 및 구간 이탈 시 해제 (IMP-AGT-079)
    uav1_sensor = [cmd for ent, cmd in obs["onboard"]["sensor_cmds"] if ent == "uav-001"]
    enabled_cmds = [c for c in uav1_sensor if c.enable and c.pointing.WhichOneof("target") == "geo_point"]
    disabled_cmds = [c for c in uav1_sensor if not c.enable]
    assert len(enabled_cmds) >= 2, f"ReconAction 2개 구간 SensorCommand(enable=True, geo_point) 부족: {len(enabled_cmds)}"
    assert len(disabled_cmds) >= 2, f"ReconAction 구간 이탈 SensorCommand(enable=False) 부족: {len(disabled_cmds)}"

    # 3) 개활 표적(tgt-001, tgt-002) 탐지 및 P2P TrackShare(gcs-01 + 편대원 도달)
    detected_targets = {det.target_id for _ent, det in obs["onboard"]["detections"]}
    assert "tgt-001" in detected_targets, f"tgt-001 미탐지: {detected_targets}"
    assert "tgt-002" in detected_targets, f"tgt-002 미탐지: {detected_targets}"

    ts_gcs_targets: set[str] = set()
    ts_peer_targets: set[str] = set()
    for ent, _iface, short, _src, payload in obs["swarm_rx"]:
        if short == "TrackShare":
            ts = p2p_pb2.TrackShare.FromString(payload)
            if ent == "gcs-01":
                ts_gcs_targets.add(ts.target_id)
            elif ent in ("uav-001", "uav-002", "uav-003", "uav-004"):
                ts_peer_targets.add(ts.target_id)
    assert {"tgt-001", "tgt-002"} <= ts_gcs_targets, f"gcs-01 TrackShare 부족: {ts_gcs_targets}"
    assert {"tgt-001", "tgt-002"} <= ts_peer_targets, f"편대원 TrackShare 부족: {ts_peer_targets}"

    # 4) 능선 차폐 표적(tgt-003) 탐지 0건
    tgt3_dets = [det for _ent, det in obs["onboard"]["detections"] if det.target_id == "tgt-003"]
    assert len(tgt3_dets) == 0, f"능선 차폐 표적 tgt-003이 {len(tgt3_dets)}건 탐지됨"
    assert "tgt-003" not in ts_gcs_targets and "tgt-003" not in ts_peer_targets

    # 5) s1-route-recon · s1-rtb 모두 COMPLETED, REJECTED/FAILED 0건
    statuses_by_task: dict[str, list[int]] = {}
    bad_states: list[tuple[str, str, int, str]] = []
    for gcs_id, src, st in obs["task_status"]:
        if gcs_id != "gcs-01":
            continue
        statuses_by_task.setdefault(st.task_id, []).append(st.state)
        if st.state in (S.COMMAND_STATE_REJECTED, S.COMMAND_STATE_FAILED):
            bad_states.append((src, st.task_id, st.state, st.reason))
    assert not bad_states, f"REJECTED/FAILED 발생: {bad_states}"
    assert S.COMMAND_STATE_COMPLETED in statuses_by_task.get("s1-route-recon", []), statuses_by_task
    assert S.COMMAND_STATE_COMPLETED in statuses_by_task.get("s1-rtb", []), statuses_by_task
    print(
        f"[TC-QA-232] frames={obs['last_frame_num']}, leader_updates={len(leader_updates)}, "
        f"sensor_on={len(enabled_cmds)}/off={len(disabled_cmds)}, "
        f"dets={len(obs['onboard']['detections'])}(tgt3={len(tgt3_dets)}), "
        f"track_share_gcs={sorted(ts_gcs_targets)}, track_share_peer={sorted(ts_peer_targets)}"
    )


# ---------------------------------------------------------------------------
# TC-QA-233: S2 아군 재밍 전개·소유기 수신 면제(DEC-107)·적 재밍 통과 침투·취소
# ---------------------------------------------------------------------------

def test_tc_qa_233_s2_jam_infil(tmp_path: Path):
    """TC-QA-233: ops_s2_jam_infil.json 풀스택 E2E."""
    _require_stack()

    # jam-site-01(37.43, 128.435, site_generic 반경 3000 m)과 s2-jam-task 선회 중심(37.45, 128.47, 반경 1200 m)
    # 간 거리는 3810 m이므로, uav-005가 선회 북동쪽 호(jam-site-01에서 > 3500 m, 적 재밍 밖 + 자기 재밍 중)에
    # 있을 때 GCS cancel을 송신해 DEC-107(재머 소유기 수신 면제)을 정밀 검증한다.
    jam_site_lat, jam_site_lon = 37.43, 128.435
    cancel_sent = [False]

    def _on_frame(fnum: int, tf, ctrl: OpsController) -> None:
        if cancel_sent[0] or fnum < 16000:  # 최소 320 s (재밍 충분히 유지 후)
            return
        for e in tf.entities:
            if e.id == "uav-005":
                p = e.kinematics.position
                if _dist_m(p.lat_deg, p.lon_deg, jam_site_lat, jam_site_lon) > 3500.0:
                    cancel_sent[0] = True
                    ctrl.send_gcs_task(
                        "gcs-01",
                        c2_pb2.TaskCommand(task_id="s2-jam-task", assignees=["uav-005"], cancel=True),
                    )
                break

    obs = run_ops_stack(
        SCENARIOS / "ops_s2_jam_infil.json",
        tmp_path / "run",
        frames=36000,
        frame_stride=25,
        timeout_s=480.0,
        on_frame=_on_frame,
    )
    assert obs["core_rc"] == 0, obs["logs"].get("core", "")[-1000:]
    assert cancel_sent[0], "uav-005가 적 재밍 반경 밖에서 cancel 조건에 도달하지 못함"

    statuses_by_task: dict[str, list[int]] = {}
    for gcs_id, _src, st in obs["task_status"]:
        if gcs_id == "gcs-01":
            statuses_by_task.setdefault(st.task_id, []).append(st.state)

    # 1) uav-005: s2-jam-deploy 완료 → JammerCommand(enable=True) → s2-jam-task EXECUTING + 소유기 수신 면제(DEC-107)
    assert S.COMMAND_STATE_COMPLETED in statuses_by_task.get("s2-jam-deploy", []), statuses_by_task
    assert S.COMMAND_STATE_EXECUTING in statuses_by_task.get("s2-jam-task", []), statuses_by_task

    uav5_jams = [cmd for ent, cmd in obs["onboard"]["jammer_cmds"] if ent == "uav-005"]
    assert any(c.enable for c in uav5_jams), f"uav-005 JammerCommand(enable=True) 미관측: {uav5_jams}"

    # 자기 재밍 활성 구간(s2-jam-task EXECUTING ~ CANCELLED) 중 적 재밍 기지 반경 밖(> 3200 m)에서
    # uav-005 수신이 정상 DELIVERED되고 자기 재머로 인한 JAMMED 드롭이 0건(DEC-107)임을 검증
    jam_exec_us = min(
        st.header.sim_time_us
        for gcs_id, _src, st in obs["task_status"]
        if gcs_id == "gcs-01" and st.task_id == "s2-jam-task" and st.state == S.COMMAND_STATE_EXECUTING
    )
    jam_cancel_us = min(
        st.header.sim_time_us
        for gcs_id, _src, st in obs["task_status"]
        if gcs_id == "gcs-01" and st.task_id == "s2-jam-task" and st.state == S.COMMAND_STATE_CANCELLED
    )

    def _uav5_outside_enemy_jam(sim_us: int) -> bool:
        if not obs["frames"]:
            return False
        snap = min(obs["frames"], key=lambda fr: abs(fr["sim_time_us"] - sim_us))
        e = snap["entities"]["uav-005"]
        return _dist_m(e["lat"], e["lon"], jam_site_lat, jam_site_lon) > 3200.0

    uav5_rx_own_jam_delivered = [
        lo for lo in obs["link_outcomes"]
        if lo["dst"] == "uav-005"
        and jam_exec_us <= lo["sim_time_us"] <= jam_cancel_us
        and lo["outcome"] == link_pb2.LINK_OUTCOME_KIND_DELIVERED
        and _uav5_outside_enemy_jam(lo["sim_time_us"])
    ]
    uav5_rx_own_jam_dropped = [
        lo for lo in obs["link_outcomes"]
        if lo["dst"] == "uav-005"
        and jam_exec_us <= lo["sim_time_us"] <= jam_cancel_us
        and lo["outcome"] == link_pb2.LINK_OUTCOME_KIND_DROPPED
        and lo["reason"] == link_pb2.DROP_REASON_JAMMED
        and _uav5_outside_enemy_jam(lo["sim_time_us"])
    ]
    assert len(uav5_rx_own_jam_delivered) > 0, "자기 재밍 중 uav-005 정상 수신(DELIVERED) 미관측"
    assert len(uav5_rx_own_jam_dropped) == 0, (
        f"DEC-107 위반: 적 재밍 밖 자기 재밍 중 uav-005 수신이 JAMMED 드롭됨 ({len(uav5_rx_own_jam_dropped)}건)"
    )

    # 2) 침투 편대 grp-2: 적 재밍 기지(jam-site-01) 구역 통과 시 DROP_REASON_JAMMED 관측 후에도 s2-infil-route COMPLETED
    grp2_members = {"uav-001", "uav-002", "uav-003", "uav-004"}
    grp2_jammed = [
        lo for lo in obs["link_outcomes"]
        if (lo["src"] in grp2_members or lo["dst"] in grp2_members)
        and lo["outcome"] == link_pb2.LINK_OUTCOME_KIND_DROPPED
        and lo["reason"] == link_pb2.DROP_REASON_JAMMED
    ]
    assert len(grp2_jammed) > 0, "grp-2 침투 구간에서 DROP_REASON_JAMMED가 관측되지 않음"
    assert S.COMMAND_STATE_COMPLETED in statuses_by_task.get("s2-infil-route", []), statuses_by_task

    # 3) GCS cancel 송신 후 uav-005 JammerCommand(enable=False) + s2-jam-task CANCELLED
    assert any(not c.enable for c in uav5_jams), f"uav-005 JammerCommand(enable=False) 미관측: {uav5_jams}"
    assert S.COMMAND_STATE_CANCELLED in statuses_by_task.get("s2-jam-task", []), statuses_by_task
    print(
        f"[TC-QA-233] frames={obs['last_frame_num']}, jam_exec_s={jam_exec_us*1e-6:.1f}, "
        f"jam_cancel_s={jam_cancel_us*1e-6:.1f}, uav5_own_jam_rx_delivered={len(uav5_rx_own_jam_delivered)}, "
        f"uav5_own_jam_rx_dropped={len(uav5_rx_own_jam_dropped)}, grp2_jammed_drops={len(grp2_jammed)}"
    )


# ---------------------------------------------------------------------------
# TC-QA-235: S4 GCS 링크 상실 정책 3종 + 짧은 재수신 히스테리시스 검증
# ---------------------------------------------------------------------------

def test_tc_qa_235_s4_lost_link_policies(tmp_path: Path):
    """TC-QA-235: ops_s4_lost_link.json + InjectFault(GCS_LINK_CUT) 동적 주입 풀스택 E2E."""
    _require_stack()

    def _cut_gcs(ctrl: OpsController) -> None:
        ctrl.send_inject_fault(
            sim_pb2.InjectFault(entity_id="gcs-01", fault=sim_pb2.FAULT_KIND_GCS_LINK_CUT, clear=False)
        )

    def _clear_gcs(ctrl: OpsController) -> None:
        ctrl.send_inject_fault(
            sim_pb2.InjectFault(entity_id="gcs-01", fault=sim_pb2.FAULT_KIND_GCS_LINK_CUT, clear=True)
        )

    def _send_new_uav1_task(ctrl: OpsController) -> None:
        cmd = c2_pb2.TaskCommand(task_id="s4-new-move", assignees=["uav-001"])
        cmd.move_to.destination.lat_deg = 37.42
        cmd.move_to.destination.lon_deg = 128.39
        cmd.move_to.destination.alt_m = 1500.0
        cmd.move_to.speed_mps = 22.0
        ctrl.send_gcs_task("gcs-01", cmd)

    # 타임라인(50 Hz):
    # - frame 500 (10 s): GCS_LINK_CUT 주입 → ~15 s 상실 판정
    # - frame 1750 (35 s): 짧은 해제(1.5 s < hold_s=5.0 s)
    # - frame 1825 (36.5 s): GCS_LINK_CUT 재차단 (히스테리시스 내 미복구 검증)
    # - frame 2750 (55 s): 완전 해제 → ~60 s 복구 확정
    # - frame 4500 (90 s): uav-001에게 새 TaskCommand(s4-new-move) 송신
    obs = run_ops_stack(
        SCENARIOS / "ops_s4_lost_link.json",
        tmp_path / "run",
        frames=6500,
        frame_stride=25,
        timeout_s=180.0,
        scheduled=[
            (500, _cut_gcs),
            (1750, _clear_gcs),
            (1825, _cut_gcs),
            (2750, _clear_gcs),
            (4500, _send_new_uav1_task),
        ],
    )
    assert obs["core_rc"] == 0, obs["logs"].get("core", "")[-1000:]

    def _pos_at(entity: str, target_frame: int) -> tuple[float, float]:
        snap = min(obs["frames"], key=lambda fr: abs(fr["frame"] - target_frame))
        e = snap["entities"][entity]
        return e["lat"], e["lon"]

    # 1) uav-002 (RESUME_ON_RECOVERY): LINK_LOST(기체 tx) → (짧은 재수신 미복구) → LINK_RECOVERED(gcs rx) + 항로 자동 재개
    uav2_tx_notifs = [
        (nt.header.sim_time_us * 1e-6, nt.kind)
        for src, nt in obs["notifications_tx"]
        if src == "uav-002"
    ]
    uav2_rx_notifs = [
        (nt.header.sim_time_us * 1e-6, nt.kind)
        for gcs_id, src, nt in obs["notifications"]
        if gcs_id == "gcs-01" and src == "uav-002"
    ]
    uav2_lost_t = [t for t, k in uav2_tx_notifs if k == c2_pb2.NOTIFICATION_KIND_LINK_LOST]
    uav2_rec_t = [t for t, k in uav2_rx_notifs if k == c2_pb2.NOTIFICATION_KIND_LINK_RECOVERED]
    assert len(uav2_lost_t) >= 1, f"uav-002 LINK_LOST 송신 미관측: {uav2_tx_notifs}"
    assert len(uav2_rec_t) >= 1, f"uav-002 LINK_RECOVERED 수신 미관측: {uav2_rx_notifs}"
    # 히스테리시스 검증: 35~36.5 s 짧은 재수신 구간(55 s 완전 해제 전)에는 LINK_RECOVERED가 나오면 안 됨
    assert all(t >= 58.0 for t in uav2_rec_t), f"짧은 재수신 중 조기 복구 발생: {uav2_rec_t}"

    # 완전 복구(60 s) 후 uav-002가 다시 북쪽 항로(37.41 → 37.44)로 충분히 이동했는지 확인
    uav2_lat_60, _ = _pos_at("uav-002", 3000)
    uav2_lat_115, _ = _pos_at("uav-002", 5750)
    assert uav2_lat_115 > uav2_lat_60 + 0.004, f"uav-002 복구 후 항로 미재개: lat {uav2_lat_60:.5f} -> {uav2_lat_115:.5f}"

    # 2) uav-001 (HOLD_UNTIL_COMMAND): 복구 후(60~90 s)에도 선회 유지 → 90 s 새 명령 수신 후 수락·이탈
    uav1_tx_notifs = [
        (nt.header.sim_time_us * 1e-6, nt.kind)
        for src, nt in obs["notifications_tx"]
        if src == "uav-001"
    ]
    assert any(k == c2_pb2.NOTIFICATION_KIND_LINK_LOST for _t, k in uav1_tx_notifs), (
        f"uav-001 LINK_LOST 송신 미관측: {uav1_tx_notifs}"
    )

    # 65~88 s 동안 uav-001은 상실 선회(HOLD_UNTIL_COMMAND)에 머물러 북쪽 목적지(37.42)로 이동하지 않음
    uav1_lat_65, uav1_lon_65 = _pos_at("uav-001", 3250)
    uav1_lat_88, uav1_lon_88 = _pos_at("uav-001", 4400)
    assert _dist_m(uav1_lat_65, uav1_lon_65, uav1_lat_88, uav1_lon_88) < 1200.0
    assert uav1_lat_88 < 37.402, f"uav-001이 새 명령 전 선회를 이탈함: lat={uav1_lat_88:.5f}"

    # 90 s 새 TaskCommand(s4-new-move) 수신 후 수락·수행 및 북쪽 이동 확인
    new_task_states = [
        st.state for gcs_id, src, st in obs["task_status"]
        if gcs_id == "gcs-01" and src == "uav-001" and st.task_id == "s4-new-move"
    ]
    assert S.COMMAND_STATE_ACCEPTED in new_task_states or S.COMMAND_STATE_EXECUTING in new_task_states, (
        f"uav-001 새 명령 미수락: {new_task_states}"
    )
    uav1_lat_128, _ = _pos_at("uav-001", 6400)
    assert uav1_lat_128 > uav1_lat_88 + 0.004, f"uav-001 새 명령 후 선회 미해제: {uav1_lat_88:.5f} -> {uav1_lat_128:.5f}"

    # 3) uav-003 (CONTINUE): 링크 차단 구간(15~55 s, frame 750~2750)에도 정지·선회 없이 북쪽 항로 지속
    uav3_lat_15, _ = _pos_at("uav-003", 750)
    uav3_lat_55, _ = _pos_at("uav-003", 2750)
    advance_m = (uav3_lat_55 - uav3_lat_15) * M_LAT
    assert advance_m > 600.0, f"uav-003(CONTINUE) 링크 차단 중 항로 비행 중단: 전진 {advance_m:.1f} m"
    print(
        f"[TC-QA-235] frames={obs['last_frame_num']}, uav2_lost_t={[round(t,1) for t in uav2_lost_t]}, "
        f"uav2_rec_t={[round(t,1) for t in uav2_rec_t]}, uav1_tx_notifs={len(uav1_tx_notifs)}, "
        f"uav3_cut_advance_m={advance_m:.1f}"
    )

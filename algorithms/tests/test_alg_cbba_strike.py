"""TC-AGT-192: CBBA 분산 다중 라운드 번들 경매 MA cbba_strike 검증 (IMP-AGT-084, DEC-013, DEC-106, DEC-117)."""

from __future__ import annotations

from pathlib import Path

from swarm.v1 import c2_pb2, entity_pb2, link_pb2, ms_pb2
from swarm_agent.plugins import PluginRegistry
from swarm_agent.testing import Harness, make_scenario
from swarm_api import keys, protobuf_encoding
from swarm_api.geo import offset_geo
from swarm_algorithms.cbba_strike import CbbaStrike

GCS = "gcs-01"


def _registry() -> PluginRegistry:
    return PluginRegistry(extra_ma={"cbba_strike": CbbaStrike})


def _send_detection(
    h: Harness,
    uav_id: str,
    target_id: str,
    lat: float,
    lon: float,
    alt: float = 0.0,
    kind: int = entity_pb2.ENTITY_KIND_GROUND_TARGET,
    side: int = entity_pb2.SIDE_RED,
) -> None:
    det = ms_pb2.Detection(payload_id="cam0", target_id=target_id, kind=kind, side=side)
    det.header.source = uav_id
    det.header.frame = h.core.frame
    det.header.sim_time_us = h.core.frame * h.core.dt_us
    det.position.lat_deg = lat
    det.position.lon_deg = lon
    det.position.alt_m = alt
    h.bus.put(keys.onboard(uav_id, "Detection"), det.SerializeToString(), protobuf_encoding("swarm.v1.Detection"))


def _send_c2(h: Harness, dst: str, msg) -> None:
    env = link_pb2.LinkEnvelope(
        dst=[dst],
        iface=0,
        msg_type=msg.DESCRIPTOR.full_name,
        payload=msg.SerializeToString(),
    )
    env.header.source = GCS
    env.header.frame = h.core.frame
    env.header.sim_time_us = h.core.frame * h.core.dt_us
    env.rx_time_us = h.core.frame * h.core.dt_us
    h.bus.put(
        keys.rx(dst, keys.Iface.C2, msg.DESCRIPTOR.name),
        env.SerializeToString(),
        protobuf_encoding("swarm.v1.LinkEnvelope"),
    )


def _setup_4uav_6tgt(
    drop=None,
    ma_params: dict | None = None,
) -> tuple[Harness, list[tuple[str, float, float]]]:
    params = {
        "max_bundle": 3,
        "discount": 0.99,
        "cbba_hz": 10.0,
        "peer_hz": 10.0,
        "track_share_hz": 10.0,
        "settle_rounds": 4,
        "strike_range_m": 4000.0,
    }
    if ma_params:
        params.update(ma_params)
    sc = make_scenario(4, "cbba_strike", params)
    uav_offsets = [(0.0, -600.0), (0.0, -200.0), (0.0, 200.0), (0.0, 600.0)]
    for i, (dn, de) in enumerate(uav_offsets, start=1):
        u = sc.entities[i]
        lat, lon = offset_geo(37.5, 127.0, dn, de)
        u.initial.position.lat_deg, u.initial.position.lon_deg, u.initial.position.alt_m = float(lat), float(lon), 600.0
        u.payloads.add(id="cam0", type="camera", profile="eo_wide", count=0)
        u.payloads.add(id="sta1", type="agm_short", profile="agm_generic", count=3)

    h = Harness(sc, registry=_registry(), drop=drop)
    tgt_offsets = [
        (1200.0, -700.0),
        (1500.0, -450.0),
        (1200.0, -150.0),
        (1400.0, 150.0),
        (1200.0, 450.0),
        (1500.0, 700.0),
    ]
    targets = []
    for j, (dn, de) in enumerate(tgt_offsets, start=1):
        lat, lon = offset_geo(37.5, 127.0, dn, de)
        targets.append((f"tgt-{j:02d}", float(lat), float(lon)))
    return h, targets


def test_tc_agt_192_a_multi_agent_multi_target_zero_duplicates():
    """(a) 다기체(4기)+다표적(6개) 다중 라운드 번들 경매 중복 할당 0건 및 전원 번들 합의."""
    h, targets = _setup_4uav_6tgt()
    try:
        for uid in ("uav-001", "uav-002", "uav-003", "uav-004"):
            for tid, lat, lon in targets:
                _send_detection(h, uid, tid, lat, lon)
        h.core.step(120)

        bundles = {uid: list(h.rt.vehicles[uid].ma.cbba.bundle) for uid in ("uav-001", "uav-002", "uav-003", "uav-004")}
        all_assigned = [t for b in bundles.values() for t in b]
        assert len(all_assigned) == len(set(all_assigned)), f"duplicate bundle assignment: {bundles}"
        assert set(all_assigned) == {t[0] for t in targets}
        # 모든 기체의 승자 맵 z가 일치
        z0 = h.rt.vehicles["uav-001"].ma.cbba.z
        for uid in ("uav-002", "uav-003", "uav-004"):
            assert h.rt.vehicles[uid].ma.cbba.z == z0
    finally:
        h.rt.close()


def test_tc_agt_192_b_ring_partial_connectivity_consensus():
    """(b) 링(부분 연결) 토폴로지에서 다중 홉 CBBA 합의 수렴 및 중복 0건."""
    ring_edges = {
        ("uav-001", "uav-002"), ("uav-002", "uav-001"),
        ("uav-002", "uav-003"), ("uav-003", "uav-002"),
        ("uav-003", "uav-004"), ("uav-004", "uav-003"),
        ("uav-004", "uav-001"), ("uav-001", "uav-004"),
    }

    def drop_non_ring(iface: str, src: str, dst: str) -> bool:
        if iface == "p2p" and src.startswith("uav-") and dst.startswith("uav-"):
            return (src, dst) not in ring_edges
        return False

    h, targets = _setup_4uav_6tgt(drop=drop_non_ring)
    try:
        for uid in ("uav-001", "uav-002", "uav-003", "uav-004"):
            for tid, lat, lon in targets:
                _send_detection(h, uid, tid, lat, lon)
        h.core.step(180)

        assert h.datalink.dropped > 0, "expected non-ring P2P packets to be dropped"
        bundles = {uid: list(h.rt.vehicles[uid].ma.cbba.bundle) for uid in ("uav-001", "uav-002", "uav-003", "uav-004")}
        all_assigned = [t for b in bundles.values() for t in b]
        assert len(all_assigned) == len(set(all_assigned)), f"ring duplicates: {bundles}"
        assert set(all_assigned) == {t[0] for t in targets}
        z0 = h.rt.vehicles["uav-001"].ma.cbba.z
        for uid in ("uav-002", "uav-003", "uav-004"):
            assert h.rt.vehicles[uid].ma.cbba.z == z0
    finally:
        h.rt.close()


def test_tc_agt_192_c_link_partition_and_recovery_reconsensus():
    """(c) 링크 단절(2분할) → 링크 복구 후 재합의로 중복 할당 0건 해소."""
    partitioned = {"cut": True}
    left = {"uav-001", "uav-002"}
    right = {"uav-003", "uav-004"}

    def drop_partition(iface: str, src: str, dst: str) -> bool:
        if partitioned["cut"] and iface == "p2p":
            if (src in left and dst in right) or (src in right and dst in left):
                return True
        return False

    h, targets = _setup_4uav_6tgt(drop=drop_partition, ma_params={"settle_rounds": 15})
    try:
        for uid in ("uav-001", "uav-002", "uav-003", "uav-004"):
            for tid, lat, lon in targets:
                _send_detection(h, uid, tid, lat, lon)
        # 1) 단절 구간: 양측 컴포넌트가 독립 입찰 → 중복 발생
        h.core.step(50)
        cut_all = [t for uid in ("uav-001", "uav-002", "uav-003", "uav-004") for t in h.rt.vehicles[uid].ma.cbba.bundle]
        assert len(cut_all) > len(set(cut_all)), "expected duplicates while partitioned"

        # 2) 링크 복구 → 재합의 수렴, 중복 0건
        partitioned["cut"] = False
        h.core.step(120)
        rec_bundles = {uid: list(h.rt.vehicles[uid].ma.cbba.bundle) for uid in ("uav-001", "uav-002", "uav-003", "uav-004")}
        rec_all = [t for b in rec_bundles.values() for t in b]
        assert len(rec_all) == len(set(rec_all)), f"duplicates persisted after recovery: {rec_bundles}"
        assert set(rec_all) == {t[0] for t in targets}
    finally:
        h.rt.close()


def test_tc_agt_192_d_dynamic_targets_and_weapon_role_compatibility():
    """(d) 동적 표적 추가 및 역할/무장 호환성(aam_short 공중표적 vs agm_short 지상표적)."""
    sc = make_scenario(2, "cbba_strike", {
        "cbba_hz": 10.0,
        "peer_hz": 10.0,
        "track_share_hz": 10.0,
        "settle_rounds": 3,
        "strike_range_m": 4000.0,
    })
    u_air, u_gnd = sc.entities[1], sc.entities[2]
    for u in (u_air, u_gnd):
        u.initial.position.lat_deg, u.initial.position.lon_deg, u.initial.position.alt_m = 37.5, 127.0, 1000.0
        u.payloads.add(id="cam0", type="camera", profile="eo_wide", count=0)
    u_air.payloads.add(id="sta_aam", type="aam_short", profile="aam_generic", count=2)
    u_gnd.payloads.add(id="sta_agm", type="agm_short", profile="agm_generic", count=2)

    h = Harness(sc, registry=_registry())
    try:
        # 1) 초기 표적: 공중 1 + 지상 1
        p1 = offset_geo(37.5, 127.0, 1200.0, -200.0)
        p2 = offset_geo(37.5, 127.0, 1200.0, 200.0)
        for uid in ("uav-001", "uav-002"):
            _send_detection(h, uid, "tgt-air-1", float(p1[0]), float(p1[1]), alt=1000.0,
                            kind=entity_pb2.ENTITY_KIND_AIR_TARGET)
            _send_detection(h, uid, "tgt-gnd-1", float(p2[0]), float(p2[1]), alt=0.0,
                            kind=entity_pb2.ENTITY_KIND_GROUND_TARGET)
        h.core.step(60)
        assert h.rt.vehicles["uav-001"].ma.cbba.bundle == ["tgt-air-1"]
        assert h.rt.vehicles["uav-002"].ma.cbba.bundle == ["tgt-gnd-1"]

        # 2) 동적 표적 추가: 공중 1 + 지상 1
        p3 = offset_geo(37.5, 127.0, 1800.0, -200.0)
        p4 = offset_geo(37.5, 127.0, 1800.0, 200.0)
        for uid in ("uav-001", "uav-002"):
            _send_detection(h, uid, "tgt-air-2", float(p3[0]), float(p3[1]), alt=1000.0,
                            kind=entity_pb2.ENTITY_KIND_AIR_TARGET)
            _send_detection(h, uid, "tgt-gnd-2", float(p4[0]), float(p4[1]), alt=0.0,
                            kind=entity_pb2.ENTITY_KIND_GROUND_TARGET)
        h.core.step(60)
        assert set(h.rt.vehicles["uav-001"].ma.cbba.bundle) == {"tgt-air-1", "tgt-air-2"}
        assert set(h.rt.vehicles["uav-002"].ma.cbba.bundle) == {"tgt-gnd-1", "tgt-gnd-2"}
    finally:
        h.rt.close()


def test_tc_agt_192_e_respects_no_strike_and_require_approval():
    """(e) no_strike 금지 구역 제외 및 require_approval=True 승인 대기 준수."""
    sc = make_scenario(1, "cbba_strike", {
        "cbba_hz": 10.0,
        "settle_rounds": 2,
        "strike_range_m": 4000.0,
    })
    u1 = sc.entities[1]
    u1.initial.position.lat_deg, u1.initial.position.lon_deg, u1.initial.position.alt_m = 37.5, 127.0, 500.0
    u1.payloads.add(id="cam0", type="camera", profile="eo_wide", count=0)
    u1.payloads.add(id="sta1", type="agm_short", profile="agm_generic", count=2)

    ban_pos = offset_geo(37.5, 127.0, 1000.0, -500.0)
    ok_pos = offset_geo(37.5, 127.0, 1000.0, 500.0)
    crit = sc.engagement_criteria
    crit.hostile_sides.append(entity_pb2.SIDE_RED)
    crit.require_approval = True
    ns = crit.no_strike.add()
    ns.circle.center.lat_deg, ns.circle.center.lon_deg = float(ban_pos[0]), float(ban_pos[1])
    ns.circle.radius_m = 400.0

    h = Harness(sc, registry=_registry())
    approvals: list[c2_pb2.ApprovalRequest] = []
    strikes: list[ms_pb2.StrikeCommand] = []
    h.bus.subscribe(
        keys.tx("uav-001", keys.Iface.C2, "ApprovalRequest"),
        lambda s: approvals.append(
            c2_pb2.ApprovalRequest.FromString(link_pb2.LinkEnvelope.FromString(s.payload).payload)
        ),
    )
    h.bus.subscribe(
        keys.onboard("uav-001", "StrikeCommand"),
        lambda s: strikes.append(ms_pb2.StrikeCommand.FromString(s.payload)),
    )
    try:
        # 1) 금지 구역 표적만 탐지 → 경매 제외, 승인 요청·발사 0건
        _send_detection(h, "uav-001", "tgt-ban", float(ban_pos[0]), float(ban_pos[1]))
        h.core.step(30)
        assert approvals == [] and strikes == []

        # 2) 허용 구역 표적 탐지 → 승인 요청 발행, 승인 전 발사 0건
        _send_detection(h, "uav-001", "tgt-ok", float(ok_pos[0]), float(ok_pos[1]))
        h.core.step(40)
        assert len(approvals) == 1 and approvals[0].target_id == "tgt-ok"
        assert strikes == []

        # 3) 승인 응답 전달 → StrikeCommand 발사
        _send_c2(h, "uav-001", c2_pb2.ApprovalResponse(request_id=approvals[0].request_id, approved=True))
        h.core.step(20)
        assert len(strikes) == 1 and strikes[0].target_id == "tgt-ok"
    finally:
        h.rt.close()


def test_tc_agt_192_f_lockstep_determinism():
    """(f) 동일 시드 2회 실행 시 번들·경로·승자맵·입찰 패킷 바이트 완전 일치."""
    def run_once():
        h, targets = _setup_4uav_6tgt()
        try:
            for uid in ("uav-001", "uav-002", "uav-003", "uav-004"):
                for tid, lat, lon in targets:
                    _send_detection(h, uid, tid, lat, lon)
            h.core.step(100)
            return {
                uid: (
                    list(h.rt.vehicles[uid].ma.cbba.bundle),
                    list(h.rt.vehicles[uid].ma.cbba.path),
                    h.rt.vehicles[uid].ma.cbba.encode_bid_packet(),
                )
                for uid in ("uav-001", "uav-002", "uav-003", "uav-004")
            }
        finally:
            h.rt.close()

    assert run_once() == run_once()


def test_tc_agt_192_g_l1_boundary_static_check():
    """(g) A-GRA L1 경계 정적 검사: truth/** · sim/ctrl/ · swarm_agent 미참조."""
    root = Path(__file__).resolve().parents[1] / "src" / "swarm_algorithms"
    for fname in ("cbba_core.py", "cbba_strike.py"):
        text = (root / fname).read_text(encoding="utf-8")
        for forbidden in ("truth/", "sim/ctrl/", "link/", "truth_pb2", "sim_pb2", "swarm_agent"):
            assert forbidden not in text, f"{fname} references forbidden symbol {forbidden!r}"

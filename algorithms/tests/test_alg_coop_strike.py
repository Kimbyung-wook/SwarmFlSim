"""TC-AGT-186: 협동 군집 동적 표적 할당·SEAD/타격 MA coop_strike 검증 (IMP-AGT-078, DEC-013, DEC-106, DEC-117)."""

from pathlib import Path

from swarm.v1 import c2_pb2, entity_pb2, link_pb2, mp_pb2, ms_pb2, sim_pb2
from swarm_agent.plugins import PluginRegistry
from swarm_agent.testing import Harness, make_scenario
from swarm_api import keys, protobuf_encoding
from swarm_api.geo import offset_geo
from swarm_algorithms.coop_strike import CoopStrike, assign_targets_auction

GCS = "gcs-01"


def _send_detection(h: Harness, uav_id: str, target_id: str, lat: float, lon: float, alt: float = 0.0,
                    kind: int = entity_pb2.ENTITY_KIND_GROUND_TARGET,
                    side: int = entity_pb2.SIDE_RED) -> None:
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
    h.bus.put(keys.rx(dst, keys.Iface.C2, msg.DESCRIPTOR.name), env.SerializeToString(),
              protobuf_encoding("swarm.v1.LinkEnvelope"))


def test_tc_agt_186_distributed_auction_no_duplicate_assignment():
    """무장기 2대 + 적 표적 2개: 분산 경매로 서로 다른 표적에 중복 없이 1:1 분담 할당."""
    # 순수 함수 동률 사전순 결정성 검증
    t1 = offset_geo(37.5, 127.0, 1000.0, 0.0)
    t2 = offset_geo(37.5, 127.0, 1000.0, 0.0)
    res = assign_targets_auction(
        [
            ("uav-002", 37.5, 127.0, frozenset({"agm_short"})),
            ("uav-001", 37.5, 127.0, frozenset({"agm_short"})),
        ],
        [
            ("tgt-02", float(t2[0]), float(t2[1]), entity_pb2.ENTITY_KIND_GROUND_TARGET),
            ("tgt-01", float(t1[0]), float(t1[1]), entity_pb2.ENTITY_KIND_GROUND_TARGET),
        ],
    )
    assert res == {"uav-001": ("tgt-01", "agm_short"), "uav-002": ("tgt-02", "agm_short")}

    # 실런타임 Harness 2대 협동 분담 검증
    sc = make_scenario(2, "coop_strike", {"peer_broadcast_hz": 10.0, "strike_range_m": 3000.0})
    u1, u2 = sc.entities[1], sc.entities[2]
    lat1, lon1 = offset_geo(37.5, 127.0, 0.0, -500.0)
    lat2, lon2 = offset_geo(37.5, 127.0, 0.0, 500.0)
    u1.initial.position.lat_deg, u1.initial.position.lon_deg, u1.initial.position.alt_m = float(lat1), float(lon1), 500.0
    u2.initial.position.lat_deg, u2.initial.position.lon_deg, u2.initial.position.alt_m = float(lat2), float(lon2), 500.0
    for u in (u1, u2):
        u.payloads.add(id="cam0", type="camera", profile="eo_wide", count=0)
        u.payloads.add(id="sta1", type="agm_short", profile="agm_generic", count=2)

    h = Harness(sc)
    strikes: list[tuple[str, str]] = []
    for uid in ("uav-001", "uav-002"):
        h.bus.subscribe(
            keys.onboard(uid, "StrikeCommand"),
            lambda s, u=uid: strikes.append((u, ms_pb2.StrikeCommand.FromString(s.payload).target_id)),
        )

    # 먼저 피어 상태를 상호 교환
    h.core.step(15)

    # 표적 2개(서쪽 tgt-01은 uav-001 근처, 동쪽 tgt-02는 uav-002 근처)를 양쪽 기체가 모두 탐지
    tgt1 = offset_geo(37.5, 127.0, 1200.0, -500.0)
    tgt2 = offset_geo(37.5, 127.0, 1200.0, 500.0)
    for uid in ("uav-001", "uav-002"):
        _send_detection(h, uid, "tgt-01", float(tgt1[0]), float(tgt1[1]))
        _send_detection(h, uid, "tgt-02", float(tgt2[0]), float(tgt2[1]))

    h.core.step(15)
    assert ("uav-001", "tgt-01") in strikes
    assert ("uav-002", "tgt-02") in strikes
    assert len({tid for _, tid in strikes}) == 2
    h.rt.close()


def test_tc_agt_186_role_separation_scout_jammer_striker():
    """정찰기(camera TrackShare) + 재밍기(jammer 자동 활성화) + 타격기(AAM 공중표적 매칭) 협동 역할 분담."""
    sc = make_scenario(3, "coop_strike", {
        "peer_broadcast_hz": 10.0,
        "track_share_hz": 10.0,
        "jam_standoff_m": 2500.0,
        "strike_range_m": 4000.0,
    })
    scout, jammer, striker = sc.entities[1], sc.entities[2], sc.entities[3]
    for u in (scout, jammer, striker):
        u.initial.position.lat_deg, u.initial.position.lon_deg, u.initial.position.alt_m = 37.5, 127.0, 1000.0
    scout.payloads.add(id="cam0", type="camera", profile="eo_wide", count=0)
    jammer.payloads.add(id="jam0", type="jammer", profile="ea_generic", count=0)
    striker.payloads.add(id="sta_aam", type="aam_short", profile="aam_generic", count=2)
    striker.payloads.add(id="sta_agm", type="agm_short", profile="agm_generic", count=2)

    h = Harness(sc)
    jam_cmds: list[ms_pb2.JammerCommand] = []
    h.bus.subscribe(
        keys.onboard("uav-002", "JammerCommand"),
        lambda s: jam_cmds.append(ms_pb2.JammerCommand.FromString(s.payload)),
    )

    h.core.step(10)
    # 정찰기만 공중 표적(AIR_TARGET)을 탐지 -> TrackShare로 P2P 공유
    air_pos = offset_geo(37.5, 127.0, 1500.0, 0.0)
    _send_detection(
        h, "uav-001", "tgt-air", float(air_pos[0]), float(air_pos[1]), alt=1000.0,
        kind=entity_pb2.ENTITY_KIND_AIR_TARGET, side=entity_pb2.SIDE_RED,
    )
    h.core.step(40)

    # 역할 자동 식별 확인
    roles = {
        uid: [val for _, name, val in h.rt.vehicles[uid].ports.md.records if name == "coop_role"][-1]
        for uid in ("uav-001", "uav-002", "uav-003")
    }
    assert roles == {"uav-001": "scout", "uav-002": "jammer", "uav-003": "striker"}

    # 재밍기 자동 SEAD 활성화 확인
    assert any(c.enable for c in jam_cmds), f"expected jammer activation, got {jam_cmds}"

    # 타격기가 공중 표적에 aam_short 자동 매칭 할당 확인
    assigned = [val for _, name, val in h.rt.vehicles["uav-003"].ports.md.records if name == "coop_assigned"]
    assert "tgt-air:aam_short" in assigned
    h.rt.close()


def test_tc_agt_186_respects_no_strike_and_require_approval():
    """no_strike 금지 구역 회피 및 require_approval=True 승인 대기 준수."""
    sc = make_scenario(1, "coop_strike", {"strike_range_m": 4000.0})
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

    h = Harness(sc)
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

    # 1) 금지 구역 표적만 탐지 -> 경매에서 제외되어 승인 요청·발사 모두 0건
    _send_detection(h, "uav-001", "tgt-ban", float(ban_pos[0]), float(ban_pos[1]))
    h.core.step(10)
    assert approvals == []
    assert strikes == []

    # 2) 허용 구역 표적 탐지 -> require_approval=True이므로 승인 요청 발행, 승인 전 발사 0건
    _send_detection(h, "uav-001", "tgt-ok", float(ok_pos[0]), float(ok_pos[1]))
    h.core.step(10)
    assert len(approvals) == 1 and approvals[0].target_id == "tgt-ok"
    assert strikes == []

    # 3) GCS 승인 응답 전달 -> 비로소 StrikeCommand 발사
    _send_c2(h, "uav-001", c2_pb2.ApprovalResponse(request_id=approvals[0].request_id, approved=True))
    h.core.step(10)
    assert len(strikes) == 1 and strikes[0].target_id == "tgt-ok"
    h.rt.close()


def test_tc_agt_186_entry_point_and_l1_boundary():
    """PluginRegistry 자동 발견 및 A-GRA L1 경계(truth/sim_ctrl/link 미접근) 확인."""
    assert PluginRegistry().ma_class("coop_strike") is CoopStrike
    src = Path(__file__).resolve().parents[1] / "src" / "swarm_algorithms" / "coop_strike.py"
    text = src.read_text(encoding="utf-8")
    for forbidden in ("truth/", "sim/ctrl/", "link/", "truth_pb2"):
        assert forbidden not in text

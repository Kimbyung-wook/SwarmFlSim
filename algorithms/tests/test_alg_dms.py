"""TC-AGT-189: SearchArea 수행 시 기체 측 DMS DataPayloadTx 탐색 결과 보고 검증 (IMP-AGT-080, DEC-141)."""

import json

from swarm.v1 import c2_pb2, common_pb2, entity_pb2, link_pb2, ms_pb2, p2p_pb2
from swarm_agent.testing import Harness, make_scenario, send_c2
from swarm_algorithms.common import SEARCH_RESULT_CONTENT_TYPE
from swarm_api import keys, protobuf_encoding
from swarm_api.geo import offset_geo

S = common_pb2


def _make_polygon_search(task_id: str, assignees: list[str], lat0: float, lon0: float, half_m: float = 400.0) -> c2_pb2.TaskCommand:
    t = c2_pb2.TaskCommand(task_id=task_id, assignees=assignees)
    for dn, de in ((-half_m, -half_m), (half_m, -half_m), (half_m, half_m), (-half_m, half_m)):
        lat, lon = offset_geo(lat0, lon0, dn, de)
        t.search_area.area.polygon.vertices.add(lat_deg=lat, lon_deg=lon)
    return t


def _collect_dms(h: Harness) -> list[c2_pb2.DataPayloadTx]:
    return [m for m in h.gcs_rx if m.DESCRIPTOR.name == "DataPayloadTx"]


def _run_waypoint_search(seed: int = 7) -> list[c2_pb2.DataPayloadTx]:
    sc = make_scenario(1, "waypoint", course_deg=0.0, seed=seed)
    h = Harness(sc)
    t = _make_polygon_search("srch-wp-1", ["uav-001"], 37.503, 128.003, half_m=300.0)
    send_c2(h.bus, "gcs-01", t, ["uav-001"])
    h.run_s(5.0)

    # 탐색 중 표적 탐지 주입 (onboard Detection)
    det = ms_pb2.Detection(
        payload_id="cam0",
        target_id="tgt-001",
        kind=entity_pb2.ENTITY_KIND_GROUND_TARGET,
        side=entity_pb2.SIDE_RED,
    )
    det.header.frame = h.core.frame
    det.header.sim_time_us = h.core.frame * h.core.dt_us
    det.position.lat_deg, det.position.lon_deg = 37.503, 128.003
    h.bus.put(keys.onboard("uav-001", "Detection"), det.SerializeToString(), protobuf_encoding("swarm.v1.Detection"))

    h.run_s(220.0)
    assert S.COMMAND_STATE_COMPLETED in h.task_states("srch-wp-1")
    return _collect_dms(h)


def test_tc_agt_189_search_area_emits_dms_search_result():
    """TC-AGT-189: waypoint·formation SearchArea 수행 중 탐지/완료 시 DataPayloadTx(search-result+json) 송신 및 결정성 검증."""
    # 1) waypoint MA: 탐지 직후(detection) + 구역 완료(completed) 보고 및 결정성
    dms1 = _run_waypoint_search(seed=7)
    dms2 = _run_waypoint_search(seed=7)
    assert len(dms1) >= 2
    assert [m.payload for m in dms1] == [m.payload for m in dms2]
    assert [m.summary for m in dms1] == [m.summary for m in dms2]

    events = []
    for m in dms1:
        assert m.content_type == SEARCH_RESULT_CONTENT_TYPE
        assert m.summary and m.summary.isascii()
        assert m.header.source == "uav-001"
        body = json.loads(m.payload.decode("utf-8"))
        assert body["task_id"] == "srch-wp-1"
        assert body["entity_id"] == "uav-001"
        assert body["detected_count"] == len(body["target_ids"])
        events.append((body["event"], body["target_ids"]))
    assert any(ev == "detection" and "tgt-001" in tids for ev, tids in events)
    assert any(ev == "completed" and "tgt-001" in tids for ev, tids in events)

    # 2) formation 리더 MA: P2P TrackShare 융합 + 구역 완료 시 DataPayloadTx 보고
    sc = make_scenario(2, "formation", course_deg=0.0, seed=11)
    f = sc.mission_plan.formations.add(
        group_id="grp-s",
        leader="uav-001",
        shape=c2_pb2.FORMATION_SHAPE_WEDGE,
        spacing_m=150.0,
    )
    f.members.extend(["uav-001", "uav-002"])
    t_fmn = _make_polygon_search("srch-fmn-1", ["uav-001"], 37.503, 128.003, half_m=300.0)
    sc.mission_plan.tasks.add().CopyFrom(t_fmn)
    hf = Harness(sc)
    hf.run_s(5.0)

    # 추종기로부터 P2P TrackShare 수신 시뮬레이션
    ts = p2p_pb2.TrackShare(
        track_id="uav-002/tgt-009",
        target_id="tgt-009",
        kind=entity_pb2.ENTITY_KIND_GROUND_TARGET,
        observed_time_us=hf.core.frame * hf.core.dt_us,
    )
    ts.header.source = "uav-002"
    ts.position.lat_deg, ts.position.lon_deg = 37.503, 128.003
    env = link_pb2.LinkEnvelope(
        msg_type="swarm.v1.TrackShare",
        payload=ts.SerializeToString(),
        rx_time_us=hf.core.frame * hf.core.dt_us,
    )
    env.header.source = "uav-002"
    hf.bus.put(keys.rx("uav-001", "p2p", "TrackShare"), env.SerializeToString(), protobuf_encoding("swarm.v1.LinkEnvelope"))

    hf.run_s(250.0)
    assert S.COMMAND_STATE_COMPLETED in hf.task_states("srch-fmn-1")

    fmn_dms = _collect_dms(hf)
    assert len(fmn_dms) >= 2
    assert all(m.content_type == SEARCH_RESULT_CONTENT_TYPE and m.summary.isascii() for m in fmn_dms)
    fmn_bodies = [json.loads(m.payload.decode("utf-8")) for m in fmn_dms]
    assert any(b["event"] == "detection" and "tgt-009" in b["target_ids"] for b in fmn_bodies)
    assert any(b["event"] == "completed" and "tgt-009" in b["target_ids"] for b in fmn_bodies)

    # 3) 표적이 없는 탐색 구역에서도 완료 시 최소 1건 DataPayloadTx 보고
    sc_empty = make_scenario(1, "waypoint", course_deg=0.0, seed=13)
    he = Harness(sc_empty)
    send_c2(he.bus, "gcs-01", _make_polygon_search("srch-empty", ["uav-001"], 37.503, 128.003, half_m=250.0), ["uav-001"])
    he.run_s(200.0)
    assert S.COMMAND_STATE_COMPLETED in he.task_states("srch-empty")
    empty_dms = _collect_dms(he)
    assert len(empty_dms) == 1
    eb = json.loads(empty_dms[0].payload.decode("utf-8"))
    assert eb["task_id"] == "srch-empty" and eb["event"] == "completed" and eb["detected_count"] == 0

import json

import pytest
from google.protobuf.descriptor import FieldDescriptor

from swarm.v1 import c2_pb2, common_pb2, entity_pb2, link_pb2, mp_pb2, sim_pb2, vi_pb2
from swarm_scenario import from_dict, from_proto, schema, sim_commands, to_dict, to_proto
from swarm_scenario.enums import full_to_short


# TC-SCN-004: JSON → proto 변환
def test_entities(doc):
    sc = from_dict(doc)
    assert len(sc.entities) == len(doc["entities"])
    gcs = sc.entity("gcs-01")
    assert gcs.kind == entity_pb2.ENTITY_KIND_GCS and gcs.dynamics == entity_pb2.DYNAMICS_KIND_STATIC

    uav = sc.entity("uav-001")
    src = doc["entities"][1]
    assert uav.kind == entity_pb2.ENTITY_KIND_UAV and uav.side == entity_pb2.SIDE_BLUE
    assert uav.dynamics == entity_pb2.DYNAMICS_KIND_DOF2
    assert uav.initial.position.lat_deg == src["initial"]["position"]["lat_deg"]
    assert uav.initial.velocity_ned_mps.x == src["initial"]["velocity_ned_mps"]["x"]
    assert uav.controlling_gcs == "gcs-01"
    assert uav.autonomy.ma_plugin == "flocking_basic"
    assert uav.autonomy.ma_params["group"] == "alpha"
    assert [(p.id, p.type, p.count) for p in uav.payloads] == [("cam0", "camera", 0), ("sta1", "agm_short", 2)]

    fpv = next(p for e in sc.entities for p in e.payloads if p.type == "fpv")
    assert fpv.overrides["max_speed_mps"] == 40.0

    scripted = sc.entity("tgt-004")
    assert scripted.dynamics == entity_pb2.DYNAMICS_KIND_SCRIPTED and len(scripted.script_path) == 3


def test_run_and_map(doc):
    sc = from_dict(doc)
    assert sc.start == sim_pb2.Start(mode=sim_pb2.RUN_MODE_LOCKSTEP, rate=10.0, frame_hz=50, seed=20261101)
    assert sc.duration_s == 1800.0
    assert sc.origin == common_pb2.Geodetic(lat_deg=37.37, lon_deg=128.39, alt_m=500.0)
    assert sc.extent.south_deg == 37.0

    del doc["run"]["rate"]
    assert from_dict(doc).start.rate == 1.0


def test_mission_and_engagement(doc):
    sc = from_dict(doc)
    plan = sc.mission_plan
    assert plan.plan_id == "plan-001"
    assert [t.WhichOneof("task") for t in plan.tasks] == ["search_area", "move_to", "strike", "jam"]
    assert len(plan.tasks[0].search_area.area.polygon.vertices) == 4
    assert plan.tasks[1].move_to.HasField("speed_mps")
    assert plan.tasks[2].strike.weapon_type == "agm_short"
    assert plan.formations[0].shape == c2_pb2.FORMATION_SHAPE_WEDGE
    assert len(plan.formations[0].members) == 10

    ec = sc.engagement_criteria
    assert list(ec.hostile_sides) == [entity_pb2.SIDE_RED]
    assert ec.require_approval
    assert ec.no_strike[0].WhichOneof("shape") == "circle"

    del doc["mission_plan"], doc["engagement_criteria"]
    sc = from_dict(doc)
    assert sc.mission_plan is None and sc.engagement_criteria is None


# TC-SCN-005: proto → JSON 역변환 (GUI ⇄ 파일 같은 형식, REQ-CFG-002)
def test_round_trip(doc):
    sc = from_dict(doc)
    again = from_dict(json.loads(json.dumps(to_dict(sc))))
    assert again.entities == sc.entities
    assert again.mission_plan == sc.mission_plan
    assert again.engagement_criteria == sc.engagement_criteria
    assert again.start == sc.start and again.origin == sc.origin and again.extent == sc.extent


def test_gui_edit_round_trip(doc):
    """GUI가 proto를 고쳐도 JSON으로 저장·재적재된다"""
    sc = from_dict(doc)
    sc.entity("uav-003").initial.position.alt_m = 2000.0
    sc.entities.append(entity_pb2.EntitySpec(
        id="tgt-005", kind=entity_pb2.ENTITY_KIND_GROUND_TARGET, side=entity_pb2.SIDE_RED,
        dynamics=entity_pb2.DYNAMICS_KIND_STATIC,
        initial=entity_pb2.KinematicState(position=common_pb2.Geodetic(lat_deg=37.9, lon_deg=128.9))))
    out = to_dict(sc)
    assert out["entities"][-1]["kind"] == "ground_target"
    assert from_dict(out).entity("uav-003").initial.position.alt_m == 2000.0


def test_to_dict_rejects_invalid(doc):
    sc = from_dict(doc)
    sc.entities[1].id = "bad id"
    with pytest.raises(ValueError):
        to_dict(sc)


# TC-SCN-006: sim/ctrl/cmd 명령 생성
def test_sim_commands(doc):
    load, start = sim_commands(doc, issuer="ui-01")
    assert load.issuer == "ui-01" and load.WhichOneof("cmd") == "load"
    assert load.load.scenario_json == ""
    assert to_dict(from_proto(load.load.scenario)) == to_dict(from_dict(doc))
    assert start.WhichOneof("cmd") == "start" and start.start.mode == sim_pb2.RUN_MODE_LOCKSTEP
    assert sim_pb2.SimCommand.FromString(load.SerializeToString()) == load


# TC-SCN-007: 스키마와 proto의 필드·열거값이 어긋나지 않는다
_SCHEMA_TO_PROTO = {
    "Geodetic": common_pb2.Geodetic,
    "Vec3": common_pb2.Vec3,
    "Quaternion": common_pb2.Quaternion,
    "Area": common_pb2.Area,
    "KinematicState": entity_pb2.KinematicState,
    "PayloadSpec": entity_pb2.PayloadSpec,
    "AutonomySpec": entity_pb2.AutonomySpec,
    "EntitySpec": entity_pb2.EntitySpec,
    "MissionPlan": mp_pb2.MissionPlan,
    "EngagementCriteria": mp_pb2.EngagementCriteria,
    "FormationCommand": c2_pb2.FormationCommand,
    "TaskCommand": c2_pb2.TaskCommand,
    "RouteWaypoint": c2_pb2.RouteWaypoint,
    "RacetrackShape": c2_pb2.RacetrackShape,
    "MapSpec": sim_pb2.MapSpec,
    "RunSpec": sim_pb2.RunSpec,
    "LinkProfile": link_pb2.LinkProfile,
}
_ENUMS = {
    "EntityKind": entity_pb2.EntityKind,
    "Side": entity_pb2.Side,
    "DynamicsKind": entity_pb2.DynamicsKind,
    "RunMode": sim_pb2.RunMode,
    "FormationShape": c2_pb2.FormationShape,
    "TurnDirection": vi_pb2.TurnDirection,
    "LostLinkPolicy": c2_pb2.LostLinkPolicy,
}


@pytest.mark.parametrize("name", sorted(_SCHEMA_TO_PROTO))
def test_schema_fields_match_proto(name):
    props = set(schema()["$defs"][name]["properties"])
    fields = {f.name for f in _SCHEMA_TO_PROTO[name].DESCRIPTOR.fields} - {"header"}
    fields = {"epoch_utc" if f == "epoch_utc_us" else f for f in fields}  # JSON은 ISO 8601 문자열 (DEC-098)
    assert props == fields


@pytest.mark.parametrize("name", sorted(_ENUMS))
def test_schema_enums_match_proto(name):
    desc = _ENUMS[name].DESCRIPTOR
    proto = {full_to_short(desc, v.name) for v in desc.values if v.number != 0}
    assert set(schema()["$defs"][name]["enum"]) == proto


def test_scalar_field_types():
    """스키마의 수 타입이 proto 스칼라 형식과 맞다"""
    defs = schema()["$defs"]
    ints = {FieldDescriptor.TYPE_UINT32, FieldDescriptor.TYPE_UINT64, FieldDescriptor.TYPE_INT32}
    for name, cls in _SCHEMA_TO_PROTO.items():
        for f in cls.DESCRIPTOR.fields:
            prop = defs[name]["properties"].get(f.name, {})
            if f.type in ints:
                assert prop.get("type") == "integer", (name, f.name)
            elif f.type == FieldDescriptor.TYPE_DOUBLE:
                assert prop.get("type") == "number", (name, f.name)


def test_scenario_top_level_matches_proto():
    """TC-SCN-007: 최상위 필드 = swarm.v1.Scenario (DEC-024)"""
    assert set(schema()["properties"]) == {f.name for f in sim_pb2.Scenario.DESCRIPTOR.fields}


# TC-SCN-008: Scenario ⇄ swarm.v1.Scenario 왕복, lockstep 참여자 (DEC-024, DEC-025)
def test_proto_round_trip(doc):
    doc = dict(doc, run=dict(doc["run"], participants=["agent-host-1", "datalink-0"]))
    sc = from_dict(doc)
    msg = to_proto(sc)
    assert list(msg.run.participants) == ["agent-host-1", "datalink-0"]
    assert len(msg.entities) == len(doc["entities"])
    back = sim_pb2.Scenario.FromString(msg.SerializeToString())
    assert to_dict(from_proto(back)) == to_dict(sc)


# TC-SCN-009: 링크 프로파일 재정의 왕복. 적지 않은 필드는 proto에서도 비어 있다 (DEC-029)
def test_link_profiles_round_trip(doc):
    profiles = [{"name": "uav_long", "base": "uav_default", "tx_power_dbm": 37.0, "queue_len": 128,
                 "ge": {"p_gb": 0.02, "p_bg": 0.5, "loss_good": 0.01, "loss_bad": 0.4}}]
    sc = from_dict(dict(doc, link_profiles=profiles))
    msg = sim_pb2.Scenario.FromString(to_proto(sc).SerializeToString())
    p = msg.link_profiles[0]
    assert (p.name, p.base, p.tx_power_dbm, p.queue_len) == ("uav_long", "uav_default", 37.0, 128)
    assert p.HasField("tx_power_dbm") and not p.HasField("latency_ms") and p.HasField("ge")
    assert to_dict(from_proto(msg))["link_profiles"] == profiles


def test_route_and_hold_round_trip(doc):
    """TC-SCN-010: 지도 임무 명령(DEC-033) RouteTask·HoldTask 매개변수 왕복"""
    tasks = [
        {"task_id": "t-route", "assignees": ["uav-001"],
         "route": {"waypoints": [
             {"position": {"lat_deg": 37.5, "lon_deg": 129.0, "alt_m": 500.0}, "speed_mps": 25.0},
             {"position": {"lat_deg": 37.6, "lon_deg": 129.1, "alt_m": 800.0},
              "loiter": {"duration_s": 60.0, "radius_m": 300.0, "direction": "ccw",
                         "racetrack": {"leg_length_m": 1200.0, "axis_heading_deg": 45.0}}},
             {"position": {"lat_deg": 37.7, "lon_deg": 129.0, "alt_m": 800.0}, "recon": {"radius_m": 1000.0}},
         ]}},
        {"task_id": "t-hold", "assignees": ["uav-002"],
         "hold": {"center": {"lat_deg": 37.5, "lon_deg": 129.2, "alt_m": 600.0}, "radius_m": 400.0, "duration_s": 120.0}},
    ]
    sc = from_dict(dict(doc, mission_plan={"plan_id": "p-map", "tasks": tasks}))
    msg = sim_pb2.Scenario.FromString(to_proto(sc).SerializeToString())
    route = msg.mission_plan.tasks[0].route
    assert [w.WhichOneof("action") for w in route.waypoints] == [None, "loiter", "recon"]
    assert route.waypoints[1].loiter.direction == vi_pb2.TURN_DIRECTION_CCW
    assert msg.mission_plan.tasks[1].hold.HasField("duration_s")
    assert not msg.mission_plan.tasks[1].hold.HasField("racetrack")
    assert route.waypoints[1].loiter.racetrack.leg_length_m == 1200.0
    assert to_dict(from_proto(msg))["mission_plan"]["tasks"] == tasks
    bad = dict(tasks[0], route={"waypoints": [dict(tasks[0]["route"]["waypoints"][2], loiter={"duration_s": 1.0})]})
    with pytest.raises(Exception):
        from_dict(dict(doc, mission_plan={"plan_id": "p", "tasks": [bad]}))


def test_entity_params_round_trip(doc):
    """TC-SCN-011: 기체별 매개변수(DEC-035) dynamics_params·fa_params·ma_params 왕복"""
    ent = dict(doc["entities"][0], dynamics_params={"max_bank_deg": 40.0},
               autonomy={"fa_params": {"k_orbit": 3.0, "racetrack_guidance": "vector_field"},
                         "ma_params": {"group": "a", "avoid": True}})
    sc = from_dict(dict(doc, entities=[ent, *doc["entities"][1:]]))
    msg = sim_pb2.Scenario.FromString(to_proto(sc).SerializeToString())
    e = msg.entities[0]
    assert e.dynamics_params["max_bank_deg"] == 40.0
    assert e.autonomy.fa_params["racetrack_guidance"] == "vector_field"
    assert e.autonomy.ma_params["avoid"] is True
    out = to_dict(from_proto(msg))["entities"][0]
    assert out["dynamics_params"] == ent["dynamics_params"] and out["autonomy"] == ent["autonomy"]


# TC-SCN-016: run.epoch_utc ⇄ RunSpec.epoch_utc_us (DEC-098)
def test_epoch_utc_conversion(doc):
    doc["run"]["epoch_utc"] = "2026-01-01T09:00:00+09:00"
    sc = from_dict(doc)
    assert sc.epoch_utc_us == 1767225600 * 1_000_000  # 2026-01-01T00:00:00Z
    msg = to_proto(sc)
    assert msg.run.epoch_utc_us == 1767225600 * 1_000_000
    back = to_dict(from_proto(msg))
    assert back["run"]["epoch_utc"] == "2026-01-01T00:00:00Z"  # 역변환은 UTC로 적는다
    assert from_dict(back).epoch_utc_us == sc.epoch_utc_us


def test_epoch_utc_microseconds_and_omitted(doc):
    doc["run"]["epoch_utc"] = "2026-01-01T00:00:00.250000Z"
    assert from_dict(doc).epoch_utc_us == 1767225600 * 1_000_000 + 250_000
    assert to_dict(from_dict(doc))["run"]["epoch_utc"] == "2026-01-01T00:00:00.250000Z"
    del doc["run"]["epoch_utc"]
    sc = from_dict(doc)
    assert sc.epoch_utc_us == 0 and to_proto(sc).run.epoch_utc_us == 0
    assert "epoch_utc" not in to_dict(sc)["run"]


# TC-SCN-023: 모기 발사 독립 FPV 예약 슬롯 구체화·하위호환·왕복 멱등 (IMP-SCN-016, DEC-138)
def test_deployed_fpv_reserved_slot_materialization_and_round_trip(doc):
    gcs = next(e for e in doc["entities"] if e["kind"] == "gcs")
    uav = next(e for e in doc["entities"] if e["kind"] == "uav")
    carrier = dict(
        uav,
        id="uav-mother",
        controlling_gcs=gcs["id"],
        payloads=[
            # 의도적으로 역순 배치해 payload.id 정렬 결정성을 확인한다
            {
                "id": "bay2",
                "type": "fpv",
                "profile": "generic",
                "count": 1,
                "deployed_autonomy": {"ma_plugin": "waypoint", "ma_params": {"strike_range_m": 1500.0}},
                "deployed_dynamics": "dof2",
                "deployed_airframe": "aerosonde",
                "deployed_link_profile": "uav_default",
                "deployed_payloads": [{"id": "cam0", "type": "camera", "profile": "eo_wide"}],
            },
            {
                "id": "bay1",
                "type": "fpv",
                "profile": "generic",
                "count": 2,
                "deployed_autonomy": {"ma_plugin": "hold"},
            },
            # deployed_autonomy 미설정 fire-and-forget FPV (슬롯 미생성, 100% 하위 호환)
            {
                "id": "ff0",
                "type": "fpv",
                "profile": "generic",
                "count": 2,
            },
        ],
    )
    d = dict(doc, entities=[gcs, carrier], mission_plan={
        "plan_id": "p-fpv",
        "tasks": [{"task_id": "t-fpv-1", "assignees": ["wpn-uav-mother-01"], "hold": {"radius_m": 200.0}}],
    })
    sc = from_dict(d)
    stowed = [e for e in sc.entities if e.stowed]
    assert [e.id for e in stowed] == ["wpn-uav-mother-01", "wpn-uav-mother-02", "wpn-uav-mother-03"]

    # bay1(id 정렬 우선) → 01, 02: 기본값 dof3 / skywalker_x8 / fpv_default 적용
    s1, s2, s3 = stowed
    assert (s1.carrier_entity, s1.carrier_payload_id, s1.kind) == ("uav-mother", "bay1", entity_pb2.ENTITY_KIND_FPV)
    assert (s1.dynamics, s1.airframe, s1.link_profile) == (
        entity_pb2.DYNAMICS_KIND_DOF3, "skywalker_x8", "fpv_default"
    )
    assert s1.controlling_gcs == "gcs-01"
    assert s1.autonomy.ma_plugin == "hold"
    assert s1.initial.position.lat_deg == sc.entity("uav-mother").initial.position.lat_deg
    assert s2.carrier_payload_id == "bay1"

    # bay2 → 03: 명시 재정의 및 deployed_payloads 복사 확인
    assert (s3.carrier_entity, s3.carrier_payload_id) == ("uav-mother", "bay2")
    assert (s3.dynamics, s3.airframe, s3.link_profile) == (
        entity_pb2.DYNAMICS_KIND_DOF2, "aerosonde", "uav_default"
    )
    assert s3.autonomy.ma_plugin == "waypoint"
    assert s3.autonomy.ma_params["strike_range_m"] == 1500.0
    assert len(s3.payloads) == 1 and s3.payloads[0].id == "cam0"

    # proto 왕복: stowed 슬롯이 그대로 실린다
    msg = sim_pb2.Scenario.FromString(to_proto(sc).SerializeToString())
    assert [e.id for e in msg.entities if e.stowed] == ["wpn-uav-mother-01", "wpn-uav-mother-02", "wpn-uav-mother-03"]

    # JSON 역변환 왕복: 자동 구체화 슬롯을 중복 기록하지 않고 재적재 시 동일하게 복원
    back_dict = to_dict(from_proto(msg))
    assert not any(e.get("stowed") for e in back_dict["entities"])
    reloaded = from_dict(back_dict)
    assert [e.id for e in reloaded.entities] == [e.id for e in sc.entities]


def test_deployed_fpv_25char_carrier_round_trip(doc):
    """TC-SCN-023: 25자 모기 ID의 예약 슬롯(32자) 구체화 및 to_dict 왕복이 EntityId 25자 제약을 깨지 않는다"""
    cid = "uav-" + "a" * 21
    assert len(cid) == 25
    gcs = next(e for e in doc["entities"] if e["kind"] == "gcs")
    uav = next(e for e in doc["entities"] if e["kind"] == "uav")
    carrier = dict(
        uav,
        id=cid,
        controlling_gcs=gcs["id"],
        payloads=[{
            "id": "bay1",
            "type": "fpv",
            "profile": "generic",
            "count": 1,
            "deployed_autonomy": {"ma_plugin": "hold"},
        }],
    )
    sc = from_dict(dict(doc, entities=[gcs, carrier], mission_plan={"plan_id": "p", "tasks": []}))
    slot = sc.entity(f"wpn-{cid}-01")
    assert len(slot.id) == 32 and slot.stowed is True
    assert to_dict(sc)["entities"][1]["id"] == cid


def test_fire_and_forget_fpv_no_materialization(doc):
    """TC-SCN-023: deployed_autonomy 미설정 FPV는 예약 슬롯을 만들지 않는다(하위 호환)"""
    gcs = next(e for e in doc["entities"] if e["kind"] == "gcs")
    uav = next(e for e in doc["entities"] if e["kind"] == "uav")
    carrier = dict(
        uav,
        payloads=[{"id": "fpv0", "type": "fpv", "profile": "generic", "count": 3}],
    )
    sc = from_dict(dict(doc, entities=[gcs, carrier], mission_plan={"plan_id": "p", "tasks": []}))
    assert len(sc.entities) == 2
    assert not any(e.stowed for e in sc.entities)

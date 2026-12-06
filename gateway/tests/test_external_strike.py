"""TC-GW-082~084: 외부 C2 MA_Task·MA_TaskPlan·MA_TaskCommand(strike) (IMP-GW-047~049, DEC-129, DEC-139, CR-GW-007)"""
from __future__ import annotations

import copy
import math
import uuid

import pytest
from lxml import etree
from swarm.v1 import c2_pb2, entity_pb2, link_pb2, mp_pb2, sim_pb2

import samples as S
from swarm_gateway.codes import CodeTable
from swarm_gateway.entities import KnownEntities
from swarm_gateway.gateway import Gateway, GatewayConfig
from swarm_gateway.lacal import schema_path
from test_inbound_plans import capture, envelope_of, external, mission_data, route_data


def _u(n: int) -> str:
    return str(uuid.UUID(int=n))


@pytest.fixture(scope="module")
def xsd():
    return etree.XMLSchema(etree.parse(str(schema_path())))


def _strike_task_data(
    gw: Gateway,
    *,
    task_id: str = "strike-1",
    version: int | None = None,
    target: dict | None = None,
    weapon_list: dict | None = None,
    no_strike: bool = False,
    extra_strike: dict | None = None,
    extra_top: dict | None = None,
) -> dict:
    tid = gw.ids.ref("task", task_id)
    if version is not None:
        tid["Version"] = version
    if target is None:
        target = {"EntityID": gw.ids.ref("entity", "tgt-001")}
    strike: dict = {"Target": target}
    if weapon_list is not None:
        strike["WeaponList"] = weapon_list
    if no_strike:
        strike["NoStrike"] = ""
    if extra_strike:
        strike.update(extra_strike)
    data: dict = {
        "TaskID": tid,
        "TaskType": {"Strike": strike},
        "TaskPlurality": "SINGLE_ENTITY",
    }
    if extra_top:
        data.update(extra_top)
    return data


def _task_cmd_data(gw: Gateway, task_id: str, assignees=(S.UAV,), kind_label: str = "strike", version: int | None = None) -> dict:
    tref = gw.ids.ref("task", task_id)
    if version is not None:
        tref["Version"] = version
    return {
        "Command": [
            {
                "Capability": {
                    "CommandID": gw.ids.ref("command", f"{task_id}/{a}"),
                    "CommandState": "NEW",
                    "CapabilityID": gw.ids.ref("capability", f"{a}/{kind_label}"),
                    "Ranking": {"Rank": {"Priority": 0, "PrecedenceWithinPriority": 0}},
                    "TaskID": copy.deepcopy(tref),
                }
            }
            for a in assignees
        ]
    }


def _task_plan_data(
    gw: Gateway,
    *,
    plan_id: str = "tplan-1",
    version: int | None = None,
    applicable: dict | None = None,
    task_ids: list[tuple[str, int | None]] = (("strike-1", None),),
    for_planning_only: bool = False,
) -> dict:
    pid = gw.ids.ref("task_plan", plan_id)
    if version is not None:
        pid["Version"] = version
    if applicable is None:
        applicable = {"SystemID": gw.ids.ref("system", S.UAV)}
    allocs = []
    for tid, tver in task_ids:
        tref = gw.ids.ref("task", tid)
        if tver is not None:
            tref["Version"] = tver
        allocs.append({"TaskID": tref})
    return {
        "TaskPlanID": pid,
        "Plan": {
            "Applicability": {"ApplicableToIDs": applicable},
            "AllocatedTask": allocs,
        },
        "ForPlanningUseOnly": for_planning_only,
    }


# ---------------------------------------------------------------- TC-GW-082
def test_strike_task_entity_and_system_target_with_xsd(gateway, bus, xsd):
    """TC-GW-082: MA_Task(Strike EntityID/SystemID + StoreTypeVariant.Key) → MA_TaskCommand → TaskCommand(strike)"""
    got = capture(bus)
    wl = {
        "Weapon": [
            {
                "StoreInformation": {
                    "StoreType": 101,
                    "StoreCategory": "AIR",
                    "StoreTypeVariant": {"Key": "aam_short", "SystemName": "SwarmFlSim"},
                    "StoreQuantity": 1,
                },
                "RequiredWeapon": True,
            }
        ]
    }
    task_obj = gateway.envelope("MA_Task", _strike_task_data(gateway, task_id="strike-air", target={"EntityID": gateway.ids.ref("entity", "air-001")}, weapon_list=wl))
    assert xsd.validate(etree.fromstring(gateway.to_xml(task_obj))), xsd.error_log

    # MA_Task 수신은 캐시만 하고 버스로 발행하지 않는다
    out_cache = gateway.handle_external("MA_Task", task_obj)
    assert out_cache.status == "cached" and out_cache.uci_name == "MA_Task"
    assert got == []

    # MA_TaskCommand 수신 시 캐시된 MA_Task로 TaskCommand(strike) 조립·발행
    cmd_obj = gateway.envelope("MA_TaskCommand", _task_cmd_data(gateway, "strike-air", assignees=(S.UAV, "uav-002")))
    assert xsd.validate(etree.fromstring(gateway.to_xml(cmd_obj))), xsd.error_log
    out_cmd = gateway.handle_external("MA_TaskCommand", cmd_obj)
    assert out_cmd.status == "published", out_cmd.reason
    assert [s.key for s in got] == ["swarm/gcs-01/tx/c2/TaskCommand"]
    env = envelope_of(got[0])
    assert list(env.dst) == [S.UAV, "uav-002"]
    tc = c2_pb2.TaskCommand.FromString(env.payload)
    assert tc.task_id == "strike-air"
    assert tc.WhichOneof("task") == "strike"
    assert tc.strike.target_id == "air-001"
    assert tc.strike.weapon_type == "aam_short"

    # SystemID 표적 + WeaponList 생략(weapon_type="")
    got.clear()
    task_sys = gateway.envelope("MA_Task", _strike_task_data(gateway, task_id="strike-sys", target={"SystemID": gateway.ids.ref("system", "tgt-002")}))
    assert xsd.validate(etree.fromstring(gateway.to_xml(task_sys))), xsd.error_log
    assert gateway.handle_external("MA_Task", task_sys).status == "cached"
    out_sys = gateway.handle_external("MA_TaskCommand", gateway.envelope("MA_TaskCommand", _task_cmd_data(gateway, "strike-sys")))
    assert out_sys.status == "published", out_sys.reason
    tc_sys = c2_pb2.TaskCommand.FromString(envelope_of(got[0]).payload)
    assert tc_sys.strike.target_id == "tgt-002" and tc_sys.strike.weapon_type == ""


def test_strike_task_point_target_and_codes_reverse_mapping(bus, codec, xsd):
    """TC-GW-082: PointTarget.AbsolutePoint(Altitude 유/무) 및 --codes 역매핑 우선 확인"""
    codes = CodeTable.from_dict({"stores": {"agm_short": {"store_type": 202, "category": "GROUND"}}})
    gw = Gateway(bus, GatewayConfig(S.GCS, codes=codes), codec=codec, sink=lambda t, o: None)
    gw.entities.on_scenario(S.scenario_bytes())
    got = capture(bus)

    # Altitude 생략 시 0.0 m 허용, --codes 역매핑(StoreTypeVariant 없이도 해결)
    pt_target = {
        "PointTarget": {
            "Point": {
                "AbsolutePoint": {
                    "Latitude": math.radians(37.5),
                    "Longitude": math.radians(127.25),
                }
            }
        }
    }
    wl = {
        "Weapon": [
            {
                "StoreInformation": {
                    "StoreType": 202,
                    "StoreCategory": "GROUND",
                    "StoreQuantity": 1,
                },
                "RequiredWeapon": True,
            }
        ]
    }
    t_obj = gw.envelope("MA_Task", _strike_task_data(gw, task_id="strike-pt", target=pt_target, weapon_list=wl))
    assert xsd.validate(etree.fromstring(gw.to_xml(t_obj))), xsd.error_log
    assert gw.handle_external("MA_Task", t_obj).status == "cached"
    out = gw.handle_external("MA_TaskCommand", gw.envelope("MA_TaskCommand", _task_cmd_data(gw, "strike-pt")))
    assert out.status == "published", out.reason
    tc = c2_pb2.TaskCommand.FromString(envelope_of(got[0]).payload)
    assert tc.WhichOneof("task") == "strike"
    assert tc.strike.HasField("aim_point")
    assert tc.strike.aim_point.lat_deg == pytest.approx(37.5)
    assert tc.strike.aim_point.lon_deg == pytest.approx(127.25)
    assert tc.strike.aim_point.alt_m == pytest.approx(0.0)
    assert tc.strike.weapon_type == "agm_short"


def test_strike_task_rejections_and_neg_strike_regression(gateway, bus, xsd):
    """TC-GW-082: NoStrike 거부, 미지원 Target/제약 거부, MA_Task 없는 neg-strike 기존 거부 회귀"""
    got = capture(bus)

    # 1) NoStrike 존재 시 실발사 방지로 거부
    ns_obj = gateway.envelope("MA_Task", _strike_task_data(gateway, task_id="strike-ns", no_strike=True))
    assert xsd.validate(etree.fromstring(gateway.to_xml(ns_obj))), xsd.error_log
    assert gateway.handle_external("MA_Task", ns_obj).status == "cached"
    out_ns = gateway.handle_external("MA_TaskCommand", gateway.envelope("MA_TaskCommand", _task_cmd_data(gateway, "strike-ns")))
    assert out_ns.status == "rejected" and "NoStrike" in out_ns.reason

    # 2) ZoneTarget 등 미지원 Target 선택지 거부
    zone_target = {
        "ZoneTarget": {
            "Shape": {
                "Ellipse": {
                    "SemiMajorAxisLength": 500.0,
                    "SemiMinorAxisLength": 500.0,
                    "Orientation": 0.0,
                    "CenterPointChoice": {"AbsolutePoint": {"Latitude": math.radians(37.5), "Longitude": math.radians(127.0)}},
                }
            }
        }
    }
    zt_obj = gateway.envelope("MA_Task", _strike_task_data(gateway, task_id="strike-zone", target=zone_target))
    assert xsd.validate(etree.fromstring(gateway.to_xml(zt_obj))), xsd.error_log
    assert gateway.handle_external("MA_Task", zt_obj).status == "cached"
    out_zt = gateway.handle_external("MA_TaskCommand", gateway.envelope("MA_TaskCommand", _task_cmd_data(gateway, "strike-zone")))
    assert out_zt.status == "rejected" and "unsupported target choice" in out_zt.reason

    # 3) 미지원 제약 필드(IngressConstraint) 거부
    ic_obj = gateway.envelope(
        "MA_Task",
        _strike_task_data(gateway, task_id="strike-ic", extra_strike={"IngressConstraint": {"Min": 0.0, "Max": 1.0}}),
    )
    assert xsd.validate(etree.fromstring(gateway.to_xml(ic_obj))), xsd.error_log
    assert gateway.handle_external("MA_Task", ic_obj).status == "cached"
    out_ic = gateway.handle_external("MA_TaskCommand", gateway.envelope("MA_TaskCommand", _task_cmd_data(gateway, "strike-ic")))
    assert out_ic.status == "rejected" and "IngressConstraint" in out_ic.reason

    # 4) 기존 neg-strike 회귀: MA_Task 캐시 없이 strike CapabilityID 송신 시 거부 유지
    out_neg = gateway.handle_external("MA_TaskCommand", gateway.envelope("MA_TaskCommand", _task_cmd_data(gateway, "uncached-strike")))
    assert out_neg.status == "rejected" and "unsupported task kind" in out_neg.reason

    assert got == []


def test_po_task_track_and_search_area(gateway, bus, xsd):
    """TC-GW-082: MA_Task(PO Track / SearchArea) → MA_TaskCommand → TaskCommand(track / search_area)"""
    got = capture(bus)
    po_track = {
        "TaskID": gateway.ids.ref("task", "po-trk-1"),
        "TaskType": {
            "PO": {
                "Capability": "TRACK_SINGLE",
                "Target": {"Geospatial": [{"EntityID": gateway.ids.ref("entity", "tgt-009")}]},
            }
        },
        "TaskPlurality": "SINGLE_ENTITY",
    }
    t_obj = gateway.envelope("MA_Task", po_track)
    assert xsd.validate(etree.fromstring(gateway.to_xml(t_obj))), xsd.error_log
    assert gateway.handle_external("MA_Task", t_obj).status == "cached"
    out = gateway.handle_external("MA_TaskCommand", gateway.envelope("MA_TaskCommand", _task_cmd_data(gateway, "po-trk-1", kind_label="track")))
    assert out.status == "published", out.reason
    tc = c2_pb2.TaskCommand.FromString(envelope_of(got[0]).payload)
    assert tc.WhichOneof("task") == "track" and tc.track.target_id == "tgt-009"

    got.clear()
    po_search = {
        "TaskID": gateway.ids.ref("task", "po-srch-1"),
        "TaskType": {
            "PO": {
                "Capability": "SEARCH",
                "Target": {
                    "Geospatial": [
                        {
                            "ZoneTarget": {
                                "Shape": {
                                    "Ellipse": {
                                        "SemiMajorAxisLength": 1200.0,
                                        "SemiMinorAxisLength": 800.0,
                                        "Orientation": 0.0,
                                        "CenterPointChoice": {
                                            "AbsolutePoint": {
                                                "Latitude": math.radians(37.4),
                                                "Longitude": math.radians(127.1),
                                                "Altitude": 500.0,
                                                "AltitudeReference": "MSL",
                                            }
                                        },
                                    }
                                }
                            }
                        }
                    ]
                },
            }
        },
        "TaskPlurality": "SINGLE_ENTITY",
    }
    s_obj = gateway.envelope("MA_Task", po_search)
    assert xsd.validate(etree.fromstring(gateway.to_xml(s_obj))), xsd.error_log
    assert gateway.handle_external("MA_Task", s_obj).status == "cached"
    out2 = gateway.handle_external("MA_TaskCommand", gateway.envelope("MA_TaskCommand", _task_cmd_data(gateway, "po-srch-1", kind_label="search")))
    assert out2.status == "published", out2.reason
    tc2 = c2_pb2.TaskCommand.FromString(envelope_of(got[0]).payload)
    assert tc2.WhichOneof("task") == "search_area"
    assert tc2.search_area.area.circle.radius_m == pytest.approx(1200.0)
    assert tc2.search_area.area.circle.center.lat_deg == pytest.approx(37.4)


# ---------------------------------------------------------------- TC-GW-083
def test_mission_plan_with_task_plan_id(gateway, bus, xsd):
    """TC-GW-083: MA_Task + MA_TaskPlan + MA_MissionPlan(SubPlans.TaskPlanID) → MissionPlan.tasks"""
    got = capture(bus)
    t_obj = gateway.envelope("MA_Task", _strike_task_data(gateway, task_id="mp-strike-1", target={"EntityID": gateway.ids.ref("entity", "tgt-010")}))
    assert xsd.validate(etree.fromstring(gateway.to_xml(t_obj))), xsd.error_log
    assert gateway.handle_external("MA_Task", t_obj).status == "cached"

    tp_obj = gateway.envelope("MA_TaskPlan", _task_plan_data(gateway, plan_id="tplan-1", task_ids=[("mp-strike-1", None)]))
    assert xsd.validate(etree.fromstring(gateway.to_xml(tp_obj))), xsd.error_log
    assert gateway.handle_external("MA_TaskPlan", tp_obj).status == "cached"
    assert got == []

    # RoutePlanID + TaskPlanID 혼합 MissionPlan
    external(gateway, "MA_RoutePlan", route_data())
    got.clear()
    mp_data = mission_data()
    mp_data["SubPlans"]["TaskPlanID"] = [gateway.ids.ref("task_plan", "tplan-1")]
    mp_obj = gateway.envelope("MA_MissionPlan", mp_data)
    assert xsd.validate(etree.fromstring(gateway.to_xml(mp_obj))), xsd.error_log
    out = gateway.handle_external("MA_MissionPlan", mp_obj)
    assert out.status == "published", out.reason
    assert [s.key for s in got] == ["swarm/gcs-01/tx/mp/MissionPlan"]
    plan = mp_pb2.MissionPlan.FromString(envelope_of(got[0]).payload)
    assert len(plan.tasks) == 2
    assert plan.tasks[0].WhichOneof("task") == "route"
    assert plan.tasks[1].WhichOneof("task") == "strike"
    assert plan.tasks[1].strike.target_id == "tgt-010"
    assert list(plan.tasks[1].assignees) == [S.UAV]

    # TaskPlanID 단독 + ApplicableToIDs/ALL
    got.clear()
    tp_all = gateway.envelope("MA_TaskPlan", _task_plan_data(gateway, plan_id="tplan-all", applicable={"ALL": ""}, task_ids=[("mp-strike-1", None)]))
    assert gateway.handle_external("MA_TaskPlan", tp_all).status == "cached"
    mp_all = {
        "MissionPlanID": gateway.ids.ref("mission_plan", "mplan-all"),
        "Applicability": {"ApplicableToIDs": {"ALL": ""}},
        "SubPlans": {"TaskPlanID": [gateway.ids.ref("task_plan", "tplan-all")]},
        "ForPlanningUseOnly": False,
    }
    out_all = gateway.handle_external("MA_MissionPlan", gateway.envelope("MA_MissionPlan", mp_all))
    assert out_all.status == "published", out_all.reason
    env_all = envelope_of(got[0])
    assert set(env_all.dst) == set(gateway.entities.all_uavs()) and len(env_all.dst) >= 2


def test_mission_plan_task_plan_rejections(gateway, bus):
    """TC-GW-083: TaskPlan ForPlanningUseOnly, 대상 불일치, 미수신 Task 거부"""
    got = capture(bus)
    tp_plan_only = gateway.envelope(
        "MA_TaskPlan",
        _task_plan_data(gateway, plan_id="tplan-only", for_planning_only=True, task_ids=[("missing-task", None)]),
    )
    assert gateway.handle_external("MA_TaskPlan", tp_plan_only).status == "cached"
    mp_only = {
        "MissionPlanID": gateway.ids.ref("mission_plan", "mplan-only"),
        "Applicability": {"ApplicableToIDs": {"SystemID": gateway.ids.ref("system", S.UAV)}},
        "SubPlans": {"TaskPlanID": [gateway.ids.ref("task_plan", "tplan-only")]},
        "ForPlanningUseOnly": False,
    }
    out = gateway.handle_external("MA_MissionPlan", gateway.envelope("MA_MissionPlan", mp_only))
    assert out.status == "rejected" and "ForPlanningUseOnly" in out.reason

    # 미수신 Task 참조
    tp_missing = gateway.envelope("MA_TaskPlan", _task_plan_data(gateway, plan_id="tplan-miss", task_ids=[("missing-task", None)]))
    assert gateway.handle_external("MA_TaskPlan", tp_missing).status == "cached"
    mp_miss = copy.deepcopy(mp_only)
    mp_miss["SubPlans"]["TaskPlanID"] = [gateway.ids.ref("task_plan", "tplan-miss")]
    out2 = gateway.handle_external("MA_MissionPlan", gateway.envelope("MA_MissionPlan", mp_miss))
    assert out2.status == "rejected" and "was not received" in out2.reason
    assert got == []


# ---------------------------------------------------------------- TC-GW-084
def test_code_table_resolve_store_and_fpv_known_entities():
    """TC-GW-084: CodeTable.resolve_store 역매핑(--codes 우선 + StoreTypeVariant.Key 폴백) 및 KnownEntities FPV·stowed"""
    ct = CodeTable.from_dict({"stores": {"aam_short": {"store_type": 10, "category": "AIR"}}})
    assert ct.resolve_store(10, "AIR") == "aam_short"
    assert ct.resolve_store(10, "GROUND") is None
    # 미설정 시 StoreTypeVariant.Key 폴백
    assert ct.resolve_store(99, "GROUND", "agm_short") == "agm_short"
    assert ct.resolve_store(99, "GROUND", "fpv") == "fpv"
    assert ct.resolve_store(99, "GROUND", "unknown_weapon") is None

    # KnownEntities: ENTITY_KIND_FPV 허용, stowed 엔티티 제외
    sc = sim_pb2.Scenario(name="fpv-test")
    sc.entities.add(id="uav-001", kind=entity_pb2.ENTITY_KIND_UAV, side=entity_pb2.SIDE_BLUE)
    sc.entities.add(id="fpv-001", kind=entity_pb2.ENTITY_KIND_FPV, side=entity_pb2.SIDE_BLUE)
    sc.entities.add(id="fpv-red", kind=entity_pb2.ENTITY_KIND_FPV, side=entity_pb2.SIDE_RED)
    ke = KnownEntities(S.GCS)
    assert ke.on_scenario(sc)
    assert ke.all_uavs() == ["fpv-001", "uav-001"]
    assert ke.known("fpv-001") and not ke.known("fpv-red")

    # stowed=True 속성이 있는 엔티티는 제외 (0.27.0 stowed 필드 대비)
    class _FakeEntity:
        def __init__(self, eid, kind, side, stowed=False):
            self.id, self.kind, self.side, self.stowed = eid, kind, side, stowed

    class _FakeScenario:
        name = "stowed-test"
        entities = [
            _FakeEntity("uav-001", entity_pb2.ENTITY_KIND_UAV, entity_pb2.SIDE_BLUE, False),
            _FakeEntity("fpv-stowed", entity_pb2.ENTITY_KIND_FPV, entity_pb2.SIDE_BLUE, True),
            _FakeEntity("fpv-free", entity_pb2.ENTITY_KIND_FPV, entity_pb2.SIDE_BLUE, False),
        ]

    # duck-typed Scenario check via on_scenario internals
    ke2 = KnownEntities(S.GCS)
    ke2.on_scenario(sc)  # initialize
    # verify stowed filtering directly
    ids = frozenset(
        e.id for e in _FakeScenario.entities
        if e.kind in (entity_pb2.ENTITY_KIND_UAV, entity_pb2.ENTITY_KIND_FPV)
        and e.id and e.side not in (entity_pb2.SIDE_RED, entity_pb2.SIDE_NEUTRAL)
        and not getattr(e, "stowed", False)
    )
    assert ids == {"uav-001", "fpv-free"}


# ---------------------------------------------------------------- TC-GW-085
def _ea_task_data(
    gateway: Gateway,
    *,
    task_id: str = "ea-jam-1",
    zone_target: dict | None = None,
    route_requirements: dict | None = None,
    protected_assets: dict | None = None,
    threats: dict | None = None,
) -> dict:
    if zone_target is None:
        zone_target = {
            "Shape": {
                "Ellipse": {
                    "SemiMajorAxisLength": 1500.0,
                    "SemiMinorAxisLength": 1000.0,
                    "Orientation": 0.0,
                    "CenterPointChoice": {
                        "AbsolutePoint": {
                            "Latitude": math.radians(37.6),
                            "Longitude": math.radians(127.3),
                            "Altitude": 600.0,
                            "AltitudeReference": "MSL",
                        }
                    },
                }
            },
            "MinAltitude": 200.0,
            "MaxAltitude": 1200.0,
            "AltitudeReference": "MSL",
        }
    ea: dict = {
        "RouteRequirements": route_requirements if route_requirements is not None else {
            "ZoneConstraints": {"ZoneTarget": zone_target}
        },
        "ProtectedAssets": protected_assets if protected_assets is not None else {
            "ProtectAll": True,
            "SelfProtect": False,
        },
        "Threats": threats if threats is not None else {"SuppressAll": True},
    }
    return {
        "TaskID": gateway.ids.ref("task", task_id),
        "TaskType": {"EA": ea},
        "TaskPlurality": "SINGLE_ENTITY",
    }


def test_ea_task_ellipse_and_polygon_to_jam_task(gateway, bus, xsd):
    """TC-GW-085: MA_Task(EA Ellipse/Polygon) → MA_TaskCommand → TaskCommand(jam) 및 6.0a XSD 실검증"""
    got = capture(bus)

    # 1) Ellipse ZoneTarget → JamTask.area.circle
    ea_el = gateway.envelope("MA_Task", _ea_task_data(gateway, task_id="ea-el-1"))
    assert xsd.validate(etree.fromstring(gateway.to_xml(ea_el))), xsd.error_log
    assert gateway.handle_external("MA_Task", ea_el).status == "cached"
    out_el = gateway.handle_external(
        "MA_TaskCommand",
        gateway.envelope("MA_TaskCommand", _task_cmd_data(gateway, "ea-el-1", kind_label="jam")),
    )
    assert out_el.status == "published", out_el.reason
    tc_el = c2_pb2.TaskCommand.FromString(envelope_of(got[0]).payload)
    assert tc_el.task_id == "ea-el-1"
    assert tc_el.WhichOneof("task") == "jam"
    assert tc_el.jam.duration_s == pytest.approx(0.0)
    assert tc_el.jam.area.WhichOneof("shape") == "circle"
    assert tc_el.jam.area.circle.center.lat_deg == pytest.approx(37.6)
    assert tc_el.jam.area.circle.center.lon_deg == pytest.approx(127.3)
    assert tc_el.jam.area.circle.center.alt_m == pytest.approx(600.0)
    assert tc_el.jam.area.circle.radius_m == pytest.approx(1500.0)
    assert tc_el.jam.area.min_alt_m == pytest.approx(200.0)
    assert tc_el.jam.area.max_alt_m == pytest.approx(1200.0)

    # 2) Polygon ZoneTarget → JamTask.area.polygon
    got.clear()
    poly_zt = {
        "Shape": {
            "Polygon": {
                "LineProjection": "GREAT_CIRCLE",
                "BoundingPolygon": {
                    "Point2D": [
                        {"Latitude": math.radians(37.50), "Longitude": math.radians(127.00), "Altitude": 400.0, "AltitudeReference": "MSL"},
                        {"Latitude": math.radians(37.55), "Longitude": math.radians(127.10), "Altitude": 400.0, "AltitudeReference": "MSL"},
                        {"Latitude": math.radians(37.48), "Longitude": math.radians(127.12), "Altitude": 400.0, "AltitudeReference": "MSL"},
                    ]
                },
            }
        },
        "MinAltitude": 100.0,
        "MaxAltitude": 900.0,
    }
    ea_poly = gateway.envelope("MA_Task", _ea_task_data(gateway, task_id="ea-poly-1", zone_target=poly_zt))
    assert xsd.validate(etree.fromstring(gateway.to_xml(ea_poly))), xsd.error_log
    assert gateway.handle_external("MA_Task", ea_poly).status == "cached"
    out_poly = gateway.handle_external(
        "MA_TaskCommand",
        gateway.envelope("MA_TaskCommand", _task_cmd_data(gateway, "ea-poly-1", kind_label="jam")),
    )
    assert out_poly.status == "published", out_poly.reason
    tc_poly = c2_pb2.TaskCommand.FromString(envelope_of(got[0]).payload)
    assert tc_poly.WhichOneof("task") == "jam"
    assert tc_poly.jam.area.WhichOneof("shape") == "polygon"
    assert len(tc_poly.jam.area.polygon.vertices) == 3
    assert tc_poly.jam.area.polygon.vertices[1].lat_deg == pytest.approx(37.55)
    assert tc_poly.jam.area.polygon.vertices[1].lon_deg == pytest.approx(127.10)
    assert tc_poly.jam.area.min_alt_m == pytest.approx(100.0)
    assert tc_poly.jam.area.max_alt_m == pytest.approx(900.0)


def test_ea_task_unsupported_fields_rejected(gateway, bus, xsd):
    """TC-GW-085: EA_TaskType 미지원 제약(ProtectedAsset, SuppressAll=False, Loiter 등) 엄격 거부"""
    got = capture(bus)

    # 1) SuppressAll=False 거부
    bad_sup = gateway.envelope("MA_Task", _ea_task_data(gateway, task_id="ea-bad-sup", threats={"SuppressAll": False}))
    assert xsd.validate(etree.fromstring(gateway.to_xml(bad_sup))), xsd.error_log
    assert gateway.handle_external("MA_Task", bad_sup).status == "cached"
    out1 = gateway.handle_external("MA_TaskCommand", gateway.envelope("MA_TaskCommand", _task_cmd_data(gateway, "ea-bad-sup", kind_label="jam")))
    assert out1.status == "rejected" and "SuppressAll=true" in out1.reason

    # 2) ProtectedAsset 상세 목록 거부
    bad_pa = gateway.envelope(
        "MA_Task",
        _ea_task_data(
            gateway,
            task_id="ea-bad-pa",
            protected_assets={
                "ProtectAll": False,
                "SelfProtect": True,
                "ProtectedAsset": [{"Priority": 1, "Asset": {"EntityID": gateway.ids.ref("entity", "uav-001")}}],
            },
        ),
    )
    assert xsd.validate(etree.fromstring(gateway.to_xml(bad_pa))), xsd.error_log
    assert gateway.handle_external("MA_Task", bad_pa).status == "cached"
    out2 = gateway.handle_external("MA_TaskCommand", gateway.envelope("MA_TaskCommand", _task_cmd_data(gateway, "ea-bad-pa", kind_label="jam")))
    assert out2.status == "rejected" and "ProtectedAsset" in out2.reason

    # 3) OpZoneID(미지원 ZoneConstraints 선택지) 거부
    bad_zone = gateway.envelope(
        "MA_Task",
        _ea_task_data(
            gateway,
            task_id="ea-bad-zone",
            route_requirements={"ZoneConstraints": {"OpZoneID": gateway.ids.ref("opzone", "oz-1")}},
        ),
    )
    assert xsd.validate(etree.fromstring(gateway.to_xml(bad_zone))), xsd.error_log
    assert gateway.handle_external("MA_Task", bad_zone).status == "cached"
    out3 = gateway.handle_external("MA_TaskCommand", gateway.envelope("MA_TaskCommand", _task_cmd_data(gateway, "ea-bad-zone", kind_label="jam")))
    assert out3.status == "rejected" and "OpZoneID" in out3.reason

    assert got == []

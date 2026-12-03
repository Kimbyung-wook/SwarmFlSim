"""TC-AGT-168~170: DEC-120 경량 BT/FSM, A*+Dubins 회피 경로 계획기, bt_mission MA 단위 시험."""

import math

from swarm.v1 import c2_pb2, common_pb2, mp_pb2
from swarm_agent.plugins import PluginRegistry
from swarm_agent.testing import Harness, make_scenario, send_c2
from swarm_algorithms.bt import Action, Condition, FSM, Inverter, RepeatUntilFail, Selector, Sequence, State, Status
from swarm_algorithms.planner import (CircleObstacle, PolygonObstacle, astar_ned, dubins_segment,
                                      plan_avoidance_path, point_blocked, segment_clear)
from swarm_api.geo import ned_offset, offset_geo


def test_tc_agt_168_bt_and_fsm_deterministic():
    """DEC-120: BT 노드와 FSM 전이가 외부 의존성 없이 결정론적으로 동작한다."""
    log: list[str] = []
    bb = {"danger": True, "has_task": True, "done": False}
    tree = Selector([
        Sequence([
            Condition(lambda b: b["danger"]),
            Action(lambda b: (log.append("evade"), Status.RUNNING)[1]),
        ]),
        Sequence([
            Inverter(Condition(lambda b: b["done"])),
            Action(lambda b: (log.append("work"), Status.SUCCESS)[1]),
        ]),
    ])
    assert tree.tick(bb) == Status.RUNNING
    assert log == ["evade"]

    bb["danger"] = False
    assert tree.tick(bb) == Status.SUCCESS
    assert log == ["evade", "work"]

    # RepeatUntilFail
    cnt = {"n": 0}
    rep = RepeatUntilFail(Action(lambda b: (cnt.__setitem__("n", cnt["n"] + 1),
                                            Status.FAILURE if cnt["n"] >= 3 else Status.SUCCESS)[1]))
    assert rep.tick(bb) == Status.RUNNING
    assert rep.tick(bb) == Status.RUNNING
    assert rep.tick(bb) == Status.SUCCESS

    # FSM
    events: list[str] = []
    fsm = (
        FSM("idle")
        .add_state(State("idle", on_enter=lambda b: events.append("enter:idle"),
                         on_exit=lambda b: events.append("exit:idle")))
        .add_state(State("active", on_enter=lambda b: events.append("enter:active"),
                         on_tick=lambda b: events.append("tick:active")))
        .add_transition("idle", "active", lambda b: b.get("go", False))
    )
    assert fsm.tick({"go": False}) == "idle"
    assert fsm.tick({"go": True}) == "active"
    assert events == ["enter:idle", "exit:idle", "enter:active", "tick:active"]


def test_tc_agt_169_astar_and_dubins_avoid_obstacles():
    """DEC-120: 격자 A* + Dubins 평활화가 원형 위협과 다각형 no_strike 구역을 회피하고 결정론적이다."""
    circle = CircleObstacle(1500.0, 0.0, 500.0)
    poly = PolygonObstacle(((2800.0, -400.0), (2800.0, 400.0), (3400.0, 400.0), (3400.0, -400.0)), margin_m=100.0)
    obs = [circle, poly]

    raw1 = astar_ned((0.0, 0.0), (4500.0, 0.0), obs, grid_step_m=150.0)
    raw2 = astar_ned((0.0, 0.0), (4500.0, 0.0), obs, grid_step_m=150.0)
    assert raw1 == raw2
    assert len(raw1) >= 3
    for a, b in zip(raw1, raw1[1:]):
        assert segment_clear(a, b, obs, step_m=40.0)

    # Dubins 세그먼트 샘플링
    seg = dubins_segment((0.0, 0.0, 0.0), (600.0, 400.0, math.pi / 2), radius_m=120.0, sample_step_m=60.0)
    assert len(seg) >= 3
    assert math.hypot(seg[-1][0] - 600.0, seg[-1][1] - 400.0) < 5.0

    # 위경도 회피 경로
    lat0, lon0 = 37.0, 127.0
    glat, glon = offset_geo(lat0, lon0, 3000.0, 0.0)
    area = common_pb2.Area()
    clat, clon = offset_geo(lat0, lon0, 1500.0, 0.0)
    area.circle.center.lat_deg, area.circle.center.lon_deg = clat, clon
    area.circle.radius_m = 450.0
    geo_path = plan_avoidance_path(lat0, lon0, glat, glon, avoid_areas=[area], margin_m=100.0, grid_step_m=150.0)
    assert len(geo_path) >= 3
    # 모든 중간 경유점이 금지 원(450 + 100 m) 밖이어야 한다
    for lat, lon in geo_path[1:-1]:
        n, e = ned_offset(lat0, lon0, lat, lon)
        assert not point_blocked(float(n), float(e), [CircleObstacle(1500.0, 0.0, 550.0)])


def test_tc_agt_170_bt_mission_plugin_avoids_no_strike():
    """DEC-120: bt_mission 엔트리포인트가 등록되고 MoveTo 시 no_strike 구역을 우회 계획한다."""
    reg = PluginRegistry()
    assert reg.ma_class("bt_mission") is not None

    sc = make_scenario(1, "bt_mission", course_deg=0.0)
    uav = next(e for e in sc.entities if e.id == "uav-001")
    lat0 = uav.initial.position.lat_deg
    lon0 = uav.initial.position.lon_deg
    ns = sc.engagement_criteria.no_strike.add()
    clat, clon = offset_geo(lat0, lon0, 1500.0, 0.0)
    ns.circle.center.lat_deg, ns.circle.center.lon_deg = clat, clon
    ns.circle.radius_m = 450.0

    h = Harness(sc)
    glat, glon = offset_geo(lat0, lon0, 3200.0, 0.0)
    t = c2_pb2.TaskCommand(task_id="avoid-1", assignees=["uav-001"])
    t.move_to.destination.lat_deg = glat
    t.move_to.destination.lon_deg = glon
    t.move_to.destination.alt_m = 1000.0
    send_c2(h.bus, "gcs-01", t, ["uav-001"])
    h.run_s(1.0)

    ma = h.rt.vehicles["uav-001"].ma
    assert len(ma.pilot.legs) >= 2
    assert any(name == "bt_avoid_waypoints" for _, name, _ in h.rt.vehicles["uav-001"].ports.md.records)

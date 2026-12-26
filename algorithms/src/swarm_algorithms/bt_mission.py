"""예제 BT + 회피 경로 계획 MA 플러그인 "bt_mission" (IMP-AGT-064, DEC-120).

Behavior Tree(bt.py)로 [링크 상실 선회] → [no_strike 회피 경로 MoveTo / 임무 수행] → [대기 선회]
우선순위를 결정론적으로 실행한다. 오직 L1 포트(ctx.ports)만 사용한다(DEC-013).
"""

from __future__ import annotations

from swarm.v1 import c2_pb2, vi_pb2
from swarm_api import AgentContext, MissionAutonomy, ParamDef, ParamLayer

from .bt import Action, Condition, Selector, Sequence, Status
from .common import (APPROVAL_PARAMS, LOST_LINK_PARAMS, TRACK_SHARE_PARAMS, Leg, TaskPilot, TrackSharer,
                     turn_radius)
from .planner import plan_avoidance_path


class BtMission(MissionAutonomy):
    """BT + A*/Dubins 회피 경로 계획기 기반 예제 MA."""

    PARAMS = (
        ParamDef("acceptance_m", 80.0, ParamLayer.DECISION, "m", 1.0, 100000.0, "경유점 도달 판정 반경"),
        ParamDef("hold_radius_m", 300.0, ParamLayer.BEHAVIOR, "m", 1.0, 100000.0, "대기 선회 반경"),
        ParamDef("speed_mps", 22.0, ParamLayer.BEHAVIOR, "m/s", 1.0, 500.0, "기본 비행 속도"),
        ParamDef("avoid_margin_m", 150.0, ParamLayer.DECISION, "m", 0.0, 5000.0, "no_strike 회피 여유 거리"),
        ParamDef("grid_step_m", 200.0, ParamLayer.DECISION, "m", 25.0, 5000.0, "A* 격자 간격"),
        *LOST_LINK_PARAMS,
        *APPROVAL_PARAMS,
        *TRACK_SHARE_PARAMS,
    )

    def on_init(self, ctx: AgentContext) -> None:
        p = ctx.params
        self.speed_mps = float(p.get("speed_mps", 22.0))
        self.margin_m = float(p.get("avoid_margin_m", 150.0))
        self.grid_step_m = float(p.get("grid_step_m", 200.0))
        self.pilot = TaskPilot(ctx, float(p.get("acceptance_m", 80.0)), float(p.get("hold_radius_m", 300.0)),
                               self.speed_mps, payload_tasks=True)
        self.tracks = TrackSharer(ctx)
        self._planned_task_id: str = ""
        self._idle_orbiting = False
        self._tree = Selector([
            Sequence([
                Condition(lambda bb: bb["held"], "IsLinkLost"),
                Action(self._act_lost_link, "HoldLostLink"),
            ], "LostLinkBranch"),
            Sequence([
                Condition(lambda bb: bb["task"] is not None, "HasTask"),
                Action(self._act_execute_task, "ExecuteTask"),
            ], "MissionBranch"),
            Action(self._act_idle_hold, "IdleHold"),
        ], "BtMissionRoot")

    def on_params(self, ctx: AgentContext, changed: dict) -> None:
        self.speed_mps = float(ctx.params["speed_mps"])
        self.margin_m = float(ctx.params["avoid_margin_m"])
        self.grid_step_m = float(ctx.params["grid_step_m"])
        self.pilot.acceptance_m = float(ctx.params["acceptance_m"])
        self.pilot.hold_radius_m = float(ctx.params["hold_radius_m"])
        self.pilot.speed_mps = self.speed_mps

    def _act_lost_link(self, bb: dict) -> Status:
        self._idle_orbiting = False
        return Status.RUNNING

    def _act_execute_task(self, bb: dict) -> Status:
        ctx: AgentContext = bb["ctx"]
        nav: vi_pb2.NavigationReport | None = bb["nav"]
        task: c2_pb2.TaskCommand = bb["task"]
        self._idle_orbiting = False
        if nav is None or task.WhichOneof("task") != "move_to":
            return Status.RUNNING
        if self._planned_task_id == task.task_id:
            return Status.RUNNING
        self._planned_task_id = task.task_id
        crit = ctx.ports.mp.engagement_criteria()
        avoid = list(crit.no_strike) if crit is not None else []
        if not avoid:
            return Status.RUNNING
        pos = nav.kinematics.position
        dst = task.move_to.destination
        spd = task.move_to.speed_mps if task.move_to.HasField("speed_mps") else self.speed_mps
        pts = plan_avoidance_path(
            pos.lat_deg, pos.lon_deg, dst.lat_deg, dst.lon_deg,
            avoid_areas=avoid,
            margin_m=self.margin_m,
            grid_step_m=self.grid_step_m,
            min_turn_radius_m=turn_radius(max(spd, 12.0)),
        )
        if len(pts) > 2:
            legs = [Leg("goto", lat, lon, dst.alt_m, spd, self.pilot.acceptance_m) for lat, lon in pts[1:]]
            self.pilot.set_legs(legs, nav)
            ctx.ports.md.record("bt_avoid_waypoints", float(len(legs)))
        return Status.RUNNING

    def _act_idle_hold(self, bb: dict) -> Status:
        nav: vi_pb2.NavigationReport | None = bb["nav"]
        if nav is not None and not self._idle_orbiting:
            self._idle_orbiting = True
            p = nav.kinematics.position
            self.pilot.set_legs([Leg("orbit", p.lat_deg, p.lon_deg, p.alt_m, self.speed_mps,
                                     radius=self.pilot.hold_radius_m)], nav)
        return Status.SUCCESS

    def on_step(self, ctx: AgentContext) -> None:
        self.pilot.step()
        self.tracks.step(self.pilot.tasker.detections)
        nav = ctx.ports.vi.nav()
        bb = {"ctx": ctx, "nav": nav, "held": self.pilot.link.held, "task": self.pilot.tracker.current}
        self._tree.tick(bb)

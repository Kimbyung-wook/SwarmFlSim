"""MP 수신 변환기 (IMP-GW-021, DEC-076). 외부 임무 계획을 내부 RoutePlan·MissionPlan으로 바꾼다.

공개 XSD 구조
- 경로 계획은 위치를 직접 담는다: Plan.Route.Path[].PathSegment[].EndPoint.WayPoint.PointChoice.Point2D.
  세그먼트 순서는 배열이 아니라 FirstInPathSegmentID와 NextPathSegment 연결로 정해진다.
- 임무 계획은 내용을 담지 않고 하위 계획을 ID로 참조한다(SubPlans.RoutePlanID, TaskPlanID 등).
  그래서 임무 계획은 먼저 받은 경로 계획을 참조로 찾아 작업으로 편다.
- 대상은 Applicability.ApplicableToIDs(ALL | NON | PackageID | SystemID의 선택)다.

표현할 수 없는 내용은 임시 규칙을 만들지 않고 ConversionError로 거부한다. 허용 목록 밖의 요소가 있으면
의미를 잃지 않도록 전체를 거부한다. 지원 범위는 README "임무 계획 수신"에 적었다.
"""
from __future__ import annotations

import math
from typing import Iterable

from swarm.v1 import c2_pb2, common_pb2, mp_pb2, vi_pb2
from swarm_api.keys import ENTITY_ID_RE

from .base import ConvContext, ConversionError, Converter, NoOp, label_ok, register, resolve_applicable
from .c2 import task_from_uci

_TOP_ROUTE = {"RoutePlanID", "PlanCommandID", "Plan", "ForPlanningUseOnly", "PlanInputs"}
_PLAN = {"Applicability", "Parts", "Route"}
_ROUTE = {"Detailed", "FirstInRoutePathID", "RouteProjection", "Path", "Remarks"}
_PATH = {"PathID", "PathType", "FirstInPathSegmentID", "PathSegment", "Remarks"}
_SEGMENT = {"PathSegmentID", "Source", "EndPoint", "Locked", "Modified", "Speed", "CivilPathTerminator",
            "NextPathSegment", "Remarks"}
_WAYPOINT = {"PointChoice", "WaypointType"}
_POINT = {"Latitude", "Longitude", "Altitude", "AltitudeReference", "Timestamp"}
_TOP_MISSION = {"MissionPlanID", "MissionPlanCommandID", "Applicability", "SubPlans", "ForPlanningUseOnly",
                "PlanInputs", "Remarks"}
_TOP_TASK_PLAN = {"TaskPlanID", "PlanCommandID", "Plan", "ForPlanningUseOnly", "PlanInputs"}
_TASK_PLAN = {"Applicability", "Parts", "AllocatedTask"}
_TASK_ALLOC = {"Locked", "TaskID"}

_TERMINATORS = {"TF_TrackToFix", "DF_DirectToFix", "IF_InitialFix"}   # 고정점으로 곧장 가는 구간만
_SPEED_REFERENCES = {"GROUNDSPEED", "TRUE_AIRSPEED"}                  # CAS·Mach는 대기 모델이 있어야 바꿀 수 있다


def _only(obj: dict, allowed: Iterable[str], where: str) -> None:
    extra = sorted(set(obj) - set(allowed))
    if extra:
        raise ConversionError(f"{where}: unsupported element(s) {extra}")


def _not_planning_only(data: dict, what: str) -> None:
    if data.get("ForPlanningUseOnly"):   # XSD 주석: 이런 계획은 기능을 일으키면 안 된다
        raise ConversionError(f"{what}: ForPlanningUseOnly plans must not be executed")


def _targets(applicability: dict, ctx: ConvContext, what: str) -> tuple[str, list[str]]:
    """ApplicableToIDs(MA_PackageSystemType 4분기) → (분기, 대상 엔티티 목록) (DEC-128, CR-GW-009).
    PlannedForID는 계획의 사용자(상위 C2일 수 있음)라 대상으로 쓰지 않는다"""
    return resolve_applicable(applicability, ctx, what)


def _key(ref: dict) -> str:
    return str(ref.get("UUID", "")).lower()


def _ordered_segments(path: dict) -> list[dict]:
    """FirstInPathSegmentID부터 NextPathSegment를 따라간다. 끊기거나 순환하거나 남는 세그먼트가 있으면 거부"""
    by_id: dict[str, dict] = {}
    for seg in path["PathSegment"]:
        k = _key(seg["PathSegmentID"])
        if k in by_id:
            raise ConversionError(f"duplicate PathSegmentID {k}")
        by_id[k] = seg
    ordered: list[dict] = []
    seen: set[str] = set()
    current = _key(path["FirstInPathSegmentID"])
    path_id = _key(path["PathID"])
    while True:
        seg = by_id.get(current)
        if seg is None:
            raise ConversionError(f"segment {current} is not in the path")
        if current in seen:
            raise ConversionError(f"segment cycle at {current}")
        seen.add(current)
        ordered.append(seg)
        nxt = seg.get("NextPathSegment")
        if nxt is None:
            break
        if "PathID" in nxt and _key(nxt["PathID"]) != path_id:
            raise ConversionError("NextPathSegment to another path is not supported")
        current = _key(nxt["PathSegmentID"])
    if len(ordered) != len(by_id):
        raise ConversionError(f"{len(by_id) - len(ordered)} segment(s) are not linked from the first segment")
    return ordered


def _speed(seg: dict) -> float | None:
    speed = seg.get("Speed")
    if speed is None:
        return None
    _only(speed, {"SpeedChoice"}, "Speed")
    value = (speed.get("SpeedChoice") or {}).get("SpeedValue")
    if value is None:
        raise ConversionError("only Speed/SpeedChoice/SpeedValue is supported")
    if value["Reference"] not in _SPEED_REFERENCES:
        raise ConversionError(f"speed reference {value['Reference']} is not supported")
    if not math.isfinite(value["Value"]) or value["Value"] <= 0:
        raise ConversionError(f"invalid speed {value['Value']}")
    return float(value["Value"])


def _waypoint(seg: dict) -> vi_pb2.Waypoint:
    _only(seg, _SEGMENT, "PathSegment")
    terminator = seg.get("CivilPathTerminator")
    if terminator is not None and not set(terminator) <= _TERMINATORS:
        raise ConversionError(f"path terminator {sorted(terminator)} is not supported")
    end = seg["EndPoint"]
    if "WayPoint" not in end:
        raise ConversionError(f"EndPoint {sorted(end)} is not supported (only WayPoint)")
    wp = end["WayPoint"]
    _only(wp, _WAYPOINT, "WayPoint")
    if wp["WaypointType"] != "NAV_ONLY":
        raise ConversionError(f"WaypointType {wp['WaypointType']} is not supported")
    if "Point2D" not in wp["PointChoice"]:
        raise ConversionError("only absolute Point2D waypoints are supported")
    p = wp["PointChoice"]["Point2D"]
    _only(p, _POINT, "Point2D")
    if "Altitude" not in p:
        raise ConversionError("waypoint needs Altitude")
    if p.get("AltitudeReference") != "MSL":
        raise ConversionError(f"AltitudeReference must be MSL, got {p.get('AltitudeReference')}")
    out = vi_pb2.Waypoint()
    out.position.lat_deg = math.degrees(p["Latitude"])
    out.position.lon_deg = math.degrees(p["Longitude"])
    out.position.alt_m = float(p["Altitude"])
    speed = _speed(seg)
    if speed is not None:
        out.speed_mps = speed
    return out


def _route_id(ref: dict, ctx: ConvContext) -> str:
    return ctx.ids.internal(ref)


@register
class RoutePlanConverter(Converter):
    proto = "swarm.v1.RoutePlan"

    def from_uci(self, data: dict, ctx: ConvContext) -> tuple[mp_pb2.RoutePlan, list[str]] | NoOp:
        _only(data, _TOP_ROUTE, "RoutePlan")
        _not_planning_only(data, "RoutePlan")
        plan = data["Plan"]
        _only(plan, _PLAN, "Plan")                                # Window 등 시간 조건은 표현할 수 없다
        if plan["Parts"]["RouteType"] != ["PRIMARY"]:
            raise ConversionError(f"RouteType {plan['Parts']['RouteType']} is not supported (only PRIMARY)")
        route = plan["Route"]
        _only(route, _ROUTE, "Route")
        paths = route["Path"]
        if len(paths) != 1:
            raise ConversionError(f"{len(paths)} paths: only one PRIMARY path is supported")
        path = paths[0]
        _only(path, _PATH, "Path")
        if path["PathType"] != "PRIMARY":
            raise ConversionError(f"PathType {path['PathType']} is not supported (only PRIMARY)")
        if _key(route["FirstInRoutePathID"]) != _key(path["PathID"]):
            raise ConversionError("FirstInRoutePathID does not match the path")
        branch, targets = _targets(plan["Applicability"], ctx, "RoutePlan")
        waypoints = [_waypoint(seg) for seg in _ordered_segments(path)]
        if branch == "NON":
            return NoOp("RoutePlan: ApplicableToIDs/NON")
        msg = mp_pb2.RoutePlan(route_id=_route_id(data["RoutePlanID"], ctx),
                               entity_id=targets[0] if len(targets) == 1 else "")
        msg.waypoints.extend(waypoints)
        ctx.routes.put(_key(data["RoutePlanID"]), data["RoutePlanID"].get("Version"), (msg, tuple(targets)))
        return msg, list(targets)


def _route_to_task(route: mp_pb2.RoutePlan, entities: list[str]) -> c2_pb2.TaskCommand:
    """항로점 하나는 이동(move_to), 둘 이상은 항로(route) 작업이다"""
    task = c2_pb2.TaskCommand(task_id=route.route_id, assignees=list(entities))
    if len(route.waypoints) == 1:
        wp = route.waypoints[0]
        task.move_to.destination.CopyFrom(wp.position)
        if wp.HasField("speed_mps"):
            task.move_to.speed_mps = wp.speed_mps
        return task
    for wp in route.waypoints:
        out = task.route.waypoints.add()
        out.position.CopyFrom(wp.position)
        if wp.HasField("speed_mps"):
            out.speed_mps = wp.speed_mps
    return task


@register
class MissionPlanConverter(Converter):
    proto = "swarm.v1.MissionPlan"

    def from_uci(self, data: dict, ctx: ConvContext) -> tuple[mp_pb2.MissionPlan, list[str]] | NoOp:
        _only(data, _TOP_MISSION, "MissionPlan")
        _not_planning_only(data, "MissionPlan")
        branch, targets = _targets(data["Applicability"], ctx, "MissionPlan")
        if branch == "NON":
            return NoOp("MissionPlan: ApplicableToIDs/NON")
        subplans = data.get("SubPlans") or {}
        _only(subplans, {"RoutePlanID", "TaskPlanID"}, "SubPlans")
        route_refs = subplans.get("RoutePlanID") or []
        task_plan_refs = subplans.get("TaskPlanID") or []
        if not route_refs and not task_plan_refs:
            raise ConversionError("MissionPlan has no RoutePlanID or TaskPlanID sub-plan")
        msg = mp_pb2.MissionPlan(plan_id=ctx.ids.internal(data["MissionPlanID"]))
        for ref in route_refs:
            stored = ctx.routes.get(_key(ref), ref.get("Version"))
            if stored is None:
                raise ConversionError(f"RoutePlan {ctx.ids.internal(ref)} was not received (or version differs)")
            route, route_targets = stored
            if not set(targets) <= set(route_targets):
                who = route.entity_id or list(route_targets)
                tgt_desc = targets[0] if len(targets) == 1 else targets
                raise ConversionError(f"RoutePlan {route.route_id} is for {who}, not {tgt_desc}")
            msg.tasks.append(_route_to_task(route, targets))
        for ref in task_plan_refs:
            tp_data = ctx.task_plans.get(_key(ref), ref.get("Version"))
            if tp_data is None:
                raise ConversionError(f"TaskPlanID {ctx.ids.internal(ref)} was not received (or version differs)")
            _only(tp_data, _TOP_TASK_PLAN, "TaskPlan")
            _not_planning_only(tp_data, "TaskPlan")
            tp_plan = tp_data["Plan"]
            _only(tp_plan, _TASK_PLAN, "TaskPlan.Plan")
            tp_branch, tp_targets = _targets(tp_plan["Applicability"], ctx, "TaskPlan")
            if tp_branch == "NON":
                continue
            if not set(targets) <= set(tp_targets):
                raise ConversionError(f"TaskPlan {ctx.ids.internal(ref)} is for {tp_targets}, not {targets}")
            allocs = tp_plan.get("AllocatedTask") or []
            if not allocs:
                raise ConversionError(f"TaskPlan {ctx.ids.internal(ref)} has no AllocatedTask")
            for alloc in allocs:
                _only(alloc, _TASK_ALLOC, "AllocatedTask")
                tref = alloc["TaskID"]
                task_data = ctx.tasks.get(_key(tref), tref.get("Version"))
                if task_data is None:
                    raise ConversionError(
                        f"Task {ctx.ids.internal(tref)} in TaskPlan {ctx.ids.internal(ref)} was not received (or version differs)"
                    )
                msg.tasks.append(task_from_uci(task_data, ctx.ids.internal(tref), list(targets), ctx))
        return msg, list(targets)


# ------------------------------------------------------------------ 임무 계획 변경 요청/상태 (IMP-GW-060, DEC-130(2))
_TOP_PLAN_MOD = {"RequestID", "RequestState", "Source", "Plans", "PlanModificationDetails"}
_PLAN_MOD_DETAILS = {"ForPlanningUseOnly", "ApplicabilityModification", "SubPlansModification"}
_PLAN_MOD_SUB = {"SubPlansAdditions", "SubPlansRetractions"}
_PLAN_MOD_SOURCE_TO_UCI = {
    "AUTO_RETARGET": "PLANNER_SERVICE_AUTONOMOUS",
    "LOST_LINK": "PLANNER_SERVICE_AUTONOMOUS",
    "OPERATOR": "OPERATOR_EDITED",
    "PLANNER_SERVICE_AUTONOMOUS": "PLANNER_SERVICE_AUTONOMOUS",
    "PLANNER_SERVICE_OPERATOR_INITIATED": "PLANNER_SERVICE_OPERATOR_INITIATED",
    "OPERATOR_CREATED": "OPERATOR_CREATED",
    "OPERATOR_EDITED": "OPERATOR_EDITED",
    "EXTERNAL": "EXTERNAL",
}
_PLAN_MOD_SOURCE_FROM_UCI = {
    "PLANNER_SERVICE_AUTONOMOUS": "AUTO_RETARGET",
    "PLANNER_SERVICE_OPERATOR_INITIATED": "OPERATOR",
    "OPERATOR_CREATED": "OPERATOR",
    "OPERATOR_EDITED": "OPERATOR",
    "EXTERNAL": "OPERATOR",
}
_PLAN_MOD_REQ_STATE = {
    common_pb2.COMMAND_STATE_ACCEPTED: "QUEUED",
    common_pb2.COMMAND_STATE_EXECUTING: "PROCESSING",
    common_pb2.COMMAND_STATE_COMPLETED: "COMPLETED",
    common_pb2.COMMAND_STATE_FAILED: "FAILED",
    common_pb2.COMMAND_STATE_CANCELLED: "CANCELED",
    common_pb2.COMMAND_STATE_REJECTED: "REJECTED",
}


@register
class PlanModificationRequestConverter(Converter):
    """양방향 임무 계획 변경 요청 변환기 (IMP-GW-060, DEC-130(2))."""
    proto = "swarm.v1.PlanModificationRequest"
    bidirectional = True

    def to_uci(self, msg: mp_pb2.PlanModificationRequest, ctx: ConvContext) -> dict:
        entity = msg.entity_id or msg.header.source
        req_id = msg.request_id or f"{entity or ctx.gcs}-pmr-{msg.header.seq}"
        plan_id = msg.plan_id or f"plan-{entity or ctx.gcs}"
        src_enum = _PLAN_MOD_SOURCE_TO_UCI.get(msg.source or "AUTO_RETARGET")
        if src_enum is None:
            raise ConversionError(f"PlanModificationRequest: unsupported source {msg.source!r}")

        details: dict = {}
        if entity:
            details["ApplicabilityModification"] = {
                "ApplicabilityAdditions": {"ApplicableToID": ctx.system(entity)}
            }
        sub_mod: dict = {}
        add_ids = [t.task_id for t in msg.added_tasks if t.task_id]
        if add_ids:
            sub_mod["SubPlansAdditions"] = {
                "TaskPlanID": [ctx.ids.ref("task_plan", tid) for tid in add_ids]
            }
        cancel_ids = [tid for tid in msg.cancelled_task_ids if tid]
        if cancel_ids:
            sub_mod["SubPlansRetractions"] = {
                "TaskPlanID": [ctx.ids.ref("task_plan", tid) for tid in cancel_ids]
            }
        if sub_mod:
            details["SubPlansModification"] = sub_mod

        return {
            "RequestID": ctx.ids.ref("request", req_id),
            "RequestState": "NEW",
            "Source": src_enum,
            "Plans": {"MissionPlanID": [ctx.ids.ref("mission_plan", plan_id)]},
            "PlanModificationDetails": details,
        }

    def from_uci(self, data: dict, ctx: ConvContext) -> tuple[mp_pb2.PlanModificationRequest, list[str]]:
        _only(data, _TOP_PLAN_MOD, "PlanModificationRequest")
        req_id = ctx.ids.internal(data["RequestID"])
        if not req_id:
            raise ConversionError("PlanModificationRequest: empty RequestID")
        src_str = _PLAN_MOD_SOURCE_FROM_UCI.get(data.get("Source", ""))
        if src_str is None:
            raise ConversionError(f"PlanModificationRequest: unsupported Source {data.get('Source')!r}")

        plans = data.get("Plans") or {}
        plan_id = ""
        for field in ("MissionPlanID", "TaskPlanID", "RoutePlanID"):
            refs = plans.get(field) or []
            if refs:
                plan_id = ctx.ids.internal(refs[0])
                if plan_id:
                    break
        if not plan_id:
            raise ConversionError("PlanModificationRequest: Plans must reference at least one plan ID")

        details = data.get("PlanModificationDetails") or {}
        _only(details, _PLAN_MOD_DETAILS, "PlanModificationDetails")
        _not_planning_only(details, "PlanModificationRequest")

        app_mod = details.get("ApplicabilityModification") or {}
        app_add = app_mod.get("ApplicabilityAdditions") or {}
        app_to = app_add.get("ApplicableToID")
        if not isinstance(app_to, dict) or not app_to:
            raise ConversionError(
                "PlanModificationRequest: PlanModificationDetails.ApplicabilityModification"
                ".ApplicabilityAdditions.ApplicableToID is required"
            )
        entity = ctx.ids.internal(app_to)
        if not ENTITY_ID_RE.match(entity):
            raise ConversionError(f"PlanModificationRequest: ApplicableToID {entity!r} does not name an entity")
        targets = [entity]

        added_tasks: list[c2_pb2.TaskCommand] = []
        cancelled_ids: list[str] = []
        sub_mod = details.get("SubPlansModification") or {}
        if sub_mod:
            _only(sub_mod, _PLAN_MOD_SUB, "SubPlansModification")
            additions = sub_mod.get("SubPlansAdditions") or {}
            _only(additions, {"RoutePlanID", "TaskPlanID"}, "SubPlansAdditions")
            for ref in additions.get("RoutePlanID") or []:
                stored = ctx.routes.get(_key(ref), ref.get("Version"))
                if stored is None:
                    raise ConversionError(f"PlanModificationRequest: RoutePlan {ctx.ids.internal(ref)} was not received")
                route, _ = stored
                added_tasks.append(_route_to_task(route, targets))
            for ref in additions.get("TaskPlanID") or []:
                tp_data = ctx.task_plans.get(_key(ref), ref.get("Version"))
                if tp_data is not None:
                    _only(tp_data, _TOP_TASK_PLAN, "TaskPlan")
                    _not_planning_only(tp_data, "TaskPlan")
                    allocs = (tp_data.get("Plan") or {}).get("AllocatedTask") or []
                    if not allocs:
                        raise ConversionError(f"PlanModificationRequest: TaskPlan {ctx.ids.internal(ref)} has no AllocatedTask")
                    for alloc in allocs:
                        _only(alloc, _TASK_ALLOC, "AllocatedTask")
                        tref = alloc["TaskID"]
                        task_data = ctx.tasks.get(_key(tref), tref.get("Version"))
                        if task_data is None:
                            raise ConversionError(f"PlanModificationRequest: Task {ctx.ids.internal(tref)} was not received")
                        added_tasks.append(task_from_uci(task_data, ctx.ids.internal(tref), targets, ctx))
                else:
                    task_data = ctx.tasks.get(_key(ref), ref.get("Version"))
                    if task_data is None:
                        raise ConversionError(
                            f"PlanModificationRequest: TaskPlanID {ctx.ids.internal(ref)} was not received"
                        )
                    added_tasks.append(task_from_uci(task_data, ctx.ids.internal(ref), targets, ctx))

            retractions = sub_mod.get("SubPlansRetractions") or {}
            _only(retractions, {"RoutePlanID", "TaskPlanID"}, "SubPlansRetractions")
            for field in ("TaskPlanID", "RoutePlanID"):
                for ref in retractions.get(field) or []:
                    tid = ctx.ids.internal(ref)
                    if tid:
                        cancelled_ids.append(tid)

        reason = "cancel request" if data.get("RequestState") == "CANCEL" else ""
        msg = mp_pb2.PlanModificationRequest(
            request_id=req_id,
            plan_id=plan_id,
            entity_id=entity,
            source=src_str,
            reason=reason,
            added_tasks=added_tasks,
            cancelled_task_ids=cancelled_ids,
        )
        return msg, targets


@register
class PlanModificationStatusConverter(Converter):
    """임무 계획 변경 요청 상태 송신 변환기 (IMP-GW-060, DEC-130(2), ActionRequest-2)."""
    proto = "swarm.v1.PlanModificationStatus"

    def to_uci(self, msg: mp_pb2.PlanModificationStatus, ctx: ConvContext) -> dict:
        if not msg.request_id:
            raise ConversionError("PlanModificationStatus: request_id is empty")
        uci_state = _PLAN_MOD_REQ_STATE.get(msg.state)
        if uci_state is None:
            raise ConversionError(f"PlanModificationStatus: unsupported CommandState {msg.state}")
        out: dict = {
            "RequestID": ctx.ids.ref("request", msg.request_id),
            "RequestProcessingState": uci_state,
        }
        if uci_state in ("REJECTED", "FAILED", "CANCELED") and msg.reason:
            out["RequestProcessingStateReason"] = {
                "Reason": "CAPABILITY_PERFORMANCE",
                "Description": label_ok(msg.reason),
            }
        return out

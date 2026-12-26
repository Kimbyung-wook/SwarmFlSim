"""MA 공용 부품 (IMP-AGT-011, IMP-AGT-016~017, IMP-AGT-038, IMP-AGT-046~047, IMP-AGT-051, IMP-AGT-060): 작업 추적·승인,
작업 → 비행 구간, PeerStatus, TrackShare, 링크 상실 행동, 비행 명령 ID, MS 임무 수행(PayloadTasker, DEC-106).

플러그인은 ctx.ports로만 송수신한다 (DEC-013). 여기 함수들도 ctx 밖의 상태를 보지 않는다.
"""

import json
import math
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from google.protobuf.descriptor import FieldDescriptor
from google.protobuf.message import Message

from swarm.v1 import c2_pb2, common_pb2, entity_pb2, mp_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_api import AgentContext, ParamDef, ParamLayer
from swarm_api.geo import G_MPS2, ned_offset, offset_geo, wrap_pi
from swarm_api.racetrack import path_error

S = common_pb2
PILOT_TASKS = ("move_to", "hold", "return_to_base", "search_area", "route")
MS_TASKS = ("track", "jam", "strike")          # PayloadTasker가 수행하는 작업 (DEC-106)
SEARCH_RESULT_CONTENT_TYPE = "application/vnd.swarm.search-result+json"  # IMP-AGT-080 (DEC-141)

# 링크 상실 행동 변수 (DEC-078). 내장 MA는 PARAMS에 이 묶음을 더한다
LOST_LINK_POLICIES = {
    "hold_until_command": c2_pb2.LOST_LINK_POLICY_HOLD_UNTIL_COMMAND,
    "resume_on_recovery": c2_pb2.LOST_LINK_POLICY_RESUME_ON_RECOVERY,
    "continue": c2_pb2.LOST_LINK_POLICY_CONTINUE,
}
LOST_LINK_PARAMS = (
    ParamDef("lost_link_timeout_s", 5.0, ParamLayer.DECISION, "s", 0.1, 86400.0,
             "마지막 GcsHeartbeat 수신 후 링크 상실로 판단할 모의 시간"),
    ParamDef("lost_link_recover_hold_s", 5.0, ParamLayer.DECISION, "s", 0.0, 86400.0,
             "상실 뒤 Heartbeat를 다시 받고 이 모의 시간 동안 다시 상실되지 않아야 복구로 확정 (DEC-101). 0 = 받은 틱에 바로"),
    ParamDef("lost_link_recover_gap_s", 2.0, ParamLayer.DECISION, "s", 0.01, 86400.0,
             "복구 대기 중 Heartbeat 간격 상한. 넘으면 대기를 버리고 상실 행동 유지 (DEC-105)"),
    ParamDef("lost_link_policy", "hold_until_command", ParamLayer.DECISION,
             description="작업에 정책이 없을 때의 링크 상실 행동", choices=tuple(LOST_LINK_POLICIES)),
)

# 실행 전 GCS 승인 (IMP-AGT-046, DEC-088, DEC-075). 기본은 승인 없이 바로 수행한다
ENGAGEMENT_TASKS = ("strike",)   # EngagementCriteria.require_approval이 참이면 승인을 받는 작업
APPROVAL_PARAMS = (
    ParamDef("approval_tasks", "", ParamLayer.DECISION,
             description="실행 전 GCS 승인(ApprovalRequest)을 받을 작업 종류, 쉼표 구분(예: move_to,hold). 빈 값 = 없음"),
    ParamDef("approval_timeout_s", 0.0, ParamLayer.DECISION, "s", 0.0, 86400.0,
             "승인 응답을 기다리는 모의 시간, 넘으면 REJECTED. 0 = 무한"),
)
# 탐지 표적 공유 (IMP-AGT-047, DEC-088). 0이면 공유하지 않고 detections()도 건드리지 않는다
TRACK_SHARE_PARAMS = (
    ParamDef("track_share_hz", 0.0, ParamLayer.BEHAVIOR, "Hz", 0.0, 50.0,
             "자기 탐지를 TrackShare(MA_Entity)로 피어·GCS에 브로드캐스트하는 주기. 0 = 끔"),
)
# MS 임무 수행 (IMP-AGT-060, DEC-106). waypoint와 formation 리더가 PARAMS에 더한다
PAYLOAD_TASK_PARAMS = (
    ParamDef("track_standoff_m", 1500.0, ParamLayer.BEHAVIOR, "m", 10.0, 100000.0,
             "Track 작업에서 표적 위치 둘레를 도는 선회 반경"),
    ParamDef("track_acquire_timeout_s", 60.0, ParamLayer.DECISION, "s", 0.1, 86400.0,
             "Track·Strike 시작 뒤 이 모의 시간 안에 표적 위치를 못 얻으면 FAILED(target not found)"),
    ParamDef("track_lost_s", 30.0, ParamLayer.DECISION, "s", 0.1, 86400.0,
             "Track 중 표적 위치 갱신(자기 Detection·받은 TrackShare)이 이 모의 시간을 넘게 없으면 FAILED(target lost)"),
    ParamDef("strike_range_m", 3000.0, ParamLayer.DECISION, "m", 1.0, 100000.0,
             "Strike 작업에서 WEZ가 없을 때 교전 기준을 확인하고 발사하는 표적까지의 거리"),
)
# 탐색 패턴(DEC-116) + COP 융합·자율 재배정(DEC-117)
SEARCH_AND_COP_PARAMS = (
    ParamDef("search_pattern", "auto", ParamLayer.BEHAVIOR,
             description="SearchArea 탐색 패턴(DEC-116): auto(다기체·다각형 lawnmower, 단독 원 orbit) | lawnmower | orbit",
             choices=("auto", "lawnmower", "orbit")),
    ParamDef("search_swath_m", 0.0, ParamLayer.BEHAVIOR, "m", 0.0, 50000.0,
             "Lawnmower 탐색 폭(m). 0이면 고도와 카메라 FOV에서 자동 산출 (DEC-116)"),
    ParamDef("cop_expiry_s", 30.0, ParamLayer.DECISION, "s", 1.0, 86400.0,
             "CopFusion 트랙 만료 모의 시간 (DEC-117)"),
    ParamDef("auto_retarget", False, ParamLayer.DECISION,
             description="COP에 미할당 적 표적이 탐지되면 자율 추적/교전으로 전환 (DEC-117)"),
    ParamDef("auto_retarget_mode", "track", ParamLayer.DECISION,
             description="auto_retarget 자율 전환 임무 종류 (DEC-117)", choices=("track", "strike")),
)


def send_notification(ctx: AgentContext, kind: int, severity: int, message: str,
                      related_id: str = "", subject_ids: Iterable[str] | None = None, seq: int = 0) -> None:
    """DEC-122: 핵심 운용 사건을 SystemNotification(MA_SystemNotification)으로 GCS에 발행한다. 일반 명령 Ack 용도 금지."""
    subs = list(subject_ids) if subject_ids else [ctx.entity_id]
    # ASCII 제한 준수 (DEC-111 봉투 호환)
    ascii_msg = message.encode("ascii", "replace").decode("ascii")[:240]
    nid = f"{ctx.entity_id}-notif-{kind}-{seq}" if seq else f"{ctx.entity_id}-notif-{kind}-{ctx.frame}"
    ctx.ports.c2.send(c2_pb2.SystemNotification(
        notification_id=nid,
        kind=kind,
        severity=severity,
        subject_ids=subs,
        message=ascii_msg,
        related_id=related_id,
    ))


def send_plan_modification_request(
    ctx: AgentContext,
    source: str,
    reason: str,
    *,
    plan_id: str = "",
    request_id: str = "",
    added_tasks: Iterable[c2_pb2.TaskCommand] = (),
    cancelled_task_ids: Iterable[str] = (),
) -> mp_pb2.PlanModificationRequest | None:
    """IMP-AGT-089 (DEC-130(2)): 기체 자율 재계획(AUTO_RETARGET/LOST_LINK)을 MP 포트로 보고한다."""
    mp_send = getattr(ctx.ports.mp, "send", None)
    if mp_send is None:
        return None
    if not plan_id:
        mp = ctx.ports.mp.mission_plan()
        plan_id = mp.plan_id if mp is not None and mp.plan_id else f"plan-{ctx.entity_id}"
    if not request_id:
        request_id = f"{ctx.entity_id}-pmr-{source.lower()}-{ctx.frame}"
    ascii_reason = reason.encode("ascii", "replace").decode("ascii")[:240]
    req = mp_pb2.PlanModificationRequest(
        request_id=request_id,
        plan_id=plan_id,
        entity_id=ctx.entity_id,
        source=source,
        reason=ascii_reason,
        added_tasks=list(added_tasks),
        cancelled_task_ids=list(cancelled_task_ids),
    )
    req.header.correlation_id = request_id
    mp_send(req)
    ctx.ports.md.record("plan_mod_req", source)
    return req


def send_plan_modification_status(
    ctx: AgentContext,
    request_id: str,
    plan_id: str,
    state: int,
    reason: str = "",
) -> mp_pb2.PlanModificationStatus | None:
    """IMP-AGT-089 (DEC-130(2)): 수신한 PlanModificationRequest 처리 결과를 MP 포트로 회신한다."""
    mp_send = getattr(ctx.ports.mp, "send", None)
    if mp_send is None:
        return None
    ascii_reason = reason.encode("ascii", "replace").decode("ascii")[:240]
    st = mp_pb2.PlanModificationStatus(
        request_id=request_id,
        plan_id=plan_id,
        entity_id=ctx.entity_id,
        state=state,
        reason=ascii_reason,
    )
    st.header.correlation_id = request_id
    mp_send(st)
    return st


def send_search_result_payload(
    ctx: AgentContext,
    task: c2_pb2.TaskCommand,
    event: str,
    target_ids: Sequence[str],
    seq: int,
) -> None:
    """IMP-AGT-080 (DEC-141): SearchArea 탐색 결과 요약을 DataPayloadTx(MA_TxDataPayloadCommand)로 GCS에 전송한다."""
    lat, lon = area_centroid(task.search_area.area)
    sorted_targets = sorted(dict.fromkeys(t for t in target_ids if t))
    body = {
        "area_center": {"lat_deg": round(lat, 6), "lon_deg": round(lon, 6)},
        "detected_count": len(sorted_targets),
        "entity_id": ctx.entity_id,
        "event": event,
        "frame": ctx.frame,
        "sim_time_s": round(ctx.sim_time_s, 3),
        "target_ids": sorted_targets,
        "task_id": task.task_id,
    }
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    summary = (
        f"search {task.task_id} {event} by {ctx.entity_id}: {len(sorted_targets)} target(s)"
    ).encode("ascii", "replace").decode("ascii")[:240]
    tx = c2_pb2.DataPayloadTx(
        command_id=f"{ctx.entity_id}-dms-{task.task_id}-{seq}",
        content_type=SEARCH_RESULT_CONTENT_TYPE,
        payload=raw,
        summary=summary,
    )
    tx.header.correlation_id = task.task_id
    ctx.ports.c2.send(tx)


def apply_group_assignment(
    ctx: AgentContext,
    msg: c2_pb2.GroupAssignment,
    current_group: str,
    current_members: list[str],
    current_leader: str,
) -> tuple[str, list[str], str, bool, bool]:
    """DEC-118: GroupAssignment(MA_PackageManagementCommand) 처리 및 GroupAssignmentStatus 응답.

    반환: (new_group, new_members, new_leader, election_requested, accepted)
    """
    ct = msg.change_type or c2_pb2.PACKAGE_CHANGE_TYPE_FORM_NEW
    members = [m for m in msg.members if m]
    cid = msg.command_id or f"{ctx.entity_id}-grp-{ctx.frame}"
    gid = msg.group_id or current_group

    def _reply(state: int, reason: str = "") -> None:
        st = c2_pb2.GroupAssignmentStatus(command_id=cid, group_id=gid, state=state, reason=reason)
        st.header.correlation_id = cid
        ctx.ports.c2.send(st)

    if ct != c2_pb2.PACKAGE_CHANGE_TYPE_REQUEST_ELECTION and not members and ct != c2_pb2.PACKAGE_CHANGE_TYPE_UPDATE_LEADER:
        _reply(S.COMMAND_STATE_REJECTED, "empty members")
        return current_group, current_members, current_leader, False, False

    if ct == c2_pb2.PACKAGE_CHANGE_TYPE_FORM_NEW:
        if not gid:
            _reply(S.COMMAND_STATE_REJECTED, "empty group_id")
            return current_group, current_members, current_leader, False, False
        new_members = list(dict.fromkeys(members))
        new_leader = msg.leader if msg.leader and msg.leader in new_members else sorted(new_members)[0]
        _reply(S.COMMAND_STATE_ACCEPTED)
        if ctx.entity_id in new_members:
            return gid, new_members, new_leader, False, True
        if gid == current_group:
            return "", [], "", False, True
        return current_group, current_members, current_leader, False, True

    if ct == c2_pb2.PACKAGE_CHANGE_TYPE_JOIN:
        if not gid:
            _reply(S.COMMAND_STATE_REJECTED, "empty group_id")
            return current_group, current_members, current_leader, False, False
        _reply(S.COMMAND_STATE_ACCEPTED)
        if ctx.entity_id in members or gid == current_group:
            merged = list(dict.fromkeys([*(current_members if gid == current_group else []), *members]))
            if ctx.entity_id not in merged:
                merged.append(ctx.entity_id)
            new_leader = current_leader if current_leader in merged else sorted(merged)[0]
            return gid, merged, new_leader, False, True
        return current_group, current_members, current_leader, False, True

    if ct == c2_pb2.PACKAGE_CHANGE_TYPE_LEAVE:
        _reply(S.COMMAND_STATE_ACCEPTED)
        if gid and current_group and gid != current_group:
            return current_group, current_members, current_leader, False, True
        if ctx.entity_id in members:
            return "", [], "", False, True
        rem = [m for m in current_members if m not in members]
        new_leader = current_leader if current_leader in rem else (sorted(rem)[0] if rem else "")
        return current_group, rem, new_leader, False, True

    if ct == c2_pb2.PACKAGE_CHANGE_TYPE_UPDATE_LEADER:
        target_leader = msg.leader or (members[0] if members else "")
        if not target_leader:
            _reply(S.COMMAND_STATE_REJECTED, "empty leader")
            return current_group, current_members, current_leader, False, False
        _reply(S.COMMAND_STATE_ACCEPTED)
        if not gid or gid == current_group:
            merged = list(dict.fromkeys([*current_members, *members, target_leader])) if current_members else list(dict.fromkeys([*members, target_leader]))
            return gid or current_group, merged, target_leader, False, True
        return current_group, current_members, current_leader, False, True

    if ct == c2_pb2.PACKAGE_CHANGE_TYPE_REQUEST_ELECTION:
        _reply(S.COMMAND_STATE_ACCEPTED)
        trigger = (not gid or gid == current_group) and (not members or ctx.entity_id in members)
        return current_group, current_members, current_leader, trigger, True

    _reply(S.COMMAND_STATE_REJECTED, f"unsupported change_type {ct}")
    return current_group, current_members, current_leader, False, False


def lawnmower_waypoints(
    area,
    alt_m: float = 500.0,
    swath_m: float = 0.0,
    assignees: Sequence[str] = (),
    entity_id: str = "",
    hfov_deg: float = 60.0,
    min_turn_m: float = 150.0,
) -> list[tuple[float, float]]:
    """DEC-116: 원/다각형 영역에 대한 왕복(lawnmower) 탐색 웨이포인트 생성 및 다기체 스트립 분할.

    assignees가 2대 이상이고 entity_id가 포함되면 ID 사전순으로 영역을 N개 동서 스트립으로 자동 분할한다.
    """
    c_lat, c_lon = area_centroid(area)
    shape = area.WhichOneof("shape")
    if shape == "circle":
        r = float(area.circle.radius_m)
        n_min, n_max, e_min, e_max = -r, r, -r, r
        poly_ned: list[tuple[float, float]] = []
    else:
        poly_ned = [(float(n), float(e)) for v in area.polygon.vertices
                    for n, e in (ned_offset(c_lat, c_lon, v.lat_deg, v.lon_deg),)]
        if len(poly_ned) < 3:
            return [(c_lat, c_lon)]
        ns = [p[0] for p in poly_ned]
        es = [p[1] for p in poly_ned]
        n_min, n_max, e_min, e_max = min(ns), max(ns), min(es), max(es)

    # 다기체 자동 스트립 분할 (DEC-116)
    ordered = sorted(dict.fromkeys(a for a in assignees if a))
    if len(ordered) > 1 and entity_id in ordered:
        idx = ordered.index(entity_id)
        span_e = e_max - e_min
        strip_w = span_e / len(ordered)
        e_lo = e_min + idx * strip_w
        e_hi = e_lo + strip_w
    else:
        e_lo, e_hi = e_min, e_max

    # 카메라 FOV + 고도 기반 탐색 폭 (기본 20% 중첩)
    if swath_m <= 0.0:
        swath = 2.0 * max(alt_m, 200.0) * math.tan(math.radians(max(10.0, min(hfov_deg, 140.0)) * 0.5)) * 0.8
    else:
        swath = float(swath_m)
    step_e = max(swath, min_turn_m)

    width_e = max(e_hi - e_lo, 0.0)
    n_lanes = max(1, int(math.ceil(width_e / step_e)))
    lane_w = width_e / n_lanes if n_lanes > 0 else 0.0

    def _n_span_at_e(e_val: float) -> tuple[float, float] | None:
        if shape == "circle":
            r = float(area.circle.radius_m)
            rem = r * r - e_val * e_val
            if rem <= 0.0:
                return None
            half_n = math.sqrt(rem)
            return -half_n, half_n
        # 다각형 세로선 e = e_val 교점 계산
        hits: list[float] = []
        m = len(poly_ned)
        for i in range(m):
            n1, e1 = poly_ned[i - 1]
            n2, e2 = poly_ned[i]
            if (e1 <= e_val < e2) or (e2 <= e_val < e1):
                t = (e_val - e1) / (e2 - e1)
                hits.append(n1 + t * (n2 - n1))
            elif abs(e1 - e_val) < 1e-6 and abs(e2 - e_val) < 1e-6:
                hits.extend((n1, n2))
        if len(hits) < 2:
            return None
        return min(hits), max(hits)

    pts_ned: list[tuple[float, float]] = []
    for k in range(n_lanes):
        e_val = e_lo + (k + 0.5) * lane_w if lane_w > 0.0 else 0.5 * (e_lo + e_hi)
        span = _n_span_at_e(e_val)
        if span is None:
            continue
        lo_n, hi_n = span
        if k % 2 == 0:
            pts_ned.append((lo_n, e_val))
            if hi_n - lo_n > 10.0:
                pts_ned.append((hi_n, e_val))
        else:
            pts_ned.append((hi_n, e_val))
            if hi_n - lo_n > 10.0:
                pts_ned.append((lo_n, e_val))

    if not pts_ned:
        pts_ned = [(0.5 * (n_min + n_max), 0.5 * (e_lo + e_hi))]
    return [offset_geo(c_lat, c_lon, n, e) for n, e in pts_ned]


def area_centroid(area) -> tuple[float, float]:
    if area.WhichOneof("shape") == "circle":
        return area.circle.center.lat_deg, area.circle.center.lon_deg
    vs = area.polygon.vertices
    return sum(v.lat_deg for v in vs) / len(vs), sum(v.lon_deg for v in vs) / len(vs)


def area_circle(area) -> tuple[float, float, float]:
    """정찰 원(중심 위도, 경도, 반경 m). 다각형은 중심에서 가장 먼 꼭짓점까지를 반경으로 둔다"""
    if area.WhichOneof("shape") == "circle":
        c = area.circle
        return c.center.lat_deg, c.center.lon_deg, c.radius_m
    lat, lon = area_centroid(area)
    r = 0.0
    for v in area.polygon.vertices:
        n, e = ned_offset(lat, lon, v.lat_deg, v.lon_deg)
        r = max(r, math.hypot(float(n), float(e)))
    return lat, lon, r


@dataclass
class Goal:
    task_id: str
    kind: str                 # move_to | hold | return_to_base | search_area
    lat: float = 0.0
    lon: float = 0.0
    alt: float = 0.0          # 0이면 현재 고도 유지
    speed: float | None = None
    # hold (DEC-033)
    has_center: bool = False  # False면 작업을 시작한 위치에서 선회
    radius: float | None = None
    duration: float | None = None  # None이면 다음 명령까지
    direction: int = vi_pb2.TURN_DIRECTION_UNSPECIFIED
    racetrack: tuple[float, float] | None = None  # (직선 구간 길이 m, 축 방향 deg), DEC-034


class PlanWatcher:
    """MP 포트의 MissionPlan 중 아직 처리하지 않은 plan_id만 내준다 (DEC-076). 같은 plan_id는 내용이 달라도 다시 내주지 않는다.

    포트를 소비하지 않으므로 MA 안의 여러 부품이 각자 하나씩 둔다. 틱 안에서 부르므로 lockstep에서 결정적이다.
    """

    def __init__(self, ctx: AgentContext):
        self.ctx = ctx
        self.initial = ctx.ports.mp.mission_plan()      # 초기화 때 이미 있던 계획
        self._seen = {self.initial.plan_id} if self.initial is not None else set()

    def poll(self) -> mp_pb2.MissionPlan | None:
        plan = self.ctx.ports.mp.mission_plan()
        if plan is None or plan.plan_id in self._seen:
            return None
        self._seen.add(plan.plan_id)
        return plan


class CommandIds:
    """같은 목적의 FlightCommand 흐름에 command_id를 낸다 (IMP-AGT-051, D-37).

    흐름이 이어지는 동안 current()는 같은 ID를 돌려줘 FA가 목표만 갱신한다. 다른 명령으로 바뀌었거나(선회·작업 명령)
    흐름을 다시 시작할 때 end()를 부르면 다음 current()는 새 ID다. 끝 상태(취소·거부)에 이른 ID를 다시 쓰지 않기 위해서다.
    첫 ID는 base 그대로, 같은 base의 다음 흐름은 base-2, base-3 순이다.
    """

    def __init__(self) -> None:
        self._n: dict[str, int] = {}
        self._id: str | None = None
        self._base = ""

    def current(self, base: str) -> str:
        if self._id is None or self._base != base:
            n = self._n.get(base, 0) + 1
            self._n[base] = n
            self._id, self._base = (base if n == 1 else f"{base}-{n}"), base
        return self._id

    def new(self, base: str) -> str:
        """한 번 보내고 마는 명령의 ID. 지금 흐름을 끝내고 새 ID를 낸다"""
        self.end()
        return self.current(base)

    def end(self) -> None:
        self._id = None


class LinkMonitor:
    """C2 포트로 받은 GcsHeartbeat로만 GCS 링크 상실을 판단한다 (DEC-078, DEC-013, DEC-101).

    첫 Heartbeat 뒤부터 감시한다. 마지막 수신 후 lost_link_timeout_s를 넘으면 상실이다. 상실 중 다시 받으면 복구 대기에 들어가고,
    그 뒤 lost_link_recover_hold_s 동안 Heartbeat 간격이 lost_link_recover_gap_s 이하로 이어지면 복구로 확정한다(DEC-101, DEC-105).
    대기 중 간격이 그보다 길어지면(다시 상실된 경우 포함) 대기를 버리고 상실 상태를 이어 간다("lost"를 다시 내지 않는다).
    다음 Heartbeat에서 대기를 새로 시작한다. 확정 전까지 lost는 참이다. 시각은 틱의 모의 시간이고 메시지 순서와 무관하므로
    lockstep에서 결정적이다. 행동을 직접 정하는 사용자 MA는 이 부품만 써도 된다.
    """

    def __init__(self, ctx: AgentContext):
        self.ctx = ctx
        self.last_us: int | None = None     # 마지막 수신 틱의 모의 시각
        self.lost = False
        self.recover_from_us: int | None = None   # 상실 중 Heartbeat를 다시 받은 첫 틱 (복구 대기, DEC-101)

    def update(self, msgs: Iterable[Message]) -> str:
        """이번 틱의 C2 메시지를 보고 "lost" | "recovered" | "" 를 돌려준다"""
        now_us = round(self.ctx.sim_time_s * 1e6)
        heard = any(isinstance(m, c2_pb2.GcsHeartbeat) for m in msgs)
        if heard:
            self.last_us = now_us
        if self.last_us is None:
            return ""
        event = ""
        timed_out = now_us - self.last_us > round(float(self.ctx.params.get("lost_link_timeout_s", 5.0)) * 1e6)
        if self.lost:
            hold_us = round(float(self.ctx.params.get("lost_link_recover_hold_s", 5.0)) * 1e6)
            gap_us = round(float(self.ctx.params.get("lost_link_recover_gap_s", 2.0)) * 1e6)
            if self.recover_from_us is not None and (timed_out or now_us - self.last_us > gap_us):
                self.recover_from_us = None                      # 간격 초과 (DEC-105). 확정 판정보다 먼저 본다
                self.ctx.ports.md.record("link_state", "recover_aborted")
            elif heard and self.recover_from_us is None:
                self.recover_from_us = now_us
                if hold_us > 0:
                    self.ctx.ports.md.record("link_state", "recovering")
            if self.recover_from_us is not None and now_us - self.recover_from_us >= hold_us:
                self.lost, self.recover_from_us, event = False, None, "recovered"
        elif timed_out:
            self.lost, event = True, "lost"
        if event:
            self.ctx.ports.md.record("link_state", event)
        return event


class LostLinkGuard:
    """링크 상실 정책(DEC-078)을 판단한다. MA는 update()의 결과대로 비행만 바꾼다.

    - "hold": 이번 틱에 제자리 선회를 시작한다. 끝날 때까지 작업 진행과 대기 작업 시작을 멈춘다
    - "resume": 선회를 끝내고 중단한 비행으로 돌아간다. 작업이 없으면 상실 전 비행 상태로 돌아간다 (D-32)

    정책은 상실 순간의 현재 작업 lost_link_policy, 없으면(UNSPECIFIED, 작업 없음) MA 변수 lost_link_policy다.
    선회 중 받은 새 작업 명령은 링크 상태와 무관하게 선회를 끝낸다. 새 작업은 취소 명령이 아니라 수락된 TaskCommand·실행 중 계획·단독 RoutePlan이다.
    tracker가 없는 MA와 작업 밖의 명령(FormationCommand)은 release()로 알린다. ctx.ports.md에 link_state·lost_link_policy·lost_link_action을 남긴다.
    """

    def __init__(self, ctx: AgentContext, tracker: "TaskTracker | None" = None):
        self.ctx = ctx
        self.tracker = tracker
        self.monitor = LinkMonitor(ctx)
        self.held = False
        self.policy = c2_pb2.LOST_LINK_POLICY_UNSPECIFIED     # 지금 선회의 정책
        self._released = False
        self._commands = 0
        self._orbits = 0
        self._pmr_n = 0

    @property
    def lost(self) -> bool:
        return self.monitor.lost

    def resolve_policy(self) -> int:
        task = self.tracker.current if self.tracker is not None else None
        if task is not None and task.lost_link_policy != c2_pb2.LOST_LINK_POLICY_UNSPECIFIED:
            return task.lost_link_policy
        default = LOST_LINK_POLICIES["hold_until_command"]
        return LOST_LINK_POLICIES.get(str(self.ctx.params.get("lost_link_policy", "")), default)

    def release(self) -> None:
        """tracker가 세지 않는 새 명령을 받았다"""
        self._released = True

    def _action(self, name: str) -> None:
        self.ctx.ports.md.record("lost_link_action", name)

    def _leave(self, why: str) -> str:
        self.held = False
        if self.tracker is not None:
            self.tracker.paused = False
        self._action(why)
        return "resume"

    def update(self, msgs: Iterable[Message], nav_ok: bool = True) -> str:
        """이번 틱의 C2 메시지(TaskTracker가 처리한 뒤)를 받아 "hold" | "resume" | "" 를 돌려준다"""
        if not nav_ok:
            return ""
        commands = self.tracker.commands if self.tracker is not None else 0
        fresh = self._released or commands != self._commands
        self._released, self._commands = False, commands
        event = self.monitor.update(msgs)
        if event == "lost":
            send_notification(self.ctx, c2_pb2.NOTIFICATION_KIND_LINK_LOST,
                              c2_pb2.NOTIFICATION_SEVERITY_WARNING, "gcs link lost", "gcs")
        elif event == "recovered":
            send_notification(self.ctx, c2_pb2.NOTIFICATION_KIND_LINK_RECOVERED,
                              c2_pb2.NOTIFICATION_SEVERITY_INFORMATIONAL, "gcs link recovered", "gcs")
        if self.held:
            if fresh:
                return self._leave("command")
            if event == "recovered":
                if self.policy == c2_pb2.LOST_LINK_POLICY_RESUME_ON_RECOVERY:
                    return self._leave("resume")
                self._action("keep_hold")
            return ""
        if event != "lost":
            return ""
        policy = self.resolve_policy()
        self.ctx.ports.md.record("lost_link_policy", next(k for k, v in LOST_LINK_POLICIES.items() if v == policy))
        if policy == c2_pb2.LOST_LINK_POLICY_CONTINUE:
            self._action("continue")
            return ""
        if fresh:                       # 같은 틱에 받은 새 명령이 우선한다
            self._action("command")
            return ""
        self.held, self.policy = True, policy
        if self.tracker is not None:
            self.tracker.paused = True
        self._action("hold")
        self._pmr_n += 1
        send_plan_modification_request(
            self.ctx,
            "LOST_LINK",
            "gcs link lost -> hold",
            request_id=f"{self.ctx.entity_id}-lost-link-pmr-{self._pmr_n}",
        )
        return "hold"

    def orbit_here(self, nav: vi_pb2.NavigationReport, radius_m: float, speed_mps: float | None = None) -> None:
        """지금 위치·고도를 중심으로 선회한다. 반경은 그 속력의 최소 선회 반경 × 1.3 이상"""
        k = nav.kinematics
        self._orbits += 1
        cmd = vi_pb2.FlightCommand(command_id=f"{self.ctx.entity_id}-lost-link-{self._orbits}")
        v = speed_mps if speed_mps is not None else math.hypot(k.velocity_ned_mps.x, k.velocity_ned_mps.y)
        o = cmd.curve.orbit
        o.center.CopyFrom(k.position)
        o.radius_m = max(radius_m, 1.3 * turn_radius(max(v, 12.0)))
        o.direction = vi_pb2.TURN_DIRECTION_CW
        if speed_mps is not None:
            o.speed_mps = speed_mps
        self.ctx.ports.vi.command(cmd)


def assigned_task(ctx: AgentContext, msg: Message) -> bool:
    """이 기체에 온 새 작업 명령인가(취소 제외). 작업을 수행하지 않는 MA가 선회를 끝낼 때 쓴다"""
    return isinstance(msg, c2_pb2.TaskCommand) and not msg.cancel and ctx.entity_id in msg.assignees


class TaskTracker:
    """MissionPlan 작업을 순서대로, C2 TaskCommand는 받는 즉시(현재 작업을 밀어내고) 처리한다.

    상태는 TaskStatus로 통제 GCS에 보낸다. 지원하지 않거나 잘못된 작업은 C2, 실행 중 받은 계획,
    시작 계획 모두 REJECTED다. 시작 계획의 거부는 첫 update()에서 보낸다 (O-45). 실행 중 받은 새 계획은 C2처럼 현재 작업을 밀어내고 대기열을 교체한다 (DEC-076).
    """

    def __init__(self, ctx: AgentContext, supported: tuple[str, ...] = ("move_to", "hold", "return_to_base")):
        self.ctx = ctx
        self.supported = supported
        self.queue: deque[c2_pb2.TaskCommand] = deque()
        self.current: c2_pb2.TaskCommand | None = None
        self.home: tuple[float, float, float] | None = None
        self.changed = False  # 현재 작업이 바뀌었으면 True. 호출자가 지운다
        self.quiet: c2_pb2.TaskCommand | None = None   # 상태를 보고하지 않는 작업(단독 RoutePlan, D-29)
        self.plan_task_ids: set[str] = set()           # 지금까지 받은 계획의 task_id
        self.commands = 0                              # 수락한 새 명령 수 (LostLinkGuard가 본다)
        self.paused = False                            # 링크 상실 선회 중: 대기 작업을 시작하지 않는다
        # 승인 대기 (IMP-AGT-046): (request_id, 작업, 요청한 모의 시각 us). 승인되면 C2 명령처럼 시작한다
        self.awaiting: tuple[str, c2_pb2.TaskCommand, int] | None = None
        self._approval_n = 0
        self._handled_pmrs: set[str] = set()
        # 시작 계획에서 거른 작업: 첫 update()에서 REJECTED로 보고한다 (O-45, 실행 중 계획·C2와 같은 규칙)
        self._initial_rejects: list[tuple[c2_pb2.TaskCommand, str]] = []
        self.plans = PlanWatcher(ctx)
        if self.plans.initial is not None:
            self.plan_task_ids.update(t.task_id for t in self.plans.initial.tasks)
            for t in self.plans.initial.tasks:
                kind = t.WhichOneof("task")
                reason = f"unsupported task {kind}" if kind not in supported else invalid_reason(t)
                if reason:
                    self._initial_rejects.append((t, reason))
                else:
                    self.queue.append(t)

    def status(self, task: c2_pb2.TaskCommand, state: int, progress: float = 0.0, reason: str = "") -> None:
        if task is self.quiet:
            return
        st = c2_pb2.TaskStatus(task_id=task.task_id, state=state, progress=progress, reason=reason)
        st.header.correlation_id = task.task_id
        self.ctx.ports.c2.send(st)
        # DEC-122: 작업 거부·취소 사건만 SystemNotification으로 발행 (일반 명령 Ack 용도 금지)
        if state == S.COMMAND_STATE_REJECTED:
            msg = f"task {task.task_id} rejected: {reason}" if reason else f"task {task.task_id} rejected"
            send_notification(self.ctx, c2_pb2.NOTIFICATION_KIND_TASK_REJECTED,
                              c2_pb2.NOTIFICATION_SEVERITY_CAUTION, msg, task.task_id)
        elif state == S.COMMAND_STATE_CANCELLED:
            msg = f"task {task.task_id} cancelled: {reason}" if reason else f"task {task.task_id} cancelled"
            send_notification(self.ctx, c2_pb2.NOTIFICATION_KIND_TASK_CANCELLED,
                              c2_pb2.NOTIFICATION_SEVERITY_ADVISORY, msg, task.task_id)

    # ---- 승인 (IMP-AGT-046, DEC-088) ----

    def needs_approval(self, task: c2_pb2.TaskCommand) -> bool:
        """MA 변수 approval_tasks에 든 작업, 또는 교전 기준이 승인을 요구하는 교전 작업"""
        kind = task.WhichOneof("task")
        listed = {k.strip() for k in str(self.ctx.params.get("approval_tasks", "")).split(",") if k.strip()}
        if kind in listed:
            return True
        crit = self.ctx.ports.mp.engagement_criteria()
        return kind in ENGAGEMENT_TASKS and crit is not None and crit.require_approval

    def _request_approval(self, task: c2_pb2.TaskCommand) -> None:
        """승인 요청을 통제 GCS로 보내고 응답까지 작업을 시작하지 않는다. 기다리던 다른 작업은 CANCELLED(preempted)"""
        self._drop_awaiting("preempted", keep=task.task_id)
        self._approval_n += 1
        rid = f"{self.ctx.entity_id}-approval-{self._approval_n}"
        kind = task.WhichOneof("task")
        req = c2_pb2.ApprovalRequest(request_id=rid, task_id=task.task_id, description=f"{kind} {task.task_id}",
                                     target_id=task.strike.target_id if kind == "strike" else "")
        req.header.correlation_id = task.task_id
        self.ctx.ports.c2.send(req)
        self.awaiting = (rid, task, round(self.ctx.sim_time_s * 1e6))
        self.ctx.ports.md.record("approval_requested", task.task_id)

    def _drop_awaiting(self, reason: str, keep: str = "") -> None:
        if self.awaiting is not None:
            _, t, _ = self.awaiting
            self.awaiting = None
            if t.task_id != keep:
                self.status(t, S.COMMAND_STATE_CANCELLED, reason=reason)

    def _on_approval(self, resp: c2_pb2.ApprovalResponse) -> None:
        if self.awaiting is None or resp.request_id != self.awaiting[0]:
            return                                     # 모르는 요청·이미 끝난 요청
        _, task, _ = self.awaiting
        self.awaiting = None
        self.ctx.ports.md.record("approval", "approved" if resp.approved else "denied")
        if resp.approved:
            self._start(task)
        else:
            self.status(task, S.COMMAND_STATE_REJECTED, reason="approval denied")

    def _approval_timeout(self) -> None:
        if self.awaiting is None:
            return
        limit = float(self.ctx.params.get("approval_timeout_s", 0.0))
        if limit <= 0:
            return
        _, task, since = self.awaiting
        if round(self.ctx.sim_time_s * 1e6) - since > round(limit * 1e6):
            self.awaiting = None
            self.status(task, S.COMMAND_STATE_REJECTED, reason="approval timeout")

    def _start(self, msg: c2_pb2.TaskCommand) -> None:
        """작업을 지금 시작한다. 현재 작업은 CANCELLED(preempted), 같은 task_id면 내용 교체 (DEC-033)"""
        if self.current is not None and self.current.task_id == msg.task_id:
            pass  # 같은 task_id: 내용 교체. 이전 것을 취소로 보고하지 않는다
        elif self.current is not None:
            self.status(self.current, S.COMMAND_STATE_CANCELLED, reason="preempted")
        self.current = msg
        self.changed = True
        self._new_command()
        self.status(msg, S.COMMAND_STATE_ACCEPTED)

    def handle(self, msg: Message) -> bool:
        """C2 메시지 하나를 처리한다. TaskCommand·ApprovalResponse가 아니면 False"""
        if isinstance(msg, c2_pb2.ApprovalResponse):
            self._on_approval(msg)
            return True
        if not isinstance(msg, c2_pb2.TaskCommand):
            return False
        if msg.assignees and self.ctx.entity_id not in msg.assignees:
            return True
        if not msg.assignees:  # 대상이 없는 명령은 거부한다. 받은 기체마다 REJECTED를 보낸다 (DEC-038)
            self.status(msg, S.COMMAND_STATE_REJECTED, reason="empty assignees")
            return True
        if msg.cancel:
            if self.awaiting is not None and self.awaiting[1].task_id == msg.task_id:
                self._drop_awaiting("")
            elif self.current is not None and self.current.task_id == msg.task_id:
                self.status(self.current, S.COMMAND_STATE_CANCELLED)
                self.current = None
                self.changed = True
            else:
                self.queue = deque(t for t in self.queue if t.task_id != msg.task_id)
            return True
        kind = msg.WhichOneof("task")
        if kind not in self.supported:
            self.status(msg, S.COMMAND_STATE_REJECTED, reason=f"unsupported task {kind}")
            return True
        reason = invalid_reason(msg)
        if reason:
            self.status(msg, S.COMMAND_STATE_REJECTED, reason=reason)
            return True
        if self.needs_approval(msg):
            self._request_approval(msg)
            return True
        self._drop_awaiting("preempted", keep=msg.task_id)   # 새 명령이 승인 대기 작업을 밀어낸다
        self._start(msg)
        return True

    def _new_command(self) -> None:
        self.commands += 1
        self.paused = False

    def _apply_plan(self, plan: mp_pb2.MissionPlan) -> None:
        """실행 중 받은 새 계획 (DEC-076). 이 기체가 수행할 작업이 있을 때만 C2 TaskCommand처럼 현재 작업을 밀어낸다.

        시작 전 대기 작업도 함께 교체하고 CANCELLED로 알린다. 새 계획에 같은 task_id가 있으면 내용 교체라 취소로 보고하지 않는다"""
        self.plan_task_ids.update(t.task_id for t in plan.tasks)
        valid = []
        for t in plan.tasks:
            kind = t.WhichOneof("task")
            reason = f"unsupported task {kind}" if kind not in self.supported else invalid_reason(t)
            if reason:
                self.status(t, S.COMMAND_STATE_REJECTED, reason=reason)
            else:
                valid.append(t)
        if not valid:
            return
        ids = {t.task_id for t in valid}
        if self.awaiting is not None and self.awaiting[1].task_id not in ids:
            self._drop_awaiting("preempted")
        for t in ([self.current] if self.current is not None else []) + list(self.queue):
            if t.task_id not in ids:
                self.status(t, S.COMMAND_STATE_CANCELLED, reason="preempted")
        self.current = None
        self.queue = deque(valid)
        self.changed = True
        self._new_command()

    def _apply_plan_modification(self, req: mp_pb2.PlanModificationRequest) -> None:
        """IMP-AGT-089 (DEC-130(2)): 외부·운용자 PlanModificationRequest를 적용하고 PlanModificationStatus를 회신한다."""
        if req.entity_id and req.entity_id != self.ctx.entity_id:
            return
        rid = req.request_id or f"{self.ctx.entity_id}-pmr-rx-{self.ctx.frame}"
        if rid in self._handled_pmrs:
            return
        self._handled_pmrs.add(rid)
        mp = self.ctx.ports.mp.mission_plan()
        plan_id = req.plan_id or (mp.plan_id if mp is not None and mp.plan_id else "")

        # 추가 작업 사전 검증 — 하나라도 유효하지 않으면 전체 요청 거부
        validated: list[c2_pb2.TaskCommand] = []
        for t in req.added_tasks:
            copy = c2_pb2.TaskCommand()
            copy.CopyFrom(t)
            if not copy.assignees:
                copy.assignees.append(self.ctx.entity_id)
            if self.ctx.entity_id not in copy.assignees:
                continue
            kind = copy.WhichOneof("task")
            reason = f"unsupported task {kind}" if kind not in self.supported else invalid_reason(copy)
            if reason:
                send_plan_modification_status(self.ctx, rid, plan_id, S.COMMAND_STATE_REJECTED, reason=reason)
                return
            validated.append(copy)

        for tid in req.cancelled_task_ids:
            if not tid:
                continue
            if self.awaiting is not None and self.awaiting[1].task_id == tid:
                self._drop_awaiting("plan modification")
            elif self.current is not None and self.current.task_id == tid:
                self.status(self.current, S.COMMAND_STATE_CANCELLED, reason="plan modification")
                self.current = None
                self.changed = True
            else:
                kept = deque()
                for q in self.queue:
                    if q.task_id == tid:
                        self.status(q, S.COMMAND_STATE_CANCELLED, reason="plan modification")
                    else:
                        kept.append(q)
                self.queue = kept

        if validated:
            self.plan_task_ids.update(t.task_id for t in validated)
            for t in validated:
                self.queue.append(t)
            self._new_command()
            self.changed = True

        self.ctx.ports.md.record("plan_mod_applied", rid)
        send_plan_modification_status(self.ctx, rid, plan_id, S.COMMAND_STATE_COMPLETED, reason="applied")

    def references(self, task_id: str) -> bool:
        """이 ID가 계획의 작업이거나 지금 수행 중인 작업인가"""
        return task_id in self.plan_task_ids or (self.current is not None and self.current.task_id == task_id)

    def run_quiet(self, task: c2_pb2.TaskCommand) -> None:
        """상태 보고 없이 바로 수행한다. 현재 작업은 C2처럼 CANCELLED(preempted)로 끝내고 대기 작업은 그대로 둔다 (D-29)"""
        if self.current is not None:
            self.status(self.current, S.COMMAND_STATE_CANCELLED, reason="preempted")
        self._drop_awaiting("preempted")
        self.quiet = self.current = task
        self.changed = True
        self._new_command()

    def update(self, nav: vi_pb2.NavigationReport | None) -> None:
        if nav is not None and self.home is None:
            p = nav.kinematics.position
            self.home = (p.lat_deg, p.lon_deg, p.alt_m)
        if self._initial_rejects:
            for t, reason in self._initial_rejects:
                self.status(t, S.COMMAND_STATE_REJECTED, reason=reason)
            self._initial_rejects.clear()
        plan = self.plans.poll()
        if plan is not None:
            self._apply_plan(plan)
        poll_pmr = getattr(self.ctx.ports.mp, "plan_modification_requests", None)
        if poll_pmr is not None:
            for req in poll_pmr():
                self._apply_plan_modification(req)
        self._approval_timeout()
        if self.current is None and self.queue and not self.paused and self.awaiting is None:
            t = self.queue.popleft()
            if self.needs_approval(t):
                self._request_approval(t)
            else:
                self.current = t
                self.changed = True
                self.status(self.current, S.COMMAND_STATE_ACCEPTED)

    def finish(self, state: int, reason: str = "") -> None:
        if self.current is not None:
            self.status(self.current, state, 1.0 if state == S.COMMAND_STATE_COMPLETED else 0.0, reason)
            self.current = None
            self.changed = True

    def goal(self) -> Goal | None:
        t = self.current
        if t is None:
            return None
        kind = t.WhichOneof("task")
        if kind == "move_to":
            d = t.move_to.destination
            return Goal(t.task_id, kind, d.lat_deg, d.lon_deg, d.alt_m,
                        t.move_to.speed_mps if t.move_to.HasField("speed_mps") else None)
        if kind == "return_to_base" and self.home is not None:
            return Goal(t.task_id, kind, *self.home)
        if kind == "search_area":
            lat, lon = area_centroid(t.search_area.area)
            return Goal(t.task_id, kind, lat, lon)
        if kind == "hold":
            h = t.hold
            g = Goal(t.task_id, kind, radius=h.radius_m if h.HasField("radius_m") else None,
                     duration=h.duration_s if h.HasField("duration_s") and h.duration_s > 0 else None,
                     direction=h.direction,
                     racetrack=(h.racetrack.leg_length_m, h.racetrack.axis_heading_deg)
                     if h.HasField("racetrack") else None)
            if h.HasField("center"):
                g.has_center = True
                g.lat, g.lon, g.alt = h.center.lat_deg, h.center.lon_deg, h.center.alt_m
            return g
        return Goal(t.task_id, kind)


# 임무 값 검증 한계 (DEC-038). 지도는 한반도 전역(DEC-016)을 넉넉히 덮는다
MAP_LAT_DEG = (30.0, 45.0)
MAP_LON_DEG = (120.0, 135.0)
ALT_MAX_M = 30000.0            # alt 0은 "현재 고도 유지"
SPEED_MAX_MPS = 1000.0
RADIUS_MAX_M = 100000.0
DURATION_MAX_S = 86400.0 * 7
ROUTE_MAX_POINTS = 200
AREA_MAX_VERTICES = 100


def _bad_geo(g, name: str) -> str:
    for v, lo, hi, what in ((g.lat_deg, *MAP_LAT_DEG, "lat"), (g.lon_deg, *MAP_LON_DEG, "lon")):
        if not math.isfinite(v):
            return f"{name} {what} not finite"
        if not lo <= v <= hi:
            return f"{name} {what} out of map"
    if not math.isfinite(g.alt_m) or not 0.0 <= g.alt_m <= ALT_MAX_M:
        return f"{name} alt out of range"
    return ""


def _bad_num(v: float, lo: float, hi: float, name: str, lo_open: bool = False) -> str:
    if not math.isfinite(v):
        return f"{name} not finite"
    if v < lo or v > hi or (lo_open and v == lo):
        return f"{name} out of range"
    return ""


def _bad_racetrack(r, name: str) -> str:
    return (_bad_num(r.leg_length_m, 0.0, RADIUS_MAX_M, f"{name} leg_length_m")
            or _bad_num(r.axis_heading_deg, -360.0, 360.0, f"{name} axis_heading_deg"))


def _bad_area(a) -> str:
    shape = a.WhichOneof("shape")
    if shape is None:
        return "search area without shape"
    if shape == "circle":
        return (_bad_geo(a.circle.center, "area center")
                or _bad_num(a.circle.radius_m, 0.0, RADIUS_MAX_M, "area radius_m", lo_open=True))
    vs = a.polygon.vertices
    if len(vs) < 3:
        return "area polygon needs 3+ vertices"
    if len(vs) > AREA_MAX_VERTICES:
        return "area polygon too many vertices"
    for v in vs:
        r = _bad_geo(v, "area vertex")
        if r:
            return r
    return ""


_REAL = (FieldDescriptor.TYPE_DOUBLE, FieldDescriptor.TYPE_FLOAT)


def non_finite_field(msg: Message, path: str = "") -> str:
    """메시지의 모든 실수 필드(중첩·반복 포함)에서 NaN·inf를 찾아 경로를 돌려준다. 없으면 빈 문자열.
    필드 종류별 검사보다 먼저 한 곳에서 수행하므로 새 필드가 늘어도 빠지지 않는다 (QA-014)"""
    for fd in msg.DESCRIPTOR.fields:
        if fd.is_repeated:
            vals = getattr(msg, fd.name)
            items = list(enumerate(vals))
            if fd.message_type is not None and fd.message_type.GetOptions().map_entry:
                continue
        elif fd.type == FieldDescriptor.TYPE_MESSAGE:
            if not msg.HasField(fd.name):
                continue
            items = [(None, getattr(msg, fd.name))]
        else:
            items = [(None, getattr(msg, fd.name))]
        for i, v in items:
            name = f"{path}{fd.name}" + (f"[{i}]" if i is not None else "")
            if fd.type == FieldDescriptor.TYPE_MESSAGE:
                r = non_finite_field(v, name + ".")
                if r:
                    return r
            elif fd.type in _REAL and not math.isfinite(v):
                return name
    return ""


def invalid_reason(t: c2_pb2.TaskCommand) -> str:
    """임무 값 검증. 사유를 돌려주고, 문제가 없으면 빈 문자열 (DEC-038)"""
    if not t.task_id:
        return "empty task_id"
    bad = non_finite_field(t)
    if bad:
        return f"{bad} not finite"
    kind = t.WhichOneof("task")
    if kind == "move_to":
        return (_bad_geo(t.move_to.destination, "destination")
                or (_bad_num(t.move_to.speed_mps, 0.0, SPEED_MAX_MPS, "speed_mps")
                    if t.move_to.HasField("speed_mps") else ""))
    if kind == "route":
        if not t.route.waypoints:
            return "empty route"
        if len(t.route.waypoints) > ROUTE_MAX_POINTS:
            return f"route has more than {ROUTE_MAX_POINTS} waypoints"
        for i, w in enumerate(t.route.waypoints):
            r = _bad_geo(w.position, f"waypoint {i}")
            action = w.WhichOneof("action")
            if not r and action == "loiter":
                a = w.loiter
                r = (_bad_num(a.duration_s, 0.0, DURATION_MAX_S, "loiter duration_s")
                     or (_bad_num(a.radius_m, 0.0, RADIUS_MAX_M, "loiter radius_m", lo_open=True)
                         if a.HasField("radius_m") else "")
                     or (_bad_racetrack(a.racetrack, "loiter racetrack") if a.HasField("racetrack") else ""))
            elif not r and action == "recon":
                r = _bad_num(w.recon.radius_m, 0.0, RADIUS_MAX_M, "recon radius_m", lo_open=True)
            if r:
                return r
        return ""
    if kind == "hold":
        h = t.hold
        if h.HasField("center"):
            r = _bad_geo(h.center, "hold center")
            if r:
                return r
        return ((_bad_num(h.radius_m, 0.0, RADIUS_MAX_M, "hold radius_m", lo_open=True)
                 if h.HasField("radius_m") else "")
                or (_bad_num(h.duration_s, 0.0, DURATION_MAX_S, "hold duration_s")
                    if h.HasField("duration_s") else "")
                or (_bad_racetrack(h.racetrack, "racetrack") if h.HasField("racetrack") else ""))
    if kind == "search_area":
        return _bad_area(t.search_area.area)
    if kind == "track":
        return "" if t.track.target_id else "track without target_id"
    if kind == "strike":
        if t.strike.HasField("aim_point"):
            return _bad_geo(t.strike.aim_point, "aim_point")
        return "" if t.strike.target_id else "strike without target"
    if kind == "jam":
        return _bad_area(t.jam.area) or _bad_num(t.jam.duration_s, 0.0, DURATION_MAX_S, "jam duration_s")
    return ""


@dataclass
class Leg:
    """작업을 이루는 비행 구간. goto는 FA Waypoint, orbit은 FA Orbit으로 수행한다"""
    kind: str                       # goto | orbit
    lat: float
    lon: float
    alt: float                      # 0이면 현재 고도 유지
    speed: float | None = None
    acceptance: float = 0.0         # goto
    radius: float = 0.0             # orbit
    direction: int = vi_pb2.TURN_DIRECTION_CW
    duration: float | None = None   # orbit: 원 위에서 보낼 시간
    revs: float = 0.0               # orbit: duration이 없을 때 최소 바퀴 수. 둘 다 없으면 끝나지 않는다
    wp_index: int = -1              # 이 구간을 마치면 항로점 wp_index를 마친 것으로 센다
    racetrack: tuple[float, float] | None = None  # orbit: (직선 구간 길이 m, 축 방향 deg). 중심 = 레이스트랙 중점
    recon: bool = False             # orbit: RouteTask ReconAction 정찰 선회 여부 (IMP-AGT-079)


def orbit_done(leg: Leg, on_station_s: float, angle_rad: float) -> bool:
    if leg.duration is not None:
        return on_station_s >= leg.duration
    return leg.revs > 0 and angle_rad >= 2.0 * math.pi * leg.revs


def turn_radius(speed_mps: float, bank_max_deg: float = 35.0) -> float:
    return speed_mps * speed_mps / (G_MPS2 * math.tan(math.radians(bank_max_deg)))


class TaskPilot:
    """작업을 비행 구간(Leg) 목록으로 바꿔 차례로 수행한다 (waypoint MA, 편대 리더).

    - move_to·return_to_base: goto 1개. FA가 COMPLETED를 보내면 작업 완료
    - hold: orbit 1개. center가 없으면 작업 시작 위치·고도, radius가 없으면 hold_radius_m, 방향이 없으면 CW.
      duration_s가 있으면 원 위에서 그 시간을 보낸 뒤 완료, 없으면 다음 명령까지
    - search_area: 정찰 원(원 영역, 다각형은 외접 원) orbit 1개, 1바퀴 뒤 완료
    - 작업 없이 복구하면 상실 전 비행 상태로 돌아간다(D-32): 상실 때 작업이 없었으면 마지막 비행 명령, 그런 명령이 없거나
      선회 중 작업이 취소됐으면 상실 순간의 침로·속도·고도
    - route: 항로점마다 goto(그 점의 alt_m·speed_mps·acceptance) + 행위 orbit(loiter: duration,
      recon: duration 또는 1바퀴). loop면 끝없이 반복. progress = 이번 바퀴에서 마친 항로점 / 전체
    - orbit 반경은 그 속력의 최소 선회 반경 × 1.3 이상으로 둔다. "원 위"는 |거리 − 반경| < max(0.25·반경, 50 m)
    - payload_tasks=True면 track·jam·strike도 받아 PayloadTasker(DEC-106)가 구간과 MS 명령을 정한다. 이 작업들의 EXECUTING은
      FA 상태가 아니라 PayloadTasker가 보낸다
    """

    def __init__(self, ctx: AgentContext, acceptance_m: float = 80.0, hold_radius_m: float = 300.0,
                 speed_mps: float | None = None, supported: tuple[str, ...] = PILOT_TASKS, payload_tasks: bool = False):
        self.ctx = ctx
        self.tracker = TaskTracker(ctx, supported + MS_TASKS if payload_tasks else supported)
        self.link = LostLinkGuard(ctx, self.tracker)
        self.tasker = PayloadTasker(ctx, self) if payload_tasks else None
        self.acceptance_m = acceptance_m
        self.hold_radius_m = hold_radius_m
        self.speed_mps = speed_mps  # 작업에 속도가 없을 때
        self.cmd_task: dict[str, c2_pb2.TaskCommand] = {}
        self._n = 0
        self._started: set[int] = set()  # EXECUTING을 보낸 작업 (id(task))
        self.legs: list[Leg] = []
        self.leg_i = 0
        self._cmd_id = ""
        self._last_cmd: vi_pb2.FlightCommand | None = None    # 마지막으로 낸 구간 명령
        self._idle_cmd: vi_pb2.FlightCommand | None = None    # 작업 없이 복구할 때 낼 명령 (D-32)
        self._on_station_since: float | None = None
        self._station_s = 0.0               # 지금 orbit 구간에서 이미 채운 체류 시간(링크 상실로 중단된 분)
        self._angle = 0.0
        self._last_bearing: float | None = None
        # IMP-AGT-080 (DEC-141): SearchArea DMS 탐색 결과 전송 추적
        self._dms_seq = 0
        self._search_task_id = ""
        self._search_targets: set[str] = set()
        self._search_reported_det = False

    @property
    def leg(self) -> Leg | None:
        return self.legs[self.leg_i] if self.leg_i < len(self.legs) else None

    def step(self, c2_msgs: list[Message] | None = None, p2p_msgs: list[Message] | None = None) -> None:
        """p2p_msgs: 이번 틱 P2P 수신(PayloadTasker가 TrackShare를 본다). None이면 포트에서 직접 읽는다"""
        ports = self.ctx.ports
        msgs = list(ports.c2.inbox() if c2_msgs is None else c2_msgs)
        for m in msgs:
            self.tracker.handle(m)
        tasker = self.tasker
        if tasker is not None:
            tasker.observe(ports.p2p.inbox() if p2p_msgs is None else p2p_msgs)
        nav = ports.vi.nav()
        self.tracker.update(nav)
        action = self.link.update(msgs, nav is not None)
        task = self.tracker.current
        for st in ports.vi.command_status():
            if task is None or st.command_id != self._cmd_id or self.cmd_task.get(st.command_id) is not task:
                continue
            if st.state == S.COMMAND_STATE_EXECUTING and id(task) not in self._started:
                self._started.add(id(task))
                if tasker is None or task.WhichOneof("task") not in MS_TASKS:
                    self.tracker.status(task, S.COMMAND_STATE_EXECUTING, self.progress())
            elif st.state == S.COMMAND_STATE_COMPLETED and self.leg is not None and self.leg.kind == "goto":
                self._next_leg(nav)
            elif st.state in (S.COMMAND_STATE_REJECTED, S.COMMAND_STATE_FAILED):
                self.legs, self.leg_i, self._cmd_id = [], 0, ""
                self._last_cmd = None
                self.tracker.finish(S.COMMAND_STATE_FAILED, st.reason)
                self.tracker.changed = False
        if action == "hold":
            self.enter_lost_link_hold(nav)
        if self.link.held:
            if tasker is not None:
                tasker.step(nav)
            return
        if self.tracker.changed and nav is not None:
            self.tracker.changed = False
            self.legs, self.leg_i, self._cmd_id = [], 0, ""
            if self.tracker.current is not None:
                self._sync_search_dms_state(self.tracker.current)
                self.legs = self._plan(self.tracker.current, nav)
                self._command(nav)
            else:
                self._sync_search_dms_state(None)
        elif action == "resume" and self.leg is not None:
            self._command(nav, resume=True)
        elif nav is not None and self.leg is not None and self.leg.kind == "orbit" and self._cmd_id:
            self._track_orbit(nav)
        if action == "resume" and self.tracker.current is None and not self.tracker.queue:
            self._restore_idle()
        if tasker is not None:
            tasker.step(nav)
            self._maybe_report_search_detection()

    def _sync_search_dms_state(self, task: c2_pb2.TaskCommand | None) -> None:
        if task is not None and task.WhichOneof("task") == "search_area":
            if self._search_task_id != task.task_id:
                self._search_task_id = task.task_id
                self._search_targets.clear()
                self._search_reported_det = False
        else:
            self._search_task_id = ""
            self._search_targets.clear()
            self._search_reported_det = False

    def _maybe_report_search_detection(self) -> None:
        task = self.tracker.current
        if task is None or task.WhichOneof("task") != "search_area" or self.tasker is None:
            return
        if self._search_task_id != task.task_id:
            self._sync_search_dms_state(task)
        found = [d.target_id for d in self.tasker.detections if d.target_id]
        found.extend(tr.target_id for tr in self.tasker.cop.tracks() if tr.target_id)
        if found:
            self._search_targets.update(found)
        if self._search_targets and not self._search_reported_det:
            self._search_reported_det = True
            self._dms_seq += 1
            send_search_result_payload(self.ctx, task, "detection", sorted(self._search_targets), self._dms_seq)

    def set_legs(self, legs: list[Leg], nav: vi_pb2.NavigationReport) -> None:
        """지금 작업의 구간을 바꾸고 첫 구간을 바로 명령한다 (PayloadTasker가 표적 위치가 바뀔 때 쓴다)"""
        self.legs, self.leg_i = legs, 0
        self._command(nav)

    def clear_legs(self) -> None:
        self.legs, self.leg_i, self._cmd_id = [], 0, ""

    def enter_lost_link_hold(self, nav: vi_pb2.NavigationReport) -> None:
        """링크 상실 선회 시작. 사용자 MA는 덮어써서 다른 행동으로 바꿀 수 있다. 진행 중 구간과 체류 시간은 재개를 위해 남긴다"""
        if self._on_station_since is not None:
            self._station_s += self.ctx.sim_time_s - self._on_station_since
        self._on_station_since, self._cmd_id = None, ""
        idle = self.tracker.current is None and self._last_cmd is not None
        self._idle_cmd = self._last_cmd if idle else self._hold_course_command(nav)
        self.link.orbit_here(nav, self.hold_radius_m, self.speed_mps)

    @staticmethod
    def _hold_course_command(nav: vi_pb2.NavigationReport) -> vi_pb2.FlightCommand:
        """지금 침로·속도·고도를 유지하는 명령"""
        k = nav.kinematics
        cmd = vi_pb2.FlightCommand()
        cmd.hsa.altitude_m = k.position.alt_m
        v = math.hypot(k.velocity_ned_mps.x, k.velocity_ned_mps.y)
        if v > 1.0:
            cmd.hsa.heading_deg = math.degrees(math.atan2(k.velocity_ned_mps.y, k.velocity_ned_mps.x))
            cmd.hsa.speed_mps = v
        return cmd

    def _restore_idle(self) -> None:
        """선회 명령이 FA에 남지 않도록 상실 전 비행 상태를 다시 명령한다"""
        if self._idle_cmd is None:
            return
        self._n += 1
        cmd = vi_pb2.FlightCommand()
        cmd.CopyFrom(self._idle_cmd)
        cmd.command_id = f"{self.ctx.entity_id}-task-{self._n}"
        self._last_cmd, self._idle_cmd = cmd, None
        self.ctx.ports.vi.command(cmd)

    # ---- 구간 계획 ----

    def _plan(self, t: c2_pb2.TaskCommand, nav: vi_pb2.NavigationReport) -> list[Leg]:
        kind = t.WhichOneof("task")
        p = nav.kinematics.position
        if kind == "route":
            return self._route_legs(t.route)
        if kind in MS_TASKS and self.tasker is not None:
            return self.tasker.plan(t, nav)
        if kind == "search_area":
            area = t.search_area.area
            pattern = str(self.ctx.params.get("search_pattern", "auto"))
            multi = len(set(t.assignees)) > 1
            use_lawnmower = pattern == "lawnmower" or (pattern == "auto" and (multi or area.WhichOneof("shape") == "polygon"))
            if use_lawnmower:
                swath = float(self.ctx.params.get("search_swath_m", 0.0))
                alt = p.alt_m if p.alt_m > 0.0 else 500.0
                pts = lawnmower_waypoints(area, alt_m=alt, swath_m=swath, assignees=list(t.assignees),
                                          entity_id=self.ctx.entity_id)
                return [Leg("goto", lat, lon, 0.0, self.speed_mps, self.acceptance_m) for lat, lon in pts]
            lat, lon, r = area_circle(area)
            return [Leg("orbit", lat, lon, 0.0, self.speed_mps, radius=r, revs=1.0)]
        g = self.tracker.goal()
        if kind == "hold":
            lat, lon, alt = (g.lat, g.lon, g.alt) if g.has_center else (p.lat_deg, p.lon_deg, p.alt_m)
            return [Leg("orbit", lat, lon, alt, self.speed_mps, radius=g.radius or self.hold_radius_m,
                        direction=g.direction or vi_pb2.TURN_DIRECTION_CW, duration=g.duration,
                        racetrack=g.racetrack)]
        speed = g.speed if g.speed is not None else self.speed_mps
        return [Leg("goto", g.lat, g.lon, g.alt, speed, self.acceptance_m)]

    def _route_legs(self, route: c2_pb2.RouteTask) -> list[Leg]:
        legs = []
        for i, w in enumerate(route.waypoints):
            pos = w.position
            speed = w.speed_mps if w.HasField("speed_mps") else self.speed_mps
            acc = w.acceptance_radius_m if w.HasField("acceptance_radius_m") else self.acceptance_m
            action = w.WhichOneof("action")
            legs.append(Leg("goto", pos.lat_deg, pos.lon_deg, pos.alt_m, speed, acc,
                            wp_index=-1 if action else i))
            if action == "loiter":
                a = w.loiter
                legs.append(Leg("orbit", pos.lat_deg, pos.lon_deg, pos.alt_m, speed,
                                radius=a.radius_m if a.HasField("radius_m") else self.hold_radius_m,
                                direction=a.direction or vi_pb2.TURN_DIRECTION_CW,
                                duration=a.duration_s, wp_index=i,
                                racetrack=(a.racetrack.leg_length_m, a.racetrack.axis_heading_deg)
                                if a.HasField("racetrack") else None))
            elif action == "recon":
                a = w.recon
                legs.append(Leg("orbit", pos.lat_deg, pos.lon_deg, pos.alt_m, speed, radius=a.radius_m,
                                duration=a.duration_s if a.HasField("duration_s") else None, revs=1.0,
                                wp_index=i, recon=True))
        return legs

    def progress(self) -> float:
        t = self.tracker.current
        if t is None or t.WhichOneof("task") != "route":
            return 0.0
        done = sum(1 for leg in self.legs[:self.leg_i] if leg.wp_index >= 0)
        return done / len(t.route.waypoints)

    # ---- 구간 진행 ----

    def _next_leg(self, nav: vi_pb2.NavigationReport | None) -> None:
        task = self.tracker.current
        finished = self.leg
        self.leg_i += 1
        if self.leg_i >= len(self.legs):
            if task.WhichOneof("task") == "route" and task.route.loop:
                self.tracker.status(task, S.COMMAND_STATE_EXECUTING, 1.0)
                self.leg_i = 0
            else:
                if task is not None and task.WhichOneof("task") == "search_area":
                    if self.tasker is not None:
                        self._search_targets.update(tr.target_id for tr in self.tasker.cop.tracks() if tr.target_id)
                    self._dms_seq += 1
                    send_search_result_payload(
                        self.ctx, task, "completed", sorted(self._search_targets), self._dms_seq
                    )
                    self._sync_search_dms_state(None)
                self.legs, self.leg_i, self._cmd_id = [], 0, ""
                self.tracker.finish(S.COMMAND_STATE_COMPLETED)
                self.tracker.changed = False
                return
        elif finished is not None and finished.wp_index >= 0:
            self.tracker.status(task, S.COMMAND_STATE_EXECUTING, self.progress())
        if nav is not None:
            self._command(nav)
        else:
            self._cmd_id = ""

    def _track_orbit(self, nav: vi_pb2.NavigationReport) -> None:
        leg = self.leg
        p = nav.kinematics.position
        n, e = ned_offset(leg.lat, leg.lon, p.lat_deg, p.lon_deg)
        if leg.racetrack is not None:
            err = path_error(float(n), float(e), leg.radius, leg.racetrack[0],
                             math.radians(leg.racetrack[1]))
        else:
            err = abs(math.hypot(float(n), float(e)) - leg.radius)
        if err < max(0.25 * leg.radius, 50.0):
            if self._on_station_since is None:
                self._on_station_since = self.ctx.sim_time_s
            b = math.atan2(float(e), float(n))
            if self._last_bearing is not None:
                self._angle += abs(float(wrap_pi(b - self._last_bearing)))
            self._last_bearing = b
        if self._on_station_since is not None and orbit_done(
                leg, self._station_s + self.ctx.sim_time_s - self._on_station_since, self._angle):
            self._next_leg(nav)

    def _command(self, nav: vi_pb2.NavigationReport, resume: bool = False) -> None:
        leg = self.leg
        self._n += 1
        cmd = vi_pb2.FlightCommand(command_id=f"{self.ctx.entity_id}-task-{self._n}")
        speed = leg.speed
        if leg.kind == "orbit":
            v = speed if speed is not None else math.hypot(nav.kinematics.velocity_ned_mps.x,
                                                           nav.kinematics.velocity_ned_mps.y)
            leg.radius = max(leg.radius, 1.3 * turn_radius(max(v, 12.0)))
            o = cmd.curve.racetrack if leg.racetrack is not None else cmd.curve.orbit
            if leg.racetrack is not None:
                o.leg_length_m, o.axis_heading_deg = leg.racetrack
            o.center.lat_deg, o.center.lon_deg, o.center.alt_m = leg.lat, leg.lon, leg.alt
            o.radius_m = leg.radius
            o.direction = leg.direction
            if speed is not None:
                o.speed_mps = speed
            if not resume:
                self._station_s, self._angle = 0.0, 0.0
            self._on_station_since, self._last_bearing = None, None
        else:
            wp = cmd.waypoint.waypoints.add(acceptance_radius_m=leg.acceptance)
            wp.position.lat_deg, wp.position.lon_deg, wp.position.alt_m = leg.lat, leg.lon, leg.alt
            if speed is not None:
                wp.speed_mps = speed
        self.cmd_task[cmd.command_id] = self.tracker.current
        self._cmd_id = cmd.command_id
        self._last_cmd = cmd
        self.ctx.ports.vi.command(cmd)


class TrackSharer:
    """자기 임무장비 탐지(Detection)를 TrackShare(UCI MA_Entity)로 피어와 GCS에 알린다 (IMP-AGT-047, DEC-088).

    track_share_hz > 0일 때만 동작한다. 매 틱 ms.detections()(또는 받은 탐지 목록)를 비우며 표적별 최신 탐지를 모았다가, 기체별 위상(every)으로
    그동안 본 표적마다 한 건씩 브로드캐스트한다(표적 ID 순). track_id = "<자기 ID>/<표적 ID>". 꺼져 있으면 detections()를
    건드리지 않아 다른 용도로 쓸 수 있다
    """

    def __init__(self, ctx: AgentContext):
        self.ctx = ctx
        self.latest: dict[str, object] = {}

    def step(self, detections: Iterable[ms_pb2.Detection] | None = None) -> None:
        """detections: 이번 틱 자기 탐지(PayloadTasker가 이미 포트에서 읽은 것). None이면 포트에서 읽는다"""
        hz = self.ctx.params.get("track_share_hz", 0.0)
        if not hz or hz <= 0:                      # 기본: 아무것도 하지 않는다 (매 틱 기체마다 불리므로 짧게)
            return
        hz = float(hz)
        for d in (self.ctx.ports.ms.detections() if detections is None else detections):
            key = d.target_id or f"{d.payload_id}@{d.header.sim_time_us}"
            prev = self.latest.get(key)
            if prev is None or d.header.sim_time_us >= prev.header.sim_time_us:
                self.latest[key] = d
        if not self.latest or not every(self.ctx, hz):
            return
        for key in sorted(self.latest):
            d = self.latest[key]
            ts = p2p_pb2.TrackShare(track_id=f"{self.ctx.entity_id}/{key}", target_id=d.target_id, kind=d.kind,
                                    observed_time_us=d.header.sim_time_us)
            ts.position.CopyFrom(d.position)
            ts.velocity_ned_mps.CopyFrom(d.velocity_ned_mps)
            self.ctx.ports.p2p.send(ts)
        self.latest.clear()


def peer_status(nav: vi_pb2.NavigationReport, group_id: str = "", task_id: str = "") -> p2p_pb2.PeerStatus:
    ps = p2p_pb2.PeerStatus(group_id=group_id, current_task_id=task_id)
    ps.kinematics.CopyFrom(nav.kinematics)
    ps.header.sim_time_us = nav.header.sim_time_us
    return ps


def every(ctx: AgentContext, hz: float) -> bool:
    """대략 hz 주기로 True. 기체마다 위상을 달리해 송신이 한 프레임에 몰리지 않게 한다"""
    if hz <= 0 or ctx.dt_s <= 0:
        return False
    k = max(1, round(1.0 / (hz * ctx.dt_s)))
    return (ctx.frame + sum(ctx.entity_id.encode())) % k == 0


def distance_m(nav: vi_pb2.NavigationReport, lat: float, lon: float) -> float:
    p = nav.kinematics.position
    n, e = ned_offset(p.lat_deg, p.lon_deg, lat, lon)
    return math.hypot(float(n), float(e))


# ---- MS 임무 수행 (IMP-AGT-060, DEC-106) ----

def in_area(area, lat: float, lon: float) -> bool:
    """수평 위치가 영역(원·다각형) 안인가. 고도 범위는 보지 않는다"""
    if area.WhichOneof("shape") == "circle":
        c = area.circle
        n, e = ned_offset(c.center.lat_deg, c.center.lon_deg, lat, lon)
        return math.hypot(float(n), float(e)) <= c.radius_m
    vs = area.polygon.vertices
    if len(vs) < 3:
        return False
    pts = [ned_offset(lat, lon, v.lat_deg, v.lon_deg) for v in vs]   # 점을 원점으로 둔 꼭짓점 (북, 동)
    inside = False
    for i in range(len(pts)):
        (n1, e1), (n2, e2) = pts[i], pts[i - 1]
        n1, e1, n2, e2 = float(n1), float(e1), float(n2), float(e2)
        if (n1 > 0.0) != (n2 > 0.0) and 0.0 < e1 + (0.0 - n1) * (e2 - e1) / (n2 - n1):
            inside = not inside
    return inside


def engagement_reason(crit: mp_pb2.EngagementCriteria | None, target_id: str, side: int | None,
                      lat: float, lon: float) -> str:
    """교전 기준(DEC-106(5)) 위반 사유. 문제가 없으면 빈 문자열, 진영을 몰라 판단할 수 없으면 "side unknown".

    hostile_sides가 있으면 표적 ID가 있는 작업의 표적 진영(자기 Detection)이 그 안이어야 한다. 좌표만 준 작업은 진영을 보지 않는다.
    weapons_free가 있으면 표적 위치가 그중 한 영역 안이어야 하고, no_strike 영역 안이면 안 된다
    """
    if crit is None:
        return ""
    if crit.hostile_sides and target_id:
        if side is None:
            return "side unknown"
        if side not in crit.hostile_sides:
            return "target not hostile"
    if crit.weapons_free and not any(in_area(a, lat, lon) for a in crit.weapons_free):
        return "outside weapons free"
    if any(in_area(a, lat, lon) for a in crit.no_strike):
        return "in no strike area"
    return ""


RETRIABLE_STRIKE_REASONS = frozenset({"lock_failed", "out_of_range", "out_of_fov"})
DEFAULT_SEEKER_EL_DEG: dict[str, float] = {"agm_short": -30.0, "aam_short": 0.0, "fpv": 0.0}
DEFAULT_STRIKE_MAX_RETRIES = 3
DEFAULT_STRIKE_RETRY_COOLDOWN_S = 2.0


def strike_station(ctx: AgentContext, weapon_type: str, target_kind: int = 0) -> str:
    """작업 weapon_type과 같은 종류 중 잔량이 있는 첫 스테이션(ID 순).

    weapon_type이 비어 있으면 표적 종류(AIR_TARGET→aam_short, GROUND_TARGET→agm_short·fpv)에 맞는 잔량 스테이션을 우선 고르고,
    없으면 잔량이 있는 첫 스테이션으로 폴백한다 (IMP-AGT-056, IMP-AGT-075).
    """
    avail = sorted((s for s in ctx.ports.ms.loadout().stores if s.count > 0), key=lambda s: s.id)
    if not avail:
        return ""
    if weapon_type:
        for s in avail:
            if s.type == weapon_type:
                return s.id
        return ""
    if target_kind == entity_pb2.ENTITY_KIND_AIR_TARGET:
        prefs: tuple[str, ...] = ("aam_short",)
    elif target_kind == entity_pb2.ENTITY_KIND_GROUND_TARGET:
        prefs = ("agm_short", "fpv")
    else:
        prefs = ()
    for want in prefs:
        for s in avail:
            if s.type == want:
                return s.id
    return avail[0].id


def weapon_type_for_station(ctx: AgentContext, payload_id: str) -> str:
    """StoreLoadout에서 payload_id의 무장 종류 문자열을 찾는다. 없으면 빈 문자열."""
    if not payload_id:
        return ""
    for s in ctx.ports.ms.loadout().stores:
        if s.id == payload_id:
            return s.type
    return ""


def preferred_weapon_type(ctx: AgentContext, target_kind: int) -> str:
    """표적 종류에 맞춰 현재 탑재 잔량이 있는 우선 무장 종류를 돌려준다. 잔량이 없으면 빈 문자열 (IMP-AGT-075)."""
    sid = strike_station(ctx, "", target_kind=target_kind)
    return weapon_type_for_station(ctx, sid) if sid else ""


def first_payload(ctx: AgentContext, kind: str) -> str:
    """StoreLoadout(L1 MS 포트)에서 그 종류(camera | jammer)의 첫 페이로드 ID(ID 순). 없으면 빈 문자열"""
    ids = sorted(s.id for s in ctx.ports.ms.loadout().stores if s.type == kind)
    return ids[0] if ids else ""


class StrikeLauncher:
    """발사 명령과 결과 판정 (IMP-AGT-056, IMP-AGT-075). approval_demo와 PayloadTasker가 같이 쓴다.

    launch(): 스테이션을 골라 StrikeCommand를 내고 EXECUTING을 보낸다. 잔량이 없으면 아무것도 내지 않고 False.
    result(): 발사한 스테이션의 StrikeActivity로 끝 상태를 정한다. IMPACT(유도 객체 도달) → COMPLETED, MISSED → FAILED("missed"),
    REJECTED → FAILED("strike rejected: <reason>"). 파괴 여부는 판단하지 않는다(DEC-067)
    """

    def __init__(self, ctx: AgentContext, tracker: TaskTracker):
        self.ctx = ctx
        self.tracker = tracker
        self.launched: tuple[str, str] | None = None   # (task_id, payload_id)

    def launch(self, task: c2_pb2.TaskCommand, target_kind: int = 0, *, emit_executing: bool = True) -> bool:
        payload = strike_station(self.ctx, task.strike.weapon_type, target_kind=target_kind)
        if not payload:
            return False
        cmd = ms_pb2.StrikeCommand(payload_id=payload, target_id=task.strike.target_id)
        if task.strike.HasField("aim_point"):
            cmd.aim_point.CopyFrom(task.strike.aim_point)
        cmd.header.correlation_id = task.task_id
        self.ctx.ports.ms.command(cmd)
        self.launched = (task.task_id, payload)
        self.ctx.ports.md.record("strike_command", task.task_id)
        if emit_executing:
            self.tracker.status(task, S.COMMAND_STATE_EXECUTING)
        return True

    def raw_result(self, activities: Iterable[Message]) -> tuple[int, str] | None:
        """발사한 스테이션의 종료/거부 StrikeActivity (state, reason)을 돌려준다."""
        if self.launched is None:
            return None
        for a in activities:
            if not isinstance(a, ms_pb2.StrikeActivity) or a.payload_id != self.launched[1]:
                continue
            if a.state in (ms_pb2.STRIKE_STATE_IMPACT, ms_pb2.STRIKE_STATE_MISSED, ms_pb2.STRIKE_STATE_REJECTED):
                return a.state, a.reason
        return None

    def result(self, activities: Iterable[Message]) -> tuple[int, str] | None:
        raw = self.raw_result(activities)
        if raw is None:
            return None
        state, reason = raw
        if state == ms_pb2.STRIKE_STATE_IMPACT:
            return S.COMMAND_STATE_COMPLETED, ""
        if state == ms_pb2.STRIKE_STATE_MISSED:
            return S.COMMAND_STATE_FAILED, "missed"
        return S.COMMAND_STATE_FAILED, f"strike rejected: {reason}" if reason else "strike rejected"


@dataclass
class TargetFix:
    """표적 위치 하나 (자기 Detection 또는 받은 TrackShare)"""
    t_us: int
    lat: float
    lon: float
    side: int | None = None     # 자기 Detection으로 안 진영. TrackShare에는 진영이 없다
    alt: float = 0.0            # MSL 고도(m) (IMP-AGT-075)
    kind: int = 0               # EntityKind (IMP-AGT-075)


@dataclass
class CopTrack:
    """DEC-117: 공동 상황도(COP) 융합 트랙."""
    track_id: str
    target_id: str
    lat: float
    lon: float
    alt: float = 0.0
    vn: float = 0.0
    ve: float = 0.0
    vd: float = 0.0
    kind: int = 0
    side: int | None = None
    t_us: int = 0
    sources: set[str] = field(default_factory=set)


class CopFusion:
    """DEC-117: 자기 MS Detection과 P2P 수신 TrackShare(MA_Entity)를 융합·만료 관리한다 (L1 포트 전용, DEC-013)."""

    def __init__(self, expiry_s: float = 30.0, merge_dist_m: float = 150.0) -> None:
        self.expiry_s = expiry_s
        self.merge_dist_m = merge_dist_m
        self._tracks: dict[str, CopTrack] = {}
        self._seq = 0

    def _find_match(self, target_id: str, lat: float, lon: float) -> str | None:
        if target_id and target_id in self._tracks:
            return target_id
        if target_id:
            for k, tr in self._tracks.items():
                if tr.target_id == target_id:
                    return k
        best_k, best_d = None, self.merge_dist_m
        for k in sorted(self._tracks):
            tr = self._tracks[k]
            if target_id and tr.target_id and tr.target_id != target_id:
                continue
            n, e = ned_offset(tr.lat, tr.lon, lat, lon)
            d = math.hypot(float(n), float(e))
            if d < best_d:
                best_k, best_d = k, d
        return best_k

    def ingest_detection(self, d: ms_pb2.Detection, source: str = "own") -> CopTrack:
        return self._upsert(
            target_id=d.target_id,
            t_us=d.header.sim_time_us,
            lat=d.position.lat_deg,
            lon=d.position.lon_deg,
            alt=d.position.alt_m,
            vn=d.velocity_ned_mps.x,
            ve=d.velocity_ned_mps.y,
            vd=d.velocity_ned_mps.z,
            kind=d.kind,
            side=d.side or None,
            source=source,
        )

    def ingest_track_share(self, ts: p2p_pb2.TrackShare) -> CopTrack:
        return self._upsert(
            target_id=ts.target_id,
            t_us=ts.observed_time_us or ts.header.sim_time_us,
            lat=ts.position.lat_deg,
            lon=ts.position.lon_deg,
            alt=ts.position.alt_m,
            vn=ts.velocity_ned_mps.x,
            ve=ts.velocity_ned_mps.y,
            vd=ts.velocity_ned_mps.z,
            kind=ts.kind,
            side=None,
            source=ts.header.source or ts.track_id or "peer",
        )

    def _upsert(self, target_id: str, t_us: int, lat: float, lon: float, alt: float,
                vn: float, ve: float, vd: float, kind: int, side: int | None, source: str) -> CopTrack:
        key = self._find_match(target_id, lat, lon)
        if key is None:
            if target_id:
                key = target_id
            else:
                self._seq += 1
                key = f"cop-{self._seq}"
            tr = CopTrack(track_id=key, target_id=target_id, lat=lat, lon=lon, alt=alt,
                          vn=vn, ve=ve, vd=vd, kind=kind, side=side, t_us=t_us, sources={source})
            self._tracks[key] = tr
            return tr
        tr = self._tracks[key]
        tr.sources.add(source)
        if side is not None:
            tr.side = side
        if target_id and not tr.target_id:
            tr.target_id = target_id
        if t_us >= tr.t_us:
            tr.t_us = t_us
            tr.lat, tr.lon, tr.alt = lat, lon, alt
            tr.vn, tr.ve, tr.vd = vn, ve, vd
            if kind:
                tr.kind = kind
        return tr

    def prune(self, now_us: int, expiry_s: float | None = None) -> None:
        exp_us = round((self.expiry_s if expiry_s is None else expiry_s) * 1e6)
        for k in [k for k, tr in self._tracks.items() if now_us - tr.t_us > exp_us]:
            del self._tracks[k]

    def get(self, target_id: str) -> CopTrack | None:
        return self._tracks.get(target_id)

    def tracks(self) -> list[CopTrack]:
        return [self._tracks[k] for k in sorted(self._tracks)]

    def hostile_targets(self, crit: mp_pb2.EngagementCriteria | None) -> list[CopTrack]:
        hostile = set(crit.hostile_sides) if (crit is not None and crit.hostile_sides) else {entity_pb2.SIDE_RED}
        out = []
        for tr in self.tracks():
            if not tr.target_id:
                continue
            if tr.side in hostile or (
                tr.side is None and tr.kind in (entity_pb2.ENTITY_KIND_GROUND_TARGET, entity_pb2.ENTITY_KIND_AIR_TARGET)
            ):
                out.append(tr)
        return out


def _interp_wez_range(samples: Sequence[ms_pb2.WezRangeSample], az_rad: float) -> float | None:
    if not samples:
        return None
    ordered = sorted(samples, key=lambda s: s.azimuth_rad)
    if az_rad <= ordered[0].azimuth_rad:
        return float(ordered[0].range_m)
    if az_rad >= ordered[-1].azimuth_rad:
        return float(ordered[-1].range_m)
    for i in range(len(ordered) - 1):
        a0, a1 = ordered[i].azimuth_rad, ordered[i + 1].azimuth_rad
        if a0 <= az_rad <= a1:
            if abs(a1 - a0) < 1e-9:
                return float(ordered[i].range_m)
            t = (az_rad - a0) / (a1 - a0)
            return float(ordered[i].range_m + t * (ordered[i + 1].range_m - ordered[i].range_m))
    return float(ordered[-1].range_m)


def _frd_to_ned_vec(q, vx: float, vy: float, vz: float) -> tuple[float, float, float]:
    """NED→FRD 자세 쿼터니언(w,x,y,z)으로 기체 FRD 벡터를 NED로 회전한다."""
    n2 = q.w * q.w + q.x * q.x + q.y * q.y + q.z * q.z
    inv = 1.0 / math.sqrt(n2)
    w, x, y, z = q.w * inv, q.x * inv, q.y * inv, q.z * inv
    r00 = 1.0 - 2.0 * (y * y + z * z)
    r01 = 2.0 * (x * y - w * z)
    r02 = 2.0 * (x * z + w * y)
    r10 = 2.0 * (x * y + w * z)
    r11 = 1.0 - 2.0 * (x * x + z * z)
    r12 = 2.0 * (y * z - w * x)
    r20 = 2.0 * (x * z - w * y)
    r21 = 2.0 * (y * z + w * x)
    r22 = 1.0 - 2.0 * (x * x + y * y)
    return (
        r00 * vx + r01 * vy + r02 * vz,
        r10 * vx + r11 * vy + r12 * vz,
        r20 * vx + r21 * vy + r22 * vz,
    )


def in_wez(
    wez: ms_pb2.WeaponEngagementZone,
    nav: vi_pb2.NavigationReport,
    tgt_lat: float,
    tgt_lon: float,
    tgt_alt: float | None = None,
    seeker_el_deg: float = 0.0,
) -> bool:
    """DEC-119 / IMP-AGT-075: 동적 WeaponEngagementZone(MA_WEZ) 기준으로 3D 경사거리·range_max_guidance·탐색기 3D FOV를 판정한다."""
    k = nav.kinematics
    n, e = ned_offset(k.position.lat_deg, k.position.lon_deg, tgt_lat, tgt_lon)
    n_f, e_f = float(n), float(e)
    d_f = float(k.position.alt_m - tgt_alt) if tgt_alt is not None else 0.0
    dist = math.sqrt(n_f * n_f + e_f * e_f + d_f * d_f)
    bearing = math.atan2(e_f, n_f)
    vn, ve = k.velocity_ned_mps.x, k.velocity_ned_mps.y
    heading = math.atan2(ve, vn) if math.hypot(vn, ve) > 0.5 else 0.0
    az = float(wrap_pi(bearing - heading))
    if 0.0 < wez.fov_half_angle_rad < math.pi - 1e-6:
        if dist > 1e-6:
            el_rad = math.radians(seeker_el_deg)
            ax_frd_x, ax_frd_z = math.cos(el_rad), -math.sin(el_rad)
            q = k.attitude
            if q.w * q.w + q.x * q.x + q.y * q.y + q.z * q.z > 1e-12:
                ax_n, ax_e, ax_d = _frd_to_ned_vec(q, ax_frd_x, 0.0, ax_frd_z)
            else:
                ax_n = ax_frd_x * math.cos(heading)
                ax_e = ax_frd_x * math.sin(heading)
                ax_d = ax_frd_z
            cos_ang = max(-1.0, min(1.0, (ax_n * n_f + ax_e * e_f + ax_d * d_f) / dist))
            if math.acos(cos_ang) > wez.fov_half_angle_rad:
                return False
        elif abs(az) > wez.fov_half_angle_rad:
            return False
    r_max = _interp_wez_range(wez.range_max_guidance, az)
    if r_max is None:
        r_max = _interp_wez_range(wez.range_max_aero, az)
    r_min = _interp_wez_range(wez.range_minimum, az) or 0.0
    if r_max is None or r_max <= 0.0:
        return False
    return r_min <= dist <= r_max


SENSOR_TASKS = ("track", "search_area", "strike")


class PayloadTasker:
    """MS 임무 수행 (IMP-AGT-060, DEC-106). TaskPilot(payload_tasks=True)이 갖고 매 틱 부른다. waypoint와 formation 리더가 쓴다.

    - 표적 위치: 자기 MS Detection과 P2P로 받은 TrackShare만 쓴다(DEC-013). 표적 ID별 관측 시각이 가장 늦은 것
    - 센서: track·search_area·strike 수행 중 자기 camera(StoreLoadout 첫 camera)에 SensorCommand(enable, pointing: 표적
      track_entity, 좌표만 준 타격은 aim_point, 영역은 중심 geo_point)를 내고, RouteTask의 ReconAction 정찰 선회 구간
      (Leg.recon=True) 중에도 정찰 경유점 중심 geo_point를 자동 지향한다(IMP-AGT-079). 작업·정찰 구간이 끝나면(취소·선점·일반 경유점 전환 포함) enable=False
    - track: 표적 위치 둘레 track_standoff_m 선회, 위치가 바뀌면(max(100 m, 반경 10%)) 중심을 옮긴다. 위치를 모르면 제자리에서
      hold_radius_m으로 선회하며 찾는다. 처음 위치를 얻으면 EXECUTING. track_acquire_timeout_s 안에 못 얻으면 FAILED("target not found"),
      갱신이 track_lost_s를 넘게 없으면 FAILED("target lost"). 그 밖에는 취소·선점까지 이어 간다
    - jam: 영역 중심(다각형은 외접 원)을 영역 반경으로 선회(TaskPilot orbit 구간). 원 위에 들면 JammerCommand(enable, radius_m 0 =
      프로파일)를 켜고 EXECUTING. duration_s > 0이면 원 위에서 그 시간을 보낸 뒤 끄고 COMPLETED, 0이면 취소까지 유지.
      jammer가 없으면 FAILED("no jammer")
    - strike: 표적 위치(aim_point 우선, 다음으로 탐지·공유)로 간다(goto 뒤 표적 둘레 hold_radius_m 선회). strike_range_m 안에 들면
      교전 기준을 확인해 어긋나면 REJECTED(사유). 표적 진영을 아직 모르면(hostile_sides가 있고 자기 탐지가 없으면) 계속 다가가며
      기다리고, 범위 안에서 track_acquire_timeout_s를 넘기면 REJECTED("target side unknown"). 통과하면 StrikeLauncher로 발사하고
      제자리 선회하며 결과를 기다린다. 승인은 TaskTracker가 작업 시작 전에 받는다(DEC-088)
    - 링크 상실 선회 중(LostLinkGuard.held, 정책이 continue가 아닐 때): 발사하지 않고 재밍·센서를 끈다. 재개하면 센서는 바로,
      재밍은 다시 원 위에 들면 켠다. 선회한 시간은 track 시간 제한에 넣지 않는다
    시각은 틱의 모의 시간, 입력 순서는 lockstep 수신 순서라 결정적이다.
    """

    def __init__(self, ctx: AgentContext, pilot: TaskPilot):
        self.ctx = ctx
        self.pilot = pilot
        self.tracker = pilot.tracker
        self.launcher = StrikeLauncher(ctx, self.tracker)
        self.detections: list[ms_pb2.Detection] = []   # 이번 틱 자기 탐지 (TrackSharer에 넘긴다)
        self.cop = CopFusion(expiry_s=float(ctx.params.get("cop_expiry_s", 30.0)))
        self.fixes: dict[str, TargetFix] = {}
        self.wez: dict[str, ms_pb2.WeaponEngagementZone] = {}  # DEC-119: payload_id → 최신 동적 WEZ
        self._retargeted: set[str] = set()             # DEC-117: 이미 자율 재배정한 표적 ID
        self._sensor: tuple[str, bytes] | None = None   # 켜 둔 (camera ID, pointing)
        self._s_task: c2_pb2.TaskCommand | None = None
        self._s_held = False
        self._s_leg: Leg | None = None
        self._jammer = ""                              # 켜 둔 jammer ID
        self._task: c2_pb2.TaskCommand | None = None   # 구간을 짠 MS 작업
        self._begin(None)

    def _begin(self, task: c2_pb2.TaskCommand | None) -> None:
        self._task = task
        self._t0_us = self._now_us()
        self._resume_us = 0
        self._held_since: int | None = None
        self._center: tuple[float, float, float] | None = None    # 지금 구간이 겨냥한 표적 위치 (lat, lon, alt)
        self._reported = False                             # EXECUTING을 보냈다
        self._in_range_us: int | None = None               # strike: 진영을 기다리기 시작한 시각
        self._strike_retries = 0                           # strike: 일시 거부 재시도 횟수 (IMP-AGT-075)
        self._retry_after_us: int | None = None            # strike: 재발사 쿨다운 만료 시각
        self.launcher.launched = None

    def _now_us(self) -> int:
        return round(self.ctx.sim_time_s * 1e6)

    def _p(self, name: str, default: float) -> float:
        return float(self.ctx.params.get(name, default))

    # ---- 입력 ----

    def observe(self, p2p_msgs: Iterable[Message]) -> None:
        self.detections = list(self.ctx.ports.ms.detections())
        for d in self.detections:
            tr = self.cop.ingest_detection(d, self.ctx.entity_id)
            if tr.target_id:
                self._note(tr.target_id, tr.t_us, d.position, tr.side, tr.kind)
        for m in p2p_msgs:
            if isinstance(m, p2p_pb2.TrackShare):
                tr = self.cop.ingest_track_share(m)
                if tr.target_id:
                    self._note(tr.target_id, tr.t_us, m.position, tr.side, tr.kind)
        self.cop.prune(self._now_us(), self._p("cop_expiry_s", 30.0))

    def _note(self, target_id: str, t_us: int, pos, side: int | None, kind: int = 0) -> None:
        prev = self.fixes.get(target_id)
        if side is None and prev is not None:
            side = prev.side
        eff_kind = kind or (prev.kind if prev is not None else 0)
        if prev is None or t_us > prev.t_us or (t_us == prev.t_us and prev.side is None and side is not None):
            self.fixes[target_id] = TargetFix(t_us, pos.lat_deg, pos.lon_deg, side, float(pos.alt_m), eff_kind)
        else:
            if side is not None and prev.side != side:
                prev.side = side
            if eff_kind and prev.kind != eff_kind:
                prev.kind = eff_kind

    def _fix(self, task: c2_pb2.TaskCommand) -> TargetFix | None:
        kind = task.WhichOneof("task")
        if kind == "strike" and task.strike.HasField("aim_point"):
            a = task.strike.aim_point
            known = self.fixes.get(task.strike.target_id) if task.strike.target_id else None
            return TargetFix(
                self._now_us(), a.lat_deg, a.lon_deg,
                known.side if known is not None else None,
                float(a.alt_m),
                known.kind if known is not None else 0,
            )
        tid = task.track.target_id if kind == "track" else task.strike.target_id
        return self.fixes.get(tid)

    # ---- 구간 ----

    def plan(self, task: c2_pb2.TaskCommand, nav: vi_pb2.NavigationReport) -> list[Leg]:
        """TaskPilot이 새 MS 작업을 시작할 때 부른다"""
        self._end_task()
        self._begin(task)
        kind = task.WhichOneof("task")
        if kind == "jam":
            lat, lon, r = area_circle(task.jam.area)
            d = task.jam.duration_s
            return [Leg("orbit", lat, lon, 0.0, self.pilot.speed_mps, radius=r or self.pilot.hold_radius_m,
                        duration=d if d > 0 else None)]
        fix = self._fix(task)
        if fix is None:
            return [self._search_leg(nav)]
        self._center = (fix.lat, fix.lon, fix.alt)
        return self._legs_to(kind, fix)

    def _search_leg(self, nav: vi_pb2.NavigationReport) -> Leg:
        p = nav.kinematics.position
        return Leg("orbit", p.lat_deg, p.lon_deg, 0.0, self.pilot.speed_mps, radius=self.pilot.hold_radius_m)

    def _legs_to(self, kind: str, fix: TargetFix) -> list[Leg]:
        speed = self.pilot.speed_mps
        alt = fix.alt if fix.kind == entity_pb2.ENTITY_KIND_AIR_TARGET and fix.alt > 0.0 else 0.0
        if kind == "track":
            return [Leg("orbit", fix.lat, fix.lon, alt, speed, radius=self._p("track_standoff_m", 1500.0))]
        return [Leg("goto", fix.lat, fix.lon, alt, speed, self.pilot.acceptance_m),
                Leg("orbit", fix.lat, fix.lon, alt, speed, radius=self.pilot.hold_radius_m)]

    def _moved(self, fix: TargetFix, limit_m: float) -> bool:
        if self._center is None:
            return True
        n, e = ned_offset(self._center[0], self._center[1], fix.lat, fix.lon)
        if math.hypot(float(n), float(e)) > limit_m:
            return True
        return fix.kind == entity_pb2.ENTITY_KIND_AIR_TARGET and abs(fix.alt - self._center[2]) > 50.0

    # ---- 매 틱 ----

    def step(self, nav: vi_pb2.NavigationReport | None) -> None:
        task = self.tracker.current
        held = self.pilot.link.held
        acts = self.ctx.ports.ms.activities()
        for a in acts:
            if isinstance(a, ms_pb2.WeaponEngagementZone) and a.payload_id:
                self.wez[a.payload_id] = a
        if self._task is not None and task is not self._task:
            self._end_task()
        if not held and nav is not None and bool(self.ctx.params.get("auto_retarget", False)):
            self._maybe_auto_retarget(task)
            task = self.tracker.current
        if self._task is not None:
            if self.launcher.launched is not None:     # 링크 상실 선회 중에도 결과는 받는다
                raw = self.launcher.raw_result(acts)
                if raw is not None:
                    st_act, why_act = raw
                    max_retries = max(0, int(self.ctx.params.get("strike_max_retries", DEFAULT_STRIKE_MAX_RETRIES)))
                    if (
                        st_act == ms_pb2.STRIKE_STATE_REJECTED
                        and why_act in RETRIABLE_STRIKE_REASONS
                        and self._strike_retries < max_retries
                    ):
                        # IMP-AGT-075: 일시 기하 거부 시 즉시 실패 대신 재접근·재발사
                        self._strike_retries += 1
                        self.launcher.launched = None
                        cooldown_s = max(0.0, self._p("strike_retry_cooldown_s", DEFAULT_STRIKE_RETRY_COOLDOWN_S))
                        self._retry_after_us = self._now_us() + round(cooldown_s * 1e6)
                        self.ctx.ports.md.record("strike_retry", f"{why_act}:{self._strike_retries}")
                        if not held and nav is not None:
                            fix = self._fix(self._task)
                            if fix is not None:
                                self._center = (fix.lat, fix.lon, fix.alt)
                                self.pilot.set_legs(self._legs_to("strike", fix), nav)
                    elif st_act == ms_pb2.STRIKE_STATE_IMPACT:
                        self._finish(S.COMMAND_STATE_COMPLETED, "")
                    elif st_act == ms_pb2.STRIKE_STATE_MISSED:
                        self._finish(S.COMMAND_STATE_FAILED, "missed")
                    else:
                        self._finish(S.COMMAND_STATE_FAILED,
                                     f"strike rejected: {why_act}" if why_act else "strike rejected")
                    task = self.tracker.current
            if self._task is not None:
                if held:
                    self._on_held()
                elif nav is not None:
                    self._on_free()
                    self._run(self._task, nav)
                    task = self.tracker.current
        self._update_sensor(task, held)

    def _on_held(self) -> None:
        if self._held_since is None:
            self._held_since = self._now_us()
        if self._jammer:
            self._jam(False)

    def _on_free(self) -> None:
        if self._held_since is not None:
            now = self._now_us()
            self._t0_us += now - self._held_since
            if self._in_range_us is not None:
                self._in_range_us += now - self._held_since
            if self._retry_after_us is not None:
                self._retry_after_us += now - self._held_since
            self._resume_us, self._held_since = now, None

    def _run(self, task: c2_pb2.TaskCommand, nav: vi_pb2.NavigationReport) -> None:
        kind = task.WhichOneof("task")
        if kind == "jam":
            self._run_jam(task)
            return
        if self.launcher.launched is not None:
            return                                         # 발사 뒤: 선회하며 결과를 기다린다
        now = self._now_us()
        fix = self._fix(task)
        if fix is None:
            if now - self._t0_us > round(self._p("track_acquire_timeout_s", 60.0) * 1e6):
                self._finish(S.COMMAND_STATE_FAILED, "target not found")
            return
        if kind == "track":
            if now - max(fix.t_us, self._resume_us) > round(self._p("track_lost_s", 30.0) * 1e6):
                self._finish(S.COMMAND_STATE_FAILED, "target lost")
                return
            if not self._reported:
                self._reported = True
                self.tracker.status(task, S.COMMAND_STATE_EXECUTING)
            if self._moved(fix, max(100.0, 0.1 * self._p("track_standoff_m", 1500.0))):
                self._center = (fix.lat, fix.lon, fix.alt)
                self.pilot.set_legs(self._legs_to(kind, fix), nav)
            return
        # strike
        if self._moved(fix, 100.0):
            self._center = (fix.lat, fix.lon, fix.alt)
            self.pilot.set_legs(self._legs_to(kind, fix), nav)
        if self._retry_after_us is not None and now < self._retry_after_us:
            return
        sid = strike_station(self.ctx, task.strike.weapon_type, target_kind=fix.kind)
        wez = self.wez.get(sid) if sid else None
        if wez is not None:
            wtype = weapon_type_for_station(self.ctx, sid)
            el_deg = DEFAULT_SEEKER_EL_DEG.get(wtype, 0.0)
            tgt_alt = fix.alt if (fix.kind != 0 or task.strike.HasField("aim_point") or fix.alt != 0.0) else None
            if not in_wez(wez, nav, fix.lat, fix.lon, tgt_alt=tgt_alt, seeker_el_deg=el_deg):
                return
        elif distance_m(nav, fix.lat, fix.lon) > self._p("strike_range_m", 3000.0):
            return
        reason = engagement_reason(self.ctx.ports.mp.engagement_criteria(), task.strike.target_id, fix.side,
                                   fix.lat, fix.lon)
        if reason == "side unknown":
            if self._in_range_us is None:
                self._in_range_us = now
            elif now - self._in_range_us > round(self._p("track_acquire_timeout_s", 60.0) * 1e6):
                self._finish(S.COMMAND_STATE_REJECTED, "target side unknown")
            return
        if reason:
            self._finish(S.COMMAND_STATE_REJECTED, reason)
            return
        if not self.launcher.launch(task, target_kind=fix.kind, emit_executing=not self._reported):
            self._finish(S.COMMAND_STATE_FAILED, "no store")
            return
        self._reported = True
        self.pilot.set_legs([self._search_leg(nav)], nav)

    def _maybe_auto_retarget(self, task: c2_pb2.TaskCommand | None) -> None:
        """DEC-117 / IMP-AGT-075: auto_retarget=True이고 유휴 또는 SearchArea 중이면 COP 미할당 적 표적으로 자율 전환한다."""
        if task is not None and task.WhichOneof("task") != "search_area":
            return
        crit = self.ctx.ports.mp.engagement_criteria()
        for tr in self.cop.hostile_targets(crit):
            if tr.target_id in self._retargeted:
                continue
            self._retargeted.add(tr.target_id)
            mode = str(self.ctx.params.get("auto_retarget_mode", "track"))
            new_task = c2_pb2.TaskCommand(
                task_id=f"{self.ctx.entity_id}-auto-{tr.target_id}",
                assignees=[self.ctx.entity_id],
            )
            wtype = preferred_weapon_type(self.ctx, tr.kind) if mode == "strike" else ""
            if mode == "strike" and wtype:
                new_task.strike.target_id = tr.target_id
                new_task.strike.weapon_type = wtype
            else:
                new_task.track.target_id = tr.target_id
            self.tracker.handle(new_task)
            self.ctx.ports.md.record("auto_retarget", tr.target_id)
            cancelled = [task.task_id] if task is not None and task.task_id else []
            send_plan_modification_request(
                self.ctx,
                "AUTO_RETARGET",
                f"auto retarget to {tr.target_id}",
                request_id=f"{self.ctx.entity_id}-retarget-pmr-{tr.target_id}",
                added_tasks=[new_task],
                cancelled_task_ids=cancelled,
            )
            break

    def _run_jam(self, task: c2_pb2.TaskCommand) -> None:
        if not first_payload(self.ctx, "jammer"):
            self._finish(S.COMMAND_STATE_FAILED, "no jammer")
            return
        if not self._jammer and self.pilot._on_station_since is not None:
            self._jam(True)
            if not self._reported:
                self._reported = True
                self.tracker.status(task, S.COMMAND_STATE_EXECUTING)

    def _jam(self, on: bool) -> None:
        jid = first_payload(self.ctx, "jammer") if on else self._jammer
        cmd = ms_pb2.JammerCommand(payload_id=jid, enable=on, radius_m=0.0)
        if on and self._task is not None:
            cmd.header.correlation_id = self._task.task_id
        self.ctx.ports.ms.command(cmd)
        self.ctx.ports.md.record("jammer", "on" if on else "off")
        self._jammer = jid if on else ""

    def _finish(self, state: int, reason: str = "") -> None:
        self.pilot.clear_legs()
        self.tracker.finish(state, reason)
        self.tracker.changed = False
        self._end_task()

    def _end_task(self) -> None:
        if self._jammer:
            self._jam(False)
        self._task = None
        self.launcher.launched = None

    @property
    def active(self) -> bool:
        """수행 중인 MS 작업이나 켜 둔 센서가 있다"""
        return self._task is not None or self._sensor is not None

    def release_payloads(self) -> None:
        """작업 수행을 멈춘다(편대 리더가 추종기로 바뀐 경우). 켜 둔 재밍·센서를 끈다"""
        if self._task is not None:
            self._end_task()
        self._update_sensor(None, False)

    # ---- 센서 ----

    def _update_sensor(self, task: c2_pb2.TaskCommand | None, held: bool) -> None:
        leg = self.pilot.leg
        if task is self._s_task and held == self._s_held and leg is self._s_leg:
            return                                         # 대부분의 틱: 바뀐 것이 없다
        self._s_task, self._s_held, self._s_leg = task, held, leg
        want = None if held or task is None else self._pointing(task, leg)
        if want == self._sensor:
            return
        if want is None:
            cam = self._sensor[0]
            self.ctx.ports.ms.command(ms_pb2.SensorCommand(payload_id=cam, enable=False))
            self.ctx.ports.md.record("sensor", "off")
        else:
            cmd = ms_pb2.SensorCommand(payload_id=want[0], enable=True)
            cmd.pointing.ParseFromString(want[1])
            cmd.header.correlation_id = task.task_id
            self.ctx.ports.ms.command(cmd)
            self.ctx.ports.md.record("sensor", task.task_id)
        self._sensor = want

    def _pointing(self, task: c2_pb2.TaskCommand, leg: Leg | None = None) -> tuple[str, bytes] | None:
        kind = task.WhichOneof("task")
        if kind == "route":
            if leg is None or not leg.recon:
                return None
            cam = first_payload(self.ctx, "camera")
            if not cam:
                return None
            g = ms_pb2.GimbalPointing()
            g.geo_point.lat_deg, g.geo_point.lon_deg = leg.lat, leg.lon
            return cam, g.SerializeToString(deterministic=True)
        if kind not in SENSOR_TASKS:
            return None
        cam = first_payload(self.ctx, "camera")
        if not cam:
            return None
        g = ms_pb2.GimbalPointing()
        if kind == "track":
            g.track_entity = task.track.target_id
        elif kind == "strike" and task.strike.target_id:
            g.track_entity = task.strike.target_id
        elif kind == "strike":
            g.geo_point.CopyFrom(task.strike.aim_point)
        else:
            lat, lon = area_centroid(task.search_area.area)
            g.geo_point.lat_deg, g.geo_point.lon_deg = lat, lon
        return cam, g.SerializeToString(deterministic=True)

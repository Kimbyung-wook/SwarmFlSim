"""C2 변환기 (IMP-GW-006).

- 1단계: TaskStatus, ApprovalRequest를 UCI로 내보낸다.
- 2단계: 외부 MA_TaskCommand를 내부 TaskCommand로(DEC-068), 외부 승인 응답을 ApprovalResponse로(DEC-075) 바꾼다.

MA_TaskCommand는 "TaskID 작업을 CapabilityID 능력으로 수행하라"는 명령이고 작업 내용(목적지·영역)은
임무 계획(MP)에 따로 둔다. 임무 계획 연동 전까지 Gateway는 다음 규칙을 쓴다 (계약 변경 요청 CR-GW-003).
- Command 항목 하나 = 수행 기체 하나. CapabilityID.DescriptiveLabel = "<엔티티 ID>/<작업 종류>"
- 작업 종류: 위치 정보가 필요 없는 hold(현재 위치 선회 대기), return_to_base
- TaskID.DescriptiveLabel = 내부 task_id. CommandState CANCEL = 취소
"""
from __future__ import annotations

import datetime as dt

from swarm.v1 import c2_pb2, common_pb2
from swarm_api.keys import ENTITY_ID_RE

from ..envelope import to_ascii
from ..lacal import uci_timestamp
from .base import ConvContext, ConversionError, Converter, label_ok, register

_CMD_PROCESSING = {
    common_pb2.COMMAND_STATE_UNSPECIFIED: "RECEIVED",
    common_pb2.COMMAND_STATE_ACCEPTED: "ACCEPTED",
    common_pb2.COMMAND_STATE_EXECUTING: "ACCEPTED",
    common_pb2.COMMAND_STATE_COMPLETED: "ACCEPTED",
    common_pb2.COMMAND_STATE_REJECTED: "REJECTED",
    common_pb2.COMMAND_STATE_FAILED: "REJECTED",
    common_pb2.COMMAND_STATE_CANCELLED: "CANCELED",
}

_CHANGE_TO_UCI = {
    c2_pb2.PACKAGE_CHANGE_TYPE_UNSPECIFIED: "FORM_NEW_PACKAGE",
    c2_pb2.PACKAGE_CHANGE_TYPE_FORM_NEW: "FORM_NEW_PACKAGE",
    c2_pb2.PACKAGE_CHANGE_TYPE_JOIN: "JOIN_PACKAGE",
    c2_pb2.PACKAGE_CHANGE_TYPE_LEAVE: "LEAVE_PACKAGE",
    c2_pb2.PACKAGE_CHANGE_TYPE_UPDATE_LEADER: "UPDATE_PACKAGE_LEADER",
    c2_pb2.PACKAGE_CHANGE_TYPE_REQUEST_ELECTION: "REQUEST_PACKAGE_ELECTION",
}
_CHANGE_FROM_UCI = {
    "FORM_NEW_PACKAGE": c2_pb2.PACKAGE_CHANGE_TYPE_FORM_NEW,
    "JOIN_PACKAGE": c2_pb2.PACKAGE_CHANGE_TYPE_JOIN,
    "LEAVE_PACKAGE": c2_pb2.PACKAGE_CHANGE_TYPE_LEAVE,
    "UPDATE_PACKAGE_LEADER": c2_pb2.PACKAGE_CHANGE_TYPE_UPDATE_LEADER,
    "REQUEST_PACKAGE_ELECTION": c2_pb2.PACKAGE_CHANGE_TYPE_REQUEST_ELECTION,
}

_NOTIF_SEVERITY = {
    c2_pb2.NOTIFICATION_SEVERITY_UNSPECIFIED: "INFORMATIONAL",
    c2_pb2.NOTIFICATION_SEVERITY_INFORMATIONAL: "INFORMATIONAL",
    c2_pb2.NOTIFICATION_SEVERITY_ADVISORY: "ADVISORY",
    c2_pb2.NOTIFICATION_SEVERITY_CAUTION: "CAUTION",
    c2_pb2.NOTIFICATION_SEVERITY_WARNING: "WARNING",
}

# NotificationKind ↔ NotificationPerspectiveEnum (공개 6.0a XSD 1:1 매핑, DEC-122)
_NOTIF_PERSPECTIVE = {
    c2_pb2.NOTIFICATION_KIND_UNSPECIFIED: "OTHER",
    c2_pb2.NOTIFICATION_KIND_LINK_LOST: "LOST",
    c2_pb2.NOTIFICATION_KIND_LINK_RECOVERED: "NEW",
    c2_pb2.NOTIFICATION_KIND_TASK_REJECTED: "TASK_SUBJECT",
    c2_pb2.NOTIFICATION_KIND_TASK_CANCELLED: "CAPABILITY_COMMAND_SUBJECT",
    c2_pb2.NOTIFICATION_KIND_FAULT: "STATE",
    c2_pb2.NOTIFICATION_KIND_LEADER_CHANGED: "CAPABILITY_MANAGEMENT_SUBJECT",
}

_NOTIF_STATE = {
    c2_pb2.NOTIFICATION_KIND_LINK_RECOVERED: "CLOSED",
    c2_pb2.NOTIFICATION_KIND_TASK_CANCELLED: "CANCELED",
}


def _ascii_narrative(text: str) -> str:
    folded = to_ascii(text)
    cleaned = "".join(c if 0x20 <= ord(c) <= 0x7E else " " for c in folded).strip()
    return label_ok(cleaned)

_EXECUTION = {
    common_pb2.COMMAND_STATE_UNSPECIFIED: "EXECUTION_PENDING",
    common_pb2.COMMAND_STATE_ACCEPTED: "EXECUTION_PENDING",
    common_pb2.COMMAND_STATE_EXECUTING: "EXECUTING",
    common_pb2.COMMAND_STATE_COMPLETED: "COMPLETED",
    common_pb2.COMMAND_STATE_REJECTED: "DROPPED",
    common_pb2.COMMAND_STATE_FAILED: "FAILED",
    common_pb2.COMMAND_STATE_CANCELLED: "CANCELED",
}

# 외부 명령으로 받을 수 있는 작업 종류 (oneof 필드 이름)
IMPORTABLE_TASKS = ("hold", "return_to_base")

APPROVAL_WINDOW = dt.timedelta(seconds=60)


@register
class TaskStatusConverter(Converter):
    proto = "swarm.v1.TaskStatus"

    def to_uci(self, msg: c2_pb2.TaskStatus, ctx: ConvContext) -> dict:
        state = _EXECUTION.get(msg.state, "EXECUTION_PENDING")
        out: dict = {
            "ExecutingSystemOrPackage": {"SystemID": ctx.system(msg.header.source)},
            "ExecutionState": state,
            "TaskID": ctx.ids.ref("task", msg.task_id),
        }
        if state in ("DROPPED", "FAILED"):
            reason = {"Reason": "CAPABILITY_PERFORMANCE"}
            if msg.reason:
                reason["Description"] = label_ok(msg.reason)
            out["ExecutionStateReason"] = reason
        return out


@register
class ApprovalRequestConverter(Converter):
    proto = "swarm.v1.ApprovalRequest"

    def to_uci(self, msg: c2_pb2.ApprovalRequest, ctx: ConvContext) -> dict:
        ctx.approvals.put(msg.request_id, None, msg.header.source)   # 응답을 요청 기체에게만 보내려고 기억한다
        return {
            "RequestID": ctx.ids.ref("request", msg.request_id),
            "RequestState": "NEW",
            "Approver": {"OperatorRoleID": ctx.ids.ref("operator_role", ctx.gcs)},
            "ApprovalReferences": {
                "ApprovalPolicyID": ctx.ids.ref("policy", "engagement"),
                "ApprovalItem": {"RequirementExecutionApproval": {
                    "RequirementID": {"TaskID": ctx.ids.ref("task", msg.task_id)}}},
            },
            "RespondBy": uci_timestamp(ctx.now() + APPROVAL_WINDOW),
        }


@register
class ApprovalResponseConverter(Converter):
    """외부 승인 응답 (IMP-GW-020, DEC-075). 처리가 끝난(COMPLETED) APPROVED·REJECTED만 응답으로 본다.
    PENDING·CANCELED는 ApprovalResponse.approved(참/거짓)로 표현할 수 없어 거부한다.
    요청 기체를 알면(Gateway가 그 요청을 내보냈으면) 그 기체로, 모르면 dst를 비워 보낸다(request_id로 가려진다)."""
    proto = "swarm.v1.ApprovalResponse"

    def from_uci(self, data: dict, ctx: ConvContext) -> tuple[c2_pb2.ApprovalResponse, list[str]]:
        processing = data["RequestProcessingState"]
        if processing != "COMPLETED":
            raise ConversionError(f"RequestProcessingState {processing} is not a final response")
        state = data["ApprovalRequestProcessingState"]
        if state not in ("APPROVED", "REJECTED"):
            raise ConversionError(f"ApprovalRequestProcessingState {state} has no internal form")
        request_id = ctx.ids.internal(data["RequestID"])
        msg = c2_pb2.ApprovalResponse(request_id=request_id, approved=state == "APPROVED")
        requester = ctx.approvals.get(request_id)
        return msg, [requester] if requester else []


@register
class TaskCommandConverter(Converter):
    proto = "swarm.v1.TaskCommand"

    def to_uci(self, msg: c2_pb2.TaskCommand, ctx: ConvContext) -> dict:
        kind = msg.WhichOneof("task") or ""
        if not msg.cancel and kind not in IMPORTABLE_TASKS:
            raise ConversionError(f"task kind {kind!r} has no UCI form (only {IMPORTABLE_TASKS})")
        if not msg.assignees:
            raise ConversionError("assignees is empty")
        return {"Command": [{"Capability": {
            "CommandID": ctx.ids.ref("command", f"{msg.task_id}/{a}"),
            "CommandState": "CANCEL" if msg.cancel else "NEW",
            "CapabilityID": ctx.ids.ref("capability", f"{a}/{kind or 'hold'}"),
            "Ranking": {"Rank": {"Priority": 0, "PrecedenceWithinPriority": 0}},
            "TaskID": ctx.ids.ref("task", msg.task_id),
        }} for a in msg.assignees]}

    def from_uci(self, data: dict, ctx: ConvContext) -> tuple[c2_pb2.TaskCommand, list[str]]:
        commands = data.get("Command") or []
        msg = c2_pb2.TaskCommand()
        kinds: set[str] = set()
        states: set[str] = set()
        task_ids: set[str] = set()
        for cmd in commands:
            cap = cmd.get("Capability")
            if cap is None:
                raise ConversionError("only Capability commands are supported")
            label = ctx.ids.internal(cap.get("CapabilityID"))
            entity, _, kind = label.partition("/")
            if not ENTITY_ID_RE.match(entity):
                raise ConversionError(f"CapabilityID label {label!r} does not name an entity")
            kinds.add(kind)
            states.add(cap.get("CommandState", ""))
            task_ids.add(ctx.ids.internal(cap.get("TaskID")))
            if entity not in msg.assignees:
                msg.assignees.append(entity)
        if not msg.assignees:
            raise ConversionError("no Command")
        if len(task_ids) != 1 or len(states) != 1:
            raise ConversionError("commands must share one TaskID and CommandState")
        msg.task_id = task_ids.pop()
        state = states.pop()
        if state == "CANCEL":
            msg.cancel = True
        else:
            if len(kinds) != 1 or not kinds <= set(IMPORTABLE_TASKS):
                raise ConversionError(f"unsupported task kind(s) {sorted(kinds)}")
            getattr(msg, kinds.pop()).SetInParent()
        msg.header.source = ctx.gcs
        return msg, list(msg.assignees)


@register
class GroupAssignmentConverter(Converter):
    """팀(패키지) 구성 명령 양방향 변환기 (DEC-118, Command-2)"""
    proto = "swarm.v1.GroupAssignment"

    def to_uci(self, msg: c2_pb2.GroupAssignment, ctx: ConvContext) -> dict:
        if not msg.group_id:
            raise ConversionError("group_id is empty")
        members = [m for m in msg.members if m]
        if not members:
            raise ConversionError("members is empty (SystemID requires 1..unbounded)")
        change = _CHANGE_TO_UCI.get(msg.change_type)
        if change is None:
            raise ConversionError(f"unsupported PackageChangeType {msg.change_type}")
        out: dict = {
            "CommandID": ctx.ids.ref("command", msg.command_id or f"{msg.group_id}/pkg"),
            "CommandState": "NEW",
            "PackageID": ctx.ids.ref("package", msg.group_id),
            "ChangeType": change,
            "SystemID": [ctx.system(m) for m in members],
        }
        if msg.leader:
            out["PackageLeaderID"] = ctx.system(msg.leader)
        return out

    def from_uci(self, data: dict, ctx: ConvContext) -> tuple[c2_pb2.GroupAssignment, list[str]]:
        cmd_state = data.get("CommandState", "")
        if cmd_state not in ("NEW", "UPDATE"):
            raise ConversionError(f"unsupported CommandState {cmd_state!r} for GroupAssignment")
        change = _CHANGE_FROM_UCI.get(data.get("ChangeType", ""))
        if change is None:
            raise ConversionError(f"unsupported ChangeType {data.get('ChangeType')!r}")
        group_id = ctx.ids.internal(data.get("PackageID"))
        if not group_id:
            raise ConversionError("PackageID is empty")
        raw_systems = data.get("SystemID") or []
        if not raw_systems:
            raise ConversionError("SystemID is empty")
        members: list[str] = []
        for ref in raw_systems:
            entity = ctx.ids.internal(ref)
            if not ENTITY_ID_RE.match(entity):
                raise ConversionError(f"SystemID {entity!r} does not name an entity")
            if entity not in members:
                members.append(entity)
        leader = ""
        if "PackageLeaderID" in data:
            leader = ctx.ids.internal(data["PackageLeaderID"])
            if not ENTITY_ID_RE.match(leader):
                raise ConversionError(f"PackageLeaderID {leader!r} does not name an entity")
        command_id = ctx.ids.internal(data.get("CommandID"))
        msg = c2_pb2.GroupAssignment(
            group_id=group_id,
            members=members,
            command_id=command_id,
            change_type=change,
            leader=leader,
        )
        msg.header.source = ctx.gcs
        dst = list(members)
        if leader and leader not in dst:
            dst.append(leader)
        return msg, dst


@register
class GroupAssignmentStatusConverter(Converter):
    """팀(패키지) 구성 명령 상태 변환기 (DEC-118, Command-2; CommandStateGate 대상)"""
    proto = "swarm.v1.GroupAssignmentStatus"

    def to_uci(self, msg: c2_pb2.GroupAssignmentStatus, ctx: ConvContext) -> dict:
        state = _CMD_PROCESSING.get(msg.state, "RECEIVED")
        out: dict = {
            "CommandID": ctx.ids.ref("command", msg.command_id or f"{msg.group_id}/pkg"),
            "CommandProcessingState": state,
        }
        if state == "REJECTED":
            reason = {"Reason": "CAPABILITY_PERFORMANCE"}
            if msg.reason:
                reason["Description"] = label_ok(msg.reason)
            out["CommandProcessingStateReason"] = reason
        return out


@register
class SystemNotificationConverter(Converter):
    """핵심 운용 사건 알림 변환기 (DEC-122, 일반 명령 Ack 용도 금지)"""
    proto = "swarm.v1.SystemNotification"

    def to_uci(self, msg: c2_pb2.SystemNotification, ctx: ConvContext) -> dict:
        source = msg.header.source
        if not source:
            raise ConversionError("header.source is empty")
        perspective = _NOTIF_PERSPECTIVE.get(msg.kind)
        if perspective is None:
            raise ConversionError(f"unsupported NotificationKind {msg.kind}")
        severity = _NOTIF_SEVERITY.get(msg.severity)
        if severity is None:
            raise ConversionError(f"unsupported NotificationSeverity {msg.severity}")
        subjects = [s for s in msg.subject_ids if s]
        if not subjects:
            system_subject: dict = {"SystemID": ctx.system(source)}
        elif len(subjects) == 1:
            token = subjects[0]
            if token == "ALL":
                system_subject = {"ALL": ""}
            elif token == "NON":
                system_subject = {"NON": ""}
            else:
                system_subject = {"SystemID": ctx.system(token)}
        elif msg.kind == c2_pb2.NOTIFICATION_KIND_LEADER_CHANGED and msg.related_id:
            system_subject = {"PackageID": ctx.ids.ref("package", msg.related_id)}
        else:
            system_subject = {"SystemID": ctx.system(subjects[0])}
        notif_id = msg.notification_id or f"{source}/{msg.kind}/{msg.header.sim_time_us}"
        out: dict = {
            "NotificationID": ctx.ids.ref("notification", notif_id),
            "NotificationState": _NOTIF_STATE.get(msg.kind, "ACTIVE"),
            "Timestamp": ctx.ts(),
            "Source": {"SystemID": ctx.system(source)},
            "Severity": severity,
            "SystemSubjectIDs": system_subject,
            "SystemPerspective": [perspective],
        }
        if len(subjects) > 1:
            out["AppliesTo"] = [{"SystemID": ctx.system(s)} for s in subjects]
        narrative = _ascii_narrative(msg.message) if msg.message else ""
        if narrative:
            out["NotificationNarrative"] = narrative
        return out

"""L1 포트 구현 (IMP-AGT-003, DEC-013).

MA 플러그인은 이 포트로만 외부와 통신한다. 포트는 버스 객체를 갖지 않고 Vehicle을 거쳐
런타임에 송신을 맡긴다. sim/ctrl·truth·link는 어떤 포트로도 보이지 않는다.

수신 버퍼는 이중 버퍼다. 프레임 사이에 도착한 메시지는 pending에 쌓이고, 프레임 시작 때
current로 넘어간다. inbox()는 current를 돌려주고 비운다 ("지난 프레임 이후 도착한 메시지").
"""

from collections import deque
from collections.abc import Sequence
from typing import TYPE_CHECKING

from google.protobuf.message import Message

from swarm.v1 import c2_pb2, mp_pb2, ms_pb2, vi_pb2

from .reporting import COMMAND_TERMINAL, LOADOUT_KEY, vi_key

if TYPE_CHECKING:
    from .vehicle import Vehicle

_STATUS_LIMIT = 256
_MS_COMMANDS = ("SensorCommand", "JammerCommand", "StrikeCommand")


class FrameBuffer:
    """프레임 단위 이중 버퍼"""

    def __init__(self, limit: int = 4096) -> None:
        self._pending: deque[Message] = deque(maxlen=limit)
        self._current: list[Message] = []

    def push(self, msg: Message) -> None:
        self._pending.append(msg)

    def flip(self) -> None:
        if self._pending:
            self._current = list(self._pending)
            self._pending.clear()
        else:                          # 대부분의 프레임: 받은 것이 없다 (DEC-086)
            self._current = []

    def take(self) -> list[Message]:
        out, self._current = self._current, []
        return out

    def peek(self) -> list[Message]:
        return list(self._current)

    def clear(self) -> None:
        self._pending.clear()
        self._current = []


class C2PortImpl:
    def __init__(self, vehicle: "Vehicle") -> None:
        self._v = vehicle
        self.buffer = FrameBuffer()

    def inbox(self) -> Sequence[Message]:
        return self.buffer.take()

    def send(self, msg: Message) -> None:
        if isinstance(msg, c2_pb2.DataPayloadTx) and msg.destinations:
            dst = list(msg.destinations)
        else:
            gcs = self._v.spec.controlling_gcs
            if not gcs:
                self._v.warn("c2 send dropped: no controlling_gcs")
                return
            dst = [gcs]
        self._v.send_link("c2", msg, dst)
        if isinstance(msg, c2_pb2.TaskStatus):        # 링크 복구 재보고(DEC-101) · O-54 상태 조회(DEC-141)
            with self._v._rt._state_lock:
                if msg.state in COMMAND_TERMINAL:
                    self._v.task_reports.pop(msg.task_id, None)
                    for rid in [r for r, req in self._v.pending_approvals.items() if req.task_id == msg.task_id]:
                        self._v.pending_approvals.pop(rid, None)
                else:
                    copy = c2_pb2.TaskStatus()
                    copy.CopyFrom(msg)
                    self._v.task_reports[msg.task_id] = copy
        elif isinstance(msg, c2_pb2.ApprovalRequest): # O-54 실행 중 합류 승인 상태 스냅샷(DEC-141)
            with self._v._rt._state_lock:
                copy = c2_pb2.ApprovalRequest()
                copy.CopyFrom(msg)
                self._v.pending_approvals[msg.request_id] = copy


class VIPortImpl:
    def __init__(self, vehicle: "Vehicle") -> None:
        self._v = vehicle
        self._status: deque[vi_pb2.FlightCommandStatus] = deque(maxlen=_STATUS_LIMIT)
        self._n = 0

    def nav(self) -> vi_pb2.NavigationReport | None:
        return self._v.nav

    def capability(self) -> vi_pb2.FlightCapability:
        return self._v.capability

    def system_status(self) -> vi_pb2.SystemStatus | None:
        return self._v.system_status

    def command(self, cmd: vi_pb2.FlightCommand) -> None:
        if not cmd.command_id:
            self._n += 1
            cmd.command_id = f"{self._v.entity_id}-fc-{self._n}"
        self._v.stamp(cmd)
        if self._v.bridge is not None:              # 하네스가 FA 역할 (DEC-113). 상태는 하네스에서 온다
            self._v.bridge.flight_command(self._v, cmd)
            return
        self.push_status(self._v.fa.on_command(cmd))

    def command_status(self) -> Sequence[vi_pb2.FlightCommandStatus]:
        out = list(self._status)
        self._status.clear()
        return out

    def push_status(self, st: vi_pb2.FlightCommandStatus) -> None:
        self._v.stamp(st)
        self._status.append(st)
        self._v.vi_reports.note(vi_key("FlightCommandStatus", st), st)  # GCS 변화 보고 (DEC-071)
        self._v.last_command_status = st                                 # 링크 복구 재보고 (DEC-101)


class MSPortImpl:
    def __init__(self, vehicle: "Vehicle") -> None:
        self._v = vehicle
        self._loadout = ms_pb2.StoreLoadout(stores=list(vehicle.spec.payloads))
        self._from_payload = False   # Payload가 낸 StoreLoadout을 받았으면 그것이 기준이다 (DEC-088)
        self.detection_buffer = FrameBuffer()
        self.activity_buffer = FrameBuffer()
        if self._loadout.stores:     # 시작 보고. 적재가 없는 기체는 보내지 않는다
            vehicle.ms_reports.note(LOADOUT_KEY, self._loadout)

    def loadout(self) -> ms_pb2.StoreLoadout:
        return self._loadout

    def detections(self) -> Sequence[ms_pb2.Detection]:
        return self.detection_buffer.take()

    def command(self, msg: Message) -> None:
        name = msg.DESCRIPTOR.name
        if name not in _MS_COMMANDS:
            raise TypeError(f"ms.command: unsupported message {name}")
        self._v.send_onboard(msg)

    def activities(self) -> Sequence[Message]:
        return self.activity_buffer.take()

    def on_activity(self, msg: Message) -> None:
        # 발사가 확인되면 잔량을 줄인다. Payload의 StoreLoadout을 받은 뒤로는 그 값을 따른다
        if (not self._from_payload and isinstance(msg, ms_pb2.StrikeActivity)
                and msg.state == ms_pb2.STRIKE_STATE_LAUNCHED):
            for store in self._loadout.stores:
                if store.id == msg.payload_id and store.count > 0:
                    store.count -= 1
                    self._v.ms_reports.note(LOADOUT_KEY, self._loadout)
        self.activity_buffer.push(msg)

    def on_loadout(self, msg: ms_pb2.StoreLoadout) -> None:
        """onboard/<id>/StoreLoadout (Payload, 처음 프레임과 잔량이 바뀐 프레임). GCS 보고는 값이 바뀔 때만 나간다"""
        self._from_payload = True
        self._loadout = msg
        self._v.ms_reports.note(LOADOUT_KEY, msg)


class MPPortImpl:
    def __init__(self, vehicle: "Vehicle", plan: mp_pb2.MissionPlan | None,
                 criteria: mp_pb2.EngagementCriteria | None) -> None:
        self._v = vehicle
        self._plan = self._own(plan) if plan is not None else None
        self._criteria = criteria
        self._routes: dict[str, mp_pb2.RoutePlan] = {}
        self.mod_req_buffer = FrameBuffer()
        self.mod_status_buffer = FrameBuffer()

    def _own(self, plan: mp_pb2.MissionPlan) -> mp_pb2.MissionPlan:
        """이 기체가 맡은 작업과 속한 편대만 남긴다"""
        eid = self._v.entity_id
        out = mp_pb2.MissionPlan()
        out.header.CopyFrom(plan.header)
        out.plan_id = plan.plan_id
        out.tasks.extend(t for t in plan.tasks if eid in t.assignees)
        out.formations.extend(f for f in plan.formations if eid in f.members)
        return out

    def mission_plan(self) -> mp_pb2.MissionPlan | None:
        return self._plan

    def route_plans(self) -> Sequence[mp_pb2.RoutePlan]:
        return [self._routes[k] for k in sorted(self._routes)]

    def engagement_criteria(self) -> mp_pb2.EngagementCriteria | None:
        return self._criteria

    def plan_modification_requests(self) -> Sequence[mp_pb2.PlanModificationRequest]:
        """지난 프레임 이후 도착한 계획 변경 요청. 호출하면 비워진다 (DEC-130)."""
        return self.mod_req_buffer.take()

    def plan_modification_statuses(self) -> Sequence[mp_pb2.PlanModificationStatus]:
        """지난 프레임 이후 도착한 계획 변경 상태. 호출하면 비워진다 (DEC-130)."""
        return self.mod_status_buffer.take()

    def send(self, msg: Message) -> None:
        """통제 GCS로 MP 메시지를 보낸다 (PlanModificationRequest / PlanModificationStatus, DEC-130)."""
        gcs = self._v.spec.controlling_gcs
        if not gcs:
            self._v.warn("mp send dropped: no controlling_gcs")
            return
        self._v.send_link("mp", msg, [gcs])

    def on_message(self, msg: Message) -> None:
        if isinstance(msg, mp_pb2.MissionPlan):
            self._plan = self._own(msg)
        elif isinstance(msg, mp_pb2.RoutePlan):
            if not msg.entity_id or msg.entity_id == self._v.entity_id:
                self._routes[msg.route_id] = msg
        elif isinstance(msg, mp_pb2.EngagementCriteria):
            self._criteria = msg
        elif isinstance(msg, mp_pb2.PlanModificationRequest):
            if not msg.entity_id or msg.entity_id == self._v.entity_id:
                self.mod_req_buffer.push(msg)
        elif isinstance(msg, mp_pb2.PlanModificationStatus):
            if not msg.entity_id or msg.entity_id == self._v.entity_id:
                self.mod_status_buffer.push(msg)


class P2PPortImpl:
    def __init__(self, vehicle: "Vehicle") -> None:
        self._v = vehicle
        self.buffer = FrameBuffer()

    def send(self, msg: Message, to: Sequence[str] | None = None) -> None:
        if to is not None:
            dst = list(to)
        elif isinstance(msg, c2_pb2.DataPayloadTx) and msg.destinations:
            dst = list(msg.destinations)
        else:
            dst = []
        self._v.send_link("p2p", msg, dst)

    def inbox(self) -> Sequence[Message]:
        return self.buffer.take()


class MDPortImpl:
    """지표 기록. 계약에 MD 메시지·키가 없어 런타임 메모리에만 남긴다 (계약 변경 요청)"""

    def __init__(self, vehicle: "Vehicle", limit: int = 10000) -> None:
        self._v = vehicle
        self.records: deque[tuple[int, str, float | str]] = deque(maxlen=limit)

    def record(self, name: str, value: float | str) -> None:
        self.records.append((self._v.frame, name, value))


class PortsImpl:
    def __init__(self, vehicle: "Vehicle", plan: mp_pb2.MissionPlan | None,
                 criteria: mp_pb2.EngagementCriteria | None) -> None:
        self.c2 = C2PortImpl(vehicle)
        self.vi = VIPortImpl(vehicle)
        self.ms = MSPortImpl(vehicle)
        self.mp = MPPortImpl(vehicle, plan, criteria)
        self.p2p = P2PPortImpl(vehicle)
        self.md = MDPortImpl(vehicle)

    def flip(self) -> None:
        self.c2.buffer.flip()
        self.p2p.buffer.flip()
        self.ms.detection_buffer.flip()
        self.ms.activity_buffer.flip()
        self.mp.mod_req_buffer.flip()
        self.mp.mod_status_buffer.flip()


# c2 수신으로 받는 메시지 (그 밖의 것은 버린다)
C2_INBOUND = (c2_pb2.TaskCommand, c2_pb2.FormationCommand, c2_pb2.GroupAssignment, c2_pb2.ApprovalResponse,
              c2_pb2.GcsHeartbeat, c2_pb2.DataPayloadRx)

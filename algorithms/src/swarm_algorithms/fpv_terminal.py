"""MA "fpv_terminal" (IMP-AGT-077, DEC-138, DEC-013, DEC-078): 모기 발사 독립 FPV 종말 돌입 MA.

L1 포트(vi, mp, c2, ms, p2p, md)만 사용하며 결정론적으로 동작한다.
- 초기 임무: ctx.ports.mp.mission_plan()의 StrikeTask(target_id/aim_point) 또는 C2 TaskCommand(strike/move_to/hold/cancel).
- 표적 위치 우선순위: (1) 자체 카메라 ms.detections() -> (2) P2P TrackShare -> (3) StrikeTask.aim_point / MoveTo 좌표.
- 종말 돌입: 표적 위치로 cruise_speed_mps(기본 28 m/s) 3D HSA 직선 돌입(고도 포함). 표적 미확보/취소/Hold 시 배회(loiter_radius_m).
- 재밍·C2 대응: LinkMonitor(DEC-078, 기본 lost_link_policy="continue")로 GCS 링크 상실 중에도 마지막 표적/자체 탐지 기반 자율 돌입 유지;
  링크 생존 시 C2 TaskCommand(strike/move_to/hold/cancel)로 즉시 표적 재지정 또는 취소(배회 전환).
"""

import math
from collections.abc import Sequence

from google.protobuf.message import Message

from swarm.v1 import c2_pb2, common_pb2, mp_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_api import AgentContext, MissionAutonomy, ParamDef, ParamLayer
from swarm_api.geo import ned_offset

from .common import (
    LOST_LINK_POLICIES,
    CommandIds,
    LinkMonitor,
    PlanWatcher,
    first_payload,
    invalid_reason,
    send_notification,
    turn_radius,
)

_S = common_pb2
_SUPPORTED_TASKS = ("strike", "move_to", "hold")


def _track_target_id(msg: p2p_pb2.TrackShare) -> str:
    if msg.target_id:
        return msg.target_id
    if "/" in msg.track_id:
        return msg.track_id.split("/", 1)[1]
    return msg.track_id


class FpvTerminal(MissionAutonomy):
    PARAMS = (
        ParamDef("cruise_speed_mps", 28.0, ParamLayer.BEHAVIOR, "m/s", 5.0, 200.0,
                 "종말 돌입 기본 순항 속도"),
        ParamDef("loiter_radius_m", 200.0, ParamLayer.BEHAVIOR, "m", 20.0, 50000.0,
                 "표적 미확보·취소·대기 시 배회 선회 반경"),
        ParamDef("own_det_timeout_s", 3.0, ParamLayer.DECISION, "s", 0.1, 600.0,
                 "자체 카메라 탐지 우선 유지 시간 (초과 시 P2P TrackShare 폴백)"),
        ParamDef("p2p_track_timeout_s", 15.0, ParamLayer.DECISION, "s", 0.1, 600.0,
                 "P2P TrackShare 우선 유지 시간 (초과 시 조준점 폴백)"),
        ParamDef("lost_link_timeout_s", 5.0, ParamLayer.DECISION, "s", 0.1, 86400.0,
                 "마지막 GcsHeartbeat 수신 후 링크 상실 판단 모의 시간"),
        ParamDef("lost_link_recover_hold_s", 5.0, ParamLayer.DECISION, "s", 0.0, 86400.0,
                 "상실 뒤 복구 확정 대기 모의 시간 (DEC-101)"),
        ParamDef("lost_link_recover_gap_s", 2.0, ParamLayer.DECISION, "s", 0.01, 86400.0,
                 "복구 대기 중 Heartbeat 간격 상한 (DEC-105)"),
        ParamDef("lost_link_policy", "continue", ParamLayer.DECISION,
                 description="GCS 링크 상실 시 행동 (FPV 기본 continue: 자율 종말 돌입 계속)",
                 choices=tuple(LOST_LINK_POLICIES)),
    )

    def on_init(self, ctx: AgentContext) -> None:
        self.ctx = ctx
        self._load_params(ctx)
        self.ids = CommandIds()
        self.link = LinkMonitor(ctx)
        self.plans = PlanWatcher(ctx)
        self.camera_id = first_payload(ctx, "camera")

        self.current: c2_pb2.TaskCommand | None = None
        self._executing_sent = False
        self.target_id: str = ""
        self.aim_point: tuple[float, float, float] | None = None
        self.task_speed: float | None = None
        self.hold_center: tuple[float, float, float] | None = None
        self.hold_radius: float | None = None
        self.hold_dir: int = vi_pb2.TURN_DIRECTION_CW

        # 표적 위치 캐시: (lat, lon, alt, observed_time_us)
        self._own_det: tuple[float, float, float, int] | None = None
        self._p2p_track: tuple[float, float, float, int] | None = None

        # 링크 상실 hold 상태 (정책이 continue가 아닌 경우에만 True)
        self._link_held = False
        self._link_policy = c2_pb2.LOST_LINK_POLICY_CONTINUE

        # 비행·센서 중복 명령 방지 상태
        self._loiter_active = False
        self._loiter_key: tuple[float, float, float, float, int] | None = None
        self._sensor_key: tuple[bool, str, tuple[float, float, float] | None] | None = None
        self._last_mode: str = ""
        self._initial_plan_pending: mp_pb2.MissionPlan | None = self.plans.initial

    def _load_params(self, ctx: AgentContext) -> None:
        p = ctx.params
        self.cruise_speed_mps = float(p.get("cruise_speed_mps", 28.0))
        self.loiter_radius_m = float(p.get("loiter_radius_m", 200.0))
        self.own_det_timeout_s = float(p.get("own_det_timeout_s", 3.0))
        self.p2p_track_timeout_s = float(p.get("p2p_track_timeout_s", 15.0))

    def on_params(self, ctx: AgentContext, changed: dict) -> None:
        self._load_params(ctx)

    # ---- 상태 보고 ----

    def _send_status(self, task: c2_pb2.TaskCommand, state: int, progress: float = 0.0, reason: str = "") -> None:
        st = c2_pb2.TaskStatus(task_id=task.task_id, state=state, progress=progress, reason=reason)
        st.header.correlation_id = task.task_id
        self.ctx.ports.c2.send(st)
        if state == _S.COMMAND_STATE_REJECTED:
            msg = f"task {task.task_id} rejected: {reason}" if reason else f"task {task.task_id} rejected"
            send_notification(self.ctx, c2_pb2.NOTIFICATION_KIND_TASK_REJECTED,
                              c2_pb2.NOTIFICATION_SEVERITY_CAUTION, msg, task.task_id)
        elif state == _S.COMMAND_STATE_CANCELLED:
            msg = f"task {task.task_id} cancelled: {reason}" if reason else f"task {task.task_id} cancelled"
            send_notification(self.ctx, c2_pb2.NOTIFICATION_KIND_TASK_CANCELLED,
                              c2_pb2.NOTIFICATION_SEVERITY_ADVISORY, msg, task.task_id)

    # ---- 임무 적용 ----

    def _clear_task_state(self) -> None:
        self.current = None
        self._executing_sent = False
        self.target_id = ""
        self.aim_point = None
        self.task_speed = None
        self.hold_center = None
        self.hold_radius = None
        self.hold_dir = vi_pb2.TURN_DIRECTION_CW
        self._own_det = None
        self._p2p_track = None
        self._loiter_active = False
        self._loiter_key = None

    def _accept_task(self, task: c2_pb2.TaskCommand) -> bool:
        kind = task.WhichOneof("task")
        if kind not in _SUPPORTED_TASKS:
            self._send_status(task, _S.COMMAND_STATE_REJECTED, reason=f"unsupported task {kind}")
            return False
        reason = invalid_reason(task)
        if reason:
            self._send_status(task, _S.COMMAND_STATE_REJECTED, reason=reason)
            return False

        prev_target_id = self.target_id
        if self.current is not None and self.current.task_id != task.task_id:
            self._send_status(self.current, _S.COMMAND_STATE_CANCELLED, reason="preempted")

        self.current = task
        self._executing_sent = False
        self._loiter_active = False
        self._loiter_key = None
        self._link_held = False
        self.task_speed = None
        self.hold_center = None
        self.hold_radius = None
        self.hold_dir = vi_pb2.TURN_DIRECTION_CW

        if kind == "strike":
            st = task.strike
            self.target_id = st.target_id
            if st.HasField("aim_point"):
                ap = st.aim_point
                self.aim_point = (ap.lat_deg, ap.lon_deg, ap.alt_m)
            else:
                self.aim_point = None
            if self.target_id != prev_target_id:
                self._own_det = None
                self._p2p_track = None
        elif kind == "move_to":
            mt = task.move_to
            self.target_id = ""
            self._own_det = None
            self._p2p_track = None
            d = mt.destination
            self.aim_point = (d.lat_deg, d.lon_deg, d.alt_m)
            self.task_speed = mt.speed_mps if mt.HasField("speed_mps") else None
        elif kind == "hold":
            h = task.hold
            self.target_id = ""
            self.aim_point = None
            self._own_det = None
            self._p2p_track = None
            if h.HasField("center"):
                c = h.center
                self.hold_center = (c.lat_deg, c.lon_deg, c.alt_m)
            self.hold_radius = h.radius_m if h.HasField("radius_m") else None
            self.hold_dir = (h.direction if h.direction != vi_pb2.TURN_DIRECTION_UNSPECIFIED
                             else vi_pb2.TURN_DIRECTION_CW)

        self._send_status(task, _S.COMMAND_STATE_ACCEPTED)
        return True

    def _apply_plan(self, plan: mp_pb2.MissionPlan) -> None:
        for t in plan.tasks:
            if self._accept_task(t):
                return

    def _handle_c2(self, msgs: Sequence[Message]) -> bool:
        """C2 inbox의 TaskCommand를 처리한다. 새 작업이 수락되었으면 True."""
        accepted_new = False
        for msg in msgs:
            if not isinstance(msg, c2_pb2.TaskCommand):
                continue
            if msg.assignees and self.ctx.entity_id not in msg.assignees:
                continue
            if not msg.assignees:
                self._send_status(msg, _S.COMMAND_STATE_REJECTED, reason="empty assignees")
                continue
            if msg.cancel:
                if self.current is not None and (not msg.task_id or self.current.task_id == msg.task_id):
                    self._send_status(self.current, _S.COMMAND_STATE_CANCELLED)
                    self._clear_task_state()
                continue
            if self._accept_task(msg):
                accepted_new = True
        return accepted_new

    # ---- 링크 상실 처리 (DEC-078) ----

    def _resolve_lost_link_policy(self) -> int:
        if self.current is not None and self.current.lost_link_policy != c2_pb2.LOST_LINK_POLICY_UNSPECIFIED:
            return self.current.lost_link_policy
        return LOST_LINK_POLICIES.get(
            str(self.ctx.params.get("lost_link_policy", "continue")),
            c2_pb2.LOST_LINK_POLICY_CONTINUE,
        )

    def _update_link(self, msgs: Sequence[Message], accepted_new: bool) -> None:
        event = self.link.update(msgs)
        if event == "lost":
            send_notification(self.ctx, c2_pb2.NOTIFICATION_KIND_LINK_LOST,
                              c2_pb2.NOTIFICATION_SEVERITY_WARNING, "gcs link lost", "gcs")
            policy = self._resolve_lost_link_policy()
            policy_name = next((k for k, v in LOST_LINK_POLICIES.items() if v == policy), "continue")
            self.ctx.ports.md.record("lost_link_policy", policy_name)
            if policy == c2_pb2.LOST_LINK_POLICY_CONTINUE or accepted_new:
                self.ctx.ports.md.record("lost_link_action", "continue")
            else:
                self._link_held = True
                self._link_policy = policy
                self._loiter_active = False
                self._loiter_key = None
                self.ctx.ports.md.record("lost_link_action", "hold")
        elif event == "recovered":
            send_notification(self.ctx, c2_pb2.NOTIFICATION_KIND_LINK_RECOVERED,
                              c2_pb2.NOTIFICATION_SEVERITY_INFORMATIONAL, "gcs link recovered", "gcs")
            if self._link_held:
                if self._link_policy == c2_pb2.LOST_LINK_POLICY_RESUME_ON_RECOVERY:
                    self._link_held = False
                    self._loiter_active = False
                    self._loiter_key = None
                    self.ctx.ports.md.record("lost_link_action", "resume")
                else:
                    self.ctx.ports.md.record("lost_link_action", "keep_hold")

    # ---- 표적 위치 갱신 (① 자체 탐지 -> ② P2P TrackShare -> ③ aim_point) ----

    def _ingest_tracks(self, now_us: int) -> None:
        for det in self.ctx.ports.ms.detections():
            if self.target_id and det.target_id == self.target_id:
                p = det.position
                self._own_det = (p.lat_deg, p.lon_deg, p.alt_m, now_us)
        for msg in self.ctx.ports.p2p.inbox():
            if isinstance(msg, p2p_pb2.TrackShare):
                tid = _track_target_id(msg)
                if self.target_id and tid == self.target_id:
                    p = msg.position
                    self._p2p_track = (p.lat_deg, p.lon_deg, p.alt_m, now_us)

    def _resolve_target(self, now_us: int) -> tuple[float, float, float, str] | None:
        own_lim = round(self.own_det_timeout_s * 1e6)
        p2p_lim = round(self.p2p_track_timeout_s * 1e6)
        # ① 신선한 자체 카메라 탐지
        if self._own_det is not None and now_us - self._own_det[3] <= own_lim:
            lat, lon, alt, _ = self._own_det
            return lat, lon, alt, "detection"
        # ② 신선한 P2P TrackShare
        if self._p2p_track is not None and now_us - self._p2p_track[3] <= p2p_lim:
            lat, lon, alt, _ = self._p2p_track
            return lat, lon, alt, "track_share"
        # ③ C2 StrikeTask.aim_point / MoveTo 좌표
        if self.aim_point is not None:
            lat, lon, alt = self.aim_point
            return lat, lon, alt, "aim_point"
        # ④ 타임아웃이 지났더라도 마지막 확보 표적 좌표로 자율 돌입 지속 (재밍 구역 대비)
        if self._own_det is not None:
            lat, lon, alt, _ = self._own_det
            return lat, lon, alt, "detection_last"
        if self._p2p_track is not None:
            lat, lon, alt, _ = self._p2p_track
            return lat, lon, alt, "track_share_last"
        return None

    # ---- 카메라 지향 ----

    def _update_sensor(self) -> None:
        if not self.camera_id:
            return
        if self.current is not None and self.current.WhichOneof("task") == "strike" and not self._link_held:
            if self.target_id:
                key = (True, self.target_id, None)
            elif self.aim_point is not None:
                key = (True, "", self.aim_point)
            else:
                key = (False, "", None)
        else:
            key = (False, "", None)
        if key == self._sensor_key:
            return
        self._sensor_key = key
        cmd = ms_pb2.SensorCommand(payload_id=self.camera_id, enable=key[0])
        if key[0]:
            if key[1]:
                cmd.pointing.track_entity = key[1]
            elif key[2] is not None:
                cmd.pointing.geo_point.lat_deg, cmd.pointing.geo_point.lon_deg, cmd.pointing.geo_point.alt_m = key[2]
        self.ctx.ports.ms.command(cmd)

    # ---- 비행 명령 ----

    def _command_dive(self, nav: vi_pb2.NavigationReport, t_lat: float, t_lon: float, t_alt: float,
                      is_strike: bool, source: str) -> None:
        k = nav.kinematics
        lat, lon, cur_alt = k.position.lat_deg, k.position.lon_deg, k.position.alt_m
        n, e = ned_offset(lat, lon, t_lat, t_lon)
        n_f, e_f = float(n), float(e)
        if math.hypot(n_f, e_f) > 1.0:
            hdg_deg = math.degrees(math.atan2(e_f, n_f)) % 360.0
        else:
            hdg_deg = math.degrees(math.atan2(k.velocity_ned_mps.y, k.velocity_ned_mps.x)) % 360.0
        speed = self.task_speed if self.task_speed is not None else self.cruise_speed_mps
        if is_strike:
            # DefaultFlightAutonomy는 alt <= 0을 "현재 고도 유지"로 해석하므로 최소 1.0 m까지 강하
            alt = max(t_alt, 1.0)
        else:
            alt = t_alt if t_alt > 0.0 else cur_alt

        if self._loiter_active:
            self._loiter_active = False
            self._loiter_key = None
            self.ids.end()
        cmd = vi_pb2.FlightCommand(command_id=self.ids.current(f"{self.ctx.entity_id}-fpv-dive"))
        cmd.hsa.heading_deg = hdg_deg
        cmd.hsa.speed_mps = speed
        cmd.hsa.altitude_m = alt
        self.ctx.ports.vi.command(cmd)
        mode = f"dive:{source}"
        if mode != self._last_mode:
            self._last_mode = mode
            self.ctx.ports.md.record("fpv_mode", mode)

    def _command_loiter(self, nav: vi_pb2.NavigationReport, center: tuple[float, float, float] | None,
                        radius_m: float | None, direction: int) -> None:
        k = nav.kinematics
        if center is not None:
            clat, clon, calt = center
            if calt <= 0.0:
                calt = k.position.alt_m
        elif self._loiter_active and self._loiter_key is not None:
            clat, clon, calt = self._loiter_key[0], self._loiter_key[1], self._loiter_key[2]
        else:
            clat, clon, calt = k.position.lat_deg, k.position.lon_deg, k.position.alt_m

        speed = self.cruise_speed_mps
        r = radius_m if (radius_m is not None and radius_m > 0.0) else self.loiter_radius_m
        r = max(r, 1.3 * turn_radius(max(speed, 12.0)))
        d = direction if direction != vi_pb2.TURN_DIRECTION_UNSPECIFIED else vi_pb2.TURN_DIRECTION_CW
        lkey = (clat, clon, calt, r, d)
        if self._loiter_active and self._loiter_key == lkey:
            return
        self._loiter_active = True
        self._loiter_key = lkey
        cmd = vi_pb2.FlightCommand(command_id=self.ids.new(f"{self.ctx.entity_id}-fpv-loiter"))
        o = cmd.curve.orbit
        o.center.lat_deg, o.center.lon_deg, o.center.alt_m = clat, clon, calt
        o.radius_m = r
        o.direction = d
        o.speed_mps = speed
        self.ctx.ports.vi.command(cmd)
        if self._last_mode != "loiter":
            self._last_mode = "loiter"
            self.ctx.ports.md.record("fpv_mode", "loiter")

    # ---- 프레임 루프 ----

    def on_step(self, ctx: AgentContext) -> None:
        now_us = round(ctx.sim_time_s * 1e6)
        ctx.ports.vi.command_status()
        ctx.ports.ms.activities()

        # 1) 초기 또는 갱신된 MissionPlan 반영
        if self._initial_plan_pending is not None:
            plan, self._initial_plan_pending = self._initial_plan_pending, None
            self._apply_plan(plan)
        new_plan = self.plans.poll()
        if new_plan is not None:
            self._apply_plan(new_plan)

        # 2) C2 inbox 및 링크 감시
        c2_msgs = list(ctx.ports.c2.inbox())
        accepted_new = self._handle_c2(c2_msgs)
        self._update_link(c2_msgs, accepted_new)

        # 3) 자체 탐지 및 P2P TrackShare 수집
        self._ingest_tracks(now_us)

        # 4) 카메라 지향 갱신
        self._update_sensor()

        nav = ctx.ports.vi.nav()
        if nav is None:
            return

        # 5) 비행 유도 결정
        if self._link_held:
            self._command_loiter(nav, None, self.loiter_radius_m, vi_pb2.TURN_DIRECTION_CW)
            return

        if self.current is not None and not self._executing_sent:
            self._executing_sent = True
            self._send_status(self.current, _S.COMMAND_STATE_EXECUTING)

        kind = self.current.WhichOneof("task") if self.current is not None else ""
        if kind == "hold":
            self._command_loiter(nav, self.hold_center, self.hold_radius, self.hold_dir)
            return
        if kind in ("strike", "move_to"):
            target = self._resolve_target(now_us)
            if target is not None:
                t_lat, t_lon, t_alt, source = target
                self._command_dive(nav, t_lat, t_lon, t_alt, is_strike=(kind == "strike"), source=source)
                return

        # 표적 미확보 또는 취소/무임무 상태 -> 배회 탐색
        self._command_loiter(nav, self.aim_point, self.loiter_radius_m, vi_pb2.TURN_DIRECTION_CW)

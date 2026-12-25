"""MA "flocking" (IMP-AGT-015, IMP-AGT-018, PRP-BHV-002, PRP-BHV-003): Reynolds 분리·정렬·응집, 일괄 MA.

- 기체마다 자기 P2P inbox로 받은 PeerStatus로만 이웃 표를 만든다. 다른 기체의 표나 NavBatch의
  다른 행을 이웃 정보로 쓰지 않는다 (PRP-SIM-003). NavBatch는 자기 행만 쓴다.
- 계산은 이웃 표를 (N, M) 배열로 채워 NumPy로 한 번에 한다 (DEC-006).
- 목표 속도 = v_goal + w_align·(v̄ − v) + w_coh·r̄ + w_sep·Σ 분리, 수평만. 고도는 목표(없으면 첫 고도) 유지.
  v_goal: 목표점(MoveTo, SearchArea 중심, RTB)이 있으면 그쪽 방향 × cruise, 없으면 현재 침로 × cruise.
  목표점에 goal_radius_m 안으로 들어오면 작업을 COMPLETED로 보고하고 그 점을 계속 목표로 둔다.
  작업 상태는 다른 기본 MA와 같다: ACCEPTED → (그 작업으로 낸 비행 명령을 FA가 EXECUTING으로 보고한 다음 틱) EXECUTING →
  COMPLETED (O-28, IMP-AGT-057).
  Hold (DEC-033): 중심(없으면 작업 시작 위치) 둘레 반경(없으면 hold_radius_m) 원의 접선 벡터장
  v_goal = normalize(t − clip((d − R)/R, ±1)·u) × cruise, u = 중심→자기 단위벡터, t = 방향(CW 기본) 접선.
  duration_s가 있으면 원 위(|d − R| < max(0.25R, 50 m))에 처음 든 뒤 그 시간이 지나면 COMPLETED.
  레이스트랙(DEC-034)이면 같은 중심·반경·방향으로 vector_field 레이스트랙 침로를 쓴다(체류 판정은 경로 오차).
  Route는 지원하지 않는다(REJECTED).
  링크 상실 선회(DEC-078)는 그 자리를 중심으로 한 같은 Hold 벡터장이다.
- params: group(같은 group_id 이웃만), cruise_mps(22), neighbor_radius_m(600), separation_m(80),
  w_sep(1.5), w_align(0.5), w_coh(0.02), peer_hz(5), stale_s(2), goal_radius_m(300),
  hold_radius_m(300), wander_deg(0, ctx.rng로 침로 흔들기), approval_tasks·approval_timeout_s·track_share_hz (DEC-088, common)
"""

import math
from collections.abc import Sequence

import numpy as np

from swarm.v1 import c2_pb2, common_pb2, p2p_pb2, vi_pb2
from swarm_api import AgentContext, BatchMissionAutonomy, NavBatch, ParamDef, ParamLayer
from swarm_api.geo import ned_offset
from swarm_api.racetrack import path_error, vector_field_course

from .collision_avoidance import CA_MODES, CAParams, avoid_swarm
from .common import (APPROVAL_PARAMS, LOST_LINK_PARAMS, TRACK_SHARE_PARAMS, Goal, LostLinkGuard, TaskTracker, TrackSharer,
                     apply_group_assignment, every, peer_status)

S = common_pb2
_B, _D, _G = ParamLayer.BEHAVIOR, ParamLayer.DECISION, ParamLayer.GUIDANCE
PARAMS = (
    ParamDef("cruise_mps", 22.0, _B, "m/s", 1.0, 500.0, "순항 속력(목표 방향 가중)"),
    ParamDef("neighbor_radius_m", 600.0, _B, "m", 1.0, 1e6, "이웃 인식 반경"),
    ParamDef("separation_m", 80.0, _B, "m", 1.0, 1e5, "분리 거리"),
    ParamDef("w_sep", 1.5, _B, "", 0.0, 100.0, "분리 가중"),
    ParamDef("w_align", 0.5, _B, "", 0.0, 100.0, "정렬 가중"),
    ParamDef("w_coh", 0.02, _B, "", 0.0, 100.0, "응집 가중"),
    ParamDef("ca_mode", "none", _G, description="선택 충돌 회피 안전 필터 (IMP-AGT-087)", choices=CA_MODES),
    ParamDef("safe_radius_m", 34.0, _G, "m", 5.0, 5000.0, "충돌 회피 기준 안전 이격 반경"),
    ParamDef("peer_hz", 5.0, _B, "Hz", 0.1, 100.0, "PeerStatus 송신 주기"),
    ParamDef("peer_broadcast_hz", 5.0, _B, "Hz", 0.1, 100.0, "PeerStatus 브로드캐스트 주기 (DEC-121)"),
    ParamDef("stale_s", 2.0, _D, "s", 0.1, 600.0, "이웃 정보 유효 시간"),
    ParamDef("goal_radius_m", 300.0, _D, "m", 1.0, 1e5, "목표점 도달 판정 반경"),
    ParamDef("hold_radius_m", 300.0, _B, "m", 1.0, 1e5, "Hold 기본 선회 반경"),
    ParamDef("wander_deg", 0.0, _B, "deg", 0.0, 180.0, "침로 흔들기 표준편차"),
    ParamDef("group", "", _D, "", description="같은 group_id 이웃만 사용, 빈 값 = 전체", runtime=False),
    *LOST_LINK_PARAMS,
    *APPROVAL_PARAMS,
    *TRACK_SHARE_PARAMS,
)
_SHARED = (*LOST_LINK_PARAMS, *APPROVAL_PARAMS, *TRACK_SHARE_PARAMS)   # common 부품이 ctx.params에서 바로 읽는다
_DEFAULTS = {d.name: d.default for d in PARAMS if isinstance(d.default, float) and d not in _SHARED}
_SUPPORTED = ("move_to", "hold", "return_to_base", "search_area")


class _Agent:
    def __init__(self, ctx: AgentContext) -> None:
        self.p = {k: float(ctx.params.get(k, v)) for k, v in _DEFAULTS.items()}
        # DEC-121: peer_broadcast_hz와 기존 peer_hz 동기화 (어느 쪽이든 기본 5.0과 다르면 그 값을 우선)
        if self.p["peer_broadcast_hz"] == 5.0 and self.p["peer_hz"] != 5.0:
            self.p["peer_broadcast_hz"] = self.p["peer_hz"]
        self.group = str(ctx.params.get("group", ""))
        self.ca_mode = str(ctx.params.get("ca_mode", "none"))
        self.members: list[str] = []
        self.tracker = TaskTracker(ctx, _SUPPORTED)
        # DEC-121: protobuf 속성 반복 조회 대신 수치 튜플 (lat, lon, vn, ve, t_us)로 캐시
        self.table: dict[str, tuple[float, float, float, float, int]] = {}
        self._arr: np.ndarray = np.empty((0, 5), dtype=np.float64)
        self._dirty = True
        self.alt0: float | None = None
        self.goal: Goal | None = None
        self.hold_since: float | None = None  # hold 원 위에 처음 든 모의 시각
        self.link = LostLinkGuard(ctx, self.tracker)
        self.tracks = TrackSharer(ctx)
        self.suspended: tuple[Goal | None, float | None, float] = (None, None, 0.0)  # 상실로 중단한 (목표, hold_since, 시각)
        # EXECUTING 보고 (O-28): 지난 틱 비행 명령을 낼 때의 작업, EXECUTING을 보낸 작업
        self.cmd_task: object | None = None
        self.exec_task: object | None = None


class Flocking(BatchMissionAutonomy):
    PARAMS = PARAMS

    def on_init(self, ctxs: Sequence[AgentContext]) -> None:
        self.agents = {c.entity_id: _Agent(c) for c in ctxs}
        self._param_dirty = True
        self._param_order: tuple[str, ...] = ()
        self._param_mat: np.ndarray | None = None

    def on_params(self, ctx: AgentContext, changed: dict) -> None:
        a = self.agents[ctx.entity_id]
        for k in _DEFAULTS:
            if k in changed:
                a.p[k] = float(changed[k])
        if "peer_hz" in changed and "peer_broadcast_hz" not in changed:
            a.p["peer_broadcast_hz"] = a.p["peer_hz"]
        if "ca_mode" in changed:
            a.ca_mode = str(changed["ca_mode"])
        self._param_dirty = True

    def on_step_batch(self, ctxs: Sequence[AgentContext], nav: NavBatch) -> None:
        n = len(ctxs)
        agents = [self.agents[c.entity_id] for c in ctxs]
        now_us = np.fromiter((c.sim_time_s * 1e6 for c in ctxs), dtype=np.float64, count=n)

        # 1. 기체별 수신 처리 (자기 포트만)
        for c, a in zip(ctxs, agents):
            msgs = list(c.ports.c2.inbox())
            for m in msgs:
                if isinstance(m, c2_pb2.GroupAssignment):
                    new_g, new_m, _, _, ok = apply_group_assignment(c, m, a.group, a.members, "")
                    if ok:
                        if new_g != a.group:
                            a.table.clear()
                            a._dirty = True
                        a.group = new_g
                        a.members = new_m
                        a.link.release()
                else:
                    a.tracker.handle(m)
            a.tracks.step()
            for m in c.ports.p2p.inbox():
                if isinstance(m, p2p_pb2.PeerStatus) and (not a.group or m.group_id == a.group):
                    k = m.kinematics
                    pos = k.position
                    vel = k.velocity_ned_mps
                    a.table[m.header.source] = (pos.lat_deg, pos.lon_deg, vel.x, vel.y, m.header.sim_time_us)
                    a._dirty = True
            statuses = c.ports.vi.command_status()
            own = c.ports.vi.nav()
            a.tracker.update(own)
            action = a.link.update(msgs, own is not None)
            self._report_executing(c, a, statuses)
            if action == "hold":
                p = own.kinematics.position
                a.suspended = (a.goal, a.hold_since, c.sim_time_s)
                a.goal, a.hold_since = Goal("", "hold", p.lat_deg, p.lon_deg, p.alt_m, has_center=True), None
            elif action == "resume":
                a.goal, since, t = a.suspended
                a.hold_since = since + c.sim_time_s - t if since is not None else None  # 중단한 시간은 체류로 치지 않는다
            if a.tracker.changed and not a.link.held:
                a.tracker.changed = False
                a.goal = a.tracker.goal()
                a.hold_since = None
            stale_us = a.p["stale_s"] * 1e6
            t_now = c.sim_time_s * 1e6
            if a.table:
                expired = [k for k, tup in a.table.items() if t_now - tup[4] > stale_us]
                if expired:
                    for k in expired:
                        del a.table[k]
                    a._dirty = True

        # 2. 이웃 표 → (N, M) NumPy 배열 (DEC-121: 변경된 기체만 배열 갱신)
        m_max = max((len(a.table) for a in agents), default=0)
        cols = max(m_max, 1)
        data = np.zeros((n, cols, 5), dtype=np.float64)
        mask = np.zeros((n, cols), dtype=bool)
        for i, a in enumerate(agents):
            cnt_i = len(a.table)
            if cnt_i:
                if a._dirty or a._arr.shape[0] != cnt_i:
                    a._arr = np.asarray(list(a.table.values()), dtype=np.float64)
                    a._dirty = False
                data[i, :cnt_i, :] = a._arr
                mask[i, :cnt_i] = True
            elif a._dirty:
                a._arr = np.empty((0, 5), dtype=np.float64)
                a._dirty = False

        lat = data[:, :, 0]
        lon = data[:, :, 1]
        vn = data[:, :, 2]
        ve = data[:, :, 3]
        age = (now_us[:, None] - data[:, :, 4]) * 1e-6

        own_lat, own_lon = nav.lat_lon_alt[:, 0:1], nav.lat_lon_alt[:, 1:2]
        own_v = nav.velocity_ned[:, :2]
        rn, re = ned_offset(own_lat, own_lon, lat, lon)
        rn = rn + vn * age  # 받은 뒤 지난 시간만큼 외삽
        re = re + ve * age
        dist = np.hypot(rn, re)

        order = tuple(c.entity_id for c in ctxs)
        if self._param_dirty or self._param_order != order or self._param_mat is None:
            self._param_mat = np.array(
                [[a.p[k] for k in ("neighbor_radius_m", "separation_m", "w_sep", "w_align", "w_coh", "cruise_mps")]
                 for a in agents],
                dtype=np.float64,
            )
            self._param_order = order
            self._param_dirty = False
        p = self._param_mat
        r_nb, d_sep, w_sep, w_al, w_coh, cruise = (p[:, i:i + 1] for i in range(6))
        nb = mask & (dist < r_nb) & (dist > 1e-3)
        cnt = nb.sum(axis=1, keepdims=True)
        safe = np.maximum(cnt, 1)
        # 응집: 이웃 상대 위치 평균, 정렬: 이웃 속도 평균 − 자기 속도
        coh = np.stack([np.where(nb, rn, 0.0).sum(1), np.where(nb, re, 0.0).sum(1)], axis=1) / safe
        mean_v = np.stack([np.where(nb, vn, 0.0).sum(1), np.where(nb, ve, 0.0).sum(1)], axis=1) / safe
        align = np.where(cnt > 0, mean_v - own_v, 0.0)
        # 분리: 가까울수록 크게, 이웃 반대 방향
        close = nb & (dist < d_sep)
        push = np.where(close, (d_sep - dist) / d_sep / np.maximum(dist, 1e-3), 0.0)
        sep = -np.stack([(push * rn).sum(1), (push * re).sum(1)], axis=1) * cruise

        # 목표 방향
        goal_v = np.zeros((n, 2), dtype=np.float64)
        own_headings = np.arctan2(own_v[:, 1], own_v[:, 0])
        for i, (c, a) in enumerate(zip(ctxs, agents)):
            g = a.goal
            if g is not None and g.kind == "hold":
                goal_v[i] = self._hold_dir(c, a, g, nav.lat_lon_alt[i, 0], nav.lat_lon_alt[i, 1])
            elif g is not None:
                gn, ge = ned_offset(nav.lat_lon_alt[i, 0], nav.lat_lon_alt[i, 1], g.lat, g.lon)
                d = math.hypot(float(gn), float(ge))
                if d < a.p["goal_radius_m"] and a.tracker.current is not None:
                    a.tracker.finish(S.COMMAND_STATE_COMPLETED)
                    a.tracker.changed = False
                if d > 1.0:
                    goal_v[i] = (float(gn) / d, float(ge) / d)
            else:
                h = float(own_headings[i])
                goal_v[i] = (math.cos(h), math.sin(h))
        goal_v *= cruise

        want = goal_v + w_al * align + w_coh * coh + w_sep * sep
        if any(a.ca_mode != "none" for a in agents):
            rel_ne = np.stack((rn, re), axis=2)
            nbr_vel_ne = np.stack((vn, ve), axis=2)
            ca_mask = mask & (dist > 1e-3)
            ca_params = [
                CAParams(
                    safe_radius_m=float(a.p["safe_radius_m"]),
                    v_min_mps=max(10.0, float(a.p["cruise_mps"]) * 0.68),
                    v_max_mps=max(30.0, float(a.p["cruise_mps"]) * 1.36),
                    v_nom_mps=float(a.p["cruise_mps"]),
                )
                for a in agents
            ]
            ca_methods = [a.ca_mode for a in agents]
            want = avoid_swarm(own_v, want, rel_ne, nbr_vel_ne, ca_mask, params=ca_params, method=ca_methods)
        want_hdg = np.degrees(np.arctan2(want[:, 1], want[:, 0]))
        want_spd = np.hypot(want[:, 0], want[:, 1])

        # 3. 기체별 명령
        for i, (c, a) in enumerate(zip(ctxs, agents)):
            if not nav.valid[i]:
                continue
            if a.alt0 is None:
                a.alt0 = float(nav.lat_lon_alt[i, 2])
            heading = float(want_hdg[i])
            if a.p["wander_deg"] > 0:
                heading += float(c.rng.normal(0.0, a.p["wander_deg"]))
            cmd = vi_pb2.FlightCommand(command_id=f"{c.entity_id}-flock")
            cmd.hsa.heading_deg = heading
            cmd.hsa.speed_mps = float(want_spd[i])
            g = a.goal
            cmd.hsa.altitude_m = g.alt if g is not None and g.alt > 0 else a.alt0
            c.ports.vi.command(cmd)
            a.cmd_task = a.tracker.current if not a.link.held else None   # 상실 선회는 작업 수행이 아니다
            if every(c, a.p["peer_broadcast_hz"]):
                task = a.tracker.current
                ps = peer_status(c.ports.vi.nav(), a.group, task.task_id if task is not None else "")
                c.ports.p2p.send(ps)
            if every(c, 1.0):
                c.ports.md.record("neighbors", float(cnt[i, 0]))

    @staticmethod
    def _report_executing(c: AgentContext, a: _Agent, statuses) -> None:
        """다른 기본 MA(TaskPilot)와 같은 시점 (O-28): 작업을 맡은 뒤 그 작업으로 낸 비행 명령을 FA가 EXECUTING으로
        보고하면(명령 다음 틱) 작업마다 한 번 EXECUTING을 보낸다. 링크 상실 선회 중에 낸 명령은 세지 않는다"""
        task = a.tracker.current
        if task is None or a.cmd_task is not task or a.exec_task is task or a.link.held:
            return
        cid = f"{c.entity_id}-flock"
        if any(st.command_id == cid and st.state == S.COMMAND_STATE_EXECUTING for st in statuses):
            a.exec_task = task
            a.tracker.status(task, S.COMMAND_STATE_EXECUTING)

    @staticmethod
    def _hold_dir(c: AgentContext, a: _Agent, g: Goal, lat: float, lon: float) -> tuple[float, float]:
        if not g.has_center:
            g.lat, g.lon, g.has_center = float(lat), float(lon), True
        r = g.radius or a.p["hold_radius_m"]
        n, e = ned_offset(g.lat, g.lon, lat, lon)
        n, e = float(n), float(e)
        d = math.hypot(n, e)
        if g.racetrack is not None:
            leg, alpha = g.racetrack[0], math.radians(g.racetrack[1])
            lam = -1.0 if g.direction == vi_pb2.TURN_DIRECTION_CCW else 1.0
            if path_error(n, e, r, leg, alpha) < max(0.25 * r, 50.0) and a.hold_since is None:
                a.hold_since = c.sim_time_s
            Flocking._maybe_finish(c, a, g)
            h = vector_field_course(n, e, r, leg, alpha, lam)
            return math.cos(h), math.sin(h)
        if d < 1.0:
            return 1.0, 0.0  # 중심 위: 북쪽으로 벗어난다
        un, ue = n / d, e / d
        tn, te = (-ue, un) if g.direction != vi_pb2.TURN_DIRECTION_CCW else (ue, -un)
        err = max(-1.0, min(1.0, (d - r) / r))
        vn, ve = tn - err * un, te - err * ue
        norm = math.hypot(vn, ve)
        if abs(d - r) < max(0.25 * r, 50.0) and a.hold_since is None:
            a.hold_since = c.sim_time_s
        Flocking._maybe_finish(c, a, g)
        return vn / norm, ve / norm

    @staticmethod
    def _maybe_finish(c: AgentContext, a: _Agent, g: Goal) -> None:
        if (g.duration is not None and a.hold_since is not None and a.tracker.current is not None
                and c.sim_time_s - a.hold_since >= g.duration):
            a.tracker.finish(S.COMMAND_STATE_COMPLETED)
            a.tracker.changed = False


__all__ = ["Flocking"]

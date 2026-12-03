"""격자 A* + Dubins 평활화 기반 위협·금지구역 회피 경로 계획기 (IMP-AGT-063, DEC-120, PRP-BHV-003).

지역 NED 좌표계에서 원형 위협 반경과 다각형 no_strike 구역을 회피하는 결정론적 경로를 산출한다.
MA L1 포트 입력(common_pb2.Area, EngagementCriteria.no_strike)만 사용한다(DEC-013).
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Sequence
from dataclasses import dataclass

from swarm_api.geo import ned_offset, offset_geo, wrap_pi


@dataclass(frozen=True)
class CircleObstacle:
    """지역 NED 평면상의 원형 회피 구역 (중심 n, e, 반경 r)."""

    n: float
    e: float
    radius_m: float


@dataclass(frozen=True)
class PolygonObstacle:
    """지역 NED 평면상의 다각형 회피 구역 (꼭짓점 (n, e) 목록, 여유 반경 margin_m)."""

    vertices: tuple[tuple[float, float], ...]
    margin_m: float = 0.0


Obstacle = CircleObstacle | PolygonObstacle


def _point_seg_dist(pn: float, pe: float, an: float, ae: float, bn: float, be: float) -> float:
    dn, de = bn - an, be - ae
    l2 = dn * dn + de * de
    if l2 <= 1e-12:
        return math.hypot(pn - an, pe - ae)
    t = max(0.0, min(1.0, ((pn - an) * dn + (pe - ae) * de) / l2))
    return math.hypot(pn - (an + t * dn), pe - (ae + t * de))


def _point_in_poly(pn: float, pe: float, verts: Sequence[tuple[float, float]]) -> bool:
    if len(verts) < 3:
        return False
    inside = False
    for i in range(len(verts)):
        n1, e1 = verts[i]
        n2, e2 = verts[i - 1]
        if (n1 > pn) != (n2 > pn) and pe < e1 + (pn - n1) * (e2 - e1) / (n2 - n1):
            inside = not inside
    return inside


def point_blocked(n: float, e: float, obstacles: Sequence[Obstacle]) -> bool:
    """(n, e)가 장애물 목록 중 하나라도 침범하면 True."""
    for ob in obstacles:
        if isinstance(ob, CircleObstacle):
            if math.hypot(n - ob.n, e - ob.e) <= ob.radius_m:
                return True
        else:
            if _point_in_poly(n, e, ob.vertices):
                return True
            if ob.margin_m > 0.0:
                vs = ob.vertices
                for i in range(len(vs)):
                    if _point_seg_dist(n, e, vs[i - 1][0], vs[i - 1][1], vs[i][0], vs[i][1]) <= ob.margin_m:
                        return True
    return False


def segment_clear(a: tuple[float, float], b: tuple[float, float],
                  obstacles: Sequence[Obstacle], step_m: float = 50.0) -> bool:
    """선분 a→b가 모든 장애물을 회피하는지 샘플링 검사한다."""
    dist = math.hypot(b[0] - a[0], b[1] - a[1])
    steps = max(2, int(math.ceil(dist / max(step_m, 10.0))))
    for k in range(steps + 1):
        t = k / steps
        if point_blocked(a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), obstacles):
            return False
    return True


def obstacles_from_areas(ref_lat: float, ref_lon: float, areas: Sequence, margin_m: float = 150.0) -> list[Obstacle]:
    """common_pb2.Area 목록(no_strike·위협 구역)을 기준점 NED 장애물로 변환한다."""
    out: list[Obstacle] = []
    for area in areas:
        kind = area.WhichOneof("shape")
        if kind == "circle":
            c = area.circle
            n, e = ned_offset(ref_lat, ref_lon, c.center.lat_deg, c.center.lon_deg)
            out.append(CircleObstacle(float(n), float(e), float(c.radius_m) + margin_m))
        elif kind == "polygon" and len(area.polygon.vertices) >= 3:
            vs = tuple((float(n), float(e)) for v in area.polygon.vertices
                       for n, e in (ned_offset(ref_lat, ref_lon, v.lat_deg, v.lon_deg),))
            out.append(PolygonObstacle(vs, margin_m=margin_m))
    return out


# ---- 2D 격자 A* ----

_DIRS = (
    (1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
    (1, 1, math.sqrt(2.0)), (1, -1, math.sqrt(2.0)), (-1, 1, math.sqrt(2.0)), (-1, -1, math.sqrt(2.0)),
)


def astar_ned(start: tuple[float, float], goal: tuple[float, float],
              obstacles: Sequence[Obstacle], grid_step_m: float = 200.0,
              pad_m: float = 1500.0, max_nodes: int = 25000) -> list[tuple[float, float]]:
    """지역 NED 8방향 격자 A*. 경로가 없으면 빈 리스트를 반환한다."""
    if not obstacles or segment_clear(start, goal, obstacles, step_m=grid_step_m * 0.25):
        return [start, goal]

    ns = [start[0], goal[0]]
    es = [start[1], goal[1]]
    for ob in obstacles:
        if isinstance(ob, CircleObstacle):
            ns.extend((ob.n - ob.radius_m, ob.n + ob.radius_m))
            es.extend((ob.e - ob.radius_m, ob.e + ob.radius_m))
        else:
            for vn, ve in ob.vertices:
                ns.append(vn)
                es.append(ve)
    n_min, n_max = min(ns) - pad_m, max(ns) + pad_m
    e_min, e_max = min(es) - pad_m, max(es) + pad_m
    step = max(float(grid_step_m), 25.0)
    # 격자 크기 과폭주 방지
    span = max(n_max - n_min, e_max - e_min)
    if span / step > 140:
        step = span / 140.0

    def to_cell(p: tuple[float, float]) -> tuple[int, int]:
        return round((p[0] - n_min) / step), round((p[1] - e_min) / step)

    def to_ned(c: tuple[int, int]) -> tuple[float, float]:
        return n_min + c[0] * step, e_min + c[1] * step

    i_max = int(math.ceil((n_max - n_min) / step))
    j_max = int(math.ceil((e_max - e_min) / step))
    s_cell = to_cell(start)
    g_cell = to_cell(goal)
    if s_cell == g_cell:
        return [start, goal]

    blocked_cache: dict[tuple[int, int], bool] = {}

    def is_blocked(c: tuple[int, int]) -> bool:
        if c == s_cell or c == g_cell:
            return False
        res = blocked_cache.get(c)
        if res is None:
            p = to_ned(c)
            res = point_blocked(p[0], p[1], obstacles)
            blocked_cache[c] = res
        return res

    # 결정론적 타이브레이킹: (f, g, cell_i, cell_j)
    open_heap: list[tuple[float, float, int, int]] = [(math.hypot(g_cell[0] - s_cell[0], g_cell[1] - s_cell[1]), 0.0, s_cell[0], s_cell[1])]
    g_score: dict[tuple[int, int], float] = {s_cell: 0.0}
    came_from: dict[tuple[int, int], tuple[int, int]] = {}
    expanded = 0

    while open_heap and expanded < max_nodes:
        _, cur_g, ci, cj = heapq.heappop(open_heap)
        cur = (ci, cj)
        if cur_g > g_score.get(cur, math.inf) + 1e-9:
            continue
        if cur == g_cell:
            cells = [cur]
            while cur in came_from:
                cur = came_from[cur]
                cells.append(cur)
            cells.reverse()
            raw = [start] + [to_ned(c) for c in cells[1:-1]] + [goal]
            return _prune_los(raw, obstacles, step * 0.25)
        expanded += 1
        for di, dj, cost in _DIRS:
            ni, nj = ci + di, cj + dj
            if ni < 0 or nj < 0 or ni > i_max or nj > j_max:
                continue
            nxt = (ni, nj)
            if is_blocked(nxt):
                continue
            ng = cur_g + cost
            if ng + 1e-9 < g_score.get(nxt, math.inf):
                g_score[nxt] = ng
                came_from[nxt] = cur
                h = math.hypot(g_cell[0] - ni, g_cell[1] - nj)
                heapq.heappush(open_heap, (ng + h, ng, ni, nj))
    return []


def _prune_los(pts: list[tuple[float, float]], obstacles: Sequence[Obstacle], step_m: float) -> list[tuple[float, float]]:
    """가시선(LOS) 단축으로 불필요한 격자 지그재그를 제거한다."""
    if len(pts) <= 2:
        return pts
    out = [pts[0]]
    i = 0
    while i < len(pts) - 1:
        j = len(pts) - 1
        while j > i + 1 and not segment_clear(pts[i], pts[j], obstacles, step_m=step_m):
            j -= 1
        out.append(pts[j])
        i = j
    return out


# ---- Dubins 평활화 (LSL / RSR / LSR / RSL) ----

def _mod2pi(a: float) -> float:
    return a % (2.0 * math.pi)


def dubins_segment(p0: tuple[float, float, float], p1: tuple[float, float, float],
                   radius_m: float, sample_step_m: float = 80.0) -> list[tuple[float, float]]:
    """두 (n, e, heading_rad) 포즈 사이의 최단 Dubins(LSL/RSR/LSR/RSL) 경로를 샘플링한다."""
    dn, de = p1[0] - p0[0], p1[1] - p0[1]
    D = math.hypot(dn, de)
    if D < 1e-3 or radius_m <= 0.0:
        return [(p0[0], p0[1]), (p1[0], p1[1])]
    theta = math.atan2(de, dn)
    d = D / radius_m
    alpha = _mod2pi(p0[2] - theta)
    beta = _mod2pi(p1[2] - theta)
    sa, ca = math.sin(alpha), math.cos(alpha)
    sb, cb = math.sin(beta), math.cos(beta)

    cands: list[tuple[float, str, float, float, float]] = []

    # LSL (CCW=+1, S, CCW=+1) — NED에서 좌선회(반시계)는 heading 감소, 우선회(시계)는 heading 증가
    # 표준 평면 각도 부호에 맞추기 위해 부호 반전된 (alpha, beta)로 계산한다
    a_std = _mod2pi(-alpha)
    b_std = _mod2pi(-beta)
    sa, ca = math.sin(a_std), math.cos(a_std)
    sb, cb = math.sin(b_std), math.cos(b_std)

    tmp = 2.0 + d * d - 2.0 * math.cos(a_std - b_std) + 2.0 * d * (sa - sb)
    if tmp >= 0.0:
        p = math.sqrt(tmp)
        ang = math.atan2(cb - ca, d + sa - sb)
        t = _mod2pi(-a_std + ang)
        q = _mod2pi(b_std - ang)
        cands.append((t + p + q, "LSL", t, p, q))

    tmp = 2.0 + d * d - 2.0 * math.cos(a_std - b_std) + 2.0 * d * (sb - sa)
    if tmp >= 0.0:
        p = math.sqrt(tmp)
        ang = math.atan2(ca - cb, d - sa + sb)
        t = _mod2pi(a_std - ang)
        q = _mod2pi(-b_std + ang)
        cands.append((t + p + q, "RSR", t, p, q))

    tmp = -2.0 + d * d + 2.0 * math.cos(a_std - b_std) + 2.0 * d * (sa + sb)
    if tmp >= 0.0:
        p = math.sqrt(tmp)
        ang = math.atan2(-ca - cb, d + sa + sb) - math.atan2(-2.0, p)
        t = _mod2pi(-a_std + ang)
        q = _mod2pi(-b_std + ang)
        cands.append((t + p + q, "LSR", t, p, q))

    tmp = -2.0 + d * d + 2.0 * math.cos(a_std - b_std) - 2.0 * d * (sa + sb)
    if tmp >= 0.0:
        p = math.sqrt(tmp)
        ang = math.atan2(ca + cb, d - sa - sb) - math.atan2(2.0, p)
        t = _mod2pi(a_std - ang)
        q = _mod2pi(b_std - ang)
        cands.append((t + p + q, "RSL", t, p, q))

    if not cands:
        return [(p0[0], p0[1]), (p1[0], p1[1])]

    total, word, seg0, seg1, seg2 = min(cands, key=lambda x: x[0])
    total_m = total * radius_m
    n_samples = max(2, int(math.ceil(total_m / max(sample_step_m, 20.0))))

    def step_seg(n: float, e: float, h: float, mode: str, length: float) -> tuple[float, float, float]:
        if mode == "S":
            return n + length * radius_m * math.cos(h), e + length * radius_m * math.sin(h), h
        # NED: R(우회전) = heading 증가(+1), L(좌회전) = heading 감소(-1)
        sgn = 1.0 if mode == "R" else -1.0
        cn = n - sgn * radius_m * math.sin(h)
        ce = e + sgn * radius_m * math.cos(h)
        nh = h + sgn * length
        return cn + sgn * radius_m * math.sin(nh), ce - sgn * radius_m * math.cos(nh), nh

    segs = ((word[0], seg0), (word[1], seg1), (word[2], seg2))
    pts: list[tuple[float, float]] = []
    for i in range(n_samples + 1):
        rem = total * (i / n_samples)
        n, e, h = p0
        for mode, slen in segs:
            if rem <= slen:
                n, e, h = step_seg(n, e, h, mode, rem)
                break
            n, e, h = step_seg(n, e, h, mode, slen)
            rem -= slen
        pts.append((n, e))
    return pts


def smooth_dubins_ned(pts: Sequence[tuple[float, float]], obstacles: Sequence[Obstacle],
                      min_turn_radius_m: float = 120.0,
                      sample_step_m: float = 120.0) -> list[tuple[float, float]]:
    """A* 결과 꼭짓점 열에 Dubins 곡선 평활화를 적용한다(충돌 시 직선 구간 유지)."""
    if len(pts) <= 2 or min_turn_radius_m <= 0.0:
        return list(pts)
    headings: list[float] = []
    for i in range(len(pts)):
        if i == 0:
            dn, de = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        elif i == len(pts) - 1:
            dn, de = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        else:
            dn1, de1 = pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]
            dn2, de2 = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
            l1, l2 = max(math.hypot(dn1, de1), 1e-6), max(math.hypot(dn2, de2), 1e-6)
            dn, de = dn1 / l1 + dn2 / l2, de1 / l1 + de2 / l2
            if math.hypot(dn, de) < 1e-6:
                dn, de = dn2, de2
        headings.append(math.atan2(de, dn))

    out: list[tuple[float, float]] = [pts[0]]
    for i in range(len(pts) - 1):
        p0 = (pts[i][0], pts[i][1], headings[i])
        p1 = (pts[i + 1][0], pts[i + 1][1], headings[i + 1])
        # 충분히 긴 구간이고 방향 변화가 있을 때만 Dubins 평활화
        if abs(float(wrap_pi(p1[2] - p0[2]))) > 0.08:
            seg = dubins_segment(p0, p1, min_turn_radius_m, sample_step_m=sample_step_m)
            if all(not point_blocked(n, e, obstacles) for n, e in seg[1:-1]):
                out.extend(seg[1:])
                continue
        out.append(pts[i + 1])
    return out


def plan_avoidance_path(start_lat: float, start_lon: float, goal_lat: float, goal_lon: float,
                        avoid_areas: Sequence = (), extra_obstacles: Sequence[Obstacle] = (),
                        margin_m: float = 150.0, grid_step_m: float = 200.0,
                        min_turn_radius_m: float = 120.0) -> list[tuple[float, float]]:
    """위경도 시작→목표에서 avoid_areas(Area proto) 및 추가 원/다각형 장애물을 회피하는 위경도 웨이포인트 목록을 반환한다."""
    obs = obstacles_from_areas(start_lat, start_lon, avoid_areas, margin_m=margin_m) + list(extra_obstacles)
    gn, ge = ned_offset(start_lat, start_lon, goal_lat, goal_lon)
    raw = astar_ned((0.0, 0.0), (float(gn), float(ge)), obs, grid_step_m=grid_step_m)
    if not raw:
        return []
    smoothed = smooth_dubins_ned(raw, obs, min_turn_radius_m=min_turn_radius_m)
    return [offset_geo(start_lat, start_lon, n, e) for n, e in smoothed]

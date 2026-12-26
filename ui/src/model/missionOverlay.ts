// IMP-UI-038: 임무 지도 표시 도형 (REQ-UI-003, REQ-UI-004, DEC-033)
// 편집 중 항로, 임무 메뉴 지점, 보낸 임무(항로·선회·정찰·타격)를 점·선·원으로 바꾼다. Cesium에 의존하지 않는다.
// IMP-UI-089: 정찰·재밍 다각형(그리는 중인 꼭짓점 번호와 윤곽)
import type { GeoPoint, MissionSpec } from "./commands";
import { racetrackFromAnchors, racetrackGeometry } from "./racetrack";
import type { RacetrackDraft, RacetrackSpec } from "./racetrack";
import type { RouteDraft } from "./routeDraft";
import type { TurnDirection } from "../gen/swarm/v1/vi_pb";

export type OverlayStyle = "draft" | "pending" | "sent";

export interface OverlayPoint {
  pos: GeoPoint;
  label: string;
  style: OverlayStyle;
  /** 편집 중 항로점이면 그 번호(0부터). 끌어서 옮길 수 있다 */
  handle?: number;
}

export interface OverlayLine {
  positions: GeoPoint[];
  style: OverlayStyle;
}

export interface OverlayCircle {
  center: GeoPoint;
  radiusM: number;
  style: OverlayStyle;
}

export interface Overlay {
  points: OverlayPoint[];
  lines: OverlayLine[];
  circles: OverlayCircle[];
}

export const DEFAULT_LOITER_RADIUS_M = 600;

export function emptyOverlay(): Overlay {
  return { points: [], lines: [], circles: [] };
}

function merge(into: Overlay, o: Overlay): Overlay {
  into.points.push(...o.points);
  into.lines.push(...o.lines);
  into.circles.push(...o.circles);
  return into;
}

/** 선회 도형: 레이스트랙이면 폐곡선 선, 아니면 원 (DEC-034) */
function loiterShape(o: Overlay, center: GeoPoint, radiusM: number, race: RacetrackSpec | undefined, dir: TurnDirection, style: OverlayStyle): void {
  if (race && race.legLengthM > 0) {
    const g = racetrackGeometry(center, radiusM, race, dir);
    o.lines.push({ positions: g.outline.map((p) => ({ ...p, altM: center.altM })), style });
  } else {
    o.circles.push({ center, radiusM, style });
  }
}

/** 편집 중 항로: 번호 붙은 손잡이, 항로선(loop면 닫음), 행위 원 */
export function draftOverlay(d: RouteDraft): Overlay {
  const o = emptyOverlay();
  const ps = d.waypoints.map((w) => w.position);
  d.waypoints.forEach((w, i) => {
    o.points.push({ pos: w.position, label: String(i + 1), style: "draft", handle: i });
    if (w.action.kind === "loiter") loiterShape(o, w.position, w.action.radiusM ?? DEFAULT_LOITER_RADIUS_M, w.action.racetrack, w.action.direction, "draft");
    if (w.action.kind === "recon") o.circles.push({ center: w.position, radiusM: w.action.radiusM, style: "draft" });
  });
  if (ps.length >= 2) o.lines.push({ positions: d.loop ? [...ps, ps[0]] : ps, style: "draft" });
  return o;
}

/**
 * 임무 하나의 도형. label은 기체별 진행 상태 등 붙일 글.
 * from이 있으면 그 위치(대상 기체 평균)에서 첫 지점까지 선을 긋는다.
 */
export function missionOverlay(m: MissionSpec, style: OverlayStyle, label = "", from?: GeoPoint): Overlay {
  const o = emptyOverlay();
  const lead = (p: GeoPoint) => {
    if (from) o.lines.push({ positions: [from, p], style });
  };
  switch (m.kind) {
    case "moveTo":
      lead(m.destination);
      o.points.push({ pos: m.destination, label: label || "이동", style });
      break;
    case "hold":
      if (m.center) {
        lead(m.center);
        loiterShape(o, m.center, m.radiusM ?? DEFAULT_LOITER_RADIUS_M, m.racetrack, m.direction, style);
        o.points.push({ pos: m.center, label: label || "선회", style });
      }
      break;
    case "search":
    case "jam": {
      const name = m.kind === "jam" ? "재밍" : "정찰";
      const poly = m.polygon ?? [];
      if (poly.length > 0) {
        // 그리는 중인 다각형: 꼭짓점 번호, 3점부터 닫은 윤곽
        const c = centroid(poly);
        lead(c);
        poly.forEach((v, i) => o.points.push({ pos: v, label: i === 0 ? `${label || name} 1` : String(i + 1), style }));
        o.lines.push({ positions: poly.length >= 3 ? [...poly, poly[0]] : poly, style });
      } else {
        lead(m.center);
        o.circles.push({ center: m.center, radiusM: m.radiusM, style });
        o.points.push({ pos: m.center, label: label || name, style });
      }
      break;
    }
    case "track":
      break; // 표적은 지도에 이미 있다
    case "strike":
      if (m.aimPoint) {
        lead(m.aimPoint);
        o.points.push({ pos: m.aimPoint, label: label || `타격 ${m.weapon}`, style });
      }
      break;
    case "route": {
      const ps = m.waypoints.map((w) => w.position);
      if (ps.length) lead(ps[0]);
      if (ps.length >= 2) o.lines.push({ positions: m.loop ? [...ps, ps[0]] : ps, style });
      m.waypoints.forEach((w, i) => {
        o.points.push({ pos: w.position, label: i === 0 && label ? `1 ${label}` : String(i + 1), style });
        if (w.action.kind === "loiter") loiterShape(o, w.position, w.action.radiusM ?? DEFAULT_LOITER_RADIUS_M, w.action.racetrack, w.action.direction, style);
        if (w.action.kind === "recon") o.circles.push({ center: w.position, radiusM: w.action.radiusM, style });
      });
      break;
    }
    case "returnToBase":
      break;
  }
  return o;
}

export function centroid(ps: readonly GeoPoint[]): GeoPoint {
  const n = ps.length;
  return { latDeg: ps.reduce((a, p) => a + p.latDeg, 0) / n, lonDeg: ps.reduce((a, p) => a + p.lonDeg, 0) / n, altM: ps.reduce((a, p) => a + p.altM, 0) / n };
}

export function combine(...os: Overlay[]): Overlay {
  return os.reduce(merge, emptyOverlay());
}

/** IMP-UI-104: 레이스트랙 앵커 A/B 드래그 미리보기 Overlay (handle: 0=A, 1=B) */
export function racetrackDraftOverlay(draft: RacetrackDraft, altM = 1000): Overlay {
  const o = emptyOverlay();
  const rt = racetrackFromAnchors(draft);
  const g = racetrackGeometry(rt.center, rt.radiusM, { legLengthM: rt.legLengthM, axisHeadingDeg: rt.axisHeadingDeg }, rt.direction);
  o.lines.push({ positions: g.outline.map((p) => ({ ...p, altM })), style: "draft" });
  o.points.push({ pos: { ...draft.anchorA, altM }, label: "A", style: "draft", handle: 0 });
  o.points.push({ pos: { ...draft.anchorB, altM }, label: "B", style: "draft", handle: 1 });
  return o;
}

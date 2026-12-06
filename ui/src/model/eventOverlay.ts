// IMP-UI-064: truth 이벤트·센서 시야 → 전시 도형 명세 (DEC-003, DEC-046). Cesium과 무관한 순수 함수라 시험한다.
// IMP-UI-098: 비행 중 발사체 TTI 라벨(DEC-124) 및 WeaponEngagementZone 부채꼴 도형(wezDraws, DEC-119) 추가
// - 재밍 구역: 진영색 반투명 기둥(min_alt~max_alt, 상한 없음은 ZONE_OPEN_TOP_M까지 그리고 라벨에 적음). 꺼짐은 회색·옅게
// - 생성 엔티티: 비행 중 궤적(미사일 주황, FPV 자홍), 생성 마커(흰 점), 비행 중 TTI 마커, 종료 후 궤적·위치 회색, 종료 마커 라벨(ID·원인)
// - impact: 살상반경 원(빨강), kill(추적 대상 아님): 회색 점·라벨
// - 센서: FOV 사각뿔 모서리 4개 + 먼 쪽 외곽선(지면에 닿으면 풋프린트로 굵게)
// - WEZ: range_max_guidance 외곽선 + range_minimum 내곽선 + 좌우 FOV 반경선
import { EntityKind, Side } from "../gen/swarm/v1/entity_pb";
import type { WezSampleView, WezView } from "./gcsPicture";
import type { FovGeometry, SensorView } from "./sensorFov";
import { fovGeometry, offsetNed } from "./sensorFov";
import { sideColor } from "./symbology";
import type { GeoPos, SimEntityTrack, TruthEventStore, ZoneShape } from "./truthEvents";
import { endCauseLabel } from "./truthEvents";

/** 상한 없는 구역(max_alt_m=0)을 그릴 높이 */
export const ZONE_OPEN_TOP_M = 8000;
export const ENDED_COLOR = "#9ca3af";
export const FOV_COLOR = "#22d3ee";
export const IMPACT_COLOR = "#ef4444";
export const WEZ_COLOR = "#f59e0b";

export interface ZoneDraw {
  key: string;
  shape: ZoneShape;
  bottomM: number;
  topM: number;
  color: string;
  fillAlpha: number;
  outlineAlpha: number;
  label: string;
}

export interface LineDraw {
  positions: GeoPos[];
  color: string;
  alpha: number;
  width: number;
}

export interface PointDraw {
  pos: GeoPos;
  color: string;
  size: number;
  outline: string;
  label?: string;
}

export interface RingDraw {
  key: string;
  center: GeoPos;
  radiusM: number;
  color: string;
  label: string;
}

export interface EventOverlay {
  zones: ZoneDraw[];
  lines: LineDraw[];
  points: PointDraw[];
  rings: RingDraw[];
}

export function zoneDraws(store: TruthEventStore): ZoneDraw[] {
  return store.jamZones().map((z) => {
    const open = !(z.maxAltM > z.minAltM);
    const color = z.active ? (z.side === Side.UNSPECIFIED ? "#f97316" : sideColor(z.side)) : ENDED_COLOR;
    const band = open ? `${Math.round(z.minAltM)} m~상한 없음` : `${Math.round(z.minAltM)}~${Math.round(z.maxAltM)} m`;
    return {
      key: `zone/${z.owner}`,
      shape: z.shape,
      bottomM: z.minAltM,
      topM: open ? Math.max(z.minAltM, 0) + ZONE_OPEN_TOP_M : z.maxAltM,
      color,
      fillAlpha: z.active ? 0.18 : 0.05,
      outlineAlpha: z.active ? 0.9 : 0.4,
      label: `재밍 ${z.owner}${z.active ? "" : " (꺼짐)"} · ${band}`,
    };
  });
}

export function trackColor(t: SimEntityTrack): string {
  if (t.end) return ENDED_COLOR;
  if (t.kind === EntityKind.FPV) return "#e879f9";
  return "#fb923c";
}

/** 생성 엔티티의 궤적·생성/종료 마커 및 비행 중 TTI 라벨 (IMP-UI-098, DEC-124) */
export function trackDraws(
  tracks: readonly SimEntityTrack[],
  ttiOf?: (weaponEntity: string) => number | undefined,
): { lines: LineDraw[]; points: PointDraw[] } {
  const lines: LineDraw[] = [];
  const points: PointDraw[] = [];
  for (const t of tracks) {
    const color = trackColor(t);
    const path = t.end ? [...t.trail, t.end.pos] : t.last ? [...t.trail, t.last] : t.trail;
    if (path.length >= 2) lines.push({ positions: path, color, alpha: t.end ? 0.6 : 0.95, width: t.end ? 1.5 : 2.5 });
    if (t.start) {
      const how = t.start.shooter ? `발사 ${t.start.shooter}${t.start.target ? `→${t.start.target}` : ""}` : "생성";
      points.push({ pos: t.start.pos, color: "#ffffff", size: 7, outline: color, label: t.end ? undefined : `${t.id} ${how}` });
    }
    if (!t.end) {
      const tti = ttiOf?.(t.id);
      if (tti !== undefined && Number.isFinite(tti) && tti >= 0) {
        const pos = t.last ?? t.start?.pos;
        if (pos) {
          points.push({ pos, color, size: 6, outline: "#000000", label: `${t.id} TTI ${tti.toFixed(1)}s` });
        }
      }
    }
    if (t.end) {
      points.push({ pos: t.end.pos, color: ENDED_COLOR, size: 11, outline: "#000000", label: `${t.id} · ${endCauseLabel(t.end.cause)}` });
    }
  }
  return { lines, points };
}

function normalizeWezArc(samples: readonly WezSampleView[], fovHalfAngleRad: number): WezSampleView[] {
  const valid = samples.filter((s) => Number.isFinite(s.azimuthRad) && Number.isFinite(s.rangeM) && s.rangeM > 0);
  if (valid.length === 0) return [];
  if (valid.length === 1 && Number.isFinite(fovHalfAngleRad) && fovHalfAngleRad > 0) {
    const steps = 8;
    const out: WezSampleView[] = [];
    for (let i = 0; i <= steps; i++) {
      const az = -fovHalfAngleRad + (2 * fovHalfAngleRad * i) / steps;
      out.push({ azimuthRad: az, rangeM: valid[0].rangeM });
    }
    return out;
  }
  return [...valid].sort((a, b) => a.azimuthRad - b.azimuthRad);
}

/**
 * 무장 교전 범위(WeaponEngagementZone) 부채꼴 도형 (IMP-UI-098, DEC-119).
 * range_max_guidance 외곽선 + range_minimum 내곽선 + 좌우 FOV 반경선을 생성한다.
 */
export function wezDraws(
  wezs: readonly WezView[],
  platformPos: (id: string) => GeoPos | undefined,
  platformHeading: (id: string) => number | undefined = () => 0,
): LineDraw[] {
  const lines: LineDraw[] = [];
  for (const w of wezs) {
    const pos = platformPos(w.platform);
    if (!pos) continue;
    const heading = platformHeading(w.platform) ?? 0;
    const outerSamples = normalizeWezArc(w.rangeMaxGuidance, w.fovHalfAngleRad);
    if (outerSamples.length < 2) continue;
    const toGeo = (s: WezSampleView): GeoPos => {
      const az = heading + s.azimuthRad;
      return offsetNed(pos, s.rangeM * Math.cos(az), s.rangeM * Math.sin(az), 0);
    };
    const outerPts = outerSamples.map(toGeo);
    lines.push({ positions: outerPts, color: WEZ_COLOR, alpha: 0.9, width: 2 });

    const innerSamples = normalizeWezArc(w.rangeMinimum, w.fovHalfAngleRad);
    if (innerSamples.length >= 2) {
      lines.push({ positions: innerSamples.map(toGeo), color: WEZ_COLOR, alpha: 0.55, width: 1.5 });
    }

    // 좌우 FOV 반경선
    lines.push({ positions: [pos, outerPts[0]], color: WEZ_COLOR, alpha: 0.7, width: 1.5 });
    lines.push({ positions: [pos, outerPts[outerPts.length - 1]], color: WEZ_COLOR, alpha: 0.7, width: 1.5 });
  }
  return lines;
}

export function sensorDraws(
  sensors: readonly SensorView[],
  platformPos: (id: string) => GeoPos | undefined,
  groundAlt: (p: GeoPos) => number = () => 0,
): { lines: LineDraw[]; geoms: FovGeometry[] } {
  const lines: LineDraw[] = [];
  const geoms: FovGeometry[] = [];
  for (const s of sensors) {
    if (!s.active) continue;
    const p = platformPos(s.platform);
    if (!p) continue;
    const g = fovGeometry(p, s, groundAlt(p));
    if (!g) continue;
    geoms.push(g);
    for (const c of g.corners) lines.push({ positions: [g.apex, c], color: FOV_COLOR, alpha: 0.55, width: 1 });
    lines.push({ positions: g.outline, color: FOV_COLOR, alpha: 0.9, width: g.onGround ? 2.5 : 1.5 });
  }
  return { lines, geoms };
}

export interface EventOverlayOptions {
  /** 발사체 도달 예상 시각 조회 (GcsPicture.timeToImpact) */
  ttiOf?: (weaponEntity: string) => number | undefined;
  /** 표시할 WeaponEngagementZone 목록 */
  wezs?: readonly WezView[];
  /** 기체 진행 방향(rad, 북쪽 기준 시계방향) */
  platformHeading?: (id: string) => number | undefined;
}

export function eventOverlay(
  store: TruthEventStore,
  sensors: readonly SensorView[],
  platformPos: (id: string) => GeoPos | undefined,
  groundAlt?: (p: GeoPos) => number,
  opts?: EventOverlayOptions,
): EventOverlay {
  const tr = trackDraws(store.entityTracks(), opts?.ttiOf);
  const sv = sensorDraws(sensors, platformPos, groundAlt);
  const wz = opts?.wezs?.length ? wezDraws(opts.wezs, platformPos, opts.platformHeading) : [];
  const rings: RingDraw[] = store
    .impacts()
    .filter((i) => i.radiusM > 0)
    .map((i) => ({
      key: `impact/${i.weapon}/${i.timeUs}`,
      center: i.pos,
      radiusM: i.radiusM,
      color: IMPACT_COLOR,
      label: `${i.weapon} 살상반경 ${Math.round(i.radiusM)} m${i.killed.length ? ` · 파괴 ${i.killed.join(", ")}` : ""}`,
    }));
  const kills: PointDraw[] = store
    .kills()
    .map((k) => ({ pos: k.pos, color: ENDED_COLOR, size: 9, outline: IMPACT_COLOR, label: `${k.id} · ${endCauseLabel(k.cause)}` }));
  return { zones: zoneDraws(store), lines: [...tr.lines, ...sv.lines, ...wz], points: [...tr.points, ...kills], rings };
}

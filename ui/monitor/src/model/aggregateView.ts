// IMP-MON-033: P4-B 수백 대 트래픽 집계 뷰 순수 모델 (OPN-034, docs/65 §4.1~4.3)
// 300기 히트맵 색상, 문제 링크 우선 정렬(hot-first), 그룹/패키지 접기(rollup), 40레인 페이지네이션,
// 계약 0.30.0 LinkStatsAggregate 구조체와 1:1 호환.
import type { LinkStatsAggregate } from "../gen/swarm/v1/link_pb";

export function fromProtoAggregate(proto: LinkStatsAggregate): LinkStatsAggregateView {
  return {
    simTimeUs: proto.header?.simTimeUs ?? 0n,
    windowUs: proto.windowUs,
    totalTxPackets: proto.totalTxPackets,
    totalDelivered: proto.totalDelivered,
    totalDropped: proto.totalDropped,
    totalDropByReason: { ...proto.totalDropByReason },
    globalLatencyP50Ms: proto.globalLatencyP50Ms,
    globalLatencyP95Ms: proto.globalLatencyP95Ms,
    entities: proto.entities.map((e) => ({
      entityId: e.entityId,
      txPackets: e.txPackets,
      deliveredOutcomes: e.deliveredOutcomes,
      droppedOutcomes: e.droppedOutcomes,
      txBytes: Number(e.txBytes),
      dropByReason: { ...e.dropByReason },
      latencyP50Ms: e.latencyP50Ms,
      latencyP95Ms: e.latencyP95Ms,
      queueDepthMax: e.queueDepthMax,
    })),
    hotPairs: proto.hotPairs.map((p) => ({
      src: p.src,
      dst: p.dst,
      delivered: p.delivered,
      dropped: p.dropped,
      topDropReason: p.topDropReason,
      latencyP95Ms: p.latencyP95Ms,
      snrDbAvg: p.snrDbAvg,
    })),
  };
}

export interface EntityLinkStatsView {
  entityId: string;
  txPackets: number;
  deliveredOutcomes: number;
  droppedOutcomes: number;
  txBytes: number;
  dropByReason: Record<number, number>;
  latencyP50Ms: number;
  latencyP95Ms: number;
  queueDepthMax: number;
}

export interface PairLinkStatsView {
  src: string;
  dst: string;
  delivered: number;
  dropped: number;
  topDropReason: number;
  latencyP95Ms: number;
  snrDbAvg: number;
}

export interface LinkStatsAggregateView {
  simTimeUs: bigint;
  windowUs: bigint;
  totalTxPackets: number;
  totalDelivered: number;
  totalDropped: number;
  totalDropByReason: Record<number, number>;
  globalLatencyP50Ms: number;
  globalLatencyP95Ms: number;
  entities: EntityLinkStatsView[];
  hotPairs: PairLinkStatsView[];
}

export interface GroupRollupRow {
  group: string;
  count: number;
  collapsed: boolean;
  txPackets: number;
  delivered: number;
  dropped: number;
  lossRate: number;
  maxLatencyP95Ms: number;
  entities: EntityLinkStatsView[];
}

export interface PagedResult<T> {
  items: T[];
  page: number;
  totalPages: number;
  totalItems: number;
}

export const AGG_DEFAULT_PAGE_SIZE = 40;
export const AGG_AUTO_THRESHOLD = 40;

export function entityLossRate(e: Pick<EntityLinkStatsView, "deliveredOutcomes" | "droppedOutcomes">): number {
  const tot = e.deliveredOutcomes + e.droppedOutcomes;
  return tot > 0 ? e.droppedOutcomes / tot : 0;
}

export function globalLossRate(agg: Pick<LinkStatsAggregateView, "totalDelivered" | "totalDropped">): number {
  const tot = agg.totalDelivered + agg.totalDropped;
  return tot > 0 ? agg.totalDropped / tot : 0;
}

/** 히트맵 셀 색상: 0% 녹색 → 5% 황색 → 20%+ 적색 */
export function lossHeatColor(lossRate: number): string {
  if (lossRate <= 0.001) return "#1e4620";
  if (lossRate < 0.02) return "#2f6b2f";
  if (lossRate < 0.05) return "#7c6a12";
  if (lossRate < 0.15) return "#b45309";
  if (lossRate < 0.3) return "#b91c1c";
  return "#7f1d1d";
}

/** 그룹 접두어 추출 (`alpha-001` → `alpha`, `uav-123` → `uav`, `gcs-01` → `gcs`) */
export function entityGroupKey(entityId: string): string {
  const idx = entityId.lastIndexOf("-");
  return idx > 0 ? entityId.slice(0, idx) : entityId;
}

/**
 * 문제 링크 우선 정렬 (Hot-First Sorting, docs/65 §4.3 ②):
 * 1) 고정(pinned) 엔티티 선두
 * 2) hot_pairs 포함 또는 dropped_outcomes > 0 인 문제 엔티티 (손실률 내림차순 → 지연 내림차순)
 * 3) 나머지 엔티티 사전순
 */
export function hotFirstSort(
  entities: readonly EntityLinkStatsView[],
  hotPairs: readonly PairLinkStatsView[],
  pinnedIds: ReadonlySet<string> = new Set(),
): EntityLinkStatsView[] {
  const hotSet = new Set<string>();
  for (const p of hotPairs) {
    hotSet.add(p.src);
    hotSet.add(p.dst);
  }
  const copy = [...entities];
  copy.sort((a, b) => {
    const pa = pinnedIds.has(a.entityId) ? 0 : 1;
    const pb = pinnedIds.has(b.entityId) ? 0 : 1;
    if (pa !== pb) return pa - pb;

    const ha = hotSet.has(a.entityId) || a.droppedOutcomes > 0 ? 0 : 1;
    const hb = hotSet.has(b.entityId) || b.droppedOutcomes > 0 ? 0 : 1;
    if (ha !== hb) return ha - hb;

    if (ha === 0) {
      const la = entityLossRate(a);
      const lb = entityLossRate(b);
      if (Math.abs(la - lb) > 1e-6) return lb - la;
      if (Math.abs(a.latencyP95Ms - b.latencyP95Ms) > 1e-3) return b.latencyP95Ms - a.latencyP95Ms;
    }
    return a.entityId.localeCompare(b.entityId);
  });
  return copy;
}

/** 그룹/패키지 접기 요약 (docs/65 §4.3 ③) */
export function buildGroupRollups(
  entities: readonly EntityLinkStatsView[],
  collapsedGroups: ReadonlySet<string>,
): GroupRollupRow[] {
  const map = new Map<string, EntityLinkStatsView[]>();
  for (const e of entities) {
    const g = entityGroupKey(e.entityId);
    const arr = map.get(g);
    if (arr) arr.push(e);
    else map.set(g, [e]);
  }
  const out: GroupRollupRow[] = [];
  for (const [group, list] of [...map.entries()].sort((a, b) => a[0].localeCompare(b[0]))) {
    let txPackets = 0;
    let delivered = 0;
    let dropped = 0;
    let maxLatencyP95Ms = 0;
    for (const e of list) {
      txPackets += e.txPackets;
      delivered += e.deliveredOutcomes;
      dropped += e.droppedOutcomes;
      if (e.latencyP95Ms > maxLatencyP95Ms) maxLatencyP95Ms = e.latencyP95Ms;
    }
    const tot = delivered + dropped;
    out.push({
      group,
      count: list.length,
      collapsed: collapsedGroups.has(group),
      txPackets,
      delivered,
      dropped,
      lossRate: tot > 0 ? dropped / tot : 0,
      maxLatencyP95Ms,
      entities: list,
    });
  }
  return out;
}

/** 40레인 초과 페이지네이션 (docs/65 §4.3 ④) */
export function paginateEntities<T>(items: readonly T[], page: number, pageSize = AGG_DEFAULT_PAGE_SIZE): PagedResult<T> {
  const safeSize = Math.max(1, pageSize);
  const totalPages = Math.max(1, Math.ceil(items.length / safeSize));
  const safePage = Math.max(0, Math.min(page, totalPages - 1));
  const start = safePage * safeSize;
  return {
    items: items.slice(start, start + safeSize),
    page: safePage,
    totalPages,
    totalItems: items.length,
  };
}

/** 테스트·프리뷰용 결정론적 300기 집계 생성기 */
export function buildMockAggregate300(count = 300): LinkStatsAggregateView {
  const groups = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot"];
  const entities: EntityLinkStatsView[] = [];
  const hotPairs: PairLinkStatsView[] = [];
  const totalDropByReason: Record<number, number> = {};
  let totalTxPackets = 0;
  let totalDelivered = 0;
  let totalDropped = 0;

  for (let i = 0; i < count; i++) {
    const g = groups[i % groups.length];
    const num = String(Math.floor(i / groups.length) + 1).padStart(3, "0");
    const entityId = `${g}-${num}`;
    const txPackets = 10;
    const isHot = i % 19 === 0;
    const dropped = isHot ? 8 + (i % 7) : i % 5 === 0 ? 1 : 0;
    const delivered = Math.max(1, 30 - dropped);
    const reason = isHot ? (i % 2 === 0 ? 1 : 2) : dropped > 0 ? 4 : 0;
    const dropByReason: Record<number, number> = dropped > 0 ? { [reason]: dropped } : {};
    if (dropped > 0) totalDropByReason[reason] = (totalDropByReason[reason] ?? 0) + dropped;

    const e: EntityLinkStatsView = {
      entityId,
      txPackets,
      deliveredOutcomes: delivered,
      droppedOutcomes: dropped,
      txBytes: txPackets * 110,
      dropByReason,
      latencyP50Ms: isHot ? 38 : 14 + (i % 5),
      latencyP95Ms: isHot ? 95 + (i % 30) : 24 + (i % 8),
      queueDepthMax: isHot ? 14 : 2,
    };
    entities.push(e);
    totalTxPackets += txPackets;
    totalDelivered += delivered;
    totalDropped += dropped;

    if (isHot && hotPairs.length < 64) {
      hotPairs.push({
        src: entityId,
        dst: "gcs-01",
        delivered,
        dropped,
        topDropReason: reason,
        latencyP95Ms: e.latencyP95Ms,
        snrDbAvg: 4.5,
      });
    }
  }

  return {
    simTimeUs: 10_000_000n,
    windowUs: 1_000_000n,
    totalTxPackets,
    totalDelivered,
    totalDropped,
    totalDropByReason,
    globalLatencyP50Ms: 16.5,
    globalLatencyP95Ms: 42.0,
    entities,
    hotPairs,
  };
}

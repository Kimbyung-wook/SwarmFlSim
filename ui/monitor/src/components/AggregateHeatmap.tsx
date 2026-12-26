// IMP-MON-033: 300기 대응 집계 히트맵 · 문제 링크 우선 정렬 · 그룹 접기 · 페이지네이션 · 온디맨드 드릴다운 뷰 (OPN-034, docs/65 §4.3)
import { useMemo, useState } from "react";
import { fmtPct } from "../model/format";
import {
  AGG_DEFAULT_PAGE_SIZE,
  buildGroupRollups,
  entityLossRate,
  globalLossRate,
  hotFirstSort,
  lossHeatColor,
  paginateEntities,
  type LinkStatsAggregateView,
} from "../model/aggregateView";

export interface AggregateHeatmapProps {
  aggregate: LinkStatsAggregateView;
  pinnedIds: ReadonlySet<string>;
  drilldownIds: readonly string[];
  onToggleDrilldown(entityId: string): void;
  onSelectEntity?(entityId: string): void;
  pageSize?: number;
}

export function AggregateHeatmap(p: AggregateHeatmapProps) {
  const { aggregate, pinnedIds, drilldownIds, onToggleDrilldown, onSelectEntity, pageSize = AGG_DEFAULT_PAGE_SIZE } = p;
  const [viewMode, setViewMode] = useState<"heatmap" | "groups">("heatmap");
  const [page, setPage] = useState(0);
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(new Set());

  const sorted = useMemo(
    () => hotFirstSort(aggregate.entities, aggregate.hotPairs, pinnedIds),
    [aggregate.entities, aggregate.hotPairs, pinnedIds],
  );
  const paged = useMemo(() => paginateEntities(sorted, page, pageSize), [sorted, page, pageSize]);
  const groups = useMemo(() => buildGroupRollups(sorted, collapsed), [sorted, collapsed]);
  const gLoss = globalLossRate(aggregate);

  const toggleGroup = (g: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(g)) next.delete(g);
      else next.add(g);
      return next;
    });
  };

  return (
    <section className="agg-panel" aria-label="집계 히트맵">
      <div className="panel-title">
        집계 요약 ({aggregate.entities.length}기)
        <span className="tabs">
          <button className={viewMode === "heatmap" ? "on" : ""} onClick={() => setViewMode("heatmap")}>히트맵</button>
          <button className={viewMode === "groups" ? "on" : ""} onClick={() => setViewMode("groups")}>그룹 요약</button>
        </span>
        <span className="muted small">
          전달 {aggregate.totalDelivered} · 손실 {aggregate.totalDropped} ({fmtPct(gLoss)}) · p50 {aggregate.globalLatencyP50Ms.toFixed(1)} ms · p95 {aggregate.globalLatencyP95Ms.toFixed(1)} ms
        </span>
        {drilldownIds.length > 0 && (
          <span className="small warn">드릴다운 {drilldownIds.length}기 구독 중</span>
        )}
      </div>

      {viewMode === "heatmap" ? (
        <>
          <div className="agg-heatmap-grid">
            {paged.items.map((e) => {
              const lr = entityLossRate(e);
              const drilled = drilldownIds.includes(e.entityId);
              return (
                <button
                  key={e.entityId}
                  type="button"
                  className={`agg-cell${drilled ? " drilled" : ""}`}
                  style={{ backgroundColor: lossHeatColor(lr) }}
                  title={`${e.entityId} | 손실 ${fmtPct(lr)} (${e.droppedOutcomes}/${e.deliveredOutcomes + e.droppedOutcomes}) | p95 ${e.latencyP95Ms.toFixed(1)} ms | 클릭 시 온디맨드 드릴다운`}
                  onClick={() => {
                    onSelectEntity?.(e.entityId);
                    onToggleDrilldown(e.entityId);
                  }}
                >
                  <span className="agg-cell-id">{e.entityId}</span>
                  <span className="agg-cell-val">{fmtPct(lr)}</span>
                </button>
              );
            })}
          </div>
          {paged.totalPages > 1 && (
            <div className="agg-pager">
              <button disabled={paged.page <= 0} onClick={() => setPage((x) => Math.max(0, x - 1))}>이전</button>
              <span className="muted small">페이지 {paged.page + 1} / {paged.totalPages} (전체 {paged.totalItems}기)</span>
              <button disabled={paged.page >= paged.totalPages - 1} onClick={() => setPage((x) => Math.min(paged.totalPages - 1, x + 1))}>다음</button>
            </div>
          )}
        </>
      ) : (
        <div className="agg-groups">
          {groups.map((g) => (
            <div key={g.group} className="agg-group-row">
              <button type="button" className="agg-group-head" onClick={() => toggleGroup(g.group)}>
                <span>{g.collapsed ? "▸" : "▾"} {g.group} ({g.count}기)</span>
                <span className="muted small">
                  손실 {fmtPct(g.lossRate)} ({g.dropped}/{g.delivered + g.dropped}) · 최대 p95 {g.maxLatencyP95Ms.toFixed(1)} ms
                </span>
              </button>
              {!g.collapsed && (
                <div className="agg-group-items">
                  {g.entities.slice(0, 12).map((e) => (
                    <button
                      key={e.entityId}
                      type="button"
                      className={`agg-chip${drilldownIds.includes(e.entityId) ? " drilled" : ""}`}
                      style={{ borderColor: lossHeatColor(entityLossRate(e)) }}
                      onClick={() => {
                        onSelectEntity?.(e.entityId);
                        onToggleDrilldown(e.entityId);
                      }}
                    >
                      {e.entityId} {fmtPct(entityLossRate(e))}
                    </button>
                  ))}
                  {g.entities.length > 12 && <span className="muted small">… +{g.entities.length - 12}기</span>}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

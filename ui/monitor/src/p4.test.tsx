// TC-MON-032 ~ TC-MON-033: 브리지 v2 협상/폴백/DROPPED_BEFORE/성능 + 300기 집계 뷰 히트맵·정렬·그룹 접기·페이지네이션·온디맨드 드릴다운 (IMP-MON-032, IMP-MON-033, OPN-033, OPN-034, docs/65)
import { create, toBinary } from "@bufbuild/protobuf";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { readConfig } from "./App";
import { BRIDGE_FLAG_DROPPED_BEFORE, encodeFrameV2, type BusFrame } from "./bridge/frame";
import { BridgeSource, MAX_DRILLDOWN_ENTITIES, MONITOR_AGGREGATE_SUBSCRIPTIONS, type WebSocketLike } from "./bridge/source";
import { AggregateHeatmap } from "./components/AggregateHeatmap";
import { Header } from "./components/Header";
import { DropReason, LinkOutcomeSchema, LinkStatsAggregateSchema } from "./gen/swarm/v1/link_pb";
import {
  buildGroupRollups,
  buildMockAggregate300,
  entityLossRate,
  hotFirstSort,
  paginateEntities,
} from "./model/aggregateView";
import { MonitorStore } from "./model/store";
import { laneOrderPaged } from "./model/timeline";

class FakeSocket implements WebSocketLike {
  binaryType = "arraybuffer";
  readyState = 1;
  onopen: ((ev: unknown) => void) | null = null;
  onmessage: ((ev: { data: unknown }) => void) | null = null;
  onclose: ((ev: { code?: number; reason?: string }) => void) | null = null;
  onerror: ((ev: unknown) => void) | null = null;
  sent: { op: string; [k: string]: unknown }[] = [];
  send(d: string) {
    this.sent.push(JSON.parse(d));
  }
  close() {}
}

describe("TC-MON-032 ui/monitor 브리지 v2 협상 · v1 폴백 · DROPPED_BEFORE · 드릴다운", () => {
  it("readConfig는 기본 proto=2이며 ?proto=1로 v1 지정 가능", () => {
    expect(readConfig("").protocol).toBe(2);
    expect(readConfig("?proto=1").protocol).toBe(1);
    expect(readConfig("?agg=1").aggMode).toBe("on");
  });

  it("BridgeSource v2 sub_ack/topic_def · DROPPED_BEFORE · 온디맨드 드릴다운(최대 10대)", () => {
    let ws!: FakeSocket;
    const frames: BusFrame[] = [];
    let droppedKey = "";
    const src = new BridgeSource({
      url: "ws://x/bus",
      client: "mon-v2",
      protocol: 2,
      subscriptions: MONITOR_AGGREGATE_SUBSCRIPTIONS,
      createSocket: () => {
        ws = new FakeSocket();
        return ws;
      },
      onDroppedBefore: (k) => {
        droppedKey = k;
      },
    });
    src.onFrame((f) => frames.push(f));
    src.connect();
    ws.onopen?.({});
    expect(ws.sent[0]).toMatchObject({ op: "hello", protocol: 2, role: "observer" });

    ws.onmessage?.({ data: '{"op":"welcome","protocol":2,"contract":"0.30.0"}' });
    expect(src.activeProtocol).toBe(2);
    ws.onmessage?.({ data: '{"op":"sub_ack","id":1,"sub_id":1,"key":"link/stats/aggregate","wildcard":false}' });
    // 첫 프레임 HAS_KEY 캐시 → 2번째 프레임 순수 4B 헤더
    ws.onmessage?.({
      data: encodeFrameV2(1, new Uint8Array([1]), {
        key: "link/stats/aggregate",
        encoding: "application/protobuf;swarm.v1.LinkStatsAggregate",
      }),
    });
    ws.onmessage?.({
      data: encodeFrameV2(1, new Uint8Array([2]), { flags: BRIDGE_FLAG_DROPPED_BEFORE }),
    });
    expect(frames).toHaveLength(2);
    expect(frames[1].key).toBe("link/stats/aggregate");
    expect(droppedKey).toBe("link/stats/aggregate");
    expect(src.droppedBeforeCount).toBe(1);

    // 온디맨드 드릴다운: 최대 10대 제한, 제거 시 unsub
    const many = Array.from({ length: 12 }, (_, i) => `uav-${String(i + 1).padStart(3, "0")}`);
    src.setOutcomeDrilldown(many);
    expect(src.activeDrilldownIds).toHaveLength(MAX_DRILLDOWN_ENTITIES);
    src.setOutcomeDrilldown(["uav-001"]);
    expect(src.activeDrilldownIds).toEqual(["uav-001"]);
    expect(ws.sent.filter((m) => m.op === "unsub")).toHaveLength(MAX_DRILLDOWN_ENTITIES - 1);
  });
});

describe("TC-MON-033 300기 집계 뷰 · LinkStatsAggregate 디코드 · 정렬 · 그룹 접기 · 페이지네이션", () => {
  it("LinkStatsAggregate 바이너리 디코드 → MonitorStore.latestAggregate 적재 및 초기화", () => {
    const proto = create(LinkStatsAggregateSchema, {
      header: { simTimeUs: 5_000_000n },
      windowUs: 1_000_000n,
      totalTxPackets: 300,
      totalDelivered: 2700,
      totalDropped: 300,
      totalDropByReason: { [DropReason.JAMMED]: 200, [DropReason.OUT_OF_RANGE]: 100 },
      globalLatencyP50Ms: 18.5,
      globalLatencyP95Ms: 45.2,
      entities: [
        { entityId: "uav-001", txPackets: 1, deliveredOutcomes: 8, droppedOutcomes: 2, txBytes: 110n, latencyP50Ms: 20, latencyP95Ms: 50, queueDepthMax: 4 },
        { entityId: "uav-002", txPackets: 1, deliveredOutcomes: 10, droppedOutcomes: 0, txBytes: 110n, latencyP50Ms: 15, latencyP95Ms: 25, queueDepthMax: 1 },
      ],
      hotPairs: [
        { src: "uav-001", dst: "gcs-01", delivered: 8, dropped: 2, topDropReason: DropReason.JAMMED, latencyP95Ms: 50, snrDbAvg: 3.1 },
      ],
    });
    const store = new MonitorStore();
    store.handleFrame({
      key: "link/stats/aggregate",
      encoding: "application/protobuf;swarm.v1.LinkStatsAggregate",
      payload: toBinary(LinkStatsAggregateSchema, proto),
    });
    expect(store.latestAggregate).not.toBeNull();
    expect(store.latestAggregate?.totalDelivered).toBe(2700);
    expect(store.latestAggregate?.hotPairs[0].src).toBe("uav-001");
    expect(store.entities.has("uav-001")).toBe(true);

    store.clearStats();
    expect(store.latestAggregate).toBeNull();
  });

  it("300기 히트맵 정렬(hot-first + pinned) · 그룹 접기 · 40레인 페이지네이션 · SSR 렌더링", () => {
    const agg = buildMockAggregate300(300);
    expect(agg.entities).toHaveLength(300);

    const pinned = new Set(["foxtrot-050"]);
    const sorted = hotFirstSort(agg.entities, agg.hotPairs, pinned);
    expect(sorted[0].entityId).toBe("foxtrot-050"); // pinned 최선두
    expect(entityLossRate(sorted[1])).toBeGreaterThanOrEqual(entityLossRate(sorted[2])); // 문제 링크 우선

    const p0 = paginateEntities(sorted, 0, 40);
    expect(p0.items).toHaveLength(40);
    expect(p0.totalPages).toBe(8);
    const pLast = paginateEntities(sorted, 99, 40);
    expect(pLast.page).toBe(7);
    expect(pLast.items).toHaveLength(20);

    const groups = buildGroupRollups(sorted, new Set(["alpha"]));
    expect(groups).toHaveLength(6);
    expect(groups.find((g) => g.group === "alpha")?.collapsed).toBe(true);
    expect(groups.find((g) => g.group === "bravo")?.collapsed).toBe(false);

    // 40레인 초과 타임라인 페이지네이션
    const outcomes = Array.from({ length: 65 }, (_, i) =>
      create(LinkOutcomeSchema, { src: `uav-${String(i + 1).padStart(3, "0")}`, dst: "gcs-01" }),
    );
    const pagedLanes = laneOrderPaged(outcomes, ["uav-060"], { page: 0, pageSize: 40, hotIds: ["uav-055"] });
    expect(pagedLanes.totalPages).toBe(2);
    expect(pagedLanes.lanes).toHaveLength(40);
    expect(pagedLanes.lanes[0]).toBe("uav-060");
    expect(pagedLanes.lanes[1]).toBe("uav-055");

    // SSR 렌더링 검증
    const html = renderToStaticMarkup(
      <AggregateHeatmap
        aggregate={agg}
        pinnedIds={pinned}
        drilldownIds={["alpha-001"]}
        onToggleDrilldown={() => {}}
      />,
    );
    expect(html).toContain("집계 요약 (300기)");
    expect(html).toContain("드릴다운 1기 구독 중");
    expect(html).toContain("페이지 1 / 8");

    const store = new MonitorStore();
    store.droppedBeforeCount = 3;
    const hdr = renderToStaticMarkup(
      <Header
        store={store}
        sourceName="bridge"
        status={{ state: "open", contract: "0.30.0", protocol: 2 }}
        load={{ framesPerS: 100, busyPct: 2.1 }}
        frozen={false}
        onFreeze={() => {}}
        onClear={() => {}}
        onToggleView={() => {}}
        onSwitchAggregate={() => {}}
      />,
    );
    expect(hdr).toContain("v2");
    expect(hdr).toContain("큐 드롭 3");
    expect(hdr).toContain("집계 전환");
  });
});

// TC-UI-086: EntityLayer.follow 짐벌 카메라 시점 — 자기 아이콘 숨김 및 SensorStore boresightNed 연동 (IMP-UI-094, REQ-UI-007)
import { create } from "@bufbuild/protobuf";
import { Ellipsoid, SceneMode } from "cesium";
import type { Scene } from "cesium";
import { beforeAll, describe, expect, it } from "vitest";
import { EntityKind, Side } from "../gen/swarm/v1/entity_pb";
import { SensorActivitySchema } from "../gen/swarm/v1/ms_pb";
import { DEG, eulerToQuat, quatToEuler } from "../model/attitude";
import type { EntityView, FrameView } from "../model/entityView";
import { SensorStore } from "../model/sensorFov";
import { TrailStore } from "../model/trails";
import { EntityLayer } from "./entityLayer";

beforeAll(() => {
  const g = globalThis as Record<string, unknown>;
  for (const n of ["HTMLCanvasElement", "HTMLImageElement", "HTMLVideoElement", "ImageBitmap", "OffscreenCanvas"])
    if (!(n in g)) g[n] = class {};
  if (!("document" in g)) {
    g.document = {
      createElement: () => ({ style: {} }),
      body: { appendChild: () => {}, removeChild: () => {} },
      defaultView: { getComputedStyle: () => ({ getPropertyValue: () => "12px" }) },
    };
  }
});

function fakeScene() {
  const prims: unknown[] = [];
  const views: { destination?: unknown; orientation?: { heading: number; pitch: number; roll: number } }[] = [];
  const scene = {
    mode: SceneMode.SCENE3D,
    frameState: { mode: SceneMode.SCENE3D },
    ellipsoid: Ellipsoid.WGS84,
    primitives: {
      add: <T>(p: T) => (prims.push(p), p),
      remove: (p: unknown) => {
        const i = prims.indexOf(p);
        if (i >= 0) prims.splice(i, 1);
        return i >= 0;
      },
    },
    camera: {
      setView: (v: { destination?: unknown; orientation?: { heading: number; pitch: number; roll: number } }) => {
        views.push(v);
      },
    },
  };
  return { scene: scene as unknown as Scene, prims, views };
}

function makeEntity(id: string, yaw = 0): EntityView {
  const attitude = eulerToQuat({ yaw, pitch: 5 * DEG, roll: 20 * DEG });
  return {
    id, kind: EntityKind.UAV, side: Side.BLUE, alive: true,
    lat: 36.6, lon: 127.5, alt: 1200,
    vn: 30 * Math.cos(yaw), ve: 30 * Math.sin(yaw), vd: 0,
    speed: 30, heading: yaw, attitude, euler: quatToEuler(attitude), energy: 1,
  };
}

describe("EntityLayer.follow 짐벌 모드 (TC-UI-086)", () => {
  it("gimbal 모드에서 자기 아이콘을 숨기고 SensorStore boresightNed로 카메라를 지향하며, 센서 없으면 기본값 폴백", () => {
    const { scene, prims, views } = fakeScene();
    const layer = new EntityLayer(scene);
    const trails = new TrailStore();
    const frame: FrameView = { frame: 1n, simTimeUs: 1_000_000n, entities: [makeEntity("uav-001", 30 * DEG), makeEntity("uav-002", 45 * DEG)] };
    layer.update(frame, trails);

    const billboards = prims[1] as { length: number; get(i: number): { id: string; show: boolean } };
    const shownOf = (id: string) => {
      for (let i = 0; i < billboards.length; i++) {
        const b = billboards.get(i);
        if (b.id === id) return b.show;
      }
      return undefined;
    };

    const sensors = new SensorStore();
    sensors.onActivity("uav-001", create(SensorActivitySchema, {
      payloadId: "cam0", active: true, boresightNed: { x: 0, y: 1, z: 1 }, hfovDeg: 40, vfovDeg: 30, maxRangeM: 5000,
    }), 1_000_000n);

    // 짐벌 모드(센서 있음): 자기 아이콘 숨김, 다른 기체 표시, boresight 방향(동쪽 90°, -45°)
    layer.follow("uav-001", "gimbal", sensors);
    expect(shownOf("uav-001")).toBe(false);
    expect(shownOf("uav-002")).toBe(true);
    expect(views.at(-1)?.orientation?.heading).toBeCloseTo(90 * DEG, 9);
    expect(views.at(-1)?.orientation?.pitch).toBeCloseTo(-45 * DEG, 9);
    expect(views.at(-1)?.orientation?.roll).toBe(0);

    // 짐벌 모드(센서 없는 기체): 자기 아이콘 숨김 + 기본값 {pan: 0, tilt: -0.5} 폴백
    layer.follow("uav-002", "gimbal", sensors);
    expect(shownOf("uav-001")).toBe(true);
    expect(shownOf("uav-002")).toBe(false);
    expect(views.at(-1)?.orientation?.heading).toBeCloseTo(45 * DEG, 9);
    expect(views.at(-1)?.orientation?.pitch).toBeCloseTo(-0.5, 9);

    // 자유 시점 복귀: 모든 아이콘 다시 표시
    layer.follow(null, "free", sensors);
    expect(shownOf("uav-001")).toBe(true);
    expect(shownOf("uav-002")).toBe(true);
    layer.destroy();
  });
});

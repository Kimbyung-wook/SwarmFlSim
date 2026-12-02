// TC-UI-007: 카메라 시점 구조 (IMP-UI-007)
// TC-UI-086: 짐벌 카메라 시점 SensorStore boresightNed 연동 및 폴백 (IMP-UI-094, REQ-UI-007)
import { create } from "@bufbuild/protobuf";
import { describe, expect, it } from "vitest";
import { EntityKind, Side } from "../gen/swarm/v1/entity_pb";
import { SensorActivitySchema } from "../gen/swarm/v1/ms_pb";
import { DEG, eulerToQuat, quatToEuler } from "./attitude";
import { boresightToOrientation, cameraPose, offsetLocal } from "./camera";
import type { EntityView } from "./entityView";
import { SensorStore } from "./sensorFov";

function uav(yaw: number, pitch: number, roll: number): EntityView {
  const attitude = eulerToQuat({ yaw, pitch, roll });
  return {
    id: "uav-001", kind: EntityKind.UAV, side: Side.BLUE, alive: true, lat: 36.6, lon: 127.5, alt: 1500,
    vn: 30 * Math.cos(yaw), ve: 30 * Math.sin(yaw), vd: 0, speed: 30, heading: yaw < 0 ? yaw + 2 * Math.PI : yaw,
    attitude, euler: quatToEuler(attitude), energy: 1,
  };
}

describe("camera", () => {
  it("free는 카메라를 건드리지 않는다", () => {
    expect(cameraPose(uav(0, 0, 0), "free")).toBeNull();
  });

  it("1인칭은 기체 위치와 쿼터니언 자세를 그대로 쓴다", () => {
    const p = cameraPose(uav(-30 * DEG, 5 * DEG, 20 * DEG), "fpv")!;
    expect(p.heading).toBeCloseTo(330 * DEG, 9);
    expect(p.pitch).toBeCloseTo(5 * DEG, 9);
    expect(p.roll).toBeCloseTo(20 * DEG, 9);
    expect([p.lat, p.lon, p.alt]).toEqual([36.6, 127.5, 1500]);
  });

  it("추적은 진행 방향 뒤·위에서 내려다본다", () => {
    const p = cameraPose(uav(90 * DEG, 0, 30 * DEG), "chase", { backM: 100, upM: 100 })!;
    expect(p.lon).toBeLessThan(127.5); // 동쪽으로 가므로 카메라는 서쪽
    expect(p.lat).toBeCloseTo(36.6, 9);
    expect(p.alt).toBe(1600);
    expect(p.pitch).toBeCloseTo(-45 * DEG, 9);
    expect(p.roll).toBe(0);
  });

  it("짐벌은 수평 안정화된 pan/tilt", () => {
    const p = cameraPose(uav(0, 10 * DEG, 30 * DEG), "gimbal", undefined, { pan: 90 * DEG, tilt: -20 * DEG })!;
    expect(p.heading).toBeCloseTo(90 * DEG, 9);
    expect(p.pitch).toBeCloseTo(-20 * DEG, 9);
    expect(p.roll).toBe(0);
  });

  it("국지 오프셋: 북쪽 1 km ≈ 위도 0.009°", () => {
    const p = offsetLocal({ lat: 36.6, lon: 127.5, alt: 0 }, 0, 1000, 0, 0);
    expect(p.lat - 36.6).toBeCloseTo(1000 / 6378137 / DEG, 9);
    expect(p.lon).toBeCloseTo(127.5, 12);
  });

  it("TC-UI-086 짐벌 boresightNed 연동: NED 지향 벡터를 heading·pitch(roll=0)로 변환한다", () => {
    // 기체는 북쪽·롤 30°·피치 10°로 날아도 짐벌이 동쪽 아래 45°를 보면 동쪽·-45°·roll 0
    const p = cameraPose(uav(0, 10 * DEG, 30 * DEG), "gimbal", undefined, { boresightNed: [0, 1, 1] })!;
    expect(p.heading).toBeCloseTo(90 * DEG, 9);
    expect(p.pitch).toBeCloseTo(-45 * DEG, 9);
    expect(p.roll).toBe(0);

    // 수직 아래(nadir)이면 기체 yaw를 heading 폴백으로 쓴다
    const nadir = cameraPose(uav(120 * DEG, 0, 0), "gimbal", undefined, { boresightNed: [0, 0, 1] })!;
    expect(nadir.heading).toBeCloseTo(120 * DEG, 9);
    expect(nadir.pitch).toBeCloseTo(-90 * DEG, 9);
    expect(nadir.roll).toBe(0);
  });

  it("TC-UI-086 짐벌 센서 데이터 부재·무효 시 기본값 {pan:0, tilt:-0.5}로 폴백한다", () => {
    const e = uav(45 * DEG, 10 * DEG, -20 * DEG);
    for (const g of [undefined, { boresightNed: null }, { boresightNed: [0, 0, 0] as const }, { boresightNed: [Number.NaN, 1, 0] as const }]) {
      const p = cameraPose(e, "gimbal", undefined, g)!;
      expect(p.heading).toBeCloseTo(45 * DEG, 9);
      expect(p.pitch).toBeCloseTo(-0.5, 9);
      expect(p.roll).toBe(0);
    }
    expect(boresightToOrientation([0, 0, 0], 0)).toBeNull();
  });

  it("TC-UI-086 SensorStore.boresightOf는 활성 센서만 반환하고 비활성·만료·미등록은 null", () => {
    const store = new SensorStore({ staleUs: 5_000_000n });
    expect(store.boresightOf("uav-001")).toBeNull();
    store.onActivity("uav-001", create(SensorActivitySchema, {
      payloadId: "cam0", active: true, boresightNed: { x: 0, y: 0.8, z: 0.6 }, hfovDeg: 40, vfovDeg: 30, maxRangeM: 5000,
    }), 1_000_000n);
    expect(store.boresightOf("uav-001")).toEqual([0, 0.8, 0.6]);
    // 비활성(고장·꺼짐)이면 null
    store.onActivity("uav-001", create(SensorActivitySchema, {
      payloadId: "cam0", active: false, boresightNed: { x: 1, y: 0, z: 0 }, hfovDeg: 40, vfovDeg: 30, maxRangeM: 5000,
    }), 2_000_000n);
    expect(store.boresightOf("uav-001")).toBeNull();
    // 다시 활성 후 만료되면 null
    store.onActivity("uav-001", create(SensorActivitySchema, {
      payloadId: "cam0", active: true, boresightNed: { x: 1, y: 0, z: 1 }, hfovDeg: 40, vfovDeg: 30, maxRangeM: 5000,
    }), 3_000_000n);
    expect(store.boresightOf("uav-001")).toEqual([1, 0, 1]);
    store.tick(9_000_000n);
    expect(store.boresightOf("uav-001")).toBeNull();
  });
});

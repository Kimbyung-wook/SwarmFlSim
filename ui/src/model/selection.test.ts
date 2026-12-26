// TC-UI-004: RTS 선택 로직 (IMP-UI-006)
import { describe, expect, it } from "vitest";
import { EntityKind, Side } from "../gen/swarm/v1/entity_pb";
import type { ScreenEntity } from "./selection";
import {
  applySelection, cameraModesFor, isControllable, isDrag, modeFromModifiers, normalizeRect, pickAt, pickInRect, pruneSelection,
} from "./selection";

const s = (id: string, x: number, y: number, kind = EntityKind.UAV, side = Side.BLUE, alive = true): ScreenEntity =>
  ({ id, x, y, kind, side, alive });

const ents: ScreenEntity[] = [
  s("uav-001", 10, 10),
  s("uav-002", 20, 20),
  s("uav-003", 200, 200),
  s("tgt-001", 15, 15, EntityKind.GROUND_TARGET, Side.RED),
  s("gcs-01", 300, 300, EntityKind.GCS),
  s("uav-004", 12, 12, EntityKind.UAV, Side.BLUE, false),
];

describe("selection", () => {
  it("수정키 → 선택 모드", () => {
    expect(modeFromModifiers({ shiftKey: false, ctrlKey: false })).toBe("replace");
    expect(modeFromModifiers({ shiftKey: true, ctrlKey: false })).toBe("add");
    expect(modeFromModifiers({ shiftKey: true, ctrlKey: true })).toBe("toggle");
    expect(modeFromModifiers({ shiftKey: false, ctrlKey: false, metaKey: true })).toBe("toggle");
  });

  it("짧게 움직이면 클릭, 길게 끌면 드래그", () => {
    expect(isDrag({ x0: 0, y0: 0, x1: 3, y1: 3 })).toBe(false);
    expect(isDrag({ x0: 0, y0: 0, x1: 10, y1: 0 })).toBe(true);
    expect(normalizeRect({ x0: 10, y0: 5, x1: 0, y1: 20 })).toEqual({ x0: 0, y0: 5, x1: 10, y1: 20 });
  });

  it("클릭은 반경 안의 가장 가까운 생존 엔티티를 고른다", () => {
    expect(pickAt(ents, 14, 14)).toBe("tgt-001");
    expect(pickAt(ents, 11, 11)).toBe("uav-001"); // uav-004(12,12)는 죽어서 제외
    expect(pickAt(ents, 100, 100)).toBeNull();
  });

  it("박스 안에 아군 기체가 있으면 그것만, 없으면 모두 고른다", () => {
    expect(pickInRect(ents, { x0: 30, y0: 30, x1: 0, y1: 0 })).toEqual(["uav-001", "uav-002"]);
    expect(pickInRect(ents, { x0: 250, y0: 250, x1: 350, y1: 350 })).toEqual(["gcs-01"]);
    expect(pickInRect(ents, { x0: 14, y0: 14, x1: 16, y1: 16 })).toEqual(["tgt-001"]);
    expect(pickInRect(ents, { x0: 500, y0: 500, x1: 600, y1: 600 })).toEqual([]);
  });

  it("replace·add·toggle 결합", () => {
    const prev = ["a-1", "b-1"];
    expect(applySelection(prev, ["c-1", "c-1"], "replace")).toEqual(["c-1"]);
    expect(applySelection(prev, ["b-1", "c-1"], "add")).toEqual(["a-1", "b-1", "c-1"]);
    expect(applySelection(prev, ["b-1", "c-1"], "toggle")).toEqual(["a-1", "c-1"]);
    expect(applySelection(prev, [], "replace")).toEqual([]);
    expect(applySelection(prev, [], "add")).toEqual(prev);
  });

  it("사라진 엔티티를 선택에서 뺀다", () => {
    const sel = ["a-1", "b-1"];
    expect(pruneSelection(sel, new Set(["a-1", "b-1", "c-1"]))).toBe(sel);
    expect(pruneSelection(sel, new Set(["b-1"]))).toEqual(["b-1"]);
  });

  it("TC-UI-090 미사일 클릭 선택·추적/1인칭 시점 허용(짐벌 제외), C2 통제 대상 제외 유지 (IMP-UI-097)", () => {
    const m = s("wpn-uav-001-01", 50, 50, EntityKind.MISSILE, Side.BLUE, true);
    const deadM = s("wpn-uav-001-02", 52, 52, EntityKind.MISSILE, Side.BLUE, false);
    const list = [...ents, m, deadM];
    // 비행 중 미사일은 클릭 선택 가능
    expect(pickAt(list, 51, 51)).toBe("wpn-uav-001-01");
    // C2 명령 통제 대상(isControllable)에서는 계속 제외
    expect(isControllable(m)).toBe(false);
    expect(isControllable({ kind: EntityKind.MISSILE, side: Side.RED })).toBe(false);
    // 박스 안에 UAV와 미사일이 함께 있으면 통제 가능한 UAV만 우선 선택
    expect(pickInRect([s("uav-001", 48, 48), m], { x0: 40, y0: 40, x1: 60, y1: 60 })).toEqual(["uav-001"]);
    // 박스 안에 미사일만 있으면 선택 가능
    expect(pickInRect([m], { x0: 40, y0: 40, x1: 60, y1: 60 })).toEqual(["wpn-uav-001-01"]);
    // 미사일은 chase·fpv만 허용, gimbal 제외
    expect(cameraModesFor(EntityKind.MISSILE)).toEqual(["chase", "fpv"]);
    expect(cameraModesFor(EntityKind.UAV)).toEqual(["chase", "fpv", "gimbal"]);
    expect(cameraModesFor(EntityKind.GROUND_TARGET)).toEqual([]);
  });
});

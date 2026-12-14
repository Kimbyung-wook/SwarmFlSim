// TC-UI-092: ui/src/shared/ 공용 유틸 단위 검증 (IMP-UI-099, OPN-032)
import { describe, expect, it } from "vitest";
import {
  BRIDGE_DEFAULT_URL,
  CLASS_LABELS,
  ENTITY_ID_RE,
  ENTITY_KIND_LABELS,
  SCENARIO_ENTITY_ID_MAX_LEN,
  SIDE_COLORS,
  SIDE_LABELS,
  defaultBridgeUrl,
  entityClassFromName,
  fmtBytes,
  fmtElapsed,
  fmtLatLon,
  fmtMs,
  fmtPct,
  fmtRate,
  fmtSimTime,
  fmtUtc,
  isAirborneKindName,
  isValidEntityId,
  parseBridgeUrl,
  stringifyJson,
} from "./index";

describe("TC-UI-092 ui/src/shared 공용 유틸 (OPN-032)", () => {
  it("format.ts: 시간·좌표·수치·JSON 직렬화가 일관되게 동작한다", () => {
    expect(fmtSimTime(0)).toBe("00:00.000");
    expect(fmtSimTime(65_500_000n)).toBe("01:05.500");
    expect(fmtElapsed(3_661_200_000n)).toBe("01:01:01.2");
    expect(fmtUtc(0n, 1_000_000n)).toBeNull();
    expect(fmtUtc(1_767_225_600_000_000n, 5_000_000n)).toBe("00:00:05Z");
    expect(fmtLatLon(37.5, 128.45)).toBe("37.5000°, 128.4500°");
    expect(fmtLatLon(37.5, 128.45, 1000.4)).toBe("37.5000°, 128.4500° (1000 m)");
    expect(fmtRate(0)).toBe("0");
    expect(fmtRate(3.46)).toBe("3.5");
    expect(fmtRate(1250)).toBe("1,250");
    expect(fmtBytes(512)).toBe("512 B");
    expect(fmtBytes(2048)).toBe("2.0 KiB");
    expect(fmtBytes(2 * 1024 * 1024)).toBe("2.00 MiB");
    expect(fmtMs(0)).toBe("–");
    expect(fmtMs(4_500)).toBe("4.50");
    expect(fmtMs(45_000)).toBe("45.0");
    expect(fmtPct(0)).toBe("0%");
    expect(fmtPct(0.0005)).toBe("<0.1%");
    expect(fmtPct(0.125)).toBe("12.5%");
    expect(stringifyJson({ frame: 42n })).toContain('"42"');
  });

  it("bridgeUrl.ts: ?bridge=, ?url=, 환경변수, 호스트명 우선순위와 엔티티 ID 검증", () => {
    expect(defaultBridgeUrl(undefined)).toBe(BRIDGE_DEFAULT_URL);
    expect(defaultBridgeUrl("10.0.0.5")).toBe("ws://10.0.0.5:8765/bus");
    expect(parseBridgeUrl("?bridge=ws://a:9000/bus&url=ws://b:9000/bus")).toBe("ws://a:9000/bus");
    expect(parseBridgeUrl("?url=ws://b:9000/bus")).toBe("ws://b:9000/bus");
    expect(parseBridgeUrl("", { VITE_BRIDGE_URL: "ws://env:8765/bus" }, "host")).toBe("ws://env:8765/bus");
    expect(parseBridgeUrl("", {}, "sim.local")).toBe("ws://sim.local:8765/bus");

    expect(ENTITY_ID_RE.test("uav-001")).toBe(true);
    expect(isValidEntityId("gcs-01")).toBe(true);
    expect(isValidEntityId("UAV-001")).toBe(false);
    expect(isValidEntityId("uav001")).toBe(false);
    expect(isValidEntityId("uav-" + "a".repeat(22), SCENARIO_ENTITY_ID_MAX_LEN)).toBe(false);
    expect(isValidEntityId("uav-" + "a".repeat(21), SCENARIO_ENTITY_ID_MAX_LEN)).toBe(true);
  });

  it("entityLabels.ts: 엔티티 종류·진영 라벨과 공중/지상 분류가 정확하다", () => {
    expect(ENTITY_KIND_LABELS.uav).toBe("UAV");
    expect(ENTITY_KIND_LABELS.ground_target).toBe("지상표적");
    expect(SIDE_LABELS.blue).toBe("청군");
    expect(SIDE_LABELS.red).toBe("적군");
    expect(SIDE_COLORS.blue).toBe("#38bdf8");
    expect(CLASS_LABELS.air).toBe("비행체");
    expect(isAirborneKindName("uav")).toBe(true);
    expect(isAirborneKindName("fpv")).toBe(true);
    expect(isAirborneKindName("gcs")).toBe(false);
    expect(entityClassFromName("air_target")).toBe("air");
    expect(entityClassFromName("jammer_site")).toBe("ground");
    expect(entityClassFromName("other")).toBe("unknown");
  });
});

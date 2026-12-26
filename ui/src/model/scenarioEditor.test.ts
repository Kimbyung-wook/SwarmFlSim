// TC-UI-093: GUI 시나리오 편집기 모델 검증 (IMP-UI-100, REQ-CFG-001, DEC-050, DEC-138)
import { describe, expect, it } from "vitest";
import {
  addEntity,
  addPayload,
  createDefaultScenario,
  createEntity,
  createPayload,
  duplicateEntity,
  parseScenarioJson,
  removeEntity,
  removePayload,
  serializeScenarioJson,
  toggleDeployedAutonomy,
  updateEntity,
  updatePayload,
  validateScenario,
} from "./scenarioEditor";

describe("TC-UI-093 scenarioEditor 모델 CRUD·검증·JSON 왕복", () => {
  it("기본 시나리오는 오류·경고 없이 유효하다", () => {
    const doc = createDefaultScenario();
    expect(doc.schema_version).toBe("0.1");
    expect(doc.entities.length).toBeGreaterThanOrEqual(2);
    expect(validateScenario(doc)).toEqual([]);
  });

  it("엔티티 추가·복제·편집·삭제가 정상 동작한다", () => {
    let doc = createDefaultScenario();
    const tgt = createEntity(doc, "ground_target", { lat_deg: 37.55, lon_deg: 128.5, alt_m: 0 });
    doc = addEntity(doc, tgt);
    expect(doc.entities.map((e) => e.id)).toContain("tgt-001");

    doc = duplicateEntity(doc, 1); // uav-001 복제 → uav-002
    expect(doc.entities.map((e) => e.id)).toContain("uav-002");

    doc = updateEntity(doc, 2, (e) => ({
      ...e,
      dynamics: "dof6",
      airframe: "aerosonde",
      autonomy: { ma_plugin: "formation", fa_plugin: "dof6_3loop" },
    }));
    expect(doc.entities[2].dynamics).toBe("dof6");
    expect(doc.entities[2].autonomy?.fa_plugin).toBe("dof6_3loop");

    doc = removeEntity(doc, 2);
    expect(doc.entities.map((e) => e.id)).not.toContain("uav-002");
    expect(validateScenario(doc).filter((i) => i.severity === "error")).toEqual([]);
  });

  it("페이로드 CRUD 및 FPV deployed_autonomy 토글·비-FPV 오류 검출(DEC-138)", () => {
    let doc = createDefaultScenario();
    doc = updateEntity(doc, 1, (e) => addPayload(e, createPayload(e.payloads ?? [], "fpv")));
    const uav = doc.entities[1];
    expect(uav.payloads?.length).toBe(2);
    expect(uav.payloads?.[1].type).toBe("fpv");
    expect(uav.payloads?.[1].count).toBe(2);

    // FPV에 deployed_autonomy 활성화 → 유효
    doc = updateEntity(doc, 1, (e) => updatePayload(e, 1, (p) => toggleDeployedAutonomy(p, true)));
    expect(doc.entities[1].payloads?.[1].deployed_autonomy?.ma_plugin).toBe("fpv_terminal");
    expect(validateScenario(doc).filter((i) => i.severity === "error")).toEqual([]);

    // 비-FPV(camera)에 deployed_autonomy 강제 설정 → 오류
    const invalidDoc = updateEntity(doc, 1, (e) =>
      updatePayload(e, 0, (p) => ({ ...p, deployed_autonomy: { ma_plugin: "fpv_terminal" } })),
    );
    const errs = validateScenario(invalidDoc).filter((i) => i.severity === "error");
    expect(errs.some((e) => e.path.includes("deployed_autonomy") && e.message.includes("fpv"))).toBe(true);

    // 삭제
    doc = updateEntity(doc, 1, (e) => removePayload(e, 1));
    expect(doc.entities[1].payloads?.length).toBe(1);
  });

  it("ID 중복, 25자(32자 예약 슬롯) 길이 초과(DEC-050), realtime 배속 오류, scripted 경로 누락을 검증한다", () => {
    let doc = createDefaultScenario();
    doc = {
      ...doc,
      run: { ...doc.run, mode: "realtime", rate: 5 },
    };
    // 중복 ID + 26자 초과 ID + scripted 경로 누락
    doc = addEntity(doc, {
      id: "uav-001",
      kind: "uav",
      side: "blue",
      dynamics: "dof3",
      initial: { position: { lat_deg: 37.5, lon_deg: 128.45, alt_m: 1000 } },
    });
    doc = addEntity(doc, {
      id: "uav-abcdefghijklmnopqrstuv", // 26자 (> 25)
      kind: "air_target",
      side: "red",
      dynamics: "scripted",
      initial: { position: { lat_deg: 37.5, lon_deg: 128.45, alt_m: 1200 } },
    });

    const errs = validateScenario(doc).filter((i) => i.severity === "error");
    expect(errs.some((e) => e.path === "run.rate")).toBe(true);
    expect(errs.some((e) => e.message.includes("중복된 엔티티 ID"))).toBe(true);
    expect(errs.some((e) => e.message.includes("25자를 초과"))).toBe(true);
    expect(errs.some((e) => e.path.endsWith(".script_path"))).toBe(true);
  });

  it("JSON 직렬화·역직렬화 왕복이 보존되며 free_run 표기도 freerun으로 정규화한다", () => {
    let doc = createDefaultScenario();
    doc = updateEntity(doc, 1, (e) => addPayload(e, toggleDeployedAutonomy(createPayload(e.payloads ?? [], "fpv"), true)));
    const json = serializeScenarioJson(doc);
    const parsed = parseScenarioJson(json);
    expect(parsed.ok).toBe(true);
    if (parsed.ok) {
      expect(parsed.doc.name).toBe(doc.name);
      expect(parsed.doc.entities.length).toBe(doc.entities.length);
      expect(parsed.doc.entities[1].payloads?.[1].deployed_autonomy?.ma_plugin).toBe("fpv_terminal");
      expect(validateScenario(parsed.doc)).toEqual([]);
    }

    const legacyModeJson = json.replace('"lockstep"', '"free_run"');
    const parsedLegacy = parseScenarioJson(legacyModeJson);
    expect(parsedLegacy.ok).toBe(true);
    if (parsedLegacy.ok) {
      expect(parsedLegacy.doc.run.mode).toBe("freerun");
    }

    expect(parseScenarioJson("{bad json").ok).toBe(false);
    expect(parseScenarioJson(JSON.stringify({ schema_version: "9.9" })).ok).toBe(false);
  });
});

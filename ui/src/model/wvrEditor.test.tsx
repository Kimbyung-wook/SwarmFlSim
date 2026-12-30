// TC-UI-103: UI 5-DoF 다기종 · bfm_rule/bfm_rl(2:2/4:4 MAPPO) · gun_20mm 시연·편집기·ParamPanel 검증 (IMP-UI-106)
import { create } from "@bufbuild/protobuf";
import { ValueSchema } from "@bufbuild/protobuf/wkt";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ParamPanel } from "../components/ParamPanel";
import { ScenarioEditorPanel } from "../components/ScenarioEditorPanel";
import { DynamicsKind, ParamLayer, ParamSpecSchema } from "../gen/swarm/v1/entity_pb";
import { EntityParamsSchema, ParamOwner } from "../gen/swarm/v1/sim_pb";
import { MA_PARAM_LABELS, ParamStore, effectiveChoices } from "./params";
import {
  AIRFRAME_PRESETS,
  BFM_CIRCLES,
  BFM_POLICY_ALGOS,
  BFM_WEZ_PRESETS,
  DYNAMICS_KINDS,
  FA_PLUGINS,
  MA_PLUGINS,
  PAYLOAD_TYPES,
  PAYLOAD_TYPE_LABELS,
  applyMaPluginPreset,
  createDefaultScenario,
  createPayload,
  createWvrF162v2MappoDemo,
  createWvrHeteroDemo,
  isWeaponPayloadType,
  scenarioDocToProto,
  scenarioProtoToDoc,
  validateScenario,
} from "./scenarioEditor";

describe("TC-UI-103 UI 5-DoF 다기종 · BFM/MAPPO · gun_20mm", () => {
  it("편집기 카탈로그에 dof5·f16/fa18/f15/red_degraded·dof5_f16·bfm_rule/bfm_rl·gun_20mm이 포함된다", () => {
    expect(DYNAMICS_KINDS).toContain("dof5");
    for (const af of ["f16", "fa18", "f15", "red_degraded"]) {
      expect(AIRFRAME_PRESETS).toContain(af);
    }
    expect(FA_PLUGINS).toContain("dof5_f16");
    expect(MA_PLUGINS).toContain("bfm_rule");
    expect(MA_PLUGINS).toContain("bfm_rl");
    expect(PAYLOAD_TYPES).toContain("gun_20mm");
    expect(PAYLOAD_TYPE_LABELS.gun_20mm).toBe("M61A1 20mm 기관포");
    expect(isWeaponPayloadType("gun_20mm")).toBe(true);

    const gun = createPayload([], "gun_20mm");
    expect(gun).toEqual({ id: "gun0", type: "gun_20mm", profile: "m61a1", count: 511 });
  });

  it("bfm_rule/bfm_rl 프리셋 적용 및 잘못된 파라미터·dof5 기체/FA 경고 검증", () => {
    const base = createDefaultScenario();
    const uav = base.entities[1];

    const rule = applyMaPluginPreset({ ...uav, dynamics: "dof5", airframe: "f16", autonomy: { fa_plugin: "dof5_f16" } }, "bfm_rule");
    expect(rule.autonomy?.ma_params?.preferred_circle).toBe("two_circle");
    expect(rule.autonomy?.ma_params?.wez_preset).toBe("jang_2012");
    expect(validateScenario({ ...base, entities: [base.entities[0], rule] })).toHaveLength(0);

    const rl = applyMaPluginPreset({ ...uav, dynamics: "dof5", airframe: "red_degraded", autonomy: { fa_plugin: "dof5_f16" } }, "bfm_rl");
    expect(rl.autonomy?.ma_params?.policy_algo).toBe("mappo_2v2");
    expect(validateScenario({ ...base, entities: [base.entities[0], rl] })).toHaveLength(0);

    const bad = validateScenario({
      ...base,
      entities: [
        base.entities[0],
        {
          ...uav,
          dynamics: "dof5",
          airframe: "skywalker_x8",
          autonomy: { ma_plugin: "bfm_rule", fa_plugin: "dof6_pid", ma_params: { preferred_circle: "spiral", wez_preset: "bad" } },
        },
        {
          ...uav,
          id: "uav-002",
          dynamics: "dof5",
          airframe: "f15",
          autonomy: { ma_plugin: "bfm_rl", fa_plugin: "dof5_f16", ma_params: { policy_algo: "dqn" } },
        },
      ],
    });
    expect(bad.some((i) => i.severity === "error" && i.path.endsWith("preferred_circle"))).toBe(true);
    expect(bad.some((i) => i.severity === "error" && i.path.endsWith("wez_preset"))).toBe(true);
    expect(bad.some((i) => i.severity === "error" && i.path.endsWith("policy_algo"))).toBe(true);
    expect(bad.some((i) => i.severity === "warning" && i.path.endsWith(".airframe"))).toBe(true);
    expect(bad.some((i) => i.severity === "warning" && i.path.endsWith(".fa_plugin"))).toBe(true);
  });

  it("원클릭 WVR 데모 2종 검증 통과 및 DYNAMICS_KIND_DOF5 proto 왕복 보존", () => {
    const mappo = createWvrF162v2MappoDemo();
    expect(mappo.name).toBe("wvr-f16-2v2-mappo-demo");
    expect(validateScenario(mappo).filter((i) => i.severity === "error")).toHaveLength(0);
    expect(mappo.entities).toHaveLength(5);
    const mappoProto = scenarioDocToProto(mappo);
    expect(mappoProto.entities[1].dynamics).toBe(DynamicsKind.DOF5);
    const mappoBack = scenarioProtoToDoc(mappoProto);
    expect(mappoBack.entities[1].dynamics).toBe("dof5");
    expect(mappoBack.entities[1].airframe).toBe("f16");
    expect(mappoBack.entities[1].autonomy?.ma_plugin).toBe("bfm_rl");
    expect(mappoBack.entities[1].autonomy?.ma_params?.policy_algo).toBe("mappo_2v2");
    expect(mappoBack.entities[1].payloads?.[1]).toEqual({ id: "gun0", type: "gun_20mm", profile: "m61a1", count: 511 });

    const hetero = createWvrHeteroDemo();
    expect(hetero.name).toBe("wvr-hetero-f16-fa18-f15-demo");
    expect(validateScenario(hetero).filter((i) => i.severity === "error")).toHaveLength(0);
    expect(hetero.entities.map((e) => e.airframe).filter(Boolean)).toEqual(["f16", "fa18", "f15", "fa18"]);
    const heteroBack = scenarioProtoToDoc(scenarioDocToProto(hetero));
    expect(heteroBack.entities[3].airframe).toBe("f15");
    expect(heteroBack.entities[3].autonomy?.ma_params?.preferred_circle).toBe("vertical");
  });

  it("ScenarioEditorPanel 원클릭 WVR 버튼 및 ParamPanel BFM 드롭다운·한글 라벨 렌더링", () => {
    const edHtml = renderToStaticMarkup(
      <ScenarioEditorPanel doc={createWvrF162v2MappoDemo()} selectedIdx={1} onChange={() => {}} mapPoint={null} onClose={() => {}} />,
    );
    expect(edHtml).toContain("2:2 F-16 MAPPO WVR");
    expect(edHtml).toContain("2:2 다기종 F-16/F/A-18/F-15");
    expect(edHtml).toContain("M61A1 20mm 기관포");
    expect(edHtml).toContain("정책 알고리즘 (policy_algo)");

    const ruleHtml = renderToStaticMarkup(
      <ScenarioEditorPanel doc={createWvrHeteroDemo()} selectedIdx={2} onChange={() => {}} mapPoint={null} onClose={() => {}} />,
    );
    expect(ruleHtml).toContain("선호 선회 (preferred_circle)");
    expect(ruleHtml).toContain("WEZ 프리셋 (wez_preset)");

    const algoSpec = create(ParamSpecSchema, {
      name: "policy_algo",
      layer: ParamLayer.DECISION,
      defaultValue: create(ValueSchema, { kind: { case: "stringValue", value: "mappo_2v2" } }),
      runtime: true,
    });
    const circleSpec = create(ParamSpecSchema, {
      name: "preferred_circle",
      layer: ParamLayer.BEHAVIOR,
      defaultValue: create(ValueSchema, { kind: { case: "stringValue", value: "two_circle" } }),
      runtime: true,
    });
    const wezSpec = create(ParamSpecSchema, {
      name: "wez_preset",
      layer: ParamLayer.DECISION,
      defaultValue: create(ValueSchema, { kind: { case: "stringValue", value: "jang_2012" } }),
      runtime: true,
    });
    expect(effectiveChoices(algoSpec)).toEqual([...BFM_POLICY_ALGOS]);
    expect(effectiveChoices(circleSpec)).toEqual([...BFM_CIRCLES]);
    expect(effectiveChoices(wezSpec)).toEqual([...BFM_WEZ_PRESETS]);
    expect(MA_PARAM_LABELS.policy_algo).toContain("BFM RL");
    expect(MA_PARAM_LABELS.preferred_circle).toContain("BFM 선호 선회");

    const store = new ParamStore();
    store.onParams(
      create(EntityParamsSchema, {
        entityId: "blue-1",
        owner: ParamOwner.MA,
        plugin: "bfm_rl",
        specs: [algoSpec, circleSpec, wezSpec],
        values: { policy_algo: "mappo_4v4", preferred_circle: "vertical", wez_preset: "darpa_adt" },
      }),
    );
    const paramHtml = renderToStaticMarkup(<ParamPanel store={store} version={store.version} ids={["blue-1"]} disabledReason={null} onSet={() => {}} />);
    expect(paramHtml).toContain('<option value="mappo_4v4" selected="">mappo_4v4</option>');
    expect(paramHtml).toContain('<option value="vertical" selected="">vertical</option>');
    expect(paramHtml).toContain('<option value="darpa_adt" selected="">darpa_adt</option>');
  });
});

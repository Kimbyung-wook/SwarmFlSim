// TC-UI-095 ~ TC-UI-101: Wave 2B 통합 검증 — RBAC, 편집기 고도화, Proto 왕복, UI 편의기능 3종 (OPN-032, DEC-020, DEC-136, docs/63, docs/64)
import { create, toBinary } from "@bufbuild/protobuf";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { buildAircraftTriangles, entityHeadingPitchRoll, proceduralAircraftGltfUri } from "../cesium/aircraftModel";
import { ApprovalPanel } from "../components/ApprovalPanel";
import { CommandPanel } from "../components/CommandPanel";
import { CriteriaPanel } from "../components/CriteriaPanel";
import { FaultPanel } from "../components/FaultPanel";
import { ParamPanel } from "../components/ParamPanel";
import { ScenarioEditorPanel } from "../components/ScenarioEditorPanel";
import { Toolbar } from "../components/Toolbar";
import { encodeBase64, normalizeBridgeRole, ROLE_PERMISSIONS } from "../data/bridgeFrame";
import { BridgeTransport, type WebSocketLike } from "../data/bridgeTransport";
import { BusSource, KEY_SIM_AGENT_STATE, KEY_SIM_SCENARIO, bridgeRoleFor } from "../data/busSource";
import { parseSourceConfig, withRole } from "../data/sourceConfig";
import { CommandState } from "../gen/swarm/v1/common_pb";
import { ParamLayer, ParamSpecSchema, Side } from "../gen/swarm/v1/entity_pb";
import { LinkEnvelopeSchema } from "../gen/swarm/v1/link_pb";
import { PlanModificationRequestSchema, PlanModificationStatusSchema } from "../gen/swarm/v1/mp_pb";
import {
  AgentStateSnapshotSchema,
  EntityParamsSchema,
  FaultKind,
  ParamOwner,
  RunMode,
  ScenarioSchema,
  SimCommandSchema,
  SimRunState,
  SimStatusSchema,
} from "../gen/swarm/v1/sim_pb";
import { TurnDirection } from "../gen/swarm/v1/vi_pb";
import { ValueSchema } from "@bufbuild/protobuf/wkt";
import { C2Commander } from "./commands";
import { racetrackDraftOverlay } from "./missionOverlay";
import { ParamStore, effectiveChoices } from "./params";
import { anchorsFromRacetrack, racetrackFromAnchors } from "./racetrack";
import {
  addEditorPolygon,
  addEntity,
  addJamCircle,
  appendWaypointToEntity,
  applyMaPluginPreset,
  createDefaultScenario,
  createEntity,
  editorPreviewOverlay,
  moveEntityTo,
  popWaypointFromEntity,
  scenarioDocToProto,
  scenarioProtoToDoc,
  toggleDeployedAutonomy,
  validateScenario,
} from "./scenarioEditor";

class FakeSocket implements WebSocketLike {
  binaryType = "arraybuffer";
  readyState = 1;
  sent: (string | Uint8Array)[] = [];
  onopen: ((ev: unknown) => void) | null = null;
  onmessage: ((ev: { data: unknown }) => void) | null = null;
  onclose: ((ev: { code: number; reason: string }) => void) | null = null;
  onerror: ((ev: unknown) => void) | null = null;
  send(d: string | Uint8Array) {
    this.sent.push(d);
  }
  close() {}
  json() {
    return this.sent.filter((s): s is string => typeof s === "string").map((s) => JSON.parse(s));
  }
}

afterEach(() => vi.useRealTimers());

describe("TC-UI-095 RBAC 설정 파싱 · BridgeTransport welcome/get/forbidden · BusSource 가드", () => {
  it("parseSourceConfig: ?role=·?operator= 파싱, control→admin 정규화, ?gcs= 공백 시 observer 강등", () => {
    const a = parseSourceConfig("?source=bus&gcs=gcs-01&role=operator&operator=op-alpha");
    expect(a.role).toBe("operator");
    expect(a.operator).toBe("op-alpha");

    const b = parseSourceConfig("?gcs=gcs-01&role=control");
    expect(b.role).toBe("admin");

    const c = parseSourceConfig("?gcs=&role=admin&operator=op-beta");
    expect(c.gcs).toBeNull();
    expect(c.role).toBe("observer");
    expect(c.operator).toBe("op-beta");

    const d = parseSourceConfig("?gcs=gcs-01");
    expect(d.role).toBe("admin"); // 하위 호환

    expect(normalizeBridgeRole("control")).toBe("admin");
    expect(normalizeBridgeRole("approver")).toBe("approver");
    expect(normalizeBridgeRole("invalid")).toBeNull();
    expect(bridgeRoleFor(null, "admin")).toBe("observer");
    expect(bridgeRoleFor("gcs-01", "approver")).toBe("approver");
    expect(withRole("?source=bus&gcs=gcs-01", "approver")).toContain("role=approver");
  });

  it("BridgeTransport: hello(role,operator) → welcome(permissions) · get/get_reply · forbidden 오류", async () => {
    let ws!: FakeSocket;
    let welcomeRole = "";
    const errors: { code: string; role?: string; key?: string }[] = [];
    const t = new BridgeTransport({
      url: "ws://localhost:8765/bus",
      client: "ui-1",
      role: "operator",
      operator: "op-alpha",
      gcs: "gcs-01",
      socketFactory: () => {
        ws = new FakeSocket();
        return ws;
      },
      onWelcome: (w) => {
        welcomeRole = w.role;
      },
      onError: (code, _msg, detail) => {
        errors.push({ code, role: detail?.role, key: detail?.key });
      },
    });
    const openP = t.open();
    ws.onopen?.({});
    expect(ws.json()[0]).toEqual({
      op: "hello",
      client: "ui-1",
      role: "operator",
      gcs: "gcs-01",
      operator: "op-alpha",
    });

    ws.onmessage?.({
      data: JSON.stringify({
        op: "welcome",
        protocol: 1,
        contract: "0.29.0",
        role: "operator",
        operator: "op-alpha",
        permissions: ROLE_PERMISSIONS.operator,
      }),
    });
    await openP;
    expect(welcomeRole).toBe("operator");
    expect(t.effectiveRole).toBe("operator");
    expect(t.permissions.has("sim_run")).toBe(true);
    expect(t.permissions.has("sim_load")).toBe(false);

    // get / get_reply 왕복 (sim/ctrl/scenario)
    const sc = scenarioDocToProto(createDefaultScenario());
    const scB64 = encodeBase64(toBinary(ScenarioSchema, sc));
    const src = new BusSource(t, { gcs: "gcs-01", role: "operator" });
    const getP = src.queryScenario(1000);
    const getReq = ws.json().find((m) => m.op === "get");
    expect(getReq.key).toBe(KEY_SIM_SCENARIO);
    ws.onmessage?.({
      data: JSON.stringify({
        op: "get_reply",
        type: "get_reply",
        id: getReq.id,
        key: KEY_SIM_SCENARIO,
        samples: [{ key: KEY_SIM_SCENARIO, encoding: "application/protobuf;swarm.v1.Scenario", payload_b64: scB64 }],
      }),
    });
    const gotSc = await getP;
    expect(gotSc?.name).toBe("custom-scenario");

    // get / get_reply 왕복 (sim/ctrl/agent_state)
    const snap = create(AgentStateSnapshotSchema, { envelopes: [create(LinkEnvelopeSchema, { msgType: "swarm.v1.TaskStatus" })] });
    const snapP = src.queryAgentState(1000);
    const snapReq = ws.json().filter((m) => m.op === "get")[1];
    expect(snapReq.key).toBe(KEY_SIM_AGENT_STATE);
    ws.onmessage?.({
      data: JSON.stringify({
        op: "get_reply",
        id: snapReq.id,
        key: KEY_SIM_AGENT_STATE,
        samples: [{ key: KEY_SIM_AGENT_STATE, encoding: "application/protobuf;swarm.v1.AgentStateSnapshot", payload_b64: encodeBase64(toBinary(AgentStateSnapshotSchema, snap)) }],
      }),
    });
    const gotSnap = await snapP;
    expect(gotSnap?.envelopes).toHaveLength(1);

    // 발행 전 역할 가드
    expect(() => src.send(create(SimCommandSchema, { issuer: "op", cmd: { case: "fault", value: { entityId: "uav-001", fault: FaultKind.KILL } } }))).toThrow(/권한 거부/);
    expect(() => src.send(create(SimCommandSchema, { issuer: "op", cmd: { case: "load", value: { scenario: sc } } }))).toThrow(/권한 거부/);
    const cmdr = new C2Commander("gcs-01", "op");
    expect(() => src.sendC2(cmdr.approval("req-1", true, "uav-001"))).toThrow(/권한 거부/);

    // 허용된 명령은 통과
    src.send(create(SimCommandSchema, { issuer: "op", cmd: { case: "pause", value: {} } }));
    src.sendC2(cmdr.task("hold", ["uav-001"]));

    // 서버 forbidden 오류 수신
    ws.onmessage?.({
      data: JSON.stringify({ op: "error", type: "error", code: "forbidden", role: "operator", key: "sim/ctrl/cmd", msg: "denied" }),
    });
    expect(errors.at(-1)).toEqual({ code: "forbidden", role: "operator", key: "sim/ctrl/cmd" });
  });
});

describe("TC-UI-096 역할별 UI 패널 게이트", () => {
  it("Toolbar·CommandPanel·ApprovalPanel·ParamPanel·FaultPanel·ScenarioEditorPanel이 역할별로 활성/비활성화된다", () => {
    const status = create(SimStatusSchema, { state: SimRunState.PAUSED, mode: RunMode.LOCKSTEP, rateTarget: 1 });
    const tbOp = renderToStaticMarkup(
      <Toolbar
        source="bus" onSource={() => {}} conn={null} gcs="gcs-01" role="operator" operator="op-1"
        status={status} simTimeUs={0n} frame={0n} entityCount={1} mapStatus={null} viewMode="3d"
        onViewMode={() => {}} onStart={() => {}} onPause={() => {}} onResume={() => {}}
        onStep={() => {}} onReset={() => {}} onRate={() => {}} onFit={() => {}}
      />,
    );
    expect(tbOp).toContain("역할: operator | op-1");
    expect(tbOp).toMatch(/<button[^>]*title="권한 필요: admin"[^>]*>리셋<\/button>/);
    expect(tbOp).toMatch(/<button[^>]*disabled=""[^>]*title="권한 필요: admin"/);

    const tbAppr = renderToStaticMarkup(
      <Toolbar
        source="bus" onSource={() => {}} conn={null} gcs="gcs-01" role="approver"
        status={status} simTimeUs={0n} frame={0n} entityCount={1} mapStatus={null} viewMode="3d"
        onViewMode={() => {}} onStart={() => {}} onPause={() => {}} onResume={() => {}}
        onStep={() => {}} onReset={() => {}} onRate={() => {}} onFit={() => {}}
      />,
    );
    expect(tbAppr).toContain("역할: approver");
    expect(tbAppr).toContain("권한 필요: operator 이상");

    const apprHtml = renderToStaticMarkup(
      <ApprovalPanel
        pending={[{ requestId: "r1", taskId: "t1", requester: "uav-001", targetId: "tgt-1", description: "strike", requestedUs: 0n, decision: null, outcome: "", outcomeState: CommandState.UNSPECIFIED, late: [] }]}
        recent={[]}
        remainingS={() => 30}
        disabledReason={null}
        onAnswer={() => {}}
      />,
    );
    expect(apprHtml).not.toContain('disabled=""');

    const cmdDisabled = renderToStaticMarkup(
      <CommandPanel
        targets={["uav-001"]} disabledReason="권한 필요: operator 이상" groups={[]} tasks={[]} rx={[]}
        onHold={() => {}} onRtb={() => {}} onFormation={() => {}} onAssignGroup={() => {}} onRecallGroup={() => {}} onEditRoute={() => {}}
      />,
    );
    expect(cmdDisabled).toContain("권한 필요: operator 이상");

    const faultDisabled = renderToStaticMarkup(
      <FaultPanel ids={["uav-001"]} disabledReason="권한 필요: admin" active={[]} onInject={() => {}} onClear={() => {}} />,
    );
    expect(faultDisabled).toContain("권한 필요: admin");

    const edDisabled = renderToStaticMarkup(
      <ScenarioEditorPanel
        doc={createDefaultScenario()} onChange={() => {}} mapPoint={null}
        onLiveApply={() => {}} liveApplyDisabledReason="라이브 적용은 admin 역할만 가능"
        onClose={() => {}}
      />,
    );
    expect(edDisabled).toContain("라이브 적용은 admin 역할만 가능");
    expect(edDisabled).toContain("시나리오 편집기 (0.29.0)");
  });
});

describe("TC-UI-097 신규 MA 4종 프리셋 및 검증 (DEC-136)", () => {
  it("cbba_strike·hybrid_flocking·olfati_flocking·acs_flocking 프리셋 적용 및 범위 오류·경고 검출", () => {
    const base = createDefaultScenario();
    const uav = base.entities[1];

    const cbba = applyMaPluginPreset(uav, "cbba_strike");
    expect(cbba.autonomy?.ma_params?.max_bundle).toBe(3);
    expect(cbba.autonomy?.ma_params?.discount).toBe(0.99);
    const badCbba = validateScenario({
      ...base,
      entities: [base.entities[0], { ...cbba, autonomy: { ma_plugin: "cbba_strike", ma_params: { max_bundle: 99, discount: 0.2, cbba_hz: 0 } } }],
    });
    expect(badCbba.filter((i) => i.severity === "error").length).toBeGreaterThanOrEqual(3);

    const acs = applyMaPluginPreset(uav, "acs_flocking");
    expect(acs.autonomy?.ma_params?.cs_beta).toBe(0.35);
    const warnAcs = validateScenario({
      ...base,
      entities: [base.entities[0], { ...acs, autonomy: { ma_plugin: "acs_flocking", ma_params: { ca_mode: "invalid", vfg_mode: "bad", cs_beta: 0.8 } } }],
    });
    expect(warnAcs.some((i) => i.severity === "error" && i.path.endsWith("ca_mode"))).toBe(true);
    expect(warnAcs.some((i) => i.severity === "error" && i.path.endsWith("vfg_mode"))).toBe(true);
    expect(warnAcs.some((i) => i.severity === "warning" && i.path.endsWith("cs_beta"))).toBe(true);

    // DEC-136: 50대+ 군집 MA & peer_broadcast_hz > 1.0 경고
    const many = [base.entities[0]];
    for (let i = 1; i <= 50; i++) {
      many.push({
        ...uav,
        id: `uav-${String(i).padStart(3, "0")}`,
        autonomy: { ma_plugin: "hybrid_flocking", ma_params: { ca_mode: "apf", vfg_mode: "auto", peer_broadcast_hz: 2.0 } },
      });
    }
    const issues50 = validateScenario({ ...base, entities: many });
    expect(issues50.some((i) => i.severity === "warning" && i.message.includes("DEC-136"))).toBe(true);
  });
});

describe("TC-UI-098 Proto 왕복 변환 (scenarioDocToProto ↔ scenarioProtoToDoc)", () => {
  it("엔티티·deployed_autonomy·ma_params·script_path·mission_plan·engagement_criteria 손실 없이 왕복한다", () => {
    let doc = createDefaultScenario();
    doc.entities[1] = applyMaPluginPreset(doc.entities[1], "hybrid_flocking");
    doc.entities[1].payloads = [
      toggleDeployedAutonomy({ id: "sta0", type: "fpv", count: 2 }, true),
    ];
    const air = createEntity(doc, "air_target", { lat_deg: 37.6, lon_deg: 128.5, alt_m: 1200 });
    doc = addEntity(doc, air);
    doc = addEditorPolygon(doc, "no_strike", [
      { lat_deg: 37.4, lon_deg: 128.3, alt_m: 0 },
      { lat_deg: 37.41, lon_deg: 128.31, alt_m: 0 },
      { lat_deg: 37.4, lon_deg: 128.32, alt_m: 0 },
    ]);
    doc.mission_plan = { planId: "plan-1", tasks: [] };

    const proto = scenarioDocToProto(doc);
    const back = scenarioProtoToDoc(proto);
    expect(back.name).toBe(doc.name);
    expect(back.entities).toHaveLength(doc.entities.length);
    expect(back.entities[1].autonomy?.ma_plugin).toBe("hybrid_flocking");
    expect(back.entities[1].autonomy?.ma_params?.ca_mode).toBe("apf");
    expect(back.entities[1].payloads?.[0].deployed_autonomy?.ma_plugin).toBe("fpv_terminal");
    expect(back.entities[2].script_path).toHaveLength(2);
    expect(back.engagement_criteria).toBeDefined();
    expect(back.mission_plan).toBeDefined();

    // 계약 0.29.0 mp.proto 신규 메시지 생성 확인
    expect(PlanModificationRequestSchema.typeName).toBe("swarm.v1.PlanModificationRequest");
    expect(PlanModificationStatusSchema.typeName).toBe("swarm.v1.PlanModificationStatus");
  });
});

describe("TC-UI-099 ~ TC-UI-100 EditorMapTool 인터랙션 · 미리보기 · 라이브 적용", () => {
  it("드래그 이동·항로점 추가/삭제·재밍 원·다각형 추가가 문서와 미리보기에 반영된다", () => {
    let doc = createDefaultScenario();
    doc = moveEntityTo(doc, 1, { lat_deg: 37.55, lon_deg: 128.55, alt_m: 1000 });
    expect(doc.entities[1].initial.position.lat_deg).toBe(37.55);

    doc = appendWaypointToEntity(doc, 1, { lat_deg: 37.56, lon_deg: 128.56, alt_m: 1000 });
    doc = appendWaypointToEntity(doc, 1, { lat_deg: 37.57, lon_deg: 128.57, alt_m: 1000 });
    doc = popWaypointFromEntity(doc, 1);
    const tasks = doc.mission_plan?.tasks as { route: { waypoints: unknown[] } }[];
    expect(tasks[0].route.waypoints).toHaveLength(1);

    doc = addJamCircle(doc, { lat_deg: 37.52, lon_deg: 128.52, alt_m: 0 }, 2500);
    doc = addEditorPolygon(doc, "weapons_free", [
      { lat_deg: 37.5, lon_deg: 128.4, alt_m: 0 },
      { lat_deg: 37.51, lon_deg: 128.41, alt_m: 0 },
      { lat_deg: 37.5, lon_deg: 128.42, alt_m: 0 },
    ]);
    expect(validateScenario(doc).filter((i) => i.severity === "error")).toHaveLength(0);
    const ov = editorPreviewOverlay(doc, 1);
    expect(ov.points.some((p) => p.label.startsWith("[편집]"))).toBe(true);
    expect(ov.circles.length).toBeGreaterThanOrEqual(1);
    expect(ov.lines.length).toBeGreaterThanOrEqual(1);
  });

  it("ScenarioEditorPanel 라이브 적용 버튼은 admin + 오류 0건에서만 활성화된다", () => {
    const htmlOk = renderToStaticMarkup(
      <ScenarioEditorPanel
        doc={createDefaultScenario()} onChange={() => {}} mapPoint={null}
        onLiveApply={() => {}} liveApplyDisabledReason={null}
        onLoadRunning={() => {}} loadRunningDisabledReason={null}
        onClose={() => {}}
      />,
    );
    expect(htmlOk).toMatch(/<button type="button" class="primary"[^>]*>라이브 적용 \(LoadScenario\)<\/button>/);
    expect(htmlOk).not.toMatch(/class="primary" disabled=""/);

    const badDoc = { ...createDefaultScenario(), name: "" };
    const htmlErr = renderToStaticMarkup(
      <ScenarioEditorPanel
        doc={badDoc} onChange={() => {}} mapPoint={null}
        onLiveApply={() => {}} liveApplyDisabledReason={null}
        onClose={() => {}}
      />,
    );
    expect(htmlErr).toMatch(/class="primary" disabled=""/);
  });
});

describe("TC-UI-101 UI 편의기능 3종 + 신규 MA 4종 파라미터 편집", () => {
  it("3D 항공기 절차적 glTF 생성 및 자세 변환", () => {
    const verts = buildAircraftTriangles();
    expect(verts.length % 9).toBe(0);
    expect(verts.length / 9).toBeGreaterThanOrEqual(12);
    const uri = proceduralAircraftGltfUri("#38bdf8");
    expect(uri.startsWith("data:model/gltf+json;base64,")).toBe(true);
    const hpr = entityHeadingPitchRoll({ euler: { yaw: 0.5, pitch: 0.1, roll: -0.2 }, heading: 1.2, speed: 25 });
    expect(hpr).toEqual({ heading: 1.2, pitch: 0.1, roll: -0.2 });
  });

  it("레이스트랙 앵커 A/B ↔ (center, legLengthM, axisHeadingDeg) 왕복", () => {
    const center = { latDeg: 37.5, lonDeg: 128.45 };
    const { anchorA, anchorB } = anchorsFromRacetrack(center, 2000, 90);
    const rt = racetrackFromAnchors({ anchorA, anchorB, radiusM: 500, direction: "ccw" });
    expect(rt.center.latDeg).toBeCloseTo(center.latDeg, 5);
    expect(rt.center.lonDeg).toBeCloseTo(center.lonDeg, 5);
    expect(rt.legLengthM).toBeCloseTo(2000, 0);
    expect(rt.axisHeadingDeg).toBeCloseTo(90, 1);
    expect(rt.direction).toBe(TurnDirection.CCW);
    const ov = racetrackDraftOverlay({ anchorA, anchorB, radiusM: 500, direction: "ccw" });
    expect(ov.points.map((p) => p.label)).toEqual(["A", "B"]);
    expect(ov.lines).toHaveLength(1);
  });

  it("CriteriaPanel 다각형 그리기 및 ParamPanel 신규 MA 파라미터 폴백 선택지/DEC-136 경고", () => {
    const critHtml = renderToStaticMarkup(
      <CriteriaPanel
        value={{ hostileSides: [Side.RED], requireApproval: false, weaponsFree: [], noStrike: [] }}
        onChange={() => {}} point={null}
        polygonDraft={{ kind: "no_strike", vertices: [{ latDeg: 37.5, lonDeg: 128.4, altM: 0 }] }}
        onStartPolygon={() => {}} onUndoPolygonVertex={() => {}} onFinishPolygon={() => {}} onCancelPolygon={() => {}}
        dstCount={2} dstLabel="선택한 아군 기체" disabledReason={null} onSend={() => {}}
      />,
    );
    expect(critHtml).toContain("타격 금지 다각형: 1점");
    expect(critHtml).toContain("다각형 그리기");

    const caSpec = create(ParamSpecSchema, { name: "ca_mode", layer: ParamLayer.BEHAVIOR, defaultValue: create(ValueSchema, { kind: { case: "stringValue", value: "apf" } }), runtime: true });
    const vfgSpec = create(ParamSpecSchema, { name: "vfg_mode", layer: ParamLayer.BEHAVIOR, defaultValue: create(ValueSchema, { kind: { case: "stringValue", value: "auto" } }), runtime: true });
    const hzSpec = create(ParamSpecSchema, { name: "peer_broadcast_hz", layer: ParamLayer.BEHAVIOR, defaultValue: create(ValueSchema, { kind: { case: "numberValue", value: 1.0 } }), runtime: true });
    expect(effectiveChoices(caSpec)).toEqual(["none", "apf", "orca", "cbf"]);
    expect(effectiveChoices(vfgSpec)).toEqual(["auto", "straight", "orbit", "racetrack"]);

    const store = new ParamStore();
    store.onParams(
      create(EntityParamsSchema, {
        entityId: "uav-001",
        owner: ParamOwner.MA,
        plugin: "hybrid_flocking",
        specs: [caSpec, vfgSpec, hzSpec],
        values: { ca_mode: "orca", vfg_mode: "orbit", peer_broadcast_hz: 2.0 },
      }),
    );
    const paramHtml = renderToStaticMarkup(<ParamPanel store={store} version={store.version} ids={["uav-001"]} disabledReason={null} onSet={() => {}} />);
    expect(paramHtml).toContain('<option value="orca" selected="">orca</option>');
    expect(paramHtml).toContain('<option value="orbit" selected="">orbit</option>');
    expect(paramHtml).toContain("DEC-136");
  });
});

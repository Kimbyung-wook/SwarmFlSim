// IMP-UI-100, IMP-UI-103: GUI 시나리오 편집기 고도화 모델 — 계약 0.29.0 호환 (REQ-CFG-001, DEC-050, DEC-109, DEC-132, DEC-136, DEC-138, docs/64)
import { create, fromJson, toJson, type JsonObject } from "@bufbuild/protobuf";
import {
  AutonomySpecSchema,
  DynamicsKind,
  EntityKind,
  EntitySpecSchema,
  PayloadSpecSchema,
  Side,
  type AutonomySpec as ProtoAutonomySpec,
  type PayloadSpec as ProtoPayloadSpec,
} from "../gen/swarm/v1/entity_pb";
import { LinkProfileSchema } from "../gen/swarm/v1/link_pb";
import { EngagementCriteriaSchema, MissionPlanSchema } from "../gen/swarm/v1/mp_pb";
import { RunMode, ScenarioSchema, type Scenario } from "../gen/swarm/v1/sim_pb";
import type { GeoPoint } from "./commands";
import type { Overlay } from "./missionOverlay";
import { emptyOverlay } from "./missionOverlay";
import {
  ENTITY_ID_RE,
  SCENARIO_ENTITY_ID_MAX_LEN,
  type ScenarioEntityKind,
  type ScenarioSide,
} from "../shared/index";

export type ScenarioRunMode = "realtime" | "lockstep" | "freerun";
export type ScenarioDynamicsKind = "dof2" | "dof3" | "dof5" | "dof6" | "scripted" | "static";
export type ScenarioPayloadType = "camera" | "jammer" | "aam_short" | "agm_short" | "fpv" | "gun_20mm";

/** 편집기 지도 인터랙션 도구 모드 (docs/64 §2.1) */
export type EditorMapTool =
  | "none"
  | "drag_entity"
  | "add_waypoint"
  | "place_target"
  | "draw_jam_circle"
  | "draw_polygon";

export const EDITOR_MAP_TOOLS: readonly EditorMapTool[] = [
  "none",
  "drag_entity",
  "add_waypoint",
  "place_target",
  "draw_jam_circle",
  "draw_polygon",
];

export const EDITOR_MAP_TOOL_LABELS: Record<EditorMapTool, string> = {
  none: "기본",
  drag_entity: "기체 이동",
  add_waypoint: "항로점 추가",
  place_target: "표적 배치",
  draw_jam_circle: "재밍 원",
  draw_polygon: "다각형 구역",
};

export interface GeodeticSpec {
  lat_deg: number;
  lon_deg: number;
  alt_m?: number;
}

export interface Vec3Spec {
  x: number;
  y: number;
  z: number;
}

export interface AutonomySpec {
  ma_plugin?: string;
  ma_params?: Record<string, unknown>;
  fa_plugin?: string;
  fa_params?: Record<string, unknown>;
}

export interface ScenarioPayloadSpec {
  id: string;
  type: ScenarioPayloadType;
  profile?: string;
  overrides?: Record<string, unknown>;
  count?: number;
  deployed_autonomy?: AutonomySpec;
  deployed_link_profile?: string;
  deployed_dynamics?: ScenarioDynamicsKind;
  deployed_airframe?: string;
  deployed_payloads?: ScenarioPayloadSpec[];
}

export interface ScenarioEntitySpec {
  id: string;
  kind: ScenarioEntityKind;
  side: ScenarioSide;
  dynamics: ScenarioDynamicsKind;
  airframe?: string;
  initial: {
    position: GeodeticSpec;
    velocity_ned_mps?: Vec3Spec;
    attitude?: { w: number; x: number; y: number; z: number };
    angular_rate_frd_rps?: Vec3Spec;
    acceleration_ned_mps2?: Vec3Spec;
  };
  payloads?: ScenarioPayloadSpec[];
  autonomy?: AutonomySpec;
  link_profile?: string;
  controlling_gcs?: string;
  script_path?: GeodeticSpec[];
  dynamics_params?: Record<string, unknown>;
  stowed?: boolean;
  carrier_entity?: string;
  carrier_payload_id?: string;
}

export interface ScenarioDocument {
  schema_version: "0.1";
  name: string;
  description?: string;
  map: {
    origin: GeodeticSpec;
    extent: {
      south_deg: number;
      north_deg: number;
      west_deg: number;
      east_deg: number;
    };
  };
  run: {
    mode: ScenarioRunMode;
    frame_hz: number;
    seed: number;
    rate?: number;
    duration_s?: number;
    epoch_utc?: string;
    participants?: string[];
  };
  entities: ScenarioEntitySpec[];
  mission_plan?: Record<string, unknown>;
  engagement_criteria?: Record<string, unknown>;
  link_profiles?: Record<string, unknown>[];
}

export interface ValidationIssue {
  severity: "error" | "warning";
  path: string;
  message: string;
}

export const PAYLOAD_ID_RE = /^[a-z][a-z0-9_]*$/;
export const PAYLOAD_ID_MAX_LEN = 16;
export const RESERVED_SLOT_MAX_LEN = 32;

export const ENTITY_KINDS: readonly ScenarioEntityKind[] = [
  "uav",
  "gcs",
  "ground_target",
  "air_target",
  "fpv",
  "jammer_site",
];

export const SIDES: readonly ScenarioSide[] = ["blue", "red", "neutral"];

export const DYNAMICS_KINDS: readonly ScenarioDynamicsKind[] = [
  "dof2",
  "dof3",
  "dof5",
  "dof6",
  "scripted",
  "static",
];

export const RUN_MODES: readonly ScenarioRunMode[] = ["realtime", "lockstep", "freerun"];

export const RUN_MODE_LABELS: Record<ScenarioRunMode, string> = {
  realtime: "실시간 (realtime)",
  lockstep: "가속 lockstep",
  freerun: "자유 실행 (freerun)",
};

export const DOF5_AIRFRAMES = ["f16", "fa18", "f15", "red_degraded"] as const;

export const AIRFRAME_PRESETS: readonly string[] = [
  "",
  "skywalker_x8",
  "aerosonde",
  "f16",
  "fa18",
  "f15",
  "red_degraded",
];

export const MA_PLUGINS: readonly string[] = [
  "",
  "waypoint",
  "formation",
  "flocking",
  "bt_mission",
  "coop_strike",
  "cbba_strike",
  "hybrid_flocking",
  "olfati_flocking",
  "acs_flocking",
  "fpv_terminal",
  "bfm_rule",
  "bfm_rl",
  "hold",
];

export const CA_MODES = ["none", "apf", "orca", "cbf"] as const;
export const VFG_MODES = ["auto", "straight", "orbit", "racetrack"] as const;
export const BFM_CIRCLES = ["two_circle", "one_circle", "vertical"] as const;
export const BFM_WEZ_PRESETS = ["jang_2012", "darpa_adt"] as const;
export const BFM_POLICY_ALGOS = ["sac", "trpo", "ppo", "mappo_2v2", "mappo_4v4"] as const;

export const FLOCKING_MA_PLUGINS = new Set([
  "flocking",
  "hybrid_flocking",
  "olfati_flocking",
  "acs_flocking",
]);

/** 신규 MA 4종 + BFM 2종 기본 프리셋 (docs/64 §3.1, IMP-UI-106) */
export const MA_PARAM_PRESETS: Readonly<Record<string, Readonly<Record<string, unknown>>>> = {
  cbba_strike: {
    max_bundle: 3,
    discount: 0.99,
    cbba_hz: 2.0,
    comm_range_m: 0,
    peer_hz: 1.0,
    track_share_hz: 1.0,
    settle_rounds: 3,
  },
  hybrid_flocking: {
    flocking_model: "hybrid_acs",
    ca_mode: "apf",
    vfg_mode: "auto",
    mahalanobis: false,
    safe_radius_m: 32.0,
    separation_m: 70.0,
    peer_broadcast_hz: 1.0,
  },
  olfati_flocking: {
    flocking_model: "olfati_saber",
    ca_mode: "apf",
    vfg_mode: "auto",
    separation_m: 70.0,
    peer_broadcast_hz: 1.0,
  },
  acs_flocking: {
    flocking_model: "cucker_smale",
    ca_mode: "apf",
    mahalanobis: false,
    cs_beta: 0.35,
    peer_broadcast_hz: 1.0,
  },
  bfm_rule: {
    preferred_circle: "two_circle",
    wez_preset: "jang_2012",
    wez_r_max_m: 610.0,
    wez_cone_deg: 5.0,
  },
  bfm_rl: {
    policy_algo: "mappo_2v2",
    wez_r_max_m: 610.0,
    wez_cone_deg: 5.0,
  },
};

export const FA_PLUGINS: readonly string[] = ["", "dof5_f16", "dof6_pid", "dof6_3loop"];

export const PAYLOAD_TYPES: readonly ScenarioPayloadType[] = [
  "camera",
  "jammer",
  "aam_short",
  "agm_short",
  "fpv",
  "gun_20mm",
];

export const PAYLOAD_TYPE_LABELS: Record<ScenarioPayloadType, string> = {
  camera: "EO/IR 카메라",
  jammer: "재머",
  aam_short: "단거리 공대공 (AAM)",
  agm_short: "단거리 공대지 (AGM)",
  fpv: "자폭 드론 (FPV)",
  gun_20mm: "M61A1 20mm 기관포",
};

const WEAPON_PAYLOAD_TYPES = new Set<ScenarioPayloadType>(["aam_short", "agm_short", "fpv", "gun_20mm"]);

export function isWeaponPayloadType(t: ScenarioPayloadType): boolean {
  return WEAPON_PAYLOAD_TYPES.has(t);
}

/** MA 플러그인 선택 시 기본 프리셋 파라미터를 함께 적용한다 */
export function applyMaPluginPreset(entity: ScenarioEntitySpec, maPlugin: string): ScenarioEntitySpec {
  const plugin = maPlugin || undefined;
  const preset = plugin ? MA_PARAM_PRESETS[plugin] : undefined;
  return {
    ...entity,
    autonomy: {
      ...entity.autonomy,
      ma_plugin: plugin,
      ma_params: preset ? { ...preset } : entity.autonomy?.ma_params,
    },
  };
}

/** 기본 시나리오 생성 (GCS 1 + 청군 UAV 1) */
export function createDefaultScenario(): ScenarioDocument {
  return {
    schema_version: "0.1",
    name: "custom-scenario",
    description: "GUI 시나리오 편집기에서 작성한 시나리오",
    map: {
      origin: { lat_deg: 37.5, lon_deg: 128.45, alt_m: 0 },
      extent: { south_deg: 37.2, north_deg: 37.8, west_deg: 128.1, east_deg: 128.8 },
    },
    run: {
      mode: "lockstep",
      frame_hz: 50,
      seed: 42,
      rate: 1,
      duration_s: 300,
    },
    entities: [
      {
        id: "gcs-01",
        kind: "gcs",
        side: "blue",
        dynamics: "static",
        initial: { position: { lat_deg: 37.5, lon_deg: 128.45, alt_m: 100 } },
        link_profile: "ideal",
      },
      {
        id: "uav-001",
        kind: "uav",
        side: "blue",
        dynamics: "dof3",
        airframe: "skywalker_x8",
        initial: {
          position: { lat_deg: 37.505, lon_deg: 128.455, alt_m: 1000 },
          velocity_ned_mps: { x: 25, y: 0, z: 0 },
        },
        payloads: [{ id: "cam0", type: "camera", profile: "eo_wide" }],
        autonomy: { ma_plugin: "waypoint" },
        link_profile: "ideal",
        controlling_gcs: "gcs-01",
      },
    ],
  };
}

/** 기존 목록과 겹치지 않는 새 엔티티 ID 제안 */
export function nextEntityId(entities: readonly ScenarioEntitySpec[], kind: ScenarioEntityKind): string {
  const prefixMap: Record<ScenarioEntityKind, string> = {
    uav: "uav",
    gcs: "gcs",
    ground_target: "tgt",
    air_target: "air",
    missile: "wpn",
    fpv: "fpv",
    jammer_site: "jam",
  };
  const prefix = prefixMap[kind] ?? "ent";
  const used = new Set(entities.map((e) => e.id));
  for (let i = 1; i <= 999; i++) {
    const pad = kind === "gcs" ? String(i).padStart(2, "0") : String(i).padStart(3, "0");
    const cand = `${prefix}-${pad}`;
    if (!used.has(cand)) return cand;
  }
  return `${prefix}-${Date.now() % 10000}`;
}

/** 기본 엔티티 생성 */
export function createEntity(
  doc: ScenarioDocument,
  kind: ScenarioEntityKind = "uav",
  point?: GeodeticSpec,
): ScenarioEntitySpec {
  const id = nextEntityId(doc.entities, kind);
  const pos: GeodeticSpec = point
    ? {
        lat_deg: Number(point.lat_deg.toFixed(6)),
        lon_deg: Number(point.lon_deg.toFixed(6)),
        alt_m: point.alt_m ?? (kind === "uav" || kind === "air_target" || kind === "fpv" ? 1000 : 0),
      }
    : {
        lat_deg: doc.map.origin.lat_deg,
        lon_deg: doc.map.origin.lon_deg,
        alt_m: kind === "uav" || kind === "air_target" || kind === "fpv" ? 1000 : 0,
      };
  const gcsId = doc.entities.find((e) => e.kind === "gcs")?.id;

  if (kind === "gcs") {
    return {
      id,
      kind: "gcs",
      side: "blue",
      dynamics: "static",
      initial: { position: { ...pos, alt_m: pos.alt_m ?? 100 } },
      link_profile: "ideal",
    };
  }
  if (kind === "ground_target" || kind === "jammer_site") {
    return {
      id,
      kind,
      side: "red",
      dynamics: "static",
      initial: { position: { ...pos, alt_m: pos.alt_m ?? 0 } },
    };
  }
  if (kind === "air_target") {
    return {
      id,
      kind: "air_target",
      side: "red",
      dynamics: "scripted",
      initial: {
        position: { ...pos, alt_m: pos.alt_m ?? 1200 },
        velocity_ned_mps: { x: -25, y: 0, z: 0 },
      },
      script_path: [
        { ...pos, alt_m: pos.alt_m ?? 1200 },
        { lat_deg: Number((pos.lat_deg - 0.05).toFixed(6)), lon_deg: pos.lon_deg, alt_m: pos.alt_m ?? 1200 },
      ],
    };
  }
  if (kind === "fpv") {
    return {
      id,
      kind: "fpv",
      side: "blue",
      dynamics: "dof3",
      airframe: "skywalker_x8",
      initial: {
        position: { ...pos, alt_m: pos.alt_m ?? 500 },
        velocity_ned_mps: { x: 25, y: 0, z: 0 },
      },
      autonomy: { ma_plugin: "fpv_terminal" },
      link_profile: "fpv_default",
      controlling_gcs: gcsId,
    };
  }
  return {
    id,
    kind: "uav",
    side: "blue",
    dynamics: "dof3",
    airframe: "skywalker_x8",
    initial: {
      position: { ...pos, alt_m: pos.alt_m ?? 1000 },
      velocity_ned_mps: { x: 25, y: 0, z: 0 },
    },
    payloads: [{ id: "cam0", type: "camera", profile: "eo_wide" }],
    autonomy: { ma_plugin: "waypoint" },
    link_profile: "ideal",
    controlling_gcs: gcsId,
  };
}

export function addEntity(doc: ScenarioDocument, entity: ScenarioEntitySpec): ScenarioDocument {
  return { ...doc, entities: [...doc.entities, entity] };
}

export function updateEntity(
  doc: ScenarioDocument,
  index: number,
  updater: (e: ScenarioEntitySpec) => ScenarioEntitySpec,
): ScenarioDocument {
  if (index < 0 || index >= doc.entities.length) return doc;
  const entities = doc.entities.map((e, i) => (i === index ? updater(e) : e));
  return { ...doc, entities };
}

export function duplicateEntity(doc: ScenarioDocument, index: number): ScenarioDocument {
  const src = doc.entities[index];
  if (!src) return doc;
  const copy: ScenarioEntitySpec = JSON.parse(JSON.stringify(src)) as ScenarioEntitySpec;
  copy.id = nextEntityId(doc.entities, src.kind);
  copy.initial.position.lat_deg = Number((copy.initial.position.lat_deg + 0.002).toFixed(6));
  const entities = [...doc.entities.slice(0, index + 1), copy, ...doc.entities.slice(index + 1)];
  return { ...doc, entities };
}

export function removeEntity(doc: ScenarioDocument, index: number): ScenarioDocument {
  if (index < 0 || index >= doc.entities.length) return doc;
  return { ...doc, entities: doc.entities.filter((_, i) => i !== index) };
}

/** 지도 드래그로 선택 엔티티의 초기 위치 이동 (docs/64 §2.1) */
export function moveEntityTo(doc: ScenarioDocument, index: number, pt: GeodeticSpec): ScenarioDocument {
  return updateEntity(doc, index, (cur) => ({
    ...cur,
    initial: {
      ...cur.initial,
      position: {
        lat_deg: Number(pt.lat_deg.toFixed(6)),
        lon_deg: Number(pt.lon_deg.toFixed(6)),
        alt_m: cur.initial.position.alt_m ?? pt.alt_m ?? 0,
      },
    },
  }));
}

/** 지도 클릭 항로점 추가 (scripted → script_path, uav → mission_plan 초기 route.waypoints) */
export function appendWaypointToEntity(doc: ScenarioDocument, index: number, pt: GeodeticSpec): ScenarioDocument {
  const ent = doc.entities[index];
  if (!ent) return doc;
  const wp: GeodeticSpec = {
    lat_deg: Number(pt.lat_deg.toFixed(6)),
    lon_deg: Number(pt.lon_deg.toFixed(6)),
    alt_m: ent.initial.position.alt_m ?? pt.alt_m ?? 1000,
  };
  if (ent.dynamics === "scripted") {
    return updateEntity(doc, index, (cur) => ({
      ...cur,
      script_path: [...(cur.script_path ?? []), wp],
    }));
  }
  const mp: Record<string, unknown> = doc.mission_plan ? JSON.parse(JSON.stringify(doc.mission_plan)) : { plan_id: "plan-editor", tasks: [] };
  const tasks = Array.isArray(mp.tasks) ? [...(mp.tasks as Record<string, unknown>[])] : [];
  let taskIdx = tasks.findIndex((t) => Array.isArray(t.assignees) && t.assignees.includes(ent.id) && t.route && typeof t.route === "object");
  if (taskIdx < 0) {
    tasks.push({
      task_id: `editor-route-${ent.id}`,
      assignees: [ent.id],
      route: { waypoints: [], loop: false },
    });
    taskIdx = tasks.length - 1;
  }
  const task = tasks[taskIdx] as Record<string, unknown>;
  const routeObj = (task.route as Record<string, unknown>) ?? { waypoints: [], loop: false };
  const wps = Array.isArray(routeObj.waypoints) ? [...(routeObj.waypoints as Record<string, unknown>[])] : [];
  wps.push({ position: wp });
  tasks[taskIdx] = { ...task, route: { ...routeObj, waypoints: wps } };
  mp.tasks = tasks;
  return { ...doc, mission_plan: mp };
}

/** 마지막 항로점 삭제 */
export function popWaypointFromEntity(doc: ScenarioDocument, index: number): ScenarioDocument {
  const ent = doc.entities[index];
  if (!ent) return doc;
  if (ent.dynamics === "scripted") {
    return updateEntity(doc, index, (cur) => {
      const next = (cur.script_path ?? []).slice(0, -1);
      return { ...cur, script_path: next.length ? next : undefined };
    });
  }
  if (!doc.mission_plan || !Array.isArray(doc.mission_plan.tasks)) return doc;
  const mp: Record<string, unknown> = JSON.parse(JSON.stringify(doc.mission_plan));
  const tasks = mp.tasks as Record<string, unknown>[];
  const taskIdx = tasks.findIndex((t) => Array.isArray(t.assignees) && t.assignees.includes(ent.id) && t.route && typeof t.route === "object");
  if (taskIdx < 0) return doc;
  const routeObj = tasks[taskIdx].route as Record<string, unknown>;
  const wps = Array.isArray(routeObj.waypoints) ? routeObj.waypoints.slice(0, -1) : [];
  tasks[taskIdx] = { ...tasks[taskIdx], route: { ...routeObj, waypoints: wps } };
  return { ...doc, mission_plan: mp };
}

/** 재밍 구역 원 생성 (`jammer_site` 엔티티 추가 + overrides.range_m 기록) */
export function addJamCircle(doc: ScenarioDocument, center: GeodeticSpec, radiusM: number): ScenarioDocument {
  const jam = createEntity(doc, "jammer_site", { lat_deg: center.lat_deg, lon_deg: center.lon_deg, alt_m: 0 });
  jam.payloads = [
    {
      id: "jam0",
      type: "jammer",
      profile: "jammer_generic",
      overrides: { range_m: Math.max(100, Math.round(radiusM)) },
    },
  ];
  return addEntity(doc, jam);
}

/** 편집기 다각형 교전 기준 추가 (`no_strike` | `weapons_free`) */
export function addEditorPolygon(
  doc: ScenarioDocument,
  kind: "no_strike" | "weapons_free",
  vertices: readonly GeodeticSpec[],
): ScenarioDocument {
  if (vertices.length < 3) return doc;
  const ec: Record<string, unknown> = doc.engagement_criteria ? JSON.parse(JSON.stringify(doc.engagement_criteria)) : {};
  const list = Array.isArray(ec[kind]) ? [...(ec[kind] as unknown[])] : [];
  list.push({
    polygon: {
      vertices: vertices.map((v) => ({
        lat_deg: Number(v.lat_deg.toFixed(6)),
        lon_deg: Number(v.lon_deg.toFixed(6)),
        alt_m: v.alt_m ?? 0,
      })),
    },
  });
  ec[kind] = list;
  return { ...doc, engagement_criteria: ec };
}

/** 편집 중 문서를 지도 미리보기 Overlay로 변환한다 (`[편집]` 라벨, draft 스타일) */
export function editorPreviewOverlay(doc: ScenarioDocument, selectedIdx = -1): Overlay {
  const o = emptyOverlay();
  const toGeo = (p: GeodeticSpec): GeoPoint => ({ latDeg: p.lat_deg, lonDeg: p.lon_deg, altM: p.alt_m ?? 0 });
  doc.entities.forEach((e, idx) => {
    const pos = toGeo(e.initial.position);
    const label = `[편집] ${e.id}${idx === selectedIdx ? "*" : ""}`;
    o.points.push({ pos, label, style: "draft", handle: idx });
    if (e.script_path && e.script_path.length >= 2) {
      o.lines.push({ positions: e.script_path.map(toGeo), style: "draft" });
    }
    if (e.kind === "jammer_site") {
      const jam = e.payloads?.find((p) => p.type === "jammer");
      const r = typeof jam?.overrides?.range_m === "number" ? jam.overrides.range_m : 3000;
      if (r > 0) o.circles.push({ center: pos, radiusM: r, style: "draft" });
    }
  });
  const tasks = doc.mission_plan && Array.isArray(doc.mission_plan.tasks) ? (doc.mission_plan.tasks as Record<string, unknown>[]) : [];
  for (const t of tasks) {
    const routeObj = t.route && typeof t.route === "object" ? (t.route as Record<string, unknown>) : null;
    const wps = routeObj && Array.isArray(routeObj.waypoints) ? (routeObj.waypoints as Record<string, unknown>[]) : [];
    const pts: GeoPoint[] = [];
    for (const wp of wps) {
      const p = wp.position as GeodeticSpec | undefined;
      if (p && Number.isFinite(p.lat_deg) && Number.isFinite(p.lon_deg)) pts.push(toGeo(p));
    }
    if (pts.length >= 2) o.lines.push({ positions: routeObj?.loop ? [...pts, pts[0]] : pts, style: "draft" });
    pts.forEach((p, i) => o.points.push({ pos: p, label: `[편집] WP${i + 1}`, style: "draft" }));
  }
  const ec = doc.engagement_criteria;
  if (ec) {
    for (const [k, name] of [["weapons_free", "무기사용"], ["no_strike", "타격금지"]] as const) {
      const arr = Array.isArray(ec[k]) ? (ec[k] as Record<string, unknown>[]) : [];
      for (const a of arr) {
        const poly = a.polygon && typeof a.polygon === "object" ? (a.polygon as { vertices?: GeodeticSpec[] }) : null;
        if (poly?.vertices && poly.vertices.length >= 3) {
          const pts = poly.vertices.map(toGeo);
          o.lines.push({ positions: [...pts, pts[0]], style: "draft" });
          o.points.push({ pos: pts[0], label: `[편집] ${name}`, style: "draft" });
        }
        const circ = a.circle && typeof a.circle === "object" ? (a.circle as { center?: GeodeticSpec; radius_m?: number }) : null;
        if (circ?.center && typeof circ.radius_m === "number" && circ.radius_m > 0) {
          o.circles.push({ center: toGeo(circ.center), radiusM: circ.radius_m, style: "draft" });
        }
      }
    }
  }
  return o;
}

/** 기존 탑재장비와 겹치지 않는 페이로드 ID 제안 */
export function nextPayloadId(payloads: readonly ScenarioPayloadSpec[], type: ScenarioPayloadType): string {
  const prefix = type === "camera" ? "cam" : type === "jammer" ? "jam" : type === "gun_20mm" ? "gun" : "sta";
  const used = new Set(payloads.map((p) => p.id));
  for (let i = 0; i <= 99; i++) {
    const cand = `${prefix}${i}`;
    if (!used.has(cand)) return cand;
  }
  return `${prefix}x`;
}

export function createPayload(
  existing: readonly ScenarioPayloadSpec[],
  type: ScenarioPayloadType = "camera",
): ScenarioPayloadSpec {
  const id = nextPayloadId(existing, type);
  switch (type) {
    case "camera":
      return { id, type, profile: "eo_wide" };
    case "jammer":
      return { id, type, profile: "jammer_generic" };
    case "aam_short":
      return { id, type, profile: "aam_generic", count: 2 };
    case "agm_short":
      return { id, type, profile: "agm_generic", count: 2 };
    case "fpv":
      return { id, type, profile: "fpv_generic", count: 2 };
    case "gun_20mm":
      return { id, type, profile: "m61a1", count: 511 };
  }
}

/** IMP-UI-106: 원클릭 WVR 데모 프리셋 — 2:2 F-16 MAPPO (wvr_f16_2v2_mappo_demo.json 정합) */
export function createWvrF162v2MappoDemo(): ScenarioDocument {
  return {
    schema_version: "0.1",
    name: "wvr-f16-2v2-mappo-demo",
    description: "5-DoF F-16 2:2 WVR 공중교전 실스택 시연: BLUE 2기(bfm_rl mappo_2v2) vs RED 2기(bfm_rule), gun_20mm + camera, dof5_f16 FA",
    map: {
      origin: { lat_deg: 37.5, lon_deg: 128.45, alt_m: 0.0 },
      extent: { south_deg: 37.0, north_deg: 38.0, west_deg: 127.9, east_deg: 129.0 },
    },
    run: {
      mode: "lockstep",
      frame_hz: 50,
      seed: 20261230,
      rate: 10.0,
      duration_s: 30.0,
    },
    entities: [
      {
        id: "gcs-01",
        kind: "gcs",
        side: "blue",
        dynamics: "static",
        initial: { position: { lat_deg: 37.5, lon_deg: 128.45, alt_m: 100.0 } },
        link_profile: "ideal",
      },
      {
        id: "blue-1",
        kind: "uav",
        side: "blue",
        dynamics: "dof5",
        airframe: "f16",
        initial: { position: { lat_deg: 37.5, lon_deg: 128.446, alt_m: 3200.0 }, velocity_ned_mps: { x: 235.0, y: 0.0, z: 0.0 } },
        payloads: [
          { id: "cam0", type: "camera", profile: "eo_wide" },
          { id: "gun0", type: "gun_20mm", profile: "m61a1", count: 511 },
        ],
        autonomy: {
          ma_plugin: "bfm_rl",
          fa_plugin: "dof5_f16",
          ma_params: { policy_algo: "mappo_2v2", wez_r_max_m: 610.0, wez_cone_deg: 5.0, search_heading_deg: 0.0 },
          fa_params: { hard_deck_m: 304.8, rta_enabled: true },
        },
        link_profile: "ideal",
        controlling_gcs: "gcs-01",
      },
      {
        id: "blue-2",
        kind: "uav",
        side: "blue",
        dynamics: "dof5",
        airframe: "f16",
        initial: { position: { lat_deg: 37.498, lon_deg: 128.454, alt_m: 3350.0 }, velocity_ned_mps: { x: 235.0, y: 0.0, z: 0.0 } },
        payloads: [
          { id: "cam0", type: "camera", profile: "eo_wide" },
          { id: "gun0", type: "gun_20mm", profile: "m61a1", count: 511 },
        ],
        autonomy: {
          ma_plugin: "bfm_rl",
          fa_plugin: "dof5_f16",
          ma_params: { policy_algo: "mappo_2v2", wez_r_max_m: 610.0, wez_cone_deg: 5.0, search_heading_deg: 0.0 },
          fa_params: { hard_deck_m: 304.8, rta_enabled: true },
        },
        link_profile: "ideal",
        controlling_gcs: "gcs-01",
      },
      {
        id: "red-1",
        kind: "uav",
        side: "red",
        dynamics: "dof5",
        airframe: "f16",
        initial: { position: { lat_deg: 37.515, lon_deg: 128.448, alt_m: 3050.0 }, velocity_ned_mps: { x: 215.0, y: 0.0, z: 0.0 } },
        payloads: [
          { id: "cam0", type: "camera", profile: "eo_wide" },
          { id: "gun0", type: "gun_20mm", profile: "m61a1", count: 511 },
        ],
        autonomy: {
          ma_plugin: "bfm_rule",
          fa_plugin: "dof5_f16",
          ma_params: { preferred_circle: "two_circle", wez_preset: "jang_2012", wez_r_max_m: 610.0, wez_cone_deg: 5.0, search_heading_deg: 180.0 },
          fa_params: { hard_deck_m: 304.8, rta_enabled: true },
        },
        link_profile: "ideal",
        controlling_gcs: "gcs-01",
      },
      {
        id: "red-2",
        kind: "uav",
        side: "red",
        dynamics: "dof5",
        airframe: "f16",
        initial: { position: { lat_deg: 37.517, lon_deg: 128.456, alt_m: 3150.0 }, velocity_ned_mps: { x: 215.0, y: 0.0, z: 0.0 } },
        payloads: [
          { id: "cam0", type: "camera", profile: "eo_wide" },
          { id: "gun0", type: "gun_20mm", profile: "m61a1", count: 511 },
        ],
        autonomy: {
          ma_plugin: "bfm_rule",
          fa_plugin: "dof5_f16",
          ma_params: { preferred_circle: "two_circle", wez_preset: "jang_2012", wez_r_max_m: 610.0, wez_cone_deg: 5.0, search_heading_deg: 180.0 },
          fa_params: { hard_deck_m: 304.8, rta_enabled: true },
        },
        link_profile: "ideal",
        controlling_gcs: "gcs-01",
      },
    ],
  };
}

/** IMP-UI-106: 원클릭 WVR 데모 프리셋 — 2:2 다기종 F-16/F/A-18/F-15 (wvr_hetero_f16_fa18_f15_demo.json 정합) */
export function createWvrHeteroDemo(): ScenarioDocument {
  return {
    schema_version: "0.1",
    name: "wvr-hetero-f16-fa18-f15-demo",
    description: "다기종 2:2 WVR 공중교전 실스택 시연: BLUE(F-16 Rate + F/A-18 Radius) vs RED(F-15 Energy + F/A-18 Radius), gun_20mm + camera, dof5_f16 FA",
    map: {
      origin: { lat_deg: 37.5, lon_deg: 128.45, alt_m: 0.0 },
      extent: { south_deg: 37.0, north_deg: 38.0, west_deg: 127.9, east_deg: 129.0 },
    },
    run: {
      mode: "lockstep",
      frame_hz: 50,
      seed: 20261231,
      rate: 10.0,
      duration_s: 30.0,
    },
    entities: [
      {
        id: "gcs-01",
        kind: "gcs",
        side: "blue",
        dynamics: "static",
        initial: { position: { lat_deg: 37.5, lon_deg: 128.45, alt_m: 100.0 } },
        link_profile: "ideal",
      },
      {
        id: "blue-f16",
        kind: "uav",
        side: "blue",
        dynamics: "dof5",
        airframe: "f16",
        initial: { position: { lat_deg: 37.5, lon_deg: 128.445, alt_m: 3200.0 }, velocity_ned_mps: { x: 235.0, y: 0.0, z: 0.0 } },
        payloads: [
          { id: "cam0", type: "camera", profile: "eo_wide" },
          { id: "gun0", type: "gun_20mm", profile: "m61a1", count: 511 },
        ],
        autonomy: {
          ma_plugin: "bfm_rl",
          fa_plugin: "dof5_f16",
          ma_params: { policy_algo: "mappo_2v2", wez_r_max_m: 610.0, wez_cone_deg: 5.0, search_heading_deg: 0.0 },
          fa_params: { hard_deck_m: 304.8, rta_enabled: true },
        },
        link_profile: "ideal",
        controlling_gcs: "gcs-01",
      },
      {
        id: "blue-fa18",
        kind: "uav",
        side: "blue",
        dynamics: "dof5",
        airframe: "fa18",
        initial: { position: { lat_deg: 37.498, lon_deg: 128.455, alt_m: 3100.0 }, velocity_ned_mps: { x: 215.0, y: 0.0, z: 0.0 } },
        payloads: [
          { id: "cam0", type: "camera", profile: "eo_wide" },
          { id: "gun0", type: "gun_20mm", profile: "m61a1", count: 511 },
        ],
        autonomy: {
          ma_plugin: "bfm_rule",
          fa_plugin: "dof5_f16",
          ma_params: { preferred_circle: "one_circle", wez_preset: "jang_2012", corner_speed_mps: 200.0, wez_r_max_m: 610.0, wez_cone_deg: 5.0, search_heading_deg: 0.0 },
          fa_params: { hard_deck_m: 304.8, rta_enabled: true },
        },
        link_profile: "ideal",
        controlling_gcs: "gcs-01",
      },
      {
        id: "red-f15",
        kind: "uav",
        side: "red",
        dynamics: "dof5",
        airframe: "f15",
        initial: { position: { lat_deg: 37.518, lon_deg: 128.447, alt_m: 3400.0 }, velocity_ned_mps: { x: -245.0, y: 0.0, z: 0.0 } },
        payloads: [
          { id: "cam0", type: "camera", profile: "eo_wide" },
          { id: "gun0", type: "gun_20mm", profile: "m61a1", count: 511 },
        ],
        autonomy: {
          ma_plugin: "bfm_rule",
          fa_plugin: "dof5_f16",
          ma_params: { preferred_circle: "vertical", wez_preset: "jang_2012", corner_speed_mps: 250.0, wez_r_max_m: 610.0, wez_cone_deg: 5.0, search_heading_deg: 180.0 },
          fa_params: { hard_deck_m: 304.8, rta_enabled: true },
        },
        link_profile: "ideal",
        controlling_gcs: "gcs-01",
      },
      {
        id: "red-fa18",
        kind: "uav",
        side: "red",
        dynamics: "dof5",
        airframe: "fa18",
        initial: { position: { lat_deg: 37.52, lon_deg: 128.457, alt_m: 3150.0 }, velocity_ned_mps: { x: -215.0, y: 0.0, z: 0.0 } },
        payloads: [
          { id: "cam0", type: "camera", profile: "eo_wide" },
          { id: "gun0", type: "gun_20mm", profile: "m61a1", count: 511 },
        ],
        autonomy: {
          ma_plugin: "bfm_rule",
          fa_plugin: "dof5_f16",
          ma_params: { preferred_circle: "one_circle", wez_preset: "jang_2012", corner_speed_mps: 200.0, wez_r_max_m: 610.0, wez_cone_deg: 5.0, search_heading_deg: 180.0 },
          fa_params: { hard_deck_m: 304.8, rta_enabled: true },
        },
        link_profile: "ideal",
        controlling_gcs: "gcs-01",
      },
    ],
  };
}

export function addPayload(entity: ScenarioEntitySpec, payload: ScenarioPayloadSpec): ScenarioEntitySpec {
  return { ...entity, payloads: [...(entity.payloads ?? []), payload] };
}

export function updatePayload(
  entity: ScenarioEntitySpec,
  payloadIndex: number,
  updater: (p: ScenarioPayloadSpec) => ScenarioPayloadSpec,
): ScenarioEntitySpec {
  const list = entity.payloads ?? [];
  if (payloadIndex < 0 || payloadIndex >= list.length) return entity;
  return { ...entity, payloads: list.map((p, i) => (i === payloadIndex ? updater(p) : p)) };
}

export function removePayload(entity: ScenarioEntitySpec, payloadIndex: number): ScenarioEntitySpec {
  const list = entity.payloads ?? [];
  if (payloadIndex < 0 || payloadIndex >= list.length) return entity;
  const next = list.filter((_, i) => i !== payloadIndex);
  return { ...entity, payloads: next.length ? next : undefined };
}

/** DEC-138: FPV 페이로드의 독립 운용(deployed_autonomy) 토글 */
export function toggleDeployedAutonomy(payload: ScenarioPayloadSpec, enabled: boolean): ScenarioPayloadSpec {
  if (!enabled) {
    const next = { ...payload };
    delete next.deployed_autonomy;
    delete next.deployed_link_profile;
    delete next.deployed_dynamics;
    delete next.deployed_airframe;
    return next;
  }
  return {
    ...payload,
    deployed_autonomy: payload.deployed_autonomy ?? { ma_plugin: "fpv_terminal" },
    deployed_link_profile: payload.deployed_link_profile ?? "fpv_default",
    deployed_dynamics: payload.deployed_dynamics ?? "dof3",
    deployed_airframe: payload.deployed_airframe ?? "skywalker_x8",
  };
}

/** 시나리오 실시간 유효성 검증 (scenario.schema.json + DEC-050 + DEC-136 + DEC-138 + docs/64 §3.1) */
export function validateScenario(doc: ScenarioDocument): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const err = (path: string, message: string) => issues.push({ severity: "error", path, message });
  const warn = (path: string, message: string) => issues.push({ severity: "warning", path, message });

  if (!doc.name.trim()) err("name", "시나리오 이름(name)은 필수입니다.");

  if (!Number.isInteger(doc.run.frame_hz) || doc.run.frame_hz < 50 || doc.run.frame_hz > 100) {
    err("run.frame_hz", "프레임 주파수(frame_hz)는 50~100 사이 정수여야 합니다.");
  }
  if (!Number.isInteger(doc.run.seed) || doc.run.seed < 0) {
    err("run.seed", "난수 시드(seed)는 0 이상 정수여야 합니다.");
  }
  if (doc.run.rate !== undefined) {
    if (!Number.isFinite(doc.run.rate) || doc.run.rate <= 0 || doc.run.rate > 1000) {
      err("run.rate", "목표 배속(rate)은 0 초과 1000 이하이어야 합니다.");
    } else if (doc.run.mode === "realtime" && doc.run.rate !== 1) {
      err("run.rate", "실시간(realtime) 모드에서는 배속(rate)이 1이어야 합니다.");
    }
  }
  if (doc.run.duration_s !== undefined && (!Number.isFinite(doc.run.duration_s) || doc.run.duration_s <= 0)) {
    err("run.duration_s", "모의 시간(duration_s)은 0보다 커야 합니다.");
  }

  const { origin, extent } = doc.map;
  if (!Number.isFinite(origin.lat_deg) || origin.lat_deg < -90 || origin.lat_deg > 90) {
    err("map.origin.lat_deg", "지도 원점 위도는 -90~90 범위여야 합니다.");
  }
  if (!Number.isFinite(origin.lon_deg) || origin.lon_deg < -180 || origin.lon_deg > 180) {
    err("map.origin.lon_deg", "지도 원점 경도는 -180~180 범위여야 합니다.");
  }
  if (extent.south_deg >= extent.north_deg) {
    err("map.extent", "지도 영역의 남단 위도(south_deg)는 북단 위도(north_deg)보다 작아야 합니다.");
  }
  if (extent.west_deg >= extent.east_deg) {
    err("map.extent", "지도 영역의 서단 경도(west_deg)는 동단 경도(east_deg)보다 작아야 합니다.");
  }

  if (doc.entities.length === 0) {
    err("entities", "엔티티는 최소 1개 이상 필요합니다.");
  }

  const gcsIds = new Set(doc.entities.filter((e) => e.kind === "gcs").map((e) => e.id));
  const seenIds = new Map<string, number>();
  let flockingCount = 0;
  let highPeerHzFound = false;

  doc.entities.forEach((e, idx) => {
    const ep = `entities[${idx}]`;
    if (!e.id) {
      err(`${ep}.id`, "엔티티 ID는 필수입니다.");
    } else {
      if (!ENTITY_ID_RE.test(e.id)) {
        err(`${ep}.id`, `엔티티 ID '${e.id}' 형식이 잘못되었습니다 (예: uav-001, 소문자·숫자·하이픈 필수).`);
      }
      if (e.id.length > SCENARIO_ENTITY_ID_MAX_LEN) {
        err(
          `${ep}.id`,
          `엔티티 ID '${e.id}'가 25자를 초과했습니다 (${e.id.length}자). 무장·예약 슬롯 ID가 32자 제한을 넘길 수 있습니다 (DEC-050).`,
        );
      }
      if (seenIds.has(e.id)) {
        err(`${ep}.id`, `중복된 엔티티 ID입니다: '${e.id}'.`);
      } else {
        seenIds.set(e.id, idx);
      }
    }

    const pos = e.initial?.position;
    if (!pos || !Number.isFinite(pos.lat_deg) || pos.lat_deg < -90 || pos.lat_deg > 90) {
      err(`${ep}.initial.position.lat_deg`, `'${e.id || idx}' 초기 위도가 -90~90 범위를 벗어났습니다.`);
    }
    if (!pos || !Number.isFinite(pos.lon_deg) || pos.lon_deg < -180 || pos.lon_deg > 180) {
      err(`${ep}.initial.position.lon_deg`, `'${e.id || idx}' 초기 경도가 -180~180 범위를 벗어났습니다.`);
    }

    if (e.controlling_gcs) {
      if (!ENTITY_ID_RE.test(e.controlling_gcs) || e.controlling_gcs.length > SCENARIO_ENTITY_ID_MAX_LEN) {
        err(`${ep}.controlling_gcs`, `'${e.id}'의 controlling_gcs('${e.controlling_gcs}') ID 형식이 올바르지 않습니다.`);
      } else if (!gcsIds.has(e.controlling_gcs)) {
        warn(`${ep}.controlling_gcs`, `'${e.id}'의 controlling_gcs('${e.controlling_gcs}')에 해당하는 GCS 엔티티가 없습니다.`);
      }
    }

    if (e.dynamics === "scripted" && (!e.script_path || e.script_path.length < 2)) {
      err(`${ep}.script_path`, `'${e.id}'는 scripted 동역학이므로 script_path에 최소 2개 지점이 필요합니다.`);
    }

    if (e.dynamics === "dof6" && e.autonomy?.fa_plugin && !["dof6_pid", "dof6_3loop"].includes(e.autonomy.fa_plugin)) {
      warn(`${ep}.autonomy.fa_plugin`, `'${e.id}'는 6-DoF 기체이므로 fa_plugin에 dof6_pid 또는 dof6_3loop 사용을 권장합니다.`);
    }

    if (e.dynamics === "dof5") {
      if (e.airframe && !(DOF5_AIRFRAMES as readonly string[]).includes(e.airframe)) {
        warn(
          `${ep}.airframe`,
          `'${e.id}'는 5-DoF 기체이므로 airframe에 ${DOF5_AIRFRAMES.join("/")} 사용을 권장합니다.`,
        );
      }
      if (e.autonomy?.fa_plugin && e.autonomy.fa_plugin !== "dof5_f16") {
        warn(`${ep}.autonomy.fa_plugin`, `'${e.id}'는 5-DoF 기체이므로 fa_plugin에 dof5_f16 사용을 권장합니다.`);
      }
    }

    // 신규 MA 4종 + BFM 2종 파라미터 검증 (docs/64 §3.1, IMP-UI-106)
    const ma = e.autonomy?.ma_plugin ?? "";
    const mp = e.autonomy?.ma_params ?? {};
    if (ma === "bfm_rule") {
      if (mp.preferred_circle !== undefined && (typeof mp.preferred_circle !== "string" || !(BFM_CIRCLES as readonly string[]).includes(mp.preferred_circle))) {
        err(`${ep}.autonomy.ma_params.preferred_circle`, `'${e.id}' preferred_circle은 ${BFM_CIRCLES.join("|")} 중 하나여야 합니다.`);
      }
      if (mp.wez_preset !== undefined && (typeof mp.wez_preset !== "string" || !(BFM_WEZ_PRESETS as readonly string[]).includes(mp.wez_preset))) {
        err(`${ep}.autonomy.ma_params.wez_preset`, `'${e.id}' wez_preset은 ${BFM_WEZ_PRESETS.join("|")} 중 하나여야 합니다.`);
      }
    }
    if (ma === "bfm_rl") {
      if (mp.policy_algo !== undefined && (typeof mp.policy_algo !== "string" || !(BFM_POLICY_ALGOS as readonly string[]).includes(mp.policy_algo))) {
        err(`${ep}.autonomy.ma_params.policy_algo`, `'${e.id}' policy_algo는 ${BFM_POLICY_ALGOS.join("|")} 중 하나여야 합니다.`);
      }
    }
    if (FLOCKING_MA_PLUGINS.has(ma)) {
      flockingCount++;
      const hz = mp.peer_broadcast_hz;
      if (typeof hz === "number" && hz > 1.0) highPeerHzFound = true;
    }
    if (ma === "cbba_strike") {
      if (mp.max_bundle !== undefined && (typeof mp.max_bundle !== "number" || !Number.isInteger(mp.max_bundle) || mp.max_bundle < 1 || mp.max_bundle > 10)) {
        err(`${ep}.autonomy.ma_params.max_bundle`, `'${e.id}' max_bundle은 1..10 사이 정수여야 합니다.`);
      }
      if (mp.discount !== undefined && (typeof mp.discount !== "number" || !(mp.discount > 0.5 && mp.discount <= 1.0))) {
        err(`${ep}.autonomy.ma_params.discount`, `'${e.id}' discount는 (0.5..1.0] 범위여야 합니다.`);
      }
      if (mp.cbba_hz !== undefined && (typeof mp.cbba_hz !== "number" || mp.cbba_hz < 0.1 || mp.cbba_hz > 50.0)) {
        err(`${ep}.autonomy.ma_params.cbba_hz`, `'${e.id}' cbba_hz는 0.1..50.0 범위여야 합니다.`);
      }
      if (mp.comm_range_m !== undefined && (typeof mp.comm_range_m !== "number" || mp.comm_range_m < 0)) {
        err(`${ep}.autonomy.ma_params.comm_range_m`, `'${e.id}' comm_range_m은 0 이상이어야 합니다.`);
      }
    }
    if (ma === "hybrid_flocking" || ma === "olfati_flocking" || ma === "acs_flocking") {
      if (mp.ca_mode !== undefined && (typeof mp.ca_mode !== "string" || !(CA_MODES as readonly string[]).includes(mp.ca_mode))) {
        err(`${ep}.autonomy.ma_params.ca_mode`, `'${e.id}' ca_mode는 ${CA_MODES.join("|")} 중 하나여야 합니다.`);
      }
      if (mp.vfg_mode !== undefined && (typeof mp.vfg_mode !== "string" || !(VFG_MODES as readonly string[]).includes(mp.vfg_mode))) {
        err(`${ep}.autonomy.ma_params.vfg_mode`, `'${e.id}' vfg_mode는 ${VFG_MODES.join("|")} 중 하나여야 합니다.`);
      }
      if (mp.peer_broadcast_hz !== undefined && (typeof mp.peer_broadcast_hz !== "number" || mp.peer_broadcast_hz < 0.1 || mp.peer_broadcast_hz > 50.0)) {
        err(`${ep}.autonomy.ma_params.peer_broadcast_hz`, `'${e.id}' peer_broadcast_hz는 0.1..50.0 범위여야 합니다.`);
      }
    }
    if (ma === "acs_flocking" && mp.cs_beta !== undefined) {
      if (typeof mp.cs_beta !== "number" || mp.cs_beta < 0.01 || mp.cs_beta > 2.0) {
        err(`${ep}.autonomy.ma_params.cs_beta`, `'${e.id}' cs_beta는 0.01..2.0 범위여야 합니다.`);
      } else if (mp.cs_beta > 0.5) {
        warn(`${ep}.autonomy.ma_params.cs_beta`, `'${e.id}' cs_beta > 0.5에서는 무조건 속도 정렬이 보장되지 않습니다.`);
      }
    }

    const payloadIds = new Set<string>();
    (e.payloads ?? []).forEach((p, pidx) => {
      const pp = `${ep}.payloads[${pidx}]`;
      if (!p.id || !PAYLOAD_ID_RE.test(p.id) || p.id.length > PAYLOAD_ID_MAX_LEN) {
        err(`${pp}.id`, `'${e.id}' 페이로드 ID '${p.id}'는 소문자로 시작하는 영숫자·밑줄(최대 16자)이어야 합니다.`);
      } else if (payloadIds.has(p.id)) {
        err(`${pp}.id`, `'${e.id}' 내부에 중복된 페이로드 ID가 있습니다: '${p.id}'.`);
      } else {
        payloadIds.add(p.id);
      }

      if (isWeaponPayloadType(p.type)) {
        if (p.count === undefined || !Number.isInteger(p.count) || p.count < 1) {
          err(`${pp}.count`, `'${e.id}'의 무장 페이로드 '${p.id}'(${p.type})는 수량(count)이 1 이상 정수여야 합니다.`);
        }
      }

      if (p.deployed_autonomy !== undefined && p.type !== "fpv") {
        err(
          `${pp}.deployed_autonomy`,
          `'${e.id}' 페이로드 '${p.id}'(${p.type}): deployed_autonomy는 fpv 타입에만 설정할 수 있습니다 (DEC-138).`,
        );
      }

      if (p.type === "fpv" && p.deployed_autonomy !== undefined && e.id) {
        const countDigits = Math.max(2, String(p.count ?? 1).length);
        const slotIdLen = e.id.length + "-fpv-".length + countDigits;
        if (slotIdLen > RESERVED_SLOT_MAX_LEN) {
          err(
            `${pp}.deployed_autonomy`,
            `'${e.id}'의 독립 FPV 예약 슬롯 ID 길이가 32자를 초과합니다 (${slotIdLen}자, DEC-050/DEC-138).`,
          );
        }
      }
    });
  });

  // DEC-136: 군집 MA 50대+ & peer_broadcast_hz > 1.0 경고
  if (flockingCount >= 50 && highPeerHzFound) {
    warn(
      "entities",
      `군집 MA 기체 ${flockingCount}대에서 peer_broadcast_hz > 1.0 설정됨 — 100대 규모 데이터링크 과부하 우려 (DEC-136: ≤ 1.0 Hz 권장).`,
    );
  }

  return issues;
}

/** 스키마에 맞게 빈 선택 필드를 정리한 직렬화용 객체 생성 */
export function cleanScenarioForExport(doc: ScenarioDocument): ScenarioDocument {
  const out: ScenarioDocument = {
    schema_version: "0.1",
    name: doc.name.trim(),
    ...(doc.description?.trim() ? { description: doc.description.trim() } : {}),
    map: {
      origin: {
        lat_deg: doc.map.origin.lat_deg,
        lon_deg: doc.map.origin.lon_deg,
        ...(doc.map.origin.alt_m !== undefined ? { alt_m: doc.map.origin.alt_m } : {}),
      },
      extent: { ...doc.map.extent },
    },
    run: {
      mode: doc.run.mode,
      frame_hz: doc.run.frame_hz,
      seed: doc.run.seed,
      ...(doc.run.rate !== undefined ? { rate: doc.run.mode === "realtime" ? 1 : doc.run.rate } : {}),
      ...(doc.run.duration_s !== undefined ? { duration_s: doc.run.duration_s } : {}),
      ...(doc.run.epoch_utc ? { epoch_utc: doc.run.epoch_utc } : {}),
      ...(doc.run.participants?.length ? { participants: [...doc.run.participants] } : {}),
    },
    entities: doc.entities.map((e) => {
      const ent: ScenarioEntitySpec = {
        id: e.id.trim(),
        kind: e.kind,
        side: e.side,
        dynamics: e.dynamics,
        ...(e.airframe?.trim() ? { airframe: e.airframe.trim() } : {}),
        initial: {
          position: {
            lat_deg: e.initial.position.lat_deg,
            lon_deg: e.initial.position.lon_deg,
            ...(e.initial.position.alt_m !== undefined ? { alt_m: e.initial.position.alt_m } : {}),
          },
          ...(e.initial.velocity_ned_mps ? { velocity_ned_mps: { ...e.initial.velocity_ned_mps } } : {}),
          ...(e.initial.attitude ? { attitude: { ...e.initial.attitude } } : {}),
          ...(e.initial.angular_rate_frd_rps ? { angular_rate_frd_rps: { ...e.initial.angular_rate_frd_rps } } : {}),
          ...(e.initial.acceleration_ned_mps2 ? { acceleration_ned_mps2: { ...e.initial.acceleration_ned_mps2 } } : {}),
        },
      };
      if (e.payloads && e.payloads.length > 0) {
        ent.payloads = e.payloads.map((p) => {
          const ps: ScenarioPayloadSpec = {
            id: p.id.trim(),
            type: p.type,
            ...(p.profile?.trim() ? { profile: p.profile.trim() } : {}),
            ...(p.overrides ? { overrides: p.overrides } : {}),
            ...(p.count !== undefined ? { count: p.count } : {}),
            ...(p.deployed_autonomy ? { deployed_autonomy: { ...p.deployed_autonomy } } : {}),
            ...(p.deployed_link_profile ? { deployed_link_profile: p.deployed_link_profile } : {}),
            ...(p.deployed_dynamics ? { deployed_dynamics: p.deployed_dynamics } : {}),
            ...(p.deployed_airframe ? { deployed_airframe: p.deployed_airframe } : {}),
            ...(p.deployed_payloads ? { deployed_payloads: p.deployed_payloads } : {}),
          };
          return ps;
        });
      }
      if (e.autonomy) {
        const auto: AutonomySpec = {
          ...(e.autonomy.ma_plugin?.trim() ? { ma_plugin: e.autonomy.ma_plugin.trim() } : {}),
          ...(e.autonomy.ma_params ? { ma_params: e.autonomy.ma_params } : {}),
          ...(e.autonomy.fa_plugin?.trim() ? { fa_plugin: e.autonomy.fa_plugin.trim() } : {}),
          ...(e.autonomy.fa_params ? { fa_params: e.autonomy.fa_params } : {}),
        };
        if (Object.keys(auto).length > 0) ent.autonomy = auto;
      }
      if (e.link_profile?.trim()) ent.link_profile = e.link_profile.trim();
      if (e.controlling_gcs?.trim()) ent.controlling_gcs = e.controlling_gcs.trim();
      if (e.script_path?.length) ent.script_path = e.script_path.map((pt) => ({ ...pt }));
      if (e.dynamics_params) ent.dynamics_params = e.dynamics_params;
      if (e.stowed !== undefined) ent.stowed = e.stowed;
      if (e.carrier_entity) ent.carrier_entity = e.carrier_entity;
      if (e.carrier_payload_id) ent.carrier_payload_id = e.carrier_payload_id;
      return ent;
    }),
    ...(doc.mission_plan ? { mission_plan: doc.mission_plan } : {}),
    ...(doc.engagement_criteria ? { engagement_criteria: doc.engagement_criteria } : {}),
    ...(doc.link_profiles ? { link_profiles: doc.link_profiles } : {}),
  };
  return out;
}

export function serializeScenarioJson(doc: ScenarioDocument): string {
  return `${JSON.stringify(cleanScenarioForExport(doc), null, 2)}\n`;
}

/** JSON 문자열을 ScenarioDocument로 역직렬화. 형식이 잘못되면 오류 메시지 반환 */
export function parseScenarioJson(text: string): { ok: true; doc: ScenarioDocument } | { ok: false; error: string } {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch (e) {
    return { ok: false, error: `JSON 구문 오류: ${e instanceof Error ? e.message : String(e)}` };
  }
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    return { ok: false, error: "최상위 JSON은 객체여야 합니다." };
  }
  const o = raw as Record<string, unknown>;
  if (o.schema_version !== "0.1") {
    return { ok: false, error: `지원하지 않는 schema_version입니다: '${String(o.schema_version ?? "")}' (기대값: "0.1").` };
  }
  if (typeof o.name !== "string") {
    return { ok: false, error: "필수 필드 'name'(문자열)이 없습니다." };
  }
  if (!o.map || typeof o.map !== "object") {
    return { ok: false, error: "필수 필드 'map' 객체가 없습니다." };
  }
  const mapObj = o.map as Record<string, unknown>;
  if (!mapObj.origin || typeof mapObj.origin !== "object" || !mapObj.extent || typeof mapObj.extent !== "object") {
    return { ok: false, error: "'map.origin'과 'map.extent'가 필요합니다." };
  }
  if (!o.run || typeof o.run !== "object") {
    return { ok: false, error: "필수 필드 'run' 객체가 없습니다." };
  }
  const runObj = o.run as Record<string, unknown>;
  const rawMode = runObj.mode === "free_run" ? "freerun" : runObj.mode;
  if (rawMode !== "realtime" && rawMode !== "lockstep" && rawMode !== "freerun") {
    return { ok: false, error: `알 수 없는 실행 모드(run.mode): '${String(runObj.mode ?? "")}'.` };
  }
  if (!Array.isArray(o.entities)) {
    return { ok: false, error: "필수 필드 'entities'(배열)가 없습니다." };
  }

  const doc: ScenarioDocument = {
    schema_version: "0.1",
    name: o.name,
    description: typeof o.description === "string" ? o.description : undefined,
    map: {
      origin: { ...(mapObj.origin as GeodeticSpec) },
      extent: { ...(mapObj.extent as ScenarioDocument["map"]["extent"]) },
    },
    run: {
      ...(runObj as ScenarioDocument["run"]),
      mode: rawMode,
    },
    entities: o.entities.map((e) => JSON.parse(JSON.stringify(e)) as ScenarioEntitySpec),
    mission_plan: o.mission_plan && typeof o.mission_plan === "object" ? (o.mission_plan as Record<string, unknown>) : undefined,
    engagement_criteria:
      o.engagement_criteria && typeof o.engagement_criteria === "object"
        ? (o.engagement_criteria as Record<string, unknown>)
        : undefined,
    link_profiles: Array.isArray(o.link_profiles) ? (o.link_profiles as Record<string, unknown>[]) : undefined,
  };
  return { ok: true, doc };
}

// ---------------------------------------------------------------------------
// Protobuf 왕복 변환기 (docs/64 §4.1~4.2, TC-UI-098)
// ---------------------------------------------------------------------------

const KIND_TO_PROTO: Record<ScenarioEntityKind, EntityKind> = {
  uav: EntityKind.UAV,
  gcs: EntityKind.GCS,
  ground_target: EntityKind.GROUND_TARGET,
  air_target: EntityKind.AIR_TARGET,
  missile: EntityKind.MISSILE,
  fpv: EntityKind.FPV,
  jammer_site: EntityKind.JAMMER_SITE,
};

const KIND_FROM_PROTO: Partial<Record<EntityKind, ScenarioEntityKind>> = {
  [EntityKind.UAV]: "uav",
  [EntityKind.GCS]: "gcs",
  [EntityKind.GROUND_TARGET]: "ground_target",
  [EntityKind.AIR_TARGET]: "air_target",
  [EntityKind.MISSILE]: "missile",
  [EntityKind.FPV]: "fpv",
  [EntityKind.JAMMER_SITE]: "jammer_site",
};

const SIDE_TO_PROTO: Record<ScenarioSide, Side> = {
  blue: Side.BLUE,
  red: Side.RED,
  neutral: Side.NEUTRAL,
};

const SIDE_FROM_PROTO: Partial<Record<Side, ScenarioSide>> = {
  [Side.BLUE]: "blue",
  [Side.RED]: "red",
  [Side.NEUTRAL]: "neutral",
};

const DYN_TO_PROTO: Record<ScenarioDynamicsKind, DynamicsKind> = {
  dof2: DynamicsKind.DOF2,
  dof3: DynamicsKind.DOF3,
  dof5: DynamicsKind.DOF5,
  dof6: DynamicsKind.DOF6,
  scripted: DynamicsKind.SCRIPTED,
  static: DynamicsKind.STATIC,
};

const DYN_FROM_PROTO: Partial<Record<DynamicsKind, ScenarioDynamicsKind>> = {
  [DynamicsKind.DOF2]: "dof2",
  [DynamicsKind.DOF3]: "dof3",
  [DynamicsKind.DOF5]: "dof5",
  [DynamicsKind.DOF6]: "dof6",
  [DynamicsKind.SCRIPTED]: "scripted",
  [DynamicsKind.STATIC]: "static",
};

const MODE_TO_PROTO: Record<ScenarioRunMode, RunMode> = {
  realtime: RunMode.REALTIME,
  lockstep: RunMode.LOCKSTEP,
  freerun: RunMode.FREERUN,
};

const MODE_FROM_PROTO: Partial<Record<RunMode, ScenarioRunMode>> = {
  [RunMode.REALTIME]: "realtime",
  [RunMode.LOCKSTEP]: "lockstep",
  [RunMode.FREERUN]: "freerun",
};

function autonomyToProto(a: AutonomySpec): ProtoAutonomySpec {
  return create(AutonomySpecSchema, {
    maPlugin: a.ma_plugin ?? "",
    maParams: a.ma_params ? ({ ...a.ma_params } as JsonObject) : undefined,
    faPlugin: a.fa_plugin ?? "",
    faParams: a.fa_params ? ({ ...a.fa_params } as JsonObject) : undefined,
  });
}

function autonomyFromProto(a: ProtoAutonomySpec): AutonomySpec {
  const out: AutonomySpec = {};
  if (a.maPlugin) out.ma_plugin = a.maPlugin;
  if (a.maParams && Object.keys(a.maParams).length > 0) {
    out.ma_params = { ...a.maParams } as Record<string, unknown>;
  }
  if (a.faPlugin) out.fa_plugin = a.faPlugin;
  if (a.faParams && Object.keys(a.faParams).length > 0) {
    out.fa_params = { ...a.faParams } as Record<string, unknown>;
  }
  return out;
}

function payloadToProto(p: ScenarioPayloadSpec): ProtoPayloadSpec {
  return create(PayloadSpecSchema, {
    id: p.id,
    type: p.type,
    profile: p.profile ?? "",
    overrides: p.overrides ? ({ ...p.overrides } as JsonObject) : undefined,
    count: p.count ?? 0,
    deployedAutonomy: p.deployed_autonomy ? autonomyToProto(p.deployed_autonomy) : undefined,
    deployedLinkProfile: p.deployed_link_profile ?? "",
    deployedDynamics: p.deployed_dynamics ? DYN_TO_PROTO[p.deployed_dynamics] : DynamicsKind.UNSPECIFIED,
    deployedAirframe: p.deployed_airframe ?? "",
    deployedPayloads: (p.deployed_payloads ?? []).map(payloadToProto),
  });
}

function payloadFromProto(p: ProtoPayloadSpec): ScenarioPayloadSpec {
  const out: ScenarioPayloadSpec = {
    id: p.id,
    type: p.type as ScenarioPayloadType,
  };
  if (p.profile) out.profile = p.profile;
  if (p.overrides && Object.keys(p.overrides).length > 0) {
    out.overrides = { ...p.overrides } as Record<string, unknown>;
  }
  if (p.count > 0) out.count = p.count;
  if (p.deployedAutonomy) out.deployed_autonomy = autonomyFromProto(p.deployedAutonomy);
  if (p.deployedLinkProfile) out.deployed_link_profile = p.deployedLinkProfile;
  if (p.deployedDynamics !== DynamicsKind.UNSPECIFIED) {
    out.deployed_dynamics = DYN_FROM_PROTO[p.deployedDynamics] ?? "dof3";
  }
  if (p.deployedAirframe) out.deployed_airframe = p.deployedAirframe;
  if (p.deployedPayloads.length > 0) out.deployed_payloads = p.deployedPayloads.map(payloadFromProto);
  return out;
}

/** ScenarioDocument → swarm.v1.Scenario Protobuf (docs/64 §4.1) */
export function scenarioDocToProto(doc: ScenarioDocument): Scenario {
  const clean = cleanScenarioForExport(doc);
  let epochUtcUs = 0n;
  if (clean.run.epoch_utc) {
    const ms = Date.parse(clean.run.epoch_utc);
    if (Number.isFinite(ms)) epochUtcUs = BigInt(ms) * 1000n;
  }
  return create(ScenarioSchema, {
    schemaVersion: clean.schema_version,
    name: clean.name,
    description: clean.description ?? "",
    map: {
      origin: {
        latDeg: clean.map.origin.lat_deg,
        lonDeg: clean.map.origin.lon_deg,
        altM: clean.map.origin.alt_m ?? 0,
      },
      extent: {
        southDeg: clean.map.extent.south_deg,
        northDeg: clean.map.extent.north_deg,
        westDeg: clean.map.extent.west_deg,
        eastDeg: clean.map.extent.east_deg,
      },
    },
    run: {
      mode: MODE_TO_PROTO[clean.run.mode],
      frameHz: clean.run.frame_hz,
      seed: BigInt(clean.run.seed),
      rate: clean.run.rate ?? 1,
      durationS: clean.run.duration_s ?? 0,
      participants: clean.run.participants ?? [],
      epochUtcUs,
    },
    entities: clean.entities.map((e) =>
      create(EntitySpecSchema, {
        id: e.id,
        kind: KIND_TO_PROTO[e.kind] ?? EntityKind.UNSPECIFIED,
        side: SIDE_TO_PROTO[e.side] ?? Side.UNSPECIFIED,
        dynamics: DYN_TO_PROTO[e.dynamics] ?? DynamicsKind.UNSPECIFIED,
        airframe: e.airframe ?? "",
        initial: {
          position: {
            latDeg: e.initial.position.lat_deg,
            lonDeg: e.initial.position.lon_deg,
            altM: e.initial.position.alt_m ?? 0,
          },
          velocityNedMps: e.initial.velocity_ned_mps,
          attitude: e.initial.attitude,
          angularRateFrdRps: e.initial.angular_rate_frd_rps,
          accelerationNedMps2: e.initial.acceleration_ned_mps2,
        },
        payloads: (e.payloads ?? []).map(payloadToProto),
        autonomy: e.autonomy ? autonomyToProto(e.autonomy) : undefined,
        linkProfile: e.link_profile ?? "",
        controllingGcs: e.controlling_gcs ?? "",
        scriptPath: (e.script_path ?? []).map((p) => ({ latDeg: p.lat_deg, lonDeg: p.lon_deg, altM: p.alt_m ?? 0 })),
        dynamicsParams: e.dynamics_params ? ({ ...e.dynamics_params } as JsonObject) : undefined,
        stowed: e.stowed ?? false,
        carrierEntity: e.carrier_entity ?? "",
        carrierPayloadId: e.carrier_payload_id ?? "",
      }),
    ),
    missionPlan: clean.mission_plan
      ? (() => {
          try {
            return fromJson(MissionPlanSchema, clean.mission_plan as JsonObject, { ignoreUnknownFields: true });
          } catch {
            return undefined;
          }
        })()
      : undefined,
    engagementCriteria: clean.engagement_criteria
      ? (() => {
          try {
            return fromJson(EngagementCriteriaSchema, clean.engagement_criteria as JsonObject, { ignoreUnknownFields: true });
          } catch {
            return undefined;
          }
        })()
      : undefined,
    linkProfiles: (clean.link_profiles ?? []).flatMap((lp) => {
      try {
        return [fromJson(LinkProfileSchema, lp as JsonObject, { ignoreUnknownFields: true })];
      } catch {
        return [];
      }
    }),
  });
}

/** swarm.v1.Scenario Protobuf → ScenarioDocument (docs/64 §4.2) */
export function scenarioProtoToDoc(proto: Scenario): ScenarioDocument {
  const doc: ScenarioDocument = {
    schema_version: "0.1",
    name: proto.name || "loaded-scenario",
    ...(proto.description ? { description: proto.description } : {}),
    map: {
      origin: {
        lat_deg: proto.map?.origin?.latDeg ?? 37.5,
        lon_deg: proto.map?.origin?.lonDeg ?? 128.45,
        alt_m: proto.map?.origin?.altM ?? 0,
      },
      extent: {
        south_deg: proto.map?.extent?.southDeg ?? 37.2,
        north_deg: proto.map?.extent?.northDeg ?? 37.8,
        west_deg: proto.map?.extent?.westDeg ?? 128.1,
        east_deg: proto.map?.extent?.eastDeg ?? 128.8,
      },
    },
    run: {
      mode: MODE_FROM_PROTO[proto.run?.mode ?? RunMode.LOCKSTEP] ?? "lockstep",
      frame_hz: proto.run?.frameHz || 50,
      seed: Number(proto.run?.seed ?? 0n),
      ...(proto.run && proto.run.rate > 0 ? { rate: proto.run.rate } : {}),
      ...(proto.run && proto.run.durationS > 0 ? { duration_s: proto.run.durationS } : {}),
      ...(proto.run && proto.run.epochUtcUs > 0n
        ? { epoch_utc: new Date(Number(proto.run.epochUtcUs / 1000n)).toISOString() }
        : {}),
      ...(proto.run?.participants?.length ? { participants: [...proto.run.participants] } : {}),
    },
    entities: proto.entities.map((e) => {
      const ent: ScenarioEntitySpec = {
        id: e.id,
        kind: KIND_FROM_PROTO[e.kind] ?? "uav",
        side: SIDE_FROM_PROTO[e.side] ?? "blue",
        dynamics: DYN_FROM_PROTO[e.dynamics] ?? "dof3",
        ...(e.airframe ? { airframe: e.airframe } : {}),
        initial: {
          position: {
            lat_deg: e.initial?.position?.latDeg ?? 0,
            lon_deg: e.initial?.position?.lonDeg ?? 0,
            alt_m: e.initial?.position?.altM ?? 0,
          },
          ...(e.initial?.velocityNedMps
            ? {
                velocity_ned_mps: {
                  x: e.initial.velocityNedMps.x,
                  y: e.initial.velocityNedMps.y,
                  z: e.initial.velocityNedMps.z,
                },
              }
            : {}),
          ...(e.initial?.attitude
            ? {
                attitude: {
                  w: e.initial.attitude.w,
                  x: e.initial.attitude.x,
                  y: e.initial.attitude.y,
                  z: e.initial.attitude.z,
                },
              }
            : {}),
          ...(e.initial?.angularRateFrdRps
            ? {
                angular_rate_frd_rps: {
                  x: e.initial.angularRateFrdRps.x,
                  y: e.initial.angularRateFrdRps.y,
                  z: e.initial.angularRateFrdRps.z,
                },
              }
            : {}),
          ...(e.initial?.accelerationNedMps2
            ? {
                acceleration_ned_mps2: {
                  x: e.initial.accelerationNedMps2.x,
                  y: e.initial.accelerationNedMps2.y,
                  z: e.initial.accelerationNedMps2.z,
                },
              }
            : {}),
        },
      };
      if (e.payloads.length > 0) ent.payloads = e.payloads.map(payloadFromProto);
      if (e.autonomy) {
        const auto = autonomyFromProto(e.autonomy);
        if (Object.keys(auto).length > 0) ent.autonomy = auto;
      }
      if (e.linkProfile) ent.link_profile = e.linkProfile;
      if (e.controllingGcs) ent.controlling_gcs = e.controllingGcs;
      if (e.scriptPath.length > 0) {
        ent.script_path = e.scriptPath.map((p) => ({ lat_deg: p.latDeg, lon_deg: p.lonDeg, alt_m: p.altM }));
      }
      if (e.dynamicsParams && Object.keys(e.dynamicsParams).length > 0) {
        ent.dynamics_params = { ...e.dynamicsParams } as Record<string, unknown>;
      }
      if (e.stowed) ent.stowed = true;
      if (e.carrierEntity) ent.carrier_entity = e.carrierEntity;
      if (e.carrierPayloadId) ent.carrier_payload_id = e.carrierPayloadId;
      return ent;
    }),
  };
  if (proto.missionPlan) doc.mission_plan = toJson(MissionPlanSchema, proto.missionPlan) as Record<string, unknown>;
  if (proto.engagementCriteria) {
    doc.engagement_criteria = toJson(EngagementCriteriaSchema, proto.engagementCriteria) as Record<string, unknown>;
  }
  if (proto.linkProfiles.length > 0) {
    doc.link_profiles = proto.linkProfiles.map((lp) => toJson(LinkProfileSchema, lp) as Record<string, unknown>);
  }
  return doc;
}

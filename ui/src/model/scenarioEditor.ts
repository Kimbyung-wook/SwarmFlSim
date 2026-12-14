// IMP-UI-100: GUI 시나리오 편집기 순수 모델 — SwarmFlSim 0.27.0 시나리오 JSON 규격 호환 (REQ-CFG-001, DEC-050, DEC-138)
import {
  ENTITY_ID_RE,
  SCENARIO_ENTITY_ID_MAX_LEN,
  type ScenarioEntityKind,
  type ScenarioSide,
} from "../shared/index";

export type ScenarioRunMode = "realtime" | "lockstep" | "freerun";
export type ScenarioDynamicsKind = "dof2" | "dof3" | "dof5" | "dof6" | "scripted" | "static";
export type ScenarioPayloadType = "camera" | "jammer" | "aam_short" | "agm_short" | "fpv";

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

export const AIRFRAME_PRESETS: readonly string[] = ["", "skywalker_x8", "aerosonde"];

export const MA_PLUGINS: readonly string[] = [
  "",
  "waypoint",
  "formation",
  "flocking",
  "bt_mission",
  "coop_strike",
  "fpv_terminal",
  "hold",
];

export const FA_PLUGINS: readonly string[] = ["", "dof6_pid", "dof6_3loop"];

export const PAYLOAD_TYPES: readonly ScenarioPayloadType[] = [
  "camera",
  "jammer",
  "aam_short",
  "agm_short",
  "fpv",
];

export const PAYLOAD_TYPE_LABELS: Record<ScenarioPayloadType, string> = {
  camera: "EO/IR 카메라",
  jammer: "재머",
  aam_short: "단거리 공대공 (AAM)",
  agm_short: "단거리 공대지 (AGM)",
  fpv: "자폭 드론 (FPV)",
};

const WEAPON_PAYLOAD_TYPES = new Set<ScenarioPayloadType>(["aam_short", "agm_short", "fpv"]);

export function isWeaponPayloadType(t: ScenarioPayloadType): boolean {
  return WEAPON_PAYLOAD_TYPES.has(t);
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
    ? { lat_deg: Number(point.lat_deg.toFixed(6)), lon_deg: Number(point.lon_deg.toFixed(6)), alt_m: point.alt_m ?? (kind === "uav" || kind === "air_target" || kind === "fpv" ? 1000 : 0) }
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

/** 기존 탑재장비와 겹치지 않는 페이로드 ID 제안 */
export function nextPayloadId(payloads: readonly ScenarioPayloadSpec[], type: ScenarioPayloadType): string {
  const prefix = type === "camera" ? "cam" : type === "jammer" ? "jam" : "sta";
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
  }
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

/** 시나리오 실시간 유효성 검증 (scenario.schema.json + DEC-050 + DEC-138) */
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

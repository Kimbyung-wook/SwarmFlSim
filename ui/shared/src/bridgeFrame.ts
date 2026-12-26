// IMP-UI-101, IMP-MON-031: 브리지 프로토콜 v1 단일 바이너리 코덱 + RBAC·get 확장 (OPN-032, DEC-020, DEC-027, docs/63)
// 바이너리: uint16 키 길이 | 키 | uint16 인코딩 길이 | 인코딩 | 페이로드 (little-endian).
// 텍스트(JSON): hello / sub / unsub / get / status / welcome / error / get_reply / status_reply
import { BRIDGE_DEFAULT_URL } from "./bridgeUrl";

export const BRIDGE_PROTOCOL = 1;
export const PROTOBUF_ENCODING_PREFIX = "application/protobuf;";
export { BRIDGE_DEFAULT_URL };

export interface BusFrame {
  key: string;
  encoding: string;
  payload: Uint8Array;
}

export class FrameError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "FrameError";
  }
}

/** 표준 4종 RBAC 역할 (docs/63_ui_rbac_design.md §1.1) */
export type BridgeRole = "admin" | "operator" | "approver" | "observer";
/** 하위 호환 별칭 "control" 포함 입력 역할 */
export type BridgeRoleInput = BridgeRole | "control";

export type BridgePermission =
  | "sim_load"
  | "sim_fault"
  | "sim_run"
  | "set_params"
  | "c2_task"
  | "c2_approval"
  | "mp_plan"
  | "bus_get";

export const BRIDGE_ROLES: readonly BridgeRole[] = ["admin", "operator", "approver", "observer"];

export const ROLE_LABELS: Record<BridgeRole, string> = {
  admin: "관리자",
  operator: "임무 통제관",
  approver: "교전 승인관",
  observer: "관찰자",
};

export const ROLE_PERMISSIONS: Record<BridgeRole, readonly BridgePermission[]> = {
  admin: ["sim_load", "sim_fault", "sim_run", "set_params", "c2_task", "c2_approval", "mp_plan", "bus_get"],
  operator: ["sim_run", "set_params", "c2_task", "mp_plan", "bus_get"],
  approver: ["c2_approval", "bus_get"],
  observer: ["bus_get"],
};

/** 역할 문자열 정규화 ("control" → "admin"). 허용 외 값은 null */
export function normalizeBridgeRole(raw: string | null | undefined): BridgeRole | null {
  if (!raw) return null;
  const v = raw.trim().toLowerCase();
  if (v === "control" || v === "admin") return "admin";
  if (v === "operator" || v === "approver" || v === "observer") return v;
  return null;
}

export function hasPermission(permissions: ReadonlySet<BridgePermission> | readonly BridgePermission[], perm: BridgePermission): boolean {
  return Array.isArray(permissions) ? permissions.includes(perm) : (permissions as ReadonlySet<BridgePermission>).has(perm);
}

export type BridgeErrorCode = "bad_request" | "forbidden" | "unsupported";

export interface GetReplySample {
  key: string;
  encoding: string;
  payload_b64: string;
}

export type ClientMessage =
  | { op: "hello"; client: string; role: BridgeRoleInput; gcs?: string; operator?: string }
  | { op: "sub"; id: number; key: string; max_hz: number }
  | { op: "unsub"; id: number }
  | { op: "get"; type?: "get"; id: string; key: string; timeout_ms?: number }
  | { op: "status" };

export type WelcomeMessage = {
  op: "welcome";
  protocol: number;
  contract: string;
  role?: BridgeRole;
  operator?: string;
  gcs?: string | null;
  permissions?: BridgePermission[];
};

export type ErrorMessage = {
  op: "error";
  type?: "error";
  code: BridgeErrorCode | string;
  role?: BridgeRole;
  key?: string;
  msg: string;
};

export type GetReplyMessage = {
  op: "get_reply";
  type?: "get_reply";
  id: string;
  key: string;
  samples: GetReplySample[];
};

export type StatusReplyMessage = {
  op: "status_reply";
  type?: "status_reply";
  role?: BridgeRole;
  operator?: string;
  permissions?: BridgePermission[];
  published?: number;
  denied?: number;
};

export type ServerMessage = WelcomeMessage | ErrorMessage | GetReplyMessage | StatusReplyMessage;

const utf8 = new TextEncoder();
const utf8d = new TextDecoder("utf-8", { fatal: true });

export function encodeFrame(key: string, encoding: string, payload: Uint8Array): Uint8Array<ArrayBuffer> {
  const k = utf8.encode(key);
  const e = utf8.encode(encoding);
  if (k.length > 0xffff || e.length > 0xffff) throw new RangeError("키 또는 인코딩이 65535바이트를 넘는다");
  const out = new Uint8Array(4 + k.length + e.length + payload.length);
  const dv = new DataView(out.buffer);
  dv.setUint16(0, k.length, true);
  out.set(k, 2);
  dv.setUint16(2 + k.length, e.length, true);
  out.set(e, 4 + k.length);
  out.set(payload, 4 + k.length + e.length);
  return out;
}

export function encodeBusFrame(f: BusFrame): Uint8Array<ArrayBuffer> {
  return encodeFrame(f.key, f.encoding, f.payload);
}

/** 페이로드는 입력 버퍼를 공유한다(복사하지 않음) */
export function decodeFrame(data: ArrayBuffer | Uint8Array): BusFrame {
  const u8 = data instanceof Uint8Array ? data : new Uint8Array(data);
  const dv = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
  if (u8.length < 4) throw new FrameError("프레임이 짧다");
  const klen = dv.getUint16(0, true);
  if (2 + klen + 2 > u8.length) throw new FrameError("키 길이가 프레임을 넘는다");
  const elen = dv.getUint16(2 + klen, true);
  const end = 4 + klen + elen;
  if (end > u8.length) throw new FrameError("인코딩 길이가 프레임을 넘는다");
  let key: string;
  let encoding: string;
  try {
    key = utf8d.decode(u8.subarray(2, 2 + klen));
    encoding = utf8d.decode(u8.subarray(4 + klen, end));
  } catch {
    throw new FrameError("UTF-8이 아니다");
  }
  if (!key) throw new FrameError("빈 키");
  return { key, encoding, payload: u8.subarray(end) };
}

/** `application/protobuf;swarm.v1.LinkOutcome` → `swarm.v1.LinkOutcome`. 형식이 다르면 undefined */
export function protobufTypeName(encoding: string): string | undefined {
  return encoding.startsWith(PROTOBUF_ENCODING_PREFIX) ? encoding.slice(PROTOBUF_ENCODING_PREFIX.length) : undefined;
}

/** Base64 → Uint8Array (브라우저·Node 공용) */
export function decodeBase64(b64: string): Uint8Array {
  if (!b64) return new Uint8Array();
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

/** Uint8Array → Base64 (브라우저·Node 공용) */
export function encodeBase64(bytes: Uint8Array): string {
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin);
}

/** 서버 텍스트 프레임 해석 (엄격: 형식이 틀리면 FrameError) */
export function parseServerMsg(text: string): ServerMessage {
  let v: unknown;
  try {
    v = JSON.parse(text);
  } catch {
    throw new FrameError("JSON이 아니다");
  }
  if (typeof v !== "object" || v === null) throw new FrameError("객체가 아니다");
  const o = v as Record<string, unknown>;
  const op = typeof o.op === "string" ? o.op : typeof o.type === "string" ? o.type : "";
  if (op === "welcome" && typeof o.protocol === "number") {
    const out: WelcomeMessage = { op: "welcome", protocol: o.protocol, contract: String(o.contract ?? "") };
    const role = typeof o.role === "string" ? normalizeBridgeRole(o.role) : null;
    if (role) out.role = role;
    if (typeof o.operator === "string") out.operator = o.operator;
    if (o.gcs === null || typeof o.gcs === "string") out.gcs = o.gcs;
    if (Array.isArray(o.permissions)) out.permissions = o.permissions.filter((p): p is BridgePermission => typeof p === "string");
    return out;
  }
  if (op === "error") {
    const out: ErrorMessage = { op: "error", code: String(o.code ?? ""), msg: String(o.msg ?? "") };
    if (o.type === "error") out.type = "error";
    const role = typeof o.role === "string" ? normalizeBridgeRole(o.role) : null;
    if (role) out.role = role;
    if (typeof o.key === "string") out.key = o.key;
    return out;
  }
  if (op === "get_reply" && typeof o.id === "string") {
    const samples: GetReplySample[] = Array.isArray(o.samples)
      ? o.samples
          .filter((s): s is Record<string, unknown> => typeof s === "object" && s !== null)
          .map((s) => ({
            key: String(s.key ?? ""),
            encoding: String(s.encoding ?? ""),
            payload_b64: String(s.payload_b64 ?? ""),
          }))
      : [];
    return {
      op: "get_reply",
      ...(o.type === "get_reply" ? { type: "get_reply" as const } : {}),
      id: o.id,
      key: String(o.key ?? ""),
      samples,
    };
  }
  if (op === "status_reply") {
    return {
      op: "status_reply",
      ...(o.type === "status_reply" ? { type: "status_reply" as const } : {}),
      ...(typeof o.role === "string" && normalizeBridgeRole(o.role) ? { role: normalizeBridgeRole(o.role)! } : {}),
      ...(typeof o.operator === "string" ? { operator: o.operator } : {}),
      ...(Array.isArray(o.permissions) ? { permissions: o.permissions.filter((p): p is BridgePermission => typeof p === "string") } : {}),
      ...(typeof o.published === "number" ? { published: o.published } : {}),
      ...(typeof o.denied === "number" ? { denied: o.denied } : {}),
    };
  }
  throw new FrameError(`알 수 없는 op: ${String(o.op ?? o.type)}`);
}

/** 서버 텍스트 프레임 해석 (관대: 형식이 틀리면 null) */
export function parseServerMessage(text: string): ServerMessage | null {
  try {
    return parseServerMsg(text);
  } catch {
    return null;
  }
}

/** Zenoh 키 표현식 일치. `*`는 한 마디, `**`는 0개 이상 마디 (swarm_api.keys.keyexpr_matches와 같음) */
export function keyexprMatches(expr: string, key: string): boolean {
  const e = expr.split("/");
  const k = key.split("/");
  const match = (i: number, j: number): boolean => {
    if (i === e.length) return j === k.length;
    if (e[i] === "**") {
      for (let jj = j; jj <= k.length; jj++) if (match(i + 1, jj)) return true;
      return false;
    }
    if (j === k.length) return false;
    return (e[i] === "*" || e[i] === k[j]) && match(i + 1, j + 1);
  };
  return match(0, 0);
}

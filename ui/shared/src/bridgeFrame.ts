// IMP-UI-101, IMP-UI-105, IMP-MON-031, IMP-MON-032: 브리지 프로토콜 v1/v2 단일 바이너리 코덱 + RBAC·get·sub_ack·topic_def (OPN-032, OPN-033, DEC-020, DEC-027, docs/63, docs/65 §3)
// v1 (LE): uint16 key_len | key | uint16 enc_len | enc | payload
// v2 (BE): uint8 ver=2 | uint16 sub_id BE | uint8 flags | [HAS_KEY: klen BE + key + elen BE + enc | HAS_TOPIC_ID: topic_id BE] | payload
// 텍스트(JSON): hello / sub / unsub / get / status / welcome / error / get_reply / status_reply / sub_ack / topic_def
import { BRIDGE_DEFAULT_URL } from "./bridgeUrl";

export const BRIDGE_PROTOCOL = 1;
export const BRIDGE_PROTOCOL_V2 = 2;
export const PROTOBUF_ENCODING_PREFIX = "application/protobuf;";
export { BRIDGE_DEFAULT_URL };

/** v2 프레임 flags 비트 (docs/65 §3.2) */
export const BRIDGE_FLAG_HAS_KEY = 0x01;
export const BRIDGE_FLAG_HAS_TOPIC_ID = 0x02;
export const BRIDGE_FLAG_COMPRESSED = 0x04;
export const BRIDGE_FLAG_DROPPED_BEFORE = 0x08;
export const BRIDGE_FLAG_AGGREGATED = 0x10;
export const BRIDGE_FLAG_RESERVED = 0xe0;

export interface BusFrame {
  key: string;
  encoding: string;
  payload: Uint8Array;
}

export interface V2DecodedFrame {
  subId: number;
  flags: number;
  topicId?: number;
  key?: string;
  encoding?: string;
  payload: Uint8Array;
  compressed: boolean;
  droppedBefore: boolean;
  aggregated: boolean;
}

export interface ResolvedV2Frame extends BusFrame {
  subId: number;
  flags: number;
  topicId?: number;
  compressed: boolean;
  droppedBefore: boolean;
  aggregated: boolean;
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

/** 프로토콜 협상 (docs/65 §3.3): 생략/1 → 1, 2 이상 → 2 */
export function negotiateProtocol(requested?: number): 1 | 2 {
  if (requested !== undefined && requested >= BRIDGE_PROTOCOL_V2) return BRIDGE_PROTOCOL_V2;
  return BRIDGE_PROTOCOL;
}

export type BridgeErrorCode = "bad_request" | "forbidden" | "unsupported";

export interface GetReplySample {
  key: string;
  encoding: string;
  payload_b64: string;
}

export type ClientMessage =
  | { op: "hello"; protocol?: number; client: string; role: BridgeRoleInput; gcs?: string; operator?: string }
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

/** v2 구독 수락 응답 (docs/65 §3.2) */
export type SubAckMessage = {
  op: "sub_ack";
  id: number;
  sub_id: number;
  key: string;
  encoding?: string;
  wildcard?: boolean;
};

/** v2 와일드카드 토픽 인턴 정의 (docs/65 §3.2) */
export type TopicDefMessage = {
  op: "topic_def";
  topic_id: number;
  key: string;
  encoding: string;
};

export type ServerMessage =
  | WelcomeMessage
  | ErrorMessage
  | GetReplyMessage
  | StatusReplyMessage
  | SubAckMessage
  | TopicDefMessage;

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

/** v2 바이너리 프레임 인코딩 (Big-Endian, docs/65 §3.2) */
export function encodeFrameV2(
  subId: number,
  payload: Uint8Array,
  opts: { flags?: number; key?: string; encoding?: string; topicId?: number } = {},
): Uint8Array<ArrayBuffer> {
  if (!Number.isInteger(subId) || subId < 0 || subId > 0xffff) {
    throw new RangeError("sub_id는 0..65535 정수여야 한다");
  }
  let flags = (opts.flags ?? 0) & ~BRIDGE_FLAG_RESERVED;
  let ext: Uint8Array | null = null;
  if (opts.key !== undefined) {
    flags |= BRIDGE_FLAG_HAS_KEY;
    flags &= ~BRIDGE_FLAG_HAS_TOPIC_ID;
    const k = utf8.encode(opts.key);
    const e = utf8.encode(opts.encoding ?? "");
    if (k.length > 0xffff || e.length > 0xffff) throw new RangeError("키 또는 인코딩이 65535바이트를 넘는다");
    ext = new Uint8Array(4 + k.length + e.length);
    const edv = new DataView(ext.buffer);
    edv.setUint16(0, k.length, false);
    ext.set(k, 2);
    edv.setUint16(2 + k.length, e.length, false);
    ext.set(e, 4 + k.length);
  } else if (opts.topicId !== undefined) {
    if (!Number.isInteger(opts.topicId) || opts.topicId < 0 || opts.topicId > 0xffff) {
      throw new RangeError("topic_id는 0..65535 정수여야 한다");
    }
    flags |= BRIDGE_FLAG_HAS_TOPIC_ID;
    flags &= ~BRIDGE_FLAG_HAS_KEY;
    ext = new Uint8Array(2);
    new DataView(ext.buffer).setUint16(0, opts.topicId, false);
  }
  const extLen = ext ? ext.length : 0;
  const out = new Uint8Array(4 + extLen + payload.length);
  const dv = new DataView(out.buffer);
  out[0] = BRIDGE_PROTOCOL_V2;
  dv.setUint16(1, subId, false);
  out[3] = flags;
  if (ext) out.set(ext, 4);
  out.set(payload, 4 + extLen);
  return out;
}

/** v2 바이너리 프레임 무상태 디코딩 (Big-Endian, docs/65 §3.2) */
export function decodeFrameV2(data: ArrayBuffer | Uint8Array): V2DecodedFrame {
  const u8 = data instanceof Uint8Array ? data : new Uint8Array(data);
  if (u8.length < 4) throw new FrameError("v2 프레임이 짧다");
  const ver = u8[0];
  if (ver !== BRIDGE_PROTOCOL_V2) throw new FrameError(`지원하지 않는 v2 버전: ${ver}`);
  const dv = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
  const subId = dv.getUint16(1, false);
  const flags = u8[3];
  const hasKey = (flags & BRIDGE_FLAG_HAS_KEY) !== 0;
  const hasTopicId = (flags & BRIDGE_FLAG_HAS_TOPIC_ID) !== 0;
  if (hasKey && hasTopicId) throw new FrameError("v2 flags: HAS_KEY와 HAS_TOPIC_ID는 동시에 설정할 수 없다");

  let off = 4;
  let key: string | undefined;
  let encoding: string | undefined;
  let topicId: number | undefined;

  if (hasKey) {
    if (off + 4 > u8.length) throw new FrameError("v2 HAS_KEY 헤더가 짧다");
    const klen = dv.getUint16(off, false);
    off += 2;
    if (off + klen + 2 > u8.length) throw new FrameError("v2 키 길이가 프레임을 넘는다");
    const kBytes = u8.subarray(off, off + klen);
    off += klen;
    const elen = dv.getUint16(off, false);
    off += 2;
    if (off + elen > u8.length) throw new FrameError("v2 인코딩 길이가 프레임을 넘는다");
    const eBytes = u8.subarray(off, off + elen);
    off += elen;
    try {
      key = utf8d.decode(kBytes);
      encoding = utf8d.decode(eBytes);
    } catch {
      throw new FrameError("v2 UTF-8이 아니다");
    }
    if (!key) throw new FrameError("v2 빈 키");
  } else if (hasTopicId) {
    if (off + 2 > u8.length) throw new FrameError("v2 topic_id가 짧다");
    topicId = dv.getUint16(off, false);
    off += 2;
  }

  return {
    subId,
    flags,
    topicId,
    key,
    encoding,
    payload: u8.subarray(off),
    compressed: (flags & BRIDGE_FLAG_COMPRESSED) !== 0,
    droppedBefore: (flags & BRIDGE_FLAG_DROPPED_BEFORE) !== 0,
    aggregated: (flags & BRIDGE_FLAG_AGGREGATED) !== 0,
  };
}

/** v2 세션 상태 디코더: sub_ack 테이블 + topic_def 인턴 테이블 O(1) 조회 */
export class BridgeV2Decoder {
  private readonly subTable = new Map<number, { key: string; encoding: string }>();
  private readonly topicTable = new Map<number, { key: string; encoding: string }>();

  registerSubAck(subId: number, key: string, encoding = ""): void {
    this.subTable.set(subId, { key, encoding });
  }

  removeSub(subId: number): void {
    this.subTable.delete(subId);
  }

  registerTopicDef(topicId: number, key: string, encoding: string): void {
    this.topicTable.set(topicId, { key, encoding });
  }

  hasSub(subId: number): boolean {
    return this.subTable.has(subId);
  }

  hasTopic(topicId: number): boolean {
    return this.topicTable.has(topicId);
  }

  get subCount(): number {
    return this.subTable.size;
  }

  get topicCount(): number {
    return this.topicTable.size;
  }

  clear(): void {
    this.subTable.clear();
    this.topicTable.clear();
  }

  decode(data: ArrayBuffer | Uint8Array): ResolvedV2Frame {
    const f = decodeFrameV2(data);
    let key = f.key;
    let encoding = f.encoding;
    if (key !== undefined && f.subId > 0) {
      // 단일 고정 키 구독의 첫 프레임(HAS_KEY)에서 받은 (key, encoding)을 sub_id 테이블에 캐시한다.
      // 이후 프레임은 순수 4 B 헤더(flags=0x00)로 O(1) 조회된다.
      this.subTable.set(f.subId, { key, encoding: encoding ?? "" });
    } else if (key === undefined && f.topicId !== undefined) {
      const entry = this.topicTable.get(f.topicId);
      if (!entry) throw new FrameError(`알 수 없는 topic_id: ${f.topicId}`);
      key = entry.key;
      encoding = entry.encoding;
    } else if (key === undefined) {
      const sub = this.subTable.get(f.subId);
      if (!sub) throw new FrameError(`알 수 없는 sub_id: ${f.subId}`);
      key = sub.key;
      encoding = sub.encoding;
    }
    return {
      key,
      encoding: encoding ?? "",
      payload: f.payload,
      subId: f.subId,
      flags: f.flags,
      topicId: f.topicId,
      compressed: f.compressed,
      droppedBefore: f.droppedBefore,
      aggregated: f.aggregated,
    };
  }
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
  if (op === "sub_ack" && typeof o.sub_id === "number") {
    return {
      op: "sub_ack",
      id: typeof o.id === "number" ? o.id : o.sub_id,
      sub_id: o.sub_id,
      key: String(o.key ?? ""),
      ...(typeof o.encoding === "string" ? { encoding: o.encoding } : {}),
      ...(typeof o.wildcard === "boolean" ? { wildcard: o.wildcard } : {}),
    };
  }
  if (op === "topic_def" && typeof o.topic_id === "number" && typeof o.key === "string") {
    return {
      op: "topic_def",
      topic_id: o.topic_id,
      key: o.key,
      encoding: String(o.encoding ?? ""),
    };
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

// IMP-UI-024, IMP-UI-102, IMP-UI-105: BusTransport의 WebSocket 브리지 구현 (v1/v2 협상 + v1 폴백, DEC-020, DEC-027, OPN-033, docs/63, docs/65 §3)
// - hello에 role·operator·(v2 요청 시 protocol=2) 포함, welcome의 protocol/role/permissions 저장
// - v2: sub_ack/topic_def 인턴 테이블 + sub_id O(1) 분배 + DROPPED_BEFORE 알림
// - v1 구 브리지 접속 시 welcome.protocol=1 다운협상 및 hello 거부 시 1회 자동 v1 폴백
import type { BusTransport, SubscribeOptions, TransportCallback } from "./busSource";
import {
  BRIDGE_PROTOCOL,
  BRIDGE_PROTOCOL_V2,
  BridgeV2Decoder,
  ROLE_PERMISSIONS,
  decodeFrame,
  encodeFrame,
  encodeFrameV2,
  keyexprMatches,
  normalizeBridgeRole,
  parseServerMessage,
  type BridgeErrorCode,
  type BridgePermission,
  type BridgeRole,
  type BridgeRoleInput,
  type ClientMessage,
  type GetReplySample,
  type WelcomeMessage,
} from "./bridgeFrame";

/** 시험에서 바꿔 끼울 수 있게 쓰는 WebSocket의 최소 부분 */
export interface WebSocketLike {
  binaryType: string;
  readonly readyState: number;
  send(data: string | Uint8Array): void;
  close(code?: number, reason?: string): void;
  onopen: ((ev: unknown) => void) | null;
  onmessage: ((ev: { data: unknown }) => void) | null;
  onclose: ((ev: { code: number; reason: string }) => void) | null;
  onerror: ((ev: unknown) => void) | null;
}

export type BridgeState = "connecting" | "open" | "closed";

export interface WelcomeInfo {
  protocol: number;
  contract: string;
  role: BridgeRole;
  operator: string;
  permissions: BridgePermission[];
}

export interface BridgeErrorDetail {
  role?: BridgeRole;
  key?: string;
}

export interface BridgeTransportOptions {
  url: string;
  client: string;
  role: BridgeRoleInput;
  operator?: string;
  gcs?: string;
  /** 요청할 브리지 프로토콜 버전 (1 또는 2). 미지정 시 하위 호환을 위해 1 (App은 parseProtocol 기본 2 전달) */
  protocol?: 1 | 2;
  /** 끊긴 뒤 다시 붙는 간격(ms). 0이면 다시 붙지 않는다 */
  reconnectMs: number;
  helloTimeoutMs: number;
  socketFactory: (url: string) => WebSocketLike;
  onState?: (s: BridgeState, detail?: string) => void;
  onWelcome?: (info: WelcomeInfo) => void;
  onDroppedBefore?: (key: string) => void;
  onError?: (code: BridgeErrorCode | "protocol" | string, msg: string, detail?: BridgeErrorDetail) => void;
}

const DEFAULTS = {
  role: "admin" as BridgeRoleInput,
  reconnectMs: 2000,
  helloTimeoutMs: 5000,
  socketFactory: (url: string) => new WebSocket(url) as unknown as WebSocketLike,
};

interface ServerSub {
  id: number;
  key: string;
  maxHz: number;
  cbs: Set<TransportCallback>;
}

interface PendingGet {
  key: string;
  resolve: (samples: GetReplySample[]) => void;
  reject: (err: Error) => void;
  timer: ReturnType<typeof setTimeout>;
}

export class BridgeTransport implements BusTransport {
  private readonly opts: BridgeTransportOptions;
  private ws: WebSocketLike | null = null;
  private ready = false;
  private stopped = false;
  private nextId = 1;
  private nextGetId = 1;
  private readonly subs = new Map<string, ServerSub>();
  private readonly pendingGets = new Map<string, PendingGet>();
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private helloTimer: ReturnType<typeof setTimeout> | null = null;
  private firstOpen: { resolve: () => void; reject: (e: Error) => void } | null = null;
  private _effectiveRole: BridgeRole;
  private _permissions: Set<BridgePermission>;
  private _operator: string;
  private requestedProtocol: 1 | 2;
  private _activeProtocol: 1 | 2 = 1;
  private v2TriedFallback = false;
  private readonly v2Decoder = new BridgeV2Decoder();
  private readonly subIdToSub = new Map<number, ServerSub>();
  /** 받은 바이너리 프레임 수, 해석 실패 수, DROPPED_BEFORE 감지 수 */
  received = 0;
  malformed = 0;
  droppedBeforeCount = 0;

  constructor(opts: Partial<BridgeTransportOptions> & Pick<BridgeTransportOptions, "url" | "client">) {
    this.opts = { ...DEFAULTS, ...opts };
    this._effectiveRole = normalizeBridgeRole(this.opts.role) ?? "observer";
    this._permissions = new Set(ROLE_PERMISSIONS[this._effectiveRole]);
    this._operator = this.opts.operator ?? this.opts.client;
    this.requestedProtocol = this.opts.protocol ?? 1;
  }

  get activeProtocol(): 1 | 2 {
    return this._activeProtocol;
  }

  get isOpen(): boolean {
    return this.ready;
  }

  get effectiveRole(): BridgeRole {
    return this._effectiveRole;
  }

  get permissions(): ReadonlySet<BridgePermission> {
    return this._permissions;
  }

  get operator(): string {
    return this._operator;
  }

  /** 첫 welcome에서 끝난다. 첫 접속이 실패하면 거부하되 reconnectMs > 0이면 계속 다시 붙는다 */
  open(): Promise<void> {
    this.stopped = false;
    return new Promise((resolve, reject) => {
      this.firstOpen = { resolve, reject };
      this.dial();
    });
  }

  subscribe(key: string, cb: TransportCallback, opts?: SubscribeOptions): () => void {
    const maxHz = opts?.maxHz ?? 0;
    let s = this.subs.get(key);
    if (!s) {
      s = { id: this.nextId++, key, maxHz, cbs: new Set() };
      this.subs.set(key, s);
      if (this.ready) this.sendJson({ op: "sub", id: s.id, key, max_hz: maxHz });
    } else if (maxHz === 0 ? s.maxHz !== 0 : s.maxHz !== 0 && maxHz > s.maxHz) {
      // 같은 키를 더 높은 주기로 원하면 서버 구독을 바꾼다
      s.maxHz = maxHz;
      if (this.ready) {
        this.sendJson({ op: "unsub", id: s.id });
        s.id = this.nextId++;
        this.sendJson({ op: "sub", id: s.id, key, max_hz: maxHz });
      }
    }
    s.cbs.add(cb);
    const sub = s;
    return () => {
      sub.cbs.delete(cb);
      if (sub.cbs.size === 0 && this.subs.get(key) === sub) {
        this.subs.delete(key);
        if (this.ready) this.sendJson({ op: "unsub", id: sub.id });
      }
    };
  }

  put(key: string, payload: Uint8Array, encoding: string): void {
    if (!this.ready || !this.ws) throw new Error("브리지에 연결되어 있지 않다");
    if (this._activeProtocol === BRIDGE_PROTOCOL_V2) {
      this.ws.send(encodeFrameV2(0, payload, { key, encoding }));
    } else {
      this.ws.send(encodeFrame(key, encoding, payload));
    }
  }

  /** 브리지 get 조회 프록시 (docs/63 §3.3). timeoutMs는 100~10000 범위로 클램프 */
  requestGet(key: string, timeoutMs = 2000): Promise<GetReplySample[]> {
    if (!this.ready || !this.ws) return Promise.reject(new Error("브리지에 연결되어 있지 않다"));
    const clamped = Math.max(100, Math.min(10000, Math.round(timeoutMs)));
    const id = `req-${this.nextGetId++}`;
    return new Promise<GetReplySample[]>((resolve, reject) => {
      const timer = setTimeout(() => {
        if (this.pendingGets.delete(id)) {
          reject(new Error(`브리지 get 시간 초과: ${key} (${clamped}ms)`));
        }
      }, clamped + 500);
      this.pendingGets.set(id, { key, resolve, reject, timer });
      this.sendJson({ op: "get", type: "get", id, key, timeout_ms: clamped });
    });
  }

  close(): void {
    this.stopped = true;
    this.clearTimers();
    this.failAllGets("브리지 연결 종료");
    const ws = this.ws;
    this.ws = null;
    this.ready = false;
    if (ws) {
      ws.onclose = ws.onmessage = ws.onerror = ws.onopen = null;
      ws.close(1000, "client close");
    }
    this.subs.clear();
    this.subIdToSub.clear();
    this.v2Decoder.clear();
    this.failFirst("closed");
    this.opts.onState?.("closed", "닫음");
  }

  private dial(): void {
    this.clearTimers();
    this.v2Decoder.clear();
    this.subIdToSub.clear();
    this.opts.onState?.("connecting", this.opts.url);
    let ws: WebSocketLike;
    try {
      ws = this.opts.socketFactory(this.opts.url);
    } catch (e) {
      this.lost(String(e instanceof Error ? e.message : e));
      return;
    }
    this.ws = ws;
    ws.binaryType = "arraybuffer";
    ws.onopen = () => {
      const hello: Extract<ClientMessage, { op: "hello" }> = {
        op: "hello",
        client: this.opts.client,
        role: this.opts.role,
      };
      if (this.requestedProtocol === BRIDGE_PROTOCOL_V2) hello.protocol = BRIDGE_PROTOCOL_V2;
      if (this.opts.gcs) hello.gcs = this.opts.gcs;
      if (this.opts.operator) hello.operator = this.opts.operator;
      this.sendJson(hello);
      this.helloTimer = setTimeout(() => {
        this.opts.onError?.("protocol", "welcome 시간 초과");
        ws.close(4000, "welcome timeout");
      }, this.opts.helloTimeoutMs);
    };
    ws.onmessage = (ev) => this.onMessage(ev.data);
    ws.onerror = () => {
      /* onclose가 뒤따른다 */
    };
    ws.onclose = (ev) => {
      if (this.ws !== ws) return;
      this.ws = null;
      this.lost(ev.reason || `연결 끊김 (${ev.code})`);
    };
  }

  private onMessage(data: unknown): void {
    if (typeof data === "string") {
      const m = parseServerMessage(data);
      if (!m) {
        this.opts.onError?.("protocol", `알 수 없는 제어 프레임: ${data.slice(0, 80)}`);
      } else if (m.op === "welcome") {
        this.onWelcome(m);
      } else if (m.op === "sub_ack") {
        this.v2Decoder.registerSubAck(m.sub_id, m.key, m.encoding ?? "");
        const local = [...this.subs.values()].find((s) => s.id === m.id);
        if (local) this.subIdToSub.set(m.sub_id, local);
      } else if (m.op === "topic_def") {
        this.v2Decoder.registerTopicDef(m.topic_id, m.key, m.encoding);
      } else if (m.op === "get_reply") {
        const pending = this.pendingGets.get(m.id);
        if (pending) {
          clearTimeout(pending.timer);
          this.pendingGets.delete(m.id);
          pending.resolve(m.samples);
        }
      } else if (m.op === "error") {
        // v2 협상을 거부하는 구 v1 브리지: 1회 자동으로 v1 폴백 재시도
        if (!this.ready && this.requestedProtocol === BRIDGE_PROTOCOL_V2 && !this.v2TriedFallback && (m.code === "bad_request" || m.code === "unsupported")) {
          this.v2TriedFallback = true;
          this.requestedProtocol = 1;
          this._activeProtocol = 1;
          const old = this.ws;
          this.ws = null;
          if (old) {
            old.onclose = old.onmessage = old.onerror = old.onopen = null;
            old.close(1000, "v1 fallback");
          }
          this.dial();
          return;
        }
        if (m.key && m.code === "forbidden") {
          for (const [id, pending] of this.pendingGets) {
            if (pending.key === m.key) {
              clearTimeout(pending.timer);
              this.pendingGets.delete(id);
              pending.reject(new Error(`${m.code}: ${m.msg}`));
            }
          }
        }
        this.opts.onError?.(m.code, m.msg, { role: m.role, key: m.key });
        if (!this.ready) this.failFirst(`${m.code}: ${m.msg}`);
      }
      return;
    }
    if (!(data instanceof ArrayBuffer || data instanceof Uint8Array)) return;
    if (this._activeProtocol === BRIDGE_PROTOCOL_V2) {
      let vf;
      try {
        vf = this.v2Decoder.decode(data);
      } catch {
        this.malformed++;
        return;
      }
      this.received++;
      if (vf.droppedBefore) {
        this.droppedBeforeCount++;
        this.opts.onDroppedBefore?.(vf.key);
      }
      const direct = vf.subId > 0 ? this.subIdToSub.get(vf.subId) : undefined;
      if (direct) {
        for (const cb of direct.cbs) cb(vf.payload, vf.key, vf.encoding);
        return;
      }
      for (const s of this.subs.values()) {
        if (!keyexprMatches(s.key, vf.key)) continue;
        for (const cb of s.cbs) cb(vf.payload, vf.key, vf.encoding);
      }
      return;
    }
    let f;
    try {
      f = decodeFrame(data);
    } catch {
      this.malformed++;
      return;
    }
    this.received++;
    for (const s of this.subs.values()) {
      if (!keyexprMatches(s.key, f.key)) continue;
      for (const cb of s.cbs) cb(f.payload, f.key, f.encoding);
    }
  }

  private onWelcome(m: WelcomeMessage): void {
    if (this.helloTimer) clearTimeout(this.helloTimer);
    this.helloTimer = null;
    if (this.requestedProtocol === 1 ? m.protocol !== BRIDGE_PROTOCOL : m.protocol !== BRIDGE_PROTOCOL && m.protocol !== BRIDGE_PROTOCOL_V2) {
      this.opts.onError?.("protocol", `브리지 프로토콜 ${m.protocol}은 지원하지 않는다 (필요: ${this.requestedProtocol === 1 ? "1" : "1 또는 2"})`);
      this.failFirst(`protocol ${m.protocol}`);
      this.stopped = true;
      this.ws?.close(1002, "protocol mismatch");
      return;
    }
    this._activeProtocol = m.protocol === BRIDGE_PROTOCOL_V2 ? BRIDGE_PROTOCOL_V2 : BRIDGE_PROTOCOL;
    const role = m.role ?? normalizeBridgeRole(this.opts.role) ?? "observer";
    const permissions: BridgePermission[] = m.permissions ?? [...ROLE_PERMISSIONS[role]];
    const operator = m.operator ?? this.opts.operator ?? this.opts.client;
    this._effectiveRole = role;
    this._permissions = new Set(permissions);
    this._operator = operator;

    this.ready = true;
    for (const s of this.subs.values()) this.sendJson({ op: "sub", id: s.id, key: s.key, max_hz: s.maxHz });
    this.opts.onWelcome?.({ protocol: m.protocol, contract: m.contract, role, operator, permissions });
    this.opts.onState?.("open", `계약 ${m.contract} · ${role} · v${this._activeProtocol}`);
    const first = this.firstOpen;
    this.firstOpen = null;
    first?.resolve();
  }

  private lost(reason: string): void {
    this.ready = false;
    if (this.helloTimer) clearTimeout(this.helloTimer);
    this.helloTimer = null;
    this.failAllGets(reason);
    this.failFirst(reason);
    if (this.stopped) return;
    this.opts.onState?.(this.opts.reconnectMs > 0 ? "connecting" : "closed", reason);
    if (this.opts.reconnectMs > 0) this.reconnectTimer = setTimeout(() => this.dial(), this.opts.reconnectMs);
  }

  private failFirst(reason: string): void {
    const first = this.firstOpen;
    this.firstOpen = null;
    first?.reject(new Error(`브리지 ${this.opts.url}: ${reason}`));
  }

  private failAllGets(reason: string): void {
    for (const p of this.pendingGets.values()) {
      clearTimeout(p.timer);
      p.reject(new Error(`브리지 get 실패: ${reason}`));
    }
    this.pendingGets.clear();
  }

  private sendJson(m: ClientMessage): void {
    this.ws?.send(JSON.stringify(m));
  }

  private clearTimers(): void {
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    if (this.helloTimer) clearTimeout(this.helloTimer);
    this.reconnectTimer = this.helloTimer = null;
  }
}

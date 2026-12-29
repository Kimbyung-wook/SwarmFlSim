// IMP-MON-003, IMP-MON-032: 프레임 소스 추상화와 브리지 WebSocket 클라이언트 (v1/v2 협상 + v1 폴백 + 온디맨드 드릴다운) (REQ-UI-005, OPN-033, OPN-034, DEC-027, docs/65 §3~§4)
// 모니터는 관전자(observer)로 접속하고 발행하지 않는다.
import type { BusFrame, ClientMsg, ServerMsg } from "./frame";
import { BRIDGE_PROTOCOL, BRIDGE_PROTOCOL_V2, BridgeV2Decoder, decodeFrame, FrameError, parseServerMsg } from "./frame";

export type ConnState = "idle" | "connecting" | "open" | "closed" | "error";

export interface SourceStatus {
  state: ConnState;
  detail?: string;
  contract?: string;
  protocol?: 1 | 2;
}

export interface FrameSource {
  readonly name: string;
  /** 프레임은 받는 즉시 동기 호출한다 */
  onFrame(cb: (f: BusFrame) => void): void;
  onStatus(cb: (s: SourceStatus) => void): void;
  connect(): void;
  close(): void;
  /** 선택적 온디맨드 link/outcome/<entity_id> 드릴다운 구독 제어 (OPN-034) */
  setOutcomeDrilldown?(entityIds: readonly string[], maxEntities?: number): void;
}

export interface Subscription {
  key: string;
  max_hz: number;
}

/** 모니터 구독 목록 (docs/10_contracts.md §3.2). 통계용 키는 다운샘플하지 않는다 */
export const MONITOR_SUBSCRIPTIONS: readonly Subscription[] = [
  { key: "link/outcome/**", max_hz: 0 },
  { key: "link/state/**", max_hz: 2 },
  { key: "swarm/*/tx/**", max_hz: 0 },
  { key: "swarm/*/rx/**", max_hz: 0 },
  // 프레임 번호 공백을 세려면 모든 프레임이 와야 한다(DEC-042). 해석은 store가 1 Hz로 줄인다
  { key: "truth/state", max_hz: 0 },
  { key: "truth/event/**", max_hz: 0 },
  { key: "sim/ctrl/status", max_hz: 2 },
];

/** 50기 초과 대규모 집계 모드 기본 구독 목록 (docs/65 §4.2) */
export const MONITOR_AGGREGATE_SUBSCRIPTIONS: readonly Subscription[] = [
  { key: "link/stats/aggregate", max_hz: 0 },
  { key: "link/state/**", max_hz: 2 },
  { key: "truth/state", max_hz: 0 },
  { key: "truth/event/**", max_hz: 0 },
  { key: "sim/ctrl/status", max_hz: 2 },
];

/** 시험에서 바꿔 끼울 수 있도록 필요한 부분만 둔다 */
export interface WebSocketLike {
  binaryType: string;
  readonly readyState: number;
  onopen: ((ev: unknown) => void) | null;
  onmessage: ((ev: { data: unknown }) => void) | null;
  onclose: ((ev: { code?: number; reason?: string }) => void) | null;
  onerror: ((ev: unknown) => void) | null;
  send(data: string): void;
  close(): void;
}

export interface BridgeOptions {
  url: string;
  client: string;
  /** 요청 프로토콜 버전 (미지정 시 하위 호환을 위해 1, App은 ?proto=2 기본 전달) */
  protocol?: 1 | 2;
  subscriptions?: readonly Subscription[];
  /** 끊기면 다시 붙는 간격(ms). 0이면 다시 붙지 않는다 */
  reconnectMs?: number;
  createSocket?: (url: string) => WebSocketLike;
  onDroppedBefore?: (key: string) => void;
}

export const MAX_DRILLDOWN_ENTITIES = 10;

export class BridgeSource implements FrameSource {
  readonly name = "bridge";
  private frameCb: (f: BusFrame) => void = () => {};
  private statusCb: (s: SourceStatus) => void = () => {};
  private ws: WebSocketLike | null = null;
  private closed = false;
  private openReady = false;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private requestedProtocol: 1 | 2;
  private _activeProtocol: 1 | 2 = 1;
  private v2TriedFallback = false;
  private readonly v2Decoder = new BridgeV2Decoder();
  private nextSubId = 1;
  private readonly drilldownSubs = new Map<string, number>();
  /** 해석하지 못한 바이너리 프레임 수, 브리지 DROPPED_BEFORE 감지 수 */
  badFrames = 0;
  droppedBeforeCount = 0;

  constructor(private readonly opts: BridgeOptions) {
    this.requestedProtocol = opts.protocol ?? 1;
  }

  get activeProtocol(): 1 | 2 {
    return this._activeProtocol;
  }

  onFrame(cb: (f: BusFrame) => void): void {
    this.frameCb = cb;
  }

  onStatus(cb: (s: SourceStatus) => void): void {
    this.statusCb = cb;
  }

  connect(): void {
    this.closed = false;
    this.open();
  }

  /** 온디맨드 link/outcome/<entity_id> 구독 갱신 (최대 10대, docs/65 §4.2) */
  setOutcomeDrilldown(entityIds: readonly string[], maxEntities = MAX_DRILLDOWN_ENTITIES): void {
    const desired = new Set(entityIds.filter(Boolean).slice(0, maxEntities));
    for (const [id, subId] of [...this.drilldownSubs.entries()]) {
      if (!desired.has(id)) {
        this.drilldownSubs.delete(id);
        if (this.openReady && this.ws) {
          this.ws.send(JSON.stringify({ op: "unsub", id: subId } satisfies ClientMsg));
        }
      }
    }
    for (const id of desired) {
      if (!this.drilldownSubs.has(id)) {
        const subId = this.nextSubId++;
        this.drilldownSubs.set(id, subId);
        if (this.openReady && this.ws) {
          this.ws.send(JSON.stringify({ op: "sub", id: subId, key: `link/outcome/${id}/**`, max_hz: 0 } satisfies ClientMsg));
        }
      }
    }
  }

  get activeDrilldownIds(): string[] {
    return [...this.drilldownSubs.keys()];
  }

  close(): void {
    this.closed = true;
    this.openReady = false;
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    this.ws?.close();
    this.ws = null;
    this.v2Decoder.clear();
    this.statusCb({ state: "closed" });
  }

  private open(): void {
    this.openReady = false;
    this.v2Decoder.clear();
    this.statusCb({ state: "connecting", detail: this.opts.url });
    const create = this.opts.createSocket ?? ((u: string) => new WebSocket(u) as unknown as WebSocketLike);
    let ws: WebSocketLike;
    try {
      ws = create(this.opts.url);
    } catch (e) {
      this.statusCb({ state: "error", detail: String(e) });
      this.retry();
      return;
    }
    this.ws = ws;
    ws.binaryType = "arraybuffer";
    const send = (m: ClientMsg) => ws.send(JSON.stringify(m));
    ws.onopen = () => {
      const hello: Extract<ClientMsg, { op: "hello" }> = { op: "hello", client: this.opts.client, role: "observer" };
      if (this.requestedProtocol === BRIDGE_PROTOCOL_V2) hello.protocol = BRIDGE_PROTOCOL_V2;
      send(hello);
    };
    ws.onmessage = (ev) => {
      const d = ev.data;
      if (typeof d === "string") {
        this.control(d, send);
        return;
      }
      const buf = d instanceof ArrayBuffer ? new Uint8Array(d) : d instanceof Uint8Array ? d : null;
      if (!buf) return;
      if (this._activeProtocol === BRIDGE_PROTOCOL_V2) {
        try {
          const vf = this.v2Decoder.decode(buf);
          if (vf.droppedBefore) {
            this.droppedBeforeCount++;
            this.opts.onDroppedBefore?.(vf.key);
          }
          this.frameCb({ key: vf.key, encoding: vf.encoding, payload: vf.payload });
        } catch (e) {
          if (!(e instanceof FrameError)) throw e;
          this.badFrames++;
        }
        return;
      }
      try {
        this.frameCb(decodeFrame(buf));
      } catch (e) {
        if (!(e instanceof FrameError)) throw e;
        this.badFrames++;
      }
    };
    ws.onerror = () => this.statusCb({ state: "error", detail: "WebSocket 오류" });
    ws.onclose = (ev) => {
      if (this.ws !== ws) return;
      this.ws = null;
      this.openReady = false;
      if (this.closed) return;
      this.statusCb({ state: "closed", detail: ev.reason || `code ${ev.code ?? "?"}` });
      this.retry();
    };
  }

  private control(text: string, send: (m: ClientMsg) => void): void {
    let m: ServerMsg;
    try {
      m = parseServerMsg(text);
    } catch {
      return;
    }
    if (m.op === "welcome") {
      const ok =
        this.requestedProtocol === 1
          ? m.protocol === BRIDGE_PROTOCOL
          : m.protocol === BRIDGE_PROTOCOL || m.protocol === BRIDGE_PROTOCOL_V2;
      if (!ok) {
        this.closed = true;
        this.statusCb({
          state: "error",
          detail: `브리지 프로토콜 ${m.protocol} (기대 ${this.requestedProtocol === 1 ? BRIDGE_PROTOCOL : "1 또는 2"})`,
        });
        this.ws?.close();
        return;
      }
      this._activeProtocol = m.protocol === BRIDGE_PROTOCOL_V2 ? BRIDGE_PROTOCOL_V2 : BRIDGE_PROTOCOL;
      this.openReady = true;
      this.nextSubId = 1;
      (this.opts.subscriptions ?? MONITOR_SUBSCRIPTIONS).forEach((s) =>
        send({ op: "sub", id: this.nextSubId++, key: s.key, max_hz: s.max_hz }),
      );
      for (const id of this.drilldownSubs.keys()) {
        const subId = this.nextSubId++;
        this.drilldownSubs.set(id, subId);
        send({ op: "sub", id: subId, key: `link/outcome/${id}/**`, max_hz: 0 });
      }
      this.statusCb({ state: "open", contract: m.contract, detail: this.opts.url, protocol: this._activeProtocol });
    } else if (m.op === "sub_ack") {
      this.v2Decoder.registerSubAck(m.sub_id, m.key, m.encoding ?? "");
    } else if (m.op === "topic_def") {
      this.v2Decoder.registerTopicDef(m.topic_id, m.key, m.encoding);
    } else if (m.op === "error") {
      if (
        !this.openReady &&
        this.requestedProtocol === BRIDGE_PROTOCOL_V2 &&
        !this.v2TriedFallback &&
        (m.code === "bad_request" || m.code === "unsupported")
      ) {
        this.v2TriedFallback = true;
        this.requestedProtocol = 1;
        this._activeProtocol = 1;
        const old = this.ws;
        this.ws = null;
        if (old) {
          old.onclose = old.onmessage = old.onerror = old.onopen = null;
          old.close();
        }
        this.open();
        return;
      }
      this.statusCb({ state: "error", detail: `${m.code}: ${m.msg}` });
    }
  }

  private retry(): void {
    const ms = this.opts.reconnectMs ?? 2000;
    if (this.closed || ms <= 0) return;
    this.timer = setTimeout(() => {
      this.timer = null;
      if (!this.closed) this.open();
    }, ms);
  }
}

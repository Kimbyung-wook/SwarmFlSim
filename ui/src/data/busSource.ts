// IMP-UI-011: 버스 데이터 소스 (DEC-002, DEC-027). 전송 계층은 BusTransport, 브라우저에서는 BridgeTransport(WebSocket 브리지)
// 키: truth/state(TruthFrame), sim/ctrl/status(SimStatus), swarm/<gcs>/rx/**(LinkEnvelope) 구독,
//     sim/ctrl/cmd(SimCommand), swarm/<gcs>/tx/c2/<msg>(LinkEnvelope) 발행 (docs/10_contracts.md §3.2)
// IMP-UI-062: truth/event/**(TruthEvent) 구독. 이벤트는 드물고 놓치면 안 되므로 다운샘플하지 않는다 (DEC-046)
// IMP-UI-046: sim/param/**(EntityParams) 구독, set_params는 sim/ctrl/cmd로 보낸다 (DEC-035)
import { fromBinary, toBinary } from "@bufbuild/protobuf";
import { LinkEnvelopeSchema } from "../gen/swarm/v1/link_pb";
import type { SimCommand } from "../gen/swarm/v1/sim_pb";
// IMP-UI-082: swarm/<gcs>/tx/**(LinkEnvelope)와 sim/ctrl/scenario(Scenario) 구독 (기체 행동 표시)
import { EntityParamsSchema, ScenarioSchema, SimCommandSchema, SimStatusSchema } from "../gen/swarm/v1/sim_pb";
import { TruthEventSchema, TruthFrameSchema } from "../gen/swarm/v1/truth_pb";
import type { OutgoingC2 } from "../model/commands";
import { ENVELOPE_ENCODING } from "../model/commands";
import { peekFrameNumber } from "../model/frameGap";
import type { BridgeRole } from "./bridgeFrame";
import type { DataHandlers, DataSource } from "./source";
import { HandlerSet } from "./source";

export const KEY_TRUTH_STATE = "truth/state";
export const KEY_SIM_STATUS = "sim/ctrl/status";
export const KEY_SIM_PARAMS = "sim/param/**";
export const KEY_TRUTH_EVENTS = "truth/event/**";
export const KEY_SIM_CMD = "sim/ctrl/cmd";
export const SIM_CMD_ENCODING = `application/protobuf;${SimCommandSchema.typeName}`;

export const KEY_SIM_SCENARIO = "sim/ctrl/scenario";

export function rxAllKey(gcs: string): string {
  return `swarm/${gcs}/rx/**`;
}

export function txAllKey(gcs: string): string {
  return `swarm/${gcs}/tx/**`;
}

export interface SubscribeOptions {
  /** 브리지 다운샘플 최대 주기. 0이면 제한 없음 */
  maxHz?: number;
}

export type TransportCallback = (payload: Uint8Array, key: string, encoding: string) => void;

/** 전송 계층이 제공해야 하는 최소 기능 */
export interface BusTransport {
  open(): Promise<void>;
  subscribe(key: string, cb: TransportCallback, opts?: SubscribeOptions): () => void;
  /** 보낼 수 없으면 예외 */
  put(key: string, payload: Uint8Array, encoding: string): void;
  close(): void;
}

/** DEC-020 / REQ-UI-006: ?gcs=가 비어 있으면 브리지에 observer 역할로 접속한다 */
export function bridgeRoleFor(gcs: string | null): BridgeRole {
  return gcs ? "control" : "observer";
}

export interface BusSourceOptions {
  /** 이 UI가 맡은 GCS. 없으면 observer 역할로 접속해 C2·sim/ctrl/cmd를 보내지 않는다 */
  gcs: string | null;
  /** 브리지 역할. 생략하면 gcs 유무로 결정한다 (DEC-020) */
  role?: BridgeRole;
  /** truth/state 최대 수신 주기 (지도 렌더 주기보다 높을 필요가 없다) */
  truthMaxHz: number;
  /** 벽시계(ms). 시험에서 바꿔 끼운다 */
  clock?: () => number;
  /** 해석 실패 보고 */
  onDecodeError?: (key: string, e: unknown) => void;
}

const DEFAULTS: BusSourceOptions = { gcs: null, truthMaxHz: 30 };

export class BusSource implements DataSource {
  readonly name = "bus";
  readonly gcs: string | null;
  readonly role: BridgeRole;
  private readonly handlers = new HandlerSet();
  private readonly opts: BusSourceOptions;
  private unsubs: (() => void)[] = [];
  private lastTruthMs = Number.NEGATIVE_INFINITY;

  constructor(
    private readonly transport: BusTransport,
    opts: Partial<BusSourceOptions> = {},
  ) {
    this.opts = { ...DEFAULTS, ...opts };
    this.gcs = this.opts.gcs;
    this.role = this.opts.role ?? bridgeRoleFor(this.gcs);
  }

  subscribe(h: DataHandlers): () => void {
    return this.handlers.add(h);
  }

  /** 구독을 먼저 걸어 두고 연다. 전송 계층이 다시 붙으면 구독을 다시 보낸다 */
  async connect(): Promise<void> {
    const t = this.transport;
    this.unsubs = [
      // 브리지에서는 다운샘플하지 않는다. 프레임 번호 공백을 세려면 모든 프레임이 와야 하므로(DEC-042)
      // 엔티티 해석만 truthMaxHz로 줄이고 번호는 매번 헤더만 읽는다
      t.subscribe(KEY_TRUTH_STATE, (p, k) => this.decode(k, () => this.onTruthPayload(p))),
      t.subscribe(KEY_SIM_STATUS, (p, k) => this.decode(k, () => this.handlers.status(fromBinary(SimStatusSchema, p)))),
      t.subscribe(KEY_SIM_PARAMS, (p, k) => this.decode(k, () => this.handlers.params(fromBinary(EntityParamsSchema, p)))),
      t.subscribe(KEY_TRUTH_EVENTS, (p, k) => this.decode(k, () => this.handlers.event(k, fromBinary(TruthEventSchema, p)))),
      // 준비 대기 중 1초마다 온다(DEC-037). 시작 뒤에 붙으면 받지 못한다
      t.subscribe(KEY_SIM_SCENARIO, (p, k) => this.decode(k, () => this.handlers.scenario(fromBinary(ScenarioSchema, p)))),
    ];
    if (this.gcs) {
      this.unsubs.push(
        t.subscribe(rxAllKey(this.gcs), (p, k) => this.decode(k, () => this.handlers.rx(k, fromBinary(LinkEnvelopeSchema, p)))),
        t.subscribe(txAllKey(this.gcs), (p, k) => this.decode(k, () => this.handlers.tx(k, fromBinary(LinkEnvelopeSchema, p)))),
      );
    }
    await t.open();
  }

  send(cmd: SimCommand): void {
    if (this.role === "observer") throw new Error("관찰자 모드에서는 sim/ctrl/cmd를 보낼 수 없다 (?gcs=)");
    this.transport.put(KEY_SIM_CMD, toBinary(SimCommandSchema, cmd), SIM_CMD_ENCODING);
  }

  sendC2(out: OutgoingC2): void {
    if (!this.gcs || this.role === "observer") throw new Error("관찰자 모드(GCS 미지정)에서는 C2 명령을 보낼 수 없다 (?gcs=)");
    if (!out.key.startsWith(`swarm/${this.gcs}/tx/`)) throw new Error(`다른 GCS의 키: ${out.key}`);
    this.transport.put(out.key, toBinary(LinkEnvelopeSchema, out.envelope), ENVELOPE_ENCODING);
  }

  close(): void {
    for (const u of this.unsubs) u();
    this.unsubs = [];
    this.transport.close();
  }

  private onTruthPayload(p: Uint8Array): void {
    const n = peekFrameNumber(p);
    if (n !== null) this.handlers.frameSeq(n);
    const nowMs = (this.opts.clock ?? Date.now)();
    if (this.opts.truthMaxHz > 0 && nowMs - this.lastTruthMs < 1000 / this.opts.truthMaxHz) return;
    this.lastTruthMs = nowMs;
    this.handlers.truth(fromBinary(TruthFrameSchema, p));
  }

  private decode(key: string, fn: () => void): void {
    try {
      fn();
    } catch (e) {
      this.opts.onDecodeError?.(key, e);
    }
  }
}

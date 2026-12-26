// IMP-UI-011, IMP-UI-102: 버스 데이터 소스 + RBAC 발행 가드 + get 조회 (DEC-002, DEC-020, DEC-027, DEC-109, DEC-141, docs/63)
import { fromBinary, toBinary } from "@bufbuild/protobuf";
import { LinkEnvelopeSchema } from "../gen/swarm/v1/link_pb";
import type { AgentStateSnapshot, Scenario, SimCommand } from "../gen/swarm/v1/sim_pb";
import { AgentStateSnapshotSchema, EntityParamsSchema, ScenarioSchema, SimCommandSchema, SimStatusSchema } from "../gen/swarm/v1/sim_pb";
import { TruthEventSchema, TruthFrameSchema } from "../gen/swarm/v1/truth_pb";
import type { OutgoingC2 } from "../model/commands";
import { ENVELOPE_ENCODING } from "../model/commands";
import { peekFrameNumber } from "../model/frameGap";
import {
  ROLE_PERMISSIONS,
  decodeBase64,
  hasPermission,
  normalizeBridgeRole,
  type BridgePermission,
  type BridgeRole,
  type BridgeRoleInput,
  type GetReplySample,
} from "./bridgeFrame";
import type { DataHandlers, DataSource } from "./source";
import { HandlerSet } from "./source";

export const KEY_TRUTH_STATE = "truth/state";
export const KEY_SIM_STATUS = "sim/ctrl/status";
export const KEY_SIM_PARAMS = "sim/param/**";
export const KEY_TRUTH_EVENTS = "truth/event/**";
export const KEY_SIM_CMD = "sim/ctrl/cmd";
export const SIM_CMD_ENCODING = `application/protobuf;${SimCommandSchema.typeName}`;

export const KEY_SIM_SCENARIO = "sim/ctrl/scenario";
export const KEY_SIM_AGENT_STATE = "sim/ctrl/agent_state";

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
  /** 선택적 get 조회 프록시 (DEC-109, DEC-141) */
  requestGet?(key: string, timeoutMs?: number): Promise<GetReplySample[]>;
  /** 서버 welcome이 확정한 유효 역할·권한 */
  readonly effectiveRole?: BridgeRole;
  readonly permissions?: ReadonlySet<BridgePermission>;
  close(): void;
}

/** DEC-020 / REQ-UI-006 / docs/63 §1.1: ?gcs=가 비어 있으면 강제 observer, 아니면 요청 역할 정규화(기본 admin) */
export function bridgeRoleFor(gcs: string | null, requestedRole?: BridgeRoleInput | string | null): BridgeRole {
  if (!gcs) return "observer";
  return normalizeBridgeRole(requestedRole) ?? "admin";
}

/** SimCommand.cmd 케이스별 필요 권한 토큰 (docs/63 §2) */
export function simCmdPermission(cmdCase: SimCommand["cmd"]["case"]): BridgePermission | null {
  switch (cmdCase) {
    case "load":
    case "reset":
    case "shutdown":
      return "sim_load";
    case "fault":
      return "sim_fault";
    case "start":
    case "pause":
    case "resume":
    case "step":
    case "setRate":
      return "sim_run";
    case "setParams":
      return "set_params";
    default:
      return null;
  }
}

/** C2/MP 송신 키별 필요 권한 토큰 (docs/63 §2) */
export function c2KeyPermission(key: string): BridgePermission {
  if (key.includes("/tx/c2/ApprovalResponse")) return "c2_approval";
  if (key.includes("/tx/mp/")) return "mp_plan";
  return "c2_task";
}

export interface BusSourceOptions {
  /** 이 UI가 맡은 GCS. 없으면 observer 역할로 접속해 C2·sim/ctrl/cmd를 보내지 않는다 */
  gcs: string | null;
  /** 브리지 역할. 생략하면 gcs 유무로 결정한다 (DEC-020, docs/63) */
  role?: BridgeRoleInput;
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
    this.role = bridgeRoleFor(this.gcs, this.opts.role);
  }

  get effectiveRole(): BridgeRole {
    return this.transport.effectiveRole ?? this.role;
  }

  get permissions(): ReadonlySet<BridgePermission> {
    return this.transport.permissions ?? new Set(ROLE_PERMISSIONS[this.effectiveRole]);
  }

  hasPerm(perm: BridgePermission): boolean {
    return hasPermission(this.permissions, perm);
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
    const role = this.effectiveRole;
    if (role === "observer") throw new Error("관찰자 모드에서는 sim/ctrl/cmd를 보낼 수 없다 (?gcs=)");
    const need = simCmdPermission(cmd.cmd.case);
    if (need && !this.hasPerm(need)) {
      throw new Error(`권한 거부(${role}): sim/ctrl/cmd.${cmd.cmd.case}에는 '${need}' 권한이 필요하다`);
    }
    this.transport.put(KEY_SIM_CMD, toBinary(SimCommandSchema, cmd), SIM_CMD_ENCODING);
  }

  sendC2(out: OutgoingC2): void {
    const role = this.effectiveRole;
    if (!this.gcs || role === "observer") throw new Error("관찰자 모드(GCS 미지정)에서는 C2 명령을 보낼 수 없다 (?gcs=)");
    if (!out.key.startsWith(`swarm/${this.gcs}/tx/`)) throw new Error(`다른 GCS의 키: ${out.key}`);
    const need = c2KeyPermission(out.key);
    if (!this.hasPerm(need)) {
      throw new Error(`권한 거부(${role}): ${out.key}에는 '${need}' 권한이 필요하다`);
    }
    this.transport.put(out.key, toBinary(LinkEnvelopeSchema, out.envelope), ENVELOPE_ENCODING);
  }

  /** 브리지 `get` 프록시로 현재 적재 시나리오를 역불러온다 (DEC-109, docs/63 §3.3) */
  async queryScenario(timeoutMs = 2000): Promise<Scenario | null> {
    if (!this.transport.requestGet) throw new Error("현재 전송 계층은 get 조회를 지원하지 않는다");
    const samples = await this.transport.requestGet(KEY_SIM_SCENARIO, timeoutMs);
    if (!samples.length) return null;
    const raw = decodeBase64(samples[0].payload_b64);
    return fromBinary(ScenarioSchema, raw);
  }

  /** 브리지 `get` 프록시로 실행 중 기체 상태 스냅샷을 조회한다 (DEC-141, O-54) */
  async queryAgentState(timeoutMs = 2000): Promise<AgentStateSnapshot | null> {
    if (!this.transport.requestGet) throw new Error("현재 전송 계층은 get 조회를 지원하지 않는다");
    const samples = await this.transport.requestGet(KEY_SIM_AGENT_STATE, timeoutMs);
    if (!samples.length) return null;
    const raw = decodeBase64(samples[0].payload_b64);
    return fromBinary(AgentStateSnapshotSchema, raw);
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

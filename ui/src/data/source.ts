// IMP-UI-008: 데이터 소스 추상화 (REQ-UI-001, DEC-002)
// UI는 이 인터페이스로만 truth/state, sim/ctrl/status를 받고 sim/ctrl/cmd를 보낸다.
// 구현: MockSource(내장 시나리오), BusSource(BusTransport, 브리지 WebSocket은 BridgeTransport)
// IMP-UI-062: truth/event/<kind>(TruthEvent) 수신을 더한다 (DEC-046)
// IMP-UI-028: C2 명령 송신(swarm/<gcs>/tx/c2/**)과 swarm/<gcs>/rx/** 수신을 더한다 (REQ-UI-003, REQ-UI-004)
import type { LinkEnvelope } from "../gen/swarm/v1/link_pb";
import type { TruthEvent, TruthFrame } from "../gen/swarm/v1/truth_pb";
// IMP-UI-082: swarm/<gcs>/tx/**(UI 자신·Gateway가 보낸 작업)와 sim/ctrl/scenario(mission_plan) 수신을 더한다 (기체 행동 표시)
import type { AgentStateSnapshot, EntityParams, Scenario, SimCommand, SimStatus } from "../gen/swarm/v1/sim_pb";
import type { OutgoingC2 } from "../model/commands";

export interface DataHandlers {
  /** truth/state */
  truth?: (f: TruthFrame) => void;
  /** sim/ctrl/status */
  status?: (s: SimStatus) => void;
  /** truth/state를 받을 때마다(다운샘플 전) 프레임 번호. 재생 중 누락 프레임 계산용 (DEC-042) */
  frameSeq?: (frame: bigint) => void;
  /** swarm/<gcs>/rx/** (데이터링크가 전달한 LinkEnvelope) */
  rx?: (key: string, env: LinkEnvelope) => void;
  /** swarm/<gcs>/tx/** (이 GCS 이름으로 나간 LinkEnvelope. UI 자신과 Gateway) */
  tx?: (key: string, env: LinkEnvelope) => void;
  /** sim/ctrl/scenario */
  scenario?: (s: Scenario) => void;
  /** sim/param/<entity>/<owner> (DEC-035) */
  params?: (p: EntityParams) => void;
  /** truth/event/<kind> (launch·impact·kill·jam_zone·spawn) */
  event?: (key: string, ev: TruthEvent) => void;
}

export interface DataSource {
  readonly name: string;
  /** 이 UI가 맡은 GCS 엔티티. 없으면 C2 명령을 보낼 수 없다 */
  readonly gcs: string | null;
  subscribe(h: DataHandlers): () => void;
  /** sim/ctrl/cmd. 보낼 수 없으면 예외 */
  send(cmd: SimCommand): void;
  /** swarm/<gcs>/tx/c2/<msg>. 보낼 수 없으면 예외 */
  sendC2(out: OutgoingC2): void;
  /** 현재 적재 시나리오 조회 (선택, 버스 get sim/ctrl/scenario) */
  queryScenario?(timeoutMs?: number): Promise<Scenario | null>;
  /** 실행 중 기체 상태 스냅샷 조회 (선택, 버스 get sim/ctrl/agent_state) */
  queryAgentState?(timeoutMs?: number): Promise<AgentStateSnapshot | null>;
  connect(): Promise<void>;
  close(): void;
}

/** 구독자 목록 관리 공통부 */
export class HandlerSet {
  private readonly set = new Set<DataHandlers>();

  add(h: DataHandlers): () => void {
    this.set.add(h);
    return () => void this.set.delete(h);
  }

  truth(f: TruthFrame): void {
    for (const h of this.set) h.truth?.(f);
  }

  frameSeq(frame: bigint): void {
    for (const h of this.set) h.frameSeq?.(frame);
  }

  status(s: SimStatus): void {
    for (const h of this.set) h.status?.(s);
  }

  rx(key: string, env: LinkEnvelope): void {
    for (const h of this.set) h.rx?.(key, env);
  }

  tx(key: string, env: LinkEnvelope): void {
    for (const h of this.set) h.tx?.(key, env);
  }

  scenario(s: Scenario): void {
    for (const h of this.set) h.scenario?.(s);
  }

  params(p: EntityParams): void {
    for (const h of this.set) h.params?.(p);
  }

  event(key: string, ev: TruthEvent): void {
    for (const h of this.set) h.event?.(key, ev);
  }
}

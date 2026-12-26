// IMP-UI-018: 상단 도구 막대. 2D/3D 전환(REQ-UI-001), 시뮬레이션 상태와 일시정지·배속(sim/ctrl/cmd, DEC-014)
// IMP-UI-030: 시작·스텝·리셋, 데이터 소스 선택(목/버스), 브리지 연결 상태
// IMP-UI-095: 관찰자 모드(?gcs= 미지정, DEC-020) 시뮬레이션 통제 비활성화·사유 표시
// IMP-UI-096: DEC-098 시나리오 기준 UTC 시각(HH:MM:SSZ) 표시
// IMP-UI-098: 무장 교전 범위(WEZ) 표시 토글 버튼 추가 (DEC-119)
// IMP-UI-099: 공용 시각 포맷(ui/shared/src/format.ts) 연동 (OPN-032)
// IMP-UI-100: GUI 시나리오 편집기 토글 버튼 추가 (REQ-CFG-001)
// IMP-UI-102: RBAC 역할 배지·전환·운용자 ID 및 버튼별 권한 게이트 (DEC-020, docs/63 §6)
// IMP-UI-104: 3D 기체 모델 토글(`billboard` | `gltf3d`, docs/64 §5)
import type { SimStatus } from "../gen/swarm/v1/sim_pb";
import { RunMode, SimRunState } from "../gen/swarm/v1/sim_pb";
import type { MapDataStatus } from "../cesium/viewer";
import type { BridgeState } from "../data/bridgeTransport";
import type { SourceKind } from "../data/sourceConfig";
import type { ViewMode } from "./MapView";
import type { ActivityMode } from "../model/activityMode";
import { ACTIVITY_MODE_LABEL } from "../model/activityMode";
import {
  BRIDGE_ROLES,
  ROLE_LABELS,
  ROLE_PERMISSIONS,
  fmtElapsed,
  fmtUtc,
  hasPermission,
  type BridgePermission,
  type BridgeRole,
} from "../shared/index";

export { fmtUtc };

export type AircraftModelMode = "billboard" | "gltf3d";

type ConnState = BridgeState;

interface Props {
  source: SourceKind;
  onSource(k: SourceKind): void;
  /** 버스 소스의 브리지 연결 상태 */
  conn: { state: ConnState; detail: string } | null;
  gcs: string | null;
  /** RBAC 유효 역할 (welcome.role 기준, 미지정 시 gcs 유무로 추론) */
  role?: BridgeRole;
  /** 운용자 ID (welcome.operator 또는 ?operator=) */
  operator?: string | null;
  /** 역할 전환 콜백 */
  onRole?(r: BridgeRole): void;
  /** welcome.permissions (미지정 시 ROLE_PERMISSIONS[role]) */
  permissions?: ReadonlySet<BridgePermission> | readonly BridgePermission[];
  status: SimStatus | null;
  /** Core가 truth·status를 모두 멈춘 상태 (QA-015). 정상 일시정지와 다르다 */
  stalled?: boolean;
  /** DEC-041: 응답 없는 참여자 경고 문구. 없으면 null */
  waitingWarning?: string | null;
  /** DEC-042: 재생 중 누락된 프레임 수 */
  missedFrames?: number;
  /** 최신 truth/state 기준 (status는 1 Hz로 오므로 시각 표시는 truth를 쓴다) */
  simTimeUs: bigint;
  /** DEC-098: 적재된 시나리오의 기준 UTC(Unix epoch µs). 0 초과면 경과 시간 옆에 HH:MM:SSZ 표시 */
  epochUtcUs?: bigint;
  /** sim/ctrl/cmd 발행 불가 사유(예: 관찰자 모드). 없으면 gcs/replay/role 기준으로 판단한다 */
  simCtrlReason?: string | null;
  frame: bigint;
  entityCount: number;
  mapStatus: MapDataStatus | null;
  viewMode: ViewMode;
  onViewMode(m: ViewMode): void;
  /** 3D 기체 모델 표시 모드 (billboard | gltf3d) */
  aircraftModel?: AircraftModelMode;
  onAircraftModel?(m: AircraftModelMode): void;
  /** 기체 행동 표시 범위 (IMP-UI-083) */
  activityMode?: ActivityMode;
  onActivityMode?(m: ActivityMode): void;
  /** 무장 교전 범위(WEZ) 부채꼴 표시 토글 (IMP-UI-098, DEC-119) */
  showWez?: boolean;
  onToggleWez?(): void;
  /** GUI 시나리오 편집기 열기/닫기 토글 (IMP-UI-100, REQ-CFG-001) */
  scenarioEditorOpen?: boolean;
  onToggleScenarioEditor?(): void;
  onStart(): void;
  onPause(): void;
  onResume(): void;
  onStep(): void;
  onReset(): void;
  onRate(r: number): void;
  onFit(): void;
}

const VIEW_LABEL: Record<ViewMode, string> = { "3d": "3D", columbus: "2.5D", "2d": "2D" };
const RATES = [1, 2, 5, 10];

const STATE_LABEL: Partial<Record<SimRunState, string>> = {
  [SimRunState.IDLE]: "대기",
  [SimRunState.LOADED]: "적재",
  [SimRunState.RUNNING]: "실행",
  [SimRunState.PAUSED]: "정지",
  [SimRunState.STOPPED]: "종료",
};

const CONN_LABEL: Record<ConnState, string> = { connecting: "연결 중", open: "연결", closed: "끊김" };

export function Toolbar(p: Props) {
  const { source, onSource, conn, gcs, status, simTimeUs, frame, entityCount, mapStatus, viewMode, onViewMode, onRate, onFit } = p;
  const state = status?.state;
  const running = state === SimRunState.RUNNING;
  const loaded = state === SimRunState.LOADED;
  const paused = state === SimRunState.PAUSED;
  // 재생(MCAP, DEC-031) 중에는 받는 Core가 없어 시뮬레이션 통제 버튼이 듣지 않는다
  const replay = status?.replay === true;
  // DEC-020: ?gcs= 미지정(관찰자 모드)이면 sim/ctrl/cmd를 발행할 수 없다
  const observer = !gcs;
  const role: BridgeRole = observer ? "observer" : (p.role ?? "admin");
  const perms = p.permissions ?? ROLE_PERMISSIONS[role];
  const canRun = hasPermission(perms, "sim_run");
  const canReset = hasPermission(perms, "sim_load");
  const runReason = p.simCtrlReason ?? (observer ? "관찰자 모드" : replay ? "재생 중에는 쓸 수 없다" : !canRun ? "권한 필요: operator 이상" : null);
  const resetReason = p.simCtrlReason ?? (observer ? "관찰자 모드" : replay ? "재생 중에는 쓸 수 없다" : !canReset ? "권한 필요: admin" : null);
  const runBlocked = replay || observer || runReason !== null;
  const resetBlocked = replay || observer || resetReason !== null;
  // realtime은 벽시계에 묶여 배속이 고정이다(DEC-005). 눌러도 Core가 따르지 않으므로 끄고 안내한다 (QA-009)
  const fixedRate = status?.mode === RunMode.REALTIME;
  const utc = p.epochUtcUs ? fmtUtc(p.epochUtcUs, simTimeUs) : null;
  const aircraftModel: AircraftModelMode = p.aircraftModel ?? "billboard";
  const opText = p.operator ? ` | ${p.operator}` : "";
  return (
    <div className="toolbar">
      <strong className="brand">Swarm GCS</strong>
      <div className="group">
        {(Object.keys(VIEW_LABEL) as ViewMode[]).map((m) => (
          <button key={m} className={viewMode === m ? "on" : undefined} onClick={() => onViewMode(m)}>
            {VIEW_LABEL[m]}
          </button>
        ))}
        <button onClick={onFit} title="전체 보기">전체</button>
        {p.onAircraftModel && (
          <button
            className={aircraftModel === "gltf3d" ? "on" : undefined}
            onClick={() => p.onAircraftModel?.(aircraftModel === "gltf3d" ? "billboard" : "gltf3d")}
            title="기체 전시 모델 전환 (2D 아이콘 / 3D 기체)"
          >
            {aircraftModel === "gltf3d" ? "3D 기체" : "2D 아이콘"}
          </button>
        )}
        {p.onActivityMode && (
          <select
            value={p.activityMode ?? "all"}
            onChange={(e) => p.onActivityMode?.(e.target.value as ActivityMode)}
            title="기체별 현재 행동(향하는 점·선회원·표적) 표시 범위"
          >
            {(Object.keys(ACTIVITY_MODE_LABEL) as ActivityMode[]).map((m) => (
              <option key={m} value={m}>
                {ACTIVITY_MODE_LABEL[m]}
              </option>
            ))}
          </select>
        )}
        {p.onToggleWez && (
          <button
            className={p.showWez ? "on" : undefined}
            onClick={p.onToggleWez}
            title="무장 교전 범위(WEZ) 부채꼴 표시 전환"
          >
            WEZ
          </button>
        )}
        {p.onToggleScenarioEditor && (
          <button
            className={p.scenarioEditorOpen ? "on" : undefined}
            onClick={p.onToggleScenarioEditor}
            title="시나리오 JSON 편집기 열기/닫기 (REQ-CFG-001)"
          >
            시나리오 편집
          </button>
        )}
      </div>
      <div className="group">
        {loaded ? (
          <button onClick={p.onStart} disabled={runBlocked} title={runReason ?? undefined}>시작</button>
        ) : (
          <button onClick={running ? p.onPause : p.onResume} disabled={runBlocked || (!running && !paused)} title={runReason ?? undefined}>{running ? "일시정지" : "재개"}</button>
        )}
        <button onClick={p.onStep} disabled={runBlocked || !paused} title={runReason ?? "한 프레임 진행"}>스텝</button>
        <button onClick={p.onReset} disabled={!status || resetBlocked || state === SimRunState.IDLE} title={resetReason ?? "처음 상태로"}>리셋</button>
        {fixedRate && !runBlocked && <span className="muted rate-note">실시간에서는 배속 고정</span>}
        {RATES.map((r) => (
          <button key={r} className={status?.rateTarget === r ? "on" : undefined} onClick={() => onRate(r)} disabled={!status || runBlocked || fixedRate} title={runReason ?? (fixedRate ? "실시간에서는 배속 고정" : undefined)}>
            ×{r}
          </button>
        ))}
      </div>
      <div className="group">
        <select value={source} onChange={(e) => onSource(e.target.value as SourceKind)} title="데이터 소스">
          <option value="mock">목 소스</option>
          <option value="bus">버스(브리지)</option>
        </select>
        {p.onRole && gcs && (
          <select value={role} onChange={(e) => p.onRole?.(e.target.value as BridgeRole)} title="RBAC 역할 전환 (DEC-020)">
            {BRIDGE_ROLES.map((r) => (
              <option key={r} value={r}>{ROLE_LABELS[r]} ({r})</option>
            ))}
          </select>
        )}
      </div>
      <div className="stat">
        {conn && <span className={`conn conn-${conn.state}`} title={conn.detail}>{CONN_LABEL[conn.state]}</span>}
        {gcs ? (
          <>
            <span className="muted">{gcs}</span>
            <span className={`role-badge role-${role}`} title={`RBAC 역할: ${ROLE_LABELS[role]}${p.operator ? ` · 운용자 ${p.operator}` : ""}`}>
              역할: {role}{opText}
            </span>
          </>
        ) : (
          <span className="observer-badge" title="관찰자 모드(?gcs= 미지정): 시뮬레이션 통제 및 C2 명령 비활성화">
            역할: observer{opText} · 관찰자 모드
          </span>
        )}
        <span>{status ? STATE_LABEL[status.state] ?? "?" : "-"}</span>
        {p.stalled && <span className="stall-badge" title="3초 넘게 Core에서 상태를 받지 못했다. 다시 받으면 사라진다">시뮬레이션 응답 없음</span>}
        {replay && <span className="replay-badge" title="MCAP 재생 중">재생</span>}
        {replay && (p.missedFrames ?? 0) > 0 && (
          <span className="missed-badge" title="재생기는 배속·역압이 없어 빠르게 돌리면 프레임이 빠진다. truth/state 프레임 번호 공백을 센 값이다">
            누락 프레임 {p.missedFrames}
          </span>
        )}
        {p.waitingWarning && <span className="stall-badge waiting-badge">{p.waitingWarning}</span>}
        <span>T {fmtElapsed(simTimeUs)}</span>
        {utc && <span className="utc-time" title="모의 기준 UTC 시각 (DEC-098)">{utc}</span>}
        <span>F {frame.toString()}</span>
        <span>엔티티 {entityCount}</span>
        {mapStatus && (
          <span className="muted">
            지도 {mapStatus.imagery === "local" ? "로컬" : "내장"} · 지형 {mapStatus.terrain === "local" ? "DEM" : "타원체"}
          </span>
        )}
      </div>
    </div>
  );
}

// IMP-UI-017: 선택 목록 패널 (REQ-UI-002). 명령은 CommandPanel(IMP-UI-031)
// IMP-UI-090: GCS가 받은 탑재물 잔량(StoreLoadout)과 편대·리더(LeaderUpdate·PeerStatus, 없으면 지정 FormationCommand)
// IMP-UI-094: 카메라 시점 버튼에 짐벌(gimbal) 추가 (REQ-UI-007)
// IMP-UI-096: GCS가 받은 SystemStatus(health·고장 하위시스템) 표시 (DEC-073)
// IMP-UI-097: 미사일 선택 시 추적·1인칭 시점만 표시하고 짐벌 버튼은 숨긴다 (REQ-UI-007)
import type { PayloadSpec } from "../gen/swarm/v1/entity_pb";
import { Health } from "../gen/swarm/v1/vi_pb";
import type { CameraMode } from "../model/camera";
import type { GroupView, SystemHealthView } from "../model/gcsPicture";
import { HEALTH_LABEL } from "../model/gcsPicture";
import type { EntityView } from "../model/entityView";
import { kindLabel, sideLabel } from "../model/entityView";
import { cameraModesFor } from "../model/selection";
import { iconUrl } from "../model/symbology";

interface Props {
  entities: (EntityView | undefined)[];
  ids: readonly string[];
  followId: string | null;
  cameraMode: CameraMode;
  onFocus(id: string): void;
  onRemove(id: string): void;
  onClear(): void;
  onCamera(id: string | null, mode: CameraMode): void;
  /** GCS가 받은 기체 정보 (rx). 없으면 표시하지 않는다 */
  loadoutOf?: (id: string) => PayloadSpec[] | undefined;
  groupOf?: (id: string) => GroupView | null;
  statusOf?: (id: string) => SystemHealthView | undefined;
}

/** 무장(수량 있는 탑재물)은 잔량, 센서·재머는 종류만 */
function fmtStores(ss: PayloadSpec[]): string {
  if (ss.length === 0) return "탑재물 없음";
  return ss.map((s) => (s.count > 0 || /aam|agm|fpv/.test(s.type) ? `${s.type} ${s.count}` : s.type)).join(" · ");
}

function fmtHealth(sys: SystemHealthView): string {
  const base = `상태 ${HEALTH_LABEL[sys.health] ?? "?"}`;
  if (sys.faults.length === 0) return base;
  return `${base} (${sys.faults.map((f) => `${f.name}:${HEALTH_LABEL[f.health] ?? "?"}`).join(", ")})`;
}

function healthClass(h: Health): string {
  if (h === Health.FAILED) return "health-failed";
  if (h === Health.DEGRADED) return "health-degraded";
  return "health-nominal";
}

const CAMERA_LABEL: Record<CameraMode, string> = { free: "자유", chase: "추적", fpv: "1인칭", gimbal: "짐벌" };

function fmtHeading(rad: number): string {
  return `${String(Math.round((rad * 180) / Math.PI) % 360).padStart(3, "0")}°`;
}

export function SelectionPanel({ entities, ids, followId, cameraMode, onFocus, onRemove, onClear, onCamera, loadoutOf, groupOf, statusOf }: Props) {
  return (
    <section className="sel">
      <header className="panel-head">
        <span>선택 {ids.length}</span>
        <button disabled={ids.length === 0} onClick={onClear}>해제</button>
      </header>
      {ids.length === 0 ? (
        <p className="panel-empty">클릭 또는 왼쪽 드래그로 선택. Shift 추가, Ctrl 토글, Esc 해제.</p>
      ) : (
        <ul className="sel-list">
          {ids.map((id, i) => {
            const e = entities[i];
            const following = followId === id && cameraMode !== "free";
            return (
              <li key={id} className={following ? "following" : undefined}>
                <div className="sel-row" onClick={() => onFocus(id)} title="지도에서 보기">
                  {e && <img src={iconUrl(e.kind, e.side, false, e.alive)} width={18} height={18} alt="" />}
                  <b>{id}</b>
                  <span className="muted">{e ? `${kindLabel(e.kind)} · ${sideLabel(e.side)}` : "사라짐"}</span>
                  <button className="x" onClick={(ev) => { ev.stopPropagation(); onRemove(id); }} title="선택에서 빼기">×</button>
                </div>
                {e && (
                  <div className="sel-detail">
                    <span>고도 {e.alt.toFixed(0)} m</span>
                    <span>속도 {e.speed.toFixed(1)} m/s</span>
                    <span>방향 {fmtHeading(e.heading)}</span>
                    {e.energy < 1 && <span>잔량 {(e.energy * 100).toFixed(0)}%</span>}
                  </div>
                )}
                {(() => {
                  const st = loadoutOf?.(id);
                  const g = groupOf?.(id);
                  const sys = statusOf?.(id);
                  if (!st && !g && !sys) return null;
                  return (
                    <div className="sel-detail sel-rx" title="GCS가 받은 보고 (StoreLoadout, SystemStatus, LeaderUpdate·PeerStatus). 지정 = 이 GCS가 보낸 편대 명령">
                      {sys && <span className={healthClass(sys.health)}>{fmtHealth(sys)}</span>}
                      {st && <span>잔량 {fmtStores(st)}</span>}
                      {g && (
                        <span>
                          편대 {g.groupId}
                          {g.leader ? (g.leader === id ? " · 리더" : ` · 리더 ${g.leader}`) : ""}
                          {g.from === "command" ? " (지정)" : ""}
                        </span>
                      )}
                    </div>
                  );
                })()}
                {e && (() => {
                  const modes = cameraModesFor(e.kind);
                  if (modes.length === 0) return null;
                  return (
                    <div className="sel-camera">
                      {modes.map((m) => (
                        <button
                          key={m}
                          className={following && cameraMode === m ? "on" : undefined}
                          onClick={() => onCamera(following && cameraMode === m ? null : id, following && cameraMode === m ? "free" : m)}
                        >
                          {CAMERA_LABEL[m]}
                        </button>
                      ))}
                    </div>
                  );
                })()}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

// IMP-UI-100, IMP-UI-103: GUI 시나리오 편집기 패널 — 계약 0.29.0, EditorMapTool, 신규 MA 4종 프리셋, 라이브 적용/역불러오기 (REQ-CFG-001, docs/64)
import { useMemo, useRef, useState } from "react";
import type { GeoPoint } from "../model/commands";
import {
  AIRFRAME_PRESETS,
  BFM_CIRCLES,
  BFM_POLICY_ALGOS,
  BFM_WEZ_PRESETS,
  CA_MODES,
  DYNAMICS_KINDS,
  EDITOR_MAP_TOOLS,
  EDITOR_MAP_TOOL_LABELS,
  ENTITY_KINDS,
  FA_PLUGINS,
  MA_PLUGINS,
  PAYLOAD_TYPES,
  PAYLOAD_TYPE_LABELS,
  RUN_MODES,
  RUN_MODE_LABELS,
  SIDES,
  VFG_MODES,
  addEntity,
  addPayload,
  applyMaPluginPreset,
  createDefaultScenario,
  createEntity,
  createPayload,
  createWvrF162v2MappoDemo,
  createWvrHeteroDemo,
  duplicateEntity,
  isWeaponPayloadType,
  parseScenarioJson,
  popWaypointFromEntity,
  removeEntity,
  removePayload,
  serializeScenarioJson,
  toggleDeployedAutonomy,
  updateEntity,
  updatePayload,
  validateScenario,
  type EditorMapTool,
  type ScenarioDocument,
  type ScenarioDynamicsKind,
  type ScenarioPayloadType,
  type ScenarioRunMode,
} from "../model/scenarioEditor";
import {
  ENTITY_KIND_LABELS,
  SIDE_LABELS,
  fmtLatLon,
  type ScenarioEntityKind,
  type ScenarioSide,
} from "../shared/index";

export interface ScenarioEditorPanelProps {
  doc: ScenarioDocument;
  onChange(next: ScenarioDocument): void;
  /** 지도에서 최근 클릭(우클릭)한 좌표 — 초기 위치 채우기 연동 */
  mapPoint: GeoPoint | null;
  /** 선택 엔티티 인덱스 (지도 드래그·미리보기 연동) */
  selectedIdx?: number;
  onSelectIdx?(idx: number): void;
  /** 편집기 지도 인터랙션 도구 (docs/64 §2.1) */
  mapTool?: EditorMapTool;
  onMapTool?(tool: EditorMapTool): void;
  /** 다각형 그리기 꼭짓점 수 / 완료·취소 */
  editorPolyCount?: number;
  onFinishEditorPoly?(kind: "no_strike" | "weapons_free"): void;
  onCancelEditorPoly?(): void;
  /** 브리지 라이브 적용 (LoadScenario, admin 전용) */
  onLiveApply?(doc: ScenarioDocument): void;
  liveApplyDisabledReason?: string | null;
  /** 브리지 실행 중 시나리오 역불러오기 (get sim/ctrl/scenario, 전 역할 허용) */
  onLoadRunning?(): void;
  loadRunningDisabledReason?: string | null;
  /** 현재 적재된 시나리오와 이름 일치 등 상태 안내 */
  liveStatusNote?: string | null;
  onNotice?(msg: string): void;
  onClose(): void;
}

function numOr(raw: string, fallback: number): number {
  const n = Number(raw);
  return Number.isFinite(n) ? n : fallback;
}

function optNum(raw: string): number | undefined {
  if (!raw.trim()) return undefined;
  const n = Number(raw);
  return Number.isFinite(n) ? n : undefined;
}

export function ScenarioEditorPanel(p: ScenarioEditorPanelProps) {
  const { doc, onChange, mapPoint, onNotice, onClose } = p;
  const [localSelectedIdx, setLocalSelectedIdx] = useState(0);
  const selectedIdx = p.selectedIdx ?? localSelectedIdx;
  const setSelectedIdx = (idx: number) => {
    setLocalSelectedIdx(idx);
    p.onSelectIdx?.(idx);
  };
  const mapTool: EditorMapTool = p.mapTool ?? "none";
  const [newKind, setNewKind] = useState<ScenarioEntityKind>("uav");
  const [newPayloadType, setNewPayloadType] = useState<ScenarioPayloadType>("camera");
  const [importError, setImportError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const safeIdx = doc.entities.length > 0 ? Math.min(selectedIdx, doc.entities.length - 1) : -1;
  const selected = safeIdx >= 0 ? doc.entities[safeIdx] : null;

  const issues = useMemo(() => validateScenario(doc), [doc]);
  const errors = useMemo(() => issues.filter((i) => i.severity === "error"), [issues]);
  const warnings = useMemo(() => issues.filter((i) => i.severity === "warning"), [issues]);

  const handleImportFile = async (file: File | undefined) => {
    if (!file) return;
    try {
      const text = await file.text();
      const parsed = parseScenarioJson(text);
      if (!parsed.ok) {
        setImportError(parsed.error);
        return;
      }
      setImportError(null);
      onChange(parsed.doc);
      setSelectedIdx(0);
      onNotice?.(`시나리오 불러오기 완료: ${parsed.doc.name} (${parsed.doc.entities.length}개 엔티티)`);
    } catch (e) {
      setImportError(`파일 읽기 실패: ${e instanceof Error ? e.message : String(e)}`);
    }
  };

  const handleDownload = () => {
    const json = serializeScenarioJson(doc);
    const blob = new Blob([json], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(doc.name.trim() || "scenario").replace(/[^a-zA-Z0-9_-]+/g, "_")}.json`;
    a.click();
    URL.revokeObjectURL(url);
    onNotice?.(`시나리오 JSON 다운로드: ${a.download}`);
  };

  const handleCopy = async () => {
    const json = serializeScenarioJson(doc);
    try {
      await navigator.clipboard.writeText(json);
      onNotice?.("시나리오 JSON을 클립보드에 복사했습니다.");
    } catch {
      onNotice?.("클립보드 복사를 사용할 수 없습니다. 다운로드를 이용해 주세요.");
    }
  };

  const handleAddEntity = () => {
    const pt = mapPoint ? { lat_deg: mapPoint.latDeg, lon_deg: mapPoint.lonDeg, alt_m: mapPoint.altM } : undefined;
    const ent = createEntity(doc, newKind, pt);
    const next = addEntity(doc, ent);
    onChange(next);
    setSelectedIdx(next.entities.length - 1);
  };

  const handleDuplicate = (idx: number) => {
    const next = duplicateEntity(doc, idx);
    onChange(next);
    setSelectedIdx(idx + 1);
  };

  const handleRemove = (idx: number) => {
    const next = removeEntity(doc, idx);
    onChange(next);
    setSelectedIdx(Math.max(0, Math.min(idx, next.entities.length - 1)));
  };

  const liveApplyReason = p.liveApplyDisabledReason ?? (errors.length > 0 ? "검증 오류를 해결한 뒤 적용할 수 있습니다" : null);
  const canLiveApply = Boolean(p.onLiveApply) && liveApplyReason === null;

  return (
    <section className="scenario-editor" aria-label="시나리오 편집기">
      <div className="se-head">
        <strong>시나리오 편집기 (0.29.0)</strong>
        <span className={errors.length > 0 ? "se-badge se-badge-err" : "se-badge se-badge-ok"}>
          {errors.length > 0 ? `오류 ${errors.length}` : warnings.length > 0 ? `경고 ${warnings.length}` : "유효"}
        </span>
        <button type="button" onClick={onClose}>닫기</button>
      </div>

      <div className="se-actions">
        <button type="button" onClick={() => fileInputRef.current?.click()}>JSON 가져오기</button>
        <input
          ref={fileInputRef}
          type="file"
          accept=".json,application/json"
          style={{ display: "none" }}
          onChange={(e) => {
            void handleImportFile(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        <button type="button" onClick={handleDownload} disabled={errors.length > 0} title={errors.length > 0 ? "오류를 해결한 뒤 내보낼 수 있습니다" : "시나리오 JSON 다운로드"}>
          JSON 다운로드
        </button>
        <button type="button" onClick={() => void handleCopy()}>JSON 복사</button>
        <button
          type="button"
          onClick={() => {
            setImportError(null);
            onChange(createDefaultScenario());
            setSelectedIdx(0);
          }}
        >
          초기화
        </button>
      </div>

      <div className="se-actions" aria-label="WVR 데모 프리셋">
        <button
          type="button"
          onClick={() => {
            setImportError(null);
            const demo = createWvrF162v2MappoDemo();
            onChange(demo);
            setSelectedIdx(1);
            onNotice?.(`WVR 데모 프리셋 로드: ${demo.name}`);
          }}
        >
          2:2 F-16 MAPPO WVR
        </button>
        <button
          type="button"
          onClick={() => {
            setImportError(null);
            const demo = createWvrHeteroDemo();
            onChange(demo);
            setSelectedIdx(1);
            onNotice?.(`WVR 다기종 프리셋 로드: ${demo.name}`);
          }}
        >
          2:2 다기종 F-16/F/A-18/F-15
        </button>
      </div>

      {(p.onLiveApply || p.onLoadRunning) && (
        <div className="se-actions">
          {p.onLoadRunning && (
            <button
              type="button"
              disabled={p.loadRunningDisabledReason !== null && p.loadRunningDisabledReason !== undefined}
              title={p.loadRunningDisabledReason ?? "실행 중 시나리오 역불러오기 (get sim/ctrl/scenario)"}
              onClick={p.onLoadRunning}
            >
              실행 중 시나리오 불러오기
            </button>
          )}
          {p.onLiveApply && (
            <button
              type="button"
              className="primary"
              disabled={!canLiveApply}
              title={liveApplyReason ?? "현재 시나리오를 시뮬레이터에 라이브 적용 (LoadScenario)"}
              onClick={() => canLiveApply && p.onLiveApply?.(doc)}
            >
              라이브 적용 (LoadScenario)
            </button>
          )}
        </div>
      )}
      {p.liveStatusNote && <div className="se-issue se-issue-ok">{p.liveStatusNote}</div>}

      {p.onMapTool && (
        <div className="se-map-tools" aria-label="편집기 지도 도구">
          <div className="se-actions">
            {EDITOR_MAP_TOOLS.map((tool) => (
              <button
                key={tool}
                type="button"
                className={mapTool === tool ? "on" : undefined}
                onClick={() => p.onMapTool?.(tool)}
                title={`지도 도구: ${EDITOR_MAP_TOOL_LABELS[tool]}`}
              >
                {EDITOR_MAP_TOOL_LABELS[tool]}
              </button>
            ))}
          </div>
          {mapTool === "add_waypoint" && safeIdx >= 0 && (
            <div className="se-actions">
              <button
                type="button"
                onClick={() => onChange(popWaypointFromEntity(doc, safeIdx))}
                title="선택 엔티티의 마지막 항로점 삭제"
              >
                마지막 항로점 삭제
              </button>
            </div>
          )}
          {mapTool === "draw_polygon" && (
            <div className="se-actions">
              <span className="muted">꼭짓점 {p.editorPolyCount ?? 0}개</span>
              <button
                type="button"
                disabled={(p.editorPolyCount ?? 0) < 3}
                onClick={() => p.onFinishEditorPoly?.("no_strike")}
              >
                타격 금지 완료
              </button>
              <button
                type="button"
                disabled={(p.editorPolyCount ?? 0) < 3}
                onClick={() => p.onFinishEditorPoly?.("weapons_free")}
              >
                무기 사용 완료
              </button>
              <button type="button" onClick={() => p.onCancelEditorPoly?.()}>취소</button>
            </div>
          )}
        </div>
      )}

      {importError && <div className="se-issue se-issue-err">{importError}</div>}

      {/* 메타 · 실행 설정 */}
      <details open className="se-section">
        <summary>메타 · 실행 · 지도 설정</summary>
        <div className="se-grid">
          <label>
            이름
            <input
              type="text"
              value={doc.name}
              onChange={(e) => onChange({ ...doc, name: e.target.value })}
            />
          </label>
          <label>
            설명
            <input
              type="text"
              value={doc.description ?? ""}
              onChange={(e) => onChange({ ...doc, description: e.target.value })}
            />
          </label>
          <label>
            실행 모드
            <select
              value={doc.run.mode}
              onChange={(e) => {
                const mode = e.target.value as ScenarioRunMode;
                onChange({
                  ...doc,
                  run: { ...doc.run, mode, rate: mode === "realtime" ? 1 : doc.run.rate },
                });
              }}
            >
              {RUN_MODES.map((m) => (
                <option key={m} value={m}>{RUN_MODE_LABELS[m]}</option>
              ))}
            </select>
          </label>
          <label>
            프레임 (Hz)
            <input
              type="number"
              min={50}
              max={100}
              value={doc.run.frame_hz}
              onChange={(e) => onChange({ ...doc, run: { ...doc.run, frame_hz: numOr(e.target.value, 50) } })}
            />
          </label>
          <label>
            시드 (seed)
            <input
              type="number"
              min={0}
              value={doc.run.seed}
              onChange={(e) => onChange({ ...doc, run: { ...doc.run, seed: numOr(e.target.value, 0) } })}
            />
          </label>
          <label>
            배속 (rate)
            <input
              type="number"
              step="0.5"
              value={doc.run.rate ?? ""}
              disabled={doc.run.mode === "realtime"}
              onChange={(e) => onChange({ ...doc, run: { ...doc.run, rate: optNum(e.target.value) } })}
            />
          </label>
          <label>
            모의 시간 (s)
            <input
              type="number"
              step="10"
              value={doc.run.duration_s ?? ""}
              onChange={(e) => onChange({ ...doc, run: { ...doc.run, duration_s: optNum(e.target.value) } })}
            />
          </label>
          <label>
            원점 위도
            <input
              type="number"
              step="0.01"
              value={doc.map.origin.lat_deg}
              onChange={(e) =>
                onChange({ ...doc, map: { ...doc.map, origin: { ...doc.map.origin, lat_deg: numOr(e.target.value, 0) } } })
              }
            />
          </label>
          <label>
            원점 경도
            <input
              type="number"
              step="0.01"
              value={doc.map.origin.lon_deg}
              onChange={(e) =>
                onChange({ ...doc, map: { ...doc.map, origin: { ...doc.map.origin, lon_deg: numOr(e.target.value, 0) } } })
              }
            />
          </label>
        </div>
      </details>

      {/* 엔티티 목록 */}
      <details open className="se-section">
        <summary>엔티티 목록 ({doc.entities.length})</summary>
        <div className="se-add-row">
          <select value={newKind} onChange={(e) => setNewKind(e.target.value as ScenarioEntityKind)}>
            {ENTITY_KINDS.map((k) => (
              <option key={k} value={k}>{ENTITY_KIND_LABELS[k]} ({k})</option>
            ))}
          </select>
          <button type="button" onClick={handleAddEntity}>엔티티 추가</button>
        </div>

        <ul className="se-list">
          {doc.entities.map((ent, idx) => (
            <li key={`${ent.id}-${idx}`} className={idx === safeIdx ? "se-item active" : "se-item"}>
              <button type="button" className="se-item-select" onClick={() => setSelectedIdx(idx)}>
                <b>{ent.id || "(ID 없음)"}</b>
                <span className="muted">
                  {ENTITY_KIND_LABELS[ent.kind]} · {SIDE_LABELS[ent.side]} · {ent.dynamics}
                </span>
              </button>
              <button type="button" title="복제" onClick={() => handleDuplicate(idx)}>복제</button>
              <button type="button" title="삭제" onClick={() => handleRemove(idx)}>삭제</button>
            </li>
          ))}
        </ul>
      </details>

      {/* 선택된 엔티티 편집 */}
      {selected && safeIdx >= 0 && (
        <details open className="se-section">
          <summary>엔티티 편집: {selected.id || `#${safeIdx + 1}`}</summary>
          <div className="se-grid">
            <label>
              ID (최대 25자)
              <input
                type="text"
                value={selected.id}
                onChange={(e) => onChange(updateEntity(doc, safeIdx, (cur) => ({ ...cur, id: e.target.value })))}
              />
            </label>
            <label>
              종류 (kind)
              <select
                value={selected.kind}
                onChange={(e) =>
                  onChange(updateEntity(doc, safeIdx, (cur) => ({ ...cur, kind: e.target.value as ScenarioEntityKind })))
                }
              >
                {ENTITY_KINDS.map((k) => (
                  <option key={k} value={k}>{ENTITY_KIND_LABELS[k]}</option>
                ))}
              </select>
            </label>
            <label>
              진영 (side)
              <select
                value={selected.side}
                onChange={(e) =>
                  onChange(updateEntity(doc, safeIdx, (cur) => ({ ...cur, side: e.target.value as ScenarioSide })))
                }
              >
                {SIDES.map((s) => (
                  <option key={s} value={s}>{SIDE_LABELS[s]}</option>
                ))}
              </select>
            </label>
            <label>
              동역학 (dynamics)
              <select
                value={selected.dynamics}
                onChange={(e) =>
                  onChange(
                    updateEntity(doc, safeIdx, (cur) => ({ ...cur, dynamics: e.target.value as ScenarioDynamicsKind })),
                  )
                }
              >
                {DYNAMICS_KINDS.map((d) => (
                  <option key={d} value={d}>{d}</option>
                ))}
              </select>
            </label>
            <label>
              기체 (airframe)
              <select
                value={selected.airframe ?? ""}
                onChange={(e) =>
                  onChange(
                    updateEntity(doc, safeIdx, (cur) => ({
                      ...cur,
                      airframe: e.target.value || undefined,
                    })),
                  )
                }
              >
                {AIRFRAME_PRESETS.map((a) => (
                  <option key={a || "none"} value={a}>{a || "(없음)"}</option>
                ))}
              </select>
            </label>
            <label>
              링크 프로파일
              <input
                type="text"
                value={selected.link_profile ?? ""}
                onChange={(e) =>
                  onChange(updateEntity(doc, safeIdx, (cur) => ({ ...cur, link_profile: e.target.value || undefined })))
                }
              />
            </label>
            <label>
              통제 GCS
              <input
                type="text"
                value={selected.controlling_gcs ?? ""}
                onChange={(e) =>
                  onChange(
                    updateEntity(doc, safeIdx, (cur) => ({ ...cur, controlling_gcs: e.target.value || undefined })),
                  )
                }
              />
            </label>
          </div>

          <div className="se-subhead">
            <span>초기 위치 · 속도</span>
            <button
              type="button"
              disabled={!mapPoint}
              title={mapPoint ? fmtLatLon(mapPoint.latDeg, mapPoint.lonDeg, mapPoint.altM) : "지도를 우클릭해 좌표를 먼저 지정하세요"}
              onClick={() => {
                if (!mapPoint) return;
                onChange(
                  updateEntity(doc, safeIdx, (cur) => ({
                    ...cur,
                    initial: {
                      ...cur.initial,
                      position: {
                        lat_deg: Number(mapPoint.latDeg.toFixed(6)),
                        lon_deg: Number(mapPoint.lonDeg.toFixed(6)),
                        alt_m: cur.initial.position.alt_m ?? Math.round(mapPoint.altM),
                      },
                    },
                  })),
                );
              }}
            >
              지도 클릭 좌표 채우기
            </button>
          </div>

          <div className="se-grid se-grid-3">
            <label>
              위도 (lat)
              <input
                type="number"
                step="0.001"
                value={selected.initial.position.lat_deg}
                onChange={(e) =>
                  onChange(
                    updateEntity(doc, safeIdx, (cur) => ({
                      ...cur,
                      initial: {
                        ...cur.initial,
                        position: { ...cur.initial.position, lat_deg: numOr(e.target.value, 0) },
                      },
                    })),
                  )
                }
              />
            </label>
            <label>
              경도 (lon)
              <input
                type="number"
                step="0.001"
                value={selected.initial.position.lon_deg}
                onChange={(e) =>
                  onChange(
                    updateEntity(doc, safeIdx, (cur) => ({
                      ...cur,
                      initial: {
                        ...cur.initial,
                        position: { ...cur.initial.position, lon_deg: numOr(e.target.value, 0) },
                      },
                    })),
                  )
                }
              />
            </label>
            <label>
              고도 (m)
              <input
                type="number"
                step="10"
                value={selected.initial.position.alt_m ?? 0}
                onChange={(e) =>
                  onChange(
                    updateEntity(doc, safeIdx, (cur) => ({
                      ...cur,
                      initial: {
                        ...cur.initial,
                        position: { ...cur.initial.position, alt_m: numOr(e.target.value, 0) },
                      },
                    })),
                  )
                }
              />
            </label>
            <label>
              속도 N (m/s)
              <input
                type="number"
                step="1"
                value={selected.initial.velocity_ned_mps?.x ?? 0}
                onChange={(e) =>
                  onChange(
                    updateEntity(doc, safeIdx, (cur) => ({
                      ...cur,
                      initial: {
                        ...cur.initial,
                        velocity_ned_mps: {
                          x: numOr(e.target.value, 0),
                          y: cur.initial.velocity_ned_mps?.y ?? 0,
                          z: cur.initial.velocity_ned_mps?.z ?? 0,
                        },
                      },
                    })),
                  )
                }
              />
            </label>
            <label>
              속도 E (m/s)
              <input
                type="number"
                step="1"
                value={selected.initial.velocity_ned_mps?.y ?? 0}
                onChange={(e) =>
                  onChange(
                    updateEntity(doc, safeIdx, (cur) => ({
                      ...cur,
                      initial: {
                        ...cur.initial,
                        velocity_ned_mps: {
                          x: cur.initial.velocity_ned_mps?.x ?? 0,
                          y: numOr(e.target.value, 0),
                          z: cur.initial.velocity_ned_mps?.z ?? 0,
                        },
                      },
                    })),
                  )
                }
              />
            </label>
            <label>
              속도 D (m/s)
              <input
                type="number"
                step="1"
                value={selected.initial.velocity_ned_mps?.z ?? 0}
                onChange={(e) =>
                  onChange(
                    updateEntity(doc, safeIdx, (cur) => ({
                      ...cur,
                      initial: {
                        ...cur.initial,
                        velocity_ned_mps: {
                          x: cur.initial.velocity_ned_mps?.x ?? 0,
                          y: cur.initial.velocity_ned_mps?.y ?? 0,
                          z: numOr(e.target.value, 0),
                        },
                      },
                    })),
                  )
                }
              />
            </label>
          </div>

          {/* 자율 플러그인 */}
          <div className="se-subhead"><span>자율 플러그인 (autonomy)</span></div>
          <div className="se-grid">
            <label>
              MA 플러그인
              <select
                value={selected.autonomy?.ma_plugin ?? ""}
                onChange={(e) =>
                  onChange(
                    updateEntity(doc, safeIdx, (cur) => applyMaPluginPreset(cur, e.target.value)),
                  )
                }
              >
                {MA_PLUGINS.map((m) => (
                  <option key={m || "none"} value={m}>{m || "(없음)"}</option>
                ))}
              </select>
            </label>
            <label>
              FA 플러그인
              <select
                value={selected.autonomy?.fa_plugin ?? ""}
                onChange={(e) =>
                  onChange(
                    updateEntity(doc, safeIdx, (cur) => ({
                      ...cur,
                      autonomy: { ...cur.autonomy, fa_plugin: e.target.value || undefined },
                    })),
                  )
                }
              >
                {FA_PLUGINS.map((f) => (
                  <option key={f || "default"} value={f}>{f || "(기본 FA)"}</option>
                ))}
              </select>
            </label>
          </div>
          {selected.autonomy?.ma_plugin === "cbba_strike" && (
            <div className="se-grid se-grid-3">
              <label>
                max_bundle
                <input
                  type="number"
                  min={1}
                  max={10}
                  step={1}
                  value={Number(selected.autonomy.ma_params?.max_bundle ?? 3)}
                  onChange={(e) =>
                    onChange(
                      updateEntity(doc, safeIdx, (cur) => ({
                        ...cur,
                        autonomy: { ...cur.autonomy, ma_params: { ...cur.autonomy?.ma_params, max_bundle: numOr(e.target.value, 3) } },
                      })),
                    )
                  }
                />
              </label>
              <label>
                discount
                <input
                  type="number"
                  min={0.51}
                  max={1}
                  step={0.01}
                  value={Number(selected.autonomy.ma_params?.discount ?? 0.99)}
                  onChange={(e) =>
                    onChange(
                      updateEntity(doc, safeIdx, (cur) => ({
                        ...cur,
                        autonomy: { ...cur.autonomy, ma_params: { ...cur.autonomy?.ma_params, discount: numOr(e.target.value, 0.99) } },
                      })),
                    )
                  }
                />
              </label>
              <label>
                cbba_hz
                <input
                  type="number"
                  min={0.1}
                  max={50}
                  step={0.1}
                  value={Number(selected.autonomy.ma_params?.cbba_hz ?? 2.0)}
                  onChange={(e) =>
                    onChange(
                      updateEntity(doc, safeIdx, (cur) => ({
                        ...cur,
                        autonomy: { ...cur.autonomy, ma_params: { ...cur.autonomy?.ma_params, cbba_hz: numOr(e.target.value, 2.0) } },
                      })),
                    )
                  }
                />
              </label>
            </div>
          )}
          {(selected.autonomy?.ma_plugin === "hybrid_flocking" ||
            selected.autonomy?.ma_plugin === "olfati_flocking" ||
            selected.autonomy?.ma_plugin === "acs_flocking") && (
            <div className="se-grid se-grid-3">
              <label>
                ca_mode
                <select
                  value={String(selected.autonomy.ma_params?.ca_mode ?? "apf")}
                  onChange={(e) =>
                    onChange(
                      updateEntity(doc, safeIdx, (cur) => ({
                        ...cur,
                        autonomy: { ...cur.autonomy, ma_params: { ...cur.autonomy?.ma_params, ca_mode: e.target.value } },
                      })),
                    )
                  }
                >
                  {CA_MODES.map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
              </label>
              <label>
                VFG 패턴 (vfg_mode)
                <select
                  value={String(selected.autonomy.ma_params?.vfg_mode ?? "auto")}
                  onChange={(e) =>
                    onChange(
                      updateEntity(doc, safeIdx, (cur) => ({
                        ...cur,
                        autonomy: { ...cur.autonomy, ma_params: { ...cur.autonomy?.ma_params, vfg_mode: e.target.value } },
                      })),
                    )
                  }
                >
                  {VFG_MODES.map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
              </label>
              <label>
                peer_broadcast_hz
                <input
                  type="number"
                  min={0.1}
                  max={50}
                  step={0.1}
                  value={Number(selected.autonomy.ma_params?.peer_broadcast_hz ?? 1.0)}
                  onChange={(e) =>
                    onChange(
                      updateEntity(doc, safeIdx, (cur) => ({
                        ...cur,
                        autonomy: { ...cur.autonomy, ma_params: { ...cur.autonomy?.ma_params, peer_broadcast_hz: numOr(e.target.value, 1.0) } },
                      })),
                    )
                  }
                />
              </label>
              {selected.autonomy.ma_plugin === "acs_flocking" && (
                <label>
                  cs_beta
                  <input
                    type="number"
                    min={0.01}
                    max={2}
                    step={0.05}
                    value={Number(selected.autonomy.ma_params?.cs_beta ?? 0.35)}
                    onChange={(e) =>
                      onChange(
                        updateEntity(doc, safeIdx, (cur) => ({
                          ...cur,
                          autonomy: { ...cur.autonomy, ma_params: { ...cur.autonomy?.ma_params, cs_beta: numOr(e.target.value, 0.35) } },
                        })),
                      )
                    }
                  />
                </label>
              )}
            </div>
          )}

          {selected.autonomy?.ma_plugin === "bfm_rule" && (
            <div className="se-grid se-grid-3">
              <label>
                선호 선회 (preferred_circle)
                <select
                  value={String(selected.autonomy.ma_params?.preferred_circle ?? "two_circle")}
                  onChange={(e) =>
                    onChange(
                      updateEntity(doc, safeIdx, (cur) => ({
                        ...cur,
                        autonomy: {
                          ...cur.autonomy,
                          ma_params: { ...cur.autonomy?.ma_params, preferred_circle: e.target.value },
                        },
                      })),
                    )
                  }
                >
                  {BFM_CIRCLES.map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
              </label>
              <label>
                WEZ 프리셋 (wez_preset)
                <select
                  value={String(selected.autonomy.ma_params?.wez_preset ?? "jang_2012")}
                  onChange={(e) =>
                    onChange(
                      updateEntity(doc, safeIdx, (cur) => ({
                        ...cur,
                        autonomy: {
                          ...cur.autonomy,
                          ma_params: { ...cur.autonomy?.ma_params, wez_preset: e.target.value },
                        },
                      })),
                    )
                  }
                >
                  {BFM_WEZ_PRESETS.map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
              </label>
            </div>
          )}

          {selected.autonomy?.ma_plugin === "bfm_rl" && (
            <div className="se-grid se-grid-3">
              <label>
                정책 알고리즘 (policy_algo)
                <select
                  value={String(selected.autonomy.ma_params?.policy_algo ?? "mappo_2v2")}
                  onChange={(e) =>
                    onChange(
                      updateEntity(doc, safeIdx, (cur) => ({
                        ...cur,
                        autonomy: {
                          ...cur.autonomy,
                          ma_params: { ...cur.autonomy?.ma_params, policy_algo: e.target.value },
                        },
                      })),
                    )
                  }
                >
                  {BFM_POLICY_ALGOS.map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
              </label>
            </div>
          )}

          {/* 페이로드 CRUD */}
          <div className="se-subhead"><span>탑재장비 ({selected.payloads?.length ?? 0})</span></div>
          <div className="se-add-row">
            <select
              value={newPayloadType}
              onChange={(e) => setNewPayloadType(e.target.value as ScenarioPayloadType)}
            >
              {PAYLOAD_TYPES.map((t) => (
                <option key={t} value={t}>{PAYLOAD_TYPE_LABELS[t]}</option>
              ))}
            </select>
            <button
              type="button"
              onClick={() =>
                onChange(
                  updateEntity(doc, safeIdx, (cur) =>
                    addPayload(cur, createPayload(cur.payloads ?? [], newPayloadType)),
                  ),
                )
              }
            >
              장비 추가
            </button>
          </div>

          {(selected.payloads ?? []).map((pl, pidx) => (
            <div key={`${pl.id}-${pidx}`} className="se-payload-row">
              <div className="se-grid se-grid-3">
                <label>
                  장비 ID
                  <input
                    type="text"
                    value={pl.id}
                    onChange={(e) =>
                      onChange(
                        updateEntity(doc, safeIdx, (cur) =>
                          updatePayload(cur, pidx, (x) => ({ ...x, id: e.target.value })),
                        ),
                      )
                    }
                  />
                </label>
                <label>
                  종류
                  <select
                    value={pl.type}
                    onChange={(e) => {
                      const nextType = e.target.value as ScenarioPayloadType;
                      onChange(
                        updateEntity(doc, safeIdx, (cur) =>
                          updatePayload(cur, pidx, (x) => ({
                            ...x,
                            type: nextType,
                            count: isWeaponPayloadType(nextType) ? (x.count ?? 2) : undefined,
                          })),
                        ),
                      );
                    }}
                  >
                    {PAYLOAD_TYPES.map((t) => (
                      <option key={t} value={t}>{PAYLOAD_TYPE_LABELS[t]}</option>
                    ))}
                  </select>
                </label>
                {isWeaponPayloadType(pl.type) ? (
                  <label>
                    수량 (count)
                    <input
                      type="number"
                      min={1}
                      value={pl.count ?? 1}
                      onChange={(e) =>
                        onChange(
                          updateEntity(doc, safeIdx, (cur) =>
                            updatePayload(cur, pidx, (x) => ({ ...x, count: numOr(e.target.value, 1) })),
                          ),
                        )
                      }
                    />
                  </label>
                ) : (
                  <label>
                    프로파일
                    <input
                      type="text"
                      value={pl.profile ?? ""}
                      onChange={(e) =>
                        onChange(
                          updateEntity(doc, safeIdx, (cur) =>
                            updatePayload(cur, pidx, (x) => ({ ...x, profile: e.target.value || undefined })),
                          ),
                        )
                      }
                    />
                  </label>
                )}
              </div>
              <div className="se-payload-foot">
                {pl.type === "fpv" && (
                  <label className="se-check">
                    <input
                      type="checkbox"
                      checked={Boolean(pl.deployed_autonomy)}
                      onChange={(e) =>
                        onChange(
                          updateEntity(doc, safeIdx, (cur) =>
                            updatePayload(cur, pidx, (x) => toggleDeployedAutonomy(x, e.target.checked)),
                          ),
                        )
                      }
                    />
                    독립 FPV 운용 (`fpv_terminal`, DEC-138)
                  </label>
                )}
                <button
                  type="button"
                  onClick={() => onChange(updateEntity(doc, safeIdx, (cur) => removePayload(cur, pidx)))}
                >
                  장비 삭제
                </button>
              </div>
            </div>
          ))}
        </details>
      )}

      {/* 실시간 검증 결과 */}
      <div className="se-validation">
        {issues.length === 0 ? (
          <div className="se-issue se-issue-ok">검증 통과 — SwarmFlSim 0.29.0 시나리오 JSON 규격에 맞습니다.</div>
        ) : (
          issues.map((iss, i) => (
            <div
              key={`${iss.path}-${i}`}
              className={iss.severity === "error" ? "se-issue se-issue-err" : "se-issue se-issue-warn"}
            >
              <b>[{iss.severity === "error" ? "오류" : "경고"}]</b> {iss.path}: {iss.message}
            </div>
          ))
        )}
      </div>
    </section>
  );
}

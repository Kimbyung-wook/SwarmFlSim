// IMP-UI-091, IMP-UI-104: 교전 기준 배포 (L1 MP, swarm/<gcs>/tx/mp/EngagementCriteria) + 다각형 지도 클릭 그리기 (docs/64 §5)
import { useState } from "react";
import { Side } from "../gen/swarm/v1/entity_pb";
import type { AreaSpec, CriteriaSpec, GeoPoint } from "../model/commands";
import { sideLabel } from "../model/entityView";

export interface PolygonDraft {
  kind: "no_strike" | "weapons_free";
  vertices: GeoPoint[];
}

interface Props {
  value: CriteriaSpec;
  onChange(c: CriteriaSpec): void;
  /** 영역 중심으로 쓸 지점 (마지막 우클릭). 없으면 원 영역을 더할 수 없다 */
  point: GeoPoint | null;
  /** 지도 클릭 다각형 그리기 초안 (docs/64 §5) */
  polygonDraft?: PolygonDraft | null;
  onStartPolygon?(kind: "no_strike" | "weapons_free"): void;
  onUndoPolygonVertex?(): void;
  onFinishPolygon?(): void;
  onCancelPolygon?(): void;
  /** 받을 기체 수와 그 설명 */
  dstCount: number;
  dstLabel: string;
  disabledReason: string | null;
  onSend(): void;
}

const SIDES = [Side.RED, Side.BLUE, Side.NEUTRAL, Side.UNSPECIFIED];

function AreaList(p: {
  title: string;
  kind: "weapons_free" | "no_strike";
  areas: AreaSpec[];
  onChange(a: AreaSpec[]): void;
  point: GeoPoint | null;
  disabled: boolean;
  onStartPolygon?: (kind: "no_strike" | "weapons_free") => void;
}) {
  const [r, setR] = useState(3000);
  return (
    <div className="crit-areas">
      <div className="cmd-row">
        <span>{p.title} {p.areas.length}</span>
        <input
          type="number"
          min={100}
          step={500}
          value={r}
          disabled={p.disabled}
          onChange={(e) => setR(Math.max(100, Number(e.target.value) || 0))}
          title="반경(m)"
        />
        <span className="muted">m</span>
        <button
          disabled={p.disabled || !p.point}
          title={p.point ? "마지막 우클릭 지점을 중심으로 원 영역을 더한다" : "지도를 우클릭해 중심을 찍는다"}
          onClick={() => p.point && p.onChange([...p.areas, { center: p.point, radiusM: r }])}
        >
          원 추가
        </button>
        {p.onStartPolygon && (
          <button
            disabled={p.disabled}
            title="지도를 좌클릭해 다각형 꼭짓점을 추가합니다 (최소 3점)"
            onClick={() => p.onStartPolygon?.(p.kind)}
          >
            다각형 그리기
          </button>
        )}
      </div>
      {p.areas.map((a, i) => (
        <div key={i} className="crit-area muted">
          {a.polygon && a.polygon.length >= 3
            ? `다각형 ${a.polygon.length}점`
            : `${a.center.latDeg.toFixed(4)}, ${a.center.lonDeg.toFixed(4)} r${a.radiusM.toFixed(0)}`}
          <button className="link" disabled={p.disabled} onClick={() => p.onChange(p.areas.filter((_, j) => j !== i))}>
            삭제
          </button>
        </div>
      ))}
    </div>
  );
}

export function CriteriaPanel(p: Props) {
  const c = p.value;
  const off = p.disabledReason !== null;
  const toggle = (s: Side) =>
    p.onChange({ ...c, hostileSides: c.hostileSides.includes(s) ? c.hostileSides.filter((x) => x !== s) : [...c.hostileSides, s] });
  return (
    <details className="tester">
      <summary>
        교전 기준 배포 <span className="muted">tx/mp{p.disabledReason ? ` · ${p.disabledReason}` : ""}</span>
      </summary>
      <div className="cmd-row" title="hostile_sides: 표적 ID가 있는 타격은 표적 진영이 이 안이어야 한다. 비우면 보지 않는다">
        <span className="muted">적대 진영</span>
        {SIDES.map((s) => (
          <label key={s} className="check">
            <input type="checkbox" disabled={off} checked={c.hostileSides.includes(s)} onChange={() => toggle(s)} /> {sideLabel(s)}
          </label>
        ))}
      </div>
      <div className="cmd-row">
        <label className="check" title="require_approval: 타격 전 GCS 승인(ApprovalRequest)을 받는다">
          <input type="checkbox" disabled={off} checked={c.requireApproval} onChange={(e) => p.onChange({ ...c, requireApproval: e.target.checked })} /> 타격 전 승인 필요
        </label>
      </div>
      {p.polygonDraft && (
        <div className="cmd-row">
          <span className="muted">
            {p.polygonDraft.kind === "no_strike" ? "타격 금지" : "무기 사용"} 다각형: {p.polygonDraft.vertices.length}점 (지도 좌클릭 추가, 우클릭 취소)
          </span>
          <button disabled={p.polygonDraft.vertices.length === 0} onClick={p.onUndoPolygonVertex}>되돌리기</button>
          <button className="primary" disabled={p.polygonDraft.vertices.length < 3} onClick={p.onFinishPolygon}>완료</button>
          <button onClick={p.onCancelPolygon}>취소</button>
        </div>
      )}
      <AreaList
        title="무기 사용 영역"
        kind="weapons_free"
        areas={c.weaponsFree}
        point={p.point}
        disabled={off}
        onStartPolygon={p.onStartPolygon}
        onChange={(weaponsFree) => p.onChange({ ...c, weaponsFree })}
      />
      <AreaList
        title="타격 금지 영역"
        kind="no_strike"
        areas={c.noStrike}
        point={p.point}
        disabled={off}
        onStartPolygon={p.onStartPolygon}
        onChange={(noStrike) => p.onChange({ ...c, noStrike })}
      />
      <div className="cmd-row">
        <button className="primary" disabled={off || p.dstCount === 0} title={p.disabledReason ?? p.dstLabel} onClick={p.onSend}>
          배포 ({p.dstCount}대)
        </button>
        <span className="muted">{p.dstLabel}</span>
      </div>
    </details>
  );
}

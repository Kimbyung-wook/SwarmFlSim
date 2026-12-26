// IMP-UI-019: GCS 화면 구성 (REQ-UI-001, REQ-UI-002, REQ-UI-007)
// IMP-UI-034: 버스 소스(브리지) 선택, C2 명령 전송·상태 표시, 부대 그룹 단축키 (REQ-UI-002~004, DEC-027)
// IMP-UI-040: 우클릭 임무 메뉴·Ctrl+우클릭 항로 편집·보낸 임무 지도 표시 연결 (REQ-UI-003, REQ-UI-004, DEC-033)
// IMP-UI-083: 보낸 임무 표시를 기체별 현재 행동(ActivityStore)으로 바꾼다. 작업은 TaskStatus로 수행이 확인된 뒤부터 그린다
// IMP-UI-092: 운용 시나리오 보완 연결(docs/51 §4): 재밍·추적·다각형 영역·링크 상실 정책(임무 창), 작업 취소, 승인 패널,
//   시험 진행자 고장 주입, 교전 기준 배포, GCS 수신 트랙(지도)·잔량·편대 리더(선택 패널)
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { create } from "@bufbuild/protobuf";
import type { MessageInitShape } from "@bufbuild/protobuf";
import type { FormationShape, LostLinkPolicy } from "./gen/swarm/v1/c2_pb";
import type { FaultKind } from "./gen/swarm/v1/sim_pb";
import { ParamOwner } from "./gen/swarm/v1/sim_pb";
import { ApprovalPanel } from "./components/ApprovalPanel";
import type { PolygonDraft } from "./components/CriteriaPanel";
import { CriteriaPanel } from "./components/CriteriaPanel";
import { FaultPanel } from "./components/FaultPanel";
import type { ApprovalView } from "./model/approvals";
import { ApprovalStore, approvalRemainingS } from "./model/approvals";
import { FaultLog, faultCommand } from "./model/faults";
import { GcsPicture } from "./model/gcsPicture";
import { SimCommandSchema } from "./gen/swarm/v1/sim_pb";
import { ActivityStore } from "./model/activity";
import type { ActivityMode } from "./model/activityMode";
import { simRate } from "./model/activityMode";
import { BridgeTransport } from "./data/bridgeTransport";
import type { BridgeState, WelcomeInfo } from "./data/bridgeTransport";
import { BusSource, bridgeRoleFor } from "./data/busSource";
import { MockSource } from "./data/mockSource";
import type { DataSource } from "./data/source";
import type { SourceConfig, SourceKind } from "./data/sourceConfig";
import { mockLayout, parseProtocol, parseSourceConfig, withRole, withSource } from "./data/sourceConfig";
import type { MapDataStatus } from "./cesium/viewer";
import type { AircraftModelMode } from "./cesium/aircraftModel";
import type { MapApi, ViewMode } from "./components/MapView";
import { MapView } from "./components/MapView";
import { CommandPanel } from "./components/CommandPanel";
import type { MenuState } from "./components/MissionPanel";
import { MissionMenu, RouteEditor } from "./components/MissionPanel";
import { ParamPanel } from "./components/ParamPanel";
import { ScenarioEditorPanel } from "./components/ScenarioEditorPanel";
import { SelectionPanel } from "./components/SelectionPanel";
import {
  addEditorPolygon,
  addEntity,
  addJamCircle,
  appendWaypointToEntity,
  createDefaultScenario,
  createEntity,
  editorPreviewOverlay,
  moveEntityTo,
  scenarioDocToProto,
  scenarioProtoToDoc,
  type EditorMapTool,
  type ScenarioDocument,
} from "./model/scenarioEditor";
import { distanceBearing } from "./model/racetrack";
import { ROLE_PERMISSIONS, hasPermission, type BridgePermission, type BridgeRole } from "./shared/index";
import { ParamStore, flockingEntities, setParamsCommands } from "./model/params";
import type { ParamScalar } from "./model/params";
import { Toolbar } from "./components/Toolbar";
import type { CameraMode } from "./model/camera";
import type { CriteriaSpec, GeoPoint, MissionSpec, OutgoingC2, TaskKind } from "./model/commands";
import { AREA_MAX_VERTICES, C2Commander } from "./model/commands";
import type { GroupSlot } from "./model/groups";
import { GroupStore, groupId, slotFromKey } from "./model/groups";
import { isAirborneKind } from "./model/entityView";
import { LiveState } from "./model/liveState";
import type { MapPoint, RightClick } from "./model/mapInput";
import type { Overlay } from "./model/missionOverlay";
import type { TaskEntry } from "./model/taskLog";
import { combine, draftOverlay, emptyOverlay, missionOverlay } from "./model/missionOverlay";
import type { RouteDraft } from "./model/routeDraft";
import * as route from "./model/routeDraft";
import { Side } from "./gen/swarm/v1/entity_pb";
import type { SelectMode } from "./model/selection";
import { applySelection, isControllable, pruneSelection } from "./model/selection";
import { ignoresShortcut } from "./model/shortcuts";
import { onTargetsChange } from "./model/deselect";
import { TaskLog } from "./model/taskLog";

/** UI 인스턴스 ID (DEC-020: 여러 UI 동시 접속). 엔티티 ID 규칙을 따른다 */
const UI_ID = `ui-${Math.random().toString(36).slice(2, 8)}`;
const PANEL_REFRESH_MS = 250;
const NOTICE_MS = 4000;
const RECALL_DOUBLE_MS = 400;

interface Conn {
  state: BridgeState;
  detail: string;
}

function makeSource(
  cfg: SourceConfig,
  onConn: (c: Conn) => void,
  onNotice: (m: string) => void,
  onWelcome: (w: WelcomeInfo) => void,
): DataSource {
  if (cfg.kind !== "bus") return new MockSource(cfg.mockUavs ? { scenario: mockLayout(cfg.mockUavs) } : {});
  const role = bridgeRoleFor(cfg.gcs, cfg.role);
  const transport = new BridgeTransport({
    url: cfg.bridgeUrl,
    client: UI_ID,
    role,
    protocol: parseProtocol(location.search),
    operator: cfg.operator ?? undefined,
    gcs: cfg.gcs ?? undefined,
    onState: (state, detail) => onConn({ state, detail: detail ?? "" }),
    onWelcome,
    onDroppedBefore: (k) => onNotice(`브리지 큐 드롭 감지 (DROPPED_BEFORE): ${k}`),
    onError: (code, msg, detail) => {
      if (code === "forbidden") {
        onNotice(`권한 거부(${detail?.role ?? role}): ${detail?.key ?? msg}`);
      } else {
        onNotice(`브리지 ${code}: ${msg}`);
      }
    },
  });
  return new BusSource(transport, { gcs: cfg.gcs, role, onDecodeError: (k, e) => console.warn("decode", k, e) });
}

function errText(e: unknown): string {
  return String(e instanceof Error ? e.message : e);
}

/** 기체 평균 위치 (미리보기 선의 시작점) */
function avgPos(live: LiveState, ids: readonly string[]): GeoPoint | undefined {
  const es = ids.map((id) => live.get(id)).filter((e) => e !== undefined);
  if (!es.length) return undefined;
  const n = es.length;
  return { latDeg: es.reduce((a, e) => a + e.lat, 0) / n, lonDeg: es.reduce((a, e) => a + e.lon, 0) / n, altM: es.reduce((a, e) => a + e.alt, 0) / n };
}

export function App() {
  const cfg = useMemo(() => parseSourceConfig(location.search, import.meta.env, location.hostname), []);
  const [conn, setConn] = useState<Conn | null>(cfg.kind === "bus" ? { state: "connecting", detail: cfg.bridgeUrl } : null);
  const [welcome, setWelcome] = useState<WelcomeInfo | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const noticeTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const flash = useCallback((m: string) => {
    setNotice(m);
    if (noticeTimer.current) clearTimeout(noticeTimer.current);
    noticeTimer.current = setTimeout(() => setNotice(null), NOTICE_MS);
  }, []);
  const source = useMemo(() => makeSource(cfg, setConn, flash, setWelcome), [cfg, flash]);
  const live = useMemo(() => new LiveState(), []);
  const tasks = useMemo(() => new TaskLog(), []);
  const params = useMemo(() => new ParamStore(), []);
  const groups = useMemo(() => new GroupStore(), []);
  const activity = useMemo(
    () =>
      new ActivityStore((id) => {
        const v = params.get(id, ParamOwner.MA)?.values?.["hold_radius_m"];
        return typeof v === "number" ? v : undefined;
      }),
    [params],
  );
  const approvals = useMemo(() => new ApprovalStore(UI_ID), []);
  const picture = useMemo(() => new GcsPicture(), []);
  const faults = useMemo(() => new FaultLog(), []);
  const lastSimUs = useRef(-1n);
  const [criteria, setCriteria] = useState<CriteriaSpec>({ hostileSides: [Side.RED], requireApproval: false, weaponsFree: [], noStrike: [] });
  const [lastPoint, setLastPoint] = useState<GeoPoint | null>(null);
  const [activityMode, setActivityMode] = useState<ActivityMode>("all");
  const [showWez, setShowWez] = useState(true);
  const [aircraftModel, setAircraftModel] = useState<AircraftModelMode>(() => {
    try {
      return localStorage.getItem("swarm.aircraftModel") === "gltf3d" ? "gltf3d" : "billboard";
    } catch {
      return "billboard";
    }
  });
  const onAircraftModel = useCallback((m: AircraftModelMode) => {
    setAircraftModel(m);
    try {
      localStorage.setItem("swarm.aircraftModel", m);
    } catch {
      /* 무시 */
    }
  }, []);
  const [scenarioEditorOpen, setScenarioEditorOpen] = useState(false);
  const [scenarioDoc, setScenarioDoc] = useState<ScenarioDocument>(() => createDefaultScenario());
  const [editorSelectedIdx, setEditorSelectedIdx] = useState(0);
  const [editorMapTool, setEditorMapTool] = useState<EditorMapTool>("none");
  const [editorPolyVerts, setEditorPolyVerts] = useState<GeoPoint[]>([]);
  const [jamCircleCenter, setJamCircleCenter] = useState<GeoPoint | null>(null);
  const [criteriaPolyDraft, setCriteriaPolyDraft] = useState<PolygonDraft | null>(null);
  const [liveApplyName, setLiveApplyName] = useState<string | null>(null);
  const activeGcs = cfg.gcs && source.gcs ? source.gcs : null;
  const effectiveRole: BridgeRole = activeGcs ? (welcome?.role ?? cfg.role) : "observer";
  const effectiveOperator = welcome?.operator ?? cfg.operator ?? UI_ID;
  const effectivePerms: readonly BridgePermission[] = welcome?.permissions ?? ROLE_PERMISSIONS[effectiveRole];
  const commander = useMemo(() => (activeGcs ? new C2Commander(activeGcs, UI_ID, () => live.frame) : null), [activeGcs, live]);
  const [selection, setSelection] = useState<readonly string[]>([]);
  const [viewMode, setViewMode] = useState<ViewMode>("3d");
  const [camera, setCamera] = useState<{ id: string | null; mode: CameraMode }>({ id: null, mode: "free" });
  const [mapStatus, setMapStatus] = useState<MapDataStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [, refresh] = useReducer((n: number) => n + 1, 0);
  const api = useRef<MapApi | null>(null);
  const lastRecall = useRef<{ slot: GroupSlot; at: number } | null>(null);
  const [menu, setMenu] = useState<MenuState | null>(null);
  const [preview, setPreview] = useState<MissionSpec | null>(null);
  const [draft, setDraft] = useState<RouteDraft | null>(null);
  /** 정찰·재밍 다각형을 그리는 중이면 꼭짓점 (IMP-UI-089) */
  const [poly, setPoly] = useState<MapPoint[] | null>(null);
  const polyRef = useRef(poly);
  polyRef.current = poly;
  const menuRef = useRef(menu);
  menuRef.current = menu;
  const draftRef = useRef(draft);
  draftRef.current = draft;

  useEffect(() => {
    const unsub = source.subscribe({
      truth: (f) => live.onTruth(f),
      frameSeq: (n) => live.onFrameSeq(n),
      status: (s) => {
        live.onStatus(s);
        activity.onSimStatus(s.simTimeUs, simRate(s));
        // Reset(모의 시각이 크게 뒤로 감): 지난 실행의 승인 요청·수신 정보·주입 기록을 지운다
        if (lastSimUs.current >= 0n && s.simTimeUs + 1_000_000n < lastSimUs.current) {
          approvals.clear();
          picture.clear();
          faults.clear();
        }
        lastSimUs.current = s.simTimeUs;
      },
      rx: (k, env) => {
        tasks.received(k, env);
        live.onRx(k, env);
        activity.onRx(k, env);
        approvals.onRx(k, env);
        picture.onRx(k, env);
      },
      tx: (k, env) => {
        activity.onTx(k, env);
        approvals.onTx(k, env);
        picture.onTx(k, env);
      },
      scenario: (s) => {
        live.onScenario(s);
        activity.onScenario(s);
        refresh();
      },
      event: (_k, ev) => live.onEvent(ev),
      params: (p) => params.onParams(p),
    });
    source
      .connect()
      .then(() => setError(null))
      .catch((e: unknown) => setError(errText(e)));
    return () => {
      unsub();
      source.close();
    };
  }, [source, live, tasks, params, activity, approvals, picture, faults]);

  useEffect(() => {
    if (conn?.state === "open") setError(null);
  }, [conn?.state]);

  // 패널·도구 막대는 낮은 주기로 다시 그린다. 사라진 엔티티는 선택에서 뺀다
  useEffect(() => {
    const h = setInterval(() => {
      const present = live.ids();
      setSelection((s) => (present.size === 0 ? s : pruneSelection(s, present)));
      refresh();
    }, PANEL_REFRESH_MS);
    return () => clearInterval(h);
  }, [live]);

  const send = useCallback(
    (cmd: MessageInitShape<typeof SimCommandSchema>["cmd"]) => {
      if (!activeGcs) {
        flash("관찰자 모드에서는 sim/ctrl/cmd를 보낼 수 없다 (?gcs=)");
        return;
      }
      try {
        source.send(create(SimCommandSchema, { issuer: UI_ID, cmd }));
      } catch (e) {
        flash(`sim/ctrl/cmd 전송 실패: ${errText(e)}`);
      }
    },
    [activeGcs, source, flash],
  );

  /** 매개변수 변경(DEC-035). 적용 여부는 EntityParams로 돌아온 값으로만 안다 */
  const setParams = useCallback(
    (owner: ParamOwner, ids: readonly string[], values: Record<string, ParamScalar>) => {
      if (!activeGcs) {
        flash("관찰자 모드에서는 sim/ctrl/cmd를 보낼 수 없다 (?gcs=)");
        return;
      }
      try {
        for (const c of setParamsCommands(UI_ID, ids, owner, values)) source.send(c);
      } catch (e) {
        flash(`sim/ctrl/cmd 전송 실패: ${errText(e)}`);
      }
    },
    [activeGcs, source, flash],
  );

  /** 명령 대상: 선택 중 살아 있는 아군 비행체 */
  const targets = selection.filter((id) => {
    const e = live.get(id);
    return e !== undefined && e.alive && isControllable(e) && isAirborneKind(e.kind);
  });
  const targetsRef = useRef(targets);
  targetsRef.current = targets;

  // 대상 선택이 없어지면 찍어 둔 지점·보내지 않은 도형을 지운다 (IMP-UI-079). 보낸 임무 표시는 그대로
  const prevTargetCount = useRef(targets.length);
  useEffect(() => {
    const fx = onTargetsChange(prevTargetCount.current, targets.length, draftRef.current);
    prevTargetCount.current = targets.length;
    if (fx.closeMenu) setMenu(null);
    if (fx.dropDraft) setDraft(null);
  }, [targets.length]);

  const issue = useCallback(
    (make: (c: C2Commander) => OutgoingC2) => {
      if (!commander) {
        flash("GCS가 지정되지 않아 명령을 보낼 수 없다 (?gcs=)");
        return;
      }
      let out: OutgoingC2;
      try {
        out = make(commander);
      } catch (e) {
        flash(errText(e));
        return;
      }
      // 응답이 곧바로 올 수 있으므로(목 소스) 기록을 먼저 남긴다
      const entry = tasks.sent(out);
      // 작업 내용은 tx 구독으로도 돌아오지만(브리지가 되돌려 주지 않을 수 있어) 직접 넣는다. 같은 task_id면 덮어쓴다
      activity.onTx(out.key, out.envelope);
      approvals.onTx(out.key, out.envelope);
      picture.onTx(out.key, out.envelope);
      try {
        source.sendC2(out);
      } catch (e) {
        entry.error = errText(e);
        flash(`명령 전송 실패: ${errText(e)}`);
      }
      refresh();
    },
    [commander, source, tasks, activity, approvals, picture, flash],
  );

  /** 작업 취소 (IMP-UI-088). 새 기록을 만들지 않고 원래 작업에 표시한다 */
  const cancelTask = useCallback(
    (t: TaskEntry) => {
      if (!commander) return;
      try {
        source.sendC2(commander.cancel(t.id, t.assignees));
        tasks.cancelSent(t.id);
      } catch (e) {
        flash(`취소 전송 실패: ${errText(e)}`);
      }
      refresh();
    },
    [commander, source, tasks, flash],
  );

  const answerApproval = useCallback(
    (v: ApprovalView, approved: boolean) => issue((c) => c.approval(v.requestId, approved, v.requester)),
    [issue],
  );

  /** 고장 주입 (IMP-UI-087). 시뮬레이션 통제라 GCS 지정과 무관하다 */
  const injectFault = useCallback(
    (ids: readonly string[], kind: FaultKind, durationS: number) => {
      for (const id of ids) {
        try {
          send(faultCommand(id, kind, durationS));
          faults.injected(id, kind, durationS, live.frame.simTimeUs);
        } catch (e) {
          flash(errText(e));
        }
      }
      refresh();
    },
    [send, faults, live, flash],
  );

  const clearFault = useCallback(
    (id: string, kind: FaultKind) => {
      try {
        send(faultCommand(id, kind, 0, true));
        faults.cleared(id, kind);
      } catch (e) {
        flash(errText(e));
      }
      refresh();
    },
    [send, faults, flash],
  );

  const task = useCallback(
    (kind: TaskKind) => issue((c) => c.task(kind, targetsRef.current)),
    [issue],
  );

  /** 대상 기체 평균 고도(MSL). 없으면 1000 m */
  const avgAlt = useCallback(
    (ids: readonly string[]) => {
      const alts = ids.map((id) => live.get(id)?.alt).filter((a): a is number => a !== undefined);
      return alts.length ? Math.round(alts.reduce((a, b) => a + b, 0) / alts.length) : 1000;
    },
    [live],
  );

  const sendMission = useCallback(
    (spec: MissionSpec, policy: LostLinkPolicy) => {
      const ids = targetsRef.current;
      if (ids.length === 0) return;
      issue((c) => c.mission(spec, ids, undefined, policy));
      setMenu(null);
    },
    [issue],
  );

  /** 항로 전송. 한 번 보낸 항로는 같은 task_id로 다시 보내 전체를 바꾼다 */
  const sendRoute = useCallback((policy: LostLinkPolicy) => {
    const d = draftRef.current;
    if (!d) return;
    const ids = targetsRef.current.length ? targetsRef.current : d.assignees;
    if (ids.length === 0) return;
    let taskId = d.taskId;
    issue((c) => {
      const out = c.mission(route.routeSpec(d), ids, d.taskId ?? undefined, policy);
      taskId = out.taskId ?? null;
      return out;
    });
    setDraft((cur) => (cur ? { ...cur, taskId, assignees: [...ids] } : cur));
  }, [issue]);

  const onRightClick = useCallback(
    (rc: RightClick) => {
      if (rc.kind === "menu") {
        // 다각형을 그리는 중이면 꼭짓점을 더한다. 메뉴 지점(첫 꼭짓점)은 그대로
        if (polyRef.current && menuRef.current) {
          const v = polyRef.current;
          if (v.length < AREA_MAX_VERTICES) setPoly([...v, rc.point]);
          return;
        }
        setLastPoint({ latDeg: rc.point.latDeg, lonDeg: rc.point.lonDeg, altM: rc.point.heightM });
        const e = rc.entityId ? live.get(rc.entityId) : undefined;
        const targetId = e && e.alive && e.side === Side.RED ? e.id : null;
        const targetKind = targetId && e ? e.kind : null;
        setMenu({ point: rc.point, targetId, targetKind });
      } else if (rc.kind === "waypoint") {
        setMenu(null);
        setDraft((d) => route.addWaypoint(d ?? route.emptyRoute(), rc.point, { altM: avgAlt(targetsRef.current) }));
      }
    },
    [live, avgAlt],
  );

  // 임무 창이 닫히면 다각형 그리기도 끝낸다
  useEffect(() => {
    if (!menu) setPoly(null);
  }, [menu]);

  // 편집기 닫힘 시 지도 편집 도구 자동 해제 (docs/64 §2.2)
  useEffect(() => {
    if (!scenarioEditorOpen) {
      setEditorMapTool("none");
      setEditorPolyVerts([]);
      setJamCircleCenter(null);
    }
  }, [scenarioEditorOpen]);

  const onWaypointDrag = useCallback((i: number, p: MapPoint) => {
    if (scenarioEditorOpen) {
      setScenarioDoc((doc) => moveEntityTo(doc, i, { lat_deg: p.latDeg, lon_deg: p.lonDeg, alt_m: p.heightM }));
      setEditorSelectedIdx(i);
      return;
    }
    setDraft((d) => (d && i < d.waypoints.length ? route.moveWaypoint(d, i, p) : d));
  }, [scenarioEditorOpen]);

  const onMapLeftClick = useCallback((p: MapPoint) => {
    const gp: GeoPoint = { latDeg: p.latDeg, lonDeg: p.lonDeg, altM: p.heightM };
    if (scenarioEditorOpen && editorMapTool !== "none") {
      if (editorMapTool === "add_waypoint") {
        setScenarioDoc((doc) => appendWaypointToEntity(doc, editorSelectedIdx, { lat_deg: p.latDeg, lon_deg: p.lonDeg, alt_m: p.heightM }));
      } else if (editorMapTool === "place_target") {
        setScenarioDoc((doc) => {
          const next = addEntity(doc, createEntity(doc, "ground_target", { lat_deg: p.latDeg, lon_deg: p.lonDeg, alt_m: 0 }));
          setEditorSelectedIdx(next.entities.length - 1);
          return next;
        });
      } else if (editorMapTool === "draw_jam_circle") {
        if (!jamCircleCenter) {
          setJamCircleCenter(gp);
          flash("재밍 구역 중심 지정 — 반경 지점을 한 번 더 클릭하세요");
        } else {
          const { distM } = distanceBearing(jamCircleCenter, gp);
          setScenarioDoc((doc) => addJamCircle(doc, { lat_deg: jamCircleCenter.latDeg, lon_deg: jamCircleCenter.lonDeg, alt_m: 0 }, Math.max(100, distM)));
          setJamCircleCenter(null);
          flash(`재밍 원 구역 추가 (반경 ${Math.round(distM)} m)`);
        }
      } else if (editorMapTool === "draw_polygon") {
        setEditorPolyVerts((prev) => (prev.length < AREA_MAX_VERTICES ? [...prev, gp] : prev));
      }
      return;
    }
    if (criteriaPolyDraft) {
      setCriteriaPolyDraft((prev) =>
        prev && prev.vertices.length < AREA_MAX_VERTICES ? { ...prev, vertices: [...prev.vertices, gp] } : prev,
      );
    }
  }, [scenarioEditorOpen, editorMapTool, editorSelectedIdx, jamCircleCenter, criteriaPolyDraft, flash]);

  const formation = useCallback(
    (shape: FormationShape, spacingM: number) => {
      const ids = targetsRef.current;
      // 선택이 그룹 하나와 같으면 그 그룹 ID를, 아니면 첫 기체 기준 ID를 쓴다
      const slot = groups.slotOf(ids[0] ?? "");
      const same = slot !== null && groups.get(slot).length === ids.length && ids.every((id) => groups.slotOf(id) === slot);
      const gid = same ? groupId(slot) : `fmn-${ids[0] ?? "x"}`;
      issue((c) => c.formation(gid, ids, shape, spacingM));
    },
    [issue, groups],
  );

  const assignGroup = useCallback(
    (slot: GroupSlot) => {
      const ids = targetsRef.current;
      for (const ch of groups.assign(slot, ids)) {
        if (ch.members.length === 0 && ch.previous.length === 0) continue;
        issue((c) => c.group(groupId(ch.slot), ch.members, ch.previous));
      }
      flash(ids.length ? `그룹 ${slot} 지정: ${ids.length}대` : `그룹 ${slot} 해제`);
    },
    [groups, issue, flash],
  );

  const recallGroup = useCallback(
    (slot: GroupSlot) => {
      const ids = groups.recall(slot, live.ids());
      setSelection(ids);
      const now = performance.now();
      const last = lastRecall.current;
      if (last && last.slot === slot && now - last.at < RECALL_DOUBLE_MS && ids.length) api.current?.flyTo(ids[0]);
      lastRecall.current = { slot, at: now };
    },
    [groups, live],
  );

  const onSelect = useCallback((hits: string[], mode: SelectMode) => setSelection((s) => applySelection(s, hits, mode)), []);

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (ignoresShortcut(ev.key, ev.target)) return;
      // ev.code(Digit1)로 읽어 Shift·키보드 배치에 상관없이 숫자를 얻는다
      const digit = ev.code.startsWith("Digit") ? slotFromKey(ev.code.slice(5)) : null;
      if (ev.key === "Escape") {
        // 열린 임무 창을 먼저 닫는다
        if (menuRef.current || draftRef.current) {
          setMenu(null);
          setDraft(null);
          return;
        }
        setSelection([]);
        setCamera({ id: null, mode: "free" });
      } else if (ev.key.toLowerCase() === "a" && (ev.ctrlKey || ev.metaKey)) {
        ev.preventDefault();
        setSelection(live.frame.entities.filter((e) => e.alive && isControllable(e)).map((e) => e.id));
      } else if (digit && (ev.ctrlKey || ev.metaKey || ev.altKey)) {
        // Chrome은 Ctrl+1~9를 탭 전환에 먼저 쓰므로 Alt+숫자도 받는다
        ev.preventDefault();
        assignGroup(digit);
      } else if (digit && !ev.shiftKey) {
        recallGroup(digit);
      } else if (ev.key.toLowerCase() === "h" && !ev.ctrlKey && !ev.altKey) {
        if (targetsRef.current.length) task("hold");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [live, assignGroup, recallGroup, task]);

  // 추종 대상이 선택에서 빠지면 자유 시점으로 돌아간다
  useEffect(() => {
    if (camera.id && !selection.includes(camera.id)) setCamera({ id: null, mode: "free" });
  }, [selection, camera.id]);

  const onSource = (k: SourceKind) => {
    if (k !== cfg.kind) location.search = withSource(location.search, k);
  };
  const onRole = (r: BridgeRole) => {
    if (r !== cfg.role) location.search = withRole(location.search, r);
  };

  const observer = !activeGcs;
  const baseBlock = observer
    ? "관찰자 모드"
    : cfg.kind === "bus" && conn?.state !== "open"
      ? "브리지 미연결"
      : null;
  const replayBlock = live.status?.replay ? "재생 중에는 쓸 수 없다" : null;
  const c2Reason = baseBlock ?? (!hasPermission(effectivePerms, "c2_task") ? "권한 필요: operator 이상" : null);
  const mpReason = baseBlock ?? (!hasPermission(effectivePerms, "mp_plan") ? "권한 필요: operator 이상" : null);
  const approvalReason = baseBlock ?? (!hasPermission(effectivePerms, "c2_approval") ? "권한 필요: approver 또는 admin" : null);
  const runReason = baseBlock ?? replayBlock ?? (!hasPermission(effectivePerms, "sim_run") ? "권한 필요: operator 이상" : null);
  const paramReason = baseBlock ?? replayBlock ?? (!hasPermission(effectivePerms, "set_params") ? "권한 필요: operator 이상" : null);
  const faultReason = baseBlock ?? replayBlock ?? (!hasPermission(effectivePerms, "sim_fault") ? "권한 필요: admin" : null);
  const loadReason = baseBlock ?? (!hasPermission(effectivePerms, "sim_load") ? "라이브 적용은 admin 역할만 가능" : null);
  const loadRunningReason = cfg.kind === "bus" && conn?.state !== "open" ? "브리지 미연결" : !source.queryScenario ? "버스 소스에서만 지원" : null;

  const liveApplyScenario = useCallback(
    (doc: ScenarioDocument) => {
      if (loadReason) {
        flash(loadReason);
        return;
      }
      try {
        const scenario = scenarioDocToProto(doc);
        send({ case: "load", value: { scenario } });
        setLiveApplyName(doc.name);
        flash(`라이브 적용 요청 전송: ${doc.name}`);
      } catch (e) {
        flash(`라이브 적용 실패: ${errText(e)}`);
      }
    },
    [loadReason, send, flash],
  );

  const loadRunningScenario = useCallback(async () => {
    if (!source.queryScenario) {
      flash("현재 데이터 소스는 실행 중 시나리오 조회(get)를 지원하지 않습니다");
      return;
    }
    try {
      const proto = await source.queryScenario(2000);
      if (!proto) {
        flash("적재된 시나리오가 없습니다");
        return;
      }
      const next = scenarioProtoToDoc(proto);
      setScenarioDoc(next);
      setEditorSelectedIdx(0);
      flash(`실행 중 시나리오 불러오기 완료: ${next.name} (${next.entities.length}개 엔티티)`);
    } catch (e) {
      flash(`시나리오 불러오기 실패: ${errText(e)}`);
    }
  }, [source, flash]);

  // 교전 기준 받는 기체: 선택한 아군 비행체, 없으면 살아 있는 아군 비행체 모두
  const allFriendly = live.frame.entities.filter((e) => e.alive && isControllable(e) && isAirborneKind(e.kind)).map((e) => e.id);
  const critDst = targets.length ? targets : allFriendly;
  const nowUs = activity.simNowUs();
  const pendingApprovals = approvals.pending();
  const recentApprovals = approvals.list().filter((v) => !pendingApprovals.includes(v)).slice(0, 5);

  // 지도 도형: 편집기 미리보기, 편집 중 항로, 메뉴 미리보기, 교전 기준 원/다각형
  const overlays: Overlay[] = [];
  if (scenarioEditorOpen) {
    overlays.push(editorPreviewOverlay(scenarioDoc, editorSelectedIdx));
    if (editorPolyVerts.length > 0) {
      overlays.push({
        points: editorPolyVerts.map((v, i) => ({ pos: v, label: `P${i + 1}`, style: "draft" as const })),
        lines: editorPolyVerts.length >= 2 ? [{ positions: editorPolyVerts.length >= 3 ? [...editorPolyVerts, editorPolyVerts[0]] : editorPolyVerts, style: "draft" as const }] : [],
        circles: [],
      });
    }
  }
  if (draft) overlays.push(draftOverlay(draft));
  if (menu && preview) overlays.push(missionOverlay(preview, "pending", "", avgPos(live, targets)));
  // GCS가 받은 공유 트랙(TrackShare, IMP-UI-090): 출처 기체를 붙인다. 표적 실제 위치(truth)가 아니다
  for (const t of picture.sharedTracks(nowUs)) {
    overlays.push({ points: [{ pos: t.pos, label: `트랙 ${t.targetId || t.trackId} ← ${t.source}`, style: "sent" }], lines: [], circles: [] });
  }
  // 편집 중인 교전 기준 영역 (원 + 다각형)
  for (const [areas, name] of [[criteria.weaponsFree, "무기 사용"], [criteria.noStrike, "타격 금지"]] as const) {
    for (const a of areas) {
      if (a.polygon && a.polygon.length >= 3) {
        overlays.push({ points: [{ pos: a.polygon[0], label: name, style: "draft" }], lines: [{ positions: [...a.polygon, a.polygon[0]], style: "draft" }], circles: [] });
      } else {
        overlays.push({ points: [{ pos: a.center, label: name, style: "draft" }], lines: [], circles: [{ center: a.center, radiusM: a.radiusM, style: "draft" }] });
      }
    }
  }
  if (criteriaPolyDraft && criteriaPolyDraft.vertices.length > 0) {
    const vs = criteriaPolyDraft.vertices;
    overlays.push({
      points: vs.map((v, i) => ({ pos: v, label: `${criteriaPolyDraft.kind === "no_strike" ? "금지" : "무기"} ${i + 1}`, style: "draft" as const })),
      lines: vs.length >= 2 ? [{ positions: vs.length >= 3 ? [...vs, vs[0]] : vs, style: "draft" as const }] : [],
      circles: [],
    });
  }
  const overlayKey = JSON.stringify(overlays);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const overlay = useMemo(() => (overlays.length ? combine(...overlays) : emptyOverlay()), [overlayKey]);
  const liveStatusNote = liveApplyName && live.status?.scenarioName === liveApplyName ? `라이브 적용 완료: ${liveApplyName}` : null;
  const mapLeftClickActive = (scenarioEditorOpen && editorMapTool !== "none" && editorMapTool !== "drag_entity") || criteriaPolyDraft !== null;

  return (
    <div className="app">
      <Toolbar
        source={cfg.kind}
        onSource={onSource}
        conn={conn}
        gcs={activeGcs}
        role={effectiveRole}
        operator={effectiveOperator}
        onRole={onRole}
        permissions={effectivePerms}
        status={live.status}
        stalled={conn?.state !== "closed" && live.stalled()}
        waitingWarning={live.waitingWarning()}
        missedFrames={live.missedFrames}
        simTimeUs={live.frame.simTimeUs}
        epochUtcUs={live.epochUtcUs}
        simCtrlReason={runReason}
        frame={live.frame.frame}
        entityCount={live.frame.entities.length}
        mapStatus={mapStatus}
        viewMode={viewMode}
        onViewMode={setViewMode}
        aircraftModel={aircraftModel}
        onAircraftModel={onAircraftModel}
        activityMode={activityMode}
        onActivityMode={setActivityMode}
        showWez={showWez}
        onToggleWez={() => setShowWez((v) => !v)}
        scenarioEditorOpen={scenarioEditorOpen}
        onToggleScenarioEditor={() => setScenarioEditorOpen((v) => !v)}
        onStart={() => send({ case: "start", value: { rate: 1 } })}
        onPause={() => send({ case: "pause", value: {} })}
        onResume={() => send({ case: "resume", value: {} })}
        onStep={() => send({ case: "step", value: { frames: 1 } })}
        onReset={() => send({ case: "reset", value: {} })}
        onRate={(rate) => send({ case: "setRate", value: { rate } })}
        onFit={() => {
          setCamera({ id: null, mode: "free" });
          api.current?.fitAll();
        }}
      />
      {error && <div className="error">데이터 소스 연결 실패: {error}</div>}
      {notice && <div className="notice">{notice}</div>}
      <div className="main">
        <MapView
          live={live}
          selection={selection}
          onSelect={onSelect}
          viewMode={viewMode}
          aircraftModel={aircraftModel}
          cameraMode={camera.mode}
          followId={camera.id}
          onReady={(a, s) => {
            api.current = a;
            setMapStatus(s);
          }}
          hasTargets={targets.length > 0}
          onRightClick={onRightClick}
          overlay={overlay}
          onWaypointDrag={onWaypointDrag}
          mapLeftClickActive={mapLeftClickActive}
          onMapLeftClick={onMapLeftClick}
          activity={activity}
          activityMode={activityMode}
          picture={picture}
          showWez={showWez}
        />
        <aside className="panel">
          {scenarioEditorOpen && (
            <ScenarioEditorPanel
              doc={scenarioDoc}
              onChange={setScenarioDoc}
              mapPoint={lastPoint}
              selectedIdx={editorSelectedIdx}
              onSelectIdx={setEditorSelectedIdx}
              mapTool={editorMapTool}
              onMapTool={(t) => {
                setEditorMapTool(t);
                if (t !== "draw_polygon") setEditorPolyVerts([]);
                if (t !== "draw_jam_circle") setJamCircleCenter(null);
              }}
              editorPolyCount={editorPolyVerts.length}
              onFinishEditorPoly={(kind) => {
                if (editorPolyVerts.length >= 3) {
                  setScenarioDoc((doc) =>
                    addEditorPolygon(
                      doc,
                      kind,
                      editorPolyVerts.map((v) => ({ lat_deg: v.latDeg, lon_deg: v.lonDeg, alt_m: v.altM })),
                    ),
                  );
                }
                setEditorPolyVerts([]);
              }}
              onCancelEditorPoly={() => setEditorPolyVerts([])}
              onLiveApply={liveApplyScenario}
              liveApplyDisabledReason={loadReason}
              onLoadRunning={() => void loadRunningScenario()}
              loadRunningDisabledReason={loadRunningReason}
              liveStatusNote={liveStatusNote}
              onNotice={flash}
              onClose={() => setScenarioEditorOpen(false)}
            />
          )}
          {menu && !draft && (
            <MissionMenu
              menu={menu}
              polygon={poly}
              onPolygon={setPoly}
              targetCount={targets.length}
              targetIds={targets}
              loadoutOf={(id) => picture.loadout(id)}
              disabledReason={c2Reason}
              defaultAltM={avgAlt(targets)}
              onPreview={setPreview}
              onSend={sendMission}
              onClose={() => setMenu(null)}
            />
          )}
          {draft && (
            <RouteEditor
              draft={draft}
              targetCount={targets.length}
              disabledReason={c2Reason}
              flocking={flockingEntities(params, targets)}
              onAltitude={(i, v) => setDraft((d) => d && route.setAltitude(d, i, v))}
              onSpeed={(i, v) => setDraft((d) => d && route.setSpeed(d, i, v))}
              onAction={(i, a) => setDraft((d) => d && route.setAction(d, i, a))}
              onRemove={(i) => setDraft((d) => d && route.removeWaypoint(d, i))}
              onReorder={(f, t) => setDraft((d) => d && route.reorderWaypoint(d, f, t))}
              onLoop={(loop) => setDraft((d) => d && { ...d, loop })}
              onSend={sendRoute}
              onCancel={() => setDraft(null)}
            />
          )}
          <ApprovalPanel
            pending={pendingApprovals}
            recent={recentApprovals}
            remainingS={(v) => {
              const t = params.get(v.requester, ParamOwner.MA)?.values?.["approval_timeout_s"];
              return approvalRemainingS(v, typeof t === "number" ? t : undefined, nowUs);
            }}
            disabledReason={approvalReason}
            onAnswer={answerApproval}
          />
          <SelectionPanel
            ids={selection}
            loadoutOf={(id) => picture.loadout(id)}
            groupOf={(id) => picture.group(id)}
            statusOf={(id) => picture.systemStatus(id)}
            entities={selection.map((id) => live.get(id))}
            followId={camera.id}
            cameraMode={camera.mode}
            onFocus={(id) => {
              setCamera({ id: null, mode: "free" });
              api.current?.flyTo(id);
            }}
            onRemove={(id) => setSelection((s) => s.filter((x) => x !== id))}
            onClear={() => setSelection([])}
            onCamera={(id, mode) => setCamera({ id, mode })}
          />
          {selection.length > 0 && (
            <ParamPanel
              store={params}
              version={params.version}
              ids={selection}
              disabledReason={paramReason}
              onSet={setParams}
            />
          )}
          <CommandPanel
            targets={targets}
            disabledReason={c2Reason}
            groups={groups.entries()}
            tasks={tasks.list()}
            rx={tasks.recentRx}
            onHold={() => task("hold")}
            onRtb={() => task("returnToBase")}
            onFormation={formation}
            onAssignGroup={assignGroup}
            onRecallGroup={recallGroup}
            onEditRoute={(t) => {
              if (t.mission?.kind !== "route") return;
              setMenu(null);
              setDraft(route.draftFromSpec(t.mission, t.id, t.assignees));
            }}
            onCancelTask={cancelTask}
          />
          <section className="extra">
            <CriteriaPanel
              value={criteria}
              onChange={setCriteria}
              point={lastPoint}
              polygonDraft={criteriaPolyDraft}
              onStartPolygon={(kind) => {
                setEditorMapTool("none");
                setCriteriaPolyDraft({ kind, vertices: [] });
              }}
              onUndoPolygonVertex={() =>
                setCriteriaPolyDraft((prev) => (prev ? { ...prev, vertices: prev.vertices.slice(0, -1) } : prev))
              }
              onFinishPolygon={() => {
                if (!criteriaPolyDraft || criteriaPolyDraft.vertices.length < 3) return;
                const { kind, vertices } = criteriaPolyDraft;
                const area = { center: vertices[0], radiusM: 0, polygon: vertices };
                setCriteria((cur) =>
                  kind === "no_strike"
                    ? { ...cur, noStrike: [...cur.noStrike, area] }
                    : { ...cur, weaponsFree: [...cur.weaponsFree, area] },
                );
                setCriteriaPolyDraft(null);
              }}
              onCancelPolygon={() => setCriteriaPolyDraft(null)}
              dstCount={critDst.length}
              dstLabel={targets.length ? "선택한 아군 기체" : "모든 아군 비행체"}
              disabledReason={mpReason}
              onSend={() => issue((c) => c.engagementCriteria(criteria, critDst))}
            />
            <FaultPanel ids={selection} disabledReason={faultReason} active={faults.active(nowUs)} onInject={injectFault} onClear={clearFault} />
          </section>
        </aside>
      </div>
    </div>
  );
}

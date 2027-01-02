# 웹 GUI 시나리오 편집기 고도화 상세 설계서

- **적용 근거**: `REQ-CFG-001` (시나리오 설정·검증), `DEC-050` (엔티티 ID 25자 제한), `DEC-109` (`sim/ctrl/scenario` 조회), `DEC-132` (GUI 시나리오 편집기 고도화), `DEC-138` (독립 FPV 예약 슬롯), `DEC-141` (`sim/ctrl/agent_state` 조회·계약 `0.28.0`)
- **관련 문서**: [02_registry.md](../00_core/02_registry.md) · [10_contracts.md](../00_core/10_contracts.md) · [62_swarm_algorithms_lit.md](../30_research/62_swarm_algorithms_lit.md) · [63_ui_rbac_design.md](63_ui_rbac_design.md)
- **구현 대상 모듈**: `ui/src/model/scenarioEditor.ts`, `ui/src/components/ScenarioEditorPanel.tsx`, `ui/src/map/` (편집 미리보기·드래그·클릭 인터랙션), `ui/src/data/busSource.ts`

---

## 1. 현행 `IMP-UI-100` 분석 및 공백 정리

현행 구현(`ui/src/model/scenarioEditor.ts`, `ui/src/components/ScenarioEditorPanel.tsx`)은 계약 `0.27.0` 기준의 순수 폼 편집기다.

| 영역 | 현행 (`IMP-UI-100`) | 식별된 공백 및 고도화 목표 |
|---|---|---|
| **지도 인터랙션** | 우클릭 좌표(`mapPoint`)를 버튼 클릭으로 단일 엔티티 초기 위치에 복사하는 수준 | 지도 클릭으로 **항로점 추가/삭제**, **표적·재밍 구역(원/다각형) 배치**, **편집 미리보기 레이어**, **선택 기체 위치 드래그** 지원 |
| **MA 플러그인·파라미터** | `MA_PLUGINS` 7종(`waypoint`~`hold`), `ma_params` 폼 편집 UI 부재 | 신규 MA 4종(`cbba_strike`, `hybrid_flocking`, `olfati_flocking`, `acs_flocking`) 추가 및 `ca_mode`·`vfg_mode`·`peer_broadcast_hz` 등 프리셋·검증 UI 제공 |
| **브리지 라이브 연동** | JSON 파일 가져오기/다운로드/복사만 지원(실행 중 시뮬레이터 연동 불가) | 브리지 경유 **라이브 적용(`LoadScenario`, `admin` 전용)** + **`get` 역불러오기(`sim/ctrl/scenario`, `sim/ctrl/agent_state`)** |
| **계약 버전 표기** | 헤더·검증 문구 `0.27.0` 고정 | `0.28.0` 정합 및 신규 MA 파라미터 스키마 검증 반영 |

---

## 2. 지도 인터랙션 연동 설계

편집기 패널이 열려 있는 동안 지도(`ui/src/map/`)는 **편집 도구 모드(`EditorMapTool`)** 를 선택적으로 활성화하고, 편집 중인 `ScenarioDocument`를 별도 **미리보기 레이어**로 렌더링한다.

### 2.1 편집 도구 모드 (`EditorMapTool`)

| 모드 | 지도 동작 | 모델 반영 대상 |
|---|---|---|
| `none` (기본) | 기존 지도 선택·우클릭 임무 메뉴 유지 | `mapPoint` 갱신만 수행 |
| `drag_entity` | 미리보기 레이어의 선택 엔티티 마커를 좌클릭 드래그 → 위경도 실시간 갱신 | `entities[selectedIdx].initial.position.{lat_deg, lon_deg}` |
| `add_waypoint` | 지도 좌클릭마다 항로점 추가, 우클릭/버튼으로 마지막 점 삭제·종료 | `dynamics === "scripted"`이면 `entity.script_path`, `uav`이면 초기 `mission_plan.tasks`의 `route.waypoints` |
| `place_target` | 지도 좌클릭 지점에 `ground_target` 또는 `air_target` 즉시 생성·선택 | `entities` 배열에 `createEntity(doc, kind, pt)` 추가 |
| `draw_jam_circle` | 첫 클릭 중심 → 드래그/둘째 클릭 반경(m)으로 재밍 구역 원 생성 | `jammer_site` 엔티티 또는 `engagement_criteria` 영역 미리보기 |
| `draw_polygon` | 지도 좌클릭으로 꼭짓점 3개 이상 추가 → 더블클릭/`완료`로 닫힌 다각형 확정 | `engagement_criteria.no_strike` / `weapons_free` 또는 다각형 탐색/재밍 영역 |

### 2.2 미리보기 레이어 규칙

- 편집 중인 `ScenarioDocument`의 엔티티·항로(`script_path` / 초기 `route.waypoints`)·원/다각형 구역을 실시간 버스 `truth/state` 레이어와 시각적으로 구분(점선 외곽·반투명 채움·`[편집]` 라벨)한다.
- 편집기 패널을 닫으면 `EditorMapTool`을 `none`으로 초기화하고 미리보기 레이어를 숨겨 운용 화면과 간섭하지 않는다.

---

## 3. 신규 MA 4종 및 파라미터 프리셋·검증 설계

`algorithms/pyproject.toml`에 정식 등록된 신규 MA 4종을 `MA_PLUGINS`에 편입하고, 선택 시 핵심 `ma_params`를 폼으로 편집·검증할 수 있게 한다.

### 3.1 `MA_PLUGINS` 확장 및 기본 프리셋

| MA 플러그인 | 근거 | 핵심 프리셋 파라미터 (`ma_params`) | 스키마·범위 검증 규칙 |
|---|---|---|---|
| `cbba_strike` | `IMP-AGT-084` (Choi et al. 2009) | `max_bundle: 3`, `discount: 0.99`, `cbba_hz: 2.0`, `comm_range_m: 0`, `peer_hz: 1.0`, `track_share_hz: 1.0`, `settle_rounds: 3` | `max_bundle` 정수 `1..10`, `discount` `(0.5..1.0]`, `cbba_hz` `0.1..50.0`, `comm_range_m >= 0` |
| `hybrid_flocking` | `IMP-AGT-086` (Song et al. 2023) | `flocking_model: "hybrid_acs"`, `ca_mode: "apf"`, `vfg_mode: "auto"`, `mahalanobis: false`, `safe_radius_m: 32.0`, `separation_m: 70.0`, `peer_broadcast_hz: 1.0` | `ca_mode ∈ {"none","apf","orca","cbf"}`, `vfg_mode ∈ {"auto","straight","orbit","racetrack"}`, `peer_broadcast_hz` `0.1..50.0` |
| `olfati_flocking` | `IMP-AGT-086` (Olfati-Saber 2006) | `flocking_model: "olfati_saber"`, `ca_mode: "apf"`, `vfg_mode: "auto"`, `separation_m: 70.0`, `peer_broadcast_hz: 1.0` | `hybrid_flocking`과 동일 선택지·범위 검증 |
| `acs_flocking` | `IMP-AGT-086` (Cucker-Smale 2007 / 정재휘 2020) | `flocking_model: "cucker_smale"`, `ca_mode: "apf"`, `mahalanobis: false`, `cs_beta: 0.35`, `peer_broadcast_hz: 1.0` | `cs_beta` `0.01..2.0` (`> 0.5` 시 무조건 정렬 미보장 `warning`) |

- **UI 파라미터 별칭 정합**: 사용자가 프리셋 드롭다운에서 `ca_mode`(`none`/`apf`/`orca`/`cbf`), `vfg_mode`(`auto`/`straight`/`orbit`/`racetrack`, UI 라벨 "VFG 패턴"), `peer_broadcast_hz`를 선택하면 실제 `algorithms/` `ParamDef` 이름 그대로 `entity.autonomy.ma_params`에 기록한다.
- **100대 운용 경고(`DEC-136`)**: 군집 MA(`flocking`, `hybrid_flocking`, `olfati_flocking`, `acs_flocking`)를 가진 기체가 50대 이상이고 `peer_broadcast_hz > 1.0`이면 `validateScenario`가 `warning`을 표시한다.

---

## 4. 브리지 경유 라이브 적용 및 실행 중 시나리오 역불러오기

### 4.1 라이브 적용 (`LoadScenario`, `admin` 전용)

1. **사전 조건**:
   - 데이터 소스가 `bus`이고 브리지 연결 상태가 `open`
   - `welcome.permissions`에 `"sim_load"` 포함(`role === "admin"`) — `operator`/`approver`/`observer`는 버튼 비활성(`docs/10_architecture/63_ui_rbac_design.md` §6)
   - `validateScenario(doc)`의 `error` 건수가 `0`
2. **변환 및 송출**:
   - 순수 변환 함수 `scenarioDocToProto(doc: ScenarioDocument): Scenario`가 `ScenarioDocument`를 `swarm.v1.Scenario` Protobuf로 변환한다(`scenario/src/swarm_scenario/` 규칙과 동일하게 `EntitySpec`, `MapSpec`, `RunSpec`, `MissionPlan`, `EngagementCriteria`, `LinkProfile` 매핑).
   - `SimCommand { issuer: operatorId, load: LoadScenario { scenario } }`를 `BusSource.send()`로 `sim/ctrl/cmd`에 발행한다.
   - `Core`의 `SimStatus.scenario_name === doc.name` 수신 시 성공 배너를 표시한다.

### 4.2 실행 중 시나리오 역불러오기 (`get` 조회, 전 역할 허용)

1. 편집기 상단 `[실행 중 시나리오 불러오기]` 버튼 클릭 시:
   - `BusSource.queryScenario(timeoutMs = 2000)` → 브리지 `{"op":"get","type":"get","id":...,"key":"sim/ctrl/scenario","timeout_ms":2000}` 요청.
   - `get_reply.samples[0]`의 `payload_b64`를 `ScenarioSchema`로 디코드 → `scenarioProtoToDoc(proto)`로 `ScenarioDocument` 변환 후 편집기 상태에 반영한다.
   - 선택적으로 `sim/ctrl/agent_state`도 함께 조회해 실행 중 활성 작업·승인 요약(읽기 전용 상태 배지)을 표시한다(`O-54`, `DEC-141`).
   - 응답이 비어 있으면(`samples: []`) `"적재된 시나리오가 없습니다"` 안내를 표시하고 현재 편집 문서를 유지한다.

### 4.3 데이터 흐름

```mermaid
flowchart LR
    MAP["CesiumJS 지도<br/>(클릭·드래그·미리보기 레이어)"] <-->|"EditorMapTool<br/>(항로점·표적·구역·드래그)"| ED["ScenarioEditorPanel<br/>(ScenarioDocument + validateScenario)"]
    JSON["JSON 파일 / 클립보드"] <-->|"parse / serialize"| ED
    ED -->|"scenarioDocToProto<br/>SimCommand.load (admin 전용)"| BUS["BusSource / BridgeTransport"]
    BUS -->|"get(sim/ctrl/scenario)<br/>scenarioProtoToDoc"| ED
    BUS <-->|"WS /bus (Binary + JSON get)"| BR["swarm-bridge (RBAC 강제)"]
    BR <-->|"Zenoh"| CORE["Sim Core / Agent"]
```

---

## 5. 병행 구현 UI 편의기능 인터페이스 정합 메모

Wave 2에서 편집기 고도화와 함께 구현되는 UI 편의기능 3종은 지도 레이어 및 편집 모델과 아래 인터페이스로 정합한다.

| 편의기능 | 인터페이스·상태 정합 | 편집기/지도 충돌 방지 규칙 |
|---|---|---|
| **① 3D 기체 모델 토글** | `MapViewOptions.aircraftModel: "billboard" | "gltf3d"` (기본 `"billboard"`, Toolbar/설정 토글, `localStorage` 영속). 3D 모드 시 `EntityState.kinematics.attitude`(NED→FRD 쿼터니언)로 기체 자세 회전 렌더링 | 기체 50대 이상 시 LOD 자동 폴백 또는 성능 경고 배지 표시; 편집 미리보기 마커는 항상 2D 아이콘 유지 |
| **② 레이스트랙 앵커 A/B 드래그 핸들** | `RacetrackDraft { anchorA: GeoPoint; anchorB: GeoPoint; radiusM: number; direction: "cw" | "ccw" }` → 중점 `center = mid(A,B)`, `legLengthM = dist(A,B)`, `axisHeadingDeg = bearing(A,B)`로 `RacetrackShape` / `RacetrackCurve` 산출(`DEC-034`) | `EditorMapTool === "none"`이고 레이스트랙 명령 편집 중일 때만 핸들 활성화(드래그 충돌 방지) |
| **③ 다각형 교전 기준 지도 클릭 그리기** | `PolygonDraft { kind: "no_strike" | "weapons_free"; vertices: GeoPoint[] }` — 좌클릭 꼭짓점 추가(최소 3점), 우클릭 되돌리기, 완료 시 `EngagementCriteria`(`c2`/`mp`) 즉시 송출 또는 편집기 `doc.engagement_criteria`에 저장 | 편집기가 열려 `draw_polygon` 모드이면 편집기 문서에 저장, 닫혀 있으면 실시간 교전 기준 배포 경로로 분기 |

---

## 6. 검증 시나리오 및 시험 계획 (`TC-UI-*`)

| TC ID | 검증 대상 | 통과 기준 |
|---|---|---|
| `TC-UI-097` | 신규 MA 4종 프리셋·검증 (`scenarioEditor.ts`) | `cbba_strike`·`hybrid_flocking`·`olfati_flocking`·`acs_flocking` 선택 시 기본 `ma_params` 적용, 잘못된 `ca_mode`/`vfg_mode`/`discount`/`cs_beta` 범위 오류·경고 검출 |
| `TC-UI-098` | Proto 왕복 변환 (`scenarioDocToProto` ↔ `scenarioProtoToDoc`) | 엔티티·페이로드(`deployed_autonomy` 포함)·`ma_params`·`script_path`·`mission_plan`·`engagement_criteria` 왕복 손실 0건 |
| `TC-UI-099` | 지도 인터랙션 연동 (`ScenarioEditorPanel` + `EditorMapTool`) | 지도 클릭 항로점 추가/삭제, 표적·원/다각형 구역 배치, 기체 위치 드래그가 `ScenarioDocument`에 반영되고 `validateScenario` 통과 |
| `TC-UI-100` | 라이브 적용(`LoadScenario`) & `get` 역불러오기 | `admin` 역할에서 오류 0건 시 `SimCommand.load` 발행, 비-`admin` 역할에서 버튼 비활성; `get(sim/ctrl/scenario)` 응답으로 편집기 문서 정상 복원 |
| `TC-UI-101` | UI 편의기능 3종 정합 | 3D 기체 모델 토글 상태 전환, 레이스트랙 앵커 A/B → `(center, leg_length_m, axis_heading_deg)` 기하 변환 정확도, 다각형 교전 기준 3점 이상 생성·취소 동작 |

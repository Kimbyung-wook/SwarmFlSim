# WP5 GCS/UI (`ui/`)

TypeScript + React + CesiumJS(Vite). 모듈 코드 `UI`. `ui/monitor/`는 WP6 영역이다.

## 명령

```bash
npm install
```

```bash
npm run dev
```

```bash
npm run build
```

```bash
npm test
```

- `npm run gen:proto`: `../proto/swarm/v1` → `src/gen/` (protobuf-es). `dev`·`build`·`test` 앞에 자동으로 실행된다. `src/gen/`은 커밋하지 않는다.
- 데이터 소스 선택: 도구 막대의 소스 목록 또는 쿼리 `?source=mock`(기본) / `?source=bus`.
  - 버스 소스는 WebSocket 브리지(`bridge/`, DEC-027)로 붙는다. `?bridge=ws://host:8765/bus`(기본 `ws://<페이지 호스트>:8765/bus`, 환경변수 `VITE_BRIDGE_URL`)
  - `?gcs=gcs-01`(기본, 환경변수 `VITE_GCS`): 이 UI가 맡은 GCS. 비우면 관찰자(`role=observer`, DEC-020)로 접속해 C2 명령과 시뮬레이션 통제(`sim/ctrl/cmd`)를 모두 비활성화한다.

## 구조

```mermaid
flowchart LR
    subgraph SRC["data/ (DataSource)"]
        MOCK["MockSource<br/>MockScenario"]
        BUS["BusSource<br/>BridgeTransport"]
    end
    BR["swarm-bridge<br/>(WebSocket, 프로토콜 v1)"]
    BUS <-- "ws://…/bus" --> BR
    LIVE["model/LiveState<br/>FrameView · TrailStore"]
    MAP["components/MapView<br/>cesium/EntityLayer"]
    PANEL["SelectionPanel · CommandPanel · Toolbar"]
    SEL["model/selection"]

    MOCK -- "TruthFrame · SimStatus" --> LIVE
    BUS -- "truth/state · sim/ctrl/status" --> LIVE
    BUS -- "swarm/&lt;gcs&gt;/rx/**" --> TASK["model/TaskLog"]
    CMD["model/C2Commander<br/>GroupStore"] -- "swarm/&lt;gcs&gt;/tx/c2/&lt;msg&gt;" --> SRC
    LIVE -- "렌더 루프(preRender)" --> MAP
    LIVE -- "250 ms 주기" --> PANEL
    MAP -- "화면 좌표" --> SEL
    PANEL -- "SimCommand" --> SRC
```

- `model/`은 Cesium에 의존하지 않는다. 단위 시험은 이 계층과 `data/`를 대상으로 한다.
- 프레임마다 React를 다시 그리지 않는다. 지도는 Cesium 렌더 루프에서 `LiveState`를 읽고, 패널은 250 ms마다 다시 그린다.
- 엔티티는 Cesium Entity API 대신 Billboard·Polyline·Label 프리미티브로 직접 관리한다(엔티티 수 증가 대비).

## 오프라인 지도 (DEC-003, DEC-004, DEC-016)

- Cesium ion 등 외부 서비스에 접속하지 않는다. geocoder·base layer picker를 끈다.
- dev·preview 서버는 저장소 루트 `data/`를 `/data/`로 제공한다. 위치는 `SWARM_DATA_DIR`로 바꿀 수 있다.

| 데이터 | 기본 경로 | 판정 | 없을 때 |
|---|---|---|---|
| 영상 타일(TMS) | `data/tiles/imagery/` | `tilemapresource.xml` 존재 | Cesium 내장 Natural Earth II(저해상도) |
| 지형(quantized-mesh) | `data/tiles/terrain/` | `layer.json` 존재 | 기본 타원체 |

- 환경변수 `VITE_IMAGERY_URL`(TMS 디렉터리 또는 `{z}/{x}/{y}` 템플릿), `VITE_TERRAIN_URL`로 경로를 바꾼다.
- gzip으로 저장된 `.terrain` 파일은 `Content-Encoding: gzip`으로 제공한다(cesium-terrain-builder 산출물).

## 입력 (REQ-UI-002, PRP-UI-001)

| 입력 | 동작 |
|---|---|
| 왼쪽 클릭 | 가장 가까운 엔티티 선택(14 px 이내). 빈 곳은 선택 해제 |
| 왼쪽 드래그 | 박스 선택. 박스 안에 청군 UAV/FPV가 있으면 그것만 고른다 |
| Shift / Ctrl + 선택 | 추가 / 토글 |
| Ctrl+A, Esc | 청군 UAV/FPV 전체 선택, 선택·추종 해제 |
| 오른쪽 드래그, 휠 | 카메라 이동(3D 회전), 확대 |
| 가운데 드래그, Ctrl+오른쪽 드래그 | 기울이기 |
| 오른쪽 클릭(끌지 않음) | 선택한 아군 비행체가 있으면 임무 창을 연다: 이동 · 선회 대기(반경·시간·방향·고도) · 타격 지정(적 위면 target_id, 아니면 aim_point; 무장 aam_short/agm_short/fpv) · 정찰(원 반경). 선택 전체가 한 `TaskCommand`의 대상이 된다 |
| Ctrl(Cmd)+오른쪽 클릭 | 항로점을 순서대로 추가한다. 임무 창에서 항로점별 고도·속력·행위(통과/선회 대기/정찰)를 고치고, 위/아래/삭제로 순서를 바꾼다. 지도에서 점을 왼쪽 버튼으로 끌어 위치를 옮긴다. 전송하면 `RouteTask`로 보내고, 같은 task_id로 다시 보내면 항로 전체가 바뀐다. Esc·취소로 편집을 버린다 |
| 기체 선택 → "매개변수" 패널 | 선택한 기체가 `sim/param`으로 내보낸 매개변수를 계층(기체·제어·유도·행위·결정)별로 보인다. 기본값과 현재값을 함께 보이고, 형식·min/max를 검사한 뒤 "적용"으로 `SimCommand.set_params`를 보낸다(바꾼 이름만). "기본값"은 기본값으로 되돌린다. `runtime`이 아닌 항목은 비활성이다. 여러 기체를 선택하면 이름이 같은 항목만 합쳐 한꺼번에 바꾼다. "적용됨"은 `EntityParams.values`가 바뀐 뒤에만 뜨고, 거부(unknown·type·range·not_runtime)는 항목에 사유로 붙는다 (DEC-035). 시나리오 시작값 편집은 아직 없다 |
| 오른쪽 클릭 → "레이스트랙 선회" | 클릭한 점을 두 원 중심의 중점으로 하는 레이스트랙 선회 대기. 반경·직선 길이·축 방위(진북 시계)·방향·시간을 입력하면 지도에 폐곡선이 미리 보인다. 항로점의 선회 행위에서도 원형/레이스트랙을 고를 수 있다 (DEC-034) |
| H, 명령 패널 | Hold. 명령 패널에서 RTB, 편대(모양·간격, 첫 선택 기체가 리더) |
| Ctrl+숫자 또는 Alt+숫자 | 선택을 부대 그룹으로 지정(GroupAssignment). Chrome은 Ctrl+1~9를 탭 전환에 먼저 쓰므로 Alt+숫자를 쓴다 |
| 숫자 (두 번) | 그룹 호출(선택). 빨리 두 번 누르면 첫 기체로 이동 |

## 명령 전송 (REQ-UI-002~004, DEC-013, DEC-014)

- 시뮬레이션 통제: 도구 막대의 시작(LOADED일 때)·일시정지·재개·스텝(1 프레임)·리셋·배속 → `sim/ctrl/cmd`(`SimCommand`, issuer = UI ID).
- C2: `TaskCommand`(MoveTo·Hold·Racetrack·Strike·Track·SearchArea·Jam·Route·RTB, 작업별 `lost_link_policy`, 진행 중 작업 취소), `FormationCommand`, `GroupAssignment`를 `LinkEnvelope`(iface C2, dst = 대상 기체)로 싸서 `swarm/<gcs>/tx/c2/<msg>`로 보낸다. 데이터링크(WP4)가 기체의 `swarm/<id>/rx/c2/<msg>`로 전달한다.
- 응답: `swarm/<gcs>/rx/**`의 `TaskStatus`를 task_id로 명령에 붙여 기체별 상태·진행률을 명령 패널에 표시한다. 지도 전시는 `truth/state`를 쓴다.
- task_id는 `<UI ID>-t<n>`이라 여러 UI가 동시에 명령해도 겹치지 않는다 (DEC-020).
- 재생 중(`SimStatus.replay`)에는 도구 막대에 "재생"이 뜨고 시작·일시정지·스텝·배속 버튼이 꺼진다 (DEC-031).
- 목 소스에서 `kp_roll`에 10 초과를 적용하면 소유자가 거부하는 경우를 볼 수 있다(거부 표시 확인용).
- 목 소스는 TaskCommand에 `TaskStatus(ACCEPTED)`만 돌려주고 기동은 흉내 내지 않는다.
- 정찰·재밍 영역은 원 또는 다각형이다. 임무 창에서 영역 "다각형"을 고른 뒤 지도를 우클릭할 때마다 꼭짓점이 늘어난다(3~100점, 되돌리기).
- 승인: `swarm/<gcs>/rx/c2/ApprovalRequest`가 오면 승인 패널에 대기로 뜨고, 승인·거부는 `ApprovalResponse`(tx/c2)로 간다. Gateway(DEC-075)도 응답할 수 있어서 tx에서 처음 본 응답을 "처리(누가)"로, 뒤 응답을 "늦은 응답(무시)"로 표시한다(MA는 처음 응답만 처리).
- 교전 기준: `교전 기준 배포`가 `EngagementCriteria`를 `swarm/<gcs>/tx/mp/EngagementCriteria`(iface MP)로 보낸다. 기본 MA는 실행 중 받은 기준으로 바꿔 승인 필요 여부와 교전 판단에 쓴다.
- 시험 진행자 고장 주입: C2 패널과 분리된 `시험 진행자: 고장 주입` 메뉴가 `sim/ctrl/cmd`(`SimCommand.fault`)로 보낸다. 관찰자 모드(`?gcs=` 미지정, `role=observer`)·재생 중에는 비활성화된다.
- GCS 수신 정보(rx만, DEC-013): TrackShare 트랙은 지도에 "트랙 표적 ← 보낸 기체"로, `StoreLoadout` 잔량·`SystemStatus`(`health`·고장 하위시스템, DEC-073)·편대 리더(`LeaderUpdate`, 없으면 보낸 편대 명령의 지정 리더)는 선택 패널에 표시한다.
- 기준 UTC 시각(DEC-098): 적재된 시나리오에 `epoch_utc_us > 0`이 있으면 도구 막대의 모의 경과 시간 옆에 UTC 시각(`HH:MM:SSZ`)을 함께 표시한다.
- 목 소스는 위 흐름을 흉내 낸다. 교전 기준 require_approval이거나 MA 변수 `approval_tasks`에 든 작업이면 승인을 요청한다(목 기본 `approval_timeout_s` 60 s). 고장 주입(KILL·링크 단절)과 StoreLoadout·LeaderUpdate·TrackShare도 낸다.

## 카메라 시점 (REQ-UI-007)

- `model/camera.ts`의 `cameraPose(entity, mode)`가 엔티티 쿼터니언(NED → FRD)과 `SensorStore`(`live.sensors`)의 활성 센서 `boresightNed`로 Cesium 카메라 자세를 만든다.
- `free`, `chase`(진행 방향 뒤·위), `fpv`(기체 자세 그대로), `gimbal`(수평 안정화, `SensorActivity.boresight_ned` 연동 · 센서 데이터 없으면 `{pan: 0, tilt: -0.5}` 폴백). `fpv`와 `gimbal`에서는 자기 기체 아이콘을 숨긴다.
- 선택 패널에서 비행 중인 기체의 `추적`·`1인칭`·`짐벌` 시점을 고를 수 있다.

## 버스 연결 (DEC-027)

- 브라우저는 Zenoh에 직접 붙지 않고 `bridge/`(swarm-bridge)의 WebSocket 프로토콜 v1로만 붙는다(`docs/10_contracts.md` §3.5). 1차의 zenoh-ts 제안은 DEC-027로 대체되었다.
- `BridgeTransport`가 `BusTransport`를 구현한다. `?gcs=`가 있으면 `role=control`(및 `gcs`), 비어 있으면 `role=observer`(DEC-020)로 hello → welcome 뒤 구독을 보내고, 끊기면 2 s마다 다시 붙어 구독을 다시 보낸다.
- 구독: `truth/state`(max_hz 30), `sim/ctrl/status`, `swarm/<gcs>/rx/**`. 바이너리 프레임에는 구독 ID가 없으므로 받은 키를 키 표현식으로 맞춰 나눈다. 겹치는 구독을 열지 않는다.

```bash
uv run swarm-bridge --port 8765
```

```bash
npm run dev
```

- 브라우저: `http://localhost:5173/?source=bus&gcs=gcs-01`

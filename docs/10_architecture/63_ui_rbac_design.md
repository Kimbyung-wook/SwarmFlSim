# UI 역할 기반 권한(RBAC) 및 다중 운용자 통제 상세 설계서

- **적용 근거**: `DEC-020` (다중 UI 동시 접속·역할별 권한 P6 이후 확장), `DEC-027` (WebSocket 브리지 발행 통제), `DEC-109` (`sim/ctrl/scenario` 조회), `DEC-131` (RBAC UI 확장 시점 연동), `DEC-141` (계약 `0.28.0` Gateway RBAC + `sim/ctrl/agent_state` 조회)
- **관련 문서**: [02_registry.md](../00_core/02_registry.md) · [10_contracts.md](../00_core/10_contracts.md) · [64_gui_scenario_editor_design.md](64_gui_scenario_editor_design.md)
- **구현 대상 모듈**: `bridge/src/swarm_bridge/{server.py, cli.py}`, `ui/src/data/{bridgeFrame.ts, bridgeTransport.ts, busSource.ts, sourceConfig.ts}`, `ui/src/components/`

---

## 1. 설계 목표 및 역할 정의 (4종 + 하위 호환)

기존 브리지 프로토콜 v1(`bridge/src/swarm_bridge/server.py`)은 `control` / `observer` 2종 역할만 구분하고, `control`에 `sim/ctrl/cmd` 전체와 `swarm/<gcs>/tx/**` 전체 발행을 일괄 허용한다. 본 설계는 다중 운용자 동시 접속 환경에서 **브리지 서버 측 발행 강제(Server-side Enforcement)** 와 **UI 패널별 제어 게이트**를 4개 표준 역할로 세분화한다.

### 1.1 역할 정의 및 하위 호환 규칙

| 역할 (`role`) | 영문 별칭/하위 호환 | 의도 및 운용자 범위 |
|---|---|---|
| `admin` | `control` (자동 정규화 → `admin`) | 시뮬레이션 관리자. 시나리오 적재·리셋·고장 주입·파라미터·임무·편대·승인 전권 |
| `operator` | — | 임무 통제관(Mission Operator). 임무·편대·경로·런타임 파라미터·실행 제어(`Start`/`Pause`/`Resume`/`Step`/`SetRate`). 시나리오 적재·고장 주입 불가 |
| `approver` | — | 교전 승인관(Weapon Release Approver). `ApprovalResponse` 발행 전용 + 전 채널 관찰 |
| `observer` | `?gcs=` 미지정 시 기본값 | 관전자(Read-only). 모든 발행 차단, 구독·허용 키 `get` 조회만 허용 |

- **하위 호환 불변식**:
  1. 기존 클라이언트가 `hello`에 `role: "control"`을 보내면 브리지가 내부 유효 역할 `effective_role = "admin"`으로 정규화해 수락한다.
  2. URL 쿼리 `?gcs=`가 비어 있거나 유효 엔티티 ID가 아니면 요청 역할과 무관하게 `observer`로 강등한다(`DEC-020`).
  3. `?role=` 미지정 + 유효 `?gcs=gcs-01` 조합의 기본 역할은 하위 호환을 위해 `admin`(`control` 동등)으로 두되, 명시적 `?role=operator|approver|observer|admin`을 우선 적용한다.

---

## 2. 역할 × 발행 키·명령 권한 매트릭스

브리지는 `publish_allowed(key, role, gcs, payload)`에서 **키 화이트리스트**와 **`sim/ctrl/cmd` 내부 `SimCommand.cmd` oneof 판별**을 함께 강제한다.

| 발행 대상 (Zenoh 키 / 내부 메시지) | `admin` | `operator` | `approver` | `observer` | 비고 |
|---|:---:|:---:|:---:|:---:|---|
| `sim/ctrl/cmd` → `load` (`LoadScenario`) | **허용** | 거부 | 거부 | 거부 | 시나리오 교체·라이브 적용 |
| `sim/ctrl/cmd` → `fault` (`InjectFault`) | **허용** | 거부 | 거부 | 거부 | 고장 주입·해제 |
| `sim/ctrl/cmd` → `reset`, `shutdown` | **허용** | 거부 | 거부 | 거부 | 세션 초기화·종료 |
| `sim/ctrl/cmd` → `start`, `pause`, `resume`, `step`, `set_rate` | **허용** | **허용** | 거부 | 거부 | 모의 진행 제어 |
| `sim/ctrl/cmd` → `set_params` (`SetParams`) | **허용** | **허용** | 거부 | 거부 | 런타임 FA/MA/동역학 파라미터 |
| `swarm/<gcs>/tx/c2/ApprovalResponse` | **허용** | 거부 | **허용** | 거부 | 교전 승인 응답 전용 분리 |
| `swarm/<gcs>/tx/c2/{TaskCommand,FormationCommand,GroupAssignment}` | **허용** | **허용** | 거부 | 거부 | C2 임무·편대·팀 명령 |
| `swarm/<gcs>/tx/mp/{MissionPlan,RoutePlan,EngagementCriteria}` | **허용** | **허용** | 거부 | 거부 | MP 임무·경로·교전기준 |
| 그 외 키 (`truth/**`, `onboard/**`, `link/**`, 타 GCS 키, 와일드카드) | 거부 | 거부 | 거부 | 거부 | 전 역할 하드 차단 (`DEC-013`) |

> [!IMPORTANT]
> `sim/ctrl/cmd` 페이로드는 브리지가 `SimCommand.FromString(payload)`로 `WhichOneof("cmd")`만 경량 파싱해 `operator`의 `load`/`fault`/`reset`/`shutdown` 송출을 서버 경계에서 차단한다. 역직렬화 실패 시 `bad_request`로 거부한다.

---

## 3. WebSocket 브리지 인가 및 `get` 조회 프로토콜 (v1 확장)

기존 프로토콜 v1(`op` 필드 기반)과 100% 하위 호환을 유지하면서 RBAC 메타데이터와 `get` 조회 프록시를 추가한다.

### 3.1 접속 파라미터 및 `hello` / `welcome` 핸드셰이크

1. **WebSocket URL 쿼리 (선택 힌트)**: `ws://<host>:8765/bus?role=<role>&operator=<id>`
   - 쿼리 파라미터는 초기 힌트로 수용하되, 최종 확정은 첫 텍스트 프레임 `hello`의 `role`·`operator`·`gcs` 필드로 수행한다(`hello`에 생략된 경우 URL 쿼리 값을 폴백 적용).
2. **클라이언트 → 브리지 (`hello`)**:
   ```json
   {
     "op": "hello",
     "client": "ui-001",
     "role": "operator",
     "gcs": "gcs-01",
     "operator": "op-alpha"
   }
   ```
   - `operator`: 선택 문자열(최대 32자, `[a-zA-Z0-9_-]+`, 미지정 시 `client` 값 사용).
   - `role`: `"admin" | "operator" | "approver" | "observer" | "control"`. 허용 외 값은 `bad_request` 후 WebSocket `1008` 종료.
3. **브리지 → 클라이언트 (`welcome`)**:
   ```json
   {
     "op": "welcome",
     "protocol": 1,
     "contract": "0.28.0",
     "role": "operator",
     "operator": "op-alpha",
     "gcs": "gcs-01",
     "permissions": ["sim_run", "set_params", "c2_task", "mp_plan", "bus_get"]
   }
   ```
   - 권한 토큰 집합(`permissions`):
     - `admin`: `["sim_load", "sim_fault", "sim_run", "set_params", "c2_task", "c2_approval", "mp_plan", "bus_get"]`
     - `operator`: `["sim_run", "set_params", "c2_task", "mp_plan", "bus_get"]`
     - `approver`: `["c2_approval", "bus_get"]`
     - `observer`: `["bus_get"]`
4. **상태 조회(`status`)**: 클라이언트가 `{"op":"status"}`를 보내면 브리지가 현재 유효 역할·권한·운용자 ID·발행/거부 카운터를 반환한다.

### 3.2 발행 거부 오류 JSON 규격

역할 정책 위반 발행 시 브리지는 버스에 싣지 않고 연결을 유지한 채 아래 구조화 오류 JSON을 반환한다(기존 `op: "error"` 소비자와 신규 `type: "error"` 소비자 모두 호환):

```json
{
  "op": "error",
  "type": "error",
  "code": "forbidden",
  "role": "observer",
  "key": "swarm/gcs-01/tx/c2/TaskCommand",
  "msg": "publish not allowed for role observer: swarm/gcs-01/tx/c2/TaskCommand"
}
```

### 3.3 브리지 `get` 조회 프록시 (`DEC-109`, `DEC-141`)

브라우저가 실행 중 합류하거나 편집기에서 현재 적재 시나리오/기체 상태를 역불러오기할 수 있도록 `Bus.get(keyexpr, timeout_s)`를 WebSocket 텍스트 프레임으로 중계한다.

- **허용 키 화이트리스트 (`GET_ALLOWED_KEYS`)**:
  - `sim/ctrl/scenario` (`Scenario`, `DEC-109`)
  - `sim/ctrl/agent_state` (`AgentStateSnapshot`, `DEC-141` / `O-54`)
  - `truth/**`, `onboard/**`, `link/**`, 와일드카드(`*`, `**`) 조회는 무조건 `code: "forbidden"`으로 거부한다.
- **요청 (클라이언트 → 브리지)** (`op` 또는 `type` 모두 `"get"` 수용):
  ```json
  {
    "op": "get",
    "type": "get",
    "id": "req-001",
    "key": "sim/ctrl/scenario",
    "timeout_ms": 2000
  }
  ```
  - `timeout_ms`: `100`~`10000` 범위 클램프(기본 `2000`), 브리지는 이벤트 루프를 막지 않도록 `asyncio.to_thread(self.server.bus.get, key, timeout_s)`로 실행한다.
- **응답 (브리지 → 클라이언트)**:
  ```json
  {
    "op": "get_reply",
    "type": "get_reply",
    "id": "req-001",
    "key": "sim/ctrl/scenario",
    "samples": [
      {
        "key": "sim/ctrl/scenario",
        "encoding": "application/protobuf;swarm.v1.Scenario",
        "payload_b64": "<base64>"
      }
    ]
  }
  ```
  - 응답자가 없으면 `samples: []`로 정상 응답한다.

---

## 4. 접속·인가·거부·`get` 조회 시퀀스

```mermaid
sequenceDiagram
    participant UI as 브라우저 UI (role=operator)
    participant BR as WebSocket 브리지 (swarm-bridge)
    participant BUS as Zenoh / InMemory 버스
    participant CORE as Sim Core / Agent

    UI->>BR: WS Connect /bus?role=operator&operator=op-1
    UI->>BR: {"op":"hello","client":"ui-1","role":"operator","gcs":"gcs-01","operator":"op-1"}
    BR-->>UI: {"op":"welcome","role":"operator","permissions":["sim_run","set_params","c2_task","mp_plan","bus_get"],...}

    Note over UI,CORE: 허용된 C2 임무 발행
    UI->>BR: [Binary] swarm/gcs-01/tx/c2/TaskCommand
    BR->>BR: publish_allowed(key, "operator", "gcs-01") == True
    BR->>BUS: put(swarm/gcs-01/tx/c2/TaskCommand)

    Note over UI,BR: 권한 밖 고장 주입 거부
    UI->>BR: [Binary] sim/ctrl/cmd (SimCommand.fault)
    BR->>BR: publish_allowed(key, "operator", payload) == False
    BR-->>UI: {"op":"error","type":"error","code":"forbidden","role":"operator","key":"sim/ctrl/cmd",...}

    Note over UI,CORE: 허용 키 get 조회 프록시 (DEC-109, DEC-141)
    UI->>BR: {"op":"get","type":"get","id":"r1","key":"sim/ctrl/scenario","timeout_ms":2000}
    BR->>BUS: get("sim/ctrl/scenario", 2.0)
    CORE-->>BUS: Scenario protobuf
    BUS-->>BR: [Sample]
    BR-->>UI: {"op":"get_reply","type":"get_reply","id":"r1","samples":[...]}
```

---

## 5. Gateway RBAC (`MA_OperatorRole`/`MA_Authorization`) ↔ Bridge/UI 연계 경계

- **현행 Gateway RBAC (`gateway/src/swarm_gateway/rbac.py`, `IMP-GW-055`, `DEC-141`)**:
  - 외부 C2(LA-CAL/STOMP)에서 수신한 `MA_OperatorRole`·`MA_Authorization`을 XSD 검증 후 `RbacPolicy`에 캐싱하고, `Precedence` 순으로 `PackageAuthorization`/`ByRequirementExecution`/`ByPlanActivation`/`ByOperatorRequest`/`AuthorizedTime`을 평가한다.
- **Bridge/UI와의 책임 분리 및 향후 동기화 경계**:
  1. **1단계 (본 설계, Wave 2 구현)**: Bridge는 자체 역할 화이트리스트(`admin`/`operator`/`approver`/`observer`)를 강제하고, `operator` 식별자를 `SimCommand.issuer` 및 `LinkEnvelope.publisher` 추적 메타로 기록한다. Gateway RBAC와 독립적으로 동작하며, 외부 LA-CAL 서버 없이도 UI 단독 다중 운용자 통제가 완결된다.
  2. **2단계 (향후 외부 C2 연동 확장)**: Gateway가 `MA_OperatorRole`/`MA_Authorization` 변경 시 브리지 관리 API 또는 별도 `sim/ctrl/` 설정 스냅샷으로 역할 매핑(`operator` ↔ `OperatorRoleID`)을 동기화할 수 있도록, Bridge 역할 이름을 `MA_OperatorRole.Role.Key`와 1:1 대응 가능한 4종(`admin`, `operator`, `approver`, `observer`)으로 고정한다.
  3. **A-GRA 경계 준수(`DEC-013`)**: MA 플러그인과 Agent 런타임은 UI 역할이나 `MA_OperatorRole`에 의존하지 않으며, 권한 검사는 오직 외부 경계(Gateway)와 UI 경계(Bridge)에서만 수행한다.

---

## 6. UI 패널별 활성/비활성 게이트 규칙

UI는 `welcome.role` 및 `welcome.permissions`를 단일 권한 진실 원천으로 삼아 상단 배지에 `[역할: <role> | <operator>]`를 표시하고, 권한 없는 컨트롤을 **비활성화(`disabled`) + 툴팁 사유 표시**한다.

| UI 컴포넌트 | `admin` | `operator` | `approver` | `observer` | 비활성화 시 UX |
|---|---|---|---|---|---|
| **Toolbar (실행 제어: Start/Pause/Resume/Step/Rate)** | 활성 | 활성 | 비활성 | 비활성 | `"권한 필요: operator 이상"` |
| **Toolbar (Reset / 시나리오 적재 트리거)** | 활성 | 비활성 | 비활성 | 비활성 | `"권한 필요: admin"` |
| **CommandPanel (지도 임무·편대·경로·교전기준)** | 활성 | 활성 | 비활성 | 비활성 | 우클릭 메뉴·전송 버튼 비활성 |
| **ApprovalPanel (타격 승인/거부 `ApprovalResponse`)** | 활성 | 비활성 | **활성** | 비활성 | `"권한 필요: approver 또는 admin"` |
| **ParamPanel (`SetParams` 적용/복원)** | 활성 | 활성 | 비활성 | 비활성 | 입력 읽기 전용, 적용 버튼 비활성 |
| **FaultPanel (`InjectFault` 주입/해제)** | **활성** | 비활성 | 비활성 | 비활성 | `"권한 필요: admin"` |
| **ScenarioEditorPanel (편집·JSON 입출력·`get` 역불러오기)** | 활성 | 활성(로컬 편집) | 활성(로컬 편집) | 활성(로컬 편집) | 로컬 JSON 편집·내보내기는 전 역할 허용 |
| **ScenarioEditorPanel ("라이브 적용 `LoadScenario`")** | **활성** | 비활성 | 비활성 | 비활성 | `"라이브 적용은 admin 역할만 가능"` |

- **오류 피드백**: 브리지로부터 `code: "forbidden"` 오류 수신 시 UI 알림 토스트에 거부된 키·역할을 표시하고 로컬 상태가 오염되지 않도록 롤백한다.

---

## 7. 시험 계획 (`TC-BRG-*`, `TC-UI-*`)

| TC ID | 대상 | 검증 항목 |
|---|---|---|
| `TC-BRG-010` | `bridge/` | 4종 역할(`admin`/`operator`/`approver`/`observer`) + `control`→`admin` 별칭 핸드셰이크 및 `welcome.permissions` 반환 |
| `TC-BRG-011` | `bridge/` | 역할별 발행 화이트리스트 강제: `operator`의 `LoadScenario`/`InjectFault`/`ApprovalResponse` 거부, `approver`의 `ApprovalResponse`만 허용 및 `TaskCommand` 거부, `observer` 전량 거부, 거부 시 `{"type":"error","code":"forbidden","role":...,"key":...}` 반환 |
| `TC-BRG-012` | `bridge/` | 브리지 `get` 프록시: `sim/ctrl/scenario`·`sim/ctrl/agent_state` 정상 `get_reply` 반환, `truth/state`·와일드카드 조회 `forbidden` 거부, 응답자 없음 시 빈 `samples: []` |
| `TC-UI-095` | `ui/` | `parseSourceConfig`의 `?role=`·`?operator=` 파싱, `?gcs=` 공백 시 `observer` 강등, `BridgeTransport` `welcome`/`get`/`get_reply` 왕복 단위 시험 |
| `TC-UI-096` | `ui/` | 역할별 UI 패널 게이트(`Toolbar`, `CommandPanel`, `ApprovalPanel`, `ParamPanel`, `FaultPanel`, `ScenarioEditorPanel` 라이브 적용) 활성/비활성 검증 |

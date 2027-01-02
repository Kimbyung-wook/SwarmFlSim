# 관점별 아키텍처 그림

- 목적: 아키텍처를 여러 관점의 그림으로 보여 주고 설계 피드백을 받는다. 피드백 질문은 [§11](#11-사용자-피드백-질문)에 있다.
- 기준: `wp0-contracts` 현행(계약 `0.31.0`, `2026-12-31`), 로드맵 P1·P2·P4(단일/Docker 4컨테이너 300기)·P5·P6·P8(PX4 SITL `ExternalState`/MAVLink v2) 반영. 계획(제안서)과 구현이 다르면 구현을 그리고 차이를 "계획 대비"로 적는다.
- 표지: **[추정]**은 코드나 기록으로 확인하지 않은 해석이다. **[미구현]**은 계획에만 있는 것이다.
- 그림마다 "보여 주는 것 / 근거 / 판단할 지점"을 붙였다. 판단할 지점은 §11 질문 번호(Q)와 이어진다.
- 매뉴얼과 달리 이 문서는 설계 검토용이다. 사용법은 [개괄](40_overview.md), [개발자 매뉴얼](../20_manuals/41_dev/README.md), [사용자 매뉴얼](../20_manuals/42_user/README.md)에 있다.

## 1. 시스템 맥락

```mermaid
flowchart LR
    U(["사용자<br/>(운용자·연구자)"])
    subgraph SIM["군집 시뮬레이터"]
        direction TB
        UI["GCS/UI<br/>지도·명령"]
        MON["Traffic Monitor<br/>링크 분석"]
        CORE_SYS["시뮬레이션 프로세스들<br/>Core · Datalink · Agent · Logger"]
        GW["A-GRA Gateway<br/>GCS 쪽 지상 참여자"]
    end
    CAL["CAL Server<br/>(agra_lacal, 외부)"]
    EXT["외부 임무 시스템<br/>(UCI 메시지 송수신)"]
    HARN["A-GRA 5.0a 시험 하네스<br/>(로컬 ActiveMQ STOMP, 선택)"]
    SC[("시나리오 JSON")]
    MC[("MCAP 기록")]
    U --> UI
    U --> MON
    U --> SC
    SC --> CORE_SYS
    UI <--> CORE_SYS
    MON <--> CORE_SYS
    CORE_SYS <--> GW
    GW <-->|"UCI OMS JSON<br/>(XSD 검증 · 봉투)"| CAL
    CAL <--> EXT
    GW <-.->|"--transport stomp<br/>(MA-C2, DEC-110)"| HARN
    CORE_SYS <-.->|"Agent --harness-stomp<br/>(MA-VI·MA-MS, DEC-113)"| HARN
    CORE_SYS --> MC
```

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | 시뮬레이터 밖에 있는 것: 사용자, 시나리오 파일, 기록 파일, CAL Server와 그 너머의 외부 시스템, 로컬 설치 시 선택 연결하는 A-GRA 5.0a 시험 하네스 |
| 근거 | 제안서 §3.1, DEC-068·069(Gateway), DEC-076(임무 계획 수신), DEC-110(Gateway STOMP 경로), DEC-113(Agent 하네스 시험 어댑터), DEC-114(하네스 사용 기준), [gateway/README.md](../../gateway/README.md), [48_agra_test_harness.md](48_agra_test_harness.md) |
| 계획 대비 | P8 PX4/ArduPilot SITL 연동은 계약 `0.31.0`(`DEC-145`, `DYNAMICS_KIND_EXTERNAL`, `ExternalState`, `px4_sitl`/`ardupilot_sitl` MAVLink v2 UDP, `--profile sitl`)으로 구현·검증했다. 공식 A-GRA v6.0 L1 컴플라이언스 하네스 통과(P7)는 공개 `.tar` 이미지 미배포로 대기 중이다. 로컬 A-GRA 5.0a 시험 하네스 보조 경로(Gateway `--transport stomp`, Agent `--harness-stomp`, 기본 꺼짐)는 DEC-110·113·114로 구현했다 |
| 판단할 지점 | Gateway는 GCS 하나로 행동한다. 외부 시스템이 여러 GCS를 대표하거나 기체를 직접 지휘하는 구성이 필요한가(Q1) |

## 2. 프로세스와 배치

```mermaid
flowchart TB
    subgraph BROWSER["브라우저 (TypeScript)"]
        UI["GCS/UI :5173<br/>React + CesiumJS"]
        MON["Monitor :5174"]
    end
    BR["swarm-bridge (Python)<br/>WebSocket :8765"]
    BUS(("Zenoh 버스<br/>Protobuf"))
    subgraph CPP["C++20 프로세스"]
        CORE["swarm_core<br/>+ dynamics (라이브러리)<br/>+ payload (라이브러리)"]
        DL["swarm_datalink"]
        LG["swarm_logger"]
    end
    subgraph PY["Python 3.12 프로세스"]
        AG1["swarm-agent #1<br/>기체 여러 대"]
        AGN["swarm-agent #N"]
        GW["swarm_gateway<br/>(루트 uv workspace 멤버, DEC-125)"]
    end
    UI <--> BR
    MON <--> BR
    BR <--> BUS
    CORE <--> BUS
    DL <--> BUS
    LG <--> BUS
    AG1 <--> BUS
    AGN <--> BUS
    GW <--> BUS
```

| 프로세스 | 언어 | 하는 일 | 개수 |
|---|---|---|---|
| `swarm_core` | C++20 | 프레임 진행, 2/3/5(다기종 Wind-Quaternion)/6-DoF 동역학 적분 또는 `EXTERNAL`(`ExternalState`) 외부 물리 수용, 센서·재머·무장(`aam_short`·`aam_bvr`·`agm_short`·`fpv`·`gun_20mm`)·동적 WEZ(`MA_WEZ`), 고장 주입, truth 발행 | 1 |
| `swarm_datalink` | C++20 | `tx` → 링크 모델(선택 멀티홉 P2P `--multihop-max-hops`) → `rx`, 링크 결과·1 Hz 집계(`--outcome-mode auto`, `LinkStatsAggregate`)·상태 발행, GCS Heartbeat 발생 | 1 |
| `swarm-agent` | Python | 기체마다 MA·FA(`dof5_f16`·`dof6_*`·`px4_sitl`/`ardupilot_sitl`) 실행, L1 포트 제공(선택 `--l1-bus dds` Cyclone DDS). 한 프로세스가 여러 기체를 맡는다 | 1개 이상 |
| `swarm_logger` | C++20 | 모든 키를 MCAP(선택 `--compression lz4\|zstd`)으로 기록, 시간축 Seek(`--start-s`/`--end-s`) 재생 | 0~1 |
| `swarm-bridge` | Python | 브라우저(`ui/shared` `@swarm/shared` 공통 클라이언트) ⇄ 버스. v2 프레이밍(4B 헤더·v1 폴백)·4단계 RBAC·`get` 프록시·구독 다운샘플·발행 키 허용 검사 | 0~1 |
| `swarm_gateway` | Python | 내부 메시지 ⇄ UCI 변환 | 0~1 |

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | 실행 단위와 언어. 모든 프로세스는 Zenoh 버스 하나로만 연결된다. 브라우저는 브리지를 거친다 |
| 근거 | DEC-001(언어), DEC-002(버스), DEC-022(빌드), [개괄 §3](40_overview.md#3-구성-요소), 각 `CMakeLists.txt` |
| 계획 대비 | Payload는 별도 프로세스가 아니라 Core에 링크되는 정적 라이브러리다. P4 300기 분산은 단일 호스트 Release(`1.74×RT`) 및 Docker 4컨테이너(`--profile distributed-4node`, `1.71×RT`)에서 실증했으며, 실물 4대 PC 멀티호스트 측정은 미수행이다. L1 경로는 기본 Zenoh 외에 선택적 Eclipse Cyclone DDS `0.10.5` 백엔드(`--l1-bus dds`, `DEC-142`, DDS-Ready)를 지원한다 |
| 판단할 지점 | Agent 분할 단위(기체 수, 그룹, PC)를 사용자가 정하는 지금 방식이 맞는가(Q2) |

## 3. 데이터 흐름과 키

### 3.1 키 영역과 흐름

```mermaid
flowchart LR
    subgraph AG["Agent (기체 런타임)"]
        MA["MA"]
        FA["FA"]
    end
    CORE["Core"]
    DL["Datalink"]
    OBS["UI · Monitor · Logger"]
    GCS["UI(GCS) · Gateway"]

    CORE -- "onboard_batch/NavigationBatch<br/>(프레임당 1건)" --> AG
    AG -- "onboard_batch/ControlBatch/&lt;participant&gt;" --> CORE
    CORE -- "onboard/&lt;id&gt;/SystemStatus·Detection·*Activity" --> AG
    AG -- "onboard/&lt;id&gt;/Sensor·Jammer·StrikeCommand" --> CORE
    AG -- "swarm/&lt;id&gt;/tx/&lt;iface&gt;/&lt;msg&gt;" --> DL
    GCS -- "swarm/&lt;gcs&gt;/tx/c2·mp/…" --> DL
    DL -- "swarm/&lt;dst&gt;/rx/…" --> AG
    DL -- "swarm/&lt;gcs&gt;/rx/…" --> GCS
    CORE -- "truth/state, truth/event/*" --> OBS
    CORE -- "truth/** (위치·생존·재밍 영역)" --> DL
    DL -- "link/outcome, link/state" --> OBS
    CORE -- "sim/clock/tick" --> AG
    CORE -- "sim/clock/tick" --> DL
    AG -- "sim/clock/done/&lt;p&gt;" --> CORE
    DL -- "sim/clock/done/&lt;p&gt;" --> CORE
```

| 키 | 발행 | 구독 | 비고 |
|---|---|---|---|
| `sim/clock/tick`, `sim/clock/done/<p>` | Core / 참여자 | 참여자 / Core·Datalink | lockstep 장벽 |
| `sim/ctrl/cmd·status·scenario`, `sim/param/<entity>/<owner>` | UI·Core·런타임 | 모두 | 통제·배포·매개변수 |
| `onboard_batch/NavigationBatch` | Core | Agent 런타임 | 전 기체 항법. MA 금지(DEC-081) |
| `onboard_batch/ControlBatch/<participant>` | Agent 런타임 | Core | 참여자당 프레임당 1건 |
| `onboard/<id>/<msg>` | Core ⇄ 그 기체 런타임 | 그 기체 | 같은 기체 안 신호(`ExternalState` 외부 물리 보고 포함, `DEC-145`) |
| `swarm/<src>/tx/<iface>/<msg>` | 기체 런타임, UI, Gateway(c2·mp) | Datalink만 | 기체 간·지상-기체 간 |
| `swarm/<dst>/rx/...` | Datalink만 | 수신 기체·GCS | Agent 런타임은 맡은 기체마다 따로 구독, 엔티티 자리 와일드카드 금지(DEC-100) |
| `link/outcome/<src>/<dst>`, `link/stats/aggregate`, `link/state/<a>/<b>` | Datalink | UI·Monitor·Logger | 기체는 구독하지 않음 (`--outcome-mode auto`에서 1 Hz 집계 전환) |
| `truth/state`, `truth/event/<kind>` | Core | UI·Monitor·Logger·Datalink | 기체는 구독하지 않음 |

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | 키 영역별 생산자와 소비자. 기체 간 메시지는 반드시 `tx` → Datalink → `rx`를 거친다 |
| 근거 | [계약 §3.1~3.2](../00_core/10_contracts.md#31-메시지-흐름), DEC-013, DEC-077(publisher), DEC-081 |
| 판단할 지점 | `onboard_batch`는 성능 때문에 "한 기체 = 한 키" 원칙을 깼다. 분산 배치(P4)에서 Agent마다 자기 기체만 받는 배치로 나눌 필요가 있는가(Q3) |

### 3.2 가시성 경계 (DEC-013)

```mermaid
flowchart TB
    subgraph TRUTH["실제 세계 (Core만 안다)"]
        T["truth/state<br/>전 기체 실제 위치·속도"]
    end
    subgraph RT["Agent 런타임 (프로세스)"]
        NB["NavigationBatch<br/>(전 기체 행)"]
        subgraph V["기체 하나의 ctx"]
            P["ctx.ports<br/>C2 · VI · MS · MP · MD · P2P"]
            MA2["MA 플러그인"]
        end
    end
    T -. "MA는 볼 수 없음" .-x MA2
    NB -- "자기 행만" --> P
    P --> MA2
    DLX["Datalink 경유 rx"] --> P
```

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | MA가 볼 수 있는 것은 자기 포트뿐이다. 다른 기체 정보는 P2P로 받은 메시지로만 안다. 런타임은 전 기체 항법을 받지만 MA에는 자기 행만 준다 |
| 근거 | DEC-013, PRP-SIM-003, [runtime.py](../../agent/src/swarm_agent/runtime.py) 머리 주석 |
| 지키는 방법 | MA에는 버스를 주지 않고 포트만 준다. 런타임이 MA 금지 접두사(`sim/ctrl/`, `truth/`, `link/`, `onboard_batch/`, `keys.MA_FORBIDDEN_PREFIXES`)를 구독하지 않는 것은 시험으로 확인한다. 같은 프로세스 안이라 MA 코드가 런타임 객체를 직접 뒤지는 것까지 막지는 않는다 **[추정: 그런 장치를 찾지 못함]** |
| 판단할 지점 | 일괄 MA(`on_step_batch`, flocking)는 NumPy 배열로 여러 기체를 한 번에 계산한다. 이 경우도 기체별 입력만 쓰도록 하는 지금 규약이면 충분한가(Q4) |

## 4. 시간과 동기: lockstep 한 프레임

```mermaid
sequenceDiagram
    autonumber
    participant CO as Core
    participant AG as Agent 런타임
    participant DL as Datalink
    Note over CO: 프레임 N 상태 확정
    CO->>AG: truth/state(N) (관측자용, Agent는 구독 안 함)
    CO->>AG: onboard_batch/NavigationBatch(N)
    CO->>AG: onboard/<id>/SystemStatus
    CO->>AG: sim/clock/tick(N)
    CO->>DL: sim/clock/tick(N)
    Note over AG: rx 소비: Datalink FrameDone(N-1)을 받은 뒤<br/>rx_time ≤ T(N-1)인 것만 (DEC-040/045/054)
    Note over AG: onboard 입력: SystemStatus는 frame+1,<br/>Detection·*Activity는 frame+2 틱에 처리 (IMP-AGT-036)
    AG->>AG: MA on_step (ID 순) → on_step_batch (이름 순)
    AG->>AG: FA step (이번 배치에 있는 기체만)
    AG->>DL: swarm/<id>/tx/** (보고·P2P)
    AG->>CO: onboard/<id>/*Command
    AG->>CO: onboard_batch/ControlBatch/<p>(N)
    AG->>CO: sim/clock/done(N, sent_count)
    Note over DL: Agent FrameDone(N)과 sent_count만큼의 tx 수신을 기다림 (DEC-044)
    DL->>DL: tx_time < T(N)인 tx 판정 → Heartbeat → 전달 → link/state(분산)
    DL->>AG: swarm/<dst>/rx/** (다음 틱에 소비)
    DL->>CO: sim/clock/done(N, sent_count)
    Note over CO: 모든 FrameDone(N) 수신
    CO->>CO: ControlBatch 기체별 최신값 → 임무장비 판정 → [T_N, T_N+dt] 적분
    Note over CO: 프레임 N+1
```

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | 한 프레임 안의 순서와 장벽 세 개: Agent의 rx 소비 장벽(Datalink FrameDone N-1), Datalink의 송신 개수 장벽(DEC-044), Core의 FrameDone 장벽 |
| 근거 | [계약 §3.3](../00_core/10_contracts.md#33-규칙) DEC-037·040·044·045·054, [sim_core.cpp](../../core/src/sim_core.cpp) `publish_frame`·`integrate_frame`, [emulator.cpp](../../datalink/src/emulator.cpp) `run_tick`, DEC-083 |
| 결과 | 기체 간 메시지는 링크 지연에 더해 최소 1틱 늦게 소비된다. 같은 시드면 truth, `LinkOutcome`, GCS 수신이 실행마다 같다(외부 입력이 있는 Gateway 구성 제외) |
| D-33 / DEC-083 | 일괄화 뒤 Python 구독이 스레드마다 따로 콜백을 불러 NavigationBatch와 tick의 큐 순서가 바뀌는 일이 생겼다(입력 지연 경고). Agent 런타임만 `subscribe(ordered=True)`로 수신 스레드에서 직접 콜백해 Core 발행 순서를 지킨다 |
| 판단할 지점 | 제어 입력은 프레임 N 항법으로 계산해 [T_N, T_N+dt] 적분에 쓰인다(지연 0프레임). 반면 P2P는 최소 1틱, 임무장비 결과는 2틱 늦다. 이 지연 구조가 비행제어·군집 연구 목적에 맞는가(Q5) |

## 5. 기체 내부 계층

```mermaid
flowchart TB
    subgraph EXT2["기체 밖"]
        GCSX["GCS (UI·Gateway)"]
        PEER["다른 기체"]
        COREX["Core: 동역학·임무장비"]
    end
    subgraph VEH["기체 하나 (Agent 런타임 안)"]
        MA["MA (Mission Autonomy)<br/>행동 결정·작업 수행·군집"]
        subgraph L1["L1 포트 (ctx.ports)"]
            C2["C2<br/>TaskCommand · Heartbeat ·<br/>상태 보고"]
            MP["MP<br/>MissionPlan · RoutePlan"]
            P2P["P2P<br/>PeerStatus 등"]
            VI["VI<br/>FlightCommand ·<br/>NavigationReport"]
            MS["MS<br/>센서·재머·타격 명령<br/>Detection · Activity"]
            MD["MD<br/>진단 기록"]
        end
        FA["FA (Flight Autonomy)<br/>유도 + 제어"]
    end
    GCSX <-->|"Datalink"| C2
    GCSX -->|"Datalink"| MP
    PEER <-->|"Datalink"| P2P
    MA --- C2 & MP & P2P & VI & MS & MD
    VI -->|"on_command"| FA
    FA -->|"ControlOutput<br/>(ControlBatch)"| COREX
    COREX -->|"NavigationReport<br/>(NavigationBatch)"| VI
    MS <-->|"onboard/&lt;id&gt;/…"| COREX
```

| 포트 | 방향 | 주 메시지 | 경로 |
|---|---|---|---|
| C2 | 양방향 | `TaskCommand`, `FormationCommand`, `GcsHeartbeat` / `TaskStatus`, 상태 보고 | Datalink |
| MP | 수신 | `MissionPlan`, `RoutePlan`, `EngagementCriteria` | Datalink, 시작 시 시나리오 |
| P2P | 양방향 | `PeerStatus` 등 | Datalink |
| VI | MA → FA, Core → MA | `FlightCommand`(HSA, Waypoint, Curve) / `NavigationReport`, `FlightCommandStatus`, `SystemStatus` | 같은 프로세스, Core |
| MS | 양방향 | `SensorCommand`, `JammerCommand`, `StrikeCommand` / `Detection`, `*Activity` | Core(onboard) |
| MD | 기록 | 이름·값 진단 | 런타임 내부 |

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | MA와 FA 사이의 계약은 VI `FlightCommand` 하나다. FA는 MA를 모르고, MA는 제어 출력을 모른다 |
| 근거 | 제안서 §3.3, PRP-BHV-002, DEC-013, [ports.py](../../agent/src/swarm_agent/ports.py), [플러그인 API](../20_manuals/41_dev/04_ma_plugin.md) |
| 계획 대비 | VI 상태 보고(NavigationReport 1 Hz, 명령 상태)는 MA가 아니라 런타임이 GCS로 자동 보고한다(DEC-071) |
| 판단할 지점 | VI 명령 종류가 HSA·Waypoint·Curve(Orbit·Racetrack) 셋뿐이다. 편대 추종은 HSA를 매 프레임 갱신해 흉내 낸다. 속도 벡터나 가속도 명령 같은 저수준 모드가 필요한가(Q6) |

## 6. 유도·항법·제어 체인과 상위 행동

### 6.1 체인

```mermaid
flowchart LR
    subgraph C2L["명령 (C2·MP)"]
        TC["TaskCommand<br/>move_to · hold · rtb ·<br/>search_area · route ·<br/>track · strike · jam"]
        FC2["FormationCommand"]
        MPL["MissionPlan · RoutePlan"]
    end
    subgraph MAL["MA (Python 플러그인)"]
        TT["TaskTracker<br/>작업 수락·상태"]
        TP["TaskPilot · PayloadTasker<br/>비행 구간(Leg) · 장비 작업"]
        LLG["LostLinkGuard<br/>링크 상실 정책"]
        FORM["formation: 슬롯 추종"]
        FLK["flocking: Reynolds"]
    end
    subgraph FAL["FA (기본 default)"]
        GUID["유도<br/>직행 · Orbit 벡터장 ·<br/>Racetrack(dubins | vector_field)"]
        CTRL["제어<br/>침로 오차 P → 선회율<br/>고도 오차 P → 상승률"]
    end
    subgraph CORE2["Core (C++)"]
        DYN["동역학 dof2 · dof3<br/>RK4 · RK45"]
        NAV["항법 보고 생성<br/>(잡음 훅 · NAV 고장)"]
    end
    TC & MPL --> TT --> TP
    FC2 --> FORM
    TP -->|"Waypoint · Curve"| GUID
    LLG -->|"Orbit(제자리)"| GUID
    FORM -->|"HSA 매 프레임"| GUID
    FLK -->|"HSA 매 프레임"| GUID
    GUID --> CTRL
    CTRL -->|"KinematicCmd<br/>speed · heading_rate · bank · climb"| DYN
    DYN --> NAV
    NAV -->|"NavigationReport"| MAL
    NAV -->|"NavigationReport"| FAL
```

| 계층 | 구현 | 계획(제안서 §3.3) | 차이 |
|---|---|---|---|
| MA 행동 결정 | 플러그인별 Python 코드. 공용 부품 `TaskTracker`, `TaskPilot`, `LostLinkGuard` | BT/FSM | BT/FSM 프레임워크는 **[미구현]**. 상태 기계는 각 플러그인 안에 손으로 짰다 |
| MA 경로 계획 | 경유점 직행, 원 선회, 레이스트랙. 장애물·지형 회피 없음 | 경로 계획 | 경로 계획기 **[미구현]** |
| FA 유도 | 직행(경유점 방위), Orbit 벡터장(Beard & McLain), Racetrack dubins·vector_field(DEC-034) | L1, vector field, PN | L1 **[미구현]**. PN은 FA가 아니라 Core의 유도 객체 모델에 있다 |
| FA 제어 | 침로·고도 비례 제어, 최대 뱅크·상승률 제한, 협조선회 `bank = atan(V·ψ̇/g)` | PID, LQR | 적분·미분 항 없음, LQR **[미구현]** |
| 동역학 | `dof2`, `dof3`(운동학 명령 입력), 적분기 RK4·RK45 | 2·3·5·6-DoF | `dof5`·`dof6` 이름만 예약, **[미구현]**(P3) |
| 항법 | Core가 truth 위치·속도를 그대로 `NavigationReport`로 낸다. NAV 고장이면 그 기체 보고를 빼고, `SystemStatus`에 반영한다 | 센서 모델(GNSS·IMU 잡음) | 잡음 함수 자리(`nav_noise`)만 있고 실행 파일에서 연결하지 않는다. 시험에서만 쓴다. 항법 잡음 **[미구현]** |

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | 명령이 MA → VI → FA → 동역학으로 내려가고 항법이 다시 올라오는 고리. 유도와 제어는 모두 FA 안에 있다 |
| 근거 | [fa.py](../../agent/src/swarm_agent/fa.py), [common.py](../../algorithms/src/swarm_algorithms/common.py), [factory.cpp](../../dynamics/src/factory.cpp), [sim_core.cpp](../../core/src/sim_core.cpp) `publish_frame`, PRP-GNC-001, DEC-033·034 |
| 판단할 지점 | FA 출력이 운동학 명령(속도·선회율·뱅크·상승률)이라 5·6-DoF가 들어오면 FA 출력(자세·추력·조종면)과 제어기 위치를 다시 정해야 한다(Q7). 항법 잡음을 어느 계층에 둘지(Core 훅 / FA 앞 필터 / 별도 항법 모델)(Q8) |

### 6.2 상위 행동 목록

| 행동 | 입력 | 지원하는 내장 MA | MA가 내리는 VI 명령 | FA 유도 |
|---|---|---|---|---|
| 이동 (`move_to`) | C2 `TaskCommand`, MP 작업 | waypoint, formation(리더), flocking | Waypoint 1점 | 직행, 도달 후 선회 |
| 대기 선회 (`hold`) | 같음 | waypoint, formation(리더), flocking | Curve Orbit 또는 Racetrack | Orbit 벡터장 / Racetrack |
| 기지 귀환 (`return_to_base`) | 같음 | waypoint, formation(리더), flocking | Waypoint(첫 항법 위치) | 직행 |
| 영역 탐색 (`search_area`) | 같음 | waypoint, formation(리더), flocking | Curve Orbit (영역 원 1바퀴, `area_circle`) | Orbit |
| 항로 (`route`) | C2 `TaskCommand`, `RoutePlan`(Gateway) | waypoint, formation(리더) | 구간마다 Waypoint, 항로점 동작은 Orbit·Racetrack | 직행, Orbit, Racetrack |
| 항로점 선회 (`LoiterAction`) | `route` 안 | 위와 같음 | Orbit 또는 Racetrack, 시간 | 같음 |
| 항로점 정찰 (`ReconAction`) | `route` 안 | 위와 같음 | Orbit 1바퀴 | Orbit |
| 편대 (leader-follower) | C2 `FormationCommand`, `MissionPlan.formations` | formation | 리더: 작업대로. 추종기: HSA 매 프레임 | HSA |
| 군집 (Reynolds flocking) | 이웃 `PeerStatus`(P2P) | flocking, flocking_basic | HSA 매 프레임 | HSA |
| 추적 (`track`) | C2 `TaskCommand`, MP 작업 | waypoint, formation(리더) (`PayloadTasker`, DEC-106). flocking·hold는 REJECTED | Curve Orbit(표적 둘레 `track_standoff_m`) + MS `SensorCommand` 지향 | Orbit |
| 타격 (`strike`) | C2 `TaskCommand`, MP 작업 | waypoint, formation(리더) (`PayloadTasker`, DEC-106), `approval_demo`(승인 흐름 시험·데모 전용, DEC-103). flocking·hold는 REJECTED | 표적 접근(`strike_range_m`) + 교전 기준 확인 + MS `StrikeCommand` | 직행, 유도 객체는 Core가 계산 |
| 재밍 (`jam`) | C2 `TaskCommand`, MP 작업 | waypoint, formation(리더) (`PayloadTasker`, DEC-106). flocking·hold는 REJECTED | Curve Orbit(영역 선회) + MS `JammerCommand` | Orbit |
| 센서 운용 | `track`·`jam`·`strike` 수행 중 자동 또는 사용자 MA | waypoint, formation(리더) (`PayloadTasker`, DEC-106) | MS `SensorCommand` (표적·영역 지향) | — |
| 링크 상실 행동 | C2 `GcsHeartbeat` 끊김 | hold, waypoint, formation, flocking | Orbit(제자리) | Orbit / Hold 벡터장 |
| 실행 전 승인 | `approval_tasks`의 작업 또는 `EngagementCriteria.require_approval` → C2 `ApprovalRequest`, 응답 `ApprovalResponse` | waypoint, formation(리더), flocking, `approval_demo`(DEC-103) | 승인 뒤 그 작업의 명령 | 그 작업과 같음 |
| 리더 변경 보고 | 편대 리더가 정해지거나 바뀜 → P2P `LeaderUpdate` 방송 | formation | — | — |
| 탐지 공유 | `track_share_hz` > 0 → P2P `TrackShare` 방송 | hold, waypoint, formation, flocking | — | — |
| 예제: 선회·순찰·랑데부 | — | example_turn, example_patrol, example_rendezvous | — | — |

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | 행동마다 어느 메시지로 들어와 어느 MA가 처리하고 어떤 VI·MS 명령으로 내려가는지 |
| 근거 | [c2.proto](../../proto/swarm/v1/c2.proto) `TaskCommand`, `common.py` `PILOT_TASKS`·`TaskPilot._plan`·`PayloadTasker`, `formation.py`·`flocking.py`·`hold.py`·`approval_demo.py` 머리 주석, DEC-033·034·078·088·103·106 |
| 판단할 지점 | `track`·`strike`·`jam`은 DEC-106(`PayloadTasker`)으로 `waypoint`·`formation` 리더에 반영되어 Q9는 실질 해소됐다. `flocking`·`hold`는 계속 거부하며, 항로점 정찰(`ReconAction`)의 센서 지향 확장은 후속 과제다 |

### 6.3 링크 상실 정책 (DEC-078, DEC-101, DEC-105)

```mermaid
stateDiagram-v2
    [*] --> 감시전: 시작
    감시전 --> 연결: 첫 GcsHeartbeat
    연결 --> 상실: 마지막 수신 후 lost_link_timeout_s(기본 5 s) 경과
    상실 --> 복구대기: Heartbeat 재수신 (런타임 변화·작업 상태 재보고, DEC-101)
    복구대기 --> 상실: Heartbeat 간격 > lost_link_recover_gap_s(기본 2 s, DEC-105)
    복구대기 --> 연결: lost_link_recover_hold_s(기본 5 s) 유지 (DEC-101)

    state 상실 {
        [*] --> 정책결정
        정책결정 --> 계속: CONTINUE
        정책결정 --> 제자리선회: HOLD_UNTIL_COMMAND (기본)
        정책결정 --> 제자리선회R: RESUME_ON_RECOVERY
    }
    note right of 상실
        정책 = 현재 작업의 lost_link_policy,
        없으면 MA 변수 lost_link_policy
    end note
```

| 정책 | 상실 시 | 복구 확정 시 (`lost_link_recover_hold_s` 5 s 유지, 간격 ≤ `lost_link_recover_gap_s` 2 s) |
|---|---|---|
| `HOLD_UNTIL_COMMAND`(기본) | 제자리 선회, 작업 진행·대기 작업 시작 멈춤 | 새 명령이 올 때까지 선회 유지 |
| `RESUME_ON_RECOVERY` | 제자리 선회 | 중단한 작업 재개(없으면 상실 전 비행 명령 복귀). 복구 유지 시간만큼 재개가 늦어진다 |
| `CONTINUE` | 작업 계속(재머·센서 유지, 유도 객체 발사만 중단) | 변화 없음 |

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | MA가 C2 포트의 Heartbeat만으로 링크 상실·복구 대기·복구 확정을 판단하고 정책에 따라 행동하는 상태 |
| 근거 | DEC-078, DEC-101(재보고·복구 유지 5 s), DEC-105(복구 간격 2 s), [계약 §3.3](../00_core/10_contracts.md#33-규칙), `common.py` `LinkMonitor`·`LostLinkGuard`, `c2.proto` `LostLinkPolicy` |
| 제약 | `FormationCommand`에는 정책 필드가 없어 추종기는 MA 변수만 쓴다. 상실 판단은 MA 안에 있고 FA·Core에는 없다. Heartbeat가 다시 온 직후의 상태 재보고(DEC-101(1))는 Agent 런타임이 담당하므로 MA 복구 확정보다 먼저 나갈 수 있다 |
| 판단할 지점 | 기지 귀환(RTB)이나 일정 시간 뒤 귀환 같은 정책이 필요한가. 상실 판단을 MA가 아니라 FA(비행 안전 계층)에 둘지(Q10) |

### 6.4 임무장비와 유도 객체의 위치

```mermaid
flowchart LR
    MAU["MA (기본 PayloadTasker · 사용자 MA)"] -->|"MS: Sensor·Jammer·StrikeCommand<br/>onboard/&lt;id&gt;/…"| CO["Core"]
    subgraph CO
        PL["payload 라이브러리<br/>센서 탐지 · 재밍 영역 ·<br/>유도 객체 비행과 도달 판정"]
    end
    PL -->|"Detection · *Activity<br/>onboard/&lt;id&gt;/…"| MAU
    PL -->|"truth/event: launch · impact · kill · jam_zone"| OBS2["UI · Monitor · Logger · Datalink"]
```

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | 임무장비는 기체 FA가 아니라 Core 안 payload 라이브러리가 프레임마다 판정한다. 유도 객체의 유도(PN 등)도 여기에 있다 |
| 근거 | DEC-047(센서 고장), DEC-055(재밍 수신단 기준), DEC-106(`PayloadTasker`), IMP-CORE-022, [weapon.cpp](../../payload/src/weapon.cpp), 제안서 §5.3 |
| 판단할 지점 | 유도 객체를 Core 내부 모델로 두는 지금 구조와, 별도 기체(자기 MA·FA를 가진 엔티티)로 띄우는 구조 중 무엇이 연구 목적에 맞는가(Q11) |

### 6.5 정리 필요 항목

| 번호 | 항목 | 현재 상태 | 왜 애매한가 |
|---|---|---|---|
| G-1 | "유도"라는 말이 두 곳에 있다 | 기체 FA의 경로 유도(직행·벡터장)와 Core payload의 유도 객체 유도(PN) | 제안서 §3.3은 PN을 FA에 두었다. 문서·코드에서 두 의미를 구분할 이름이 없다 |
| G-2 | 경로 계획의 소속 | `TaskPilot`이 작업을 Leg로 바꾸고 FA가 경유점·원·레이스트랙을 따라간다. 레이스트랙 기하·좌표 변환은 공용 플러그인 API(`swarm_api.racetrack`·`swarm_api.geo`, DEC-104)로 통합했다 | 기하 코드 중복은 DEC-104로 해소됐다. 다만 경로 계획 책임의 계층 경계(MA vs FA)는 여전히 정리가 필요하다 |
| G-3 | 경유점 도달 판정 중복 | MA `TaskPilot`(acceptance 80 m)와 FA `_waypoint`(acceptance 50 m 또는 선회 반경)가 각각 판정한다 | 어느 쪽 완료가 기준인지 혼동 여지 |
| G-4 | 편대·flocking의 명령 경로 | 매 프레임 HSA 명령으로 FA 상태를 갱신한다(같은 command_id 재사용) | VI 명령을 연속 제어 입력처럼 쓰는 것이 VI 계약의 의도와 맞는지 |
| G-5 | 링크 상실 처리 계층 | MA 공용 부품. MA 플러그인이 `LostLinkGuard`를 안 쓰면 아무 행동도 없다 | 비행 안전 기능이 교체 가능한 플러그인에 달려 있다 |
| G-6 | 기본 MA 범위 밖 작업 | **해소(DEC-106):** `track`·`strike`·`jam`은 `PayloadTasker`로 `waypoint`와 `formation` 리더가 수행하며 예제(`ms_tasks_demo_7.json`)가 있다 | `flocking`·`hold`는 계속 거부하며, 항로점 정찰(`ReconAction`) 센서 지향과 정밀 교전 범위(`MA_WEZ`, OPN-084)는 미구현이다 |
| G-7 | 항법 잡음 | Core에 훅만 있고 실행 파일은 연결하지 않음. 항법 = truth | 항법 오차가 군집·편대 성능에 주는 영향을 지금은 볼 수 없다 |
| G-8 | 5·6-DoF와 FA 출력 | FA 출력은 운동학 명령(`KinematicCmd`). `ControlOutput`에 `AttitudeCmd`·`ActuatorCmd`가 정의돼 있지만 쓰는 모델이 없다 | 6-DoF가 오면 자세 제어기가 FA인지 동역학 모델 안인지 정해야 한다 |
| G-9 | BT/FSM | 플러그인마다 수작업 상태 기계 | 상위 행동을 조합하는 공통 틀이 없다 |
| G-10 | 상위 행동의 이름 체계 | `TaskCommand` 종류, `RouteWaypoint` 동작(loiter·recon), `FormationCommand`, MA 이름이 서로 다른 축이다 | 사용자에게 "행동"이 무엇인지 한 표로 정의되지 않았다(§6.2가 임시 정리) |

## 7. 데이터링크 모델

### 7.1 판정 순서

```mermaid
flowchart TB
    TX["tx 수신<br/>(tx_time < 이번 틱 시각인 것, (tx_time, src, key, seq) 순)"] --> CAP{"틱당 처리 상한"}
    CAP -- 넘침 --> NEXT["다음 틱으로 이월"]
    CAP --> D{"목적지마다"}
    D --> A1{"양 끝 생존?"} -- 아니오 --> X1["NODE_DEAD"]
    A1 --> A2{"고장 주입 차단?"} -- 예 --> X2["FAULT_INJECTED"]
    A2 --> A3{"수신단이 재밍 영역?<br/>(자기 재머 면제, DEC-107)"} -- 예 --> X3["JAMMED"]
    A3 --> A4{"프로파일 거리 안?"} -- 아니오 --> X4["OUT_OF_RANGE"]
    A4 --> A5{"가시선(DEM)?"} -- 아니오 --> X5["NO_LOS"]
    A5 --> A6{"토큰 버킷 통과?"} -- 아니오 --> X6["QUEUE_OVERFLOW"]
    A6 --> A7{"버스트 손실(GE)?"} -- 예 --> X7["BURST_LOSS"]
    A7 --> A8{"전송 중 큐 상한?"} -- 넘침 --> X6
    A8 --> DLY["지연·지터 표본 → 도착 시각<br/>(링크별 순서 보장, DEC-102)"]
    DLY --> ARR{"도착 시각에 다시 생존·고장 확인"}
    ARR -- 통과 --> RX["rx 발행 + link/outcome DELIVERED"]
    ARR -- 실패 --> X1
```

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | 메시지 한 건이 목적지 하나에 대해 거치는 판정과 손실 사유 |
| 근거 | [emulator.cpp](../../datalink/src/emulator.cpp) `static_check_locked`·`route_locked`·`deliver_locked`, 제안서 §4, DEC-009·028·055 |
| 계획 대비 | 제안서 §4는 경로손실·SNR 기반 확률 손실을 들었다. 구현의 거리 판정은 프로파일 거리 안/밖이다 **[추정: SNR 연속 모델은 미구현]**. 제안서 §3.6의 링크 상태 머신(Connected/Degraded/Jammed/Lost/LostLink)은 `link/state`의 UP/DEGRADED/DOWN 세 값으로 줄었다 |
| 판단할 지점 | 거리에 따른 손실률 변화(SNR 곡선)가 군집 실험에 필요한가(Q12) |

### 7.2 Heartbeat와 링크 상태

```mermaid
sequenceDiagram
    participant DL as Datalink
    participant V as 기체 MA (C2 포트)
    participant MO as Monitor·UI·Logger
    loop 1 Hz (--heartbeat-hz, 모의 시간 격자)
        DL->>DL: GCS마다 통제 기체 목록으로 GcsHeartbeat 생성
        DL->>DL: 일반 판정(생존·고장·재밍·거리·가시선·손실·지연)
        DL-->>V: swarm/<uav>/rx/c2/GcsHeartbeat (통과 시)
        DL->>MO: link/outcome/<gcs>/<uav>
    end
    loop link/state 주기(기본 1 s) 안에서 프레임마다 일부 쌍
        DL->>MO: link/state/<a>/<b> (쌍마다 주기당 1건)
    end
```

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | Heartbeat는 실제 GCS가 내는 메시지가 아니라 Datalink가 대신 만든다. `swarm/<gcs>/tx`를 거치지 않으므로 송신 개수 장벽 대상이 아니다. `link/state`는 주기 안 프레임에 나눠 낸다(DEC-084) |
| 근거 | DEC-078, DEC-084, `emulator.cpp` `heartbeats_locked`·`publish_states_locked` |
| 판단할 지점 | GCS가 실제로 Heartbeat를 보내는 모델(UI·Gateway가 발행)로 바꿀 필요가 있는가. 지금은 GCS 프로세스가 멈춰도 Heartbeat는 계속된다(Q13) |

## 8. 성능 구조

### 8.1 일괄화 전후 메시지

```mermaid
flowchart LR
    subgraph BEFORE["일괄화 전 (§29, 100대)"]
        direction TB
        C1["Core"] -- "NavigationReport × 100" --> A1["Agent"]
        A1 -- "ControlOutput × 99" --> C1
    end
    subgraph AFTER["일괄화 뒤 (§31, DEC-081)"]
        direction TB
        C2b["Core"] -- "NavigationBatch × 1 (8.8 KB)" --> A2["Agent"]
        A2 -- "ControlBatch × 1 (3.5 KB)" --> C2b
    end
    BEFORE ==> AFTER
```

| 프레임당 (3-DoF 100대 waypoint) | 일괄화 전 | 일괄화 뒤 |
|---|---|---|
| 항법 | 100건 | 1건 8.8 KB |
| 제어 | 99건 | 1건 3.5 KB |
| `link/state` | 91건 | 94건 |
| 합계 | 314건, 41 KB | 125건, 46 KB |
| Agent 입력 / 출력 | 204건 / 약 105건 | 약 7건 / 약 5건 |
| 배속 (Logger 끔, 기본 스케줄링) | 1.04배 | 10.21배 |

### 8.2 P1 성능 판정 (완료, DEC-087)

| 구성 (3-DoF 100대 waypoint, lockstep 최대 배속) | 값 | 출처 |
|---|---|---|
| 목표 | Logger 켬 ≥ 10배, Agent 1개(DEC-084) | DEC-082, DEC-084 |
| Agent 1개, Logger 끔 | 10.21배 | QA §31.1 |
| Agent 1개, Logger 켬 | 9.05배 (미달) | QA §31.1 |
| Agent 1개, Logger 켬 (24차, 짧은 창 / 긴 창) | 7.61배 / 8.74배 | [QA §32.1](../40_reports/21_qa_report.md#32-24차-측정-logger-켬-10배-충족-수단-2026-11-13) |
| Agent 1개, Logger 켬, `link/state` 끔 (24차) | 8.83배 / 9.23배 | [QA §32.1](../40_reports/21_qa_report.md#32-24차-측정-logger-켬-10배-충족-수단-2026-11-13) |
| Agent 2분할, Logger 끔 | 12.39배 | DEC-082 |
| Agent 분할, Logger 켬, `link/state` 끔 | 11.7~12.8배 | QA 24차(DEC-084 인용) |
| `link/state` 분산 뒤 Agent 1개, Logger 켬 (25차, 긴 창) | 8.45배, 2.37 ms (미달) | [QA §33.1](../40_reports/21_qa_report.md#33-25차-측정-p1-판정-agent-1개-logger-켬-linkstate-분산-2026-11-14) |
| **DEC-086 개선 뒤 Agent 1개, Logger 켬 (26차 판정, 긴 창 2묶음 6회 중앙값)** | **12.43배, 1.61 ms** | [QA §34.1](../40_reports/21_qa_report.md#34-26차-측정-p1-판정-재측정-dec-086-개선-뒤-2026-11-15), DEC-087 |
| 같은 실행 Logger 끔 (26차) | 13.52배, 1.48 ms | QA §34.3 |
| 기체별 구독(DEC-100) 뒤 Agent 1개, Logger 켬 (35차, 12회) | 10.21배, 1.96 ms | [QA §44](../40_reports/21_qa_report.md#44-35차-측정-dec-100agent-기체별-구독-뒤-p1-성능-재측정-2026-11-2223) |
| 발행자 캐시(DEC-108) 뒤 Agent 1개, Logger 켬 (38차) | 10.95배, 1.826 ms | [QA §47](../40_reports/21_qa_report.md#47-38차-점검-imp-api-025발행자-재사용-뒤-p1o-52회귀o-30-2026-11-24), DEC-108 |
| **최신: 시나리오 조회(DEC-109) 뒤 Agent 1개, Logger 켬 (39차, 6회 중앙값)** | **10.57배, 1.892 ms**. 배경 부하 전 4회 10.94배(1.828 ms), 같은 실행 Logger 끔 11.39배 | [QA §49.7](../40_reports/21_qa_report.md#497-p1-판정-구성-tc-qa-220) |
| P 코어 고정 교차 확인 (26차) | 12.27배, 1.63 ms | QA §34.3 |
| Logger 비용 (같은 회차 짝, 26차) | 프레임당 0.10 ms (25차 0.33 ms) | QA §34.3 |
| flocking 100대 | 0.41배 (P1 판정 제외) | QA §31.1, DEC-080 |

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | 처음 병목은 기체별 메시지가 Python Agent를 드나드는 비용이었고 일괄화(DEC-081)로 메시지 수를 줄였다. `link/state` 분산(DEC-084)은 1 Hz 몰림만 폈고 총비용은 그대로였다(25차 8.45배). 26차까지 줄인 0.76 ms의 큰 몫은 Zenoh put 비용이다. put 하나의 비용은 세션의 구독 수에 비례했고, Agent 1개가 전 기체를 맡을 때 구독을 기체별 600개에서 와일드카드 6개로 줄였다(IMP-AGT-043, put 약 48 → 19 µs). 이 와일드카드 구독은 뒤에 DEC-100(계약 0.21.0)으로 없앴고 Agent는 다시 기체별로 구독한다(IMP-AGT-052, 100대 구독 약 700개). 그 비용(put마다 자기 세션 구독과 경로 맞춤)은 Python 버스가 키마다 선언 발행자를 다시 쓰게 해 줄였다(DEC-108, IMP-API-025, tx put 약 40 → 9 µs). 39차 판정 구성은 10.57배로 DEC-087보다 약 0.28 ms 느리고, 남은 몫은 Agent 밖 시간(O-43·O-44)으로 따로 본다. 나머지는 `link/state` 계산 축소(IMP-LNK-026), Logger 기록 경로(IMP-LOG-012), 기본 FA 스칼라 계산(IMP-AGT-044)이다. 키·메시지·주기와 출력 바이트는 바뀌지 않았다 |
| 근거 | [QA §29](../40_reports/21_qa_report.md#29-21차-측정-p1-성능-병목-2026-11-10)·[§31](../40_reports/21_qa_report.md#31-23차-측정-항법제어-일괄화-2026-11-10)·[§33](../40_reports/21_qa_report.md#33-25차-측정-p1-판정-agent-1개-logger-켬-linkstate-분산-2026-11-14)·[§34](../40_reports/21_qa_report.md#34-26차-측정-p1-판정-재측정-dec-086-개선-뒤-2026-11-15), DEC-079~087 |
| 남은 병목 | 26차 계측(`--profile`, QA §34.5)에서 Agent 안 시간은 프레임당 약 1.02 ms(Logger 끔)이고 FA가 0.44 ms로 가장 크다. 1 Hz 위상 0 프레임에는 Agent 밖 약 4 ms가 남는다(O-44, 원인 미확인). E 코어 배치에서는 FA가 3.1배 느려져 한 번 실행이 10배 아래로 떨어질 수 있다(O-42). flocking은 `PeerStatus`·`link/outcome` 약 2,000건/프레임이 병목이다 |
| 판단할 지점 | flocking 100대 실시간 이상이 필요한 시점(Q14). FA C++ 이전(DEC-082), Datalink 와일드카드 구독은 필요해지면 새 OPN으로 연다(DEC-087). 버스 `declare_publisher`는 Python 버스에 들어갔다(DEC-108). 10배까지 여유가 약 5%라 배경 부하 한 번에 한 실행이 10배 아래로 떨어질 수 있다(QA 39차). 성능 회귀는 DEC-086(2) 방식으로 판정한다 |

## 9. 빌드·저장소·WP

```mermaid
flowchart TB
    WP0["WP0 계약<br/>proto · api · bus · scripts"]
    WP0 --> WP1["WP1 core"]
    WP0 --> WP2["WP2 dynamics"]
    WP0 --> WP3["WP3 agent · algorithms"]
    WP0 --> WP4["WP4 datalink"]
    WP0 --> WP5["WP5 bridge · ui"]
    WP0 --> WP6["WP6 ui/monitor"]
    WP0 --> WP7["WP7 scenario · logger"]
    WP0 --> WP8["WP8 payload"]
    WP0 --> WP9["WP9 gateway"]
    WP2 --> WP1
    WP8 --> WP1
    QA["QA 통합 시험"] -.-> WP1 & WP3 & WP4
    subgraph BUILD["빌드"]
        CM["CMake 프리셋 msvc-release 등<br/>C++: core · dynamics · datalink · logger · payload · bus"]
        UV["uv 워크스페이스<br/>Python: agent · algorithms · bridge · scenario · api"]
        UVG["독립 uv 프로젝트: gateway"]
        NPM["npm: ui · ui/monitor"]
    end
```

| 항목 | 내용 |
|---|---|
| 보여 주는 것 | WP0이 계약(proto·키·API)을 쥐고 나머지 WP가 그것에 의존한다. Core는 dynamics·payload를 라이브러리로 링크한다 |
| 근거 | DEC-015(계약 단일 출처), DEC-022(빌드), [개괄 §7](40_overview.md#7-저장소-지도), [11_wp_briefs.md](../00_core/11_wp_briefs.md) |
| 판단할 지점 | 없음(참고용) |

## 10. 문서 사이 차이

이 문서를 쓰며 찾은, 이 문서 밖의 불일치다. 개괄 §4·§8의 차이는 문서 일괄 갱신에서, `docs/00_core/10_contracts.md` §3.5의 `welcome` 예시(`0.16.0` → `0.24.0`)는 `01e8841`에서 고쳤다. 추가 정합 내역은 [52_gap_audit_report.md](../40_reports/52_gap_audit_report.md)에 있다.

## 11. 사용자 피드백 질문

| Q | 질문 | 관련 |
|---|---|---|
| Q1 | Gateway가 GCS 하나로 행동하는 구조로 충분한가, 여러 GCS나 기체 직접 지휘가 필요한가 | §1 |
| Q2 | Agent 분할 단위를 사용자가 시나리오에서 정하는 방식이 맞는가 | §2 |
| Q3 | 분산 배치(P4)에서 `NavigationBatch`를 Agent별로 나눌 필요가 있는가 | §3.1 |
| Q4 | 일괄 MA의 가시성 경계를 규약으로만 두어도 되는가 | §3.2 |
| Q5 | 제어 지연 0프레임, P2P 최소 1틱, 임무장비 결과 2틱의 지연 구조가 연구 목적에 맞는가 | §4 |
| Q6 | VI 명령(HSA·Waypoint·Curve) 외에 속도 벡터·가속도 같은 저수준 모드가 필요한가 | §5, G-4 |
| Q7 | 5·6-DoF 도입 시 자세 제어기를 FA에 둘지 동역학 모델 안에 둘지 | §6.1, G-8 |
| Q8 | 항법 잡음을 어느 계층에 둘지(Core 훅, FA 앞 필터, 별도 항법 모델), 언제 필요한지 | §6.1, G-7 |
| Q9 | track·strike·jam을 기본 MA에 넣을지, 사용자 MA 몫으로 두고 예제만 줄지 *(DEC-106으로 실질 해소)* | §6.2, G-6 |
| Q10 | 링크 상실 정책에 RTB 등 추가가 필요한가, 상실 판단을 FA로 내릴지 | §6.3, G-5 |
| Q11 | 유도 객체를 Core 내부 모델로 둘지, 독립 엔티티(자체 MA·FA)로 둘지 | §6.4, G-1 |
| Q12 | 거리에 따른 연속 손실 모델(SNR 곡선)이 필요한가 | §7.1 |
| Q13 | Heartbeat를 Datalink가 대신 만드는 지금 방식 대신 GCS 프로세스가 직접 내야 하는가 | §7.2 |
| Q14 | flocking 100대 배속 목표와 시점 | §8 |
| Q15 | 경유점 도달 판정과 레이스트랙 기하를 MA·FA 중 한쪽으로 모을지 | G-2, G-3 |
| Q16 | 상위 행동을 조합하는 공통 틀(BT/FSM)을 언제 둘지, 행동 이름 체계를 하나로 정할지 | G-9, G-10 |

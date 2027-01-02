# WP0 계약

- WP 세션들은 이 문서와 `proto/`, `api/`, `bus/`만으로 서로 연결한다 (DEC-015).
- 이 계약을 바꿀 때는 WP0을 거친다. 바꾸면 `CONTRACT_VERSION`(`api/python/src/swarm_api/__init__.py`)을 올린다.
- 계약 버전: 0.32.0
  - 0.32.0: 6-DoF 전투기(F-16 Tier A / F/A-18 Tier A- / F-15 Tier B) 도입용 `DynamicsKind.DYNAMICS_KIND_DOF6_FIGHTER = 8` (시나리오 kind `"dof6_fighter"`, `airframe`: `"f16"` | `"fa18"` | `"f15"`) 추가 (`DEC-146`, `IMP-API-038`, `IMP-SCN-021`)
  - 0.31.0: P8 외부 물리(PX4/ArduPilot SITL) 수용용 `DynamicsKind.DYNAMICS_KIND_EXTERNAL = 7`, `ExternalState`(`MAPPING_CLASS_SIM`) 및 `onboard/<id>/ExternalState` 키 추가 (`DEC-145`, `IMP-API-037`)
  - 0.30.0: 수백 대 트래픽 1 Hz 집계 메시지(`LinkStatsAggregate`, `EntityLinkStats`, `PairLinkStats`, `MAPPING_CLASS_SIM`) 및 키 `link/stats/aggregate` 추가(`OPN-034`), WebSocket 브리지 프로토콜 v2(`ver=2`, `sub_id`, `flags`, `topic_id` 인턴, `?proto=2`/`hello.protocol=2` 협상, v1 하위 호환, `OPN-033`) 추가
  - 0.29.0: 임무 계획 변경 요청/상태 STD 메시지(`PlanModificationRequest`→`MA_PlanModificationRequest`, `PlanModificationStatus`→`MA_PlanModificationRequestStatus`, `L1_INTERFACE_MP`, `MPPort.plan_modification_requests()`/`MPPort.send()`, 양방향 `swarm/<src>/tx/mp/PlanModificationRequest`·`swarm/<dst>/rx/mp/PlanModificationRequest`·`PlanModificationStatus`) 추가 (DEC-130(2), OPN-087)
  - 0.28.0: 기체 측 DMS STD 메시지(`DataPayloadTx`→`MA_TxDataPayloadCommand`, `DataPayloadRx`→`MA_RxDataPayload`, `onboard/<id>/DataPayloadRx` 기체 내부 전용), VI 상태/능력 `uci_also` 확장(`NavigationReport`→`PositionReport`, `FlightCapability`→`MA_FlightCapabilityStatus`, `SystemStatus`→`SubsystemStatus`), Gateway RBAC 캐시/인가(`MA_OperatorRole`/`MA_Authorization`), late-join `O-54` 복구용 `sim/ctrl/agent_state` 조회·`AgentStateSnapshot`, `oms-da-cal` 호환 프로파일 반영 (DEC-141)
  - 0.27.0: 모기 발사 독립 FPV 에이전트 예약 슬롯 계약(`PayloadSpec.deployed_autonomy`/`deployed_link_profile`/`deployed_dynamics`/`deployed_airframe`/`deployed_payloads`, `EntitySpec.stowed`/`carrier_entity`/`carrier_payload_id`, 초기 임무 `onboard/<fpv>/MissionPlan`, DEC-138) 및 WP9 Gateway 정식 3단 작업 흐름(`MA_Task`/`MA_TaskPlan` → `MA_TaskCommand(strike)` → `MA_TaskStatus`, DEC-139)
  - 0.26.0: `KinematicState.acceleration_ned_mps2`(항법 관성 가속도 NED [m/s²])·C++ `KinematicSample::acc_ned_mps2` 추가(DEC-134), 1 Hz `SystemStatus`(Core)·`GcsHeartbeat`(Datalink) 50프레임 분산 발행 기준(DEC-136)
  - 0.25.0: P2P 경량 Raft STD(`RaftVoteRequest`·`RaftVoteResponse`·`RaftAppendEntries`, DEC-115), `GroupAssignment` STD 승격(`MA_PackageManagementCommand`)·`GroupAssignmentStatus`(DEC-118), `WeaponEngagementZone`(`MA_WEZ`, DEC-119), `SystemNotification`(`MA_SystemNotification`, DEC-122), `StrikeActivity.time_to_impact_s`(DEC-124), `gateway/` 루트 `uv` 워크스페이스 통합(DEC-125), Gateway `ApplicableToIDs` 4분기 일반화(DEC-128)
  - 0.24.0: 버스 조회 API `serve`·`get`, Core가 `sim/ctrl/scenario` 조회에 응답, Gateway 시작 시 조회 (DEC-109)
  - 0.23.0: 기본 MA 복구 확정에 Heartbeat 간격 조건 `lost_link_recover_gap_s` 추가 (DEC-105)
  - 0.22.0: 링크 복구 뒤 상태 재보고와 복구 유지 시간(DEC-101), Datalink 링크별 순서 보장(DEC-102), 플러그인 API `swarm_api.geo`·`swarm_api.racetrack`(DEC-104)
  - 0.21.0: Agent 런타임은 맡은 기체마다 `swarm/<eid>/rx/**`·`onboard/<eid>/<msg>`를 따로 구독한다. 엔티티 자리 와일드카드 구독 금지 (DEC-100)
  - 0.20.0: 모의 시각 기준 `RunSpec.epoch_utc_us`(모의 시각 0의 UTC). Core가 비어 있으면 적재 때 채워 `sim/ctrl/scenario`로 알린다 (DEC-098)
  - 0.19.0: `link/state` 발행을 주기 안의 여러 프레임에 나눈다 (DEC-084)
  - 0.18.0: Python `Bus.subscribe(..., ordered=True)` 순서 보존 구독 (DEC-083)
  - 0.17.0: 항법·제어 일괄 `NavigationBatch`·`ControlBatch`, 키 `onboard_batch/**`. 기체별 `NavigationReport`·`ControlOutput`의 `onboard` 발행을 대체 (DEC-081)
  - 0.16.0: `GcsHeartbeat` EXT, `TaskCommand.lost_link_policy` EXT, Datalink의 Heartbeat 발생, MA 링크 상실 행동 (DEC-078)
  - 0.15.0: `ApprovalResponse` STD(`MA_ApprovalRequestStatus`, DEC-075), Gateway 임무 계획 수신 `tx/mp`(DEC-076), `LinkEnvelope.publisher`(DEC-077)
  - 0.14.0: Agent의 VI 상태 GCS 자동 보고(DEC-071), 메시지 옵션 `uci_also`(한 내부 메시지 → UCI 메시지 여러 개, DEC-072), Core의 `onboard/<id>/SystemStatus` 발행(DEC-073)
  - 0.13.0: `StrikeActivity` 변화 보고 키를 무장별 (메시지, payload_id, weapon_entity)로 분리(DEC-063)
  - 0.12.0: lockstep rx 불변식 `rx_time_us >= T_k`(DEC-054), 재밍 수신단 기준 명시(DEC-055), 상태 변화 보고 최대 빈도(DEC-056), DEM 파일 형식과 받기 절차(DEC-053)
  - 0.11.0: 시나리오 엔티티 ID 25자 이하(DEC-050), 엔티티당 재머 1개(DEC-049), Agent의 `*Activity` GCS 자동 보고(DEC-051), 재밍 구역 1 s 재발행(DEC-052)
  - 0.10.0: `FrameDone.sent_count`(lockstep 송신 개수 장벽) (DEC-044)
  - 0.9.0: `SimStatus.waiting_participants`(lockstep 참여자 응답 없음 표시) (DEC-041)
  - 0.8.0: 키 `sim/ctrl/scenario`(Core가 적재한 시나리오 재발행), lockstep 준비 신호 `FrameDone{frame=0}` (DEC-037)
  - 0.7.0: `ParamSpec.choices`(문자열 허용 목록), 거부 사유 `choice` (DEC-036)
  - 0.6.0: 기체별 매개변수 `ParamSpec`·`EntityParams`·`SetParams`, `EntitySpec.dynamics_params`, 키 `sim/param/<entity>/<owner>`, 플러그인 `PARAMS`·`on_params`, `DynamicsModel::param_descs` (DEC-035)
  - 0.5.0: 레이스트랙 선회 대기 `RacetrackShape`(HoldTask·LoiterAction), VI `RacetrackCurve` (DEC-034)
  - 0.4.0: `HoldTask` 선회 매개변수, `RouteTask`·`RouteWaypoint`(항로점 행위: 선회 대기·정찰) EXT 추가 (DEC-033)
  - 0.3.0: 재밍은 수신단 기준(DEC-028), 시나리오 `link_profiles`(DEC-029), `JamZoneEvent.area`(DEC-030), `SimStatus.replay`(DEC-031), 브로드캐스트 손실 집계 기준(DEC-032)
  - 0.2.0: `to_kinematic`에 `Environment` 추가(DEC-023), `Scenario`·`RunSpec` 메시지(DEC-024, DEC-025), 공용 버스 `bus/`와 `open_bus`(DEC-026), 브라우저 연동은 WebSocket 브리지(DEC-027)

## 1. 산출물

| 구분 | 위치 | IMP |
|---|---|---|
| 저장소·빌드 구조 | `CMakeLists.txt`, `CMakePresets.json`, `vcpkg.json`, `pyproject.toml`(uv workspace) | IMP-API-001 |
| Protobuf 스키마 | `proto/swarm/v1/*.proto` | IMP-API-002 |
| Zenoh 키 체계 | `api/python/src/swarm_api/keys.py`, `api/cpp/include/swarm/api/keys.hpp` | IMP-API-003 |
| ASB 버스 계약 + 인메모리 백엔드 | `api/python/src/swarm_api/bus.py`, `api/cpp/include/swarm/api/bus.hpp` | IMP-API-004 |
| 플러그인 API (MA/FA, L1 포트) | `api/python/src/swarm_api/{ports,plugin}.py`, `api/cpp/include/swarm/api/plugin.hpp` | IMP-API-005 |
| Core ⇄ 동역학 인터페이스 | `api/cpp/include/swarm/api/dynamics.hpp` | IMP-API-006 |
| 공용 버스 라이브러리 (InMemory, Zenoh, 선택 Cyclone DDS, `open_bus`) | `bus/` (C++ `swarm_bus`), `api/python/src/swarm_api/{bus,dds_bus}.py` | IMP-API-007, IMP-API-031 |

## 2. 좌표와 단위

- 위치: WGS84 위도·경도(deg), 고도는 MSL(m)
- 속도: NED(m/s)
- 자세: NED → 기체 FRD 회전 쿼터니언 (w, x, y, z)
- 각속도: 기체 FRD(rad/s)
- 가속도: 관성 가속도 NED(m/s²) (`KinematicState.acceleration_ned_mps2`, `KinematicSample::acc_ned_mps2`, DEC-134)
- 시간: 시뮬레이션 시각 `sim_time_us`(uint64, µs), 프레임 번호 `frame`
  - UTC = `Scenario.run.epoch_utc_us` + `sim_time_us` (DEC-098). 모든 참여자가 같은 기준을 쓴다. 일시정지·배속에서도 이 대응은 바뀌지 않는다.
  - 시나리오 JSON은 `run.epoch_utc`(ISO 8601, 시간대 필수, 예 `2026-01-01T00:00:00Z`)로 적고 변환기가 µs로 바꾼다. 적지 않아도 된다.
  - 값이 0이면 Core가 시나리오를 적재할 때 그때의 벽시계 UTC로 채우고, 채운 값을 `sim/ctrl/scenario`의 `Scenario.run`에 실어 낸다. `Reset` 뒤 다시 적재하면 시나리오에 적힌 값이 없을 때만 다시 채운다.
  - 참여자 우선순위: 명시 재정의(예: Gateway `--sim-epoch`, 재현 시험용) > `sim/ctrl/scenario`의 값 > (시나리오를 받기 전) 첫 메시지의 벽시계 기준. 마지막 경우는 로그에 남긴다.
- 각도 필드는 이름에 단위를 붙인다(`_deg`, `_rad`). 단위가 없는 각도 필드는 rad이다.

## 3. Zenoh 키 체계 (PRP-NET-003)

### 3.1 메시지 흐름

```mermaid
flowchart LR
    subgraph A["기체 uav-001"]
        MA1["MA 플러그인"] --- RT1["Agent 런타임<br/>(L1 포트)"]
    end
    subgraph G["GCS gcs-01"]
        UI["GCS/UI"]
    end
    CORE["Sim Core"]
    DL["Datalink Emulator"]
    MON["Traffic Monitor<br/>Logger"]

    RT1 -- "swarm/uav-001/tx/&lt;iface&gt;/&lt;msg&gt;" --> DL
    UI -- "swarm/gcs-01/tx/c2/&lt;msg&gt;" --> DL
    DL -- "swarm/&lt;dst&gt;/rx/&lt;iface&gt;/&lt;msg&gt;" --> RT1
    DL -- "swarm/gcs-01/rx/**" --> UI
    DL -- "link/outcome/** · link/state/**" --> MON

    CORE -- "onboard_batch/NavigationBatch · onboard/uav-001/Detection" --> RT1
    RT1 -- "onboard_batch/ControlBatch/agent-0 · onboard/uav-001/*Command" --> CORE
    CORE -- "sim/clock/tick" --> RT1
    CORE -- "sim/clock/tick" --> DL
    UI -- "sim/ctrl/cmd" --> CORE
    CORE -- "truth/**" --> UI
    CORE -- "truth/**" --> MON
```

### 3.2 키 목록

| 키 | 메시지 | 발행 | 구독 |
|---|---|---|---|
| `sim/clock/tick` | `ClockTick` | Core | 모든 참여자의 런타임 |
| `sim/clock/done/<participant>` | `FrameDone` | 참여자 | Core (lockstep 장벽), Datalink·Agent 런타임 (서로의 장벽, DEC-040·044) |
| `sim/ctrl/cmd` | `SimCommand` | UI | Core, Agent 런타임 (`set_params`, §3.3) |
| `sim/ctrl/status` | `SimStatus` | Core, MCAP 재생기(`replay`=true) | UI, Monitor |
| `sim/ctrl/scenario` | `Scenario` | Core (발행·조회 응답, DEC-109) | Datalink, Agent 런타임, Logger, UI, Gateway(알려진 기체 목록, 읽기만, DEC-096) (늦게 붙는 참여자는 조회) |
| `sim/ctrl/agent_state` | `AgentStateSnapshot` | Agent 런타임 (조회 응답, Queryable, DEC-141) | Gateway (실행 중 합류 시 최근 작업·승인 상태 조회, O-54) |
| `sim/param/<entity>/<owner>` | `EntityParams` (`owner`: `dynamics`, `fa`, `ma`) | Core(`dynamics`), Agent 런타임(`fa`, `ma`) | UI, Monitor, Logger |
| `swarm/<src>/tx/<iface>/<msg>` | `LinkEnvelope` | 송신 엔티티 런타임(`c2`·`vi`·`ms`·`mp`·`p2p`), UI(GCS), Gateway(GCS 쪽, `c2`·`mp`만) | Datalink만 |
| `swarm/<dst>/rx/<iface>/<msg>` | `LinkEnvelope` | Datalink | 수신 엔티티의 Agent 런타임(맡은 기체마다 `swarm/<dst>/rx/**`로 따로 구독, 엔티티 자리 와일드카드 금지 DEC-100, DEC-044 개수 확인 단위), UI(GCS), Gateway(GCS 쪽) |
| `onboard/<id>/<msg>` | `SystemStatus`(DEC-073), `Detection`, `*Activity`, `WeaponEngagementZone`(DEC-119), `StoreLoadout`(DEC-088), `MissionPlan`(독립 FPV 초기 임무 전달, DEC-138), `DataPayloadRx`(기체 내부 DMS 수신 전용, DEC-094·141), `ExternalState`(외부 물리 상태 입력, DEC-145), `*Command` | Core ⇄ 해당 기체 런타임 | 해당 기체 런타임, Core |
| `onboard_batch/NavigationBatch` | `NavigationBatch` (DEC-081) | Core | Agent 런타임, Logger |
| `onboard_batch/ControlBatch/<participant>` | `ControlBatch` (DEC-081) | Agent 런타임 | Core, Logger |
| `link/outcome/<src>/<dst>` | `LinkOutcome` | Datalink (`--outcome-mode` 설정에 따라 `raw`/`both`/`auto`≤50기 또는 온디맨드 발행) | Monitor, Logger |
| `link/stats/aggregate` | `LinkStatsAggregate` (1 Hz 창 집계, `OPN-034`) | Datalink | Monitor, Logger |
| `link/state/<a>/<b>` | `LinkState` (a < b 사전순). 쌍마다 주기(`--state-period`, 기본 1 s)당 1건이고, 한 프레임에 몰지 않고 주기 안의 프레임에 나눠 낸다 (DEC-084) | Datalink | Monitor, Logger (UI 미구독) |
| `truth/state` | `TruthFrame` | Core | Datalink, UI, Monitor, Logger |
| `truth/event/<kind>` | `TruthEvent` (`launch`, `impact`, `kill`, `jam_zone`, `spawn`) | Core | UI, Monitor, Logger |

### 3.3 규칙

- `<iface>`: `c2`, `vi`, `ms`, `mp`, `md`, `p2p`. `<msg>`: proto 메시지의 짧은 이름(예: `FlightCommand`).
- 엔티티 ID: `^[a-z][a-z0-9]*(-[a-z0-9]+)+$`, 32자 이하.
  - 관례: `uav-001`, `gcs-01`, `tgt-001`, `site-01`, 발사체는 `wpn-<발사기체>-<순번>`
  - 시나리오에 정의하는 엔티티 ID는 25자 이하다. 발사체 ID가 32자 안에 들게 한다. 넘으면 시나리오 적재를 거부한다 (DEC-050).
  - 참여자(프로세스) ID도 같은 형식이다. 예: `core-0`, `datalink-0`, `agent-host-1`
- 인코딩: Zenoh encoding을 `application/protobuf;<전체 메시지 이름>`으로 둔다.
- 기체 간·지상-기체 간 메시지는 반드시 `tx` → Datalink → `rx`로 흐른다. 런타임은 다른 엔티티의 `rx`에 직접 발행하지 않는다.
- 한 엔티티의 `tx` 키에 발행자가 여럿이면(GCS 키의 UI와 Gateway) 각 발행자는 `LinkEnvelope.publisher`에 자기 참여자 ID를 채운다. `header.seq`는 발행자·키별로 매긴다. Datalink는 이 필드를 바꾸지 않고 `rx`로 넘긴다. 기체 런타임처럼 발행자가 하나면 비워도 된다. `publisher`가 비어 있으면 `header.sim_time_us == 0`은 유효한 시각 0으로 처리한다. 시각을 모르고 보내는 발행자는 `publisher`를 채워야 한다 (DEC-077, DEC-039, QA O-23).
- `onboard/**`는 같은 기체 안의 신호다. 데이터링크를 거치지 않는다. FA→MA 간 VI도 같은 기체 안이면 런타임 내부 호출로 처리하고 버스에 싣지 않아도 된다.
- MA 플러그인은 버스에 직접 접근하지 않는다. 런타임은 `sim/ctrl/`, `truth/`, `link/`, `onboard_batch/` 접두어를 플러그인에 노출하지 않는다 (`MA_FORBIDDEN_PREFIXES`, DEC-081).
- MCAP 채널은 키와 1:1로 대응한다 (PRP-LOG-001).
- 시나리오 배포와 lockstep 시작 (DEC-037)
  - Core는 시나리오를 적재한 직후(`LoadScenario` 또는 `--scenario`)와 적재 상태와 lockstep 준비 대기 중(첫 틱 전)에 1초(벽시계)마다 `sim/ctrl/scenario`에 `Scenario` 전체를 발행한다. CLI의 실행 모드·배속 재정의(`--mode`, `--rate`)는 발행하는 `Scenario.run`에 반영한다. 그래서 준비 대기 중에 늦게 켠 참여자도 시나리오와 실행 모드를 받는다. 다른 참여자는 `LoadScenario`를 받지 못했어도 이 키에서 시나리오를 얻는다.
  - 조회(DEC-109): Core는 시나리오를 적재한 동안 `sim/ctrl/scenario` 응답자를 두고 지금 적재된 `Scenario`(위 발행본과 같은 내용) 한 건으로 답한다. 적재 전이면 답하지 않는다. 첫 틱 뒤에 붙는 참여자(실시간·가속 모드의 Gateway 등)는 시작 때 `sim/ctrl/scenario` 구독을 연 다음 `get`으로 조회한다. 구독과 조회로 같은 시나리오를 두 번 받을 수 있으므로 수신 측은 멱등 처리한다. Gateway는 반드시 조회한다.
  - lockstep 참여자는 시나리오를 적재해 준비되면 `sim/clock/done/<participant>`에 `FrameDone{frame=0}`을 보낸다. Core는 `RunSpec.participants` 전원의 준비 신호를 받은 뒤에 첫 틱을 낸다. 이후 늦게 붙는 참여자는 시작 후에는 허용하지 않는다. 실행 중 이탈한 참여자의 재합류도 지원하지 않는다(Reset+Start로 복구, DEC-038).
  - lockstep 수신 결정성(DEC-040): Datalink는 틱 f의 rx를 모두 발행한 뒤 `FrameDone{f}`를 보낸다. Agent는 틱 f+1 처리 전에 Datalink의 `FrameDone{f}`를 받아야 하며(Datalink가 `participants`에 있을 때), 틱 f에서는 `rx_time_us <= sim_time_us(틱 f-1)`인 rx만 (rx_time_us, source, seq) 순으로 소비한다(틱 0은 소비 없음, DEC-045). 기체 간 메시지는 모델 지연에 더해 최소 1틱 늦게 소비된다. realtime과 free-run에는 적용하지 않는다.
  - rx 불변식(DEC-054): lockstep에서 Datalink가 틱 k에서 내는 rx는 `rx_time_us >= sim_time_us(틱 k)`이다. 표본 지연이 0이거나 처리량 상한으로 이월된 송신도 도착 시각을 이 값 아래로 두지 않는다. 그래서 Agent가 틱 f에서 소비하는 rx(`rx_time_us <= T(f-1)`)는 모두 Datalink 틱 f-1 이하에서 나와 `FrameDone{f-1}` 장벽 안에 든다.
  - 송신 개수 장벽(DEC-044): lockstep에서 `swarm/**`에 발행하는 참여자(Agent·Datalink)는 `FrameDone{f}`의 `sent_count[e]`에 Start(또는 Reset) 이후 그때까지 `swarm/<e>/**`에 발행한 샘플의 누적 수를 싣는다. Datalink가 모의 손실로 버린 메시지는 발행하지 않았으므로 세지 않는다.
    - 수신 측은 다른 참여자가 발행한 `swarm/<e>/**`에서 프레임 f까지의 메시지를 쓰기 전에 그 참여자의 `FrameDone{f}`를 받고, e별 누적 수신 수가 `sent_count[e]` 이상이 될 때까지 기다린다. 대상 e는 그 `FrameDone`에 실린 키 중 수신 측이 구독하는 것이다.
    - Datalink: 틱 f+1을 처리하기 전에 Agent 참여자 전원의 `FrameDone{f}`와 `swarm/<e>/tx/**` 개수를 확인한다. Agent: 틱 f+1을 처리하기 전에 Datalink의 `FrameDone{f}`와 자기 기체의 `swarm/<e>/rx/**` 개수를 확인한다.
    - 대상은 `swarm/**`뿐이다. `onboard/**`·`truth/**`·UI 표시는 대상이 아니다. realtime·free-run에서는 `sent_count`를 비워도 되고 수신 측은 무시한다. Core는 이 필드를 쓰지 않는다.
  - 참여자 응답 없음(DEC-041): lockstep에서 Core는 이탈한 참여자를 계속 기다린다. 벽시계 5 s 넘게 `FrameDone`이 없는 참여자를 `SimStatus.waiting_participants`에 싣고, 기다리는 동안에도 `sim/ctrl/status`를 계속 발행한다. UI·Monitor는 이를 경고로 표시한다. 복구는 Reset+Start다.
  - 재생 한계(DEC-042): MCAP 재생기는 속도 조절이나 배압 없이 배속대로 발행한다. 고배속에서 수신자가 놓치는 프레임은 허용하고, UI·Monitor는 `truth/state` 프레임 번호의 공백으로 누락 수를 표시한다.
  - 버스 QoS(DEC-043): `open_bus`의 Zenoh 백엔드는 모든 키를 우선순위 DATA·비express로 보내고, `sim/clock/**`와 `swarm/**`는 혼잡 제어 BLOCK, 그 밖은 DROP으로 보낸다. 참여자는 이 키들을 `open_bus`가 아닌 별도 세션이나 다른 QoS로 발행하지 않는다.
  - 입력 검증(DEC-038): 시나리오·`SimCommand`·임무·매개변수의 비유한 값과 범위 밖 값은 거부한다. 지원하지 않는 DoF 시나리오는 적재를 거부하고 Core는 종료하지 않는다. `assignees`가 비면 임무를 거부한다.
  - 참여자는 받은 시나리오의 `name`이 이전과 다르면 다시 적재하고 준비 신호를 다시 보낸다. 같으면 무시한다.
- 기체별 매개변수 (DEC-035)
  - 계층: 기체(airframe)·제어·유도·행위·결정 (`ParamLayer`). 소유자: 동역학(Core)·FA·MA (`ParamOwner`). 계층은 표시용이고 소유자가 적용 주체다.
  - 값 결정 순서: 소유자 기본값 → airframe 표(동역학만) → 시나리오(`EntitySpec.dynamics_params`, `AutonomySpec.fa_params`, `ma_params`) → 실행 중 `SimCommand.set_params`
  - 선언하지 않은 이름, 타입·범위·허용 목록(`choices`) 위반, 실행 중 `runtime`=false 항목은 적용하지 않고 `EntityParams.rejected`에 사유를 적는다. 조용히 무시하지 않는다.
  - 소유자는 적재 직후, 변경 직후, 그리고 적재 상태에서 1초(벽시계)마다 `sim/param/<entity>/<owner>`에 `EntityParams`를 발행한다.
  - `set_params`는 다음 프레임 시작에 적용한다. Agent 런타임은 `sim/ctrl/cmd`를 구독해 자기 기체·소유자 것만 처리한다. 플러그인에는 `on_params`로만 알리고 `sim/ctrl/`은 노출하지 않는다 (DEC-014).
- 지도 임무 명령 (DEC-033)
  - 선회 대기: `HoldTask`(center·radius_m·duration_s·direction). 지점 타격: `StrikeTask.aim_point`(엔티티를 지정하면 `target_id`). 지점 정찰: `SearchAreaTask`(원 영역).
  - 항로: `RouteTask`. 항로점마다 고도(`position.alt_m`)·속력·행위(`LoiterAction`, `ReconAction`)를 둔다. 같은 `task_id`로 다시 보내면 항로 전체를 바꾼다.
  - 레이스트랙 선회 대기: `HoldTask.racetrack` 또는 `LoiterAction.racetrack`(직선 길이·축 방향). 중심은 두 원 중심의 중점이다. MA는 VI `CurveCommand.racetrack`으로 FA에 넘긴다. 유도 방식은 FA 매개변수 `racetrack_guidance`(`dubins` 기본, `vector_field`)로 고른다 (DEC-034).
  - 지원하지 않는 작업을 받은 MA는 `TaskStatus` REJECTED로 답한다.
- 임무장비 상태 보고 (DEC-051, DEC-088, DEC-119, DEC-124)
  - Agent 런타임은 자기 기체의 `onboard/<id>/{SensorActivity,JammerActivity,StrikeActivity,WeaponEngagementZone,StoreLoadout}`를 받아 값이 바뀔 때와 1 Hz(모의 시간)로 GCS에 `swarm/<id>/tx/ms/<Msg>`로 보낸다. MA 플러그인 구현과 무관하다.
  - 변화 보고는 (메시지, payload_id)별 최대 빈도를 둔다. 기본 10 Hz이고 Agent 런타임 설정(CLI `--activity-max-hz`)으로 바꾼다. 제한으로 미룬 변화는 다음 허용 시점에 최신 값으로 보낸다. 1 Hz 전체 보고는 제한과 별개다 (DEC-056).
  - `StrikeActivity`는 키를 (메시지, payload_id, weapon_entity)로 한다. 무장마다 상태를 따로 두므로 같은 스테이션의 다른 무장 변화가 서로 덮지 않는다. `weapon_entity`가 비어 있는 보고(발사 전 REJECTED 등)는 (메시지, payload_id, "") 키를 쓴다. 비행 중 유도 객체는 `time_to_impact_s`를 1 Hz로 보고한다(DEC-124). 종료 상태(IMPACT, MISSED, REJECTED)를 한 번 보낸 무장 키는 1 Hz 전체 보고에서 뺀다 (DEC-063).
  - IMPACT는 유도 객체의 도달(근접 신관·지면 교차)만 뜻한다. 파괴 효과는 `truth/event/kill`로 판단한다. 비행 중 목표 엔티티가 사라진 경우도 IMPACT로 끝날 수 있다 (DEC-067).
  - Datalink를 거치므로 GCS 링크가 끊기면 지상 표시에도 반영된다. UI는 `swarm/<gcs>/rx/ms/<Msg>`만 읽고 `onboard/**`를 구독하지 않는다.
- 기체 VI 상태 보고 (DEC-071)
  - Agent 런타임은 자기 기체의 VI 상태를 GCS에 `swarm/<id>/tx/vi/<Msg>`로 보낸다. MA 플러그인 구현과 무관하다.
  - `NavigationReport`는 모의 시간 기준 주기로 보낸다. 기본 1 Hz이고 Agent 런타임 CLI `--vi-report-hz`로 바꾼다(0이면 끈다).
  - `SystemStatus`(Core가 `onboard/<id>/SystemStatus`로 바뀔 때와 1 Hz로 발행하되 1 Hz 주기 발행은 50프레임에 분산, DEC-073, DEC-136)·`FlightCommandStatus`는 값이 바뀔 때 보내고, `FlightCapability`는 시작할 때 한 번 보낸다. 변화 보고의 최대 빈도는 `--activity-max-hz`를 따른다(DEC-056).
  - Datalink를 거치므로 GCS 링크 상태가 반영된다. UI·Gateway는 `swarm/<gcs>/rx/vi/<Msg>`만 읽는다.
  - 링크 복구 재보고 (DEC-089, DEC-101): GCS 링크 상실 판정 뒤 복구로 판정하면 변화 보고 상태(`SystemStatus`, `StoreLoadout`, `*Activity`, `FlightCapability`)와 현재 `FlightCommandStatus`, 진행 중인 작업의 `TaskStatus`를 한 번 다시 보낸다.
- GCS Heartbeat와 링크 상실 행동 (DEC-078, DEC-136)
  - Datalink가 GCS마다 자기가 통제하는 기체(`controlling_gcs`, 비면 ID순 첫 GCS)로 `GcsHeartbeat`를 모의 시간 기준 주기로 발생시킨다. 기본 1 Hz이고 CLI `--heartbeat-hz`로 바꾼다(0이면 끈다). 1 Hz 주기 발행은 기체별로 50프레임에 분산해 한 프레임에 몰지 않는다(DEC-136, DEC-084 패턴).
  - Heartbeat는 일반 tx와 같은 링크 판정(생존·고장·재밍·거리·가시선·손실·지연)을 거쳐 `swarm/<uav>/rx/c2/GcsHeartbeat`로 전달되고 `link/outcome`을 남긴다. `swarm/<gcs>/tx/**`에는 발행하지 않으므로 lockstep 송신 개수 장벽(DEC-044)의 대상이 아니다.
  - MA는 C2 포트로 받은 Heartbeat로만 링크 상실을 판단한다 (DEC-013). 첫 Heartbeat를 받은 뒤부터 감시하고, 마지막 수신 후 MA 변수 `lost_link_timeout_s`(기본 5 s, 모의 시간)가 지나면 상실로 판단한다.
  - 정책은 `TaskCommand.lost_link_policy`로 작업마다 정하고, `UNSPECIFIED`면 MA 변수 `lost_link_policy`(기본 `hold_until_command`)를 따른다. 사용자 MA 플러그인은 자기 행동을 정의할 수 있다.
  - 기본 MA의 복구는 Heartbeat 재수신 뒤 MA 변수 `lost_link_recover_hold_s`(기본 5 s, 모의 시간) 동안 Heartbeat 간격이 MA 변수 `lost_link_recover_gap_s`(기본 2 s) 이하로 이어져야 확정한다. 확정 전에는 상실 행동을 유지한다 (DEC-101, DEC-105). 런타임 재보고(DEC-101)는 Heartbeat 재수신 직후 나가므로 MA 확정보다 먼저일 수 있다.
- 재밍 구역 (DEC-049, DEC-052)
  - 엔티티당 재머는 1개다. 2개 이상 탑재한 시나리오는 적재를 거부한다. `JamZoneEvent.owner`는 엔티티 ID다.
  - Core는 활성 구역을 바뀔 때와 1 s(모의 시간)마다 `truth/event/jam_zone`에 다시 발행한다. 수신 측은 owner 기준으로 멱등 처리한다(같은 owner면 덮어씀, 비활성이면 제거).
- 데이터링크 판정
  - 순서: 같은 (송신, 수신, 인터페이스) 링크 안에서는 송신 순서대로 전달한다. rx 시각은 같은 링크 직전 rx 시각보다 앞서지 않는다. lockstep·realtime 모두 적용한다 (DEC-102).
  - 재밍: 수신 엔티티가 재밍 영역(`JamZoneEvent.area`) 안이면 그 메시지는 JAMMED로 손실된다. 단, 그 영역의 `JamZoneEvent.owner`가 수신 엔티티 자신이면 면제한다(DEC-107). 송신자 위치는 보지 않는다(DEC-055). `link/state`도 같은 면제 규칙으로 양쪽 중 하나라도 영역 안이면 jammed다 (DEC-028, DEC-030, DEC-107).
  - 브로드캐스트(`dst` 비움): 같은 편 무전기 엔티티 전원이 수신 대상이다. 닿지 않는 수신자마다 사유를 담은 `LinkOutcome`을 낸다 (DEC-032).
  - 링크 프로파일: `EntitySpec.link_profile`이 내장 프로파일 또는 시나리오 `link_profiles`의 이름을 참조한다. 시나리오 항목은 `base`(비우면 같은 이름의 내장, 없으면 `default`)를 복사한 뒤 값이 있는 필드만 덮어쓴다 (DEC-029).
- 모기 발사 독립 FPV 예약 슬롯 (DEC-138)
  - 모기의 `PayloadSpec(type="fpv")`에 `deployed_autonomy`가 설정되면 시나리오 변환기(WP7)가 `count`만큼 예약 슬롯 `EntitySpec`(`id = "wpn-<carrier>-01..NN"`, `kind = ENTITY_KIND_FPV`, `stowed = true`, `carrier_entity`, `carrier_payload_id`)을 `Scenario.entities`에 결정론적으로 구체화한다. `deployed_autonomy`가 비어 있으면 기존 fire-and-forget 유도 무장(WP8)으로 동작한다.
  - `deployed_dynamics` 생략 시 `DYNAMICS_KIND_DOF3`, `deployed_airframe` 생략 시 `"skywalker_x8"`, `deployed_link_profile` 생략 시 `"fpv_default"`를 기본값으로 적용한다. `deployed_*` 필드는 `type == "fpv"`에만 허용되며 중첩 `deployed_payloads` 안에는 다시 `deployed_*`를 둘 수 없다. 예약 ID 길이는 32자 이하이며 기존 엔티티 ID와 충돌하지 않아야 한다(DEC-050).
  - 시작 시 `stowed=true` 슬롯은 Core·Datalink·Agent 모두 비활성(`alive=false`) 대기 상태로 시작해 기체별 구독(DEC-100)과 lockstep 장벽(DEC-037·DEC-044)을 사전 고정한다. 발사 시 Core가 모기의 위치·속도·자세를 상속해 슬롯을 활성화(`LaunchEvent`·`SpawnEvent`)하고, 발사 명령의 표적·조준점이 있으면 `onboard/<fpv>/MissionPlan`으로 초기 임무를 전달한다(DEC-013 준수).
- 임무 계획 변경 요청/상태 (DEC-130(2), OPN-087)
  - `PlanModificationRequest`(`MA_PlanModificationRequest`)는 양방향 MP 메시지다. 기체 MA 자율 재계획(`AUTO_RETARGET`, `LOST_LINK`)은 `swarm/<uav>/tx/mp/PlanModificationRequest` → Datalink → `swarm/<gcs>/rx/mp/PlanModificationRequest` → Gateway로 흐르고, 외부 C2/운용자(`OPERATOR`) 요청은 `swarm/<gcs>/tx/mp/PlanModificationRequest` → Datalink → `swarm/<uav>/rx/mp/PlanModificationRequest`로 기체에 전달된다.
  - 기체는 수신한 `PlanModificationRequest`의 `cancelled_task_ids` 취소 및 `added_tasks` 적용 결과를 `PlanModificationStatus`(`MA_PlanModificationRequestStatus`, `swarm/<uav>/tx/mp/PlanModificationStatus` → `swarm/<gcs>/rx/mp/PlanModificationStatus`)로 회신한다. ActionRequest-2 터미널 불변식(DEC-130)을 적용한다.

### 3.4 버스 열기 (DEC-026, DEC-142)

- 프로세스는 버스 구현을 직접 만들지 않고 `open_bus(BusConfig)`로 연다.
  - C++: `swarm/bus/open_bus.hpp` (타깃 `swarm_bus`). Zenoh가 빌드에 없으면 memory만 되며, Cyclone DDS는 `-DSWARM_BUS_WITH_DDS=ON` 빌드 시 `dds_available() == true`로 활성화된다(`DEC-142`).
  - Python: `swarm_api.open_bus(BusConfig(...))`, `swarm_api.open_l1_bus(sim_bus, l1_config)`. Zenoh는 `swarm-api[zenoh]`(eclipse-zenoh 1.10), 선택 Cyclone DDS는 `swarm-api[dds]`(`cyclonedds>=0.10.5,<0.11`, C++ 0.10.x 와이어 호환, `dds_available()`).
- `BusConfig`:
  - 공통/Zenoh: `backend`(`zenoh | dds | memory`, 비우면 Zenoh가 있으면 `zenoh`, 없으면 `memory`), `zenoh_config_file`, `zenoh_mode`, `connect`, `listen`, `multicast_scouting`
  - 선택 Cyclone DDS(`DEC-142`, A-GRA MA L1 경계 전용): `dds_domain`(기본 `0`), `dds_config_file`, `dds_peers`, `dds_partition_prefix`(기본 `"swarm"`), `dds_wire_format`(`"swarm"` | `"cal"`, 기본 `"swarm"`), `dds_reliable_all`(기본 `false`; `lockstep` 시 `true`)
- **Silent fallback 금지 (`DEC-142`)**: `dds` 백엔드를 명시적으로 요청했으나 `SWARM_BUS_WITH_DDS=OFF`(C++)이거나 `cyclonedds`가 미설치(Python)이면 Zenoh·memory로 조용히 폴백하지 않고 빌드/설치 안내와 함께 예외(`std::invalid_argument` / `ValueError`)를 발생시킨다.
- **듀얼 버스 헬퍼 (`open_l1_bus`)**: Python `open_l1_bus(sim_bus, l1_config)`는 `l1_config`가 없거나 `backend`가 비어 있으면 기존 `sim_bus`를 그대로 반환하고, 명시적 `l1_config`가 있으면 별도 버스를 연다. `serve()`/`get()` 조회는 Zenoh 제어 평면(`sim/ctrl/**`) 전용이며 DDS 백엔드는 예외(`std::logic_error` / `NotImplementedError`)를 발생시킨다.
- 구독 콜백 순서 (DEC-083)
  - C++ 버스의 구독 콜백은 수신 스레드에서 바로 불려 같은 링크로 온 메시지는 구독이 달라도 도착 순서대로 처리된다.
  - Python `Bus.subscribe`는 기본값에서 구독마다 다른 스레드로 콜백을 부르므로 구독 간 순서를 보장하지 않는다. `ordered=True`로 연 구독끼리는 수신 스레드 하나에서 도착 순서대로 불린다(Python `DdsBus`는 GIL 교착 방지를 위해 단일 `WaitSet` 스레드에서 순차 호출).
  - lockstep 틱과 그 프레임 입력의 순서에 의존하는 참여자(Agent 런타임)는 관련 구독을 모두 `ordered=True`로 연다. 콜백이 수신을 막으므로 큐에 넣기만 한다. Bridge·Gateway처럼 순서 의존이 없는 프로세스는 기본값을 쓴다.
- 실행 파일의 명령행 옵션은 같은 이름을 쓴다: `--bus`, `--zenoh-config`, `--zenoh-mode`, `--connect`, `--listen`, `--no-multicast`, `--dds-domain`, `--dds-config`, `--dds-peer`, `--dds-format`, `--dds-reliable-all` (`parse_bus_arg`, `kBusUsage`)

### 3.5 브라우저 연동 (DEC-027)

```mermaid
flowchart LR
    UI["GCS/UI · Traffic Monitor<br/>(브라우저)"] <-- "WebSocket<br/>바이너리 프레임: 키 + protobuf" --> BR["WebSocket 브리지<br/>bridge/ (Python)"]
    BR <-- "open_bus (Zenoh)" --> BUS["Zenoh 버스"]
```

- 브라우저는 Zenoh에 직접 붙지 않는다. 모든 송수신은 브리지를 거친다.
- 브리지가 하는 일:
  - 구독: 클라이언트가 키 표현식과 최대 전송 주기를 지정한다. 브리지가 클라이언트별로 다운샘플한다 (DEC-006).
  - 발행: 허용한 키만 받는다. 기본 허용은 `sim/ctrl/cmd`와 그 UI가 맡은 GCS의 `swarm/<gcs>/tx/**`
  - 역할별 권한(DEC-020, P6 이후)은 브리지에 붙인다.
- 구현은 WP5가 `bridge/`에서 한다. 프로토콜은 아래와 같다 (WP5·WP6 공통).

#### 브리지 프로토콜 v1 / v2 (`OPN-033`, 하위 호환 협상)

- 접속: `ws://<host>:<port>/bus[?proto=<1|2>&role=<role>&operator=<id>&gcs=<gcs>]` (기본 포트 8765). 한 연결이 한 클라이언트다. 쿼리 파라미터는 초기 힌트이며 `hello` 명시 필드가 우선한다.
- 협상: 클라이언트가 `?proto=2` 또는 `hello.protocol = 2`를 요청하면 서버는 `welcome.protocol = 2`로 응답하고 v2 바이너리 프레임을 사용한다. 생략하거나 `1`을 요청하는 구클라이언트는 `welcome.protocol = 1`과 v1 프레임을 그대로 유지한다(`protocol > 2`는 `2`로 다운협상, `protocol < 1`은 `bad_request`).
- 텍스트 프레임(JSON)은 제어·조회, 바이너리 프레임은 버스 메시지다.

| 방향 | 텍스트 프레임 | 의미 |
|---|---|---|
| C → S | `{"op":"hello","protocol":2,"client":"ui-01","role":"operator","gcs":"gcs-01","operator":"op-1"}` | 첫 메시지. `protocol`(선택, 기본 1 또는 URL `?proto=`). `role`: `admin`(`control` 별칭 정규화) / `operator` / `approver` / `observer`. `gcs`가 비어 있으면 강제 `observer` (DEC-020). `operator` 생략 시 `client` 사용 |
| S → C | `{"op":"welcome","protocol":2,"contract":"0.32.0","role":"operator","operator":"op-1","gcs":"gcs-01","permissions":[...]}` | 접속 승인. `protocol`은 협상된 버전(1 또는 2), `contract`는 `CONTRACT_VERSION`, `permissions`는 역할별 권한 토큰 목록 (`docs/10_architecture/63_ui_rbac_design.md`) |
| C → S | `{"op":"sub","id":1,"key":"truth/**","max_hz":10}` | 구독. `max_hz` 0이면 제한 없음. 같은 키는 주기 안에서 마지막 메시지만 보낸다 |
| S → C | `{"op":"sub_ack","id":1,"sub_id":1,"key":"truth/**","wildcard":true}` | (v2 전용) `sub` 수락 시 16-bit `sub_id`(`1..65535`) 할당 통지 |
| S → C | `{"op":"topic_def","topic_id":1,"key":"truth/state","encoding":"application/protobuf;swarm.v1.TruthFrame"}` | (v2 전용) 와일드카드 구독에서 새 `(key, encoding)` 최초 등장 시 1회 선행 등록 |
| C → S | `{"op":"unsub","id":1}` | 구독 해제 |
| C → S | `{"op":"get","id":"req-1","key":"sim/ctrl/scenario","timeout_ms":2000}` | 버스 조회 프록시 (`type:"get"` 호환, DEC-109·DEC-141). 허용 키(`GET_ALLOWED_KEYS`): `sim/ctrl/scenario`, `sim/ctrl/agent_state`만 허용(`truth/**`·와일드카드 `forbidden`). `timeout_ms`는 `100..10000` 클램프 |
| S → C | `{"op":"get_reply","type":"get_reply","id":"req-1","key":"...","ok":true,"samples":[{"key":"...","encoding":"...","payload_b64":"..."}]}` | 조회 응답. 응답자가 없으면 `ok:true, samples:[]`, 실패 시 `ok:false, error:"..."` |
| C → S | `{"op":"status"}` | 현재 유효 역할·권한·운용자 ID·발행/거부/드롭 카운터 조회 |
| S → C | `{"op":"error","type":"error","code":"forbidden","role":"observer","key":"...","msg":"..."}` | 오류. `code`: `bad_request`, `forbidden`, `unsupported` (`op`·`type` 동시 제공) |

- 바이너리 프레임 형식 v1 (양방향 같음, 정수는 little-endian):

| 필드 | 형식 |
|---|---|
| 키 길이 | uint16 |
| 키 | UTF-8 |
| 인코딩 길이 | uint16 |
| 인코딩 | UTF-8 (`application/protobuf;<전체 메시지 이름>`) |
| 페이로드 | 나머지 바이트 (protobuf) |

- 바이너리 프레임 형식 v2 (정수는 **big-endian**, 기본 4 B 고정 헤더, `docs/10_architecture/65_p4_distributed_design.md` §3.2):
  - 고정 헤더(4 B): `ver (1B, =2)` | `sub_id (2B BE, 0=발행, 1..65535=구독)` | `flags (1B)`
  - `flags` 비트: `0x01 HAS_KEY`(`klen(2B BE)+key+elen(2B BE)+encoding` 부착, 클라이언트→서버 발행 또는 폴백), `0x02 HAS_TOPIC_ID`(`topic_id(2B BE)` 부착, 와일드카드 구독 인턴 모드), `0x04 COMPRESSED`(`deflate-raw`), `0x08 DROPPED_BEFORE`(직전 큐 드롭 발생), `0x10 AGGREGATED`(`link/stats/aggregate` 등 집계 메시지).
  - 단일 고정 키 구독(예: `truth/state`, `link/stats/aggregate`): 최초 1회 `topic_def` 없이도 `sub_ack`로 키가 확정되거나 `HAS_TOPIC_ID` 6 B / `flags=0x00` 4 B로 전송한다. (구체 인코딩 규칙은 `bridge/src/swarm_bridge/frame.py` 및 `docs/10_architecture/65_p4_distributed_design.md` §3.2를 따른다.)

- 역할별 권한 토큰 및 발행 강제 (`DEC-020`, `docs/10_architecture/63_ui_rbac_design.md`):
  - `admin` (`control` 정규화): `["sim_load","sim_fault","sim_run","set_params","c2_task","c2_approval","mp_plan","bus_get"]`. `sim/ctrl/cmd` 전체 및 `swarm/<gcs>/tx/**` 허용.
  - `operator`: `["sim_run","set_params","c2_task","mp_plan","bus_get"]`. `sim/ctrl/cmd` 중 `start`/`pause`/`resume`/`step`/`set_rate`/`set_params`(`load`/`fault`/`reset`/`shutdown` 차단), `swarm/<gcs>/tx/c2/{TaskCommand,FormationCommand,GroupAssignment}`, `swarm/<gcs>/tx/mp/**` 허용 (`ApprovalResponse` 차단).
  - `approver`: `["c2_approval","bus_get"]`. `swarm/<gcs>/tx/c2/ApprovalResponse`만 허용.
  - `observer`: `["bus_get"]`. 모든 발행 차단.
  - 권한 밖 발행 시 버스에 내보내지 않고 연결을 유지한 채 `forbidden` 오류를 회신한다.
- 구독 허용: 모든 키.

## 4. Protobuf 스키마

- 패키지: `swarm.v1`. 호환을 깨는 변경은 `swarm.v2`로 한다.
- 각 메시지에 커스텀 옵션으로 A-GRA 매핑을 단다 (`options.proto`).
  - `uci_name`: 공개 XSD의 UCI 메시지명
  - `uci_also`: 추가 대응 UCI 메시지명 목록 (DEC-072)
  - `mapping`: `STD`(외부로 내보냄) / `EXT`(확장, 외부 비공개) / `SIM`(내부 전용)
  - `l1`: L1 인터페이스
- Gateway(WP9)는 디스크립터에서 이 옵션을 읽어 매핑 표를 만든다. 등록부 §5 매핑 표와 어긋나면 proto가 기준이다.

| 파일 | 내용 | 매핑 |
|---|---|---|
| `common.proto` | Header, 좌표, 영역, CommandState | - |
| `entity.proto` | EntityKind, Side, DynamicsKind, KinematicState(`acceleration_ned_mps2`, DEC-134), EntityState, EntitySpec(`dynamics_params`), ParamLayer, ParamSpec | - |
| `vi.proto` | FlightCommand(HSA/Waypoint/Curve), FlightCommandStatus, FlightCapability, NavigationReport, SystemStatus (STD) / NavigationBatch (SIM) | STD/SIM |
| `c2.proto` | TaskCommand, TaskStatus, GroupAssignment(`MA_PackageManagementCommand`), GroupAssignmentStatus(DEC-118), SystemNotification(DEC-122), ApprovalRequest, ApprovalResponse (STD, DEC-075) / FormationCommand, TaskCommand.route(RouteTask), GcsHeartbeat, TaskCommand.lost_link_policy (EXT) | STD/EXT |
| `p2p.proto` | PeerStatus, LeaderUpdate, RaftVoteRequest, RaftVoteResponse, RaftAppendEntries(DEC-115), TrackShare (STD) / PeerAlgorithmMessage (EXT) | STD/EXT |
| `ms.proto` | Sensor/Jammer/Strike Command·Activity(`time_to_impact_s`, DEC-124), WeaponEngagementZone(DEC-119), StoreLoadout (STD) / Detection (EXT) | STD/EXT |
| `mp.proto` | MissionPlan, RoutePlan, EngagementCriteria, PlanModificationRequest, PlanModificationStatus (DEC-130) | STD |
| `fa.proto` | ControlOutput (Kinematic/Attitude/Actuator), ControlBatch, ExternalState (DEC-145) | SIM |
| `link.proto` | LinkEnvelope, LinkOutcome, LinkState, LinkProfile, EntityLinkStats, PairLinkStats, LinkStatsAggregate (OPN-034) | SIM |
| `sim.proto` | SimCommand(`set_params`), SimStatus(`replay`, `waiting_participants`), ClockTick, FrameDone, Scenario(MapSpec, RunSpec, link_profiles), ParamOwner, EntityParams | SIM |
| `truth.proto` | TruthFrame, TruthEvent(JamZoneEvent.area) | SIM |

- 시나리오: `LoadScenario.scenario`(`Scenario`)로 보낸다. `scenario_json`은 폐기 예정이다 (DEC-024). `Scenario`의 필드 구성은 `scenario/` JSON Schema와 같고, 변환은 `swarm_scenario.to_proto` / `from_proto`가 한다. `swarm_core --scenario`에 줄 파일은 `swarm-scenario export`로 만든다.

- 코드 생성
  - C++: CMake `protobuf_generate` (`proto/CMakeLists.txt`, 타깃 `swarm_proto`)
  - Python: `scripts/gen_proto.py` → `api/python/src/swarm/v1/`
  - TypeScript: protobuf-es(`@bufbuild/protobuf`). WP5가 `ui/`에 설정한다.

## 5. 플러그인 API

```mermaid
flowchart TB
    subgraph RT["Agent 런타임 (WP3)"]
        P["L1 포트 구현<br/>C2 · VI · MS · MP · P2P · MD"]
    end
    MA["MA 플러그인<br/>MissionAutonomy (기체별)<br/>BatchMissionAutonomy (군집 일괄)"]
    FA["FA 플러그인<br/>FlightAutonomy"]
    MA -- "ctx.ports" --> P
    P -- "FlightCommand" --> FA
    FA -- "ControlOutput" --> CORE["Sim Core / 동역학"]
```

- MA
  - 기체별: `on_init(ctx)`, `on_step(ctx)`, `on_shutdown(ctx)`
  - 군집 일괄: `on_step_batch(ctxs, nav)`. `nav`는 NumPy 배열 묶음이다. 기체마다 `ctxs[i].ports`로만 송수신한다 (DEC-008).
  - 난수는 `ctx.rng`만 쓴다 (lockstep 결정론).
  - 공개 도구: 좌표 변환 `swarm_api.geo`, 경로 추종 `swarm_api.racetrack`. 플러그인은 `swarm_agent` 내부 모듈을 import하지 않는다 (DEC-104).
- FA: `on_init` → `FlightCapability`, `on_command(FlightCommand)` → 수락/거부, `step(nav, dt)` → `ControlOutput`
- 등록
  - Python: entry point 그룹 `swarm.ma`, `swarm.fa`
  - C++: 공유 라이브러리가 `swarm_plugin_abi`, `swarm_create_ma`, `swarm_create_fa`를 내보낸다. ABI 버전은 `kPluginAbiVersion`이다.
- 시나리오는 `AutonomySpec.ma_plugin`, `fa_plugin`에 등록명을 적는다.
- 매개변수 (DEC-035)
  - Python 플러그인은 클래스 속성 `PARAMS: Sequence[ParamDef]`(이름·기본값·계층·단위·범위·설명·`runtime`)로 선언한다. 런타임은 `resolve_params`로 값을 정해 `ctx.params`(FA는 `on_init`의 `params`)로 넘기고, 실행 중 변경은 `on_params`로 알린다.
  - 동역학 모델은 `DynamicsModel::param_descs()`, `get_param`, `set_param`으로 내보낸다. 매개변수가 없는 모델은 빈 목록이다.

## 6. Core ⇄ 동역학 (`dynamics.hpp`)

- `DynamicsModel`: `derivatives(t, x, u, env, dxdt)`, `map_control(ControlOutput, u)`, `to_kinematic(x, env, out)` / `from_kinematic(in, x)`
  - 상태의 속도는 대기 속도다. `to_kinematic`은 바람(`env.wind_ned_mps`)을 더한 대지 속도(`vel_ned_mps`)와 관성 가속도(`acc_ned_mps2`, DEC-134)를 내고, 중력은 `env.gravity_mps2`를 쓴다 (DEC-023).
  - `from_kinematic`은 입력 속도를 대기 속도로 해석한다(초기 상태 설정용).
- `Integrator::step(model, t0, dt, x, u, env, event)`: 프레임 한 칸을 적분한다. RK45는 프레임 안에서 가변 스텝을 쓴다.
- `EventFn`: 영점 교차 함수(예: 고도 − DEM 고도). 적분기는 교차 시점을 이분법으로 찾아 그 시점에서 멈춘다 (DEC-005).
- `Terrain::elevation_m(lat, lon)`: DEM 조회. 구현은 WP2가 맡는다.
- DEM 파일 형식 (DEC-053): int16 리틀엔디언 원시 격자와 JSON 머리글 한 쌍이다. `RawDemLoader`가 읽는다.
  - 머리글 필수 키: `format="swarm-dem-grid"`, `version=1`, `data_file`(머리글 기준 상대 경로), `sample_type="int16"`, `byte_order="little"`, `row_order="south_to_north"`, `rows`, `cols`(≥2), `lat0_deg`, `lon0_deg`(0행 0열 노드), `dlat_deg`, `dlon_deg`(>0), `units="m"`.
  - 선택 키: `nodata`(정수). 그 노드는 0 m로 채운다. 그 밖의 키는 무시한다.
  - 자료 파일 크기는 rows×cols×2 B다. 노드 (r, c)는 (lat0 + r·dlat, lon0 + c·dlon)에 있고 고도는 쌍선형 보간한다. 격자 밖은 0 m다.
  - 기본 자료: Copernicus GLO-90, 33–43°N, 124–131°E, 3″ 간격, 12001×8401.
  - 지면 충돌과 Payload 가시선은 같은 지형을 쓴다.

## 7. 빌드 환경과 시험 (DEC-022)

### 7.1 지원 툴체인

| 프리셋 | 환경 | C++ 의존성 | 셸 |
|---|---|---|---|
| `msvc-debug`, `msvc-release` | Windows, MSVC | vcpkg 매니페스트(`vcpkg.json`), `VCPKG_ROOT` 필요 | `vcvars64.bat`를 부른 cmd (x64 Native Tools) |
| `mingw-debug`, `mingw-release` | Windows, MSYS2 UCRT64 GCC | pacman 패키지 | MSYS2 UCRT64 |
| `linux-debug`, `linux-release` | Linux/WSL2, GCC | 배포판 패키지 | bash |
| `linux-vcpkg-debug` | Linux/WSL2, GCC | vcpkg | bash |

- 모든 프리셋은 Ninja 생성기를 쓴다.
- CMake는 의존성을 `find_package`로만 찾는다. 새 의존성을 추가하는 WP는 `vcpkg.json`과 아래 패키지 목록을 함께 갱신한다.
- `vcpkg.json`의 `builtin-baseline`은 vcpkg 저장소 커밋으로 라이브러리 버전을 고정한다. 모든 개발자·세션이 같은 버전을 쓰도록 WP0만 바꾼다.
- `vcvars64.bat`는 `VCPKG_ROOT`를 Visual Studio에 포함된 vcpkg로 덮어쓴다. baseline이 있으므로 어느 vcpkg를 써도 같은 버전을 받는다.
- `msvc-*` 프리셋은 오버레이 트리플렛 `triplets/x64-windows-cxx20.cmake`(`/std:c++20`)로 vcpkg 의존성을 C++20으로 빌드한다 (QA-007). protobuf의 ABI가 언어 모드에 따라 달라, 기본 트리플렛(`x64-windows`)의 DLL은 C++20 릴리스 링크에서 `GlobalEmptyString` 미해결 심볼 오류를 낸다. 기존 `build/msvc-*`가 있으면 지우고 다시 구성한다.
- vcpkg는 `build/msvc-*/vcpkg_installed` 아래에서 빌드한다. 저장소 경로가 길면 abseil 컴파일이 C1083으로 실패하므로, 그때는 구성 명령에 `-DVCPKG_INSTALL_OPTIONS=--x-buildtrees-root=C:/b/bt`를 추가해 빌드 트리를 짧은 경로에 둔다.

### 7.2 환경별 설치

MSVC + vcpkg:

```bash
winget install Microsoft.VisualStudio.2022.BuildTools --override "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
```

```bash
git clone https://github.com/microsoft/vcpkg C:\dev\vcpkg
```

```bash
C:\dev\vcpkg\bootstrap-vcpkg.bat
```

```bash
setx VCPKG_ROOT C:\dev\vcpkg
```

MSYS2 UCRT64 (MSYS2 설치 후 UCRT64 셸에서):

```bash
pacman -S --needed mingw-w64-ucrt-x86_64-toolchain mingw-w64-ucrt-x86_64-cmake mingw-w64-ucrt-x86_64-ninja mingw-w64-ucrt-x86_64-protobuf mingw-w64-ucrt-x86_64-eigen3
```

Ubuntu / WSL2 (기본 Linux LTS 기준: Ubuntu 26.04 LTS, Ubuntu 24.04 LTS 호환 유지):

```bash
sudo apt install build-essential cmake ninja-build libprotobuf-dev protobuf-compiler libeigen3-dev
```

MCAP (WP7 `logger/`):

- MSVC + vcpkg: `vcpkg.json`의 `mcap` 포트로 자동 설치된다.
- MSYS2·Ubuntu: 패키지가 없다. mcap 저장소의 C++ 헤더를 vcpkg 포트와 같은 2.2.0 태그로 받아 `-DMCAP_INCLUDE_DIR=<mcap>/cpp/mcap/include`로 넘긴다. 지정하지 않으면 경고를 내고 `logger/`를 건너뛴다.

```bash
git clone --depth 1 --branch releases/cpp/v2.2.0 https://github.com/foxglove/mcap <mcap>
```

Zenoh (zenoh-c + zenoh-cpp 1.10.2):

- vcpkg와 MSYS2·Ubuntu 배포판에 패키지가 없으므로 eclipse-zenoh 공식 릴리스의 standalone zip을 한 접두 경로에 풀고 `CMAKE_PREFIX_PATH`로 넘긴다.
- zenoh-cpp는 헤더 전용이다(`zenohcpp-1.10.2-standalone.zip`). zenoh-c는 환경별 zip을 받는다.
- Zenoh가 없으면 `bus/`는 memory 백엔드만 들어간 채로 빌드되고, Zenoh 시험은 빠진다.

| 환경 | zenoh-c zip | 접두 경로 예 |
|---|---|---|
| MSVC | `zenoh-c-1.10.2-x86_64-pc-windows-msvc-standalone.zip` | `C:\dev\zenoh` |
| MSYS2 UCRT64 | `zenoh-c-1.10.2-x86_64-pc-windows-gnu-standalone.zip` | `/ucrt64/opt/zenoh` |
| Ubuntu / WSL2 | `zenoh-c-1.10.2-x86_64-unknown-linux-gnu-standalone.zip` | `/opt/zenoh` |

MSVC (PowerShell):

```bash
curl.exe -LO https://github.com/eclipse-zenoh/zenoh-c/releases/download/1.10.2/zenoh-c-1.10.2-x86_64-pc-windows-msvc-standalone.zip
```

```bash
curl.exe -LO https://github.com/eclipse-zenoh/zenoh-cpp/releases/download/1.10.2/zenohcpp-1.10.2-standalone.zip
```

```bash
mkdir C:\dev\zenoh; tar -xf zenoh-c-1.10.2-x86_64-pc-windows-msvc-standalone.zip -C C:\dev\zenoh; tar -xf zenohcpp-1.10.2-standalone.zip -C C:\dev\zenoh
```

```bash
setx CMAKE_PREFIX_PATH C:\dev\zenoh
```

MSYS2 UCRT64 / Ubuntu (`<zip>`, `<prefix>`는 위 표):

```bash
curl -LO https://github.com/eclipse-zenoh/zenoh-c/releases/download/1.10.2/<zip>
```

```bash
curl -LO https://github.com/eclipse-zenoh/zenoh-cpp/releases/download/1.10.2/zenohcpp-1.10.2-standalone.zip
```

```bash
mkdir -p <prefix> && unzip -o <zip> -d <prefix> && unzip -o zenohcpp-1.10.2-standalone.zip -d <prefix>
```

Cyclone DDS (선택, `DEC-142`, 기본 `SWARM_BUS_WITH_DDS=OFF`):

- 기본 빌드와 기본 `uv sync`는 Cyclone DDS를 설치·링크하지 않는다. A-GRA MA L1 경계의 선택적 DDS 전송 백엔드를 활성화할 때만 아래 절차로 켠다.
- **MSVC + vcpkg**: `vcpkg.json` 선택 feature `dds` 사용 (`-DVCPKG_MANIFEST_FEATURES=dds -DSWARM_BUS_WITH_DDS=ON`).
- **Ubuntu / WSL2 (기준: Ubuntu 26.04 LTS `cyclonedds-dev 0.10.5`, 24.04 LTS `0.10.4` 호환 유지)**: `sudo apt install cyclonedds-dev cyclonedds-tools` 후 `-DSWARM_BUS_WITH_DDS=ON`으로 구성.
- **Python**: `uv pip install -e "api/python[dds]"` (`api/python/pyproject.toml`의 `dds = ["cyclonedds>=0.10.5,<0.11"]`; Ubuntu multiarch에서 sdist 빌드 시 `CYCLONEDDS_HOME`에 `include -> /usr/include`, `bin -> /usr/bin`, `lib -> /usr/lib/$(dpkg-architecture -qDEB_HOST_MULTIARCH)` 접두 디렉터리를 지정한다. C++ Cyclone DDS `0.10.x`와 XTypes 와이어 호환을 위해 `<0.11` 상한을 유지한다).

```bash
export CMAKE_PREFIX_PATH=<prefix>
```

- Linux에서 빌드 트리 밖으로 옮긴 실행 파일은 `LD_LIBRARY_PATH=<prefix>/lib`로 실행한다. Windows는 빌드 후 `zenohc.dll`을 실행 파일 옆에 복사한다(`swarm_copy_runtime_dlls`, `bus/CMakeLists.txt`).

공통 (Python):

```bash
winget install astral-sh.uv
```

### 7.3 빌드와 시험

`<preset>` 자리에 7.1의 프리셋 이름(또는 `scripts/env_setup.py init --write-presets`가 생성한 `local-msvc-*` / `local-linux-*`)을 넣는다.

로컬 PC별 외부 의존성 경로(`VCPKG_ROOT`, `SWARM_ZENOH_PREFIX`, `SWARM_MCAP_PREFIX`, `SWARM_CYCLONEDDS_PREFIX`, `SWARM_BUILD_DIR` 등)는 저장소 루트 `swarm.env`(`swarm.env.example` 참고, `.gitignore`)와 `CMakeUserPresets.json`(`.gitignore`)으로 분리한다(`IMP-API-032`). 우선순위는 **OS 환경 변수 > `swarm.env` > 자동 탐지 기본값**이며, 자동 탐색·미발견 항목 질의 및 GUI 설정 창(`scripts/env_setup.py check|init|gui`) 절차는 [61_portable_setup.md](../10_architecture/61_portable_setup.md)에 있다.

```bash
cmake --preset <preset>
```

```bash
cmake --build --preset <preset>
```

```bash
ctest --preset <preset>
```

```bash
uv sync
```

- `uv sync`는 dev 그룹으로 워크스페이스 패키지 전체와 `eclipse-zenoh`를 설치한다. `uv run pytest`는 루트 `pyproject.toml`의 `testpaths`를 모두 돈다.

```bash
uv run python scripts/gen_proto.py
```

```bash
uv run pytest
```

#### 지형 DEM 받기와 적용 (DEC-053)

```bash
uv run scripts/fetch_dem.py
```

```bash
swarm_core --terrain-dem data/dem/korea_glo90.json
```

- 내려받은 파일은 `data/dem/`에 두고 저장소에 커밋하지 않는다(gitignore). `--terrain-dem`과 `--terrain-flat`을 함께 주면 DEM을 쓰고 경고를 남긴다(DEC-061). 공중 엔티티의 시작 고도가 DEM 지형보다 낮으면 적재 때 경고하고 시작 프레임에 kill(cause=ground)한다(DEC-060).

#### UI 지도 타일 (DEC-057, DEC-059)

```bash
uv run scripts/make_terrain_tiles.py
```

```bash
uv run scripts/make_s2_composite_tiles.py
```

- 지형 타일은 `data/dem/korea_glo90.json`에서 만들어 `data/tiles/terrain`(layer.json, 0~12레벨)에 둔다. 영상은 `data/tiles/imagery`에 둔다. UI 개발 서버는 저장소 루트 `data/`를 `/data`로 제공한다(`SWARM_DATA_DIR`로 바꿈).
- 영상은 AWS 공개 Sentinel-2 L2A 장면을 자체 합성해 만든다(DEC-059, 계정 불필요, 기본 최근 1년 가을 장면·20 m, 약 18 GB 수신). 합성 중간 파일은 `data/s2composite/`에 둔다. 출처 표기는 "Contains modified Copernicus Sentinel data [연도]"이며 `VITE_IMAGERY_CREDIT`로 바꾼다. 영상 타일이 없으면 UI는 내장 영상을 쓴다.

### 7.4 툴체인별 제약

- Python 확장 모듈(WP3의 pybind11/nanobind 바인딩)은 그 모듈을 불러올 Python과 같은 툴체인으로 빌드해야 한다.
  - MSVC: python.org 또는 uv가 받은 CPython
  - MSYS2: MSYS2의 `mingw-w64-ucrt-x86_64-python`. uv가 받은 CPython과는 섞지 않는다
- 바인딩이 없는 Python 코드(MA 플러그인, Gateway, 시나리오, 시험)는 툴체인과 관계없이 uv 환경에서 실행한다.
- Zenoh는 C++(zenoh-c/zenoh-cpp)와 Python(eclipse-zenoh)이 같은 1.10 버전을 쓴다. 받는 방법은 7.2에 있다.

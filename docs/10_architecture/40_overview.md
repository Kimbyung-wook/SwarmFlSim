# 프로젝트 개괄

- 바로 돌려 보려면 §6으로 간다. 구현 범위는 §2, 진행 상태는 §8에 있다.
- 기준: 계약 `0.31.0`, 로드맵 P0·P1·P2·P3·P5·P6 완료, P4 단일 호스트 `1.74×RT`·Docker 4컨테이너 `1.71×RT` 달성(실물 4대 PC 실측 대기), **P8 PX4/ArduPilot SITL 다기체 Mock PX4 SIH MAVLink v2 UDP 실스택 검증 완료(`DEC-145`)**(2026-12-31). 운용 시나리오 S1~S6 실스택 검증, UI 단독 100%(26/26), 12상태 Wind-Quaternion 5-DoF 다기종·M61A1 20mm·MAPPO, 무장 AAM/AGM/FPV·모기 발사 독립 FPV, 선택적 Cyclone DDS L1 백엔드(Win↔Linux 크로스 OS 분산 포함), UI 4종 RBAC·GUI 시나리오 편집기·`@swarm/shared`·브리지 프로토콜 v2(v1 하위 호환) 통합 완료.
- 설계 근거는 [제안 계획서](../00_core/00_proposal.md)와 [등록부](../00_core/02_registry.md), 계약은 [10_contracts.md](../00_core/10_contracts.md)가 기준이다.

## 1. 목적과 범위

SwarmFlSim은 군집·편대 알고리즘을 설계하고 검증하는 연구용 군집 무인항공기 시뮬레이터다.

- 기체 한 대의 하위 유도·제어(FA)부터 상위 행동 결정(MA)까지 계층별로 바꿔 끼울 수 있다. 연구자는 주로 MA 플러그인을 Python으로 쓴다.
- 기체 간·지상-기체 간 메시지는 모두 데이터링크 모의기를 거친다. 지연·손실·대역폭·재밍이 알고리즘에 그대로 영향을 준다.
- 기체 에이전트는 실제 상태(truth)를 볼 수 없다. 센서와 데이터링크로 받은 정보만 쓴다.
- A-GRA 구조(L1 포트)를 따른다. 외부 A-GRA 시스템과는 Gateway로 메시지를 주고받는다.

범위 밖: 게임 엔진 수준 3D 가시화, 실제 체계 제원, 확률 기반 센서 탐지, 고해상도 지형. 상세는 [제안서 §1.2](../00_core/00_proposal.md#12-범위-밖).

## 2. 현재 할 수 있는 것

표기: 구현 = 코드와 시험이 있다. 부분 = 일부만 있다. 미구현 = 아직 없다(괄호는 로드맵 단계).

| 영역 | 기능 | 상태 |
|---|---|---|
| 동역학 | 2-DoF(유니사이클), 3-DoF(질점 협조선회), 6-DoF(Aerosonde 강체, 공력·추진·ISA 대기밀도·트림·항법 가속도 `acceleration_ned_mps2`·구동기 지연, DEC-126·133·134), 바람 반영, 지면 충돌 | 구현 |
| 동역학 | 5-DoF 다기종(`f16`/`fa18`/`f15`/`red_degraded`, 12상태 Wind-Quaternion·2차 받음각·9g/7.5g/6g/AOA 리미터·대류권+성층권 ISA·`AttitudeCmd` A안, `IMP-DYN-014~015`, `TC-DYN-022~023`), 선택적 `energy_frac` 실소모(`--fuel-burn-rate`, `IMP-CORE-039`) 및 가우시안 `nav_noise` CLI(`--nav-noise-pos-m`/`--nav-noise-vel-mps`, `IMP-CORE-040`) | 구현 (`DEC-144`, [67_dof5_f16_design.md](67_dof5_f16_design.md)) |
| 동역학 | 적분기 RK45(프레임 안 가변 스텝)·RK4, 50–100 Hz 고정 프레임 | 구현 |
| 실행 | realtime / lockstep(시드 고정) / free-run, 일시정지·스텝·배속 | 구현. 같은 시드 lockstep은 truth, `LinkOutcome`, GCS 수신이 실행마다 같다. 외부 입력이 있는 Gateway 구성은 재현 대상이 아니다 |
| 실행 | 여러 PC 분산 실행, 수백 대 규모 | 부분 (P4 단일 호스트 Release 300기 `1.74×RT` + Docker 4컨테이너 300기 `1.71×RT` 달성, 실물 4대 PC 실측 대기). Win↔WSL2 2노드 분산(Zenoh `TC-QA-240`, `--l1-bus dds` `TC-QA-243`), 분산 런처 `scripts/run_distributed.py`·Docker `distributed-4node`(`TC-QA-245a`), 단일 호스트 `msvc-release` 300기(`TC-QA-245~246`: **`1.74×RT`**/`11.48 ms`, `p95=18.39 ms`, 결정성 `0.00e+00 deg`), **Docker 4컨테이너 `distributed-4node` 300기**(`qa/test_p4_docker4node.py`, `swarmflsim:ubuntu26.04` Linux `ctest` 104/104: **`1.71×RT`**/`11.67 ms`, `p95=15.91 ms`, 300/300 생존, `NaN=0`, Raw `link/outcome/**=0`, `FLAG_AGGREGATED=3/3`, `DROPPED_BEFORE=0`) 통과. **실물 4대 PC 멀티호스트 분산 300기 실측은 미수행** |
| 알고리즘 | 기본 MA 16종+(별칭 포함 20종+ 엔트리포인트: `hold`, `waypoint`, `formation`, `flocking`/`flocking_basic`, `approval_demo`, `bt_mission`, `fpv_terminal`, `coop_strike`, `cbba_strike`, `hybrid_flocking`, `olfati_flocking`, `acs_flocking`, **`bfm_rule`**, **`bfm_rl`**(PPO/TRPO/SAC/2:2·4:4 MAPPO `.npz`), **`bvr_aam_doctrine`**, **`fpv_swarm_doctrine`**, 예제 3종 포함), CBBA 분산 경매·ORCA/APF/CBF 충돌회피·Olfati-Saber·VFG 유도·Hybrid ACS+APF+VFG(`IMP-AGT-084~087`), 양방향 자율 재계획 `PlanModificationRequest`(`DEC-130`, `IMP-AGT-088~089`), 경량 BT·계층형 계획기(DEC-120), Raft 리더 자동 재선출(DEC-115), 론모어 탐색(DEC-116), COP 융합·자동 재지정(DEC-117), 패키지·그룹 관리(DEC-118), 3D WEZ·재접근 재발사·표적별 자동 무장(IMP-AGT-075), 모기 발사 독립 FPV 종말 돌입(`fpv_terminal`, DEC-138), 내장 FA(기본 HSA·Waypoint·선회·레이스트랙, 6-DoF `dof6_pid`/`dof6_3loop` 방식 B 게인 스케줄링 DEC-126·133, 5-DoF 다기종 **`dof5_f16`** `IMP-AGT-090`/`094`, PX4/ArduPilot SITL **`px4_sitl`/`ardupilot_sitl`** `IMP-AGT-095` `DEC-145`) | 구현 |
| 알고리즘 | 링크 상실 시 기체 행동: GCS Heartbeat 감시, 정책 3종(제자리 선회 후 명령 대기, 복구 시 재개, 계속), 선회 진입 시 `PlanModificationRequest(LOST_LINK)` 발행 | 구현 (DEC-078, DEC-130) |
| 공용 버스·배포 | 기본 Zenoh 공용 버스(`open_bus`) + A-GRA MA L1 선택적 Cyclone DDS 전송 백엔드(`--l1-bus dds`, `SwarmEnvelope`/`CalEnvelope`, Win↔Linux 크로스 OS 검증, DEC-142), 타 PC·OS 이식 설정(`scripts/env_setup.py`, `swarm.env`, `docs/10_architecture/61_portable_setup.md`), Ubuntu 26.04 LTS 멀티스테이지 Docker·Compose(`IMP-API-034`) | 구현 (DDS-Ready, DEC-142) |
| 데이터링크 | 거리·SNR, 가시선(평지 또는 `--terrain-dem` DEM), 버스트 손실, 지연·지터, 대역폭 큐(우선순위 큐·고장 지연), 재밍 구역(수신단 기준, 자기 재밍 면제), 링크 두절 고장, 1 Hz `GcsHeartbeat` 50프레임 분산(DEC-136), `stowed` FPV 예약 슬롯 휴면·활성화(DEC-138), `--l1-bus dds` 듀얼 버스 연동(IMP-LNK-034), 1 Hz 집계기 `link/stats/aggregate`(`--outcome-mode both\|aggregate\|auto`, Top-64 문제 쌍·`p50`/`p95`·온디맨드 드릴다운, `IMP-LNK-035`, `TC-LNK-043`), 선택적 P2P 멀티홉 중계(`--multihop-max-hops`, 기본 1, `IMP-LNK-036`, `TC-LNK-044`) | 구현 |
| 센서·재머·시뮬레이션 이벤트 | 카메라 탐지(FOV·거리·가시선), 재밍 구역, 유도 객체(AAM 단거리 `aam_short`·중거리 **`aam_bvr`** `IMP-PAY-015`/`TC-PAY-025` · AGM · FPV) 발사·ISA 항력·도달·잔여비행시간(`time_to_impact_s`) 판정, 동적 교전영역(`WeaponEngagementZone`, 락온 상한 정합, DEC-119), 모기 발사 독립 FPV 외부 탄두 근접신관·지면충돌 판정(DEC-138), **M61A1 20mm 기관포(`gun_20mm`/`m61a1`, 511발, WEZ 즉시·누적 피해, DEC-144, `IMP-PAY-014`, `TC-PAY-024`)** (WP8, Core 내장) | 구현 |
| 지형 | 평지, 한반도 DEM(Copernicus GLO-90) | 구현 |
| UI | 2D/2.5D/3D 지도, 클릭·드래그 선택, 임무 명령(이동·선회 대기·레이스트랙 앵커 A/B 드래그·정찰·항로·추적·재밍·공중/지상 타격 지정·잔량 표시), 다각형 교전 기준 그리기, 편대·그룹, 기체별 매개변수(신규 MA 4종 폴백·`DEC-136` 경고), 절차적 3D 고정익 항공기 모델(`billboard`/`gltf3d` 토글, 50대+ LOD), 짐벌·미사일 추적/1인칭 시점(REQ-UI-007), 발사체 `TTI` 라벨 및 `WEZ` 부채꼴 토글, UTC 표시·`SystemStatus` 배지, `@swarm/shared`(`ui/shared/`) 공용 패키지 통합(OPN-032) | 구현 (`IMP-UI-101`, `IMP-UI-104`) |
| UI | 시나리오 편집: GUI 시나리오 편집기(신규 MA 4종·5-DoF 다기종·`bfm_rule`/`bfm_rl` MAPPO·`gun_20mm`·원클릭 WVR 데모 프리셋·인라인 검증·지도 인터랙션 6종·`[편집]` 미리보기·JSON/Proto 왕복·브리지 경유 라이브 적용 `LoadScenario` 및 실행 중 역불러오기 `get sim/ctrl/scenario`) | 구현 (REQ-CFG-001, DEC-132, `IMP-UI-100`, `IMP-UI-103`, `IMP-UI-106`) |
| UI | 역할별 권한(RBAC): Bridge 서버 강제 + UI 패널 게이트 4종 역할(`admin`/`operator`/`approver`/`observer`, `control`→`admin` 정규화, `?gcs=` 공백 시 `observer` 강등) 및 Bridge `get` 조회 프록시(`sim/ctrl/scenario`, `sim/ctrl/agent_state`) | 구현 (DEC-020, DEC-109, DEC-141, `IMP-BRG-001~002`, `IMP-UI-102`) |
| Traffic Monitor | 엔티티별 트래픽 통계, 손실 사유, 시퀀스 타임라인, 메시지 해석 (실시간·재생), 브리지 v2 협상·`DROPPED_BEFORE` 경고, `LinkStatsAggregate`(`link/stats/aggregate`) 300기 히트맵·그룹 접기·40기 페이지네이션·온디맨드 드릴다운(`DEC-143`, `IMP-MON-031~033`) | 구현 |
| 기록·재생 | 전 채널 MCAP 기록(LZ4/ZSTD 압축 `--compression`), 배속·시간축 Seek 재생(`--start-s`/`--end-s`, `IMP-LOG-016`), `--l1-bus dds` 듀얼 버스 기록(`IMP-LOG-015`) | 구현 |
| A-GRA Gateway | 1단계: GCS가 받은 기체 상태(VI·C2·P2P·MS·MP)를 UCI 메시지로 LA-CAL에 발행(`PositionReport`·`MA_FlightCapabilityStatus`·`SubsystemStatus` `uci_also` 포함, DEC-072·141). 승인 요청(`MA_ApprovalRequest`), 리더 변경(`MA_LeaderUpdateRequest`), Raft 투표/로그(`MA_Raft*`, DEC-115), 탐지 공유(`MA_Entity`), 적재 구성(`StoreLoadoutConfiguration`), 교전영역(`MA_WEZ`, DEC-119), 운용 알림(`MA_SystemNotification`, DEC-122), 유도 객체 `MunitionInFlight`(DEC-129), 패키지 상태(`MA_PackageManagementCommandStatus`, DEC-118), 기체 측 DMS(`MA_TxDataPayloadCommand`, DEC-141), 외부 입력 거부 오류 보고(`MA_CommErrorReport`, DEC-140)를 내보낸다. 늦게 붙은 외부 시스템에는 변화 보고 마지막 값 및 `sim/ctrl/agent_state` 스냅샷 복구(DEC-089·141)를 제공한다. 2단계: 외부 `MA_Task`/`MA_TaskPlan` 캐싱 및 정식 3단 작업 흐름(`MA_TaskCommand` `hold`·`return_to_base`·`strike`·`move_to`·취소, `MA_MissionPlan.TaskPlanID` 해석, DEC-139), 승인 응답 `MA_ApprovalRequestStatus`, 패키지 구성 `MA_PackageManagementCommand`, 임무 계획 `MA_RoutePlan`·`MA_MissionPlan`(`ApplicableToIDs` 4분기, DEC-128), RBAC(`MA_OperatorRole`·`MA_Authorization`, DEC-141), 양방향 `MA_PlanModificationRequest`/`MA_PlanModificationRequestStatus`(DEC-130, 계약 0.29.0) 송수신 | 구현 (P6 완료, DEC-074·125·130·139~141, `IMP-GW-060~061`) |
| 표준 점검 | UCI·A-GRA·OMS/LA-CAL·AMS-GRA 적용을 자체 도구로 점검(C1~C7, C5 DataRequest-2/ActionRequest-2 터미널 불변식 DEC-130 포함), 실행마다 이력을 남긴다. 주간 정기 감사 스킬(`.agents/skills/standards-audit`, DEC-127) | 구현 (DEC-092~095, DEC-127, DEC-130). 공식 적합성 시험을 대신하지 않는다. AMS-GRA는 준수가 아니라 개념 차용이다(DEC-093) |
| A-GRA | L1 전면 준수, PX4/ArduPilot SITL | 부분 (P7, P8). 선택적 Cyclone DDS 전송 백엔드 지원(DDS-Ready, DEC-142)은 구현·검증했으나 공식 A-GRA L1 전면 준수는 외부 v6.0 하네스 입수 전 보류(DEC-099). **P8 PX4/ArduPilot SITL**은 계약 `0.31.0`(`DYNAMICS_KIND_EXTERNAL`, `ExternalState`)·`px4_sitl`/`ardupilot_sitl` FA·Mock PX4 SIH 다기체 MAVLink v2 UDP 실스택(`TC-SITL-001~005`, `TC-QA-250`)으로 구현·검증 완료(`DEC-145`, 실물 외부 PX4 컨테이너는 `--profile sitl` 선택 실행) |

## 3. 구성 요소

```mermaid
flowchart LR
    UI["GCS/UI<br/>브라우저"] <-->|WebSocket| BR["브리지<br/>swarm-bridge"]
    MON["Traffic Monitor<br/>브라우저"] <-->|WebSocket| BR
    BR <--> BUS(("Zenoh 버스<br/>(+L1 선택 DDS)"))
    CORE["Sim Core<br/>swarm_core<br/>(동역학 · 센서·재머·<br/>시뮬레이션 이벤트)"] <--> BUS
    DL["Datalink<br/>swarm_datalink"] <--> BUS
    AG["Vehicle Agent<br/>swarm-agent<br/>MA·FA 플러그인"] <--> BUS
    LG["Logger/Replay<br/>swarm_logger"] <--> BUS
    GW["A-GRA Gateway<br/>swarm_gateway"] <--> BUS
    GW <-->|WebSocket| CAL["LA-CAL<br/>(agra_lacal)"]
```

| 구성 요소 | 하는 일 | 언어 |
|---|---|---|
| Sim Core | 프레임 진행, 실행 모드, 엔티티 상태, 동역학 적분, 지면 충돌, 센서·재머·시뮬레이션 이벤트 판정, 고장 주입 | C++20 |
| Datalink | `tx` 메시지에 링크 모델을 적용해 `rx`로 전달, 메시지마다 전달·손실 사유 발행 | C++20 |
| Vehicle Agent | 한 프로세스가 여러 기체를 맡는다. 기체마다 MA·FA 플러그인을 돌리고 L1 포트를 제공한다. VI 상태와 임무장비 상태를 GCS에 자동 보고한다(DEC-071, DEC-051) | Python |
| 브리지 | 브라우저를 버스에 붙인다. 프로토콜 v2(4 B 고정 헤더·`topic_def` 인턴·v1 하위 호환, `DEC-143`, `IMP-BRG-003`), 구독 다운샘플·`filter_entities`, 4종 역할 RBAC 발행 인가(`DEC-020`), `get` 조회 프록시(`DEC-109`/`141`) | Python |
| GCS/UI, Traffic Monitor | 지도·명령, 트래픽 분석 | TypeScript |
| Logger/Replay | 모든 키를 MCAP으로 기록, 버스로 재발행 | C++20 |
| A-GRA Gateway | GCS 쪽 지상 참여자. 내부 메시지 ⇄ UCI 변환, XSD 검증 | Python |

버스 키는 영역별로 나뉜다. 전체 목록은 [계약 §3.2](../00_core/10_contracts.md#32-키-목록).

| 접두어 | 내용 | 누가 쓰는가 |
|---|---|---|
| `swarm/**` | 기체 간·지상-기체 간 메시지. 반드시 `tx` → Datalink → `rx` | Agent, UI(GCS), Gateway, Datalink |
| `onboard/**` | 같은 기체 안 신호(항법 보고, 탐지, 제어 출력, 장비 명령) | Core ⇄ 해당 기체 Agent |
| `sim/**` | 시뮬레이션 통제, 시계(tick), lockstep 장벽, 시나리오 배포, 매개변수 | Core, UI, 참여자 런타임 |
| `truth/**` | 실제 상태와 이벤트(launch·impact·kill·jam_zone·spawn) | Core가 발행, UI·Monitor·Logger·Datalink가 구독. Agent의 MA는 볼 수 없다 |
| `link/**` | 링크 결과와 상태 | Datalink가 발행, Monitor·UI·Logger가 구독 |

## 4. 한 프레임의 흐름

```mermaid
sequenceDiagram
    participant CO as Sim Core
    participant AG as Agent (기체별 MA → FA)
    participant DL as Datalink
    participant OB as UI · Monitor · Logger
    CO->>OB: truth/state (프레임 N)
    CO->>AG: onboard_batch/NavigationBatch (전 기체 항법 1건)
    CO->>AG: onboard/<id>/SystemStatus · Detection
    CO->>AG: sim/clock/tick (N)
    CO->>DL: sim/clock/tick (N)
    DL->>AG: swarm/<id>/rx/** (도착 시각이 된 메시지)
    AG->>AG: MA on_step → VI 명령 → FA step
    AG->>DL: swarm/<id>/tx/** (보고·P2P)
    AG->>CO: onboard_batch/ControlBatch/<참여자> · onboard/<id>/*Command
    Note over AG,DL: lockstep이면 각자 sim/clock/done/<참여자>에 FrameDone(N)
    CO->>CO: 진행 조건 충족 → [t_N, t_N+dt] 적분 · 판정 → 프레임 N+1
```

- 진행 조건: realtime은 벽시계 dt마다, lockstep은 모든 참여자의 `FrameDone(N)`을 받은 뒤, free-run은 배속에 따른 간격으로 진행한다.
- lockstep에서 기체 간 메시지는 링크 지연에 더해 최소 1틱 늦게 소비된다. 규칙은 [계약 §3.3](../00_core/10_contracts.md#33-규칙)의 시나리오 배포와 lockstep 시작 절.

## 5. 명령 한 건의 흐름

UI에서 기체를 고르고 지도를 우클릭하면 `TaskCommand`가 GCS의 `tx`로 나가 Datalink를 거쳐 기체에 닿고, 기체의 `TaskStatus`가 같은 길로 돌아온다. 그림은 [20_p0_demo.md §1 명령 경로](../40_reports/20_p0_demo.md#명령-경로-c2).

## 6. 처음 실행해 보기

빌드와 설치는 [계약 §7](../00_core/10_contracts.md#7-빌드-환경과-시험-dec-022)을 따른다(Windows MSVC 기준 `msvc-debug`). 그다음:

```bash
uv sync
```

```bash
uv run python scripts/gen_proto.py
```

```bash
uv run python scripts/run_p0_demo.py live --monitor
```

- `ui/`, `ui/monitor/`에서 `npm install`을 먼저 한 번 해 둔다.
- 실행기가 Logger → Datalink → Agent → 브리지 → Core → UI·Monitor 순으로 띄운다. 기체 20대와 GCS 1개가 있는 시나리오(`scenario/examples/p0_demo_20.json`)를 realtime 50 Hz로 돌린다.
- 브라우저: `http://localhost:5173/?source=bus&gcs=gcs-01&bridge=ws://127.0.0.1:8765/bus`. 왼쪽 드래그로 기체를 고르고 지도를 우클릭하면 이동 명령이 나간다.
- 기록은 `out/p0_demo/live-<시각>/p0_demo.mcap`에 남는다. 종료는 Ctrl+C.
- 옵션, 재생, 자동 확인(`probe`)은 [20_p0_demo.md](../40_reports/20_p0_demo.md). 따라 하기는 사용자 매뉴얼 [2장](../20_manuals/42_user/02_quickstart.md).

![P0 데모 2D 지도, 기체 20대](../img/p0_demo/01_live_2d_20uav.jpg)

## 7. 저장소 지도

| 디렉터리 | WP | 내용 | 실행 파일·진입점 |
|---|---|---|---|
| `proto/` | WP0 | Protobuf 스키마 `swarm.v1` | — |
| `api/` | WP0 | 키 체계, 버스 계약, 플러그인 API (C++·Python) | — |
| `bus/` | WP0 | 공용 버스 라이브러리(`open_bus`, Zenoh·인메모리·선택 Cyclone DDS) | — |
| `scripts/` | WP0 | proto 생성, 환경 설정, 데모 실행기, DEM·지도 타일 받기 | `gen_proto.py`, `env_setup.py`, `run_p0_demo.py`, `fetch_dem.py`, `make_terrain_tiles.py`, `make_s2_composite_tiles.py` |
| `core/` | WP1 | Sim Core | `swarm_core` |
| `dynamics/` | WP2 | 동역학 모델, 적분기, 지형 | (Core가 링크) |
| `agent/` | WP3 | Agent 런타임, 기본 FA | `swarm-agent` |
| `algorithms/` | WP3 | 기본 MA 플러그인 | (entry point `swarm.ma`) |
| `datalink/` | WP4 | 링크 모델과 중계 | `swarm_datalink` |
| `bridge/` | WP5 | WebSocket 브리지 | `swarm-bridge` |
| `ui/` | WP5 | GCS/UI (3D 지도, 4종 RBAC, GUI 시나리오 편집기) | `npm run dev` (포트 5173) |
| `ui/shared/` | WP5 | `@swarm/shared` 공용 브리지 v1/v2 프레임 코덱·포맷·계약 `0.31.0` proto 생성물 (`OPN-032`, `OPN-033`) | — |
| `ui/monitor/` | WP6 | Traffic Monitor | `npm run dev` (포트 5174) |
| `scenario/` | WP7 | 시나리오 JSON Schema, 검증·변환, 예제 | `swarm-scenario validate/show/export` |
| `logger/` | WP7 | MCAP 기록·재생 | `swarm_logger record/replay/info` |
| `payload/` | WP8 | 센서·재머·유도 객체 판정 라이브러리, 기본 프로파일 | (Core가 링크) |
| `gateway/` | WP9 | A-GRA Gateway. 루트 uv workspace 멤버(DEC-125) | `python -m swarm_gateway` |
| `third_party/agra_lacal` | WP9 | LA-CAL 서브모듈(수정하지 않음) | — |
| `qa/` | QA | 시험 하니스, QA 시나리오, 결정성 진단 | `qa/run_qa.py` |
| `examples/plugins/` | — | 플러그인 예제 패키지(DEC-070). MA 3종, FA 1종 | — |
| `docs/` | — | 계획·계약·등록부·매뉴얼 | — |

- C++ 실행 파일은 `build/<프리셋>/<디렉터리>/`에 생긴다. Python 진입점은 `uv run <이름>`으로 실행한다.

## 8. 진행 상태

완료 기준은 [제안서 §13](../00_core/00_proposal.md#13-로드맵). 상태는 2026-12-31 기준이다.

| 단계 | 완료 기준 | 상태 | 근거 |
|---|---|---|---|
| P0 | 2-DoF 20대가 2D 지도에 표시되고, 드래그 선택으로 이동 명령 가능 | 완료 | [20_p0_demo.md §5](../40_reports/20_p0_demo.md#5-확인-결과-2026-11-02-windows-msvc-debug) TC-INT-001~004 |
| P1 | 3-DoF 편대 기본 알고리즘, Traffic Monitor 기본 화면, 가속 벤치마크 1차 | 완료 | DEC-087. 판정 구성(3-DoF 100대 waypoint, lockstep 최대 배속, Agent 1개, Logger 켬, 긴 창 7,500 프레임, 서로 다른 시간대 2묶음 6회 중앙값)에서 12.43배(1.61 ms)다. TC-QA-148~154([21_qa_report.md §34](../40_reports/21_qa_report.md#34-26차-측정-p1-판정-재측정-dec-086-개선-뒤-2026-11-15)). 남은 관찰 O-42: E 코어에 배치되면 한 번 실행이 10배 아래로 떨어질 수 있다. 그 뒤 기체별 구독(DEC-100)과 발행자 캐시(DEC-108)를 거친 최신 측정은 QA 39차 판정 구성 6회 중앙값 10.57배(1.892 ms), 배경 부하가 들기 전 4회 10.94배다([21_qa_report.md §49.7](../40_reports/21_qa_report.md#497-p1-판정-구성-tc-qa-220)). 10배까지 여유는 약 5%다 |
| P2 | GCS 재밍, 개별 기체 두절, 링크 상실 행동 시연 | 완료 | DEC-085. 실스택 판정 TC-QA-119~126([21_qa_report.md §30](../40_reports/21_qa_report.md#30-22차-판정-p2-gcs-재밍개별-두절링크-상실-행동-2026-11-10)). O-34는 DEC-101로 해소, O-36·O-37은 설계대로 정리(QA 36차) |
| P3 | Aerosonde 6-DoF가 VI 제어 모드 추종, RK45/RK4 오차 비교 | 완료 | DEC-126, DEC-133~135, DEC-137. `dof6` Aerosonde 강체 동역학(ISA 표준 대기·`acceleration_ned_mps2`, `IMP-DYN-011~013`, `TC-DYN-018~021`), 이중 유도·제어법칙(`dof6_pid` Cascade PID·`dof6_3loop` Three-Loop Topology L1/PN/PNG·방식 B 게인 스케줄링·anti-windup·bumpless, `IMP-AGT-073~074`, `TC-AGT-178~182`), 설계 명세(`docs/10_architecture/53_dof6_gnc_design.md`), `scenario` `dof6` 검증(`IMP-SCN-014`, `TC-SCN-021`). `5-DoF`는 보류/제외(DEC-137 → `DEC-144`로 후속 재개·구현 완료) |
| P4 | 4대 PC에 분산해 300대 실행 | 부분 (단일 호스트 `1.74×RT` + Docker 4컨테이너 `1.71×RT` 달성 · 실물 4대 PC 실측 대기) | `DEC-143` 확정([65_p4_distributed_design.md](65_p4_distributed_design.md)). 계약 `0.30.0`(`IMP-API-036`), 브리지 v2(`IMP-BRG-003`/`IMP-UI-105`/`IMP-MON-032`), Datalink 1 Hz 집계기(`IMP-LNK-035`, `TC-LNK-043`), Monitor 300기 집계 뷰(`IMP-MON-033`), 분산 런처 `scripts/run_distributed.py`·Docker `distributed-4node`(`TC-QA-245a`), 단일 호스트 `msvc-release` 300기(`TC-QA-245~246`: **`1.74×RT`**/`11.48 ms`, `p95=18.39 ms`, 결정성 `0.00e+00 deg`, `DROPPED_BEFORE=0`), **Docker 4컨테이너 `distributed-4node` 300기**(`qa/test_p4_docker4node.py`, `swarmflsim:ubuntu26.04` Linux `ctest` 104/104: **`1.71×RT`**/`11.67 ms`, `p95=15.91 ms`, 300/300 생존, `NaN=0`, Raw `link/outcome/**=0`, `FLAG_AGGREGATED=3/3`, `DROPPED_BEFORE=0`) 통과. **실물 4대 PC 멀티호스트 분산 300기 실측은 미수행** |
| P5 | 센서·재머·시뮬레이션 이벤트 시나리오, 효과 반경 판정 | 완료 | WP8 Payload Core 통합(동적 WEZ·잔여비행시간·ISA 항력, DEC-119·129·133), AAM/AGM/FPV 무장 교전 실스택 E2E(`TC-QA-225~226`, `weapon_engage_demo.json`), 모기 발사 독립 FPV 예약 슬롯 실스택 E2E(`DEC-138`, `TC-QA-227~228`), S1~S6 운용 시나리오 실스택 E2E(`TC-QA-232~239`) 통과 |
| P6 | VI·C2·P2P 주요 상호작용을 agra_lacal과 교환 | 완료 | DEC-074. 계약 0.25.0~0.29.0에서 패키지·`ALL`/`NON` 대상 확장(DEC-128), `MA_SystemNotification`(DEC-122), `MA_WEZ`(DEC-119), `MA_Raft*`(DEC-115), `MA_PackageManagementCommand`(DEC-118), `StrikeActivity.MunitionInFlight`(DEC-129), 루트 uv workspace 통합(DEC-125), 외부 `MA_Task`/`MA_TaskPlan` → `MA_TaskCommand(strike)`·`TaskPlanID` 3단 작업 흐름(DEC-139), `MA_CommErrorReport`(DEC-140), 기체 측 DMS·`uci_also` 확장·RBAC·late-join `sim/ctrl/agent_state` 복구(DEC-141), 양방향 `MA_PlanModificationRequest`/`Status`(DEC-130, `IMP-GW-060~061`, `TC-GW-095`)까지 완료 |
| P7 | L1 컴플라이언스 하네스 통과 | 미착수 (외부 하네스 대기) | 선택적 Cyclone DDS L1 전송 백엔드(DDS-Ready, `DEC-142`, `IMP-API-031/033`, `TC-QA-242/243`)는 선행 구현·검증 완료. 공식 A-GRA v6.0 하네스 입수 전까지 전면 준수 미주장(`DEC-099`) |
| P8 | PX4/ArduPilot SITL 기체 1대 이상 연동 | 구현·검증 (Mock PX4 SIH 다기체 MAVLink v2 UDP 실스택, `--profile sitl`) | `DEC-145` 확정([66_p8_sitl_design.md](66_p8_sitl_design.md)). 계약 `0.31.0`(`IMP-API-037`/`TC-API-021`), `SimCore` 외부 물리 수용·200 ms Stale 감시(`IMP-CORE-041`/`TC-SITL-001`), `scenario` `external` 허용(`IMP-SCN-020`/`TC-SCN-027`), `px4_sitl`/`ardupilot_sitl` FA(`IMP-AGT-095`/`TC-SITL-002~005`), 다기체 실스택 E2E(`TC-QA-250`: 4기 V-대형 `229.3→23.4 m`, 6기 혼재, 리더 `KILL` 후 `2.30 s` Raft 재선출·3기 재형성 `79.7 m`, 링크 상실 `MAV_CMD_DO_ORBIT` Loiter 전환·복구). 실물 외부 PX4 컨테이너는 `docker-compose.yml --profile sitl` 선택 실행(`DEC-093`) |

## 9. 용어

| 용어 | 뜻 |
|---|---|
| MA (Mission Autonomy) | 행동 결정·군집·경로 계획 계층. 사용자가 플러그인으로 쓴다. L1 포트로만 바깥과 통신한다 |
| FA (Flight Autonomy) | 유도·제어 계층. MA의 VI 명령을 받아 제어 출력(`ControlOutput`)을 낸다 |
| L1 포트 | A-GRA 인터페이스 구분: C2(지상 통제), VI(MA↔FA), MS(임무장비), MP(임무 계획), MD(기록), P2P(기체 간) |
| GCS | 지상 통제 엔티티(예: `gcs-01`). UI와 Gateway가 이 엔티티로서 명령을 보내고 보고를 받는다 |
| 엔티티 | 시나리오 안의 객체(기체, GCS, 표적, 재밍 기지, 유도 객체). ID 예: `uav-001` |
| 참여자 | 버스에 붙는 프로세스. lockstep에서는 Core가 모든 참여자의 프레임 완료를 기다린다. ID 예: `agent-0` |
| lockstep | 참여자 전원이 프레임마다 완료를 보고해야 다음 프레임으로 가는 실행 모드. 같은 시드면 truth, `LinkOutcome`, GCS 수신이 실행마다 같다 |
| truth | 시뮬레이션의 실제 상태. 기체 에이전트는 볼 수 없다 |
| STD / EXT / SIM | proto 메시지의 A-GRA 대응 구분: 외부로 내보내는 표준 / 자체 확장 / 시뮬레이터 내부 전용 |
| 유도 객체 | 발사 후 표적이나 조준점으로 유도되는 시뮬레이션 엔티티(`wpn-<발사 기체>-<순번>`) |

## 10. 다음에 읽을 것

| 하려는 일 | 문서 |
|---|---|
| 시나리오를 쓰고 실행·조작·재생 | [사용자 매뉴얼](../20_manuals/42_user/README.md) |
| MA/FA 알고리즘 플러그인 작성 | [개발자 매뉴얼](../20_manuals/41_dev/README.md) 4·5장 |
| 특정 WP 디렉터리 기여 | [개발자 매뉴얼](../20_manuals/41_dev/README.md) 8·9장, 각 디렉터리의 `TRACE.md` |
| 키·메시지·프로토콜·빌드의 정확한 규칙 | [10_contracts.md](../00_core/10_contracts.md) |
| 설계 근거와 결정 이력 | [00_proposal.md](../00_core/00_proposal.md), [02_registry.md](../00_core/02_registry.md) |
| 시험 결과와 알려진 결함 | [21_qa_report.md](../40_reports/21_qa_report.md) |
| 표준 적용 범위와 점검 결과 | 기준 [44](44_standards_conformance.md), 보고서 [45](45_standards_report.md), AMS-GRA 적용성 [46](46_amsgra_applicability.md), 점검 이력 [47](47_conformance_history.md), 하네스 기준 [48](48_agra_test_harness.md) |
| 미결정·미진행·미구현 전수 검토 | [52_gap_audit_report.md](../40_reports/52_gap_audit_report.md) |
| 차기 확장 설계 (P4 분산·P8 SITL·5-DoF F-16) | [65_p4_distributed_design.md](65_p4_distributed_design.md), [66_p8_sitl_design.md](66_p8_sitl_design.md), [67_dof5_f16_design.md](67_dof5_f16_design.md) |
| WVR 공중전·BFM·DARPA ACE·다기종 조사 | [68_f16_bfm_wvr_research.md](../30_research/68_f16_bfm_wvr_research.md), [69_darpa_ace_research.md](../30_research/69_darpa_ace_research.md), [70_aircraft_bfm_manuals.md](../30_research/70_aircraft_bfm_manuals.md) |

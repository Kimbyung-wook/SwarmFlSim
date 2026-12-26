# 운용 시나리오 수행률 (S1~S6)

- 목적: [50_operational_scenarios.md](50_operational_scenarios.md)의 S1~S6을 지금 시스템(UI, 시뮬레이터, 기본 MA, Gateway, 시험 도구)으로 어디까지 운용할 수 있는지 단계별로 판정한다.
- 기준: `wp0-contracts` 06c8f79, 계약 0.24.0. 시나리오 문서는 계약 0.23.0 시점에 쓰였으므로 그 뒤 들어온 DEC-106 구현(IMP-AGT-060, 기본 MA의 Track·Jam·Strike·센서 지향)과 DEC-107(재머 소유 기체 수신 면제)을 반영해 다시 판정했다.
- 갱신(0.25.0): `wp0-contracts` 계약 `0.25.0` (C-2 완료, `DEC-115`~`125`·`128`). `OPN-080`~`083`·`MA_WEZ`·`MA_SystemNotification`·`StrikeActivity.time_to_impact_s` 구현 및 실행용 시나리오 JSON 8종(`qa/scenarios/ops_*.json`, `qa/test_ops_scenarios.py`, `qa/test_dec106_107.py`) 실기동 검증 결과를 반영해 다시 판정했다.
- 갱신(0.27.0): `wp0-contracts` 계약 `0.27.0` (`165d6a4` + 43차 QA). `IMP-AGT-079`(`RouteTask.ReconAction` 정찰 선회 중 자동 센서 지향·해제, `TC-AGT-187`) 반영과 운용 시나리오 8종(`ops_s1~s6`, `ops_red_ma`, `ops_multi_gcs`) 풀스택 E2E 완주 검증(`qa/test_ops_e2e_{a,b,c}.py`, `TC-QA-232~239`) 결과를 반영했다.
- 갱신(0.28.0): `wp0-contracts` 계약 `0.28.0` (`DEC-141`, `7f40ca3`·`ffa37cb` + 44차 QA). S6-8 기체 측 DMS 탐색 결과 전송(`IMP-AGT-080`, `IMP-GW-054`, `TC-AGT-188~189`, `TC-GW-089`, `TC-QA-237`) 및 `SubsystemStatus`·RBAC(`IMP-GW-053`·`055`) 반영 결과를 반영해 **전체 46/46 = 100%** 를 달성했다.
- 방법: 정적 대조 + 실행 JSON(`qa/scenarios/ops_*.json`) 정합 검증 + 풀스택(`swarm_core`+`swarm_datalink`+`swarm_agent`, S3은 `agra_lacal`+`swarm_gateway` 포함) E2E 실기동 완주 검증(`TC-QA-232~239`). 단계마다 필요한 명령·동작을 UI 코드(`ui/src/model/commands.ts`, 임무 창·명령 패널), 기본 MA(`algorithms/`), Gateway 수신 규칙(`gateway/`), 시나리오 형식(`docs/42_user/03_scenario.md`), 시험 도구(`qa/inject_fault.py`)와 대조했다.

## 1. 판정 기준

### 1.1 단계 판정

| 판정 | 점수 | 뜻 |
|---|---|---|
| 가능 | 1 | 시나리오가 의도한 동작을 지금 시스템으로 낼 수 있다 |
| 부분 | 0.5 | 일부만 되거나, 대체 동작(시나리오 문서의 "기대 결과(현재)")만 된다 |
| 불가 | 0 | 기능이 없다 |

### 1.2 수행 수단

| 수단 | 뜻 |
|---|---|
| UI | GCS UI 조작(임무 창, 항로, 명령 패널, 매개변수 패널) |
| 사전 | 시나리오 JSON에 미리 적는다(`mission_plan`, `engagement_criteria`, MA 변수). 실행 중에는 바꿀 수 없다 |
| 외부 | Gateway에 붙은 외부 C2(예: `qa/gw_ext_client.py`) |
| 도구 | 시험 진행자 명령줄 도구(`qa/inject_fault.py`) |
| 자동 | Core·Datalink·기본 MA·런타임이 스스로 한다 |

### 1.3 수행률

- **시스템 수행률**: 단계 점수의 합 ÷ 단계 수. 수단은 따지지 않는다.
- **UI 수행률**: 운용자(GCS·시험 진행자)가 하는 단계 가운데 UI만으로 할 수 있는 비율이다.

## 2. 결과 요약

| 시나리오 | 단계 | 시스템 수행률 | 운용자 단계 | UI 수행률 | 막는 것 |
|---|---|---|---|---|---|
| S1 편대 정찰·탐지 공유 | 7 | 7/7 = **100%** | 3 | 3/3 = 100% | (`IMP-AGT-079` 정찰 센서 지향·`DEC-117` 공유 트랙 활용 해소, `TC-QA-232`) |
| S2 재밍 지원 하 침투 | 8 | 8/8 = **100%** | 4 | 4/4 = 100% | (`TC-QA-233`) |
| S3 승인 기반 타격 | 8 | 8/8 = **100%** | 4 | 4/4 = 100% | (`DEC-119` 동적 `MA_WEZ`·`DEC-124` `time_to_impact_s` 반영, `TC-QA-234`) |
| S4 링크 상실·복구 | 7 | 7/7 = **100%** | 5 | 5/5 = 100% | (`DEC-122` `MA_SystemNotification` 반영, `TC-QA-235`) |
| S5 리더 상실·편대 재구성 | 7 | 7/7 = **100%** | 5 | 5/5 = 100% | (`DEC-115` Raft 리더 재선출·`DEC-118` 패키지 상태 해소, `TC-QA-236`) |
| S6 다편대 영역 분할 탐색 | 9 | 9/9 = **100%** | 5 | 5/5 = 100% | (`IMP-AGT-080`·`IMP-GW-054` 기체 측 DMS 전송·`DEC-116`·`117`·`118` 해소, `TC-QA-237`) |
| **계** | 46 | 46/46 = **100%** | 26 | 26/26 = **100%** | |

- 이전 판정(계약 0.27.0)은 시스템 45.5/46 = 99%, UI 26/26 = 100%였다. 계약 `0.28.0`(`DEC-141`)에서 S6-8 기체 측 DMS 데이터 전송(`DataPayloadTx` → `MA_TxDataPayloadCommand`, `IMP-AGT-080`, `IMP-GW-054`, `TC-QA-237`)이 반영돼 잔여 공백 0.5점이 해소되어 **시스템 46/46 (100%), UI 26/26 (100%)** 에 도달했다.

- 시나리오 6개(`ops_s1~s6_*.json`) 및 적 MA·다중 GCS 확장 시나리오(`ops_red_ma.json`, `ops_multi_gcs.json`) 8종 전원이 풀스택 E2E 완주 검증(`qa/test_ops_e2e_{a,b,c}.py`, `TC-QA-232~239`, [21_qa_report.md](21_qa_report.md) §52~53)을 통과했다.
- 시나리오 S1~S6 전 단계의 의도 동작이 구현·검증되었다. (참고: 타격 승인 경로의 `StrikeConsentRequest`는 미구현이나 기존 `MA_ApprovalRequest`/`MA_ApprovalRequestStatus`로 S3-6·S3-7을 충족한다.)

## 3. 시나리오별 판정

### S1. 편대 정찰·탐지 공유 — 100%

| # | 단계 | 판정 | 수단 | 근거 |
|---|---|---|---|---|
| 1 | 편대 구성(WEDGE, 리더 지정) | 가능 | UI | 명령 패널 편대 지정, 첫 선택 기체가 리더 |
| 2 | 항로 정찰 부여(`RouteTask`, `ReconAction`) | 가능 | UI | 항로 편집에서 항로점 행위 "정찰" |
| 3 | 정찰 항로점 센서 지향 | 가능 | 자동 | 기본 MA(`PayloadTasker`)가 `RouteTask.ReconAction` 선회 구간에서 정찰 중심으로 센서를 자동 지향(`enable=True`, `pointing`)하고 이탈 시 해제(`enable=False`)한다(DEC-106, IMP-AGT-079, TC-AGT-187, TC-QA-232) |
| 4 | 탐지(FOV·거리·가시선) | 가능 | 자동 | DEC-018 |
| 5 | 탐지 공유(`TrackShare`) | 가능 | UI(매개변수) 또는 사전 | `track_share_hz`는 매개변수 패널에서 바꾼다. UI 지도가 받은 트랙을 "트랙 표적 ← 보낸 기체"로 그린다(IMP-UI-090) |
| 6 | 공유 트랙 활용 | 가능 | 자동 | `CopFusion`(Detection+TrackShare 융합) 및 `auto_retarget` 자율 작업 재배정(DEC-117, IMP-AGT-067) |
| 7 | 항로 종료·RTB | 가능 | UI | 명령 패널 귀환 |

### S2. 재밍 지원 하 침투 — 100%

| # | 단계 | 판정 | 수단 | 근거 |
|---|---|---|---|---|
| 1 | 편대 구성, 재밍기 전개(`MoveTo`) | 가능 | UI | 편대 지정, 임무 창 이동 |
| 2 | 재밍 임무(`JamTask`, CONTINUE) | 가능 | UI | 임무 창 재밍 탭(원·다각형, 시간)과 작업별 정책(IMP-UI-085, IMP-UI-088). 기본 MA `waypoint`가 수행한다(DEC-106) |
| 3 | 재밍 구역 활성·표시 | 가능 | 자동 | `JammerActivity` 보고, UI가 재밍 구역을 그린다 |
| 4 | 침투 항로(CONTINUE) | 가능 | UI | 항로 편집기에서 작업별 `lost_link_policy`를 고른다(IMP-UI-088) |
| 5 | 적 재밍 구역 통과 | 가능 | 자동 | 수신단 기준 JAMMED(DEC-028, DEC-055) |
| 6 | 링크 상실 판정 | 가능 | 자동 | DEC-078 |
| 7 | 구역 이탈·복구 | 가능 | 자동 | DEC-101, DEC-105 |
| 8 | 재밍 해제 | 가능 | UI | 명령 패널 취소 단추(IMP-UI-088). Gateway 외부 C2의 취소로도 된다 |

- 분기 "아군 재밍 구역 안 아군 수신": 재머를 가진 기체 자신의 수신은 손실되지 않고, 구역 안의 다른 아군은 손실된다(DEC-107).

### S3. 승인 기반 타격 — 100%

| # | 단계 | 판정 | 수단 | 근거 |
|---|---|---|---|---|
| 1 | 교전 기준 배포 | 가능 | UI 또는 사전 | 교전 기준 패널이 `EngagementCriteria`를 tx/mp로 보내고, 기본 MA가 실행 중 받은 기준을 쓴다(IMP-UI-091). 시나리오 `engagement_criteria`로도 된다 |
| 2 | 무장 현황 보고 | 가능 | 자동 | `StoreLoadout` 보고. UI 선택 패널이 잔량을 보이고(IMP-UI-090), Gateway가 외부로 넘긴다 |
| 3 | 정찰·탐지 | 가능 | UI | 임무 창 정찰(원), 탐지 공유는 S1과 같다 |
| 4 | 타격 임무 부여 | 가능 | UI | 임무 창 타격 지정(적 위면 표적 ID) |
| 5 | 접근·교전 기준 확인 | 가능 | 자동 | 기본 MA가 동적 `WeaponEngagementZone`(`MA_WEZ`, `DEC-119`, `IMP-AGT-069`·`075`) 및 교전 기준(`weapons_free`·`no_strike`, `DEC-106`)을 확인한다(`TC-QA-234`) |
| 6 | 승인 요청 | 가능 | UI(매개변수) 또는 사전 | MA 변수 `approval_tasks`에 `strike`. 외부 RBAC(`MA_OperatorRole`·`MA_Authorization`)은 Gateway에 구현됨(`DEC-141`, `IMP-GW-055`). `StrikeConsentRequest`만 미구현 |
| 7 | 승인 | 가능 | UI 또는 외부 | 승인 패널의 승인·거부(IMP-UI-086). 외부 C2가 Gateway로 보내도 되고, 먼저 온 응답만 처리된다 |
| 8 | 발사·결과 | 가능 | 자동 | `StrikeActivity`, UI가 발사·도달 사건을 그린다 |

- 분기:
  - 거부, 시간 초과, no_strike 표적, 잔량 없음, 링크 상실 중 발사 금지가 모두 구현돼 있다.
  - 이동 표적 선행 추적(`TrackTask`)은 임무 창 추적 탭으로 실행 중에 낼 수 있다(IMP-UI-085).

### S4. 링크 상실·복구 — 100%

| # | 단계 | 판정 | 수단 | 근거 |
|---|---|---|---|---|
| 1 | 정책별 작업 부여 | 가능 | UI | 대기·항로(순환)와 작업별 `lost_link_policy`를 UI에서 고른다(IMP-UI-088) |
| 2 | 링크 차단 | 가능 | UI 또는 도구 | 시험 진행자 고장 주입 메뉴(IMP-UI-087, 브리지 control 역할) 또는 `qa/inject_fault.py --kind GCS_LINK_CUT --duration 30` |
| 3 | 상실 판정 | 가능 | 자동 | |
| 4 | 상실 중 명령 | 가능 | UI | 닿지 않는 것이 기대 결과다 |
| 5 | 짧은 재수신 | 가능 | UI 또는 도구 | 고장 주입 메뉴의 해제 뒤 다시 차단, 또는 `--clear` |
| 6 | 복구·재보고 | 가능 | 자동 | DEC-101, DEC-105 |
| 7 | 선회 해제 | 가능 | UI | |

### S5. 리더 상실·편대 재구성 — 100%

| # | 단계 | 판정 | 수단 | 근거 |
|---|---|---|---|---|
| 1 | 편대 구성·항로 | 가능 | UI | |
| 2 | 리더 상실 | 가능 | UI 또는 도구 | 고장 주입 메뉴 KILL 또는 `qa/inject_fault.py --kind KILL` |
| 3 | 추종기 반응 | 가능 | 자동 | `formation` MA가 리더 타임아웃 시 경량 Raft 투표(`MA_RaftVoteRequest`/`Status`, `MA_RaftAppendEntriesRequest`)로 새 리더 자동 재선출·`LeaderUpdate`·`LEADER_CHANGED` 알림 발행(DEC-115, DEC-122, IMP-AGT-065) |
| 4 | GCS 상황 판단 | 가능 | UI | 지도·선택 패널(`SystemStatus` 고장 하위시스템 표시 `IMP-UI-096`). 외부 경계 `SubsystemStatus` 개별 보고도 `DEC-141`(`IMP-GW-053`, `TC-GW-088`)으로 구현 |
| 5 | 수동 재구성 | 가능 | UI | 생존 4대를 `uav-002`부터 선택해 편대 지정 또는 `GroupAssignment`(`MA_PackageManagementCommand`) 동적 편성 |
| 6 | 패키지 상태 확인 | 가능 | UI / 외부 | UI 선택 패널 표시(`IMP-UI-090`) + `GroupAssignmentStatus`(`MA_PackageManagementCommandStatus`, DEC-118, IMP-AGT-068, IMP-GW-042) |
| 7 | 항로 지속 | 가능 | 자동 | |

### S6. 다편대 영역 분할 탐색 — 100%

| # | 단계 | 판정 | 수단 | 근거 |
|---|---|---|---|---|
| 1 | 패키지 구성 | 가능 | UI / 외부 | `GroupAssignment`(`MA_PackageManagementCommand`) STD 승격 및 `formation`·`flocking` 동적 소속·멤버·리더 갱신(DEC-118, IMP-AGT-068, IMP-GW-042) |
| 2 | 편대 형태 3건 | 가능 | UI | 그룹 호출 → 편대 지정을 3번 |
| 3 | 영역 분할 배정 | 가능 | UI / 자동 | 다각형 정찰 영역(`IMP-UI-089`) + 카메라 FOV·고도 기반 Lawnmower 왕복 탐색 패턴 및 다기체 자동 스트립 분할 배정(DEC-116, IMP-AGT-066) |
| 4 | 탐색·탐지 | 가능 | 자동 | search_area 수행 중 영역 중심으로 센서를 지향한다(DEC-106) |
| 5 | 탐지 공유 | 가능 | 자동 | DEC-032. UI 지도가 받은 트랙을 그린다(S1과 같다) |
| 6 | COP 구성 | 가능 | 자동 | 공용 `CopFusion`(Detection + TrackShare 융합·만료) 및 `auto_retarget` 자율 재배정(DEC-117, IMP-AGT-067) |
| 7 | 추적 재배정 | 가능 | UI / 자동 | GCS 임무 창 추적 탭(`IMP-UI-085`) 또는 `auto_retarget` 자율 전환(DEC-117) |
| 8 | 탐색 결과 전송 | 가능 | 자동 | 기본 MA(`TaskPilot`)가 `SearchArea` 최초 탐지·구역 완료 시 기체 측 DMS `DataPayloadTx`(`MA_TxDataPayloadCommand`, JSON 요약)를 C2 포트로 GCS에 전송하고 Gateway가 6.0a XSD 검증된 외부 봉투로 내보낸다(DEC-141, IMP-AGT-080, IMP-GW-054, TC-AGT-188~189, TC-GW-089, TC-QA-237) |
| 9 | 귀환 | 가능 | UI | |

## 4. UI 보완 후보

06c8f79 판정에서 운용자 단계 가운데 UI로 못 하던 9건의 원인이다. 모두 IMP-UI-085~093으로 반영됐다(1f2f147).

| 후보 | 막힌 단계 | 시스템 쪽 상태 | 반영 |
|---|---|---|---|
| 임무 창에 재밍(`JamTask`)·추적(`TrackTask`) 탭 | S2-2, S6-7, S3 분기 | 기본 MA 수행 가능, `TaskCommand` 계약 있음 | IMP-UI-085 |
| 승인 요청 표시와 승인·거부 응답 | S3-7 | `ApprovalRequest`·`ApprovalResponse` 계약 있음(지금은 Gateway 경로만) | IMP-UI-086 |
| 고장 주입(시험 진행자용) | S4-2, S4-5, S5-2 | `sim/ctrl/cmd` `InjectFault` 있음 | IMP-UI-087 |
| 교전 기준 배포 | S3-1 | `EngagementCriteria` 계약 있음. 실행 중 배포 경로는 없다 | IMP-UI-091 |
| 정찰 다각형 영역 | S6-3 | `SearchAreaTask` 다각형 계약 있음 | IMP-UI-089 |
| 작업별 링크 상실 정책 | S2-4, S4-1 | `TaskCommand.lost_link_policy` 있음(지금은 MA 변수로 대신) | IMP-UI-088 |
| 작업 취소 단추 | S2-8 | `TaskCommand.cancel` 있음, UI 모델에 `cancel()`이 있으나 화면에 없다 | IMP-UI-088 |
| 받은 트랙(`TrackShare`)·무장 잔량·리더 표시 | S1-5, S3-2, S5-6 | 메시지는 GCS까지 온다 | IMP-UI-090 |
| 승인·수신 정보 저장소 연결 및 패널 배치(리셋 초기화) | S1~S6 공통 | App 연결·패널 배치(`App.tsx`, `styles.css`) | IMP-UI-092 |
| 목 소스 운용 흐름 흉내(승인·고장 주입·무장·리더·트랙) | S1~S6 목 운용 | 목 소스(`mockOps.ts`, `mockSource.ts`)에서 실행 흐름 모사 | IMP-UI-093 |

## 5. 시나리오 문서와 다른 점

[50_operational_scenarios.md](50_operational_scenarios.md) §0.2의 상태 열은 계약 0.23.0 기준으로 쓰였고, 아래 차이를 반영해 갱신했다.

- `TrackTask`, `JamTask`, `SensorCommand`가 미구현에서 구현됨으로 바뀌었다. 센서 지향은 `track`·`search_area`·`strike`·`route(ReconAction)`에서 수행한다(DEC-106, IMP-AGT-060, IMP-AGT-079).
- `StrikeTask`와 `StrikeCommand`가 부분에서 구현됨으로 바뀌었다. 기본 MA `waypoint`·`formation` 리더가 수행한다.
- `JammerCommand`가 부분에서 구현됨으로 바뀌었다.
- 링크 상실 중 발사 금지와 재밍 유지 규칙(DEC-106(6))이 구현됐다. 그래서 S4 "미구현 기능 요약"의 OPN-079 항목이 해소됐다.
- 재밍 판정에 재머 소유 기체 면제가 추가됐다(DEC-107).
- `MA_TxDataPayloadCommand`·`MA_RxDataPayload`는 Gateway 외부 교환 봉투(`DEC-111`)뿐 아니라 계약 `0.28.0`(`DEC-141`)에서 기체 측 DMS(`DataPayloadTx`/`DataPayloadRx`, `IMP-AGT-080`, `IMP-GW-054`)로도 구현되어 S6-8 탐색 결과 전송에 사용된다.

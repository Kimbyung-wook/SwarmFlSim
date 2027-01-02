# SwarmFlSim 미결정·미진행·미구현 전수 검토 보고서

- **검토 기준**: 브랜치 `wp0-contracts` (`1b434e6` ~ `86c434d`, 계약 `0.24.0`, 2026-12-02)
- **검토 체계**: `[PM]` 과제책임자 + 10개 전문 에이전트 병렬 정적 교차 검토 (문서 ↔ 소스 코드 ↔ 시험·추적표 전수 대조)
- **보안·제약 준수**: `../open_arsenal/` 배포 제한(Distribution D) 자료 미참조·미전재
- **베이스라인 정합 반영 메모**:
  - 검토 시점에 미병합으로 식별되었던 `claude/qa-p6-gateway-8256f7` (`DEC-114` QA 하네스 선택 단계)는 `86c434d`로 `wp0-contracts`에 병합 완료하고 모든 보조 워크트리·병합 브랜치를 정리해 단일 브랜치(`wp0-contracts`)로 통합함.
  - 본 보고서의 Part V P0 항목(코드 결함 8종, 추적표·계약·매뉴얼 주요 불일치)은 후속 베이스라인 정합 커밋에서 즉시 반영함.

---

## 0. 총괄 요약

```mermaid
flowchart LR
    AUDIT["SwarmFlSim 0.24.0 전수 검토"]
    AUDIT --> OPN["미결정: 공식 OPN 15건 + CR/설계질문"]
    AUDIT --> UNP["미진행: 로드맵 P3~P8 · CI/CD · S1~S6 실기동"]
    AUDIT --> UNI["미구현/결함: 5/6-DoF · 시나리오UI · 코드결함"]
    AUDIT --> GAP["문서-코드 불일치: 매뉴얼·추적표·계약 다수"]
```

| 점검 축 | 검토 시점 현황 | 비고 |
|---|---|---|
| **요구사항 (`REQ`)** | 총 37건 중 `검증완료` 5건, `구현중` **32건** (`docs/00_core/02_registry.md` 기준 상태는 37건 전원 `Draft`) | `REQ-PRF-002`는 6-DoF·300대 미구현인데 `검증완료`로 과대 표기됨 → P0에서 `구현중`으로 정정 |
| **로드맵 (`P0`~`P8`)** | 완료: `P0`, `P1`, `P2`, `P6` / 부분·기능구현: `P3`(5·6-DoF 미구현), `P5`(AAM/FPV·DEC-106/107 QA 미검증) / **미착수: `P4`, `P7`, `P8`** | P1 최신 여유 **~5%(0.11 ms)**, `flocking` 100대 **0.41배** 미달 |
| **미결정 (`OPN`)** | 공식 등록부 `Open` **15건** + WP 미결 `CR` 6건 + 아키텍처 피드백 `Q1`~`Q16` + OPN 미등록 미결 5건 | 보류 결정: `DEC-099`(DDS), `DEC-082`(FA C++), `DEC-030`(주파수대) |
| **QA 결함·관찰** | 결함 `D-1`~`D-40` 열림 **0건** / 관찰 `O-1`~`O-54` 열림 **5건** (`O-30`, `O-31`, `O-43`, `O-44`, `O-54`) | `qa/run_qa.py`·`qa/conformance/run.py` 실패 시 종료코드 `0` 반환 → P0에서 수정 |
| **운용 시나리오 (`S1`~`S6`)** | 정적 판정: 시스템 **89%(41.0/46)**, UI **100%(26/26)** / 실제 실행 JSON **0건**, 적 MA 시나리오 **0건**, 다중 GCS **0건** | 핵심 공백: `OPN-080`(리더 재선출), `OPN-081`(탐색 패턴), `OPN-082`(COP 융합), `OPN-083`(패키지) |

### 0.1 2026-12-26 계약 `0.29.0` 기준 후속 해소 현황

> 아래 §1~§4는 `0.24.0`(2026-12-02) 전수 검토 원문을 기록 보존한 것이며, 이후 `0.25.0`~`0.29.0` 개발을 통해 해소된 항목과 잔여 보류 항목을 아래와 같이 구분한다.

| 구분 | `0.24.0` 당시 미결·미구현 항목 | `0.29.0` (2026-12-26) 기준 상태 | 해소 근거 |
|---|---|---|---|
| **공식 `OPN` 해소** | `OPN-080`~`083`, `OPN-084`(RBAC·능력·상태), `OPN-086`(`MA_CommErrorReport`), `OPN-087`(`MA_PlanModificationRequest`), `OPN-092`, `OPN-095`, `OPN-096`, `OPN-097`(DDS L1), `OPN-032`(`ui/shared/`) | **해소 완료** | `DEC-115`~`142`, `IMP-API-027`~`035`, `IMP-GW-051`~`061`, `IMP-AGT-064`~`089`, `IMP-UI-099`~`104`, `IMP-MON-031` |
| **로드맵 `P3` · `P5` · `P6`** | 6-DoF 미구현, 무장·S1~S6 실기동 JSON 부재, 3단 작업 흐름(`CR-GW-007`)·`ApplicableToIDs`(`CR-GW-009`)·C1 부분 미해소 | **완료** (`5-DoF`는 `DEC-137` 보류/제외) | `IMP-DYN-011`~`013`, `IMP-AGT-073`~`078`, `TC-QA-225`~`239`, `IMP-GW-052`~`061`, `TC-GW-095` |
| **군집·협동 알고리즘** | BT/FSM·경로계획, Olfati-Saber·Consensus, CBBA 분산 경매, ORCA/APF/CBF·VFG, `flocking` 100대 성능 | **완료** (MA 12종 + 예제 3종, `DEC-136` 100대 기준) | `IMP-AGT-064`, `070`, `084`~`087`, `TC-AGT-176`, `192`~`196`, `TC-QA-244`, `docs/30_research/62_swarm_algorithms_lit.md` |
| **통신·배포·인프라** | `swarm_datalink --terrain-dem`, GitHub Actions CI/CD, 이식 설치·Docker, 선택적 Cyclone DDS L1 백엔드(Win↔Linux 크로스 OS) | **완료** (DDS-Ready, 공식 L1 전면 준수 미주장 `DEC-142`) | `.github/workflows/ci.yml`, `IMP-API-031`~`034`, `IMP-LNK-034`, `TC-API-016`~`018`, `TC-QA-240`, `242`~`243`, `docs/60`~`61` |
| **UI · Bridge · Monitor** | GUI 시나리오 편집기(`REQ-CFG-001`), 4종 역할 RBAC(`DEC-020`), `get` 조회 프록시, `ui/shared/`(`OPN-032`), 3D 항공기 모델·레이스트랙 드래그·다각형 교전 기준·짐벌 시점 | **완료** | `IMP-BRG-001`~`002`, `IMP-UI-094`~`104`, `IMP-MON-031`, `TC-BRG-010`~`012`, `TC-UI-086`~`101`, `TC-MON-031`, `docs/63`~`64` |
| **QA 미해소 관찰 (`O-*`)** | `O-30`, `O-31`, `O-43`, `O-44`, `O-54` 열림 5건 | **전수 해소 (열림 0건)** | `DEC-136`(1 Hz 50프레임 분산), `DEC-141`(`sim/ctrl/agent_state`), `IMP-CORE-038`, `IMP-GW-058` |
| **잔여 보류·미착수** | `P4`(4대 PC 300대·`OPN-033`~`034`), `P7`(외부 A-GRA v6.0 공식 하네스 대기, `DEC-099`), `P8`(PX4/ArduPilot SITL), `OPN-035`(HLA/DIS), `StrikeConsentRequest`(`DEC-131`), `MA_MessageAcknowledgmentConfigurationRequest`(6.0a XSD 오상속 버그, `DEC-140`), `5-DoF`(`DEC-137`), MARL | **계획적 보류·미착수 유지** | 각 해당 `DEC` 기준 유지 |

---

## 1. 미결정 내역 (Open Decisions)

### 1.1 공식 등록부 미결 `OPN` 15건 (`docs/00_core/02_registry.md` §4)

| ID | 분야 | 미결정 내용 | 직접 영향 범위 |
|---|---|---|---|
| **OPN-032** | UI / 인프라 | UI·Traffic Monitor 공용 패키지(`ui/shared/`) 및 proto 생성·코덱 통합 | `ui/`, `ui/monitor/` |
| **OPN-033** | UI / 통신 | WebSocket 브리지 바이너리 프레임 구독 ID 추가(브리지 프로토콜 v2) | `bridge/`, `ui/` |
| **OPN-034** | UI / 통신 | 수백 대 규모 트래픽 관측(데이터링크 주기 집계 vs 브리지 필터) | `ui/monitor/`, `datalink/`, `bridge/` |
| **OPN-035** | 코어 / 통신 | 외부 시뮬레이션 상호운용(HLA/DIS) 표준·FOM·RTI·시간관리 연동 | `core/`, 신규 `hla/` |
| **OPN-080** | 알고리즘 / 표준 | P2P 리더 자동 재선출(`MA_RaftVoteRequest`·`AppendEntries`, `LeaderUpdate.term`) | `proto/`, `algorithms/formation.py`, 시나리오 **S5-3** |
| **OPN-081** | 알고리즘 / 시나리오 | `SearchAreaTask` 탐색 패턴(lawnmower 등)·다기체 영역 분할 | `algorithms/common.py`, 시나리오 **S6-3·S1** |
| **OPN-082** | 알고리즘 / 시나리오 | 수신 `TrackShare`(`MA_Entity`) 기반 COP 융합 및 자율 작업 재배정 | `algorithms/`, 시나리오 **S1-6·S6-6** (현재 0점) |
| **OPN-083** | 알고리즘 / 표준 | `GroupAssignment`(EXT) ↔ `MA_PackageManagementCommand`/`Status`(STD) 대응 및 기본 MA 반영 | `proto/`, `algorithms/`, `gateway/`, 시나리오 **S5-6·S6-1** |
| **OPN-084** | 표준 / 무장 / UI | 매핑 후보 미정의 STD proto: `MA_WEZ`, `StrikeConsentRequest`, `MA_OperatorRole`·`MA_Authorization`(RBAC), `MA_FlightCapabilityStatus`, `SubsystemStatus` | `proto/`, `payload/`, `gateway/`, `ui/`, 시나리오 **S3·S5·S6** |
| **OPN-086** | 표준 / Gateway | A-GRA 6.0a 오류·확인 응답 인터랙션 C1/C5 반영 | `gateway/`, `docs/10_architecture/44_standards_conformance.md` |
| **OPN-087** | 표준 / 알고리즘 | A-GRA 6.0a 계획 변경 알림(Plan Modification Notification/Patch) 적용 대상 확정 | `algorithms/`, `gateway/` (`OPN-082` 연계) |
| **OPN-088** | 표준 / QA | A-GRA 6.0a 시험 하네스 입수 및 5.0a↔6.0a 차이 대응 | `gateway/`, `agent/`, `docs/10_architecture/48_agra_test_harness.md` |
| **OPN-092** | 표준 / Gateway | `MA_SystemNotification` 발행 사건 목록 및 계약 추가 (`QueryDataRequest`만 `DEC-112` 확정) | `proto/`, `agent/`, `gateway/` (하네스 기능없음 93건 원인) |
| **OPN-095** | 표준 / 코어 / QA | 실행 중 합류한 Gateway의 기존 `TaskStatus`·미결 `ApprovalRequest` 복구(QA `O-54`) | `gateway/`, `agent/`, `core/` |
| **OPN-096** | 무장 / 표준 | 발사 후 유도 객체 비행 상태(`MunitionInFlight`/`MA_MunitionActive` `TimeToImpact` 필수) 외부 보고 여부 | `proto/ms.proto`, `payload/`, `gateway/` (`DEC-065` 연계) |

### 1.2 보류 결정·WP 계약 변경 요청(`CR`)·아키텍처 질문·미등록 미결
- **보류 결정**: `DEC-099`(A-GRA L1 DDS 요구 보류, Zenoh 유지), `DEC-082`(기본 FA C++ 이전 보류), `DEC-030`(재밍·링크 주파수대 선택 모델 추후 재검토).
- **상태 미확정**: `DEC-014` 및 `REQ` 37건·`PRP` 22건 상태 `Draft`.
- **WP 계약 변경 요청**: `CR-GW-004`(Gateway 루트 `uv` 워크스페이스 편입), `CR-GW-006`(등록부 §5 proto 기준 갱신), `CR-GW-007`(`MA_TaskPlan`/`MA_Task` 및 비경로 외부 작업), `CR-GW-009`(`ApplicableToIDs` `PackageID`/`ALL`), `MDPort` 지표 proto·키 신설, `Geodetic.alt_m` optional 구분.
- **아키텍처 피드백 (`docs/10_architecture/43_architecture_views.md` §11)**: `Q1`~`Q16` (`Q9`는 `DEC-106`으로 실질 해소).
- **OPN 미등록 신규 식별**: ① 브리지 `get` 조회 프로토콜 확장(`DEC-109` 브라우저 연계), ② 항로점 정찰(`ReconAction`) 센서 지향 확장, ③ `FormationCommand`의 `lost_link_policy` 부재, ④ 비행 중 탐색기 FOV 이탈 재획득 및 좌표 유도 중 공중 근접 신관 자폭 정책, ⑤ `scripts/fetch_imagery.py` 및 미사용 `eigen3` 의존성 정리 방침.

---

## 2. 미진행 내역 (로드맵·시나리오·QA·인프라·문서)

| 구분 | 미진행 내역 | 근거 |
|---|---|---|
| **로드맵** | **P3** 5/6-DoF(Aerosonde) 미착수; **P4** 4대 PC 분산 300대 미착수; **P5** AAM/FPV·`DEC-106`/`DEC-107` QA 통합 시험 0건; **P6 후속** STOMP(`DEC-110`)·`DEC-113`·`IMP-GW-040` QA 통합 시험 미진행; **P7** L1 전면 준수 미착수; **P8** PX4/ArduPilot SITL 미착수 | `docs/10_architecture/40_overview.md` §8, `docs/40_reports/21_qa_report.md` |
| **운용 시나리오** | S1~S6 실행용 JSON **0건**(정적 판정만 수행), 적 MA(`DEC-017`) 시나리오 **0건**, 다중 GCS 시나리오 **0건** | `docs/40_reports/50_operational_scenarios.md`, `docs/40_reports/51_scenario_feasibility.md`, `scenario/examples/`, `qa/scenarios/` |
| **인프라·툴체인** | CI/CD(`.github/workflows/`) 전무; `linux-vcpkg-debug` 완전 미검증; `linux-*`·`mingw-*` 최근 C++ 변경 4건 미재검증; `*-release` `testPresets` 부재; Gateway Zenoh 단위 시험 미실행 | `CMakePresets.json`, `docs/41_dev/01_setup.md`, `gateway/TRACE.md` |
| **QA·표준 점검** | P1 두 번째 시간대 묶음 미실행; P2 `realtime`/`free-run` 링크 상실 미확인; A-GRA 5.0a 하네스 잔여 452건(MA-C2 185·MA-MA 267) 미실행; AMS-GRA `부분(28건)` 중 상대경로·고장격리·커버리지·SBOM·CI 미구축 | `docs/40_reports/21_qa_report.md`, `docs/10_architecture/46_amsgra_applicability.md`, `docs/10_architecture/48_agra_test_harness.md` |
| **문서·번역** | `docs/00_core/31_doc_changelog.md` 오분류(`해당 없음`) 4건(`1f2f147`, `9c9a9ee`, `191a978`, `DEC-106/107`)으로 국·영문 매뉴얼 미반영; `docs/10_architecture/43_architecture_views.md` 영문판 미착수; UI 캡처 그림 구화면 상태 | `docs/00_core/31_doc_changelog.md`, `docs/00_core/30_doc_plan.md` |

---

## 3. 미구현 내역 및 코드 결함·제약

### 3.1 영역별 주요 미구현 기능
- **코어 / 동역학 (WP1·WP2)**: 5·6-DoF 모델(`factory.cpp` `nullptr`), `AttitudeCmd`/`ActuatorCmd` 소비자, `nav_noise` CLI/시나리오 연결, 바람/중력 런타임 입력, `energy_frac` 소모 모델(`1.0` 고정), 동적 lockstep 참여자, 병렬 적분, RK45 FSAL, SITL 접점.
- **임무장비 (WP8)**: `MA_WEZ`(OPN-084), `StrikeActivity` 비행 중 `TimeToImpact`(OPN-096), 다각형 재밍 영역 생성·주파수대, 센서 짐벌 기구 한계·선회 속도·롤·잡음, `PayloadSystem` 외부 프로파일/옵션 Core 노출.
- **에이전트 / 알고리즘 (WP3)**: BT/FSM 프레임워크, A*/RRT*/Dubins 장애물·지형 회피 경로 계획기, Olfati-Saber·Virtual Structure·Consensus 편대, L1 유도, PID(I/D)·LQR 제어, `OPN-080~083`, `MDPort` 버스/MCAP 발행, DEC-113 하네스 어댑터 실 HSA 발행 및 일부 필드 매핑, `flocking` 100대 성능(0.41배).
- **통신 / 기록 (WP0·WP4·WP7)**: `swarm_datalink --terrain-dem` 미연결(`FlatTerrain` 고정), `LinkEnvelope.priority` 미반영, 연속 SNR 오류율·파레토 지터·멀티홉·송신자 공유 대역폭(MAC), DDS 백엔드(DEC-099), 브리지 `get` 프록시, Logger 시간축 Seek·일시정지·동적 배속·LZ4/ZSTD 압축.
- **UI / Monitor / Bridge (WP5·WP6)**: GUI 시나리오 편집기(`REQ-CFG-001`), RBAC(`DEC-020`), 짐벌 카메라 시점 버튼·`SensorStore` 연동(`REQ-UI-007`), `link/state/**`·`SystemStatus`·`epoch_utc_us` 표시, 3D 기체 모델, 레이스트랙 드래그 편집, 다각형 교전 기준, Monitor 통계 필터·40레인 초과 타임라인(OPN-034).
- **표준 / Gateway (WP9)**: C1 미구현 UCI 후보 11~13종, `MA_SystemNotification`(OPN-092), `MA_Task`/`MA_TaskPlan`(CR-GW-007), AMTI/ESM/DLZ, `ApplicableToIDs` `ALL`/`PackageID`(CR-GW-009), `QueryDataRequest` 조건식/식별자 전용, 변환 시 누락 정보 7종.

### 3.2 QA 미해소 관찰 (`O-*`) 5건 (`docs/40_reports/21_qa_report.md` 39차)
1. **`O-30` (WP1·WP3)**: 전체 구성 realtime 시작 시 34회 중 1회 프레임 0~6 누락.
2. **`O-31` (WP9)**: Gateway lockstep Core overrun 증가(37차 release 87·90건).
3. **`O-43` (WP3·WP4)**: 1 Hz 위상 4 Agent 밖 긴 프레임(3.3~3.8 ms, 계측 부재).
4. **`O-44` (WP1·WP4)**: 1 Hz 위상 0 Agent 밖 긴 프레임(5.4~6.2 ms, 계측 부재).
5. **`O-54` (WP9 → `OPN-095`)**: 늦게 합류한 Gateway의 기존 작업 상태·미결 승인 요청 미전달.

---

## 4. 우선순위별 실행 로드맵

### P0 — 즉시 정합 (베이스라인 확정 단계에서 수행)
1. **단일 브랜치 통합**: 미병합 `claude/qa-p6-gateway-8256f7` 병합 및 보조 워크트리·브랜치 정리 → **완료 (`86c434d`)**.
2. **코드 결함 수정 및 단위 시험 보강**:
   - `payload/`: NaN 조준점 FPV 발사 차단, 비유한 센서/재머 명령 방어, 100발 ID 32자 초과 방어, `GimbalPointing` 3모드 단위 시험(`TC-PAY-019`) 추가
   - `dynamics/`: `set_param()` `min_speed_mps <= max_speed_mps` 검증 및 `TC-DYN-017` 추가
   - `core/`: `integrate_frame()` 살상 엔티티 선(先) 비활성화, `RunSpec.duration_s` 자동 종료 구현 및 `TC-CORE-048` 추가
   - `gateway/`: `_notify_rejected()` `MA_MissionPlan` 거부 통지 구현 및 `test_qa29.py` 검증 보강
   - `ui/` & `ui/monitor/`: `ParamPanel`/`FaultPanel`/`Toolbar` 재생 중 비활성화, Monitor 프로토콜 불일치 무한 재접속 중단, `EchoPanel` `publisher` 표시 및 `txIndex` 충돌 해소
   - `examples/plugins/`, `scripts/`, `api/python/`, `qa/`: `patrol.py` `CommandIds` 적용, `run_p0_demo.py` `bridge=`·`swarm_api.geo` 반영, `make_s2_composite_tiles.py` 실패 종료코드 `1`, `api/python/pyproject.toml` `0.24.0` 동기화, `qa/run_qa.py`·`qa/conformance/run.py` 실패 시 종료코드 `1` 및 `static.py` `onboard_batch/` 반영 *(참고: `triplets/x64-windows-cxx20.cmake`의 `VCPKG_C_FLAGS`는 vcpkg가 `VCPKG_CXX_FLAGS`와 쌍으로 요구하므로 기존 설정 유지)*
3. **문서·계약·추적표 일괄 정합**: `docs/00_core/03_traceability.md`(`REQ-PRF-002` `구현중` 정정 및 누락 ID 보완), `docs/00_core/10_contracts.md`, `docs/10_architecture/40_overview.md`, `docs/10_architecture/43_architecture_views.md`, `docs/10_architecture/44_standards_conformance.md`, `docs/10_architecture/48_agra_test_harness.md`, `docs/00_core/31_doc_changelog.md`, `README.md` 및 주요 매뉴얼 불일치 교정.

### P1 — 단기 과제 (의사결정 확정 및 검증 보강)
- 운용 시나리오 S1~S6 완결용 4대 OPN(`OPN-080`~`083`) 및 표준·Gateway OPN(`OPN-092`, `095`, `096`, `CR-GW-004`) 결정
- S1~S6 실기동 JSON, 적 MA(`DEC-017`), 다중 GCS 시나리오 작성 및 `DEC-106`/`DEC-107`/AAM·FPV QA 통합 시험 추가
- `swarm_datalink --terrain-dem` 연결, `swarm-scenario validate`와 Core 적재 규칙 일치화, GitHub Actions CI/CD 구축

### P2 — 중장기 로드맵
- **P3 완결**: 5·6-DoF(Aerosonde) (`Q7`·`Q8` 선행 결정)
- **UI 완결**: GUI 시나리오 편집기(`REQ-CFG-001`), 짐벌 카메라 UI(`REQ-UI-007`), RBAC(`DEC-020`), `ui/shared/`(`OPN-032`)
- **P4 / P7 / P8 / 외부 연동**: 4대 PC 300대 분산 실행, `OPN-034`, `flocking` 100대 성능, 공식 A-GRA L1·DDS(`DEC-099`), PX4/ArduPilot SITL, HLA/DIS(`OPN-035`)

# SwarmFlSim 릴리스 노트 (`0.27.0 → 0.28.0`) 및 브랜치 통합 준비서

- **기준 브랜치**: `wp0-contracts` (계약 버전 `0.28.0`, 기준일 2026-12-25, 기준 커밋 `407bbc7` + 본 마감 커밋)
- **대상 범위**: `0.27.0` 릴리스 마감(`1a19c95`) 이후 OpenArsenal 외부 표준 실증·가이드(`0f81602`~`acc7fda`), 계약 `0.28.0` 통합(`d81c32e`~`e9ea546`), 4대 미완료 요구사항(`REQ-DYN-001`, `REQ-NET-001`, `REQ-PRF-002`, `REQ-STD-001`) 전수 종결, 운용 시나리오 `46/46 = 100%` 달성 및 44차 QA·표준 적합성 Run #21 최종 마감 요약
- **관련 기준 문서**: [02_registry.md](../00_core/02_registry.md) (`DEC-141`), [03_traceability.md](../00_core/03_traceability.md), [10_contracts.md](../00_core/10_contracts.md), [21_qa_report.md](21_qa_report.md) (§53), [45_standards_report.md](../10_architecture/45_standards_report.md) (Run #21), [47_conformance_history.md](../10_architecture/47_conformance_history.md), [51_scenario_feasibility.md](51_scenario_feasibility.md), [54_release_notes_v027.md](54_release_notes_v027.md), [COMPLIANCE.md](../../COMPLIANCE.md), [56_oms_service_contract.md](56_oms_service_contract.md)

---

## 1. WP0 계약 변경 요약 (`0.27.0 → 0.28.0`)

| 버전 | 주요 결정 | 스키마·키·API 변경 (하위 호환성) | 관련 ID |
|---|---|---|---|
| **`0.28.0`** | `DEC-141` (`d81c32e`) | • `vi.proto`: `NavigationReport`에 `uci_also: "PositionReport"` 추가, `FlightCapability`에 `uci_also: "MA_FlightCapabilityStatus"` 추가, `SystemStatus`에 `uci_also: "SubsystemStatus"` 추가<br>• `c2.proto`: 기체 측 DMS 데이터 전송·수신 STD 메시지 `DataPayloadTx`(`MA_TxDataPayloadCommand`, C2) 및 `DataPayloadRx`(`MA_RxDataPayload`, C2) 추가, `onboard/<id>/DataPayloadRx` 기체 내부 전달 규칙 고정<br>• `sim.proto` 및 `api/*/keys.*`: late-join Gateway 합류 복구(`O-54`, `OPN-095`)용 `AgentStateSnapshot` 및 Queryable 키 `sim/ctrl/agent_state`(`SIM_CTRL_AGENT_STATE`/`kSimCtrlAgentState`) 추가<br>• `CONTRACT_VERSION` `0.27.0 → 0.28.0` 갱신(기존 필드·키 100% 하위 호환) | `IMP-API-030`, `TC-API-015` |

---

## 2. 주요 신규 기능 및 보강

### 2.1 Gateway 실질 격차 해소 · C1 집계 정합 · `O-53`/`O-54` 근본 보강 (`DEC-141`, `DEC-109`)
- **이기종 LA-CAL 서버(`oms-da-cal`) 호환 프로파일 (`IMP-GW-052`, `TC-GW-087`, `ffa37cb`)**: CLI `--lacal-profile default|oms-da-cal` 추가. `oms-da-cal` 지정 시 미지정 인자에 `--envelope on`, `--inbound-topic <prefix>.c2.in`, `--lacal-admin none`을 자동 적용(명시적 CLI 인자 우선).
- **상태·능력 `uci_also` 보고 3종 추가 (`IMP-GW-053`, `TC-GW-088`, `ffa37cb`)**: `StandardPositionReportConverter`(`PositionReport`), `FlightCapabilityStatusConverter`(`MA_FlightCapabilityStatus`), `SubsystemStatusConverter`(`SubsystemStatus`, 하위시스템별 다중 발행 및 `RetainedReports`/`LatestValues` `SubsystemID.UUID`별 키 분리) 구현 및 6.0a XSD 검증.
- **기체 측 DMS `DataPayloadTx` 외부 변환 (`IMP-GW-054`, `TC-GW-089`, `ffa37cb`)**: `DataPayloadTx` → `MA_TxDataPayloadCommand` 변환기 구현(내부 ASCII `MA_SystemNotification` XML XSD 검증 및 `EncodedPayload` hex 수록, `Gateway.outbound` 이중 봉투 래핑 방지).
- **Gateway RBAC 캐시·인가 (`IMP-GW-055`, `TC-GW-090`, `ffa37cb`)**: `MA_OperatorRole`·`MA_Authorization` 수신 캐시 및 `RbacPolicy`(`Precedence` 순 평가, `PackageAuthorization`/`ByRequirementExecution`/`ByPlanActivation`/`ByOperatorRequest`/`AuthorizedTime`)와 `--rbac-enforce` 토글 구현(미인가 시 `rbac_denied` 카운트 및 `MA_CommErrorReport` 발행).
- **실행 중 합류(`O-54`) 스냅샷 복구 (`IMP-GW-056`, `TC-GW-091`, `ffa37cb`)**: `Gateway.start()`에서 `sim/ctrl/agent_state` 조회(`AgentStateSnapshot`), GCS 필터링 및 이미 관측된 `ApprovalRequest`·동일 상태 `TaskStatus` 중복 발행 방지(`O-54` 해소).
- **첫 `rx` 시 시나리오 온디맨드 1회 조회 및 적합성 하네스 직결 (`IMP-GW-057`, `TC-GW-092`, `e9ea546`)**: Gateway가 Core보다 먼저 기동해 초기 5회 조회가 만료된 뒤 첫 `rx`가 `sim/ctrl/scenario` 구독보다 먼저 도착해도 `_ensure_scenario_once()`로 1회 동기 조회해 `first_message` 벽시계 폴백(`O-53`)을 방지(InMemory + 실제 Zenoh 두 세션 `_on_sample` 콜백 스레드 비데드락 검증). `qa/conformance/harness_run.py`에서 `late_gw=False`일 때 Core에 Gateway 리슨 포트 직결 추가.
- **표준 적합성 C1 7열 집계 정합 (`ffa37cb`)**: `qa/conformance/judges.py`·`static.py`의 C1 집계 수정으로 기존 31건 중복 집계 버그를 해소해 잔여 `미구현`을 정확히 **2건**(`StrikeConsentRequest`, `MA_MessageAcknowledgmentConfigurationRequest`)으로 정합화.

### 2.2 Agent · Algorithms S6-8 기체 DMS 전송 및 `O-54` Queryable (`DEC-141`, `7f40ca3`)
- **S6-8 기체 측 DMS 탐색 결과 전송 (`IMP-AGT-080`, `TC-AGT-188`~`189`, `TC-QA-237`)**:
  - `agent/`: `C2Port`/`P2PPort` `DataPayloadTx` 송신 및 수신 측 `DataPayloadRx` 변환·`onboard/<id>/DataPayloadRx` 기체 내부 발행·MA inbox 전달 구현.
  - `algorithms/`: 공용 `TaskPilot`(`waypoint`·`formation` 리더)의 `SearchArea` 수행 중 최초 표적 탐지/융합 시(`detection`) 및 구역 탐색 완료 시(`completed`) `c2_pb2.DataPayloadTx`(`content_type="application/vnd.swarm.search-result+json"`)를 C2 포트로 GCS에 전송.
  - `qa/test_ops_e2e_c.py` S6 풀스택 E2E에서 실증 통과해 [51_scenario_feasibility.md](51_scenario_feasibility.md)의 S6 수행률 **9/9 = 100%**, 전체 **46/46 = 100%** (UI 26/26 = 100%) 달성.
- **Agent `sim/ctrl/agent_state` Queryable (`IMP-AGT-081`, `TC-AGT-190`)**: `AgentRuntime`이 `sim/ctrl/agent_state` 조회에 현재 호스팅 기체의 진행 중 `TaskStatus`·미결 `ApprovalRequest` 스냅샷(`AgentStateSnapshot`)을 반환하도록 구현(InMemory + Zenoh threaded 및 Win↔WSL2 late-join E2E `TC-QA-240` 검증).

### 2.3 6-DoF Aerosonde 300기 ≥ 1.0×RT 최적화 및 검증 (`REQ-PRF-002`, `5c33769`)
- **C++ Core 6-DoF 병렬 RK45 적분 (`IMP-CORE-037`, `TC-CORE-054`)**: `SimCore` 6-DoF 동역학 적분 루프를 `std::async` 워커로 병렬화하고 엔티티별 독립 상태 쓰기를 보장해 `N=64` Aerosonde + `ENGINE` 고장 50프레임 2회 실행 `TruthFrame` 비트 단위 결정성(`DEC-005`) 검증.
- **Python 6-DoF 제어기 핫패스 최적화 (`IMP-AGT-082`)**: `dof6_control.py`·`dof6_fa.py`의 삼각함수·관성·유도 계산 핫패스 최적화.
- **대규모 6-DoF 실측 (`qa/test_dof6_300_perf.py`, `TC-QA-241`, AC 전원 단독 `K=6` 샤딩)**: `N=100` **4.12×RT**(`4.85 ms/frame`), `N=200` **1.98×RT**(`10.08 ms/frame`), **`N=300` 1.09×RT**(`18.31 ms/frame ≤ 20.0 ms`, NaN 0, 전원 생존) 달성으로 `REQ-PRF-002` **`검증완료`** 종결.
- **기존 6-DoF 성능 시험 포트 할당 보강 (`qa/test_dof6_swarm_perf.py`, 본 커밋)**: 순차 포트 충돌을 유발하던 `_free_port_block()`을 동시 바인딩 `_free_ports(count)`로, `_stop_procs()`를 `p.kill()` + `p.wait()`로 통일하고 재실측(`TC-QA-229` 3/3 passed: `N=10` **9.63×RT**, `N=20` **7.32×RT**, Part 1 `det=EXACT`).

### 2.4 WSL2 네이티브 Linux 빌드 및 Windows↔WSL2 양방향 분산 E2E (`REQ-NET-001`, `2750cad`)
- **WSL2 `Ubuntu-24.04` 네이티브 `linux-release` 빌드**: GCC + Ninja + Zenoh 1.10.2 + MCAP + `-DSWARM_REQUIRE_ZENOH=ON` 무오류·무경고 빌드 및 `ctest` **99/99 통과 (`5.17 s`)**.
- **이종 OS 양방향 분산 E2E (`qa/test_net_wsl_distributed.py`, `TC-QA-240`)**: `--no-multicast` TCP/IP(`eth0 172.19.148.254`) 경계에서 2회 연속 **2/2 passed** (`40.12 s` / `42.73 s`, 고아 프로세스 0건)로 `REQ-NET-001` **`검증완료`** 종결:
  - 시나리오 A: Windows(`msvc-release` Core+Datalink+C2/WS) ↔ WSL2(Agent+Bridge+LA-CAL+late-join Gateway `DEC-109`/`O-54` 복구).
  - 시나리오 B: WSL2 네이티브 Linux C++(Core+Datalink) ↔ Windows(Agent).

### 2.5 OpenArsenal 외부 표준 실증 · 공식 적합성 선언 · 도구 가이드 (`0f81602`, `04513ce`, `f57a51b`, `acc7fda`)
- **공식 적합성 선언서 및 OMS 계약서 작성**: [COMPLIANCE.md](../../COMPLIANCE.md) 및 [56_oms_service_contract.md](56_oms_service_contract.md)(발행 27흐름·수신 10흐름, Tier 1 자가 평가표) 작성 및 `0.28.0` 현행화.
- **OpenArsenal 4개 외부 실증 완료 (`DEC-114` 격리 원칙 준수)**:
  - P3 공식 LA-CAL 하네스(`la-cal-harness v2026.11.01`, `ead9d6a1`) vs `third_party/agra_lacal`: `standard` **72/72**(`48/48` 변형), `exhaustive` **72/72**(`395/395` 변형), `CERT LACAL-000001~014` **14/14 PASS**.
  - P2 이기종 공식 LA-CAL 서버(`oms-da-cal v1.0.0`, Go/NATS) ↔ `SwarmFlSim Gateway`: OWP 1.0 왕복 송신 **4/4** + 수신 **2/2**, 오류 0건.
  - P4-b `uci-prisma 1.0.0` Docker XSD 시각화(`A-GRA_MessageDefinitions_v6_0_a.xsd` `6,795`개 파일 빌드 `exit 0` 확인 후 임시 삭제) 및 실화면 캡쳐 기반 국문 사용 가이드([57_uci_optic_guide.md](57_uci_optic_guide.md), [58_uci_prisma_guide.md](58_uci_prisma_guide.md)) 작성.
- **CI 안정화 (`f57a51b`)**: `agent/tests/test_agent_runtime.py` 및 `api/python/tests/test_open_bus.py` Zenoh 구독 준비 레이스 2건 선제 조치 및 CI 실패 요약 가시성(`--tb=short -ra`) 보강.

---

## 3. 최종 통합 검증 요약표 (2026-12-25)

| 검증 계층 | 명령 / 범위 | 결과 | 소요 / 핵심 수치 |
|---|---|---|---|
| **Gate 1 — C++20 (`msvc-release`)** | `ctest --preset msvc-release --output-on-failure` | **99 / 99 통과** | `13.69 s` · `TC-CORE-054`, `swarm_core_zenoh_tests` 포함 |
| **Gate 2 — Python 코어 패키지** | `pytest api/python/tests scenario/tests agent/tests algorithms/tests bridge/tests -q` | **509 / 509 통과** | `243.86 s` · `0 failed, 0 skipped` (`TC-API-015`, `TC-AGT-188~190` 포함) |
| **Gate 3 — Gateway 단위** | `pytest gateway/tests -q` | **244 passed, 1 skipped** | `32.09 s` · `0 failed` (`TC-GW-001~092`, Zenoh 비데드락 포함) |
| **Gate 4 — 적합성 도구 단위** | `pytest qa/conformance/tests -q` | **140 / 140 통과** | `12.95 s` · `0 failed` (Run #20→Run #21 `O-53` 해소 이력 검증 포함) |
| **Gate 5 — 운용 시나리오 8종 E2E** | `pytest qa/test_ops_e2e_a.py qa/test_ops_e2e_b.py qa/test_ops_e2e_c.py -q` | **8 / 8 통과** | `416.52 s` · S1~S6·Red MA·Multi-GCS, S6-8 DMS 포함 (**46/46 = 100%**) |
| **표준 적합성 실기동 (Run #21)** | `qa/conformance/run.py --out qa/out/conformance/2026-12-25-v028-run21 --repeat 1` | **C1~C6 통과 / C7 정보** | `111 s` · `XSD 860`, 대응 UCI `35`(`구현·시험됨 32 / 기체 내부 6 / 부분 5 / 미구현 2`), C2 `10,466`건 실패 `0`, C3 `0 rad`·`epoch_changed=0`·`scenario`, 미분류 실패 `0` |
| **WSL2 Linux 빌드 & 분산 E2E** | WSL2 `ctest` (`/home/user/build-linux-release`) + `pytest qa/test_net_wsl_distributed.py -s` | **99/99 + 2/2 통과** | Linux CTest `5.17 s` · `TC-QA-240` 2회 연속 통과(`40.12 s` / `42.73 s`), 고아 프로세스 0 |
| **6-DoF 300기 대규모 성능** | `pytest qa/test_dof6_300_perf.py -s` (`K=6`, AC 단독) | **3 / 3 통과** | `TC-QA-241` · `N=100` **4.12×RT**(4.85 ms), `N=200` **1.98×RT**(10.08 ms), `N=300` **1.09×RT**(18.31 ms) |
| **6-DoF 군집·무장 통합 & 성능** | `pytest qa/test_dof6_swarm_perf.py -s -q` (포트 할당 보강 후) | **3 / 3 통과** | `21.04 s` · `TC-QA-229` · Part 1 `2200`프레임 `wall=4.16 s` `kills=['air-001','tgt-001']` `det=EXACT`; `N=10` **9.63×RT**(2.08 ms, Core 14.4%/Agent 83.1%), `N=20` **7.32×RT**(2.73 ms, Core 18.8%/Agent 80.6%) |

---

## 4. `wp0-contracts` 커밋 이력 및 잔여 의도적 보류 항목

### 4.1 주요 로컬 커밋 요약 (`0.27.0` 마감 → `0.28.0`)
- `0f81602`: 공식 표준 적합성 선언서([COMPLIANCE.md](../../COMPLIANCE.md)), OMS Service Contract([56_oms_service_contract.md](56_oms_service_contract.md)) 및 `la-cal-harness v2026.11.01` P3 실증 반영
- `04513ce`: OpenArsenal Stage 3 증빙 반영(P2 `oms-da-cal v1.0.0` 왕복, P4-b `uci-prisma` XSD 빌드, P4-a `uci-optic` 제외, P1 `a-gra-test-harness v6.0` 공개 이미지 부재 차단 기록)
- `f57a51b`: CI Zenoh 구독 준비 레이스 2건 조치 및 pytest 실패 요약 출력 보강
- `acc7fda`: UCI OPTIC([57_uci_optic_guide.md](57_uci_optic_guide.md))·Prisma([58_uci_prisma_guide.md](58_uci_prisma_guide.md)) 실화면 캡쳐 8종 기반 국문 사용 가이드 작성
- `d81c32e`: `IMP-API-030` — 계약 `0.28.0` 스키마·키 확장(`PositionReport`/`MA_FlightCapabilityStatus`/`SubsystemStatus` `uci_also`, `DataPayloadTx`/`DataPayloadRx`, `AgentStateSnapshot`, `sim/ctrl/agent_state`, `DEC-141`)
- `ffa37cb`: `IMP-GW-052~056` — Gateway `--lacal-profile oms-da-cal`, 상태/능력 3종, `DataPayloadTx`, RBAC 캐시/인가, `O-54` 복구 및 C1 7열 집계 수정
- `7f40ca3`: `IMP-AGT-080~081` — S6-8 기체 DMS 데이터 전송(`TC-AGT-188~189`, `TC-QA-237`) 및 `sim/ctrl/agent_state` Queryable(`TC-AGT-190`)
- `5c33769`: `IMP-CORE-037`, `IMP-AGT-082`, `TC-CORE-054`, `TC-QA-241` — 6-DoF 병렬 RK45·제어기 최적화 및 `N=300` **1.09×RT** 달성(`REQ-PRF-002` 종결)
- `2750cad`: `TC-QA-240` — WSL2 `linux-release` CTest 99/99 및 Windows↔WSL2 이종 OS 양방향 분산 E2E(`REQ-NET-001` 종결)
- `e9ea546`: `IMP-GW-057`, `TC-GW-092` — Gateway 첫 `rx` 시 시나리오 온디맨드 1회 조회 및 적합성 하네스 Core-Gateway 직결 보강(`O-53` 해소)
- `407bbc7`: 44차 QA 보고서([21_qa_report.md](21_qa_report.md) §53), 표준 적합성 Run #21([45_standards_report.md](../10_architecture/45_standards_report.md), [47_conformance_history.md](../10_architecture/47_conformance_history.md)), 운용 시나리오 `46/46 = 100%`([51_scenario_feasibility.md](51_scenario_feasibility.md)), `COMPLIANCE.md`/`docs/56`, 추적 매트릭스([03_traceability.md](../00_core/03_traceability.md)) 전항목 **`검증완료`** (`구현중` 0건) 갱신
- *(본 마감 커밋)*: 계약 `0.28.0` 릴리스 노트([59_release_notes_v028.md](59_release_notes_v028.md)), `docs/00_core/31_doc_changelog.md` 갱신 및 `qa/test_dof6_swarm_perf.py` 포트 할당·종료 보강(`TC-QA-229` 3/3 재확인)

### 4.2 잔여 의도적 보류 항목 및 통합 체크리스트
| 구분 | 결정 / ID | 내용 |
|---|---|---|
| **내부 Zenoh 유지 (DDS 미사용)** | `DEC-002`, `DEC-099` | 내부 시뮬레이션 버스는 Zenoh 전용(`open_bus` ASB). 공식 A-GRA L1 전면 준수(DDS)는 주장하지 않음 |
| **6.0a XSD 오상속 버그 & 잔여 STD 2종** | `DEC-130`, `DEC-131`, `DEC-140` | `MA_MessageAcknowledgmentConfigurationRequest`(6.0a XSD 업스트림 오상속 결함으로 보류, 경계 오류는 `MA_CommErrorReport`로 충족) 및 `StrikeConsentRequest`(타격 승인은 `MA_ApprovalRequest`/`Status`로 충족) 2종 미구현, `MA_PlanModificationRequest`(`OPN-087`) 보류 |
| **5-DoF 모델 제외** | `DEC-137` | 2-DoF/3-DoF(질점) + 6-DoF(Aerosonde 강체) 체계로 `REQ-DYN-001`·`002` 완결, 5-DoF는 의도적 보류 |
| **UI 브라우저 직접 버스 금지** | `DEC-027`, `DEC-132` | 브라우저는 WebSocket 브리지로만 버스에 연결하며, `ui/src/shared/` 공용화·편집기 구조 유지 |
| **A-GRA 공식 시험 하네스 (`v6.0`)** | `DEC-114`, `OPN-088` | 공개 Git에 `Dockerfile`·`*.tar`·Releases 첨부 자산이 없어 사전 배포 아카이브 별도 입수 시 로컬 격리 실행([48_agra_test_harness.md](../10_architecture/48_agra_test_harness.md)) |
| **열린 QA 관찰 2건 (낮음)** | `O-30`, `O-31` | 전체 결함 40건 중 미해소 0건. 관찰 54건 중 해소 28·결정됨 24·열림 2건(`O-30` realtime 전체 구성 간헐 1/34, `O-31` Gateway lockstep `overruns=1`/`gap_frames=0`) |

- [x] `proto/` ↔ C++/Python 생성 코드 및 `CONTRACT_VERSION == "0.28.0"` 정합 확인
- [x] Distribution D 비공개 문서 내용 미혼입 확인(공개 XSD·Distribution A 기준)
- [x] 추적성·등록부 전수 종결: 미결정 `OPN` **0건**, 요구사항 `REQ` **전항목 `검증완료`** (`구현중` **0건**), 운용 시나리오 **46/46 = 100%** (UI 26/26 = 100%)
- [x] 최종 통합 게이트(Gate 1~5) + Run #21(C1~C6 통과) + WSL2 `linux-release` 99/99 + `TC-QA-240` 2/2 + `TC-QA-241` 3/3 + `TC-QA-229` 3/3 전수 통과
- [ ] **원격 저장소 푸시(`git push`) 및 `main` 병합**: 저장소 작업 규칙에 따라 에이전트는 로컬 커밋까지만 수행하며, 원격 저장소 `git push` 및 PR/브랜치 통합은 사용자가 직접 검토 후 수행한다.

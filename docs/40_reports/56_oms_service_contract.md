# OMS v2.5 Service Contract — `swarm_gateway`

- **문서 성격**: `OMS Standard v2.5` (`OMSC-STD-001 RevM`) 및 `Service Contract Template` (`OMSC-TMP-003 RevM`, 2026-01-22, Distribution Statement A) 구조에 맞춘 `SwarmFlSim` 외부 연동 서비스 계약서
- **서비스 식별자 (`Service ID`)**: `swarm_gateway` (UUID: `6c0b0f8e-3d2a-4f1b-8e47-91a3c5d7e201`, 설정 파일 [gateway/config/lacal_server.yaml](../../gateway/config/lacal_server.yaml))
- **계약 버전**: `0.28.0` (`swarm_api.CONTRACT_VERSION`, 기준일 2026-12-25, `DEC-141`)
- **적용 표준**: OMS v2.5 (`OMSC-SPC-013 RevB`, OWP 1.0 & OMS JSON), A-GRA 6.0a 공개 XSD (`006.0.ASK`), UCI v2.5 패턴(`UNIS`)
- **관련 문서**: [COMPLIANCE.md](../../COMPLIANCE.md) · [02_registry.md](../00_core/02_registry.md) · [44_standards_conformance.md](../10_architecture/44_standards_conformance.md) · [45_standards_report.md](../10_architecture/45_standards_report.md) · [55_open_arsenal_guide.md](../10_architecture/55_open_arsenal_guide.md) · [42_user/09_gateway.md](../20_manuals/42_user/09_gateway.md)

> [!NOTE]
> **비독점·공개 기준 고지**: 이 문서는 공개(Distribution A) OMS v2.5 템플릿과 공개 A-GRA 6.0a XSD(`006.0.ASK`)만을 근거로 작성되었으며, 독점 구현 상세나 배포 제한 문서를 포함하지 않는다. `SwarmFlSim`은 "A-GRA 6.0a 공개 XSD 및 LA-CAL 외부 경계 준수 / 구조 준용"을 목표로 하며, 공식 A-GRA L1 전면 준수(DDS 미충족, `DEC-099`)나 AMS-GRA 준수(`DEC-093`)를 주장하지 않는다.

---

## 1. 개요 (Overview — `OMSC-TMP-003` §1)

### 1.1 서비스 목적 및 경계
`swarm_gateway`는 `SwarmFlSim` 내부 Zenoh 버스(`open_bus`, `DEC-026`)와 외부 OMS Language-Agnostic CAL(LA-CAL) 서버(`third_party/agra_lacal`, `DEC-068`·`DEC-069`) 사이를 중계하는 **단일 외부 표준 경계 서비스**다.

- **내부 경계 (SwarmFlSim)**: `swarm/<gcs>/rx/**` 구독(보고 수신), `swarm/<gcs>/tx/c2/**`·`tx/mp/**` 발행(외부 명령 전달), `sim/ctrl/scenario` 읽기 전용 구독·조회(`DEC-096`·`DEC-109`·`IMP-GW-057`), `sim/ctrl/agent_state` 조회(`O-54`, `DEC-141`, `IMP-GW-056`). `truth/**` 및 `onboard/**`에는 일체 접근하지 않는다(`DEC-013`).
- **외부 경계 (OMS LA-CAL)**: `OMSC-SPC-013 RevB` OWP 1.0 WebSocket(`ws://127.0.0.1:8765`, 서브프로토콜 `owp`) + OMS JSON으로 `A-GRA_MessageDefinitions_v6_0_a.xsd`(`006.0.ASK`) 검증을 통과한 **STD 메시지만** 양방향 교환한다. 내부 `EXT`·`SIM` 메시지는 외부로 내보내지 않는다(`DEC-014`).

### 1.2 참조 문서 (`OMSC-TMP-003` §1.1)
| 문서 번호 / 경로 | 제목 | 버전 |
|---|---|---|
| `OMSC-STD-001` | Open Mission Systems (OMS) Standard | v2.5 (RevM) |
| `OMSC-SPC-001` | OMS CAL Specification | v2.5 (RevL) |
| `OMSC-SPC-013` | OMS Language-Agnostic CAL (LA-CAL) Specification | v2.5 (RevB, OWP 1.0) |
| `OMSC-TMP-003` | OMS Service Contract Template | v2.5 (RevM) |
| `OMSC-CHK-005` | OMS Service Checklist (`18_1_OMSC-CHK-005`) | v2.5 (RevM) |
| `A-GRA_MessageDefinitions_v6_0_a.xsd` | A-GRA 6.0a Public Message Definitions Schema | `006.0.ASK` (Dist A) |
| `UCI-SPC-002` | UCI Normalized Interface Specification (UNIS) | v2.5 / v2.6 (Dist A) |

### 1.3 OMS 실행 환경 및 전송 규격 (`OMSC-TMP-003` §1.2~§1.11)
| 항목 | 규격 값 | 근거 |
|---|---|---|
| **CAL 계열** | Language-Agnostic CAL (LA-CAL) | `OMSC-SPC-013 RevB`, `DEC-069` |
| **전송 프로토콜** | WebSocket (`Sec-WebSocket-Protocol: owp`), OWP `1.0` | `gateway/config/lacal_server.yaml` |
| **기본 포트** | OWP `127.0.0.1:8765`, CAL Server 관리(그래프) `127.0.0.1:8766` | `lacal_server.yaml`, `DEC-089` |
| **직렬화 포맷** | OMS JSON (공개 XSD `006.0.ASK` 양방향 검증) | `OmsJsonCodec` (`IMP-GW-001`) |
| **외부 교환 봉투** | 기본 켬(`--envelope on`, `DEC-111`): 송신 `MA_TxDataPayloadCommand`, 수신 `MA_RxDataPayload` (ASCII + `hexBinary` XML, `SpecificDestinationID` 필터링). 끔(`--envelope off`) 시 `lacal_server_raw.yaml` 사용. 이기종 서버(`oms-da-cal`)용 단축 프로파일 `--lacal-profile oms-da-cal`(`IMP-GW-052`) 제공 | `IMP-GW-036`, `IMP-GW-052`, `DEC-111`, `DEC-141` |
| **허용 토픽 네임스페이스** | `swarm.*` (`swarm.vi`, `swarm.c2`, `swarm.p2p`, `swarm.ms`, `swarm.mp`) | `allowed_topics: ["swarm.*"]` |
| **비-OMS 데이터 전송 / 특수 신호** | 해당 없음 (대용량 비-OMS 파일 전송·하드웨어 이산 신호 미사용) | `OMSC-CHK-005` N/A |
| **알려진 제약 (`Known Limitations`)** | ① DDS 미사용(`DEC-099`) ② 재기동 시 약 1.1 s 구간(SUB 전) 외부 PUB 손실 가능(외부 C2 재송신 책임, `O-13`) ③ 잔여 미구현 STD 2종: `StrikeConsentRequest` 및 `MA_MessageAcknowledgmentConfigurationRequest`(6.0a XSD 오상속 버그로 보류, `DEC-130`·`DEC-140`) | [COMPLIANCE.md](../../COMPLIANCE.md) §3 |

---

## 2. 생명주기 관리 (Lifecycle Management — `OMSC-TMP-003` §2)

| 단계 | 동작 규격 | 근거 |
|---|---|---|
| **배포 (`Packaging`)** | Python 3.12 (`uv` 워크스페이스 통합, `DEC-125`), 진입점 `uv run python -m swarm_gateway` | `IMP-GW-012`, `DEC-125` |
| **초기화 (`Initialization`)** | ① `open_bus` 연결 → ② LA-CAL OWP `INIT` 핸드셰이크 → ③ XSD 적재 **전** 외부 명령 `SUB` 선등록 + `PreReadyInbox`(최대 256건) 보관(`IMP-GW-034`) → ④ `A-GRA_MessageDefinitions_v6_0_a.xsd` 적재 → ⑤ Core `sim/ctrl/scenario` 조회(`DEC-109`, 기본 5회 + 미수신 첫 `rx` 시 온디맨드 1회 조회 `IMP-GW-057`)로 알려진 기체·UCI 기준 시각(`epoch_utc_us`, `DEC-098`) 확정 및 Agent `sim/ctrl/agent_state` 조회(`O-54`, `IMP-GW-056`)로 미결 승인·진행 작업 상태 스냅샷 복구 → ⑥ `1.5 s` settle 후 `ready` | `IMP-GW-033`~`035`, `IMP-GW-056`~`057` |
| **늦은 구독 복구 (`Late-Join`)** | 변화 보고(기체 상태·하위시스템 상태·비행 능력/상태·장비 활동·적재·작업 상태) 마지막 값을 최대 4,096건 보관하고, CAL Server 관리 포트 `/graph/events`로 새 외부 구독 감지 시 1회 재발행(`DEC-089`). 또한 실행 중 합류한 Gateway는 `sim/ctrl/agent_state` 조회(`O-54`, `DEC-141`, `IMP-GW-056`)로 합류 전 진행 중 `TaskStatus`·미결 `ApprovalRequest`를 복구한다 | `IMP-GW-024`, `IMP-GW-025`, `IMP-GW-032`, `IMP-GW-056` |
| **재시작 / 종료 (`Restart/Shutdown`)** | 정상 종료 시 WebSocket·버스 핸들 해제. 재기동 시 메모리 캐시(`RetainedReports`, `CommandStateGate`, `MA_Task`/`MA_RoutePlan`/`RbacPolicy` 캐시)는 초기화되며, 시나리오 조회(`DEC-109`) 및 에이전트 상태 스냅샷 조회(`O-54`, `DEC-141`)로 기준 시각·알려진 기체·진행 작업/승인 상태를 자동 복구 | `DEC-109`, `DEC-141`, `O-13` |

---

## 3. 발행·구독 토픽 및 메시지 계약 (`OMSC-TMP-003` §3, Appendix C)

### 3.1 봉투 모드 (`--envelope on`, 기본 — `gateway/config/lacal_server.yaml`)
| 방향 | 선언 토픽 (`declared`) | 봉투 메시지 | 내부 적재 UCI 메시지 |
|---|---|---|---|
| **PUB (`swarm_gateway` → 외부)** | `swarm.vi`, `swarm.c2`, `swarm.p2p`, `swarm.ms` | `MA_TxDataPayloadCommand` | 아래 §3.2의 27개 발행 흐름 전체 (`MessageType` + 대문자 `hexBinary` ASCII XML; 기체 측 `DataPayloadTx`는 이중 래핑 방지) |
| **SUB (외부 → `swarm_gateway`)** | `swarm.c2`, `swarm.mp` | `MA_RxDataPayload` | 아래 §3.3의 10개 수신 흐름 전체 (`SpecificDestinationID` 비어 있거나 Gateway UUID 포함 시 처리) |

### 3.2 발행 메시지 계약 (`PUB`, 27흐름 — `gateway/config/lacal_server_raw.yaml`)
| L1 토픽 | UCI 메시지명 (`006.0.ASK`) | 내부 원천 (`proto` / 경계) | UCI 패턴 | 비고 |
|---|---|---|---|---|
| `swarm.vi` | `MA_NavigationReport` | `NavigationReport` | Data-1 | 모의 시각 UTC (`DEC-098`) |
| `swarm.vi` | `MA_PositionReport` | `NavigationReport` (`uci_also`) | Data-1 | 위치(rad·MSL)·속도(NED)·자세(NED→FRD, `DEC-072`) |
| `swarm.vi` | `PositionReport` | `NavigationReport` (`uci_also`) | Data-1 | 표준 위치 보고(`DEC-141`, `IMP-GW-053`) |
| `swarm.vi` | `SystemStatus` | `SystemStatus` | Status-1 | 변화 보고 보관(`DEC-089`) |
| `swarm.vi` | `SubsystemStatus` | `SystemStatus` (`uci_also`) | Status-1 | 하위시스템별 개별 발행·보관(`DEC-141`, `IMP-GW-053`) |
| `swarm.vi` | `MA_FlightCommandStatus` | `FlightCommandStatus` | Command-2 | 터미널 상태 게이트(`DEC-097`) |
| `swarm.vi` | `MA_FlightCapability` | `FlightCapability` | Data-1 | 변화 보고 보관 |
| `swarm.vi` | `MA_FlightCapabilityStatus` | `FlightCapability` (`uci_also`) | Status-1 | 비행 능력 가용 상태 보고(`DEC-141`, `IMP-GW-053`) |
| `swarm.c2` | `MA_TaskStatus` | `TaskStatus` | Status-1 | 미지 기체 거부 시 `DROPPED` 통지(`D-35`) |
| `swarm.c2` | `MA_ApprovalRequest` | `ApprovalRequest` | ActionRequest-2 | `RespondBy` = 보고 시각 + 대기 창 |
| `swarm.c2` | `MA_PackageManagementCommandStatus` | `GroupAssignmentStatus` | Command-2 | 터미널 게이트 적용(`DEC-118`) |
| `swarm.c2` | `MA_SystemNotification` | `SystemNotification` | Data-1 | 운용 사건 알림 전용(`DEC-122`) |
| `swarm.c2` | `MA_TxDataPayloadCommand` | `DataPayloadTx` | Data-1 | 기체 측 DMS 데이터 전송(`DEC-141`, `IMP-GW-054`, 이중 래핑 방지) |
| `swarm.c2` | `QueryDataRequestStatus` | `(Gateway 직접 응답)` | DataRequest-2 | `PROCESSING`→`COMPLETED` / `REJECTED`(`DEC-112`) |
| `swarm.c2` | `MA_CommErrorReport` | `(Gateway 경계 오류 보고)` | Data-1 | 외부 입력 거부·RBAC 미인가 시 발행(`DEC-140`·`141`, `--no-comm-error-report` 토글) |
| `swarm.p2p` | `MA_PackagePartnerStatusReport` | `PeerStatus` | Data-1 | 피어 상태 보고 |
| `swarm.p2p` | `MA_PositionReport` | `PeerStatus` (`uci_also`) | Data-1 | 피어 운동 상태(`DEC-072`) |
| `swarm.p2p` | `MA_LeaderUpdateRequest` | `LeaderUpdate` | ActionRequest-2 | 리더 변경 보고 |
| `swarm.p2p` | `MA_Entity` | `TrackShare` | DataRecord-1 | COP 탐지 공유(`DEC-088`, `--codes` 분류) |
| `swarm.p2p` | `MA_RaftVoteRequest` | `RaftVoteRequest` | ActionRequest-2 | P2P Raft 투표 요청(`DEC-115`) |
| `swarm.p2p` | `MA_RaftVoteRequestStatus` | `RaftVoteResponse` | ActionRequest-2 | P2P Raft 투표 응답(`DEC-115`) |
| `swarm.p2p` | `MA_RaftAppendEntriesRequest` | `RaftAppendEntries` | ActionRequest-2 | P2P Raft 하트비트/로그(`DEC-115`) |
| `swarm.ms` | `PO_Activity` | `SensorActivity` | Data-1 | 카메라 FOV·LOS 지향 활동 |
| `swarm.ms` | `EA_Activity` | `JammerActivity` | Data-1 | 재밍 활동 |
| `swarm.ms` | `StrikeActivity` | `StrikeActivity` | Data-1 | `MunitionInFlight.TimeToImpact`(`DEC-124`) |
| `swarm.ms` | `StoreLoadoutConfiguration` | `StoreLoadout` | Data-1 | 무장 잔량(`--codes` Hardpoint 지원, `IMP-GW-040`) |
| `swarm.ms` | `MA_WEZ` | `WeaponEngagementZone` | Data-1 | 6종 사거리·`TimeToRelease`(`DEC-119`) |

### 3.3 수신 메시지 계약 (`SUB`, 10흐름 — `gateway/config/lacal_server_raw.yaml`)
| L1 토픽 | UCI 메시지명 (`006.0.ASK`) | 내부 전달 / 처리 | 비고 |
|---|---|---|---|
| `swarm.c2` | `MA_TaskCommand` | `tx/c2/TaskCommand` | 캐시된 `MA_Task`(Strike/PO/EA) 해석 + `hold`/`return_to_base`/취소 하위 호환(`DEC-139`) |
| `swarm.c2` | `MA_ApprovalRequestStatus` | `tx/c2/ApprovalResponse` | `COMPLETED`의 `APPROVED`/`REJECTED`만 수락(`DEC-075`) |
| `swarm.c2` | `MA_PackageManagementCommand` | `tx/c2/GroupAssignment` | 5종 `ChangeType`, 미지 기체 시 `REJECTED` 통지(`DEC-118`) |
| `swarm.c2` | `QueryDataRequest` | `(Gateway 내부 처리)` | 최신 캐시 조회 응답, 내부 버스 미발행(`DEC-112`) |
| `swarm.c2` | `MA_OperatorRole` | `(Gateway RBAC 캐시)` | 운용자 역할 정의 캐시(`DEC-141`, `IMP-GW-055`, 버스 미발행) |
| `swarm.c2` | `MA_Authorization` | `(Gateway RBAC 캐시)` | 역할·패키지·시간창 인가 규칙(`--rbac-enforce`, `DEC-141`, `IMP-GW-055`, 버스 미발행) |
| `swarm.mp` | `MA_MissionPlan` | `tx/mp/MissionPlan` | `RoutePlanID` + `SubPlans.TaskPlanID` 전개, `ApplicableToIDs` 4분기(`ALL`/`NON`/`PackageID`/`SystemID`, `DEC-128`·`139`) |
| `swarm.mp` | `MA_RoutePlan` | `tx/mp/RoutePlan` | rad→도 변환, `NextPathSegment` 순서 유지, 최근 1,024건 캐시(`DEC-076`) |
| `swarm.mp` | `MA_Task` | `(Gateway 내부 캐시)` | Strike·PO·EA 작업 정의 캐시(`DEC-139`, 버스 미발행) |
| `swarm.mp` | `MA_TaskPlan` | `(Gateway 내부 캐시)` | 작업 계획 캐시(`DEC-139`, 버스 미발행) |

---

## 4. OWP 1.0 · OMS JSON · 상태기계 불변식 및 보안 (`OMSC-TMP-003` §4~§6)

1. **OWP 1.0 프레임 규칙 (`OMSC-SPC-013 RevB`)**:
   - 접속 시 `Sec-WebSocket-Protocol: owp` 협상 및 `INIT`(서비스 UUID·`owp_version: "1.0"`·`schema_version: "006.0.ASK"`) 완료 후 `PUB`/`SUB`/`UNSUB`/`MSG`/`+OK`/`-ERR` 교환.
   - `accept_unknown_services: false`로 미등록 서비스 차단, 선언 밖 토픽·형식 오류는 `-ERR` 반환 및 `send_failed`/`ext_rejected` 카운트.
2. **OMS JSON & 단위/시각 규범**:
   - 모든 입출력 OMS JSON은 `A-GRA_MessageDefinitions_v6_0_a.xsd`로 왕복 검증하며, XML 비호환 제어문자를 금지(`agra_lacal` `4f77382`).
   - 각도 `rad`, 고도 `MSL`, 속도 `NED`, 자세 `NED→FRD`, UUID 32자 hex, `Timestamp = epoch_utc_us + sim_time_us`(`DEC-098`·`DEC-109`).
3. **UCI 터미널 상태 불변식 (`DEC-097`, `DEC-130`)**:
   - `Command-2` (`MA_FlightCommandStatus`, `MA_PackageManagementCommandStatus`): `{ACCEPTED, REJECTED, CANCELED}` 발행 후 동일 `CommandID` 재발행 금지(`CommandStateGate`).
   - `DataRequest-2` / `ActionRequest-2` (`QueryDataRequestStatus`, `MA_RaftVoteRequestStatus` 등): `{COMPLETED, FAILED, CANCELED, REJECTED}` 이후 동일 `RequestID` 상태 재송신 금지(`qa/conformance/judges.py` C5 검증).
4. **비-OMS 메시지 (`OMSC-TMP-003` §4)**:
   - 외부 LA-CAL 경계로 송출되는 비-OMS 메시지는 **0건**(`TC-GW-004`·`TC-GW-006`, C2 검증). 내부 시뮬레이션 `EXT`/`SIM` 메시지는 Zenoh 내부 버스에만 머무른다.
5. **사이버보안·RBAC·분류 표기 (`OMSC-TMP-003` §6)**:
   - 공개 XSD 필수 `SecurityInformation`은 모의 연구 기본값(`U`, `USA`)을 사용하며 `GatewayConfig.classification`/`owner_producer`로 설정 가능. 로컬 테스트 환경 기본 바인딩은 `127.0.0.1` 루프백 한정.
   - 계약 `0.28.0`(`DEC-141`, `IMP-GW-055`)부터 `MA_OperatorRole`·`MA_Authorization` 기반 Gateway RBAC 캐시·인가(`--rbac-enforce`, 미인가 시 `rbac_denied` + `MA_CommErrorReport`)를 지원한다.

---

## 5. OMS v2.5 체크리스트 자가 평가표 (`15_1~19_1_OMSC-CHK-*.xlsx` 기반)

OMS v2.5 공식 체크리스트 5종 중 `swarm_gateway`에 직접 해당하는 **`18_1_OMSC-CHK-005_RevM_ServiceChecklist` (Service Tier 1 요건)**을 기준으로 자가 평가한다. (`15_1` MissionPackage·`16_1` Platform·`17_1` Subsystem·`19_1` Isolator 체크리스트는 항공 탑재 하드웨어/플랫폼 조달 대상이므로 `SwarmFlSim` 소프트웨어 시뮬레이터에는 `해당없음`으로 분류한다.)

| OMS RQMT ID | 요건 주제 (`18_1_OMSC-CHK-005` Tier 1) | 판정 | SwarmFlSim 충족 근거 / 비고 |
|---|---|---|---|
| `STD-000042` | Service Contract 문서화 (`OMSC-TMP-003`) | **충족** | 본 문서(`docs/40_reports/56_oms_service_contract.md`) 및 [gateway/README.md](../../gateway/README.md) |
| `STD-000043` | OMS CAL 사용 (송수신) | **충족** | `OMSC-SPC-013 RevB` LA-CAL (`third_party/agra_lacal`, `IMP-GW-001`·`011`, `C6` 통과) |
| `STD-000044` | Tier 1 MMS 메시지 세트 구현 | **부분** | 외부 경계 대응 UCI 35 + 캐시 4 + 오류 1종 XSD 검증 통과(Run #21 `C1` 구현·시험됨 32 / 미구현 2, `C2` 10,466건 실패 0). 단 항공 탑재 하드웨어 서비스 전용 MMS는 시뮬레이터 범위 밖 |
| `STD-004998`~`005001`, `010122` | 데이터 전송 포맷·프로토콜·URI 규격 | **해당없음** | 비-OMS 대용량 데이터 전송(영상 스트림/파일 전송) 미사용 |
| `STD-000319` | 상태 보고 (`SystemStatus` 등) | **충족** | `SystemStatus`, `SubsystemStatus`, `MA_FlightCapabilityStatus`, `PositionReport`, `MA_TaskStatus`, `MA_FlightCommandStatus`, `MA_CommErrorReport` 발행 (`IMP-GW-005`·`006`·`051`·`053`) |
| `STD-000320`~`000321` | 설정 가능한 보고 주기 | **부분** | 시나리오/Core 주기 설정(`50–100 Hz`, 1 Hz 상태 50프레임 분산 `DEC-136`) 및 변화 보고(`DEC-089`) 지원; 런타임 동적 주기 변경 명령(`MA_MessageAcknowledgmentConfigurationRequest`)은 6.0a XSD 버그로 보류(`DEC-140`) |
| `STD-000872`~`000873` | `NORMAL` 상태 및 OMS 허용 상태 전이 준수 | **충족** | `SystemStatus` `NOMINAL` 보고 및 UCI 6대 Primitive·터미널 상태 전이 불변식 검증(`C5` 위반 0, `DEC-097`·`DEC-130`) |
| `STD-009708` | 사이버보안 태세 문서화 | **충족 (연구 범위)** | 본 문서 §4.5 및 `accept_unknown_services: false`, `SpecificDestinationID` 필터링, 루프백 기본 바인딩 문서화 (실전 암호화/인증은 연구 시뮬레이터 범위 밖) |
| *(체크리스트 탭)* `Non-OMS Msgs` | 비-OMS 메시지 0건 확인 | **충족** | 외부 경계 비-OMS 메시지 0건 (`TC-GW-004`·`006`, `C2` 통과) |

### 5.1 공식 LA-CAL 블랙박스 적합성 하네스 실측 결과 (P3)

- **대상 하네스**: `https://github.com/open-arsenal/ams-gra-hello-world-sk-test-la-cal-harness` 태그 **`v2026.11.01`** (annotated tag `69374707` → commit `ead9d6a1`)
- **대상 SUT**: `third_party/agra_lacal` (`3cdf7d3`, `python -m server --config config/server_a.yaml`, `ws://127.0.0.1:8765`, 공개 스키마 `006.0.ASK` `A-GRA_MessageDefinitions_v6_0_a.xsd`, 설정 `config/la_cal_harness.yaml`)
- **실행 일시 / 방식**: 2026-12-15, 저장소 외부 격리 경로(`%TEMP%\open_arsenal_verify\la-cal-harness`)에서 네이티브 블랙박스 실행 (JUnit XML·리포트 원본은 저장소에 복사하지 않고 아래 검증 통계만 기록)

| 검증 티어 (`--validation-tier`) | pytest 결과 (10개 모듈) | 소요 시간 | OMS JSON 변형 통과 | `CERT LACAL-000001~014` |
|---|---|---|---|---|
| `standard` | **72 passed / 0 failed / 0 skipped** | `18.06 s` | **48 / 48 통과** | **14 / 14 PASS** |
| `exhaustive` | **72 passed / 0 failed / 0 skipped** | `17.49 s` | **395 / 395 통과** | **14 / 14 PASS** |

- **검증 모듈 10종**: 연결·RFC 6455 WebSocket(`test_connection`, `test_websocket`), `INIT` 핸드셰이크·UUID 일관성(`test_handshake`), `-ERR` 오류 처리(`test_errors`), 발행·수신 XSD 형식 강제(`test_publish`, `test_message_validation`, `test_receive_validation`), `SUB`/`UNSUB`·Subscription Group 생명주기·격리(`test_subscribe`, `test_lifecycle`, `test_verbose`).
- **재현 커맨드 (저장소 외부 임시 경로)**:
  ```powershell
  # 1) SUT 기동 (third_party/agra_lacal)
  uv run python -m server --config config/server_a.yaml
  # 2) 외부 격리 경로(%TEMP%\open_arsenal_verify\la-cal-harness, tag v2026.11.01)에서 실행
  pytest tests/cert --config <repo>\third_party\agra_lacal\config\la_cal_harness.yaml --validation-tier=standard
  pytest tests/cert --config <repo>\third_party\agra_lacal\config\la_cal_harness.yaml --validation-tier=exhaustive
  ```

### 5.2 이기종 공식 LA-CAL 서버(`oms-da-cal v1.0.0`) 상호운용성 실증 (P2)

자체 `agra_lacal` 서버 외에 정부 공개 Go 기반 LA-CAL 서버 **`open-arsenal/oms-da-cal`** (`v1.0.0`, `0223a297`, 내장 NATS)과 `SwarmFlSim Gateway`를 **`gateway/` 코드 수정 `0`건**으로 직접 연동해 OWP 1.0 이기종 상호운용성을 검증했다 (2026-12-15).

- **XSD 적재 및 서버 기동**: `oms-da-cal/xsd2jsons` (`gradle:8-jdk21`)로 공개 `third_party/agra_lacal/schema/A-GRA_MessageDefinitions_v6_0_a.xsd` (`006.0.ASK`, `860`종)를 JSON Schema Draft-07(`schema.json`, `4,004,447 B`, `109,387`줄)로 무오류 변환(`exit 0`, `12 s`) 후 `golang:1.25` 컨테이너(`ws://127.0.0.1:18765`)로 기동(`0.92 s`).
- **권장 연결 옵션** (`0.28.0`부터 `--lacal-profile oms-da-cal` 단축 프로파일 지원, `IMP-GW-052`):
  ```powershell
  uv run --no-sync python -m swarm_gateway --lacal ws://127.0.0.1:18765 --lacal-profile oms-da-cal
  # (명시 전개 동일: --envelope on --inbound-topic swarm.c2.in --lacal-admin none)
  ```
- **왕복 검증 결과**:
  - 핸드셰이크: `INIT +OK` / `INFO` (`006.0.ASK`), `SUB` 4토픽 `+OK`.
  - 송신 **4/4 통과**: `MA_NavigationReport`, `MA_PositionReport`, `MA_TaskStatus`, `MA_ApprovalRequest`.
  - 수신 **2/2 통과**: `MA_TaskCommand` → `TaskCommand`, `MA_ApprovalRequestStatus` → `ApprovalResponse`.
  - 검증 및 카운터: XSD·JSON Schema 검증 **100% 통과**, Gateway 카운터 `rx=3, exported=4, envelope_tx=4, sent=4, envelope_rx=2, ext_rx=2, ext_published=2`, 오류·거부 **`0`건**.
- **이기종 토픽 모델 차이 및 운용 주의**:
  - `oms-da-cal`은 **1토픽 = 1메시지** 매핑(`topicMapper`)을 강제하며 `/graph/events` 관리 포트를 제공하지 않는다.
  - 따라서 봉투 모드(`--envelope on`)에서 수신 토픽을 별도 분리(`--inbound-topic swarm.c2.in`)하고 `--lacal-admin none`을 지정해야 100% 상호운용된다(토픽 미분리 또는 비봉투 인터페이스 공유 토픽 사용 시 `-ERR Illegal-State` 거부).

---

## 부록 A. UCI / A-GRA 6.0a 공개 XSD 시각화 (`Prisma`) 재현 절차

`OpenArsenal` 공식 도구 **`Prisma v1.0.0`** (`../open_arsenal/OpenArsenalGit/UCI_standard/UCI Starter Kit - Tools/04_Prisma.zip` 또는 GitHub `open-arsenal/uci-prisma`)을 사용하면 공개 `A-GRA_MessageDefinitions_v6_0_a.xsd`의 메시지·타입 계층을 순수 HTML/CSS 문서로 시각화할 수 있다.

1. **사전 요구사항**: **Java Runtime Environment (JRE) 21 이상** (`04_Prisma.zip` 내 `prisma-1.0.0/README.md` 기준; 현재 로컬 호스트 PATH에 `java` 미설치 확인 → 필요 시 JDK/JRE 21+ 설치 후 실행).
2. **압축 해제 및 실행 (임시 디렉터리 사용)**:
   ```powershell
   # 1) 저장소 밖 임시 폴더에 압축 해제 (원본 ../open_arsenal 수정 금지)
   Expand-Archive -Path '..\open_arsenal\OpenArsenalGit\UCI_standard\UCI Starter Kit - Tools\04_Prisma.zip' -DestinationPath "$env:TEMP\uci-prisma" -Force

   # 2) 공개 A-GRA 6.0a XSD를 정적 HTML로 렌더링 (저장소 밖 출력)
   & "$env:TEMP\uci-prisma\prisma-1.0.0\bin\prisma" build `
     third_party\agra_lacal\schema\A-GRA_MessageDefinitions_v6_0_a.xsd `
     --classification=UNCLASSIFIED `
     --output-dir="$env:TEMP\prisma_agra_6_0a_html"

   # 또는 로컬 HTTP 서버로 즉시 열람:
   & "$env:TEMP\uci-prisma\prisma-1.0.0\bin\prisma" serve `
     third_party\agra_lacal\schema\A-GRA_MessageDefinitions_v6_0_a.xsd `
     --classification=UNCLASSIFIED --port=8080
   ```
3. **저장소 관리 규칙 및 Docker 실측 결과 (P4-b, 2026-12-15)**:
   - 로컬 `04_Prisma.zip`의 `prisma-1.0.0/lib/` 디렉터리가 비어 있어, 공식 저장소 `open-arsenal/uci-prisma` (`main`, `f3f6f96b`)를 `gradle:8-jdk21` 컨테이너로 빌드·실행해 검증했다.
   - 공개 `A-GRA_MessageDefinitions_v6_0_a.xsd` 대상 `prisma build` **성공(`exit 0`, `46m 2s`)**: 총 **`6,795`개** 파일(`index.html` 1, `element/` 860, `complexType/` 4,967, `simpleType/` 965, `static/` 2), **`~15.37 GB`**(`16,507,121,375 B`) 생성 확인.
   - Pure HTML 인라인 전개 특성상 산출물 크기가 매우 크므로 **`swarm_flight` 저장소에 절대 복사·커밋하지 않고**, 임시 디렉터리에서 검증·열람 후 삭제한다(실측 산출물 삭제 완료).

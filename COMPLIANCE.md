# SwarmFlSim 표준 적합성 선언서 (COMPLIANCE)

- **대상 시스템**: `SwarmFlSim` (계약 버전 `0.32.0`, 기준 브랜치 `wp0-contracts`)
- **최종 기준일**: 2026-12-31
- **공식 양식 참고**: OpenArsenal `ams-gra-hello-world-sk` (`sensors-squall/COMPLIANCE.md` 패턴 — 구현·검증 항목, 미구현/보류 항목, 해당없음 프로파일 조건을 명확히 분리)
- **권위 있는 상세 기준선 문서**:
  - [표준 적합성 점검 기준 (C1~C7)](docs/10_architecture/44_standards_conformance.md)
  - [표준 적합성 자동 점검 보고서 (Run #24)](docs/10_architecture/45_standards_report.md)
  - [AMS-GRA v14.0 적용성 추적표 (224건)](docs/10_architecture/46_amsgra_applicability.md)
  - [표준 적합성 실행 이력](docs/10_architecture/47_conformance_history.md)
  - [A-GRA 시험 하네스 사용 기준](docs/10_architecture/48_agra_test_harness.md)
  - [OpenArsenal 표준 길잡이 및 PageIndex](docs/10_architecture/55_open_arsenal_guide.md)
  - [OMS v2.5 Service Contract (`swarm_gateway`)](docs/40_reports/56_oms_service_contract.md)

> [!IMPORTANT]
> **대외 적합성 범위 선언 (과장 금지 원칙, `DEC-093`·`DEC-099`)**
> `SwarmFlSim`의 표준 적합성은 **"A-GRA 6.0a 공개 XSD(`006.0.ASK`) 및 OMS v2.5 LA-CAL(OWP 1.0) 외부 경계 준수 / 아키텍처 구조 준용"**으로 한정한다.
> - 본 문서는 **자체 자동 검증 및 공개(Distribution A) 표준 기준** 선언서이며, 미 공군 공식 인증이나 **"공식 A-GRA L1 전면 준수"**(기본 버스 Zenoh, 선택적 Cyclone DDS L1 백엔드는 DDS-Ready 수준, `DEC-099`·`DEC-142`) 또는 **"AMS-GRA 준수"**(개념 차용, `DEC-093`)를 주장하지 않는다.
> - 모든 메시지명·필드·enum 근거는 **Distribution A 공개 XSD 및 공개 표준 문서**에서만 인용하며, 비공개·배포 제한 문서의 본문은 일체 참조·전재하지 않는다.

---

## 1. 적용 표준 및 기준선 버전

| 표준 / 규격 | 기준선 버전 | SwarmFlSim 적용 수준 | 단일 진실 원천 (공개 Distribution A) | 비고 |
|---|---|---|---|---|
| **A-GRA** | **ASK 6.0a** (`006.0.ASK`) | **외부 교환 XSD 형식 준수 + 기체 L1 경계 구조 준용** | `A-GRA_MessageDefinitions_v6_0_a.xsd` (최상위 860종, `MA_*` 179종), `ASK 6.0a Start Here Guide.pdf` | 기체 내부 MA는 L1 6대 포트(`C2`/`VI`/`MS`/`MP`/`MD`/`P2P`)로만 통신(`DEC-013`) |
| **UCI** | **v2.5 기반** (`006.0.ASK` 내장) / **v2.6·3.0 추세 참조** | **6대 Primitive 패턴·상태기계·단위/좌표계 준수** | `UCI-SPC-001`, `UCI-SPC-002` (UNIS), `UCI-VDD-001` (v2.6), `UCI-NSC-001` (3.0 NOSC-1) | A-GRA 6.0a XSD가 v2.5 계열 기반이므로 계약 기준선은 `006.0.ASK` 고정 |
| **OMS / LA-CAL** | **OMS v2.5** (`RevM`, `OMSC-SPC-013 RevB`, OWP 1.0) | **외부 연동 통로(OWP 1.0 & OMS JSON) 준수** | `OMSC-STD-001`, `OMSC-SPC-001`, `OMSC-SPC-013`, `OMSC-TMP-003`, `OMSC-CHK-005` | `interfaces/gateway/` ↔ `third_party/agra_lacal` 경유 양방향 교환(`DEC-068`, `DEC-069`) |
| **AMS-GRA** | **v14.0** (`UNLIMITED RIGHTS`) | **개념 차용 (준수 주장 없음, `DEC-093`)** | `Executive_Summary.pdf`, `Compliance_Assessment_Approach.pdf`, [docs/10_architecture/46_amsgra_applicability.md](docs/10_architecture/46_amsgra_applicability.md) | ASB(`open_bus`), OMS UoR 서비스 분해, Time Distribution 등 224건 적용성 추적 |
| **WOSA** | **v3.8** (`Distro A`, `AFRL-2026-1672`) | **무장 도메인 분할 참고 (계약 미편입)** | `WOSA_Reference_Architecture_v3.8_DistroA.pdf` | WP8 무장/시커/유도/신관 도메인 경계 참고 전용([docs/10_architecture/55_open_arsenal_guide.md](docs/10_architecture/55_open_arsenal_guide.md) `RC-07`) |

---

## 2. 검증 자산 및 최신 통과 실적

| 검증 계층 | 대상 / 자산 | 최신 실행 실적 | 근거 링크 |
|---|---|---|---|
| **자동 표준 적합성 (Run #24)** | `qa/conformance/run.py` (C1~C7) | **C1~C6 전 항목 통과 / C7 정보** (계약 `0.31.0` 기준 Run #24): C1 대응 UCI `37`(`구현·시험됨 39 / 부분 0`), C2 수신 `10,469`건 XSD 실패 `0`·부정 14종 차단, C3 위치 `2,030`쌍 오차 `0 rad`·Timestamp 변동 `0.00 s`, C4 L1 경계 위반 **`0`**(구독 `131`·발행 `145`키), C5 전이 위반 `0`, C6 선언·`/tap` 불일치 `0`, 미분류 실패 `0` | [docs/10_architecture/45_standards_report.md](docs/10_architecture/45_standards_report.md)<br>[docs/10_architecture/47_conformance_history.md](docs/10_architecture/47_conformance_history.md) |
| **선택적 L1 Cyclone DDS (DDS-Ready)** | `simulator/bus/` · `interfaces/api/` · `simulator/datalink/` · `mission_autonomy/agent/` (`DEC-142`) | **선택적 Cyclone DDS `0.10.5` L1 전송 백엔드(`--l1-bus dds`) 구현·검증**: Linux/Windows/Docker 및 Win↔WSL2 크로스 OS lockstep 비트 결정성 통과 (`TC-QA-243`). 기본 버스는 Zenoh 유지하며 "공식 A-GRA L1 전면 준수"는 주장하지 않음 | [docs/10_architecture/61_portable_setup.md](docs/10_architecture/61_portable_setup.md)<br>[docs/10_architecture/40_overview.md](docs/10_architecture/40_overview.md) |
| **LA-CAL 서버 블랙박스 검증** | `third_party/agra_lacal` (`3cdf7d3`) + `swarm_gateway` (`0.31.0`) | 공식 OMS LA-CAL 하네스 통과 버전 고정 및 Gateway 단위 시험(`TC-GW-001~095`: `--lacal-profile oms-da-cal`, `PositionReport`·`MA_FlightCapabilityStatus`·`SubsystemStatus`, 기체 DMS `DataPayloadTx`, RBAC `MA_OperatorRole`/`MA_Authorization`, 양방향 `MA_PlanModificationRequest`/`Status`, `O-54` `sim/ctrl/agent_state` 복구, `O-53` 온디맨드 시나리오 조회) 전수 통과 | [interfaces/gateway/TRACE.md](interfaces/gateway/TRACE.md)<br>[docs/40_reports/56_oms_service_contract.md](docs/40_reports/56_oms_service_contract.md) |
| **공식 LA-CAL 하네스 최신판 (P3)** | `open-arsenal/ams-gra-hello-world-sk-test-la-cal-harness` (`v2026.11.01`, `ead9d6a1`) vs `third_party/agra_lacal` (`3cdf7d3`, `006.0.ASK`) | **네이티브 블랙박스 전수 통과** (10개 모듈):<br>• `standard`: **72/72 passed** (`18.06s`), OMS JSON 변형 **48/48**, `CERT LACAL-000001~014` **14/14 PASS**<br>• `exhaustive`: **72/72 passed** (`17.49s`), OMS JSON 변형 **395/395**, `CERT LACAL-000001~014` **14/14 PASS** | [docs/40_reports/56_oms_service_contract.md](docs/40_reports/56_oms_service_contract.md#51-공식-la-cal-블랙박스-적합성-하네스-실측-결과-p3)<br>[docs/10_architecture/55_open_arsenal_guide.md](docs/10_architecture/55_open_arsenal_guide.md) |
| **이기종 공식 LA-CAL 상호운용 (P2)** | `open-arsenal/oms-da-cal` (`v1.0.0`, `0223a297`, Go + 내장 NATS) ↔ `SwarmFlSim Gateway` (`IMP-GW-052` `--lacal-profile oms-da-cal`) | **OWP 1.0 왕복 100% 통과** (`006.0.ASK` → JSON Schema Draft-07 `4.0 MB` 변환 무오류): 송신 **4/4** + 수신 **2/2**, 오류·거부 `0`건 (`0.28.0`부터 `--lacal-profile oms-da-cal` 단축 옵션 지원) | [docs/40_reports/56_oms_service_contract.md](docs/40_reports/56_oms_service_contract.md#52-이기종-공식-la-cal-서버oms-da-cal-v100-상호운용성-실증-p2) |
| **공식 XSD 시각화 검증 (P4-b)** | `open-arsenal/uci-prisma` (`1.0.0`, `f3f6f96b`, `gradle:8-jdk21` Docker) vs `A-GRA_MessageDefinitions_v6_0_a.xsd` | **`prisma build` 성공** (`exit 0`, `46m 2s`): 총 **`6,795`개** 파일(`element/` 860, `complexType/` 4,967, `simpleType/` 965), **`~15.37 GB`** 생성 확인 후 임시 삭제(저장소 미커밋) | [docs/40_reports/56_oms_service_contract.md](docs/40_reports/56_oms_service_contract.md#부록-a-uci--a-gra-60a-공개-xsd-시각화-prisma-재현-절차) |
| **운용 시나리오 풀스택 E2E** | `qa/test_ops_e2e_a.py`, `qa/test_ops_e2e_b.py`, `qa/test_ops_e2e_c.py` | **`TC-QA-232~239` 통과** (`46/46 = 100%`): S1(DEM 정찰·LOS)·S2(재밍·소유기 면제)·S3(**Gateway+LA-CAL 외부 C2 승인 왕복**·`no_strike`)·S4(링크 상실 3정책)·S5(리더 격추→Raft 선출)·S6(12기 3편대·**기체 측 DMS `DataPayloadTx` 전송**)·청/적 자율·다중 GCS | [qa/test_ops_e2e_a.py](qa/test_ops_e2e_a.py)<br>[qa/test_ops_e2e_b.py](qa/test_ops_e2e_b.py)<br>[qa/test_ops_e2e_c.py](qa/test_ops_e2e_c.py) |
| **OMS Service Contract & 체크리스트** | `swarm_gateway` (`OMSC-TMP-003 RevM` / `OMSC-CHK-005 RevM`) | 발행 27흐름·수신 10흐름(봉투 켬 4·2흐름), Tier 1 서비스 요건 자가 평가표 작성 완료 | [docs/40_reports/56_oms_service_contract.md](docs/40_reports/56_oms_service_contract.md) |

---

## 3. 명시적 범위 한계 · 예외 · 보류 항목

| 구분 | 관련 결정 / ID | 내용 및 사유 | 상태 / 재검토 조건 |
|---|---|---|---|
| **DDS 기본 버스 미전환 (DDS-Ready 한정)** | `DEC-002`, `DEC-099`, `DEC-142` | 기본 내부 버스는 Zenoh(`open_bus` ASB 추상화)이며, A-GRA L1 경로에 한해 선택적 Eclipse Cyclone DDS `0.10.5` 전송 백엔드(`--l1-bus dds`, `DEC-142`)를 지원한다. 공식 A-GRA DMS XTypes/하네스 전수 검증은 미완이므로 "공식 A-GRA L1 전면 준수"를 주장하지 않음 | 선택적 DDS-Ready 유지 (공식 A-GRA v6.0 하네스 `.tar` 입수 시 재검증) |
| **AMS-GRA 개념 차용 한정** | `DEC-093` | AMS-GRA v14.0은 항공 탑재 하드웨어/MPU 조달 아키텍처이므로 소프트웨어 시뮬레이터에 해당하는 개념(ASB, UoR 서비스 분해, 시간 분배 등)만 차용·추적([docs/10_architecture/46_amsgra_applicability.md](docs/10_architecture/46_amsgra_applicability.md)) | 개념 차용 유지 ("AMS-GRA 준수" 표기 금지) |
| **6.0a XSD 업스트림 오상속 버그** | `DEC-130`, `DEC-140`, `OPN-086` | `A-GRA_MessageDefinitions_v6_0_a.xsd` **L56413/L56418**의 `MA_MessageAcknowledgmentConfigurationRequestMDT`가 `uci:RequestBaseType` 대신 `uci:RequestStatusBaseType`을 오상속하는 업스트림 결함으로 구현 보류. 외부 입력 거부 오류 보고는 표준 `MA_CommErrorReport`(`IMP-GW-051`, `TC-GW-086`)로 충족 | 차기 A-GRA XSD 배포 시 [docs/10_architecture/55_open_arsenal_guide.md](docs/10_architecture/55_open_arsenal_guide.md) §3.1.C 체크리스트로 수정 여부 재확인 |
| **A-GRA 시험 하네스 한계 (P1)** | `DEC-114`, `OPN-088` | 기존 로컬 시험은 5.0a 하네스(`005.0a.ASK`) 기준 형식 검증 보조 용도이며 코드·XSD·이미지는 저장소 미반입. 2026-12-15 `open-arsenal/a-gra-test-harness` **`v6.0`** (`6.0.0.0a`, `52eb3e74`) Docker 점검 결과 공개 Git에 `Dockerfile`·`*.tar`·Releases 첨부 자산이 0건이고 사전 배포 로컬 이미지 아카이브(`compliance-test-harness:6.0.0.0a`·`activemq:6.1.2`)를 요구해 공개 레지스트리 `docker pull` 실패(차단) | 공식 배포 `.tar` 아카이브 별도 입수 시 로컬 격리 실행 수치·시드만 [docs/10_architecture/48_agra_test_harness.md](docs/10_architecture/48_agra_test_harness.md)에 기록 |
| **GUI 전용 공식 도구 제외 (P4-a)** | `open-arsenal/uci-optic` (`7a13d49b`) | Java 25 + JavaFX 25 데스크톱 GUI 전용 도구로 CLI/헤드리스 모드를 미지원하여 자동화 검증 범위에서 제외 | 필요 시 데스크톱 환경에서 수동 트래픽 관측 보조로만 활용 |
| **잔여 미구현 STD 2종** | `DEC-131`, `DEC-141` | C1 미구현 **2종**(`StrikeConsentRequest`, 6.0a XSD 오상속 `MA_MessageAcknowledgmentConfigurationRequest`). 기존 0.27.0의 6종(`PositionReport`, `MA_FlightCapabilityStatus`, `SubsystemStatus`, `MA_OperatorRole`, `MA_Authorization`, 기체 DMS `MA_TxDataPayloadCommand`/`MA_RxDataPayload`)은 계약 `0.28.0`(`DEC-141`), `MA_PlanModificationRequest`(`OPN-087`)는 계약 `0.29.0`(`IMP-GW-060`/`TC-GW-095`, Run #24 `구현·시험됨`)에서 구현·검증 완료 | 타격 동의 별도 흐름·차기 A-GRA XSD 수정 시 점진 검토 |
| **UCI v2.6 / 3.0 버전 차이** | `UCI-NSC-001` | 업스트림 UCI는 v2.6(725종) 및 3.0(Profiles, FoundationalDataTypes, 공식 Protobuf 예정)으로 진화 중이나 A-GRA 6.0a는 UCI 2.5 계열 기반 | 차기 A-GRA XSD가 UCI 2.6+를 흡수할 때 별도 `OPN`으로 전환 검토 |

---

## 4. 재현 및 자체 감사 절차

1. **자동 표준 적합성 점검(C1~C7) 재실행**:
   ```powershell
   uv run --no-sync python qa/conformance/run.py
   ```
2. **단위 및 운용 시나리오 E2E 회귀**:
   ```powershell
   uv run --no-sync pytest interfaces/gateway/tests -q
   uv run --no-sync pytest qa/conformance/tests -q
   uv run --no-sync pytest qa/test_ops_e2e_a.py qa/test_ops_e2e_b.py qa/test_ops_e2e_c.py -q
   ```
3. **주기적 표준 감사 및 보안 게이트**: [.agents/skills/standards-audit/SKILL.md](.agents/skills/standards-audit/SKILL.md) 절차에 따라 5대 축(A~E) 점검 및 Pre-Output Gate(`RC-06`) 수행.

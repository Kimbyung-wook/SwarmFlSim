# OpenArsenal 표준 문서 길잡이 및 PageIndex

- **기준 스캔 일시**: 2026-12-15 (로컬 `../open_arsenal/` 2026-12-07 기준 + GitHub `open-arsenal` 28개 공개 저장소 2026-12-15 전수 스캔)
- **대상 외부 저장소**: `../open_arsenal/` (`OpenArsenalGit/` 5개 표준 저장소 + `agra_lacal/` LA-CAL 구현체) 및 `https://github.com/open-arsenal` — **읽기 전용**
- **적용 대상**: `SwarmFlSim` 개발·설계·표준 감사(`standards-audit`)를 수행하는 모든 에이전트
- **관련 문서**: [COMPLIANCE.md](../../COMPLIANCE.md) · [56_oms_service_contract.md](../40_reports/56_oms_service_contract.md) · [57_uci_optic_guide.md](../40_reports/57_uci_optic_guide.md) · [58_uci_prisma_guide.md](../40_reports/58_uci_prisma_guide.md) · [02_registry.md](../00_core/02_registry.md) · [10_contracts.md](../00_core/10_contracts.md) · [44_standards_conformance.md](44_standards_conformance.md) · [46_amsgra_applicability.md](46_amsgra_applicability.md) · [standards-audit SKILL.md](../../.agents/skills/standards-audit/SKILL.md) · [checklist_and_guardrails.md](../../.agents/skills/standards-audit/references/checklist_and_guardrails.md)

> [!CAUTION]
> **Distribution D 보안 게이트 최우선 준수**: 이 문서는 **공개 승인(Distribution Statement A)** 문서와 조건부(`UNLIMITED RIGHTS`) 메타데이터만 기반으로 작성되었다. `A-GRA_standard/Documentation/*.pdf`(특히 `ASK_6.0a_VI_Interface_Volume.pdf` 등 Distribution D 또는 배포 미표기 볼륨·ICD·Compliance 문서) 및 `A-GRA_test-harness-*.zip`의 상세 본문·요구사항·시퀀스는 절대 열람·요약·전재하지 않는다.

---

## 1. 최신 업데이트 요약 및 보안·접근 규칙

### 1.1 `../open_arsenal/` 및 GitHub `open-arsenal` 최신 현황 (2026-12-15 기준)

2026-12-15 GitHub(`https://github.com/open-arsenal`, 공개 저장소 **28개**) 및 GitLab 업스트림 전수 스캔 결과, **5대 표준 저장소(`a-gra`, `uci`, `oms`, `ams-gra`, `wosa`)의 HEAD 커밋은 2026-12-07 기준선과 동일(커밋 무변동)**하다.

| 저장소 / 폴더 | 최신 커밋 (일자) | 현재 버전 | 주요 변경사항 및 기준선 상태 | 배포 등급 |
|---|---|---|---|---|
| `OpenArsenalGit/A-GRA_standard` (`open-arsenal/a-gra`) | `de2c141` (2026-10-21) | **ASK 6.0a** (`006.0.ASK`) | • 2026-12-15 기준 커밋 무변동 (`v5.0a`, `v6.0a`)<br>• `ASK_6.0a_Change_Log.pdf` (30p) 추가 (`318a169`), `VI_Interface_Volume` 핫픽스 (`aaabf2c`, **🔴 열람 금지**)<br>• 공개 XSD(`860`개 최상위 요소, `MA_*` `179`종) 및 `Start Here Guide` 유지 | 혼합 (`Schema`, `Start Here` 🟢 / `Change_Log` 🟡 / `Documentation/*` 🔴) |
| `OpenArsenalGit/UCI_standard` (`open-arsenal/uci`) | `78eb61b` (2026-09-17) | **UCI v2.6** (`002.6.0`) + **3.0 NOSC-1** | • 2026-12-15 기준 커밋 무변동 (`v2.5`, `v2.6`)<br>• UCI v2.5→v2.6 업그레이드(`722`→**`725`종**, 25건 CR) 및 `UCI-NSC-001` (3.0 NOSC-1), `04_Prisma.zip` 포함 | **🟢 ALLOW (Distribution A 명시)** |
| `OpenArsenalGit/WOSA_standard` (`open-arsenal/wosa`) | `0a1f862` (2026-10-21) | **WOSA v3.8** (Distro A) | • 2026-12-15 기준 커밋 무변동 (`v3.8`, 398p, `AFRL-2026-1672`) | **🟢 ALLOW (Distribution A 명시)** |
| `OpenArsenalGit/OMS_standard` (`open-arsenal/oms`) | `726272b` (2026-08-19) | **OMS v2.5** (`RevM`, `SPC-013 RevB`) | • 2026-12-15 기준 커밋 무변동 (`docs_official/*.docx`, `docs_markdown_unofficial/*.md`) | **🟢 ALLOW (Distribution A 명시)** |
| `OpenArsenalGit/AMS-GRA_standard` (`open-arsenal/ams-gra`) | `3645c69` (2026-05-13) | **AMS-GRA v14.0** (`v2026.01`) | • 2026-12-15 기준 커밋 무변동 (`Executive_Summary`, `Glossary`, `Compliance_Assessment_Approach`, 16 Volumes, 2 IDDs) | **🟡 CONDITIONAL (`UNLIMITED RIGHTS`)** |
| `third_party/agra_lacal` (`../open_arsenal/agra_lacal`) | `3cdf7d3` (`9f8736b` 반영) | Python 3.12 (`uv`), A-GRA `006.0.ASK` | • `la-cal-harness v2026.11.01` (`ead9d6a1`) 네이티브 블랙박스 전수 통과 (`standard` 72/72·48/48, `exhaustive` 72/72·395/395, `CERT LACAL-000001~014` 14/14 PASS) | 내부 참조 구현 (공개 XSD 기반) |

#### GitHub `open-arsenal` 검증·도구 저장소 카탈로그 (2026-12-15 전수 스캔)

| 저장소 (`https://github.com/open-arsenal/*`) | 최신 태그 / 커밋 | 기술 스택 / 실행 요건 | 활용 용도 및 보안 경계 |
|---|---|---|---|
| `a-gra-test-harness` | **`v6.0`** / `52eb3e74` (`2026-12-08`) | ActiveMQ + 컨테이너 기반 (GitHub Releases 자산 0건, 컨테이너 이미지 별도 요건) | **🔴 내부 `test_*.py`·XSD 본문 미열람(`RC-06`, `DEC-114`)**; 로컬 격리 실행 수치·시드만 [48_agra_test_harness.md](48_agra_test_harness.md)에 기록 |
| `ams-gra-hello-world-sk-test-la-cal-harness` | **`v2026.11.01`** / `ead9d6a1` (`2026-12-10`) | Python `pytest` / 컨테이너 (Apache 2.0) | 공식 OMS LA-CAL(OWP 1.0 + OMS JSON) 블랙박스 적합성 하네스 — `agra_lacal`(`3cdf7d3`) 전수 통과([56_oms_service_contract.md](../40_reports/56_oms_service_contract.md) §5.1) |
| `ams-gra-hello-world-sk-infra-sleet` | **`v2026.11.01`** / `e4ccd9de` (`2026-12-10`) | Rust (Apache 2.0) | 공식 참조 LA-CAL 서버(OWP + UCI XSD 검증) — 이기종 LA-CAL 상호운용성 교차 검증 후보 |
| `oms-da-cal` | **`v1.0.0`** / `0223a297` (`2026-12-10` 미러) | Go (NATS / ActiveMQ, `xsd2jsons`) | Go 구현 공식 OWP 1.0 LA-CAL 서버 — 이기종 LA-CAL 상호운용성 교차 검증 후보 |
| `uci-optic` | `main` / `7a13d49b` (`2026-12-10` 미러) | Java 25 / JavaFX GUI (Maven) | 공식 UCI LA-CAL 트래픽 모니터·필터·녹화·발행·재생 도구 — 실화면 사용 가이드: [57_uci_optic_guide.md](../40_reports/57_uci_optic_guide.md) |
| `uci-prisma` | `main` / `f3f6f96b` (`2026-12-10` 미러) | JRE 8+ CLI (`04_Prisma.zip` v1.0.0은 JRE 21+) | 공개 XSD → 정적 HTML/CSS 시각화 도구([56_oms_service_contract.md](../40_reports/56_oms_service_contract.md) 부록 A) — 실화면 사용 가이드: [58_uci_prisma_guide.md](../40_reports/58_uci_prisma_guide.md) |
| `ams-gra-hello-world-sk-sensors-squall` | **`v2026.11.01`** / `cc460ab` (`2026-12-10`) | Rust + `COMPLIANCE.md` 양식 | 공식 적합성 선언서 구조 참고([COMPLIANCE.md](../../COMPLIANCE.md) 작성 기준) |

> [!IMPORTANT]
> **SwarmFlSim 기준선과의 버전 차이 주의**: `SwarmFlSim` 현재 계약(`v0.27.0`)은 **A-GRA 6.0a 공개 XSD (`006.0.ASK`, UCI 2.5 계열 기반 860종)**을 단일 진실 원천으로 고정한다. `UCI_standard`가 **v2.6**으로 올라갔더라도, A-GRA 6.0a XSD가 v2.6을 아직 흡수하지 않았으므로 Gateway/Proto 검증 기준을 임의로 UCI 2.6 XSD로 교체하지 말고(변경 시 새 `OPN` 등록 필요), v2.6 변경사항은 **사전 호환성 참고·업스트림 드리프트 감시** 용도로 활용한다.

---

### 1.2 배포 등급별 에이전트 접근 가드레일

| 등급 | 대상 경로 (`../open_arsenal/` 기준) | 허용 행위 | 금지 행위 |
|---|---|---|---|
| **🟢 ALLOW**<br>(Distribution A 명시) | • `OpenArsenalGit/A-GRA_standard/ASK 6.0a Start Here Guide.pdf`<br>• `OpenArsenalGit/A-GRA_standard/Schema/*.xsd` (`006.0.ASK`)<br>• `OpenArsenalGit/UCI_standard/**` (v2.6 전체, `UCI-NSC-001`, Schema/Templates/Tools)<br>• `OpenArsenalGit/OMS_standard/**` (v2.5 공식 DOCX 및 비공식 MD 전체)<br>• `OpenArsenalGit/WOSA_standard/WOSA_Reference_Architecture_v3.8_DistroA.pdf`<br>• `reference/20240829_DAU Live Event_Next-Gen Acq - PA Approved.pdf`<br>• `reference/Face Technical standard E3p2.pdf` | 본문 열람, XSD 파싱, 규격·패턴·CERT ID·페이지 번호 인용, 규칙 요약 | 저장소 내 대용량 원본 바이너리/전문 복사 금지 |
| **🟡 CONDITIONAL**<br>(조건부 참조) | • `OpenArsenalGit/AMS-GRA_standard/**` (`UNLIMITED RIGHTS`, DFARS 252.227-7013)<br>• `OpenArsenalGit/A-GRA_standard/ASK_6.0a_Change_Log.pdf` (표지에 Dist A 미표기) | • AMS-GRA: 아키텍처 개념·`GRA-*` ID·적용성 판정([46_amsgra_applicability.md](46_amsgra_applicability.md))·문서/페이지 카탈로그만 기록<br>• Change Log: 파일명·버전·고수준 장 목차(§1.1~1.2) 확인만 | • AMS-GRA 원문 요구 문장(`shall` 원문) 직전재 금지<br>• Change Log §1.2의 ICD 상호작용 시퀀스·필드 상세 전재·요약 금지 |
| **🔴 DENY**<br>(절대 열람·전재 금지) | • `OpenArsenalGit/A-GRA_standard/Documentation/ASK_6.0a_VI_Interface_Volume.pdf` (**Distribution D**)<br>• `OpenArsenalGit/A-GRA_standard/Documentation/ASK_6.0a_{C2,MD,MP,MS,Peer}_Interface_Volume.pdf`<br>• `OpenArsenalGit/A-GRA_standard/Documentation/ASK_6.0a_ICD.pdf`<br>• `OpenArsenalGit/A-GRA_standard/Documentation/ASK_6.0a_MA_L1_Compliance_Document.pdf`<br>• `OpenArsenalGit/A-GRA_standard-main.zip` 내 `Documentation/**`<br>• `OpenArsenalGit/A-GRA_test-harness-*.zip` (원본 pytest 코드·XSD·이미지·로그) | 파일명·버전·배포 제한 등급 목록화만 허용 (하네스는 로컬 실행 통계·시드만 기록, `DEC-114`) | 본문 열람, 텍스트 추출, 요구사항·시퀀스·인터랙션 요약·인용·패러프레이징·저장소 반입 일체 금지 |

**5대 보안 원칙**: ① **Default-Deny**(표지에 `Distribution Statement A` 미확인 시 🔴 DENY), ② **하드 차단 목록**(`A-GRA_standard/Documentation/*.pdf` 텍스트 추출 금지), ③ **우회 유출 차단**(5.0a 하네스 `test_*.py` 시퀀스 전재 금지), ④ **단일 진실 원천 고정**(메시지·필드·enum은 오직 공개 XSD와 Dist A 문서만 인용), ⑤ **Pre-Output Gate**(산출물 작성 후 `Distribution D`/`OPSEC`/`CTI`/`Export Controlled` 및 차단 파일 본문 유출 0건 자체 검증).

---

## 2. 에이전트용 규칙 카드 (Rule Cards)

작업 전 해당하는 규칙 카드만 읽고 **필수 규칙·금지 사항·근거 페이지**를 즉시 판단한다.

### RC-01. A-GRA 6.0a 계층 및 L1 포트 경계
- **적용 상황**: `agent/`, `algorithms/`, `proto/`, `core/` 설계·구현·코드 리뷰 시
- **필수 규칙**:
  1. MA(Mission Autonomy)는 오직 6개 L1 포트(`C2`, `VI`, `MS`, `MP`, `MD`, `P2P`)와 허용된 `EXT` 채널로만 통신한다(`DEC-013`, `DEC-014`).
  2. **VI 책임 분리**: FA(Flight Autonomy)가 안전 한계 및 기체 제어권(`HSA`, `Waypoint Following`, `Curve Following`)과 명령 수락/거부권(`MA_FlightCommandStatus`)을 보유하며, MA는 물리 상태를 직접 덮어쓰지 않는다.
  3. **C2 3범주·RBAC**: C2 상호작용은 `Direct`/`Indirect`/`Responsive` 및 역할 기반 접근 제어(RBAC: QB, LRE 등) 모델을 따른다.
  4. **L2 내부 경계**: A-GRA L2(MA 내부 컴포넌트 인터페이스)는 향후 릴리스 예정이므로 `algorithms/` 내부 모듈(`bt`, `planner`, `CopFusion`, `PayloadTasker`)은 교체 가능한 경계를 유지한다.
- **금지 사항**:
  - `algorithms/` 또는 `agent/`가 `truth/**`, `sim/ctrl/**`, `onboard_batch/**` 내부 상태나 Core/Datalink 구현을 직접 import·구독하는 행위 금지.
  - `A-GRA_standard/Documentation/*.pdf`를 열어 L1 시퀀스를 복사하는 행위 금지.
- **근거**: `ASK 6.0a Start Here Guide.pdf` **p.3–5** (`OV-1`, `L1 Interface Diagram`, `A-GRA Organization`), [44_standards_conformance.md](44_standards_conformance.md) §3 C4.

---

### RC-02. UCI v2.5/v2.6 메시지·6대 Primitive·상태기계 및 v2.6/3.0 변경 대비
- **적용 상황**: `proto/` 신규 메시지 정의, `gateway/` 변환기·상태전이 구현, UCI 스키마 검토 시
- **필수 규칙**:
  1. 모든 STD 메시지는 UCI 6대 Primitive 패턴(`Status-1`, `Data-1`, `DataRecord-1`, `DataRequest-2`, `ActionRequest-2`, `Command-2`) 중 하나에 부합하는 요청/응답 쌍과 상태 enum을 사용한다.
  2. **터미널 상태 불변식**:
     - `Command-2`: `{ACCEPTED, REJECTED, CANCELED}` 이후 동일 `CommandID` 상태 재송신 금지(`DEC-097`).
     - `DataRequest-2` / `ActionRequest-2`: `{COMPLETED, FAILED, CANCELED, REJECTED}` 이후 동일 `RequestID` 상태 재송신 금지.
  3. **단위·좌표계·식별자·시각**: 각도 `rad`, 고도 `MSL`, 속도 `NED`, 자세 `NED→FRD`, UUID 32자 hex, `Timestamp = epoch_utc_us + sim_time_us`(`DEC-098`, `DEC-109`).
  4. **UCI v2.6 주요 변경 인지** (향후 A-GRA 7.x / UCI 2.6 전환 시 영향):
     - 빈 문자열 금지 강화(`OAM-5551`: `QueryString4096Type`, `WhitespaceVisibleString*` `minLength` `0→1`).
     - 3-상태 Optional Boolean → Enum 치환(`OAM-6861`), `xs:hexBinary` → `uci:HexBinaryType`·`xs:duration` → `uci:DurationType`·`xs:dateTime` → `uci:DateTimeType` 통일(`OAM-8602`).
     - `TaskCommandType` 기반 타입 변경(`CapabilityCommandBaseType` → `CommandBaseType`, `OAM-10237`), `CommandStatusType` → `CommandExecutionStatusBaseType` 개명(`OAM-10364`).
     - `VehicleFormationType` 및 편대 형상·신뢰도(`OAM-5708`), `SystemSchedule*` 3종 메시지 신설(`OAM-10369`).
  5. **UCI 3.0 방향 인지 (`UCI-NSC-001`)**: 2027년 초 UCI 3.0에서 `UCI Profiles & Core Messages`, `FoundationalDataTypes.xsd`, `M.N.R` SemVer, 공식 Protobuf/AsyncAPI 모델이 도입될 예정이므로 자체 Protobuf를 "공식 UCI Protobuf"로 오인하지 않는다.
- **금지 사항**:
  - `Command-2` / `*Request-2` 터미널 상태 도달 후 동일 ID로 상태를 다시 발행하는 행위 금지.
  - 현재 A-GRA 6.0a 계약(`006.0.ASK`)을 사용자 결정(`OPN`/`DEC`) 없이 임의로 UCI 2.6 XSD 기준으로 덮어쓰는 행위 금지.
- **근거**: `06_UCI-SPC-002_Rev2_UCI_NormalizedInterfaceSpecification_v2_6.docx` (`Message Primitive Pattern Descriptions`), `04_UCI-SPC-001_Rev6_...v2_6.docx` (`UCI CERTs and GUIDs`, `Message Definition Patterns`), `01_UCI-VDD-001_Rev11_...v2_6.docx` & `03_UCI-STD-002_Rev6_.../VDD.txt`, `UCI-NSC-001_Rev1_Intro_To_3.0_NOSC-1.docx`.

---

### RC-03. OMS v2.5 / LA-CAL 버스·OWP·OMS JSON·외부 봉투
- **적용 상황**: `bus/`, `gateway/`, `gateway/config/lacal_server.yaml`, 외부 C2/LA-CAL 연동 작업 시
- **필수 규칙**:
  1. **ASB 추상화(`DEC-026`)**: 모든 C++/Python 프로세스는 `open_bus`만 경유해 버스를 열며 Zenoh SDK를 직접 호출하지 않는다.
  2. **OWP 1.0 & OMS JSON(`OMSC-SPC-013 RevB`)**: WebSocket 서브프로토콜(`Sec-WebSocket-Protocol: owp`), 텍스트 프레임 명령(`INIT`, `PUB`, `SUB`, `UNSUB`, `MSG`, `+OK`, `-ERR`) 및 OMS JSON 직렬화 규칙을 준수한다.
  3. **토픽 선언 일치**: `gateway/config/lacal_server.yaml`의 `declared.pub`/`declared.sub`와 실제 송수신 토픽이 1:1 일치해야 한다(`C6`).
  4. **외부 봉투(`DEC-111`)**: 외부(MA-C2) 교환 시 `MA_RxDataPayload`/`MA_TxDataPayloadCommand`의 ASCII·`hexBinary`·`SpecificDestinationID` 필터링 규칙을 LA-CAL·STOMP 양 경로에서 일관되게 유지한다.
  5. **최신 `agra_lacal` 하네스 교훈(`4f77382`)**: OMS JSON 문자열 필드에 XML 비호환 제어문자를 넣지 않으며, `topic bindings` 설정을 엄격히 검증한다.
- **금지 사항**:
  - `open_bus` 우회 직접 Zenoh 호출 금지.
  - `lacal_server.yaml`에 선언되지 않은 토픽 발행/구독 금지.
- **근거**: `20_OMSC-SPC-013_RevB_LanguageAgnostic_CAL_Specification_DandD_v2_5.md` (**L459–1231** WebSocket/OWP, **L1232–2290** OMS JSON), `04_OMSC-SPC-001_RevL_CAL_Specification_DandD_v2_5.md` (**L564–1680**), `02_OMSC-STD-001_RevM_OMS_Standard_DandD_v2_5.md` (**L2018–6972**), `../open_arsenal/agra_lacal/README.md`.

---

### RC-04. AMS-GRA v14.0 개념 차용·적용성 추적 및 과장 금지
- **적용 상황**: 아키텍처 문서(`docs/40~48`), 요구사항 적용성 표([46_amsgra_applicability.md](46_amsgra_applicability.md)), 표준 감사 보고서 작성 시
- **필수 규칙**:
  1. AMS-GRA v14.0은 **개념 차용(Concept Borrowing)** 대상이며, 적용 여부는 [46_amsgra_applicability.md](46_amsgra_applicability.md)의 224건 적용성 표(`해당`/`부분`/`해당없음`)와 `DEC`/`IMP`/`TC` 근거 링크로 추적한다(`DEC-093`).
  2. 차용 핵심 개념: ASB(`open_bus`), OMS UoR 서비스 분해(WP8 Payload), Time Distribution(고정 프레임·lockstep), Resource Management, Software Architecture.
  3. 인용 시에는 아키텍처 개념·`GRA-*` ID·짧은 국문 요지·적용성 판정만 기록한다.
- **금지 사항**:
  - 문서·보고서·커밋에 **"AMS-GRA 준수"** 또는 **"공식 A-GRA L1 준수"**(DDS 미충족 등)라고 과장 표기하는 행위 금지(`DEC-093`, `DEC-099`).
  - AMS-GRA PDF의 영문 요구사항 원문(`shall` 문장 전체)을 그대로 복사·전재하는 행위 금지.
- **근거**: `AMS-GRA_standard/Executive_Summary.pdf` (**p.5–23**), `Compliance_Artifacts/Compliance_Assessment_Approach.pdf` (**p.7–18**), [44_standards_conformance.md](44_standards_conformance.md) §1·§3 C7, [46_amsgra_applicability.md](46_amsgra_applicability.md).

---

### RC-05. A-GRA 6.0a XSD 검증 및 알려진 업스트림 이슈
- **적용 상황**: `proto/` ↔ XSD 매핑(`uci_name`, `uci_also`), `gateway/` 직렬화·역직렬화, `qa/conformance` 실행 시
- **필수 규칙**:
  1. **단일 진실 원천**: 모든 `MAPPING_CLASS_STD` 메시지의 `uci_name`/`uci_also`는 `A-GRA_MessageDefinitions_v6_0_a.xsd`(`006.0.ASK`, 총 **860**개 최상위 요소 중 `MA_*` **179**종)에 실존해야 한다. (UCI 2.5 `722`종 / UCI 2.6 `725`종의 단순 상위집합이 아니므로 반드시 6.0a XSD로 검증.)
  2. **Anti-Dummy 원칙**: XSD 통과만을 위해 필수 필드(`WEZ_RequestID`, `MA_WEZ` 사거리 6종·`TimeToRelease`/`TimeToImpact`, `ChangeType`, `SystemPerspective`, `StrikeActivity` 5 boolean 등)에 무의미한 더미 상수를 채우지 않는다.
  3. **대상 지정 4분기(`DEC-128`)**: `MA_PackageSystemType`의 4분기(`ALL`/`NON`/`PackageID`/`SystemID`)를 Gateway 수신 경로에서 일관 처리한다.
  4. **알려진 6.0a XSD 업스트림 결함(`DEC-130`, `DEC-140`)**: `MA_MessageAcknowledgmentConfigurationRequestMDT` (`A-GRA_MessageDefinitions_v6_0_a.xsd` **L56413/L56418**)가 요청 타입임에도 `uci:RequestStatusBaseType`을 오상속하는 업스트림 버그로 구현을 보류하며(오류 보고는 Gateway 경계 `MA_CommErrorReport`로 충족), 차기 A-GRA XSD 업그레이드 시 §3.1.C 체크리스트로 수정 여부를 재확인한다.
- **금지 사항**:
  - `../open_arsenal` 내 XSD 원본 파일을 수정하는 행위 금지.
  - XSD 검증을 통과시키기 위해 의미 없는 0/빈값/고정 UUID 더미를 하드코딩하는 행위 금지.
- **근거**: `A-GRA_standard/Schema/A-GRA_MessageDefinitions_v6_0_a.xsd` (`006.0.ASK`), [checklist_and_guardrails.md](../../.agents/skills/standards-audit/references/checklist_and_guardrails.md) §2 축 A·B.

---

### RC-06. 보안·배포 제한 차단 게이트 (Pre-Output Gate)
- **적용 상황**: 외부 표준 문서를 참조하는 **모든** 조사·설계·코드·문서·보고서 작업 완료 직전
- **필수 규칙**:
  1. 새로 발견한 PDF/DOCX는 본문 읽기 전 표지/헤더에서 `Distribution Statement A` 명시 여부를 먼저 확인한다.
  2. 산출물 작성 완료 후 금지 키워드(`Distribution D`, `OPSEC`, `CTI`, `Export Controlled` 문서 본문 인용) 및 차단 파일(`ASK_6.0a_*_Interface_Volume`, `ASK_6.0a_ICD`, `ASK_6.0a_MA_L1_Compliance_Document`, `test_*.py` 하네스 시퀀스) 내용 유출이 **0건**인지 grep/자체 점검한다.
  3. 외부 폴더(`../open_arsenal`)는 항상 **읽기 전용**으로만 접근한다.
- **금지 사항**:
  - 배포 문구가 없는 문서나 Distribution D 문서를 요약·번역·패러프레이징하여 `swarm_flight` 저장소에 반입하는 행위 일체 금지.
- **근거**: `GEMINI.md` (참고 표준 및 보안 제약), [checklist_and_guardrails.md](../../.agents/skills/standards-audit/references/checklist_and_guardrails.md) §1.

---

### RC-07. WOSA v3.8 (Distro A) 무장 개방형 아키텍처 참조 경계
- **적용 상황**: WP8 Payload(무장·탄약·시커·유도·신관 모델링) 또는 무장 데이터링크·도메인 경계 확장 설계 시
- **필수 규칙**:
  1. WOSA v3.8은 **공중 발사 무장(Air-Launched Weapon) 내부 도메인 논리 인터페이스** 표준(27개 도메인, 바이너리 메시지 테이블·CRC)이며, 플랫폼–임무자율 계층(A-GRA/UCI/OMS)과 계층이 다르다.
  2. `SwarmFlSim`에서는 WP8 무장/임무장비 시뮬레이션의 도메인 분할(예: Mission Autonomy, Guidance, Autopilot, Seeker, Fuze/Effects, Weapon Data Link) 및 데이터 항목 참고용으로만 활용한다.
  3. WOSA 메시지 채택이나 프로토콜 구현을 계약에 반영하려면 반드시 별도 `OPN`/`DEC`를 거쳐야 한다.
- **금지 사항**:
  - WOSA 도메인 메시지를 A-GRA L1(`C2`/`MS`/`VI`) 메시지나 UCI XSD 메시지와 혼용·대체하는 행위 금지.
- **근거**: `WOSA_standard/WOSA_Reference_Architecture_v3.8_DistroA.pdf` (**p.24–28** Scope, **p.36–127** WOSA Domains).

---

## 3. PageIndex (계층형 문서·장·절·페이지 색인)

에이전트는 PDF/DOCX/MD 전체를 읽지 말고 아래 색인에서 **정확한 페이지(또는 라인) 범위만 타깃 조회**한다.

### 3.1 A-GRA 6.0a (`OpenArsenalGit/A-GRA_standard/`)

#### A. 공개 승인 문서 (🟢 ALLOW)
- **`ASK 6.0a Start Here Guide.pdf`** (6쪽, 2026-07-31)
  - `p.1–2`: 표지 및 개정이력 (`5.0a` 2026-04-21 → `6.0a` 2026-07-31) — *키워드: release, version* | *WP0*
  - `p.3–4`: **Mission Autonomy Introduction & OV-1** — DCA 운용 개념(LRE → Hold → QB 편대 배정 → CAP → 교전 승인/자율 사수 지명 → RTB/회피) — *키워드: ACP, QB, LRE, DCA, CAP, RTB* | *WP3, WP4, 시나리오*
  - `p.4–4`: **L1 Interface Diagram** — MA 중심 6개 L1 외부 인터페이스(`C2`, `VI`, `MS`, `MP`, `MD`, `P2P`) 및 L2(MA 내부, 향후 릴리스) 구분 — *키워드: L1, L2, boundary* | *WP0, WP3, WP9*
  - `p.4–5`: **A-GRA Organization** — 6개 L1 인터페이스별 고수준 역할(C2 3범주·RBAC, VI 제어모드 HSA/Waypoint/Curve·FA 거부권, MS DMS/PNT/센서/무장, MP Mission Data Bundle, MD 디브리프, P2P 리더 선출·COP), UCI+MA XSD 및 자동 적합성 하네스 개요 — *키워드: HSA, FA, DMS, COP, RBAC* | *전 WP*
  - `p.6–6`: **Acronyms and Abbreviations & Contact** — 핵심 약어 28종 및 공식 문의처 — *키워드: glossary, acronyms* | *공통*
- **`Schema/A-GRA_MessageDefinitions_v6_0_a.xsd`** (9.0 MB, `version="006.0.ASK"`)
  - 최상위 `<xs:element>` **860종** (UCI 기반 + `MA_*` 확장 **179종**) — 메시지명·필드·enum·카디널리티의 유일한 진실 원천 | *WP0, WP9, `qa/conformance`*
- **`Schema/A-GRA_SecurityMarkings_v6_0_a.xsd`** (193 KB, `version="006.0.ASK"`)
  - A-GRA 메시지 보안 표기(`SecurityInformation`) 스키마 정의 | *WP9*

#### B. 조건부·차단 문서 메타 목록 (본문 조회 제한/금지)
- **🟡 CONDITIONAL**: `ASK_6.0a_Change_Log.pdf` (30쪽, 2026-07-31, 표지 Dist A 미표기) — 장 구조만 기록: `p.1–3` 표지·목차, `p.4` §1.1 Purpose / §1.1.1 Areas of Change(`Schema`, `VI`, `C2`, `P2P`, `MP`, `MD`, `MS`), `p.4–29` §1.2 A-GRA ICD Changes(**열람·전재 금지**), `p.30` Appendix A Acronyms.
- **🔴 DENY (열람·추출·요약 전면 금지)**:
  - `Documentation/ASK_6.0a_VI_Interface_Volume.pdf` (**Distribution D** 명시, `aaabf2c` 핫픽스)
  - `Documentation/ASK_6.0a_{C2,MD,MP,MS,Peer}_Interface_Volume.pdf` (Dist A 미표기)
  - `Documentation/ASK_6.0a_ICD.pdf`, `Documentation/ASK_6.0a_MA_L1_Compliance_Document.pdf` (Dist A 미표기)
  - `../A-GRA_standard-main.zip` (`Documentation/*`), `../A-GRA_test-harness-AGRA_5.0a_v1.2.2.zip`, `../A-GRA_test-harness-main.zip`

#### C. 업스트림 표준 XSD 알려진 버그 및 차기 버전 재확인 체크리스트

향후 A-GRA XSD 신규 버전(`6.0b`, `6.1`, `7.0` 등)이 배포되었을 때 에이전트가 업스트림 결함 해소 여부를 즉시 판별·반영할 수 있도록 아래 항목을 영구 추적한다.

| 항목 | 상세 내용 |
|---|---|
| **버그 대상** | `A-GRA_MessageDefinitions_v6_0_a.xsd` (`version="006.0.ASK"`) 내 `MA_MessageAcknowledgmentConfigurationRequestMDT` (**L56413** complexType 정의, **L56418** `<xs:extension base="uci:RequestStatusBaseType">`) |
| **원인** | 요청(Request) 메시지 데이터 타입임에도 `uci:RequestBaseType` 대신 상태(Status) 기반 타입인 `uci:RequestStatusBaseType`을 오상속하여, 요청 송신 시 상태 전용 필수 필드(`RequestProcessingState` 등)가 강제되는 업스트림 XSD 결함 |
| **현행 조치** | `DEC-130`·`DEC-140`에 따라 `MA_MessageAcknowledgmentConfigurationRequest` 구현은 보류 유지(스키마 임의 수정 금지). 외부 입력 거부 시 표준 오류 보고는 Gateway 경계에서 공개 6.0a XSD 표준 메시지 `MA_CommErrorReport`를 `swarm.c2`로 발행하여 충족(`IMP-GW-051`, `TC-GW-086`) |

**차기 XSD 버전 업그레이드 시 재확인 절차**:
1. **1줄 점검 명령** (신규 `A-GRA_MessageDefinitions_v*.xsd` 입수 직후 실행):
   ```powershell
   Select-String -Path 'third_party\agra_lacal\schema\A-GRA_MessageDefinitions_v*.xsd' -Pattern 'MA_MessageAcknowledgmentConfigurationRequestMDT' -Context 0,6
   ```
   - `L+5` 부근 `<xs:extension base="...">` 값이 여전히 `uci:RequestStatusBaseType`이면 **보류 유지**.
   - `uci:RequestBaseType`으로 수정되었으면 **결함 해소 확인** → 아래 2단계 착수.
2. **수정 확인 시 착수 가이드**:
   - [02_registry.md](../00_core/02_registry.md)에 후속 `OPN`/`CR`을 등록하고 PM·사용자 승인을 받아 착수한다.
   - `gateway/` 수신·응답 변환기(`MA_MessageAcknowledgmentConfigurationRequest` → `MA_MessageAcknowledgmentConfigurationRequestStatus`) 및 `gateway/config/lacal_server.yaml` 토픽 선언을 추가한다.
   - `qa/conformance` C1(적용 범위)·C2(XSD 왕복 검증)·C5(`ActionRequest-2`/`DataRequest-2` 터미널 불변식) 통과를 확인한 뒤 [03_traceability.md](../00_core/03_traceability.md)와 본 문서 체크리스트 상태를 갱신한다.

---

### 3.2 UCI v2.6 및 UCI 3.0 NOSC-1 (`OpenArsenalGit/UCI_standard/`, 전체 🟢 ALLOW Dist A)

> DOCX 파일은 페이지 번호가 뷰어별 유동적이므로 **장·절 제목(Heading1/Heading2)** 기준으로 색인한다.

- **`UCI Release Documentation - Standards Documents/01_UCI-VDD-001_Rev11_UCI_VersionDescriptionDocument_v2_6.docx`** (2026-07-30)
  - `Scope` (`Program Overview`, `Documentation Overview`) — UCI v2.6 문서 패키지 구성 범위 — *키워드: VDD, scope* | *WP0*
  - `Component Documents` — v2.6 구성 문서 5종(VDD Rev11, STD-001 Rev10, STD-002 Rev6, SPC-001 Rev6, SPC-002 Rev2) 버전·일자 표 — *키워드: revision, document list* | *WP0*
  - `Changes for the UCI Schema, Documentation, and Tools` — v2.5/2.5a → v2.6 반영 CR 목록(`OAM-*`), 문서·스키마·도구 변경 요약 — *키워드: changelog, OAM, v2.6* | *WP0, WP9*
  - `Previous Changes ...` — v2.5(2026-01-22) 최초 공개 이력 및 약어표 — *키워드: history* | *참고*
- **`UCI Release Documentation - Standards Documents/02_UCI-STD-001_Rev10_UCI_StandardDocument_v2_6.docx`** (2026-07-30)
  - `Introduction` (`Overview and Purpose`, `Scope and Use`) — UCI 목적(이기종 무인기·임무체계 M2M C2) 및 적용 범위 — *키워드: C2, purpose* | *WP0*
  - `UCI Schema Design` (`Data Format`, `Style and Design`) — XSD 기반 데이터 포맷 및 설계 원칙 개요 — *키워드: XSD, design* | *WP0, WP9*
  - `UCI Compliance` — UCI 적합성 평가 개념 및 요건 — *키워드: compliance, RQMT* | *`qa/conformance`*
  - `Proposing Changes` / `UCI Versioning` (`Standard Versioning`, `Message Versioning`) / `Governance` — 변경 제안·버전 정책·거버넌스 — *키워드: versioning, governance* | *WP0*
- **`UCI Release Documentation - Standards Documents/04_UCI-SPC-001_Rev6_UCI_SchemaStyleAndDesignSpecification_v2_6.docx`** (2026-07-30)
  - `Introduction` & `Reference Documents` — USSDS 역할 및 참조 표준 — *키워드: USSDS* | *WP0*
  - `UCI CERTs and GUIDs` (`Schema Standard and File Structure`, `Naming Requirements`, `Schema Constructs Allowed/Usage`, `Message Primitives`, `Annotations`) — XSD 작성·명명·제약·주석 규범(CERT/GUID) — *키워드: CERT, GUID, naming, minLength, HexBinaryType* | *WP0, WP9*
  - `UCI Schema Structure` (`File Structure`, `Basic UCI Schema Message Structure`, `Message Data Type Construction`) — `MT`/`MDT`/`PET` 계층 및 기본 타입 조립 규칙 — *키워드: MT, MDT, PET, base type* | *WP0, WP9*
  - `Message Definition Patterns` (`Message Primitive Patterns`, `Message Group Patterns`) — Primitive 및 Capability/SupportCapability 그룹 패턴 — *키워드: Capability-3/7/9, group patterns* | *WP8, WP9*
- **`UCI Release Documentation - Standards Documents/06_UCI-SPC-002_Rev2_UCI_NormalizedInterfaceSpecification_v2_6.docx`** (2026-07-30)
  - `Introduction` & `UCI Message Primitive Patterns Overview` — UNIS 목적 및 6대 Primitive 패턴 개요 — *키워드: UNIS, primitives* | *WP0, WP9*
  - `Message Primitive Pattern Descriptions`:
    - `Status-1` / `Data-1` / `DataRecord-1` — 단방향 상태·데이터·레코드 발행 패턴 — *키워드: Status-1, Data-1, DataRecord-1* | *WP1, WP3, WP9*
    - `DataRequest-2` / `ActionRequest-2` / `Command-2` — 요청/명령–상태 응답 쌍 및 터미널 상태 불변식(`UNIS-000093/000099/000105`) — *키워드: Command-2, Request-2, terminal state* | *WP3, WP8, WP9*
  - `Message Usage Descriptions` (`Data Record and List Management Interaction Patterns`) — 목록·레코드 CRUD 상호작용 패턴 — *키워드: DataRecordList, CRUD* | *WP9*
- **`UCI-NSC-001_Rev1_Intro_To_3.0_NOSC-1.docx`** (2026-07-30, **신규**)
  - `Summary of Significant Change` — 2027년 초 UCI 3.0 주요 변경 예고 — *키워드: UCI 3.0, NOSC* | *로드맵*
  - `Scope of Change and Rationale`:
    - `UCI Profiles & Core Messages` — 임무 기능별 프로파일 및 최소 필수 Core Message Set 도입 — *키워드: Profiles, Core Messages* | *WP0, WP9*
    - `UCI Compliance` — System/Subsystem/Service별 적합성 및 필수 Interface Contract 예고 — *키워드: Interface Contract, CERT* | *`qa/conformance`*
    - `UCI Standard & Schema Versioning` — 3자리 SemVer(`M.N.R`: Major/Minor/Errata) 전환 — *키워드: SemVer* | *WP0*
    - `Foundational Data Types` — SI 단위 기반 불변 `FoundationalDataTypes.xsd` 분리 신설 — *키워드: FoundationalDataTypes, SI* | *WP0*
  - `Open Issues and Follow-on Activities` — **컨소시엄 차원의 공식 Protobuf 정의 및 AsyncAPI 모델 개발 진행 중** (자체 Protobuf 충돌 유의) — *키워드: protobuf, AsyncAPI* | *WP0*
- **`UCI Release Documentation - UCI Schema/` (ZIP 2종)**
  - `03_UCI-STD-002_Rev6_UCI_Schema_v2_6-CDRL.zip`: `UCI_MessageDefinitions_v2_6_0.xsd` (**725종**), `UCI_SecurityMarkings_v2_6_0.xsd`, `UCI_Versioning_v2_6_0.xsd`, `VDD.txt` (25건 `OAM-*` 변경 상세) — *WP0, WP9*
  - `05_UCI-SPC-001_Rev6_UCI_Templates_v2_6-CDRL.zip`: Primitive/Capability 템플릿 XSD 13종 (`Command-2`, `DataRequest-2`, `ActionRequest-2`, `Capability-3/7/9` 등) — *WP0*
- **`UCI Starter Kit - Tools/`**
  - `02_UCI_Tools_VDD.pdf` (4쪽, 2026-07-30): `p.1–2` 표지·목차, `p.3–4` §1~3 Starter Kit 도구 목록(SCT v6.0.0, SVCT v2.0.0, MCVT v1.0.0, **Prisma v1.0.0**) — *키워드: SCT, SVCT, MCVT, Prisma* | *WP0*
  - `04_Prisma.zip`: Java 21+ 기반 순수 HTML/CSS UCI XSD 시각화 도구 (`prisma build` / `prisma serve`, 실화면 가이드: [58_uci_prisma_guide.md](../40_reports/58_uci_prisma_guide.md)) — *키워드: XSD viewer* | *개발 보조*

---

### 3.3 OMS v2.5 (`OpenArsenalGit/OMS_standard/`, 전체 🟢 ALLOW Dist A)

> 에이전트는 `docs_official/*.docx` 대신 텍스트 검색·라인 조회가 빠른 **`docs_markdown_unofficial/*.md`**의 아래 라인 범위를 우선 사용한다.

- **`docs_markdown_unofficial/02_OMSC-STD-001_RevM_OMS_Standard_DandD_v2_5.md`** (11,359줄)
  - `L594–862`: **Introduction** — OMS 사업 목표·핵심 기술 속성·접근법 — *키워드: OMS, MOSA* | *설계*
  - `L863–1289`: **Key Terms & Key Elements of OMS** — OMS 참조 아키텍처, 메시지 세트, 거버넌스, 사이버보안 가이드 — *키워드: Reference Architecture, UoR* | *WP0*
  - `L2018–6972`: **Architecture Elements and OMS Data Exchanges** — `Service`(L2065), `Subsystem`(L2483), `OMS Data Exchanges`(L3822), `Isolators`(L6042), `Platform`(L6276), `Mission Package`(L6961) — *키워드: Service, Subsystem, Isolator, Data Exchange* | *WP0, WP8, WP9*
  - `L6973–7691`: **Compliance** — Tier별·요소별 적합성(Service/Subsystem/Platform/Mission Package) — *키워드: compliance tiers* | *`qa/conformance`*
  - `L7692–11270`: **VCRM & Assessment Approaches** — 검증 교차 참조 매트릭스 및 단계별 테일러링 — *키워드: VCRM, tailoring* | *참고*
  - `L11310–11359`: **Appendix A – OMS Implementation Patterns** — Adapter 구현 패턴 — *키워드: adapter* | *WP9*
- **`docs_markdown_unofficial/04_OMSC-SPC-001_RevL_CAL_Specification_DandD_v2_5.md`** (1,703줄)
  - `L221–563`: **Introduction / Scope / CAL Terms** — CAL API, Client/Implementation/Instance, Topic, Abstract Service Bus(ASB) 정의 — *키워드: CAL, ASB, topic* | *WP0 (`bus/`)*
  - `L564–1680`: **CAL Requirements** — 일반 요건(L567), 인터페이스(L702), 초기화(L794), 토픽(L840), 메시지(L880), Writer/Reader(L1152/L1198), QoS(L1327), ASB 연결 상태(L1472) — *키워드: QoS, reader, writer, init* | *WP0, WP9*
  - `L1681–1703`: **CAL CERT Verification & Glossary** — CAL 검증 항목 — *키워드: CERT* | *`qa/conformance`*
- **`docs_markdown_unofficial/20_OMSC-SPC-013_RevB_LanguageAgnostic_CAL_Specification_DandD_v2_5.md`** (2,301줄, **Gateway/LA-CAL 핵심 규격**)
  - `L185–458`: **Introduction / Scope / Terms** — LA-CAL Client/Server, Service Identifier, Subscription Groups — *키워드: LA-CAL, CAL Server, subscription group* | *WP9*
  - `L459–1231`: **Protocols — The WebSocket Protocol (OWP 1.0)** — `Sec-WebSocket-Protocol` 협상, `INIT`/`PUB`/`SUB`/`UNSUB`/`MSG`/`+OK`/`-ERR` 프레임 문법 및 `CERT LACAL-*` 요건 — *키워드: OWP, WebSocket, INIT, PUB, SUB, LACAL* | *WP9 (`gateway/`)*
  - `L1232–2290`: **CAL Message Formats — OMS JSON** — XSD ↔ OMS JSON 매핑 규칙(타입·배열·choice·네임스페이스·`hexBinary`·문자열 제약) — *키워드: OMS JSON, serialization, choice* | *WP9, `agra_lacal`*
- **기타 OMS v2.5 보조 문서 (`docs_markdown_unofficial/`)**:
  - `01_OMSC-VDD-001_RevM_...md` (v2.4→v2.5 변경점), `03_OMSC-STD-002_RevM_...md` (약어·용어집), `06_OMSC-SPC-008_RevK_CxxCALSpec_...md` (C++ CAL), `09_OMSC-GDE-003_RevD_CybersecurityGuide_...md` (사이버보안), `14_1/14_2_OMSC-*ServiceContract*` (서비스 계약 템플릿/작성 지침).

---

### 3.4 WOSA v3.8 (`OpenArsenalGit/WOSA_standard/`, 🟢 ALLOW Dist A, 신규)

- **`WOSA_Reference_Architecture_v3.8_DistroA.pdf`** (398쪽, 2026-09, `AFRL-2026-1672`)
  - `p.24–28`: **1. INTRODUCTION** — WOSA 목적(공중 발사 무장 도메인 분할 및 공통 인터페이스), 버전 규칙, 검증·모듈성 평가 — *키워드: WOSA, weapon domain, modularity* | *WP8 참고*
  - `p.29–35`: **2. APPLICABLE DOCUMENTS AND ABBREVIATIONS** — 관련 DoD/산업 표준 및 약어표 — *키워드: acronyms* | *공통*
  - `p.36–127`: **3. LOGICAL INTERFACE (WOSA Domains)** — 27개 무장 도메인별 논리 인터페이스 및 발행/구독 메시지 정의:
    - `p.36–43`: 도메인 개요, 색상 규칙, Generic/Metamodule 메시지, 데이터 표현 — *키워드: data representation* | *WP8*
    - `p.44–50`: **Munitions Data Bus** (`p.44–46`), **Mission Autonomy Domain** (`p.47–50`) — 무장 내 자율/임무 도메인 — *키워드: Mission Autonomy, Munitions Bus* | *WP3, WP8*
    - `p.51–58`: **Platform External Comms** (`p.51–52`), **Weapon Data Link External Comms** (`p.53–54`), Test/GSE (`p.55–58`) — 무장 데이터링크 경계 — *키워드: WDL, external comms* | *WP2, WP8*
    - `p.59–72`: **Clock** (`p.59–61`), **Navigation** (`p.62–65`), **Target State Estimator** (`p.66–68`), **Guidance** (`p.69–70`), **Autopilot** (`p.71–72`) — 유도·항법·제어(GNC) 및 표적 추정 도메인 — *키워드: GNC, TSE, guidance, autopilot* | *WP1, WP8*
    - `p.73–96`: **Seeker** (`p.73–75`), **IMU** (`p.76–78`), **Air Data** (`p.79–82`), **Fuze/Effects** (`p.83–85`), **Propulsion** (`p.86–88`), **Air Frame Control** (`p.89–92`), **Power Management** (`p.93–96`) — 탐색기·신관·추진·구동 — *키워드: seeker, fuze, propulsion* | *WP1, WP8*
    - `p.97–127`: **Aiding Nav 9종** (GPS `p.97–98`, Altimeter `p.99–102`, Doppler `p.103–106`, Vision `p.107–110`, Terrain `p.111–114`, eLoran `p.115–117`, RelNav `p.118–120`, Celestial `p.121–124`, Magnetometer `p.125–127`) — 항법 보강 센서 — *키워드: GPS, RelNav, TRN* | *WP1*
  - `p.128–128`: **4. WIRELESS COMMUNICATIONS INTERFACE** — 무선 통신 인터페이스 개요 — *WP2*
  - `p.129–383`: **5. INFORMATION SHEETS** — 메시지 ID 요약(`p.129–142`), 일반 요건·엔디안·CRC·최대 크기(`p.143–146`), **Message Tables**(`p.147–323`), **Message Sub-Structures**(`p.324–380`), Domain Parameters(`p.381–383`) — *키워드: message table, endianness, payload* | *WP8*
  - `p.384–398`: **6–9. REQUIREMENTS / CRC / MODEL / EXAMPLES** — WOSA 요건 목록(`p.384–386`), C 언어 CRC 구현(`p.387–394`), GRA 모델(`p.395`), 가변 길이 메시지 예제(`p.396–398`) — *키워드: CRC, GRA model* | *WP8*

---

### 3.5 AMS-GRA v14.0 (`OpenArsenalGit/AMS-GRA_standard/`, 🟡 CONDITIONAL `UNLIMITED RIGHTS`)

> 원문 요구 문장(`shall`) 직전재 금지. 개념·목차 위치·[46_amsgra_applicability.md](46_amsgra_applicability.md) 추적 확인 용도로만 사용한다.

- **`Executive_Summary.pdf`** (33쪽)
  - `p.5–10`: **Executive Summary** — 개방형 임무체계(OMS) 배경 및 AMS-GRA 개요
  - `p.11–19`: **Technical Preface** — AMS-GRA 구조, 구성 요소(MPU/서비스), Mission Thread 예시
  - `p.20–23`: **AMS GRA Document Catalog** — 전체 21개 문서 목록 및 역할
  - `p.24–33`: **Change Log / Acronyms / Revision History** — v14.0 변경 이력 및 약어
- **`Compliance_Artifacts/Compliance_Assessment_Approach.pdf`** (49쪽)
  - `p.5–6`: **Overview** — 목적·범위·참조 문서
  - `p.7–19`: **AMS GRA Compliance & Standards** — OMS와의 관계(`p.7`), 적합성 접근법·기본 규칙·평가 프레임워크(`p.8–17`), 표준·조달 모델(`p.18–19`)
  - `p.20–45`: **Compliance Requirements 목차 범위** — Mission System(`p.20–26`), MPU(`p.27–39`), Development Kit(`p.40–45`) *(세부 적용성 판정은 [46_amsgra_applicability.md](46_amsgra_applicability.md) 참조)*
  - `p.46–49`: **Acronyms & Revision History**
- **`Glossary.pdf`** (32쪽): `p.4–28` 용어집, `p.29–32` 약어·개정이력.
- **`Architecture_Volumes/` (16종, 페이지 수 카탈로그)** & **`Interface_Description_Documents/` (2종)**:
  - 핵심 소프트웨어·인프라 관련: `Software_Architecture.pdf`(23p), `Mission_System.pdf`(29p), `Mission_Agnostic_Service_Infrastructure.pdf`(22p), `Resource_Management.pdf`(29p), `Time_Distribution.pdf`(15p), `OMS_Service_MPU.pdf`(18p), `AMS_GRA_Service_MPU.pdf`(19p), `Armament.pdf`(12p), `Pilot_Vehicle_Interface.pdf`(12p).
  - 하드웨어·RF/IR MPU 및 IDD (시뮬레이터 대부분 `해당없음`): `Assembly.pdf`(14p), `Data_Storage_MPU.pdf`(18p), `Digital_Payload_Processor_MPU.pdf`(27p), `Local_Function_MPU.pdf`(14p), `Multi_Function_Aperture_MPU.pdf`(50p), `Processor_Chassis_and_Backplane_MPU.pdf`(18p), `Switch_MPU.pdf`(18p), `IR_MEL_IDD.pdf`(75p), `RF_MEL_IDD.pdf`(129p).

---

### 3.6 기타 공개 참고자료 및 `agra_lacal` 도구 색인

- **`../open_arsenal/agra_lacal/`** (Python 3.12, HEAD `4f77382`, 2026-12-07):
  - `README.md` / `docs/guide.md`: LA-CAL 서버·클라이언트 구조, Cyclone DDS 연동, `la-cal-harness` 통과 설정(`config/la_cal_harness.yaml`)
  - `server/omsjson.py`, `server/owp_codec.py`, `server/session.py`: OMS JSON 변환·OWP 코덱·세션 CERT 구현 참고
  - `dms/exi.py`, `dms/gateway.py`, `idl/MA_DataPayloadWrapper.idl`: DMS over-the-air EXI 게이트웨이 참고
- **`../open_arsenal/reference/`**:
  - `20240829_DAU Live Event_Next-Gen Acq - PA Approved.pdf` (14쪽, PA Approved): `p.7–11` MOSA 생태계(AMS-GRA, A-GRA 위치) 개요
  - `Face Technical standard E3p2.pdf` (592쪽, FACE 3.2): `p.23–36` Introduction·Definitions·Architectural Overview (참고용)

---

## 4. 에이전트 조회 워크플로 (작업 유형별 권장 순서)

| 작업 유형 | 1단계 (규칙 확인) | 2단계 (정밀 조회 대상) | 3단계 (검증 게이트) |
|---|---|---|---|
| **① Proto / 계약 변경 (`proto/`, `docs/00_core/10_contracts.md`)** | `RC-01`, `RC-02`, `RC-05` | 1. `A-GRA_MessageDefinitions_v6_0_a.xsd`에서 `uci_name`/`uci_also`·필드·enum 실존 확인<br>2. `06_UCI-SPC-002` Primitive 패턴·터미널 상태 확인<br>3. `01_UCI-VDD-001` / `UCI-NSC-001`에서 v2.6·3.0 영향 여부 확인 | `qa/conformance` C1·C2 검증 + `RC-06` 보안 게이트 |
| **② Gateway 변환기 / LA-CAL 수정 (`gateway/`, `bus/`)** | `RC-02`, `RC-03`, `RC-05` | 1. `20_OMSC-SPC-013` MD **L459–1231** (OWP) / **L1232–2290** (OMS JSON)<br>2. `A-GRA_MessageDefinitions_v6_0_a.xsd` 필수 필드(Anti-Dummy) 및 `MA_PackageSystemType` 4분기<br>3. `agra_lacal/server/omsjson.py`·`session.py` 최신 `la-cal-harness` 수정 참고 | `qa/conformance` C2·C3·C5·C6 + `gateway/config/lacal_server.yaml` 대조 |
| **③ 주기적 표준 감사 (`standards-audit`)** | `RC-01`~`RC-06` 전체 | 1. [standards-audit SKILL.md](../../.agents/skills/standards-audit/SKILL.md) 절차 실행<br>2. `OpenArsenalGit` 5개 저장소 HEAD 변동 확인(§1.1 표 갱신)<br>3. [46_amsgra_applicability.md](46_amsgra_applicability.md) 링크·과장 표현 점검 | `pytest qa/conformance/tests` + `RC-06` Pre-Output Gate |
| **④ 운용 시나리오 / WP8 무장·임무장비 확장** | `RC-01`, `RC-04`, `RC-07` | 1. `ASK 6.0a Start Here Guide.pdf` **p.3–5** (OV-1·L1 역할)<br>2. `WOSA_Reference_Architecture_v3.8_DistroA.pdf` **p.44–96** (해당 무장 도메인만 타깃 조회)<br>3. `02_OMSC-STD-001` MD **L2065–2482** (OMS Service 분해) | A-GRA L1 경계(`DEC-013`) 및 WOSA 계층 분리(`RC-07`) 유지 확인 |
| **⑤ UCI v2.6 / 3.0 업스트림 추적·전환 검토** | `RC-02`, `RC-05` | 1. `03_UCI-STD-002_Rev6_.../VDD.txt` (25건 `OAM-*` 변경 목록)<br>2. `UCI-NSC-001_Rev1_Intro_To_3.0_NOSC-1.docx` (3.0 프로파일·SemVer·Protobuf 예고)<br>3. 필요 시 `04_Prisma.zip`으로 XSD 구조 시각화 | A-GRA 6.0a XSD 기준선 유지; 변경 필요 시 `OPN` 등록 후 사용자 결정 대기 |

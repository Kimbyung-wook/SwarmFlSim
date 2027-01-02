# UCI OPTIC 핵심 사용 가이드

- **대상 도구**: `open-arsenal/uci-optic` (`main` `7a13d49b`, **Open Platform Traffic Information Center**, Java 25 / JavaFX 25)
- **적용 목적**: `SwarmFlSim`의 OMS LA-CAL(`third_party/agra_lacal`, `oms-da-cal`) 경계에서 오가는 공개 A-GRA 6.0a(`006.0.ASK`) UCI 트래픽의 **실시간 관측·필터·녹화·편집·발행·재생**
- **관련 문서**: [COMPLIANCE.md](../../COMPLIANCE.md) · [55_open_arsenal_guide.md](../10_architecture/55_open_arsenal_guide.md) · [56_oms_service_contract.md](56_oms_service_contract.md) · [42_user/09_gateway.md](../20_manuals/42_user/09_gateway.md)

---

## 1. 개요 및 역할

- **핵심 역할**: Java SPI(`CommunicationsProvider`) 기반 데스크톱 UCI 메시지 트래픽 모니터·시험 도구.
- **기본 통신 백엔드**: `optic-lacal-provider` 내장 — OMS LA-CAL(OWP 1.0 WebSocket + OMS JSON) 서버에 접속해 `OPTIC_SCHEMA_DIR`의 모든 XSD 메시지 타입을 자동 구독(`topic == MessageName`).
- **주요 기능**:
  - 실시간 수신 현황 매트릭스(`Matrix View`) 및 시간순 목록(`Table View`)
  - 메시지 트리·XML·JSON 상세 인스펙터 및 히스토리 슬라이더
  - 필터(`Filters`)·녹화(`Recording`)·가져오기/내보내기(`Import`/`Export`, 최대 1,000,000건)
  - 시퀀스 일괄 발행(`Sequence Publisher`)·대체 토픽 구독(`Alternative Topics`)·`Light`/`Dark` 테마 전환

---

## 2. 요구사항 · 빌드 순서 · 실행 환경변수

### 2.1 실행 및 빌드 요구사항
| 항목 | 요건 | 비고 |
|---|---|---|
| **JDK / JavaFX** | **JDK 25** (`maven.compiler.release=25`), **JavaFX `25.0.2`** | Maven이 플랫폼별 JavaFX 모듈 자동 다운로드 |
| **빌드 도구** | **Apache Maven 3.9+** | `assemble-linux`(`OPTIC.sh`) / `assemble-windows`(`OPTIC.bat`) 자동 프로파일 |
| **Linux 헤드리스/Xvfb** | `xvfb`, `openbox`, `libgtk-3-0`, `libgl1`, `fontconfig` + `-Dprism.order=sw` | 소프트웨어 렌더링 검증 완료 (`maven:3.9-eclipse-temurin-25`) |

### 2.2 4단계 빌드 순서 (의존성 순서 필수)
```bash
git clone https://github.com/open-arsenal/uci-optic.git
cd uci-optic
cd optic-plugin-api    && mvn install -DskipTests
cd ../optic-core-plugins && mvn install -DskipTests
cd ../optic-lacal-provider && mvn install -DskipTests
cd ..                  && mvn install -DskipTests
```
- 빌드 산출물 실행 경로: `target/optic/OPTIC.bat` (Windows) 또는 `target/optic/OPTIC.sh` (Linux).

### 2.3 필수 실행 환경변수
| 환경변수 | 필수 여부 | 설명 / 예시 |
|---|---|---|
| `OPTIC_SCHEMA_DIR` | **필수** | 공개 UCI/A-GRA XSD 디렉터리 경로 (예: `third_party/agra_lacal/schema`, `006.0.ASK`) |
| `OPTIC_LACAL_ADDRESS` | 선택 (권장) | 접속할 LA-CAL WebSocket URI (기본 `ws://127.0.0.1:8080`, 예: `ws://127.0.0.1:8765`) |

---

## 3. 화면별 UI 구성 및 핵심 기능 (실기동 캡쳐)

> 아래 4개 화면은 `open-arsenal/uci-optic`(`7a13d49b`)을 Docker(`maven:3.9-eclipse-temurin-25` + Xvfb `1600×960`)에서 직접 빌드·기동하여 `third_party/agra_lacal`(`006.0.ASK`) 실시간 트래픽 10종을 수신한 실제 JavaFX GUI 캡쳐다.

### 3.1 상단 메뉴바 및 메인 화면 — `Matrix View`
![OPTIC 메인 화면 Matrix View](../img/uci_optic_01_main.png)

- **메뉴바 구성**:
  - `File`: `Clear Messages`, `Clean Messages`, `Clear Everything`, `Themes` (`Light` / `Dark`), `Import`, `Export` (`XML (*.xml)` / `JSON (*.json)`, 최대 1,000,000건), `Quit`
  - `Tools`: `Sequence Publisher`, `Alternative Topics`
  - `Plugins`: 핵심 뷰 토글 (`Matrix View`, `Table View`)
  - `Help`: `About`, `User Guide` (`UserGuide.pdf` 내장)
  - **우측 상태 표시**: `ASB Connection` (녹색=연결 정상), `Memory Usage` 실시간 게이지
- **좌측 사이드바**: 상단 **Filters** 토글(활성/비활성 필터 관리), 하단 **Recording** 토글(디렉터리·파일명 지정 실시간 녹화).
- **`Matrix View`**: `SystemID` 행 × 수신 `Topic` 열 매트릭스, 전체/토픽별 누적 카운터·정렬(`SORT SYSTEMS`/`SERVICES`/`TOPICS`). 셀 더블클릭 시 메시지 상세 인스펙터 탭이 열린다.

### 3.2 시간순 메시지 목록 — `Table View`
![OPTIC Table View](../img/uci_optic_02_table.png)

- `Plugins → Table View`로 활성화.
- **표시 열**: `Topic`, `Time Received`, `Timestamp`, `System ID`, `System Label`, `Service ID`, `Service Label`, `Publish` (행 단위 즉시 재발행 버튼).
- 상단 검색 입력창·`Clear` 버튼·`Column Visibility` 드롭다운으로 대량 트래픽 중 원하는 토픽과 열만 선별 관측.

### 3.3 메시지 상세 인스펙터 — `Message Display`
![OPTIC 메시지 상세 인스펙터](../img/uci_optic_03_detail.png)

- `Matrix View` 카운터 셀 또는 `Table View` 행을 더블클릭해 열람.
- **핵심 컨트롤**:
  - 상단 타임라인 슬라이더 및 `처음`/`이전`/`다음`/`최신` 이동 버튼(예: `1 / 50`)
  - `XML` / `JSON` / `Tree` 3가지 포맷 즉시 전환
  - `SecurityInformation`, `MessageHeader`(`SchemaVersion: 006.0.ASK`, `Mode: SIMULATION`, `Timestamp`), `MessageData` 계층 구조 검증 가능

### 3.4 시퀀스 발행 및 대체 토픽 — `Tools` (`Sequence Publisher`)
![OPTIC Sequence Publisher](../img/uci_optic_04_tools.png)

- **`Tools → Sequence Publisher`**:
  - `Add Messages` / `Add Delay` / `Clear Sequence`: 저장된 UCI XML/JSON 파일과 지연(ms)을 조합해 시험 시퀀스 구성.
  - `Publish` / `Modify Iterations` / `Update Timestamp`: 반복 횟수 지정 및 발행 시점 UTC 타임스탬프 자동 갱신 후 LA-CAL 버스로 일괄 송신.
- **`Tools → Alternative Topics`**:
  - 기본 토픽(`topic == MessageName`) 외 커스텀 토픽(예: `swarm.vi`, `swarm.c2`, `swarm.p2p`, `swarm.ms`, `swarm.mp`)을 특정 UCI 메시지 타입에 추가 구독·해제할 때 사용.

---

## 4. SwarmFlSim 연동 방법 및 주의사항

### 4.1 `agra_lacal` / `oms-da-cal` 연동 팁
1. **스키마 경로 지정**: `OPTIC_SCHEMA_DIR`에 `SwarmFlSim` 공개 6.0a XSD 디렉터리(`third_party/agra_lacal/schema`)를 지정하면 OPTIC 창 제목에 `006.0.ASK`가 표시된다.
2. **미등록 서비스 허용 확인**: OPTIC은 `INIT` 시 `service_id=OPTIC`으로 접속하므로, `agra_lacal` 연동 시 설정에 `accept_unknown_services: true`를 켜거나 `services:`에 `OPTIC` 항목을 등록한다.
3. **토픽 이름 매칭**:
   - OPTIC 기본 구독은 `topic == MessageName`(예: `MA_NavigationReport`, `MA_TaskStatus`)이다.
   - `SwarmFlSim Gateway`의 인터페이스 토픽(`swarm.vi`, `swarm.c2`, `swarm.p2p`, `swarm.ms`, `swarm.mp`)을 관측하려면 **`Tools → Alternative Topics`**에서 해당 토픽과 메시지 타입(봉투 켬 시 `MA_TxDataPayloadCommand` / `MA_RxDataPayload`)을 추가 구독한다.
   - 이기종 `oms-da-cal`(`v1.0.0`)은 **1토픽 = 1메시지**를 강제하므로 OPTIC 기본 토픽 모델과 자연스럽게 맞는다([56_oms_service_contract.md](56_oms_service_contract.md) §5.2).

### 4.2 한계 및 운용 주의사항
- **GUI 전용 도구**: CLI/헤드리스 자동 판정 모드가 없어 CI·`qa/conformance` 자동 검증 파이프라인에서는 제외한다([COMPLIANCE.md](../../COMPLIANCE.md) §3).
- **메모리·대용량 주의**: `Import`/`Export` 상한은 1,000,000건이며, 장시간 고주기(50–100 Hz) 시뮬레이션 관측 시 상단 `Memory Usage`를 모니터링하고 필요 시 `File → Clean Messages` 또는 필터로 수신 대상을 제한한다.
- **보안 가드레일**: `OPTIC_SCHEMA_DIR`에는 반드시 공개(Distribution A) `A-GRA_MessageDefinitions_v6_0_a.xsd`만 지정한다.

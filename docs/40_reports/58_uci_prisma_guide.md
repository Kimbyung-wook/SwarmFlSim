# `uci-prisma` 실사용 가이드 (A-GRA 6.0a / UCI XSD 시각화)

- **대상 도구**: [`open-arsenal/uci-prisma`](https://github.com/open-arsenal/uci-prisma) (`1.0.0`, 기준 커밋 `f3f6f96b`, JRE 8+)
- **기준 스키마**: `third_party/agra_lacal/schema/A-GRA_MessageDefinitions_v6_0_a.xsd` (`Schema Version: 6.0.ASK`, Distribution Statement A)
- **연계 문서**: [55_open_arsenal_guide.md](../10_architecture/55_open_arsenal_guide.md), [44_standards_conformance.md](../10_architecture/44_standards_conformance.md)

---

## 1. 개요 및 역할

- **Pure HTML/CSS 기반 XSD 시각화기**: UCI/A-GRA 대규모 XML Schema(XSD)를 별도 플러그인 없이 브라우저에서 트리 형태로 탐색한다.
- **핵심 표시 정보**:
  - 최상위 메시지(`Elements`) · 복합 타입(`ComplexTypes`) · 단순/열거 타입(`SimpleTypes`) 분류 색인
  - 필드명, XSD 타입, 다중도(`1..1` 필수 / `0..1` 선택 / `1..unbounded` 반복), `xs:enumeration`·`xs:whiteSpace` 제약 조건
  - XSD `<xs:annotation>` 원문 설명 및 `UCI_PRIMITIVE`(예: `Command-2`) 메타데이터
- **SwarmFlSim 내 역할**: `proto/`·`gateway/` 설계·리뷰 시 공개 6.0a XSD의 필수 필드·계층 구조·열거값을 코드 없이 즉시 대조하는 시각 레퍼런스다.

---

## 2. 실행 방식 비교 및 재현 명령

### 2.1 실행 모드 비교 (`serve` vs `build`)

| 항목 | `serve` (권장) | `build` (주의) |
|---|---|---|
| **동작 방식** | 내장 HTTP 서버가 요청 페이지 온디맨드 렌더링 | 스키마 내 모든 Element·Type을 정적 HTML로 일괄 생성 |
| **디스크 사용량** | **0 B** (메모리 온디맨드) | A-GRA 6.0a 기준 **6,795개 파일 / ~15.37 GB** (`--format=html`) |
| **권장 용도** | 일상 XSD 조회, 개발·리뷰 중 즉시 확인 | 오프라인 정적 호스팅이 꼭 필요한 경우(`--format=javascript` 권장) |

### 2.2 출력 포맷 옵션 (`--format`)

- `--format=html` (기본값): 순수 HTML/CSS 체크박스 트리. 외부 JS 없이 즉시 노드를 펼칠 수 있으나 대형 메시지 단일 페이지가 수십 MB까지 커질 수 있음(예: `MA_TaskCommand.html` ~22 MB).
- `--format=javascript`: 인덱스 실시간 검색창(`Element Name` 필터) 제공 및 `static/schema-data.js`(~12 MB) 기반 동적 렌더링. 단, `serve` 모드에서는 첫 요청 시 `schema-data.js` 생성에 수십 초가 걸릴 수 있음.

### 2.3 Docker 재현 명령 (Windows PowerShell 기준)

```powershell
# 1) uci-prisma 저장소 준비 (최초 1회)
git clone https://github.com/open-arsenal/uci-prisma "$env:TEMP\open_arsenal_verify\uci-prisma"

# 2) 공개 A-GRA 6.0a XSD 대상 온디맨드 HTTP 서버 기동 (포트 18088)
$prismaDir = "$env:TEMP\open_arsenal_verify\uci-prisma"
$schemaDir = (Resolve-Path "third_party/agra_lacal/schema").Path

# Pure HTML/CSS 모드 (트리 즉시 펼치기 권장)
docker run --rm -it --name p4-prisma-serve -p 127.0.0.1:18088:18088 `
  -v "${prismaDir}:/work" -v "${schemaDir}:/schema:ro" -w /work `
  gradle:8-jdk21 gradle run --no-daemon `
  "--args=serve /schema/A-GRA_MessageDefinitions_v6_0_a.xsd --port=18088"

# 인덱스 검색창이 필요한 경우 끝에 --format=javascript 추가
```

- 기동 후 브라우저에서 `http://127.0.0.1:18088/` 접속.

---

## 3. 화면별 UI 구성 및 핵심 사용법

### 3.1 메시지·타입 색인 및 실시간 검색 (`/`)

![uci-prisma A-GRA 6.0a 메시지 인덱스 및 실시간 검색 화면](../img/uci_prisma_01_index.png)

- **상단 헤더**: 우측 상단 `Schema Version: 6.0.ASK` 및 중앙 `Distribution Statement A` 공개 배포 문구 확인.
- **실시간 검색 (`--format=javascript`)**: 검색창에 접두어(예: `MA_Task`)를 입력하면 일치 건수(`Found 35 items`)와 함께 세 섹션이 즉시 필터링됨.
- **3분류 색인**:
  - `Elements` (청록 테두리): 최상위 UCI/A-GRA 메시지 (`MA_Task`, `MA_TaskCommand`, `MA_TaskPlan` 등)
  - `ComplexTypes` (파랑 테두리): 메시지 데이터 타입(`*MDT`, `*MT`, `*Type`)
  - `SimpleTypes` (적색 테두리): 열거형(`*Enum`) 및 원시 제약 타입

### 3.2 메시지 요소 상세 (`/element/<MessageName>.html`)

![uci-prisma MA_TaskCommand 요소 계층 트리 상세](../img/uci_prisma_02_element.png)

- **루트 박스**: 메시지명(`MA_TaskCommand`), XSD 설명, UCI 패턴(`UCI_PRIMITIVE: Command-2`) 표시.
- **계층 트리 펼치기**: 각 박스 제목을 클릭하면 하위 필드가 우측으로 단계별 전개됨.
  - `SecurityInformation (1..1)` · `MessageHeader (1..1)` · `MessageData (1..1)` 표준 3단 봉투 구조 확인
  - `MessageData` 전개 시 `Command` (`uci:MA_TaskCommandType`, `1..unbounded`)의 **이중 테두리(반복 요소)** 시각화 확인

### 3.3 복합 타입 상세 (`/complexType/<TypeName>.html`)

![uci-prisma MA_TaskCommandMDT 복합 타입 및 다중도 제약 상세](../img/uci_prisma_03_complex_type.png)

- **다중도·제약 판별**:
  - `1..1` (실선 박스): 필수 단일 필드 (누락 시 XSD 검증 실패)
  - `0..1` (점선 박스, `.opt`): 선택 필드
  - `1..unbounded` (이중 테두리, `.mult`): 1건 이상 반복 배열 필드
- **활용 포인트**: `MA_TaskCommandMDT` → `Command` → `Capability` (`uci:MA_TaskCapabilityCommandType`, `1..1`)처럼 Gateway JSON/XML 변환기 작성 전 중첩 래퍼 이름을 정확히 대조할 때 유용.

### 3.4 열거형·단순 타입 상세 (`/simpleType/<EnumName>.html`)

![uci-prisma CommandStateEnum 열거형 및 제약 조건 상세](../img/uci_prisma_04_simple_type.png)

- **제한 조건(Facet) 목록**: `xs:whiteSpace` (`preserve`) 및 `xs:enumeration` 허용값(`NEW`, `UPDATE`, `CANCEL`)과 각 값의 공식 정의를 한눈에 확인.
- **활용 포인트**: `proto/` 열거값과 `gateway/src/swarm_gateway/converters/` 문자열 매핑 시 대소문자·철자·허용 범위를 XSD 원문과 오차 없이 검증 가능.

---

## 4. SwarmFlSim 활용 시나리오 및 제약사항

### 4.1 SwarmFlSim 개발 시 활용 시나리오
- **WP0 (`proto/`)**: 신규 STD 메시지 추가 전 공개 6.0a XSD에서 해당 `MA_*` 요소 존재 여부 및 `UCI_PRIMITIVE` 패턴 확인.
- **WP9 (`gateway/`)**: `converters/*.py` 작성·수정 시 `MDT` 필수 필드(`1..1`), `choice` 분기, `*Enum` 허용 문자열 대조.
- **QA (`qa/conformance/`)**: C2 XSD 검증 실패 또는 부정 테스트 케이스 작성 시 누락 가능한 필수 필드·잘못된 Enum 값 신속 식별.

### 4.2 운영 제약 및 주의사항
- **로컬 `04_Prisma.zip` `lib/` 공백 주의**: 로컬 아카이브 배포본(`04_Prisma.zip`)은 `lib/` 디렉터리가 비어 있어 단독 실행이 불가함. 반드시 GitHub 원본(`open-arsenal/uci-prisma`) + Gradle(`gradle:8-jdk21`) 환경에서 실행할 것.
- **대용량 정적 산출물 미커밋 원칙**: `build` 명령으로 생성되는 정적 HTML(`~15.37 GB`) 및 `.gradle`/`build` 캐시는 **절대 본 저장소에 커밋하지 말고** `$env:TEMP` 등 외부 임시 경로에서만 운용할 것.
- **Distribution A 범위 준수**: 공개 배포(`Distribution Statement A`) XSD만 입력하며, 배포 제한(Distribution D) 문서 내용은 저장소에 기재하지 않는다.

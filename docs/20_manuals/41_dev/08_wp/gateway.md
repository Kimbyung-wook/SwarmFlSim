# 8. WP9 A-GRA Gateway (`gateway/`)

## 책임

GCS 쪽 지상 참여자이고 내부 메시지와 외부 UCI 메시지를 변환한다(DEC-068, DEC-069). 계약 0.25.0(DEC-125)부터 루트 uv workspace 멤버로 통합됐다. 운용 절차는 사용자 매뉴얼 [9장](../../42_user/09_gateway.md), 설계는 [gateway/README.md](../../../../gateway/README.md).

## 구조

| 경로 | 내용 |
|---|---|
| `src/swarm_gateway/__main__.py` | 진입점 |
| `src/swarm_gateway/gateway.py` | 1단계·2단계 처리, 카운터, 거부 기록 |
| `src/swarm_gateway/mapping.py` | proto 옵션에서 만드는 매핑 표 |
| `src/swarm_gateway/converters/` | 메시지별 변환기 |
| `src/swarm_gateway/lacal.py` | 서브모듈 경로, XSD 검증, CAL Client |
| `src/swarm_gateway/runner.py` | LA-CAL 접속, STOMP 접속(DEC-110), 준비 전 외부 메시지 보관(O-13) |
| `src/swarm_gateway/envelope.py` | 외부 교환 봉투 `MA_TxDataPayloadCommand`·`MA_RxDataPayload`(DEC-111) |
| `src/swarm_gateway/query.py` | `QueryDataRequest` 응답, 최신 값 보관(DEC-112) |
| `src/swarm_gateway/stomp.py` | STOMP 1.2 클라이언트(DEC-110) |
| `config/lacal_server_raw.yaml` | 봉투 끔(`--envelope off`)용 CAL Server 설정 |
| `src/swarm_gateway/ids.py` | 문자열 ID ⇄ UUID |
| `src/swarm_gateway/retain.py` | 변화 보고 키별 마지막 값 보관(`RetainedReports`), 늦게 붙은 외부 구독에 다시 PUB(`LateJoinReplayer`, DEC-089) |
| `src/swarm_gateway/command_state.py` | 외부 명령 상태(`MA_*CommandStatus`) Command-2 및 요청 상태(`*RequestStatus`) DataRequest-2/ActionRequest-2 터미널 게이트(DEC-097, DEC-130) |
| `src/swarm_gateway/entities.py` | 알려진 기체·패키지 목록(시나리오 UAV + 이 GCS가 받은 보고 + `GroupAssignment`, D-35, DEC-128) |
| `src/swarm_gateway/codes.py`, `config/codes.example.yaml` | 운용자 MIL-STD-6016 번호표 읽기·XSD 열거 검사(`--codes`, IMP-GW-040). 예시 파일에는 실제 번호가 없다 |
| `src/swarm_gateway/converters/base.py` | `SimClock`: UCI 시각 = 기준 시각 + 모의 시각(DEC-098) |
| `src/swarm_gateway/lacal_server.py`, `config/lacal_server.yaml` | CAL Server 기동 |

`third_party/agra_lacal`은 서브모듈이고 고치지 않는다.

## 실행

| 옵션 | 뜻 |
|---|---|
| `--gcs <id>` | 필수. GCS 엔티티 ID |
| `--lacal <url>` | 기본 `ws://127.0.0.1:8765` |
| `--participant <id>` | 발행 참여자 ID. `LinkEnvelope.publisher`에 싣는다. 기본 `gateway-0`, 엔티티 ID 형식(DEC-077) |
| `--service`, `--topic-prefix`, `--inbound-topic` | LA-CAL 서비스와 토픽. MP 수신 토픽은 `<prefix>.mp`로 고정 |
| `--stats-s <s>` | 카운터 로그 주기, 기본 10 |
| `--lacal-admin <url>` | CAL Server 관리 주소, 기본 `--lacal` 호스트의 8766. 그래프 이벤트(`/graph/events`)로 새 외부 구독을 알아낸다. `none`이면 끈다 |
| `--sim-epoch <UTC>` | UCI 기준 시각 명시 재정의(ISO 8601, 시간대 필수). 시나리오 `run.epoch_utc_us`보다 앞선다 |
| `--transport lacal\|stomp` | 외부 전송 경로, 기본 `lacal`(DEC-110). `stomp`는 `--stomp`, `--system-uuid`, `--schema-version`, `--exclude`와 함께 쓴다 |
| `--codes <file>` | 운용자 MIL-STD-6016 번호표 YAML(`config/codes.example.yaml` 형식, 기본 비움, IMP-GW-040). 지정한 종류만 `StoreLoadoutConfiguration` `Hardpoint`와 `MA_Entity` `Identity.Platform`에 싣는다 |
| `--envelope on\|off`, `--envelope-dest <UUID>` | 외부 교환 봉투(기본 켬)와 송신 봉투 목적지(DEC-111) |
| `--scenario-query-attempts`, `--scenario-query-interval`, `--scenario-query-timeout` | 시작 때 `sim/ctrl/scenario` 조회 횟수(기본 5), 간격(0.5 s), 한 번 대기(1.0 s). 구독으로 먼저 받으면 멈춘다(DEC-109) |
| `--bus zenoh\|memory` | 기본 `zenoh`. Zenoh가 없으면 설치 방법을 알리고 종료 코드 1로 끝난다. `memory`는 명시했을 때만 쓰고 시뮬레이터 메시지가 오지 않는다 |
| 공통 버스 옵션 | [3.2](../03_architecture.md#32-버스-열기) |

## 구독·발행 키

| 방향 | 키 |
|---|---|
| 구독 | `swarm/<gcs>/rx/**`, `sim/ctrl/scenario`(읽기만. 알려진 기체 목록과 UCI 기준 시각, DEC-096·098) |
| 발행 | `swarm/<gcs>/tx/c2/<msg>`, `swarm/<gcs>/tx/mp/<msg>`만 |

`truth/**`, `onboard/**`, `link/**`는 쓰지 않는다.

## 시험

```bash
uv run pytest gateway/tests
```

InMemoryBus와 프로세스 안의 CAL Server로 돈다. 루트 `uv sync`와 `uv run pytest`에 포함된다([2.6](../02_build_test.md#26-gateway)).

## 계약 변경 요청 상태

| ID | 내용 | 상태 |
|---|---|---|
| CR-GW-001 | 위치의 외부 메시지 대응 | 해소(DEC-072) |
| CR-GW-002 | `ApprovalResponse`를 STD로 | 해소(DEC-075) |
| CR-GW-003 | 외부 작업의 위치 표현 | 해소(DEC-076). 임무 계획 경로로 받는다 |
| CR-GW-004 | 루트 워크스페이스에 편입 | 해소(DEC-125) |
| CR-GW-005 | 같은 GCS 키의 발행자 구분 | 해소(DEC-077) |
| CR-GW-006 | 등록부 §5 갱신 | 해소(계약 0.25.0 기준 정합) |
| CR-GW-007 | `MA_MissionPlan`의 `TaskPlanID` 내용, 경로가 아닌 위치 작업 | 해소(DEC-139, IMP-GW-047~049). `MA_Task`/`MA_TaskPlan` 캐싱 및 `MA_TaskCommand(strike)`·`TaskPlanID` 해석 |
| CR-GW-008 | 실행 중 받은 `MissionPlan`을 내장 MA가 반영 | 해소(IMP-AGT-034) |
| CR-GW-009 | 계획 대상 `PackageID`·`ALL`을 엔티티로 펴는 규칙 | 해소(DEC-128, IMP-GW-046) |

## 알려진 제약

- 외부 C2 작업 수신은 계약 0.27.0(DEC-139, IMP-GW-047~049)부터 UCI 정식 3단 흐름(`MA_Task`·`MA_TaskPlan` 캐싱 → `MA_TaskCommand` 또는 `MA_MissionPlan.TaskPlanID` 참조 해석)을 지원한다. `strike`(표적 ID·조준점·무장 종류), `move_to`, `hold`, `return_to_base`, 취소를 내부 `TaskCommand`/`MissionPlan`으로 변환하며, 기존 임시 `DescriptiveLabel` 규칙(DEC-076) 및 `MA_RoutePlan` 경로와 하위 호환한다. 지원 범위는 [gateway/README.md](../../../../gateway/README.md#임무-계획-수신-dec-076).
- 외부 명령 구독은 접속 직후 건다. 준비 전 받은 것은 최대 256건 쌓았다가 처리한다(IMP-GW-034). 잃는 것은 Gateway 프로세스가 없거나 기동·접속 중인 구간(재기동 측정 약 1.1 s)뿐이고, 이 구간은 외부 재송신 책임이다(O-13).
- 실행 중 합류한 Gateway의 시나리오 복구는 `sim/ctrl/scenario` 조회(DEC-109)로 처리한다. 합류 전 시작된 작업 상태·미결 승인 요청은 운용상 Gateway를 Core보다 먼저 띄워 회피한다(DEC-124, O-54).
- 재기동하면 보관한 마지막 값과 끝난 명령 ID 기억이 비어, 같은 끝 상태가 ID당 최대 한 번 더 나갈 수 있다(DEC-097).
- `config/lacal_server.yaml`의 선언(`declared.pub`·`sub`)은 Gateway의 실제 PUB·SUB와 같아야 한다. TC-GW-034, TC-GW-038이 묶는다(O-20, D-39 해소).
- 저장소에는 MIL-STD-6016 번호를 두지 않는다(`--codes` 기본 비움, IMP-GW-040). `StrikeActivity.time_to_impact_s`가 양수이면 `MunitionInFlight`(DEC-129, IMP-GW-045)를 싣는다.

추적: [gateway/TRACE.md](../../../../gateway/TRACE.md).

다음: [9. 기여 규칙](../09_contributing.md).

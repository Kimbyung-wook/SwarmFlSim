# 8. WP3 Agent 런타임 (`agent/`)

## 책임

한 프로세스가 여러 기체를 맡아 기체마다 MA와 FA를 돌린다. 포트 구현, 매개변수, GCS 상태 보고, lockstep FrameDone을 맡는다. 플러그인 작성은 [4장](../04_ma_plugin.md), [5장](../05_fa_plugin.md).

## 구조

| 경로 | 내용 |
|---|---|
| `src/swarm_agent/cli.py` | 진입점, 옵션 |
| `src/swarm_agent/runtime.py` | `AgentRuntime`, 프레임 처리 순서 |
| `src/swarm_agent/vehicle.py` | 기체 한 대의 상태 |
| `src/swarm_agent/ports.py` | 포트 6종 구현 |
| `src/swarm_agent/fa.py` | 기본 FA(`default`, 6-DoF 자동 위임). 레이스트랙 기하는 `swarm_api.racetrack`(DEC-104). `racetrack.py`, `geo.py`는 호환 별칭 |
| `src/swarm_agent/dof6_control.py`, `dof6_fa.py` | Aerosonde 6-DoF 이중 유도·제어법칙(`dof6_pid` Cascade PID, `dof6_3loop` Three-Loop Topology L1/PN/PNG), 방식 B 게인 스케줄링·항법 가속도(`acceleration_ned_mps2`)·anti-windup·bumpless(DEC-126·133·134, IMP-AGT-073~074) |
| `src/swarm_agent/plugins.py` | entry point 로딩 |
| `src/swarm_agent/params.py` | 기체별 매개변수 |
| `src/swarm_agent/reporting.py` | GCS 상태 보고(DEC-056, DEC-071) |
| `src/swarm_agent/harness_bridge.py` | A-GRA 시험 하네스 MA-VI·MA-MS STOMP 어댑터(시험 전용, 기본 꺼짐, DEC-113, IMP-AGT-061) |
| `src/swarm_agent/testing.py` | `Harness`, `FakeCore`, `FakeDatalink` |

프레임 처리 순서는 `runtime.py` 머리 주석과 `_step`을 본다.

## 실행 파일 `swarm-agent`

| 옵션 | 뜻 |
|---|---|
| `--scenario <file>` | 시작할 때 읽을 시나리오. 없으면 버스에서 받는다 |
| `--participant <id>` | 기본 `agent-0` |
| `--entities <ids>` | 맡을 기체, 쉼표 구분·반복 가능 |
| `--frames <n>` | n 틱 뒤 종료 |
| `--activity-max-hz <hz>` | 상태 변화 보고의 키별 최대 빈도, 기본 10 |
| `--vi-report-hz <hz>` | `NavigationReport` GCS 보고 빈도, 기본 1, 0 이하면 끔 |
| `--profile <file>` | 틱 단계별 계측 JSON 경로, 기본 꺼짐. 환경 변수 `SWARM_AGENT_PROFILE`로도 켠다([10.5](../10_qa.md#105-성능-측정)) |
| `--list-plugins` | 등록된 MA·FA 출력 |
| `--harness-stomp <HOST:PORT>` | 시험 전용(기본 꺼짐, DEC-113). A-GRA 시험 하네스 STOMP 브로커에 붙여 `--harness-vehicle` 기체의 VI·MS 포트를 `onboard` 대신 하네스로 주고받는다 |
| `--harness-vehicle <id>` | 하네스로 돌릴 기체 ID(기본: 맡은 기체 중 첫 번째) |
| `--harness-system-uuid <uuid>` | UCI `MessageHeader.SystemID`(하네스 `platform_system_id`, 기본 `c5a0850c-282d-3211-b852-b92eb618a4ad`) |
| `--harness-schema-version <ver>` | UCI `MessageHeader.SchemaVersion`(기본 `005.0a.ASK`) |
| `--harness-no-inject` | 하네스 시작 신호에 시험 작업을 넣지 않는다 |
| `-v` | 자세한 로그 |
| 공통 버스 옵션 | [3.2](../03_architecture.md#32-버스-열기) |

## 구독·발행 키

| 방향 | 키 |
|---|---|
| 구독 | `sim/clock/tick`, `sim/ctrl/cmd`, `sim/ctrl/scenario`, `onboard_batch/NavigationBatch`, `onboard/<id>/Detection`, `*Activity`, `SystemStatus`, `StoreLoadout`, `WeaponEngagementZone`, `MissionPlan`, `swarm/<id>/rx/**` |
| 발행 | `swarm/<id>/tx/**`, `onboard_batch/ControlBatch/<p>`(틱당 1건, `FrameDone` 전), `onboard/<id>/*Command`, `sim/param/<id>/fa`, `sim/param/<id>/ma`, `sim/clock/done/<p>` |

`truth/**`와 `link/**`는 구독하지 않는다. 모든 구독은 `ordered=True`로 연다(DEC-083, [3.2](../03_architecture.md#32-버스-열기)).

기체 쪽 구독은 맡은 기체마다 따로 연다. 기체 하나에 `onboard/<id>/<메시지>`(수신 탑재 메시지 8종: `Detection`, `SensorActivity`, `JammerActivity`, `StrikeActivity`, `SystemStatus`, `StoreLoadout`, `WeaponEngagementZone`, `MissionPlan`)와 `swarm/<id>/rx/**`이고, 엔티티 자리 와일드카드는 쓰지 않는다(DEC-100, 계약 0.21.0·0.25.0·0.27.0, IMP-AGT-052·076). 기체 100대를 Agent 하나가 맡으면 구독이 900개다. 전 기체를 맡을 때 `onboard/*/<메시지>`·`swarm/*/rx/**`로 묶던 방식(IMP-AGT-043)은 없앴다. 실제 기체처럼 자기 앞 수신만 받게 하기 위해서다. Zenoh는 put마다 세션의 구독 전체와 키를 맞춰 보므로 구독 수가 put 비용에 영향을 주며, Python 버스의 키별 선언 발행자 캐시(DEC-108, IMP-API-025)로 이를 줄였다. 최신 성능 판정은 QA 39차 판정 구성 6회 중앙값 10.57배(1.892 ms, 배경 부하 전 4회 10.94배, 10배까지 여유 약 5%, [10.5](../10_qa.md#105-성능-측정))다.

모기 발사 독립 FPV 예약 슬롯(`stowed=true`, DEC-138, IMP-AGT-076):

- `load()` 시 `stowed=true` 기체도 동일하게 `onboard/<id>/*`·`swarm/<id>/rx/**` 구독을 미리 열어 두되(DEC-100/044 장벽 일관성 유지), `Vehicle.dormant=True`·`ma_initialized=False`로 시작한다.
- `dormant=True` 동안 `MA.on_init()`을 지연하고, `_step()`의 `MA.on_step()`·`FA.step()`과 `_report_activity()`의 모든 GCS 보고 송신(`tx_count`/`sent_count` 0 유지)을 건너뛴다.
- Core 발사로 `v.nav_fresh`가 처음 `True`가 되는 프레임에 즉시 `v.dormant=False`로 전환하고 지연했던 `MA.on_init()`을 1회 실행하며, 같은 프레임에 Core가 발행한 `onboard/<fpv>/MissionPlan`(`ONBOARD_LAG_FRAMES["MissionPlan"]=0`)을 `ctx.ports.mp`로 전달해 정상 비행·보고를 시작한다. 미발사 상태로 종료 시 `on_shutdown()`을 호출하지 않는다.

변화 보고에 더한 것(DEC-088, DEC-089, DEC-119, DEC-122):

- `StoreLoadout`: Payload가 보낸 `onboard/<id>/StoreLoadout`을 받은 뒤로는 그 값이 `ms.loadout()`의 기준이고, 런타임이 발사로 잔량을 따로 줄이지 않는다. 적재가 있는 기체만 시작할 때와 값이 바뀔 때 `tx/ms/StoreLoadout`으로 통제 GCS에 보낸다(IMP-AGT-048).
- `WeaponEngagementZone`: Core/Payload가 발행한 `onboard/<id>/WeaponEngagementZone`을 `ms.wez()`에 저장하고 `tx/ms/WeaponEngagementZone`으로 통제 GCS에 전달한다(DEC-119, 계약 0.25.0).
- `SystemNotification`: `SystemStatus`에 고장·상태 저하(`DEGRADED`/`FAILED`)가 감지되면 `tx/c2/SystemNotification`(FAULT)을 자동 발행한다(DEC-122, 계약 0.25.0).
- 링크 복구 재보고: `GcsHeartbeat`가 MA 변수 `lost_link_timeout_s`(기본 5 s)보다 오래 끊겼다 다시 오면 다음 GCS 보고 때 그 기체의 변화 보고 키 전체와 `FlightCapability`를 한 번 다시 보낸다. 종료 상태로 지운 키는 대상이 아니다(IMP-AGT-049). 여기에 더해 기체의 마지막 `FlightCommandStatus`(이미 보내 지운 종료 상태여도)와, MA가 C2 포트로 보낸 진행 중 작업의 마지막 `TaskStatus`를 task_id 순으로 한 번 다시 보낸다(DEC-101(1), IMP-AGT-054). 종료 상태를 보낸 작업은 목록에서 지운다.

## 시험

```bash
uv run pytest agent/tests
```

성능 측정 도구는 `agent/bench/`에 있다.

## 알려진 제약

- `md.record`는 런타임 메모리에만 남는다. 버스나 MCAP으로 나가지 않는다.
- 고도 필드는 "미지정"을 표현할 수 없어 `alt_m <= 0`을 현재 고도 유지로 해석한다.
- 링크 상실 행동은 MA 공용 부품(`algorithms`)에 있고 런타임에는 없다. 사용자 MA가 그 부품을 쓰지 않으면 상실 행동도 없다([4장](../04_ma_plugin.md#48-기본-ma)).
- MP 포트는 최신 계획만 들고 있다. 한 틱에 `MissionPlan` 두 개가 닿으면 마지막 것만 실행된다.
- 기체 수가 많으면 Agent를 나눈다. 시나리오의 `participants`에 모두 적는다.
- lockstep의 onboard 입력 처리 틱은 [3.6](../03_architecture.md#36-lockstep-한-프레임)을 따른다. `late_onboard` 값은 외부로 나오지 않고 첫 건의 경고만 로그에 남는다.

추적: [agent/TRACE.md](../../../../agent/TRACE.md).

다음: [9. 기여 규칙](../09_contributing.md).

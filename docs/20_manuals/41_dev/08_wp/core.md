# 8. WP1 Sim Core (`core/`)

## 책임

프레임 스케줄러(realtime, lockstep, freerun), 엔티티 상태, 동역학 적분, 고장 상태, 시나리오 적재와 배포를 맡는다. 실제 상태(truth)는 Core만 만들고, lockstep 장벽도 Core가 관리한다. 임무장비 판정은 `payload/` 라이브러리를 호출한다.

## 구조

| 경로 | 내용 |
|---|---|
| `src/main.cpp` | 진입점, 옵션 해석 |
| `src/sim_core.cpp`, `include/swarm/core/sim_core.hpp` | 스케줄러, 상태 머신, 명령 처리 |
| `src/entity_store.cpp` | 엔티티 저장소(SoA) |
| `src/wp2_dynamics.cpp` | `dynamics/` 연결, airframe 표 `kAirframes` |
| `src/scripted.cpp` | 스크립트 경로 이동(`DYNAMICS_KIND_SCRIPTED`) |
| `src/scenario.cpp` | 시나리오 읽기 |
| `src/mock_dynamics.cpp` | 시험용 대체 동역학 |

처음 읽을 곳은 `sim_core.hpp`의 공개 함수와 `sim_core.cpp`의 프레임 처리다.

## 실행 파일 `swarm_core`

| 옵션 | 뜻 |
|---|---|
| `--scenario <file>` | `.pb` 또는 proto JSON. 없으면 내장 시나리오 |
| `--uavs <n>` | 내장 시나리오 기체 수 |
| `--autostart` | 적재 뒤 바로 시작 |
| `--mode`, `--rate`, `--hz`, `--seed` | 실행 재정의. `--rate 0`은 최대 속도 |
| `--participant <id>` | lockstep 참여자(반복) |
| `--frames <n>` | n 프레임 뒤 종료 |
| `--integrator rk4\|rk45` | 기본 rk45 |
| `--terrain-flat <m>`, `--terrain-dem <json>` | 지형 |
| 공통 버스 옵션 | [3.2](../03_architecture.md#32-버스-열기) |

## 구독·발행 키

| 방향 | 키 |
|---|---|
| 구독 | `sim/ctrl/cmd`, `sim/clock/done/<p>`, `onboard_batch/ControlBatch/*`, `onboard/<id>/*Command` |
| 조회 응답 | `sim/ctrl/scenario`(시나리오를 적재한 동안 지금 시나리오 한 건, 적재 전이면 답하지 않음. DEC-109) |
| 발행 | `sim/clock/tick`, `sim/ctrl/status`, `sim/ctrl/scenario`, `sim/param/<id>/dynamics`, `truth/state`, `truth/event/<kind>`, `onboard_batch/NavigationBatch`(프레임당 1건, 기체 ID 순, `acceleration_ned_mps2` 포함 DEC-134), `onboard/<id>/SystemStatus`(1 Hz 50프레임 분산 DEC-136), `Detection`, `*Activity`, `WeaponEngagementZone`, `StoreLoadout`, `MissionPlan`(모기 발사 FPV 초기 임무 DEC-138) |

## 시험

```bash
ctest --preset msvc-debug -R "^core\.|swarm_core"
```

`swarm_core_tests`가 스케줄러·명령·재현성·임무장비 연동을, `swarm_core_zenoh_tests`가 실제 Zenoh 왕복을, `core.TC-CORE-040/042`가 DEM 옵션을 본다.

## 알려진 제약

- DEM 격자 밖(위도 33–43°N, 경도 124–131°E 밖)은 0 m다.
- `dof5`는 적재에서 거부된다(DEC-137). `dof6`(Aerosonde 6-DoF, DEC-126)은 지원된다.
- `stowed=true` 예약 슬롯(DEC-138, IMP-CORE-036)은 적재 시 `alive=false`·비활성으로 대기해 `TruthFrame`·`NavigationBatch`·`SystemStatus`에서 제외된다. 모기 발사 시 Payload의 `DeployedEntity` 결과에 따라 모기 위치·속도·자세를 상속해 활성화(`LaunchEvent`·`SpawnEvent`)하고, 초기 표적/조준점이 있으면 `onboard/<fpv>/MissionPlan`을 발행한다.
- 1 Hz `SystemStatus` 주기 발행은 프레임 위상(`50프레임 분산`, DEC-136, IMP-CORE-035)으로 분산해 100대 규모 1 Hz 프레임 스파이크를 해소한다.
- 스크립트 이동은 대지 기준이고 바람을 더하지 않는다.
- lockstep 참여자는 시나리오와 `--participant`로 정적으로 정한다. 시작 뒤 새 참여자는 받지 않는다(DEC-037).
- `SetParams`의 적용 시각은 Core가 명령을 받은 프레임 경계다. 재현이 필요한 시험은 시나리오에 값을 넣는다.
- 기준 시각 `run.epoch_utc_us`가 비면 적재와 Reset 때 그 시점 벽시계 UTC로 채워 `sim/ctrl/scenario`의 `Scenario.run`에 싣는다. 실행 중에는 바뀌지 않고, 로그에 `epoch_utc_us=<값> (scenario|wall clock)`을 남긴다. 시뮬레이션 출력에는 쓰지 않는다(IMP-CORE-031, DEC-098).

추적: [core/TRACE.md](../../../../core/TRACE.md).

다음: [9. 기여 규칙](../09_contributing.md).

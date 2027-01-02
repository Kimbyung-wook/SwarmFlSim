# 8. WP8 임무장비 (`payload/`)

## 책임

센서 탐지, 재머 구역, 유도 객체의 비행과 시뮬레이션 이벤트 판정을 계산하는 라이브러리다(DEC-046). 입력과 출력만 있는 순수 계산기이고 버스를 쓰지 않는다. Core가 프레임마다 호출한다.

## 구조

| 경로 | 내용 |
|---|---|
| `include/swarm/payload/payload.hpp`, `src/payload_system.cpp` | `PayloadSystem::step(FrameInput)` → `FrameOutput` |
| `include/swarm/payload/geometry.hpp`, `src/geometry.cpp` | FOV·거리·가시선 기하 |
| `include/swarm/payload/weapon.hpp`, `src/weapon.cpp` | 유도 객체 비행(ISA 대기 밀도비 항력, DEC-133) 및 `time_to_impact_s` 산출(DEC-129) |
| `include/swarm/payload/wez.hpp`, `src/wez.cpp` | 동적 교전영역 `compute_wez` (6방위/5고도 프로파일, `range_max_guidance <= min(max_range_m, lock_range_m)` 락온 상한 정합, `WeaponEngagementZone` 1 Hz 발행, DEC-119·IMP-PAY-012) |
| `include/swarm/payload/profiles.hpp`, `src/profiles.cpp` | 프로파일 읽기와 재정의 |
| [`profiles/`](../../../../payload/profiles/) | 장비 프로파일 JSON |

수치는 프로파일 파일에 있다. 시나리오에서 프로파일 이름과 `overrides`로 재정의하는 방법은 사용자 매뉴얼 [3.8](../../42_user/03_scenario.md#38-탑재-장비-payloads).

## 실행 파일

없다. 라이브러리 `swarm_payload`로 Core에 링크된다.

## 구독·발행 키

없다. `FrameInput`, `FrameOutput`을 Core가 버스로 옮긴다.

## 시험

```bash
ctest --preset msvc-debug -R "^pay\."
```

## 알려진 제약

- `StrikeActivity`의 IMPACT는 유도 객체의 도달만 뜻한다. 효과는 `truth/event/kill`로 판단한다(DEC-067).
- 엔티티당 재머 하나만 받으며(DEC-049), 원형 영역만 생성한다(주파수대 미지원).
- 비행 중 DEM 가시선을 잃으면 마지막 위치로 좌표 유도하며 조건 충족 시 재획득한다(DEC-064). 반면 탐색기 FOV를 벗어나면 유도를 멈추고 다시 획득하지 않는다.
- 기본 MA 중 `waypoint`, `bt_mission`, `formation` 리더는 `PayloadTasker`(DEC-106)로 장비 명령(`SensorCommand`·`JammerCommand`·`StrikeCommand`)을 낸다. `flocking`·`hold`는 장비 명령을 내지 않는다.
- 모기 발사 독립 FPV 예약 슬롯(`stowed=true`, DEC-138, IMP-PAY-013): `deployed_autonomy`가 설정된 `fpv` 발사 시 내부 유도 객체를 생성하는 대신 예약 슬롯을 `DeployedEntity`로 활성화(`owns=false`)하고, `step_external_warheads`로 근접신관(`arm_time_s` 이후)·지면충돌·비행시간 만료·1 Hz `time_to_impact_s`만 판정한다. `deployed_autonomy`가 비어 있으면 기존 fire-and-forget 유도 객체로 동작한다.

추적: [payload/TRACE.md](../../../../payload/TRACE.md).

다음: [9. 기여 규칙](../09_contributing.md).

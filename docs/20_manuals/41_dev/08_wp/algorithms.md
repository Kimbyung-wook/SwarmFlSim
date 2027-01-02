# 8. WP3 기본 알고리즘 (`algorithms/`)

## 책임

기본 MA 플러그인과 공용 부품을 둔다. 런타임은 [agent](agent.md)가 맡는다. 플러그인 해설은 [4.8](../04_ma_plugin.md#48-기본-ma).

## 구조

| 경로 | 내용 |
|---|---|
| `src/swarm_algorithms/common.py` | `TaskTracker`, `TaskPilot`, `PlanWatcher`, `PayloadTasker`, `LinkMonitor`, `LostLinkGuard`, `lawnmower_waypoints`, `CopFusion`, `in_wez`, `apply_group_assignment`, `send_notification`, `peer_status`, `every` |
| `src/swarm_algorithms/bt.py`, `planner.py` | 경량 행동 트리(`Selector`, `Sequence`, `Condition`, `Action`, `Blackboard`)와 계층형 계획기(`HierarchicalPlanner`, DEC-120) |
| `src/swarm_algorithms/bt_mission.py` | `bt_mission`(BT·계층형 계획기 기반 기본 임무 MA, DEC-120) |
| `src/swarm_algorithms/hold.py` | `hold` |
| `src/swarm_algorithms/waypoint.py` | `waypoint` |
| `src/swarm_algorithms/formation.py` | `formation`(경량 Raft 자동 리더 재선출 DEC-115, `GroupAssignment` DEC-118) |
| `src/swarm_algorithms/flocking.py` | `flocking`, `flocking_basic`(NumPy 벡터화·`peer_broadcast_hz` DEC-121, `GroupAssignment` DEC-118) |
| `src/swarm_algorithms/fpv_terminal.py` | `fpv_terminal`(모기 발사 독립 FPV 종말 돌입 MA: L1 포트 전용, 자체 탐지→`TrackShare`→`aim_point` 표적 우선순위, 3D `HSA` 돌입·배회, `LinkMonitor` 기본 `continue`로 재밍 중 자율 돌입·C2 재지정/취소, DEC-138, IMP-AGT-077) |
| `src/swarm_algorithms/approval_demo.py` | `approval_demo`(승인 흐름 시험·데모 전용, 기본 MA 아님, DEC-103) |

코드를 읽을 때는 작업 처리를 맡는 `common.py`의 `TaskPilot`부터 본다.

## 실행 파일

없다. `swarm-agent`가 entry point `swarm.ma`로 불러온다.

## 구독·발행 키

없다. 플러그인은 포트로만 통신한다(DEC-013).

## 시험

```bash
uv run pytest algorithms/tests
```

## 알려진 제약

- `flocking`은 Route를 거부한다.
- 실행 중 받은 `MissionPlan`과 `RoutePlan`의 규칙은 [4.7](../04_ma_plugin.md#47-재사용-부품)에 있다. `RoutePlan`대로 비행하는 내장 MA는 `waypoint`뿐이다.
- `track`, `jam`, `strike`는 `waypoint`, `bt_mission`, `formation` 리더가 수행한다(DEC-106, DEC-120). `flocking`, `hold`는 `REJECTED`다. 동적 교전영역(`WeaponEngagementZone` / `MA_WEZ`)은 `in_wez`의 3D 경사거리·`range_max_guidance`·탐색기 3D FOV 판정에 반영되며, 일시 거부(`lock_failed`/`out_of_range`/`out_of_fov`) 시 재접근 재발사, `AIR_TARGET` 고도 매칭, `weapon_type=""` 표적별 자동 무장 선택을 지원한다(DEC-119, IMP-AGT-075). `fpv_terminal`은 `strike`·`move_to`·`hold`·`cancel`을 수행한다(DEC-138).
- 다른 기체 정보는 데이터링크로 받은 `PeerStatus`만 쓴다. 링크가 나쁘면 편대 품질이 함께 나빠지는 것은 의도한 동작이다.

추적: [algorithms/TRACE.md](../../../../algorithms/TRACE.md).

다음: [9. 기여 규칙](../09_contributing.md).

# 8. WP2 동역학 (`dynamics/`)

## 책임

`DynamicsModel`과 `Integrator`의 구현, 지형 조회와 DEM 적재를 맡는다. 실행 파일 없이 라이브러리 `swarm_dynamics`로 Core에 링크된다. 모델 추가 절차는 [6장](../06_dynamics.md).

## 구조

| 경로 | 내용 |
|---|---|
| `include/swarm/dyn/models.hpp`, `src/models.cpp` | `Dof2Model`, `Dof3Model`, `Dof6Model`(Aerosonde 6-DoF 강체·ISA 표준 대기·`acc_ned_mps2`, DEC-126·133·134) |
| `include/swarm/dyn/integrators.hpp`, `src/integrators.cpp` | `Rk4Integrator`, `Rk45Integrator` |
| `include/swarm/dyn/factory.hpp`, `src/factory.cpp` | 이름으로 모델·적분기 생성 |
| `include/swarm/dyn/terrain.hpp`, `src/terrain.cpp` | `FlatTerrain`, `GridTerrain`, `RawDemLoader` |
| `include/swarm/dyn/geo.hpp` | 측지 변환 |
| `tests/data/` | 합성 능선 DEM과 생성 스크립트 |

## 구독·발행 키

없다. 버스는 Core가 맡는다.

## 시험

```bash
ctest --preset msvc-debug -R "^dyn\."
```

TC-DYN-001~021은 해석해 비교, 적분 차수, 이벤트 시점, 지면 교차, 팩토리, 바람, 매개변수, DEM 적재, 6-DoF Aerosonde 강체·ISA 밀도·관성 가속도를 본다.

## 알려진 제약

- `dof2`, `dof3`, `dof6`(Aerosonde 강체, DEC-126)을 구현했다. `dof5`는 보류/제외(DEC-137)되어 미구현이다.
- 적분기 인스턴스는 작업 버퍼를 가진다. 스레드마다 따로 쓴다.
- `dof2`·`dof3`는 `ControlOutput.kinematic`을, `dof6`는 `ControlOutput.actuator`를 받는다. `KinematicSample::acc_ned_mps2`는 계약 0.26.0(DEC-134)부터 채워진다.

추적: [dynamics/TRACE.md](../../../../dynamics/TRACE.md).

다음: [9. 기여 규칙](../09_contributing.md).

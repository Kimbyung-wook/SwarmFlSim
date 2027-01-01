# WP2 동역학 추적표 (DYN)

- 범위: `dynamics/`. `api/cpp/include/swarm/api/dynamics.hpp`(IMP-API-006) 구현.
- 라이브러리 타깃 `swarm_dynamics`, 시험 실행 파일 `swarm_dynamics_tests`(CTest 이름 `dyn.TC-DYN-NNN`).

## 구조

```mermaid
flowchart LR
    F["factory<br/>make_model / make_integrator"] --> M2["Dof2Model"]
    F --> M3["Dof3Model"]
    F --> M6["Dof6Model (Aerosonde)"]
    F --> I4["Rk4Integrator"]
    F --> I45["Rk45Integrator"]
    M2 & M3 & M6 -. "ErrorScaleProvider" .-> I45
    T["FlatTerrain / GridTerrain<br/>DemLoader(인터페이스)"] --> E["make_ground_event → EventFn"]
    E --> I4 & I45
```

## 구현 항목 (IMP)

| ID | 내용 | 위치 | 근거 |
|---|---|---|---|
| IMP-DYN-001 | 2-DoF 유니사이클. 상태 [lat, lon, alt, V, ψ, ψ̇, ḣ], 입력 KinematicCmd(speed, heading_rate, climb_rate), 1차 지연 추종. 자세는 ψ, 비행경로각, 협조선회 뱅크 atan(V·ψ̇/g) | `include/swarm/dyn/models.hpp`, `src/models.cpp` | REQ-DYN-001, REQ-DYN-002, PRP-DYN-001 |
| IMP-DYN-002 | 3-DoF 질점 협조선회. 상태 [lat, lon, alt, V, ψ, γ, φ], 입력 KinematicCmd(speed, bank, climb_rate), ψ̇ = g·tanφ/(V·cosγ). 자세는 (ψ, γ, φ) | `include/swarm/dyn/models.hpp`, `src/models.cpp` | REQ-DYN-001, REQ-DYN-002, PRP-DYN-001 |
| IMP-DYN-003 | RK4 고정 스텝(프레임당 스텝 수는 `max_step_s`로 설정) | `include/swarm/dyn/integrators.hpp`, `src/integrators.cpp` | REQ-DYN-004, DEC-005 |
| IMP-DYN-004 | RK45 Dormand-Prince 5(4) 프레임 안 가변 스텝(rtol/atol, 성분별 허용치 가중 `ErrorScaleProvider`). 두 적분기 공통으로 EventFn 영점 교차를 이분법으로 찾아 교차 직후 시점에서 멈춤 | `include/swarm/dyn/integrators.hpp`, `src/integrators.cpp` | REQ-DYN-003, REQ-DYN-004, DEC-005, PRP-DYN-002 |
| IMP-DYN-005 | 평지, 위경도 격자 DEM 쌍선형 보간, 한반도 DEM 로더 인터페이스(`DemLoader`, 구현 없음), 지면 교차 이벤트 `make_ground_event` | `include/swarm/dyn/terrain.hpp`, `src/terrain.cpp` | REQ-SIM-003, DEC-004, DEC-005, DEC-016 |
| IMP-DYN-006 | 모델·적분기 팩토리(이름·DynamicsKind → 인스턴스, 파라미터 재정의). dof5/dof6은 자리만(nullptr) | `include/swarm/dyn/factory.hpp`, `src/factory.cpp` | REQ-DYN-001, REQ-DYN-004 |
| IMP-DYN-007 | 바람 반영: 위치 변화와 `to_kinematic` 속도 = 대기 속도 + `env.wind_ned_mps`, 2-DoF 뱅크·3-DoF 선회율에 `env.gravity_mps2` | `src/models.cpp` | DEC-023 |
| IMP-DYN-008 | 2/3-DoF 매개변수 노출: `param_descs`·`get_param`·`set_param`. 시정수는 제어(CONTROL), 속도·선회·상승 한계는 기체(AIRFRAME). 범위 밖·모르는 이름은 false이고 값을 바꾸지 않는다. 질량·관성 같은 실행 중 변경 불가 항목은 질점 모델에 없어 모두 `runtime`=true. dof5/6은 자리만 | `include/swarm/dyn/models.hpp`, `src/models.cpp` | DEC-035, REQ-CFG-003, IMP-API-012 | TC-DYN-014 |
| IMP-DYN-009 | DEM 적재: `RawDemLoader`(int16 리틀엔디언 원시 격자 + JSON 머리글 `swarm-dem-grid` v1, 남→북 행, nodata 채움, 형식 오류 `invalid_argument`·파일 오류 `runtime_error`), `GridTerrain` int16 격자(`kInt16Heights` 생성자, float 격자의 절반 메모리). 자료는 `scripts/fetch_dem.py`가 Copernicus GLO-90에서 만든다 | `include/swarm/dyn/terrain.hpp`, `src/terrain.cpp`, `../scripts/fetch_dem.py`, `tests/data/` | DEC-053, DEC-004, REQ-SIM-003, QA-022 | TC-DYN-015 |
| IMP-DYN-010 | GCC 이식성: `Rk4Integrator`·`Rk45Integrator`·`Dof2Model`·`Dof3Model`의 `explicit X(Config cfg = {})`를 기본 생성자 `X() : X(Config{})`와 `explicit X(Config)`로 나눔. GCC 13은 바깥 클래스 완성 전 중첩 구조체의 기본 멤버 초기화를 기본 인자에서 쓰지 못한다(linux·mingw 프리셋 컴파일 오류) | `include/swarm/dyn/integrators.hpp`, `include/swarm/dyn/models.hpp` | DEC-022 | TC-DYN-016 |
| IMP-DYN-011 | Aerosonde 6-DoF 강체 동역학(`Dof6Model`, `dof6`): Beard & McLain Table E.2 공력(실속 블렌딩 포함)·프로펠러/모터 추진·강체 13상태 + 1차 조종면 구동기(`act_bw_rps=25 rad/s`)·엔진 지연(`engine_tau_s=0.3 s`) 4상태(총 17상태), Baumgarte 쿼터니언 노름 안정화, 정상풍 대지속도(DEC-023), `ActuatorCmd` 입력 매핑, Levenberg-Marquardt 7×7 트림 솔버(`compute_trim`/`make_trim_state`), 매개변수 노출(질량·관성·기하 `runtime=false`, 구동기·비행영역 `runtime=true`), 팩토리·Core `wp2_provider` 연결(`init_input` 트림, `ENGINE` 고장 스로틀 0 차단) | `include/swarm/dyn/models.hpp`, `src/dof6.cpp`, `src/factory.cpp`, `../core/src/wp2_dynamics.cpp` | REQ-DYN-001, REQ-DYN-002, DEC-005, DEC-007, DEC-023, DEC-035, DEC-126 | TC-DYN-018~020, TC-CORE-050 |
| IMP-DYN-012 | Aerosonde 6-DoF ISA 대기밀도 $\rho(h)$ 정합(DEC-133): `Dof6Model::isa_density_ratio(h)` 및 `air_density(env, h)`로 대류권 표준 대기밀도비 $\sigma(h)=(1-2.25577\times 10^{-5}h)^{4.25588}$($h\in[0,11000]\text{ m}$ 클램프)를 공력·추진·고도별 트림(`compute_trim(..., alt_m)`) 계산에 적용해 Python 제어기(WP3)와 물리 정합 | `include/swarm/dyn/models.hpp`, `src/dof6.cpp` | REQ-DYN-002, DEC-126, DEC-133 | TC-DYN-021 |
| IMP-DYN-013 | 계약 0.26.0 관성 가속도 NED(`KinematicSample::acc_ned_mps2`) 산출(DEC-134): `Dof6Model::to_kinematic`·`compute_acc_ned`($\mathbf{a}_n=\mathbf{R}_{n/b}(\mathbf{f}_b/m)$) 및 `Dof2Model`·`Dof3Model::to_kinematic`·`compute_acc_ned` 구현 | `include/swarm/dyn/models.hpp`, `src/dof6.cpp`, `src/models.cpp` | REQ-DYN-002, REQ-GNC-001, DEC-134 | TC-DYN-021, TC-CORE-051 |
| IMP-DYN-014 | 장세아(2012) 12상태 Wind-Quaternion 5-DoF F-16 동역학(`Dof5F16Model`, `dof5`, `f16`): $m=8{,}272.6\ \mathrm{kg}, S=27.87\ \mathrm{m}^2$, 2차 받음각($\omega_{n_\alpha}=4.0, \zeta_\alpha=1.0$), $\tau_\phi=0.1\ \mathrm{s}, \tau_{th}=0.2\ \mathrm{s}, \delta_{th}\in[0,1.5]$, $9g$/AOA 리미터, 대류권+성층권 ISA, `AttitudeCmd`(`pitch_rad`→$\alpha_{\text{cmd}}$, `roll_rad`→$\mu_{\text{cmd}}$, `throttle`→$\delta_{th}$, `OPN-098` A안), 해석적 관성 가속도 `acc_ned_mps2`(DEC-134), 팩토리·Core `wp2_provider` 연결 | `include/swarm/dyn/dof5_f16.hpp`, `src/dof5_f16.cpp`, `src/factory.cpp`, `../core/src/wp2_dynamics.cpp` | REQ-DYN-001, REQ-DYN-002, OPN-098, DEC-134 | TC-DYN-022 |
| IMP-DYN-015 | 다기종 5-DoF 공개 제원 프리셋(`Dof5F16Params::jang_2012`/`fa18_radius`/`f15_energy`/`red_degraded`, `from_airframe`, `make_dof5_model`): `f16`(Rate, 9g/20°/200°/s), `fa18`(Radius/High-AOA, NASA TM-110216 기반, 7.5g/35°/$C_{L,\max}=2.15$/180°/s), `f15`(Energy/Vertical, 9g/22°/쌍발 고추력/190°/s), `red_degraded`(6g/50°/s) 및 Core `wp2_provider` 다기종 연결 | `include/swarm/dyn/dof5_f16.hpp`, `src/dof5_f16.cpp`, `include/swarm/dyn/factory.hpp`, `src/factory.cpp`, `../core/src/wp2_dynamics.cpp` | REQ-DYN-001, REQ-DYN-002, DEC-144 | TC-DYN-023 |
| IMP-DYN-016 | 17상태 쿼터니언 6-DoF 전투기 동역학(`Dof6FighterModel`, `DYNAMICS_KIND_DOF6_FIGHTER`, `f16` NASA TP-1538 / `fa18` NASA TM-110216 / `f15` JSBSim): $I_{xz}$ 비대칭 관성 커플링, 엔진 자이로 $H_{\text{eng}}$, 포스트스톨 비선형 공력·천음속 파동항력, 조종면 1차 지연·포화·속도제한, Baumgarte 쿼터니언 안정화 및 팩토리·Core `wp2_provider` 연결 | `include/swarm/dyn/dof6_fighter.hpp`, `src/dof6_fighter.cpp`, `include/swarm/dyn/factory.hpp`, `src/factory.cpp`, `../core/src/wp2_dynamics.cpp` | REQ-DYN-001, REQ-DYN-002, DEC-146 | TC-DYN-024, TC-DYN-026 |
| IMP-DYN-017 | 6-DoF 전투기 내루프 FLCS/CAS(종축 $\alpha/N_z$ CAS·피치댐퍼·AOA 리미터 `f16` 25°/`fa18` 40°/`f15` 28°로 F-16 RSS 완전 안정화, 횡·방향 롤레이트 CAS·ARI·요댐퍼·$\beta\to 0$ 턴 코디네이션) 및 외루프 GNC(`gnc_hsa`, `gnc_kinematic`, `AttitudeCmd`/`KinematicCmd`/`ActuatorCmd` 3모드 매핑) | `include/swarm/dyn/dof6_fighter.hpp`, `src/dof6_fighter.cpp` | REQ-DYN-002, DEC-146 | TC-DYN-025, TC-DYN-026 |

## 시험 (TC)

| ID | 내용 | 위치 | 근거 | 결과 |
|---|---|---|---|---|
| TC-DYN-001 | 2-DoF 등속·일정 상승의 해석해 비교(적도 동진, 경도 = (V/c)·ln((a+h₀+cT)/(a+h₀))), RK4·RK45 | `tests/test_dynamics.cpp` | IMP-DYN-001, IMP-DYN-003, IMP-DYN-004 | 통과 (msvc-debug, 2026-11-01) |
| TC-DYN-002 | 2-DoF 정상 선회 반경 V/ψ̇, 한 바퀴 폐합 | `tests/test_dynamics.cpp` | IMP-DYN-001 | 통과 (msvc-debug, 2026-11-01) |
| TC-DYN-003 | 3-DoF 정상 협조선회 반경 v²/(g·tanφ), 폐합, 선회율 | `tests/test_dynamics.cpp` | IMP-DYN-002 | 통과 (msvc-debug, 2026-11-01) |
| TC-DYN-004 | RK4 전역 오차 차수 ≈ 4 (조화 진동자, 측정 4.000) | `tests/test_dynamics.cpp` | IMP-DYN-003 | 통과 (msvc-debug, 2026-11-01) |
| TC-DYN-005 | RK45(Dormand-Prince) 고정 스텝 전역 오차 차수 ≈ 5 (측정 5.015) | `tests/test_dynamics.cpp` | IMP-DYN-004 | 통과 (msvc-debug, 2026-11-01) |
| TC-DYN-006 | RK45 가변 스텝: 허용치 강화 시 오차 감소, 프레임 안 세분, 추정 오차 ≤ 1 | `tests/test_dynamics.cpp` | IMP-DYN-004 | 통과 (msvc-debug, 2026-11-01) |
| TC-DYN-007 | 이벤트 시점 정확도(cos t = 0 → π/2, 오차 < 1e-8 s), 표면에서 시작 시 미발생 | `tests/test_dynamics.cpp` | IMP-DYN-003, IMP-DYN-004 | 통과 (msvc-debug, 2026-11-01) |
| TC-DYN-008 | 지면 교차: 평지 하강(t = 5 s), 경사 격자 지형 수평 비행 충돌 시각 | `tests/test_dynamics.cpp` | IMP-DYN-004, IMP-DYN-005 | 통과 (msvc-debug, 2026-11-01) |
| TC-DYN-009 | map_control: Kinematic 외 형식·빈 명령이면 false, 2-DoF는 heading_rate, 3-DoF는 bank 사용 | `tests/test_dynamics.cpp` | IMP-DYN-001, IMP-DYN-002 | 통과 (msvc-debug, 2026-11-01) |
| TC-DYN-010 | 격자 쌍선형 보간(평면 재현, 안장), 격자 밖 값, 크기 불일치 예외, 평지 | `tests/test_dynamics.cpp` | IMP-DYN-005 | 통과 (msvc-debug, 2026-11-01) |
| TC-DYN-011 | to_kinematic/from_kinematic 왕복, NED 속도, 쿼터니언(방위·비행경로각·뱅크) | `tests/test_dynamics.cpp` | IMP-DYN-001, IMP-DYN-002 | 통과 (msvc-debug, 2026-11-01) |
| TC-DYN-012 | 팩토리: 이름·DynamicsKind 생성, 예약 모델 nullptr, 파라미터 재정의, 모르는 파라미터 예외 | `tests/test_dynamics.cpp` | IMP-DYN-006 | 통과 (msvc-debug, 2026-11-01) |
| TC-DYN-013 | 바람: 북향 50 m/s, 동풍 10 m/s 60 s 비행의 북·동 이동 거리, 대지 속도 출력, 3-DoF 선회율의 중력값 | `tests/test_dynamics.cpp` | IMP-DYN-007 | 통과 (msvc-debug, 2026-11-01) |
| TC-DYN-014 | 매개변수 노출: 선언 기본값 = 모델 기본값, 두 계층 존재, set/get, 하한·상한·NaN·모르는 이름 거부(값 불변), 선언 이름 = 팩토리 파라미터 이름, 변경한 한계가 `derivatives`에 반영 | `tests/test_dynamics.cpp` | IMP-DYN-008 | 통과 (msvc-debug, 2026-11-02) |
| TC-DYN-015 | 합성 능선 DEM(101×101, `tests/data/ridge.{bin,json}`, `gen_test_dem.py`) 적재: 능선·사면 고도, nodata 채움, 격자 밖 값, `contains` 경계, 머리글 오류 14종 거부, 자료·머리글 파일 없음, int16 크기 불일치·쌍선형 | `tests/test_dynamics.cpp` | IMP-DYN-009 | 통과 (msvc-debug, 2026-11-06) |
| TC-DYN-016 | 기본 생성자: 네 클래스 기본 생성 가능, `Config`/`Params`에서 암시 변환 불가(explicit 유지), 기본 생성 값 = `Config{}`/`Params{}` 값, 설정 생성자 값 전달 | `tests/test_dynamics.cpp` | IMP-DYN-010 | 통과 (msvc-debug, 2026-12-04) |
| TC-DYN-017 | 속도 상·하한 교차 설정 거부 (`min_speed_mps <= max_speed_mps` 유지) | `tests/test_dynamics.cpp` | IMP-DYN-008 | 통과 (msvc-debug, 2026-12-04) |
| TC-DYN-018 | Aerosonde 6-DoF: 비행영역(18/25/32 m/s) 트림 수렴(`res < 1e-9`) 및 10 s 평형 유지(고도·속도 오차 < 0.05, 쿼터니언 단위 노름), `to/from_kinematic` 왕복, 조종면·추력 응답 부호(`+δe` 기수 내림, `+δa` 우측 롤, `+δr` 좌측 요, `+δt` 가속), `map_control`(`ActuatorCmd`만 수락), 매개변수 노출(`runtime=false/true` 구분) | `tests/test_dynamics.cpp` | IMP-DYN-011, DEC-126 | 통과 (msvc-debug, 2026-12-04) |
| TC-DYN-019 | Aerosonde 6-DoF 바람 표류(동풍 10 m/s 10 s → 북 250 m·동 100 m 표류, 대지속도 출력) 및 하강 트림(`γ=-10°`) 지면 충돌 이벤트(RK4·RK45) | `tests/test_dynamics.cpp` | IMP-DYN-011, DEC-023, DEC-126 | 통과 (msvc-debug, 2026-12-04) |
| TC-DYN-020 | Aerosonde 6-DoF RK45 대 RK4 적분 오차 비교(에일러론 +4°·엘리베이터 −2° 4 s 복합 기동, 기준 RK45 `1e-11`): RK45(`1e-6`, 207 substeps) 위치 오차 `2.13e-8 m`·각속도 `2.52e-10 rad/s`, RK4(20 ms, 200 substeps) `5.69e-7 m`·`2.87e-8 rad/s`, RK4(5 ms) `1.14e-8 m`·`1.01e-10 rad/s` (4차 수렴 확인) | `tests/test_dynamics.cpp` | IMP-DYN-011, DEC-005, DEC-126 | 통과 (msvc-debug, 2026-12-04) |
| TC-DYN-021 | ISA 대기밀도 $\rho(h)$ 정합(`h=0, 3000 m`, `h<0`·`h>11000 m` 클램프), 해면 대 3000 m 트림 수렴·고받음각/음엘리베이터/고스로틀·10 s 안정성 및 6-DoF·2-DoF·3-DoF 관성 가속도 `acc_ned_mps2` 검증 | `tests/test_dynamics.cpp` | IMP-DYN-012, IMP-DYN-013, DEC-133, DEC-134 | 통과 (msvc-debug/release, 2026-12-06) |
| TC-DYN-022 | 5-DoF F-16(`Dof5F16Model`, 장세아 2012): 직선 수평 트림 수렴(`res < 1e-3`) 및 5 s 평형 유지, 2차 받음각 임계감쇠($\omega_n=4, \zeta=1$) 무오버슈트 스텝 응답, $9g$/AOA(`[-10°, +20°]`) 리미터, 대류권+성층권 ISA, `AttitudeCmd` 매핑(`OPN-098` A안), RK45 대 RK4 정합, 선회·풀업 시 `acc_ned_mps2` 비영 및 유한차분 일치, 수직 상승 실속 기수 하강 및 수직 360° 루프(NaN=0, $\|\mathbf{q}\|=1$) | `tests/test_dynamics.cpp` | IMP-DYN-014, OPN-098, DEC-134 | 통과 (msvc-release, 2026-12-29) |
| TC-DYN-023 | 다기종 5-DoF 프리셋(`f16`, `fa18`, `f15`, `red_degraded`): 4종 트림 수렴·3 s 평형·수직 360° 루프(NaN=0, $\|\mathbf{q}\|=1$), `fa18` 고AOA($>25^\circ$)·7.5g 제한, `f15` 고$P_s$ 상승력, `f16` 9g 선회율 우위, `red_degraded` 6g·50°/s 제한, 미지 기체 예외 거부 | `tests/test_dynamics.cpp` | IMP-DYN-015, DEC-144 | 통과 (msvc-release, 2026-12-30) |
| TC-DYN-024 | 6-DoF 전투기 3기종(`f16`, `fa18`, `f15`) 수평 순항 트림(3,000 m, 220 m/s) 수렴 및 FLCS 10초 유지 안정성(고도·속도·$\|\mathbf{q}\|=1$, NaN=0, F-16 RSS 안정화) | `tests/test_dynamics.cpp` | IMP-DYN-016, DEC-146 | 통과 (msvc-release, 2027-01-01) |
| TC-DYN-025 | 6-DoF 전투기 `gnc_hsa` 고도/속도/방위 계단 응답, F-16 9G급 선회·F/A-18 고받음각($>25^\circ$)·F-15 고상승력 및 AOA/실속 리미터 검증 | `tests/test_dynamics.cpp` | IMP-DYN-017, DEC-146 | 통과 (msvc-release, 2027-01-01) |
| TC-DYN-026 | 6-DoF 전투기 360° 수직 루프(짐벌락 없음, $\|\mathbf{q}\|$ 오차 $<10^{-12}$, 배면 통과) 및 `DYNAMICS_KIND_DOF6_FIGHTER` 팩토리·`map_control` 3모드 검증 | `tests/test_dynamics.cpp` | IMP-DYN-016, IMP-DYN-017, DEC-146 | 통과 (msvc-release, 2027-01-01) |

## 제약과 계약 변경 요청

- (해소: DEC-023, TC-DYN-013) 바람 미반영: `to_kinematic`이 `Environment`를 받지 않아 대지 속도를 낼 수 없다. 위치 적분과 출력 속도를 일치시키려고 바람을 넣지 않았다.
  계약 변경 요청: `to_kinematic`에 `const Environment&` 추가, 또는 대기 속도와 대지 속도를 구분한 `KinematicSample` 필드 추가.
- 3-DoF `to_kinematic`의 각속도는 표준 중력으로 계산한다(같은 이유).
- 적분기 인스턴스는 작업 버퍼를 가진다. 스레드마다 인스턴스를 따로 쓴다.

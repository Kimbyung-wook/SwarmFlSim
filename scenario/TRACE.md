# WP7 시나리오 (SCN) 추적표

## 구현

| ID | 내용 | 위치 | 근거 |
|---|---|---|---|
| IMP-SCN-001 | 시나리오 JSON Schema(draft 2020-12): 맵 원점·범위, 실행(mode, frame_hz 50–100, seed, rate, duration_s), 엔티티(proto `EntitySpec` 필드), `MissionPlan`, `EngagementCriteria`. 열거값은 proto 값에서 접두어를 뺀 소문자 | `src/swarm_scenario/schema/scenario.schema.json` | REQ-CFG-001, REQ-CFG-002, PRP-CFG-001, DEC-005 |
| IMP-SCN-002 | 검증기: 스키마 검증 후 의미 검증(ID·payload·task 중복, GCS·담당·표적·편대원 참조, 맵 범위, 한반도 범위, 편대 leader·custom 오프셋). 문제를 JSON Pointer 경로로 보고 | `src/swarm_scenario/validate.py` | REQ-CFG-002, PRP-CFG-001, DEC-016 |
| IMP-SCN-003 | 변환기: JSON → `EntitySpec`·`MissionPlan`·`EngagementCriteria`·`Start`, 역변환(proto → JSON), `sim/ctrl/cmd`용 `LoadScenario`→`Start` 명령 생성. 열거값 변환은 디스크립터를 따라 일반화 | `src/swarm_scenario/convert.py`, `src/swarm_scenario/enums.py` | REQ-CFG-001, REQ-CFG-002, DEC-014 |
| IMP-SCN-004 | 명령행 도구 `swarm-scenario validate/show` | `src/swarm_scenario/cli.py` | REQ-CFG-002 |
| IMP-SCN-005 | 예제 시나리오: 고정익(2-DoF) 20대(2개 편대) + GCS 1 + 지상 표적 4(고정 3, 스크립트 1), 강원 일대, lockstep 50 Hz | `examples/korea_east_strike_20.json` | REQ-PRF-001, DEC-007, DEC-016, DEC-017 |
| IMP-SCN-006 | `swarm.v1.Scenario` 변환(`to_proto`/`from_proto`), `RunSpec.participants` 스키마·변환, `LoadScenario.scenario`로 명령 생성, `swarm-scenario export`(.pb / proto JSON) | `src/swarm_scenario/convert.py`, `cli.py`, `schema/scenario.schema.json` | DEC-024, DEC-025 |
| IMP-SCN-007 | 계약 0.3.0: 최상위 `link_profiles`(swarm.v1.LinkProfile) 스키마·변환 | `src/swarm_scenario/convert.py`, `schema/scenario.schema.json` | DEC-029 |
| IMP-SCN-008 | 계약 0.4.0: `HoldTask` 매개변수, `route`(RouteTask)·`RouteWaypoint`(loiter·recon 중 하나)·`TurnDirection` 스키마. 0.5.0: `RacetrackShape`(hold·loiter) | `schema/scenario.schema.json` | DEC-033, DEC-034 |
| IMP-SCN-009 | 계약 0.6.0: `EntitySpec.dynamics_params` 스키마 | `schema/scenario.schema.json` | DEC-035 |
| IMP-SCN-010 | P5 페이로드 예제 시나리오: 고정익 5기(카메라 eo_wide·eo_narrow·ir_generic, AGM·AAM·FPV 혼합), 이동 지상 표적 3·공중 표적 1(스크립트), 재머 기지 1(아군 경로 중간을 덮음), 카메라 `overrides` 재정의 1건. 엔티티 ID ≤25자 | `examples/p5_payload_demo_5.json` | DEC-046, DEC-017, DEC-019, REQ-PAY-001 |
| IMP-SCN-011 | 미구현 동역학 거부: 스키마·proto는 dof5·dof6를 담지만 검증기가 "미구현(로드맵 P3)"로 거부한다. 허용 목록 `IMPLEMENTED_DYNAMICS` 한 곳에서 관리하며 P3에서 5·6-DoF가 구현되면 여기에 더한다 | `src/swarm_scenario/validate.py` | REQ-CFG-002, DEC-005 |
| IMP-SCN-012 | `run.epoch_utc`(ISO 8601, 시간대 필수) ⇄ `RunSpec.epoch_utc_us`. 스키마 pattern + 의미 검증(`parse_epoch_utc`), 변환기 양방향(역변환은 UTC `Z`로 적음), 비우면 0(Core가 채움). `1970-01-01T00:00:00Z`는 0과 구분되지 않아 거부 | `src/swarm_scenario/schema/scenario.schema.json`, `validate.py`, `convert.py` | REQ-CFG-001, DEC-098 |
| IMP-SCN-013 | 사전 검증과 Core 적재 규칙 일치화: 엔티티 ID 25자 상한(`EntityId` maxLength 25, `ParticipantId` 32자 분리, DEC-050), 엔티티당 재머(`type=='jammer'`) 1개 제한(DEC-049), `entity.link_profile` 참조 무결성(내장 5종 + `scenario.link_profiles`) 및 `link_profiles[].name` 중복 검사(DEC-029), `run.rate <= 1000.0` 상한(DEC-038, `core::kMaxRate`) | `src/swarm_scenario/schema/scenario.schema.json`, `src/swarm_scenario/validate.py` | REQ-CFG-002, DEC-029, DEC-038, DEC-049, DEC-050 |
| IMP-SCN-014 | `dof6` 동역학 허용: `IMPLEMENTED_DYNAMICS`에 `"dof6"` 추가(Aerosonde 6-DoF 구현 완료, `dof5`만 미구현 유지) | `src/swarm_scenario/validate.py` | REQ-DYN-001, REQ-CFG-002, DEC-126 |
| IMP-SCN-015 | Phase 1 무장 교전 시연 시나리오 `weapon_engage_demo.json`: 고정익 UAV 3기(`uav-aam` `aam_short`, `uav-agm` `agm_short`, `uav-fpv` `fpv`, 각 카메라 탑재) + 이동 공중 표적(`air-001`, 고도 차 설정) + 이동 지상 표적 2(`tgt-001`, `tgt-002`) + GCS 1기 | `examples/weapon_engage_demo.json` | REQ-CFG-001, DEC-012, DEC-019 |
| IMP-SCN-016 | 계약 0.27.0 모기 발사 독립 FPV 예약 슬롯 스키마·의미 검증·결정론적 구체화(`wpn-<carrier>-01..NN`, `stowed=true`, 기본값 `dof3`/`skywalker_x8`/`fpv_default`, `to_dict` 왕복 멱등, non-FPV·링크·동역학·중첩·충돌·32자 제한 검증) | `src/swarm_scenario/schema/scenario.schema.json`, `validate.py`, `convert.py` | REQ-CFG-001, REQ-CFG-002, REQ-PAY-001, DEC-050, DEC-138 |
| IMP-SCN-017 | Aerosonde 6-DoF 군집·무장 통합 시연 시나리오 `dof6_swarm_strike_demo.json`: `dof6` 고정익 4기(`dof6_pid` 편대 2기 + `dof6_3loop` 2기, 카메라 + `agm_short`/`aam_short`) + 이동 지상 표적 1 + 이동 공중 표적 1 + GCS 1 | `examples/dof6_swarm_strike_demo.json` | REQ-DYN-001, REQ-CFG-001, DEC-126, DEC-012 |
| IMP-SCN-018 | 5-DoF F-16 및 M61A1 20mm 기관포 스키마 허용: `IMPLEMENTED_DYNAMICS`에 `"dof5"` 추가, `PayloadSpec.type`/`count` 조건·`StrikeTask.weapon_type`에 `"gun_20mm"` 추가(`airframe: "f16"`, `fa_plugin: "dof5_f16"`, `ma_plugin: "bfm_rule"\|"bfm_rl"` 허용) | `src/swarm_scenario/validate.py`, `src/swarm_scenario/schema/scenario.schema.json` | REQ-DYN-001, REQ-CFG-002, OPN-098 |
| IMP-SCN-019 | 5-DoF 다기종 기체 프리셋(`DOF5_AIRFRAMES`: `f16`, `fa18`, `f15`, `red_degraded`) 스키마 문서화 및 `dynamics="dof5"` 의미 검증(`validate.py`) 정합 | `src/swarm_scenario/validate.py`, `src/swarm_scenario/schema/scenario.schema.json` | REQ-DYN-001, REQ-CFG-002, DEC-144 |
| IMP-SCN-020 | P8 외부 물리(`dynamics="external"`, `DYNAMICS_KIND_EXTERNAL`) 스키마·`IMPLEMENTED_DYNAMICS` 허용 및 `px4_sitl`/`ardupilot_sitl` FA 정합 | `src/swarm_scenario/validate.py`, `src/swarm_scenario/schema/scenario.schema.json` | REQ-CFG-002, DEC-145, IMP-API-037 |

## 시험

`uv sync --all-packages` 후 `uv run pytest scenario/tests`

| ID | 내용 | 위치 | 근거 | 결과 |
|---|---|---|---|---|
| TC-SCN-001 | 스키마가 draft 2020-12로 유효하고 예제가 검증을 통과하며 구성(UAV ≥20, GCS 1, 지상 표적)을 만족 | `tests/test_validate.py` | IMP-SCN-001, IMP-SCN-005 | Pass |
| TC-SCN-002 | 스키마 위반 16종(필수 누락, ID 형식·길이, frame_hz, 오타 필드, 열거값, 무장 수량, 스크립트 경로, task oneof, realtime 배속, 위도, 빈 엔티티, 버전, Area oneof)을 해당 경로로 보고 | `tests/test_validate.py` | IMP-SCN-001, IMP-SCN-002 | Pass |
| TC-SCN-003 | 의미 위반 15종(중복, 범위, 한반도 밖, 참조 무결성, 편대 규칙)을 해당 경로로 보고, CLI 종료 코드 | `tests/test_validate.py` | IMP-SCN-002, IMP-SCN-004 | Pass |
| TC-SCN-004 | JSON → proto 변환 값 확인(엔티티·payload Struct·스크립트 경로·Start·맵·임무·교전 기준, 선택 항목 생략) | `tests/test_convert.py` | IMP-SCN-003 | Pass |
| TC-SCN-005 | proto → JSON → proto 왕복 일치, GUI식 proto 편집 후 저장·재적재, 잘못된 proto 저장 거부 | `tests/test_convert.py` | IMP-SCN-003, REQ-CFG-002 | Pass |
| TC-SCN-006 | `LoadScenario`·`Start` SimCommand 생성과 직렬화 | `tests/test_convert.py` | IMP-SCN-003 | Pass |
| TC-SCN-007 | 스키마 `$defs`의 필드·열거값·수 타입이 proto 디스크립터와 일치(계약 이탈 감지) | `tests/test_convert.py` | IMP-SCN-001, PRP-CFG-001 | Pass |
| TC-SCN-008 | Scenario ⇄ `swarm.v1.Scenario` 왕복(participants 포함), 최상위 필드 = proto `Scenario`, `MapSpec`·`RunSpec` 필드 일치 | `tests/test_convert.py` | IMP-SCN-006 | Pass |
| TC-SCN-009 | `link_profiles` JSON ⇄ proto 왕복, 적지 않은 필드는 proto에서 미설정, `LinkProfile` 필드 = 스키마 | `tests/test_convert.py` | IMP-SCN-007 | Pass |
| TC-SCN-010 | `RouteTask`·`HoldTask` JSON ⇄ proto 왕복, 항로점 행위 종류, loiter·recon 동시 지정 거부, 레이스트랙 loiter, `RouteWaypoint`·`RacetrackShape`·`TurnDirection` = proto | `tests/test_convert.py` | IMP-SCN-008 | Pass |
| TC-SCN-011 | `dynamics_params`·`fa_params`·`ma_params` JSON ⇄ proto 왕복(수·문자열·불리언) | `tests/test_convert.py` | IMP-SCN-009 | Pass |
| TC-SCN-012 | P5 예제가 스키마·의미 검증을 통과하고 구성(고정익 4~6, 스크립트 표적, 재머), 형식 혼합, 재정의 1건, ID ≤25자, 프로파일·재정의 키가 `payload/profiles`에 있음, 재머가 경로 일부를 덮음 | `tests/test_p5_example.py` | IMP-SCN-010 | Pass |
| TC-SCN-013 | 변환한 .pb를 `swarm_core`가 적재(11 엔티티, 거부 없음)하고 1000 프레임 진행. 빌드가 없으면 건너뜀 | `tests/test_p5_example.py` | IMP-SCN-010, IMP-CORE-022 | Pass |
| TC-SCN-014 | 미구현 DoF(`dof5`)가 `/entities/N/dynamics` 경로와 "미구현(로드맵 P3)" 메시지로 거부되고(`check`도 예외), 구현된 DoF(`dof2`·`dof3`·`dof6`·`scripted`·`static`)는 통과, 허용 목록에 `dof6` 포함·`dof5` 제외 | `tests/test_validate.py` | IMP-SCN-011, IMP-SCN-014 | Pass |
| TC-SCN-015 | `run.epoch_utc` 허용(Z·+09:00·마이크로초)과 거부(시간대 없음·날짜만·없는 달·T 없음·숫자·0 시각)가 `/run/epoch_utc` 경로의 검증 오류로 나온다 | `tests/test_validate.py` | IMP-SCN-012 | Pass |
| TC-SCN-016 | `epoch_utc` ⇄ `epoch_utc_us` 변환(+09:00 → UTC µs), proto·JSON 왕복, 마이크로초 보존, 생략 시 0이고 JSON에 안 나온다. 스키마·proto 필드명 일치 시험은 `epoch_utc`↔`epoch_utc_us`를 같은 필드로 본다 | `tests/test_convert.py` | IMP-SCN-012 | Pass |
| TC-SCN-017 | 엔티티 ID 25자 제한: 25자 통과·26자 `/entities/2/id` 거부, `run.participants`는 32자 허용 | `tests/test_validate.py` | IMP-SCN-013, DEC-050 | Pass |
| TC-SCN-018 | 엔티티당 재머 1개 제한: 기체별 1개 통과, 같은 엔티티 2개 `/entities/1/payloads` 거부 | `tests/test_validate.py` | IMP-SCN-013, DEC-049 | Pass |
| TC-SCN-019 | `entity.link_profile` 참조 무결성(내장 5종·사용자 정의·내장 1회 재정의·생략 통과, 미지 프로파일 `/entities/3/link_profile` 거부) 및 `link_profiles[].name` 중복(`/link_profiles/2/name` 거부) | `tests/test_validate.py` | IMP-SCN-013, DEC-029 | Pass |
| TC-SCN-020 | `run.rate <= 1000.0` 상한: lockstep·freerun 1000.0 통과, 1000.1·2000.0·`inf` `/run/rate` 거부 | `tests/test_validate.py` | IMP-SCN-013, DEC-038 | Pass |
| TC-SCN-021 | Aerosonde `dof6` 시나리오(`fa_plugin` = `dof6_pid`/`dof6_3loop`, `dynamics_params` 포함)가 `validate()` 및 CLI `swarm-scenario validate`를 통과 | `tests/test_validate.py` | IMP-SCN-014, DEC-126 | Pass |
| TC-SCN-022 | `weapon_engage_demo.json` 스키마·의미 검증(`validate`/`check`) 및 AAM·AGM·FPV 3기·이동 공중/지상 표적·`payload/profiles` 프로파일 정합 확인 | `tests/test_validate.py` | IMP-SCN-015, DEC-012, DEC-019 | Pass |
| TC-SCN-023 | 모기 발사 독립 FPV 예약 슬롯 구체화(기본값·재정의·다중 스테이션 결정론적 순번·fire-and-forget 하위호환·proto/JSON 왕복 멱등·25자 모기 ID 32자 예약 ID) 및 위반 거부(non-FPV `deployed_*`, 미지 링크 프로파일, 미구현 동역학, 중첩 `deployed_*`/재머 초과, 예약 ID 충돌·32자 초과) | `tests/test_convert.py`, `tests/test_validate.py` | IMP-SCN-016, DEC-050, DEC-138 | Pass |
| TC-SCN-024 | `dof6_swarm_strike_demo.json` 스키마·CLI·의미 검증(`validate`/`check`), Aerosonde `dof6` + `dof6_pid`(2기)/`dof6_3loop`(2기) 혼합, `agm_short`/`aam_short`·카메라 프로파일 정합 확인 | `tests/test_validate.py` | IMP-SCN-017, DEC-126 | Pass |
| TC-SCN-025 | 5-DoF F-16(`dynamics="dof5"`, `airframe="f16"`, `fa_plugin="dof5_f16"`, `ma_plugin="bfm_rule"\|"bfm_rl"`) 및 `gun_20mm`(`m61a1`, 511발, `count=0` 거부) 검증 통과 및 `TC-SCN-014` `dof5` 구현 반영 | `tests/test_validate.py` | IMP-SCN-018, OPN-098 | Pass |
| TC-SCN-026 | 5-DoF 다기종 기체 프리셋(`f16`/`fa18`/`f15`/`red_degraded`/`generic`) 통과 및 미지원 `dof5` 기체(`/entities/1/airframe`) 거부 | `tests/test_validate.py` | IMP-SCN-019, IMP-DYN-015 | Pass |
| TC-SCN-027 | P8 외부 물리(`dynamics="external"`, `fa_plugin="px4_sitl"\|"ardupilot_sitl"`) 검증 통과 및 `DYNAMICS_KIND_EXTERNAL` proto 변환 정합 | `tests/test_validate.py` | IMP-SCN-020, DEC-145 | Pass |

시험 결과(2026-11-05): 78 passed (TC-SCN-012~013 추가, 예제 검증 파라미터화 1건 포함)

시험 결과(2026-11-20): 99 passed (TC-SCN-015~016 추가, 계약 0.20.0 병합 상태)

시험 결과(2026-12-03): 114 passed (TC-SCN-017~020 추가, 계약 0.24.0, Core 적재 규칙 일치화)

시험 결과(2026-12-04): 116 passed (TC-SCN-021 추가, DEC-126 `dof6` 허용)

# WP8 Payload 추적표

모듈 코드 PAY. 근거: DEC-046(P5 착수, 순수 계산기), DEC-047(SENSOR 고장), DEC-064(비행 중 탐색기 가시선), DEC-066(조준점 발사 FOV), DEC-067(IMPACT = 도달), DEC-119(동적 WEZ `MA_WEZ`), DEC-124(비행 중 `StrikeActivity.time_to_impact_s`), DEC-009, DEC-012, DEC-018, DEC-019, PRP-DYN-003, PRP-PAY-001.

## 구조

```mermaid
flowchart LR
  core[Core WP1] -->|FrameInput<br/>엔티티 상태·고장·명령| step[PayloadSystem::step]
  step --> sen[센서<br/>FOV·거리·LOS]
  step --> str[Strike 판정<br/>LAUNCHED/REJECTED]
  str --> wpn[무장 비행<br/>PN / FPV 3-DoF]
  wpn --> imp[탄착·살상반경]
  step --> jam[재머<br/>JamZone 변화]
  prof[profiles/*.json<br/>+ overrides] --> step
  dem[Terrain / LosFn] --> sen
  dem --> wpn
  sen & str & imp & jam -->|FrameOutput| core
```

## 구현 (IMP)

| ID | 내용 | 위치 | 근거 | 시험 |
|---|---|---|---|---|
| IMP-PAY-001 | 측지 NED 변환, FRD→NED, 방위·고각, DEM 가시선(곡률 처짐, 끝점 허용오차) | `include/swarm/payload/geometry.hpp`, `src/geometry.cpp` | DEC-004, DEC-018 | TC-PAY-001~003 |
| IMP-PAY-002 | 형식별 프로파일 JSON, 기본 프로파일, `PayloadSpec.overrides` 재정의(키 순), 빌드 시 내장 | `include/swarm/payload/profiles.hpp`, `src/profiles.cpp`, `profiles/*.json`, `CMakeLists.txt` | DEC-019, REQ-PAY-001, REQ-PAY-005 | TC-PAY-002, 009, 013 |
| IMP-PAY-003 | 카메라 탐지(FOV·거리·LOS, 확률 없음), 지향(az/el·geo·track), SENSOR 고장 시 탐지 없음·active=false | `src/payload_system.cpp` | DEC-018, DEC-047, REQ-PAY-002 | TC-PAY-001~004 |
| IMP-PAY-004 | 재머·jammer_site 재밍 구역. 켬/끔·반경·이동(update_distance_m) 변화 때만 JamZone 이벤트, owner=엔티티 ID | `src/payload_system.cpp` | DEC-009, DEC-028, DEC-030, REQ-PAY-003 | TC-PAY-005 |
| IMP-PAY-005 | 무장 비행: aam/agm 질점+PN(추력·항력·G 한계·탐색기 FOV), fpv 3-DoF+선행 추적, 근접 신관, 지면 교차 이분법 보정, 비행 시간 초과 | `include/swarm/payload/weapon.hpp`, `src/weapon.cpp` | PRP-DYN-003, DEC-005, DEC-012 | TC-PAY-008~011, 014 |
| IMP-PAY-006 | Strike 판정(잔량·락온·거리·LOS), `wpn-<shooter>-<seq>` ID, 잔량·StoreLoadout, 살상반경 다중 파괴, Launch/Spawn/Impact/Kill 이벤트 | `src/payload_system.cpp` | DEC-012, DEC-019, REQ-PAY-004, REQ-PAY-005 | TC-PAY-006~011, 013 |
| IMP-PAY-007 | 프레임 계산기: 벽시계·난수 없음, 엔티티 ID 순 처리, 이벤트 시각 순 정렬, reset | `include/swarm/payload/payload.hpp`, `src/payload_system.cpp` | DEC-046, PRP-PAY-001, REQ-SIM-001 | TC-PAY-012 |
| IMP-PAY-008 | 표적 지정 무장의 비행 중 탐색기-표적 DEM 가시선(프레임 시작 위치, 센서와 같은 `LosFn`). 끊기면 락 해제·마지막으로 본 위치로 좌표 유도, 다시 보이고 탐색기 FOV·`lock_range_m` 안이면 재획득. 조준점 발사와 FOV로 유도를 멈춘 무장은 보지 않는다. `weapon_track()`으로 유도 상태 조회(버스 보고 없음) | `src/payload_system.cpp`, `src/weapon.cpp`, `include/swarm/payload/payload.hpp`, `include/swarm/payload/weapon.hpp` | DEC-064, DEC-018, REQ-PAY-004 | TC-PAY-015~017 |
| IMP-PAY-009 | 조준점 발사의 발사 기체 기준 탐색 FOV 판정. 축은 기수에서 `seeker_el_deg`만큼 기운 방향, 반각 `seeker_fov_deg`/2(360 이상이면 판정 없음). 벗어나면 REJECTED `out_of_fov`, 잔량·유도 객체 생성 없음. 유도 식 변경 없음 | `src/payload_system.cpp` | DEC-066, DEC-019, REQ-PAY-004 | TC-PAY-018 |
| IMP-PAY-010 | 동적 WEZ(`WeaponEngagementZone`, `MA_WEZ`) 계산기(`compute_wez`, `PayloadSystem::compute_wez`) 및 주기·변화 발행. 발사 기체 고도·속력·자세(기수), 무장 프로파일(`aam_short`·`agm_short`·`fpv`), 선택적 표적 정보로 6종 사거리(`range_minimum`, `range_turn_and_run`, `range_prob_intercept`, `range_max_guidance`, `range_optimal`, `range_max_aero`)를 방위각 5점(`-fov..+fov`, 오프보어사이트 cos 감쇄) 단조 산출(`0 < Rmin <= Rnez <= Rpi <= Ropt <= Rmax_guid <= Rmax_aero`). `wez_id`(`wez-<entity>-<payload_id>`), `fov_half_angle_rad`, `time_to_release_s`(>= 0) 채움. 무장 잔량 > 0인 생존 기체에 1 Hz(모의 시간) 및 잔량 변화 시 `OnboardOutput::wez`로 산출 | `include/swarm/payload/wez.hpp`, `src/wez.cpp`, `include/swarm/payload/payload.hpp`, `src/payload_system.cpp`, `CMakeLists.txt` | DEC-119, DEC-019, DEC-046 | TC-PAY-020, 021 |
| IMP-PAY-011 | `StrikeActivity.time_to_impact_s` 발사 직후 및 비행 중 1 Hz(모의 시간) 보고. 잔여 거리 / 접근 속력(미유효 시 유도 객체 속력, 하한 1 m/s·잔여 비행 시간 상한·유한성 보장)으로 산출해 `STRIKE_STATE_LAUNCHED`에 채운다. 종료 상태(`IMPACT`/`MISSED`/`REJECTED`)에서는 생략하여 기존 계약(DEC-063/067) 보존 | `include/swarm/payload/payload.hpp`, `src/payload_system.cpp` | DEC-124, DEC-063, DEC-067 | TC-PAY-021 |
| IMP-PAY-012 | 동적 WEZ `range_max_guidance` 상한을 `on_strike_cmd` 락온/최대사거리 계약 `min(max_range_m, lock_range_m)`과 일치시키고 하위 사거리 곡선을 단조 클램프하며, 미사일 항력에 대류권 ISA 대기 밀도비 $\sigma(h)=(1-2.25577\times 10^{-5}\mathrm{clamp}(h,0,11000))^{4.25588}$를 반영 | `src/wez.cpp`, `src/weapon.cpp` | DEC-012, DEC-019, DEC-119, DEC-133, REQ-PAY-003 | TC-PAY-022 |
| IMP-PAY-013 | 모기 발사 독립 FPV 예약 슬롯(`stowed=true`, `carrier_entity`/`carrier_payload_id`) 매핑·`DeployedEntity` 활성화 및 외부 탄두 판정(`is_armed_external`, `step_external_warheads`: 근접신관·지면충돌·비행시간 만료·1 Hz `time_to_impact_s`, `owns=false` 유지, 미매핑 시 기존 fire-and-forget 하위 호환) | `include/swarm/payload/payload.hpp`, `src/payload_system.cpp` | DEC-138, DEC-012, DEC-124, REQ-PAY-004 | TC-PAY-023 |
| IMP-PAY-014 | M61A1 20mm 기관포(`gun_20mm`/`m61a1`) 프로파일·동적 WEZ·즉시/누적 피해 판정: `min_range_m=152.4`, `max_range_m=914.4`, `seeker_fov_deg=4.0`(반각 2°, 재정의로 5° 등 설정 가능), `rounds_per_burst=10`, `damage_per_burst=1.0`(즉시 격추 또는 `<1.0` 누적 격추), 511발 탄약 관리, 기존 `aam_short`/`agm_short`/`fpv` 100% 하위 호환 | `profiles/gun_20mm.json`, `include/swarm/payload/weapon.hpp`, `src/weapon.cpp`, `src/wez.cpp`, `src/payload_system.cpp` | OPN-098, DEC-019, DEC-119, REQ-PAY-004 | TC-PAY-024 |
| IMP-PAY-015 | 중거리 공대공 미사일(`aam_bvr`/`aam_bvr_generic`) 공개 학술 일반값 프로파일(Shaw 1985; Dantas et al. 2021 `arXiv:2111.04474`): 최대/락온 사거리 50 km, 최소 사거리 2 km, 탐색기 FOV 120°(반각 60°), 마하 3.0~3.5급 추력·활공(`thrust=240 m/s²`, `burn=6 s`, `max_flight=75 s`, `max_g=35`), `WeaponType::kAam` 동적 WEZ·PN 비행 연계 | `profiles/aam_bvr.json`, `src/payload_system.cpp` | DEC-019, DEC-114, DEC-119, REQ-PAY-004 | TC-PAY-025 |
| IMP-PAY-016 | 장거리 스탠드오프 공대지 미사일(`agm_standoff`/`agm_standoff_generic`) 공개 학술 일반값 프로파일(AIAA 2005-7164; AIAA 2006-6588; IEEE TAES 2023): 최대/락온 사거리 25 km, 최소 사거리 2 km, 순항 ~240 m/s(`thrust=55 m/s²`, `burn=6 s`, `max_flight=130 s`, `lethal_radius=25 m`), `WeaponType::kAgm` 동적 WEZ·PN 비행 연계 | `profiles/agm_standoff.json`, `src/payload_system.cpp` | DEC-019, DEC-114, DEC-119, REQ-PAY-004 | TC-PAY-026 |

## 시험 (TC)

ctest 이름 `pay.TC-PAY-NNN`, 실행 파일 `swarm_payload_tests`. msvc-release 2027-01-01 `TC-PAY-001~026` 전체 26건 통과 (전체 `ctest` 111/111).

| ID | 내용 | 근거 | 결과 |
|---|---|---|---|
| TC-PAY-001 | FOV 경계: 수평 ±29.8° 탐지/±30.2° 미탐지, 수직 19.8°/20.2°, 후방 미탐지, 기체 방위 회전 | DEC-018 | 통과 |
| TC-PAY-002 | 거리: 2990 m 탐지/3010 m 미탐지, 재정의 4000 m | DEC-018, DEC-019 | 통과 |
| TC-PAY-003 | 가시선: 능선 DEM 차폐, 능선 앞 표적 탐지, 지면 위 표적 탐지 | DEC-018 | 통과 |
| TC-PAY-004 | SENSOR 고장: 탐지 없음·active=false, 해제 후 복귀, 명령으로 끈 센서 | DEC-047 | 통과 |
| TC-PAY-005 | 재밍 구역: site 처음 켬, 변화 없으면 이벤트 없음, 켬/끔, 이동 30 m 무시·80 m 갱신, 반경 상한, site 파괴 시 끔 | DEC-009 | 통과 |
| TC-PAY-006 | 잔량 0 거부(no_stores), 무장 ID, Launch·Spawn, StoreLoadout, unknown_station, reset | DEC-012, DEC-019 | 통과 |
| TC-PAY-007 | 락온 실패: 후방, 탐색기 FOV 밖, DEM 차폐 / out_of_range / aam 좌표 사격 no_target | DEC-012 | 통과 |
| TC-PAY-008 | PN 도달: 횡단 공중 표적 근접 신관, Impact·Kill 1건, 무장 최종 상태 alive=false | PRP-DYN-003 | 통과 |
| TC-PAY-009 | PN 빗나감: max_g 0.5, 비행 시간 6 s → MISSED(expired), 파괴 없음 | PRP-DYN-003, DEC-019 | 통과 |
| TC-PAY-010 | 지면 탄착: 지형 고도 50 m, 탄착 고도 오차 ≤ 1 mm, 탄착 시각이 프레임 안 | DEC-005, DEC-012 | 통과 |
| TC-PAY-011 | 살상반경 15 m 안 3개 파괴(ID 순), 밖 1개 생존, 재파괴 없음 | DEC-012 | 통과 |
| TC-PAY-012 | 같은 입력 2회(별개 인스턴스, reset 후) 출력 바이트 동일 | DEC-046, REQ-SIM-001 | 통과 |
| TC-PAY-013 | 내장 프로파일, 재정의, 오류(모르는 키·형식·프로파일, 문자열 값, 재머 2개, 중복 ID), 무장 ID 충돌 건너뜀 | DEC-019 | 통과 |
| TC-PAY-014 | FPV 종말 유도: 이동 지상 표적 도달·파괴 | PRP-DYN-003 | 통과 |
| TC-PAY-015 | 탑 DEM 뒤로 들어간 표적: 락 해제, 좌표 유도 지점 = 직전 프레임 표적 위치, 상실 동안 고정, 표적 미피격(무장은 탑에 지면 충돌) | DEC-064 | 통과 |
| TC-PAY-016 | 좁은 탑에 잠깐 가린 표적: 락 해제 후 재획득(추적 복귀), 근접 신관 도달·파괴 | DEC-064 | 통과 |
| TC-PAY-017 | 평지 회귀 없음(LosFn 없음과 평지 LosFn의 이벤트 바이트 동일, 상실 0), 비행 중 무장 1개당 프레임당 가시선 1회, 조준점 발사는 0회, 10 km 판정 비용 측정 | DEC-064, DEC-046 | 통과 |
| TC-PAY-018 | 조준점 FOV: 축 위 LAUNCHED, 후방·측방 out_of_fov(잔량 불변, Spawn·Launch·유도 객체 없음), 경계 고각 +14.8°/+15.2°·−74.8°/−75.2°, out_of_range가 out_of_fov보다 먼저, fpv(360°) 후방 발사, 같은 입력 2회 동일 출력 | DEC-066, DEC-046 | 통과 |
| TC-PAY-019 | 비유한 조준점(NaN) 거부 및 센서 짐벌 지향 3모드(az/el·geo·track) 확인 | DEC-038, DEC-066, REQ-PAY-002 | 통과 |
| TC-PAY-020 | 동적 WEZ(`MA_WEZ`): `aam_short`·`agm_short`·`fpv` 프로파일별 6종 사거리 단조성(`0 < Rmin <= Rnez <= Rpi <= Ropt <= Rmax_guid <= Rmax_aero`), 5점 방위각 샘플·오프보어사이트 cos 대칭 감쇄, 고도·속력 상승 시 사거리 확장, 표적 정면/이탈·`time_to_release_s`, 비무장/미지 스테이션 `nullopt` | DEC-119, DEC-019 | 통과 |
| TC-PAY-021 | `StrikeActivity.time_to_impact_s` 발사 직후·비행 중 1 Hz 단조 감소 보고, `IMPACT`/`MISSED`/`REJECTED` 생략, `OnboardOutput::wez` 프레임 0·1 Hz·잔량 변화 발행 및 잔량 0 중단, 2회 실행 바이트 동일 | DEC-119, DEC-124, DEC-046 | 통과 |
| TC-PAY-022 | 고고도(5000 m)·고속(120 m/s)에서 전 무장 `range_max_guidance <= min(max_range_m, lock_range_m)`·6종 단조성 및 `on_strike_cmd` 락온 일치(내부 LAUNCHED·초과 REJECTED), 미사일 연소 후 항력 감속비가 ISA $\sigma(5000\text{ m})$와 일치하고 고고도 도달 거리가 확장됨 | DEC-119, DEC-133, REQ-PAY-003 | 통과 |
| TC-PAY-023 | 모기 발사 독립 FPV 예약 슬롯: ID 순 매핑·`DeployedEntity` 활성화(`owns=false`, `is_armed_external=true`, Launch·Spawn·LAUNCHED TTI), `arm_time_s` 전 미폭파·후 근접신관 `ImpactEvent`·`KillEvent(impact)`·`StrikeActivity(IMPACT, proximity)`·FPV 자신+표적 `killed`, 비행시간 초과 `MISSED(expired)`, `reset()` 복원 및 지면 충돌 `IMPACT(ground)` | DEC-138, DEC-012, DEC-124 | 통과 |
| TC-PAY-024 | M61A1 20mm 기관포(`gun_20mm`/`m61a1`): WEZ 6종 사거리·반각 2° 불변식, 최소(<152.4 m)/최대(>914.4 m)/FOV 밖(>2°) 거부(511발 불변), WEZ 내 즉시 격추(10발 차감·Launch/Impact/Kill), 반각 5°(`seeker_fov_deg=10`)·누적 피해(`damage_per_burst=0.4`, 3회 명중 격추) 및 `reset()` 복원 | IMP-PAY-014, OPN-098 | 통과 |
| TC-PAY-025 | BVR 중거리 공대공 미사일(`aam_bvr`/`aam_bvr_generic`): 내장 로드, 고고도(6000 m)·250 m/s에서 `MA_WEZ` 6대 사거리 단조성(`0 < R_min < R_tr < R_pi <= R_opt <= R_guid <= R_aero`, `R_guid <= 50 km`), 55 km 사거리 초과 거부, 12 km 정면 접근 표적 PN 비행·근접신관 탄착·격추 및 잔량 차감 | IMP-PAY-015, DEC-019, DEC-114, DEC-119 | 통과 |
| TC-PAY-026 | 장거리 스탠드오프 공대지 미사일(`agm_standoff`/`agm_standoff_generic`): 내장 로드, 고고도(5000 m)·220 m/s에서 `MA_WEZ` 6대 사거리 단조성(`R_min < R_tr < R_pi <= R_opt <= R_guid <= R_aero`, `R_guid <= 25 km`), 30 km 사거리 초과 거부, 14 km 스탠드오프 지상 표적 PN 비행·탄착·격파 및 잔량 차감 | IMP-PAY-016, DEC-019, DEC-114, DEC-119 | 통과 |

## 결정과 근거 (WP8 내부)

- 무장 종료는 `FrameOutput.weapons`에 alive=false 상태를 한 번 더 내는 것으로 알린다. 무장 자신에 대한 KillEvent는 내지 않는다 (KillEvent.cause에 소진·만료 값이 없다).
- JamZoneEvent.owner = 엔티티 ID. Datalink가 owner로 구역을 키잉하므로 엔티티당 재머 하나만 받는다.
- 움직이는 재머는 중심 이동이 `update_distance_m`를 넘을 때만 갱신 이벤트를 낸다.
- 비행 중 탐색기 FOV는 속도 방향 기준이며, FOV를 벗어나면 유도를 멈춘다(재획득 없음). 가시선은 DEC-064를 따른다(IMP-PAY-008).
- 발사 판정 순서(앞이 우선, 처음 걸린 reason 하나만 낸다):
  1. `unknown_station` → `not_a_weapon` → `no_stores`
  2. 표적 지정: `unknown_target` → `out_of_range`(max_range_m) → `lock_failed`(lock_range_m, 탐색 FOV, DEM 가시선)
  3. 조준점: aam이면 `no_target` → `out_of_range`(max_range_m) → `out_of_fov`(탐색 FOV, DEC-066). 조준점은 가시선을 보지 않는다
  4. 표적·조준점 모두 없으면 `no_target`
- 표적 지정의 FOV 실패는 기존대로 `lock_failed`이고, `out_of_fov`는 조준점 발사에만 쓴다.
- StrikeActivity IMPACT는 유도 객체의 도달(근접 신관·지면 교차)만 뜻하고, 파괴는 `truth/event/kill`로 판단한다(DEC-067).
- 가시선 판정 비용: 무장 1개·프레임당 `LosFn` 1회(경로 50 m 간격 표본). 10 km 경로 1회 약 3 us(msvc-debug)이므로 비행 중 무장 100개, 50 Hz에서 약 15 ms/s다.
- 표적이 파괴·소실되면 마지막 위치로 좌표 유도한다.
- 무장 ID 순번은 2자리(`%02u`)이며, 시나리오 엔티티 ID와 겹치면 건너뛴다.

# QA/QC 보고서 (계약 0.8.0, 2026-11-02)

시험 대상은 wp0-contracts 4e3c4c3(WP1 dcc58d8 병합 후)이다. 이 문서는 결함 보고만 한다. 수정은 담당 WP가 한다. §1~8은 1차, §9는 DEC-038 수정 병합 후의 2차 재시험이다. 2차에서 QA-001·002·003·009·010은 수정을 확인했고 QA-005는 대부분 수정, QA-004는 미지원 결정(DEC-038)으로 종결했다. 새 결함은 QA-012~015이다.

## 1. 범위와 방법

| 항목 | 내용 |
|---|---|
| 빌드 | `msvc-debug`만 사용. `msvc-release`는 링크가 실패해 시험하지 못했다 (QA-007) |
| 환경 | Windows 11, MSVC + vcpkg, uv + CPython 3.12, Zenoh 1.10.2 (멀티캐스트 끔, TCP peer) |
| 시험 도구 | `qa/harness.py`(전체 스택 기동·종료·재시작, 버스 관찰자, 자원 표본), `qa/run_qa.py`(TC-QA-001~023), `qa/make_scenarios.py`(시나리오 생성·검증) |
| 재현 | `uv run python qa/make_scenarios.py` → `uv run python qa/run_qa.py [--only 001,010]`. 결과는 `qa/out/results.json` |
| 감시 항목 | 프로세스 종료, 시간·틱 역행, NaN/inf, 프레임 간극·중복, 엔티티 수 불일치, 메시지 순서·유실, CPU·RSS 추세, 결정성, 정지(hang) |

```mermaid
flowchart LR
  G[make_scenarios.py<br/>시나리오 8종] --> S[Stack 기동<br/>Logger→Datalink→Agent→Core]
  S --> O[Observer<br/>truth·clock·status·link/outcome]
  S --> I[운용 주입<br/>pause·rate·reset·고장·재밍·재시작]
  O --> R[results.json]
  I --> R
  R --> D[21_qa_report.md]
```

### 1.1 시나리오 (`qa/scenarios/`)

| 파일 | 성격 |
|---|---|
| `qa_s1_formation6` | 6기 3-DoF 편대(리더·추종, formation MA) |
| `qa_s2_swarm20` | 20기 군집. hold·route·racetrack·search_area 혼합 |
| `qa_s3_link` | 불완전 링크 프로파일(지연·손실·좁은 대역·단거리)과 35 km 밖 기체 |
| `qa_s4_engage` | 적·표적·센서·무장 선언 13개 엔티티 |
| `qa_s5_mixed` | 2-DoF/3-DoF, skywalker_x8/aerosonde 혼합, MA 혼합. dof5/dof6는 별도 적재 시험 |
| `qa_s6_load50`, `qa_s6_load100`, `qa_s6_load100_flock` | 50·100기 부하, 100기 flocking(P2P) |

## 2. 시험 결과 (TC-QA-001~023)

| TC | 내용 | 결과 | 비고 |
|---|---|---|---|
| TC-QA-001 | s1 6기 편대 120 s | 통과 | 중심 거리 85~350 m, 프레임 간극 0 |
| TC-QA-002 | s2 20기 임무 혼합 240 s | 통과 | hold 반경 유지, racetrack 범위 유지 |
| TC-QA-003 | s3 불완전 링크 | 통과 | 사유 OUT_OF_RANGE·BURST_LOSS·QUEUE_OVERFLOW 모두 관측. 지연 p99 4.1 s |
| TC-QA-004 | s4 적·표적·센서·무장 | 통과 | 견고성만 확인. 탐지·무장 동작은 Core 미구현(§5) |
| TC-QA-005 | s5 2/3-DoF 혼합, dof5/6 적재 | 통과 | dof5/6는 Core가 종료 코드 1로 종료(§4 D-3) |
| TC-QA-006 | 50기 lockstep 2배속 | 통과 | 실측 1.57배(debug), 간극 0, 엔티티 51 |
| TC-QA-007 | 100기 lockstep 1배속 | 통과 | 실측 0.93배, 엔티티 101 |
| TC-QA-008 | 100기 flocking P2P | 통과 | 실측 0.22배, overrun 1500/1500. Logger RSS 26→313 MB (QA-006) |
| TC-QA-009 | 100기 realtime | 통과 | sim/벽시계 1.00, overrun 3 |
| TC-QA-010 | pause·resume·step·set_rate·reset·반복 | 통과 | 비정상 rate 수용은 QA-003 |
| TC-QA-011 | 모드 전환 lockstep/realtime/freerun | 통과 | Reset 후 Start 순서 필요 |
| TC-QA-012 | 잘못된 SimCommand·시나리오 | 불합격 | QA-001, QA-003 |
| TC-QA-013 | 임무 명령 연속·충돌 | 불합격 | 마지막 명령의 EXECUTING 미관측. 순서 뒤바뀜은 기대 동작이라 결함 아님(§6) |
| TC-QA-014 | 잘못된 임무 값 | 통과 | 기체 종료·이상 이동 없음. 수용 범위는 QA-005 |
| TC-QA-015 | 명령 홍수(10 s에 29.9만 건) | 통과 | 프로세스 생존, 프레임 진행 저하 관찰(QA-011) |
| TC-QA-016 | 실행 중 매개변수 변경·거부 | 불합격 | QA-002 |
| TC-QA-017 | 고장 주입 | 통과 | SENSOR는 기록만(§5) |
| TC-QA-018 | 재밍 구역 on/off | 통과 | 재밍 중 JAMMED 3070건, 해제 후 복귀. `jam_zone`은 시험이 직접 발행 |
| TC-QA-019 | Agent·Datalink·Core 재시작(realtime) | 통과 | Core 재기동 후 frame 1915→326 재개 |
| TC-QA-020 | lockstep 지각 참여·재합류 | 불합격 | 지각 합류 통과(frame None→111). 진행 중 Agent 재합류는 QA-004 |
| TC-QA-021 | Logger 기록 → info → 재생(0.5·1·4·20배) | 통과 | 97,416건·337 채널. 고배속 프레임 감소는 QA-008 |
| TC-QA-022 | 결정성(같은 시나리오 lockstep 2회) | 통과 | 공통 2579 프레임, 최대 차이 0.000000 m |
| TC-QA-023 | 20기 realtime 10분 추세 | 통과 | Core RSS 26→27 MB, Datalink 23→26 MB. Logger +5 MB(QA-006) |

UI·Monitor 점검은 §3에 따로 적는다. 앱 내장 브라우저로 라이브 스택(s2, 20기)을 직접 확인했다.

## 3. UI·Monitor 대조

| 확인 | 결과 |
|---|---|
| UI 엔티티 수 | 21 (UAV 20 + GCS 1). 실제 상태와 일치 |
| UI 시각·프레임 | T 00:01:38.0 / F 4902 → 프레임 ≈ 50/s. 실제와 일치 |
| 일시정지 | 버튼이 `재개`로 바뀌고 상태 `정지`. 2 s 뒤에도 T·F 불변 |
| 재개 | 상태 `실행`, 시간 진행 재개 |
| 배속 ×5 | 5 s 동안 sim 5.2 s만 진행. 반응 없음 (QA-009) |
| Monitor | 연결됨, 계약 0.8.0, `실행 · 실시간 · 50 Hz · ×1.00 · qa-s2-swarm20`, 엔티티 트리 21개 일치 |
| Monitor 통계 | 이 시나리오는 링크 트래픽이 거의 없어 표가 0이다. 트래픽이 많은 상황의 표시 정확성은 확인하지 못했다(§7) |

## 4. 결함

심각도는 치명/높음/보통/낮음이다. 담당 WP는 추정이다.

### 4.1 WP별·심각도별 요약

| WP | 높음 | 보통 | 낮음 |
|---|---|---|---|
| WP1 Core | QA-001 | QA-003, QA-007 | |
| WP3 Agent | QA-002 | QA-004, QA-005 | |
| WP4 Datalink | | | QA-011 |
| WP5 Bridge/UI | | | QA-009, QA-010 |
| WP7 Logger | | QA-006 | QA-008 |
| 치명 | 없음 | | |

### QA-001 — NaN 초기 위치 시나리오가 적재되어 truth에 NaN이 퍼진다
- 담당 WP1 Core / 높음 / TC-QA-012
- 재현: 정지·`LOADED` 상태에서 `uav-003.initial.position.lat_deg = NaN`인 시나리오를 Reset 뒤 `sim/ctrl/scenario`로 발행하고 Start.
- 기대: 적재 거부(`load rejected`), 상태·기존 엔티티 유지.
- 실제: 적재 수용. 첫 프레임부터 `uav-003`의 `truth/state`가 NaN.
- 로그: `[nan_inf] uav-003 frame 0: (nan, 127.39151909999998, 1200.0, 20.0, 0.0, 0.0)` (harness 관찰자)
- 비고: 엔티티 0개 시나리오도 수용(`entity_count=0`). 중복 ID·없는 airframe·`frame_hz=5`·없는 링크 프로파일은 수용 여부를 엔티티 수만으로 구분하지 못했다. 같은 검증 경로의 점검을 권한다.

### QA-002 — MA 매개변수 `k_p=inf` 한 건에 Agent 프로세스가 종료된다
- 담당 WP3 Agent / 높음 / TC-QA-016
- 재현: formation MA 기체(uav-002)에 `SetParams`로 `k_p = inf`(JSON `Infinity`) 전송.
- 기대: `range` 사유로 거부(음수·1e12·문자열·bool·null은 모두 거부되었다).
- 실제: Agent가 종료 코드 1로 죽는다. 20기 전체가 제어를 잃는다.
- 로그: `agent(code 1)`. 같은 시험에서 `k_p=-5`, `1e12`는 `ma param 'k_p' rejected (range)`로 정상 거부.
- 비고: 이 경우를 마지막에 두었으므로 `NaN`은 확인하지 못했다. dynamics 쪽은 NaN·inf·음수·0이 모두 `range`로 거부되었다. MA 경로의 비유한 값 검사가 빠져 있다.

### QA-003 — 비유한·비정상 rate가 Core에서 수용된다
- 담당 WP1 Core / 보통 / TC-QA-010, 012
- 재현: Reset 뒤 `Start(lockstep, rate=NaN)` 또는 `rate=-3.0`. 실행 중 `SetRate(0, -1, NaN, inf, 1e9)`.
- 기대: 거부하거나 유한한 범위로 제한(`Start(realtime, rate=5)`는 1.0으로 제한되었다).
- 실제: 모두 수용. `status.rate_target`에 NaN·inf·음수가 그대로 나타난다. 프로세스는 살아 있다.
- 로그: `[swarm_core] start mode=RUN_MODE_LOCKSTEP hz=50 rate=nan seed=1`
- 비고: 이후 진행 속도는 확인하지 않았다. `hz=0`은 50으로 대체되어 수용된다. `hz=10`·`5000`은 거부된다.

### QA-004 — lockstep 중 이탈한 Agent가 재합류해도 진행이 재개되지 않는다
- 담당 WP1 Core(또는 WP3) / 보통 / TC-QA-020
- 재현: lockstep 실행 중 Agent 프로세스 종료 → 12 s 대기 → Agent 재기동.
- 기대: 장벽 대기 후 재합류 시 재개(DEC-037은 첫 틱 전 지각 참여를 정의한다. 실행 중 재합류는 명시가 없다).
- 실제: 이탈 중 정지(149→149)는 정상이다. 재합류 뒤에도 frame 149에서 멈춘다. Reset + Start로만 복구된다(frame 104).
- 비고: 첫 틱 전 지각 참여는 정상이다(frame None→111). 실행 중 재합류를 지원할지는 §6 항목이다. 지원 대상이 아니면 문서에 명시해야 한다.

### QA-005 — 잘못된 임무 값이 일관되지 않게 처리된다
- 담당 WP3 Agent / 보통 / TC-QA-014
- 재현: 임무 명령에 다음 값을 넣는다.
  - 수용(ACCEPTED→EXECUTING): `alt=inf`, `alt=-값`, `alt=100 km`, 지도 밖 좌표, 위경도 0, `racetrack axis=NaN·999`, `hold radius=1e9`, 경로 점 500개
  - 무응답(REJECTED 없음): `lat=200`, `lon=NaN`, 빈 task_id, 없는 엔티티, 경로 NaN, `radius=NaN`
  - 거부(사유 있음): 빈 경로, `radius<=0`, `leg_length<0`, 빈 task, `strike`
- 기대: 비유한·범위 밖 값은 일관되게 `REJECTED(사유)`.
- 실제: 위와 같음. 기체 종료나 이상 이동은 없었다(최대 이동 1442 m). `raceLeg0`은 ACCEPTED만 오고 EXECUTING이 없다.
- 로그: `qa-bad-altInf:ACCEPTED, EXECUTING, CANCELLED(preempted)`

### QA-006 — Logger 메모리가 부하에 따라 계속 늘어난다
- 담당 WP7 Logger / 보통 / TC-QA-006~009, 023
- 관찰(RSS): 20기 realtime 10분 27.8→39.5 MB(후반 +5.0 MB). 50기 26.9→60.9 MB. 100기 25.9→91.6 MB. 100기 flocking 30 s에 25.6→313.2 MB(후반 +128.8 MB).
- 기대: 쓰기 큐 상한 안에서 안정.
- 실제: 부하와 시간에 비례해 증가. 원인(큐 적체 대 단순 버퍼)은 판별하지 못했다. debug 빌드 기준이다.

### QA-007 — `msvc-release`가 링크되지 않는다
- 담당 WP1 Core 또는 빌드(WP0) / 보통
- 재현: `cmake --preset msvc-release` → 빌드.
- 실제: 링크 단계에서 실패. 세션 초반에 확인했으나 오류 전문은 보존하지 못했다(`qa_bld.log`에 남지 않음). 담당자가 재현해야 한다.
- 영향: 성능 시험이 모두 debug 빌드 값이다. 100기 flocking의 0.22배는 release에서 달라질 수 있다.

### QA-008 — 고배속 재생에서 truth 프레임이 줄어든다
- 담당 WP7 Logger / 낮음 / TC-QA-021
- 같은 기록(truth 프레임 약 2011)을 재생: 0.5배·1배 1970, 4배 1942, 20배 1849 프레임이 관찰자에 도착.
- 기대: 배속과 관계없이 도착 프레임 동일(재생 쪽 유실이 없으면). 수신 측 한계일 수도 있다.

### QA-009 — UI 배속 버튼이 realtime에서 무반응이다
- 담당 WP5 UI / 낮음 / UI 점검
- 재현: 실시간 모드 실행 중 UI에서 `×5` 클릭.
- 기대: 적용되거나 비활성/안내 표시.
- 실제: 5 s 동안 sim 5.2 s 진행(×1 그대로). 버튼은 눌리고 오류 표시는 없다. realtime에서 rate가 고정이라면(DEC-005) 비활성이 맞다.

### QA-010 — `swarm-bridge --help`가 cp949 콘솔에서 비정상 종료한다
- 담당 WP5 Bridge / 낮음
- 재현: 한국어 Windows 콘솔에서 `swarm-bridge --help`.
- 실제: 도움말 문자열 인코딩 오류로 종료. 환경변수 `PYTHONIOENCODING=utf-8`이면 정상.

### QA-011 — 명령 홍수 동안 프레임 진행이 크게 떨어진다
- 담당 WP4 Datalink / 낮음 / TC-QA-015
- 재현: 20기에 10 s 동안 299,349건의 임무 명령 전송.
- 실제: 프로세스는 모두 생존. 홍수 중 10 s 동안 프레임이 181→313(≈13 Hz)만 진행, overrun 25→71. 링크 결과 DROPPED 512,342(큐 넘침). 마지막 명령의 응답은 없다. 보호·속도 제한이 없다는 관찰이며, 요구가 없으면 결함이 아니다.

## 5. 범위 밖으로 확인된 Core 한계

시험 설계에서 확인된 한계다. 결함으로 분류하지 않고 §6에서 결정을 요청한다.

- Detection 메시지를 만들지 않는다. 센서 FOV·거리·가시선 판정(DEC-018)이 동작하지 않는다.
- 무장·발사·도달 논리가 없다(DEC-019). `truth/event/kill` 외 교전 이벤트가 없다.
- `truth/event/jam_zone` 발행자가 없다. 시험이 직접 발행해 Datalink 반응(JAMMED)을 확인했다.
- `SENSOR` 고장은 기록만 하고 효과가 없다.
- dof5/dof6은 미지원이다.

## 6. 결정 확인 필요

| # | 항목 | 확인할 점 |
|---|---|---|
| D-1 | 교전·탐지·재밍 구역 생성 미구현 | 1차 범위인지, 어느 WP가 언제 구현하는지 (DEC-017~019) |
| D-2 | SENSOR 고장 효과 없음 | 효과 정의가 필요한지 |
| D-3 | dof5/dof6 시나리오 적재 시 Core 종료(코드 1) | 거부 후 `LOADED` 유지가 맞는지 |
| D-4 | lockstep 중 참여자 재합류 | 지원 범위(QA-004) |
| D-5 | realtime에서 SetRate 무시 | UI에서 비활성으로 보일지 (QA-009) |
| D-6 | `assignee` 비움 → 전체 기체 수행(19기 응답) | 의도된 방송인지 |
| D-7 | 중복 `task_id` 재전송 시 ACCEPTED가 두 번 | 멱등 처리인지 재할당인지 |
| D-8 | KILL 후 `alive=False`가 고장 해제와 무관하게 유지 | 영구 사망이 맞는지 |
| D-9 | Datalink 지연·지터로 TaskStatus 순서가 뒤바뀜 | 기대 동작이며 결함이 아님 |

## 7. 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| release 빌드 성능 | `msvc-release` 링크 실패 (QA-007). 모든 속도 수치는 debug 값이다 |
| Agent CPU·메모리 | 표본이 `uv` 래퍼 프로세스를 가리켜 0.0%로 나온다. Agent 자체의 추세는 모른다 |
| 탐지·교전·재밍 구역 동작 | Core 미구현(§5) |
| MA `NaN` SetParams | `inf`에서 Agent가 죽어 뒤 케이스를 실행하지 못했다 |
| Monitor 통계의 정확성 | 이 시나리오는 트래픽이 거의 없다. 트래픽 표·시퀀스 타임라인을 s3·flock 부하로 대조하지 못했다 |
| UI 명령 전송·고장 표시 | 일시정지·재개·배속만 확인했다. 선택·MoveTo 등은 TC-INT-003 범위 |
| 수백 대 이상 | OPN-034와 같은 한계. 100기까지만 시험 |
| 시험 환경 | Linux·MinGW 프리셋은 시험하지 않았다 |

## 8. 이미 알려진 항목

lockstep 시나리오 재발행과 CLI `--mode/--rate` 재정의는 dcc58d8에서 고쳐졌다. 이 시험은 수정을 재확인했다(TC-QA-011, 020의 지각 합류). 새 결함으로 보고하지 않는다.

## 9. 재시험 (2차, 2026-11-02)

시험 대상은 wp0-contracts에 WP1(cddd678)·WP3(a20cd4a)·WP5(73baee1) 수정이 병합된 상태이다(DEC-038). Core를 포함해 `msvc-debug`로 다시 빌드했다. release 빌드(QA-007)는 제외했다.

### 9.1 회귀 시험

| TC | 1차 | 2차 | 판정 근거 |
|---|---|---|---|
| TC-QA-010 | 통과 | 통과 | 비정상 rate가 거부된다(QA-003 수정 확인) |
| TC-QA-012 | 불합격 | 통과 | NaN 초기 위치·dof5/6·빈 시나리오는 적재 거부 후 Core 생존(QA-001, D-3 수정 확인) |
| TC-QA-013 | 불합격 | 통과 | 기준을 바꿨다. 순서 뒤바뀜(D-9, DEC-038 (8))을 허용하고 "기체당 실행 중 임무 1개 이하"와 간격을 둔 마지막 명령의 도달·ACCEPTED로 판정 |
| TC-QA-014 | 통과(비일관) | 불합격 | 경로 NaN(`routeNaN`)·`hold radius=NaN`(`holdRNaN`)이 응답 없이 무시된다(QA-014). 나머지 값은 REJECTED(사유)로 일관(QA-005 대부분 수정). 빈 `assignees` 거부, 중복 `task_id` 교체 확인(D-6, D-7) |
| TC-QA-015 | 통과 | 불합격 | 홍수 후 lockstep이 영구 정지한다(QA-012). 2회 모두 재현 |
| TC-QA-016 | 불합격 | 통과 | MA `k_p`에 `inf`·`NaN`·음수·1e12 모두 `range`로 거부, Agent 생존(QA-002 수정 확인) |
| TC-QA-020 | 불합격 | 통과 | 기준 변경(DEC-038 (4)). Agent 이탈 중 정지, Core 로그 `waiting for frame done: agent-0`, Reset+Start로 복구 |
| QA-009 | | 수정 확인 | realtime에서 UI 배속 버튼이 비활성이다 |
| QA-010 | | 수정 확인 | cp949 콘솔에서 `swarm-bridge --help` 정상 |

### 9.2 새 시험

| TC | 내용 | 결과 | 비고 |
|---|---|---|---|
| TC-QA-024 | 결정성 추가. 시드 7·20261104, s3 불완전 링크, 각 2회 | 불합격 | 같은 시드인데 링크 DROPPED 수가 다르고 궤적이 다르다(QA-013). 손실 없는 시나리오는 1차 TC-QA-022에서 결정적 |
| TC-QA-025 | Agent 프로세스 자체 CPU·RSS(50기 realtime 90 s, python 자식 합산) | 통과 | Agent CPU 평균 63%·최대 119%, RSS 4.5→72.7 MB(후반 -0.1 MB), Core 평균 50%, Logger +8.8 MB(QA-006), Datalink +2.7 MB |
| TC-QA-026 | Monitor 통계 대 독립 집계(s3 라이브) | 통과 | 송신자별 건수·손실률·지연 평균이 독립 집계(`qa/link_count.py`)와 일치. 아래 참고 |
| TC-QA-027 | 임무 중 Core·Datalink 재시작과 UI 복구(realtime, s3) | 통과 | 아래 참고. UI의 끊김 표시 없음(QA-015) |
| UI 명령 | 선택·MoveTo·Hold·Racetrack·Route 전송(브라우저) | 통과 | 5종 모두 TaskStatus 수신. flocking 기체는 Route를 거부(D-10). 고장 표시는 시험하지 못함 |

TC-QA-026 참고:
- s3 40 s 창에서 송신자별 건수·손실률은 일치했다. 예: uav-011은 건수 650, 손실 0.76(QUEUE_OVERFLOW 444, OUT_OF_RANGE 50), 지연 평균 3.6 s.
- Monitor의 지연 p95가 독립 집계보다 크게 나온다. 히스토그램 구간 양자화로 보이며 정확한 원인은 확인하지 못했다.
- 시퀀스 타임라인은 s3에서 메시지 흐름이 표시된다. flocking 100기 부하에서는 대조하지 못했다.

TC-QA-027 결과:

| 단계 | 조작 | 관찰 |
|---|---|---|
| 1 | Core 종료 | UI의 T·F가 멈춘다. 연결 표시는 그대로 "연결"이고 정지·끊김 안내가 없다(QA-015) |
| 2 | Core 재시작 | UI가 새로고침 없이 새 실행(T 0부터)을 따라간다. 엔티티 14 유지 |
| 3 | Datalink 종료 | realtime에서는 Core가 계속 진행한다. UI T·F 정상 진행 |
| 4 | Datalink 재시작 | 링크 결과가 다시 발행된다(10 s에 PeerStatus 2586건, 송신자 4곳, 손실 사유 정상) |

```mermaid
sequenceDiagram
  participant U as UI
  participant B as Bridge
  participant C as Core
  participant D as Datalink
  Note over C: 종료
  Note over U: T·F 정지, 표시 없음
  Note over C: 재시작
  C->>B: clock·truth
  B->>U: T 0부터 갱신
  Note over D: 종료
  C->>B: 진행 유지
  Note over D: 재시작
  D->>B: link/outcome 재개
```

### 9.3 새 결함

#### QA-012 — 명령 홍수 후 lockstep이 영구 정지한다
- 담당 WP4 Datalink(원인 추정) / 높음 / TC-QA-015
- 재현: lockstep 2배속, 20기에 10 s 동안 약 41만 건의 임무 명령을 보낸다.
- 기대: 홍수 뒤 프레임 진행 재개(1차 시험에서는 회복했다).
- 실제: 프레임 271→277에서 멈춘 채 150 s 안에 회복하지 못한다. Core 로그는 `waiting for frame done: datalink-0 (frame 278)`이다. Datalink RSS는 약 2.3 GB까지 늘었다. 2회 모두 재현.
- 비고: 링크 결과 DROPPED 234,465, DELIVERED 1,812. 큐 적체로 `frame_done`을 못 내는 것으로 보인다. 확인하지 못했다.

#### QA-013 — 불완전 링크에서 같은 시드의 결과가 달라진다
- 담당 WP4 Datalink 또는 WP1 Core / 보통 / TC-QA-024
- 재현: `qa_s3_link`를 같은 시드로 lockstep에서 2회 실행해 비교.
- 기대: DEC-005의 결정성(손실 없는 시나리오는 최대 차이 0).
- 실제: 시드 7은 최대 1.97 m, 시드 20261104는 최대 30.8 m 차이. 링크 DROPPED 수와 총 프레임 수도 다르다.
- 비고: 링크 손실·지터 난수가 시드 외 요인(실행 순서·벽시계)에 의존하는 것으로 보인다. 확인하지 못했다. 결정성을 보장해야 하는 범위에 불완전 링크를 포함할지는 §9.5 항목이다.

#### QA-014 — 경로·hold 반경의 NaN이 응답 없이 무시된다
- 담당 WP3 Agent / 낮음 / TC-QA-014
- 재현: 경로 점에 NaN을 넣은 Route, `hold radius=NaN`.
- 기대: 다른 비정상 값처럼 `REJECTED(사유)`.
- 실제: TaskStatus가 오지 않는다. 기체 이동 변화 없음.
- 비고: QA-005의 나머지 항목(`alt=inf`, 범위 밖 좌표, `radius<=0` 등)은 REJECTED로 바뀌었다.

#### QA-015 — Core가 죽어도 UI가 끊김을 표시하지 않는다
- 담당 WP5 UI / 낮음 / TC-QA-027
- 재현: 실행 중 Core 프로세스 종료.
- 기대: 시계 정지·연결 끊김 표시.
- 실제: T·F가 멈추고 연결 표시는 "연결" 그대로. 사용자가 정지를 알아보기 어렵다.

### 9.4 갱신된 결정 확인 항목

| # | 상태 | 비고 |
|---|---|---|
| D-3 | 해결 | dof5/6은 거부 후 Core 생존(DEC-038 (2)) |
| D-4 | 해결 | 재합류 미지원, Reset+Start(DEC-038 (4)). 시험 기준을 바꿨다 |
| D-5 | 해결 | UI 배속 비활성(QA-009) |
| D-6 | 해결 | 빈 `assignees` 거부 |
| D-7 | 해결 | 중복 `task_id`는 교체 |
| D-8 | 확인 | KILL 후 `alive=false` 유지(DEC-038 (7)) |
| D-9 | 확인 | 순서 뒤바뀜은 기대 동작(DEC-038 (8)) |
| D-10 | 신규 | flocking MA는 Route를 `unsupported task route`로 거부한다. UI는 선택한 기체가 flocking이어도 Route 전송을 막지 않고 안내하지 않는다. 의도한 제한인지 확인 필요 |
| D-11 | 신규 | QA-013. 불완전 링크 시나리오에서 같은 시드 결과 동일을 요구하는지(DEC-005) |

### 9.5 2차에서 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| release 빌드 | 범위 제외(QA-007) |
| flocking 100기 부하의 Monitor 통계 대조 | 시도하지 않았다. s3에서만 대조 |
| UI의 고장 표시 | 시험하지 않았다 |
| 이탈 후 Datalink 재시작의 lockstep 영향 | realtime에서만 시험. lockstep에서 Datalink 이탈은 시험하지 않았다 |

## 10. 3차 시험 (2026-11-03)

2차 수정(QA-006·007·012·013·014·015, D-10, DEC-039·040)이 병합된 wp0-contracts를 병합하고 debug·release를 처음부터 빌드해 재시험했다. 시험 환경은 `msvc-debug`(전체 스위트)와 `msvc-release`(성능·QA-006·008·028)다. 새 결함은 QA-016부터 번호를 붙였다.

### 10.1 회귀 결과

| TC | 결과 | 비고 |
|---|---|---|
| TC-QA-001~013 | 통과 | |
| TC-QA-014 | 통과 | QA-014 수정 확인. NaN 경로·hold 반경이 `REJECTED`로 응답한다. 시험이 BURST_LOSS로 명령을 놓치던 결함이 있어 최대 4회 재전송으로 고쳤다 |
| TC-QA-015 | 통과 | QA-012 수정 확인. 10 s 동안 429,694건을 보낸 뒤 2 s 안에 프레임 진행이 재개된다 |
| TC-QA-016~023 | 통과 | TC-QA-022(waypoint MA 결정성) 포함. QA-006 RSS는 Logger 27.0→27.2 MB(10분) |
| TC-QA-024 | 불합격 | QA-016. waypoint MA는 결정적이지만 flocking/P2P 기체는 같은 시드에서 궤적이 다르다 |
| TC-QA-025 | 통과 | |
| TC-QA-026 | 미실시 | s3는 2차에서 일치. 이번에는 flocking 100기 부하 대조를 시도했으나 QA-017로 창을 맞추지 못했다 |
| TC-QA-027 | 통과 | 브라우저로 Core 종료·재시작을 다시 확인 |
| TC-QA-028 (신규) | 통과 | lockstep 중 Datalink 이탈·재기동 |
| TC-QA-029 (신규) | 해석 | QA-008 재생 판별 스크립트 `qa/qa008_replay.py` |

### 10.2 수정 확인

| 항목 | 확인 |
|---|---|
| QA-006 Logger 메모리 | psutil 측정 RSS 27.0→27.2 MB(10분). 증가 없음 |
| QA-007 release 빌드 | `msvc-release` 빌드와 실행 정상 |
| QA-012 명령 홍수 | 위 TC-QA-015. 회복 확인 |
| QA-013 lockstep 수신 결정성 | 일부만 수정됨. QA-016 참고 |
| QA-014 NaN 거부 | 통과 |
| QA-015 Core 정지 표시 | Core 종료 시 붉은 배지 "시뮬레이터 응답 없음", 재시작 후 자동 복구 |
| D-10 flocking Route | 항로 편집기가 "flocking 기체 4대는 항로를 지원하지 않아 거부될 수 있다"를 안내한다. 전송은 막지 않는다 |

### 10.3 새 결함

#### QA-016 — flocking/P2P 기체의 같은 시드 궤적이 달라진다 (QA-013 부분 수정)
- 담당 WP3 flocking 또는 WP4 P2P / 높음 / TC-QA-024
- 재현: `qa_s3_link`를 같은 시드로 lockstep에서 2회 실행해 비교(`qa/diag_determinism.py`).
- 기대: DEC-005·DEC-040의 결정성.
- 실제:
  - 시드 7: 불일치 8478건, 최대 1.296 m. 엔티티별로는 0.13~0.58 m 차이가 프레임 51~71에서 시작한다.
  - 시드 20261104: 불일치 8422건, 최대 0.393 m.
  - `qa_s6_load100_flock`: 약 1e-4 m.
  - waypoint MA 기체는 모두 일치한다.
- 비고: 2차의 최대 30.8 m에서 크게 줄었다. flocking/P2P 경로에 남은 비결정 요인(이웃 상태 수신 순서나 시각)으로 추정한다. 확인하지 못했다.

#### QA-017 — flocking 100기 부하에서 Monitor의 링크 지연이 계속 늘어난다
- 담당 WP5 Bridge/Monitor / 보통 / TC-QA-026
- 재현: s6 flocking 100기를 Bridge 경유(`?source=bridge&url=ws://127.0.0.1:8765/bus`)로 Monitor에 연결.
- 기대: 실제 링크 지연(수 초 이하)과 비슷한 값.
- 실제: "링크 지연 77.6 s"가 표시되고 83.5 s, 96.4 s로 계속 늘어난다. link 이벤트의 일부만 처리하는 것으로 보인다. 누적 손실률은 Monitor 5.7%, 독립 집계 3.34%로 창이 달라 대조하지 못했다. 시퀀스 타임라인은 "0건".
- 비고: 처리량을 넘는 이벤트를 버리거나 밀리는 방식을 확인하지 못했다.

#### 관찰 — UI에 고장 표시가 없다 (낮음)
ENGINE·GCS_LINK_CUT·KILL을 주입해도 UI에 고장 표시가 없다. 속도 12.0 m/s, 명령 가능 기체 수 12→11처럼 간접으로만 보인다.

### 10.4 성능: release 대 debug와 DEC-040

배속 배수(1.0 = 실시간)다.

| 시나리오 | debug | release | 1차 debug |
|---|---|---|---|
| 50기 lockstep 2배속 | 1.41x | 1.42x | 1.57x |
| 100기 lockstep 1배속 | 0.93x | 0.97x | 0.93x |
| 100기 flocking | 0.26x | 0.45x | 0.22x |

- release 프레임 오버런은 906 / 39 / 967건. release의 Datalink CPU는 lockstep 시나리오에서 3.6~4.4%로 내려간다. flocking에서는 Datalink 105%, Agent 182%.
- Python Agent가 병목이라 release는 Core·Datalink CPU만 줄인다.
- DEC-040 영향: 50기 2배속에서만 1.57→1.41~1.42로 소폭 느려졌다. 나머지는 같거나 빠르다. Agent가 Datalink FrameDone을 기다리는 비용으로 보인다.

### 10.5 QA-008 판별(재생 쪽인가 관찰 쪽인가)

`rec.mcap`의 truth/state는 2018개다. 재생기는 모든 배속에서 98,504건을 발행하고 skipped는 0이다. 수신 쪽 프레임 수는 배속과 수신 부하에 따라 줄어든다.

| 배속 | 가벼운 수신기(개수만) | Observer(전체 처리) | 비고 |
|---|---|---|---|
| 1x | 1995 | 1995 | 첫 프레임 22. 앞 23개는 구독 준비 경쟁으로 보인다 |
| 4x | 1908 | 1863 | |
| 20x | 957 | 550 | 중간 누락 334 |
| 100x | 0 | 0 | 이전 실행 |

판정: 손실은 재생기의 발행이 아니라 전달·수신 쪽에서 생긴다. 재생기에 속도 조절이나 배압이 없다. 설계 한계로 보고한다. 배속이 높은 재생에서 관찰자가 값을 놓치는 것은 이 때문이다.

### 10.6 TC-QA-028 — lockstep 중 Datalink 이탈·재기동

- s2를 lockstep 2배속으로 시작하고 프레임 200을 넘긴 뒤 Datalink를 종료했다.
- 진행이 멈추고(2프레임 이내) Core 로그에 `waiting for frame done: datalink-0 (frame 247)`가 남는다.
- Datalink를 재시작해도 진행은 재개되지 않는다(DEC-038 (4), 재합류 미지원과 일치).
- Reset+Start로 복구되고 20기가 다시 정상 진행한다.

### 10.7 결정 확인 항목

| # | 상태 | 비고 |
|---|---|---|
| D-10 | 확인 필요 | UI가 flocking 기체에 Route를 막지 않고 경고만 한다. 의도한 동작인지 확인 |
| D-11 | 확인 필요 | QA-016. flocking·P2P를 포함해 같은 시드 결과 동일을 요구하는지(DEC-005·DEC-040) |
| D-12 | 신규 | lockstep에서 Datalink가 이탈하면 Core가 무기한 대기한다(DEC-038 (4)). 타임아웃 후 오류 표시나 종료를 원하는지 |
| D-13 | 신규 | 재생에 속도 조절이 없어 고배속에서 수신자가 프레임을 놓친다(QA-008). 재생 모드의 요구 수준 확인 |

### 10.8 3차에서 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| flocking 100기 Monitor 통계 대조 | QA-017로 창을 맞출 수 없었다 |
| TC-QA-026 재실시 | s3는 2차에서 일치. 이번 차수에서 재실행하지 않았다 |
| release 전체 스위트 | release는 006·007·008·028과 성능만 실시했다. 전체 스위트는 debug |
| QA-016 원인 | 엔티티 단위 차이와 시작 프레임까지만 확인했다 |

## 11. 4차 시험 (2026-11-05)

wp0-contracts ad32860(DEC-041·042·043, QA-017 브리지 묶음 전달)을 병합해 Zenoh 포함 debug로 전체 스위트를 실시했고, 이어 efc38b2(DEC-044 송신 개수 장벽, 계약 0.10.0)를 병합해 `gen_proto.py`와 재빌드 뒤 QA-016 결정성과 처리 속도를 다시 쟀다. base_port는 47980 이상을 썼다.

### 11.1 회귀 결과 (ad32860, debug)

전체 26건 중 통과 25, 불합격 1(TC-QA-024). 불합격은 DEC-044 병합 뒤 통과로 바뀌었다.

| TC | ad32860 | DEC-044 후 | 비고 |
|---|---|---|---|
| TC-QA-001~023, 025, 027 | 통과 | — | 3차와 같다. TC-QA-023 Logger RSS +0.1 MB/10분 |
| TC-QA-024 | 불합격 | 통과 (53 s) | 아래 11.2 |
| TC-QA-026 | 불일치 | 재실시 안 함 | QA-018(아래 11.3). QA-017 수정 후에도 Monitor 값이 독립 집계와 다르다 |
| TC-QA-028 | 통과 | 통과 | 이탈 뒤 프레임 244→244 / 254→254 정지, Core 대기 로그 남음. `SimStatus.waiting_participants`는 미확인 |
| TC-QA-029 | 해석 | — | 20배속 수신기 1358, 관찰자 1082(3차 957 / 550). 재생기 발행은 전부, 수신 쪽 유실은 설계 한계 |
| TC-INT-009 | 통과 | — | 늦게 합류한 Agent가 시나리오를 읽고 프레임 1903까지 진행. p0-demo의 불합격은 재현되지 않았다 |

### 11.2 DEC-044 전후 비교 (QA-016)

`qa/diag_determinism.py`로 같은 시나리오·시드를 lockstep에서 2회 실행해 비교했다.

| 시나리오 | 불일치 엔티티 (전 → 후) | 첫 어긋남 | 최대 위치 차이 (전 → 후) | lockstep 속도 (후) |
|---|---|---|---|---|
| s3 시드 7 | 8478건 / 5897건 → 0/14 | 없음 | 1.296 m → 0.0000 m | 207.6, 218.9 프레임/s |
| s3 시드 20261104 | 8422건 / 6919건 → 0/14 | 없음 | 0.393 m → 0.0000 m | 233.5, 235.5 프레임/s |
| s6 100기 flocking 시드 7 (600프레임) | 약 1e-4 m → 0/101 | 없음 | 약 1e-4 m → 0.0000 m | 15.7, 14.8 프레임/s |

- 전은 3차(efbc15f)의 불일치 건수이고, ad32860에서는 s3 시드 7이 최대 0.003792 m(5897건), 시드 20261104가 0.008477 m(6919건)였다.
- DEC-044로 flocking/P2P 포함 세 시나리오 모두 같은 시드에서 완전히 같아졌다. QA-016은 해결로 판정한다.
- OPN-036은 사용자 결정 사항이라 건드리지 않았다.

처리 속도(배속 배수, 1.0 = 실시간)는 ad32860과 DEC-044 후가 거의 같아 장벽의 비용은 보이지 않는다.

| 시나리오 | 3차 debug | ad32860 | DEC-044 후 |
|---|---|---|---|
| 50기 lockstep 2배속 (TC-QA-006) | 1.41x | 1.58x | 1.61x (오버런 771) |
| 100기 lockstep 1배속 (TC-QA-007) | 0.93x | 0.92x | 0.92x (오버런 45) |
| 100기 flocking (TC-QA-008) | 0.26x | 0.25x | 0.27x (오버런 1500) |

병목은 여전히 Python Agent다. flocking에서는 Datalink CPU 평균 123%, Agent 130%, Logger 113%다. 세 시나리오 모두 프레임 갭 0.

### 11.3 새 결함

#### QA-018 — Monitor의 링크 손실률·지연이 독립 집계와 맞지 않는다 (QA-017 수정 후에도)
- 담당 WP5 Bridge/Monitor / 보통 / TC-QA-026
- 재현: s6 flocking 100기를 Bridge 경유(`?source=bridge&url=ws://127.0.0.1:48765/bus`)로 Monitor에 연결하고 `qa/link_count.py`와 같은 창에서 비교.
- 기대: 누적 손실률이 독립 집계와 같다.
- 실제: 독립 집계 손실률 2.30%, Monitor 4.3~5.0%. 평균 지연이 2~3 s와 68~73 s 사이를 오가고, 처리 중 비율 2~12%, 큐·버스트 비중이 달라 창이 맞지 않는다.
- 비고: QA-017(지연이 계속 늘어남)은 지연이 계속 증가하는 현상은 멈췄다. 표시값이 독립 집계와 다른 문제는 남아 있다. 원인은 확인하지 못했다.

### 11.4 요약표

| 구분 | TC / 결함 |
|---|---|
| 통과 | TC-QA-001~025(DEC-044 후 TC-QA-024 포함), 027, 028, TC-INT-009 |
| 불합격 | 없음 (TC-QA-026은 불일치로 QA-018) |
| 해석 | TC-QA-029 |
| 미확인 | `SimStatus.waiting_participants` 값, DEC-041 "응답 없음" UI 표시, DEC-042 재생 누락 표시, DEC-043 QoS 통일의 개별 확인 |
| 해결 | QA-016 (DEC-044), TC-INT-009 불합격 재현 불가 |
| 열림 | QA-018 |

### 11.5 결정 확인 항목

| # | 상태 | 비고 |
|---|---|---|
| D-11 | 해결 | DEC-044로 flocking·P2P 포함 같은 시드 결과가 동일해졌다 |
| D-12 | 부분 해결 | DEC-041로 5 s 뒤 대기 참가자를 SimStatus에 싣는다. 로그만 확인했고 종료·오류 처리는 여전히 정해지지 않았다 |
| D-13 | 확인 필요 | 재생 속도 조절이 없다. DEC-042가 누락 프레임 표시만 더했다 |
| D-14 | 신규 | TC-INT-009에서 정상 진행 중에도 "waiting for frame done" 로그가 주기적으로 남는다. 5 s 기준이 의도한 것인지 확인 |

### 11.6 4차에서 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| DEC-044 후 TC-QA-026 재실시 | 시간상 하지 않았다. QA-018은 ad32860 기준 |
| `waiting_participants` 필드 직접 확인 | Core 로그만 확인했다. 버스 구독이나 UI 표시는 확인하지 않았다 |
| release 전체 스위트 | debug만 실시 |

## 12. 4차 미확인 항목 확인 (2026-11-05)

§11.6에서 확인하지 못한 DEC-041·042·043을 e60ba45(bbd23c3 병합)에서 확인했다. e60ba45는 내 커밋 위의 fast-forward라 소스가 같아 다시 빌드하지 않았다.

### 12.1 결과

| 항목 | 결과 | 방법 |
|---|---|---|
| `SimStatus.waiting_participants` (DEC-041, IMP-CORE-020) | 통과 | TC-QA-030(신규). s2 lockstep 2배속 중 Agent 종료 |
| UI "참여자 응답 없음" 경고 (DEC-041) | 통과 | 브라우저(`?source=bus&bridge=ws://127.0.0.1:48765/bus`). lockstep 중 Agent 종료 |
| UI 재생 "누락 프레임" 표시 (DEC-042, IMP-UI-059) | 통과 | 브라우저. 기록을 4배속으로 재생 |
| 버스 QoS (DEC-043) | 간접 확인만 | 아래 12.2 |

### 12.2 상세

- TC-QA-030: 정상 진행 중에는 `waiting_participants`가 비어 있다. Agent를 종료하면 5.5 s 뒤 `['agent-0']`이 실리고, Reset 뒤 비워진다. 5 s 전에는 실리지 않았다. 두 번 실행해 통과했다(첫 실행의 FAIL은 시험이 Agent를 되살리지 않은 시험 쪽 문제였다).
- UI 경고: 상단 막대에 붉은 배지 "참여자 응답 없음: agent-0 — Reset 후 Start로 복구"가 나타난다. 리셋을 누르면 상태가 적재(T 0, F 0)로 돌아가고 배지가 사라진다.
- UI 재생 표시: "재생" 배지와 함께 "누락 프레임 383"이 표시된다. 같은 재생에서 기록된 `waiting_participants`도 경고로 다시 보인다. 20배속 재생은 몇 초 만에 끝나 화면에서 값을 읽지 못했다.
- DEC-043: Zenoh의 우선순위·혼잡 제어 플래그는 버스 밖에서 읽을 수 없어 직접 확인하지 못했다. 간접 증거로 TC-QA-015(명령 429,694건 홍수 뒤 2 s 안에 lockstep 재개), TC-QA-024(DEC-044 후 결정성 0 불일치), TC-QA-028·030(대기·복구)이 통과했다. 이들은 BLOCK 쪽 키가 혼잡에서 버려지지 않았음을 보이지만 DROP 쪽 키의 동작은 보이지 않는다.

### 12.3 결정 확인 필요

| # | 상태 | 비고 |
|---|---|---|
| D-12 | 부분 해결 유지 | 표시는 확인했다. 대기 후 종료·오류 처리는 정해지지 않았다(복구는 Reset+Start) |
| D-15 | 신규 | `ui/` 기본 브리지 주소는 8765이고 쿼리는 `bridge=`이다. 모니터는 `url=`이다. 두 앱의 파라미터 이름이 다르다 |

### 12.4 시험 환경 메모

- `qa/recovery_stack.py`가 lockstep 2배속으로 뜨도록 바꿨다(`qa/ui_lockstep.py`는 실행 중 스택을 lockstep으로 다시 시작하는 보조 스크립트).
- 시험 중 `qa-qc-943022` 빌드의 `swarm_core`·`swarm_datalink`가 base 47980(`scratchpad\448806a9616edee3\...\out18`)으로 남아 있었다. 내 시험이 아니다. 한 번 종료했으나 다시 떠 있어 다른 세션의 실행으로 보고 두지 않았다.

## 13. 5차 시험: QA-018 판정 (2026-11-05)

wp0-contracts ee0f234(IMP-CORE-021, IMP-MON-028 포함)를 fast-forward로 병합하고 debug를 다시 빌드한 뒤 TC-QA-026을 다시 실시했다. base_port는 48280(`qa/recovery_stack.py`)이다.

### 13.1 QA-018 판정

**재현 안 됨. ad32860 이후 해결로 기록한다.** 같은 시나리오에서 Monitor와 독립 집계가 손실률·평균 지연 모두 맞았다.

조건: s6 flocking 100기, lockstep ×2, Bridge 경유 Monitor(`?source=bridge&url=ws://127.0.0.1:48765/bus`), 브라우저 탭 전경. `qa/link_count.py`는 Datalink 엔드포인트에 직접 붙었다.

| 항목 | `link_count.py` | Monitor |
|---|---|---|
| 창 | 60.1 s | 창 시작 약 2 s 전에 연결, 읽은 시점은 시작 약 12 s 뒤(누적) |
| 집계 수 | PeerStatus 635,591건 | 49,999건/s (최근 5 s) |
| 손실률 | 1.905% (12,107건, 전부 BURST_LOSS) | 1.9% (전체 행) |
| 평균 지연 | 19.997 ms (p95 약 28.3 ms) | 20.0 ms (p95 32.8 ms) |
| 기체별 손실률 | 1.5~2.7% | 1.2~2.7%, 같은 경향 (uav-096 2.69% 대 2.6%, uav-055 2.7%) |

- 4차(ad32860)에는 독립 2.30% 대 Monitor 4.3~5.0%, 평균 지연 2~73 s였다. 지금은 지연이 20 ms로 안정하고 손실률 차이가 0.1%p 이내다.
- 재현 조건을 좁히지 못한 부분(미확인): 창이 60 s 하나뿐이다. 브라우저 탭을 뒤로 보냈을 때, 연결을 끊었다 다시 붙일 때, 5분 이상 긴 창은 시험하지 않았다. Monitor 표시는 연결 시점부터의 누적이고 독립 집계 창과 12 s 어긋나 있어 0.1%p 안팎의 차이는 이 어긋남 안이다.
- 시뮬레이션 속도는 100기 flocking에서 실효 0.19배로 느렸다(Python Agent 병목, 4차와 같다). Monitor "처리" 비율은 8.0%였다.

### 13.2 D-14 확인

IMP-CORE-021로 해결로 판정한다. 같은 실행(sim 00:17까지 진행)의 Core 로그에 "waiting for frame done"이 0줄이다. "waiting"이 들어간 줄은 시작 때의 "waiting for frames" 한 줄뿐이다. 프레임 진행 중 Monitor의 시뮬레이션 시각이 계속 올라갔다.

### 13.3 결과 요약

| 항목 | 결과 |
|---|---|
| TC-QA-026 | 통과 (손실률 1.905% 대 1.9%, 평균 지연 20.0 ms 대 20.0 ms) |
| QA-018 | 재현 안 됨, ad32860 이후 해결 |
| D-14 | 해결 (정상 진행 중 대기 로그 0줄) |

### 13.4 결정 확인 항목

| # | 상태 | 비고 |
|---|---|---|
| D-14 | 해결 | IMP-CORE-021 |
| D-12 | 부분 해결 유지 | 5차 범위 밖 |
| D-13 | 확인 필요 유지 | 재생 속도 조절 없음 |
| D-15 | 확인 필요 유지 | `ui/`는 `bridge=`, 모니터는 `url=` |

### 13.5 5차에서 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 탭 배경·재연결·장시간 창에서 QA-018 | 60 s 창 하나만 실시했다 |
| 스위트 전체 회귀 | 이번 요청 범위 밖이라 TC-QA-026만 실시했다 |
| release 빌드 | debug만 실시 |

## 14. 6차 시험: P5 종단 시험 (2026-11-05)

wp0-contracts 9ffbb9f(IMP-CORE-022, IMP-UI-060~065, IMP-SCN-010)를 fast-forward로 병합하고 debug를 다시 빌드했다. 시나리오는 `scenario/examples/p5_payload_demo_5.json`(시드 20261105, 50 Hz)이다. Zenoh 실버스에서 Core·Datalink·Agent·Bridge·UI를 실제 프로세스로 띄웠다. 근거 결정은 DEC-046·047·009·012·018이다.

### 14.1 방법

| 항목 | 내용 |
|---|---|
| 구동기 | `qa/p5_e2e.py`. `qa/harness.py`의 Stack·Observer를 확장했다. 관찰자가 truth·`truth/event/**`·`onboard/*/Detection\|SensorActivity\|StrikeActivity`·link 결과를 모은다 |
| Agent | `qa/p5_probe_agent.py`. 실제 `swarm_agent.cli`를 띄우되 flocking_basic을 QA 관찰용 MA로 바꾼다. flocking 동작은 그대로다. MS 포트(`ms.detections()`·`activities()`)로 받은 것을 세고, 지상 표적을 처음 탐지한 무장 기체가 MS 포트로 StrikeCommand를 낸다 |
| SENSOR 고장 | 탐지가 이어지는 기체 하나에 `sim/ctrl/cmd`로 SENSOR 고장을 주고 10 s(500 프레임) 뒤 해제한다 |
| lockstep | 같은 시드로 3회. l1은 고장 주입, d1·d2는 고장 없음. base_port 48300·48320·48340. 실효 배속 6.5~8.1배 |
| realtime | `qa/scenarios/qa_p5_near.json`. 예제를 그대로 쓰되 기체 출발점만 재밍 구역 남서 약 4 km로 옮겼다. 1배속, 고장 주입, Bridge와 UI(45173)를 붙이고 앱 내장 브라우저로 봤다. base_port 48360 |
| 재현 | `uv run python qa/p5_e2e.py --mode lockstep --out qa/out/p5/d1 --base-port 48320` (고장은 `--fault`, UI는 `--mode realtime --scenario qa/scenarios/qa_p5_near.json --bridge --ui`). 비교는 `--compare <A> <B> --upto <프레임>` |

```mermaid
flowchart LR
  C[Core<br/>Payload 판정] -- onboard/id/Detection --> A[Agent<br/>MS 포트]
  A -- onboard/id/StrikeCommand --> C
  C -- truth/event/** --> D[Datalink<br/>재밍 구역]
  C -- truth/** --> B[Bridge] --> U[UI]
  C -- truth/event/** --> O[QA 관찰자]
  D -- link 결과 --> O
  O -- sim/ctrl/cmd SENSOR 고장 --> C
```

### 14.2 결과 요약

| TC | 확인 항목 | lockstep | realtime | 판정 |
|---|---|---|---|---|
| TC-QA-031 | Detection이 Agent MS 포트에 도착 | 버스 11쌍과 MS 포트 11쌍의 건수가 모두 같다 | 통과. 10쌍 중 8쌍 같고 2쌍은 MS 포트가 12건 많다(관찰자가 시작 직후 12 프레임을 놓침) | 통과 |
| TC-QA-032 | SENSOR 고장 → Detection 중지·`active=false`, 해제 → 재개 | 통과 | 통과 (uav-002, 프레임 71~570) | 통과 |
| TC-QA-033 | StrikeCommand → Launch/Spawn → 이동 → Impact/Kill → alive=false | 1건 통과. 평지에서만 | 1건 통과 (27,575 발사 → 28,040 impact, 2,367 m) | 부분 통과 (실제 DEM 미확인, QA-022) |
| TC-QA-034 | JamZone → Datalink 구역 → 구역 안 링크 손실 | 통과. 구역 안 수신 27,121건이 모두 JAMMED | JAMMED 26,942건. 관찰자가 jam_zone 이벤트를 놓쳐 구역별 분류는 못 했다(QA-021) | 통과 |
| TC-QA-035 | 같은 시드 lockstep 2회의 truth·이벤트 동일 | 3회 중 2회는 같고 1회가 어긋남 | 해당 없음 | 불합격 (QA-019) |
| TC-QA-036 | UI 구역·궤적·영향 반경·센서 FOV 표시 (TC-UI-051) | 해당 없음 | 구역은 표시되나 발사 순간 렌더링이 멈춘다(QA-023). FOV 없음(QA-020) | 불합격 (QA-023, QA-020) |

### 14.3 TC-QA-031 탐지 → MS 포트

l1(고장 주입) 기준이다. 관찰자가 버스에서 본 Detection 건수와 관찰용 MA가 `ms.detections()`로 받은 건수가 (기체, 표적) 11쌍 모두 같다. d1·d2도 같다.

| 탐지 쌍 | 건수 | 최소 거리 (m) | 센서 |
|---|---|---|---|
| uav-001 > jam-site-01 | 4,381 | 1,425 | eo_wide 3 km |
| uav-002 > jam-site-01 | 7,974 | 1,424 | eo_wide 재정의 4.5 km |
| uav-003 > jam-site-01 | 6,978 | 1,849 | ir_generic 5 km |
| uav-004 > jam-site-01 | 3,972 | 2,622 | eo_narrow 8 km |
| uav-005 > jam-site-01 | 4,396 | 1,412 | eo_wide 3 km |
| uav-001·002·003·005 > tgt-003 | 252·149·110·251 | 2,452~2,604 | |
| uav-001·002 > wpn-uav-001-01 | 269·82 | 126·213 | 같은 편 생성 엔티티 |

- 최소 거리가 모두 각 센서의 최대 거리 안이다.
- 같은 편 기체끼리는 탐지가 없다. 모두 1,500 m 같은 고도이고 카메라가 아래를 향하므로 FOV 밖이다. 판정 코드는 같은 편을 거르지 않는다. 발사한 기체가 자기 생성 엔티티를 탐지한다(관찰 O-1).
- tgt-001·002와 air-001은 탐지되지 않았다. 표적 각본은 약 380 s 안에 끝나고, 군집은 sim 약 1,480 s에 목표점에 닿는다. 그때 표적이 FOV 밖에 있다. 시나리오 배치의 문제로 보며 결함으로 올리지 않았다.
- 지형 가림 판정: Core가 `--terrain-dem`을 지원하지 않아(QA-022) 평지(타원체)에서만 돌렸다. 가림이 생기는 경우를 확인하지 못했다.

### 14.4 TC-QA-032 SENSOR 고장

l1에서 uav-003이 jam-site-01을 탐지하는 중에 고장을 주었다.

| 구간 | 프레임 | 버스 Detection | SensorActivity | MS 포트 탐지 구간 |
|---|---|---|---|---|
| 주입 전 | ~52,468 | 220 | active=true | 52,250~52,469 |
| 고장 중 | 52,469~52,999 | 0 | active=false 531건 (매 프레임) | 없음 |
| 해제 후 | 53,000~ | 6,868 | active=true | 53,001~59,758 |

- 주입 다음 프레임부터 `active=false`이고 Detection이 0건이다. 해제한 프레임부터 다시 나온다. DEC-047 그대로다.
- MS 포트는 버스보다 한 프레임 늦게 받는다. 프레임 경계의 정상 지연이다.
- realtime에서는 시작 직후 uav-002에 고장을 주었다(프레임 71~570). 고장 중 500 프레임 모두 `active=false`이고 Detection 0건, 571부터 재개(6,047건)로 lockstep과 같다.
- realtime의 MS 포트 탐지 구간에는 1 프레임 빈틈이 몇 번 있다(예 3,554→3,556). 버스에는 빈틈이 없다. 실시간 프레임 묶음에서 Agent가 한 프레임을 건너뛴 것으로 보며 확인하지 못했다(관찰 O-3).

### 14.5 TC-QA-033 엔티티 수명 주기

lockstep 세 실행 모두 같은 순서였다.

| 프레임 | 사건 | 내용 |
|---|---|---|
| 82,543 | StrikeCommand | 관찰용 MA가 uav-001 sta1(agm_generic)로 tgt-003을 지정 |
| 82,543 | truth/event/launch, spawn | wpn-uav-001-01 생성. StrikeActivity LAUNCHED |
| 82,544~83,033 | 이동 | truth에 490 프레임 동안 있고 경로 2,501 m, 고도 1,500 → 287 m |
| 83,032 | truth/event/impact | 영향 반경 15 m, killed=[tgt-003]. StrikeActivity IMPACT(proximity) |
| 83,032 | truth/event/kill | tgt-003, cause=impact |
| 종료 | alive | tgt-003=false, wpn-uav-001-01=false, 나머지 true |

- 발사 기체는 25 m/s로 비행 중이었다. 명령을 낸 프레임에 바로 발사되었다(재시도 없음).
- 명령 거부 사유(out_of_range·lock_failed 등)는 이번 실행에서 나오지 않았다.
- 실제 DEM 지형에서는 확인하지 못했다(QA-022). 평지에서만 확인했다.
- AAM(공중 표적)과 FPV는 탐지가 없어 발사하지 않았다. realtime에서도 같은 순서였다(27,575 launch·spawn → 466 프레임 이동 2,367 m → 28,040 impact·kill, tgt-003 alive=false).
- 시나리오의 `require_approval` 승인 흐름은 확인하지 못했다. StrikeCommand를 내는 MA가 저장소에 없다(관찰 O-2).

### 14.6 TC-QA-034 재밍 구역과 Datalink

d2 기준이다. 관찰자가 frame 0의 `truth/event/jam_zone`(jam-site-01, 37.55/128.617, 반경 3,000 m, 고도 제한 없음)을 받았다. 링크 결과를 수신 기체가 그 프레임에 구역 안에 있었는지로 나눴다(수평 거리 기준).

| 분류 | DELIVERED | BURST_LOSS | JAMMED |
|---|---|---|---|
| 수신 기체가 구역 안 | 0 | 0 | 27,121 |
| 송신 기체만 구역 안 | 6,965 | 140 | 15 |
| 둘 다 구역 밖 | 172,435 | 3,463 | 17 |

- 구역 안 수신은 모두 JAMMED이다. 송신 기체만 구역 안이면 정상 전달된다. DEC-028(수신 측 판정)과 DEC-009 그대로다.
- 구역 밖으로 분류된 JAMMED 32건(0.12%)은 구역 경계를 지나는 프레임으로 추정한다. 관찰자 위치와 Datalink 판정 시각이 한 프레임 안에서 어긋날 수 있다. 확인하지 못했다.
- d1의 분류 결과는 d2와 같다. 기체마다 구역 안 프레임이 약 13,550이다.
- l1의 관찰자는 Core보다 먼저 붙였는데도 jam_zone 이벤트를 받지 못했다. JamZone이 상태가 바뀔 때만 한 번 나와서 늦게 붙은 구독자는 구역을 모른다(QA-021).
- realtime 실행은 JAMMED 26,942건이 났다. 그러나 관찰자가 jam_zone 이벤트를 받지 못해 구역별로 나누지 못했다. 같은 실행의 UI는 구역을 받았다(Core 시작 전 연결).

### 14.7 TC-QA-035 lockstep 결정성

| 비교 | 공통 표본 (프레임 이전) | 불일치 | 최대 차이 | 처음 어긋난 프레임 |
|---|---|---|---|---|
| l1 대 d1 (고장 주입 전, 52,000까지) | 570,988 | 0 | 0 | 없음 |
| l1 대 d2 (52,000까지) | 570,988 | 202,845 | 0.0002 m | 11,427 (uav-001) |
| d1 대 d2 (84,000까지) | 약 1,000,000 | 363,335 | 0.0020 m | 11,427 (uav-001) |

- 이벤트 종류와 프레임(launch·impact 82,543·83,032)은 세 실행이 같다. spawn 이벤트의 바이트가 d1과 d2에서 다르다. 생성 위치가 mm 단위로 다르기 때문이다.
- 프레임 11,427(sim 228 s)은 탐지·명령이 하나도 없던 때다. 그때까지 Payload가 낸 것은 SensorActivity뿐이다. 어긋남이 Payload 경로에서 생겼다고 볼 근거가 없다(QA-019).

### 14.8 TC-QA-036 UI 표시 (TC-UI-051)

realtime 실행에 앱 내장 브라우저(`http://localhost:45173/?source=bus&bridge=ws://127.0.0.1:48765/bus`)를 붙였다. 브라우저를 Core 시작 전에 연결했다.

| 표시 | 결과 |
|---|---|
| 재밍 구역 | 표시된다. jam-site-01 위치에 반투명 붉은 원과 "재밍 jam-site-01 · 0 m~상한 없음" 표지. 기체가 원 안에 있다 |
| 생성 엔티티 궤적·영향 반경 | 확인하지 못했다. 발사 순간(sim 551 s) "An error occurred while rendering. Rendering has stopped." 대화 상자가 뜨고 지도가 멈췄다(QA-023) |
| 새로 고침 뒤 | 렌더링은 돌아오지만 재밍 구역 원이 사라진다(QA-021). 생성 엔티티는 이미 없어졌고 tgt-003이 회색으로 표시된다 |
| 센서 FOV | 표시되지 않는다. UI는 `swarm/<gcs>/rx/ms/SensorActivity`를 읽는데 이 키를 내는 프로세스가 없다(QA-020) |

### 14.9 새 결함

#### QA-019 — P5 시나리오 lockstep 같은 시드 궤적이 mm 단위로 달라진다
- 담당 WP4 Datalink (계약 보완 WP0) / 보통 / TC-QA-035, TC-QA-037
- 상태: 원인 확인(§15), 수정 대기 (D-18)
- 상태: 해소 (DEC-054, IMP-LNK-022). §17.3 TC-QA-041
- 재현: `p5_payload_demo_5`를 lockstep으로 같은 시드에서 3회 실행하고 `--compare`로 비교.
- 기대: DEC-005·DEC-044의 결정성. 4차(§11.2)에서 flocking·P2P 포함 시나리오는 완전히 같았다.
- 실제: 3회 중 d2만 프레임 11,427부터 다섯 기체가 차례로(11,427~11,434) 어긋난다. 차이는 끝까지 커져 최대 2 mm이다. 이벤트 순서·프레임은 같다.
- 비고: 이 시나리오는 4차 시나리오와 달리 Payload(매 프레임 SensorActivity 5건)와 BURST_LOSS가 함께 있다. 어긋나기 시작한 프레임 주변의 링크 결과를 저장하지 않아 원인을 좁히지 못했다.

#### QA-020 — UI 센서 FOV의 입력 키를 내는 곳이 없다
- 담당 WP0 계약(키·중계 경로) / 보통 / TC-QA-036
- 재현: P5 시나리오를 realtime으로 돌리고 UI를 Bridge로 연결.
- 기대: TC-UI-051의 센서 FOV 표시.
- 실제: Core는 `onboard/<id>/SensorActivity`를 낸다. Agent는 이를 MS 포트로만 받는다. UI는 `swarm/<gcs>/rx/ms/SensorActivity`(Datalink를 거친 GCS 수신)를 읽는다. 둘을 잇는 중계가 없다. 목 소스에서만 FOV가 나온다.
- 비고: WP5 쪽지의 요청 1과 같은 내용이다. 누가 보낼지(MA가 MS로 보고, Agent가 자동 중계, UI가 onboard 직접 구독)는 결정이 필요하다(D-16).
- 상태: 해소 (DEC-051, IMP-AGT-029). §16.3 TC-QA-038

#### QA-021 — 늦게 붙은 구독자는 재밍 구역을 받지 못한다
- 담당 WP0 계약 / WP1 Core(Payload) / 보통 / TC-QA-034
- 재현: Core 시작 뒤 관찰자나 UI를 연결. 또는 Core 시작 직전에 연결.
- 기대: 구역이 있는 동안 새 구독자(UI, Monitor, 다시 시작한 Datalink)도 구역을 안다.
- 실제: JamZone은 상태가 바뀔 때만 한 번 나온다. l1의 관찰자는 Core보다 먼저 붙였는데도 Zenoh 탐색이 끝나기 전에 frame 0 이벤트가 지나가 받지 못했다. d1·d2는 받았다. realtime에서는 Core 시작 전에 연결한 UI는 받았지만 관찰자는 받지 못했다. UI를 새로 고치면 구역 원이 사라진다.
- 비고: Datalink가 재시작하면 구역 안 링크가 손실되지 않을 것으로 보인다. 확인하지 못했다. WP5 쪽지 요청 2와 같다.
- 상태: 해소 (DEC-052, IMP-CORE-024). §17.4 TC-QA-042

#### QA-022 — Core에 DEM 지형 로더가 없다
- 담당 WP1 Core / 높음 / TC-QA-031·033
- 재현: `sim_core --terrain-dem <파일>`.
- 기대: DEC-016 한반도 저해상도 지형을 써서 지형 가림(DEC-018)과 지형 위 충돌을 판정.
- 실제: "--terrain-dem: DEM loader not implemented yet" 예외로 시작하지 못한다(`core/src/main.cpp:88`). `--terrain-flat`(기본 0 m)만 된다.
- 비고: PM 요청의 "실제 DEM 지형에서 확인"과 지형 가림 판정은 이 결함 때문에 하지 못했다.
- 상태: 해소 (DEC-053, IMP-CORE-023). §18.3 TC-QA-044. 지형 가림은 미확인

#### QA-023 — 생성 엔티티가 나오면 UI 렌더링이 멈춘다
- 담당 WP5 UI / 높음 / TC-QA-036
- 재현: P5 시나리오 realtime에 UI를 Bridge로 연결하고 StrikeCommand로 발사.
- 기대: 생성 엔티티 궤적과 impact 영향 반경 원 표시(TC-UI-051).
- 실제: 발사 직후 Cesium이 "Rendering has stopped"를 띄우고 지도가 멈춘다. 콘솔: `DeveloperError: This object was destroyed` (`Material.throwOnDestroyed` ← `PolylineCollection.update`).
- 원인 추정: `ui/src/cesium/eventLayer.ts`가 색별 `Material`을 캐시해 여러 polyline에 같이 쓴다. `update()`의 `lines.removeAll()`이 각 polyline을 지우면서 그 Material도 destroy한다(Cesium `Polyline._destroy`). 다음 `update()`에서 지워진 Material을 다시 쓴다. 이벤트 선이 두 번 이상 갱신되면 항상 생긴다. 목 소스 단위 시험은 렌더링을 하지 않아 잡히지 않은 것으로 보인다.
- 비고: 새로 고치면 다시 그려지지만 다음 선이 생기면 같은 일이 생길 것이다. 재밍 구역도 사라진다(QA-021).
- 상태: 수정 확인 (IMP-UI-066). §16.3 TC-QA-038

#### 관찰
- O-1: 발사한 기체(uav-001)와 이웃(uav-002)이 같은 편 생성 엔티티 wpn-uav-001-01을 탐지한다. Detection에 side가 있어 MA가 거를 수 있다. DEC-018 범위 안으로 보고 결함으로 올리지 않았다.
- O-2: StrikeCommand를 내는 MA가 저장소에 없다. 그래서 `require_approval` 승인 흐름(임무 계획의 strike task → 승인 → 명령)을 확인할 수 없다. 담당 WP3(알고리즘).
- O-3: realtime에서 Agent MS 포트 탐지 구간에 1 프레임 빈틈이 있다(버스에는 없음). 담당 WP3 Agent. 확인하지 못했다.

### 14.10 결정 확인 항목

| # | 상태 | 비고 |
|---|---|---|
| D-16 | 확인 필요 | QA-020. SensorActivity를 GCS로 누가 보내는가(MA 보고, Agent 중계, UI의 onboard 구독). onboard 직접 구독은 DEC-013 경계(UI는 L1 포트 수신만)와 맞는지 |
| D-17 | 확인 필요 | QA-021. JamZone 같은 상태형 이벤트의 재발행 규약(주기 발행 또는 최신값 조회) |
| D-11 | 확인 필요 유지 | QA-019. Payload가 있는 시나리오도 같은 시드 완전 동일을 요구하는지 |

### 14.11 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 실제 DEM 지형, 지형 가림 | QA-022 |
| 승인 흐름, MA의 실제 타격 판단 | 타격 MA 없음(O-2). QA 관찰용 MA로 대신 |
| AAM·FPV 수명 주기 | 이번 배치에서 공중 표적·다른 지상 표적이 탐지되지 않았다 |
| 명령 거부 사유 | 거부가 나오는 조건을 만들지 않았다 |
| Datalink 재시작 뒤 재밍 구역 | QA-021로 예상만 했다 |
| UI의 생성 엔티티 궤적·영향 반경 원 | QA-023으로 렌더링이 멈춰 보지 못했다 |
| release 빌드 | debug만 실시 |

## 15. 7차 시험: QA-019 원인 좁히기 (2026-11-06)

§14.7의 QA-019(같은 시드 P5 lockstep에서 d2만 프레임 11,427부터 mm 단위로 어긋남)의 원인을 좁혔다. 코드는 고치지 않았다. 근거 결정은 DEC-005·DEC-044·DEC-045다.

### 15.1 방법

| 항목 | 내용 |
|---|---|
| 기록 옵션 | `qa/p5_e2e.py --trace-io`. 프레임별로 세 가지를 저장한다. ① `link_io.pkl.gz`: LinkOutcome 전체(src·dst·seq·iface·종류·사유·tx_time·rx_time). ② `agent_io.txt`: `qa/p5_probe_agent.py`가 MA `on_step_batch` 시작 시점에 기록하는 기체별 입력(항법 프레임·신선도·위치/속도 16진 실수·P2P/C2 수신함의 `src:seq:sim_time` 순서). ③ `ctrl_io.pkl.gz`: `onboard/*/ControlOutput` 바이트 |
| 변형 | `qa/make_p5_variants.py`가 예제에서 만든다. `qa_p5_nosensor`(카메라 제거), `qa_p5_nopayload`(페이로드 전부 제거), `qa_p5_noloss`(`uav_default`·`gcs_default` 링크 프로파일의 GE 손실을 0으로) |
| 반복 | 변형마다 같은 시드(20261105)로 6회, 14,000 프레임, lockstep. `qa/qa019_batch.sh`, base_port 48400·48440 두 줄로 병렬 |
| 비교 | `qa/qa019_diff.py`(실행 쌍 비교), `qa/qa019_summary.py`(변형별로 궤적이 같은 실행끼리 묶고 0 지연 전달을 센다) |
| 재현 | `uv run python qa/p5_e2e.py --mode lockstep --frames 14000 --trace-io --out qa/out/p5/q19_base_1 --base-port 48400` 후 `uv run python qa/qa019_summary.py base nosensor nopayload noloss --n 6` |

### 15.2 결과 요약

| 변형 | 실행 | 궤적 무리 | 어긋난 실행 | 처음 다른 MA 입력 | 첫 궤적 차이 | LinkOutcome 집합·순서 차이 | 0 지연 전달(실행마다) | stale 항법 |
|---|---|---|---|---|---|---|---|---|
| base | 6 | {1,3,4,5,6} {2} | 2 | 11,426 uav-001 P2P | 11,427 uav-001, 끝까지 최대 0.036 mm | 0 / 0 | 1건: uav-004→uav-001 seq 1142, tx = rx = 228,500,000 µs (T11425) | 0 |
| nosensor | 6 | {1,3,4,5,6} {2} | 2 | 11,426 uav-001 P2P | 11,427 uav-001, 0.036 mm | 0 / 0 | base와 같은 1건 | 0 |
| nopayload | 6 | {1,3,4,5,6} {2} | 2 | 11,426 uav-001 P2P | 11,427 uav-001, 0.036 mm | 0 / 0 | base와 같은 1건 | 0 |
| noloss | 6 | {1,2,3,4,5,6} | 없음 | 없음 | 없음 | 0 / 0 | 2건: uav-001→gcs-01 seq 487(T4878), uav-004→uav-001 seq 1128(T11285) | 0 |

- 24회 모두 rc 0으로 끝났다. 비교는 공통 프레임(약 14,400까지)에서 했다.
- LinkOutcome은 같은 변형 안에서 모든 실행·모든 프레임이 같다(집합도 순서도). Datalink의 경로·손실·지연 판정은 결정적이다.
- 어긋난 세 실행 모두 같은 프레임에서 MA 입력이 처음 달라진다. 다른 필드(항법 프레임·신선도·위치·속도·C2)는 그 전까지 같다.
- `ctrl_io`(Agent가 낸 ControlOutput)는 nosensor·nopayload에서 실행 1·2를 비교했다. 처음 다른 것은 11,426 uav-001이다. 그 전에는 모두 같다. 1·3은 끝까지 같다. Core가 ControlOutput을 받는 쪽에는 차이가 없다.
- 실행 2가 세 변형 모두에서 어긋났다. 두 줄(48400·48440)을 함께 돌렸으므로 그때의 부하와 관련이 있을 수 있다. 확인하지는 않았다.

### 15.3 처음 어긋나는 프레임 직전의 차이

0 지연 메시지(uav-004→uav-001 seq 1142)가 uav-001 MA 수신함에 처음 보인 프레임은 다음과 같다.

| 변형 | 실행 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| base | 11,427 | **11,426** | 11,427 | 11,427 | 11,427 | 11,427 |
| nosensor | 11,427 | **11,426** | 11,427 | 11,427 | 11,427 | 11,427 |
| nopayload | 11,427 | **11,426** | 11,427 | 11,427 | 11,427 | 11,427 |
| noloss (seq 1128, T11285) | 11,287 | 11,287 | 11,287 | 11,287 | 11,287 | 11,287 |

base 실행 1·2의 프레임 11,426 uav-001 P2P 수신함은 다음과 같다.

| 실행 | 11,426 | 11,427 |
|---|---|---|
| 1 | `[]` | `[uav-005:1142:228480000, uav-004:1142:228500000]` |
| 2 | `[uav-004:1142:228500000]` | `[uav-005:1142:228480000]` |

다른 기체 메시지는 모두 송신 뒤 2틱째에 소비된다(지연 20 ms ±5 ms가 1틱 안이고, DEC-045의 최소 1틱이 더해진다). 0 지연 메시지만 1틱째(실행 2) 또는 2틱째(나머지)로 갈린다. 1틱째로 들어가면 uav-001의 flocking 이웃 표가 한 프레임 일찍 바뀐다. 그 결과 11,426의 ControlOutput이 달라지고, 11,427부터 궤적이 어긋나 다른 기체로 번진다.

### 15.4 메커니즘

```mermaid
sequenceDiagram
  participant A as Agent (uav-001)
  participant D as Datalink
  Note over D: 틱 11425: uav-004가 tx_time=T11425로 PeerStatus 송신
  D->>A: FrameDone{11425}
  Note over D: 틱 11426: tx_time < T11426인 송신 처리<br/>sample_delay_us = 0 → arrive = T11425<br/>arrive <= now 이므로 바로 rx 발행 (rx_time = T11425)
  Note over A: 틱 11426: FrameDone{11425}만 기다린 뒤<br/>rx_time <= T11425 인 rx를 소비 (DEC-045)
  D-->>A: rx(rx_time=T11425)  ← 소비보다 먼저 오면 11426, 늦으면 11427
  D->>A: FrameDone{11426}
```

- Datalink는 틱 k에서 `tx_time_us < T_k`인 송신, 곧 틱 k-1에 보낸 것을 처리한다(`datalink/src/emulator.cpp:358-359`). 도착은 `depart + sample_delay_us`다(`emulator.cpp:637`). `arrive <= now`이면 같은 틱에 rx를 낸다(`emulator.cpp:646-671`).
- `sample_delay_us`는 `llround(max(latency + jitter·N(0,1), 0)·1000)`이다(`datalink/src/channel.cpp:129-133`). 기본 프로파일(20 ms, 5 ms)에서 z ≤ -4이면 정확히 0이다. 확률은 약 3.2×10⁻⁵이다. 실행마다 약 35,600건을 전달하므로 기대값은 약 1.1건이다. 관측은 1~2건이었다.
- 지연이 0이고 토큰 버킷이 출발을 늦추지 않으면 rx_time = T(k-1)이다. 이 rx는 Datalink 틱 k에서 나온다.
- Agent는 틱 k에서 Datalink `FrameDone{k-1}`만 기다린 뒤 `rx_time <= T(k-1)`인 rx를 소비한다(`agent/src/swarm_agent/runtime.py:389-399`, `424-435`, `471-475`). 틱 k의 Datalink rx는 이 장벽에 들어 있지 않다. 그래서 위 rx가 소비 전에 도착할지는 벽시계 경쟁이다.
- DEC-045는 "틱 f의 rx는 … 확정될 수 없다"를 전제로 `rx_time <= T(f-1)`만 소비한다. 이 규칙은 "rx_time <= T(f-1)인 rx는 모두 Datalink 틱 f-1 이전에 나왔다"는 불변식에 기대고 있다. 그러나 Datalink는 이 불변식을 지키지 않는다. 계약 문서에도 이 불변식이 적혀 있지 않다.
- 같은 틀이 틱당 처리량 상한(`max_routes_per_tick`, `emulator.cpp:363-374`)으로 넘어간 송신에도 해당할 수 있다. 한 틱 이상 늦게 처리되면 rx_time이 T(k-1)보다 작을 수 있다. 상한 기본값이 20,000쌍이라 이 시나리오에서는 일어나지 않았다(확인하지 못한 경로).

### 15.5 범위 좁히기 결과

| 끈 것 | 결과 | 판정 |
|---|---|---|
| Payload 센서(nosensor) | 같은 0 지연 전달이 남고 같은 프레임·같은 메시지로 1/6 어긋남 | 원인 아님 |
| Payload 전부(nopayload) | 같음 | 원인 아님. 페이로드는 Datalink 난수열을 바꾸지 않는다 |
| BURST_LOSS(noloss) | GE 난수 소비가 바뀌어 0 지연 전달이 다른 프레임(4,878·11,285)으로 옮겨진다. 6회 모두 소비 프레임이 같아 어긋나지 않았다 | 원인 아님. 난수열을 바꿔 사건 위치만 옮긴다. 경쟁은 그대로 남아 있다 |

§14.7과 §11.2의 차이(4차 시나리오는 완전히 같았음)도 이것으로 설명된다. 0 지연 표본이 나오는지와 경쟁에서 지는지는 시나리오·난수열·부하에 따라 다르다. 0 지연 표본이 없는 실행은 결정적이다.

### 15.6 원인 WP

| 구분 | WP | 내용 |
|---|---|---|
| 원인 | **WP4 Datalink** | lockstep 틱 k에서 `rx_time_us <= T(k-1)`인 rx를 낸다. 지연 0(`channel.cpp:132`의 0 하한)에서 생긴다. 처리량 상한 이월에서도 생길 수 있다 |
| 계약 공백 | WP0 | DEC-045가 기대는 불변식("Datalink 틱 k가 내는 rx는 rx_time > T(k-1)")이 `docs/00_core/10_contracts.md`·DEC-045에 없다 |
| 다른 고칠 곳 | WP3 Agent | rx_time 대신 Datalink가 낸 틱 번호로 소비하면 Datalink 쪽 불변식 없이도 결정적이다. 이 방식은 DEC-045 문구와 다르다 |
| 관계없음 | WP1 Core, Payload | ControlOutput 수신과 Payload 출력은 어긋나기 전까지 같다 |

고칠 방법은 D-18로 올린다. QA는 고치지 않았다.

### 15.7 결함 상태 갱신

- QA-019의 담당을 "WP1 Core 또는 WP4 Datalink (원인 미확인)"에서 "WP4 Datalink (계약 보완 WP0)"로 바꾼다. 상태는 원인 확인, 수정 대기다.
- §14.10 D-11(Payload 시나리오의 결정성 요구)은 Payload가 원인이 아니므로 QA-019와 떼어 볼 수 있다.

### 15.8 결정 확인 항목

| # | 상태 | 비고 |
|---|---|---|
| D-18 | 확인 필요 | QA-019. lockstep rx 불변식을 어디서 지킬지. (a) Datalink: 틱 k에서 내는 rx의 rx_time을 T(k-1)보다 크게 한다(예: 도착 시각 하한을 T_k로, 또는 지연 하한 1 µs). 이월된 송신도 같은 하한을 쓴다. (b) Agent: Datalink가 낸 틱 번호로 소비한다. (c) 계약: 어느 쪽이든 DEC-045 또는 `docs/00_core/10_contracts.md`에 불변식을 적는다 |

### 15.9 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 처리량 상한 이월 경로 | 이 시나리오의 부하로는 상한(20,000쌍)에 닿지 않는다 |
| 실행 2에서만 어긋난 이유 | 두 줄을 함께 돌린 부하로 추정만 했다. 소비 시점 경쟁 자체는 §15.3으로 확인했다 |
| 0 지연 이외의 rx_time = T(k-1) 경로 | 토큰 버킷 지연이 있으면 rx_time이 T(k-1)보다 커지므로 생기지 않는다고 봤다. 실측하지 않았다 |
| 지상국(gcs-01) 쪽 0 지연 수신 | noloss의 uav-001→gcs-01 seq 487. GCS Agent 입력은 기록하지 않았다 |
| base 실행 1·2와 noloss 실행 1~3의 ControlOutput | 이 기록을 넣기 전에 시작한 실행이다 |

## 16. 8차 시험: 임무장비 상태 자동 보고 (2026-11-06)

wp0-contracts 9c77bd0(계약 0.11.0)을 병합하고 시험했다. 이 커밋에 WP3의 임무장비 상태 자동 보고(DEC-051, IMP-AGT-029)와 UI의 QA-023 수정(IMP-UI-066)이 들어 있다. 코드는 고치지 않았다.

PM 요청 1은 "TC-QA-035 재시험"으로 적혀 있었다. 내용(GCS의 SensorActivity 수신과 UI 센서 FOV, QA-020)은 TC-QA-036에 해당한다. 그래서 새 번호 TC-QA-038로 시험하고 TC-QA-036의 FOV 항목을 다시 판정했다.

### 16.1 방법

| 항목 | 내용 |
|---|---|
| 기록 | `qa/p5_e2e.py`가 `swarm/*/rx/ms/*Activity`를 구독해 `gcs_act.pkl.gz`에 남긴다. 행마다 수신 엔티티, 메시지, 송신 기체(envelope source), seq, envelope 프레임(송신 틱), rx_time, 본문 프레임(Core onboard 발행 프레임), payload_id, 헤더를 뺀 본문의 해시를 적는다. `*Activity`의 LinkOutcome도 함께 남긴다 |
| 링크 두절 (고장) | `--link-cut <기체> --cut-at-s <초> --cut-s <초>`. 관찰자가 `sim/ctrl/cmd`로 `FAULT_KIND_GCS_LINK_CUT`을 주고, 지정한 시간 뒤 `clear`로 해제한다 |
| 링크 두절 (거리) | `qa/scenarios/qa_p5_range.json`. 예제에서 `gcs_default`의 `max_range_m`만 12 km로 바꿨다(`qa/make_p5_variants.py`). 기체가 GCS에서 12 km 넘게 멀어지면 끊긴다 |
| 결정성 | `PREFIX=a40 qa/qa019_batch.sh 48400 14490 6 base`(같은 시드 lockstep 6회, `--trace-io`). `qa/act_det.py`로 GCS 수신 Activity를 실행 1과 비교한다 |
| UI | realtime 1배속, `qa_p5_near`, Bridge 48765, UI 45173. 앱 내장 브라우저를 Core 시작 전에 연결했다. base_port 48420 |

### 16.2 결과 요약

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-038 | GCS가 `rx/ms/SensorActivity`를 받는가. UI에 센서 FOV가 보이는가 (QA-020) | 통과 |
| TC-QA-039 | GCS 링크가 끊긴 동안 그 기체의 Activity가 GCS에 오지 않는가. 복구 뒤 1 s 안에 다시 오는가 | 통과 |
| TC-QA-040 | 같은 시드 lockstep 반복에서 GCS가 받은 Activity의 순서·프레임이 같은가 | 통과 |

### 16.3 TC-QA-038 GCS 수신과 UI 센서 FOV

| 항목 | 결과 |
|---|---|
| 버스 수신 (realtime, 30,164 프레임) | gcs-01이 SensorActivity 147,976건(기체마다 약 29,500건)과 StrikeActivity 53건을 받았다. 첫 수신은 프레임 1이다 |
| 수신 간격 | 기체별 수신 프레임 사이 최대 간격은 7~11 프레임이다. 이 간격은 BURST_LOSS(기체마다 약 2 %) 때문이다 |
| UI 수신 목록 | "수신" 창에 다섯 기체의 SensorActivity가 계속 들어온다(89 B) |
| UI 센서 FOV | 기체마다 FOV 지면 풋프린트(하늘색 사각형)가 그려지고 기체 자세에 따라 움직인다 |
| QA-023 (발사 뒤 렌더링) | sim 551 s에 발사했다. 이후 도달(영향 반경 15 m 표시)과 표적 파괴까지 렌더링이 멈추지 않았다. 콘솔 오류는 지도 타일 404 4건뿐이다 |
| 로그 | 모든 프로세스 로그에 경고·오류가 없다 |

- QA-020은 해소되었다. TC-QA-036의 FOV 항목은 통과다.
- QA-023은 수정을 확인했다(IMP-UI-066). TC-QA-036은 이제 통과다. 단 QA-021(늦게 연결한 구독자는 재밍 구역을 받지 못함)은 이번에 다시 시험하지 않았다.

### 16.4 TC-QA-039 GCS 링크 두절과 복구

고장 주입 (`qa/out/p5/cut1`, lockstep, 예제 시나리오, uav-004, sim 120 s에 두절):

| 항목 | 값 |
|---|---|
| FAULT_INJECTED로 버린 uav-004 → gcs-01 Activity | 663건, 송신 프레임 6,125~6,787 (관찰자가 낸 해제 명령까지 13.3 s) |
| 두절 중 gcs-01이 받은 uav-004 Activity | 0건. 같은 구간에 전달된 것도 0건 |
| 두절 전 마지막 수신 | 프레임 6,124 |
| 복구 뒤 첫 수신 | 프레임 6,788 (rx_time 기준). 마지막 버림 뒤 0.02 s |
| 다른 기체 | 두절 중에도 계속 받았다. uav-004의 최대 수신 간격은 664 프레임, 다른 기체는 6~8 프레임이다 |

거리 초과 (`qa/out/p5/range1`, lockstep, `qa_p5_range`, 32,000 프레임):

| 기체 | 첫 OUT_OF_RANGE 송신 프레임 | 그 뒤 전달 | 그 뒤 GCS 수신 |
|---|---|---|---|
| uav-001 | 25,923 | 0 | 0 |
| uav-002 | 25,750 | 0 | 0 |
| uav-003 | 25,854 | 0 | 0 |
| uav-004 | 25,578 | 0 | 0 |
| uav-005 | 25,679 | 0 | 0 |

- 이 시나리오에서 기체는 GCS에서 멀어지기만 하므로 거리 초과에서는 복구를 볼 수 없다. 복구는 고장 주입으로만 확인했다.
- 복구가 0.02 s로 빠른 것은 SensorActivity의 boresight가 매 프레임 바뀌어 Agent가 매 틱 보내기 때문이다(관찰 O-4). 상태가 바뀌지 않는 장비는 DEC-051의 1 s 주기 전체 보고로 복구되므로 최대 1 s가 걸릴 것이다. 이 경우는 따로 만들지 않았다.

재밍 구역:

- Datalink는 수신자가 구역 안에 있을 때만 JAMMED로 판정한다(DEC-009, DEC-028). 송신자 위치는 보지 않는다.
- realtime 실행(§16.3)에서 기체는 각각 약 13,000 프레임 동안 구역 안에 있었다. GCS는 구역 밖이므로 그동안 기체 → GCS Activity는 하나도 JAMMED가 되지 않았다(BURST_LOSS만 있음).
- 따라서 재밍 구역으로는 기체 → GCS 상태 보고를 끊을 수 없다. GCS가 구역 안에 있을 때만 끊긴다. 이것이 의도한 동작인지 확인이 필요하다(D-19).

### 16.5 TC-QA-040 GCS 수신 Activity의 결정성

같은 시드 lockstep 6회(14,490 프레임)를 `qa/act_det.py`로 실행 1과 비교했다. 비교 범위는 공통 수신 프레임 끝에서 2 프레임 앞까지다(실행 5는 14,896, 나머지는 14,964).

| 실행 | 수신 건수(비교 범위) | 수신 순서 첫 차이 | 프레임별 집합 차이 | 순서만 다른 프레임 | LinkOutcome 집합 차이 |
|---|---|---|---|---|---|
| a40_base_2 | 73,343 / 73,343 | 없음 | 0 | 0 | 0 |
| a40_base_3 | 73,343 / 73,343 | 없음 | 0 | 0 | 0 |
| a40_base_4 | 73,343 / 73,343 | 없음 | 0 | 0 | 0 |
| a40_base_5 | 73,010 / 73,010 | 없음 | 0 | 0 | 0 |
| a40_base_6 | 73,343 / 73,343 | 없음 | 0 | 0 | 0 |

- 수신 순서, rx 프레임, payload_id, 본문 프레임, 본문 해시가 모두 같다.
- 송신 프레임(envelope 프레임)에서 본문 프레임을 빼면 모든 실행·모든 건에서 1이다. Agent는 틱 f+1에서 Core가 프레임 f에 낸 onboard 상태를 보낸다. onboard 도착이 늦어 한 틱 밀린 경우는 없었다.
- 근거: Core는 프레임 f의 onboard Activity를 낸 다음 프레임 f+1의 NavigationReport를 낸다. 같은 발행자이므로 Agent는 항법을 기다리는 동안 Activity를 먼저 받는다.
- 기체 → GCS Activity 가운데 0 지연 전달(tx_time = rx_time)이 실행마다 2건 있다(uav-003 T5257, uav-004 T10388). 모든 실행에서 같았다. GCS 쪽에는 lockstep으로 이를 소비하는 Agent가 없으므로 QA-019 같은 소비 경쟁은 생기지 않는다.
- 이 6회에서는 QA-019(실행 사이 궤적 차이)도 나타나지 않았다(`qa/qa019_diff.py`: 궤적·MA 입력·ControlOutput·LinkOutcome 모두 같음). §15에서는 6회 중 1회였다. 경쟁이 벽시계에 달려 있어 재현되지 않은 것으로 본다. QA-019의 상태는 바꾸지 않는다.

### 16.6 결함 상태 갱신

- QA-020: 해소 (DEC-051, IMP-AGT-029). TC-QA-038.
- QA-023: 수정 확인 (IMP-UI-066). TC-QA-038.
- QA-019: 바뀌지 않음 (D-18 대기).

### 16.7 관찰

- O-4: SensorActivity의 boresight가 기체 자세에 따라 매 프레임 바뀐다. DEC-051은 바뀐 상태를 이번 틱에 보내므로 카메라를 단 기체마다 50 Hz로 GCS에 보고한다. 5기에서 GCS 수신은 초당 약 250건, 약 22 kB/s다. 기체 수가 늘면 GCS 링크 대역(토큰 버킷)과 Bridge·UI 부하가 커진다. 담당 WP3 Agent(보고 기준) 또는 WP0 계약. 결함으로 올리지 않았다.

### 16.8 결정 확인 항목

| # | 상태 | 비고 |
|---|---|---|
| D-19 | 확인 필요 | 재밍 구역 안의 기체가 구역 밖 GCS로 보내는 메시지(상태 보고 포함)는 JAMMED가 되지 않는다(수신자 위치만 판정, DEC-028). 송신자 쪽 재밍(업링크 방해)도 판정할지 |

### 16.9 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 거리 초과 뒤 복구 | 예제 경로에서 기체가 GCS 쪽으로 돌아오지 않는다 |
| 상태가 바뀌지 않는 장비의 복구 시간(1 s 주기 보고) | 시나리오의 Activity가 매 프레임 바뀌는 SensorActivity뿐이다. StrikeActivity는 발사 뒤에만 나온다 |
| JammerActivity의 GCS 보고 | 아군 기체에 재머가 없다. 적 재머 기지는 Agent가 없다 |
| 재밍 구역 안 GCS | 시나리오를 만들지 않았다 |
| QA-021 재시험 | 이번 요청 범위 밖이다 |

## 17. 9차 시험: QA-019·QA-021 재시험, 상태 보고 빈도 (2026-11-06)

wp0-contracts 53c94d5(계약 0.12.0)를 병합하고 시험했다. 이 커밋에는 다음이 들어 있다.

- DEC-054(IMP-LNK-022): lockstep rx 하한 rx_time ≥ T_k
- DEC-052(IMP-CORE-024): 활성 재밍 구역 1 s 재발행
- DEC-056(IMP-AGT-030): Activity 변화 보고 (메시지, payload_id)별 최대 10 Hz
- DEC-053: DEM 로더

병합은 fast-forward였고 msvc-debug 빌드가 통과했다(`qa/out_r9_build.log`). 코드는 고치지 않았다.

### 17.1 방법

| 항목 | 내용 |
|---|---|
| QA-019 | `PREFIX=r9 qa/qa019_batch.sh`. 두 줄(48400: base·nosensor, 48440: nopayload·noloss)을 함께 돌렸다. 변형마다 같은 시드로 lockstep 6회, 14,000 프레임, `--trace-io`. §15와 같은 방식이다 |
| QA-019 비교 | `qa/qa019_summary.py --prefix r9`로 비교했다. 대상은 궤적, MA 입력, LinkOutcome(집합·순서), 0 지연 전달, stale 항법이다. 이번에 truth 이벤트 비교와 `--prefix`를 더했다. 이벤트는 실행 1과 seq를 맞추어 직렬화 바이트로 비교했다(`qa/out/p5/r9_events_aligned.txt`) |
| QA-021 | `qa/jam_late.py`(새 도구). realtime 1배속, `qa_p5_near`. Core를 시작한 뒤 정해진 벽시계 시각에 새 버스 세션(늦은 구독자)을 열어 `truth/state`와 `truth/event/**`를 구독한다. 구독자마다 붙은 뒤 처음 받은 truth 시각과 처음 받은 활성 구역 시각의 차를 잰다. 정해진 모의 시각에 jam-site-01에 `FAULT_KIND_KILL`을 주어 구역을 끈다 |
| QA-021 UI | `jam_late.py --bridge --ui`, Bridge 48765, UI 45173(`?source=bus&bridge=ws://localhost:48765/bus`). 앱 내장 브라우저를 Core 시작 뒤에 열거나 새로 고쳤다. `window.__swarmViewer`의 엔티티로 구역 원을 확인했다 |
| O-4 | `qa/act_rate.py`(새 도구). `link_io.pkl.gz`의 `*Activity` → gcs-01 송신을 센다. 시작 5 s는 뺐다. 크기는 LinkOutcome size_bytes다. 변경 전 실행(a40_base_1, §16.5)과 변경 뒤 실행(r9_base_1)을 비교했다 |

### 17.2 결과 요약

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-041 | 같은 시드 lockstep 반복(4변형 × 6회)에서 truth 궤적·이벤트·LinkOutcome·MA 입력이 같은가 (QA-019) | 통과 |
| TC-QA-042 | 늦게 붙은 구독자와 UI가 1 s 안에 활성 재밍 구역을 받는가. 꺼진 구역은 다시 오지 않는가 (QA-021) | 통과 |
| TC-QA-043 | 기본 10 Hz 제한에서 기체당 Activity 보고 빈도·대역 (O-4) | 통과 |

### 17.3 TC-QA-041 같은 시드 반복 (QA-019)

| 변형 | 실행 | 궤적 무리 | 비교 범위(프레임) | MA 입력 첫 차이 | LinkOutcome 집합·순서 차이 | 이벤트(seq 맞춤) 바이트 차이 | 0 지연 전달 | 최소 전달 지연 | stale 항법 |
|---|---|---|---|---|---|---|---|---|---|
| base | 6 | {1,…,6} | 14,353 | 없음 | 0 / 0 | 287건 중 0 | 0 | 20 ms | 0 |
| nosensor | 6 | {1,…,6} | 14,457 | 없음 | 0 / 0 | 290건 중 0 | 0 | 20 ms | 0 |
| nopayload | 6 | {1,…,6} | 14,338 | 없음 | 0 / 0 | 286건 중 0 | 0 | 20 ms | 0 |
| noloss | 6 | {1,…,6} | 14,396 | 없음 | 0 / 0 | 289건 중 0 | 0 | 20 ms | 0 |

- 24회 모두 rc 0으로 끝났다(`qa/out_r9_batchA.log`, `qa/out_r9_batchB.log`). 결과 JSON은 `qa/out/p5/r9_summary.json`에 있다.
- 0 지연 전달(tx_time = rx_time)이 모든 실행에서 0건이다. §15에서는 변형마다 1~2건이었다. 전달 지연의 최솟값은 모든 변형에서 20 ms(1틱)다. rx_time에서 송신 프레임 시각을 뺀 값의 최솟값도 20 ms다. 따라서 QA-019의 원인 경로(같은 틱 안의 소비 경쟁)가 생길 표본이 없다.
- 이 시나리오의 truth 이벤트는 모두 `jam_zone`이다. DEC-052의 1 s 재발행으로 50 프레임마다 나온다. 이 재발행도 실행 사이에 프레임·seq·내용이 같다. 14,000 프레임에는 발사·도달이 없다.
- 이벤트 목록을 그대로 비교하면 base 실행 1과 nopayload 실행 1·4가 다르게 나온다. 이 셋은 frame 0의 첫 구역 이벤트(seq 0)를 관찰자가 받지 못했다. seq 1부터는 모두 같다. 원인은 관찰자 구독이 퍼지기 전에 Core가 frame 0 이벤트를 낸 것이다. 그래서 시험 도구 쪽 관찰 누락으로 봤다. 재발행 덕분에 그 관찰자도 frame 50에 구역을 받았다(관찰 O-5).
- §16.5에서도 6회 모두 어긋나지 않았다. 그래서 어긋나지 않았다는 것만으로는 근거가 약하다. 이번 판정의 근거는 원인 표본(0 지연 전달)이 없어졌고 최소 지연이 1틱이라는 점이다.

### 17.4 TC-QA-042 늦게 붙은 구독자 (QA-021)

버스 구독자 (`qa/out/p5/jl1`, 구독자 5개, sim 25 s에 KILL, 관찰 프레임 1,253):

| 구독자 | 붙은 프레임 | 첫 활성 구역 프레임 | 지연(모의) | 재발행 주기 | 마지막 활성 | 꺼짐 이벤트 |
|---|---|---|---|---|---|---|
| L1 | 175 | 200 | 0.50 s | 1.0 s | 1,250 | 1건 (1,253) |
| L2 | 489 | 500 | 0.22 s | 1.0 s | 1,250 | 1건 (1,253) |
| L3 | 902 | 950 | 0.96 s | 1.0 s | 1,250 | 1건 (1,253) |
| L4 | 1,583 (KILL 뒤) | 없음 | 해당 없음 | 해당 없음 | 해당 없음 | 0건 |
| L5 | 1,950 (KILL 뒤) | 없음 | 해당 없음 | 해당 없음 | 해당 없음 | 0건 |

- 두 번째 실행(`qa/out/p5/jl_ui`, Bridge·UI 포함, sim 120 s에 KILL)의 결과는 다음과 같다. L1은 프레임 281에 붙어 300에 받았다(0.38 s). L2는 3,021에 붙어 3,050에 받았다(0.58 s). 주기는 1.0 s이고, 두 구독자 모두 6,004에 꺼짐 이벤트를 1건씩 받았다.
- 모든 지연이 1 s보다 짧다. 꺼짐 이벤트는 한 번만 나오고, 그 뒤에는 활성 구역이 다시 나오지 않았다. KILL 뒤에 붙은 구독자는 구역 이벤트를 하나도 받지 않았다.
- 로그 경고·오류는 없다.

UI (`qa/out/p5/jl_ui2`, sim 60 s에 KILL):

| 항목 | 결과 |
|---|---|
| Core 시작 뒤 UI 열기 | sim 25.3 s에 열었다. sim 26.0 s에 구역 원(반경 3,000 m, 빨간 원)과 라벨 "재밍 jam-site-01"이 그려졌다(0.7 s) |
| KILL 뒤 열려 있던 UI | 라벨이 "(꺼짐)"으로 바뀌었다 |
| KILL 뒤 UI 새로 고침 | sim 70.1~75.6 s 동안 구역 엔티티가 0개였다. 꺼진 구역은 다시 그려지지 않았다 |
| jl_ui에서 sim 78 s에 연결한 UI | 구역이 그려졌다. KILL 뒤 "(꺼짐)"으로 바뀌었다 |

- QA-021은 해소되었다. Datalink 재시작 뒤 구역 안 링크 손실은 이번에도 확인하지 않았다(17.8).

### 17.5 TC-QA-043 Activity 보고 빈도 (O-4)

| 실행 | 기체당 SensorActivity | 최소·최대 간격 | 기체당 대역 | 5기 합계 |
|---|---|---|---|---|
| a40_base_1 (변경 전, §16.5) | 50 msg/s | 0.02 s | 7,360 B/s | 250 msg/s, 36.8 kB/s |
| r9_base_1 (변경 뒤, 284.5 s) | 10.0 msg/s | 0.1 s / 0.1 s | 약 1,471 B/s | 50 msg/s, 7.36 kB/s |

- 기본 10 Hz 제한이 정확히 지켜진다. 간격이 모두 0.1 s다. 보고량은 1/5로 줄었다. 메시지 크기는 146~149 B다(LinkOutcome size_bytes).
- §16.7의 "약 22 kB/s"는 본문 크기(89 B × 250)로 계산한 값이었다. LinkOutcome size_bytes로 다시 계산하면 변경 전은 36.8 kB/s다.
- 결과 JSON은 `qa/out/p5/r9_act_rate.json`에 있다.
- 매 틱 바뀌는 boresight 때문에 GCS 복구가 0.02 s였던 §16.4의 관찰은, 이제 최대 0.1 s가 걸릴 것이다. 따로 재지는 않았다.

### 17.6 결함 상태 갱신

- QA-019: 해소 (DEC-054, IMP-LNK-022). TC-QA-041.
- QA-021: 해소 (DEC-052, IMP-CORE-024). TC-QA-042.
- D-18은 DEC-054로, D-19는 DEC-055(수신자 기준 재밍 유지)로, O-4는 DEC-056으로 정리되었다.

### 17.7 관찰

- O-5: lockstep에서 관찰자(시험 도구)가 frame 0의 첫 이벤트를 받지 못하는 경우가 24회 중 3회 있었다. 구독이 퍼지기 전에 Core가 이벤트를 낸 것으로 본다. 재밍 구역은 1 s 재발행으로 보완된다. 하지만 spawn처럼 한 번만 나오는 frame 0 이벤트는 늦게 붙은 구독자가 놓칠 수 있다. 결함으로 올리지 않았다.

### 17.8 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| StrikeActivity 빈도 | 14,000 프레임 실행에는 발사가 없다 |
| `--activity-max-hz` 값 바꾸기 | `qa/p5_e2e.py`의 P5Stack에 Agent 인자를 넘길 옵션이 없다. 기본값만 확인했다 |
| 발사·도달이 포함된 긴 lockstep 반복 | 이번에는 14,000 프레임만 돌렸다. TC-QA-035의 84,000 프레임 반복은 하지 않았다 |
| Datalink 재시작 뒤 구역 안 링크 손실 | QA-021 비고의 항목이다. 시험을 만들지 않았다 |
| DEM 지형(DEC-053, QA-022) | 이번 요청 범위 밖이다 |

## 18. 10차 시험: DEM 지형, 긴 lockstep, 보고 빈도, Datalink 재시작, UI 지도 (2026-11-06)

wp0-contracts 96c32c8(계약 0.12.0)을 병합하고 시험했다. 이 커밋에는 DEC-057·059(UI 지도 고해상도 영상·지형)가 들어 있다. 병합 뒤 msvc-debug 빌드가 통과했다. WP 코드는 고치지 않았다. 시험 도구는 `qa/` 안에서만 고치거나 새로 만들었다.

### 18.1 방법

| 항목 | 내용 |
|---|---|
| DEM | `uv run scripts/fetch_dem.py`로 `data/dem/korea_glo90.json`·`.bin`을 받았다. 격자는 12,001 × 8,401, 33~43°N, 124~131°E, int16이다. `qa/dem_check.py`(새 도구)가 시나리오(`qa/scenarios/qa_dem_mtn.json`, `qa_dem_north.json`)를 만들고 lockstep으로 돌린다. truth 궤적의 프레임마다 DEM 쌍선형 보간 고도를 Python으로 따로 계산한다. 처음 지면 아래로 내려간 프레임을 기대값으로 삼아 Core의 kill(cause=ground)과 비교한다 |
| DEM 인자 | `swarm_core`에 `--terrain-flat 500 --terrain-dem …`을 두 순서로 주었다. 없는 파일도 주었다(`qa/out/dem/flagtest.log`) |
| 긴 lockstep | `PREFIX=r10L qa/qa019_batch.sh 48400 84000 3 base`. 기본 시나리오 `p5_payload_demo_5`, 같은 시드, 84,000 프레임, `--trace-io`. 실행마다 82,543에 발사, 83,032에 도달한다. `qa/p5_e2e.py`에 자원 표본(5 s 간격 CPU·RSS)과 15 s 간격 진행 기록(벽시계, 프레임, 관찰자 RSS)을 더했다. 비교는 `qa/qa019_summary.py --prefix r10L --n 3`로 했다 |
| `--activity-max-hz` | `qa/p5_e2e.py`에 `--agent-arg`를 더했다. P5Stack이 이 값을 Agent 명령줄 끝에 붙인다. `qa/qa019_batch.sh`는 환경 변수 `AGENT_ARGS`를 넘긴다. 2, 50, 0으로 84,000 프레임을 1회씩 돌렸다(`r10hz2`, `r10hz50`, `r10hz0`). 빈도는 `qa/act_rate.py`로 쟀다 |
| StrikeActivity | 위 실행의 `link_io.pkl.gz`(송신 시각)와 `gcs_act.pkl.gz`(GCS 수신 본문의 payload_id·해시)로 쟀다 |
| Datalink 재시작 | `qa/dl_restart_jam.py`(새 도구). realtime 1배속, `qa_p5_near`, 포트 48420. sim 20 s와 40 s에 Datalink를 끝내고 3 s 뒤 다시 띄운다. LinkOutcome을 송신 프레임으로 구간을 나눈다. 수신 기체가 그 프레임에 구역 안에 있었는지(truth 궤적, 수평 거리)로 분류한다 |
| O-5 | r9·r10 실행의 trace를 다시 보았다. frame 0에 한 번만 나오는 이벤트가 있는지, Agent가 그것을 쓰는지 코드로 확인했다 |
| UI 지도 | `npm run dev -- --port 45173`. `SWARM_DATA_DIR`는 WP5-2가 만든 `data/tiles/`(영상·지형)가 있는 폴더다. `qa/ui_map_fps.py`(새 도구)는 Playwright로 시스템 Chrome(headless, ANGLE D3D11)을 1600 × 900으로 연다. 카메라 5곳에서 타일을 받은 뒤 정지 상태와 회전 중의 requestAnimationFrame 빈도를 각 8 s 잰다. 콘솔 오류·실패 요청·타일 요청 수·출처 표기도 모은다. 대조로 빈 데이터 폴더(로컬 타일 없음)로도 쟀다. GPU는 Intel UHD(내장)다. 앱 내장 브라우저는 창이 숨겨지면 rAF가 멈춰서 쓰지 않았다 |

### 18.2 결과 요약

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-044 | DEM 지형에서 지면 충돌 프레임·고도가 DEM 보간값과 맞는가. 격자 밖은 0 m인가 (QA-022) | 부분 통과 (QA-024) → 재시험 통과 (18.16) |
| TC-QA-045 | `--terrain-flat`과 `--terrain-dem`을 함께 주면 거부하는가 | 불합격 (QA-025) → 재시험 통과 (DEC-061, 18.16) |
| TC-QA-046 | 발사·생성·도달이 있는 84,000 프레임 lockstep 3회의 결정성, rx 불변식, 자원 추이 | 통과 |
| TC-QA-047 | StrikeActivity 변경 보고·1 s 주기 보고·(메시지, payload_id)별 10 Hz 상한 | 통과 (상한은 부하 없음) |
| TC-QA-048 | `--activity-max-hz` 2, 50, 0 실측 | 통과 |
| TC-QA-049 | Datalink 재시작 뒤 구역 안 링크가 다시 끊기는가, 수신단 판정 유지 | 통과 (O-6) |
| TC-QA-050 | O-5: frame 0 단발 이벤트를 늦게 붙은 구독자가 놓치는 영향 | 정리 (결함 아님) |
| TC-QA-051 | UI 지도 영상·지형 동시 사용 FPS, 콘솔 오류, 출처 표기 | 통과 |

### 18.3 TC-QA-044 DEM 지형 (QA-022)

설악산 대청봉(DEM 1,694 m)과 한라산(DEM 1,921 m)을 서쪽에서 동쪽으로 넘는 5기, lockstep 7,000 프레임 (`qa/out/dem/mtn`):

| 기체 | 고도 | 경로 최고 지형 | 기대 첫 지면 아래 프레임 | Core kill(ground) | kill 때 고도 / DEM |
|---|---|---|---|---|---|
| uav-001 (설악) | 1,500 m | 1,693.8 m | 178 | 178 | 1,500.00 / 1,500.00 m |
| uav-002 (설악) | 1,650 m | 1,693.8 m | 2,430 | 2,430 | 1,650.00 / 1,650.00 m |
| uav-003 (설악) | 1,850 m | 1,693.8 m | 없음 | 없음 (최소 여유 156.2 m) | 해당 없음 |
| uav-004 (한라) | 1,800 m | 1,920.9 m | 1,144 | 1,144 | 1,800.00 / 1,800.00 m |
| uav-005 (한라) | 2,050 m | 1,920.9 m | 없음 | 없음 (최소 여유 129.1 m) | 해당 없음 |

- kill 프레임이 Python 보간 기대값과 모두 같다. kill 때 고도와 DEM 차이는 0.00 m다. 교차 시점에서 멈추는 동작이 맞다.
- 같은 시나리오를 `--terrain-flat 0`으로 돌리면 kill이 없다(`qa/out/dem/mtn_flat`). DEM이 실제로 쓰였다는 대조다.
- Core 로그는 "terrain=dem 12001x8401 lat 33.0000..43.0000 lon 124.0000..131.0000"이다.

격자 북쪽 끝(43.0°N) 근처 (`qa/out/dem/north`, 3,000 프레임):

| 기체 | 조건 | 결과 |
|---|---|---|
| uav-001 | 격자 밖 43.03°N, 400 m 선회 | kill 없음 |
| uav-003 | 격자 밖 43.03°N, 30 m 선회 | kill 없음 (격자 밖 0 m 위) |
| uav-002 | 격자 밖 400 m에서 남쪽으로 들어온다(격자 안 지형 약 978 m) | 경계를 넘은 프레임 1,667에 kill. 그때 DEM 978.0 m, 기대 프레임과 같다 |
| uav-004 | 격자 안 42.985°N 127.5°E, DEM 820.0 m 위치에서 400 m로 시작(지면 아래 420 m) | kill 없음. 북쪽으로 날며 지형이 최고 979.9 m까지 올라가 3,000 프레임 끝에는 지면 아래 579.9 m였다 (QA-024) |

- 격자 밖은 0 m로 처리된다. 격자 안으로 들어오는 순간 DEM이 적용된다.
- 정정(2026-11-06): 처음 보고에는 uav-004 시작 지형을 979.9 m로 적었다. 이 값은 `dem_check.py` 결과의 `max_terrain_m`(궤적 전체의 최고 지형)이었고 시작점 값이 아니다. 시작점 DEM은 820.0 m다(Python 쌍선형 보간과 Core 적재 경고 값이 같다). 지면 아래 약 580 m도 궤적 끝의 최대 깊이다. 시작 고도가 지형보다 낮아 kill이 나와야 한다는 판정(QA-024)은 바뀌지 않는다. 다시 헷갈리지 않도록 `dem_check.py`에 `start_dem_m`·`start_clearance_m`을 더했다.
- 지면 아래에서 시작한 기체는 지면 이벤트를 걸지 않는다(`core/src/sim_core.cpp:546` 주석 "지면 아래 시작은 제외"). 지상 엔티티를 위한 설계로 보인다. 하지만 공중 기체가 DEM 아래에서 시작해도 경고·거부·kill이 없다. 시나리오 작성자가 DEM을 모르고 낮은 고도로 두면 지면 아래를 계속 난다(QA-024).
- 지형 가림(DEC-018)은 이번에 확인하지 않았다(18.10).

### 18.4 TC-QA-045 지형 인자 함께 쓰기

| 인자 | 결과 |
|---|---|
| `--terrain-flat 500 --terrain-dem data/dem/korea_glo90.json` | 시작한다. 로그 "terrain=dem 12001x8401 …". 평지 값은 조용히 무시된다 |
| `--terrain-dem … --terrain-flat 500` (순서 반대) | 같다. DEM을 쓴다 |
| `--terrain-dem data/dem/nonexist.json` | rc 1, "RawDemLoader: cannot open data/dem/nonexist.json" |

- 계약(`docs/00_core/10_contracts.md` DEM 절)은 "`--terrain-dem`과 `--terrain-flat`은 함께 쓰지 않는다"고 한다. Core는 둘을 함께 받아도 거부하지 않는다(`core/src/main.cpp:80~100`). PM 요청의 "거부되는지" 기준으로 불합격으로 했다(QA-025). 계약 문장이 거부를 요구하는지는 분명하지 않다(D-22).

### 18.5 TC-QA-046 긴 lockstep 결정성 (발사·생성·도달 포함)

`p5_payload_demo_5`, 같은 시드 3회, 84,000 프레임. 발사 82,543, 도달 83,032. 생성 엔티티 wpn-uav-001-01은 truth에 490 프레임(82,544~83,033) 나오고 2,501.4 m를 난다. 결과 JSON은 `qa/out/p5/r10L_summary.json`이다.

| 비교 | 결과 |
|---|---|
| 궤적 무리 | {1, 2, 3} 한 무리. 공통 범위 84,713 프레임, 최대 차이 0.0 m |
| MA 입력 첫 차이 | 없음 |
| LinkOutcome 집합·순서 차이 | 0 / 0 (프레임 2~84,793) |
| truth 이벤트(seq 맞춤) | 1,698건 공통, 바이트 차이 0. launch·spawn·impact·kill 프레임이 같다 |
| spawn 이벤트 바이트 | 3회 같다(SHA-1 앞 10자리 d2e7f302e7). §14.7에서 mm 단위로 달랐던 것이 같아졌다 |
| 0 지연 전달 (tx_time = rx_time) | 3회 모두 0건 |
| stale 항법 | 0 |

- 실행 1은 frame 0의 첫 구역 이벤트(seq 0)를 관찰자가 받지 못했다. seq 1(frame 50)부터는 같다. O-5와 같은 현상이다(18.8).
- `--activity-max-hz` 실행(r10hz2·50·0)도 각 1회씩 같은 시나리오로 끝까지 돌았다. 이벤트 종류·프레임은 위와 같다.

자원·처리 시간 (5 s 간격 표본, 실행 6회):

| 프로세스 | RSS 시작 → 끝 | 뒤 절반 증가 | CPU 평균 |
|---|---|---|---|
| Core | 26.5~26.8 → 26.5~26.8 MB | 0.0~0.2 MB | 49~62 % |
| Datalink | 23.0~23.2 → 23.1~23.6 MB | 0.0~0.3 MB | 33~53 % |
| Agent | 기동 직후 4.5 → 58.7~59.5 MB | 0.5~0.9 MB | 74~94 % |
| 관찰자(시험 도구) | 58 → 636~743 MB (10 Hz 이하), 약 1,295 MB (50 Hz·0) | 선형 증가 | 해당 없음 |

- Core·Datalink는 84,000 프레임 동안 메모리가 늘지 않는다. Agent는 기동 뒤 59 MB 근처에서 머문다. 뒤 절반 증가는 1 MB 아래다.
- 관찰자 RSS의 선형 증가는 시험 도구가 궤적·LinkOutcome을 모두 메모리에 모으기 때문이다. 시험 대상의 결함이 아니다.
- 처리 속도는 1분 구간마다 203~343 프레임/s이고 실행 안에서 줄어드는 추세가 없다. 실행 시간은 271~375 s다. 실행 사이 차이는 두 실행 줄을 함께 돌린 데다 UI 측정을 겹쳐 돌린 탓이다.
- 진행 중에 시험자의 실수로 두 배치의 부모 셸이 끝났다. r10L_base_3과 r10hz0_base_1은 처음부터 다시 돌렸다. 앞의 실행(base_1·2, hz2, hz50)은 이미 끝난 뒤였다.

### 18.6 TC-QA-047 StrikeActivity 보고 빈도

r10L_base_1 (uav-001 → gcs-01, 송신 48건):

| 시각(모의) | 종류 | 내용 |
|---|---|---|
| 1,650.88 s (frame 82,544) | 변경 보고 | 발사. payload_id sta1 |
| 1,651.0 s부터 1 s마다 | 주기 보고 | 내용 같음 |
| 1,660.66 s (frame 83,033) | 변경 보고 | 도달 뒤 상태(본문 해시가 바뀐다) |
| 1,661.0 s부터 실행 끝까지 1 s마다 | 주기 보고 | 내용 같음 |

- 변경 보고는 상태가 바뀐 두 번(발사, 도달)에만 나간다. 주기 보고는 1 s 간격을 정확히 지킨다. 같은 키의 최소 간격은 0.12 s(변경 보고 → 다음 주기 보고)다. 10 Hz 상한(0.1 s)보다 길다.
- payload_id는 sta1 하나다. 발사가 1건이라 0.1 s 안에 변경이 여러 번 생기는 경우가 없다. 그래서 StrikeActivity에서 상한이 실제로 막는 경우는 만들지 못했다. 상한 동작 자체는 SensorActivity로 확인했다(18.7).
- 발사 전에는 StrikeActivity가 한 건도 나가지 않는다. 송신 48건 중 1건은 BURST_LOSS로 떨어졌다. GCS 수신 본문 46건의 payload_id·해시가 송신 순서와 맞는다.
- 실행 6회 모두 같은 양상이다(송신 44~48건, 차이는 실행 끝 프레임 차이).

### 18.7 TC-QA-048 `--activity-max-hz` 실측

| 값 | 기체당 SensorActivity | 최소·최대 간격 | 기체당 대역 | 5기 합계 |
|---|---|---|---|---|
| 2 | 2.0 msg/s | 0.5 s / 0.5 s | 302 B/s | 10 msg/s, 1.5 kB/s |
| 10 (기본, r10L_base_1) | 10.0 msg/s | 0.1 s / 0.1 s | 1,512 B/s | 50 msg/s, 7.6 kB/s |
| 50 | 50.0 msg/s | 0.02 s / 0.02 s | 7,596 B/s | 250 msg/s, 38.0 kB/s |
| 0 (무제한) | 50.0 msg/s | 0.02 s / 0.02 s | 7,596 B/s | 250 msg/s, 38.0 kB/s |

- 값마다 간격이 1/hz로 정확하다. 50과 0이 같은 것은 프레임이 50 Hz라서다. 50 Hz 상한은 매 틱 보고와 구별되지 않는다.
- StrikeActivity는 네 값 모두 18.6과 같다(변경 2건 + 1 s 주기).
- 결과 JSON은 `qa/out/p5/r10_act_rate.json`이다.

### 18.8 TC-QA-049 Datalink 재시작 (DEC-052, DEC-055)

`qa/out/p5/dlr1`. 구역은 jam-site-01, 중심 (37.55, 128.617), 반경 3,000 m. 로그 경고·오류는 없다.

| 구간 | LinkOutcome 프레임 | 구역 안 수신 | 송신자만 구역 안 |
|---|---|---|---|
| 0 (재시작 전) | 94~1,030 | JAMMED 683, DELIVERED 0 | DELIVERED 994 |
| 1 (frame 1,034에 종료, 1,183에 시작) | 1,210~2,038 | 첫 결과 1,210. 1,214~1,248에 DELIVERED 48건(12쌍 × 4). 재발행 1,250 뒤 첫 JAMMED 1,254. 그 뒤 JAMMED 1,238, DELIVERED 0 | DELIVERED 1,262 |
| 2 (frame 2,040에 종료, 2,186에 시작) | 2,214~3,050 | 2,214~2,248에 DELIVERED 80건. 재발행 2,250 뒤 첫 JAMMED 2,254. 그 뒤 JAMMED 1,596, DELIVERED 0 | DELIVERED 1,242 |

- 재시작한 Datalink는 다음 재발행(1 s 주기)을 받은 뒤 구역 안 링크를 다시 끊는다. 첫 결과부터 첫 JAMMED까지 44·40 프레임(0.88·0.80 s)이다. DEC-052의 1 s 안이다.
- 첫 JAMMED 뒤에는 구역 안 수신의 DELIVERED가 0건이다. 송신자만 구역 안일 때는 계속 전달된다. DEC-055(수신단 판정)가 유지된다.
- 재시작 직후 다음 재발행까지 최대 1 s 동안 구역 안 수신이 전달된다(구간 1 48건, 구간 2 80건). 설계상 생기는 틈이다(O-6, D-21).
- 구역 밖·송신자만 구역 안에서 JAMMED가 1~5건 있다. 분류에 쓴 수평 거리 근사(구 근사, 앞뒤 프레임 위치)로 경계 근처가 잘못 분류된 것으로 본다.

### 18.9 TC-QA-050 frame 0 단발 이벤트 (O-5)

- r9 24회와 r10 6회에서 frame 0에 나오는 truth 이벤트는 `jam_zone`뿐이다. 관찰자가 frame 0 이벤트를 놓친 경우는 r9 24회 중 3회, r10L 3회 중 1회다. 놓친 경우에도 frame 50 재발행으로 구역을 알았다.
- Core는 onboard StoreLoadout을 첫 프레임과 수량이 바뀔 때 보낸다. Agent의 MS 포트는 이것을 구독하지 않는다. 시나리오의 탑재 수량에서 시작해 발사 보고로 줄인다(코드 확인). 그래서 첫 StoreLoadout을 놓쳐도 지금은 영향이 없다. Agent를 실행 중 다시 띄우면 수량이 시나리오 값으로 돌아갈 것으로 보이나 시험하지 않았다.
- 현재 영향은 없다. 앞으로 frame 0에 한 번만 나오는 이벤트(예: 시작 때 spawn)를 더하면 같은 방식으로 놓칠 수 있다. 결함으로 올리지 않았다.

### 18.10 TC-QA-051 UI 지도 (DEC-057, DEC-059)

층: 기본 NaturalEarthII(최대 레벨 2) 위에 로컬 TMS 영상(`/data/tiles/imagery/`, 최대 레벨 13), 지형은 CesiumTerrainProvider(`/data/tiles/terrain/`). 모의 원본, 엔티티 5개. 화면 출처 표기는 "Contains modified Copernicus Sentinel data 2025-2026 (Sentinel-2 L2A composite)"와 "Copernicus DEM GLO-90 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved"다.

| 화면 | 정지 FPS (p95) | 회전 중 FPS (p95) | 힙 | 영상 / 지형 요청 | 대조(타일 없음) 정지 / 회전 FPS |
|---|---|---|---|---|---|
| 한반도 전체 1,500 km | 62.2 (33.4 ms) | 66.9 (20.7 ms) | 132 MB | 14 / 11 | 68.6 / 70.3 |
| 서울 15 km 수직 | 73.4 (16.7 ms) | 85.9 (12.7 ms) | 196 MB | 56 / 31 | 68.6 / 75.6 |
| 설악 8 km 기울임 | 38.4 (29.3 ms) | 77.4 (16.7 ms) | 165 MB | 181 / 112 | 77.2 / 85.1 |
| 한라 6 km 기울임 | 38.3 (50.1 ms) | 65.2 (25.0 ms) | 155 MB | 177 / 120 | 71.6 / 85.6 |
| 재밍 지역 3 km 기울임 | 53.6 (20.9 ms) | 78.9 (16.9 ms) | 255 MB | 69 / 48 | 79.7 / 86.4 |

- 내장 GPU, headless에서 모든 화면이 38 FPS 이상이다. 산악을 기울여 볼 때가 가장 낮다(정지 38 FPS, 대조의 약 절반). 정지 상태가 회전 중보다 낮은 것은 정지 측정이 타일 정착 직후라 지형 메시 처리가 겹치기 때문으로 본다.
- 요청은 영상 562건, 지형 1,243건이다. 실패한 요청과 4xx·5xx 응답은 0건이다.
- 콘솔 오류는 404 1건이다. 응답 수집에 잡히지 않았다. 타일 없는 대조에서도 타일 404 4건 외에 1건이 더 있었다. UI에 favicon이 없어서 생긴 `/favicon.ico` 요청으로 추정한다(확인하지 못함).
- 대조(로컬 타일 없음): 영상은 NaturalEarthII만, 지형은 EllipsoidTerrainProvider로 돌아간다. 출처 표기는 비어 있다. `tilemapresource.xml`·`layer.json` 404가 콘솔 오류로 남는다(O-7).
- 결과 JSON은 `qa/out/ui_map/r10/result.json`, 대조는 `qa/out/ui_map/r10_base/result.json`이다. 두 측정 모두 lockstep 배치가 함께 돌던 때라 CPU 경쟁이 있었다.

### 18.11 새 결함

#### QA-024 — DEM 아래에서 시작한 공중 기체가 지면 충돌 판정을 받지 않는다
- 담당 WP1 Core(또는 WP0 시나리오 검증) / 보통 / TC-QA-044
- 재현: `qa/scenarios/qa_dem_north.json`의 uav-004(42.985°N 127.5°E, DEM 820.0 m, 고도 400 m). `swarm-scenario export --out north.pb qa/scenarios/qa_dem_north.json` 뒤 `swarm_core --scenario north.pb --terrain-dem data/dem/korea_glo90.json`(또는 `qa/dem_check.py --case north`).
- 기대: 시나리오 적재 때 거부·경고하거나 시작 프레임에 kill(cause=ground).
- 실제: 경고 없이 시작하고 3,000 프레임 동안 지면 아래(시작 420 m, 끝 579.9 m)를 난다. `core/src/sim_core.cpp:546`이 시작 때 지면 아래인 엔티티는 지면 이벤트를 걸지 않는다.
- 비고: 지상 엔티티(지면 고도 0 근처 시작)를 위한 제외로 보인다. 평지 0 m에서는 생기지 않던 경우가 DEM에서는 시나리오 작성 실수로 쉽게 생긴다. D-20.
- 상태: 해소 (DEC-060, b591329). 18.16 재시험

#### QA-025 — `--terrain-flat`과 `--terrain-dem`을 함께 주어도 거부하지 않는다
- 담당 WP1 Core / 낮음 / TC-QA-045
- 재현: `swarm_core --terrain-flat 500 --terrain-dem data/dem/korea_glo90.json …` (순서 반대도 같다).
- 기대: 계약 "함께 쓰지 않는다"에 따라 시작 때 오류로 끝난다.
- 실제: 시작하고 DEM을 쓴다. 평지 값은 경고 없이 무시된다.
- 비고: 계약 문장이 Core의 거부를 요구하는지는 분명하지 않다. D-22.
- 상태: 해소 (DEC-061: 거부하지 않고 DEM을 쓰며 경고를 남긴다, b591329). 18.16 재시험

### 18.12 결함 상태 갱신

- QA-022: 해소 (DEC-053, IMP-CORE-023). TC-QA-044에서 DEM 적재와 지면 충돌을 확인했다. 지형 가림(DEC-018)은 아직 확인하지 않았다.

### 18.13 결정 확인 항목

| # | 상태 | 비고 |
|---|---|---|
| D-20 | 결정 (DEC-060) | QA-024. 지면 아래에서 시작한 공중 엔티티를 시나리오 검증에서 거부할지, 시작 프레임에 kill할지, 지금처럼 둘지 |
| D-21 | 확인 필요 | O-6. Datalink 재시작 직후 다음 재발행까지(최대 1 s) 구역 안 전달을 허용할지. 막으려면 Datalink가 시작 때 구역을 조회하거나 Core가 새 참여자에게 즉시 발행해야 한다 |
| D-22 | 결정 (DEC-061) | QA-025. "함께 쓰지 않는다"가 Core의 거부를 뜻하는지 |

### 18.14 관찰

- O-6: Datalink를 재시작하면 다음 구역 재발행까지 0.80~0.88 s 동안 구역 안 수신 48·80건이 전달되었다. DEC-052의 1 s 상한 안이다.
- O-7: 로컬 타일이 없을 때 UI가 대체 층으로 돌아가는 것은 맞다. 하지만 탐지 요청의 404가 콘솔 오류로 남는다. 동작에는 영향이 없다.
- O-5 갱신: 18.9.

### 18.15 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| DEM 지형 가림(DEC-018) | 이번 요청 범위 밖이다. 산 뒤 표적 시나리오가 필요하다 |
| StrikeActivity 10 Hz 상한이 실제로 막는 경우 | 시나리오에 발사가 1건뿐이다. 0.1 s 안의 연속 변경을 만들지 못했다 |
| Agent 재시작 뒤 StoreLoadout 수량 | 코드 확인만 했다 |
| 실제 GPU·창 모드 FPS | headless Chrome, 내장 GPU로만 쟀다 |
| 실버스(source=bus) UI 지도 | 모의 원본으로만 쟀다 |

### 18.16 재시험과 정정 (wp0-contracts 1decbcb, 2026-11-06)

wp0-contracts 1decbcb(QA-024·025 수정 b591329, DEC-060·061)를 병합하고 msvc-debug로 다시 빌드했다. WP1-2가 지적한 두 가지를 확인하고 TC-QA-044·045를 다시 돌렸다.

**uav-004 시작 지형 값 정정**

| 값 | 출처 | 뜻 |
|---|---|---|
| 820.0 m | DEM 42.985°N 127.5°E 쌍선형 보간(행 11,982, 열 4,200 격자점), Core 적재 경고 "terrain 820.0 m" | 시작점 지형 |
| 979.9 m | 처음 실행 `qa/out/dem/north/result.json`의 `max_terrain_m` | 3,000 프레임 궤적 전체의 최고 지형 |
| −579.9 m | 같은 파일 `min_clearance_m`(프레임 3,000) | 궤적 끝의 최대 깊이 |

18.3 표와 QA-024 재현 문장을 고쳤다. 판정(DEM 아래 시작 기체가 kill되지 않음 = 결함)은 그대로다.

**QA 시나리오 enum 표기**

- `swarm_core --scenario`에 시나리오 JSON을 직접 주면 "scenario proto json: unknown enum value: 'lockstep'"으로 끝난다. QA 시나리오만이 아니라 저장소 예제 `scenario/examples/p5_payload_demo_5.json`도 같다.
- 계약(`docs/00_core/10_contracts.md` 시나리오 항목)은 `Scenario`의 필드 구성이 `scenario/` JSON Schema와 같고 "`swarm_core --scenario`에 줄 파일은 `swarm-scenario export`로 만든다"고 한다. 스키마의 enum은 소문자다(`RunMode: realtime, lockstep, freerun`). Core 도움말도 "(.pb 또는 proto JSON, swarm-scenario export로 만든다)"이다.
- `qa/scenarios/` 15개 모두 `swarm-scenario validate`에서 OK다. export하면 `.pb`와 `RUN_MODE_LOCKSTEP` 형식의 proto JSON이 나오고 Core가 읽는다. QA 도구(`qa/harness.py`)는 처음부터 export한 `.pb`를 Core에 준다.
- 그래서 시나리오 파일은 계약 표기(작성 형식)에 맞으므로 바꾸지 않았다. 대문자 proto enum으로 바꾸면 스키마 검증과 QA 도구가 깨진다. 문제는 재현 문장이 export 단계를 빠뜨린 것이라 QA-024 재현 문장을 고쳤다. 결함으로 등록하지 않았다.

**TC-QA-044 재시험** (`qa/out/dem11/mtn`, `qa/out/dem11/north`, 각 7,000 프레임)

| 기체 | 시작 고도 / 시작 DEM | Core kill(ground) | 기대 |
|---|---|---|---|
| mtn uav-001 (설악) | 1,500 / 1,452.8 m | 178 | 178 |
| mtn uav-002 (설악) | 1,650 / 1,452.8 m | 2,430 | 2,430 |
| mtn uav-004 (한라) | 1,800 / 1,710.2 m | 1,144 | 1,144 |
| mtn uav-003·005 | 1,850·2,050 m | 없음 (최소 여유 156.2·129.1 m) | 없음 |
| north uav-004 | 400 / 820.0 m | 1 (sim_time 0) | 시작 프레임 (DEC-060) |
| north uav-002 | 400 / 0 m (격자 밖) | 1,667 (DEM 978.0 m) | 1,667 |
| north uav-001·003 | 400·30 m, 격자 밖 | 없음 | 없음 |

- Core는 적재 때 "warning: uav-004 starts below DEM terrain: alt 400.0 m < terrain 820.0 m; it will be killed (cause=ground) at the start frame (DEC-060)"을 남긴다.
- kill 이벤트 머리는 frame 1, sim_time 0이다. Core 단위 시험(TC-CORE-041)이 "시작 프레임"으로 확인하는 값과 같다.
- 산악 kill 3건과 격자 밖 0 m 결과는 10차와 같다. 판정: 통과.

**TC-QA-045 재시험** (`qa/out/dem11/flagtest.log`)

| 인자 | 결과 |
|---|---|
| `--terrain-flat 500 --terrain-dem …` | "warning: both --terrain-flat and --terrain-dem given; using DEM, flat value 500 m ignored (DEC-061)" 뒤 DEM으로 적재 |
| 순서 반대 | 같다 |
| 없는 DEM 파일 | rc 1, "RawDemLoader: cannot open data/dem/nope.json" |

- DEC-061이 "거부하지 않고 DEM 우선 + 경고"로 정했으므로 그 기준으로 통과다.

## 19. 11차 시험: DEM 가시선 차폐, StrikeActivity 보고 상한 (2026-11-06)

기준은 wp0-contracts 499e4bc다. 브랜치를 이 커밋으로 맞췄다. 1decbcb 이후 바뀐 파일은 QA 문서와 `qa/dem_check.py`뿐이어서 18.16의 msvc-debug 빌드를 그대로 썼다. WP 코드는 고치지 않았다. 시험 도구는 `qa/` 안에 새로 만들었다.

### 19.1 방법

| 항목 | 내용 |
|---|---|
| 가시선 배치 | `qa/los_check.py`(새 도구)가 `qa/scenarios/qa_los.json`을 만든다. 설악산 대청봉(38.1192°N 128.4650°E, DEM 1,692.5 m)과 한라산 정상부(33.3617°N 126.5358°E, DEM 1,919.3 m)를 사이에 두고, 정상 서쪽 약 1.5 km에 정지 센서 기체를, 동쪽 약 1.0·1.2 km에 정지 지상 표적(DEM + 2 m)을 둔다. 센서는 같은 위치에서 고도만 다른 4기(경계 고도 −150, −1, +1, +150 m)와 표적 동쪽으로 옮긴 1기다. 카메라는 hfov·vfov 30°, 거리 8,000 m이고, `default_az_deg`·`default_el_deg`로 표적을 겨눈다. 정지 기체의 자세는 항등(FRD = NED)이다 |
| 가시선 기대값 | 같은 도구가 Python으로 Core와 같은 식을 따로 계산한다. 표본 수 n = clamp(ceil(d/50), 2, 4000), 표본 k = 1..n−1, 광선 고도 = a.alt + s(b.alt − a.alt) − s(1−s)d²/(2·6,378,137), 지면은 DEM 쌍선형 보간(격자 밖 0 m), 끝점에서 50 m 안(min(s, 1−s)·d ≤ 50 m)은 0.5 m 허용, 광선 < 지면 − 허용이면 가림. 거리·FOV도 같은 좌표식으로 계산한다. 50 m 표본으로 경계 고도를 0.01 m까지 이분법으로 구하고, 5 m·1 m 표본으로도 다시 구했다 |
| 가시선 실행 | lockstep 300 프레임 두 번: `--terrain-dem data/dem/korea_glo90.json`(`qa/out/los/dem`)과 `--terrain-flat 0`(`qa/out/los/flat`). `onboard/<id>/Detection`을 (센서, 대상)별로 세어 기대값과 견준다 |
| 연속 발사 배치 | `qa/strike_burst.py`(새 도구)가 `qa/scenarios/qa_burst.json`을 만든다. 정지 사수 uav-001(37.5°N 128.0°E, 500 m), sta1 agm_short 6발, sta2 agm_short 2발. 평지 0 m의 정지 지상 표적 6개(tgt-a~e, 북쪽 1.0~1.5 km; tgt-far, 북쪽 7 km). GCS는 남쪽 2 km. 링크 손실 0. lockstep 2,500 프레임(50 s) |
| 명령 주입 | `qa/strike_burst_agent.py`(새 도구)는 실제 `swarm_agent.cli`를 띄우고 `flocking_basic`만 정해진 MA 프레임에 StrikeCommand를 내는 관찰용 MA로 바꾼다. MA 포트로 받은 StrikeActivity도 기록한다. 명령은 프레임 100(sta1→tgt-a), 101(sta1→tgt-b), 102(sta1→없는 표적), 103(sta1→tgt-far, 사거리 밖), 150(sta2→tgt-c), 그리고 1차 실행(`qa/out/burst/p1`)에서 잰 도달 프레임에 맞춘 361(sta1→tgt-d, 1번 무장 도달 프레임)과 443(sta2→tgt-e, 3번 무장 도달 2프레임 뒤)이다 |
| 보고 비교 | Core가 낸 `onboard/uav-001/StrikeActivity`(기준)와 GCS가 받은 `swarm/gcs-01/rx/ms/StrikeActivity`를 견준다. Agent `--activity-max-hz 10`(기본, `qa/out/burst/h10`)과 `0`(`qa/out/burst/h0`)을 같은 명령으로 돌렸다 |

### 19.2 결과 요약

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-052 | DEM에서 산릉이 가리면 FOV·거리 안이어도 Detection이 없고, 고도를 높이거나 옮기면 Detection이 나오는가 | 통과 |
| TC-QA-053 | 같은 배치의 `--terrain-flat 0` 대조에서 가려지지 않는가 | 통과 |
| TC-QA-054 | 판정 경계(50 m 표본, 끝점 0.5 m 허용)가 Python 단면 계산과 맞는가 | 통과 (O-8) |
| TC-QA-055 | 0.1 s 안의 연속 변경에서 10 Hz 상한이 보고를 합치거나 늦추는가, 마지막 상태가 전달되는가 | 통과 |
| TC-QA-056 | `--activity-max-hz 0` 대조, 같은 프레임 안 두 변경 | 부분 통과 (QA-026) |

### 19.3 TC-QA-052 DEM 가시선 차폐와 트임

센서 기체에서 표적까지의 50 m 표본 최소 여유(광선 − 지면 + 허용, 음수면 가림)와 300 프레임 동안의 Detection 수다. 거리는 모두 카메라 거리 8,000 m 안이고 FOV 안이다.

| 센서 | 설악 고도 | 여유 | Detection | 한라 고도 | 여유 | Detection |
|---|---|---|---|---|---|---|
| low (경계 −150 m) | 2,404.9 m | −45.4 m | 0 | 2,144.8 m | −58.9 m | 0 |
| edge_lo (경계 −1 m) | 2,553.9 m | −0.29 m | 0 | 2,293.8 m | −0.41 m | 0 |
| edge_hi (경계 +1 m) | 2,555.9 m | +0.31 m | 300 | 2,295.8 m | +0.38 m | 300 |
| high (경계 +150 m) | 2,704.9 m | +12.2 m | 300 | 2,444.8 m | +5.9 m | 300 |
| moved (low 고도, 표적 동쪽) | 2,404.9 m | +49.8 m | 300 | 2,144.8 m | +29.0 m | 300 |

- 가리는 지점은 두 곳 모두 정상부다. 설악은 센서에서 1,980.5 m(지면 1,641.0 m), 한라는 1,688.7 m(지면 1,897.87 m) 지점이다. 표적 근처 지형이 가리는 경우가 아니다.
- 한라의 센서 4기는 한라 moved 기체(uav-010)도 본다(여유 +228~+419 m). 기대값에 넣었고 Detection 300/300이다.
- 14쌍 모두 Core 결과가 Python 기대와 같다. Core가 낸 거리(Detection의 range)도 Python 거리와 0.1 m 자리까지 같다. Core는 "terrain=dem 12001x8401"로 적재했다. SensorActivity는 10기 모두 300 프레임 active다.
- 판정: 통과. 지형 가림이 Detection을 막고, 고도를 높이거나 위치를 옮기면 Detection이 나온다.

### 19.4 TC-QA-053 평지 대조

- 같은 시나리오를 `--terrain-flat 0`으로 돌렸다. 14쌍 모두 Detection 300/300이다. 최소 여유는 +1,256 m 이상이다.
- 거리는 DEM 실행과 같다. 표적 고도는 DEM + 2 m 그대로이므로 기하는 같고 지형만 다르다.
- 판정: 통과.

### 19.5 TC-QA-054 판정 경계

| 지점 | 50 m 표본 경계 고도 | 5 m 표본 | 1 m 표본 | 단면 길이·표본 수 |
|---|---|---|---|---|
| 설악 | 2,554.86 m | 2,556.05 m | 2,556.09 m | 2,822.2 m, 56 |
| 한라 | 2,294.84 m | 2,297.79 m | 2,297.82 m | 2,781.5 m, 55 |

- Core 판정은 50 m 표본 계산과 경계 ±1 m에서 같다(edge_lo 가림, edge_hi 탐지).
- 5 m 표본으로 보면 edge_hi도 가림이다(여유 설악 −0.04 m, 한라 −0.77 m). 50 m 표본은 꼭짓점 사이를 건너뛰므로 경계가 세밀 계산보다 설악 1.23 m, 한라 2.98 m 낮다. 계약의 50 m 간격을 따르는 결과다(O-8).
- 끝점 0.5 m 허용: 가리는 정상부는 표적에서 840 m, 1,090 m 떨어져 있어 허용 구간(끝점 50 m 안) 밖이다. 이 배치에서는 허용이 판정을 가르지 않는다. 표적이 지면 위 2 m여서 표적 쪽 끝점 구간의 여유도 양수다.
- 판정: 통과.

### 19.6 TC-QA-055 10 Hz 상한

Core 기준 변화와 GCS 첫 수신 시각(모의 시간)이다. 지연은 GCS 첫 수신 − Core 변화 시각이다. 도달 시각은 프레임 안의 도달 시점이다.

**sta1**

| Core 프레임 (s) | 변화 | 10 Hz 수신 (지연) | 0 Hz 수신 (지연) |
|---|---|---|---|
| 100 (2.000) | LAUNCHED w01 | 2.06 (60 ms) | 2.06 (60 ms) |
| 101 (2.020) | LAUNCHED w02 | 없음 (합쳐짐) | 2.08 (60 ms) |
| 102 (2.040) | REJECTED unknown_target | 없음 (합쳐짐) | 2.10 (60 ms) |
| 103 (2.060) | REJECTED out_of_range | 2.16 (100 ms) | 2.12 (60 ms) |
| 361 (7.220) | LAUNCHED w04 | 없음 | 없음 |
| 361 (7.235) | IMPACT w01 | 7.28 (45 ms) | 7.26 (25 ms) |
| 362 (7.260) | IMPACT w02 | 7.38 (120 ms) | 7.28 (20 ms) |
| 697 (13.945) | IMPACT w04 | 13.98 (35 ms) | 14.00 (55 ms) |

**sta2**

| Core 프레임 (s) | 변화 | 10 Hz 수신 (지연) | 0 Hz 수신 (지연) |
|---|---|---|---|
| 150 (3.000) | LAUNCHED w03 | 3.06 (60 ms) | 3.06 (60 ms) |
| 441 (8.830) | IMPACT w03 | 8.88 (50 ms) | 8.88 (50 ms) |
| 443 (8.860) | LAUNCHED w05 | 8.98 (120 ms) | 8.92 (60 ms) |
| 779 (15.585) | IMPACT w05 | 15.62 (35 ms) | 15.64 (55 ms) |

- 무장 id는 `wpn-uav-001-NN`이다. 번호는 사수의 스테이션 전체에서 이어진다. sta1이 w01·w02·w04, sta2가 w03·w05다.
- 두 모드에서 Core 변화 12건(프레임·상태·이유·무장)은 같다. 명령 지연은 0 프레임이다. Agent MA 포트는 두 모드 모두 12건을 Core 다음 프레임에 받았다.
- 10 Hz: 20 ms 간격 네 변화 중 가운데 둘(LAUNCHED w02, REJECTED unknown_target)이 합쳐져 GCS에 나오지 않는다. 마지막 REJECTED out_of_range는 다음 허용 시점에 최신 값으로 왔다. 상한 때문에 늦어진 변화는 IMPACT w02와 LAUNCHED w05이며 0 Hz보다 60~100 ms 늦다. 최대 지연은 120 ms다.
- 키(메시지, payload_id)마다 마지막 상태(sta1 IMPACT w04, sta2 IMPACT w05)가 GCS에 왔다. 1 s 주기 보고도 이어졌다(sta1 52건, sta2 50건 수신). 손실 0, 버스 드롭 0이다.
- 판정: 통과. DEC-056 "제한으로 미룬 변화는 다음 허용 시점에 최신 값으로 보낸다"와 맞다.

### 19.7 TC-QA-056 0 Hz 대조와 같은 프레임 변화

- `--activity-max-hz 0`에서는 합쳐짐 없이 변화마다 GCS에 왔다. 지연은 20~60 ms로 상한과 무관한 기본 지연이다.
- 프레임 361에서 sta1은 LAUNCHED w04(7.220 s)와 IMPACT w01(7.235 s)을 함께 냈다. 이 프레임의 앞 변화 LAUNCHED w04는 0 Hz와 10 Hz 모두 GCS에 오지 않았다. GCS 기록에는 w04가 도달(IMPACT w04)할 때 처음 나온다. 발사부터 도달까지 6.7 s 동안 GCS는 w04가 발사된 것을 알 수 없다.
- 원인은 Agent 런타임이다. `agent/src/swarm_agent/runtime.py:368` `_note_activity`는 키별로 마지막 본문만 남긴다. `_report_activity`(380행, 틱마다 534행에서 호출)는 한 틱에 키 하나를 한 번 보낸다. 그래서 같은 틱 안의 앞 변화는 남지 않는다.
- 마지막 상태는 두 모드 모두 전달되었다.
- 판정: 부분 통과. 같은 프레임 변화의 손실을 QA-026으로 등록했다. 계약이 이 합침을 허용하는지는 D-23으로 정리했다.

### 19.8 새 결함

#### QA-026 — 같은 프레임에 같은 키가 두 번 바뀌면 앞 변화가 GCS에 보고되지 않는다
- 담당 WP2 Agent 런타임(또는 WP0 계약) / 낮음 / TC-QA-056
- 재현: `uv run python qa/strike_burst.py --out qa/out/burst/p1 --hz 0` 뒤 `uv run python qa/strike_burst.py --out qa/out/burst/h0 --hz 0 --impact-from qa/out/burst/p1`. 프레임 361에 sta1의 1번 무장이 도달하고, 같은 프레임에 sta1에서 4번째 무장(w04)이 발사된다.
- 기대: DEC-051 "변화 시 보고"에 따라 LAUNCHED w04가 GCS에 한 번은 도착한다.
- 실제: `--activity-max-hz` 0과 10 모두 GCS가 LAUNCHED w04를 받지 못한다. 그 프레임에서는 IMPACT w01만 보내고, w04는 도달 보고(IMPACT w04)에서야 GCS에 나온다. MA 포트는 두 변화를 모두 받는다.
- 비고: DEC-056은 미룬 변화를 "최신 값으로" 보낸다고 하므로 합침 자체는 계약과 맞다고 볼 수도 있다. 그러나 제한이 없는 0 Hz에서도 생기고, StrikeActivity 키가 스테이션 단위여서 서로 다른 무장의 상태가 덮인다. 10 Hz에서는 같은 이유로 LAUNCHED w02도 빠졌다(19.6). D-23.
- 상태: 해소 (DEC-063, IMP-AGT-031). §20 재시험

### 19.9 결함 상태 갱신

- QA-022: 18.12에서 남긴 지형 가림(DEC-018) 미확인을 TC-QA-052~054로 확인했다.

### 19.10 결정 확인 항목

| # | 상태 | 비고 |
|---|---|---|
| D-23 | 확인 필요 | QA-026. 같은 키의 짧은 간격 변화를 어떻게 보고할지. (A) 현행 유지: 키별 최신 값만 보내고, 같은 프레임 변화와 상한 안 변화가 합쳐질 수 있다고 계약에 적는다 (B) 키 안의 변화를 순서대로 쌓아 상한 간격으로 모두 보낸다 (C) StrikeActivity 키를 (메시지, payload_id, weapon_entity)로 나눠 무장별 상태를 따로 보고한다. (B)·(C)는 최대 지연이나 보고 건수가 늘 수 있다 |

### 19.11 관찰

- O-8: 가시선 50 m 표본은 날카로운 정상부를 건너뛴다. 이번 배치에서 탐지 경계 고도가 5 m 표본 계산보다 설악 1.23 m, 한라 2.98 m 낮았다. 정상부를 1~3 m 높이로 넘겨 보는 효과다. 계약 표본 간격을 따른 결과이며 결함으로 보지 않았다.

### 19.12 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 끝점 0.5 m 허용이 판정을 가르는 배치 | 표적이 지면 위 2 m이고 가리는 지점이 끝점에서 멀다. 지면에 붙은 표적이나 표적 바로 앞 언덕 배치는 만들지 않았다 |
| 움직이는 센서, 자세가 있는 기체의 가림 | 정지 기체(항등 자세)만 썼다 |
| 능선 뒤 표적에 대한 Strike 발사 판정 | 이번 요청 범위 밖이다. Strike가 가시선을 쓰는지 확인하지 않았다 |
| realtime 모드의 상한 동작 | lockstep에서만 돌렸다 |
| SensorActivity·JammerActivity의 상한 | StrikeActivity만 시험했다 |

## 20. 12차 재시험: StrikeActivity 무장별 보고 키 (DEC-063, 2026-11-06)

wp0-contracts 80a1cda(계약 0.13.0, IMP-AGT-031 5a42d59 병합)로 브랜치를 맞췄다. 28fe67f 이후 바뀐 코드는 Agent 런타임·CLI와 API 버전뿐이고 Core·Datalink는 그대로여서 msvc-debug 빌드는 다시 하지 않았다. 바뀐 내용은 두 가지다. StrikeActivity 보고 키가 (메시지, payload_id, weapon_entity)가 되었다(`agent/src/swarm_agent/runtime.py` `_activity_key`). 그리고 종료 상태(IMPACT·MISSED·REJECTED)를 한 번 보낸 무장 키는 상태 저장소에서 지워져 1 s 전체 보고에서 빠진다.

### 20.1 방법

| 항목 | 내용 |
|---|---|
| 연속 발사 재현 | §19와 같은 시나리오·명령으로 `qa/strike_burst.py`를 다시 돌렸다. 1차(`qa/out/burst2/p1`, 0 Hz)에서 도달 프레임을 재고 10 Hz(`qa/out/burst2/h10`)와 0 Hz(`qa/out/burst2/h0`)를 돌렸다. 도달 프레임(361, 362, 441)과 명령 프레임은 §19와 같다 |
| 키별 분석 | `qa/strike_burst_keys.py`(새 도구). 키 (payload_id, weapon_entity)별로 Core 변화와 GCS 첫 수신을 맞춘다. 1 s 주기 송신 틱(송신 프레임 % 50 = 0)마다 보낸 키와 그 틱에 Agent가 아는 비행 중 무장(발사 프레임 < 틱 ≤ 종료 프레임)을 견준다. 종료 상태를 보낸 키가 다시 나오는지, 같은 키·다른 키 사이 변화 송신 간격도 잰다. 결과는 각 폴더의 `keys.json`이다 |
| 긴 실행 회귀 | `PREFIX=r12L qa/qa019_batch.sh 48400 84000 1 base`(기본 시나리오 `p5_payload_demo_5`, 84,000 프레임, 발사 1건). 10차 `r10L_base_1`과 `gcs_act.pkl.gz`·`link_io.pkl.gz`를 견주고, `qa/act_rate.py`로 SensorActivity 빈도도 다시 쟀다 |

### 20.2 결과 요약

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-056 | 같은 프레임 LAUNCHED w04 + IMPACT w01, 0 Hz 대조 (QA-026) | 통과 (재시험) |
| TC-QA-055 | 0.1 s 안 연속 변경에서 10 Hz 상한, 마지막 상태 전달 | 통과 (재시험) |
| TC-QA-057 | 1 s 전체 보고에 비행 중 무장만 나오고 종료 무장은 다시 나오지 않는가, 상한이 무장 키별인가 (DEC-063) | 통과 |
| TC-QA-047 | 긴 실행의 StrikeActivity 변경·주기 보고 | 통과 (재시험) |

### 20.3 TC-QA-056·055 재시험

Core 변화 12건은 §19와 같다(프레임·상태·이유·무장). GCS 첫 수신과 지연(GCS 첫 수신 − Core 변화 시각)이다.

| Core 프레임 (s) | 키 | 변화 | 10 Hz 수신 (지연) | 0 Hz 수신 (지연) | §19 10 Hz |
|---|---|---|---|---|---|
| 100 (2.000) | sta1/w01 | LAUNCHED | 2.06 (60 ms) | 2.06 (60 ms) | 2.06 |
| 101 (2.020) | sta1/w02 | LAUNCHED | 2.08 (60 ms) | 2.08 (60 ms) | 없음 |
| 102 (2.040) | sta1/(무장 없음) | REJECTED unknown_target | 2.10 (60 ms) | 2.10 (60 ms) | 없음 |
| 103 (2.060) | sta1/(무장 없음) | REJECTED out_of_range | 2.20 (140 ms) | 2.12 (60 ms) | 2.16 |
| 150 (3.000) | sta2/w03 | LAUNCHED | 3.04 (40 ms) | 3.04 (40 ms) | 3.06 |
| 361 (7.220) | sta1/w04 | LAUNCHED | 7.26 (40 ms) | 7.26 (40 ms) | 없음 |
| 361 (7.235) | sta1/w01 | IMPACT | 7.28 (45 ms) | 7.28 (45 ms) | 7.28 |
| 362 (7.260) | sta1/w02 | IMPACT | 7.30 (40 ms) | 7.30 (40 ms) | 7.38 |
| 441 (8.830) | sta2/w03 | IMPACT | 8.86 (30 ms) | 8.86 (30 ms) | 8.88 |
| 443 (8.860) | sta2/w05 | LAUNCHED | 8.92 (60 ms) | 8.92 (60 ms) | 8.98 |
| 697 (13.945) | sta1/w04 | IMPACT | 13.98 (35 ms) | 13.98 (35 ms) | 13.98 |
| 779 (15.585) | sta2/w05 | IMPACT | 15.62 (35 ms) | 15.62 (35 ms) | 15.62 |

- 같은 프레임의 LAUNCHED w04는 0 Hz와 10 Hz 모두 7.26 s에 GCS에 도착했다. §19에서 10 Hz로 빠졌던 LAUNCHED w02도 2.08 s에 도착했다. 빠진 변화는 두 모드 모두 0건이다.
- 키 6개(무장 5개, 무장 없는 거부 키 1개)마다 마지막 상태가 GCS에 왔다. 손실 0, 버스 드롭 0이다.
- TC-QA-056: 통과. QA-026 해소.
- TC-QA-055: 통과. 10 Hz에서 상한이 늦춘 변화는 REJECTED out_of_range 하나다. 같은 키(sta1, 무장 없음)의 REJECTED unknown_target을 보낸 뒤 100 ms가 지난 틱에 최신 값으로 보냈다(지연 140 ms). DEC-056과 맞다. 무장이 있는 변화는 키가 서로 달라 0 Hz와 같은 시각에 왔다.

### 20.4 TC-QA-057 1 s 전체 보고와 키별 상한

1 s 주기 송신 틱에 보낸 StrikeActivity 키(10 Hz와 0 Hz가 같다):

| 틱 (s) | 보낸 키 | 비행 중 무장 |
|---|---|---|
| 3 | w01, w02 (LAUNCHED) | w01, w02 (w03은 이 틱에 발사, Agent는 다음 틱에 안다) |
| 4~7 | w01, w02, w03 | w01, w02, w03 |
| 8 | w03, w04 | w03, w04 |
| 9~13 | w04, w05 | w04, w05 |
| 14~15 | w05 | w05 |
| 16 이후 | 없음 | 없음 |

- 주기 틱 13개 모두 보낸 키가 비행 중 무장과 같다. 종료 상태를 보낸 키는 주기 보고와 변화 보고 어디에도 다시 나오지 않았다. 무장 없는 거부 키(REJECTED)도 한 번 보낸 뒤 주기 보고에 나오지 않는다.
- GCS가 받은 StrikeActivity는 두 모드 모두 40건이다. §19는 10 Hz 102건이었다. 전과 달리 종료된 스테이션 상태가 실행 끝까지 1 s마다 반복되지 않는다.
- 상한: 10 Hz에서 같은 키의 변화 송신 최소 간격은 100 ms다(무장 없는 거부 키. 0 Hz에서는 20 ms). 같은 스테이션의 서로 다른 무장 키는 0~40 ms 간격으로 바로 나갔다(sta1 프레임 102·103·362·363, sta2 프레임 444). 상한은 무장 키별로 걸린다.
- 판정: 통과.

### 20.5 TC-QA-047 재시험 (긴 실행)

| 항목 | 10차 r10L_base_1 | 12차 r12L_base_1 |
|---|---|---|
| GCS StrikeActivity 수신 | 46건, 1,650.92 ~ 1,695.04 s(실행 끝) | 11건, 1,650.92 ~ 1,660.68 s |
| 본문 변화 | 2회(발사 1,650.92 s, 도달 1,660.68 s) | 같다 |
| 송신(LinkOutcome) | 48건 (DELIVERED 47, DROPPED 1) | 12건 (DELIVERED 11, DROPPED 1) |
| 같은 키 수신 최소 간격 | 0.1 s | 0.1 s |
| SensorActivity 빈도(기체마다) | 10.0 /s, 간격 0.1 s | 10.0 /s, 간격 0.1 s |

- 발사 변경 보고, 비행 중 1 s 주기 보고, 도달 변경 보고가 나오고, 도달 뒤에는 주기 보고가 없다. DEC-063 그대로다. 무장은 1건이라 수신 키는 하나다.
- DROPPED 1건은 시나리오의 링크 손실이며 10차와 같은 위치다.
- SensorActivity의 상한(10 Hz)과 주기 보고는 바뀌지 않았다.
- 판정: 통과.

### 20.6 결함 상태 갱신

- QA-026: 해소 (DEC-063, IMP-AGT-031). TC-QA-056 재시험 통과.

### 20.7 결정 확인 항목

| # | 상태 | 비고 |
|---|---|---|
| D-23 | 결정 (DEC-063) | QA-026. (C) 무장별 키 분리를 택했고, 종료 무장 키는 전체 보고에서 뺀다 |

### 20.8 관찰

- O-9: 무장 없는 StrikeActivity(REJECTED, weapon_entity 빈 값)는 스테이션마다 한 키를 같이 쓴다. 이번 재현에서는 20 ms 간격 거부 2건이 모두 도착했다(뒤 것은 100 ms 미룸). 0.1 s 안에 거부가 3건 이상 이어지면 가운데 것은 DEC-056에 따라 합쳐질 수 있다. 계약(DEC-063 "빈 weapon_entity는 한 키")과 맞다.
- 종료 무장이 빠지므로 모든 무장이 끝난 스테이션은 1 s 전체 보고에 StrikeActivity를 내지 않는다. 지상에서 스테이션의 마지막 상태는 마지막 변화 보고로만 알 수 있다. UI가 이 경우 표시를 어떻게 유지하는지는 이번에 보지 않았다.

### 20.9 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| MISSED 종료 상태 | 이번 재현에 빗나간 무장이 없다 |
| Agent 재시작 뒤 종료 무장 키 | Agent를 다시 띄우지 않았다 |
| UI의 스테이션 상태 표시 | UI를 띄우지 않았다 |
| realtime 모드 | lockstep에서만 돌렸다 |

## 21. 13차 시험: MISSED 종료, 능선 뒤 표적 Strike, realtime 상한, 끝점 허용 (2026-11-07)

기준은 wp0-contracts 286a5c4(12차 병합)다. 12차 이후 Core·payload·Datalink·Agent 코드 변경이 없어 msvc-debug 빌드는 다시 하지 않았다. §19.12·§20.9의 확인하지 못한 항목 가운데 Agent 재시작과 UI 표시는 이번 범위에서 뺐다.

### 21.1 방법

| 항목 | 내용 |
|---|---|
| MISSED·Sensor·Jammer 재현 | `qa/strike_cases.py --case cases`(새 도구, 평지 0 m, 링크 손실 0). Core onboard 상태를 진실로, GCS rx를 수신으로 본다. 10 Hz lockstep(`qa/out/cases/h10`), 0 Hz lockstep(`h0`), 10 Hz realtime(`rt10`) 세 번 돌렸다. 명령은 `qa/strike_burst_agent.py`가 정해진 MA 프레임에 낸다(이번에 SensorCommand·JammerCommand·조준점 StrikeCommand를 더했다) |
| 시나리오 (cases) | uav-001(500 m, 정지) agm_short 세 스테이션. sta1은 max_flight_time_s를 3 s로 재정의해 5 km 표적에 발사, sta2는 1 km 표적 tgt-a에 20 ms 간격 2발, sta3은 1 s 뒤 tgt-a에 1발. uav-002(500 m, 정지)는 카메라 cam0과 재머 jam0(반경 10 m로 재정의). 프레임 600~649에 SensorCommand enable, 700~749에 JammerCommand enable을 매 프레임 뒤집는다 |
| 능선 뒤 표적 | `qa/strike_cases.py --case ridge --point`. §19(TC-QA-052~054)의 설악 대청봉 배치를 그대로 쓴다. 능선 서쪽 같은 지점에 고도만 다른 사수 4기(차폐 경계 고도 th50 기준 −150 m, −1 m, +1 m, +150 m), 표적은 동쪽 사면 지상 2 m. seeker_fov_deg를 360으로 재정의해 FOV를 판정에서 뺐다. 네 사수 모두 프레임 100에 표적 지정 발사, 차폐 사수(−150 m)는 sta2로 표적 좌표(조준점) 발사도 한다. `--point`는 사수 초기 자세를 표적 방향(방위·내림각)으로 맞춘다. 첫 실행은 자세를 주지 않아 기수가 북쪽이었다(`qa/out/ridge/h10_north`, 21.4 참고) |
| realtime 연속 발사 | `qa/strike_burst.py`에 `--realtime`을 더해 §20과 같은 연속 발사 재현을 realtime 10 Hz로 돌렸다(`qa/out/burst2/rt10`). 키별 분석은 `qa/strike_burst_keys.py` |
| 끝점 0.5 m 허용 | `qa/los_edge.py`(새 도구). DEM(설악 일대)과 평지 0 m에 각각 센서·표적 쌍을 놓고 Core Detection을 허용 0.5 m 기대값과 허용 0 m 기대값 양쪽에 견준다. DEM 쌍은 표적 격자(AGL 0)와 표적에서 3 km 떨어진 센서(지면 위 300 m)를 훑어 골랐다 |
| 코드 확인 | `payload/src/payload_system.cpp` `on_strike_cmd`·`run_weapons`, `payload/src/weapon.cpp`, `core/src/sim_core.cpp`(make_terrain_los), `agent/src/swarm_agent/runtime.py` `_activity_key` |

### 21.2 결과 요약

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-058 | MISSED expired가 GCS에 한 번 도착하고 이후 1 s 전체 보고에서 빠지는가 | 통과 |
| TC-QA-059 | MISSED destroyed가 GCS에 한 번 도착하고 이후 빠지는가, 비행 중 표적 소멸 시 종료 상태 | 통과 |
| TC-QA-060 | 능선 뒤 표적 Strike: 발사 판정과 탐색기의 DEM 가시선 사용 | 통과 (D-24, O-10) |
| TC-QA-061 | realtime 모드에서 StrikeActivity 10 Hz 상한과 무장별 키 | 통과 |
| TC-QA-062 | SensorActivity·JammerActivity에 상한이 걸리는가 | 통과 |
| TC-QA-063 | DEM: 끝점 0.5 m 허용이 판정을 가르는 배치(지면에 붙은 표적, 표적 바로 앞 언덕) | 통과 |
| TC-QA-064 | 평지: 곡률 처짐만으로 끝점 표본 하나가 가리는 배치 | 통과 |

세 cases 실행과 realtime 연속 발사는 모두 마지막 프레임까지 돌았고 버스 드롭은 0이다. Core overrun은 lockstep debug에서 39(h10)·45(h0), realtime에서 0이다.

### 21.3 TC-QA-058·059 MISSED 종료

Core 변화(세 실행 모두 같다)와 GCS 첫 수신이다.

| Core 프레임 (s) | 키 | 변화 | 10 Hz lockstep 수신 | 0 Hz lockstep 수신 | 10 Hz realtime 수신 |
|---|---|---|---|---|---|
| 100 (2.000) | sta1/w01 | LAUNCHED | 2.06 | 2.06 | 2.042 |
| 100 (2.000) | sta2/w02 | LAUNCHED | 2.06 | 2.06 | 2.040 |
| 101 (2.020) | sta2/w03 | LAUNCHED | 2.08 | 2.08 | 2.062 |
| 150 (3.000) | sta3/w04 | LAUNCHED | 3.04 | 3.04 | 3.035 |
| 249 (5.000) | sta1/w01 | MISSED expired | 5.04 | 5.04 | 5.020 |
| 361 (7.235) | sta2/w02 | IMPACT proximity | 7.26 | 7.26 | 7.255 |
| 361 (7.235) | sta2/w03 | MISSED destroyed | 7.26 | 7.26 | 7.254 |
| 411 (8.235) | sta3/w04 | IMPACT proximity | 8.26 | 8.26 | 8.259 |

- 수신 건수(세 실행 같다): MISSED expired 1건, MISSED destroyed 1건, IMPACT 각 1건. LAUNCHED는 비행 시간만큼 1 s 주기 보고로 w01 3건, w02·w03·w04 각 6건이다.
- 종료 상태를 보낸 키는 그 뒤 변화 보고와 1 s 주기 보고 어디에도 다시 나오지 않았다(terminal_reappear 0). 5 s 틱에는 w01의 MISSED가 실렸고 6 s 틱부터 w01이 빠졌다. 8 s 틱에는 w04만 남았다.
- `strike_burst_keys.py`는 5 s 틱(송신 프레임 250)을 "비행 중 무장과 다름"으로 표시했다. MISSED(프레임 249) 변화 송신이 마침 주기 틱 프레임과 겹친 것이다. MISSED 수신은 1건뿐이고 다음 틱부터 빠졌으므로 결함으로 보지 않았다.
- MISSED expired는 `max_flight_time_s` 도달(`StepEnd::kExpired`) 때 난다. 5 km 표적에 3 s로는 닿지 못해 발사 3 s 뒤(프레임 249)에 끝났다. DEC-048대로 KillEvent는 없다.
- MISSED destroyed는 무장 자신이 다른 무장의 도달 살상반경 안에서 파괴된 경우다. w02 도달(프레임 361)의 살상 대상에 tgt-a와 w03이 같이 들어갔고, 같은 프레임에 w03이 MISSED destroyed로 끝났다. KillEvent는 tgt-a와 w03 두 건(cause impact)이다.
- 비행 중 표적이 사라진 w04(tgt-a는 프레임 361에 소멸)는 MISSED가 아니라 표적의 마지막 위치로 좌표 유도해 IMPACT proximity로 끝났다(살상 대상 없음, 도달 고도 1.1 m). 요청의 "표적 소멸"은 이 경로로 끝나며, MISSED destroyed는 무장 자신의 소멸을 뜻한다(O-11).
- 판정: TC-QA-058 통과, TC-QA-059 통과.

### 21.4 TC-QA-060 능선 뒤 표적 Strike

코드 확인:

- 발사 판정(`on_strike_cmd`)은 표적 지정 발사에서 거리 > max_range면 out_of_range, 거리 > lock_range이거나 탐색기 FOV 밖이거나 `visible()`이 거짓이면 lock_failed로 거부한다. `visible()`은 Core가 넘기는 LosFn(`payload::make_terrain_los(*terrain)`, `core/src/sim_core.cpp`)이며 센서 탐지와 같은 DEM 가시선 함수다.
- 조준점(좌표) 발사는 거리만 본다. 가시선·FOV 판정이 없다.
- 비행 중 탐색기(`weapon.cpp` `accel`)는 FOV(`in_seeker_fov`)만 보고 가시선은 보지 않는다. 표적이 살아 있는 동안 `run_weapons`는 표적의 실제 위치를 유도에 넘긴다. 지형은 지면 충돌 판정에만 쓴다.

실행 결과(`qa/out/ridge/h10`, 66 s):

| 사수 | 고도 (m) | Python 가시선 여유 (50 m 표본) | 발사 판정 | 종료 |
|---|---|---|---|---|
| uav-low sta1 | 2,404.9 | −45.391 (가림) | REJECTED lock_failed | - |
| uav-elo sta1 | 2,553.9 | −0.285 (가림) | REJECTED lock_failed | - |
| uav-ehi sta1 | 2,555.9 | +0.312 (트임) | LAUNCHED | 프레임 480 IMPACT ground, 표적 앞 731 m 능선 사면(고도 1,633.7 m) |
| uav-high sta1 | 2,704.9 | +12.171 (트임) | LAUNCHED | 프레임 607 IMPACT proximity, tgt-r 살상(표적에서 2.5 m) |
| uav-low sta2 (조준점) | 2,404.9 | −45.391 (가림) | LAUNCHED | 프레임 439 IMPACT ground, 표적 앞 950 m 능선 정상부(고도 1,689.5 m) |

- 발사 판정은 DEM 가시선을 쓴다. 거부 경계가 §19 센서 탐지 경계와 같은 자리(−0.285 m 가림, +0.312 m 트임)에 있다. GCS도 lock_failed 2건, LAUNCHED·IMPACT를 모두 받았다.
- 조준점 발사는 가시선과 관계없이 나갔고 능선에 부딪혔다.
- 경계 바로 위에서 쏜 ehi 무장은 발사 때는 가시선이 트였지만 비행 경로가 시선 아래로 처져 능선에 부딪혔다. 비행 중 탐색기가 가시선을 보지 않으므로, 이 무장이 비행 중 가려진 표적을 계속 추적했는지는 상태로 관찰할 수 없었다. 코드상으로는 추적을 유지한다.
- 판단: 결함이 아니라 관찰로 정리하고, 비행 중 가시선 처리를 D-24로 올린다. DEC-018은 "센서 탐지"를 FOV·최대 거리·DEM 가시선으로 판정한다고 정한다. 무장 탐색기는 대상이 아니다. DEC-019는 무장 성능 값(공개 일반값, 시나리오 재정의)만 정한다. 발사 판정 때 가시선을 보는 것은 `docs/00_core/11_wp_briefs.md` WP8 4항(StrikeCommand를 받으면 잔량·락온을 확인)과 맞다. 같은 항은 가시선 차폐를 센서 시험 항목으로만 적는다. 비행 중 가시선 상실이나 조준점 발사의 가시선 확인은 계약에 정해진 바가 없다.
- 기수 북쪽 첫 실행(`qa/out/ridge/h10_north`): 사수 기수가 북쪽이고 표적이 동쪽 약 90° 방향이었다. 발사 판정은 위와 같았다. 발사된 세 무장(조준점 포함)은 표적 쪽으로 돌지 않고 북쪽으로 32 s 날아가 표적에서 7.06~7.21 km 떨어진 곳에 IMPACT ground로 끝났다(O-10).
- 판정: 통과. 요청한 확인(가시선 사용 여부)을 기록했다. 발사 판정은 쓰고 비행 중 탐색기와 조준점 발사는 쓰지 않는다.

### 21.5 TC-QA-061 realtime 상한과 무장별 키

| 항목 | 10 Hz lockstep (§20, `burst2/h10`) | 10 Hz realtime (`burst2/rt10`) |
|---|---|---|
| Core 변화 / 빠진 변화 | 12 / 0 | 12 / 0 |
| GCS 수신 StrikeActivity | 40건 | 40건 |
| 변화 지연(GCS 첫 수신 − Core 변화) | 30~60 ms | 25~45 ms |
| 같은 키가 미룬 변화 | REJECTED out_of_range 1건, 140 ms | 같은 1건, 121 ms |
| 같은 키 최소 송신 간격 | 100 ms (무장 없는 거부 키) | 100 ms |
| 다른 무장 키 송신 간격 | 0~40 ms | 0~40 ms |
| 주기 보고 불일치·종료 키 재보고 | 0 / 0 | 0 / 0 |
| Core overrun | - | 0 |

- realtime에서도 상한이 같은 키에만 걸리고 무장 키끼리는 서로를 늦추지 않는다. 키별 마지막 상태가 모두 GCS에 왔다.
- cases realtime(`rt10`)에서도 같은 프레임 두 변화(sta2 w02 IMPACT, w03 MISSED destroyed)가 7.254·7.255 s에 모두 도착했다.
- realtime 지연이 lockstep보다 짧은 것은 lockstep의 20 ms 프레임 단위 관찰이 없기 때문이다.
- 판정: 통과.

### 21.6 TC-QA-062 SensorActivity·JammerActivity 상한

uav-002에서 50프레임(1 s) 동안 매 프레임 enable을 뒤집었다. Core 변화는 메시지마다 51건이다(시작 상태 포함).

| 실행 | GCS 수신 (실행 전체) | 창 안 수신 본문 변화 | 창 안 송신 간격 | 마지막 상태 |
|---|---|---|---|---|
| 10 Hz lockstep | 31건 | 11 | 100 ms (5프레임마다) | 같다 |
| 0 Hz lockstep | 71건 | 51 | 20 ms (매 프레임) | 같다 |
| 10 Hz realtime | 31건 | 11 | 100 ms | 같다 |

- 두 메시지 모두 같은 상한(키당 0.1 s)이 걸린다. 10 Hz에서는 창 안 변화 가운데 송신 시점의 최신 값만 나가고, 창이 끝난 뒤 마지막 값(카메라 active true, 재머 active false)이 GCS에 왔다. 마지막 수신 본문 해시가 0 Hz 실행과 같다.
- Core는 두 메시지를 매 프레임 낸다(1,100프레임에 1,100건). 상한은 Agent 송신에서 걸린다.
- 판정: 통과.

### 21.7 TC-QA-063·064 끝점 0.5 m 허용

DEM 배치(`qa/out/los_edge/dem`, 거리 약 3 km). "끝점 여유"는 표적 쪽 마지막 표본(표적에서 49~50 m)의 시선 − 지면, "중간 여유"는 그 밖 표본의 최소값이다(허용 없이 잰 값).

| 쌍 | 표적 AGL (m) | 끝점 여유 (m) | 중간 여유 (m) | 기대 (허용 0.5) | 기대 (허용 0) | Core Detection |
|---|---|---|---|---|---|---|
| A1 | 0 | −0.425 | 8.875 | 보임 | 안 보임 | 300/300 |
| A1 | 2 | 1.542 | 10.809 | 보임 | 보임 | 300/300 |
| A2 | 0 | −0.424 | 7.890 | 보임 | 안 보임 | 300/300 |
| A3 | 0 | −0.060 | 28.681 | 보임 | 안 보임 | 300/300 |
| B1 | 0 | −1.035 | 9.610 | 안 보임 | 안 보임 | 0 |
| B1 | 0.6 | −0.445 | 10.190 | 보임 | 안 보임 | 300/300 |
| B1 | 2 | 0.932 | 11.544 | 보임 | 보임 | 300/300 |
| B2 | 0 | −4.907 | 6.699 | 안 보임 | 안 보임 | 0 |
| B3 | 0 | −1.129 | 8.278 | 안 보임 | 안 보임 | 0 |

평지 배치(`qa/out/los_edge/flat`, 표적 고도 0, 동쪽 7,909.7 m 센서). 이분 탐색한 경계 고도는 허용 0.5 m에서 4.8429 m, 허용 0 m에서 4.8737 m다. 두 고도 사이에서는 곡률 처짐 때문에 표적 쪽 마지막 표본 하나만 수 mm 가린다.

| 센서 고도 (m) | 기대 (허용 0.5) | 기대 (허용 0) | Core Detection |
|---|---|---|---|
| 4.833 | 안 보임 | 안 보임 | 0 |
| 4.858 | 보임 | 안 보임 | 300/300 |
| 4.884 | 보임 | 보임 | 300/300 |

- 두 지형 모두 Core 결과가 허용 0.5 m 기대값과 전부 같다(불일치 0). 허용 0 m 기대값과 다른 쌍(허용이 판정을 가른 쌍)은 DEM 4쌍(A1·A2·A3 AGL 0, B1 AGL 0.6), 평지 1쌍이다.
- 지면에 붙은 표적은 표적 앞 마지막 표본에서 0.5 m 안으로 가리면 보인다(A 묶음). 표적 바로 앞 지면이 0.5 m 넘게 가리면 허용이 있어도 안 보인다(B 묶음). 같은 자리에서 표적을 0.6 m 올리면 판정이 바뀐다(B1).
- 허용은 양 끝점 50 m 안 표본에만 걸린다. 표적 쪽 표본은 표본 간격(d/n ≤ 50 m) 때문에 마지막 1개뿐이다.
- 판정: TC-QA-063 통과, TC-QA-064 통과. 평지 결과는 cm 아래 경계에서도 Core와 Python 계산이 같음을 보인다.

### 21.8 결함 상태 갱신

- 새 결함 없음.

### 21.9 결정 확인 항목

| # | 상태 | 비고 |
|---|---|---|
| D-24 | 확인 필요 | 무장의 가시선 처리 범위. 현재 발사 판정(표적 지정)만 DEM 가시선을 보고, 비행 중 탐색기와 조준점 발사는 보지 않는다. DEC-018은 센서 탐지만, DEC-019는 성능 값만 정한다. (A) 현행 유지: 발사 때만 가시선을 본다고 계약에 적는다 (B) 비행 중 가시선이 끊기면 탐색기 락을 풀고(좌표 유도 전환 또는 관성 비행) 다시 보이면 재획득한다 (C) (B)에 더해 조준점 발사에도 가시선 확인을 둔다. (B)·(C)는 프레임마다 무장별 가시선 계산이 늘어난다 |

### 21.10 관찰

- O-10: 무장은 사수 동체 x축 방향으로 발사되고 비례항법으로 유도된다. 표적이 기수에서 약 90° 벗어나면 접근 속도가 0에 가까워 무장이 돌지 않는다. 기수 북쪽 첫 실행에서 무장 3발(조준점 포함)이 7 km 넘게 북쪽으로 날아가 지면에 부딪혔다. 이번 배치는 seeker_fov_deg를 360으로 재정의해 표적 지정 발사의 FOV 판정을 뺀 경우다. 기본 프로파일(FOV 90°)에서는 표적 지정 발사가 lock_failed로 막힌다. 조준점 발사는 FOV 판정이 없어 기본 프로파일에서도 같은 결과가 날 수 있다. 비행하는 기체는 보통 진행 방향이 기수라 영향이 작다. 정지 기체를 쓰는 시나리오에서 참고할 사항이다.
- O-11: MISSED destroyed는 무장 자신이 다른 무장의 도달로 파괴된 경우다. 비행 중 표적이 사라지면 무장은 마지막 위치로 좌표 유도해 IMPACT(살상 대상 없음)로 끝난다. 지상에서 "표적을 잃은 무장"을 MISSED로 기대하면 어긋난다.
- DEM 능선 실행(lockstep debug)의 Core overrun은 411(66 s)로 평지보다 많다. 결과에는 영향이 없다.

### 21.11 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| Agent 재시작 뒤 종료 무장 키 | 이번 범위에서 뺐다 |
| UI의 스테이션 상태 표시 | 이번 범위에서 뺐다. UI는 StrikeActivity를 쓰지 않는다 |
| 비행 중 가려진 표적에 대한 탐색기 상태 | 탐색기 락 상태가 외부에 보고되지 않아 관찰하지 못했다. 코드 확인만 했다 |
| 움직이는 센서, 자세가 있는 기체의 가림 | 정지 기체만 썼다 |
| 센서 쪽 끝점 허용 | 센서가 지면 위 300 m 이상이라 센서 쪽 50 m 안 표본은 가리지 않는다. 지상 센서 배치는 만들지 않았다 |

## 22. 14차 시험: 합성 언덕 DEM으로 비행 중 가시선 상태 전환 (2026-11-07)

기준은 claude/qa-los-synth-1c65b5 c58aa48이다(d380d01 위에 이전 세션의 `qa/los_track.py` 초안 커밋을 얹은 것). IMP-PAY-008(94b6b0e)이 들어 있고 msvc-debug로 다시 빌드했다. wp0-contracts의 693c825(용어 정리)는 이 빌드에 들어 있지 않다. 대상은 DEC-064의 비행 중 처리다. 표적 지정 유도 객체는 탐색기–표적 가시선이 끊기면 락을 풀고, 마지막으로 본 표적 위치(고정점)로 좌표 유도한다. 다시 보이면 따라가기로 돌아간다. WP8 단위 시험 TC-PAY-015~017은 이미 통과했다.

### 22.1 방법

| 항목 | 내용 |
|---|---|
| 도구 | `qa/los_synth.py`(새 도구). `qa/los_track.py`의 관찰기(truth 궤적 기록)와 유도 객체 한 프레임 재계산(`weapon.cpp` advance_weapon의 Python 판, 부 스텝 5 ms)을 가져다 쓴다. 출력은 판정 요약(상태 구간, 전환 프레임, 일치/불일치)뿐이다. 원자료는 결과 폴더의 traj.json·result.json·analysis.json에 남는다 |
| 합성 DEM | 해석식 언덕 하나. z = 150·exp(−r²/2·80²) m, 중심 38.06°N 128.06°E, 그 밖은 0 m. `korea_glo90.json`과 같은 머리글(format=swarm-dem-grid, int16, little, south_to_north)이고 0.0003° 간격 401×401 격자다. 값은 정수 m로 반올림했고 Python도 같은 .bin을 읽는다. `los_synth.py dem`이 `qa/out/los_synth/dem/synth_hill.json`에 만든다 |
| 배치 | 사수 uav-s는 언덕 중심에서 서쪽 2,600 m, 남쪽 150 m, 고도 450 m에 정지해 있고 초기 자세는 발사 시점 표적 방향이다. 표적 tgt-m은 언덕 동쪽 900 m 평지(지상 2 m)에서 북쪽으로 50 m/s 스크립트 이동한다. agm_short는 seeker_fov_deg를 360으로 재정의했다(FOV를 판정에서 빼고 가시선만 본다). 프레임 100에 표적 지정 발사 1발을 쏜다. 시드는 20261107, lockstep 50 Hz, 링크 손실 0이다. 값은 Python 사전 비행(`los_synth.py design`)으로 골랐고 판정에는 쓰지 않는다 |
| 케이스 | hill: 표적 시작 n = −180 m(상실 1회 후 재획득). edge: n = −270 m(재획득 직후 그늘 가장자리에서 한 번 더 끊긴다). flat: hill과 같은 배치에 `--terrain-flat 0`. coord: hill DEM에서 같은 지점(지면 0 m)에 조준점 발사 |
| 기대 상태 | truth 프레임 k(Payload가 쓰는 프레임 시작 상태)의 유도 객체–표적 가시선. `qa/los_check.py` los()는 make_terrain_los와 같은 식이다(50 m 표본, 끝점 0.5 m 허용). 막히면 C, 트이면 T다(FOV 360°, 거리 ≤ lock_range). coord는 내내 A(조준점 좌표 유도)다 |
| 관측 상태 | truth k 상태에서 한 프레임을 다시 계산해 truth k+1과 견준다. 가설은 셋이다. T는 표적의 프레임 k 위치·속도, C는 고정점(마지막 T 프레임의 표적 위치)과 속도 0, A는 조준점이다. 오차 1e-4 m 안에 드는 가설을 그 프레임의 상태로 본다. 연소 종료(t = 4 s)가 걸친 프레임 299~301은 재계산 식이 부 스텝 경계와 어긋날 수 있어 비교에서 뺐다 |
| 결정성 | hill·edge를 같은 시드로 두 번씩 돌려(`*_a`, `*_b`) 유도 객체·표적 truth 궤적, truth 이벤트(프레임·시각·종류·대상), Core StrikeActivity 열을 비교했다(`los_synth.py same`) |

### 22.2 결과 요약

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-065 | 상태 전환 프레임이 Python 가시선 계산과 같은가 (hill) | 통과 |
| TC-QA-066 | 다시 보이면 따라가기로 돌아가는가, 연속 전환에서 고정점이 갱신되는가 (hill, edge) | 통과 |
| TC-QA-067 | 평지와 조준점 좌표 유도에 회귀가 없는가 (flat, coord) | 통과 |
| TC-QA-068 | 같은 시드 2회 실행의 결정성 (hill, edge) | 통과 |

모든 실행이 프레임 900까지 돌았고 truth 누락 프레임은 0이다. Core overrun은 lockstep debug에서 12~54였고 결과에는 영향이 없다. 로그 이상 항목은 실행마다 정상 종료 줄 1건뿐이다.

### 22.3 TC-QA-065·066 상태 전환과 재획득

프레임 번호는 truth 프레임이다. 유도 객체는 프레임 101부터 truth에 나온다.

| 케이스 | 기대(가시선) | 관측(재계산) | 비교 프레임 | 불일치 | 종료 |
|---|---|---|---|---|---|
| hill | T 101–159, C 160–306, T 307–754 | 같음 | 651 | 0 | 755 도달, 표적까지 1.62 m, tgt-m kill |
| edge | T 101–243, C 244–391, T 392–393, C 394, T 395–751 | 같음 | 648 | 0 | 752 도달, 표적까지 2.93 m, tgt-m kill |

전환 프레임 앞뒤의 Python 가시선 여유(가장 깊이 가린 표본의 광선 − 지면, m)는 다음과 같다.

| 케이스 | 전환 | 여유 (앞, 뒤) |
|---|---|---|
| hill | 159→160 T→C | +0.407, −0.234 |
| hill | 306→307 C→T | −0.496, +0.472 |
| edge | 243→244 T→C | +0.412, −0.218 |
| edge | 391→392 C→T | −0.005, +1.312 |
| edge | 393→394 T→C | +1.773, −0.874 |
| edge | 394→395 C→T | −0.874, +0.103 |

- 전환은 가시선이 바뀐 바로 그 프레임에서 일어났고 앞뒤 1프레임 어긋남도 없다. 여유가 −0.005 m인 프레임(edge 391)도 Core는 막힘으로 판정했다.
- C 구간의 고정점은 직전 T 프레임의 표적 위치다. edge의 두 번째 상실(394)은 393 프레임 표적 위치를 고정점으로 한 C 가설과 맞았다. 재획득 때마다 고정점이 새로 저장된다.
- 재획득 뒤 유도 객체는 표적에 도달했다. 상실 중에는 지면에 닿지 않고 고정점 쪽으로 날다가, 다시 보인 표적을 따라갔다.

### 22.4 TC-QA-067 평지·조준점 회귀

| 케이스 | 기대 | 관측 | 비교 프레임 | 불일치 | 종료 |
|---|---|---|---|---|---|
| flat | T 101–751 | 같음 | 648 | 0 | 752 도달, 표적까지 2.18 m, tgt-m kill |
| coord | A 101–738 | 같음 | 635 | 0 | 739 도달, 조준점까지 1.76 m, kill 없음(표적은 이미 지나감) |

평지에서는 같은 배치가 한 번도 C로 가지 않는다. hill의 C 구간은 DEM 언덕 때문에 생긴 것이다. 조준점 발사는 DEM 언덕이 있어도 내내 조준점 좌표 유도였다(DEC-064: 조준점 발사는 가시선을 보지 않는다).

### 22.5 TC-QA-068 결정성

| 비교 | 궤적 | 이벤트 | StrikeActivity | 판정 |
|---|---|---|---|---|
| hill_a / hill_b | 일치 | 일치 | 일치 | 결정적 |
| edge_a / edge_b | 일치 | 일치 | 일치 | 결정적 |

궤적은 truth의 위치·속도·alive 값을 그대로(반올림 없이) 비교했다.

### 22.6 결함 상태 갱신

- 새 결함 없음.

### 22.7 결정 확인 항목

| # | 상태 | 비고 |
|---|---|---|
| D-25 | 확인 필요 | OPN-055(유도 상태 버스 보고). 이번 시험은 보고 없이 truth 궤적의 한 프레임 재계산만으로 상태를 프레임 단위로 가렸다(오차 1e-4 m). 다만 연소 종료 프레임(비행당 3프레임)은 가리지 못한다. 재계산 식이 `weapon.cpp`와 같아야 하므로 유도 식이 바뀌면 QA 도구도 함께 고쳐야 한다. GCS·Agent는 이 방법을 쓸 수 없다. (A)를 택해도 QA 판정은 가능하다. (B)는 이 의존을 없앤다 |

### 22.8 관찰

- O-12: 50 m 표본 판정에서 전환 프레임 앞뒤 여유는 대부분 ±0.5 m 안이다. 유도 객체가 프레임마다 약 6 m를 움직이므로 전환 프레임은 표본 간격과 int16 반올림에 민감하다. Core와 Python이 같은 격자와 같은 식을 쓰므로 일치했다. 다른 표본 간격과 비교하면 1프레임 어긋날 수 있다.
- 표적 속도 50 m/s는 언덕 그늘(hill에서 C 구간 147프레임, 약 2.9 s)을 비행 시간 안에 빠져나오게 하려고 고른 값이다. 지상 표적으로는 빠르지만 판정 규칙에는 영향이 없다.

### 22.9 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 기본 FOV(90°)에서 재획득 조건의 FOV 판정 | FOV를 360°로 재정의해 가시선만 보았다. 재획득의 FOV·거리 조건은 코드 확인만 했다 |
| 연소 종료 프레임 299~301의 상태 | 재계산 식이 부 스텝 경계와 어긋날 수 있어 비교에서 뺐다. 앞뒤 프레임 상태와 가시선은 일치했다 |
| 실제 DEM(설악·한라)에서의 비행 중 전환 | 이번에는 합성 언덕만 썼다. `qa/los_track.py` move 케이스는 돌리지 않았다 |
| 다른 시드, realtime 모드 | 같은 시드 lockstep만 비교했다 |
| DEC-064 이전 빌드와의 궤적 비교 | 이전 빌드를 따로 만들지 않았다. 회귀는 평지·조준점 케이스의 규칙 일치로만 보았다 |

## 23. 15차 시험: P6 Gateway 통합 데모, 조준점 FOV 판정 (2026-11-08)

기준은 claude/qa-p6-gateway-8256f7 057e337(wp0-contracts와 같음)이다. msvc-debug를 Zenoh 1.10.2와 함께 새로 빌드했고(`qa/build_debug.bat`, `-DCMAKE_PREFIX_PATH=C:/dev/zenoh`), 서브모듈 `third_party/agra_lacal`은 45274ce다. Gateway 단위 시험은 이 빌드 환경에서 다시 돌려 35건 모두 통과했다. 대상은 두 가지다. 하나는 DEC-068 Gateway를 시뮬레이터 전체와 함께 돌리는 통합 경로다. 다른 하나는 DEC-066 조준점 FOV 판정의 발사 시점 응답이다. 지형 위 은폐·유도·도달 성능은 이번 범위가 아니다. OPN-060~063은 관찰만 했다.

### 23.1 방법

| 항목 | 내용 |
|---|---|
| A 구성 | Datalink, Agent(`qa/strike_burst_agent.py`: flocking_basic에 정해진 프레임 조준점 발사를 더함), Core(realtime 1배속, 50 Hz, `--terrain-flat 0`), agra_lacal CAL Server(`qa/scenarios/gw_lacal_server.yaml`: Gateway 설정과 같고 포트만 18765/18766), Gateway(`--gcs gcs-01`), 외부 CAL Client(`external_c2`)를 띄웠다. Gateway·CAL Server·외부 클라이언트는 `gateway/.venv`의 python으로 실행했다 |
| Gateway 래퍼 | `qa/gw_wrap.py`는 실제 진입점 `swarm_gateway.__main__.main()`을 그대로 부른다. 그 모듈의 `open_bus`·`start_gateway`만 감싸서 구독 키 표현식, 발행 키, 실제로 받은 표본 키, 카운터를 0.5 s마다 기록한다. Gateway 코드는 바꾸지 않았다. 멀티캐스트는 `--zenoh-config qa/scenarios/gw_zenoh_peer.json5`로 껐다 (D-27) |
| 외부 클라이언트 | `qa/gw_ext_client.py`. 13종을 모두 `swarm.<iface>`로 구독하고, 받은 메시지마다 직접 적재한 공개 XSD(A-GRA 6.0a)로 다시 검증한다. 서버 관리 포트 `/tap`으로 서버를 지난 모든 메시지 이름과 발신 서비스를 센다. `MA_TaskCommand`는 Gateway 변환기를 쓰지 않고 JSON을 직접 만든다(CapabilityID Label `<엔티티>/<작업>`, TaskID Label, 임의 UUIDv4) |
| A 시나리오 | `qa/scenarios/qa_gw_integ.json`(드라이버가 생성). gcs-01 1개와 기체 5대로 구성했다. uav-001~004는 dof2 기체로, 고도 500 m에서 1 km 간격으로 동쪽 8 km `task-001` move_to를 수행한다. 서로 응집하지 않도록 그룹을 기체마다 나눴다. uav-005는 정지 사수로 cam0, jam0, agm_short 2발을 실었다. 모든 기체에 cam0이 있다. 링크 손실은 0이다 |
| A 시간표(모의 s) | 30 외부 hold uav-001(`ext-hold-1`), return_to_base uav-002(`ext-rtb-1`) / 35~44 EXT 주입: uav-003 → gcs-01로 PeerAlgorithmMessage·Detection·FormationCommand를 1 Hz로 각 10건 / 45 uav-005 조준점 발사 / 70 GCS_LINK_CUT uav-003·004 15 s / 95 LINK_CUT gcs-01 15 s / 120 Gateway 강제 종료(PID, `taskkill /T /F /PID`), 130 다시 기동 / 140 외부 hold uav-003(`ext-hold-2`), 145 외부 CANCEL `ext-hold-1` |
| A 판정 근거 | 관찰자가 `swarm/gcs-01/rx/**`·`swarm/gcs-01/tx/**`·`link/outcome/**`·truth/state를 기록한다. 외부 수신은 수신 시각(epoch)을 모의 시각으로 바꿔 구간별로 셌다 |
| A 실행 | r1, r2, r3 세 번. r1은 드라이버 종료 단계의 잠금 버그(QA 도구)로 결과 파일을 쓰지 못했고, 원자료(ext.json, gw*.json)만 썼다. r2는 시간표대로 실행했다. r3은 재기동 Gateway가 LA-CAL 구독을 마친 뒤에 외부 명령을 보내게 고쳤다(O-13). 아래 표는 r3 값이고, r2도 같은 판정이다 |
| B 구성 | `qa/fov_launch.py`. lockstep, 평지 0 m. 정지 사수 uav-001(고도 500 m, 기수 북쪽·수평)이 agm_short(FOV 90°, 축 고각 −30°)로 쏜다. 케이스마다 스테이션을 달리 쓰고(각 2발), 프레임 100부터 20 프레임 간격으로 조준점 1발씩 쏜다 |
| B 판정 근거 | Core `onboard/uav-001/StrikeActivity`의 상태·사유·weapon_entity, GCS가 받은 StrikeActivity, `onboard/uav-001/StoreLoadout`의 스테이션별 잔량, `truth/event` launch·spawn, truth/state 엔티티 수 |

```
uv run python qa/gw_integ.py --out qa/out/gw/r3
uv run python qa/fov_launch.py --out qa/out/fov/r1
```

### 23.2 결과 요약

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-069 | 외부 클라이언트가 VI·C2·P2P·MS 상태를 받고 공개 XSD 검증 통과 | 부분 통과. C2·P2P·MS는 통과했다. VI는 0건이다(D-26) |
| TC-QA-070 | EXT 메시지가 외부로 나가지 않음 | 통과 |
| TC-QA-071 | 외부 `MA_TaskCommand`(hold, return_to_base, CANCEL)가 Datalink를 거쳐 기체에 도달하고 동작이 바뀜 | 통과 |
| TC-QA-072 | GCS 링크 차단 시 외부 상태 메시지 감소·정지 | 통과 |
| TC-QA-073 | Gateway 프로세스를 끊었다 다시 붙여도 시뮬레이터 계속 진행, 재접속 뒤 양방향 회복 | 통과 (O-13) |
| TC-QA-074 | Gateway의 버스 범위: 구독 `swarm/gcs-01/rx/**`만, `truth/**` 미수신, 발행 `swarm/gcs-01/tx/c2/**`만 | 통과 |
| TC-QA-075 | 조준점이 탐색 FOV 안이면 LAUNCHED | 통과 |
| TC-QA-076 | FOV 밖이면 REJECTED `out_of_fov`, 잔량·엔티티 불변 | 통과 |
| TC-QA-077 | FOV 경계 앞뒤(축과 44.6~45.4°) | 통과 |

A(r3)는 프레임 8629까지 돌았다(모의 172.6 s). truth 누락 프레임은 0이고 overrun은 2다. 프로세스 이상 종료는 없었고, 로그 이상 항목도 없었다. Gateway 거부(`rejections`)·`invalid`·`send_failed`는 모두 0이다.

### 23.3 TC-QA-069 외부 수신과 XSD

외부 클라이언트가 받은 메시지 수다(r3). 모든 메시지가 클라이언트 쪽 XSD 재검증을 통과했고 MessageHeader Mode는 모두 `SIMULATION`이다.

| L1 | UCI 메시지 | 내부 메시지 | GCS rx (Gateway 접속 중) | 외부 수신 | XSD 통과 |
|---|---|---|---|---|---|
| VI | `MA_NavigationReport`, `SystemStatus`, `MA_FlightCommandStatus`, `MA_FlightCapability` | — | 0 | 0 | — |
| C2 | `MA_TaskStatus` | TaskStatus | 12 | 12 | 12 |
| C2 | `MA_ApprovalRequest` | — | 0 | 0 | — |
| P2P | `MA_PackagePartnerStatusReport` | PeerStatus | 3,252 | 3,207 | 3,207 |
| P2P | `MA_LeaderUpdateRequest`, `MA_Entity` | — | 0 | 0 | — |
| MS | `PO_Activity` | SensorActivity | 5,110 | 5,060 | 5,060 |
| MS | `EA_Activity` | JammerActivity | 138 | 137 | 137 |
| MS | `StrikeActivity` | StrikeActivity | 6 | 6 | 6 |
| MS | `StoreLoadoutConfiguration` | — | 0 | 0 | — |
| 계 | | | | 8,422 | 8,422 |

- Gateway 카운터로 보면 `exported`와 `sent`가 같고(1차 6,515, 2차 2,024), 실패는 0이다. GCS rx와 외부 수신의 차이(PeerStatus 45, SensorActivity 50)는 측정 끝 구간에서 생긴다. 외부 클라이언트는 관찰자보다 먼저 기록을 끝낸다. Gateway 안에서 빠진 메시지는 없다.
- 13종 가운데 5종만 실제로 교환됐다. 나머지 8종은 GCS rx에 한 건도 오지 않았다. VI 4종은 기체가 GCS로 보내지 않는다(D-26). 조준점 발사의 StrikeActivity(LAUNCHED 프레임 2252, IMPACT 2496 `proximity`)는 외부에 도착했다.
- 외부 `MA_TaskStatus`는 hold·RTB를 `EXECUTION_PENDING` → `COMPLETED`/`CANCELED`로 보였다. 기체가 hold·RTB에 EXECUTING을 보고하지 않기 때문이다.

### 23.4 TC-QA-070 EXT 미발행, TC-QA-074 버스 범위

| 항목 | 값 |
|---|---|
| EXT 주입 (uav-003 → gcs-01) | PeerAlgorithmMessage 10, Detection 10, FormationCommand 10. GCS rx에 각 10건 도착 |
| Gateway가 받은 EXT | 1차 Gateway의 `rx_keys`: `p2p/PeerAlgorithmMessage` 10, `ms/Detection` 10, `c2/FormationCommand` 10. 카운터 `skipped_ext` 30 |
| 서버를 지난 메시지 (`/tap`) | Gateway(서비스 1·3) 발신: MA_TaskStatus, PO_Activity, EA_Activity, MA_PackagePartnerStatusReport, StrikeActivity. 외부(서비스 2) 발신: MA_TaskCommand 4. 13종 밖의 이름은 없다 |
| 구독 키 (1·2차 Gateway) | `swarm/gcs-01/rx/**` 하나 |
| 실제로 받은 표본 키 | `swarm/gcs-01/rx/*`만 (1차 6,545, 2차 2,024). `truth/**`·`onboard/**`·`link/**`·`sim/**`는 0 |
| 발행 키 | `swarm/gcs-01/tx/c2/TaskCommand`만 (1차 2, 2차 2) |

### 23.5 TC-QA-071 외부 명령 → 기체

| 외부 명령 | PUB | tx/c2 도달 | link/outcome | 기체 TaskStatus (GCS rx) | 외부 MA_TaskStatus |
|---|---|---|---|---|---|
| `ext-hold-1` hold uav-001 (30 s) | +OK, XSD 통과 | 5 ms, seq 0, dst uav-001 | DELIVERED | ACCEPTED, `task-001` CANCELLED(preempted) | EXECUTION_PENDING |
| `ext-rtb-1` return_to_base uav-002 (30 s) | +OK | 3 ms, seq 1 | DELIVERED | ACCEPTED → COMPLETED | EXECUTION_PENDING → COMPLETED |
| `ext-hold-2` hold uav-003 (140 s, 재기동 Gateway) | +OK | 7 ms, seq 0 | DELIVERED | ACCEPTED, `task-001` CANCELLED(preempted) | EXECUTION_PENDING |
| `ext-hold-1` CANCEL uav-001 (145 s) | +OK | 4 ms, seq 1, cancel=true | DELIVERED | CANCELLED | CANCELED |

기체 동작(truth). uav-004는 외부 명령을 받지 않은 대조 기체다.

| 기체 | 명령 | 명령 뒤 60 s 동쪽 이동 | 판정 근거 |
|---|---|---|---|
| uav-001 | hold (30 s) | +57 m (uav-004 +1,295 m) | 50~120 s 동안 명령 시점 위치에서 최대 330 m. 기본 반경 300 m 선회 |
| uav-002 | return_to_base (30 s) | −619 m | 출발점까지 거리 659 m → 90 s에 40 m, COMPLETED |
| uav-003 | hold (140 s) | −296 m (140~172 s, uav-004 +681 m) | 150 s 뒤 명령 시점 위치에서 최대 298 m |
| uav-001 | CANCEL (145 s) | — | 선회를 멈추고 침로를 유지했다(작업 없음 동작) |

### 23.6 TC-QA-072 GCS 링크 차단

r3 구간별 값이다. 외부 수신률은 외부 클라이언트가 받은 메시지 수를 모의 초로 나눈 값이다.

| 구간 (모의 s) | 주입 | 외부 수신 /s | GCS rx /s | GCS rx 발신 기체 | gcs-01 쪽 link/outcome |
|---|---|---|---|---|---|
| 50–70 | 없음 | 67.2 | 67.1 | 5대 | DELIVERED 1,341 |
| 72–85 | GCS_LINK_CUT uav-003·004 | 37.0 | 37.0 | uav-001·002·005 | DELIVERED 480, DROPPED/FAULT_INJECTED 390 |
| 87–95 | 해제 | 66.9 | 67.0 | 5대 | DELIVERED 536 |
| 97–110 | LINK_CUT gcs-01 | 0.0 | 0.0 | — | DROPPED/FAULT_INJECTED 870 |
| 112–120 | 해제 | 65.9 | 66.8 | 5대 | DELIVERED 535 |

부분 차단에서는 차단한 두 기체의 몫만큼 줄었고(−45%), GCS 전체 차단에서는 멈췄다. 해제 뒤 2 s 안에 원래 수준으로 돌아왔다. r2도 37.0/s, 0/s로 같았다.

### 23.7 TC-QA-073 Gateway 재기동

| 항목 | r3 | r2 |
|---|---|---|
| 종료 → 재기동 명령 (벽시계) | 10.0 s | 10.0 s |
| 재기동 → LA-CAL 구독 완료 | 9.7 s | 기록 없음 (첫 외부 수신까지 6.3 s) |
| Gateway가 없던 동안 모의 시각 진행 | 19.3 s / 벽시계 19.8 s | 9.9 s / 9.95 s |
| 그동안 GCS rx | 66.9 /s (5대 모두) | 66.0 /s |
| 그동안 외부 수신 | 17건(종료 직후 서버에 남아 있던 메시지), 이후 0 | 0.4 /s 이하 |
| truth 누락 프레임, Core 상태 | 0, RUNNING 유지 | 0, RUNNING 유지 |
| 재접속 뒤 | 외부 수신 61.1/s, 외부 명령 2건 처리(§23.5) | 60.4/s, 명령 2건 처리 |

Gateway가 끊긴 동안에도 Core·Datalink·Agent는 영향 없이 돌았다. CAL Server와 외부 클라이언트는 연결을 유지했고 오류도 없었다. 다시 붙은 Gateway는 서버에서 새 서비스 세션(서비스 3)으로 보였다.

### 23.8 TC-QA-075~077 조준점 FOV 판정 (DEC-066)

사수 고도는 500 m다. 각도는 조준점 방향과 탐색 축(기수 북쪽, 고각 −30°) 사이 각이고, 반각은 45°다. 방위 경계는 고각 −30°에서 52.45°다.

| 케이스 | 조준점 | 축과의 각 | 기대 | Core StrikeActivity | weapon_entity | launch·spawn | 잔량 (전 → 끝) | GCS 수신 |
|---|---|---|---|---|---|---|---|---|
| on_axis | 북 866 m, 지면 | 0.0° | LAUNCHED | LAUNCHED (명령과 같은 프레임) | wpn-uav-001-01 | 1·1 | 2 → 1 | LAUNCHED |
| behind | 남 1,500 m, 지면 | 131.6° | REJECTED | REJECTED `out_of_fov` | 없음 | 0·0 | 2 → 2 | REJECTED/out_of_fov |
| abeam | 동 1,500 m, 지면 | 80.9° | REJECTED | REJECTED `out_of_fov` | 없음 | 0·0 | 2 → 2 | REJECTED/out_of_fov |
| el_up_in | 북 1 km, 고각 +14.7° (762 m) | 44.7° | LAUNCHED | LAUNCHED | wpn-uav-001-02 | 1·1 | 2 → 1 | LAUNCHED |
| el_up_out | 북 1 km, 고각 +15.3° (774 m) | 45.3° | REJECTED | REJECTED `out_of_fov` | 없음 | 0·0 | 2 → 2 | REJECTED/out_of_fov |
| az_in | 방위 51.95°, 고각 −30° (38 m) | 44.6° | LAUNCHED | LAUNCHED | wpn-uav-001-03 | 1·1 | 2 → 1 | LAUNCHED |
| az_out | 방위 52.95°, 고각 −30° (38 m) | 45.4° | REJECTED | REJECTED `out_of_fov` | 없음 | 0·0 | 2 → 2 | REJECTED/out_of_fov |

- StoreLoadout는 프레임 0, 100, 160, 200에만 나왔다. 이는 처음 보고와 세 번의 발사 시점이다. 거부 때는 잔량 보고가 새로 나오지 않았고, 끝 잔량도 2 그대로다.
- truth/event는 launch 3, spawn 3으로 발사 수와 같다. 엔티티 수는 2(gcs, uav) → 5(유도 객체 3)다.
- 경계는 고각 방향(위쪽 45°)과 방위 방향 모두 축과의 각 ±0.3~0.4° 안에서 갈렸다. 단위 시험 TC-PAY-018(±0.2°)과 같은 규칙이 전체 실행에서도 성립한다.
- lockstep debug에서 Core overrun은 190이었다(rate 20). 판정에는 영향이 없다.

### 23.9 새 결함

| # | 심각도 | 내용 | 근거 | 담당 |
|---|---|---|---|---|
| D-26 | 중 | 통합 실행에서 Gateway 발행 13종 가운데 8종이 한 건도 나오지 않는다. VI 4종(`MA_NavigationReport`, `SystemStatus`, `MA_FlightCommandStatus`, `MA_FlightCapability`), `MA_ApprovalRequest`, `MA_LeaderUpdateRequest`, `MA_Entity`, `StoreLoadoutConfiguration`이다. 이 메시지들은 GCS rx에 오지 않는다. Agent가 GCS로 보내는 것은 C2 포트(TaskStatus), P2P 브로드캐스트(PeerStatus), MS 활동 보고(Sensor·Jammer·StrikeActivity)뿐이다(`agent/src/swarm_agent/ports.py:64`, `:173`, `runtime.py:415`). 기체 상태를 GCS로 보내는 VI 보고 경로가 없다. 그래서 P6 완료 기준 "VI·C2·P2P 주요 상호작용"의 VI는 단위 시험(TC-GW-003·010의 표본 주입)으로만 보였다. 외부 시스템은 기체 위치도 받지 못한다(PeerStatus의 위치는 변환에서 빠진다, OPN-060) | TC-QA-069 | WP3 Agent(보고 경로), WP0(어떤 VI 메시지를 어떤 주기로 GCS에 보고할지 결정, OPN-060과 함께) |
| D-27 | 하 | Gateway CLI에 `--no-multicast`가 없다. `BusConfig` 기본값은 멀티캐스트 스카우팅 켬이다. 다른 참여자(Core·Datalink·Agent·브리지)는 이 옵션을 쓰므로, Gateway만 같은 PC의 다른 버스와 섞일 수 있다. 우회: `--zenoh-config`에 `scouting.multicast.enabled=false` | §23.1 | WP9 |

### 23.10 결정 확인 항목

| # | 상태 | 비고 |
|---|---|---|
| D-26 | 확인 필요 | P6 완료 판정에 VI 통합 교환을 요구할지 정해야 한다. (A) 요구한다: VI 보고 경로를 만들고(D-26) OPN-060을 정한 뒤 다시 시험한다. (B) 요구하지 않는다: P6은 C2·P2P·MS 통합과 VI 단위 시험으로 판정하고 VI 통합은 P7(L1 전면 준수)로 넘긴다 |

### 23.11 관찰

- O-13: 재기동 Gateway가 LA-CAL 구독을 마치기 전에 외부가 PUB한 `MA_TaskCommand`는 서버가 +OK를 돌려주지만 받는 쪽이 없어 사라진다. r1에서는 재기동부터 구독까지 약 20 s가 걸렸다(r3은 9.7 s). 구독 1.6 s 전에 보낸 `ext-hold-2`는 tx/c2에 나오지 않았다. 외부 C2는 MA_TaskStatus가 오지 않는 것으로만 이를 알 수 있다. 기동 시간의 대부분은 XSD 적재로 보인다.
- O-14: 재기동한 Gateway는 `swarm/gcs-01/tx/c2/TaskCommand`의 `header.seq`를 0부터 다시 매긴다(1차 0·1, 2차 0·1). 이번에는 Datalink 전달과 기체 수락에 영향이 없었다(DELIVERED, ACCEPTED). OPN-063(같은 GCS 키의 발행자 구분)을 정할 때 재기동에 따른 seq 재시작도 함께 볼 항목이다.
- O-15: CAL Server 설정에서 `external_c2`의 `declared.sub`은 2종뿐이다. 그런데 서버는 13종 구독을 모두 받았다. agra_lacal에서 선언은 정보이고 강제되지 않는다.
- OPN-060~063 관찰. OPN-060: 외부가 받은 `MA_PackagePartnerStatusReport` 3,207건에 위치가 없고, VI도 오지 않아 외부는 기체 위치를 알 수 없다. OPN-061: 통합 실행에는 ApprovalRequest 자체가 없어 승인 왕복을 볼 수 없었다. OPN-062: 임시 규칙(hold, return_to_base, CANCEL)은 외부에서 직접 만든 JSON으로도 그대로 동작했다. OPN-063: 이번에는 UI 없이 Gateway만 gcs-01 키에 발행해 충돌이 없었다. LA-CAL 쪽에서는 서비스 세션으로 발신자가 구분되지만, 내부 키에서는 source가 `gcs-01` 하나다.

### 23.12 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| VI 4종·ApprovalRequest·LeaderUpdate·TrackShare·StoreLoadout의 통합 교환 | 시뮬레이터가 GCS로 보내지 않는다 (D-26) |
| UI와 Gateway가 같은 GCS 키에 함께 발행 | UI·브리지를 띄우지 않았다 (OPN-063) |
| 재밍 구역으로 GCS 수신 차단 | 링크 고장 주입(GCS_LINK_CUT, LINK_CUT)만 썼다 |
| CAL Server 재기동, 외부 클라이언트 재접속 | Gateway 재기동만 했다 |
| lockstep에서 Gateway 동작 | realtime만 했다. Gateway는 lockstep 참여자가 아니다 |
| B: 표적 지정 발사의 FOV, 비행 궤적·도달 | 범위 밖 (조준점 발사 시점 응답만) |

## 24. 16차 시험: D-26 재시험, VI 통합 교환과 MA_PositionReport (2026-11-08)

기준은 wp0-contracts 9d21a05(계약 0.14.0)이다. proto를 다시 생성했고 msvc-debug를 Zenoh 1.10.2와 함께 다시 빌드했다. Gateway 단위 시험은 43건 모두 통과했다. 대상은 DEC-071(Agent의 VI 보고), DEC-072(`MA_PositionReport` 추가 발행), DEC-073(Core의 SystemStatus 발행), D-27(`--no-multicast`), O-13(준비 완료 로그)이다. OPN-061~063은 Open 상태이고 이번에도 관찰만 했다.

### 24.1 방법

| 항목 | 내용 |
|---|---|
| 구성 | §23과 같다(`qa/gw_integ.py`, 기체 5대 + gcs-01, realtime 1배속, 평지, 링크 손실 0). Gateway는 `--no-multicast`로 띄웠다 |
| 추가한 것 | 외부 클라이언트가 `MA_PositionReport`를 `swarm.vi`·`swarm.p2p`에서 구독한다. 관찰자는 GCS가 받은 VI·PeerStatus의 내용을 기록한다. 55 s에 uav-004 SENSOR 고장을 주입하고 62 s에 해제한다. 재기동 Gateway의 `gateway: ready at` 로그를 보면 곧바로 외부 명령을 보낸다 |
| 실행 | r2: flocking_basic(§23과 같은 구성). r3wp: uav-001~004를 waypoint MA로 바꾼 구성(`--mover-ma waypoint`). flocking은 작업이 바뀌어도 비행 명령 ID가 그대로라 FlightCommandStatus 확인용으로 따로 돌렸다. r1은 QA 도구 오류(분석 단계 KeyError)로 결과가 없다 |
| 위치 비교 | 외부 `MA_PositionReport`를 GCS가 받은 내부 NavigationReport·PeerStatus와 좌표로 짝짓는다(같은 좌표가 반복되면 Timestamp에 가장 가까운 표본). 그 메시지의 모의 시각과 외부 수신 시점의 truth 두 가지와 비교했다. truth는 QA 비교에만 썼다 |
| 판정 근거 | `qa/gw_vi.py`(재분석: `uv run python qa/gw_vi.py qa/out/gw16/r2`). 아래 값은 표시가 없으면 r2다 |

```
uv run python qa/gw_integ.py --out qa/out/gw16/r2
uv run python qa/gw_integ.py --out qa/out/gw16/r3wp --mover-ma waypoint
```

### 24.2 결과 요약

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-078 | VI 4종과 `MA_PositionReport`를 외부에서 받고 XSD 통과, 종류별 개수가 기대값과 맞음 | 통과 |
| TC-QA-079 | `MA_PositionReport` 위치가 같은 시각 기체 상태와 맞음 | 통과 (항법 잡음 0 조건) |
| TC-QA-080 | 고장 주입·해제 때 SystemStatus 변화가 외부까지 나감 | 통과 |
| TC-QA-081 | 외부 hold·return_to_base에 대한 `MA_FlightCommandStatus` 변화가 외부까지 나감 | 조건부 통과. waypoint MA는 통과, flocking은 변화가 없다(D-28, O-18) |
| TC-QA-082 | GCS 링크 차단 시 VI 외부 발행이 줄고 해제하면 회복 | 통과 |
| TC-QA-083 | `--no-multicast` 기동, 준비 완료 로그 뒤 보낸 명령이 유실되지 않음 | 통과 |
| TC-QA-084 | TC-QA-069 재판정 | 통과. VI·C2·P2P·MS 모두 외부에서 받았다. 발신자가 없는 4종은 남았다(§24.8) |

두 실행 모두 프레임 8678까지 돌았다(모의 173.6 s). truth 누락 프레임은 0, overrun은 1~2다. 프로세스 이상 종료와 로그 이상 항목은 없다. Gateway의 `rejections`·`invalid`·`send_failed`·`internal_error`는 모두 0이다. 외부 수신은 r2 12,986건, r3wp 8,065건이고 XSD 실패는 0이다.

### 24.3 TC-QA-078 VI 수신과 개수

| UCI 메시지 | 토픽 | 외부 수신 | XSD 통과 | GCS rx (Gateway 접속 중) | 기대값 |
|---|---|---|---|---|---|
| `MA_NavigationReport` | swarm.vi | 656 | 656 | 666 | 아래 참고 |
| `MA_PositionReport` (NavigationReport) | swarm.vi | 656 | 656 | 666 | MA_NavigationReport와 같은 수 |
| `MA_PositionReport` (PeerStatus) | swarm.p2p | 3,209 | 3,209 | 3,253 | PeerStatus와 같은 수 |
| `SystemStatus` | swarm.vi | 9 | 9 | 9 | 기체당 처음 1건 + 고장·해제 변화 |
| `MA_FlightCommandStatus` | swarm.vi | 10 | 10 | 10 | 변화 시 (§24.6) |
| `MA_FlightCapability` | swarm.vi | 5 | 5 | 5 | 기체당 1건 |

- NavigationReport 기대값은 기체 수 × 1 Hz × 시간이다. GCS rx는 uav-001·002·005가 각 159건(기대 158.6 = 173.6 − LINK_CUT 15 s), uav-003·004가 145·144건(기대 143.6 = 추가 GCS_LINK_CUT 15 s 제외)이다.
- 외부 수신의 기대값은 외부 기록이 끝난 171 s와 Gateway 부재 20.7 s를 빼면 약 646건이다. 실제는 656건으로 기체별 +1~3건 차이다. 1 Hz 주기 경계와 구간 경계의 반올림으로 보이며 건별로 가리지는 않았다.
- Gateway 안에서 빠진 것은 없다. `exported.MA_NavigationReport`는 501 + 165 = 666으로 GCS rx(접속 중)와 같다. 외부와의 차이 10건은 외부 클라이언트가 약 2 s 먼저 기록을 끝낸 몫(5건/s)이다.
- 기체별 `MA_FlightCapability`는 `CapabilityID` Label(`uav-001/flight`)로 구분된다.

### 24.4 TC-QA-079 위치 정확도

| 항목 | NavigationReport → swarm.vi | PeerStatus → swarm.p2p |
|---|---|---|
| 외부 수신 / 내부 메시지와 짝지음 | 656 / 656 | 3,209 / 3,209 |
| 변환 오차 (내부 값과 차이) | 0 m | 0 m |
| 메시지 모의 시각의 truth 대비 수평·수직 오차 | 0 m / 0 m | 0 m / 0 m |
| 외부 수신 시점의 메시지 나이 p50 / p95 / 최대 | 0.04 / 0.09 / 0.39 s | 0.04 / 0.07 / 0.35 s |
| 외부 수신 시점 truth 대비 수평 오차, 이동 기체 평균 / p50 / p95 / 최대 | 1.09 / 0.88 / 1.77 / 8.35 m | 0.82 / 0.88 / 1.32 / 7.47 m |
| Gateway Timestamp − GCS 수신 시각 p50 / p95 | 4.3 / 18.5 ms | 2.0 / 9.2 ms |
| DomainVelocity 포함 | 519 / 656 | 2,536 / 3,209 |
| Orientation 포함 | 656 / 656 | 3,209 / 3,209 |

- truth 대비 0 m는 이 시나리오의 항법 해에 잡음이 없기 때문이다. 항법 잡음이 있는 경우의 오차는 이번에 보지 못했다. 위 값이 보이는 것은 변환이 위치를 바꾸지 않는다는 것이다.
- 외부 수신 시점 오차 약 0.9 m는 22 m/s 기체의 메시지 나이 40 ms에 해당한다.
- DomainVelocity가 빠진 수(137, 673)는 정지 기체 uav-005의 건수와 같다. 나머지 기체에는 모두 있다.

### 24.5 TC-QA-080 SystemStatus

uav-004의 값이다. r3wp도 같은 순서다(외부 도달 55.13 s, 62.10 s).

| 사건 (모의 s) | GCS 수신 health | 외부 SystemState (도달 모의 s) |
|---|---|---|
| 시작 | NOMINAL (1.0) | OPERATIONAL (1.27) |
| 55.04 SENSOR 고장 주입 | DEGRADED, sensor FAILED (55.06) | DEGRADED (55.11) |
| 62.02 고장 해제 | NOMINAL (62.04) | OPERATIONAL (62.06) |

- 주입에서 외부 도달까지 약 70 ms다. 외부 메시지에는 어떤 하위 시스템이 고장인지 값이 없다(SubsystemID 목록만 있다, 공개 매핑의 빠지는 정보).
- 70 s의 GCS_LINK_CUT 때 uav-003·004가 낸 SystemStatus 변화는 그 차단에 막혀 DROPPED/FAULT_INJECTED로 끝났고, 85 s 해제 때 NOMINAL 보고만 도착했다(기체별 SystemStatus 건수 uav-003 2, uav-004 4). 이는 링크 모의와 맞는 동작이다(O-16).

### 24.6 TC-QA-081 FlightCommandStatus

| 구성 | 외부 명령 | GCS 수신 | 외부 `MA_FlightCommandStatus` |
|---|---|---|---|
| waypoint (r3wp) | hold uav-001 (30 s) | task-1 CANCELLED(superseded), task-2 EXECUTING (30.22) | task-1 CANCELED, task-2 ACCEPTED (30.27~30.28) |
| waypoint (r3wp) | return_to_base uav-002 (30 s) | task-1 CANCELLED, task-2 EXECUTING (30.22), task-2 COMPLETED (67.12) | task-1 CANCELED, task-2 ACCEPTED (30.27~30.28), task-2 ACCEPTED (67.19) |
| waypoint (r3wp) | hold uav-003 (140.8 s) | task-1 CANCELLED, task-2 EXECUTING (141.02) | task-1 CANCELED, task-2 ACCEPTED (141.09) |
| flocking (r2) | hold·return_to_base | 변화 없음. 시작 때 `<id>-flock` EXECUTING → ACCEPTED 2건뿐 | 시작 때 ACCEPTED 2건뿐 |

- waypoint에서는 외부 명령 하나가 기존 비행 명령 취소와 새 비행 명령 수락으로 약 0.25 s 안에 외부까지 나갔다.
- 외부에서는 EXECUTING·COMPLETED가 모두 ACCEPTED로 보인다. 공개 XSD 열거값이 RECEIVED·ACCEPTED·REJECTED·CANCELED뿐이기 때문이다. 완료는 `MA_TaskStatus`로 본다(O-17).
- r3wp에서 145 s에 외부 CANCEL을 보낸 uav-001은 `MA_TaskStatus` CANCELED가 나갔지만 FlightCommandStatus 변화는 없었다.

### 24.7 TC-QA-082 GCS 링크 차단, TC-QA-083 기동과 준비 로그

외부 VI 발행률(건/s)이다.

| 구간 (모의 s) | 주입 | `MA_NavigationReport` r2 / r3wp | `MA_PositionReport`@vi r2 | 보낸 기체 |
|---|---|---|---|---|
| 40–55 | 없음 | 5.00 / 5.00 | 5.00 | 5대 |
| 72–85 | GCS_LINK_CUT uav-003·004 | 2.92 / 3.00 | 2.92 | uav-001·002·005 |
| 87–95 | 해제 | 5.00 / 5.00 | 5.00 | 5대 |
| 97–110 | LINK_CUT gcs-01 | 0 / 0 | 0 | 없음 |
| 112–120 | 해제 | 5.00 / 5.00 | 5.00 | 5대 |
| Gateway 부재 (120.6–140.8) | Gateway 종료 | 0 / 0 | 0 | 없음 |
| 재기동 뒤 (142.8–168) | | 5.03 / 5.16 | 5.03 | 5대 |

| 항목 | r2 | r3wp |
|---|---|---|
| Gateway 준비 로그 (LA-CAL 접속 기준, 1차 / 2차) | +7.78 s / +9.09 s | +7.33 s / +9.06 s |
| 재기동 명령 → 준비 로그 (벽시계) | 10.73 s | 10.78 s |
| 준비 로그 → 외부 명령 전송 | 0.020 s | 0.018 s |
| 그 명령 `ext-hold-2`의 tx/c2 | 140.86 s, seq 0, DELIVERED | 140.94 s, DELIVERED |
| 5 s 뒤 CANCEL `ext-hold-1` | DELIVERED, CANCELED | DELIVERED, CANCELED |
| 두 Gateway의 구독·수신 범위 | `swarm/gcs-01/rx/**`만 | 같음 |

- 준비 로그 직후 보낸 명령은 두 실행 모두 유실되지 않았고 기체가 수락했다(§23 O-13의 손실이 재현되지 않음). 준비 전 전송은 이번에 다시 시험하지 않았다. 코드 주석의 설명대로 그 구간의 PUB은 여전히 받는 쪽이 없다.
- `--no-multicast`의 효과는 Gateway 수신 키가 gcs-01 rx 뿐이고 정상 동작한다는 것까지 확인했다. 다른 버스를 일부러 띄워 섞이지 않음을 시험하지는 않았다.

### 24.8 TC-QA-084 TC-QA-069 재판정

13종 가운데 이번 통합에서 나온 것은 r2 기준 9종이다.

| L1 | 받음 | 나오지 않음 |
|---|---|---|
| VI | `MA_NavigationReport` 656, `SystemStatus` 9, `MA_FlightCommandStatus` 10, `MA_FlightCapability` 5 | — |
| C2 | `MA_TaskStatus` 12 | `MA_ApprovalRequest` |
| P2P | `MA_PackagePartnerStatusReport` 3,210 | `MA_LeaderUpdateRequest`, `MA_Entity` |
| MS | `PO_Activity` 5,076, `EA_Activity` 137, `StrikeActivity` 6 | `StoreLoadoutConfiguration` |
| 위치 (DEC-072) | `MA_PositionReport` 3,865 | — |

§23의 판정 "VI 0건"은 해소됐다. TC-QA-069는 통과로 바꾼다. 나오지 않은 4종은 시뮬레이터에 발신 코드가 없다. 외부 시스템이 필요로 할 때 별도로 정할 항목이다.

### 24.9 새 결함

| # | 심각도 | 내용 | 근거 | 담당 |
|---|---|---|---|---|
| D-28 | 하 | 같은 `command_id`로 비행 명령을 갱신하면 FA가 수행 중이어도 ACCEPTED를 돌려준다(`agent/src/swarm_agent/fa.py:140`, 갱신 판정 `:101`). 매 프레임 같은 ID로 명령을 내는 flocking에서는 GCS가 EXECUTING(0.88 s) 다음에 ACCEPTED(0.90~1.08 s)를 받고, 이후 마지막 상태가 ACCEPTED로 남는다. 실제로는 수행 중이다. 외부에서는 둘 다 ACCEPTED라 보이지 않고 내부 GCS·Monitor에서만 보인다 | TC-QA-081, r2 | WP3 Agent |

### 24.10 결함 상태 갱신

| # | 상태 | 비고 |
|---|---|---|
| D-26 | 해소 (VI) | VI 4종과 위치가 통합 실행에서 외부까지 나간다. 발신자 없는 4종은 §24.8 |
| D-27 | 해소 | `--no-multicast`로 기동해 정상 동작 |
| O-13 | 완화 | 준비 완료 로그가 생겼고 그 뒤 명령은 유실되지 않았다. 준비 전 PUB이 사라지는 동작 자체는 그대로다 |

### 24.11 관찰

- O-16: SystemStatus는 변화할 때만 보내고 주기 전체 보고가 없다(DEC-071). 링크가 끊긴 동안 생긴 변화는 다음 변화가 있기 전까지 GCS에 전달되지 않는다. 이번에는 해제 때 또 변화가 생겨 복구됐다. 차단 중 주입한 고장이 해제 뒤에도 남는 경우는 시험하지 않았고, 코드 설명으로 추론한 것이다.
- O-17: `MA_FlightCommandStatus`에서 EXECUTING·COMPLETED가 ACCEPTED로 합쳐진다. r3wp의 uav-002 COMPLETED(67.12 s)는 외부에 ACCEPTED 재보고로만 보인다.
- O-18: flocking은 작업이 바뀌어도 비행 명령 ID가 그대로라 외부 hold·return_to_base에 대한 FlightCommandStatus 변화가 없다. 설계상 FA 수준의 상태이고, 작업 수준 변화는 `MA_TaskStatus`로 본다.
- O-19: 재기동한 Gateway(또는 늦게 붙은 외부 시스템)는 `MA_FlightCapability`와 현재 `SystemStatus`를 받지 못한다. 2차 Gateway의 카운터에 두 항목이 없다(r2). Capability는 시작 시 1회, SystemStatus는 변화 시에만 나가기 때문이다.
- O-20: `gateway/config/lacal_server.yaml`의 `declared.pub`에 `MA_PositionReport`가 없다. 서버가 선언을 강제하지 않아(O-15) 동작에는 영향이 없다.
- OPN-061~063 관찰. OPN-061: 통합 실행에 ApprovalRequest가 없어 승인 왕복은 여전히 볼 수 없다. OPN-062: 임시 규칙(hold, return_to_base, 취소)이 두 MA 구성 모두에서 동작했다. OPN-063: 이번에도 UI 없이 Gateway만 gcs-01 키에 발행했다.

### 24.12 P6 완료 판정 의견

완료 기준 "VI·C2·P2P 주요 상호작용을 agra_lacal과 교환"은 통합 실행에서 충족했다고 본다. VI 4종, C2 상태와 외부 명령 왕복, P2P 상태, 위치 보고를 시뮬레이터 전체와 함께 실제 CAL Server로 주고받았고 모두 XSD를 통과했다. 링크 차단과 Gateway 재기동에서도 시뮬레이터가 계속 돌고 외부 흐름이 회복됐다. 새 결함 D-28은 하 등급이고 외부 교환에는 영향이 없다.

완료로 처리하되 다음은 P6 안에서 닫지 못한 항목으로 남긴다.

| 항목 | 상태 |
|---|---|
| 승인 왕복 (`MA_ApprovalRequest`, OPN-061) | Open. 시뮬레이터에 발신 코드가 없어 통합 확인이 안 됐다 |
| 위치가 필요한 외부 작업 (OPN-062) | Open. 지금은 hold, return_to_base, 취소만 |
| GCS 키의 발행자 구분 (OPN-063) | Open. UI와 Gateway 동시 발행은 시험하지 않았다 |
| 발신자 없는 UCI 4종, D-28, O-16 | 담당 WP·필요 시점 판단 |

승인 왕복을 P6 완료 조건에 넣는다면 OPN-061과 발신 경로가 먼저 필요하다.

### 24.13 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 항법 잡음이 있을 때의 위치 오차 | 시나리오의 항법 해에 잡음이 없다 |
| 링크 손실이 있을 때의 VI 흐름 | 링크 손실 0 구성만 돌렸다. 차단은 고장 주입으로만 봤다 |
| 재밍 구역으로 인한 VI 감소 | 고장 주입만 썼다 |
| `--no-multicast`의 격리 효과 자체 | 다른 버스를 띄워 시험하지 않았다 |
| 준비 전 전송의 손실 재현 | 준비 로그 뒤 전송만 시험했다 |
| 3-DoF 기체의 VI, lockstep에서 VI 보고의 외부 전달 | dof2·realtime만 돌렸다 |

## 25. 17차 시험: D-28 재시험, FlightCommandStatus 상태 흐름 (2026-11-09)

기준은 wp0-contracts 315727c이다. 16차 뒤 바뀐 코드는 `agent/src/swarm_agent/fa.py`뿐이라(IMP-AGT-033) C++는 다시 빌드하지 않았다. 같은 `command_id`·종류의 갱신에 FA가 수행 중이면 EXECUTING, 수행 전이면 ACCEPTED를 돌려주도록 바뀌었다. WP3의 단위 시험 `agent/tests/test_agent_fa_status.py`는 이 환경에서 5건 통과했다. 이번 시험은 실제 Core·Datalink·Agent·Gateway·CAL Server 통합 실행으로 본다.

### 25.1 방법

| 항목 | 내용 |
|---|---|
| 구성 | §24와 같다(`qa/gw_integ.py`, 기체 5대 + gcs-01, realtime 1배속, 평지, 링크 손실 0, Gateway `--no-multicast`) |
| 실행 | flock2: flocking_basic. wp: uav-001~004를 waypoint MA로 바꾼 구성(uav-005는 flocking_basic). 첫 flock 실행은 PC 절전으로 약 2시간 끊겼고 드라이버의 벽시계 제한에 걸려 모의 151 s에서 끝나 판정에서 뺐다 |
| 분석 | `qa/gw_fcs.py`(새 도구). GCS가 받은 FlightCommandStatus를 기체·`command_id`별로 수신 순서와 메시지 시각 순서로 늘어놓고, ACCEPTED < EXECUTING < 종료 순서의 역행, 같은 상태의 연속 반복, 마지막 상태를 센다 |

```
uv run python qa/gw_integ.py --out qa/out/gw17/flock2
uv run python qa/gw_integ.py --out qa/out/gw17/wp --mover-ma waypoint
uv run python qa/gw_fcs.py qa/out/gw17/flock2 qa/out/gw17/wp
```

### 25.2 결과 요약

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-085 | flocking: `command_id`별로 역행·반복 없이 EXECUTING 유지, 마지막 상태가 ACCEPTED가 아님 | 통과 |
| TC-QA-086 | waypoint: 외부 hold·return_to_base 때 이전 명령 취소, 새 명령 수락 흐름이 §24와 같음 (회귀) | 통과 |
| TC-QA-087 | TC-QA-081 재판정 | 통과 (기대값은 §25.5) |
| TC-QA-088 | VI 외부 수신·XSD가 §24 수준으로 유지됨 | 통과 |

두 실행 모두 truth 누락 프레임 0, overrun 0이고 프로세스 이상 종료와 로그 이상 항목은 없다. Gateway의 `rejections`·`invalid`·`send_failed`·`internal_error`도 모두 0이다.

### 25.3 TC-QA-085 flocking 상태 흐름

| 항목 | §24 r2 (수정 전) | flock2 (수정 후) |
|---|---|---|
| GCS FlightCommandStatus 건수 | 10 | 5 |
| 기체당 상태 열 | EXECUTING → ACCEPTED | EXECUTING |
| 역행 (수신 순서 / 메시지 시각 순서) | 기체당 1 | 0 / 0 |
| 같은 상태 연속 반복 | 0 | 0 |
| 마지막 상태 | ACCEPTED 5 | EXECUTING 5 |
| 외부 `MA_FlightCommandStatus` | 10 (ACCEPTED) | 5 (ACCEPTED) |
| 링크 손실·차단으로 빠진 FlightCommandStatus | 0 | 0 |

- 실행 169 s 내내 매 프레임 같은 ID의 갱신이 들어갔지만 상태 보고는 시작 때 1건뿐이었다.
- GCS에 ACCEPTED는 오지 않았다. 수락과 수행 시작이 변화 보고 최소 간격(0.1 s) 안에 이어져 최신 값 EXECUTING만 나간다(DEC-056과 같은 동작).

### 25.4 TC-QA-086 waypoint 회귀

GCS가 받은 상태 열이다. 시각은 메시지 시각(모의 s)이다.

| 기체 / 명령 | §24 r3wp | wp | 외부 `MA_FlightCommandStatus` (wp) |
|---|---|---|---|
| uav-001 task-1 → hold (30 s) | EXECUTING → CANCELLED(superseded) | EXECUTING → CANCELLED (30.18) | ACCEPTED → CANCELED (30.24) |
| uav-001 task-2 | EXECUTING | EXECUTING (30.18) | ACCEPTED (30.22) |
| uav-002 task-1 → return_to_base (30 s) | EXECUTING → CANCELLED | EXECUTING → CANCELLED (30.20) | ACCEPTED → CANCELED (30.26) |
| uav-002 task-2 | EXECUTING → COMPLETED | EXECUTING (30.20) → COMPLETED (67.70) | ACCEPTED (30.25) → ACCEPTED (67.75) |
| uav-003 task-1 → hold (재기동 뒤) | EXECUTING → CANCELLED | EXECUTING → CANCELLED (136.50) | ACCEPTED → CANCELED (136.55) |
| uav-003 task-2 | EXECUTING | EXECUTING (136.50) | ACCEPTED (136.53) |
| uav-004 task-1 (명령 없음) | EXECUTING | EXECUTING | ACCEPTED |

- 8개 명령, 12건에서 역행 0, 반복 0이다. 마지막 상태는 EXECUTING 4, CANCELLED 3, COMPLETED 1이다.
- 외부 건수는 13 → 12건이다. 줄어든 1건은 이 구성에서도 flocking인 uav-005의 역행 보고다.
- `MA_TaskStatus`도 §24와 같다(EXECUTION_PENDING → EXECUTING → COMPLETED/CANCELED). 외부 명령 4건은 모두 DELIVERED다.
- 요청의 "새 명령 ACCEPTED"는 외부 표현이다. GCS 내부 값은 §24와 마찬가지로 EXECUTING이다.

### 25.5 TC-QA-087 TC-QA-081 재판정

기대값을 MA 구조별로 나눠 적는다. `FlightCommandStatus`는 MA가 FA에 낸 비행 명령의 상태이고, 임무 작업의 상태는 `TaskStatus`다.

| 구성 | 외부 hold·return_to_base에 대한 `MA_FlightCommandStatus` 기대값 | 작업 변화의 확인 수단 | 결과 |
|---|---|---|---|
| 작업마다 새 비행 명령을 내는 MA (waypoint) | 이전 명령 CANCELED, 새 명령 ACCEPTED | 같은 시점의 `MA_TaskStatus` | 일치 |
| 하나의 ID를 계속 갱신하는 MA (flocking) | 추가 메시지 없음. 시작 때 기체당 1건(내부 EXECUTING, 외부 ACCEPTED), 이후 역행·재보고 없음 | `MA_TaskStatus`와 기체 동작 | 일치 |

flocking에서 외부 명령은 비행 명령을 바꾸지 않으므로 FlightCommandStatus에 변화가 없는 것이 맞다. 대신 flock2에서 `ext-hold-1`은 EXECUTION_PENDING → CANCELED, `ext-rtb-1`은 EXECUTION_PENDING → COMPLETED로 외부에 나갔다. 기체 동작도 바뀌었다(hold 기체는 60 s 동안 동쪽으로 55 m, 대조 기체는 1,296 m. 귀환 기체는 출발점 29 m까지 복귀). 따라서 TC-QA-081은 **통과**로 바꾼다.

### 25.6 TC-QA-088 VI 유지

| 항목 | §24 r2 | flock2 | wp |
|---|---|---|---|
| 외부 수신 / XSD 통과 | 12,986 / 12,986 | 13,068 / 13,068 | 8,087 / 8,087 |
| 모의 시간 | 173.6 s | 169.2 s | 169.0 s |
| `MA_NavigationReport` | 656 | 650 | 649 |
| `MA_PositionReport` (vi + p2p) | 3,865 | 3,891 | 1,326 |
| `SystemStatus` | 9 | 9 | 9 |
| `MA_FlightCommandStatus` | 10 | 5 | 12 |
| `MA_FlightCapability` | 5 | 5 | 5 |
| Nav 외부 발행률 기본 / 두 기체 차단 / GCS 차단 / 해제 / 재기동 뒤 (건/s) | 5.00 / 2.92 / 0 / 5.00 / 5.03 | 5.00 / 3.00 / 0 / 5.00 / 4.96 | 5.00 / 3.00 / 0 / 5.00 / 4.96 |
| uav-004 고장 → 외부 DEGRADED, 해제 → OPERATIONAL (모의 s) | 55.11, 62.06 | 55.08, 62.09 | 55.13, 62.06 |
| 위치 짝짓기, 변환 오차, truth 대비 오차 | 100%, 0 m, 0 m | 100%, 0 m, 0 m | 100%, 0 m, 0 m |

- 시간이 §24보다 짧은 것은 재기동 Gateway의 준비가 빨라(재기동 뒤 6.2~6.4 s, §24는 10.7 s) 뒤 시간표가 당겨졌기 때문이다.
- wp의 `MA_PositionReport`가 적은 것은 waypoint MA가 PeerStatus를 보내지 않기 때문이다(uav-005만 보낸다). §24 r3wp와 같다.
- 준비 로그 뒤 외부 명령은 0.03 s 안에 보냈고 모두 DELIVERED다.

### 25.7 결함 상태 갱신

- 새 결함 없음.

| # | 상태 | 비고 |
|---|---|---|
| D-28 | 해소 | 통합 실행에서 역행 0, 마지막 상태 EXECUTING |

### 25.8 관찰

- O-21: GCS에는 ACCEPTED 없이 EXECUTING이 바로 온다. 수락과 수행 시작이 최소 간격 안에 있으면 합쳐지기 때문이다. 수락 단계를 GCS에서 보려면 구조를 바꿔야 한다. 판정에는 영향이 없다.
- O-22: 서로 다른 `command_id` 사이의 외부 도착 순서는 정해져 있지 않다. wp에서는 새 명령 ACCEPTED가 이전 명령 CANCELED보다 약 20~30 ms 먼저 왔고, §24 r3wp에서는 기체별로 섞였다. 명령별 상태 열에는 영향이 없다.
- O-17은 그대로다. uav-002 COMPLETED는 외부에 ACCEPTED 재보고로 보인다.

### 25.9 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 수행 전(ACCEPTED) 상태에서 갱신이 오는 경우의 통합 동작 | 통합 실행에서는 그 구간이 최소 간격 안에 있어 GCS로 나오지 않는다. WP3 단위 시험으로만 확인된다 |
| lockstep에서의 상태 흐름, 다른 MA(formation 등) | realtime의 flocking·waypoint만 돌렸다 |
| 링크 손실이 있을 때의 상태 열 | 링크 손실 0 구성만 돌렸다. 이번 실행에서 FlightCommandStatus 손실은 0이다 |

## 26. 18차 시험: 외부 임무 계획·승인 응답 통합 (2026-11-09)

기준은 wp0-contracts ab0c16b, 계약 0.15.0이다. C++는 `C:/dev/zenoh`로 다시 빌드했고 Gateway는 `--extra zenoh`로 설치했다. Gateway 단위 시험은 이 환경에서 84건 통과, 1건 건너뜀이다. WP9·WP3 시험에 없던 실제 Core·Datalink·Agent·Gateway·agra_lacal 통합 실행으로 DEC-075~077과 IMP-AGT-034를 본다.

### 26.1 방법

| 항목 | 내용 |
|---|---|
| 구성 | `qa/gw_plan.py`(새 도구). uav-001·002·003·007은 waypoint, uav-004·005·006은 flocking_basic, gcs-01. realtime 1배속, 평지, 링크 손실 0, Gateway `--no-multicast`, Logger MCAP 기록, 브리지 |
| 외부 입력 | 외부 CAL Client가 공개 XSD 구조대로 JSON을 직접 만들어 PUB한다(Gateway 변환기를 쓰지 않는다). 받은 메시지도 별도 적재한 XSD로 다시 검증한다 |
| 대조 기체 | uav-003·006은 계획을 받지 않는다 |
| 승인 요청 | 시뮬레이터에 ApprovalRequest 발신자가 없어(DEC-075) QA가 `swarm/<uav>/tx/c2/ApprovalRequest`로 주입했다 |
| UI 발행 | 브리지 프로토콜을 쓰는 시험 클라이언트(`ui-qa`)로 보냈다. 실제 UI 화면은 쓰지 않았다 |
| 실행 | r1: 모의 247.6 s 전체 시간표. order: 도착 순서 대조 147.6 s(D-29). reg: 수정 없는 `qa/gw_integ.py` 168.7 s(회귀) |

```
uv run python qa/gw_plan.py --out qa/out/gw18/r1
uv run --with mcap python qa/gw_plan.py --mcap qa/out/gw18/r1
uv run python qa/gw_plan.py --out qa/out/gw18/order --order-trial
uv run python qa/gw_integ.py --out qa/out/gw18/reg
```

### 26.2 결과 요약

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-089 | 외부 `MA_RoutePlan`이 XSD 통과 → `tx/mp/RoutePlan` → DELIVERED, waypoint 기체가 항로대로 비행 | 통과 |
| TC-QA-090 | 외부 `MA_MissionPlan`이 1점 move_to, 2점 이상 route로 펴지고 waypoint·flocking이 수행 | 조건부 통과 (D-29) |
| TC-QA-091 | 같은 `plan_id` 재전송 시 중복 없음, 새 `plan_id`는 CANCELLED(preempted) 후 교체, 외부 `MA_TaskStatus`까지 일치 | 통과 |
| TC-QA-092 | 다른 기체 대상 계획이 그 기체 동작을 바꾸지 않음 | 통과 |
| TC-QA-093 | 지원 범위 밖 입력·XSD 위반 거부, 기록, Gateway 계속 동작 | 통과 |
| TC-QA-094 | 외부 APPROVED·REJECTED → `tx/c2/ApprovalResponse` → DELIVERED, 외부로 되돌아 나가지 않음 | 통과 (요청은 QA 주입) |
| TC-QA-095 | `publisher`: Gateway·UI 봉투가 `rx`와 MCAP에서 구분됨 | 통과 |
| TC-QA-096 | GCS 링크 차단 시 DROPPED, 해제 후 재전송 도달 | 통과 |
| TC-QA-097 | VI·C2·P2P·MS 외부 수신과 XSD가 §24 수준 유지 (회귀) | 통과 |

세 실행 모두 truth 누락 프레임 0, overrun 0이고 프로세스 이상 종료와 로그 이상 항목은 없다. 외부 수신 XSD 실패는 0이다(r1 27,222건, reg 13,064건).

### 26.3 TC-QA-089·090 항로와 임무 계획

항로점 최소 거리는 truth 궤적의 매 프레임 값이다. waypoint의 `acceptance_m`은 80 m이다.

| 계획 | 기체 / MA | 내부 변환 | 전달 | 항로점 최소 거리 (m) | TaskStatus (GCS) |
|---|---|---|---|---|---|
| r-a (RoutePlan만, 3점) | uav-001 waypoint | RoutePlan 3점 | DELIVERED | 26.3 / 26.0 / 25.9 | 없음 (설계) |
| plan-w1 (1점) | uav-002 waypoint | move_to | DELIVERED ×2 | 26.1 | ACCEPTED → 55 s 뒤 CANCELLED(preempted) (D-29) |
| plan-w2 (2점) | uav-001 waypoint | route | DELIVERED ×2 | 26.3 / 26.0 | ACCEPTED → EXECUTING → CANCELLED(preempted) (D-29) |
| plan-v1 (1점) | uav-001 waypoint | move_to | DELIVERED ×2 | 32.8 | ACCEPTED → EXECUTING → COMPLETED |
| plan-f1 (1점) | uav-004 flocking | move_to | DELIVERED ×2 | 0.1 | ACCEPTED → COMPLETED |
| plan-f2 (2점) | uav-005 flocking | route | DELIVERED ×2 | 397.6 / 745.2 (따르지 않음) | REJECTED(unsupported task route), 외부 DROPPED |

- 변환은 1점 → move_to, 2점 이상 → route로 모두 맞다. `task_id`는 RoutePlanID 라벨이다.
- flocking은 route를 지원하지 않아 거부한다(설계). 거부된 계획은 기존 작업을 밀어내지 않았다. uav-005는 task-001을 유지하고 10 s당 동쪽 218 m로 계속 갔다.

### 26.4 TC-QA-091 재전송과 교체

| 시각 (모의 s) | 입력 | uav-002 (waypoint) | uav-004 (flocking) |
|---|---|---|---|
| 125 | plan-w3 / plan-f3 | r-w3 ACCEPTED → EXECUTING | r-f3 ACCEPTED |
| 135 | 같은 `plan_id` 재전송 (DELIVERED) | 새 상태·새 비행 명령 0, 속도 21.9 m/s 유지 | 새 상태 0, 속도 21.9 m/s 유지 |
| 145 | 새 `plan_id` | r-w3 CANCELLED(preempted), r-w4 ACCEPTED → EXECUTING | r-f3 CANCELLED(preempted), r-f4 ACCEPTED |
| 외부 `MA_TaskStatus` | | r-w3 CANCELED (145.16), r-w4 EXECUTION_PENDING → EXECUTING | r-f3 CANCELED (145.68), r-f4 EXECUTION_PENDING |

GCS 값과 외부 값의 대응은 ACCEPTED → EXECUTION_PENDING, CANCELLED → CANCELED이다. 계획 교체 뒤 r-w4 첫 항로점까지 거리는 2,236 m에서 742 m로 줄었다.

### 26.5 TC-QA-092 다른 기체

| 항목 | uav-003 (waypoint) | uav-006 (flocking) |
|---|---|---|
| 받은 MP 메시지 | 0 | 0 |
| 작업 | task-001만 | task-001만 |
| 이동 (247.6 s) | 동 5,392 m, 북 675 m | 동 5,272 m, 남 1,321 m |

GCS 발행 RoutePlan·MissionPlan은 모두 `dst`가 대상 기체 1대이고, `rx`도 그 기체에만 왔다. 다른 기체의 RoutePlan을 참조한 MissionPlan은 Gateway가 거부했다(§26.6).

### 26.6 TC-QA-093 거부

| 입력 | XSD | 서버 | Gateway 기록 |
|---|---|---|---|
| RoutePlan `ALL` 대상 | 통과 | +OK | rejected: only ApplicableToIDs/SystemID is supported |
| RoutePlan `PackageID` 대상 | 통과 | +OK | rejected: 같음 |
| RoutePlan `ForPlanningUseOnly=true` | 통과 | +OK | rejected |
| RoutePlan 순환 구간 | 통과 | +OK | rejected: segment cycle |
| RoutePlan `Window` | 통과 | +OK | rejected: unsupported element |
| MissionPlan `TaskPlanID` | 통과 | +OK | rejected: unsupported element |
| MissionPlan 받지 않은 RoutePlan | 통과 | +OK | rejected: was not received |
| MissionPlan 다른 기체의 RoutePlan | 통과 | +OK | rejected: is for uav-001, not uav-002 |
| 승인 응답 PENDING | 통과 | +OK | rejected: has no internal form |
| RoutePlan 필수 요소 누락 | 위반 | -ERR | Gateway까지 오지 않음 |
| MissionPlan 잘못된 UUID | 위반 | -ERR | Gateway까지 오지 않음 |
| 승인 응답 상태 열거값 위반 | 위반 | -ERR | Gateway까지 오지 않음 |

- Gateway 카운터는 외부 수신 38 = 발행 29 + 거부 9로 맞는다. `invalid`·`send_failed`·`internal_error`는 0이다.
- 거부 입력 10 s 뒤의 유효 계획 plan-v1은 정상 도달·완료했다.

### 26.7 TC-QA-094 승인 응답

| 요청 | 외부 응답 | Gateway 발행 | `dst` | 전달 |
|---|---|---|---|---|
| apr-1 (uav-003, 주입) | APPROVED | `tx/c2/ApprovalResponse` approved=true | uav-003 | DELIVERED |
| apr-2 (uav-006, 주입) | REJECTED | approved=false | uav-006 | DELIVERED |
| apr-x (모름) | APPROVED | approved=true | 없음 (브로드캐스트) | 7대 DELIVERED |

- 주입한 요청은 외부에 `MA_ApprovalRequest` 2건으로 나갔다(XSD 통과).
- `/tap` 기준 `MA_ApprovalRequestStatus`는 외부 서비스 발신 4건뿐이고 Gateway 서비스 발신은 0건이다. 기체 → GCS로 주입한 `ApprovalResponse`도 Gateway가 `skipped_inbound_kind` 1로 건너뛰었다.
- 요청의 "GCS까지 DELIVERED"는 GCS의 `tx`에서 대상 기체까지의 전달로 판정했다. 승인 응답의 방향이 GCS → 기체이기 때문이다.

### 26.8 TC-QA-095 publisher

| 지점 | TaskCommand `ui-qa` | TaskCommand `gateway-0` | RoutePlan / MissionPlan / ApprovalResponse (`gateway-0`) |
|---|---|---|---|
| GCS `tx` 건수 (MCAP) | 2 (seq 1, 2) | 2 (seq 0, 1) | 11 / 13 / 3 |
| 기체 `rx` 건수 (MCAP) | 2 | 2 | 10 / 12 / 9 |
| 실시간 `rx` 봉투 | `ui-qa` | `gateway-0` | `gateway-0` |

- 두 발행자가 같은 키에 같은 seq 1을 썼지만 넷 다 DELIVERED이고 uav-007이 순서대로 수행했다. seq는 발행자별로 간다.
- 차이 1건씩은 §26.9의 DROPPED 2건이다. QA가 주입한 기체 쪽 `ApprovalResponse` 1건은 `publisher`가 비어 있다(주입 코드가 넣지 않음).

### 26.9 TC-QA-096 링크 차단

| 시각 (모의 s) | 입력 | 결과 |
|---|---|---|
| 195 | uav-002 GCS_LINK_CUT 15 s | |
| 198 | RoutePlan r-c1, MissionPlan plan-c1 | 둘 다 DROPPED(FAULT_INJECTED), `rx` 0, 작업 변화 없음 (r-w4 유지) |
| 213 | 해제 뒤 MissionPlan plan-c1 재전송 | DELIVERED, r-w4 CANCELLED(preempted), r-c1 ACCEPTED → EXECUTING |

r-c1 항로점까지 거리는 213 s의 2,940 m에서 247 s의 2,203 m로 줄었다.

### 26.10 TC-QA-097 회귀

| 항목 | §25 flock2 | reg |
|---|---|---|
| 외부 수신 / XSD 통과 | 13,068 / 13,068 | 13,064 / 13,064 |
| `MA_NavigationReport` / `SystemStatus` | 650 / 9 | 655 / 9 |
| `MA_FlightCommandStatus` / `MA_FlightCapability` | 5 / 5 | 5 / 5 |
| `MA_TaskStatus` | | 12 |
| `MA_PackagePartnerStatusReport` / `MA_PositionReport` | / 3,891 | 3,236 / 3,890 |
| `PO_Activity` / `EA_Activity` / `StrikeActivity` | | 5,109 / 137 / 6 |
| Nav 발행률 기본 / 두 기체 차단 / GCS 차단 / 해제 / 재기동 뒤 (건/s) | 5.00 / 3.00 / 0 / 5.00 / 4.96 | 5.00 / 3.00 / 0 / 5.00 / 5.15 |
| uav-004 DEGRADED / OPERATIONAL (모의 s) | 55.08 / 62.09 | 55.05 / 62.11 |
| 위치 짝짓기, 변환 오차, truth 대비 오차 | 100%, 0 m, 0 m | 100%, 0 m, 0 m |

외부 명령 4건은 모두 DELIVERED이고 `rejections`·`invalid`·`send_failed`·`internal_error`는 0이다. 1차 Gateway의 `exported`와 `sent`는 5건 차이나는데, Gateway를 강제 종료하는 구간의 마지막 기록 시점 차로 추정한다(건별 확인은 하지 않았다).

### 26.11 D-29 RoutePlan·MissionPlan 도착 순서

waypoint MA는 RoutePlan을 받으면 그 틱에 `<id>-route-<route_id>` 비행 명령을 바로 낸다(`algorithms/src/swarm_algorithms/waypoint.py:36~42`). 같은 틱의 `pilot.step()`이 MissionPlan 작업 명령을 먼저 내므로, 두 메시지가 같은 틱에 처리되거나 MissionPlan이 먼저면 RoutePlan 명령이 작업 명령을 밀어낸다. 작업 명령은 CANCELED, TaskStatus는 다음 계획이 올 때까지 끝나지 않는다. 기체는 같은 항로점으로 날아간다.

Gateway는 RoutePlan을 먼저 발행하지만, 같은 프레임의 `tx`는 Datalink가 키 순으로 정렬한다(`datalink/src/emulator.cpp:355`). 그래서 `.../mp/MissionPlan`이 `.../mp/RoutePlan`보다 앞선다. r1에서는 9쌍 중 5쌍이 MissionPlan 먼저 도착했다.

order 실행: waypoint 기체 4대, 1점 계획 16회, 간격별 8회. 기체를 번갈아 배치했다.

| RoutePlan과 MissionPlan 간격 | COMPLETED | 끝나지 않음 | 항로점 최소 거리 (m) |
|---|---|---|---|
| 연속 전송 (간격 약 0) | 2 / 8 (RoutePlan이 20 ms 먼저 도착) | 6 / 8 | 25.9 ~ 33.0 |
| 2 s | 8 / 8 | 0 / 8 | 32.7 ~ 33.0 |

r1의 외부 `MA_FlightCommandStatus`에서도 같은 흐름이 보인다. plan-w1은 `uav-002-task-2` CANCELED(70.22) 뒤 `route-r-w1`만 남고, r-w1 작업은 항로점 도달(99.94) 뒤에도 ACCEPTED로 남아 125.18에 preempted로 끝났다.

### 26.12 결함

| # | 심각도 | 내용 | 영향 | 위치 |
|---|---|---|---|---|
| D-29 | 중 | waypoint MA: RoutePlan과 이를 참조하는 MissionPlan이 같은 틱에 처리되거나 MissionPlan이 먼저 처리되면 RoutePlan 비행 명령이 작업 명령을 밀어내 작업이 COMPLETED로 끝나지 않는다 | 연속 전송 8회 중 6회 재현. 외부에 EXECUTION_PENDING 또는 EXECUTING이 다음 계획까지 남는다. 기체 항로는 맞다 | `algorithms/src/swarm_algorithms/waypoint.py:36` (Datalink 정렬이 조건을 만든다: `datalink/src/emulator.cpp:355`) |

### 26.13 관찰

- O-23: 시작 시 waypoint 4대의 task-001이 GCS에 EXECUTING → ACCEPTED 순서로 도착했다. D-9 범주지만, 대조 기체 uav-003은 외부 마지막 값이 247 s 동안 EXECUTION_PENDING으로 남는다. 원인은 확인하지 않았다.
- O-24: flocking은 route를 받지 못한다. 2점 이상 RoutePlan을 참조한 MissionPlan은 GCS에 REJECTED, 외부에 DROPPED로 나간다. 외부 측이 MA 종류를 알아야 한다.
- O-25: flocking의 COMPLETED는 `goal_radius_m` 300 m 기준이다. plan-f1은 95.82 s에 COMPLETED를 보고한 뒤 109.44 s에 항로점 0.1 m까지 갔다.
- O-26: RoutePlan 단독은 설계대로 TaskStatus가 없다. r-a 뒤 uav-001의 task-001은 비행 명령이 CANCELED인데 GCS와 외부에는 EXECUTING으로 남았다(다음 계획까지 85 s).
- O-27: 링크 차단으로 RoutePlan이 DROPPED여도 Gateway의 참조표에는 남는다. 해제 뒤 MissionPlan만 재전송해도 작업이 수행된다.
- O-17은 그대로다. 항로 비행 명령의 완료도 외부에 ACCEPTED 재보고로 보인다.

### 26.14 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 실제 기체가 낸 ApprovalRequest 흐름 | 시뮬레이터에 발신자가 없어 QA가 주입했다 |
| 실제 UI 화면에서의 발행 | 브리지 프로토콜 시험 클라이언트로 대신했다 |
| 같은 `plan_id`에 내용만 다른 계획 | 이번 시간표에 없다. 단위 시험 범위다 |
| 여러 RoutePlan을 참조한 MissionPlan과 D-29 시 대기 작업 진행 | 1개 참조만 돌렸다. 앞 작업이 끝나지 않으면 대기 작업이 시작되지 않을 것으로 예상하지만 시험하지 않았다 |
| 차단 해제 뒤 RoutePlan 재전송 | MissionPlan만 재전송했다 |
| formation 등 다른 MA, lockstep, 링크 손실 있는 구성 | realtime의 waypoint·flocking, 손실 0만 돌렸다 |

## 27. 19차 시험: D-29·O-23·O-26 재시험 (2026-11-10)

기준은 wp0-contracts 69dc46d이다. IMP-AGT-035(RoutePlan과 계획 작업의 통합, 단독 RoutePlan)와 IMP-LNK-023(프레임 0 송신 시각)이 반영됐다. C++는 다시 빌드했고 Gateway 단위 시험은 84건 통과, 1건 건너뜀이다. 두 변경을 실제 Core·Datalink·Agent·Gateway·agra_lacal 통합 실행으로 본다.

### 27.1 방법

| 실행 | 구성 | 길이 (모의 s) |
|---|---|---|
| order2 | `--order-trial`, realtime. waypoint 4대, 8라운드, 라운드마다 (간격 0 / 2 s) × (항로점 1 / 2개)를 돌려 가며 배정, 조건별 8회 | 347.6 |
| r1 | §26 시간표 + 해제 뒤 RoutePlan 재전송, 단독 RoutePlan 차단·재전송 | 277.6 |
| ls_order | Gateway·외부 입력을 둔 lockstep rate 1, 4라운드, 조건별 4회 | 187.6 |
| det, det2 | Gateway 없이 lockstep rate 0. 손실 없음과 손실·지연 있음(GE 손실, 30±8 ms) 각각 2회, 4회. 앞 60 s의 truth·LinkOutcome·GCS 수신 비교 | 61 |
| reg | 수정 없는 `qa/gw_integ.py` | 168.9 |

첫 order 실행은 모의 22 s에서 PC 절전으로 166 s 끊겨 판정에서 뺐다. Windows 절전 기록(Kernel-Power 506/507)과 벽시계 공백이 일치한다.

```
uv run python qa/gw_plan.py --out qa/out/gw19/order2 --order-trial
uv run python qa/gw_plan.py --out qa/out/gw19/r1
uv run --with mcap python qa/gw_plan.py --mcap qa/out/gw19/r1
uv run python qa/gw_plan.py --out qa/out/gw19/ls_order --order-trial --lockstep --rounds 4 --base-port 48900
uv run python qa/gw_plan.py --lockstep-det qa/out/gw19/det2 --base-port 49000 --det-runs 4
uv run python qa/gw_integ.py --out qa/out/gw19/reg
```

### 27.2 결과 요약

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-098 | D-29: RoutePlan·MissionPlan 연속 전송이 항로점 1·2개 모두 COMPLETED | 통과 |
| TC-QA-099 | O-26: 단독 RoutePlan 뒤 이전 작업이 CANCELLED(preempted) | 통과 |
| TC-QA-100 | O-23: task-001 순서 ACCEPTED → EXECUTING, 프레임 0 지연 | 통과 (waypoint. flocking은 O-28) |
| TC-QA-101 | lockstep 프레임 0 처리와 같은 시드 재현 | 조건부 통과 (D-30) |
| TC-QA-102 | UI·Gateway 발행 전달 지연이 이전과 같음 | 통과 |
| TC-QA-103 | TC-QA-090 재판정 | 통과 |
| TC-QA-104 | 차단 해제 뒤 RoutePlan 재전송, Gateway를 둔 lockstep | 통과 |
| TC-QA-105 | 외부 수신·XSD 회귀 | 통과 |

모든 실행에서 truth 누락 프레임 0, 프로세스 이상 종료와 로그 이상 항목 0, 외부 수신 XSD 실패 0이다. overrun은 r1 0, order2 2, reg 3, ls_order 11이다. 판정에 영향을 준 구간은 없었다.

### 27.3 TC-QA-098 D-29

| 조건 | 실행 | 횟수 | COMPLETED | MissionPlan 먼저 도착 | TaskStatus 열 | 항로점 최소 거리 (m) |
|---|---|---|---|---|---|---|
| 연속 전송, 1점 | order2 | 8 | 8 | 3 | ACCEPTED → EXECUTING → COMPLETED | 32.6 ~ 33.0 |
| 연속 전송, 2점 | order2 | 8 | 8 | 5 | ACCEPTED → EXECUTING ×2 → COMPLETED | 32.6 ~ 33.0 |
| 2 s 간격, 1점 | order2 | 8 | 8 | 0 | 같음 | 32.5 ~ 33.0 |
| 2 s 간격, 2점 | order2 | 8 | 8 | 0 | 같음 | 32.3 ~ 33.1 |
| 연속 전송, 1점 | ls_order | 4 | 4 | 2 | 같음 | |
| 연속 전송, 2점 | ls_order | 4 | 4 | 2 | 같음 | |
| 2 s 간격, 1점·2점 | ls_order | 8 | 8 | 0 | 같음 | |

§26에서 연속 전송 8회 중 2회만 COMPLETED였던 것이, 순서가 뒤집힌 8쌍을 포함해 16회 모두 COMPLETED로 끝났다. r1의 RoutePlan·MissionPlan 쌍도 10쌍 중 6쌍이 MissionPlan 먼저 도착했고, 이번에는 도착 뒤 끝까지 진행한 쌍이 모두 COMPLETED이다. D-29는 해소다.

### 27.4 TC-QA-099 O-26

| 시각 (모의 s) | uav-001 | GCS | 외부 |
|---|---|---|---|
| 15 | 단독 RoutePlan r-a 수신 (3점) | task-001 CANCELLED(preempted) (15.18) | task-001 CANCELED (15.20) |
| 15 ~ 100 | 항로 비행, 최소 거리 32.8 / 32.6 / 32.8 m | r-a의 TaskStatus 0 | 0 |

비행 명령 ID는 `uav-001-task-2`로 나왔다. `-route-` 형식의 명령은 0건이다.

### 27.5 TC-QA-100 O-23

r1 task-001의 도착 순서이다.

| 기체 | GCS | 외부 |
|---|---|---|
| uav-001·002·003·007 (waypoint) | ACCEPTED → EXECUTING | EXECUTION_PENDING → EXECUTING |
| uav-003 (대조, 끝까지 수행) | ACCEPTED → EXECUTING | 마지막 값 EXECUTING |
| uav-004·005·006 (flocking) | ACCEPTED | EXECUTION_PENDING (O-28) |

프레임 0 송신과 이후 프레임의 전달 지연(ms, r1)이다.

| 메시지 | 프레임 0 건수 | 프레임 0 p50 / 최대 | 이후 건수 | 이후 p50 / 최대 |
|---|---|---|---|---|
| FlightCapability | 7 | 19.0 / 24.9 | 0 | 없음 (첫 틱에 한 번) |
| NavigationReport | 7 | 23.8 / 28.0 | 1,909 | 20.1 / 35.9 |
| TaskStatus | 7 | 22.9 / 30.2 | 44 | 20.5 / 32.1 |
| SystemStatus | 6 | 20.5 / 25.7 | 3 | 25.2 / 27.0 |

프레임 0 송신 32건은 모두 DELIVERED이다. ls_order에서도 task-001 순서가 같고, 지연은 프레임 0과 이후가 모두 20 ~ 40 ms이다.

### 27.6 TC-QA-101 lockstep 같은 시드

| 구성 | 실행 수 | 프레임 0 송신 (FC / Nav / TS) | 프레임 0 미전달 | truth 궤적 | LinkOutcome (전체 10,412) | GCS 수신 |
|---|---|---|---|---|---|---|
| 손실 없음 det | 2 | 7 / 7 / 7 | 0 | 동일 | 동일 | 동일 |
| 손실 없음 det2 | 4 | 7 / 7 / 7 | 0 | 동일 | 1번 대비 다른 건 4 / 4 / 4 | 2 / 2 / 2 |
| 손실·지연 det | 2 | 7 / 7 / 7 | 2 (링크 손실) | 동일 | 다름 | 다름 |
| 손실·지연 det2 | 4 | 7 / 7 / 7 | 2 (링크 손실) | 동일 | 1번 대비 다른 건 7 / 5 / 1 | 4 / 3 / 1 |

프레임 0 처리와 task-001 순서는 정상이고 궤적은 모든 실행에서 비트 단위로 같다. 차이는 전부 첫 SystemStatus의 송신 프레임이다. 같은 기체의 첫 SystemStatus가 실행에 따라 시각 0과 0.02 s로 갈리고(프레임 0 건수 4~6 / 7), 같은 프레임의 다른 메시지 도착 틱도 함께 바뀐다(§27.11 D-30).

### 27.7 TC-QA-102 지상 발행자 지연

GCS `tx`에서 대상 기체 `rx`까지의 관측값(ms, 모의 시각 해상도 20 ms)이다.

| 발행자 | §26 r1 건수 · p50 · 최대 | r1 건수 · p50 · 최대 |
|---|---|---|
| Gateway (`gateway-0`) | 26 · 60 · 80 | 28 · 60 · 80 |
| UI (`ui-qa`) | 2 · 50 · 60 | 2 · 50 · 60 |

LinkOutcome 기준 r1 지연은 p50 48.5, 최대 72.1 ms이고, 지상 발행 메시지의 tx 시각이 0인 건수는 0이다. 시각 0 + `publisher`는 마지막 틱 시각으로 처리되고 있다. MCAP의 `publisher` 구분과 seq도 §26과 같다.

### 27.8 TC-QA-103 TC-QA-090 재판정

| 계획 | r1 내부 변환 | TaskStatus (GCS) | 항로점 최소 거리 (m) |
|---|---|---|---|
| plan-w1 (uav-002, 1점) | move_to | ACCEPTED → EXECUTING → COMPLETED (96.96) | 32.9 |
| plan-w2 (uav-001, 2점) | route | ACCEPTED → EXECUTING ×2 → COMPLETED (150.64) | 33.0 / 32.8 |
| plan-v1 (uav-001, 1점) | move_to | COMPLETED (180.74) | 33.0 |
| plan-f1 (uav-004, 1점) | move_to | ACCEPTED → COMPLETED | 0.1 |
| plan-f2 (uav-005, 2점) | route | REJECTED(unsupported task route), 기존 작업 유지 | 따르지 않음 |

TC-QA-090은 **통과**로 바꾼다. TC-QA-091~096도 r1에서 §26과 같은 결과이다(재전송 중복 0, preempted 교체, 거부 9건, XSD 위반 3건 -ERR, 승인 응답, `publisher`, 링크 차단).

### 27.9 TC-QA-104 재전송과 lockstep

| 입력 | 전달 | 결과 |
|---|---|---|
| 차단 중(198 s) uav-002 RoutePlan r-c1 + MissionPlan | 둘 다 DROPPED(FAULT_INJECTED) | 작업 변화 없음 |
| 해제 뒤(213 s) RoutePlan + MissionPlan 재전송 | 둘 다 DELIVERED | r-w4 CANCELLED(preempted), r-c1 ACCEPTED → EXECUTING, 항로점 거리 2,940 m → 1,543 m (277 s) |
| 차단 중(225 s) uav-001 단독 RoutePlan r-c2 | DROPPED(FAULT_INJECTED) | 항로 변화 없음 |
| 해제 뒤(240 s) 단독 RoutePlan 재전송 | DELIVERED | 항로 비행 시작, 첫 항로점 거리 1,158 m → 442 m (277 s) |

Gateway를 둔 lockstep(ls_order)은 외부 입력 32건을 모두 발행했고 계획 16쌍이 §27.3과 같이 끝났다.

### 27.10 TC-QA-105 회귀

| 항목 | §26 reg | reg |
|---|---|---|
| 외부 수신 / XSD 통과 | 13,064 / 13,064 | 13,067 / 13,067 |
| `MA_NavigationReport` / `SystemStatus` | 655 / 9 | 650 / 9 |
| `MA_FlightCommandStatus` / `MA_FlightCapability` / `MA_TaskStatus` | 5 / 5 / 12 | 5 / 5 / 12 |
| `MA_PackagePartnerStatusReport` / `MA_PositionReport` | 3,236 / 3,890 | 3,242 / 3,892 |
| `PO_Activity` / `EA_Activity` / `StrikeActivity` | 5,109 / 137 / 6 | 5,110 / 136 / 6 |
| Nav 발행률 기본 / 두 기체 차단 / GCS 차단 / 해제 / 재기동 뒤 (건/s) | 5.00 / 3.00 / 0 / 5.00 / 5.15 | 5.00 / 3.00 / 0 / 5.00 / 4.96 |
| uav-004 DEGRADED / OPERATIONAL (모의 s) | 55.05 / 62.11 | 55.08 / 62.15 |
| 위치 짝짓기, 변환 오차 | 100%, 0 m | 100%, 0 m |

외부 명령 4건은 모두 DELIVERED이고 Gateway `rejections`·`invalid`·`send_failed`·`internal_error`는 0이다. r1의 외부 수신은 30,475건 모두 XSD 통과이다.

### 27.11 결함

| # | 심각도 | 내용 | 영향 | 위치 |
|---|---|---|---|---|
| D-30 | 하 | lockstep 같은 시드에서 첫 SystemStatus의 송신 프레임(0 또는 1)이 실행마다 달라, LinkOutcome·GCS 수신 일부가 같지 않다(DEC-039) | 60 s 동안 LinkOutcome 10,412건 중 1~7건, GCS 수신 1~4건. truth 궤적은 동일 | `agent/src/swarm_agent/runtime.py:353` |

틱 해제(`_try_release`)는 onboard NavigationReport로만 판단하고, onboard SystemStatus는 도착 즉시 보고 대상에 넣는다. 그래서 틱 처리와 도착 순서가 경합하는 것으로 본다(코드 확인 기준, 수정 전 빌드와 대조하지는 않았다). SystemStatus가 바뀌는 다른 시점(고장 주입 등)도 같은 구조이지만 이번 구간에는 변화가 없었다.

| # | 상태 | 비고 |
|---|---|---|
| D-29 | 해소 | 연속 전송 realtime 16/16, lockstep 8/8 COMPLETED |
| O-23 | 해소 | waypoint 4대 순서 정상, 프레임 0 지연은 다른 프레임과 같음 |
| O-26 | 해소 | 단독 RoutePlan 뒤 task-001 CANCELLED(preempted) |

### 27.12 관찰

- O-28: flocking은 EXECUTING을 보내지 않아 외부 마지막 값이 EXECUTION_PENDING으로 남는다(uav-005·006). §25·§26과 같은 동작이다. waypoint 기체에는 남지 않는다.
- O-29: 2점 route 작업은 항로점을 지날 때 진행률을 담은 EXECUTING을 한 번 더 보낸다(ACCEPTED → EXECUTING ×2 → COMPLETED).
- O-30: order2는 Agent의 첫 틱이 0.64 s에 처리되어 프레임 0 송신이 없었다(FlightCapability tx 0.64 s, 첫 TaskStatus 1.3 s). realtime 시작 경합으로 보이며, 순서는 ACCEPTED → EXECUTING으로 정상이다. 이 때문에 프레임 0 지연은 r1 값으로 적었다.
- O-17은 그대로다.

### 27.13 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| D-30의 수정 전 빌드 비교, 고장 주입 등 SystemStatus 변화 시점의 lockstep 재현성 | 현재 빌드의 무고장 60 s만 비교했다 |
| Gateway를 둔 lockstep의 같은 시드 재현성 | Gateway 발행 시각은 마지막 틱 시각이라 시드로 정해지지 않는다. 판정 대상에서 뺐다 |
| 같은 `plan_id`에 내용만 다른 계획, 여러 RoutePlan을 참조한 MissionPlan | 이번 범위 밖 |
| formation 등 다른 MA | realtime·lockstep의 waypoint·flocking만 돌렸다 |

## 28. 20차 시험: D-30 재시험, lockstep 재현성 (2026-11-10)

기준은 wp0-contracts ef6cf99이다(IMP-AGT-036, eed8d76). lockstep에서 NavigationReport를 뺀 onboard 입력을 `header.frame + 지연` 틱에 처리하도록 바뀌었다(SystemStatus +1, 임무장비 출력·Detection +2). C++를 다시 빌드했다. Agent 단위 시험 `test_agent_onboard_order.py`는 9건 통과, Gateway 단위 시험은 84건 통과·1건 건너뜀이다. 이번 차수는 실제 Core·Zenoh 스택에서 재현성을 본다.

### 28.1 방법

| 항목 | 내용 |
|---|---|
| 비교 도구 | `qa/gw_plan.py --lockstep-det`. 같은 시드 lockstep(rate 0, 평지)을 반복해 앞 60 s를 1번 실행과 비교한다 |
| 비교 대상 | truth 궤적(프레임별 전 엔티티), LinkOutcome 전체(송신·수신 시각, 결과, seq), GCS 수신(발신, 메시지, seq, 헤더 시각, 내용 CRC) |
| SystemStatus 변화 | Core를 일시정지하고 StepFrames로 프레임 1000·2000까지 정확히 간 뒤 SENSOR 고장을 주입했다(uav-004 10 s, uav-002 5 s). 시나리오에 고장 예약 기능이 없어 이 방식을 썼다 |
| `late_onboard` | Agent 로그에서 "arrived after tick"을 찾았다. 카운터 값은 외부로 나오지 않으며 첫 건만 로그로 나온다 |

| 실행 | 구성 | 횟수 |
|---|---|---|
| noloss / loss | §27과 같은 7기 구성. 손실 없음 / GE 손실 + 30±8 ms | 각 8 |
| fault_noloss / fault_loss | 위 구성 + 프레임 지정 고장 2건 | 각 8 |
| payload | `qa_s4_engage` | 8 |
| qa_los / qa_cases | Detection이 나오는 기존 시나리오 | 각 5 |
| qa_p5_noloss | 임무장비 다종 시나리오, 기존 설정 그대로 | 8 + 앞선 5 |
| load50 | `qa_s6_load50`(50기) | 3 |
| gateway | 7기 + CAL Server·Gateway·외부 클라이언트, 외부 입력 없음, rate 2 | 5 |
| ls_order1·2 | §27 ls_order와 같은 Gateway lockstep | 2 |
| r1, reg | realtime §26 시간표, 수정 없는 `qa/gw_integ.py` | 각 1 |

```
uv run python qa/gw_plan.py --lockstep-det qa/out/gw20/det --det-runs 8 --variants noloss,loss,fault_noloss,fault_loss,payload --base-port 49100
uv run python qa/gw_plan.py --lockstep-det qa/out/gw20/det_load --det-runs 3 --variants load50 --base-port 49100
uv run python qa/gw_plan.py --lockstep-det qa/out/gw20/det_gw --det-runs 5 --variants gateway --base-port 49200
uv run python qa/gw_plan.py --ext-prefix qa/out/gw20/det_gw/gateway
uv run python qa/gw_plan.py --lockstep-det qa/out/gw20/det_scn --det-runs 5 --variants scn:qa_los,scn:qa_cases,scn:qa_p5_noloss --base-port 49100
uv run python qa/gw_plan.py --out qa/out/gw20/ls_order1 --order-trial --lockstep --rounds 4 --base-port 48900
uv run python qa/gw_plan.py --out qa/out/gw20/r1
uv run python qa/gw_integ.py --out qa/out/gw20/reg
```

### 28.2 결과 요약

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-106 | 같은 시드 lockstep: 첫 SystemStatus 프레임, LinkOutcome, GCS 수신 (손실 없음·있음) | 통과 |
| TC-QA-107 | 실행 중 SystemStatus가 바뀌는 조건의 같은 비교 | 통과 |
| TC-QA-108 | 임무장비 출력·Detection 시나리오의 같은 비교 | 통과 |
| TC-QA-109 | `late_onboard` 경고 (50기 포함) | 통과 |
| TC-QA-110 | 프레임 0 처리 순서 (TC-QA-100 회귀) | 통과 |
| TC-QA-111 | Gateway 외부 수신·XSD (TC-QA-105 회귀) | 통과 |
| TC-QA-112 | Gateway를 둔 lockstep (TC-QA-104 회귀) | 통과 |
| TC-QA-113 | Gateway lockstep 같은 시드 재현 | 통과 (외부 입력 없는 구성) |

모든 실행에서 truth 누락 프레임 0, 프로세스 이상 종료 0, 로그 이상 항목 0, 외부 수신 XSD 실패 0이다.

### 28.3 TC-QA-106~108 같은 시드 비교

| 구성 | 실행 | truth 궤적 | LinkOutcome | GCS 수신 | 첫 SystemStatus (전 기체) | 프레임 0 미전달 |
|---|---|---|---|---|---|---|
| noloss | 8 | 동일 | 동일 | 동일 | tx 0.02 s | 0 |
| loss | 8 | 동일 | 동일 | 동일 | tx 0.02 s | 2 (링크 손실, 8회 동일) |
| fault_noloss | 8 | 동일 | 동일 | 동일 | tx 0.02 s | 0 |
| fault_loss | 8 | 동일 | 동일 | 동일 | tx 0.02 s | 2 (링크 손실, 8회 동일) |
| payload `qa_s4_engage` | 8 | 동일 | 동일 | 동일 | tx 0.02 s | 0 |
| `qa_los` | 5 | 동일 | 동일 | 동일 | tx 0.02 s | 0 |
| `qa_cases` | 5 | 동일 | 동일 | 동일 | tx 0.02 s | 0 |
| `qa_p5_noloss` | 8 | 동일 | 동일 | 동일 | tx 0.02 s | 0 |

- §27에서 실행마다 4~6 / 7로 갈리던 프레임 0 SystemStatus는 0건이 되고 전 기체가 틱 1로 모였다. D-30은 **해소**다.
- fault 실행의 SystemStatus 변화 시각은 8회 모두 같다. uav-004는 20.04 s(고장)·30.02 s(해제), uav-002는 40.04 s·45.02 s이다.
- 앞선 `qa_p5_noloss` 5회 중 1회만 궤적 비교가 "다름"으로 나왔다. 관측기가 그 실행의 프레임 0 truth를 놓쳐 목록 위치가 어긋난 것이었다(LinkOutcome·GCS 수신은 동일). 프레임 번호로 맞춰 다시 비교하도록 고치고 8회를 돌려 전부 동일함을 확인했다(궤적 33,011행, 누락 0).

임무장비 출력의 양이다(1번 실행, 60 s).

| 시나리오 | onboard 출력 | GCS 보고 |
|---|---|---|
| `qa_s4_engage` | SensorActivity 18,414, JammerActivity 21,483 | SensorActivity 1,980, JammerActivity 3,600 |
| `qa_los` | Detection 42,966, SensorActivity 30,690 | SensorActivity 600 |
| `qa_cases` | Detection 3,100, SensorActivity 3,100, JammerActivity 3,100 | SensorActivity 60, JammerActivity 60 |
| `qa_p5_noloss` | SensorActivity 15,390, JammerActivity 3,078 | SensorActivity 3,000 |

### 28.4 TC-QA-109 `late_onboard`

| 구성 | Agent 로그 수 | "arrived after tick" |
|---|---|---|
| 7기 구성과 임무장비 시나리오 | 63 | 0 |
| 50기 lockstep (60 s, 실행당 벽시계 약 28~31 s) | 3 | 0 |
| Gateway lockstep | 7 | 0 |
| realtime (r1, reg) | 2 | 0 (lockstep 전용 경로) |

50기 3회도 궤적·LinkOutcome·GCS 수신이 서로 같다(첫 SystemStatus tx 0.02 s, 프레임 0 미전달 0).

### 28.5 TC-QA-110 프레임 0 처리 순서

| 구성 | task-001 순서 (GCS / 외부) | 프레임 0 송신 |
|---|---|---|
| ls_order1·2 | waypoint 4대 ACCEPTED → EXECUTING / EXECUTION_PENDING → EXECUTING | FC 7, Nav 7, TS 7, 미전달 0 |
| r1 (realtime) | 같음 | 없음 (O-30). 첫 송신 tx 0.26 s |

lockstep의 프레임 0·이후 지연은 §27과 같다(20 ~ 40 ms).

### 28.6 TC-QA-111 회귀

| 항목 | §27 reg | reg |
|---|---|---|
| 외부 수신 / XSD 통과 | 13,067 / 13,067 | 13,070 / 13,070 |
| `MA_NavigationReport` / `SystemStatus` | 650 / 9 | 651 / 9 |
| `MA_FlightCommandStatus` / `MA_FlightCapability` / `MA_TaskStatus` | 5 / 5 / 12 | 5 / 5 / 12 |
| `MA_PackagePartnerStatusReport` / `MA_PositionReport` | 3,242 / 3,892 | 3,242 / 3,892 |
| `PO_Activity` / `EA_Activity` / `StrikeActivity` | 5,110 / 136 / 6 | 5,112 / 136 / 6 |
| Nav 발행률 기본 / 두 기체 차단 / GCS 차단 / 해제 / 재기동 뒤 (건/s) | 5.00 / 3.00 / 0 / 5.00 / 4.96 | 5.00 / 3.00 / 0 / 5.00 / 4.97 |
| uav-004 DEGRADED / OPERATIONAL (모의 s) | 55.08 / 62.15 | 55.12 / 62.10 |
| 위치 짝짓기, 변환 오차 | 100%, 0 m | 100%, 0 m |

r1도 §26·§27과 같은 결과다. 거부 9건, XSD 위반 3건 -ERR, 승인 응답 전달 9건, 차단 중 DROPPED·해제 뒤 DELIVERED이고, 외부 수신 30,400건 전부 XSD 통과이다. Gateway `rejections`·`invalid`·`send_failed`·`internal_error`는 0이다.

### 28.7 TC-QA-112 Gateway lockstep

| 항목 | §27 ls_order | ls_order1 | ls_order2 |
|---|---|---|---|
| 조건별 COMPLETED (연속 1점·2점, 2 s 1점·2점) | 4 / 4 / 4 / 4 | 4 / 4 / 4 / 4 | 4 / 4 / 4 / 4 |
| MissionPlan 먼저 도착 (연속 전송 8쌍) | 4 | 4 | 5 |
| 외부 발행 / 거부 | 32 / 0 | 32 / 0 | 32 / 0 |
| 외부 XSD 실패 | 0 | 0 | 0 |

**기준선과 달라진 값 (IMP-AGT-036의 의도된 결과)**

| 항목 | §27 ls_order | ls_order1 | 판정 |
|---|---|---|---|
| 첫 SystemStatus tx | 0 (일부 0.02 s) | 0.02 s (전 기체) | 의도된 결과. SystemStatus +1틱 |
| 첫 SensorActivity tx | 0.02 s | 0.04 s | 의도된 결과. 임무장비 출력 +2틱 |
| 프레임 0 송신 합계 | 27 | 21 | 의도된 결과. 프레임 0 SystemStatus 6건이 틱 1로 이동 |
| FC·Nav·TaskStatus·PeerStatus·FlightCommandStatus 첫 tx | 0 / 0 / 0 / 0.06 s / 0.02 s | 같음 | 변화 없음 |
| 모의 20 s까지 메시지별 건수 | 같음 | 같음 | 변화 없음 |
| 모의 20 s까지 전 기체 궤적 (첫 외부 입력 전) | 기준 | 동일 | 변화 없음 |

realtime(r1, reg)은 `_hold_onboard`를 지나지 않으며 수치 변화가 없다.

### 28.8 TC-QA-113 Gateway lockstep 같은 시드

외부 입력이 없는 구성(`gateway`, 5회)이다.

| 항목 | 결과 |
|---|---|
| truth 궤적, LinkOutcome, GCS 수신 | 5회 모두 동일 |
| 외부 수신 / XSD 통과 | 6,467 / 6,460 / 6,460 / 6,460 / 6,470, 전부 통과 |
| 외부 MA_PositionReport의 기체별 값 순서 | 1,350 ~ 1,352건 비교, 불일치 0 |
| 건수 차 | PO_Activity 최대 3, PackagePartner·PositionReport 최대 2 |

건수 차는 정지 시점이 달라 생긴다. 드라이버가 60 s가 지난 뒤 멈추므로 실행마다 마지막 프레임이 3,053 ~ 3,058로 다르다. 공통 구간의 값은 일치한다.

외부 입력이 있는 ls_order1·2는 재현 대상이 아니다. Gateway 발행 시각이 도착 시점의 마지막 틱(ls_order1 20.02 s, ls_order2 20.12 s 등)이라 시드로 정해지지 않는다. 입력을 받은 waypoint 4대의 궤적은 달라졌고 입력을 받지 않은 flocking 3대의 궤적은 같았다. 결과 판정(COMPLETED 수)은 같다.

### 28.9 결함

새 결함 없음.

| # | 상태 | 비고 |
|---|---|---|
| D-30 | 해소 | 무고장·고장·임무장비·50기 lockstep 비교에서 전부 동일 |

### 28.10 관찰

- O-30 재발: r1은 첫 송신이 0.26 s였다(FlightCapability·Nav·TaskStatus tx 0.26 s, 첫 SystemStatus 1.00 s). §27 order2는 0.64 s였다. realtime 시작 때 Core가 Agent 경로 형성 전에 틱을 시작하는 것으로 보이며, lockstep에서는 나오지 않았다. 순서와 판정에는 영향이 없다. 원인은 확인하지 않았다.
- O-31: Gateway lockstep(rate 1)의 Core overrun은 7, 28건이다(§27 11건). 누락 프레임 0이고 판정에 영향은 없다. realtime은 r1·reg 각 1건이다.
- O-28·O-17은 그대로다.

### 28.11 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| `late_onboard`가 실제로 세어지는 경우의 통합 동작 | 이번 실행에서 경고가 한 번도 나오지 않았다. 지연을 강제로 만드는 시험은 하지 않았고, 단위 시험(가짜 하네스)으로만 확인된다 |
| `late_onboard` 카운터 값 | 첫 건 경고 외에 외부로 나오지 않는다 |
| Detection을 받은 MA의 행동이 2틱 늦어진 영향의 정량 평가 | 궤적 재현성만 봤다. 수정 전 빌드와 임무 결과를 비교하지 않았다 |
| 외부 입력이 있는 Gateway lockstep의 재현 | 발행 시각이 시드로 정해지지 않아 재현 대상이 아니다 |
| 100기 lockstep, 60 s를 넘는 구간 | 50기 60 s까지만 돌렸다 |

## 29. 21차 측정: P1 성능 병목 (2026-11-10)

DEC-079·OPN-067의 판단 자료다. 제품 코드는 고치지 않았고 판정이 아니라 측정이다. 기준은 wp0-contracts 5ccfe81(31553d6 포함), `msvc-release`, Zenoh TCP 루프백, lockstep 최대 배속(rate 0)이다. 도구는 `qa/perf_p1.py`, `qa/perf_agent.py`, 결과는 `qa/out/perf/`(git 제외)다.

### 29.1 결론

| 항목 | 값 |
|---|---|
| 3-DoF 100대 waypoint, 기본 스케줄링 | 약 1.0배 |
| 같은 조건, P 코어 고정 | 1.7배 |
| 3-DoF 100대 flocking | 0.27배, P 코어 고정 0.45배 |
| Agent를 빼면 (Core+Datalink만) | 25.6배 (프레임 0.78 ms) |
| 목표 10배의 프레임 예산 | 2 ms |

- Core와 Datalink는 waypoint 부하에서 병목이 아니다. 프레임의 대부분은 기체별 메시지가 Python Agent를 드나드는 비용이다.
- MA 비용은 waypoint에서 사실상 0이다(hold와 배속이 같다).
- Agent 분할만으로는 약 2.8배에서 포화한다. 8분할은 시작이 멈춰 측정하지 못했다(D-31).
- 3-DoF 100대 10배는 항법·제어 메시지 일괄화와 FA C++ 이전을 합치면 도달 가능하다는 추정이다. flocking 10배는 나열된 선택지로 불가능하다.

### 29.2 환경

i9-14900HX(P 8코어 16스레드, E 16코어, 논리 32), AC 전원, 균형 전원 관리, 측정 외 부하 약 8%다. 단일 스레드 속도는 P가 E의 약 2배다(Python 루프 25.3M 대 13.7M회/0.5 s). 다른 세션이 함께 도는 PC라 고정하지 않은 실행의 편차가 크다. 프로세스를 P 코어(논리 0~15)에 묶은 수치(`_P`)가 반복성이 좋아 분해·추정의 기준으로 썼다. 측정 창은 프레임 250부터 1,250개(§29.3의 첫 표) 또는 750개다.

`qa_s6_load100`은 2-DoF 50대·3-DoF 50대 혼합이다. REQ-PRF-002가 3-DoF이므로 같은 파일의 100대를 모두 dof3로 바꾼 구성(d3)을 함께 쟀다. §10.4의 0.97배는 rate 1 상한 아래의 값이라 이번 무제한 측정과 바로 비교할 수 없다.

### 29.3 TC-QA-114 — 실효 배속

3회의 중앙값(최소~최대)이다.

| 구성 | 혼합 2/3-DoF | 3-DoF 100대 | 3-DoF, P 고정 |
|---|---|---|---|
| waypoint, Logger 끔 | 0.63 (0.55~0.71) | 1.04 (0.83~1.11) | 1.69 (1.68~2.02) |
| waypoint, Logger 켬 | 0.73 (0.54~0.74) | 1.01 (0.96~1.61) | 미측정 |
| MA=hold | 0.56 (0.54~0.68) | 1.03 (0.60~1.34) | 1.70 (1.57~1.84) |
| flocking, Logger 끔 | 0.24 (0.19~0.26) | 0.27 (0.26~0.28) | 0.45 (0.42~0.50) |
| flocking, Logger 켬 | 0.24 (0.19~0.36) | 0.22 (0.19~0.24) | 미측정 |

혼합 구성 P 고정은 waypoint 1.81, flocking 0.41배로 3-DoF와 같은 수준이다. 고정하지 않았을 때의 혼합·3-DoF 차이는 동역학 차이가 아니라 스케줄링 편차로 본다. Logger 영향은 편차 안이고, Logger CPU는 50~100%다.

Agent 일을 단계적으로 뺀 비용 사다리다(3-DoF, P 고정, 2회).

| 구성 | 배속 | 프레임 ms | 직전 대비 |
|---|---|---|---|
| waypoint 전체 | 1.69 | 11.8 | |
| MA=hold | 1.70 | 11.8 | MA 비용 0 |
| hold + FA·ControlOutput 없음 (항법은 수신) | 3.45, 3.76 | 5.5 | FA·제어 발행 6.3 ms |
| 기체를 맡지 않는 Agent (틱→FrameDone만) | 20.1, 19.6 | 1.0 | 항법 수신 4.5 ms |
| Agent 없음 | 25.7, 25.5 | 0.78 | Agent 프로세스 0.2 ms |

### 29.4 TC-QA-115 — 프레임 분해

프레임은 Core(적분·발행) → Agent와 Datalink(병렬) → Core 순의 직렬 사슬이다. 틱과 FrameDone의 수신 시각으로 나누었다. 값은 ms의 평균(p50)이다(3-DoF, P 고정, timers 계측).

| 구간 | waypoint | flocking |
|---|---|---|
| 프레임 전체 | 11.4 (9.3) | 49.6 (48.0) |
| 틱 → Agent FrameDone | 9.8 (7.2) | 47.5 (45.8) |
| 틱 → Datalink FrameDone | 1.7 (0.09) | 21.4 (20.7) |
| 마지막 FrameDone → 다음 틱 (Core·전송) | 1.5 (1.9) | 2.1 (2.0) |
| Agent가 마지막인 프레임 | 98% | 100% |

프레임의 끝은 거의 항상 Agent가 정한다. Datalink는 waypoint에서 무시할 수 있고 flocking에서는 21 ms로 두 번째 병목이다.

Agent의 프레임당 시간이다(ms, 같은 계측). 콜백은 다른 스레드에서 돌아 합이 프레임을 넘을 수 있다.

| 항목 | waypoint | 비율 | flocking | 비율 |
|---|---|---|---|---|
| 틱 처리(`_process_tick`) | 5.86 | 51% | 36.2 | 73% |
| ├ MA | 0.09 | 1% | 29.2 | 59% |
| ├ FA `step` 100회 | 1.26 | 11% | 1.43 | 3% |
| ├ Zenoh put, ControlOutput 100회 (34 µs/회) | 3.41 | 30% | 3.67 | 7% |
| ├ 헤더·직렬화 | 0.54 | 5% | 0.57 | 1% |
| ├ activity 보고·begin_frame·param | 0.43 | 4% | 1.69 | 3% |
| 입력 해석·분배 (주 스레드) | 0.57 | 5% | 5.07 | 10% |
| 버스 콜백 (Zenoh 스레드) | 1.58 | 14% | 8.44 | 17% |
| `queue.get` (대부분 입력 대기) | 4.49 | 39% | 5.78 | 12% |

flocking의 입력 해석·콜백은 대부분 PeerStatus(971건/프레임)다. 콜백 6.4 ms, 해석 4.5 ms.

cProfile(주 스레드, 자체 시간 비율)의 상위 항목이다. 계측으로 배속이 낮아져 절대값은 쓰지 않는다.

| | waypoint | flocking |
|---|---|---|
| Zenoh `Session.put` | 28% | 12% |
| 큐·락 (대부분 입력 대기) | 28% | 12% |
| `flocking.py` | | 32% |
| `runtime.py` | 8% | 12% |
| `fa.py` | 5% | 2% |
| protobuf 직렬화·해석 | 2% | 2% |

- 틱 처리 안의 대기는 작다. P 고정에서 틱 처리의 스레드 CPU와 벽시계가 5.79 대 5.86 ms다. 기본 스케줄링에서는 11.6 대 19.9 ms로 벌어지는데 선점과 GIL 대기를 나누지 못했다.
- 자기 ControlOutput 수신(콜백 0.69 + 해석 0.09 ms)을 구독을 메시지별로 바꿔 없앤 측정은 차이가 편차 안이었다(1.98, 1.69배 대 1.69배).
- `sys.setswitchinterval(0.1 ms)`는 더 느리다(waypoint 0.49배, flocking 0.09배).

### 29.5 TC-QA-116 — 프레임당 메시지

버스 전체 건수를 `**` 구독으로 셌다(3-DoF, rate 0.3·0.1). `sim/param`은 벽시계 1 s 주기라 배속이 오르면 프레임당 건수가 줄어든다.

| 키 | waypoint 건/프레임 | flocking 건/프레임 | flocking B/프레임 |
|---|---|---|---|
| `onboard/*/NavigationReport` | 100 | 100 | 13,549 |
| `onboard/*/ControlOutput` | 99 | 100 | 5,092 |
| `link/state` | 91 | 91 | 5,291 |
| `sim/param/*` | 12.8 | 36.8 | 52,974 |
| `swarm/*/rx/p2p/PeerStatus` | 0 | 980 | 184,806 |
| `swarm/*/tx/p2p/PeerStatus` | 0 | 10 | 1,831 |
| `link/outcome` | 2 | 1,002 | 58,038 |
| 기타 | 약 10 | 약 10 | 약 17,800 |
| 합계 | 314건, 41 KB | 2,330건, 339 KB | |

혼합 구성은 waypoint와 같다(321건, 42 KB). Agent 입출력은 다음과 같다.

| | waypoint | flocking |
|---|---|---|
| 입력 | 204건 (항법 100, 자기 ControlOutput 100, 기타 4) | 1,175건 (PeerStatus 971 포함) |
| 출력 | 약 105건 (ControlOutput 100, FrameDone, 보고·param) | 약 130건 (PeerStatus 10 포함) |

flocking 부하의 원인은 PeerStatus 팬아웃이다. 프레임당 송신 10건이 수신 980건과 outcome 1,000건이 된다.

### 29.6 TC-QA-117 — CPU와 GIL

프로세스 CPU와 스레드별 상위 값(%)이다. 3-DoF, P 고정.

| | waypoint | flocking |
|---|---|---|
| Agent 전체 | 158 | 181 |
| Agent 상위 스레드 | 69, 28, 17, 12 | 77, 34, 29, 8 |
| Core | 85 (5개 스레드에 분산) | 20 |
| Datalink | 7 | 60 |

판단: Agent는 단일 프로세스·GIL에 묶여 있지만 정도가 다르다.

- flocking: GIL을 쥐는 Python 구간의 합이 프레임과 같다(틱 36.2 + 입력 5.07 + 콜백 8.44 = 49.7 ms 대 프레임 49.6 ms). 포화했다.
- waypoint: 같은 합이 8.0 ms로 프레임의 70%다. 나머지는 Core와 전송을 기다리는 시간이다. 프로세스 분할 효과가 작은 이유다.
- 코어 고갈은 아니다. 시스템 평균 사용률 11~18%이고 50%를 넘는 논리 코어는 0~8개다.

### 29.7 TC-QA-118 — 선택지별 배속

Agent 분할은 `--participant agent-N`으로 실제로 쟀고, 나머지는 사다리와 계측값에서 낸 추정이다. 구현해 잰 값이 아니며 기준은 3-DoF, P 고정 11.8 ms(1.69배)다.

| 선택지 | waypoint | flocking | 근거 |
|---|---|---|---|
| 현재 | 1.69 | 0.45 | 실측 |
| P 코어 고정만 (기본 스케줄링 대비) | 1.0 → 1.7 | 0.27 → 0.45 | 실측 |
| Agent 2분할 | 2.45 (2.44, 2.46) | 0.63 (0.71, 0.56) | 실측 |
| Agent 4분할 | 2.76 (2.68, 2.84) | 0.62 (0.73, 0.51) | 실측 |
| Agent 8분할 | 측정 불가 | 측정 불가 | D-31 |
| 일괄 MA `on_step_batch` | 변화 없음 | 이미 일괄. 내부 절반 축소 시 0.6 | hold와 동일 / MA 29.2 ms |
| FA·감속 경로 C++ 이전 (항법은 지금처럼 Python으로) | 3.5 | 0.5 | FA 없음 사다리 5.5 ms |
| 항법·제어 메시지 일괄화 (기체별 → 프레임당 1건) | 5.4 | 0.5 | 약 8 ms 절감 |
| 일괄화 + FA C++ | **약 11 (8~13)** | 약 0.6 | 약 1.85 ms |
| 위 + PeerStatus 주기 축소·묶음 + flocking 내부 축소 + Agent 분할 | | 1~3 | Datalink 21 ms가 하한. 미측정 |

- 일괄화의 절감 약 8 ms는 put 3.3 ms, 자기 수신 0.8 ms, 항법 수신 4.5 ms에서 일괄 메시지 해석 0.5 ms를 뺀 값이다.
- 일괄화 + FA C++의 프레임은 사다리 1.0 ms에 MA 0.09, 틱 관리 0.4, 일괄 해석 0.3, C++ FA 약 0.05 ms를 더한 약 1.85 ms다. 8~13배의 폭은 일괄 메시지의 해석·전송 비용을 재지 못한 불확실성이다.
- 기본 스케줄링에서는 P 고정 대비 약 1.6배 느리다. 일괄화 + FA C++도 고정 없이는 6~8배로 본다.

**권고.** 3-DoF 100대 10배는 (1) 항법·제어 메시지를 프레임당 1건으로 일괄화하고 (2) FA를 C++로 옮기고 (3) 실행기에서 P 코어를 쓰도록 하는 조합으로 시도한다. 이 조합의 추정은 약 11배이고 구현 후 다시 재야 한다. Agent 분할은 약 2.8배에서 포화하고 D-31이 있어 우선순위를 낮춘다. 일괄 MA는 waypoint에 효과가 없다. flocking은 PeerStatus 팬아웃과 Datalink 비용 때문에 나열된 선택지로 10배가 불가능하므로, 도달 가능한 값(1~3배, 미측정)을 기준으로 OPN-067에서 목표를 나누어 정하기를 권한다.

### 29.8 결함

| # | 상태 | 내용 |
|---|---|---|
| D-31 | 신규 | Agent 8분할 lockstep이 시작하지 못한다. 시작 시도 17회 전부 |

재현: `uv run --with psutil python qa/perf_p1.py --out qa/out/perf_try --only d3_w_a8 --meas 300`. 참여자는 `datalink-0`, `agent-0~7`이고 Core를 띄우기 전에 11 s 기다린다.

- 결과: Agent 전원이 적재를 기록하지만 Core가 `waiting for ready: agent-1, agent-2, agent-6, agent-7 (frame 0)`처럼 일부를 기다리며 멈춘다. 빠지는 참여자는 실행마다 다르다.
- 2·4분할은 멈추지 않았다.
- 준비 신호(`FrameDone{frame=0}`)는 적재할 때 한 번만 발행하고, Core의 시나리오 재발행은 이름이 같으면 Agent가 무시한다. 경로 형성 전에 발행돼 유실된다는 추정이며 원인은 확인하지 않았다.
- 시나리오를 파일로 직접 준 시도에서는 9개 전부가 미준비로 남았다. 관측자가 대신 준비 신호를 내는 우회도 8분할을 풀지 못했는데, 그 실행에서 신호가 실제로 나갔는지는 기록이 없다.

대행 신호는 저배속 실행에서 시작 뒤에 나간 경우가 있다(`ready_proxied` 1~3, 상태 보고가 50프레임마다라 시작 여부를 늦게 안다). 측정 창은 프레임 250부터라 수치에 영향이 없다.

### 29.9 관찰

- O-32: E 코어 배치 영향이 크다. 같은 구성의 고정 유무로 약 1.6배 차이가 나고, 기본 스케줄링의 실행 간 편차가 waypoint 0.83~1.11배, hold 0.60~1.34배, Agent 없는 구성 14~25배다.
- O-33: flocking에서 `sim/param`이 저배속 측정 기준 52 KB/프레임이다. 벽시계 1 s 주기라 배속이 오르면 줄어든다.

### 29.10 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 일괄화·FA C++ 배속의 실측 | 구현이 없어 추정만 했다 |
| Agent 8분할 이상 | D-31 |
| P 고정의 Logger 켬 구성 | 측정 범위에서 뺐다 |
| Zenoh 설정 조정(공유 메모리, 배치 조정) | 요청 선택지 밖이다 |
| Bridge·Monitor 연결 상태, 6-DoF, 다른 PC | 범위 밖이다 |
| 고정 없는 실행의 GIL 대기와 선점 분리 | 사이클 계측이 둘을 구분하지 못한다 |

## 30. 22차 판정: P2 GCS 재밍·개별 두절·링크 상실 행동 (2026-11-10)

DEC-078을 실제 스택으로 확인했다. 기준은 wp0-contracts 2e79ff3 병합(afea456), `msvc-release`, Datalink·Agent·Core 실제 프로세스, Zenoh TCP 루프백, lockstep이다. 도구는 `qa/p2_lostlink.py`, 결과는 `qa/out/p2/`(git 제외)다.

### 30.1 결론

| TC | 항목 | 판정 |
|---|---|---|
| TC-QA-119 | 기본 정책, `GCS_LINK_CUT`: 약 5 s 뒤 선회, 복구 뒤 유지, 새 명령으로 종료 | 통과 |
| TC-QA-120 | 기본 정책, 재밍 구역 진입 | 통과 |
| TC-QA-121 | `RESUME_ON_RECOVERY`: 복구 시 중단 작업 재개 | 통과 (작업 없는 기체의 D-32는 수정 확인, §30.12) |
| TC-QA-122 | `CONTINUE`: 두절·복구와 무관하게 지속 | 통과 |
| TC-QA-123 | 지정 경로·우선순위, MA별 동작 | 통과 |
| TC-QA-124 | 한 기체 두절의 다른 기체 영향 | 통과 (독립 기체). 같은 무리·편대는 O-37 |
| TC-QA-125 | 같은 시드 재현성 (Heartbeat·불완전 링크·두절·재밍) | 통과 |
| TC-QA-126 | 기존 시나리오 영향 | 영향 3건 목록 (§30.8) |

P2 기준인 GCS 재밍, 개별 기체 두절, 링크 상실 행동 시연은 실제 스택에서 동작한다. 신규 결함은 D-32(낮음) 1건이며 수정을 확인했다(§30.12).

판정에 MD 외부 출력은 필요하지 않았다. 다만 GCS로 보고되는 `FlightCommandStatus`만으로는 두절 시점을 알 수 없어(O-34) 기체가 버스에 낸 `swarm/<기체>/tx/vi/FlightCommandStatus`로 판정했다.

### 30.2 방법

| 항목 | 내용 |
|---|---|
| 시나리오 | 스크립트가 생성. 3-DoF `skywalker_x8`, 고도 500 m, 20 m/s로 북쪽 20 km 목표. GCS는 2 km 남쪽. 손실 없는 링크 |
| 상실 시점 | command_id `<기체>-lost-link-<n>`의 첫 tx 상태 시각 |
| 재개 시점 | 상실 뒤 첫 `<기체>-task-<n>` 상태 시각 |
| Heartbeat | `LinkOutcome`의 `GcsHeartbeat` 전달·폐기 |
| 선회 | 상실 위치 중심의 거리 범위(`rmin`~`rmax`)와 구간 순이동 속력 |
| 재밍 | `truth/event/jam_zone`으로 구역을 켜고 끈다 |

재현: `uv run python qa/p2_lostlink.py --case cut|jam|iso|iso2|det|regress --out qa/out/p2/<이름>`

### 30.3 TC-QA-119, 121~123 — `GCS_LINK_CUT` (`--case cut`)

19대. 모의 20 s에 60 s 두절, 80 s 복구, 130 s에 새 명령. 상실은 모두 마지막 Heartbeat 수신 후 5.06 s다(타임아웃 5 s + 판정 틱·지연).

| 기체 | 구성 | 상실 s | 복구 뒤 | 판정 |
|---|---|---|---|---|
| uav-001 | 기본, 작업 있음 | 24.10 | 반경 312 m 선회 유지. 130.1 s 새 명령으로 t-001 CANCELLED(preempted), t-new-1 EXECUTING, 19.9 m/s로 이탈 | 통과 |
| uav-016 | 기본, 작업 없음 | 24.10 | 선회 유지. 130.08 s 새 명령으로 이탈 | 통과 |
| uav-002 | RESUME, 시나리오 작업 | 24.14 | 80.08 s 재개, 20.1 m/s | 통과 |
| uav-003 | RESUME, 버스 `TaskCommand` | 24.12 | 80.10 s 재개, 20.1 m/s | 통과 |
| uav-004 | RESUME, `ma_params` | 24.12 | 80.10 s 재개, 20.1 m/s | 통과 |
| uav-011 | RESUME, 3점 항로 | 24.12 | 80.08 s 재개, 항로점 진행 113.5·163.2 s, COMPLETED 203.0 s | 통과 |
| uav-017 | RESUME(`ma_params`), 작업 없음 | 24.10 | 선회가 끝나지 않음 (수정 뒤는 §30.12) | D-32 |
| uav-005·006·007 | CONTINUE (시나리오 작업, 버스, `ma_params`) | 없음 | 내내 20.1 m/s | 통과 |
| uav-010 | 작업 HOLD + `ma_params` continue | 24.12 | 선회 유지. 작업 정책이 MA 변수를 앞선다 | 통과 |
| uav-008 | 기본, 3 s 두절 | 없음 | 20.1 m/s. 타임아웃 미만은 상실 아님 | 통과 |
| uav-009 | 대조, 두절 없음 | 없음 | Heartbeat 216건 전달 | 통과 |
| uav-012 | flocking_basic, 기본 | 상태 없음 | 궤적으로 반경 323~326 m 선회 유지 (O-35) | 통과 |
| uav-018 | flocking_basic, RESUME | 상태 없음 | 복구 뒤 22.1 m/s | 통과 |
| uav-019 | flocking_basic, CONTINUE | 상태 없음 | 내내 22.1 m/s | 통과 |
| uav-013 | hold MA, 기본 | 24.12 | 선회 유지 | 통과 |
| uav-015 | formation 추종기, 기본 | 24.14 | 반경 414 m 선회 유지 | 통과 |
| uav-014 | formation 리더, 두절 없음 | 없음 | 20.1 m/s | 통과 |

### 30.4 TC-QA-120 — 재밍 구역 진입 (`--case jam`)

반경 6 km 구역을 0.6 s에 켜고 100 s에 껐다. 기체가 비행으로 구역에 들어가 수신 Heartbeat만 끊긴다. 130 s에 uav-001에 새 명령.

| 기체 | 구성 | 진입 s | 상실 s | 이후 |
|---|---|---|---|---|
| uav-001 | 기본 | 24.46 | 29.12 | 궤도가 구역 밖으로 나가 56.06 s Heartbeat 복구. 선회 유지. 130.12 s 새 명령으로 이탈 |
| uav-006 | 기본, 선회 반경 50 m 지정 | 19.16 | 23.12 | 41.06 s 복구. 214 s까지 반경 86~88 m 선회 유지 |
| uav-002 | RESUME | 16.00 | 20.14 | 45.10 s 재개 → 59.12 s 재상실, 3회 반복 (O-36). 구역 해제 뒤 20.1 m/s |
| uav-007 | RESUME, 반경 50 m | 19.16 | 23.14 | 67.08 s 재개 → 72.10 s 재상실, 3회 반복. 구역 해제 뒤 진행 |
| uav-003 | CONTINUE | 16.00 | 없음 | 20.1 m/s로 통과 |
| uav-004·005 | 기본, 구역 밖 | | 없음 | Heartbeat 215·216건 전달 |

상실은 모두 마지막 수신 후 5.06 s다. GCS만 덮는 구역(0.5~15 s)은 기체의 Heartbeat 수신을 끊지 않아 상실이 없다. 재밍은 수신단 기준이기 때문이다(DEC-009, DEC-028).

### 30.5 TC-QA-124 — 다른 기체 영향 (`--case iso`, `iso2`)

uav-001만 프레임 1000에 30 s 두절한 실행과 두절 없는 실행을 프레임 단위로 비교했다. 다른 기체 5대는 waypoint와 별도 flocking 무리다.

| 링크 | 다른 기체 궤적 | LinkOutcome | GCS 수신·상태 |
|---|---|---|---|
| 손실 없음 | 18,755행 동일 | 4,523건 동일 | 동일 |
| 손실 있음 (GE) | 18,755행 동일 | 4,523건 동일 | 동일 |

같은 무리·편대의 한 기체(uav-001, 리더 uav-005)를 두절한 `iso2`의 위치 차이(m)다.

| 기체 | 40 s | 60 s | 80 s | 130 s |
|---|---|---|---|---|
| uav-002~004 (같은 무리, 두절 없음) | 51 | 156 | 약 156 | 약 155 |
| uav-006 (편대 추종기, 두절 없음) | 343 | 999 | 1,451 | 1,843 |
| uav-007 (독립 대조) | 0 | 0 | 0 | 0 |

### 30.6 TC-QA-125 — 같은 시드 재현성 (`--case det`)

TC-QA-106~108 방식으로 LinkOutcome, GCS 수신, 기체 tx의 FlightCommandStatus, truth 궤적을 1번 실행과 비교했다. 두절·재밍은 일시정지 후 정확한 프레임에 넣었다.

| 구성 | 실행 | LinkOutcome | GCS 수신 | 궤적 행 | 결과 |
|---|---|---|---|---|---|
| 손실 없음, 두절 2회 + 재밍 켜기·끄기 | 5 + rate 2 1회 | 5,802 | 1,276 | 27,720 | 전부 동일 |
| GE 손실 + 두절 2회 | 5 | 5,798 | 1,167 | 28,007 | 전부 동일 |
| 강한 손실 (상실·복구 반복, 상태 10건) | 5 | 5,808 | 694 | 28,007 | 전부 동일 |
| `qa_s3_link` | 5 | 15,760 | 1,555 | 42,014 | 전부 동일 |
| `qa_p5_near` | 5 | 11,120 | 4,746 | 33,011 | 전부 동일 |

`qa_s3_link`의 첫 비교는 차이 12~13건이 나왔다. 지연이 긴 `qa_slow`의 끝 무렵 송신이 실행 종료 뒤에 수신되어 잘린 것이어서(tx 57.74 s, rx 61.22 s), 끝 5 s의 송신을 빼고 다시 5회 돌린 값을 적었다.

### 30.7 결함

| # | 상태 | 등급 | 내용 |
|---|---|---|---|
| D-32 | 해결 (IMP-AGT-039, §30.12) | 낮음 | RESUME 정책에서 현재 작업이 없는 waypoint 기체는 복구해도 선회가 끝나지 않는다 |

- 재현: `uv run python qa/p2_lostlink.py --case cut --out qa/out/p2/cut`의 uav-017(`ma_params.lost_link_policy = resume_on_recovery`, 작업 없음).
- 기대: `LostLinkGuard` 설명은 복구 시 "중단한 비행(없으면 평소 동작)"으로 돌아간다고 한다.
- 결과: 80 s에 복구되었지만 214 s까지 반경 312 m 선회를 유지한다. `TaskPilot.step`이 `action == "resume"`일 때 진행 중 구간이 있어야 명령을 내므로 FA에 선회 명령이 남는다.

### 30.8 TC-QA-126 — 기존 시나리오 영향 (`--case regress`)

같은 빌드에서 Heartbeat 끔(`--heartbeat-hz 0`, 도입 전과 같은 동작), 기본, 전 기체 `continue` 세 가지로 lockstep 최대 배속 실행해 비교했다. `qa_s3_link`는 300 s, 나머지는 640 s다.

| 시나리오 | 기본 정책의 변화 | `continue` | 권고 |
|---|---|---|---|
| `qa_s3_link` | uav-004(qa_short 3 km)가 164.1 s에 상실, 선회해 끝 위치가 2.6 km 짧다. uav-010(flocking, qa_short)도 선회, 같은 무리 uav-009·011·012가 끌려 3.8~4.0 km 짧다. 나머지는 변화 없음 | 끔과 같음 | `continue`로 변경 |
| `qa_p5_near` | 5대 모두 재밍으로 선회. task-001 COMPLETED(끔 525~532 s)가 나오지 않고 끝 위치가 11.3~11.6 km 짧다 | 끔과 같음 | `continue`로 변경 |
| `qa_p5_range` | 5대 모두 GCS 12 km 경계 부근에서 선회. 끝 위치가 2.8~3.1 km 짧고 기대 "12 km 넘으면 계속 끊김"이 바뀐다 | 끔과 같음 | `continue`로 변경 |
| `qa_p5_noloss` | 변화 없음 (Heartbeat 3,205건 전달) | 변화 없음 | 그대로 |
| `qa_p5_nopayload` | 변화 없음 (Heartbeat 폐기 19건) | 변화 없음 | 그대로 |
| `qa_p5_nosensor` | 변화 없음 (Heartbeat 폐기 19건) | 변화 없음 | 그대로 |

- 위 변화는 기본 정책에 따른 영향 항목이며 결함이 아니다.
- "끔과 같음"과 "변화 없음"은 끝 위치 차이가 1~19 m로, 각 실행이 멈춘 프레임 차이(최대 약 45프레임, 0.44 m/프레임) 범위 안이라는 뜻이다.
- `qa_s3_link`의 손실·저대역 프로파일 기체(uav-002·003·005)는 Heartbeat 폐기가 1~6건/300건으로 적다. 링크 판정이 송신측 프로파일을 쓰므로 GCS → 기체 방향은 `gcs_default`의 영향을 받는다. 거리 조건은 양쪽을 본다.
- `qa_p5_near`를 쓰는 다른 도구(`qa/p5_e2e.py --scenario`, `qa/jam_late.py`, `qa/dl_restart_jam.py`)와 `qa_p5_range`의 TC-QA-039는 비행 궤적이 바뀌므로 기대를 다시 봐야 한다. 이들 도구는 이번에 다시 돌리지 않았다.

### 30.9 관찰

- O-34: `GCS_LINK_CUT` 중에는 기체 → GCS도 끊겨 `-lost-link-` 상태가 GCS에 가지 않고, 변화 보고(DEC-071)라 복구 뒤 다시 보내지 않는다. 기본 정책의 GCS는 다음 명령 때 CANCELLED로만 알고, 새 명령이 없는 uav-010·013·015·017은 끝까지 받지 못했다. 재밍처럼 수신만 끊기면 상실 즉시 받는다(uav-001 29.14 s). 복구 뒤 현재 명령 상태를 한 번 다시 보고할지 검토가 필요하다.
- O-35: flocking은 `FlightCommand`를 쓰지 않아 상실·재개 상태가 없다. 궤적으로만 알 수 있다.
- O-36: RESUME 기체가 재밍 구역 경계에서 선회와 재개를 반복한다. 선회 궤도가 구역 밖으로 나가 복구되고, 재개하면 다시 들어간다. 100 s에 3회였다. 정책 정의대로의 동작이지만 복구 판정에 유지 시간이 없어 생긴다.
- O-37: 한 기체의 선회가 같은 무리·편대에 영향을 준다. flocking 동료는 응집으로 약 156 m 어긋난 뒤 이웃 범위를 벗어나 임무를 잇는다. 목표가 없는 무리(`qa_s3_link`)는 함께 머문다. 편대 추종기는 두절된 리더를 따라 선회한다. 설계대로라면 문서에 적기를 권한다.

### 30.10 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| realtime·free-run 모드 | 판정을 lockstep으로만 했다 |
| Gateway·UI를 거친 `lost_link_policy` 지정 | 버스 `TaskCommand`와 시나리오로만 지정했다 |
| `LINK_CUT`(전체 두절), GCS 자체 두절, 다중 GCS | 요청 범위 밖이다 |
| 재밍 구역 깊숙이에서 해제까지 유지 | 진입 후 약 100 m에서 상실해 선회 궤도가 구역 밖으로 나갔다. 구역 해제 뒤 진행과 복구 시 동작은 확인했다 |
| `lost_link_timeout_s`와 `--heartbeat-hz` 변경 | 기본값만 확인했다 (끔은 §30.8) |
| 6-DoF, 지형 | 3-DoF·평지만 썼다 |
| `qa/p5_e2e.py` 등 기존 도구 재실행 | A/B 비교로 대체했다 |

### 30.11 §30.8 권고 반영 뒤 재실행 (2026-11-10)

`qa_s3_link`, `qa_p5_near`, `qa_p5_range`의 전 UAV에 `ma_params.lost_link_policy = continue`를 넣었다. 생성기 `qa/make_scenarios.py`, `qa/make_p5_variants.py`도 같게 고쳐 다시 생성해도 유지된다. `qa/p2_lostlink.py --case regress`는 시나리오의 지정을 지우고 모드별로 넣으므로 §30.8 비교는 그대로 재현된다. 링크 상실 행동의 시연은 `qa/p2_lostlink.py`가 맡는다. 결과는 `qa/out/p2/rerun/`(git 제외)이다.

| TC | 도구, 구성 | 결과 | 판정 |
|---|---|---|---|
| TC-QA-036 계열 | `qa/p5_e2e.py --scenario qa_p5_near --fault`, lockstep 최대 배속 | 프레임 27,552 발사, 28,018 도달, tgt-003 파괴. SENSOR 고장 중 탐지 0, 해제 뒤 재개. 프레임 누락 0 | 통과 |
| TC-QA-036 계열 | 같은 시나리오, realtime 1배속 | 프레임 27,583 발사, 28,048 도달, tgt-003 파괴. 프레임 누락 0, 로그 이상 없음 | 통과 |
| TC-QA-042 | `qa/jam_late.py`, realtime | 늦은 구독자 3명이 0.06~0.76 s에 활성 구역 수신, 주기 1.0 s. KILL 뒤 붙은 2명은 구역 0건 | 통과 |
| TC-QA-049 | `qa/dl_restart_jam.py`, realtime | 재시작 2회 모두 0.18 s, 0.12 s 안에 재두절. 그 뒤 구역 안 수신 전달 0 (JAMMED 1,320건, 1,785건) | 통과 |
| TC-QA-039 거리 | `qa_p5_range`, lockstep 32,000 프레임 | 5대 첫 OUT_OF_RANGE 프레임 25,580~25,925. 그 뒤 전달 0, GCS 수신 0 | 통과 |
| TC-QA-039 고장 | 예제 시나리오(변경 없음), uav-004, 120 s 두절, lockstep | 두절 중 수신 0 (FAULT_INJECTED 130건). 마지막 버림 뒤 0.12 s에 재수신 | 통과 |
| TC-QA-003, 018, 024 | `qa/run_qa.py --only 003,018,024`, `qa_s3_link` | PASS. 시드 2종 궤적 불일치 0 | 통과 |

- `qa_p5_near` lockstep의 Agent 로그에 `probe.json` 교체 PermissionError 1건이 있다. QA 프로브가 쓰는 중에 관찰자가 파일을 읽은 Windows 파일 경합이며 결과 파일은 정상이다. 제품 코드와 무관하다.
- `qa_p5_near` 발사 프레임은 Heartbeat 도입 전 기록(sim 551 s)과 같은 범위다.
- 다시 돌리지 않은 것: `qa/recovery_stack.py`, `qa/diag_determinism.py`, `qa/r4_det.sh`, 각 도구의 `--ui`·`--bridge` 경로.

### 30.12 D-32 수정 재시험 (IMP-AGT-039, 2026-11-10)

wp0-contracts b1630ba를 병합해 proto 생성물과 release를 갱신하고 `qa/p2_lostlink.py --case cut`을 다시 돌렸다(`qa/out/p2/cut_d32`, 프레임 누락 0, 프로세스 종료 없음, 로그 이상 없음).

| 구간 (uav-017, RESUME, 작업 없음) | 수정 전 | 수정 뒤 |
|---|---|---|
| 상실 전 5~20 s | | 순이동 20.1 m/s, 북쪽, 고도 500 m |
| 두절 중 35~78 s | 상실 위치 반경 312 m 선회 | 같음 (24.10 s 상실) |
| 복구 뒤 85~128 s | 반경 312 m 선회 유지 | 순이동 20.1 m/s, 북쪽 직진, 고도 500 m. 80.06 s Heartbeat 복구, 80.10 s 비행 명령 |
| 135~214 s | 반경 312 m 선회 유지 | 순이동 20.1 m/s, 북쪽 직진, 고도 500 m |

- D-32는 해결로 바꾼다. 복구 뒤 침로·속도·고도가 상실 전과 같고, 두절이 없던 대조 uav-009의 구간 속력과도 같다.
- 나머지 18대의 상실·복구 시각과 구간 궤적은 수정 전 결과와 같다.
- 이 시험은 상실 전 비행 명령이 없던 경우(상실 순간의 침로·속도·고도 유지)만 실제 스택으로 확인했다. 마지막 비행 명령으로 돌아가는 경우와 선회 중 작업이 취소된 경우는 TC-AGT-114~117(개발 시험)에만 의존한다.

## 31. 23차 측정: 항법·제어 일괄화 (2026-11-10)

DEC-081 1단계(IMP-CORE-029~030, IMP-AGT-040)를 실제 프로세스로 처음 돌린 결과다. 기준은 wp0-contracts 8f529f1(계약 0.17.0)을 병합한 clean 빌드, `msvc-release`, Zenoh TCP 루프백, lockstep 최대 배속(rate 0)이다. 측정 환경과 창은 §29와 같다(frame 250부터 1,250 프레임, 3회 중앙값, P 코어 고정은 논리 0~15). 제품 코드는 고치지 않았다.

### 31.1 결론

| 항목 | §29 (일괄화 전) | 이번 (일괄화 뒤) |
|---|---|---|
| 3-DoF 100대 waypoint, 기본 스케줄링 | 1.04배 | **10.21배** (10.16~10.44) |
| 같은 조건, P 코어 고정 | 1.69배 | **9.87배** (9.03~10.44) |
| 긴 창 7,500 프레임, 기본 / P 고정 | 미측정 | 10.26배 / 10.25배 |
| Logger 켬, 기본 스케줄링 | 1.01배 | 9.05배 (8.68~9.09) |
| flocking (참고), 기본 / P 고정 | 0.27 / 0.45배 | 0.41 / 0.52배 |
| Agent 없음, P 고정 | 25.7배 | 31.0배 |

- 일괄화만으로 Logger를 끈 3-DoF 100대는 목표 10배의 프레임 예산(2 ms) 언저리에 왔다. 프레임 1.95~2.03 ms로 여유는 2% 안팎이고 Logger를 켜면 9.05배로 목표 아래다.
- P 코어 고정의 이득은 사라졌다. 기본 스케줄링과 차이가 편차 안이다.
- FA C++ 이관 뒤 예상은 **기본 스케줄링 약 12.6배(12.1~12.8), P 고정 약 12.4배(11.0~12.9)**, Logger를 켜면 약 10.8배다(§31.7, 구현해 잰 값이 아니다).
- 실스택 완주, truth 바이트 동일, 기존 P5·P6 도구 회귀는 통과했다. lockstep 입력 지연 경고가 재발했다(D-33, 낮음, 재현성 영향은 관찰되지 않음).

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-127 | Core·Agent·Datalink 실제 프로세스 완주 (8구성, 각 3회) | 통과 |
| TC-QA-128 | 일괄 키 규칙: 프레임당 1건, 항목 수, 옛 기체별 키 0건 | 통과 |
| TC-QA-129 | 같은 시드 lockstep의 truth·항법·제어 바이트 동일 | 통과 |
| TC-QA-130 | P5 도구 회귀 | 통과 |
| TC-QA-131 | P6 도구 회귀 | 통과 |
| TC-QA-132 | lockstep `late_onboard` 경고 0건 (TC-QA-109 기준) | **미통과** (D-33) |
| TC-QA-133 | 3-DoF 100대 배속 | 측정 (§31.4) |
| TC-QA-134 | 단계별·프레임 분해 전후 비교 | 측정 (§31.5) |
| TC-QA-135 | 프레임당 메시지·CPU 전후 비교 | 측정 (§31.6) |
| TC-QA-136 | FA C++ 이관 뒤 배속 재추정, §29 추정 검증 | 추정 (§31.7) |

### 31.2 도구 변경

| 도구 | 변경 |
|---|---|
| `qa/batch_e2e.py` (신규) | 실스택 완주·일괄 키·프레임별 바이트 비교·비행 표본 |
| `qa/p5_e2e.py` | `--trace-io`의 제어 기록을 `onboard_batch/ControlBatch/*`에서 항목별로 푼다. `qa019_diff` 입력 형식은 그대로다 |
| `qa/gw_plan.py` | onboard 관찰에 `onboard_batch/**`를 더해 항목 수로 센다 |
| `qa/perf_agent.py` | 일괄 키 분류, `_publish_controls`·`_on_nav_batch` 계측 |
| `qa/perf_p1.py` | 프레임 끊김 집계, Datalink `--state-period 0` 구성(`*_nols`) |

`gw_ext_client`, `gw_fcs`, `gw_integ`, `gw_vi`는 메시지 이름만 쓰고 `los_check`, `strike_cases`는 남아 있는 onboard 키만 쓴다. `perf_p1`은 집계가 일괄 키를 그대로 통과한다. 이들은 고치지 않았다.

### 31.3 TC-QA-127~132 실스택과 회귀

`uv run --with psutil python qa/batch_e2e.py --out qa/out/batch/det --runs 3`. 구성마다 3회다.

| 구성 | 프레임 | 기체 / Agent | 벽시계 s | 프레임 누락 | NavigationBatch | ControlBatch |
|---|---|---|---|---|---|---|
| 3-DoF 100대 waypoint | 3,000 | 100 / 1 | 6.7~7.1 | 0 | 프레임당 1건, 100항목 | 프레임당 1건, 100항목 |
| 같음, Agent 2분할 | 3,000 | 100 / 2 | 6.2~16.3 | 0 | 같음 | 참여자당 1건, 50항목 |
| 같음, Agent 4분할 | 2,000 | 100 / 4 | 19.1~21.6 | 0 | 같음 | 참여자당 1건, 25항목 |
| 3-DoF 100대 flocking | 1,500 | 100 / 1 | 50.6~101.7 | 0 | 같음 | 프레임당 1건, 100항목 |
| `qa_s2_swarm20` | 3,000 | 20 / 1 | 3.5~3.6 | 0 | 20항목 | 20항목 |
| `qa_s3_link` | 3,000 | 13 / 1 | 3.8~4.3 | 0 | 13항목 | 13항목 |
| `qa_p5_near` | 3,000 | 5 / 1 | 5.1~5.3 | 0 | 5항목 | 5항목 |
| `qa_s5_mixed` | 2,000 | 16 / 1 | 3.4~3.5 | 0 | 16항목 | 16항목 |

- 전 구성 STOPPED로 끝났고 프로세스 이상 종료 0, 옛 `onboard/*/NavigationReport`·`ControlOutput` 0건, 항목에 빠진 기체 없음이다.
- 3회 모두 프레임별 `truth/state`, `NavigationBatch`, `ControlBatch`가 바이트 동일하고 `truth/event/**`의 순서와 내용이 같다(DEC-005/039). Agent를 나눠도 같다.
- 비행 표본: 3-DoF 100대 waypoint는 프레임 0→3000에 전 기체가 1,200 m(20 m/s × 60 s) 이동하고 전원 생존이다. 이 부하 시나리오의 waypoint는 경로 작업이 없어 직진이다(§29와 같은 구성).

회귀는 `qa/out/reg23`에 있다. "같다"는 일괄화 전 같은 도구의 결과(P2 재실행 `qa/out/p2/rerun`, `qa/out/p2/cut_d32`)와 비교한 것이다.

| 도구 | 구성 | 결과 |
|---|---|---|
| `p5_e2e` lockstep | `qa_p5_near`, 고장 주입 | 통과. 탐지 최소 거리, 유도 객체 궤적, Strike 기록이 일괄화 전과 같다 |
| `p5_e2e` realtime | 같은 구성 | 통과. overruns 2, 벽시계 조건이라 프레임 번호는 ±2 차이 |
| `p5_e2e` range lockstep | `qa_p5_range` 32,000 프레임 | 통과. 탐지·GCS 활동 수신이 일괄화 전과 같다 |
| `p5_e2e` link cut | uav-004, 9,000 프레임 | 통과. 끝 프레임(벽시계 조건) 차이 외 정상 |
| `jam_late`, `dl_restart_jam` | | 통과, 로그 이상 없음 |
| `qa019_batch` + `qa019_summary` | `base` 14,000 프레임 3회, `--trace-io` | 통과. 3회 궤적·MA 입력·LinkOutcome·이벤트 동일, 지연 0, stale 0 |
| `strike_burst`, `strike_cases --case cases` | 0 Hz, 10 Hz | 통과. 도달 프레임 361·362·441 (§20과 같음) |
| `p2_lostlink` cut, det | 3회 | 통과. cut 19대 중 uav-016 Heartbeat 집계 1건 외 같음. det 5변형 재현 동일 |
| `run_qa` | 003, 018, 024 | 통과 |
| `gw_plan` | r1, order-trial lockstep | 통과. XSD 실패 0, 외부 오류 0, 프레임 누락 0 |
| `gw_plan --lockstep-det` | noloss, loss, fault_noloss, payload 3회 | 통과. LinkOutcome·GCS 수신·궤적 동일 |
| `gw_integ` | realtime 시간표 | 통과. XSD 실패 0, 로그 이상 없음 |

**TC-QA-132.** `p2_lostlink --case det`(release, 15회) 중 5회의 Agent 로그에 `onboard <메시지> frame N arrived after tick N+지연`이 나왔다.

| 변형 | 회 | 첫 건 |
|---|---|---|
| `noloss_cut_jam` | 1/3 | SystemStatus frame 2250 |
| `heavy` | 1/3 | SystemStatus frame 1750 |
| `p5_near` | 3/3 | SensorActivity, Detection |
| `loss_cut`, `s3_link` | 0/3 | |

- 일괄화 전 같은 도구(§30, 5변형 × 5회)는 0건이었고 §28 TC-QA-109의 기준도 0건이다. 그 밖의 debug lockstep 실행(`p5_e2e`, `gw_plan --lockstep-det`)과 `qa/batch_e2e.py`, 성능 측정에서는 나오지 않았다.
- 이 15회의 비교(LinkOutcome, GCS 수신, FCS, 궤적)는 전부 동일하다. 경고는 첫 건만 나오고 건수는 외부로 나오지 않는다.

### 31.4 TC-QA-133 — 배속

3회 중앙값(최소~최대)이다.

| 구성 | 기본 스케줄링 | P 고정 |
|---|---|---|
| waypoint, Logger 끔 | 10.21 (10.16~10.44) | 9.87 (9.03~10.44) |
| waypoint, 긴 창 7,500 프레임 | 10.26 (10.26~10.31) | 10.25 (10.18~10.30) |
| waypoint, Logger 켬 | 9.05 (8.68~9.09) | 미측정 |
| MA=hold | 10.27 (10.11~10.54) | 10.24 (8.65~10.55) |
| flocking (참고) | 0.41 (0.33~0.58) | 0.52 (0.47~0.56) |
| Agent 2분할 waypoint | 12.39 (12.16~12.41) | 12.65 (12.42~12.88), 2회 |
| Agent 4분할 waypoint | 11.28 (11.05~11.32) | 12.03 (11.39~12.67), 2회 |
| Agent 8분할 | | 측정 불가 (D-31 그대로, 시작 시도 2회 모두 정지) |

Agent 분할이 이득을 보는 폭은 §29(2.45·2.76배)보다 작은 비율이지만 절대 배속으로는 FA C++ 추정과 같은 수준이다. 2분할이 4분할보다 빠르다.

### 31.5 TC-QA-134 — 분해

비용 사다리(3-DoF, P 고정, 3회 중앙값)다. §29의 분해와 같은 구성이다.

| 구성 | §29 배속 / ms | 이번 배속 (범위) / ms | 직전 대비 |
|---|---|---|---|
| waypoint 전체 | 1.69 / 11.8 | 9.87 (9.03~10.44) / 2.03 | |
| MA=hold | 1.70 / 11.8 | 10.24 (8.65~10.55) / 1.95 | MA 약 0.08 ms |
| hold + FA 없음 (항법 수신) | 3.45, 3.76 / 5.5 | 13.20 (11.68~13.80) / 1.51 | FA·제어 발행 6.3 → **0.44 ms** |
| 기체를 맡지 않는 Agent | 20.1, 19.6 / 1.0 | 29.42 (25.46~30.32) / 0.68 | 항법 수신 등 4.5 → **0.83 ms** |
| Agent 없음 | 25.7, 25.5 / 0.78 | 31.02 (26.03~35.24) / 0.65 | Agent 프로세스 0.2 → 0.03 ms |

"FA 없음"은 이제 빈 ControlBatch 1건을 낸다(§29는 ControlOutput 0건). FA·제어 발행을 뺀 경우의 Agent 입력은 항법 배치 1건과 나머지 약 6건이다.

프레임 구간(3-DoF, P 고정, timers 계측, 평균(p50) ms)이다.

| 구간 | §29 waypoint | 이번 waypoint | §29 flocking | 이번 flocking |
|---|---|---|---|---|
| 프레임 전체 | 11.4 (9.3) | 1.98 (1.58) | 49.6 (48.0) | 46.0 (45.0) |
| 틱 → Agent FrameDone | 9.8 (7.2) | 1.16 (1.25) | 47.5 (45.8) | 45.4 (44.4) |
| 틱 → Datalink FrameDone | 1.7 (0.09) | 0.19 (0.10) | 21.4 (20.7) | 22.8 (21.8) |
| 마지막 FrameDone → 다음 틱 | 1.5 (1.9) | 0.66 (0.33) | 2.1 (2.0) | 0.56 (0.39) |
| Agent가 마지막인 프레임 | 98% | 96.5% | 100% | 99.8% |

Agent의 프레임당 시간이다(ms, 같은 계측).

| 항목 | §29 waypoint | 이번 waypoint | §29 flocking | 이번 flocking |
|---|---|---|---|---|
| 틱 처리(`_process_tick`) | 5.86 | 1.21 | 36.2 | 35.8 |
| ├ MA | 0.09 | 0.14 | 29.2 | 33.5 |
| ├ FA `step` 100회 | 1.26 | 0.41 | 1.43 | 0.56 |
| ├ 제어 발행 (Zenoh put) | 3.41 (100회) | 0.08 (1회) | 3.67 | 0.29 |
| ├ activity·begin_frame·param | 0.43 | 0.27 | 1.69 | 1.68 |
| 입력 해석·분배 (주 스레드) | 0.57 | 0.15 | 5.07 | 4.5 |
| 버스 콜백 (Zenoh 스레드) | 1.58 | 0.08 | 8.44 | 6.9 |
| `queue.get` | 4.49 | 0.58 | 5.78 | 3.4 |

- FA `step` 코드는 일괄화 전과 같은데(5ccfe81 대비 `fa.py` 변경 없음) 평균이 12.6 µs에서 4.1 µs로 줄었다. Zenoh put과 콜백 스레드가 FA 사이에 끼어들던 비용이 사라진 효과로 본다.
- 마지막 FrameDone 뒤 Core 구간도 p50 1.9에서 0.33 ms로 줄었다. Core의 기체별 항법 발행 100건이 1건이 된 효과다.
- 프레임 시간의 약 4분의 1은 드문 긴 프레임이다. waypoint는 1,250 프레임 중 10 ms 이상이 28~32개이고 합이 프레임당 0.46~0.48 ms다(평균 1.97, p50 1.52 ms). Agent 없는 구성에도 23~24개 있다(0.26~0.29 ms). 약 50 프레임(모의 1 s)마다 하나다(O-38).

| Datalink `--state-period 0` (link/state 끔) | 기본 스케줄링 | P 고정 |
|---|---|---|
| waypoint | 11.32 (11.22~11.36), 1.77 ms | 11.21 (10.98~11.23), 1.78 ms |
| hold + FA 없음 | | 15.96 (15.95~16.04), 1.25 ms |
| 10 ms 이상 프레임 | 28~32 → 11~14 | |

### 31.6 TC-QA-135 — 메시지와 CPU

| 프레임당 (waypoint) | §29 | 이번 |
|---|---|---|
| 항법 | `NavigationReport` 100건 | `NavigationBatch` 1건 8.8 KB |
| 제어 | `ControlOutput` 99건 | `ControlBatch` 1건 3.5 KB |
| `link/state` | 91건 | 94건 (5.4 KB) |
| 합계 | 314건, 41 KB | 125건, 46 KB |
| Agent 입력 | 204건 | 약 7건 |
| Agent 출력 | 약 105건 | 약 5건 + `sim/param` |

flocking의 프레임당 합계는 2,135건, 347 KB다(§29 2,330건, 339 KB). 대부분 `PeerStatus` 980건과 `link/outcome` 1,003건이다. flocking의 병목은 이번 변경의 대상이 아니다.

| 프로세스 CPU (P 고정, %) | §29 waypoint | 이번 waypoint | §29 flocking | 이번 flocking |
|---|---|---|---|---|
| Agent | 158 | 90 | 181 | 204 |
| Agent 상위 스레드 | 69, 28, 17, 12 | 67, 8, 6, 1 | 77, 34, 29, 8 | 75, 53, 43, 2 |
| Core | 85 | 31 | 20 | 2.4 |
| Datalink | 7 | 36 | 60 | 67 |

배속이 6배 올라 Datalink의 코어 점유가 늘었다. GIL을 쥐는 Python 구간의 합은 약 1.44 ms로 프레임 1.99 ms의 72%다(§29 waypoint 70%).

### 31.7 TC-QA-136 — FA C++ 이관 추정

구현 없이 사다리에서 낸 값이다. "hold + FA 없음" 단(P 고정 1.51 ms, 기본 스케줄링 3회 1.46~1.55 ms)에 FA를 C++로 옮겼을 때 다시 생기는 비용을 더했다. 더한 값은 C++ FA 약 0.05 ms, 3.5 KB 제어 배치 put 증가 0.02 ms, Core의 제어 해석 약 0.03 ms다. 이 셋은 잰 값이 아니라 어림값이다.

| 조합 | 프레임 ms | 예상 배속 |
|---|---|---|
| FA C++ (기본 스케줄링) | 약 1.58 | **약 12.6 (12.1~12.8)** |
| FA C++ (P 고정) | 약 1.6 | **약 12.4 (11.0~12.9)** |
| FA C++ + Logger 켬 (기본) | 약 1.85 | 약 10.8 |
| FA C++ + link/state 끔 (P 고정) | 약 1.35 | 약 14.8 |

- FA·제어 경로가 차지하는 부분은 이제 프레임 1.95 ms 중 0.44 ms(사다리)~0.61 ms(timers)다. 나머지는 Core·Datalink 0.65 ms, Agent의 틱 관리와 항법 분배·활동 보고 약 0.8 ms다. FA C++의 이득은 약 1.25배에서 멈춘다.
- OPN-068의 A(Core 안)와 B(Agent 네이티브 확장)의 차이는 배속으로 약 1배 이내로 본다. A는 Agent의 제어 발행과 Core의 제어 해석이 없어 약 0.1 ms 빠르지만, MA의 비행 명령을 Core로 넘기는 새 경로의 비용을 재지 못했다. 사다리의 FA 없음 단의 실행 간 편차(11.7~13.8배)와 겹치므로 배속만으로는 가르지 못한다.
- flocking은 FA 비중이 프레임의 1%라 FA C++로 나아지지 않는다.

§29 추정의 검증이다.

| §29 추정 | 실측·재추정 | 판단 |
|---|---|---|
| 일괄화만 5.4배 (P 고정) | 9.87배 (9.03~10.44) | **빗나감, 1.8배 과소.** 절감을 8 ms로 봤는데 실제는 9.8 ms다. FA `step` 단축(0.85 ms)과 Core 구간 단축(p50 1.6 ms)을 넣지 않았다 |
| 일괄화 + FA C++ 약 11배 (8~13, P 고정) | 약 12.4배 (11.0~12.9) | 범위 안이다. 다만 일괄화가 10배를 다 냈고 FA C++ 몫은 §29가 본 2배가 아니라 1.25배다 |
| 기본 스케줄링 6~8배 | 약 12.6배 | **빗나감.** P 고정 대비 1.6배 차이는 일괄화 뒤 사라졌다(10.21 대 9.87배). 스레드가 줄어 E 코어 영향이 사라진 것으로 본다 |
| flocking 일괄화 0.5배 (P 고정) | 0.52 (0.47~0.56) | 맞음 |
| FA C++만 3.5배 | 재지 않음 | 일괄화가 먼저 들어가 무의미해졌다 |

### 31.8 결함

| # | 상태 | 심각도 | 내용 |
|---|---|---|---|
| D-33 | 신규 | 낮음 | 일괄화 뒤 lockstep에서 `late_onboard` 경고가 재발한다 |

재현: `uv run --with psutil python qa/p2_lostlink.py --case det --out qa/out/reg23/p2_det --runs 3` 뒤 각 `run*/agent.log`에서 `arrived after tick`을 찾는다. 처리할 틱이 이미 지난 입력은 다음 틱에 처리되므로 원리적으로 실행 간 차이가 생길 수 있다. 이번 15회 비교에서는 차이가 없었다. 원인은 확인하지 않았다. Agent가 빨라져 여유가 줄었거나 메시지별 구독으로 콜백 경로가 바뀐 영향을 후보로 본다.

D-31은 그대로다(8분할 시작 정지).

### 31.9 관찰

- O-38: 약 50 프레임(모의 1 s)마다 10 ms 이상 프레임이 생겨 waypoint 프레임 시간의 약 4분의 1을 쓴다. Datalink가 1 Hz로 전 쌍 `link/state` 약 4,700건을 한 프레임에 내는 것이 일부다(끄면 10 ms 이상 프레임이 약 30개에서 약 12개로 줄고 약 1.1배 빨라진다). 나머지는 확인하지 않았다. 후보는 같은 주기의 `SystemStatus` 100건이다.
- O-39: 프레임 예산 2 ms에 대한 여유가 작다. Logger를 켜면 9.05배로 목표 아래다. REQ-PRF-002의 "10배"를 Logger 포함으로 볼지가 판정에 직접 영향을 준다.

### 31.10 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| FA C++ 배속 실측 | 구현이 없어 추정만 했다 |
| A·B 안의 비용 차이 | 미구현. MA→FA 새 경로 비용을 모른다 |
| 경로 작업이 있는 비행의 FA 비용 | 부하 시나리오가 직진이다(§29와 같은 구성) |
| Logger 켬 + P 고정, Logger 켬 + Agent 분할 | 범위에서 뺐다 |
| 재실행하지 않은 도구 | `los_check`, `fov_launch`, `gw_fcs`, `strike_cases --case ridge`, realtime `strike_burst` |
| D-33 건수와 원인 | 경고가 첫 건만 나온다. 제품 코드에 손대지 않았다 |
| 6-DoF, 다른 PC | 범위 밖이다 |
## 32. 24차 측정: Logger 켬 10배 충족 수단 (2026-11-13)

DEC-082의 판정 조건(3-DoF 100대 waypoint, lockstep 최대 배속, Logger 켬 ≥10배)을 만족할 구성을 찾으려고 Logger 켬 구성과 Agent 분할을 측정했다. 기준은 wp0-contracts 178e34f(계약 0.18.0, DEC-083, IMP-AGT-041 Agent 구독 `ordered`)를 병합한 코드다. C++는 §31과 같아 다시 빌드하지 않았다. 창은 §31과 같다(frame 250부터 1,250 프레임, 이하 "짧은 창"). 긴 창은 7,500 프레임이다. 제품 코드는 고치지 않았다.

측정 도중 사용자 결정 DEC-084(P1 판정은 Agent 1개, `link/state` 분산 발행)가 나와 분할 구성의 긴 창 재측정은 범위에서 뺐다. 분산 뒤 판정 측정은 25차(§33)다.

### 32.1 결론

- **Logger 켬 ≥10배를 만족하는 구성은 없다.** 가장 빠른 것은 긴 창의 Agent 2분할·4분할 P 고정 9.8배(2.04 ms)다. 판정 구성인 Agent 1개는 짧은 창 7.61배(2.63 ms), 긴 창 8.74배(2.29 ms)다.
- **Logger 비용은 프레임당 약 0.30~0.39 ms다**(같은 회차 짝 비교, 짧은 창). §31의 약 0.25 ms보다 크다. 대부분이 1 Hz `link/state` 몰림(O-38)에 붙어 있다. `link/state`를 끄면 Logger 비용이 0.0~0.14 ms로 줄고, 2분할·4분할은 Logger를 켜도 11.7~12.8배다(원인 분리용, 판정 후보가 아니다).
- **Agent 1개는 `link/state`를 꺼도 10배에 못 미친다.** Logger 켬 + `link/state` 끔은 짧은 창 8.83배(2.27 ms), 긴 창 9.23배(2.17 ms)다. 분산이 몰림 비용을 모두 없앤다 해도 Agent 1개는 약 0.17~0.27 ms를 더 줄여야 한다(§32.6).
- 같은 구성을 시간대만 달리해 재면 긴 창도 17% 차이가 났다(O-40). 2 ms 예산에 대한 여유가 이보다 작으므로 판정은 같은 회차 짝 비교와 여러 묶음으로 봐야 한다.
- TC-QA-132(D-33 경고 0건)는 계약 0.18.0 뒤 다시 판정해 통과했다. Agent 2분할은 시작 정지 0건, Logger 켬 재현성 바이트 동일이다.

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-132 | lockstep `late_onboard` 경고 0건 (재판정, DEC-083) | **통과** (16회 0건) |
| TC-QA-137 | Logger 켬 배속: Agent 1·2·4개, 기본·P 고정, 짧은·긴 창 | 측정 (§32.3) |
| TC-QA-138 | Logger 켬 + `--state-period 0` (원인 분리) | 측정 (§32.3) |
| TC-QA-139 | Logger 비용 내역: 장벽 참여, 구독 키별, 디스크, 긴 프레임 | 측정 (§32.4) |
| TC-QA-140 | Agent 2분할 시작 안정성 (D-31 확인) | 통과 |
| TC-QA-141 | Agent 2분할 + Logger 켬 truth·항법·제어 바이트 동일 | 통과 |
| TC-QA-142 | `p2_lostlink` 도구 결함 2건 수정과 501 재현 시도 | 통과 (수정), 재현 안 됨 |

### 32.2 도구 변경

| 도구 | 변경 |
|---|---|
| `qa/perf_p1.py` | Logger 켬·분할·`--state-period 0` 구성, Logger `--key`·`NUL` 기록·`--stats`, 긴 프레임 위상(프레임 % 50)과 구간 집계, 포트 순환을 `--base-port` 기준으로 |
| `qa/batch_e2e.py` | 2분할 시작 안정성(`d3w_a2_st`)·Logger 켬 재현성(`d3w_a2_log`) 사례, `--start-wait` |
| `qa/perf_agent.py`, `qa/gw_wrap.py` | 가짜 버스 `subscribe`가 계약 0.18.0 `ordered`를 받아 넘긴다 |
| `qa/p2_lostlink.py` | 관측기 닫기를 `finally`로 옮겼다(예외 때 Zenoh 세션이 남아 하네스가 끝나지 않던 문제). `--wall-limit`(기본 3,600 s) |
| `qa/gw_plan.py` | `wait_paused`: 일시정지·StepFrames 뒤 정지 프레임을 Core `sim/ctrl/status`(PAUSED 동안 1 s마다)의 frame으로 정한다. `inject_at_frames`와 `p2_lostlink.inject`가 쓴다 |

### 32.3 TC-QA-137·138 — 배속

짧은 창, 3회 중앙값(괄호는 범위). 20:13~20:25에 다른 세션 프로세스 없이 쟀다.

| Agent | Logger | `link/state` | 기본 스케줄링 | P 고정 |
|---|---|---|---|---|
| 1 | 끔 | 켬 | 8.85배 (8.85~9.82), 2.26 ms | 8.87배 (8.82~10.01), 2.25 ms |
| 1 | **켬** | 켬 | **7.61배** (7.52~8.83), 2.63 ms | **7.79배** (7.74~8.89), 2.57 ms |
| 1 | 켬 | 끔 (원인 분리) | 8.83배 (8.69~10.35), 2.27 ms | 9.41배 (8.83~10.11), 2.12 ms |
| 2 | 끔 | 켬 | 10.03배 (9.85~12.12), 1.99 ms | 10.47배 (10.45~11.78), 1.91 ms |
| 2 | **켬** | 켬 | **8.44배** (8.16~10.00), 2.37 ms | **8.80배** (8.69~9.94), 2.27 ms |
| 2 | 켬 | 끔 (원인 분리) | 11.66배 (10.24~12.32), 1.72 ms | 12.52배 (10.81~12.66), 1.60 ms |
| 4 | 끔 | 켬 | 9.88배 (9.76~10.44), 2.02 ms | 10.44배 (10.27~11.82), 1.92 ms |
| 4 | **켬** | 켬 | **8.20배** (8.14~9.18), 2.44 ms | **8.90배** (8.67~9.96), 2.25 ms |
| 4 | 켬 | 끔 (원인 분리) | 10.93배 (10.19~11.85), 1.83 ms | 12.83배 (11.62~12.86), 1.56 ms |

긴 창(7,500 프레임), Logger 켬, 3회 중앙값. 20:25~20:32에 다른 세션 프로세스 없이 쟀다.

| Agent | 기본 스케줄링 | P 고정 |
|---|---|---|
| 1 | 8.74배 (8.70~8.81), 2.29 ms | 8.78배 (8.72~8.87), 2.28 ms |
| 2 | 9.76배 (9.72~9.78), 2.05 ms | 9.80배 (9.78~9.86), 2.04 ms |
| 4 | 9.19배 (9.18~9.40), 2.18 ms | 9.81배 (9.69~9.97), 2.04 ms |

Agent 1개 긴 창 기준값(21:48~21:53, 다른 세션 프로세스 없음, 3회 중앙값): Logger 끔 8.37배(6.65~8.81), Logger 켬 7.21배(7.20~7.59), Logger 끔 + `link/state` 끔 9.58배(9.05~10.16), Logger 켬 + `link/state` 끔 9.23배(8.36~9.49). 같은 Logger 켬 긴 창이 20:30에는 8.74배였다(O-40).

- 계약 0.18.0(`ordered`) 뒤 Agent 1개 Logger 끔은 2.26 ms다. §31의 1.96 ms보다 느리다. WP3가 잰 2.09 → 2.26 ms(+7%)와 맞는다.
- P 고정 이득은 분할하면 다시 보인다(4분할 Logger 켬 8.20 → 8.90배). Agent 1개에서는 편차 안이다.
- 짧은 창은 회차 사이 편차가 크다. 구성을 번갈아 돌렸는데 세 번째 회차가 대부분 구성에서 10~20% 빨랐다. 3회를 더 잰 6회 중앙값도 Agent 1개 Logger 켬 7.56배, Logger 끔 8.85배로 같았다. 추가 3회(21:09~21:27)는 다른 세션 감시 없이 쟀다.
- 21:27~21:45의 긴 창 보충 측정(분할 Logger 끔 기준값, Agent 1개 `link/state` 끔)은 다른 세션 측정과 겹쳐 쓰지 않았다(겹친 회차 기록 `qa/out/perf_d/foreign2.txt`, `foreign3.txt`).

### 32.4 TC-QA-139 — Logger 비용 내역

**장벽 참여.** Logger는 lockstep 장벽에 들어가지 않는다. 시나리오 `run.participants`는 `datalink-0`과 Agent뿐이고, Core는 `sim/clock/done/<참여자>`만 기다린다. Logger에는 FrameDone 발행이 없다. 수신 콜백은 대기열에 복사만 하고 MCAP 쓰기는 별도 스레드다. 대기열 최대는 약 450~750건, 버린 메시지는 전 실행 0건이다.

**비용의 자리.** Logger는 장벽을 막지 않지만, 발행자가 Zenoh로 Logger에 한 벌 더 보내는 일과 Logger 프로세스의 CPU(Agent 1개 64%, 분할 86~100%)가 프레임 시간에 더해진다. Logger를 켜면 Datalink CPU가 36%에서 55%로 오른다.

같은 회차 짝 비교(Logger 켬 − Logger 끔, ms/프레임, 짧은 창 3회 중앙값):

| Agent | 기본 | P 고정 | `link/state` 끔일 때 (Logger 켬 + 끔 − Logger 끔 + 켬) |
|---|---|---|---|
| 1 | +0.37 | +0.30 | +0.00 / −0.02 |
| 2 | +0.35 | +0.36 | −0.04 / −0.12 |
| 4 | +0.39 | +0.33 | −0.09 / −0.20 |

긴 창 Agent 1개 짝 비교(21:48 묶음, 이상값 r0 제외): Logger 비용 +0.25~0.50 ms, `link/state` 끔 효과 −0.30 ms, `link/state` 끔 상태의 Logger 비용 +0.08~0.18 ms.

**구독 키별**(Agent 1개, 짧은 창 5,000 프레임, 5회, 같은 회차 짝 비교 중앙값):

| Logger 구독 | 비용 ms |
|---|---|
| 연결만 (`qa_none/**`) | +0.04 |
| `truth/**` | −0.01 |
| `onboard/**` | +0.02 |
| `swarm/**` | +0.02 |
| `sim/**` | +0.05 |
| `onboard_batch/**` | +0.09 |
| `link/**` | **+0.16** |
| 전체 `**` | +0.31 |
| 전체, 기록 파일 대신 `NUL` | +0.28 |

- 지배적인 구독은 `link/**`다. `NUL`에 써도 비용이 같으므로 디스크 쓰기는 원인이 아니다.
- 키별 합(연결 비용을 한 번만 셈)은 약 0.35 ms로 전체와 비슷하다.

**긴 프레임과 O-38**(Agent 1개, 짧은 창, 3회).

| 구성 | 5 ms 넘는 프레임 | 10 ms 넘는 | 25 ms 넘는 | 5 ms 넘는 프레임 몫 ms/프레임 | 나머지 프레임 평균 ms |
|---|---|---|---|---|---|
| Logger 끔 | 31~33 | 28~30 | 3 | 0.47~0.48 | 1.60 |
| Logger 켬 | 34~37 | 31~32 | 10~14 | 0.67~0.73 | 1.63~1.67 |
| Logger 켬 + `link/state` 끔 | 31~32 | 9~18 | 3~6 | 0.38~0.44 | 1.55~1.61 |
| 2분할, Logger 끔 | 34~38 | 32~34 | 5~7 | 0.54~0.60 | 1.17~1.20 |
| 2분할, Logger 켬 | 31~35 | 27~29 | 11~17 | 0.79~0.80 | 1.27~1.31 |

- 긴 프레임 대부분(23~25개)이 프레임 % 50 = 0, 곧 모의 1 s 격자에 있다. O-38과 같은 자리다.
- Logger 비용 약 0.3 ms 가운데 약 0.2 ms가 이 1 Hz 긴 프레임에서 늘었다(25 ms 넘는 프레임 3개 → 10~14개). 나머지 프레임은 0.03~0.10 ms 늘었다.
- 구간 분해는 이 속도에서 관측 지터가 커서(음수 평균이 나온다) 긴 프레임 안의 구간별 몫은 정하지 못했다.

### 32.5 Agent 2분할 운용 제약 (TC-QA-140·141)

| 항목 | 결과 |
|---|---|
| 재현성 | §31.3에서 Logger 끔 바이트 동일. 이번에 Logger 켬 2분할 3,000 프레임 3회 truth·NavigationBatch·ControlBatch 바이트 동일, 이벤트 순서 동일 |
| 시작 안정성 (D-31) | `qa/batch_e2e.py`(관측기 대리 준비 신호 없음) 300 프레임: Agent 뒤 Core 시작 간격 기본(5 s) 20회, 0 s 10회, 1 s 10회 모두 완주, 정지 0건. D-31은 2분할에서 나오지 않았다. 4회는 관측기가 첫 1~11 프레임을 놓쳤고 공통 프레임 차이는 0건이다(도구 쪽) |
| 분할 지정 | 자동 분할은 없다. Agent마다 `--participant agent-N --entities <쉼표 목록>`(여러 번 가능)을 주고, 같은 이름들을 시나리오 `run.participants`(또는 Core `--participant`)에 넣는다. 빠진 기체는 아무 Agent도 맡지 않는다 |
| 같은 기체 중복 | Core 제어 일괄은 참여자 이름 순, 같은 기체를 둘이 보내면 이름이 뒤인 쪽이 이긴다(IMP-CORE-030). 도착 순서와 무관하다 |
| 그룹 MA | 일괄 MA(`on_step_batch`)와 flocking·formation 그룹은 Agent별로 나뉜다. 한 그룹이 두 Agent에 걸치면 그룹이 쪼개진다. 그룹 단위로 나눠야 한다 |
| 실행 도구 | `scripts/run_p0_demo.py`는 `agent-0` 하나만 띄운다. 분할 실행은 QA 도구(`qa/perf_p1.py`, `qa/batch_e2e.py`)에만 있다 |

DEC-084로 P1 판정은 Agent 1개로 정해져 2분할은 판정 구성이 아니다.

### 32.6 TC-QA-132 재판정과 도구 결함 (TC-QA-142)

**TC-QA-132.** `uv run python qa/p2_lostlink.py --case det --runs 3`, 5변형 × 3회 + rate 2 1회, 16회. `arrived after tick` 경고 0건, 변형마다 truth·링크 결과·FlightCommandStatus 바이트 동일. CPU 부하(바쁜 루프 12개) 아래 `loss_cut`·`noloss_cut_jam` 각 3회 + rate 2 1회를 고치기 전·뒤 도구로 한 번씩 더 돌려 14회 모두 0건이었다. D-33은 해결로 본다(IMP-API-022, IMP-AGT-041).

**도구 결함 (WP3 발견).**
- (a) `run_ls`·`run_timeline`·`reg_one`이 예외 때 `ob.close()`를 건너뛰어 관측 Zenoh 세션이 남고 하네스 Python이 끝나지 않았다. 세 곳 모두 `finally`로 옮겼고 `--wall-limit`(기본 3,600 s, 넘으면 스택을 내리고 끝냄)을 더했다. 수정 뒤 실행 23회 모두 정상 종료했다.
- (b) `loss_cut` 2회차 `프레임 불일치 501 != 500`. 정지 프레임을 "0.6 s 동안 틱이 더 오지 않음"으로 정했다. 일시정지나 StepFrames 직후 마지막 틱 전달이 부하로 0.6 s 넘게 늦으면 한 프레임 덜 센 값을 정지 프레임으로 본다. 다음 StepFrames는 Core의 실제 정지 프레임에서 그만큼 더 가므로 한 프레임 넘친다. 첫 주입(500)에서 놓치면 다음 대기의 판정에서 드러난다. Core는 PAUSED 동안 1 s마다 `sim/ctrl/status`에 마지막 틱 번호를 내므로 그 값으로 정하도록 고쳤다(`gw_plan.wait_paused`). 넘치면 "프레임 넘침"으로 바로 실패한다.
- (b)는 재현되지 않았다. 고치기 전 도구를 부하 아래 6회 돌려 주입 프레임이 모두 정확했다. 원인은 코드 읽기로 정한 것이다.

### 32.7 판정에 남은 거리 (DEC-084 전, Agent 1개 Logger 켬)

목표 2.00 ms/프레임(10배)에 대해:

| 창 | 지금 | 줄여야 할 양 | `link/state` 몰림을 다 없앤다면 (끔 값) | 그 뒤 남는 양 |
|---|---|---|---|---|
| 짧은 창 | 2.63 ms | 0.63 ms | 2.27 ms | 0.27 ms |
| 긴 창 (20:30 묶음) | 2.29 ms | 0.29 ms | — | — |
| 긴 창 (21:48 묶음) | 2.77 ms | 0.77 ms | 2.17 ms | 0.17 ms |

- `link/state` 분산(DEC-084)은 총 발행량을 줄이지 않는다. 그래서 분산의 효과는 "끔" 값보다 작거나 같다. 분산 뒤에도 Agent 1개는 0.17~0.27 ms가 더 필요할 것으로 본다. 25차에서 잰다.
- 남은 몫의 후보: Agent(Python, CPU 90%) 쪽 프레임 처리, Logger의 `onboard_batch/**`·`sim/**` 수신(합 약 0.14 ms), 1 Hz `SystemStatus` 100건.

### 32.8 결함

새 결함은 없다. D-33은 해결로 본다(§32.6). D-31(8분할 시작 정지)은 2분할에서 나오지 않았고 8분할은 이번 범위가 아니다.

### 32.9 관찰

- O-40: 같은 구성·같은 코드를 다른 세션 없이 재도 시간대에 따라 배속이 크게 다르다. Agent 1개 Logger 켬 긴 창이 20:30에 8.74배(범위 1.3%), 21:48에 7.21배였다. 짧은 창은 회차 사이 10~20%다. 시스템 바쁨은 측정 밖에서 약 9%(백신 검사·데스크톱 앱)였다. 원인(열·전원 상태 등)은 확인하지 않았다. 2 ms 예산에 대한 여유(0~5%)가 이 편차보다 작다.
- O-41: Logger 비용은 Logger 프로세스가 아니라 발행 쪽에서 생긴다. 디스크 쓰기를 빼도(`NUL`) 같고, 1 Hz `link/state` 몰림 프레임이 가장 많이 늘어난다.

### 32.10 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 분할 구성의 긴 창 Logger 끔·`link/state` 끔 기준값 | 다른 세션 측정과 겹쳐 버렸고 DEC-084로 범위에서 뺐다 |
| Agent 1개 P 고정의 긴 창 Logger 끔 기준값 | 같은 이유 |
| 긴 프레임 안의 구간별 몫 | 관측 지터가 커서 정하지 못했다 |
| 501 != 500 재현 | 부하 6회에서 나오지 않았다 |
| 배속 편차(O-40)의 원인 | 범위 밖 |

## 33. 25차 측정: P1 판정 (Agent 1개 Logger 켬, link/state 분산) (2026-11-14)

DEC-082·084의 판정 구성(3-DoF 100대 waypoint, lockstep 최대 배속, Agent 1개, Logger 켬)을 측정했다. 기준은 wp0-contracts 9e22898(IMP-LNK-025 `link/state` 주기 안 분산 발행, 계약 0.19.0)을 병합한 코드(cc4b7f6)다. C++는 다시 빌드했고 ctest 73/73 통과다. 창은 §32와 같다(짧은 창: frame 250부터 1,250 프레임, 긴 창: 7,500 프레임). 짧은 창·긴 창을 각각 두 묶음(23:47~00:05)으로 나눠 묶음마다 3회씩 구성을 번갈아 쟀다. 측정 동안 다른 worktree의 시뮬레이터 프로세스는 0건이었다. 제품 코드는 고치지 않았다.

첫 측정(21:57~23:46)은 버린다. 다시 빌드할 때 `CMAKE_PREFIX_PATH`가 빠져 Zenoh 없이(메모리 버스) 빌드됐고, 모든 실행이 Core의 준비 대기에서 멈췄다(D-34). 기록은 `qa/out/perf_e_nozenoh_bad`에 남겼다.

### 33.1 결론

- **판정 구성은 10배에 못 미친다.** Agent 1개 Logger 켬은 긴 창 8.45배(2.37 ms, 6회 중앙값, 기본 스케줄링), P 고정 8.52배(2.35 ms)다. 짧은 창은 7.75배·8.03배다. 10배까지 약 0.35 ms가 모자란다.
- **같은 코드의 Logger 끔은 긴 창 9.84배(2.03 ms)·P 고정 9.85배다.** 거의 10배다. Logger 비용은 같은 회차 짝 비교로 약 0.3 ms(긴 창 중앙값 0.33 ms, 짧은 창 0.29 ms)로 24차(0.30~0.39 ms)와 같다.
- **`link/state` 분산은 몰림을 없앴지만 총비용은 줄이지 않았다.** 10 ms 이상 프레임은 Logger 켬에서 31~32개에서 16~21개로, 25 ms 이상은 10~14개에서 4~5개로 줄었다. 대신 5 ms 미만 보통 프레임의 평균이 1.63~1.67 ms에서 1.80~1.94 ms로 늘었다. 전체 프레임 시간은 같은 묶음 안에서 비교해야 하고(O-40), 짝 비교로 본 Logger 비용과 `link/state` 비용(§33.4)은 줄지 않았다.
- **판정 기준은 긴 창을 권한다.** 근거는 §33.6이다. 단 한 묶음으로 정하지 말고 시간대를 달리한 두 묶음 이상의 중앙값과 같은 회차 Logger 끔 짝 값을 같이 적어야 한다.
- lockstep 2회 truth·항법·제어는 Logger 끔·켬 모두 바이트 동일이다. D-33 경고(`arrived after tick`)는 15회에서 0건이다.

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-143 | P1 판정 배속: Agent 1개 Logger 켬, 기본·P 고정, 짧은·긴 창 (DEC-082·084) | **미달** (긴 창 8.45배·8.52배) |
| TC-QA-144 | 같은 코드 Logger 끔 기준값과 Logger 비용 짝 비교 | 측정 (끔 9.84배, 비용 약 0.3 ms) |
| TC-QA-145 | `link/state` 분산 효과: 10·25 ms 넘는 프레임, 프레임 분해 (24차 대비) | 측정 (§33.4) |
| TC-QA-146 | 분산 뒤 lockstep 2회 truth·항법·제어 바이트 동일 (Logger 끔·켬) | 통과 |
| TC-QA-147 | 분산 뒤 D-33 경고 0건 (`p2_lostlink --case det`) | 통과 (15회 0건) |

### 33.2 도구 변경

| 도구 | 변경 |
|---|---|
| `qa/batch_e2e.py` | `d3w_log` 사례(Agent 1개 Logger 켬 재현성, P1 판정 구성) |

`perf_p1.py`는 24차 구성(`d3_w`, `d3_w_P`, `d3_w_log`, `d3_w_log_P`, `d3_w_nols`, `d3_w_log_nols`, `d3_w_tl`, `d3_w_log_tl`, `d3_w_cnt`)을 그대로 썼다.

### 33.3 TC-QA-143·144 — 배속

배속(배), 괄호는 프레임 시간(ms). 묶음마다 3회 중앙값이다. "6회"는 두 묶음을 합친 중앙값이다.

| 구성 | 짧은 창 a | 짧은 창 b | 짧은 창 6회 | 긴 창 a | 긴 창 b | 긴 창 6회 |
|---|---|---|---|---|---|---|
| **Logger 켬 (판정)** | 8.49¹ | 7.58 | **7.75 (2.58)**¹ | 8.65 | 8.24 | **8.45 (2.37)** |
| **Logger 켬, P 고정 (판정)** | 8.68 | 7.22 | **8.03 (2.49)** | 8.48 | 8.80 | **8.52 (2.35)** |
| Logger 끔 | 9.08¹ | 8.69¹ | 8.69 (2.30)¹ | 9.41 | 10.56 | 9.84 (2.03) |
| Logger 끔, P 고정 | 9.68 | 8.82 | 9.22 (2.17) | 9.99 | 9.79 | 9.85 (2.03) |
| Logger 켬 + `--state-period 0` (참고) | 9.39¹ | — | — | — | — | — |
| Logger 끔 + `--state-period 0` (참고) | 9.95¹ | — | — | — | — | — |

¹ E 코어 배치 회차를 뺀 값(O-42). 짧은 창 30회 중 6회에서 Agent 주 스레드가 E 코어(논리 코어 16~31)에 놓여 3.0~4.2배로 떨어졌다. 모두 기본 스케줄링이고, P 고정과 긴 창에서는 0회였다.

- 24차 대비(같은 구성, 다른 시간대): 긴 창 Logger 켬 8.74·7.21배 → 8.65·8.24배, P 고정 8.78 → 8.48·8.80배. 긴 창 Logger 끔 8.37 → 9.84배. 짧은 창 Logger 켬 7.61 → 7.75배. Logger 끔은 올랐지만 Logger 켬은 묶음 편차(O-40) 안에서 같다.
- 회차 범위: 긴 창 Logger 켬 6.59~8.96배, P 고정 7.81~9.08배. 묶음 a의 기본 스케줄링 r2(6.59배)는 E 코어 표시가 없지만 같은 회차 Logger 끔도 9.41배라 짝 차이 0.91 ms로 가장 크다.
- Logger 큐 최대 351건, 버린 메시지 0건.

Logger 비용(같은 회차, 같은 스케줄링의 Logger 켬 − 끔, ms/프레임, E 코어 회차 제외):

| 창 | 기본 스케줄링 | P 고정 | 중앙값 |
|---|---|---|---|
| 짧은 창 a·b | 0.45, −0.13, 0.34 | 0.24, 0.23, 0.29, 0.68, 0.45, 0.26 | 0.29 |
| 긴 창 a·b | 0.36, −0.04, 0.91, 0.53, 0.02, 0.94 | 0.45, −0.04, 0.56, 0.26, 0.16, 0.30 | 0.33 |

24차 짧은 창 0.30~0.39 ms와 같은 수준이다. 분산은 Logger 비용을 줄이지 않았다.

### 33.4 TC-QA-145 — `link/state` 분산 효과 (짧은 창 시간선, 3회)

| 항목 | 24차 Logger 끔 | 25차 Logger 끔 | 24차 Logger 켬 | 25차 Logger 켬 |
|---|---|---|---|---|
| 배속 (3회 중앙값) | 9.80 (2.04 ms) | 8.85 (2.26 ms) | 8.65 (2.31 ms) | 8.21 (2.44 ms) |
| 10 ms 이상 프레임 | 28~30 | 15~26 | 31~32 | 16~21 |
| 25 ms 이상 프레임 | 3 | 3~4 | 10~14 | 4~5 |
| 10 ms 이상 프레임이 쓰는 시간 (ms/프레임) | 0.44~0.47 | 0.33~0.46 | 0.64~0.70 | 0.35~0.50 |
| 5 ms 이상 프레임 수 / 쓰는 시간 | 31~33 / 0.47 | 35~46 / 0.47~0.57 | 34~37 / 0.67~0.73 | 34~45 / 0.51~0.62 |
| 5 ms 미만 프레임 평균 | 1.60 ms | 1.68~1.77 ms | 1.63~1.67 ms | 1.80~1.94 ms |
| 긴 프레임 위상 (프레임 % 50) | 0이 24~25회 | 0이 23~24회, 4가 3~17회 | 0이 23~25회 | 0이 22~24회, 4가 2~16회 |
| 긴 프레임 안 Datalink 끝 (중앙값, ms) | 11~16 | −3~1 | 14~27 | 3~4 |
| 긴 프레임 안 Agent 끝 (중앙값, ms) | 10~16 | 7~11 | 5~17 | 13~16 |

- 1 Hz 긴 프레임에서 Datalink 몫은 사실상 없어졌다. 남은 긴 프레임(위상 0, 1 s마다)은 Agent가 끝나는 시점이 결정한다. 같은 주기에 Agent가 처리하는 일(100대 `SystemStatus` 발행, GCS 하트비트 수신)이 후보다. 위상 4의 긴 프레임은 분산 뒤 새로 보인다.
- 25차 시간선 묶음은 Logger 끔 자체가 24차보다 0.22 ms 느린 시간대였다(O-40). 그래서 전체 프레임 시간 차이(2.31 → 2.44 ms)는 분산의 효과로 읽지 않는다. 같은 묶음 안의 Logger 켬 − 끔은 24차 0.27 ms, 25차 0.18 ms다.
- 프레임당 메시지 수(`d3_w_cnt`, 500 프레임 평균): `link/state` 100.3건(24차 97.6건). 총량은 그대로다.
- `link/state`를 끈 참고 구성(`--state-period 0`)과 비교하면 `link/state`가 차지하는 몫은 짧은 창 Logger 켬에서 약 0.45 ms(2.58 → 2.13 ms), Logger 끔에서 약 0.29 ms(2.30 → 2.01 ms)다. 24차 Logger 켬(0.36 ms)보다 줄지 않았다.

### 33.5 TC-QA-146·147 — 재현성과 D-33

- `batch_e2e --only d3w,d3w_log --runs 2`: Agent 1개 3,000 프레임, Logger 끔·켬 각각 2회의 truth 3,001건·항법 3,001건·제어 3,001건 차이 0건이다.
- `p2_lostlink --case det --runs 3`: 5사례(noloss_cut_jam, loss_cut, heavy, s3_link, p5_near) 15회와 noloss_cut_jam rate 2 1회가 모두 같았다(링크 상실·헤더·FCS·궤적). `arrived after tick` 경고는 0건이다. s3_link의 `ma param 'acceptance_m' rejected (unknown)` 경고 4건은 시나리오 매개변수 경고로 D-33과 무관하다.

### 33.6 판정 기준: 긴 창을 권한다

| 근거 | 짧은 창 (1,250 프레임, 실행 2.5~3 s) | 긴 창 (7,500 프레임, 실행 15~18 s) |
|---|---|---|
| 1 Hz 긴 프레임 표본 | 25개. 하나가 0.02 ms/프레임을 움직인다 | 150개 |
| 스케줄러 배치 | 30회 중 6회 E 코어(3~4배) | 24회 중 0회 |
| 묶음 안 범위 (판정 구성) | 7.15~9.15배 | 6.59~9.08배, 대부분 8.1~9.0배 |
| 두 묶음 중앙값 차이 | 기본 0.91배, P 고정 1.46배 | 기본 0.41배, P 고정 0.32배 |
| 시작 직후 상태 | frame 250부터라 영향이 남을 수 있다 | 영향이 작다 |

- 시간대 편차(O-40)는 두 창 모두에 있다. 그러니 판정 수치는 "긴 창, 시간대를 달리한 두 묶음 이상, 묶음마다 3회 이상, 6회 이상 중앙값"으로 정하고 같은 회차의 Logger 끔 값을 같이 적는 것을 권한다.
- 스케줄링은 기본과 P 고정의 긴 창 차이가 0.07배라 어느 쪽으로 해도 판정은 같다. 실제 사용에 가까운 기본 스케줄링을 판정값으로, P 고정을 확인값으로 쓰는 것을 권한다.

### 33.7 남은 거리와 수단 (긴 창, 목표 2.00 ms)

| 구간 | 지금 | 줄여야 할 양 |
|---|---|---|
| 판정 구성 (Logger 켬, 기본) | 2.37 ms | 0.37 ms |
| 판정 구성 (Logger 켬, P 고정) | 2.35 ms | 0.35 ms |
| 그 가운데 Logger 비용 (짝 비교) | 약 0.33 ms | — |
| Logger 끔 기준 | 2.03 ms | 0.03 ms |

짧은 창 프레임 분해(Logger 켬, 2.44 ms): 5 ms 미만 보통 프레임 약 1.85 ms, 5 ms 이상 긴 프레임 약 0.56 ms(대부분 1 Hz 위상 0).

| 수단 | 줄어드는 곳 | 예상 효과 | 근거 |
|---|---|---|---|
| Logger 구독에서 `link/**` 빼기 (또는 `link/state`를 내림 주기로 기록) | Logger 비용 | 약 0.15 ms | 24차 키별 비용: link 0.16 ms, 전체 0.31 ms (TC-QA-139) |
| `link/state` 계산·발행 축소 (바뀐 쌍만, 거리 밖 쌍 생략, 주기 늘리기) | 보통 프레임 | 최대 0.29~0.45 ms (끔 값까지), 절반이면 0.15~0.2 ms | §33.4 `--state-period 0` 비교 |
| Agent 1 Hz 일(100대 `SystemStatus`, 하트비트) 분산 또는 일괄화 | 1 Hz 긴 프레임 | 0.1~0.2 ms (10 ms 이상 프레임이 0.35~0.5 ms/프레임, 분산하면 일부가 보통 프레임으로 옮겨 간다) | §33.4, `link/state` 분산에서 몰림 대신 보통 프레임이 늘었다 |
| FA C++ | Agent 보통 프레임 | 실측 없음. Agent가 매 프레임 마지막 참여자라 가장 큰 후보 | Agent CPU 약 100%, 보통 프레임 1.8~1.9 ms 대부분이 Agent 대기 |

- 한 가지 수단으로는 부족하다. Logger 구독 범위 + `link/state` 축소를 합치면 약 0.3~0.35 ms로 겨우 닿는다. O-40의 시간대 편차(최대 17%, 약 0.4 ms)보다 작으므로 여유를 두려면 FA C++ 또는 Agent 1 Hz 일 분산을 같이 해야 한다.
- `link/state` 분산 경험으로 보면 몰림을 펴는 수단은 총량을 줄이지 않는다. 총량을 줄이는 수단(구독 범위, 계산 축소, C++)을 우선한다.

### 33.8 결함

| # | 상태 | 심각도 | 내용 |
|---|---|---|---|
| D-34 | 신규 | 낮음 | Zenoh를 찾지 못하면 빌드가 조용히 메모리 버스로 만들어지고, 실행 파일은 `--listen`·`--connect`를 받은 채 경고 없이 준비 대기에서 멈춘다 |

재현: VS 개발자 셸에서 `CMAKE_PREFIX_PATH` 없이 `cmake --preset msvc-release --fresh` 뒤 빌드한다. `CMakeCache.txt`에 `SWARM_BUS_WITH_ZENOH:INTERNAL=OFF`가 남고, `datalink.log` 첫 줄이 `bus=memory`가 된다. 여러 프로세스 실행은 Core가 `waiting for ready`를 되풀이하며 끝나지 않는다. ctest는 72/73으로 1개가 빠질 뿐 실패하지 않는다. `bus/CMakeLists.txt`의 `find_package(zenohc CONFIG QUIET)`가 원인 위치다. 프리셋에서 Zenoh를 요구하거나, 메모리 버스 실행 파일이 네트워크 옵션을 받으면 오류로 끝내는 것을 제안한다.

D-33은 분산 뒤에도 0건으로 해결 상태를 유지한다.

### 33.9 관찰

- O-42: 기본 스케줄링에서 짧은 창 실행이 Agent 주 스레드를 E 코어에 두면 3.0~4.2배로 떨어진다(30회 중 6회, 모두 23:47~00:05). 24차 기록에서는 확인하지 않았다. 긴 창과 P 고정에서는 나오지 않았다. 판정에서 짧은 창을 쓰려면 E 코어 회차를 가려야 한다.
- O-43: `link/state` 분산 뒤 1 Hz 긴 프레임은 Agent가 정한다. 위상 4에 새 긴 프레임이 생겼다. 분산 주기와 겹치는 다른 일이 후보지만 확인하지 않았다.

### 33.10 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| FA C++ 효과 실측 | 구현이 없다 |
| Agent 1 Hz 긴 프레임 안의 일별 몫 | Agent 내부 계측이 없다 |
| 위상 4 긴 프레임의 원인 | 범위 밖 |
| 분할 구성(Agent 2·4개)의 분산 뒤 배속 | DEC-084로 범위에서 뺐다 |
| O-40·O-42의 원인 (전원·열 상태, 스레드 배치 정책) | 범위 밖 |

## 34. 26차 측정: P1 판정 재측정 (DEC-086 개선 뒤) (2026-11-15)

DEC-086 개선분을 넣고 P1 판정 구성(3-DoF 100대 waypoint, lockstep 최대 배속, Agent 1개, Logger 켬, 긴 창 7,500 프레임)을 다시 쟀다. 판정 방식은 DEC-086(2)다. 기준 코드는 wp0-contracts 90fe2e2다. 이 코드에는 세 가지가 들어 있다.

- WP4 IMP-LNK-026: `link/state` 계산 약 −43%.
- WP7 IMP-LOG-012: Logger 콜백·기록 경로 개선.
- WP3 IMP-AGT-042~045: 전 기체를 맡으면 와일드카드 구독, `--profile` 계측.

빌드는 release, `SWARM_REQUIRE_ZENOH=ON`, Zenoh 1.10.2다. ctest는 74/74 통과다. 측정은 두 묶음으로 나눴다.

- 묶음 a: 17:48~18:13.
- 묶음 b: 1시간 쉰 뒤 19:14~19:20.

각 단계 앞에서 다른 worktree의 시뮬레이터 프로세스가 30 s 동안 없음을 확인했고, 측정 동안 겹침 기록은 0건이다. 제품 코드는 고치지 않았다.

### 34.1 결론

- **P1 판정 통과.** 판정 구성의 긴 창 6회 중앙값은 기본 스케줄링 **12.43배(1.61 ms)**다. 묶음별로는 a 11.43배, b 12.48배다. 교차 확인용 P 고정은 12.27배(1.63 ms)이고 묶음별로 11.57배, 12.33배다. 목표 2.00 ms에 대해 약 0.39 ms(19%)가 남는다.
- **같은 실행의 Logger 끔은 기본 13.52배(1.48 ms), P 고정 13.00배(1.54 ms)다.** Logger 비용(같은 회차 짝 비교, E 코어 회차 제외)은 긴 창 중앙값 0.10 ms다(범위 −0.04~0.21 ms). 25차 0.33 ms에서 줄었다.
- **25차 대비 판정 구성은 2.37 → 1.61 ms로 0.76 ms 줄었다.**
  - Logger 끔: 2.03 → 1.48 ms(−0.55 ms).
  - Logger 비용: 0.33 → 0.10 ms(−0.23 ms).
- **E 코어 배치(O-42)는 긴 창에서도 나왔다.** 묶음 a 기본 스케줄링 긴 창 6회 중 3회가 3.9~7.9배였다. 이 회차를 넣고도 중앙값은 10배를 넘는다. 단, 한 번 실행으로 판정하면 미달이 날 수 있다.
- 다음 확인은 모두 통과다.
  - lockstep 2회 truth·항법·제어 바이트 동일: Logger 끔·켬, Agent 2분할 Logger 켬.
  - D-33 경고 0건.
  - Agent 2분할 회귀: 와일드카드를 타지 않는 경로, 시작 10회 정지 0건.

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-148 | P1 판정: Agent 1개 Logger 켬 긴 창, 기본 스케줄링, 2묶음 6회 중앙값 (DEC-086(2)) | **통과** (12.43배, 1.61 ms) |
| TC-QA-149 | 교차 확인: P 고정 긴 창 6회 중앙값, 같은 실행 Logger 끔 짝 값 | 통과 (P 12.27배, 끔 13.52·13.00배, Logger 비용 0.10 ms) |
| TC-QA-150 | 개선 뒤 lockstep 2회 truth·항법·제어 바이트 동일 (Agent 1개 Logger 끔·켬, Agent 2분할 Logger 켬) | 통과 |
| TC-QA-151 | 개선 뒤 D-33 경고 0건 (`p2_lostlink --case det`) | 통과 (15회 0건) |
| TC-QA-152 | Agent 2분할 회귀 (와일드카드를 타지 않는 경로): 배속, 시작 안정성 | 통과 |
| TC-QA-153 | Agent 틱 단계별 몫 (`--profile`, IMP-AGT-042) | 측정 (§34.5) |
| TC-QA-154 | D-34 수정 확인: Zenoh 없이 구성하면 경고, `SWARM_REQUIRE_ZENOH=ON`이면 구성 실패 | 통과 |

### 34.2 도구 변경

| 도구 | 변경 |
|---|---|
| `qa/perf_p1.py` | `profile` 항목(Agent `--profile <출력>/agent-N_profile.json`), `d3_w_prof`·`d3_w_log_prof` 구성 |

### 34.3 TC-QA-148·149 — 배속 (긴 창 7,500 프레임)

배속(배), 괄호는 프레임 시간(ms). 회차 옆 `E`는 E 코어 배치 회차다. 시스템 CPU의 40% 넘게가 논리 코어 16~31에 있었던 회차를 뜻한다(O-42).

| 구성 | 묶음 a (3회) | 묶음 b (3회) | 6회 중앙값 |
|---|---|---|---|
| **Logger 켬, 기본 (판정)** | 7.86E, 11.43, 12.64 | 12.37, 13.05, 12.48 | **12.43 (1.61)** |
| Logger 켬, P 고정 (교차 확인) | 10.29, 12.33, 11.58 | 12.21, 12.62, 12.33 | 12.27 (1.63) |
| Logger 끔, 기본 | 5.65E, 3.89E, 13.52 | 13.58, 13.52, 13.62 | 13.52 (1.48) |
| Logger 끔, P 고정 | 10.08, 12.77, 12.17 | 14.02, 13.42, 13.22 | 13.00 (1.54) |

- 판정 구성에서 E 코어 회차를 빼면 5회 중앙값은 12.48배다. 넣든 빼든 판정은 같다.
- 묶음 b는 회차 범위가 5% 안이다. 묶음 a는 E 코어 회차 말고도 P 고정이 10.1~10.3배까지 내려간 회차가 있다. 시간대 편차(O-40)다.
- 짧은 창(참고, 묶음마다 3회 중앙값):
  - Logger 켬, 기본: a 6.60배(2회 E), b 12.78배.
  - Logger 켬, P 고정: a 10.73배, b 12.35배.
  - Logger 끔, 기본: a 8.91배, b 13.45배.
- Logger 큐 최대는 약 1,600건으로 25차(351건)보다 크다. 버린 메시지는 0건이다. IMP-LOG-012로 콜백이 큐에 넣기만 하고 쓰기를 묶어서 하는 것과 맞는다.

Logger 비용(같은 회차, 같은 스케줄링의 Logger 켬 − 끔, ms/프레임):

| 창 | 기본 | P 고정 |
|---|---|---|
| 긴 창 a | (E, E), 0.10 | −0.04, 0.06, 0.08 |
| 긴 창 b | 0.14, 0.05, 0.14 | 0.21, 0.09, 0.11 |
| 짧은 창 a | (E, E), 0.09 | −0.10, 0.14, −0.04 |
| 짧은 창 b | 0.07, 0.08, 0.15 | 0.07, 0.10, 0.11 |

긴 창 E 코어 아닌 10쌍의 중앙값은 0.10 ms다. 25차는 0.33 ms, 24차는 0.30~0.39 ms였다.

### 34.4 프레임 분해 (짧은 창 시간선, 메시지 수)

시간선 3회 가운데 2회씩이 E 코어 회차라(Logger 켬 3.87·6.01배, 끔 3.25·3.60배) E 코어가 아닌 1회씩만 쓴다.

| 항목 | 25차 Logger 끔 | 26차 Logger 끔 | 25차 Logger 켬 | 26차 Logger 켬 |
|---|---|---|---|---|
| 배속 | 8.85 (2.26 ms) | 12.17 (1.64 ms) | 8.21 (2.44 ms) | 11.36 (1.76 ms) |
| 10 ms 이상 프레임 | 15~26 | 12 | 16~21 | 12 |
| 25 ms 이상 프레임 | 3~4 | 4 | 4~5 | 5 |
| 5 ms 이상 프레임 수 / 쓰는 시간 (ms/프레임) | 35~46 / 0.47~0.57 | 27 / 0.33 | 34~45 / 0.51~0.62 | 31 / 0.35 |
| 5 ms 미만 프레임 평균 | 1.68~1.77 ms | 1.33 ms | 1.80~1.94 ms | 1.43 ms |
| 긴 프레임 위상 | 0이 23~24회 | 0이 18회 | 0이 22~24회 | 0이 22회 |

- 줄어든 몫의 대부분은 보통 프레임에서 나왔다(약 −0.4 ms). 1 Hz 긴 프레임이 쓰는 몫도 약 −0.2 ms 줄었다.
- 프레임당 메시지 수(`d3_w_cnt`): `link/state` 100.8건. 25차 100.3건과 같다. 바이트도 같다. 키·메시지·주기는 그대로다.

### 34.5 TC-QA-153 — Agent 틱 단계별 몫 (`--profile`, 긴 창)

2회씩 가운데 1회씩이 E 코어 회차였다(3.77·3.85배). 아래는 E 코어가 아닌 회차다. 계측을 켠 상태의 배속은 Logger 끔 12.36배(1.62 ms), Logger 켬 11.26배(1.78 ms)로 계측 비용은 작다. 단위는 ms/프레임이고 8,000 프레임 평균이다.

| 단계 | Logger 끔 | Logger 켬 | 위상 0 (1 Hz, 160프레임) | 위상 4 (160프레임) |
|---|---|---|---|---|
| FrameDone 간격 (`done_to_done`) | 1.625 | 1.777 | 7.84 | 3.34 |
| Agent 틱 처리 합 (`tick_total`) | 0.846 | 0.934 | 2.21 | 0.90 |
| └ FA | 0.443 | 0.476 | 0.43 | 0.40 |
| └ MA | 0.157 | 0.191 | 0.16 | 0.19 |
| └ 활동 보고 (`report_activity`, `SystemStatus` 등) | 0.052 | 0.060 | 1.43 | 0.02 |
| └ 제어 발행·FrameDone·프레임 시작·해제 | 0.17 | 0.18 | 0.17 | 0.27 |
| Agent 입력 처리 합 (`inputs_total`) | 0.173 | 0.183 | 0.99 | 0.62 |
| └ 항법 일괄 수신 | 0.064 | 0.066 | 0.09 | 0.06 |
| └ `SystemStatus` 수신 | 0.011 | 0.011 | 0.51 | — |
| └ GCS 하트비트 수신 | 0.015 | 0.016 | — | 0.49 |
| Agent 밖 (FrameDone 간격 − 틱 − 입력) | 0.61 | 0.66 | 4.64 | 1.82 |

위상 0과 4 열은 Logger 끔 기준이다.

- **틱당 Agent 몫:** Agent 안에서 쓰는 시간은 틱 처리와 입력 처리를 합쳐 약 1.02 ms(Logger 끔)다. FA가 그 가운데 0.44 ms로 가장 크다. 나머지 약 0.6 ms는 Agent가 다른 참여자(Core 계산·Datalink·버스 전달)를 기다리는 시간이다.
- **1 Hz 위상 0:** 평균 대비 약 +6.4 ms다. 내역은 활동 보고 1.4 ms, `SystemStatus` 수신 0.5 ms이고, 나머지 약 4 ms는 Agent 밖이다. 1 Hz 몰림은 Datalink `link/state` 분산 뒤에도 Core·버스 쪽에 남아 있다. 전체에 대한 몫은 약 0.13 ms/프레임이다.
- **위상 4:** GCS 하트비트 수신이 몰린다(+1.9 ms, 전체 약 0.04 ms/프레임).
- **E 코어 회차:** FA가 1.38 ms로 3.1배 느렸다. O-42의 원인이 Agent CPU 일이 E 코어에서 느려지는 것임을 보여 준다.

### 34.6 TC-QA-150~152 — 재현성, D-33, 2분할 회귀

- `batch_e2e --only d3w,d3w_log,d3w_a2_log --runs 2`: 3,000 프레임 각 2회의 truth 3,001건·항법 3,001건·제어 차이는 0건이다. 제어는 2분할에서 6,002건이다.
- `p2_lostlink --case det --runs 3`: 5사례 15회와 noloss_cut_jam rate 2 1회가 모두 같았다. `arrived after tick` 경고는 0건이다. s3_link의 `acceptance_m` 매개변수 경고 4건은 §33.5와 같고 D-33과 무관하다.
- Agent 2분할은 기체를 나눠 맡아 와일드카드 구독을 타지 않는다.
  - 배속(짧은 창): Logger 끔 13.52배, Logger 켬은 E 코어 아닌 회차 12.04·10.49배다.
  - `batch_e2e --only d3w_a2_st --runs 10`: 300 프레임 10회, 시작 정지 0건.
  - 바이트 동일은 위와 같다.

### 34.7 TC-QA-154 — D-34 수정 확인

`CMAKE_PREFIX_PATH` 없이 별도 빌드 디렉터리에 구성해 확인했다.

- `-DSWARM_REQUIRE_ZENOH=OFF`: `bus: Zenoh not found, memory backend only` 경고를 내고 구성을 마친다.
- `-DSWARM_REQUIRE_ZENOH=ON`: `CMake Error ... Zenoh not found (SWARM_REQUIRE_ZENOH=ON)`로 구성이 실패한다.

D-34는 해결로 본다(IMP-API-023). 경고만 나는 기본값은 그대로이므로 측정용 빌드는 `ON`으로 만든다.

### 34.8 결함

새 결함은 없다. D-34는 해결로 본다(§34.7). D-33은 해결 상태를 유지한다.

### 34.9 관찰

- O-42(갱신): E 코어 배치는 긴 창에서도 나온다.
  - 묶음 a 기본 스케줄링 긴 창 6회 중 3회.
  - 시간선·계측 구성 10회 중 6회.
  - 묶음 b는 0회다.

  P 고정에서는 E 코어 회차가 없었다. DEC-086(2)의 6회 중앙값은 이 회차를 흡수하지만, 판정 기록에는 회차 값과 E 코어 표시를 같이 남긴다.
- O-44: 1 Hz 위상 0의 긴 프레임에서 약 4 ms가 Agent 밖에 있다. Core·Datalink 쪽 1 Hz 일 또는 버스 전달이 후보다. 확인하지 않았다.

### 34.10 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 위상 0의 Agent 밖 4 ms 내역 | Core·Datalink 계측이 없다 |
| E 코어 배치의 원인과 묶음 a에 몰린 이유 | 범위 밖 |
| 분할 구성의 긴 창 배속 | DEC-084로 범위에서 뺐다. 회귀 확인만 했다 |
| 6-DoF, 다른 PC | 범위 밖 |

## 35. 27차 점검: 결함·관찰 현황표 (2026-11-16)

이 절은 D-1~D-34와 O-1~O-44의 현재 상태를 하나의 표로 정리한다. 기준 코드는 wp0-contracts 7ff5c07이다. 항목마다 다음 세 가지를 대조했다.

- `docs/00_core/02_registry.md`의 DEC·OPN.
- 항목이 처음 나온 절 뒤의 QA 절.
- 해당 코드와 커밋.

기존 절의 행과 ID는 그대로 둔다. 상태 분류는 다음 네 가지다.

- **해소**: 고쳐졌고, 고친 것을 확인한 DEC·IMP·TC가 있다.
- **결정됨**: 고치지 않고 그대로 두기로 정했거나 설계대로의 동작으로 정했다. 근거 DEC 또는 절이 있다.
- **아직 열림**: 결정도 수정도 없다.
- **사용자 결정 필요**: 결정 없이 미뤄져 있고, 정하려면 범위나 우선순위 판단이 필요하다.

시뮬레이터를 오래 돌리는 측정은 하지 않았다. 재현은 D-31의 짧은 시작 시험(300 프레임 13회)만 했다. 그 밖의 항목은 코드와 설정을 읽어 확인했다. 제품 코드는 고치지 않았다.

### 35.1 결론

- **결함 34건**:
  - 해소 23건. D-31은 재현되지 않아 해소로 분류했다(§35.4).
  - 결정됨 9건.
  - 아직 열림 1건(D-15).
  - 사용자 결정 필요 1건(D-26 잔여분).
- **관찰 44건**:
  - 해소 7건.
  - 결정됨 21건(흡수 1건 포함).
  - 아직 열림 13건.
  - 사용자 결정 필요 3건(O-16, O-17, O-19).
- **D-31(Agent 8분할 시작 정지)은 재현되지 않았다.** 시작 13회 모두 300 프레임을 마쳤고 truth 차이는 0이다. 원인을 고친 커밋은 특정하지 못했다. DEC-083의 순서 구독 변경이 가장 유력한 후보다.
- 열린 결함은 D-15 한 건뿐이고 심각도는 낮음이다. 남은 일의 대부분은 WP3 Agent의 관찰 항목(O-2, O-3, O-28, O-30, O-34, O-36, O-37)과 P1 뒤의 긴 프레임 내역(O-43, O-44)이다.

### 35.2 결함 현황표

| ID | 상태 | 근거 | 담당 WP | 심각도 | 비고 |
|---|---|---|---|---|---|
| D-1 | 해소 | DEC-046 | WP2 | — | P5 Payload 구역 |
| D-2 | 해소 | DEC-047 | WP2 | — | `core/src/sim_core.cpp` sensor_fault 처리 확인 |
| D-3 | 해소 | DEC-038(2) | — | — | |
| D-4 | 해소 | DEC-038(4) | — | — | |
| D-5 | 해소 | DEC-038(5) | — | — | |
| D-6 | 해소 | DEC-038(3) | — | — | |
| D-7 | 해소 | DEC-038(6) | — | — | |
| D-8 | 결정됨 | DEC-038(7) | — | — | |
| D-9 | 결정됨 | DEC-038(8) | — | — | |
| D-10 | 결정됨 | DEC-039(3) | WP3 | — | flocking은 Route를 일부러 거절한다. UI가 이유와 경고를 보여 준다 |
| D-11 | 해소 | DEC-039, DEC-044, DEC-054, §28 | — | — | Payload lockstep 바이트 동일 |
| D-12 | 결정됨 | DEC-041 | — | — | 대기와 경고. Reset 뒤 Start로 복구 |
| D-13 | 결정됨 | DEC-042 | — | — | |
| D-14 | 해소 | IMP-CORE-021 | WP1 | — | |
| D-15 | **아직 열림** | §12, §13 | WP5 | 낮음 | 코드 확인 결과 그대로다(§35.4) |
| D-16 | 해소 | DEC-051 | — | — | |
| D-17 | 해소 | DEC-052 | — | — | |
| D-18 | 해소 | DEC-054 | — | — | |
| D-19 | 결정됨 | DEC-055 | — | — | |
| D-20 | 해소 | DEC-060 | WP1 | — | `core/src/sim_core.cpp` 확인 |
| D-21 | 결정됨 | DEC-062 | — | — | |
| D-22 | 결정됨 | DEC-061 | — | — | |
| D-23 | 해소 | DEC-063, §20 | — | — | |
| D-24 | 해소 | DEC-064 | — | — | |
| D-25 | 결정됨 | DEC-065 | — | — | |
| D-26 | 해소(VI) / **사용자 결정 필요**(잔여) | §24, DEC-074 | WP3, WP9 | 낮음 | VI 송신은 해소. 4종은 시뮬레이터 송신자가 없다(§35.4, 질문 Q1) |
| D-27 | 해소 | §24 | — | — | |
| D-28 | 해소 | IMP-AGT-033, TC-QA-085~087 | WP3 | — | §25 |
| D-29 | 해소 | TC-QA-098, TC-QA-103 | — | — | |
| D-30 | 해소 | TC-QA-106 | — | — | |
| D-31 | 해소(재현 안 됨) | TC-QA-156 | WP3 | — | 13/13 정상. 수정 커밋은 특정하지 못함(§35.4) |
| D-32 | 해소 | IMP-AGT-039 | WP3 | — | |
| D-33 | 해소 | DEC-083, TC-QA-132, TC-QA-147, TC-QA-151 | WP3 | — | |
| D-34 | 해소 | IMP-API-023, TC-QA-154 | WP0 | — | |

### 35.3 관찰 현황표

| ID | 상태 | 근거 | 담당 WP | 비고 |
|---|---|---|---|---|
| O-1 | 결정됨 | DEC-018 | — | 범위 결정. MA가 소속으로 거를 수 있다 |
| O-2 | **아직 열림** | §14 | WP3 | StrikeCommand를 내는 MA가 `algorithms/src`에 없다. 승인 흐름을 확인하지 못했다. OPN-061·DEC-075는 응답 경로만 다룬다 |
| O-3 | **아직 열림** | §14 | WP3 | realtime Agent 포트 탐지 1 프레임 빈틈. 확인하지 못했다(계획 §35.5) |
| O-4 | 해소 | DEC-056 | — | |
| O-5 | 결정됨 | TC-QA-050 | — | 결함 아님 |
| O-6 | 결정됨 | DEC-062 | — | |
| O-7 | **아직 열림** | §18 | WP5 | 매우 낮음. 타일 탐지 404가 콘솔 오류로 남는다. `ui/src/cesium/viewer.ts` 탐지 코드 그대로 |
| O-8 | 결정됨 | 계약 | — | 계약대로의 동작 |
| O-9 | 결정됨 | 계약 | — | 계약대로의 동작 |
| O-10 | 해소 | DEC-066 | — | |
| O-11 | 결정됨 | DEC-067 | — | |
| O-12 | 결정됨 | 계약 | — | 계약대로의 동작 |
| O-13 | **아직 열림**(완화) | §23 | WP9 | 재기동 Gateway 구독 전의 외부 PUB 손실 |
| O-14 | 해소 | DEC-077 | — | |
| O-15 | 결정됨 | 외부 agra_lacal 동작 | — | 서버가 선언을 강제하지 않는다 |
| O-16 | **사용자 결정 필요** | DEC-071, DEC-074 | WP3 | 질문 Q2 |
| O-17 | **사용자 결정 필요** | §24~§28 | WP9 | 공개 XSD enum 제약. 질문 Q3 |
| O-18 | 결정됨 | 설계 | — | 설계대로의 동작 |
| O-19 | **사용자 결정 필요** | DEC-074 | WP9 | 질문 Q2 |
| O-20 | **아직 열림** | §24 | WP9 | 낮음. `gateway/config/lacal_server.yaml` `declared.pub`에 `MA_PositionReport`가 여전히 없다 |
| O-21 | 결정됨 | 설계 | — | 설계대로의 동작 |
| O-22 | 결정됨 | 설계 | — | 설계대로의 동작 |
| O-23 | 해소 | TC-QA-099 | — | |
| O-24 | 결정됨 | DEC-039(3) | — | D-10과 같은 뿌리 |
| O-25 | 결정됨 | 설계 | — | 설계대로의 동작 |
| O-26 | 해소 | TC-QA-100 | — | |
| O-27 | 결정됨 | 설계 | — | 설계대로의 동작 |
| O-28 | **아직 열림** | §25~§28 | WP3 | flocking은 EXECUTING을 보내지 않는다. `flocking.py`는 4c12753 뒤로 바뀌지 않았다 |
| O-29 | 결정됨 | 설계 | — | 설계대로의 동작 |
| O-30 | **아직 열림** | §27, §28 | WP1, WP3 | 낮음. realtime 시작 경합(계획 §35.5) |
| O-31 | **아직 열림** | §28 | WP9 | Gateway lockstep의 Core overrun. 누락 0이고 판정에 영향은 없다 |
| O-32 | 결정됨(흡수) | O-42 | — | O-42로 흡수 |
| O-33 | 결정됨 | DEC-080 | — | flocking은 P1 범위 밖 |
| O-34 | **아직 열림** | DEC-085 | WP3 | 후속 개선으로 남겼다. P2 범위 밖 |
| O-35 | 결정됨 | 설계 | — | 설계대로의 동작 |
| O-36 | **아직 열림** | DEC-085 | WP3 | 후속 개선으로 남겼다 |
| O-37 | **아직 열림** | DEC-085 | WP3 | 후속 개선으로 남겼다 |
| O-38 | 해소 | DEC-084, DEC-086 | — | |
| O-39 | 결정됨 | DEC-082 | — | |
| O-40 | 결정됨 | DEC-086(2) | — | 판정 방식으로 흡수. 원인은 확인하지 않았다 |
| O-41 | 해소 | IMP-LOG-012, §34 | WP7 | Logger 비용 0.10 ms |
| O-42 | 결정됨 | DEC-086(2), DEC-087 | — | 판정 방식으로 흡수. 원인은 열려 있다 |
| O-43 | **아직 열림** | §33 | WP3, WP4 | 1 Hz 위상 4의 긴 프레임 |
| O-44 | **아직 열림** | §34 | WP1, WP4 | 1 Hz 위상 0의 Agent 밖 4 ms |

### 35.4 짧은 재현·코드 확인

**D-31: 재현되지 않음.** `qa/batch_e2e.py`에 `d3w_a8_st` 구성을 넣었다. 구성은 `qa_s6_load100`, 3-DoF, Agent 8분할, 300 프레임이고, 파일 피드 우회는 쓰지 않았다.

| 묶음 | 회수 | 결과 |
|---|---|---|
| `qa/out/qa27/a8st` | 3 | 3회 모두 300 프레임 완료, 정지 없음, truth 차이 0 |
| `qa/out/qa27/a8st10` | 10 | 10회 모두 300 프레임 완료, 정지 없음, truth 차이 0 |

시작 전에 다른 worktree의 시뮬레이터 프로세스가 없음을 확인했다. 수정 커밋은 특정하지 못했다. DEC-083의 순서 구독 변경이 가장 유력하다. `qa/perf_p1.py`는 Agent 8개 이상에서 여전히 파일 피드를 쓴다. 이 우회를 걷어 낼지는 WP3와 QA가 다음 측정 때 정한다.

**D-15: 그대로.** `ui/src/data/sourceConfig.ts`는 `bridge=`를 읽고, `ui/monitor/src/App.tsx`는 `url=`을 읽는다. 동작 결함은 아니고, 두 앱의 이름이 다르다.

**D-26 잔여: 그대로.** ApprovalRequest, LeaderUpdate, MA_Entity, StoreLoadout 4종은 `gateway/src/swarm_gateway/converters/`에 변환기만 있고 시뮬레이터 쪽 송신자가 없다. DEC-074는 이 4종의 처리를 정하지 않았다.

**O-20: 그대로.** `gateway/config/lacal_server.yaml`의 `declared.pub`에 `MA_PositionReport`가 없다.

**O-28: 그대로.** flocking 알고리즘 코드는 4c12753 뒤로 바뀌지 않았다. EXECUTING 송신이 없다.

**D-28, D-29: 다시 돌리지 않았다.** 해소 근거는 각각 TC-QA-085~087(§25, IMP-AGT-033)과 TC-QA-098·TC-QA-103이다.

### 35.5 오래 걸리는 재현의 계획

다음 항목은 실행하지 않았다.

| 항목 | 계획 | 예상 시간 |
|---|---|---|
| O-3 | realtime rate 1, Agent 1개, 포트 탐지 구간을 Agent 로그와 버스 카운터로 비교한다. 10회 시작 | 약 20분 |
| O-30 | realtime 시작 20회. 첫 송신 시각과 Core 첫 틱 시각을 비교한다. lockstep 대조 5회 | 약 30분 |
| O-43, O-44 | `--profile`과 Core·Datalink 1 Hz 계측을 같이 켜고 긴 창 3회. Core·Datalink 계측이 먼저 있어야 한다(WP1, WP4) | 계측 추가 뒤 약 40분 |
| O-13 | 재기동 Gateway에 외부 PUB를 0.5 s 간격으로 보내 구독 완료 전 손실 시간을 잰다. 5회 | 약 20분 |

### 35.6 사용자 결정이 필요한 질문

- **Q1 (D-26 잔여)**: ApprovalRequest, LeaderUpdate, MA_Entity, StoreLoadout 4종의 시뮬레이터 송신을 구현할지, 언제 할지 정해 주세요. 구현하지 않으면 Gateway 변환기만 둔다고 기록하면 된다(WP3, WP9).
- **Q2 (O-16, O-19)**: Agent의 SystemStatus GCS 보고는 변화할 때만 보낸다(DEC-071). 링크 복구 뒤나 늦게 붙은 외부 시스템에게 현재 상태를 다시 보낼지 정해 주세요. 방법은 주기 전체 보고, 복구 시 재송신, 접속 시 스냅샷 중 하나다. DEC-073의 Core 1 Hz SystemStatus는 버스 쪽이고 GCS 보고는 아니다.
- **Q3 (O-17)**: 공개 XSD enum에 EXECUTING·COMPLETED가 없어 외부에는 ACCEPTED로 보인다. 그대로 둘지, 확장 필드나 별도 메시지로 보낼지 정해 주세요(WP9).
- **Q4 (D-15, PM 판단)**: UI와 모니터의 브리지 주소 쿼리 이름을 하나로 맞출지 정해 주세요(`bridge=` 또는 `url=`, 다른 하나는 별칭으로 남김). 맞추지 않으면 결정됨으로 옮긴다(WP5).

### 35.7 결함

새 결함은 없다.

### 35.8 관찰

새 관찰은 없다. D-31을 해소(재현 안 됨)로 옮겼다.

## 36. 28차 시험: DEC-088~091 통합 확인 (2026-11-16)

DEC-088~091 구현분을 실제 스택과 agra_lacal CAL Server로 확인했다. 기준 코드는 wp0-contracts 6518055다. 이 코드에는 세 가지가 들어 있다.

- WP3 0413c32 (IMP-AGT-046~049): A-GRA 송신 4종과 링크 복구 재보고.
- WP9 5188492 (IMP-GW-024~028): 변화 보고 마지막 값 보관, 늦은 구독자 전달, O-20 `declared.pub` 수정.
- WP6 3d598f0 (IMP-MON-029): Monitor `bridge=` 통일, `url=` 별칭.

C++ 코드는 바뀌지 않아 QA 26차 release 빌드(Zenoh 1.10.2)를 그대로 썼다. 단위 시험은 gateway 105 passed·1 skipped, agent·algorithms 219 passed, Monitor vitest 64 passed다.

통합 실행은 `qa/gw_agra.py`다. 구성은 다음과 같다.

- Core realtime 1배속, Datalink, Agent 1개, Gateway(`--lacal-admin`).
- CAL Server: `qa/scenarios/gw_lacal_server_28.yaml`. `gateway/config/lacal_server.yaml`에서 포트만 바꿨다.
- 외부 클라이언트 둘: ext1은 시작부터 붙고, ext2는 모의 80 s에 붙는 늦은 구독자다.
- 시나리오 `qa/scenarios/qa_agra28.json`, 기체 8대와 gcs-01.

같은 실행을 두 번(r1, r2) 했고 결과는 같다. 각 실행과 결정론 묶음 동안 다른 worktree의 시뮬레이터 프로세스 기록은 0건이다. P1 긴 창 측정은 하지 않았다. 제품 코드는 고치지 않았다.

| 기체 | MA·변수 | 확인할 것 |
|---|---|---|
| uav-001~003 | waypoint, `approval_tasks=hold`, `approval_timeout_s=15` | 외부 hold의 승인(ap-yes)·거부(ap-no)·응답 없음(ap-to) |
| uav-004 | waypoint, `approval_tasks=move_to`, `track_share_hz=1` | 계획 작업 task-001을 승인 뒤 시작, TrackShare |
| uav-003 | `track_share_hz=1` | TrackShare (표적 tgt-001 쪽으로 비행) |
| uav-005 | waypoint, 정지, agm_short 2발 | StoreLoadout, 계획 strike(task-003, `require_approval=true`) |
| uav-006~008 | formation(beta, 리더 uav-006) | LeaderUpdate |

시간표(모의 s):

- 20: 외부 hold 3건.
- 50: GCS_LINK_CUT. uav-001·uav-005는 12 s(`lost_link_timeout_s` 5 s보다 김), uav-002는 3 s.
- 80: ext2 접속.
- 105: 끝.

### 36.1 결론

- **D-26 잔여분은 해소다.** 4종이 모두 GCS rx → Gateway → CAL Server → 외부 구독자까지 나갔다. ext1이 따로 적재한 공개 XSD 검증 실패는 0건이다.
- **승인 흐름은 hold·move_to 작업으로 끝까지 시연된다.**
  - 승인: ACCEPTED → EXECUTING.
  - 거부: REJECTED(approval denied).
  - 시간 초과: 15 s 뒤 REJECTED(approval timeout).
  - 계획 작업: 승인 뒤 시작.
  - strike 승인은 시연할 수 없다. 기본 MA가 strike를 지원하지 않고, 외부에서 strike 명령을 넣을 경로도 없다(§36.3).
- **DEC-089 복구 재송신은 확인했다.** 12 s 끊김 뒤 복구에서 변화 보고 키 전체와 FlightCapability가 기체마다 한 번씩 다시 왔다. 끊긴 동안 유실된 링크 상실 선회 명령 상태도 이때 전달됐다. 3 s 끊김(시간 제한 안)은 재송신이 없다. 평소 보고량은 늘지 않았다.
- **DEC-089 늦은 구독은 확인했다.** ext2는 구독 뒤 0.18~0.24 s에 기체별 SystemStatus·FlightCapability와 진행 중 명령·작업 상태, StoreLoadout, 임무장비 상태의 마지막 값을 받았다. O-16, O-19는 해소로 본다.
- **회귀는 모두 통과다.**
  - 결정론: lockstep 2회 truth·NavigationBatch·ControlBatch·GCS rx가 바이트 동일. Agent 1개와 2분할 모두.
  - D-33 경고 0건.
  - Monitor `bridge=`·`url=` 둘 다 실제 브리지에 접속. D-15는 해소다.
- 새 관찰 2건(O-45, O-46). 새 결함은 없다.

### 36.2 4종 교환 (TC-QA-158)

| 내부 → UCI (토픽) | GCS rx r1 / r2 | ext1 수신, XSD 통과 r1 / r2 | 보낸 기체 |
|---|---|---|---|
| ApprovalRequest → `MA_ApprovalRequest` (`swarm.c2`) | 4 / 4 | 4, 4 / 4, 4 | uav-001~004 |
| LeaderUpdate → `MA_LeaderUpdateRequest` (`swarm.p2p`) | 1 / 1 | 1, 1 / 1, 1 | uav-006 (리더, term 1) |
| TrackShare → `MA_Entity` (`swarm.p2p`) | 162 / 161 | 159, 159 / 159, 159 | uav-003 104, uav-004 58 (r1) |
| StoreLoadout → `StoreLoadoutConfiguration` (`swarm.ms`) | 7 / 7 | 12, 12 / 12, 12 | uav-001~005 |

- 나머지 메시지도 포함해 ext1·ext2 수신 전체의 XSD 검증 실패는 0건이다. Gateway 거부 기록과 로그 문제도 0건이다.
- TrackShare가 GCS rx보다 2~3건 적은 것은 외부 클라이언트를 먼저 멈추는 종료 순서 때문으로 보이며 확인하지 않았다.
- StoreLoadout의 ext1 수신이 GCS rx보다 5건 많은 것은 늦은 구독자 전달이 기존 구독자에게도 한 번 더 간 것이다(§36.5).
- 내용:
  - `MA_LeaderUpdateRequest`: `ApplicablePackageID` beta, 제안 리더와 요청 기체 uav-006, `RequestID` `beta/leader/1`, `Status` ASSIGN.
  - `MA_Entity`: `EntityID` `uav-003/tgt-001`, `AssociatedID` tgt-001, 환경 GROUND.
  - StoreLoadout은 카메라만 실은 기체도 보낸다(`Loadout` `cam0:camerax0`). 무장이 없는 formation 기체 3대는 보내지 않는다.
- O-20: 통합 실행의 CAL Server 설정은 수정된 `declared.pub`(`MA_PositionReport@swarm.vi`, `@swarm.p2p`)를 그대로 쓴다. 이 설정으로 `MA_PositionReport`가 거부 없이 나갔다. 해소로 본다(IMP-GW-028).

### 36.3 승인 흐름 (TC-QA-159)

r1 기준이다. r2도 순서와 결과가 같다.

| 작업 | 요청(모의 s) | 외부 응답 | Gateway tx ApprovalResponse | 기체 TaskStatus | 외부 `MA_TaskStatus` |
|---|---|---|---|---|---|
| task-001 (uav-004, 계획 move_to) | 0.06 | APPROVED (0.06) | 0.04, dst uav-004 | ACCEPTED → EXECUTING | EXECUTION_PENDING → EXECUTING |
| ap-yes (uav-001, hold) | 20.26 | APPROVED (20.36) | 20.32, dst uav-001 | task-001 CANCELLED(preempted), ap-yes ACCEPTED → EXECUTING | task-001 CANCELED, ap-yes EXECUTION_PENDING → EXECUTING |
| ap-no (uav-002, hold) | 20.26 | REJECTED (20.36) | 20.32, dst uav-002 | REJECTED(approval denied), task-001 계속 | DROPPED |
| ap-to (uav-003, hold) | 20.26 | 없음 | 없음 | REJECTED(approval timeout), task-001 계속 | DROPPED (35.3) |

- 응답 전에는 TaskStatus가 없고, 지금 작업을 밀어내지 않았다(uav-002, uav-003은 task-001 수행 유지).
- 외부 응답은 `MA_ApprovalRequestStatus`(`RequestProcessingState` COMPLETED)로 보냈다. Gateway는 요청을 낸 기체에게만 ApprovalResponse를 보냈다.
- strike 승인은 어디까지 시연되나:
  - 계획 strike(task-003, uav-005, `engagement_criteria.require_approval=true`)는 ApprovalRequest도 TaskStatus도 나오지 않았다. 기본 MA의 `TaskTracker`는 시작 계획에서 지원하지 않는 작업을 보고 없이 거른다(O-45). 실행 중 받은 계획이나 C2 명령이면 REJECTED(unsupported)를 보낸다.
  - 외부에서 strike를 넣을 경로는 없다. Gateway가 받는 작업은 hold, return_to_base뿐이고(`IMPORTABLE_TASKS`), `MA_MissionPlan`은 move_to·route로만 편다.
  - 따라서 strike 승인 흐름은 실제 스택에서 요청 단계까지 가지 않는다. `require_approval` StrikeTask가 REJECTED로 끝나는 것은 단위 시험 TC-AGT-133만 확인한다. 실제 시연에는 strike를 지원하는 MA가 필요하다.

### 36.4 링크 복구 재송신 (TC-QA-160)

GCS가 받은 변화 보고의 모의 시각이다. r1과 r2가 같다.

| 기체 | 끊김 | 복구 직후 | 재송신(복구 약 1 s 뒤) |
|---|---|---|---|
| uav-001 | 50~62 s (12 s) | SystemStatus 62.10 | SystemStatus·StoreLoadout 63.08, FlightCapability·FlightCommandStatus(`uav-001-lost-link-1` EXECUTING) 63.10 |
| uav-005 | 50~62 s (12 s) | SystemStatus 62.12 | FlightCommandStatus(`uav-005-lost-link-1` EXECUTING) 63.10, SystemStatus·FlightCapability·StoreLoadout 63.12 |
| uav-002 | 50~53 s (3 s) | SystemStatus 53.10 | 없음 |

- 복구 직후 SystemStatus 1건은 기존 변화 보고다. 내용은 끊기기 전과 같고, 끊긴 동안의 변화는 GCS에 닿지 않았다.
- 재송신은 키마다 한 번이다. 끊긴 동안 생긴 링크 상실 선회 명령의 상태는 재송신으로 처음 GCS에 닿았다. uav-005는 시작 때 비행 명령이 없어 이것이 첫 FlightCommandStatus다.
- 평소 보고량: 끊김의 영향이 없는 구간(25~50 s, 65~80 s, 85~105 s)의 GCS 수신은 다음뿐이다.
  - NavigationReport 8.0/s (8대 × 1 Hz).
  - SensorActivity 41/s.
  - TrackShare 1.0~2.0/s.
  - 25~50 s 구간의 TaskStatus 0.04/s (ap-to 시간 초과 1건).

  SystemStatus·FlightCapability·StoreLoadout·FlightCommandStatus는 시작, 사건, 복구 때만 나왔다. 주기 전체 보고는 없다.
- lockstep 결정론 묶음(§36.6)에서는 GCS 수신 종류별 건수가 회차마다 같다. 복구 재송신의 lockstep 재현은 TC-AGT-137(가짜 Core)만 확인한다. 실제 스택 lockstep에 링크 끊김을 넣은 재현은 하지 않았다.

### 36.5 늦은 구독자 (TC-QA-161)

ext2는 모의 80 s에 기동해 85.1 s(r1)·85.0 s(r2)에 구독을 마쳤다. Gateway 로그에는 `watching LA-CAL subscriptions at ws://127.0.0.1:18766/graph/events`가 남고, 구독 때 다음 줄이 남았다.

- `replayed 8 retained SystemStatus@swarm.vi`
- `replayed 8 retained MA_FlightCapability@swarm.vi`
- `replayed 9 retained MA_FlightCommandStatus@swarm.vi`
- `replayed 5 retained MA_TaskStatus@swarm.c2`
- `replayed 5 retained StoreLoadoutConfiguration@swarm.ms`
- `replayed 5 retained PO_Activity@swarm.ms`

| UCI 메시지 | 구독 뒤 첫 수신 r1 / r2 (s) | 2 s 안 수신 | 비고 |
|---|---|---|---|
| SystemStatus | 0.205 / 0.176 | 8 | 8대 모두 |
| MA_FlightCapability | 0.237 / 0.191 | 8 | |
| MA_FlightCommandStatus | 0.221 / 0.191 | 9 | 진행 중 명령 |
| MA_TaskStatus | 0.229 / 0.191 | 5 | 진행 중 작업. 끝난 ap-no·ap-to는 없음 |
| StoreLoadoutConfiguration | 0.221 / 0.207 | 5 | |
| PO_Activity | 0.029 / 0.068 | 87 | 주기 보고. 보관 값 5건 포함 |
| MA_NavigationReport, MA_PositionReport | 0.029 / 0.068 | 16 | 주기 보고 그대로(다시 보내지 않음) |
| MA_Entity | 0.54 / 0.59 | 2 | 사건성이라 보관하지 않음. 다음 주기 값 |

- ext2 수신의 XSD 통과는 1221/1221(r1), 1201/1201(r2)이다.
- 같은 2 s 동안 ext1도 같은 보관 값을 한 번 더 받았다(SystemStatus 8, FlightCapability 8, FlightCommandStatus 9, TaskStatus 5, StoreLoadout 5). README와 DEC-089 메모대로의 동작이다. 값은 마지막 상태라 뜻은 바뀌지 않는다.
- Gateway 재기동 뒤의 늦은 구독(보관 값 없음)은 시험하지 않았다. README대로 Agent 재송신이나 다음 변화에 맡긴다.

### 36.6 회귀 (TC-QA-162, TC-QA-163)

결정론: `qa/batch_e2e.py`에 `agra28`, `agra28_a2`를 넣었다. 구성은 위 시나리오 lockstep 최대 배속 3,000 프레임이고, 외부 시스템과 Gateway는 없다. 이번에 GCS rx(`swarm/gcs-01/rx/**`) 키별 순번 해시 비교를 더했다.

| 구성 | truth | NavigationBatch | ControlBatch | GCS rx | 이벤트 | 경고 |
|---|---|---|---|---|---|---|
| Agent 1개, 2회 | 3001 중 차이 0 | 3001 중 0 | 3001 중 0 | 2497 중 0 | 0 | 0 |
| Agent 2분할, 2회 | 3001 중 0 | 3001 중 0 | 6002 중 0 | 2497 중 0 | 0 | 0 |

- GCS rx 종류별 건수는 4회 모두 같다: ApprovalRequest 1, LeaderUpdate 1, StoreLoadout 5, FlightCapability 8, SystemStatus 8, FlightCommandStatus 10, TaskStatus 8, TrackShare 56.
- 외부 응답이 없으므로 uav-004의 task-001은 승인 대기로 남는다.
- D-33: 결정론 4회와 통합 2회의 Agent 로그에 `late_onboard` 경고와 WARNING이 없다.
- Monitor(D-15, DEC-091) 확인 방법: `qa/recovery_stack.py`로 브리지(48765)와 Monitor dev 서버(45174)를 띄우고 브라우저 창에서 열었다. 기본 주소(`ws://localhost:8765/bus`)는 띄우지 않았으므로 연결되면 쿼리 값을 쓴 것이다.
  - `?source=bridge&bridge=ws://127.0.0.1:48765/bus`: `브리지 · 연결됨 · 계약 0.19.0`, 엔티티 10, 통계 갱신.
  - `?source=bridge&url=ws://127.0.0.1:48765/bus`: 같은 결과(별칭).
  - 둘 다 있을 때 `bridge=` 우선과 빈 값 처리는 TC-MON-017(vitest)이 확인한다.
- 확인 뒤 스택과 dev 서버를 내렸고, 남은 포트는 없다.

### 36.7 결함·관찰 현황표 갱신 (§35 기준)

§35의 행은 그대로 두고 바뀐 항목만 적는다.

| ID | §35 상태 | 현재 상태 | 근거 |
|---|---|---|---|
| D-15 | 아직 열림 | 해소 | DEC-091, IMP-MON-029, TC-MON-017, TC-QA-163 |
| D-26 | 해소(VI) / 사용자 결정 필요(잔여) | 해소 | DEC-088, IMP-AGT-046~048, IMP-GW-026, TC-QA-158, TC-QA-159. strike 승인 시연은 O-45 참고 |
| O-16 | 사용자 결정 필요 | 해소 | DEC-089, IMP-AGT-049, TC-QA-160 |
| O-17 | 사용자 결정 필요 | 결정됨 | DEC-090, IMP-GW-027(TC-GW-033). 외부 `MA_FlightCommandStatus`는 ACCEPTED, 수행·완료는 `MA_TaskStatus`(§36.3 표) |
| O-19 | 사용자 결정 필요 | 해소 | DEC-089, IMP-GW-024~025, TC-QA-161 |
| O-20 | 아직 열림 | 해소 | IMP-GW-028(TC-GW-034), TC-QA-158 |
| O-45 | (신규) | 아직 열림 | WP3, 낮음 (§36.9) |
| O-46 | (신규) | 아직 열림 | WP4, 매우 낮음 (§36.9) |

갱신 뒤 합계:

- **결함 34건**: 해소 25, 결정됨 9, 아직 열림 0, 사용자 결정 필요 0.
- **관찰 46건**: 해소 10, 결정됨 22, 아직 열림 14, 사용자 결정 필요 0.

### 36.8 결함

새 결함은 없다. D-15, D-26은 해소다(§36.7).

### 36.9 관찰

- O-45: 시작 계획(시나리오 `mission_plan`)에 기본 MA가 지원하지 않는 작업이 있으면 `TaskTracker`가 보고 없이 거른다(`algorithms/src/swarm_algorithms/common.py`). 이번 예는 uav-005의 strike task-003으로, TaskStatus도 ApprovalRequest도 없었다. 실행 중 받은 계획(`_apply_plan`)과 C2 명령은 REJECTED(unsupported)를 보내므로 동작이 다르다. GCS와 외부에서는 작업이 무시된 것을 알 수 없다. 담당 WP3. 낮음.
- O-46: r2에서 uav-001의 같은 틱 두 TaskStatus가 GCS에 거꾸로 도착했다(`ap-yes:ACCEPTED` 뒤 `task-001:CANCELLED(preempted)`). r1은 보낸 순서대로였다. Agent는 CANCELLED를 먼저 보낸다. realtime 링크 지연 변동으로 같은 키 메시지가 뒤바뀐 것으로 보이며 확인하지 않았다. 외부 `MA_TaskStatus` 순서도 같이 바뀌었다. 담당 WP4. 매우 낮음.

### 36.10 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| strike 승인의 실제 시연 | strike를 지원하는 MA와 외부 strike 입력 경로가 없다(§36.3) |
| 재밍 구역으로 생긴 GCS 끊김의 복구 재송신 | 링크 두절(GCS_LINK_CUT)로만 확인했다. 재송신 판정은 Heartbeat 공백 기준이라 원인과 무관하다 |
| LeaderUpdate 리더 변경(term 2) | 실제 스택에서 리더를 바꾸는 입력을 넣지 않았다. TC-AGT-134가 확인한다 |
| Gateway 재기동 뒤 늦은 구독 | 범위 밖. 보관 값이 없는 것은 README에 적혀 있다 |
| 실제 스택 lockstep의 복구 재송신 재현 | 결정론 묶음에 링크 끊김을 넣지 않았다 |
| O-46 원인 | 링크 지연 기록을 대조하지 않았다 |

## 37. 29차 점검: 표준 적합성 점검 도구 (2026-11-17)

DEC-092·093, REQ-STD-001에 따라 표준 적합성 점검 도구 `qa/conformance/`를 만들고 실제로 돌렸다. 판정 기준은 [44_standards_conformance.md](../10_architecture/44_standards_conformance.md) C1~C7이다. 결과 보고서 [45_standards_report.md](../10_architecture/45_standards_report.md)는 도구가 만든다.

- 기준 코드: wp0-contracts 14538c4(DEC-092)에 da1f84b(DEC-093 AMS-GRA 적용성 표 docs/46, docs/44 C7 개정)를 병합했다.
- 보고서 첫 줄: 커밋 b80a848, 계약 0.19.0, agra_lacal 45274ce.
- 제품 코드는 고치지 않았다. 실패 항목도 고치지 않고 발견으로 남겨 담당 WP로 보낸다.

### 37.1 도구

`uv run python qa/conformance/run.py --out qa/out/conformance/<날짜> [--repeat N]`

| 단계 | 내용 |
|---|---|
| 정적 수집 | proto 옵션·Gateway 변환기 등록(gateway/.venv에서 덤프), 공개 XSD 최상위 요소, 등록부 §5, gateway/TRACE.md, MA import, open_bus 소스 점검, docs/46 적용성 표 |
| 점검 실행 | lockstep 1배속 50 Hz, 시드 20261117, 평지. 기체 14대와 gcs-01. CAL 28765/28766, Zenoh 48900~48930(기본 데모와 겹치지 않음). 외부 입력은 일시정지한 프레임에서 넣는다 |
| 판정 | `judges.py`. 입력은 dict·list뿐이라 단위 시험이 위반 입력으로 직접 부른다 |
| 보고 | `docs/10_architecture/45_standards_report.md`, `<out>/result.json`, `<out>/c1_table.json` |

외부 입력은 다음과 같다(모의 s).

- 10: 승인 필요 hold 3건(ap-yes·ap-no·ap-to). 승인 필요 없는 hold 1건, return_to_base 1건, RoutePlan 1건.
- 14: MissionPlan.
- 22: hold 취소.
- 26: 부정 입력 10종.
- 30: 시험 전용 StrikeCommand.

기존 QA 스크립트 두 개를 바꿨다.

- `qa/gw_ext_client.py`
  - 결과 파일(ext.json)을 프로세스별 임시 파일에 쓴 뒤 `os.replace`한다. Windows에서 다른 프로세스가 읽는 중이라 PermissionError가 나면 0.05 s 간격으로 40회까지 재시도한다. 끝내 실패하면 `dump_retry_fail`로 센다.
  - 수신·송신 전체를 기록하는 `--full <파일>`을 추가했다.
  - (이름, 출처, 토픽)별 `/tap` 건수(`tap3`)를 추가했다.
- `qa/gw_wrap.py`: 결과 파일 쓰기에 같은 재시도를 넣었다.

### 37.2 결과

실행 2회의 판정과 실패 문구(수치 제외)는 같았다. C3 Timestamp 차의 수치만 달랐다. 점검 한 번(정적 수집, 실행 2회, 판정)에 152 s가 걸렸다. 실행 1회는 모의 70 s, 벽시계 약 73 s다. 로그 이상은 0줄이다. 다른 worktree의 시뮬레이터 프로세스가 없을 때 시작했다.

| 항목 | 판정 | 핵심 수치 | 발견 |
|---|---|---|---|
| C1 적용 범위 | 실패 | XSD 860(MA_ 179), 대응 UCI 23, 송신 14·수신 4. STD인데 변환기 없음 5 | D-38 |
| C2 형식 | 실패 | 외부 수신 9318건 XSD 재검증 실패 0. 부정 입력 10종 중 9종 거부, 1종이 버스로 나감 | D-35 |
| C3 값 의미 | 실패 | 위치 2030쌍, 위경도·고도·속도·자세 최대 차 0. UUID·상태 대응·항로점 문제 0. Timestamp 변동 36.4 s | D-36 |
| C4 기체 계층 경계 | 통과 | 구독 12·발행 125키 모두 허용, MA 포트 SIM 메시지 0, 금지 import 0 | O-48, O-49, O-50 |
| C5 상태 흐름 | 실패 | 전이 위반 6건(편대 명령 3개의 내부·외부). 승인 필요 4건은 모두 맞다 | D-37, O-47 |
| C6 OMS/LA-CAL | 실패 | Gateway 발행 15흐름·구독 4흐름 일치, `/tap` 불일치 0. external_c2 구독 13흐름이 선언 밖이다 | D-39, O-45 |
| C7 AMS-GRA | 정보 | 버스 직접 열기 0, 진입점 6/6 open_bus. 적용성 해당·부분 30행의 근거 파일 5개·DEC 20개가 모두 있다 | — |

승인 흐름(C5)은 기대대로였다.

- ap-yes: 응답 10.86 s, EXECUTING 10.98 s.
- ap-no: REJECTED. 수행하지 않았다.
- ap-to: 응답이 없어 수행하지 않았다.
- 계획 task-001(uav-004): 승인 0.06 s, EXECUTING 0.2 s.

외부 hold·return_to_base·취소는 모두 상태 보고가 왔다.

### 37.3 결함과 관찰

| ID | 항목 | 담당 | 중요도 | 내용 |
|---|---|---|---|---|
| D-35 | C2 | WP9 | 중간 | 시나리오에 없는 기체(uav-999)를 가리키는 외부 `MA_TaskCommand`가 버스로 나간다. 거부 기록도 TaskStatus도 없다 |
| D-36 | C3 | WP9 | 중간 | UCI Timestamp가 모의 시각이 아니라 Gateway 벽시계(`ConvContext.now` 기본값 `datetime.now(UTC)`)다. 일시정지만큼 어긋난다 |
| D-37 | C5 | WP3·WP4 | 낮음 | 편대 추종기가 첫 틱에 mode 없는 명령(`<기체>-fmn-beta`)을 내 REJECTED를 받는다. 이후 같은 command_id를 다시 써서 REJECTED 뒤 EXECUTING(외부 REJECTED 뒤 ACCEPTED)이 된다 |
| D-38 | C1 | WP0·WP9 | 낮음 | STD로 표시됐지만 Gateway 변환기가 없는 메시지 5종: EngagementCriteria, SensorCommand, JammerCommand, StrikeCommand, FlightCommand |
| D-39 | C6 | WP9 | 낮음 | `gateway/config/lacal_server.yaml`의 external_c2 `declared.sub`는 2흐름뿐인데 실제로는 15흐름을 구독한다. CAL Server는 선언 밖 구독을 막지 않는다 |
| O-47 | C5 | WP4 | 매우 낮음 | 편대 리더 명령 `<기체>-fmn-lead`의 첫 상태 보고가 ACCEPTED 없이 CANCELLED(superseded)다 |
| O-48 | C4 | WP3·WP4 | 매우 낮음 | 내장 MA가 플러그인 API(§5) 밖의 `swarm_agent.geo`, `swarm_agent.racetrack`을 import한다. 버스·truth·Core 모듈은 아니다 |
| O-49 | C4 | WP4 | 매우 낮음 | Agent의 `swarm/*/rx/**` 구독이 gcs-01 수신 키까지 받는다(실행 1회 7289건). 경계 위반은 아니다 |
| O-50 | C4 | WP0 | 문서 | 계약 §3.2 키 표와 §3.3 본문의 Agent 구독 키가 3개 다르다: `sim/ctrl/cmd`, `sim/clock/done/*`, `swarm/<e>/rx/**`. 도구는 근거와 함께 보충 허용 키로 둔다 |

기존 O-45(기본 MA에 무장 경로 없음)는 그대로다. 이번 실행의 StrikeActivity 1건은 관측기가 직접 넣은 StrikeCommand에서 나왔다.

기준 문서와 계약 문서는 고치지 않았다. 결정이 필요한 문서 사항은 셋이다.

- D-38: 기체 안쪽 STD 메시지를 C1에서 Gateway 범위 밖으로 둘지, 변환기를 둘지.
- O-47: C5 전이 표에서 첫 보고 CANCELLED를 허용할지.
- O-50: 계약 §3.2 표에 Agent 구독 키 3개를 넣을지.

### 37.4 판정 로직 단위 시험 (TC-QA-164~171)

`uv run python -m pytest qa/conformance/tests -q`의 결과는 51 passed다. 항목마다 정상 입력은 통과하고, 일부러 위반을 넣은 입력은 실패하는지 본다.

| TC | 위반 입력 |
|---|---|
| TC-QA-164 C1 | STD인데 변환기 없음, XSD에 없는 UCI 이름, `uci_also` 변환기·XSD 누락, STD 아닌 메시지의 변환기 |
| TC-QA-165 C2 | 수신 XSD 실패, 부정 입력이 버스로 나감, 거부 기록 없음, 정상 송신 거부 |
| TC-QA-166 C3 | 위경도를 도로 둠, AGL, 고도 차, 북·동 속도 뒤바꿈, 속도 빠짐, 오일러 순서·부호, 벽시계 Timestamp, UUID 여럿·표지 여럿·표지 없음, DEC-090과 다른 상태 대응, 항로점 순서·수 |
| TC-QA-167 C4 | truth 구독·수신, 계약 밖 키, 맡지 않은 엔티티 발행, `zenoh`·`truth_pb2`·`open_bus`·`swarm_core` import, MA 포트의 SIM 메시지 |
| TC-QA-168 C5 | 끝 상태 뒤 전이, 표 밖 전이, 첫 보고 CANCELLED, 승인 전·거부 뒤·응답 없이 수행, 상태 보고 없음 |
| TC-QA-169 C6 | 선언했지만 교환 없음, 선언 밖 교환, `/tap`·외부 수신 불일치, 버스에 안 나간 외부 송신 |
| TC-QA-170 C7 | 버스 직접 열기, open_bus 안 쓰는 진입점, docs/46 근거 파일·DEC 없음 |
| TC-QA-171 | `os.replace` PermissionError 2회 뒤 성공, 계속 실패 시 False·임시 파일 없음 |

TC-QA-170에서는 몇 가지를 더 확인한다.

- docs/46 §3 요약 건수와 §4 상세가 다르면 정보로 적는다.
- 해당없음 행의 근거는 확인하지 않는다.
- 미분류 실패가 남는지 본다.
- 반복 비교는 엔티티 번호를 두고 수치만 지운다.

### 37.5 결함·관찰 현황 갱신

§35·§36.7 행은 그대로 두고 새 항목만 적는다.

| ID | 이전 상태 | 현재 상태 | 근거 |
|---|---|---|---|
| D-35 | (신규) | 아직 열림 | WP9, 중간 (§37.3) |
| D-36 | (신규) | 아직 열림 | WP9, 중간 (§37.3) |
| D-37 | (신규) | 아직 열림 | WP3·WP4, 낮음 (§37.3) |
| D-38 | (신규) | 아직 열림 | WP0·WP9, 낮음 (§37.3) |
| D-39 | (신규) | 아직 열림 | WP9, 낮음 (§37.3) |
| O-47 | (신규) | 아직 열림 | WP4, 매우 낮음 (§37.3) |
| O-48 | (신규) | 아직 열림 | WP3·WP4, 매우 낮음 (§37.3) |
| O-49 | (신규) | 아직 열림 | WP4, 매우 낮음 (§37.3) |
| O-50 | (신규) | 아직 열림 | WP0, 문서 (§37.3) |

갱신 뒤 합계:

- **결함 39건**: 해소 25, 결정됨 9, 아직 열림 5, 사용자 결정 필요 0.
- **관찰 50건**: 해소 10, 결정됨 22, 아직 열림 18, 사용자 결정 필요 0.

### 37.6 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 손실 있는 링크에서의 C3 대조 | 도착 순서로 짝짓는다. 손실이 있으면 건수가 달라 방법을 바꿔야 한다 |
| 공식 A-GRA L1 준수 시험 | 도구가 저장소에 없다(docs/44 §4) |
| docs/46 근거의 코드 식별자·키·WP·계약 절 | 파일 경로와 DEC ID만 확인한다 |
| strike 계획 작업의 승인 흐름 | 기본 MA에 무장 경로가 없다(O-45) |

## 38. 30차: C1 범위 구분(DEC-094)과 점검 이력(DEC-095) (2026-11-18)

wp0-contracts 최신(43bdcac)을 병합한 뒤 표준 점검 도구에 DEC-094·095를 넣었다. 도구 커밋은 7110c67이다. 실제 점검은 다시 돌리지 않았다. D-35·36·39(WP9)와 D-37(WP3) 조치가 먼저다. O-47과 `TRANS_EXT_CMD`는 건드리지 않았다.

### 38.1 C1 범위 구분 (DEC-094)

기체 내부 STD는 목록을 두지 않고 계약에서 도출한다(`qa/conformance/static.py` `contract_scope`). 아래 두 조건을 모두 만족하면 기체 내부다.

- 계약 §3.2 키 표에서 swarm이 아닌 키에만 이름이 나온다. 이름 그대로, `*Command` 같은 끝 맞춤, 또는 이름이 나온 메시지의 필드(중첩 포함, 예: `Scenario` → `EngagementCriteria`)로 나와도 된다.
- §3.3 규칙 중 `swarm/` 키가 든 덩어리에 이름이 나오지 않는다.

Gateway 변환기가 있으면 GCS 경계로 본다. 기체 내부 STD는 C1 상태가 "Gateway 범위 밖(기체 내부)"이고, 변환기가 없어도 실패가 아니다. XSD 이름 확인은 그대로 한다.

실제 계약에서 나온 기체 내부 STD는 EngagementCriteria·SensorCommand·JammerCommand·StrikeCommand·FlightCommand 5종이다. 29차 D-38 대상과 같다.

MissionPlan은 계약만 보면 swarm 밖(`Scenario` 필드)이지만 변환기가 있어 경계로 보고 정보로 적는다. §3.3에 `tx/mp`(DEC-076)를 swarm 키와 잇는 규칙 문장이 없어서다. 계약 문서 보완 후보로 PM에 알린다.

29차 실행 자료를 `--reuse run1 --no-doc`로 다시 판정했다(`qa/out/conformance/qa30_rejudge`, 새 실행이 아님). C1은 통과(실패 0)였고, 다른 항목 판정은 그대로였으며 미분류 실패는 0이었다. 이 재판정은 이력에 남기지 않았다.

### 38.2 점검 이력 (DEC-095)

- `qa/conformance/history.jsonl`: `run.py`가 실행마다 한 줄을 덧붙인다. `--no-doc` 실행은 남기지 않는다. 이미 있는 줄은 고치지 않는다.
- 필드: 날짜, 결과 폴더, 대상 커밋·dirty, 계약 버전, agra_lacal 커밋, 기준 커밋, 도구 커밋, 시드, 반복 수, C1~C7 판정·실패 수·핵심 수치, 발견 ID.
  - 기준 커밋은 그 시점에 docs/44를 마지막으로 바꾼 커밋이다.
  - 도구 커밋은 그 시점에 `qa/conformance/`를 마지막으로 바꾼 커밋이다. 이력 파일은 뺀다.
- `docs/10_architecture/47_conformance_history.md`: `history.py`가 이력과 git 기록으로 만든다. 표는 세 개다.
  - 실행 이력: 바뀐 판정은 굵게 쓰고 이전 판정을 붙인다.
  - 점검 조건 변경 이력: docs/44·qa/conformance 커밋(병합 제외)과 관련 DEC.
  - 발견 추적: 처음 나온 실행, 마지막 재현, 사라진 실행, 상태. 발견 ID는 `findings.py` match 규칙으로 실행 사이에 잇는다.
- 소급 기록: 29차(b80a848, 2026-11-17, `qa/out/conformance/2026-11-17`)를 `result.json`에서 첫 줄로 넣었다. 기준·도구 커밋은 대상 커밋 시점의 git 기록에서 얻었다(aa47dbd, b80a848). 원자료에 없는 값은 '미확인'이다.
- D-38은 다음 실제 점검 실행에서 docs/47 발견 추적에 '해소'로 나온다. 지금은 실행이 1회뿐이라 '재현'이다.

### 38.3 시험

`uv run python -m pytest qa/conformance/tests -q`: 67개 통과.

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-173 | 범위 도출(가상 계약·실제 계약), 기체 내부 STD 실패 아님, scope 없으면 이전 규칙, XSD 이름은 계속 확인, D-38 문구 없어짐 | 통과 |
| TC-QA-174 | 이력 필드, 없는 값 미확인, 덧붙이기만 | 통과 |
| TC-QA-175 | 바뀐 판정 표시, 발견 추적, 발견 모르는 실행 건너뜀, 표 3개 | 통과 |
| TC-QA-176 | result.json 소급, 이력 첫 줄 = 29차 | 통과 |
| TC-QA-177 | 조건 변경 이력(git, 병합 제외) | 통과 |

### 38.4 결함·관찰 현황 갱신

| ID | 이전 상태 | 현재 상태 | 근거 |
|---|---|---|---|
| D-38 | 아직 열림 | 해소 | DEC-094, 7110c67, TC-QA-173. 실제 실행 확인은 다음 점검 |

O-50은 계약 3bc27f5로 `sim/clock/done/*`·`sim/ctrl/cmd`의 Agent 구독이 §3.2에 들어왔다. 도구의 보충 키 중 `swarm/*/rx/**`는 아직 §3.2 패턴으로 덮이지 않는다. 해소 여부는 PM 판단에 맡기고 여기서는 열림으로 둔다.

갱신 뒤 합계:

- **결함 39건**: 해소 26, 결정됨 9, 아직 열림 4, 사용자 결정 필요 0.
- **관찰 50건**: 해소 10, 결정됨 22, 아직 열림 18, 사용자 결정 필요 0.

## 39. 31차 점검: WP9·WP3 수정 뒤 표준 적합성 재점검 (2026-11-18)

wp0-contracts 최신(2ee7ebb)을 병합했다(fast-forward). 들어온 것은 다음과 같다.

- 57cd33b: QA 30차
- 383f597: WP9 D-35·36·39
- f1f632a: WP3 D-37
- a1c8a57: DEC-096, Gateway의 `sim/ctrl/scenario` 구독

작업 트리가 깨끗한 2ee7ebb에서 다음 명령으로 실행했다. 시드는 29차와 같은 20261117이고, 2회 반복했다. 걸린 시간은 155 s다.

`uv run python qa/conformance/run.py --out qa/out/conformance/2026-11-18 --repeat 2`

### 39.1 판정

| 항목 | 29차 | 31차 | 핵심 수치(31차) |
|---|---|---|---|
| C1 | 실패 | **통과** | 실패 0 (D-38: DEC-094로 기체 내부 5종 범위 밖) |
| C2 | 실패 | **통과** | 부정 입력 10종 중 버스로 나감 0 (29차 1, D-35) |
| C3 | 실패 | **통과** | Timestamp 변동 0.00 s (29차 36.43 s, D-36) |
| C4 | 통과 | 통과 | 허용 밖 0 |
| C5 | 실패 | 실패 | 전이 위반 2건(29차 6건). 남은 2건은 O-47 |
| C6 | 실패 | **통과** | 선언 불일치 0 (29차 13, D-39) |
| C7 | 정보 | 정보 | 버스 직접 열기 0, open_bus 6/6 |

- 2회 반복에서 판정과 실패 문구가 수치까지 같았다.
- 미분류 실패는 0이다.
- 끝날 때 멈춘 프로세스는 ext 하나다. STOP 파일로 정상 종료한 것이다.

### 39.2 발견

- **해소:** D-35·D-36·D-37·D-38·D-39. 29차에 나왔고 31차에는 나오지 않았다. docs/47 발견 추적에도 '해소'로 나온다.
  - D-37의 C5 4줄(uav-007·008-fmn-beta REJECTED 뒤 EXECUTING·ACCEPTED)은 사라졌다.
- **재현:** O-47(C5 2줄, uav-006-fmn-lead 첫 보고 CANCELLED·CANCELED), O-48, O-49.
  - O-47과 외부 MA_FlightCommandStatus 전이 표는 사용자 결정 대기다. 도구 전이 표는 그대로 두었다.
- **신규:** 없음.

### 39.3 C4와 DEC-096

C4는 Agent 런타임의 구독·발행만 판정한다. 허용 키는 계약 §3.2 키 표에서 `Agent 런타임` 등 구독자 문구로 읽는다(`judges.agent_allowed`). Gateway 구독은 C4 판정 대상이 아니다. 그래서 DEC-096으로 추가된 Gateway의 `sim/ctrl/scenario` 구독은 도구 수정 없이 실패가 되지 않는다. 키 표의 `sim/ctrl/scenario` 행은 Agent 런타임을 계속 구독자로 적고 있어 Agent 허용에도 변화가 없다.

O-50 관련: 도구의 보충 구독 키 3개 중 `sim/clock/done/*`·`sim/ctrl/cmd`는 이제 §3.2 표로 읽힌다. `swarm/*/rx/**`만 §3.3 근거로 남아 있다.

### 39.4 기록

- `qa/conformance/history.jsonl` 2번째 줄: 2ee7ebb, 기준 9538a3e, 도구 7110c67.
- docs/47과 docs/45를 다시 만들었다.

### 39.5 결함·관찰 현황 갱신

| ID | 이전 상태 | 현재 상태 | 근거 |
|---|---|---|---|
| D-35 | 아직 열림 | 해소 | 383f597, 31차 C2 (§39.1) |
| D-36 | 아직 열림 | 해소 | 383f597, 31차 C3 (§39.1) |
| D-37 | 아직 열림 | 해소 | f1f632a, 31차 C5 (§39.2) |
| D-38 | 해소 | 해소 | 31차 실제 실행에서 확인 |
| D-39 | 아직 열림 | 해소 | 383f597, 31차 C6 (§39.1) |

갱신 뒤 합계:

- **결함 39건**: 해소 30, 결정됨 9, 아직 열림 0, 사용자 결정 필요 0.
- **관찰 50건**: 해소 10, 결정됨 22, 아직 열림 18, 사용자 결정 필요 0.

## 40. 32차 준비: C5 명령 상태 전이를 DEC-097에 맞춤 (2026-11-19)

wp0-contracts 최신(16c4e29)을 병합했다. 9fb27f5(31차 병합)와 da9287c(DEC-097)가 들어 있다. 기준은 docs/44 C5 "명령 상태" 행이다. 도구 커밋은 fd1b8e1이다. 실제 재점검은 하지 않았고 이력에도 남기지 않았다. 재점검은 WP9 수정이 병합된 뒤 PM이 요청한다.

### 40.1 바꾼 전이 표 (`qa/conformance/judges.py`)

| 표 | 첫 보고 | 전이 | 끝 상태 | 끝 상태 뒤 반복 |
|---|---|---|---|---|
| 외부 MA_FlightCommandStatus | RECEIVED·ACCEPTED·REJECTED·CANCELED | RECEIVED → ACCEPTED·REJECTED·CANCELED | ACCEPTED·REJECTED·CANCELED | **실패** |
| 내부 FlightCommandStatus | ACCEPTED·EXECUTING·REJECTED·**CANCELLED** | 그대로 | 그대로 | 허용 |
| 내부 TaskStatus, 외부 MA_TaskStatus | 그대로 | 그대로 | 그대로 | 허용 |

`check_sequence`는 같은 상태 반복을 허용한다. 변화 보고 재송신을 위반으로 보지 않기 위해서다.

DEC-097은 "같은 CommandID에 그 뒤 보고가 있으면 실패"라고 적는다. 같은 상태인지는 따로 말하지 않는다. 그래서 외부 명령 상태 표만 끝 상태 뒤 같은 상태 반복도 실패로 본다. 실패 문구는 "끝 상태 뒤 반복"이다(`TABLES` 셋째 값 `strict_terminal`). 끝 상태가 아닌 반복(RECEIVED → RECEIVED)과 다른 표의 반복은 이전처럼 허용한다. docs/45 C5 절에 표마다 이 규칙을 적는다.

TC-QA-168의 통과 예시 하나를 DEC-097에 맞게 바꿨다. 외부 `ACCEPTED → CANCELED`는 이제 위반이라 `RECEIVED → ACCEPTED`로 고쳤다.

### 40.2 미리보기 (원자료 재판정, `--reuse --no-doc`)

`qa/out/conformance/qa32_preview_<날짜>_run1·run2`에 두었다. run1·run2의 판정이 같았고 미분류 실패는 0이다.

| 원자료 | C1 | C2 | C3 | C4 | C5 | C6 | C7 | C5 위반 |
|---|---|---|---|---|---|---|---|---|
| 29차 (b80a848) | 통과 | 실패 | 실패 | 통과 | 실패 | 실패 | 정보 | 10건: D-37 4, D-40 6 |
| 31차 (2ee7ebb, 현재 Gateway) | 통과 | 통과 | 통과 | 통과 | 실패 | 통과 | 정보 | 6건: D-40 6 |

- O-47의 두 줄(uav-006-fmn-lead 첫 보고 CANCELLED·CANCELED)은 두 원자료 모두에서 나오지 않는다.
- 현재 Gateway에서 새 규칙으로 나오는 실패는 외부 MA_FlightCommandStatus 6건이다.
  - ACCEPTED 뒤 CANCELED 5건: uav-001·009·010·011-task-1, uav-011-task-2. 내부 CANCELLED가 외부로 나간다.
  - ACCEPTED 반복 1건: uav-010-task-2.
  - DEC-097의 "끝 상태를 보낸 뒤 그 ID의 상태를 더 보내지 않는다"에 어긋난다.
- 이 6건을 발견 D-40(가칭, WP9, 낮음)으로 `findings.py`에 등록했다. ID는 PM이 정한다.
  - 29차에도 같은 6건이 있었다. 이전 표에서는 ACCEPTED 뒤 CANCELED가 허용이었고 ACCEPTED 반복은 반복 허용으로 넘어갔다.

### 40.3 시험

`uv run python -m pytest qa/conformance/tests -q`: 75개 통과.

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-179 | 외부 명령 상태 표가 DEC-097과 같음, 허용 순서 통과, 끝 상태 뒤 다른 상태 실패 | 통과 |
| TC-QA-180 | 외부 명령 상태는 끝 상태 뒤 같은 상태 반복도 실패. 다른 표와 끝 상태가 아닌 반복은 허용 | 통과 |
| TC-QA-181 | 내부 FlightCommandStatus 첫 보고 CANCELLED 허용(그 뒤는 실패), O-47 문구 없어짐, D-40 분류가 D-37과 겹치지 않음 | 통과 |

### 40.4 결함·관찰 현황 갱신

| ID | 이전 상태 | 현재 상태 | 근거 |
|---|---|---|---|
| O-47 | 아직 열림 | 해소 | DEC-097, fd1b8e1, TC-QA-181. 실제 실행 확인은 다음 점검 |
| D-40 (가칭) | (신규) | 아직 열림 | WP9, 낮음 (§40.2, 원자료 재판정) |

갱신 뒤 합계:

- **결함 40건**: 해소 30, 결정됨 9, 아직 열림 1, 사용자 결정 필요 0.
- **관찰 50건**: 해소 11, 결정됨 22, 아직 열림 17, 사용자 결정 필요 0.

## 41. 32차 점검: DEC-097 Gateway 수정 뒤 표준 적합성 재점검 (2026-11-19)

wp0-contracts 최신(b763a74)을 병합했다. ee7aad2(WP9 IMP-GW-032)와 095abb3(32차 준비 병합)가 들어 있다.

실행 전에 docs/47 발견 추적에 '사이 조건 변경' 열을 더해 커밋했다(e91a5fe). 작업 트리가 깨끗한 e91a5fe에서 다음 명령으로 실행했다. 시드는 29·31차와 같은 20261117이고, 2회 반복했다. 걸린 시간은 171 s다.

`uv run python qa/conformance/run.py --out qa/out/conformance/2026-11-19 --repeat 2`

실행 뒤에 '해소 원인' 열과 D-40 조치 문구를 더하고(a7ee4fd) docs/47을 다시 만들었다(`history.py build`, 이력 줄 추가 없음). 판정에는 영향이 없다.

### 41.1 판정

| 항목 | 31차 | 32차 | 핵심 수치(32차) |
|---|---|---|---|
| C1 | 통과 | 통과 | 실패 0 |
| C2 | 통과 | 통과 | 수신 9312건·실패 0, 부정 입력 버스로 나감 0 |
| C3 | 통과 | 통과 | Timestamp 변동 0.00 s |
| C4 | 통과 | 통과 | 허용 밖 0 |
| C5 | 실패 | **통과** | 전이 위반 0건, 승인 필요 4건 중 위반 0 |
| C6 | 통과 | 통과 | 선언 불일치 0 |
| C7 | 정보 | 정보 | 버스 직접 열기 0, open_bus 6/6 |

- 2회 반복에서 판정과 실패 문구가 같았다.
- 미분류 실패는 0이다.
- 띄운 프로세스 7개는 모두 끝났다(PID로 확인). ext는 STOP 파일로 정상 종료했다.

### 41.2 발견

- **해소:** D-40. ID를 정식으로 쓴다.
  - 32차 준비(§40.2)의 원자료 재판정에서 나온 외부 MA_FlightCommandStatus의 ACCEPTED 뒤 보고 6건이 나오지 않았다. 5건은 CANCELED, 1건은 ACCEPTED 반복이었다.
  - 조치는 IMP-GW-032(ee7aad2)다.
  - D-40은 기록된 실행(1·2차 이력 줄)에 발견으로 남지 않았다. 당시 도구에 D-40이 없었기 때문이다. 그래서 docs/47 발견 추적 표가 아니라 그 아래 "기록된 실행에서 나온 적 없는 발견"에 나온다.
- **해소:** O-47. 실행 3에서 사라졌다.
  - docs/47 '사이 조건 변경'은 `fd1b8e1` 도구, `da9287c` 기준(DEC-097), `e91a5fe` 도구다.
  - '해소 원인'은 '기준 변경(DEC-097 `da9287c`)'이다.
- **재현:** O-48, O-49. 둘 다 C4 정보성 관찰이다.
- **신규:** 없음.

### 41.3 docs/47 해소 원인 열

발견의 조치 문구(`findings.py` resolution)에 적힌 DEC가 마지막 재현 실행과 사라진 실행 사이 기준 커밋의 DEC와 겹치면 '기준 변경'으로 적는다. 아니면 '제품 변경'이다.

| 발견 | 해소 원인 |
|---|---|
| D-35·36·37·39 | 제품 변경 |
| D-38 | 기준 변경(DEC-094 `9538a3e`) |
| O-47 | 기준 변경(DEC-097 `da9287c`) |

### 41.4 시험

`uv run python -m pytest qa/conformance/tests -q`: 78개 통과.

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-182 | 두 실행 사이 조건 변경 커밋(git, 병합 제외)과 기준 DEC. 해소 원인 기준 변경·제품 변경·미확인. 기록되지 않은 발견 목록 | 통과 |
| TC-QA-183 | 실제 재점검 2회(§41.1) | 측정 |

### 41.5 결함·관찰 현황 갱신

| ID | 이전 상태 | 현재 상태 | 근거 |
|---|---|---|---|
| D-40 | 아직 열림 | 해소 | ee7aad2(IMP-GW-032), 32차 C5 (§41.2) |
| O-47 | 해소 | 해소 | 32차 실제 실행에서 확인 |

갱신 뒤 합계:

- **결함 40건**: 해소 31, 결정됨 9, 아직 열림 0, 사용자 결정 필요 0.
- **관찰 50건**: 해소 11, 결정됨 22, 아직 열림 17, 사용자 결정 필요 0.

## 42. 33차 점검: 계약 0.20.0(DEC-098 모의 시각 기준) 뒤 표준 적합성 재점검 (2026-11-20)

wp0-contracts 최신(4185d7f)을 병합했다(fast-forward). 들어온 것은 다음과 같다.

- e872a09: 계약 0.20.0, `RunSpec.epoch_utc_us`
- 553e539: WP7 `run.epoch_utc`
- a16c074: WP9, UCI 시각 기준 = 시나리오 epoch
- 38f05d3: WP1 Core, 적재 때 epoch를 채움

C3에 DEC-098 확인을 더해 커밋했다(cc8ddcc). 작업 트리가 깨끗한 cc8ddcc에서 다음 명령으로 실행했다. 시드는 20261117이고, 2회 반복했다. 걸린 시간은 171 s다.

`uv run python qa/conformance/run.py --out qa/out/conformance/2026-11-20 --repeat 2`

실행 뒤에 docs/47 실행 이력에 계약 버전 열을 더했다(a658f3d, 문서 생성만).

### 42.1 실행 준비에서 생긴 일

- 처음 실행은 시나리오 변환에서 멈췄다(`RunSpec has no "epoch_utc_us" field`).
  - 원인: `api/python/src/swarm/v1/*_pb2.py`가 git 밖 생성물인데 0.20.0 proto로 다시 만들지 않았다.
  - `uv run python scripts/gen_proto.py`로 다시 만들었다. 프로세스는 하나도 뜨지 않았다.
- 두 번째 실행에서 C3가 실패했다. `sim/ctrl/scenario`의 `epoch_utc_us`가 0이었다.
  - 원인: 점검 하네스는 `build/msvc-release`의 Core를 쓰는데(`harness_run.py` `h.BUILD`), msvc-debug만 다시 빌드했다. release Core에는 IMP-CORE-031이 없었다.
  - 이 실행의 이력 줄은 커밋 전에 되돌렸다. 낡은 빌드로 얻은 판정이라 실행 이력으로 남기지 않는다. 원자료는 `qa/out/conformance/2026-11-20_stale_release`에 두었다.
  - msvc-release를 Zenoh 1.10.2(`CMAKE_PREFIX_PATH=C:/dev/zenoh`, `SWARM_BUS_WITH_ZENOH=ON`)로 다시 빌드하고 다시 실행했다.
- 이 실행에서도 Gateway epoch_changed는 0이었다. 시나리오 epoch가 0이라 기준을 정하지 못했고, 첫 메시지 기준(`no scenario epoch yet`)에 머물렀다. 그래서 확인 (b)만으로는 시각 기준 잘못을 잡지 못한다. 확인 (a)가 함께 있어야 한다.

### 42.2 판정

| 항목 | 32차 | 33차 | 핵심 수치(33차) |
|---|---|---|---|
| C1 | 통과 | 통과 | 실패 0 |
| C2 | 통과 | 통과 | 수신 9311건·실패 0 |
| C3 | 통과 | 통과 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s, epoch 차 0.000000 s, epoch_changed 0 |
| C4 | 통과 | 통과 | 허용 밖 0 |
| C5 | 통과 | 통과 | 전이 위반 0건 |
| C6 | 통과 | 통과 | 선언 불일치 0 |
| C7 | 정보 | 정보 | 버스 직접 열기 0, open_bus 6/6 |

- 2회 반복에서 판정과 실패 문구가 같았다.
- 미분류 실패는 0이다.
- 띄운 프로세스 7개는 모두 끝났다(PID로 확인).
- 발견은 O-48·O-49만 재현했다(C4 정보성). 해소·신규는 없다.

### 42.3 C3 시각 기준 확인 (DEC-098)

| 확인 | 기준 | run1 | run2 |
|---|---|---|---|
| (a) UCI Timestamp − 모의 시각 = `sim/ctrl/scenario` epoch_utc_us | 차 ≤ 0.5 s (기존 C3 `ts_spread_s`) | 2030건, 최대 차 2.4e-7 s, epoch 1795139595984765 | 같은 판정, epoch 1795139678716424 |
| (b) Gateway epoch_changed | 0 | 0 (epoch_set 1) | 0 (epoch_set 1) |

- Core 로그 첫 줄: `epoch_utc_us=… (wall clock)`. 시나리오에 값이 없어 적재 때 벽시계로 채웠다.
- Gateway 로그: `UCI time = 2026-11-20T01:53:15.984765Z + sim time (scenario epoch)`. `no scenario epoch yet` 경고는 없다.
- 실행마다 epoch가 다르다(벽시계로 채움). 반복 비교는 수치를 빼고 비교하므로 판정에는 영향이 없다.

도구 변경은 다음과 같다.

- 관측기가 `sim/ctrl/scenario`를 구독해 epoch 값이 바뀔 때마다 `obs.json` `scenario_epochs`에 남긴다.
- Gateway 카운터는 `gw1.json`에서 읽는다.
- Gateway 로그의 기준 관련 줄(`no scenario epoch yet`, `UCI time base changed`)을 함께 싣는다.
- 33차 이전 원자료에는 epoch 기록이 없다. 이런 원자료는 이 확인을 건너뛰고 정보로 적는다. 32차 원자료 재판정은 C3 통과다(`qa/out/conformance/qa33_rejudge32`).

### 42.4 기동 순서와 epoch_changed

하네스는 CAL Server → Logger → Datalink → Agent → Gateway → 외부 클라이언트 → 관측기 → Core 순으로 띄운다. Gateway가 Core보다 먼저 뜬다. 그래도 epoch_changed는 0이었다.

- Core는 적재 직후, 첫 틱 전에 `sim/ctrl/scenario`를 발행한다. lockstep 준비 대기 중에는 1초마다 다시 발행한다.
- Gateway가 첫 버스 메시지(`swarm/<gcs>/rx/**`)를 받는 것은 기체가 보고를 시작한 뒤, 즉 첫 틱 뒤다.
- 그래서 Gateway는 첫 메시지보다 시나리오를 먼저 받아 'scenario' 기준으로 정한다(epoch_set 1).

epoch_changed가 0이 아닐 수 있는 경우는 다음과 같다.

- Gateway가 Core의 마지막 재발행 뒤(실행 중)에 붙는 경우: 첫 메시지 기준으로 시작한다. Core는 실행 중에 시나리오를 다시 발행하지 않으므로 기준이 바뀌지 않는다. epoch_changed는 0인 채로 기준만 틀린다. (a)가 이를 잡는다.
- 실행 중 새 시나리오 적재·Reset: epoch가 바뀌면 epoch_changed가 1 이상이 된다. 의도된 변경이다.

결론: 지금 하네스의 기동 순서는 바꿀 필요가 없다. 기준 문서 보완이 필요한 점은 아래 PM 전달 사항에 적었다.

### 42.5 PM에게 넘기는 것 (docs/44, QA는 고치지 않음)

- docs/44 C3 행에 DEC-098 확인 두 가지를 적어야 한다. (a) Timestamp − 모의 시각 = `sim/ctrl/scenario` epoch_utc_us, 허용 오차 0.5 s. (b) Gateway epoch_changed 0.
- (b)는 (a)와 함께 써야 한다는 문구가 필요하다. 시나리오 epoch가 0이거나 Gateway가 실행 중에 붙으면 (b)는 0이어도 기준이 틀릴 수 있다.
- 점검 전 빌드 조건: 하네스는 msvc-release Core를 쓴다. 계약 proto가 바뀌면 `scripts/gen_proto.py`도 다시 돌려야 한다. docs/44 §5 실행 절차에 적을지는 PM이 정한다.

### 42.6 시험

`uv run python -m pytest qa/conformance/tests -q`: 85개 통과.

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-184 | (a) epoch 일치·불일치, 관측 0건·값 0 실패, 값 여럿이면 마지막 값과 비교하고 정보, 33차 이전 원자료는 건너뜀 | 통과 |
| TC-QA-185 | (b) epoch_changed 0 통과·1 이상 실패·카운터 없음 실패, C3 결과와 docs/45 표 행 | 통과 |
| TC-QA-186 | 실제 재점검 2회(§42.2) | 측정 |

### 42.7 결함·관찰 현황

변화 없음. 결함 40건은 해소 31, 결정됨 9, 아직 열림 0이다. 관찰 50건은 해소 11, 결정됨 22, 아직 열림 17이다.

## 43. 34차 점검: O-50 계약 수정과 WP2·WP7 병합 뒤 표준 적합성 재점검 (2026-11-22)

wp0-contracts 최신(a26d731)을 병합했다(fast-forward). 들어온 것은 다음과 같다.

- 42c7e06: 계약 §3.2 `swarm/<dst>/rx/<iface>/<msg>` 구독자 칸에 Agent 런타임의 `swarm/<dst>/rx/**` 구독을 적었다(O-50, 계약 0.20.0 유지).
- a2aa607: DEC-099. A-GRA L1 DDS 요구에 맞춘 미들웨어 변경은 보류하고 DEC-002를 유지한다. docs/44 기준 커밋이 이 커밋이 됐다.
- 8eed0e4: docs/44 C3 시각 기준(DEC-098)과 §5 점검 전 빌드 조건.
- ebd5ccf(WP2 IMP-DYN-010), 7bd0fa7(WP7 IMP-LOG-013 골든 해시), e4c96ca(WP7 IMP-LOG-014 mingw 링크), a26d731(§7.2 mcap 2.2.0 태그).

이번에 바뀐 코드는 dynamics와 logger(빌드·시험)뿐이다. Gateway·Agent·algorithms·UI는 바뀌지 않았다.

실행 준비는 다음과 같다.

- `uv run python scripts/gen_proto.py`로 생성 코드를 다시 만들었다(12개).
- msvc-release를 다시 빌드했다. 오류 0, `SWARM_BUS_WITH_ZENOH=ON`이다. Core는 바뀐 소스가 없어 다시 링크되지 않았다(33차 빌드 그대로, IMP-CORE-031 포함).
- O-50 도구 변경을 커밋했다(0d70268, §43.2). 작업 트리가 깨끗한 0d70268에서 다음 명령으로 실행했다. 시드는 20261117이고, 2회 반복했다. 걸린 시간은 159 s다.

`uv run python qa/conformance/run.py --out qa/out/conformance/2026-11-22 --repeat 2`

### 43.1 판정

| 항목 | 33차 | 34차 | 핵심 수치(34차) |
|---|---|---|---|
| C1 | 통과 | 통과 | XSD 860(MA_ 179), 대응 UCI 23, 실패 0 |
| C2 | 통과 | 통과 | 수신 9311건·실패 0, 부정 입력 10종 중 버스로 나감 0 |
| C3 | 통과 | 통과 | 위치 2030쌍 최대 차 0 rad, Timestamp 변동 0.00 s, epoch 차 0.000000 s, epoch_changed 0 |
| C4 | 통과 | 통과 | 구독 12·발행 125키, 허용 밖 0, 보충 허용 키 없음 |
| C5 | 통과 | 통과 | 전이 위반 0건, 승인 필요 4건 중 위반 0 |
| C6 | 통과 | 통과 | 선언 불일치 0, /tap 불일치 0 |
| C7 | 정보 | 정보 | 버스 직접 열기 0, open_bus 6/6 |

- 2회 반복에서 판정과 실패 문구(수치 제외)가 같았다.
- 미분류 실패는 0이다.
- 띄운 프로세스 7개(logger·datalink·agent·core·calsrv·gateway.1·ext)는 모두 끝났다. 끝난 뒤 PID로 확인했다. agent의 PID 23504는 다른 bash.exe가 다시 쓰고 있었다(번호 재사용, 점검 프로세스 아님).
- C3 epoch는 run1 1795329758100470, run2 1795329831972724이다. 두 회 모두 Gateway 카운터는 epoch_set 1·epoch_changed 0이고, `no scenario epoch yet` 줄은 없다.
- 발견은 O-48·O-49만 재현했다(C4 정보성). 신규는 없다.
- 기록: history.jsonl 5번째 줄, docs/45·docs/47 다시 생성. docs/47 실행 이력 5번 행의 기준 커밋은 a2aa607, 도구 커밋은 0d70268이다.

### 43.2 O-50: 계약 수정 확인과 SUPPLEMENT_SUB

계약 §3.2 93행은 다음과 같다. 수정을 확인했다.

`swarm/<dst>/rx/<iface>/<msg>` 구독: "수신 엔티티의 Agent 런타임(자기 기체 `swarm/<dst>/rx/**`로 구독, DEC-044 개수 확인 단위), UI(GCS), Gateway(GCS 쪽)"

`SUPPLEMENT_SUB`의 `swarm/*/rx/**`를 다음과 같이 검토했다.

- `agent_allowed`는 구독자 칸을 읽는다. "수신 엔티티의 Agent 런타임"이 `AGENT_WORDS`에 걸려 이 행은 Agent 구독 행이 된다.
- 하지만 허용 패턴은 표의 키(`swarm/<dst>/rx/<iface>/<msg>`)에서만 만들었다. 그 패턴 `swarm/*/rx/*/*`는 Agent가 실제로 연 `swarm/*/rx/**`(`agent/src/swarm_agent/runtime.py:302`)를 덮지 않는다. `**`는 임의 길이라서 두 마디 패턴 안에 들지 않는다.
- 그래서 계약만 고쳐서는 보충 항목을 뺄 수 없었다. 빼면 C4가 "Agent 구독 swarm/*/rx/**: 허용 키 밖"으로 실패한다.

도구를 다음과 같이 바꿨다(0d70268).

- `parse_contract_keys`가 구독자 칸의 백틱 키 표현식도 `sub_keys`로 읽는다.
  - 표 키와 첫 마디가 같은 것만 읽는다.
  - 그래서 `sim/ctrl/cmd` 칸의 `set_params`(키가 아님)처럼 다른 글은 읽지 않는다.
- `agent_allowed`는 Agent 구독 행의 `sub_keys`를 허용 구독 키로 더한다. 근거 칸은 "§3.2 `swarm/<dst>/rx/<iface>/<msg>` 구독자 칸의 구독 키 `swarm/*/rx/**`"이다.
- `SUPPLEMENT_SUB`는 빈 목록이 됐다.
  - 나머지 두 항목 `sim/clock/done/*`·`sim/ctrl/cmd`는 30차부터 §3.2 구독자 칸으로 덮였다(§38.4).
  - 이번에 셋 다 없앴다. 보충 장치는 남겨 두었다. 계약과 본문이 다시 어긋나면 근거와 함께 쓴다.
- docs/45 C4 허용 키 문구는 "§3.2의 Agent 행과 그 구독자 칸에 적힌 구독 키, 보충 없음"이다.

다시 확인했다.

- 33차 원자료(run1·run2)를 새 도구로 재판정했다(`--reuse --no-doc`, `qa/out/conformance/qa34_rejudge33_run1`·`_run2`). C4는 통과이고 허용 밖은 0이다.
- 34차 실제 실행도 C4 통과다.

O-50은 **해소**로 바꾼다(`findings.py`에 조치 기록).

- O-50은 match 규칙이 없는 문서 관찰이다. 그래서 docs/47 발견 추적표에는 나오지 않는다. "기록된 실행에서 나온 적 없는 발견" 목록에 그대로 남는다(D-40과 같은 경우, §41.3).

O-49와의 관계는 다음과 같다.

- 계약은 이제 "자기 기체 `swarm/<dst>/rx/**`로 구독"이라고 적는다. Agent는 엔티티 자리를 `*`로 열어 구독한다. 그래서 gcs-01 수신도 받는다(O-49).
- 도구는 `<dst>`를 `*`로 바꿔 판정하므로 통과다. 다만 계약 문구와 구독 범위 사이의 차이는 O-49로 계속 남는다.
- O-49는 아직 열림, WP4, 매우 낮음 그대로다.

### 43.3 docs/44 C3 기준과 33차 전달 사항(§42.5)

| §42.5 전달 사항 | docs/44(8eed0e4 이후) | 맞음 |
|---|---|---|
| (a) Timestamp − 모의 시각 = `sim/ctrl/scenario` epoch_utc_us, 허용 0.5 s | C3 표 "시각 기준 (DEC-098)" 행: "UCI Timestamp − 모의 시각 = `sim/ctrl/scenario`의 `run.epoch_utc_us` (허용 오차 0.5 s)" | 맞음 |
| (b) Gateway epoch_changed 0 | 같은 행: "Gateway `epoch_changed` 카운터 0" | 맞음 |
| (b)는 (a)와 함께 써야 한다는 문구 | 같은 행에 두 확인을 함께 적었다. "epoch 관측 0건이거나 값이 0이면 실패"도 더했다. "(b)는 (a)와 함께 판정" 같은 명시 문구와 Gateway가 실행 중에 붙는 경우의 이유는 없다 | 부분 |
| 점검 전 빌드 조건(msvc-release, gen_proto) | §5 첫 항목: "점검 전에 msvc-release Core를 빌드한다. 계약 proto가 바뀌었으면 `scripts/gen_proto.py`로 생성 코드를 다시 만든다." | 맞음 |

도구도 docs/44 행과 같다.

- `judges.judge_epoch`는 관측 0건과 값 0을 실패로 둔다.
- (a)와 (b)를 모두 C3 실패 조건으로 본다.

판정에는 차이가 없다. 남은 것은 문구 하나다. PM 전달 사항으로 적었다(§43.5).

### 43.4 시험

`uv run python -m pytest qa/conformance/tests -q`: 87개 통과.

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-187 | §3.2 구독자 칸의 구독 키(`swarm/<dst>/rx/**`)를 허용 구독 키로 읽는다. 첫 마디가 다른 키, 키가 아닌 글, Agent가 구독자가 아닌 행은 읽지 않는다. 칸에서 지우면 `swarm/*/rx/**`가 덮이지 않는다 | 통과 |
| TC-QA-188 | 실제 계약 §3.2만으로 Agent 구독 키 표현식(`swarm/*/rx/**`, `sim/ctrl/cmd`, `sim/clock/done/*`, `sim/clock/tick`, `sim/ctrl/scenario`)이 모두 허용된다. `SUPPLEMENT_SUB`는 비어 있다 | 통과 |
| TC-QA-189 | 실제 재점검 2회(§43.1) | 측정 |

### 43.5 PM에게 넘기는 것 (QA는 고치지 않음)

- docs/44 C3 "시각 기준 (DEC-098)" 행에는 "(b)는 (a)와 함께 판정한다"는 명시 문구가 없다. 판정과 도구에는 영향이 없다. 넣는다면 이유도 한 줄 적는다. Gateway가 실행 중에 붙으면 epoch_changed는 0이어도 첫 메시지 기준으로 틀릴 수 있다(§42.4).
- O-49(WP4): 계약 §3.2는 이제 Agent가 "자기 기체" `swarm/<dst>/rx/**`를 구독한다고 적는다. Agent 런타임은 `swarm/*/rx/**`로 구독한다. 둘 중 하나를 고를 일이다. Agent가 맡은 기체별로 구독을 좁히거나, 계약 문구가 와일드카드 구독을 허용하게 한다. 지금 판정에는 영향이 없다.

### 43.6 결함·관찰 현황 갱신

| ID | 이전 | 이후 | 근거 |
|---|---|---|---|
| O-50 | 아직 열림 | 해소 | 계약 42c7e06, 도구 0d70268(SUPPLEMENT_SUB 비움), 34차 C4 통과 (§43.2) |

열린 관찰 17건 중 나머지 16건은 바뀌지 않았다. 이번 병합에는 해당 WP(WP1·WP3·WP4·WP5·WP9)의 코드 변경이 없다.

- **결함 40건**: 해소 31, 결정됨 9, 아직 열림 0, 사용자 결정 필요 0.
- **관찰 50건**: 해소 12, 결정됨 22, 아직 열림 16, 사용자 결정 필요 0.

## 44. 35차 측정: DEC-100(Agent 기체별 구독) 뒤 P1 성능 재측정 (2026-11-22~23)

wp0-contracts 11a0668을 병합했다(fast-forward). 들어온 것은 다음과 같다.

- 59ea12d: 계약 0.21.0. Agent 기체별 구독, 엔티티 자리 와일드카드 금지(DEC-100).
- a071b58: WP3 IMP-AGT-052. Agent 구독을 기체마다 연다. 100대면 기체당 7개(onboard 6 + `swarm/<id>/rx/**`)로 700개, 공통 키를 더하면 705개다. 전에는 와일드카드 12개였다(IMP-AGT-043).
- 0faf629: docs/44 C3 문구(QA 34차 §43.5 반영).

측정 빌드는 다음과 같다.

- 제품 코드는 11a0668이다. QA 도구는 88bcc36(묶음 a), ba080bc(묶음 b)다. 둘 사이에 바뀐 것은 측정 드라이버뿐이다.
- 빌드: msvc-release, `SWARM_REQUIRE_ZENOH=ON`, `SWARM_BUS_WITH_ZENOH=ON`, Zenoh 1.10.2. C++ 소스는 바뀌지 않아 ninja가 다시 빌드하지 않았다(no work to do).
- `scripts/gen_proto.py`로 생성 코드를 다시 만들었다(12개).
- 측정 중에 병합된 05a99e3(DEC-101~104)은 넣지 않았다.

판정 방식은 DEC-086(2)다. 조건은 다음과 같다.

- 3-DoF 100대 waypoint, lockstep 최대 배속, Agent 1개, 긴 창 7,500 프레임.
- 서로 다른 시간대 2묶음, 묶음마다 6회.
- 묶음 드라이버 `qa/perf_p1_batch.py`가 4구성을 같은 회차 순서로 돌린다: Logger 켬 기본(판정), Logger 끔 기본(짝), Logger 켬 P 고정, Logger 끔 P 고정(교차 확인).
- 각 묶음 앞에서 다른 시뮬레이터 프로세스가 30 s 동안 없음을 확인했다. 측정 동안 겹침 기록은 모든 묶음에서 0건이다.
- 비교 기준은 P1 완료 때(DEC-087) QA 26차 값(§34)이다. 26차 원자료를 같은 요약 도구로 다시 읽으면 12.43·13.52·12.27·13.00배가 그대로 나온다(`qa/out/perf_f/summary_qa35.json`).

### 44.1 결론

- **규칙대로의 판정(묶음 a + 묶음 b, 12회 중앙값): 통과.** 하지만 여유가 거의 없다.
  - Logger 켬 기본은 **10.21배(1.96 ms)**다.
  - 10배 기준(2.00 ms)까지 0.04 ms(2%)가 남는다.
  - 낱회 12회 중 6회가 10배 아래다. 그 가운데 4회는 E 코어 회차이고, 2회는 E 코어가 아닌 회차(9.12·9.67배, 묶음 b)다.
- **묶음 b는 PC 상태가 측정 조건과 달랐다.**
  - Windows 검색 색인(SearchIndexer)이 1시간 반 넘게 논리 코어 하나를 계속 썼다.
  - 측정 중 시스템 CPU는 11~30%였다. 묶음 a는 7~12%였다.
  - 판정 구성 6회 중 4회가 E 코어 회차였고, E 코어가 아닌 회차도 9.1~10.3배로 느렸다.
- **조용한 상태의 값은 11.15배(1.79 ms)다.**
  - 묶음 a 6회와 b_partial 4회를 합친 10회 중앙값이다. b_partial은 3.4시간 뒤 23:46에 시작해 세션 종료로 끊긴 묶음이다.
  - 10배까지 0.21 ms(10%)가 남는다.
  - 낱회 10회가 모두 10.76배 이상이고, E 코어 회차는 0회다.
  - b_partial이 4회뿐이라 DEC-086(2)의 "묶음마다 6회"는 채우지 못했다.
- **DEC-087 대비 회귀량.** 조용한 상태 기준이다.
  - Logger 켬: 1.61 → 1.79 ms(+0.18 ms, 묶음 a만 보면 +0.20 ms).
  - Logger 끔: 1.48 → 1.61 ms(+0.13 ms).
  - Logger 비용(같은 회차 짝): 0.10 → 0.17~0.21 ms.
  - WP3 자체 측정(Logger 켬 1.786 ms, 11.20배)과 맞는다.
- **원인 계측(§44.4).**
  - 구독 수가 늘면 회귀가 나오는 곳은 Agent가 아니라 발행 쪽이다. Core CPU는 그대로이고, Datalink와 Logger의 CPU가 늘었다.
  - put 한 번 비용을 쟀다. 상대 세션이 기체별 구독 705개를 열면, 구독과 맞는 `swarm/<v>/rx/...` put이 4.4 → 30.8 µs가 된다.
  - 거기에 `**` 구독(Logger)이 함께 있으면, 구독과 맞지 않는 `link/.../state` put도 4.3 → 8.8 µs가 된다.

### 44.2 판정표

배속(배), 괄호는 프레임 시간(ms). `E`는 E 코어 회차(시스템 CPU의 40% 넘게가 논리 코어 16~31, O-42)다.

| 구성 | 묶음 a (11-22 20:17~20:24) | 묶음 b (11-23 10:34~10:45, 색인 부하) | 12회 중앙값 | E 코어 회차 제외 |
|---|---|---|---|---|
| **Logger 켬, 기본 (판정)** | 11.16, 11.07, 11.08, 11.34, 10.94, 10.76 → 11.08 (1.806) | 3.62E, 9.12, 9.67, 4.03E, 4.48E, 3.75E → 4.26 | **10.21 (1.96)** | 11.01 |
| Logger 끔, 기본 (짝) | 12.26, 12.40, 12.66, 12.33, 12.45, 12.42 → 12.41 (1.612) | 3.80E, 8.86E, 11.14, 4.50E, 4.23E, 3.68E → 4.36 | 11.70 (1.71) | 12.40 |
| Logger 켬, P 고정 | 11.18, 11.22, 11.33, 11.40, 11.23, 11.00 → 11.22 (1.782) | 10.23, 10.22, 10.07, 10.28E, 9.97E, 10.28 → 10.23 | 10.64 (1.88) | 11.09 |
| Logger 끔, P 고정 | 12.37, 12.56, 12.51, 12.52, 12.51, 12.52 → 12.52 (1.598) | 9.82, 11.32E, 10.00E, 9.68E, 10.27E, 10.20E → 10.10 | 11.84 (1.69) | 12.51 |

조용한 상태 묶음 b_partial(11-22 23:46~23:51, 시스템 CPU 8~11%, E 코어 0회)의 값은 다음과 같다.

- Logger 켬 기본: 11.61, 11.28, 11.40, 11.15.
- Logger 끔: 12.51, 12.49, 12.60.
- P 고정 Logger 켬: 11.28, 11.26, 10.78.
- P 고정 Logger 끔: 12.38, 12.65, 12.44.

| 비교 (Logger 켬 기본) | 프레임 시간 | DEC-087 대비 | 10배(2.00 ms)까지 여유 |
|---|---|---|---|
| DEC-087 (26차, 6회) | 1.61 ms (12.43배) | — | 0.39 ms (19%) |
| 35차 묶음 a (6회) | 1.806 ms (11.08배) | +0.20 ms | 0.19 ms (10%) |
| 35차 a + b_partial (조용한 10회) | 1.79 ms (11.15배) | +0.18 ms | 0.21 ms (10%) |
| 35차 a + b (규칙대로 12회) | 1.96 ms (10.21배) | +0.35 ms | 0.04 ms (2%) |

같은 회차 Logger 비용(켬 − 끔, E 코어 아닌 짝)은 다음과 같다.

- 기본: 묶음 a 0.21 ms(6쌍), a + b_partial 0.17 ms(9쌍).
- P 고정: 0.18 ms(9쌍).
- 26차는 0.10 ms였다.

### 44.3 측정에서 생긴 일

- 첫 묶음 b(11-22 23:46)는 이 세션이 끝나면서 판정 구성 4회째 뒤에 끊겼다. `qa/out/perf_g/b_partial`에 두었다.
- 다시 돌린 묶음 b(11-23 09:19)는 쓰지 않는다. `qa/out/perf_g/b_busy`에 두었다.
  - PC가 깨어난 직후라 SearchIndexer(약 90%), 사용자 프로그램 CSV Plot Maker(약 100%), Defender가 돌고 있었다. 시스템 CPU가 14~32%였다.
  - 24회 중 18회가 E 코어 회차였다.
  - 마지막 회차는 Zenoh가 TCP 포트 49461을 열지 못해(os error 10013) Agent·Core가 시작하지 못했다. 측정 포트 49000번대가 Windows 임시 포트 범위(49152~)와 겹친다.
- 그래서 드라이버를 고쳤다(ba080bc).
  - 묶음 시작 조건에 "시스템 CPU ≤ 5%가 30 s"를 더했다.
  - 회차 동안 측정 밖 상위 CPU 프로세스를 5 s마다 `<묶음>_load.txt`에 남긴다.
  - 기본 포트를 44000으로 옮겼다.
- 5% 조건으로 1시간 기다렸지만 SearchIndexer가 계속 돌아 시간 초과가 났다. 시스템 설정은 바꾸지 않았다.
  - 10% 조건으로 묶음 b를 돌렸다(시작 때 7.4%).
  - `b_load.txt`의 기록 대부분에 SearchIndexer가 있다.
- 띄운 프로세스는 모두 perf_p1의 `Proc.kill`(자기 PID)로 끝났다. 끝난 뒤 남은 `swarm_*` 프로세스는 없다.

### 44.4 원인 계측 (TC-QA-192)

프로세스별 CPU(같은 구성 6회 중앙값, %)는 다음과 같다. 논리 코어 1개가 100%다. 26차는 묶음 a·b를 합친 값이고, 35차는 묶음 a다.

| 프로세스 | 26차 Logger 켬 | 35차 Logger 켬 | 26차 Logger 끔 | 35차 Logger 끔 |
|---|---|---|---|---|
| Datalink | 65.5 | 79.4 | 44.9 | 54.1 |
| Logger | 44.0 | 56.5 | — | — |
| Core | 42.9 | 39.8 | 37.7 | 38.1 |
| Agent | 99.2 | 103.2 | 98.1 | 97.6 |

- Core는 그대로다. Datalink는 +9~14%p, Logger는 +12%p다.
- Datalink는 `swarm/<dst>/rx/...`(구독과 맞음)와 `link/state`(프레임당 100건, Agent 구독과 맞지 않음)를 발행한다.
- Core는 프레임당 발행 수가 적다(일괄 메시지 1~2건). 구독 수가 늘어도 Core 쪽은 거의 늘지 않는 것과 맞는다.
- Logger CPU가 는 것도 같은 버스 세션 안의 경로 계산 비용으로 보인다. 확인하지는 않았다.

put 한 번 비용은 `qa/perf_subcount.py`로 쟀다(`qa/out/perf_g/subcount/result.json`).

- 구독 세션(자식 프로세스)이 Agent의 구독 모양을 그대로 연다. 발행 세션은 tcp로 붙어 키 묶음마다 20,000번 put을 하고, 5회 중앙값을 낸다.
- 발행은 Python이라 절대값에는 Python 호출 비용(약 2 µs)이 들어 있다. 모드 사이의 차이만 본다.
- 모드마다 2회씩 돌렸고 값이 같았다.

| put 키 (µs/put) | 구독 없음 | 와일드카드 12개 (043) | 기체별 705개 (052) | 와일드카드 + `**` | 기체별 + `**` |
|---|---|---|---|---|---|
| `swarm/<v>/rx/c2/TaskCommand` (구독과 맞음) | 2.0~2.3 | 4.0~4.7 | **30.6~31.0** | 5.7 | **34.6** |
| `onboard/<v>/SystemStatus` (구독과 맞음) | 2.0~2.1 | 4.5~4.6 | 2.2~2.4 | 5.6 | 6.1 |
| `link/<v>/uav-001/state` (맞지 않음) | 1.9~2.2 | 2.4~2.5 | 2.6~2.8 | 4.3 | **8.8** |
| `truth/<v>/State` (맞지 않음) | 1.8~2.0 | 2.3~2.4 | 2.7~2.8 | 4.5 | 8.5 |
| `onboard/<v>/ControlOutput` (맞지 않음) | 1.9~2.0 | 3.0~3.2 | 12.0~12.2 | 4.7 | 24.0 |

- `**`로 끝나는 구독 100개(`swarm/<v>/rx/**`)와 맞는 키의 put이 가장 비싸다(+26 µs). 같은 기체별 구독이라도 끝이 정확한 키(`onboard/<v>/SystemStatus`)는 와일드카드보다 오히려 싸다.
- Logger의 `**` 구독이 함께 있으면, Agent 구독과 맞지 않는 키도 구독 수에 따라 비싸진다(`link/state` +4.5 µs).
- 프레임당 발행 수로 환산하면 다음과 같다. 26차 `d3_w_cnt` 기준으로 `swarm/*/rx/*`는 3.8건, `link/state`는 100.8건이다.
  - Logger 끔: rx 3.8 × 26 µs ≈ 0.10 ms, `link/state` 100 × 0.3 µs ≈ 0.03 ms. 합 약 0.13 ms로, 관측 회귀 +0.13 ms와 맞는다.
  - Logger 켬: rx 0.11 ms에 `link/state` 100 × 4.5 µs ≈ 0.45 ms가 더해져 약 0.56 ms로 추정된다. 관측(+0.18~0.20 ms)보다 크다. Python 발행 비용 차이와, Datalink 발행 일부가 프레임 임계 경로 밖에 있는 것이 이유로 보인다. 방향(Logger 켬일 때 더 늘어남, Logger 비용 0.10 → 0.2 ms)은 맞다.
- 기체별 + `**` 모드에서는 구독 세션이 받은 수가 506,585건으로, 보낸 700,000건보다 적었다. Python 구독 콜백이 따라가지 못해 DROP 혼잡 제어가 버린 것이다. put 비용 판정과는 무관하다.

결론적으로 회귀의 주원인은 다음 두 가지로 본다.

- `swarm/<id>/rx/**` 기체별 구독 100개가 Datalink의 rx 발행에 붙는 경로 계산 비용.
- Logger `**`와 함께 있을 때 모든 발행 키에 붙는 경로 계산 비용.

줄일 후보는 다음과 같다. 고르는 것은 WP3·WP0이다.

- Agent가 `swarm/<id>/rx/**` 대신 받는 인터페이스·메시지별 정확한 키로 구독한다.
- 발행 쪽 `declare_publisher`로 경로 계산을 미리 해 둔다.

C++ 발행 경로에서 직접 잰 값은 없다(§44.7).

### 44.5 시험

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-190 | P1 판정: Agent 1개 Logger 켬 긴 창 기본 스케줄링, 서로 다른 시간대 2묶음 각 6회 중앙값 (DEC-086(2), DEC-100 뒤) | **통과(여유 2%)**. 12회 10.21배(1.96 ms), 낱회 6/12 10배 미만(E 코어 4). 조용한 10회는 11.15배(1.79 ms) |
| TC-QA-191 | 교차 확인: 같은 실행 Logger 끔 짝 값, P 고정, Logger 비용 | 측정. 끔 11.70배(조용한 12.45배), P 고정 10.64배(조용한 11.23배), Logger 비용 0.17~0.21 ms |
| TC-QA-192 | 구독 수·모양에 따른 put 비용 (`qa/perf_subcount.py`), 프로세스별 CPU | 측정. rx 구독과 맞는 put 4.4 → 30.8 µs, `**`와 함께 맞지 않는 put 4.3 → 8.8 µs |

### 44.6 PM에게 넘기는 것 (QA는 고치지 않음)

- **P1 판정은 규칙상 통과지만 여유가 2%다.** 조용한 상태로 6회를 채운 두 번째 묶음이 없다. 같은 빌드로 PC가 조용할 때(색인이 끝난 뒤, 예를 들어 밤) 묶음 하나를 더 재면 판정이 단단해진다. 다시 잴지는 PM이 정한다.
- **DEC-100은 P1 여유를 19% → 10%(조용한 상태)로 줄였다.** 원인은 `swarm/<id>/rx/**` 기체별 구독의 경로 계산 비용이다(§44.4). 정확한 키 구독이나 `declare_publisher`로 되돌릴 여지가 있다. 새 OPN으로 둘지는 PM이 정한다.
- **O-49:** DEC-100으로 Agent가 엔티티 자리 와일드카드를 쓰지 않는다. 다음 표준 적합성 점검에서 C4의 "엔티티 와일드카드 구독으로 맡지 않은 엔티티 키를 받음" 정보가 사라지는지 보고 해소로 바꾼다. 이번에는 점검을 돌리지 않았다.
- **측정 환경:** Windows 검색 색인이 오래 돌면 측정이 크게 흔들린다(§44.3). 측정 PC에서 저장소 폴더를 색인에서 빼는 것은 사용자 설정이라 QA가 바꾸지 않았다.

### 44.7 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 조용한 상태의 두 번째 6회 묶음 | 23:46 묶음이 세션 종료로 4회에서 끊겼고, 11-23 오전에는 색인 부하가 계속됐다 |
| C++ 발행 경로(Core·Datalink)에서 직접 잰 put 비용 | 제품 코드에 계측이 없다. Python 발행 세션으로 대신 쟀다 |
| Logger CPU 증가의 내역 | Logger 계측이 없다 |

### 44.8 결함·관찰 현황 갱신

새 결함은 없다. 관찰 상태 변화도 없다. O-49는 다음 점검에서 확인한다.

- O-42: E 코어 배치는 시스템 부하가 있을 때 크게 는다. 묶음 b는 24회 중 16회, b_busy는 24회 중 18회였다. 조용한 묶음 a·b_partial은 0회다.
- 결함 40건: 해소 31, 결정됨 9, 아직 열림 0. 관찰 50건: 해소 12, 결정됨 22, 아직 열림 16.

## 45. 36차 점검: 계약 0.22.0(DEC-101~104) 뒤 관찰 해소 확인 (2026-11-23)

wp0-contracts c86563d를 병합했다(fast-forward). 들어온 것은 다음과 같다.

- 05a99e3: 계약 0.22.0.
- 48cf25f: DEC-101. 링크 복구 때 현재 비행 명령 상태와 작업 상태를 한 번 다시 보고한다. `lost_link_recover_hold_s`(기본 5 s) 동안 다시 상실되지 않아야 복구로 확정한다.
- 5d7f05b: DEC-102(IMP-LNK-027). Datalink가 같은 (송신, 수신, 인터페이스) 링크 안에서 송신 순서대로 전달한다.
- 978fa58: DEC-103(IMP-AGT-056). 승인 흐름 시험·데모 전용 MA `approval_demo`.
- e85e763: DEC-104(IMP-AGT-053). `geo`·`racetrack`을 `swarm_api`로 공개한다.
- ea454c8: WP9 IMP-GW-034(O-13). 준비 전 외부 명령을 보관한다.
- f72c3c2: WP5 IMP-UI-084(O-7). 타일 탐지 404를 탐지 엔드포인트로 바꾼다.
- 1a7fb31: WP3 O-28. flocking이 EXECUTING을 보낸다.

빌드와 실행 조건은 다음과 같다.

- `scripts/gen_proto.py`로 생성 코드를 다시 만들었다(12개). msvc-release를 다시 빌드했다(오류 0, Datalink 다시 링크, `SWARM_REQUIRE_ZENOH=ON`).
- 모든 실행은 이 빌드 하나로 했다. 결정론 비교도 같은 빌드끼리만 했다. DEC-102로 이전 빌드와 출력이 달라질 수 있기 때문이다.
- 타이밍 관찰(O-3, O-30, O-31, O-43, O-44)과 P1은 요청대로 재지 않았다.
- 다른 세션의 프로세스와 겹친 것은 두 번이다.
  - 10:52: 표준 적합성 2회차 끝 무렵에 WP3 pytest가 돌았다.
  - 13:15~13:16: O-13 측정 마지막 회차에 WP3 Python 2개가 돌았다.
  - 표준 적합성 판정은 시간에 영향을 받지 않는다. O-13 손실 건수는 회차 사이에 같았다(아래). 준비까지 걸린 시간에는 영향이 있었을 수 있다.

### 45.1 판정표

| 항목 | TC | 판정 | 핵심 수치 | 관찰 |
|---|---|---|---|---|
| 표준 적합성 C1~C6 (시드 20261117, 2회) | TC-QA-193 | **통과** | C4 구독 103·발행 125키, 허용 밖 0. C5 승인 필요 4건 위반 0. 미분류 실패 0 | O-48·O-49 해소 |
| 표준 적합성 C7 | TC-QA-193 | 정보 | 버스 직접 열기 0, 진입점 open_bus 6/6 | — |
| 결정론 (lockstep, 같은 빌드 3회 + 2배속 1회) | TC-QA-194 | **통과** | 5구성 모두 로그·헤더·FCS·궤적 바이트 동일, 프레임 누락 0 | — |
| GCS_LINK_CUT 복구 재보고 | TC-QA-195 | **통과** | 상실 기체 10대 모두 80.06~80.08 s에 재보고 1회. 진행 중 작업 기체 12대 TaskStatus 재보고 80.1 s 1회 | O-34 해소, O-28 해소 |
| RESUME 재개 지연 (DEC-101) | TC-QA-195·196 | 측정 | 절단 5대 80.08~80.10 → 85.08~85.10 s(+5.00 s). 재밍 2대 +5.00 s | — |
| 재밍 경계 선회·재개 반복 | TC-QA-196 | 일부 감소 | uav-002 상실 3 → 2회, uav-007 3 → 3회 | O-36 결정됨, **O-51 신규** |
| 승인 흐름 (approval_demo, 외부 경로) | TC-QA-197 | **통과** | 승인 → 발사 → COMPLETED 5.98 s. 거부 → REJECTED, 발사 0. 응답 없음 → 15.04 s REJECTED, 발사 0 | O-2 해소 |
| 시작 계획 미지원 작업, TaskStatus 순서 (gw_agra 2회) | TC-QA-198 | **통과** | uav-005 `REJECTED(unsupported task strike)`. uav-001 CANCELLED → ACCEPTED 순서 2회 모두 | O-45 해소, O-46 해소 |
| Gateway 재기동 손실 (`gateway/tools/measure_o13.py`, 5회) | TC-QA-199 | **통과** | 회당 손실 2건(0.5 s), 접속 뒤 0, 구독 뒤 0 | O-13 해소 |
| UI 타일 탐지 404 | — | 단위 시험 | `ui/src/data/dataProbe.test.ts` 4/4 통과. 브라우저 콘솔은 보지 않았다 | O-7 해소 |

### 45.2 표준 적합성 (TC-QA-193)

`qa/conformance/run.py --out qa/out/conformance/2026-11-23 --repeat 2`로 돌렸다. 걸린 시간은 189 s다.

- C4 구독 키가 12개에서 103개로 늘었다. DEC-100의 기체별 구독 때문이다. 허용 밖은 0이다.
- O-49는 이번 실행에 없다. "엔티티 와일드카드 구독으로 맡지 않은 엔티티 키를 받음"이 사라졌다. 해소로 바꾼다.
- O-48도 이번 실행에 없다. 내장 MA가 `swarm_agent.geo`·`racetrack`을 import하지 않는다(DEC-104). 해소로 바꾼다.
- history.jsonl의 `dirty`는 참이다. 실행 때 새 도구 `qa/gw_approval36.py`가 추적 전 파일로 있었기 때문이다. 점검 대상 코드는 c86563d 그대로다.
- docs/45 C6 근거의 O-45 설명 문장은 도구에 고정된 글이라 예전 내용 그대로다. O-45는 아래 §45.6에서 해소로 바꾼다. 다음 도구 수정 때 문장을 고친다.

### 45.3 결정론 (TC-QA-194)

`qa/p2_lostlink.py --case det --out qa/out/p2_36/det --runs 3`로 돌렸다. lockstep 최대 배속이다. 구성마다 run1과 run2·run3을 비교했다.

| 구성 | 1v2 | 1v3 | 2배속 | 궤적 비교 프레임 |
|---|---|---|---|---|
| noloss_cut_jam (절단·재밍) | 동일 | 동일 | 동일 | 28,007 |
| loss_cut (GE 손실·절단) | 동일 | 동일 | — | 28,007 |
| heavy (큰 손실) | 동일 | 동일 | — | 28,007 |
| qa_s3_link | 동일 | 동일 | — | 42,014 |
| qa_p5_near | 동일 | 동일 | — | 33,011 |

- "동일"은 Logger 기록, 헤더, FlightCommandStatus, 궤적이 모두 같다는 뜻이다.
- 프레임 누락 0, 프로세스 종료 0이다.
- `qa_s3_link`의 로그 경고 4줄(`acceptance_m` 거부)은 이전과 같다. 시나리오 쪽 변수 이름이다.

### 45.4 링크 상실 (TC-QA-195, TC-QA-196)

`qa/p2_lostlink.py --case cut`과 `--case jam`을 다시 돌렸다(`qa/out/p2_36/cut`, `qa/out/p2_36/jam`, 2배속). 비교 기준은 §30의 `qa/out/p2/cut`(uav-017은 D-32 수정 뒤 `cut_d32`)과 `qa/out/p2/jam`이다. 두 실행 모두 프레임 누락 0, 로그 이상 0이다.

**절단(20 s부터 60 s, 80 s 복구): 재보고(O-34)**

| 기체 | 정책 | 이전 GCS 수신 (lost-link 명령) | 이번 GCS 수신 |
|---|---|---|---|
| uav-001 | 기본(hold) | 130.1 CANCELLED만 | **80.06 EXECUTING**, 130.1 CANCELLED |
| uav-002·003·004·011 | RESUME | 80.08~80.10 CANCELLED | **80.06~80.08 EXECUTING**, 85.08~85.10 CANCELLED |
| uav-017 | RESUME, 작업 없음 | 80.10 비행 명령(D-32 수정 뒤) | **80.08 EXECUTING**, 85.10 CANCELLED |
| uav-010 | hold_until_command | 없음 | **80.08 EXECUTING** |
| uav-013·015 | hold MA·편대 추종 | 없음 | **80.08 EXECUTING** |
| uav-016 | 기본 | 130.08 CANCELLED만 | **80.06 EXECUTING**, 130.12 CANCELLED |

- 상실 기체 10대 모두 복구 직후 lost-link 상태를 한 번 다시 보고했다. 이전에는 uav-010·013·015가 끝까지 받지 못했다. O-34를 해소로 바꾼다.
- 재보고는 Heartbeat를 다시 받은 직후(80.06~80.08 s)다. 복구 유지 시간 5 s를 기다리지 않는다. 런타임의 복구 판정(DEC-089)이 유지 시간 없이 재보고하기 때문이다.
- 진행 중 작업이 있던 절단 기체 12대는 80.1 s에 TaskStatus를 한 번 다시 보냈다. 3 s만 끊긴 uav-008(상실 전)과 끊지 않은 uav-009·014는 재보고가 없다.
- flocking uav-012·018·019의 작업이 이번에는 `EXECUTING`까지 간다. 이전에는 `ACCEPTED`에서 멈췄다. O-28을 해소로 바꾼다.

**RESUME 재개 지연 (DEC-101 복구 유지 5 s)**

| 기체 | 경우 | 이전 재개(비행 명령) | 이번 재개 | 차이 |
|---|---|---|---|---|
| uav-002 | 절단, 작업 RESUME | 80.08 | 85.08 | +5.00 s |
| uav-003 | 절단, C2 명령 RESUME | 80.10 | 85.10 | +5.00 s |
| uav-004 | 절단, MA 변수 RESUME | 80.10 | 85.10 | +5.00 s |
| uav-011 | 절단, 경로 RESUME | 80.08 | 85.08 | +5.00 s |
| uav-017 | 절단, 작업 없음 RESUME | 80.10 | 85.10 | +5.00 s |
| uav-002 | 재밍 1회차 복구 | 45.10 | 50.10 | +5.00 s |
| uav-007 | 재밍 1회차 복구 | 67.08 | 72.08 | +5.00 s |

- 복구 뒤 궤적은 5 s 늦게 시작할 뿐 같다. uav-002는 85~128 s 순이동 20.0 m/s 북쪽 직진이다(이전 20.1 m/s). uav-017도 같다.
- uav-011 경로 작업 완료는 203.0 → 204.5 s다.

**재밍 경계 반복 (O-36)**

| 기체 | 정책 | 이전 상실 시각 | 이번 상실 시각 | 이번 재개 시각 |
|---|---|---|---|---|
| uav-002 | RESUME | 20.14, 59.12, 97.12 (3회) | 20.14, 66.10 (2회) | 50.10, 96.10 |
| uav-007 | RESUME, 선회 반경 50 m | 23.14, 72.10, 94.12 (3회) | 23.14, 72.10, 100.10 (3회) | 72.08, 92.10, 106.10 |

- uav-002는 한 번 줄었다. uav-007은 그대로다.
- uav-007은 72.08 s에 재개하고 0.02 s 뒤 72.10 s에 다시 상실했다. 67.06 s에 Heartbeat를 잠깐 받고 다시 구역 안으로 들어간 경우다. 아래 O-51로 적는다.
- 기본 정책 uav-006은 구역 경계를 넘나들며 41.08·68.08·95.08 s에 복구를 확정했다. 그때마다 lost-link 상태와 작업 상태를 다시 보고했다. 기본 정책이라 재개는 하지 않는다. uav-001도 56.08·101.08 s에 재보고했다.
- O-36은 DEC-101로 결정된 대응이 들어갔으므로 결정됨으로 바꾼다. 남는 반복은 O-51로 따로 둔다.

### 45.5 승인 흐름과 TaskStatus 순서 (TC-QA-197, TC-QA-198)

**approval_demo (O-2).** 새 도구 `qa/gw_approval36.py`로 확인했다. 스택은 `qa/gw_agra.py`(§36)와 같다. Datalink, Agent, Core(realtime 1배속), CAL Server, Gateway(`qa/gw_wrap.py`), 외부 CAL Client(`qa/gw_ext_client.py --approve`)를 띄운다.

- 기체 3대는 정지, `approval_demo`, agm_short 2발, `approval_timeout_s=15`다. 교전 기준은 `require_approval=true`다.
- 계획 strike는 uav-001 st-yes(외부 승인), uav-002 st-no(외부 거부), uav-003 st-to(응답 없음)다.
- 승인 요청과 응답은 Gateway 밖을 지난다. 기체 ApprovalRequest → GCS → Gateway → `MA_ApprovalRequest` → 외부 → `MA_ApprovalRequestStatus` → Gateway → `c2/ApprovalResponse` → 기체.

r2 결과 (`qa/out/qa36/approval/r2`)는 다음과 같다.

| 기체 | 외부 요청 수신 | 외부 응답 | GCS TaskStatus (모의 s) | 외부 MA_TaskStatus | 발사 |
|---|---|---|---|---|---|
| uav-001 | 0.1 s, XSD 통과 | APPROVED, +OK | ACCEPTED·EXECUTING 0.16, COMPLETED 5.98 | EXECUTION_PENDING·EXECUTING 0.22, COMPLETED 6.02 | StrikeActivity 0.34~5.98(7건), StoreLoadout 0.34 갱신 |
| uav-002 | 0.1 s, XSD 통과 | REJECTED, +OK | REJECTED(approval denied) 0.14 | DROPPED 0.22 | 없음 |
| uav-003 | 0.1 s, XSD 통과 | 보내지 않음 | REJECTED(approval timeout) 15.04 | DROPPED 15.06 | 없음 |

- 외부 XSD 실패 0, 외부 오류 0, Gateway 거부 0, 프레임 누락 0, 로그 이상 0이다.
- 시간 초과는 요청(0.1 s) 뒤 14.94 s다. 모의 시각 틱 단위 안에서 15 s다.
- r1은 표적을 북 2.5 km·동 3 km에 두었다. 승인 뒤 발사 명령은 나갔고, 탐색기 고정 실패로 `FAILED(strike rejected: lock_failed)`(0.64 s)가 됐다. 거부·시간 초과는 r2와 같다. 이것으로 approval_demo의 발사 거부 → FAILED 경로도 실제 스택에서 확인했다. r2는 표적을 strike_burst와 같은 1 km 안팎(북 1 km·동 0.5 km)으로 옮겼다.
- O-2를 해소로 바꾼다.

**gw_agra 재실행 (O-45, O-46).** `qa/gw_agra.py`를 2회 다시 돌렸다(`qa/out/qa36/agra/r1`, `r2`).

- uav-005의 시작 계획 strike(task-003, 기본 waypoint MA)가 두 실행 모두 `REJECTED(unsupported task strike)`로 GCS에 갔다. 외부에는 `DROPPED`로 갔다. 이전에는 아무 보고가 없었다. IMP-AGT-050 결과이며, O-45를 해소로 바꾼다.
- uav-001의 같은 틱 두 TaskStatus는 두 실행 모두 보낸 순서(`task-001:CANCELLED(preempted)` → `ap-yes:ACCEPTED`)로 GCS와 외부에 갔다. 28차 r2의 뒤바뀜은 재현되지 않았다. DEC-102 구조(같은 링크 rx 시각이 직전보다 앞서지 않음)와 함께 O-46을 해소로 바꾼다.
- 외부 hold 승인·거부·시간 초과는 28차와 같다. uav-001은 50 s 절단 12 s 뒤 `ap-yes:EXECUTING`을 한 번 더 보냈다. DEC-101 재보고다.
- 4종 외부 전달은 28차와 같다. ApprovalRequest 4/4, LeaderUpdate 1/1, TrackShare 159, StoreLoadout 12, 모두 XSD 통과다.

### 45.6 O-13과 O-7

**O-13 (TC-QA-199).** `gateway/tools/measure_o13.py --runs 5`(작업 폴더 gateway, 기본 간격 0.5 s)로 쟀다. 결과는 `qa/out/qa36/o13/table.md`에 있다.

| 회 | 종료 → 시작 s | 시작 → 접속 s | 접속 → SUB s | SUB → 준비 s | 종료 → 준비 s | 손실 | 접속 뒤 손실 | SUB 뒤 손실 | 손실 구간 s | 종료 뒤 첫 수신 s |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 0.191 | 0.835 | 0.017 | 8.943 | 9.986 | 2 | 0 | 0 | 0.502 | 1.225 |
| 2 | 0.196 | 0.815 | 0.016 | 8.313 | 9.341 | 2 | 0 | 0 | 0.500 | 1.116 |
| 3 | 0.197 | 0.907 | 0.016 | 8.575 | 9.696 | 2 | 0 | 0 | 0.504 | 1.329 |
| 4 | 0.220 | 0.898 | 0.017 | 7.436 | 8.571 | 2 | 0 | 0 | 0.494 | 1.171 |
| 5 | 0.198 | 0.803 | 0.016 | 7.138 | 8.155 | 2 | 0 | 0 | 0.499 | 1.153 |

- 손실은 회당 2건(약 0.5 s)이다. 모두 앞 Gateway 종료부터 새 Gateway 접속 전까지다. 접속 뒤와 SUB 뒤 손실은 0이다.
- 준비(XSD 적재)까지 7~9 s가 걸리지만, 그동안 받은 외부 명령은 보관했다가 준비 뒤 처리했다. WP9 측정(회당 10~11건 → 2~3건)과 맞다.
- 남는 손실은 Gateway가 없는 구간이다. gateway/README가 외부 C2 재송신 책임으로 적는다. O-13을 해소로 바꾼다.
- 5회차 동안 WP3 Python 프로세스가 돌았다. 손실 건수는 다른 회차와 같다.

**O-7.** WP5 단위 시험 `ui/src/data/dataProbe.test.ts`를 돌렸다. 4/4 통과다. 작업 트리에 node_modules가 없어 본 저장소 `ui/node_modules`를 잠시 연결(junction)해 돌리고 바로 지웠다. `viewer.ts`는 `/data/.probe`로 먼저 묻고, 없을 때만 직접 GET한다. 브라우저 콘솔에서 404가 사라진 것은 보지 않았다. 코드와 단위 시험 근거로 해소로 바꾼다.

### 45.7 새 관찰 O-51

- **O-51 (WP3, 낮음): 복구 유지 시간이 상실 판정 시간과 같으면, 잠깐 들린 Heartbeat로도 복구가 확정된다.**
  - `LinkMonitor`(`algorithms/src/swarm_algorithms/common.py`)는 상실 중 Heartbeat를 다시 받으면 복구 대기에 들어간다. 대기 중 다시 상실(`now - last > lost_link_timeout_s`)되면 대기를 버린다.
  - 그런데 마지막 Heartbeat 뒤 상실로 판정하려면 `lost_link_timeout_s`(5 s)를 넘어야 한다. 대기 시작은 그 Heartbeat 시각이다. 그래서 유지 시간(5 s, `>=`)이 상실 판정(5 s 초과, `>`)보다 한 틱 먼저 찬다.
  - 기본값 5 s·5 s에서는 대기 중 다시 상실되는 경우가 생길 수 없다. 유지 시간은 재개를 5 s 늦추기만 한다.
  - 재현: jam uav-007. 67.06 s에 Heartbeat를 잠깐 받았다. 72.08 s에 복구가 확정돼 재개(CANCELLED)했고, 72.10 s에 다시 상실(lost-link-2)했다.
  - 고칠 방향은 WP3가 정한다. 예를 들면 다음 둘이다.
    - 유지 시간 동안 Heartbeat를 계속 받았는지 본다. 마지막 수신이 확정 시점 기준 Heartbeat 주기 안이어야 한다.
    - 유지 시간을 상실 판정 시간보다 길게 한다.

### 45.8 시험

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-193 | 표준 적합성 C1~C7, 계약 0.22.0(DEC-101~104) 뒤, 시드 20261117 2회 반복 | **통과**(C1~C6), C7 정보. O-48·O-49 없음 |
| TC-QA-194 | lockstep 같은 빌드 결정론: 5구성 각 3회 + 2배속 1회 | **통과**. 모두 로그·헤더·FCS·궤적 동일 |
| TC-QA-195 | GCS_LINK_CUT 복구 재보고(DEC-101)와 RESUME 재개 지연, flocking EXECUTING | **통과**. 상실 10대 재보고 1회, 재개 +5.00 s, flocking EXECUTING |
| TC-QA-196 | 재밍 경계 선회·재개 반복(DEC-101 복구 유지) | 일부 감소. uav-002 3 → 2회, uav-007 3 → 3회(O-51) |
| TC-QA-197 | approval_demo 승인·거부·시간 초과, Gateway 외부 경로 (`qa/gw_approval36.py`) | **통과**. 승인만 발사, COMPLETED. 거부·시간 초과는 발사 없이 REJECTED |
| TC-QA-198 | gw_agra 재실행: 시작 계획 미지원 작업 보고, 같은 틱 TaskStatus 순서 | **통과**. REJECTED(unsupported) 2/2, 순서 2/2 |
| TC-QA-199 | Gateway 재기동 외부 PUB 손실 (`gateway/tools/measure_o13.py`, 5회) | **통과**. 회당 2건(0.5 s, 접속 전), 접속 뒤 0 |

### 45.9 PM에게 넘기는 것 (QA는 고치지 않음)

- **O-51(WP3):** 기본값(유지 5 s = 상실 판정 5 s)에서는 복구 유지 시간이 잠깐 들린 Heartbeat를 거르지 못한다(§45.7). DEC-101의 의도와 맞는지, 기본값이나 판정 규칙을 바꿀지 정해야 한다.
- **DEC-101 재보고 시점:** 런타임의 lost-link·작업 재보고는 Heartbeat를 다시 받은 직후 나간다. MA의 복구 확정은 5 s 뒤다. 그래서 GCS는 lost-link 명령이 `EXECUTING`이라는 보고를 먼저 받고, 5 s 뒤 CANCELLED를 받는다. 재보고 내용이 맞으므로 결함은 아니다. 문서에 적을지는 PM이 정한다.
- **재밍 경계에서 기본 정책 기체의 재보고:** 기본 정책 uav-006은 구역 경계를 넘나들 때마다 lost-link·작업 상태를 다시 보낸다(100 s에 3회). 양은 작다.

### 45.10 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| O-7 브라우저 콘솔 확인 | 작업 트리에 UI 의존성이 없고 dev 서버를 띄우지 않았다. 단위 시험만 돌렸다 |
| 타이밍 관찰(O-3, O-30, O-31, O-43, O-44), P1 | 요청 범위 밖 |
| approval_demo 다중 작업·취소 | 시험 MA의 범위(작업 하나씩)만 봤다 |

### 45.11 결함·관찰 현황 갱신

| ID | 이전 | 이후 | 근거 |
|---|---|---|---|
| O-2 | 아직 열림 | 해소 | DEC-103 approval_demo, TC-QA-197 (§45.5) |
| O-7 | 아직 열림 | 해소 | IMP-UI-084, 단위 시험 4/4 (§45.6). 브라우저 미확인 |
| O-13 | 아직 열림(완화) | 해소 | IMP-GW-034, TC-QA-199 접속 뒤 손실 0 (§45.6) |
| O-28 | 아직 열림 | 해소 | 1a7fb31, TC-QA-195 flocking EXECUTING (§45.4) |
| O-34 | 아직 열림 | 해소 | DEC-101, TC-QA-195 상실 10대 재보고 1회 (§45.4) |
| O-36 | 아직 열림 | 결정됨 | DEC-101. 잔여 반복은 O-51 (§45.4) |
| O-37 | 아직 열림 | 결정됨 | 설계대로 (PM 결정) |
| O-45 | 아직 열림 | 해소 | IMP-AGT-050, TC-QA-198 (§45.5) |
| O-46 | 아직 열림 | 해소 | DEC-102, TC-QA-198 순서 2/2 (§45.5) |
| O-48 | 아직 열림 | 해소 | DEC-104, TC-QA-193 C4에 없음 (§45.2) |
| O-49 | 아직 열림 | 해소 | DEC-100, TC-QA-193 C4에 없음 (§45.2) |
| O-51 | (신규) | 아직 열림 | WP3, 낮음 (§45.7) |

- 새 결함은 없다.
- 아직 열린 관찰은 6건이다. 타이밍 관찰 O-3, O-30, O-31, O-43, O-44와 새 O-51이다.
- **결함 40건**: 해소 31, 결정됨 9, 아직 열림 0, 사용자 결정 필요 0.
- **관찰 51건**: 해소 21, 결정됨 24, 아직 열림 6, 사용자 결정 필요 0.

## 46. 37차 점검: 계약 0.23.0(DEC-105) 뒤 P1 비교(OPN-077), O-51 실스택, 타이밍 관찰 (2026-11-23~24)

wp0-contracts 1ce5b40을 병합했다(fast-forward). 들어온 것은 계약 0.23.0과 DEC-105(IMP-AGT-059)다. 복구를 기다리는 동안 마지막 Heartbeat가 `lost_link_recover_gap_s`(기본 2 s)보다 오래되면 대기를 버린다(md `recover_aborted`).

빌드와 실행 조건은 다음과 같다.

- C++·proto 변경은 없다. `scripts/gen_proto.py`(12개) 뒤 msvc-release ninja는 할 일이 없었다.
- msvc-debug는 11-20 빌드라 그 뒤 C++ 변경(DEC-098, DEC-102 등)이 없다. 그래서 harness 기본이 debug인 도구(`p5_e2e`, `o30_start`, `gw_plan`)는 새 보조 도구 `qa/run_release.py`로 msvc-release에서 돌렸다. §14·§28 기록은 debug 값이라 수치 비교에 이 차이가 들어간다.
- (나) Agent는 측정용 임시 worktree(1ce5b40 + `wp3-opn077-exact-rx.patch`, 커밋 안 함)의 `agent/src`를 `PYTHONPATH`로 앞에 두어 띄웠다. 배치 시작마다 그 경로를 가져오는지와 `rx_inbound()` 키 14개를 확인해 `progress.txt`에 남겼다.
- 11-23 16:20쯤부터 고정하지 않은 실행이 E 코어로 가서 2.1~2.6배로 떨어졌다(같은 때 P 고정은 10.46배, 시스템 CPU 3~6%). O-42가 크게 재발한 것이다. 그래서 OPN-077 2차 비교와 O-43·O-44는 P 고정 조건으로 돌렸다.
- 다른 세션의 시뮬레이터 프로세스와 겹친 것은 없다. P1 배치는 회차마다 유휴 게이트를 지났다(겹침 0건). 11-24 09:44~09:52는 svchost·tailscaled·Defender 부하로 게이트가 기다렸다.

### 46.1 판정표

| 항목 | TC | 판정 | 핵심 수치 | 관찰 |
|---|---|---|---|---|
| OPN-077 (가)·(나) 비교, P 고정 6+6회 | TC-QA-200 | 측정 | (나)가 Logger 켬 +0.176 ms, 끔 +0.173 ms 느림. 1차 배치(기본·P)도 +0.16~0.18 ms | — |
| Logger 비용 짝 (P 고정) | TC-QA-201 | 측정 | (가) 0.183 ms, (나) 0.178 ms (각 6쌍) | — |
| O-51 / DEC-105 재밍 경계 (실스택) | TC-QA-202 | **통과** | uav-007 lost-link 1회(23.14), 72.08 재개 → 72.10 재상실 없음. `recover_aborted` 69.08·97.10 | O-51 해소 |
| O-3 realtime MS 포트 탐지 빈틈 (3회) | TC-QA-203 | 재현 안 됨 | 모든 기체 탐지 구간이 이어지고 건수가 버스와 같다 | O-3 해소 |
| O-30 realtime 시작 첫 송신 (20회 + lockstep 5회) | TC-QA-204 | 재현 안 됨 | 25회 모두 전 기체 첫 송신 프레임 0 | O-30 해소 |
| O-31 Gateway lockstep Core overrun (rate 1, 2회) | TC-QA-205 | 재현 (늘어남) | 87, 90건 (§28 7, 28건). 누락 프레임 0 | O-31 열림 |
| O-43·O-44 1 Hz 긴 프레임 (P 고정 긴 창 9회) | TC-QA-206 | 측정 | 위상 0: 13.7 ms, Agent 밖 5.8 ms. 위상 4: 5.5 ms, Agent 밖 3.7 ms | O-43·O-44 열림, **O-52 신규** |

### 46.2 P1 비교 (OPN-077, TC-QA-200, TC-QA-201)

`qa/perf_p1_ab.py`(새 도구)로 (가)·(나)를 회차마다 번갈아(가1 나1 가2 나2 …) 돌렸다. 회차마다 `qa/perf_p1_batch.py run --repeat 1 --base-port 44000`을 부르고, 유휴 게이트(다른 시뮬레이터 없음, 시스템 CPU 10% 이하 30 s)를 지난다. 긴 창 7,500 프레임이다.

- (가): 1ce5b40 그대로. 기체별 `swarm/<id>/rx/**` 구독.
- (나): 1ce5b40 + WP3 패치. 기체마다 rx 정확 키 14개.

**2차 배치 p1 (11-24 09:52~10:06, P 고정만, 6+6회, E 코어 회차 0)**

| 구성 | (가) 6회 | (가) 중앙값 | (나) 6회 | (나) 중앙값 | 나 − 가 | DEC-087 대비 (가 / 나) |
|---|---|---|---|---|---|---|
| Logger 켬, P 고정 | 10.64, 11.11, 10.57, 10.75, 10.96, 11.00 | 10.85배 (1.843 ms) | 9.77, 10.13, 10.30, 8.92, 9.73, 10.04 | 9.91배 (2.020 ms) | **+0.176 ms** | +0.213 / +0.390 ms |
| Logger 끔, P 고정 | 11.62, 12.17, 12.30, 12.31, 12.32, 12.07 | 12.24배 (1.635 ms) | 11.17, 11.19, 10.96, 9.62, 10.61, 11.18 | 11.07배 (1.808 ms) | **+0.173 ms** | +0.096 / +0.269 ms |

DEC-087 기준은 P 고정 Logger 켬 12.27배(1.630 ms), 끔 13.00배(1.538 ms)다.

**1차 배치 b1 (11-23 14:40~15:37, 기본 스케줄링·P 고정, 6+6회) — 참고값**

1~5회차(14:40~15:00)는 조용했다. 6회차(15:31~15:37)는 30분 게이트 대기 뒤였고, 기본 스케줄링에서 E 코어 회차(2.66·3.00배 등)가 나왔다. 아래 기본 스케줄링 값은 1~5회차에서 E 코어 회차를 뺀 것이다.

| 구성 | (가) | (나) | 나 − 가 |
|---|---|---|---|
| Logger 켬, 기본 (판정 구성) | 10.90배 (1.835 ms, 5회) | 10.01배 (1.998 ms, 5회) | +0.163 ms |
| Logger 끔, 기본 | 12.24배 (1.635 ms, 4회) | 10.94배 (1.828 ms, 4회) | +0.193 ms |
| Logger 켬, P 고정 (6회) | 10.79배 (1.854 ms) | 9.91배 (2.018 ms) | +0.164 ms |
| Logger 끔, P 고정 (6회) | 12.04배 (1.662 ms) | 10.94배 (1.829 ms) | +0.167 ms |

- 두 배치, 두 스케줄링, Logger 켬·끔 모두 (나)가 0.16~0.19 ms 느리다. E 코어가 아닌 회차끼리 같은 회차로 맞대 보면 (나)가 빠른 경우는 없다.
- P1 판정 구성(Logger 켬, 기본)의 (가)는 10.90배(1.835 ms)다. DEC-087 대비 +0.23 ms이고 10배까지 여유는 0.17 ms(8%)다. (나)는 10.01배로 여유가 거의 없다.
- Logger 비용(켬 − 끔, P 고정 같은 회차)은 (가) 0.183 ms, (나) 0.178 ms다(각 6쌍). 패치가 Logger와 겹치는 비용을 줄이지 않는다.
- (나)가 왜 느린지는 확인하지 않았다. 구독 수가 100 → 1,400개로 늘어 버스의 put마다 맞춰 보는 비용이 늘었을 수 있다(§44의 구독 수 실험과 같은 방향).
- 결과: `qa/out/perf_h/ab_summary_p1.json`, `ab_summary_b1.json`.

### 46.3 O-51 / DEC-105 재밍 경계 (TC-QA-202)

`qa/p2_lostlink.py --case jam --md-dump`로 돌렸다(`qa/out/p2_37/jam`). `--md-dump`는 새 선택이다. Agent를 `qa/md_dump_agent.py`로 감싸 기체별 md 기록 가운데 `link_state`·`lost_link*`를 1 s마다 `md.json`으로 쓴다. 프레임 누락 0, 프로세스 이상 종료 0, 로그 이상 0이다.

| 기체 | 정책 | §45.4 상실 (lost-link 명령) | 이번 상실 | md 기록 (모의 s) | 재개 |
|---|---|---|---|---|---|
| uav-007 | RESUME, 선회 반경 50 m | 23.14, 72.10, 100.10 (3회) | **23.14 (1회)** | recovering 67.06 → recover_aborted 69.08, recovering 94.08 → recover_aborted 97.10, recovering 101.08 → recovered 106.08 | 106.10 CANCELLED (1회) |
| uav-006 | 기본(hold_until_command) | 23.12 | 23.12 | recovering 41.08 → aborted 44.08, 68.08 → aborted 71.10, 95.08 → aborted 98.12, 101.08 → recovered 106.08 | 재개 안 함 (keep_hold) |
| uav-002 | RESUME | 20.14, 66.10 | 20.14, 66.10 | recovering 45.08 → recovered 50.08, lost 66.08, recovering 91.08 → recovered 96.08 | 50.10, 96.10 |
| uav-001 | 기본 | 29.12 | 29.12 | recovering 56.08 → recovered 61.08, lost 100.10, recovering 101.08 → recovered 106.08 | 130.1 새 명령 |

- uav-007의 72.08 s 재개 → 72.10 s 재상실이 없어졌다. 67.06 s에 잠깐 들린 Heartbeat 뒤 69.08 s(2.02 s 뒤)에 `recover_aborted`가 남고 lost-link가 이어진다. 재개는 재밍 구역이 꺼진 뒤 106.10 s 한 번이다. O-51을 해소로 바꾼다.
- uav-002는 실제로 5 s 넘게 Heartbeat를 받은 두 번만 복구했다(50.08, 96.08). §45.4와 같다.
- **런타임 재보고 시점은 바뀌지 않았다.** FlightCommandStatus·TaskStatus 재보고는 여전히 Heartbeat를 다시 받은 직후(recovering 시점) 나간다. uav-007은 67.06·94.08·101.08 s, uav-006은 41.08·68.08·95.08 s다. MA가 뒤에 `recover_aborted`로 대기를 버려도 재보고는 이미 나갔다. 내용은 lost-link `EXECUTING` 그대로라 틀린 보고는 아니다. WP3가 병합 때 적은 대로다.

### 46.4 O-3 realtime MS 포트 탐지 빈틈 (TC-QA-203)

`qa/run_release.py qa/p5_e2e.py --mode realtime --rate 1 --scenario qa/scenarios/qa_p5_near.json --fault --until-s 150`을 3회 돌렸다(`qa/out/qa37/o3/r1~r3`). 관찰용 MA(`qa/p5_probe_agent.py`)가 MS 포트 탐지 프레임 구간을 기록한다.

| 회차 | uav-002 (고장 대상) MS 구간 | 버스 고장 창 | 다른 기체 MS 구간 | MS 건수 = 버스 건수 |
|---|---|---|---|---|
| r1 | [1, 55], [557, 6344] | 비활성 55~555 | uav-001·003·004·005 모두 한 구간 | 5기 모두 같음 |
| r2 | [1, 56], [582, 6345] | 비활성 56~580 | 모두 한 구간 | 4기 모두 같음 |
| r3 | [1, 54], [556, 6344] | 비활성 54~554 | 모두 한 구간 | 5기 모두 같음 |

- MS 구간이 끊긴 곳은 SENSOR 고장 창뿐이다. 그 밖의 1 프레임 빈틈은 3회 모두 없다. MS 구간의 프레임 번호는 버스보다 1 크다(Agent가 처리한 틱 번호). 건수는 같다.
- §14는 debug 빌드였고 이번은 release다. O-3을 해소(재현 안 됨)로 바꾼다.
- 첫 시도는 psutil 없이 실행해 실패했다. 그 프로세스는 PID로 정리했다.

### 46.5 O-30 realtime 시작 첫 송신 (TC-QA-204)

새 도구 `qa/o30_start.py`로 Datalink·Agent·Core(평지, `qa_gw_plan.json` 7기)만 띄웠다. 관측자가 먼저 붙고 Core를 마지막에 띄운다. 기체 송신(`swarm/<uav>/tx/**`)의 첫 LinkEnvelope header 프레임을 기체별로 본다. 모의 4 s까지 본다.

| 모드 | 회차 | 첫 truth 프레임 | Core 기동 → 첫 프레임 (벽시계) | 기체별 첫 송신 프레임 |
|---|---|---|---|---|
| realtime rate 1 | 20 | 모두 0 | 0.38~0.75 s | 20회 모두 전 기체 0 |
| lockstep rate 1 | 5 | 모두 0 | 0.39~0.61 s | 5회 모두 전 기체 0 |

- §27 order2(0.64 s)와 §28 r1(0.26 s)처럼 프레임 0 송신이 빠진 회차는 없다.
- 이번 구성에는 Logger·Bridge·Gateway·CAL Server가 없다. §28은 이것들이 모두 있는 `gw_plan` 실행이었다. 시작 때 부하가 다르다. 재현 조건을 다 맞추지는 못했으므로 해소(재현 안 됨)로 바꾸되, 다음 `gw_plan` realtime 실행에서 같은 지표를 다시 본다.
- 결과: `qa/out/qa37/o30/result.json`.

### 46.6 O-31 Gateway lockstep Core overrun (TC-QA-205)

§28과 같은 `gw_plan.py --order-trial --lockstep --rounds 4`(rate 1, Logger·Bridge·CAL Server·Gateway·외부 클라이언트)를 2회 돌렸다(`qa/out/qa37/o31/ls_order1·2`).

| 실행 | 빌드 | 마지막 프레임 | 누락 프레임 | Core overrun |
|---|---|---|---|---|
| §27 gw19 ls_order | debug | 9379 | 0 | 11 |
| §28 gw20 ls_order1·2 | debug | 9379 | 0 | 7, 28 |
| 이번 ls_order1·2 | release | 9376, 9377 | 0 | **87, 90** |

- overrun이 3~12배로 늘었다. 누락 프레임은 0이고 Gateway 거부·`send_failed`는 0이다. 판정에 영향은 없다.
- 이 실행은 11-23 16:10쯤이었다. 고정하지 않은 실행이 E 코어로 간 시점(16:20쯤 확인)과 가깝다. 일부는 O-42 영향일 수 있지만 확인하지 않았다.
- 같은 도구 `--lockstep-det --variants gateway`(rate 2, 5회)는 overrun 451, 364, 296, 270, 483건이었다. 이전 `qa/out/gw20/det_gw`(rate 2, debug)는 295~327건이었다. rate 2는 이 구성이 따라가지 못하는 배속이라(벽시계 36.8 s에 모의 61 s) 비교에 쓰지 않는다. 궤적·LinkOutcome·헤더는 5회 모두 같았다.
- O-31은 열린 채 둔다.

### 46.7 O-43·O-44 1 Hz 긴 프레임 (TC-QA-206)

고정하지 않은 `d3_w_prof`·`d3_w_log_tl`·`d3_w_ti`는 이때 2.1~3.3배로 떨어져 쓰지 않았다(§46 머리말). `qa/perf_p1.py`에 P 고정 구성 `d3_w_prof_P`·`d3_w_tl_P`를 더하고, 기존 `d3_w_ti_P`와 함께 각 3회 돌렸다(긴 창 8,000 프레임, 9.4~10.9배). `qa/o43_phase.py`(새 도구)로 §34.5 표 모양으로 다시 읽었다. 단위는 ms/프레임, 3회 중앙값이다.

| 단계 | 26차 전체 | 이번 전체 | 26차 위상 0 | 이번 위상 0 | 26차 위상 4 | 이번 위상 4 |
|---|---|---|---|---|---|---|
| FrameDone 간격 | 1.625 | 1.866 | 7.84 | **13.69** | 3.34 | **5.46** |
| Agent 틱 처리 합 | 0.846 | 1.056 | 2.21 | 6.22 | 0.90 | 1.09 |
| └ FA | 0.443 | 0.494 | 0.43 | 0.46 | 0.40 | 0.46 |
| └ 활동 보고 (`report_activity`) | 0.052 | 0.134 | 1.43 | **5.34** | 0.02 | 0.03 |
| Agent 입력 처리 합 | 0.173 | 0.176 | 0.99 | 0.91 | 0.62 | 0.67 |
| └ `SystemStatus` 수신 | 0.010 | 0.008 | 0.51 | 0.41 | — | — |
| └ GCS 하트비트 수신 | 0.015 | 0.017 | — | — | 0.49 | 0.54 |
| Agent 밖 | 0.61 | 0.64 | 4.64 | **5.78** | 1.82 | **3.68** |

26차 값은 `qa/out/perf_f/prof/d3_w_prof/r0`(E 코어 아님, FA 0.44 ms)를 같은 도구로 읽은 것이다. 이번 3회의 위상 0 `report_activity`는 5.34, 5.31, 5.88 ms다.

timeline(`d3_w_tl_P`·`d3_w_ti_P` 6회)의 5 ms 이상 프레임은 위상 0이 155~157회, 위상 4가 58~89회다. 긴 프레임 구간 평균은 Agent 완료 8.8~10.4 ms, Datalink 완료 2.0~2.7 ms, 마지막 완료 → 다음 틱 1.4~1.7 ms다.

- **O-44(위상 0 Agent 밖)**: 4.64 → 5.78 ms로 남아 있다. Core·Datalink 계측이 없어 내역은 모른다. 열린 채 둔다.
- **O-43(위상 4)**: 남아 있다. GCS 하트비트 수신 68건(0.54 ms)이 Agent 안의 몫이고, 나머지 3.7 ms는 Agent 밖이다. 26차 1.8 ms보다 늘었다. 열린 채 둔다.
- **위상 0 `report_activity` (새 관찰 O-52)**: 같은 송신 100건에 1.43 → 5.3~5.9 ms다. 건당 약 14 → 53 µs다. FA는 그대로(0.43 → 0.46 ms)여서 CPU 속도 차이로는 설명이 안 된다.
- P1 차이와의 관계: 위상 0 늘어남 (13.69 − 7.84) × 160/8000 = 0.117 ms, 위상 4 (5.46 − 3.34) × 160/8000 = 0.042 ms, 보통 프레임 (1.544 − 1.460) × 7680/8000 = 0.081 ms. 합 약 0.24 ms로 (가)의 DEC-087 대비 +0.21~0.23 ms와 비슷하다. P1 여유가 줄어든 몫의 절반쯤이 1 Hz 프레임에서 나온다.
- 결과: `qa/out/qa37/tlP/o43_phase.json`.

### 46.8 새 관찰 O-52

- **O-52 (WP3, 보통): 1 Hz 위상 0의 GCS 활동 보고가 26차보다 3.7배 오래 걸린다.**
  - `AgentRuntime._report_activity`(`agent/src/swarm_agent/runtime.py`)가 100대의 1 Hz 보고 100건을 보낸다. 건수는 26차와 같다(`n_per_frame` 100).
  - 위상 0 틱의 `report_activity`가 1.43 ms(26차, 7ff5c07 이전)에서 5.3~5.9 ms가 됐다. 전체 평균으로는 약 0.08 ms/프레임이다.
  - 26차 뒤 `agent/src`에 들어온 변경은 998413e(A-GRA 송신 4종, 링크 복구 재보고), a071b58(기체별 구독), e85e763, 48cf25f다. 이 가운데 송신 경로(`send_link`, 기체별 키·발행자)가 바뀐 것이 후보다. 확인하지 않았다.
  - 재현: `uv run --with psutil python qa/perf_p1.py --out <out> --only d3_w_prof_P --repeat 3 --meas 8000 --base-port 44000` 뒤 `uv run python qa/o43_phase.py <out>`.

### 46.9 시험

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-200 | OPN-077 (가) 기체별 `rx/**` 대 (나) 정확 키 14개, 번갈아 P 고정 6+6회 (+1차 기본·P 6+6회) | 측정. (나)가 +0.17~0.18 ms 느림 |
| TC-QA-201 | 같은 회차 Logger 비용 짝 (P 고정) | 측정. (가) 0.183 ms, (나) 0.178 ms |
| TC-QA-202 | DEC-105 복구 간격 조건, 재밍 경계 실스택, md 기록 | **통과**. uav-007 상실 1회, `recover_aborted` 기록, 재상실 없음 |
| TC-QA-203 | O-3 realtime MS 포트 탐지 구간 대 버스, 3회 | 재현 안 됨 |
| TC-QA-204 | O-30 realtime 시작 첫 송신 프레임, 20회 + lockstep 5회 | 재현 안 됨 (가벼운 구성) |
| TC-QA-205 | O-31 Gateway lockstep(rate 1) Core overrun, 2회 | 재현. 87·90건(§28 7·28건), 누락 0 |
| TC-QA-206 | O-43·O-44 Agent 틱 단계별 몫, P 고정 긴 창 9회 | 측정. 두 관찰 남음, O-52 신규 |

### 46.10 PM에게 넘기는 것 (QA는 고치지 않음)

- **OPN-077(WP3, WP0)**: 정확 키 패치 (나)는 두 배치 모두 0.16~0.19 ms 느리다. 채택하면 P1 판정 구성이 10배 경계(10.01배)에 붙는다. 미채택이 맞아 보인다. (B) `declare_publisher` 쪽은 재지 않았다.
- **O-52(WP3)**: 위상 0 활동 보고 비용 증가(§46.8). P1 여유 축소의 일부를 설명한다. OPN-077과 따로 원인을 보는 것을 제안한다.
- **DEC-105 재보고 시점(WP3, 문서)**: 런타임 재보고는 MA의 복구 확정·포기와 무관하게 Heartbeat를 다시 받은 직후 나간다. 재밍 경계에서는 `recover_aborted` 때마다 재보고가 한 번씩 나간다(uav-006 100 s에 3회). 그대로 둘지 PM이 정한다.
- **측정 환경(O-42)**: 11-23 16:20쯤부터 기본 스케줄링 실행이 E 코어로 가 2~3배로 떨어졌다. 유휴 게이트(시스템 CPU)는 이 상태를 거르지 못한다. P1 판정은 당분간 P 고정 짝을 같이 보거나, 측정 직전 짧은 기본 스케줄링 확인 실행을 두는 것을 제안한다.
- **msvc-debug 빌드가 낡음**: 11-20 빌드다. harness 기본 빌드가 debug인 도구는 `qa/run_release.py`로 감싸 돌렸다. debug를 다시 빌드할지, harness 기본을 release로 바꿀지 정해야 한다.

### 46.11 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| (나)가 느린 원인 | 범위 밖. 구독 수 증가로 추정만 했다 |
| O-30을 §28과 같은 무거운 구성(Logger·Bridge·Gateway)에서 | `gw_plan` realtime 한 번이 약 5분이고, 20회는 이번 범위에서 줄였다 |
| O-31 overrun 증가의 원인(E 코어 영향인지) | Core에 overrun 시각 기록이 없다 |
| O-43·O-44의 Agent 밖 내역 | Core·Datalink 계측이 없다 |
| 고정하지 않은 2차 배치 | E 코어 상태라 PM 요청대로 P 고정으로 바꿨다. 11-23 16:39 시작한 b2는 세션이 끝나며 첫 회차에서 멈췄고 결과는 쓰지 않는다 |

### 46.12 결함·관찰 현황 갱신

| ID | 이전 | 이후 | 근거 |
|---|---|---|---|
| O-3 | 아직 열림 | 해소 (재현 안 됨) | TC-QA-203, 3회 모두 빈틈 없음 (§46.4) |
| O-30 | 아직 열림 | 해소 (재현 안 됨) | TC-QA-204, 25회 모두 프레임 0 송신 (§46.5). 무거운 구성은 다음에 다시 본다 |
| O-31 | 아직 열림 | 아직 열림 | TC-QA-205, overrun 87·90건 (§46.6) |
| O-43 | 아직 열림 | 아직 열림 | TC-QA-206, 위상 4 Agent 밖 3.7 ms (§46.7) |
| O-44 | 아직 열림 | 아직 열림 | TC-QA-206, 위상 0 Agent 밖 5.8 ms (§46.7) |
| O-51 | 아직 열림 | 해소 | DEC-105, TC-QA-202 (§46.3) |
| O-52 | (신규) | 아직 열림 | WP3, 보통 (§46.8) |

- 새 결함은 없다.
- 아직 열린 관찰은 4건이다. O-31, O-43, O-44와 새 O-52다.
- **결함 40건**: 해소 31, 결정됨 9, 아직 열림 0, 사용자 결정 필요 0.
- **관찰 52건**: 해소 24, 결정됨 24, 아직 열림 4, 사용자 결정 필요 0.

## 47. 38차 점검: IMP-API-025(발행자 재사용) 뒤 P1·O-52·회귀·O-30 (2026-11-24)

wp0-contracts 4b70012를 병합했다(fast-forward). 1ce5b40 뒤 바뀐 코드는 `api/python/src/swarm_api/bus.py`(와 그 시험)뿐이다. `ZenohBus.put`이 키마다 발행자를 한 번 선언하고 다시 쓴다(OPN-077(B)). C++ 변경이 없어 msvc-release는 다시 빌드하지 않았다. harness 기본이 debug인 도구는 §46처럼 `qa/run_release.py`로 감쌌다.

비교 조건은 다음과 같다.

- 가(A): 4b70012 그대로(새 버스).
- 나(B): 37차 (가)와 같은 버스. 1ce5b40을 꺼낸 임시 worktree의 `api/python/src`를 `PYTHONPATH`로 앞에 둔다. 배치 시작마다 B가 그 `swarm_api/bus.py`를 가져오는지 `progress.txt`에 남겼다(`declare_publisher` 0회, 새 버스 1회). Agent·Datalink·Core 코드는 둘이 같다.
- 측정 환경이 37차보다 시끄러웠다. 회차 부하 기록(`*_load.txt`)에 VS Code C++ 색인기(cpptools) 약 99%, 다른 세션의 python 프로세스 약 99%, arduino-cli 85%, svchost·Defender가 보인다. 11:42 q2_B6 회차에는 다른 worktree(wp3-agent)의 시뮬레이터 스택이 겹쳤다(겹침 87건). 그 회차는 뺐다.

### 47.1 판정표

| 항목 | TC | 판정 | 핵심 수치 | 관찰 |
|---|---|---|---|---|
| P1 새 버스(가) 대 37차 버스(나), P 고정 2배치 12+11회 | TC-QA-207 | 측정 | 합친 중앙값 Logger 켬 1.837 대 1.887 ms, 끔 1.629 대 1.744 ms. 같은 회차 짝 중앙값 (나) − (가) +0.10 ms | — |
| P1 판정 구성(Logger 켬, 고정 안 함, E 코어 0회) | TC-QA-207 | 측정 | (가) 10.95배 (1.826 ms), DEC-087 대비 +0.217 ms | — |
| Logger 비용 짝 (P 고정) | TC-QA-208 | 측정 | (가) 0.182·0.130 ms, (나) 0.228·0.207 ms | — |
| O-52 위상 0 `report_activity` | TC-QA-209 | **통과** | 5.06 ms(나) → 0.94 ms(가). 26차 1.43 ms보다 작다 | O-52 해소 |
| O-43·O-44 위상 4·위상 0 Agent 밖 | TC-QA-209 | 측정 | 위상 4 Agent 밖 3.3~3.8 ms, 위상 0 Agent 밖 5.4~6.2 ms. 변화 없음 | O-43·O-44 열림 |
| 표준 적합성 C1~C6 (4회 실행) | TC-QA-210 | 통과 (재실행) | 첫 실행 C3 실패(시각 기준 바뀜 0.515 s), 다시 돌린 3회(새 버스 2, 나 1)는 통과 | **O-53 신규** |
| 결정성 5종 × 3회, DEC-044 송신 개수 장벽 | TC-QA-211 | **통과** | 5종 모두 LinkOutcome·헤더·FCS·궤적 같음. 장벽 경고 0줄 | — |
| O-30 전체 구성(Logger·Bridge·CAL Server·Gateway·외부 클라이언트) | TC-QA-212 | 재현 (1/34) | realtime 34회 중 1회(첫 시도 r09) 전 기체 첫 송신 프레임 7. 다시 돌린 25회는 모두 0 | O-30 다시 열림 |

### 47.2 P1 비교 (TC-QA-207, TC-QA-208)

`qa/perf_p1_ab.py`로 (가)·(나)를 회차마다 번갈아 돌렸다. 이번에 `--b-sub`·`--b-mod`를 더해 B에 앞세울 경로와 확인할 모듈을 고를 수 있게 했다(`--b-sub api/python/src --b-mod swarm_api.bus`). 회차마다 유휴 게이트를 지나고 긴 창은 7,500 프레임이다. 값은 배속이다. E는 E 코어 회차다.

**1차 배치 q1 (10:26~11:15, 네 구성, 6+6회)**

| 구성 | (가) 6회 | (가) 중앙값 | (나) 6회 | (나) 중앙값 |
|---|---|---|---|---|
| Logger 켬, 기본 (판정 구성) | 11.43, 10.61, 10.81, 10.96, 11.85, 10.95 | 10.95배 (1.826 ms), E 0 | 5.34E, 9.55, 10.34, 11.13, 9.89, 5.85E | E 뺀 10.12배 |
| Logger 끔, 기본 | 12.01, 12.09, 12.64, 12.88, 12.52, 12.17 | 12.35배 (1.620 ms) | 2.78E, 8.03, 12.03, 12.30, 9.54, 10.68 | E 뺀 10.68배 |
| Logger 켬, P 고정 | 10.75E, 11.27, 10.98, 11.76, 11.44, 11.31 | 11.29배 (1.772 ms) | 9.99, 8.35, 10.74, 11.18, 10.83, 9.52 | 10.37배 (1.931 ms) |
| Logger 끔, P 고정 | 11.39E, 12.30, 12.53, 13.17, 12.43, 12.63 | 12.48배 (1.602 ms) | 11.61, 10.17, 11.82, 12.40, 11.29, 10.98 | 11.45배 (1.747 ms) |

P 고정 구성의 E 표시는 시스템 CPU가 E 코어 쪽에 40% 넘게 몰린 회차다(O-42 기준). 측정한 Agent는 P 코어에 고정돼 있어 값은 그대로 쓴다. (나)의 8.35배 회차는 arduino-cli 85%, 6회차는 cpptools 99%와 겹쳤다.

**2차 배치 q2 (11:16~11:43, P 고정만, 6+5회)**

| 구성 | (가) 6회 | (가) 중앙값 | (나) 5회 (B6 뺌) | (나) 중앙값 |
|---|---|---|---|---|
| Logger 켬, P 고정 | 10.26, 10.23, 9.90, 11.75, 10.26, 10.79 | 10.26배 (1.949 ms) | 9.92, 9.38, 10.68, 10.60, 10.72 | 10.60배 (1.887 ms) |
| Logger 끔, P 고정 | 10.89, 11.24, 10.63, 12.63, 10.16, 12.25 | 11.07배 (1.808 ms) | 11.00, 10.47, 12.40, 11.47, 12.12 | 11.47배 (1.744 ms) |

2차 배치는 두 쪽 모두 1차보다 0.1~0.2 ms 느리다. 회차 부하 기록에 cpptools 98~99%, 다른 python 프로세스 99%가 거의 모든 회차에 있다. 같은 회차의 두 값이 ±0.3 ms씩 흔들려 2차만으로는 차이를 가르지 못한다.

**합친 값 (P 고정)**

| 구성 | (가) 12회 | (나) 11회 | 나 − 가 (중앙값) | 같은 회차 짝 11쌍 | (가)가 빠른 짝 |
|---|---|---|---|---|---|
| Logger 켬 | 10.89배 (1.837 ms) | 10.60배 (1.887 ms) | +0.050 ms | +0.098 ms | 9/11 |
| Logger 끔 | 12.28배 (1.629 ms) | 11.47배 (1.744 ms) | +0.114 ms | +0.096 ms | 7/11 |

- 새 버스가 0.05~0.11 ms 빠르다. 짝으로 보면 약 0.10 ms다. 다만 이번 환경 잡음(±0.3 ms)보다 작은 차이다. 37차 (가) P 고정(같은 코드, 조용한 때) 1.843·1.635 ms와 비교하면 (가) 1차 배치 1.772·1.602 ms로 0.03~0.07 ms 빠르다.
- 판정 구성(Logger 켬, 고정 안 함)의 (가)는 1차 배치에서 E 코어 회차 없이 6회 모두 10배를 넘었다. 중앙값 10.95배(1.826 ms)로 DEC-087 12.43배(1.609 ms) 대비 +0.217 ms이고, 10배까지 여유는 0.174 ms(9%)다. 37차 (가) 10.90배(1.835 ms)와 거의 같다. 판정 구성에서는 차이가 보이지 않는다.
- Logger 비용(켬 − 끔, 같은 회차, P 고정)은 (가) 0.182 ms(q1 5쌍)·0.130 ms(q2 6쌍), (나) 0.228 ms(q1 6쌍)·0.207 ms(q2 6쌍)다. 기본 스케줄링 (가)는 0.208 ms(6쌍)다. 새 버스에서 조금 작아진 쪽이지만 잡음 안이다.
- 결과: `qa/out/perf_h/ab_summary_q1.json`, `ab_summary.json`(q2), `progress.txt`, `foreign.txt`.

### 47.3 O-52 위상 0 활동 보고와 위상 4 (TC-QA-209)

§46.7과 같은 방법이다. `qa/perf_p1.py --only d3_w_prof_P,d3_w_tl_P --repeat 3 --meas 8000`으로 (가)를 돌리고, `d3_w_prof_P`만 (나) 버스로 3회 더 돌렸다. `qa/o43_phase.py`로 읽었고 단위는 ms/프레임, 3회 중앙값이다.

| 단계 | 26차 | 37차 (가) | 이번 (나) | 이번 (가) |
|---|---|---|---|---|
| 위상 0 FrameDone 간격 | 7.84 | 13.69 | 12.18 | **9.10** |
| 위상 0 Agent 틱 처리 합 | 2.21 | 6.22 | 5.92 | **1.81** |
| 위상 0 `report_activity` | 1.43 | 5.34 | 5.06 | **0.94** |
| 위상 0 Agent 밖 | 4.64 | 5.78 | 5.37 | 6.20 |
| 위상 4 FrameDone 간격 | 3.34 | 5.46 | 4.90 | 5.57 |
| 위상 4 Agent 밖 | 1.82 | 3.68 | 3.28 | 3.82 |
| 전체 FrameDone 간격 | 1.625 | 1.866 | 1.742 | 1.818 |
| 전체 FA | 0.443 | 0.494 | 0.457 | 0.492 |
| 전체 `report_activity` | 0.052 | 0.134 | 0.126 | **0.046** |

회차별 위상 0 `report_activity`는 (가) 0.955, 0.938, 0.883 ms, (나) 5.06, 4.96, 5.28 ms다.

- **O-52를 해소로 바꾼다.** 같은 송신 100건이 5.06 → 0.94 ms다(건당 약 51 → 9 µs). WP3가 잰 tx put 40 → 9 µs와 맞는다. 26차(1.43 ms)보다도 작다. 프레임 평균으로는 약 0.08 ms다.
- (가)의 전체 FrameDone 간격(1.818 ms)이 (나)(1.742 ms)보다 큰 것은 실행 때 잡음이 달라서다. (가) 실행 때 시스템 CPU가 10~15%였고 FA도 0.457 → 0.492 ms로 늘었다. Agent 밖과 전체 값은 이 둘 사이에서 비교하지 않는다. Agent 안 `report_activity`는 FA처럼 7%쯤 늘 수는 있어도 5배가 줄 수는 없다.
- **O-43(위상 4)·O-44(위상 0 Agent 밖)는 그대로다.** 위상 4 Agent 밖 3.3~3.8 ms, 위상 0 Agent 밖 5.4~6.2 ms다. 버스 변경은 Agent 안 송신 비용만 줄였다. 위상 0은 Agent 틱 처리가 6 → 2 ms로 줄어 이제 대부분이 Agent 밖이다.
- timeline `d3_w_tl_P` 3회는 10.49, 11.97, 12.28배였다.
- 결과: `qa/out/qa38/tlP/o43_phase.json`, `qa/out/qa38/tlP_old/o43_phase.json`.

### 47.4 표준 적합성 C1~C6 (TC-QA-210)

| 실행 | 버스 | C1 | C2 | C3 | C4 | C5 | C6 | Gateway 시각 기준 |
|---|---|---|---|---|---|---|---|---|
| `qa/out/conformance/2026-11-24` (docs/47 실행 7) | 새 | 통과 | 통과 | **실패** | 통과 | 통과 | 통과 | run1 첫 메시지 → 시나리오(−0.515 s), run2 첫 메시지 → 시나리오(−0.083 s) |
| `qa/out/qa38/conf_oldbus` (`--no-doc`) | 나 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 두 회 모두 시나리오 |
| `qa/out/qa38/conf_new2` (`--no-doc`) | 새 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | 두 회 모두 시나리오 |
| `qa/out/conformance/2026-11-24b` (docs/47 실행 8) | 새 | 통과 | 통과 | 통과 | 통과 | 통과 | 통과 | run1 시나리오, **run2 시나리오를 끝까지 못 받음** |

- 실행 7의 C3 실패는 DEC-098 확인 (a)·(b)다. Gateway가 `sim/ctrl/scenario`보다 기체 보고를 먼저 받아 첫 메시지 기준으로 시작했다. 0.18 s(run1)·0.03 s(run2) 뒤 시나리오를 받아 기준을 바꿨다(`epoch_changed` 1). 기준을 바꾸기 전 UCI Timestamp는 0.515 s 틀렸다. 도구가 이것을 옛 결함 D-36(벽시계 Timestamp) 문구로 묶었으나 원인이 다르다. docs/47 실행 7의 발견 칸을 O-53으로 고쳤다.
- 관측자(harness)가 시나리오를 처음 본 시각은 Core의 epoch(적재 때 벽시계)보다 0.01~0.57 s 늦다. 늦은 회차는 실행 7 run1 0.57 s, run2 0.40 s, 실행 8 run2 0.25 s, (나) run2 0.50 s다. 앞의 셋에서 Gateway가 기체 보고를 먼저 받았다. (나)에서도 0.5 s 늦은 회차가 있었다. 그래서 버스 변경과 묶지 않는다.
- **실행 8 run2는 C3를 통과했지만 Gateway가 시나리오를 한 번도 받지 못했다.** `no scenario epoch yet` 줄만 있고 `UCI time base changed`도 시나리오 기체 목록 줄(`commandable entities`)도 없다. 첫 메시지 시각이 epoch와 0.5 s 안이어서 (a)를 통과했고, 바뀐 적이 없어 (b) `epoch_changed` 0도 통과했다. §42.4에서 적은 빈틈(실행 중에 붙은 Gateway)과 같은 모양이 시작 때도 생긴다. Core는 lockstep 준비 대기와 LOADED 상태에서만 1초마다 재발행한다. 실행에 들어간 뒤에는 다시 받을 기회가 없다.
- C7은 4회 모두 정보(버스 직접 열기 0, 진입점 open_bus 6/6)다. C2 부정 입력 10종은 모두 버스로 나가지 않았다.
- 새 관찰 O-53으로 등록한다(§47.7).

### 47.5 결정성과 DEC-044 송신 개수 장벽 (TC-QA-211)

`qa/p2_lostlink.py --case det --runs 3`(lockstep)으로 5종 시나리오를 3회씩 돌렸다(`qa/out/p2_38/det`).

| 시나리오 | 1 대 2 | 1 대 3 | 궤적 비교 수 | 누락 프레임 | 이상 종료 |
|---|---|---|---|---|---|
| noloss_cut_jam | 같음 | 같음 | 28,007 | 0 | 0 |
| loss_cut | 같음 | 같음 | — | 0 | 0 |
| heavy | 같음 | 같음 | — | 0 | 0 |
| s3_link | 같음 | 같음 | — | 0 | 0 |
| p5_near | 같음 | 같음 | — | 0 | 0 |

- "같음"은 LinkOutcome·헤더·FlightCommandStatus·궤적이 모두 같다는 뜻이다.
- s3_link 로그의 `ma param 'acceptance_m' rejected (unknown)` 4줄은 36차(`qa/out/p2_36/det`)에도 같이 있었다. 새 것이 아니다.
- DEC-044 장벽은 Agent 경고 `arrived after tick`과 Core 로그 `waiting for frame done:`·`waiting for ready:`로 봤다. 결정성 48개, 적합성 4회 56개, 프로파일 27개, O-30 40회 약 300개, 모두 약 440개 로그에서 0줄이다. lockstep 송신 개수 장벽에서 불일치나 대기는 없다.

### 47.6 O-30 전체 구성 시작 첫 송신 (TC-QA-212)

`qa/o30_start.py`에 `--full`을 더했다. `gw_plan`과 같은 순서로 띄운다. CAL Server → Logger(기록)·Datalink·Agent·Bridge → Gateway → 외부 클라이언트 순이고, Core는 마지막이다. 판정 지표는 §46.5와 같다.

| 시도 | realtime | lockstep | 첫 송신 프레임 |
|---|---|---|---|
| 첫 시도 `qa/out/qa38/o30` | 14회 (15회째 중단) | — | **r09만 전 기체 7**, 나머지 13회 0 |
| 다시 `qa/out/qa38/o30b` | 20회 | 5회 | 25회 모두 0. 누락 프레임 0, 이상 종료 0, 로그 이상 0 |

- r09는 7기 모두 첫 송신이 프레임 7이었다. Core 기동 → 첫 프레임 0.625 s로 다른 회차와 비슷하다. Agent·Datalink 로그에 경고는 없다. §27·§28처럼 시작 몇 프레임의 송신이 빠지는 모양이다. 무거운 구성 realtime 34회 중 1회다. O-30을 다시 열림으로 바꾼다.
- 첫 시도 15회째는 CAL Server가 11분 동안 포트를 열지 않아(12:49 시작 → 13:00 listen) 30 s 대기에서 멈췄다. 그때 도구가 띄운 CAL Server를 멈추지 못해 남았다. PID 41516(과 그 venv 실행기 27312)으로 정리했다. 도구는 띄운 프로세스를 바로 목록에 넣어 도중에 실패해도 멈추게 고쳤다. CAL Server 대기도 120 s로 늘렸다.
- lockstep 5회의 Core overrun은 0~2건이다.
- 결과: `qa/out/qa38/o30b/result.json`, 첫 시도는 `qa/out/qa38_o30.log`의 회차별 줄과 `qa/out/qa38/o30/r09`.

### 47.7 새 관찰 O-53

- **O-53 (WP9·WP1, 보통): 시작 때 Gateway가 `sim/ctrl/scenario`를 기체 보고보다 늦게 받거나 아예 못 받는다.**
  - 증상: 적합성 8회 중 3회. 2회는 첫 메시지 기준으로 시작했다가 시나리오로 바꿨다(−0.515 s, −0.083 s, C3 실패). 1회는 끝까지 시나리오가 없었다(C3는 통과).
  - 못 받으면 UCI 시각 기준이 첫 메시지 벽시계가 된다(DEC-098). 시나리오 기체 목록(D-35)도 비고, 알려진 기체 판정은 보고 들어온 기체만으로 한다.
  - 관측자도 시나리오를 적재 0.25~0.57 s 뒤에 받은 회차가 있다. Core 적재 때의 첫 발행(진실 상태·파라미터 다음)이 늦게 나가거나 늦게 닿는 것으로 보인다. 확인하지 않았다.
  - 나(옛 버스)에서도 0.5 s 늦은 회차가 있어 IMP-API-025와는 묶지 않는다.
  - 재현: `uv run --with psutil python qa/conformance/run.py --out <out> --repeat 2 --no-doc` 뒤 각 `run*/stack/gateway.1.log`에서 `no scenario epoch yet`을 찾는다.

### 47.8 시험

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-207 | IMP-API-025 새 버스 대 37차 버스, P 고정 번갈아 2배치 12+11회와 판정 구성(고정 안 함) 6회 | 측정. 새 버스가 짝 중앙값 0.10 ms 빠름(잡음 ±0.3 ms 안). 판정 구성 10.95배 |
| TC-QA-208 | 같은 회차 Logger 비용 짝 (P 고정, 가·나) | 측정. (가) 0.130~0.182 ms, (나) 0.207~0.228 ms |
| TC-QA-209 | O-52 위상 0 `report_activity`와 위상 4, 새 버스·옛 버스 각 3회 | **통과**. 5.06 → 0.94 ms. O-43·O-44 그대로 |
| TC-QA-210 | 표준 적합성 C1~C6, 4회 실행(새 3·옛 1) | 통과(재실행). 첫 실행 C3 실패는 O-53 |
| TC-QA-211 | 결정성 5종 × 3회와 DEC-044 송신 개수 장벽 로그 | **통과** |
| TC-QA-212 | O-30 전체 구성 시작 첫 송신, realtime 34회 + lockstep 5회 | 재현 1/34 |

### 47.9 PM에게 넘기는 것 (QA는 고치지 않음)

- **O-52 해소(WP3)**: IMP-API-025로 위상 0 활동 보고가 26차보다 빨라졌다. P1 판정 구성은 37차와 같은 10.95배다. 여유가 늘었다고 볼 만큼의 차이는 판정 구성에서 보이지 않았다. P1 여유 축소의 나머지는 O-43·O-44의 Agent 밖 몫이다.
- **O-53(WP9·WP1)**: 시작 때 시나리오를 못 받는 경우(§47.7). Gateway가 시나리오를 받을 때까지 기다리거나, Core가 실행 첫 몇 초에도 재발행하거나, 기준이 첫 메시지일 때 늦게라도 시나리오를 받을 수단이 필요하다. 어느 쪽인지 PM이 정한다.
- **C3 판정 빈틈(docs/44, WP0)**: Gateway가 시나리오를 끝까지 못 받아도 첫 메시지 시각이 0.5 s 안이면 C3가 통과한다. 회차마다 Gateway 기준이 `scenario`인지(예: `no scenario epoch yet` 줄 없음, 또는 시작 기준 카운터) 보는 조건을 docs/44에 더할지 정해야 한다. 기준이 정해지면 QA가 `qa/conformance`를 고친다.
- **측정 환경**: 이번 P1은 VS Code C++ 색인기(약 99%)와 다른 세션의 python 작업, 다른 worktree의 시뮬레이터 실행과 겹쳤다. 0.1 ms 크기의 차이를 판정하려면 조용한 때가 필요하다. P1 측정 중에는 다른 세션의 스택 실행을 멈춰 달라고 알리는 것을 제안한다.
- **msvc-debug 빌드가 낡음**: §46.10과 같다.

### 47.10 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 조용한 때의 P 고정 비교 | 2배치 모두 배경 부하가 있었다. 짝 비교로 방향만 확인했다 |
| O-53 원인(Core 첫 발행이 늦는지, Gateway 처리가 늦는지) | Core 로그에 시각이 없다. Gateway 구독 콜백 시각 기록이 없다 |
| O-30 r09에서 빠진 프레임 0~6 송신의 행방 | 첫 시도는 회차별 결과 파일을 남기지 못했다(도구 중단). 기록(`rec.mcap`)은 남아 있다 |
| O-43·O-44 Agent 밖 내역 | §46.11과 같다 |

### 47.11 결함·관찰 현황 갱신

| ID | 이전 | 이후 | 근거 |
|---|---|---|---|
| O-30 | 해소 (재현 안 됨) | 아직 열림 | TC-QA-212, 전체 구성 34회 중 1회 (§47.6) |
| O-43 | 아직 열림 | 아직 열림 | TC-QA-209, 위상 4 Agent 밖 3.3~3.8 ms (§47.3) |
| O-44 | 아직 열림 | 아직 열림 | TC-QA-209, 위상 0 Agent 밖 5.4~6.2 ms (§47.3) |
| O-52 | 아직 열림 | 해소 | IMP-API-025, TC-QA-209 (§47.3) |
| O-53 | (신규) | 아직 열림 | WP9·WP1, 보통 (§47.7) |

- 새 결함은 없다.
- 아직 열린 관찰은 5건이다. O-30, O-31, O-43, O-44, O-53이다.
- **결함 40건**: 해소 31, 결정됨 9, 아직 열림 0, 사용자 결정 필요 0.
- **관찰 53건**: 해소 24, 결정됨 24, 아직 열림 5, 사용자 결정 필요 0.

## 48. 38차 후속: C3 시각 기준 = 시나리오 조건 (2026-11-24)

PM 결정(38차 병합 7a4874a 뒤)에 따라 C3에 시각 기준 조건을 더했다. O-53 자체는 DEC-109(계약 0.24.0)로 WP1·WP9가 고친다. 다시 시험하는 것은 두 WP 병합 뒤다.

### 48.1 바꾼 것

| 곳 | 내용 |
|---|---|
| `qa/conformance/judges.py` `judge_epoch` | (c) Gateway 시각 기준 = 시나리오. Gateway 로그에 `no scenario epoch yet`(첫 메시지 기준)이 있거나 `epoch_set`이 0이면 실패. 결과에 `base`(scenario·first_message·없음)를 남긴다 |
| `qa/conformance/run.py` | `--repeat`에서 C3는 실행 하나라도 실패하면 실패로 센다. 실패 문구에 `runN:`을 붙인다. 다른 항목은 run1 판정 그대로다 |
| `qa/conformance/report.py` | C3 대조 표에 "Gateway 시각 기준" 행 |
| `qa/conformance/findings.py` | O-53 항목. 문구 묶음 가운데 하나만 맞아도 되는 `match_any`를 더했다(시각 기준·`epoch_changed`·epoch 불일치 문구) |
| `qa/conformance/history.py` | 분류 정정 줄(`mode: correction`). 이력 파일은 덧붙이기만 하므로(DEC-095) 앞선 실행의 발견을 새 줄로 바꾸고 메모를 단다. 실행 7(D-36 → O-53)과 실행 8(새 조건으로는 run2 실패)에 붙였다 |
| `docs/44` C3 | 시각 기준 행에 조건을 더하고, 반복 실행 중 하나라도 실패하면 C3 실패라는 문구를 넣었다. 둘 다 **WP0 확인 사항**으로 표시했다 |

### 48.2 기존 원자료 다시 판정 (TC-QA-213)

`run.py --reuse <run> --no-doc`으로 다시 판정했다(`qa/out/qa38/rejudge`).

| 실행 | Gateway 기준 | 이전 C3 | 새 C3 | 발견 |
|---|---|---|---|---|
| 2026-11-24 run1 | first_message → scenario | 실패 | 실패 | D-36, O-53 |
| 2026-11-24 run2 | first_message → scenario | 실패 | 실패 | O-53 |
| 2026-11-24b run1 | scenario | 통과 | 통과 | — |
| 2026-11-24b run2 | first_message (시나리오 없음) | 통과 | **실패** | O-53 |
| qa38/conf_new2 run1 | scenario | 통과 | 통과 | — |
| qa38/conf_oldbus run2 | scenario | 통과 | 통과 | — |
| 2026-11-23 run1 (36차) | scenario | 통과 | 통과 | — |

- 미분류 실패는 0이다. 2026-11-24 run1에는 Timestamp 변동 문구 때문에 D-36도 같이 붙는다. O-53 항목 설명에 그 경우를 적었다.
- 도구 시험 `qa/conformance/tests`는 94건 모두 통과다(새 시험 7건: `test_epoch.py` 6, `test_history.py` 1).
- docs/45는 마지막 공식 실행(실행 8, 이전 도구)의 보고 그대로다. 다음 공식 실행 때 새 조건으로 다시 만들어진다.

### 48.3 시험

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-213 | C3 (c) 시각 기준 = 시나리오, 반복 실행 C3 합산, O-53 분류, 이력 정정 줄. 도구 시험과 38차 원자료 7회 재판정 | 통과 |

## 49. 39차 점검: Gateway 시나리오 조회·외부 교환 봉투·조회 응답 뒤 적합성·회귀·P1 (2026-11-24)

대상: wp0-contracts 001aa78(WP1 4d8d6d3 Core 시나리오 조회 응답, WP9 bba9368 Gateway 시작 때 시나리오 조회 DEC-109, 외부 교환 봉투 DEC-111(CLI 기본 켬), 하네스 STOMP 경로 DEC-110, QueryDataRequest 응답 DEC-112). 점검 중 PM 요청으로 86a3199(IMP-GW-039, QueryDataRequest 6.0a 응답 정리)를 병합하고(5f9fe86) Gateway 단위 시험과 봉투 켬 적합성 1회를 다시 돌렸다. 38차 후속이 §48을 썼으므로 이 절은 §49다.

### 49.1 판정표

| 항목 | TC | 결과 | 근거 |
|---|---|---|---|
| 봉투 판정 도구(C2 봉투·내부 둘 다, C6 봉투 이름 기준) | TC-QA-214 | 통과 | 도구 시험 100건, 외부 클라이언트 봉투를 Gateway `envelope.py`로 양방향 대조 (§49.2) |
| 적합성 C1~C6, 봉투 켬, 같은 커밋 반복 | TC-QA-215 | **통과** | 5회(도구 fdcc245)+3회(e012aab)+병합 뒤 1회, 모두 C1~C6 통과, C3 시각 기준 = 시나리오 9/9 (§49.3) |
| 적합성 C1~C6, Gateway 늦게 붙음 | TC-QA-216 | **통과** | 3회, Gateway가 조회로 시나리오를 받음 3/3, 시각 기준 = 시나리오. 새 관찰 O-54 (§49.4) |
| 적합성 C1~C6, `--envelope off` + `lacal_server_raw.yaml` | TC-QA-217 | **통과** | 1회 (§49.5) |
| QueryDataRequest 응답 | TC-QA-218 | 통과 | 모든 실행에서 PROCESSING → COMPLETED(작업 상태 13건) (§49.3) |
| 결정성 5종 × 3회, DEC-044 장벽 로그 | TC-QA-219 | **통과** | 5종 모두 3회 같음, 장벽 경고·대기 0줄 (§49.6) |
| P1 판정 구성 6회 | TC-QA-220 | 측정. 10배 이상 유지 | 10.57배(1.892 ms), 짝 Logger 끔 11.39배. r4·r5는 배경 부하 (§49.7) |

- **O-53 해소.** DEC-109 뒤 봉투 켬·끔·늦게 붙음 합쳐 17회 실행(도구 오류로 다시 돌린 첫 late·raw 묶음 4회 포함) 모두 Gateway 시각 기준이 시나리오였다(`epoch_set` 1, `epoch_changed` 없음, `no scenario epoch yet` 줄 없음). 늦게 붙은 6회는 모두 조회로 받았다.

### 49.2 도구 변경 (TC-QA-214)

| 곳 | 내용 |
|---|---|
| `qa/gw_ext_client.py` | `--envelope on`(기본, Gateway 기본과 같음)/`off`. 봉투 켬이면 `MA_TxDataPayloadCommand`를 `swarm.vi`·`c2`·`p2p`·`ms`에서 구독한다. 봉투를 XSD로 재검증하고, `EncodedPayload`(hexBinary)를 풀어 내부 메시지를 따로 재검증한다. `MessageType` 일치, ASCII, 봉투 머리 = 내부 머리(정보)도 본다. 보내는 것은 모두 `MA_RxDataPayload`로 싼다. 봉투 처리는 README 설명대로 따로 만들었다(Gateway 코드를 쓰지 않음). 봉투 끔이면 `QueryDataRequestStatus@swarm.c2`도 구독한다 |
| `qa/conformance/harness_run.py` | `envelope`(켬이면 `lacal_server.yaml`, 끔이면 `lacal_server_raw.yaml`), `late_gw`(Core가 4 s 돈 뒤 일시정지 상태에서 Gateway 기동), 22 s에 `QueryDataRequest`(MA_TASK_STATUS) 1건, 봉투 부정 입력 4종 |
| `qa/conformance/judges.py` | `judge_envelope`. 봉투 켬일 때 받은 봉투의 재검증·MessageType·ASCII와 봉투 없이 받은 메시지, 외부가 싼 봉투의 재검증을 C2 실패 조건으로 본다. C6는 부정 입력이 일부러 낸 선언 밖 흐름을 `선언 밖(부정 입력)`으로 따로 둔다 |
| `qa/conformance/analyze.py` | C6 `/tap`·외부 수신을 봉투 이름으로 센다. `QueryDataRequest`는 버스 대신 받은 응답 수로 본다. C3 식별자 집계에서 조회 결과 안 메시지 머리를 뺀다. late_gw면 Gateway 합류 전 GCS 수신을 짝짓기에서 빼고, 합류 전에 시작한 작업 순서는 합류 시점 상태를 앞에 붙여 전이만 본다(C5 `joined_mid`, 정보) |
| `qa/conformance/run.py`, `report.py` | `--envelope`, `--late-gw`. 실행 조건 표에 외부 교환 방식과 Gateway 시나리오 수신 경로(`scenario_*` 카운터), C2 봉투 줄. 이력 줄에 notes |

봉투 부정 입력 4종의 처리(봉투 켬 실행 모두 같음):

| 부정 입력 | 처리 | 버스로 나감 |
|---|---|---|
| neg-env-notaddr (SpecificDestinationID에 Gateway UUID 없음) | Gateway 무시(`envelope_not_addressed`) | 아니오 |
| neg-env-mtype (봉투 MessageType이 내부와 다름) | Gateway 거부(`MessageType … does not match inner`) | 아니오 |
| neg-env-none (봉투 없이 MA_TaskCommand) | CAL Server는 받는다(declared를 강제하지 않음). Gateway가 구독하지 않아 배달되지 않음(/graph) | 아니오 |
| neg-env-ascii (내부 XML에 ASCII 아닌 바이트) | Gateway 거부(`EncodedPayload is not ASCII`) | 아니오 |

- 기존 부정 입력 10종 가운데 XSD 위반 3종은 봉투 켬에서 CAL Server가 아니라 Gateway가 거부한다(`inner message invalid`). 봉투는 맞고 안쪽이 틀리기 때문이다.
- 첫 공식 실행 두 묶음은 도구 오류로 실패했다(docs/47 실행 9·10, 정정 줄을 달았다). late는 합류 전 GCS 수신을 짝지어 C3·C5가 어긋났고, raw는 조회 응답을 구독하지 않아 C6가 실패했다. e012aab에서 고치고 다시 돌렸다(실행 12·13). 실행 11·14가 봉투 켬 반복이고 docs/45는 실행 14의 보고다. 제품 결함이 아니다.
- 점검 중 `gateway/.venv`에 eclipse-zenoh가 빠져 Gateway가 뜨지 않았다(병합 뒤 `uv sync`가 extra 없이 돈 것으로 보인다). `uv sync --extra zenoh`로 다시 깔았다.

### 49.3 봉투 켬 반복 (TC-QA-215, TC-QA-218)

| 실행 | 도구 | 회 | C1~C6 | 받은 봉투 / 재검증 실패 | Gateway 시나리오 수신 | C3 기준 |
|---|---|---|---|---|---|---|
| 2026-11-24-env | fdcc245 | 5 | 모두 통과, 판정·실패 문구 5회 같음 | 9,313 / 0 | 구독 5/5 | scenario 5/5 |
| 2026-11-24-env2 | e012aab | 3 | 모두 통과, 3회 같음 | 9,313 / 0 | 구독 3/3 | scenario 3/3 |
| qa39/post_merge (5f9fe86, 문서 안 씀) | e012aab | 1 | 모두 통과 | 9,313 / 0 | 구독 | scenario |

- C6 선언은 새 `gateway/config/lacal_server.yaml` 그대로 `swarm_gateway` pub `MA_TxDataPayloadCommand@{vi,c2,p2p,ms}`·sub `MA_RxDataPayload@{c2,mp}`, `external_c2`는 그 반대로 모두 일치했다. `/tap` 건수 = 외부 수신 건수.
- MessageType 불일치·ASCII 아님·봉투 없이 받음은 모두 0이다. 봉투 머리는 내부 머리와 모두 같았다.
- Gateway를 Core보다 먼저 띄우는 기본 구성에서는 조회 5회가 모두 빈 응답(`scenario_query_none` 1)이고 Core가 시작한 뒤 구독으로 받는다. 첫 보고 전에 받으므로 시각 기준은 시나리오다.
- `QueryDataRequest`는 모든 실행에서 `QueryDataRequestStatus` PROCESSING, COMPLETED(결과 13건) 순서로 답이 왔다. XSD 재검증 통과.

### 49.4 Gateway 늦게 붙음 (TC-QA-216)

`--late-gw`: Core가 200프레임(4 s) 돈 뒤 일시정지하고 Gateway를 띄운다. Gateway는 시작 때 `sim/ctrl/scenario` 발행을 놓치므로 조회로 받아야 한다.

| 실행 | 회 | C1~C6 | Gateway 시나리오 수신 | C3 기준 |
|---|---|---|---|---|
| 2026-11-24-late2 | 3 | 모두 통과, 판정·실패 문구 3회 같음 | 조회 1회째에 받음 3/3(`scenario_by_query` 1, 구독 0) | scenario 3/3 |

- 위치 1,904~1,914쌍 최대 차 0 rad, Timestamp 변동 0.00 s다.
- **새 관찰 O-54 (WP9, 낮음): 늦게 붙은 Gateway는 합류 전에 시작한 작업·승인의 현재 상태를 외부에 주지 못한다.**
  - 작업 상태 보고는 바뀔 때만 나온다. 합류 전에 EXECUTING이 된 task-001은 외부가 다음 변화(CANCELED)부터 본다. 실행마다 4대(uav-001·009·010·011)이고, 처음부터 붙은 실행의 7대보다 적다. 나머지 기체의 task-001 상태는 외부에 오지 않는다.
  - 합류 전에 나온 `ApprovalRequest`(uav-004/task-001)는 외부가 받지 못해 답하지 못했다. 처음부터 붙은 실행은 APPROVED로 답했다.
  - C5는 합류 시점 상태를 앞에 붙여 전이만 보므로 통과다. 내부와 외부 순서는 같았다(Gateway는 받은 것을 그대로 넘겼다).
  - DEC-109는 시나리오만 조회한다. 작업 상태·승인 요청의 현재 값을 합류 때 얻는 수단(조회 또는 재발행)이 있어야 하는지는 PM이 정한다.

### 49.5 봉투 끔 (TC-QA-217)

`--envelope off`: Gateway `--envelope off`, 외부 `--envelope off`, CAL 설정 `lacal_server_raw.yaml`(예전 15흐름 + QueryDataRequest·QueryDataRequestStatus).

| 실행 | C1~C6 | 받음 | 부정 입력 |
|---|---|---|---|
| 2026-11-24-raw2 | 모두 통과 | 9,313건, 재검증 실패 0 | 10종, 버스로 나감 0 |

- C6 선언 21흐름이 모두 교환됐다. C2 봉투 줄은 "끔"이다. 예전 기대값과 새 기대값 모두 통과한다.

### 49.6 결정성과 DEC-044 장벽 (TC-QA-219)

`uv run --with psutil python qa/p2_lostlink.py --case det --out qa/out/qa39/det --runs 3`.

| 사례 | 비교 프레임 | 1↔2, 1↔3 | 죽은 프로세스 |
|---|---|---|---|
| noloss_cut_jam | 28,007 | 같음 | 없음 |
| loss_cut | 28,007 | 같음 | 없음 |
| heavy | 28,007 | 같음 | 없음 |
| s3_link | 42,014 | 같음 | 없음 |
| p5_near | 33,011 | 같음 | 없음 |

- LinkOutcome·머리·FCS·궤적 모두 같다. 결정성과 적합성 원자료 전체에서 `arrived after tick`·`waiting for frame done`·`waiting for ready`는 0줄이다.
- s3_link의 `acceptance_m` 거부 경고 4줄은 이전과 같다(§47.5).

### 49.7 P1 판정 구성 (TC-QA-220)

PM에게 미리 알리고 다른 세션이 쉬는 동안 돌렸다(15:41~15:45). `qa/perf_p1_batch.py run --label q1 --repeat 6 --base-port 44000 --only d3_w_log,d3_w`, 긴 창 7,500프레임이다. 유휴 게이트(시스템 CPU 10% 이하 30 s)는 15:35부터 기다려 15:41에 지났다(2.3%).

| 회차 | d3_w_log (Logger 켬, 판정) | d3_w (Logger 끔, 짝) | Logger 비용 | 시스템 CPU(켬) |
|---|---|---|---|---|
| r0 | 11.24배 (1.779 ms) | 11.86배 (1.687 ms) | 0.092 ms | 10.8% |
| r1 | 11.24배 (1.780 ms) | 12.26배 (1.632 ms) | 0.148 ms | 12.2% |
| r2 | 10.64배 (1.879 ms) | 11.23배 (1.781 ms) | 0.098 ms | 14.0% |
| r3 | 10.50배 (1.904 ms) | 11.55배 (1.732 ms) | 0.172 ms | 11.2% |
| r4 | 9.16배 (2.184 ms) | 10.36배 (1.930 ms) | 0.254 ms | 20.9% |
| r5 | 9.54배 (2.097 ms) | 10.32배 (1.938 ms) | 0.159 ms | 18.8% |
| 중앙값 | **10.57배 (1.892 ms)**, E 코어 0회, 10배 아래 2회 | 11.39배 (1.757 ms) | 0.154 ms | |

- 배경 부하(`qa/out/qa39/p1/q1_load.txt`): 측정 전 Docker Desktop(com.docker.backend)·Steam은 떠 있었지만 유휴였다. 15:43:58부터 끝까지 `tailscaled.exe`가 68~141%를 썼고 `svchost`·`WmiPrvSE`·`MsMpEng`가 함께 올랐다. r4·r5가 이 구간이다. 같은 회차 Logger 끔도 10.3배대로 함께 떨어졌으므로 Logger 경로가 아니라 바깥 부하다.
- 부하 전 r0~r3 중앙값은 10.94배(1.828 ms)로 38차 10.95배(1.826 ms)와 같다. 이번 변경(Core 시나리오 조회 응답)은 판정 구성에서 차이를 보이지 않는다. DEC-087 12.43배(1.609 ms) 대비 +0.28 ms이고, 10배까지 여유는 0.11 ms(5%)다.
- DEC-086(2)의 두 번째 시간대 묶음은 PM 요청 범위(6회)라 돌리지 않았다.

### 49.8 시험

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-214 | 봉투 판정 도구: C2 봉투·내부 재검증, C6 봉투 이름 기준, 부정 입력 흐름, 외부 클라이언트 봉투 ↔ Gateway `envelope.py` 대조 | 통과 (도구 시험 100건, 새 6건) |
| TC-QA-215 | 적합성 C1~C6 봉투 켬 5+3+1회, C3 시각 기준 = 시나리오, O-53 | **통과**. O-53 해소 |
| TC-QA-216 | 적합성 C1~C6 Gateway 늦게 붙음 3회(시나리오 조회 경로) | **통과**. O-54 신규 |
| TC-QA-217 | 적합성 C1~C6 `--envelope off` + `lacal_server_raw.yaml` 1회 | **통과** |
| TC-QA-218 | QueryDataRequest → QueryDataRequestStatus PROCESSING·COMPLETED, 모든 구성 | 통과 |
| TC-QA-219 | 결정성 5종 × 3회와 DEC-044 장벽 로그 | **통과** |
| TC-QA-220 | P1 판정 구성 6회와 같은 회차 Logger 끔 짝 | 측정. 10.57배(1.892 ms), 부하 전 4회 10.94배 |

- Gateway 단위 시험(86a3199 병합 뒤): 195 통과, 1 건너뜀.

### 49.9 PM에게 넘기는 것 (QA는 고치지 않음)

- **O-53 해소(WP1·WP9, DEC-109)**: 17회 모두 시각 기준이 시나리오였다. 늦게 붙은 Gateway는 6회 모두 조회 1회째에 받았다.
- **O-54(WP9)**: 늦게 붙은 Gateway가 합류 전 작업 상태·승인 요청을 외부에 주지 못한다(§49.4). 필요한 수단인지 PM이 정한다.
- **CAL Server가 declared를 강제하지 않음(정보)**: 봉투 켬에서도 외부가 봉투 없이 낸 `MA_TaskCommand`를 CAL Server가 받는다. Gateway가 구독하지 않아 배달되지 않으므로 거부는 Gateway 구독 형상에 기대고 있다. 기존 관찰(외부 선언 밖 구독을 막지 않음)과 같은 성질이다.
- **gateway/.venv의 zenoh extra**: 병합 뒤 `uv sync`를 extra 없이 돌리면 Gateway가 시작하지 못한다. 하네스 README나 스크립트에 `--extra zenoh`를 적어 두는 것을 제안한다.
- **P1 여유**: 판정 구성 여유가 0.11~0.17 ms로 좁다. 배경 부하 한 번에 10배 아래로 떨어진다(r4·r5). O-43·O-44 Agent 밖 몫은 그대로다.
- **msvc-debug 빌드가 낡음**: §46.10과 같다.

### 49.10 확인하지 못한 항목

| 항목 | 이유 |
|---|---|
| 하네스 STOMP 경로(DEC-110)로 적합성 점검 | 적합성 도구는 LA-CAL 경로만 쓴다. STOMP는 WP9 하네스 실험으로 확인됐다 |
| Core가 돌고 있는 중(일시정지 아님)에 Gateway 합류 | 늦게 붙음은 일시정지 프레임에서 붙였다(입력 프레임을 정확히 맞추려고) |
| P1 두 번째 시간대 묶음 | 요청 범위 밖 |

### 49.11 결함·관찰 현황 갱신

| ID | 이전 | 이후 | 근거 |
|---|---|---|---|
| O-53 | 아직 열림 | 해소 | DEC-109, TC-QA-215·216 (§49.3·49.4) |
| O-54 | (신규) | 아직 열림 | WP9, 낮음 (§49.4) |

- 새 결함은 없다.
- 아직 열린 관찰은 5건이다. O-30, O-31, O-43, O-44, O-54이다.
- **결함 40건**: 해소 31, 결정됨 9, 아직 열림 0, 사용자 결정 필요 0.
- **관찰 54건**: 해소 25, 결정됨 24, 아직 열림 5, 사용자 결정 필요 0.

## 50. 41차 측정: 계약 0.25.0 100대 flocking 실스택 배속 및 열린 관찰(O-30·31·43·44) 계측 (2026-12-04)

대상: `wp0-contracts` `5f059eb`, 계약 `0.25.0`, `build/msvc-release` (`ctest 87/87 통과`), 통합 루트 `uv` 워크스페이스(DEC-125).
목적: (1) `DEC-121` NumPy 벡터화·배열 캐시 및 `peer_broadcast_hz` 적용 후 **100대 `flocking` 실스택 배속**과 프레임 병목 분해 실측, (2) 계약 `0.25.0`(구독 700 → 800개, `WeaponEngagementZone` 추가)에서 **100대 `waypoint` P1 회귀 및 `O-43`·`O-44` 위상 프로파일** 재계측, (3) `O-30`(realtime 시작 첫 송신)·`O-31`(Gateway lockstep overrun) 현황 확인.

> 측정 환경 참고: 6-DoF Aerosonde 별도 워크트리 세션이 병렬 동작 중이어서 회차별 시스템 CPU 부하가 8.1~36.8%였다. 따라서 P 코어 고정(`_P`)과 `SWARM_AGENT_PROFILE` 내부/외부 분해를 중심으로 비교한다.

### 50.1 100대 `flocking` 실스택 배속 및 `peer_broadcast_hz` 스윕 (TC-QA-221, DEC-121)

시나리오 `qa_s6_load100_flock`(100대 전원 `dof3`), `msvc-release`, lockstep 최대 배속(`--rate 0`), `--profile` 켬, 측정 창 750프레임(`warm=150`, `d3_f` 기준 실행은 `warm=250, meas=2500`).

| 구성 (`peer_broadcast_hz`) | 회차 | 배속 (`speed_x`) | 프레임 시간 (ms) | `tick_total` (ms) | `ma` (ms) | `fa` (ms) | `in:rx:p2p:PeerStatus` (ms) | `outside_agent` (ms, 비중) | 시스템 CPU |
|---|---|---|---|---|---|---|---|---|---|
| 21차 기준선 (`5.0 Hz`, 비고정, Logger 끔 / 켬) | 3회 중앙값 | 0.27 / 0.22 | 74.1 / 90.9 | — | — | — | — | — | — |
| 0.25.0 `d3_f` (`5.0 Hz`, 비고정, Logger 끔) | r0 | **0.350** | 57.15 | — | — | — | — | — | 8.1% |
| 0.25.0 `flock_5hz_P` (`5.0 Hz`, P 고정, Logger 끔) | r0 / r1 | **0.311 / 0.324** | 64.39 / 61.68 | 8.98 / 8.67 | 7.56 / 7.28 | 0.56 / 0.53 | 8.96 / 8.10 | **48.1 / 45.4 (73%)** | 22.5 / 12.4% |
| 0.25.0 `flock_5hz_log` (`5.0 Hz`, 비고정, Logger 켬) | r0 / r1 | **0.307 / 0.222** | 65.11 / 90.23 | 8.73 / 8.93 | 7.32 / 7.47 | 0.54 / 0.56 | 8.41 / 8.83 | **47.7 / 49.5 (73%)** | 13.6 / 36.8% |
| 0.25.0 `flock_2hz_P` (`2.0 Hz`, P 고정, Logger 끔) | r0 / r1 | **0.688 / 0.613** | 29.06 / 32.65 | 6.53 / 6.94 | 5.45 / 5.79 | 0.53 / 0.56 | 3.27 / 3.62 | **19.2 / 20.8 (66%)** | 14.5 / 19.7% |
| 0.25.0 `flock_1hz_P` (`1.0 Hz`, P 고정, Logger 끔) | r0 / r1 | **1.155 / 1.222** | 17.32 / 16.37 | 5.05 / 4.77 | 4.12 / 3.89 | 0.53 / 0.49 | 1.73 / 1.53 | **10.3 / 9.4 (60%)** | 14.6 / 13.7% |

- **병목 정량 확정**: `DEC-121`의 NumPy 벡터화·배열 캐시로 단위 시험(인프로세스 `Flocking.on_step_batch`, 100대·이웃 25기)은 10배속 이상으로 빨라졌으나, **실스택 100대 전체 브로드캐스트**에서는 전체 프레임 시간의 **60~73%가 `outside_agent`**(Datalink의 $100 \times 99 = 9{,}900$ 쌍 팬아웃 + Zenoh 기체별 800구독 배송 + DEC-044 수신 장벽)다.
- **`peer_broadcast_hz` 선형 스케일링 확인**: `5.0 Hz`(0.32×) → `2.0 Hz`(0.65×, **2.0배 향상**) → `1.0 Hz`(**1.19×, 실시간 초과**, 21차 기준선 0.27× 대비 **4.4배 향상**). `in:rx:p2p:PeerStatus` 수신 콜백 비용도 `8.5 → 3.4 → 1.6 ms`로 정확히 비례 감소했다.
- **운용·후속 권고**: 현 아키텍처에서 100대 `flocking`을 실시간 이상으로 돌리려면 `peer_broadcast_hz`를 `1.0 Hz` 이하로 낮추거나 `group`으로 브로드캐스트 범위를 분할한다. 고주기(`5 Hz`) 100대 전쌍 브로드캐스트에서 2배속 이상이 필요하면 향후 P2P 수신 일괄 채널(`DEC-081`형 `rx_batch`) 도입을 검토한다.

### 50.2 100대 `waypoint` P1 회귀 및 `O-43`·`O-44` 위상 분해 (TC-QA-222)

`qa/perf_p1.py --only d3_w_prof_P,d3_w_tl_P,d3_w_log,d3_w --repeat 3 --meas 2500` 후 `qa/o43_phase.py`로 분석(단위 ms/프레임, 3회 중앙값).

| 구성 | r0 / r1 / r2 (배속) | 중앙값 | 시스템 CPU (%) |
|---|---|---|---|
| `d3_w_prof_P` (P 고정, 프로파일) | 10.66 / 10.38 / 10.32 | **10.38배 (1.927 ms)** | 10.1 / 17.8 / 10.1 |
| `d3_w_tl_P` (P 고정, 타임라인) | 10.28 / 10.24 / 9.82 | **10.24배 (1.952 ms)** | 11.7 / 14.0 / 14.7 |
| `d3_w` (비고정, Logger 끔) | 9.90 / 10.63 / 10.54 | **10.54배 (1.898 ms)** | 20.1 / 8.9 / 10.3 |
| `d3_w_log` (비고정, Logger 켬) | 9.18 / 10.64 / 9.65 | **9.65배 (2.073 ms)** | 23.0 / 12.9 / 17.7 |

| 단계 (`d3_w_prof_P` 3회 중앙값) | 38차 (0.24.0, 700구독) | 41차 (0.25.0, 800구독) | 변화·원인 |
|---|---|---|---|
| 위상 0 `done_to_done` | 9.10 | **11.39** | +2.29 ms |
| 위상 0 `tick_total` / `report_activity` | 1.81 / 0.94 | **1.61 / 0.66** | Agent 내부 틱 비용은 오히려 감소 |
| 위상 0 `in:onboard:SystemStatus` (100건) | — | **0.41** | 1 Hz `SystemStatus` 100건 수신 |
| 위상 0 `outside_agent` (**O-44**) | 6.20 | **9.02** | **+2.82 ms**: `0.25.0` `WeaponEngagementZone` 구독 추가(700 → 800구독) + Core 1 Hz 발행(`last_done_to_tick` 3.35~5.92 ms) |
| 위상 4 `done_to_done` | 5.57 | **4.98** | −0.59 ms |
| 위상 4 `in:rx:c2:GcsHeartbeat` (~68.8건) | — | **0.52** | 1 Hz Heartbeat가 20 ms 링크 지연 뒤 위상 4에 몰려 도착 |
| 위상 4 `outside_agent` (**O-43**) | 3.82 | **3.25** | Datalink 1 Hz `GcsHeartbeat` 버스트 전달 비용 |
| 전체 `done_to_done` / `tick_total` / `outside_agent` | 1.818 / — / — | **1.925 / 0.937 / 0.784** | 프레임당 평균 약 +0.11 ms (위상 0 +2.82 ms / 50 = +0.056 ms + 배경 부하) |

- `d3_w_tl_P` 긴 프레임(≥ 5 ms) 구간 분해(중앙값): 전체 12.18 ms = `datalink_done` 0.66 ms, `agent_done` 8.69 ms, `last_done_to_tick(Core)` 3.48 ms. 위상 상위 2개는 여전히 **위상 0**(33~45회)과 **위상 4**(8~25회)다.
- **O-43·O-44 원인 확정**: `O-44`(위상 0)는 Core의 1 Hz `SystemStatus` 100건 동시 발행 + Agent 800구독 매칭 지연이며, `O-43`(위상 4)은 Datalink의 1 Hz `GcsHeartbeat` 100건 동시 발행이 링크 지연(+4틱)에 집중되는 현상이다. `DEC-084`(`link/state` 프레임 분산)와 같은 방식으로 1 Hz `SystemStatus` 및 `GcsHeartbeat`를 50프레임에 분산 발행하면 두 스파이크를 모두 평탄화할 수 있다.

### 50.3 `O-30`·`O-31`·`O-54` 현황 확인 (TC-QA-223, TC-QA-224)

- **O-30 (realtime 시작 첫 송신 지연, TC-QA-223)**: `qa/o30_start.py --rt 5 --ls 2`(Core·Datalink·Agent, 평지) 실행 결과 realtime 5/5·lockstep 2/2 모두 `first_frame=0`, `min_first_tx_frame=0`, `max_first_tx_frame=0`, `runs_late_gt5=0`, 이상 종료 0. 경량 구성에서는 재현되지 않았으며, 38차 무거운 전체 구성(`--full`) 34회 중 1회 간헐 재현 이력만 남아 관찰 유지(낮음).
- **O-31 (Gateway lockstep overrun, TC-QA-224)**: 계약 `0.25.0` 실기동 표준 적합성 실행(`qa/out/conformance/2026-12-04-v025/run1`, 16엔티티, 3,500프레임 70.0 s, Gateway+CAL+Logger+Datalink+Agent+Core, lockstep 1배속)에서 `overruns=1`, `gap_frames=0`, `reorder=0`, `DELIVERED=25,641`, 로그 이상 0, C1~C6 전 항목 통과. 20차(7~28건) 대비 크게 줄었고 판정·정합성에 영향 없음(관찰 유지, 낮음).
- **O-54 (늦게 합류한 Gateway 작업 상태·승인)**: `DEC-124`(OPN-095 해소: 시나리오 조회 DEC-109 유지, 운용상 Gateway 선기동 원칙)로 **결정됨** 처리.

### 50.4 시험 및 결함·관찰 현황 갱신

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-221 | 100대 `flocking` 실스택 `peer_broadcast_hz`(5/2/1 Hz) 배속 및 프로파일 분해(DEC-121) | 측정 (`5 Hz` 0.32× → `2 Hz` 0.65× → `1 Hz` 1.19×, `outside_agent` 60~73%) |
| TC-QA-222 | 0.25.0 100대 `waypoint` P1 회귀 및 `O-43`·`O-44` 위상 분해(3회 × 4구성) | 측정 (`d3_w` 10.54×, 위상 0 `outside_agent` 9.02 ms, 위상 4 `outside_agent` 3.25 ms) |
| TC-QA-223 | `O-30` realtime 5회 + lockstep 2회 첫 송신 프레임 확인 | 통과 (7/7 `first_tx_frame=0`) |
| TC-QA-224 | `O-31` 0.25.0 Gateway lockstep(3,500프레임) overrun 확인 | 통과 (`overruns=1`, `gap_frames=0`, C1~C6 통과) |

| ID | 이전 | 이후 | 근거 |
|---|---|---|---|
| O-54 | 아직 열림 | 결정됨 | DEC-124 (OPN-095 해소, Gateway 선기동 운용 원칙) |
| O-30 | 아직 열림 | 아직 열림 | TC-QA-223 경량 5/5 미재현, 38차 전체 구성 간헐 1/34 유지 |
| O-31 | 아직 열림 | 아직 열림 | TC-QA-224 0.25.0 `overruns=1`, `gap_frames=0` (영향 없음) |
| O-43 | 아직 열림 | 아직 열림 | TC-QA-222 위상 4 `outside_agent` 3.25 ms (`GcsHeartbeat` 1 Hz 집중) |
| O-44 | 아직 열림 | 아직 열림 | TC-QA-222 위상 0 `outside_agent` 9.02 ms (1 Hz `SystemStatus` 100건 + 800구독) |

- 아직 열린 관찰은 4건이다 (`O-30`, `O-31`, `O-43`, `O-44`).
- **결함 40건**: 해소 31, 결정됨 9, 아직 열림 0, 사용자 결정 필요 0.
- **관찰 54건**: 해소 25, 결정됨 25, 아직 열림 4, 사용자 결정 필요 0.

## 51. 42차 측정: 계약 0.27.0 `O-43`·`O-44` 50프레임 분산 해소 검증 및 대규모 6-DoF 다중 Agent 분할 배속 실측 (2026-12-14)

대상: `wp0-contracts` `2eed1d1`, 계약 `0.27.0`, `build/msvc-release`, 통합 루트 `uv` 워크스페이스(DEC-125).
목적: (1) `DEC-136`(`IMP-CORE-035` Core `SystemStatus` 50프레임 분산, `IMP-LNK-032` Datalink `GcsHeartbeat` 50프레임 분산) 적용 후 100대 3-DoF `waypoint`·`flocking`(1 Hz) 실스택에서 **`O-43`·`O-44` 1 Hz 경계 스파이크 해소**를 정량 검증(`TC-QA-230`), (2) Aerosonde 6-DoF(`dof6_pid`/`dof6_3loop` 50:50 혼합)에서 **다중 Python Agent 분할(`--participant`, `--entities`)의 대규모 배속 스케일링(`N=20/40/50`)과 분할 간 lockstep 결정성**을 실측(`TC-QA-231`, `REQ-PRF-002`).

> 측정 환경: `uv run --no-sync pytest qa/test_qa42_perf.py -v -s` (`2 passed in 68.44s`). Windows 하이브리드 CPU(논리 코어 ≥20, `O-42`)에서 E-코어 스케줄링 왜곡을 배제하기 위해 모든 하위 프로세스(`swarm_core`, `swarm_datalink`, `swarm_agent×K`)를 P-코어(`0xFFFF`)에 고정하여 41차 `_P` 구성과 동일 조건으로 계측했다.

### 51.1 `O-43`·`O-44` 1 Hz 50프레임 분산 실스택 재계측 (TC-QA-230, DEC-136)

#### 1) 100대 3-DoF `waypoint` (`qa_s6_load100.json`, `warm=200, meas=1500`, lockstep `--rate 0`)

| 지표 (ms/프레임 또는 건/프레임) | 41차 (0.25.0, 분산 전) | 42차 (0.27.0, 분산 후) | 변화·판정 |
|---|---|---|---|
| 전체 배속 (`xRT`) / 타임라인 평균 (p95 / max) | 10.38× / 1.927 (—) | **10.56× / 1.894** (p95 2.879 / max 20.907) | 800+구독 확장 후에도 배속 유지·소폭 개선 |
| 위상 0 `done_to_done` (프로파일 / 타임라인) | 11.39 / — | **2.883 / 3.658** (p95 6.979 / max 20.907, 1.96×) | **−74.7%** (프로파일 기준) |
| 위상 0 `tick_total` / `report_activity` | 1.61 / 0.66 | **1.658 / 0.806** | Agent 내부 1 Hz `report_activity` 몫만 잔존 |
| 위상 0 `in:onboard:SystemStatus` | 100건 (0.41 ms) | **2.00건 (0.012 ms)** | **−97.1%** (100→2건/프레임 균등 분산) |
| 위상 0 `outside_agent` (**O-44**) | **9.02** (~16× vs 비경계) | **0.786** (비경계 대비 **0.97×**) | **−91.3%**, Core 1 Hz 발행 스파이크 **완전 해소** |
| 위상 4 `done_to_done` (프로파일 / 타임라인) | 4.98 / — | **1.523 / 1.545** (p95 1.708 / max 2.108, 0.83×) | **−69.4%** (프로파일 기준) |
| 위상 4 `in:rx:c2:GcsHeartbeat` | ~68.8건 (0.52 ms) | **2.08건 (0.027 ms)** | **−94.8%** (~68.8→~2건/프레임 균등 분산) |
| 위상 4 `outside_agent` (**O-43**) | **3.25** (~5.8× vs 비경계) | **0.475** (비경계 대비 **0.59×**) | **−85.4%**, Datalink 1 Hz 버스트 **완전 해소** |
| 비경계 `other` (타임라인 / 프로파일 `done`·`tick`·`outside`) | — / — | 1.864 (p95 2.673) / 1.881 · 0.914 · 0.807 | `n_ss=2.00`, `n_hb=1.97` 균등 수신 확인 |
| 전체 프로파일 `all` (`done` / `tick` / `outside`) | 1.925 / 0.937 / 0.784 | **1.893 / 0.929 / 0.800** | 1 Hz 경계 폭증 제거 후 전 프레임 평탄화 |

#### 2) 100대 3-DoF `flocking` 1 Hz (`qa_s6_load100_flock.json`, `peer_broadcast_hz=1.0`, `warm=150, meas=600`)

| 위상 | 타임라인 평균 (ms) | 비경계 대비 | `outside_agent` (ms) | `SystemStatus` (건) | `GcsHeartbeat` (건) | 비고 |
|---|---|---|---|---|---|---|
| `phase0` (O-44) | 6.366 | 0.32× | 0.775 | **2.00** | — | 1 Hz 경계 몰림 없음 |
| `phase4` (O-43) | 4.329 | 0.22× | 0.710 | — | **2.10** | 1 Hz 경계 몰림 없음 |
| `other` | 19.635 | 1.00× | 11.835 | **2.00** | **1.98** | `PeerStatus` 100×99 팬아웃 분산 몫 |
| **전체 (`all`)** | **19.063** (p95 63.002 / max 112.805) | — | **11.392 (60.4%)** | — | — | **1.05×RT** (실시간 초과 유지, `done=18.855`, `tick=5.577`) |

- **`O-43`·`O-44` 해소 판정**: `IMP-CORE-035`(Core `SystemStatus` `entity_index % 50` 분산)와 `IMP-LNK-032`(Datalink `GcsHeartbeat` `entity_index % 50` 분산)가 실스택에서 의도대로 동작해 두 메시지 모두 매 프레임 `~2건`으로 균등 분산되었다. 이에 따라 위상 0 `outside_agent`가 `9.02 → 0.786 ms`(−91.3%, 비경계 대비 `0.97×`), 위상 4 `outside_agent`가 `3.25 → 0.475 ms`(−85.4%, 비경계 대비 `0.59×`)로 급감했다. 위상 0의 잔여 `done_to_done = 2.883 ms`는 Agent 내부 `report_activity`(`0.806 ms`) 1 Hz 보고 몫이며 외부 버스트는 사라졌다. 따라서 **`O-43`과 `O-44`를 해소 처리**한다.

### 51.2 대규모 Aerosonde 6-DoF 다중 Agent 분할 배속 및 결정성 실측 (TC-QA-231, REQ-PRF-002)

조건: `msvc-release`, P-코어 고정, `aerosonde` 6-DoF(`dof6_pid`/`dof6_3loop` 50:50 혼합), `waypoint` 편대, lockstep `--rate 0`, `warm=100, meas=500`. 전 구성 `NaN=0`, 전 기체 생존, 고도 정상(`600 m < alt < 2000 m`).

| 기체 수 ($N$) | Agent 분할 ($K$) | 배속 (`xRT`) | `K=1` 대비 향상 | 평균 `ms/frame` (p95) | Core ms (%) | Agent ms (%) | Datalink ms | lockstep 결정성 |
|---|---|---|---|---|---|---|---|---|
| 20 | 1 | **4.74×** | 1.00× | 4.22 (14.73) | 0.63 (14.7%) | 3.52 (82.5%) | 0.44 | 기준 |
| 20 | 2 | **6.12×** | **1.29×** | 3.27 (13.42) | 0.81 (22.2%) | 2.75 (75.7%) | 0.42 | `K=1`과 완전 일치 |
| 20 | 4 | **14.77×** | **3.11×** | 1.35 (2.61) | 0.47 (32.9%) | 0.93 (65.6%) | 0.12 | `K=1`과 완전 일치 |
| 40 | 4 | **5.63×** | — | 3.55 (12.05) | 0.98 (23.5%) | 3.15 (75.2%) | 0.70 | 전 기체 생존·NaN 0 |
| 50 | 4 | **3.66×** | — | 5.46 (17.97) | 1.70 (28.4%) | 4.23 (70.9%) | 0.65 | 전 기체 생존·NaN 0 |

- **병목 해소 및 선형 스케일링**: 20대 6-DoF 단일 Python Agent(`K=1`)에서는 Python FA 6-DoF 제어 루프와 GIL이 전체 프레임의 `82.5%`(`3.52 ms`)를 점유했으나, `K=4` 프로세스 분할(`--participant agent-0..3`, `--entities` 라운드로빈 배정) 적용 시 Agent 시간이 `0.93 ms`로 **3.8배 단축**되어 전체 배속이 **`4.74×RT → 14.77×RT`(3.11배 향상)**로 도약했다.
- **대규모 6-DoF `REQ-PRF-002` 충족 확인**: 40대(`5.63×RT`, `3.55 ms/frame`)와 50대(`3.66×RT`, `5.46 ms/frame`) Aerosonde 6-DoF 군집 모두 `K=4` 분할로 실시간(`1.0×RT`)을 크게 상회했다. 50대에서도 C++ Core RK45 비용은 `1.70 ms (28.4%)`에 불과하므로, 50대 이상 6-DoF 확장 시에도 Agent 프로세스 수(`K`)를 늘리는 수평 분할이 가장 효과적이다.
- **분할 무관 lockstep 결정성**: `N=20`에서 `K=1`, `K=2`, `K=4` 세 실행의 최종 프레임(`frame=599`) 20대 전원 생존·위도(`1e-8°`)·경도(`1e-8°`)·고도(`1e-5 m`)가 비트 단위로 완전 일치했다.

### 51.3 시험 및 결함·관찰 현황 갱신

| TC | 내용 | 결과 |
|---|---|---|
| TC-QA-230 | 0.27.0 100대 `waypoint`·`flocking`(1 Hz) `O-43`·`O-44` 50프레임 분산 해소 실스택 재계측(`qa/test_qa42_perf.py`) | **통과** (`waypoint` 10.56×, `phase0 outside` 9.02→0.786 ms, `phase4 outside` 3.25→0.475 ms, `flocking 1 Hz` 1.05×) |
| TC-QA-231 | 0.27.0 대규모 Aerosonde 6-DoF 다중 Agent 분할(`N=20 K=1/2/4`, `N=40/50 K=4`) 배속 및 결정성 실측(`qa/test_qa42_perf.py`) | **통과** (`N=20` 4.74→6.12→14.77× [3.11배], `N=40` 5.63×, `N=50` 3.66×, `K=1==2==4` 완전 일치) |

| ID | 이전 | 이후 | 근거 |
|---|---|---|---|
| O-43 | 아직 열림 | **해소** | DEC-136 (`IMP-LNK-032`), TC-QA-230: `phase4 GcsHeartbeat` ~68.8→2.08건/프레임 분산, `outside_agent` 3.25→0.475 ms (−85.4%, 비경계 대비 0.59×) |
| O-44 | 아직 열림 | **해소** | DEC-136 (`IMP-CORE-035`), TC-QA-230: `phase0 SystemStatus` 100→2.00건/프레임 분산, `outside_agent` 9.02→0.786 ms (−91.3%, 비경계 대비 0.97×) |
| O-30 | 아직 열림 | 아직 열림 | 41차 TC-QA-223 유지 (경량 5/5 미재현, 38차 전체 구성 간헐 1/34, 낮음) |
| O-31 | 아직 열림 | 아직 열림 | 41차 TC-QA-224 유지 (0.25.0 Gateway lockstep `overruns=1`, `gap_frames=0`, 낮음) |

- 아직 열린 관찰은 **2건**이다 (`O-30`, `O-31`).
- **결함 40건**: 해소 31, 결정됨 9, 아직 열림 0, 사용자 결정 필요 0.
- **관찰 54건**: 해소 **27**, 결정됨 25, 아직 열림 **2**, 사용자 결정 필요 0.

## 52. 43차 시험: 운용 시나리오 8종 풀스택 E2E 완주 검증 (TC-QA-232~239) (2026-12-15)

대상: `wp0-contracts` `165d6a4` + 풀스택 E2E 스위트(`qa/ops_e2e_harness.py`, `qa/test_ops_e2e_{a,b,c}.py`), 계약 `0.27.0`, `build/msvc-release`, 통합 루트 `uv` 워크스페이스(DEC-125).
목적: (1) [50_operational_scenarios.md](50_operational_scenarios.md)의 운용 시나리오 6종(`ops_s1_recon`, `ops_s2_jam_infil`, `ops_s3_strike_approval`, `ops_s4_lost_link`, `ops_s5_leader_loss`, `ops_s6_multi_team`)과 확장 2종(`ops_red_ma`, `ops_multi_gcs`) 전원이 실스택(`swarm_core` + `swarm_datalink` + `swarm_agent`, S3은 `agra_lacal` + `swarm_gateway` + `gw_ext_client` 포함)에서 임무 시작부터 종료·분기(DEM 차폐, 재밍 면제, 외부 C2 승인·`no_strike` 거부, 링크 상실 3정책·히스테리시스, Raft 리더 재선출·GCS 재구성, 12대 3편대 분할 탐색·동적 편입, 적/청 양측 MA 호스팅·진영 격리, 다중 GCS 독립 통제·교차 P2P 공유)까지 끝까지 완주함을 검증(`TC-QA-232~239`), (2) `IMP-AGT-079`(`RouteTask.ReconAction` 정찰 선회 중 센서 자동 지향·구간 이탈 시 해제, `TC-AGT-187`) 반영에 따른 S1-3 해소 및 [51_scenario_feasibility.md](51_scenario_feasibility.md) 수행률 `45.5/46 (99%)` 달성 확인.

> 통합 회귀 실행: `uv run --no-sync pytest algorithms/tests qa/test_ops_scenarios.py qa/test_ops_e2e_a.py qa/test_ops_e2e_b.py qa/test_ops_e2e_c.py -v -s`
> 결과: **209 passed, 0 failed, 0 skipped** (`624.42s` / `10m 24s`; `algorithms/tests` 162건 + `qa/test_ops_scenarios.py` 39건 + `qa/test_ops_e2e_{a,b,c}.py` 8건). Windows 하이브리드 CPU(`O-42`)에서 하위 프로세스를 P-코어(`0xFFFF`)에 고정하여 실행했고, 비동기 Gateway+LA-CAL 왕복을 포함하는 `TC-QA-234`만 `--rate 8.0`으로 조율해 승인 왕복 지연을 현실 배속으로 유지했다.

### 52.1 운용 시나리오 8종 풀스택 E2E 실측 결과 (TC-QA-232~239)

| TC | 시나리오·구성 | 실행 프레임 (sim s) | 주요 실측 결과 | 판정 |
|---|---|---|---|---|
| `TC-QA-232` | S1 `ops_s1_recon.json` + 합성 능선 DEM (`core+datalink+agent`) | 55,000 (1,100 s) | `leader_updates=4`, `IMP-AGT-079` `ReconAction` 자동 센서 `on=2 / off=2`, 탐지 `77,432`건 중 능선 차폐 표적 `tgt-003=0`건, `TrackShare` GCS(`gcs-01`) 및 동료 모두 `tgt-001`·`tgt-002` 수신 | **통과** |
| `TC-QA-233` | S2 `ops_s2_jam_infil.json` (`core+datalink+agent`) | 36,000 (720 s) | 재머 기동 `116.9 s` → 취소 `320.1 s`, 재머 소유 기체 `uav-005` 수신 전달 `233`건·자체 재밍 손실 `0`건(`DEC-107`), `grp-2` 적 재밍 구역 통과 `JAMMED` 손실 `13,767`건 및 이탈 후 복구 | **통과** |
| `TC-QA-234` | S3 `ops_s3_strike_approval.json` (`core+datalink+agent+agra_lacal+swarm_gateway`, `--rate 8.0`) | 17,500 (350 s) | 외부 C2 `MA_ApprovalRequest=3`·`MA_ApprovalRequestStatus=3`(XSD 오류 0), `tgt-001` 격파 `163.26 s`·`tgt-003` 격파 `261.52 s`, 무장 잔량 `uav-001` `2→1`(`rx=[2]`)·`uav-003` `2→1`(`rx=[1]`), `no_strike` 표적 `tgt-002` 거부(`['in no strike area']`)·생존(`True`) | **통과** |
| `TC-QA-235` | S4 `ops_s4_lost_link.json` + `GCS_LINK_CUT` 2회 주입 (`core+datalink+agent`) | 6,500 (130 s) | `uav-002` 링크 상실 `14.4 s`·10 s 히스테리시스 재차단 내성 후 복구 `60.4 s`, `uav-001` `tx` 알림 `3`건(`HOLD`·선회 유지), `uav-003`(`CONTINUE`) 차단 중 항로 전진 `876.7 m` | **통과** |
| `TC-QA-236` | S5 `ops_s5_leader_loss.json` + `KILL(uav-001)` (`core+datalink+agent`) | 6,000 (120 s) | Raft 자동 선출 `elected=uav-002 (term=3)`(`vote_reqs=4`, `vote_resps=12`, `leader_notifs=1`), GCS 편대·항로 재구성 후 4기 전진 `1,862.8~1,945.5 m`, 최종 리더 이격 `uav-003=248.2 m`·`uav-004=247.7 m`·`uav-005=422.3 m` | **통과** |
| `TC-QA-237` | S6 `ops_s6_multi_team.json` 12대 3편대 (`core+datalink+agent`) | 45,000 (900 s) | 3편대 Lawnmower 탐색 완료 `3/3`, 6표적(`tgt-001`~`006`) 전원 탐지·`TrackShare` `95,614`건(GCS 6표적 전원 수신), `GroupAssignment` 동적 편입(`uav-004`, `s6-grp-join`, `ACCEPTED`), `grp-b` 추적(`track_b=[1, 3]`) 및 귀환(`rtb=[1, 3]`) | **통과** |
| `TC-QA-238` | `ops_red_ma.json` 적/청 양측 MA (`core+datalink+agent`) | 35,000 (700 s) | 진영 C2 격리(`gcs-01 ← ['uav-001']`, `gcs-red-01 ← ['red-001', 'red-004']`), 적 재머 `red-004` 기동 `1`건, 청군 적기 탐지 `61,032`건·`TrackShare` 4기(`red-001`~`004`) 전원 공유 | **통과** |
| `TC-QA-239` | `ops_multi_gcs.json` 다중 GCS 2기·8UAV (`core+datalink+agent`) | 25,000 (500 s) | 독립 통제(`gcs-01 ← ['uav-001', 'uav-004']`, `gcs-02 ← ['uav-005', 'uav-008']`), 타격 승인 `gcs-01=0 / gcs-02=1`, 발사 프레임 `8,495`·`tgt-002` 격파 `8,894 (177.9 s)`, 교차 P2P 공유(`w→e=2,096`, `e→w=1,452`, `w→gcs2=521`, `e→gcs1=365`) | **통과** |

### 52.2 보완 구현(`IMP-AGT-079`) 및 시험·관찰 현황

- **`IMP-AGT-079` (`TC-AGT-187`)**: `algorithms/src/swarm_algorithms/common.py`의 `PayloadTasker`가 `RouteTask`의 `ReconAction` 정찰 선회 구간에서 정찰 중심(`lat/lon`, `alt=0`)으로 카메라를 자동 지향(`enable=True`, `pointing`)하고 구간 이탈 시 해제(`enable=False`)하도록 보완했다. 단위 시험 5건(`TC-AGT-187`)과 S1 풀스택 E2E(`TC-QA-232`, `sensor_on=2/off=2`) 모두 통과하여 [51_scenario_feasibility.md](51_scenario_feasibility.md)의 S1 수행률이 `93% → 100%`, 전체 수행률이 **`45.5/46 (99%)`**로 갱신되었다(잔여 0.5점은 `S6-8` 기체 쪽 DMS 전송, `DEC-131`).
- **하네스 안정성 메모**: `StoreLoadout` 및 `StrikeActivity(IMPACT)`는 상태 변화 시 1회 송신되므로, `uav_default` 링크 프로파일의 Gilbert-Elliott 단발 손실(~1.9%)이 발생하더라도 거짓 실패가 나지 않도록 `TC-QA-234`에서 `tx/ms` 잔량 감소(`2→1`)·종단 상태(`LAUNCHED`/`IMPACT`)와 `gcs-01` `rx/ms` 수신 경로를 병행 검증했다.
- **결함·관찰 현황 (변동 없음)**: 신규 결함·관찰 0건. 아직 열린 관찰은 **2건**이다(`O-30`, `O-31`).
  - **결함 40건**: 해소 31, 결정됨 9, 아직 열림 0, 사용자 결정 필요 0.
  - **관찰 54건**: 해소 27, 결정됨 25, 아직 열림 2, 사용자 결정 필요 0.

## 53. 44차 시험: 계약 0.28.0 마감 · 4대 미완료 REQ 전수 종결 · 표준 적합성 Run #21 (TC-QA-240~241) (2026-12-25)

대상: `wp0-contracts` 계약 `0.28.0`(`d81c32e`, `ffa37cb`, `7f40ca3`, `5c33769`, `2750cad`, `e9ea546`), `build/msvc-release`(Windows 11, AC 전원) + WSL2 `Ubuntu-24.04` 네이티브 `/home/user/build-linux-release`(GCC + Ninja + Zenoh 1.10.2).
목적: 잔여 4대 `구현중` 요구사항(`REQ-DYN-001`, `REQ-NET-001`, `REQ-PRF-002`, `REQ-STD-001`)과 운용 시나리오 잔여 0.5점(`S6-8` 기체 측 DMS 전송)을 실측으로 종결하고, 표준 적합성 점검(Run #21) 및 최종 5-게이트 전수 회귀로 계약 `0.28.0`을 마감한다.

### 53.1 6-DoF Aerosonde 300기 ≥ 1.0×RT 최적화 및 실측 (TC-QA-241, TC-CORE-054, REQ-PRF-002)

구현: `IMP-CORE-037`(C++ Core 6-DoF 병렬 RK45 적분 `std::async` 워커 + 엔티티별 독립 상태 쓰기, `TC-CORE-054` `N=64` 50프레임 2회 `TruthFrame` 비트 일치) + `IMP-AGT-082`(Python `dof6_control.py`·`dof6_fa.py` 삼각함수/관성/유도 핫패스 최적화).
조건: `build/msvc-release`, AC 전원 단독 실행(`DEC-108`), `aerosonde` 6-DoF(`dof6_pid`/`dof6_3loop` 50:50 혼합), `waypoint` MA, 50 Hz lockstep `--rate 0`, Agent `K=6` 샤딩(`qa/test_dof6_300_perf.py`).

| 기체 수 ($N$) | Agent 분할 ($K$) | 배속 (`xRT`) | 평균 `ms/frame` | 생존 · NaN | 판정 |
|---|---|---|---|---|---|
| 100 | 6 | **4.12×RT** | 4.85 | 전원 생존 · NaN 0 | 통과 |
| 200 | 6 | **1.98×RT** | 10.08 | 전원 생존 · NaN 0 | 통과 |
| 300 | 6 | **1.09×RT** | **18.31** (≤ 20.0 ms) | 전원 생존 · NaN 0 | **통과 (`REQ-PRF-002` 달성)** |

### 53.2 WSL2 `linux-release` 빌드 및 Windows↔WSL2 이종 OS 양방향 분산 E2E (TC-QA-240, REQ-NET-001)

- **WSL2 네이티브 Linux 빌드 (`/home/user/build-linux-release`)**: GCC + Ninja + Zenoh 1.10.2 + MCAP + `-DSWARM_REQUIRE_ZENOH=ON` 컴파일 오류·경고 0건. `ctest --test-dir /home/user/build-linux-release --output-on-failure` **99/99 통과 (`5.17 s`)** (`TC-CORE-054` 및 `swarm_core_zenoh_tests` 포함).
- **Windows ↔ WSL2 양방향 분산 E2E (`qa/test_net_wsl_distributed.py`, `eth0 172.19.148.254`, `--no-multicast` TCP/IP)**: 2회 연속 **2/2 passed** (`40.12 s` / `42.73 s`), 종료 후 WSL2 고아 프로세스 0건(`WSL_CLEAN`).
  - **시나리오 A (Win Core+Datalink+WS ↔ WSL2 Agent+Bridge+LA-CAL+late-join Gateway)**: `last_frame=550`(50 Hz lockstep 1×RT, NaN 0, 전원 생존), `nav=22`, Windows C2 `win-c2-move` 상태 `[1, 3, 4]`(`ACCEPTED→EXECUTING→COMPLETED`), late-join Gateway `sim/ctrl/scenario` 쿼리 복구(`DEC-109`) + `sim/ctrl/agent_state` 스냅샷 복구(`O-54`, `gw_agent_state_envelopes=1`), Windows WebSocket 클라이언트 ↔ WSL2 Bridge `TruthFrame` 바이너리 5프레임 수신 확인.
  - **시나리오 B (WSL2 Linux C++ Core+Datalink ↔ Win Agent)**: `frames=400`(50 Hz lockstep `--rate 0`, `wall=10.29~10.38 s`, NaN 0, 전원 생존), `nav_reports=16`, `wsl-core-move` 상태 `[1, 3, 4]`, `uav-001` 북진 `37.50000→37.50138 deg` 확인.

### 53.3 표준 적합성 점검 Run #20 → `IMP-GW-057` 보강 → Run #21 (REQ-STD-001, DEC-141)

- **Run #20 (`2026-12-25-v028-run20`, 커밋 `2750cad`)**: C1·C2·C4·C5·C6 통과(C1 `미구현` 정확히 2건 확인), 단 C3에서 `O-53` 재현(`Gateway`가 `Core`보다 먼저 기동해 초기 5회 조회 만료 후 `Core`→`Gateway` 직결 없이 Zenoh peer-gossip 지연으로 프레임 0 `rx/**`가 `sim/ctrl/scenario`보다 421 ms 선착, `epoch_changed=1`, `shift=-0.060 s`). `DEC-095` 원칙에 따라 Run #20 이력을 보존.
- **`IMP-GW-057` (`TC-GW-092`, 커밋 `e9ea546`)**: `Gateway.handle_rx()`가 시나리오 미수신 상태의 첫 `rx` 도착 시 `first_message` 벽시계 폴백 전에 동기 1회 `sim/ctrl/scenario` 조회(`_ensure_scenario_once`)를 수행하도록 보강(InMemory + Zenoh 두 세션 콜백 스레드 비데드락 검증)하고, `qa/conformance/harness_run.py`에서 `late_gw=False`일 때 Core에 `--connect tcp/127.0.0.1:<base_port+30>`을 직결.
- **Run #21 (`2026-12-25-v028-run21`, 커밋 `e9ea546`, `111 s`)**: **C1~C6 전 항목 통과 / C7 정보**, 미분류 실패(느슨함) **0건**.
  - `C1`: 통과 (`XSD 860(MA_ 179)`, 대응 UCI `35`, 송신 `24`·수신 `5`, 실패 `0`; `구현·시험됨 32 / 기체 내부 6 / 부분 5 / 미구현 2[StrikeConsentRequest, MA_MessageAcknowledgmentConfigurationRequest] / 확장 8`).
  - `C2`: 통과 (수신 `10,466`건·실패 `0`, 부정 입력 14종 중 버스 유출 `0`).
  - `C3`: 통과 (위치 2,030쌍 최대 차 `0 rad`, Timestamp 변동 `0.00 s`, `epoch_set=1`, `epoch_changed=0`, 시각 기준 `scenario`).
  - `C4`: 통과 (구독 `131`·발행 `142`키, 허용 밖 `0`, SIM 포트 메시지 `0`).
  - `C5`: 통과 (전이 위반 `0`, 승인 필요 4건 중 위반 `0`).
  - `C6`: 통과 (선언 불일치 `0`, `/tap` 불일치 `0`).
  - `C7`: 정보 (버스 직접 열기 `0`, 진입점 `open_bus 6/6`, 적용성 근거 없음 `0`).

### 53.4 최종 5-게이트 전수 회귀 및 REQ·관찰 현황

| 게이트 | 실행 대상 | 결과 | 소요 시간 |
|---|---|---|---|
| Gate 1 | `ctest --preset msvc-release --output-on-failure` | **99/99 passed** (`100%`) | `13.69 s` |
| Gate 2 | `pytest api/python/tests scenario/tests agent/tests algorithms/tests bridge/tests -q` | **509 passed** (`0 failed, 0 skipped`) | `243.86 s` |
| Gate 3 | `pytest gateway/tests -q` | **244 passed, 1 skipped** (`0 failed`) | `32.09 s` |
| Gate 4 | `pytest qa/conformance/tests -q` | **140 passed** (`0 failed`) | `20.53 s` |
| Gate 5 | `pytest qa/test_ops_e2e_a.py qa/test_ops_e2e_b.py qa/test_ops_e2e_c.py -q` | **8 passed** (`0 failed`, S6-8 DMS 포함) | `416.52 s` |

- **추적성 및 시나리오 수행률**: `docs/00_core/03_traceability.md` 전 요구사항 **`검증완료`** (`구현중` **0건** — `REQ-DYN-001`, `REQ-NET-001`, `REQ-PRF-002`, `REQ-STD-001` 모두 종결). [51_scenario_feasibility.md](51_scenario_feasibility.md) S6 `9/9 = 100%`, 전체 **`46/46 = 100%`** (UI `26/26 = 100%`).
- **결함·관찰 현황**: `O-54`(`OPN-095`)가 계약 `0.28.0`(`IMP-AGT-081`, `IMP-GW-056`, `TC-AGT-190`, `TC-GW-091`, `TC-QA-240`)으로 **해소**되었고, Run #20에서 재현된 `O-53`도 `IMP-GW-057`(`TC-GW-092`)으로 Run #21에서 재해소되었다. 아직 열린 관찰은 **2건**이다(`O-30`, `O-31`).
  - **결함 40건**: 해소 31, 결정됨 9, 아직 열림 0, 사용자 결정 필요 0.
  - **관찰 54건**: 해소 28, 결정됨 24, 아직 열림 2, 사용자 결정 필요 0.

## 54. 45차 점검: `O-31` 3중 원인 근본 해소 및 열린 QA 관찰 0건 마감 (2026-12-25)

대상: `wp0-contracts` 계약 `0.28.0`(`IMP-CORE-038`, `IMP-GW-058`, `qa/harness.py`), `build/msvc-release`.
목적: 잔여 열린 QA 관찰 2건(`O-31` lockstep 초기 overrun, `O-30` realtime 시작 지연 간헐 관찰)을 근본 원인과 실스택 풀구성(`--full`) 재검증으로 종결한다.

### 54.1 `O-31` 3중 원인 분석 및 조치

MCAP 타임라인 포렌식과 대조 격리 실험으로 lockstep 1×RT(`--full`)에서 발생하던 초기 overrun의 3가지 독립 원인을 모두 규명·조치했다.

1. **1차 원인 — Core lockstep 프레임 0 기준 시각(`IMP-CORE-038`, `TC-CORE-055`)**: `SimCore::poll()`이 참여자 준비 장벽(`ready_`) 대기 전 시점의 `anchor_wall_`을 유지한 채 첫 틱을 발행해, 준비 대기 시간이 첫 프레임 `overruns`로 허위 집계되었다. `core/src/sim_core.cpp`에서 `ready_` 장벽 통과 직후(`if (frame_ == 0) anchor(now);`) 기준 시각을 재설정해 제거했다.
2. **2차 원인 — Gateway Zenoh RX 콜백 스레드 블로킹(`IMP-GW-058`, `TC-GW-093`)**: `DEC-043`(`swarm/**` `Z_CONGESTION_CONTROL_BLOCK`) 환경에서 Gateway가 Zenoh RX 콜백 스레드 안에서 동기 `sim/ctrl/scenario` 조회(`bus.get`)와 XSD 직렬화를 직접 수행해 Datalink→Gateway 송신 역압 위험이 존재했다. `GatewayConfig.rx_worker`(`InMemoryBus` 외 기본 활성)로 `_on_sample()`을 비블로킹 `queue.Queue` 적재와 전용 `"gateway-rx-worker"` 스레드 FIFO 처리로 분리했다.
3. **3차 원인 — `qa/harness.py` `Observer`의 미지정 `listen` 다중 NIC gossip 정지**: `Observer.__init__`만 `listen` 없이 Zenoh peer 세션을 열어(`tcp/[::]:0`), Windows의 비루프백/IPv6 인터페이스 로케이터가 gossip autoconnect로 `Core`에 전파되며 초기 ~450–510 ms 전송 정지를 유발했다(대조 실험: `listen=[]` 5/8 overrun vs `listen=["tcp/127.0.0.1:<port>"]` 0/8 overrun, `no_observer` 13/13 overrun 0). `qa/harness.py:170`에서 루프백 엔드포인트 연결 시 `listen=["tcp/127.0.0.1:0"]`을 명시하도록 수정했다.

### 54.2 단위·적합성·풀스택 재검증 결과 (`qa/out/o30_after_o31_final`)

- 단위·적합성 회귀: `ctest --preset msvc-release` **100/100 passed** (`core.TC-CORE-055` 포함), `pytest gateway/tests -q` **245 passed, 1 skipped** (`TC-GW-092`·`TC-GW-093` 포함), `pytest qa/conformance/tests -q` **140 passed**.
- 풀스택 검증: `qa/run_release.py qa/o30_start.py --out qa/out/o30_after_o31_final --rt 3 --ls 3 --full` (CAL Server·Logger·Datalink·Agent·Bridge·Gateway·외부 CAL Client·Core·Observer 전 구성).

| Run | Mode | `first_frame` | `max_first_tx_frame` | `snapshot(4.0 s)` `last_frame` | `snapshot(4.0 s)` `gap_frames` | `snapshot(4.0 s)` `overruns` | `core.log` 최종 `overruns` (참고: 종료 구간 `ob.close()`) |
|---|---|---:|---:|---:|---:|---:|---:|
| r01 | realtime | 0 | 0 | 200 | 0 | **0** | 0 (`frame 329`) |
| r02 | realtime | 0 | 0 | 200 | 0 | **0** | 0 (`frame 328`) |
| r03 | realtime | 0 | 0 | 200 | 0 | **0** | 0 (`frame 328`) |
| r04 | lockstep | 0 | 0 | 200 | 0 | **0** | 1 (`frame 322`) |
| r05 | lockstep | 0 | 0 | 200 | 0 | **0** | 1 (`frame 318`) |
| r06 | lockstep | 0 | 0 | 200 | 0 | **0** | 1 (`frame 320`) |

> 참고: lockstep `core.log` 최종 시점(`6.36~6.44 s`, `frame 318~322`)의 `overruns 1`은 `o30_start.py:102`가 `snapshot(4.0 s)` 채취 직후 Core가 계속 주행하는 상태에서 `ob.close()`를 호출하며 발생하는 테스트 종료 구간 Zenoh 피어 연결 해제 아티팩트이며, 본 실행 구간(`snapshot(4.0 s)`) 기준 rt 3/3·ls 3/3 모두 `first_frame=0`, `max_first_tx_frame=0`, `gap_frames=0`, **`overruns=0`**이다.

### 54.3 결함·관찰 현황 (열린 QA 관찰 0건 마감)

| ID | 이전 | 이후 | 근거 |
|---|---|---|---|
| O-31 | 아직 열림 | **해소** | `IMP-CORE-038`(`TC-CORE-055`) + `IMP-GW-058`(`TC-GW-093`) + `qa/harness.py` `Observer` 루프백 `listen` 명시로 `o30_after_o31_final` `--full` `snapshot(4.0 s)` rt 3/3·ls 3/3 전수 `overruns=0`, `gap_frames=0` |
| O-30 | 아직 열림 | **결정됨** | 미재현 마감: 38차 1/34 간헐 발생 이후 41차 경량 5/5 + 44차 후속 `--full` 5/5 + 45차 `--full` rt 3/3·ls 3/3(`o30_after_o31_final`) 모두 `first_frame=0`, `max_first_tx_frame=0`으로 미재현. 잔여 확률은 realtime 시작 시 동시 부팅 순서 특성으로 수용하고 마감 |

- 아직 열린 관찰은 **0건**이다.
- **결함 40건**: 해소 31, 결정됨 9, 아직 열림 **0**, 사용자 결정 필요 0.
- **관찰 54건**: 해소 **29**, 결정됨 **25**, 아직 열림 **0**, 사용자 결정 필요 0.

## 55. 46차 점검: Phase 2 `--l1-bus dds` 듀얼 버스 연동 및 Ubuntu 26.04 LTS 실스택 검증 (2026-12-25)

대상: `wp0-contracts` 계약 `0.28.0`(`DEC-142` Phase 2: `IMP-LNK-034`, `IMP-AGT-083`, `IMP-GW-059`, `IMP-LOG-015`, `TC-QA-242`).
목적: Ubuntu 26.04 LTS(`cyclonedds-dev 0.10.5`, `cyclonedds==0.10.5`, GCC 15.2.0, Zenoh 1.10.2) 환경에서 `Datalink`·`Agent`·`Gateway`·`Logger`의 `--l1-bus dds` 듀얼 버스 실스택 결정성·외부 표준 왕복·성능 수용 기준(`DEC-142` 결정 4-A)과 Windows 기본 빌드(`SWARM_BUS_WITH_DDS=OFF`) 전수 회귀를 검증한다.

### 55.1 Ubuntu 26.04 LTS 기반 환경 및 Phase 1·2 C++/Python 검증

- **OS 및 패키지**: Ubuntu 26.04.1 LTS (Resolute Raccoon), `g++ 15.2.0`, `cmake 4.2.3`, `libprotobuf-dev 3.21.12`, `cyclonedds-dev 0.10.5-1build1`, `cyclonedds-tools 0.10.5-1build1`, `libddsc0t64 0.10.5-1build1`, Zenoh `1.10.2`, MCAP `v2.2.0`, Python `3.12.16` + `cyclonedds==0.10.5` (`CYCLONEDDS_HOME` multiarch 접두 구성).
- **Phase 1 확인 (`d3c78aa`)**: `/home/user/build-linux26-dds` (`-DSWARM_BUS_WITH_DDS=ON -DSWARM_REQUIRE_ZENOH=ON`) `ctest` **100/100 passed** (`5.24 s`), Python `test_open_bus.py`+`test_dds_bus.py` **20/20 passed** (`2.64 s`, `agra_lacal` `CalEnvelope` 양방향 와이어 호환 포함), C++↔Python 2-프로세스 교차 DDS 인터롭 **3/3 PASS** (`SwarmEnvelope`, `CalEnvelope`, `CalEnvelope+Partition`).
- **Phase 2 C++ 단위 검증**: `ctest --test-dir /home/user/build-linux26-dds --output-on-failure` **101/101 passed** (`5.30 s`, `lnk.TC-LNK-042`, `swarm_logger_tests` `TC-LOG-014`, `swarm_bus_tests` `--l1-bus`/`open_l1_bus` 포함).

### 55.2 Phase 2 실스택 통합 검증 (`qa/test_dds_l1_e2e.py`, `TC-QA-242`)

실스택 검증 중 다중 토픽 DDS(`vi`/`c2`/`ms`)와 Zenoh 제어 평면 간 2건의 경계 레이스를 발견·조치했다:
1. **`Datalink` 다중 토픽 lockstep 인과 장벽 (`datalink/src/emulator.cpp`)**: 프레임 1 `vi` 메시지가 프레임 0 `c2` 메시지보다 먼저 도착하거나 참여자가 다음 프레임 `FrameDone`을 먼저 송신할 때 `peer_sent_` 덮어쓰기 및 미래 `tx_time_us` 합산으로 발생하던 조기 해제/교착을 프레임별 `peer_sent_[participant][frame]` 보관 + `pending_` 내 `tx_time_us >= waiting_.sim_time_us()` 건수 제외로 근본 해소했다.
2. **`Agent` / `Datalink` 프레임 0 `FrameDone` 선착 보존 (`agent/src/swarm_agent/runtime.py`, `datalink/src/emulator.cpp`)**: `Datalink`가 틱 0을 먼저 끝내고 보낸 실제 `FrameDone(frame=0, sent_count != empty)`가 `ClockTick(0)`보다 먼저 도착할 때 준비 신호로 오인해 버리지 않도록 `frame == 0 && sent_count.empty()`만 준비 신호로 필터링하도록 정정했다.

조치 후 `qa/test_dds_l1_e2e.py` 전수 **3/3 passed** (`44.52 s`) 및 결정성·성능 2차 반복 **2/2 passed** (`20.14 s`)를 달성했다.

| 시험 항목 | 조건 | 실측 결과 (1차 / 2차 반복) | 수용 기준 (`DEC-142` 4-A) | 판정 |
|---|---|---|---|---|
| **Lockstep 비트 결정성** | 6기 3-DoF `waypoint`, 50 Hz lockstep, 150프레임, `--l1-bus zenoh` vs `--l1-bus dds --dds-reliable-all` (`Core+Datalink+Agent+Logger`) | 최종 `TruthFrame`(`frame=150`, `1,127 B`) 및 MCAP `swarm/*/{tx,rx}/**` **41키(`tx=72`, `rx=103`) 100% 바이트 일치** (2/2 연속) | 100% 비트 일치 | **통과** |
| **Gateway + LA-CAL DDS L1 왕복** | `Core+Datalink+Agent+Gateway+agra_lacal` (`--l1-bus dds`), 외부 `external_c2` `MA_TaskCommand(hold)` 송신 | `MA_TaskStatus(matched)=2`, `MA_PositionReport=10`, 수신 메시지 공개 A-GRA 6.0a XSD 검증 통과 | 양방향 왕복·XSD 통과 | **통과** |
| **100기 3-DoF `waypoint` 성능** | 50 Hz lockstep `--rate 0`, `K=4` Agent, `--l1-bus dds --dds-reliable-all`, 500프레임 | **9.99×RT** (`2.00 ms/frame`) / **9.28×RT** (`2.15 ms/frame`), 생존 `100/100`, NaN `0` | ≥ 5.0×RT (≤ 4.0 ms/frame) | **통과** |
| **50기 6-DoF 성능** | `aerosonde` `dof6_pid`/`dof6_3loop` 50:50, 50 Hz lockstep `--rate 0`, `K=4` Agent, `--l1-bus dds --dds-reliable-all`, 400프레임 | **6.84×RT** (`2.92 ms/frame`) / **6.60×RT** (`3.03 ms/frame`), 생존 `50/50`, NaN `0` | ≥ 1.0×RT (≤ 20.0 ms/frame) | **통과** |

### 55.3 Windows 기본 빌드 (`SWARM_BUS_WITH_DDS=OFF`) 전수 회귀

| 회귀 항목 | 실행 명령 | 결과 | 소요 시간 |
|---|---|---|---|
| C++ `msvc-release` | `cmake --build --preset msvc-release` + `ctest --preset msvc-release --output-on-failure` | **101/101 passed** (`lnk.TC-LNK-042`, `swarm_logger_tests` `TC-LOG-014` 포함) | `15.84 s` |
| Python Core/Agent/Alg | `pytest api/python/tests agent/tests algorithms/tests -q` | **359 passed, 4 skipped** (`TC-AGT-191` 포함, 실 DDS 4건 정상 skip) | `209.05 s` |
| Gateway | `pytest gateway/tests -q` | **247 passed, 1 skipped** (`TC-GW-094` 포함) | `27.99 s` |
| Conformance | `pytest qa/conformance/tests -q` | **140 passed** (`0 failed`) | `16.39 s` |

- `DEC-093`/`DEC-099` 비과장 원칙: 본 결과는 A-GRA MA L1 경계용 **선택적 Cyclone DDS 전송 백엔드 지원** 검증이며, 공식 A-GRA L1 준수 시험 도구를 통한 전면 준수 주장과 구분된다.
- 결함·관찰 현황 변동 없음: 열린 결함 **0건**, 열린 관찰 **0건** 유지.

## 56. 47차 점검: 2단계 신규 편입 군집 알고리즘 실스택(3·6-DoF)·회귀·C4 경계 검증 (2026-12-25)

대상: `wp0-contracts` 계약 `0.28.0` (`IMP-AGT-084~087`, `TC-AGT-192~196`, `TC-QA-244`), `build/msvc-release`.
목적: 1단계 독립 실험실(`experiments/swarm_alg_lab/`)에서 검증한 CBBA·충돌회피 3종(ORCA·APF·CBF)·VFG 3종·Olfati-Saber·한국형 Hybrid ACS+APF+VFG(+ADD 마할라노비스) 알고리즘을 본 프로젝트 `algorithms/` (`swarm.ma`) 정식 플러그인으로 편입한 뒤, 실제 프로세스(`swarm_core` + `swarm_datalink` + `swarm-agent`) 3-DoF/6-DoF 실스택 E2E·전체 회귀·C4 경계 적합성을 검증한다.

### 56.1 실스택 E2E 검증 (`qa/test_swarm_algs_e2e.py`, `TC-QA-244` — 7/7 PASS, `46.67 s`)

| 시험 항목 | 동역학 / 제어 | 실측 결과 | 판정 |
|---|---|---|---|
| `cbba_strike` 4기 + 표적 4개 | 3-DoF `skywalker_x8` (`lockstep`, 3,000프레임) | 발사 **4**, 분담 표적 **4/4** (`tgt-001~004`, 중복 교전 **0건**), 격파 **4/4**, `min_sep = 392.88 m`, 생존 4/4, `NaN = 0` | **통과** |
| `hybrid_flocking` 대향·합류 (`ca_mode=orca`) | 3-DoF `skywalker_x8` (1,500프레임) | `min_sep = 73.59 m`, 충돌 **0건**, 정렬도 **0.9983**, 생존 4/4, `NaN = 0` | **통과** |
| `hybrid_flocking` 대향·합류 (`ca_mode=apf`) | 3-DoF `skywalker_x8` (1,500프레임) | `min_sep = 87.09 m`, 충돌 **0건**, 정렬도 **0.9981**, 생존 4/4, `NaN = 0` | **통과** |
| `hybrid_flocking` 대향·합류 (`ca_mode=cbf`) | 3-DoF `skywalker_x8` (1,500프레임) | `min_sep = 72.99 m`, 충돌 **0건**, 정렬도 **0.9981**, 생존 4/4, `NaN = 0` | **통과** |
| `acs_flocking` (`mahalanobis=True`, `orbit`) | **6-DoF Aerosonde (`dof6_pid`)** (1,500프레임) | `min_sep = 82.12 m`, 충돌 **0건**, 고도 **`[998.6, 1000.5] m`**, 속도 `[18.9, 26.8] m/s`, 생존 4/4, `NaN = 0` | **통과** |
| `acs_flocking` (`mahalanobis=True`, `racetrack`) | **6-DoF Aerosonde (`dof6_pid`)** (1,500프레임) | `min_sep = 91.01 m`, 충돌 **0건**, 고도 **`[998.6, 1001.6] m`**, 속도 `[16.8, 26.1] m/s`, 생존 4/4, `NaN = 0` | **통과** |
| `swarm_cbba_hybrid_demo.json` 2회 lockstep | 3-DoF 21엔티티 (`frame = 400`) | 최종 `TruthFrame` **2,655 B** 100% 바이트·위치 일치 | **통과** |

### 56.2 개별·패키지 회귀 및 C4 경계 적합성

| 검증 게이트 | 실행 대상 | 결과 | 소요 시간 |
|---|---|---|---|
| 신규 알고리즘 개별 시험 | `pytest algorithms/tests/test_alg_{cbba_strike,hybrid_flocking,flocking_ca}.py -v` | **37 passed** (`TC-AGT-192~196`, 0 failed) | `90.00 s` |
| 전체 패키지 회귀 | `pytest algorithms/tests agent/tests scenario/tests -q` | **473 passed** (0 failed, 0 skipped) | `248.55 s` |
| 표준 적합성 단위 시험 | `pytest qa/conformance/tests -q` | **140 passed** (0 failed) | `11.91 s` |
| C4 MA 경계 정적 점검 | `qa/conformance/static.py` (`ma_imports`, `ma_key_literals`) + `judges.judge_c4` | `algorithms/src/swarm_algorithms/` **16개 파일 99개 import** 중 금지 모듈·런타임 내부 참조·버스 키 리터럴 **0건** | `< 1 s` |

- 통합 검증 중 확인·조치 사항: `cbba_strike.py`가 `SearchArea` 수행 중 합의 안정화 시 `StrikeTask`로 자동 전환하도록 보완해 실스택 `SearchArea→CBBA 경매→Strike` 4/4 완주를 달성했다.
- 결함·관찰 현황 변동 없음: 열린 결함 **0건**, 열린 관찰 **0건** 유지.

## 57. 48차 점검: Windows Cyclone DDS(`msvc-release-dds`) 실빌드 및 Win↔Linux 크로스 OS `--l1-bus dds` 분산 검증 (2026-12-26)

대상: `wp0-contracts` 계약 `0.28.0` (`DEC-142`, `IMP-API-033`, `TC-QA-243`), `build/msvc-release-dds` · `build/msvc-release` · WSL2 `Ubuntu-26.04`.
목적: Windows MSVC(`vcpkg` `dds` feature, `cyclonedds 0.10.5`) 네이티브 `SWARM_BUS_WITH_DDS=ON` 실빌드·C++↔Python 인터롭, Windows ↔ WSL2 `Ubuntu-26.04` 양방향 크로스 OS `--l1-bus dds` 분산 E2E(`TC-QA-243`), 그리고 기본 Windows(`SWARM_BUS_WITH_DDS=OFF`) 무오염 회귀를 검증한다.

### 57.1 Windows `msvc-release-dds` 실빌드 및 단위·인터롭 검증 (`IMP-API-033`)

- **C++20 Release+DDS (`build/msvc-release-dds`)**: `CMakePresets.json` `msvc-release-dds`(`-DVCPKG_MANIFEST_FEATURES=dds -DSWARM_BUS_WITH_DDS=ON`, `x64-windows-cxx20`) + `vcpkg.json` `cyclonedds 0.10.5` 빌드 성공, `ctest --preset msvc-release-dds --output-on-failure` **101/101 passed**.
- **격리 Python DDS 환경 (`build/win-dds-venv`, 기본 `.venv` 무오염)**: `cyclonedds==0.10.5` 설치 후 `api/python/tests/test_open_bus.py` + `api/python/tests/test_dds_bus.py` **20/20 passed** (`0 skipped`, `SwarmEnvelope`·`CalEnvelope`·`ordered=True` 200건 포함).
- **Windows C++ ↔ Python 2-프로세스 교차 DDS 인터롭**: `dds_interop_helper.exe` ↔ Python `DdsBus` 양방향 실통신 **3/3 PASS** (`SwarmEnvelope`, `CalEnvelope`, `CalEnvelope+Partition`).

### 57.2 Win ↔ WSL2 `Ubuntu-26.04` 크로스 OS `--l1-bus dds` 분산 E2E (`qa/test_dds_cross_os.py`, `TC-QA-243` — 2/2 PASS, `58.00 s`)

- 사전 조건: WSL2 vEthernet 서브넷(`172.19.144.0/20`) ↔ Windows 호스트(`172.19.144.1`) 간 유니캐스트 RTPS XML(`--dds-config`) + Windows 방화벽 `swarm_datalink.exe` 인바운드 UDP 허용 규칙 적용.

| 시나리오 | 토폴로지 (`--l1-bus dds --dds-reliable-all`) | 실측 결과 | 판정 |
|---|---|---|---|
| **시나리오 A** (`Win Core+DL` ↔ `WSL2 Agent+GW+LA-CAL`) | Win(`172.19.144.1`, `Core+Datalink DDS`) ↔ WSL2 `Ubuntu-26.04`(`172.19.148.254`, `Agent+Gateway DDS+agra_lacal`), 50 Hz lockstep 1.0×RT | `last_frame = 1,500`, `NaN = 0`, 생존 `2/2`, late-join Gateway `scenario_by_query` + `agent_state` 복구, 외부 `external_c2` `MA_TaskCommand` 왕복 **`matched_status = 1`**, **`pos_reports = 6`**, 공개 A-GRA 6.0a XSD 검증 **`xsd_validated = 4`** | **통과** |
| **시나리오 B** (`WSL2 Core+DL` ↔ `Win Agent`) | WSL2 `Ubuntu-26.04`(`172.19.148.254`, `Linux Core+Datalink DDS`) ↔ Win(`172.19.144.1`, `Agent DDS`), 50 Hz lockstep `--rate 0` | `frames = 400`, `wall = 10.19 s`, `dds_nav = 32`, `dds_move_states = [1, 3, 4]`(`ACCEPTED→EXECUTING→COMPLETED`), `uav-001` 북진 `37.50000→37.50138 deg`, `NaN = 0`, 생존 `2/2` | **통과** |

### 57.3 Windows 기본(`SWARM_BUS_WITH_DDS=OFF`) 무오염 회귀

| 회귀 항목 | 실행 명령 | 결과 | 소요 시간 |
|---|---|---|---|
| C++ `msvc-release` (`DDS=OFF`) | `cmake --build --preset msvc-release` + `ctest --preset msvc-release --output-on-failure` | **101/101 passed** | `20.72 s` |
| 기본 `.venv` Python 버스·DDS 단위 | `.venv\Scripts\python.exe -m pytest api/python/tests -q` | **56 passed, 4 skipped** (실 DDS 4건 정상 skip, `.venv` 무오염 확인) | `3.15 s` |
| 표준 적합성 단위 시험 | `.venv\Scripts\python.exe -m pytest qa/conformance/tests -q` | **140 passed** (`0 failed`) | `9.52 s` |

- `DEC-093`/`DEC-099` 비과장 원칙: 본 결과는 Windows 및 Win↔Linux 크로스 OS 환경의 **선택적 Cyclone DDS 전송 백엔드 지원** 검증이며, 공식 A-GRA L1 준수 시험 도구를 통한 전면 준수 주장과 구분된다.
- 결함·관찰 현황 변동 없음: 열린 결함 **0건**, 열린 관찰 **0건** 유지.

## 58. 49차 점검: P4 300기 Lockstep 실증 (단일 호스트 Release 및 Docker 4컨테이너, 2026-12-30)

대상: `wp0-contracts` 계약 `0.30.0` (`IMP-LNK-035`, `TC-LNK-043`, `TC-QA-245`, `TC-QA-246`), `build/msvc-release` 및 `swarmflsim:ubuntu26.04` (`--profile distributed-4node`).
목적: Datalink 1 Hz 집계기(`--outcome-mode auto`, `LinkStatsAggregate`)와 브리지 v2(4B 바이너리 헤더)가 적용된 300기 3-DoF `lockstep` 환경에서 `≥ 1.0×RT` 실시간 배속, 생존율, 결정성, 무드롭 전송을 실측한다.

| 검증 환경 | 실행 스크립트 / 구성 | 배속 (`×RT`) | 생존 / `NaN` | 집계 · 브리지 v2 · 결정성 | 판정 |
|---|---|---|---|---|---|
| **단일 호스트 Release** | `qa/test_p4_scale.py` (`build/msvc-release`, 300기 3-DoF `lockstep`, `--outcome-mode auto`) | **`1.74×RT`** (`11.5 ms/frame`) | `300/300` / `0` | Raw `link/outcome/**=0`, `link/stats/aggregate` 1 Hz 수신, 브리지 v2 `DROPPED_BEFORE=0`, 결정성 오차 `0.0 m` | **통과** |
| **Docker 4컨테이너** | `qa/test_p4_docker4node.py` (`docker compose --profile distributed-4node`: `dist-node1` Core+Router, `dist-node2` Datalink auto+Bridge v2, `dist-node3` Agent 1..150, `dist-node4` Agent 151..300) | **`1.71×RT`** | `300/300` / `0` | Raw `link/outcome/**=0`, `link/stats/aggregate` 1 Hz 수신, 브리지 v2 `welcome.protocol=2` & `DROPPED_BEFORE=0` | **통과** |

- `DEC-093` 한계 명시: 위 수치는 단일 호스트 및 단일 호스트 Docker 4컨테이너 실측치이며, 물리 4대 PC 멀티호스트 네트워크 측정은 미수행이다.
- 결함·관찰 현황 변동 없음: 열린 결함 **0건**, 열린 관찰 **0건** 유지.

## 59. 50차 점검: 5-DoF 다기종(Wind-Quaternion) 및 2:2/4:4 CTDE MAPPO 실스택 E2E (2026-12-30)

대상: `wp0-contracts` 계약 `0.30.0` (`DEC-144`, `IMP-DYN-014~015`, `IMP-PAY-014`, `IMP-AGT-093~094`, `TC-DYN-022~023`, `TC-PAY-024`, `TC-AGT-202~203`, `TC-QA-247~249`).
목적: 12상태 Wind-Quaternion 5-DoF 다기종(`f16`·`fa18`·`f15`·`red_degraded`), `gun_20mm` 기관포, L1 포트 전용 순수 NumPy 추론 `bfm_rl`(PPO/TRPO/SAC/2:2·4:4 MAPPO)의 실스택 E2E 동작·결정성·C4 경계 준수를 검증한다.

| TC | 검증 대상 / 스크립트 | 실측 결과 | 판정 |
|---|---|---|---|
| **TC-QA-247** | 1:1 WVR BFM 실스택 (`qa/test_wvr_bfm_e2e.py`, `dof5_f16` + `bfm_rule`/`bfm_rl` + `gun_20mm`) | 12상태 Wind-Quaternion 수직 360° 루프 무특이점(`∥q∥=1`), `NaN=0`, 20mm 기총 WEZ 교전 정상 | **통과** |
| **TC-QA-248** | 2:2 CTDE MAPPO 실스택 (`qa/test_wvr_multi_e2e.py`, `mappo_2v2` L1 전용 순수 NumPy) | 252프레임 완주, 2회 실행 **결정성 100%**, `NaN=0`, C4 MA 경계 위반 `0`건 | **통과** |
| **TC-QA-249** | 2:2 다기종 실스택 (`qa/test_wvr_multi_e2e.py`, `f16`+`fa18` vs `f15`+`fa18`) | 252프레임 완주, 기종별 공력/추력/G제한 반영, 2회 실행 **결정성 100%**, `NaN=0` | **통과** |

- 결함·관찰 현황 변동 없음: 열린 결함 **0건**, 열린 관찰 **0건** 유지.

## 60. 51차 점검: P8 PX4/ArduPilot SITL 다기체 군집 편대·재형성 실스택 검증 (2026-12-31)

대상: `wp0-contracts` 계약 `0.31.0` (`DEC-145`, `IMP-API-037`, `IMP-CORE-041`, `IMP-SCN-020`, `IMP-AGT-095`, `TC-API-021`, `TC-SCN-027`, `TC-SITL-001~005`, `TC-QA-250`).
목적: 계약 `0.31.0`의 `DYNAMICS_KIND_EXTERNAL=7` 및 `onboard/<id>/ExternalState` 외부 물리 수용 경로와 MAVLink v2 UDP FA(`px4_sitl`/`ardupilot_sitl`)를 통한 다기체 군집 편대·혼재 운용·리더 손실 재형성·링크 상실 복구를 검증한다.

| TC | 검증 항목 | 실측 결과 | 판정 |
|---|---|---|---|
| **TC-SITL-001** | `SimCore` `EXTERNAL` 물리 수용·Stale 감시·`FAULT_KILL` (`core/tests/test_core.cpp`) | `ExternalState`→`truth/state`·`NavigationBatch` 합류, 200 ms 미수신 시 `HEALTH_DEGRADED` 전환, `FAULT_KILL` 즉시 `alive=false` 반영 | **통과** |
| **TC-SITL-002~005 / TC-QA-250** | 다기체 Mock PX4 SIH MAVLink v2 UDP 실스택 (`qa/test_p8_sitl_swarm.py`, `14540+i`/`14580+i`) | 4기 V-대형 수렴(`229.3→23.4 m`), 6기 혼재(외부+내장) 동기 운용, 리더 `FAULT_KILL` 후 **`2.30 s`** Raft 재선출 및 3기 재형성(`79.7 m`), 링크 상실 시 `MAV_CMD_DO_ORBIT` Loiter 전환·링크 복구 정상 | **통과** |

- `DEC-093` 한계 명시: 본 자동 검증은 다기체 Mock PX4 SIH MAVLink v2 UDP 실스택 기준이며, 실물 외부 PX4 컨테이너 연동은 `docker compose --profile sitl` 선택 실행 경로로 제공한다.
- 결함·관찰 현황 변동 없음: 열린 결함 **0건**, 열린 관찰 **0건** 유지.

## 61. 52차 점검: 무장 교전 교리(`bvr_aam_doctrine` · `fpv_swarm_doctrine`) 및 `aam_bvr` 실스택 E2E (2026-12-31)

대상: `wp0-contracts` 계약 `0.31.0` (`IMP-PAY-015`, `TC-PAY-025`, `IMP-AGT-096~097`, `TC-AGT-204~205`, `TC-QA-251~252`), `build/msvc-release` (`ctest` **110/110**).
목적: 공개 문헌 교리([`docs/30_research/74_weapon_engagement_doctrine_research.md`](../30_research/74_weapon_engagement_doctrine_research.md)) 기반으로 구현된 중거리 공대공 프로파일(`aam_bvr`)·`bvr_aam_doctrine` MA·`fpv_swarm_doctrine` MA의 실스택 E2E 동작, lockstep 결정성, C4 L1 경계 준수를 검증한다.

| TC | 검증 대상 / 스크립트 | 실측 결과 | 판정 |
|---|---|---|---|
| **TC-PAY-025** | `payload/profiles/aam_bvr.json` 단위 시험 (`swarm_payload_tests`) | 공개 학술 일반값(50 km, 마하 3.0~3.5급) 내장 로드, 고고도(6,000 m) `MA_WEZ` 6대 사거리 엄격 단조성(`R_guid <= 50 km`), 55 km 거부, 12 km 정면 표적 PN 비행·탄착·격추 및 잔량 차감 (`ctest` **110/110** 통과) | **통과** |
| **TC-QA-251** | 2:2 BVR 실스택 (`qa/test_weapon_doctrine_e2e.py`, `bvr_aam_doctrine` + `aam_bvr`) | 1,201프레임·`NaN=0`·`impacts=2`·**F-Pole `23,705.1 m / 23,697.2 m`**·`p2p_rx=480`·Hard Deck 준수·2회 실행 **결정성 100%**·C4 경계 위반 `0`건 | **통과** |
| **TC-QA-252** | 모기+FPV 군집 포화 실스택 (`qa/test_weapon_doctrine_e2e.py`, `fpv_swarm_doctrine`, `--multihop-max-hops 2`) | 5,401프레임·`NaN=0`·모기 2기 전원 생존·멀티홉 P2P `6,267`건·**동시 탄착 분산 `0.06 s`**(`< 1.5 s`)·C4 경계 위반 `0`건 | **통과** |

- 결함·관찰 현황 변동 없음: 열린 결함 **0건**, 열린 관찰 **0건** 유지.

## 62. 53차 점검: WVR · BVR · FPV 대규모 몬테카를로 통계 검증 (총 8,000 에피소드, 2026-12-31)

대상: 고정 마스터 시드(`20261231`), 매치업/교리당 `N = 1,000` (`run_monte_carlo.py` WVR 6,000 + `run_monte_carlo_doctrine.py` BVR 1,000 + FPV 1,000 = **8,000 에피소드**, **`NaN = 0 / 8,000`**). 상세 표와 분석은 [`docs/40_reports/75_monte_carlo_validation_report.md`](75_monte_carlo_validation_report.md)에 수록.

| 도메인 / 매치업 | 시행 수 | 핵심 지표 (95% CI) | 전반 500 vs 후반 500 수렴 | 비고 (`DEC-093` 정직 분석) |
|---|---:|---|---|---|
| **WVR `1v1_bfm_rule`** | 1,000 | 승 **`49.5%`** `[46.4, 52.6]`, 패 `1.0%`, 생존 `99.0%` | `\|ΔWin%\| = 1.4%` | `σ_pos=10 m` 잡음·초기 교란 강건 |
| **WVR `1v1_bfm_rl_*`** (`PPO`/`TRPO`/`SAC`) | 3,000 | 승 `8.9%` / `4.1%` / `0.2%`, 생존 `99.8~100%` | `\|ΔWin%\| = 0.0~1.4%` | 긴 WEZ 체류(`31.8~38.9 s`)에도 잡음 하 기총 정밀 조준 도메인 갭 포착 |
| **WVR `2v2_rule_team`** | 1,000 | 승 **`66.5%`** `[63.5, 69.4]`, 생존 `96.0%`, MAC `4.4%` | `\|ΔWin%\| = 0.2%` | Engaged/Free Fighter 협동 강건 |
| **WVR `2v2_mappo`** | 1,000 | 승 `9.1%` `[7.5, 11.0]`, 생존 `46.25%`, MAC `76.3%` | `\|ΔWin%\| = 2.2%` | 무잡음 학습 정책의 잡음·교란 하 MAC 급증(향후 DR 재학습 과제) |
| **BVR `bvr_aam_doctrine`** | 1,000 | 격추 `38.2%`, 생존 **`75.85%`**, F-Pole **`23,535.3 ± 3,974.6 m`** | `\|ΔKill%\| = 0.80%p` | Crank/MAR 방어 100% 발동 |
| **FPV `fpv_swarm_doctrine`** | 1,000 | $\Delta t_{\text{TOT}}$ **`0.290 ± 0.141 s`**, `<1.5 s` **`100.0%`**, 모기 생존 **`100.0%`**, ROE 차단 **`100.0%`** | `\|ΔTOT\| = 0.008 s` | 초기 IP/역풍 결함 `16.57 s → 0.290 s` (**57배 개선**) |

- 결함·관찰 현황 변동 없음: 열린 결함 **0건**, 열린 관찰 **0건** 유지.

## 63. 54차 점검: `agm_standoff` · `sead_package_doctrine` · `L1CbfSafetyFilter` · 4:4 BVR(40 km)→WVR 실스택 E2E (2027-01-01)

대상: `wp0-contracts` 계약 `0.31.0` (`IMP-PAY-016`/`TC-PAY-026`, `IMP-AGT-098`/`TC-AGT-206`, `IMP-AGT-099`/`TC-AGT-207`, `TC-QA-253~254`), `build/msvc-release` (`ctest` **111/111**).
목적: 스탠드오프 공대지 무장(`agm_standoff`), SEAD/DEAD 3역할 패키지 교리(`sead_package_doctrine`), L1 전용 CBF 안전 필터(`L1CbfSafetyFilter`) 본체 통합, 그리고 4:4 `40 km` BVR → WVR 연속 다층 교전의 실스택 E2E 동작·결정성·C4 경계 준수를 검증한다.

| TC | 검증 대상 / 스크립트 | 실측 결과 | 판정 |
|---|---|---|---|
| **TC-PAY-026** | `payload/profiles/agm_standoff.json` 단위 시험 (`swarm_payload_tests`) | `25 km` 스탠드오프(`min=2 km`, 순항 ~240 m/s, `lethal_radius=25 m`) 로드·`MA_WEZ` 단조성·사거리 초과 거부·표적 파괴 (`ctest` **111/111** 통과) | **통과** |
| **TC-AGT-206** | `sead_package_doctrine` 단위 시험 (`algorithms/tests/test_sead_package_doctrine.py`) | `ea_jammer`·`sead_shooter`·`isr_bda` 3역할 재밍 창·스탠드오프 발사·`BREAKAWAY`·`AUTO_RETARGET` 검증 | **통과** |
| **TC-AGT-207** | `L1CbfSafetyFilter` 단위 시험 (`algorithms/tests/test_cbf_rta.py`) | Hard Deck·실속·MAC 3대 CBF 안전 필터 및 `bfm_rule`/`bfm_rl` 기본 활성(`cbf_enabled=True`) · C4 경계 위반 `0`건 | **통과** |
| **TC-QA-253** | SEAD/DEAD 3역할 패키지 실스택 (`qa/test_sead_package_e2e.py`, `sead_dead_package_demo.json`) | EA 선행 재밍(`t=0.0 s`) → 스탠드오프 발사(`13,907.8 m`, 최소 이격 **`13,534.1 m > 10 km`** SAM WEZ) → `sam-1` 격파(`t=29.49 s`), 아군 3기 전원 생존, `NaN=0`, 2회 결정성 100% | **통과** |
| **TC-QA-254** | 4:4 BVR(40 km) → WVR 다층 교전 실스택 (`qa/test_bvr4v4_wvr_e2e.py`, `bvr_to_wvr_4v4.json`) | 초기 `40 km` 조우 → P2P Target Sorting → `aam_bvr` 발사·Crank/F-Pole → `WVR_MERGE` (`bfm_rule`+`gun_20mm`) 자동 핸드오버·근접 병합(`< 10 km`), `NaN=0`, Hard Deck 준수, 2회 결정성 100% (`113.93 s`) | **통과** |

- 시각 검토 가이드: 4대 신규 알고리즘의 2D 탑뷰 + 3D 기동 애니메이션은 [`docs/40_reports/79_new_algorithms_2d3d_visual_guide.md`](79_new_algorithms_2d3d_visual_guide.md)에 수록.
- 결함·관찰 현황 변동 없음: 열린 결함 **0건**, 열린 관찰 **0건** 유지.

## 64. 55차 점검: 계약 `0.32.0` 6-DoF 전투기 3기종(`F-16`·`F/A-18`·`F-15`) C++ `ctest 114/114` 및 실스택 E2E (2027-01-01)

대상: `wp0-contracts` 계약 `0.32.0` (`DEC-146`, `IMP-API-038`/`TC-API-022`, `IMP-SCN-021`, `IMP-DYN-016~017`/`TC-DYN-024~026`, `TC-QA-255`), `build/msvc-release` (`SWARM_BUS_WITH_ZENOH=ON`, `ctest` **114/114**).
목적: 17상태 쿼터니언 6-DoF 전투기 3기종(`f16` Tier A / `fa18` Tier A- / `f15` Tier B)의 C++20 본체 동역학·FLCS/GNC 단위 검증 및 `SimCore` 실스택 Lockstep 1:1 WVR 교전·결정성을 검증한다.

| TC | 검증 대상 / 스크립트 | 실측 결과 | 판정 |
|---|---|---|---|
| **TC-API-022** | 계약 `0.32.0` `DYNAMICS_KIND_DOF6_FIGHTER = 8` (`api/python/tests/test_contract_epoch.py`, `scenario/tests`) | `206 passed, 4 skipped` (`5.97 s`), `"dof6_fighter"` ↔ enum 왕복 및 `f16`/`fa18`/`f15` 검증 통과 | **통과** |
| **TC-DYN-024** | 3기종 트림·수평 직진 (`dynamics/tests/test_dynamics.cpp`) | 트림 잔차 `8.69e-10` / `8.61e-10` / `1.03e-09`, `va=220.01 m/s`, `β=0.000°`, `q_err=1.11e-16` | **통과** |
| **TC-DYN-025** | HSA 계단 응답·고-G/AOA 보호·F/A-18 고AOA·F-15 고상승 (`dynamics/tests/test_dynamics.cpp`) | F-16 HSA(`alt=3,449.5 m`, `va=259.7 m/s`, `hdg=48.8°`), F-16 AOA 보호(`19.0°`), F/A-18 고AOA(`39.4°`), F-15 상승(`281.2 > 266.8 m/s`) | **통과** |
| **TC-DYN-026** | 팩토리·`map_control` 3모드·360° 수직 루프 (`dynamics/tests/test_dynamics.cpp`) | `max_climb_sin=1.0000`, `min_vn=-68.3 m/s`, `max_q_err=2.22e-16`, `NaN=0` (`ctest` **114/114** 전수 통과, `22.69 s`) | **통과** |
| **TC-QA-255** | 6-DoF 전투기 1:1 WVR 실스택 (`qa/test_dof6_fighter_e2e.py`, `dof6_fighter_wvr_1v1.json`) | `f16` vs `fa18` 600프레임 Lockstep 완주(`29.40 s`), `NaN=0`, `max_q_err < 1e-4`, Hard Deck 준수(`≥ 300 m`), 동일 시드 2회 **결정성 100%** | **통과** |

- 설계·2D/3D 시각화 보고서: [`docs/10_architecture/80_dof6_fighter_design.md`](../10_architecture/80_dof6_fighter_design.md) (`docs/img/dof6_f16/` 5종 시각 검수 완료).
- 결함·관찰 현황 변동 없음: 열린 결함 **0건**, 열린 관찰 **0건** 유지.

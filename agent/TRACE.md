# WP3 Vehicle Agent 런타임 추적표 (모듈 AGT)

- 패키지 `swarm-agent`, 실행 파일 `swarm-agent`. 한 프로세스가 여러 기체를 호스팅한다.
- 기본 MA 플러그인은 `algorithms/`(IMP-AGT-011~018·020, TC-AGT-014~025·028)에 있다.

## 구성

```mermaid
flowchart LR
    TICK["sim/clock/tick"] --> RT
    CMD["sim/ctrl/cmd<br/>LoadScenario · Start · Reset · Shutdown"] --> RT
    NAV["onboard/&lt;id&gt;/NavigationReport<br/>Detection · *Activity · SystemStatus"] --> RT
    RX["swarm/&lt;id&gt;/rx/**<br/>LinkEnvelope"] --> RT
    subgraph RT["AgentRuntime (agent/)"]
        V["Vehicle × N<br/>L1 포트 C2·VI·MS·MP·P2P·MD"]
        MA["MA: 기체별 on_step · 일괄 on_step_batch"]
        FA["FA (기본 default)"]
        MA -- "ctx.ports" --> V
        V -- "vi.command" --> FA
    end
    RT --> CO["onboard/&lt;id&gt;/ControlOutput · *Command"]
    RT --> TX["swarm/&lt;id&gt;/tx/&lt;iface&gt;/&lt;msg&gt;<br/>LinkEnvelope"]
    RT --> DONE["sim/clock/done/&lt;participant&gt;"]
```

- 틱 N 처리: 수신 버퍼 넘김·ctx 갱신 → MA(기체 ID 순, 일괄 MA는 플러그인 이름 순) → FA(틱 N 이전에 항법 보고를 받은 기체만) → ControlOutput 발행 → lockstep이면 FrameDone(N).
- threaded(Zenoh) 모드는 틱(N)을 받았을 때 항법 보고(N)가 덜 왔으면 최대 50 ms 기다린다. Zenoh는 키마다 다른 스레드에서 콜백을 부르므로 Core가 보고를 먼저 보내도 틱이 먼저 도착할 수 있다. 기다리는 기체는 아직 보고가 없거나 직전 프레임까지 보고한 기체다(파괴된 기체는 한 번만 기다린다).
- 수신 버퍼는 이중 버퍼다. 프레임 사이에 도착한 메시지는 다음 프레임 시작 때 inbox로 넘어가고, 읽지 않은 것은 그다음 프레임에 버린다.
- 런타임은 `sim/ctrl/cmd`를 읽지만 어떤 포트로도 넘기지 않는다. `truth/**`, `link/**`는 구독하지 않는다 (DEC-013, DEC-014, PRP-SIM-003).
- 맡는 기체: `--entities`가 있으면 그 기체, 없으면 `AutonomySpec`(ma_plugin 또는 fa_plugin)이 있는 기체. MA가 비면 `hold`, FA가 비면 `default`.
- 난수: `ctx.rng = default_rng([seed, crc32(entity_id)])`. seed는 시나리오 `run.seed`, 첫 프레임 전에 `Start.seed`(≠0)가 오면 그것.
- C2 송신 dst는 `controlling_gcs`(없으면 버리고 경고). P2P `to=None`은 dst를 비운다(브로드캐스트). 내부 메시지 `header`의 빈 항목(source, frame, sim_time_us, seq)은 런타임이 채운다.
- 시나리오는 `LoadScenario.scenario`로 받는다. `--scenario <file>`(.pb, proto JSON, 시나리오 JSON)은 `swarm_core --scenario`로 시작해 LoadScenario가 버스에 나오지 않을 때 쓴다.

## IMP

| ID | 내용 | 위치 | 근거 | 시험 결과 |
|---|---|---|---|---|
| IMP-AGT-001 | 평면 근사 좌표 변환(북·동 오프셋, 역변환, 각 정규화), 스칼라·NumPy 공용 | `api/python/src/swarm_api/geo.py` (IMP-AGT-053 전 `src/swarm_agent/geo.py`) | DEC-006 | Pass (TC-AGT-001~003) |
| IMP-AGT-002 | 메시지 이름 ⇄ 클래스(디스크립터 풀, swarm.v1만), 인코딩, header 빈 항목 채우기 | `src/swarm_agent/messages.py` | PRP-NET-003 | Pass (TC-AGT-009) |
| IMP-AGT-003 | L1 포트 구현 C2·VI·MS·MP·P2P·MD, 프레임 이중 버퍼, MP 자기 작업·편대 필터와 링크 갱신, MS 잔량 갱신, MS 명령 → onboard | `src/swarm_agent/ports.py` | DEC-013, PRP-BHV-001 | Pass (TC-AGT-008, TC-AGT-009) |
| IMP-AGT-004 | Vehicle: 포트·AgentContext·FA·항법 상태 보관, 송신 header·seq | `src/swarm_agent/vehicle.py` | DEC-013 | Pass (TC-AGT-006, TC-AGT-009) |
| IMP-AGT-005 | 플러그인 로딩: entry point `swarm.ma`/`swarm.fa` 등록명, 기본값(hold/default), 시험용 덮어쓰기 | `src/swarm_agent/plugins.py` | PRP-BHV-001, REQ-BHV-004 | Pass (TC-AGT-006) |
| IMP-AGT-006 | AgentRuntime: LoadScenario·Start·Reset·Shutdown, 호스팅 선택, 기체별·일괄 MA 호출(NavBatch), FA step, onboard·rx 수신, LinkEnvelope 송신(C2 → controlling_gcs), lockstep FrameDone, threaded 모드 항법 보고 대기(틱 보류, 50 ms 기한), 시드 고정 rng, 플러그인 예외 격리, 처리 시간 통계, threaded(Zenoh)·동기(InMemory) 모드 | `src/swarm_agent/runtime.py` | DEC-005, DEC-006, DEC-013, DEC-014, PRP-BHV-002, PRP-SIM-002 | Pass (TC-AGT-006~011, TC-AGT-013) |
| IMP-AGT-007 | 기본 FA `default`: HSA·Waypoint·Orbit 유도(직행, 벡터장), 침로 비례 선회율(최대 뱅크 제한)·고도 비례 상승률, KinematicCmd에 heading_rate와 협조선회 bank를 함께 채움(2/3-DoF 공용), 상태 ACCEPTED·REJECTED·EXECUTING·COMPLETED·CANCELLED, 완료 후 마지막 점 선회, 같은 command_id 갱신 | `src/swarm_agent/fa.py` | PRP-GNC-001, REQ-GNC-001, REQ-DYN-001 | Pass (TC-AGT-001~005) |
| IMP-AGT-008 | 실행 파일 `swarm-agent`: `--participant`, `--entities`, `--scenario`, `--frames`, `--list-plugins`, 공통 버스 옵션(`--bus`, `--zenoh-config`, `--zenoh-mode`, `--connect`, `--listen`, `--no-multicast`), 종료 시 처리 시간 출력 | `src/swarm_agent/cli.py` | DEC-026 | Pass (TC-AGT-012, 수동 시험) |
| IMP-AGT-009 | 시험 도구: 가짜 Core(2-DoF 운동학, truth·NavigationReport·tick 발행), 가짜 Datalink(tx → rx 즉시, 손실 함수), 시나리오 생성기, Harness, 일치 판정 캐시 InMemoryBus | `src/swarm_agent/testing.py` | DEC-015 | Pass (시험 전체) |
| IMP-AGT-010 | FA·런타임 성능 측정 스크립트 | `bench/bench_fa.py` | REQ-PRF-001, REQ-PRF-002 | 아래 측정값 |
| IMP-AGT-019 | 기본 FA 레이스트랙(`CurveCommand.racetrack`, DEC-034): 반경 R 두 원 + 접선 직선 두 개의 폐경로. 매개변수 `racetrack_guidance` = `dubins`(기본: 원 구간 벡터장 + 직선 구간 횡오차 진입각 `ψ − χ∞·(2/π)·atan(k·e)`) 또는 `vector_field`(MATLAB `reference/racetrack_vectorfield.m`: 원 구간 수렴+접선 합성장, 직선 구간 `χ∞ = atan2(10R, L)`, `atan(k·√|e|)`). 구간은 축 방향 투영으로 나눈다. 반경 ≤ 0·길이 < 0 REJECTED | `api/python/src/swarm_api/racetrack.py` (IMP-AGT-053 전 `src/swarm_agent/racetrack.py`), `src/swarm_agent/fa.py` | REQ-GNC-001, REQ-BHV-002, DEC-034 | Pass (TC-AGT-026, TC-AGT-027) |
| IMP-AGT-021 | 기체별 매개변수 런타임(DEC-035): `ParamSet`이 기본값 → 시나리오 → 실행 중 `SetParams` 순으로 값을 정한다(`resolve_params`). `sim/ctrl/cmd`의 `set_params`는 자기 기체의 FA·MA 소유자만 받아 다음 프레임 시작에 적용하고 `on_params`로 알린다. 적용·거부(unknown/type/range/not_runtime)를 `EntityParams`로 `sim/param/<기체>/<fa|ma>`에 게시(적재 직후·변경 직후·벽시계 1 s마다). 기본 FA는 `PARAMS` 14개(기체 한계 5개 `runtime=False`, 제어 2개, 유도 7개)를 선언. `PARAMS`가 없는 플러그인은 시나리오 값을 그대로 받고 실행 중 변경은 모두 unknown | `src/swarm_agent/params.py`, `runtime.py`, `vehicle.py`, `fa.py` | REQ-CFG-003, DEC-035 | Pass (TC-AGT-029~035) |
| IMP-AGT-023 | 시나리오 구독 적재(DEC-037): `sim/ctrl/scenario`를 구독해 `LoadScenario`를 받지 못해도 적재. 이미 적재한 시나리오와 `name`이 같으면 무시, 다르면 다시 적재. 적재 직후 lockstep이면 `sim/clock/done/<participant>`에 `FrameDone{frame=0}` 준비 신호 | `src/swarm_agent/runtime.py` | DEC-037, DEC-025 | Pass (TC-AGT-036, TC-AGT-037) |
| IMP-AGT-024 | 입력 검증(DEC-038, QA-002·QA-005): 매개변수 NaN·inf는 `range`로 거부(`ParamSet.load/change`, 선언 유무와 무관), `Struct` 변환은 비유한 값에서도 예외를 내지 않음, `AgentRuntime.handle`이 예외를 격리해 로그로 남기고 계속 처리(strict면 다시 던짐). 임무 값 검증(`invalid_reason`): 빈 task_id, 임무 메시지의 모든 실수 필드(중첩·반복 포함)를 `non_finite_field`로 한 곳에서 유한성 검사(QA-014), 지도 밖·비유한 좌표, 고도 0..30000 m, 속도·반경·시간·레이스트랙 범위, 경로 점 200개·다각형 꼭짓점 100개 상한을 `TaskStatus` REJECTED(사유)로 거부. 빈 `assignees`는 받은 기체마다 REJECTED. 같은 `task_id`는 이전 임무를 대체(취소 보고 없음) | `src/swarm_agent/params.py`, `src/swarm_agent/runtime.py`, `../algorithms/src/swarm_algorithms/common.py` | DEC-038, DEC-035, DEC-033 | Pass (TC-AGT-038~043) |
| IMP-AGT-026 | lockstep 수신 결정성(DEC-040): `run.participants` 중 `datalink`로 시작하는 참여자의 `FrameDone{f}`를 받을 때까지 틱 f+1을 보류 틱으로 두고(콜백은 막지 않음, 첫 틱 전 frame 0은 준비 신호로 무시), rx는 `rx_time_us <= 틱 시각`인 것만 (rx_time, source, seq) 순으로 틱 시작에 소비한다. realtime·free-run은 즉시 소비 | `src/swarm_agent/runtime.py` | DEC-040, DEC-005, DEC-039 | Pass (TC-AGT-044~046) |
| IMP-AGT-027 | lockstep rx 소비 상한을 이전 틱 시각으로 변경(QA-016, DEC-005·039·040): 틱 f는 Datalink가 그 틱의 rx를 내는 중일 수 있으므로 FrameDone{f-1}이 보장하는 시각(틱 f-1)까지만 소비. 계약 문구(`rx_time_us <= t`)와 달라 OPN-037 → DEC-045로 확정 | `src/swarm_agent/runtime.py` | DEC-005, DEC-040, DEC-045 | Done |
| IMP-AGT-028 | 송신 개수 장벽(DEC-044): lockstep FrameDone{f}에 기체별 `swarm/<e>/tx/**` 누적 발행 수를 `sent_count`로 싣고, 틱 f+1은 Datalink FrameDone{f}에 더해 자기 기체의 `swarm/<e>/rx/**` 누적 수신 수가 그 `sent_count[e]` 이상일 때 처리. 자기 기체가 아닌 e·빈 값은 기다리지 않고 realtime·free-run은 영향 없음. IMP-AGT-027 소비 조건은 유지 | `src/swarm_agent/runtime.py` | DEC-044, DEC-040, QA-016 | TC-AGT-047~050 Pass |
| IMP-AGT-029 | 임무장비 상태 자동 보고(DEC-051): 자기 기체의 `onboard/<id>/{Sensor,Jammer,Strike}Activity`를 (메시지, payload_id)별로 보관하고, 헤더를 뺀 값이 바뀌면 다음 틱 시작에, 모의 시간 1 s 경계마다 전체를 `swarm/<id>/tx/ms/<Msg>`로 GCS(`controlling_gcs`, 없으면 시나리오의 첫 GCS)에 보냄. 송신은 틱 처리 안에서 하므로 `sent_count`에 포함(DEC-044). MA 플러그인과 무관 | `src/swarm_agent/runtime.py` | DEC-051, DEC-044, QA-020 | TC-AGT-051~054 Pass |
| IMP-AGT-030 | 임무장비 상태 변화 보고 최대 빈도(DEC-056): 키별 마지막 송신 모의 시각을 두고 간격이 `round(1e6/activity_max_hz)` µs 미만이면 미뤘다가 다음 허용 틱에 그때 최신 값으로 보냄. 기본 10 Hz, CLI `--activity-max-hz`, 0 이하면 제한 없음. 1 s 경계 전체 보고는 제한과 별개(보낸 시각은 갱신). 판단은 모의 시간이라 결정적 | `src/swarm_agent/runtime.py`, `src/swarm_agent/cli.py` | REQ-PAY-002, DEC-056, DEC-051 | TC-AGT-051, 055~058 Pass |
| IMP-AGT-031 | 무장별 보고 키(DEC-063): `StrikeActivity` 키를 (메시지, payload_id, weapon_entity)로 분리(비면 "" 그대로), Sensor·Jammer는 (메시지, payload_id). 10 Hz 상한은 새 키별. 종료 상태(IMPACT·MISSED·REJECTED)를 한 번 보낸 키는 상태 저장소에서 지워 1 Hz 전체 보고에서 빠지고, 그 송신 시각도 상한 간격이 지나면 버림. QA-026(같은 프레임 두 무장 변화 중 하나 누락) 해소 | `src/swarm_agent/runtime.py`, `src/swarm_agent/cli.py` | REQ-PAY-002, DEC-063, QA-026 | TC-AGT-059~062 Pass |
| IMP-AGT-032 | 기체 VI 상태 GCS 자동 보고(DEC-071): 틱 시작(begin_frame 뒤, MA 전)에 `swarm/<id>/tx/vi/<Msg>`로 GCS(DEC-051과 같은 대상·LinkEnvelope·tx 키별 seq)에 보냄. 값의 출처: `FlightCapability`는 `Vehicle.capability`(FA `on_init` 반환)로 첫 틱 1회, `NavigationReport`는 `onboard/<id>/NavigationReport`의 최신 값을 `round(1e6/vi_report_hz)` µs 경계마다(기본 1 Hz, CLI `--vi-report-hz`, 0 이하면 끔), `SystemStatus`는 `onboard/<id>/SystemStatus`를 받을 때, `FlightCommandStatus`는 `VIPort.push_status`(FA `on_command`·`pending_status` 모두 거침)에서 가로채지 않고 복사해 command_id별 변화 보고. 변화 보고는 `--activity-max-hz` 키별 상한(DEC-056)과 최신 값 보내기, 종료 명령 상태(REJECTED·COMPLETED·FAILED·CANCELLED)를 보낸 키는 지움. 주기 전체 보고는 없음. 키별 추적은 `reporting.ChangeReporter`로 묶고 임무장비 보고(IMP-AGT-029~031)도 같은 클래스로 옮김. MA 플러그인과 무관 | `src/swarm_agent/reporting.py`, `runtime.py`, `vehicle.py`, `ports.py`, `cli.py` | DEC-071, OPN-064, DEC-056, DEC-044 | TC-AGT-049, 063~069 Pass |
| IMP-AGT-033 | 비행 명령 갱신의 상태 역행 방지(D-28): 같은 `command_id`·종류로 갱신하면 `on_command`가 수행 중에는 EXECUTING, 수행 전에는 ACCEPTED를 돌려줌. 새 ID·종류 변경·REJECTED 처리는 그대로. 파이썬 FA 구현은 `DefaultFlightAutonomy`뿐이라 다른 곳은 고칠 것이 없음 | `src/swarm_agent/fa.py` | D-28, DEC-071 | TC-AGT-070~074 Pass |
| IMP-AGT-036 | lockstep onboard 입력의 처리 틱을 메시지 프레임으로 고정(D-30, DEC-039): `NavigationReport`를 뺀 onboard 입력(`SystemStatus`, `Detection`, `*Activity`)을 도착 즉시 처리하지 않고 보관했다가 틱 `header.frame + 지연`의 begin_frame 전에 (틱, 메시지, seq) 순으로 처리한다. 지연은 `SystemStatus` 1(Core `publish_frame`이 틱 P 직전에 프레임 P로 발행), 임무장비 출력 2(`step_payload`가 적분 프레임 P-1로 찍어 틱 P 앞에 발행). 틱 P+1은 Agent의 FrameDone(P) 뒤에야 나오므로 그때까지 도착한다. NavigationReport처럼 틱을 기다리게 할 수 없는 이유: 이 입력들은 바뀔 때만 나와 그 프레임에 메시지가 있는지 알 수 없다. 처리할 틱이 지난 뒤 도착하면 `stats.late_onboard`를 세고 경고 후 다음 틱에 처리한다. realtime·free-run은 도착 즉시 처리 그대로. 변화 보고 규칙(DEC-056, DEC-071)은 그대로 | `src/swarm_agent/runtime.py` | D-30, DEC-039, DEC-005, DEC-051, DEC-071, DEC-073 | TC-AGT-088~093 Pass |
| IMP-AGT-037 | `GcsHeartbeat`의 MA C2 포트 전달(DEC-078): `C2_INBOUND`에 추가해 다른 C2 수신과 같이 lockstep에서는 rx 시각 기준으로 틱에 전달한다(DEC-040). 시험용 `FakeDatalink.heartbeat`는 tx를 거치지 않고 rx로 바로 낸다. 링크 상실 판단과 행동은 `algorithms/TRACE.md` IMP-AGT-038 | `src/swarm_agent/ports.py`, `src/swarm_agent/testing.py` | DEC-078, DEC-013, DEC-040 | TC-AGT-094 Pass |
| IMP-AGT-040 | 항법·제어 일괄 경로(DEC-081, 계약 0.17.0): `onboard_batch/NavigationBatch` 하나를 구독해 호스팅 기체에 나누고, 배치에 있는 기체만 `nav_fresh`로 둔다(다른 참여자의 기체는 건너뜀). threaded 틱 해제 조건은 그 프레임 배치 수신이다. 배치에서 빠진 기체는 기다리지 않는다. 틱당 1건 `ControlBatch`를 `onboard_batch/ControlBatch/<participant>`로 FrameDone 전에 발행한다(기체 ID 순, `controls[i].header.source`는 기체 ID로 고정, Python FA도 같은 경로, 항법이 없는 틱은 빈 배치, 호스팅 기체가 없는 참여자는 내지 않음). `onboard/<id>/*` 구독을 받을 메시지 5종의 키로 줄여 자기 제어·명령이 되돌아오지 않는다. `FakeCore`·`bench_fa`도 같은 경로로 옮겼다. 배치는 MA에 노출하지 않으며 `ports.vi.nav()`는 그대로 자기 항법을 돌려준다 | `src/swarm_agent/runtime.py`, `src/swarm_agent/testing.py`, `bench/bench_fa.py` | DEC-081, DEC-080, DEC-005, DEC-013, DEC-039, DEC-045, REQ-PRF-002 | TC-AGT-118~125 Pass |
| IMP-AGT-041 | 런타임 구독의 순서 보장(D-33, DEC-083): 런타임이 여는 구독(틱, sim/ctrl, NavigationBatch, onboard, rx, FrameDone)을 `_subscribe` 하나로 열고, threaded면 `ordered=True`로 열어 Zenoh 수신 스레드에서 Core가 낸 순서대로 큐에 넣는다. 콜백은 큐에 넣기만 한다. Zenoh 기본 콜백은 구독마다 스레드가 달라, 일괄화 뒤 onboard 입력이 NavigationBatch·틱보다 늦게 큐에 들어가 처리할 틱을 놓쳤다(`late_onboard`). threaded가 아니면 콜백이 처리·발행까지 하므로 ordered로 열지 않는다. `bench_fa`의 가짜 버스도 `ordered`를 받는다 | `src/swarm_agent/runtime.py`, `bench/bench_fa.py` | D-33, DEC-083, DEC-005, DEC-039, DEC-081 | TC-AGT-126~127 Pass |
| IMP-AGT-042 | 틱 단계별 계측(DEC-086, 기본 꺼짐): `--profile <파일>` 또는 `SWARM_AGENT_PROFILE`로 켠다. 틱 처리 단계(params, release_rx·onboard, begin_frame, report_activity, ma, fa, publish_controls, send_done)와 틱 사이 입력 처리(키 종류별, 틱 처리 시간 제외)를 벽시계로 재 프레임 위상(frame % 50)별로 더하고 phase0·phase4·other 요약과 함께 JSON으로 덮어쓴다(500틱마다·닫을 때). 출력 내용은 바꾸지 않는다 | `src/swarm_agent/profiling.py`, `src/swarm_agent/runtime.py`, `src/swarm_agent/cli.py` | DEC-086, REQ-PRF-002 | TC-AGT-128 Pass |
| IMP-AGT-043 | **Superseded by IMP-AGT-052 (DEC-100)**. 기체 자리 와일드카드 구독(DEC-086): AutonomySpec이 있는 기체를 모두 맡으면 `onboard/*/<msg>`(ONBOARD_INBOUND 5개, IMP-AGT-048부터 6개)와 `swarm/*/rx/**`로 연다(기체 100대면 구독 600 → 6). Zenoh는 문자열 키 put마다 세션 구독 전체와 경로를 맞춰 보므로 put 하나가 약 48 µs에서 약 19 µs로 준다(실측). 맡지 않은 기체·GCS 앞 입력은 해석 전에 버리고 송신 개수 장벽에 세지 않는다. 여러 Agent가 나눠 맡으면 기체별 구독 그대로. 키·메시지·주기는 같다 | `src/swarm_agent/runtime.py` | DEC-086, DEC-083, DEC-081, DEC-044 | Superseded (IMP-AGT-052) |
| IMP-AGT-044 | 기본 FA의 스칼라 좌표 계산(DEC-086): 매 프레임 기체마다 부르는 `ned_offset`·`wrap_pi`·`course_rad`를 `math` 스칼라 함수(`geo.ned_offset_s`·`wrap_pi_s`, `math.atan2`)로. 연산 순서가 같아 결과가 비트 단위로 같다. step 한 번 6.6 → 3.1 µs | `src/swarm_agent/geo.py`, `src/swarm_agent/fa.py` | DEC-086, DEC-082 | TC-AGT-129 Pass |
| IMP-AGT-045 | 보통 프레임 Python 오버헤드 축소(DEC-086): `ChangeReporter.due`는 바뀐 키도 지울 키도 없으면 바로 빈 목록(종료 상태로 지운 키만 따로 둬 송신 시각 정리), `FrameBuffer.flip`은 받은 것이 없으면 복사 생략, `message_class`는 이름별로 기억 | `src/swarm_agent/reporting.py`, `src/swarm_agent/ports.py`, `src/swarm_agent/messages.py` | DEC-086, DEC-051, DEC-056, DEC-063 | TC-AGT-131 Pass |
| IMP-AGT-048 | 적재 구성 보고(DEC-088): `onboard/<id>/StoreLoadout`(Payload, 처음 프레임과 잔량이 바뀐 프레임)을 받는다(ONBOARD_INBOUND 6종, 처리 틱 = frame + 2). 받은 뒤로는 그 값이 `ms.loadout()`의 기준이고 런타임이 발사로 잔량을 줄이지 않는다(같은 프레임 StrikeActivity와 이중 감소 방지). 받기 전에는 예전처럼 발사로 줄인다. 키 하나(`StoreLoadout`)의 변화 보고로 시작할 때(적재가 있는 기체만)와 값이 바뀔 때 `tx/ms/StoreLoadout`으로 통제 GCS에 보낸다(키별 최소 간격 지킴, 주기 전체 보고 없음, 보낼 때 기체 헤더) | `src/swarm_agent/runtime.py`, `src/swarm_agent/ports.py`, `src/swarm_agent/vehicle.py`, `src/swarm_agent/reporting.py` | DEC-088, DEC-071, DEC-056, D-30 | TC-AGT-136 Pass |
| IMP-AGT-049 | 링크 복구 재보고(DEC-089): rx c2의 `GcsHeartbeat`를 전달할 때 직전 Heartbeat 뒤 MA 변수 `lost_link_timeout_s`(없으면 5 s, DEC-078)를 넘겼으면 복구로 본다(MA `LinkMonitor`와 같은 규칙, 처리 틱의 모의 시각). 다음 GCS 보고 때 그 기체의 변화 보고 키 전체(임무장비 상태, SystemStatus·진행 중 FlightCommandStatus, StoreLoadout)와 FlightCapability를 한 번 다시 보낸다. 평소 보고량은 그대로다. 종료 상태로 지운 키와 MA의 TaskStatus는 대상이 아니다 | `src/swarm_agent/runtime.py`, `src/swarm_agent/reporting.py`, `src/swarm_agent/vehicle.py` | DEC-089, DEC-078, DEC-071 | TC-AGT-137 Pass |
| IMP-AGT-052 | 기체별 구독(DEC-100, 계약 0.21.0, QA O-49): 맡은 기체마다 `onboard/<id>/<msg>`(ONBOARD_INBOUND 6개)와 `swarm/<id>/rx/**`를 따로 연다(기체 100대면 700개). 모두 맡든 나눠 맡든 같다. 엔티티 자리 와일드카드 구독(IMP-AGT-043)과 `_hosts_all_hostable`을 없앴다. 맡지 않은 기체·GCS 앞 입력은 버스가 건네지 않는다. 구독과 별개로 `_on_onboard`·`_on_rx`의 맡지 않은 엔티티 버림(해석·계수 없음)은 방어로 남긴다. 키·메시지·주기는 같다 | `src/swarm_agent/runtime.py` | DEC-100, DEC-044, DEC-086, DEC-083 | TC-AGT-120, TC-AGT-126, TC-AGT-130, TC-AGT-142 Pass |
| IMP-AGT-053 | 플러그인 API에 geo·racetrack 공개(DEC-104, 계약 0.22.0, QA O-48, WP0 승인으로 `api/python` 수정): `swarm_agent/geo.py`·`racetrack.py`를 `swarm_api/geo.py`·`swarm_api/racetrack.py`로 옮겼다(함수 이름·동작 그대로). 기본 FA·시험 도구·내장 MA는 `swarm_api`에서 가져온다. `swarm_agent.geo`·`swarm_agent.racetrack`은 같은 모듈 객체를 가리키는 호환 별칭으로 남겼고 agent·algorithms 소스는 쓰지 않는다 | `api/python/src/swarm_api/geo.py`, `api/python/src/swarm_api/racetrack.py`, `src/swarm_agent/geo.py`, `src/swarm_agent/racetrack.py` | DEC-104, DEC-006, DEC-034 | TC-AGT-001~003, TC-AGT-026~027, TC-AGT-129, TC-AGT-143 Pass |
| IMP-AGT-054 | 링크 복구 재보고 확장(DEC-101(1), 계약 0.22.0, QA O-34): DEC-089 복구 판정(IMP-AGT-049) 때 변화 보고 키 전체에 더해, 기체의 마지막 `FlightCommandStatus`를 이미 보내 지운 종료 상태여도 한 번 다시 보내고, MA가 C2 포트로 보낸 진행 중(종료 상태 전) 작업별 마지막 `TaskStatus`를 task_id 순으로 `tx/c2/TaskStatus`에 한 번 다시 보낸다(DEC-071 변화 보고의 예외). 종료 상태 TaskStatus를 보낸 작업은 목록에서 지운다. 복구 판정 규칙(직전 Heartbeat 뒤 `lost_link_timeout_s` 초과 후 재수신)은 그대로다 | `src/swarm_agent/runtime.py`, `src/swarm_agent/ports.py`, `src/swarm_agent/vehicle.py` | DEC-101, DEC-089, DEC-071 | TC-AGT-137, TC-AGT-144 Pass |
| IMP-AGT-061 | 시험 하네스 기체 내부 인터페이스 어댑터(DEC-113, OPN-093). 시험 전용이고 기본 꺼짐(`swarm-agent --harness-stomp HOST:PORT [--harness-vehicle ID]`). 켜면 고른 기체 하나의 VI·MS 포트를 내장 FA·`onboard/**` 대신 A-GRA 하네스 STOMP 버스(`/topic/<UCI 이름>`, 봉투 없음)로 돌린다. 하네스가 FA·MS 역할을 한다. MA는 L1 포트로만 말한다(DEC-013, DEC-094 그대로). **내기**: `VIPort.command` → `MA_FlightCommand`(hsa → `FlightControlMode.HSA_CSA`, waypoint → `WaypointFollowing` Route, orbit → `Loiter.Orbit.Circle`, racetrack → `Loiter.Orbit.FixPoint`), `MSPort.command` → `PO_Command`(켬: Capability + 지향 `EntityID`/`PointTarget`, 끔: Activity DISABLE), `EA_Command`(같은 모양), `StrikeCommand`(AssignTarget `EntityID`·aim_point면 `OpPointID` + SelectForRelease). XSD를 통과한 것만 낸다. 그 기체의 명령은 내장 FA·Payload로 가지 않는다. **받기**: `MA_FlightCommandStatus`(ACCEPTED·REJECTED·CANCELED) → `FlightCommandStatus`, `PO_Activity`·`EA_Activity`·`StrikeActivity` → Sensor·Jammer·StrikeActivity(CapabilityID 라벨이 그 기체 적재 id일 때만, 대응 없는 상태는 버림). STOMP 스레드가 큐에 넣고 런타임이 틱 시작(begin_frame 전)에 넣으므로 MA는 다음 틱에 본다. GCS 변화 보고도 그대로 나간다. 항법·SystemStatus·Detection·StoreLoadout은 모의(Core·Payload)에서 받는다. **신호**: `TestHarness_StartSignal`·`StopSignal`에 `TestHarness_SignalAck`(RequestID 그대로, COMPLETED·CANCELED). MA 출력을 기다리는 시험의 시작 신호에는 그 기체 C2 입력에 시험 작업을 넣는다(`INJECT`: CurveFollowing → Hold, WaypointFollowing·HSA_CSA·ValidateReleaseEnvelope·ControlModeAuthorization·PublishControlStatus·ReceiveControlRequest → MoveTo ±2 km, CommandSensorPOCapability → SearchArea). 기본 MA는 C2 작업으로 HSA를 내지 않아 HSA 시험에도 WaypointFollowing으로 답한다(하네스는 XSD·순서만 본다). UCI 코덱·ID 대응·STOMP 클라이언트는 `swarm_gateway`(DEC-110)를 import해서 쓰고 켤 때만 읽는다. 꺼지면 런타임 추가 비용은 틱당·명령당 `None` 비교 하나 | `src/swarm_agent/harness_bridge.py`, `src/swarm_agent/cli.py`, `src/swarm_agent/runtime.py`, `src/swarm_agent/vehicle.py`, `src/swarm_agent/ports.py` | DEC-113, OPN-093, DEC-110, DEC-013, DEC-094 | TC-AGT-158~164 Pass |
| IMP-AGT-072 | 계약 0.25.0 Agent 런타임 연동: `onboard/<id>/WeaponEngagementZone` 구독·`MSPort.activities()` 전달·GCS 변화/1 Hz 보고(DEC-119), `SystemStatus` 고장(`DEGRADED`/`FAILED`) 전이 시 `SystemNotification(FAULT)` 자동 발행(DEC-122), P2P Raft·`GroupAssignmentStatus` 라우팅 | `src/swarm_agent/runtime.py`, `src/swarm_agent/vehicle.py` | DEC-115, DEC-118, DEC-119, DEC-122 | TC-AGT-165~167 Pass |
| IMP-AGT-073 | Aerosonde 6-DoF 이중 유도·제어법칙 FA 플러그인(`dof6_pid`, `dof6_3loop`) 및 기본 FA(`default`) 6-DoF 자동 위임: **Law 1 Cascade PID**(종축 고도 PI→비행경로각 PI→피치각 PI→피치각속도 P→δe & 속도 PI→δt, 횡축 L1→명령 비력 동체 YZ 투영 φ̃→롤각 PI→롤각속도 P→δa, 방향축 요 wash-out 필터→δr), **Law 2 Three-Loop Topology**(유도 `L1`/`PN`/`PNG` 선택→가속도 명령→종·요 Three-Loop 가속도 제어기 + 뱅크/수평 선회 롤 PID + 속도 PI), 두 법칙 모두 동적 클램핑·역계산 anti-windup(`aw_enable`/`aw_tt_s`) 및 실행 중 `control_law` 전환 bumpless transfer 포함, 표준 VI 모드(HSA·Waypoint·Orbit·Racetrack)→`ActuatorCmd` 변환, `FakeCore` 6-DoF 지원 | `src/swarm_agent/dof6_control.py`, `src/swarm_agent/dof6_fa.py`, `src/swarm_agent/fa.py`, `src/swarm_agent/testing.py`, `pyproject.toml` | REQ-GNC-001, REQ-DYN-002, DEC-007, DEC-035, DEC-126 | TC-AGT-178~181 Pass |
| IMP-AGT-074 | Aerosonde 6-DoF 방식 B 물리변수 게인 스케줄링(동압 q̄ 1D 7-knot 선형 보간 + 고도 1/Va·K_DC 해석식, 스케줄링 변수 LPF τ=0.3 s), FA 매개변수(`gain_schedule`, `sched_tau_s`) 노출·런타임 반영, ISA 고도별 트림 조회(`trim_for_speed(..., h_m=alt)`) 및 계약 0.26.0 `KinematicState.acceleration_ned_mps2` 직접 동체축 좌표변환(미설정 구형 입력만 Δv/Δt 폴백) | `src/swarm_agent/dof6_control.py`, `src/swarm_agent/dof6_fa.py` | DEC-126, DEC-133, DEC-134 | TC-AGT-182 Pass |
| IMP-AGT-076 | 모기 발사 독립 FPV 예약 슬롯(`stowed=true`, 계약 0.27.0) 런타임 지원: `Vehicle.dormant`/`ma_initialized` 추가, `load()` 시 `onboard/<id>/*`(신규 `MissionPlan` 포함, `ONBOARD_LAG_FRAMES["MissionPlan"]=0`)·`rx/**` 사전 구독 유지(DEC-100/044), `dormant` 중 `on_init`/`on_step`/`FA.step`/`_report_activity` 전면 차단(송신·제어 0건), 첫 `NavigationBatch` 수신 프레임에 즉시 활성화 + 지연 `on_init` 1회 실행 + `onboard/<fpv>/MissionPlan` MP 포트 전달, 미발사 종료 시 `on_shutdown` 생략 | `src/swarm_agent/vehicle.py`, `src/swarm_agent/runtime.py` | DEC-138, DEC-013, DEC-044, DEC-100 | TC-AGT-184 Pass |
| IMP-AGT-080 | S6-8 기체 측 DMS 데이터 전송·수신(계약 0.28.0): `C2PortImpl.send`/`P2PPortImpl.send`의 `DataPayloadTx` 송신·헤더/시퀀스 스탬핑, 수신 측(`swarm/<id>/rx/{c2,p2p}/DataPayloadTx`)에서 `DataPayloadRx` 변환 후 `onboard/<id>/DataPayloadRx` 기체 내부 발행 및 수신 MA `c2`/`p2p` inbox 전달 (`C2_INBOUND`에 `DataPayloadRx` 추가). 탐색 결과 `DataPayloadTx` 생성은 `algorithms/TRACE.md` IMP-AGT-080 참조 | `src/swarm_agent/ports.py`, `src/swarm_agent/runtime.py`, `../algorithms/src/swarm_algorithms/common.py` | DEC-141, DEC-094, DEC-013 | TC-AGT-188, TC-AGT-189, TC-QA-237 Pass |
| IMP-AGT-081 | O-54 실행 중 합류 참여자(Gateway 등)용 `sim/ctrl/agent_state` Queryable(계약 0.28.0): `Vehicle.pending_approvals` 추적(`C2PortImpl.send(ApprovalRequest)` 저장, `ApprovalResponse` 수신·종료 `TaskStatus` 시 제거), `AgentRuntime.__init__`에서 `bus.serve(SIM_CTRL_AGENT_STATE)` 등록·`close()` 해제, 스레드 안전 스냅샷(`_state_lock`)으로 진행 중 `TaskStatus`·대기 `ApprovalRequest`를 `LinkEnvelope` 목록(`AgentStateSnapshot`)으로 응답 | `src/swarm_agent/vehicle.py`, `src/swarm_agent/ports.py`, `src/swarm_agent/runtime.py` | DEC-141, DEC-109, O-54 | TC-AGT-190 Pass |
| IMP-AGT-082 | 6-DoF FA(`dof6_pid`, `dof6_3loop`) 핫 루프 순수 Python 스칼라 최적화: 프레임당 `quat_to_euler_and_rot` 1회 스칼라 계산·재사용(`dof6_fa.py` NumPy 의존 제거), `R^T·v` 스칼라 곱, 7-knot 게인 스케줄링 `_qbar_seg` 스칼라 보간(틱당 `np.interp` 9~21회 및 Law 2 미사용 Law 1 계산 제거), `_pid_step`/`_ap3_step` 무할당 스칼라 연산, `trim_for_speed` 양자화 `@lru_cache` | `src/swarm_agent/dof6_control.py`, `src/swarm_agent/dof6_fa.py` | REQ-PRF-002, DEC-126, DEC-133, DEC-134 | TC-AGT-178~182, TC-QA-229, TC-QA-241 Pass |
| IMP-AGT-083 | A-GRA MA L1 듀얼 버스 연동(`--l1-bus`, Phase 2): `AgentRuntime(..., *, l1_bus=None)` 추가(`swarm/<id>/rx/**` 구독·`swarm/<id>/tx/**` 발행만 `l1_bus` 분리, 내부 제어·항법·`FrameDone`·Queryable은 `bus` 유지), `cli.py` `--l1-bus`/`--dds-*` 옵션 및 lockstep `dds_reliable_all=True` 자동 반영·`open_l1_bus()` 안전 종료, `_on_done()` 프레임 0 선착 `FrameDone(sent_count)` 보존 보강 | `src/swarm_agent/runtime.py`, `src/swarm_agent/cli.py` | DEC-142, DEC-013, REQ-NET-001, REQ-STD-001 | TC-AGT-191, TC-QA-242 Pass |
| IMP-AGT-088 | 양방향 MP 포트(`PlanModificationRequest`·`PlanModificationStatus`, 계약 0.29.0): `MPPortImpl.mod_req_buffer`/`mod_status_buffer` 이중 버퍼(`PortsImpl.flip()` 연동), `plan_modification_requests()`/`plan_modification_statuses()`·`send(msg)`(`tx/mp` 통제 GCS 송신) 및 `on_message()` 엔티티 필터링 | `src/swarm_agent/ports.py` | DEC-130, OPN-087, DEC-013 | TC-AGT-197 Pass |
| IMP-AGT-094 | `dof5_f16` FA 다기종(`f16`/`fa18`/`f15`/`red_degraded`) 기체 파라미터(`mass_kg`, `wing_area_m2`, `nz_max`, `alpha_max_deg`, `roll_rate_max_deg`, 추력 스케일) 자동 정합 | `src/swarm_agent/dof5_f16_fa.py` | REQ-DYN-002, OPN-098 | TC-AGT-203 Pass |
| IMP-AGT-095 | P8 PX4/ArduPilot SITL FA(`px4_sitl`/`ardupilot_sitl`), 순수 Python MAVLink v2 와이어 코덱(`mavlink_v2.py`), 다기체 Mock PX4 SIH 서버(`mock_px4_sitl.py`), `AgentRuntime` `poll_external_state()` → `onboard/<id>/ExternalState` 발행 훅 | `src/swarm_agent/mavlink_v2.py`, `src/swarm_agent/sitl_fa.py`, `src/swarm_agent/mock_px4_sitl.py`, `src/swarm_agent/runtime.py`, `src/swarm_agent/plugins.py`, `pyproject.toml` | REQ-GNC-001, DEC-013, DEC-078 | TC-SITL-002~005, TC-QA-250 Pass |

## TC

`uv run pytest agent/tests`

| ID | 내용 | 위치 | 근거 | 결과 |
|---|---|---|---|---|
| TC-AGT-001 | HSA 침로·속도·고도 수렴, 명령 전 첫 상태 유지, 일부 항목만 준 HSA | `tests/test_agent_fa.py` | IMP-AGT-007 | Pass |
| TC-AGT-002 | Waypoint 3점 순차 통과(수락 반경 또는 최소 선회 반경 안), EXECUTING → COMPLETED, 마지막 점 2·R_min 선회, 고도 | `tests/test_agent_fa.py` | IMP-AGT-007 | Pass |
| TC-AGT-003 | Orbit 반경 400 m ±5% 수렴, CW·CCW 방향 | `tests/test_agent_fa.py` | IMP-AGT-007 | Pass |
| TC-AGT-004 | 모드 없음·빈 경유점·반경 0 REJECTED, 다른 명령으로 바꾸면 이전 것 CANCELLED, 같은 command_id 갱신은 상태 없음 | `tests/test_agent_fa.py` | IMP-AGT-007 | Pass |
| TC-AGT-005 | 속도 제한, 최대 뱅크 제한, bank = atan(V·ψ̇/g), 3-DoF(bank) 해석으로도 같은 침로 수렴 | `tests/test_agent_fa.py` | IMP-AGT-007, REQ-DYN-001 | Pass |
| TC-AGT-006 | AutonomySpec 있는 기체만 호스팅, `--entities` 지정, entry point로 hold/default 로딩, 일괄 MA 한 인스턴스, 모든 기체 ControlOutput(같은 프레임), NavBatch 행 = 기체 | `tests/test_agent_runtime.py` | IMP-AGT-004~006 | Pass |
| TC-AGT-007 | lockstep 틱마다 `sim/clock/done/agent-0`에 FrameDone(같은 frame), ControlOutput이 FrameDone보다 먼저, 기체 없어도 FrameDone, REALTIME에서는 보내지 않음, threaded 모드에서 틱이 항법 보고보다 먼저 와도 모든 기체 출력(보고가 오면 바로, 끝내 안 오면 기한 뒤 처리) | `tests/test_agent_runtime.py` | IMP-AGT-006, DEC-005 | Pass |
| TC-AGT-008 | 런타임 구독이 `truth/**`·`link/**`와 겹치지 않고 처리한 키에도 없음, sim/ctrl·truth 메시지가 포트로 들어오지 않음, 포트에 버스 참조 없음 | `tests/test_agent_runtime.py` | IMP-AGT-003, IMP-AGT-006, DEC-013, PRP-SIM-003 | Pass |
| TC-AGT-009 | LinkEnvelope 송신(키, dst, iface, msg_type, header, seq, 인코딩), 수신 해제(C2·P2P inbox), 모르는 msg_type·자기 송신 버림, GCS 수신, Detection·Activity·잔량, MS 명령 키, MP 필터·RoutePlan 링크 갱신, MD 기록 | `tests/test_agent_runtime.py` | IMP-AGT-002~004, IMP-AGT-006 | Pass |
| TC-AGT-010 | 결정론: 같은 시드 두 번 실행의 ControlOutput 바이트열 일치(flocking + ctx.rng 흔들기), 다른 시드는 다름, Start.seed 적용 | `tests/test_agent_runtime.py` | IMP-AGT-006, DEC-005 | Pass |
| TC-AGT-011 | 플러그인 예외 격리(FA는 계속 출력), Reset 후 재구성, Shutdown | `tests/test_agent_runtime.py` | IMP-AGT-006 | Pass |
| TC-AGT-012 | 명령행·버스 옵션 해석, 시나리오 파일 .pb·proto JSON·시나리오 JSON(예제 20대 flocking_basic 호스팅), `--list-plugins` | `tests/test_agent_runtime.py` | IMP-AGT-008 | Pass |
| TC-AGT-013 | Zenoh(open_bus, 멀티캐스트 끔) threaded 런타임: LoadScenario → 5틱 → ControlOutput 10개, FrameDone 0~4. 25회 반복 통과 | `tests/test_agent_runtime.py` | IMP-AGT-006, DEC-026 | Pass |
| TC-AGT-026 | 레이스트랙 기하: 경로 오차(원 위·직선 위 0, 중심 R), 경로 위 점에서 침로가 접선(CW·CCW, dubins·vector_field), 안쪽 점은 바깥쪽·바깥쪽 점은 안쪽으로 | `tests/test_agent_racetrack.py` | IMP-AGT-019 | Pass |
| TC-AGT-027 | 레이스트랙 수렴: 서로 다른 초기점·침로·축·방향 4가지 × dubins·vector_field. 400 s 뒤 100 s 동안 경로 오차 < 40 m, 침로와 경로 접선 차 < 30°, 고도 수렴 | `tests/test_agent_racetrack.py` | IMP-AGT-019 | Pass |
| TC-AGT-029 | 기본값·게시: 시나리오 매개변수 없이 FA·MA 기본값 적용, `EntityParams` 소유자·플러그인·계층·runtime·최소/최대/기본값, 기체마다 fa·ma 키로 게시 | `tests/test_agent_params.py` | IMP-AGT-021 | Pass |
| TC-AGT-030 | 시나리오 재정의와 거부: 값 덮어쓰기, 미선언 이름 unknown, 범위 밖 range, 타입 불일치 type은 기본값 유지 | `tests/test_agent_params.py` | IMP-AGT-021 | Pass |
| TC-AGT-031 | 실행 중 변경(FA): k_heading·racetrack_guidance 즉시 반영, 다른 기체 불변, 변경 직후 재게시 | `tests/test_agent_params.py` | IMP-AGT-021 | Pass |
| TC-AGT-032 | 거부 사유 4종(not_runtime·range·type·unknown) + 같은 명령의 유효 항목은 적용, 다음 변경에서 거부 목록 갱신, 다른 기체·Dynamics 소유자 명령 무시 | `tests/test_agent_params.py` | IMP-AGT-021 | Pass |
| TC-AGT-033 | MA 실행 중 변경과 `on_params` 전달, 벽시계 1 s 주기 게시, `PARAMS` 미선언 플러그인(시나리오 값 통과, 변경 unknown) | `tests/test_agent_params.py` | IMP-AGT-021 | Pass |
| TC-AGT-034 | 4개 MA(flocking·formation·hold·waypoint) `PARAMS` 선언과 `on_params` 반응(flocking 기체별 값, formation 이득·시한, hold 재명령) | `tests/test_agent_params.py` | IMP-AGT-022 | Pass |
| TC-AGT-035 | 열거형 매개변수(DEC-036): `racetrack_guidance`의 `ParamSpec.choices` 게시, 시나리오·실행 중 잘못된 값은 `choice`로 거부(기본값 유지, 예외 없음), 유효한 값은 적용 | `tests/test_agent_params.py` | IMP-AGT-021 | Pass |
| TC-AGT-036 | `sim/ctrl/scenario`만으로 적재, 같은 name 재발행은 무시(기체 객체 유지), 다른 name은 다시 적재 | `tests/test_agent_scenario_feed.py` | IMP-AGT-023 | Pass |
| TC-AGT-037 | lockstep 적재 직후 `FrameDone{frame=0}` 1회, 같은 name은 재전송 없음, 다시 적재하면 재전송, free-run은 보내지 않음. (TC-AGT-013은 첫 done이 준비 신호임을 반영) | `tests/test_agent_scenario_feed.py` | IMP-AGT-023 | Pass |
| TC-AGT-038 | MA·FA 매개변수의 NaN·inf(실행 중 SetParams, 시나리오 값)가 `range`로 거부되고 프로세스·기존 값 유지, 이어지는 정상 변경 적용 | `tests/test_agent_params.py` | IMP-AGT-024 | Pass |
| TC-AGT-039 | 해석할 수 없는 페이로드(`sim/ctrl/cmd`, `sim/ctrl/scenario`, `sim/clock/tick`)에도 런타임이 살아 있고 이후 SetParams 처리 | `tests/test_agent_params.py` | IMP-AGT-024 | Pass |
| TC-AGT-040 | 잘못된 임무 값(alt inf·음수·100 km, lat 200, lon NaN, 지도 밖·0/0, 속도·반경·시간 NaN, 반경 1e9, 레이스트랙 축 NaN·999, 경로 500점, 경로 NaN, 다각형 2점 등)과 빈 task_id가 REJECTED(사유). 경계값 수용, 다른 기체 대상 명령 무시, flocking 공유, 레이스트랙 leg 0은 ACCEPTED→EXECUTING | `../algorithms/tests/test_alg_validation.py` | IMP-AGT-024 | Pass |
| TC-AGT-041 | 빈 `assignees`: 받은 기체 전원이 REJECTED("empty assignees"), 비행 계속 | `../algorithms/tests/test_alg_validation.py` | IMP-AGT-024 | Pass |
| TC-AGT-042 | 같은 task_id 재전송은 이전 임무를 대체(취소 보고 없음, ACCEPTED 2회, 새 목적지로 비행) | `../algorithms/tests/test_alg_validation.py` | IMP-AGT-024 | Pass |
| TC-AGT-043 | 경로 NaN·hold 반경 NaN이 waypoint·formation·flocking 모두에서 REJECTED(사유), 사유에 필드 경로 표시(`route.waypoints[0].position.lat_deg not finite`), flocking의 Route는 `unsupported task route` 사유 그대로 전달(DEC-039 (3)) | `../algorithms/tests/test_alg_validation.py` | IMP-AGT-024 | Pass |
| TC-AGT-044 | lockstep에서 틱 t의 rx는 틱 t+1에서 소비(이전 틱 시각까지만) | `tests/test_agent_lockstep_rx.py` | IMP-AGT-026, IMP-AGT-027 | Pass |
| TC-AGT-045 | Datalink 참여자가 있으면 FrameDone{f} 전에는 틱 f+1을 처리하지 않고, 도착하면 보류 틱 처리 + FrameDone{f}가 보장하는 틱 시각까지의 rx 소비, 중복 FrameDone은 다음 틱을 풀지 않음 | `tests/test_agent_lockstep_rx.py` | IMP-AGT-026, IMP-AGT-027 | Pass |
| TC-AGT-046 | realtime은 FrameDone 대기·rx_time 필터 없음 | `tests/test_agent_lockstep_rx.py` | IMP-AGT-026 | Pass |
| TC-AGT-047 | sent_count보다 rx가 적으면 보류하고 채워지면 보류 틱 처리 | `tests/test_agent_lockstep_rx.py` | IMP-AGT-028 | Pass |
| TC-AGT-048 | 다른 기체의 sent_count·빈 sent_count는 기다리지 않음 | `tests/test_agent_lockstep_rx.py` | IMP-AGT-028 | Pass |
| TC-AGT-049 | Agent FrameDone에 기체별 tx 누적 수가 실림(첫 틱 FlightCapability 자동 보고 포함, DEC-071) | `tests/test_agent_lockstep_rx.py` | IMP-AGT-028, IMP-AGT-032 | Pass |
| TC-AGT-050 | realtime은 sent_count 무시 | `tests/test_agent_lockstep_rx.py` | IMP-AGT-028 | Pass |
| TC-AGT-051 | 임무장비 상태가 바뀌면 다음 틱에 GCS로 보고, 헤더만 다른 같은 값은 다시 보내지 않음 | `tests/test_agent_activity_report.py` | IMP-AGT-029 | Pass |
| TC-AGT-052 | 모의 시간 1 s 경계마다 주기 보고 | `tests/test_agent_activity_report.py` | IMP-AGT-029 | Pass |
| TC-AGT-053 | 보고 송신이 FrameDone.sent_count에 반영 | `tests/test_agent_activity_report.py` | IMP-AGT-029 | Pass |
| TC-AGT-054 | GCS 링크 두절이면 Datalink(FakeDatalink)에서 손실되어 GCS에 닿지 않음 | `tests/test_agent_activity_report.py` | IMP-AGT-029 | Pass |
| TC-AGT-055 | 기본 10 Hz에서 매 틱 바뀌어도 같은 키의 변화 보고 간격 ≥ 0.1 s | `tests/test_agent_activity_report.py` | IMP-AGT-030 | Pass |
| TC-AGT-056 | 미룬 변화는 다음 허용 틱에 최신 값으로 한 번만 보냄(중간 값 생략) | `tests/test_agent_activity_report.py` | IMP-AGT-030 | Pass |
| TC-AGT-057 | 설정 반영: 0이면 매 틱 보고, 2 Hz면 간격 ≥ 0.5 s, CLI 기본 10·지정값 파싱 | `tests/test_agent_activity_report.py` | IMP-AGT-030 | Pass |
| TC-AGT-058 | 변화 보고 제한이 낮아도 1 s 경계 전체 보고는 유지 | `tests/test_agent_activity_report.py` | IMP-AGT-030 | Pass |
| TC-AGT-059 | 같은 프레임의 두 무장 변화(w01 IMPACT, w04 LAUNCHED)가 0 Hz·10 Hz 모두 GCS에 닿음 | `tests/test_agent_activity_report.py` | IMP-AGT-031 | Pass |
| TC-AGT-060 | 종료 키(IMPACT·MISSED·빈 weapon_entity REJECTED)는 한 번 보낸 뒤 전체 보고에서 빠지고 저장소·송신 시각이 비워짐 | `tests/test_agent_activity_report.py` | IMP-AGT-031 | Pass |
| TC-AGT-061 | 1 s 전체 보고는 비행 중인 무장 키만 다시 보냄 | `tests/test_agent_activity_report.py` | IMP-AGT-031 | Pass |
| TC-AGT-062 | 상한은 무장 키별: 새 무장 키는 바로, 같은 키의 다음 변화는 0.1 s 뒤 | `tests/test_agent_activity_report.py` | IMP-AGT-031 | Pass |
| TC-AGT-063 | 기본 1 Hz: 5 s 동안 기체마다 NavigationReport 5개(0~4 s 경계), tx 키별 seq 0~4 | `tests/test_agent_vi_report.py` | IMP-AGT-032 | Pass |
| TC-AGT-064 | `vi_report_hz` 0이면 NavigationReport 끔(FlightCapability는 나감), 5 Hz면 2 s에 10개, CLI 기본 1·`--vi-report-hz 0` 파싱 | `tests/test_agent_vi_report.py` | IMP-AGT-032 | Pass |
| TC-AGT-065 | SystemStatus는 바뀔 때만, 같은 값 재전송 없음, 10 Hz 상한으로 미룬 변화는 최신 값으로 0.1 s 뒤, 주기 재전송 없음 | `tests/test_agent_vi_report.py` | IMP-AGT-032 | Pass |
| TC-AGT-066 | FlightCommandStatus: MA 포트 명령과 FA pending_status(CANCELLED·EXECUTING) 모두 보고, command_id별 상한, 종료 키 정리, MA의 command_status는 그대로 받음 | `tests/test_agent_vi_report.py` | IMP-AGT-032 | Pass |
| TC-AGT-067 | FlightCapability는 기체마다 첫 틱(0 s)에 1회, 값은 FA on_init 반환과 같음 | `tests/test_agent_vi_report.py` | IMP-AGT-032 | Pass |
| TC-AGT-068 | MA 플러그인 hold·waypoint·flocking(일괄)·formation·legacy 모두 같은 VI 보고 | `tests/test_agent_vi_report.py` | IMP-AGT-032 | Pass |
| TC-AGT-069 | lockstep에서 같은 입력 두 번 실행 시 GCS가 받은 VI 보고(메시지·시각·seq·내용)가 같음 | `tests/test_agent_vi_report.py` | IMP-AGT-032 | Pass |
| TC-AGT-070 | 수행 중 같은 ID 갱신은 EXECUTING 유지, EXECUTING을 다시 내지 않음 | `tests/test_agent_fa_status.py` | IMP-AGT-033 | Pass |
| TC-AGT-071 | 수행 전 갱신은 ACCEPTED 유지, 첫 FA 단계에 EXECUTING | `tests/test_agent_fa_status.py` | IMP-AGT-033 | Pass |
| TC-AGT-072 | 새 ID는 이전 명령 CANCELLED 후 ACCEPTED, 같은 ID라도 종류가 바뀌면 ACCEPTED, REJECTED는 그대로 | `tests/test_agent_fa_status.py` | IMP-AGT-033 | Pass |
| TC-AGT-073 | flocking(매 프레임 같은 ID) 5 s: GCS가 받은 FlightCommandStatus가 command_id별로 역행·반복 없음 | `tests/test_agent_fa_status.py` | IMP-AGT-033, IMP-AGT-032 | Pass |
| TC-AGT-074 | lockstep에서 같은 입력 두 번 실행 시 GCS가 받은 FlightCommandStatus가 같음 | `tests/test_agent_fa_status.py` | IMP-AGT-033 | Pass |
| TC-AGT-088 | SystemStatus가 항법 보고 앞이든 틱 처리 뒤든 프레임 0의 상태는 틱 1에 보고 | `tests/test_agent_onboard_order.py` | IMP-AGT-036 | Pass |
| TC-AGT-089 | SensorActivity가 두 도착 순서 모두 같은 틱에 보고(적분 프레임 + 2) | `tests/test_agent_onboard_order.py` | IMP-AGT-036 | Pass |
| TC-AGT-090 | Detection이 두 도착 순서 모두 같은 틱에 MA에 보임 | `tests/test_agent_onboard_order.py` | IMP-AGT-036 | Pass |
| TC-AGT-091 | 프레임마다 값이 바뀌는 100프레임 실행에서 두 도착 순서의 GCS 수신(키·시각·seq·내용)이 같음 | `tests/test_agent_onboard_order.py` | IMP-AGT-036 | Pass |
| TC-AGT-092 | realtime은 도착한 다음 틱에 보고(동작 유지) | `tests/test_agent_onboard_order.py` | IMP-AGT-036 | Pass |
| TC-AGT-093 | 처리할 틱이 지난 뒤 도착한 입력은 `late_onboard`로 세고 잃지 않음 | `tests/test_agent_onboard_order.py` | IMP-AGT-036 | Pass |
| TC-AGT-094 | Heartbeat가 rx 시각 규칙대로 C2 포트에 보이고 MP로 가지 않음 | `tests/test_agent_heartbeat.py` | IMP-AGT-037 | Pass |
| TC-AGT-118 | 배치에 있는 기체만 FA 실행, 빠진 기체는 틱을 막지 않고 MA 항법은 마지막 값 유지 | `tests/test_agent_batch.py` | IMP-AGT-040 | Pass |
| TC-AGT-119 | 틱당 ControlBatch 1건이 FrameDone보다 먼저, 헤더·ID 순서, 항법이 없어도 빈 배치, Reset 후 일련번호 0 | `tests/test_agent_batch.py` | IMP-AGT-040 | Pass |
| TC-AGT-120 | 구독은 받을 메시지뿐(일부만 맡으면 맡은 기체만, 모두 맡아도 기체별, DEC-100), 자기 제어·명령과 예전 기체별 항법을 받지 않음 | `tests/test_agent_batch.py` | IMP-AGT-040, IMP-AGT-052 | Pass |
| TC-AGT-121 | 다중 Agent 참여자는 자기 기체만 처리하고 자기 키로 발행 | `tests/test_agent_batch.py` | IMP-AGT-040 | Pass |
| TC-AGT-122 | threaded 틱 해제는 배치 수신 기준, 일부 기체 누락은 대기 없음, Reset 뒤 이전 실행 배치로 풀리지 않음 | `tests/test_agent_batch.py` | IMP-AGT-040 | Pass |
| TC-AGT-123 | MA는 배치에 접근할 수 없고 `ports.vi.nav()`는 자기 항법만 돌려줌(DEC-013) | `tests/test_agent_batch.py` | IMP-AGT-040 | Pass |
| TC-AGT-124 | Python FA도 같은 경로, `header.source`는 기체 ID로 고정, 출력 없음·예외는 그 기체만 빠짐 | `tests/test_agent_batch.py` | IMP-AGT-040 | Pass |
| TC-AGT-125 | 배치 안 보고 순서와 무관하게 ControlBatch 바이트가 같음 | `tests/test_agent_batch.py` | IMP-AGT-040 | Pass |
| TC-AGT-126 | threaded 런타임은 모든 구독(기체별 7개 × 기체 수 포함)을 ordered로 열고 콜백은 큐에 넣기만 함, threaded가 아니면 ordered 아님 | `tests/test_agent_ordered.py` | IMP-AGT-041, IMP-AGT-052 | Pass |
| TC-AGT-127 | 실제 Zenoh 두 세션: Core 순서(임무장비 출력 → NavigationBatch → SystemStatus → 틱)가 키가 달라도 큐에 그대로 들어옴 | `tests/test_agent_ordered.py` | IMP-AGT-041 | Pass |
| TC-AGT-128 | 계측은 기본 꺼짐, 켜면 위상별(phase0·phase4·other) 단계·입력 몫과 1 Hz 보고 송신 수를 JSON으로 남기고 버스 출력은 바이트 단위로 같음 | `tests/test_agent_cost.py` | IMP-AGT-042 | Pass |
| TC-AGT-129 | 스칼라 좌표 함수가 NumPy 함수와 비트 단위로 같고, 경유점·선회·레이스트랙 폐루프 FA 출력이 NumPy 경로와 바이트 단위로 같음 | `tests/test_agent_cost.py` | IMP-AGT-044 | Pass |
| TC-AGT-130 | (IMP-AGT-052부터 방어 경로만) 맡지 않은 기체·GCS 앞 입력이 handle로 와도 해석·계수 없이 버림. 와일드카드 여부·출력 비교 시험은 와일드카드 경로와 함께 없앴다 | `tests/test_agent_cost.py` | IMP-AGT-052 | Pass |
| TC-AGT-131 | `ChangeReporter.due` 빠른 경로가 이전 구현과 무작위 순서에서 같은 출력·상태, `FrameBuffer.flip` 의미 동일 | `tests/test_agent_cost.py` | IMP-AGT-045 | Pass |
| TC-AGT-132 | 승인 왕복: 요청 내용·ID, 응답 전 미시작·무상태, 모르는 응답 무시, 승인 → ACCEPTED·EXECUTING, 거부 → REJECTED(approval denied)·지금 작업 유지, 끝난 요청 재응답 무시 | `tests/test_agent_agra.py` | IMP-AGT-046 | Pass |
| TC-AGT-133 | 승인 규칙: 기본은 요청 없음, 목록 밖 작업은 바로, 대기 작업은 지금 작업을 밀어내지 않음, 시간 제한 REJECTED, 대기 중 취소 CANCELLED, 새 명령이 대기 작업을 CANCELLED(preempted), 계획 작업(일괄 flocking)도 승인 뒤 시작, require_approval의 StrikeTask는 그대로 REJECTED | `tests/test_agent_agra.py` | IMP-AGT-046 | Pass |
| TC-AGT-134 | LeaderUpdate: 리더만 term 1로 브로드캐스트(GCS·피어 수신), 같은 리더 재명령은 없음, 리더 변경 시 새 리더가 term 2 | `tests/test_agent_agra.py` | IMP-AGT-047 | Pass |
| TC-AGT-135 | TrackShare: 주기마다 표적당 한 건(ID 순), track_id·종류·속도·위치·관측 시각, 보낸 뒤 본 탐지는 다음 주기, 새 탐지 없으면 없음, 기본 끔 | `tests/test_agent_agra.py` | IMP-AGT-047 | Pass |
| TC-AGT-136 | StoreLoadout: 적재 기체만 시작 보고, Payload 첫 구성이 같으면 재송신 없음, Payload 감소 + 같은 프레임 발사에서 잔량 한 번만 감소·보고, Payload 없으면 발사 감소 보고 | `tests/test_agent_agra.py` | IMP-AGT-048 | Pass |
| TC-AGT-137 | 링크 복구: 평소·시간 제한 안 공백은 재송신 없음, 상실 뒤 복구 시 SystemStatus·StoreLoadout·FlightCapability 한 번씩, `lost_link_timeout_s` 반영. 모두 켠 lockstep 실행 2회의 GCS 수신이 바이트 단위로 같음 | `tests/test_agent_agra.py` | IMP-AGT-046~049 | Pass |
| TC-AGT-138 | 시작 계획(O-45): waypoint·flocking 모두 미지원 strike는 REJECTED(`unsupported task strike`)를 첫 보고로 한 번, 종류 없는 작업도 REJECTED, 지원 작업은 ACCEPTED, require_approval이어도 ApprovalRequest 없음, 배정 안 된 기체는 보고 안 함. lockstep 2회 GCS 수신 바이트 동일 | `tests/test_agent_agra.py` | IMP-AGT-050 | Pass |
| TC-AGT-142 | 기체별 구독(DEC-100): 모두 맡음·전부 지정·일부 지정 모두 구독 키의 엔티티 자리에 `*`가 없고 맡은 기체와 정확히 같음(rx 구독 = 기체 수). 맡지 않은 기체·GCS 수신(rx)과 탑재 출력(onboard)은 런타임 handle에 한 건도 닿지 않고 맡은 기체 키는 닿음 | `tests/test_agent_cost.py` | IMP-AGT-052 | Pass |
| TC-AGT-143 | geo·racetrack 공개(DEC-104): `swarm_api.geo` 스칼라·배열 결과 일치·왕복, 상수 값, `swarm_api.racetrack` 경로 오차·직선 위 침로(dubins·vector_field), `swarm_agent.geo`/`racetrack`가 같은 모듈 객체, agent·algorithms 소스가 호환 별칭을 가져오지 않음 | `api/python/tests/test_geo_racetrack.py` | IMP-AGT-053 | Pass |
| TC-AGT-144 | 링크 복구 재보고(DEC-101(1)): GCS_LINK_CUT 모사(Heartbeat 중단 + 기체 → GCS 버림) 중 상실 선회 명령 상태는 GCS에 가지 않고, 복구 판정 틱에 현재 FlightCommandStatus(`-lost-link-` EXECUTING)와 진행 중 작업 TaskStatus가 정확히 한 번 더, 그 뒤 10 s 늘지 않음. 단절 중 종료된 현재 명령(COMPLETED)도 한 번 더, 끝난 작업의 TaskStatus는 다시 안 보냄. 두 번 실행의 GCS 수신이 바이트 단위로 같음 | `algorithms/tests/test_alg_link_recovery.py` | IMP-AGT-054 | Pass |
| TC-AGT-158 | 하네스 내기 변환: FlightCommand 4모양(hsa·waypoint·orbit·racetrack), SensorCommand(track_entity·geo_point·끔), JammerCommand(켬·끔), StrikeCommand(target_id·aim_point) 11건이 XSD(6.0a 코덱)를 통과하고 SchemaVersion 005.0a.ASK, ID 라벨·방향(LEFT)·Heading 라디안·명령 종류가 맞음 | `tests/test_agent_harness_bridge.py` | IMP-AGT-061 | Pass |
| TC-AGT-159 | 하네스 받기 변환(XML 왕복): MA_FlightCommandStatus ACCEPTED → FlightCommandStatus(command_id 라벨), RECEIVED 버림. PO_Activity ACTIVE → active, DISABLED → 꺼짐, 적재에 없는 CapabilityID 버림. StrikeActivity ACTIVE+SelectedForRelease → LAUNCHED, COMPLETED → IMPACT, ENABLED 버림 | `tests/test_agent_harness_bridge.py` | IMP-AGT-061 | Pass |
| TC-AGT-160 | 가짜 STOMP 브로커: 시작·정지 신호에 XSD를 통과한 SignalAck(COMPLETED·CANCELED, RequestID 라벨 그대로). MA 출력을 기다리지 않는 시험의 시작 신호에는 작업을 넣지 않음 | `tests/test_agent_harness_bridge.py` | IMP-AGT-061 | Pass |
| TC-AGT-161 | 가짜 브로커 + 런타임(waypoint MA): WaypointFollowing·CurveFollowing·CommandSensorPOCapability 시작 신호 → 시험 작업 1건 → MA가 낸 명령이 `/topic/MA_FlightCommand`(WaypointFollowing·Loiter)·`/topic/PO_Command`로 나가고 XSD 통과. 그 기체의 내장 FA `on_command`는 불리지 않고 `onboard/uav-001/SensorCommand`는 없음 | `tests/test_agent_harness_bridge.py` | IMP-AGT-061 | Pass |
| TC-AGT-162 | 하네스가 낸 MA_FlightCommandStatus(REJECTED)·PO_Activity가 다음 틱에 포트로 들어가 GCS에 FlightCommandStatus·SensorActivity로 보고됨. XML이 아닌 본문은 세고 버림 | `tests/test_agent_harness_bridge.py` | IMP-AGT-061 | Pass |
| TC-AGT-163 | 고르지 않은 기체는 내장 FA·`onboard/**` 경로 그대로(SearchArea → `onboard/uav-002/SensorCommand`), bridge는 고른 기체에만 | `tests/test_agent_harness_bridge.py` | IMP-AGT-061 | Pass |
| TC-AGT-164 | 꺼진 경로: 옵션이 없으면 `start_harness`가 None이고 `swarm_agent.harness_bridge`·`swarm_gateway`를 import하지 않으며(새 프로세스로 확인), 런타임 harness와 모든 기체 bridge가 None. swarm_gateway 없는 루트 작업 공간에서도 돈다(TC-AGT-158~163은 건너뜀) | `tests/test_agent_harness_bridge.py` | IMP-AGT-061 | Pass |
| TC-AGT-165 | `onboard/<id>/WeaponEngagementZone` 수신 → `MSPort.activities()` 전달 및 GCS `tx/ms/WeaponEngagementZone` 보고 | `tests/test_agent_025.py` | IMP-AGT-072 | Pass |
| TC-AGT-166 | `SystemStatus` 고장 전이 시 `SystemNotification(FAULT)` 1회 발행 및 동일 고장 중복 발행 방지 | `tests/test_agent_025.py` | IMP-AGT-072 | Pass |
| TC-AGT-167 | P2P Raft(`RaftVoteRequest`/`Response`/`AppendEntries`) 및 C2 `GroupAssignmentStatus` 송수신 라우팅 | `tests/test_agent_025.py` | IMP-AGT-072 | Pass |
| TC-AGT-178 | Law 1 (`dof6_pid`) 6-DoF Aerosonde 폐루프 VI 추종: 동체 YZ 투영 φ̃ 부호, HSA(침로·속도·고도 동시 수렴), Waypoint 3점 순차 통과·완료 후 선회, Orbit CW/CCW(`R=250 m`), Racetrack 추종 | `tests/test_agent_dof6.py` | IMP-AGT-073, DEC-126 | Pass |
| TC-AGT-179 | Law 2 (`dof6_3loop`) 6-DoF Three-Loop Topology: `L1`/`PN`/`PNG` 3종 유도법칙별 HSA·Waypoint·Orbit 추종, 수평 선회(`flat`, `|φ|<5°`) 및 PNG 레이스트랙 추종 | `tests/test_agent_dof6.py` | IMP-AGT-073, DEC-126 | Pass |
| TC-AGT-180 | Anti-windup 포화 회복 비교(Law 1 PID·Law 2 Three-Loop): 동적 클램핑(`aw_tt=0`)·역계산(`aw_tt=0.05`) vs AW OFF 포화 이탈 시간·IAE 비교, D항 제외 검증, 6-DoF 폐루프 +80 m 고도 스텝 포화 시 오버슈트 억제 | `tests/test_agent_dof6.py` | IMP-AGT-073, DEC-126 | Pass |
| TC-AGT-181 | 선회 중 `pid ↔ three_loop` 실행 중 제어법칙 전환(bumpless=True 조종면 점프 < 3°), `swarm.fa` entry point(`dof6_pid`, `dof6_3loop`, `default` 6-DoF 자동 위임) 및 AgentRuntime lockstep 바이트 결정론 | `tests/test_agent_dof6.py` | IMP-AGT-073, DEC-126 | Pass |
| TC-AGT-182 | 방식 B 게인 스케줄링 물리 단조성·K_DC 정합, 스케줄링 변수 LPF(τ=0.3 s) 스파이크 감쇠, `gain_schedule`/`sched_tau_s` 매개변수·`on_params` 반영, `acceleration_ned_mps2` 직접 좌표변환(속도 불연속 무영향) 및 미설정 Δv/Δt 폴백, ISA 비행영역 중간점(MP13)·고동압 폐루프 Law 1·Law 2 추종 | `tests/test_agent_dof6.py` | IMP-AGT-074, DEC-133, DEC-134 | Pass |
| TC-AGT-184 | 모기 발사 예약 슬롯(`stowed=true`): 사전 구독 확인, 미발사 중 `on_init`/`on_step`/GCS 송신/`ControlBatch` 0건 → 첫 `NavigationBatch` 프레임에 즉시 활성화 + `onboard/<fpv>/MissionPlan` 수신 + 지연 `on_init` 1회 + `ControlBatch` 발행·GCS 보고, 미발사 종료 시 `on_shutdown` 생략 | `tests/test_agent_stowed.py` | IMP-AGT-076, DEC-138 | Pass |
| TC-AGT-188 | 기체 측 DMS `DataPayloadTx`(C2·P2P) 송신 및 수신 측 `DataPayloadRx` 변환·`onboard/<id>/DataPayloadRx` 기체 내부 발행·MA inbox 전달, 빈 `command_id` 시 `rx-<seq>` 자동 부여 | `tests/test_agent_dms_state.py` | IMP-AGT-080, DEC-141 | Pass |
| TC-AGT-190 | `sim/ctrl/agent_state` Queryable(InMemory + Zenoh threaded): 진행 중 `TaskStatus`·대기 중 `ApprovalRequest` 스냅샷 반환(`LinkEnvelope` 메타데이터 일치), `ApprovalResponse`·취소 완료 뒤 제거, `close()` 후 응답 중단 | `tests/test_agent_dms_state.py` | IMP-AGT-081, DEC-141 | Pass |
| TC-QA-229 | Aerosonde 6-DoF 군집·무장 실스택 통합(`dof6_swarm_strike_demo.json`, 2200프레임 `det=EXACT`) 및 `N=10`/`N=20` lockstep 배속 무회귀 | `../qa/test_dof6_swarm_perf.py` | IMP-AGT-073, IMP-AGT-074, IMP-AGT-082, IMP-CORE-037 | Pass |
| TC-QA-241 | 6-DoF 대규모 군집(`N=100/200/300`, `dof6_pid`/`dof6_3loop` 50:50, `K=6` 샤딩) 50 Hz lockstep 배속 `>= 1.0xRT`·전원 생존·NaN 0 검증 | `../qa/test_dof6_300_perf.py` | IMP-AGT-082, IMP-CORE-037, REQ-PRF-002 | Pass (N=100 4.12×RT, N=200 1.98×RT, N=300 1.09×RT / 18.31 ms) |
| TC-AGT-191 | `AgentRuntime` 듀얼 버스(`sim_bus`/`l1_bus`) 격리(`ControlBatch`·`sim/param` `sim_bus` 전용, `swarm/*/tx`·`rx` `l1_bus` 전용) 및 CLI `--l1-bus`/`--dds-*` 파싱·lockstep `dds_reliable_all` 자동 활성화 검증 | `tests/test_agent_dual_bus.py` | IMP-AGT-083, DEC-142 | Pass |
| TC-QA-242 | Ubuntu 26.04 LTS 실스택 `--l1-bus dds --dds-reliable-all`: lockstep 비트 결정성 100% 일치(`final_frame=150`, `tx=72`, `rx=103`), Gateway+LA-CAL 왕복·6.0a XSD 통과, 100기 3-DoF `9.99×RT`(≥5×RT)·50기 6-DoF `6.84×RT`(≥1×RT) | `../qa/test_dds_l1_e2e.py` | IMP-AGT-083, IMP-LNK-034, IMP-GW-059, IMP-LOG-015, DEC-142 | Pass (Ubuntu 26.04 LTS, 2026-12-25) |
| TC-AGT-197 | `MPPortImpl` 양방향 `PlanModificationRequest`/`PlanModificationStatus`: MA→`tx/mp`→GCS 송신, `rx/mp` 이중 버퍼 엔티티 필터링 및 `PlanModificationStatus` 회신 | `tests/test_agent_plan_mod.py` | IMP-AGT-088, DEC-130 | Pass |
| TC-AGT-199 | 5-DoF F-16 FA 플러그인(`dof5_f16`, `OPN-098` A안 `AttitudeCmd` 출력, Hard Deck Auto-GCAS RTA, `DefaultFlightAutonomy` `DYNAMICS_KIND_DOF5` 자동 위임) | `tests/test_agent_dof5_f16.py` | IMP-AGT-090, OPN-098 | Pass |
| TC-AGT-203 | `dof5_f16` 다기종(`f16`/`fa18`/`f15`/`red_degraded`) 기체 파라미터(`mass_kg`, `wing_area_m2`, `nz_max`, `alpha_max_deg`, `roll_rate_max_deg`) 자동 정합 및 비행 제어 | `tests/test_agent_dof5_f16.py` | IMP-AGT-094, OPN-098 | Pass |
| TC-SITL-002 | 순수 Python MAVLink v2 코덱 CRC·zero-trimming 검증, `px4_sitl`/`ardupilot_sitl` entry point 등록, VI 4종 명령 UDP 왕복 및 `ExternalState` 좌표·단위·쿼터니언 1:1 정합 | `tests/test_sitl_fa.py` | IMP-AGT-095, DEC-013 | Pass |
| TC-SITL-003~005, TC-QA-250 | 4기 PX4 SITL V-대형 슬롯 오차 수렴, 혼재 6기(SITL 2 + dof3 4) 동시 비행, 리더 손실(`FAULT_KILL`)→Raft 자동 재선출→3기 편대 재형성 + GCS 링크 상실→MAVLink `DO_ORBIT` Loiter 전환·복구 | `../qa/test_p8_sitl_swarm.py` | IMP-AGT-095, DEC-013, DEC-078, DEC-115 | Pass |

시험 결과(2026-11-24, DEC-113 IMP-AGT-061): TC-AGT-158~164 9건 passed(`uv run --project gateway --extra zenoh --with-editable ./agent --with-editable ./algorithms --with pytest pytest agent/tests/test_agent_harness_bridge.py`). 루트 작업 공간에는 swarm_gateway가 없어 TC-AGT-158~163 8건은 건너뛰고 TC-AGT-164만 돈다. agent·algorithms 261 passed, 8 skipped. 꺼진 경로 짝 비교(Harness 100대 waypoint, 1,500프레임, 변경 전 HEAD·변경 뒤 번갈아 6쌍, 논리 CPU 0~7 고정): 틱 p50 중앙 0.838 → 0.835 ms, 벽시계 중앙 5.829 → 5.823 s, 차이 없음. 측정 중 다른 세션의 하네스 컨테이너(MA/C2)가 돌고 있었다. QA P1 판정 구성(DEC-086(2))은 다시 재지 않았다.
실하네스(A-GRA 하네스 1.2.2.a, 5.0a, 시드 42, 시간 제한 6 s, 저장소 밖 실행). 구성: ActiveMQ 6.1.2 브로커는 이 세션 컨테이너(127.0.0.1:47713). SUT는 Core·Datalink(QA 빌드 qa-p6-gateway-8256f7)와 Agent(`--harness-stomp`, uav-001, waypoint MA, 1배속 lockstep)이고 먼저 띄웠다. 결과: MA-VI 19 통과 / 17 실패. 통과 중 6건이 SUT가 실제로 낸 MA_FlightCommand로 통과했다(CurveFollowing, HSA_CSA, WaypointFollowing, ValidateReleaseEnvelope, ControlModeAuthorization, PublishControlStatus). 13건은 하네스가 보내기만 하는 시험이다. ReceiveControlRequest는 MA_FlightCommand를 받은 뒤 MA_ControlRequest에서 실패했다. 실패 17건은 모두 없는 기능이다(MA_MissionPlanActivationCommand 4, QueryDataRequest 5, ServiceStatus, MA_Response, MA_TaskCommand, MA_SystemManagementRequest, MA_ControlRequest, ElevationRequest, MA_FlightCapability, RoutePlanValidationCommand). MA-MS 34 통과 / 19 실패. 통과 중 1건(CommandSensorPOCapability)이 SUT의 PO_Command로 통과했고 33건은 보내기만 한다. 실패 19건은 없는 기능이다(MA_Task·MA_TaskCommand, AMTI·ESM·CommTerminal 명령, DLZ·WEZ, Query, DataUpdateRequest 등). EA_Command·StrikeCommand를 기다리는 MS 시험은 없다. XSD 오류·SUT 오류는 0건이다.

시험 결과(2026-11-22, 계약 0.22.0 반영 후): agent 118, algorithms 119, api/python 34(TC-AGT-143 포함), examples/plugins 7 passed. 이전 결과(DEC-100 때): agent 118, algorithms 105 passed. IMP-AGT-052 성능(DEC-086(2), 7,500프레임, Agent 1개, 2묶음 각 3쌍 = 6회 중앙): Logger 켬 11.20배(1.786 ms, 변경 전 12.23배 1.636 ms, 쌍별 차 중앙 −0.161 ms), Logger 끔 12.55배(1.594 ms, 변경 전 12.72배, 쌍별 차 중앙 −0.016 ms). P1 조건(Logger 켬 ≥10배) 충족

## FA 성능 측정 (IMP-AGT-010)

`uv run python agent/bench/bench_fa.py --seconds 10`, Windows 11, CPython 3.12. NullBus(발행 버림)라 전송 비용은 빠진다. flocking 행은 P2P 전달이 없어 이웃 계산이 빈 상태다.

| 항목 | 20대 | 100대 | 300대 |
|---|---|---|---|
| FA step 1회 | 7.1 µs | | |
| 런타임 프레임 처리, MA hold (ms/프레임) | 0.156 | 0.767 | 2.247 |
| 그중 FA (step + ControlOutput 직렬화·발행) | 0.121 | 0.610 | 1.790 |
| 50 Hz 최대 배속(런타임만) | 128× | 26× | 8.9× |
| 런타임 프레임 처리, MA flocking (ms/프레임) | 0.456 | 1.785 | |

- Zenoh 실측(아래 수동 시험, 20대 flocking + P2P): 프레임 처리 p50 1.53 ms, p99 3.81 ms. MA 0.84 ms, FA 0.81 ms/프레임.
- 판단: FA는 기체당 약 6 µs(발행 포함)라 Python으로 둔다. REQ-PRF-002의 "3-DoF 100대 ≥10배"는 프레임 예산이 2 ms인데, 런타임 하나가 hold 0.77 ms, flocking 1.8 ms를 쓴다. 필요하면 `--entities`로 기체를 여러 호스트에 나눠 맞춘다. C++ 이식은 6-DoF 제어(액추에이터 출력)를 넣을 때 다시 측정해 정한다.

## 수동 시험: swarm_core와 Zenoh 연동 (2026-11-01)

- swarm_core: `wp0-contracts` 빌드(`build/msvc-debug/core/swarm_core.exe`, Zenoh 포함). 시나리오 `scenario/examples/korea_east_strike_20.json`을 `swarm-scenario export`로 .pb로 만들어 양쪽에 준다.
- 데이터링크: WP4 swarm_datalink가 아직 없어 `FakeDatalink`를 Zenoh 위에서 돌렸다(링크 모델 없음, 즉시 전달).
- 시작 순서: agent(listen) → 가짜 datalink(connect) → core(listen, connect agent) → 관측자(connect core, truth/state 구독). 멀티캐스트는 끈다.

```bash
uv run swarm-agent --scenario korea.pb --participant agent-0 --no-multicast --listen tcp/127.0.0.1:17461 --frames 6000
```

```bash
swarm_core --scenario korea.pb --autostart --mode lockstep --rate 0 --participant agent-0 --frames 6000 --no-multicast --listen tcp/127.0.0.1:17462 --connect tcp/127.0.0.1:17461
```

| 항목 | 결과 |
|---|---|
| 호스팅 | 20대(flocking_basic 일괄 MA 1개) |
| lockstep | 6000 프레임(120 s) 완료, Core overruns 0, 장벽 정지 없음 |
| 진행 속도 | 120 s 시뮬레이션에 벽시계 41.9 s(평균 2.9×). SimStatus rate_actual 2.7~6.1 |
| 군집 (alpha·bravo 각 10대) | 정렬도 0.991 → 0.997, 최대 간격 2181 → 1269 m, 최소 간격 525 → 88 m(분리 기준 80 m), 중심이 북동쪽 목표 방향으로 약 21 m/s 이동 |
| 생존 | 20대 모두 alive |

## 계약 변경 요청

1. MD 포트 메시지·키가 없다. `MDPort.record`는 지금 런타임 메모리에만 남는다. 제안: `swarm.v1.MetricRecord { Header header; string name; oneof value { double number; string text; } }`(SIM)를 `onboard/<id>/MetricRecord`로 발행해 Logger가 MCAP에 기록.
2. 고도 "미지정"을 표현할 수 없다. `Geodetic.alt_m`은 optional이 아니어서 MoveTo·Waypoint·Orbit에서 0이 "해수면"인지 "현재 고도 유지"인지 구분되지 않는다. 지금 FA는 `alt_m <= 0`을 "현재 고도 유지"로 해석한다. 제안: `MoveToTask`·`Waypoint`·`OrbitCurve`에 `optional double altitude_m`을 두거나, 이 해석을 §2 좌표 규칙에 적는다.
3. 늦게 붙은 참여자: `swarm_core --scenario`로 시작하면 LoadScenario가 버스에 나오지 않아 Agent도 같은 파일(`--scenario`)을 받아야 한다. 또 Core는 틱 N을 한 번만 발행하므로, 참여자가 그 뒤에 구독하면 장벽에서 멈춘다(지금은 Agent를 먼저 띄워 피한다). 제안: Core가 적재한 Scenario를 `sim/ctrl/scenario`(또는 LoadScenario 재발행)로 알리고, 장벽 대기 중에는 같은 틱을 주기적으로 다시 발행한다.
4. 문서 정정: `api/python/src/swarm_api/plugin.py`의 `FlightAutonomy` 설명은 "기본안은 C++(WP3)"인데, 2차 지시와 위 측정에 따라 기본 FA는 Python이다. `BatchMissionAutonomy` 설명의 "DEC-008: 기체는 데이터링크로 받은 정보만 본다"는 등록부상 PRP-SIM-003이다(DEC-008은 중앙·분산 의사결정).

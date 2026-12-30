# WP4 데이터링크 추적표 (LNK)

- 범위: `datalink/`. Datalink Emulator (PRP-LNK-001, PRP-LNK-002, REQ-LNK-001~004, DEC-009, DEC-028~030, DEC-032, DEC-037, DEC-038, DEC-053, DEC-061). 계약 0.24.0.
- 라이브러리 `swarm_datalink_lib`, 실행 파일 `swarm_datalink`, 시험 `swarm_datalink_tests`(CTest 이름 `lnk.TC-LNK-NNN`).
- 버스는 `swarm_bus`의 `open_bus`(DEC-026), 지형은 `swarm_dynamics`의 `FlatTerrain`/`GridTerrain`(`dyn::Terrain`).

## 구조

```mermaid
flowchart LR
    TX["swarm/*/tx/**<br/>LinkEnvelope"] --> P["대기열<br/>(다음 tick에 정렬 처리)"]
    TRUTH["truth/state<br/>truth/event/jam_zone·kill"] --> N["엔티티 표<br/>위치·생존·재밍 영역"]
    CMD["sim/ctrl/cmd<br/>LoadScenario·Start·Reset·InjectFault"] --> N
    TICK["sim/clock/tick"] --> P
    P --> S{"정적 판정<br/>생존 → 고장 → 재밍 → 거리·SNR → 가시선"}
    S -- 통과 --> Q["토큰 버킷 큐"] --> GE["Gilbert-Elliott"] --> D["지연·지터<br/>전송 중 목록"]
    D -- "도착 시각 ≤ tick" --> RX["swarm/&lt;dst&gt;/rx/**"]
    S & Q & GE & D --> O["link/outcome/&lt;src&gt;/&lt;dst&gt;"]
    N --> ST["link/state/&lt;a&gt;/&lt;b&gt; (주기)"]
    TICK --> FD["sim/clock/done/&lt;participant&gt;"]
```

## 모델 결정

- 시간: 송신 시각은 헤더 `sim_time_us`(지상 발행자의 0만 마지막 tick 시각)를 쓰고, 다음 tick에서 (송신 시각, priority, src, 키, seq) 순으로 처리한다(DEC-039, IMP-LNK-031). 도착 시각이 tick 시각 이하인 메시지를 그 tick에 전달한다. 지연 0인 링크도 최소 한 프레임 뒤에 전달된다. `rx_time_us`는 realtime·free-run에서는 모델 도착 시각, lockstep에서는 `max(도착 시각, T_k)`이다 (DEC-005, DEC-054).
- 결정론: 난수·GE 상태·토큰 버킷을 방향 링크(src→dst)마다 둔다. 링크 시드 = splitmix(seed, FNV(src), FNV(dst)). 균등·정규 변환은 직접 구현해 표준 라이브러리와 무관하다. 시드는 `--seed` → `LoadScenario.scenario.run.seed` → `Start.seed`(0이 아니면) 순으로 덮어쓴다.
- 프로파일: 송신 측(전력·이득·주파수·지연·대역폭·GE)은 송신 엔티티, 수신 측(이득·잡음·최소 SNR)은 수신 엔티티의 프로파일을 쓴다. `link_profile`이 비면 종류별 기본(GCS→`gcs_default`, UAV→`uav_default`, FPV→`fpv_default`, 그 밖→`default`), 모르는 이름은 `default`로 대체하고 한 번 기록한다.
- 시나리오 프로파일 (DEC-029): `Scenario.link_profiles`를 순서대로 적용한다. `base`가 있으면 그 이름(내장·설정·앞선 시나리오 항목), 비면 같은 이름의 내장·설정 프로파일, 둘 다 없으면 `default`를 복사하고 값이 있는 optional 필드만 덮어쓴다. `ge`가 있으면 네 값을 모두 바꾼다. 모르는 `base`는 `default`로 대체하고 기록한다. 시나리오를 다시 불러오면 이전 재정의는 버린다.
- 재밍: 수신 엔티티가 활성 재밍 영역 안이면 `JAMMED`, 송신 위치는 보지 않는다 (DEC-009, DEC-028). `link/state`의 `jammed`는 양쪽 중 하나라도 영역 안이면 참이다. 영역은 `JamZoneEvent.owner`마다 하나다.
- 재밍 영역 (DEC-030): `area`(원 또는 다각형 × 고도대)로 판정하고, `area`가 없을 때만 폐기 예정 `zone`(고도 무관 원)을 쓴다. 다각형은 위경도 평면 반직선 교차 판정, 고도대는 `min_alt_m ≤ alt ≤ max_alt_m`(경계 포함, `max_alt_m` 0이면 상한 없음).
- 가시선: 두 점을 잇는 직선이 지형 + 유효 지구 반경(4/3·R) 곡률 처짐보다 위에 있어야 한다. 실행 파일 기본 지형은 평지 0 m(`--terrain-flat`), `--terrain-dem <json>` 지정 시 `RawDemLoader` + `GridTerrain`으로 DEM 지형을 적재한다 (DEC-016, DEC-053). `--terrain-flat`과 동시 지정 시 DEM을 우선 적용하고 경고를 출력한다 (DEC-061).
- 브로드캐스트(`dst` 비움): 송신자를 뺀, 같은 편(또는 편 미지정)의 무전기 엔티티(UAV·GCS·FPV 또는 `link_profile` 지정)에 각각 링크 모델을 적용한다. 닿지 않는 수신자마다 사유를 담은 `LinkOutcome`을 낸다 (DEC-032).
- 시나리오 배포 (DEC-037): `sim/ctrl/scenario`를 구독해 `LoadScenario` 없이도 적재한다. 마지막 적재와 `name`이 같으면 무시(내용이 달라도, 1 s 재발행에 상태가 초기화되지 않도록), 다르면 다시 적재한다. lockstep(`run.mode`)이면 적재 직후 `FrameDone{frame=0}`을 보낸다. `LoadScenario`는 항상 적재하고, 이후 같은 `name`의 재발행은 무시한다. `TaskStatus` 등이 지연·지터로 뒤바뀌는 것은 현실 모사로 유지한다.
- 고장: `LINK_CUT`은 대상의 모든 링크, `GCS_LINK_CUT`은 대상↔GCS 링크(대상이 GCS면 그 GCS의 모든 링크). `duration_s` 뒤 자동 해제, `clear`로 해제. `duration_s`가 비유한(`NaN`·`±inf`)이거나 음수이면 거부하고 기존 고장을 유지한다 (DEC-038). 그 밖의 고장은 Core 담당이라 무시한다.
- `NODE_DEAD`: 송신·수신자가 죽었거나(truth `alive`, `truth/event/kill`) 엔티티 표에 없을 때. 전송 중 수신자가 죽거나 링크 고장이 들어오면 전달 시점에 버린다.
- `LinkState`: `--state-period`(기본 1 s)마다 같은 편 무전기 엔티티의 모든 쌍. `DOWN` = 위치 모름·사망·고장·재밍·거리 밖·가시선 없음, `DEGRADED` = SNR < 최소 SNR + 6 dB 또는 구간 손실률 ≥ 0.1, 그 밖 `UP`. `snr_db`는 두 방향 중 낮은 값, `loss_rate`는 직전 발행 이후 두 방향 합산.

## 구현 항목 (IMP)

| ID | 내용 | 위치 | 근거 |
|---|---|---|---|
| IMP-LNK-001 | 링크 프로파일 표(default, uav_default, gcs_default, fpv_default, ideal), 종류별 기본 프로파일, `DatalinkConfig::profiles` 추가·덮어쓰기 | `include/swarm/lnk/profile.hpp`, `src/profile.cpp` | PRP-LNK-001, REQ-LNK-001, REQ-LNK-004 |
| IMP-LNK-002 | WGS84 ECEF 직선거리, 자유공간 경로손실, SNR, 최소 SNR·최대 거리 판정 | `include/swarm/lnk/channel.hpp`, `src/channel.cpp` | PRP-LNK-001, REQ-LNK-001 |
| IMP-LNK-003 | 지형 가시선(`dyn::Terrain`, 4/3 유효 지구 반경 곡률) | `src/channel.cpp` | PRP-LNK-001, DEC-004, DEC-016 |
| IMP-LNK-004 | Gilbert-Elliott 2-상태 버스트 손실(메시지마다 천이) | `src/channel.cpp` | PRP-LNK-001, REQ-LNK-001 |
| IMP-LNK-005 | 고정 지연 + 정규 지터(0 이상 절단), 결정론 난수(mt19937_64 + 자체 균등·Box-Muller) | `src/channel.cpp` | PRP-LNK-001, REQ-LNK-001, DEC-005 |
| IMP-LNK-006 | 토큰 버킷 대역폭 큐(FIFO, 대기 메시지 수 상한 초과 시 QUEUE_OVERFLOW) | `src/channel.cpp` | PRP-LNK-001, REQ-LNK-001 |
| IMP-LNK-007 | 재밍 영역(`truth/event/jam_zone`, 원 기둥) 안 100% 손실 | `src/channel.cpp`, `src/emulator.cpp` | DEC-009, REQ-LNK-002 |
| IMP-LNK-008 | tx→rx 중계: 키 변환 `swarm/<src>/tx/<i>/<m>` → `swarm/<dst>/rx/<i>/<m>`, 브로드캐스트, tick 기준 지연 큐, 방향 링크별 난수로 도착 순서와 무관한 결정론, `rx_time_us` 채움, 메시지·수신자마다 `link/outcome/<src>/<dst>`, `FrameDone`, LoadScenario·Start·Reset·Shutdown 처리 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp` | PRP-LNK-002, PRP-NET-003, REQ-LNK-004, REQ-UI-005, DEC-005, DEC-013 |
| IMP-LNK-009 | `link/state/<a>/<b>` 주기 발행(UP/DEGRADED/DOWN, SNR, 구간 손실률, 가시선, 재밍) | `src/emulator.cpp` | PRP-LNK-002, REQ-UI-005 |
| IMP-LNK-010 | 고장 주입 `LINK_CUT`·`GCS_LINK_CUT`(지속 시간, 해제) | `src/emulator.cpp` | REQ-LNK-002, REQ-LNK-003, DEC-014 |
| IMP-LNK-011 | 실행 파일 `swarm_datalink`: 공통 버스 옵션, `--participant`, `--seed`, `--scenario`(.pb/proto JSON), `--terrain-flat`, `--no-los`, `--state-period`, Windows Ctrl+Break(`SIGBREAK`) 정상 종료(구 중복 `IMP-LNK-015` 통합) | `src/main.cpp`, `CMakeLists.txt` | PRP-LNK-002, DEC-026 |
| IMP-LNK-012 | 재밍 판정을 수신단 기준으로 변경(`static_check_locked`), `link/state`는 양쪽 기준 유지 | `src/emulator.cpp` | DEC-028, REQ-LNK-002 |
| IMP-LNK-013 | `JamZoneEvent.area` 판정: 원·다각형(`in_polygon`) × 고도대(`in_jam_area`), `area` 없을 때 `zone` 대체 | `include/swarm/lnk/channel.hpp`, `src/channel.cpp`, `src/emulator.cpp` | DEC-030, DEC-009 |
| IMP-LNK-014 | 시나리오 `link_profiles` 적용: base 선택, optional 필드 덮어쓰기(`apply_override`), `ge` 전체 대체, 재적재 시 초기화 | `include/swarm/lnk/profile.hpp`, `src/profile.cpp`, `src/emulator.cpp` | DEC-029, REQ-LNK-004 |
| IMP-LNK-015 | `sim/ctrl/scenario` 구독(`on_scenario`): `LoadScenario` 없이 링크 프로파일·엔티티·시드 적재. `name`이 마지막 적재와 같으면 무시, 다르면 재적재 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp` | DEC-037, DEC-025 |
| IMP-LNK-016 | lockstep 준비 신호 `send_ready`: 적재(`LoadScenario`·`sim/ctrl/scenario`·`load()`) 직후 `run.mode`가 LOCKSTEP이고 `participant_id`가 비어 있지 않으면 `sim/clock/done/<participant>`에 `FrameDone{frame=0}` | `src/emulator.cpp` | DEC-037, DEC-005 |
| IMP-LNK-017 | 입력 폭주 보호: 입력 큐 `max_pending`, 틱당 처리 (메시지, 수신자) 쌍 `max_routes_per_tick`(남은 것은 다음 틱), 전송 중 `max_in_flight`. 초과분은 payload를 버리고 `DROPPED(QUEUE_OVERFLOW)` LinkOutcome(틱당 `max_overflow_outcomes`건, 나머지는 건수만 로그)으로 기록. 어떤 부하에서도 `FrameDone`을 막지 않는다 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp` | DEC-039, DEC-005, QA-012 |
| IMP-LNK-018 | 송신 시각을 도착 시각 대신 `header.sim_time_us`로 찍고 `tx_time < 틱 시각`인 메시지만 그 틱에서 처리(정렬 키 tx_time, src, key, seq). 메시지가 틱보다 먼저/나중에 도착해도 같은 프레임에서 처리 | `src/emulator.cpp` | DEC-039, DEC-005, QA-013 |
| IMP-LNK-019 | lockstep 참여자 대기: `sim/clock/done/*` 구독(`on_done`), 시나리오 `run.participants`(자신 제외)가 프레임 f-1의 FrameDone을 모두 보낸 뒤에 틱 f를 처리(`run_tick`). 콜백은 막지 않고 보류 틱을 보관, 시각이 되돌아가면 초기화 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp` | DEC-039, DEC-005, QA-013 |
| IMP-LNK-020 | `run_tick` 전체(틱 계산, rx·outcome 발행, `FrameDone` 발행)를 `run_mu_`(재귀 뮤텍스)로 직렬화. `on_tick`·`on_done`이 다른 스레드에서 불려도 틱 f의 rx가 모두 나간 뒤에 `FrameDone{f}`가 나간다 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp` | DEC-040, DEC-039, QA-016 |
| IMP-LNK-021 | 송신 개수 장벽: lockstep `FrameDone.sent_count`에 엔티티별 발행한 `swarm/<e>/rx/**` 누적 수(모의 손실로 버린 메시지는 미계수)를 싣고, 틱 f+1은 참여자의 FrameDone{f}와 엔티티별 `swarm/<e>/tx/**` 누적 수신 수가 참여자들이 실은 `sent_count` 합 이상이 될 때까지 대기. `sent_count`가 없으면 개수 조건 없음, realtime·free-run 무영향, Start/Reset 시 카운터 초기화 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp` | DEC-044, DEC-039 |
| IMP-LNK-022 | lockstep rx 불변식: 틱 k에서 전달하는 rx와 DELIVERED 결과의 `rx_time_us`를 `max(표본 도착 시각, T_k)`로 둔다. 지연 0, 틱 사이 도착, `max_routes_per_tick` 이월이 모두 `deliver_locked` 한 곳을 지난다. realtime·free-run은 표본 도착 시각 그대로 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp` | REQ-LNK-001, REQ-LNK-004, DEC-054, DEC-045 |
| IMP-LNK-023 | 프레임 0 송신 시각(QA O-23): `sim_time_us == 0`이고 `publisher`가 있을 때만 시각 없음으로 보고 마지막 틱 시각을 쓴다. `publisher`가 없으면(기체 런타임) 0을 유효한 시각으로 유지한다. 틱 처리 조건에서 `tx_time == 0` 예외를 없애 프레임 0 송신도 `tx < T_k` 규칙으로 틱 1에서 처리한다(틱 0은 기다리지 않아 도착 경쟁이 되므로). 기준 확인: UI는 `publisher`와 clock 시각, Gateway는 `publisher`만 채우고, 기체 런타임은 `publisher`를 비우며 항상 시각을 찍는다. `qa/harness.py`, `qa/gw_integ.py`, `scripts/run_p0_demo.py`는 `publisher` 없이 마지막 틱 시각을 찍는다 | `src/emulator.cpp` | REQ-LNK-001, QA O-23, DEC-039, DEC-054, DEC-077 |
| IMP-LNK-024 | GCS Heartbeat: 시나리오 적재 시 (GCS, 기체) 쌍을 만든다(`controlling_gcs`, 비면 ID 정렬 첫 GCS. Agent 규칙과 동일, 기체는 UAV·FPV 또는 자율 플러그인 지정 엔티티). 틱에 묶어 시뮬레이션 시각 주기(기본 1 Hz, `--heartbeat-hz`, 0이면 끔, 틱당 최대 1회)로 발생하고 tx 시각은 T_k다. `sequence`는 쌍별 1부터, 링크 판정 전에 증가한다. 일반 메시지와 같은 `route_locked`로 판정해 `swarm/<uav>/rx/c2/GcsHeartbeat`와 `link/outcome`을 낸다. `swarm/<gcs>/tx/**`에 발행하지 않아 DEC-044 tx 장벽 밖이고 입력 큐 상한의 영향을 받지 않는다. rx는 `sent_count`에 든다 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp`, `src/main.cpp` | REQ-LNK-003, DEC-078, DEC-039, DEC-044, DEC-054 |
| IMP-LNK-025 | `link/state` 프레임 분산: 주기 창 w = now / 주기의 첫 틱에서 그때의 쌍 목록(a < b 사전순, 무전기·같은 편)을 정하고 i번째 쌍을 슬롯 floor(i·S/N)(S = 주기 / dt, 예정 시각 = 창 시작 + k·dt)에 둔다. 예정 시각이 지난 쌍을 그 틱의 상태로 낸다. 쌍마다 창당 1건, 틱당 최대 ceil(N/S). 창이 바뀔 때 남은 쌍(틱 건너뜀·주기 변경)은 먼저 내고, 창 중간에 생긴 쌍은 다음 창부터, 죽은 엔티티 쌍은 DOWN으로 계속 낸다. 모의 시간·dt·쌍 목록으로만 정해져 lockstep 결정적이다. 메시지 형식·키·값 의미는 그대로, `--state-period 0`은 끔. 측정(3-DoF 100대 waypoint, Logger 켬, Agent 1개, release, 1250프레임): Datalink 프레임(tick → FrameDone) 10 ms 이상 24·50건 → 1·1·6건, p99 34.7·55.1 ms → 2.8~3.6 ms, p50 0.17~0.29 ms → 0.77~0.92 ms. 가시선 상한 빠른 판정(평지)은 결과가 같았지만 측정 차이가 없어 넣지 않았다 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp` | REQ-PRF-002, DEC-084, DEC-005, DEC-039 |
| IMP-LNK-026 | `link/state` 계산·직렬화 비용 절감(의미·바이트 불변): 창 계획이 쌍의 Node 포인터를 들어 발행 때 ID 재조회를 없애고(nodes_는 std::map, 지우는 곳 load_locked는 계획도 비운다), 프로파일·채널·rx 집계 표를 투명 비교자(std::less<>, PairLess)로 바꿔 조회마다 문자열·쌍 복사를 없앴다. encoding 문자열은 메시지 종류마다 정적 1개(Out.encoding은 string_view), LinkState 메시지는 재사용해 Out 바이트로 바로 직렬화한다. 쌍마다 창당 1건, 슬롯(DEC-084)·순서·값은 그대로다. 확인: 섞인 시나리오(14대, 재밍·고장·사망·스폰·미등록 프로파일·가시선 차단, 160틱) 발행 2100건 키·바이트가 이전 빌드와 동일(FrameDone.sent_count는 protobuf map이라 원래 순서가 실행마다 다름). 측정(release, InMemoryBus, 101대, 주기 0.5 s, 틱당 202건, 같은 시간대 교대 5회): `publish_states_locked` 틱당 178~194 µs → 100~108 µs(약 −43%, 건당 약 0.4 µs 절감). 실제 파이프라인(Zenoh, Logger 켬, P1 구성 3쌍 교대)은 기계 부하 잡음(6.1~8.7배)보다 차이가 작아 판별되지 않았다 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp` | REQ-PRF-002, DEC-086, DEC-084, DEC-005 |
| IMP-LNK-027 | 링크별 송신 순서: 같은 (송신, 수신, 인터페이스) 링크의 도착 시각 = max(depart + 지연 표본, 같은 링크 직전 도착). 채널에 인터페이스별 직전 도착 시각을 두고 route_locked 한 곳에서 적용하므로 브로드캐스트(수신자별 호출), 대역폭 대기(depart), 틱 처리량 상한 이월(다음 틱 처리)에 모두 같다. 같은 도착 시각이면 in_flight_ 순서(처리 순서 = tx 시각·송신·키·seq)가 안정 정렬로 유지된다. lockstep rx = max(도착, T_k)라 DEC-054가 그대로이고 링크별 rx도 단조다. 원인 확인(QA O-46): 이전 구현은 메시지마다 지연 표본을 따로 뽑고 도착 시각으로 정렬해, 뒤 메시지의 표본이 짧으면 realtime은 rx 시각이, lockstep은 같은 틱 안 발행 순서가 뒤바뀌었다(TC-LNK-033~035가 이전 구현에서 실패). 결정론: 같은 입력 같은 출력은 그대로이고, 출력은 뒤 메시지의 표본이 더 짧았던 경우에만 이전과 다르다. 비용(release, 50대, 틱당 약 5,000경로, 교대 5회): 중앙값 12.71 → 12.74 ms/틱, 잡음 범위 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp` | DEC-102, DEC-040, DEC-054, DEC-005 |
| IMP-LNK-028 | 재머 소유 기체 수신 면제: `jammed_locked`가 엔티티를 덮는 재밍 영역 중 owner가 그 엔티티 자신인 영역을 건너뛴다. 다른 엔티티 소유 영역은 진영과 관계없이 그대로 JAMMED다(DEC-028). 수신 판정(`static_check_locked`)과 `link/state` jammed(`pair_state_locked`, 양쪽 각각)가 같은 함수를 쓴다. Heartbeat도 같은 판정 경로다 | `src/emulator.cpp` | DEC-107, DEC-028, DEC-106 |
| IMP-LNK-029 | `--terrain-dem <json>` CLI 옵션 및 `RawDemLoader` + `GridTerrain` 연결. `--terrain-flat`과 동시 지정 시 순서와 무관하게 DEM을 우선 적용하고 경고를 출력한다 | `src/main.cpp` | PRP-LNK-001, DEC-016, DEC-053, DEC-061 |
| IMP-LNK-030 | `InjectFault.duration_s` 비유한(`!std::isfinite`)·음수 입력 거부: `LINK_CUT`·`GCS_LINK_CUT` 처리 전 검증해 잘못된 명령을 로그 후 무시하고 기존 고장을 유지한다. 대형 유한값은 `uint64_t` 오버플로를 방지한다 | `src/emulator.cpp` | REQ-LNK-002, DEC-038 |
| IMP-LNK-031 | `LinkEnvelope.priority` 반영: 틱 처리 정렬 키를 `(tx_time_us, priority, src, key, seq, arrival)`로 확장해 같은 `tx_time`의 고우선순위(낮은 `priority`) 메시지가 틱 상한·토큰 버킷·동일 도착 시각에서 먼저 라우팅된다(lockstep 결정성 유지) | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp` | PRP-LNK-002, DEC-005, DEC-039 |
| IMP-LNK-032 | `GcsHeartbeat` 프레임 분산(DEC-136, O-43): `DEC-084`(`StatePlan`)와 같은 주기 창·슬롯 패턴(`HeartbeatPlan`)으로 정렬된 `(GCS, 기체)` 목록의 `i`번째 대상에 예정 시각 `start + floor(i·S/N)·dt`(`S = period_us / dt`)를 배정해 50 Hz·1 Hz 기본 설정에서 50프레임에 균등 분산 발행(틱당 최대 `ceil(N/S)`건). 창 전환 시 미발행 잔여분 1회 마감, `reset_locked`에서 계획 초기화, 정렬 순서 기반으로 `std::unordered_map` 비의존·lockstep 결정론 유지 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp` | REQ-PRF-002, DEC-136, DEC-084, DEC-078, DEC-005 |
| IMP-LNK-033 | 모기 발사 독립 FPV 예약 슬롯(`stowed`): `Node::stowed`/`initial_stowed` 추가, `stowed` 중 `comm_node`·`emit_heartbeat_locked` 제외(브로드캐스트·`link/state`·`GcsHeartbeat` 0건), `on_truth`(`alive=true`)·`on_event`(`SpawnEvent`) 수신 시 활성화, `kReset` 시 `initial_stowed` 복원 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp` | DEC-138, DEC-078, DEC-084, REQ-LNK-002 |
| IMP-LNK-034 | A-GRA MA L1 듀얼 버스 연동(`--l1-bus`, Phase 2): `Datalink(..., Bus* l1_bus = nullptr)` 추가(`l1_bus_`로 `swarm/*/tx/**` 구독 및 `swarm/**` 발행 분리, 내부 `sim/**`·`truth/**`·`link/**`는 `bus_` 유지), `swarm_datalink` CLI `open_l1_bus()` 연동 및 lockstep 시나리오 시 `dds_reliable_all=true` 자동 설정, 다중 토픽 DDS lockstep 인과 보장을 위한 프레임별 `peer_sent_` 및 미래 `tx_time_us` 제외 장벽 보강 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp`, `src/main.cpp` | DEC-142, DEC-044, REQ-NET-001, REQ-STD-001 |
| IMP-LNK-035 | 1 Hz 링크 집계기(`link/stats/aggregate`, `LinkStatsAggregate`) 및 `--outcome-mode <both|aggregate|auto>` / `--aggregate-period <s>`: 기본 `both`(기존 Raw `link/outcome/**` 전수 발행 100% 하위 호환 + 1 Hz 집계 추가), `auto`(통신 엔티티 ≤ 50기 `both`, 초과 `aggregate`), `aggregate`(집계만 발행, `sim/ctrl/link_outcome_watch` 온디맨드 watch 최대 10기만 Raw 발행). `EntityLinkStats`(`drop_by_reason`, `p50`/`p95`, `queue_depth_max`) 및 손실률 > 5% 상위 Top-64 `hot_pairs` 집계, lockstep 결정론 유지 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp`, `src/main.cpp` | OPN-034, REQ-PRF-002, REQ-UI-005, DEC-005, DEC-093 |
| IMP-LNK-036 | P2P 멀티홉 중계 옵션(`DatalinkConfig::multihop_max_hops`, CLI `--multihop-max-hops <N>`, 기본 `1` = 기존 단홉 100% 하위 호환): `N >= 2`이고 `IFACE_P2P` 직접 링크가 거리/LOS로 실패할 때 살아 있는 아군 피어를 BFS 최단경로(`max_hops` 상한·루프 방지·홉별 지연/버킷/GE 합산)로 중계 전달 | `include/swarm/lnk/emulator.hpp`, `src/emulator.cpp`, `src/main.cpp` | REQ-LNK-001, REQ-LNK-004, DEC-005 |

## 시험 (TC)

| ID | 내용 | 위치 | 근거 | 결과 |
|---|---|---|---|---|
| TC-LNK-001 | FSPL(1 km 2.4 GHz = 100.05 dB, 배 거리 +6.02 dB), SNR, SNR 경계 ±1%, max_range 제한, 버스: 10 km 전달·30 km OUT_OF_RANGE | `tests/test_datalink.cpp` | IMP-LNK-001, IMP-LNK-002, IMP-LNK-008 | 통과 (msvc-debug, 2026-11-01) |
| TC-LNK-002 | 격자 지형 2000 m 능선 차단·능선 위 통과, 평지 곡률(30 km, 10 m 차단 / 1000 m 통과), 버스 NO_LOS | `tests/test_datalink.cpp` | IMP-LNK-003 | 통과 (msvc-debug, 2026-11-01) |
| TC-LNK-003 | 재밍 영역 안 수신자로 보낸 100건 모두 JAMMED, 영역 밖 링크 정상, 비활성화 후 복구 | `tests/test_datalink.cpp` | IMP-LNK-007, IMP-LNK-012 | 통과 (msvc-debug, 2026-11-02) |
| TC-LNK-004 | GE(p_gb 0.05, p_bg 0.25, 손실 0/1) 40만 건: 정상상태 손실 1/6 ± 0.005, 평균 버스트 길이 4 ± 0.1. 버스 5000건 손실률 1/6 ± 0.04 | `tests/test_datalink.cpp` | IMP-LNK-004, IMP-LNK-008 | 통과 (msvc-debug, 2026-11-01) |
| TC-LNK-005 | 지연 30 ms·지터 5 ms 10만 건 평균·표준편차 ±0.1 ms, 0 이상 절단. 버스: 지연 50 ms, 20 ms 프레임에서 도착 70 ms → 80 ms tick 전달, outcome tx/rx 시각 | `tests/test_datalink.cpp` | IMP-LNK-005, IMP-LNK-008 | 통과 (msvc-debug, 2026-11-01) |
| TC-LNK-006 | 토큰 버킷 송출 시각(0/100/200/300 ms), 대기 3 초과 거부, FIFO, 무제한. 버스: 10건 중 8건 QUEUE_OVERFLOW, 2건 전달 | `tests/test_datalink.cpp` | IMP-LNK-006, IMP-LNK-008 | 통과 (msvc-debug, 2026-11-01) |
| TC-LNK-007 | LINK_CUT(대상 전 링크 차단·해제), GCS_LINK_CUT(대상↔GCS만, 0.1 s 뒤 자동 해제, 대상이 GCS면 GCS 전 링크), ENGINE 무시 | `tests/test_datalink.cpp` | IMP-LNK-010 | 통과 (msvc-debug, 2026-11-01) |
| TC-LNK-008 | 6대 × 150 프레임 브로드캐스트(GE·지터·대역폭·거리 혼합): 같은 시드에서 송신 도착 순서를 뒤집어도 outcome 순서·값 동일, 다른 시드는 다름 | `tests/test_datalink.cpp` | IMP-LNK-008, DEC-005 | 통과 (msvc-debug, 2026-11-01) |
| TC-LNK-009 | LoadScenario(sim/ctrl/cmd) 시드, rx 키·출처·페이로드 보존, outcome 필드, 브로드캐스트 수신자(같은 편 무전기만), 미지·사망 수신자 NODE_DEAD, 자기 자신 제외, tick마다 FrameDone | `tests/test_datalink.cpp` | IMP-LNK-008 | 통과 (msvc-debug, 2026-11-01) |
| TC-LNK-010 | LinkState: 3 km UP, 15 km DEGRADED(SNR 여유), 40 km DOWN, SNR 값, 주기, 재밍·고장 쌍 DOWN·손실률 1, 키 a<b | `tests/test_datalink.cpp` | IMP-LNK-009 | 통과 (msvc-debug, 2026-11-01) |
| TC-LNK-011 | 내장 프로파일 표, 종류별 기본, GCS 링크 100 km, 방향별 링크 시드, 모르는 프로파일 대체·기록, Start.seed 덮어쓰기, Reset 시 전송 중 목록 비움 | `tests/test_datalink.cpp` | IMP-LNK-001, IMP-LNK-008 | 통과 (msvc-debug, 2026-11-01) |
| TC-LNK-012 | 송신자만 영역 안: 20건 전달, 수신자 영역 안: 20건 JAMMED, `pair_state.jammed`는 양방향 참 | `tests/test_datalink.cpp` | IMP-LNK-012 | 통과 (msvc-debug, 2026-11-02) |
| TC-LNK-013 | 오목 다각형 내부·홈·외부, 고도대 경계(최소·최대 포함, 0.1 m 밖 제외, 상한 0 무제한), 원 `zone` 고도 무관. 버스: 다각형×고도대 안 JAMMED, 대역 위·아래 전달, `area`가 `zone`보다 우선, `area` 없으면 `zone` | `tests/test_datalink.cpp` | IMP-LNK-013 | 통과 (msvc-debug, 2026-11-02) |
| TC-LNK-014 | `apply_override`(설정 필드·명시 0 덮어쓰기, 미설정 유지, `ge` 네 값 대체). 버스(LoadScenario): base 지정 max_range 5 km(송·수신 모두), base 비움 같은 이름 재정의 지연 40 ms, 앞 항목 base 연쇄(지연 100 ms + max_range 상속), 모르는 base 기록, 재적재 시 재정의 제거 | `tests/test_datalink.cpp` | IMP-LNK-014 | 통과 (msvc-debug, 2026-11-02) |
| TC-LNK-015 | 브로드캐스트 1건: 같은 편 수신자마다 outcome 하나(전달·OUT_OF_RANGE·NODE_DEAD·JAMMED), 다른 편 없음, rx는 닿은 수신자만 | `tests/test_datalink.cpp` | IMP-LNK-008, DEC-032 | 통과 (msvc-debug, 2026-11-02) |
| TC-LNK-016 | `sim/ctrl/scenario`만으로 적재(시드·엔티티), lockstep 준비 신호 1건(`datalink-0`, frame 0), 같은 name 재발행(내용이 달라도) 무시, 다른 name 재적재·재신호, `LoadScenario` 후 같은 name 무시, 실시간은 신호 없음, 빈 participant는 신호 없음, 시나리오 프로파일 지연 100 ms 반영 | `tests/test_datalink.cpp` | IMP-LNK-015, IMP-LNK-016 | 통과 (msvc-debug, 2026-11-02) |
| TC-LNK-017 | 한 프레임에 5만 건 홍수(`max_pending` 1000, 틱당 400 쌍, 전송 중 3000, 지연 5 s 프로파일): 입력 큐·전송 중 목록 상한 유지, 매 틱 FrameDone, QUEUE_OVERFLOW 기록(outcome 5000건 미만), 홍수 뒤 큐가 비고 새 메시지 전달, 틱당 100 쌍 상한이면 350건을 다음 틱으로 미룸 | `tests/test_datalink.cpp` | IMP-LNK-017 | 통과 (msvc-debug, 2026-11-02) |
| TC-LNK-018 | 불완전 링크(GE·지터·대역폭) 3기 200 프레임: 같은 시드에서 송신이 틱 전/후에 도착해도, 반복해도 outcome 동일, 다른 시드는 다름, 손실·전달이 모두 있음 | `tests/test_datalink.cpp` | IMP-LNK-018, DEC-039 | 통과 (msvc-debug, 2026-11-02) |
| TC-LNK-019 | 참여자 FrameDone 대기: 첫 틱은 즉시, 이후 틱은 `agent-0`의 이전 프레임 FrameDone 전까지 보류(FrameDone 미발행, 늦게 온 tx 보류), 도착 후 처리·FrameDone, FrameDone이 틱보다 먼저 와도 즉시 처리 | `tests/test_datalink.cpp` | IMP-LNK-019, DEC-039 | 통과 (msvc-debug, 2026-11-02) |
| TC-LNK-020 | 틱마다 rx·link/outcome·link/state를 모두 발행한 뒤 FrameDone이 마지막, 틱당 FrameDone 1건 (같은 스레드에서 순서대로 발행) | `tests/test_datalink.cpp` | IMP-LNK-017, DEC-040 | 통과 (msvc-debug, 2026-11-03) |
| TC-LNK-021 | on_tick·on_done을 다른 스레드에서 동시에 호출(300프레임)해도 틱마다 FrameDone은 rx 뒤에 정확히 1건 (`run_mu_` 직렬화) | `tests/test_datalink.cpp` | IMP-LNK-019, DEC-040 | 통과 (msvc-debug, 2026-11-03) |
| TC-LNK-022 | 송신 개수 장벽: sent_count 3 > 수신 1이면 대기·3건 채우면 진행, sent_count 없으면 조건 없음, Datalink FrameDone.sent_count = FrameDone 전에 발행한 rx 수, 통신 범위 밖 손실 메시지 미계수, realtime은 대기·sent_count 없음 | `tests/test_datalink.cpp` | IMP-LNK-021, DEC-044 | 통과 (msvc-debug, 2026-11-05) |
| TC-LNK-023 | lockstep rx 하한: 지연 0, 지연 5 ms(틱 사이 도착), 틱당 2쌍 상한 이월에서 틱 k의 모든 rx와 DELIVERED 결과가 `rx_time_us >= T_k`. realtime은 지연 0이면 송신 시각 그대로(하한 미적용). TC-LNK-005·009 기대값을 DEC-054에 맞춤 | `tests/test_datalink.cpp` | IMP-LNK-022, DEC-054 | 통과 (msvc-debug, 2026-11-06) |
| TC-LNK-024 | 프레임 0 송신이 프레임 1 송신보다 앞서 도착: 정상 순서, 프레임 0 송신이 뒤늦게 도착한 경우(realtime rx 30 ms < 50 ms, lockstep 먼저 전달), tx 시각 0 유지, 지연 0이면 틱 0에 처리하지 않고 rx_time = T_1 (DEC-054) | `tests/test_datalink.cpp` | IMP-LNK-023, DEC-054 | 통과 (msvc-debug, 2026-11-09) |
| TC-LNK-025 | `publisher` + 시각 0은 마지막 틱 시각, `publisher` + 시각은 헤더 시각, `publisher` 없음 + 시각 0은 0, `publisher`는 rx로 그대로 전달 | `tests/test_datalink.cpp` | IMP-LNK-023, DEC-077 | 통과 (msvc-debug, 2026-11-09) |
| TC-LNK-026 | 같은 입력 2회 동일 출력, 프레임 0 송신이 틱 0 앞이든 뒤든 동일 출력(지연 30±8 ms·손실 있음, 지연 0) | `tests/test_datalink.cpp` | IMP-LNK-023, DEC-039 | 통과 (msvc-debug, 2026-11-09) |
| TC-LNK-027 | Heartbeat 발생: 2 Hz에서 1초에 기체당 3회, 틱 시각 고정, key·iface·msg_type·payload, `sequence` 1부터, `controlling_gcs`와 첫 GCS 규칙, 없는 GCS·비기체 제외, tx 미발행, outcome 1건, `sent_count` 반영, Reset 시 번호 재시작, 0 Hz 끔, 기본 1 Hz | `tests/test_datalink.cpp` | IMP-LNK-024, DEC-078 | 통과 (msvc-debug, 2026-11-10) |
| TC-LNK-028 | Heartbeat 링크 판정: `GCS_LINK_CUT`·`LINK_CUT`·재밍·거리 초과에서 끊기고 해제 시 재개, 사망 시 끊김, 다른 기체는 영향 없음, 끊긴 구간에도 `sequence` 증가 | `tests/test_datalink.cpp` | IMP-LNK-024, REQ-LNK-003, DEC-078 | 통과 (msvc-debug, 2026-11-10) |
| TC-LNK-029 | Heartbeat 결정성: 지연·지터·GE 손실·토큰 버킷과 일반 C2가 섞일 때 같은 시드 2회의 rx·outcome 동일, 다른 시드는 다름, lockstep `rx_time >= T_k`, FrameDone 매 틱 | `tests/test_datalink.cpp` | IMP-LNK-024, DEC-039, DEC-054 | 통과 (msvc-debug, 2026-11-10) |
| TC-LNK-030 | `link/state` 분산: 30대 435쌍, 주기 0.5 s, dt 20 ms·30 ms(나누어떨어지지 않음)에서 창마다 쌍별 정확히 1건, 틱당 최대 ceil(N/S), 헤더 시각 = 낸 틱. 주기 < dt면 틱마다 전 쌍, 0.25 s/20 ms 창마다 1건, 스폰 쌍은 다음 창부터, 죽은 쌍은 계속, 틱 건너뜀 시 남은 쌍 1회 후 새 창. TC-LNK-010을 분산에 맞춤 | `tests/test_datalink.cpp` | IMP-LNK-025, DEC-084 | 통과 (msvc-debug, 2026-11-13) |
| TC-LNK-031 | `link/state` 결정성: 이동·재밍·송신이 섞인 같은 입력 2회의 `link/state` 키·바이트 동일 | `tests/test_datalink.cpp` | IMP-LNK-025, DEC-005, DEC-039 | 통과 (msvc-debug, 2026-11-13) |
| TC-LNK-032 | `link/state` 비용 절감 후 값 불변: 미등록 프로파일 쌍 = 같은 위치 default 쌍 값, 경고 1회 / 재사용 LinkState에 앞 쌍 값(재밍·손실)이 남지 않음, 왕복 직렬화 동일 / 창 중간 재적재 뒤 새 엔티티 쌍만 창당 1건 | `tests/test_datalink.cpp` | IMP-LNK-026, DEC-086, DEC-084 | 통과 (msvc-debug, 2026-11-15) |
| TC-LNK-033 | 링크별 순서: jitter 25 ms(지연 30 ms)로 틱마다 3건, realtime에서 키별 seq·rx_time 단조, 짧은 표본이 뒤에 온 경우(직전 rx로 묶임) 10건 넘게 발생, lockstep에서도 순서 유지와 rx_time >= T_k, 같은 입력 2회 동일 | `tests/test_datalink.cpp` | IMP-LNK-027, DEC-102, DEC-054, DEC-005 | 통과 (msvc-debug, 2026-11-22) |
| TC-LNK-034 | 다른 링크는 서로 막지 않음: 다른 수신자 링크의 rx 시각은 옆 링크 송신 유무와 무관하게 같고, 같은 쌍의 P2P·C2는 각자 순서를 지키며 서로 앞지를 수 있다. 브로드캐스트는 수신자별 순서 | `tests/test_datalink.cpp` | IMP-LNK-027, DEC-102 | 통과 (msvc-debug, 2026-11-22) |
| TC-LNK-035 | 이월 송신의 순서: 틱 처리량 상한(6경로 중 4)과 대역폭 대기(40 kbps)에서 lockstep·realtime 모두 순서 유지, lockstep rx_time >= T_k | `tests/test_datalink.cpp` | IMP-LNK-027, DEC-102, DEC-054, DEC-039 | 통과 (msvc-debug, 2026-11-22) |
| TC-LNK-036 | 자기 재밍 면제: 소유 기체가 자기 영역 안에서 GCS→기체·피어→기체 수신, 같은 영역 안 다른 기체(같은 편·적)는 JAMMED, 소유 기체가 다른 기체 영역 안이면 JAMMED, 자기 영역만 남으면 수신, `link/state`·pair_state jammed가 같은 규칙, 같은 입력 2회의 판정·`link/state` 바이트 동일. TC-LNK-012는 그대로 통과 | `tests/test_datalink.cpp` | IMP-LNK-028, DEC-107, DEC-028, DEC-005 | 통과 (msvc-debug, 2026-11-24) |
| TC-LNK-037 | DEM LOS: `RawDemLoader`로 임시 `swarm-dem-grid` v1 2000 m 능선 DEM을 `GridTerrain`으로 적재해 평지 500 m 통과 대비 DEM 500 m `NO_LOS`·`pair_state.los=false`, 2500 m 상승 시 전달·`pair_state.los=true` 확인 | `tests/test_datalink.cpp` | IMP-LNK-029, DEC-053 | 통과 (msvc-debug, 2026-12-03) |
| TC-LNK-038 | `InjectFault.duration_s` 비유한(`NaN`·`±inf`)·음수 차단: `LINK_CUT`·`GCS_LINK_CUT` 모두 로그 후 무시(링크 유지), 기존 유효 고장 미훼손, 정상 해제 및 유한 양수 만료 유지 | `tests/test_datalink.cpp` | IMP-LNK-030, DEC-038 | 통과 (msvc-debug, 2026-12-03) |
| TC-LNK-039 | `LinkEnvelope.priority` 정렬: `max_routes_per_tick=1`에서 같은 `tx_time`의 `priority=0` C2가 먼저 도착·사전순 앞선 `priority=10` P2P보다 먼저 라우팅, 토큰 버킷 혼잡 시 고우선순위 우선 수용, `0→2→5` 전달 순서 및 도착 순서 반전 시 lockstep 결정성 일치 | `tests/test_datalink.cpp` | IMP-LNK-031, DEC-005, DEC-039 | 통과 (msvc-debug, 2026-12-03) |
| TC-LNK-040 | `GcsHeartbeat` 50프레임 분산(DEC-136, O-43): 1 Hz·50 Hz(50프레임) 100대 3초 창마다 UAV당 정확히 1회·1 s 간격·단일 프레임 피크 `<= ceil(100/50)=2`, 53대(`<=2`)·12대(`<=1`)·비정수 `dt=30 ms`(33슬롯 50대 `<=2`), 시나리오 선언 순서 반전 시 결정론 일치, 틱 건너뜀 잔여 마감. TC-LNK-027을 분산(3개 창·2번째 기체 위상 오프셋)에 맞춤 | `tests/test_datalink.cpp` | IMP-LNK-032, DEC-136, DEC-084, DEC-078 | 통과 (msvc-debug/release, 2026-12-06) |
| TC-LNK-041 | 모기 발사 독립 FPV 예약 슬롯(`stowed`): 미발사 중 `GcsHeartbeat`·`LinkOutcome`·`link/state` 0건 → `SpawnEvent` deploy 활성화(`GcsHeartbeat` seq 1부터·브로드캐스트·`link/state UP`) → `fpv_default` 재밍 구역 `JAMMED` 적용 → `Reset` 시 `stowed=true` 복원 | `tests/test_datalink.cpp` | IMP-LNK-033, DEC-138, DEC-078 | 통과 (msvc-debug/release, 2026-12-06) |
| TC-LNK-042 | 분리된 `sim_bus`/`l1_bus` 격리 검증: `l1_bus` `swarm/*/tx/**`만 수신·`l1_bus` `swarm/*/rx/**`·`GcsHeartbeat` 발행, `sim_bus` `tx` 무시, `link/**`·`sim/clock/done/*`는 `sim_bus` 전용 | `tests/test_datalink.cpp` | IMP-LNK-034, DEC-142 | 통과 (msvc-release & Ubuntu 26.04, 2026-12-25) |
| TC-LNK-043 | 1 Hz 링크 집계(`LinkStatsAggregate`) 검증: `--outcome-mode` `both`(기본 하위 호환)/`aggregate`/`auto`(임계치 ≤50 vs 초과) Raw 발행 전환, 온디맨드 `sim/ctrl/link_outcome_watch` 지정 엔티티 Raw 발행, `window_us >= 1 s`, `drop_by_reason`(`OUT_OF_RANGE`), `entities`, Top-64 `hot_pairs`, `p95 >= p50`, 동일 입력 2회 직렬화 바이트 결정성 일치 | `tests/test_datalink.cpp` | IMP-LNK-035, OPN-034, REQ-PRF-002, REQ-UI-005 | 통과 (msvc-debug, 2026-12-29) |
| TC-LNK-044 | P2P 멀티홉 중계 검증: 3노드 체인 `max_hops=1` `OUT_OF_RANGE` 손실 vs `max_hops=2` 중계 전달(2홉 지연 합산 ≥ 40 ms), 4노드(3홉) 체인 `max_hops=2` 차단 vs `max_hops=3` 전달(지연 ≥ 60 ms) | `tests/test_datalink.cpp` | IMP-LNK-036, DEC-005 | 통과 (msvc-release, 2026-12-30) |

## 제약과 다음 단계

- 재밍 주파수대는 계약에 없어 반영하지 않는다. 다각형은 위경도 평면 판정이라 날짜변경선·극 부근 영역은 지원하지 않는다.
- 피어 중계(멀티홉)는 하지 않는다. 링크가 직접 닿는 수신자에게만 전달한다.
- 폭주 폐기 outcome은 틱당 `max_overflow_outcomes`건까지이고 나머지는 건수만 로그에 남는다. 브로드캐스트 폭주 폐기는 dst=src 한 건으로 기록한다.
- 계약·타 WP 발견(QA-013): Datalink는 같은 입력(tx 내용·프레임)에 같은 결과를 낸다(TC-LNK-018, 019). 그러나 Datalink가 틱 f를 처리하며 낸 rx가 에이전트에 틱 f+1 전/후 어느 쪽에 도착하느냐는 Core의 다음 틱 발행과 경합한다. `--only 024`는 이 상태에서 같은 시드 2회 결과가 여전히 다르다(시드 7 최대 1.63 m, 20261104 최대 3.46 m, 프레임 수·누락도 다름). Datalink→에이전트 rx를 프레임 번호로 확정하려면 에이전트가 틱 f 처리 시 `rx_time_us <= 틱 시각`인 rx만 소비하거나 Core가 Datalink의 FrameDone 뒤에 rx 소비를 보장하는 규칙이 필요하다(WP3·WP1, 계약 변경 요청).

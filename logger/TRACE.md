# WP7 기록·재생 (LOG) 추적표

## 구조

```mermaid
flowchart LR
    BUS["swarm::Bus<br/>(키 **)"] -- "Sample(키, 페이로드, 인코딩)" --> REC["Recorder"]
    REC -- "채널 = 키<br/>스키마 = FileDescriptorSet" --> MCAP[("MCAP")]
    MCAP --> PLAY["replay()<br/>log_time 순, 간격 / rate"]
    PLAY -- "같은 키·인코딩" --> BUS2["swarm::Bus"]
```

## 구현

| ID | 내용 | 위치 | 근거 |
|---|---|---|---|
| IMP-LOG-001 | `Recorder`: 버스의 키 표현식(기본 `**`)을 구독해 MCAP으로 기록. 채널은 (키, 인코딩)마다 하나, topic = Zenoh 키, 원래 인코딩은 채널 메타데이터 `zenoh_encoding`. 다중 스레드 콜백 안전 | `src/mcap_log.cpp`, `include/swarm/logger/mcap_log.hpp` | DEC-011, PRP-LOG-001, REQ-LOG-001 |
| IMP-LOG-002 | 스키마: `application/protobuf;<타입>`이면 schema encoding `protobuf`, 데이터는 의존 파일을 먼저 둔 FileDescriptorSet. 모르는 타입·비 protobuf는 스키마 없이 기록. 정적 라이브러리에서 swarm.v1 디스크립터 등록 보장 | `src/mcap_log.cpp` | DEC-011, PRP-LOG-001 |
| IMP-LOG-003 | `replay()`: log_time 순으로 읽어 원래 간격 / rate로 같은 키·인코딩에 발행. rate ≤ 0은 최대 속도, 키 필터, `std::stop_token` 정지, 시계·대기 주입 | `src/mcap_log.cpp` | REQ-LOG-001, DEC-011 |
| IMP-LOG-004 | `inspect()`: 채널별 메시지 수·인코딩·스키마, 시간 범위 | `src/mcap_log.cpp` | REQ-LOG-001 |
| IMP-LOG-005 | 실행 파일 `swarm_logger info / record / replay [--rate] [--key] [--backend] [--dry-run]`. 버스 백엔드는 현재 `memory`만 있다(Zenoh는 통합 시 연결) | `src/main.cpp` | REQ-LOG-001, REQ-NET-001 |
| IMP-LOG-006 | 의존성: vcpkg `mcap`(`unofficial-mcap`, 헤더 전용, 압축 없음). 없으면 `MCAP_INCLUDE_DIR`에서 헤더를 찾고, 둘 다 없으면 logger/를 건너뛴다 | `CMakeLists.txt`, 루트 `vcpkg.json` | DEC-022 |
| IMP-LOG-007 | `swarm_logger`의 버스를 공용 `open_bus`로 연다. Zenoh 백엔드와 공통 버스 옵션(`--bus`, `--connect` 등) 지원 | `src/main.cpp`, `CMakeLists.txt` | DEC-026 |
| IMP-LOG-008 | 재생 시 `sim/ctrl/status`의 `SimStatus.replay`를 true로 바꿔 발행 | `src/mcap_log.cpp` | DEC-031 |
| IMP-LOG-009 | `swarm_logger record`가 SIGTERM과 Windows Ctrl+Break(SIGBREAK)도 처리해 MCAP을 닫고 종료 (P0 데모 실행기에서 프로그램으로 정지) | `src/main.cpp` | REQ-LOG-001, DEC-026 |
| IMP-LOG-010 | 기록기 유한 큐: 구독 콜백은 큐에 넣기만 하고 쓰기 스레드가 MCAP에 쓴다. 건수(100,000)·바이트(64 MiB) 상한을 넘으면 새 샘플을 버리고 `dropped_count()`에 센다. `stats()`로 큐 길이·최대치·드롭 수를 본다. CLI `--stats`, `--max-queue-messages`, `--max-queue-mib` (QA-006) | `src/mcap_log.cpp`, `include/swarm/logger/mcap_log.hpp`, `src/main.cpp` | REQ-LOG-001, DEC-011 |
| IMP-LOG-011 | 메시지 색인을 쓰지 않는다(`RecorderOptions::message_index`=false). 채널이 수만 개일 때 writer의 청크별 색인이 RSS를 부하에 비례해 키웠다(QA-006 원인). 색인이 없으므로 log_time을 단조 증가로 고정하고, 읽을 때 색인이 없는 파일은 파일 순서로 읽는다 | `src/mcap_log.cpp` | REQ-LOG-001, DEC-011 |
| IMP-LOG-012 | 구독 콜백·기록 경로 비용 절감(DEC-086). 콜백은 (키, 인코딩) 문자열 복사를 없애고 정수 id만 달며(큐 락 안의 해시 조회), 쓰기 스레드가 잠들어 있고 큐가 빈 때만 깨운다. 쓰기 스레드는 첫 항목에 바로 깨지 않고 2 ms 또는 256건까지 모아 한 번에 쓰고, 배치당 락을 한 번만 쥐며, 채널·sequence를 id 인덱스 배열로 찾는다. 기록 범위와 파일 내용은 그대로(TC-LOG-011) | `src/mcap_log.cpp` | REQ-LOG-001, DEC-086 |
| IMP-LOG-013 | TC-LOG-011 골든 비교를 파일 바이트에서 메시지 내용 해시로 바꾼다. 스키마 레코드의 FileDescriptorSet 직렬화가 protobuf 버전마다 달라 linux(protobuf 3.21)에서 깨졌다. 해시 대상은 채널 id·토픽·메시지 인코딩·스키마 이름·log_time·publish_time·sequence·페이로드(스키마 바이트 제외). 골든 값은 IMP-LOG-012 이전 구현(9930206^)으로 다시 만들었다. 제품 코드는 그대로 | `tests/test_logger.cpp` | REQ-LOG-001, DEC-086 |
| IMP-LOG-014 | MCAP_INCLUDE_DIR 대체 경로의 INTERFACE 타깃 `swarm_mcap`에 WIN32일 때 `MCAP_PUBLIC=`를 정의한다. 정적 링크인데 mcap `visibility.hpp`가 `_WIN32`에서 dllimport로 두어 mingw에서 `__imp_` 링크 오류가 났다. msvc는 vcpkg 포트를 써서 이 경로를 타지 않는다 | `CMakeLists.txt` | REQ-LOG-001 |
| IMP-LOG-015 | A-GRA MA L1 듀얼 버스 기록·재생(`--l1-bus`, Phase 2): `Recorder(..., Bus* l1_bus = nullptr)`가 `bus`(`opts.keyexpr`)와 `l1_bus`(L1 키)를 동시 구독해 단일 MCAP에 기록하고, `replay(..., Bus* l1_bus = nullptr)`가 `swarm/`·`cal/` 키를 `l1_bus`로 라우팅 발행. `swarm_logger` CLI `open_l1_bus()` 연동 및 `recording` 기동 로그 `fflush(stdout)` 보장 | `include/swarm/logger/mcap_log.hpp`, `src/mcap_log.cpp`, `src/main.cpp` | DEC-142, REQ-LOG-001, REQ-NET-001 |
| IMP-LOG-016 | MCAP 청크 압축(`Compression::kNone\|kLz4\|kZstd`, `compression_supported()`, CLI `record --compression none\|lz4\|zstd`, 기본 `none`) 및 시간축 Seek(`ReplayOptions::start_s`/`end_s`, CLI `replay --start-s/--end-s`, 첫 메시지 `log_time` 기준 상대 시각 구간 재생) | `include/swarm/logger/mcap_log.hpp`, `src/mcap_log.cpp`, `src/main.cpp` | REQ-LOG-001, DEC-011 |

## 시험

`ctest --preset msvc-debug` (시험 `swarm_logger_tests`)

| ID | 내용 | 위치 | 근거 | 결과 |
|---|---|---|---|---|
| TC-LOG-001 | 채널 topic = 키, message encoding `protobuf`, 스키마 이름·인코딩, 메타데이터 인코딩. 스키마의 FileDescriptorSet만으로 풀을 만들어 TruthFrame을 동적 해석하면 원본과 같다. 비 protobuf·모르는 타입은 스키마 0 | `tests/test_logger.cpp` | IMP-LOG-001, IMP-LOG-002 | Pass |
| TC-LOG-002 | InMemoryBus 기록 → 재생: (키, 페이로드, 인코딩) 순서열 일치, 시간 범위, inspect 합계 | `tests/test_logger.cpp` | IMP-LOG-001, IMP-LOG-003, IMP-LOG-004 | Pass |
| TC-LOG-003 | 배속 1, 2, 0.5에서 발행 시각 오프셋 = 기록 오프셋 / rate (가짜 시계). rate 0은 대기 없음 | `tests/test_logger.cpp` | IMP-LOG-003 | Pass |
| TC-LOG-004 | 재생 키 필터(`swarm/*/tx/**`)와 기록 키 필터(`truth/**`) | `tests/test_logger.cpp` | IMP-LOG-001, IMP-LOG-003 | Pass |
| TC-LOG-005 | `stop_token`으로 재생 중단 | `tests/test_logger.cpp` | IMP-LOG-003 | Pass |
| TC-LOG-006 | 4개 스레드 동시 발행 2000건을 모두 기록 | `tests/test_logger.cpp` | IMP-LOG-001 | Pass |
| TC-LOG-007 | 재생한 `SimStatus`의 `replay`=true, 나머지 필드 보존 | `tests/test_logger.cpp` | IMP-LOG-008 | Pass |
| TC-LOG-008 | 큐 상한: 상한 0이면 전부 드롭, 상한 8이면 큐 최대 ≤8, 쓴 수+드롭 수=보낸 수 | `tests/test_logger.cpp` | IMP-LOG-010 | Pass |
| TC-LOG-009 | 150만 건·채널 1.5만 개 기록 시 RSS 증가 <100 MB(실측 41 MB), 드롭 0 | `tests/test_logger.cpp` | IMP-LOG-011 | Pass |
| TC-LOG-010 | 시계가 거꾸로 가도 파일이 log_time 순이고 재생 순서가 맞다(색인 유/무) | `tests/test_logger.cpp` | IMP-LOG-011 | Pass |
| TC-LOG-011 | 같은 입력(채널 여러 종류·빈 페이로드·시계 역행)으로 만든 MCAP 파일의 메시지 내용이 IMP-LOG-012 이전 구현의 것과 같다(메시지 FNV-1a 해시 일치) | `tests/test_logger.cpp` | IMP-LOG-012 | Pass |
| TC-LOG-012 | TC-LOG-011의 골든이 protobuf 버전에 상관없이 같다(스키마 레코드를 해시에서 뺀다). msvc(vcpkg protobuf)와 linux(protobuf 3.21)에서 같은 값 | `tests/test_logger.cpp` | IMP-LOG-013 | Pass(msvc, linux) |
| TC-LOG-013 | mcap 대체 경로(MCAP_INCLUDE_DIR)로 mingw-debug에서 swarm_logger_tests가 링크되고 통과한다. msvc·linux 빌드는 그대로 통과 | `tests/test_logger.cpp` | IMP-LOG-014 | Pass |
| TC-LOG-014 | 듀얼 버스(`sim_bus` + `l1_bus`) 동시 MCAP 기록(`truth/state` + `swarm/**`) 및 `replay(..., &l1_out)` 라우팅 왕복 검증 | `tests/test_logger.cpp` | IMP-LOG-015, DEC-142 | Pass (msvc-release & Ubuntu 26.04, 2026-12-25) |
| TC-LOG-015 | MCAP 지원 압축(`none`/`lz4`/`zstd`) 기록·읽기 왕복 및 시간축 Seek(`--start-s 1.0 --end-s 2.5` → 4건 재생·2건 스킵) 검증 | `tests/test_logger.cpp` | IMP-LOG-016 | Pass (msvc-release, 2026-12-30) |

시험 결과(2026-11-01, msvc-debug): swarm_api_tests, swarm_logger_tests 통과 (100% tests passed out of 2)
시험 결과(2026-11-03, msvc-debug): swarm_logger_tests 통과 (TC-LOG-008~010 추가). QA-006: 큐 대기가 아니라 MCAP 메시지 색인이 원인이어서 IMP-LOG-011로 고쳤다.
시험 결과(2026-11-15, msvc-debug): swarm_logger_tests 통과 (TC-LOG-011 추가, 파일 바이트가 IMP-LOG-012 이전과 동일). msvc-release P1 판정 구성(d3_w, 1 Agent, lockstep rate 0, 측정 6000프레임) 같은 시간대 교차 짝 측정 각 10회 평균: Logger 끔 2.30 ms(8.95배), 이전 Logger 2.52 ms(8.03배), 이후 Logger 2.32 ms(8.66배). 중앙값은 2.10 / 2.45 / 2.32 ms. 측정 잡음이 커서 이득은 평균 약 0.2 ms, 중앙값 약 0.13 ms로 본다.
시험 결과(2026-11-21, msvc-debug): TC-LOG-011 골든을 메시지 내용 해시로 바꿈(IMP-LOG-013, TC-LOG-012). 이전 구현(9930206^)과 현재 구현이 같은 값 4037387424296859868을 내며 swarm_logger_tests 통과. linux-debug(WSL Ubuntu 24.04, GCC 13, protobuf 3.21.12)에서도 같은 값으로 통과.

# A-GRA MA L1 Cyclone DDS 선택 백엔드(B안) 상세 설계서

- 문서 상태: 확정 (`DEC-142` — `OPN-097` 해소, Phase 1 `IMP-API-031` 완료, Phase 2 `IMP-LNK-034`/`IMP-AGT-083`/`IMP-GW-059`/`IMP-LOG-015`/`TC-QA-242` 완료)
- 기준 계약: `0.28.0` ([10_contracts.md](../00_core/10_contracts.md))
- 관련 결정·항목: `DEC-002`, `DEC-013`, `DEC-022`, `DEC-026`, `DEC-043`, `DEC-044`, `DEC-083`, `DEC-093`, `DEC-099`, `DEC-142`, `OPN-071`, `OPN-097` ([02_registry.md](../00_core/02_registry.md))

---

## 1. 배경 및 Distribution D 제약

### 1.1 설계 배경

`SwarmFlSim`은 `DEC-002`에 따라 전체 프로세스 간 통신을 Zenoh 단일 버스로 통일하고, `DEC-013`에 따라 기체 계층(MA/FA/MS/MP)을 A-GRA L1 포트 경계로 분리하며, `DEC-026`에 따라 모든 프로세스가 [open_bus.hpp](../../bus/include/swarm/bus/open_bus.hpp) / [bus.py](../../api/python/src/swarm_api/bus.py)의 `open_bus()` 추상화 뒤에 놓이도록 설계했다.

한편 [44_standards_conformance.md](44_standards_conformance.md) §4 및 `OPN-071`에 기록된 바와 같이, A-GRA MA L1(요구 `MA-L1-009~012`·`025` 수준 개념)은 DMS 계층의 DDS 사용을 전제로 하며 이는 `DEC-002`와 충돌한다. 이에 `DEC-099`는 **공식 L1 준수 문서와 자동 시험 도구를 입수하기 전까지 미들웨어 교체를 보류하되, 착수 시에는 `open_bus`에 DDS 백엔드를 추가해 MA L1 포트만 DDS로 여는 B안**을 방향으로 지정했다. 본 문서는 `OPN-097`의 검토 근거로서 B안의 상세 기술 사양, 비침투 PoC 실측, `open_bus` 확장 초안 및 Phase 1~3 도입 로드맵을 정리한다.

### 1.2 보안 경계 및 비과장 원칙 (`DEC-093`, `DEC-099`)

> [!IMPORTANT]
> - **Distribution D 절대 비인용**: 본 문서는 배포 제한(**Distribution D**) 표기 문서 및 공개 승인이 확인되지 않은 인터페이스 볼륨의 세부 절·규칙·토픽 명명·QoS 표를 일절 참조하거나 인용하지 않는다.
> - **공개 출처 한정**: 본 설계는 공개(**Distribution A**) A-GRA 6.0a XSD(`006.0.ASK`), OMG DDS 1.4 / RTPS 2.3 / XTypes 1.3 공개 표준, Eclipse Cyclone DDS 공개 사양, 그리고 저장소 내 구현([10_contracts.md](../00_core/10_contracts.md), [backend_dds.py](../../third_party/agra_lacal/server/backend_dds.py)의 공학적 스레딩/QoS 패턴)에만 근거한다.
> - **준수 과장 금지 (`DEC-093`, `DEC-099`)**: 본 B안을 구현하더라도 공식 A-GRA L1 준수 문서·자동 L1 시험 도구와 DDS 상세 프로파일을 입수·검증하기 전에는 **"A-GRA MA L1 전면 준수"**를 주장하지 않는다. Phase 1~2의 달성 범위는 **"A-GRA MA L1 경계용 선택적 Cyclone DDS 전송 백엔드 제공"**으로 명확히 한정한다([COMPLIANCE.md](../../COMPLIANCE.md), [45_standards_report.md](45_standards_report.md)).

---

## 2. Zenoh vs Cyclone DDS 비교 및 비침투 PoC 실측 결과

### 2.1 기능·생태계 비교

| 항목 | Eclipse Zenoh (`1.10.2`, 현행 기본) | Eclipse Cyclone DDS (`0.10.4` / `0.10.5`, B안 옵션) | `SwarmFlSim` 적용 판단 |
|---|---|---|---|
| 전송 계층 | TCP/UDP/QUIC 다중 전송, 피어·라우터·클라이언트 | OMG RTPS 2.3 (UDP 유니캐스트/멀티캐스트, Linux SHM 옵션) | 내부 제어/대규모=Zenoh, L1 경계 옵션=DDS |
| 키·구독 모델 | 계층 와일드카드(`*`, `**`) 네이티브 지원 | 고정 `Topic` + `Partition` 와일드카드 조합 | `truth/**`, `sim/**` 등은 Zenoh 유지 유리 |
| 조회(`serve`/`get`) | Queryable 네이티브 지원 (`DEC-109`, `sim/ctrl/scenario`, `sim/ctrl/agent_state`) | 기본 Pub/Sub 중심 (RPC/Request-Reply 별도 토픽 쌍 필요) | `sim/ctrl/**` 조회 채널은 Zenoh 전용 유지 |
| QoS 체계 | Priority + `CongestionControl(BLOCK/DROP)` (`DEC-043`) | OMG DDS 표준 QoS (`Reliability`, `Durability`, `History`, `Liveliness`, `Partition`, `UserData`) | A-GRA DMS 계층 요구와 구조적 정합 |
| 라이선스 | EPL-2.0 / Apache-2.0 | `cyclonedds`: EPL-2.0 OR BSD-3-Clause / `cyclonedds-cxx`: EPL-2.0 | 저장소·외부 연동 모두 호환 |
| 3툴체인 호환 (`DEC-022`) | Windows MSVC/MinGW + Linux prebuilt/source | Windows `vcpkg`(`0.10.5`)·Ubuntu 26.04 `apt`(`0.10.5`, 24.04 `0.10.4` 호환)·PyPI(`>=0.10.5,<0.11`) | 선택 옵션(`SWARM_BUS_WITH_DDS=OFF`)으로 빌드 부담 격리 |

### 2.2 패키지 가용성 실측 (2026-12-25, 저장소 무수정)

| 환경 | 점검 대상 | 실측 결과 | 비고 |
|---|---|---|---|
| Windows `vcpkg` (`C:\dev\vcpkg`) | `cyclonedds` 포트 | **가용 (`0.10.5`)** — `EPL-2.0 OR BSD-3-Clause`, `!uwp & !(arm64 & windows)` | `shm`(iceoryx) feature는 `!windows` |
| Windows `vcpkg` (`C:\dev\vcpkg`) | `cyclonedds-cxx` 포트 | **가용 (`0.10.5`)** — `EPL-2.0`, `cyclonedds` + `openssl` 의존 | 프로젝트 [vcpkg.json](../../vcpkg.json)에는 미포함(현재 `protobuf`, `eigen3`, `mcap`만) |
| Windows Python (`third_party/agra_lacal`) | `pyproject.toml` / `server/backend_dds.py` | `cyclonedds>=0.10.5` 의존 선언 및 `DdsBackend` 구현 존재 | 루트 `.venv`와 `gateway/.venv` 모두 현재 `cyclonedds` 미설치 (`find_spec == None`) |
| WSL2 `Ubuntu-24.04` (`apt`) | `cyclonedds-dev`, `libddsc0t64`, `cyclonedds-tools` | **가용 (`0.10.4-1.1build3`, `noble/universe`)** | `idlc 0.10.4`, `ddsperf`, `libddsc.so.0.10.4` 포함; `python3-cyclonedds`는 apt 미제공(PyPI/`uv` 경로 사용) |

### 2.3 WSL2 비침투 2-프로세스 루프백 벤치마크 실측

- **실측 환경**: WSL2 `Ubuntu-24.04`, GCC C++20 `-O2`, `/tmp/dds_poc` 격리 실행 후 삭제(저장소·호스트 OS 무수정).
- **공정 조건**: 두 미들웨어 모두 **별도 OS 프로세스 2개 간 루프백 통신(IPC)**으로 계측.
  - Cyclone DDS `0.10.4`: C API(`libddsc`), `idlc` 생성 CDR 구조체(`uint64 seq` + `sequence<octet> payload`), RTPS/UDP `lo`, `AllowMulticast=false`, `ParticipantIndex=auto`, `MaxAutoParticipantIndex=32`, `Peers=127.0.0.1`, `RELIABLE` + `KEEP_ALL`(resource limit 4096), `WaitSet` 수신.
  - Zenoh `1.10.2`: C++ API(`/home/user/zenoh`), TCP `127.0.0.1`, `scouting/multicast/enabled=false`, `declare_publisher`, `Z_CONGESTION_CONTROL_BLOCK`(`DEC-043` 동일).
- **측정 항목**: RTT는 200회 워밍업 후 2,000회 ping-pong 왕복, 처리량은 20,000건 연속 단방향 발행→수신 완료 시각 기준.

| 측정 항목 | 페이로드 | Cyclone DDS `0.10.4` (IPC UDP `lo`) | Zenoh `1.10.2` (IPC TCP `lo`, BLOCK) | 비교 요약 |
|---|---:|---:|---:|---|
| 왕복 RTT `p50` | 256 B | **50.7 µs** | 109.6 µs | DDS가 **2.16× 저지연** |
| 왕복 RTT `p95` / `p99` | 256 B | **69.0 / 99.1 µs** | 144.0 / 288.6 µs | DDS 꼬리 지연(p99) **2.91× 낮음** |
| 왕복 RTT `p50` | 1,024 B | **53.2 µs** | 111.9 µs | DDS가 **2.10× 저지연** |
| 왕복 RTT `p95` / `p99` | 1,024 B | **88.8 / 156.8 µs** | 147.3 / 205.0 µs | DDS 꼬리 지연 우세 |
| 단방향 처리량 | 256 B | 216,088 msg/s (52.76 MB/s) | **2,073,744 msg/s (506.29 MB/s)** | Zenoh가 **9.60× 고처리량** |
| 단방향 처리량 | 1,024 B | 182,198 msg/s (177.93 MB/s) | **1,370,706 msg/s (1,338.58 MB/s)** | Zenoh가 **7.52× 고처리량** |

- **PoC 실측 핵심 교훈**:
  1. **듀얼 버스(B안)의 정량적 근거**: 시뮬레이션 내부 고속·고처리량 스트림(`truth/state`, `onboard_batch/**`, `link/**`, 100~300기 팬아웃)은 처리량이 7.5~9.6배 높고 와일드카드·Queryable을 지원하는 **Zenoh 유지**가 압도적으로 유리하다. 반대로 A-GRA MA L1 경계 메시지 교환은 단건 RTT p50 `50.7~53.2 µs`·p99 `< 160 µs`와 표준 RTPS QoS를 제공하는 **Cyclone DDS 선택 백엔드**가 충분한 실시간 여유를 가진다.
  2. **단일 호스트 유니캐스트 디스커버리 주의점**: PoC에서 `AllowMulticast=false` + `Peers=127.0.0.1`만 설정하면 기본 `ParticipantIndex=none`으로 인해 동일 호스트 2-프로세스 간 디스커버리가 성립하지 않았다. 멀티캐스트를 끈 로컬 실행(`--no-multicast` 대응)에서는 반드시 `<ParticipantIndex>auto</ParticipantIndex>`와 프로세스 수 이상의 `<MaxAutoParticipantIndex>`(예: `64`)를 XML 설정에 포함해야 한다.

---

## 3. B안 듀얼 버스 아키텍처

### 3.1 전체 구성도

```mermaid
flowchart LR
    subgraph SIM_PLANE["시뮬레이션·내부 제어 평면 (Zenoh 고정)"]
        direction TB
        CORE["SimCore (C++20)<br/>truth/** · sim/** · onboard/** · onboard_batch/**"]
        LOG["Logger (C++20)<br/>MCAP 기록·재생"]
        BRG["Bridge (Python)<br/>WebSocket / UI · Monitor"]
    end

    subgraph L1_PLANE["A-GRA MA L1 경계 평면 (Zenoh 기본 / Cyclone DDS 선택)"]
        direction TB
        DL["Datalink Emulator (C++20)<br/>모든 기체↔기체·GCS↔기체 경유 (DEC-008)"]
        AGT["Agent Runtime × K (Python)<br/>MA · FA (L1 포트 전용, DEC-013)"]
        GW["Gateway (Python)<br/>GCS rx/tx ↔ LA-CAL · STOMP · 외부 DDS"]
    end

    EXT["외부 C2 / OMS LA-CAL / 외부 DDS 노드"]

    CORE <-->|"Zenoh: sim/clock/**, truth/**, onboard_batch/**"| DL
    CORE <-->|"Zenoh: sim/clock/**, onboard/**, onboard_batch/**"| AGT
    CORE <-->|"Zenoh: sim/ctrl/scenario (Queryable)"| GW
    CORE -->|"Zenoh: **"| LOG
    CORE <-->|"Zenoh: sim/ctrl/cmd, truth/**"| BRG
    AGT -->|"Zenoh: sim/ctrl/agent_state (Queryable)"| GW

    DL <-->|"L1 버스 (Zenoh 기본 / DDS 선택)<br/>swarm/*/tx/** ↔ swarm/*/rx/**"| AGT
    DL <-->|"L1 버스 (Zenoh 기본 / DDS 선택)<br/>swarm/gcs-*/tx/** ↔ swarm/gcs-*/rx/**"| GW
    GW <-->|"LA-CAL / STOMP / (Phase 3) 외부 DDS"| EXT
```

### 3.2 채널 분리 기준

| 채널 그룹 | 키 패턴 ([10_contracts.md](../00_core/10_contracts.md) §3) | 백엔드 정책 | 분리 근거 |
|---|---|---|---|
| 시뮬레이션 통제·조회 | `sim/ctrl/**`, `sim/param/**` | **Zenoh 전용** | `Bus.serve`/`Bus.get` Queryable(`DEC-109`, `DEC-141`), 시뮬레이터 내부 통제(`DEC-014`) |
| 시간·lockstep 장벽 | `sim/clock/tick`, `sim/clock/done/*` | **Zenoh 전용** | `Z_CONGESTION_CONTROL_BLOCK` 결정론적 프레임 장벽(`DEC-005`, `DEC-043`, `DEC-044`) |
| 참값·물리·내부 온보드 | `truth/**`, `onboard/**`, `onboard_batch/**` | **Zenoh 전용** | 50–100 Hz 고처리량 일괄 전송(`DEC-081`, 300기 `REQ-PRF-002`), A-GRA L1 외부 비공개 |
| 데이터링크 관측 | `link/state/**`, `link/outcome/**` | **Zenoh 전용** | 시뮬레이션 내부 관측·UI/Monitor 표시용(`DEC-014`) |
| **A-GRA MA L1 경계** | **`swarm/<entity>/{tx,rx}/{c2,vi,ms,mp,p2p}/<msg>`** | **Zenoh 기본 / Cyclone DDS 선택 (`--l1-bus`)** | `DEC-013` L1 경계와 1:1 일치. Datalink 경유(`DEC-008`) 및 MA 격리 불변식 보존 |

- **불변식 보존**:
  - `DEC-013`: MA는 L1 포트(`tx`/`rx`)로만 통신하며 `truth/**`·`sim/**`에 직접 접근하지 않는다.
  - `DEC-008`: DDS 백엔드를 선택해도 모든 기체 간·지상-기체 간 L1 메시지는 반드시 `Datalink Emulator`의 `tx → rx` 경로를 경유한다(MA 간 직접 DDS 직결 금지).
  - `DEC-005` / `DEC-044`: `lockstep` 장벽(`sim/clock/**`)은 Zenoh에 남고, L1 DDS 경로는 `RELIABLE` QoS와 기존 `FrameDone.sent_count` 개수 장벽(`DEC-044`)을 동일하게 적용해 결정론을 유지한다.
  - **Logger 기록 범위**: `--l1-bus dds` 활성화 시 `Logger`도 동일 `--l1-bus dds` 옵션을 받아 L1 DDS 토픽을 구독해 기존과 동일한 키 이름(`swarm/<id>/{tx,rx}/...`)으로 MCAP에 기록한다.

---

## 4. 6개 세부 사양

### 4.1 토픽 / 파티션 매핑

Zenoh 키 `swarm/<entity>/<dir>/<iface>/<msg>`(예: `swarm/uav-001/rx/c2/TaskCommand`, `<dir> ∈ {tx, rx}`, `<iface> ∈ {c2, vi, ms, mp, p2p}`)는 4단 동적 구조를 가진다. DDS는 토픽 수 증가에 따른 SEDP 디스커버리 메타데이터 비용이 크므로, **고정 토픽(방향·인터페이스·신뢰도 축) + DDS `Partition` QoS(엔티티 축)** 조합으로 토픽 폭발을 방지한다.

| 축 | 매핑 규칙 | 예시 | 비고 |
|---|---|---|---|
| DDS `Topic` 이름 | `swarm/<dir>/<qos_cls>/<iface>` (`<qos_cls> ∈ {r, b}`) | `swarm/rx/r/c2`, `swarm/tx/b/p2p` | 총 토픽 수 최대 `2 × 2 × 5 = 20`개 고정 (기체 수 $N$과 무관) |
| DDS `Partition` | `swarm.<entity>` (구독 측 다중 기체/전체 수신 시 `"swarm.*"` 또는 담당 기체 파티션 목록) | `Partition("swarm.uav-001")`, `Partition("swarm.gcs-01")` | `Agent` 샤딩(`--entities`, `K` 프로세스)이 담당 기체 파티션만 구독 가능 |
| 메시지 종류·원본 키 | 페이로드 `SwarmEnvelope.key`에 원본 계약 키 보존 | `"swarm/uav-001/rx/c2/TaskCommand"` | 상위 `Agent`/`Datalink`/`Gateway`/`Logger`의 키 파싱 코드 무변경 |

- **문자 집합 안전성**: 엔티티 ID 규칙(`[a-z0-9][a-z0-9_-]*`, 최대 32자, [10_contracts.md](../00_core/10_contracts.md) §2)은 DDS 토픽·파티션 허용 문자 집합과 충돌하지 않으며, 특수 문자가 필요할 경우 가역 이스케이프를 적용한다.
- **와일드카드 구독 대체**:
  - `Datalink`: `swarm/tx/{r,b}/{c2,vi,ms,mp,p2p}` 10개 토픽에 `Partition("swarm.*")`로 구독.
  - `Agent`(기체 $M$대 호스팅): `swarm/rx/{r,b}/{c2,vi,ms,mp,p2p}` 토픽에 담당 기체 파티션 목록(`["swarm.uav-001", ...]`)을 설정한 단일 `Subscriber`로 구독(`DEC-100` 정합).
  - `Gateway`(GCS 1기): `swarm/rx/{r,b}/{c2,vi,ms,mp,p2p}` 토픽에 `Partition("swarm.gcs-01")`로 구독, 발행은 `swarm/tx/r/{c2,mp}` + `Partition("swarm.gcs-01")`.

### 4.2 프로세스당 단일 `DomainParticipant` 공유

- 각 프로세스(`Datalink`, `Agent`, `Gateway`, `Logger`)는 `open_bus()` 호출 시점에 **프로세스당 정확히 1개의 `DomainParticipant`**를 생성한다(같은 프로세스 안에서 기체별 `DomainParticipant` 생성 금지).
- 이유:
  1. `DomainParticipant` 1개마다 RTPS 유니캐스트 포트 쌍과 SPDP/SEDP 디스커버리 스레드가 할당되므로, 100~300기 시나리오에서 기체별 Participant를 만들면 포트 고갈(`MaxAutoParticipantIndex` 초과)과 $O(N^2)$ 디스커버리 폭증이 발생한다.
  2. 단일 `DomainParticipant` 아래 엔티티/파티션별 `Publisher`/`Subscriber`를 공유하면 300기(`K=6` Agent)에서도 전체 Participant 수는 `Datalink(1) + Agent(6) + Gateway(1) + Logger(1) = 9`개로 고정되어 `MaxAutoParticipantIndex=64` 안에 여유롭게 수용된다.
- 프로세스 식별: `Policy.Userdata`에 프로세스 참여자 ID(예: `datalink-0`, `agent-0`, `gateway-0`) 또는 시스템 UUID 바이트를 실어 진단·그래프 추적에 활용한다.

### 4.3 QoS 프로파일 (공개 OMG DDS 1.4 기준 초안)

공개 OMG DDS 1.4 QoS 정책에 기반해 3종 기본 프로파일을 정의한다. 향후 공식 A-GRA L1 문서 입수 시 코드 재작성 없이 교체할 수 있도록 **외부 QoS 프로파일 설정(YAML/XML) 오버라이드**를 지원한다.

| 프로파일 | 적용 대상 | `Reliability` | `Durability` | `History` | `ResourceLimits` / 비고 |
|---|---|---|---|---|---|
| `L1_RELIABLE` (`r`) | 명령·요청·상태 전이 (`c2`, `mp`, `ms` 명령/활동, `vi` capability/status, **및 `lockstep` 모드의 전 L1 채널**) | `RELIABLE` (`max_blocking_time = 1 s`) | `VOLATILE` | `KEEP_LAST(100)` (`lockstep`: `KEEP_ALL` + 상한 4096) | `DEC-043` 무손실·순서 보장 대응 |
| `L1_BEST_EFFORT` (`b`) | `realtime`/`freerun` 모드의 주기 보고 (`NavigationReport`, `PeerStatus`, `TrackShare` 등) | `BEST_EFFORT` | `VOLATILE` | `KEEP_LAST(10)` | 지터·역압 최소화 |
| `L1_TRANSIENT` (선택) | 초기 능력·정적 메타 (`FlightCapability`, `StoreLoadout` 등 늦은 합류 복구 필요 시) | `RELIABLE` (`1 s`) | `TRANSIENT_LOCAL` | `KEEP_LAST(1)` | `Liveliness(AUTOMATIC, 3 s)` 병행 가능 |

- **`lockstep` 강제 규칙**: `lockstep` 실행 중에는 `DEC-044` 개수 장벽(`sent_count`)이 단 1건의 샘플 유실도 허용하지 않으므로, 모든 L1 토픽을 `L1_RELIABLE` 경로로 고정한다.

### 4.4 IDL / Protobuf 경계 (병행 와이어 형식: 결정 3-B, `DEC-142`)

`DEC-142`(결정 3-B)에 따라 Phase 1부터 `--dds-format <swarm|cal>` 옵션으로 두 와이어 형식을 병행 지원한다(`bus/idl/swarm_dds.idl`).

- **`--dds-format swarm` (기본값) — 경량 `SwarmEnvelope` CDR 래핑 (계약 무변경)**:
  ```idl
  module swarm_dds {
    @final
    struct SwarmEnvelope {
      string key;               // 원본 계약 키 (예: "swarm/uav-001/rx/c2/TaskCommand")
      string encoding;          // 예: "application/protobuf;swarm.v1.LinkEnvelope"
      sequence<octet> payload;  // 직렬화된 Protobuf LinkEnvelope 바이트열
    };
  };
  ```
  - 기존 `proto/swarm/v1/*.proto`, `Datalink`, `Agent`, `Gateway`의 직렬화·변환기·XSD 검증 로직을 수정하지 않고 전송 계층(`DdsBus`)만 교체해 호환성·결정성·성능을 검증한다.
- **`--dds-format cal` — `lacal::CalEnvelope` 병행 호환 (`agra_lacal` 와이어 호환)**:
  ```idl
  module lacal {
    @final
    struct CalEnvelope {
      string message_name;
      string cal_topic;
      string src_system;
      string src_service;
      string server_id;
      octet encoding;           // 1: OMS JSON (agra_lacal 호환), 2: Protobuf
      sequence<octet> payload;
    };
  };
  ```
  - `cal/<cal_topic>/<message_name>` 키: [backend_dds.py](../../third_party/agra_lacal/server/backend_dds.py)와 동일한 가역 이스케이프(`_`→`__`, `-`→`_h`, `.`→`/`)로 토픽 `cal/{r|b}/{escaped}`·기본 파티션(`""`)·`encoding=1`(OMS JSON)을 사용해 `agra_lacal` DDS 백엔드와 직접 와이어 호환된다.
  - `swarm/<entity>/<dir>/<iface>/<msg>` 키: `cal_topic="swarm.<dir>.<iface>"`, `message_name=<msg>`, `src_system=<entity>`, `src_service=<원본 key>`, `server_id=<encoding 문자열>`(`encoding=2` Protobuf, JSON 시 `encoding=1`)과 `Partition("<prefix>.<entity>")`를 적용한다.
- **Phase 3 확장**: 향후 공식 A-GRA UCI IDL(XSD→IDL 매핑)이 공개·입수되면 `Gateway` 외측 어댑터에서 Protobuf ⇄ UCI CDR 타입 변환을 추가하며, 시뮬레이터 내부 `LinkEnvelope` 계약은 오염시키지 않는다.

### 4.5 Python GIL 회피 `WaitSet` 스레드 모델

`cyclonedds` Python 바인딩은 ctypes를 통해 `libddsc`를 호출한다. DDS `Listener` 콜백을 Python 함수로 등록하면 Cyclone 내부 수신 스레드가 내부 락을 잡은 채 Python GIL을 대기하고, 동시에 다른 Python 스레드가 GIL을 잡은 채 `DataWriter.write()`에서 Cyclone 내부 락을 대기하며 **교착(deadlock)**이 발생한다([backend_dds.py](../../third_party/agra_lacal/server/backend_dds.py) 주석 확인).

따라서 Python `DdsBus`는 **DDS Listener를 전면 금지**하고 다음 단일 수신 스레드 모델을 사용한다:

1. **단일 수신 스레드 (`dds-rx-worker`)**: `WaitSet` 하나에 모든 활성 `DataReader`의 `ReadCondition(SampleState.NotRead)`과 종료/구독 변경 통지용 `GuardCondition`을 부착한다.
2. **GIL 해제 대기**: `waitset.wait(duration(milliseconds=100))`은 C 호출 중 Python GIL을 해제하므로 메인 루프 및 `DataWriter.write()`와 교착하지 않는다.
3. **배치 회수 및 순차 전달**: 깨어난 뒤 각 `DataReader`에서 `take(N)`으로 샘플을 회수해 `Sample(key, payload, encoding)`으로 변환하고 등록된 콜백을 단일 스레드에서 순서대로 호출한다. 이 구조는 `DEC-083`의 `subscribe(..., ordered=True)`(단일 스레드 도착 순차 호출) 의미와 자연스럽게 일치한다.
4. **동적 구독·정상 종료**: `subscribe()` / `Subscription.close()` / `Bus.close()` 시 `GuardCondition.set(True)`로 `WaitSet`을 즉시 깨우고, `close()`는 수신 스레드 `join(timeout=2.0)` 후 `DataReader`/`DataWriter`/`Topic`/`DomainParticipant` 순으로 명시 해제한다.

### 4.6 `open_bus` 백엔드 선택 및 폴백 규칙

| 설정 경로 | 기본값 | 동작 규칙 |
|---|---|---|
| `--bus <zenoh\|memory>` | `zenoh` (`zenoh` 미설치 시 C++ `memory`, Gateway CLI는 `IMP-GW-018`에 따라 종료 코드 1) | 기존 시뮬레이션 내부 버스 선택 100% 하위 호환 유지 |
| `--l1-bus <zenoh\|dds\|memory>` (신규 초안) | 미지정 시 `--bus`와 동일 (`zenoh` 단일 세션 공유) | `dds` 지정 시 L1 경계(`swarm/*/tx/**`, `swarm/*/rx/**`)만 별도 `DdsBus`로 열고, 그 외 키는 `--bus` 유지 |
| 명시적 `dds` 미지원 시 폴백 금지 | **Silent fallback 금지** | `SWARM_BUS_WITH_DDS=OFF` 빌드(C++) 또는 `cyclonedds` 미설치 환경(Python)에서 `--l1-bus dds` / `--bus dds`를 명시 요청하면 조용히 Zenoh/memory로 폴백하지 않고 **명확한 오류 메시지와 설치·빌드 안내를 출력한 뒤 실패 종료** (`IMP-GW-018` 정책 일관성) |
| 환경 변수·설정 오버라이드 | `--dds-domain <0..232>` (기본 `0`), `--dds-config <xml>` (`CYCLONEDDS_URI`), `--dds-peer <ip>`, `--dds-format <swarm\|cal>` (기본 `swarm`), `--dds-reliable-all` | `--no-multicast` 지정 시 자동으로 `AllowMulticast=false` + `ParticipantIndex=auto` + `MaxAutoParticipantIndex=64` + `Peers` XML 생성 |

---

## 5. `open_bus` C++/Python 확장 사양 (`SWARM_BUS_WITH_DDS`, `DEC-142`)

> Phase 1 구현(`IMP-API-031`, `TC-API-016`)에 반영된 C++/Python 인터페이스 사양이다.

### 5.1 CMake 및 의존성 통합 (`DEC-022` 준수)

- 루트 `CMakeLists.txt` 옵션 추가:
  ```cmake
  option(SWARM_BUS_WITH_DDS "Enable optional Eclipse Cyclone DDS backend for A-GRA MA L1 (DEC-142)" OFF)
  if(SWARM_BUS_WITH_DDS)
    enable_language(C)
  endif()
  ```
- `bus/CMakeLists.txt`는 `DEC-022`(툴체인 무관 `find_package` 전용)를 준수한다:
  ```cmake
  if(SWARM_BUS_WITH_DDS)
    find_package(CycloneDDS CONFIG REQUIRED)
    idlc_generate(TARGET swarm_dds_idl_gen FILES "${CMAKE_CURRENT_SOURCE_DIR}/idl/swarm_dds.idl" DEFAULT_EXTENSIBILITY final)
    add_library(swarm_dds_idl STATIC "${CMAKE_CURRENT_BINARY_DIR}/swarm_dds.c")
    add_dependencies(swarm_dds_idl swarm_dds_idl_gen_generate)
    target_include_directories(swarm_dds_idl PUBLIC "${CMAKE_CURRENT_BINARY_DIR}")
    target_link_libraries(swarm_dds_idl PUBLIC CycloneDDS::ddsc)
    target_sources(swarm_bus PRIVATE src/dds_bus.cpp)
    target_link_libraries(swarm_bus PRIVATE swarm_dds_idl PUBLIC CycloneDDS::ddsc)
    target_compile_definitions(swarm_bus PRIVATE SWARM_BUS_WITH_DDS=1)
  endif()
  ```
- 3툴체인 조달 경로:
  - `msvc-*` (Windows vcpkg): `vcpkg.json`에 선택 feature `"dds": { "dependencies": ["cyclonedds"] }` 추가(기본 설치 부담 0).
  - `linux-*` (기준: Ubuntu 26.04 LTS `cyclonedds-dev 0.10.5`, 24.04 LTS `0.10.4` 호환 유지): `apt install cyclonedds-dev cyclonedds-tools` 후 `find_package(CycloneDDS)` 자동 인식.
  - `mingw-*` (MSYS2 UCRT64): `SWARM_BUS_WITH_DDS=OFF` 기본 유지, 필요 시 소스 빌드 + `-DCMAKE_PREFIX_PATH` 주입.

### 5.2 C++ `BusConfig` 및 `open_bus` 확장 ([open_bus.hpp](../../bus/include/swarm/bus/open_bus.hpp))

```cpp
struct BusConfig {
  std::string backend;               // "zenoh" | "dds" | "memory"
  std::string zenoh_config_file;
  std::string zenoh_mode;
  std::vector<std::string> connect;
  std::vector<std::string> listen;
  bool multicast_scouting = true;

  // Phase 1 (DEC-142, SWARM_BUS_WITH_DDS)
  int dds_domain = 0;                          // --dds-domain <0..232>
  std::string dds_config_file;                 // --dds-config <xml> (CYCLONEDDS_URI)
  std::vector<std::string> dds_peers;          // --dds-peer <ip> (유니캐스트)
  std::string dds_partition_prefix = "swarm";  // 파티션 접두어
  std::string dds_wire_format = "swarm";       // --dds-format <swarm|cal>
  bool dds_reliable_all = false;               // --dds-reliable-all (lockstep 강제)
};

bool dds_available();  // SWARM_BUS_WITH_DDS=1이면 true, 아니면 false
```

- `DdsBus` (`bus/src/dds_bus.cpp`):
  - `put(key, payload, encoding)`: 와이어 형식(`swarm` / `cal`)에 따라 키 파싱 → `(topic, partition, qos_cls)` 매핑 → 캐시된 `(Publisher[partition], DataWriter[topic])`로 `dds_write()`.
  - `subscribe(keyexpr, cb)`: 키 표현식 → 대상 토픽 집합 + `Partition` 패턴으로 `DataReader` 생성 후 내부 `WaitSet` 스레드에 `ReadCondition` 부착.
  - `serve()` / `get()`: DDS 백엔드에서는 지원하지 않음을 명시(`std::logic_error("dds backend does not support queryable; use zenoh for sim/ctrl/**")`), `SimCore`·`Gateway`의 조회는 §3.2에 따라 Zenoh 제어 평면에서만 수행.

### 5.3 Python `BusConfig` 및 `DdsBus` 확장 ([bus.py](../../api/python/src/swarm_api/bus.py))

- `api/python/pyproject.toml`: `[project.optional-dependencies]`에 `dds = ["cyclonedds>=0.10.5,<0.11"]` 추가 (`uv pip install -e "api/python[dds]"`로 선택 설치, 루트 `dev` 그룹에는 미포함; C++ Cyclone DDS `0.10.x`와 XTypes `TypeInfo` 와이어 호환을 위해 `<0.11` 상한 유지).
- `api/python/src/swarm_api/bus.py` & `dds_bus.py`:
  - `BusConfig`에 C++과 동일한 `dds_domain: int = 0`, `dds_config_file: str = ""`, `dds_peers: Sequence[str] = ()`, `dds_partition_prefix: str = "swarm"`, `dds_wire_format: str = "swarm"`, `dds_reliable_all: bool = False` 추가.
  - `dds_available() -> bool`: `import cyclonedds` 가용 여부 반환.
  - `DdsBus`: §4.5의 단일 `WaitSet` + `GuardCondition` 수신 스레드 구현(`SwarmEnvelope`·`CalEnvelope` 병행), `serve()`/`get()` 호출 시 `NotImplementedError` 발생.
  - 듀얼 버스 헬퍼 `open_l1_bus(sim_bus, l1_config)`: `l1_config`가 `None`이거나 `backend`가 비어 있으면 `sim_bus`를 그대로 반환(세션 중복 생성 없음), `backend`가 지정되면 별도 `open_bus(l1_config)` 반환.

---

## 6. Phase 1~3 도입 로드맵 및 사용자 승인 체크리스트

### 6.1 단계별 로드맵

| 단계 | 목표 및 산출물 | 검증 게이트 | 예상 영향 범위 |
|---|---|---|---|
| **Phase 1: 전송 백엔드 PoC 및 `open_bus` 확장 (완료, `82b3852`)** | `SWARM_BUS_WITH_DDS=OFF` 기본으로 `bus/src/dds_bus.cpp`, `api/python/.../dds_bus.py`, `bus/idl/swarm_dds.idl` 구현 | C++↔Python 양방향 DDS pub/sub·파티션 필터·`ordered` 순차성·`GuardCondition` 종료 무교착 단위 시험 (`TC-API-016`), `agra_lacal` `CalEnvelope` 호환, 기존 `SWARM_BUS_WITH_DDS=OFF` 회귀 100% | `bus/`, `api/python/`, `CMakeLists.txt`, `vcpkg.json` (선택 feature) |
| **Phase 2: 듀얼 버스 실스택 연동 (완료, `TC-QA-242`)** | `Datalink`(`IMP-LNK-034`), `Agent`(`IMP-AGT-083`), `Gateway`(`IMP-GW-059`), `Logger`(`IMP-LOG-015`)에 `--l1-bus dds` 연결 (`sim/**`·`truth/**`는 Zenoh 유지) | Ubuntu 26.04 LTS(`cyclonedds 0.10.5`) 실스택: `lockstep` 비트 결정성 100% 일치(`final_frame=150`, `tx=72`, `rx=103`), Gateway+LA-CAL 왕복 및 6.0a XSD 통과, 100기 3-DoF **9.99×RT** (≥ 5×RT)·50기 6-DoF **6.84×RT** (≥ 1×RT), `SWARM_BUS_WITH_DDS=OFF` 전수 회귀 통과 | `bus/`, `api/python/`, `datalink/`, `agent/`, `gateway/`, `logger/`, `qa/` |
| **Phase 3: 외부 DDS·표준 정렬 (조건부)** | 공식 A-GRA L1 준수 문서·시험 도구 입수 후 공식 토픽·QoS 프로파일·UCI IDL 정렬 및 `Gateway` 외부 DDS 어댑터 연결 | 공식 L1 적합성 도구 실행 및 `DEC-099` 재판정 | `gateway/`, `docs/10_architecture/44_standards_conformance.md`, `COMPLIANCE.md` |

### 6.2 Phase 1 착수 전 사용자 승인 체크리스트 (`OPN-097` → `DEC-142` 확정 완료)

사용자 승인(**`1-A, 2-A, 3-B, 4-A, 5-A`**)으로 `DEC-142`가 확정되었으며, `OPN-097`은 종결되었다.

- [x] **결정 1 (`1-A`, `DEC-002` 부분 완화)**: 시뮬레이션 내부 버스(`truth/**`, `sim/**`, `onboard/**`, `onboard_batch/**`, `link/**`)는 Zenoh를 유지하고, A-GRA MA L1 경계(`swarm/<id>/{tx,rx}/**`)에 한해 선택적 Cyclone DDS 백엔드를 허용한다(`DEC-142`).
- [x] **결정 2 (`2-A`, 빌드·의존성 경계)**: `SWARM_BUS_WITH_DDS=OFF` 기본값 + `vcpkg.json` 선택 feature(`dds`) + `api/python` `uv --extra dds` + GitHub Actions Linux `apt` 선택 잡(`dds-linux`)으로 격리한다.
- [x] **결정 3 (`3-B`, Phase 1 페이로드 형식)**: Phase 1부터 `SwarmEnvelope`(CDR+Protobuf)과 `lacal::CalEnvelope`(OMS JSON / `agra_lacal` 와이어 호환)을 `--dds-format <swarm|cal>`으로 병행 지원한다.
- [x] **결정 4 (`4-A`, `lockstep` 정책 및 성능 기준)**: DDS L1 백엔드에서 `lockstep` 전 채널 `RELIABLE` + `KEEP_ALL`(4096) 강제와 `DEC-044` 개수 장벽을 유지하고, Phase 2 수용 기준(100기 3-DoF `waypoint` ≥ 5×RT, 50기 6-DoF ≥ 1×RT, lockstep 결정성 100%)을 적용한다.
- [x] **결정 5 (`5-A`, 표준 적합성 표기 범위)**: 공식 A-GRA L1 준수 문서·도구 입수 전까지 `DEC-093`/`DEC-099`에 따라 [COMPLIANCE.md](../../COMPLIANCE.md) 및 [45_standards_report.md](45_standards_report.md)의 L1 전면 준수 미주장 원칙을 유지하고 "선택적 DDS 전송 백엔드 지원"으로만 표기한다.

### 6.3 Phase 2 실스택 검증 수치 요약 (Ubuntu 26.04.1 LTS, `cyclonedds 0.10.5`, `TC-QA-242`)

| 검증 항목 | 조건 | 실측 결과 | 기준 / 판정 |
|---|---|---|---|
| Lockstep 비트 결정성 | 6기 3-DoF `waypoint`, 50 Hz lockstep, 150프레임, `--l1-bus zenoh` vs `--l1-bus dds --dds-reliable-all` (`Core+Datalink+Agent+Logger`) | 최종 `TruthFrame` 직렬화 바이트(`1,127 B`) 및 MCAP `swarm/*/{tx,rx}/**` 41개 키(`tx=72`, `rx=103`) 건수·순서·페이로드 **100% 일치** | 100% 일치 (**통과**) |
| Gateway + LA-CAL 풀스택 왕복 | `Core+Datalink+Agent+Gateway+agra_lacal` (`--l1-bus dds`, `external_c2` `MA_TaskCommand` 송신) | `MA_TaskStatus(matched)=2`, `MA_PositionReport=10`, 공개 A-GRA 6.0a XSD 검증 통과 | 왕복·XSD (**통과**) |
| 100기 3-DoF `waypoint` 성능 | 50 Hz lockstep `--rate 0`, `K=4` Agent, `--l1-bus dds --dds-reliable-all`, 500프레임 | **9.99×RT** (`2.00 ms/frame`, 2차 반복 **9.28×RT** / `2.15 ms/frame`), 생존 `100/100`, NaN `0` | ≥ 5.0×RT (**통과**) |
| 50기 6-DoF 성능 | `aerosonde` `dof6_pid`/`dof6_3loop` 50:50, 50 Hz lockstep `--rate 0`, `K=4` Agent, `--l1-bus dds --dds-reliable-all`, 400프레임 | **6.84×RT** (`2.92 ms/frame`, 2차 반복 **6.60×RT** / `3.03 ms/frame`), 생존 `50/50`, NaN `0` | ≥ 1.0×RT (**통과**) |

> 상세 검증 기록 및 Windows `SWARM_BUS_WITH_DDS=OFF` 전수 회귀 결과는 [21_qa_report.md](../40_reports/21_qa_report.md) §55 참조. 본 결과는 `DEC-093`/`DEC-099`에 따라 "A-GRA MA L1 경계용 선택적 Cyclone DDS 전송 백엔드 지원"의 달성 증빙이며, 공식 A-GRA L1 준수 시험 도구를 통한 전면 준수 주장과는 구분된다.

### 6.4 Windows `msvc-release-dds` 실빌드 및 Win↔Linux 크로스 OS 검증 (`IMP-API-033`, `TC-QA-243`)

| 검증 항목 | 환경 / 조건 | 실측 결과 | 판정 |
|---|---|---|---|
| Windows C++20 DDS 빌드 | `msvc-release-dds` (`vcpkg` `dds` feature, `cyclonedds 0.10.5`, `SWARM_BUS_WITH_DDS=ON`) | `ctest` **101/101 passed** | **통과** |
| Windows 격리 Python DDS | `build/win-dds-venv` (`cyclonedds==0.10.5`, 기본 `.venv` 무오염) | `test_open_bus.py`+`test_dds_bus.py` **20/20 passed**, C++↔Python 2-프로세스 교차 인터롭 **3/3 PASS** | **통과** |
| **시나리오 A (Win→WSL2)** | Win(`172.19.144.1`, `Core+Datalink DDS`) ↔ WSL2 `Ubuntu-26.04`(`172.19.148.254`, `Agent+Gateway DDS+agra_lacal`), 50 Hz lockstep 1.0×RT | `last_frame=1,500`, `NaN=0`, 생존 `2/2`, 외부 `MA_TaskCommand` 왕복 **`matched_status=1`**, **`pos_reports=6`**, 공개 6.0a XSD **`xsd_validated=4`** | **통과** |
| **시나리오 B (WSL2→Win)** | WSL2 `Ubuntu-26.04`(`172.19.148.254`, `Linux Core+Datalink DDS`) ↔ Win(`172.19.144.1`, `Agent DDS`), 50 Hz lockstep `--rate 0` | `frames=400`, `wall=10.19 s`, `dds_nav=32`, `dds_move_states=[1, 3, 4]`, `uav-001` 북진 `37.50000→37.50138 deg`, `NaN=0`, 생존 `2/2` | **통과** |
| Windows 기본(`DDS=OFF`) 회귀 | `msvc-release` `ctest`, 기본 `.venv` `api/python/tests`, `qa/conformance/tests` | `ctest` **101/101**, `api/python` **56 passed / 4 skipped**, `conformance` **140/140** | **통과** |

> 상세 검증 기록은 [21_qa_report.md](../40_reports/21_qa_report.md) §57 및 Windows DDS 빌드·방화벽 안내([61_portable_setup.md](61_portable_setup.md) §4.4) 참조.

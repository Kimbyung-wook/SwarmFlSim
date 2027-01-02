# P4 분산 실행·브리지 v2·트래픽 집약 상세 설계서 (`OPN-033`, `OPN-034`)

- **작성일**: 2026-12-26 (현행화: 2026-12-30)
- **기준 계약**: `0.30.0` (`wp0-contracts`, 회귀 기준 태그 `baseline-v0.29.0`)
- **진행 상태**: **`DEC-143` 확정 · P4-A/B/C 구현 + 단일 호스트 Release 300기 `1.74×RT` + Docker 4컨테이너 300기 `1.71×RT` 달성 · 실물 4대 PC 멀티호스트 실측 대기**
- **관련 요구·결정·미결**: `REQ-PRF-002`, `REQ-NET-001`, `REQ-UI-005`, `OPN-033`, `OPN-034`, `DEC-002`, `DEC-026`, `DEC-027`, `DEC-044`, `DEC-093`, `DEC-099`, `DEC-132`, `DEC-136`, `DEC-142`, `DEC-143`
- **보안·비과장 원칙**: 공개(Distribution A) 표준 및 저장소 실측 근거만 사용한다. 선택적 Cyclone DDS L1 백엔드는 "DDS-Ready(선택적 Cyclone DDS 전송 백엔드 지원)" 범위로만 기술하며 공식 A-GRA L1 전면 준수를 주장하지 않는다(`DEC-093`, `DEC-099`, `DEC-142`).

---

## 1. 배경 및 목표

### 1.1 현행 기준 (계약 `0.29.0`)

| 축 | 현행 달성 수준 | 근거 |
|---|---|---|
| 단일 PC 규모·성능 | 3-DoF 100기 `waypoint` `lockstep` 10.57×RT, 100기 `flocking` `peer_broadcast_hz <= 1.0 Hz` + 1 Hz `SystemStatus`/`GcsHeartbeat` 50프레임 분산 | `DEC-087`, `DEC-136`, [21_qa_report.md](../40_reports/21_qa_report.md) |
| 이종 OS 분산 실행 | Windows ↔ WSL2(Linux) 2노드 양방향 분산 E2E 검증 완료 (Zenoh TCP 및 `--l1-bus dds` Cyclone DDS UDP RTPS 유니캐스트) | `TC-QA-240` ([test_net_wsl_distributed.py](../../qa/test_net_wsl_distributed.py)), `TC-QA-243` ([test_dds_cross_os.py](../../qa/test_dds_cross_os.py)) |
| 브리지 프로토콜 | v1 바이너리 프레임(매 프레임 UTF-8 키·인코딩 반복 전송, `frame.py` / `ui/shared/src/bridgeFrame.ts`) | `DEC-027`, `IMP-UI-020`, `IMP-UI-101` |
| 트래픽 관측 | `Datalink`가 수신자별 `LinkOutcome` 전수 발행, `ui/monitor/` 타임라인 최대 40레인 (`maxLanes = 40`) | `IMP-LNK-008`, `ui/monitor/src/model/timeline.ts` |

### 1.2 P4 목표 및 설계 범위

- **목표 (`REQ-PRF-002`, [00_proposal.md](../00_core/00_proposal.md) §13)**: 4대 PC(또는 4개 컨테이너/호스트 노드)에 프로세스를 분산 배치해 **300기 시나리오를 `lockstep` ≥ 1.0×RT(권장 2.0×RT 이상)로 안정 실행**하고, 브라우저 GCS UI·Traffic Monitor가 대역폭·렌더링 포화 없이 관측·통제할 수 있게 한다.
- **설계 범위**:
  1. 4노드 분산 300대 배치 아키텍처, Zenoh + 선택적 `--l1-bus dds` 토폴로지, 분산 런처 CLI(`scripts/run_distributed.py`), 대역폭·배리어 예산.
  2. 브리지 바이너리 프로토콜 v2 (`OPN-033`): `sub_id` 기반 4 B 헤더 + 하위 호환 협상.
  3. 수백 대 트래픽 집약 스키마 (`OPN-034`): `link/stats/aggregate` (`LinkStatsAggregate`) 및 `ui/monitor/` 300기 대응 뷰.

---

## 2. 4노드 분산 300대 아키텍처

### 2.1 노드 역할 배치표

| 노드 | 호스팅 프로세스 | 핵심 부하 특성 | Zenoh 역할 | L1 DDS (`--l1-bus dds` 선택 시) |
|---|---|---|---|---|
| **Node 1** (코어·기록) | `swarm_core`, `swarm_logger`, `zenohd`(라우터) | 300기 물리 적분(`RK45`/`RK4`) + EO/IR·WEZ 판정 + MCAP 순차 디스크 쓰기 | Router (`listen tcp/0.0.0.0:7447`) | `Logger` 1 Participant (구독 전용) |
| **Node 2** (링크·관측·UI) | `swarm_datalink`, `swarm-bridge`, `ui`(`:5173`), `ui/monitor`(`:5174`) | RF 링크·재밍 계산, `link/stats/aggregate` 집계, 브라우저 WS 팬아웃 | Peer (`connect tcp/<N1>:7447`) | `Datalink` 1 Participant (`swarm/tx/**` ↔ `swarm/rx/**`) |
| **Node 3** (자율 샤드 1) | `swarm-agent` × 3 (`uav-001..150`, 프로세스당 50기), `swarm_gateway`(선택) | Python MA/FA 스텝, 기체별 L1 포트, 외부 UCI 변환 | Peer (`connect tcp/<N1>:7447`) | `Agent` 3 + `Gateway` 1 = 4 Participants |
| **Node 4** (자율 샤드 2) | `swarm-agent` × 3 (`uav-151..300`, 프로세스당 50기), `agra_lacal`(선택) | Python MA/FA 스텝, 외부 OMS/LA-CAL 서버 | Peer (`connect tcp/<N1>:7447`) | `Agent` 3 Participants |

- **Agent 샤딩 근거**: Python GIL 제약을 회피하기 위해 300기를 6개 `swarm-agent` 프로세스(노드당 3개 × 50기, `--entities uav-001..uav-050` 형태)로 분할한다.
- **DDS Participant 여유 확인 (`DEC-142`, [60_dds_l1_design.md](60_dds_l1_design.md) §4.2)**: 프로세스당 단일 `DomainParticipant` 규칙에 따라 전체 Participant 수는 `Logger(1) + Datalink(1) + Agent(6) + Gateway(1) = 9`개이며, Cyclone DDS `MaxAutoParticipantIndex=64` 대비 충분한 여유(14% 사용)를 가진다.

### 2.2 Zenoh + 선택적 Cyclone DDS 유니캐스트 피어 토폴로지

```mermaid
flowchart LR
    subgraph N1["Node 1 (Core · Logger · Router)"]
        ZR["zenohd Router<br/>TCP :7447"]
        CORE["swarm_core<br/>(300기 물리·lockstep)"]
        LOG["swarm_logger<br/>(MCAP 기록)"]
        CORE <--> ZR
        LOG <--> ZR
    end

    subgraph N2["Node 2 (Datalink · Bridge · UI)"]
        DL["swarm_datalink<br/>(RF 링크 · 집계)"]
        BRG["swarm-bridge<br/>(WS v2 :8765)"]
        UI["GCS UI (:5173)<br/>Monitor (:5174)"]
        BRG <-->|WS| UI
    end

    subgraph N3["Node 3 (Agent 샤드 1 · Gateway)"]
        AG1["swarm-agent ×3<br/>(uav-001..150)"]
        GW["swarm_gateway<br/>(선택)"]
    end

    subgraph N4["Node 4 (Agent 샤드 2 · LA-CAL)"]
        AG2["swarm-agent ×3<br/>(uav-151..300)"]
        CAL["agra_lacal<br/>(WS :8770, 선택)"]
    end

    ZR <==>|"Zenoh TCP :7447<br/>(sim/**, truth/**, onboard_batch/**, link/**)"| DL
    ZR <==>|"Zenoh TCP :7447"| BRG
    ZR <==>|"Zenoh TCP :7447"| AG1
    ZR <==>|"Zenoh TCP :7447"| AG2
    ZR <==>|"Zenoh TCP :7447"| GW

    DL <-.->|"선택 --l1-bus dds<br/>UDP RTPS 유니캐스트 (swarm/*/tx,rx/**)"| AG1
    DL <-.->|"선택 --l1-bus dds<br/>UDP RTPS 유니캐스트"| AG2
    DL <-.->|"선택 --l1-bus dds"| GW
    LOG <-.->|"선택 --l1-bus dds (구독)"| DL
    GW <-->|"OWP WS :8770"| CAL
```

- **Zenoh 토폴로지**: 멀티캐스트 스카우팅(`--no-multicast`)을 끄고 Node 1의 `zenohd` 라우터(`tcp/<N1>:7447`)를 허브로 하는 성형(Star) 연결을 사용한다. Node 2~4 프로세스는 모두 `--connect tcp/<N1>:7447` 단일 설정으로 연결된다.
- **선택적 Cyclone DDS 토폴로지**: `--l1-bus dds` 사용 시 `AllowMulticast=false`, `ParticipantIndex=auto`, `MaxAutoParticipantIndex=64`와 4개 노드 IP를 `<Peers>`에 나열한 `CYCLONEDDS_URI` XML을 자동 생성한다([test_dds_cross_os.py](../../qa/test_dds_cross_os.py) `_make_dds_xml` 패턴 확장).

### 2.3 방화벽 포트 표

| 프로토콜 / 포트 | 방향 | 용도 | 비고 |
|---|---|---|---|
| **TCP `7447`** | Node 2·3·4 → Node 1 | Zenoh 내부 버스 (`sim/**`, `truth/**`, `onboard_batch/**`, `link/**`, 기본 L1) | `zenohd` 기본 포트, `--no-multicast` |
| **UDP `7400`–`7550`** | Node 1·2·3·4 양방향 | Cyclone DDS RTPS 유니캐스트(선택 `--l1-bus dds`, Domain 0 기준) | `7400 + 250*D + {0, 1, 10+2*idx, 11+2*idx}` (`idx < 64`) |
| **TCP `8765`** | 브라우저 → Node 2 | `swarm-bridge` WebSocket (`/bus`) | v1 / v2 협상 |
| **TCP `5173`, `5174`** | 브라우저 → Node 2 | GCS UI (`5173`), Traffic Monitor (`5174`) 정적/개발 서버 | 프로덕션은 `vite build` 정적 서빙 권장 |
| **TCP `8770`** | Node 3 → Node 4 | `swarm_gateway` → `agra_lacal` OWP WebSocket (선택) | WP9 연동 시에만 개방 |

### 2.4 분산 배치 런처 초안 (`scripts/run_distributed.py`)

단일 PC용 [run_p0_demo.py](../../scripts/run_p0_demo.py)와 달리 다중 호스트에서는 노드별 매니페스트(YAML/JSON)를 읽어 해당 노드의 프로세스만 기동하거나 SSH/Docker Compose로 원격 기동하는 런처를 둔다.

```bash
# 매니페스트 검증 및 노드별 DDS XML·실행 명령 생성 (dry-run)
uv run python scripts/run_distributed.py plan --manifest cluster_4node.yaml

# 현재 호스트가 담당하는 노드 역할만 기동 (각 노드에서 실행)
uv run python scripts/run_distributed.py up --manifest cluster_4node.yaml --node node3

# 사전 연결 점검 (Zenoh TCP 7447 도달, 시계 오프셋 NTP 체크, DDS 포트 확인)
uv run python scripts/run_distributed.py doctor --manifest cluster_4node.yaml
```

- **매니페스트 필수 항목**: `scenario`, `run_mode`(`lockstep`/`realtime`), `l1_bus`(`zenoh`/`dds`), `dds_domain`, `nodes.{node1..node4}.{ip, processes, entity_range}`, `router_endpoint`.
- **시계 오프셋 주의**: `lockstep` 진행과 결정성은 시뮬레이션 시각(`sim_time_us`)과 `FrameDone.sent_count`(`DEC-044`)에 의존하므로 호스트 벽시계 오차의 영향을 받지 않는다. 다만 `realtime` 모드 페이스 조절, 로그 타임스탬프 대조, `Monitor`의 `linkLagUs` 표시 정확도를 위해 **4개 노드 간 NTP/Chrony 동기화(오차 ≤ 5 ms)**를 `doctor` 명령에서 사전 점검한다.

### 2.5 `lockstep` 300기 배리어 예산 및 네트워크 대역폭 추산

50 Hz(`dt = 20 ms`, 1×RT 기준 프레임당 예산 `20.0 ms`), 300기, 6개 `Agent` 샤드(프로세스당 50기), `DEC-136`(1 Hz `SystemStatus`·`GcsHeartbeat` 50프레임 분산, `peer_broadcast_hz <= 1.0 Hz`) 적용 기준:

| 채널 | 메시지 크기(추정) | 빈도 (300기) | 대역폭 | 비고 |
|---|---|---|---|---|
| `onboard_batch/NavigationBatch` | ~18 KB (60 B × 300) | 50 Hz × 2(샤드 노드 2개) | ~14.4 Mbps | Node 1 → Node 3·4 |
| `onboard_batch/ControlBatch/<part>` | ~2.5 KB (50 B × 50) | 50 Hz × 6 참여자 | ~6.0 Mbps | Node 3·4 → Node 1 |
| `truth/state` (`TruthFrame`) | ~22 KB (72 B × 300) | 50 Hz (브리지 10–20 Hz 다운샘플) | ~8.8 Mbps | Node 1 → Node 2·Logger |
| `swarm/*/tx,rx/p2p/PeerStatus` | ~110 B (`LinkEnvelope`) | 1 Hz × 300 (송신) + 링크 전달 | ~2.6 Mbps (송신) + ~40–80 Mbps (수신, 링크 반경 의존) | **가시/사거리 내 평균 20~40이웃 기준 ~6–12 Mbps** |
| `sim/clock/{tick,done/*}` | ~40 B | 50 Hz × 8 참여자 | < 0.2 Mbps | `Z_CONGESTION_CONTROL_BLOCK` |
| `link/outcome/**` (Raw, 미집약 시) | ~132 B (v1 프레임 기준) | 최대 89,700건/s (전수 브로드캐스트) | **최대 ~94.7 Mbps** | **병목 원인 → §4 집약으로 ~0.2 Mbps 축소** |

- **프레임 시간 예산 (1×RT = 20 ms)**:
  - Core 적분·센서·판정(300기 3-DoF): ~3.5–5.0 ms (6-DoF는 C++ 병렬 적분 또는 샤딩 검토 대상)
  - LAN 왕복 지연(1 Gbps 이더넷, 2홉): ~0.6–1.2 ms
  - Agent 샤드 병렬 실행(프로세스당 50기, 6개 동시): ~4.0–6.0 ms
  - Datalink 300기 판정 + 배리어 동기화: ~2.0–3.5 ms
  - **합계 예상**: 약 **10–16 ms/프레임 (1.25–2.0×RT)** — 1 Gbps LAN 환경에서 Raw `link/outcome/**`만 브리지로 흘리지 않으면 네트워크 대역폭(실효 30–45 Mbps)은 충분한 여유를 확보한다.

---

## 3. 브리지 바이너리 프로토콜 v2 (`OPN-033`)

### 3.1 현행 v1 프레임 구조 실측 (`frame.py` · `bridgeFrame.ts`)

현행 v1([frame.py](../../bridge/src/swarm_bridge/frame.py), [bridgeFrame.ts](../../ui/shared/src/bridgeFrame.ts))은 매 바이너리 프레임마다 UTF-8 키 문자열과 인코딩 문자열을 반복 전송한다.

```text
v1 프레임 (Little-Endian):
+---------------+----------------+---------------+--------------------+-------------+
| key_len (2B)  | key (UTF-8)    | enc_len (2B)  | encoding (UTF-8)   | payload     |
+---------------+----------------+---------------+--------------------+-------------+
  예: key = "swarm/uav-001/rx/p2p/PeerStatus" (31 B)
      enc = "application/protobuf;swarm.v1.LinkEnvelope" (42 B)
      → 헤더 합계 = 2 + 31 + 2 + 42 = 77 B (고정 오버헤드 4 B + 문자열 73 B)
```

또한 클라이언트가 겹치는 와일드카드 구독(`sub #1: swarm/gcs-01/rx/**`, `sub #2: swarm/gcs-01/rx/c2/**`)을 동시에 열면 어느 구독에서 온 프레임인지 구분할 수 없어 중복 수신·중복 디코딩이 발생한다(`OPN-033`).

### 3.2 제안 v2 바이너리 프레임 구조

서버는 `sub` 요청 수락 시 텍스트 응답 `{"op": "sub_ack", "id": <client_sub_id>, "sub_id": <u16>, "key": "...", "encoding": "..."}`로 16-bit `sub_id`(`1..65535`)를 할당한다(`sub_id = 0`은 비구독/발행 예약).

```text
v2 프레임 (Big-Endian, 기본 4 B 고정 헤더):
+-----------+----------------+-----------+-----------------------------------+
| ver=2 (1B)| sub_id (2B BE) | flags (1B)| [선택 확장] + payload             |
+-----------+----------------+-----------+-----------------------------------+
```

#### `flags` (1 byte, 8 bit) 정의

| 비트 | 마스크 | 이름 | 의미 |
|---|---|---|---|
| bit 0 | `0x01` | `HAS_KEY` | 와일드카드 구독 폴백용: 페이로드 앞에 `[klen(2B BE)][key][elen(2B BE)][encoding]` 부착 |
| bit 1 | `0x02` | `HAS_TOPIC_ID` | 와일드카드 구독 인턴 모드: 페이로드 앞에 `[topic_id(2B BE)]` 부착(최초 1회 `{"op":"topic_def","topic_id":N,"key":"...","encoding":"..."}` 텍스트 프레임으로 등록) |
| bit 2 | `0x04` | `COMPRESSED` | `payload`가 `deflate-raw`(또는 `zstd`) 압축됨 (대형 `TruthFrame`·`LinkStatsAggregate` 선택 적용) |
| bit 3 | `0x08` | `DROPPED_BEFORE` | 이 프레임 직전 브리지 송신 큐 포화로 1건 이상 드롭 발생 알림(클라이언트 경고 배지용) |
| bit 4 | `0x10` | `AGGREGATED` | 집계 메시지(`LinkStatsAggregate` 등) 표시 |
| bit 5–7 | `0xE0` | `RESERVED` | 0 고정 (향후 확장 예약) |

- **단일 고정 키 구독** (`truth/state`, `sim/clock/status`, `link/stats/aggregate`): `flags = 0x00` → 헤더 **정확히 4 B** (`ver(1) + sub_id(2) + flags(1)`).
- **와일드카드 구독** (`swarm/gcs-01/rx/**`, `link/outcome/**`): `flags = 0x02` (`HAS_TOPIC_ID`) → 헤더 **6 B** (`4 B + topic_id(2B BE)`). 세션 내 `(key, encoding)` 조합이 최초 등장할 때만 서버가 `topic_def` JSON 1건을 선행 전송하고, 클라이언트 `@swarm/shared` 코덱이 `Map<number, {key, encoding}>` 테이블에서 O(1) 조회한다.
- **클라이언트 → 서버 발행**: 발생 빈도가 낮으므로 `ver=2, sub_id=0, flags=0x01(HAS_KEY)` 형식으로 기존과 동일하게 키·인코딩을 명시해 RBAC 검사(`IMP-BRG-001`) 경로를 그대로 유지한다.

### 3.3 하위 호환 협상 (`v1` ↔ `v2`)

1. **요청**: 클라이언트는 접속 URL 쿼리 `?proto=2` 또는 첫 핸드셰이크 `{"op": "hello", "protocol": 2, ...}`로 v2 지원을 선언한다(`hello.protocol`이 쿼리보다 우선).
2. **응답**: 서버는 협상된 버전을 `{"op": "welcome", "protocol": 2, "contract": "0.29.0", ...}`로 회신한다.
3. **기본값 유지**: `protocol`을 생략하거나 `1`을 요청하는 기존 클라이언트(`ui/`, `ui/monitor/` 구버전, 외부 스크립트)에는 `welcome.protocol = 1`과 v1 프레임을 그대로 송신해 **100% 하위 호환**을 유지한다.
4. **지원 외 버전**: `protocol > 2` 요청 시 서버는 최대 지원 버전 `2`로 다운협상(또는 `protocol < 1` 시 `bad_request` 오류 반환)한다.

### 3.4 300기 × 50 Hz 기준 오버헤드·대역폭 절감 정량 계산

| 스트림 유형 | 표본 크기 (페이로드) | v1 헤더 | v2 헤더 | 헤더 절감률 | 프레임 총크기 절감률 | 300기 기준 대역폭 (v1 → v2) |
|---|---|---|---|---|---|---|
| `truth/state` (20 Hz 다운샘플) | 22,000 B | 54 B | **4 B** | 92.6% | 0.2% | 3.53 → 3.52 Mbps |
| `swarm/gcs-01/rx/vi/NavigationReport` (300기 × 10 Hz) | 95 B | 85 B | **6 B** (`topic_id`) | **92.9%** | **43.9%** | 4.32 → 2.42 Mbps |
| `swarm/gcs-01/rx/vi/SystemStatus` (300기 × 1 Hz) | 60 B | 81 B | **6 B** (`topic_id`) | **92.6%** | **53.2%** | 0.34 → 0.16 Mbps |
| `link/outcome/<src>` (필터 1,000건/s 기준) | 65 B | 65 B | **6 B** (`topic_id`) | **90.8%** | **45.4%** | 1.04 → 0.57 Mbps |
| `link/stats/aggregate` (1 Hz 집약) | 18,000 B | 66 B | **4 B** | **93.9%** | 0.3% | 0.14 → 0.14 Mbps |

- 소형 텔레메트리·링크 메시지(`NavigationReport`, `SystemStatus`, `LinkOutcome`, `PeerStatus`)에서 **헤더 오버헤드 90.8~93.9% 절감**, **총 프레임 대역폭 43.9~53.2% 절감**, UTF-8 `TextDecoder` 호출 제거에 따른 브라우저 메인 스레드 GC 부담 대폭 축소.

---

## 4. 수백 대 트래픽 집약 스키마 (`OPN-034`)

### 4.1 Datalink 주기 집계 메시지 초안 (`link/stats/aggregate`)

300기 `flocking` 1 Hz 환경에서 수신자별 `LinkOutcome` 전수 스트림은 초당 최대 ~90,000건에 도달해 WebSocket 브리지와 브라우저 `Traffic Monitor`를 포화시킨다. 이를 해소하기 위해 `swarm_datalink`가 **1 Hz 시뮬레이션 시각 창(window)**마다 집계 통계를 계산해 `link/stats/aggregate` 키로 발행한다.

- **버스 키**: `link/stats/aggregate` (`api/python/src/swarm_api/keys.py`, `api/cpp/include/swarm/api/keys.hpp`에 상수 추가, `MAPPING_CLASS_SIM`)
- **호환성**: `proto/swarm/v1/link.proto`에 신규 메시지만 추가(기존 `LinkOutcome`·`LinkState` 필드 무변경, 향후 계약 `0.30.0` 반영 시 하위 호환). Raw `link/outcome/**` 발행은 `--outcome-mode <all|aggregate|both>`(기본: 기체 수 ≤ 50이면 `both`, > 50이면 `aggregate` 권장)로 제어한다.

#### `proto/swarm/v1/link.proto` 확장 후보

```protobuf
// 1 Hz 창 엔티티별 송수신·손실 집계 (OPN-034, 계약 0.30.0 후보)
message EntityLinkStats {
  string entity_id = 1;
  uint32 tx_packets = 2;              // 창 내 송신 패킷 수
  uint32 delivered_outcomes = 3;      // 수신자별 전달 성공 수
  uint32 dropped_outcomes = 4;        // 수신자별 손실 합계
  uint64 tx_bytes = 5;                // 송신 페이로드 바이트 합
  map<uint32, uint32> drop_by_reason = 6; // DropReason enum 값 -> 건수
  float latency_p50_ms = 7;           // 전달 지연 중앙값 (ms)
  float latency_p95_ms = 8;           // 전달 지연 95백분위 (ms)
  uint32 queue_depth_max = 9;         // 창 내 송신 큐 최대 길이
}

// 문제 링크 쌍(손실률 > 임계치 또는 상위 Top-K) 요약
message PairLinkStats {
  string src = 1;
  string dst = 2;
  uint32 delivered = 3;
  uint32 dropped = 4;
  DropReason top_drop_reason = 5;
  float latency_p95_ms = 6;
  float snr_db_avg = 7;
}

// 키: link/stats/aggregate (1 Hz 발행, MAPPING_CLASS_SIM)
message LinkStatsAggregate {
  option (mapping) = MAPPING_CLASS_SIM;

  Header header = 1;                  // sim_time_us = 창 종료 시각
  uint64 window_us = 2;               // 집계 창 길이 (기본 1,000,000 us)
  uint32 total_tx_packets = 3;
  uint32 total_delivered = 4;
  uint32 total_dropped = 5;
  map<uint32, uint32> total_drop_by_reason = 6;
  float global_latency_p50_ms = 7;
  float global_latency_p95_ms = 8;
  repeated EntityLinkStats entities = 9;   // 전체 활성 엔티티 (300기 기준 ~14 KB)
  repeated PairLinkStats hot_pairs = 10;   // 손실률 > 5% 또는 지연 상위 Top-K (기본 K=64)
}
```

- **대역폭 비교 (300기 `flocking` 1 Hz)**: Raw `link/outcome/**` (~94.7 Mbps) → `link/stats/aggregate` 1 Hz (~18–25 KB/s ≈ **0.2 Mbps**, **99.8% 절감**).

### 4.2 브리지 다운샘플 및 필터 정책

- **기본 Monitor 구독 전환**: 50기 초과 시나리오에서는 `ui/monitor/`가 `link/outcome/**` 전체 구독 대신 `link/stats/aggregate`(1 Hz)를 기본 구독하고, 사용자가 특정 기체(최대 10대)를 선택해 상세 분석할 때만 `link/outcome/<entity_id>`를 온디맨드 구독한다.
- **브리지 보호장치**: `swarm-bridge`는 v2 `DROPPED_BEFORE`(`0x08`) 플래그를 통해 송신 큐(`queue_limit = 4096`) 드롭 발생 시 브라우저에 즉시 통지하며, 클라이언트는 경고 배지와 함께 집계 모드 전환 버튼을 제시한다.

### 4.3 `ui/monitor/` 40레인 초과 타임라인 대응 설계

현행 `ui/monitor/src/model/timeline.ts`의 `laneOrder(..., maxLanes = 40)` 고정 상한은 300기 환경에서 260기를 가린다. 다음 4가지 뷰 모드를 단계적으로 도입한다:

1. **자동 요약 모드 (Aggregate Overview, `> 40기` 기본)**: `LinkStatsAggregate`를 직접 소비해 전역 KPI(총 전달/손실률, `p50`/`p95` 지연, 사유별 누적 막대)와 **300기 엔티티 히트맵**(손실률·지연 색상 격자, 클릭 시 해당 기체 상세 드릴다운)을 렌더링한다.
2. **문제 링크 우선 정렬 (Hot-First Sorting)**: `hot_pairs` 및 `dropped_outcomes > 0` 엔티티를 최상단 40레인에 자동 배치하고, 고정(pinned) 엔티티는 항상 선두 유지.
3. **그룹/패키지 접기 (Group Rollup)**: `GroupAssignment` 패키지 또는 접두어(`alpha-*`, `bravo-*`) 단위로 레인을 1줄 요약 행으로 접고 펼 수 있게 한다.
4. **페이지네이션 + 가상 스크롤**: 전체 300기 목록은 페이지(40레인/페이지) 또는 가상 스크롤로 탐색하며, 선택된 페이지/기체에 대해서만 온디맨드 `link/outcome/<id>` 구독을 연결해 브라우저 메모리 상한(타임라인 20,000건)을 그대로 유지한다.

---

## 5. 단계별 구현·검증 계획 및 의사결정 체크리스트

### 5.1 단계별 구현·검증 계획

| 단계 | 범위 | 주요 산출물 | 검증 기준 (신규 TC 후보) |
|---|---|---|---|
| **Phase P4-A**<br/>(브리지 v2 코덱) | `bridge/`, `ui/shared/`, `ui/`, `ui/monitor/` | **완료 (`3bb3faf`)** — v2 바이너리 프레이머(`ver=2`, `sub_id`, `flags`, `topic_id` 인턴), `hello.protocol` 협상, v1 하위 호환 (`IMP-API-036`, `IMP-BRG-003`, `IMP-UI-105`, `IMP-MON-032`) | `TC-API-020`, `TC-BRG-013`, `TC-UI-102`, `TC-MON-032` **통과** |
| **Phase P4-B**<br/>(트래픽 집약) | `proto/link.proto`(계약 `0.30.0`), `api/`, `datalink/`, `ui/monitor/` | **완료** — `LinkStatsAggregate` 계약(`IMP-API-036`), `Datalink` 1 Hz 집계기(`--outcome-mode both\|aggregate\|auto`, Top-64 문제 쌍·`drop_by_reason`·`p50`/`p95`·온디맨드 드릴다운, `IMP-LNK-035`), `Monitor` 300기 히트맵·문제 링크 정렬·온디맨드 드릴다운(`IMP-MON-033`) | `TC-LNK-043`(`ctest` 102/102), `TC-MON-033` **통과** |
| **Phase P4-C**<br/>(4노드 300기 실증) | `scripts/run_distributed.py`, `scenario/`, `docker-compose.yml`, `qa/` | **단일 호스트 `1.74×RT` + Docker 4컨테이너 `1.71×RT` 달성 / 실물 4대 PC 실측 대기** — 분산 런처(`plan`/`doctor`/`up`)·`scenario/cluster_4node.example.json`·Docker `distributed-4node` 프로필(`IMP-QA-245`). ① 단일 호스트 `msvc-release` 300기(`qa/test_p4_scale.py`): **`1.74×RT`**(`11.48 ms/frame`, `p95 = 18.39 ms`), 300/300 생존, `NaN=0`, Raw `link/outcome/**=0`, `link/stats/aggregate=3`, 결정성 `0.00e+00 deg`, `welcome.protocol=2`, `FLAG_AGGREGATED=2/2`, `DROPPED_BEFORE=0`. ② **Docker 4컨테이너 `distributed-4node` 300기**(`qa/test_p4_docker4node.py`, `swarmflsim:ubuntu26.04` Linux `ctest` 104/104 5.71 s, `dist-node1..4` 4컨테이너·Agent 6프로세스): **`1.71×RT`**(`11.67 ms/frame`, `p95 = 15.91 ms`, `≥ 1.0×RT` 달성), 300/300 생존, `NaN=0`, Raw `link/outcome/**=0`, `link/stats/aggregate=3`(`tx=2,400`, `deliv=3,257`), `welcome.protocol=2`, `FLAG_AGGREGATED=3/3`, `DROPPED_BEFORE=0`. **한계**: 실물 4대 PC 멀티호스트 분산 300기 실측은 미수행 | `TC-QA-245a`, `TC-QA-245`, `TC-QA-246` **통과** (`msvc-release` `1.74×RT` · Docker 4컨테이너 `1.71×RT`) |

### 5.2 착수 전 사용자 의사결정 체크리스트 (`DEC-143` 확정 완료)

아래 4건의 설계 선택은 사용자 승인으로 **전부 A안 확정(`DEC-143`)**되었다:

- [x] **1. 브리지 v2 기본 활성화 시점** → **A안 확정 (`DEC-143`, `3bb3faf` 반영)**: `ui/`·`ui/monitor/`는 기본 `?proto=2` 협상을 요청하고, 서버는 미지정 구클라이언트에 v1을 100% 하위 호환 유지.
- [x] **2. 집계 발행 주기 및 Raw `LinkOutcome` 기본 정책 (`OPN-034`)** → **A안 확정 (`DEC-143`)**: `link/stats/aggregate` 기본 `1 Hz`, `Datalink` `--outcome-mode auto`(≤ 50기 `both`, > 50기 `aggregate` + 온디맨드 드릴다운).
- [x] **3. `SimCore`와 `Datalink` 노드 배치** → **A안 확정 (`DEC-143`)**: Node 1(`Core`+`Logger`+`zenohd`)과 Node 2(`Datalink`+`Bridge`+`UI`) 분리 배치.
- [x] **4. 300기 검증 환경 기준 (`REQ-PRF-002`)** → **A안 확정 (`DEC-143`)**: 1차로 Docker 4컨테이너 + Win↔WSL2 이종 호스트에서 `TC-QA-245`~`246` 자동 회귀를 통과하고, 실물 4대 PC 확보 시 동일 매니페스트로 최종 수용 측정.

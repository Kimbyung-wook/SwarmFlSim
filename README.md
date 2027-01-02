# SwarmFlSim — GRA 표준을 준수/준용하는 군집 무인항공기 시뮬레이터

> 군집·편대 자율 알고리즘과 다기체 협동 운용을 설계·검증하는 연구용 시뮬레이터 (계약 버전 `0.32.0`, `2027-01-01` 기준)

SwarmFlSim은 **공중 기체 자율(MA/FA) ↔ 불완전 데이터링크·공용 버스 ↔ 지상 통제국(GCS)·외부 표준 C2**로 이어지는 다기체 운용 전 과정을 결정론적으로 모사합니다. 연구자는 시뮬레이터 내부 상태(`truth/**`)와 격리된 A-GRA L1 포트 경계 위에서 Python 플러그인으로 군집·편대·협동교전 알고리즘을 교체·시험할 수 있습니다.

---

## 1. 한눈에 보는 핵심 역량 (`0.32.0` 기준)

| 영역 | 주요 기능 |
|---|---|
| **비행 동역학·시간 엔진 (WP1·WP2)** | `2/3/5/6-DoF` 완결 체계 — 2-DoF(유니사이클), 3-DoF(질점 협조선회), **12상태 Wind-Quaternion 5-DoF 다기종**(`f16` 장세아 2012 · `fa18` Radius/High-AOA · `f15` Energy/Vertical · `red_degraded`, 수직 360° 루프 무특이점, `DEC-144`), **6-DoF Aerosonde 강체 동역학**(공력·추진·ISA 대기·트림·구동기 지연, `DEC-126`·`133`), **P8 외부 물리 수용**(`DYNAMICS_KIND_EXTERNAL`, `ExternalState`, 200 ms Stale 감시, `DEC-145`), 선택적 `energy_frac` 실소모(`--fuel-burn-rate`)·가우시안 `nav_noise` CLI, 한반도 DEM(Copernicus GLO-90), 고정 프레임(50–100 Hz) + RK45/RK4, `realtime` / 시드 고정 `lockstep` / `free-run` |
| **자율 알고리즘·강화학습 (WP3)** | 내장 MA **20종+** (`hold`, `waypoint`, `formation`, `flocking`/`flocking_basic`, `approval_demo`, `bt_mission`, `fpv_terminal`, `coop_strike`, `cbba_strike`, `hybrid_flocking`, `olfati_flocking`, `acs_flocking`, **`bfm_rule`**, **`bfm_rl`** — 순수 NumPy 추론 PPO·TRPO·SAC·**2:2/4:4 CTDE MAPPO** `.npz` 동봉, 5대 ACM 편대 교전 패턴 분류, **`bvr_aam_doctrine`**, **`fpv_swarm_doctrine`** + 예제 3종), CBBA 분산 경매·ORCA/APF/CBF 충돌회피·VFG 유도, 경량 BT·계층형 계획기, Raft 리더 재선출, COP 융합·자동 재지정, 양방향 자율 재계획(`PlanModificationRequest`, `DEC-130`), 내장 FA(`dof6_pid`/`dof6_3loop`, **`dof5_f16`** 4기종 자동 정합 + Hard Deck/저속 RTA, **`px4_sitl`/`ardupilot_sitl`** MAVLink v2 UDP, `DEC-145`) |
| **탑재장비·무장 (WP8)** | EO/IR 카메라 탐지(FOV·거리·LOS), 재밍 구역, 동적 교전영역(`MA_WEZ`), 유도 무장(**AAM 단거리·중거리 `aam_bvr` / AGM / 모기 발사 독립 FPV**, `DEC-138`) 발사·ISA 항력·잔여비행시간(`TTI`)·근접신관 판정 및 **M61A1 20mm 기관포(`gun_20mm`, 511발, `DEC-144`)** |
| **데이터링크·공용 버스·분산 (WP4·WP0)** | 모든 공중↔지상 C2 및 기체 간 P2P 메시지가 `Datalink Emulator` 경유(거리·SNR·LOS, 지연·지터·버스트 손실·대역폭 큐, 재밍 구역, 링크 상실 정책 3종, **1 Hz 집계 `--outcome-mode auto` / `LinkStatsAggregate`**, 선택적 **멀티홉 P2P 중계 `--multihop-max-hops`**). 기본 Zenoh 버스 외 **A-GRA MA L1 선택적 Cyclone DDS 전송 백엔드 지원 (DDS-Ready, `DEC-142`, Win↔WSL2 크로스 OS 검증)**. **P4 300기 실증**: 단일 호스트 Release **`1.74×RT`** + Docker 4컨테이너 **`1.71×RT`**(300/300 생존, `NaN=0`, 브리지 v2 무드롭; 실물 4대 PC 멀티호스트 실측 미수행) |
| **지상국 3D UI · 관측 · 기록 (WP5~WP7)** | **CesiumJS 2D/3D GCS UI**(RTS식 선택·명령, 4종 RBAC(`DEC-020`), **GUI 시나리오 편집기**(5-DoF 다기종·`bfm_rule`/`bfm_rl` MAPPO·`gun_20mm` 원클릭 WVR 데모 프리셋·지도 드래그·`LoadScenario` 라이브 적용/역불러오기), 절차적 3D 항공기 모델, 레이스트랙 앵커 드래그, 다각형 교전 기준, 짐벌/미사일 시점, WEZ·TTI), **WebSocket 브리지 프로토콜 v2**(4 B 헤더·v1 폴백·`get` 프록시, `DEC-143`), **`@swarm/shared`(`ui/shared/`, `OPN-032`)**, **Traffic Monitor**(300기 히트맵·그룹 접기·온디맨드 드릴다운), **MCAP 전 채널 기록(LZ4/ZSTD 압축 `--compression`)·결정론적/시간축 Seek 재생(`--start-s`/`--end-s`)** |
| **외부 표준 연동·적합성 (WP9)** | **A-GRA Gateway**를 통해 GCS 수신 상태를 공개 A-GRA 6.0a XSD 검증 후 UCI 2.5 메시지로 OMS 2.5(LA-CAL)에 발행하고 외부 C2/MP 명령(`MA_Task`/`MA_TaskPlan`/`MA_MissionPlan`, 양방향 `MA_PlanModificationRequest`/`Status`, `MA_OperatorRole`/`MA_Authorization` RBAC, `MA_CommErrorReport`)을 송수신. **표준 적합성 Run #24**(`0.31.0` 기준) C1~C6 전수 통과(C1 `구현·시험됨 39`, **`부분: 0`**, C4 MA 경계 위반 `0`) |

> **참고**: 상세 구현 범위와 로드맵 달성 근거(P0·P1·P2·P3·P5·P6 완료, P4 단일 호스트 `1.74×RT`·Docker 4컨테이너 `1.71×RT` 달성 / 실물 4대 PC 멀티호스트 실측 미수행, P7 공식 A-GRA v6.0 하네스 대기, P8 `DEC-145` 구현·검증 완료 — Mock PX4 SIH 다기체 MAVLink v2 UDP 실스택, `--profile sitl`)는 [프로젝트 개괄 §2·§8](docs/10_architecture/40_overview.md)에서 확인할 수 있습니다.

---

## 2. 항공 도메인 시스템 아키텍처 & 표준 준수/준용 맵

![SwarmFlSim 항공 도메인 아키텍처 및 GRA 표준 맵](docs/img/architecture-aviation-overview.svg)

### 계층별 구성 요소 및 표준 적용 범위 (`DEC-093`)

| 공간 계층 | 구성 요소 | 역할 및 핵심 채널 | 표준 적용 수준 |
|---|---|---|---|
| **상단 · 공중 계층**<br/>(Airborne UAV & Sim) | **MA 임무자율** (`Python`)<br/>**FA 비행자율** (`Python`) | 행동결정·군집·경로·협동교전·WVR BFM/MAPPO(MA), 2/3/5/6-DoF 및 PX4/ArduPilot SITL 어댑터(`px4_sitl`/`ardupilot_sitl`, `DEC-145`) 유도·제어(FA). `C2`/`VI`/`MS`/`MP`/`MD`/`P2P` L1 포트로만 통신하며 `truth/**`·`sim/ctrl/**` 접근 차단 (`DEC-013`) | **A-GRA 6.0a L1 경계 구조 준용**<br/>(기본 Zenoh + 선택적 Cyclone DDS 전송 백엔드 지원(DDS-Ready, `DEC-142`), 공식 L1 전면 준수는 P7 보류) |
| **상단 · 공중 물리 모사**<br/>(Sim Core · WP8) | **Sim Core · Dynamics** (`C++20`)<br/>**Payload & Sensors** (`C++20`) | 2/3/5/6-DoF(다기종 Wind-Quaternion 5-DoF·6-DoF Aerosonde) 적분, 외부 물리 수용(`DYNAMICS_KIND_EXTERNAL`/`ExternalState`, `DEC-145`), `energy_frac`·`nav_noise`, DEM 지형, lockstep 시간엔진, EO/IR·재머·WEZ·AAM/AGM/FPV·`gun_20mm` 판정. `onboard/**`, `truth/**`, `sim/**` 발행 | 시뮬레이터 내부 엔진 (`SIM`) |
| **중간 · 통신/버스 계층**<br/>(RF Datalink & Bus) | **Datalink Emulator** (`C++20`)<br/>**Zenoh / L1 DDS 공용 버스** (`open_bus`)<br/>**Logger & Replay** (`C++20`) | `swarm/**/tx → rx` 링크·재밍·1 Hz 집계·멀티홉 P2P 모의(`DEC-028`/`143`), Protobuf `0.32.0` 공용 버스(Zenoh 기본 + L1 선택적 Cyclone DDS, `DEC-002`/`026`/`142`), MCAP 전 채널 압축 기록·시간축 Seek 재생(`MD`) | **AMS-GRA v14.0 개념 차용**<br/>(공용 버스 추상화 적용성 추적, 준수 미주장) |
| **하단 · 지상국 계층**<br/>(Ground Station) | **GCS / 3D UI · Monitor** (`TS`, `ui/shared/`)<br/>**WebSocket Bridge** (`Python`) | CesiumJS 3D 지도·임무 통제·GUI 시나리오 편집기 및 Traffic Monitor(300기 `LinkStatsAggregate` 집계 뷰). 브리지 프로토콜 v2(v1 하위 호환, `DEC-143`)·4종 역할 RBAC(`DEC-020`)·`get` 조회 프록시(`DEC-109`/`141`), 브라우저는 WebSocket 브리지로만 접속 (`DEC-027`) | 내부 운용 C2 / 관측 계층 (`STD`/`EXT`) |
| **하단 · 외부 C2 경계**<br/>(External Interop) | **A-GRA Gateway** (`Python`)<br/>**외부 C2 / LA-CAL** (`agra_lacal`) | GCS 수신 상태(VI·C2·P2P·MS·MP) ⇄ UCI 2.5 변환, 공개 XSD 검증, 외부 `MA_Task`/`MA_TaskPlan`/`MA_MissionPlan`·`MA_TaskCommand` 3단 작업 흐름, 양방향 `MA_PlanModificationRequest`/`Status`, `MA_OperatorRole`/`MA_Authorization` RBAC, `MA_CommErrorReport` (`DEC-068`/`111`/`130`/`139`~`141`) | **OMS 2.5 (LA-CAL) · UCI 2.5 · 공개 A-GRA 6.0a XSD 준수** |

### 버스 채널 분리 원칙
- `swarm/**`: 기체 간·지상-기체 간 메시지 (반드시 `tx` → `Datalink Emulator` → `rx` 경유)
- `onboard/**`: 동일 기체 내부 신호 (항법 보고, 탐지, 제어 출력, 탑재장비 명령)
- `sim/**`: 시뮬레이션 통제, 시계(`tick`), `lockstep` 장벽, 시나리오 배포
- `truth/**`: 실제 물리 상태·교전 이벤트 (UI·Monitor·Logger·Datalink 구독, **기체 MA 접근 불가**)
- `link/**`: 데이터링크 전달·손실 사유 결과 (Monitor·UI·Logger 구독)

---

## 3. 빠른 시작 (Quick Start)

상세 설치 절차(vcpkg / MSYS2 / Linux / WSL2)는 [타 PC·OS 이식 설치 가이드](docs/10_architecture/61_portable_setup.md), [계약 §7 빌드 환경과 시험](docs/00_core/10_contracts.md#7-빌드-환경과-시험-dec-022), [개발자 매뉴얼 1장](docs/20_manuals/41_dev/01_setup.md)을 참고하세요.

### 0) 로컬 환경 자동 점검 및 설정 (`swarm.env` · `CMakeUserPresets.json`)

새 PC·다른 OS에서는 먼저 대표 경로 자동 탐색 도구로 누락 항목만 입력해 로컬 설정 파일을 생성합니다(`.gitignore` 대상):

```bash
python scripts/env_setup.py check                  # 필수/선택 도구·의존성 10종 점검
python scripts/env_setup.py init --write-presets   # 자동 탐색 → 미발견 항목만 질의 → swarm.env & CMakeUserPresets.json 생성
python scripts/env_setup.py gui                    # tkinter 설정 창 (데스크톱 환경)
```

### 0-1) Docker 원클릭 실행 (Ubuntu 26.04 LTS · Zenoh + Cyclone DDS 포함)
로컬 의존성 설치 없이 컨테이너로 바로 실행·검증하려면 아래 3줄을 사용하세요 (상세·프로필 옵션은 [이식 설치 매뉴얼 §5](docs/10_architecture/61_portable_setup.md#5-docker-패키징-및-원클릭-실행-ubuntu-2604-lts-imp-api-034)).

```bash
docker build -t swarmflsim:ubuntu26.04 .
docker compose up -d                               # 기본 스택 (SWARM_L1_BUS=dds / --profile gateway / --profile ui 지원)
docker compose down -v
```

### 1) C++ 코어·데이터링크·로거 빌드 및 시험
CMake 프리셋은 `msvc-*`(Windows vcpkg), `mingw-*`(MSYS2 UCRT64), `linux-*` 및 로컬 생성 `local-*`를 지원합니다 (`DEC-022`).

```bash
cmake --preset msvc-debug
cmake --build --preset msvc-debug
ctest --preset msvc-debug
```

### 2) Python 워크스페이스(`uv`) 준비 및 Proto 코드 생성

```bash
uv sync
uv run python scripts/gen_proto.py
uv run pytest
```

### 3) 브라우저 UI 의존성 설치 (최초 1회)

```bash
npm --prefix ui install
npm --prefix ui/monitor install
```

### 4) 대표 통합 데모 실행 (기체 20대 + GCS + Traffic Monitor)

```bash
uv run python scripts/run_p0_demo.py live --monitor
```

- 실행기가 `Logger → Datalink → Agent → Bridge → Core → UI · Monitor` 순서로 한 번에 기동합니다.
- 브라우저에서 `http://localhost:5173/?source=bus&gcs=gcs-01&bridge=ws://127.0.0.1:8765/bus` 를 열어 왼쪽 드래그로 기체를 선택하고 지도를 우클릭해 이동 명령을 내려 보세요.
- Traffic Monitor는 `http://localhost:5174/` 에서 확인할 수 있습니다. 종료는 `Ctrl+C`.
- 실행 옵션, MCAP 재생, 자동 점검(`probe`)은 [통합 데모 가이드](docs/40_reports/20_p0_demo.md)와 [사용자 매뉴얼 2장(빠른 시작)](docs/20_manuals/42_user/02_quickstart.md)을 참고하세요.

---

## 4. 저장소 구조 (도메인 중심 · WP 디렉터리 지도)

모노레포는 도메인 중심 최상위 그룹(`interfaces/`, `simulator/`, `mission_autonomy/`, `ui/`, `qa/`, `research/`, `tools/`, `docs/`) 아래 작업 패키지(WP)별 디렉터리로 분리되어 있습니다 (`DEC-021`, `DEC-148`).

| 디렉터리 | WP | 역할 | 주요 진입점 |
|---|---|---|---|
| `interfaces/proto/`, `interfaces/api/`, `simulator/bus/`, `scripts/` | WP0 | Protobuf 스키마(`swarm.v1`), 키 체계, 플러그인 API, `open_bus` 공용 버스, 실행·생성 스크립트 | `scripts/gen_proto.py`, `scripts/run_p0_demo.py` |
| `simulator/core/` | WP1 | 프레임 스케줄러, 엔티티 저장소, `lockstep` 시간 동기, 외부 물리(`ExternalState`) 수용, `energy_frac`·`nav_noise` | `swarm_core` |
| `simulator/dynamics/` | WP2 | 2/3/5/6-DoF 동역학 모델(12상태 Wind-Quaternion 5-DoF 다기종·17상태 쿼터니언 6-DoF 전투기 F-16/F/A-18/F-15·6-DoF Aerosonde), RK45/RK4 적분기, 한반도 DEM 지형 | (`core` 링크) |
| `mission_autonomy/agent/`, `mission_autonomy/algorithms/` | WP3 | 다기체 Agent 런타임, L1 포트, MA 21종+(`bfm_rule`/`bfm_rl` MAPPO·`L1CbfSafetyFilter`·`bvr_aam_doctrine`·`fpv_swarm_doctrine`·`sead_package_doctrine` 포함)·FA(`dof6_*`/`dof5_f16`/`px4_sitl`/`ardupilot_sitl`) | `swarm-agent` |
| `simulator/datalink/` | WP4 | RF 링크·재밍·대역폭 모델, 1 Hz 집계(`LinkStatsAggregate`), 멀티홉 P2P, 전달·손실 사유 태깅 | `swarm_datalink` |
| `interfaces/bridge/`, `ui/`, `ui/shared/` | WP5 | WebSocket 브리지(프로토콜 v2·RBAC·`get` 프록시), CesiumJS 2D/3D GCS UI, `@swarm/shared` 공용 패키지(`OPN-032`) | `swarm-bridge`, `ui` (`:5173`) |
| `ui/monitor/` | WP6 | 실시간·재생 트래픽 분석용 Traffic Monitor(300기 히트맵·드릴다운) | `ui/monitor` (`:5174`) |
| `simulator/scenario/`, `simulator/logger/` | WP7 | 시나리오 JSON Schema 검증·예제, MCAP LZ4/ZSTD 압축 기록·시간축 Seek 재생 | `swarm-scenario`, `swarm_logger` |
| `simulator/payload/` | WP8 | EO/IR 센서·재머·동적 WEZ·유도 무장(AAM 단거리/`aam_bvr` 중거리·AGM/`agm_standoff` 25 km·FPV)·M61A1 20mm(`gun_20mm`) 판정 라이브러리 | (`core` 링크) |
| `interfaces/gateway/`, `third_party/agra_lacal` | WP9 | A-GRA Gateway(UCI 2.5 / XSD 변환) 및 LA-CAL 서브모듈(수정 금지) | `python -m swarm_gateway` |
| `qa/` | QA | 실스택 E2E 하니스, 고장 주입, 결정성·표준 적합성 자동 점검 | `qa/run_qa.py` |
| `mission_autonomy/examples/plugins/` | — | 독립 플러그인 예제 패키지 (MA 3종, FA 1종, `DEC-070`) | — |
| `research/` | — | WVR/BVR/MARL 연구 실험(`experiments/`) 및 사례 연구(`case_study/`) | — |
| `tools/` | — | 공력 해석(MIT AVL, NASA OpenVSP) 및 참고 문헌(`ref/`) | — |
| `docs/` | — | 제안서·계약(`00_core/`), 아키텍처(`10_architecture/`), 매뉴얼(`20_manuals/`), 연구(`30_research/`), 보고서(`40_reports/`) | [docs/10_architecture/40_overview.md](docs/10_architecture/40_overview.md) |

---

## 5. 처음 읽을 문서 길잡이

목적에 따라 아래 순서로 읽으면 빠르게 파악할 수 있습니다. (영문판: [docs/en/README.md](docs/20_manuals/en/README.md))

| 역할 | 추천 읽기 순서 |
|---|---|
| **운용자**<br/>(시나리오·실행·UI·재생) | 1. [프로젝트 개괄](docs/10_architecture/40_overview.md) → 2. [사용자 매뉴얼](docs/20_manuals/42_user/README.md) ([빠른 시작](docs/20_manuals/42_user/02_quickstart.md) · [시나리오](docs/20_manuals/42_user/03_scenario.md) · [UI 조작](docs/20_manuals/42_user/05_ui.md)) → 3. [전장 운용 시나리오(S1~S6)](docs/40_reports/50_operational_scenarios.md) |
| **알고리즘 연구자**<br/>(MA/FA 플러그인·GNC·WVR) | 1. [개발자 매뉴얼 3장(아키텍처)](docs/20_manuals/41_dev/03_architecture.md) → 2. [4장(MA 플러그인)](docs/20_manuals/41_dev/04_ma_plugin.md) & [5장(FA 플러그인)](docs/20_manuals/41_dev/05_fa_plugin.md) → 3. [군집 알고리즘 근거 문헌](docs/30_research/62_swarm_algorithms_lit.md), [6-DoF GNC 설계](docs/10_architecture/53_dof6_gnc_design.md) & [5-DoF F-16 설계](docs/10_architecture/67_dof5_f16_design.md) → 4. [F-16 BFM/WVR 문헌](docs/30_research/68_f16_bfm_wvr_research.md), [DARPA ACE 조사](docs/30_research/69_darpa_ace_research.md), [다기종 BFM 교범 비교](docs/30_research/70_aircraft_bfm_manuals.md), [1:1 WVR GIF 보고서](docs/40_reports/71_wvr_bfm_visual_report.md), [2:2/4:4 MAPPO·5대 ACM 보고서](docs/40_reports/72_multi_wvr_marl_report.md), [다기종 WVR 보고서](docs/40_reports/73_hetero_wvr_report.md), [무장(AAM/AGM·FPV) 교전 교리 설계](docs/30_research/74_weapon_engagement_doctrine_research.md), [12,000회 몬테카를로 통계 검증](docs/40_reports/75_monte_carlo_validation_report.md), [다대다 교전 애니메이션 보고서](docs/40_reports/76_multi_engagement_doctrine_visual_report.md), [TRPO·GRPO·FastSAC 강화학습 비교 조사](docs/30_research/77_rl_algorithms_trpo_grpo_research.md), [국내외 WVR 공중교전 84편 전수 서베이](docs/30_research/78_wvr_air_combat_comprehensive_survey.md), [신규 알고리즘 2D/3D 시각 검토 가이드](docs/40_reports/79_new_algorithms_2d3d_visual_guide.md), [6-DoF 전투기 3기종 설계·검증 보고서](docs/10_architecture/80_dof6_fighter_design.md), [MIT AVL 기반 CCA 3종·SACCON 실풍동 비교 보고서](docs/40_reports/81_cca_avl_modeling_report.md), [NASA OpenVSP/VSPAERO 3자 비교 보고서](docs/40_reports/82_cca_openvsp_vspaero_comparison.md) & [전투기 5기종(F-16/18/15·T-50·KF-21) 공력 교차 검증](docs/40_reports/83_fighter_5aircraft_aero_validation.md) |
| **표준·게이트웨이 개발자**<br/>(A-GRA/UCI/OMS/DDS) | 1. [표준 적용 점검 기준](docs/10_architecture/44_standards_conformance.md) → 2. [표준 적합성 보고서](docs/10_architecture/45_standards_report.md) & [AMS-GRA 적용성](docs/10_architecture/46_amsgra_applicability.md) → 3. [L1 Cyclone DDS 설계](docs/10_architecture/60_dds_l1_design.md), [Gateway 운용 안내](docs/20_manuals/42_user/09_gateway.md) & [WP9 개발 안내](docs/20_manuals/41_dev/08_wp/gateway.md) |
| **코어·플랫폼 개발자**<br/>(WP 기여·계약·UI·QA) | 1. [WP0 계약](docs/00_core/10_contracts.md) & [이식 설치 가이드](docs/10_architecture/61_portable_setup.md) → 2. [제안 계획서](docs/00_core/00_proposal.md) & [등록부](docs/00_core/02_registry.md) → 3. [UI RBAC 설계](docs/10_architecture/63_ui_rbac_design.md), [GUI 시나리오 편집기 설계](docs/10_architecture/64_gui_scenario_editor_design.md), [P4 분산·브리지 v2 설계](docs/10_architecture/65_p4_distributed_design.md) & [P8 SITL 설계](docs/10_architecture/66_p8_sitl_design.md) → 4. [관점별 아키텍처](docs/10_architecture/43_architecture_views.md) & [QA 보고서](docs/40_reports/21_qa_report.md) |

---

## 6. 개발 및 보안 규칙 요약

- **추적성**: 모든 구현은 `REQ` 또는 `DEC`에 연결하고 `IMP-*`·`TC-*` ID를 부여해 [추적 매트릭스](docs/00_core/03_traceability.md)를 갱신합니다 ([ID 규칙](docs/00_core/01_id_convention.md)).
- **계약 변경**: `interfaces/proto/`, `interfaces/api/`, `simulator/bus/`, `docs/00_core/10_contracts.md` 변경은 WP0 절차를 거칩니다.
- **표준 배포 제한 준수**: A-GRA 인터페이스 문서 중 배포 제한(**Distribution D**) 표기 내용은 본 저장소에 옮기지 않습니다. 외부 연동 스키마와 메시지명은 공개(**Distribution A**) XSD만 사용합니다.

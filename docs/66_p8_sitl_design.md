# P8 PX4 / ArduPilot SITL 연동 상세 설계서

- **작성일**: 2026-12-29
- **기준 계약**: `0.30.0` (`wp0-contracts`, `4c3e591`) — 구현 착수 시 `0.31.0` 후보 확장 포함
- **관련 요구·결정·로드맵**: 로드맵 **P8** ([00_proposal.md](00_proposal.md) §13: PX4/ArduPilot SITL 기체 1대 이상 연동), `REQ-GNC-001`, `REQ-DYN-002`, `REQ-NET-001`, `DEC-005`, `DEC-013`, `DEC-022`, `DEC-078`, `DEC-093`, `DEC-099`, `DEC-126`, `DEC-142`
- **보안·비과장 원칙**: 공개(Distribution A) 표준 및 오픈소스 MAVLink v2 / PX4 / ArduPilot 공개 인터페이스만 사용한다. 본 설계는 SITL 연동 설계이며 공식 A-GRA L1 전면 준수를 주장하지 않는다(`DEC-093`, `DEC-099`, `DEC-142`).

---

## 1. 목표 및 경계 (`DEC-013`, 로드맵 P8)

### 1.1 핵심 불변식: MA 무변경 원칙

- **A-GRA L1 VI 경계 유지 (`DEC-013`)**: 기체 상위 자율(`MA`, `algorithms/`)은 대상 기체가 내장 `2/3/6-DoF`인지 외부 PX4/ArduPilot SITL인지 알지 못한다. MA는 기존과 동일하게 `VI` 포트([vi.proto](../proto/swarm/v1/vi.proto))로 `FlightCommand`(`HsaCommand`, `WaypointCommand`, `CurveCommand`)를 발행하고 `FlightCommandStatus`·`NavigationReport`·`FlightCapability`를 수신한다.
- **FA 계층 어댑터화**: 기존 `swarm.fa` 플러그인 인터페이스(`FlightAutonomy`, [fa.py](../agent/src/swarm_agent/fa.py))에 `px4_sitl`(1차 우선) 및 `ardupilot_sitl`(2차 확장) 플러그인을 추가해, `VI(FlightCommand)` ⇄ MAVLink v2 변환을 FA/동역학 경계 아래로 캡슐화한다.

### 1.2 내장 기체와 SITL 기체의 시나리오 혼재 운용

동일 시나리오에서 SITL 기체(예: 1~4대)와 `SimCore` 내장 동역학 기체(예: `dof3`/`dof6` 20~100대)를 함께 운용할 수 있어야 한다.

- **계약 확장 후보 (`0.31.0`)**:
  - `entity.proto` `DynamicsKind`에 `DYNAMICS_KIND_EXTERNAL = 7` 추가.
  - `fa.proto`(또는 `entity.proto`)에 `ExternalState { Header header = 1; KinematicState kinematics = 2; double energy_frac = 3; bool armed = 4; }` (`MAPPING_CLASS_SIM`) 및 키 `onboard/<id>/ExternalState` 추가.
- **`SimCore` 동기화**:
  - `dynamics == EXTERNAL`인 엔티티는 `SimCore`가 자체 적분(`RK45`/`RK4`)을 건너뛰고, 가장 최근 수신한 `onboard/<id>/ExternalState`를 해당 프레임의 `EntityState`로 반영해 `truth/state`에 합류시킨다.
  - 이후 EO/IR 센서 탐지(`WP8`), 재밍·WEZ·무장 판정, `Datalink Emulator`(`WP4`), CesiumJS 3D UI·Traffic Monitor(`WP5`/`WP6`), MCAP 기록(`WP7`), A-GRA Gateway(`WP9`)는 내장 기체와 **100% 동일한 경로**로 동작한다.

---

## 2. 시스템 아키텍처 (모드 A vs 모드 B 비교)

### 2.1 두 가지 연동 모드 구조

```mermaid
flowchart LR
    subgraph AGENT["swarm-agent (MA 무변경, DEC-013)"]
        MA["MA 플러그인<br/>(waypoint · formation · cbba_strike 등)"]
        FA["SitlFlightAutonomy<br/>(px4_sitl / ardupilot_sitl)"]
        MA <-->|"L1 VI: FlightCommand /<br/>FlightCommandStatus / NavigationReport"| FA
    end

    subgraph MODE_A["모드 A: 외부 물리 수용 (P8 1차 권장)"]
        PX4A["PX4 / ArduPilot SITL<br/>(SIH · Gazebo · jMAVSim 자체 물리)"]
    end

    subgraph MODE_B["모드 B: HIL/Lockstep 물리 연동 (2차 확장)"]
        PX4B["PX4 SITL<br/>(TCP Lockstep :4560+i)"]
        CORE6["SimCore 6-DoF<br/>(Aerosonde 물리·DEM·바람)"]
    end

    CORE["SimCore<br/>(truth/state · WP8 · Datalink 연동)"]

    FA <-->|"MAVLink v2 UDP :14540+i<br/>(OFFBOARD/MISSION ↔ Telemetry)"| PX4A
    FA -->|"onboard/<id>/ExternalState"| CORE

    FA <-->|"MAVLink v2 (제어 명령)"| PX4B
    CORE6 <-->|"HIL_SENSOR / HIL_GPS ↔<br/>HIL_ACTUATOR_CONTROLS"| PX4B
```

### 2.2 모드 A vs 모드 B 비교

| 비교 항목 | 모드 A (외부 물리 수용) | 모드 B (HIL/Lockstep 물리 연동) |
|---|---|---|
| **물리 적분 주체** | PX4 SITL(SIH / Gazebo / jMAVSim) 또는 ArduPilot SITL | `SimCore` 6-DoF (`dof6` Aerosonde, `DEC-126`) |
| **기체 제어·추정** | PX4/ArduPilot 실제 펌웨어(EKF2 + 고정익/멀티로터 제어기 + 페일세이프) | PX4 실제 펌웨어 (`HIL_SENSOR` 입력 → `HIL_ACTUATOR_CONTROLS` 출력) |
| **`SimCore` 변경 범위** | 최소 (`DYNAMICS_KIND_EXTERNAL` + `onboard/<id>/ExternalState` 수용) | 중~대 (가상 IMU/Baro/GPS/Airspeed 센서 모델 + TCP Lockstep 장벽 연동) |
| **시간 모드** | `realtime` (1×RT) 즉시 지원, 비결정적 | `lockstep` 연동 가능(PX4 TCP `4560+i` ↔ `sim/clock/tick`) |
| **한반도 DEM·바람 일치** | SITL 측 별도 지형/바람 설정 필요 | `SimCore` DEM·바람·ISA 대기 자동 일치 |
| **ArduPilot 확장성** | 높음 (동일 MAVLink v2 OFFBOARD/MISSION 경로) | 낮음 (ArduPilot JSON/FDM 별도 프로토콜 필요) |
| **구현 위험·난이도** | **낮음** (표준 MAVLink v2 텔레메트리·명령만 사용) | **높음** (EKF2 센서 공분산·시간 지연 튜닝 및 이중 장벽 교착 위험) |

### 2.3 권장안 및 근거

- **권장 전략**: **1차(P8-A/B)로 모드 A(외부 물리 수용, PX4 SIH 우선)**를 구현하고, **2차(P8-C 선택)로 모드 B(HIL/Lockstep)**를 확장한다.
- **근거**:
  1. PX4 **SIH(Simulator-In-Hardware)** 모드는 Gazebo/GPU 없이 헤드리스 Linux/WSL2/Docker 컨테이너에서 경량으로 고정익(`plane`)·멀티로터(`quadx`)를 1×RT 실행할 수 있어 자동화 회귀 시험(`TC-SITL-*`)에 최적이다.
  2. 모드 A는 `SimCore` 물리 엔진을 건드리지 않고 `ExternalState` 주입만으로 기존 WP4~WP9 전 스택과 혼재 운용을 달성하며, ArduPilot SITL로도 동일 어댑터 구조를 재사용할 수 있다.
  3. 1차에서 VI⇄MAVLink 매핑과 좌표 정합이 검증된 뒤, 6-DoF DEM·바람 일치와 `lockstep` 재현이 요구될 때 모드 B를 안전하게 추가할 수 있다.

---

## 3. `VI(FlightCommand)` ↔ MAVLink v2 매핑 및 좌표계 정합

### 3.1 메시지 매핑 표

| 방향 | SwarmFlSim VI ([vi.proto](../proto/swarm/v1/vi.proto)) | MAVLink v2 메시지 / 명령 | 변환·운용 규칙 |
|---|---|---|---|
| **MA → SITL** | `HsaCommand` (`heading_deg`, `speed_mps`, `altitude_m`) | `SET_POSITION_TARGET_LOCAL_NED` (`OFFBOARD`, 멀티로터) / `MAV_CMD_DO_REPOSITION` + `MAV_CMD_DO_CHANGE_SPEED` (고정익) | `alt_m <= 0`이면 현재 고도 유지([fa.py](../agent/src/swarm_agent/fa.py) 규약). 미지정 필드는 직전 유지값 채움. `OFFBOARD` 유지 위해 10 Hz 하트비트 재송신 |
| **MA → SITL** | `WaypointCommand` (`waypoints[]`, `loop`) | `MISSION_COUNT` → `MISSION_ITEM_INT` (`MAV_FRAME_GLOBAL_INT`, `MAV_CMD_NAV_WAYPOINT`, `param2=acceptance_radius_m`) + `MAV_CMD_DO_JUMP`(`loop=true`) | `MISSION_ACK(ACCEPTED)` 수신 후 `MAV_CMD_MISSION_START` 전환. 단일 경유점 갱신 시 `DO_REPOSITION` 경량 경로 허용 |
| **MA → SITL** | `CurveCommand.orbit` (`OrbitCurve`) | `MAV_CMD_DO_ORBIT` (`param1 = ±radius_m`, `param2 = speed_mps`, `x/y/z = center`) | `TURN_DIRECTION_CW` → `+radius_m`, `CCW` → `-radius_m`. ArduPilot 고정익은 `MAV_CMD_NAV_LOITER_UNLIM` 매핑 |
| **MA → SITL** | `CurveCommand.racetrack` (`RacetrackCurve`) | `MISSION_ITEM_INT` 루프 분해 (또는 `OFFBOARD` 유도점 추종) | MAVLink 표준에 레이스트랙 단일 명령이 없으므로 기존 `swarm_api.racetrack` 기하로 2개 직선+2개 반원 경유점 시퀀스를 자동 생성(MA 무변경) |
| **SITL → MA** | `FlightCommandStatus` (`ACCEPTED`/`EXECUTING`/`COMPLETED`/`REJECTED`/`CANCELLED`) | `COMMAND_ACK`, `MISSION_ACK`, `MISSION_ITEM_REACHED` | `MAV_RESULT_ACCEPTED`→`ACCEPTED`→`EXECUTING`, `DENIED`/`UNSUPPORTED`/`FAILED`→`REJECTED`, 마지막 경유점 도달(`loop=false`)→`COMPLETED`, 새 명령 선점→기존 `CANCELLED("superseded")` |
| **SITL → MA/Core** | `NavigationReport` & `ExternalState` (`KinematicState`) | `GLOBAL_POSITION_INT` + `ATTITUDE_QUATERNION` + `LOCAL_POSITION_NED` + `HIGHRES_IMU` | 50 Hz 스트림 요청(`MAV_CMD_SET_MESSAGE_INTERVAL`). 위치·속도는 `GLOBAL_POSITION_INT`, 자세·각속도는 `ATTITUDE_QUATERNION`, 가속도는 `HIGHRES_IMU`(NED 변환) 결합 |
| **SITL → MA/Core** | `SystemStatus` (`health`, `energy_frac`, `subsystems`) | `HEARTBEAT`, `SYS_STATUS`, `STATUSTEXT` | `battery_remaining / 100.0` → `energy_frac`, `onboard_control_sensors_health` 비트마스크 → `nav`/`engine`/`link` `Health` 매핑 |
| **SITL → MA** | `FlightCapability` | `PARAM_REQUEST_READ` (`MPC_XY_VEL_MAX`, `FW_AIRSPD_MIN/MAX`, `FW_R_LIM`, `GF_MAX_VER_DIST` 등) | 초기화 1회 파라미터 조회로 기체 한계 채움(미응답 시 프로파일 기본값 폴백) |

### 3.2 좌표계 및 단위 정합

| 항목 | SwarmFlSim 규약 ([common.proto](../proto/swarm/v1/common.proto)) | MAVLink v2 규약 | 변환식 / 주의사항 |
|---|---|---|---|
| **위도·경도** | `Geodetic.{lat_deg, lon_deg}` (`double`, deg) | `GLOBAL_POSITION_INT.{lat, lon}` (`int32`, `1e-7 deg`) | `lat_deg = lat * 1e-7`, `lon_deg = lon * 1e-7` |
| **고도** | `Geodetic.alt_m` (**WGS-84 평균해수면 MSL**, m) | `GLOBAL_POSITION_INT.alt` (**AMSL**, mm) / `relative_alt` (홈 기준, mm) | **`alt * 1e-3` 사용** (`relative_alt` 사용 금지). 명령 전송 시 `MAV_FRAME_GLOBAL_INT` 고정. PX4 홈 고도(`PX4_HOME_ALT`)를 시나리오 초기 MSL 고도와 일치시켜 지오이드 편차 방지 |
| **속도** | `Vec3 velocity_ned_mps` (North, East, Down, m/s) | `GLOBAL_POSITION_INT.{vx, vy, vz}` (NED, cm/s) | `× 1e-2` (부호·축 동일) |
| **자세 쿼터니언** | `Quaternion{w, x, y, z}` (**NED → 기체 FRD**) | `ATTITUDE_QUATERNION{q1, q2, q3, q4}` (**NED → FRD**) | `(w, x, y, z) = (q1, q2, q3, q4)` 1:1 매핑(축 변환 불필요, 정규화 검사만 수행) |
| **각속도** | `Vec3 angular_rate_frd_rps` (FRD, rad/s) | `ATTITUDE_QUATERNION.{rollspeed, pitchspeed, yawspeed}` (FRD, rad/s) | `(x, y, z) = (rollspeed, pitchspeed, yawspeed)` 1:1 매핑 |
| **침로(Heading)** | 진북 기준 시계 방향 `[0, 360)` deg | `GLOBAL_POSITION_INT.hdg` (`cdeg`, `0..35999`, 미지 `65535`) | `hdg * 1e-2` deg (`65535` 시 쿼터니언 yaw 폴백) |

---

## 4. 시간 동기화 및 다기체 포트·실행 구성

### 4.1 시간 동기화 (`realtime` vs `lockstep`)

| 실행 모드 | 적용 시점 | 동기화 방식 및 제약 |
|---|---|---|
| **`realtime` (1×RT)** | **1차 (P8-A/B)** | `SimCore --mode realtime --hz 50` + PX4 `PX4_SIM_SPEED_FACTOR=1`. `SitlAdapter`는 별도 asyncio/스레드 루프로 MAVLink 50 Hz 텔레메트리를 수신해 최신 `ExternalState`를 `onboard/<id>/ExternalState`로 발행한다. `SimCore`는 100 ms 이내 최신 상태를 사용하고 200 ms 초과 미수신 시 `SystemStatus.health = DEGRADED`로 표시한다. 외부 실시간 프로세스 특성상 **결정론적 비트 재현 대상에서 제외**한다([40_overview.md](40_overview.md) §2 Gateway 규칙과 동일). |
| **`lockstep` (가속·결정성)** | **2차 (P8-C, 모드 B)** | PX4 `PX4_SIM_LOCKSTEP=1`(TCP `4560+i`)에 대해 `SimCore`가 틱 `N`(`sim_time_us`)을 발행하면 `SitlAdapter`가 `HIL_SENSOR(time_usec=sim_time_us)`를 전송하고, PX4로부터 `HIL_ACTUATOR_CONTROLS`를 수신한 뒤 `ControlBatch` + `FrameDone(N)`을 발행한다. PX4 내부 EKF2가 `dt ≤ 4 ms` 센서 주기를 요구하므로 `SimCore` 1프레임(20 ms)당 5회 서브스텝(4 ms)으로 `HIL_SENSOR`를 공급해야 한다. |

### 4.2 다기체 포트 할당 공식 (인스턴스 `i = 0, 1, ..., M-1`)

| 대상 | 프로토콜 | 포트 공식 | 용도 |
|---|---|---|---|
| **PX4 SITL** (`-i i`) | UDP | `14540 + i` (Adapter 수신) / `14580 + i` (PX4 수신) | `SitlAdapter` ↔ PX4 Offboard/Mission API (MAVLink v2) |
| **PX4 SITL** (`-i i`) | UDP | `14550 + i` | QGroundControl 선택 모니터링 포트 |
| **PX4 SITL** (`-i i`, 모드 B) | TCP | `4560 + i` | `HIL_SENSOR` / `HIL_ACTUATOR_CONTROLS` Lockstep 소켓 |
| **ArduPilot SITL** (`-I i`) | TCP / UDP | TCP `5760 + 10*i` / UDP `14550 + 10*i` | `SitlAdapter` ↔ ArduPlane/ArduCopter MAVLink v2 |

- **시나리오 매핑**: `EntitySpec.fa_params`에 `sitl_uri` (예: `udpin:0.0.0.0:14540`, `udpout:127.0.0.1:14580` 또는 `tcp:127.0.0.1:5760`), `sitl_sysid`(1-based `i+1`), `sitl_vehicle`(`plane` | `multirotor`)를 선언해 하드코딩 없이 다기체를 구분한다.

### 4.3 Windows 호스트 ↔ WSL2 / Docker 실행 구성

PX4 및 ArduPilot SITL은 Linux 네이티브 빌드이므로, Windows 개발 환경에서는 **WSL2(Ubuntu 26.04/24.04) 또는 Docker 컨테이너**에서 SITL을 실행하고 기존 검증된 크로스 OS 버스 경로(`TC-QA-240`, `TC-QA-243`)로 연결한다.

```mermaid
flowchart LR
    subgraph WIN["Windows 호스트"]
        CORE["swarm_core (--mode realtime)"]
        DL["swarm_datalink"]
        UI["Bridge · GCS UI (:5173) · Monitor (:5174)"]
    end

    subgraph LINUX["WSL2 / Docker 컨테이너 (Linux)"]
        AGT["swarm-agent (fa=px4_sitl)"]
        PX4["PX4 SITL (SIH plane/quadx)<br/>UDP :14540 ↔ :14580"]
        AGT <-->|"MAVLink v2 UDP (loopback)"| PX4
    end

    AGT <-->|"Zenoh TCP :7447 (--no-multicast)<br/>(선택 --l1-bus dds UDP RTPS)"| CORE
    AGT <-->|"Zenoh / L1 DDS"| DL
    CORE <--> UI
```

- **권장 배치**: `SitlAdapter`(`swarm-agent` SITL 샤드)를 PX4 SITL과 **동일 Linux/WSL2/Docker 호스트**에 두어 MAVLink UDP 지터를 최소화하고, `SimCore`·`Datalink`·`UI`와는 Zenoh TCP(`--connect tcp/<host_ip>:7447`, `--no-multicast`)로 연결한다.
- **Docker Compose 선택 프로필**: 기존 `docker-compose.yml`에 `--profile sitl` 서비스(`px4-sitl` + `agent-sitl`)를 추가해 로컬 PX4 툴체인 설치 없이 1명령으로 재현 가능하게 한다.

---

## 5. 단계별 구현·검증 계획 및 착수 전 결정 체크리스트

### 5.1 단계별 구현·검증 계획 (`P8-A` / `P8-B` / `P8-C`)

| 단계 | 범위 | 주요 산출물 | 검증 기준 (신규 TC 후보) |
|---|---|---|---|
| **Phase P8-A**<br/>(계약·Core 수용·Mock MAVLink) | `proto/`(계약 `0.31.0`), `api/`, `core/`, `agent/` | `DYNAMICS_KIND_EXTERNAL`, `ExternalState` proto·키, `SimCore` 외부 상태 수용·stale 감시, `px4_sitl` FA 어댑터(`pymavlink`) + Mock MAVLink 시뮬레이터 | `TC-SITL-001` (`ExternalState`→`truth/state` 반영·stale `DEGRADED`), `TC-SITL-002` (VI `HSA`/`Waypoint`/`Orbit`/`Racetrack` ↔ MAVLink v2 양방향 왕복·좌표 정합, 외부 PX4 바이너리 없이 CI 상시 실행) |
| **Phase P8-B**<br/>(실물 PX4 SIH 1기 E2E·혼재) | `docker-compose.yml` (`--profile sitl`), `scenario/examples/`, `qa/` | PX4 SIH 고정익/멀티로터 1기 + 내장 `dof3`/`dof6` 10기 혼재 시나리오, 링크 상실 정책(`DEC-078`) ↔ MAVLink Loiter/RTL 정합 | `TC-SITL-003` (PX4 SIH 1기 실제 이륙·Waypoint/HSA/Orbit 추종, 목표 반경 내 도달), `TC-SITL-004` (SITL 1기 + 내장 10기 혼재 `truth/state`·`Datalink`·UI 표시), `TC-SITL-005` (GCS 링크 상실 시 MA `LostLinkGuard`→MAVLink Loiter/RTL 전환 및 복구) |
| **Phase P8-C**<br/>(ArduPilot·모드 B 확장, 선택) | `agent/`, `core/`, `qa/` | `ardupilot_sitl` FA 플러그인, 모드 B(`HIL_SENSOR`↔`HIL_ACTUATOR_CONTROLS` TCP `4560+i` + `SimCore` 6-DoF lockstep) | `TC-SITL-006` (ArduPlane SITL 1기 추종 및 모드 B 6-DoF lockstep 동기화 검증) |

### 5.2 착수 전 사용자 의사결정 체크리스트 (`DEC` 후보)

P8 구현 착수 전 아래 4건의 설계 선택에 대한 사용자 확정이 필요하다:

1. **1차 연동 아키텍처 모드**:
   - **(권장 A)** 모드 A(외부 물리 수용: PX4 SIH + `ExternalState` 주입, `realtime` 1×RT)를 1차로 구현해 P8 완료 기준을 달성하고, 모드 B(HIL/Lockstep)는 P8-C 선택 확장.
   - (B) 1차부터 모드 B(`SimCore` 6-DoF ↔ PX4 TCP Lockstep)로 직행.
2. **MAVLink 클라이언트 라이브러리**:
   - **(권장 A)** `pymavlink` (선택 의존성 `uv --extra sitl`): 경량·순수 Python 바인딩·Windows/Linux 공통 설치 용이·고정익 `DO_REPOSITION`/`DO_ORBIT`·모드 B `HIL_SENSOR`까지 단일 라이브러리로 지원.
   - (B) `mavsdk` (gRPC 백엔드 바이너리 동반, Offboard/Mission 고수준 API 편리하나 고정익·HIL 확장 제약).
3. **1차 기준 기체 유형**:
   - **(권장 A)** PX4 SIH **고정익(`plane`)** 우선(기존 `SwarmFlSim` 고정익 `dof3`/`dof6` 군집 시나리오와 속도·선회 반경 정합).
   - (B) PX4 SIH 멀티로터(`quadx`) 우선(수직 이착륙·호버링 단순).
4. **링크 상실 시(`DEC-078`) 페일세이프 주체**:
   - **(권장 A)** `SwarmFlSim` MA의 `LostLinkGuard`가 GCS Heartbeat 상실을 감지해 `HoldTask`/`OrbitCurve`를 VI→MAVLink로 내리고, PX4 내장 `COM_OBL_RC_ACT`/`NAV_DLL_ACT`는 비활성화(MA 단일 의사결정 일관성 유지).
   - (B) PX4 내장 데이터링크 페일세이프(RTL/Loiter)에 위임하고 MA는 상태만 관측.

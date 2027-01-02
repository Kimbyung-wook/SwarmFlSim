# 타 PC·OS 이식 설치 및 로컬 환경 설정 가이드 (`IMP-API-032`)

> **핵심 흐름 (결론)**: 새 PC나 다른 OS(Windows / MSYS2 / Ubuntu 26.04·24.04 LTS / WSL2)로 저장소를 옮겼을 때는 **`python scripts/env_setup.py init --write-presets`** 한 줄로 시작합니다. 도구가 **대표 설치 경로를 자동 탐색 → 미발견 항목만 사용자에게 질의·검증 → `swarm.env` 및 `CMakeUserPresets.json` 저장**까지 한 번에 처리합니다. (`swarm.env`·`CMakeUserPresets.json`은 `.gitignore` 대상이므로 개인 경로가 Git에 커밋되지 않습니다.)

관련 문서: [계약 §7 빌드 환경과 시험](../00_core/10_contracts.md#7-빌드-환경과-시험-dec-022) · [개발자 매뉴얼 1장](../20_manuals/41_dev/01_setup.md) · [DDS L1 설계](60_dds_l1_design.md) · [루트 README](../../README.md)

---

## 1. OS/PC별 5분 초기 구성

### 1.1 공통 선행 단계 (클론 및 환경 점검)

```bash
git clone --recurse-submodules <repo-url> swarm_flight
cd swarm_flight
python scripts/env_setup.py check
```

서브모듈(`third_party/agra_lacal`)을 나중에 받아야 할 때:

```bash
git submodule update --init --recursive
```

### 1.2 Windows (MSVC + vcpkg)

1. 필수 도구 설치: Visual Studio 2022 Build Tools(C++ 데스크톱 개발), CMake 3.24+, Ninja, `uv`, `vcpkg`, Zenoh C/C++ 1.10.2 standalone(§4 참고).
2. 자동 탐색·설정 실행(CLI 또는 GUI):

```powershell
python scripts/env_setup.py init --write-presets
# 또는 tkinter 설정 창:
python scripts/env_setup.py gui
```

3. 빌드 및 시험(`CMakeUserPresets.json`의 `local-msvc-*` 또는 `qa/build_debug.bat` 사용):

```powershell
cmake --preset local-msvc-release
cmake --build --preset local-msvc-release
ctest --preset local-msvc-release --output-on-failure

uv sync
uv run python scripts/gen_proto.py
uv run pytest
```

- `qa\build_debug.bat`·`qa\build_all.bat`도 저장소 루트 `swarm.env`와 `vswhere.exe`를 자동 로드합니다. 필수 항목(`vcvars64.bat`, `VCPKG_ROOT`)이 없으면 `python scripts\env_setup.py init --write-presets` 실행을 안내합니다.

### 1.3 Windows (MSYS2 UCRT64)

1. MSYS2 UCRT64 셸에서 컴파일러·Protobuf·Eigen·Ninja·CMake를 설치하고([계약 §7.2](../00_core/10_contracts.md#72-도구-설치)), Zenoh GNU standalone 및 MCAP v2.2.0 헤더를 배치합니다.
2. `swarm.env`에 `SWARM_ZENOH_PREFIX`, `SWARM_MCAP_PREFIX`를 지정한 뒤 빌드합니다.

```bash
cmake --preset mingw-release -DCMAKE_PREFIX_PATH="/ucrt64/opt/zenoh;/opt/mcap"
cmake --build --preset mingw-release
ctest --preset mingw-release --output-on-failure
```

### 1.4 Linux / WSL2 (Ubuntu 26.04 LTS 기준, 24.04 LTS 호환)

1. 시스템 패키지 설치:

```bash
sudo apt update
sudo apt install -y build-essential cmake ninja-build pkg-config \
  libprotobuf-dev protobuf-compiler libeigen3-dev libzstd-dev liblz4-dev curl unzip git
```

2. Zenoh C/C++ 1.10.2 및 MCAP v2.2.0 배치(§4 참고) 후 자동 탐색·프리셋 생성:

```bash
python3 scripts/env_setup.py init --write-presets
cmake --preset local-linux-release
cmake --build --preset local-linux-release
ctest --preset local-linux-release --output-on-failure
```

3. 선택적 Cyclone DDS L1 활성화(`DEC-142`):

```bash
sudo apt install -y cyclonedds-dev cyclonedds-tools
cmake --preset local-linux-dds
cmake --build --preset local-linux-dds
ctest --preset local-linux-dds --output-on-failure
```

### 1.5 Windows ↔ WSL2 이종 OS 분산 실행 (`qa/test_net_wsl_distributed.py`)

- 기본 동작: `SWARM_WSL_DISTRO`·`SWARM_WSL_PY`·`SWARM_WSL_BUILD`를 설정하지 않아도 Windows 호스트가 설치된 WSL2 배포판(`Ubuntu-26.04` → `Ubuntu-24.04`)과 `$HOME` 하위 venv·Linux 빌드를 자동 탐색합니다.
- 특정 배포판이나 커스텀 경로를 고정하려면 `swarm.env`에 아래 3개 키만 지정하면 됩니다:

```dotenv
SWARM_WSL_DISTRO=Ubuntu-26.04
SWARM_WSL_PY=/home/<user>/swarm_wsl26_venv/bin/python
SWARM_WSL_BUILD=/home/<user>/build-linux26-dds
```

---

## 2. `swarm.env` 키 레퍼런스 및 우선순위

- 템플릿: 저장소 루트 [`swarm.env.example`](../../swarm.env.example) (Git 추적).
- 실제 로컬 파일: `<repo>/swarm.env` (`.gitignore` 대상, 절대 커밋 금지).
- **우선순위**: **이미 설정된 OS 환경 변수 > `<repo>/swarm.env` > 자동 탐지 기본값**.
- 파서(`scripts/swarm_env.py`)는 `#` 주석, 빈 줄, `export KEY=VALUE`, 따옴표(`'...'`/`"..."`), `~` 및 `$VAR`/`${VAR}` 확장을 지원합니다.

| 키 | 적용 OS | 설명 | 자동 탐지 기준(시그니처) |
|---|---|---|---|
| `VCPKG_ROOT` | Windows | vcpkg 루트 디렉터리 | `shutil.which("vcpkg")` 상위, `~/vcpkg`, `C:/vcpkg`, `C:/dev/vcpkg`, `D:/vcpkg`, `D:/dev/vcpkg` (`scripts/buildsystems/vcpkg.cmake`) |
| `VCPKG_BUILDTREES_ROOT` | Windows | vcpkg 짧은 빌드 트리 경로(선택, C1083 회피) | 미설정 시 vcpkg 기본값 |
| `VS_VCVARS` | Windows | `vcvars64.bat` 경로(선택) | `vswhere.exe` 최신 VC Tools |
| `SWARM_ZENOH_PREFIX` | 공통 | Zenoh C/C++ 1.10.2 설치 접두 경로 | Windows: `~/zenoh`, `C:/dev/zenoh`, `C:/zenoh`, `D:/dev/zenoh`; Linux: `~/zenoh`, `/usr/local`, `/opt/zenoh` (`lib/cmake/zenohc` 또는 `include/zenoh.hxx`) |
| `SWARM_ZENOH_LIB` | 공통 | Zenoh 동적 라이브러리 디렉터리(선택) | `SWARM_ZENOH_PREFIX/{lib,bin}` 내 `zenohc.dll` / `libzenohc.so` |
| `SWARM_MCAP_PREFIX` | Linux/MSYS2 | MCAP v2.2.0 헤더 접두 경로 | `~/mcap`, `/usr/local`, `/opt/mcap` (`include/mcap/mcap.hpp`) |
| `SWARM_CYCLONEDDS_PREFIX` | 공통 | Cyclone DDS 0.10.x 접두 경로(선택) | Windows: `~/cyclonedds`, `C:/dev/cyclonedds`; Linux: `~/.local/cyclonedds`, `/usr`, `/usr/local` (`include/dds/dds.h` 또는 `lib/cmake/CycloneDDS`) |
| `SWARM_CMAKE_PREFIX_PATH` | 공통 | 추가 CMake `find_package` 접두 경로(선택) | OS 구분자(`;` / `:`) 결합 |
| `SWARM_BUILD_DIR` | 공통 | 기본 C++ 빌드 디렉터리(`harness.py`, `run_p0_demo.py`) | `build/{msvc-debug,msvc-release,linux-release,...}` |
| `SWARM_DDS_BUILD_DIR` | 공통 | `SWARM_BUS_WITH_DDS=ON` 빌드 디렉터리(`test_dds_l1_e2e.py`) | `build/*` 및 `~/build-linux26-dds` 등 중 `CMakeCache.txt` 검증 |
| `SWARM_AGRA_LACAL` | 공통 | `agra_lacal` 위치 | 기본 `third_party/agra_lacal` (`schema/A-GRA_MessageDefinitions_v6_0_a.xsd`) |
| `SWARM_WSL_DISTRO` | Windows | WSL2 분산 시험 대상 배포판 | `wsl --list --quiet` (`Ubuntu-26.04` → `Ubuntu-24.04`) |
| `SWARM_WSL_PY` | Windows | WSL2 내부 Python venv 경로 | `$HOME/swarm_wsl26_venv/bin/python` 등 자동 탐지 |
| `SWARM_WSL_BUILD` | Windows | WSL2 내부 Linux C++ 빌드 경로 | `$HOME/build-linux26-dds`, `$HOME/build-linux-release` 등 |

---

## 3. `scripts/env_setup.py` 사용법 (CLI & GUI)

Python 3.12 표준 라이브러리만 사용하므로 `uv sync` 이전에도 바로 실행할 수 있습니다.

| 명령 | 동작 |
|---|---|
| `python scripts/env_setup.py check` | 필수/선택 도구·의존성 10종 가용성 표 출력 및 누락 항목 설치 안내(항상 종료코드 0). |
| `python scripts/env_setup.py init --write-presets` | 대표 경로 **자동 탐색 → `[자동 탐지]`/`[미발견]` 요약 → 미발견 항목만 질의·시그니처 검증** 후 `swarm.env`와 `CMakeUserPresets.json` 생성. |
| `python scripts/env_setup.py init --ask-all` | 자동 탐지된 항목을 포함해 전체 항목을 재확인. |
| `python scripts/env_setup.py init --non-interactive --write-presets` | 질의 없이 자동 탐지 값만 저장하고 미발견 항목은 주석 안내로 기록(CI·파이프 자동화용). 표준입력이 비대화형 파이프여도 자동 대기 없이 동일 동작. |
| `python scripts/env_setup.py gui` | `tkinter` 로컬 설정 창 실행. 시작 시 자동 탐색 후 `[자동 탐지]`(초록) / `[입력 필요]`(주황) 배지, `찾아보기`, `?`(설치 안내), `swarm.env 저장`, `CMakeUserPresets.json 생성` 버튼 제공. 헤드리스/tk 미설치 환경에서는 CLI 명령을 안내하고 안전 종료. |

### `CMakeUserPresets.json` 활용

`--write-presets`로 생성되는 `CMakeUserPresets.json`(CMake Preset v6)은 저장소 공용 [`CMakePresets.json`](../../CMakePresets.json)을 상속(`inherits`)하며, `swarm.env`의 `VCPKG_ROOT`·`CMAKE_PREFIX_PATH`·`VCPKG_BUILDTREES_ROOT`·`LD_LIBRARY_PATH`를 자동 주입합니다:

- Windows: `local-msvc-debug`, `local-msvc-release`, `local-msvc-dds`
- Linux/WSL2: `local-linux-debug`, `local-linux-release`, `local-linux-dds`

---

## 4. 외부 의존성 4종 설치 및 트러블슈팅

### 4.1 `vcpkg` (Windows MSVC)

- 설치: `git clone https://github.com/microsoft/vcpkg C:\dev\vcpkg && C:\dev\vcpkg\bootstrap-vcpkg.bat`
- **C1083 / 경로 길이 오류(260자 초과)**: `swarm.env`에 짧은 경로(`VCPKG_BUILDTREES_ROOT=C:/b/bt`)를 지정한 뒤 `--write-presets`를 재생성하거나 `qa\build_debug.bat`을 실행합니다.

### 4.2 Zenoh C/C++ `1.10.2` (standalone)

- C++(`zenoh-c`·`zenoh-cpp`)와 Python(`eclipse-zenoh`)은 동일 메이저·마이너 `1.10.x` 버전을 맞춥니다.
- Windows MSVC: `zenoh-c-1.10.2-x86_64-pc-windows-msvc-standalone.zip` + `zenohcpp-1.10.2-standalone.zip`을 동일 접두 디렉터리(예: `~/zenoh` 또는 `C:/dev/zenoh`)에 압축 해제하고 `SWARM_ZENOH_PREFIX`에 지정합니다.
- Linux: `zenoh-c-1.10.2-x86_64-unknown-linux-gnu-standalone.zip` + `zenohcpp-1.10.2-standalone.zip`을 `~/zenoh` 또는 `/opt/zenoh`에 해제합니다.
- **트러블슈팅**:
  - Zenoh를 찾지 못하면 CMake가 경고만 내고 `memory` 백엔드로 빌드됩니다. 강제 실패가 필요하면 `-DSWARM_REQUIRE_ZENOH=ON`을 줍니다.
  - Linux에서 `libzenohc.so: cannot open shared object file` 발생 시 `SWARM_ZENOH_LIB=<prefix>/lib`을 `swarm.env`에 설정하거나 `LD_LIBRARY_PATH`에 추가합니다.

### 4.3 MCAP `v2.2.0` (Linux / MSYS2 Logger)

- Windows MSVC는 `vcpkg.json`에서 자동 제공됩니다.
- Linux / MSYS2에서는 헤더를 클론해 `SWARM_MCAP_PREFIX`에 지정합니다:

```bash
git clone --depth 1 --branch releases/cpp/v2.2.0 https://github.com/foxglove/mcap ~/mcap
```

- 확인 시그니처: `~/mcap/cpp/mcap/include/mcap/mcap.hpp` (또는 `~/mcap/include/mcap/mcap.hpp`로 복사/배치).

### 4.4 Cyclone DDS `0.10.x` (선택, `--l1-bus dds`, `DEC-142`)

- 기본 빌드(`SWARM_BUS_WITH_DDS=OFF`)와 기본 `uv sync`에서는 필요하지 않습니다.
- **Ubuntu 26.04 LTS (`0.10.5`) / 24.04 LTS (`0.10.4`)**:
  - C++ 개발 패키지: `sudo apt install -y cyclonedds-dev cyclonedds-tools`
  - **Ubuntu multiarch `cyclonedds` Python sdist 빌드 트러블슈팅**: Ubuntu는 `libddsc.so`를 `/usr/lib/x86_64-linux-gnu/`에 두지만 `cyclonedds 0.10.5` `setup.py`는 `$CYCLONEDDS_HOME/lib/libddsc.so`를 찾습니다. 아래 심볼릭 접두 디렉터리를 한 번만 만들면 `uv pip install`이 깔끔하게 통과합니다:

```bash
mkdir -p ~/.local/cyclonedds
ln -sfn /usr/include ~/.local/cyclonedds/include
ln -sfn /usr/bin ~/.local/cyclonedds/bin
ln -sfn "/usr/lib/$(dpkg-architecture -qDEB_HOST_MULTIARCH)" ~/.local/cyclonedds/lib
CYCLONEDDS_HOME="$HOME/.local/cyclonedds" uv pip install -e "api/python[dds]"
```

- **Windows MSVC (`IMP-API-033`, `msvc-release-dds`)**:
  - C++20 빌드: 기본 `msvc-release`(`SWARM_BUS_WITH_DDS=OFF`)와 별개로 `msvc-release-dds` 프리셋(`-DVCPKG_MANIFEST_FEATURES=dds -DSWARM_BUS_WITH_DDS=ON`, `build/msvc-release-dds`)으로 빌드·시험합니다:
    ```powershell
    cmake --preset msvc-release-dds
    cmake --build --preset msvc-release-dds
    ctest --preset msvc-release-dds --output-on-failure
    ```
  - 격리 Python DDS 환경(`build/win-dds-venv`, 기본 `.venv` 무오염 유지):
    - **Windows `cyclonedds==0.10.5` `__library__.py` 백슬래시 트러블슈팅**: `CYCLONEDDS_HOME`에 Windows 역슬래시(`\`)가 그대로 들어가면 `cyclonedds` 설치 시 생성되는 `__library__.py` 문자열 리터럴 안에 `\b`·`\v` 이스케이프가 섞여 `SyntaxWarning`/`FileNotFoundError`가 발생할 수 있습니다. 반드시 **슬래시(`/`) 경로**로 `CYCLONEDDS_HOME`을 지정하거나(예: `C:/.../build/msvc-release-dds/vcpkg_installed/x64-windows-cxx20`), 설치 직후 `__library__.py`의 `ddsc.dll` 경로가 슬래시(`/`) 또는 raw string인지 확인하십시오.
    ```powershell
    $env:CYCLONEDDS_HOME = (Resolve-Path build/msvc-release-dds/vcpkg_installed/x64-windows-cxx20).Path -replace '\\','/'
    uv venv build/win-dds-venv --python 3.12
    uv pip install --python build/win-dds-venv/Scripts/python.exe -e api/python[dds] -e agent -e algorithms -e scenario pytest
    ```
  - **Win↔WSL2 크로스 OS DDS 방화벽 사전조건 (`TC-QA-243`)**: Windows와 WSL2(`vEthernet (WSL)`) 간 유니캐스트 RTPS(`--dds-config` XML) 통신 시, Windows 호스트 프로세스(`build/msvc-release-dds/datalink/swarm_datalink.exe` 등)로 들어오는 **WSL2 서브넷 인바운드 UDP**가 Windows Defender 방화벽에 의해 차단될 수 있습니다. 크로스 OS DDS 실행 전 해당 실행 파일에 대해 WSL2 서브넷 인바운드 UDP 허용 규칙을 추가하십시오.
- **와이어 호환 주의**: C++ `0.10.x`와 XTypes 호환을 위해 Python `cyclonedds` 버전은 `<0.11` 상한을 유지합니다.

---

## 5. Docker 패키징 및 원클릭 실행 (Ubuntu 26.04 LTS, `IMP-API-034`)

로컬 C++/Python/DDS 의존성 설치 없이 **Ubuntu 26.04 LTS** 멀티스테이지 이미지(`swarmflsim:ubuntu26.04`, 약 `3.6GB`)로 Zenoh `1.10.2`·Eclipse Cyclone DDS `0.10.5`·MCAP `v2.2.0`·Python `3.12` 환경을 즉시 재현할 수 있습니다.

- 구성 파일: [`.dockerignore`](../../.dockerignore), [`Dockerfile`](../../Dockerfile), [`docker-compose.yml`](../../docker-compose.yml)

### 5.1 이미지 빌드 및 Compose 스택 실행

```bash
# 1) 멀티스테이지 이미지 빌드 (Release + Zenoh + Cyclone DDS + 테스트 바이너리)
docker build -t swarmflsim:ubuntu26.04 .

# 2) 기본 스택 기동 (datalink + agent + bridge:8765 + core)
docker compose up -d

# 3) A-GRA L1 Cyclone DDS 모드 전환
SWARM_L1_BUS=dds docker compose up -d

# 4) 선택 프로필: A-GRA Gateway + LA-CAL 서버(:18765) / 브라우저 UI(:5173, :5174)
docker compose --profile gateway up -d
docker compose --profile ui up -d

# 5) P4 4컨테이너 300기 분산 프로필 (Core+Router / Datalink auto+Bridge v2 / Agent 1..150 / Agent 151..300)
docker compose --profile distributed-4node up -d
docker compose --profile distributed-4node down -v

# 6) P8 외부 PX4 SITL 연동 프로필 (MAVLink v2 UDP 14540+i / 14580+i, 계약 0.31.0 ExternalState)
docker compose --profile sitl up -d
docker compose --profile sitl down -v

# 7) 종료 및 정리
docker compose down -v
```

- **`--profile distributed-4node` 참고 (`TC-QA-245~246`)**: 4개 컨테이너(`dist-node1`~`dist-node4`)가 단일 Docker 네트워크에서 Zenoh Router 경유로 300기 3-DoF `lockstep`을 실행합니다(`--outcome-mode auto` 1 Hz 집계 + 브리지 v2). 자동화 검증 스크립트는 `uv run --no-sync pytest qa/test_p4_docker4node.py -s -v`입니다.
- **`--profile sitl` 참고 (`DEC-145`, `TC-QA-250`)**: `dynamics: "external"` + `fa.plugin: "px4_sitl"` 시나리오를 외부 PX4 SIH/SITL 컨테이너와 MAVLink v2 UDP로 연결합니다. 실물 PX4 이미지가 없는 로컬 환경에서는 `uv run --no-sync pytest qa/test_p8_sitl_swarm.py -v`로 다기체 Mock PX4 SIH 실스택 검증을 수행할 수 있습니다.

### 5.2 컨테이너 내부 검증 명령 (`TC-API-018`)

```bash
# C++20 CTest (Zenoh + Cyclone DDS 포함, 전수 통과)
docker run --rm swarmflsim:ubuntu26.04 ctest --test-dir /app/build/linux-dds --output-on-failure

# Python 버스·DDS 단위 테스트 (20/20, 0 skipped)
docker run --rm swarmflsim:ubuntu26.04 uv run --no-sync pytest api/python/tests/test_open_bus.py api/python/tests/test_dds_bus.py -v

# DDS L1 Lockstep 비트 결정성 실스택 E2E
docker run --rm swarmflsim:ubuntu26.04 uv run --no-sync pytest qa/test_dds_l1_e2e.py -k "determinism" -v
```

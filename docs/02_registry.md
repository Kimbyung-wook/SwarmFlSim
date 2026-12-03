# 요구·제안·결정사항 등록부

ID 규칙은 [01_id_convention.md](01_id_convention.md)를 따른다. 기준일은 2026-11-01이다.

## 1. 요구사항 (REQ)

| ID | 요구사항 | 근거 | 상태 |
|---|---|---|---|
| REQ-UI-001 | 군집 무인기의 거동을 지도 위에 2D/3D로 전시한다 | 사용자 요구 | Draft |
| REQ-UI-002 | RTS식 선택: 드래그 박스, 부대 그룹 지정·호출 | 사용자 요구 | Draft |
| REQ-UI-003 | 선택한 대상(개별/그룹)에 대해 수행 가능한 액션을 메뉴로 고른다 | 사용자 요구 | Draft |
| REQ-UI-004 | 개별 통제와 군집/편대 통제를 모두 제공한다 | 사용자 요구 | Draft |
| REQ-UI-005 | 비행체와 지상체(GCS, 지상 표적·지상 장비)별로 메시지 트래픽을 모니터링하는 도구를 제공한다: 송수신 메시지 목록, 빈도·크기·지연·손실, 재밍으로 인한 손실 구분, 시퀀스 타임라인, 메시지 내용 조회 | 사용자 요구 | Draft |
| REQ-UI-006 | 여러 통제·관전 UI가 동시에 접속할 수 있다 | DEC-020 | Draft |
| REQ-UI-007 | 선택한 무인기·미사일·FPV의 1인칭 시점으로 카메라를 전환한다. 센서(짐벌) 시점과 3인칭 추적 시점도 제공한다 | 사용자 요구 | Draft |
| REQ-DYN-001 | 무인기 모델을 2/3/5/6-DoF 중에서 선택한다 | 사용자 요구 | Draft |
| REQ-DYN-002 | 2/3-DoF는 알고리즘 시험용, 5/6-DoF는 실기체 모사용으로 쓴다 | 사용자 요구 | Draft |
| REQ-DYN-003 | 제어·통신 프레임은 50–100 Hz로 실행한다 | 사용자 요구 | Draft |
| REQ-DYN-004 | 수치 적분기를 선택할 수 있다(RK4 고정 스텝, 가변 스텝) | 사용자 요구, DEC-005 | Draft |
| REQ-DYN-005 | 무장(미사일, FPV 드론)을 자체 동역학을 가진 엔티티로 모의한다 | 사용자 요구 | Draft |
| REQ-GNC-001 | 단일 비행체의 하위 유도/제어 계층을 설계·교체할 수 있다 | 사용자 요구 | Draft |
| REQ-BHV-001 | 상위 행동결정 계층을 설계·교체할 수 있다 | 사용자 요구 | Draft |
| REQ-BHV-002 | 경로 계획과 재계획 계층을 설계·교체할 수 있다 | 사용자 요구 | Draft |
| REQ-BHV-003 | 편대/군집 형성 행위를 설계·교체할 수 있다 | 사용자 요구 | Draft |
| REQ-BHV-004 | 계층마다 기본 제공 구현과 사용자 설계 구현 중에서 고를 수 있다 | 사용자 요구 | Draft |
| REQ-NET-001 | 통제 UI와 시뮬레이션을 이종 컴퓨터에 분산해 실행할 수 있다 | 사용자 요구 | Draft |
| REQ-PRF-001 | 20대 이상을 필수로 지원하고, 수백 대까지 확장할 수 있는 구조로 만든다 | 사용자 요구, DEC-006 | Draft |
| REQ-PRF-002 | 가속 목표: 6-DoF 20대 ≥10배, 3-DoF 100대 ≥10배, 6-DoF 300대 ≥실시간. 벤치마크로 확정한다 | 사용자 문의 | Draft |
| REQ-LNK-001 | 데이터링크의 지연, 손실, 대역폭 제한을 모의한다 | 사용자 요구 | Draft |
| REQ-LNK-002 | 재밍으로 인한 통제소 연결 불능을 모의한다 | 사용자 요구 | Draft |
| REQ-LNK-003 | 특정 비행체의 연결 불능을 모의한다 | 사용자 요구 | Draft |
| REQ-LNK-004 | 무인기 간 링크와 지상통제소-무인기 간 링크를 모두 모의한다 | 사용자 요구 | Draft |
| REQ-CFG-001 | 무인기 초기 상태를 GUI에서 설정한다 | 사용자 요구 | Draft |
| REQ-CFG-002 | 무인기 초기 상태를 JSON 파일로 설정하며, GUI와 파일이 같은 형식을 쓴다 | 사용자 요구 | Draft |
| REQ-CFG-003 | 비행체별 제어·유도·행위·결정 매개변수는 기본값을 가지며, 시작 시와 실행 중에 기체별로 설정할 수 있다 | 사용자 요구: "비행체 별로 제어/유도/행위/결정 파라미터는 기본 값이 있되, 설정할 수 있어야해." | Draft |
| REQ-PAY-001 | 무인기마다 다른 특성을 부여한다 | 사용자 요구 | Draft |
| REQ-PAY-002 | 센서(카메라) 성능 차이(FOV, 최대 탐지 거리)를 모의한다 | 사용자 요구, DEC-018 | Draft |
| REQ-PAY-003 | 특정 범위에 대한 전자전 재밍을 수행한다 | 사용자 요구 | Draft |
| REQ-PAY-004 | 물리적 타격(하드킬)을 수행한다 | 사용자 요구 | Draft |
| REQ-PAY-005 | 무장 탑재 구성(종류, 수량)을 기체별로 정한다: 단거리 공대공 미사일, 공대지 미사일, FPV 자폭 드론 | 사용자 요구 | Draft |
| REQ-SIM-001 | 공중·지상 표적과 적 엔티티를 모의한다(스크립트 경로 또는 알고리즘 기동) | REQ-PAY-005 파생 | Draft |
| REQ-SIM-002 | 실시간, 가속, 비결정론 실행 모드를 제공한다 | 사용자 요구, DEC-005 | Draft |
| REQ-SIM-003 | 오프라인 지도와 DEM 지형을 사용한다. 초기 범위는 한반도 전역, 저해상도 | DEC-004, DEC-016 | Draft |
| REQ-LOG-001 | 시뮬레이션 전체를 기록하고 재생한다 | DEC-011 | Draft |
| REQ-STD-001 | A-GRA 구조를 준용하고, 나중에 L1 전면 준수로 확장할 수 있게 만든다 | 사용자 요구, DEC-013 | Draft |

## 2. 제안사항 (PRP)

| ID | 제안 | 관련 REQ | 상태 |
|---|---|---|---|
| PRP-SIM-001 | 컴포넌트 구성: Sim Core, Vehicle Agent, Datalink Emulator, GCS/UI, Traffic Monitor, Scenario Manager, Logger/Replay, A-GRA Gateway | 전체 | Draft |
| PRP-SIM-002 | 시간 관리: 프레임 단위 lockstep(결정론적), 비동기 free-run(비결정론적) | REQ-SIM-002, REQ-NET-001 | Draft |
| PRP-SIM-003 | 전지적 상태(ground truth)와 기체 인지 상태를 분리한다. 기체는 센서와 데이터링크로 받은 정보만 본다 | REQ-BHV-001, REQ-LNK-* | Draft |
| PRP-DYN-001 | 2-DoF 이중적분기/유니사이클, 3-DoF 질점, 5-DoF 질점 + 롤·피치(협조선회), 6-DoF 고정익 강체 | REQ-DYN-001 | Draft |
| PRP-DYN-002 | 고정 프레임 + 프레임 안의 가변 스텝 RK45(Dormand-Prince). RK4 고정 스텝 선택 가능 | REQ-DYN-003, REQ-DYN-004 | Draft |
| PRP-DYN-003 | 미사일: 질점 + 비례항법(PN), 탐색기 FOV와 락온 조건, 추력·연소 시간. FPV: 소형 멀티콥터 3-DoF + 종말 유도 | REQ-DYN-005, REQ-PAY-005 | Draft |
| PRP-GNC-001 | MA→FA 명령은 A-GRA VI 제어 모드(HSA, Waypoint Following, Curve Following)를 따른다 | REQ-GNC-001, REQ-STD-001 | Draft |
| PRP-BHV-001 | 기체 계층 스택: 행동결정(BT/FSM) → 군집/편대 → 경로 계획 → 유도 → 제어 → 동역학. 계층마다 플러그인 인터페이스를 둔다 | REQ-BHV-*, REQ-GNC-001 | Draft |
| PRP-BHV-002 | 플러그인 API는 기체별 호출과 군집 일괄(NumPy 벡터화) 호출을 모두 제공한다 | REQ-PRF-001, REQ-PRF-002 | Draft |
| PRP-BHV-003 | 기본 제공 알고리즘: Reynolds/Olfati-Saber flocking, leader-follower, virtual structure, consensus 편대, A*/RRT*/Dubins 경로, PN/L1/vector field 유도, PID/LQR 제어 | REQ-BHV-004 | Draft |
| PRP-NET-001 | ASB 추상 계층 → Zenoh 백엔드. 테스트용 인메모리 백엔드 | REQ-NET-001 | Draft |
| PRP-NET-002 | Zenoh 키 체계: `swarm/<entity>/<iface>/<msg>`, 시뮬레이션 통제는 `sim/ctrl/**`로 분리 | REQ-NET-001, DEC-014 | Draft |
| PRP-NET-003 | PRP-NET-002 상세: 데이터링크 경유 `swarm/<src>/tx/**` → `swarm/<dst>/rx/**`, 기체 내부 `onboard/<id>/**`, 시간 분배 `sim/clock/**`, 링크 관측 `link/**`. 상세는 [10_contracts.md](10_contracts.md) §3 | REQ-NET-001, REQ-LNK-*, DEC-014 | Draft |
| PRP-LNK-001 | 링크 모델: 거리 기반 경로손실, Gilbert-Elliott 버스트 손실, 지연·지터, 대역폭 큐, 재밍 영역(영역 안 100% 손실) | REQ-LNK-* | Draft |
| PRP-LNK-002 | 모든 기체 간·지상-기체 간 메시지가 Datalink Emulator를 거치게 한다. 각 메시지에 전달/손실 사유를 태깅해 Traffic Monitor와 MCAP으로 보낸다 | REQ-LNK-*, REQ-UI-005 | Draft |
| PRP-UI-001 | CesiumJS 기반 2D/3D 단일 뷰(2D/Columbus/3D 전환), RTS 입력 계층 | REQ-UI-001~004 | Draft |
| PRP-UI-002 | Traffic Monitor: 엔티티 트리(비행체/지상체), 엔티티별 송수신 통계(빈도·크기·지연·손실·재밍 손실), 시퀀스 타임라인, 메시지 echo, 필터. 실시간 모드와 MCAP 재생 모드를 지원한다 | REQ-UI-005 | Draft |
| PRP-CFG-001 | 시나리오 JSON 구조는 A-GRA MP(Mission Data Bundle) 개념을 따른다: 기체·특성·무장·초기 상태·임무 계획·교전 기준. JSON Schema로 검증한다 | REQ-CFG-* | Draft |
| PRP-PAY-001 | 임무장비는 A-GRA MS 서비스 개념으로 모델링한다: PO(카메라), EA(재밍), Strike·Store(무장) | REQ-PAY-* | Draft |
| PRP-LOG-001 | MCAP 채널은 Zenoh 키와 1:1로 대응시킨다. Ground truth 채널을 별도로 기록한다 | REQ-LOG-001 | Draft |
| PRP-STD-001 | 내부 메시지는 A-GRA 상호작용 단위의 경량 스키마(Protobuf)로 정의하고, UCI 메시지와의 매핑 표를 유지한다 | REQ-STD-001 | Draft |
| PRP-STD-002 | A-GRA Gateway: 상호작용별 변환기 플러그인, agra_lacal에 LA-CAL 클라이언트로 접속, 외부로는 STD 메시지만 내보낸다 | REQ-STD-001 | Draft |

## 3. 결정사항 (DEC)

| ID | 결정 | 근거 | 상태 |
|---|---|---|---|
| DEC-001 | 언어: Sim Core C++20(CMake, Eigen), 알고리즘 플러그인 Python 3.12(uv, pybind11/nanobind), UI TypeScript, Gateway Python. Rust는 검토 후 기각 | OPN-001, 사용자: "언어는 C++ 으로 하자" | Confirmed |
| DEC-002 | 통신은 Zenoh만 쓰고 DDS는 쓰지 않는다. Gateway는 agra_lacal에 WebSocket(OWP)으로 접속한다 | OPN-002, OPN-014, 사용자: "Zenoh 만으로도 … 문제가 없다면 DDS 을 사용하지 않아도 된다" | Confirmed |
| DEC-003 | UI는 CesiumJS. Qt는 라이선스 때문에 제외 | OPN-003 | Confirmed |
| DEC-004 | 지도와 지형은 오프라인. DEM이 필요하다 | OPN-004 | Confirmed |
| DEC-005 | 실행 모드는 실시간, 가속 lockstep, 비동기 free-run. 적분은 고정 프레임 + 가변 스텝(RK45)이며, RK4 고정 스텝도 선택 가능 | OPN-005, 사용자: "수치 오차가 크지 않다면 가변 스텝 … 선택해도 됨" | Confirmed |
| DEC-006 | 규모: 수백 대까지 확장할 수 있는 프레임워크 | OPN-006 | Confirmed |
| DEC-007 | 기체: 고정익 기준 | OPN-007 | Confirmed |
| DEC-008 | 의사결정: 중앙집중형과 분산형을 모두 지원하고, 선택은 알고리즘에 맡긴다 | OPN-008 | Confirmed |
| DEC-009 | 재밍: 재밍 영역 안에서는 링크 100% 손실 | OPN-009 | Confirmed |
| DEC-010 | OS: Windows 네이티브 우선, WSL2/Linux 호환 | OPN-010 | Confirmed |
| DEC-011 | 기록·재생 포맷은 MCAP | OPN-011 | Confirmed |
| DEC-012 | 피해 판정: 유도 객체 위치는 동역학으로 계산하고, 살상반경 안의 대상은 즉시 파괴 | OPN-012 | Confirmed |
| DEC-013 | A-GRA: 구조 준용 + Gateway로 시작해 L1 전면 준수로 확장한다. MA는 L1 포트로만 통신한다 | OPN-015 | Confirmed |
| DEC-014 | A-GRA로 표현할 수 없는 운용 C2는 EXT 메시지로 추가한다. 시뮬레이션 통제는 별도 채널로 분리한다 | 사용자 문의 | Draft |
| DEC-015 | 개발은 WBS 작업 패키지 단위로 멀티 에이전트(병렬 세션) 구조로 나눈다. 패키지 간 계약은 인터페이스 스키마(Protobuf, Zenoh 키, 플러그인 API)로 먼저 고정한다 | 사용자: "멀티 에이전트 구조로 나누어서 개발해도 좋아" | Confirmed |
| DEC-016 | 지도·DEM: 한반도 전역을 저해상도로 준비한다. 고해상도 지역과 지역 변경은 추후에 한다 | OPN-016, 사용자: "한반도 전역을 저해상도로 해줘. 고해상도 및 지역 변경은 추후에 하자." | Superseded by DEC-053 (분해능) |
| DEC-017 | 표적/적 엔티티: 기본은 스크립트 경로·고정 위치. 아군과 같은 MA 플러그인 인터페이스를 쓸 수 있어 적 군집 알고리즘도 붙일 수 있다 | OPN-017 | Confirmed |
| DEC-018 | 센서 탐지: FOV, 최대 거리, DEM 가시선(LOS)으로만 판정한다. 확률 모델은 도입하지 않는다 | OPN-018, 사용자: "FOV/거리/가시선 판정으로 정리하자. 확률은 도입하지 말고." | Confirmed |
| DEC-019 | 무장 성능: 공개 문헌의 일반값으로 기본 프로파일을 두고, 시나리오 JSON에서 재정의한다. 실제 체계 제원은 넣지 않는다 | OPN-019 | Confirmed |
| DEC-020 | 통제 UI: 여러 UI의 동시 접속(관전·통제)을 지금 구조에 반영한다. 역할별 권한(A-GRA C2 RBAC)은 P6 이후에 추가한다 | OPN-020 | Confirmed |
| DEC-021 | 저장소: 현재 저장소 하나를 모노레포로 쓰고, WP별 디렉터리로 나눈다. 병렬 세션은 worktree로 작업한다 | OPN-021 | Confirmed |
| DEC-022 | 빌드 툴체인을 하나로 고정하지 않는다. MSVC + vcpkg, MSYS2 UCRT64 GCC + pacman 패키지, Linux/WSL2 GCC + 배포판 패키지를 모두 CMake 프리셋으로 지원한다. 의존성은 `find_package`로만 찾는다 | DEC-010, 사용자: "msvc 와 vcpkg 가 없이 사용하는 안에 대해서도 대응되도록" (MSVC 라이선스 검토) | Confirmed |
| DEC-023 | `DynamicsModel::to_kinematic`에 `const Environment&`를 인자로 추가한다. 바람을 반영한 대지 속도와 실제 중력값을 출력에 쓴다 | OPN-022, WP2 계약 변경 요청 | Confirmed |
| DEC-024 | 시나리오를 proto `Scenario` 메시지(map, run, entities, mission_plan, engagement_criteria)로 정의하고 WP7 JSON Schema와 구조를 맞춘다. `LoadScenario.scenario`로 전달하며 `scenario_json`은 폐기 예정 | OPN-023, WP7 계약 변경 요청 | Confirmed |
| DEC-025 | lockstep 참여자 목록은 `RunSpec.participants`에 둔다. 동적 참여자 등록은 2차에 검토한다 | OPN-024, WP1 계약 변경 요청 | Confirmed |
| DEC-026 | 버스 구현(InMemory, Zenoh)을 공용 라이브러리 `bus/`(WP0 소유)로 두고 `open_bus(BusConfig)`로 생성한다. Python은 `swarm_api.open_bus` | OPN-025, WP7 계약 변경 요청 | Confirmed |
| DEC-027 | 브라우저(UI, Traffic Monitor)는 Zenoh에 직접 붙지 않고 WebSocket 브리지로만 연동한다. 브리지는 Python, `bridge/`, WP5 담당. 발행 허용 키 제한과 클라이언트별 전송 주기 제한을 브리지에서 한다 | OPN-026, 사용자: "일관성을 위해서 WebSocket 브리지로만 연동" | Confirmed |
| DEC-028 | 재밍 판정은 수신단 기준이다. 메시지의 수신 엔티티가 재밍 영역 안이면 손실(JAMMED). 링크 상태(`link/state`)는 양쪽 중 하나라도 영역 안이면 jammed로 표시한다. DEC-009를 구체화한다 | OPN-027, DEC-009, 제안서 §4, 사용자: "권고대로 진행" | Confirmed |
| DEC-029 | 링크 프로파일을 시나리오 `link_profiles`(proto `LinkProfile`)로 추가·재정의한다. base 프로파일을 복사한 뒤 값이 있는 필드만 덮어쓴다. `EntitySpec.link_profile`이 이름으로 참조한다 | OPN-028, WP4 계약 변경 요청, 사용자: "권고대로 진행" | Confirmed |
| DEC-030 | 재밍 영역은 `JamZoneEvent.area`(원 또는 다각형 × 고도대)로 정의한다. `zone`(원)은 폐기 예정. 주파수대는 링크 모델에 주파수 선택이 들어갈 때 다시 검토한다 | OPN-029, WP4 계약 변경 요청, 사용자: "권고대로 진행" | Confirmed |
| DEC-031 | 재생 여부는 `SimStatus.replay`로 알린다. MCAP 재생기가 `sim/ctrl/status`를 다시 발행할 때 true로 채운다 | OPN-030, WP6 계약 변경 요청, 사용자: "권고대로 진행" | Confirmed |
| DEC-032 | 브로드캐스트는 같은 편 무전기 엔티티 전원을 수신 대상으로 보고, 닿지 않는 수신자마다 손실 사유(OUT_OF_RANGE 등)를 담은 `LinkOutcome`을 낸다. 손실률은 이 기준으로 집계하고, 거리 밖 제외는 모니터 필터로 한다 | OPN-031, WP6 질의, 사용자: "권고대로 진행" | Confirmed |
| DEC-033 | 지도 임무 명령: `HoldTask`에 중심·반경·시간·방향을 두고, 항로점별 고도·속력·행위(선회 대기·정찰)를 갖는 `RouteTask`를 `TaskCommand`의 EXT 작업으로 추가한다. 지점 타격은 `StrikeTask.aim_point`, 지점 정찰은 원 `SearchAreaTask`를 쓴다 | REQ-UI-003, REQ-UI-004, REQ-BHV-002, 사용자: "비행체를 선택한 후에 맵에 우클릭하면 해당 지점에서 할 수 있는 임무들을 … 항로점 별로 할 수 있는 행위 … 같은 속성을 선택할 수 있으면 좋을 것 같아" | Confirmed |
| DEC-034 | 선회 대기에 레이스트랙 모양을 추가한다. 모양은 중점·반경·직선 길이·축 방향·방향으로 정의하고(두 원 중심 = 중점 ± 직선 길이/2), VI에는 `CurveCommand.racetrack`으로 넘긴다. 유도는 Dubins 경로(원호+접선) 추종을 기본으로 하고, 벡터장(`reference/racetrack_vectorfield.m`)은 FA 매개변수로 추가한다 | REQ-BHV-002, REQ-GNC-001, DEC-033, 사용자: "Race track 모양의 선회 대기도 있으면 좋을 것 같아. 지금은 Dubin's circle 으로 만들고, 추후에는 vector field 으로 만들어보면 좋을 것 같아" | Confirmed |
| DEC-035 | 기체별 매개변수는 소유자(동역학·FA·MA)가 기본값과 함께 선언(`ParamSpec`: 계층·단위·범위·`runtime`)하고, 기본값 → airframe 표 → 시나리오 → 실행 중 `SimCommand.set_params` 순으로 덮어쓴다. 소유자는 `sim/param/<entity>/<owner>`로 선언과 적용 값을 발행한다. 행위·결정은 MA 플러그인 하나를 유지하고 매개변수의 계층 표시로만 구분한다 | REQ-CFG-003, REQ-BHV-004, DEC-014, 사용자 답변: 변경 시점 "시작 시 + 실행 중", MA 분할 "파라미터만 그룹으로 구분" | Confirmed |
| DEC-036 | 문자열 매개변수는 허용 목록 `ParamSpec.choices`를 선언할 수 있고, 목록 밖 값은 거부 사유 `choice`로 `EntityParams.rejected`에 기록한다. 계약 0.7.0 | DEC-035, REQ-CFG-003, P0 통합 점검 결과(`racetrack_guidance`가 `foo`를 받음) | Confirmed |
| DEC-037 | Core가 적재한 시나리오를 `sim/ctrl/scenario`로 1초마다 재발행하고, lockstep 첫 틱은 `RunSpec.participants` 전원의 `FrameDone{frame=0}` 준비 신호 뒤에 낸다. 시작 후 동적 참여는 허용하지 않는다 | DEC-025, OPN-024, P0 통합 점검 결과, 사용자 답변: "Core가 시나리오 재발행" | Confirmed |
| DEC-038 | QA 결과 정리: (1) 입력 검증은 비유한(NaN·inf)·범위 밖 값을 적재·명령 단계에서 거부한다(시나리오는 적재 거부 후 상태 유지, 임무는 `TaskStatus` REJECTED와 사유, 매개변수는 `range`, 실행 설정은 거부). (2) 지원하지 않는 dof5/dof6 시나리오는 Core를 종료하지 않고 적재를 거부한다. (3) `assignees`가 비면 거부한다. (4) lockstep 실행 중 이탈한 참여자의 재합류는 지원하지 않는다(Reset+Start로 복구). (5) realtime에서 `SetRate`는 무시되고 UI는 배속 제어를 비활성으로 표시한다. (6) 중복 `task_id`는 같은 기체에서 이전 임무를 대체한다. (7) KILL된 엔티티는 영구히 `alive=false`다. (8) Datalink 지연·지터에 의한 TaskStatus 순서 뒤바뀜은 현실 모사로 유지한다 | docs/21_qa_report.md §6 (D-3~D-9), 사용자 답변: "현실 모사로 유지" | Confirmed |
| DEC-039 | (1) lockstep 결정성은 불완전 링크(손실·지터)를 포함해 같은 시드에서 같은 결과를 요구한다. 링크 난수는 시드와 프레임 번호로만 정해지고 실행 순서·벽시계에 의존하지 않는다. (2) 입력 폭주에도 Datalink는 `frame_done`을 막지 않는다. 입력 큐는 상한을 두고 초과분은 버리며 DROPPED로 기록한다. (3) flocking MA는 Route를 지원하지 않고 `unsupported task route`로 거부하는 것이 의도이며, UI는 거부 사유를 보여 준다 | docs/21_qa_report.md §9 (QA-012, QA-013, D-10, D-11), DEC-005 | Confirmed |
| DEC-040 | lockstep에서 Datalink→Agent 수신 메시지의 결정적 소비 규칙: (1) Datalink는 틱 f에서 낼 rx를 모두 발행한 뒤에 `FrameDone{f}`를 보낸다. (2) Agent는 틱 f+1을 처리하기 전에 Datalink의 `FrameDone{f}`를 받아야 한다(Datalink가 `RunSpec.participants`에 있을 때). (3) Agent는 틱 t에서 `rx_time_us <= t`인 rx만 소비하고 나머지는 다음 틱으로 미룬다 | docs/21_qa_report.md QA-013, DEC-039, DEC-005 | Confirmed ((3) Superseded by DEC-045) |
| DEC-041 | lockstep에서 참여자가 이탈하면 Core는 계속 기다리고, 벽시계 5 s 넘게 `FrameDone`이 없는 참여자를 `SimStatus.waiting_participants`로 알려 UI가 경고한다. 복구는 Reset+Start(DEC-038 유지) | docs/21_qa_report.md D-12, TC-QA-028, 사용자 답변: "대기+경고 표시" | Confirmed |
| DEC-042 | MCAP 재생은 관찰용이며 속도 조절·배압을 넣지 않는다. 고배속에서 수신 프레임 누락을 설계 한계로 허용하고, UI·Monitor가 프레임 번호 공백으로 누락 수를 표시한다 | docs/21_qa_report.md D-13, QA-008, 사용자 답변: "설계 한계로 명시" | Confirmed |
| DEC-043 | 버스 QoS: Zenoh 버스는 모든 키를 같은 우선순위(DATA)·비express로 보낸다. lockstep 경로 키(`sim/clock/**`, `swarm/**`)는 혼잡 제어를 BLOCK으로 해 혼잡 시에도 버리지 않고 같은 링크 큐에서 순서를 지킨다. 그 밖의 키는 DROP. QA-016 잔여 원인(교차 키 도착 순서) 대응의 1단계이며, 해소되지 않으면 FrameDone 송신 개수 장벽(WP3 제안)을 OPN으로 다시 올린다 | docs/21_qa_report.md QA-016, DEC-040, 사용자 답변: "QoS 통일로 먼저 시도" | Confirmed |
| DEC-044 | lockstep 송신 개수 장벽: `FrameDone.sent_count`(엔티티별 `swarm/<e>/**` 누적 발행 수)를 싣고, 수신 측은 발행 참여자의 `FrameDone{f}`와 누적 수신 수 ≥ `sent_count[e]`를 확인한 뒤에 프레임 f까지의 메시지를 쓴다. 대상은 기체 간·지상-기체 간 메시지(`swarm/**`)뿐이고 동역학·UI 표시(`onboard/**`, `truth/**`)는 대상이 아니다. 누적 수를 써서 프레임별 귀속 판단 없이 지연 도착만 막는다. 계약 0.10.0 | OPN-036, QA-016, DEC-040, DEC-043, 사용자 답변: "UI 상에 동역학 모델의 틱이 일치할 필요는 없어, 하지만 기체 간의 정보 교환 상에는 틱이 중요하기 때문에 프레임에 송신하는 메시지 수를 일단 넣어서 해보자." | Confirmed |
| DEC-045 | lockstep rx 소비 시점(DEC-040 (3) 대체): Agent는 틱 f에서 `rx_time_us <= sim_time_us(틱 f-1)`인 rx만 (rx_time_us, source, seq) 순으로 소비하고, Datalink `FrameDone{f-1}`(DEC-044 개수 장벽 포함)을 받은 뒤에만 틱 f를 처리한다. 틱 0은 rx를 소비하지 않는다. 틱 f의 rx는 Datalink `FrameDone{f}`가 Agent의 `FrameDone{f}`를 기다리므로 틱 f 처리 시점에 확정될 수 없다. 기체 간·지상-기체 간 메시지는 모델 지연에 더해 최소 1틱 늦게 소비된다 | OPN-037, DEC-040, DEC-044, IMP-AGT-027, 사용자 답변: "A안 채택" | Confirmed |
| DEC-046 | P5(임무장비·무장·표적)를 지금 착수한다. 새 WP8 Payload(`payload/`, C++20 라이브러리)가 센서 탐지(DEC-018), 재머·재밍 구역(DEC-009), 무장 발사·비행·탄착·살상반경 판정(DEC-012, DEC-019, PRP-DYN-003)을 맡는다. Core가 이 라이브러리를 링크해 프레임마다 호출하고 `onboard/<id>/Detection`·`*Activity`와 `truth/event/{launch,impact,kill,jam_zone,spawn}`을 발행한다. 별도 프로세스·lockstep 참여자를 두지 않아 결정성은 Core 프레임에 따른다. 통합은 WP1, 이펙트 표시는 WP5가 맡는다 | QA D-1, DEC-001, DEC-009, DEC-012, DEC-017~019, PRP-PAY-001, 사용자 답변: "지금 P5까지 모두" | Confirmed |
| DEC-047 | SENSOR 고장 효과: 고장이 활성인 동안 그 기체의 모든 센서는 Detection을 만들지 않는다. `SensorActivity.active`는 false로 보고한다 | QA D-2, DEC-018, 사용자 답변: "탐지 불가로 정의" | Confirmed |
| DEC-048 | 무장 자체 종료(빗나감·비행 시간 초과)는 KillEvent를 내지 않는다. 마지막 상태를 alive=false로 한 번 더 내고 StrikeActivity MISSED와 ImpactEvent로 사유를 전한다. 계약 변경 없음 | OPN-038, DEC-046, 사용자 답변: "제안안대로 확정" | Confirmed |
| DEC-049 | 엔티티당 재머는 1개다. 2개 이상이면 시나리오 오류로 거부한다. `JamZoneEvent.owner`는 엔티티 ID로 유지한다 | OPN-039, DEC-009, 사용자 답변: "제안안대로 확정" | Confirmed |
| DEC-050 | 시나리오에 정의하는 엔티티 ID는 25자 이하로 제한한다. 무장 ID `wpn-<shooter>-NN`이 엔티티 ID 상한 32자 안에 들게 한다 | OPN-040, DEC-046, 사용자 답변: "제안안대로 확정" | Confirmed |
| DEC-051 | Agent 런타임이 기체의 `*Activity`(SensorActivity·JammerActivity·StrikeActivity)를 변화 시와 1 Hz로 GCS에 자동 보고한다. 보고는 Datalink를 거쳐 `swarm/<gcs>/rx/ms/<Msg>`로 도달하며 MA 구현과 무관하다. UI는 `onboard/**`를 구독하지 않는다 | OPN-041, QA-020, DEC-008, DEC-013, 사용자 답변: "Agent 자동 보고" | Confirmed |
| DEC-052 | Core는 활성 재밍 구역(JamZoneEvent)을 변화 시와 1 s 주기로 다시 발행한다. 수신 측은 owner 기준으로 멱등 처리한다. 키·메시지 변경 없음 | OPN-042, QA-021, DEC-009, 사용자 답변: "1 s 주기 재발행" | Confirmed |
| DEC-053 | 한반도 DEM은 Copernicus GLO-90 공개 자료를 원본 분해능(3″, 약 90 m)으로 쓴다(int16, 약 150 MB). DEC-016의 "저해상도"를 대체한다. 같은 자료를 Core 지면 판정·가시선과 UI 지형에 쓴다(DEC-004). 자료는 저장소 밖 `data/`(Git 미포함)에 두고 내려받기·변환 스크립트만 커밋한다 | OPN-043, QA-022, DEC-016, DEC-004, 사용자 답변: "Copernicus GLO-90", "한반도 지형 데이터는 분해능이 더 높은 것으로 변경", "GLO-90 원본 90 m" | Confirmed |
| DEC-054 | lockstep rx 불변식: Datalink가 틱 k에서 내는 rx는 `rx_time_us >= T_k`(틱 k의 sim_time)이다. 표본 지연이 0이거나 처리량 상한으로 이월된 송신도 도착 시각 하한을 T_k로 둔다. 그래서 DEC-045의 "틱 f에서 `rx_time <= T(f-1)`만 소비"가 벽시계와 무관하게 결정적이다 | OPN-044, QA-019, DEC-044, DEC-045, 사용자 답변: "Datalink 도착 하한" | Confirmed |
| DEC-055 | 재밍 판정은 수신단 기준만 쓴다(DEC-028 유지). 구역 안 송신자가 구역 밖 수신자에게 보내는 메시지는 손실되지 않는다. 구역 안 기체는 GCS 명령을 받지 못하고 상태 보고는 GCS에 도착한다 | OPN-045, DEC-028, 사용자 답변: "현행 유지" | Confirmed |
| DEC-056 | 임무장비 상태 변화 보고(DEC-051)는 (메시지, payload_id)별로 최대 빈도를 둔다. 기본 10 Hz이며 Agent 런타임 설정으로 바꿀 수 있다. 1 Hz 전체 보고는 유지한다. 제한으로 미룬 변화는 다음 허용 시점에 최신 값으로 보낸다 | OPN-046, QA O-4, DEC-051, 사용자 답변: "10Hz 으로 하고, 이는 변경할 수 있도록 해줘." | Confirmed |
| DEC-057 | UI 지도는 오프라인 고해상도로 한다. 영상은 EOX Sentinel-2 cloudless 최신판(10 m, CC BY-NC-SA 4.0, 비상업 연구용, 출처 표기)을 한반도 전역(33–43°N, 124–131°E) z13(약 19 m/px)까지 받는다. 지형은 DEC-053의 GLO-90을 Cesium 지형 타일로 변환한다. 자료는 `data/tiles/`(Git 미포함)에 두고 받기·변환 스크립트만 커밋한다 | OPN-047, DEC-004, DEC-053, 사용자 답변: "지도 해상도를 고해상도로 변경", "Sentinel-2 cloudless 최신", "z13, 약 19 m/px" | Confirmed (영상 출처는 Superseded by DEC-058) |
| DEC-058 | UI 지도 영상 출처는 Copernicus Data Space Ecosystem의 Sentinel-2 분기 cloudless 모자이크(10 m, B04/B03/B02)로 한다. 한반도 전역(33–43°N, 124–131°E)을 z13 타일로 만들어 `data/tiles/imagery`에 둔다. 출처 표기는 Copernicus Sentinel 데이터 법적 고지를 따른다. 범위·확대 수준·지형은 DEC-057을 유지한다 | OPN-048, DEC-057, 사용자 답변: "Copernicus 공개 모자이크" | Superseded by DEC-059 |
| DEC-059 | UI 지도 영상은 계정 없이 받을 수 있는 AWS 공개 Sentinel-2 L2A 장면(B04/B03/B02, COG)에서 구름이 적은 화소를 골라 자체 합성한다. 같은 Copernicus Sentinel 데이터이므로 출처 표기는 Copernicus 법적 고지를 따른다. 범위·z13·지형은 DEC-057을 유지한다 | OPN-049, DEC-058, 사용자 답변: "공개 AWS L2A로 자체 모자이크" | Confirmed |
| DEC-060 | DEM 지형에서 공중 엔티티의 시작 고도가 그 위치 지형보다 낮으면 Core는 시나리오 적재 때 엔티티·고도·지형 높이를 경고로 남기고, 실행을 계속하면 시작 프레임에 kill(cause=ground)로 처리한다. 지상 엔티티는 제외한다 | OPN-050, DEC-053, QA-024, 사용자 답변: "시나리오 적재 때 경고 메시지를 띄우고 그래도 시작하겠다면 시작 프레임에 kill 으로 처리하자." | Confirmed |
| DEC-061 | `--terrain-flat`과 `--terrain-dem`을 함께 주면 Core는 DEM을 쓰고 평지 값을 무시한다는 경고를 남긴다(거부하지 않는다) | OPN-051, DEC-053, QA-025, 사용자 답변: "DEM 우선 + 경고" | Confirmed |
| DEC-062 | Datalink 재시작 직후 다음 재밍 구역 재발행까지(DEC-052, 최대 1 s) 구역 안 수신이 전달되는 것을 허용한다 | OPN-052, DEC-052, O-6, 사용자 답변: "현행 유지" | Confirmed |
| DEC-063 | `StrikeActivity` 변화 보고(DEC-051·056)의 키를 (메시지, payload_id, weapon_entity)로 나눈다. 빈 `weapon_entity`는 그대로 한 키로 쓴다. 종료 상태(IMPACT·MISSED·REJECTED)를 한 번 보낸 무장 키는 1 Hz 전체 보고에서 뺀다. 근거: 메시지가 무장 단위(`weapon_entity`)라 스테이션 단위 키는 같은 프레임·상한 안의 다른 무장 상태를 덮는다(QA-026). 종료 키 제거로 전체 보고 크기가 비행 중 무장 수로 묶인다 | OPN-053, QA-026, D-23, DEC-051, DEC-056, 사용자 답변: "무장별 키로 분리" | Confirmed |
| DEC-064 | 표적 지정 무장은 비행 중에도 프레임마다 탐색기와 표적 사이의 DEM 가시선(DEC-018과 같은 판정)을 본다. 가시선이 끊기면 락을 풀고 마지막으로 본 표적 위치로 좌표 유도하며, 다시 보이고 탐색기 FOV·거리 안이면 재획득한다. 조준점 발사는 좌표 유도이므로 가시선을 보지 않는다. 근거: 저고도 지형 은폐가 군집 알고리즘 평가에 의미를 갖고, 비행 중 무장 수만큼의 계산은 감당할 수 있다 | OPN-054, QA D-24, TC-QA-060, DEC-018, DEC-019, 사용자 답변: "비행 중 가시선 반영" | Confirmed |
| DEC-065 | 비행 중 유도 객체의 상태(따라가기·가시선 상실·좌표 유도)와 유도 지점은 버스로 보고하지 않는다. 계약은 0.13.0을 유지한다. 근거: 이 보고가 필요한 REQ가 없고, QA는 truth 궤적 재계산으로 상태를 프레임 단위로 판정했다(TC-QA-065~068). UI·알고리즘이 필요해지면 새 OPN으로 다시 연다 | OPN-055, QA D-25, IMP-PAY-008, 사용자 답변: "보고하지 않음" | Confirmed |
| DEC-066 | 조준점 발사도 조준점이 발사 기체 기준 탐색 FOV 안에 있어야 발사한다. 벗어나면 REJECTED(reason `out_of_fov`)를 낸다. 근거: 기수에서 크게 벗어난 조준점은 비례항법으로 돌지 않아 유도 객체가 직진한다(QA O-10). 표적 지정 발사와 같은 규칙이 되고 유도 식은 바뀌지 않는다 | OPN-056, QA O-10, DEC-019, 사용자 답변: "FOV 밖이면 거부" | Confirmed |
| DEC-067 | `StrikeActivity`의 IMPACT는 유도 객체의 도달(근접 신관·지면 교차)만 뜻한다. 파괴 효과는 `truth/event/kill`로 판단한다. 비행 중 목표 엔티티가 사라지면 마지막 위치로 좌표 유도하고 IMPACT로 끝나는 현행 동작을 유지한다 | OPN-057, QA O-11, DEC-012, DEC-064, 사용자 답변: "현행 유지·계약 명시" | Confirmed |
| DEC-068 | P6 Gateway(WP9, `gateway/`, Python)는 단계적 양방향으로 만든다. 1단계는 GCS 쪽에서 받은 VI·C2·P2P·MS 상태를 STD 메시지로 바꿔 LA-CAL로 내보낸다. 2단계는 외부 C2 명령(STD)을 받아 내부 메시지로 바꾼다. Gateway는 지상 참여자이며 기체와의 교환은 모두 Datalink를 거친다. `truth/**`와 `onboard/**`는 쓰지 않는다. 외부로는 STD만 내보낸다(DEC-014) | OPN-058, PRP-STD-002, DEC-002, DEC-013, DEC-014, 사용자 답변: "단계적 양방향" | Confirmed |
| DEC-069 | LA-CAL 클라이언트는 agra_lacal 저장소를 git submodule `third_party/agra_lacal`로 넣어 쓴다(커밋 고정). 서브모듈은 수정하지 않는다 | OPN-059, DEC-002, 사용자 답변: "git submodule" | Confirmed |
| DEC-070 | 매뉴얼의 알고리즘 플러그인 예제는 실행 가능한 예제 패키지로 둔다. 위치는 최상위 `examples/plugins/`(패키지 `swarm-plugin-examples`)이고 루트 uv 워크스페이스 멤버로 둔다. `swarm.ma`·`swarm.fa` entry point로 등록하고, 시험을 루트 `testpaths`에 넣는다. 매뉴얼 개발자 4~6장은 이 파일을 가리킨다. 근거: 외부 작성자가 자기 패키지를 만들어 등록하는 실제 경로를 그대로 보여 주고, API가 바뀌면 시험이 깨져 드러난다. `algorithms/`(WP3)는 고치지 않는다 | `docs/30_doc_plan.md` §9.2, DEC-003, 사용자 답변: "Runnable example package" | Confirmed |
| DEC-071 | Agent 런타임이 기체 VI 상태를 GCS에 자동 보고한다. `NavigationReport`는 주기(기본 1 Hz, CLI `--vi-report-hz`), `SystemStatus`·`FlightCommandStatus`는 변화 시, `FlightCapability`는 시작 시 1회 보낸다. 보고는 Datalink를 거쳐 `swarm/<gcs>/rx/vi/<Msg>`로 도달하며 MA 구현과 무관하다. 주기 설정은 DEC-051·DEC-056과 같이 Agent 런타임 설정으로 둔다 | OPN-064, QA D-26, DEC-051, DEC-013, 사용자 답변: "런타임이 보냄" | Confirmed |
| DEC-072 | 메시지 옵션 `repeated string uci_also`를 둔다. STD 메시지 하나가 `uci_name` 외의 UCI 메시지에도 대응할 수 있다. `NavigationReport`와 `PeerStatus`는 `uci_also = "MA_PositionReport"`로 위치·운동 상태를 함께 내보낸다. Gateway는 `uci_name`과 `uci_also` 각각에 변환기를 둔다 | OPN-060, WP9 CR-GW-001, DEC-013, DEC-014, 사용자 답변: "여러 UCI 대응" | Confirmed |
| DEC-073 | Core가 기체마다 `onboard/<id>/SystemStatus`를 발행한다. health·subsystems는 활성 고장(DEC-047)에서, energy_frac는 동역학 상태에서 만든다. 값이 바뀔 때와 1 Hz(모의 시간)로 낸다. Agent 런타임이 이를 GCS에 변화 보고한다(DEC-071) | OPN-065, DEC-047, DEC-071, 사용자 답변: "Core가 발행" | Confirmed |
| DEC-074 | 로드맵 P6(A-GRA Gateway)을 완료로 판정한다. 완료 기준 "VI·C2·P2P 주요 상호작용을 agra_lacal과 교환"은 통합 실행에서 확인했다(TC-QA-069~074, 078~084). 다음은 P6 완료 판정에 넣지 않고 미결로 둔다: OPN-061(승인 왕복), OPN-062(위치가 필요한 외부 작업), OPN-063(GCS 키 발행자 구분), 발신 코드가 없는 UCI 4종(ApprovalRequest, LeaderUpdate, MA_Entity, StoreLoadout), D-28, O-16, O-19 | `docs/21_qa_report.md` §24.12, DEC-068, DEC-071~073, 사용자 답변: "Mark complete" | Confirmed |
| DEC-075 | `ApprovalResponse`를 STD로 바꾸고 `uci_name = "MA_ApprovalRequestStatus"`를 단다. Gateway는 외부 승인 응답을 받아 `swarm/<gcs>/tx/c2/ApprovalResponse`로 보낸다. 시뮬레이터가 승인 요청을 내는 경로는 이 결정에 넣지 않는다 | OPN-061, WP9 CR-GW-002, DEC-014, DEC-068, 사용자 답변: "STD로 변경" | Confirmed |
| DEC-076 | Gateway 2단계에 임무 계획 수신을 더한다. 외부 `MA_MissionPlan`·`MA_RoutePlan`(STD)을 내부 `MissionPlan`·`RoutePlan`으로 바꿔 `swarm/<gcs>/tx/mp/<Msg>`로 보낸다. 위치가 필요한 외부 작업은 이 경로로 받는다. `MA_TaskCommand`의 임시 규칙(CapabilityID Label, hold·return_to_base·취소)은 유지한다. Agent는 기존 MP 포트로 받는다 | OPN-062, WP9 CR-GW-003, DEC-068, DEC-013, 사용자 답변: "지금 MP 연동" | Confirmed |
| DEC-077 | `LinkEnvelope`에 `publisher`(발행 참여자 ID)를 더한다. 한 엔티티의 `tx` 키에 발행자가 여럿이면 각 발행자가 채우고, `header.seq`는 발행자·키별로 매긴다. Datalink는 그대로 전달하고 Logger는 봉투째 기록한다. 키 구조는 바꾸지 않는다 | OPN-063, WP9 CR-GW-005, QA O-14, DEC-068, 사용자 답변: "헤더에 발행자 ID" | Confirmed |
| DEC-078 | GCS 링크 상실 판단과 행동. (1) 지상→기체 주기 메시지가 없으므로 `GcsHeartbeat`(EXT, C2)를 둔다. (2) Datalink가 GCS마다 통제 기체로 모의 시간 1 Hz(CLI 변경 가능)로 발생시키고 일반 메시지와 같은 링크 판정을 적용한다. 송신 개수 장벽(DEC-044)을 쓰지 않아 lockstep 결정성이 유지되고 UI 없이도 동작한다. (3) MA는 C2 포트의 Heartbeat로만 판단한다. 첫 수신 후 감시, 타임아웃 기본 5 s. (4) 정책 3가지: `HOLD_UNTIL_COMMAND`(기본. 제자리 선회, 복구 뒤에도 새 명령까지 유지), `RESUME_ON_RECOVERY`(제자리 선회, 복구 시 작업 재개), `CONTINUE`(상실·복구와 무관하게 지속). 작업마다 `TaskCommand.lost_link_policy`로 정하고 없으면 MA 변수를 따른다. 사용자 MA 플러그인은 자기 행동을 정의할 수 있다. 계약 0.16.0 | OPN-066, REQ-LNK-003, DEC-013, DEC-014, DEC-044, docs/00_proposal.md §3, 사용자 답변: "Heartbeat 같은 것을 보내는게 있을 것 같은데", "제자리 선회 대기", "기본은 선회 유지로 하고, 특정 임무에 따라서 이전 작업을 재개하거나 두절/링크 복구에 상관없이 임무를 지속" | Confirmed |
| DEC-079 | 로드맵 P1은 기준 3항목(3-DoF 편대 기본 알고리즘, Traffic Monitor 기본 화면, 가속 벤치마크)에 더해 성능 개선까지 끝나야 완료로 판정한다. 측정값(3-DoF 100대 0.97배속, flocking 100대 0.45배속, docs/21_qa_report.md §10.4)은 REQ-PRF-002 목표(3-DoF 100대 ≥10배)에 못 미친다. 개선 범위와 도달 수치는 병목 측정 뒤 OPN-067에서 정한다 | OPN-067, REQ-PRF-002, 사용자 답변: "성능 개선까지 해야 완료" | Confirmed |
| DEC-080 | P1 성능 개선의 방향. (1) 항법·제어 메시지를 기체별에서 프레임당 일괄로 바꾸고 기본 FA를 C++로 옮긴다. 측정 추정은 3-DoF 100대 약 11배(8~13, P 코어 고정, 구현 전 추정)다. (2) 판정 대상은 3-DoF 100대 waypoint이고 flocking은 P1 완료 조건에서 뺀다. flocking 값(0.27배, P 고정 0.45배)은 REQ-PRF-002 미충족 별도 과제로 남긴다. (3) 완료 수치와 측정 조건은 구현 후 실측을 보고 정한다. Agent 분할(실측 2.76배 포화)은 우선순위를 낮춘다 | OPN-067, DEC-079, REQ-PRF-002, docs/21_qa_report.md §29, 사용자 답변: "일괄화 + FA C++", "P1 완료 조건에서 제외", "구현 후 실측 보고 결정" | Confirmed. FA C++ 이전과 완료 수치는 Superseded by DEC-082 |
| DEC-081 | 성능 개선 1단계. Core의 기체별 `onboard/<id>/NavigationReport`와 Agent의 기체별 `onboard/<id>/ControlOutput`을 프레임당 일괄 메시지로 대체한다. `onboard_batch/NavigationBatch`(Core → Agent, 프레임당 1건), `onboard_batch/ControlBatch/<participant>`(Agent → Core, 프레임·참여자당 1건). Python FA도 같은 경로를 쓴다. 전체 기체 항법을 담으므로 `onboard_batch/`는 MA 금지 접두사다(DEC-013). 일괄화 후 실측하고 FA C++ 위치는 그 값으로 OPN-068에서 정한다. 계약 0.17.0 | DEC-080, OPN-067, DEC-013, docs/21_qa_report.md §29.7 | Confirmed |
| DEC-082 | P1 성능 개선의 범위와 완료 수치. (1) 기본 FA의 C++ 이전은 보류한다. 일괄화(DEC-081)만으로 3-DoF 100대 waypoint가 1.04배에서 10.21배가 됐고, FA C++의 추가 이득은 약 1.25배(구현 전 추정 약 12.6배)다. FA C++가 다시 필요해지면 새 OPN을 연다. (2) P1 완료 수치는 3-DoF 100대 waypoint, lockstep 최대 배속, Logger 켬에서 10배 이상이다. 실측 9.05배로 아직 미달이다. 충족 수단은 Agent 2분할(Logger 끔 12.39배, Logger 켬 미측정)을 우선 측정해 정한다. flocking은 계속 제외한다 | OPN-068, DEC-079, DEC-080, DEC-081, REQ-PRF-002, docs/21_qa_report.md §31, 사용자 답변: "FA C++ 보류", "Logger 켬 ≥10배" | Confirmed |
| DEC-083 | Python 버스 구독의 순서 보존. zenoh-python 기본값은 구독마다 다른 스레드에서 콜백을 불러, 같은 링크로 온 메시지도 구독이 다르면 큐에 들어가는 순서가 바뀐다. 일괄화(DEC-081)로 기체별 `onboard/<id>/*` 구독이 사실상의 순서 장벽 역할을 잃어 lockstep 입력 지연 경고(D-33)가 재발했다. `Bus.subscribe`에 `ordered` 선택 인자를 두고, ZenohBus는 `ordered=True`면 수신 스레드에서 바로 콜백을 부른다(C++ 버스와 같은 동작). Agent 런타임만 쓰고 기본값은 바꾸지 않는다. 직접 콜백은 WP3 측정에서 경고 0/21 실행, 3-DoF 100대 프레임 비용 +2~6%다. DEC-043의 링크 순서 전제를 Python 수신 측에서 지키는 보완이다. 계약 0.18.0 | D-33, DEC-043, DEC-005, DEC-039, DEC-081, docs/21_qa_report.md §31.8 | Confirmed |
| DEC-084 | P1 성능 판정 구성과 `link/state` 분산. (1) P1 완료 판정(DEC-082의 Logger 켬 ≥10배)은 Agent 1개 구성으로 한다. (2) Datalink는 `link/state`를 주기마다 전 쌍(100대 약 4,700건)을 한 프레임에 내지 않고 주기 안의 프레임에 나눠 낸다. 쌍마다 주기당 1건, 쌍의 발행 프레임은 모의 시간과 쌍 순서로 정해 실행마다 같다. 메시지 형식과 키는 그대로다. QA 24차에서 Logger 비용 0.30~0.39 ms의 대부분이 이 몰림(O-38)에서 왔고, `link/state`를 끄면 Logger 켬 11.7~12.8배(Agent 분할)였다. 분산은 총 발행량을 줄이지 않으므로 10배 도달은 구현 뒤 실측으로 판정하고, 모자라면 다른 수단을 사용자에게 확인한다. 계약 0.19.0 | DEC-082, DEC-083, O-38, REQ-PRF-002, 사용자 답변: "여러 프레임에 분산", "Agent 1개로 판정" | Confirmed |
| DEC-085 | 로드맵 P2(GCS 재밍, 개별 기체 두절, 링크 상실 행동 시연)를 완료로 판정한다. 근거: GCS Heartbeat와 링크 상실 정책 3종(DEC-078) 구현, 실스택 판정 TC-QA-119~126 통과(docs/21_qa_report.md §30), D-32 실스택 재시험 통과, 일괄화 뒤 회귀 TC-QA-130 통과, D-33 해소(TC-QA-132 재판정 통과, DEC-083). 남은 관찰 O-34(전면 차단 중 GCS가 상실 상태를 모름), O-36(RESUME의 재밍 경계 반복), O-37(한 기체의 선회가 무리·편대에 주는 영향)과 미확인 항목(realtime·free-run, Gateway·UI로 정책 지정)은 후속 개선 대상으로 남기며 P2 기준에는 포함하지 않는다 | DEC-078, DEC-083, REQ-LNK-003, docs/00_proposal.md 로드맵, docs/21_qa_report.md §30·§31·§32 | Confirmed |
| DEC-086 | P1 미달분(Agent 1개 Logger 켬 긴 창 8.45배, 2.37 ms, 0.37 ms 부족) 충족 수단. (1) 메시지 의미와 기록 범위를 바꾸지 않고 총비용을 줄이는 수단부터 한다: Datalink `link/state` 계산·직렬화 비용 축소(WP4), Agent 1 Hz 일(`SystemStatus` 발행, Heartbeat 처리) 계측과 비용 축소(WP3), Logger 수신·기록 경로 비용 축소(WP7). (2) 판정은 QA 긴 창, 서로 다른 시간대 2묶음, 6회 이상 중앙값, 같은 실행의 Logger 끔 짝 값을 함께 기록한다. (3) 그래도 미달이면 Logger 기록 범위, `link/state` 주기, FA C++ 같은 의미·범위 변경을 사용자에게 묻는다. 근거: 분산(DEC-084)은 몰림만 펴고 총비용을 줄이지 않았다(docs/21_qa_report.md §33.4~33.5) | DEC-082, DEC-084, REQ-PRF-002, TC-QA-143~145, 사용자 지시 "마저 진행해줘" | Confirmed |
| DEC-087 | 로드맵 P1(3-DoF 100대 성능)을 완료로 판정한다. 근거: DEC-082·084·086 판정 구성(3-DoF 100대 waypoint, lockstep 최대 배속, Agent 1개, Logger 켬, 긴 창 7,500 프레임, 서로 다른 시간대 2묶음 6회 중앙값)에서 12.43배(1.61 ms), 교차 확인 P 고정 12.27배, 같은 실행 Logger 끔 13.52배. 바이트 동일, D-33 경고 0건, Agent 2분할 회귀 통과(TC-QA-148~154, docs/21_qa_report.md §34). 남은 관찰: E 코어 배치(O-42)로 한 번 실행은 10배 아래로 떨어질 수 있다. 성능 회귀 판정은 DEC-086(2)의 방식을 계속 쓴다. FA C++(DEC-082), 버스 `declare_publisher`, Datalink 와일드카드 구독은 필요해지면 새 OPN으로 연다 | DEC-079, DEC-082, DEC-084, DEC-086, REQ-PRF-002, TC-QA-148~154 | Confirmed |
| DEC-088 | Gateway 변환기만 있고 시뮬레이터 송신자가 없는 A-GRA 메시지 4종(`ApprovalRequest`, `LeaderUpdate`, `MA_Entity`, `StoreLoadout`)의 시뮬레이터 송신을 지금 구현한다. 송신자는 기체 계층 경계(DEC-013)를 따른다: MA가 L1 포트로 내고 Agent가 데이터링크로 보낸다. 기존 proto(c2·p2p·ms)를 쓰고 계약은 바꾸지 않는다. 완료 판정은 agra_lacal과의 통합 교환 시험이다 | D-26, DEC-074, docs/21_qa_report.md §35.6 Q1, 사용자 답변 "지금 구현" | Confirmed |
| DEC-089 | 변화 보고(DEC-071)의 복구 규칙. Agent는 기체의 GCS 링크가 끊겼다 복구되면 그 기체의 현재 보고 상태(SystemStatus 등 변화 보고 키 전체)를 한 번 다시 보낸다. Gateway는 키별 마지막 값을 들고 있다가 늦게 붙은 외부 시스템에 넘긴다. 평소 보고량은 늘리지 않는다 | O-16, O-19, DEC-071, DEC-078, docs/21_qa_report.md §35.6 Q2, 사용자 답변 "링크 복구 시 재송신" | Confirmed |
| DEC-090 | 외부 A-GRA 상태 표현은 공개 XSD enum을 그대로 따른다. EXECUTING·COMPLETED는 외부에 ACCEPTED로 보이고, 수행·완료는 상태 보고에서 읽는다. 표준 밖 확장 필드는 쓰지 않는다 | O-17, docs/21_qa_report.md §35.6 Q3, 사용자 답변 "그대로 둠" | Confirmed |
| DEC-091 | 브라우저 클라이언트의 브리지 주소 쿼리 이름은 `bridge=`로 통일한다. Traffic Monitor의 `url=`은 별칭으로 남긴다 | D-15, DEC-027, docs/21_qa_report.md §35.6 Q4, 사용자 답변 "bridge=로 통일" | Confirmed |
| DEC-092 | 표준 적용(UCI·A-GRA·OMS/CAL·AMS-GRA)을 자체 점검 도구로 확인한다. 점검 기준은 `docs/44_standards_conformance.md`(C1~C7), 도구는 `qa/conformance/`, 결과는 `docs/45_standards_report.md`로 남긴다. AMS-GRA는 준수가 아니라 개념 차용으로 판정한다. 공식 적합성 시험을 대신하지 않는다 | REQ-STD-001, DEC-013, DEC-090, 사용자 요청(검증 문서·도구·보고서) | Confirmed |
| DEC-093 | AMS-GRA는 개념 차용을 유지하고 준수로 바꾸지 않는다. 요구별 적용성 표(`docs/46_amsgra_applicability.md`)로 범위를 보인다(해당·부분·해당없음과 근거). 하드웨어 MPU, 보안·사이버·암호, MPU 납품·인증 산출물, 실시간 시각 동기, AMS-GRA 고유 버스·API 요구는 해당없음으로 둔다 | REQ-STD-001, DEC-092, 사용자: "차용 유지+적용성 표" | Confirmed |
| DEC-094 | 표준 점검 C1에서 GCS 경계를 넘지 않는 STD 메시지(기체 안 MA↔장비·FA, `onboard/**`로만 오감)는 "Gateway 범위 밖(기체 내부)"으로 표시하고 변환기 없음을 실패로 보지 않는다. STD 표시는 UCI 메시지 대응을 뜻하고 Gateway 송출을 뜻하지 않는다 | QA D-38, DEC-092, 사용자 답변 "기체 내부로 분류" | Confirmed |
| DEC-095 | 표준 점검은 실행마다 이력을 남긴다. 도구가 실행 기록(대상 커밋, 계약 버전, agra_lacal 커밋, 기준 문서 커밋, 도구 커밋, 시드, 항목별 판정·핵심 수치·발견 ID)을 `qa/conformance/history.jsonl`에 덧붙이고, 이를 읽어 `docs/47_conformance_history.md`(실행 이력, 점검 조건 변경 이력, 발견 추적)를 만든다. 이력 행은 고치거나 지우지 않는다 | DEC-092, 사용자 요청(점검 조건·결과의 커밋별 이력표) | Confirmed |
| DEC-096 | Gateway는 `sim/ctrl/scenario`를 읽기만 하는 구독자다. 외부 명령이 가리키는 기체의 존재는 시나리오의 UAV 엔티티와 그 GCS가 받은 보고로 판단하고 truth는 쓰지 않는다. 계약 §3.2 키 표 문구 정정이며 계약 버전은 바꾸지 않는다 | OPN-069, QA D-35, DEC-013, DEC-068 | Confirmed |
| DEC-097 | 외부 `MA_*CommandStatus`는 공개 UCI Command-2 상태 기계를 따른다. `CommandProcessingState`의 ACCEPTED·REJECTED·CANCELED는 끝 상태이고, 첫 보고는 RECEIVED 없이 끝 상태여도 된다. Gateway는 한 CommandID에 끝 상태를 보낸 뒤 그 ID의 상태를 더 보내지 않는다(내부의 이후 EXECUTING·COMPLETED·CANCELLED·FAILED는 외부 명령 상태로 내지 않음). 내부 `FlightCommandStatus`는 접수 전에 대체된 명령의 첫 보고 CANCELLED를 허용한다. 수행 상태를 `MA_FlightActivity`로 내는 것은 이 결정의 범위 밖이다 | QA O-47, DEC-090, 공개 A-GRA 6.0a XSD `CommandProcessingStateEnum` 주석, UCI 2.5 설계 규격 Command-2(§5.1.1)·NIS §4.6, 사용자 답변 "표준대로 둘 다 적용" | Confirmed |
| DEC-098 | 모의 시각 0의 UTC(기준 시각)를 시나리오에 둔다. `RunSpec.epoch_utc_us`(시나리오 JSON `run.epoch_utc`, ISO 8601)이고, 비어 있으면 Core가 적재 때 벽시계 UTC로 채워 `sim/ctrl/scenario`로 알린다. 모든 참여자는 UTC = 기준 시각 + `sim_time_us`로 쓴다. 명시 재정의가 시나리오 값보다, 시나리오 값이 첫 메시지 기준보다 앞선다. 계약 0.20.0 | OPN-070, QA D-36, DEC-005, DEC-096, 사용자 답변 "시나리오에 필드 추가" | Confirmed |
| DEC-099 | A-GRA MA L1의 DDS 요구(MA-L1-009~012·025)에 맞춘 미들웨어 변경은 보류한다. DEC-002(Zenoh만 사용)를 유지한다. 공식 L1 준수 문서·자동 시험 도구와 DDS 토픽·QoS 규칙을 입수하면 다시 연다. 그때는 `open_bus`에 DDS 백엔드를 추가해 MA L1 포트만 DDS로 여는 안(OPN-071 B)부터 검토한다 | OPN-071, DEC-002, DEC-026, docs/44 §4, 사용자 답변 "보류" | Confirmed |
| DEC-100 | Agent 런타임은 맡은 기체마다 `swarm/<eid>/rx/**`와 `onboard/<eid>/<msg>`를 따로 구독한다. 엔티티 자리 와일드카드 구독(IMP-AGT-043)은 쓰지 않는다. 실제 기체는 물리적으로 분리된 수신 형상을 갖고 멀티캐스트·메시 네트워크에서 자기 앞 수신만 받으므로 시뮬레이션도 기체별 수신 형상을 유지한다. 성능은 DEC-086(2) 방식으로 다시 판정하고, 미달이면 의미를 바꾸지 않는 비용 축소부터 한 뒤 사용자에게 묻는다 | OPN-072, QA O-49, DEC-044, DEC-086, 사용자 답변 "기체별 구독 필요" | Confirmed |
| DEC-101 | (1) Agent 런타임은 GCS 링크 상실 판정 뒤 Heartbeat를 다시 받아 복구로 판정하면 현재 `FlightCommandStatus`와 진행 중인 작업의 `TaskStatus`를 GCS에 한 번 다시 보낸다. DEC-071 변화 보고의 예외다. (2) 기본 MA의 복구 판정은 Heartbeat 재수신 뒤 MA 변수 `lost_link_recover_hold_s`(기본 5 s, 모의 시간, 시나리오에서 재정의) 동안 다시 상실로 판정되지 않아야 확정한다. 확정 전에는 상실 행동을 유지한다 | OPN-073, QA O-34·O-36, DEC-071, DEC-078, 사용자 답변 "둘 다 고침" | Confirmed |
| DEC-102 | Datalink는 같은 (송신, 수신, 인터페이스) 링크 안에서 송신 순서대로 전달한다. 지연 표본이 앞 메시지보다 짧아도 rx 시각은 같은 링크 직전 rx 시각보다 앞서지 않는다(rx_time = max(표본 rx_time, 직전 rx_time)). lockstep·realtime 모두 적용한다 | OPN-074, QA O-46, DEC-040, DEC-054, 사용자 답변 "링크별 순서 보장" | Confirmed |
| DEC-103 | 승인 흐름 시험용 최소 MA를 `algorithms`에 둔다(WP3). 작업이 승인을 요구하면 `ApprovalRequest`를 보내고 승인 `ApprovalResponse`를 받은 뒤에만 발사 명령을 낸다. 거부·시간 초과면 내지 않고 작업을 끝 상태로 보고한다. 시험·데모 전용이며 기본 MA로 지정하지 않는다 | OPN-075, QA O-2, DEC-075, DEC-088, 사용자 답변 "시험용 MA 추가" | Confirmed |
| DEC-104 | 좌표 변환(`geo`)과 경로 추종 도구(`racetrack`)를 플러그인 API `swarm_api.geo`·`swarm_api.racetrack`으로 공개한다. 내장 MA와 Agent 런타임은 이 모듈을 쓰고, 플러그인은 `swarm_agent` 내부 모듈을 import하지 않는다. 버스·truth·Core 접근은 들어가지 않는다 | OPN-076, QA O-48, DEC-013, 사용자 답변 "플러그인 API에 포함" | Confirmed |
| DEC-105 | DEC-101(2)의 복구 확정 조건을 보강한다. 기본 MA는 Heartbeat 재수신 뒤 `lost_link_recover_hold_s`(기본 5 s) 동안 Heartbeat 간격이 MA 변수 `lost_link_recover_gap_s`(기본 2 s, 모의 시간) 이하로 이어져야 복구로 확정한다. 간격이 넘으면 대기를 버리고 상실 행동을 유지한다. DEC-101(1) 런타임 재보고는 Heartbeat 재수신 직후 나가며 MA 확정과 시점이 다를 수 있다 | OPN-078, QA O-51, DEC-101, DEC-078 | Confirmed |
| DEC-106 | 기본 MA의 MS 임무 수행(계약 변경 없음). 공용 부품 `PayloadTasker`(algorithms common)를 waypoint와 formation 리더가 쓴다. flocking·hold는 적용하지 않고 `approval_demo`는 시험용으로 둔다. (1) 센서: Track·SearchArea·Strike 수행 중 자기 camera 페이로드에 `SensorCommand`(PO_Command, enable, pointing은 표적 `track_entity` 또는 영역 중심 `geo_point`)를 내고 작업이 끝나면 끈다. (2) 표적 위치는 자기 MS `Detection`과 P2P로 받은 `TrackShare`(MA_Entity)만 쓴다(DEC-013). (3) Track: 표적 위치 둘레 `track_standoff_m`(기본 1500 m)으로 선회하며 갱신한다. 위치를 모르면 제자리 선회로 찾고, `track_acquire_timeout_s`(기본 60 s) 안에 못 찾으면 FAILED(target not found)다. 갱신이 `track_lost_s`(기본 30 s)를 넘으면 FAILED(target lost)다. 취소·선점 전에는 끝나지 않는다. (4) Jam: 영역 중심을 영역 반경(없으면 `hold_radius_m`)으로 선회하고, 원 위에 들면 `JammerCommand`(EA_Command, radius_m 0 = 프로파일)를 켜고 EXECUTING이다. `duration_s` > 0이면 그 뒤 끄고 COMPLETED이고, 0이면 취소까지 유지한다. 취소·선점 때 끈다. (5) Strike: 표적 위치(aim_point 우선, 다음으로 탐지·공유)로 접근해 `strike_range_m`(기본 3000 m) 안에 들면 교전 기준(hostile_sides, weapons_free, no_strike)을 확인한다. 어긋나면 REJECTED(사유)다. 승인은 TaskTracker(DEC-088)를 따른다. 스테이션 선택과 결과 처리는 IMP-AGT-056과 같다. 정밀 교전 범위(MA_WEZ)는 OPN-084다. (6) 링크 상실 선회 중에는 발사하지 않는다. 재밍·센서는 정책이 continue일 때만 유지하고 그 밖에는 끈다. (7) lockstep 결정성을 유지한다 | OPN-079, DEC-013, DEC-018, DEC-019, DEC-067, DEC-078, DEC-088, DEC-103 | Confirmed |
| DEC-107 | 재밍 판정에서 재머 소유 기체의 수신은 면제한다. 수신 엔티티가 재밍 영역 안이어도 그 영역의 `JamZoneEvent.owner`가 수신 엔티티 자신이면 그 영역으로는 손실이 아니다. 다른 기체·GCS는 진영과 관계없이 DEC-028대로 판정한다. 링크 상태(`link/state`)의 jammed도 같은 규칙으로 양쪽을 본다. 계약 변경은 없다. DEC-028을 구체화한다 | OPN-089, DEC-028, DEC-049, DEC-106, 사용자 답변: "소유 기체만 면제" | Confirmed |
| DEC-108 | OPN-077은 (B) 발행 쪽 `declare_publisher` 캐시(IMP-API-025)로 처리한다. (A) 정확 키 구독은 채택하지 않는다. 근거: QA 38차(§47)에서 O-52가 해소되었다(1 Hz `report_activity` 5.06 → 0.94 ms). P1 판정 구성은 10.95배(1.826 ms)로 10배 조건을 지킨다. 짝 비교로 새 버스가 0.10 ms 빠르고 의미(순서·인코딩·혼잡 정책)는 같다. DEC-087 대비 남은 +0.217 ms는 Agent 밖 시간(O-43·O-44)으로 따로 본다. P1 측정 중에는 다른 세션의 무거운 작업을 멈춘다 | OPN-077, DEC-086, DEC-087, DEC-100, QA 37·38차 | Confirmed |
| DEC-109 | 늦게 붙은 참여자는 시나리오를 조회로 받는다(계약 0.24.0). (1) 버스 API에 조회를 더한다: `serve(keyexpr, handler)`(응답자, 반환 객체 해제로 멈춤)와 `get(keyexpr, timeout)`(timeout 안의 응답 목록, 응답자 없으면 빈 목록). C++ `swarm::Bus`, Python `Bus` 모두이고 memory·Zenoh 백엔드가 지원한다. (2) Core는 시나리오를 적재한 동안 `sim/ctrl/scenario`에 응답자를 두고 지금 적재된 `Scenario`(CLI 재정의를 반영한 발행본과 같은 내용) 한 건으로 답한다. 적재 전이면 답하지 않는다. (3) `sim/ctrl/scenario` 발행(DEC-037: 적재 직후·첫 틱 전 1초 주기)은 그대로 둔다. (4) 시나리오가 필요한 참여자가 시작 뒤 첫 틱 전에 발행을 받지 못할 수 있으면 시작 때 구독을 연 다음 조회한다. Gateway는 반드시 조회한다. 조회와 구독으로 같은 시나리오를 두 번 받을 수 있으므로 수신 측은 멱등 처리한다. (5) 실행 중 동적 참여 금지(DEC-037)는 lockstep에 한하며 이 결정이 바꾸지 않는다 | OPN-090, DEC-037, DEC-096, DEC-098, QA 38차 O-53, 사용자 답변: "Core queryable 조회" | Confirmed |
| DEC-110 | Gateway에 A-GRA 하네스용 두 번째 전송 백엔드를 지금 5.0a 하네스 기준으로 넣는다(WP9). STOMP 1.2 클라이언트(`/topic/<UCI 이름>` 구독·발행), 기존 변환기 결과의 UCI XML 직렬화와 XSD 검증, 봉투(DEC-111), UUID 32자 hex 변환, 플랫폼·C2 시스템 UUID 설정, SchemaVersion 설정(`005.0a.ASK`/`006.0.ASK`), 5.0a에 없는 메시지(`MA_NavigationReport`·`MA_Entity`) 송신 제외 목록, 시작·정지 신호 Ack(RequestID 그대로, NEW→COMPLETED, CANCEL→CANCELED)를 둔다. LA-CAL 백엔드와 같은 변환기를 쓰고 실행 때 하나를 고른다. 하네스보다 먼저 기동해 구독한다. 하네스 코드·XSD·이미지는 저장소에 넣지 않는다(OPN-094). 내부 버스(DEC-002)와 무관하다 | OPN-091, OPN-088, DEC-002, 사용자 답변: "지금 5.0a 기준" | Confirmed |
| DEC-111 | 외부 인터페이스(MA-C2) 메시지는 STOMP·LA-CAL 두 전송 경로 모두 봉투로 오간다. 수신은 `MA_RxDataPayload`의 `EncodedPayload`(내부 UCI XML 문서, 문자당 1바이트 xs:hexBinary)를 풀어 기존 변환기로 넘기고, 송신은 `MA_TxDataPayloadCommand`(내부 헤더 복사, 새 CommandID, CommandState NEW, Priority, MessageType, DestinationRouting, 필요하면 SpecificDestinationID)로 감싼다. 목적지 ID가 비었거나 우리 시스템 UUID를 포함할 때만 받는다. 봉투 안 문자열은 ASCII로 제한한다. 적합성 점검(docs/44)의 C2 형식 검증은 봉투와 내부 메시지를 모두 검증한다. 기체 간(MA-MA)은 Datalink를 거치는 내부 P2P이므로 해당하지 않는다 | OPN-085, DEC-110, DEC-096, 사용자 답변: "LA-CAL 경로에도" | Confirmed |
| DEC-112 | `QueryDataRequest`는 Gateway가 버스에서 받은 최근 상태(SystemStatus, MA_TaskStatus, MA_PositionReport, MA_RoutePlan 등 Gateway가 이미 내보내는 메시지의 기체별 최신 값)로 답하고 `QueryDataRequestStatus`를 보낸다. MA·런타임은 바꾸지 않는다. 답할 수 없는 조회 종류는 상태로 거부 사유를 보낸다. `MA_SystemNotification`은 낼 사건 목록을 정한 뒤 따로 결정한다(OPN-092 열어 둠) | OPN-092, DEC-013, DEC-096, 사용자 답변: "조회 응답 먼저" | Confirmed |
| DEC-113 | 기체 내부 인터페이스(MA-VI, MA-MS) 하네스 시험용 어댑터를 둔다. 시험 전용이고 기본으로 꺼져 있다. 켜면 지정한 기체 하나의 VI·MS 포트를 Agent 런타임이 `onboard/**` 대신 하네스 STOMP 버스로 보내고 받는다(하네스가 FA·MS 역할). MA는 지금처럼 L1 포트로만 통신하므로 MA 경계(DEC-013)는 바뀌지 않는다. UCI XML 직렬화는 DEC-110의 변환기를 같이 쓴다. DEC-110 뒤에 착수한다. C1의 기체 내부 표시(DEC-094)는 그대로 둔다 | OPN-093, DEC-013, DEC-094, DEC-110, 사용자 답변: "내부 시험 어댑터 추가" | Confirmed |
| DEC-114 | A-GRA 시험 하네스(릴리스 1.2.2.a, ASK 5.0a)는 저장소에 넣지 않고 재배포하지 않는다(코드·XSD·컨테이너 이미지·실행 로그 원본). 저장소에는 이름·릴리스·실행 구성·시드·건수와 우리 분석 결과만 적는다. 각 개발 환경에 로컬로 설치해 쓰고, QA 자동 시험은 로컬 설치가 있을 때만 하네스 단계를 돌리며 없으면 건너뜀으로 기록한다. 하네스 결과는 QA 판정(C1~C7)을 대신하지 않는다. 사용 하네스·범위·한계는 `docs/48_agra_test_harness.md`에 둔다 | OPN-094, OPN-088, DEC-110, 사용자 답변: "제공처 확인 불가, 갱신 없음", "A안으로 결정" | Confirmed |
| DEC-115 | P2P 리더 자동 재선출(계약 0.25.0): `p2p.proto`에 경량 Raft 투표 STD 메시지 `RaftVoteRequest`(`MA_RaftVoteRequest`), `RaftVoteResponse`(`MA_RaftVoteRequestStatus`), `RaftAppendEntries`(`MA_RaftAppendEntriesRequest`)를 추가한다(공개 6.0a XSD `ActionRequest-2` 패턴에 맞춰 `request_id`·`RequestProcessingState` 매핑 포함). `formation` MA는 현재 리더의 `PeerStatus`가 타임아웃(`leader_timeout_s`)되면 `term`을 올려 투표를 요청하고, 과반 득표로 새 리더가 되면 `LeaderUpdate`(DEC-088)를 방송한다. lockstep 결정성을 유지한다 | OPN-080, DEC-088, DEC-013, 사용자 답변: "경량 Raft 투표 STD proto 추가 + 자동 재선출" | Confirmed |
| DEC-116 | `SearchAreaTask` 탐색 패턴 및 다기체 영역 분할(계약 변경 없음): 기본 MA 공용 부품에 카메라 FOV·고도 기반 왕복(lawnmower) 탐색 경로 생성기를 추가한다. `assignees`가 여러 대이면 원·다각형 영역을 기체 수만큼 스트립으로 자동 분할 배정해 각 기체가 자기 분담 구역을 탐색한다 | OPN-081, DEC-018, DEC-106, 사용자 답변: "Lawnmower 탐색 패턴 + 다기체 자동 영역 분할" | Confirmed |
| DEC-117 | 수신 `TrackShare` 기반 공동 상황도(COP) 융합 및 자율 재배정(계약 변경 없음): 공용 부품 `CopFusion`이 자기 `Detection`과 P2P 수신 `TrackShare`(`MA_Entity`)를 표적 ID·거리 기준으로 융합·만료 관리한다. 기본 MA는 융합 트랙을 추적·타격·센서 지향에 쓰며, MA 변수 `auto_retarget`(기본 false)가 켜진 기체는 미할당 적 표적 탐지 시 자율 추적/교전으로 전환한다. L1 포트만 사용한다(DEC-013) | OPN-082, DEC-013, DEC-088, DEC-106, 사용자 답변: "공용 COP 융합 부품 + auto_retarget" | Confirmed |
| DEC-118 | 팀(패키지) 구성 STD 승격 및 동적 편성 연동(계약 0.25.0): `c2.proto`의 `GroupAssignment`를 STD(`uci_name = "MA_PackageManagementCommand"`)로 승격하고 `GroupAssignmentStatus`(`uci_name = "MA_PackageManagementCommandStatus"`)를 추가한다(공개 6.0a XSD `Command-2` 필수 `ChangeType` 5종과 `SystemID(1..∞)` 비공백 제약 반영). `formation`·`flocking` MA는 실행 중 `GroupAssignment` 수신 시 소속 `group`을 동적으로 갱신하고 상태를 보고하며, Gateway가 양방향 변환한다 | OPN-083, DEC-013, DEC-014, DEC-068, DEC-097, 사용자 답변: "GroupAssignment STD 승격 + 동적 팀 변경·Gateway 변환" | Confirmed |
| DEC-119 | 무장 교전 범위 `MA_WEZ`(계약 0.25.0): `ms.proto`에 `WeaponEngagementZone`(`uci_name = "MA_WEZ"`, `MAPPING_CLASS_STD`)을 추가한다. 공개 6.0a XSD 필수 7필드(`WEZ_RequestID`, 방위각별 `(range_m, azimuth_rad)` 6종 사거리 `RangeMinimum`/`RangeTurnAndRun`/`RangeProbabilityOfIntercept`/`RangeMaxGuidance`/`RangeOptimal`/`RangeMaxAero`, `time_to_release_s`)를 반영하고, 자발 발행 시 Gateway가 결정론적 `WEZ_RequestID` UUID를 부여해 XSD 검증을 통과한다. Payload/공용 계산기가 동적 WEZ를 산출해 `onboard/<id>/WeaponEngagementZone` 및 GCS 보고 경로로 제공하며, `PayloadTasker`가 단순 `strike_range_m` 대신 WEZ 기반으로 교전 가능 여부를 판단한다 | OPN-084(`MA_WEZ`), DEC-019, DEC-106, DEC-068, 사용자 답변: "2번 A안 수용" | Confirmed |
| DEC-120 | 상위 행동결정 BT/FSM 공용 틀 및 회피 경로 계획기(계약 변경 없음): 외부 무거운 의존성 없이 결정론적 경량 BT/FSM 빌더(`swarm_algorithms.bt`)와 격자 A* + Dubins 평활화 기반 회피 경로 계획기(`swarm_algorithms.planner`, `no_strike`·원형 위협 회피)를 공용 부품과 예제 MA로 제공한다 | PRP-BHV-001, PRP-BHV-003, docs/43 Q16, 사용자 답변: "경량 BT/FSM + A*·Dubins 회피 경로 계획기" | Confirmed |
| DEC-121 | `flocking` 100대 성능 개선(계약 변경 없음): `flocking`의 `PeerStatus` 방송 주기를 MA 변수(`peer_broadcast_hz`, 기본 5–10 Hz)로 분리하고 이웃 계산을 NumPy 벡터화해 lockstep 결정성을 유지하면서 100대 실시간 이상(≥ 2배속)을 달성한다 | REQ-PRF-002, DEC-080, DEC-082, docs/43 Q14, 사용자 답변: "PeerStatus 주기 변수화 + NumPy 벡터화로 ≥2배" | Confirmed |
| DEC-122 | 운용 사건 알림 `MA_SystemNotification`(계약 0.25.0): `c2.proto`에 `SystemNotification`(`uci_name = "MA_SystemNotification"`, `MAPPING_CLASS_STD`)을 추가한다. 공개 6.0a XSD 취지대로 일반 명령 Ack 용도를 배제하고 `SystemPerspective` 1:1 매핑표를 고정한다. Agent 런타임·기본 MA는 핵심 운용 사건 4종(링크 상실·복구, 작업 거부·취소, 고장, 리더 변경)을 발행하고 Gateway가 `MA_SystemNotification`으로 송출한다 | OPN-092, DEC-078, DEC-097, DEC-112, 사용자 답변: "SystemNotification STD proto + 핵심 4종 발행" | Confirmed |
| DEC-123 | 실행 중 합류 Gateway의 작업·승인 상태 조회는 추가하지 않고 Gateway를 Core보다 먼저 기동하는 운용 규칙을 유지한다(계약 변경 없음). `DEC-109` 시나리오 조회는 그대로 둔다 | OPN-095, DEC-109, QA 39차 O-54, 사용자 답변: "운용 규칙 유지(Gateway 먼저 기동)" | Confirmed |
| DEC-124 | 발사 뒤 유도 객체 도달 예상 시각 보고(계약 0.25.0): `ms.proto` 현 `StrikeActivity`를 유지하고 `optional double time_to_impact_s`를 추가한다(`DEC-065` 유도 세부상태 미보고 유지, `MA_StrikeActivity` 확장 제외). Core/Payload가 비행 중 유도 객체의 도달 예상 시각을 1 Hz로 보고하고 Gateway가 `StrikeActivity.MunitionInFlight`로 송출한다 | OPN-096, DEC-013, DEC-019, DEC-065, DEC-068, 사용자 답변: "3번 A안 수용" | Confirmed |
| DEC-125 | `gateway/`를 루트 `uv` 워크스페이스에 편입해 `uv.lock`을 단일화한다(`CR-GW-004`). 루트 `pytest`에서 `TC-AGT-158~163` 등 Gateway 연동 시험을 건너뜀 없이 통합 실행하고, `gateway/` `zenoh` 누락 의존성을 해소한다 | CR-GW-004, DEC-021, DEC-068, 사용자 답변: "gateway를 루트 uv 워크스페이스에 편입" | Confirmed |
| DEC-126 | 6-DoF Aerosonde 동역학 및 유도제어법칙 모델(별도 세션 구현 후 추후 병합): Flight Envelope에 대해 두 제어법칙 아키텍처를 모두 구현하며, PID 제어기와 Three-Loop Topology 모두 anti-windup(및 bumpless transfer, `../bumpless` 폴더 참고)을 포함한다. (1) 고전 계층 제어기: 종축 고도(PI)→비행경로각(PI)→피치각(PI)→피치 각속도(P)→엘리베이터 & 속도(PI)→추력, 횡축 L1 제어기 명령 가속도 벡터를 동체축 YZ 평면에 투영해 롤 각 명령 생성→롤 각(PI)→롤 각속도(P)→에일러론, 방향축 wash-out 필터. (2) 가속도 추종 제어기: L1 또는 PNG/PN 유도→가속도 명령→Three-Loop Topology 가속도 제어→조종면 및 추력 명령 생성 | REQ-DYN-002, DEC-007, docs/43 Q7·Q8, 사용자 답변: "8번 상세 지정" | Confirmed |
| DEC-127 | 주기적 표준 적합성 검토 체계 구축: 워크스페이스 전용 스킬(`.agents/skills/standards-audit/SKILL.md`, Git 미포함)을 두고 `qa/conformance/run.py`(C1~C7 정량 검증)와 병행해 A-GRA 6.0a·UCI 2.5·OMS 2.5·AMS-GRA v14 공개(Dist A) 기준 5대 점검 축과 5대 보안 가드레일(Dist D 및 미표기 볼륨 하드 차단)으로 주요 병합/계약 변경 시 수동 호출 및 주 1회 정기 감사를 수행한다 | DEC-013, DEC-093, DEC-095, DEC-114, 사용자 답변: "1번 A안 수용" | Confirmed |
| DEC-128 | Gateway `ApplicableToIDs`(`MA_PackageSystemType`) 4분기(`ALL`/`NON`/`PackageID`/`SystemID`) 일반화를 계약 `0.25.0`에 함께 반영한다(`CR-GW-009`). `ALL`은 시나리오 전체 아군 UAV, `PackageID`는 `DEC-118` 소속 그룹 멤버로 확장하고 `NON`은 무동작 수락한다 | CR-GW-009, DEC-118, DEC-096, 사용자 답변: "4번 권장안 수용" | Confirmed |
| DEC-129 | UCI 정식 3단 작업 흐름(`MA_Task`/`MA_TaskPlan` → `MA_TaskCommand` → `MA_TaskStatus`, `CR-GW-007`)은 C-2 완료 직후 차기 단계로 배치한다. 그전까지 현 임시 Label 규칙(`DEC-076`)과 `MA_MissionPlan` 경로를 유지한다 | CR-GW-007, DEC-076, 사용자 답변: "5번 권장안 수용" | Confirmed |
| DEC-130 | A-GRA 6.0a 오류·확인응답(`OPN-086`) 및 계획 변경 알림(`OPN-087`): (1) `OPN-086`은 C1/C5 문서·거부규칙 정렬 및 `DataRequest-2`/`ActionRequest-2` 터미널 불변식을 `qa/conformance`에 반영하되, 6.0a XSD 업스트림 버그(`RequestStatusBaseType` 오상속)가 있는 `MA_MessageAcknowledgmentConfigurationRequestMDT` 구현은 보류한다. (2) `OPN-087`은 `MA_PlanModificationRequest` 적용 대상을 `DEC-117`(`auto_retarget`) 및 링크 상실 선회 전환으로 확정하고 `0.25.0` 이후(또는 C-2 후반) 반영한다 | OPN-086, OPN-087, DEC-097, DEC-117, 사용자 답변: "6번 권장안 수용" | Confirmed |
| DEC-131 | `OPN-084` 잔여 STD 후보 및 `OPN-088` 시험 하네스: (1) `OPN-084` 잔여(`MA_OperatorRole`/`MA_Authorization` RBAC, `StrikeConsentRequest`, `MA_FlightCapabilityStatus`, `SubsystemStatus`)는 시나리오 필요 시 점진 추가하고 RBAC는 UI `DEC-020` 확장 시점에 연동한다. (2) `OPN-088`은 5.0a 하네스 로컬 회귀 보조(`DEC-114`)를 유지하며 6.0a 정합성은 `qa/conformance`와 주기적 표준 검토 체계(`DEC-127`)로 보증한다 | OPN-084, OPN-088, DEC-020, DEC-114, DEC-127, 사용자 답변: "7번 권장안 수용" | Confirmed |
| DEC-132 | 중장기 UI·인프라·외부 연동 일정 확정: (1) GUI 시나리오 편집기(`REQ-CFG-001`, `Q11`)는 C-2 이후 P2 UI 전담 단계에 배치한다. (2) `OPN-032`(`ui/shared/`)는 UI 작업 시 점진 통합하고, `OPN-033`(브리지 v2)·`OPN-034`(수백 대 트래픽 관측)는 P4(300대 분산) 단계까지 보류한다. (3) `OPN-035`(HLA/DIS 외부 시뮬레이션 연동)는 연동 요구 확정 시 별도 WP로 개설할 때까지 중장기 보류한다 | REQ-CFG-001, OPN-032, OPN-033, OPN-034, OPN-035, docs/43 Q11, 사용자 답변: "9~11번 권장안 수용" | Confirmed |

## 4. 미결정사항 (OPN)

| ID | 질문 | 상태 |
|---|---|---|
| OPN-001 | 코어 언어 | Resolved by DEC-001 |
| OPN-002 | 미들웨어 | Resolved by DEC-002 |
| OPN-003 | UI 기술 | Resolved by DEC-003 |
| OPN-004 | 지도/지형 데이터 | Resolved by DEC-004 |
| OPN-005 | 시간 모델과 적분 | Resolved by DEC-005 |
| OPN-006 | 목표 규모 | Resolved by DEC-006 |
| OPN-007 | 우선 기체 유형 | Resolved by DEC-007 |
| OPN-008 | 군집 의사결정 방식 | Resolved by DEC-008 |
| OPN-009 | 재밍 모델 충실도 | Resolved by DEC-009 |
| OPN-010 | 개발/실행 OS | Resolved by DEC-010 |
| OPN-011 | 기록·재생 포맷 | Resolved by DEC-011 |
| OPN-012 | 타격 피해 판정 | Resolved by DEC-012 |
| OPN-013 | Rust 채택 여부 | Resolved by DEC-001 |
| OPN-014 | DDS 필요 여부 | Resolved by DEC-002 |
| OPN-015 | A-GRA 적용 범위 | Resolved by DEC-013 |
| OPN-016 | 지도·DEM 대상 지역과 해상도 | Resolved by DEC-016 |
| OPN-017 | 표적/적 엔티티의 행동 수준 | Resolved by DEC-017 |
| OPN-018 | 센서(카메라) 탐지 모델 충실도 | Resolved by DEC-018 |
| OPN-019 | 미사일·FPV 성능 파라미터 출처 | Resolved by DEC-019 |
| OPN-020 | 다중 통제 UI 동시 접속과 역할 기반 권한 | Resolved by DEC-020 |
| OPN-021 | 저장소 구조 | Resolved by DEC-021 |
| OPN-022 | 동역학 출력에 바람(대지 속도) 반영 방법 | Resolved by DEC-023 |
| OPN-023 | 시나리오 전달 형식 (JSON 원문 vs proto) | Resolved by DEC-024 |
| OPN-024 | lockstep 참여자 목록의 위치 | Resolved by DEC-025 |
| OPN-025 | 프로세스 간 버스 생성의 공통화 | Resolved by DEC-026 |
| OPN-026 | 브라우저의 Zenoh 연동 방식 | Resolved by DEC-027 |
| OPN-027 | 재밍 판정 기준(송수신 양단 vs 수신단) | Resolved by DEC-028 |
| OPN-028 | 시나리오에서 링크 프로파일 재정의 | Resolved by DEC-029 |
| OPN-029 | 재밍 영역 형상(다각형·고도대·주파수대) | Resolved by DEC-030 |
| OPN-030 | 버스에서 재생 모드 식별 | Resolved by DEC-031 |
| OPN-031 | 브로드캐스트에서 거리 밖 수신자의 LinkOutcome | Resolved by DEC-032 |
| OPN-032 | UI와 Traffic Monitor의 브리지 클라이언트·프레임 코덱·proto 생성 공용 패키지(`ui/shared/`). 보류: 2차 병합 후 WP5가 정리 | Resolved by DEC-132 |
| OPN-033 | 브리지 바이너리 프레임에 구독 ID 포함(겹치는 구독의 중복 수신 해소). 보류: 브리지 프로토콜 v2에서 검토 | Resolved by DEC-132 |
| OPN-034 | 수백 대 규모의 트래픽 관측(데이터링크 주기 집계 메시지 또는 브리지 키 필터). 보류: WP10 성능 단계 | Resolved by DEC-132 |
| OPN-035 | 외부 시뮬레이션 상호운용(HLA/DIS). 제안: 내부 버스는 Zenoh 유지(DEC-002), 별도 Gateway federate(`hla/`, C++20, IEEE 1516e API, 개발 RTI OpenRTI, RPR FOM 2.0)가 `truth/**`를 외부로 발행. 단계: ① 발행 전용 ② lockstep 시간관리 참여(Gateway가 `participants`에 들어가 TAG(f+1) 수신 뒤 `FrameDone{f}`, lookahead 1프레임) ③ 외부 엔티티 수신(Core 입력 채널 신설, truth로만 반영해 DEC-013 유지). 기체 간 통신은 Datalink 경유를 유지하고 HLA로 보내지 않는다. 버스를 RTI로 교체하는 안은 DEC-002·DEC-026·DEC-040 충돌로 기각 제안. 확인 필요: 연동 상대의 표준(HLA/DIS)·FOM·RTI, Gateway C++ 작성에 따른 DEC-001 예외, 외부 연동 시 lockstep 결정성의 조건(외부 입력 동일). 보류: 연동 상대 미정(사용자: "연동상대 정보에 대해서는 아직 정해진 사항은 없어") | Resolved by DEC-132 |
| OPN-036 | lockstep 결정성 잔여 차(QA-016): DEC-043(QoS 통일) 적용 후에도 s3 시드 7·20261104에서 uav-009~012 최대 0.041 m, s6 100기 flocking에서 최대 0.358 m 불일치(프레임 3부터). 같은 rx가 틱 69/70으로 갈림 → 교차 키 도착 순서 문제로 추정. 제안(WP3): `FrameDone`에 틱 f 동안 해당 참여자가 발행한 메시지 수(`sent_count`, 수신자별 또는 키 접두어별)를 싣고, 수신 측(Agent·Datalink)은 그 수만큼 받은 뒤에만 틱을 진행하는 개수 장벽. 계약 변경(proto `FrameDone` 필드 추가, 0.10.0) 필요. 확인 필요: 개수 단위(수신자별/전체), 손실 시 처리(lockstep 경로는 BLOCK이라 손실 없음 전제), 성능 영향 | Resolved by DEC-044 |
| OPN-037 | DEC-040 (3) 문구 정정: WP3 IMP-AGT-027은 Agent가 틱 f에서 `rx_time_us <= sim_time_us(틱 f-1)`인 rx만 (rx_time_us, source, seq) 순으로 소비하고, Datalink `FrameDone{f-1}`을 받은 뒤에만 틱 f를 처리한다(f=0은 소비 없음). 근거: 틱 f 처리 시점에 Datalink는 틱 f의 rx를 아직 내는 중일 수 있어 `FrameDone{f-1}`이 보장하는 시각까지만 확정이다. 현 DEC-040 (3)의 `rx_time_us <= t`와 달라 수신 지연이 1틱 늘어난다. 제안: DEC-040 (3)을 이 조건으로 바꾸는 새 DEC | Resolved by DEC-045 |
| OPN-038 | 무장 자체 종료(빗나감·비행 시간 초과) 표현. `KillEvent.cause`에 해당 값이 없어 WP8은 무장 KillEvent를 내지 않고 마지막 상태를 alive=false로 한 번 더 낸다(StrikeActivity MISSED 동반). 선택: (A) 현행 유지, 계약 변경 없음 (B) cause에 `expired` 추가. 제안: A. 근거: 종료 사유는 StrikeActivity·ImpactEvent에 이미 있다 | Resolved by DEC-048 |
| OPN-039 | 한 엔티티의 재머 복수 탑재. `JamZoneEvent.owner`는 엔티티 ID이고 Datalink가 owner로 구역을 키잉하므로 WP8은 엔티티당 재머 1개만 허용(2개 이상은 시나리오 오류). 선택: (A) 엔티티당 1개로 계약에 명시 (B) owner를 `<id>/<payload_id>`로 확장. 제안: A. 근거: 현 시나리오 요구에 복수 재머가 없고 B는 Datalink·UI 변경을 부른다 | Resolved by DEC-049 |
| OPN-040 | 무장 엔티티 ID 길이. `wpn-<shooter>-NN`은 발사 기체 ID가 25자를 넘으면 엔티티 ID 상한 32자(§2)를 넘는다. 선택: (A) 엔티티 ID 상한을 48자로 늘림 (B) 시나리오 엔티티 ID를 25자 이하로 제한 (C) 무장 ID를 전역 순번 `wpn-NNNN`으로 변경. 제안: B. 근거: 계약 문자열 규칙만 바뀌고 발사 기체가 ID에 남는다 | Resolved by DEC-050 |
| OPN-041 | 센서 활동 상태(SensorActivity)의 GCS 전달 경로(QA-020). Core는 `onboard/<id>/SensorActivity`만 내고 UI는 `swarm/<gcs>/rx/ms/SensorActivity`를 읽어 이어지는 경로가 없다. 선택: (A) Agent 런타임이 *Activity를 변화 시와 1 Hz로 GCS에 자동 보고(Datalink 경유) (B) MA가 MS 포트로 직접 보고 (C) UI가 `onboard/**`를 직접 구독. 제안: A. 근거: 지상 표시가 링크 상태를 반영하고(DEC-008), MA 구현과 무관하며, onboard 채널을 UI에 열지 않는다 | Resolved by DEC-051 |
| OPN-042 | 상태형 truth 이벤트(JamZone)의 늦은 구독자 처리(QA-021). 변화 시 한 번만 발행되어 늦게 붙은 UI·관찰자·재시작한 Datalink가 구역을 모른다. 선택: (A) Core가 활성 구역을 변화 시와 1 s 주기로 다시 발행(수신 측은 owner 기준 멱등) (B) Zenoh queryable로 최신 구역 조회 (C) TruthFrame에 활성 구역 목록 포함. 제안: A. 근거: 키·메시지 변경이 없고 Datalink는 이미 owner로 키잉한다 | Resolved by DEC-052 |
| OPN-043 | 한반도 저해상도 DEM 자료 출처와 저장소 형식(DEC-016, QA-022). 선택: (A) Copernicus GLO-90 공개 DEM을 내려받아 약 1 km 격자로 줄여 저장소 밖(`data/`, Git 미포함)에 두고 변환 스크립트만 커밋 (B) SRTM 3″ 같은 방식 (C) 합성 지형만 사용. 제안: A. 근거: 공개 라이선스, 한반도 전역 포함, 저해상도 변환으로 수 MB 이하 | Resolved by DEC-053 |
| OPN-044 | lockstep rx 불변식(QA-019, QA D-18). Datalink는 지연 표본이 0이면 틱 k에서 `rx_time = T(k-1)`인 rx를 낸다. Agent는 틱 k에서 Datalink `FrameDone{k-1}`만 기다리고 `rx_time <= T(k-1)`을 소비하므로(DEC-045) 그 rx를 소비할지가 벽시계 경쟁이 된다. 선택: (A) Datalink가 틱 k에서 내는 rx의 도착 시각 하한을 T_k로 둔다(이월 송신 포함). 불변식 "Datalink 틱 k가 내는 rx는 rx_time > T(k-1)"을 계약에 적는다 (B) Agent가 rx_time 대신 Datalink가 낸 틱 번호로 소비한다(DEC-045 문구 변경) (C) 둘 다. 제안: A. 근거: 지연 0은 물리적으로 의미가 없고, 고칠 곳이 한 곳이며 DEC-045 문구를 유지한다 | Resolved by DEC-054 |
| OPN-045 | 송신자 쪽 재밍(QA D-19). DEC-028은 수신단 기준이라 재밍 구역 안 기체가 구역 밖 GCS로 보내는 메시지는 손실되지 않는다. 선택: (A) 현행 유지(수신단만), 계약에 명시 (B) 송신자가 구역 안이어도 손실 (C) 메시지 방향별 선택(시나리오 설정). 제안: A. 근거: 재머는 가까운 수신기를 방해한다. 구역 밖 GCS 수신기는 영향을 덜 받는다. 구역 안 기체는 GCS 명령을 받지 못하므로 통제 두절은 이미 모사된다 | Resolved by DEC-055 |
| OPN-046 | 임무장비 상태 보고 빈도(QA O-4). DEC-051의 "변화 시 보고"로 SensorActivity 지향각이 매 프레임 바뀌어 기체마다 50 Hz로 GCS에 보고한다(5기 약 22 kB/s). 선택: (A) 변화 보고를 (메시지, payload_id)별 최대 5 Hz로 제한, 1 Hz 전체 보고는 유지 (B) 지향각 같은 연속값은 변화 판정에서 빼고 1 Hz로만 보고 (C) 현행 유지. 제안: A. 근거: 지도 FOV 표시에 5 Hz면 충분하고 기체 수가 늘어도 GCS 대역이 예측 가능하다 | Resolved by DEC-056 |
| OPN-047 | UI 오프라인 지도 영상의 출처와 확대 수준. 현재 로컬 타일이 없어 내장 저해상도 영상과 타원체로 표시된다. 선택: 출처 (A) Sentinel-2 cloudless 2016(CC BY 4.0) (B) 최신판(CC BY-NC-SA 4.0) (C) NASA Blue Marble(500 m). 수준 z12 / z13 / z14 | Resolved by DEC-057 |
| OPN-048 | DEC-057의 EOX Sentinel-2 cloudless는 일괄 오프라인 사용에 유료 상품 또는 서면 허가가 필요하다. 선택: (A) Copernicus 공개 분기 모자이크 (B) EOX 서면 허가 (C) EOX 상품 구매 (D) 내장 영상 유지 | Resolved by DEC-058 |
| OPN-049 | DEC-058의 CDSE 모자이크 COG는 계정과 S3 키가 있어야 받을 수 있다(익명 401/403). 선택: (A) 사용자가 가입·키 발급 (B) AWS 공개 L2A로 자체 합성 (C) 보류 | Resolved by DEC-059 |
| OPN-050 | DEM 아래에서 시작한 공중 엔티티가 지면 판정 없이 비행한다(QA-024, D-20). 선택: 적재 때 거부 / 시작 프레임 kill / 경고만 | Resolved by DEC-060 |
| OPN-051 | `--terrain-flat`과 `--terrain-dem`을 함께 주면 평지 값이 조용히 무시된다(QA-025, D-22). 선택: 시작 때 거부 / DEM 우선 + 경고 | Resolved by DEC-061 |
| OPN-052 | Datalink 재시작 직후 최대 1 s 동안 구역 안 수신이 전달된다(O-6, D-21). 선택: 현행 유지 / 시작 때 구역 조회 또는 전달 보류 | Resolved by DEC-062 |
| OPN-053 | 같은 스테이션의 무장 변화가 한 프레임 또는 상한 간격 안에 겹치면 앞 변화가 GCS에 보고되지 않는다(QA-026, D-23). 선택: (A) 현행 유지·계약 명시 (B) 키 안 변화 순차 전송 (C) 무장별 키 분리. 제안: C | Resolved by DEC-063 |
| OPN-054 | 무장의 가시선 처리 범위(D-24). 현재 표적 지정 발사 판정만 DEM 가시선을 보고 비행 중 탐색기와 조준점 발사는 보지 않는다. 선택: (A) 현행 유지·명시 (B) 비행 중 가시선 상실 시 락 해제·좌표 유도·재획득 (C) B + 조준점 발사 가시선 확인. 제안: B | Resolved by DEC-064 |
| OPN-055 | 비행 중 무장 유도 상태(TRACKING / LOS_LOST / COORDINATE)와 유도 지점을 버스로 보고할지(WP8 제안). 현재는 C++ 조회 `PayloadSystem::weapon_track`만 있고 GCS·QA는 궤적과 종료 결과로만 판정한다. 선택: (A) 보고하지 않음 (B) `StrikeActivity`에 EXT 필드 추가, 상태 변화 시 보고(계약 변경). 제안: A | Resolved by DEC-065 |
| OPN-056 | 조준점 발사의 발사 허용각(QA O-10). 목표 방향이 발사 기체 기수에서 약 90° 벗어나면 비례항법의 접근 속도가 0에 가까워 유도 객체가 돌지 않고 직진한다. 표적 지정 발사는 탐색 FOV 판정으로 거부되지만 조준점 발사는 판정이 없다. 선택: (A) 현행 유지·명시 (B) 조준점 발사도 탐색 FOV 안이어야 발사, 벗어나면 REJECTED (C) 접근 속도가 작을 때 방향 추종 유도를 섞는다. 제안: B | Resolved by DEC-066 |
| OPN-057 | 비행 중 목표 엔티티가 사라진 유도 객체의 종료 보고(QA O-11). 현재는 마지막 위치로 좌표 유도해 IMPACT(파괴 대상 없음)로 끝난다. 선택: (A) 현행 유지, 계약에 "IMPACT는 도달만 뜻하고 효과는 kill 이벤트로 판단"을 명시 (B) MISSED(reason target_lost)로 끝낸다. 제안: A | Resolved by DEC-067 |
| OPN-058 | P6 Gateway(WP9) 범위. 선택: (A) 발행 전용(시뮬레이터 → 외부 STD 메시지) (B) 단계적 양방향: 1단계 발행, 2단계 외부 C2 명령 수신 (C) 처음부터 양방향. 외부 C2 명령은 기존 규칙대로 Datalink를 거친다. 제안: B | Resolved by DEC-068 |
| OPN-059 | Gateway의 LA-CAL 클라이언트 확보. agra_lacal은 저장소 밖(`../open_arsenal/agra_lacal`)에 있고 패키지로 설치되지 않는다(`package = false`). 선택: (A) uv 경로 의존성(agra_lacal 패키지화 필요) (B) `gateway/` 안에 OWP 클라이언트 최소 구현을 두고, agra_lacal 서버는 시험 상대로만 쓴다 (C) git submodule. 제안: B | Resolved by DEC-069 |
| OPN-060 | 기체 위치의 외부 메시지 대응(WP9 CR-GW-001). 공개 XSD의 `MA_NavigationReport`·`MA_PackagePartnerStatusReport`에는 위치가 없고 위치는 `MA_PositionReport`에 있다. 선택: (A) `NavigationReport`의 `uci_name`을 `MA_PositionReport`로 바꾼다 (B) 한 내부 메시지가 UCI 메시지 여러 개에 대응하도록 옵션을 늘린다(`repeated string uci_also`) — `PeerStatus`의 운동 상태도 같은 방식으로 싣는다. 제안: B | Resolved by DEC-072 |
| OPN-061 | `ApprovalResponse`를 STD로 바꾸고 `uci_name = "MA_ApprovalRequestStatus"`를 단다(WP9 CR-GW-002). STD가 되면 외부 운용자의 승인 응답을 Gateway 2단계로 받을 수 있다. 선택: (A) STD로 바꾼다 (B) EXT로 둔다. 제안: A | Resolved by DEC-075 |
| OPN-062 | 외부 `MA_TaskCommand`의 작업 내용 표현(WP9 CR-GW-003). `MA_TaskCommand`는 TaskID·CapabilityID 참조만 담고 목적지·영역이 없다. 선택: (A) MP(`MA_MissionPlan`) 연동 전까지 Gateway 임시 규칙(CapabilityID Label = `<엔티티>/<작업 종류>`, hold·return_to_base·취소만)을 인정하고 위치가 필요한 작업은 MP 연동 뒤에 받는다 (B) 지금 MP 연동까지 구현한다. 제안: A | Resolved by DEC-076 |
| OPN-063 | 같은 GCS 키에 UI와 Gateway가 함께 발행할 때의 발행자 구분(WP9 CR-GW-005). `header.seq`가 발행자별로 따로 매겨져 Datalink·Logger가 source만으로 구분할 수 없다. 선택: (A) `LinkEnvelope` 헤더에 발행 참여자 ID를 더한다(계약 변경) (B) Gateway를 별도 지상 엔티티(예: `gw-01`)로 시나리오에 둔다 (C) 현행 유지, 구분하지 않는다. 제안: A | Resolved by DEC-077 |
| OPN-064 | 기체 VI 상태의 GCS 보고 경로(QA D-26). 통합 실행에서 Agent가 GCS로 VI를 보내지 않아 외부 시스템이 기체 위치를 모른다. 선택: (A) Agent 런타임이 FA의 VI 상태를 `swarm/<id>/tx/vi/<msg>`로 GCS에 보낸다. `NavigationReport`는 시나리오에서 정하는 주기(기본 1 Hz)로, `SystemStatus`·`FlightCommandStatus`는 바뀔 때, `FlightCapability`는 시작할 때 한 번 보낸다. Datalink를 거치므로 링크 상태가 반영된다 (B) MA 플러그인이 보낼지 정한다 (C) GCS가 `truth/**`에서 얻는다(DEC-013 위반). 제안: A | Resolved by DEC-071 |
| OPN-065 | `onboard/<id>/SystemStatus` 발행 주체(WP3 DEC-071 구현 확인 사항). Agent는 이 키를 받아 GCS에 변화 보고하지만, 지금은 아무도 발행하지 않아 통합 실행에서 SystemStatus가 나가지 않는다. 선택: (A) Core가 발행한다. 활성 고장(DEC-047)에서 health·subsystems, 동역학 상태에서 energy_frac를 만들어 바뀔 때와 1 Hz(모의 시간)로 낸다 (B) Payload 라이브러리가 낸다(센서·재머 subsystem만 앎) (C) Agent FA가 낸다(고장 정보를 truth 없이 알 수 없음). 제안: A | Resolved by DEC-073 |
| OPN-066 | GCS 링크 상실 판단의 입력과 기본 행동. 지상→기체 주기 메시지가 없고 MA는 링크·truth를 볼 수 없다(DEC-013) | Resolved by DEC-078 |
| OPN-067 | P1 성능 개선의 방법과 완료 수치. Python Agent 병목 측정 후 선택지(프로세스 분할, 일괄 처리, 메시지 축소 등)와 REQ-PRF-002 달성 가능성을 제시한다 | Resolved by DEC-080 |
| OPN-068 | 기본 FA의 C++ 이전 위치. 선택: (A) Core 안에서 실행하고 Agent는 `FlightCommand`를 보낸다 (B) Agent 프로세스의 네이티브 확장. 제안: A(세 툴체인에서 Python 확장 빌드가 필요 없다). 1단계(DEC-081) 실측 후 정한다 | Resolved by DEC-082 |
| OPN-069 | Gateway의 `sim/ctrl/scenario` 구독(WP9 OPN-GW-001, QA D-35). 외부 명령이 가리키는 기체가 있는지 truth 없이 판단할 목록이 필요하다. 선택: (A) 키 표 구독자에 Gateway를 더한다(읽기만) (B) 수신 보고만으로 판단한다(기동 직후 기체 명령이 거부됨). 제안: A | Resolved by DEC-096 |
| OPN-070 | 모의 시각 0의 UTC(기준 시각) 정의(WP9 OPN-GW-002, QA D-36). 계약에 모의 시각과 UTC의 대응이 없어 Gateway는 `--sim-epoch` 또는 첫 메시지 기준으로 정한다. 선택: (A) `Scenario`에 기준 시각 필드를 두고 모든 참여자가 쓴다(계약 변경) (B) Gateway 옵션으로 두고 계약은 바꾸지 않는다. 제안: A | Resolved by DEC-098 |
| OPN-071 | A-GRA MA L1의 DDS 요구(MA-L1-009~012·025, docs/44 §4)와 DEC-002(Zenoh만 사용)의 충돌. 선택: (A) 공용 버스를 DDS로 교체 (B) `open_bus`에 DDS 백엔드를 추가해 MA L1 포트만 DDS로 연다 (C) Zenoh를 유지하고 L1 포트를 DDS로 내보내는 브리지를 둔다 (D) 보류. 공식 L1 준수 문서·자동 시험 도구와 DDS 토픽·QoS 규칙(배포 제한 문서)을 입수한 뒤 정한다. 제안: D. 입수 전에는 어느 안으로도 L1 준수 판정을 받을 수 없다. 착수 시 B | Resolved by DEC-099 |
| OPN-072 | Agent 수신 구독 범위(QA O-49)와 DEC-086 성능 조치(IMP-AGT-043)의 충돌. 계약 §3.2는 Agent가 자기 기체 `swarm/<dst>/rx/**`를 구독한다고 적는데, 맡을 수 있는 기체를 모두 맡은 Agent는 `swarm/*/rx/**` 하나로 열고 맡지 않은 기체·GCS 수신은 해석 전에 버린다(구독 600개면 put마다 수십 µs). 선택: (A) 항상 기체별로 구독(IMP-AGT-043 되돌림, DEC-086 재측정 필요) (B) 와일드카드를 유지하고 계약 §3.2에 이 동작을 적는다 | Resolved by DEC-100 |
| OPN-073 | 링크 복구 뒤 상태 재보고와 복구 판정 유지 시간(QA O-34·O-36). GCS 링크 단절 중 상실 상태가 GCS에 가지 않고 복구 뒤에도 다시 보내지 않는다. RESUME 기체가 재밍 구역 경계에서 선회와 재개를 반복한다 | Resolved by DEC-101 |
| OPN-074 | realtime에서 같은 링크의 메시지가 지연 표본 차이로 뒤바뀌어 도착(QA O-46) | Resolved by DEC-102 |
| OPN-075 | 승인 흐름을 시험할 MA 부재(QA O-2). 기본 MA 중 발사 명령을 내는 것이 없다 | Resolved by DEC-103 |
| OPN-076 | 내장 MA가 플러그인 API 밖의 `swarm_agent.geo`·`swarm_agent.racetrack`을 import(QA O-48) | Resolved by DEC-104 |
| OPN-077 | DEC-100 뒤 P1 여유 축소(QA 35차: 규칙상 10.21배·여유 2%, 조용한 상태 11.15배, DEC-087 대비 +0.18 ms). 원인은 `swarm/<id>/rx/**` 기체별 구독 100개가 발행 쪽 경로 계산에 붙는 비용(맞는 put 4.4 → 30.8 µs)과 Logger `**`와 겹칠 때 모든 put에 붙는 비용. DEC-086(1)에 따라 의미를 바꾸지 않는 수단부터: (A) Agent가 기체별로 받는 L1 메시지의 정확한 키로 구독 (B) 발행 쪽 `declare_publisher`로 경로 계산을 미리 함(버스 API, WP0). QA 37차(§46): (A)는 P-core 고정 6회씩 번갈아 Logger 켬 +0.176 ms, 끔 +0.173 ms 느려 채택하지 않는다. 같은 측정에서 1 Hz 프레임 `report_activity`가 1.43 → 5.3~5.9 ms(O-52)로 늘어 DEC-087 대비 증가분 대부분을 설명하므로 O-52 원인부터 본다. (B)는 그 뒤 판단 | Resolved by DEC-108 |
| OPN-078 | DEC-101 복구 유지 시간이 잠깐 들린 Heartbeat를 거르지 못함(QA O-51). 유지 시간(5 s)과 상실 판정 시간(5 s)이 같아 유지 중 다시 상실 판정이 날 수 없다 | Resolved by DEC-105 |
| OPN-079 | 기본 MA가 MS 포트 임무를 수행하지 않음: C2 `TrackTask`·`JamTask`는 기본 MA 넷 모두 REJECTED이고, `StrikeTask`는 시험용 `approval_demo`만 수행한다. MS 명령 `SensorCommand`(PO_Command)·`JammerCommand`(EA_Command)를 내는 MA가 없다. 제안: 계약 변경 없이 센서 지향·추적·재밍·타격을 수행하는 MA 추가(WP3). 교전 기준(DEC-019, DEC-067)과 승인(DEC-088)은 기존 부품을 쓴다 | Resolved by DEC-106 |
| OPN-080 | P2P 리더 선출 없음: formation 리더는 지정 또는 members 사전순 첫 기체로 정해지고, 리더를 잃으면 다시 정하지 않는다. A-GRA 후보 `MA_RaftVoteRequest`·`MA_RaftAppendEntriesRequest`에 대응하는 proto가 없다. 제안: STD 메시지 추가(계약 변경, WP0)와 리더 상실 시 재선출(WP3). `LeaderUpdate`(DEC-088) term과의 관계를 정한다 | Resolved by DEC-115 |
| OPN-081 | SearchArea 수행이 영역 중심(다각형은 외접 원) 선회 1바퀴다. 영역을 덮는 탐색 패턴과 여러 기체의 영역 분할이 없다. 제안: 탐색 패턴(예: lawnmower, 센서 폭 기준)과 분할 배정을 기본 MA 부품으로 추가. 센서 탐지 판정(DEC-018)과 맞춘다 | Resolved by DEC-116 |
| OPN-082 | 받은 탐지 공유를 쓰는 MA가 없음: `TrackShare`(MA_Entity, DEC-088)는 보내기만 하고 받는 기체가 공동 상황도(COP)를 만들거나 작업을 바꾸지 않는다. 제안: 수신 트랙 융합 부품과 트랙 기반 작업 재배정 예제. MA는 L1 포트로 받은 것만 쓴다(DEC-013) | Resolved by DEC-117 |
| OPN-083 | 팀(패키지) 구성의 STD 대응 미정: 내부 `GroupAssignment`는 EXT이고 A-GRA 후보 `MA_PackageManagementCommand`·`MA_PackageManagementCommandStatus`와 대응을 정하지 않았다. 쓰는 기본 MA도 없다. 제안: 공개 XSD 기준으로 대응(`uci_name`) 확인 뒤 상태 보고를 추가하고 formation·flocking의 group이 이를 따르게 한다 | Resolved by DEC-118 |
| OPN-084 | 매핑 표 후보 중 proto가 없는 나머지: DMS `MA_TxDataPayloadCommand`·`MA_RxDataPayload`(OPN-085로 분리), 무장 교전 범위 `MA_WEZ`(DEC-119로 분리 해소), 타격 동의 `StrikeConsentRequest`(현재 ApprovalRequest로 대신), 운용자 권한 `MA_OperatorRole`·`MA_Authorization`, `MA_FlightCapabilityStatus`, `SubsystemStatus`. 제안: 필요한 시나리오가 생길 때 항목별로 추가. RBAC는 Gateway(WP9) 범위로 본다 | Resolved by DEC-119, DEC-131 |
| OPN-085 | 외부 인터페이스 데이터 봉투: A-GRA 시험 하네스 README(5.0a)는 외부 인터페이스(MA-C2, MA-MA)가 `MA_TxDataPayloadCommand`로 보내고 `MA_RxDataPayload`로 받아야 한다고 정한다. Gateway는 LA-CAL로 UCI 메시지를 직접 주고받는다(IMP-GW-011, IMP-GW-022). 제안: Gateway 외부 교환에 두 메시지 봉투 경로를 추가(WP9)하고 C2 형식 검증에 넣는다. 내부 버스·DEC-002와 무관하다. OPN-084의 DMS 항목을 이 OPN으로 분리한다 하네스 실행 확인(2026-11-24, 1.2.2.a): `EncodedPayload`는 내부 메시지의 UCI XML 문서 전체(XML 선언 포함)를 문자당 1바이트로 넣은 xs:hexBinary다(압축·EXI·JSON 아님, ASCII 전제라 DescriptiveLabel에 비ASCII를 쓰지 않는다). Rx 봉투는 SystemID=수신 플랫폼, DataPayloadOriginatorID=송신자, MessageType=내부 메시지 열거값, DestinationRouting을 싣는다. Tx 봉투는 내부 헤더 복사, 새 CommandID, CommandState NEW, Priority, DestinationRouting, 선택 SpecificDestinationID다. 하네스는 SpecificDestinationID가 비었거나 자기 UUID를 포함할 때만 받는다. 하네스끼리는 Rx로만 보내고 Tx로만 받아 가운데 Rx→Tx 변환 주체(MA 쪽)가 있어야 돈다. 남은 선택: 봉투 처리를 하네스용 STOMP 경로에만 둘지, LA-CAL 경로에도 둘지 | Resolved by DEC-111 |
| OPN-086 | 6.0a 오류·확인 응답 인터랙션: Change Log(5.0a→6.0a) 추가 항목에 형식 오류 메시지 응답, 전제조건 불충족, 권한 없음, 순서 오류, 확인 응답 설정(Message Acknowledgement Configuration)이 C2·P2P·VI·MS에 정식 인터랙션으로 들어왔다. 확인 응답 성격 시퀀스에서 `MA_SystemNotificationMT`가 빠졌다. 제안: Gateway 거부·오류 처리(DEC-097)와 대조해 `docs/44` C5에 점검 항목을 추가하고, 미지원 응답은 범위 표(C1)에 표시한다 | Resolved by DEC-130 |
| OPN-087 | 6.0a 계획 변경 알림: MA가 계획을 바꾸면 C2·피어에 알리는 인터랙션(Plan Modification Notification, Plan Patch 요청·검증, 경로 불연속 응답)이 추가됐다. 기본 MA의 작업 선점(CANCELLED preempted), 링크 상실 선회·재개, 리더 변경이 이 알림 대상인지 정하지 않았다. 제안: 대상 동작 목록을 정하고 OPN-082(작업 재배정)와 함께 처리한다 | Resolved by DEC-130 |
| OPN-088 | A-GRA 적합성 시험 하네스: 공개 저장소 zip에는 5.0a 하네스 문서(README, Quickstart)만 있고 시험 코드·컨테이너는 별도 릴리스 zip이다. 하네스는 ActiveMQ STOMP를 ASB로 쓰고, 인터랙션별 pytest, 시작/중지 신호(`ServiceConfigurationChangeRequestMT`), XSD 기반 무작위 메시지로 SUT를 시험한다. 제안: (1) 설계를 QA 자체 점검(C1~C7)에 참고 (2) 6.0a 판 입수 여부 확인 뒤 Gateway를 STOMP/AMQ로도 붙여 외부 점검 도구로 쓰는 안을 검토. 릴리스 파일 입수는 사용자 승인 뒤 한다 실행 확인(2026-11-24, Docker, 저장소 밖): ASB 토픽은 `/topic/<UCI 이름>`, STOMP 표준 헤더만 있고 본문은 UCI XML(네임스페이스 6.0a와 같음, SchemaVersion `005.0a.ASK`)이다. 비지속 토픽이라 SUT가 하네스보다 먼저 구독해야 한다. 시작·정지 신호 Ack는 XSD에 맞기만 하면 받고 없어도 경고만 낸다. 약 100줄 중계기 시제품으로 C2·MS·VI 16쌍이 모두 통과했다(실패는 기동 순서 시간초과뿐, XSD 오류 0). 5.0a 대 6.0a: 우리 매핑 메시지 대부분은 같고, `MA_NavigationReport`·`MA_Entity`는 5.0a에 없으며, MA_TaskCommand·MA_MissionPlan 교전 파라미터와 MA_FlightCapability 성능 프로파일 구조가 다르다. 연결에 필요한 것: STOMP 클라이언트, UCI XML 직렬화(LA-CAL OMS JSON과 별개 백엔드), 봉투(OPN-085), UUID 32자 hex 변환과 플랫폼 UUID 맞춤, SchemaVersion 설정화·5.0a 미존재 메시지 제외, 선택적 신호 Ack. 통과 건수는 `MA_SystemNotification`·`QueryDataRequest` 미지원이 정한다. 하네스 코드·XSD는 배포 조건 미확인으로 저장소에 넣지 않는다 우리 Gateway 실하네스 결과(2026-11-24, IMP-GW-039): `common_query_data` 23건이 시드 1에서 23/23, 기본 시드 42에서 0/23이다. 하네스는 요청 상태(RequestState)를 무작위로 만들고 값과 관계없이 상태 두 건을 기다린다. 시드 42는 CANCEL이고, 6.0a 뜻대로 처리할 것이 없는 CANCEL에는 상태 한 건(REJECTED UNKNOWN_ID)만 내므로 실패한다. 하네스에 맞추려고 6.0a 뜻과 어긋나게 바꾸지 않는다. 하네스 통과 건수는 시드를 함께 적는다 | Resolved by DEC-114, DEC-131 |
| OPN-089 | 자기 재밍: DEC-028은 수신단이 재밍 영역 안이면 손실로 판정하고 소유자·진영을 가리지 않는다. 그래서 Jam 작업(DEC-106) 중인 기체가 자기 GCS·피어 링크를 잃고, 링크 상실 정책이 continue가 아니면 재머를 끄게 된다(예제 `ms_tasks_demo_7.json`은 continue로 우회). 선택: (A) 현행 유지, MA·시나리오가 정책으로 대응 (B) 재머 소유 기체의 수신만 면제 (C) 재머와 같은 진영의 수신 면제(주파수 분리를 근사) (D) 링크 프로파일·재머에 주파수대를 두고 겹칠 때만 손실(DEC-030 보류 항목). 제안: C. 근거: 아군 재밍이 자기 C2를 끊는 것은 운용상 주파수 계획으로 피하는 사항이고, 적 재밍이 아군 링크를 끊는 기존 시험(DEC-028)은 그대로 남는다. D는 링크 모델 변경이 커서 나중으로 둔다 | Resolved by DEC-107 |
| OPN-090 | 늦게 붙은 참여자의 시나리오 수신(QA O-53): Core는 적재 직후와 첫 틱 전까지만 `sim/ctrl/scenario`를 1초마다 재발행한다(DEC-037). 실시간 모드에서 Gateway가 그 뒤에 붙으면 시나리오(알려진 기체 목록 DEC-096, 시각 기준 DEC-098)를 못 받거나 늦게 받는다(적합성 8회 중 3회). 선택: (A) Core가 실행 중에도 1초마다 재발행(수신 측 멱등 처리 필요) (B) Core가 `sim/ctrl/scenario` queryable을 두고 늦게 붙은 참여자가 시작 때 조회(계약 추가) (C) Gateway가 시나리오를 받을 때까지 기체 보고 처리를 미룸. 제안: B. 근거: 이미 받은 참여자가 다시 처리하지 않고, 실행 중 붙는 어떤 참여자도 쓸 수 있다. C만으로는 시나리오가 끝내 오지 않는 경우를 풀지 못한다 | Resolved by DEC-109 |
| OPN-091 | A-GRA 하네스용 Gateway 전송 백엔드: OPN-088 실행 결과대로 하네스(ActiveMQ STOMP, `/topic/<UCI 이름>`, UCI XML 본문, 비지속 토픽)에 붙으려면 LA-CAL(OMS JSON·WebSocket)과 별개인 두 번째 전송 백엔드가 필요하다. 구성: STOMP 1.2 클라이언트, 기존 변환기 결과의 UCI XML 직렬화, Rx/Tx 봉투(OPN-085), UUID 32자 hex 변환과 플랫폼 UUID 설정, SchemaVersion 설정(`005.0a.ASK`/`006.0.ASK`), 5.0a에 없는 `MA_NavigationReport`·`MA_Entity` 제외, 선택적 신호 Ack, 하네스보다 먼저 기동. 선택: (A) 지금 5.0a 하네스 기준으로 추가(WP9) (B) 6.0a 하네스 릴리스를 기다린 뒤 추가 (C) 추가하지 않고 설계만 QA 점검에 참고. 제안: A. 근거: 버스·봉투 규칙은 5.0a와 6.0a가 같고 우리 매핑 메시지 대부분이 두 판에서 같아 6.0a로 옮길 때 SchemaVersion·제외 목록만 바뀐다. 내부 버스 결정(DEC-002)과 무관하다 | Resolved by DEC-110 |
| OPN-092 | `MA_SystemNotification`·`QueryDataRequest`(·Status) 미지원: 하네스 MA 묶음 564건 중 386건이 기능 없음이고 그 대부분이 두 계열 때문이다(SystemNotification 93건, QueryDataRequest 계열 약 80건). 전송 백엔드(OPN-091)를 붙여도 통과 범위는 이것이 정한다. 선택: (A) Gateway가 버스에 이미 있는 상태(SystemStatus·TaskStatus·PositionReport 등 최근 값)로 QueryDataRequest에 답하고, 기본 MA·런타임 사건(링크 상실·복구, 작업 거부 등)을 MA_SystemNotification으로 낸다(계약 추가 WP0, WP3·WP9) (B) QueryDataRequest만 Gateway 캐시로 답한다 (C) 지원하지 않는다. 제안: B 먼저, A의 알림은 사건 목록을 정한 뒤. 근거: 조회 응답은 MA를 건드리지 않고 Gateway 안에서 끝나고, 알림은 어떤 사건을 낼지 결정이 필요하다 조회 응답은 DEC-112, `MA_SystemNotification`은 DEC-122로 결정 | Resolved by DEC-112, DEC-122 |
| OPN-093 | 기체 내부 인터페이스(MA-VI, MA-MS)의 하네스 시험: 이 묶음은 하네스가 FA·MS 역할을 해서 붙는 자리가 Gateway가 아니라 기체 안 Agent 포트다. 지금 구조(DEC-094: 기체 내부 메시지는 Gateway 범위 밖, `onboard/**`로만 오감)로는 시험할 수 없다. 선택: (A) 시험 전용 Agent 어댑터가 한 기체의 VI·MS 포트를 STOMP로 내보낸다 (B) 시험하지 않고 C1 표시를 그대로 둔다. 제안: B. 근거: 우리 FA·MS는 시뮬레이터 모델이라 하네스가 대신할 이유가 적고, A는 MA 경계(DEC-013)를 시험용으로 여는 일이다. 필요해지면 A를 다시 본다 | Resolved by DEC-113 |
| OPN-094 | 하네스 배포 조건: 릴리스 1.2.2.a에는 Distribution 표기·라이선스·저작권 표기가 없고 코드는 제3자(shieldai 패키지) 산출물로 보인다. 지금은 하네스 코드·XSD·이미지를 저장소에 넣지 않고 경로·버전·우리 분석 수치만 적는다. 결정 필요: 제공처에 배포 조건을 확인할지, 확인 전까지 QA 자동 시험에 하네스를 넣을지(넣는다면 로컬 설치를 전제) | Resolved by DEC-114 |
| OPN-095 | 늦게 붙은 Gateway의 현재 작업 상태·승인 요청(QA O-54): 작업 상태 보고와 `ApprovalRequest`는 바뀔 때만 나오므로, 실행 중 합류한 Gateway는 합류 전에 시작한 작업의 현재 상태를 외부에 주지 못하고 합류 전 승인 요청에 외부가 답할 수 없다. DEC-109는 시나리오만 조회한다. 선택: (A) Gateway가 합류 때 기체별 최근 작업 상태·미결 승인 요청을 조회한다(Agent 또는 Core queryable, 계약 추가) (B) Agent가 작업 상태·미결 승인 요청을 주기적으로 재발행한다 (C) 지원하지 않고 Gateway를 Core보다 먼저 띄우는 운용 규칙으로 둔다. 제안: C, 필요해지면 A. 근거: 지금 운용과 적합성 시험은 Gateway를 먼저 띄우고, 실행 중 합류는 시험 구성에서만 나온다. A는 MA 포트에 조회 계약을 더하는 일이다 | Resolved by DEC-123 |
| OPN-096 | 발사 뒤 유도 객체 상태의 외부 보고: 6.0a `MunitionInFlight`·`MA_MunitionActive`는 `TimeToImpact`가 필수인데 `StrikeActivity` proto에 도달 예상 시각이 없고 Gateway는 유도 객체 위치를 보지 않는다(DEC-013). 선택: (A) MA가 추정한 도달 예상 시각과 유도 객체 HSA를 `StrikeActivity`에 더한다(계약 변경), (B) 보고하지 않는다. WP9 무장 보고 보강에서 확인 | Resolved by DEC-124 |

## 5. A-GRA 메시지 매핑 (골격)

- 메시지명은 공개 XSD(`A-GRA_MessageDefinitions_v6_0_a.xsd`, Distribution A)에서 가져왔다.
- 내부 메시지명은 구현 단계에서 확정한다.
- 아래는 후보 표다. 내부 메시지와 UCI 메시지의 실제 대응은 proto 옵션(`uci_name`, `uci_also`)이 기준이고, Gateway가 만든 표는 `gateway/TRACE.md`에 있다.
- 구분: `STD`는 UCI/A-GRA 메시지에 대응하고, `EXT`는 자체 확장 메시지다.

| L1 | 시뮬레이터 상호작용 | 후보 UCI/A-GRA 메시지 | 구분 |
|---|---|---|---|
| VI | 비행 명령(HSA/Waypoint/Curve)과 수락·거부 | `MA_FlightCommand`, `MA_FlightCommandStatus` | STD |
| VI | 비행 성능 조회 | `MA_FlightCapability`, `MA_FlightCapabilityStatus` | STD |
| VI | 기체 상태·위치 | `PositionReport`, `MA_PositionReport`, `MA_NavigationReport` | STD |
| VI | 하위 시스템 상태 | `SystemStatus`, `SubsystemStatus` | STD |
| C2 | 임무 부여 | `MA_TaskCommand`, `MA_TaskStatus` | STD |
| C2 | 팀(패키지) 구성 | `MA_PackageManagementCommand`, `MA_PackageManagementCommandStatus` | STD |
| C2 | 운용 사건 알림 | `MA_SystemNotification` | STD |
| C2 | 타격 승인 | `MA_ApprovalRequest`, `MA_ApprovalRequestStatus`, `StrikeConsentRequest` | STD |
| C2 | 운용자 역할(RBAC) | `MA_OperatorRole`, `MA_Authorization` | STD |
| C2 | 편대 형태 지정(RTS 명령) | 대응 메시지 없음 | EXT |
| C2 | 항로점별 행위가 있는 항로 비행(`RouteTask`) | 대응 메시지 없음 | EXT |
| P2P | 리더 선출 | `MA_RaftVoteRequest`, `MA_RaftVoteRequestStatus`, `MA_RaftAppendEntriesRequest`, `MA_LeaderUpdateRequest` | STD |
| P2P | COP 공유 | `MA_Entity`, `MA_PackagePartnerStatusReport` | STD |
| MS | 데이터 전송(DMS) | `MA_TxDataPayloadCommand`, `MA_RxDataPayload` | STD |
| MS | 카메라 | `PO_Command`, `PO_Activity` | STD |
| MS | 재밍 | `EA_Command`, `EA_Activity` | STD |
| MS | 타격·무장 | `StrikeCommand`, `StrikeActivity`, `StoreLoadoutConfiguration`, `MA_WEZ` | STD |
| MP | 임무 계획, 교전 기준 | `MA_MissionPlan`, `MA_EngagementCriteria`, `MA_RoutePlan` | STD |
| MD | 기록·재생 | MCAP (메시지 교환 없음) | — |
| Sim | 일시정지, 배속, 고장 주입, 리셋 | `sim/ctrl/**` 전용 | EXT (외부 비공개) |

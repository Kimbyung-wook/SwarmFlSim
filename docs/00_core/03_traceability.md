# 추적 매트릭스

- 각 요구사항(REQ)이 어떤 제안(PRP)과 결정(DEC)으로 이어지고, 어떤 구현(IMP)과 시험(TC)으로 검증되는지 추적한다.
- ID 규칙은 [01_id_convention.md](01_id_convention.md)를 따른다.
- 각 항목의 정의는 [02_registry.md](02_registry.md)에 있다.

## 갱신 규칙
- IMP를 추가하면 해당 REQ 행의 IMP 열에 적는다. TC도 같은 방식으로 적는다.
- `WP`는 [제안서 §12](00_proposal.md#12-작업-분할wbs과-멀티-에이전트-개발-dec-015)의 작업 패키지다.
- 검증 상태:
  - `-`: 미착수
  - `구현중`
  - `구현완료`: IMP 완료, TC 미통과
  - `검증완료`: 연결된 TC 모두 통과

## 매트릭스

| REQ | PRP | DEC | WP | IMP | TC | 검증 상태 |
|---|---|---|---|---|---|---|
| REQ-UI-001 | PRP-UI-001 | DEC-003, DEC-004, DEC-046, DEC-132, DEC-143 | WP5 | IMP-UI-003~005, 008~010, 012, 014~016, 018~019, 060~068, IMP-INT-001, IMP-UI-084, 087, 099, 101, 104~105 | TC-UI-001~003, 005~006, 008~009, 046~056, TC-INT-001, TC-UI-074~075, 078, 092, 095, 101~102 | 검증완료 |
| REQ-UI-002 | PRP-UI-001 | DEC-003 | WP5 | IMP-UI-006, 016~017, 019, 025~026, 031, 034, 097, IMP-INT-001 | TC-UI-004, 009, 018~019, 090, TC-INT-003 | 검증완료 |
| REQ-UI-003 | PRP-UI-001 | DEC-014, DEC-033, DEC-119, DEC-124 | WP5 | IMP-API-010, IMP-UI-025, 027~032, 034~041, 074~075, 077~083, 085~093, 097~098, 104 | TC-UI-008, 018~025, 061~063, 065~073, 076~085, 089, 091, 101 | 검증완료 |
| REQ-UI-004 | PRP-UI-001, PRP-BHV-001 | DEC-008, DEC-033 | WP5, WP3 | IMP-UI-025, 027, 031, 034~041, IMP-AGT-016~018 | TC-UI-018~025, TC-AGT-016~018 | 검증완료 |
| REQ-UI-005 | PRP-UI-002, PRP-LNK-002 | DEC-011, DEC-031, DEC-032, DEC-091, DEC-132, DEC-143 | WP6, WP4, WP5 | IMP-API-036, IMP-BRG-003, IMP-MON-001~033, IMP-LNK-008~009, 035, IMP-UI-099, 101, 105 | TC-API-020, TC-BRG-013, TC-MON-001~018, 031~033, TC-LNK-001, 004~006, 008~011, 043, TC-QA-163, 246, TC-UI-092, 095, 102 | 검증완료 |
| REQ-UI-006 | PRP-UI-001, PRP-NET-002 | DEC-020, DEC-027, DEC-109, DEC-141 | WP5 | IMP-BRG-001, IMP-UI-021~022, 024, 034, 095, 102, IMP-MON-003 | TC-BRG-010~011, TC-UI-011~017, 019, 087, 095~096, TC-MON-002 | 검증완료 |
| REQ-UI-007 | PRP-UI-001 | DEC-003 | WP5 | IMP-UI-003, 007, 014, 017, 094, 097 | TC-UI-001, 007, 009, 086, 090 | 검증완료 |
| REQ-DYN-001 | PRP-DYN-001 | DEC-007, DEC-137, DEC-144, DEC-146 | WP2, WP7 | IMP-CORE-004, 008, IMP-DYN-001~002, 006, 011~017, IMP-SCN-018~019, 021, IMP-INT-002 | TC-CORE-005, 007~008, 013, 017, TC-DYN-001~003, 009, 011~012, 018~026, TC-SCN-025~026, TC-INT-001, TC-QA-229, 247~249, 255 | 검증완료 |
| REQ-DYN-002 | PRP-DYN-001 | DEC-007, DEC-126, DEC-133, DEC-134, DEC-135, DEC-144, DEC-145, DEC-146 | WP2, WP7, WP10 | IMP-API-028, 037~038, IMP-DYN-001~002, 007, 010~017, IMP-CORE-034, 039, 041, IMP-SCN-017, 020~021 | TC-API-013, 021~022, TC-DYN-001~003, 009, 011, 013, 016~026, TC-CORE-050~051, 056, TC-SITL-001, TC-SCN-024, 027, TC-QA-229, 248~250, 255 | 검증완료 |
| REQ-DYN-003 | PRP-DYN-002, PRP-SIM-002 | DEC-005 | WP1, WP2 | IMP-API-006, IMP-CORE-002, 017, 020, 021, IMP-DYN-004 | TC-CORE-001~006, 009~010, 028~030, 032, 033, TC-DYN-001, 005~008 | 검증완료 |
| REQ-DYN-004 | PRP-DYN-002 | DEC-005, DEC-126 | WP2 | IMP-API-006, IMP-CORE-008, IMP-DYN-003~004, 006, 011 | TC-CORE-013, 017, 050, TC-DYN-001, 004~008, 012, 018~020 | 검증완료 |
| REQ-DYN-005 | PRP-DYN-003 | DEC-012, DEC-064, DEC-066, DEC-133, DEC-138 | WP2, WP8 | IMP-PAY-005, 008~009, 012~013, IMP-CORE-022, 036 | TC-PAY-008~011, 014~019, 022~023, TC-CORE-053, TC-QA-225~228 | 검증완료 |
| REQ-GNC-001 | PRP-GNC-001, PRP-BHV-001 | DEC-013, DEC-034, DEC-126, DEC-133, DEC-134, DEC-135, DEC-144, DEC-145 | WP3 | IMP-API-011, IMP-API-028, 037, IMP-AGT-004, 006~007, 019, 073~074, 090, 094~095, IMP-DYN-013, IMP-CORE-034, 040~041 | TC-API-013, 021, TC-AGT-001~005, 019~023, 178~182, 199, 203, TC-DYN-021, TC-CORE-051, 057, TC-SITL-001~005, TC-QA-247~250 | 검증완료 |
| REQ-BHV-001 | PRP-BHV-001, PRP-SIM-003 | DEC-008, DEC-013, DEC-106, DEC-117, DEC-120, DEC-138, DEC-144 | WP3 | IMP-AGT-002~006, 008~009, 011, 013, 062~064, 067, 075~078, 084, 091~093, 096~099, IMP-INT-003 | TC-AGT-006~013, 015, 168~170, 173, 183~186, 192, 200~202, 204~207, TC-INT-002~003, TC-QA-227~228, 232, 234, 237~239, 244, 247~249, 251~254 | 검증완료 |
| REQ-BHV-002 | PRP-BHV-001, PRP-BHV-003 | DEC-013, DEC-033, DEC-034, DEC-106, DEC-116, DEC-119, DEC-138 | WP3 | IMP-API-010~011, IMP-AGT-011, 013, 016~020, 060, 066, 069, 075, 077, 079, 085~086, IMP-UI-042~044 | TC-AGT-015~023, 150~157, 172, 175, 183, 185, 187, 195, TC-UI-026~027, TC-QA-225~228, 232~235, 237~239, 244 | 검증완료 |
| REQ-BHV-003 | PRP-BHV-001, PRP-BHV-003 | DEC-008, DEC-115, DEC-118, DEC-121 | WP3 | IMP-AGT-014~015, 065, 068, 070, 078, 084~087, 096~098 | TC-AGT-016~019, 171, 174, 176, 186, 192~196, 204~206, TC-QA-232~233, 236~239, 244, 251~254 | 검증완료 |
| REQ-BHV-004 | PRP-BHV-002, PRP-BHV-003 | DEC-001, DEC-070 | WP3 | IMP-API-005, IMP-AGT-005, 012, IMP-EXP-001~004 | TC-AGT-006, 014, TC-EXP-001~007 | 검증완료 |
| REQ-NET-001 | PRP-NET-001, PRP-NET-002, PRP-NET-003, PRP-SIM-002 | DEC-002, DEC-010, DEC-109, DEC-141, DEC-142, DEC-143 | WP0, WP1, WP3, WP4, WP5, WP7, WP9 | IMP-API-001, 003~004, 007, IMP-API-026, 030, 031, 032, 033, 034, 036, IMP-BRG-002~003, IMP-CORE-001, 007, IMP-CORE-032, IMP-GW-035, 057, 059, IMP-LNK-011, 034~035, IMP-LOG-005, 007, 015, IMP-UI-001, 011, 020~022, 101~102, 105, IMP-INT-001, IMP-LOG-009, IMP-API-014, IMP-CORE-014, IMP-AGT-023, 083, IMP-LNK-015~016 | TC-API-001~005, TC-API-012, 016, 017, 018, 020, TC-BRG-012~013, TC-CORE-012, 024~025, TC-CORE-047, TC-GW-047~051, 092, 094, TC-AGT-035~037, 191, TC-LNK-016, 042~043, TC-LOG-014, TC-UI-002, 008, 010~016, 095, 102, TC-INT-001~004, TC-QA-240, 242, 243, 245a, 245~246 | 검증완료 |
| REQ-PRF-001 | PRP-BHV-002, PRP-SIM-001 | DEC-006 | WP1, WP3, WP10 | IMP-CORE-003, 008, IMP-MON-008, IMP-SCN-005, IMP-AGT-010, IMP-INT-002 | TC-CORE-002, 007, 013, TC-MON-009, TC-SCN-001, TC-INT-001 | 검증완료 |
| REQ-PRF-002 | PRP-BHV-002 | DEC-005, DEC-006, DEC-079~084, DEC-086, DEC-087, DEC-100, DEC-108, DEC-121, DEC-126, DEC-136, DEC-142, DEC-143 | WP10, WP1, WP3, WP4, WP5, WP6, WP7 | IMP-AGT-010, IMP-AGT-040~045(043 Superseded by IMP-AGT-052), IMP-AGT-052, IMP-AGT-070, 082, 083, IMP-API-022, IMP-API-025, IMP-API-028, 031, 036, IMP-BRG-003, IMP-CORE-029~030, 035, 037, IMP-LNK-025~026, 032, 034~035, IMP-LOG-012~015, IMP-MON-032~033, IMP-SCN-017, IMP-UI-105 | TC-QA-114~118, TC-QA-133~154, 156, 229~231, 241, 242, 245a, 245~246, TC-AGT-118~131, TC-AGT-142, TC-AGT-176, 191, TC-API-008~009, TC-API-011, 016, 020, TC-BRG-013, TC-CORE-044~045, 052, 054, TC-LNK-030~032, 040, 042~043, TC-LOG-011~014, TC-MON-032~033, TC-UI-102 | 검증완료 |
| REQ-LNK-001 | PRP-LNK-001 | DEC-002, DEC-029, DEC-032, DEC-039, DEC-053, DEC-061, DEC-077 | WP4 | IMP-LNK-001~006, 008, 011, 014~016, 023, 029~031, 036 | TC-LNK-001~002, 004~006, 008~009, 011, 014~015, 024~026, 037~039, 044, TC-QA-232, 237~239 | 검증완료 |
| REQ-LNK-002 | PRP-LNK-001 | DEC-009, DEC-028, DEC-030, DEC-055, DEC-107, DEC-138 | WP4 | IMP-CORE-011, IMP-LNK-007, 010, 012~013, IMP-LNK-028, 033 | TC-CORE-016, TC-LNK-003, 007, 012~013, TC-LNK-036, 041, TC-QA-233, 238 | 검증완료 |
| REQ-LNK-003 | PRP-LNK-001 | DEC-009, DEC-078, DEC-101, DEC-105, DEC-136, DEC-138 | WP3, WP4 | IMP-CORE-011, IMP-LNK-010, IMP-LNK-024, 032~033, IMP-AGT-037~039, IMP-AGT-054~055, IMP-AGT-059, 076~077 | TC-CORE-016, TC-LNK-007, TC-LNK-027~029, 040~041, TC-AGT-094~117, TC-QA-119~126, TC-AGT-144~145, TC-AGT-149, 184~185, TC-QA-202, 227, 230, 233, 235 | 검증완료 |
| REQ-LNK-004 | PRP-LNK-001, PRP-LNK-002 | DEC-008 | WP4 | IMP-LNK-001, 008 | TC-LNK-001, 004~006, 008~009, 011 | 검증완료 |
| REQ-CFG-001 | PRP-CFG-001 | DEC-029, DEC-049, DEC-050, DEC-109, DEC-126, DEC-132, DEC-136, DEC-138, DEC-144 | WP5, WP7 | IMP-API-008~010, 029, IMP-CORE-006~007, 025, 036, IMP-SCN-001, 003, 006~008, 011~017, IMP-UI-100, 103, 106 | TC-API-014, TC-CORE-009, 011~012, 039, 050, 053, TC-SCN-001~002, 004~010, 014~024, TC-UI-093~094, 097~100, 103, TC-QA-232~239 | 검증완료 |
| REQ-CFG-002 | PRP-CFG-001 | DEC-132, DEC-138, DEC-144, DEC-145, DEC-146 | WP7, WP5 | IMP-SCN-001~004, 016, 018~021, IMP-UI-100 | TC-SCN-001~007, 023, 025~027, TC-UI-093 | 검증완료 |
| REQ-CFG-003 | PRP-CFG-001 | DEC-035, DEC-036, DEC-136 | WP1, WP3, WP5, WP7 | IMP-API-012~013, IMP-SCN-009, IMP-CORE-013, IMP-DYN-008, IMP-AGT-021~022, IMP-UI-045~051, 104 | TC-API-006~007, TC-SCN-011, TC-DYN-014, TC-CORE-019~023, TC-AGT-029~034, TC-UI-028~031, 101 | 검증완료 |
| REQ-PAY-001 | PRP-PAY-001, PRP-CFG-001 | DEC-046, DEC-138 | WP8, WP7 | IMP-API-029, IMP-PAY-002, IMP-SCN-010, 015~016 | TC-API-014, TC-PAY-013, TC-SCN-012~013, 022~023 | 검증완료 |
| REQ-PAY-002 | PRP-PAY-001 | DEC-018, DEC-047, DEC-051, DEC-056, DEC-063 | WP8, WP3 | IMP-PAY-001, 003, IMP-CORE-022, IMP-AGT-029~031 | TC-PAY-001~004, 019, TC-CORE-034, 037, TC-AGT-051~062, TC-QA-232, 234, 237~238 | 검증완료 |
| REQ-PAY-003 | PRP-PAY-001, PRP-LNK-001 | DEC-009, DEC-049, DEC-052 | WP8, WP4 | IMP-PAY-004, IMP-CORE-022, 024~025 | TC-PAY-005, TC-CORE-035, 038~039, TC-QA-233, 238~239 | 검증완료 |
| REQ-PAY-004 | PRP-PAY-001, PRP-DYN-003 | DEC-012, DEC-064, DEC-066, DEC-067, DEC-119, DEC-124, DEC-133, DEC-138, DEC-144 | WP8 | IMP-PAY-005~006, 008~016, IMP-CORE-022, 033, 036 | TC-PAY-006~011, 015~026, TC-CORE-034, 049, 053, TC-QA-065~068, 075~077, 225~228, 234, 239, 247, 251, 253~254 | 검증완료 |
| REQ-PAY-005 | PRP-PAY-001, PRP-DYN-003 | DEC-012, DEC-019 | WP8, WP9 | IMP-PAY-002, 006, IMP-GW-040 | TC-PAY-006, 009, 013, TC-GW-070~073, TC-QA-234 | 검증완료 |
| REQ-SIM-001 | PRP-SIM-001 | DEC-017 | WP8 | IMP-CORE-010, IMP-PAY-007 | TC-CORE-015, TC-PAY-012, TC-QA-238 | 검증완료 |
| REQ-SIM-002 | PRP-SIM-002 | DEC-005, DEC-039, DEC-054, DEC-102, DEC-138 | WP1, WP3, WP4 | IMP-CORE-002, 007, IMP-SCN-006, IMP-LNK-022, IMP-AGT-036, IMP-LNK-027 | TC-CORE-001~006, 009~010, 012, 048, TC-SCN-008, TC-LNK-023, TC-AGT-088~093, TC-QA-106~108, 113, 162, 226, 228, 232~239, TC-LNK-033~035 | 검증완료 |
| REQ-SIM-003 | PRP-UI-001 | DEC-004, DEC-016, DEC-053, DEC-057, DEC-059, DEC-060, DEC-061 | WP5, WP2 | IMP-CORE-009, 023, 026~027, IMP-DYN-005, 009, IMP-SCN-002, 005, IMP-UI-002, 013, 069~073 | TC-CORE-014, 036~037, 040~042, TC-DYN-008, 010, 015, TC-SCN-001~003, TC-UI-009, 057~060, TC-QA-232 | 검증완료 |
| REQ-LOG-001 | PRP-LOG-001 | DEC-011, DEC-031, DEC-142 | WP7 | IMP-LOG-001~006, 008~016, IMP-INT-001 | TC-LOG-001~015, TC-INT-004, TC-QA-242 | 검증완료 |
| REQ-STD-001 | PRP-STD-001, PRP-STD-002, PRP-GNC-001 | DEC-013, DEC-014, DEC-068, DEC-069, DEC-071, DEC-072, DEC-073, DEC-075, DEC-076, DEC-077, DEC-088~090, DEC-092~099, DEC-103, DEC-104, DEC-110~115, DEC-118~119, DEC-122, DEC-124~125, DEC-127~131, DEC-138, DEC-139, DEC-140, DEC-141, DEC-142 | WP0, WP9, WP3, WP1, WP4, WP5, WP8 | IMP-API-002, 005, 024, 027, 029, 030, 031, 033, 035, IMP-GW-001~061, IMP-SCN-012, IMP-UI-076, 096, 098, IMP-AGT-032~035, 051, 053, 056~057, 061, 065, 068~069, 071~072, 075~078, 080~081, 083, 088~089, 098~099, IMP-LNK-034, IMP-CORE-028, 031, 033, 036, IMP-PAY-010~013, 016 | TC-API-010~011, 014, 015, 016, 019, TC-GW-001~095, TC-SCN-015~016, TC-UI-064, 088, 091, TC-QA-069~074, 078~113, TC-AGT-063~087, 139~141, 143, 146~147, 158~167, 171, 174~175, 177, 183~186, 188~191, 197~198, 206~207, TC-LNK-042, TC-CORE-043, 046, 049, 053, TC-PAY-020~023, 026, TC-QA-158~161, TC-QA-164~189, 193, 197, 225~228, 234, 236~237, 239, 242, 243, 253~254 | 검증완료 |

## 구현·시험 항목

- WP별 IMP·TC 상세(내용, 위치, 근거, 시험 결과)는 각 디렉터리의 `TRACE.md`에 있다: `core/`, `dynamics/`, `datalink/`, `bridge/`, `ui/`, `ui/monitor/`, `scenario/`, `logger/`, `agent/`, `algorithms/`, `payload/`, `gateway/`, `examples/plugins/`. 위 매트릭스는 그 근거 열(REQ, DEC)로부터 모은 것이다.
- `검증완료`는 그 REQ의 범위를 구현했고 연결된 TC가 모두 통과한 경우다. 일부만 구현했으면 TC가 통과해도 `구현중`으로 둔다.
- 아래 첫 표는 WP0(`API`) 항목, 둘째 표는 통합(`INT`) 항목이다. 통합 실행 방법과 확인 화면은 [20_p0_demo.md](../40_reports/20_p0_demo.md)에 있다.

| ID | 내용 | 위치 | 근거 |
|---|---|---|---|
| IMP-API-001 | 모노레포 루트 빌드: CMake 프리셋(MSVC+vcpkg, MSYS2, Linux), uv workspace | `CMakeLists.txt`, `CMakePresets.json`, `vcpkg.json`, `pyproject.toml` | DEC-001, DEC-010, DEC-021, DEC-022 |
| IMP-API-002 | Protobuf 스키마 `swarm.v1`, A-GRA 매핑 옵션 | `proto/swarm/v1/` | PRP-STD-001, DEC-013, DEC-014 |
| IMP-API-003 | Zenoh 키 체계 (Python, C++) | `api/*/keys.*` | PRP-NET-003 |
| IMP-API-004 | ASB 버스 계약, 인메모리 백엔드 | `api/*/bus.*` | PRP-NET-001 |
| IMP-API-005 | MA/FA 플러그인 API, L1 포트 | `api/python/src/swarm_api/{ports,plugin}.py`, `api/cpp/include/swarm/api/plugin.hpp` | PRP-BHV-001, PRP-BHV-002, DEC-008, DEC-013 |
| IMP-API-006 | Core ⇄ 동역학 인터페이스. 0.2.0: `to_kinematic`에 `Environment` | `api/cpp/include/swarm/api/dynamics.hpp` | PRP-DYN-002, DEC-005, DEC-023 |
| IMP-API-007 | 공용 버스 라이브러리 `swarm_bus`(InMemory, Zenoh, `open_bus`, 공통 명령행 옵션)와 Python `open_bus` | `bus/`, `api/python/src/swarm_api/bus.py` | PRP-NET-001, DEC-026 |
| IMP-API-008 | 계약 0.2.0: `Scenario`·`MapSpec`·`RunSpec` 메시지, `LoadScenario.scenario` | `proto/swarm/v1/sim.proto` | DEC-024, DEC-025 |
| IMP-API-009 | 계약 0.3.0: `LinkProfile`·`Scenario.link_profiles`, `JamZoneEvent.area`, `SimStatus.replay`, 데이터링크 판정 규칙 | `proto/swarm/v1/{link,sim,truth}.proto`, `docs/00_core/10_contracts.md` §3.3 | DEC-028~032 |
| IMP-API-010 | 계약 0.4.0: `HoldTask` 매개변수, `RouteTask`·`RouteWaypoint`·`LoiterAction`·`ReconAction`, 지도 임무 명령 규칙 | `proto/swarm/v1/c2.proto`, `docs/00_core/10_contracts.md` §3.3 | DEC-033 |
| IMP-API-011 | 계약 0.5.0: `RacetrackShape`(HoldTask·LoiterAction), VI `RacetrackCurve`, 유도 방식 매개변수 규칙 | `proto/swarm/v1/{c2,vi}.proto`, `docs/00_core/10_contracts.md` §3.3 | DEC-034 |
| IMP-API-012 | 계약 0.6.0: `ParamLayer`·`ParamSpec`·`EntitySpec.dynamics_params`, `ParamOwner`·`SetParams`·`EntityParams`, 키 `sim/param/<entity>/<owner>`, 플러그인 `ParamDef`·`PARAMS`·`on_params`·`resolve_params`, `DynamicsModel::param_descs` | `proto/swarm/v1/{entity,sim}.proto`, `api/*/keys.*`, `api/python/src/swarm_api/plugin.py`, `api/cpp/include/swarm/api/dynamics.hpp`, `docs/00_core/10_contracts.md` §3.3·§5 | DEC-035 |
| IMP-API-013 | 계약 0.7.0: `ParamSpec.choices`, 거부 사유 `choice`, `ParamDef.choices` | `proto/swarm/v1/{entity,sim}.proto`, `api/python/src/swarm_api/plugin.py`, `docs/00_core/10_contracts.md` | DEC-036 |
| IMP-API-014 | 계약 0.8.0: 키 `sim/ctrl/scenario`, lockstep 준비 신호 `FrameDone{frame=0}` | `api/*/keys.*`, `docs/00_core/10_contracts.md` §3.2~3.3 | DEC-037 |
| IMP-API-015 | 계약 0.9.0: `SimStatus.waiting_participants`, 참여자 응답 없음·재생 한계 규칙 | `proto/swarm/v1/sim.proto`, `docs/00_core/10_contracts.md` §3.2 | DEC-041, DEC-042 |
| IMP-API-016 | 버스 QoS: lockstep 경로 키 BLOCK, 전 키 우선순위 DATA·비express (C++·Python) | `bus/src/zenoh_bus.cpp`, `api/python/src/swarm_api/bus.py` | DEC-043 |
| IMP-API-017 | 계약 0.10.0: `FrameDone.sent_count`, 송신 개수 장벽 규칙 | `proto/swarm/v1/sim.proto`, `docs/00_core/10_contracts.md` §3.3 | DEC-044 |
| IMP-API-018 | lockstep rx 소비 시점 문구를 틱 f-1 기준으로 정정 | `docs/00_core/10_contracts.md` §3.3 | DEC-045 |
| IMP-API-019 | P5 착수: WP8 Payload 지시문, SENSOR 고장 효과 정의 | `docs/00_core/11_wp_briefs.md` WP8 | DEC-046, DEC-047 |
| IMP-API-020 | 계약 0.12.0: rx 불변식 `rx_time_us >= T_k`, 재밍 수신단 기준 명시, 상태 변화 보고 최대 빈도, DEM 파일 형식 | `docs/00_core/10_contracts.md` §3.3·§6·§7 | DEC-054, DEC-055, DEC-056, DEC-053 |
| IMP-API-021 | 계약 0.13.0: `StrikeActivity` 무장별 보고 키, 종료 무장 키의 전체 보고 제외 | `docs/00_core/10_contracts.md` §3 임무장비 상태 보고 | DEC-063 |
| IMP-API-022 | 계약 0.18.0: Python `Bus.subscribe(..., ordered=True)` 순서 보존 구독, ZenohBus 직접 콜백 | `api/python/src/swarm_api/bus.py`, `docs/00_core/10_contracts.md` §3.4 | DEC-083 |
| IMP-API-023 | D-34: Zenoh 미발견 시 CMake 경고, `SWARM_REQUIRE_ZENOH=ON`이면 구성 실패 | `bus/CMakeLists.txt` | DEC-022, DEC-026 |
| IMP-API-024 | 모의 시각 기준 `RunSpec.epoch_utc_us`, 계약 0.20.0, 계약 §1 시간 규칙 | `proto/swarm/v1/sim.proto`, `api/python/src/swarm_api/__init__.py`, `docs/00_core/10_contracts.md` | DEC-098 |
| IMP-API-025 | Python `ZenohBus.put`이 키마다 발행자를 한 번 선언해 다시 쓴다(QoS·혼잡 정책은 세션 put과 같음, 상한 `MAX_DECLARED_PUBLISHERS` 16384 넘는 키는 세션 put, close에서 정리). 구독이 많은 발행 세션의 경로 계산 비용을 줄인다(Agent 자기 구독 705개에서 tx put 약 40 → 9 µs, ControlBatch 22 → 2 µs) | `api/python/src/swarm_api/bus.py` | OPN-077, DEC-086, DEC-100, QA O-52 |
| IMP-API-026 | 버스 조회 API: C++ `swarm::Bus::serve`·`get`(기본 구현은 `std::logic_error`), `InMemoryBus`(동기식, 키 표현 포함 관계로 응답자 선택), `ZenohBus`(queryable·`Session::get` FIFO 채널, timeout ms). Python `Bus.serve`·`get`, `InMemoryBus`, `ZenohBus`(`declare_queryable`·`get`, 정상 응답만). 응답 샘플의 키·encoding을 보존한다 | `api/cpp/include/swarm/api/bus.hpp`, `bus/src/zenoh_bus.cpp`, `api/python/src/swarm_api/bus.py` | DEC-109, OPN-090 (TC-API-012) |
| IMP-API-027 | 계약 0.25.0 스키마 및 `gateway/` 루트 `uv` 워크스페이스 통합: `RaftVoteRequest`·`RaftVoteResponse`·`RaftAppendEntries`, `GroupAssignment` STD 승격·`GroupAssignmentStatus`, `SystemNotification`, `WeaponEngagementZone`, `StrikeActivity.time_to_impact_s` | `proto/swarm/v1/{p2p,c2,ms}.proto`, `api/python/src/swarm_api/`, `pyproject.toml`, `gateway/pyproject.toml`, `docs/00_core/10_contracts.md` | DEC-115, DEC-118, DEC-119, DEC-122, DEC-124, DEC-125, DEC-128 (TC-API-011) |
| IMP-API-028 | 계약 0.26.0 스키마 및 C++ API 확장: `KinematicState.acceleration_ned_mps2`·`KinematicSample::acc_ned_mps2` 추가, `CONTRACT_VERSION` `0.26.0` 갱신, 1 Hz `SystemStatus`·`GcsHeartbeat` 50프레임 분산 발행 기준 명시 | `proto/swarm/v1/entity.proto`, `api/cpp/include/swarm/api/dynamics.hpp`, `api/python/src/swarm_api/__init__.py`, `api/python/pyproject.toml`, `docs/00_core/10_contracts.md` | DEC-134, DEC-136 (TC-API-013) |
| IMP-API-029 | 계약 0.27.0 스키마 및 계약 명세 확장: `PayloadSpec.deployed_autonomy`/`deployed_link_profile`/`deployed_dynamics`/`deployed_airframe`/`deployed_payloads` 및 `EntitySpec.stowed`/`carrier_entity`/`carrier_payload_id` 추가(미설정 시 기존 fire-and-forget 하위 호환), 초기 임무 `onboard/<fpv>/MissionPlan` 규칙, `CONTRACT_VERSION` `0.27.0` 갱신 | `proto/swarm/v1/entity.proto`, `api/python/src/swarm_api/__init__.py`, `api/python/pyproject.toml`, `uv.lock`, `docs/00_core/02_registry.md`, `docs/00_core/10_contracts.md` | DEC-138, DEC-139 (TC-API-014) |
| IMP-API-030 | 계약 0.28.0 스키마·키·문서 고정: `vi.proto` `uci_also` 확장(`PositionReport`/`MA_FlightCapabilityStatus`/`SubsystemStatus`), `c2.proto` 기체 측 DMS STD(`DataPayloadTx`/`DataPayloadRx`), `sim.proto` late-join 스냅샷(`AgentStateSnapshot`), 키 `sim/ctrl/agent_state`(`SIM_CTRL_AGENT_STATE`/`kSimCtrlAgentState`), `CONTRACT_VERSION` `0.28.0` 갱신 및 `DEC-141` 등록 | `proto/swarm/v1/{vi,c2,sim}.proto`, `api/python/src/swarm_api/`, `api/cpp/include/swarm/api/keys.hpp`, `api/python/pyproject.toml`, `docs/00_core/02_registry.md`, `docs/00_core/10_contracts.md` | DEC-141, REQ-STD-001 (TC-API-015) |
| IMP-API-031 | A-GRA MA L1 선택적 Cyclone DDS 백엔드(B안, Phase 1): `SWARM_BUS_WITH_DDS=OFF` 기본 옵션, `vcpkg.json` 선택 `dds` feature, `bus/idl/swarm_dds.idl`(`SwarmEnvelope`·`lacal::CalEnvelope`), C++ `DdsBus`(`bus/src/dds_bus.cpp`), Python `DdsBus`(`api/python/src/swarm_api/dds_bus.py`, GIL 회피 단일 `WaitSet` 스레드)·`dds_available()`·`open_l1_bus()`, Silent fallback 금지, GitHub Actions `dds-linux` 선택 잡 | `CMakeLists.txt`, `vcpkg.json`, `bus/`, `api/python/`, `.github/workflows/ci.yml`, `docs/00_core/02_registry.md`, `docs/00_core/10_contracts.md`, `docs/10_architecture/60_dds_l1_design.md` | DEC-142, DEC-026, REQ-NET-001, REQ-STD-001 (TC-API-016) |
| IMP-API-032 | 타 PC·OS 이식성 정비 및 로컬 환경 설정 체계: `swarm.env.example`·`.gitignore`(`swarm.env`, `CMakeUserPresets.json`), 공용 로더 `scripts/swarm_env.py`, 대표 경로 자동 탐색→미발견 항목만 질의/검증 CLI & `tkinter` GUI `scripts/env_setup.py`(`check`/`init`/`gui`), `qa/build_{all,debug}.bat`·`qa/test_dds_l1_e2e.py`·`qa/test_net_wsl_distributed.py`·`qa/harness.py`·`scripts/run_p0_demo.py` 하드코딩 절대경로 제거 및 이식 매뉴얼 `docs/10_architecture/61_portable_setup.md` | `swarm.env.example`, `.gitignore`, `scripts/swarm_env.py`, `scripts/env_setup.py`, `qa/build_all.bat`, `qa/build_debug.bat`, `qa/test_dds_l1_e2e.py`, `qa/test_net_wsl_distributed.py`, `qa/harness.py`, `scripts/run_p0_demo.py`, `docs/10_architecture/61_portable_setup.md`, `README.md`, `docs/00_core/10_contracts.md` | DEC-022, REQ-NET-001 (TC-API-017) |
| IMP-API-033 | Windows MSVC Cyclone DDS(`msvc-release-dds`, `SWARM_BUS_WITH_DDS=ON`) 실빌드·호환 보완 및 Win↔Linux(`Ubuntu-26.04`) `--l1-bus dds` 크로스 OS 분산 E2E: `CMakePresets.json` `msvc-release-dds` 프리셋, `vcpkg.json` `cyclonedds` feature 정렬, Windows `DdsBus` C++/Python 파일 URI(`file:///`)·`CYCLONEDDS_URI` 경로 정규화 및 `qa/test_dds_cross_os.py` 양방향 실스택 검증 | `CMakePresets.json`, `vcpkg.json`, `bus/src/dds_bus.cpp`, `api/python/src/swarm_api/dds_bus.py`, `api/python/tests/test_dds_bus.py`, `scripts/swarm_env.py`, `qa/test_dds_cross_os.py` | DEC-142, DEC-022, REQ-NET-001, REQ-STD-001 (TC-QA-243) |
| IMP-API-034 | Ubuntu 26.04 LTS 멀티스테이지 Docker 패키징 및 Compose 오케스트레이션: `.dockerignore`(실험·캐시·대용량 타일 제외), `Dockerfile`(Zenoh 1.10.2·MCAP v2.2.0·Cyclone DDS 0.10.5 Release C++ 빌드 + multiarch `CYCLONEDDS_HOME=/opt/cyclonedds` + Python 3.12 `uv` + `api/python[dds]` + `gen_proto.py`, 이미지 `3.6GB`), `docker-compose.yml`(기본 스택 `datalink`/`agent`/`bridge`/`core`, `SWARM_L1_BUS` `zenoh`/`dds` 전환, 선택 프로필 `gateway`·`ui`) 및 문서화 | `.dockerignore`, `Dockerfile`, `docker-compose.yml`, `docs/10_architecture/61_portable_setup.md`, `README.md` | DEC-022, DEC-142, REQ-NET-001 (TC-API-018) |
| IMP-API-035 | 계약 0.29.0 스키마·포트·문서 고정: `mp.proto` 양방향 임무 계획 변경 요청/상태 STD(`PlanModificationRequest`→`MA_PlanModificationRequest`, `PlanModificationStatus`→`MA_PlanModificationRequestStatus`, `CommandState state`, `L1_INTERFACE_MP`), `MPPort.plan_modification_requests()`/`MPPort.send()`, `CONTRACT_VERSION` `0.29.0` 갱신 | `proto/swarm/v1/mp.proto`, `api/python/src/swarm_api/{__init__,ports}.py`, `api/python/pyproject.toml`, `docs/00_core/10_contracts.md` | DEC-130, OPN-087, REQ-STD-001 (TC-API-019) |
| IMP-API-036 | 계약 0.30.0 스키마·키·브리지 v2 계약 고정: `link.proto` 1 Hz 트래픽 집계(`EntityLinkStats`, `PairLinkStats`, `LinkStatsAggregate`, `MAPPING_CLASS_SIM`), 키 `link/stats/aggregate`(`LINK_STATS_AGGREGATE`/`kLinkStatsAggregate`), WebSocket 브리지 프로토콜 v2(`ver=2\|sub_id\|flags`, v1 하위호환) 계약 명세, `CONTRACT_VERSION` `0.30.0` 갱신 | `proto/swarm/v1/link.proto`, `api/python/src/swarm_api/{__init__,keys}.py`, `api/cpp/include/swarm/api/keys.hpp`, `api/python/pyproject.toml`, `docs/00_core/10_contracts.md` | DEC-143, OPN-033, OPN-034, REQ-PRF-002 (TC-API-020) |
| TC-API-001 | 키 생성, 엔티티 ID 검증, 키 표현식 일치 | `api/python/tests/test_keys.py` | IMP-API-003 |
| TC-API-002 | InMemoryBus 발행·구독·해제 | `api/python/tests/test_bus.py` | IMP-API-004 |
| TC-API-003 | C++ 키·버스, 생성 코드 링크 | `api/cpp/tests/test_api.cpp` | IMP-API-002~004 |
| TC-API-004 | C++ `open_bus` 백엔드 선택·명령행 옵션, Zenoh 두 세션 간 송수신·인코딩 보존 | `bus/tests/test_bus.cpp` | IMP-API-007 |
| TC-API-005 | Python `open_bus` 백엔드 선택, Zenoh 두 세션 간 송수신 | `api/python/tests/test_open_bus.py` | IMP-API-007 |
| TC-API-006 | 매개변수 해석: 기본값·재정의, 거부 사유(unknown·type·range·not_runtime)와 거부 시 기존 값 유지 | `api/python/tests/test_plugin.py` | IMP-API-012 |
| TC-API-007 | 허용 목록 밖 문자열은 `choice`로 거부하고 기존 값을 유지한다 | `api/python/tests/test_plugin.py` | IMP-API-013 |
| TC-API-008 | 두 Zenoh 세션 사이에서 서로 다른 키 둘을 번갈아 보낼 때 `ordered=True` 구독 둘의 콜백 순서가 송신 순서와 같다. memory 백엔드도 `ordered`를 받는다 | `api/python/tests/test_open_bus.py` | IMP-API-022 |
| TC-API-009 | Zenoh put 경로 비용 측정 도구 (`swarm_bus_bench`, ctest 제외). 2026-11-15 측정 2.5~3.2 µs/put, 키 정규화 생략은 이득 없음 | `bus/bench/bench_put.cpp` | DEC-086 |
| TC-API-010 | 계약 버전 0.20.0, `epoch_utc_us` 기본 0과 직렬화 왕복 | `api/python/tests/test_contract_epoch.py` | DEC-098 |
| TC-API-011 | 선언한 발행자 송신: 키·페이로드·encoding 동일, 키 다섯 개를 섞은 300건의 송신 순서 유지, 상한을 넘는 키는 세션 put, close 뒤 발행자 정리 | `api/python/tests/test_open_bus.py` | OPN-077, DEC-043, DEC-083 |
| TC-API-012 | 조회: memory(키·페이로드·encoding, 와일드카드 조회, 응답자 없음·해제 뒤 빈 목록), Zenoh 다른 세션·같은 세션 응답과 해제 뒤 빈 목록. C++·Python 각각 | `bus/tests/test_bus.cpp`, `api/python/tests/test_open_bus.py` | IMP-API-026 |
| TC-API-013 | 계약 0.26.0: `CONTRACT_VERSION == "0.26.0"`, `KinematicState.acceleration_ned_mps2` 기본값·직렬화 왕복(`NavigationReport` 포함), C++ `KinematicSample::acc_ned_mps2` 기본 0 초기화 | `api/python/tests/test_contract_epoch.py`, `api/cpp/tests/test_api.cpp` | IMP-API-028, DEC-134 |
| TC-API-014 | 계약 0.27.0: `CONTRACT_VERSION == "0.27.0"`, `PayloadSpec.deployed_*` 및 `EntitySpec.stowed`/`carrier_*` C++·Python 왕복 직렬화 및 미설정 시 하위 호환 | `api/python/tests/test_contract_epoch.py`, `api/cpp/tests/test_api.cpp` | IMP-API-029, DEC-138 |
| TC-API-015 | 계약 0.28.0: `CONTRACT_VERSION == "0.28.0"`, `vi.proto` `uci_also` 확장(`PositionReport`/`MA_FlightCapabilityStatus`/`SubsystemStatus`), `DataPayloadTx`/`DataPayloadRx`/`AgentStateSnapshot` C++·Python 왕복 직렬화 및 `SIM_CTRL_AGENT_STATE`/`kSimCtrlAgentState` 검증 | `api/python/tests/test_contract_epoch.py`, `api/cpp/tests/test_api.cpp` | IMP-API-030, DEC-141 |
| TC-API-016 | 선택적 Cyclone DDS 백엔드: C++/Python Silent fallback 금지·`parse_bus_arg`·`open_l1_bus`·토픽/파티션/유니캐스트 XML 단위 시험, WSL2 라이브 C++ `swarm_bus_tests`(100/100)·Python `test_dds_bus.py`(20/20, `ordered=True` 200건·`agra_lacal` `CalEnvelope` 양방향 와이어 호환)·C++↔Python 2-프로세스 교차 DDS 실통신(`SwarmEnvelope`·`CalEnvelope`) | `bus/tests/test_bus.cpp`, `bus/tests/dds_interop_helper.cpp`, `api/python/tests/test_open_bus.py`, `api/python/tests/test_dds_bus.py` | IMP-API-031, DEC-142 |
| TC-API-017 | 이식 환경 설정 검증: `swarm_env.py` 파싱(`export`/따옴표/`#`/`~`/`$VAR`)·우선순위(`override`)·`build_cmake_prefix_path`·빌드 경로 해석, `env_setup.py check`/`init`(대화형 자동 탐지 생략·미발견 항목만 질의 및 시그니처 검증·비대화형 파이프·`CMakeUserPresets.json` v6 생성), 4개 스크립트(`qa/build_{all,debug}.bat`, `qa/test_dds_l1_e2e.py`, `qa/test_net_wsl_distributed.py`) 하드코딩 절대경로 0건 회귀 가드 | `api/python/tests/test_env_setup.py` | IMP-API-032, DEC-022, REQ-NET-001 |
| TC-API-018 | Ubuntu 26.04 LTS Docker 컨테이너(`swarmflsim:ubuntu26.04`, `3.6GB`) 4종 실검증: C++ `ctest` 101/101 통과(`5.08s`), Python `test_open_bus.py`+`test_dds_bus.py` 20/20 통과(0 skipped, `0.89s`), `qa/test_dds_l1_e2e.py -k determinism` PASSED(`6.34s`), `docker compose config` 경고 0 및 `docker compose up -d` 4개 서비스(`datalink`/`agent`/`bridge`/`core`) 정상 기동·정리 | `Dockerfile`, `docker-compose.yml` | IMP-API-034, DEC-142, REQ-NET-001 |
| TC-API-019 | 계약 0.29.0: `CONTRACT_VERSION == "0.29.0"`, `PlanModificationRequest`/`PlanModificationStatus` STD 옵션(`MA_PlanModificationRequest`/`MA_PlanModificationRequestStatus`, `L1_INTERFACE_MP`) 및 C++·Python 왕복 직렬화 검증 | `api/python/tests/test_contract_epoch.py`, `api/cpp/tests/test_api.cpp` | IMP-API-035, DEC-130, OPN-087 |
| TC-API-020 | 계약 0.30.0: `CONTRACT_VERSION == "0.30.0"`, `LinkStatsAggregate`/`EntityLinkStats`/`PairLinkStats`(`MAPPING_CLASS_SIM`) 및 `LINK_STATS_AGGREGATE`/`kLinkStatsAggregate`(`link/stats/aggregate`) C++·Python 왕복 직렬화 검증 | `api/python/tests/test_contract_epoch.py`, `api/cpp/tests/test_api.cpp` | IMP-API-036, DEC-143, OPN-034 |

| ID | 내용 | 위치 | 근거 |
|---|---|---|---|
| IMP-INT-001 | P0 데모 실행기 `live`·`replay`: Logger·Datalink·Agent·브리지·Core·UI(·Monitor)를 실제 Zenoh 버스(완전 연결 tcp, 멀티캐스트 끔)로 띄우고 시나리오 .pb 내보내기, 프로세스별 로그, Ctrl+C·STOP 파일 정상 종료 | `scripts/run_p0_demo.py` | DEC-015, DEC-026, DEC-027, DEC-031, REQ-NET-001 |
| IMP-INT-002 | 통합 시나리오: 2-DoF 고정익 20대(4×5 격자, 1200 m, 20 m/s, MA `waypoint`) + GCS 1, realtime 50 Hz, 전원 hold 임무 | `scenario/examples/p0_demo_20.json` | REQ-DYN-001, REQ-PRF-001, DEC-007, DEC-029 |
| IMP-INT-003 | 실행기 `probe`: GCS로 버스에 붙어 UI와 같은 LinkEnvelope(TaskCommand move_to)를 보내고 truth/state 도달·TaskStatus 수신을 판정 | `scripts/run_p0_demo.py` | DEC-013, DEC-014, REQ-BHV-001 |
| IMP-INT-004 | 실행기 `probe --kind hold\|racetrack\|route\|params`: 임무 명령(UI와 같은 TaskCommand) 실제 비행 궤적 판정, `SimCommand.set_params`로 FA·MA·동역학 변경·거부·복원과 `sim/param/<entity>/<owner>` 발행 판정 | `scripts/run_p0_demo.py` | DEC-013, DEC-033, DEC-034, DEC-035, REQ-BHV-001, REQ-CFG-003 |
| IMP-INT-005 | 실행기 `live --lockstep --rate --late-agent-s`: lockstep에서 Core만 `--scenario`를 받고 Datalink·Agent는 `sim/ctrl/scenario`로 수신(DEC-037). 참여자는 시나리오의 `run.mode`로 준비 신호를 정하므로 내보내는 시나리오에 `run.mode=lockstep`·`rate`·`participants`를 넣는다. `probe --kind params`에 `racetrack_guidance=foo` → `choice` 거부 판정 추가 | `scripts/run_p0_demo.py` | DEC-036, DEC-037, DEC-005 |
| TC-INT-001 | live: UI(source=bus) 2D 지도에 20대 + GCS 표시, 연결·실행 상태 | `docs/40_reports/20_p0_demo.md` §5, `docs/img/p0_demo/01_*.jpg` | IMP-INT-001~002 |
| TC-INT-002 | probe: MoveTo → C2 → Datalink → Agent → 기체 300 m 안 도달, TaskStatus ACCEPTED·EXECUTING·COMPLETED가 GCS에 도착 | `scripts/run_p0_demo.py probe` | IMP-INT-001, IMP-INT-003 |
| TC-INT-003 | UI 드래그 선택 + 우클릭 MoveTo → 선택 5대 도달, UI에 완료 100% | `docs/img/p0_demo/02~05_*.jpg` | IMP-INT-001 |
| TC-INT-004 | live 기록 MCAP 재생 → `SimStatus.replay`=true, Monitor `재생 (MCAP)` 배지, UI에 기동 재현 | `scripts/run_p0_demo.py replay`, `docs/img/p0_demo/06~08_*.jpg` | IMP-INT-001, IMP-LOG-008~009 |
| TC-INT-005 | probe hold·racetrack·route: 임무 명령이 C2 → Datalink → Agent → Core로 실제 선회·레이스트랙·항로 비행, TaskStatus 수신 | `scripts/run_p0_demo.py probe --kind …` | IMP-INT-004 |
| TC-INT-006 | probe params(fa·ma·dynamics): runtime 항목 변경 반영, unknown·range·not_runtime 거부 사유와 기존 값 유지 | `scripts/run_p0_demo.py probe --kind params` | IMP-INT-004 |
| TC-INT-007 | UI: 12대 선택 → 레이스트랙 선회 임무 전송 → 수행 표시·비행, 매개변수 패널 적용·범위 검증·기본값 복원 | `docs/img/p0_demo/09~10_*.jpg` | IMP-INT-001, IMP-INT-004 |
| TC-INT-008 | lockstep: Core만 `--scenario`로 시작, Datalink·Agent에는 시나리오를 주지 않아도 `sim/ctrl/scenario`로 받아 준비 신호 후 첫 틱이 나가고 probe move 통과 | `scripts/run_p0_demo.py live --lockstep` | IMP-INT-005 |
| TC-INT-009 | lockstep 지각 참여자: Core 뒤 6 s에 Agent를 켜도 준비 신호 후 첫 틱이 나간다 | `scripts/run_p0_demo.py live --lockstep --late-agent-s 6` | IMP-INT-005 |
| TC-INT-010 | probe params: `racetrack_guidance=foo`가 `choice`로 거부되고 기존 값 유지 | `scripts/run_p0_demo.py probe --kind params` | IMP-INT-005 |
| TC-INT-011 | UI·Monitor 재확인: 12대 선택 시 `전송` 버튼 비가림, 재생 표시·버튼 비활성, 3배속 재생 Monitor 링크 지연 정상 | `docs/img/p0_demo/11~14_*.jpg` | IMP-INT-001 |
| TC-QA-001 | s1 6기 3-DoF 편대 120 s 안정성 | `qa/run_qa.py --only 001` | DEC-005 |
| TC-QA-002 | s2 20기 임무 혼합(hold·route·racetrack·search_area) 240 s | `qa/run_qa.py --only 002` | DEC-005 |
| TC-QA-003 | s3 불완전 링크 프로파일, 거리 밖 기체 | `qa/run_qa.py --only 003` | DEC-032 |
| TC-QA-004 | s4 적·표적·센서·무장 선언 시나리오 견고성 | `qa/run_qa.py --only 004` | DEC-017, DEC-018, DEC-019 |
| TC-QA-005 | s5 2/3-DoF·기체 혼합, dof5/dof6 적재 | `qa/run_qa.py --only 005` | DEC-017 |
| TC-QA-006 | 50기 lockstep 2배속 부하 | `qa/run_qa.py --only 006` | DEC-005 |
| TC-QA-007 | 100기 lockstep 1배속 부하 | `qa/run_qa.py --only 007` | DEC-005 |
| TC-QA-008 | 100기 flocking(P2P) 부하 | `qa/run_qa.py --only 008` | DEC-005 |
| TC-QA-009 | 100기 realtime 실시간성 | `qa/run_qa.py --only 009` | DEC-005 |
| TC-QA-010 | 통제 명령: pause·resume·step·set_rate·reset | `qa/run_qa.py --only 010` | DEC-014 |
| TC-QA-011 | 모드 전환 lockstep·realtime·freerun | `qa/run_qa.py --only 011` | DEC-005, DEC-037 |
| TC-QA-012 | 잘못된 SimCommand·시나리오 적재 | `qa/run_qa.py --only 012` | DEC-014 |
| TC-QA-013 | 임무 명령 연속·충돌·중복 task_id | `qa/run_qa.py --only 013` | DEC-013 |
| TC-QA-014 | 잘못된 임무 값(범위·NaN·빈 값) | `qa/run_qa.py --only 014` | DEC-013 |
| TC-QA-015 | 명령 홍수 10 s | `qa/run_qa.py --only 015` | DEC-013 |
| TC-QA-016 | 실행 중 매개변수 변경과 거부 | `qa/run_qa.py --only 016` | DEC-035, DEC-036 |
| TC-QA-017 | 고장 주입(LINK_CUT·GCS_LINK_CUT·ENGINE·NAV·KILL·SENSOR) | `qa/run_qa.py --only 017` | DEC-014 |
| TC-QA-018 | 재밍 구역 on/off | `qa/run_qa.py --only 018` | DEC-032 |
| TC-QA-019 | Agent·Datalink·Core 재시작(realtime) | `qa/run_qa.py --only 019` | DEC-026 |
| TC-QA-020 | lockstep 지각 참여, 이탈 후 Reset+Start 복구, 대기 참여자 로그 | `qa/run_qa.py --only 020` | DEC-037, DEC-038 |
| TC-QA-021 | Logger 기록·info·재생(배속 변경) | `qa/run_qa.py --only 021` | DEC-031 |
| TC-QA-022 | 같은 시나리오 lockstep 결정성 | `qa/run_qa.py --only 022` | DEC-005 |
| TC-QA-023 | 20기 realtime 10분 CPU·RSS 추세 | `qa/run_qa.py --only 023` | DEC-005 |
| TC-QA-024 | 결정성 추가: 시드 2종, 불완전 링크 s3 | `qa/run_qa.py --only 024` | DEC-005 |
| TC-QA-025 | Agent 프로세스 CPU·RSS(50기 realtime 90 s) | `uv run --with psutil python qa/run_qa.py --only 025` | DEC-003 |
| TC-QA-026 | Monitor 통계 대 독립 집계(s3 라이브) | `qa/link_count.py` + Monitor | DEC-028 |
| TC-QA-027 | 임무 중 Core·Datalink 재시작과 UI 복구 | `qa/recovery_stack.py` + 브라우저 | DEC-026, DEC-027 |
| TC-QA-028 | lockstep 중 Datalink 이탈·재기동 | `uv run --with psutil python qa/run_qa.py --only 028` | DEC-038 |
| TC-QA-029 | QA-008 재생 전달 판별 | `uv run --with mcap python qa/qa008_replay.py <rec.mcap>` | DEC-009 |
| TC-QA-030 | lockstep 참여자 이탈 시 `SimStatus.waiting_participants` | `uv run --with psutil python qa/run_qa.py --only 030` | DEC-041 |
| TC-QA-031 | P5: 센서 판정 Detection이 Agent MS 포트에 도착(버스 건수 = MS 포트 건수) | `uv run python qa/p5_e2e.py --mode lockstep` | DEC-046, DEC-018 |
| TC-QA-032 | P5: SENSOR 고장 중 Detection 0·`SensorActivity.active=false`, 해제 뒤 재개 | `qa/p5_e2e.py --fault` | DEC-047, DEC-012 |
| TC-QA-033 | P5: StrikeCommand → launch·spawn → 생성 엔티티 이동 → impact·kill → 대상 alive=false | `qa/p5_e2e.py` + `qa/p5_probe_agent.py` | DEC-046, DEC-019 |
| TC-QA-034 | P5: jam_zone 이벤트가 Datalink 구역에 반영되어 구역 안 수신이 JAMMED | `qa/p5_e2e.py` | DEC-009, DEC-028 |
| TC-QA-035 | P5: 같은 시드 lockstep 반복의 truth·이벤트 동일 | `qa/p5_e2e.py --compare <A> <B>` | DEC-005, DEC-044 |
| TC-QA-036 | P5: UI 구역·궤적·영향 반경·센서 FOV 표시(TC-UI-051, 실버스) | `qa/p5_e2e.py --mode realtime --bridge --ui` + 앱 내장 브라우저 | DEC-003, DEC-046 |
| TC-QA-037 | QA-019 원인 좁히기: 같은 시드 P5 lockstep 6회×4변형(base·nosensor·nopayload·noloss), 프레임별 LinkOutcome·Agent 입력·ControlOutput 비교 | `qa/p5_e2e.py --trace-io`, `qa/qa019_batch.sh`, `qa/qa019_summary.py` | DEC-045, DEC-044, DEC-005 |
| TC-QA-038 | DEC-051: GCS가 `swarm/<gcs>/rx/ms/SensorActivity`를 받고 UI에 센서 FOV 표시(실버스, QA-020 재시험) | `qa/p5_e2e.py --mode realtime --bridge --ui` + 앱 내장 브라우저, `gcs_act.pkl.gz` | DEC-051, DEC-046, DEC-003 |
| TC-QA-039 | DEC-051: GCS 링크 두절(GCS_LINK_CUT 고장, 거리 초과) 동안 그 기체 Activity 미수신, 복구 뒤 1 s 안 재수신 | `qa/p5_e2e.py --link-cut`, `qa/scenarios/qa_p5_range.json` | DEC-051, DEC-009, DEC-028 |
| TC-QA-040 | DEC-051: 같은 시드 lockstep 6회에서 GCS 수신 Activity의 순서·프레임 동일 | `qa/qa019_batch.sh`(PREFIX=a40), `qa/act_det.py` | DEC-051, DEC-045, DEC-005 |
| TC-QA-041 | DEC-054: 같은 시드 lockstep 4변형 × 6회에서 궤적·이벤트·LinkOutcome·MA 입력 동일, 0 지연 전달 없음(QA-019 재시험) | `qa/qa019_batch.sh`(PREFIX=r9), `qa/qa019_summary.py --prefix r9` | DEC-054, DEC-045, DEC-005 |
| TC-QA-042 | DEC-052: 늦게 붙은 구독자·UI가 1 s 안에 활성 재밍 구역 수신, 꺼진 구역 재발행 없음(QA-021 재시험) | `qa/jam_late.py` (+ `--bridge --ui`, 앱 내장 브라우저) | DEC-052, DEC-028 |
| TC-QA-043 | DEC-056: 기본 10 Hz 제한에서 기체당 Activity 보고 빈도·대역 | `qa/act_rate.py` | DEC-056, DEC-051 |
| TC-QA-044 | DEC-053: DEM 지형에서 지면 충돌 프레임·고도가 DEM 보간값과 일치, 격자 밖 0 m(QA-022 재시험) | `qa/dem_check.py --case mtn\|north [--flat]` | DEC-053, DEC-060, DEC-016, DEC-004 |
| TC-QA-045 | DEC-053·061: `--terrain-flat`과 `--terrain-dem` 함께 주면 DEM 우선·경고, 없는 DEM 파일 오류 | `swarm_core` 직접 실행(시나리오는 `swarm-scenario export`) | DEC-053, DEC-061 |
| TC-QA-046 | DEC-054: 발사·생성·도달이 있는 84,000 프레임 lockstep 3회 결정성, 0 지연 전달 없음, 자원 추이 | `qa/qa019_batch.sh`(PREFIX=r10L), `qa/qa019_summary.py --prefix r10L` | DEC-054, DEC-045, DEC-005 |
| TC-QA-047 | DEC-051·056: StrikeActivity 변경·1 s 주기 보고, (메시지, payload_id)별 10 Hz 상한 | `link_io.pkl.gz`·`gcs_act.pkl.gz` 분석 | DEC-051, DEC-056 |
| TC-QA-048 | DEC-056: `--activity-max-hz` 2·50·0 실측 | `qa/qa019_batch.sh`(AGENT_ARGS), `qa/act_rate.py` | DEC-056 |
| TC-QA-049 | DEC-052·055: Datalink 재시작 뒤 구역 재발행으로 구역 안 링크 재두절, 수신단 판정 유지 | `qa/dl_restart_jam.py` | DEC-052, DEC-055 |
| TC-QA-050 | O-5: frame 0 단발 이벤트 누락 영향 정리 | r9·r10 trace 분석, 코드 확인 | DEC-052 |
| TC-QA-051 | DEC-057·059: UI 지도 영상·지형 동시 사용 FPS, 콘솔 오류, 출처 표기 | `qa/ui_map_fps.py` (Playwright, 시스템 Chrome) | DEC-057, DEC-059 |
| TC-QA-052 | DEC-018: DEM 지형에서 산릉이 가리면 FOV·거리 안이어도 Detection 없음, 고도를 높이거나 위치를 옮기면 Detection (Python DEM 단면 대조) | `qa/los_check.py --out qa/out/los/dem` | DEC-018, DEC-053 |
| TC-QA-053 | DEC-018: 같은 배치 `--terrain-flat 0` 대조에서 가림 없음 | `qa/los_check.py --out qa/out/los/flat --flat` | DEC-018 |
| TC-QA-054 | DEC-018: 가시선 판정 경계(50 m 표본, 끝점 0.5 m 허용), 경계 고도 ±1 m 판정과 세밀 표본 비교 | `qa/los_check.py --design` | DEC-018 |
| TC-QA-055 | DEC-051·056: 0.1 s 안 StrikeActivity 연속 변경에서 10 Hz 상한의 합침·지연, 마지막 상태 전달 | `qa/strike_burst.py --hz 10 --impact-from …` + `qa/strike_burst_agent.py` | DEC-051, DEC-056 |
| TC-QA-056 | DEC-051·056: `--activity-max-hz 0` 대조, 같은 프레임 안 두 변경의 보고 | `qa/strike_burst.py --hz 0 --impact-from …` | DEC-051, DEC-056 |
| TC-QA-057 | DEC-063: StrikeActivity 무장별 키, 1 s 전체 보고에 비행 중 무장만(종료 무장 제외), 변화 보고 상한이 무장 키별 | `qa/strike_burst.py` + `qa/strike_burst_keys.py` | DEC-063, DEC-051, DEC-056 |
| TC-QA-058 | MISSED expired(max_flight_time 도달)가 GCS에 한 번 도착하고 이후 1 s 전체 보고에서 빠짐 | `qa/strike_cases.py --case cases` + `qa/strike_burst_keys.py` | DEC-063, DEC-048, REQ-PAY-002 |
| TC-QA-059 | MISSED destroyed(무장 자신 파괴)가 한 번 도착하고 이후 빠짐, 비행 중 표적 소멸 시 종료 상태 | `qa/strike_cases.py --case cases` + `qa/strike_burst_keys.py` | DEC-063, DEC-048, REQ-PAY-002 |
| TC-QA-060 | 능선 뒤 표적 Strike: 발사 판정·조준점 발사·비행 중 탐색기의 DEM 가시선 사용 | `qa/strike_cases.py --case ridge --point` | DEC-018, DEC-019, DEC-046 |
| TC-QA-061 | realtime 모드 StrikeActivity 10 Hz 상한과 무장별 키 | `qa/strike_burst.py --realtime` + `qa/strike_burst_keys.py` | DEC-063, DEC-056 |
| TC-QA-062 | SensorActivity·JammerActivity 변화 보고 상한(10 Hz, 0 Hz, realtime) | `qa/strike_cases.py --case cases` | DEC-051, DEC-056 |
| TC-QA-063 | DEM 끝점 0.5 m 허용이 판정을 가르는 배치(지면 표적, 표적 앞 언덕) | `qa/los_edge.py --terrain dem` | DEC-018 |
| TC-QA-064 | 평지 곡률 처짐으로 끝점 표본 하나만 가리는 배치 | `qa/los_edge.py --terrain flat` | DEC-018 |
| TC-QA-065 | DEC-064: 합성 언덕 DEM에서 비행 중 유도 객체의 락 해제·좌표 유도 전환 프레임이 Python 가시선과 같음 | `qa/los_synth.py run --case hill` + `analyse` | DEC-064, DEC-018 |
| TC-QA-066 | DEC-064: 가시선 회복 시 재획득, 연속 전환에서 고정점 갱신 | `qa/los_synth.py run --case hill·edge` + `analyse` | DEC-064 |
| TC-QA-067 | DEC-064: 평지(`--terrain-flat 0`)와 조준점 좌표 유도의 회귀 없음 | `qa/los_synth.py run --case flat·coord` + `analyse` | DEC-064, DEC-019 |
| TC-QA-068 | DEC-064: 같은 시드 2회 실행의 궤적·이벤트·StrikeActivity 결정성 | `qa/los_synth.py same` | DEC-064, DEC-004 |
| TC-QA-069 | DEC-068: 통합 실행에서 외부 클라이언트가 VI·C2·P2P·MS 상태를 받고 공개 XSD 재검증 통과 | `qa/gw_integ.py` + `qa/gw_ext_client.py` | DEC-068, PRP-STD-002 |
| TC-QA-070 | DEC-014: EXT 메시지 외부 미발행(통합 실행) | `qa/gw_integ.py` + `qa/gw_ext_client.py` | DEC-014, DEC-068 |
| TC-QA-071 | DEC-068: 외부 MA_TaskCommand(hold·return_to_base·취소)가 Datalink를 거쳐 기체에 도달하고 동작 변화 | `qa/gw_integ.py` + `qa/gw_ext_client.py` | DEC-068, DEC-013 |
| TC-QA-072 | DEC-068: GCS 링크 차단 시 외부 상태 발행 감소·정지, 해제 시 회복 | `qa/gw_integ.py` + `qa/gw_ext_client.py` | DEC-068, DEC-009 |
| TC-QA-073 | Gateway 끊김·재접속 중 시뮬레이터 연속 진행 | `qa/gw_integ.py` + `qa/gw_ext_client.py` | DEC-068, DEC-005 |
| TC-QA-074 | Gateway 버스 범위: `swarm/<gcs>/rx/**` 구독, `tx/c2/**` 발행만 | `qa/gw_integ.py` + `qa/gw_ext_client.py` | DEC-068, DEC-013 |
| TC-QA-075 | DEC-066: FOV 안 조준점 발사 LAUNCHED | `qa/fov_launch.py` | DEC-066 |
| TC-QA-076 | DEC-066: FOV 밖 조준점 REJECTED(out_of_fov), 잔량·엔티티 변화 없음 | `qa/fov_launch.py` | DEC-066 |
| TC-QA-077 | DEC-066: FOV 경계 근처(44.6°~45.4°) 판정 | `qa/fov_launch.py` | DEC-066 |
| TC-QA-078 | DEC-071·072: VI 4종과 MA_PositionReport 외부 수신, XSD 통과, 종류별 개수 | `qa/gw_integ.py` + `qa/gw_vi.py` | DEC-071, DEC-072, DEC-068 |
| TC-QA-079 | DEC-072: MA_PositionReport 위치와 같은 시각 기체 상태 비교 | `qa/gw_integ.py` + `qa/gw_vi.py` | DEC-072 |
| TC-QA-080 | DEC-073: 고장 주입·해제 때 SystemStatus 변화의 외부 전달 | `qa/gw_integ.py` + `qa/gw_vi.py` | DEC-073, DEC-071, DEC-047 |
| TC-QA-081 | DEC-071: 외부 hold·return_to_base에 대한 MA_FlightCommandStatus 변화의 외부 전달 | `qa/gw_integ.py` + `qa/gw_vi.py` | DEC-071, DEC-068 |
| TC-QA-082 | DEC-071: GCS 링크 차단 시 VI 외부 발행 감소, 해제 시 회복 | `qa/gw_integ.py` + `qa/gw_vi.py` | DEC-071, DEC-009 |
| TC-QA-083 | D-27·O-13: `--no-multicast` 기동, 준비 완료 로그 뒤 명령 전달 | `qa/gw_integ.py` + `qa/gw_vi.py` | DEC-068 |
| TC-QA-084 | TC-QA-069 재판정: VI·C2·P2P·MS 외부 수신 | `qa/gw_integ.py` + `qa/gw_vi.py` | DEC-068, DEC-071 |
| TC-QA-085 | D-28: flocking에서 FlightCommandStatus가 command_id별 역행·반복 없이 EXECUTING 유지 | `qa/gw_integ.py` + `qa/gw_fcs.py` | DEC-071 |
| TC-QA-086 | D-28 회귀: waypoint 외부 hold·return_to_base 때 이전 명령 취소, 새 명령 수락 | `qa/gw_integ.py` + `qa/gw_fcs.py` | DEC-071, DEC-068 |
| TC-QA-087 | TC-QA-081 재판정 | `qa/gw_integ.py` + `qa/gw_fcs.py` | DEC-071 |
| TC-QA-088 | VI 외부 수신·XSD 유지 | `qa/gw_integ.py` + `qa/gw_fcs.py` | DEC-071, DEC-072 |
| TC-QA-089 | DEC-076: 외부 MA_RoutePlan → tx/mp → DELIVERED, waypoint 기체가 항로 비행 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-076, DEC-068 |
| TC-QA-090 | DEC-076: 외부 MA_MissionPlan이 move_to·route로 펴지고 waypoint·flocking이 수행 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-076 |
| TC-QA-091 | DEC-076: 같은 plan_id 재전송 중복 없음, 새 plan_id는 교체 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-076 |
| TC-QA-092 | DEC-076: 다른 기체 대상 계획의 영향 없음 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-076, DEC-013 |
| TC-QA-093 | DEC-076: 지원 범위 밖 입력·XSD 위반 거부, Gateway 계속 동작 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-076, DEC-068 |
| TC-QA-094 | DEC-075: 외부 승인 응답 → tx/c2/ApprovalResponse → DELIVERED, 외부 재발행 없음 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-075 |
| TC-QA-095 | DEC-077: publisher로 Gateway·UI 봉투 구분 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-077 |
| TC-QA-096 | DEC-076: GCS 링크 차단 시 DROPPED, 해제 후 재전송 도달 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-076, DEC-009 |
| TC-QA-097 | VI·C2·P2P·MS 외부 수신과 XSD 회귀 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-071, DEC-072 |
| TC-QA-098 | D-29: RoutePlan·MissionPlan 연속 전송이 항로점 1·2개 모두 COMPLETED | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-076 |
| TC-QA-099 | O-26: 단독 RoutePlan 뒤 이전 작업 CANCELLED(preempted) | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-076 |
| TC-QA-100 | O-23: task-001 ACCEPTED → EXECUTING 순서, 프레임 0 지연 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-039, DEC-071 |
| TC-QA-101 | lockstep 프레임 0 처리와 같은 시드 재현 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-039, DEC-005 |
| TC-QA-102 | UI·Gateway 발행 전달 지연 유지 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-077 |
| TC-QA-103 | TC-QA-090 재판정 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-076 |
| TC-QA-104 | 차단 해제 뒤 RoutePlan 재전송, Gateway를 둔 lockstep | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-076, DEC-009 |
| TC-QA-105 | 외부 수신·XSD 회귀 | `qa/gw_plan.py` + `qa/gw_ext_client.py` | DEC-071, DEC-072 |
| TC-QA-106 | 같은 시드 lockstep: 첫 SystemStatus 프레임, LinkOutcome, GCS 수신(손실 유무·고장) | `qa/gw_plan.py` | DEC-039, DEC-005 |
| TC-QA-107 | 실행 중 SystemStatus가 바뀌는 조건의 같은 시드 비교 | `qa/gw_plan.py` | DEC-039, DEC-071 |
| TC-QA-108 | 임무장비 출력·Detection 시나리오의 같은 시드 비교 | `qa/gw_plan.py` | DEC-039, DEC-051 |
| TC-QA-109 | `late_onboard` 경고 발생 여부(50기 포함) | `qa/gw_plan.py` | DEC-039 |
| TC-QA-110 | 프레임 0 처리 순서 회귀(TC-QA-100) | `qa/gw_plan.py` | DEC-039, DEC-071 |
| TC-QA-111 | Gateway 외부 수신·XSD 회귀(TC-QA-105) | `qa/gw_plan.py` | DEC-071, DEC-072 |
| TC-QA-112 | Gateway를 둔 lockstep 회귀(TC-QA-104) | `qa/gw_plan.py` | DEC-076, DEC-009 |
| TC-QA-113 | Gateway lockstep 같은 시드 재현(외부 입력 없음) | `qa/gw_plan.py` | DEC-039, DEC-068 |
| TC-QA-114 | 100대 lockstep 최대 배속: Logger 끔·켬, MA hold, 비용 사다리 | `qa/perf_p1.py` | DEC-079, OPN-067 |
| TC-QA-115 | 프레임 시간 분해(Core·Datalink·Agent·대기), Agent 프로파일 | `qa/perf_p1.py`, `qa/perf_agent.py` | DEC-079, OPN-067 |
| TC-QA-116 | 프레임당 메시지 수와 종류(버스 전체, Agent 입출력) | `qa/perf_p1.py` | DEC-079, OPN-067 |
| TC-QA-117 | CPU 코어 사용량과 GIL 포화 판단 | `qa/perf_p1.py` | DEC-079, OPN-067 |
| TC-QA-118 | 선택지별 예상 배속(Agent 분할 실측, 나머지 추정) | `qa/perf_p1.py` | DEC-079, OPN-067 |
| TC-QA-119 | 기본 정책 `GCS_LINK_CUT`: 약 5 s 뒤 선회, 복구 뒤 유지, 새 명령으로 종료 | `qa/p2_lostlink.py` | DEC-078 |
| TC-QA-120 | 기본 정책 재밍 구역 진입(GCS 재밍) | `qa/p2_lostlink.py` | DEC-078 |
| TC-QA-121 | `RESUME_ON_RECOVERY`: 복구 시 중단 작업 재개 | `qa/p2_lostlink.py` | DEC-078 |
| TC-QA-122 | `CONTINUE`: 두절·복구와 무관하게 작업 지속 | `qa/p2_lostlink.py` | DEC-078 |
| TC-QA-123 | 정책 지정 경로·우선순위, MA별 동작 | `qa/p2_lostlink.py` | DEC-078 |
| TC-QA-124 | 한 기체 두절의 다른 기체 영향 | `qa/p2_lostlink.py` | DEC-078 |
| TC-QA-125 | lockstep 같은 시드 재현성(Heartbeat·불완전 링크·두절·재밍) | `qa/p2_lostlink.py` | DEC-078 |
| TC-QA-126 | Heartbeat 유입 뒤 기존 시나리오 영향 | `qa/p2_lostlink.py` | DEC-078 |
| TC-QA-127 | 일괄화 실스택 완주 8구성 | `qa/batch_e2e.py` | DEC-081 |
| TC-QA-128 | 일괄 키 규칙, 옛 기체별 키 없음 | `qa/batch_e2e.py` | DEC-081 |
| TC-QA-129 | 같은 시드 lockstep truth·항법·제어 바이트 동일 | `qa/batch_e2e.py` | DEC-005, DEC-039, DEC-081 |
| TC-QA-130 | 일괄화 뒤 P5 도구 회귀 | `qa/p5_e2e.py` 등 | DEC-081 |
| TC-QA-131 | 일괄화 뒤 P6 도구 회귀 | `qa/gw_plan.py`, `qa/gw_integ.py` | DEC-081 |
| TC-QA-132 | 일괄화 뒤 lockstep late_onboard 경고 | `qa/p2_lostlink.py` | DEC-081 |
| TC-QA-133 | 일괄화 뒤 3-DoF 100대 배속 | `qa/perf_p1.py` | DEC-079, DEC-080, DEC-081 |
| TC-QA-134 | 일괄화 전후 단계별·프레임 분해 | `qa/perf_p1.py`, `qa/perf_agent.py` | DEC-081 |
| TC-QA-135 | 일괄화 전후 메시지·CPU | `qa/perf_p1.py` | DEC-081 |
| TC-QA-136 | FA C++ 이관 뒤 배속 재추정, §29 추정 검증 | §31.7 | OPN-068 |
| TC-QA-137 | Logger 켬 배속: Agent 1·2·4개, 기본·P 고정, 짧은·긴 창 | `qa/perf_p1.py` | DEC-082, DEC-083 |
| TC-QA-138 | Logger 켬 + `--state-period 0` 원인 분리 | `qa/perf_p1.py` | DEC-082, O-38 |
| TC-QA-139 | Logger 비용 내역: 장벽 참여, 구독 키별, 디스크, 긴 프레임 | `qa/perf_p1.py` | DEC-082, O-38 |
| TC-QA-140 | Agent 2분할 시작 안정성 (D-31) | `qa/batch_e2e.py` | DEC-082 |
| TC-QA-141 | Agent 2분할 + Logger 켬 바이트 동일 | `qa/batch_e2e.py` | DEC-005, DEC-039 |
| TC-QA-142 | `p2_lostlink` 도구 결함 수정과 501 재현 시도 | `qa/p2_lostlink.py`, `qa/gw_plan.py` | DEC-083 |
| TC-QA-143 | P1 판정 배속: Agent 1개 Logger 켬, 기본·P 고정, 짧은·긴 창 | `qa/perf_p1.py` | DEC-082, DEC-084 |
| TC-QA-144 | 같은 코드 Logger 끔 기준값과 Logger 비용 짝 비교 | `qa/perf_p1.py` | DEC-082 |
| TC-QA-145 | `link/state` 분산 효과: 10·25 ms 넘는 프레임, 프레임 분해 | `qa/perf_p1.py` | DEC-084, O-38 |
| TC-QA-146 | 분산 뒤 lockstep 2회 truth·항법·제어 바이트 동일 (Logger 끔·켬) | `qa/batch_e2e.py` | DEC-005, DEC-084 |
| TC-QA-147 | 분산 뒤 D-33 경고 0건 | `qa/p2_lostlink.py` | DEC-083, DEC-084 |
| TC-QA-148 | P1 판정: Agent 1개 Logger 켬 긴 창, 기본 스케줄링, 2묶음 6회 중앙값 | `qa/perf_p1.py` | DEC-082, DEC-084, DEC-086 |
| TC-QA-149 | 교차 확인: P 고정 긴 창, 같은 실행 Logger 끔 짝 값 | `qa/perf_p1.py` | DEC-086 |
| TC-QA-150 | DEC-086 개선 뒤 lockstep 2회 바이트 동일 (Agent 1개 Logger 끔·켬, 2분할 Logger 켬) | `qa/batch_e2e.py` | DEC-005, DEC-086 |
| TC-QA-151 | DEC-086 개선 뒤 D-33 경고 0건 | `qa/p2_lostlink.py` | DEC-083, DEC-086 |
| TC-QA-152 | Agent 2분할 회귀 (와일드카드 구독을 타지 않는 경로) | `qa/perf_p1.py`, `qa/batch_e2e.py` | DEC-086 |
| TC-QA-153 | Agent 틱 단계별 몫 (`--profile`) | `qa/perf_p1.py` | DEC-086 |
| TC-QA-154 | D-34 수정 확인 (Zenoh 미발견 경고, `SWARM_REQUIRE_ZENOH`) | §34.7 | DEC-022, DEC-026 |
| TC-QA-155 | 결함·관찰 현황 일괄 점검 (D-1~D-34, O-1~O-44, DEC·OPN·커밋 대조) | §35 (`docs/40_reports/21_qa_report.md`) | DEC-038~087 |
| TC-QA-156 | D-31 재현: Agent 8분할 시작, 파일 피드 우회 없음 | `qa/batch_e2e.py` (`d3w_a8_st`) | DEC-082, DEC-083 |
| TC-QA-157 | 열린 항목 코드 확인 (D-15, D-26 잔여, O-20, O-28) | §35.4 | DEC-074 |
| TC-QA-158 | DEC-088 송신 4종 통합 교환: agra_lacal 경유 외부 구독자 도달, 공개 XSD 통과, O-20 `declared.pub` | `qa/gw_agra.py` + `qa/gw_ext_client.py` | DEC-088, DEC-072 |
| TC-QA-159 | 실행 전 승인 흐름: 승인·거부·시간 초과·계획 작업, strike 시연 범위 | `qa/gw_agra.py` | DEC-088, DEC-075 |
| TC-QA-160 | 링크 복구 재송신(12 s·3 s 끊김)과 평소 보고량 | `qa/gw_agra.py` | DEC-089, DEC-071, DEC-078 |
| TC-QA-161 | 늦게 붙은 외부 구독자의 변화 보고 마지막 값 수신 | `qa/gw_agra.py` (ext2) | DEC-089 |
| TC-QA-162 | DEC-088 기능을 켠 lockstep 재현: truth·항법·제어·GCS rx 바이트 동일, D-33 경고 0 | `qa/batch_e2e.py` (`agra28`, `agra28_a2`) | DEC-088, DEC-083, DEC-005 |
| TC-QA-163 | Monitor 브리지 주소 `bridge=`·`url=` 실제 접속 (D-15) | `qa/recovery_stack.py` + 브라우저 | DEC-091, DEC-027 |
| TC-QA-164 | 적합성 C1 판정: STD인데 변환기 없음·XSD에 없는 UCI 이름·`uci_also` 누락·STD 아닌 변환기는 실패, 미구현은 실패 아님 | `qa/conformance/tests/test_judges.py` | DEC-092, DEC-072 |
| TC-QA-165 | 적합성 C2 판정: 수신 XSD 재검증 실패, 부정 입력이 버스로 나감, 거부 기록 없음, 정상 송신 거부는 실패 | `qa/conformance/tests/test_judges.py` | DEC-092 |
| TC-QA-166 | 적합성 C3 판정: 도→rad 미변환, MSL 아님, NED 속도 뒤바뀜, 자세 순서·부호, 벽시계 Timestamp, UUID 불일치, DEC-090 상태 대응, 항로점 순서는 실패 | `qa/conformance/tests/test_judges.py` | DEC-092, DEC-090 |
| TC-QA-167 | 적합성 C4 판정: truth 구독, 계약 밖 키, 맡지 않은 엔티티 발행, 금지 import, MA 포트의 SIM 메시지는 실패, 와일드카드 수신은 정보 | `qa/conformance/tests/test_judges.py` | DEC-092, DEC-013 |
| TC-QA-168 | 적합성 C5 판정: 끝 상태 뒤 전이, 허용 표 밖 전이, 승인 전 수행, 상태 보고 없음은 실패 | `qa/conformance/tests/test_judges.py` | DEC-092, DEC-075 |
| TC-QA-169 | 적합성 C6 판정: 선언했지만 교환 없음, 선언 밖 교환, `/tap`·외부 수신 건수 불일치, 외부 송신이 버스에 안 나감은 실패 | `qa/conformance/tests/test_judges.py` | DEC-092, DEC-069 |
| TC-QA-170 | 적합성 C7 판정: 버스 직접 열기 실패, docs/46 해당·부분 근거 파일·DEC 없음은 실패, 요약 건수 불일치는 정보. 발견 대응·반복 비교 수치 제거 | `qa/conformance/tests/test_judges.py` | DEC-092, DEC-093 |
| TC-QA-171 | 결과 파일 쓰기: Windows `os.replace` PermissionError 재시도, 끝내 실패해도 예외 없이 임시 파일 정리 | `qa/conformance/tests/test_judges.py` | DEC-092 |
| TC-QA-172 | 표준 적합성 점검 도구 실제 실행(lockstep 고정 시드, 2회 반복) → `docs/10_architecture/45_standards_report.md` | `qa/conformance/run.py` | DEC-092, DEC-093, REQ-STD-001 |
| TC-QA-173 | C1 범위 구분: 계약 §3.2 키 표·§3.3 swarm 규칙에서 기체 내부 STD를 도출, 기체 내부는 변환기 없음을 실패로 보지 않음, 실제 계약에서 D-38 5종이 기체 내부 | `qa/conformance/tests/test_history.py` | DEC-094, REQ-STD-001 |
| TC-QA-174 | 점검 이력 한 줄의 필드(대상 커밋·dirty·계약·agra_lacal·기준·도구 커밋·시드·반복·C1~C7·발견), 없는 값은 미확인, 덧붙이기만 | `qa/conformance/tests/test_history.py` | DEC-095, REQ-STD-001 |
| TC-QA-175 | docs/47 표: 이전 실행과 바뀐 판정 표시, 발견 처음·마지막 재현·사라짐·상태, 발견 모르는 실행 건너뜀, 표 3개 | `qa/conformance/tests/test_history.py` | DEC-095, REQ-STD-001 |
| TC-QA-176 | 소급 기록: result.json에서 이력 한 줄, 29차 실행이 첫 줄 | `qa/conformance/tests/test_history.py` | DEC-095, REQ-STD-001 |
| TC-QA-177 | 점검 조건 변경 이력: docs/44·qa/conformance를 바꾼 커밋(병합 제외)과 관련 DEC를 git에서 얻음 | `qa/conformance/tests/test_history.py` | DEC-095, REQ-STD-001 |
| TC-QA-178 | WP9·WP3 수정 뒤 표준 적합성 재점검(lockstep 시드 20261117, 2회 반복) → docs/45·docs/47 | `qa/conformance/run.py` | DEC-092, DEC-094, DEC-095, DEC-096, REQ-STD-001 |
| TC-QA-179 | 외부 MA_*CommandStatus 전이 표(DEC-097): 첫 보고 RECEIVED·ACCEPTED·REJECTED·CANCELED, 끝 상태 ACCEPTED·REJECTED·CANCELED, 끝 상태 뒤 다른 상태 실패 | `qa/conformance/tests/test_dec097.py` | DEC-097, REQ-STD-001 |
| TC-QA-180 | 외부 명령 상태는 끝 상태 뒤 같은 상태 반복도 실패, 다른 표와 끝 상태가 아닌 반복은 허용 | `qa/conformance/tests/test_dec097.py` | DEC-097, REQ-STD-001 |
| TC-QA-181 | 내부 FlightCommandStatus 첫 보고 CANCELLED 허용, O-47 해소, D-40 분류 | `qa/conformance/tests/test_dec097.py` | DEC-097, REQ-STD-001 |
| TC-QA-182 | docs/47 발견 추적의 사이 조건 변경(git, 병합 제외)과 해소 원인(기준 변경·제품 변경) | `qa/conformance/tests/test_history.py` | DEC-095, DEC-097, REQ-STD-001 |
| TC-QA-183 | DEC-097 Gateway 수정 뒤 표준 적합성 재점검(lockstep 시드 20261117, 2회 반복) → docs/45·docs/47 | `qa/conformance/run.py` | DEC-092, DEC-095, DEC-097, REQ-STD-001 |
| TC-QA-184 | C3 시각 기준(DEC-098) (a): UCI Timestamp − 모의 시각 = sim/ctrl/scenario epoch_utc_us(허용 0.5 s), 관측 0건·값 0 실패, 33차 이전 원자료 건너뜀 | `qa/conformance/tests/test_epoch.py` | DEC-098, REQ-STD-001 |
| TC-QA-185 | C3 시각 기준(DEC-098) (b): Gateway epoch_changed 0, 카운터 없음 실패, docs/45 표 행 | `qa/conformance/tests/test_epoch.py` | DEC-098, REQ-STD-001 |
| TC-QA-186 | 계약 0.20.0 뒤 표준 적합성 재점검(lockstep 시드 20261117, 2회 반복) → docs/45·docs/47 | `qa/conformance/run.py` | DEC-092, DEC-095, DEC-098, REQ-STD-001 |
| TC-QA-187 | C4 허용 구독 키: 계약 §3.2 구독자 칸의 구독 키 표현식(`swarm/<dst>/rx/**`)을 읽음, 첫 마디가 다른 키·키 아닌 글·Agent 아닌 행은 읽지 않음 | `qa/conformance/tests/test_o50.py` | DEC-044, REQ-STD-001 |
| TC-QA-188 | C4: 실제 계약 §3.2만으로 Agent 구독 키 표현식이 모두 허용되고 보충 키(SUPPLEMENT_SUB) 없음 (O-50) | `qa/conformance/tests/test_o50.py` | DEC-044, REQ-STD-001 |
| TC-QA-189 | O-50 계약 수정·WP2·WP7 병합 뒤 표준 적합성 재점검(lockstep 시드 20261117, 2회 반복) → docs/45·docs/47 | `qa/conformance/run.py` | DEC-092, DEC-095, DEC-098, REQ-STD-001 |
| TC-QA-190 | P1 판정(DEC-100 뒤): Agent 1개 Logger 켬 긴 창 기본 스케줄링, 서로 다른 시간대 2묶음 각 6회 중앙값 | `qa/perf_p1_batch.py`, `qa/perf_p1.py` | DEC-082, DEC-084, DEC-086, DEC-100 |
| TC-QA-191 | 교차 확인(DEC-100 뒤): 같은 실행 Logger 끔 짝 값, P 고정, Logger 비용 | `qa/perf_p1_batch.py` | DEC-086, DEC-100 |
| TC-QA-192 | 상대 세션의 구독 수·모양에 따른 put 비용, 프로세스별 CPU | `qa/perf_subcount.py` | DEC-100 |
| TC-QA-193 | 표준 적합성 C1~C7, 계약 0.22.0(DEC-101~104) 뒤, 시드 20261117 2회 반복 | `qa/conformance/run.py` | DEC-092, DEC-100, DEC-104, REQ-STD-001 |
| TC-QA-194 | lockstep 같은 빌드 결정론(DEC-102 뒤): 5구성 각 3회 + 2배속 1회 | `qa/p2_lostlink.py --case det` | DEC-040, DEC-054, DEC-102 |
| TC-QA-195 | GCS_LINK_CUT 복구 재보고와 RESUME 재개 지연, flocking EXECUTING | `qa/p2_lostlink.py --case cut` | DEC-078, DEC-085, DEC-101 |
| TC-QA-196 | 재밍 경계 선회·재개 반복(복구 유지 시간) | `qa/p2_lostlink.py --case jam` | DEC-085, DEC-101 |
| TC-QA-197 | approval_demo 승인·거부·시간 초과, Gateway 외부 경로 | `qa/gw_approval36.py` | DEC-088, DEC-103, REQ-STD-001 |
| TC-QA-198 | 시작 계획 미지원 작업 보고, 같은 틱 TaskStatus 순서(실제 스택 2회) | `qa/gw_agra.py` | DEC-088, DEC-102 |
| TC-QA-199 | Gateway 재기동 외부 PUB 손실 5회 | `gateway/tools/measure_o13.py` | DEC-089 |
| TC-QA-200 | OPN-077 (가) 기체별 `rx/**` 대 (나) 정확 키, 번갈아 P 고정 6+6회와 1차 기본·P 6+6회 | `qa/perf_p1_ab.py`, `qa/perf_p1_batch.py` | DEC-086, DEC-087, OPN-077 |
| TC-QA-201 | 같은 회차 Logger 비용 짝 (P 고정, (가)·(나)) | `qa/perf_p1_ab.py summary` | DEC-086, OPN-077 |
| TC-QA-202 | DEC-105 복구 간격 조건, 재밍 경계 실스택과 md 기록 | `qa/p2_lostlink.py --case jam --md-dump`, `qa/md_dump_agent.py` | DEC-085, DEC-101, DEC-105 |
| TC-QA-203 | O-3 realtime MS 포트 탐지 구간 대 버스, 3회 | `qa/run_release.py qa/p5_e2e.py --mode realtime --fault` | DEC-051 |
| TC-QA-204 | O-30 realtime 시작 첫 송신 프레임, 20회 + lockstep 5회 | `qa/o30_start.py` | DEC-040, DEC-044 |
| TC-QA-205 | O-31 Gateway lockstep(rate 1) Core overrun, 2회 | `qa/gw_plan.py --order-trial --lockstep` | DEC-040 |
| TC-QA-206 | O-43·O-44 Agent 틱 단계별 몫, P 고정 긴 창 9회 | `qa/perf_p1.py` (`d3_w_prof_P`·`d3_w_tl_P`·`d3_w_ti_P`), `qa/o43_phase.py` | DEC-086 |
| TC-QA-207 | IMP-API-025 새 버스 대 37차 버스, P 고정 번갈아 2배치 12+11회와 판정 구성(고정 안 함) 6회 | `qa/perf_p1_ab.py --b-sub api/python/src --b-mod swarm_api.bus`, `qa/perf_p1_batch.py` | DEC-086, DEC-087, OPN-077 |
| TC-QA-208 | 같은 회차 Logger 비용 짝 (P 고정, 새 버스·37차 버스) | `qa/perf_p1_ab.py summary` | DEC-086, OPN-077 |
| TC-QA-209 | O-52 위상 0 `report_activity`와 위상 4, 새 버스·옛 버스 각 3회 | `qa/perf_p1.py` (`d3_w_prof_P`·`d3_w_tl_P`), `qa/o43_phase.py` | DEC-086, OPN-077 |
| TC-QA-210 | 표준 적합성 C1~C6, 4회 실행(새 버스 3·옛 버스 1)과 시작 시각 기준 | `qa/conformance/run.py --repeat 2` | DEC-098 |
| TC-QA-211 | 결정성 5종 × 3회와 DEC-044 송신 개수 장벽 로그 | `qa/p2_lostlink.py --case det --runs 3` | DEC-040, DEC-044 |
| TC-QA-212 | O-30 전체 구성(Logger·Bridge·CAL Server·Gateway·외부 클라이언트) 시작 첫 송신, realtime 34회 + lockstep 5회 | `qa/run_release.py qa/o30_start.py --full` | DEC-040, DEC-044 |
| TC-QA-213 | C3 시각 기준 = 시나리오 조건, 반복 실행 C3 합산, O-53 분류, 이력 정정 줄 (도구 시험과 38차 원자료 재판정) | `qa/conformance/tests`, `qa/conformance/run.py --reuse` | DEC-095, DEC-098, DEC-109 |
| TC-QA-214 | 봉투 판정 도구: C2 봉투·내부 재검증, C6 봉투 이름 기준과 부정 입력 흐름, 외부 클라이언트 봉투 ↔ Gateway `envelope.py` 대조 | `qa/conformance/tests`, `qa/gw_ext_client.py --envelope` | DEC-111 |
| TC-QA-215 | 표준 적합성 C1~C6 봉투 켬 반복(5+3+병합 뒤 1회), C3 시각 기준 = 시나리오 | `qa/conformance/run.py --repeat 5` | DEC-098, DEC-109, DEC-111 |
| TC-QA-216 | 표준 적합성 C1~C6 Gateway 늦게 붙음 3회(시나리오 조회 경로) | `qa/conformance/run.py --repeat 3 --late-gw` | DEC-109 |
| TC-QA-217 | 표준 적합성 C1~C6 `--envelope off` + `lacal_server_raw.yaml` | `qa/conformance/run.py --envelope off` | DEC-111 |
| TC-QA-218 | QueryDataRequest → QueryDataRequestStatus PROCESSING·COMPLETED (적합성 실행 안) | `qa/conformance/harness_run.py` | DEC-112 |
| TC-QA-219 | 결정성 5종 × 3회와 DEC-044 송신 개수 장벽 로그 | `qa/p2_lostlink.py --case det --runs 3` | DEC-040, DEC-044 |
| TC-QA-220 | P1 판정 구성 6회와 같은 회차 Logger 끔 짝 | `qa/perf_p1_batch.py run --only d3_w_log,d3_w --repeat 6` | DEC-086, DEC-087 |
| TC-QA-225 | Phase 1 무장 교전 실스택 E2E: AAM→이동 공중표적(고도 매칭·격추), AGM·FPV→이동 지상표적(명중·파괴), 조준점(`aim_point`) 타격, `require_approval` ON/OFF 승인·거부 왕복, `StoreLoadout` 잔량 감소, `StrikeActivity` 상태·`time_to_impact_s` | `qa/test_weapon_e2e.py` | DEC-012, DEC-013, DEC-106, DEC-119, DEC-124 |
| TC-QA-226 | Phase 1 무장 교전 lockstep 결정성: 동일 시드(`weapon_engage_demo.json`) 2회 반복 실행에서 발사·탄착·파괴 프레임, `StoreLoadout`, 최종 엔티티 상태 완전 일치 | `qa/test_weapon_e2e.py` | DEC-005, DEC-012, DEC-013, DEC-119 |
| TC-QA-227 | Phase 2 모기 발사 독립 FPV 에이전트 실스택 E2E: 발사 전 `TruthFrame` 미노출 → GCS Strike 발사(`SpawnEvent`/`LaunchEvent`) → 재밍 구역(`DROP_REASON_JAMMED`) 자율 종말 돌입 지속·격파(`ImpactEvent`/`KillEvent`/`StrikeActivity(IMPACT)`), 비행 중 C2 `TaskCommand(strike)` 표적 재지정 및 `TaskCommand(cancel=True)` 돌입 중단·배회 전환 | `qa/test_phase2_fpv_e2e.py` | DEC-013, DEC-028, DEC-078, DEC-138 |
| TC-QA-228 | Phase 2 모기 발사 독립 FPV lockstep 결정성: 동일 시드 2회 반복 실행에서 발사·탄착·파괴 프레임, 최종 `StoreLoadout`, 최종 엔티티 생존 상태 완전 일치 | `qa/test_phase2_fpv_e2e.py` | DEC-005, DEC-013, DEC-138 |
| TC-QA-229 | Aerosonde 6-DoF 군집·무장 실스택 통합 검증(`dof6_swarm_strike_demo.json`: `dof6_pid`×2 + `dof6_3loop`×2 안정 비행, `acceleration_ned_mps2` 발행, AGM/AAM 격파·잔량 감소, lockstep 결정성) 및 다기체 6-DoF lockstep 배속·병목 계측(`N=10`/`N=20`) | `qa/test_dof6_swarm_perf.py` | DEC-126, DEC-133, DEC-134, REQ-DYN-002, REQ-PRF-002 |
| TC-QA-230 | 0.27.0 100대 `waypoint`·`flocking`(1 Hz) 실스택 `O-43`·`O-44` 1 Hz 50프레임 분산 해소 재계측(42차, `IMP-CORE-035`·`IMP-LNK-032`) | `qa/test_qa42_perf.py` | DEC-136, REQ-PRF-002, REQ-LNK-003 |
| TC-QA-231 | 0.27.0 대규모 Aerosonde 6-DoF 다중 Agent 프로세스 분할(`N=20 K=1/2/4`, `N=40/50 K=4`) 배속 스케일링 및 분할 간 lockstep 결정성 실측(42차) | `qa/test_qa42_perf.py` | REQ-PRF-002, DEC-126, DEC-133 |
| TC-QA-232 | S1 편대 정찰·탐지 공유 + 합성 능선 DEM 차폐 풀스택 E2E(`ops_s1_recon.json`: WEDGE 편대·`IMP-AGT-079` `ReconAction` 자동 센서 지향/해제·`tgt-001`/`tgt-002` 탐지 및 `TrackShare` 공유·DEM 차폐 `tgt-003` 탐지 0건) | `qa/test_ops_e2e_a.py` | DEC-018, DEC-106, DEC-117, REQ-BHV-001~003, REQ-LNK-001, REQ-PAY-002, REQ-SIM-003 |
| TC-QA-233 | S2 재밍 지원 하 침투 풀스택 E2E(`ops_s2_jam_infil.json`: `uav-005` 재밍 기동/취소·`DEC-107` 소유 기체 수신 면제·`grp-2` 적 재밍 구역 통과 `JAMMED` 손실 및 이탈 복구) | `qa/test_ops_e2e_a.py` | DEC-028, DEC-055, DEC-106, DEC-107, REQ-BHV-002~003, REQ-LNK-002~003, REQ-PAY-003 |
| TC-QA-234 | S3 승인 기반 타격 + Gateway/LA-CAL 외부 C2 왕복 풀스택 E2E(`ops_s3_strike_approval.json`: `MA_ApprovalRequest`/`Status` XSD 검증·AGM/FPV 승인 발사 및 `tgt-001`/`tgt-003` 격파·`StoreLoadout` 2→1·`no_strike` 표적 `tgt-002` 거부 및 생존) | `qa/test_ops_e2e_b.py` | DEC-106, DEC-119, DEC-123, DEC-124, REQ-BHV-001~002, REQ-PAY-002, REQ-PAY-004~005, REQ-STD-001 |
| TC-QA-235 | S4 링크 상실·복구 3정책 + 10 s 히스테리시스 풀스택 E2E(`ops_s4_lost_link.json`: `GCS_LINK_CUT` 2회 주입·`HOLD`/`RESUME`/`CONTINUE` 분기 및 짧은 재수신 중 재차단 내성) | `qa/test_ops_e2e_a.py` | DEC-078, DEC-101, DEC-105, DEC-122, REQ-BHV-002, REQ-LNK-003 |
| TC-QA-236 | S5 리더 상실 → Raft 자동 리더 재선출 → GCS 편대/항로 재구성 풀스택 E2E(`ops_s5_leader_loss.json`: `KILL(uav-001)`·`uav-002` 선출·`LEADER_CHANGED` 알림·생존 4기 재구성 추종) | `qa/test_ops_e2e_b.py` | DEC-115, DEC-118, DEC-122, REQ-BHV-003, REQ-STD-001 |
| TC-QA-237 | S6 다편대(12대 3편대) 영역 분할 탐색 풀스택 E2E(`ops_s6_multi_team.json`: Lawnmower 3/3 완료·6표적 전원 탐지 및 `TrackShare` 공유·`GroupAssignment` 동적 편입·추적 재배정·RTB) | `qa/test_ops_e2e_c.py` | DEC-116, DEC-117, DEC-118, REQ-BHV-001~003, REQ-LNK-001, REQ-PAY-002, REQ-STD-001 |
| TC-QA-238 | 적/청 양측 MA 동시 호스팅 풀스택 E2E(`ops_red_ma.json`: `gcs-01`/`gcs-red-01` 진영 C2 격리·적 재머 기동·청군 적기 4기 탐지 및 `TrackShare` 공유) | `qa/test_ops_e2e_c.py` | DEC-017, DEC-106, REQ-BHV-001~003, REQ-LNK-001~002, REQ-PAY-002~003, REQ-SIM-001 |
| TC-QA-239 | 다중 GCS 독립 통제 및 교차 P2P 공유 풀스택 E2E(`ops_multi_gcs.json`: `gcs-01`/`gcs-02` 독립 지휘·`gcs-02` 승인 타격 `tgt-002` 격파·서부↔동부 교차 `TrackShare` 공유) | `qa/test_ops_e2e_c.py` | DEC-106, DEC-117, REQ-BHV-001~003, REQ-LNK-001, REQ-PAY-003~004, REQ-STD-001 |
| TC-QA-240 | Windows ↔ WSL2 Ubuntu-24.04 이종 OS 양방향 분산 연산 E2E 및 Linux `linux-release` 빌드 검증: 시나리오 A(Win Core+Datalink+WS ↔ WSL2 Agent+Bridge+LA-CAL+late-join Gateway `DEC-109`/`O-54` 복구) 및 시나리오 B(WSL2 Linux C++ Core+Datalink ↔ Win Agent) | `qa/test_net_wsl_distributed.py` | REQ-NET-001, DEC-010, DEC-027, DEC-109, DEC-141 |
| TC-QA-241 | 6-DoF Aerosonde 대규모 군집(`N=100/200/300`, `dof6_pid`/`dof6_3loop` 50:50 혼합, `waypoint` MA, 50 Hz lockstep, `K=6` 샤딩) 실측 ≥ 1.0×RT·전원 생존·NaN 0 검증 | `qa/test_dof6_300_perf.py` | REQ-PRF-002, IMP-CORE-037, IMP-AGT-082, DEC-005, DEC-108, DEC-126 |
| IMP-PAY-016 | 공대지 스탠드오프 유도탄 프로파일 `agm_standoff`(`25 km`, `min=2 km`, 순항 ~240 m/s, `lethal_radius=25 m`) 내장·시나리오 스키마 확장 | `payload/profiles/agm_standoff.json`, `payload/src/profile_loader.cpp`, `scenario/schema/scenario.schema.json` | REQ-PAY-004, REQ-STD-001, DEC-012, DEC-119 |
| TC-PAY-026 | `agm_standoff` 프로파일 로드, `MA_WEZ` 스탠드오프 사거리 단조성, `25 km` 초과 거부, 순항·종말 급강하·표적 파괴 단위 시험 | `payload/tests/test_payload.cpp` (`ctest` 111/111) | REQ-PAY-004, IMP-PAY-016 |
| IMP-AGT-098 | 공대지 SEAD/DEAD 3역할 패키지 교리 MA `sead_package_doctrine`(`ea_jammer`·`sead_shooter`·`isr_bda`, `sead_jam_window`·`BREAKAWAY`·`AUTO_RETARGET`) | `algorithms/src/swarm_algorithms/sead_package_doctrine.py` | REQ-BHV-001, REQ-BHV-003, REQ-STD-001, DEC-013, DEC-130 |
| TC-AGT-206 | `sead_package_doctrine` 3역할 FSM·재밍 창·스탠드오프 발사·`BREAKAWAY`·BDA 재지정 단위 시험 | `algorithms/tests/test_sead_package_doctrine.py` | REQ-BHV-001, REQ-BHV-003, IMP-AGT-098 |
| IMP-AGT-099 | L1 트랙(`Detection`/`TrackShare`/`PeerStatus`) 전용 3대 CBF 실행시 안전 필터 `L1CbfSafetyFilter` 및 `bfm_rule`/`bfm_rl` 기본 통합(`cbf_enabled=True`) | `algorithms/src/swarm_algorithms/cbf_rta.py`, `algorithms/src/swarm_algorithms/bfm_wvr.py` | REQ-BHV-001, REQ-STD-001, DEC-013, DEC-144 |
| TC-AGT-207 | `L1CbfSafetyFilter` Hard Deck·실속·MAC 분리 및 `bfm_rule`/`bfm_rl` L1 경계 준수 단위 시험 | `algorithms/tests/test_cbf_rta.py` | REQ-BHV-001, REQ-STD-001, IMP-AGT-099 |
| TC-QA-253 | 공대지 SEAD/DEAD 3역할 패키지(`ea-1`·`sead-1`·`isr-1` vs `sam-1`) + `agm_standoff` 실스택 Lockstep E2E 및 결정성 검증 | `qa/test_sead_package_e2e.py`, `scenario/examples/sead_dead_package_demo.json` | REQ-BHV-001, REQ-BHV-003, REQ-PAY-004, IMP-PAY-016, IMP-AGT-098 |
| TC-QA-254 | 4:4 BVR(`40 km` 조우) → WVR 연속 다층 교전(`bvr_aam_doctrine` `skate`/`banzai` → `WVR_MERGE` `bfm_rule` + `gun_20mm`) 실스택 Lockstep E2E 및 결정성 검증 | `qa/test_bvr4v4_wvr_e2e.py`, `scenario/examples/bvr_to_wvr_4v4.json` | REQ-BHV-001, REQ-BHV-003, REQ-PAY-004, IMP-PAY-015, IMP-AGT-096 |
| IMP-API-038 | 계약 `0.32.0` `DynamicsKind.DYNAMICS_KIND_DOF6_FIGHTER = 8` Protobuf 및 Python 바인딩 추가 | `proto/swarm/v1/entity.proto`, `api/python/src/swarm_api/__init__.py` | REQ-DYN-002, DEC-146 |
| TC-API-022 | 계약 `0.32.0` 버전 및 `DYNAMICS_KIND_DOF6_FIGHTER = 8` 직렬화 검증 | `api/python/tests/test_contract_epoch.py` | REQ-DYN-002, IMP-API-038, DEC-146 |
| IMP-SCN-021 | 시나리오 JSON Schema 및 검증기 `"dof6_fighter"` / `airframe`(`f16`/`fa18`/`f15`) 수용 | `scenario/src/swarm_scenario/schema/scenario.schema.json`, `scenario/src/swarm_scenario/validate.py` | REQ-CFG-002, REQ-DYN-001, DEC-146 |
| IMP-DYN-016 | C++20 17상태 쿼터니언 6-DoF 전투기 3기종(`f16`/`fa18`/`f15`) 강체 동역학 및 팩토리 통합 | `dynamics/include/swarm/dyn/dof6_fighter.hpp`, `dynamics/src/dof6_fighter.cpp`, `dynamics/src/factory.cpp` | REQ-DYN-001, REQ-DYN-002, DEC-146 |
| IMP-DYN-017 | C++20 6-DoF 전투기 내루프 FLCS/CAS(RSS 안정화·AOA 리미터·ARI) 및 외루프 GNC(`gnc_kinematic`/`gnc_hsa`) | `dynamics/src/dof6_fighter.cpp` | REQ-DYN-001, REQ-DYN-002, DEC-146 |
| TC-DYN-024 | 6-DoF 전투기 3기종(`f16`/`fa18`/`f15`) 트림 잔차(`< 1e-8`) 및 수평 직진 단위 시험 | `dynamics/tests/test_dynamics.cpp` (`ctest` 114/114) | REQ-DYN-001, IMP-DYN-016, DEC-146 |
| TC-DYN-025 | F-16 HSA 계단 응답·고-G/AOA 리미터·F/A-18 고AOA·F-15 고상승 단위 시험 | `dynamics/tests/test_dynamics.cpp` (`ctest` 114/114) | REQ-DYN-001, IMP-DYN-017, DEC-146 |
| TC-DYN-026 | `DYNAMICS_KIND_DOF6_FIGHTER` 팩토리·`map_control` 3모드·360° 수직 루프 무특이점 단위 시험 | `dynamics/tests/test_dynamics.cpp` (`ctest` 114/114) | REQ-DYN-002, IMP-DYN-016, IMP-DYN-017, DEC-146 |
| TC-QA-255 | 6-DoF 전투기 1:1 WVR(`f16` vs `fa18` + `bfm_rule` + `gun_20mm`) 실스택 Lockstep E2E 및 결정성 검증 | `qa/test_dof6_fighter_e2e.py`, `scenario/examples/dof6_fighter_wvr_1v1.json` | REQ-DYN-001, REQ-DYN-002, IMP-DYN-016, IMP-DYN-017, DEC-146 |

## 시험 결과

| TC | 결과 | 일자 | 환경 |
|---|---|---|---|
| TC-API-001 | 통과 | 2026-11-01 | Windows, uv + CPython 3.12 |
| TC-API-002 | 통과 | 2026-11-01 | Windows, uv + CPython 3.12 |
| TC-API-003 | 통과 | 2026-11-01 | Windows, MSVC + vcpkg (`msvc-debug`) |
| TC-API-004 | 통과 | 2026-11-01 | Windows, MSVC + vcpkg + Zenoh 1.10.2 (`msvc-debug`) |
| TC-API-005 | 통과 | 2026-11-01 | Windows, uv + CPython 3.12 + eclipse-zenoh 1.10.2 |
| TC-INT-001 | 통과 | 2026-11-02 | Windows, MSVC + vcpkg (`msvc-debug`) + uv + Zenoh 1.10.2, Chromium(앱 내장 브라우저) |
| TC-INT-002 | 통과 | 2026-11-02 | 위와 같음 |
| TC-INT-003 | 통과 | 2026-11-02 | 위와 같음 |
| TC-INT-004 | 통과 | 2026-11-02 | 위와 같음, 3배속 재생 |
| TC-INT-005 | 통과 | 2026-11-02 | 위와 같음, 계약 0.6.0 병합 후 (wp0-contracts dacf4be) |
| TC-INT-006 | 통과 | 2026-11-02 | 위와 같음, 계약 0.6.0 병합 후 (wp0-contracts dacf4be) |
| TC-INT-007 | 통과 | 2026-11-02 | 위와 같음, 계약 0.6.0 병합 후 (wp0-contracts dacf4be) |
| TC-INT-008 | 통과 | 2026-11-02 | 계약 0.8.0(wp0-contracts fde329c까지). 시나리오의 run.mode=lockstep일 때만. CLI `--mode lockstep`만으로는 준비 신호가 없어 교착. lockstep `--rate 1`에서 probe hold·racetrack·route·params도 통과 |
| TC-INT-009 | 불합격 | 2026-11-02 | 지각 Agent가 시나리오를 받지 못해 틱이 나가지 않는다. 담당 WP1(Core). `docs/40_reports/20_p0_demo.md` §6 |
| TC-INT-010 | 통과 | 2026-11-02 | `{'racetrack_guidance': 'choice'}` 거부, 기존 값 유지 |
| TC-INT-011 | 통과 | 2026-11-02 | 12대 선택 `전송 (12대)` 최상단, 재생 배지·버튼 비활성, 3배속 지연 평균 약 21 ms |
| TC-API-006 | 통과 | 2026-11-02 | Windows, uv + CPython 3.12 |
| TC-API-007 | 통과 | 2026-11-02 | Windows, uv + CPython 3.12 |
| TC-API-008 | 통과 | 2026-11-13 | Windows, uv + CPython 3.12 + eclipse-zenoh 1.10.2 |
| TC-API-014 | 통과 | 2026-12-06 | Windows, MSVC(`msvc-debug`/`msvc-release`) + uv CPython 3.12 (계약 0.27.0) |
| TC-API-015 | 통과 | 2026-12-17 | Windows, MSVC(`msvc-release`) + uv CPython 3.12 (계약 0.28.0, `IMP-API-030`, `DEC-141`) |
| TC-API-016 | 통과 | 2026-12-25 | Windows + WSL2 Ubuntu 26.04 LTS(`cyclonedds 0.10.5`, `SWARM_BUS_WITH_DDS=ON`, `IMP-API-031`, `DEC-142`) |
| TC-API-017 | 통과 | 2026-12-25 | Windows + WSL2 Ubuntu 26.04 LTS(`api/python/tests/test_env_setup.py`, `env_setup.py check`/`init`, `qa/test_dds_l1_e2e.py`, 하드코딩 절대경로 0건, `IMP-API-032`) |
| TC-API-018 | 통과 | 2026-12-25 | Docker `swarmflsim:ubuntu26.04`(`3.6GB`): `ctest` 101/101, Python bus+DDS 20/20(0 skipped), `test_dds_l1_e2e.py -k determinism` PASSED, `docker compose up -d` 4서비스 정상 기동·정리(`IMP-API-034`) |
| TC-API-019 | 통과 | 2026-12-26 | Windows, MSVC(`msvc-release`) + uv CPython 3.12 (계약 0.29.0, `IMP-API-035`, `DEC-130`) |
| TC-QA-001 | 통과 | 2026-11-03 | `msvc-debug`, 계약 0.8.0 (4e3c4c3). 결과·결함은 `docs/40_reports/21_qa_report.md` |
| TC-QA-002 | 통과 | 2026-11-03 | 위와 같음 |
| TC-QA-003 | 통과 | 2026-11-03 | 위와 같음 |
| TC-QA-004 | 통과 | 2026-11-03 | 위와 같음. 견고성만, 탐지·교전은 Core 미구현 |
| TC-QA-005 | 통과 | 2026-11-03 | 위와 같음. dof5/dof6은 Core 종료(결정 확인 D-3) |
| TC-QA-006 | 통과 | 2026-11-05 | 4차 DEC-044 후 1.61배 (`docs/40_reports/21_qa_report.md` §11) |
| TC-QA-007 | 통과 | 2026-11-05 | 4차 0.92배 |
| TC-QA-008 | 통과 | 2026-11-05 | 4차 0.27배 |
| TC-QA-009 | 통과 | 2026-11-03 | 위와 같음. sim/벽시계 1.00 |
| TC-QA-010 | 통과 | 2026-11-03 | 위와 같음. 비정상 rate 거부 확인(QA-003 수정), 2차 재시험 |
| TC-QA-011 | 통과 | 2026-11-03 | 위와 같음 |
| TC-QA-012 | 통과 | 2026-11-03 | 2차: 비유한 위치·dof5/6·빈 시나리오 거부 후 생존(QA-001·003, D-3 수정 확인) |
| TC-QA-013 | 통과 | 2026-11-03 | 2차: 기준 변경(순서 뒤바뀜 허용, 간격 둔 마지막 명령 도달) |
| TC-QA-014 | 불합격 | 2026-11-03 | 2차: 경로·hold 반경 NaN 무응답(QA-014). 나머지 REJECTED 일관 |
| TC-QA-015 | 불합격 | 2026-11-03 | 2차: 홍수 후 lockstep 영구 정지, Datalink 대기(QA-012) |
| TC-QA-016 | 통과 | 2026-11-03 | 2차: `inf`·`NaN` 포함 모두 range 거부, Agent 생존(QA-002 수정 확인) |
| TC-QA-017 | 통과 | 2026-11-03 | SENSOR 고장은 기록만(결정 확인 D-2) |
| TC-QA-018 | 통과 | 2026-11-03 | `jam_zone`은 시험이 직접 발행 |
| TC-QA-019 | 통과 | 2026-11-03 | realtime. Core 재기동 후 재개 |
| TC-QA-020 | 통과 | 2026-11-03 | 2차: Agent 이탈 정지, Core 대기 로그, Reset+Start 복구(DEC-038) |
| TC-QA-021 | 통과 | 2026-11-03 | 고배속 재생 프레임 감소(QA-008) |
| TC-QA-022 | 통과 | 2026-11-03 | 2579 프레임 최대 차이 0.000000 m |
| TC-QA-023 | 통과 | 2026-11-03 | Core·Datalink 안정, Logger +5 MB(QA-006) |
| TC-QA-024 | 통과 | 2026-11-05 | 4차: DEC-044 후 s3 시드 7·20261104, s6 flocking 100기 모두 불일치 0 (QA-016 해결) |
| TC-QA-025 | 통과 | 2026-11-03 | Agent 평균 63%, RSS 4.5→72.7 MB, 증가 없음 |
| TC-QA-026 | 통과 | 2026-11-05 | 5차(ee0f234): flocking 100기 손실률 1.905% 대 Monitor 1.9%, 평균 지연 20.0 ms 일치. QA-018 재현 안 됨 |
| TC-QA-027 | 통과 | 2026-11-03 | Core·Datalink 재시작 후 UI 복구. Core 정지 시 붉은 배지 표시(QA-015 수정) |
| TC-QA-028 | 통과 | 2026-11-05 | 4차: 이탈 시 정지·Core 대기 로그, Reset+Start 복구. waiting_participants 필드는 미확인 |
| TC-QA-029 | 해석 | 2026-11-05 | 4차: 20배속 수신기 1358/관찰자 1082, 설계 한계 |
| TC-QA-030 | 통과 | 2026-11-05 | 5.5 s 뒤 agent-0 표시, Reset 뒤 비움. UI 경고·재생 누락 프레임 표시도 브라우저로 확인(§12) |
| TC-QA-031 | 통과 | 2026-11-05 | 6차 P5: 버스 Detection 건수 = MS 포트 건수(lockstep 11쌍). 지형 가림은 DEM 없음(QA-022)으로 미확인 |
| TC-QA-032 | 통과 | 2026-11-05 | 고장 중 Detection 0·active=false, 해제 프레임부터 재개(lockstep·realtime) |
| TC-QA-033 | 부분 통과 | 2026-11-05 | AGM 1건 launch→spawn→2,501 m→impact·kill→alive=false. 평지만(QA-022), 승인 흐름·AAM·FPV 미확인 |
| TC-QA-034 | 통과 | 2026-11-05 | 구역 안 수신 27,121건 모두 JAMMED. 늦은 구독자는 구역을 못 받음(QA-021) |
| TC-QA-035 | 불합격 | 2026-11-05 | 3회 중 1회가 프레임 11,427부터 최대 2 mm 어긋남(QA-019) |
| TC-QA-036 | 불합격 | 2026-11-05 | 구역 표시됨. 발사 순간 렌더링 중지(QA-023), FOV 입력 없음(QA-020) |
| TC-QA-037 | 원인 확인 | 2026-11-06 | 0 지연 전달(rx_time = T(k-1))을 Datalink가 틱 k에 내어 Agent 소비 프레임이 벽시계에 따라 갈린다. WP4 Datalink, 계약 보완 WP0 (QA-019, D-18) |
| TC-QA-038 | 통과 | 2026-11-06 | GCS가 SensorActivity 147,976건·StrikeActivity 53건 수신. UI FOV 표시, 발사 뒤 렌더링 유지. QA-020 해소, QA-023 수정 확인 |
| TC-QA-039 | 통과 | 2026-11-06 | 고장 두절 13.3 s 동안 수신 0, 해제 뒤 0.02 s에 재수신. 거리 초과 뒤 수신 0. 재밍은 수신자 기준이라 업링크는 안 끊김(D-19) |
| TC-QA-040 | 통과 | 2026-11-06 | 6회 모두 수신 순서·프레임·본문 동일. 송신 프레임 - onboard 프레임 = 1 |
| TC-QA-041 | 통과 | 2026-11-06 | 24회 모두 궤적 한 무리, MA 입력·LinkOutcome·이벤트(seq 맞춤) 차이 0. 0 지연 전달 0, 최소 지연 20 ms. QA-019 해소 |
| TC-QA-042 | 통과 | 2026-11-06 | 늦은 구독자 지연 0.22~0.96 s, 주기 1.0 s. KILL 뒤 꺼짐 1건, 그 뒤 붙은 구독자·UI 새로 고침에는 구역 없음. QA-021 해소 |
| TC-QA-043 | 통과 | 2026-11-06 | 기체당 SensorActivity 10.0 msg/s(간격 0.1 s), 약 1.47 kB/s. 변경 전 50 msg/s, 7.36 kB/s |
| TC-QA-044 | 통과 | 2026-11-06 | 재시험(1decbcb): 설악·한라 kill 3건이 DEM 기대값과 같고 격자 밖 0 m. DEM 아래 시작 uav-004(시작 DEM 820.0 m)는 경고 후 시작 프레임 kill(DEC-060). QA-022·024 해소. 첫 실행은 부분 통과 |
| TC-QA-045 | 통과 | 2026-11-06 | 재시험(1decbcb): 함께 주면 경고 후 DEM 사용(DEC-061). 없는 파일 rc 1. QA-025 해소. 첫 실행은 불합격 |
| TC-QA-046 | 통과 | 2026-11-06 | 3회 궤적·MA 입력·LinkOutcome·이벤트(seq 맞춤, spawn 포함) 차이 0. 0 지연 전달 0. Core·Datalink RSS 증가 없음, Agent 뒤 절반 +1 MB 미만 |
| TC-QA-047 | 통과 | 2026-11-06 | 재시험(80a1cda, r12L): 발사·도달 변경 보고, 비행 중만 1 s 주기, 도달 뒤 주기 없음(수신 46→11건). SensorActivity 10 Hz 유지 |
| TC-QA-048 | 통과 | 2026-11-06 | 2 Hz 간격 0.5 s, 50 Hz·0 간격 0.02 s(매 틱), 기본 10 Hz 간격 0.1 s |
| TC-QA-049 | 통과 | 2026-11-06 | 재시작 뒤 0.80~0.88 s 안에 재두절, 그 뒤 구역 안 전달 0. 재시작 직후 전달 48·80건(O-6) |
| TC-QA-050 | 정리 | 2026-11-06 | frame 0 단발 truth 이벤트는 jam_zone뿐(재발행). 현재 영향 없음 |
| TC-QA-051 | 통과 | 2026-11-06 | 내장 GPU headless 38~86 FPS, 실패 요청 0, 콘솔 404 1건(favicon 추정). 출처 표기 2건 확인 |
| TC-QA-052 | 통과 | 2026-11-06 | 설악·한라 정상부 차폐 센서 각 2기 Detection 0(여유 −45.4·−0.29, −58.9·−0.41 m), 고도 상향·이동 센서 각 3기 300/300. 14쌍 Python 기대와 일치 |
| TC-QA-053 | 통과 | 2026-11-06 | 평지 0 m에서 14쌍 모두 300/300, 거리 Core = Python |
| TC-QA-054 | 통과 | 2026-11-06 | 50 m 표본 경계 고도 ±1 m 판정이 Python과 같다. 경계가 5 m 표본보다 1.23·2.98 m 낮다(O-8). 끝점 허용은 판정에 관여하지 않음 |
| TC-QA-055 | 통과 | 2026-11-06 | 재시험(80a1cda): 빠진 변화 0. 상한이 늦춘 것은 같은 거부 키의 REJECTED 1건(100 ms 뒤 최신 값, 지연 140 ms). 키별 마지막 상태 전달 |
| TC-QA-056 | 통과 | 2026-11-06 | 재시험(80a1cda, DEC-063): 같은 프레임 LAUNCHED w04가 0·10 Hz 모두 7.26 s 도착, LAUNCHED w02도 도착. QA-026 해소. 첫 실행은 부분 통과 |
| TC-QA-057 | 통과 | 2026-11-06 | 주기 틱 13개 모두 보낸 키 = 비행 중 무장, 종료 키 재보고 0. 같은 키 최소 간격 100 ms, 다른 무장 키는 0~40 ms. GCS 수신 102→40건 |
| TC-QA-058 | 통과 | 2026-11-07 | 프레임 249 MISSED expired, 10·0 Hz lockstep과 realtime 모두 GCS 1건(5.04 s), 6 s 틱부터 빠짐. 종료 키 재보고 0 |
| TC-QA-059 | 통과 | 2026-11-07 | 프레임 361 w02 IMPACT 살상에 w03 포함, w03 MISSED destroyed 1건(7.26 s), 이후 빠짐. 표적 소멸 뒤 w04는 마지막 위치로 IMPACT(O-11) |
| TC-QA-060 | 통과 | 2026-11-07 | 발사 판정은 DEM 가시선 사용(−0.285 m lock_failed, +0.312 m LAUNCHED). 조준점 발사·비행 중 탐색기는 가시선 미사용, 능선 지면 충돌. D-24, O-10 |
| TC-QA-061 | 통과 | 2026-11-07 | realtime 10 Hz: 변화 12건 모두 도착(25~45 ms), 같은 키 미룸 1건 121 ms, 다른 무장 키 0~40 ms, 수신 40건, overrun 0 |
| TC-QA-062 | 통과 | 2026-11-07 | 1 s 창 51변화: 10 Hz·realtime 100 ms 간격 11건, 0 Hz 20 ms 51건. 마지막 상태 전달 |
| TC-QA-063 | 통과 | 2026-11-07 | 9쌍 모두 허용 0.5 m 기대와 일치, 허용 0과 다른 4쌍(A1·A2·A3 AGL 0, B1 AGL 0.6) 보임 |
| TC-QA-064 | 통과 | 2026-11-07 | 7,909.7 m, 경계 4.8429 m(허용 0.5)·4.8737 m(허용 0). 사이 고도 4.858 m 보임, 3고도 모두 일치 |
| TC-QA-065 | 통과 | 2026-11-07 | hill: 기대 T 101–159, C 160–306, T 307–754와 재계산 상태 651프레임 일치(불일치 0). 표적까지 1.62 m 도달 |
| TC-QA-066 | 통과 | 2026-11-07 | edge: T→C→T→C→T 4회 전환 모두 같은 프레임(여유 −0.005 m 포함), 두 번째 고정점은 직전 T 프레임 표적 위치. 표적 도달 |
| TC-QA-067 | 통과 | 2026-11-07 | flat 내내 T(648프레임), coord 내내 조준점 유도(635프레임), 조준점까지 1.76 m |
| TC-QA-068 | 통과 | 2026-11-07 | hill·edge 각 2회: 궤적·이벤트·StrikeActivity 모두 일치 |
| TC-QA-069 | 통과(TC-QA-084로 재판정) | 2026-11-08 | 15차는 부분 통과(VI 0건, D-26). 16차에서 VI 수신 확인 |
| TC-QA-070 | 통과 | 2026-11-08 | msvc-debug, Zenoh 1.10.2, agra_lacal 45274ce |
| TC-QA-071 | 통과 | 2026-11-08 | msvc-debug, Zenoh 1.10.2, agra_lacal 45274ce |
| TC-QA-072 | 통과 | 2026-11-08 | msvc-debug, Zenoh 1.10.2, agra_lacal 45274ce |
| TC-QA-073 | 통과 | 2026-11-08 | msvc-debug, Zenoh 1.10.2, agra_lacal 45274ce |
| TC-QA-074 | 통과 | 2026-11-08 | msvc-debug, Zenoh 1.10.2, agra_lacal 45274ce |
| TC-QA-075 | 통과 | 2026-11-08 | msvc-debug, Zenoh 1.10.2, agra_lacal 45274ce |
| TC-QA-076 | 통과 | 2026-11-08 | msvc-debug, Zenoh 1.10.2, agra_lacal 45274ce |
| TC-QA-077 | 통과 | 2026-11-08 | msvc-debug, Zenoh 1.10.2, agra_lacal 45274ce |
| TC-QA-078 | 통과 | 2026-11-08 | r2: 12,986건 XSD 통과, 기체당 1 Hz 기대값과 일치 |
| TC-QA-079 | 통과 | 2026-11-08 | 항법 잡음 0 조건. 변환 오차 0 m |
| TC-QA-080 | 통과 | 2026-11-08 | DEGRADED·OPERATIONAL 전환, 약 70 ms |
| TC-QA-081 | 통과(TC-QA-087로 재판정) | 2026-11-09 | 16차는 조건부 통과(D-28). 17차에서 재판정 |
| TC-QA-082 | 통과 | 2026-11-08 | 초당 5.0 → 2.9 → 0 → 5.0건 |
| TC-QA-083 | 통과 | 2026-11-08 | 다른 버스와의 격리 시험은 안 함 |
| TC-QA-084 | 통과 | 2026-11-08 | 13종 중 9종 발행, 발신자 없는 4종 남음 |
| TC-QA-085 | 통과 | 2026-11-09 | 통합 실행, 역행 0, 마지막 상태 EXECUTING |
| TC-QA-086 | 통과 | 2026-11-09 | §24와 같은 흐름 |
| TC-QA-087 | 통과 | 2026-11-09 | 기대값은 `docs/40_reports/21_qa_report.md` §25.5 |
| TC-QA-088 | 통과 | 2026-11-09 | §24 수준 유지 |
| TC-QA-089 | 통과 | 2026-11-09 | 항로점 3개 최소 거리 26 m 안팎 |
| TC-QA-090 | 통과(TC-QA-103으로 재판정) | 2026-11-10 | 18차는 조건부 통과(D-29). 19차에서 재판정 |
| TC-QA-091 | 통과 | 2026-11-09 | 외부 MA_TaskStatus까지 일치 |
| TC-QA-092 | 통과 | 2026-11-09 | 대조 2대 MP 수신 0 |
| TC-QA-093 | 통과 | 2026-11-09 | 범위 밖 9건 기록, XSD 위반 3건 -ERR |
| TC-QA-094 | 통과 | 2026-11-09 | 승인 요청은 QA 주입 |
| TC-QA-095 | 통과 | 2026-11-09 | rx와 MCAP. UI는 시험 클라이언트로 대체 |
| TC-QA-096 | 통과 | 2026-11-09 | FAULT_INJECTED |
| TC-QA-097 | 통과 | 2026-11-09 | 13,064건 XSD 통과 |
| TC-QA-098 | 통과 | 2026-11-10 | 각 8/8, 16쌍 중 8쌍이 MissionPlan 먼저 도착, lockstep 8/8 |
| TC-QA-099 | 통과 | 2026-11-10 | 외부 CANCELED |
| TC-QA-100 | 통과 | 2026-11-10 | waypoint 4대. flocking은 O-28 |
| TC-QA-101 | 통과(TC-QA-106으로 재판정) | 2026-11-10 | 19차는 조건부 통과(D-30). 20차에서 재판정 |
| TC-QA-102 | 통과 | 2026-11-10 | 시각 0 처리 0건. UI는 시험 클라이언트 |
| TC-QA-103 | 통과 | 2026-11-10 | flocking 2점은 설계대로 REJECTED |
| TC-QA-104 | 통과 | 2026-11-10 | 외부 입력 32건 발행 |
| TC-QA-105 | 통과 | 2026-11-10 | 13,067건 XSD 통과 |
| TC-QA-106 | 통과 | 2026-11-10 | noloss·loss·고장 각 8회 동일. D-30 해소 |
| TC-QA-107 | 통과 | 2026-11-10 | 변화 시각 8회 동일 |
| TC-QA-108 | 통과 | 2026-11-10 | 4개 시나리오 5~8회 동일 |
| TC-QA-109 | 통과 | 2026-11-10 | 경고 0건. 실제로 세어지는 경우의 통합 동작은 미확인 |
| TC-QA-110 | 통과 | 2026-11-10 | waypoint 4대 순서 유지 |
| TC-QA-111 | 통과 | 2026-11-10 | 13,070건 XSD 통과 |
| TC-QA-112 | 통과 | 2026-11-10 | 기준선 변화는 IMP-AGT-036의 의도된 결과 |
| TC-QA-113 | 통과 | 2026-11-10 | 5회 공통 구간 동일. 외부 입력이 있는 구성은 재현 대상 아님 |
| TC-QA-114 | 측정 | 2026-11-10 | 3-DoF 100대 waypoint 1.0배(P 고정 1.7배), flocking 0.27배(0.45배). 판정 아님 |
| TC-QA-115 | 측정 | 2026-11-10 | waypoint는 ControlOutput put 30%, flocking은 MA 59%. 프레임의 끝은 Agent가 98% 이상 정함 |
| TC-QA-116 | 측정 | 2026-11-10 | waypoint 314건/프레임, flocking 2,330건/프레임 |
| TC-QA-117 | 측정 | 2026-11-10 | flocking은 GIL 포화, waypoint는 프레임의 70% |
| TC-QA-118 | 측정 | 2026-11-10 | 4분할 2.76배 실측, 일괄화+FA C++ 약 11배 추정. 8분할은 D-31로 측정 불가 |
| TC-QA-119 | 통과 | 2026-11-10 | 상실은 마지막 Heartbeat 수신 후 5.06 s, 선회 반경 312 m, 130 s 새 명령으로 종료 |
| TC-QA-120 | 통과 | 2026-11-10 | 상실은 마지막 수신 후 5.06 s, 새 명령까지 선회 유지. GCS만 덮는 구역은 상실 없음 |
| TC-QA-121 | 통과 | 2026-11-10 | 지정 3경로와 항로 모두 복구 직후 재개. 작업 없는 기체(D-32)는 IMP-AGT-039 뒤 상실 전 비행 복귀 확인 |
| TC-QA-122 | 통과 | 2026-11-10 | 지정 3경로와 재밍 통과 모두 상실 없이 지속 |
| TC-QA-123 | 통과 | 2026-11-10 | 작업 정책이 `ma_params`를 앞섬. hold·formation·flocking 확인, 3 s 두절은 상실 아님 |
| TC-QA-124 | 통과 | 2026-11-10 | 독립 기체 궤적·링크 결과 동일. 같은 무리·편대 영향은 O-37 |
| TC-QA-125 | 통과 | 2026-11-10 | 5개 구성 각 5회 LinkOutcome·GCS 수신·상태·궤적 동일 |
| TC-QA-126 | 통과 | 2026-11-10 | 시나리오 3건 `continue` 반영 뒤 `p5_e2e`, `jam_late`, `dl_restart_jam`, TC-QA-039, TC-QA-003·018·024 재실행 통과 (§30.11) |
| TC-QA-127 | 통과 | 2026-11-10 | 8구성 각 3회 끝까지, 프레임 누락 0, 이상 종료 0 |
| TC-QA-128 | 통과 | 2026-11-10 | 프레임당 NavigationBatch 1건, 참여자당 ControlBatch 1건, 항목 수 일치, 옛 키 0건 |
| TC-QA-129 | 통과 | 2026-11-10 | 8구성 3회 truth·NavigationBatch·ControlBatch 바이트 동일, 이벤트 순서 동일 |
| TC-QA-130 | 통과 | 2026-11-10 | `p5_e2e` lockstep·realtime·range·link cut, `jam_late`, `dl_restart_jam`, TC-QA-039, strike 도구, `p2_lostlink` cut·det, TC-QA-003·018·024 |
| TC-QA-131 | 통과 | 2026-11-10 | `gw_plan` r1·order-trial·lockstep-det, `gw_integ`. XSD 실패 0 |
| TC-QA-132 | 미통과 | 2026-11-10 | D-33. 15회 중 5회 경고, 재현성 비교는 전부 동일 |
| TC-QA-133 | 측정 | 2026-11-10 | waypoint 기본 10.21배, P 고정 9.87배, Logger 켬 9.05배 (§31.4) |
| TC-QA-134 | 측정 | 2026-11-10 | FA·제어 발행 6.3→0.44 ms, 항법 수신 4.5→0.83 ms (§31.5) |
| TC-QA-135 | 측정 | 2026-11-10 | 프레임당 314건→125건, Agent 입력 204→약 7건 (§31.6) |
| TC-QA-136 | 추정 | 2026-11-10 | FA C++ 기본 약 12.6배, P 고정 약 12.4배. §29의 일괄화 5.4배·기본 6~8배는 과소 (§31.7) |
| TC-QA-132 | 통과 | 2026-11-13 | 재판정(§32.6). 계약 0.18.0 뒤 16회 경고 0건, 부하 14회 0건, 바이트 동일. D-33 해결 |
| TC-QA-137 | 측정 | 2026-11-13 | Agent 1개 Logger 켬 짧은 창 7.61배·긴 창 8.74배, 최고 2·4분할 P 긴 창 9.8배. 10배 구성 없음 (§32.3) |
| TC-QA-138 | 측정 | 2026-11-13 | `link/state` 끔: Agent 1개 8.83배, 2·4분할 11.7~12.8배. 원인 분리용 (§32.3) |
| TC-QA-139 | 측정 | 2026-11-13 | Logger 비용 0.30~0.39 ms. 장벽 밖, `link/**` 0.16 ms 최대, 디스크 무관, 1 Hz 긴 프레임에 약 0.2 ms (§32.4) |
| TC-QA-140 | 통과 | 2026-11-13 | 40회 정지 0건 |
| TC-QA-141 | 통과 | 2026-11-13 | 3,000 프레임 3회 truth·항법·제어 바이트 동일 |
| TC-QA-142 | 통과 | 2026-11-13 | 관측기 닫기·시간 제한, 정지 프레임을 Core 상태로. 501은 부하 6회에서 재현 안 됨 (§32.6) |
| TC-QA-143 | 미달 | 2026-11-14 | Agent 1개 Logger 켬 긴 창 8.45배(2.37 ms)·P 고정 8.52배, 짧은 창 7.75·8.03배. 0.35~0.37 ms 부족 (§33.3) |
| TC-QA-144 | 측정 | 2026-11-14 | Logger 끔 긴 창 9.84·9.85배(2.03 ms). Logger 비용 짝 비교 약 0.3 ms, 24차와 같음 (§33.3) |
| TC-QA-145 | 측정 | 2026-11-14 | Logger 켬 25 ms 이상 10~14 → 4~5개, 10 ms 이상 31~32 → 16~21개. 보통 프레임 평균 +0.15~0.3 ms, 총비용 줄지 않음 (§33.4) |
| TC-QA-146 | 통과 | 2026-11-14 | 3,000 프레임 Logger 끔·켬 각 2회 바이트 동일 |
| TC-QA-147 | 통과 | 2026-11-14 | 15회 경고 0건, 재현성 비교 전부 동일 |
| TC-QA-148 | 통과 | 2026-11-15 | 긴 창 6회 중앙값 12.43배(1.61 ms), 묶음 a 11.43·b 12.48배. 여유 0.39 ms (§34.3) |
| TC-QA-149 | 통과 | 2026-11-15 | P 고정 12.27배(1.63 ms). Logger 끔 13.52·13.00배, Logger 비용 짝 비교 0.10 ms (§34.3) |
| TC-QA-150 | 통과 | 2026-11-15 | 3,000 프레임 3구성 각 2회 truth·항법·제어 바이트 동일 |
| TC-QA-151 | 통과 | 2026-11-15 | 15회 경고 0건, 재현성 비교 전부 동일 |
| TC-QA-152 | 통과 | 2026-11-15 | 2분할 13.52배(Logger 끔), 시작 10회 정지 0건 (§34.6) |
| TC-QA-153 | 측정 | 2026-11-15 | Agent 안 1.02 ms(FA 0.44), Agent 밖 0.61 ms. 1 Hz 위상 0 몫 0.13 ms/프레임 (§34.5) |
| TC-QA-154 | 통과 | 2026-11-15 | 미발견 시 경고, `ON`이면 구성 실패. D-34 해결 (§34.7) |
| TC-QA-155 | 통과 | 2026-11-16 | 결함 34건: 해소 23, 결정됨 9, 열림 1, 사용자 결정 1. 관찰 44건: 해소 7, 결정됨 21, 열림 13, 사용자 결정 3 (§35) |
| TC-QA-156 | 통과 | 2026-11-16 | 13/13 300 프레임 완료, 정지 0, truth 차이 0. D-31 재현 안 됨 (§35.4) |
| TC-QA-157 | 통과 | 2026-11-16 | 네 항목 모두 코드상 그대로 (§35.4) |
| TC-QA-158 | 통과 | 2026-11-16 | 4종 모두 외부 도달, ext1·ext2 XSD 실패 0, 2회 같음. D-26 해소, O-20 해소 (§36.2) |
| TC-QA-159 | 통과 | 2026-11-16 | 승인 → EXECUTING, 거부·시간 초과 → REJECTED, 계획 작업 승인 뒤 시작. strike는 요청 단계 전(O-45) (§36.3) |
| TC-QA-160 | 통과 | 2026-11-16 | 12 s 끊김 뒤 키별 1회 재송신, 3 s 끊김 재송신 없음, 평소 변화 보고 0. O-16 해소 (§36.4) |
| TC-QA-161 | 통과 | 2026-11-16 | 구독 뒤 0.18~0.24 s에 마지막 값 수신, 기존 구독자도 1회 중복. O-19 해소 (§36.5) |
| TC-QA-162 | 통과 | 2026-11-16 | Agent 1·2분할 각 2회 차이 0 (GCS rx 2497건 포함), 경고 0 (§36.6) |
| TC-QA-163 | 통과 | 2026-11-16 | 두 쿼리 모두 연결됨, vitest 64 passed. D-15 해소 (§36.6) |
| TC-QA-164 | 통과 | 2026-11-17 | 위반 입력 4종 실패, 정상 입력 통과 (§37.4) |
| TC-QA-165 | 통과 | 2026-11-17 | 위반 입력 4종 실패 (§37.4) |
| TC-QA-166 | 통과 | 2026-11-17 | 위반 입력 9종 실패, 자세 행렬 계산 검산 (§37.4) |
| TC-QA-167 | 통과 | 2026-11-17 | 위반 입력 5종 실패, 실제 algorithms/ 금지 import 0 (§37.4) |
| TC-QA-168 | 통과 | 2026-11-17 | 위반 입력 4종 실패, 시간 초과 미수행 통과 (§37.4) |
| TC-QA-169 | 통과 | 2026-11-17 | 위반 입력 4종 실패 (§37.4) |
| TC-QA-170 | 통과 | 2026-11-17 | 위반 입력 3종 실패, 해당없음 행 근거는 보지 않음 (§37.4) |
| TC-QA-171 | 통과 | 2026-11-17 | 2회 실패 뒤 성공, 계속 실패 시 False·임시 파일 없음 (§37.4) |
| TC-QA-172 | 측정 | 2026-11-17 | C4 통과, C1·C2·C3·C5·C6 실패(D-35~39), C7 정보. 2회 판정 같음 (§37) |
| TC-QA-173 | 자동 | 2026-11-18 | 통과. 실제 계약에서 기체 내부 = EngagementCriteria·SensorCommand·JammerCommand·StrikeCommand·FlightCommand(+MissionPlan은 변환기 있어 정보). 29차 자료 재판정 C1 통과 (§38) |
| TC-QA-174 | 자동 | 2026-11-18 | 통과 (§38) |
| TC-QA-175 | 자동 | 2026-11-18 | 통과 (§38) |
| TC-QA-176 | 자동 | 2026-11-18 | 통과. history.jsonl 첫 줄 = 29차(b80a848) (§38) |
| TC-QA-177 | 자동 | 2026-11-18 | 통과 (§38) |
| TC-QA-178 | 측정 | 2026-11-18 | C1·C2·C3·C4·C6 통과, C5 실패(O-47만), C7 정보. D-35~39 해소, 신규 없음, 2회 같음 (§39) |
| TC-QA-179 | 자동 | 2026-11-19 | 통과 (§40) |
| TC-QA-180 | 자동 | 2026-11-19 | 통과 (§40) |
| TC-QA-181 | 자동 | 2026-11-19 | 통과. 31차 원자료 재판정 C5 위반 6건은 모두 D-40(가칭) (§40) |
| TC-QA-182 | 자동 | 2026-11-19 | 통과 (§41) |
| TC-QA-183 | 측정 | 2026-11-19 | C1~C6 통과, C7 정보. D-40·O-47 해소, 신규 없음, 2회 같음 (§41) |
| TC-QA-184 | 자동 | 2026-11-20 | 통과 (§42) |
| TC-QA-185 | 자동 | 2026-11-20 | 통과 (§42) |
| TC-QA-186 | 측정 | 2026-11-20 | C1~C6 통과, C7 정보. epoch 차 2.4e-7 s, epoch_changed 0, 2회 같음 (§42) |
| TC-QA-187 | 자동 | 2026-11-22 | 통과 (§43) |
| TC-QA-188 | 자동 | 2026-11-22 | 통과 (§43) |
| TC-QA-189 | 측정 | 2026-11-22 | C1~C6 통과, C7 정보. 보충 허용 키 없이 C4 통과, epoch 차 0 s, epoch_changed 0, 2회 같음 (§43) |
| TC-QA-190 | 통과(여유 2%) | 2026-11-23 | DEC-100 뒤 12회 중앙값 10.21배(1.96 ms), 낱회 6/12 10배 미만(E 코어 4). 조용한 10회 11.15배(1.79 ms), DEC-087 대비 +0.18 ms (§44) |
| TC-QA-191 | 측정 | 2026-11-23 | Logger 끔 11.70배(조용한 12.45배), P 고정 10.64배, Logger 비용 0.17~0.21 ms (§44) |
| TC-QA-192 | 측정 | 2026-11-22 | rx 구독과 맞는 put 4.4→30.8 µs(기체별 705개), `**`와 함께 맞지 않는 put 4.3→8.8 µs. Datalink CPU +9~14%p, Core 그대로 (§44.4) |
| TC-QA-193 | 통과 | 2026-11-23 | C1~C6 통과, C7 정보. C4 구독 103·발행 125키 허용 밖 0, O-48·O-49 없음 (§45.2) |
| TC-QA-194 | 통과 | 2026-11-23 | 5구성 모두 로그·헤더·FCS·궤적 동일, 2배속도 동일 (§45.3) |
| TC-QA-195 | 통과 | 2026-11-23 | 상실 10대 복구 직후 재보고 1회, RESUME 재개 80.08~80.10 → 85.08~85.10 s(+5.00 s), flocking EXECUTING (§45.4) |
| TC-QA-196 | 일부 감소 | 2026-11-23 | 상실 반복 uav-002 3→2회, uav-007 3→3회, 재개 +5.00 s. O-51 (§45.4) |
| TC-QA-197 | 통과 | 2026-11-23 | 승인 → 발사 → COMPLETED 5.98 s, 거부 REJECTED 발사 0, 응답 없음 15.04 s REJECTED 발사 0 (§45.5) |
| TC-QA-198 | 통과 | 2026-11-23 | uav-005 REJECTED(unsupported task strike) 2/2, uav-001 TaskStatus 순서 2/2 (§45.5) |
| TC-QA-199 | 통과 | 2026-11-23 | 회당 손실 2건(0.5 s, 접속 전), 접속 뒤·SUB 뒤 0 (§45.6) |
| TC-QA-200 | 측정 | 2026-11-24 | (나)가 P 고정 Logger 켬 +0.176 ms, 끔 +0.173 ms 느림. 1차 기본·P도 +0.16~0.19 ms. (가) 판정 구성 10.90배 (§46.2) |
| TC-QA-201 | 측정 | 2026-11-24 | Logger 비용 (가) 0.183 ms, (나) 0.178 ms (각 6쌍) (§46.2) |
| TC-QA-202 | 통과 | 2026-11-23 | uav-007 상실 1회, `recover_aborted` 69.08·97.10, 72.08 재개 → 72.10 재상실 없음. 재보고는 recovering 시점 그대로 (§46.3) |
| TC-QA-203 | 재현 안 됨 | 2026-11-23 | 3회 모두 MS 탐지 구간이 고장 창 밖에서 이어지고 건수가 버스와 같음 (§46.4) |
| TC-QA-204 | 재현 안 됨 | 2026-11-23 | 25회 모두 전 기체 첫 송신 프레임 0. Logger·Bridge·Gateway 없는 구성 (§46.5) |
| TC-QA-205 | 재현 | 2026-11-23 | overrun 87·90건(§28 7·28건), 누락 프레임 0 (§46.6) |
| TC-QA-206 | 측정 | 2026-11-23 | 위상 0 13.7 ms(Agent 밖 5.8, `report_activity` 5.3~5.9), 위상 4 5.5 ms(Agent 밖 3.7). O-52 신규 (§46.7) |
| TC-QA-207 | 측정 | 2026-11-24 | 새 버스가 P 고정 짝 중앙값 0.10 ms 빠름(합친 중앙값 켬 1.837 대 1.887 ms, 끔 1.629 대 1.744 ms). 판정 구성 10.95배 (§47.2) |
| TC-QA-208 | 측정 | 2026-11-24 | Logger 비용 새 버스 0.130~0.182 ms, 37차 버스 0.207~0.228 ms (§47.2) |
| TC-QA-209 | 통과 | 2026-11-24 | 위상 0 `report_activity` 5.06 → 0.94 ms, O-52 해소. 위상 4·위상 0 Agent 밖 그대로 (§47.3) |
| TC-QA-210 | 통과 | 2026-11-24 | 첫 실행 C3 실패(시각 기준 바뀜 0.515 s), 다시 돌린 3회 C1~C6 통과. O-53 신규 (§47.4) |
| TC-QA-211 | 통과 | 2026-11-24 | 5종 모두 3회 같음, 누락 0. 장벽 경고·대기 0줄 (§47.5) |
| TC-QA-212 | 재현 | 2026-11-24 | realtime 34회 중 1회 전 기체 첫 송신 프레임 7, 나머지와 lockstep 5회는 0 (§47.6) |
| TC-QA-213 | 통과 | 2026-11-24 | 도구 시험 94건 통과. 재판정 7회 중 첫 메시지 기준 3회 실패(그중 1회는 이전 판정 통과), 시나리오 기준 4회 통과 (§48.2) |
| TC-QA-214 | 통과 | 2026-11-24 | 도구 시험 100건 통과(새 6건). 봉투 부정 입력 4종 버스로 나감 0 (§49.2) |
| TC-QA-215 | 통과 | 2026-11-24 | 9회 모두 C1~C6 통과, 받은 봉투 9,313건 재검증 실패 0, 시각 기준 시나리오 9/9. O-53 해소 (§49.3) |
| TC-QA-216 | 통과 | 2026-11-24 | 3회 모두 C1~C6 통과, 조회로 시나리오 받음 3/3. O-54 신규 (§49.4) |
| TC-QA-217 | 통과 | 2026-11-24 | C1~C6 통과, 선언 21흐름 모두 교환 (§49.5) |
| TC-QA-218 | 통과 | 2026-11-24 | 모든 실행에서 PROCESSING → COMPLETED(13건) (§49.3) |
| TC-QA-219 | 통과 | 2026-11-24 | 5종 모두 3회 같음. 장벽 경고·대기 0줄 (§49.6) |
| TC-QA-220 | 측정 | 2026-11-24 | 10.57배(1.892 ms), 짝 11.39배, Logger 비용 0.154 ms. r4·r5 배경 부하(tailscaled), 부하 전 4회 10.94배 (§49.7) |
| TC-QA-221 | 측정 | 2026-12-04 | 0.25.0 100대 `flocking` 실스택 `peer_broadcast_hz` 5/2/1 Hz → 0.32/0.65/1.19×, `outside_agent` 60~73% (§50.1) |
| TC-QA-222 | 측정 | 2026-12-04 | 0.25.0 100대 `waypoint` P1 회귀(`d3_w` 10.54×) 및 위상 0 `outside_agent` 9.02 ms(O-44)·위상 4 3.25 ms(O-43) (§50.2) |
| TC-QA-223 | 통과 | 2026-12-04 | `O-30` 경량 realtime 5/5·lockstep 2/2 모두 `first_tx_frame=0` (§50.3) |
| TC-QA-224 | 통과 | 2026-12-04 | `O-31` 0.25.0 Gateway lockstep(3,500프레임) `overruns=1`, `gap_frames=0`, C1~C6 전 항목 통과 (§50.3) |
| TC-QA-225 | 통과 | 2026-12-06 | `msvc-release` 실스택(`swarm_core`+`swarm_datalink`+`swarm_agent`): AAM·AGM·FPV 3종 발사·궤적·격파(`air-001`·`tgt-001`·`tgt-002`), AAM 고도 매칭, `StoreLoadout` 2→1, `StrikeActivity` LAUNCHED(TTI)·IMPACT, `aim_point` 타격, `require_approval` 승인/거부 왕복 통과 |
| TC-QA-226 | 통과 | 2026-12-06 | `msvc-release` 실스택 lockstep(`weapon_engage_demo.json`, 2,500프레임) 동일 시드 2회 반복 발사·탄착·파괴 프레임·`StoreLoadout`·최종 엔티티 상태 완전 일치 |
| TC-QA-227 | 통과 | 2026-12-06 | `msvc-release` 실스택(`swarm_core`+`swarm_datalink`+`swarm_agent`, 계약 0.27.0): 모기 발사 독립 FPV(`fpv_terminal`) 발사 전 미노출·발사 후 재밍 구역(`DROP_REASON_JAMMED`) 자율 돌입 격파(`tgt-001`), C2 비행 중 표적 재지정(`tgt-001`→`tgt-002`) 및 `cancel=True` 돌입 중단·배회 전환 통과 |
| TC-QA-228 | 통과 | 2026-12-06 | `msvc-release` 실스택 lockstep 동일 시드 2회 반복 발사·탄착·파괴 프레임·최종 `StoreLoadout`·최종 엔티티 생존 상태 완전 일치; 표준 적합성 C1~C6 전 항목 통과(미분류 실패 0) |
| TC-QA-229 | 통과 | 2026-12-07 | `msvc-release` 실스택: `dof6_swarm_strike_demo.json` 2,200프레임 NaN 0·`acc_nonzero=17,612`·AGM/AAM 격파(`air-001`·`tgt-001`)·lockstep 완전 결정성; 다기체 6-DoF lockstep `N=10` **8.34×RT**(2.40 ms/frame, Core 29.8% / Agent 64.9%), `N=20` **2.75×RT**(7.26 ms/frame, Core 14.2% / Agent 85.2%) |
| TC-QA-230 | 통과 | 2026-12-14 | `msvc-release` 실스택(§51.1): 100대 `waypoint` **10.56×RT**, `phase0 outside_agent` **9.02→0.786 ms**(−91.3%, 비경계 대비 0.97×), `phase4 outside_agent` **3.25→0.475 ms**(−85.4%, 비경계 대비 0.59×), `flocking 1 Hz` **1.05×RT** — **`O-43`·`O-44` 완전 해소** |
| TC-QA-231 | 통과 | 2026-12-14 | `msvc-release` 실스택(§51.2): Aerosonde 6-DoF 다중 Agent 분할 `N=20` `K=1→2→4` **4.74→6.12→14.77×RT**(3.11배, 10× 목표 초과 달성), `N=40 K=4` **5.63×RT**, `N=50 K=4` **3.66×RT**, `K=1==2==4` lockstep 완전 결정성; 표준 적합성 Run #19(`68460e7`) C1 `구현·시험됨 29 / 부분 0`·C1~C6 전 항목 통과 |
| TC-QA-232 | 통과 | 2026-12-15 | `msvc-release` 실스택(§52.1): S1 `55,000`프레임, `leader_updates=4`, `IMP-AGT-079` 센서 `on=2/off=2`, `dets=77,432(tgt-003=0)`, GCS/동료 `TrackShare` `tgt-001`·`tgt-002` 수신 |
| TC-QA-233 | 통과 | 2026-12-15 | `msvc-release` 실스택(§52.1): S2 `36,000`프레임, 재머 기동 `116.9 s`/취소 `320.1 s`, `uav-005` 수신 전달 `233`/자체 재밍 손실 `0`(`DEC-107`), `grp-2` `JAMMED` 손실 `13,767`건 |
| TC-QA-234 | 통과 | 2026-12-15 | `msvc-release` 실스택+`agra_lacal`+`swarm_gateway`(§52.1): S3 `17,500`프레임(`--rate 8.0`), `ext_MA_ApprovalRequest=3`/`Status=3`(XSD 실패 0), `tgt-001` `163.26 s`·`tgt-003` `261.52 s` 격파, 잔량 `2→1`, `tgt-002` `no_strike` 거부·생존 |
| TC-QA-235 | 통과 | 2026-12-15 | `msvc-release` 실스택(§52.1): S4 `6,500`프레임, `uav-002` 상실 `14.4 s`/복구 `60.4 s`(10 s 히스테리시스 재차단 내성), `uav-001` `tx` 알림 `3`건, `uav-003(CONTINUE)` 차단 중 전진 `876.7 m` |
| TC-QA-236 | 통과 | 2026-12-15 | `msvc-release` 실스택(§52.1): S5 `6,000`프레임, `KILL(uav-001)` 후 Raft `uav-002(term=3)` 자동 선출(`vote_reqs=4`, `vote_resps=12`, `leader_notifs=1`), GCS 재구성 후 4기 전진 `1,862.8~1,945.5 m` |
| TC-QA-237 | 통과 | 2026-12-15 | `msvc-release` 실스택(§52.1): S6 12대 3편대 `45,000`프레임, Lawnmower 완료 `3/3`, 6표적 탐지·`TrackShare` `95,614`건, `GroupAssignment` 동적 편입(`uav-004`), `grp-b` 추적·RTB 완료 |
| TC-QA-238 | 통과 | 2026-12-15 | `msvc-release` 실스택(§52.1): Red MA `35,000`프레임, 진영 C2 격리(`gcs-01`/`gcs-red-01`), `red-004` 재머 기동 `1`건, 청군 적기 4기 탐지 `61,032`건·`TrackShare` 공유 |
| TC-QA-239 | 통과 | 2026-12-15 | `msvc-release` 실스택(§52.1): Multi-GCS `25,000`프레임, 독립 통제(`gcs-01`/`gcs-02`), `gcs-02` 승인(`1`)·`tgt-002` 격파 `177.9 s`, 교차 P2P 공유(`w→e=2,096`, `e→w=1,452`, `w→gcs2=521`, `e→gcs1=365`) |
| TC-QA-240 | 통과 | 2026-12-25 | Windows(`msvc-release`) ↔ WSL2 Ubuntu-24.04(`linux-release` CTest `99/99` 통과, `eth0 172.19.148.254`): 시나리오 A(`last_frame=550`, `nav=22`, C2 `[1,3,4]`, late-join GW `DEC-109`+`O-54` 복구 `1`, WS `TruthFrame` 5건) 및 시나리오 B(`frames=400`, `wall=10.29~10.38 s`, `nav=16`, C2 `[1,3,4]`, `uav-001` 북진 `37.50000->37.50138`) 2/2 연속 통과 |
| TC-QA-241 | 통과 | 2026-12-25 | `msvc-release` AC 전원 단독 실측(`K=6` 샤딩): `N=100` **4.12×RT**(4.85 ms/frame), `N=200` **1.98×RT**(10.08 ms/frame), `N=300` **1.09×RT**(18.31 ms/frame, ≥ 1.0×RT 기준 달성, NaN 0, 전원 생존) |
| TC-QA-242 | 통과 | 2026-12-25 | Ubuntu 26.04 LTS(`cyclonedds 0.10.5`, `SWARM_BUS_WITH_DDS=ON`) Phase 2 `--l1-bus dds` 실스택 3종: (1) lockstep 비트 결정성 100% 일치(`final_frame=150`, `truth_bytes_equal=True (1127 B)`, `l1_keys=41`, `tx=72`, `rx=103`), (2) Gateway+LA-CAL 풀스택 DDS L1 왕복(`MA_TaskStatus(matched)=2`, `MA_PositionReport=10`, 공개 6.0a XSD 통과), (3) `DEC-142` 4-A 성능 수용 기준 초과 달성(100기 3-DoF `K=4` **9.99×RT**/2.00 ms ≥ 5×RT, 50기 6-DoF `K=4` **6.84×RT**/2.92 ms ≥ 1×RT, 전원 생존, NaN 0; 2회 연속 통과) |
| TC-QA-243 | 통과 | 2026-12-26 | `qa/test_dds_cross_os.py` (`msvc-release-dds` `ctest` 101/101 ↔ WSL2 `Ubuntu-26.04`, `--l1-bus dds --dds-reliable-all`): 시나리오 A(Win Core+DL ↔ WSL2 Agent+GW+LA-CAL, 1,500프레임 `NaN=0`, 외부 C2 왕복 `xsd_validated=4`) 및 시나리오 B(WSL2 Core+DL ↔ Win Agent, 400프레임 `dds_move_states=[1,3,4]`) 2/2 PASS (`IMP-API-033`, `DEC-142`) |
| TC-QA-244 | 통과 | 2026-12-25 | `qa/test_swarm_algs_e2e.py` (`msvc-release`, 7/7 PASS, `46.67 s`): `cbba_strike` 4/4 분담·격파(중복 0), `hybrid_flocking` ORCA/APF/CBF 충돌 0·정렬도 `>0.998`, `acs_flocking` 6-DoF Aerosonde orbit/racetrack 충돌 0, `swarm_cbba_hybrid_demo.json` 2회 lockstep 바이트 100% 일치, C4 MA 경계 위반 0 (`IMP-AGT-084~087`) |
| TC-QA-245a | 통과 | 2026-12-29 | `qa/test_p4_distributed.py`: 분산 런처 `scripts/run_distributed.py`(`plan`/`doctor`/`up`), `scenario/cluster_4node.example.json`, `docker-compose.yml` `distributed-4node` 프로필 정적·기능 검증 (`DEC-143`) |
| TC-QA-245 | 통과 (단일 호스트 Release 1.74×RT · Docker 4컨테이너 1.71×RT) | 2026-12-30 | ① 단일 호스트 `qa/test_p4_scale.py`(`msvc-release`, `ctest` 104/104): 300기 3-DoF `lockstep` `--outcome-mode auto` **`1.74×RT`**(`11.48 ms/frame`, `p95 = 18.39 ms`, 300/300 생존, `NaN=0`, Raw `link/outcome/**=0`, `link/stats/aggregate=3`, 결정성 `0.00e+00 deg`). ② Docker 4컨테이너 `qa/test_p4_docker4node.py`(`swarmflsim:ubuntu26.04` Linux `ctest` 104/104 5.71 s, `distributed-4node` 4컨테이너·Agent 6프로세스): **`1.71×RT`**(`11.67 ms/frame`, `p95 = 15.91 ms`, `≥ 1.0×RT` 달성, 300/300 생존, `NaN=0`, Raw `link/outcome/**=0`, `link/stats/aggregate=3`, `tx=2,400`, `deliv=3,257`). 한계: 실물 4대 PC 멀티호스트 분산 300기 실측 미수행 |
| TC-QA-246 | 통과 (단일 호스트 Release · Docker 4컨테이너) | 2026-12-30 | ① 단일 호스트 `qa/test_p4_scale.py`(`msvc-release`): `welcome.protocol=2`, `FLAG_AGGREGATED=2/2`, `DROPPED_BEFORE=0`. ② Docker 4컨테이너 `qa/test_p4_docker4node.py`(`dist-node2` Datalink `--outcome-mode auto` + Bridge v2): `welcome.protocol=2`, `FLAG_AGGREGATED=3/3`, `DROPPED_BEFORE=0`, 무드롭 집계 수신 확인 (`IMP-LNK-035`, `IMP-BRG-003`, `DEC-143`) |
| TC-QA-247 | 통과 | 2026-12-29 | `qa/test_wvr_bfm_e2e.py` (`scenario/examples/wvr_f16_bfm_demo.json`, `7.55 s`): 1:1 5-DoF F-16 기총 WVR 실스택 E2E — `dof5_f16` FA(`IMP-AGT-090`/`TC-AGT-199`), `bfm_rule` MA(`IMP-AGT-091`/`TC-AGT-200`), `bfm_rl` MA(`IMP-AGT-092`/`TC-AGT-201`, `sac`/`trpo`/`ppo` 44 KB `.npz` 순수 NumPy 추론) 통합 검증. 302프레임 완주·`NaN=0`·Hard Deck 준수·lockstep 100% 결정성·C4 경계 적합성 142/142 위반 0 (`DEC-144`) |
| TC-QA-248 | 통과 | 2026-12-30 | `qa/test_wvr_multi_e2e.py`: 2:2 MAPPO(`mappo_2v2`/`mappo_4v4` L1 전용 순수 NumPy 추론, `IMP-AGT-093`/`TC-AGT-202`) 실스택 E2E (`msvc-release` Zenoh `ctest` 105/105): 252프레임 완주·`NaN=0`·lockstep 100% 결정성 (`DEC-144`, `docs/40_reports/72_multi_wvr_marl_report.md`) |
| TC-QA-249 | 통과 | 2026-12-30 | `qa/test_wvr_multi_e2e.py`: 2:2 다기종(F-16+F/A-18 vs F-15+F/A-18) 실스택 E2E — 5-DoF 다기종 프리셋(`IMP-DYN-015`/`TC-DYN-023`), `scenario` 다기종 검증(`IMP-SCN-019`/`TC-SCN-026`), `dof5_f16` FA 다기종 정합(`IMP-AGT-094`/`TC-AGT-203`) 통합 검증. 252프레임 완주·`NaN=0`·lockstep 100% 결정성 (`DEC-144`, `docs/40_reports/73_hetero_wvr_report.md`) |
| TC-QA-250 | 통과 (Mock PX4 SIH 다기체 실스택) | 2026-12-31 | `qa/test_p8_sitl_swarm.py` (`DEC-145`, 계약 `0.31.0`, `IMP-API-037`/`TC-API-021`, `IMP-CORE-041`/`TC-SITL-001`, `IMP-SCN-020`/`TC-SCN-027`, `IMP-AGT-095`/`TC-SITL-002~005`): Mock PX4 SIH MAVLink v2 UDP 다기체 실스택 검증 — ① 4기 V-대형 수렴(`229.3 → 23.4 m`), ② SITL 2기 + 내장 `dof3` 4기 6기 혼재, ③ 리더 `KILL` 후 `2.30 s` Raft 자동 재선출·3기 재형성(`79.7 m`), ④ 링크 상실 시 MA `LostLinkGuard`→`MAV_CMD_DO_ORBIT` Loiter 전환 및 복구. 한계(`DEC-093`): 실물 외부 PX4 컨테이너는 `docker-compose.yml --profile sitl` 선택 실행 |
| TC-QA-251 | 통과 (실 `aam_bvr` 2:2 BVR 실스택) | 2026-12-31 | `qa/test_weapon_doctrine_e2e.py` (`IMP-PAY-015`/`TC-PAY-025`, `IMP-AGT-096`/`TC-AGT-204`, `DEC-013`, `DEC-119`, `docs/30_research/74_weapon_engagement_doctrine_research.md`): `bvr_aam_doctrine` 6상태 FSM(Target Sorting·DLZ/NEZ·±60° Crank·MAR Notch/Drag·WVR 핸드오버) + 실 `aam_bvr` 프로파일(`50 km` 공개 일반값) 2:2 lockstep 실스택 검증 — 1,201프레임·`NaN=0`·`impacts=2`·**F-Pole `23,705.1 m / 23,697.2 m`**·`p2p_rx=480`·Hard Deck 준수·동일 시드 2회 결정성 100%·C4 경계 위반 `0`건. 몬테카를로 N=1,000회(`monte_carlo_bvr_fpv.json`): 생존률 `75.85%`, F-Pole `23,535.3 ± 3,974.6 m`, 전반/후반 격추률 차 `0.80%p` |
| TC-QA-252 | 통과 (모기+FPV 군집 포화 실스택) | 2026-12-31 | `qa/test_weapon_doctrine_e2e.py` (`IMP-AGT-097`/`TC-AGT-205`, `DEC-013`, `DEC-075`, `DEC-138`, `IMP-LNK-036`, `docs/30_research/74_weapon_engagement_doctrine_research.md`): `fpv_swarm_doctrine` 4역할(Hunter·Stand-off 모기 2·투하 Killer FPV·Decoy) + `--multihop-max-hops 2` 실스택 검증 — 5,401프레임·`NaN=0`·모기 2기 전원 생존·멀티홉 P2P `6,267`건·**동시 탄착 분산 `0.06 s`**(`< 1.5 s`)·C4 경계 위반 `0`건. 몬테카를로 N=1,000회(`monte_carlo_bvr_fpv.json`): $\Delta t_{\text{TOT}} = 0.290 \pm 0.141\ \mathrm{s}$, `< 1.5 s` 달성률 `100.0%`, 모기 생존 `100.0%`, ROE 안전 차단 `100.0%` |
| TC-PAY-026 | 통과 (`ctest` 111/111) | 2027-01-01 | `payload/tests/test_payload.cpp` (`IMP-PAY-016`): `agm_standoff` (`25 km`, `min=2 km`, 순항 ~240 m/s, `lethal_radius=25 m`) 내장 로드·`MA_WEZ` 단조성·사거리 초과 거부·표적 파괴 검증 |
| TC-AGT-206 | 통과 | 2027-01-01 | `algorithms/tests/test_sead_package_doctrine.py` (`IMP-AGT-098`): `sead_package_doctrine` 3역할(`ea_jammer`/`sead_shooter`/`isr_bda`) 재밍 창·스탠드오프 발사·`BREAKAWAY`·`AUTO_RETARGET` 검증 |
| TC-AGT-207 | 통과 | 2027-01-01 | `algorithms/tests/test_cbf_rta.py` (`IMP-AGT-099`): `L1CbfSafetyFilter` 3대 CBF(Hard Deck·실속·MAC 분리) 및 `bfm_rule`/`bfm_rl` 기본 통합·C4 L1 경계 위반 `0`건 검증 |
| TC-QA-253 | 통과 (SEAD/DEAD 3역할 실스택) | 2027-01-01 | `qa/test_sead_package_e2e.py` (`IMP-PAY-016`/`TC-PAY-026`, `IMP-AGT-098`/`TC-AGT-206`): EA 선행 재밍(`t=0.0 s`) → 스탠드오프 발사(`13,907.8 m`, 최소 이격 `13,534.1 m > 10 km` SAM WEZ) → `sam-1` 파괴(`t=29.49 s`), 아군 3기 전원 생존, `NaN=0`, 2회 결정성 100%, C4 경계 위반 `0`건 |
| TC-QA-254 | 통과 (4:4 BVR 40 km → WVR 실스택) | 2027-01-01 | `qa/test_bvr4v4_wvr_e2e.py` (`scenario/examples/bvr_to_wvr_4v4.json`, `IMP-PAY-015`, `IMP-AGT-096`): 초기 `40 km` 조우 → P2P 표적 분배 → BVR `aam_bvr` 발사·Crank/F-Pole → `WVR_MERGE`(`bfm_rule`+`gun_20mm`) 자동 핸드오버·근접 병합(`< 10 km`), `NaN=0`, Hard Deck 준수, 동일 시드 2회 결정성 100% (`113.93 s`) |
| TC-API-022 | 통과 (`206 passed`) | 2027-01-01 | `api/python/tests/test_contract_epoch.py` (`IMP-API-038`, `DEC-146`): 계약 `0.32.0` 및 `DYNAMICS_KIND_DOF6_FIGHTER = 8` 직렬화 검증 |
| TC-DYN-024 | 통과 (`ctest` 114/114) | 2027-01-01 | `dynamics/tests/test_dynamics.cpp` (`IMP-DYN-016`, `DEC-146`): 3기종(`f16`/`fa18`/`f15`) 트림 잔차 `8.69e-10 / 8.61e-10 / 1.03e-09`, `q_err=1.11e-16` |
| TC-DYN-025 | 통과 (`ctest` 114/114) | 2027-01-01 | `dynamics/tests/test_dynamics.cpp` (`IMP-DYN-017`, `DEC-146`): F-16 HSA(`alt=3,449.5 m`, `va=259.7 m/s`, `hdg=48.8°`), F-16 AOA 보호(`19.0°`), F/A-18 고AOA(`39.4°`), F-15 고상승(`281.2 > 266.8 m/s`) |
| TC-DYN-026 | 통과 (`ctest` 114/114) | 2027-01-01 | `dynamics/tests/test_dynamics.cpp` (`IMP-DYN-016~017`, `DEC-146`): 팩토리·`map_control` 3모드·360° 수직 루프(`max_climb_sin=1.0000`, `min_vn=-68.3 m/s`, `max_q_err=2.22e-16`, `NaN=0`) |
| TC-QA-255 | 통과 (6-DoF 전투기 1:1 실스택) | 2027-01-01 | `qa/test_dof6_fighter_e2e.py` (`scenario/examples/dof6_fighter_wvr_1v1.json`, `DEC-146`, `IMP-DYN-016~017`): `f16` vs `fa18` 600프레임 Lockstep 완주(`29.40 s`), `NaN=0`, `max_q_err < 1e-4`, Hard Deck 준수, 2회 결정성 100% |

## 프로세스 결정

| DEC | 적용 범위 |
|---|---|
| DEC-015 | 전체 개발 프로세스: WBS 작업 패키지별 병렬 세션, WP0 계약 우선 |
| DEC-021 | 저장소 구조: 모노레포, WP별 디렉터리, worktree 병렬 작업 |
| DEC-022 | 빌드 환경: MSVC+vcpkg, MSYS2 GCC, Linux/WSL2 GCC 프리셋 병행 (IMP-API-001, IMP-DYN-010, TC-DYN-016) |
| DEC-114 | 외부 시험 도구: A-GRA 시험 하네스는 저장소 밖 로컬 설치로만 쓰고, QA 하네스 단계는 설치가 있을 때만 실행 (`docs/10_architecture/48_agra_test_harness.md`) |

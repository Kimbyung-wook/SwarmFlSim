# SwarmFlSim 릴리스 노트 (`0.25.0 → 0.27.0`) 및 브랜치 통합 준비서

- **기준 브랜치**: `wp0-contracts` (계약 버전 `0.27.0`, 기준일 2026-12-15, 기준 커밋 `edb8765` + 본 마감 커밋)
- **대상 범위**: 계약 `0.25.0` 동결(`8859b58`) 이후 `0.26.0`·`0.27.0`까지의 전체 기능·표준·성능·UI·운용 시나리오 E2E·문서 변경 및 `main` 통합 전 최종 게이트 검증 요약
- **관련 기준 문서**: [02_registry.md](../00_core/02_registry.md) (`DEC-126`, `DEC-133`~`DEC-140`), [03_traceability.md](../00_core/03_traceability.md), [10_contracts.md](../00_core/10_contracts.md), [45_standards_report.md](../10_architecture/45_standards_report.md), [55_open_arsenal_guide.md](../10_architecture/55_open_arsenal_guide.md)

---

## 1. WP0 계약 변경 요약 (`0.25.0 → 0.26.0 → 0.27.0`)

| 버전 | 주요 결정 | 스키마·API 변경 (하위 호환성) | 관련 ID |
|---|---|---|---|
| **`0.25.0`** | `DEC-115`~`DEC-132` | Raft 리더 선출(`RaftVoteRequest`/`Response`/`AppendEntries`), `GroupAssignment` STD 승격·`GroupAssignmentStatus`, `SystemNotification`, `WeaponEngagementZone`(`MA_WEZ`), `StrikeActivity.time_to_impact_s`, `gateway/` 루트 `uv` 워크스페이스 통합 | `IMP-API-027`, `TC-API-011` |
| **`0.26.0`** | `DEC-133`~`DEC-137` | `entity.proto` `KinematicState.acceleration_ned_mps2 = 5` 및 C++ `KinematicSample::acc_ned_mps2[3]` 추가(미설정 시 기존 $\Delta\mathbf{v}/\Delta t$ 폴백 유지). 1 Hz `SystemStatus`·`GcsHeartbeat` 50프레임 분산 발행 기준 확정(`DEC-136`). `5-DoF` 보류/제외 및 `2/3/6-DoF` 체계 완결(`DEC-137`) | `IMP-API-028`, `TC-API-013` |
| **`0.27.0`** | `DEC-138`, `DEC-139` | `PayloadSpec`에 `deployed_autonomy`·`deployed_link_profile`·`deployed_dynamics`·`deployed_airframe`·`deployed_payloads` 추가, `EntitySpec`에 `stowed`·`carrier_entity`·`carrier_payload_id` 추가(`deployed_autonomy` 미설정 시 기존 fire-and-forget 100% 하위 호환). 발사 시 초기 임무 `onboard/<fpv>/MissionPlan` 규칙 및 외부 C2 UCI 3단 작업 흐름(`MA_Task`/`MA_TaskPlan` → `MA_TaskCommand` → `MA_TaskStatus`, `CR-GW-007` 해소) 확정 | `IMP-API-029`, `TC-API-014` |

---

## 2. 주요 신규 기능 및 고도화

### 2.1 6-DoF Aerosonde 강체 동역학 · 이중 GNC · 다기체 성능 (`DEC-126`, `DEC-133`~`DEC-137`)
- **6-DoF 강체 동역학 및 대기 정합**: C++20 `Dof6Model`(Aerosonde 6-DoF + 구동기/엔진 지연)과 Python 제어기 양쪽에 공통 ISA 대기밀도 $\rho(h)$ 정합 적용(`IMP-DYN-011`~`013`, `TC-DYN-018`~`021`).
- **이중 유도·제어법칙 & 방식 B 게인 스케줄링**: `dof6_pid`(Cascade PID) 및 `dof6_3loop`(Three-Loop Topology, L1/PN/PNG, 뱅크/플랫 선회) 모두 anti-windup·bumpless transfer·방식 B($\bar q$ 1D 7-knot 보간 + $1/V_a$ 해석식 + LPF $\tau=0.3\ \mathrm{s}$) 게인 스케줄링을 지원하며, `acceleration_ned_mps2`를 직접 소비해 수치 차분 잡음을 제거(`IMP-AGT-073`~`074`, `IMP-CORE-034`, `TC-AGT-178`~`182`, `TC-CORE-050`~`051`).
- **6-DoF 군집·무장 통합 시연 및 다기체 lockstep 성능 실측**: `scenario/examples/dof6_swarm_strike_demo.json`(`IMP-SCN-017`, `TC-SCN-024`) 및 `qa/test_dof6_swarm_perf.py`(`TC-QA-229`) 추가. `msvc-release` 50 Hz lockstep 실측:
  - 4기 군집·무장 E2E(2,200프레임): NaN 0, `acceleration_ned_mps2` 비영 17,612건, AGM/AAM 격파(`tgt-001`·`air-001`), lockstep 완전 결정성.
  - 다기체 6-DoF 최대 배속(`dof6_pid`/`dof6_3loop` 50:50 혼합): **`N=10` 8.34×RT (2.40 ms/frame, Core 29.8% / Agent 64.9%)**, **`N=20` 2.75×RT (7.26 ms/frame, Core 14.2% / Agent 85.2%)**.
- **1 Hz 상태 50프레임 분산(`DEC-136`) 및 42차 QA 실측(`7b5b175`)**: Core `SystemStatus`·Datalink `GcsHeartbeat`를 50프레임으로 분산 발행해 1 Hz 스파이크(`O-43`·`O-44`) 해소를 실측 확인하고, 6-DoF 다중 Agent 분할 배속 계측을 완료(`IMP-CORE-035`, `IMP-LNK-032`, `TC-CORE-052`, `TC-LNK-040`, `TC-QA-230`~`231`).

### 2.2 무장 교전(Phase 1) 및 모기 발사 독립 FPV 에이전트(Phase 2) (`DEC-138`)
- **Phase 1 물리·전술·UI 통합**:
  - WP8 `payload/`: WEZ 유도 사거리 락온 상한 정합(`r_max_guid_0 <= lock_cap`) 및 대류권 ISA 항력 반영(`IMP-PAY-012`, `TC-PAY-022`).
  - WP3 `algorithms/`: `PayloadTasker` 3D 경사거리·`seeker_el_deg` WEZ 판정, 일시 거부(`lock_failed`/`out_of_range`/`out_of_fov`) 재접근·재발사, 공중 표적 고도 매칭, 표적별 자동 무장 선택(`IMP-AGT-075`, `TC-AGT-183`).
  - WP5 `ui/`: 공중/지상 표적 우클릭 타격 메뉴·잔량 표시, 비행 중 미사일 선택·1인칭 시점, TTI 라벨, WEZ 부채꼴 오버레이 토글(`IMP-UI-097`~`098`, `TC-UI-089`~`091`).
  - WP7/WP10: `scenario/examples/weapon_engage_demo.json`(`IMP-SCN-015`, `TC-SCN-022`) 및 `qa/test_weapon_e2e.py`(`TC-QA-225`~`226`, AAM/AGM/FPV 3종 격파·조준점·승인 왕복·결정성).
- **Phase 2 모기 발사 독립 FPV 예약 슬롯 패턴 (`DEC-138`)**:
  - WP7: `deployed_autonomy` 지정 FPV 수량만큼 `wpn-<carrier>-01..NN`(`stowed=true`) 예약 슬롯을 결정론적으로 구체화(`IMP-SCN-016`, `TC-SCN-023`).
  - WP1/WP4/WP8: 발사 전 휴면(`stowed`) 격리 → 발사 시 모기 상태 상속 활성화(`SpawnEvent`·`LaunchEvent`·`onboard/<fpv>/MissionPlan`) 및 외부 FPV 탄두 근접 기폭(`IMP-PAY-013`, `IMP-CORE-036`, `IMP-LNK-033`, `TC-PAY-023`, `TC-CORE-053`, `TC-LNK-041`).
  - WP3: `AgentRuntime` 휴면/지연 기동(`IMP-AGT-076`, `TC-AGT-184`) 및 L1 포트 전용 `fpv_terminal` MA(`IMP-AGT-077`, `TC-AGT-185`) — 자체 탐지 > P2P `TrackShare` > `aim_point` 우선순위 종말 돌입, 재밍 구역 `continue` 자율 돌입, 비행 중 C2 재지정·취소 배회 전환.
  - WP10: `qa/test_phase2_fpv_e2e.py`(`TC-QA-227`~`228`, 재밍 자율 돌입·재지정·취소·lockstep 결정성).

### 2.3 협동 군집 분산 경매 MA (`coop_strike`)
- `algorithms/src/swarm_algorithms/coop_strike.py`(`IMP-AGT-078`, `TC-AGT-186`): L1 포트 전용·결정론적 다기체 역할 자동 식별(정찰 `TrackShare` · SEAD `jammer` · 무장기 분산 경매 `assign_targets_auction`), 중복 발사 방지 1:1 매칭, `no_strike` 회피 및 `require_approval` 준수.

### 2.4 A-GRA Gateway UCI 3단 작업 흐름 · 오류 보고 & 표준 적합성 (`DEC-139`, `DEC-140`, `CR-GW-006`~`008`)
- **외부 C2 `MA_Task`·`MA_TaskPlan` 지원 (`IMP-GW-047`~`050`, `TC-GW-082`~`085`, `ba81aa1`, `2f1858d`)**: 공개 A-GRA 6.0a XSD 검증 후 `MA_Task`(Strike · PO Search/Track · EA Jam `Ellipse`/`Polygon`)와 `MA_TaskPlan`을 내부 캐시하고, `MA_TaskCommand` 및 `MA_MissionPlan(SubPlans.TaskPlanID)` 수신 시 내부 `TaskCommand`/`MissionPlan`으로 전개하여 `CR-GW-007` 완전 해소(`CR-GW-006`~`008` 및 `DEC-014` 최종 마감, `2eed1d1`).
- **외부 오류 보고 `MA_CommErrorReport` 도입 (`DEC-140`, `IMP-GW-051`, `TC-GW-086`, `OPN-086` 해소, `f255301`)**: 외부 C2 메시지 검증·변환 실패를 표준 `MA_CommErrorReport`로 통지하고 `third_party/agra_lacal` 서브모듈을 `3cdf7d3`까지 최신화(`9f8736b`).
- **Raft P2P 브로드캐스트 정합 및 표준 적합성 자동 점검 확장 ([45_standards_report.md](../10_architecture/45_standards_report.md), Run #19 `68460e7` + 최종 Gate 2 실기동)**:
  - Raft P2P 브로드캐스트 정합과 C1 실기동 6종 확장으로 **C1 `구현·시험됨 29 / 부분 0`** 달성.
  - 최종 통합 게이트 실기동(`qa/gw_ext_client.py` Windows 파일 경합 보강 후 `v027_release_gate2`): **C1~C6 통과 / C7 정보**, **미분류 실패 0건** (`164s`; C2 수신 `9,414`건 XSD 실패 0·부정 14종 차단, C3 `2,030`쌍 `0 rad`, C4/C5/C6 위반·불일치 0).
- **제2회 MOSA 표준 감사(`standards-audit`)**: A-GRA 경계·UCI XSD 적합성·OMS/LA-CAL 계약·AMS-GRA 적용성·문서/추적성 5개 축 전수 **양호**, 비공개 **Distribution D 문서 내용 유출 0건** 확인.

### 2.5 WP5 UI 고도화 · 43차 운용 시나리오 풀스택 E2E · 문서 동기화
- **WP5 UI 공통화 및 GUI 시나리오 편집기 (`db6f1c7`, `e71a401`)**: `ui/src/shared/` 공용 유틸(`format`, `bridgeUrl`, `entityLabels`) 추출·통합(`IMP-UI-099`, `TC-UI-092`, `OPN-032` 해소) 및 SwarmFlSim `0.27.0` 시나리오 JSON과 100% 호환되는 GUI 시나리오 편집기(`IMP-UI-100`, `TC-UI-093`~`094`, `REQ-CFG-001`) 구현.
- **43차 QA 운용 시나리오 8종 풀스택 E2E 완주 (`165d6a4`, `edb8765`)**: `ReconAction` 정찰 센서 자동 지향(`IMP-AGT-079`, `TC-AGT-187`) 보완, 운용 시나리오 JSON 7종 보정 및 S1~S6·Red MA·Multi GCS 8종 풀스택 E2E 완주 검증(`TC-QA-232`~`239`, S1 `100%` / 전체 `45.5/46 = 99%`).
- **문서 · 설계서 · 아키텍처 시각화 동기화**:
  - `OpenArsenal` 최신 표준(UCI 2.6·WOSA 3.8·A-GRA 6.0a·OMS 2.5) 국문 규칙 카드·PageIndex([55_open_arsenal_guide.md](../10_architecture/55_open_arsenal_guide.md), `f8a93fb`) 작성.
  - 6-DoF GNC 설계 명세 국문([53_dof6_gnc_design.md](../10_architecture/53_dof6_gnc_design.md))·영문([en/53_dof6_gnc_design.md](../20_manuals/en/53_dof6_gnc_design.md)) 편입(`DEC-135`), 계약 `0.26.0`~`0.27.0` 국문([40_overview.md](../10_architecture/40_overview.md), `docs/41_dev/`, `docs/42_user/`)·영문(`docs/en/`) 매뉴얼 전면 현행화, [README.md](../../README.md) 초보자 길잡이 개정 및 항공 도메인 GRA 표준 아키텍처 SVG([architecture-aviation-overview.svg](../img/architecture-aviation-overview.svg)) 추가.

---

## 3. 검증 요약표 (2026-12-15 최종 통합 게이트)

| 검증 계층 | 명령 / 범위 | 결과 | 소요 / 비고 |
|---|---|---|---|
| **C++20 (`msvc-release`)** | `ctest --preset msvc-release --output-on-failure` | **99 / 99 통과** | `22.41s` · `api`·`bus`·`dynamics`·`payload`·`core`·`datalink`·`logger`·`bridge` |
| **Python 코어 패키지** | `uv run --no-sync pytest api/python/tests algorithms/tests agent/tests scenario/tests qa/test_ops_scenarios.py -v` | **508 / 508 통과** | `416.15s` · `TC-API-014`, `TC-AGT-183~187`, `TC-SCN-022~024` 포함 |
| **Gateway & 적합성 단위** | `pytest gateway/tests qa/conformance/tests` | **375 passed / 1 skipped** | `50.73s` · `gateway/tests` 237 passed·1 skipped(`test_process_without_zenoh_fails`), `qa/conformance/tests` 138 passed |
| **UI & Traffic Monitor (`vitest`)** | `npx vitest run` (`ui/`, `ui/monitor/`) | **315 / 315 통과** | `10.78s` + `12.61s` · `ui/` 250 passed(36 files, `TC-UI-089~094`) + `ui/monitor/` 65 passed(11 files) |
| **표준 적합성 실기동** | `qa/conformance/run.py --out qa/out/conformance/v027_release_gate2 --no-doc` | **C1~C6 통과 / C7 정보** | `164s` · 미분류 실패 0건, C1 `구현·시험됨 29 / 부분 0`, C2 수신 `9,414`건 XSD 실패 0·부정 14종 차단, C3 `2,030`쌍 `0 rad`, C4/C5/C6 위반·불일치 0 (`qa/gw_ext_client.py` Windows 파일 경합 보강 후) |
| **43차 운용 시나리오 8종 풀스택 E2E & 통합 회귀** | `qa/test_ops_e2e_{a,b,c}.py` 등 | **209 / 209 통과** | `624.42s` · `TC-QA-232~239` (S1 `100%`, 전체 `45.5/46 = 99%`) |

---

## 4. `wp0-contracts` 브랜치 통합 전 체크리스트

### 4.1 주요 로컬 커밋 요약 (`0.25.0` → `0.27.0`)
- `10abb85`, `84f3846`: Aerosonde 6-DoF 강체 동역학 및 이중 유도·제어법칙(`dof6_pid`/`dof6_3loop`) 통합 (`DEC-126`)
- `7588d71`, `dfa1e84`, `1d565f6`: 계약 `0.26.0` (`acceleration_ned_mps2`), ISA·방식 B 게인 스케줄링, 1 Hz 50프레임 분산, 6-DoF GNC 설계서 편입 (`DEC-133`~`137`)
- `aa6da71`, `f25df42`, `307d62d`: 무장 교전 Phase 1 (`payload`·`algorithms`·`ui`·`scenario`·`qa/test_weapon_e2e.py`)
- `3590a7f`, `5c7108c`, `ba81aa1`, `ed77500`, `a77b170`: 계약 `0.27.0` Phase 2 모기 발사 독립 FPV 예약 슬롯 + Phase 3 Gateway `MA_Task`/`MA_TaskPlan` + 실스택 E2E (`DEC-138`, `DEC-139`)
- `51f439f`, `3abdd7e`, `e78d436`, `3a0ae01`: `0.27.0` 정식 표준 적합성 보고서(#17) 및 국·영문 매뉴얼·GNC 설계서 동기화
- `0b0bb72`, `a3b4bd3`, `3809a0b`, `2f1858d`, `eb43f81`: `coop_strike` MA, 6-DoF 군집·무장 시연·성능 계측, `README.md`·GRA 아키텍처 SVG, `MA_Task(EA)` 확장 및 1차 릴리스 노트 작성
- `f8a93fb`, `48e0d78`, `f255301`, `9f8736b`: `OpenArsenal` 국문 규칙 카드·PageIndex(`docs/10_architecture/55_open_arsenal_guide.md`), `DEC-140` `MA_CommErrorReport`(`IMP-GW-051`, `TC-GW-086`, `OPN-086` 해소), `third_party/agra_lacal` `3cdf7d3` 최신화
- `2eed1d1`, `db6f1c7`, `7b5b175`, `68460e7`, `e71a401`: Group A 4-트랙(`DEC-014`·`CR-GW-006~008` 마감, `ui/src/shared` 공통화·GUI 시나리오 편집기 `IMP-UI-099~100`, 42차 QA `O-43`·`O-44` 해소·6-DoF 분할 `TC-QA-230~231`, Raft P2P 정합·C1 6종 확장·Run #19 `29/0`)
- `165d6a4`, `edb8765`: 43차 QA `ReconAction` 센서 자동 지향(`IMP-AGT-079`, `TC-AGT-187`), 운용 시나리오 JSON 7종 보정 및 8종 풀스택 E2E 완주(`TC-QA-232~239`)
- (본 마감 커밋): `qa/gw_ext_client.py` Windows 파일 경합 보강 및 `docs/40_reports/54_release_notes_v027.md`·`docs/00_core/31_doc_changelog.md` 최종 통합 게이트 검증 마감

### 4.2 통합 및 배포 절차
- [x] `proto/` ↔ C++/Python 생성 코드 및 `CONTRACT_VERSION == "0.27.0"` 정합 확인
- [x] Distribution D 비공개 문서 내용 미혼입 확인(공개 XSD·Distribution A 기준)
- [x] 추적성·등록부 정합 완료: 미결정 `OPN` **0건**, 요구사항 `REQ` **33/37 `검증완료`** (`REQ-DYN-001`, `REQ-NET-001`, `REQ-PRF-002`, `REQ-STD-001` 4건 `구현중`), 열린 QA 관찰 **2건**(`O-30`, `O-31`)
- [x] `docs/00_core/03_traceability.md` · `docs/00_core/31_doc_changelog.md` · `docs/40_reports/54_release_notes_v027.md` · WP별 `TRACE.md` 동기화 완료
- [x] 최종 통합 게이트(Gate 1~5) 전 계층 전수 통과(C++ 99/99, Python 508/508, Gateway·적합성 375/1 skipped, UI·Monitor 315/315, 표준 적합성 실기동 C1~C6 통과, 43차 8종 풀스택 E2E 209/209)
- [ ] **원격 저장소 푸시(`git push`) 및 `main` 병합**: 저장소 작업 규칙에 따라 에이전트는 로컬 커밋까지만 수행하며, 원격 저장소 `git push` 및 PR/브랜치 통합은 사용자가 직접 검토 후 수행한다.

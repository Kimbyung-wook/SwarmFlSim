# SwarmFlSim 릴리스 노트 (`0.25.0 → 0.27.0`) 및 브랜치 통합 준비서

- **기준 브랜치**: `wp0-contracts` (계약 버전 `0.27.0`, 기준일 2026-12-07)
- **대상 범위**: 계약 `0.25.0` 동결(`8859b58`) 이후 `0.26.0`·`0.27.0`까지의 전체 기능·표준·성능·문서 변경 및 `main` 통합 전 검증 요약
- **관련 기준 문서**: [02_registry.md](02_registry.md) (`DEC-126`, `DEC-133`~`DEC-139`), [03_traceability.md](03_traceability.md), [10_contracts.md](10_contracts.md), [45_standards_report.md](45_standards_report.md)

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
- **1 Hz 상태 50프레임 분산(`DEC-136`)**: Core `SystemStatus`·Datalink `GcsHeartbeat`를 50프레임으로 분산 발행해 1 Hz 스파이크(`O-43`·`O-44`) 해소(`IMP-CORE-035`, `IMP-LNK-032`, `TC-CORE-052`, `TC-LNK-040`).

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

### 2.4 A-GRA Gateway UCI 3단 작업 흐름 & 표준 적합성 (`DEC-139`, `CR-GW-007`)
- **외부 C2 `MA_Task`·`MA_TaskPlan` 지원 (`IMP-GW-047`~`050`, `TC-GW-082`~`085`, `ba81aa1`, `2f1858d`)**: 공개 A-GRA 6.0a XSD 검증 후 `MA_Task`(Strike · PO Search/Track · EA Jam `Ellipse`/`Polygon`)와 `MA_TaskPlan`을 내부 캐시하고, `MA_TaskCommand` 및 `MA_MissionPlan(SubPlans.TaskPlanID)` 수신 시 내부 `TaskCommand`/`MissionPlan`으로 전개하여 `CR-GW-007` 완전 해소.
- **표준 적합성 자동 점검 편입 ([45_standards_report.md](45_standards_report.md), Run #17 + `2f1858d` 실기동 검증)**: C1~C6 전 항목 통과, 미분류 실패 0건. C1에서 캐시 수신 UCI(`MA_Task`, `MA_TaskPlan`)를 기존 30종 Proto STD와 구분해 투명 집계하며, 실기동에서 외부 C2 `MA_Task(Strike)` → `MA_TaskCommand` → `TaskCommand(strike)` 3단 흐름과 기존 `neg-strike`(캐시 미등록 거부) 회귀를 동시 검증. 공개 XSD 860종(`MA_` 179종) 대비 Proto STD 30종(3.49% / `MA_` 12.29%), Gateway 직접 처리 포함 운용 36종(4.19% / `MA_` 14.53%), STOMP 하네스 포함 38종(4.42%).
- **제2회 MOSA 표준 감사(`standards-audit`)**: A-GRA 경계·UCI XSD 적합성·OMS/LA-CAL 계약·AMS-GRA 적용성·문서/추적성 5개 축 전수 **양호**, 비공개 **Distribution D 문서 내용 유출 0건** 확인.

### 2.5 문서 · 설계서 · 아키텍처 시각화 동기화
- 6-DoF GNC 설계 명세 국문([53_dof6_gnc_design.md](53_dof6_gnc_design.md)) 및 영문([en/53_dof6_gnc_design.md](en/53_dof6_gnc_design.md)) 정식 편입(`DEC-135`).
- 계약 `0.26.0`~`0.27.0` 국문([40_overview.md](40_overview.md), `docs/41_dev/`, `docs/42_user/`)·영문(`docs/en/`) 매뉴얼 전면 현행화 및 [31_doc_changelog.md](31_doc_changelog.md) 마감.
- [README.md](../README.md) 초보자 길잡이 개정 및 항공 도메인 GRA 표준 아키텍처 SVG([architecture-aviation-overview.svg](img/architecture-aviation-overview.svg)) 추가.

---

## 3. 검증 요약표

| 검증 계층 | 명령 / 범위 | 결과 | 비고 |
|---|---|---|---|
| **C++20 (`msvc-release`)** | `ctest --preset msvc-release --output-on-failure` | **99 / 99 통과** | `api`·`bus`·`dynamics`·`payload`·`core`·`datalink`·`logger`·`bridge` |
| **C++20 (`msvc-debug`)** | `ctest --preset msvc-debug --output-on-failure` | **99 / 99 통과** | Wave 2 클린 재빌드 검증(`ed77500`) |
| **Python 코어 패키지** | `pytest api/python/tests algorithms/tests agent/tests scenario/tests` | **468 / 468 통과** | `TC-API-014`, `TC-AGT-183~186`, `TC-SCN-022~024` 포함 |
| **Gateway & 적합성 단위** | `pytest gateway/tests qa/conformance/tests` | **235 / 138 통과** | `gateway/tests` 235 passed·1 skipped(`TC-GW-082~085`), `qa/conformance/tests` 138 passed |
| **실스택 E2E & 성능** | `qa/test_weapon_e2e.py`, `qa/test_phase2_fpv_e2e.py`, `qa/test_dof6_swarm_perf.py`, `qa/test_ops_scenarios.py` | **전수 통과** | `TC-QA-225~229` lockstep 결정성 및 6-DoF `N=10`/`N=20` 배속 통과 |
| **표준 적합성 실기동** | `uv run --no-sync python qa/conformance/run.py` (Run #17 + `2f1858d`) | **C1~C6 통과 / C7 정보** | `MA_Task(Strike)`→`TaskCommand(strike)` 실기동 편입, 수신 9,353건 XSD 실패 0, 부정 14종 차단, 미분류 실패 0 |
| **UI (`vitest`)** | `npm test` (`ui/`) | **전수 통과** | `TC-UI-089~091` 타격 메뉴·미사일 시점·TTI·WEZ 토글 포함(`f25df42`) |

---

## 4. `wp0-contracts` 브랜치 통합 전 체크리스트

### 4.1 주요 로컬 커밋 요약 (`0.25.0` → `0.27.0`)
- `10abb85`, `84f3846`: Aerosonde 6-DoF 강체 동역학 및 이중 유도·제어법칙(`dof6_pid`/`dof6_3loop`) 통합 (`DEC-126`)
- `7588d71`, `dfa1e84`, `1d565f6`: 계약 `0.26.0` (`acceleration_ned_mps2`), ISA·방식 B 게인 스케줄링, 1 Hz 50프레임 분산, 6-DoF GNC 설계서 편입 (`DEC-133`~`137`)
- `aa6da71`, `f25df42`, `307d62d`: 무장 교전 Phase 1 (`payload`·`algorithms`·`ui`·`scenario`·`qa/test_weapon_e2e.py`)
- `3590a7f`, `5c7108c`, `ba81aa1`, `ed77500`, `a77b170`: 계약 `0.27.0` Phase 2 모기 발사 독립 FPV 예약 슬롯 + Phase 3 Gateway `MA_Task`/`MA_TaskPlan` + 실스택 E2E (`DEC-138`, `DEC-139`)
- `51f439f`, `3abdd7e`, `e78d436`, `3a0ae01`: `0.27.0` 정식 표준 적합성 보고서(#17) 및 국·영문 매뉴얼·GNC 설계서 동기화
- `0b0bb72`, `a3b4bd3`, `3809a0b`: `coop_strike` MA, 6-DoF 군집·무장 시연·다기체 성능 계측, `README.md` 개정 및 GRA 아키텍처 SVG
- `2f1858d`: Gateway `MA_Task(EA)` 재밍 매핑 확장 및 `qa/conformance` `MA_Task(Strike)` 실기동 점검 편입(`IMP-GW-050`, `TC-GW-085`)
- (본 커밋): `0.25.0 → 0.27.0` 릴리스 노트(`docs/54_release_notes_v027.md`), `docs/03_traceability.md`·`docs/31_doc_changelog.md` 최종 마감

### 4.2 통합 및 배포 절차
- [x] `proto/` ↔ C++/Python 생성 코드 및 `CONTRACT_VERSION == "0.27.0"` 정합 확인
- [x] Distribution D 비공개 문서 내용 미혼입 확인(공개 XSD·Distribution A 기준)
- [x] `docs/03_traceability.md` · `docs/31_doc_changelog.md` · WP별 `TRACE.md` 동기화 완료
- [x] C++ `msvc-release` 99/99 및 Python 코어/실스택 E2E 회귀 통과
- [ ] **원격 저장소 푸시(`git push`) 및 `main` 병합**: 저장소 작업 규칙에 따라 에이전트는 로컬 커밋까지만 수행하며, 원격 저장소 `git push` 및 PR/브랜치 통합은 사용자가 직접 검토 후 수행한다.

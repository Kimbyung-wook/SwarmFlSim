# 2:2/4:4 MAPPO 본체 편입 및 다기종(F-16 · F/A-18 · F-15) WVR 공중교전 실스택 검증 보고서

## 1. 결론 요약

- **2:2 / 4:4 CTDE MAPPO 본체 `bfm_rl` MA 편입 완료 (`IMP-AGT-093`, `TC-AGT-202`)**:
  - `algorithms/src/swarm_algorithms/bfm_wvr.py`의 `BfmRlMA`가 `policy_algo="mappo_2v2" | "mappo_4v4"`를 지원하며, 오직 A-GRA L1 포트(`VI`, `MS`, `P2P`, `MD`)만으로 36D 분산 관측(자체 9D + 최근접 적기 2기 20D + 최근접 윙맨 1기 7D, zero-padding + 존재 마스크)을 조립해 PyTorch 없이 순수 NumPy로 50 Hz 결정론적 추론을 수행한다.
  - `BfmRuleMA`에 `preferred_circle="two_circle" | "one_circle" | "vertical"` 파라미터를 추가해 기종별 전술 성향(F-16 Rate / F/A-18 Radius / F-15 Energy)을 분화했다.
- **다기종 5-DoF FA 자동 정합 완료 (`IMP-AGT-094`, `TC-AGT-203`)**:
  - `agent/src/swarm_agent/dof5_f16_fa.py`가 시나리오 `airframe` (`"f16" | "fa18" | "f15" | "red_degraded"`)에 따라 질량·익면적·최대 하중배수(`nz_max`)·최대 받음각(`alpha_max_deg`)·최대 롤 각속도·추력 스케일을 C++ `dof5_f16`과 동일하게 자동 정합한다.
- **실스택 E2E 및 C4 적합성 전수 통과**:
  - `TC-QA-248` (2:2 F-16 `bfm_rl(mappo_2v2)` vs `bfm_rule`) 및 `TC-QA-249` (2:2 다기종 F-16 + F/A-18 vs F-15 + F/A-18) 실스택 `swarm_core + swarm_datalink + swarm_agent` lockstep E2E **2/2 통과 (`14.40 s`)** — Hard Deck 침범 0건, 실속 0건, NaN 0건, 동일 시드 2회 최종 상태 100% 일치.
  - 단위 시험 `49 passed`, A-GRA L1 경계 적합성 `qa/conformance/tests` **`142 passed`** (C4 위반 0건).

---

## 2. 다기종(F-16 · F/A-18 · F-15) 물리 성능 및 전술 특성 비교

고도 3,000 m ISA 기준 12상태 Wind-Quaternion 5-DoF 물리 엔진(`f16_params.py` / C++ `dof5_f16` 정합) 실측 성능표:

| 기종 (`airframe`) | 전술 특성 (`preferred_circle`) | 질량 [kg] | 익면적 [m²] | 익면하중 [kg/m²] | 해면 추력중량비 (T/W) | 최대 AOA [deg] | 최대 하중 [g] | 최대 순간선회율 @3km [deg/s] | 최소 선회반경 @3km [m] |
| :--- | :--- | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: |
| **F-16 (`f16`)** | Rate / 2-Circle (`two_circle`) | 8,272.6 | 27.87 | 296.8 | **1.31** | 20.0° | **9.0 g** | **41.9°/s** | 164 m |
| **F/A-18 (`fa18`)** | Radius / High-AOA (`one_circle`) | 14,800.0 | 37.16 | 398.3 | 1.15 | **32.0°** | 7.5 g | 32.8°/s | 221 m |
| **F-15 (`f15`)** | Energy / Vertical (`vertical`) | 16,500.0 | 56.50 | **292.0** | **1.31** | 22.0° | **9.0 g** | **41.9°/s** | **162 m** |
| **Red Degraded (`red_degraded`)** | 열세 기준 적기 | 11,500.0 | 27.87 | 412.6 | 0.82 | 18.0° | 7.0 g | 29.5°/s | 248 m |

### 2.1 다기종 1:1 WVR 교전 실측 (`jang_2012` Gun WEZ, 60 s 상한, Offensive Entry)

| 대진 (BLUE vs RED) | 교전 시간 [s] | BLUE WEZ [s] | RED WEZ [s] | BLUE 평균 $J_\lambda$ | RED 평균 $J_\lambda$ | 최저 고도 [m] | 실속 / NaN |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **BLUE: F-16** vs **RED: F/A-18** | 60.0 | **3.70** | 0.00 | **79.8** | 33.1 | 1,791.7 | 0 / 0 |
| **BLUE: F-16** vs **RED: F-15** | 60.0 | **1.80** | 0.00 | **76.3** | 34.2 | 2,671.7 | 0 / 0 |
| **BLUE: F/A-18** vs **RED: F-15** | 60.0 | **2.72** | 0.00 | **75.6** | 37.5 | 2,509.9 | 0 / 0 |

![Heterogeneous Aircraft Summary](../img/wvr_bfm/hetero_aircraft_summary.png)

### 2.2 다기종 교전 애니메이션

- **BLUE: F-16 (Rate / 2-Circle)** vs **RED: F/A-18 (Radius / High-AOA)**

![F-16 vs F/A-18 Battle](../img/wvr_bfm/battle_f16_vs_fa18.gif)

- **BLUE: F-16 (Rate / 2-Circle)** vs **RED: F-15 (Energy / Vertical)**

![F-16 vs F-15 Battle](../img/wvr_bfm/battle_f16_vs_f15.gif)

---

## 3. 실스택 E2E 검증 결과 (`swarm_core + swarm_datalink + swarm_agent`, Zenoh lockstep)

| 시험 ID | 시나리오 | 편대 구성 | 프레임 | 최저 고도 [m] | 최저 속도 [m/s] | NaN | 2회 lockstep 결정성 | 결과 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **TC-QA-248** | `wvr_f16_2v2_mappo_demo.json` | 2:2 F-16 `bfm_rl(mappo_2v2)` vs `bfm_rule` | 252 | 3,050.0 (> 304.8) | 214.9 (≥ 50) | 0 | 100% 일치 | **PASS** |
| **TC-QA-249** | `wvr_hetero_f16_fa18_f15_demo.json` | 2:2 F-16+F/A-18 vs F-15+F/A-18 | 252 | 3,100.0 (> 304.8) | 214.5 (≥ 50) | 0 | 100% 일치 | **PASS** |

---

## 4. 전수 검증 체크리스트

| 검증 스위트 | 실행 명령 | 결과 | 비고 |
| :--- | :--- | :---: | :--- |
| FA · MA · WVR Lab 단위 시험 | `pytest agent/tests/test_agent_dof5_f16.py algorithms/tests/test_alg_bfm_wvr.py experiments/wvr_bfm_lab/tests -q` | **49 passed** | 순수 NumPy, PyTorch 미사용 |
| 실스택 다기체/다기종 E2E | `pytest qa/test_wvr_multi_e2e.py -s -v` | **2 passed** (`14.40 s`) | `TC-QA-248`, `TC-QA-249` |
| A-GRA L1 경계 적합성 (C4) | `pytest qa/conformance/tests -q` | **142 passed** | MA 경계 위반 0건 |
| 시각화 육안 검수 | `read_file(hetero_aircraft_summary.png)` | **PASS** | 외부 범례·HUD 겹침 0건 |

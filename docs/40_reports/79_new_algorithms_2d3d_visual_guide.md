# 신규 구현 알고리즘 2D 탑뷰 · 3D 기동 시각 검토 가이드 (A1 RL-CBF · A3 POMDP-GRU/`TempFuser` · B2 SEAD/DEAD · B1 4:4 BVR→WVR)

> 본 문서는 `SwarmFlSim`에 신규 편입된 4대 자율 교전·안전 알고리즘의 **핵심 설계(개조식)**와 **2D 탑뷰 + 3D 기동 애니메이션**을 검토용으로 정리한다. 모든 알고리즘은 공개(Distribution A) 문헌을 근거로 하며 A-GRA L1 경계(`DEC-013`)를 준수한다.

---

## 1. A1: RL-CBF 안전 필터 (`L1CbfSafetyFilter` / `CbfSafetyFilter`)

- **목적 · 근거 문헌**
  - 목적: 강화학습(`bfm_rl`, `MAPPO`) 및 규칙 기반(`bfm_rule`) 조종기의 공중충돌(MAC)·저속 실속·Hard Deck 침범을 최소 개입으로 차단하는 실행시 안전 보증(RTA) 계층.
  - 근거: Cheng et al. (2019, AAAI, `arXiv:1903.08792`) · Hobbs et al. (2021, AFRL Distro A, `arXiv:2110.03506`).
- **동작 원리 (3대 제어장벽함수, L1 트랙 전용)**
  - **Hard Deck 장벽** ($h_{\text{deck}} = z - z_{\text{deck}}$): 저고도 급강하 시 윙레벨 + 풀업 + 사격 억제.
  - **실속 장벽** ($h_{\text{stall}} = V_a - V_{\text{safe}}$): 저속($<95\ \mathrm{m/s}$) 또는 저속 고피치($\gamma > 35^\circ$) 시 노즈다운 언로드 + 최대 가속.
  - **MAC 장벽** ($h_{\text{mac}} = \|p_i - p_j\|^2 - R_{\text{safe}}^2$): L1 `Detection`/`TrackShare`/`PeerStatus` 기반 닫힌해 CBF-QP 최소 개입 분리. 저속($V_a < 130\ \mathrm{m/s}$) 구간에서는 수직 풀업을 억제(수평 편향 + 속도 비례 G-캡)해 실속 전이를 방지.
  - 본체 편입: `algorithms/src/swarm_algorithms/cbf_rta.py` · `bfm_rule`/`bfm_rl` 기본 활성(`cbf_enabled=True`, `IMP-AGT-099`, `TC-AGT-207`).
- **정량 실측 결과 (광역 DR `1~10 km` + 잡음 `σ_pos=10 m`, N=300)**
  - `2v2_mappo`: MAC **`62.67% → 1.33%`** (97.9% 감소), 아군 생존률 **`57.33% → 96.00%`** (+38.7%p), 승률 `14.33% → 17.67%`.
  - `1v1_bfm_rule`: MAC **`1.67% → 0.00%`**, 실속 `9.00% → 4.00%`, 생존률 `89.33% → 96.00%`.

### 2D 탑뷰 비교 (좌: No-CBF 근접충돌 위험 vs 우: +RL-CBF 안전 분리)
![A1 RL-CBF 2D Top-View](../img/algo_review/a1_cbf_rta_2d_topview.gif)

### 3D 기동 비교 (좌: No-CBF vs 우: +RL-CBF 3차원 분리 회피)
![A1 RL-CBF 3D Maneuver](../img/algo_review/a1_cbf_rta_3d_maneuver.gif)

---

## 2. A3: POMDP-GRU + `TempFuser` 시계열 WVR 정책 (`bfm_pomdp_rnn`)

- **목적 · 근거 문헌**
  - 목적: 단일 프레임 MLP 정책이 항법 잡음(`σ_pos=10 m`, `σ_vel=1 m/s`) 및 원거리(`1~20 km`) 진입에서 겪는 POMDP 도메인 갭 해소.
  - 근거: 배정호 외 (2023, ADD, *IEEE Access*, `10.1109/ACCESS.2023.3257849`, POMDP+RNN) · 성현기·심현철 (2023, KAIST USRG, `TempFuser`, `arXiv:2308.03257`).
- **동작 원리 (순수 NumPy 추론, 진리 무접근)**
  - **인과적 α-필터**: 잡음이 섞인 자·적기 관측 상태만을 속도 외삽 기반 지수평활로 실시간 노이즈 억제.
  - **장단기 시간 융합 (`TempFuser` K=8 + GRU)**: 최근 8스텝 단기 기동 창(Attention/Pooling)과 GRU 장기 은닉 상태를 결합해 적기 기동 의도·에너지 흐름을 추정.
  - **광역 DR 학습**: 초기 거리 `1~20 km`, 속도 `160~320 m/s`, 고도 `1.5~6.5 km`, 전방위 `0~360°`, 자세 `±30°` + 관측 잡음 조건에서 PPO-BPTT 학습 (`bfm_pomdp_rnn_jang2012.npz`).
- **정량 실측 결과 (`1~20 km` 광역 DR + 잡음 `σ_pos=10 m`, N=200)**
  - **`bfm_pomdp_rnn`**: 승률 **`86.0%`** (95% Wilson CI `[80.5%, 90.1%]`), 생존률 **`99.5%`**, 실속 `0.5%`, Hard Deck `0.0%`, 평균 WEZ `8.56 s`, `NaN=0` (동일 조건 `bfm_rule` `52.5%`, `bfm_trpo` `22.0%`, `bfm_trpo_grpo` `18.0%`).

### 2D 탑뷰 + 고도·속도·WEZ 프로파일
![A3 POMDP-GRU 2D Top-View](../img/algo_review/a3_pomdp_rnn_2d_topview.gif)

### 3D 기동 궤적 (바닥 투영 그림자 + 고도 드롭라인)
![A3 POMDP-GRU 3D Maneuver](../img/algo_review/a3_pomdp_rnn_3d_maneuver.gif)

---

## 3. B2: 공대지 SEAD / DEAD 패키지 교리 (`sead_package_doctrine` + `agm_standoff`)

- **목적 · 근거 문헌**
  - 목적: 적 방공망(SAM WEZ 10 km) 외곽에서 전자전(EA)·스탠드오프 타격·피해평가(BDA) 3역할이 L1 P2P 협동으로 아군 손실 없이 방공 표적을 제압·파괴.
  - 근거: Schumacher et al. (2005, AIAA `10.2514/6.2005-7164`) · Kingston & Schumacher (2006, AIAA `10.2514/6.2006-6588`) · Zhang et al. (2020, *IEEE Access* `10.1109/ACCESS.2020.3033408`) · He et al. (2023, *IEEE TAES* `10.1109/TAES.2023.3262334`).
- **동작 원리 (3역할 L1 패키지 협동 + 신규 `agm_standoff` 25 km)**
  - **`ea_jammer` (`ea-1`)**: 방공 위협 외곽(`14.5 km`) 선회 + `JammerCommand` 선행 활성화 + P2P `sead_jam_window` 브로드캐스트(아군 P2P 간섭 방지를 위한 반경·기하 분리).
  - **`sead_shooter` (`sead-1`)**: 재밍 창 수신 + `MA_WEZ` 스탠드오프(`10 km < dist ≤ 25 km`)·기수 정렬(≤ 40°) 충족 시 `StrikeCommand(agm_standoff)` 발사 후 즉시 180° **`BREAKAWAY`** 이탈.
  - **`isr_bda` (`isr-1`)**: EO/IR 탐지·`TrackShare` 공유 및 탄착 후 BDA 수행. 표적 생존 시 P2P 재지정 + `MA_PlanModificationRequest(AUTO_RETARGET, DEC-130)` 자율 발행.
  - **C++ 무장 프로파일 (`IMP-PAY-016`, `TC-PAY-026`)**: `payload/profiles/agm_standoff.json` (`max_range=25 km`, `min_range=2 km`, 순항 ~240 m/s, `lethal_radius=25 m`).
- **정량 실측 결과 (`TC-QA-253` 실스택 Lockstep E2E, `msvc-release`)**
  - EA 선행 재밍(`t=0.0 s`) → 스탠드오프 발사(`t=0.04 s`, 발사거리 **`13,907.8 m`**, 최소 이격 **`13,534.1 m > 10 km`** SAM WEZ) → 탄착 격파(`t=29.49 s`, `sam-1` 파괴), 아군 3기 전원 생존, `NaN=0`, 2회 결정성 100%.

### 2D 탑뷰 + 스탠드오프 거리 · `agm_standoff` 고도 프로파일
![B2 SEAD Package 2D Top-View](../img/algo_review/b2_sead_package_2d_topview.gif)

### 3D 기동 궤적 (EA 외곽 선회 · Shooter 이탈 · `agm_standoff` 순항/종말 급강하)
![B2 SEAD Package 3D Maneuver](../img/algo_review/b2_sead_package_3d_maneuver.gif)

---

## 4. B1: 4:4 BVR(40 km 조우) → WVR 연속 다층 교전 (`bvr_aam_doctrine` + `WVR_MERGE`)

- **목적 · 근거 문헌**
  - 목적: 초기 `40 km` 장거리 4:4 편대 조우에서 P2P Target Sorting → BVR 중거리 `aam_bvr` 발사·Crank(F-Pole)·MAR 방어 이탈(`skate`)을 수행한 뒤, BVR 무장 소진 또는 근접 시 생존기가 자동으로 **`WVR_MERGE` (`bfm_rule` + `gun_20mm`)**로 핸드오버하는 다층 공대공 교전 파이프라인 검증.
  - 근거: Shaw (1985, *Fighter Combat*) · Dantas et al. (2021a/2021b/2023, `arXiv:2111.04474`, `arXiv:2304.09669`) · Choi et al. (2009, CBBA).
- **동작 원리 (5-DoF 다기종 + L1 자동 핸드오버)**
  - **편대 구성**: BLUE F-16 4기(`bvr_aam_doctrine skate`, `aam_bvr` + `gun_20mm`) vs RED F-15 4기(`bvr_aam_doctrine banzai`, `aam_bvr` + `gun_20mm`), 초기 거리 `40.0 km`, 고도 `6,500~6,950 m`, 속도 `265 m/s`.
  - **3단계 다층 전환**: ① `40 km` 탐지 및 P2P `bvr_sort` 표적 분배(`COMMIT_SORT`) → ② DLZ `R_opt` 진입 시 `aam_bvr` 발사 및 `±55°` Crank(F-Pole 극대화)·MAR(`12 km`) 이탈 → ③ BVR 무장 소진 또는 `WVR_MERGE` 거리 진입 시 `BfmRuleMA`(`_WvrCtxProxy`로 `sim_time_us`·`spec.side` 보강) + `gun_20mm` 자동 전환.
- **정량 실측 결과 (`TC-QA-254` 실스택 Lockstep E2E + 5-DoF 궤적 기록)**
  - **실스택 E2E (`qa/test_bvr4v4_wvr_e2e.py`)**: 초기 `40 km` 조우 → P2P 표적 분배 → `aam_bvr` 발사·명중 → 생존기 WVR 병합(`< 10 km`) → `NaN=0` · Hard Deck 준수 · 2회 결정성 100% 통과 (`113.93 s`).
  - **5-DoF 시각화 기록 (`generate_bvr4v4_wvr_visuals.py`)**: `aam_bvr` 8발 발사 · AAM 격추 4기(평균 F-Pole **`14.37 km`**) → 생존 2:2 WVR 병합(`t ≈ 68 s`, 최소 거리 `< 0.5 km`) → 20mm 기총 격추 2기 → 최종 1:1 선회전.

### 2D 탑뷰 + 40 km → WVR 거리·생존 추이 애니메이션
![B1 4:4 BVR-to-WVR 2D Top-View](../img/multi_doctrine/bvr_to_wvr_4v4.gif)

### 3D 기동 궤적 (고고도 BVR Crank → WVR 선회전, 바닥 투영 + 수직 드롭라인)
![B1 4:4 BVR-to-WVR 3D Maneuver](../img/multi_doctrine/bvr_to_wvr_4v4_3d_maneuver.gif)

### 4:4 BVR → WVR 요약 대시보드
![B1 4:4 BVR-to-WVR Summary](../img/multi_doctrine/bvr_to_wvr_4v4_summary.png)

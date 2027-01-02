# WVR 공중교전 시각 보고서 — 규칙 기반 BFM vs 강화학습(PPO · TRPO · SAC)

- **작성일**: 2026-12-29
- **대상 모델**: 장세아(2012) 원문 확정 **12상태 Wind-frame 쿼터니언** 5-DoF F-16 (`jang_2012`, `DEC-144`, [67_dof5_f16_design.md](../10_architecture/67_dof5_f16_design.md), 저속 실속 자연 기수 하강 $V < 75\ \mathrm{m/s}$ + 실속 사망 규칙 $V < 50\ \mathrm{m/s}$ 즉시 종료·`-200` 페널티) + M61A1 20mm 기총 WEZ (`500–3,000 ft`, 반각 `2°`/`5°`)
- **관련 문서**: [F-16 BFM/WVR 문헌](../30_research/68_f16_bfm_wvr_research.md), [DARPA ACE 조사](../30_research/69_darpa_ace_research.md), [다기종 BFM 교범 비교](../30_research/70_aircraft_bfm_manuals.md)

---

## 0. 한눈에 보는 결론: 어느 모델이 가장 좋은가?

> [!IMPORTANT]
> - **전체 1위 (Best Overall)**: **`RuleBFM`** (`6 / 7`승, 평균 WEZ `3.28 s`) — 결정론적 교범 규칙(FSM+BT) 기반 안정성·격추율 최고
> - **강화학습(RL) 1위 (Best RL)**: **`TRPO`** (`3 / 7`승, 평균 WEZ `1.29 s`, 평균 각도 지수 $J_\lambda = 89.1$ 최고) — 3종 RL 중 승수·WEZ·각도 우세 모두 1위
> - **공통 색상 규칙**: 이 문서의 모든 차트·교전 영상(GIF)에서 **`BLUE(파랑) = 평가 대상 모델`**, **`RED(빨강) = 상대기(RuleBFM / Orbit / Evasive)`**이다.

| 순위 | 모델명 | 구분 | 7대진 승수 | 평균 WEZ 체류 | 평균 각도 지수 $J_\lambda$ | 최저 속도 `MinV` | 한 줄 평가 |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **전체 1위** | **RuleBFM** | 규칙 기반 (FSM+BT) | **`6 / 7`** | **`3.28 s`** | `86.2` | `123.4 m/s` | 전체 최고 승률·가장 긴 기총 사격 창 확보 |
| **RL 1위** | **TRPO** | 강화학습 (On-Policy KL) | **`3 / 7`** | **`1.29 s`** | **`89.1`** | `158.1 m/s` | RL 3종 중 승수·WEZ·각도 우세 모두 1위, Self-Play 망각 최소 |
| **RL 2위** | **SAC** | 강화학습 (Off-Policy MaxEnt) | `2 / 7` | `1.02 s` | `85.4` | **`163.1 m/s`** | 에너지 보존(최저 속도) 1위, Mid(50%) 단계 `6/7` 달성 |
| **RL 3위** | **PPO** | 강화학습 (On-Policy Clip) | `1 / 7` | `0.91 s` | `88.2` | `155.2 m/s` | 높은 각도 우세($88.2$), Mid(50%) 단계 `6/7` 달성 |
| 대조군 | **Random** | 미학습 무작위 정책 | `0 / 7` | `0.00 s` | `63.7` | `114.9 m/s` | 학습 전 기준선 (전패, WEZ 미진입) |

---

## 1. 한눈에 보는 WVR 공중교전 현황 요약

| 단계 | 범위 및 핵심 산출물 | 현황 |
| :--- | :--- | :---: |
| **1단계 (실험실 기초)** | 장세아(2012) 12상태 Wind-frame 쿼터니언 5-DoF F-16 동역학(실속 규칙 포함), M61A1 기총 WEZ, 4-상태 FSM + BT 규칙 기반 조종사(`RuleBasedBfmPilot`), Hard Deck·에너지 보호 RTA (`experiments/wvr_bfm_lab/`) | **완료** (`6c80ae2`) |
| **2단계 (강화학습)** | 순수 NumPy(PyTorch 무의존) **PPO · TRPO · SAC** 3단계 커리큘럼 + Self-Play 학습 및 ~45 KB 경량 `.npz` 정책(`bfm_{ppo,trpo,sac}_jang2012.npz`) | **완료** (`89c4ba6`, `6f3d6dd`) |
| **3단계 (본체 편입)** | C++ WP2 `Dof5F16Model`(`IMP-DYN-014`) · WP8 `gun_20mm`(`IMP-PAY-014`) · WP7 스키마(`IMP-SCN-018`) + Python `dof5_f16` FA(`IMP-AGT-090`) · `bfm_rule`/`bfm_rl` MA(`IMP-AGT-091~092`) · 실스택 E2E(`TC-QA-247`) · C4 적합성 142/142 위반 0 | **완료** (`DEC-144`) |

### 5종 정책 공정 비교 (`jang_2012`, 7대진 집계 · 60 s · 실속 0건 · `NaN` 0건 · 실속 사망 $V < 50\ \mathrm{m/s}$)

| 정책 | 구분 / 특성 | 승수 (7대진) | 평균 WEZ 체류 | 평균 각도 지수 $J_\lambda$ | 최저 속도 `MinV` (실속 건수) |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Random** (기준선) | 미학습 무작위 정책 | `0 / 7` | `0.00 s` | `63.7` | `114.9 m/s` (0건) |
| **PPO** (On-Policy Clip) | Clipped Surrogate + GAE | `1 / 7` | `0.91 s` | `88.2` | `155.2 m/s` (0건) |
| **TRPO** (On-Policy KL) | KL 신뢰영역 (CG + Line Search) | **`3 / 7`** | **`1.29 s`** | **`89.1`** | `158.1 m/s` (0건) |
| **SAC** (Off-Policy MaxEnt) | Twin-Q + 자동 온도 최대 엔트로피 | `2 / 7` | `1.02 s` | `85.4` | **`163.1 m/s`** (0건) |
| **RuleBFM** (규칙 FSM+BT) | 결정론적 교범 규칙 | **`6 / 7`** | **`3.28 s`** | `86.2` | `123.4 m/s` (0건) |

> [!NOTE]
> 모든 PNG/GIF 시각화에서는 **범례와 HUD를 축 바깥으로 분리해 데이터 비가림(비겹침)**을 보장하며, 고도 패널에 **속도 곡선과 실속 한계선(`50 m/s`)을 병기**하여 저속 에너지 관리 상태를 한눈에 확인할 수 있다.

![5종 종합 비교](../img/wvr_bfm/algo_summary_5way.png)

---

## 2. 규칙 기반(Rule-Based) vs 강화학습(RL) 아키텍처 해설

### 2.1 다이어그램 A — 규칙 기반 BFM 파이프라인 (`RuleBasedBfmPilot`)

```mermaid
flowchart LR
    SA["상황 인식<br/>AA · ATA · HCA · 거리 R · ΔEs"] --> FSM["상위 4-상태 FSM<br/>Offensive / Defensive /<br/>Neutral / Disengage"]
    FSM --> BT["결정론적 BT 기동 8종<br/>Lag·Pure·Lead · Low/High Yo-Yo ·<br/>Head-On · Basic Def · Break Turn"]
    BT -->|"가상 추적점 /<br/>(n_z, μ, V) 명령"| GNC["5-DoF NDI / TECS GNC"]
    GNC --> RTA["Hard Deck RTA<br/>(h < 450 m 강제 풀업)"]
    RTA -->|"α_cmd, μ_cmd, δ_th"| PLANT["5-DoF F-16 동역학"]
```

- **강점**: 의사결정 근거가 100% 투명·검증 가능하며(이민석 외 2022 교훈), 학습 비용 0으로 즉시 안정적인 교전 성능을 확보한다.
- **한계**: 고정 임계치·규칙 패턴을 반복하므로 적기 적응 시 예측 가능성이 높고, 다기체·비정형 상황 확장 시 규칙 조합이 급증한다.

### 2.2 다이어그램 B — 강화학습(PPO · TRPO · SAC) 계층 파이프라인 (`RlBfmPilot`)

```mermaid
flowchart LR
    OBS["18D 정규화 관측<br/>(RunningMeanStd: 자기관성 +<br/>상대 rel_az/rel_el/AA/ATA/R + 잔탄)"] --> MLP["64×64 MLP 정책<br/>(순수 NumPy ~45 KB .npz)"]
    MLP -->|"4D 연속 행동 [-1,1]^4"| DEC["계층 전술 디코더<br/>[n_z, 롤율, 스로틀, 사격]"]
    DEC --> GNC["5-DoF GNC +<br/>Hard Deck RTA 안전 래퍼"]
    GNC -->|"α_cmd, μ_cmd, δ_th"| PLANT["5-DoF F-16 동역학"]
    PLANT -->|"보상: WEZ + J_λ 셰이핑<br/>- Hard Deck 페널티"| LOOP["3단계 커리큘럼 · Self-Play<br/>Phase 1(Level/Orbit) →<br/>Phase 2(Evasive/Rule) → Phase 3(Self-Play)"]
    LOOP -.->|"정책 갱신"| MLP
```

### 2.3 PPO vs TRPO vs SAC 핵심 차이

| 알고리즘 | 학습 계열 | 핵심 갱신 메커니즘 | WVR BFM 실측 특성 |
| :--- | :--- | :--- | :--- |
| **PPO** | On-Policy | Clipped Surrogate 목적함수 + GAE | 7대진 `1/7`승 · 평균 WEZ `0.84 s` · $J_\lambda = 87.8$ · `MinV = 155.2 m/s` (Mid 단계 `6/7` 달성 후 Self-Play 특화) |
| **TRPO** | On-Policy | 2차 근사 KL 발산 신뢰영역(Conjugate Gradient + Line Search) | RL 3종 중 최고 승수(**`3/7`**)·최고 WEZ(**`1.33 s`**)·최고 평균 각도 지수(**$J_\lambda = 89.0$**) 및 가장 안정적인 Self-Play 유지력 |
| **SAC** | Off-Policy | Twin-Q 크리틱 + 자동 온도($\alpha$) 최대 엔트로피 탐색 | 7대진 `2/7`승 · 평균 WEZ `1.20 s` · $J_\lambda = 85.4$ · **최고 최저 속도(`MinV = 163.1 m/s`)**로 가장 보수적인 에너지 마진 유지 |

---

## 3. 학습 전(0%) · 중간(50%) · 후(100%) 거동 향상 비교

![학습 전/중/후 3x3 궤적 비교](../img/wvr_bfm/progression_before_mid_after.png)

![SAC 학습 전/중/후 동시 교전 애니메이션](../img/wvr_bfm/progression_sac_anim.gif)

![알고리즘별 학습 곡선](../img/wvr_bfm/learning_curves_ppo_trpo_sac.png)

- **학습 전 (0% — 초기 무작위 정책)**: 적기 방향과 무관하게 비효율적 선회·이탈을 반복하며 7대진 전패(`0/7`), WEZ 진입 `0.00 s`, 평균 $J_\lambda \approx 65.1$ 수준에 머문다(단, Hard Deck·에너지 보호 RTA가 개입해 지면 충돌·실속은 0건 유지).
- **학습 중간 (50% — Phase 1→2 커리큘럼 완료 직후)**: 기준 상대기(Level/Orbit/Evasive/Rule) 대상 승수가 급격히 상승하여 **PPO `6/7`**, **TRPO `4/7`**, **SAC `7/7`**까지 도달하며, 상대 방위각·고각 추종과 6시 후방 점유 능력이 뚜렷하게 형성된다.
- **학습 후 (100% — Phase 3 Self-Play 완료, `DEC-093` 정직한 한계 기록)**: Self-Play 이후 7대진 승수는 **PPO `0→6→1/7`**, **TRPO `0→4→3/7`**, **SAC `0→7→2/7`**로 Mid(50%) 대비 하락하는 현상이 관측되었다. 이는 동급 RL 상대와의 Self-Play에 정책이 **전술 특화(specialization)**되면서 초기 기준 상대기 패턴에 대한 **망각(catastrophic forgetting)**이 발생하는 전형적인 Self-Play 트레이드오프이며, KL 신뢰영역으로 정책 변화를 제어한 TRPO(`4→3/7`)가 망각 폭이 가장 작았다. 향후 Phase 3에서 기준 상대기 혼합 비율(league/PFSP)을 유지하면 일반화 승률을 동시에 보존할 수 있다.

---

## 4. 알고리즘별 1:1 교전 영상(GIF) 비교

*(모든 GIF는 범례·HUD를 축 바깥으로 분리해 궤적 비가림을 보장하며, 고도 패널에 속도 곡선과 실속 사망 한계선 `50 m/s`를 병기하였다.)*

### 4.1 RuleBFM vs 선회 적기 (`battle_rule_vs_orbit.gif`)

- **대진: `BLUE = RuleBFM (FSM+BT)` vs `RED = Orbit (Baseline)`**

![RuleBFM vs Orbit](../img/wvr_bfm/battle_rule_vs_orbit.gif)

- **실측 결과**: **WINNER: BLUE (`RuleBFM`)** (`32.0 s`, BLUE WEZ `2.02 s`, $J_\lambda = 96.5$, `MinV = 220.7 m/s`, `MinAlt = 2,972 m`).
- **관전 포인트**: `Lag Pursuit`으로 선회 안쪽 접근률을 제어한 뒤 `Lead Pursuit`으로 매끄럽게 전환하며, 높은 에너지(`MinV = 220.7 m/s`)를 유지한 채 적기 6시 후방을 장악·격추한다.

### 4.2 SAC vs RuleBFM (`battle_sac_vs_rule.gif`)

- **대진: `BLUE = SAC (RL)` vs `RED = RuleBFM (FSM+BT)`**

![SAC vs RuleBFM](../img/wvr_bfm/battle_sac_vs_rule.gif)

- **실측 결과**: **DRAW (`SAC` vs `RuleBFM`)** (`60.0 s`, BLUE WEZ `0.84 s`, $J_\lambda = 85.6$, `MinV = 175.1 m/s`, `MinAlt = 2,875 m`).
- **관전 포인트**: 실속 사망 규칙 적용 이후 규칙 기반 BFM 조종사를 상대로 에너지 마진(`MinV = 175.1 m/s`)과 각도 우세($J_\lambda = 85.6$)를 유지하며 `0.84 s`간 WEZ에 진입했으나, 연속 2초 격추 조건에는 미달해 60초 무승부로 종료된다.

### 4.3 TRPO vs 회피 선회 적기 (`battle_trpo_vs_evasive.gif`)

- **대진: `BLUE = TRPO (RL)` vs `RED = Evasive (Baseline)`**

![TRPO vs Evasive](../img/wvr_bfm/battle_trpo_vs_evasive.gif)

- **실측 결과**: **WINNER: BLUE (`TRPO`)** (`31.9 s`, BLUE WEZ `3.10 s`, $J_\lambda = 73.0$, **`MinV = 160.7 m/s`**, `MinAlt = 2,898 m`).
- **관전 포인트**: 이전 오일러 버전에서 관측되던 저속 수직 실속 기동이 쿼터니언 전환 및 실속 사망 규칙($V < 50\ \mathrm{m/s}$)으로 **완전 해소**되어, 전 구간 `160.7 m/s` 이상의 정상 선회 속도를 유지하며 `31.9 s` 만에 적기를 격추한다.

### 4.4 PPO vs RuleBFM (`battle_ppo_vs_rule.gif`)

- **대진: `BLUE = PPO (RL)` vs `RED = RuleBFM (FSM+BT)`**

![PPO vs RuleBFM](../img/wvr_bfm/battle_ppo_vs_rule.gif)

- **실측 결과**: **DRAW (`PPO` vs `RuleBFM`)** (`60.0 s`, BLUE WEZ `4.32 s`, $J_\lambda = 83.9$, `MinV = 168.7 m/s`, `MinAlt = 2,936 m`).
- **관전 포인트**: 규칙 기반 BFM 조종사를 상대로 안정적인 고도(`MinAlt = 2,936 m`)·속도(`MinV = 168.7 m/s`)와 누적 `4.32 s`의 긴 WEZ 포착 및 각도 우세($J_\lambda = 83.9$)를 유지했으나, 단발 연속 2초 유지 조건에는 미달해 60초 무승부로 종료된다.

---

## 5. 시각화 재현 명령

아래 명령으로 8개 PNG/GIF 시각 자료(`docs/img/wvr_bfm/*.{png,gif}`)를 동일 시드로 재현할 수 있다:

```bash
uv run --no-project --with numpy --with matplotlib --with pillow python experiments/wvr_bfm_lab/render_visuals.py
```

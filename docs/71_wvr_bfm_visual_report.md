# WVR 공중교전 시각 보고서 — 규칙 기반 BFM vs 강화학습(PPO · TRPO · SAC)

- **작성일**: 2026-12-29
- **대상 모델**: 장세아(2012) 원문 확정 11상태 5-DoF F-16 (`jang_2012`, `DEC-144`, [67_dof5_f16_design.md](67_dof5_f16_design.md)) + M61A1 20mm 기총 WEZ (`500–3,000 ft`, 반각 `2°`/`5°`)
- **관련 문서**: [F-16 BFM/WVR 문헌](68_f16_bfm_wvr_research.md), [DARPA ACE 조사](69_darpa_ace_research.md), [다기종 BFM 교범 비교](70_aircraft_bfm_manuals.md)

---

## 1. 한눈에 보는 WVR 공중교전 현황 요약

| 단계 | 범위 및 핵심 산출물 | 현황 |
| :--- | :--- | :---: |
| **1단계 (실험실 기초)** | 장세아(2012) 11상태 5-DoF F-16 동역학, M61A1 기총 WEZ, 4-상태 FSM + BT 규칙 기반 조종사(`RuleBasedBfmPilot`), Hard Deck RTA (`experiments/wvr_bfm_lab/`) | **완료** (`6c80ae2`) |
| **2단계 (강화학습)** | 순수 NumPy(PyTorch 무의존) **PPO · TRPO · SAC** 3단계 커리큘럼 + Self-Play 학습 및 ~45 KB 경량 `.npz` 정책(`bfm_{ppo,trpo,sac}_jang2012.npz`) | **완료** (`89c4ba6`, `6f3d6dd`) |
| **3단계 (본체 편입)** | C++ WP2 `Dof5F16Model`(`IMP-DYN-014`) · WP8 `gun_20mm`(`IMP-PAY-014`) · WP7 스키마(`IMP-SCN-018`) 완료 / Python `dof5_f16` FA · `bfm_rule`/`bfm_rl` MA 실스택 E2E 통합 진행 | **3단계-A 완료 / 3단계-B 진행** |

### 5종 정책 공정 비교 (`jang_2012`, Neutral 중립 배치 · 4종 적기 평균 · 60 s · Hard Deck `304.8 m`)

| 정책 | 학습 스텝 / 체크포인트 | 승수 (4종 적기) | 평균 WEZ 체류 | 평균 각도 지수 $J_\lambda$ | 최저 고도 (Hard Deck 침범) |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Random** (기준선) | 미학습 | `0 / 4` | `0.00 s` | `53.2` | `1,808 m` (0건) |
| **RuleBFM** (규칙 FSM+BT) | 결정론적 교범 규칙 | `3 / 4` | `1.52 s` | `74.3` | `2,719 m` (0건) |
| **PPO** (On-Policy Clip) | `142,685` 스텝 / `45.0 KB` | **`3 / 4`** | `1.94 s` | `79.5` | `2,816 m` (0건) |
| **TRPO** (On-Policy KL) | `143,141` 스텝 / `45.1 KB` | `2 / 4` | `2.13 s` | **`85.9`** | `2,103 m` (0건) |
| **SAC** (Off-Policy MaxEnt) | `142,141` 스텝 / `44.5 KB` | `1 / 4` | **`5.19 s`** | `76.3` | `2,531 m` (0건) |

![5종 종합 비교](img/wvr_bfm/algo_summary_5way.png)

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
| **PPO** | On-Policy | Clipped Surrogate 목적함수 + GAE | 학습 안정성·승률(`3/4`)과 속도(`224.6 s`) 균형 최우수 |
| **TRPO** | On-Policy | 2차 근사 KL 발산 신뢰영역(Conjugate Gradient + Line Search) | 보수적·단조적 정책 개선으로 최고 평균 각도 지수($J_\lambda = 85.9$) 달성 |
| **SAC** | Off-Policy | Twin-Q 크리틱 + 자동 온도($\alpha$) 최대 엔트로피 탐색 | 리플레이 버퍼 기반 광범위 탐색으로 최고 WEZ 체류(`5.19 s`) 및 규칙 BFM 역전 능력 확보 |

---

## 3. 학습 전(0%) · 중간(50%) · 후(100%) 거동 향상 비교

![학습 전/중/후 3x3 궤적 비교](img/wvr_bfm/progression_before_mid_after.png)

![SAC 학습 전/중/후 동시 교전 애니메이션](img/wvr_bfm/progression_sac_anim.gif)

![알고리즘별 학습 곡선](img/wvr_bfm/learning_curves_ppo_trpo_sac.png)

- **학습 전 (0% — 초기 무작위 정책)**: 적기 방향과 무관하게 비효율적 선회·이탈을 반복하며 WEZ 진입 `0.00 s`, 평균 $J_\lambda \approx 53$ 수준에 머문다(단, Hard Deck RTA가 항상 개입해 지면 충돌은 0건 유지).
- **학습 중간 (50% — Phase 1→2 전환기)**: 상대 방위각(`rel_az`)·고각(`rel_el`) 추종이 형성되어 적기 후방 6시 접근과 기초 각도 우세($J_\lambda$ 상승)가 나타나지만, 고속 접근 시 오버슈트 억제와 지속 조준이 아직 불안정하다.
- **학습 후 (100% — Phase 3 Self-Play 완료)**: 코너 속도 영역에서 공격적 선회율 유지, 오버슈트 억제, 안정적인 기총 WEZ 진입·지속 사격(2초 이상 유지 격추) 및 중립/불리 구도에서의 역전 기동을 일관되게 수행한다.

---

## 4. 알고리즘별 1:1 교전 영상(GIF) 비교

### 4.1 RuleBFM vs 선회 적기 (`battle_rule_vs_orbit.gif`)

![RuleBFM vs Orbit](img/wvr_bfm/battle_rule_vs_orbit.gif)

- **실측 결과**: **BLUE(RuleBFM) 승** (`red_killed`, `31.8 s`, BLUE WEZ `2.02 s` vs RED `0.00 s`, $J_\lambda$: `96.7` vs `4.0`).
- **관전 포인트**: `Lag Pursuit`으로 선회 안쪽 접근률을 제어한 뒤 `Lead Pursuit`으로 매끄럽게 전환해 적기 6시 후방을 거의 완벽하게 유지하며 격추한다.

### 4.2 SAC vs RuleBFM (`battle_sac_vs_rule.gif`)

![SAC vs RuleBFM](img/wvr_bfm/battle_sac_vs_rule.gif)

- **실측 결과**: **BLUE(SAC) 승** (`red_killed`, `32.8 s`, BLUE WEZ `2.64 s` vs RED `0.00 s`, $J_\lambda$: `70.4` vs `37.3`).
- **관전 포인트**: 중립 구도에서 규칙 기반 BFM 조종사를 상대로 엔트로피 탐색으로 습득한 비정형 고기동 선회를 펼쳐 단기간에 WEZ에 포착·격추한다.

### 4.3 TRPO vs 회피 선회 적기 (`battle_trpo_vs_evasive.gif`)

![TRPO vs Evasive](img/wvr_bfm/battle_trpo_vs_evasive.gif)

- **실측 결과**: **BLUE(TRPO) 승** (`red_killed`, `54.9 s`, BLUE WEZ `3.82 s` vs RED `0.00 s`, $J_\lambda$: `81.4` vs `22.1`).
- **관전 포인트**: 불규칙 회피 선회하는 적기를 상대로 KL 신뢰영역 기반의 안정적 에너지·각도 우세($J_\lambda = 81.4$)를 지속 유지하며 누적 WEZ 사격으로 격추한다.

### 4.4 PPO vs RuleBFM (`battle_ppo_vs_rule.gif`)

![PPO vs RuleBFM](img/wvr_bfm/battle_ppo_vs_rule.gif)

- **실측 결과**: **BLUE(PPO) 승** (`red_killed`, `40.5 s`, BLUE WEZ `2.20 s` vs RED `0.00 s`, $J_\lambda$: `76.9` vs `30.3`).
- **관전 포인트**: 중립 교차 후 불필요한 고도 손실 없이 2-Circle 선회율 우위를 점해 규칙 기반 BFM 조종사의 후방을 장악하고 격추한다.

---

## 5. 시각화 재현 명령

아래 명령으로 8개 PNG/GIF 시각 자료(`docs/img/wvr_bfm/*.{png,gif}`)를 동일 시드로 재현할 수 있다:

```bash
uv run --no-project --with numpy --with matplotlib --with pillow python experiments/wvr_bfm_lab/render_visuals.py
```

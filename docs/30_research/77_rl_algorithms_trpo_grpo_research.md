# 강화학습 알고리즘 비교 리서치: TRPO · GRPO · FastTD3 · FastSAC · FlashSAC (vs PPO · SAC · MAPPO · HAPPO) 및 `SwarmFlSim` 적용성 판단

- **작성일**: 2026-12-31
- **대상 시스템**: `SwarmFlSim` (계약 `0.31.0`, 5-DoF Wind-Quaternion 다기종 · 6-DoF Aerosonde · 300기 군집 · A-GRA L1 경계 `DEC-013`)
- **목적**: 기존 `SwarmFlSim`에서 활용한 **PPO · SAC · MAPPO** 및 1:1 **TRPO**를 포함하여, 신뢰영역 기반 **TRPO / HATRPO**, Critic-free 그룹 상대 최적화 **GRPO**, 그리고 최신 단일 GPU 초고속 Off-Policy 계열(**FastTD3 · FastSAC · FlashSAC**)의 이론·수식·확장 문헌을 비교·정리하고, **① 1:1 WVR 근접공중교전, ② 2:2/4:4 다대다 ACM, ③ 편대·대규모 군집(10~300기)** 도메인별 적용 적합성과 실행 로드맵을 판단한다.
- **보안·비과장 원칙 (`DEC-093`, `DEC-114`, `RC-06`)**: 공개 배포(Distribution A) 학술 문헌(arXiv·ICML·ICLR·NeurIPS·JMLR)과 본 저장소 실측 데이터([`docs/71`](../40_reports/71_wvr_bfm_visual_report.md), [`docs/75`](../40_reports/75_monte_carlo_validation_report.md))만을 근거로 사용한다.

---

## 1. 알고리즘 핵심 수식 및 구조 비교 (PPO · SAC · TRPO · GRPO)

### 1.1 핵심 목적함수 및 업데이트 메커니즘

1. **TRPO (Trust Region Policy Optimization, Schulman et al. 2015, `arXiv:1502.05477`)**
   - 정책 변화량을 평균 KL 발산 제약 $\delta$ 안으로 엄격히 제한해 **단조 정책 개선(Monotonic Improvement)**을 이론적으로 보장한다:
     $$
     \max_{\theta}\; \mathbb{E}_t\!\left[\frac{\pi_\theta(a_t \mid s_t)}{\pi_{\theta_{\text{old}}}(a_t \mid s_t)}\,\hat{A}_t\right]
     \quad\text{s.t.}\quad
     \mathbb{E}_t\!\left[D_{\mathrm{KL}}\!\left(\pi_{\theta_{\text{old}}}(\cdot \mid s_t)\,\|\,\pi_\theta(\cdot \mid s_t)\right)\right] \le \delta
     $$
   - 2차 근사(Fisher Information Matrix $H$)와 **공액기울기(Conjugate Gradient, CG) + Fisher-Vector Product(FVP) + 백트래킹 Line Search**로 자연 경사 스텝을 계산한다.

2. **PPO (Proximal Policy Optimization, Schulman et al. 2017, `arXiv:1707.06347`)**
   - TRPO의 2차 제약 최적화를 확률비 $r_t(\theta) = \frac{\pi_\theta(a_t \mid s_t)}{\pi_{\theta_{\text{old}}}(a_t \mid s_t)}$의 **1차 클리핑(Clipped Surrogate)**으로 근사해 구현·병렬화를 단순화한다:
     $$
     \mathcal{L}^{\text{CLIP}}(\theta) = \mathbb{E}_t\!\left[\min\!\Big(r_t(\theta)\,\hat{A}_t,\;\operatorname{clip}\!\big(r_t(\theta),\,1-\epsilon,\,1+\epsilon\big)\,\hat{A}_t\Big)\right]
     $$

3. **SAC (Soft Actor-Critic, Haarnoja et al. 2018, `arXiv:1801.01290`)**
   - Off-policy 리플레이 버퍼 + **Twin-Q Critic** + 자동 온도($\alpha$) **최대 엔트로피(Maximum Entropy)** 목적함수로 높은 샘플 효율과 탐색성을 확보한다:
     $$
     J(\pi) = \sum_{t} \mathbb{E}_{(s_t, a_t) \sim \rho_\pi}\!\Big[r(s_t, a_t) + \alpha\,\mathcal{H}\!\big(\pi(\cdot \mid s_t)\big)\Big]
     $$

4. **GRPO (Group Relative Policy Optimization, Shao et al. 2024, `arXiv:2402.03300`; DeepSeek-R1 2025, `arXiv:2501.12948`)**
   - PPO에서 **Value/Critic 네트워크를 완전히 제거(Critic-free)**하고, 동일 초기 상태(또는 프롬프트) $q$에서 정책 $\pi_{\theta_{\text{old}}}$로 **$G$개의 독립 롤아웃 $\{o_1, \dots, o_G\}$**을 병렬 샘플링한 뒤, 그룹 내 상대 정규화로 이득(Advantage)을 직접 추정한다:
     $$
     \hat{A}_i = \frac{r_i - \operatorname{mean}(\{r_1, \dots, r_G\})}{\operatorname{std}(\{r_1, \dots, r_G\}) + \varepsilon}
     $$
   - PPO 클리핑 목적함수에 기준 정책 $\pi_{\text{ref}}$에 대한 명시적 **KL 정규화 항** $-\beta\,D_{\mathrm{KL}}(\pi_\theta \,\|\, \pi_{\text{ref}})$을 더해 정책 붕괴·망각을 억제한다:
     $$
     \mathcal{L}^{\text{GRPO}}(\theta) = \frac{1}{G}\sum_{i=1}^{G}\frac{1}{|o_i|}\sum_{t=1}^{|o_i|}\!\left[\min\!\big(r_{i,t}(\theta)\hat{A}_i,\;\operatorname{clip}(r_{i,t}(\theta), 1-\epsilon, 1+\epsilon)\hat{A}_i\big) - \beta\,D_{\mathrm{KL}}(\pi_\theta \,\|\, \pi_{\text{ref}})\right]
     $$

### 1.2 아키텍처 구조 비교

```mermaid
flowchart LR
    subgraph ON_CRITIC["On-Policy + Critic (PPO / TRPO)"]
        E1["환경 롤아웃"] --> C1["Critic V(s) + GAE"]
        C1 --> U1["PPO: 1차 Clipping<br/>TRPO: CG + FVP + Line Search"]
    end
    subgraph OFF_CRITIC["Off-Policy + Twin-Q (SAC)"]
        E2["환경 롤아웃"] --> RB["Replay Buffer"]
        RB --> C2["Twin-Q + 자동 엔트로피 α"]
        C2 --> U2["Reparameterized Actor 갱신"]
    end
    subgraph CRITIC_FREE["Critic-Free Group Rollout (GRPO)"]
        S0["동일 초기 상태 s_0<br/>(결정론적 시드 고정)"] --> G["G개 병렬 롤아웃<br/>{τ_1, ..., τ_G}"]
        G --> NORM["그룹 상대 정규화<br/>A_i = (r_i - μ_G) / (σ_G + ε)"]
        NORM --> U3["Clipped Surrogate +<br/>β·KL(π_θ || π_ref)"]
    end
```

### 1.3 5대 알고리즘 계열 특성 비교표

| 비교 항목 | **PPO** | **SAC (기존)** | **TRPO** | **GRPO** | **FastTD3 / FastSAC / FlashSAC** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **학습 유형** | On-Policy | Off-Policy | On-Policy | On-Policy (Group Rollout) | **고속 병렬 Off-Policy** |
| **Critic(가치함수)** | 필요 ($V_\phi(s)$ + GAE) | 필요 (Twin $Q$) | 필요 ($V_\phi(s)$ + GAE) | **불필요 (Critic-free)** | **Distributional C51 Critic** (또는 Norm-Bounded Twin-Q) |
| **안정화 제약** | 1차 확률비 Clipping ($\epsilon$) | 엔트로피($\alpha$) + Target Q | **2차 KL 신뢰영역 (CG+FVP)** | Clipping + **$\pi_{\text{ref}}$ KL 제약** | **대형 배치 + 저 UTD + Weight/Feature/Grad Norm 유계** |
| **샘플 효율** | 중간 | 높음 (Self-Play 버퍼 오염 주의) | 낮음~중간 | 낮음~중간 ($G$배 롤아웃) | **매우 높음** (수천 병렬 환경 + 대형 배치) |
| **하이퍼파라미터 민감도** | 낮음~중간 | 중간 | **매우 낮음** | 낮음 ($G, \beta$ 중심) | 낮음~중간 (배치·UTD·Norm 제약으로 안정화) |
| **업데이트 계산 비용** | 낮음 | 중간 (고 UTD) | 높음 (CG 10–15회) | 낮음 (Critic 제거) | **매우 낮음 (단일 GPU 분 단위 수렴)** |
| **희소 보상 / 파인튜닝** | Critic 분산 큼 | 밀집 보상 유리 | 안정적이나 Critic 의존 | **매우 강함** | 밀집/최소주의 보상 + 강한 DR에 강함 |
| **다중 에이전트 확장** | MAPPO / HAPPO | HASAC | HATRPO | MA-GRPO / $M^2\text{GRPO}$ | 고정/혼합 상대 풀 기반 1v1·단일 주체 강점 (CTDE 확장 초기) |

---

## 2. TRPO 심층 분석 및 `SwarmFlSim` 현황

### 2.1 고-G 5-DoF 공중전에서의 강점과 `SwarmFlSim` 실측
- **정책 붕괴 억제 및 Self-Play 망각 최소**: 5-DoF F-16 WVR 공중전은 고받음각 실속($V < 50\ \mathrm{m/s}$)·Hard Deck 추락·$9g$ 급선회 등 비선형 임계점이 촘촘해, 1차 경사 스텝이 과도하면 정책이 한 번에 붕괴(collapse)하기 쉽다. TRPO는 KL 발산 상한 $\delta$와 Line Search로 매 갱신의 정책 변화 폭을 수학적으로 제한한다.
- **`SwarmFlSim` 구현·검증 현황 (`bfm_rl`, `DEC-144`)**:
  - `SwarmFlSim`은 이미 순수 NumPy 추론용 **`bfm_trpo_jang2012.npz`**를 본체(`algorithms/`)에 편입·실스택 검증(`TC-QA-247`)했다.
  - 7대진 무잡음 비교([`docs/71`](../40_reports/71_wvr_bfm_visual_report.md))에서 **TRPO는 RL 3종 중 1위**(`3/7`승, 평균 WEZ `1.29 s`, 각도 지수 $J_\lambda = 89.1$)를 기록했고, Phase 3 Self-Play 이후 기준 상대기 망각 폭도 가장 작았다(`Mid 4/7 → After 3/7`; 반면 `PPO 6→1/7`, `SAC 7→2/7`).
  - `N = 1,000` 항법 잡음($\sigma_{\text{pos}} = 10\ \mathrm{m}$) 몬테카를로([`docs/75`](../40_reports/75_monte_carlo_validation_report.md))에서도 TRPO는 생존률 `99.8%`·최장 WEZ 체류(`38.89 ± 14.32 s`)를 유지했다(단, 무잡음 학습으로 인한 정밀 조준 도메인 갭은 PPO/SAC와 공통 과제).

### 2.2 다기체 확장(**HATRPO**, Kuba et al. 2022, `arXiv:2109.11251`)의 이론과 한계
- **장점**: Kuba et al.(ICLR 2022) 및 Zhong et al.(JMLR 2024, `arXiv:2304.09870`)은 **다중 에이전트 이득 분해 보조정리(Multi-Agent Advantage Decomposition)**와 **순차 정책 업데이트(Sequential Update)**를 도입해, 파라미터를 공유하지 않는 **이기종(Heterogeneous) 다기체(예: F-16 + F/A-18 + F-15)**에서도 공동 정책의 단조 개선을 이론적으로 증명했다(**HATRPO / HAPPO**).
- **계산량 한계**: HATRPO는 에이전트 $n$대마다 개별 Fisher-Vector Product + CG + Line Search를 순차 수행해야 하므로, **2:2~4:4**까지는 실용적이나 **10기 이상 군집**에서는 1차 근사인 **HAPPO** 대비 업데이트 비용이 급증한다. LAG 벤치마크(Cao 2025, `arXiv:2506.14164`)에서도 동적 미사일 공중전 다기체 주력으로 **HAPPO**가 가장 안정적인 실용 대안으로 확인되었다.

---

## 3. GRPO 심층 분석 — 연속 제어 · 항공우주 적용 가능성과 한계

### 3.1 왜 GRPO가 `SwarmFlSim`과 구조적으로 잘 맞는가?
원래 LLM 추론(DeepSeekMath / DeepSeek-R1)에서 제안된 GRPO는 **동일 입력에서 $G$개 궤적을 생성해 최종 결과(정답/보상)의 상대 순위로 정책을 갱신**한다. `SwarmFlSim`은 이 전제를 물리 시뮬레이션에서 100% 충족하는 희귀한 특성을 가진다:
1. **결정론적 시드 리셋(`lockstep` / `WvrBfmEnv`)**: 동일 초기 교전 기하 $s_0$(고도·속도·Aspect·초기 교란 시드 고정)에서 $G = 8\text{–}16$개 병렬 워커가 확률적 정책 $\pi_{\theta_{\text{old}}}(\cdot \mid s)$로 서로 다른 기동 궤적을 생성하고, **동일 난이도의 공정한 그룹 비교**로 $\hat{A}_i$를 계산할 수 있다.
2. **Critic 과적합·부트스트랩 불안정 제거**: WVR 공중전은 고기동·고비선형·Self-Play 비정상성 때문에 Critic $V_\phi(s)$의 가치 추정 오차가 Actor를 흔드는 경우가 잦다. GRPO는 Critic을 제거해 메모리·연산을 절감하고, **희소 종료 보상(격추 +1 / 피격 -1 / 무승부 0)**만으로 파인튜닝할 때 특히 강하다.
3. **$\pi_{\text{ref}}$ KL 정규화로 Self-Play 망각 억제**: 기준 정책 $\pi_{\text{ref}}$(예: Mid 50% 체크포인트 또는 규칙 모방 정책)에 대한 KL 페널티 $-\beta D_{\mathrm{KL}}(\pi_\theta \,\|\, \pi_{\text{ref}})$를 두면, `docs/71`에서 관측된 Self-Play 망각(`6/7 → 1/7`)을 직접 억제할 수 있다.

### 3.2 연속 제어·항공우주 적용 시 3대 기술적 장벽 및 최신 문헌 해법 (2025–2026)

최근 연속 제어·로보틱스·다중 에이전트 GRPO 확장 연구(Khanda et al. 2025 `arXiv:2507.19555`; Girgis et al. 2026 Constrained GRPO; $M^2\text{GRPO}$ 2026 `arXiv:2604.19404`)는 다음 3대 장벽과 해법을 제시한다:

| 장벽 | 공중전(50 Hz · 90 s = 4,500 스텝)에서의 문제 | 검증된 해법 (연속 제어 GRPO 적용안) |
| :--- | :--- | :--- |
| **① 시간적 신용 할당(Temporal Credit Assignment) 약화** | 원형 GRPO는 에피소드 종료 보상 $r_i$ 하나로 4,500개 스텝 전체에 동일 $\hat{A}_i$를 부여 → 초반 좋은 기동과 후반 실수를 구분 못함 | **구간(Chunk)/시간 인덱스별 그룹 정규화**: 궤적을 $K$초(예: 5 s) 구간 또는 각 시각 $t$의 할인 누적 보상 $R_{i,t} = \sum_{k \ge t}\gamma^{k-t} r_{i,k}$으로 그룹 정규화(`GR2PO` / 상태 인식 Advantage, `arXiv:2507.19555`) |
| **② 동일 초기 상태 $G$배 롤아웃 비용** | 매 업데이트마다 $G$배 시뮬레이션 필요 → 순수 바닥부터(from-scratch) 5-DoF 비행 제어 학습 시 수렴 느림 | **2단계 하이브리드**: 1단계(기본 비행·추격)는 **PPO/TRPO** 또는 규칙 모방(BC)으로 빠르게 확보하고, 2단계(**희소 격추·잡음 강건성 파인튜닝**)에만 GRPO 적용 |
| **③ 다기체 무임승차(Lazy Agent) 및 안전 제약** | 2:2/4:4에서 팀 보상만 그룹 정규화하면 기여도 낮은 기체도 양(+)의 이득을 받으며, MAC/Hard Deck 위반이 보상에 희석됨 | **개별+팀 혼합 보상**($r_i = w_{\text{ind}} r_i^{\text{ind}} + w_{\text{team}} r^{\text{team}}$, `arXiv:2604.19404`) + **Lagrangian 제약 GRPO**(Girgis et al. 2026) 및 **CBF-QP RTA 안전 래퍼** 결합 |

---

## 4. 고속 Off-Policy 계열 심층 분석: FastTD3 · FastSAC · FlashSAC

기존 Off-Policy(SAC·TD3)는 샘플 효율은 높지만 **높은 UTD(Update-To-Data) 비율과 작은 배치** 때문에 병렬 시뮬레이터에서 PPO 대비 벽시계 학습 속도가 느리고, 고차원·강한 Domain Randomization(DR) 환경에서 Critic 부트스트랩 오차가 발산하는 한계가 있었다. 2025–2026년 발표된 **FastTD3 · FastSAC · FlashSAC**는 이 병목을 정면으로 돌파해 **단일 GPU에서 수 시간~15분 만에 고차원 Sim-to-Real 제어 정책을 수렴**시킨다.

### 4.1 기존 SAC/TD3 대비 수십 배 빠른 4대 핵심 메커니즘

1. **대규모 병렬 롤아웃(Massively Parallel Simulation)**: 수백~수천 개 벡터화 환경(IsaacLab·MuJoCo Playground·PyTorch GPU 배치 물리 등)에서 초당 수만~수십만 트랜지션을 수집해 데이터 다양성을 극대화한다.
2. **대형 배치 + 저 UTD(Update-To-Data) 스케일링**: 매 스텝 작은 배치로 수차례 업데이트하던 기존 관행을 깨고, **큰 배치 크기 + 낮은 그래디언트 업데이트 빈도**로 전환해 GPU 연산 효율을 높이고 Critic 과적합을 줄인다.
3. **Distributional Critic (C51 카테고리형 가치 분포)**: 스칼라 Q값 대신 가치 분포(C51)를 예측해, 강한 DR과 고차원 비선형 동역학에서 발생하는 가치 추정 분산·발산을 억제한다(FastTD3 · FastSAC).
4. **명시적 노름 유계(Bounded Weight / Feature / Gradient Norms)**: **FlashSAC**(`arXiv:2604.04539`)은 지도학습 스케일링 법칙에 착안해 모델 용량과 데이터 처리량을 늘리는 대신, **가중치·피처·그래디언트 노름을 명시적으로 유계(bound)**해 다양한 리플레이 데이터에서 Critic 부트스트랩 오차가 누적·폭주하는 현상을 구조적으로 차단한다.

### 4.2 FastTD3 · FastSAC · FlashSAC 3종 비교

| 알고리즘 | 원전 (저자·연도·arXiv) | 핵심 레시피 | 대표 실증 성과 | 강점 및 특징 |
| :--- | :--- | :--- | :--- | :--- |
| **FastTD3** | Seo et al. (2025, UC Berkeley)<br/>`arXiv:2505.22642` | 병렬 시뮬레이션 + 대형 배치 + **Distributional C51 Critic** + TD3 하이퍼파라미터 정합 | 단일 A100 `< 3시간` HumanoidBench 정복; Booster T1 **최초 Off-Policy 실물 휴머노이드 Sim-to-Real** | 구현이 매우 단순(결정론적 Actor + 탐험 노이즈), 안정적 수렴 |
| **FastSAC** | Seo et al. (2025, Amazon FAR)<br/>`arXiv:2512.01996` | 수천 개 병렬 환경 + **FastSAC/FastTD3 레시피** + 최소주의 보상 + 강한 DR | **단일 RTX 4090 15분 만에** Unitree G1·Booster T1 Sim-to-Real 보행 학습 | 최대 엔트로피 탐험 + 강한 DR(동역학·외란·지형 교란) 내성 탁월 |
| **FlashSAC** | Kim, Lee et al. (2026, KAIST·Holiday Robotics 등)<br/>`arXiv:2604.04539` | 저 UTD + 대형 모델/데이터 처리량 + **Weight · Feature · Gradient Norm 명시적 유계** | 10개 시뮬레이터 **60+ 과제**에서 PPO 및 기존 Off-Policy 압도, 휴머노이드 분 단위 수렴 | 부트스트랩 오차 누적 억제, 고차원 연속 제어에서 최고 점근 성능·안정성 |

### 4.3 `SwarmFlSim` 적용성 판단 (1:1 WVR DR vs 다대다 Self-Play)

1. **1:1 WVR 광역 DR 재학습 — 매우 유망 (단, GPU 벡터화 5-DoF 환경 전제)**:
   - 기존 `SwarmFlSim`의 `1v1_bfm_rl_sac`는 무잡음 환경 학습 + 소규모 배치로 인해 `N=1,000` 잡음 몬테카를로에서 승률 `0.2%`에 그쳤다([`docs/75`](../40_reports/75_monte_carlo_validation_report.md)).
   - **FastSAC / FlashSAC / FastTD3**는 강한 DR(항법 잡음 $\sigma_{\text{pos}} \in [0, 15]\ \mathrm{m}$ + 초기 기하·기종 파라미터 교란) 하에서도 **단일 RTX 4070 GPU에서 수십 분 내** 고성능 정책을 수렴시킬 수 있는 강력한 Off-Policy 대안이다.
   - **핵심 전제 조건**: 이 알고리즘들의 속도 우위는 **수백~수천 개 병렬 롤아웃 처리량**에서 나오므로, 현재 CPU 스칼라 루프 기반 `WvrBfmEnv`를 **PyTorch GPU 텐서 벡터화 5-DoF 환경(예: 512~2,048 병렬 에피소드)**으로 이식해야 본래의 수십 배 가속 효과를 온전히 얻을 수 있다.
2. **다대다(2:2/4:4) Self-Play 및 편대/군집 — 비정상성(Non-stationarity) 한계 및 해법**:
   - **한계**: Off-Policy 리플레이 버퍼는 과거 상대 정책이 생성한 트랜지션을 장기간 보관하므로, 상대방이 계속 변하는 **순수 Self-Play**나 **다대다 MARL(2:2/4:4)**에서는 버퍼 내 Q값 타깃이 구시대의 상대 정책에 오염(Non-stationarity)되어 성능이 흔들릴 수 있다(Cao 2025 `arXiv:2506.14164`에서 HASAC이 동적 미사일 교전에서 HAPPO 대비 열위한 동일 원인).
   - **해법**: ① **1:1 고정/혼합 상대 풀(RuleBFM + 고정 체크포인트 리그)** 대상 학습에는 FastSAC/FlashSAC/FastTD3를 적극 활용하고, ② Self-Play 단계에서는 **짧은 리플레이 버퍼 윈도우(FIFO 용량 축소)** 또는 **On-Policy(PPO/HAPPO) + GRPO 파인튜닝**으로 전환하는 하이브리드가 합리적이다.

---

## 5. 도메인별 적용 적합성 최종 판정 매트릭스

> 판정 기준: **권장**(주력 채택), **조건부**(특정 단계·역할에 한정 적용), **비권장**(타 대안 대비 열위).

| 도메인 | 알고리즘 | 적합도 | 권장 역할 | 선정 근거 (`SwarmFlSim` 실측 + 공개 문헌) |
| :--- | :--- | :---: | :--- | :--- |
| **① 1:1 WVR 근접공중교전**<br/>(`dof5_f16`, 기총 WEZ) | **PPO** | **권장** | 바닥부터 학습 + 광역 DR 주력 | 구현 단순, GPU 벡터화 고속, 잡음 DR·PFSP와 결합 시 가장 균형 잡힌 주력 기준선 |
| | **TRPO** | **권장** | 고-G 안정 학습 / Self-Play 망각 억제 | `SwarmFlSim` RL 1위(`3/7`, $J_\lambda=89.1$, 최장 WEZ `38.9 s`), KL 신뢰영역으로 정책 붕괴·망각 최소 |
| | **FastSAC / FlashSAC / FastTD3** | **권장 (조건: GPU 벡터 환경)** | **강한 DR 고속 Off-Policy 학습** (고정/리그 상대 풀) | 단일 GPU 분 단위 수렴 + 강한 DR 내성(`2505.22642`, `2512.01996`, `2604.04539`); PyTorch 벡터화 5-DoF 결합 시 기존 SAC 한계 돌파 |
| | **GRPO** | **조건부 (유망)** | **희소 격추 보상 파인튜닝** (Post-training) | 동일 시드 $G$개 병렬 롤아웃 + $\pi_{\text{ref}}$ KL 제약이 `WvrBfmEnv`와 완벽 정합; PPO/TRPO/FastSAC 이후 격추 전환율 파인튜닝에 최적 |
| | **SAC (기존 소규모)** | **비권장 → 대체** | — | 느린 수렴·Self-Play 버퍼 오염·잡음 하 승률 0.2% → **FastSAC / FlashSAC**로 대체 권장 |
| **② 2:2 · 4:4 다대다 WVR ACM**<br/>(협동 편대 교전) | **MAPPO** | **권장** | 동종(Homogeneous) CTDE 주력 | `SwarmFlSim` 본체 편입 완료(`mappo_2v2`/`4v4`), 파라미터 공유로 빠른 수렴; 단 **DR + CBF RTA 필수** |
| | **HAPPO** | **권장** | **이기종(F-16+F/A-18+F-15) 다대다 주력** | 순차 업데이트로 이기종 단조 개선 보장(`arXiv:2109.11251`, `2304.09870`), LAG 미사일 공중전 최우수(`arXiv:2506.14164`) |
| | **HATRPO** | **조건부** | 2:2 이기종 고정밀 이론 기준선 | 단조 개선 가장 강하나 에이전트별 CG/FVP 비용이 커 4:4 이상에서는 HAPPO 대비 비효율 |
| | **FastSAC / FlashSAC (MARL)** | **조건부** | 고정 적기 편대 대상 고속 학습 | 순수 Self-Play 시 버퍼 비정상성 위험 → 고정/혼합 상대 풀 + 짧은 버퍼 윈도우 조건에서만 제한 적용 |
| | **MA-GRPO** | **조건부 (연구)** | 상위 전술/역할 선택기 파인튜닝 | 연속 50 Hz 저수준 제어 직접 학습은 신용 할당·무임승차 한계; **이산/준이산 상위 전술 모드 선택**에는 유망 |
| **③ 편대 비행 · 대규모 군집**<br/>(10~300기: 대형·표적분배·FPV) | **규칙·수식 기반**<br/>(CBBA·ORCA/CBF·ITCG·VFG) | **권장 (주력)** | **저수준 대형·충돌회피·TOT 제어** | `SwarmFlSim` 실증 완료(300기 `1.74×RT`, FPV TOT `0.290 s` 100%, 충돌 0건) — 결정론·해석성·확장성 압도적 |
| | **계층형 RL**<br/>(PPO/HAPPO/GRPO 상위) | **조건부** | **상위 전술 모드·임무 할당 선택** | 300기 개별 50 Hz 연속 제어에 End-to-End RL(TRPO/GRPO/FastSAC 포함)은 **비권장**; 규칙 기반 저수준 위에서 **상위 정책 선택기**로만 결합 권장 |
| | **End-to-End TRPO / GRPO / FastSAC** | **비권장** | — | 대규모 군집($N \ge 10$)에서는 상태 차원 폭발·비정상성·계산량(HATRPO)·신용 할당 약화(GRPO)로 수렴 불가 |

---

## 6. `SwarmFlSim` 적용 로드맵 제안

```mermaid
flowchart LR
    P1["1단계 (단기 · 1:1 WVR)<br/>GPU 벡터 5-DoF + FastSAC/FlashSAC<br/>& GRPO 희소 격추 파인튜닝"] --> P2["2단계 (중기 · 이기종 ACM)<br/>2:2/4:4 HAPPO + DR + CBF RTA<br/>(f16 + fa18 + f15)"]
    P2 --> P3["3단계 (장기 · 대규모 군집)<br/>계층형 상위 전술 선택기<br/>(GRPO/PPO 상위 + 규칙 저수준)"]
```

1. **1단계 — 1:1 WVR 고속 Off-Policy(`FastSAC`/`FlashSAC`) & `GRPO` 파인튜닝 파일럿**:
   - **트랙 1A (`FastSAC` / `FlashSAC` / `FastTD3`)**: `WvrBfmEnv` 5-DoF 동역학을 PyTorch GPU 배치(512~2,048 병렬)로 벡터화하고, 강한 잡음·초기 교란 DR + 고정/혼합 상대 풀(`RuleBFM` + 체크포인트 리그)에서 RTX 4070 단일 GPU 분 단위 수렴을 실증한다.
   - **트랙 1B (`GRPO` 파인튜닝, `train_grpo_wvr.py`)**: DR 학습된 PPO/TRPO/FastSAC 체크포인트를 $\pi_{\text{ref}}$로 고정하고, 동일 초기 시드 $s_0$에서 $G = 8\text{–}16$개 병렬 롤아웃으로 **시간 인덱스별 할인 누적 보상 $R_{i,t}$ 그룹 정규화 + 희소 격추 보상** 파인튜닝을 수행한다.
   - **검증 기준**: 기존 몬테카를로 기준선(`N = 1,000`, `MASTER_SEED = 20261231`, $\sigma_{\text{pos}} = 10\ \mathrm{m}$)에서 전 알고리즘을 동일 조건으로 공정 비교한다.
2. **2단계 — 2:2/4:4 이기종 ACM용 `HAPPO` (및 선택적 `HATRPO` 비교)**:
   - 현재 동종 `MAPPO`를 `f16`+`fa18`+`f15` 이기종 편대로 확장할 때 **HAPPO 순차 업데이트**(`arXiv:2109.11251`) + **CBF-QP RTA 안전 래퍼**(`arXiv:2110.03506`)를 결합해 MAC 0%와 이기종 역할 분업을 동시 달성한다.
3. **3단계 — 대규모 군집(10~300기) 계층형 하이브리드**:
   - 저수준 비행·대형·충돌회피·TOT는 기존 검증된 수식/규칙(`hybrid_flocking`, `cbba_strike`, `fpv_swarm_doctrine`)을 유지하고, 상위 분대 전술 전환(Skate vs Banzai, 대형 변경, 재밍/기만 타이밍)에만 경량 **GRPO/PPO 정책 선택기**를 얹어 `DEC-013` L1 경계와 `≥ 1.0×RT` 실시간성을 모두 보존한다.

---

## 7. 공개 (Distribution A) 참고 문헌

1. **John Schulman, Sergey Levine, Pieter Abbeel, Michael Jordan, & Philipp Moritz** (2015). "Trust Region Policy Optimization." *Proceedings of ICML 2015* / `arXiv:1502.05477`.
2. **John Schulman, Filip Wolski, Prafulla Dhariwal, Alec Radford, & Oleg Klimov** (2017). "Proximal Policy Optimization Algorithms." `arXiv:1707.06347`.
3. **Tuomas Haarnoja, Aurick Zhou, Pieter Abbeel, & Sergey Levine** (2018). "Soft Actor-Critic: Off-Policy Maximum Entropy Deep Reinforcement Learning with a Stochastic Actor." *Proceedings of ICML 2018* / `arXiv:1801.01290`.
4. **Chao Yu, Akash Velu, Eugene Vinitsky, Jiaxuan Gao, Yu Wang, Alexandre Bayen, & Yi Wu** (2022). "The Surprising Effectiveness of PPO in Cooperative, Multi-Agent Games." *NeurIPS 2022* / `arXiv:2103.01955`.
5. **Jakub Grudzien Kuba, Ruiqing Chen, Muning Wen, Ying Wen, Fanglei Sun, Jun Wang, & Yaodong Yang** (2022). "Trust Region Policy Optimisation in Multi-Agent Reinforcement Learning (HATRPO & HAPPO)." *ICLR 2022* / `arXiv:2109.11251`.
6. **Yifan Zhong, Jakub Grudzien Kuba, Xidong Feng, Siyi Hu, Jiaming Ji, & Yaodong Yang** (2024). "Heterogeneous-Agent Reinforcement Learning (HARL / HAML)." *Journal of Machine Learning Research (JMLR)* / `arXiv:2304.09870`.
7. **Zhihong Shao, Peiyi Wang, Qihao Zhu, Runxin Xu, Junxiao Song, et al.** (2024). "DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models (GRPO)." `arXiv:2402.03300`.
8. **DeepSeek-AI** (2025). "DeepSeek-R1: Incentivizing Reasoning Capability in LLMs via Reinforcement Learning." `arXiv:2501.12948`.
9. **Rajat Khanda et al.** (2025). "Extending Group Relative Policy Optimization to Continuous Control: A Theoretical Framework for Robotic Reinforcement Learning." `arXiv:2507.19555`.
10. **Roger Girgis et al.** (2026, Mila). "Constrained Group Relative Policy Optimization." (Lagrangian safety-constrained GRPO for continuous robotics control).
11. **$M^2\text{GRPO}$ Authors** (2026). "Mamba-based Multi-Agent Group Relative Policy Optimization for Biomimetic Underwater Robots Pursuit." `arXiv:2604.19404`.
12. **Younggyo Seo, Carmelo Sferrazza, Haoran Geng, Michal Nauman, Zhao-Heng Yin, & Pieter Abbeel** (2025, UC Berkeley). "FastTD3: Simple, Fast, and Capable Reinforcement Learning for Humanoid Control." `arXiv:2505.22642`.
13. **Younggyo Seo, Carmelo Sferrazza, Juyue Chen, Guanya Shi, Rocky Duan, & Pieter Abbeel** (2025, Amazon FAR). "Learning Sim-to-Real Humanoid Locomotion in 15 Minutes (FastSAC & FastTD3)." `arXiv:2512.01996`.
14. **Donghu Kim, Youngdo Lee, Minho Park, Kinam Kim, I Made Aswin Nahendra, Takuma Seno, Sehee Min, Daniel Palenicek, Florian Vogt, Danica Kragic, Jan Peters, Jaegul Choo, & Hojoon Lee** (2026, KAIST·Holiday Robotics·KRAFTON 등). "FlashSAC: Fast and Stable Off-Policy Reinforcement Learning for High-Dimensional Robot Control." `arXiv:2604.04539`.
15. **Hanzhong Cao** (2025). "Light Aircraft Game: Basic Implementation and Training Results Analysis (HAPPO vs HASAC)." `arXiv:2506.14164`.
16. **Kerianne L. Hobbs, Mark L. Mote, Matthew C. L. Abate, Samuel D. Coogan, & Eric M. Feron** (2021/2023). "Run Time Assurance for Safety-Critical Systems: An Introduction to Safety Filtering Approaches for Complex Control Systems." `arXiv:2110.03506` (`AFRL-2021-2407`, Distribution A).
17. **Hojoon Lee et al.** (ICLR 2025). "SimBa: Simplicity Bias for Scaling Up Parameters in Deep Reinforcement Learning." `arXiv:2410.09754`.
18. **Aditya Bhatt et al.** (ICLR 2024). "CrossQ: Batch Normalization in Deep Reinforcement Learning for Greater Sample Efficiency and Simplicity." `arXiv:1902.05605`.
19. **Nicklas Hansen, Hao Su, & Xiaolong Wang** (ICLR 2024). "TD-MPC2: Scalable, Robust World Models for Continuous Control." `arXiv:2310.16828`.
20. **Michal Nauman et al.** (2024). "Bigger, Regularized, Optimistic: scaling for compute and sample-efficient continuous control (BRO)." `arXiv:2405.16158`.
21. **Joshua Achiam, David Held, Aviv Tamar, & Pieter Abbeel** (ICML 2017). "Constrained Policy Optimization (CPO)." `arXiv:1705.10528`.
22. **Richard Cheng, Gábor Orosz, Richard M. Murray, & Joel W. Burdick** (AAAI 2019). "End-to-End Safe Reinforcement Learning through Barrier Functions for Safety-Critical Continuous Control Tasks (RL-CBF)." `arXiv:1903.08792`.
23. **Marc Lanctot et al.** (NeurIPS 2017). "A Unified Game-Theoretic Approach to Multiagent Reinforcement Learning (PSRO)." `arXiv:1711.00832`.
24. **Muning Wen et al.** (NeurIPS 2022). "Multi-Agent Reinforcement Learning is a Sequence Modeling Problem (MAT)." `arXiv:2205.14953`.
25. **Tabish Rashid et al.** (ICML 2018). "QMIX: Monotonic Value Function Factorisation for Deep Multi-Agent Reinforcement Learning." `arXiv:1803.11485`.
26. **Siqi Liu et al.** (ICLR 2022). "NeuPL: Neural Population Learning." `arXiv:2202.07415`.
27. **Ilya Kostrikov, Ashvin Nair, & Sergey Levine** (ICLR 2022). "Offline Reinforcement Learning with Implicit Q-Learning (IQL)." `arXiv:2110.06169`.
28. **Ashish Kumar, Zipeng Fu, Deepak Pathak, & Jitendra Malik** (RSS 2021). "RMA: Rapid Motor Adaptation for Legged Robots." `arXiv:2107.04034`.
29. **Craig J. Bester, Steven D. James, & George D. Konidaris** (2019). "Multi-Pass Q-Networks for Deep Reinforcement Learning with Parameterised Action Spaces (MP-DQN)." `arXiv:1905.04388`.
30. **Elia Kaufmann, Leonard Bauersfeld, Antonio Loquercio, Matthias Müller, Vladlen Koltun, & Davide Scaramuzza** (2023). "Champion-level drone racing using deep reinforcement learning (Swift)." *Nature*, Vol. 620, pp. 982–987. DOI: `10.1038/s41586-023-06419-4`.

---

## 8. 확장 RL 기술 지형도 (5대 심화 분야 & `SwarmFlSim` 우선 도입 Top-5)

단일 알고리즘(PPO/SAC/TRPO/GRPO) 선택을 넘어, `SwarmFlSim`의 **WVR/BVR 공중교전·다기종 편대·300기 군집** 실전 과제를 돌파하기 위해 5대 심화 RL 분야의 핵심 문헌(`ref/rl_papers/` 9편 추가 아카이빙)을 정리하고 우선 도입 순위를 도출한다.

### 8.1 5대 심화 분야 요약 매트릭스

| 분야 | 대표 기법 (arXiv / DOI) | 핵심 원리 | `SwarmFlSim` 직접 적용 포인트 |
| :--- | :--- | :--- | :--- |
| **① 고속 연속 제어 & 모델 기반 RL** | **SimBa** (`2410.09754`), **CrossQ** (`1902.05605`), **BRO** (`2405.16158`), **TD-MPC2** (`2310.16828`) | Running ObsNorm + Residual LayerNorm + Weight Decay(SimBa), BatchNorm+Target-free(CrossQ), 대형 Critic+Reset(BRO), 잠재 세계 모델 + 온라인 MPC(TD-MPC2) | `bfm_rl` MLP를 **SimBa 블록**으로 교체해 잡음 DR·다기종 표현력 스케일링; TD-MPC2는 단기 적기 궤적 예측 플래너 후보 |
| **② 안전 강화학습 (Safe RL)** | **RL-CBF** (`1903.08792`), **CPO** (`1705.10528`), **Constrained GRPO** (Girgis 2026) | CBF-QP 안전 필터로 매 스텝 하드 제약 보장(RL-CBF), CMDP 신뢰영역 비용 제약(CPO), Lagrangian 제약 최적화 | `2v2_mappo` **MAC 76.3%·Hard Deck 1.5% → 0%** 하드 차단(정책 재학습 없이도 즉각 안전 보장) |
| **③ Self-Play · 게임이론 · 확장 MARL** | **PSRO** (`1711.00832`), **NeuPL** (`2202.07415`), **MAT** (`2205.14953`), **QMIX** (`1803.11485`) | 경험적 게임이론(EGTA) 메타전략 기반 Best Response 풀(PSRO), 단일 조건부 네트워크 인구 학습(NeuPL), Transformer 순차 디코딩(MAT) | `docs/71` Self-Play 망각(`6/7→1/7`) 및 가위바위보 순환 상성 방지(**PSRO/PFSP**); 2:2→4:4→8:8 가변 기체 수 일반화(**MAT**) |
| **④ 오프라인 RL · 온라인 적응 · 하이브리드 행동** | **IQL** (`2110.06169`), **RMA** (`2107.04034`), **MP-DQN** (`1905.04388`) | Expectile 회귀 OOD 회피 오프라인 학습(IQL), 특권 잠재벡터 `< 1 s` 온라인 추론 적응(RMA), 이산+연속 파라미터화 행동공간(MP-DQN) | `bfm_rule`/`bvr_aam_doctrine` MCAP 로그로 **IQL 사전학습→온라인 파인튜닝**; 잡음·바람·이기종 실시간 적응(**RMA**); 무장발사+기동 동시 제어(**PAMDP/MP-DQN**) |
| **⑤ 항공·드론 RL 실전 돌파구** | **Swift** (Kaufmann et al., *Nature* 2023, `10.1038/s41586-023-06419-4`) | 시뮬레이션 DRL + 실측 잔차 동역학·관측 잡음 보정으로 인간 세계 챔피언 FPV 드론 레이서 격파 | 고기동 항공 Sim-to-Real의 핵심은 **동역학·관측 잡음 정밀 모델링(DR) + 고속 추론 정책**임을 입증 |

### 8.2 `SwarmFlSim` 우선 도입 Top-5 추천 순위

| 순위 | 도입 기술 | 근거 문헌 | 해결하는 `SwarmFlSim` 병목 | 구현 난이도 / ROI |
| :---: | :--- | :--- | :--- | :---: |
| **1위** | **RL-CBF 안전 필터 (RTA 래퍼)** | Cheng et al. (`1903.08792`), Hobbs et al. (`2110.03506`) | `2v2_mappo` 공중충돌(**MAC 76.3%**)·Hard Deck·실속을 정책과 독립적으로 **0% 차단** | 낮음 / **최상** |
| **2위** | **PSRO / PFSP 리그 Self-Play** | Lanctot et al. (`1711.00832`), NeuPL (`2202.07415`) | 1:1·2:2 Self-Play 시 기준 상대기 **망각(`6/7→1/7`) 및 전술 편향** 근본 해소 | 낮음 / **최상** |
| **3위** | **IQL 오프라인 사전학습 → 온라인 파인튜닝** | Kostrikov et al. (`2110.06169`) | 기존 `bfm_rule`(승 66.5%)·`bvr_aam_doctrine` 로그에서 **무비용 초기 정책**을 즉시 추출 후 PPO/GRPO로 초월 | 중간 / **높음** |
| **4위** | **RMA 온라인 적응 모듈** | Kumar et al. (`2107.04034`) | 항법 잡음($\sigma_{\text{pos}}$)·바람·이기종(`f16`/`fa18`/`f15`) 차이로 인한 **도메인 갭 실시간 적응** | 중간 / **높음** |
| **5위** | **SimBa 백본 + GPU 벡터 5-DoF + FastSAC/FlashSAC** | Lee (`2410.09754`), Seo (`2512.01996`), Kim (`2604.04539`) | RTX 4070 단일 GPU에서 강한 DR 1:1 WVR 학습을 **수 시간 → 수십 분**으로 단축 | 높음 / **높음** |

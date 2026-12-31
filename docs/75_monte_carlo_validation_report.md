# WVR · BVR · FPV 교전 교리 대규모 몬테카를로 통계 검증 보고서 (N = 8,000)

- **작성일**: 2026-12-31
- **대상 시스템**: `SwarmFlSim` (계약 버전 `0.31.0`, 브랜치 `wp0-contracts`)
- **검증 규모**: **총 8,000 에피소드** (`WVR 6,000` + `BVR 1,000` + `FPV 군집 1,000`, `NaN = 0 / 8,000`)
- **원자료 JSON**:
  - WVR 1:1 & 2:2 (`N = 1,000 × 6 = 6,000`): [`experiments/wvr_bfm_lab/results/monte_carlo_wvr.json`](../experiments/wvr_bfm_lab/results/monte_carlo_wvr.json)
  - BVR & FPV 군집 (`N = 1,000 × 2 = 2,000`): [`experiments/wvr_bfm_lab/results/monte_carlo_bvr_fpv.json`](../experiments/wvr_bfm_lab/results/monte_carlo_bvr_fpv.json)
- **연계 문서**: [무장(AAM/AGM·FPV) 교전 교리 조사·설계](74_weapon_engagement_doctrine_research.md), [1:1 WVR 보고서](71_wvr_bfm_visual_report.md), [2:2/4:4 MAPPO 보고서](72_multi_wvr_marl_report.md), [다기종 WVR 보고서](73_hetero_wvr_report.md)

> [!IMPORTANT]
> **정직 보고 원칙 (`DEC-093`, `DEC-019`, `DEC-114`)**
> 본 보고서의 모든 수치는 고정 마스터 시드(`20261231`) 기반 `N = 1,000` 실측 결과 그대로이며, **규칙 기반의 잡음 강건성**뿐 아니라 **무잡음 환경에서 학습된 RL 정책들의 항법 잡음(`σ_pos = 10 m`)·교란 하 성능 저하 및 MAC 급증**을 가감 없이 기록한다. 모든 교전 파라미터는 공개 배포(Distribution A) 학술 문헌 일반값만 사용한다.

---

## 1. 실험 설계 및 재현성 요약

```mermaid
flowchart LR
    SEED["고정 마스터 시드<br/>MASTER_SEED = 20261231"] --> WVR["WVR 1:1 & 2:2<br/>6매치업 × N=1,000 = 6,000회<br/>(5-DoF Wind-Quaternion)"]
    SEED --> BVR["BVR 2:2 AAM 교리<br/>bvr_aam_doctrine × N=1,000<br/>(aam_bvr 50 km 일반값)"]
    SEED --> FPV["FPV 군집 포화 교리<br/>fpv_swarm_doctrine × N=1,000<br/>(정상 900 + ROE 차단 100)"]
    WVR --> STAT["통계 검증<br/>95% Wilson CI · 평균±표준편차<br/>전반 500 vs 후반 500 수렴"]
    BVR --> STAT
    FPV --> STAT
```

| 항목 | WVR (`run_monte_carlo.py`) | BVR & FPV (`monte_carlo_bvr_fpv.json`) |
|---|---|---|
| **마스터 시드** | `20261231` (100% 재현 가능, 매치업 간 페어드 시드) | `20261231` (100% 재현 가능) |
| **시행 수** | 6매치업 × `N = 1,000` = **6,000 에피소드** | 2교리 × `N = 1,000` = **2,000 에피소드** |
| **초기 교란** | 4대 균형 대치(`offensive`/`neutral`/`defensive`/`head_on` 각 250회), 수평 `±300 m`, 고도 `±400 m`, 방위 `±20°`, 속도 `±20 m/s` | 초기 위치·고도·방위·속도 무작위 교란 및 FPV 역풍/측풍·진입점(IP) 분산 + ROE `no_strike`/미승인 100회 별도 포함 |
| **관측 잡음** | 정책 입력 전용 가우시안 항법 잡음(위치 `σ = 10 m`, 속도 `σ = 1.0 m/s`; 진리 동역학 무오염) | L1 포트 관측 기반 분산 의사결정(진리 상태 직접 접근 0건) |
| **병렬 실행 / 소요** | 30워커 `ProcessPoolExecutor` / `4,796.33 s` | 12워커 `ProcessPoolExecutor` / `420.05 s` |
| **수치 안정성** | **`NaN = 0 / 6,000`** | **`NaN = 0 / 2,000`** |

---

## 2. WVR 1:1 및 2:2 몬테카를로 결과 (N = 1,000 / 매치업)

- **대진 구성**: Blue = `f16` (`jang_2012`), Red = `red_degraded` (1:1 `RuleBasedBfmPilot`, 2:2 `MultiRuleBfmTeam`), 12상태 Wind-Quaternion 5-DoF + M61A1 20 mm 기총 WEZ(`±2°`, 152.4–914.4 m).

| 매치업 | 승률 (%) | 95% Wilson CI (%) | 패배 (%) | 무승부 (%) | 아군 생존 (%) | WEZ 체류 (s) | 실속 사망 (%) | Hard Deck / MAC (%) | 교전시간 (s) | 전반500 / 후반500 (`\|ΔWin%\|`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`1v1_bfm_rule`** | **49.5** | `[46.4, 52.6]` | 1.0 | 49.5 | **99.0** | `3.81 ± 2.07` | 0.9 | `0.0 / 0.0` | `61.0 ± 31.1` | `48.8 / 50.2` (**`1.4`**) |
| **`1v1_bfm_rl_ppo`** | **8.9** | `[7.3, 10.8]` | 0.2 | 90.9 | **99.8** | `31.84 ± 20.89` | 0.1 | `0.1 / 0.0` | `84.2 ± 19.2` | `9.6 / 8.2` (**`1.4`**) |
| **`1v1_bfm_rl_trpo`** | **4.1** | `[3.0, 5.5]` | 0.2 | 95.7 | **99.8** | `38.89 ± 14.32` | 0.2 | `0.0 / 0.0` | `88.1 ± 10.0` | `4.6 / 3.6` (**`1.0`**) |
| **`1v1_bfm_rl_sac`** | **0.2** | `[0.1, 0.7]` | 0.0 | 99.8 | **100.0** | `2.70 ± 2.17` | 0.0 | `0.0 / 0.0` | `89.9 ± 2.5` | `0.2 / 0.2` (**`0.0`**) |
| **`2v2_rule_team`** | **66.5** | `[63.5, 69.4]` | 1.3 | 32.2 | **96.0** | `8.56 ± 3.19` | 3.3 | `0.2 / 4.4` | `63.8 ± 19.6` | `66.6 / 66.4` (**`0.2`**) |
| **`2v2_mappo`** | **9.1** | `[7.5, 11.0]` | 20.6 | 70.3 | **46.25** | `19.27 ± 12.81` | 0.6 | `1.5 / 76.3` | `62.2 ± 20.6` | `8.0 / 10.2` (**`2.2`**) |

### 2.1 대치별(4대 균형 셋업 각 250회) 승률 분포

| 매치업 | `offensive` (%) | `neutral` (%) | `defensive` (%) | `head_on` (%) |
|---|---:|---:|---:|---:|
| `1v1_bfm_rule` | 58.4 | 38.8 | 35.2 | 65.6 |
| `1v1_bfm_rl_ppo` | 11.6 | 7.2 | 5.6 | 11.2 |
| `1v1_bfm_rl_trpo` | 2.4 | 5.6 | 5.6 | 2.8 |
| `1v1_bfm_rl_sac` | 0.4 | 0.0 | 0.4 | 0.0 |
| `2v2_rule_team` | 83.6 | 64.4 | 55.2 | 62.8 |
| `2v2_mappo` | 2.8 | 15.2 | 7.6 | 10.8 |

### 2.2 공학적 분석 및 도메인 갭 진단 (`DEC-093`)

1. **통계적 수렴 입증**: 전 6개 매치업에서 전반 500회 대 후반 500회 승률 차이 `|ΔWin%|`가 **`0.0% ~ 2.2%`** 범위로 수렴했으며, 95% Wilson 신뢰구간 반폭이 ±0.3~3.1%p 이내로 표본 평균의 일관성을 확보했다.
2. **규칙 기반 교리의 잡음·교란 강건성**: `1v1_bfm_rule`(승 `49.5%`, 패 `1.0%`, 생존 `99.0%`, Hard Deck `0.0%`)과 `2v2_rule_team`(승 `66.5%`, 패 `1.3%`, 생존 `96.0%`, MAC `4.4%`)은 `σ_pos = 10 m` 항법 잡음과 대규모 초기 교란 하에서도 안정적 우세를 유지했다. 특히 2:2에서 Engaged/Free Fighter 협동 분업이 작동해 1:1 대비 승률이 `+17.0%p` 상승했다.
3. **무잡음 학습 RL 정책의 잡음 도메인 갭 (향후 개선 과제)**:
   - **1:1 RL (`PPO`/`TRPO`/`SAC`)**: 생존률(`99.8~100.0%`)과 WEZ 진입·유지(`PPO 31.84 s`, `TRPO 38.89 s`)는 우수했으나, `σ_pos = 10 m` 잡음이 500 m 거리에서 `±1.15°`의 조준선 각오차를 유발해 `±2°` 기총 WEZ 정밀 사격 격추 전환율이 급락했다(무승부 `90.9~99.8%`).
   - **2:2 `MAPPO`**: 무잡음·소규모 교란에서 학습된 정책이 `σ_pos = 10 m` 잡음과 `±300 m` 편대 교란에 노출되면서 근접 기동 시 공중충돌(MAC < 30 m) 발생률이 **`76.3%`**로 급증했고, 생존률이 `46.25%`로 저하되었다(`2v2_rule_team` MAC `4.4%`와 뚜렷한 대비).
   - **시사점**: 향후 RL 재학습 시 항법 잡음(`σ_pos ∈ [0, 15] m`)·초기 교란 Domain Randomization과 근접 분리 안전 래퍼(CBF/RTA) 강화를 필수 적용해야 함을 대규모 몬테카를로가 정량적으로 입증했다.

---

## 3. BVR AAM 및 FPV 군집 포화 교리 몬테카를로 결과 (N = 1,000 / 교리)

### 3.1 `bvr_aam_doctrine` (2:2 BVR, `aam_bvr` 50 km 공개 일반값, `N = 1,000`)

| 지표 | 실측값 | 95% 신뢰구간 | 전반 500 vs 후반 500 수렴 |
|---|---:|---:|---|
| **적 격추률 (Kill Rate)** | **`38.2%`** | `[36.1%, 40.4%]` (Wilson) | `38.6%` vs `37.8%` (**`\|Δ\| = 0.80%p`**) |
| **청군 생존률** | **`75.85%`** | `[73.9%, 77.7%]` (Wilson) | 안정 수렴 |
| **F-Pole 거리** (`n = 512`) | **`23,535.3 ± 3,974.6 m`** | `[23,191.0, 23,879.5] m` | `23,795.1 m` vs `23,275.4 m` (`\|Δ\| = 519.7 m`) |
| **±60° Crank 진입률** | **`100.0%`** | `[99.6%, 100.0%]` | 전 시행 진입 |
| **MAR 방어 기동(Notch/Drag)률** | **`100.0%`** | `[99.6%, 100.0%]` | 전 시행 발동 |
| **WVR 핸드오버율** | **`14.5%`** | `[12.5%, 16.8%]` | 근접 전환 정상 작동 |

- **해석**: ±60° Crank와 MAR 방어 기동이 100% 작동해 평균 **23.5 km F-Pole** 안전 이격과 **75.85% 생존률**을 일관되게 달성했으며, 전반/후반 격추률 차가 `0.80%p`로 수렴했다.

### 3.2 `fpv_swarm_doctrine` (모기 Stand-off + 투하 FPV 포화 공격, `N = 1,000`)

- **구성**: 정상 포화 교전 `900`회 + ROE(`no_strike` / 미승인) 안전 차단 검증 `100`회 = 총 `1,000`회.

| 지표 | 실측값 | 95% 신뢰구간 | 전반 500 vs 후반 500 수렴 |
|---|---:|---:|---|
| **동시 탄착 분산 ($\Delta t_{\text{TOT}}$)** (`n = 828`) | **`0.290 ± 0.141 s`** | `[0.280, 0.299] s` | `0.293 s` vs `0.286 s` (**`\|Δ\| = 0.008 s`**) |
| **$\Delta t_{\text{TOT}} < 1.5\ \mathrm{s}$ 달성률** | **`100.0%`** | `[99.5%, 100.0%]` | `100.0%` vs `100.0%` (**`\|Δ\| = 0.0%p`**) |
| **모기(Mothership) 생존률** | **`100.0%`** | `[99.6%, 100.0%]` | 전 시행 Stand-off 유지 |
| **표적 명중률** (`n = 900`) | **`92.22%`** | `[90.3%, 93.8%]` | 다방위 포화 명중 |
| **ROE 안전 차단률** (`n = 100`) | **`100.0%`** | `[96.3%, 100.0%]` | 미승인/`no_strike` 발사 `0`건 |

### 3.3 몬테카를로 검증이 포착·해결한 결함 사례 (TOT 57배 개선)

- **발견**: 초기 FPV 군집 TOT 동기화 모델은 진입점(IP) 위치 및 역풍/측풍 교란 시 선행·후행 FPV 간 도달 시각 편차가 **`16.57 s`**까지 벌어지는 결함이 몬테카를로 다중 시드 시험에서 드러났다.
- **조치 및 개선**: 각 FPV의 추정 잔여비행시간 $t_{\text{go},i}$ 합의 갱신과 다방위 IP 경로·속도 조절(ITCG 근사) 로직을 보완한 결과, `N = 1,000` 재검증에서 동시 탄착 분산이 **`16.57 s → 0.290 s`**(**57배 개선**, `< 1.5 s` 달성률 `100.0%`)로 수렴했다.

---

## 4. 공개 학술 근거 문헌 (Distribution A)

1. **Robert L. Shaw** (1985). *Fighter Combat: Tactics and Maneuvering*. Naval Institute Press, Annapolis, MD. (WVR BFM 및 BVR DLZ/NEZ·F-Pole·Crank·Notch/Drag 기하 원전)
2. **Joao P. A. Dantas et al.** (2021). "Weapon Engagement Zone Maximum Launch Range Estimation Using a Deep Neural Network." *arXiv:2111.04474* / Springer LNCS. DOI: `10.48550/arXiv.2111.04474`
3. **Joao P. A. Dantas et al.** (2023). "Autonomous Agent for Beyond Visual Range Air Combat: A Deep Reinforcement Learning Approach." *ACM SIGSIM-PADS 2023* / *arXiv:2304.09669*. DOI: `10.1145/3573900.3593631`
4. **Han-Lim Choi, Luc Brunet, and Jonathan P. How** (2009). "Consensus-Based Decentralized Auctions for Robust Task Allocation." *IEEE Transactions on Robotics*, Vol. 25, No. 4, pp. 912–926. (CBBA 분산 표적 할당)
5. **In-Soo Jeon, Jin-Ik Lee, and Min-Jea Tahk** (2006). "Impact-Time-Control Guidance Law for Anti-Ship Missiles." *IEEE Transactions on Control Systems Technology*, Vol. 14, No. 2, pp. 260–266. DOI: `10.1109/TCST.2005.863655`
6. **In-Soo Jeon, Jin-Ik Lee, and Min-Jea Tahk** (2010). "Homing Guidance Law for Cooperative Attack of Multiple Missiles." *AIAA Journal of Guidance, Control, and Dynamics*, Vol. 33, No. 1, pp. 275–280. DOI: `10.2514/1.40136`

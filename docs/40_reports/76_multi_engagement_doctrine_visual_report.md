# 다대다 공중·무장 교전(WVR · BVR · FPV 군집) 애니메이션 및 교리 시각 보고서

- **작성일**: 2026-12-31
- **대상 시스템**: `SwarmFlSim` (계약 버전 `0.31.0`, 브랜치 `wp0-contracts`)
- **생성 스크립트**: [`experiments/wvr_bfm_lab/generate_multi_doctrine_visuals.py`](../../experiments/wvr_bfm_lab/generate_multi_doctrine_visuals.py)
- **연계 보고서**:
  - [1:1 WVR 교전 시각 보고서](71_wvr_bfm_visual_report.md)
  - [2:2 / 4:4 CTDE MAPPO & 5대 ACM 패턴 보고서](72_multi_wvr_marl_report.md)
  - [다기종(F-16 · F/A-18 · F-15) WVR 보고서](73_hetero_wvr_report.md)
  - [무장(AAM/AGM · FPV 군집) 교전 교리 설계서](../30_research/74_weapon_engagement_doctrine_research.md)
  - [8,000회 대규모 몬테카를로 통계 검증 보고서](75_monte_carlo_validation_report.md)

> [!NOTE]
> **공통 표기 및 비과장 원칙 (`DEC-019`, `DEC-093`, `DEC-114`)**
> - 모든 애니메이션·그래프에서 **`BLUE(파랑/초록) = 평가 대상 자율 교리·모델`**, **`RED(빨강/주황) = 상대기/방공 표적`**이며, 범례와 HUD는 그래프 데이터와 겹치지 않도록 축 바깥 전용 영역에 배치했다.
> - 모든 동역학·무장 파라미터는 공개 배포(Distribution A) 학술 문헌 일반값만 사용하며, C4 A-GRA L1 경계(`DEC-013`, MA의 `truth/**` 직접 접근 `0`건)를 준수한다.

---

## 1. 다대다 교전 3대 체계 개요

`SwarmFlSim`은 교전 거리(WVR 근접 → BVR 원거리 → 다영역 무인기 군집 포화)와 동역학 상사성(5-DoF F-16 Wind-Quaternion · 3-DoF 무인기)에 따라 **3대 다대다 교전 체계**를 통합 지원한다.

```mermaid
flowchart TB
    subgraph L1["A-GRA L1 포트 경계 (DEC-013: C2 · VI · MS · MP · P2P)"]
        WVR["1. 다대다 WVR 근접공중교전 (2:2 / 4:4)<br/>bfm_rule (Engaged/Free) · bfm_rl (CTDE MAPPO)<br/>5-DoF 다기종 + M61A1 gun_20mm + 5대 ACM 패턴"]
        BVR["2. 다대다 BVR 공대공 미사일 교전 (2:2)<br/>bvr_aam_doctrine (6상태 FSM: Sort·DLZ·Crank·MAR·Drag)<br/>5-DoF F-16 (50 Hz RK4) + aam_bvr (50 km 일반값)"]
        FPV["3. 다대다 FPV 군집 포화 공격 (8기)<br/>fpv_swarm_doctrine (Hunter·Mothership 2·FPV 4·Decoy)<br/>Stand-off 투하 · 2-hop P2P 중계 · ITCG TOT · ROE 게이트"]
    end
    WVR & BVR & FPV --> BUS["Datalink Emulator (손실·지연·재밍·멀티홉 P2P)<br/>+ SimCore (WP1/WP2/WP8) + lockstep 결정성"]
```

| 교전 체계 | 편성 규모 | 핵심 MA 플러그인 | 동역학 / 무장 | 대표 N=1,000 몬테카를로 실측 |
|---|---|---|---|---|
| **다대다 WVR (ACM)** | 2:2 / 4:4 | `bfm_rule` (`MultiRuleBfmTeam`), `bfm_rl` (`mappo_2v2`/`mappo_4v4`) | 5-DoF 다기종(`f16`/`fa18`/`f15`) · `gun_20mm` | `2:2 RuleTeam` 승 **`66.5%`** (생존 `96.0%`, `σ=10 m` 잡음 강건)<br/>`2:2 MAPPO`(무잡음 학습) 승 `9.1%` (MAC `76.3%` — DR 재학습 대상) |
| **다대다 BVR (AAM)** | 2:2 | `bvr_aam_doctrine` (`IMP-AGT-096`, Skate vs Banzai) | 5-DoF F-16 (50 Hz RK4) · `aam_bvr` (`IMP-PAY-015`) | 5-DoF 생존 **`66.3%`** (`3-DoF 75.85%` 대비 `-9.55%p`), F-Pole **`22.8 km`**, 최저속도 `244.6 m/s`, 실속 **`0.0%`** |
| **다대다 FPV 군집** | 8기 (1+2+4+1) | `fpv_swarm_doctrine` (`IMP-AGT-097`) | 3-DoF + 모기 `stowed` FPV (`DEC-138`) + 2-hop P2P | $\Delta t_{\text{TOT}} = \mathbf{0.290 \pm 0.141\ \mathrm{s}}$ (`<1.5 s` **`100.0%`**), 모기 생존 **`100.0%`**, ROE 차단 **`100.0%`** |

![SwarmFlSim 3대 다대다 교전 체계 몬테카를로 종합 비교](../img/multi_doctrine/wvr_multi_2v2_4v4_overview.png)

---

## 2. 2:2 BVR 공대공 미사일 교전 해설 (5-DoF F-16 + `aam_bvr`)

- **BLUE**: `5-DoF F-16` 2기 (`bvr_aam_doctrine`, **Skate** 교리 — 발사 → ±60° Crank → A-Pole/MAR 이탈·재진입)
- **RED**: `5-DoF F-16` 2기 (`bvr_aam_doctrine`, **Banzai** 교리 — 지속 압박)
- **대표 시연 (`seed=20261233`)**: **BLUE 2/2 전원 생존 · RED 2/2 전멸**, **F-Pole `20.7 km` / `21.8 km`**, 기동 하중 최대 `5.9 G`, 실속 `0`건.

### 2.1 교전 애니메이션 (73프레임, 10 fps)

![2:2 BVR 5-DoF F-16 공대공 교전 애니메이션](../img/multi_doctrine/bvr_2v2_5dof_engagement.gif)

### 2.2 5-DoF 속도·에너지 손실 및 BVR 6상태 전이 요약

![2:2 BVR 5-DoF F-16 교전 요약](../img/multi_doctrine/bvr_2v2_5dof_summary.png)

- **Target Sorting & 선제 발사**: BLUE-1/2가 P2P로 표적 배정을 교환해 RED-1/2에 중복 없이 1:1 분배한 뒤, 동적 `MA_WEZ`의 최적 사거리($R_{\text{opt}}$) 진입 시 `aam_bvr`를 선제 발사한다.
- **±60° Crank & F-Pole 극대화**: 발사 직후 양측이 좌/우 ±60° 오프셋 선회(Crank)로 접근 속도를 늦추며 중간유도를 유지한다. 미사일 명중 시점의 발사기–표적 거리(F-Pole)가 `20.7–21.8 km`로 확보되어 적의 반격 창을 최소화한다.
- **5-DoF 상사성 효과 (vs 3-DoF 대리)**: `N = 1,000` 비교에서 실제 5-DoF F-16은 `5.94 G` 고-G 선회 시 롤 관성 지연과 유도항력 비에너지 손실(`1,380.7 ± 831.5 m`, 최저속도 `244.6 ± 9.7 m/s`)이 반영되어 3-DoF 대리 대비 F-Pole이 `-749 m` 축소되고 생존률이 `75.85% → 66.30%`로 현실화되었다(실속 `0.0%`, Hard Deck `0.0%`, `NaN = 0`).

---

## 3. 다대다 FPV 군집 포화 공격 해설 (Hunter-Killer + ITCG TOT)

- **BLUE**: `fpv_swarm_doctrine` 8기 편대 (**Hunter-1** EO/IR 정찰 + **Mothership 1·2** Stand-off 선회/FPV 투하/2-hop 중계 + **Killer FPV 1~4** 다방위 동시 돌입 + **Decoy-1** 선행 재밍 유인)
- **RED**: 지상 방공 표적 **`SAM-001`** + 인접 **`No-Strike` ROE 안전 구역**
- **대표 시연 (`seed=20361232`)**: 모기 2기 전원 Stand-off 생존, **4기 Killer FPV 전 탄착**, **동시 탄착 분산 $\Delta t_{\text{TOT}} = 0.40\ \mathrm{s}$** (`N=1,000` 평균 `0.290 ± 0.141 s`, `< 1.5 s` 달성률 `100.0%`).

### 3.1 군집 포화 공격 애니메이션 (79프레임, 10 fps)

![다대다 FPV 군집 포화 공격 애니메이션](../img/multi_doctrine/fpv_swarm_tot_saturation.gif)

### 3.2 다방위 진입 및 ITCG TOT 시간 동기화 수렴 요약

![다대다 FPV 군집 포화 공격 요약](../img/multi_doctrine/fpv_swarm_tot_summary.png)

- **Hunter-Killer 분업 & 2-hop P2P 중계**: `hunter-1`이 고고도에서 `SAM-001`을 탐지해 `TrackShare`를 전파하고, `mother-1`/`mother-2`는 방공 위협권 외곽(`2.8 km` Stand-off)에서 선회하며 예약 슬롯 FPV(`DEC-138`)를 순차 투하하고 멀티홉 통신 중계(`--multihop-max-hops 2`)를 유지한다.
- **ITCG 동시 탄착(TOT) 동기화**: 투하된 4기 FPV는 각자 할당된 방위각 섹터 진입점(IP)을 경유하며 추정 잔여비행시간 $t_{\text{go},i}$를 P2P로 교환한다. 우측 수렴 곡선에서 4기의 추정 도달 시각($t + t_{\text{go},i}$)이 서로 다른 초기 위치·풍속 교란에도 불구하고 단일 목표 시각($t_{\text{TOT}} \approx 110.9\ \mathrm{s}$)으로 수렴해 `0.40 s` 간격으로 동시 포화 탄착한다.
- **ROE 안전 게이트**: `no_strike` 다각형/원형 금지 구역 또는 인간 승인(`MA_ApprovalRequest`, `DEC-075`) 미획득 시 투하·돌입을 100% 억제한다(`N = 100` ROE 차단 시험 `100.0%`).

---

## 4. 2:2 / 4:4 WVR 근접공중교전(ACM) 편대 전술 해설

다대다 근접공중교전(WVR ACM)에서는 단일 기체의 에너지 기동(BFM)에 더해 **아군 간 역할 분화와 상호 엄호(Mutual Support)**가 승패를 가른다. 기존 [`docs/40_reports/72_multi_wvr_marl_report.md`](72_multi_wvr_marl_report.md)에 생성된 2:2 및 4:4 애니메이션과 5대 ACM 패턴 분석을 아래와 같이 연계한다.

| 편성 | BLUE vs RED | 애니메이션 / 차트 | 핵심 전술 특징 |
|---|---|---|---|
| **2:2 WVR ACM** | `BLUE: CTDE MAPPO (2v2)` vs `RED: RuleTeam (2v2)` | [`battle_2v2_mappo_vs_rule.gif`](../img/wvr_bfm/battle_2v2_mappo_vs_rule.gif) | 1기가 적기 시선을 유인(`Engaged/Drag`)하고 다른 1기가 6시 후방 기총 사격(`Free/Bag`) |
| **4:4 WVR ACM** | `BLUE: CTDE MAPPO (4v4)` vs `RED: RuleTeam (4v4)` | [`battle_4v4_mappo_vs_rule.gif`](../img/wvr_bfm/battle_4v4_mappo_vs_rule.gif) | 4기 분산 관측(36D L1 전용)으로 양익 포위(`Bracket/Pincer`) 및 3차원 수직 분리 |
| **5대 ACM 패턴 타임라인** | 2:2 / 4:4 실시간 패턴 분류 | [`acm_patterns_timeline.png`](../img/wvr_bfm/acm_patterns_timeline.png) · [`multi_wvr_summary.png`](../img/wvr_bfm/multi_wvr_summary.png) | Shaw(1985) Ch.8–9 기반 5대 패턴 실시간 분류: ① `Drag & Bag`, ② `Bracket / Pincer`, ③ `Engaged / Free Fighter`, ④ `Defensive Split`, ⑤ `Mutual Support` |

- **정직한 한계 (`DEC-093`)**: `N = 1,000` 대규모 몬테카를로(`σ_pos = 10 m` 항법 잡음 + 대규모 초기 교란)에서는 `2:2 RuleTeam`이 승률 **`66.5%`**·생존률 **`96.0%`**·MAC **`4.4%`**로 높은 강건성을 보인 반면, 무잡음 환경에서 학습된 `2:2 MAPPO`는 MAC가 **`76.3%`**로 급증해 생존률 `46.25%`·승률 `9.1%`에 머물렀다. 이를 해소하기 위해 광역 Domain Randomization + 근접 분리 안전 래퍼 기반 GPU 재학습이 별도 트랙에서 진행 중이다.

---

## 5. 공개 학술 근거 문헌 (Distribution A)

1. **Robert L. Shaw** (1985). *Fighter Combat: Tactics and Maneuvering*. Naval Institute Press, Annapolis, MD. (Ch.8–9 다기체 ACM 5대 패턴 및 BVR DLZ/NEZ·Crank·F-Pole·Notch/Drag 원전)
2. **Joao P. A. Dantas et al.** (2021). "Weapon Engagement Zone Maximum Launch Range Estimation Using a Deep Neural Network." *arXiv:2111.04474* / Springer LNCS. DOI: `10.48550/arXiv.2111.04474`
3. **Joao P. A. Dantas et al.** (2023). "Autonomous Agent for Beyond Visual Range Air Combat: A Deep Reinforcement Learning Approach." *ACM SIGSIM-PADS 2023* / *arXiv:2304.09669*. DOI: `10.1145/3573900.3593631`
4. **Han-Lim Choi, Luc Brunet, and Jonathan P. How** (2009). "Consensus-Based Decentralized Auctions for Robust Task Allocation." *IEEE Transactions on Robotics*, Vol. 25, No. 4, pp. 912–926. (CBBA 분산 표적 할당)
5. **In-Soo Jeon, Jin-Ik Lee, and Min-Jea Tahk** (2006). "Impact-Time-Control Guidance Law for Anti-Ship Missiles." *IEEE Transactions on Control Systems Technology*, Vol. 14, No. 2, pp. 260–266. DOI: `10.1109/TCST.2005.863655`
6. **In-Soo Jeon, Jin-Ik Lee, and Min-Jea Tahk** (2010). "Homing Guidance Law for Cooperative Attack of Multiple Missiles." *AIAA Journal of Guidance, Control, and Dynamics*, Vol. 33, No. 1, pp. 275–280. DOI: `10.2514/1.40136`

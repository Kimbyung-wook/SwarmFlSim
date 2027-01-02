# DARPA ACE (Air Combat Evolution) 사업·연구 논문·업체별 전략 조사

- **작성일**: 2026-12-29
- **목적**: `SwarmFlSim`의 근접공중전(WVR)·전술 자율 알고리즘(규칙 기반 BFM → 계층적 강화학습 2단계 전략) 설계를 위해 DARPA ACE 사업, AlphaDogfight Trials(ADT) 8개 참가 팀 전략, 공개 학술논문 및 JSBSim 기반 오픈소스 RL 환경을 조사·정리한다.
- **출처 원칙**: 공개(Distribution A / DARPA 공식 보도자료·JHU APL 공개 학술지·IEEE/arXiv 논문·공개 GitHub 저장소) 자료만 사용한다. 공개되지 않은 업체별 세부 알고리즘·하이퍼파라미터는 "비공개"로 명시한다.

---

## 1. DARPA ACE (Air Combat Evolution) 사업 개요 (2019~2024)

DARPA 전략기술국(STO)이 주관한 **ACE (Air Combat Evolution)** 사업은 근접공중전(WVR, Within-Visual-Range) 자율 알고리즘을 출발점으로 **자율 전투 체계에 대한 인간 조종사의 신뢰(Trust) 구축**과 **인간-기계 협업(Human-Machine Teaming)** 실증을 목표로 추진되었다.

### 1.1 4개 Technical Areas (TA1~TA4) 구조

```mermaid
flowchart LR
    TA1["TA1: Combat Autonomy<br/>WVR/국소 공중전 AI 알고리즘<br/>(EpiSci · PhysicsAI · Shield AI · JHU APL)"]
    TA2["TA2: Human-Machine Interface & Trust<br/>조종사 신뢰 계측·예측·조종석 HMI<br/>(SoarTech 등)"]
    TA3["TA3: Multi-Aircraft / Battle Management<br/>다기체·대규모 편대 전술 확장<br/>(Dynetics/Leidos AlphaMosaic 등)"]
    TA4["TA4: Live Flight Testbed<br/>실기체 통합·안전 비행시험<br/>(X-62A VISTA · Lockheed Martin · Calspan)"]

    TA1 --> TA2
    TA1 --> TA3
    TA1 --> TA4
    TA2 --> TA4
    TA3 -.->|"확장 전술 검증"| TA4
```

| 구분 | 핵심 목표 | 공개된 주요 수행 기관 |
|---|---|---|
| **TA1** | 국소 공중전(WVR) 자율 기동 AI 알고리즘 개발 | EpiSci, PhysicsAI, Shield AI(Heron Systems 인수), JHU APL |
| **TA2** | 조종사의 AI 신뢰도 모델링·계측·예측 및 조종석 HMI 설계 | SoarTech 등 |
| **TA3** | 1:1 WVR을 다기체(Large Force / Mosaic Warfare) 전투관리로 확장 | Dynetics(Leidos, *AlphaMosaic*) 등 |
| **TA4** | 실기체 개조·안전 제어 아키텍처(SACS) 통합 및 실비행 시험 | Lockheed Martin, Calspan, 미 공군 시험비행학교(USAF TPS) |

### 1.2 AlphaDogfight Trials (ADT, 2020년 8월) 규칙 및 환경

- **주관·환경**: 존스홉킨스 응용물리연구소(JHU APL)가 주관하고 오픈소스 6-DoF 비행동역학 엔진 **JSBSim** 기반 **F-16** 모델(비선형 공력, 추력 지연, 고받음각 실속, G-한계 포함)과 VR 조종석 연동 가상 경기장(*Colosseum*)을 구축했다.
- **교전 규칙**: 1:1 WVR **기총(Gun) 전용** 공중전. 초기 위치·속도·고도를 무작위화해 특정 개시 패턴 암기를 방지했고, JHU APL이 제작한 단계별 적기(*Red Adversary*: 규칙 기반 → 기본 RL)와 먼저 대결한 뒤 팀 간 토너먼트를 치렀다.
- **WEZ 및 점수 체계**: 공개 논문(Pope et al., `arXiv:2105.00990`) 기준 기총 **WEZ(Weapon Engagement Zone)**는 기수 전방 **거리 500–3,000 ft**, **원뿔 반각 2°(2-degree cone)** 영역으로 정의되며, 상대방을 아군 WEZ 안에 지속 유지해 점수를 누적(일정 시간 유지 시 가상 격추)하고 지면 충돌·안전 경계(Hard Deck) 이탈 시 즉시 패배 처리된다.
- **결선 결과 (2020년 8월)**: 8개 팀 토너먼트 우승팀 **Heron Systems**의 AI 에이전트 **`Falco`**가 미 공군 F-16 교관 조종사(콜사인 "Banger")와 5전 경기를 치러 **5:0 승리**를 기록했다. (단, 시뮬레이션 환경이 지연·시계 열화가 없는 **완전 정보(Perfect Information)** 조건이었다는 한계가 공개 토론에서 함께 지적되었다.)

### 1.3 X-62A VISTA 실비행 성과 (2022~2024)

- **플랫폼**: 미 공군 시험비행학교(Edwards AFB) 운용 개조 F-16 **X-62A VISTA** (Variable In-flight Simulator Test Aircraft). 자율제어 안전 계층 **SACS (System for Autonomous Control of Simulation)**를 통해 축소 무인기 단계를 생략하고 실기체에 AI 에이전트를 직접 탑재했다.
- **주요 마일스톤**:
  - **2022년 12월**: 머신러닝 기반 ACE AI 에이전트가 X-62A VISTA 실기체를 최초 자율 비행.
  - **2022년 12월 ~ 2023년 9월**: 총 **21회 비행시험**을 통해 방어 기동 → 공격 기동 → 고각 정면 교차(nose-to-nose) 순으로 단계적 안전 검증(안전 조종사 탑승, 실제 비상 개입 불필요).
  - **2023년 9월**: Edwards AFB 상공에서 AI 조종 X-62A VISTA가 **인간 조종사 탑승 F-16과 사상 최초 실비행 WVR 공중전** 수행(최대 속도 1,200 mph, 최근접 거리 2,000 ft; DARPA는 특정 성능 지표 보호를 위해 승패는 비공개).
  - **2024년 4월**: DARPA가 2023년 9월 실비행 공중전 성공 사실을 전 세계에 공식 발표.

---

## 2. AlphaDogfight Trials 참가 8개 업체별 전략 비교

> **주의**: ADT 결선에서 상세 알고리즘을 학술논문으로 전면 공개한 팀은 **Lockheed Martin (2위, Pope et al. 2021/2023)**이 대표적이며, 우승팀 **Heron Systems**를 포함한 다수 팀은 보도자료·발표 수준 외 세부 수식·네트워크 구조를 비공개로 유지했다.

| 순위 / 구분 | 참가 팀 | 공개된 접근 방식 및 핵심 특징 | 세부 알고리즘 공개 여부 |
|---|---|---|---|
| **1위 (우승)** | **Heron Systems**<br/>*(2021년 7월 Shield AI 인수)* | 에이전트 **`Falco`**. 심층강화학습(DRL) + 자가대전(Self-Play)으로 **최소 40억 회 시뮬레이션** 학습. 인간 조종사의 생리적·보존 본능과 무관한 초공격적 선회·정밀 기총 조준으로 인간 F-16 조종사 5:0 승리 | 핵심 개념만 공개 (네트워크·보상식 원문 **비공개**) |
| **2위 (Top 4)** | **Lockheed Martin**<br/>*(AI Center)* | **계층적 심층강화학습(Hierarchical DRL)**: 상위 정책 선택기(High-level Policy Selector) + 상황별 특화 하위 정책(Low-level Specialized Policies, **SAC** Soft Actor-Critic 학습). 전통 비행 물리·제어 지식과 DRL 결합 | **공개** (Pope et al., `arXiv:2105.00990`, *IEEE TAI* 2023) |
| **Top 4** | **Aurora Flight Sciences** | 항공우주 전통 비행제어·도메인 물리 모델과 머신러닝/RL 기법을 결합한 하이브리드 접근 | 세부 구현 **비공개** |
| **Top 4** | **PhysicsAI** | 대규모 시뮬레이션 데이터 기반 신경망·DRL 접근. 이후 DARPA ACE TA1 및 다기체 전술 AI 후속 과제 참여 | 세부 구현 **비공개** |
| **본선 참가** | **EpiSys Science (EpiSci)** | 전술 AI(*Tactical AI*) 개발. 이후 DARPA ACE TA1 핵심 수행사로서 X-62A VISTA 실비행 AI 에이전트 개발에 참여 | ADT 세부 구현 **비공개** |
| **본선 참가** | **Georgia Tech Research Institute (GTRI)** | 현역 전투기 조종사 인터뷰를 통해 전술 교리·직관을 수식화하고 **보상 셰이핑(Reward Shaping)** 기반 RL로 창발적 공중전 기동을 유도 | 접근 방식 공개 (세부 가중치 **비공개**) |
| **본선 참가** | **Perspecta Labs** | ADT 8개 선정 팀으로 JSBSim F-16 자율 공중전 에이전트 개발·출전 | 세부 구현 **비공개** |
| **본선 참가** | **SoarTech** | **인지 아키텍처(Cognitive Modeling)** 기반 인간형 의사결정·전술 추론·의도 인식 모델링. 이후 ACE **TA2**(인간-기계 신뢰·HMI) 핵심 역할 수행 | 접근 방식 공개 (세부 규칙 **비공개**) |

- **학술 귀속 주의(팩트체크)**: 널리 인용되는 *Hierarchical Reinforcement Learning for Air Combat at DARPA's AlphaDogfight Trials* (Pope et al., 2021/2023)는 1위 Heron Systems가 아니라 **2위 Lockheed Martin AI Center** 및 미 공군 연구진의 논문이다.

---

## 3. 핵심 연구 논문 및 오픈소스/시뮬레이션 참고자료

| 구분 | 서지 정보 / 저장소 | DOI / URL | 핵심 기여 |
|---|---|---|---|
| **학술논문 (IEEE)** | Adrian P. Pope, Jaime S. Ide, Daria Mićović, Henry Diaz, David Rosenbluth, Lee Ritholtz, Jason C. Twedt, Thayne T. Walker, Kevin Alcedo, & Daniel Javorsek II (2023), *"Hierarchical Reinforcement Learning for Air Combat at DARPA's AlphaDogfight Trials"*, *IEEE Transactions on Artificial Intelligence*, Vol. 4, No. 6, pp. 1371–1385 | DOI: `10.1109/TAI.2022.3222143`<br/>arXiv: `2105.00990` | Lockheed Martin ADT 2위 팀의 계층적 DRL(정책 선택기 + SAC 하위 정책), WEZ(500–3,000 ft, 2° cone), 보상 설계 상세 공개 |
| **학술보고 (JHU APL)** | Christopher R. DeMay, Edward L. White, William D. Dunham, & Johnathan A. Pino (2022), *"AlphaDogfight Trials: Bringing Autonomy to Air Combat"*, *Johns Hopkins APL Technical Digest*, Vol. 36, No. 2 | JHU APL Technical Digest (Vol. 36, No. 2) | ADT 주관기관 공식 기술 보고: *Colosseum* 아키텍처, Red Adversary 계층, 경기 운영·교훈 |
| **학술논문 (arXiv)** | *"Light Aircraft Game: Basic Implementation and training results analysis"* (2025) | arXiv: `2506.14164` | JSBSim F-16 기반 LAG 환경의 1v1·다기체 상태/행동 공간, 계층 제어, 보상 셰이핑·학습 결과 분석 |
| **오픈소스 환경** | **CloseAirCombat / LAG (Light Aircraft Game)** (원저 `liuqh16/LAG`, 포크 `snu-larr/CloseAirCombat`) | `https://github.com/snu-larr/CloseAirCombat` | JSBSim 6-DoF F-16 + Gymnasium 래퍼. `SingleControl` / `SingleCombat`(1v1) / `MultipleCombat`(2v2 MAPPO) 및 Tacview `.acmi` 내보내기 지원 |
| **공식 보도자료** | DARPA STO 공식 발표 (2020년 8월 ADT 결선, 2023년 2월 X-62A 첫 AI 비행, 2024년 4월 X-62A 인간 대 AI 실비행 공중전) | `https://www.darpa.mil` | ACE TA1~TA4 구조, X-62A VISTA SACS 21회 비행시험 및 2023년 9월 실비행 WVR 검증 사실 |

---

## 4. `SwarmFlSim` 적용 시사점 — 규칙 기반 → 강화학습 2단계 전략

DARPA ADT·ACE의 검증된 교훈을 `SwarmFlSim`의 기존 아키텍처(`DEC-013` L1 VI 경계, 6-DoF Aerosonde [53_dof6_gnc_design.md](../10_architecture/53_dof6_gnc_design.md), 5-DoF F-16 [67_dof5_f16_design.md](../10_architecture/67_dof5_f16_design.md))에 접목할 때 다음 2단계 전략이 가장 합리적이다.

```mermaid
flowchart LR
    S1["1단계: 규칙·교리 기반 BFM<br/>(MA 전술 상태기계 + FA 하위 제어)<br/>→ 스파링 적기(Red Adversary) 확보"]
    S2["2단계: 계층적 DRL + 커리큘럼/자가대전<br/>(상위 선택기 + 상황별 하위 정책, SAC/PPO)<br/>→ 1단계 BFM 상대 → Self-Play 승급"]
    SAFE["안전 래퍼 (Run-Time Assurance)<br/>Hard Deck · G/AoA 한계 · 충돌 회피<br/>(X-62A SACS 교훈 반영)"]

    S1 -->|"커리큘럼 초기 상대 &<br/>보상 셰이핑 기준선"| S2
    S2 --> SAFE
    SAFE -->|"L1 VI: FlightCommand<br/>(DEC-013 경계 유지)"| FA["FA / 5·6-DoF 동역학"]
```

### 4.1 ADT·ACE 4대 교훈과 `SwarmFlSim` 설계 매핑

1. **계층적 구조의 우위 (Pope et al. 2023 · LAG 공통 교훈)**:
   - 순수 End-to-End 조종면(aileron/elevator/rudder/throttle) RL은 탐색 공간이 과도해 수렴이 느리고 비행 안전 경계를 자주 침범한다.
   - `SwarmFlSim`은 이미 **MA(상위 전술 결정) ↔ L1 VI(`FlightCommand`) ↔ FA(하위 유도·제어)** 2단 계층(`DEC-013`)을 갖추고 있으므로, **1단계에서 규칙 기반 BFM MA + 안정된 5/6-DoF FA**를 고정한 뒤 **2단계에서 MA 계층만 계층적 DRL(상위 전술 선택기 + 공격/방어/에너지회복 하위 정책, SAC 또는 PPO/MAPPO)**로 교체하는 것이 최적이다.
2. **규칙 기반 커리큘럼 → 자가대전(Self-Play)**:
   - JHU APL이 Red Adversary 난이도 사다리를 제공했듯, `SwarmFlSim`에서도 1단계 규칙 기반 BFM(선회 추격·Lag/Lead Pursuit·이탈 기동)을 `DEC-017` 적 MA 플러그인으로 먼저 구축하면, 2단계 RL 학습의 초기 탐색 실패를 막고 자가대전(Self-Play)으로 안정적으로 이행할 수 있다.
3. **보상 설계(Reward Shaping) 및 안전 래퍼(RTA)**:
   - GTRI·Lockheed Martin 사례처럼 희소 보상(격추 +1 / 피격 -1)만으로는 수렴이 어렵다. **WEZ 진입·유지 보상(거리·각도 연속 함수) + 상대 후방(Aspect/ATA) 셰이핑 + 에너지(비에너지 $E_s$) 유지 + Hard Deck·실속·G-한계 위반 페널티**의 조합이 필수다.
   - X-62A VISTA의 SACS처럼 RL 정책 출력과 FA 사이에 **Run-Time Assurance(안전 래퍼)**를 두어 고도 하한(Hard Deck)·경계·충돌 회피(`ORCA`/`CBF`, `IMP-AGT-085`)를 하드 제약으로 강제한다.
4. **ADT "완전 정보" 한계 극복 — `SwarmFlSim`의 구조적 강점**:
   - ADT는 지연·손실이 없는 완전 정보 환경이었으나, `SwarmFlSim`은 **불완전 데이터링크(`Datalink Emulator`, 지연·손실·재밍)**, **센서 FOV/LOS 탐지(`WP8`)**, **`truth/**` 접근 차단(`DEC-013`)**을 기본 내장하고 있다. 따라서 2단계에서 RNN/GRU 기반 부분 관측(POMDP) 정책이나 다기체 협동(2v2/NvM, ACE TA3 영역)으로 자연스럽게 확장할 수 있다.

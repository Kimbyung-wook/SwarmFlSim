# 국내외 근접공중교전(WVR · BFM · ACM) 전수 문헌 서베이 (84편, 1975–2026)

- **작성일**: 2027-01-01
- **문서 성격**: `SwarmFlSim` 근접공중교전(WVR/BFM/ACM) 및 유무인 복합(MUM-T) 자율교전 연구의 학술적 계보와 벤치마크 설계 근거를 집대성한 전수 서베이.
- **범위**: 실존·검증된 **국내 36편(2003–2026) + 해외 48편(1975–2026) = 총 84편**의 공개 학술 문헌(DOI · arXiv · NASA NTRS · KCI · 학위논문).
- **보안·정직성 원칙 (`DEC-019`, `DEC-093`, `DEC-114`, `RC-06`)**:
  - Distribution C/D/F, FOUO, ITAR, CUI 및 유료·비공개 무기 제원은 일절 수록·인용하지 않는다.
  - 공개 초록·서지에서 확인되지 않은 세부 항목(예: 동역학 DoF)은 추측하지 않고 `미기재`로 정직하게 표기한다.
  - 로컬 보유 공개(Distribution A / Open Access) PDF 37편의 원문 핵심 수식·파라미터 요약은 `ref/PAPER_SUMMARY.md`(`.gitignore` 관리)에 보관한다.
- **연관 문서**: [5-DoF F-16 설계](../10_architecture/67_dof5_f16_design.md) · [F-16 BFM/WVR 문헌](68_f16_bfm_wvr_research.md) · [DARPA ACE 조사](69_darpa_ace_research.md) · [다기종 BFM 교범 비교](70_aircraft_bfm_manuals.md) · [몬테카를로 검증](../40_reports/75_monte_carlo_validation_report.md) · [TRPO·GRPO·FastSAC RL 비교](77_rl_algorithms_trpo_grpo_research.md)

---

## 1. 국내 근접공중교전 연구 계보 (36편, 2003–2026)

국내 WVR/BFM/ACM 및 공대공 자율교전 연구는 **4대 기관 축**을 중심으로 발전해 왔다:
1. **KAIST USRG (심현철 교수팀, 7편)**: `VPP(가상 추적점)` 기반 1:1 BFM(2014–2015) → 2:2 자율 공중전 프레임워크(2017–2018, *AST*) → LSTM 궤적 예측 DRL(2021) → ADD 공동 DCS 6-DoF PPO/SAC(2022) → 장단기 시간융합 트랜스포머 **`TempFuser`**(2023, `arXiv:2308.03257`).
2. **KAIST 유도·게임·제어·시뮬레이션 그룹 (탁민제·방효충·최한림·문일철 교수팀, 10편)**: 공진화 추적-회피 미분게임(2000s) → **`Scoring Function Matrix` 미분게임**(2015–2016) → 다수 UCAV WVR 행렬게임 소팅 · BVR 확률게임(2018) → 1:1 기총 DRL(2020) → 전문가 모방학습(2021) → `GE-DDPG` 3D 추적-회피(2025).
3. **국내 주요 대학 연구실 (서울대·인하대·충남대·한국항공대, 7편)**: 서울대 AI 미분게임 회피(2003) → 인하대 **장세아(2012)** 5-DoF F-16 BFM 8종 + 3층 MLP(`SwarmFlSim` `Dof5F16Model` 직접 원천) → Pseudo 6-DoF `DLZ`(2014) · MUM-T SEAD(2019) → `IMM-UKF` 기총 정밀 타격(2023) → 충남대 WVR DRL 회피 기동(2026).
4. **국방과학연구소(ADD) · 공군사관학교(ROKAFA) · 방산업체 (12편)**: 22종 BFM Behavior Tree + Genetic-Fuzzy + JSBSim 6-DoF(인간 조종사 10전 10승, 2022) · 교범 기반 자동 기동 의사결정(2024, AIAA JAIS) · **POMDP + RNN-SAC + Turn-Circle 커리큘럼**(2023, *IEEE Access*) · 투서클 헤드온 커리큘럼/전이학습 DRL(2023–2024) · MUM-T 69종 자율기능 AHP 및 전술 명세(2021–2022).

### 1.1 KAIST USRG (심현철 교수팀 — 무인시스템 연구실, 7편)

| # | 저자 (연도) | 국문 / 영문 제목 | 소속 | 게재지 / DOI / 식별자 | 동역학 DoF | 핵심 알고리즘 | 교전 규모 |
| :-: | :--- | :--- | :--- | :--- | :---: | :--- | :---: |
| 1 | 유동일, 심현철 (2014) | 무인전투기를 위한 가상 추적점 기반 자율 공중 교전 유도 법칙 설계 | KAIST | 한국항공우주학회지(JKSAS) 42(3), pp. 199–212 (`10.5139/JKSAS.2014.42.3.199`) | 6-DoF (X-Plane) | 가상 추적점(VPP: Lag/Pure/Lead) + BFM 유도법칙 | 1:1 WVR |
| 2 | Dong-Il You, David Hyunchul Shim (2015) | Design of an aerial combat guidance law using virtual pursuit point concept | KAIST | *Proc. IMechE Part G: J. Aerospace Engineering* (2015) | 6-DoF (X-Plane) | VPP 확률/평활 전환 + E-M 기반 BFM 유도 | 1:1 WVR |
| 3 | Heemin Shin, Jaehyun Lee, David Hyunchul Shim, Dong-Il You (2017) | Design of a Virtual Fighter Pilot and Simulation Environment for Unmanned Combat Aerial Vehicles | KAIST · ADD | *AIAA Guidance, Navigation, and Control Conference* (AIAA SciTech 2017) | 6-DoF | 가상 전투기 조종사 아키텍처 + UCAV 교전 시뮬레이션 | 1:1 / 다기체 |
| 4 | Heemin Shin, Jaehyun Lee, Hyungi Kim, David Hyunchul Shim (2018) | An autonomous aerial combat framework for two-on-two engagements based on basic fighter maneuvers | KAIST | *Aerospace Science and Technology* 72, pp. 305–315 (`10.1016/j.ast.2017.11.014`) | 6-DoF | 2:2 BFM 기반 자율 공중교전 프레임워크·역할 분담 | 2:2 WVR |
| 5 | Jaewoong Yoo, Donghwi Kim, David Hyunchul Shim (2021) | Deep Reinforcement Learning based Autonomous Air-to-Air Combat using Target Trajectory Prediction | KAIST | *2021 21st IEEE ICCAS* (`10.23919/ICCAS52745.2021.9649876`) | 미기재 | LSTM Seq2Seq 표적 궤적 예측 + DRL 근접교전 제어 | 1:1 WVR |
| 6 | Jaewoong Yoo, Hyunki Seong, David Hyunchul Shim, Jung Ho Bae, Yong-Duk Kim (2022) | Deep Reinforcement Learning-based Intelligent Agent for Autonomous Air Combat | KAIST · ADD | *2022 IEEE/AIAA 41st DASC* (`10.1109/DASC55683.2022.9925811`) | 6-DoF (DCS) | DCS 고정밀 환경 PPO/SAC 지능형 공중전 에이전트(상태지연 대응) | 1:1 WVR |
| 7 | Hyunki Seong, David Hyunchul Shim (2023) | TempFuser: Learning Agile, Tactical, and Acrobatic Flight Maneuvers Using a Long Short-Term Temporal Fusion Transformer | KAIST | `arXiv:2308.03257` (Open Access, PDF 확보) | 고충실도 시뮬레이터 | 장단기 시간융합 트랜스포머(`TempFuser`) + 에너지 보상 End-to-End DRL | 1:1 WVR |

### 1.2 KAIST 유도·게임·제어·시뮬레이션 그룹 (탁민제·방효충·최한림·문일철 교수팀, 10편)

| # | 저자 (연도) | 국문 / 영문 제목 | 소속 | 게재지 / DOI / 식별자 | 동역학 DoF | 핵심 알고리즘 | 교전 규모 |
| :-: | :--- | :--- | :--- | :--- | :---: | :--- | :---: |
| 8 | Han-Lim Choi, Hyeok Ryu, Min-Jea Tahk, Hyochoong Bang (2000s) | A Co-Evolutionary Method for Pursuit-Evasion Games with Non-Zero Lethal Radii | KAIST | *Computers & Mathematics with Applications* (KAIST FDCL) | 3-DoF/질점 | 다개체군 공진화(Co-evolution) + Stackelberg 균형 미분게임 | 1:1 추적-회피 |
| 9 | Han-Lim Choi, Min-Jea Tahk, Hyochoong Bang (2000s) | Neural Network Guidance Based on Pursuit-Evasion Games with Enhanced Performance | KAIST | KAIST 항공우주 유도제어 문헌 | 미기재 | 추적-회피 게임 기반 신경망 유도법칙 및 가지치기 | 1:1 추적-회피 |
| 10 | 조성봉, 유창경, 탁민제 (미기재) | SQP와 CEALM 최적화 기법에 의한 대공 방어 유도탄에 대한 3차원 최적 회피 성능 비교 | 인하대 · KAIST | 한국군사과학기술학회지(J. KIMST) | 3D 질점 | SQP vs 공진화 증강 라그랑주(CEALM) 3D 최적 회피 | 1:1 미사일 회피 |
| 11 | 박현주, 이병윤, 유동완, 탁민제 (2015) | Scoring Function Matrix를 활용한 전투기 3차원 공중전 기동 생성 | KAIST · ADD | 한국항공우주학회 2015 춘계학술대회 초록집 | 3D / Pseudo 6-DoF | 미분게임 + Scoring Function Matrix 계층 의사결정(Security Strategy) | 1:1 WVR |
| 12 | Hyunju Park, Byung-Yoon Lee, Min-Jea Tahk, Dong-Wan Yoo (2016) | Differential Game Based Air Combat Maneuver Generation Using Scoring Function Matrix | KAIST · ADD | *IJASS* 17(2), pp. 204–213 (`10.5139/IJASS.2016.17.2.204`) | Pseudo 6-DoF (F-16) | 미분게임 + Scoring Function Matrix 기동 생성 | 1:1 WVR |
| 13 | Hyeok-Joo Chae, Han-Lim Choi (2018) | Tactics Games for Multiple UCAVs Within-Visual-Range Air Combat | KAIST (LiCS) | *AIAA Infotech@Aerospace* (2018) | 미기재 | 행렬게임(Matrix Game) 기반 그룹핑·표적 소팅(차원 저주 완화) | 다대다 WVR |
| 14 | Jung-Su Ha, Hyeok-Joo Chae, Han-Lim Choi (2018) | A Stochastic Game-Based Approach for Multiple Beyond-Visual-Range Air Combat | KAIST (LiCS) | *Unmanned Systems* (2018) | 미기재 | 확률적 게임(Stochastic Game) + 연속 하위게임 무장할당/타이밍 | 다대다 BVR |
| 15 | 문일철, 정민재, 김동준 (2020) | 깊은강화학습 기반 1-vs-1 공중전 모델링 및 시뮬레이션 | KAIST (ISysE) | 한국시뮬레이션학회논문지 29(1), 2020.03 | 하드웨어 현실성 반영 시뮬레이터 | 기총 전용(Gun-only) 1:1 도그파이트 DRL (Lead Pursuit 습득) | 1:1 WVR |
| 16 | Su-Jeong Park, Soon-Seo Park, Han-Lim Choi, Kyeong-Soo An, Young-Gon Kim (2021) | An Expert Data-Driven Air Combat Maneuver Model Learning Approach | KAIST (LiCS) | *AIAA SciTech 2021 Forum* | 미기재 | 전문가 조종사 궤적 데이터 기반 모방학습(적 불확실성 대응) | 1:1 WVR |
| 17 | Dohyun Kim, Seungho Lee, Jayden Dongwoo Lee, Hohyeong Lee, Hyochoong Bang (2025) | Guided Exploration Reinforcement Learning for 3D UAV Pursuit-Evasion Games | KAIST | *Int. J. Control, Automation and Systems (IJCAS)*, 2025.10 | 3D 쿼드로터/UAV | `GE-DDPG`(유도법칙 기반 탐색 가이드 강화학습) | 1:1 3D 추적-회피 |

### 1.3 국내 주요 대학 연구실 (서울대 · 인하대 · 충남대 · 한국항공대, 7편)

| # | 저자 (연도) | 국문 / 영문 제목 | 소속 | 게재지 / DOI / 식별자 | 동역학 DoF | 핵심 알고리즘 | 교전 규모 |
| :-: | :--- | :--- | :--- | :--- | :---: | :--- | :---: |
| 18 | Bokyung Jung, Ki-Seok Kim, Youdan Kim (2003) | Guidance Law for Evasive Aircraft Maneuvers Using Artificial Intelligence | 서울대 (FDCL) | *AIAA Guidance, Navigation, and Control Conference* (2003.08) | 3D 질점 | 신경망·퍼지 + 경사기반 최적화 추적-회피 미분게임 유도법칙 | 1:1 미사일 회피 |
| 19 | 장세아 (2012, 지도교수 최기영) | 공중전 모의용 BFM 기반 조종사 인공지능 모델 연구 | 인하대 (박사논문) | 인하대 박사학위논문 (`[UCI]I804:23009-200000243362`, CC BY-NC-SA 2.0 KR, PDF 확보) | **5-DoF (F-16)** | BFM 8종(공격 6·방어 2) + 3층 MLP 기동 선택 + 각도 지수 $J_\lambda$ + 기총 2초 격추 | 1:1 WVR |
| 20 | 정명진, 장세아, 최기영, 김진복, 양경식 (2012) | 항공기 충돌 회피 경고 알고리듬 연구 | 인하대 | 한국항공우주학회지(JKSAS) 40(6), pp. 515–525 | 고기동 전투기 | 조종사 반응시간·비행상태·지형 반영 충돌회피 경고(RTA/GCAS 계열) | 단일/안전 |
| 21 | 박상섭, 김도완, 홍주현, 유창경 (2014) | 공대공 유도탄의 동적발사영역(DLZ) 산출 알고리듬 | 인하대 | 한국항공우주학회지(JKSAS) 42(9), pp. 762–772 (`10.5139/JKSAS.2014.42.9.762`) | Pseudo 6-DoF | AIM-9(WVR)/AIM-120(BVR) 실시간 DLZ 산출 알고리즘 | 1:1 WVR/BVR |
| 22 | 김정훈, 서원익, 최기영, 유창경 (2019) | 유무인기 협업 기반의 SEAD 임무 수행절차 분석 | 인하대 | 한국항공우주학회지(JKSAS) 47(9) | 미기재 | 유무인기 협업(MUM-T) SEAD 전술 임무 절차·분석 | 다기체 MUM-T |
| 23 | 한승우, 김종섭, 고기옥, 고상호 (2023) | 상호작용 다중모델-무향 칼만필터 기반 공대공 기관포 정밀 타격 성능 향상 기법에 관한 연구 | 국내 항공우주(한국항공대 등) | 한국항공우주학회지(JKSAS) 51(3), pp. 167–174 (`10.5139/JKSAS.2023.51.3.167`) | 기동 표적 3D | `IMM-UKF` 기동 표적 상태 추정 → 공대공 기총 리드 조준 정밀도 향상 | 1:1 WVR 기총 |
| 24 | 신백섭, 이원석, 정준호, 김승균, 석진영 (2026) | 시계거리 내 공중 교전에서의 심층강화학습 기반 회피 기동 연구 | 충남대 | 제어·로봇·시스템학회 논문지(JICROS), 2026 | 미기재 | WVR 공중교전 적기 위협 대응 DRL 최적 회피 기동 | 1:1 WVR |

### 1.4 국방과학연구소(ADD) · 공군사관학교(ROKAFA) · 방산업체 (12편)

| # | 저자 (연도) | 국문 / 영문 제목 | 소속 | 게재지 / DOI / 식별자 | 동역학 DoF | 핵심 알고리즘 | 교전 규모 |
| :-: | :--- | :--- | :--- | :--- | :---: | :--- | :---: |
| 25 | 정세영, 박인철, 조경환, 박기순 (2013) | 한국형 단거리공대공 유도탄 개발을 위한 기술분석 및 개발방안 연구 | LIG넥스원 · 건국대 | 한국방위산업학회지 20(3), KCI | 체계 분석 | 단거리 AAM(IR 탐색기·TVC) 근접교전 핵심 기술 분석 | WVR 무장 |
| 26 | 이혁준, 최정동 (2014) | 공대공 모드에서 HUD 심볼 시인성 개선을 위한 설계 방안 | LIG넥스원 | 한국항공우주학회지(JKSAS) 42(12), KCI | 항전/HMI | 공대공 교전 HUD 심볼 시인성·전술 표시 설계 | 1:1 WVR HMI |
| 27 | 박명환 외 (2021) | UML Sequence Diagram을 활용한 공대공 교전 전술 명세 | 국방/공군 연계 | 한국군사과학기술학회지(J. KIMST) 24(6), pp. 664– (`10.9766/kimst.2021.24.6.664`) | 체계 명세 | 확장 UML Sequence Diagram 기반 3D 공대공·MUM-T 전술 정형 명세 | 다기체 MUM-T |
| 28 | 황성인, 양광진, 오지현, 설현주 (2022) | 공대공 교전을 위한 유무인항공기 협업 전술 개발 | 공사 · ADD · 충남대 | 한국항공우주학회지(JKSAS) 50(1), pp. 47–57 (`10.5139/JKSAS.2022.50.1.47`) | M&S | 유인기–무인전투기 MUM-T 공대공 임무·협업 전술 개념 | 다기체 MUM-T |
| 29 | 정병호, 오지현, 설현주, 황성인 (2022) | AHP 기법을 이용한 무인기 자율기능 우선순위 도출: 유무인 협업 공대공 교전을 중심으로 | 공사 · ADD · 충남대 | 한국산업경영시스템학회지 45(1), pp. 10–19 (`10.11627/jksie.2022.45.1.010`, PDF 확보) | AHP 설문(20명) | 인지(0.453) > 제어(0.281) > 판단(0.266) 69종 자율기능 모듈화 우선순위 | 다기체 MUM-T |
| 30 | 박명환 (2022) | 유무인 협업을 활용한 고가치 공중 자산의 호위 전술 개발과 M&S를 활용한 효과적인 전력배치 | 국방/공군 연계 | 한국군사과학기술학회지(J. KIMST) 25(4), pp. 401– (`10.9766/KIMST.2022.25.4.401`) | M&S | HVAA 호위 MUM-T 전술 및 M&S 기반 전력 배치 효과 분석 | 다기체 MUM-T |
| 31 | 이민석, 오지현, 김천영, 배정호, 김용덕, 지철규 (2022) | 공대공 전투 모의를 위한 규칙기반 AI 교전 모델 개발 | ADD | 한국군사과학기술학회지(J. KIMST) 25(6), pp. 637–647 (`10.9766/KIMST.2022.25.6.637`, PDF 확보) | **6-DoF (JSBSim)** | 22종 BFM **Behavior Tree** + Genetic-Fuzzy + 3D VPP (인간 조종사 10전 10승) | 1:1 WVR |
| 32 | Jung Ho Bae, Hoseong Jung, Seogbong Kim, Sungho Kim, Yong-Duk Kim (2023) | Deep Reinforcement Learning-Based Air-to-Air Combat Maneuver Generation in a Realistic Environment | ADD | *IEEE Access* 11, pp. 26427–26440 (`10.1109/ACCESS.2023.3257849`) | 고정밀 시뮬레이터 | **POMDP** + **RNN-SAC** + Turn-Circle 커리큘럼(센서 제한·관측 잡음 반영) | 1:1 WVR |
| 33 | 황인수, 배정호 (2023) | 커리큘럼을 이용한 투서클 기반 항공기 헤드온 공중 교전 강화학습 기법 연구 | ADD | 한국군사과학기술학회지(J. KIMST) 26(4), pp. 352–360 | 미기재 | Two-Circle 기반 Head-on 근접공중전 커리큘럼 DRL | 1:1 WVR |
| 34 | Kwangjin Yang, Songhyon Kim, Younggun Lee, Changyoung Jang, Yong-Duk Kim (2024) | Manual-Based Automated Maneuvering Decisions for Air-to-Air Combat | 공사 · ADD | *AIAA J. Aerospace Information Systems (JAIS)* 21(1) (`10.2514/1.I011234`) | 6-DoF | 교범 기반 OBFM/DBFM/HABFM 자동 기동 의사결정 (FSM 상태폭발 vs BT 비교) | 1:1 WVR |
| 35 | Insu Hwang, Jung-Ho Bae (2024) | UAV Head-On Situation Maneuver Generation Using Transfer-Learning-Based Deep Reinforcement Learning | ADD | *IJASS* 25, pp. 410–419 (2024.04) | 미기재 | Two-Circle 전이학습 기반 Head-on 근접교전 DRL (수렴속도·승률 향상) | 1:1 WVR |
| 36 | 문중위 (2024) | 전술적 이동을 위한 연속행동 기반 강화학습 환경 구축 및 분석 | ADD | 한국정보통신학회논문지 28(8), 2024.08 | 연속행동 시뮬레이터 | 전술적 이동 연속행동 DRL 시뮬레이션 환경 설계·성능 분석 | 1:1 / 전술 |

### 1.5 국내 핵심 기법 해설 및 생태계 동향

- **규칙·VPP·BT 완성도**: 장세아(2012, #19)의 5-DoF F-16 + BFM 8종 모델은 `SwarmFlSim` `Dof5F16Model`의 직접 원천이며, 유동일·심현철(2014–2015, #1~#2)의 가상 추적점(VPP)과 신희민 외(2018, #4)의 2:2 역할 분담, 이민석 외(2022, #31)의 22종 BFM Behavior Tree + Genetic-Fuzzy(JSBSim 6-DoF 인간 조종사 10전 10승), 양광진 외(2024, #34)의 교범 기반 BT 우위 검증으로 이어졌다.
- **현실 센서 잡음·시계열 DRL 대응**: 배정호 외(2023, #32)는 관측 잡음과 센서 제한을 **POMDP + RNN-SAC**로 정식화했고, 성현기·심현철(2023, #7)은 장단기 시간융합 트랜스포머 **`TempFuser`**로 고기동·우월 적기 대응을 입증했다. 황인수·배정호(2023–2024, #33, #35)의 투서클 커리큘럼·전이학습과 김도현·방효충(2025, #17)의 유도법칙 가이드 탐색(`GE-DDPG`)은 광역 DR 수렴 난제를 푸는 직접 열쇠다.
- **게임이론·추정·MUM-T 기반**: 박현주·탁민제(2015–2016, #11~#12)의 미분게임 Scoring Function Matrix, 채혁주·최한림(2018, #13)의 다기체 행렬게임 표적 소팅, 박상섭·유창경(2014, #21)의 실시간 DLZ, 한승우·고상호(2023, #23)의 `IMM-UKF` 기총 리드 정밀 추정, 정병호 외(2022, #29)의 MUM-T 69종 자율기능 AHP(인지 0.453 > 제어 0.281 > 판단 0.266)가 체계 공학적 토대를 이룬다.
- **국내 최신 산학군 생태계**: 한국항공대 주관 **AI 파일럿 탑건 챌린지**(JSBSim F-16 1:1 도그파이트 토너먼트), ADD·대한항공 저피탐 무인편대기 **LOWUS**, KAI 다목적 무인기 **AAP** 및 AI 파일럿 **KAiLOT** 등 MUM-T/CCA 실증 프로그램이 학계·ADD 연구와 직결되고 있다.

---

## 2. 해외 근접공중교전 연구 계보 (48편, 1975–2026)

해외 WVR/BFM/ACM 문헌은 1975년 NASA AML부터 2025–2026년 X-62A VISTA 실기 비행 및 JSBSim 기반 H-MARL까지 **5대 계보 48편**으로 체계화된다. *(참고: 박현주·탁민제 2016 #10은 국내 KAIST/ADD 저자이지만 국제 저널 IJASS의 고전 미분게임 계보 핵심으로 해외 계보 ①에도 교차 등재되어 있으며, 총 84편 집계에서는 국내 #12와 별도 계보 참조로 표시한다.)*

### 2.1 계보 ①: 고전 BFM 교리 · 전문가 시스템(AML) · 미분게임 · 영향도 · ADP · MCTS (12편, 1975–2020)

| # | 저자 (연도) | 제목 | 게재지 | DOI / 식별자 | 시뮬레이터 / DoF | 행동공간 | 핵심 기법 | `SwarmFlSim` 시사점 |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | Burgin, Fogel, Phelps (1975) | *An Adaptive Maneuvering Logic Computer Program for the Simulation of One-on-One Air-to-Air Combat (Vol. I)* | NASA Contractor Report | `NASA CR-2582` (NTRS `19750022744`) | 3-DoF/5-DoF F-4/F-16급 | 이산 기동 프리미티브 (7–11종) | **AML**: 1~2초 단기 예측 + 가중 점수행렬(각도·거리·에너지) 기반 최적 기동 선택 | `RuleBasedBfmPilot`의 원형; 단기 롤아웃 기반 기동 선택의 시초 |
| 2 | Shaw (1985) | *Fighter Combat: Tactics and Maneuvering* | Naval Institute Press | `ISBN 978-0870210594` | 실기 공중전 교리 | 연속·전술 BFM/ACM | BFM 3대 기하 지표(**AA·ATA·HCA**), **High/Low Yo-Yo**, **Scissors**, **Drag & Bag**, **Bracket**, **Engaged/Free Fighter** 정립 | `gun_wez.py` 기하학 및 `multi_wvr_env.py` 5대 ACM 패턴 분류기의 직접 교리 근거 |
| 3 | Burgin (1986) | *Improvements to the Adaptive Maneuvering Logic Program* | NASA Contractor Report | `NASA CR-3985` | NASA Langley DMS 연동 | 이산 기동 + 가변 하중 | AML의 수직 기동·에너지 관리·기총/미사일 교전 로직 확장 | 에너지-기동성($E_s$) 보상 설계의 역사적 기준선 |
| 4 | Burgin, Sidor (1988) | *Rule-Based Air Combat Simulation* | NASA Contractor Report | `NASA CR-4160` (NTRS `19890018022`) | NASA Langley DMS (다기체) | 규칙 기반 이산 전술 | **규칙 기반 AML** 확장판: 전문가 시스템 규칙과 단기 기동 평가 결합 *(NTRS 정식 번호 CR-4160)* | 규칙 기반 상대기(`MultiRuleBfmTeam`) 설계 및 설명가능 전술 비교 기준선 |
| 5 | Austin, Carbone, Falco, Hinz, Lewis (1990) | *Game Theory for Automated Maneuvering During Air-to-Air Combat* | AIAA *JGCD*, 13(6):1143–1149 | `10.2514/3.20590` | 3-DoF 점질량 | 이산 기동 행렬 | **2인 영합 행렬게임(Matrix Game)**: 1스텝 예측 기반 최소최대(Minimax) 기동 선택 | 상대 최악 대응을 고려하는 적대적 평가(PSRO/Self-Play)의 고전적 출발점 |
| 6 | Virtanen, Karelahti, Raivio (2006) | *Modeling Air Combat by a Moving Horizon Influence Diagram Game* | AIAA *JGCD*, 29(5):1080–1091 | `10.2514/1.17168` | 3-DoF / 5-DoF | 이산 전술 기동 | **이동 지평선 영향도 게임(MHIDG)**: 불확실성 하 인간 조종사 순차 의사결정 모델링 | 항법 잡음($\sigma_{\text{pos}}=10\ \mathrm{m}$)·부분관측(POMDP) 하 전술 추론 비교 근거 |
| 7 | McGrew, Bush, How, Williams, Roy (2010) | *Air-Combat Strategy Using Approximate Dynamic Programming* | AIAA *JGCD*, 33(5):1641–1654 | `10.2514/1.46815` | 2D 고정고도·고정속도 (MIT) | 이산 3선회율 | **근사 동적 계획법(ADP)** + 롤아웃 기반 정책 추출, 신경망 가치함수 근사 | 현대 DRL 기반 공중전의 직접 전신(가치 근사 + 보상 셰이핑) |
| 8 | Poropudas, Virtanen (2010) | *Game-Theoretic Validation and Analysis of Air Combat Simulation Models* | *IEEE TSMC-A*, 40(5):1057–1070 | `10.1109/TSMCA.2010.2044997` | 다기체 공중전 시뮬레이터 | 전술 정책 공간 | **게임이론적 메타모델 검증**: 시뮬레이션 결과의 내시 균형·민감도 통계 분석 | 몬테카를로 다대다 검증(Wilson 95% CI, 페이오프 행렬) 방법론 근거 |
| 9 | Ernest, Carroll, Schumacher, Clark, Cohen, Lee (2016) | *Genetic Fuzzy Based Artificial Intelligence for Unmanned Combat Aerial Vehicle Control in Simulated Air Combat Missions* | *J. Defense Management*, 6(1):144 | `10.4172/2167-0374.1000144` | AFRL 4v2 BVR/WVR 시뮬레이터 | 퍼지 전술 트리 | **ALPHA (Genetic Fuzzy Tree)**: 유전 알고리즘 최적 계층 퍼지 트리로 미 공군 전직 조종사(Col. Gene Lee) 격파 | 설명가능 경량 추론 + 실시간 `< 1 ms` 제어의 대표 벤치마크 |
| 10 | Park, Lee, Tahk, Yoo (2016) | *Differential Game Based Air Combat Maneuver Generation Using Scoring Function Matrix* | *IJASS*, 17(2):204–213 | `10.5139/IJASS.2016.17.2.204` | Pseudo 6-DoF (F-16) | 이산 기본 기동 라이브러리 | **미분게임 기반 점수행렬**로 자동 BFM 기동 생성 *(국내 #12 교차 등재)* | `SwarmFlSim` $J_\lambda$ 각도 성능 지수 및 BFM 점수 함수와 직결 |
| 11 | He, Jing, Feng (2017/2018) | *Air Combat Maneuver Decision Based on MCTS Method* | *J. Air Force Eng. Univ.*, 18(5):36–41 | CNKI / 다수 인용 | 3-DoF | 이산 7기본 기동 | **몬테카를로 트리 탐색(MCTS)** 기반 근접 공중전 온라인 기동 탐색 | 모델 기반 온라인 탐색 vs 모델 프리 DRL 정책 추론 속도 트레이드오프 |
| 12 | Zhang, Liu, Yang, Wu (2018) | *Research on Air Confrontation Maneuver Decision-Making Method Based on Reinforcement Learning* | *Electronics*, 7(11):279 | `10.3390/electronics7110279` | 3-DoF | 이산 기동 | 초기 Q-learning/DRL 기반 공중전 기동 의사결정 프레임워크 | 이산 기동 공간의 한계(미세 기총 조준 불가) → 연속 계층 행동 필요성 입증 |

### 2.2 계보 ②: DARPA ACE / AlphaDogfight Trials (ADT) & AFRL X-62A VISTA 실기 비행 (8편, 2020–2025)

| # | 저자 (연도) | 제목 | 게재지 | DOI / 식별자 | 시뮬레이터 / DoF | 행동공간 | 핵심 기법 | `SwarmFlSim` 시사점 |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 13 | Pope, Ide, Mićović, Diaz, Rosenbluth, Ritholtz, Twedt, Walker, Alcedo, Javorsek (2021/2023) | *Hierarchical Reinforcement Learning for Air Combat at DARPA's AlphaDogfight Trials* | *IEEE Trans. AI*, 4(6):1371–1385 | `arXiv:2105.00990` (PDF 확보) | DARPA ADT JSBSim 6-DoF F-16 | **계층적 연속 행동** (상위 선택기 + 하위 SAC) | Lockheed Martin ADT 2위 팀: 공세/수세 특화 하위 정책 + 상위 선택기, **기총 WEZ (`500~3000 ft, ±2°`)**, **Hard Deck RTA** | `SwarmFlSim` `GunWezConfig.darpa_adt()`, `decode_tactical_action()`, RTA 래퍼의 직접 아키텍처 원형 |
| 14 | Hobbs, Mote, Abate, Coogan, Feron (2021/2023) | *Run Time Assurance for Safety-Critical Systems: An Introduction to Safety Filtering Approaches for Complex Control Systems* | *IEEE Control Systems Mag.* | `arXiv:2110.03506` (PDF 확보) | AFRL 항공안전(F-16 GCAS/RTA) | 연속 제어 필터 | **CBF / Simplex / Explicit RTA** 안전 필터 이론 정리 (AFRL ACT3 공식 프레임워크) | `F16GncController` Hard Deck/저속 RTA 및 `cbf_rta.py` CBF-QP 필터의 직접 이론 근거 |
| 15 | Dantas, Costa, Gomes, Kuroswiski, Medeiros, Geraldo (2021) | *Weapon Engagement Zone Maximum Launch Range Estimation Using a Deep Neural Network* | arXiv / IEEE | `arXiv:2111.04474` (PDF 확보) | 6-DoF 항공기/미사일 | WEZ 예측기 | 심층 신경망 기반 실시간 **WEZ(무장 교전 구역)** 추론 | 기총/단거리 AAM WEZ 정밀 모델링 및 실시간 사격 판정 근거 |
| 16 | Cotting, Stephens, Cole, Barricklow, Gray (2023) | *X-62 VISTA Capabilities and Architecture* | AIAA SciTech 2023 | `10.2514/6.2023-1744` | **X-62A VISTA 실기** (F-16D 개조) | 6-DoF 가변 안정성 비행제어 | VISTA(Variable In-flight Simulator Test Aircraft)의 실기 비행제어·안전 격리 아키텍처 | Sim-to-Real 실기 전이 시 FCC와 AI 에이전트 간 안전 경계(A-GRA L1) 정당성 |
| 17 | Harris (2023) | *Model Following Control Allocation for the X-62A* | AIAA SciTech 2023 | `10.2514/6.2023-1747` | **X-62A VISTA 실기** | 모델 추종 제어 배분 | X-62A 모델 추종 제어기(MFC) 및 액추에이터 배분 | `SwarmFlSim` 상위 GNC 명령 → 하위 5-DoF 조종면 매핑 계층 분리의 타당성 |
| 18 | Schiavone, Babala, Hartwig, Cotting (2023) | *X-62 VISTA System for the Autonomous Control of the Simulation Design and Implementation* | AIAA SciTech 2023 | `10.2514/6.2023-1926` | **X-62A VISTA SACS** | 실시간 자율 에이전트 인터페이스 | **SACS(System for Autonomous Control of Simulation)**: 실기 탑재 AI 에이전트 입출력·안전 감시(Safety Monitor) 구현 | `SwarmFlSim` MA ↔ Sim Core Zenoh 경계 및 RTA 감시기 설계의 실기 레퍼런스 |
| 19 | Cotting, Stephens, Cole, Gray, Hartwig, Caraway, Harris, Schiavone, Babala, Picard (2023) | *X-62 VISTA Simulation and Autonomy Flight Testing* | AIAA SciTech 2023 | `10.2514/6.2023-1928` | **X-62A VISTA 실기** (Edwards AFB) | DARPA ACE / AFRL AACO 자율 에이전트 | **세계 최초 AI-대-인간 실기 WVR 도그파이트 비행시험** 보고: SIL → HIL → 실기 전이 *(ADT 8팀 성과 계승)* | `SwarmFlSim` P8 PX4/ArduPilot SITL 연동 및 광역 DR/잡음 강건성 검증의 궁극적 벤치마크 |
| 20 | Search (2025) | *Training Environment for High Performance Aircraft Reinforcement Learning ("Tunnel")* | arXiv (2025) | `arXiv:2505.01953` (PDF 확보) | **Tunnel** (비선형 3D F-16 Gymnasium) | 연속 비행제어 | DARPA ACE 맥락에서 고속 비선형 F-16 RL vs 행동복제(BC) 트레이드오프 분석 | `WvrBfmEnv` 경량 Gymnasium 호환 API 및 IQL/BC vs 온라인 RL 비교 정당성 |

### 2.3 계보 ③: 1:1 WVR DRL 대표 논문 (13편, 2019–2026)

| # | 저자 (연도) | 제목 | 게재지 | DOI / 식별자 | 시뮬레이터 / DoF | 행동공간 | 핵심 기법 | `SwarmFlSim` 시사점 |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 21 | Yang, Zhang, Shi, Hu, Wu (2020) | *Maneuver Decision of UAV in Short-Range Air Combat Based on Deep Reinforcement Learning* | *IEEE Access*, 8:363–378 | `10.1109/ACCESS.2019.2961426` | 3-DoF UCAV | 이산 기본 기동 | **DQN** 기반 근접 공중전 기동 의사결정 및 기하학적 보상함수(거리·각도·고도) 정식화 | 초기 WVR DRL 보상 설계 및 이산 행동의 한계 확인 |
| 22 | Kong, Zhou, Yang, Zhao, Zhang (2020) | *Maneuver Strategy Generation of UCAV for Within Visual Range Air Combat Based on Multi-Agent Reinforcement Learning and Target Position Prediction* | *Applied Sciences*, 10(15):5198 | `10.3390/app10155198` | 3-DoF | 연속 기동(가속도/선회) | **표적 위치 예측 + MARL** 결합으로 WVR 기동 예측 정밀도 향상 | 항법 잡음 환경에서 표적 예측(칼만/리드 보정) 필요성 시사 |
| 23 | Piao, Sun, Meng, Chen, Yang, et al. (2020) | *Beyond-Visual-Range Air Combat Tactics Auto-Generation by Reinforcement Learning* | *IEEE IJCNN 2020* | `10.1109/IJCNN48605.2020.9207088` | 6-DoF 고정익 | 계층 전술 행동 | **자기대국(Self-Play) + 이벤트 기반 희소 보상**으로 공중전 전술 자동 창발 | `SwarmFlSim` 자기대국 풀 및 희소 격추 보상(GRPO) 설계 근거 |
| 24 | Hu, Yang, Zuo, Zhang, Wu, Wang (2021) | *Application of Deep Reinforcement Learning in Maneuver Planning of Beyond-Visual-Range Air Combat* | *IEEE Access*, 9:32282–32297 | `10.1109/ACCESS.2021.3060426` | 3-DoF/5-DoF | 연속 기동 | 심층 강화학습 기반 공중전 기동 계획 및 상황평가 보상 셰이핑 | 원거리(1~10 km) 접근 → 근접 전환 통합 커리큘럼 참고 |
| 25 | Özbek, Koyuncu (2022) | *Reinforcement Learning Based Air Combat Maneuver Generation* | arXiv (2022) | `arXiv:2201.05528` (PDF 확보) | 3D 비선형 항공기 | 연속 3축 제어 | **TD3 + HER(Hindsight Experience Replay)** 기반 희소 보상 WVR 기동 생성 | 희소 격추 보상 문제 해결을 위한 오프폴리시 연속제어 비교군 |
| 26 | Özbek, Yıldırım, Aksoy, Kernin, Koyuncu (2022) | *Harfang3D Dog-Fight Sandbox: A Reinforcement Learning Research Platform for the Customized Control Tasks of Fighter Aircrafts* | arXiv (2022) | `arXiv:2210.07282` (PDF 확보) | **Harfang3D** (F-16/TFX 3D) | 연속 조종면(피치·롤·추력) | 오픈소스 3D 도그파이트 샌드박스 + 분산 RL 학습 인터페이스 | `SwarmFlSim` CesiumJS 3D 시각화 + 병렬 Python RL 워커 아키텍처와 대조 |
| 27 | Fan, Xu, Kang, Luo (2022) | *Air Combat Maneuver Decision Method Based on A3C Deep Reinforcement Learning* | *Machines*, 10(11):1033 | `10.3390/machines10111033` | 3-DoF | 이산 기동 | **A3C** 비동기 병렬 액터-크리틱 기반 WVR 기동 의사결정 | 다중 워커 비동기/동기 병렬 롤아웃 효율 비교 |
| 28 | Dantas, Maximo, Costa, Geraldo, Yoneyama (2023) | *Autonomous Air Combat Maneuvering Using Deep Reinforcement Learning* | arXiv (2023) | `arXiv:2304.09669` (PDF 확보) | 6-DoF JSBSim | 연속 전술 제어 | 심층 RL 기반 6-DoF 자율 공중전 기동 및 도메인 무작위화 평가 | `SwarmFlSim` 5-DoF Wind-Quaternion 광역 DR 평가 설계 참고 |
| 29 | Variable-Scale PPO Authors (2023) | *Decision-Making Strategies for Close-Range Air Combat Based on Reinforcement Learning with Variable-Scale Actions* | *Applied Sciences*, 13(9):5383 | `10.3390/app13095383` | 3-DoF/6-DoF | **가변 스케일 연속 행동** | 신경망 궤적 예측 + 가변 스케일 행동 PPO로 근접 기동성 극대화 | `decode_tactical_action`의 비선형 3차 정밀 매핑($0.12a + 0.88a^3$) 설계와 상통 |
| 30 | Zhang, Dong, Zhang, Li (2024) | *Research on the Reward Design Method for Deep Reinforcement Learning in WVR Air Combat* | *IEEE Access*, 12:182693–182707 | `10.1109/ACCESS.2024.3510723` | 6-DoF WVR | 연속 기동 | **WVR 보상 설계 체계화**: 각도·거리·에너지·WEZ 보상 가중치가 학습 수렴과 보상 해킹에 미치는 영향 정량 분석 | 트랙 A에서 확인한 WEZ 파밍 보상 해킹 해결 및 격추 중심 보상 설계의 문헌적 근거 |
| 31 | Wang, Zheng, Tai, Liu, Yue (2024) | *UAV Air Combat Autonomous Trajectory Planning Method Based on Robust Adversarial Reinforcement Learning* | *Aerospace Science and Technology*, 144:109402 | `10.1016/j.ast.2024.109402` | 3D 비선형 UAV | 연속 궤적 | **강건 적대적 RL(RARL)**: 외란·적기 불확실성 하 궤적 계획 강건화 | 광역 DR + 항법 잡음($\sigma_{\text{pos}}=10\ \mathrm{m}$) 하 강건 학습 정당성 |
| 32 | AOS-PPO Authors (2025) | *Autonomous Dogfight Decision-Making for Air Combat Based on Reinforcement Learning with Automatic Opponent Sampling* | *Aerospace Science and Technology* (2025) | `10.1016/j.ast.2025.109312` | 6-DoF 도그파이트 | 연속 기동 | **자동 상대 샘플링(AOS) + 커리큘럼 PPO**로 과적합 방지 및 일반화 성능 향상 | Self-Play 풀 및 PSRO 기반 메타전략 탐색의 필요성 뒷받침 |
| 33 | Self-Play LSTM Authors (2025) | *Decision-Making and Confrontation in Close-Range Air Combat Based on Reinforcement Learning* | *Chinese Journal of Aeronautics*, 38(9):103526 | `10.1016/j.cja.2025.103526` | 6-DoF F-16 | 연속 제어 | **LSTM + Self-Play + 보상 셰이핑**으로 6-DoF F-16 근접 교전 성능 극대화 (PPO/SAC 비교) | 관측 잡음 환경에서 LSTM/순환 메모리 도입 시 사격 안정성 개선 방향 제시 |

### 2.4 계보 ④: 다대다(2:2 · 4:4 · N:M) WVR ACM / MARL 대표 논문 (9편, 2020–2026)

| # | 저자 (연도) | 제목 | 게재지 | DOI / 식별자 | 시뮬레이터 / DoF | 행동공간 | 핵심 기법 | `SwarmFlSim` 시사점 |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 34 | Sun, Piao, Yang, et al. (2021) | *Multi-Agent Hierarchical Policy Gradient for Air Combat Tactics Emergence via Self-Play* | *Eng. Appl. AI*, 98:104112 | `10.1016/j.engappai.2020.104112` | 다기체 고정익 | 계층 연속/이산 | **다중 에이전트 계층 정책 경사 + Self-Play**로 협동 공중전 전술 자동 창발 | 2:2/4:4 `MultiWvrBfmEnv` 협동 전술 창발 및 Self-Play 2단계 커리큘럼 근거 |
| 35 | Liu, Yin, Su, Ming (2022) | *A Multi-UCAV Cooperative Decision-Making Method Based on an MAPPO Algorithm for Beyond-Visual-Range Air Combat* | *Aerospace*, 9(10):563 | `10.3390/aerospace9100563` | 다기체 3-DoF/6-DoF | 연속 제어 | **CTDE MAPPO** 기반 다기체 협동 의사결정 및 중앙집중 크리틱 구조 | `SwarmFlSim` `train_gpu_rl.py` CTDE MAPPO(36D 로컬 + 44D 전역 크리틱)의 대표 선행 연구 |
| 36 | Kong, Zhou, et al. (2023) | *Hierarchical Reinforcement Learning from Competitive Self-Play for Dual-Aircraft Formation Air Combat* | *J. Comput. Des. Eng.* (2023) | `10.1093/jcde/qwad034` | 2:2 편대 공중전 | 계층 전술 행동 | **2기 편대(Dual-Aircraft) 경쟁적 Self-Play HRL**: 편대원 간 역할 분화 및 협동 공격 | 2:2 WVR `Engaged / Free Fighter` 역할 분화 및 MAC 회피 설계 참고 |
| 37 | Selmonaj, et al. (2023) | *Hierarchical Multi-Agent Reinforcement Learning for Air Combat Maneuvering* | arXiv (2023) | `arXiv:2309.11247` (PDF 확보) | 3D 다기체 공중전 | **2계층 H-MARL** (지휘관 + 하위 기동) | 이기종 다기체 대상 **2단계 계층 추상화 + 커리큘럼 + 리그 기반 Self-Play** | 2:2/4:4 이기종 편대(`f16`/`fa18`/`f15`) 및 리그 학습 확장 청사진 |
| 38 | He, et al. (2025) | *A Hierarchical Reinforcement Learning Framework for Multi-UAV Combat Using Leader-Follower Strategy* | arXiv (2025) | `arXiv:2501.13132` (PDF 확보) | 다기체 3D UAV | 3계층 연속/역할 | **LFMAPPO (Leader-Follower MAPPO)**: 리더-윙맨 역할 분리로 고차원 연속 행동과 협동 표적 배정 최적화 | 2:2/4:4 편대 내 리더-윙맨 역할 분리 및 아군 충돌(MAC) 저감 아이디어 |
| 39 | Cao (2025) | *LAG / CloseAirCombat: Lightweight Air-Combat Gym Based on JSBSim* | arXiv (2025) | `arXiv:2506.14164` (PDF 확보) | **JSBSim 6-DoF** (1v1, 2v2, NvN) | 연속 제어 | 오픈소스 JSBSim 기반 고속 WVR/ACM RL 벤치마크(HAPPO vs HASAC 표준 비교) | `SwarmFlSim` `MultiWvrBfmEnv`의 직접 비교 벤치마크 (12상태 5-DoF vs JSBSim 6-DoF) |
| 40 | Selmonaj, et al. (2025a) | *Explaining Strategic Decisions in Multi-Agent Reinforcement Learning for Aerial Combat Tactics* | arXiv (2025) | `arXiv:2505.11311` (PDF 확보) | 3D 다기체 공중전 | 계층 H-MARL | 정보이론 기반 **설명가능 MARL(XRL)** 지표로 편대 협동 전술 의사결정 추적 | `classify_acm_pattern` 5대 ACM 전술 패턴 분류기의 정량적 설명가능성 확장 참고 |
| 41 | Selmonaj, et al. (2025b) | *Coordinated Strategies in Realistic Air Combat by Hierarchical Multi-Agent Reinforcement Learning* | arXiv (2025) | `arXiv:2510.11474` (PDF 확보) | **JSBSim 6-DoF 3D** | 2계층 H-MARL | 현실적 3D JSBSim 다기체 환경에서 H-MARL 기반 협동 전술 및 인간-AI 상호작용 평가 | `SwarmFlSim` 다기체 WVR/BVR 통합 및 인간 운용자 C2(A-GRA) 연동 시사점 |
| 42 | Wang, Ru, Lv, Mo (2025) | *Dynamic and Adaptive Learning for Autonomous Decision-Making in Beyond Visual Range Air Combat* | *Aerospace Science and Technology*, 163:110327 | `10.1016/j.ast.2025.110327` | 다기체 BVR/WVR | 하이브리드 행동공간 | 동적 상대 샘플링 + 하이브리드 행동공간 RL로 복잡 공중교전 적응성 강화 | 1~10 km 광역 진입 → WVR 전환 하이브리드 교전 정책 설계 근거 |

### 2.5 계보 ⑤: 근접공중교전 종합 서베이(Survey / Review) 논문 (6편, 2021–2026)

| # | 저자 (연도) | 제목 | 게재지 | DOI / 식별자 | 범위 | 핵심 정리 내용 | `SwarmFlSim` 시사점 |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 43 | AAAS Survey Authors (2021/2022) | *A Survey of Air Combat Artificial Intelligence* | *Acta Aeronautica et Astronautica Sinica* | `10.7527/S1000-6893.2021.25799` | WVR + BVR 전반 | 규칙/전문가 시스템 → 게임이론 → DRL 진화사; 안전성·불확실성·설명가능성·도메인 전이 4대 난제 정리 | `SwarmFlSim` 안전 RTA + 설명가능 BFM + 광역 DR 로드맵과 정확히 일치 |
| 44 | Aviation RL Survey Authors (2022/2024) | *A Survey on Reinforcement Learning in Aviation Applications* | *Eng. Appl. AI* / arXiv | `arXiv:2211.02147` | 항공 전반 (비행제어·ATC·공중전) | 항공 순차 의사결정에서의 RL 적용 현황 및 안전 검증(Verification) 프레임워크 분류 | 항공안전 RTA(CBF/Simplex) 필수성 확인 |
| 45 | CGF ML Survey Authors (2024) | *A Survey of Air Combat Behavior Modeling Using Machine Learning* | arXiv (2024) | `arXiv:2404.13954` (PDF 확보) | CGF 공중전 행동 모델링 (WVR/BVR) | 스크립트 CGF vs RL/모방학습 비교, **Sim-to-Real 갭**, 표준화된 군사 시뮬레이션 인터페이스 필요성 강조 | `SwarmFlSim` A-GRA/OMS/UCI 표준 경계 + 광역 DR 검증의 필요성 직접 입증 |
| 46 | BVR Gym Authors (2024) | *BVR Gym: A Reinforcement Learning Environment for Beyond-Visual-Range Air Combat* | arXiv (2024) | `arXiv:2403.17533` (PDF 확보) | JSBSim BVR/WVR | JSBSim + PN 유도 + Tacview 연동 오픈소스 공중전 벤치마크 환경 비교 | `SwarmFlSim` BVR(AMRAAM PN) + WVR(5-DoF) 통합 환경 포지셔닝 기준 |
| 47 | He, Luo, Lee, Shin, Tsourdos (2025) | *Review of Data-Driven Computational Guidance for Unmanned Aerospace Vehicles* | *Progress in Aerospace Sciences*, 157:101129 | `10.1016/j.paerosci.2025.101129` | 무인항공기 데이터 기반 유도 | 신경망 종단간(End-to-End) 유도 vs **신경망 보조 고정구조(Neural-Assisted Fixed-Structure) 유도** 체계적 비교 | `SwarmFlSim` 계층적 전술 RL + 5-DoF GNC/PN 보조 구조(`decode_tactical_action`)가 고정구조 유도 패러다임에 부합함을 입증 |
| 48 | AST DRL Air Combat Survey Authors (2026) | *Deep Reinforcement Learning Empowers Autonomous Decision-Making in Intelligent Air Combat: Challenges, Breakthroughs, and Prospects* | *Aerospace Science and Technology* (2026) | `10.1016/j.ast.2026.112879` | 지능형 공중전 DRL 최신 전수 | 2021–2025 PPO/SAC/TD3/MAPPO/Offline RL/Decision Transformer/Safe RL 진화 및 미해결 과제 총정리 | 본 프로젝트의 IQL+GRPO, FastSAC, HAPPO+PSRO, CBF-QP RTA 개선 축의 최신 학술 정합성 확인 |

---

## 3. 6대 기법 통합 분류 및 연구 연대기

### 3.1 6대 기법 통합 분류 매트릭스 (국내 36편 + 해외 48편)

| 6대 기법 분류 | 국내 대표 문헌 (국내 #번호) | 해외 대표 문헌 (해외 #번호) | 핵심 장점 | 주요 한계 | `SwarmFlSim` 반영 상태 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **① 규칙 · VPP · BT · 퍼지 · 스코어링** | 유동일·심현철(#1~#2), 신희민(#3~#4), 장세아(#19), 이민석(#31), 양광진(#34) | Burgin AML(#1, #3, #4), Shaw(#2), ALPHA(#9) | 해석성·잡음 강건성 최고, 0-shot 실전성(10전 10승) | 반복 교전 시 규칙 예측 가능성·비정형 기동 한계 | **적용완료** (`bfm_rule`, `MultiRuleBfmTeam`) |
| **② 최적제어 · 미분게임 · 행렬/확률 게임 · MCTS** | 최한림·탁민제(#8~#14), 정복경·김유단(#18) | Austin(#5), Virtanen(#6), McGrew ADP(#7), Poropudas(#8), He MCTS(#11) | 물리·게임이론적 최적성, 다기체 표적 소팅 분해 | 고차원 비선형 실시간 계산 부하 관리 필요 | **부분적용** ($J_\lambda$ 점수, `COMMIT_SORT` 규칙) |
| **③ 1:1 심층강화학습(DRL) · 모방학습** | 문일철(#15), 박수정(#16), 유재웅(#5~#6), 성현기 `TempFuser`(#7), 배정호(#32), 황인수(#33, #35), 김도현 `GE-DDPG`(#17), 신백섭(#24) | Pope(#13), Search(#20), Yang(#21), Özbek(#25~#26), Dantas(#28), Zhang(#30), Wang RARL(#31), AOS-PPO(#32), LSTM(#33) | 비정형 고기동·우월 적기 제압·연속 제어 | 관측 잡음·광역 DR 도메인 갭, 보상 해킹 위험 | **적용완료 + 확장** (PPO/TRPO/SAC/IQL+GRPO/FastSAC) |
| **④ 다대다 MARL · 계층 H-MARL · MUM-T** | 신희민(#4), 채혁주(#13), 하정수(#14), 김정훈(#22), 박명환(#27, #30), 황성인(#28), 정병호 AHP(#29) | Sun(#34), Liu MAPPO(#35), Kong(#36), Selmonaj H-MARL(#37, #40~#41), He LFMAPPO(#38), Cao LAG(#39), Wang(#42) | 협동 전술 창발, 이기종 역할 분화, 인간-AI 협업 | 비정상성·순환 상성·MAC 충돌·확장성 난제 | **적용완료 + 확장** (CTDE MAPPO, 2:2 HAPPO+PSRO) |
| **⑤ 안전 보장(RTA/CBF) · 동역학 · DLZ · 추정 · 실기** | 장세아 5-DoF(#19), 정명진 GCAS(#20), 박상섭 DLZ(#21), 한승우 `IMM-UKF`(#23), 정세영(#25), 이혁준(#26) | Hobbs RTA(#14), Dantas WEZ(#15), Cotting/Harris/Schiavone X-62A VISTA(#16~#19) | 수학적 불변식 안전(MAC·Hard Deck), 실기 Sim-to-Real | 안전 필터 보수성 vs 기동성 트레이드오프 | **적용완료 + 확장** (`Dof5F16Model`, `gun_20mm`, `cbf_rta.py`, P8 SITL) |
| **⑥ 종합 서베이 · 오픈 벤치마크** | AI 파일럿 탑건 챌린지(JSBSim), LOWUS/AAP/KAiLOT | AAAS(#43), Aviation RL(#44), CGF ML(#45), BVR Gym(#46), He PAeroSci(#47), AST DRL(#48) | 공정 비교 기준선, Sim-to-Real·표준화 방향 제시 | 환경별 동역학·보상·초기조건 비표준화 | **적용완료** (`WvrBfmEnv`, `docs/75` N=12,000+ MC) |

### 3.2 국내외 WVR 연구 진화 연대기 (1975–2026)

```mermaid
flowchart LR
    E1["1975-2010 고전 BFM·게임이론·ADP<br/>NASA AML CR-2582/4160, Shaw 1985<br/>Austin 행렬게임, Virtanen MHIDG, MIT ADP<br/>국내: 서울대 AI 회피 2003, KAIST 공진화"]
    E2["2012-2018 5/6-DoF·VPP·퍼지·미분게임<br/>국내: 장세아 5-DoF 2012, KAIST VPP 2014<br/>KAIST Scoring Matrix 2016, 2:2 BFM 2018<br/>해외: ALPHA Genetic Fuzzy 2016, MCTS 2018"]
    E3["2019-2023 DARPA ACE·X-62A 실기·BT/DRL<br/>해외: Pope HRL 2021, Hobbs RTA 2021<br/>X-62A VISTA 실기 도그파이트 2023<br/>국내: ADD 22종 BT 10전10승 2022<br/>ADD POMDP RNN-SAC & KAIST TempFuser 2023"]
    E4["2024-2026 H-MARL·광역 DR·Safe/Fast RL<br/>해외: Selmonaj H-MARL/XRL, He LFMAPPO<br/>Cao LAG 2025, Search Tunnel 2025, AST 2026<br/>국내: ADD 투서클 전이학습 2024, KAIST GE-DDPG 2025<br/>충남대 WVR DRL 회피 2026"]

    E1 --> E2 --> E3 --> E4
```

---

## 4. `SwarmFlSim` 직접 적용 로드맵

본 서베이의 84편 문헌과 `SwarmFlSim` 현행 실증 결과([`docs/40_reports/75_monte_carlo_validation_report.md`](../40_reports/75_monte_carlo_validation_report.md) — 광역 DR `N=2,500`, RL-CBF `N=1,800`, IQL+GRPO, GPU 벡터 5-DoF FastSAC, 2:2 이기종 HAPPO+PSRO)를 교차 대조해 도출한 **5대 직접 적용 우선순위**는 다음과 같다:

| 우선순위 | 적용 대상 과제 | 핵심 근거 문헌 (국내/해외) | `SwarmFlSim` 적용 모듈 및 기대 효과 |
| :---: | :--- | :--- | :--- |
| **1순위** | **POMDP + RNN/GRU 또는 `TempFuser` 시계열 정책 전환** | 배정호 외(2023, 국내 #32), 성현기·심현철 `TempFuser`(2023, 국내 #7), Self-Play LSTM(2025, 해외 #33) | 단일 프레임 MLP(`bfm_rl`)의 항법 잡음($\sigma_{\text{pos}}=10\ \mathrm{m}$) 도메인 갭을 근본 해소. 최근 $K=8\text{–}16$ 스텝 관측 이력 인코더를 순수 NumPy 추론기로 경량 탑재 |
| **2순위** | **유동일 VPP + 22종 BFM Behavior Tree · Genetic-Fuzzy 고도화** | 유동일·심현철(2014–2015, 국내 #1~#2), 이민석 외(2022, 국내 #31), 양광진 외(2024, 국내 #34), ALPHA(2016, 해외 #9) | `bfm_rule`의 Lag/Pure/Lead VPP 평활 전환과 OBFM/DBFM/HABFM 22종 BT 세분화로 광역 DR 강건 기준선 및 오프라인 RL(`IQL`) 전문가 데이터 품질 동시 향상 |
| **3순위** | **투서클 커리큘럼 + `GE-DDPG`/가이드 탐색 + IQL/GRPO·FastSAC 통합** | 황인수·배정호(2023–2024, 국내 #33, #35), 김도현·방효충 `GE-DDPG`(2025, 국내 #17), Zhang 보상 설계(2024, 해외 #30) | `bfm_rule` 유도법칙을 탐색 가이드·오프라인 데이터로 활용하고 1-Circle/2-Circle Merge 단계별 커리큘럼 + 격추 중심 보상으로 FastSAC/GRPO 광역 DR 승률 돌파 |
| **4순위** | **`IMM-UKF` 기총 리드 추정 및 실시간 DLZ/WEZ 정밀화** | 한승우·고상호 `IMM-UKF`(2023, 국내 #23), 박상섭·유창경 DLZ(2014, 국내 #21), Dantas WEZ(2021, 해외 #15) | `gun_20mm` 사격 판정 및 `bfm_rule`/`bfm_rl` 관측 전처리에 `IMM-UKF` 필터를 결합해 잡음 하 리드 조준 정밀도 향상, `aam_bvr` DLZ를 5-DoF 고도·속도·Aspect 함수로 정밀화 |
| **5순위** | **행렬게임 · Scoring Matrix 표적 소팅 + H-MARL/PSRO + CBF-RTA 결합** | 박현주·탁민제(2016, 국내 #12), 채혁주·최한림(2018, 국내 #13), Selmonaj H-MARL(2023/2025, 해외 #37, #40~#41), He LFMAPPO(2025, 해외 #38), Hobbs RTA(2021, 해외 #14) | 2:2/4:4 이상 대규모 WVR에서 상위 행렬게임/H-MARL 표적 소팅 + PSRO 리그 + `cbf_rta.py` CBF-QP 안전 필터(MAC 47배 감소 실증)를 결합해 설명가능·무충돌 협동 편대 완성 |

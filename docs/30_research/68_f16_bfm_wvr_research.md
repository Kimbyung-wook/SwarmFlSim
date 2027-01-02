# F-16 BFM 및 기총 근접 공중교전(WVR) 공개 문헌 조사 (`docs/10_architecture/67_dof5_f16_design.md` 연계)

## 1. 조사 범위 및 공개 출처 원칙

본 문서는 `SwarmFlSim`의 `5-DoF F-16` 동역학([docs/10_architecture/67_dof5_f16_design.md](../10_architecture/67_dof5_f16_design.md)) 위에 근접 공중교전(WVR, Within-Visual-Range) 자율 BFM(Basic Fighter Maneuvers) 및 기총 교전 모델을 편입하기 위한 **공개(Open / Academic / Public Release) 문헌 조사 결과**와 **규칙 기반 조종사 설계 초안**을 정리한다. 비공개 군사교범 및 배포 제한(Distribution D) 자료는 배제한다.

### 확인된 공개 출처 목록

| 분류 | 저자 / 기관 | 제목 및 서지 | 활용 범위 |
| :--- | :--- | :--- | :--- |
| **E-M 이론** | John Boyd & Thomas Christie (1960s, 공개 학술·역사 문헌) | Energy-Maneuverability (E-M) Theory (ASME / 공개 기술 해설) | 비에너지 $E_s$, 비잉여출력 $P_s$, 코너 속도, 지속·순간 선회율 |
| **BFM 표준 교과서** | **Robert L. Shaw** (1985) | *Fighter Combat: Tactics and Maneuvering*, Naval Institute Press | AA/ATA/HCA/TCA 기하학, 1-Circle vs 2-Circle, Lead/Pure/Lag Pursuit, BFM 기동 라이브러리 |
| **DARPA ADT / WVR WEZ** | **Adrian P. Pope et al.** (Lockheed Martin / USAF, 2021) | *Hierarchical Reinforcement Learning for Air Combat at DARPA's AlphaDogfight Trials*, *IEEE Trans. on AI* ([arXiv:2105.00990](https://arxiv.org/abs/2105.00990)) | 기총 WEZ(500–3,000 ft, $2^\circ$ 콘), Gun Snap, 거리 비례 연속 손상 모델, 최저 고도(Hard Deck) 종료 조건 |
| **규칙·BT 기반 BFM** | **Kwangjin Yang, Songhyon Kim, Younggun Lee, Changyoung Jang, Yong-Duk Kim** (2023/2024) | *Manual-Based Automated Maneuvering Decisions for Air-to-Air Combat*, *J. Aerosp. Inf. Syst.*, Vol. 21, No. 1 ([DOI: 10.2514/1.I011234](https://doi.org/10.2514/1.I011234)) | OBFM/DBFM/HABFM 상황 판별, FSM 상태 폭발 한계와 Behavior Tree(BT) 비교 |
| **국내 5-DoF BFM** | **장세아 (Se-Ah Jang)** (인하대학교 박사학위논문, 2012년 2월, 지도교수 최기영) | 《공중전 모의용 BFM 기반 조종사 인공지능 모델 연구》 (`[UCI]I804:23009-200000243362`, CC BY-NC-SA 2.0 KR) | 5-DoF F-16 모델(`SLOT-01~06` 확정), BFM 8종(공격 6·방어 2) 유도·3층 MLP 기동 선택, 각도 성능 지수 $J_\lambda$, M61 기총 2초 유지 격추 규칙 |
| **국내 규칙기반 BT BFM** | **이민석, 오지현, 김천영, 배정호, 김용덕, 지철규** (국방과학연구소, 2022) | 「공대공 전투 모의를 위한 규칙기반 AI 교전 모델 개발」, *한국군사과학기술학회지(J. KIMST)*, Vol. 25, No. 6, pp. 637–647 ([DOI: 10.9766/KIMST.2022.25.6.637](https://doi.org/10.9766/KIMST.2022.25.6.637)) | OBFM/DBFM/HABFM 22종 기동 BT + Genetic-Fuzzy 우세 판단 + 3D 가상 추적점 제어 + JSBSim 6-DOF, 기총 WEZ($2^\circ$, 3,000 ft, health gauge, Hard Deck 1,000 ft), 인간 조종사 10전 10승 |
| **국내 MUM-T AHP** | **정병호, 오지현, 설현주, 황성인** (공군사관학교·ADD·충남대, 2022) | 「AHP 기법을 이용한 무인기 자율기능 우선순위 도출: 유무인 협업 공대공 교전을 중심으로」, *한국산업경영시스템학회지(J. KSIE)*, Vol. 45, No. 1, pp. 10–19 ([DOI: 10.11627/jksie.2022.45.1.010](https://doi.org/10.11627/jksie.2022.45.1.010)) | 유무인 협업(MUM-T) 공대공 교전 자율기능 3대분류·18중분류·69소분류 AHP 우선순위 (조종사 10 + 개발자 10) 및 모듈형 자율 아키텍처 근거 |
| **M61A1 공개 제원** | General Dynamics Ordnance and Tactical Systems (GD-OTS 공개 제원) | M61A1 20mm Vulcan Rotary Cannon Public Specifications | 발사속도(6,000/4,000 rpm), 포구초속(1,030–1,050 m/s), F-16 탑재 탄수(511발) |

---

## 2. F-16 BFM 핵심 이론

### 2.1 John Boyd 에너지-기동성(E-M) 이론

전투기의 기동 우위는 정적 최고속도가 아니라 **위치에너지와 운동에너지의 합인 비에너지(Specific Energy)** $E_s$와 그 변화율인 **비잉여출력(Specific Excess Power)** $P_s$로 정량화된다:

$$
E_s = h + \frac{V^2}{2g} \ [\mathrm{m}], \qquad
P_s = \frac{dE_s}{dt} = \frac{(T - D)V}{W} = \frac{(T - D)V}{mg} \ [\mathrm{m/s}]
$$

- **지속 선회율(Sustained Turn Rate)**: $P_s = 0$ 등고선에서 고도·속도 손실 없이 유지 가능한 최대 선회율 $\dot\chi_{\text{sus}} = \frac{g}{V}\sqrt{n_{z,\text{sus}}^2 - 1}$.
- **순간 선회율(Instantaneous Turn Rate)**: 구조 하중 한계($n_{z,\max}$, F-16 기준 9g) 또는 공력 양력 한계($C_{L,\max}$)로 얻는 최대 선회율($P_s < 0$, 에너지 급감).
- **코너 속도(Corner Speed, $V_c$)**: 양력 한계 곡선과 구조 $n_{z,\max}$ 한계가 교차하는 **최소 대기속도**로, 최대 순간 선회율을 달성하는 지점이다:
  $$
  V_c(h) = \sqrt{\frac{2\,n_{z,\max}\,W}{\rho(h)\,S\,C_{L,\max}}}
  $$
  - $V < V_c$: 실속/AOA 제한 영역(최대 g 불가). $V > V_c$: 구조 g 제한 영역(선회반경 $R = V^2/(g\sqrt{n_z^2-1})$ 확대 및 $P_s$ 악화).
  - F-16의 코너 속도는 중량·고도에 따라 통상 **Mach 0.6–0.8** 구간에 위치하며, 높은 추력중량비와 저익면하중 덕분에 E-M 다이어그램상 $P_s = 0$ 지속 선회율이 우수한 "Rate Fighter" 특성을 갖는다.

### 2.2 WVR 교전 기하학 (Robert L. Shaw, 1985)

아군(Ownship, 위치 $\mathbf{p}_o$, 속도벡터 $\mathbf{v}_o$, 기수 단위벡터 $\hat{\mathbf{u}}_o$)과 적기(Bandit, $\mathbf{p}_t, \mathbf{v}_t, \hat{\mathbf{u}}_t$) 사이 시선벡터 $\mathbf{r} = \mathbf{p}_t - \mathbf{p}_o$, 거리 $R = \|\mathbf{r}\|$, 단위 시선벡터 $\hat{\mathbf{e}}_{\text{LOS}} = \mathbf{r}/R$에 대해 4대 핵심 각도가 정의된다:

| 지표 | 정의 (수식) | 범위 | 전술적 의미 |
| :--- | :--- | :---: | :--- |
| **AA (Aspect Angle)** | 적기 꼬리($-\hat{\mathbf{v}}_t$)와 적기→아군 시선($-\hat{\mathbf{e}}_{\text{LOS}}$) 사잇각: $\cos\mathrm{AA} = \hat{\mathbf{v}}_t \cdot \hat{\mathbf{e}}_{\text{LOS}}$ | $[0^\circ, 180^\circ]$ | $0^\circ$: 적기 6시 정후방(최적 공격), $180^\circ$: 정면(Head-on). 아군 기수 방향과 무관 |
| **ATA (Antenna Train Angle)** | 아군 기수($\hat{\mathbf{u}}_o$)와 아군→적기 시선($\hat{\mathbf{e}}_{\text{LOS}}$) 사잇각: $\cos\mathrm{ATA} = \hat{\mathbf{u}}_o \cdot \hat{\mathbf{e}}_{\text{LOS}}$ | $[0^\circ, 180^\circ]$ | $0^\circ$: 기수 정조준(기총/센서 지향). 적기 입장 아군에 대한 각도는 $\mathrm{ATA}_t$ |
| **HCA (Heading Crossing Angle)** | 두 기체 기수/속도 방향 사잇각: $\cos\mathrm{HCA} = \hat{\mathbf{v}}_o \cdot \hat{\mathbf{v}}_t$ | $[0^\circ, 180^\circ]$ | $0^\circ$: 동방향 추격, $180^\circ$: 정면 교차. 선회 평면 정렬도 지표 |
| **TCA (Track Crossing Angle)** | 수평/3D 궤적 교차각 (수평 투영 $\hat{\mathbf{v}}_{o,h}, \hat{\mathbf{v}}_{t,h}$ 사잇각) | $[0^\circ, 180^\circ]$ | 오버슈트(Overshoot) 위험 및 선회 리드량 판정 |

- **선회 흐름 (Turn Circle)**:
  - **One-Circle Fight (Nose-to-Nose)**: 교차(Merge) 후 양측이 같은 선회 원 안으로 진입. **최소 선회반경(Radius)** 경쟁.
  - **Two-Circle Fight (Nose-to-Tail)**: 교차 후 양측이 반대 원으로 회전. **최대 지속 선회율(Rate)** 및 에너지 유지 경쟁 — F-16의 주력 유리 구도.
- **추격 곡선 (Pursuit Curves)**:
  - **Lead Pursuit**: 기수를 적기 비행경로 전방에 지향. 거리 단축·기총 리드 조준에 사용(AA 증가 및 오버슈트 위험).
  - **Pure Pursuit**: 기수를 적기 현재 위치에 직접 지향($\mathrm{ATA} \to 0$).
  - **Lag Pursuit**: 기수를 적기 후방에 지향. 과도한 접근속도($V_c$) 억제, 에너지 보존, 3/9시선(3/9 line) 오버슈트 방지.

### 2.3 F-16 대표 BFM 기동 라이브러리 및 장세아(2012) 연결

| 구분 | 대표 기동 (Shaw 1985) | 목적 및 물리 메커니즘 |
| :--- | :--- | :--- |
| **공격 (OBFM)** | **High Yo-Yo** | 과속·고AA 상황에서 수직 상승으로 운동에너지를 위치에너지로 전환, 선회반경 축소 및 오버슈트 방지 후 재하강 |
| **공격 (OBFM)** | **Low Yo-Yo** | 저속·거리 과다 시 하강으로 위치에너지를 운동에너지로 전환, 코너 속도 회복 및 선회율·접근속도 증대 |
| **공격 (OBFM)** | **Lag Displacement Roll** | 고속 접근으로 3/9시선 오버슈트 임박 시 기동면 밖으로 롤링해 거리를 유지하며 적기 6시 복귀 |
| **공격 (OBFM)** | **Barrel Roll Attack** | 방어기의 급선회로 오버슈트가 불가피할 때 나선형 배럴롤로 전방 이동량을 줄여 후방 위치 유지 |
| **방어 (DBFM)** | **Break Turn** | 적기 기총/WEZ 진입 임박 시 최대 순간 선회($n_{z,\max}$)로 시선각속도($\dot\lambda$)를 극대화해 리드 조준 방해 |
| **방어 (DBFM)** | **Flat / Rolling Scissors** | 근거리 오버슈트 유도 후 수평(Flat) 또는 수직 배럴(Rolling) 교차 선회로 전방 이동속도를 늦춰 후방 역전 시도 |
| **중립/전환** | **Split-S / Immelmann / Vertical Extension** | Split-S(반롤+하강 반루프: 고도→속도 급전환·이탈), Immelmann(상승 반루프+반롤: 속도→고도 전환), Vertical Extension(고에너지 우위 시 수직 이탈 후 재교전) |

- **장세아(2012) 박사학위논문과의 연결**: 장세아(2012)는 5-DoF 전투기 모델 위에서 WVR 1:1 교전을 공격/방어 BFM 기동 집합으로 분해하고, 상대 위치 기하학(거리·각도)·에너지 상태 등 상황 인자를 입력받아 최적 BFM 기동을 선택하는 지능형 조종사 구조를 제안했다. 본 문서의 §4 규칙 기반 FSM/BT는 동일 상황 인자(`AA, ATA, HCA, R, \Delta E_s`)를 결정론적 규칙으로 먼저 구현해, 향후 신경망/RL 정책의 기준선(Baseline)이자 검증용 적기(Opponent AI)로 활용할 수 있게 한다.

---

## 3. 기총(M61A1 Vulcan 20mm) 근접 교전 모델 및 WEZ

### 3.1 공개 제원 및 탄도 리드각 개념

- **M61A1 Vulcan 20mm 공개 제원(GD-OTS)**: 구경 $20\times 102\ \mathrm{mm}$, 발사속도 $6{,}000\ \mathrm{rpm}$(저속 $4{,}000\ \mathrm{rpm}$), 포구초속 $v_m \approx 1{,}030\text{–}1{,}050\ \mathrm{m/s}$, F-16 탑재 탄수 $511\ \mathrm{발}$(최대 연속 사격 약 5.1초).
- **1차 탄도 리드각(Lead Angle) 근사**: 유효 교전거리 $R \in [150, 915]\ \mathrm{m}$에서 탄환 비행시간은 $t_{\text{tof}} \approx R / (v_m + V_a)$ ($0.12\text{–}0.75\ \mathrm{s}$) 수준이다. 중력 낙하($\frac{1}{2}g t_{\text{tof}}^2$)와 표적 이동을 반영한 예측 조준점(Lead Aim Point)은:
  $$
  \mathbf{p}_{\text{aim}} = \mathbf{p}_t + \mathbf{v}_t t_{\text{tof}} + \frac{1}{2}\mathbf{a}_t t_{\text{tof}}^2 + \frac{1}{2}g t_{\text{tof}}^2\,\hat{\mathbf{e}}_U
  $$

### 3.2 DARPA ADT 및 학술 시뮬레이션 기총 WEZ·손상 모델

개별 20mm 탄환 궤적을 50 Hz 시뮬레이터에서 추적하지 않고, **기하학적 기총 교전 구역(Gun WEZ)** 체류 기반 연속 손상 모델을 사용하는 것이 DARPA AlphaDogfight Trials(ADT) 및 학술 WVR 연구의 표준이다(Pope et al., `arXiv:2105.00990`):

1. **표준 DARPA ADT 기총 WEZ ("Gun Snap")**:
   - 유효 거리: $R_{\min} = 500\ \mathrm{ft}\ (152.4\ \mathrm{m}) \le R \le R_{\max} = 3{,}000\ \mathrm{ft}\ (914.4\ \mathrm{m})$
   - 기수 중심 원뿔각(Aperture): $\mathrm{ATA} \le \theta_{\text{wez}}$ (DARPA ADT 공식 평가 기준 $2^\circ$ 콘; RL 학습 보상 셰이핑용 학술 변형은 $\pm 4^\circ$($8^\circ$ 콘), 최대 $3.5\ \mathrm{km}$까지 완화해 병행 사용)
   - *선택적 리드 보정*: 고정밀 모드에서는 $\hat{\mathbf{e}}_{\text{LOS}}$ 대신 리드 조준 단위벡터 $\hat{\mathbf{e}}_{\text{aim}} = (\mathbf{p}_{\text{aim}} - \mathbf{p}_o)/\|\mathbf{p}_{\text{aim}} - \mathbf{p}_o\|$과의 각도 $\mathrm{ATA}_{\text{lead}} \le \theta_{\text{wez}}$를 판정한다.
2. **유지시간·거리 기반 연속 손상/격추 모델**:
   - 각 기체는 정규화 내구도 $H \in [0, 1]$을 가지며, 적기가 WEZ 내부에 체류하는 동안 매 프레임 $\Delta t$마다 거리에 반비례하는 손상률 $d_{\text{wez}}(R)$을 누적한다:
     $$
     d_{\text{wez}}(R) = \begin{cases}
     d_{\max}\cdot\dfrac{R_{\max} - R}{R_{\max} - R_{\min}}, & R_{\min} \le R \le R_{\max}\ \text{및}\ \mathrm{ATA} \le \theta_{\text{wez}}\ \text{및 사격 활성} \\
     0, & \text{그 외}
     \end{cases}
     $$
   - $H \le 0$ 도달 시 격추(Kill), 또는 최저 안전 고도(Hard Deck, 예: $1{,}000\ \mathrm{ft} \approx 305\ \mathrm{m}$ AGL) 침범 시 추락/패배로 교전을 종료한다. 탄약 잔량(511발, 초당 100발 소모)은 사격 활성 시간으로 차감한다.

### 3.3 `SwarmFlSim` 편입 가능성 및 최소 인터페이스

현재 `SwarmFlSim` 아키텍처는 WVR 기총 교전 구현에 필요한 핵심 블록을 대부분 이미 보유하고 있어 **높은 구현 가능성(낮은 계약 변경 비용)**을 갖는다.

| 계층 | 기존 자산 (`SwarmFlSim`) | WVR 기총 교전 추가 필요 사항 |
| :--- | :--- | :--- |
| **WP2 `dynamics/`** | `Dof5F16Model` 설계 완료([docs/10_architecture/67_dof5_f16_design.md](../10_architecture/67_dof5_f16_design.md)), `DEC-134` `acceleration_ned_mps2` | `Dof5F16Model` 구현 및 `"f16"` 프리셋 활성화 (`OPN-098`) |
| **WP8 `payload/`** | `proto/swarm/v1/ms.proto`에 `WeaponEngagementZone`(`MA_WEZ`, `DEC-119`: `range_minimum`, `range_max_aero`, `fov_half_angle_rad`), `Detection`(`position`, `velocity_ned_mps`, `range_m`), `StrikeCommand`/`StrikeActivity`, `StoreLoadout` 이미 존재 | 기총 스테이션 프로파일(`gun_20mm`: $R_{\min}=152.4\ \mathrm{m}$, $R_{\max}=914.4\ \mathrm{m}$, $\theta_{\text{wez}}=2^\circ$, 잔탄 511발)과 WEZ 체류 손상 누적기(`health` 감소 → `StrikeActivity.STRIKE_STATE_IMPACT` 및 격추 이벤트) 추가 |
| **WP3 `agent/`** | `swarm_algorithms.bt` 경량 결정론적 BT/FSM 빌더(`DEC-120`), `dof5_f16_fa` 설계 | WVR 상황 판별기(`AA, ATA, HCA, R, \Delta E_s`) + 규칙 기반 BFM MA 플러그인(`bfm_wvr_ma`) 구현 |
| **VI 경계 (`vi.proto`)** | `FlightCommand` (`HsaCommand`, `WaypointCommand`, `CurveCommand`) | **주의**: 급기동 BFM(수직 루프·배럴롤·즉시 9g 브레이크)은 HSA/Waypoint만으로는 표현 지연이 생길 수 있다. 1단계는 고주기 `HsaCommand`+`WaypointCommand` 목표점 투영으로 기존 `vi.proto` 무변경 구현하고, 2단계로 고기동 BFM 성능이 부족할 때만 `OPN`으로 3D 가속도/기동 명령 확장 검토 |

---

## 4. 규칙 기반(Rule-based) BFM 조종사 설계 초안

### 4.1 4-상태 BFM 전이 구조 (FSM + BT 하이브리드)

Yang et al.(2024, `10.2514/1.I011234`)의 지적대로 순수 FSM은 하위 기동이 늘어나면 상태 폭발이 발생하므로, **상위 4개 전술 상태(FSM: Offensive / Defensive / Neutral / Disengage)**와 **각 상태 내부의 결정론적 기동 선택 트리(Behavior Tree, `DEC-120` `swarm_algorithms.bt`)** 하이브리드 구조를 채택한다.

```mermaid
stateDiagram-v2
    [*] --> Neutral
    Neutral --> Offensive : "AA < 60° && ATA < 60° && R < 4 km"
    Neutral --> Defensive : "AA > 120° && ATA_t < 45° && R < 3 km"
    Offensive --> Defensive : "오버슈트 후 ATA_t < 45° && AA > 120°"
    Offensive --> Neutral : "R > 5 km || (60° ≤ AA ≤ 120° && ATA > 75°)"
    Defensive --> Neutral : "R > 3.5 km || ATA_t > 75°"
    Defensive --> Offensive : "시저스/브레이크 역전 (AA < 60° && ATA < 60°)"
    Offensive --> Disengage : "잔탄=0 || 연료/체력 임계 || Hard Deck 보호"
    Defensive --> Disengage : "연료/체력 임계 && ΔE_s > 0 (이탈 가능)"
    Neutral --> Disengage : "잔탄=0 || 임무 중단 명령"
    Disengage --> [*]
```

*주*: 채터링(Chattering) 방지를 위해 모든 각도·거리 전이 경계에 히스테리시스($\pm 5^\circ$, $\pm 200\ \mathrm{m}$)와 최소 체류시간($\ge 0.5\ \mathrm{s}$)을 둔다.

### 4.2 상태별 기동 선택 규칙 (BT 우선순위)

| 상태 | 진입 조건 요약 | 우선순위별 기동 선택 규칙 (BT Selector) | 제어 목표 |
| :--- | :--- | :--- | :--- |
| **Hard Deck 보호 (전 상태 최우선)** | $h_{\text{AGL}} < 450\ \mathrm{m}$ 또는 하강률 위험 | 즉시 날개 수평화 + 최대 양(+) 하중배수($n_z$) 풀업 | $h_{\text{AGL}} \ge 305\ \mathrm{m}$ 보장 |
| **Offensive (OBFM)** | $\mathrm{AA} < 60^\circ$, $\mathrm{ATA} < 60^\circ$, $R < 4\ \mathrm{km}$ | 1) $R \in [152, 914]\ \mathrm{m},\ \mathrm{ATA}_{\text{lead}} < 10^\circ$: **Lead Pursuit + 기총 사격**<br>2) $R < 600\ \mathrm{m},\ V_c > 80\ \mathrm{m/s}$(오버슈트 위험): **High Yo-Yo / Lag Displacement Roll**<br>3) $R > 1.5\ \mathrm{km},\ V_a < V_c$: **Low Yo-Yo** (코너 속도 회복)<br>4) 그 외: **Pure/Lag Pursuit**로 6시 유지 | WEZ 체류시간 극대화 및 오버슈트 방지 |
| **Defensive (DBFM)** | $\mathrm{AA} > 120^\circ$, $\mathrm{ATA}_t < 45^\circ$, $R < 3\ \mathrm{km}$ | 1) $R < 1.2\ \mathrm{km},\ \mathrm{ATA}_t < 15^\circ$(적 WEZ 임박): 적기 방향 **Break Turn** ($n_{z,\max}$)<br>2) $R < 600\ \mathrm{m}$, 적기 고속 접근: **Flat/Rolling Scissors** (오버슈트 유도)<br>3) 고도 여유($h > 2\ \mathrm{km}$) + 저속: **Split-S**로 에너지 회복 및 시선각속도 교란 | 적기 $\mathrm{ATA}_t$ 확대 및 시선각속도 극대화 |
| **Neutral (HABFM)** | 정면 교차($\mathrm{HCA} > 120^\circ$) 또는 우열 미확정 | 1) 교차 전($R \in [2, 6]\ \mathrm{km}$): 코너 속도($V_c$) 조정 + **Lead Turn**<br>2) 교차 직후: F-16 에너지 우위($\Delta E_s \ge 0$) 시 **Two-Circle Rate Fight** 유도(지속 선회율 극대화); 저속 근접 시 **One-Circle** 대응 | 2-Circle 선회율 우위 확보 후 OBFM 전환 |
| **Disengage** | 잔탄 0, 연료/체력 임계, 또는 C2 중단 | 적기 반대 방위 **Split-S / Vertical Extension** + 최대 추력(애프터버너) 이탈 | $R > 6\ \mathrm{km}$ 안전 거리 확보 |

### 4.3 국내 선행 연구 보강: ADD 규칙기반 BT 모델(이민석 외, 2022) 및 MUM-T AHP 우선순위(정병호 외, 2022)

1. **이민석 외(2022, ADD, `10.9766/KIMST.2022.25.6.637`) — Stage 1 `bfm_pilot` 설계 직접 보강**:
   - **3계층 구조**: 상황인식(Range, AA, HCA, ATA + 연료·에너지 → `OBFM`/`DBFM`/`HABFM` 3분류) → 행위 모델(총 **22종 기동** — 공동 12, OBFM 5, DBFM 2, HABFM 3 — **Behavior Tree** + 모호한 우세·연료·에너지 기준을 튜닝하는 **Genetic-Fuzzy**) → 조종 제어 모델(**3D 가상 추적점 생성** → JSBSim 6-DOF Stick/Throttle/Rudder 제어).
   - **핵심 BT 분기 규칙(Fig. 3)**:
     - `OBFM`: 적기 6시 연장선(3,000 ft) `Lag Pursuit` 접근 → `MSL WEZ` / `Gun Range` 진입 시 사격 → 미격추 시 `Control Zone` 유지 및 AA/HCA 감소 추격.
     - `HABFM`: 수평 여유 `Room > 3,000 ft` & E-M 차트 고에너지 시 **Two-Circle**, 저에너지·근접 시 **One-Circle** → `180°`/`90°` Winning Cue 달성 시 `Pull to HUD` 또는 `Scissors`.
     - `DBFM`: `MSL WEZ` 진입 시 `Initial Break Turn` + `PWR MAX` → 적기 위치(`Lag`/`Pure`/`Lead`) 판별 → `3D Collision Course` / `Gun Defense Maneuver` → `Jinking` / 오버슈트 유도.
   - **WVR 교전 판정·검증 기준**: 기수 전방 **$2^\circ$ 원뿔, 최대 $3{,}000\ \mathrm{ft}$** 내 체류 시 `health gauge` 차감, 교전 제한시간 `300초`, **Hard Deck $1{,}000\ \mathrm{ft}$ 이하 즉시 패배** (DARPA ADT 규칙과 동일). 공군 조종사 2명 대상 총 10전 **100% 승률**을 달성하며 BT의 실시간 의사결정 가시화·검증성을 입증(단, 반복 교전 시 인간 조종사의 규칙 적응 한계 → 2단계 RL 확장 근거).

2. **정병호 외(2022, 공사·ADD·충남대, `10.11627/jksie.2022.45.1.010`) — MUM-T 공대공 자율기능 우선순위**:
   - 전투기 조종사 10명·항공기 개발자 10명(유효 20명, $CR \le 0.1$) AHP 분석 결과, 유무인 협업 공대공 교전 자율기능 **대분류 3계층 우선순위**는 **1위 인지(0.453) > 2위 제어(0.281) > 3위 판단(0.266)**으로 나타났다(조종사는 0.361/0.322/0.317로 균형 중시, 개발자는 인지 0.544 과반 중시).
   - **계층별 최우선 기능(종합 가중치 상위)**:
     - **인지**: `1.5 위협상황 인지(0.121)` (적 무기 접근 `0.046`, 적 레이더 탐지 `0.039`, 전자공격 `0.035`), `1.6 항공기 상태 이상유무(0.094)`, `1.3 비행경로·위치(0.072)`.
     - **판단**: `2.5 위협상황 판단(0.065)`, `2.2 이동물체 식별·회피(0.041)`, `2.6 무장·장착장비 사용 판단(0.038)` (`2.6.1 효과적 무장 종류 판단 0.023` 소분류 1위).
     - **제어**: `3.2 무장·장착장비 사용(0.067)`, `3.1 이동·비행제어(0.063)`, `3.3 자율기능 상실 제어(0.056)` (`3.3.1 원격통제 시행 0.032`, `3.2.2 공대공 무장 사용 0.025`, `3.4.2 적기 무장사용 자동경고 0.024`, `3.5.1 이동간 자동 위치정보 공유 0.023`).
   - **아키텍처 시사점**: 필수 공통 자율기능(위협 인지·자체 고장 진단·원격통제 폴백·위치/경고 공유)을 코어 플랫폼에 두고, 공대공·공대지·ISR 전술 기능을 **모듈형 플러그인으로 확장**하는 전략을 권고 — `SwarmFlSim`의 A-GRA L1 + 교체형 `MA/FA` 플러그인 구조(`DEC-013`) 및 `LostLinkGuard`/`SystemNotification` 설계와 직접 정합한다.

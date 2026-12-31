# 무장(AAM/AGM · 배회탄/FPV 드론 군집) 교전 교리 공개 문헌 조사 및 `SwarmFlSim` 적용 설계

- **작성일**: 2026-12-31
- **기준 브랜치·계약**: `main` (`5112674`, 작성 시점 기준, 계약 `0.31.0`)
- **목적**: 공대공 미사일(BVR/WVR AAM), 공대지 정밀유도무장(AGM)·SEAD/DEAD, 배회탄/FPV 드론 군집 교전 교리를 **공개 학술·공개 배포(Distribution A) 문헌**만으로 조사·정리하고, `SwarmFlSim`의 기존 자산(`payload/`, `MA_WEZ`, `DEC-138` 모기 FPV, `cbba_strike`, `IMP-LNK-036` 멀티홉 P2P) 위에 올려 바로 구현 가능한 교리 모듈 설계안과 단계별 로드맵을 확정한다.
- **보안·비과장 원칙 (`DEC-019`, `DEC-093`, `DEC-114`, `RC-06`)**: Distribution C/D/F, FOUO, ITAR, CUI, 비공개 군사교범 및 실제 무기체계 비공개 제원은 일체 사용하지 않는다. 모든 사거리·속도·기동 파라미터는 공개 학술 문헌 및 일반 물리 근사(`DEC-019` 공개 일반값)에 한정한다.

---

## 1. 공대공 미사일(BVR / WVR AAM) 교전 교리

### 1.1 DLZ / WEZ 6대 사거리 (`MA_WEZ`, `DEC-119` 직결)

공개 항공전 교범·학술 문헌(Shaw 1985; Dantas et al. 2021a/2021b)에서 공대공 미사일의 동적 발사 구역(DLZ, Dynamic Launch Zone)과 교전 영역(WEZ, Weapon Engagement Zone)은 발사기·표적의 고도, 속도, 표적 방향각(Aspect)에 따라 실시간 계산되는 6개 사거리 경계로 정의된다. 이는 `SwarmFlSim` `proto/swarm/v1/ms.proto`의 `WeaponEngagementZone`(`MA_WEZ`, `DEC-119`) 필드와 1:1 대응한다.

| 사거리 지표 | `MA_WEZ` 필드 대응 | 물리·전술적 정의 | 발사 / 회피 판단 기준 |
| :--- | :--- | :--- | :--- |
| **$R_{\text{aero}}$** | `range_max_aero` | 공력 최대 사거리 — 비기동·정면 표적에 대해 미사일 에너지가 고갈되기 전 도달 가능한 이론상 최대 거리 | 압박/위협 사격 한계선 (실제 명중률 낮음, 적 기동 강요용) |
| **$R_{\max}$** (`Rmax1`) | `range_max_aero` (비기동 기준) | 비기동 표적에 대해 탐색기·기동 여유를 유지한 유효 최대 사거리 | BVR 원거리 선제 사격(Long-Range Shot) 기준 |
| **$R_{\text{opt}}$** | `range_optimal` | 최적 사거리 — 발사기 생존성(F-Pole)과 명중 확률($P_k$)의 균형점 | **기본 BVR 교전 발사 권장선** |
| **$R_{\text{pi}}$** | (중간 보간 / `R_opt`~`R_tr`) | 요격 확률 기준 사거리(Probability of Intercept) — 표적이 완만한 회피 기동 시 유효 사거리 | 아군 에너지 우위 시 2차 살보 판단선 |
| **$R_{\text{tr}}$ (NEZ)** | `range_turn_and_run` | **No-Escape Zone (Turn-and-Run)** — 발사 직후 표적이 즉시 180° 선회 후 최대 애프터버너로 이탈해도 회피 불가한 거리 | **확실 격추(High-$P_k$) 발사선**이자, 적 미사일 기준 **최소 진입 금지선** |
| **$R_{\min}$** | `range_minimum` | 최소 사거리 — 신관 장전·초기 선회 반경 확보에 필요한 최소 거리 | $R < R_{\min}$ 시 미사일 발사 거부 → WVR 기총(`gun_20mm`) 전환 |

### 1.2 BVR 전술 타임라인 (Commit → Launch → Crank → Skate/Banzai → MAR → Defense)

공개 BVR 전술 연구(Shaw 1985; Dantas et al. 2021b, 2023)에서 표준 2:2/4:4 BVR 교전은 아래 상태 전이를 따른다.

```mermaid
stateDiagram-v2
    [*] --> CAP_PATROL: 탐색 / 레이다 경계
    CAP_PATROL --> COMMIT_SORT: 적 탐지 & ROE 충족\n(Target Sorting / CBBA)
    COMMIT_SORT --> LAUNCH: R <= R_opt (또는 R_tr)\n선제 발사
    LAUNCH --> CRANK: 50~70° 오프셋 선회\n(F-Pole 최대화 · 중간유도 유지)
    CRANK --> ACTIVE_APOLE: 미사일 능동 전환(Pitbull / A-Pole)
    ACTIVE_APOLE --> SKATE_OUT: 거리 <= MAR (이탈·재진입)
    ACTIVE_APOLE --> BANZAI_PRESS: 적 무력화/에너지 우위\n(WVR 추격 전환)
    CRANK --> DEFENSIVE_NOTCH: 적 미사일 경보 / R <= MAR
    DEFENSIVE_NOTCH --> DRAG_PUMP: 90° 빔(Notch) → 180° Drag/Pump\n(에너지 소모 유도)
    DRAG_PUMP --> COMMIT_SORT: 위협 종료 후 재진입(Recommit)
    BANZAI_PRESS --> [*]: 격추 완료 또는 WVR BFM 전환
```

- **Target Sorting (다기체 표적 분배)**: 2기 이상 편대가 동일 표적에 중복 발사하는 낭비를 막기 위해 방위·고도·거리 기준(Lead-Trail / Azimuth-Split)으로 표적을 분산 할당한다. `SwarmFlSim`에서는 기존 `cbba_strike`(Choi et al. 2009) 분산 경매를 BVR 표적 분배에 그대로 적용할 수 있다.
- **Crank (F-Pole 최대화)**: 미사일 발사 직후 표적 방위에서 **50°~70° 좌/우로 선회**해 접근 속도를 줄이면서도 기수 레이다 짐벌 한계(예: ±60°~70°) 안에 표적을 유지해 중간유도(Mid-course Update)를 공급한다. 이로써 적 미사일이 비행해야 할 경로를 늘리고 **F-Pole**(아군 미사일 명중 시점의 발사기–표적 거리)을 극대화한다.
- **A-Pole (능동 전환 거리)**: 능동 레이다 유도(ARH) 미사일이 자체 탐색기를 켜고 자립 유도(Pitbull)에 들어가는 시점의 발사기–표적 거리. A-Pole 도달 이후 발사기는 중간유도를 종료하고 즉시 이탈(Skate)할 수 있다.
- **Skate vs Banzai**:
  - **Skate**: 발사 → Crank → A-Pole 또는 **MAR(Minimum Abort Range)** 도달 시 즉시 180° 이탈(Out/Pump)해 적 미사일을 에너지 고갈시킨 뒤 재진입(Recommit)하는 생존 우선 교리.
  - **Banzai**: 아군이 수적·에너지·무장 우위를 확보했거나 방어 임무(DCA)상 이탈이 불가할 때 MAR 안쪽으로 지속 압박해 WVR 격추까지 밀어붙이는 교리.
- **MAR (Minimum Abort Range) & 방어 기동**:
  - **MAR**: 적이 발사한 미사일에 대해 아군이 즉시 180° 선회 + 최대 추력 이탈(Drag)로 회피할 수 있는 최소 거리(적 $R_{\text{tr}}$에 안전 여유를 더한 값).
  - **Notch / Beaming**: 적 레이다·미사일 시선(LOS)에 대해 **90° 직각 방향**으로 기동해 도플러 상대속도를 0 부근으로 낮춰 탐색기 추적을 교란한다.
  - **Drag / Pump**: 미사일 반대 방향(Cold/180°)으로 하강·최대 추력 가속해 밀도 높은 저고도 공기 항력으로 적 미사일의 운동 에너지를 소모시킨다.

### 1.3 WVR 단거리 AAM + 기총(`gun_20mm`) 분담 교리

- **HOBS(High Off-Boresight) 단거리 AAM**: 근접전 진입 시 기수 오프보어사이트(예: ±30°~±60°) 이내·$R_{\min} \le R \le R_{\text{tr}}$ 창에서 단거리 AAM(`aam_short`)을 선제 발사한다.
- **아군 안전각 & ROE 게이트**: 다대다 근접전(2:2/4:4)에서는 시선 원뿔 내 아군기 존재 시 발사를 억제하고(`EngagementCriteria`), `no_strike` 구역 및 교전 승인 상태를 확인한다.
- **기총 전환 (`gun_20mm`)**: $R < R_{\min}$ 또는 AAM 잔량 0 시 기존 `bfm_rule` / `bfm_rl`(`mappo_2v2`/`mappo_4v4`)과 M61A1 20mm 기관포(`gun_20mm`, 사거리 152.4–914.4 m)로 즉시 전환한다.

---

## 2. 공대지 정밀유도무장(AGM) & SEAD/DEAD 협동 교리

공개 다기체 SEAD/DEAD 임무 계획 문헌(AIAA Infotech@Aerospace 2005; AIAA GNC 2006; IEEE Access 2020; IEEE TAES 2023)은 대공방어망 제압(SEAD) 및 파괴(DEAD)에서 **시간적·기능적 결합 제약(Precedence & Temporal Coupling)**을 핵심으로 다룬다.

1. **Stand-off 사거리 유지**: 타격기(Shooter)는 적 방공 위협 반경(SAM/AAA WEZ) 바깥에서 AGM(`agm_short` / 향후 중거리 `agm_standoff`)의 `range_optimal` 진입 시점에 발사하고 즉시 이탈(Breakaway)해 생존성을 확보한다.
2. **EA(재밍) + AGM 패키지 협동 (`DEC-106`, `DEC-118`)**:
   - 선행 단계(Precedence 1): 전자전(EA) 기체가 `JammerCommand`로 적 방공 레이다/통신망을 재밍(`truth/event/jam_zone`)해 방어 효력을 저하시킨다.
   - 타격 단계(Precedence 2): 패키지 내 타격기가 재밍 창(Window) 동안 표적에 AGM을 발사한다.
3. **살보 배분(Salvo Allocation) & BDA 자율 재지정 (`DEC-117`)**:
   - 표적 가치·방어 강도에 따라 1발(Single) 또는 2발 이상 살보(Salvo)를 배정한다.
   - 탄착(`StrikeActivity.IMPACT`) 후 정찰기 EO/IR 탐지(`Detection` → `TrackShare`)로 피해평가(BDA)를 수행하고, 표적 생존 시 `auto_retarget` + `PlanModificationRequest`(`DEC-130`)로 잔여 무장 기체에 자동 재할당한다.

---

## 3. 배회탄 · FPV 드론 군집 교전 교리

### 3.1 모기(Mothership) 투하 독립 FPV (`DEC-138` · `IMP-LNK-036` 직결)

- **Stand-off 모기 생존 + 투하 운용**: 고가·장거리 모기(Carrier)는 적 방공망 밖 안전 고도/거리에 체공하며 탑재된 소형 저가 FPV(`stowed` 예약 슬롯, `DEC-138`)를 순차 투하한다.
- **멀티홉 P2P 통신 중계 (`IMP-LNK-036`)**: 저고도 지형 차폐(`NO_LOS`) 또는 장거리(`OUT_OF_RANGE`)로 지상국(GCS)과 직접 통신이 끊긴 투하 FPV를 위해, 고고도에 체공 중인 모기 또는 중계 드론이 `--multihop-max-hops >= 2` 기반 1~2홉 P2P 중계 노드 역할을 수행한다.
- **종말 자율 돌입 (`fpv_terminal`)**: 투하 후 독립 에이전트로 활성화된 FPV는 `fpv_terminal` MA로 표적을 추종·돌입하고 근접신관/직접충돌 탄두로 타격한다.

### 3.2 군집 포화 공격: 다방위 접근 + 동시 도달 시간 동기화(TOT / ITCG)

방공 화력통제 체계의 순차 교전 용량(Engagement Queue)을 초과시키는 핵심 메커니즘은 **공간 분산(Multi-axis / Bracket)**과 **시간 집중(Simultaneous Time-on-Target, TOT)**의 결합이다.

- **이론 근거 (Jeon, Lee, & Tahk 2006, 2010)**:
  - 단일 유도탄의 지정 시각 도달을 위한 **충돌시간 제어 유도법칙(ITCG, Impact-Time-Control Guidance, IEEE TCST 2006)**은 비례항법(PN)에 잔여비행시간 오차 $\epsilon_t = t_{\text{des}} - t_{\text{go}}$ 피드백 항을 추가해 비행 경로 곡률을 조절한다.
  - 다수 유도탄의 통신 기반 협동 살보 공격(AIAA JGCD 2010)은 각 기체의 추정 잔여비행시간 $t_{\text{go},i}$를 P2P로 공유해 합의 도달 시각 $t_{\text{TOT}} = \max_i t_{\text{go},i} + \Delta t_{\text{margin}}$에 수렴시킨다.
- **다방위(Multi-axis) 분산 접근**: 표적 주위 $360^\circ$를 $N$개 방위각 섹터($\theta_k = \theta_0 + 2\pi k / N$)로 분할해 각 FPV/배회탄이 서로 다른 진입점(IP, Initial Point)을 거쳐 **동일 $t_{\text{TOT}}$에 동시 돌입**하도록 제어한다(선행 기체는 선회/감속 또는 경로 우회로 $t_{\text{go}}$를 늘리고, 후행 기체는 최대 속도로 직진).

### 3.3 Hunter-Killer (정찰-타격 분업) · 기만(Decoy) · 인간 승인 ROE 게이트

```mermaid
flowchart LR
    H["Hunter (EO/IR 정찰기)<br/>고고도 탐색 · 표적 식별"] -->|"P2P TrackShare / MA_Entity"| CBBA["분산 경매 (CBBA)<br/>표적 할당 · 역할 분업"]
    H -->|"C2 MA_ApprovalRequest<br/>(DEC-075)"| GCS["GCS / 인간 승인자<br/>ROE · weapons_free / no_strike"]
    GCS -->|"승인 응답 (APPROVED)"| CBBA
    CBBA -->|"투하 명령 (DEC-138)"| M["Mothership (Stand-off)<br/>FPV 투하 + 멀티홉 P2P 중계"]
    M -->|"Deploy (wpn-*-01..N)"| K["Killer FPV 군집<br/>다방위 분산 + TOT 동기화 돌입"]
    M -. "기만 경로(Decoy)" .-> D["Decoy UAV<br/>방공 시선·재밍 유인"]
    K -->|"BDA 재확인"| H
```

- **Hunter-Killer 분업**: 센서가 우수한 Hunter 기체가 안전 고도에서 표적을 탐지·공유(`TrackShare` / `MA_Entity`)하면, 저가 Killer(배회탄/FPV)는 센서 비용을 최소화한 채 공유 트랙으로 유도된다.
- **기만(Decoy) 조합**: 일부 기체(또는 선행 웨이브)가 정면 고RCS/재밍 경로로 방공망의 시선과 요격 자원을 유인하는 동안, 주력 Killer 군집이 측면·후방 저고도로 침투한다.
- **인간 승인 및 ROE 게이트 (`DEC-075`)**: 모든 치명적 타격 직전 `EngagementCriteria`(`weapons_free` / `no_strike` 다각형)와 `MA_ApprovalRequest` → `MA_ApprovalRequestStatus(APPROVED)` 게이트를 반드시 통과하도록 설계해 Human-on-the-Loop 통제를 유지한다.

---

## 4. `SwarmFlSim` 적용 설계안 및 단계별 구현 로드맵

### 4.1 현행 `SwarmFlSim` 보유 자산 vs 교리 적용 격차(Gap) 분석

| 구분 | 작성 시점 `SwarmFlSim` 보유 자산 (`main` `5112674`, 계약 `0.31.0`) | 교리 구현을 위한 추가 보강 항목 |
| :--- | :--- | :--- |
| **무장·프로파일 (`payload/`)** | `aam_short.json`, `agm_short.json`, `fpv.json`, `gun_20mm.json`, `camera.json`, `jammer.json`, 동적 `MA_WEZ`(6종 사거리, `DEC-119`), `time_to_impact_s`, 모기 발사 독립 FPV(`DEC-138`) | **① `aam_bvr.json` 프로파일 추가**(중거리 BVR 공개 일반값: 예 `max_range_m ≈ 40–60 km`, 부스트-서스테인/항력, `active_range_m` A-Pole 모델링)<br/>**② `agm_standoff.json` 프로파일**(선택, Stand-off 15–25 km) |
| **동역학 (`dynamics/`)** | 2/3/5/6-DoF 완결(12상태 Wind-Quaternion 5-DoF 다기종 `f16`/`fa18`/`f15`/`red_degraded`, 6-DoF Aerosonde), `energy_frac`, `nav_noise`, 외부 SITL(`DEC-145`) | 기존 5-DoF(`f16`/`f15`/`fa18`)로 BVR Crank/Notch/Drag 즉시 구현 가능(추가 동역학 변경 불필요) |
| **통신 (`datalink/`)** | 거리·SNR·DEM LOS·재밍·버스트 손실·대역폭 큐·1 Hz 집계·**멀티홉 P2P(`--multihop-max-hops`, `IMP-LNK-036`)** | 기존 멀티홉 P2P 그대로 모기 중계에 활용 가능 |
| **자율 MA (`algorithms/`)** | `cbba_strike`, `coop_strike`, `fpv_terminal`, `bt_mission`, `bfm_rule`, `bfm_rl`(1:1·2:2·4:4 MAPPO), `LostLinkGuard` | **① 신규 MA `bvr_aam_doctrine`**<br/>**② 신규 MA `fpv_swarm_doctrine`** |
| **C2·승인·ROE (`gateway/`, `ui/`)** | `MA_ApprovalRequest`/`Status`(`DEC-075`), `EngagementCriteria`(`no_strike`), `PlanModificationRequest`(`DEC-130`), `GroupAssignment`(`DEC-118`) | 기존 L1 인터페이스 100% 재사용(계약 `0.31.0` 무변경) |

### 4.2 신규 교리 모듈 2종 상세 설계 (모두 A-GRA L1 경계 `DEC-013` 준수)

#### 모듈 1: `bvr_aam_doctrine` (BVR/WVR 공대공 미사일 교전 MA)
- **입력 (L1 전용)**: `NavigationReport`(자체 상태), `Detection`/`TrackShare`(적 위치·속도), `WeaponEngagementZone`(`MA_WEZ`: `range_optimal`, `range_turn_and_run`, `range_minimum`), `StoreLoadout`(AAM/기총 잔량), `StrikeActivity`(`time_to_impact_s`로 A-Pole/F-Pole 추적).
- **상태기계 (6상태)**:
  1. `PATROL`: CAP 궤도 비행(`RacetrackCurve`) + 탐색.
  2. `COMMIT_SORT`: 적 탐지 시 아군 간 `P2P`로 표적 ID·거리 공유 후 중복 없는 1:1/다대다 표적 배정(Azimuth-Split 또는 CBBA).
  3. `LAUNCH`: $R \le R_{\text{opt}}$(또는 $R_{\text{tr}}$) 및 ROE·아군 안전각 충족 시 `StrikeCommand(aam_bvr` / `aam_short)` 발사.
  4. `CRANK`: 발사 직후 표적 방위 ±60° 오프셋으로 `HsaCommand` 선회(F-Pole 최대화·레이다 짐벌 유지), `time_to_impact_s <= t_active`(A-Pole) 도달 대기.
  5. `SKATE_OR_DEFEND`: A-Pole 도달(Skate 모드) 또는 적 거리 ≤ `MAR` / 적 미사일 위협 추정 시 `Notch`(±90° 빔) → `Drag/Pump`(180° 최대 속도 이탈 + 저고도 하강) 수행 후 위협 해소 시 `COMMIT_SORT` 복귀.
  6. `WVR_MERGE`: Banzai 모드 또는 $R < R_{\min}$·BVR 미사일 소진 시 `bfm_rule` / `bfm_rl` 기동 + `aam_short`/`gun_20mm`로 자동 핸드오버.

#### 모듈 2: `fpv_swarm_doctrine` (Hunter-Killer · 모기 투하 · 다방위 TOT 포화 공격 MA)
- **역할 파라미터 (`role`: `hunter` | `mothership` | `killer_fpv` | `decoy`)**:
  - `hunter`: 고고도 `search_area` / `RacetrackCurve` 선회, EO/IR 탐지 표적을 `TrackShare`(`P2P`)로 공유하고 최초 교전 시 `MA_ApprovalRequest`로 인간 승인 획득.
  - `mothership`: 표적 외곽 Stand-off 거리(예: 4–8 km)에서 `OrbitCurve` 체공하며 `CBBA` 할당 결과에 따라 `stowed` FPV(`DEC-138`)를 순차 투하(`StrikeCommand(fpv)`)하고, `--multihop-max-hops >= 2` 환경에서 통신 중계 유지.
  - `killer_fpv`: 투하 활성화 직후 `P2P`로 동료 FPV와 추정 잔여비행시간 $t_{\text{go},i} = d_i / V_i$를 교환해 합의 도달 시각 $t_{\text{TOT}} = \max_j t_{\text{go},j} + \Delta t$를 산출. 각 기체는 할당된 방위각 섹터 $\theta_k$의 진입점(IP)을 경유하며 속도 조절($V_{\text{cmd}} = \text{clamp}(d_i / (t_{\text{TOT}} - t), V_{\min}, V_{\max})$) 및 경로 곡률 보정(ITCG 근사)으로 **동시 도달($|\Delta t_{\text{impact}}| < 1.0\ \mathrm{s}$)**을 달성.
  - `decoy`: 선행 정면 경로로 비행·재밍(`JammerCommand`)을 수행해 방어 시선을 유인.
- **안전·ROE 불변식**: `EngagementCriteria`의 `no_strike` 구역 및 미승인 표적에 대해서는 투하·돌입을 즉시 억제하고 안전 선회(`HoldTask`)로 전환한다.

### 4.3 추천 단계별 구현 로드맵 (계약 `0.31.0` 무변경)

| 단계 | 범위 | 주요 산출물 | 검증 기준 (신규 TC 제안) |
| :--- | :--- | :--- | :--- |
| **1단계**<br/>(BVR AAM 교리) | `payload/profiles/aam_bvr.json`, `algorithms/`(`bvr_aam_doctrine`), `scenario/examples/`, `qa/` | 중거리 BVR 공개 일반값 프로파일, `bvr_aam_doctrine` MA(DLZ/NEZ·Target Sorting·Crank F-Pole·Skate/MAR·Notch/Drag·WVR 전환), 2:2 BVR 데모 시나리오 (`dof5` `f16`/`f15`) | `TC-AGT-204` (단위: DLZ 발사·Crank ±60°·MAR 이탈·WVR 핸드오버), `TC-QA-251` (2:2 BVR 실스택 E2E: F-Pole 측정, C4 MA 경계 위반 0, lockstep 결정성) |
| **2단계**<br/>(FPV 군집 포화 교리) | `algorithms/`(`fpv_swarm_doctrine`), `scenario/examples/`, `qa/` | `fpv_swarm_doctrine` MA(Hunter-Killer + 모기 Stand-off 투하·멀티홉 중계 + 다방위 TOT 시간 동기화 + `MA_ApprovalRequest` ROE 게이트), Hunter 1 + 모기 2 + 투하 FPV 8기 포화 공격 데모 시나리오 | `TC-AGT-205` (단위: TOT 동기화·다방위 분산·ROE 차단), `TC-QA-252` (모기+FPV 8기 실스택 E2E: 동시 탄착 분산 `< 1.5 s`, 모기 생존, 멀티홉 중계 전달, C4 경계 위반 0) |

---

## 5. 참고 문헌 (공개 배포 / Distribution A 학술 자료)

1. **Robert L. Shaw** (1985). *Fighter Combat: Tactics and Maneuvering*. Naval Institute Press, Annapolis, MD. (BVR/WVR 에너지-기동성·DLZ/NEZ·F-Pole·Crank/Notch/Drag 공개 교전 기하 원전)
2. **In-Soo Jeon, Jin-Ik Lee, and Min-Jea Tahk** (2006). "Impact-Time-Control Guidance Law for Anti-Ship Missiles." *IEEE Transactions on Control Systems Technology*, Vol. 14, No. 2, pp. 260–266. DOI: `10.1109/TCST.2005.863655`
3. **In-Soo Jeon, Jin-Ik Lee, and Min-Jea Tahk** (2010). "Homing Guidance Law for Cooperative Attack of Multiple Missiles." *AIAA Journal of Guidance, Control, and Dynamics*, Vol. 33, No. 1, pp. 275–280. DOI: `10.2514/1.40136`
4. **Han-Lim Choi, Luc Brunet, and Jonathan P. How** (2009). "Consensus-Based Decentralized Auctions for Robust Task Allocation." *IEEE Transactions on Robotics*, Vol. 25, No. 4, pp. 912–926. (CBBA 분산 표적 할당 원전)
5. **Joao P. A. Dantas, André N. Costa, Diego Geraldo, Marcos R. O. A. Máximo, and Takashi Yoneyama** (2021). "Weapon Engagement Zone Maximum Launch Range Estimation Using a Deep Neural Network." *arXiv:2111.04474* / Springer LNCS. DOI: `10.48550/arXiv.2111.04474`, `10.1007/978-3-030-91699-2_14`
6. **Joao P. A. Dantas, André N. Costa, Diego Geraldo, Marcos R. O. A. Máximo, and Takashi Yoneyama** (2021). "Engagement Decision Support for Beyond Visual Range Air Combat." *arXiv:2111.03059*.
7. **Joao P. A. Dantas, Marcos R. O. A. Máximo, and Takashi Yoneyama** (2023). "Autonomous Agent for Beyond Visual Range Air Combat: A Deep Reinforcement Learning Approach." *Proceedings of ACM SIGSIM-PADS 2023* / *arXiv:2304.09669*. DOI: `10.1145/3573900.3593631`
8. **AIAA Infotech@Aerospace** (2005). "Multiple UAV Dynamic Task Allocation Using Mixed Integer Linear Programming in a SEAD Mission." DOI: `10.2514/6.2005-7164`
9. **AIAA Guidance, Navigation, and Control Conference** (2006). "UAV Cooperative Task Assignments for a SEAD Mission Using Genetic Algorithms." DOI: `10.2514/6.2006-6588`
10. **IEEE Access** (2020). "Three-Dimensional Mountain Complex Terrain and Heterogeneous Multi-UAV Cooperative Combat Mission Planning." DOI: `10.1109/ACCESS.2020.3033408`
11. **IEEE Transactions on Aerospace and Electronic Systems** (2023). "A Deadlock-Free Hybrid Estimation of Distribution Algorithm for Cooperative Multi-UAV Task Assignment With Temporally Coupled Constraints." DOI: `10.1109/TAES.2023.3262334`

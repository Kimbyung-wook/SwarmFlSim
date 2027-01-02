# 군집·편대 알고리즘 근거문헌 명세서 및 `algorithms/` 편입 설계

- **대상 범위**: `experiments/swarm_alg_lab/` 선행 검증 알고리즘군(비학습·결정론적 수리 모델, MARL 제외) 및 2단계 `algorithms/`(`swarm.ma`) 정식 편입 설계
- **관련 문서**: [00_proposal.md](../00_core/00_proposal.md) · [02_registry.md](../00_core/02_registry.md) · [03_traceability.md](../00_core/03_traceability.md) · [10_contracts.md](../00_core/10_contracts.md) · [55_open_arsenal_guide.md](../10_architecture/55_open_arsenal_guide.md)
- **보안·표준 경계**: 모든 아키텍처 매핑은 `DEC-013`·`DEC-014` 및 공개(`Distribution Statement A`) A-GRA 6.0a XSD(`006.0.ASK`)만을 기준으로 하며, 배포 제한 문서를 인용하지 않는다.

---

## 1. 검증된 원문헌 서지표 (9편 + 선행 1편)

| ID | 분류 | 알고리즘 | 저자 (연도) | 출판물 / 권(호), 쪽 | DOI |
|---|---|---|---|---|---|
| **LIT-01** | 분산 임무할당 | **CBBA** (Consensus-Based Bundle Algorithm) | Choi, H.-L., Brunet, L., & How, J. P. (2009) | *IEEE Transactions on Robotics*, 25(4), 912–926 | `10.1109/TRO.2009.2022523` |
| **LIT-02** | 충돌회피 | **ORCA / RVO2** (Optimal Reciprocal Collision Avoidance) | van den Berg, J., Guy, S. J., Lin, M., & Manocha, D. (2011) | *Robotics Research (ISRR 2009)*, Springer STAR 70, 3–19 | `10.1007/978-3-642-19457-3_1` |
| **LIT-03** | 충돌회피 | **APF** (Artificial Potential Field) | Khatib, O. (1986) | *The International Journal of Robotics Research (IJRR)*, 5(1), 90–98 | `10.1177/027836498600500106` |
| **LIT-04** | 안전제어 | **CBF** (Control Barrier Functions — Safety Barrier Certificates) | Wang, L., Ames, A. D., & Egerstedt, M. (2017) | *IEEE Transactions on Robotics*, 33(3), 661–674 | `10.1109/TRO.2017.2659727` |
| **LIT-05** | 경로추종 | **VFG** (Vector Field Path Following) | Nelson, D. R., Barber, D. B., McLain, T. W., & Beard, R. W. (2007) | *IEEE Transactions on Robotics*, 23(3), 519–529 | `10.1109/TRO.2007.898976` |
| **LIT-06** | 군집비행 | **$\alpha$-lattice Flocking** | Olfati-Saber, R. (2006) | *IEEE Transactions on Automatic Control*, 51(3), 401–420 | `10.1109/TAC.2005.864190` |
| **LIT-07** | 군집비행 | **Cucker-Smale Model** | Cucker, F., & Smale, S. (2007) | *IEEE Transactions on Automatic Control*, 52(5), 852–862 | `10.1109/TAC.2007.895842` |
| **LIT-08** | 한국형 군집 | **Hybrid Flocking (ACS + APF + VFG)** | Song, Y., Lim, S., Myung, H., Lee, H., Jeong, J., Lim, H., & Oh, H. (2023) | *Expert Systems with Applications*, 229, 120457 *(선행: Lim et al., 2019, RED-UAS)* | `10.1016/j.eswa.2023.120457` *(선행: `10.1109/REDUAS47371.2019.8999710`)* |
| **LIT-09** | 한국형 군집 | **증강 쿠커-스메일 (마할라노비스 거리·자유도 변형)** | 정재휘 (Jung, J.-H., 2020, ADD) | *한국항공우주학회지 (JKSAS)*, 48(8), 573–580 | `10.5139/JKSAS.2020.48.8.573` |

---

## 2. 알고리즘별 핵심 수식 및 설계 파라미터

### 2.1 분산 임무할당 — CBBA (LIT-01)
- **목적함수 (시간 할인 경로 보상)**:
  $$S_i(p_i) = \sum_{j \in p_i} c_j \lambda_j^{\tau_{ij}(p_i)}, \quad \lambda_j \in (0, 1]$$
- **Phase 1 (번들 구성)**: 최대 번들 크기 $|b_i| \le L_t$ 이내에서 역할·무장 호환 작업 중 한계 이득 $c_{ij}(b_i) = \max_{n \le |p_i|} S_i(p_i \oplus_n \{j\}) - S_i(p_i)$가 현재 최고 입찰 $y_{ij}$를 초과하는 작업을 탐욕 추가한다. 원논문 §IV-A에 따라 비-DMG 진동을 방지하기 위해 번들 접두사 기반 DMG 상한($\tilde{c}_{ij}(b_i) = \min_{0 \le r \le |b_i|} c_{ij}(b_i^{(r)})$)을 적용한다.
- **Phase 2 (합의·충돌 해소)**: 이웃 $k \in \mathcal{N}_i$와 $(y_{kj}, z_{kj}, s_{km})$을 교환해 원논문 Table I 규칙(`Update`/`Reset`/`Leave`)을 적용하고, 아웃비드된 최초 번들 위치 $\bar{n}$ 이후의 후속 작업을 연쇄 해제한다. 연결 그래프(직경 $D$)에서 최대 $N \cdot L_t \cdot D$ 라운드 이내 충돌 없는 합의 수렴을 보장한다.

### 2.2 충돌회피 및 안전제어 (LIT-02, LIT-03, LIT-04)
- **ORCA / RVO2 (LIT-02)**: 상호 속도 장애물 $VO_{A|B}^{\tau}$ 경계에서 최소 보정 벡터 $\mathbf{u}$의 절반을 각 에이전트가 분담하는 선형 반평면 집합 $\text{ORCA}_{A|B}^{\tau} = \{\mathbf{v} : (\mathbf{v} - (\mathbf{v}_A + \tfrac{1}{2}\mathbf{u})) \cdot \mathbf{n} \ge 0\}$ 위에서 선호 속도 $\mathbf{v}_A^{\text{pref}}$에 가장 가까운 안전 속도를 2D 선형계획으로 계산한다.
- **APF (LIT-03)**: 목표 인력 포텐셜 $U_{\text{att}}(\mathbf{q}) = \tfrac{1}{2} k_a \|\mathbf{q} - \mathbf{q}_g\|^2$와 장애물·이웃 척력 포텐셜
  $$U_{\text{rep}}(\mathbf{q}) = \begin{cases} \tfrac{1}{2} k_r \left(\tfrac{1}{\rho(\mathbf{q})} - \tfrac{1}{\rho_0}\right)^2, & \rho(\mathbf{q}) \le \rho_0 \\ 0, & \rho(\mathbf{q}) > \rho_0 \end{cases}$$
  의 음의 기울기 $\mathbf{F} = -\nabla U_{\text{att}} - \nabla U_{\text{rep}}$로 회피 가속도를 생성한다.
- **CBF 안전 장벽 인증서 (LIT-04)**: 쌍별 안전 거리 함수 $h_{ij}(\mathbf{x}) = \|\mathbf{p}_i - \mathbf{p}_j\|^2 - D_s^2 \ge 0$의 전방 불변성을 위해 $\dot{h}_{ij} + \gamma h_{ij}^3 \ge 0$ (또는 2차 상대 차수 제동 장벽) 제약 하에서 명목 제어 입력 $\mathbf{u}_{\text{nom}}$과의 오차를 최소화하는 QP $\min_{\mathbf{u}} \|\mathbf{u} - \mathbf{u}_{\text{nom}}\|^2$를 푼다.

### 2.3 경로추종 및 군집비행 (LIT-05, LIT-06, LIT-07, LIT-08, LIT-09)
- **VFG (LIT-05)**: 직선 경로 횡오차 $e_y$에 대해 목표 방위각 $\chi^d(e_y) = \chi^q - \chi^\infty \tfrac{2}{\pi}\arctan(k_{\text{path}} e_y)$, 원형 선회(반경 $R$, 거리 $d$)에 대해 $\chi^d(d) = \varphi + \lambda\left(\tfrac{\pi}{2} + \arctan\left(k_{\text{orbit}}\tfrac{d - R}{R}\right)\right)$를 생성한다.
- **$\alpha$-lattice Flocking (LIT-06)**: 매끄러운 $\sigma$-노름 $\|\mathbf{z}\|_\sigma = \tfrac{1}{\epsilon}(\sqrt{1 + \epsilon\|\mathbf{z}\|^2} - 1)$ 기반 구배항(응집·분리), 속도 정렬항(이웃 합의), 항법 피드백항($\gamma$-에이전트 추종)의 합 $\mathbf{u}_i = \mathbf{f}_i^g + \mathbf{f}_i^d + \mathbf{f}_i^\gamma$로 격자 편대를 유지한다.
- **Cucker-Smale (LIT-07)**: 통신 가중치 $\psi(r) = \tfrac{K}{(1 + r^2)^\beta}$를 이용해 속도 합의 $\dot{\mathbf{v}}_i = \tfrac{1}{N}\sum_{j=1}^N \psi(\|\mathbf{x}_i - \mathbf{x}_j\|)(\mathbf{v}_j - \mathbf{v}_i)$를 수행한다($\beta \le 1/2$에서 무조건 정렬).
- **한국형 Hybrid Flocking — ACS + APF + VFG (LIT-08)**: 고정익 UAV 속도·선회 제약 하에서 적응형 Cucker-Smale(ACS) 속도·방위 정렬, APF 기체 간 충돌회피, VFG 경로추종을 가중 결합하여 편대 비행과 장애물 회피를 동시 달성한다.
- **증강 쿠커-스메일 — 마할라노비스 거리·자유도 변형 (LIT-09)**: 편대 종횡비·이방성 분리 요구를 반영하기 위해 유클리드 거리 대신 양의 정부호 행렬 $\mathbf{M}$ 기반 마할라노비스 거리 $d_M(\mathbf{x}_i, \mathbf{x}_j) = \sqrt{(\mathbf{x}_i - \mathbf{x}_j)^\top \mathbf{M} (\mathbf{x}_i - \mathbf{x}_j)}$와 자유도 변형 가중 함수를 결합한다.

### 2.4 주요 파라미터 요약표

| 알고리즘 | 핵심 파라미터 | 권장 초기값 (고정익 UAV 20–30 m/s 기준) | 비고 |
|---|---|---|---|
| **CBBA** | `max_bundle` ($L_t$), `discount` ($\lambda$), `required_role` | $L_t=3$, $\lambda=0.99$ | DMG 접두사 상한 적용 (`cbba.py`) |
| **ORCA / RVO2** | 안전 반경 $R_s$, 시간 지평 $\tau$, 최대 속력 $v_{\max}$ | $R_s=30\text{ m}$, $\tau=5\text{ s}$ | 2D 선형계획, 상호 분담 |
| **APF** | 인력 계수 $k_a$, 척력 계수 $k_r$, 영향 반경 $\rho_0$ | $\rho_0=80\text{ m}$ | 국소 최소점 회피용 접선 성분 보완 가능 |
| **CBF** | 안전 거리 $D_s$, 장벽 계수 $\gamma$, 최대 가속도 $a_{\max}$ | $D_s=40\text{ m}$, $\gamma=1.0$ | QP 실행불가능 시 슬랙 완화 |
| **VFG** | 진입각 $\chi^\infty$, 수렴 이득 $k_{\text{path}}, k_{\text{orbit}}$ | $\chi^\infty=\pi/2$, $k_{\text{path}}=0.02\text{ m}^{-1}$ | 바람 보정 시 대지속도·코스각 사용 |
| **$\alpha$-lattice** | 격자 간격 $d$, 상호작용 반경 $r$, $\epsilon$ | $d=120\text{ m}$, $r=1.5d$, $\epsilon=0.1$ | 비충돌 응집·정렬 |
| **Cucker-Smale** | 결합 세기 $K$, 감쇠 지수 $\beta$ | $K=1.0$, $\beta=0.4$ | $\beta \le 0.5$ 무조건 정렬 |
| **Hybrid ACS** | ACS 가중치, APF 반경, VFG 이득 | $d_{\text{sep}}=60\text{ m}$, $k_{\text{vfg}}=0.02$ | 고정익 속력 $[v_{\min}, v_{\max}]$ 포화 |
| **Mahalanobis CS** | 공분산/가중 행렬 $\mathbf{M}$, 감쇠 지수 $\beta$ | $\mathbf{M}=\text{diag}(1, \kappa^2)$ | 종방향·횡방향 이방성 편대 간격 |

---

## 3. A-GRA 6.0a L1 포트 매핑 (`DEC-013`, `DEC-014`)

모든 알고리즘은 MA(Mission Autonomy) 내부 계층에 위치하며, `truth/**`·`sim/ctrl/**`·`onboard_batch/**`에 직접 접근하지 않고 오직 6개 L1 포트만 사용한다.

| 알고리즘군 | `C2` (GCS ⇄ MA) | `VI` (MA ⇄ FA) | `MS` (센서·무장) | `MP` (임무·경로) | `P2P` (기체 간) | `MD` (기록) |
|---|---|---|---|---|---|---|
| **CBBA** | `TaskCommand` / `TaskStatus` (목표·결과 보고), `GroupAssignment` (팀 범위) | `NavigationReport` (자체 위치·속력 추정) | `StoreLoadout` (무장·역할 호환성 필터) | `MissionPlan` (초기 작업 집합) | `PeerAlgorithmMessage` (`EXT`: `(y, z, s)` 번들 입찰·타임스탬프 교환), `TrackShare` (`MA_Entity`: 동적 표적 공유) | 라운드·합의 점수 기록 |
| **ORCA / APF / CBF** | `TaskCommand` (목표점·선회 지시) | `NavigationReport` 입력 → `FlightCommand` (`HSA` 또는 `Waypoint`) 출력 | — | `MissionPlan` / `RoutePlan` | `PeerStatus` (`MA_PackagePartnerStatusReport` + `MA_PositionReport`: 이웃 위치·속도) | 최소 이격거리·회피 개입 기록 |
| **VFG** | `TaskCommand` (`MoveTo`/`Hold`/`Route`) | `NavigationReport` → `FlightCommand` (`HSA` 방위·속력·고도) | — | `RoutePlan` (항로점 열) | — | 횡오차·경로추종 오차 기록 |
| **$\alpha$-lattice / CS / Hybrid ACS / Mahalanobis CS** | `FormationCommand` (`EXT`), `GroupAssignment` (`STD`) | `NavigationReport` → `FlightCommand` (`HSA`) | — | `MissionPlan` (리더 기준 경로) | `PeerStatus` (이웃 위치·속도), `LeaderUpdate` / `Raft*` (리더 기준점) | 편대 응집도·속도 정렬도 기록 |

> [!NOTE]
> CBBA의 `(y, z, s)` 경매 패킷은 공개 A-GRA 6.0a XSD에 대응 STD 메시지가 없으므로 `DEC-014`에 따라 `P2P` 포트의 `PeerAlgorithmMessage` (`MAPPING_CLASS_EXT`, Gateway 비송출)로 교환한다. 최종 할당 결과는 각 기체가 `TaskStatus` (`MA_TaskStatus`, `STD`)로 GCS에 보고한다.

---

## 4. 실험실 벤치마크 실측 결과 (`experiments/swarm_alg_lab/`)

### 4.1 CBBA 분산 경매 실측 (`experiments/swarm_alg_lab/cbba.py`, `tests/test_cbba.py`)

측정 조건: 2D $1000\times 1000\text{ m}$ 영역 무작위 배치, $v=25\text{ m/s}$, $\lambda=0.99$, $L_t=3$, 시드 10회 평균, DMG 접두사 상한 적용.

| 시나리오 / 토폴로지 | 에이전트 $N$ | 작업 $M$ | 평균 수렴 라운드 (최대) | 중복 할당 | 중앙 탐욕 대비 효율 | 중앙 최적해 대비 효율 |
|---|---:|---:|---:|---:|---:|---:|
| 완전연결 (`complete`, $D=1$) | 4 | 6 | `5.50` (`6`) | `0 / 10` | `1.0000` | `0.9921` |
| 링 (`ring`, $D=2$) | 4 | 6 | `6.80` (`8`) | `0 / 10` | `1.0000` | `0.9921` |
| 체인 (`chain`, $D=3$) | 4 | 6 | `7.80` (`10`) | `0 / 10` | `1.0000` | `0.9921` |
| 완전연결 (`complete`, $D=1$) | 8 | 16 | `8.30` (`10`) | `0 / 10` | `1.0000` | — |
| 링 (`ring`, $D=4$) | 8 | 16 | `14.70` (`19`) | `0 / 10` | `1.0001` | — |
| 체인 (`chain`, $D=7$) | 8 | 16 | `18.60` (`22`) | `0 / 10` | `1.0000` | — |
| 링크 단절 → 복구 (`partitioned` → `ring`) | 8 | 16 | 복구 `12.70` (`14`) | 단절 평균 `11.0` → 복구 **`0 / 10`** | `1.0000` | — |

### 4.2 충돌회피 · 경로추종 · 군집비행 실측 (`experiments/swarm_alg_lab/run_benchmarks.py`)

측정 조건: 고정익 3D 비홀로노믹 커널(`sim_env.py`, $V_{\min}=15\text{ m/s}$, $V_{\text{nom}}=22\text{ m/s}$, $V_{\max}=30\text{ m/s}$, $\omega_{\max}=0.65\text{ rad/s}$, $r_{\text{collision}}=12\text{ m}$, $\Delta t=0.1\text{ s}$). 커널 50기 120s(1,200스텝, `drop_rate=0.1`) 소요 **220.0 ms**, 시드 완전 결정성.

#### (a) 충돌 회피 3종 × 고정익($V_{\min}=15\text{ m/s}$) 대향 교차 & 원통 장애물 2기 회피

| 시나리오 | 안전 필터 | `min_sep_m` | 기체 충돌 | 장애물 충돌 | 정렬도 $\Phi$ | `spread_m` | 연결성분 | 소요(ms) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Head-On + Merge (12 UAV, 6 vs 6) | **ORCA** | `40.34` | `0` | `0` | `0.9992` | `70.9` | `1` | `2205.0` |
| Head-On + Merge (12 UAV, 6 vs 6) | **APF** | `42.30` | `0` | `0` | `0.9950` | `110.4` | `1` | `766.3` |
| Head-On + Merge (12 UAV, 6 vs 6) | **CBF** | `36.04` | `0` | `0` | `0.9983` | `65.4` | `1` | `3015.5` |
| Obstacle + Olfati-Saber (10 UAV) | **ORCA** | `44.60` | `0` | `0` | `0.9998` | `141.7` | `1` | `955.3` |
| Obstacle + Olfati-Saber (10 UAV) | **APF** | `32.12` | `0` | `0` | `0.9980` | `141.7` | `1` | `704.3` |
| Obstacle + Olfati-Saber (10 UAV) | **CBF** | `38.86` | `0` | `0` | `1.0000` | `101.8` | `1` | `1630.3` |

#### (b) Flocking 4종 비교 (12기, 무작위 초기 기수) & VFG 3종 수렴 정밀도

| Flocking 모델 | `min_sep_m` | 충돌 | 정렬도 $\Phi$ | `spread_m` | 소요(ms) |
|---|---:|---:|---:|---:|---:|
| `reynolds` | `57.23` | `0` | `0.9981` | `85.6` | `452.6` |
| `olfati_saber` ($\alpha$-lattice) | `65.93` | `0` | `0.9998` | `120.6` | `412.7` |
| `cucker_smale` (ACS) | `54.07` | `0` | `0.9976` | `83.0` | `425.5` |
| `add_mahalanobis` (정재휘 2020) | `62.72` | `0` | `0.9986` | `88.4` | `398.9` |

| VFG 유도 모드 (Nelson et al. 2007) | 평균 횡/반경 오차(m) | 최대 오차(m) | 비고 |
|---|---:|---:|---|
| `straight_line_vf` | `0.000` | `0.002` | 고도 오차 `0.011 m`, 다중 경유점 반평면 전환 검증 |
| `circular_orbit_vf (CCW)` | `0.890` | `0.956` | $R=200\text{ m}$ 반시계 수렴 |
| `circular_orbit_vf (CW)` | `0.896` | `0.985` | $R=200\text{ m}$ 시계 수렴 |
| `racetrack_vf (CCW)` | `0.452` | `0.875` | 4구간 C1 연속 폐경로 완주 |
| `racetrack_vf (CW)` | `0.452` | `0.875` | 4구간 C1 연속 폐경로 완주 |

#### (c) 한국형 Hybrid ACS + APF + VFG 통합 유도 (10기 + 원통 장애물)

| VFG 모드 | ADD 마할라노비스 | 안전 필터 | `min_sep_m` | 기체 충돌 | 장애물 충돌 | 평균 경로/궤도 오차(m) | 정렬도 $\Phi$ | `spread_m` | 소요(ms) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `straight` | `False` | **APF** | `33.94` | `0` | `0` | `28.14` | `0.9959` | `81.4` | `760.4` |
| `orbit` | `False` | **APF** | `51.14` | `0` | `0` | `36.51` | `0.9486` | `75.0` | `753.1` |
| `racetrack` | `False` | **APF** | `45.63` | `0` | `0` | `31.12` | `0.9943` | `76.8` | `615.3` |
| `orbit` | `True` | **APF** | `51.68` | `0` | `0` | `38.97` | `0.9662` | `74.0` | `767.6` |
| `orbit` | `False` | **ORCA** | `44.66` | `0` | `0` | `46.23` | `0.9971` | `56.2` | `1316.1` |
| `orbit` | `False` | **CBF** | `35.32` | `0` | `0` | `40.09` | `0.9983` | `45.9` | `2658.4` |

---

## 5. 2단계 `algorithms/` (`swarm.ma`) 정식 편입 완료 및 실스택 검증 (`IMP-AGT-084~087`)

2026-12-25 기준 1단계 실험실 검증 알고리즘을 본 프로젝트 `algorithms/` 패키지 및 실스택 E2E 시나리오로 정식 편입 완료했다.

### 5.1 편입 구성 및 엔트리 포인트 (`algorithms/pyproject.toml`)
- **신규 등록 `swarm.ma` 엔트리 포인트 4종**:
  - `cbba_strike` (`swarm_algorithms.cbba_strike:CbbaStrike`, `IMP-AGT-084`): `cbba_core.py` + `PayloadTasker` + `CopFusion` 결합, `P2P` `PeerAlgorithmMessage`(토픽 `"cbba_bid"`) 기반 다중 라운드 분산 번들 경매 및 `SearchArea` 중 합의 완료 시 `StrikeTask` 자율 전환.
  - `hybrid_flocking` (`swarm_algorithms.hybrid_flocking:HybridFlocking`, `IMP-AGT-086`): Reynolds·Olfati-Saber α-lattice·Cucker-Smale·한국형 Hybrid ACS + 공용 CA 3종(`apf`/`orca`/`cbf`) + 공용 VFG 3종(`straight`/`orbit`/`racetrack`) + ADD 마할라노비스 비등방 거리(`mahalanobis`) 통합 일괄 MA.
  - `olfati_flocking` (`swarm_algorithms.hybrid_flocking:OlfatiFlocking`, `IMP-AGT-086`): `flocking_model="olfati_saber"` 프리셋 MA.
  - `acs_flocking` (`swarm_algorithms.hybrid_flocking:AcsFlocking`, `IMP-AGT-086`): `flocking_model="hybrid_acs"` 프리셋 MA.
- **공용 부품 (`IMP-AGT-085`) 및 기존 MA 연동 (`IMP-AGT-087`)**:
  - `algorithms/src/swarm_algorithms/collision_avoidance.py`: NED 평면 공용 CA 3종(`ORCA`·`APF`·`CBF QP`) 및 `avoid`/`avoid_swarm`.
  - `algorithms/src/swarm_algorithms/vector_field.py`: NED + `swarm_api.geo` 연동 공용 VFG 3종(`straight_line_vf[_geo]`·`circular_orbit_vf[_geo]`·`racetrack_vf[_geo]`).
  - `algorithms/src/swarm_algorithms/flocking.py`: 기존 기본값 `ca_mode="none"`(100% 하위 호환) + `ca_mode ∈ ("none", "apf", "orca", "cbf")` 선택 연동.
- **예제 시나리오 및 A-GRA L1 경계**:
  - `scenario/examples/swarm_cbba_hybrid_demo.json`: `alpha` 6기 `hybrid_flocking` + `bravo` 4기 `cbba_strike` + 표적 6개 + `no_strike` 1개 통합 시나리오.
  - `qa/conformance` C4 정적 점검 결과 `algorithms/src/swarm_algorithms/` 16개 파일 99개 import 중 금지 모듈·내부 버스 키 리터럴 **0건**.

### 5.2 하네스 단위 시험(`TC-AGT-192~196`, 37/37 PASS) 및 실스택 실측(`TC-QA-244`, 7/7 PASS)

| 검증 구분 | 시나리오 / 조건 | 실측 핵심 지표 | 판정 |
|---|---|---|---|
| `TC-AGT-192` (`cbba_strike`, 7건) | 4기+6표적, 링 부분연결, 단절→복구, 공중/지상 무장, `no_strike`/`require_approval`, 결정성 | 중복 할당 **0건**, 링크 복구 재합의 100%, L1 경계 위반 0건 | **PASS** |
| `TC-AGT-193` (`hybrid_flocking` 10기 대향 교차+합류) | `orca` / `apf` / `cbf` (5 vs 5, 44 m/s 대향) | `min_sep` **43.19 / 29.07 / 36.96 m**, 충돌 **0건**, `Φ` **0.9983 / 0.9961 / 0.9994** | **PASS** |
| `TC-AGT-194` (Flocking 4종 + 마할라노비스 + 프리셋) | 10기 무작위 초기 기수(`Φ_0=0.000`, 1 Hz P2P) | `Φ` **0.9688~0.9996**, `min_sep` **35.86~53.42 m**, 충돌 **0건**, P2P 차단 시 `neighbors=0` | **PASS** |
| `TC-AGT-195` (VFG 3종 + `no_strike` + `SetParams` + 결정성) | 직선·원형 CW/CCW·레이스트랙, `no_strike` `R=180 m`, `SetParams`, 2회 lockstep | 오차 **0.00 / 11.05 / 5.58 m**, `no_strike` 여유 **+10.97 / +77.97 / +82.71 m** 완주, 바이트 100% 일치 | **PASS** |
| `TC-AGT-196` (`flocking.py` `ca_mode` 연동, 5건) | `none` 하위 호환 + `apf`/`orca`/`cbf` 8기 대향·합류 | `none` 바이트 일치, `min_sep` **74.36 / 72.04 / 72.05 m**, 충돌 **0건**, `Φ` ≥ **0.9976** | **PASS** |
| **`TC-QA-244` 실스택 `cbba_strike`** | `Core+Datalink+Agent` 3-DoF 4기 + 표적 4개 | 발사 **4**, 분담 표적 **4/4**(중복 0건), 격파 **4/4**, `min_sep=392.88 m`, 생존 4/4, `NaN=0` | **PASS** |
| **`TC-QA-244` 실스택 3-DoF CA 3종** | `hybrid_flocking` 대향·합류 (`orca` / `apf` / `cbf`) | `min_sep` **73.59 / 87.09 / 72.99 m**, 충돌 **0건**, 정렬 **0.9983 / 0.9981 / 0.9981**, `NaN=0` | **PASS** |
| **`TC-QA-244` 실스택 6-DoF Aerosonde (`orbit`)** | `acs_flocking` (`mahalanobis=True`, `dof6_pid`) 4기 | `min_sep` **82.12 m**, 충돌 **0건**, 고도 **`[998.6, 1000.5] m`**, 속도 `[18.9, 26.8] m/s`, `NaN=0` | **PASS** |
| **`TC-QA-244` 실스택 6-DoF Aerosonde (`racetrack`)** | `acs_flocking` (`mahalanobis=True`, `dof6_pid`) 4기 | `min_sep` **91.01 m**, 충돌 **0건**, 고도 **`[998.6, 1001.6] m`**, 속도 `[16.8, 26.1] m/s`, `NaN=0` | **PASS** |
| **`TC-QA-244` 실스택 Lockstep 결정성** | `swarm_cbba_hybrid_demo.json` 동일 시드 2회 (`frame=400`) | 21엔티티 `TruthFrame` **2,655 B** 100% 바이트·좌표 일치 | **PASS** |

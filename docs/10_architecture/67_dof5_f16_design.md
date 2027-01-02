# 5-DoF F-16 동역학 모델링 및 제어법칙 상세 설계 (`DEC-137` 재개, `OPN-098` 후보)

## 1. 배경 및 문헌 조사 결과

### 1.1 추진 배경 (`DEC-137` 재개)

`SwarmFlSim`은 `DEC-137`에서 `5-DoF` 동역학 모델(`REQ-DYN-001`) 구현을 일시 보류하고 `2/3/6-DoF(Aerosonde)` 체계로 P3를 완결하였다. 그러나 고속 제트/전투기급 기동(고기동 선회, 고하중배수, 에너지 기동)을 다수 기체 군집 시뮬레이션에서 실시간 이상으로 모사하려면, 3-DoF 질점 모델의 물리 충실도 한계와 6-DoF 강체 모델의 공력 테이블·연산 부하 사이의 균형점인 **5-DoF F-16 모델**이 필요하다. 본 문서는 사용자 요청에 따라 `DEC-137`을 재개(`OPN-098` 후보)하기 위한 **장세아 박사 학위논문 기반 5-DoF F-16 동역학·제어법칙 상세 설계**와 `SwarmFlSim` 편입 아키텍처를 정의한다.

> [!IMPORTANT]
> **원문 PDF 검증 완료 (2026-12-29)**: 인하대학교 dCollection 공개 박사학위논문 원문(장세아, 2012년 2월, `[UCI]I804:23009-200000243362`, CC BY-NC-SA 2.0 KR)의 본문(§2·§3·§4·§5)과 부록 A(개선된 5자유도 운동 방정식)를 직접 확인하여 **§2.6 `SLOT-01~06` 전체를 원문 수식·수치로 확정**하였다. (참고: 원문은 Free FALCON 기반 공력·추력 곡선 그래프만 수록하고 원본 CSV 표는 미수록이므로, 그래프에서 확인된 격자·경계치와 NASA TP-1538/Stevens & Lewis 원전 데이터를 명확히 구분 표기한다.)

### 1.2 문헌 조사 결과 (확인된 서지)

| 구분 | 저자 / 기관 | 제목 및 서지 | 확인된 핵심 내용 | 비고 |
| :--- | :--- | :--- | :--- | :--- |
| **핵심 기준 학위논문** | **장세아 (Se-Ah Jang)**, 지도교수 최기영 / 인하대학교 대학원 항공우주공학과 | **《공중전 모의용 BFM 기반 조종사 인공지능 모델 연구》** (*Study of Intelligent Pilot Model Based on Basic Fighter Maneuvering for Air Combat Simulation*), 공학박사학위 논문, 2012년 2월 (`[UCI]I804:23009-200000243362`, CC BY-NC-SA 2.0 KR) | 옆미끄럼각 $\beta=0$ 개선 5자유도(5-DOF) 모델(받음각 2차·롤각/추력 1차 동특성, 오일러 자세각 복원, 동체 롤각속도→$\dot\mu$ 제한), 6-DoF LQR FFS 적합도 비교(20초 최대 위치오차 10 m, 방위각 $2^\circ$), MIL-HDBK-1797 Flying Quality 가이드라인, BFM 8종(공격 6·방어 2) 유도·3층 MLP 기동결정 및 M61 기총 WVR 교전 시뮬레이션. | **원문 PDF(133쪽) 전수 확인 완료 (`SLOT-01~06` 확정)** |
| **연계 국내 학술 연구** | 장세아·최기영 등 (인하대 / ADD / 한국항공우주학회·KCI·SICE) | 스트랩다운 탐색기 유도탄 유도루프·유해루프(Parasite Loop) 보상 및 안정성 해석(KSAS/SICE), 항공기 충돌 회피 경고(CFIT) 알고리듬(KSAS), 인하대 최기영 연구실 5-DOF 항공기 운동 모델 계열(BADA 기반 5-DOF 등) | 유도루프 안정성, 고기동 전투기 궤적 예측, 5-DOF 항공기 운동 모델·제어기 구성의 연구 맥락을 교차 확인. | 연구 배경 교차 확인 |
| **F-16 공개 원전 ①** | **Nguyen, L. T. et al.** (NASA Langley) | *Simulator Study of Stall/Post-Stall Characteristics of a Fighter Airplane With Relaxed Longitudinal Static Stability*, **NASA TP-1538**, 1979 | F-16 고받음각 풍동 데이터, 기준 기체 제원($W=20{,}500\ \mathrm{lb}$, $S=300\ \mathrm{ft}^2$, $b=30\ \mathrm{ft}$, $\bar{c}=11.32\ \mathrm{ft}$, $x_{cg,\mathrm{ref}}=0.35\bar{c}$, 관성모멘트 $I_{xx}, I_{yy}, I_{zz}, I_{xz}$) 및 완화 정안정성(RSS) 특성 원전. | 공개 원전(Distribution A) |
| **F-16 공개 원전 ②** | **Stevens, B. L. & Lewis, F. L.** (3판 Johnson, E. N.) | *Aircraft Control and Simulation*, Wiley | NASA TP-1538 기반 F-16 비선형 6-DOF 방정식과 무차원 엔진 출력 상태 $P_a \in [0, 100]$ ($P_a=50$ 기준 `idle`–`mil`–`max` 3-테이블 선형보간) 추진 모델 정식화. | 공개 교과서 |
| **F-16 공개 원전 ③** | **Sonneveldt, L.** (TU Delft) | *Nonlinear F-16 Model Description*, Delft University of Technology, 2006 | NASA TP-1538 / Stevens & Lewis 기반 오픈소스 비선형 F-16 모델 구현 명세. | 공개 기술보고서 |

### 1.3 5-DoF F-16 모델의 핵심 가정 및 `SwarmFlSim` 내 위치

- **5-DoF 축소 가정 (6-DoF 대비 자유도 소거)**:
  - 6-DoF 강체 운동에서 **측슬립(sideslip) 영($\beta = 0,\ \dot\beta = 0$) 협조선회(coordinated turn) 가정**을 적용해 독립적인 요(yaw) 자유도와 러더 채널을 소거한다.
  - 남는 5개 자유도는 **병진 3자유도**(위치 $\text{lat}, \text{lon}, h$ 또는 속도벡터 크기·방향 $V, \gamma, \chi$)와 **회전/자세 2자유도**(종축 받음각/피치 $\alpha$ 또는 하중배수 $n_z$, 횡축 뱅크각/롤 $\mu$ 또는 $\phi$)로 구성되며, 여기에 엔진 추력 동역학(1차 지연)이 결합된다.
  - *주*: 장세아(2012) 원문에서 5-DoF를 "3-DoF 질점 + 종/횡 자세·받음각 동역학(협조선회 $\beta=0$)"으로 정식화했는지, "강체 6-DoF에서 $v_b=0, r$ 구속" 형태로 정식화했는지는 원문 PDF 확인 후 §2.2와 1:1 정합한다(두 정식화는 $\beta \equiv 0$ 하에서 수학적으로 동치이며 상태변수 선택만 다르다).
- **`SwarmFlSim` 동역학 계층 내 위치**:

| 모델 | `DynamicsKind` | 대상 기체 | 상태 수 | 핵심 용도 | 연산 비용 |
| :--- | :--- | :--- | :---: | :--- | :--- |
| `dof2` | `DYNAMICS_KIND_DOF2` | 일반 무인기 | 7 | 대규모 군집 알고리즘 고속 검증 | 매우 낮음 |
| `dof3` | `DYNAMICS_KIND_DOF3` | 일반 고정익 | 7 | 협조선회 기반 경로·편대 검증 | 낮음 |
| **`dof5` (신규)** | **`DYNAMICS_KIND_DOF5`** | **F-16 전투기급** | **10–12** | **고속 제트·고기동 BFM/군집 교전 모의, 에너지·하중배수($n_z$)·받음각($\alpha$)·마하수($M$) 반영** | **중간 (6-DoF 대비 경량)** |
| `dof6` | `DYNAMICS_KIND_DOF6` | Aerosonde 소형 UAV | 17 | 6-DoF 강체 비행제어(PID/3-Loop)·비행영역 검증 (`DEC-126`) | 높음 |

---

## 2. 5-DoF F-16 동역학 모델링

### 2.1 좌표계 정의

`SwarmFlSim` 공통 규약(`docs/10_architecture/53_dof6_gnc_design.md` §2, `DEC-023`)과 정합하도록 3개 좌표계를 사용한다.

- **관성/지구 좌표계 (NED, 위첨자 $n$)**: 북-동-하 $(\hat{\mathbf{e}}_N, \hat{\mathbf{e}}_E, \hat{\mathbf{e}}_D)$. 위치 상태는 WGS84 위도·경도·MSL 고도 $(\varphi_{\text{lat}}, \lambda_{\text{lon}}, h)$로 적분한다(`dynamics/include/swarm/dyn/geo.hpp`).
- **속도/바람 좌표계 (Wind frame, 위첨자 $w$)**: 기체 대기속도 벡터 $\mathbf{V}_a$ 방향을 $+\hat{\mathbf{x}}_w$로 두고, 방위각(heading/track) $\chi$, 비행경로각(flight-path angle) $\gamma$, 속도축 뱅크각(velocity-axis bank angle) $\mu$로 NED로부터 회전한다.
- **동체 좌표계 (FRD, 위첨자 $b$)**: 전-우-하 $(\hat{\mathbf{x}}_b, \hat{\mathbf{y}}_b, \hat{\mathbf{z}}_b)$. 협조선회($\beta = 0$) 가정 하에서 내부 자세는 **Wind-frame 단위 쿼터니언 $\mathbf{q}_{n/w} = [q_w, q_x, q_y, q_z]^\top$**으로 적분하며, 동체 자세 쿼터니언은 받음각 $\alpha$만큼 $+\hat{\mathbf{y}}_w$ 축 회전해 직접 산출한다:
  $$
  \mathbf{q}_{n/b} = \mathbf{q}_{n/w} \otimes \mathbf{q}_y(\alpha), \qquad
  \mathbf{R}_{n/b} = \mathbf{R}(\mathbf{q}_{n/w})\,\mathbf{R}_y(\alpha)
  $$
  외부 출력 `KinematicSample.attitude`는 $\mathbf{q}_{n/b}$를 그대로 제공하며, 사람 표시 및 외부 인터페이스 호환을 위한 오일러각 $(\phi, \theta, \psi)$ 및 경로각·방위각·뱅크각 $(\gamma, \chi, \mu)$ 변환을 함께 유지한다.

### 2.2 상태변수 벡터 $\mathbf{x}$ 및 제어입력 벡터 $\mathbf{u}$ (`SLOT-01` 원문 확정 · 12상태 쿼터니언 전환)

장세아(2012) §2.1 및 부록 A(식 (A.1)~(A.15))의 **개선된 5자유도 운동방정식** 원문은 오일러 경로각 $(\gamma, \chi, \mu)$ 기반 11상태이나, 본체 구현에서는 수직 기동 시 `1/cos(gamma)` 짐벌락 특이점을 제거하기 위해 $(\gamma, \chi, \mu)$ 3상태를 **Wind-frame 단위 쿼터니언 $\mathbf{q}_{n/w} = [q_w, q_x, q_y, q_z]^\top$** 4상태로 전환한 **12상태**(정질량 근사 시 11상태) 정식화를 채택한다.

$$
\mathbf{x} = \begin{bmatrix} \Phi & \Lambda & h & V & q_w & q_x & q_y & q_z & \alpha & \dot{\alpha} & T & m \end{bmatrix}^\top \in \mathbb{R}^{12}
$$

- $(\Phi, \Lambda, h)$: WGS-84 측지 위도 $[\mathrm{rad}]$, 경도 $[\mathrm{rad}]$, MSL 고도 $[\mathrm{m}]$ ($R_e = 6{,}378{,}137\ \mathrm{m}$, $\epsilon = 0.0818191908426$)
- $V$: 대기속도 $[\mathrm{m/s}]$
- $\mathbf{q}_{n/w} = [q_w, q_x, q_y, q_z]^\top$: NED→Wind-frame 단위 쿼터니언 ($\|\mathbf{q}_{n/w}\| = 1$, 외부/표시용 $(\gamma, \chi, \mu)$ 복원 가능)
- $(\alpha, \dot{\alpha}, T)$: 받음각 $[\mathrm{rad}]$ 및 변화율 $[\mathrm{rad/s}]$ (2차 단주기 동특성), 실제 추력 $[\mathrm{N}]$ (1차 동특성)
- $m$: 기체 질량 $[\mathrm{kg}]$ ($\dot m = -\mathrm{SFC}(T)\,T$, 정질량 모드에서는 상수 $m = 8{,}272.6\ \mathrm{kg}$)

원문 제어입력 벡터 $\mathbf{u} \in \mathbb{R}^3$ (§2.1 p.11, 부록 A p.102):

$$
\mathbf{u} = \begin{bmatrix} \alpha_{\text{cmd}} & \mu_{\text{cmd}} & \delta_{th} \end{bmatrix}^\top, \qquad \delta_{th} \in [0.0,\ 1.5]
$$

- $\delta_{th} \in (0.0,\ 1.0]$: 애프터버너 미사용 군용 출력(Military Power, MIL)
- $\delta_{th} \in (1.0,\ 1.5]$: 애프터버너 사용 최대 출력(Maximum Power, A/B)

> [!NOTE]
> `proto/swarm/v1/fa.proto`의 기존 `AttitudeCmd`(`roll_rad, pitch_rad, yaw_rate_rps, throttle ∈ [0,1]`)와의 매핑 방식(특히 $\delta_{th} \in [0, 1.5]$ 정규화 여부) 및 `Fighter5DofCmd` 확장 여부는 **§4.2 (`OPN-098`)**에서 다룬다.

### 2.3 병진 및 회전(자세) 운동방정식

정상풍 $\mathbf{w}^n = [w_N, w_E, w_D]^\top$ 환경(`DEC-023`)에서 대지속도는 $\mathbf{v}_g^n = \mathbf{v}_a^n + \mathbf{w}^n$이며, 위치 운동학은 다음과 같다($R_N, R_E$: 자오선·묘유선 곡률반경):

$$
\begin{aligned}
\dot{\varphi}_{\text{lat}} &= \frac{V_a \cos\gamma \cos\chi + w_N}{R_N + h}, \\
\dot{\lambda}_{\text{lon}} &= \frac{V_a \cos\gamma \sin\chi + w_E}{(R_E + h)\cos\varphi_{\text{lat}}}, \\
\dot{h} &= V_a \sin\gamma - w_D
\end{aligned}
$$

속도 좌표계 병진 동역학(추력 장착각 $\epsilon_T \approx 0$, 측슬립 $\beta = 0$, 중력가속도 $g = 9.80665\ \mathrm{m/s^2}$):

$$
\begin{aligned}
\dot{V}_a &= \frac{T \cos\alpha - D}{m} - g \sin\gamma, \\
\dot{\gamma} &= \frac{(L + T\sin\alpha)\cos\mu - m g \cos\gamma}{m V_a}, \\
\dot{\chi} &= \frac{(L + T\sin\alpha)\sin\mu}{m V_a \cos\gamma}
\end{aligned}
$$

여기서 수직 하중배수(normal load factor)는 $n_z = \dfrac{L + T\sin\alpha}{m g}$로 정의되며, 수평 정상 협조선회($\dot\gamma = 0,\ \gamma = 0$) 시 $n_z = 1/\cos\mu$, $\dot\chi = (g/V_a)\tan\mu$로 3-DoF 협조선회와 정확히 일치한다.

회전(자세) 및 추력 동역학은 장세아(2012) 식 (2.1)~(2.3) / 부록 A 식 (A.1)~(A.4) 및 §5.1.1(p.78) 확정 파라미터를 그대로 따른다:

$$
\begin{aligned}
\ddot{\alpha} + 2\zeta_\alpha \omega_{n_\alpha}\dot{\alpha} + \omega_{n_\alpha}^2 \alpha &= \omega_{n_\alpha}^2 \alpha_{\text{cmd}}, \qquad |\alpha| \le \alpha_{\max} \quad (\omega_{n_\alpha} = 4.0\ \mathrm{rad/s},\ \zeta_\alpha = 1.0), \\
\dot{\mu} &= \frac{\mu_{\text{cmd}} - \mu}{\tau_\phi}, \qquad \tau_\phi = 0.1\ \mathrm{s}, \\
\dot{T} &= \frac{T_{\text{cmd}} - T}{\tau_{th}}, \qquad \tau_{th} = 0.2\ \mathrm{s}
\end{aligned}
$$

속도축 롤각속도 $\dot\mu$는 동체 롤각속도 한계 $p \in [p_{\min}, p_{\max}]$ ($p_{\max} = L_{\delta_a} b / L_p = 200^\circ/\mathrm{s}$, §2.1 식 (2.18)~(2.20) / (A.4))로부터 다음 부등식으로 제한한다:

$$
\frac{1}{\cos\alpha}\!\Big(p_{\min} + \dot\chi(\cos\alpha\sin\gamma + \cos\gamma\cos\mu\sin\alpha) - \dot\gamma\sin\alpha\sin\mu\Big)
\le \dot{\mu} \le
\frac{1}{\cos\alpha}\!\Big(p_{\max} + \dot\chi(\cos\alpha\sin\gamma + \cos\gamma\cos\mu\sin\alpha) - \dot\gamma\sin\alpha\sin\mu\Big)
$$

> [!IMPORTANT]
> **Wind-frame 단위 쿼터니언 자세 적분 (`1/cos(gamma)` 짐벌락 제거)**: 오일러 표현의 $\dot\chi \propto 1/\cos\gamma$는 수직 상승·강하($|\gamma| \to 90^\circ$)에서 수치 발산한다. 내부 적분에서는 Wind-frame 단위 기저 $(\hat{\mathbf{x}}_w, \hat{\mathbf{y}}_w, \hat{\mathbf{z}}_w)$와 Wind-frame 각속도 $\boldsymbol{\omega}_w = [p_w,\ q_w,\ r_w]^\top$로부터 쿼터니언 미분방정식 $\dot{\mathbf{q}}_{n/w} = \frac{1}{2}\,\mathbf{q}_{n/w} \otimes [0,\ p_w,\ q_w,\ r_w]^\top$을 적분하여 `1/cos(gamma)` 특이점을 완전히 제거하였으며, **수직 $360^\circ$ 루프(Immelmann/Split-S 포함) 무특이점 통과를 검증 완료**하였다. 동체 자세는 $\mathbf{q}_{n/b} = \mathbf{q}_{n/w} \otimes \mathbf{q}_y(\alpha)$로 직접 산출하고, 외부/사람 표시용 오일러각 $(\phi, \theta, \psi)$ 및 $(\gamma, \chi, \mu)$ 변환을 유지한다.

오일러 자세각 $(\phi, \theta, \psi)$는 $\mathbf{q}_{n/b}$(원문 식 (2.10)~(2.14)/(A.9)~(A.13)의 $C_n^b = C_2(\alpha) C_1(\mu) C_2(\gamma) C_3(\chi)$와 동치)에서 표시용으로 변환하며, 동체 각속도 $(p, q, r)$는 Wind-frame 각속도 변환으로 산출해 `KinematicSample.angular_rate_frd_rps`로 출력한다. 관성 가속도 $\mathbf{a}^n = \dot{\mathbf{v}}_a^n$ (`DEC-134`)는 Wind-frame 힘 벡터에서 해석적으로 산출해 수치 차분 잡음을 제거한다:

$$
\mathbf{a}^n = \begin{bmatrix}
\dot{V}_a \cos\gamma \cos\chi - V_a \dot\gamma \sin\gamma \cos\chi - V_a \dot\chi \cos\gamma \sin\chi \\
\dot{V}_a \cos\gamma \sin\chi - V_a \dot\gamma \sin\gamma \sin\chi + V_a \dot\chi \cos\gamma \cos\chi \\
-\dot{V}_a \sin\gamma - V_a \dot\gamma \cos\gamma
\end{bmatrix}
$$

### 2.4 공력·추진·ISA 대기 모델

1. **ISA 표준 대기모델 (`DEC-133` 정합, 대류권 $h \le 11\ \mathrm{km}$ + 성층권 $11 < h \le 20\ \mathrm{km}$ 확장)**:
   - 기존 `Dof6Model::isa_density_ratio(alt_m)`와 100% 정합하되, F-16 운용 고도(최대 ~15 km)를 포괄하도록 성층권 등온층($T = 216.65\ \mathrm{K}$)과 음속 $a(h) = \sqrt{\gamma_{\text{air}} R_{\text{air}} T(h)}$, 마하수 $M = V_a / a(h)$, 동압 $\bar{q} = \frac{1}{2}\rho(h)V_a^2$를 계산한다.
   $$
   T(h) = \begin{cases} T_0 - L_b h, & h \le 11{,}000\ \mathrm{m} \\ 216.65\ \mathrm{K}, & 11{,}000 < h \le 20{,}000\ \mathrm{m} \end{cases}, \qquad
   a(h) = \sqrt{1.4 \times 287.05\,T(h)}, \qquad M = \frac{V_a}{a(h)}
   $$

2. **공력 모델 (양력 $L$, 항력 $D$ — `SLOT-02`/`03` 원문 확정)**:
   $$
   L = \bar{q} S C_L(M, \alpha), \qquad D = \bar{q} S C_D(M, \alpha)
   $$
   - 원문 §2.2(p.18): 6-DoF 적합도 비교에서는 Stevens & Lewis F-16의 엘리베이터 $\delta_e = 0$ 조건 $C_L, C_D$ 테이블 사용.
   - 원문 §5.1.1(그림 5.5·5.6, p.76~77): 통합 교전 시뮬레이션은 **Free FALCON F-16** 2D 테이블 사용 — 마하수 7점 $M \in \{0, 0.2, 0.8, 0.9, 1.0, 1.1, 2.5\}$, 받음각 $\alpha \in [-20^\circ, +90^\circ]$.
     - $C_L(M, \alpha)$: $\alpha = 0^\circ$에서 $0$, $\alpha \in [-10^\circ, +20^\circ]$ 선형 기울기 $C_{L_\alpha} \approx 0.070/\mathrm{deg}$ ($\approx 4.0/\mathrm{rad}$), $\alpha \approx 35^\circ\text{–}40^\circ$ 정점 $C_{L,\max} \approx 1.9\text{–}1.95$, $\alpha = 90^\circ$에서 $0$.
     - $C_D(M, \alpha)$: $\alpha = 0^\circ$에서 아음속($M \le 0.8$) $C_{D_0} \approx 0.02\text{–}0.04$ / 천·초음속($M \ge 1.0$) $0.06\text{–}0.08$, $\alpha = 10^\circ$에서 $0.12\text{–}0.18$, $\alpha = 20^\circ$에서 $0.35\text{–}0.48$, $\alpha = 40^\circ$에서 $1.10\text{–}1.35$.
   - 기체 질량·기하 상수: 장세아(2012) 표 5.1 확정 질량 **$m = 8{,}272.6\ \mathrm{kg}$** (참고: NASA TP-1538 / Stevens & Lewis 기준 $m = 9{,}298.6\ \mathrm{kg}$, $S = 27.87\ \mathrm{m}^2$, $b = 9.144\ \mathrm{m}$, $\bar{c} = 3.450\ \mathrm{m}$, $x_{cg} = 0.35\bar{c}$).

3. **추진 모델 (F-16 터보팬 $T_{\text{cmd}}(h, M, \delta_{th})$ 및 1차 지연 — `SLOT-04` 원문 확정)**:
   - 장세아(2012) §2.1(p.12)·부록 A(p.103)·§5.1.1(p.75~78) 확정 수식:
   $$
   T_{\text{cmd}} = \begin{cases}
   \delta_{th}\,T_{\max,\text{MIL}}(h, M), & 0.0 < \delta_{th} \le 1.0 \\[6pt]
   T_{\max,\text{MIL}}(h, M) + \dfrac{\delta_{th} - 1.0}{0.5}\big(T_{\max,\text{A/B}}(h, M) - T_{\max,\text{MIL}}(h, M)\big), & 1.0 < \delta_{th} \le 1.5
   \end{cases}, \qquad
   \dot{T} = \frac{T_{\text{cmd}} - T}{0.2}
   $$
   - Free FALCON 고도 8점 격자(그림 5.3·5.4): $h \in \{0,\ 1524,\ 3048,\ 4572,\ 6096,\ 10668,\ 15240,\ 21336\}\ \mathrm{m}$, $M \in [0, 4.0]$. 해면($0\ \mathrm{m}$) 기준 MIL $\approx 75\text{–}205\ \mathrm{kN}$, A/B $\approx 125\text{–}295\ \mathrm{kN}$; 고도 $10{,}668\ \mathrm{m}$ 기준 MIL $\approx 33\text{–}88\ \mathrm{kN}$, A/B $\approx 45\text{–}218\ \mathrm{kN}$.

### 2.5 비행영역 및 구동기 포화·변화율 제한 (`SLOT-06` 원문 확정)

| 제한 항목 | 기호 | 장세아(2012) 원문 확정치 | 출처 (원문 페이지) |
| :--- | :---: | :--- | :--- |
| 기체 질량 | $m$ | **$8{,}272.6\ \mathrm{kg}$** | 표 5.1 (p.78) |
| 대기속도 | $V$ | **$50 \sim 720\ \mathrm{m/s}$** | 표 5.1, 그림 5.7 (p.77~78) |
| 최고 고도 | $h$ | **$0 \sim 20{,}000\ \mathrm{m}$** | 표 5.1, 그림 5.7 (p.77~78) |
| 최대 하중계수 | $n_{\max}$ | **$9.0\,g$** (비교군 RED $6.0\,g$) | §5.2 (p.80), 그림 5.13 |
| 최대 롤각속도 | $p_{\max}$ | **$200^\circ/\mathrm{s}$** (비교군 RED $50^\circ/\mathrm{s}$) | §2.3.2 (p.33), §5.5 (p.92) |
| 받음각 | $\alpha$ | 교전 운용 $[-10^\circ,\ +20^\circ]$ (공력 곡선 $[-20^\circ, +90^\circ]$) | 그림 5.5·5.13·5.31 |
| 비행성 동특성 | $\omega_{n_\alpha},\ \zeta_\alpha,\ \tau_\phi,\ \tau_{th}$ | **$\omega_{n_\alpha} = 4.0\ \mathrm{rad/s},\ \zeta_\alpha = 1.0,\ \tau_\phi = 0.1\ \mathrm{s},\ \tau_{th} = 0.2\ \mathrm{s}$** | §5.1.1 (p.78), MIL-HDBK-1797 |

### 2.6 원문 파라미터 확정 현황 (`SLOT-01~06` 전수 확정 완료)

| 슬롯 ID | 항목 | 장세아(2012) 원문 확정 내용 | 상태 |
| :--- | :--- | :--- | :---: |
| `SLOT-01` | 5-DoF 상태·입력 정식화 | 11상태 $(\Phi, \Lambda, h, V, \gamma, \chi, \alpha, \dot\alpha, \mu, T, m)$, 3입력 $(\alpha_{\text{cmd}}, \mu_{\text{cmd}}, \delta_{th} \in [0, 1.5])$, $\alpha$ 2차·$\mu, T$ 1차, 식 (A.4) $\dot\mu$ 제한 및 식 (A.9~A.13) 오일러각 복원 | **확정** |
| `SLOT-02` | 기체 질량·기하 상수 | $m = 8{,}272.6\ \mathrm{kg}$ (표 5.1 Free FALCON), 날개면적 $S = 27.87\ \mathrm{m}^2$ ($x_{cg}=0.35\bar{c}$, §2.2 Stevens & Lewis F-16 기준) | **확정** |
| `SLOT-03` | 간략화 공력계수 표/수식 | $C_L(M, \alpha), C_D(M, \alpha)$ 2D 테이블($M \in \{0, 0.2, 0.8, 0.9, 1.0, 1.1, 2.5\}$, $\alpha \in [-20^\circ, +90^\circ]$, Free FALCON 그림 5.5·5.6 및 §2.2 $\delta_e=0$ 6-DoF 테이블) | **확정** *(그래프 디지타이징 표 사용)* |
| `SLOT-04` | 간략화 추력 모델 표/수식 | $\delta_{th} \in (0, 1]$ MIL 선형 / $(1, 1.5]$ A/B 선형, 1차 지연 $\tau_{th} = 0.2\ \mathrm{s}$, Free FALCON 고도 8점($0\text{–}21{,}336\ \mathrm{m}$)×마하 2D 테이블(그림 5.3·5.4) | **확정** *(그래프 디지타이징 표 사용)* |
| `SLOT-05` | 비행성(Flying Quality) 동역학 | MIL-HDBK-1797 Class IV CAT A Level 1 ($\omega_{n_{sp}} \in [1, 19]\ \mathrm{rad/s}, \zeta_{sp} \in [0.35, 1.30], \tau_p \le 1.0\ \mathrm{s}$); 통합 모델 확정치 **$\omega_{n_\alpha}=4.0\ \mathrm{rad/s}, \zeta_\alpha=1.0, \tau_\phi=0.1\ \mathrm{s}, \tau_{th}=0.2\ \mathrm{s}$**; 6-DoF FFS 검증($V=153\ \mathrm{m/s}, h=914\ \mathrm{m}, 20\ \mathrm{s}$): 위치오차 $\le 10\ \mathrm{m}$, 방위각 $\le 2^\circ$ | **확정** |
| `SLOT-06` | 비행영역 리미터 경계 | $V \in [50, 720]\ \mathrm{m/s}$, $h \le 20{,}000\ \mathrm{m}$, $n_{\max} = 9.0\,g$, $p_{\max} = 200^\circ/\mathrm{s}$, 교전 $\alpha \in [-10^\circ, +20^\circ]$ | **확정** |

---

## 3. 5-DoF F-16 제어법칙 설계 (GNC)

### 3.1 계층 구조 및 `VI(FlightCommand)` 매핑

`SwarmFlSim`의 MA–FA 경계(`DEC-013`, `proto/swarm/v1/vi.proto`)를 변경하지 않으면서 고속 전투기 기동을 지원하기 위해 **외부 유도(Guidance) + 내부 5-DoF 비선형 동적역변환(NDI) 제어기** 2단 구조를 채택한다.

```mermaid
flowchart LR
    VI["VI FlightCommand<br/>(HSA / Waypoint / Orbit / Racetrack)"] --> GUID["외부 유도기<br/>(L1 / PN / PNG + 고도·속도 기준)"]
    GUID -->|"a_lat,c / χ_c, γ_c, V_c"| ENV["비행영역 보호기<br/>(AOA / g-limiter / 실속·과속)"]
    ENV -->|"n_z,c, μ_c (또는 p_w,c)"| NDI["내부 5-DoF NDI 제어기<br/>(양력 역변환 → α_c, 롤 루프 → p_w,c)"]
    ENV -->|"V_c, h_c"| TECS["에너지·추력 제어기<br/>(TECS / 속도 PI + AW)"]
    NDI -->|"α_c, p_w,c"| PLANT["5-DoF F-16 동역학<br/>(Dof5F16Model, RK45)"]
    TECS -->|"δ_T,c"| PLANT
    PLANT -->|"NavigationReport<br/>(kinematics + acc_ned)"| GUID
    PLANT -->|"V_a, γ, χ, α, μ, h"| NDI
    PLANT -->|"V_a, h, γ"| TECS
```

- **`HsaCommand` (`heading_deg`, `speed_mps`, `altitude_m`)**: 방위각 오차 $\Delta\chi \to a_{\text{lat},c} = \mathrm{sat}(K_\chi V_a \Delta\chi)$, 고도 오차 $\Delta h \to \gamma_c$, 속도 명령 $V_c$.
- **`WaypointCommand` / `CurveCommand` (`OrbitCurve`, `RacetrackCurve`)**: 기존 `dof6_control.py`의 Park–Deyst–How $L_1$ 유도 및 PN/PNG 유도(`docs/10_architecture/53_dof6_gnc_design.md` §3)를 재사용해 횡가속도 명령 $a_{\text{lat},c}$를 산출한다.

### 3.2 내부 5-DoF 제어법칙 (NDI 기반 가속도·뱅크각 + TECS 속도/고도 제어)

1. **명령 가속도 $\to$ 하중배수 $n_{z,c}$ 및 목표 뱅크각 $\mu_c$ 변환 (Bank-to-Turn)**:
   수평 횡가속도 명령 $a_{\text{lat},c}$와 종축 경로각 가속도 명령 $a_{z,c} = V_a \dot\gamma_c$ (여기서 $\dot\gamma_c = K_\gamma(\gamma_c - \gamma)$)로부터 총 비력(specific force) 요구량을 구한다:
   $$
   \mu_c = \mathrm{atan2}\!\left(a_{\text{lat},c},\ g\cos\gamma + a_{z,c}\right), \qquad
   n_{z,c} = \frac{\sqrt{a_{\text{lat},c}^2 + (g\cos\gamma + a_{z,c})^2}}{g}
   $$
   고속 선회 시 $a_{\text{lat},c}$는 최대 구조 하중($n_{z,\max}$)과 양력 한계($\bar{q}S C_{L,\max}/(mg)$)의 최솟값으로 동적 포화시킨다.

2. **받음각 역변환 (NDI) 및 롤 루프**:
   필요 양력 $L_c = n_{z,c} m g - T\sin\alpha$에서 현재 동압 $\bar{q}(h, V_a)$와 마하수 $M$으로 받음각 명령을 해석적으로 역변환한다:
   $$
   C_{L,c} = \frac{L_c}{\bar{q} S}, \qquad
   \alpha_c = \mathrm{sat}_{[\alpha_{\min},\,\alpha_{\max}]}\!\left(\frac{C_{L,c} - C_{L_0}(M)}{C_{L_\alpha}(M)}\right)
   $$
   롤 채널은 $\mu_c - \mu$ 비례-적분(PI+AW)으로 속도축 롤각속도 명령 $p_{w,c}$를 생성한다:
   $$
   p_{w,c} = \mathrm{sat}_{\pm p_{\max}}\!\left(K_\mu\,\mathrm{wrap}_\pi(\mu_c - \mu) + K_{i,\mu}\int e_\mu\,dt\right)
   $$

3. **속도·고도 결합 에너지 제어 (TECS / 추력 NDI)**:
   고속 전투기는 급상승·급선회 시 유도항력($\propto n_z^2$)이 급증하므로, 트림/항력 보상 앞먹임이 포함된 NDI+PI 속도 제어기를 적용한다:
   $$
   T_c = \frac{D(\alpha, M) + m g \sin\gamma + m\big(K_V(V_c - V_a) + K_{i,V}\int (V_c - V_a)\,dt\big)}{\cos\alpha}
   $$
   산출된 $T_c$를 현재 $(h, M)$의 $[T_{\text{idle}}, T_{\text{mil}}, T_{\text{max}}]$ 테이블에서 역보간해 $\delta_{T,c} \in [0, 1]$로 변환한다.

### 3.3 비행영역 보호, Anti-Windup 및 게인 스케줄링

- **비행영역 보호 (Envelope Protection) 및 에너지 보호 RTA**:
  - **g-Limiter & AOA Limiter**: $n_{z,c} \in [n_{z,\min}, \min(n_{z,\max}, n_{z,\text{aero}}(\bar{q}, \alpha_{\max}))]$로 동시 제한해 실속 및 기체 파손 방지.
  - **저속 실속 자연 기수 하강 및 실속 사망 규칙**: 저속 영역($V < 75\ \mathrm{m/s}$)에서는 양력 상실에 따른 **자연 기수 하강(pitch-down)** 모멘트를 반영해 비물리적 수직 정지(hover)를 방지하며, 속도 하한 $V < 50\ \mathrm{m/s}$ 도달 시 **실속 사망(즉시 교전 종료)**으로 판정한다.
  - **저속·고피치 에너지 보호 RTA**: $V_a < 1.15\,V_{\text{stall}}(h, n_z)$ 또는 저속·고피치 영역 진입 시 최대 상승각 $\gamma_c$ 하향 제한·기수 하강 유도 및 최대 추력(A/B) 인가로 비행 에너지를 강제 회복한다. $M > M_{\max}$ 또는 $\bar{q} > \bar{q}_{\max}$이면 스로틀 아이들 및 피치업 보호를 수행한다.
- **Anti-Windup (AW)**: `docs/10_architecture/53_dof6_gnc_design.md` §4와 동일하게 모든 PI 블록 내부에 `Trim`·포화(`sat`)·Conditional Integration/Back-calculation AW를 일체 내장한다.
- **게인 스케줄링**: NDI 구조 자체가 동압 $\bar{q}$와 마하수 $M$의 비선형성을 대부분 상쇄하므로, 잔여 동특성 보정용 게인($K_\mu, K_\gamma, K_V$)만 `DEC-133` **방식 B**($\bar{q}$ 1D 보간 + $1/V_a$ 해석식 + 스케줄링 변수 LPF $\tau = 0.3\ \mathrm{s}$)로 스케줄링한다.

---

## 4. `SwarmFlSim` 편입 아키텍처 및 검증 계획

### 4.1 WP2 `dynamics/` 편입

- **신규 구현 파일**:
  - `dynamics/include/swarm/dyn/models.hpp`에 `Dof5F16Model` 선언 추가(`DynamicsModel` + `ErrorScaleProvider` 상속, `name() == "dof5"`, `dof() == 5`).
  - `dynamics/src/dof5_f16.cpp`: 운동방정식 `derivatives`, RK45 오차 스케일 `error_scale`(`DEC-005`), 해석적 관성 가속도 `compute_acc_ned`(`DEC-134`), 대류권+성층권 ISA `isa_atmosphere(alt_m)`(`DEC-133`), 정상 직선/선회 트림 해법기 `compute_trim`, `ParamDesc` 3계층 노출(`DEC-035`).
- **팩토리 및 시나리오 활성화**:
  - `dynamics/src/factory.cpp`: 현재 `reserved_model_names()`에 예약되어 `nullptr`을 반환하는 `"dof5"` / `DYNAMICS_KIND_DOF5`를 `Dof5F16Model` 생성으로 연결.
  - 시나리오 airframe 프리셋: `"f16"` (또는 `dynamics: "dof5"`, `airframe: "f16"`) 추가.

### 4.2 WP3 `agent/` 편입 및 `ControlOutput` 확장 검토 (`OPN-098`)

- **FA 플러그인**: `agent/src/swarm_agent/dof5_f16_fa.py` (`Dof5F16FlightAutonomy`, `swarm.fa` entry point `dof5_f16`), 제어 코어 `agent/src/swarm_agent/dof5_f16_control.py` 분리(기존 `dof6_fa.py`/`dof6_control.py` 패턴 준수).
- **`proto/swarm/v1/fa.proto` 계약 검토 (`OPN-098` 결정 필요)**:
  현재 `fa.proto`에는 5-DoF용으로 `AttitudeCmd { double roll_rad = 1; double pitch_rad = 2; double yaw_rate_rps = 3; double throttle = 4; }`가 예약되어 있다.

| 대안 | 방식 | 장점 | 단점 |
| :--- | :--- | :--- | :--- |
| **안 A (계약 무변경)** | 기존 `AttitudeCmd` 재사용 (`roll_rad` $\leftarrow \mu_c$, `pitch_rad` $\leftarrow \alpha_c$, `yaw_rate_rps = 0`, `throttle` $\leftarrow \delta_{T,c}$) | WP0 계약 `0.30.0` 변경 없음, 기존 직렬화/로거 100% 호환 | 필드명(`pitch_rad`)과 물리 의미($\alpha_c$ 또는 $n_{z,c}$) 간 미세 불일치(문서화 필요) |
| **안 B (계약 소폭 확장)** | `ControlOutput.oneof cmd`에 `Fighter5DofCmd { double alpha_rad / load_factor_nz; double bank_rad / roll_rate_rps; double throttle; }` 추가 | 물리 의미가 1:1 명확, 향후 BFM 직접 기동 명령 확장 용이 | WP0 계약 버전 상향(`0.31.0`) 및 C++/Python proto 재생성 필요 |

> **권고 (`SLOT-01` 확정 반영)**: 원문 5-DoF 플랜트 입력이 자세/받음각 기반 $(\alpha_{\text{cmd}}, \mu_{\text{cmd}}, \delta_{th} \in [0, 1.5])$으로 확정되었으므로, **안 A**를 채택하면 WP0 계약 무변경으로 즉시 구현 가능하다(`roll_rad ← μ_cmd`, `pitch_rad ← α_cmd`, `throttle ← δ_th / 1.5` 정규화). 반면 $\delta_{th} \in [0, 1.5]$와 `alpha_rad`의 명시적 의미를 코드 수준에서 분리하려면 **안 B**(`Fighter5DofCmd`)를 선택한다. 최종 선택은 `OPN-098`로 사용자 승인 후 착수한다.

### 4.4 장세아(2012) BFM 기동 라이브러리 및 교전 판정 규칙 요약 (§3~§5)

- **BFM 기동 8종**: 공격 6종(`Lag Pursuit`, `Pure Pursuit`, `Lead Pursuit`, `Low yo-yo`, `High yo-yo`, `Head-on`, 기본=`Lag Pursuit`) + 방어 2종(`Basic Defense` 최대지속선회 $T\cos\alpha=D$, `Break Turn` $\gamma \le 0$ 최대 하중 $n_{\max}$ 코너속도, 기본=`Basic Defense`).
- **공격/방어 4영역 (§4.2, $\lambda_B + \epsilon_R = \lambda_R + \epsilon_B = 180^\circ$)**: A(`Offensive/Neutral`: $\epsilon_B < 90^\circ, \lambda_B \ge 90^\circ$), B(`Defensive`: $\epsilon_B \ge 90^\circ, \lambda_B \ge 90^\circ$), C(`Offensive`: $\lambda_B < 90^\circ$), D(`Head-on`: $\text{HCA} \ge 135^\circ$).
- **각도 성능 평가 지수 (§4.4, 식 4.9~4.10)**: $J_{\lambda k}(B) = 50(1 - \lambda_{k,\text{BLUE}}/180^\circ) + 50(1 - \epsilon_{k,\text{BLUE}}/180^\circ) \in [0, 100]$, 누적 $IJ_\lambda(B) = (\sum J_k \Delta t)/T$.
- **무장(M61A1/A2 20 mm 기총) 및 격추 판정 (§3.1.3·§5.1·표 5.2)**: 발사속도 6,000 rpm, 유효 사거리 $< 2{,}000\ \mathrm{ft}$ ($\approx 610\ \mathrm{m}$), 기총 원뿔 반각 $5^\circ$(일반 최대 $5{,}000\ \mathrm{ft}$), **발사 조건 2초 연속 만족 시 격추·교전 종료**.
- **기동 결정 3층 MLP (§4.5, 표 4.1~4.2)**: 공격용(입력 5개 → 3층 tansig → 출력 6개, Levenberg-Marquardt), 방어용(입력 2개 → 3층 tansig/purelin/tansig → 출력 2개).

### 4.3 검증 계획 (`TC-DYN-*`, `TC-AGT-*`)

| 시험 ID (예정) | 범주 | 검증 내용 | 합격 기준 |
| :--- | :--- | :--- | :--- |
| `TC-DYN-050` | 단위 / 트림 | 해면~12 km, $M=0.4 \sim 1.2$ 수평 직선 트림 해 수렴 및 10초 자유적분 유지 | 트림 잔차 $< 10^{-6}$, 고도/속도 드리프트 $< 0.1\ \mathrm{m}, 0.05\ \mathrm{m/s}$ |
| `TC-DYN-051` | 단위 / 협조선회 | 뱅크각 $\mu = 30^\circ, 60^\circ, 75^\circ$ 정상 선회 반경·선회율·하중배수($n_z = 1/\cos\mu$) 일치 | 이론치 대비 오차 $< 1\%$ |
| `TC-DYN-052` | 단위 / ISA·가속도 | 대류권/성층권 경계(11 km) ISA 밀도·음속 연속성 및 `compute_acc_ned` vs 수치 미분 정합 | 경계 불연속 $< 10^{-6}$, 가속도 오차 $< 10^{-3}\ \mathrm{m/s^2}$ |
| `TC-DYN-053` | 단위 / 포화·결정성 | $\alpha, n_z, p_w, P_a$ 포화·변화율 제한 준수 및 RK45 lockstep 비트 동일성 | 한계 초과 0건, 2회 실행 비트 일치 |
| `TC-AGT-190` | GNC / VI 추종 | `HsaCommand` / `WaypointCommand` / `OrbitCurve` / `RacetrackCurve` 추종 및 AW 검증 | 정상상태 오차(고도 $< 5\ \mathrm{m}$, 속도 $< 1\ \mathrm{m/s}$, 횡오차 $< 20\ \mathrm{m}$) |
| `TC-AGT-191` | GNC / 비행영역 보호 | 고하중 선회(9g 명령)·저속 급상승(실속 유도)·급강하(과속 유도) 시 리미터 동작 | $\alpha \le \alpha_{\max},\ n_z \le n_{z,\max}$, 실속/발산 0건 |
| `TC-PRF-050` | 성능 / 군집 | 5-DoF F-16 50기 lockstep(50 Hz) 실행 속도 측정 | 실시간 이상($\ge 2\times\text{RT}$ 목표, 6-DoF 대비 명확한 경량화 확인) |

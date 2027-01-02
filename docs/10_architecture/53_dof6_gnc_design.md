# Aerosonde 6-DoF 유도·제어법칙 설계 및 비행영역 검증 (`DEC-126`)

## 1. 개요 및 핵심 결정

SwarmFlSim 6-DoF 고정익 모델(`dof6`, Aerosonde)의 외부 유도, 비행제어, 포화·전환 처리 및 전 비행영역 게인 스케줄링의 결정과 근거를 정리한다.

| 항목 | 결정 | 근거 | 구현·검증 |
| :--- | :--- | :--- | :--- |
| 비행 제어법칙 | **Law 1** (`dof6_pid`, Cascade PID) + **Law 2** (`dof6_3loop`, Three-Loop Topology) 이중 제공 | 저가형 고정익 표준 자세 캐스케이드와 고기동 가속도 3-루프 구조를 동일 6-DoF 플랜트에서 비교·전환 가능하게 함 | [dof6_control.py](../../agent/src/swarm_agent/dof6_control.py), [dof6_fa.py](../../agent/src/swarm_agent/dof6_fa.py) |
| 외부 유도 법칙 | $L_1$ (점·경로·선회) + PN + PNG + 저크 제한기 | Law 1은 $L_1$ 기반, Law 2는 $L_1$/PN/PNG 선택 및 BTT(`bank`)/STT(`flat`) 할당 지원 | [dof6_control.py](../../agent/src/swarm_agent/dof6_control.py) |
| Anti-Windup / Bumpless | PI/PID 및 Three-Loop **블록 내부에 `Trim`·포화(`sat`)·AW·BT 일체 내장** | 트림을 포함한 실제 조종력 포화를 제어기가 직접 인지해 와인드업 차단 및 법칙 전환 시 무충돌 복원 | `TC-AGT-180`, `TC-AGT-181` ([test_agent_dof6.py](../../agent/tests/test_agent_dof6.py)) |
| 게인 스케줄링 | **방식 B 물리변수 스케줄링** ($\bar q$ 1D 7-knot 선형 보간 + $1/V_a$ 해석식 + 스케줄링 변수 LPF $\tau=0.3\ \mathrm{s}$) | 공력 모멘트는 $\bar q$에, 고도 운동학은 $V_a$에 직접 비례하므로 2D 테이블 대비 파라미터가 간결하고 외삽·보간 안정성이 우수 | `TC-AGT-182` ([test_agent_dof6.py](../../agent/tests/test_agent_dof6.py)) |
| 주파수 영역 검증 | $5\times 5$ 설계 격자(25점) + $4\times 4$ 중간 검증 격자(16점) = **41개 지점 전 루프 PASS** | MIL-F-9490D / MIL-STD-1797 기준($\mathrm{PM} \ge 45^\circ$, $\mathrm{GM} \ge 6\ \mathrm{dB}$, $\zeta_{\mathrm{DR,cl}} \ge 0.50$)을 미학습 중간 지점까지 검증 | [gnc/dof6_gnc_spec.tex](../gnc/dof6_gnc_spec.tex) |

### 출판용 LaTeX/TikZ/PGFPlots 원본

전체 수식 명세서와 상세 블록 선도·Bode 선도·스케줄링 곡선의 출판용 LaTeX 원본은 [docs/gnc/](../gnc/README.md)에 보관한다(PDF/PNG 생성 방법은 [gnc/README.md](../gnc/README.md) 참조).

| 파일 | 내용 |
| :--- | :--- |
| [gnc/dof6_gnc_spec.tex](../gnc/dof6_gnc_spec.tex) | AIAA/IEEE 형식 전체 명세서 본문 |
| [gnc/fig1_law1_cascade_pid.tex](../gnc/fig1_law1_cascade_pid.tex) | Fig 1. Law 1 (Cascade PID) 4채널 블록 선도 (TikZ) |
| [gnc/fig2_law2_three_loop.tex](../gnc/fig2_law2_three_loop.tex) | Fig 2. Law 2 (Three-Loop Topology) 전체 블록 선도 (TikZ) |
| [gnc/fig3_antiwindup_bumpless.tex](../gnc/fig3_antiwindup_bumpless.tex) | Fig 3. PID 및 Three-Loop 내부 AW·BT 상세 구조 (TikZ) |
| [gnc/fig4_flight_envelope.tex](../gnc/fig4_flight_envelope.tex) | Fig 4. ISA 기반 비행영역 및 41개 지점(25 설계 + 16 중간) 분포 (PGFPlots) |
| [gnc/fig5_bode_law1.tex](../gnc/fig5_bode_law1.tex) | Fig 5. Law 1 방식 B 개루프 Bode 선도 (PGFPlots) |
| [gnc/fig6_bode_law2.tex](../gnc/fig6_bode_law2.tex) | Fig 6. Law 2 방식 B 개루프 Bode 선도 (PGFPlots) |
| [gnc/fig7_gain_schedule.tex](../gnc/fig7_gain_schedule.tex) | Fig 7. 방식 B 물리변수($\bar q$ 1D + $1/V_a$) 적합 곡선 (PGFPlots) |

---

## 2. 좌표계, 6-DoF 기체 및 구동기 모델

관성 좌표계는 **NED**(북-동-하, 위첨자 $n$), 동체 좌표계는 **FRD**(전-우-하, 위첨자 $b$)를 사용한다. 단위 쿼터니언 $\mathbf{q} = [e_0, e_1, e_2, e_3]^\top$으로부터 회전행렬 $\mathbf{R}_{n/b} \in SO(3)$, 역변환 $\mathbf{R}_{b/n} = \mathbf{R}_{n/b}^\top$, ZYX 오일러각 $(\phi, \theta, \psi)$가 정의된다.

- 수평 속도 $V_h = \sqrt{v_N^2 + v_E^2}$, 총 대기속도 $V_a = \sqrt{v_N^2 + v_E^2 + v_D^2}$, 고도 $h = -p_D$, 상승률 $\dot h = -v_D$, 비행경로각 $\gamma = \arcsin(-v_D / V_a)$.
- 수평 속도 단위벡터 $\hat{\mathbf{e}}_V = \frac{1}{V_h}[v_N, v_E, 0]^\top$, 우측 법선 단위벡터 $\hat{\mathbf{n}}_R = \hat{\mathbf{e}}_D \times \hat{\mathbf{e}}_V = \frac{1}{V_h}[-v_E, v_N, 0]^\top$.
- 조종 입력 $\boldsymbol{\delta}_c = [\delta_{a,c}, \delta_{e,c}, \delta_{r,c}, \delta_{t,c}]^\top$, 포화 한계 $\delta_{a,e,r} \in [-30^\circ, +30^\circ]$, $\delta_t \in [0, 1]$.
- 1차 구동기·엔진 지연 모델($\omega_a = 25\ \mathrm{rad/s}$, $\tau_e = 0.3\ \mathrm{s}$, C++ [models.cpp](../../dynamics/src/models.cpp)와 동일):

$$
G_{\mathrm{act}}(s) = \frac{\delta_i(s)}{\delta_{i,c}(s)} = \frac{1}{1 + s/\omega_a}\ (i\in\{a,e,r\}),\qquad
G_{\mathrm{eng}}(s) = \frac{\delta_t(s)}{\delta_{t,c}(s)} = \frac{1}{1 + \tau_e s}
$$

Aerosonde(Beard & McLain Table E.2, $m=11.0\ \mathrm{kg}$, $S=0.55\ \mathrm{m}^2$, $b=2.8956\ \mathrm{m}$, $\bar c=0.18994\ \mathrm{m}$)의 공력 조종 미계수 부호:

$$
C_{\ell_{\delta_a}} = +0.17 > 0,\qquad
C_{m_{\delta_e}} = -0.99 < 0\ (\texttt{PITCH\_SIGN}=-1),\qquad
C_{n_{\delta_r}} = -0.069 < 0\ (\texttt{YAW\_SIGN}=-1)
$$

수평 직선 트림 $(\alpha_{\mathrm{trim}}, \theta_{\mathrm{trim}}, \phi_{\mathrm{trim}}, \delta_{a,\mathrm{trim}}, \delta_{e,\mathrm{trim}}, \delta_{r,\mathrm{trim}}, \delta_{t,\mathrm{trim}})$은 $7\times 7$ Levenberg–Marquardt 해법기로 계산해 내부 트림 앞먹임으로 공급한다.

---

## 3. 외부 유도 법칙 ($L_1$, PN, PNG) 및 저크 제한기

최대 횡가속도 한계 $a_{\max} = g \tan\phi_{\max}$ 내에서 우측 양($+$) 수평 횡가속도 명령 $a_{\mathrm{lat},c}$를 생성한다.

- **Park–Deyst–How $L_1$ 점/경로 유도 (`l1_point_accel`):** 상대벡터 $\mathbf{r} = [\Delta n, \Delta e]^\top$, $L_1 = \|\mathbf{r}\|_2$, $\eta = \angle(\mathbf{v}_h, \mathbf{r})$에 대해

$$
a_{\mathrm{lat},c}^{L_1} =
\begin{cases}
  \mathrm{sat}_{\pm a_{\max}}\!\left(\dfrac{2V_h^2}{L_1}\sin\eta\right), & \cos\eta \ge 0 \\
  \mathrm{sgn}(\sin\eta)\,a_{\max}, & \cos\eta < 0\ (\text{후방 기준점 최대 선회})
\end{cases}
$$

- **$L_1$ 선회 유도 (`l1_loiter_accel`, 방향 $c \in \{+1\text{ (CW)}, -1\text{ (CCW)}\}$, 반경 $R_o$):** 원 밖 역방향($\|\mathbf{r}_c\| > 1.35 R_o$ 및 $\hat{\mathbf{n}}_c\cdot\hat{\mathbf{e}}_L < 0$)에서는 접선 진입점으로 $L_1$ 진입하며, 그 외에는

$$
a_{\mathrm{lat},c}^{\mathrm{loiter}} = \mathrm{sat}_{\pm a_{\max}}\!\left[c\!\left(\frac{V_h^2}{R_o} + \frac{\sqrt{2}\,V_h^2}{R_o}\sin\eta\right)\right]
$$

- **순수 비례항법(PN) 및 진비례항법(PNG):** 시선각속도 $\dot\lambda = (\Delta n\,v_{r,E} - \Delta e\,v_{r,N})/R^2$, 접근속도 $V_c = \max(-(\Delta n\,v_{r,N} + \Delta e\,v_{r,E})/R,\ 0.5V_h)$, 곡률 앞먹임 $\kappa$에 대해

$$
a_{\mathrm{lat},c}^{\mathrm{PN}} = \mathrm{sat}_{\pm a_{\max}}(N V_h \dot\lambda),\qquad
a_{\mathrm{lat},c}^{\mathrm{PNG}} = \mathrm{sat}_{\pm a_{\max}}(N V_c \dot\lambda + \kappa V_h^2)
$$

- **저크 제한기 ($j_{\max} = g\cdot\mathrm{rad}(30^\circ)\ \mathrm{m/s^3}$):**

$$
a_f[k] = a_f[k-1] + \mathrm{sat}_{\pm j_{\max}\Delta T}\!\left(a_{\mathrm{lat},c}[k] - a_f[k-1]\right)
$$

---

## 4. Law 1: Cascade PID 비행제어법칙 (`CascadePidController`)

```mermaid
flowchart LR
    subgraph LON["종축 4단 캐스케이드 & 속도 채널"]
        H["h_c - h"] --> PIH["고도 PI<br/>(AW, sat ±γ_max)"]
        PIH -->|γ_c| PIG["경로각 PI<br/>(+θ_trim, AW, sat ±θ_max)"]
        PIG -->|θ_c| PITH["피치각 PI<br/>(AW, sat q_lim_dyn)"]
        PITH -->|q_c| PQ["피치각속도 P<br/>(-K_q + δe_trim)"]
        PQ -->|δe_c| ACTE["구동기 1/(1+s/ωa)"]
        V["Va_c - Va"] --> PIV["속도 PI<br/>(+δt_trim, AW, sat 0..1)"]
        PIV -->|δt_c| ACTT["엔진 1/(1+τe·s)"]
    end
    subgraph LAT["횡·방향축"]
        L1["L1 유도 + 저크 제한"] -->|a_f| YZ["비력 NED→FRD<br/>YZ 투영·내적 → φ̃"]
        YZ -->|φ̃| PIPHI["롤각 PI<br/>(AW, sat p_lim_dyn)"]
        PIPHI -->|p_c| PP["롤각속도 P<br/>(+K_p + δa_trim)"]
        PP -->|δa_c| ACTA["구동기 1/(1+s/ωa)"]
        R["요각속도 r"] --> WO["Wash-out HPF<br/>τ_wo·s/(τ_wo·s+1)"]
        WO --> KR["k_r + δr_trim"]
        KR -->|δr_c| ACTR["구동기 1/(1+s/ωa)"]
    end
```

### 4.1 종축 4단 캐스케이드 및 구동기 포화 역투영

모든 PI 블록은 내부에 `Trim`·출력 포화(`sat`)·Anti-Windup(AW)을 일체로 내장한다:

$$
\begin{aligned}
\gamma_c &= \mathrm{PI}_{\mathrm{AW}}\!\left(h_c - h;\ \mathrm{Trim}=0,\ \mathrm{sat}_{\pm\gamma_{\max}}\right) \\
\theta_c &= \mathrm{PI}_{\mathrm{AW}}\!\left(\gamma_c - \gamma;\ \mathrm{Trim}=\theta_{\mathrm{trim}},\ \mathrm{sat}_{\pm\theta_{\max}}\right) \\
q_c &= \mathrm{PI}_{\mathrm{AW}}\!\left(\theta_c - \theta;\ \mathrm{Trim}=0,\ \mathrm{sat}_{[q_{\min},\,q_{\max}^{\mathrm{dyn}}]}\right) \\
\delta_{e,c} &= \mathrm{sat}_{\pm\delta_{e,\lim}}\!\left(\delta_{e,\mathrm{trim}} - K_q(q_c - q)\right) \\
\delta_{t,c} &= \mathrm{PI}_{\mathrm{AW}}\!\left(V_{a,c} - V_a;\ \mathrm{Trim}=\delta_{t,\mathrm{trim}},\ \mathrm{sat}_{[0,1]}\right)
\end{aligned}
$$

최내부 $q(\mathrm{P})$ 루프는 적분기가 없으므로, 엘리베이터 포화 시 허용 각속도 한계 $q_{\lim} = q + (\delta_{e,\mathrm{trim}} \pm \delta_{e,\lim})/K_q$를 $\theta(\mathrm{PI})$의 내부 포화·AW 한계에 역투영한다.

### 4.2 횡축: 명령 비가속도 동체 $YZ$ 평면 투영 $\to$ $\tilde\phi$ 3단계 기하 변환

고정익 양력이 동체 $-\hat{\mathbf{z}}_b$ 축 방향으로 발생한다는 가정 아래, 수평 선회뿐 아니라 3차원 고기동에서도 일관된 롤 정렬 오차 $\tilde\phi$를 구한다:

1. **가속도 $\to$ 비가속도(비력) 변환 (NED $\to$ FRD):**

$$
\mathbf{f}_c^n = \mathbf{a}_c^n - \mathbf{g}^n = a_f\hat{\mathbf{n}}_R - g\hat{\mathbf{e}}_D,\qquad
\mathbf{f}_c^b = \mathbf{R}_{b/n}\,\mathbf{f}_c^n = [f_{c,x}^b,\ f_{c,y}^b,\ f_{c,z}^b]^\top
$$

2. **동체 $YZ$ 평면 투영 및 단위벡터 추출:**

$$
\mathbf{f}_{c,yz}^b = [0,\ f_{c,y}^b,\ f_{c,z}^b]^\top,\qquad
n_{yz} = \sqrt{(f_{c,y}^b)^2 + (f_{c,z}^b)^2},\qquad
\hat{\mathbf{u}}_{yz}^b = \frac{\mathbf{f}_{c,yz}^b}{n_{yz}}
$$

3. **양력축 $-\hat{\mathbf{z}}_b$ 와의 코사인 내적 및 양극 접기:**

$$
c = \mathrm{sat}_{[-1,1]}\!\left(\frac{-f_{c,z}^b}{n_{yz}}\right),\qquad
s_g = \mathrm{sgn}(f_{c,y}^b),\qquad
\tilde\phi_0 =
\begin{cases}
  s_g\arccos(c), & c \ge 0 \\
  s_g\arccos(c) - s_g\pi, & c < 0
\end{cases}
$$

$$
\tilde\phi_{\mathrm{raw}} = \tilde\phi_0 \cdot \min\!\left(1,\ \frac{n_{yz}}{0.2g}\right),\qquad
\tilde\phi = \mathrm{sat}_{[-\phi_{\max}-\phi,\ \phi_{\max}-\phi]}(\tilde\phi_{\mathrm{raw}})
$$

이후 롤각 PI(에일러론 포화 $p_{\lim} = p + (\pm\delta_{a,\lim}-\delta_{a,\mathrm{trim}})/K_p$ 역투영) $\to$ 롤각속도 P $\to$ $\delta_{a,c}$로 인가한다.

### 4.3 방향축: Wash-Out 요 댐퍼

정상 선회 요 각속도를 차단하고 더치롤 진동만 감쇠한다:

$$
G_{\mathrm{wo}}(s) = \frac{r_{\mathrm{hp}}(s)}{r(s)} = \frac{\tau_{\mathrm{wo}} s}{\tau_{\mathrm{wo}} s + 1},\qquad
\delta_{r,c} = \mathrm{sat}_{\pm\delta_{r,\lim}}\!\left(\delta_{r,\mathrm{trim}} + k_r\, r_{\mathrm{hp}}\right)
$$

---

## 5. Law 2: Three-Loop Topology 가속도 제어법칙 (`ThreeLoopController`)

```mermaid
flowchart LR
    GUID["횡유도 선택기<br/>(L1 / PN / PNG + 저크 제한)"] -->|a_lat| ALLOC["NED→동체축 할당기<br/>(BTT bank / STT flat)"]
    HPID["고도 PID (D on ḣ)<br/>(AW, sat ±0.3g)"] -->|a_up,c| ALLOC
    ALLOC -->|a_n,c| TL_P["종 Three-Loop<br/>K_DC → K_A → K_ω/s(AW,BT) → K_q"]
    ALLOC -->|a_y,c| TL_Y["요 Three-Loop<br/>K_DC → K_A → K_ω/s(AW,BT) → K_r"]
    ALLOC -->|φ_c| RPID["롤 PID (D on p)<br/>(+δa_trim, AW, BT)"]
    TL_P -->|"-1 · sat → δe_c"| PLANT["6-DoF 구동기·기체<br/>(a^b = R_b/n · a^n, p, q, r)"]
    TL_Y -->|"-1 · sat → δr_c"| PLANT
    RPID -->|δa_c| PLANT
    V2["Va_c - Va"] --> VPI["속도 PI (+δt_trim, AW)"] -->|δt_c| PLANT
```

### 5.1 항법 가속도 직접 좌표변환 및 동체축 할당 (BTT / STT)

속도 차분($\Delta\mathbf{v}^n/\Delta t$)의 잡음·스파이크를 피하기 위해 동역학·항법의 항법 가속도 $\mathbf{a}^n$을 동체축으로 직접 변환해 피드백한다:

$$
\mathbf{a}^b = \mathbf{R}_{b/n}\,\mathbf{a}^n,\qquad a_n = -a_z^b,\qquad a_y = +a_y^b
$$

고도 PID($a_{\mathrm{up},c} \in [-0.3g, +0.3g]$, D on $\dot h$)와 외부 유도 명령 $a_{\mathrm{lat}}$을 동체축에 할당한다:

$$
\mathbf{a}_c^n = a_{\mathrm{lat}}\hat{\mathbf{n}}_R - a_{\mathrm{up},c}\hat{\mathbf{e}}_D,\qquad
\mathbf{f}_c^n = \mathbf{a}_c^n - g\hat{\mathbf{e}}_D,\qquad
\mathbf{a}_c^b = \mathbf{R}_{b/n}\mathbf{a}_c^n,\qquad
\mathbf{f}_c^b = \mathbf{R}_{b/n}\mathbf{f}_c^n,\qquad
a_{n,c} = -a_{c,z}^b
$$

$$
\begin{aligned}
\text{BTT (\texttt{bank}):}\quad &\phi_c = \mathrm{sat}_{\pm\phi_{\max}}(\operatorname{atan2}(a_{\mathrm{lat}}, g)),\quad a_{y,c} = a_{c,y}^b - f_{c,y}^b = g_y^b\ (\Longleftrightarrow f_y^b = 0) \\
\text{STT (\texttt{flat}):}\quad &\phi_c = 0,\quad a_{y,c} = \mathrm{sat}_{\pm a_{\mathrm{flat}}}(a_{c,y}^b)
\end{aligned}
$$

### 5.2 Three-Loop Topology 수식 및 $K_{\mathrm{DC}}$ 유도

바깥 가속도 루프($K_A$), 중간 합성 안정 적분기($K_\omega/s$), 안쪽 각속도 루프($K_r \in \{K_q, K_r\}$)로 구성되며 포화·AW·BT가 블록 내부에 포함된다:

$$
\begin{aligned}
e_a &= K_{\mathrm{DC}}\,a_c - a,\qquad u_{\mathrm{acc}} = K_A\,e_a,\qquad K_{\mathrm{DC}} = 1 + \frac{1}{V_{a,\mathrm{ref}}\,K_A} \\
\dot I &= K_\omega(u_{\mathrm{acc}} - \omega),\qquad u_{\mathrm{rate}} = K_r(I - \omega),\qquad u_{\mathrm{sat}} = \mathrm{sat}_{\pm u_{\lim}}(u_{\mathrm{rate}}) \\
\delta_{e,c} &= -u_{\mathrm{sat},p}\ (a=a_n,\ \omega=q),\qquad \delta_{r,c} = -u_{\mathrm{sat},y}\ (a=a_y,\ \omega=r)
\end{aligned}
$$

정상상태($\dot I = 0$)에서 $u_{\mathrm{acc}} = \omega_{\mathrm{ss}} \approx a_{\mathrm{ss}}/V_a$이므로 $a_{\mathrm{ss}} = a_c$를 만족하는 단위 정상상태 이득 $K_{\mathrm{DC}} = 1 + 1/(V_{a,\mathrm{ref}} K_A)$가 유도된다($V_{a,\mathrm{ref}} = \max(V_a, 15.0\ \mathrm{m/s})$).

---

## 6. 제어기 내부 Anti-Windup 및 Bumpless Transfer

- **PI/PID 제어기 내부 (`pid_update`):** 미분항 $D = -K_d\dot y$의 고주파 과도가 적분기 클램핑을 오염시키지 않도록 $D$항을 제외한 $v = K_p e + I + \mathrm{Trim}$에 대해 내부 포화 $u_{\mathrm{sat}} = \mathrm{sat}_{[u_{\min},u_{\max}]}(v)$를 판정한다:

$$
I[k] \leftarrow
\begin{cases}
  u_{\mathrm{sat}} - K_p e[k] - \mathrm{Trim}, & T_t = 0\ (\text{동적 클램핑}) \\
  I[k] + \left(1 - e^{-\Delta T/T_t}\right)(u_{\mathrm{sat}} - v[k]), & T_t > 0\ (\text{이산 지수 역계산})
\end{cases}
,\qquad
I_{\mathrm{BT}} \leftarrow u_{\mathrm{prev}} - (K_p e[k] + \mathrm{Trim})
$$

- **Three-Loop 제어기 내부 (`autopilot_update`):** 내부 포화 출력 $u_{\mathrm{sat}}$으로부터 대응 적분기 한계 $I_{\lim} = u_{\mathrm{sat}}/K_r + \omega$를 산출해 보정한다:

$$
I[k] \leftarrow
\begin{cases}
  I_{\lim}, & T_t = 0 \\
  I[k] + \left(1 - e^{-\Delta T/T_t}\right)(I_{\lim} - I[k]), & T_t > 0
\end{cases}
,\qquad
I_{\mathrm{BT}} \leftarrow \frac{u_{\mathrm{prev}}}{K_r} + \omega[k]
$$

Law 2 $\to$ Law 1 전환 시 종축 외루프 연속성을 확보하기 위해 현재 상향/법선 가속도 명령으로부터 $\Delta\gamma_{\mathrm{seed}} = a_{\mathrm{up},c}/(V_a\omega_{c,\gamma})$, $\Delta\theta_{\mathrm{seed}} = (a_{n,c}-a_n)/Z_\alpha$를 고도·경로각 PI의 `u_prev`에 시드로 주입한다.

---

## 7. 고도-속력 비행영역, 방식 B 게인 스케줄링 및 41점 검증

### 7.1 ISA 대기 기반 비행영역 및 41개 격자 지점

ISA 밀도 $\rho(h) = 1.225(1 - 2.25577\times 10^{-5}h)^{4.25588}\ \mathrm{kg/m^3}$와 Aerosonde 비선형 트림으로부터 운용 비행영역을 정의하였다(상세 그림: [gnc/fig4_flight_envelope.tex](../gnc/fig4_flight_envelope.tex)):

- **실속 경계 ($\alpha_{\mathrm{trim}} = 12^\circ$):** $15.47\ \mathrm{m/s}$ (@$0\ \mathrm{m}$) $\to$ $17.95\ \mathrm{m/s}$ (@$3000\ \mathrm{m}$) $\implies$ 최저 운용속도 $1.18\,V_{\mathrm{stall}}(h) = 18.25\text{--}21.19\ \mathrm{m/s}$
- **최대 연속 추력 경계 ($\delta_{t,\mathrm{trim}} = 0.90$):** $33.47\text{--}33.56\ \mathrm{m/s}$ (절대 한계 $\delta_t=0.98$: $36.5\ \mathrm{m/s}$)
- **운용 범위 및 검증 격자:** $h \in [0, 3000]\ \mathrm{m}$, 동압 $\bar q = \tfrac{1}{2}\rho(h)V_a^2 \in [210, 627]\ \mathrm{Pa}$ ($\approx 3.0\times$ 변동). 5개 고도($0, 750, 1500, 2250, 3000\ \mathrm{m}$) $\times$ 5개 속도의 **25개 설계 지점(DP01–DP25)** 과 격자 셀 중앙 4개 고도($375, 1125, 1875, 2625\ \mathrm{m}$) $\times$ 4개 속도의 **16개 중간 검증 지점(MP01–MP16)** 총 **41개 지점**에서 6-DoF 중앙차분 선형화 및 구동기·엔진 지연을 결합해 개루프 주파수 응답을 평가하였다.

### 7.2 방식 B 물리변수 게인 스케줄링 7-knot 테이블

- **공력 루프 ($\bar q$ 1D 7-knot 선형 보간):** 25개 설계 지점 이득을 7개 동압 매듭 $\bar q \in \{210, 250, 300, 360, 430, 520, 627\}\ \mathrm{Pa}$에 평활 적합하고 `np.interp`(양단 클램핑)로 보간한다([gnc/fig7_gain_schedule.tex](../gnc/fig7_gain_schedule.tex)).
- **운동학 루프 ($1/V_a$ 해석식):**
  - Law 1 고도 PI: $K_{p,h}(V_a) = 0.668914/V_{a,\mathrm{ref}}$, $K_{i,h}(V_a) = 0.051848/V_{a,\mathrm{ref}}$ ($V_{a,\mathrm{ref}} = \max(V_a, 15.0\ \mathrm{m/s})$)
  - Law 1 롤 내루프 $K_p$: `roll_pip_gains` ($\zeta=0.65, \omega_a=25\ \mathrm{rad/s}$) 해석식
  - Law 2 정상상태 단위 이득: $K_{\mathrm{DC},p} = 1 + 1/(V_{a,\mathrm{ref}} K_{A,p})$, $K_{\mathrm{DC},y} = 1 + 1/(V_{a,\mathrm{ref}} K_{A,y})$
- **스케줄링 변수 LPF:** 난류·센서 잡음의 게인 지터 차단을 위해 $(\bar q, V_a)$에 1차 지수 저역통과 필터($\tau_{\mathrm{sched}} = 0.3\ \mathrm{s}$, $\alpha_{\mathrm{lp}} = 1 - e^{-\Delta T/\tau_{\mathrm{sched}}}$)를 적용한다.

| 법칙 | 이득 파라미터 | $\bar q=210$ | $\bar q=250$ | $\bar q=300$ | $\bar q=360$ | $\bar q=430$ | $\bar q=520$ | $\bar q=627$ |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Law 1** | $K_q$ / $K_{p,\theta}$ / $K_{i,\theta}$ | 0.2829 / 10.78 / 13.20 | 0.2659 / 11.52 / 14.11 | 0.2178 / 13.46 / 16.49 | 0.1676 / 15.24 / 18.67 | 0.1601 / 15.17 / 18.58 | 0.1600 / 14.69 / 18.00 | 0.1600 / 14.05 / 17.21 |
| **Law 1** | $K_{p,\gamma}$ / $K_{i,\gamma}$ | 0.7947 / 0.4589 | 0.7915 / 0.4571 | 0.7872 / 0.4546 | 0.7825 / 0.4519 | 0.7784 / 0.4495 | 0.7746 / 0.4474 | 0.7712 / 0.4453 |
| **Law 1** | $K_{p,V}$ / $K_{i,V}$ | 0.0956 / 0.0129 | 0.0903 / 0.0122 | 0.0824 / 0.0111 | 0.0746 / 0.0101 | 0.0684 / 0.0092 | 0.0625 / 0.0084 | 0.0560 / 0.0076 |
| **Law 1** | $K_{\tilde\phi}$ / $K_{i,\tilde\phi}$ / $k_{r,\mathrm{wo}}$ | 8.945 / 9.393 / 0.15 | 8.793 / 9.233 / 0.15 | 8.502 / 8.927 / 0.15 | 8.092 / 8.497 / 0.15 | 7.788 / 8.178 / 0.15 | 7.565 / 7.943 / 0.15 | 7.365 / 7.733 / 0.15 |
| **Law 2** | 종 $K_q$ / $K_{\omega,p}$ / $K_{A,p}$ | 0.2883 / 5.0 / 0.1709 | 0.2716 / 5.0 / 0.1623 | 0.2519 / 5.0 / 0.1478 | 0.2407 / 5.0 / 0.1291 | 0.2378 / 5.0 / 0.1121 | 0.2409 / 5.0 / 0.0968 | 0.2483 / 5.0 / 0.0833 |
| **Law 2** | 요 $K_r$ / $K_{\omega,y}$ / $K_{A,y}$ | 0.2500 / 2.03 / 0.3579 | 0.2500 / 2.12 / 0.3494 | 0.2497 / 2.40 / 0.3197 | 0.2430 / 2.95 / 0.2600 | 0.2069 / 3.72 / 0.2125 | 0.1648 / 4.71 / 0.1765 | 0.1598 / 5.00 / 0.1494 |
| **Law 2** | 롤 $K_{p,\phi}$ / $K_{i,\phi}$ / $K_{d,\phi}$ | 2.142 / 2.249 / 0.1285 | 1.970 / 2.068 / 0.1196 | 1.710 / 1.796 / 0.1071 | 1.432 / 1.503 / 0.0948 | 1.230 / 1.292 / 0.0854 | 1.095 / 1.150 / 0.0789 | 1.013 / 1.064 / 0.0757 |
| **Law 2** | 고도 $K_{p,h}$ / $K_{i,h}$ / $K_{d,h}$ | 0.4535 / 0.0305 / 0.80 | 0.4499 / 0.0302 / 0.80 | 0.4448 / 0.0299 / 0.80 | 0.4398 / 0.0296 / 0.80 | 0.4361 / 0.0293 / 0.80 | 0.4337 / 0.0291 / 0.80 | 0.4323 / 0.0290 / 0.80 |

### 7.3 41개 지점 (25 설계 + 16 중간) 전 루프 최소 안정여유

MIL-F-9490D / MIL-STD-1797 기준($\mathrm{PM} \ge 45^\circ$, $\mathrm{GM} \ge 6\ \mathrm{dB}$, $\zeta_{\mathrm{DR,cl}} \ge 0.50$)을 41개 전 지점에 적용한 결과 **41/41 PASS**를 달성하였다(Bode 선도 원본: [gnc/fig5_bode_law1.tex](../gnc/fig5_bode_law1.tex), [gnc/fig6_bode_law2.tex](../gnc/fig6_bode_law2.tex)).

| 법칙 | 평가 루프 | $\omega_c$ 범위 [rad/s] | 최소 PM | 최악 지점 | 최소 GM | 최악 지점 | 판정 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Law 1** | 피치각 $L_\theta$ | 3.46–3.98 | 80.59° | DP05 | 11.40 dB | DP23 | PASS |
| **Law 1** | 엘리베이터 구동기 $L_{\mathrm{act},\theta}$ | 9.49–13.29 | 58.18° | DP22 | $\infty$ | — | PASS |
| **Law 1** | 비행경로각 $L_\gamma$ | 0.71–1.06 | 125.80° | DP24 | 14.17 dB | DP02 | PASS |
| **Law 1** | 고도 외루프 $L_h$ ($1/V_a$) | 0.39–0.43 | 55.46° | DP05 | 23.35 dB | DP21 | PASS |
| **Law 1** | 대기속도 $L_V$ | 0.41–0.49 | 94.42° | DP24 | $\infty$ | — | PASS |
| **Law 1** | 롤각 $L_\phi$ | 3.49–5.86 | 67.18° | DP25 | 16.68 dB | DP21 | PASS |
| **Law 2** | 종 가속도 $L_{a_n}$ | 2.80–3.17 | 80.68° | DP22 | 9.06 dB | DP21 | PASS |
| **Law 2** | 종 구동기 $L_{\mathrm{act},p}$ | 6.03–7.19 | 77.17° | DP21 | $\infty$ | — | PASS |
| **Law 2** | 요 가속도 $L_{a_y}$ (롤 안정화) | 1.21–2.13 | 74.23° | DP23 | **8.05 dB** | MP14 | PASS |
| **Law 2** | 요 구동기 $L_{\mathrm{act},y}$ | 3.76–7.43 | 73.35° | DP21 | $\infty$ | — | PASS |
| **Law 2** | 롤 PID $L_{\phi,\mathrm{PID}}$ | 3.42–7.03 | 64.16° | DP21 | 15.02 dB | DP21 | PASS |
| **Law 2** | 고도 PID $L_{h,\mathrm{PID}}$ | 0.47–0.48 | **49.34°** | DP05 | 14.71 dB | DP21 | PASS |
| **공통** | 더치롤 감쇠비 $\zeta_{\mathrm{DR}}$ (OL$\to$CL) | — | OL 0.198–0.276 $\to$ CL **0.521**–0.939 | DP21 | — | — | PASS |

### 7.4 $4\times 4$ 중간 검증 지점 (MP01–MP16) 상세 결과

설계에 직접 쓰이지 않은 16개 격자 정중앙 검증 지점에서도 전 지점 PASS(최소 $\mathrm{PM} = 49.37^\circ$ @MP04, 최소 $\mathrm{GM} = 8.05\ \mathrm{dB}$ @MP14, 최소 $\zeta_{\mathrm{DR,cl}} = 0.574$ @MP13)를 확인하였다.

| 지점 | $h$ [m] | $V_a$ [m/s] | $\bar q$ [Pa] | L1 $\theta$ (PM/GM) | L1 $h$ ($\omega_c$/PM) | L1 $\tilde\phi$ (PM/GM) | L2 $a_n$ (PM/GM) | L2 $a_y$ (PM/GM) | L2 $\phi$ (PM/GM) | L2 $h$ (PM) | DR $\zeta$ (OL$\to$CL) | 최소 PM | 최소 GM | 판정 |
| :--- | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | :---: |
| **MP01** | 375 | 20.49 | 248.0 | 82.6° / 12.8 dB | 0.40 / 57.4° | 73.2° / 17.9 dB | 83.0° / 10.0 dB | 82.2° / 8.55 dB | 72.3° / 16.5 dB | 49.9° | 0.26 $\to$ 0.62 | 49.86° | 8.55 dB | PASS |
| **MP02** | 375 | 23.78 | 334.1 | 83.9° / 12.1 dB | 0.42 / 56.3° | 68.9° / 19.1 dB | 85.5° / 11.0 dB | 74.6° / 8.46 dB | 67.6° / 17.8 dB | 49.6° | 0.25 $\to$ 0.78 | 49.61° | 8.46 dB | PASS |
| **MP03** | 375 | 27.07 | 432.9 | 82.7° / 12.5 dB | 0.42 / 55.7° | 67.6° / 20.2 dB | 89.1° / 12.2 dB | 77.5° / 9.05 dB | 65.4° / 19.2 dB | 49.5° | 0.24 $\to$ 0.90 | 49.45° | 9.05 dB | PASS |
| **MP04** | 375 | 30.36 | 544.5 | 81.8° / 12.8 dB | 0.43 / 55.5° | 67.5° / 21.0 dB | 91.2° / 13.2 dB | 81.1° / 9.57 dB | 65.4° / 19.9 dB | 49.4° | 0.23 $\to$ 0.92 | 49.37° | 9.57 dB | PASS |
| **MP05** | 1125 | 21.11 | 244.7 | 83.7° / 12.6 dB | 0.40 / 57.4° | 73.4° / 17.6 dB | 82.3° / 9.76 dB | 82.5° / 8.46 dB | 70.1° / 16.2 dB | 49.8° | 0.25 $\to$ 0.60 | 49.83° | 8.46 dB | PASS |
| **MP06** | 1125 | 24.22 | 322.1 | 85.1° / 11.9 dB | 0.42 / 56.4° | 69.2° / 18.7 dB | 84.2° / 10.6 dB | 74.6° / 8.29 dB | 68.8° / 17.3 dB | 49.6° | 0.24 $\to$ 0.75 | 49.61° | 8.29 dB | PASS |
| **MP07** | 1125 | 27.33 | 410.1 | 84.0° / 12.2 dB | 0.42 / 55.8° | 67.7° / 19.8 dB | 87.4° / 11.7 dB | 76.2° / 8.76 dB | 66.1° / 18.5 dB | 49.5° | 0.23 $\to$ 0.90 | 49.47° | 8.76 dB | PASS |
| **MP08** | 1125 | 30.44 | 508.7 | 83.1° / 12.4 dB | 0.43 / 55.5° | 67.4° / 20.6 dB | 89.6° / 12.7 dB | 80.2° / 9.15 dB | 65.6° / 19.3 dB | 49.4° | 0.22 $\to$ 0.90 | 49.39° | 9.15 dB | PASS |
| **MP09** | 1875 | 21.76 | 241.3 | 84.7° / 12.5 dB | 0.41 / 57.4° | 73.8° / 17.4 dB | 81.6° / 9.52 dB | 82.8° / 8.37 dB | 68.1° / 15.8 dB | 49.8° | 0.24 $\to$ 0.59 | 49.79° | 8.37 dB | PASS |
| **MP10** | 1875 | 24.69 | 310.7 | 86.3° / 11.7 dB | 0.42 / 56.4° | 69.5° / 18.4 dB | 83.1° / 10.2 dB | 74.8° / 8.15 dB | 70.2° / 16.7 dB | 49.6° | 0.23 $\to$ 0.71 | 49.60° | 8.15 dB | PASS |
| **MP11** | 1875 | 27.61 | 388.5 | 85.4° / 11.9 dB | 0.42 / 55.8° | 67.7° / 19.4 dB | 85.8° / 11.3 dB | 75.1° / 8.53 dB | 66.9° / 17.9 dB | 49.5° | 0.22 $\to$ 0.88 | 49.47° | 8.53 dB | PASS |
| **MP12** | 1875 | 30.54 | 475.3 | 84.4° / 12.1 dB | 0.43 / 55.6° | 67.3° / 20.2 dB | 87.9° / 12.2 dB | 78.5° / 8.86 dB | 66.0° / 18.7 dB | 49.4° | 0.21 $\to$ 0.89 | 49.40° | 8.86 dB | PASS |
| **MP13** | 2625 | 22.46 | 238.3 | 85.8° / 12.3 dB | 0.41 / 57.4° | 74.1° / 17.2 dB | 80.9° / 9.28 dB | 83.1° / 8.28 dB | 66.3° / 15.4 dB | 49.7° | 0.23 $\to$ 0.57 | 49.74° | 8.28 dB | PASS |
| **MP14** | 2625 | 25.19 | 299.7 | 87.4° / 11.6 dB | 0.42 / 56.5° | 69.9° / 18.0 dB | 82.0° / 9.88 dB | 75.1° / 8.05 dB | 70.9° / 16.2 dB | 49.6° | 0.22 $\to$ 0.68 | 49.58° | 8.05 dB | PASS |
| **MP15** | 2625 | 27.91 | 368.0 | 86.8° / 11.6 dB | 0.42 / 55.9° | 67.9° / 19.0 dB | 84.5° / 10.8 dB | 74.6° / 8.39 dB | 67.8° / 17.3 dB | 49.5° | 0.21 $\to$ 0.83 | 49.47° | 8.39 dB | PASS |
| **MP16** | 2625 | 30.64 | 443.5 | 85.8° / 11.8 dB | 0.43 / 55.6° | 67.3° / 19.8 dB | 86.5° / 11.7 dB | 77.5° / 8.70 dB | 66.4° / 18.1 dB | 49.4° | 0.21 $\to$ 0.88 | 49.40° | 8.70 dB | PASS |

---

## 8. 구현 연계 및 관련 문서

- **코드·시험:** [dof6_control.py](../../agent/src/swarm_agent/dof6_control.py) (`_QBAR_KNOTS`, `_LAW1_QBAR_TABLE`, `_LAW2_QBAR_TABLE`, `schedule_law1_gains`, `schedule_law2_gains`, `sched_tau_s=0.3`), [dof6_fa.py](../../agent/src/swarm_agent/dof6_fa.py), [test_agent_dof6.py](../../agent/tests/test_agent_dof6.py) (11/11 PASS).
- **관련 문서:** [FA 플러그인 작성](../20_manuals/41_dev/05_fa_plugin.md), [동역학 모델 추가](../20_manuals/41_dev/06_dynamics.md), [계약 명세](../00_core/10_contracts.md), [결정 등록부](../00_core/02_registry.md).
- **항법 가속도 직접 좌표변환(WP0 계약 연계):** [entity.proto](../../proto/swarm/v1/entity.proto)의 `KinematicState`에 `acceleration_ned_mps2`를 포함해 `Dof6Model`이 산출한 항법 가속도 $\mathbf{a}^n$을 직접 전달하면, `dof6_fa.py`의 속도 차분 추정을 제거하고 $\mathbf{a}^b = \mathbf{R}_{b/n}\mathbf{a}^n$을 잡음·스파이크 없이 피드백할 수 있다.

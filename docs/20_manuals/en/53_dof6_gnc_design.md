# Aerosonde 6-DoF Guidance and Control Law Design & Flight-Envelope Verification (`DEC-126`)

> Source: [docs/10_architecture/53_dof6_gnc_design.md](../../10_architecture/53_dof6_gnc_design.md) (contract 0.27.0).

## 1. Overview and Key Decisions

This document summarizes the design decisions and rationale for outer-loop guidance, flight control, saturation/transfer handling, and full-envelope gain scheduling of the SwarmFlSim 6-DoF fixed-wing model (`dof6`, Aerosonde).

| Item | Decision | Rationale | Implementation & Verification |
| :--- | :--- | :--- | :--- |
| Flight control laws | Dual laws: **Law 1** (`dof6_pid`, Cascade PID) + **Law 2** (`dof6_3loop`, Three-Loop Topology) | Enables comparison and runtime switching between a low-cost fixed-wing attitude cascade and a high-maneuverability acceleration three-loop architecture on the same 6-DoF plant | [dof6_control.py](../../../agent/src/swarm_agent/dof6_control.py), [dof6_fa.py](../../../agent/src/swarm_agent/dof6_fa.py) |
| Outer-loop guidance | $L_1$ (point/path/loiter) + PN + PNG + jerk limiter | Law 1 uses $L_1$; Law 2 supports selectable $L_1$/PN/PNG and BTT (`bank`) / STT (`flat`) allocation | [dof6_control.py](../../../agent/src/swarm_agent/dof6_control.py) |
| Anti-Windup / Bumpless | **`Trim`, saturation (`sat`), AW, and BT built directly inside** PI/PID and Three-Loop blocks | Controllers directly observe actual control-authority saturation including trim, preventing integrator windup and restoring states cleanly on law transitions | `TC-AGT-180`, `TC-AGT-181` ([test_agent_dof6.py](../../../agent/tests/test_agent_dof6.py)) |
| Gain scheduling | **Method B physical-variable scheduling** ($\bar q$ 1D 7-knot linear interpolation + $1/V_a$ analytic formula + scheduling-variable LPF $\tau=0.3\ \mathrm{s}$) | Aerodynamic moments scale directly with $\bar q$ and altitude kinematics with $V_a$, giving far fewer parameters and better interpolation/extrapolation stability than a 2D table | `TC-AGT-182` ([test_agent_dof6.py](../../../agent/tests/test_agent_dof6.py)) |
| Frequency-domain verification | $5\times 5$ design grid (25 points) + $4\times 4$ intermediate verification grid (16 points) = **41 points, all loops PASS** | Verifies MIL-F-9490D / MIL-STD-1797 criteria ($\mathrm{PM} \ge 45^\circ$, $\mathrm{GM} \ge 6\ \mathrm{dB}$, $\zeta_{\mathrm{DR,cl}} \ge 0.50$) including unseen intermediate points | [gnc/dof6_gnc_spec.tex](../../gnc/dof6_gnc_spec.tex) |

### Publication-Grade LaTeX / TikZ / PGFPlots Sources

The complete mathematical specification and publication-grade LaTeX sources for detailed block diagrams, Bode plots, and scheduling curves are stored in [docs/gnc/](../../gnc/README.md) (see [gnc/README.md](../../gnc/README.md) for PDF/PNG build instructions).

| File | Contents |
| :--- | :--- |
| [gnc/dof6_gnc_spec.tex](../../gnc/dof6_gnc_spec.tex) | Complete AIAA/IEEE-style specification manuscript |
| [gnc/fig1_law1_cascade_pid.tex](../../gnc/fig1_law1_cascade_pid.tex) | Fig 1. Law 1 (Cascade PID) 4-channel block diagram (TikZ) |
| [gnc/fig2_law2_three_loop.tex](../../gnc/fig2_law2_three_loop.tex) | Fig 2. Law 2 (Three-Loop Topology) full block diagram (TikZ) |
| [gnc/fig3_antiwindup_bumpless.tex](../../gnc/fig3_antiwindup_bumpless.tex) | Fig 3. Internal AW & BT structure of PID and Three-Loop blocks (TikZ) |
| [gnc/fig4_flight_envelope.tex](../../gnc/fig4_flight_envelope.tex) | Fig 4. ISA-based flight envelope and 41-point (25 design + 16 intermediate) distribution (PGFPlots) |
| [gnc/fig5_bode_law1.tex](../../gnc/fig5_bode_law1.tex) | Fig 5. Law 1 Method B open-loop Bode plots (PGFPlots) |
| [gnc/fig6_bode_law2.tex](../../gnc/fig6_bode_law2.tex) | Fig 6. Law 2 Method B open-loop Bode plots (PGFPlots) |
| [gnc/fig7_gain_schedule.tex](../../gnc/fig7_gain_schedule.tex) | Fig 7. Method B physical-variable ($\bar q$ 1D + $1/V_a$) fitted curves (PGFPlots) |

---

## 2. Coordinate Frames, 6-DoF Airframe and Actuator Model

The inertial frame is **NED** (North-East-Down, superscript $n$) and the body frame is **FRD** (Forward-Right-Down, superscript $b$). From the unit quaternion $\mathbf{q} = [e_0, e_1, e_2, e_3]^\top$, the rotation matrix $\mathbf{R}_{n/b} \in SO(3)$, inverse $\mathbf{R}_{b/n} = \mathbf{R}_{n/b}^\top$, and ZYX Euler angles $(\phi, \theta, \psi)$ are defined.

- Horizontal speed $V_h = \sqrt{v_N^2 + v_E^2}$, total airspeed $V_a = \sqrt{v_N^2 + v_E^2 + v_D^2}$, altitude $h = -p_D$, climb rate $\dot h = -v_D$, flight-path angle $\gamma = \arcsin(-v_D / V_a)$.
- Horizontal velocity unit vector $\hat{\mathbf{e}}_V = \frac{1}{V_h}[v_N, v_E, 0]^\top$, right-normal unit vector $\hat{\mathbf{n}}_R = \hat{\mathbf{e}}_D \times \hat{\mathbf{e}}_V = \frac{1}{V_h}[-v_E, v_N, 0]^\top$.
- Control inputs $\boldsymbol{\delta}_c = [\delta_{a,c}, \delta_{e,c}, \delta_{r,c}, \delta_{t,c}]^\top$, saturation limits $\delta_{a,e,r} \in [-30^\circ, +30^\circ]$, $\delta_t \in [0, 1]$.
- First-order actuator and engine lag model ($\omega_a = 25\ \mathrm{rad/s}$, $\tau_e = 0.3\ \mathrm{s}$, identical to C++ [models.cpp](../../../dynamics/src/models.cpp)):

$$
G_{\mathrm{act}}(s) = \frac{\delta_i(s)}{\delta_{i,c}(s)} = \frac{1}{1 + s/\omega_a}\ (i\in\{a,e,r\}),\qquad
G_{\mathrm{eng}}(s) = \frac{\delta_t(s)}{\delta_{t,c}(s)} = \frac{1}{1 + \tau_e s}
$$

Aerodynamic control derivative signs for the Aerosonde (Beard & McLain Table E.2, $m=11.0\ \mathrm{kg}$, $S=0.55\ \mathrm{m}^2$, $b=2.8956\ \mathrm{m}$, $\bar c=0.18994\ \mathrm{m}$):

$$
C_{\ell_{\delta_a}} = +0.17 > 0,\qquad
C_{m_{\delta_e}} = -0.99 < 0\ (\texttt{PITCH\_SIGN}=-1),\qquad
C_{n_{\delta_r}} = -0.069 < 0\ (\texttt{YAW\_SIGN}=-1)
$$

Level straight-flight trim $(\alpha_{\mathrm{trim}}, \theta_{\mathrm{trim}}, \phi_{\mathrm{trim}}, \delta_{a,\mathrm{trim}}, \delta_{e,\mathrm{trim}}, \delta_{r,\mathrm{trim}}, \delta_{t,\mathrm{trim}})$ is solved by a $7\times 7$ Levenberg–Marquardt solver and supplied as internal trim feedforward.

---

## 3. Outer-Loop Guidance ($L_1$, PN, PNG) and Jerk Limiter

Outer-loop guidance produces a right-positive ($+$) horizontal lateral acceleration command $a_{\mathrm{lat},c}$ within the maximum lateral acceleration bound $a_{\max} = g \tan\phi_{\max}$.

- **Park–Deyst–How $L_1$ point/path guidance (`l1_point_accel`):** for relative vector $\mathbf{r} = [\Delta n, \Delta e]^\top$, $L_1 = \|\mathbf{r}\|_2$, $\eta = \angle(\mathbf{v}_h, \mathbf{r})$,

$$
a_{\mathrm{lat},c}^{L_1} =
\begin{cases}
  \mathrm{sat}_{\pm a_{\max}}\!\left(\dfrac{2V_h^2}{L_1}\sin\eta\right), & \cos\eta \ge 0 \\
  \mathrm{sgn}(\sin\eta)\,a_{\max}, & \cos\eta < 0\ (\text{max turn for aft reference point})
\end{cases}
$$

- **$L_1$ loiter guidance (`l1_loiter_accel`, direction $c \in \{+1\text{ (CW)}, -1\text{ (CCW)}\}$, radius $R_o$):** outside the circle facing opposite the orbit ($\|\mathbf{r}_c\| > 1.35 R_o$ and $\hat{\mathbf{n}}_c\cdot\hat{\mathbf{e}}_L < 0$), $L_1$ guides to the tangent entry point; otherwise,

$$
a_{\mathrm{lat},c}^{\mathrm{loiter}} = \mathrm{sat}_{\pm a_{\max}}\!\left[c\!\left(\frac{V_h^2}{R_o} + \frac{\sqrt{2}\,V_h^2}{R_o}\sin\eta\right)\right]
$$

- **Pure Proportional Navigation (PN) and True Proportional Navigation with curvature (PNG):** for LOS rate $\dot\lambda = (\Delta n\,v_{r,E} - \Delta e\,v_{r,N})/R^2$, closing speed $V_c = \max(-(\Delta n\,v_{r,N} + \Delta e\,v_{r,E})/R,\ 0.5V_h)$, and curvature feedforward $\kappa$,

$$
a_{\mathrm{lat},c}^{\mathrm{PN}} = \mathrm{sat}_{\pm a_{\max}}(N V_h \dot\lambda),\qquad
a_{\mathrm{lat},c}^{\mathrm{PNG}} = \mathrm{sat}_{\pm a_{\max}}(N V_c \dot\lambda + \kappa V_h^2)
$$

- **Jerk limiter ($j_{\max} = g\cdot\mathrm{rad}(30^\circ)\ \mathrm{m/s^3}$):**

$$
a_f[k] = a_f[k-1] + \mathrm{sat}_{\pm j_{\max}\Delta T}\!\left(a_{\mathrm{lat},c}[k] - a_f[k-1]\right)
$$

---

## 4. Law 1: Cascade PID Flight Control Law (`CascadePidController`)

```mermaid
flowchart LR
    subgraph LON["Longitudinal 4-Stage Cascade & Airspeed Channel"]
        H["h_c - h"] --> PIH["Altitude PI<br/>(AW, sat ±γ_max)"]
        PIH -->|γ_c| PIG["Flight-Path PI<br/>(+θ_trim, AW, sat ±θ_max)"]
        PIG -->|θ_c| PITH["Pitch PI<br/>(AW, sat q_lim_dyn)"]
        PITH -->|q_c| PQ["Pitch-Rate P<br/>(-K_q + δe_trim)"]
        PQ -->|δe_c| ACTE["Actuator 1/(1+s/ωa)"]
        V["Va_c - Va"] --> PIV["Airspeed PI<br/>(+δt_trim, AW, sat 0..1)"]
        PIV -->|δt_c| ACTT["Engine 1/(1+τe·s)"]
    end
    subgraph LAT["Lateral-Directional Axes"]
        L1["L1 Guidance + Jerk Limiter"] -->|a_f| YZ["Specific Force NED→FRD<br/>YZ Projection · Dot → φ̃"]
        YZ -->|φ̃| PIPHI["Roll PI<br/>(AW, sat p_lim_dyn)"]
        PIPHI -->|p_c| PP["Roll-Rate P<br/>(+K_p + δa_trim)"]
        PP -->|δa_c| ACTA["Actuator 1/(1+s/ωa)"]
        R["Yaw Rate r"] --> WO["Wash-out HPF<br/>τ_wo·s/(τ_wo·s+1)"]
        WO --> KR["k_r + δr_trim"]
        KR -->|δr_c| ACTR["Actuator 1/(1+s/ωa)"]
    end
```

### 4.1 Longitudinal 4-Stage Cascade and Actuator Saturation Back-Projection

Every PI block internally embeds `Trim`, output saturation (`sat`), and Anti-Windup (AW):

$$
\begin{aligned}
\gamma_c &= \mathrm{PI}_{\mathrm{AW}}\!\left(h_c - h;\ \mathrm{Trim}=0,\ \mathrm{sat}_{\pm\gamma_{\max}}\right) \\
\theta_c &= \mathrm{PI}_{\mathrm{AW}}\!\left(\gamma_c - \gamma;\ \mathrm{Trim}=\theta_{\mathrm{trim}},\ \mathrm{sat}_{\pm\theta_{\max}}\right) \\
q_c &= \mathrm{PI}_{\mathrm{AW}}\!\left(\theta_c - \theta;\ \mathrm{Trim}=0,\ \mathrm{sat}_{[q_{\min},\,q_{\max}^{\mathrm{dyn}}]}\right) \\
\delta_{e,c} &= \mathrm{sat}_{\pm\delta_{e,\lim}}\!\left(\delta_{e,\mathrm{trim}} - K_q(q_c - q)\right) \\
\delta_{t,c} &= \mathrm{PI}_{\mathrm{AW}}\!\left(V_{a,c} - V_a;\ \mathrm{Trim}=\delta_{t,\mathrm{trim}},\ \mathrm{sat}_{[0,1]}\right)
\end{aligned}
$$

Because the innermost $q(\mathrm{P})$ loop has no integrator, the allowable pitch-rate bound under elevator saturation $q_{\lim} = q + (\delta_{e,\mathrm{trim}} \pm \delta_{e,\lim})/K_q$ is back-projected into the internal saturation and AW limits of $\theta(\mathrm{PI})$.

### 4.2 Lateral Axis: Commanded Specific Force Body $YZ$-Plane Projection $\to$ $\tilde\phi$ 3-Step Geometry

Under the fixed-wing assumption that lift acts along the body $-\hat{\mathbf{z}}_b$ axis, a consistent roll alignment error $\tilde\phi$ is computed for both level turns and 3D high-maneuver flight:

1. **Acceleration $\to$ specific force conversion (NED $\to$ FRD):**

$$
\mathbf{f}_c^n = \mathbf{a}_c^n - \mathbf{g}^n = a_f\hat{\mathbf{n}}_R - g\hat{\mathbf{e}}_D,\qquad
\mathbf{f}_c^b = \mathbf{R}_{b/n}\,\mathbf{f}_c^n = [f_{c,x}^b,\ f_{c,y}^b,\ f_{c,z}^b]^\top
$$

2. **Body $YZ$-plane projection and unit vector extraction:**

$$
\mathbf{f}_{c,yz}^b = [0,\ f_{c,y}^b,\ f_{c,z}^b]^\top,\qquad
n_{yz} = \sqrt{(f_{c,y}^b)^2 + (f_{c,z}^b)^2},\qquad
\hat{\mathbf{u}}_{yz}^b = \frac{\mathbf{f}_{c,yz}^b}{n_{yz}}
$$

3. **Cosine dot product with lift axis $-\hat{\mathbf{z}}_b$ and antipodal folding:**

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

This error feeds the roll PI (with aileron-saturation back-projection $p_{\lim} = p + (\pm\delta_{a,\lim}-\delta_{a,\mathrm{trim}})/K_p$) $\to$ roll-rate P $\to$ $\delta_{a,c}$.

### 4.3 Directional Axis: Wash-Out Yaw Damper

Blocks steady turn yaw rate and damps only Dutch-roll oscillations:

$$
G_{\mathrm{wo}}(s) = \frac{r_{\mathrm{hp}}(s)}{r(s)} = \frac{\tau_{\mathrm{wo}} s}{\tau_{\mathrm{wo}} s + 1},\qquad
\delta_{r,c} = \mathrm{sat}_{\pm\delta_{r,\lim}}\!\left(\delta_{r,\mathrm{trim}} + k_r\, r_{\mathrm{hp}}\right)
$$

---

## 5. Law 2: Three-Loop Topology Acceleration Control Law (`ThreeLoopController`)

```mermaid
flowchart LR
    GUID["Lateral Guidance Selector<br/>(L1 / PN / PNG + Jerk Limiter)"] -->|a_lat| ALLOC["NED→Body Allocator<br/>(BTT bank / STT flat)"]
    HPID["Altitude PID (D on ḣ)<br/>(AW, sat ±0.3g)"] -->|a_up,c| ALLOC
    ALLOC -->|a_n,c| TL_P["Pitch Three-Loop<br/>K_DC → K_A → K_ω/s(AW,BT) → K_q"]
    ALLOC -->|a_y,c| TL_Y["Yaw Three-Loop<br/>K_DC → K_A → K_ω/s(AW,BT) → K_r"]
    ALLOC -->|φ_c| RPID["Roll PID (D on p)<br/>(+δa_trim, AW, BT)"]
    TL_P -->|"-1 · sat → δe_c"| PLANT["6-DoF Actuators & Airframe<br/>(a^b = R_b/n · a^n, p, q, r)"]
    TL_Y -->|"-1 · sat → δr_c"| PLANT
    RPID -->|δa_c| PLANT
    V2["Va_c - Va"] --> VPI["Airspeed PI (+δt_trim, AW)"] -->|δt_c| PLANT
```

### 5.1 Direct Navigation-Acceleration Transform and Body-Axis Allocation (BTT / STT)

To avoid noise and spikes from velocity finite-differencing ($\Delta\mathbf{v}^n/\Delta t$), the inertial navigation acceleration $\mathbf{a}^n$ from dynamics/navigation is rotated directly into the body frame for feedback:

$$
\mathbf{a}^b = \mathbf{R}_{b/n}\,\mathbf{a}^n,\qquad a_n = -a_z^b,\qquad a_y = +a_y^b
$$

The altitude PID ($a_{\mathrm{up},c} \in [-0.3g, +0.3g]$, derivative on $\dot h$) and outer lateral guidance command $a_{\mathrm{lat}}$ are allocated onto body axes:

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

### 5.2 Three-Loop Topology Equations and $K_{\mathrm{DC}}$ Derivation

Composed of an outer acceleration loop ($K_A$), a middle synthetic-stability integrator ($K_\omega/s$), and an inner rate loop ($K_r \in \{K_q, K_r\}$), with saturation, AW, and BT embedded inside the block:

$$
\begin{aligned}
e_a &= K_{\mathrm{DC}}\,a_c - a,\qquad u_{\mathrm{acc}} = K_A\,e_a,\qquad K_{\mathrm{DC}} = 1 + \frac{1}{V_{a,\mathrm{ref}}\,K_A} \\
\dot I &= K_\omega(u_{\mathrm{acc}} - \omega),\qquad u_{\mathrm{rate}} = K_r(I - \omega),\qquad u_{\mathrm{sat}} = \mathrm{sat}_{\pm u_{\lim}}(u_{\mathrm{rate}}) \\
\delta_{e,c} &= -u_{\mathrm{sat},p}\ (a=a_n,\ \omega=q),\qquad \delta_{r,c} = -u_{\mathrm{sat},y}\ (a=a_y,\ \omega=r)
\end{aligned}
$$

At steady state ($\dot I = 0$), $u_{\mathrm{acc}} = \omega_{\mathrm{ss}} \approx a_{\mathrm{ss}}/V_a$, yielding the unity steady-state gain $K_{\mathrm{DC}} = 1 + 1/(V_{a,\mathrm{ref}} K_A)$ that enforces $a_{\mathrm{ss}} = a_c$ ($V_{a,\mathrm{ref}} = \max(V_a, 15.0\ \mathrm{m/s})$).

---

## 6. Internal Anti-Windup and Bumpless Transfer

- **Inside PI/PID controllers (`pid_update`):** to prevent high-frequency derivative transients ($D = -K_d\dot y$) from corrupting integrator clamping, internal saturation $u_{\mathrm{sat}} = \mathrm{sat}_{[u_{\min},u_{\max}]}(v)$ is evaluated on $v = K_p e + I + \mathrm{Trim}$ excluding $D$:

$$
I[k] \leftarrow
\begin{cases}
  u_{\mathrm{sat}} - K_p e[k] - \mathrm{Trim}, & T_t = 0\ (\text{dynamic clamping}) \\
  I[k] + \left(1 - e^{-\Delta T/T_t}\right)(u_{\mathrm{sat}} - v[k]), & T_t > 0\ (\text{discrete exponential back-calculation})
\end{cases}
,\qquad
I_{\mathrm{BT}} \leftarrow u_{\mathrm{prev}} - (K_p e[k] + \mathrm{Trim})
$$

- **Inside Three-Loop controllers (`autopilot_update`):** computes the corresponding integrator bound $I_{\lim} = u_{\mathrm{sat}}/K_r + \omega$ from the internally saturated output $u_{\mathrm{sat}}$:

$$
I[k] \leftarrow
\begin{cases}
  I_{\lim}, & T_t = 0 \\
  I[k] + \left(1 - e^{-\Delta T/T_t}\right)(I_{\lim} - I[k]), & T_t > 0
\end{cases}
,\qquad
I_{\mathrm{BT}} \leftarrow \frac{u_{\mathrm{prev}}}{K_r} + \omega[k]
$$

To preserve longitudinal outer-loop continuity during a Law 2 $\to$ Law 1 switch, $\Delta\gamma_{\mathrm{seed}} = a_{\mathrm{up},c}/(V_a\omega_{c,\gamma})$ and $\Delta\theta_{\mathrm{seed}} = (a_{n,c}-a_n)/Z_\alpha$ are seeded into `u_prev` of the altitude and flight-path-angle PIs.

---

## 7. Altitude–Airspeed Flight Envelope, Method B Gain Scheduling & 41-Point Verification

### 7.1 ISA-Based Flight Envelope and 41 Grid Points

The operational flight envelope is defined from the ISA density $\rho(h) = 1.225(1 - 2.25577\times 10^{-5}h)^{4.25588}\ \mathrm{kg/m^3}$ and nonlinear Aerosonde trim (figure source: [gnc/fig4_flight_envelope.tex](../../gnc/fig4_flight_envelope.tex)):

- **Stall boundary ($\alpha_{\mathrm{trim}} = 12^\circ$):** $15.47\ \mathrm{m/s}$ (@$0\ \mathrm{m}$) $\to$ $17.95\ \mathrm{m/s}$ (@$3000\ \mathrm{m}$) $\implies$ minimum operational speed $1.18\,V_{\mathrm{stall}}(h) = 18.25\text{--}21.19\ \mathrm{m/s}$
- **Maximum continuous thrust boundary ($\delta_{t,\mathrm{trim}} = 0.90$):** $33.47\text{--}33.56\ \mathrm{m/s}$ (absolute limit $\delta_t=0.98$: $36.5\ \mathrm{m/s}$)
- **Operating range and verification grid:** $h \in [0, 3000]\ \mathrm{m}$, dynamic pressure $\bar q = \tfrac{1}{2}\rho(h)V_a^2 \in [210, 627]\ \mathrm{Pa}$ ($\approx 3.0\times$ variation). Open-loop frequency responses were evaluated by central-difference 6-DoF linearization coupled with actuator and engine lags at **41 points** total: **25 design points (DP01–DP25)** across 5 altitudes ($0, 750, 1500, 2250, 3000\ \mathrm{m}$) $\times$ 5 speeds, plus **16 intermediate verification points (MP01–MP16)** at the cell centers across 4 altitudes ($375, 1125, 1875, 2625\ \mathrm{m}$) $\times$ 4 speeds.

### 7.2 Method B Physical-Variable Gain Scheduling 7-Knot Table

- **Aerodynamic loops ($\bar q$ 1D 7-knot linear interpolation):** gains from the 25 design points are smoothly fitted to 7 dynamic-pressure knots $\bar q \in \{210, 250, 300, 360, 430, 520, 627\}\ \mathrm{Pa}$ and interpolated via `np.interp` with endpoint clamping ([gnc/fig7_gain_schedule.tex](../../gnc/fig7_gain_schedule.tex)).
- **Kinematic loops ($1/V_a$ analytic formula):**
  - Law 1 altitude PI: $K_{p,h}(V_a) = 0.668914/V_{a,\mathrm{ref}}$, $K_{i,h}(V_a) = 0.051848/V_{a,\mathrm{ref}}$ ($V_{a,\mathrm{ref}} = \max(V_a, 15.0\ \mathrm{m/s})$)
  - Law 1 roll inner loop $K_p$: `roll_pip_gains` ($\zeta=0.65, \omega_a=25\ \mathrm{rad/s}$) analytic formula
  - Law 2 steady-state unity gain: $K_{\mathrm{DC},p} = 1 + 1/(V_{a,\mathrm{ref}} K_{A,p})$, $K_{\mathrm{DC},y} = 1 + 1/(V_{a,\mathrm{ref}} K_{A,y})$
- **Scheduling-variable LPF:** a first-order exponential low-pass filter ($\tau_{\mathrm{sched}} = 0.3\ \mathrm{s}$, $\alpha_{\mathrm{lp}} = 1 - e^{-\Delta T/\tau_{\mathrm{sched}}}$) is applied to $(\bar q, V_a)$ to reject gain jitter from turbulence or sensor noise.

| Law | Gain Parameters | $\bar q=210$ | $\bar q=250$ | $\bar q=300$ | $\bar q=360$ | $\bar q=430$ | $\bar q=520$ | $\bar q=627$ |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Law 1** | $K_q$ / $K_{p,\theta}$ / $K_{i,\theta}$ | 0.2829 / 10.78 / 13.20 | 0.2659 / 11.52 / 14.11 | 0.2178 / 13.46 / 16.49 | 0.1676 / 15.24 / 18.67 | 0.1601 / 15.17 / 18.58 | 0.1600 / 14.69 / 18.00 | 0.1600 / 14.05 / 17.21 |
| **Law 1** | $K_{p,\gamma}$ / $K_{i,\gamma}$ | 0.7947 / 0.4589 | 0.7915 / 0.4571 | 0.7872 / 0.4546 | 0.7825 / 0.4519 | 0.7784 / 0.4495 | 0.7746 / 0.4474 | 0.7712 / 0.4453 |
| **Law 1** | $K_{p,V}$ / $K_{i,V}$ | 0.0956 / 0.0129 | 0.0903 / 0.0122 | 0.0824 / 0.0111 | 0.0746 / 0.0101 | 0.0684 / 0.0092 | 0.0625 / 0.0084 | 0.0560 / 0.0076 |
| **Law 1** | $K_{\tilde\phi}$ / $K_{i,\tilde\phi}$ / $k_{r,\mathrm{wo}}$ | 8.945 / 9.393 / 0.15 | 8.793 / 9.233 / 0.15 | 8.502 / 8.927 / 0.15 | 8.092 / 8.497 / 0.15 | 7.788 / 8.178 / 0.15 | 7.565 / 7.943 / 0.15 | 7.365 / 7.733 / 0.15 |
| **Law 2** | Pitch $K_q$ / $K_{\omega,p}$ / $K_{A,p}$ | 0.2883 / 5.0 / 0.1709 | 0.2716 / 5.0 / 0.1623 | 0.2519 / 5.0 / 0.1478 | 0.2407 / 5.0 / 0.1291 | 0.2378 / 5.0 / 0.1121 | 0.2409 / 5.0 / 0.0968 | 0.2483 / 5.0 / 0.0833 |
| **Law 2** | Yaw $K_r$ / $K_{\omega,y}$ / $K_{A,y}$ | 0.2500 / 2.03 / 0.3579 | 0.2500 / 2.12 / 0.3494 | 0.2497 / 2.40 / 0.3197 | 0.2430 / 2.95 / 0.2600 | 0.2069 / 3.72 / 0.2125 | 0.1648 / 4.71 / 0.1765 | 0.1598 / 5.00 / 0.1494 |
| **Law 2** | Roll $K_{p,\phi}$ / $K_{i,\phi}$ / $K_{d,\phi}$ | 2.142 / 2.249 / 0.1285 | 1.970 / 2.068 / 0.1196 | 1.710 / 1.796 / 0.1071 | 1.432 / 1.503 / 0.0948 | 1.230 / 1.292 / 0.0854 | 1.095 / 1.150 / 0.0789 | 1.013 / 1.064 / 0.0757 |
| **Law 2** | Altitude $K_{p,h}$ / $K_{i,h}$ / $K_{d,h}$ | 0.4535 / 0.0305 / 0.80 | 0.4499 / 0.0302 / 0.80 | 0.4448 / 0.0299 / 0.80 | 0.4398 / 0.0296 / 0.80 | 0.4361 / 0.0293 / 0.80 | 0.4337 / 0.0291 / 0.80 | 0.4323 / 0.0290 / 0.80 |

### 7.3 Minimum Stability Margins Across All 41 Points (25 Design + 16 Intermediate)

Applying MIL-F-9490D / MIL-STD-1797 criteria ($\mathrm{PM} \ge 45^\circ$, $\mathrm{GM} \ge 6\ \mathrm{dB}$, $\zeta_{\mathrm{DR,cl}} \ge 0.50$) across all 41 points achieved **41/41 PASS** (Bode plot sources: [gnc/fig5_bode_law1.tex](../../gnc/fig5_bode_law1.tex), [gnc/fig6_bode_law2.tex](../../gnc/fig6_bode_law2.tex)).

| Law | Evaluated Loop | $\omega_c$ Range [rad/s] | Min PM | Worst Point | Min GM | Worst Point | Verdict |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Law 1** | Pitch angle $L_\theta$ | 3.46–3.98 | 80.59° | DP05 | 11.40 dB | DP23 | PASS |
| **Law 1** | Elevator actuator $L_{\mathrm{act},\theta}$ | 9.49–13.29 | 58.18° | DP22 | $\infty$ | — | PASS |
| **Law 1** | Flight-path angle $L_\gamma$ | 0.71–1.06 | 125.80° | DP24 | 14.17 dB | DP02 | PASS |
| **Law 1** | Altitude outer loop $L_h$ ($1/V_a$) | 0.39–0.43 | 55.46° | DP05 | 23.35 dB | DP21 | PASS |
| **Law 1** | Airspeed $L_V$ | 0.41–0.49 | 94.42° | DP24 | $\infty$ | — | PASS |
| **Law 1** | Roll angle $L_\phi$ | 3.49–5.86 | 67.18° | DP25 | 16.68 dB | DP21 | PASS |
| **Law 2** | Normal acceleration $L_{a_n}$ | 2.80–3.17 | 80.68° | DP22 | 9.06 dB | DP21 | PASS |
| **Law 2** | Pitch actuator $L_{\mathrm{act},p}$ | 6.03–7.19 | 77.17° | DP21 | $\infty$ | — | PASS |
| **Law 2** | Lateral acceleration $L_{a_y}$ (roll-stabilized) | 1.21–2.13 | 74.23° | DP23 | **8.05 dB** | MP14 | PASS |
| **Law 2** | Yaw actuator $L_{\mathrm{act},y}$ | 3.76–7.43 | 73.35° | DP21 | $\infty$ | — | PASS |
| **Law 2** | Roll PID $L_{\phi,\mathrm{PID}}$ | 3.42–7.03 | 64.16° | DP21 | 15.02 dB | DP21 | PASS |
| **Law 2** | Altitude PID $L_{h,\mathrm{PID}}$ | 0.47–0.48 | **49.34°** | DP05 | 14.71 dB | DP21 | PASS |
| **Common** | Dutch-roll damping $\zeta_{\mathrm{DR}}$ (OL$\to$CL) | — | OL 0.198–0.276 $\to$ CL **0.521**–0.939 | DP21 | — | — | PASS |

### 7.4 Detailed Results for $4\times 4$ Intermediate Verification Points (MP01–MP16)

All 16 cell-center verification points not used in fitting also passed (minimum $\mathrm{PM} = 49.37^\circ$ @MP04, minimum $\mathrm{GM} = 8.05\ \mathrm{dB}$ @MP14, minimum $\zeta_{\mathrm{DR,cl}} = 0.574$ @MP13).

| Point | $h$ [m] | $V_a$ [m/s] | $\bar q$ [Pa] | L1 $\theta$ (PM/GM) | L1 $h$ ($\omega_c$/PM) | L1 $\tilde\phi$ (PM/GM) | L2 $a_n$ (PM/GM) | L2 $a_y$ (PM/GM) | L2 $\phi$ (PM/GM) | L2 $h$ (PM) | DR $\zeta$ (OL$\to$CL) | Min PM | Min GM | Verdict |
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

## 8. Implementation Links and Related Documents

- **Code and tests:** [dof6_control.py](../../../agent/src/swarm_agent/dof6_control.py) (`_QBAR_KNOTS`, `_LAW1_QBAR_TABLE`, `_LAW2_QBAR_TABLE`, `schedule_law1_gains`, `schedule_law2_gains`, `sched_tau_s=0.3`), [dof6_fa.py](../../../agent/src/swarm_agent/dof6_fa.py), [test_agent_dof6.py](../../../agent/tests/test_agent_dof6.py) (11/11 PASS).
- **Related documents:** [Writing an FA plugin](41_dev/05_fa_plugin.md), [Adding a dynamics model](41_dev/06_dynamics.md), [Contracts](../../00_core/10_contracts.md) (Korean), [Decision registry](../../00_core/02_registry.md) (Korean).
- **Direct navigation-acceleration transform (WP0 contract integration):** Including `acceleration_ned_mps2` in `KinematicState` of [entity.proto](../../../proto/swarm/v1/entity.proto) delivers the inertial acceleration $\mathbf{a}^n$ computed by `Dof6Model` directly, removing velocity finite-difference estimation in `dof6_fa.py` and enabling noise- and spike-free $\mathbf{a}^b = \mathbf{R}_{b/n}\mathbf{a}^n$ feedback.

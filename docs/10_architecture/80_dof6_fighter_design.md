# 6-DoF 전투기 3기종(F-16 · F/A-18 · F-15) 동역학 및 NDI FLCS/GNC 설계·검증 보고서

> **계약 대상**: `0.32.0` (`DYNAMICS_KIND_DOF6_FIGHTER = 8`, `DEC-146`) · **근거 명세**: `ref/dof6_fighters/DATA_SPEC.md` (`.gitignore` 로컬 보관) · **구현**: [`dynamics/src/dof6_fighter.cpp`](../../dynamics/src/dof6_fighter.cpp), [`dof6_fighter.py`](../../experiments/wvr_bfm_lab/dof6_fighter.py), [`flcs_6dof_fighter.py`](../../experiments/wvr_bfm_lab/flcs_6dof_fighter.py)

---

## 1. 3기종 공개 데이터 등급 및 출처 (`DEC-093`, `DEC-114`)

| 기종 | 프리셋 | 데이터 등급 | 1차 공개 원전 (Distribution A / Open-Source) | 질량 $m$ (kg) | 익면적 $S$ ($\text{m}^2$) | 최대 A/B 추력 (SL) | 핵심 비행 특성 |
| :--- | :---: | :---: | :--- | :---: | :---: | :---: | :--- |
| **F-16C** | `f16` | **Tier A** (Full Wind-Tunnel) | `NASA TP-1538` (Nguyen et al. 1979), Stevens & Lewis, `jsbsim_f16.xml` | `9,298.6` | `27.871` | 단발 F100 (`118 kN`) | 정적 불안정(RSS, $C_{m_\alpha}=+0.08$), `9.0G` 고속 선회율 |
| **F/A-18C** | `fa18` | **Tier A-** (HARV High-AOA) | `NASA TM-110216` (HARV), `NASA TM-107601`, Chakraborty (2011 `JGCD`) | `15,059.3` | `37.161` | 쌍발 F404 (`142.4 kN`) | LEX 고받음각($\alpha_{\text{stall}}=42^\circ$, FLCS `40°`), `7.5G` 1-Circle |
| **F-15C** | `f15` | **Tier B** (Open-Source + Deriv.) | `jsbsim_f15.xml`, `NASA TM-104252` (HIDEC), 공개 F100-PW-220 제원 | `16,556.0` | `56.485` | 쌍발 F100 (`211.4 kN`) | 대익면·초고추중비 에너지/수직 기동, `9.0G` *(NASA 풍동 풀 테이블 미공개 정직 표기)* |

---

## 2. 17상태 쿼터니언 6-DoF 강체 운동방정식 (SI / NED)

- **상태벡터 (17D)**: $\mathbf{x} = [p_N, p_E, p_D, \; u, v, w, \; q_0, q_1, q_2, q_3, \; p, q, r, \; T_a, \delta_e, \delta_a, \delta_r]^T$
- **입력벡터 (4D)**: $\mathbf{u} = [\delta_{e,\text{cmd}}, \delta_{a,\text{cmd}}, \delta_{r,\text{cmd}}, \text{throttle}]^T$ (부호: $+\delta_e \Rightarrow$ 기수 하강, $+\delta_a \Rightarrow$ 우측 롤, $+\delta_r \Rightarrow$ 좌측 요)
- **핵심 물리 요소**:
  - **짐벌락 제거**: Body→NED 단위 쿼터니언 $\dot{\mathbf{q}} = \frac{1}{2}\mathbf{q}\otimes [0, p, q, r]^T$, 매 RK4 스텝(`dt=0.01 s`, 100 Hz) 정규화 ($\big|\|\mathbf{q}\|-1\big| \approx 2.2\times 10^{-16}$).
  - **비대칭 관성 커플링 & 자이로**: $\Gamma = I_{xx}I_{zz} - I_{xz}^2$, 엔진 회전자 각운동량 $H_{\text{eng}}$ 포함 오일러 강체 각운동량 방정식.
  - **비선형 고받음각 공력**: Prandtl-Glauert 마하 보정 + 천음속 파동항력 + 부착유동/포스트스톨 시그모이드 블렌딩($\alpha \in [-90^\circ, +90^\circ]$ NaN 0건).
  - **구동기·엔진 지연**: 추력 1차 지연($\tau_T=0.40\text{–}0.45\text{ s}$) + 변화율 제한, 조종면 1차 지연($\tau_{\text{act}}=0.05\text{ s}$) + 위치/속도 포화.

---

## 3. 내루프 NDI FLCS/CAS + 외루프 GNC 제어 아키텍처

```mermaid
flowchart LR
    MA["MA / BFM Pilot / RL\n(GncCommand: maneuver / hsa / accel)"] --> CBF["CBF-RTA 안전 필터\n(Hard Deck / Stall / MAC)"]
    CBF --> GNC["외루프 Fighter6DofGnc\n(HSA/Accel -> Nz_cmd, p_cmd, Va_cmd)"]
    GNC --> FLCS["내루프 NDI FLCS / CAS\n- 마하보정 α/Nz 혼합 + q_turn 댐핑 + AOA 리미터\n- 롤레이트(p) NDI CAS\n- ARI + 요댐퍼(r) + β->0 턴 코디네이션\n- 오토스로틀(Va)"]
    FLCS -->|"de, da, dr, thr"| DYN["17상태 쿼터니언 6-DoF 동역학\n(RK4 100 Hz, F-16 / F/A-18 / F-15)"]
    DYN -->|"x (17D) -> observables"| FLCS
    DYN -->|"x (17D) -> observables"| GNC
```

- **F-16 정적 불안정(RSS) 안정화**: $C_{m_\alpha} = +0.08 > 0$ 개루프 불안정 극점($\text{Re}(\lambda) = +0.075$)을 NDI 역모델 보상과 $\dot{\alpha} = q - q_{\text{turn}}$ 2차 임계감쇠($\omega_n = 5.0\text{ rad/s}, \zeta = 0.85$)로 완전 안정화.
- **기존 5-DoF / MA 100% 호환**: `Fighter6DofGnc.compute(x, GncCommand)`가 기존 `RuleBasedBfmPilot`, `CbfSafetyFilter`, `RlBfmPilot`과 변경 없이 직결.

---

## 4. 정량 검증 결과 (`test_dof6_fighter.py`, 11/11 PASSED)

| 기종 | 트림 잔차 $\|\dot{\mathbf{x}}\|$ | 개루프 최대 $\text{Re}(\lambda)$ | $N_z$ 계단 (`1→5g`) | 롤레이트 (`0→90°/s`) | 쿼터니언 오차 | 360° 수직 루프 | 기종 특화 비행영역 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`f16`** | `6.61e-11` | **`+0.075`** (RSS) | `5.07g` (피크 `6.40g`) | `89.0°/s` | `2.2e-16` | PASS (짐벌락 0) | 고-G 선회 `≥ 7.5G` |
| **`fa18`** | `4.45e-11` | `-0.006` (안정) | `5.27g` (피크 `6.27g`) | `89.7°/s` | `2.2e-16` | PASS (`24.97s`) | High-AOA `≤ 40°` 리미터 안정 |
| **`f15`** | `7.09e-11` | `-0.007` (안정) | `5.15g` (피크 `6.31g`) | `89.4°/s` | `2.2e-16` | PASS (짐벌락 0) | 고상승률 `≥ 100 m/s` |

- **5-DoF vs 6-DoF 상사성 (F-16 4g 수평 선회 @ 3 km, 240 m/s)**: 5-DoF `9.07 deg/s` vs 6-DoF `9.02 deg/s` (**상대 오차 `0.5%`**).

### 4.2 C++20 본체 (`ctest` 114/114) 및 실스택 Lockstep E2E (`TC-QA-255`) 실측 결과

| 시험 ID | 검증 대상 (`build/msvc-release`, `SWARM_BUS_WITH_ZENOH=ON`) | 실측 수치 | 판정 |
| :--- | :--- | :--- | :---: |
| **`TC-DYN-024`** | 3기종(`f16`/`fa18`/`f15`) 17상태 쿼터니언 트림·수평 직진 (`IMP-DYN-016`) | 트림 잔차 `8.69e-10` / `8.61e-10` / `1.03e-09`, `va=220.01 m/s`, `β=0.000°`, `q_err=1.11e-16` | **PASS** |
| **`TC-DYN-025`** | F-16 HSA 계단 응답 · 고-G/AOA 리미터 · F/A-18 고AOA · F-15 고상승 (`IMP-DYN-017`) | F-16 HSA(`alt=3,449.5 m`, `va=259.7 m/s`, `hdg=48.8°`), F-16 pull(`max_alpha=19.0° < 29°`), F/A-18 고AOA(`39.4°`), 30° 5 s 상승(`F-15 281.2 > F/A-18 266.8 m/s`) | **PASS** |
| **`TC-DYN-026`** | 팩토리·`map_control` 3모드 및 F-16 360° 수직 루프 (`IMP-DYN-016~017`) | `max_climb_sin=1.0000`, `min_vn=-68.3 m/s` (배면 역방향 통과), `max_q_err=2.22e-16`, `NaN=0` (`ctest` **114/114** 전수 통과) | **PASS** |
| **`TC-QA-255`** | 1:1 6-DoF 전투기(`f16` vs `fa18` + `bfm_rule` + `gun_20mm`) 실스택 Lockstep (`qa/test_dof6_fighter_e2e.py`) | 600프레임 완주(`29.40 s`), `NaN=0`, `max_q_err < 1e-4`, Hard Deck 준수(`≥ 300 m`), WVR 접근 기동 및 동일 시드 2회 **결정성 100%** | **PASS** |

---

## 5. 2D/3D 기동 애니메이션 및 FLCS 계단 응답 시각화

### 5.1 NDI FLCS 계단 응답 및 5-DoF vs 6-DoF 선회율 상사성 비교
![FLCS Step Responses and 5-DoF vs 6-DoF Comparison](../img/dof6_f16/dof6_flcs_step_and_5dof_compare.png)

### 5.2 3기종(`F-16` · `F/A-18` · `F-15`) 동시 수직 루프 + 고-G 선회 비교 (2D 탑뷰 / 3D 기동)
| 2D 탑뷰 (Top-View) | 3D 궤적 (바닥 투영 + 수직 드롭라인) |
| :---: | :---: |
| ![3 Fighters 2D Top-View](../img/dof6_f16/dof6_3fighters_maneuver_2d_topview.gif) | ![3 Fighters 3D Maneuver](../img/dof6_f16/dof6_3fighters_maneuver_3d_maneuver.gif) |

### 5.3 6-DoF `F-16C` vs 6-DoF `F/A-18C` 1:1 WVR 근접공중교전 (`RuleBFM` + `CBF-RTA` 직결)
| 2D 탑뷰 (Top-View) | 3D 궤적 (바닥 투영 + 수직 드롭라인) |
| :---: | :---: |
| ![6-DoF WVR Dogfight 2D Top-View](../img/dof6_f16/dof6_wvr_dogfight_2d_topview.gif) | ![6-DoF WVR Dogfight 3D Maneuver](../img/dof6_f16/dof6_wvr_dogfight_3d_maneuver.gif) |

# 다기체 WVR 공중교전 MARL(CTDE MAPPO) 및 RTX 4070 GPU 장기 학습 보고서

## 1. 결론 요약

- **격리 GPU 학습 + 본체 순수 NumPy 추론 분리 달성**: `build/wvr-rl-venv`(PyTorch `2.6.0+cu124`, NVIDIA GeForce RTX 4070 Laptop GPU)에서 1:1 장기 학습 및 2:2·4:4 CTDE MAPPO를 학습하고, 모든 체크포인트를 **순수 NumPy `.npz` (`< 100 KB`)**로 내보내 루트 `.venv`(PyTorch 미설치)에서 50 Hz 결정론적 추론 및 `pytest experiments/wvr_bfm_lab/tests` **33/33 전수 통과**를 확인했다.
- **1:1 GPU 장기 학습 (`DEC-093` 정직 갱신 게이트 적용)**:
  - **SAC**: RTX 4070 GPU 142,629 스텝 추가 학습으로 7대진 승수가 **`2/7` → `4/7`**, 평균 WEZ `1.02s → 1.52s`, 평균 $J_\lambda$ `85.4 → 87.7`로 개선되어 `bfm_sac_jang2012.npz` 및 `algorithms/src/swarm_algorithms/weights/`를 갱신했다.
  - **PPO**: 286,314 스텝 학습 후보가 7대진 **`1/7` → `3/7`**, 평균 WEZ **`0.91s → 7.48s`**, $J_\lambda$ `88.2 → 90.2`를 달성했으나, 기존 `test_wvr_rl.py` 회귀 게이트(`evasive_turn neutral seed=102`, WEZ `>= 2.0s`)를 미통과해 **기존 체크포인트를 보수적으로 유지**했다.
- **2:2 · 4:4 CTDE MAPPO (전이학습 + Self-Play)**:
  - **2:2 MAPPO** (`467,010` agent-steps, `98.4 KB`): `RuleTeam` 대비 **승률 83.3% (`5/6`, 1무 0패)**, **평균 아군 생존 2.00/2 (전원 생존)**, WEZ `5.60s`, $J_\lambda$ `68.2`, **실속 0건 · MAC 0건 · NaN 0건**으로 3종 팀 중 압도적 **1위**.
  - **4:4 MAPPO** (2:2 가중치 전이학습 + `536,936` agent-steps, `98.4 KB`): `RuleTeam`과 승률 동률(`50.0%`, 3승 2무 1패)이면서 **평균 아군 생존 `3.33/4` vs `2.83/4`**, **WEZ `10.84s` vs `5.62s` (1.93배)**, **$J_\lambda$ `64.8` vs `61.2`**로 종합 **1위**.
- **공개 ACM 5대 편대 교전 패턴 분류 및 애니메이션 반영**: Shaw(1985) Ch.8–9 기반 5대 패턴(`Drag & Bag`, `Bracket / Pincer`, `Engaged / Free Fighter`, `Defensive Split`, `Mutual Support`) 분류기를 구축해 2:2·4:4 교전 GIF 상단 비겹침 HUD 스트립과 패턴 타임라인에 실시간 표출했다.

---

## 2. CTDE MAPPO 아키텍처 및 물리·안전 경계

```mermaid
flowchart LR
    subgraph Env["MultiWvrBfmEnv (2v2 / 4v4, 12-State F-16 jang_2012, 50 Hz)"]
        PHY["Wind-Quaternion 5-DoF RK4 + Gun WEZ"]
        SAF["Hard Deck 304.8m / Stall 50m/s / MAC 30m"]
        ACM["Shaw 1985 5-Pattern ACM Classifier"]
    end

    subgraph Obs["Fixed 36D Decentralized Obs (2v2 & 4v4 Shared)"]
        O1["Own State (9D)"]
        O2["Nearest K=2 Alive Enemies (20D, zero-pad)"]
        O3["Nearest M=1 Alive Ally (7D, threat flag)"]
    end

    subgraph Train["RTX 4070 GPU Training (build/wvr-rl-venv)"]
        ACT["Shared Actor MLP (36 -> 96 -> 96 -> 4)"]
        CRT["Centralized Critic (36 + 8D Global = 44D -> 128 -> 128 -> 1)"]
    end

    subgraph Deploy["Pure-NumPy Deployment (Root .venv, No PyTorch)"]
        NPZ[".npz Checkpoint (< 100 KB)"]
        RTA["MultiRlBfmPilot + Ally Separation + Low-Speed/Deck RTA"]
    end

    Env --> Obs
    Obs --> ACT
    Obs --> CRT
    ACT -->|"Export float32 .npz"| NPZ
    NPZ --> RTA
    RTA -->|"GncCommand + Gun Fire"| Env
```

- **관측 차원 불변성 (`MULTI_OBS_DIM = 36`)**: 2:2와 4:4가 완전히 동일한 36D 입력 차원을 공유하므로, 2:2 MAPPO Actor 가중치와 `RunningMeanStd` 정규화 통계를 4:4 학습 초기에 그대로 전이(zero-shot transfer)할 수 있다.
- **안전 경계**: 모든 기체는 Hard Deck(`304.8 m`), 실속 사망(`V < 50 m/s`, `-200` 페널티), 공중충돌(`MAC < 30 m`, `-200` 페널티)이 물리 엔진에 강제되며, 추론기(`MultiRlBfmPilot`, `MultiRuleBfmTeam`)에는 아군 140 m 근접 분리 보정과 저속·고피치 RTA가 내장된다.

---

## 3. 정량 평가 결과

### 3.1 1:1 RTX 4070 GPU 장기 학습 (7대진, `jang_2012` 기체, 60 s 상한)

| 알고리즘 | GPU 학습 스텝 | 소요 시간 | 기존(CPU) 승수 / WEZ / $J_\lambda$ | GPU 후보 승수 / WEZ / $J_\lambda$ | 안전 (Stall / NaN) | 체크포인트 갱신 여부 |
| :--- | ---: | ---: | :---: | :---: | :---: | :---: |
| **SAC (1:1)** | 142,629 | 142.1 s | 2/7 · 1.02 s · 85.4 | **4/7 · 1.52 s · 87.7** | 0 / 0 | **갱신 완료** (`bfm_sac_jang2012.npz`, `weights/`) |
| **PPO (1:1)** | 286,314 | 270.7 s | 1/7 · 0.91 s · 88.2 | **3/7 · 7.48 s · 90.2** | 0 / 0 | **기존 유지** (`evasive_turn seed=102` 회귀 게이트 미통과) |

> **정직 보고 (`DEC-093`)**: 1:1 PPO GPU 후보는 7대진 평균 성능(승수 +2, WEZ 8.2배)이 크게 상승했으나, 기존 `test_wvr_rl.py`의 특정 회귀 시나리오(`evasive_turn neutral seed=102` WEZ `>= 2.0s`)를 충족하지 못해 기존 체크포인트를 덮어쓰지 않고 보수적으로 유지했다.

### 3.2 2:2 · 4:4 다기체 WVR 정량 비교 (vs `RuleTeam`, 6개 초기 배치 평균)

| 편대 | BLUE 팀 | 종합 순위 | 승수 (승률) | 평균 BLUE 생존 | 평균 RED 생존 | 평균 WEZ [s] | 평균 $J_\lambda$ | 최저 고도 [m] | 최저 속도 [m/s] | 실속 / MAC / NaN |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **2v2** | **MAPPO 2v2 (RL)** | **#1** | **5/6 (83.3%)** | **2.00 / 2** | **0.83 / 2** | **5.60** | **68.2** | 1719.1 | 110.5 | 0 / 0 / 0 |
| 2v2 | RuleTeam 2v2 | #2 | 2/6 (33.3%) | 1.33 / 2 | 1.50 / 2 | 2.34 | 61.7 | 2302.6 | 107.2 | 0 / 0 / 0 |
| 2v2 | Random 2v2 | #3 | 0/6 (0.0%) | 1.17 / 2 | 2.00 / 2 | 0.00 | 46.6 | 498.0 | 105.8 | 0 / 0 / 0 |
| **4v4** | **MAPPO 4v4 (RL)** | **#1** | **3/6 (50.0%)** | **3.33 / 4** | **2.50 / 4** | **10.84** | **64.8** | 573.2 | 51.9 | 0 / 1 / 0 |
| 4v4 | RuleTeam 4v4 | #2 | 3/6 (50.0%) | 2.83 / 4 | 3.00 / 4 | 5.62 | 61.2 | 1162.4 | 109.8 | 0 / 1 / 0 |
| 4v4 | Random 4v4 | #3 | 0/6 (0.0%) | 2.50 / 4 | 4.00 / 4 | 0.07 | 51.8 | 390.9 | 113.8 | 0 / 0 / 0 |

![Multi-WVR 2v2 & 4v4 Summary](../img/wvr_bfm/multi_wvr_summary.png)

---

## 4. 공개 ACM 5대 편대 교전 패턴 분류 및 교전 애니메이션

공개 전투기 편대교전(ACM, Shaw 1985 Ch.8–9) 전술 분류를 `classify_acm_pattern()`으로 구현해 매 스텝 편대 패턴과 기체별 역할을 결정론적으로 판정한다.

| 패턴명 (ACM) | 전술 정의 | 수학적 분류 조건 | 2:2 발생 비율 (`neutral`, 44.1s) | 4:4 발생 비율 (`neutral`, 65.0s) |
| :--- | :--- | :--- | :---: | :---: |
| **Drag & Bag** | 유인 및 후방 협공 | 아군 $i$가 적기 $e$ 전방 위협권($R<2.4\text{ km}, AA>110^\circ, ATA_e<55^\circ$)으로 유인(`DRAG`)하고, 다른 아군 $k$가 $e$의 6시($R<2.6\text{ km}, AA<65^\circ, ATA<55^\circ$) 진입(`BAG`) | 0.0% | **10.3%** |
| **Bracket / Pincer** | 양익 협공 | 아군 2기 이상이 적기 $e$ 기준 $R<3.6\text{ km}, ATA<75^\circ$에서 사잇각 $\ge 55^\circ$ 양익 압박(`PINCER-L/R`) | **36.7%** | **5.2%** |
| **Engaged / Free Fighter** | 교전기-지원기 분화 | 아군 1기 근접 교전($R<1.8\text{ km}$, `ENGAGED`), 다른 아군이 거리 여유($R\ge 1.7\text{ km}$ 또는 $+450\text{ m}$, `FREE`) 유지 | 0.7% | **18.6%** |
| **Defensive Split** | 방어 분리 | 6시 위협 피격 아군(`DEF-SPLIT`)과 다른 아군 간 속도 발산($\cos\theta < 0.35$) 또는 고도차 $>450\text{ m}$ 분리 기동 | 0.0% | **34.6%** |
| **Mutual Support** | 상호 엄호 / 전술 산개 | 교전 진입 전·재정비 단계 편대 간격 유지 및 상호 6시 엄호(`SUPPORT`) | **62.7%** | **31.3%** |

![Multi-WVR ACM Pattern Timeline](../img/wvr_bfm/acm_patterns_timeline.png)

### 4.1 2:2 교전 애니메이션 (`BLUE: MAPPO 2v2 (RL)` vs `RED: RuleTeam 2v2`)

중립 교차(`neutral`) 진입 후 `Mutual Support` → `Bracket / Pincer` 양익 협공으로 전환해 44.1초 만에 RED 편대를 전원 격추(`red_eliminated`, BLUE 2/2 생존)하는 전 과정을 실시간 ACM 패턴 배지와 함께 확인할 수 있다.

![2v2 MAPPO vs RuleTeam Battle](../img/wvr_bfm/battle_2v2_mappo_vs_rule.gif)

### 4.2 4:4 교전 애니메이션 (`BLUE: MAPPO 4v4 (RL)` vs `RED: RuleTeam 4v4`)

4:4 혼전(`neutral`)에서는 `Mutual Support` → `Bracket / Pincer` → `Defensive Split` → `Drag & Bag` → `Engaged / Free Fighter`까지 **5대 ACM 패턴이 모두 자연스럽게 발현**되며, 2:2 전이학습 정책이 4:4에서도 안정적인 기동·WEZ 압박을 유지한다.

![4v4 MAPPO vs RuleTeam Battle](../img/wvr_bfm/battle_4v4_mappo_vs_rule.gif)

---

## 5. 본체 호환 및 검증 체크리스트

| 검증 항목 | 결과 | 근거 |
| :--- | :---: | :--- |
| 격리 GPU 학습 환경 (`build/wvr-rl-venv`) | PASS | `torch 2.6.0+cu124`, `cuda=True` (`NVIDIA GeForce RTX 4070 Laptop GPU`) |
| 순수 NumPy `.npz` 체크포인트 경량성 (`< 250 KB`) | PASS | `bfm_mappo_2v2_jang2012.npz` (`98.4 KB`), `bfm_mappo_4v4_jang2012.npz` (`98.4 KB`), `bfm_sac_jang2012.npz` (`44.5 KB`) |
| 루트 `.venv` (PyTorch 미설치) 전체 시험 | PASS | `pytest experiments/wvr_bfm_lab/tests -q` → **33 passed** (1:1·2:2·4:4·실속·MAC·5대 ACM 패턴) |
| PNG/GIF 비겹침 HUD·외부 범례 육안 검수 | PASS | `multi_wvr_summary.png`, `acm_patterns_timeline.png` 직접 육안 검수 완료 (겹침 0건) |
| 루트 `.venv`·`pyproject.toml`·`uv.lock` 무수정 | PASS | 담당 경로 외 파일 수정 0건 |

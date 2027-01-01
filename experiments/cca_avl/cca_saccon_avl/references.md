# NATO RTO AVT-161 SACCON (`cca_saccon_avl`) 실풍동 벤치마크 및 MIT AVL 검증 근거

> **데이터 등급 (`DEC-093`)**: **Tier A-WT Benchmark (Published NATO AVT-161 Exact Wind-Tunnel Geometry + MIT AVL 3.52 VLM vs DNW-NWB / NASA Langley 14×22-ft Wind-Tunnel Data)** — 본 기체는 MIT AVL 3.52 비점성 VLM 해석의 **선형 영역 정밀도 검증** 및 **고받음각 와류/피치브레이크 비선형 한계 규명**을 위한 공식 벤치마크다.

## 1. 공개 원전 및 풍동 시험 제원 (Distribution A)
- **출처**:
  - Schütte, A., Hummel, D., & Hitzel, S. M. (2012). *Flow Physics Analyses of a Generic Unmanned Combat Aerial Vehicle Configuration*, AIAA *Journal of Aircraft*, 49(6):1638–1651 (NATO RTO AVT-161).
  - Loeser, T. D., Vicroy, D. D., & Schütte, A. (2010). *SACCON Static Wind Tunnel Tests at DNW-NWB and 14'x22' NASA LaRC*, AIAA 2010-4393.
  - Cummings, R. M., & Schütte, A. (2012). *Integrated Computational/Experimental Approach to Unmanned Combat Air Vehicle Stability and Control Estimation*, AIAA *Journal of Aircraft*, 49(6):1542–1557.

| 항목 | NATO AVT-161 공식 풍동 모델 제원 | 단위 | 비고 |
| :--- | :---: | :---: | :--- |
| 익폭 ($b$) | `1.538` | `m` | 무미익 53° 후퇴 람다(Lambda) 익형 |
| 반폭 ($s$) | `0.769` | `m` | 좌우 대칭 (`YDUPLICATE 0.0`) |
| 기준 익면적 ($S_{\text{ref}}$) | `0.770` | `m²` | 전체 투영 면적 |
| 평균공력시위 ($\bar{c} = c_{\text{ref}}$) | `0.479` | `m` | MAC |
| 모멘트 기준점 ($x_{\text{ref}}$, MRP) | `0.600` | `m` | 기수(Apex) 기준 `0.60 m` |
| 전연 후퇴각 ($\Lambda_{\text{LE}}$) | `53.0°` | `deg` | 내측·외측 전연 `53°` 후퇴, 5° 워시아웃 비틀림 |
| 풍동 시험 조건 (DNW-NWB) | $M = 0.149$ ($V_\infty = 50\text{ m/s}$, $Re \approx 1.6\times 10^6$) | — | 저속 아음속 기준 |

## 2. DNW-NWB / NASA LaRC 공개 실풍동 기준값 (선형 영역 $\alpha \le 10^\circ$ 및 비선형 피치브레이크)
- **선형 양력곡선 기울기 ($C_{L_\alpha}$, $\alpha \in [0^\circ, 10^\circ]$)**: 실풍동 $\approx 2.86\text{ rad}^{-1}$ (`~0.050 /deg`, $C_L(10^\circ) \approx 0.50$).
- **피칭모멘트 기울기 ($C_{m_\alpha}$, MRP $x_{\text{ref}} = 0.60\text{ m}$ 기준)**: 저받음각 선형 구간 약한 정적 안정($C_{m_\alpha} \approx -0.05 \sim -0.15\text{ rad}^{-1}$), **$\alpha_{\text{pb}} \approx 14^\circ\text{–}15^\circ$에서 외측 날개 박리 및 전연 와류 붕괴로 급격한 피치업(Pitch-Break)** 발생.
- **최소 유해항력 ($C_{D_0}$)**: 실풍동 $\approx 0.015$ (천이 고정 기준).
- **횡·방향 미계수**: 상반각 효과 $C_{l_\beta} \approx -0.06 \sim -0.10\text{ rad}^{-1}$ (후퇴각 유도), 무미익 특성상 방향 안정성 $C_{n_\beta} \approx +0.01 \sim +0.03\text{ rad}^{-1}$ (매우 작음 → 추력편향/스플릿 드래그 러더 필수).
- **VLM 한계 명시 (`DEC-093`)**: MIT AVL 3.52는 포텐셜 유동 기반 선형 와류격자법(VLM)이므로 **부착유동 선형 영역($\alpha \le 10^\circ$)**에서는 $C_{L_\alpha}, C_{m_\alpha}, X_{np}$를 높은 정밀도로 예측하지만, **$\alpha > 14^\circ$의 비선형 전연 와류 양력(Vortex Lift) 및 피치브레이크**는 포착할 수 없으므로 6-DoF 모델에서 실속/와류 블렌딩 보정이 필수적이다.

## Isometric(3/4 사선) 근거 사진 및 AVL BODY 갱신 이력
- **근거 사진 (`ref_photo.jpg`)**: NASA/USAF Public Domain Proxy — *Boeing X-45A UCAV in flight* (`https://upload.wikimedia.org/wikipedia/commons/b/b1/Boeing_X-45A_UCAV.jpg`, 우상방 3/4 항공 사선, SACCON 53° 무미익 람다 UCAV 형상 대조용)
- **AVL `BODY` & 내장 플롯**: `cca_saccon_avl_body.dat` (X축 0~1.06 m 풍동 스케일, YZ 원형 단면 최대반경 0.032 m), `avl_geom_iso.ps` (`OPER->G->V 55 22 -> H`)

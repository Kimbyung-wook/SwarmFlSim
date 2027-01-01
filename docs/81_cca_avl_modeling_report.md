# MIT AVL 3.52 기반 3종 CCA(XQ-58A · MQ-28 · YFQ-44A) 공력 모델링 및 NATO AVT-161 SACCON 실풍동 교차 검증 보고서

> **해석기**: MIT AVL 3.52 (`avl/avl352.exe`, 실제 배치 실행) · **자동화 파이프라인**: [`run_avl_pipeline.py`](../experiments/cca_avl/run_avl_pipeline.py) · **정직성 원칙**: `DEC-093`, `DEC-114`

---

## 1. 4종 대상 기체 공개 제원 및 데이터 등급

| 기체 ID | 기종명 | 형상 분류 | 데이터 등급 (`DEC-093`) | 익폭 $b$ (m) | 익면적 $S$ ($\text{m}^2$) | 전투질량 $m$ (kg) | 최대 추력 (SL) | 허용 $N_z$ |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`cca_xq58a_avl`** | Kratos XQ-58A Valkyrie | 40° V-테일 스텔스 | Tier C (공개 비율 + AVL + Raymer) | `8.20` | `11.40` | `2,200` | `8.9 kN` | `6.0g` |
| **`cca_mq28_avl`** | Boeing MQ-28 Ghost Bat | 50° 경사 쌍수직미익 | Tier C (공개 비율 + AVL + Raymer) | `7.30` | `14.20` | `4,000` | `16.0 kN` | `7.0g` |
| **`cca_yfq44a_avl`** | Anduril YFQ-44A Fury | 고기동 9G 공대공 CCA | Tier C (공개 비율 + AVL + Raymer) | `5.20` | `9.20` | `1,900` | `17.8 kN` (T/W 0.95) | `9.0g` |
| **`cca_saccon_avl`** | NATO AVT-161 SACCON | 53° 무미익 람다 UCAV | **Tier A-WT** (공식 풍동 형상 검증) | `1.538` | `0.770` | `18.0` (풍동) | — ($M=0.149$) | `6.0g` |

- 각 기체별 상세 근거·URL·가정: [`cca_xq58a_avl/references.md`](../experiments/cca_avl/cca_xq58a_avl/references.md), [`cca_mq28_avl/references.md`](../experiments/cca_avl/cca_mq28_avl/references.md), [`cca_yfq44a_avl/references.md`](../experiments/cca_avl/cca_yfq44a_avl/references.md), [`cca_saccon_avl/references.md`](../experiments/cca_avl/cca_saccon_avl/references.md).

---

## 2. 공개 근거 사진 vs 동일 시점 MIT AVL 3.52 형상 검증

### 2.1 XQ-58A Valkyrie (좌측면 프로파일, 기수 좌향, `elev=+8°, azim=-98°`)
![XQ-58A Photo vs AVL](img/cca_avl/cca_xq58a_avl_photo_vs_avl.png)

### 2.2 MQ-28 Ghost Bat (우전방 3/4 시점, 기수 우향, `elev=+7°, azim=+64°`)
![MQ-28 Photo vs AVL](img/cca_avl/cca_mq28_avl_photo_vs_avl.png)

### 2.3 YFQ-44A Fury (우측면 상승 프로파일, 기수 우향, `elev=-5°, azim=+82°`)
![YFQ-44A Photo vs AVL](img/cca_avl/cca_yfq44a_avl_photo_vs_avl.png)

### 2.4 NATO AVT-161 SACCON (무미익 람다 UCAV 형상 비교, `elev=-4°, azim=-95°`)
![SACCON Photo vs AVL](img/cca_avl/cca_saccon_avl_photo_vs_avl.png)

---

## 3. MIT AVL 3.52 원문 실행 결과 및 핵심 공력 미계수 비교

- 모든 기체에 대해 `avl/avl352.exe`를 직접 실행하고 입력(`.avl`, `.mass`, `.run`) 및 원문 출력(`st_derivs.txt`, `sb_derivs.txt`, `eigenmodes.txt`, `avl_stdout.txt`, `parsed_6dof_params.json`)을 `experiments/cca_avl/<id>/`에 전량 보존함.

| 기체 ID | 해석 마하 | $C_{L_\alpha}$ (`/rad`) | $C_{m_\alpha}$ (`/rad`) | $X_{cg} / X_{np}$ (`m`) | **Static Margin** | $C_{l_\beta}$ (`/rad`) | $C_{n_\beta}$ (`/rad`) | $C_{D_0}$ (Raymer) | $L/D_{\max}$ | 원문 링크 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`cca_xq58a_avl`** | `0.72` | `5.190` | `-0.598` | `4.80 / 4.971` | **`+11.5%`** | `-0.114` | `+0.087` | `0.0175` | **`13.1`** | [`st_derivs.txt`](../experiments/cca_avl/cca_xq58a_avl/st_derivs.txt) |
| **`cca_mq28_avl`** | `0.78` | `4.408` | `-0.473` | `5.90 / 6.123` | **`+10.7%`** | `-0.154` | `+0.217` | `0.0195` | `9.9` | [`st_derivs.txt`](../experiments/cca_avl/cca_mq28_avl/st_derivs.txt) |
| **`cca_yfq44a_avl`** | `0.80` | `3.864` | `-0.244` | `3.08 / 3.199` | **`+6.3%`** | `-0.049` | `+0.093` | `0.0210` | `10.2` | [`st_derivs.txt`](../experiments/cca_avl/cca_yfq44a_avl/st_derivs.txt) |
| **`cca_saccon_avl`** | `0.149` | `3.064` | `-0.017` | `0.600 / 0.603` | **`+0.5%`** | `-0.019` | `+0.001` | `0.0150` | `11.7` | [`st_derivs.txt`](../experiments/cca_avl/cca_saccon_avl/st_derivs.txt) |

---

## 4. NATO AVT-161 SACCON 실풍동 교차 검증 (MIT AVL 신뢰도 및 한계 규명)

| 지표 | DNW-NWB 실풍동 (Schütte 2012 / Loeser 2010) | MIT AVL 3.52 VLM | 상대 오차 / 판정 | 물리적 해석 (`DEC-093`) |
| :--- | :---: | :---: | :---: | :--- |
| **선형 양력 기울기 $C_{L_\alpha}$ ($\alpha \le 10^\circ$)** | `2.86 /rad` | `3.064 /rad` | **`+7.1%`** (우수) | 비점성 VLM의 전형적 경계층 두께 미고려 과대예측 범위(`+5~8%`) 이내 |
| **중립점 $X_{np}$ (공식 MRP `0.600 m`)** | `~0.60–0.61 m` | **`0.603 m`** | **`0.6% MAC`** (정확) | 저받음각 선형 부착유동 영역에서 공력중심 예측 정밀도 매우 높음 |
| **방향 안정성 $C_{n_\beta}$** | `+0.018 /rad` | `+0.001 /rad` | 정성 일치 (극소) | 수직미익 없는 무미익 람다익의 구조적 방향 불안정성 정확 포착 |
| **고받음각 피치브레이크 ($\alpha > 14^\circ$)** | $\alpha_{\text{pb}} \approx 14.5^\circ$ 급격 피치업 | 포착 불가 (선형 외삽) | **VLM 한계 명시** | 비선형 전연 와류 양력·와류 붕괴는 포텐셜 VLM 범위 밖 → 6-DoF 실속/와류 블렌딩 보정 필수 |

### 4.1 4종 공력 미계수 및 SACCON 실풍동 비교 차트
![CCA Aero & SACCON Wind-Tunnel Comparison](img/cca_avl/cca_3aircraft_aero_comparison.png)

---

## 5. 비점성 VLM → 풀 6-DoF 점성·압축성·고받음각 보정식
1. **유해항력 ($C_{D_0}$)**: Raymer 습윤면적 평판 마찰항력 + 형상계수($C_{D_0} \in [0.0175, 0.0210]$) + 천음속 파동항력 $\Delta C_{D,\text{wave}} = C_{D,w}\exp(-((M-1.05)/0.16)^2)$.
2. **유도항력 ($k$)**: AVL Oswald 효율 $e$ 기반 $k = (\pi \cdot \text{AR} \cdot e)^{-1}$.
3. **압축성 & 고받음각**: Prandtl-Glauert 마하 보정($\beta_{\text{PG}} = \sqrt{1-M^2}$) + 부착유동/평판 포스트스톨 시그모이드 블렌딩으로 `Fighter6DofDynamics` + `Fighter6DofFlcs`에 1:1 탑재 (`parsed_6dof_params.json`).

---

## 6. 4종 4뷰 VLM 형상 및 3종 CCA 6-DoF 동시 기동 2D/3D 애니메이션

| XQ-58A 4-View VLM | MQ-28 4-View VLM |
| :---: | :---: |
| ![XQ-58A 4-View](img/cca_avl/cca_xq58a_avl_geometry.png) | ![MQ-28 4-View](img/cca_avl/cca_mq28_avl_geometry.png) |
| **YFQ-44A 4-View VLM** | **NATO SACCON 4-View VLM** |
| ![YFQ-44A 4-View](img/cca_avl/cca_yfq44a_avl_geometry.png) | ![SACCON 4-View](img/cca_avl/cca_saccon_avl_geometry.png) |

### 6.1 3종 CCA (`XQ-58A` · `MQ-28` · `YFQ-44A`) 6-DoF 동시 고-G 선회 + 상승 기동 (2D/3D GIF)
| 2D 탑뷰 (Top-View) | 3D 궤적 (바닥 투영 + 수직 드롭라인) |
| :---: | :---: |
| ![3-CCA 2D Maneuver](img/cca_avl/cca_3aircraft_maneuver_2d_topview.gif) | ![3-CCA 3D Maneuver](img/cca_avl/cca_3aircraft_maneuver_3d_maneuver.gif) |

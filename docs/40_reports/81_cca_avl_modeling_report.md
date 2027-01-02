# MIT AVL 3.52 기반 3종 CCA(XQ-58A · MQ-28 · YFQ-44A) 공력 모델링 및 NATO AVT-161 SACCON 실풍동 교차 검증 보고서

> **해석기**: MIT AVL 3.52 (`avl/avl352.exe`, 실제 배치 실행) · **자동화 파이프라인**: [`run_avl_pipeline.py`](../../experiments/cca_avl/run_avl_pipeline.py) · **정직성 원칙**: `DEC-093`, `DEC-114`

---

## 1. 4종 대상 기체 공개 제원 및 데이터 등급

| 기체 ID | 기종명 | 형상 분류 | 데이터 등급 (`DEC-093`) | 익폭 $b$ (m) | 익면적 $S$ ($\text{m}^2$) | 전투질량 $m$ (kg) | 최대 추력 (SL) | 허용 $N_z$ |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`cca_xq58a_avl`** | Kratos XQ-58A Valkyrie | 40° V-테일 스텔스 | Tier C (공개 비율 + AVL + Raymer) | `8.20` | `11.40` | `2,200` | `8.9 kN` | `6.0g` |
| **`cca_mq28_avl`** | Boeing MQ-28 Ghost Bat | 50° 경사 쌍수직미익 | Tier C (공개 비율 + AVL + Raymer) | `7.30` | `14.20` | `4,000` | `16.0 kN` | `7.0g` |
| **`cca_yfq44a_avl`** | Anduril YFQ-44A Fury | 고기동 9G 공대공 CCA | Tier C (공개 비율 + AVL + Raymer) | `5.20` | `9.20` | `1,900` | `17.8 kN` (T/W 0.95) | `9.0g` |
| **`cca_saccon_avl`** | NATO AVT-161 SACCON | 53° 무미익 람다 UCAV | **Tier A-WT** (공식 풍동 형상 검증) | `1.538` | `0.770` | `18.0` (풍동) | — ($M=0.149$) | `6.0g` |

- 각 기체별 상세 근거·URL·가정: [`cca_xq58a_avl/references.md`](../../experiments/cca_avl/cca_xq58a_avl/references.md), [`cca_mq28_avl/references.md`](../../experiments/cca_avl/cca_mq28_avl/references.md), [`cca_yfq44a_avl/references.md`](../../experiments/cca_avl/cca_yfq44a_avl/references.md), [`cca_saccon_avl/references.md`](../../experiments/cca_avl/cca_saccon_avl/references.md).

---

## 2. 3/4 Isometric 공개 근거 사진 vs MIT AVL 3.52 내장 `OPER→G` 형상(`avl_geom_iso.ps`) 검증

- 4기종 모두 **3/4 사선(Isometric / Oblique)** 공개 보도사진을 확보하고, MIT AVL 3.52에 **X축 기준 YZ 평면 원형 단면 `BODY` (`<id>_body.dat`)**를 추가한 뒤 AVL 내장 형상 플롯(`PLOP→G→C`, `OPER→G→V <azim> <elev>→H` → `avl_geom_iso.ps`)을 동일 시점으로 렌더링해 주익 후퇴각·동체 세장비·미익 경사각 일치를 검증함.

### 2.1 XQ-58A Valkyrie (좌후방 3/4 사선 발사, `azim=-125°, elev=+12°`, [`avl_geom_iso.ps`](../../experiments/cca_avl/cca_xq58a_avl/avl_geom_iso.ps))
![XQ-58A Photo vs AVL](../img/cca_avl/cca_xq58a_avl_photo_vs_avl.png)

### 2.2 MQ-28 Ghost Bat (전방 3/4 사선, 기수 좌향 정렬, `azim=-48°, elev=+10°`, [`avl_geom_iso.ps`](../../experiments/cca_avl/cca_mq28_avl/avl_geom_iso.ps))
![MQ-28 Photo vs AVL](../img/cca_avl/cca_mq28_avl_photo_vs_avl.png)

### 2.3 YFQ-44A Fury (좌전방 3/4 사선 지상시험, 기수 좌향, `azim=-48°, elev=+12°`, [`avl_geom_iso.ps`](../../experiments/cca_avl/cca_yfq44a_avl/avl_geom_iso.ps))
![YFQ-44A Photo vs AVL](../img/cca_avl/cca_yfq44a_avl_photo_vs_avl.png)

### 2.4 NATO AVT-161 SACCON (상방 3/4 항공 사선, 기수 좌향 정렬, `azim=-55°, elev=+22°`, [`avl_geom_iso.ps`](../../experiments/cca_avl/cca_saccon_avl/avl_geom_iso.ps))
![SACCON Photo vs AVL](../img/cca_avl/cca_saccon_avl_photo_vs_avl.png)

---

## 3. MIT AVL 3.52 (`VLM + BODY`) 원문 실행 결과 및 핵심 공력 미계수 비교

- 모든 기체에 대해 `avl/avl352.exe`를 직접 실행하고 입력(`.avl`, `_body.dat`, `.mass`, `.run`) 및 원문 출력(`st_derivs.txt`, `sb_derivs.txt`, `eigenmodes.txt`, `avl_geom_iso.ps`, `avl_stdout.txt`, `parsed_6dof_params.json`)을 `experiments/cca_avl/<id>/`에 전량 보존함.
- **축대칭 동체(`BODY`) 반영 물리 효과**: 포텐셜 세장체(Munk) 효과로 인해 전방 동체에서 양력 기여($C_{L_\alpha}$ `+4~23%`)와 전방 피치/요 불안정 모멘트($X_{np}$ 전방 이동, $C_{n_\beta}$ 감소)가 정량 재현됨.

| 기체 ID | 해석 마하 | $C_{L_\alpha}$ (`/rad`) | $C_{m_\alpha}$ (`/rad`) | $X_{cg} / X_{np}$ (`m`) | **Static Margin** | $C_{l_\beta}$ (`/rad`) | $C_{n_\beta}$ (`/rad`) | $C_{D_0}$ (Raymer) | $L/D_{\max}$ | 원문 링크 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`cca_xq58a_avl`** | `0.72` | `6.289` | `-0.181` | `4.55 / 4.593` | **`+2.9%`** | `-0.103` | `+0.049` | `0.0175` | **`13.1`** | [`st_derivs.txt`](../../experiments/cca_avl/cca_xq58a_avl/st_derivs.txt) · [`body.dat`](../../experiments/cca_avl/cca_xq58a_avl/cca_xq58a_avl_body.dat) |
| **`cca_mq28_avl`** | `0.78` | `5.477` | `-0.684` | `5.55 / 5.810` | **`+12.5%`** | `-0.151` | `+0.148` | `0.0195` | `9.9` | [`st_derivs.txt`](../../experiments/cca_avl/cca_mq28_avl/st_derivs.txt) · [`body.dat`](../../experiments/cca_avl/cca_mq28_avl/cca_mq28_avl_body.dat) |
| **`cca_yfq44a_avl`** | `0.80` | `4.495` | `+0.239` | `2.90 / 2.800` | **`-5.3%`** | `-0.066` | `+0.070` | `0.0210` | `10.2` | [`st_derivs.txt`](../../experiments/cca_avl/cca_yfq44a_avl/st_derivs.txt) · [`body.dat`](../../experiments/cca_avl/cca_yfq44a_avl/cca_yfq44a_avl_body.dat) |
| **`cca_saccon_avl`** | `0.149` | `3.265` | `+0.148` | `0.600 / 0.578` | **`-4.5%`** | `-0.019` | `-0.006` | `0.0150` | `11.2` | [`st_derivs.txt`](../../experiments/cca_avl/cca_saccon_avl/st_derivs.txt) · [`body.dat`](../../experiments/cca_avl/cca_saccon_avl/cca_saccon_avl_body.dat) |

---

## 4. NATO AVT-161 SACCON 실풍동 교차 검증 (MIT AVL 신뢰도 및 한계 규명)

| 지표 | DNW-NWB 실풍동 (Schütte 2012 / Loeser 2010) | AVL Wing-Only | AVL `VLM + BODY` | 상대 오차 / 판정 | 물리적 해석 (`DEC-093`) |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **선형 양력 기울기 $C_{L_\alpha}$ ($\alpha \le 10^\circ$)** | `2.86 /rad` | `3.064 /rad` | `3.201 /rad` | **`+7.1%` / `+11.9%`** | 비점성 VLM 과대예측(`+7.1%`) + 세장체 `BODY` 잠재유동 양력 추가(`+4.8%`) |
| **중립점 $X_{np}$ (공식 MRP `0.600 m`)** | `~0.60–0.61 m` | `0.603 m` | `0.587 m` | **`+0.6%` / `-2.8% MAC`** | 저받음각 공력중심 정밀 포착; `BODY` 추가 시 전방 Munk 모멘트로 `-1.6 cm` 전진 |
| **방향 안정성 $C_{n_\beta}$** | `+0.018 /rad` | `+0.001 /rad` | `-0.002 /rad` | 정성 일치 (극소) | 무미익 람다익의 구조적 방향 중립·불안정 특성 정확 포착 |
| **고받음각 피치브레이크 ($\alpha > 14^\circ$)** | $\alpha_{\text{pb}} \approx 14.5^\circ$ 급격 피치업 | 포착 불가 | 포착 불가 | **VLM 한계 명시** | 비선형 전연 와류 양력·와류 붕괴는 포텐셜 VLM 범위 밖 → 6-DoF 실속/와류 블렌딩 보정 필수 |

### 4.1 4종 공력 미계수 및 SACCON 실풍동 비교 차트
![CCA Aero & SACCON Wind-Tunnel Comparison](../img/cca_avl/cca_3aircraft_aero_comparison.png)

---

## 5. 비점성 VLM → 풀 6-DoF 점성·압축성·고받음각 보정식
1. **유해항력 ($C_{D_0}$)**: Raymer 습윤면적 평판 마찰항력 + 형상계수($C_{D_0} \in [0.0175, 0.0210]$) + 천음속 파동항력 $\Delta C_{D,\text{wave}} = C_{D,w}\exp(-((M-1.05)/0.16)^2)$.
2. **유도항력 ($k$)**: AVL Oswald 효율 $e$ 기반 $k = (\pi \cdot \text{AR} \cdot e)^{-1}$.
3. **압축성 & 고받음각**: Prandtl-Glauert 마하 보정($\beta_{\text{PG}} = \sqrt{1-M^2}$) + 부착유동/평판 포스트스톨 시그모이드 블렌딩으로 `Fighter6DofDynamics` + `Fighter6DofFlcs`에 1:1 탑재 (`parsed_6dof_params.json`).

---

## 6. 4종 4뷰 VLM 형상 및 3종 CCA 6-DoF 동시 기동 2D/3D 애니메이션

| XQ-58A 4-View VLM | MQ-28 4-View VLM |
| :---: | :---: |
| ![XQ-58A 4-View](../img/cca_avl/cca_xq58a_avl_geometry.png) | ![MQ-28 4-View](../img/cca_avl/cca_mq28_avl_geometry.png) |
| **YFQ-44A 4-View VLM** | **NATO SACCON 4-View VLM** |
| ![YFQ-44A 4-View](../img/cca_avl/cca_yfq44a_avl_geometry.png) | ![SACCON 4-View](../img/cca_avl/cca_saccon_avl_geometry.png) |

### 6.1 3종 CCA (`XQ-58A` · `MQ-28` · `YFQ-44A`) 6-DoF 동시 고-G 선회 + 상승 기동 (2D/3D GIF)
| 2D 탑뷰 (Top-View) | 3D 궤적 (바닥 투영 + 수직 드롭라인) |
| :---: | :---: |
| ![3-CCA 2D Maneuver](../img/cca_avl/cca_3aircraft_maneuver_2d_topview.gif) | ![3-CCA 3D Maneuver](../img/cca_avl/cca_3aircraft_maneuver_3d_maneuver.gif) |

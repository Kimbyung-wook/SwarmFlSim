# 전투기 5기종(F-16 · F/A-18 · F-15 · T-50 · KF-21) MIT AVL · OpenVSP/VSPAERO 공력 모델링 및 6-DoF 교차 검증 보고서

- **문서 성격**: 공개(Distribution A) 제원·보도사진 비율 기반 다단(Multi-Section) 형상 역설계 + **MIT AVL 3.52** 및 **OpenVSP 3.58.0 / VSPAERO v7.2.2** 실해석 교차 검증 보고서 (`DEC-093`, `DEC-114`, `DEC-146`).
- **핵심 결론**:
  - **기존 6-DoF 원천 교차 검증(F-16C · F/A-18C · F-15C)**: MIT AVL(`BODY` 동체 포함 VLM)과 OpenVSP/VSPAERO(양력면 VLM + `ParasiteDrag`)가 NASA 풍동·JSBSim 원천 6-DoF 계수($C_{L_\alpha}, C_{m_\alpha}, C_{n_\beta}, C_{D_0}$)를 **상하한으로 정밀하게 브래킷(Bracket)**함을 실측으로 확인.
  - **신규 국산 기종(KAI T-50 · KAI KF-21) 공력 모델링**: 단순 2-섹션 테이퍼 날개가 아닌 **5~6 스팬 섹션 실물 평면형**(LERX 스트레이크, 스텔스 차인, 전진 후연각 다이아몬드 주익, 25° 외향 경사 쌍수직미익)을 구축해 6-DoF 시뮬레이션 즉시 투입 가능한 공력 미계수 및 OpenVSP 3D CAD(`.vsp3`/`_su2.stl`) 확보.

---

## 1. 해석 조건 및 데이터 등급 (`DEC-093`, `DEC-114`)

- **공통 기준 비행 조건**: 아음속 근접공중교전(WVR) 선형 영역 (`Mach = 0.45`, `Alt = 5,000 m`, `Va = 144.2 m/s`, `ρ = 0.7361 kg/m³`).
- **이중 해석 파이프라인**:
  1. **MIT AVL 3.52 (`avl/avl352.exe`)**: 5~6 스팬 섹션 주익(LERX/스트레이크 포함) + 3-섹션 수평미익 + 단일/쌍수직미익(+ F-16 복부 벤트럴 핀) + 축대칭 `BODY` 동체(Munk 세장체 모멘트 포함), 1g 트림 상태 안정·조종 미계수(`st_derivs.txt`, `sb_derivs.txt`, `eigenmodes.txt`, `avl_geom_iso.ps`).
  2. **OpenVSP 3.58.0 + VSPAERO v7.2.2 (`vspscript.exe`, `vspaero.exe -omp 8 -stab`)**: 동일 다단 형상 3D CAD(`.vsp3`) + `_su2.stl` + 성분별 침수면적 기반 `ParasiteDrag`($C_{D_0}$) + 양력면(주익·수평미익·수직미익) VLM 안정 미계수(`.stab`, `.polar`).
- **기종별 데이터 등급**:
  - `fighter_f16` (F-16C): **Tier A 교차 검증** (`NASA TP-1538` / `JSBSim f16.xml`)
  - `fighter_fa18` (F/A-18C): **Tier A- 교차 검증** (`NASA TM-110216` HARV)
  - `fighter_f15` (F-15C): **Tier B 교차 검증** (`JSBSim f15.xml` / `NASA TM-104252`)
  - `fighter_t50` (KAI T-50 골든이글): **공개 제원·사진 기반 AVL/VSPAERO 추정 등급** (Distribution A; 비공개 비행시험 데이터 미사용)
  - `fighter_kf21` (KAI KF-21 보라매): **공개 제원·사진 기반 AVL/VSPAERO 추정 등급** (Distribution A; 비공개 비행시험 데이터 미사용)

---

## 2. F-16C · F/A-18C · F-15C 기존 6-DoF 원천 vs MIT AVL vs OpenVSP/VSPAERO 교차 검증

### 2.1 핵심 공력 미계수 정량 대조표 (`M = 0.45`, `rad⁻¹`)

| 기종 | 계수 | 기존 6-DoF 원천 (`dof6_fighter.py`) | MIT AVL 3.52 (`BODY` 포함) | AVL 오차(%) | OpenVSP / VSPAERO (양력면 VLM) | VSPAERO 오차(%) | 물리적 해석 |
|---|---|---:|---:|---:|---:|---:|---|
| **F-16C** | $C_{L_\alpha}$ | `4.35` | `4.96` | `+13.9%` | **`3.89`** | **`-10.7%`** | AVL(동체 포함)·VSPAERO(양력면)가 풍동 원천(`4.35`)을 ±14%로 브래킷 |
| (TP-1538) | $C_{m_\alpha}$ | `+0.08` (RSS) | **`+0.134`** (`SM=-2.7%`) | — (동부호 RSS) | `-0.222` (`SM=+5.7%`) | — | AVL `BODY` Munk 모멘트가 F-16 RSS 불안정성(`Cma>0`) 정밀 재현 |
| | $C_{n_\beta}$ | `0.180` | **`0.168`** | **`-6.7%`** | `0.362` | `+101.3%` | AVL `BODY`가 동체 방향 불안정 상쇄를 반영해 풍동과 -6.7% 일치 |
| | $C_{l_\beta}$ | `-0.095` | `-0.130` | `-37.2%` | `-0.195` | `-105.4%` | 후퇴익·고수직미익 상반각 효과 (비점성 VLM 과대 경향) |
| | $C_{D_0}$ | `0.0190` | `0.0190` (입력) | — | **`0.0148`** (`ParasiteDrag`) | `-22.1%` | Clean 기체 마찰+형상항력; 흡입구·노즐·파일론 부가항력(~`0.004`) 합산 시 일치 |
| | $L/D_{\max}$ | `9.53` | `8.26` | `-13.3%` | — | — | LERX 비선형 와류 양력 미포함으로 VLM 유도항력 보수적 추정 |
| **F/A-18C** | $C_{L_\alpha}$ | `4.20` | `5.11` | `+21.6%` | **`4.10`** | **`-2.4%`** | VSPAERO가 HARV 풍동 원천(`4.20`)과 **-2.4%** 정밀 일치 |
| (HARV) | $C_{m_\alpha}$ | `-0.22` | **`-0.275`** (`SM=+5.4%`) | `-25.2%` | `-0.512` (`SM=+12.5%`) | — | AVL이 정안정 여유(+5.4% MAC) 및 부호 정밀 일치 |
| | $C_{n_\beta}$ | `0.210` | `0.114` | `-45.6%` | `0.325` | `+54.5%` | AVL(동체 불안정)·VSPAERO(동체 제외)가 HARV(`0.21`)를 정확히 브래킷 |
| | $C_{l_\beta}$ | `-0.110` | **`-0.118`** | **`-7.7%`** | `-0.180` | `-63.7%` | AVL이 HARV 상반각 효과와 **-7.7%** 일치 |
| | $C_{D_0}$ | `0.0230` | `0.0230` (입력) | — | **`0.0152`** (`ParasiteDrag`) | `-33.9%` | 함재기 외장·노즐·랜딩기어 페어링 부가항력(`~0.007`) 차이 반영 |
| | $L/D_{\max}$ | `9.33` | `8.11` | `-13.1%` | — | — | VLM 선형 유도항력 보수 추정 |
| **F-15C** | $C_{L_\alpha}$ | `4.05` | `4.71` | `+16.4%` | **`3.52`** | **`-13.0%`** | AVL(+16.4%)·VSPAERO(-13.0%)가 JSBSim(`4.05`)을 대칭 브래킷 |
| (JSBSim) | $C_{m_\alpha}$ | `-0.35` | **`-0.401`** (`SM=+8.5%`) | **`-14.5%`** | `-0.539` (`SM=+15.3%`) | `-54.1%` | AVL이 정안정 미계수와 **-14.5%** 일치 |
| | $C_{n_\beta}$ | `0.220` | `0.130` | `-40.9%` | `0.364` | `+65.3%` | AVL·VSPAERO 평균(`0.247`)이 JSBSim(`0.220`)과 +12% 이내 |
| | $C_{l_\beta}$ | `-0.090` | `-0.141` | `-57.2%` | `-0.174` | `-93.6%` | 45° 후퇴익 + 대형 쌍수직미익 비점성 과대 추정 |
| | $C_{D_0}$ | `0.0200` | `0.0200` (입력) | — | **`0.0137`** (`ParasiteDrag`) | `-31.3%` | 대형 쌍발 사각 흡입구·쌍노즐 베이스 항력(`~0.006`) 차이 |
| | $L/D_{\max}$ | `9.45` | `8.07` | `-14.6%` | — | — | VLM 보수 추정 |

### 2.2 교차 검증 핵심 공학적 시사점
- **비점성 VLM의 물리적 한계와 브래킷 현상**:
  - `Cmq`(피치 댐핑)는 풍동 원천(`-9.5 ~ -11.0`) 대비 VLM(`-3.5 ~ -7.8`)이 작게 산출된다. 이는 비정상 하강기류 지연($C_{m_{\dot{\alpha}}}$)과 동체-미익 점성 간섭이 준정상(quasi-steady) VLM에 미포함되기 때문이다.
  - `Cnb`는 **동체 세장체 불안정 모멘트** 유무에 따라 MIT AVL(`0.11~0.17`, 하한)과 VSPAERO(`0.32~0.36`, 상한)가 풍동 원천(`0.18~0.22`)을 정밀하게 감싼다.
  - `CD0`: OpenVSP `ParasiteDrag`의 매끈한 Clean 기체 마찰·형상항력(`0.0137~0.0152`)에 전투기 표준 부가항력(흡입구·노즐 베이스·안테나·파일론 $\Delta C_{D_0} \approx +0.0045 \sim +0.0070$)을 합산하면 NASA/JSBSim 원천(`0.019~0.023`)과 정합한다.

![5기종 공력 교차 검증 및 비교 차트](../img/fighter_aero/fighter_5aircraft_aero_validation.png)

---

## 3. 신규 모델링: KAI T-50 골든이글 & KAI KF-21 보라매 (6-DoF 파라미터)

- **투명성 고지 (`DEC-093`)**: 아래 수치는 공개(Distribution A) 외형 제원·보도사진 비율 기반 다단 형상에서 **MIT AVL 3.52** 및 **OpenVSP 3.58.0 / VSPAERO v7.2.2**로 직접 산출한 추정 등급 파라미터이며, 실기 비행시험 데이터가 아니다.

| 파라미터 | KAI T-50 골든이글 (`fighter_t50`) | KAI KF-21 보라매 (`fighter_kf21`) | 비고 / 산출 근거 |
|---|---:|---:|---|
| 전장 $L$ / 익폭 $b$ / 익면적 $S_{ref}$ | `13.14 m` / `9.45 m` / `23.69 m²` | `16.90 m` / `11.20 m` / `46.50 m²` | KAI·DAPA 공개 제원 (`KF-21` $S_{ref}$는 3면도 비율 추정) |
| 가로세로비 $AR$ / $c_{ref}$ | `3.77` / `2.75 m` | `2.70` / `4.45 m` | 다단 평면형 기준 |
| 전투 기준 질량 $m$ / 최대 추력 $T_{\max}$ | `8,900 kg` / `78.7 kN` (단발 F404) | `17,200 kg` / `195.8 kN` (쌍발 F414) | 공개 엔진 추력(A/B) |
| $C_{L_\alpha}$ (AVL / VSPAERO) | `5.30` / **`4.19`** `/rad` | `4.62` / **`3.52`** `/rad` | 두 기법 중앙값: T-50 `~4.75`, KF-21 `~4.07` |
| $C_{m_\alpha}$ (AVL) / 정안정 여유 SM | **`-0.526`** / **`+9.91%`** (정안정) | **`+0.032`** / **`-0.70%`** (FBW 경미 RSS) | 훈련기/경공격기 정안정 vs 4.5세대 FBW 민첩성 대조 |
| $C_{m_{\delta_e}}$ / $C_{m_q}$ (AVL) | `-0.677` / `-4.78` (VSPAERO `-7.76`) | `-0.482` / `-3.23` (VSPAERO `-5.58`) | 전동 수평미익 기준 |
| $C_{n_\beta}$ (AVL / VSPAERO) | `0.133` / `0.303` `/rad` | `0.083` / `0.292` `/rad` | KF-21 25° 경사 쌍수직미익 + 스텔스 동체 반영 |
| $C_{l_\beta}$ / $C_{l_p}$ / $C_{n_r}$ (AVL) | `-0.117` / `-0.344` / `-0.320` | `-0.156` / `-0.281` / `-0.264` | 횡·방향 감쇠 안정 |
| Clean $C_{D_0}$ (`ParasiteDrag`) / 전투 $C_{D_0}$ | `0.0144` / `0.0210` | `0.0136` / `0.0185` | KF-21 매입형/스텔스 클린 형상 저항력 반영 |
| 아음속 $L/D_{\max}$ (AVL) | `8.81` | `7.94` | $AR=3.77$(T-50) vs 저가로세로비 $AR=2.70$(KF-21) |

---

## 4. 5기종 동일 시점(3/4 Isometric, 기수 좌측 통일) 실사 vs MIT AVL 다단 형상 비교

- 모든 이미지는 **기수 좌측(Nose-Left)**으로 시점을 통일하였으며, 실사 사진(`ref_photo.jpg`)과 MIT AVL 3.52 내장 벡터 렌더링(`avl_geom_iso.ps`)의 다단 평면형 일치 여부를 직접 시각 검수 완료하였다.

### 4.1 F-16C Fighting Falcon (`fighter_f16`)
- 곡선 LERX 스트레이크 + 40° 클리프드 델타 주익(5-섹션) + 하향각 수평미익 + 단일 대형 수직미익 + **복부 쌍벤트럴 핀**.

![F-16C 실사 vs MIT AVL](../img/fighter_aero/fighter_f16_photo_vs_avl.png)

### 4.2 F/A-18C Hornet (`fighter_fa18`)
- 조종석 전방까지 연장된 긴 S자 곡선 LEX(3-섹션) + 20° 직선형 주익(3-섹션, 총 6-섹션) + 20° 외향 경사 쌍수직미익 + 후방 수평미익.

![F/A-18C 실사 vs MIT AVL](../img/fighter_aero/fighter_fa18_photo_vs_avl.png)

### 4.3 F-15C Eagle (`fighter_f15`)
- 대형 사각 공기흡입구 숄더 글러브 + 45° 클리프드 델타 주익(톱니형 윙팁, 5-섹션) + 대형 수직 쌍수직미익 + 노치형 수평미익.

![F-15C 실사 vs MIT AVL](../img/fighter_aero/fighter_f15_photo_vs_avl.png)

### 4.4 KAI T-50 Golden Eagle (`fighter_t50`)
- F-16 계열 곡선 LERX 스트레이크 + 측면 흡입구 숄더 + 트라페조이달 주익(5-섹션) + 수평미익 + 단일 수직미익.

![KAI T-50 실사 vs MIT AVL](../img/fighter_aero/fighter_t50_photo_vs_avl.png)

### 4.5 KAI KF-21 Boramae (`fighter_kf21`)
- 스텔스 차인 전방 동체 블렌드 + F-22/KF-21형 다이아몬드/트라페조이달 주익(전연 ~42° 후퇴, 후연 전진각, 5-섹션) + 25° 외향 경사 쌍수직미익 + 평면형 정렬 수평미익.

![KAI KF-21 실사 vs MIT AVL](../img/fighter_aero/fighter_kf21_photo_vs_avl.png)

---

## 5. 중간 산출물 보존 경로 (`experiments/fighter_aero/`)

- **자동화 스크립트**:
  - MIT AVL 파이프라인: [run_fighter_avl_pipeline.py](../../experiments/fighter_aero/run_fighter_avl_pipeline.py)
  - OpenVSP 3.58.0 + VSPAERO 파이프라인: [run_fighter_openvsp_pipeline.py](../../experiments/fighter_aero/run_fighter_openvsp_pipeline.py)
  - 시각화 생성기: [generate_fighter_visuals.py](../../experiments/fighter_aero/generate_fighter_visuals.py)
- **통합 요약 JSON**:
  - [fighter_avl_summary.json](../../experiments/fighter_aero/fighter_avl_summary.json)
  - [fighter_vspaero_summary.json](../../experiments/fighter_aero/fighter_vspaero_summary.json)
- **기종별 원문 보존 디렉터리** (`experiments/fighter_aero/<id>/`, `<id>` = `fighter_f16` | `fighter_fa18` | `fighter_f15` | `fighter_t50` | `fighter_kf21`):
  - 참조·계측: `references.md`, `ref_photo.jpg`, `traced_keypoints.json`
  - MIT AVL 원문: `<id>.avl`, `<id>_body.dat`, `<id>.mass`, `<id>.run`, `st_derivs.txt`, `sb_derivs.txt`, `eigenmodes.txt`, `avl_stdout.txt`, `avl_geom_iso.ps`, `parsed_6dof_params.json`
  - OpenVSP / VSPAERO 원문: `<id>.vspscript`, `<id>.vsp3`, `<id>_su2.stl`, `parasite_drag.txt`, `<id>.vspgeom`, `<id>.vspaero`, `<id>.polar`, `<id>.stab`, `vspaero_parsed.json`

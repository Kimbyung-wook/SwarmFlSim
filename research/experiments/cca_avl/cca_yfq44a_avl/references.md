# YFQ-44A Fury (`cca_yfq44a_avl`) 공개 근거자료 및 형상 모델링 가정

> **데이터 등급 (`DEC-093`)**: **Tier C (Public Geometry Tracing + MIT AVL 3.52 Inviscid VLM + Raymer Viscous/Compressibility Correction)** — Anduril/USAF CCA 기밀 세부 제원은 비공개이므로 공개 발표 제원 및 외형 비율에 기반한 공력 해석 모델임을 명시한다.

## 1. 공개 제원 및 출처 (Distribution A)
- **출처**: Anduril Industries / USAF CCA Increment 1 공개 발표, Wikipedia / GlobalMilitary / Drone-Warfare 공개 제원 정리.

| 항목 | 공개 제원 | 모델링 채택값 (SI) | 비고 |
| :--- | :--- | :---: | :--- |
| 전장 ($L$) | ~20 ft (6.1 m) | `6.10 m` | 컴팩트 고기동 전투기형 동체 |
| 익폭 ($b$) | ~17 ft (5.2 m) | `5.20 m` | 소형 저종횡비 고기동 주익 (`~36°` LE 후퇴각) |
| 최대 이륙중량 (MTOW) | ~5,000 lb (2,268 kg) | `2,268 kg` (전투중량 `1,900 kg`) | 경량 공대공 CCA |
| 추진 (단발 터보팬) | Williams FJ44-4M (~4,000 lbf) | `17.8 kN` (SL 최대) | 전투중량 기준 **추중비 T/W ≈ 0.95** |
| 최대 마하 | ~M 0.95 (천음속 근접) | `M_max = 0.95`, 순항 `M = 0.80` | 고기동 공대공 요격·호위 |
| 하중배수 제한 | `+9.0 g / -3.0 g` (`4.5 g` 지속 @ 20k ft) | `nz ∈ [-3.0, +9.0]` | 유인 전투기급 고기동성 |

## 2. AVL 와류격자(VLM) 형상 트레이싱 가정
- **주익**: `S = 9.20 m²`, `b = 5.20 m`, `cbar = 1.88 m`, `AR = 2.94`, 뿌리시위 `2.60 m`, 끝단시위 `0.94 m`, LE 후퇴각 `36°`, 에일러론(`0.70c` 힌지).
- **미익**: 전투기형 수평 스태빌레이터(`x_LE = 4.65 m`, 반폭 `1.45 m`, 시위 `1.05 → 0.45 m`, 전가동 엘리베이터) + 단일 수직미익(`x_LE = 4.45 m`, 높이 `1.35 m`, 시위 `1.25 → 0.50 m`, 러더).
- **동체 등가 패널**: 수직 중심면(`x = 0.6..5.5 m`, 높이 `0.55 m`) 근사.
- **무게중심(CG)**: `x_cg = 2.95 m` (고기동 소형 정적 여유 `SM ≈ 4~8%`, `Ixx=950`, `Iyy=4,800`, `Izz=5,400`, `Ixz=140 kg·m²`).
- **점성/압축성 보정**: Raymer 습윤면적 유해항력($C_{D_0} \approx 0.0210$), Prandtl-Glauert 마하 보정, 고받음각 블렌딩($\alpha_{\text{stall}}=24^\circ$, $C_{L,\max}=1.65$, $n_{z,\max}=9.0g$).

## Isometric(3/4 사선) 근거 사진 및 AVL BODY 갱신 이력
- **근거 사진 (`ref_photo.jpg`)**: USAF Public Domain — *Anduril YFQ-44A Fury Ground Test* (`https://upload.wikimedia.org/wikipedia/commons/d/da/YFQ-44_ground_test.jpg`, 좌전방 3/4 사선)
- **AVL `BODY` & 내장 플롯**: `cca_yfq44a_avl_body.dat` (X축 0~6.10 m, YZ 원형 단면 최대반경 0.34 m), `avl_geom_iso.ps` (`OPER->G->V -48 12 -> H`)

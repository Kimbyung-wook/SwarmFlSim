# MQ-28 Ghost Bat (`cca_mq28_avl`) 공개 근거자료 및 형상 모델링 가정

> **데이터 등급 (`DEC-093`)**: **Tier C (Public Geometry Tracing + MIT AVL 3.52 Inviscid VLM + Raymer Viscous/Compressibility Correction)** — 실제 Boeing Australia 풍동 데이터는 비공개이므로 공개 제원 및 보도사진 비율 기반 공력 해석 모델임을 명시한다.

## 1. 공개 제원 및 출처 (Distribution A)
- **출처**: Boeing Australia 공식 공개 제원 (`boeing.com`), RAAF Airpower Teaming System 공개 발표, Deagel / Planesizes 공개 데이터베이스.

| 항목 | 공개 제원 | 모델링 채택값 (SI) | 비고 |
| :--- | :--- | :---: | :--- |
| 전장 ($L$) | 11.7 m (38 ft 5 in) | `11.70 m` | 대형 모듈형 노즈 페이로드 베이 |
| 익폭 ($b$) | ~7.3 m (23 ft 11 in, Block 1/2) | `7.30 m` | 고후퇴 람다/사다리꼴 저피탐 주익 (`~38°`) |
| 최대 이륙중량 (MTOW) | ~10,000–12,000 lb (4.5–5.4 t) | `4,800 kg` (전투중량 `4,000 kg`) | 장거리 호위형 대형 CCA |
| 추진 (단발 터보팬) | Williams FJ44 계열 상용 파생 | `16.0 kN` (SL 최대) | 장거리 항속 `> 3,700 km` |
| 최대 마하 | ~M 0.90 (전투기 호위 속도) | `M_max = 0.90`, 순항 `M = 0.78` | 고아음속 호위·센서 플랫폼 |
| 미익 배치 | 경사 쌍수직미익 (Canted Twin Tail) | `55°` 경사 쌍미익 + 수평보조 | 러더베이터/러더 + 주익 플래퍼론/엘리본 |

## 2. AVL 와류격자(VLM) 형상 트레이싱 가정
- **주익**: `S = 14.20 m²`, `b = 7.30 m`, `cbar = 2.08 m`, `AR = 3.75`, 뿌리시위 `2.90 m`, 끝단시위 `0.98 m`, LE 후퇴각 `38°`, 상반각 `1°`, 외측 에일러론(`0.70c` 힌지).
- **경사 쌍수직미익 (Canted Twin Tail, 55°)**: `x_LE = 9.10 m`, `y_root = 0.65 m`, 경사 길이 `2.05 m`, 시위 `1.55 → 0.68 m`, `elevator`(+1.0 대칭) 및 `rudder`(-1.0 차동) 혼합.
- **동체 등가 패널**: 장동체 수직 등가면(`x = 1.0..10.8 m`, 높이 `0.75 m`)으로 측력/요 안정성 반영.
- **무게중심(CG)**: `x_cg = 5.45 m` (정적 여유 `SM ≈ 8~14%`, `Ixx=3,100`, `Iyy=26,500`, `Izz=28,400`, `Ixz=450 kg·m²`).
- **점성/압축성 보정**: Raymer 습윤면적 유해항력($C_{D_0} \approx 0.0195$), Prandtl-Glauert 마하 보정, 고받음각 블렌딩($\alpha_{\text{stall}}=20^\circ$, $C_{L,\max}=1.45$, $n_{z,\max}=7.0g$).

## Isometric(3/4 사선) 근거 사진 및 AVL BODY 갱신 이력
- **근거 사진 (`ref_photo.jpg`)**: USAF/RAAF Public Domain — *MQ-28 Ghost Bat taxi test during Exercise Valiant Shield 2026* (`https://upload.wikimedia.org/wikipedia/commons/9/9a/MQ-28_Ghost_Bat_prepares_to_conduct_a_taxi_test_during_Exercise_Valiant_Shield_2026_at_Rota.jpg`, 우전방 3/4 사선)
- **AVL `BODY` & 내장 플롯**: `cca_mq28_avl_body.dat` (X축 0~11.70 m, YZ 원형 단면 최대반경 0.48 m), `avl_geom_iso.ps` (`OPER->G->V 48 10 -> H`)

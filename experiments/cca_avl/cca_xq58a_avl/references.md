# XQ-58A Valkyrie (`cca_xq58a_avl`) 공개 근거자료 및 형상 모델링 가정

> **데이터 등급 (`DEC-093`)**: **Tier C (Public Geometry Tracing + MIT AVL 3.52 Inviscid VLM + Raymer Viscous/Compressibility Correction)** — 실제 Kratos 풍동 데이터는 비공개이므로 공개(Distribution A) 제원과 보도사진 비율에 기반한 공력 해석 모델임을 명시한다.

## 1. 공개 제원 및 출처 (Distribution A)
- **출처**: Kratos Defense 공개 제원표 (`kratosdefense.com`), Airforce Technology (`airforce-technology.com`), 미 공군 AFRL LCAAT 공개 발표.

| 항목 | 공개 제원 | 모델링 채택값 (SI) | 비고 |
| :--- | :--- | :---: | :--- |
| 전장 ($L$) | 29–30 ft (8.8–9.14 m) | `9.14 m` | 배면 S-덕트 흡입구 + 사다리꼴 스텔스 동체 |
| 익폭 ($b$) | 27 ft (8.2 m) | `8.20 m` | 저피탐 후퇴 주익 (`~34°` LE 후퇴각) |
| 최대 이륙중량 (MTOW) | 6,000 lb (RATO) / 6,500 lb (CTOL) | `2,722 kg` (전투중량 `2,200 kg`) | 50% 내부연료 + 내부무장창 기준 |
| 추진 (단발 터보팬) | 1,850–2,000 lbf | `8.90 kN` (SL 최대) | 아음속 고효율 터보팬 |
| 최대 마하 / 순항 마하 | M 0.85–0.86 / M 0.72 | `M_max = 0.85`, 순항 `M = 0.72` | 고아음속 스텔스 침투/호위 |
| 미익 배치 | 상반각 V-테일 (Ruddervator) | `40°` V-테일 | 엘리베이터(대칭) + 러더(차동) 혼합 제어 |

## 2. AVL 와류격자(VLM) 형상 트레이싱 가정
- **주익**: `S = 11.40 m²`, `b = 8.20 m`, `cbar = 1.48 m`, `AR = 5.90`, 뿌리시위 `2.05 m`, 끝단시위 `0.73 m`, LE 후퇴각 `34°`, 상반각 `2°`, 외측 에일러론(`0.65c` 힌지).
- **V-테일**: `x_LE = 7.20 m`, 반폭 `1.75 m` (`40°` 상반각 -> 수평/수직 투영 동시 확보), 시위 `1.15 → 0.55 m`, 러더베이터(`elevator` 대칭 `+1.0`, `rudder` 차동 `-1.0`).
- **동체 등가 패널**: 수직 중심면 등가 핀(`x = 0.8..8.5 m`, 높이 `0.55 m`)으로 측력/요 안정성 기여 근사.
- **무게중심(CG)**: `x_cg = 4.35 m` (정적 여유 `SM ≈ 8~12%` 목표, `Ixx=1,350`, `Iyy=9,200`, `Izz=10,100`, `Ixz=210 kg·m²`).
- **점성/압축성 보정**: Raymer 습윤면적 평판 마찰항력($C_{D_0} \approx 0.0175$, 아음속 스텔스 매끈한 형상), Prandtl-Glauert 압축성 보정, 고받음각 실속 블렌딩($\alpha_{\text{stall}}=18^\circ$, $C_{L,\max}=1.35$, $n_{z,\max}=6.0g$).

## Isometric(3/4 사선) 근거 사진 및 AVL BODY 갱신 이력
- **근거 사진 (`ref_photo.jpg`)**: USAF Public Domain — *Kratos XQ-58 Valkyrie launches at Eglin AFB, 22 Aug 2023* (`https://upload.wikimedia.org/wikipedia/commons/b/b3/Kratos_XQ-58_Valkyrie_launches_at_Eglin_Air_Force_Base%2C_Florida_%28USA%29%2C_22_August_2023_%28230907-F-GE108-0201%29.JPG`, 좌후방 3/4 사선)
- **AVL `BODY` & 내장 플롯**: `cca_xq58a_avl_body.dat` (X축 0~8.80 m, YZ 원형 단면 최대반경 0.35 m), `avl_geom_iso.ps` (`OPER->G->V -125 12 -> H`)

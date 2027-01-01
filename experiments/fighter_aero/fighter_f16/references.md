# F-16C Fighting Falcon (`fighter_f16`) — 공개 제원 및 참고 출처

- **데이터 등급**: Tier A Baseline Cross-Validation (NASA TP-1538 / JSBSim)
- **Distribution 정책**: Distribution A 공개 제원 및 보도사진 비율 기반 (`DEC-093`, `DEC-114` 준수)

## 1. 공개 기하·질량 제원
| 항목 | 값 | 단위 |
|---|---:|---|
| 전장 $L$ | `15.06` | m |
| 익폭 $b$ | `9.144` | m |
| 기준 익면적 $S_{ref}$ | `27.871` | m^2 |
| 평균공력시위 $c_{ref}$ | `3.4503` | m |
| 전투 기준 질량 $m$ | `9298.6` | kg |
| 최대 추력 $T_{max}$ (A/B) | `129.4` | kN |
| 기준 무게중심 $x_{cg}$ | `7.300` | m (기수 기준) |
| Raymer 아음속 기준 $C_{D0}$ | `0.0190` | - |

## 2. 다단(Multi-Section) 실물 평면형 특징
- Blended forebody LERX strake (x/L=0.22..0.41)
- 40 deg LE sweep clipped-delta main wing (5 spanwise stations)
- Anhedral all-moving horizontal stabilator (3 spanwise stations)
- Single tall swept vertical tail + dorsal spine fairing
- Twin canted ventral strake fins beneath aft fuselage

## 3. 참고 문헌 및 출처
- Nguyen, L. T. et al. (1979), Simulator Study of Stall/Post-Stall Characteristics of a Fighter Airplane With Relaxed Longitudinal Static Stability, NASA TP-1538.
- Stevens, B. L., Lewis, F. L., & Johnson, E. N. (2015), Aircraft Control and Simulation, 3rd ed., Wiley.
- USAF Fact Sheet: F-16 Fighting Falcon (Public Distribution A: L=15.06 m, b=9.144 m, S=27.871 m^2, c=3.4503 m).
- 참조 실사 사진 (Wikimedia Commons): `F-16_June_2008.jpg` — https://commons.wikimedia.org/wiki/File:F-16_June_2008.jpg

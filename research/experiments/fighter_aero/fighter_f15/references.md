# F-15C Eagle (`fighter_f15`) — 공개 제원 및 참고 출처

- **데이터 등급**: Tier B Baseline Cross-Validation (JSBSim f15.xml / NASA TM-104252)
- **Distribution 정책**: Distribution A 공개 제원 및 보도사진 비율 기반 (`DEC-093`, `DEC-114` 준수)

## 1. 공개 기하·질량 제원
| 항목 | 값 | 단위 |
|---|---:|---|
| 전장 $L$ | `19.43` | m |
| 익폭 $b$ | `13.055` | m |
| 기준 익면적 $S_{ref}$ | `56.485` | m^2 |
| 평균공력시위 $c_{ref}$ | `4.8616` | m |
| 전투 기준 질량 $m$ | `16556.0` | kg |
| 최대 추력 $T_{max}$ (A/B) | `209.0` | kN |
| 기준 무게중심 $x_{cg}$ | `9.450` | m (기수 기준) |
| Raymer 아음속 기준 $C_{D0}$ | `0.0200` | - |

## 2. 다단(Multi-Section) 실물 평면형 특징
- Wide rectangular intake shoulder / lifting glove (x/L=0.28..0.38)
- 45 deg LE sweep cropped-delta high-area wing w/ raked wingtip (5 spanwise stations)
- Large twin upright vertical tails on wide twin-engine booms
- Large dogtooth/notched all-moving horizontal stabilators (3 spanwise stations)

## 3. 참고 문헌 및 출처
- JSBSim Open-Source FDM: aircraft/f15/f15.xml (Richard Harrison / NASA wind-tunnel compilation).
- NASA TM-104252 (1992), Flight-Determined Stability and Control Derivatives for the F-15.
- USAF Fact Sheet: F-15 Eagle (Public Distribution A: L=19.43 m, b=13.055 m, S=56.485 m^2, c=4.8616 m).
- 참조 실사 사진 (Wikimedia Commons): `First_production_McDonnell_Douglas_F-15C_in_flight.jpg` — https://commons.wikimedia.org/wiki/File:First_production_McDonnell_Douglas_F-15C_in_flight.jpg

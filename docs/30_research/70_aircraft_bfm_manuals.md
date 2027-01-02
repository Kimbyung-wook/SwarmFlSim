# 타 기체 공개 BFM·기동성 교범 수집 및 다기종 BFM 비교 (`ref/bfm_manuals/`)

- **작성일**: 2026-12-29
- **목적**: `SwarmFlSim`의 다기종 근접공중전(WVR/BFM) 연구(`docs/10_architecture/67_dof5_f16_design.md`, `docs/30_research/68_f16_bfm_wvr_research.md`, `docs/30_research/69_darpa_ace_research.md`)를 위해 **공개 배포 승인(Public Release / Distribution A / NASA NTRS / arXiv)** 자료만 수집·검증하고, F-16·F/A-18·F-15·훈련기(T-38C/T-45C)의 BFM 전술 및 동역학 파라미터 차이를 정리한다.
- **보안·배포 제한 준수**: Distribution C/D/F, FOUO, ITAR, CUI 및 CAC 인증 제한 교범은 일체 다운로드·인용하지 않았으며, 수집된 공개 PDF는 `.gitignore` 대상인 `ref/bfm_manuals/`에만 로컬 보관한다.

---

## 1. 공개 자료 수집 현황 (`ref/bfm_manuals/`) 및 제한 문서 제외 내역

### 1.1 다운로드 및 검증 완료 공개 PDF (4편)

| 파일명 (`ref/bfm_manuals/`) | 대상 기체 / 주제 | 발행 기관 | 공개 근거 (URL) | 크기 | PDF 검증 |
| :--- | :--- | :--- | :--- | :---: | :---: |
| `NASA_TP-1538_F16.pdf` | **F-16** 고받음각 실속·비선형 공력·기체 제원 원전 (Nguyen et al., 1979) | NASA Langley (NTRS `19800005879`) | `https://ntrs.nasa.gov/api/citations/19800005879/downloads/19800005879.pdf` | 9.57 MB | `%PDF-` 정상 |
| `NASA_TM-110216_FA18_HARV.pdf` | **F/A-18 (HARV)** 고받음각 6-DoF 시뮬레이션·제어 모델 (1996) | NASA Langley (NTRS `19960027892`) | `https://ntrs.nasa.gov/api/citations/19960027892/downloads/19960027892.pdf` | 7.75 MB | `%PDF-` 정상 |
| `NASA_CR-1626_Aerial_Combat_Games.pdf` | 공중전 미분게임 이론 (Baron, Chu, Ro, & Kleinman, 1970) | NASA (NTRS `19710007872`) | `https://ntrs.nasa.gov/api/citations/19710007872/downloads/19710007872.pdf` | 1.90 MB | `%PDF-` 정상 |
| `Pope2021_ADT_HRL_F16.pdf` | **F-16** DARPA ADT WVR 규칙·WEZ·계층적 DRL (Pope et al., 2021/2023) | Lockheed Martin / USAF (arXiv `2105.00990`) | `https://arxiv.org/pdf/2105.00990.pdf` | 8.18 MB | `%PDF-` 정상 |

### 1.2 제외 및 미수집 문서 안내

| 문서 | 상태 | 제외 사유 |
| :--- | :---: | :--- |
| **CNATRA P-1289 / P-826** (T-45C ACM/BFM FTI) | **제외 (제한 문서)** | 미 해군 CNATRA 정책 변경으로 공개 `cnatra.navy.mil`에서 내려가고 CAC 인증 SharePoint 포털로 이관됨. 비공식 공유 사이트 미사용. |
| **USAF AETCTTP 11-1** (T-38C IFF) / **AETCMAN 11-251** (T-38C Flying Fundamentals) | **수동 다운로드 안내** | 공식 Public Release("no releasability restrictions") 문서이나 `static.e-publishing.af.mil` WAF가 자동 `curl` 요청에 `HTTP 403` 반환. 필요 시 사용자가 브라우저에서 `www.e-publishing.af.mil`로 직접 내려받아 `ref/bfm_manuals/`에 배치 가능. |
| **AFTTP 3-3 / 제한 NATOPS / TACMAN** (Distribution C/D/F, FOUO, ITAR/CUI) | **전면 제외** | 배포 제한·수출통제 대상 — 다운로드 및 인용 절대 금지. |

---

## 2. 기체별 BFM 및 기동 특성 비교

확보된 NASA 공개 기술보고서(`NASA TP-1538`, `NASA TM-110216`)와 공개 E-M·BFM 문헌(Shaw 1985, 공개 조종사 교차비교 분석)을 종합한 기체별 특성은 다음과 같다.

| 특성 항목 | **F-16 Fighting Falcon** | **F/A-18 Hornet** | **F-15 Eagle** | **T-38C / T-45C** *(훈련기 기준)* |
| :--- | :--- | :--- | :--- | :--- |
| **전투 철학 분류** | **Rate Fighter** (선회율·에너지 유지 특화) | **Radius / Nose-Authority Fighter** (고AOA·좁은 선회반경 특화) | **Energy / Vertical Fighter** (고추력·고속·수직 기동 특화) | 기초 E-M·기하 BFM 훈련기 |
| **선호 선회 구도** | **Two-Circle (Nose-to-Tail)** 지속 선회율전 | **One-Circle (Nose-to-Nose)** 단기 기수 지향전 | **수직 기동 / Boom-and-Zoom** (고속 에너지 우위 유지) | 에너지 손실 민감 — 엄격한 코너속도 관리 |
| **AOA 한계 특성** | FLCS 제한 약 **$25^\circ\text{–}26^\circ$** (`NASA TP-1538` 완화 정안정성·실속 보호) | LERX 와류 기반 **$30^\circ\text{–}50^\circ+$** 제어 가능 (`NASA TM-110216` HARV) | 고속 피치 권한 우수, 극저속 고AOA 기수 지향은 F/A-18 대비 열세 | 보수적 AOA 한계(실속 여유 우선) |
| **구조 하중 한계 ($n_{z,\max}$)** | **$9.0\,g$** (클린 기준) | **$7.5\,g$** (운용 기준, 고AOA 시 공력 제한 우선) | **$9.0\,g$** (클린 기준) | 약 $7.3\,g$ 급 |
| **코너 속도 ($V_c$)** | 약 **$330\text{–}440\ \mathrm{kts}$** ($M\ 0.6\text{–}0.8$, 순간 ~20–22°/s) | 상대적으로 **낮은 $V_c$** (낮은 익면하중·고AOA) | 상대적으로 **높은 $V_c$** (고중량·고속 동압 필요) | 중저속 영역 |
| **에너지($P_s$) 및 추력대중량비** | 높음 — 지속 선회 중 에너지 손실 최소 | 고AOA 기동 시 유도항력("에어브레이크") 급증으로 **에너지 급감 위험** | 매우 높음(쌍발 대형 엔진) — 수직 상승·재가속 우위 | 상대적 저추력 — 에너지 회복 시간 길음 |

---

## 3. 기체 매치업별 OBFM / DBFM / HABFM 핵심 전술

```mermaid
flowchart TD
    MERGE["근접 교차 (Merge / HABFM)"] --> TYPE{"아군 기체 강점"}
    TYPE -->|"Rate 우위 (F-16)"| TWO["Two-Circle Rate Fight 유도<br/>코너속도 유지 · 지속 선회율 극대화"]
    TYPE -->|"Radius/AOA 우위 (F/A-18)"| ONE["One-Circle Fight 유도<br/>고AOA 기수 지향 · 조기 스냅샷"]
    TYPE -->|"Energy/Thrust 우위 (F-15)"| VERT["고속 · 수직 기동(High Yo-Yo / Extension)<br/>저속 선회전 회피 · 에너지 함정 유도"]
    TWO --> OBFM["OBFM 전환 (6시 확보 → 기총/단거리 WEZ)"]
    ONE -->|"조기 타격 성공"| OBFM
    ONE -->|"미명중 · 에너지 고갈"| DBFM["DBFM 전환 (Scissors / 강하 속도 회복)"]
    VERT --> OBFM
```

| 매치업 / 국면 | 공격(OBFM) 핵심 | 방어(DBFM) 핵심 | 중립(HABFM) 핵심 |
| :--- | :--- | :--- | :--- |
| **F-16 vs F/A-18** | F-16은 F/A-18의 1-Circle 함정을 피해 속도를 유지하며 **2-Circle 지속 선회**로 에너지를 소모시킨 뒤 기총/후방 WEZ 진입 | F-16이 저속으로 말리면 즉시 강하/가속으로 코너속도 회복; F/A-18은 적 WEZ 임박 시 고AOA **Break Turn → Scissors**로 오버슈트 유도 | F-16은 2-Circle, F/A-18은 1-Circle 강제 경쟁 |
| **F-16 vs F-15** | F-16은 근접 선회전으로 끌어내 소형 기체·선회율 우위 활용; F-15는 수직 상승·High Yo-Yo로 에너지 우위 유지 | F-15는 근접 저속전 회피 및 최대 추력 이탈(Vertical Extension); F-16은 F-15 하강 공격 시 Break Turn으로 시선각속도 교란 | Merge 직후 수평 Rate(F-16) vs 수직 Energy(F-15) 주도권 경쟁 |
| **F-15 vs F/A-18** | F-15는 고속 유지 + Boom-and-Zoom; F/A-18은 저속 근접전 유도 후 고AOA 기수 지향 | F-15는 저속 강요 시 즉시 이탈·재가속; F/A-18은 F-15 고속 접근 시 타이트한 선회반경으로 교차 유도 | 속도 영역 선택(고속 vs 저속)이 승패 결정 |

---

## 4. `SwarmFlSim` 다기종 WVR/BFM 확장 파라미터 설계

`experiments/wvr_bfm_lab/` 및 향후 본 프로젝트 `5-DoF`(`docs/10_architecture/67_dof5_f16_design.md`)에서 단일 기종(F-16 vs F-16)을 넘어 **이기종 공중전(예: F-16 vs F/A-18, F-16 vs F-15, F-16 vs 가상 적기)**을 모의할 때 기체 프리셋별 차별화해야 할 핵심 파라미터는 다음과 같다.

| 프리셋 (후보) | 기준 모델 | 질량 $m$ / 면적 $S$ | $\alpha_{\max}$ | $n_{\max}$ | $p_{\max}$ | 선호 HABFM / BT 가중치 |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| `f16_jang2012` | F-16 (장세아 2012) | $8{,}272.6\ \mathrm{kg}$ / $27.87\ \mathrm{m}^2$ | $20^\circ\text{–}25^\circ$ | $9.0\,g$ | $200^\circ/\mathrm{s}$ | **Two-Circle** 우선, 코너속도 유지 가중치 높음 |
| `fa18_radius` | F/A-18 (NASA TM-110216 참고) | ~$15{,}000\ \mathrm{kg}$ / $37.16\ \mathrm{m}^2$ | **$35^\circ\text{–}45^\circ$** | $7.5\,g$ | $180^\circ/\mathrm{s}$ | **One-Circle** 우선, 고AOA 유도항력 계수 상향 + 조기 Lead Pursuit 가중 |
| `f15_energy` | F-15 (공개 제원 참고) | ~$20{,}000\ \mathrm{kg}$ / $56.5\ \mathrm{m}^2$ | $25^\circ$ | $9.0\,g$ | $180^\circ/\mathrm{s}$ | **Vertical / High Yo-Yo** 우선, 높은 추력대중량비 및 고속 코너속도 |
| `red_degraded` | 가상 저기동 적기 (장세아 §5.2·5.5) | $8{,}272.6\ \mathrm{kg}$ / $27.87\ \mathrm{m}^2$ | $20^\circ$ | **$6.0\,g$** | **$50^\circ/\mathrm{s}$** | 커리큘럼 1단계(저기동·저롤율) 스파링 적기용 |

- **구현 연계**: 1단계 규칙 기반 BFM(`bfm_pilot.py`)에 기체 특성 플래그(`preferred_circle: "two_circle" | "one_circle" | "vertical"`, `corner_speed_mps`, `max_g`, `max_aoa_deg`)를 파라미터화하면, 동일 BT 코드로 이기종 전술 차이를 재현하고 2단계 RL 커리큘럼의 다양한 상대 기종 풀(Opponent Pool)로 즉시 활용할 수 있다.

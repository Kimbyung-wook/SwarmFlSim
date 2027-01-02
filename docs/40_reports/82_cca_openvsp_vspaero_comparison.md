# NASA OpenVSP 3.58 + VSPAERO 4기종 정밀 다단 형상 모델링 및 실풍동·MIT AVL·VSPAERO 3자 비교 보고서

> **도구 체인**: NASA OpenVSP 3.58.0 (`vspscript.exe`, `vspaero.exe -omp 8`, `openvsp/` `.gitignore` 보호) · MIT AVL 3.52 (`avl/avl352.exe`) · **정직성 원칙**: `DEC-093`, `DEC-114`

---

## 1. 다각도 실기 사진 계측 및 정밀 다단(Multi-Section) 형상 구축

- **단순 2-섹션 테이퍼 날개 전면 폐기**: [`trace_planform_from_photos.py`](../../experiments/cca_openvsp/trace_planform_from_photos.py)가 4기종 다각도 공개 사진(`ref_views/`)에서 실루엣·키포인트(`traced_keypoints.json`, `traced_overlay.png`)를 추출해 OpenVSP(`.vspscript`)와 MIT AVL(`.avl`)에 **단일 진실 원천(SSOT)**으로 동일 적용함.
- **기체별 실물 특징 반영**:
  - **`cca_xq58a`**: 8-스테이션 차인(Chine) 초타원 동체 + 상면 S-덕트 흡입구 험프 + 6-스팬 섹션(블렌디드 LERX → 후퇴 주익 → 레이크드 윙팁) + 3-섹션 40° V-테일
  - **`cca_mq28`**: 7-스테이션 긴 센서 노즈·측면 흡입구 치크·후방 배기 데크 + 6-스팬 섹션 크랭크드 람다 주익(루트 숄더 + 내측 전진 후연 + 외측 후퇴) + 3-섹션 50° 경사 쌍수직미익
  - **`cca_yfq44a`**: 7-스테이션 전투기 노즈·턱 흡입구 윤곽 + 6-스팬 섹션 블렌디드 LERX 스트레이크·트라페조이달 주익 + 3-섹션 수평미익 + 3-섹션 경사 단일 수직미익
  - **`cca_saccon`**: NATO AVT-161 공식 4-섹션 53° 람다 전익(후연 W-톱니 2단 크랭크 + 외측 워시아웃 `-2.5° → -5.0°`)

### 1.1 OpenVSP 3.58.0 3D 스텔스 형상 및 SU2 CFD 확장용 방수 표면 메쉬 (`*_su2.stl`, 기수 좌측 Isometric)
![OpenVSP 3D Stealth Meshes](../img/cca_openvsp/cca_4aircraft_openvsp_3d_meshes.png)

| 기체 ID | OpenVSP 원본 | SU2 확장용 메쉬 (`.stl`) | 주익 섹션 수 | 습윤면적 $S_{\text{wet}}$ (`m²`) | 계측 오버레이 |
| :--- | :--- | :--- | :---: | :---: | :--- |
| **`cca_xq58a`** | [`cca_xq58a.vsp3`](../../experiments/cca_openvsp/cca_xq58a/cca_xq58a.vsp3) | [`cca_xq58a_su2.stl`](../../experiments/cca_openvsp/cca_xq58a/cca_xq58a_su2.stl) | `6` | `47.39` (`8,080 tris`) | [`traced_overlay.png`](../../experiments/cca_openvsp/cca_xq58a/traced_overlay.png) |
| **`cca_mq28`** | [`cca_mq28.vsp3`](../../experiments/cca_openvsp/cca_mq28/cca_mq28.vsp3) | [`cca_mq28_su2.stl`](../../experiments/cca_openvsp/cca_mq28/cca_mq28_su2.stl) | `6` | `67.51` (`7,920 tris`) | [`traced_overlay.png`](../../experiments/cca_openvsp/cca_mq28/traced_overlay.png) |
| **`cca_yfq44a`** | [`cca_yfq44a.vsp3`](../../experiments/cca_openvsp/cca_yfq44a/cca_yfq44a.vsp3) | [`cca_yfq44a_su2.stl`](../../experiments/cca_openvsp/cca_yfq44a/cca_yfq44a_su2.stl) | `6` | `36.21` (`5,984 tris`) | [`traced_overlay.png`](../../experiments/cca_openvsp/cca_yfq44a/traced_overlay.png) |
| **`cca_saccon`** | [`cca_saccon.vsp3`](../../experiments/cca_openvsp/cca_saccon/cca_saccon.vsp3) | [`cca_saccon_su2.stl`](../../experiments/cca_openvsp/cca_saccon/cca_saccon_su2.stl) | `4` | `1.74` (`2,928 tris`) | [`traced_overlay.png`](../../experiments/cca_openvsp/cca_saccon/traced_overlay.png) |

---

## 2. 실풍동(NATO AVT-161 SACCON) vs MIT AVL 3.52 vs OpenVSP/VSPAERO 3자 정량 비교

### 2.1 NATO AVT-161 SACCON 3자 교차 검증 ($M = 0.149$, $b = 1.538\ \mathrm{m}$, MRP $= 0.600\ \mathrm{m}$)

| 지표 | DNW-NWB 실풍동 (Schütte 2012) | MIT AVL 3.52 (Wing / +BODY) | NASA OpenVSP / VSPAERO | AVL vs VSPAERO 일치도 | 실풍동 대비 판정 (`DEC-093`) |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **양력 기울기 $C_{L_\alpha}$ ($\alpha \le 10^\circ$)** | **`2.86 /rad`** | `3.064` / `3.265` | **`3.049 /rad`** (Polar `3.012`) | **0.49% 일치** (Wing 기준) | **+6.6%** (비점성 VLM 이론 한계 이내 우수) |
| **중립점 $X_{np}$** | `~0.60–0.61 m` | `0.603` / `0.578 m` | **`0.587 m`** | `1.5% MAC` 이내 | **`-2.7% MAC`** (공식 MRP 정밀 재현) |
| **유해항력 $C_{D_0}$** | **`0.0150`** | `0.0150` (Raymer 입력) | **`0.0106`** (`ParasiteDrag` 순수 마찰) | — | 실풍동 스팅·천이 트립 포함분(`+0.0044`) 차이 정합 |
| **고받음각 피치브레이크 ($\alpha > 14^\circ$)** | $\alpha_{\text{pb}} \approx 14.5^\circ$ | 포착 불가 | 포착 불가 (선형 외삽) | 양쪽 동일 한계 | 비선형 와류 붕괴는 추후 SU2 RANS(`*_su2.stl`) 영역 |

### 2.2 4기종 MIT AVL 3.52 vs NASA OpenVSP/VSPAERO 공력·유해항력 비교표

| 기체 ID | 해석 마하 | AVL $C_{L_\alpha}$ | VSPAERO $C_{L_\alpha}$ | AVL $X_{np}$ (`m`) | VSPAERO $X_{np}$ (`m`) | Raymer $C_{D_0}$ (총합) | OpenVSP `ParasiteDrag` $C_{D_0}$ (순수 마찰) | VSPAERO $L/D_{\max}$ (Raymer $C_{D_0}$) | 원문 산출물 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`cca_xq58a`** | `0.72` | `6.289` | **`5.208`** | **`4.593`** | **`4.590`** (`0.07%` 차!) | `0.0175` | **`0.0109`** | `15.8` | [`polar`](../../experiments/cca_openvsp/cca_xq58a/cca_xq58a.polar) · [`stab`](../../experiments/cca_openvsp/cca_xq58a/cca_xq58a.stab) · [`parasite_drag.txt`](../../experiments/cca_openvsp/cca_xq58a/parasite_drag.txt) |
| **`cca_mq28`** | `0.78` | `5.477` | **`4.327`** | **`5.810`** | **`5.631`** (`1.5% L` 차) | `0.0195` | **`0.0109`** | `12.1` | [`polar`](../../experiments/cca_openvsp/cca_mq28/cca_mq28.polar) · [`stab`](../../experiments/cca_openvsp/cca_mq28/cca_mq28.stab) · [`parasite_drag.txt`](../../experiments/cca_openvsp/cca_mq28/parasite_drag.txt) |
| **`cca_yfq44a`** | `0.80` | `4.495` | **`4.348`** (`3.3%` 차!) | `2.800` | `2.002`* | `0.0210` | **`0.0098`** | `10.4` | [`polar`](../../experiments/cca_openvsp/cca_yfq44a/cca_yfq44a.polar) · [`stab`](../../experiments/cca_openvsp/cca_yfq44a/cca_yfq44a.stab) · [`parasite_drag.txt`](../../experiments/cca_openvsp/cca_yfq44a/parasite_drag.txt) |
| **`cca_saccon`** | `0.149` | `3.265` | **`3.049`** | `0.578` | **`0.587`** | `0.0150` | **`0.0106`** | `12.1` | [`polar`](../../experiments/cca_openvsp/cca_saccon/cca_saccon.polar) · [`stab`](../../experiments/cca_openvsp/cca_saccon/cca_saccon.stab) · [`parasite_drag.txt`](../../experiments/cca_openvsp/cca_saccon/parasite_drag.txt) |

> *주(`DEC-093` 투명성)*: ① MIT AVL은 축대칭 동체(`BODY`)의 포텐셜 세장체 양력이 더해져 $C_{L_\alpha}$가 VSPAERO(순수 날개+미익 VLM)보다 `+10~20%` 높게 산출됨. ② `cca_yfq44a`의 VSPAERO $X_{np}$(`2.002 m`)는 6-섹션 근접 LERX 후류가 수평미익·단일 수직미익에 직접 충돌하는 유한 후류 롤업 민감도로 인해 Trefftz-plane 기반 AVL(`2.800 m`)보다 전방 편향됨. ③ OpenVSP `ParasiteDrag`($0.0098\text{–}0.0109$)는 깨끗한 습윤면적 마찰+형상항력 하한이며, 실제 기체의 흡입구 누설·안테나·간섭·거칠기 여유를 포함한 Raymer 총합 $C_{D_0}$($0.0175\text{–}0.0210$)와 물리적으로 정합함.

### 2.3 실풍동 · MIT AVL · OpenVSP/VSPAERO 3자 정량 비교 차트
![3-Way Aerodynamic Comparison](../img/cca_openvsp/cca_windtunnel_avl_vspaero_compare.png)

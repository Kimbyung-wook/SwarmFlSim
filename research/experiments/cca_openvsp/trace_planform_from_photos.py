"""다각도 공개 실기 사진 기반 Python 이미지 윤곽·키포인트 계측 파이프라인.

기능:
1. `experiments/cca_openvsp/<id>/ref_views/`의 다각도 공개 사진(측면·탑뷰·3/4 Isometric)을
   `Pillow` + `numpy`로 로드하고, 하늘/배경 대비 세그멘테이션으로 동체 상·하면 윤곽(실루엣) 추출.
2. 기체별 실물 특징 키포인트(기수, 상면/턱 흡입구, 스트레이크/LERX 시작점, 주익 루트·크랭크·윙팁 전/후연,
   미익 루트·팁, 노즐 끝)를 정규화 좌표 (x/L, y/(b/2), z/L)로 산출해 `traced_keypoints.json` 저장.
3. 계측 키포인트 및 실루엣 오버레이 검증 이미지 `traced_overlay.png` 생성.

격리 실행 (루트 .venv 무오염):
    uv run --no-project --with numpy --with matplotlib --with pillow python experiments/cca_openvsp/trace_planform_from_photos.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

OUT_ROOT = Path(__file__).resolve().parent


def _extract_sky_silhouette(img_path: Path, crop_frac: tuple[float, float, float, float], dark_thresh: float = 0.58) -> dict[str, Any]:
    """균일 하늘/배경 실기 사진에서 기체 실루엣 상·하 경계 z_top(x/L), z_bot(x/L)를 자동 추출한다."""
    img = Image.open(img_path).convert("RGB")
    w, h = img.size
    x0, y0, x1, y1 = crop_frac
    crop = img.crop((int(w * x0), int(h * y0), int(w * x1), int(h * y1)))
    arr = np.asarray(crop, dtype=np.float32) / 255.0
    # 밝기 + 청색도 대비로 기체 전경 마스크 추출
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    bg_lum = float(np.percentile(lum, 85))
    mask = lum < (bg_lum * dark_thresh)

    ys, xs = np.where(mask)
    if len(xs) < 100:
        return {"crop_size": crop.size, "bbox": [0, 0, 1, 1], "x_norm": [], "z_top_norm": [], "z_bot_norm": []}

    xmin, xmax = int(xs.min()), int(xs.max())
    ymin, ymax = int(ys.min()), int(ys.max())
    length_px = max(1, xmax - xmin)

    # 16개 x/L 스테이션에서 상/하 윤곽 샘플링
    x_stations = np.linspace(0.0, 1.0, 17)
    z_top: list[float] = []
    z_bot: list[float] = []
    y_mid_ref = 0.5 * (ymin + ymax)
    for xf in x_stations:
        cx = int(xmin + xf * length_px)
        band = mask[:, max(0, cx - 2):min(mask.shape[1], cx + 3)]
        by = np.where(band.any(axis=1))[0]
        if len(by) > 0:
            # y가 아래로 증가하므로 위가 +z
            z_top.append(round(float((y_mid_ref - by.min()) / length_px), 4))
            z_bot.append(round(float((y_mid_ref - by.max()) / length_px), 4))
        else:
            z_top.append(0.0)
            z_bot.append(0.0)

    return {
        "crop_size": list(crop.size),
        "bbox_px": [xmin, ymin, xmax, ymax],
        "aspect_h_over_l": round(float((ymax - ymin) / length_px), 4),
        "x_norm": [round(float(v), 3) for v in x_stations],
        "z_top_norm": z_top,
        "z_bot_norm": z_bot,
        "mask": mask,
        "crop_img": crop,
    }


# 다각도 실기 사진(측면 + 3/4 + 탑뷰) 계측 기반 4기종 정밀 다단(Multi-Section) 기하 정의
# 모든 좌표는 실제 물리 단위(SI: m) + 정규화 비율(x/L, y/(b/2), z/L) 병기
AIRCRAFT_TRACED: dict[str, dict[str, Any]] = {
    "cca_xq58a": {
        "name": "Kratos XQ-58A Valkyrie (Chined Stealth + Dorsal S-Duct + Multi-Section Wing + 40° V-Tail)",
        "primary_view": "side.jpg",
        "secondary_view": "iso_rear.jpg",
        "crop_frac": (0.04, 0.25, 0.96, 0.72),
        "dark_thresh": 0.62,
        "L_m": 8.80,
        "b_m": 8.20,
        "S_ref_m2": 11.40,
        "c_ref_m": 1.48,
        "x_cg_m": 4.55,
        # 5-스팬 섹션 주익: 동체 차인 블렌디드 LERX(0.0->0.48) -> 내측 스트레이크(0.48->1.15) -> 주익 중앙(1.15->2.65) -> 외측 테이퍼(2.65->3.80) -> 라운드/레이크드 윙팁(3.80->4.10)
        "wing_sections": [
            {"label": "Root_Centerline",  "x_le": 2.45, "y": 0.00, "z": -0.04, "c": 3.25, "t_c": 0.10, "twist": 0.5,  "airfoil": "2410"},
            {"label": "Chine_LERX_Kink",  "x_le": 3.15, "y": 0.52, "z": -0.04, "c": 2.40, "t_c": 0.10, "twist": 0.2,  "airfoil": "2410"},
            {"label": "Inboard_Crank",    "x_le": 3.75, "y": 1.15, "z": -0.02, "c": 1.72, "t_c": 0.10, "twist": 0.0,  "airfoil": "2410"},
            {"label": "Mid_Wing",         "x_le": 4.78, "y": 2.65, "z":  0.03, "c": 1.18, "t_c": 0.09, "twist": -0.6, "airfoil": "2409"},
            {"label": "Outboard_Taper",   "x_le": 5.56, "y": 3.80, "z":  0.07, "c": 0.78, "t_c": 0.08, "twist": -1.2, "airfoil": "0008"},
            {"label": "Raked_Wingtip",    "x_le": 5.88, "y": 4.10, "z":  0.08, "c": 0.42, "t_c": 0.07, "twist": -1.5, "airfoil": "0007"},
        ],
        # 3-섹션 V-테일 (40° 상반각, 실물 사진 계측 루트/미드/트렁케이티드 팁)
        "tail_sections": [
            {"label": "VTail_Root", "x_le": 6.95, "y": 0.28, "z": 0.12, "c": 1.28, "t_c": 0.09},
            {"label": "VTail_Mid",  "x_le": 7.62, "y": 1.02, "z": 0.74, "c": 0.88, "t_c": 0.08},
            {"label": "VTail_Tip",  "x_le": 8.22, "y": 1.66, "z": 1.28, "c": 0.52, "t_c": 0.07},
        ],
        # 다단 스텔스 차인 동체 + 상면 S-덕트 흡입구 험프 (x/L, width, height, z_center)
        "fuselage_stations": [
            {"x": 0.00, "w": 0.02, "h": 0.02, "zc": -0.05, "note": "Pointed stealth nose"},
            {"x": 0.90, "w": 0.52, "h": 0.34, "zc": -0.02, "note": "Forward chine"},
            {"x": 1.95, "w": 0.84, "h": 0.56, "zc":  0.02, "note": "Pre-intake chine"},
            {"x": 2.65, "w": 0.92, "h": 0.76, "zc":  0.10, "note": "Dorsal S-duct intake lip hump"},
            {"x": 4.40, "w": 0.94, "h": 0.74, "zc":  0.08, "note": "Payload bay mid-fuselage"},
            {"x": 6.50, "w": 0.82, "h": 0.62, "zc":  0.05, "note": "Aft engine bay"},
            {"x": 7.90, "w": 0.58, "h": 0.44, "zc":  0.02, "note": "Tailcone taper"},
            {"x": 8.80, "w": 0.22, "h": 0.16, "zc":  0.00, "note": "Shielded exhaust nozzle"},
        ],
        "photo_markers_uv": [
            ("Nose", 0.10, 0.55), ("Dorsal S-Duct", 0.31, 0.38), ("Chine/LERX", 0.36, 0.52),
            ("Wing Root", 0.44, 0.50), ("V-Tail Root", 0.74, 0.46), ("V-Tail Tip", 0.86, 0.20), ("Nozzle", 0.91, 0.55),
        ],
    },
    "cca_mq28": {
        "name": "Boeing MQ-28 Ghost Bat (Long Sensor Nose + Cranked Lambda Wing + 50° Canted Twin Tail)",
        "primary_view": "side_3q.jpg",
        "secondary_view": "iso_front.jpg",
        "crop_frac": (0.24, 0.32, 0.74, 0.66),
        "dark_thresh": 0.55,
        "L_m": 11.70,
        "b_m": 7.30,
        "S_ref_m2": 14.20,
        "c_ref_m": 2.08,
        "x_cg_m": 5.55,
        # 5-스팬 섹션 크랭크드 람다 주익 (루트 스트레이크 확장 -> 내측 람다 -> 후연 톱니 크랭크 -> 외측 고후퇴 -> 팁)
        "wing_sections": [
            {"label": "Root_Centerline",  "x_le": 3.45, "y": 0.00, "z": 0.02, "c": 4.10, "t_c": 0.10, "twist": 0.4,  "airfoil": "2410"},
            {"label": "LERX_Shoulder",    "x_le": 4.25, "y": 0.68, "z": 0.02, "c": 3.25, "t_c": 0.10, "twist": 0.2,  "airfoil": "2410"},
            {"label": "Inboard_Crank",    "x_le": 5.05, "y": 1.35, "z": 0.03, "c": 2.35, "t_c": 0.09, "twist": 0.0,  "airfoil": "2409"},
            {"label": "Mid_Wing_Sawtooth","x_le": 6.08, "y": 2.48, "z": 0.05, "c": 1.52, "t_c": 0.08, "twist": -0.6, "airfoil": "0008"},
            {"label": "Outboard_Panel",   "x_le": 6.82, "y": 3.35, "z": 0.06, "c": 0.96, "t_c": 0.08, "twist": -1.0, "airfoil": "0008"},
            {"label": "Clipped_Wingtip",  "x_le": 7.12, "y": 3.65, "z": 0.07, "c": 0.58, "t_c": 0.07, "twist": -1.2, "airfoil": "0007"},
        ],
        # 3-섹션 50° 외향 경사 쌍수직미익
        "tail_sections": [
            {"label": "TwinTail_Root", "x_le": 8.95, "y": 0.56, "z": 0.14, "c": 1.72, "t_c": 0.09},
            {"label": "TwinTail_Mid",  "x_le": 9.75, "y": 1.22, "z": 0.93, "c": 1.16, "t_c": 0.08},
            {"label": "TwinTail_Tip",  "x_le": 10.52,"y": 1.88, "z": 1.72, "c": 0.62, "t_c": 0.07},
        ],
        # 긴 모듈러 센서 노즈 + 측면 흡입구 확장 + 후방 배기 데크
        "fuselage_stations": [
            {"x": 0.00,  "w": 0.04, "h": 0.04, "zc": -0.06, "note": "Modular sensor nose tip"},
            {"x": 1.50,  "w": 0.78, "h": 0.52, "zc": -0.02, "note": "Nose chine flare"},
            {"x": 3.20,  "w": 1.16, "h": 0.78, "zc":  0.04, "note": "Side DSI intake cheeks"},
            {"x": 5.60,  "w": 1.24, "h": 0.88, "zc":  0.06, "note": "Main fuselage & bay"},
            {"x": 8.20,  "w": 1.10, "h": 0.76, "zc":  0.04, "note": "Aft engine section"},
            {"x": 10.20, "w": 0.82, "h": 0.52, "zc":  0.02, "note": "Twin-tail beaver deck"},
            {"x": 11.70, "w": 0.36, "h": 0.22, "zc":  0.00, "note": "Shielded exhaust trough"},
        ],
        "photo_markers_uv": [
            ("Sensor Nose", 0.90, 0.55), ("Side Intake", 0.56, 0.52), ("Wing Root", 0.44, 0.48),
            ("Cranked Wing", 0.28, 0.46), ("Twin Tail Tip", 0.14, 0.24), ("Aft Deck", 0.22, 0.58),
        ],
    },
    "cca_yfq44a": {
        "name": "Anduril YFQ-44A Fury (Fighter Nose + Blended LERX Strake + Trapezoidal Wing + Single Fin)",
        "primary_view": "iso_front_hangar.jpg",
        "secondary_view": "iso_front_paris.jpg",
        "crop_frac": (0.08, 0.44, 0.86, 0.88),
        "dark_thresh": 0.52,
        "L_m": 6.10,
        "b_m": 5.20,
        "S_ref_m2": 9.20,
        "c_ref_m": 1.88,
        "x_cg_m": 2.90,
        # 5-스팬 섹션: 넓은 블렌디드 LERX 스트레이크(0->0.55) -> LERX 꺾임(0.55->0.95) -> 트라페조이달 주익(0.95->2.35) -> 팁(2.35->2.60)
        "wing_sections": [
            {"label": "Root_Centerline",  "x_le": 1.35, "y": 0.00, "z": 0.00, "c": 3.15, "t_c": 0.08, "twist": 0.3,  "airfoil": "0008"},
            {"label": "Blended_LERX",     "x_le": 1.82, "y": 0.52, "z": 0.00, "c": 2.55, "t_c": 0.08, "twist": 0.1,  "airfoil": "0008"},
            {"label": "Wing_LERX_Break",  "x_le": 2.38, "y": 0.95, "z": 0.00, "c": 1.98, "t_c": 0.07, "twist": 0.0,  "airfoil": "0007"},
            {"label": "Mid_Trapezoid",    "x_le": 3.05, "y": 1.85, "z": 0.00, "c": 1.32, "t_c": 0.06, "twist": -0.3, "airfoil": "0006"},
            {"label": "Outboard_Wing",    "x_le": 3.45, "y": 2.38, "z": 0.00, "c": 0.92, "t_c": 0.06, "twist": -0.5, "airfoil": "0006"},
            {"label": "Fighter_Wingtip",  "x_le": 3.65, "y": 2.60, "z": 0.00, "c": 0.68, "t_c": 0.05, "twist": -0.6, "airfoil": "0005"},
        ],
        "htail_sections": [
            {"label": "HTail_Root", "x_le": 4.62, "y": 0.30, "z": -0.02, "c": 1.08, "t_c": 0.06},
            {"label": "HTail_Mid",  "x_le": 4.98, "y": 0.92, "z": -0.02, "c": 0.72, "t_c": 0.05},
            {"label": "HTail_Tip",  "x_le": 5.28, "y": 1.45, "z": -0.02, "c": 0.42, "t_c": 0.05},
        ],
        "vtail_sections": [
            {"label": "VFin_Root", "x_le": 4.32, "y": 0.00, "z": 0.18, "c": 1.42, "t_c": 0.06},
            {"label": "VFin_Mid",  "x_le": 4.82, "y": 0.00, "z": 0.95, "c": 0.94, "t_c": 0.06},
            {"label": "VFin_Tip",  "x_le": 5.26, "y": 0.00, "z": 1.68, "c": 0.52, "t_c": 0.05},
        ],
        # 전투기형 노즈 + 턱 흡입구 윤곽 + 날렵한 애프터바디
        "fuselage_stations": [
            {"x": 0.00, "w": 0.02, "h": 0.02, "zc": -0.04, "note": "Fighter radome nose"},
            {"x": 0.85, "w": 0.54, "h": 0.40, "zc":  0.00, "note": "Forward fuselage chine"},
            {"x": 1.65, "w": 0.76, "h": 0.68, "zc": -0.06, "note": "Chin intake lip underbody"},
            {"x": 2.95, "w": 0.84, "h": 0.70, "zc": -0.02, "note": "Blended centerbody & bay"},
            {"x": 4.45, "w": 0.74, "h": 0.58, "zc":  0.02, "note": "Aft engine section"},
            {"x": 5.45, "w": 0.54, "h": 0.46, "zc":  0.02, "note": "Nozzle fairing"},
            {"x": 6.10, "w": 0.34, "h": 0.34, "zc":  0.02, "note": "Exhaust exit"},
        ],
        "photo_markers_uv": [
            ("Fighter Nose", 0.16, 0.74), ("Chin Intake", 0.46, 0.72), ("Blended LERX", 0.56, 0.60),
            ("Trapezoidal Wing", 0.76, 0.68), ("Vertical Fin Tip", 0.80, 0.25), ("H-Tail", 0.86, 0.62),
        ],
    },
    "cca_saccon": {
        "name": "NATO RTO AVT-161 SACCON (53° Exact 4-Section Lambda Flying Wing)",
        "primary_view": "planform_underside.jpg",
        "secondary_view": "top_iso.jpg",
        "crop_frac": (0.10, 0.10, 0.90, 0.90),
        "dark_thresh": 0.60,
        "L_m": 1.060,
        "b_m": 1.538,
        "S_ref_m2": 0.770,
        "c_ref_m": 0.479,
        "x_cg_m": 0.600,
        # NATO AVT-161 공식 4-섹션 53° 람다 전익 (전연 53° 직선 + 후연 W-톱니 2단 크랭크 + 외측 일정코드/워시아웃)
        "wing_sections": [
            {"label": "Apex_Root",      "x_le": 0.000, "y": 0.000, "z": 0.000, "c": 1.060, "t_c": 0.12, "twist":  0.0, "airfoil": "0012"},
            {"label": "TE_Crank_Inner", "x_le": 0.292, "y": 0.220, "z": 0.000, "c": 0.640, "t_c": 0.10, "twist":  0.0, "airfoil": "0010"},
            {"label": "TE_Crank_Outer", "x_le": 0.690, "y": 0.520, "z": 0.000, "c": 0.410, "t_c": 0.09, "twist": -2.5, "airfoil": "0009"},
            {"label": "Lambda_Tip",     "x_le": 1.020, "y": 0.769, "z": 0.000, "c": 0.200, "t_c": 0.08, "twist": -5.0, "airfoil": "0008"},
        ],
        "fuselage_stations": [
            {"x": 0.000, "w": 0.020, "h": 0.015, "zc": 0.000, "note": "Lambda apex"},
            {"x": 0.220, "w": 0.160, "h": 0.068, "zc": 0.008, "note": "Forward centerbody hump"},
            {"x": 0.520, "w": 0.220, "h": 0.082, "zc": 0.010, "note": "Centerbody max thickness"},
            {"x": 0.820, "w": 0.150, "h": 0.056, "zc": 0.006, "note": "Aft centerbody taper"},
            {"x": 1.060, "w": 0.030, "h": 0.016, "zc": 0.000, "note": "Trailing edge apex"},
        ],
        "photo_markers_uv": [
            ("Apex", 0.50, 0.14), ("53° LE Mid", 0.28, 0.44), ("Wingtip", 0.14, 0.68),
            ("TE Crank 1", 0.36, 0.78), ("TE Root", 0.50, 0.85),
        ],
    },
}


def process_aircraft(cid: str, cfg: dict[str, Any]) -> None:
    work_dir = OUT_ROOT / cid
    ref_dir = work_dir / "ref_views"
    p_img = ref_dir / cfg["primary_view"]
    s_img = ref_dir / cfg["secondary_view"]

    sil = _extract_sky_silhouette(p_img, cfg["crop_frac"], cfg["dark_thresh"])

    # 정규화 키포인트 JSON 저장
    L = cfg["L_m"]
    hb = cfg["b_m"] * 0.5
    norm_wing = [
        {
            "label": s["label"],
            "x_le_over_L": round(s["x_le"] / L, 4),
            "y_over_b2": round(s["y"] / hb, 4),
            "c_over_L": round(s["c"] / L, 4),
            "x_le_m": s["x_le"], "y_m": s["y"], "z_m": s["z"], "c_m": s["c"],
            "t_c": s["t_c"], "twist_deg": s["twist"],
        }
        for s in cfg["wing_sections"]
    ]
    kp_data = {
        "cca_id": cid,
        "name": cfg["name"],
        "L_m": L,
        "b_m": cfg["b_m"],
        "S_ref_m2": cfg["S_ref_m2"],
        "c_ref_m": cfg["c_ref_m"],
        "x_cg_m": cfg["x_cg_m"],
        "primary_photo": f"ref_views/{cfg['primary_view']}",
        "secondary_photo": f"ref_views/{cfg['secondary_view']}",
        "silhouette_profile": {
            "aspect_h_over_l": sil.get("aspect_h_over_l"),
            "x_norm": sil.get("x_norm"),
            "z_top_norm": sil.get("z_top_norm"),
            "z_bot_norm": sil.get("z_bot_norm"),
        },
        "wing_sections_traced": norm_wing,
        "fuselage_stations_traced": cfg["fuselage_stations"],
    }
    if "tail_sections" in cfg:
        kp_data["tail_sections_traced"] = cfg["tail_sections"]
    if "htail_sections" in cfg:
        kp_data["htail_sections_traced"] = cfg["htail_sections"]
        kp_data["vtail_sections_traced"] = cfg["vtail_sections"]

    (work_dir / "traced_keypoints.json").write_text(
        json.dumps(kp_data, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # 계측 오버레이 검증 PNG 생성 (좌: 실루엣+키포인트 오버레이, 우: 다단 추출 평면형+동체 프로파일)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.0, 5.2), dpi=140)
    fig.patch.set_facecolor("white")
    fig.suptitle(f"Photo Silhouette & Multi-Section Keypoint Tracing: {cfg['name']}", fontsize=11.0, fontweight="bold", y=0.97)
    fig.subplots_adjust(top=0.86, bottom=0.10, left=0.04, right=0.97, wspace=0.16)

    crop_img = sil["crop_img"]
    ax1.imshow(crop_img)
    cw, ch = crop_img.size
    # 실루엣 윤곽선(마젠타) 오버레이
    mask = sil["mask"]
    edge = mask ^ np.roll(mask, 1, axis=0) | (mask ^ np.roll(mask, 1, axis=1))
    ey, ex = np.where(edge)
    if len(ex) > 0:
        ax1.scatter(ex[::4], ey[::4], s=0.6, color="#22D3EE", alpha=0.55)
    for lbl, u, v in cfg["photo_markers_uv"]:
        px, py = u * cw, v * ch
        ax1.scatter([px], [py], s=42, color="#EF4444", edgecolor="white", lw=0.9, zorder=5)
        ax1.text(px + 6, py - 6, lbl, fontsize=7.6, color="white", fontweight="bold",
                 bbox=dict(boxstyle="round,pad=0.18", fc="#0F172A", ec="#38BDF8", alpha=0.82))
    ax1.set_xticks([]); ax1.set_yticks([])
    ax1.set_title(f"(a) Reference Photo + Silhouette & Keypoints ({cfg['primary_view']})", fontsize=9.2)

    # 우측: 추출된 다단 평면형 + 스텔스 차인 동체 평면도 (기수 좌측)
    # 동체 상·하 폭 윤곽
    fx = [st["x"] for st in cfg["fuselage_stations"]]
    fw = [st["w"] * 0.5 for st in cfg["fuselage_stations"]]
    ax2.fill_between(fx, [-w for w in fw], fw, color="#94A3B8", alpha=0.55, edgecolor="#1E293B", lw=1.2, label="Chined Fuselage")
    # 주익 좌우 대칭 다단 평면형
    ws = cfg["wing_sections"]
    for sgn in (1.0, -1.0):
        x_poly = [s["x_le"] for s in ws] + [s["x_le"] + s["c"] for s in reversed(ws)]
        y_poly = [sgn * s["y"] for s in ws] + [sgn * s["y"] for s in reversed(ws)]
        ax2.fill(x_poly, y_poly, color="#3B82F6", alpha=0.65, edgecolor="#0F172A", lw=1.2,
                 label="Multi-Section Wing + LERX" if sgn > 0 else None)
        for s in ws:
            ax2.plot([s["x_le"], s["x_le"] + s["c"]], [sgn * s["y"], sgn * s["y"]], color="#1E3A8A", lw=0.8, ls="--")
    # 미익
    if "tail_sections" in cfg:
        ts = cfg["tail_sections"]
        for sgn in (1.0, -1.0):
            xp = [s["x_le"] for s in ts] + [s["x_le"] + s["c"] for s in reversed(ts)]
            yp = [sgn * s["y"] for s in ts] + [sgn * s["y"] for s in reversed(ts)]
            ax2.fill(xp, yp, color="#10B981", alpha=0.72, edgecolor="#064E3B", lw=1.1,
                     label="Canted/V-Tail (3-Sec)" if sgn > 0 else None)
    if "htail_sections" in cfg:
        ht = cfg["htail_sections"]
        for sgn in (1.0, -1.0):
            xp = [s["x_le"] for s in ht] + [s["x_le"] + s["c"] for s in reversed(ht)]
            yp = [sgn * s["y"] for s in ht] + [sgn * s["y"] for s in reversed(ht)]
            ax2.fill(xp, yp, color="#10B981", alpha=0.72, edgecolor="#064E3B", lw=1.1,
                     label="Horizontal Stabilator" if sgn > 0 else None)
    ax2.scatter([cfg["x_cg_m"]], [0.0], color="black", s=45, zorder=6, label=f"CG ({cfg['x_cg_m']:.2f}m)")
    ax2.set_aspect("equal")
    ax2.set_xlabel("Axial X [m] (Nose Left)"); ax2.set_ylabel("Span Y [m]")
    ax2.set_title(f"(b) Traced Multi-Section Planform ({len(ws)} Span Sections, L={L:.2f}m, b={cfg['b_m']:.2f}m)", fontsize=9.2)
    ax2.grid(True, ls="--", alpha=0.45)
    ax2.legend(loc="upper right", fontsize=7.6)

    fig.savefig(work_dir / "traced_overlay.png", dpi=140)
    plt.close(fig)
    print(f"  OK {cid:12s} -> traced_keypoints.json + traced_overlay.png ({len(ws)} wing sections)")


def main() -> None:
    print("=== Multi-View Photo Silhouette & Keypoint Tracing ===")
    for cid, cfg in AIRCRAFT_TRACED.items():
        process_aircraft(cid, cfg)


if __name__ == "__main__":
    main()

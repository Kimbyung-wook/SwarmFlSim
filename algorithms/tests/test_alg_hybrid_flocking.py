"""TC-AGT-193~195: 공용 CA 3종·VFG 3종 + hybrid_flocking 계열 MA 검증 (IMP-AGT-085, IMP-AGT-086).

검증 항목:
  - TC-AGT-193: ca_mode (orca / apf / cbf) 고정익 대향 교차(10기) + Flocking 합류
                -> 전 구간 충돌 0건 (min_sep_m > 20 m) + 정렬도 > 0.90
  - TC-AGT-194: flocking_model 4종(reynolds, olfati_saber, cucker_smale, hybrid_acs)
                + ADD 마할라노비스(mahalanobis=True) + 프리셋(olfati_flocking, acs_flocking)
                + P2P 차단 시 L1 격리 확인
  - TC-AGT-195: VFG 3종(MoveTo 직선, Hold 원형 CW/CCW, Hold 레이스트랙)
                + EngagementCriteria.no_strike 장애물 회피 (CA 3종)
                + 실행 중 SetParams 전환·거부
                + lockstep 2회 바이트 결정성 + L1 경계 AST 정적 검증
"""
from __future__ import annotations

import ast
import itertools
import math
from pathlib import Path

import numpy as np
import pytest

from swarm.v1 import c2_pb2, common_pb2, entity_pb2, mp_pb2, sim_pb2, vi_pb2
from swarm_agent.plugins import PluginRegistry
from swarm_agent.testing import Harness, make_scenario, put_sim_command, send_c2
from swarm_algorithms.collision_avoidance import CA_MODES, CAParams, avoid
from swarm_algorithms.hybrid_flocking import (
    AcsFlocking,
    HybridFlocking,
    OlfatiFlocking,
)
from swarm_algorithms.vector_field import (
    circular_orbit_vf,
    racetrack_path_error_ned,
    racetrack_vf,
    straight_line_vf,
)
from swarm_api.geo import ned_offset, offset_geo

S = common_pb2
ORIGIN = (37.5, 128.0, 1500.0)


def _registry() -> PluginRegistry:
    return PluginRegistry(
        extra_ma={
            "hybrid_flocking": HybridFlocking,
            "olfati_flocking": OlfatiFlocking,
            "acs_flocking": AcsFlocking,
        }
    )


def _swarm_metrics(h: Harness) -> tuple[float, float, float]:
    """(min_sep_m, max_sep_m, polarization) 반환."""
    ids = sorted(h.core.bodies)
    dists = [math.hypot(*h.core.offset_m(a, b)[:2]) for a, b in itertools.combinations(ids, 2)]
    vels = np.array(
        [[b.speed * math.cos(b.course), b.speed * math.sin(b.course)] for b in h.core.bodies.values()],
        dtype=np.float64,
    )
    speeds = np.linalg.norm(vels, axis=1)
    polar = float(np.linalg.norm(vels.mean(axis=0)) / max(float(speeds.mean()), 1e-9))
    return (min(dists) if dists else float("inf"), max(dists) if dists else 0.0, polar)


def _run_tracking_min_sep(
    h: Harness,
    seconds: float,
    sample_frames: int = 5,
    collision_m: float = 20.0,
) -> tuple[float, int]:
    """전 구간을 sample_frames(기본 0.1 s) 간격으로 적분하며 최소 이격·충돌 쌍 횟수를 누적한다."""
    total_frames = round(seconds * 1e6 / h.core.dt_us)
    ids = sorted(h.core.bodies)
    min_sep = float("inf")
    collisions = 0
    done = 0
    while done < total_frames:
        step = min(sample_frames, total_frames - done)
        h.core.step(step)
        done += step
        for a, b in itertools.combinations(ids, 2):
            d = math.hypot(*h.core.offset_m(a, b)[:2])
            if d < min_sep:
                min_sep = d
            if d < collision_m:
                collisions += 1
    return min_sep, collisions


# ---------------------------------------------------------------------------
# IMP-AGT-085 단위 검증: CA 3종 + VFG 3종
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["orca", "apf", "cbf"])
def test_imp_agt_085_ca_unit_annulus_and_starboard_symmetry(mode: str):
    """공용 CA 3종이 고정익 속도 환형 [v_min, v_max]을 지키고 정면 대향 시 우현(동쪽)으로 일관 회피한다."""
    params = CAParams(safe_radius_m=32.0, v_min_mps=15.0, v_max_mps=30.0, v_nom_mps=22.0)
    v_cur = np.array([22.0, 0.0], dtype=np.float64)   # 정북 비행
    v_nom = np.array([22.0, 0.0], dtype=np.float64)
    nbr_rel = np.array([[90.0, 0.0]], dtype=np.float64)   # 정북 90 m 정면
    nbr_vel = np.array([[-22.0, 0.0]], dtype=np.float64)  # 정남으로 대향 접근

    v_safe = avoid(v_cur, v_nom, nbr_rel, nbr_vel, params=params, method=mode)
    spd = float(np.hypot(v_safe[0], v_safe[1]))
    assert params.v_min_mps - 1e-6 <= spd <= params.v_max_mps + 1e-6, (mode, spd)
    # NED 정북 진행 기체의 우현은 동쪽(+E = v_safe[1] > 0)
    assert v_safe[1] > 0.5, (mode, v_safe)


def test_imp_agt_085_vfg_unit_geometry():
    """직선·원형·레이스트랙 VFG의 NED 방향·속력·오차 함수를 단위 검증한다."""
    # 직선 VFG: (0,0)->(1000,0) 정북 경로에서 동쪽 100 m 이탈 -> 서쪽(-E)으로 수렴
    vn, ve = straight_line_vf(200.0, 100.0, 0.0, 0.0, 1000.0, 0.0, 22.0, k_path=0.02)
    assert math.hypot(vn, ve) == pytest.approx(22.0, rel=1e-6)
    assert vn > 0.0 and ve < 0.0

    # 원형 VFG: 원 중심 (0,0), 반경 200 m, 정북 (200, 0) 위치 -> CW=+1은 동쪽(+E), CCW=-1은 서쪽(-E)
    vn_cw, ve_cw = circular_orbit_vf(200.0, 0.0, 0.0, 0.0, 200.0, 22.0, direction=1)
    vn_ccw, ve_ccw = circular_orbit_vf(200.0, 0.0, 0.0, 0.0, 200.0, 22.0, direction=-1)
    assert ve_cw == pytest.approx(22.0, abs=1e-5) and abs(vn_cw) < 1e-5
    assert ve_ccw == pytest.approx(-22.0, abs=1e-5) and abs(vn_ccw) < 1e-5

    # 레이스트랙 경로 오차: 반경 200, 직선 400, 축 0 rad(북) -> 두 직선(E=±200, N∈[-200,200])과 반원 끝(N=±400, E=0)에서 오차 0
    assert racetrack_path_error_ned(0.0, 200.0, 0.0, 0.0, 200.0, 400.0, 0.0) == pytest.approx(0.0, abs=1e-6)
    assert racetrack_path_error_ned(400.0, 0.0, 0.0, 0.0, 200.0, 400.0, 0.0) == pytest.approx(0.0, abs=1e-6)
    vn_rt, ve_rt = racetrack_vf(0.0, 200.0, 0.0, 0.0, 200.0, 400.0, 0.0, 22.0, direction=1)
    assert math.hypot(vn_rt, ve_rt) == pytest.approx(22.0, rel=1e-6)


# ---------------------------------------------------------------------------
# TC-AGT-193: ca_mode 3종 고정익 대향 교차(10기) + Flocking 합류
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("ca_mode", ["orca", "apf", "cbf"])
def test_tc_agt_193_head_on_crossing_and_merge(ca_mode: str):
    """TC-AGT-193: 10기(5 vs 5) 고정익 정면 대향 교차 후 단일 군집 합류.

    검증 기준:
      - 전 구간 충돌 0건 (min_sep_m > 20.0 m)
      - 합류 후 최종 속도 정렬도 polarization > 0.90
    """
    n_half = 5
    n_total = 2 * n_half
    ids_north = [f"uav-{i:03d}" for i in range(1, n_half + 1)]
    ids_south = [f"uav-{i:03d}" for i in range(n_half + 1, n_total + 1)]
    all_ids = ids_north + ids_south

    plan = mp_pb2.MissionPlan(plan_id=f"cross-{ca_mode}")
    # 북행 5기: +N 1500 m, 남행 5기: -N 1500 m -> 중앙에서 정면 대향 교차
    lat_n, lon_n = offset_geo(ORIGIN[0], ORIGIN[1], 1500.0, 0.0)
    lat_s, lon_s = offset_geo(ORIGIN[0], ORIGIN[1], -1500.0, 0.0)
    t_n = plan.tasks.add(task_id="cross-north", assignees=ids_north)
    t_n.move_to.destination.lat_deg, t_n.move_to.destination.lon_deg, t_n.move_to.destination.alt_m = lat_n, lon_n, ORIGIN[2]
    t_s = plan.tasks.add(task_id="cross-south", assignees=ids_south)
    t_s.move_to.destination.lat_deg, t_s.move_to.destination.lon_deg, t_s.move_to.destination.alt_m = lat_s, lon_s, ORIGIN[2]

    sc = make_scenario(
        n_total,
        "hybrid_flocking",
        {
            "flocking_model": "hybrid_acs",
            "ca_mode": ca_mode,
            "safe_radius_m": 34.0,
            "separation_m": 75.0,
            "neighbor_radius_m": 600.0,
            "cruise_speed_mps": 22.0,
            "v_min_mps": 15.0,
            "v_max_mps": 30.0,
            "peer_broadcast_hz": 2.0,
        },
        origin=ORIGIN,
        mission_plan=plan,
        seed=193,
    )

    # 5 vs 5 동일 동서 레인 대향 배치 (E = [-240, -120, 0, +120, +240], N = -360 vs +360)
    # 1단계 교차 중에는 두 편대가 서로 다른 group("north"/"south")으로 대향 통과하며,
    # 타 그룹 기체에 대해서도 P2P 충돌 회피(ORCA/APF/CBF)가 작동한다.
    lanes_e = [-240.0, -120.0, 0.0, 120.0, 240.0]
    uavs = [e for e in sc.entities if e.kind == entity_pb2.ENTITY_KIND_UAV]
    for i, e in enumerate(uavs):
        if i < n_half:
            dn, de, vn, grp = -360.0, lanes_e[i], 22.0, "north"
        else:
            dn, de, vn, grp = 360.0, lanes_e[i - n_half], -22.0, "south"
        lat, lon = offset_geo(ORIGIN[0], ORIGIN[1], dn, de)
        e.initial.position.lat_deg, e.initial.position.lon_deg = float(lat), float(lon)
        e.initial.velocity_ned_mps.x = vn
        e.initial.velocity_ned_mps.y = 0.0
        e.autonomy.ma_params["group"] = grp

    h = Harness(sc, registry=_registry())
    try:
        # 1단계(35 s): 정면 대향 교차 (상대 접근속도 44 m/s -> 우현 우회 포함 완전 교차)
        min_sep_1, col_1 = _run_tracking_min_sep(h, 35.0)

        # 교차가 실제로 발생했는지 확인 (북행 기체가 중앙을 통과해 북쪽, 남행 기체가 남쪽)
        avg_n_north = float(np.mean([ned_offset(ORIGIN[0], ORIGIN[1], h.core.bodies[u].lat, h.core.bodies[u].lon)[0] for u in ids_north]))
        avg_n_south = float(np.mean([ned_offset(ORIGIN[0], ORIGIN[1], h.core.bodies[u].lat, h.core.bodies[u].lon)[0] for u in ids_south]))
        assert avg_n_north > 100.0 and avg_n_south < -100.0, (ca_mode, avg_n_north, avg_n_south)

        # 2단계(45 s): GroupAssignment로 단일 군집("merged") 편성 + 동쪽 공통 목표 MoveTo -> Flocking 합류 및 정렬
        grp_cmd = c2_pb2.GroupAssignment(
            group_id="merged",
            members=all_ids,
            command_id=f"merge-grp-{ca_mode}",
            change_type=c2_pb2.PACKAGE_CHANGE_TYPE_FORM_NEW,
        )
        send_c2(h.bus, "gcs-01", grp_cmd, all_ids)
        lat_e, lon_e = offset_geo(ORIGIN[0], ORIGIN[1], 0.0, 4500.0)
        merge_cmd = c2_pb2.TaskCommand(task_id="merge-east", assignees=all_ids)
        merge_cmd.move_to.destination.lat_deg = lat_e
        merge_cmd.move_to.destination.lon_deg = lon_e
        merge_cmd.move_to.destination.alt_m = ORIGIN[2]
        send_c2(h.bus, "gcs-01", merge_cmd, all_ids)

        min_sep_2, col_2 = _run_tracking_min_sep(h, 45.0)
        min_sep = min(min_sep_1, min_sep_2)
        collisions = col_1 + col_2
        _, spread, polar = _swarm_metrics(h)

        print(
            f"[TC-AGT-193] ca_mode={ca_mode:<4s} | min_sep={min_sep:6.2f} m | "
            f"collisions={collisions} | polar={polar:.4f} | spread={spread:6.1f} m"
        )
        assert collisions == 0 and min_sep > 20.0, (ca_mode, min_sep, collisions)
        assert polar > 0.90, (ca_mode, polar)
    finally:
        h.core.close()
        h.datalink.close()
        h.rt.close()


# ---------------------------------------------------------------------------
# TC-AGT-194: Flocking 모델 4종 + ADD 마할라노비스 + 프리셋 + P2P 격리
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "plugin,model,mahalanobis",
    [
        ("hybrid_flocking", "reynolds", False),
        ("hybrid_flocking", "olfati_saber", False),
        ("hybrid_flocking", "cucker_smale", False),
        ("hybrid_flocking", "hybrid_acs", False),
        ("hybrid_flocking", "hybrid_acs", True),
        ("olfati_flocking", "olfati_saber", False),
        ("acs_flocking", "hybrid_acs", True),
    ],
)
def test_tc_agt_194_flocking_models_and_presets(plugin: str, model: str, mahalanobis: bool):
    """TC-AGT-194: 무작위 초기 기수(10기)에서 4종 모델 + 마할라노비스 + 프리셋의 정렬·응집·충돌 0건을 검증한다."""
    n = 10
    all_ids = [f"uav-{i:03d}" for i in range(1, n + 1)]
    plan = mp_pb2.MissionPlan(plan_id=f"flock-{plugin}-{model}-{int(mahalanobis)}")
    lat_g, lon_g = offset_geo(ORIGIN[0], ORIGIN[1], 3500.0, 3500.0)
    t = plan.tasks.add(task_id="nav-ne", assignees=all_ids)
    t.move_to.destination.lat_deg, t.move_to.destination.lon_deg, t.move_to.destination.alt_m = lat_g, lon_g, ORIGIN[2]

    params: dict = {
        "ca_mode": "apf",
        "mahalanobis": mahalanobis,
        "safe_radius_m": 30.0,
        "separation_m": 75.0,
        "neighbor_radius_m": 700.0,
        "peer_broadcast_hz": 1.0,
    }
    if plugin == "hybrid_flocking":
        params["flocking_model"] = model

    sc = make_scenario(n, plugin, params, origin=ORIGIN, spacing_m=150.0, mission_plan=plan, seed=194)
    uavs = [e for e in sc.entities if e.kind == entity_pb2.ENTITY_KIND_UAV]
    # 0..360도 균등 분산 초기 기수 (초기 정렬도 Φ ≈ 0)
    for i, e in enumerate(uavs):
        hdg = math.radians(36.0 * i + 17.0)
        e.initial.velocity_ned_mps.x = 22.0 * math.cos(hdg)
        e.initial.velocity_ned_mps.y = 22.0 * math.sin(hdg)

    h = Harness(sc, registry=_registry())
    try:
        _, spread0, pol0 = _swarm_metrics(h)
        min_sep, collisions = _run_tracking_min_sep(h, 65.0)
        _, spread1, pol1 = _swarm_metrics(h)

        # 프리셋이 올바른 기본 flocking_model을 로드했는지 확인 (첫 틱 on_init 이후)
        batch = h.rt._batches[plugin][0]
        assert batch.agents["uav-001"].p["flocking_model"] == model

        print(
            f"[TC-AGT-194] plugin={plugin:<15s} model={model:<12s} maha={str(mahalanobis):<5s} | "
            f"pol0={pol0:.3f}->pol1={pol1:.4f} | min_sep={min_sep:6.2f} m | "
            f"spread={spread0:5.1f}->{spread1:5.1f} m | col={collisions}"
        )
        assert pol0 < 0.25, pol0
        assert pol1 > 0.90, (plugin, model, mahalanobis, pol1)
        assert collisions == 0 and min_sep > 20.0, (plugin, model, mahalanobis, min_sep, collisions)
        assert spread1 < max(spread0 * 1.15, 700.0), (plugin, model, spread0, spread1)
        # P2P로 실제 이웃 수신 확인
        nbr_recs = [r[2] for r in h.rt.vehicles["uav-001"].ports.md.records if r[1] == "neighbors"]
        assert nbr_recs and nbr_recs[-1] >= 2.0
    finally:
        h.core.close()
        h.datalink.close()
        h.rt.close()


def test_tc_agt_194_p2p_isolation_no_truth_leakage():
    """DEC-013: P2P를 전면 차단하면 hybrid_flocking은 이웃을 0기로 인식한다(truth 미접근)."""
    sc = make_scenario(5, "hybrid_flocking", {"peer_broadcast_hz": 2.0}, origin=ORIGIN, spacing_m=120.0, seed=194)
    h = Harness(sc, registry=_registry(), drop=lambda iface, src, dst: iface == "p2p")
    try:
        h.run_s(6.0)
        for v in h.rt.vehicles.values():
            nbr_recs = [r[2] for r in v.ports.md.records if r[1] == "neighbors"]
            assert nbr_recs and all(val == 0.0 for val in nbr_recs)
    finally:
        h.core.close()
        h.datalink.close()
        h.rt.close()


# ---------------------------------------------------------------------------
# TC-AGT-195: VFG 3종 + no_strike 회피 + SetParams 전환 + lockstep 결정성
# ---------------------------------------------------------------------------


def test_tc_agt_195_vfg_straight_line_move_to():
    """TC-AGT-195(a): MoveTo 직선 VFG 추종·완료 및 경로 수렴."""
    plan = mp_pb2.MissionPlan(plan_id="vfg-straight")
    lat_g, lon_g = offset_geo(ORIGIN[0], ORIGIN[1], 1400.0, 0.0)
    t = plan.tasks.add(task_id="line-1", assignees=["uav-001"])
    t.move_to.destination.lat_deg, t.move_to.destination.lon_deg, t.move_to.destination.alt_m = lat_g, lon_g, ORIGIN[2]

    sc = make_scenario(
        1,
        "hybrid_flocking",
        {"goal_radius_m": 80.0, "vfg_k_path": 0.025, "ca_mode": "apf"},
        origin=ORIGIN,
        course_deg=60.0,  # 초기 기수 60도 편향
        mission_plan=plan,
        seed=195,
    )
    h = Harness(sc, registry=_registry())
    try:
        # 중간 구간(35 s 시점) 횡방향 오차 측정
        h.run_s(35.0)
        b = h.core.bodies["uav-001"]
        pn, pe = ned_offset(ORIGIN[0], ORIGIN[1], b.lat, b.lon)
        xtrack_err = abs(float(pe))
        # 잔여 구간 실행 후 완료 확인
        h.run_s(45.0)
        states = h.task_states("line-1")
        print(f"[TC-AGT-195a] VFG straight | xtrack_err@35s={xtrack_err:.2f} m | states={states}")
        assert xtrack_err < 15.0, xtrack_err
        assert S.COMMAND_STATE_ACCEPTED in states
        assert S.COMMAND_STATE_EXECUTING in states
        assert S.COMMAND_STATE_COMPLETED in states
    finally:
        h.core.close()
        h.datalink.close()
        h.rt.close()


@pytest.mark.parametrize(
    "direction,expected_sign",
    [
        (vi_pb2.TURN_DIRECTION_CW, 1.0),
        (vi_pb2.TURN_DIRECTION_CCW, -1.0),
    ],
)
def test_tc_agt_195_vfg_circular_orbit_cw_ccw(direction: int, expected_sign: float):
    """TC-AGT-195(b): Hold 원형 VFG (CW / CCW) 반경 추종 및 선회 방향 검증."""
    radius_m = 250.0
    plan = mp_pb2.MissionPlan(plan_id=f"vfg-orbit-{direction}")
    t = plan.tasks.add(task_id="orbit-1", assignees=["uav-001"])
    t.hold.center.lat_deg, t.hold.center.lon_deg, t.hold.center.alt_m = ORIGIN[0], ORIGIN[1], ORIGIN[2]
    t.hold.radius_m = radius_m
    t.hold.duration_s = 35.0
    t.hold.direction = direction

    sc = make_scenario(1, "hybrid_flocking", {"vfg_k_orbit": 2.5}, origin=ORIGIN, course_deg=0.0, mission_plan=plan, seed=195)
    # 원 밖 (N=420, E=0)에서 시작해 반경 250 m 원으로 수렴
    lat0, lon0 = offset_geo(ORIGIN[0], ORIGIN[1], 420.0, 0.0)
    uav = next(e for e in sc.entities if e.id == "uav-001")
    uav.initial.position.lat_deg, uav.initial.position.lon_deg = float(lat0), float(lon0)

    h = Harness(sc, registry=_registry())
    try:
        # 25 s 수렴 후 20 s 동안 반경 오차 및 NED 방위각 변화 방향(dθ/dt) 계측
        h.run_s(25.0)
        rad_errs: list[float] = []
        dthetas: list[float] = []
        prev_th: float | None = None
        for _ in range(100):  # 20 s @ 0.2 s
            h.core.step(10)
            b = h.core.bodies["uav-001"]
            pn, pe = ned_offset(ORIGIN[0], ORIGIN[1], b.lat, b.lon)
            r_now = math.hypot(float(pn), float(pe))
            rad_errs.append(abs(r_now - radius_m))
            th = math.atan2(float(pe), float(pn))
            if prev_th is not None:
                dth = math.atan2(math.sin(th - prev_th), math.cos(th - prev_th))
                dthetas.append(dth)
            prev_th = th

        mean_rad_err = float(np.mean(rad_errs))
        mean_dtheta = float(np.mean(dthetas))
        h.run_s(20.0)
        states = h.task_states("orbit-1")
        dir_name = "CW" if expected_sign > 0 else "CCW"
        print(
            f"[TC-AGT-195b] VFG orbit {dir_name:<3s} | mean_rad_err={mean_rad_err:.2f} m | "
            f"mean_dtheta={mean_dtheta:+.4f} rad | completed={S.COMMAND_STATE_COMPLETED in states}"
        )
        assert mean_rad_err < 18.0, mean_rad_err
        assert mean_dtheta * expected_sign > 0.005, (dir_name, mean_dtheta)
        assert S.COMMAND_STATE_COMPLETED in states
    finally:
        h.core.close()
        h.datalink.close()
        h.rt.close()


def test_tc_agt_195_vfg_racetrack():
    """TC-AGT-195(c): Hold 레이스트랙 VFG 경로 오차 및 양방향 직선 구간 주회 검증."""
    radius_m = 220.0
    leg_m = 500.0
    axis_deg = 30.0
    axis_rad = math.radians(axis_deg)

    plan = mp_pb2.MissionPlan(plan_id="vfg-racetrack")
    t = plan.tasks.add(task_id="rt-1", assignees=["uav-001"])
    t.hold.center.lat_deg, t.hold.center.lon_deg, t.hold.center.alt_m = ORIGIN[0], ORIGIN[1], ORIGIN[2]
    t.hold.radius_m = radius_m
    t.hold.direction = vi_pb2.TURN_DIRECTION_CW
    t.hold.racetrack.leg_length_m = leg_m
    t.hold.racetrack.axis_heading_deg = axis_deg

    sc = make_scenario(
        1,
        "hybrid_flocking",
        {"vfg_k_path": 0.025, "vfg_k_orbit": 2.5},
        origin=ORIGIN,
        course_deg=axis_deg,
        mission_plan=plan,
        seed=195,
    )
    lat0, lon0 = offset_geo(ORIGIN[0], ORIGIN[1], 0.0, 320.0)
    uav = next(e for e in sc.entities if e.id == "uav-001")
    uav.initial.position.lat_deg, uav.initial.position.lon_deg = float(lat0), float(lon0)

    h = Harness(sc, registry=_registry())
    try:
        h.run_s(25.0)
        errs: list[float] = []
        lat_projs: list[float] = []
        # 120 s (약 1.1주회 이상: 둘레 = 2*500 + 2*pi*220 ≈ 2382 m, 22 m/s -> 108 s/lap)
        for _ in range(300):  # 120 s @ 0.4 s
            h.core.step(20)
            b = h.core.bodies["uav-001"]
            pn, pe = ned_offset(ORIGIN[0], ORIGIN[1], b.lat, b.lon)
            errs.append(racetrack_path_error_ned(float(pn), float(pe), 0.0, 0.0, radius_m, leg_m, axis_rad))
            # 축 기준 횡방향 부호(+/-)로 양쪽 직선 구간을 모두 통과했는지 확인
            lat_projs.append(-math.sin(axis_rad) * float(pn) + math.cos(axis_rad) * float(pe))

        mean_err = float(np.mean(errs))
        print(
            f"[TC-AGT-195c] VFG racetrack | mean_path_err={mean_err:.2f} m | "
            f"lat_span=[{min(lat_projs):.1f}, {max(lat_projs):.1f}] m"
        )
        assert mean_err < 22.0, mean_err
        assert min(lat_projs) < -150.0 and max(lat_projs) > 150.0
    finally:
        h.core.close()
        h.datalink.close()
        h.rt.close()


@pytest.mark.parametrize("ca_mode", ["apf", "orca", "cbf"])
def test_tc_agt_195_no_strike_obstacle_avoidance(ca_mode: str):
    """TC-AGT-195(d): MP EngagementCriteria.no_strike 원형 금지구역을 CA 3종이 침범 0건으로 우회해 목표 도달."""
    obs_dn, obs_de, obs_r = 700.0, 0.0, 180.0
    goal_dn, goal_de = 1500.0, 0.0
    obs_lat, obs_lon = offset_geo(ORIGIN[0], ORIGIN[1], obs_dn, obs_de)
    goal_lat, goal_lon = offset_geo(ORIGIN[0], ORIGIN[1], goal_dn, goal_de)

    plan = mp_pb2.MissionPlan(plan_id=f"obs-{ca_mode}")
    t = plan.tasks.add(task_id="bypass-1", assignees=["uav-001"])
    t.move_to.destination.lat_deg, t.move_to.destination.lon_deg, t.move_to.destination.alt_m = goal_lat, goal_lon, ORIGIN[2]

    sc = make_scenario(
        1,
        "hybrid_flocking",
        {"ca_mode": ca_mode, "safe_radius_m": 32.0, "goal_radius_m": 90.0},
        origin=ORIGIN,
        course_deg=0.0,
        mission_plan=plan,
        seed=195,
    )
    ns = sc.engagement_criteria.no_strike.add()
    ns.circle.center.lat_deg, ns.circle.center.lon_deg = float(obs_lat), float(obs_lon)
    ns.circle.radius_m = obs_r

    h = Harness(sc, registry=_registry())
    try:
        min_center_dist = float("inf")
        for _ in range(950):  # 95 s @ 0.1 s
            h.core.step(5)
            b = h.core.bodies["uav-001"]
            dn, de = ned_offset(obs_lat, obs_lon, b.lat, b.lon)
            d = math.hypot(float(dn), float(de))
            if d < min_center_dist:
                min_center_dist = d
            if S.COMMAND_STATE_COMPLETED in h.task_states("bypass-1"):
                break

        clearance = min_center_dist - obs_r
        completed = S.COMMAND_STATE_COMPLETED in h.task_states("bypass-1")
        print(
            f"[TC-AGT-195d] no_strike ca_mode={ca_mode:<4s} | "
            f"min_center_dist={min_center_dist:.2f} m (R={obs_r:.0f} m, clearance={clearance:+.2f} m) | completed={completed}"
        )
        assert min_center_dist > obs_r, (ca_mode, min_center_dist, obs_r)
        assert completed, (ca_mode, h.task_states("bypass-1"))
    finally:
        h.core.close()
        h.datalink.close()
        h.rt.close()


def test_tc_agt_195_runtime_set_params():
    """TC-AGT-195(e): 실행 중 SimCommand.set_params로 ca_mode·flocking_model·mahalanobis를 동적 전환한다."""
    sc = make_scenario(
        3,
        "hybrid_flocking",
        {"flocking_model": "hybrid_acs", "ca_mode": "apf", "mahalanobis": False},
        origin=ORIGIN,
        spacing_m=150.0,
        seed=195,
    )
    h = Harness(sc, registry=_registry())
    try:
        h.run_s(2.0)
        batch = h.rt._batches["hybrid_flocking"][0]
        assert batch.agents["uav-001"].p["ca_mode"] == "apf"
        assert batch.agents["uav-001"].p["flocking_model"] == "hybrid_acs"
        assert batch.agents["uav-001"].p["mahalanobis"] is False

        # 정상 런타임 전환
        cmd = sim_pb2.SimCommand(issuer="test")
        cmd.set_params.entity_id = "uav-001"
        cmd.set_params.owner = sim_pb2.PARAM_OWNER_MA
        cmd.set_params.values.update(
            {"ca_mode": "cbf", "flocking_model": "olfati_saber", "mahalanobis": True}
        )
        put_sim_command(h.bus, cmd)
        h.run_s(2.0)

        assert batch.agents["uav-001"].p["ca_mode"] == "cbf"
        assert batch.agents["uav-001"].p["flocking_model"] == "olfati_saber"
        assert batch.agents["uav-001"].p["mahalanobis"] is True
        # 다른 기체(uav-002)는 기존 값 유지
        assert batch.agents["uav-002"].p["ca_mode"] == "apf"
        md_ca = [r[2] for r in h.rt.vehicles["uav-001"].ports.md.records if r[1] == "ca_mode"]
        md_fm = [r[2] for r in h.rt.vehicles["uav-001"].ports.md.records if r[1] == "flocking_model"]
        assert md_ca[-1] == "cbf" and md_fm[-1] == "olfati_saber"

        # 잘못된 choice 값은 거부되고 기존 유효값 유지
        bad_cmd = sim_pb2.SimCommand(issuer="test")
        bad_cmd.set_params.entity_id = "uav-001"
        bad_cmd.set_params.owner = sim_pb2.PARAM_OWNER_MA
        bad_cmd.set_params.values.update({"ca_mode": "unknown_algo"})
        put_sim_command(h.bus, bad_cmd)
        h.run_s(0.5)
        assert batch.agents["uav-001"].p["ca_mode"] == "cbf"
        assert "ca_mode" in h.rt.vehicles["uav-001"].ma_set.rejected
    finally:
        h.core.close()
        h.datalink.close()
        h.rt.close()


def test_tc_agt_195_lockstep_byte_determinism():
    """TC-AGT-195(f): 동일 시드·시나리오 lockstep 2회 실행이 상태·GCS 수신 바이트까지 완전 일치한다."""
    def _run_once() -> tuple[list[tuple], list[bytes]]:
        n = 8
        all_ids = [f"uav-{i:03d}" for i in range(1, n + 1)]
        plan = mp_pb2.MissionPlan(plan_id="det-plan")
        lat_g, lon_g = offset_geo(ORIGIN[0], ORIGIN[1], 2500.0, 1500.0)
        t = plan.tasks.add(task_id="det-1", assignees=all_ids)
        t.move_to.destination.lat_deg, t.move_to.destination.lon_deg, t.move_to.destination.alt_m = lat_g, lon_g, ORIGIN[2]

        sc = make_scenario(
            n,
            "hybrid_flocking",
            {
                "flocking_model": "hybrid_acs",
                "ca_mode": "orca",
                "mahalanobis": True,
                "peer_broadcast_hz": 2.0,
            },
            origin=ORIGIN,
            spacing_m=140.0,
            mission_plan=plan,
            seed=42,
        )
        uavs = [e for e in sc.entities if e.kind == entity_pb2.ENTITY_KIND_UAV]
        for i, e in enumerate(uavs):
            hdg = math.radians(45.0 * i)
            e.initial.velocity_ned_mps.x = 22.0 * math.cos(hdg)
            e.initial.velocity_ned_mps.y = 22.0 * math.sin(hdg)

        h = Harness(sc, registry=_registry())
        try:
            h.run_s(25.0)
            states = [
                (eid, b.lat, b.lon, b.alt, b.course, b.speed)
                for eid, b in sorted(h.core.bodies.items())
            ]
            rx_bytes = [m.SerializeToString() for m in h.gcs_rx]
            return states, rx_bytes
        finally:
            h.core.close()
            h.datalink.close()
            h.rt.close()

    st1, rx1 = _run_once()
    st2, rx2 = _run_once()
    assert st1 == st2
    assert rx1 == rx2 and len(rx1) > 0


def test_tc_agt_195_l1_boundary_static_ast():
    """DEC-013/DEC-104: Track 2 제품 모듈 3개는 swarm_agent 및 truth/·sim/ 내부 채널을 직접 참조하지 않는다."""
    src_dir = Path(__file__).resolve().parents[1] / "src" / "swarm_algorithms"
    targets = [
        src_dir / "collision_avoidance.py",
        src_dir / "vector_field.py",
        src_dir / "hybrid_flocking.py",
    ]
    for path in targets:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("swarm_agent"), (path.name, alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("swarm_agent"), (path.name, node.module)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not node.value.startswith(("truth/", "sim/", "onboard_batch/")), (path.name, node.value)

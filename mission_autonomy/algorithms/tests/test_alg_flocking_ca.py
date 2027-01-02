"""TC-AGT-196: 기존 flocking.py 충돌 회피 3종(apf/orca/cbf) 선택 연동 및 기본 'none' 하위 호환 검증 (IMP-AGT-087)."""
from __future__ import annotations

import itertools
import math

import numpy as np
import pytest

from swarm.v1 import entity_pb2, mp_pb2, sim_pb2
from swarm_agent.testing import Harness, make_scenario, put_sim_command
from swarm_api.geo import offset_geo

ORIGIN = (37.5, 128.0, 1500.0)


def _run_tracking_min_sep(h: Harness, seconds: float, sample_frames: int = 5, collision_m: float = 20.0) -> tuple[float, int]:
    total = round(seconds * 1e6 / h.core.dt_us)
    ids = sorted(h.core.bodies)
    min_sep = float("inf")
    collisions = 0
    done = 0
    while done < total:
        step = min(sample_frames, total - done)
        h.core.step(step)
        done += step
        for a, b in itertools.combinations(ids, 2):
            d = math.hypot(*h.core.offset_m(a, b)[:2])
            if d < min_sep:
                min_sep = d
            if d < collision_m:
                collisions += 1
    return min_sep, collisions


def _polarization(h: Harness) -> float:
    vels = np.array(
        [[b.speed * math.cos(b.course), b.speed * math.sin(b.course)] for b in h.core.bodies.values()],
        dtype=np.float64,
    )
    return float(np.linalg.norm(vels.mean(axis=0)) / max(float(np.linalg.norm(vels, axis=1).mean()), 1e-9))


def test_tc_agt_196_flocking_default_ca_mode_none_backward_compatible():
    """기본 ca_mode='none' 미지정 시 기존 flocking 동작과 바이트 단위 동일 하위 호환성을 유지한다."""
    def _run(extra_params: dict | None):
        plan = mp_pb2.MissionPlan(plan_id="compat")
        ids = [f"uav-{i:03d}" for i in range(1, 7)]
        t = plan.tasks.add(task_id="t1", assignees=ids)
        t.move_to.destination.lat_deg, t.move_to.destination.lon_deg = 37.54, 128.05
        sc = make_scenario(6, "flocking", extra_params, origin=ORIGIN, spacing_m=150.0, mission_plan=plan, seed=196)
        for i, e in enumerate(e for e in sc.entities if e.kind == entity_pb2.ENTITY_KIND_UAV):
            ang = math.radians(60.0 * i)
            e.initial.velocity_ned_mps.x = 22.0 * math.cos(ang)
            e.initial.velocity_ned_mps.y = 22.0 * math.sin(ang)
        h = Harness(sc)
        try:
            h.run_s(20.0)
            batch = h.rt._batches["flocking"][0]
            assert batch.agents["uav-001"].ca_mode == "none"
            return [
                (eid, b.lat, b.lon, b.alt, b.course, b.speed)
                for eid, b in sorted(h.core.bodies.items())
            ]
        finally:
            h.core.close()
            h.datalink.close()
            h.rt.close()

    st_default = _run(None)
    st_explicit_none = _run({"ca_mode": "none"})
    assert st_default == st_explicit_none


@pytest.mark.parametrize("ca_mode", ["apf", "orca", "cbf"])
def test_tc_agt_196_flocking_ca_modes_head_on_and_merge(ca_mode: str):
    """flocking에 ca_mode=(apf|orca|cbf) 적용 시 8기 대향·합류 시나리오에서 충돌 0건 및 정렬을 달성한다."""
    n = 8
    all_ids = [f"uav-{i:03d}" for i in range(1, n + 1)]
    plan = mp_pb2.MissionPlan(plan_id=f"flk-ca-{ca_mode}")
    lat_g, lon_g = offset_geo(ORIGIN[0], ORIGIN[1], 0.0, 3500.0)
    t = plan.tasks.add(task_id="merge-1", assignees=all_ids)
    t.move_to.destination.lat_deg, t.move_to.destination.lon_deg, t.move_to.destination.alt_m = lat_g, lon_g, ORIGIN[2]

    sc = make_scenario(
        n,
        "flocking",
        {
            "ca_mode": ca_mode,
            "safe_radius_m": 34.0,
            "separation_m": 80.0,
            "neighbor_radius_m": 600.0,
            "peer_broadcast_hz": 5.0,
        },
        origin=ORIGIN,
        mission_plan=plan,
        seed=196,
    )
    # 북쪽 4기(남향 -22 m/s)와 남쪽 4기(북향 +22 m/s)가 대향 접근하며 동쪽 목표로 합류
    lanes_e = [-180.0, -60.0, 60.0, 180.0]
    uavs = [e for e in sc.entities if e.kind == entity_pb2.ENTITY_KIND_UAV]
    for i, e in enumerate(uavs):
        if i < 4:
            dn, de, vn = -260.0, lanes_e[i], 22.0
        else:
            dn, de, vn = 260.0, lanes_e[i - 4], -22.0
        lat, lon = offset_geo(ORIGIN[0], ORIGIN[1], dn, de)
        e.initial.position.lat_deg, e.initial.position.lon_deg = float(lat), float(lon)
        e.initial.velocity_ned_mps.x = vn
        e.initial.velocity_ned_mps.y = 0.0

    h = Harness(sc)
    try:
        min_sep, collisions = _run_tracking_min_sep(h, 55.0)
        polar = _polarization(h)
        print(
            f"[TC-AGT-196] flocking ca_mode={ca_mode:<4s} | min_sep={min_sep:6.2f} m | "
            f"collisions={collisions} | polar={polar:.4f}"
        )
        assert collisions == 0 and min_sep > 20.0, (ca_mode, min_sep, collisions)
        assert polar > 0.90, (ca_mode, polar)
    finally:
        h.core.close()
        h.datalink.close()
        h.rt.close()


def test_tc_agt_196_flocking_runtime_set_params_ca_mode():
    """flocking 실행 중 SetParams로 ca_mode를 none -> orca -> cbf 동적 전환할 수 있다."""
    sc = make_scenario(3, "flocking", {"ca_mode": "none"}, origin=ORIGIN, spacing_m=150.0, seed=196)
    h = Harness(sc)
    try:
        h.run_s(1.0)
        batch = h.rt._batches["flocking"][0]
        assert batch.agents["uav-001"].ca_mode == "none"
        for mode in ("orca", "cbf"):
            cmd = sim_pb2.SimCommand(issuer="test")
            cmd.set_params.entity_id = "uav-001"
            cmd.set_params.owner = sim_pb2.PARAM_OWNER_MA
            cmd.set_params.values.update({"ca_mode": mode})
            put_sim_command(h.bus, cmd)
            h.run_s(0.5)
            assert batch.agents["uav-001"].ca_mode == mode
    finally:
        h.core.close()
        h.datalink.close()
        h.rt.close()

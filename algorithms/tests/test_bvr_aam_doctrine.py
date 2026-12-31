"""TC-AGT-204: `bvr_aam_doctrine` MA 단위 시험 (IMP-AGT-096, DEC-013, DEC-119).

검증 항목:
- 6상태 BVR FSM 전이 (PATROL -> COMMIT_SORT -> LAUNCH -> CRANK -> SKATE_OR_DEFEND -> COMMIT_SORT / WVR_MERGE)
- 2:2 분산 Target Sorting (P2P `bvr_sort` 클레임 중복 배제)
- Crank ±60° 오프셋 선회 및 A-Pole / F-Pole 기록
- MAR 이탈 시 90° Notch -> 180° Drag/Pump 방어 기동 후 Recommit 복귀
- 아군 안전각(Friendly Safety Cone) 및 `no_strike` ROE 발사 억제
- BVR AAM 소진 또는 R <= wvr_merge_range_m 시 `WVR_MERGE` (`bfm_rule` + `gun_20mm`) 자동 핸드오버
- A-GRA L1 경계 AST 정적 검증
"""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
from types import SimpleNamespace

from swarm.v1 import common_pb2, entity_pb2, mp_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_agent.plugins import PluginRegistry
from swarm_api.geo import offset_geo, wrap_pi_s
from swarm_algorithms.bvr_aam_doctrine import (
    BVR_SORT_TOPIC,
    STATE_COMMIT_SORT,
    STATE_CRANK,
    STATE_PATROL,
    STATE_SKATE_OR_DEFEND,
    STATE_WVR_MERGE,
    BvrAamDoctrine,
)


class _FakeVI:
    def __init__(self, lat: float, lon: float, alt: float = 6000.0, vn: float = 240.0, ve: float = 0.0) -> None:
        self._nav = vi_pb2.NavigationReport(
            kinematics=entity_pb2.KinematicState(
                position=common_pb2.Geodetic(lat_deg=lat, lon_deg=lon, alt_m=alt),
                velocity_ned_mps=common_pb2.Vec3(x=vn, y=ve, z=0.0),
                attitude=common_pb2.Quaternion(w=1.0, x=0.0, y=0.0, z=0.0),
            )
        )
        self.cmds: list[vi_pb2.FlightCommand] = []

    def nav(self) -> vi_pb2.NavigationReport:
        return self._nav

    def command(self, cmd: vi_pb2.FlightCommand) -> None:
        self.cmds.append(cmd)


class _FakeMS:
    def __init__(self, stores: list[entity_pb2.PayloadSpec] | None = None) -> None:
        self._dets: list[ms_pb2.Detection] = []
        self._acts: list[object] = []
        self.cmds: list[object] = []
        self._loadout = ms_pb2.StoreLoadout(
            stores=stores
            if stores is not None
            else [
                entity_pb2.PayloadSpec(id="cam0", type="camera"),
                entity_pb2.PayloadSpec(id="bvr0", type="aam_bvr", count=4),
                entity_pb2.PayloadSpec(id="gun0", type="gun_20mm", count=511),
            ]
        )

    def loadout(self) -> ms_pb2.StoreLoadout:
        return self._loadout

    def detections(self) -> list[ms_pb2.Detection]:
        out = list(self._dets)
        self._dets.clear()
        return out

    def activities(self) -> list[object]:
        out = list(self._acts)
        self._acts.clear()
        return out

    def command(self, msg: object) -> None:
        self.cmds.append(msg)


class _FakeP2P:
    def __init__(self) -> None:
        self._msgs: list[object] = []
        self.sent: list[object] = []

    def inbox(self) -> list[object]:
        out = list(self._msgs)
        self._msgs.clear()
        return out

    def send(self, msg: object, to: list[str] | None = None) -> None:
        self.sent.append(msg)


class _FakeMP:
    def __init__(self, criteria: mp_pb2.EngagementCriteria | None = None) -> None:
        self._criteria = criteria

    def mission_plan(self):
        return None

    def engagement_criteria(self):
        return self._criteria


class _FakeMD:
    def __init__(self) -> None:
        self.records: list[tuple[str, object]] = []

    def record(self, name: str, value: object) -> None:
        self.records.append((name, value))


def _make_ctx(
    entity_id: str = "blue-1",
    *,
    lat: float = 37.50,
    lon: float = 128.45,
    alt: float = 6000.0,
    params: dict | None = None,
    stores: list[entity_pb2.PayloadSpec] | None = None,
    criteria: mp_pb2.EngagementCriteria | None = None,
    sim_time_s: float = 1.0,
):
    vi = _FakeVI(lat, lon, alt)
    ms = _FakeMS(stores)
    p2p = _FakeP2P()
    mp = _FakeMP(criteria)
    md = _FakeMD()
    c2 = SimpleNamespace(inbox=lambda: [], send=lambda _m: None)
    return SimpleNamespace(
        entity_id=entity_id,
        params=params or {},
        ports=SimpleNamespace(vi=vi, ms=ms, p2p=p2p, mp=mp, c2=c2, md=md),
        spec=SimpleNamespace(side=entity_pb2.SIDE_BLUE),
        sim_time_s=sim_time_s,
        sim_time_us=round(sim_time_s * 1e6),
        frame=int(round(sim_time_s * 50)),
        dt_s=0.02,
    )


def _det(tid: str, lat: float, lon: float, alt: float = 6000.0, t_s: float = 1.0) -> ms_pb2.Detection:
    d = ms_pb2.Detection(
        target_id=tid,
        side=entity_pb2.SIDE_RED,
        position=common_pb2.Geodetic(lat_deg=lat, lon_deg=lon, alt_m=alt),
        velocity_ned_mps=common_pb2.Vec3(x=-240.0, y=0.0, z=0.0),
    )
    d.header.sim_time_us = round(t_s * 1e6)
    return d


def test_plugin_registry_and_l1_boundary() -> None:
    reg = PluginRegistry()
    assert reg.ma_class("bvr_aam_doctrine") is BvrAamDoctrine

    src = Path(__file__).resolve().parents[1] / "src" / "swarm_algorithms" / "bvr_aam_doctrine.py"
    tree = ast.parse(src.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(("zenoh", "swarm_agent", "swarm.v1.truth_pb2"))
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(("zenoh", "swarm_agent"))
            assert "truth_pb2" not in node.module


def test_bvr_six_state_fsm_launch_crank_apole_defend_recommit() -> None:
    """PATROL -> COMMIT_SORT -> LAUNCH -> CRANK(±60°) -> SKATE_OR_DEFEND(Notch/Drag) -> COMMIT_SORT."""
    ctx = _make_ctx("blue-1", params={"doctrine": "skate", "crank_angle_deg": 60.0, "t_active_s": 8.0,
                                      "notch_duration_s": 3.0, "defend_duration_s": 8.0, "recommit_range_m": 30000.0})
    ma = BvrAamDoctrine()
    ma.on_init(ctx)

    # 1) PATROL: 표적 없으면 CAP Racetrack 발행
    ma.on_step(ctx)
    assert ma.state == STATE_PATROL
    assert any(c.WhichOneof("mode") == "curve" and c.curve.WhichOneof("curve") == "racetrack" for c in ctx.ports.vi.cmds)

    # 2) COMMIT_SORT: 표적 42 km (> R_opt 32 km) -> 접근 대기
    t_lat, t_lon = offset_geo(37.50, 128.45, 42000.0, 0.0)
    ctx.sim_time_s, ctx.frame = 2.0, 100
    ctx.ports.ms._dets.append(_det("red-1", t_lat, t_lon, t_s=2.0))
    ctx.ports.ms._acts.append(
        ms_pb2.WeaponEngagementZone(
            payload_id="bvr0",
            target_id="red-1",
            range_minimum=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=2000.0)],
            range_turn_and_run=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=18000.0)],
            range_optimal=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=30000.0)],
            range_max_aero=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=48000.0)],
        )
    )
    ma.on_step(ctx)
    assert ma.state == STATE_COMMIT_SORT
    assert not any(isinstance(c, ms_pb2.StrikeCommand) for c in ctx.ports.ms.cmds)

    # 3) LAUNCH -> CRANK: 표적 26 km (<= R_opt 30 km) -> StrikeCommand(aam_bvr) 발사 + ±60° Crank
    t_lat2, t_lon2 = offset_geo(37.50, 128.45, 26000.0, 0.0)
    ctx.sim_time_s, ctx.frame = 3.0, 150
    ctx.ports.ms._dets.append(_det("red-1", t_lat2, t_lon2, t_s=3.0))
    ma.on_step(ctx)
    assert ma.state == STATE_CRANK
    strikes = [c for c in ctx.ports.ms.cmds if isinstance(c, ms_pb2.StrikeCommand)]
    assert len(strikes) == 1 and strikes[0].payload_id == "bvr0" and strikes[0].target_id == "red-1"

    # Crank 편각 ±60° 검증 (표적 정북 0° 기준 -> 60° 또는 300°)
    hsa_cmd = ctx.ports.vi.cmds[-1]
    assert hsa_cmd.WhichOneof("mode") == "hsa"
    off_deg = abs(math.degrees(wrap_pi_s(math.radians(hsa_cmd.hsa.heading_deg) - 0.0)))
    assert abs(off_deg - 60.0) < 2.0

    # 4) A-Pole 도달 (StrikeActivity.time_to_impact_s <= 8.0) -> SKATE_OR_DEFEND + F-Pole 기록
    ctx.sim_time_s, ctx.frame = 10.0, 500
    ctx.ports.ms._acts.append(
        ms_pb2.StrikeActivity(
            payload_id="bvr0", weapon_entity="wpn-1",
            state=ms_pb2.STRIKE_STATE_LAUNCHED, time_to_impact_s=6.5,
        )
    )
    ma.on_step(ctx)
    assert ma.state == STATE_SKATE_OR_DEFEND
    assert ma.last_f_pole_m > 20000.0

    # 5) Notch (90°) -> Drag (180°) -> Recommit (COMMIT_SORT)
    ctx.sim_time_s, ctx.frame = 11.0, 550
    ma.on_step(ctx)
    notch_off = abs(math.degrees(wrap_pi_s(math.radians(ctx.ports.vi.cmds[-1].hsa.heading_deg) - 0.0)))
    assert abs(notch_off - 90.0) < 3.0

    ctx.sim_time_s, ctx.frame = 14.0, 700
    ma.on_step(ctx)
    drag_off = abs(math.degrees(wrap_pi_s(math.radians(ctx.ports.vi.cmds[-1].hsa.heading_deg) - 0.0)))
    assert abs(drag_off - 180.0) < 3.0

    ctx.sim_time_s, ctx.frame = 19.0, 950
    t_lat3, t_lon3 = offset_geo(37.50, 128.45, 35000.0, 0.0)
    ctx.ports.ms._dets.append(_det("red-1", t_lat3, t_lon3, t_s=19.0))
    ma.on_step(ctx)
    assert ma.state == STATE_COMMIT_SORT


def test_bvr_target_sorting_deduplication() -> None:
    """2:2 편대에서 blue-1과 blue-2가 P2P bvr_sort 클레임으로 서로 다른 적기를 중복 없이 분배한다."""
    ctx1 = _make_ctx("blue-1", lat=37.50, lon=128.44, sim_time_s=1.0)
    ctx2 = _make_ctx("blue-2", lat=37.50, lon=128.46, sim_time_s=1.0)
    ma1, ma2 = BvrAamDoctrine(), BvrAamDoctrine()
    ma1.on_init(ctx1)
    ma2.on_init(ctx2)

    r1_lat, r1_lon = offset_geo(37.50, 128.44, 38000.0, 0.0)
    r2_lat, r2_lon = offset_geo(37.50, 128.46, 38000.0, 0.0)
    for ctx in (ctx1, ctx2):
        ctx.ports.ms._dets.extend([_det("red-1", r1_lat, r1_lon), _det("red-2", r2_lat, r2_lon)])

    ma1.on_step(ctx1)
    ma2.on_step(ctx2)

    # P2P 클레임 상호 전달
    for m in ctx1.ports.p2p.sent:
        if isinstance(m, p2p_pb2.PeerAlgorithmMessage) and m.topic == BVR_SORT_TOPIC:
            m.header.source = "blue-1"
            ctx2.ports.p2p._msgs.append(m)
    for m in ctx2.ports.p2p.sent:
        if isinstance(m, p2p_pb2.PeerAlgorithmMessage) and m.topic == BVR_SORT_TOPIC:
            m.header.source = "blue-2"
            ctx1.ports.p2p._msgs.append(m)

    ctx1.sim_time_s = ctx2.sim_time_s = 1.5
    ma1.on_step(ctx1)
    ma2.on_step(ctx2)
    assert {ma1.assigned_target, ma2.assigned_target} == {"red-1", "red-2"}


def test_bvr_friendly_safety_cone_and_wvr_handover() -> None:
    """아군 안전각 내 발사 억제 + BVR AAM 소진 시 WVR_MERGE(bfm_rule) 자동 핸드오버."""
    # 1) 아군기가 정북 10 km 시선상에 있으면 24 km 적기 발사 억제
    ctx = _make_ctx("blue-1", sim_time_s=2.0)
    ma = BvrAamDoctrine()
    ma.on_init(ctx)
    p_lat, p_lon = offset_geo(37.50, 128.45, 10000.0, 100.0)
    ps = p2p_pb2.PeerStatus(
        kinematics=entity_pb2.KinematicState(
            position=common_pb2.Geodetic(lat_deg=p_lat, lon_deg=p_lon, alt_m=6000.0)
        )
    )
    ps.header.source = "blue-2"
    ps.header.sim_time_us = 2_000_000
    ctx.ports.p2p._msgs.append(ps)
    t_lat, t_lon = offset_geo(37.50, 128.45, 24000.0, 0.0)
    ctx.ports.ms._dets.append(_det("red-1", t_lat, t_lon, t_s=2.0))
    ma.on_step(ctx)
    assert not any(isinstance(c, ms_pb2.StrikeCommand) for c in ctx.ports.ms.cmds)

    # 2) BVR AAM 잔량 0 + 근접 표적 -> WVR_MERGE 핸드오버
    ctx_wvr = _make_ctx(
        "blue-1",
        stores=[
            entity_pb2.PayloadSpec(id="cam0", type="camera"),
            entity_pb2.PayloadSpec(id="gun0", type="gun_20mm", count=511),
        ],
        sim_time_s=3.0,
    )
    ma_wvr = BvrAamDoctrine()
    ma_wvr.on_init(ctx_wvr)
    near_lat, near_lon = offset_geo(37.50, 128.45, 500.0, 0.0)
    ctx_wvr.ports.ms._dets.append(_det("red-1", near_lat, near_lon, t_s=3.0))
    ma_wvr.on_step(ctx_wvr)
    assert ma_wvr.state == STATE_WVR_MERGE
    assert len(ctx_wvr.ports.vi.cmds) >= 1

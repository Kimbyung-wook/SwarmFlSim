"""TC-AGT-205: `fpv_swarm_doctrine` MA 단위 시험 (IMP-AGT-097, DEC-013, DEC-075, DEC-138).

검증 항목:
- 4역할 연동: hunter(탐지·TrackShare·ApprovalRequest) -> ApprovalResponse -> mothership(Stand-off 투하) ->
  killer_fpv(다방위 섹터 + P2P TOT 합의 + ITCG 속도/경로곡률 보정) + decoy(JammerCommand)
- TOT 합의 수렴: 서로 다른 거리의 FPV 4기가 동일 consensus_tot_s에 수렴하고, 가까운 기체는 감속/ITCG 편각, 먼 기체는 가속
- ROE/안전 불변식: `no_strike` 구역 또는 미승인 표적에 대해 투하·돌입 즉시 억제 및 안전 선회
- A-GRA L1 경계 AST 정적 검증
"""

from __future__ import annotations

import ast
import math
from pathlib import Path
from types import SimpleNamespace

from swarm.v1 import c2_pb2, common_pb2, entity_pb2, mp_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_agent.plugins import PluginRegistry
from swarm_api.geo import offset_geo
from swarm_algorithms.fpv_swarm_doctrine import (
    ROLE_DECOY,
    ROLE_HUNTER,
    ROLE_KILLER_FPV,
    ROLE_MOTHERSHIP,
    SWARM_CTRL_TOPIC,
    SWARM_TOT_TOPIC,
    FpvSwarmDoctrine,
)


class _FakeVI:
    def __init__(self, lat: float, lon: float, alt: float = 500.0) -> None:
        self._nav = vi_pb2.NavigationReport(
            kinematics=entity_pb2.KinematicState(
                position=common_pb2.Geodetic(lat_deg=lat, lon_deg=lon, alt_m=alt),
                velocity_ned_mps=common_pb2.Vec3(x=25.0, y=0.0, z=0.0),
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
        self.cmds: list[object] = []
        self._loadout = ms_pb2.StoreLoadout(stores=stores or [])

    def loadout(self) -> ms_pb2.StoreLoadout:
        return self._loadout

    def detections(self) -> list[ms_pb2.Detection]:
        out = list(self._dets)
        self._dets.clear()
        return out

    def activities(self) -> list[object]:
        return []

    def command(self, msg: object) -> None:
        self.cmds.append(msg)


class _FakeC2:
    def __init__(self) -> None:
        self._msgs: list[object] = []
        self.sent: list[object] = []

    def inbox(self) -> list[object]:
        out = list(self._msgs)
        self._msgs.clear()
        return out

    def send(self, msg: object) -> None:
        self.sent.append(msg)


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
    entity_id: str,
    *,
    lat: float = 37.50,
    lon: float = 128.45,
    alt: float = 500.0,
    params: dict | None = None,
    stores: list[entity_pb2.PayloadSpec] | None = None,
    criteria: mp_pb2.EngagementCriteria | None = None,
    sim_time_s: float = 1.0,
):
    return SimpleNamespace(
        entity_id=entity_id,
        params=params or {},
        ports=SimpleNamespace(
            vi=_FakeVI(lat, lon, alt),
            ms=_FakeMS(stores),
            c2=_FakeC2(),
            p2p=_FakeP2P(),
            mp=_FakeMP(criteria),
            md=_FakeMD(),
        ),
        spec=SimpleNamespace(side=entity_pb2.SIDE_BLUE),
        sim_time_s=sim_time_s,
        sim_time_us=round(sim_time_s * 1e6),
        frame=int(round(sim_time_s * 50)),
        dt_s=0.02,
    )


def test_plugin_registry_and_l1_boundary() -> None:
    reg = PluginRegistry()
    assert reg.ma_class("fpv_swarm_doctrine") is FpvSwarmDoctrine

    src = Path(__file__).resolve().parents[1] / "src" / "swarm_algorithms" / "fpv_swarm_doctrine.py"
    tree = ast.parse(src.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(("zenoh", "swarm_agent", "swarm.v1.truth_pb2"))
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(("zenoh", "swarm_agent"))
            assert "truth_pb2" not in node.module


def test_hunter_approval_mothership_release_and_decoy_jamming() -> None:
    """Hunter 탐지 -> ApprovalRequest -> ApprovalResponse -> Mothership Stand-off FPV 투하 + Decoy 재밍."""
    t_lat, t_lon = offset_geo(37.50, 128.45, 5000.0, 0.0)
    crit = mp_pb2.EngagementCriteria(require_approval=True)

    # 1) Hunter 탐지 -> ApprovalRequest 발행
    h_ctx = _make_ctx(
        "hunter-1",
        params={"role": ROLE_HUNTER, "require_human_approval": True},
        stores=[entity_pb2.PayloadSpec(id="cam0", type="camera")],
        criteria=crit,
        sim_time_s=1.0,
    )
    hunter = FpvSwarmDoctrine()
    hunter.on_init(h_ctx)
    h_ctx.ports.ms._dets.append(
        ms_pb2.Detection(
            target_id="sam-1", side=entity_pb2.SIDE_RED,
            position=common_pb2.Geodetic(lat_deg=t_lat, lon_deg=t_lon, alt_m=0.0),
        )
    )
    hunter.on_step(h_ctx)
    reqs = [m for m in h_ctx.ports.c2.sent if isinstance(m, c2_pb2.ApprovalRequest)]
    assert len(reqs) == 1 and reqs[0].target_id == "sam-1"

    # 2) Mothership: 승인 전에는 투하 억제
    m_ctx = _make_ctx(
        "mother-1",
        params={"role": ROLE_MOTHERSHIP, "require_human_approval": True, "standoff_radius_m": 4500.0},
        stores=[entity_pb2.PayloadSpec(id="fpv0", type="fpv", count=4)],
        criteria=crit,
        sim_time_s=1.0,
    )
    mother = FpvSwarmDoctrine()
    mother.on_init(m_ctx)
    for msg in h_ctx.ports.p2p.sent:
        if isinstance(msg, p2p_pb2.TrackShare):
            m_ctx.ports.p2p._msgs.append(msg)
    mother.on_step(m_ctx)
    assert not any(isinstance(c, ms_pb2.StrikeCommand) for c in m_ctx.ports.ms.cmds)
    assert mother._roe_suppressed is True

    # 3) GCS ApprovalResponse(approved=True) -> Hunter가 P2P 승인 전파 -> Mothership 투하 개시
    h_ctx.sim_time_s = 2.0
    h_ctx.ports.c2._msgs.append(c2_pb2.ApprovalResponse(request_id=reqs[0].request_id, approved=True))
    hunter.on_step(h_ctx)
    for msg in h_ctx.ports.p2p.sent:
        if isinstance(msg, p2p_pb2.PeerAlgorithmMessage) and msg.topic == SWARM_CTRL_TOPIC:
            m_ctx.ports.p2p._msgs.append(msg)
    m_ctx.sim_time_s = 2.5
    mother.on_step(m_ctx)
    strikes = [c for c in m_ctx.ports.ms.cmds if isinstance(c, ms_pb2.StrikeCommand)]
    assert len(strikes) == 1 and strikes[0].payload_id == "fpv0" and strikes[0].target_id == "sam-1"
    # Stand-off 궤도 명령 확인
    orbits = [c for c in m_ctx.ports.vi.cmds if c.WhichOneof("mode") == "curve" and c.curve.WhichOneof("curve") == "orbit"]
    assert orbits and orbits[-1].curve.orbit.radius_m >= 4000.0

    # 4) Decoy: JammerCommand 활성화
    d_ctx = _make_ctx(
        "decoy-1",
        params={"role": ROLE_DECOY, "require_human_approval": False},
        stores=[entity_pb2.PayloadSpec(id="jam0", type="jammer")],
        sim_time_s=1.0,
    )
    decoy = FpvSwarmDoctrine()
    decoy.on_init(d_ctx)
    decoy.on_step(d_ctx)
    jams = [c for c in d_ctx.ports.ms.cmds if isinstance(c, ms_pb2.JammerCommand)]
    assert len(jams) == 1 and jams[0].enable is True


def test_killer_fpv_tot_consensus_and_multiaxis_sectors() -> None:
    """서로 다른 거리의 Killer FPV 4기가 P2P TOT 합의 + 4방위 섹터 분산 + 속도 조절에 수렴한다."""
    t_lat, t_lon = offset_geo(37.50, 128.45, 3000.0, 0.0)
    dists = [1500.0, 2200.0, 2800.0, 3400.0]
    ctxs, mas = [], []
    for i, d in enumerate(dists):
        lat, lon = offset_geo(t_lat, t_lon, -d, (i - 1.5) * 200.0)
        c = _make_ctx(
            f"fpv-{i+1}",
            lat=lat,
            lon=lon,
            alt=200.0,
            params={"role": ROLE_KILLER_FPV, "require_human_approval": False, "ip_radius_m": 400.0},
            sim_time_s=1.0,
        )
        m = FpvSwarmDoctrine()
        m.on_init(c)
        c.ports.p2p._msgs.append(
            p2p_pb2.TrackShare(
                track_id="h/tgt-1", target_id="tgt-1",
                position=common_pb2.Geodetic(lat_deg=t_lat, lon_deg=t_lon, alt_m=0.0),
            )
        )
        ctxs.append(c)
        mas.append(m)

    # 3라운드 P2P TOT 교환
    for r in range(3):
        for c, m in zip(ctxs, mas):
            c.sim_time_s = 1.0 + 0.5 * r
            c.frame = int(round(c.sim_time_s * 50))
            m.on_step(c)
        # P2P 브로드캐스트 상호 전달
        tot_msgs = []
        for c in ctxs:
            for msg in c.ports.p2p.sent:
                if isinstance(msg, p2p_pb2.PeerAlgorithmMessage) and msg.topic == SWARM_TOT_TOPIC:
                    msg.header.source = c.entity_id
                    tot_msgs.append(msg)
            c.ports.p2p.sent.clear()
        for c in ctxs:
            for msg in tot_msgs:
                if msg.header.source != c.entity_id:
                    c.ports.p2p._msgs.append(msg)

    tots = [m.consensus_tot_s for m in mas]
    assert max(tots) - min(tots) < 1e-3, f"TOT consensus mismatch: {tots}"

    # 4방위 섹터 (0, pi/2, pi, 3pi/2) 균등 분산
    sectors = sorted(round(m.assigned_sector_rad, 3) for m in mas)
    assert len(set(sectors)) == 4

    # 가장 가까운 FPV(fpv-1)는 가장 먼 FPV(fpv-4)보다 느린 속도로 감속해 동시 도달
    v_near = ctxs[0].ports.vi.cmds[-1].hsa.speed_mps
    v_far = ctxs[-1].ports.vi.cmds[-1].hsa.speed_mps
    assert v_near < v_far


def test_killer_fpv_no_strike_roe_blocks_dive() -> None:
    """no_strike 구역 내 표적에 대해서는 Killer FPV가 돌입(HSA) 대신 안전 선회(Orbit)로 즉시 억제한다."""
    t_lat, t_lon = offset_geo(37.50, 128.45, 2000.0, 0.0)
    crit = mp_pb2.EngagementCriteria(
        no_strike=[
            common_pb2.Area(
                circle=common_pb2.Circle(
                    center=common_pb2.Geodetic(lat_deg=t_lat, lon_deg=t_lon, alt_m=0.0),
                    radius_m=500.0,
                )
            )
        ]
    )
    ctx = _make_ctx(
        "fpv-1",
        params={"role": ROLE_KILLER_FPV, "require_human_approval": False},
        criteria=crit,
        sim_time_s=1.0,
    )
    ma = FpvSwarmDoctrine()
    ma.on_init(ctx)
    ctx.ports.p2p._msgs.append(
        p2p_pb2.TrackShare(
            track_id="h/tgt-ns", target_id="tgt-ns",
            position=common_pb2.Geodetic(lat_deg=t_lat, lon_deg=t_lon, alt_m=0.0),
        )
    )
    ma.on_step(ctx)
    assert ma._roe_suppressed is True
    assert ctx.ports.vi.cmds[-1].WhichOneof("mode") == "curve"
    assert ctx.ports.vi.cmds[-1].curve.WhichOneof("curve") == "orbit"

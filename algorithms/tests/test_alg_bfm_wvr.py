"""TC-AGT-200, TC-AGT-201: `bfm_rule` · `bfm_rl` WVR MA 단위 시험 및 A-GRA L1 경계 AST 점검."""

from __future__ import annotations

import ast
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from swarm.v1 import common_pb2, entity_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_agent.plugins import PluginRegistry
from swarm_algorithms.bfm_wvr import BfmRlMA, BfmRuleMA


class _FakeVI:
    def __init__(self, nav: vi_pb2.NavigationReport) -> None:
        self._nav = nav
        self.cmds: list[vi_pb2.FlightCommand] = []

    def nav(self) -> vi_pb2.NavigationReport:
        return self._nav

    def command(self, cmd: vi_pb2.FlightCommand) -> None:
        self.cmds.append(cmd)


class _FakeMS:
    def __init__(self, dets: list[ms_pb2.Detection]) -> None:
        self._dets = dets
        self.cmds: list[object] = []
        self._loadout = ms_pb2.StoreLoadout(
            stores=[
                entity_pb2.PayloadSpec(id="cam0", type="camera"),
                entity_pb2.PayloadSpec(id="gun0", type="gun_20mm", count=511),
            ]
        )

    def loadout(self) -> ms_pb2.StoreLoadout:
        return self._loadout

    def detections(self) -> list[ms_pb2.Detection]:
        return self._dets

    def command(self, msg: object) -> None:
        self.cmds.append(msg)


class _FakeP2P:
    def __init__(self, msgs: list[object] | None = None) -> None:
        self._msgs = list(msgs or [])
        self.sent: list[object] = []

    def inbox(self) -> list[object]:
        out = list(self._msgs)
        self._msgs.clear()
        return out

    def send(self, msg: object, to: list[str] | None = None) -> None:
        self.sent.append(msg)


def _make_ctx(
    entity_id: str,
    params: dict,
    dets: list[ms_pb2.Detection],
    sim_time_us: int = 1_000_000,
    p2p_msgs: list[object] | None = None,
):
    nav = vi_pb2.NavigationReport(
        kinematics=entity_pb2.KinematicState(
            position=common_pb2.Geodetic(lat_deg=37.500, lon_deg=128.450, alt_m=3000.0),
            velocity_ned_mps=common_pb2.Vec3(x=230.0, y=0.0, z=0.0),
            attitude=common_pb2.Quaternion(w=1.0, x=0.0, y=0.0, z=0.0),
        )
    )
    vi = _FakeVI(nav)
    ms = _FakeMS(dets)
    md = _FakeMD()
    ports = SimpleNamespace(vi=vi, ms=ms, p2p=_FakeP2P(p2p_msgs), md=md)
    spec = SimpleNamespace(side=entity_pb2.SIDE_BLUE)
    return SimpleNamespace(entity_id=entity_id, params=params, ports=ports, spec=spec, sim_time_us=sim_time_us)


class _FakeMD:
    def __init__(self) -> None:
        self.records: dict[str, object] = {}

    def record(self, name: str, value: object) -> None:
        self.records[name] = value


def _enemy_det(lat: float = 37.504, lon: float = 128.450, alt: float = 3000.0, tid: str = "uav-red") -> ms_pb2.Detection:
    return ms_pb2.Detection(
        payload_id="cam0",
        target_id=tid,
        kind=entity_pb2.ENTITY_KIND_UAV,
        side=entity_pb2.SIDE_RED,
        position=common_pb2.Geodetic(lat_deg=lat, lon_deg=lon, alt_m=alt),
        velocity_ned_mps=common_pb2.Vec3(x=210.0, y=0.0, z=0.0),
        range_m=445.0,
    )


def test_tc_agt_200_bfm_rule_discovery_pursuit_and_gun_fire() -> None:
    reg = PluginRegistry()
    ma_cls = reg.ma_class("bfm_rule")
    assert ma_cls is BfmRuleMA
    ma = ma_cls()

    ctx = _make_ctx("uav-blue", {"wez_r_max_m": 610.0, "wez_cone_deg": 5.0}, [_enemy_det()])
    ma.on_init(ctx)
    for step in range(30):
        ctx.sim_time_us = (step + 1) * 20_000
        ma.on_step(ctx, 0.02)

    assert len(ctx.ports.vi.cmds) == 30
    assert ctx.ports.vi.cmds[-1].WhichOneof("mode") == "hsa"
    strikes = [m for m in ctx.ports.ms.cmds if isinstance(m, ms_pb2.StrikeCommand)]
    assert len(strikes) >= 1
    assert strikes[0].payload_id == "gun0"
    assert strikes[0].target_id == "uav-red"
    assert ctx.ports.md.records["j_lambda"] == pytest.approx(100.0, abs=1.0)


@pytest.mark.parametrize("algo", ["sac", "trpo", "ppo"])
def test_tc_agt_201_bfm_rl_all_three_weights_deterministic(algo: str) -> None:
    reg = PluginRegistry()
    ma_cls = reg.ma_class("bfm_rl")
    assert ma_cls is BfmRlMA
    ma1 = ma_cls()
    ma2 = ma_cls()

    ctx1 = _make_ctx("uav-blue", {"policy_algo": algo}, [_enemy_det()])
    ctx2 = _make_ctx("uav-blue", {"policy_algo": algo}, [_enemy_det()])
    ma1.on_init(ctx1)
    ma2.on_init(ctx2)
    ma1.on_step(ctx1, 0.02)
    ma2.on_step(ctx2, 0.02)

    h1 = ctx1.ports.vi.cmds[-1].hsa
    h2 = ctx2.ports.vi.cmds[-1].hsa
    assert h1.heading_deg == h2.heading_deg
    assert h1.speed_mps == h2.speed_mps
    assert h1.altitude_m == h2.altitude_m
    assert math.isfinite(h1.heading_deg) and 70.0 <= h1.speed_mps <= 650.0
    strikes = [m for m in ctx1.ports.ms.cmds if isinstance(m, ms_pb2.StrikeCommand)]
    assert len(strikes) == 1


def test_tc_agt_201_l1_boundary_ast_clean() -> None:
    """DEC-013 / C4: bfm_wvr.py 에 금지된 내부 모듈 import·버스 키 리터럴이 없음을 검증."""
    src_path = Path(__file__).resolve().parents[1] / "src" / "swarm_algorithms" / "bfm_wvr.py"
    text = src_path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    forbidden_mods = ("zenoh", "swarm_core", "swarm_agent", "experiments")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(forbidden_mods), f"Forbidden import: {alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(forbidden_mods), f"Forbidden import: {node.module}"
    for key_prefix in ("truth/", "sim/ctrl/", "link/", "swarm/", "onboard/", "onboard_batch/"):
        assert key_prefix not in text, f"Forbidden bus key literal: {key_prefix}"


@pytest.mark.parametrize("algo", ["mappo_2v2", "mappo_4v4"])
def test_tc_agt_202_bfm_rl_mappo_l1_ports_deterministic(algo: str) -> None:
    """TC-AGT-202: MAPPO 2v2/4v4 체크포인트 로드 + L1(VI/MS/P2P) 36D 분산 관측 결정론적 추론."""
    peer_msg = p2p_pb2.PeerStatus(
        header=common_pb2.Header(source="blue-2"),
        kinematics=entity_pb2.KinematicState(
            position=common_pb2.Geodetic(lat_deg=37.498, lon_deg=128.455, alt_m=3100.0),
            velocity_ned_mps=common_pb2.Vec3(x=230.0, y=0.0, z=0.0),
        ),
    )
    track_msg = p2p_pb2.TrackShare(
        target_id="red-2",
        position=common_pb2.Geodetic(lat_deg=37.515, lon_deg=128.458, alt_m=3050.0),
        velocity_ned_mps=common_pb2.Vec3(x=-210.0, y=0.0, z=0.0),
    )
    dets = [_enemy_det(tid="red-1")]

    ma1, ma2 = BfmRlMA(), BfmRlMA()
    ctx1 = _make_ctx("blue-1", {"policy_algo": algo}, dets, p2p_msgs=[peer_msg, track_msg])
    ctx2 = _make_ctx("blue-1", {"policy_algo": algo}, dets, p2p_msgs=[peer_msg, track_msg])
    ma1.on_init(ctx1)
    ma2.on_init(ctx2)
    ma1.on_step(ctx1, 0.02)
    ma2.on_step(ctx2, 0.02)

    h1 = ctx1.ports.vi.cmds[-1].hsa
    h2 = ctx2.ports.vi.cmds[-1].hsa
    assert h1.heading_deg == h2.heading_deg
    assert h1.speed_mps == h2.speed_mps
    assert h1.altitude_m == h2.altitude_m
    assert ctx1.ports.md.records["obs_dim"] == 36.0
    assert ctx1.ports.md.records["rl_algo"] == algo
    assert len(ctx1.ports.p2p.sent) >= 1  # PeerStatus P2P 송신 확인


@pytest.mark.parametrize("circle", ["two_circle", "one_circle", "vertical"])
def test_tc_agt_202_bfm_rule_preferred_circle_modes(circle: str) -> None:
    """TC-AGT-202: BfmRuleMA preferred_circle 3종(two_circle / one_circle / vertical) 기동 분화."""
    ma = BfmRuleMA()
    # 중립 원거리 대치에서 성향별 목표 속도·고도 차이 확인
    far_enemy = _enemy_det(lat=37.530, lon=128.450, alt=3000.0, tid="red-1")
    ctx = _make_ctx("blue-1", {"preferred_circle": circle, "corner_speed_mps": 230.0}, [far_enemy])
    ma.on_init(ctx)
    ma.on_step(ctx, 0.02)
    hsa = ctx.ports.vi.cmds[-1].hsa
    assert ctx.ports.md.records["preferred_circle"] == circle
    if circle == "one_circle":
        assert hsa.speed_mps <= 190.5
    elif circle == "vertical":
        assert hsa.altitude_m >= 3400.0
    else:
        assert hsa.speed_mps == pytest.approx(230.0, abs=1.0)

"""TC-AGT-200, TC-AGT-201: `bfm_rule` · `bfm_rl` WVR MA 단위 시험 및 A-GRA L1 경계 AST 점검."""

from __future__ import annotations

import ast
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from swarm.v1 import common_pb2, entity_pb2, ms_pb2, vi_pb2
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
    def inbox(self) -> list[object]:
        return []


class _FakeMD:
    def __init__(self) -> None:
        self.records: dict[str, object] = {}

    def record(self, name: str, value: object) -> None:
        self.records[name] = value


def _make_ctx(entity_id: str, params: dict, dets: list[ms_pb2.Detection], sim_time_us: int = 1_000_000):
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
    ports = SimpleNamespace(vi=vi, ms=ms, p2p=_FakeP2P(), md=md)
    spec = SimpleNamespace(side=entity_pb2.SIDE_BLUE)
    return SimpleNamespace(entity_id=entity_id, params=params, ports=ports, spec=spec, sim_time_us=sim_time_us)


def _enemy_det(lat: float = 37.504, lon: float = 128.450, alt: float = 3000.0) -> ms_pb2.Detection:
    return ms_pb2.Detection(
        payload_id="cam0",
        target_id="uav-red",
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

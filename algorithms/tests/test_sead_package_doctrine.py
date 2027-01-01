"""TC-AGT-206 (IMP-AGT-098): 공대지 SEAD/DEAD 패키지 교리 MA(`sead_package_doctrine`) 단위 시험.

검증 항목:
1. `ea_jammer`: 방공 외곽 선회 + `JammerCommand(enable=True)` 선행 활성화 + P2P `sead_jam_window` 브로드캐스트.
2. `sead_shooter`: 재밍 창 미수신 시 발사 억제(`HOLD_OUTSIDE_WEZ`) -> 재밍 창 수신 + `MA_WEZ` 스탠드오프 진입 시
   `StrikeCommand(agm_standoff)` 발사 후 즉시 `BREAKAWAY` 이탈.
3. `isr_bda`: EO/IR 탐지 -> `TrackShare` 공유 -> 탄착 후 표적 생존 시 P2P `sead_bda(alive)` +
   `MA_PlanModificationRequest(AUTO_RETARGET)` 발행 (`DEC-130`), 표적 소실 시 `BDA_COMPLETE`.
4. A-GRA L1 경계 AST 클린 검증 (`DEC-013` / C4).
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace

from swarm.v1 import common_pb2, entity_pb2, mp_pb2, ms_pb2, p2p_pb2, vi_pb2
from swarm_algorithms.sead_package_doctrine import (
    SEAD_BDA_TOPIC,
    SEAD_JAM_TOPIC,
    SEAD_STRIKE_TOPIC,
    SeadPackageDoctrine,
)


class _DummyVI:
    def __init__(self, lat: float, lon: float, alt: float, vel: tuple[float, float, float]) -> None:
        self._nav = vi_pb2.NavigationReport(
            kinematics=entity_pb2.KinematicState(
                position=common_pb2.Geodetic(lat_deg=lat, lon_deg=lon, alt_m=alt),
                velocity_ned_mps=common_pb2.Vec3(x=vel[0], y=vel[1], z=vel[2]),
                attitude=common_pb2.Quaternion(w=1.0, x=0.0, y=0.0, z=0.0),
            )
        )
        self.cmds: list = []

    def nav(self):
        return self._nav

    def command(self, cmd) -> None:
        self.cmds.append(cmd)


class _DummyMS:
    def __init__(self, stores: list[entity_pb2.PayloadSpec], dets=None, wez=None, acts=None) -> None:
        self._loadout = ms_pb2.StoreLoadout(stores=stores)
        self._dets = list(dets or [])
        self._wez = list(wez or [])
        self._acts = list(acts or [])
        self.cmds: list = []

    def loadout(self):
        return self._loadout

    def detections(self):
        return list(self._dets)

    def wez(self):
        return list(self._wez)

    def strike_activities(self):
        return list(self._acts)

    def command(self, cmd) -> None:
        self.cmds.append(cmd)


class _DummyP2P:
    def __init__(self, msgs=None) -> None:
        self._msgs = list(msgs or [])
        self.sent: list = []

    def inbox(self):
        out = list(self._msgs)
        self._msgs.clear()
        return out

    def send(self, msg) -> None:
        self.sent.append(msg)


class _DummyMP:
    def __init__(self) -> None:
        self.sent: list = []

    def mission_plan(self):
        return mp_pb2.MissionPlan(plan_id="plan-sead-1")

    def send(self, msg) -> None:
        self.sent.append(msg)


class _DummyC2:
    def criteria(self):
        return None


class _DummyMD:
    def __init__(self) -> None:
        self.records: dict = {}

    def record(self, key: str, value) -> None:
        self.records[key] = value


def _make_ctx(
    entity_id: str,
    params: dict,
    *,
    lat: float,
    lon: float,
    alt: float = 4500.0,
    vel: tuple[float, float, float] = (180.0, 0.0, 0.0),
    stores: list[entity_pb2.PayloadSpec] | None = None,
    dets=None,
    wez=None,
    acts=None,
    p2p_msgs=None,
    sim_time_us: int = 1_000_000,
    frame: int = 50,
):
    ports = SimpleNamespace(
        vi=_DummyVI(lat, lon, alt, vel),
        ms=_DummyMS(stores or [], dets=dets, wez=wez, acts=acts),
        p2p=_DummyP2P(p2p_msgs),
        mp=_DummyMP(),
        c2=_DummyC2(),
        md=_DummyMD(),
    )
    spec = SimpleNamespace(side=entity_pb2.SIDE_BLUE)
    return SimpleNamespace(
        entity_id=entity_id,
        params=params,
        ports=ports,
        spec=spec,
        sim_time_us=sim_time_us,
        frame=frame,
    )


def _sam_wez(pid: str = "agm0", r_opt: float = 18000.0) -> ms_pb2.WeaponEngagementZone:
    return ms_pb2.WeaponEngagementZone(
        payload_id=pid,
        range_optimal=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=r_opt)],
        range_max_guidance=[ms_pb2.WezRangeSample(azimuth_rad=0.0, range_m=25000.0)],
    )


def test_tc_agt_206_ea_jammer_activates_and_broadcasts_window() -> None:
    """EA 재머는 위협 외곽 선회 중 JammerCommand를 선행 활성화하고 P2P 재밍 창을 송신한다."""
    ma = SeadPackageDoctrine()
    ctx = _make_ctx(
        "ea-1",
        {
            "role": "ea_jammer",
            "target_id": "sam-1",
            "target_lat_deg": 37.65,
            "target_lon_deg": 128.45,
            "jam_activate_range_m": 25000.0,
        },
        lat=37.50,  # ~16.7 km south of sam-1
        lon=128.45,
        stores=[entity_pb2.PayloadSpec(id="jam0", type="jammer", count=0)],
    )
    ma.on_init(ctx)
    ma.on_step(ctx, 0.02)

    jam_cmds = [c for c in ctx.ports.ms.cmds if isinstance(c, ms_pb2.JammerCommand)]
    assert len(jam_cmds) == 1 and jam_cmds[0].enable is True
    jam_p2p = [
        m for m in ctx.ports.p2p.sent
        if isinstance(m, p2p_pb2.PeerAlgorithmMessage) and m.topic == SEAD_JAM_TOPIC
    ]
    assert len(jam_p2p) == 1
    body = json.loads(jam_p2p[0].payload.decode("utf-8"))
    assert body["active"] is True
    assert ctx.ports.md.records["sead_state"] == "JAMMING"


def test_tc_agt_206_sead_shooter_waits_jam_window_then_standoff_launch_and_breakaway() -> None:
    """타격기는 재밍 창 전 발사 억제 -> 수신 후 Stand-off(SAM WEZ 외곽 & AGM WEZ 내) 발사 -> 즉시 Breakaway."""
    ma = SeadPackageDoctrine()
    # sam-1(37.65, 128.45)로부터 ~14.5 km 남쪽: SAM WEZ(10 km) 바깥, AGM optimal(18 km) 안
    params = {
        "role": "sead_shooter",
        "target_id": "sam-1",
        "target_lat_deg": 37.65,
        "target_lon_deg": 128.45,
        "sam_wez_m": 10000.0,
        "require_jam_window": True,
    }
    ctx = _make_ctx(
        "sead-1",
        params,
        lat=37.52,
        lon=128.45,
        stores=[entity_pb2.PayloadSpec(id="agm0", type="agm_standoff", count=2)],
        wez=[_sam_wez("agm0", 18000.0)],
        sim_time_us=1_000_000,
    )
    ma.on_init(ctx)

    # 1) 재밍 창 미수신 -> 발사 금지, HOLD_OUTSIDE_WEZ
    ma.on_step(ctx, 0.02)
    assert not any(isinstance(c, ms_pb2.StrikeCommand) for c in ctx.ports.ms.cmds)
    assert ma.state == "HOLD_OUTSIDE_WEZ"

    # 2) EA 재밍 창 수신 -> Stand-off 발사 + 즉시 BREAKAWAY (남쪽 180 deg 이탈)
    ctx.sim_time_us = 2_000_000
    ctx.ports.p2p._msgs.append(
        p2p_pb2.PeerAlgorithmMessage(
            topic=SEAD_JAM_TOPIC,
            payload=json.dumps({"sender": "ea-1", "active": True}).encode("utf-8"),
        )
    )
    ma.on_step(ctx, 0.02)
    strikes = [c for c in ctx.ports.ms.cmds if isinstance(c, ms_pb2.StrikeCommand)]
    assert len(strikes) == 1
    assert strikes[0].payload_id == "agm0"
    assert strikes[0].target_id == "sam-1"
    assert ma.state == "BREAKAWAY"
    assert 160.0 <= ctx.ports.vi.cmds[-1].hsa.heading_deg <= 200.0


def test_tc_agt_206_isr_bda_alive_triggers_retarget_and_pmr() -> None:
    """ISR/BDA는 탄착 후 표적이 살아 있으면 P2P BDA(alive)와 MA_PlanModificationRequest(DEC-130)를 발행한다."""
    ma = SeadPackageDoctrine()
    sam_det = ms_pb2.Detection(
        target_id="sam-1",
        side=entity_pb2.SIDE_RED,
        position=common_pb2.Geodetic(lat_deg=37.65, lon_deg=128.45, alt_m=0.0),
    )
    ctx = _make_ctx(
        "isr-1",
        {
            "role": "isr_bda",
            "target_id": "sam-1",
            "target_lat_deg": 37.65,
            "target_lon_deg": 128.45,
            "bda_delay_s": 1.0,
        },
        lat=37.60,
        lon=128.45,
        stores=[entity_pb2.PayloadSpec(id="cam0", type="camera", count=0)],
        dets=[sam_det],
        sim_time_us=10_000_000,
    )
    ma.on_init(ctx)

    # 탄착 보고 수신
    ctx.ports.p2p._msgs.append(
        p2p_pb2.PeerAlgorithmMessage(
            topic=SEAD_STRIKE_TOPIC,
            payload=json.dumps({"sender": "sead-1", "state": "impact"}).encode("utf-8"),
        )
    )
    ma.on_step(ctx, 0.02)
    assert ma.state == "BDA_ASSESS"

    # bda_delay_s 경과 후에도 sam-1이 계속 탐지됨 -> alive 재지정 + PlanModificationRequest
    ctx.sim_time_us = 11_500_000
    ctx.frame = 575
    ma.on_step(ctx, 0.02)
    assert ma.state == "BDA_RETARGET"

    bda_msgs = [
        m for m in ctx.ports.p2p.sent
        if isinstance(m, p2p_pb2.PeerAlgorithmMessage) and m.topic == SEAD_BDA_TOPIC
    ]
    assert len(bda_msgs) == 1
    assert json.loads(bda_msgs[0].payload.decode("utf-8"))["status"] == "alive"

    pmrs = [m for m in ctx.ports.mp.sent if isinstance(m, mp_pb2.PlanModificationRequest)]
    assert len(pmrs) == 1
    assert pmrs[0].source == "AUTO_RETARGET"
    assert len(pmrs[0].added_tasks) == 1


def test_tc_agt_206_l1_boundary_ast_clean() -> None:
    """DEC-013 / C4: sead_package_doctrine.py에 금지 import 및 버스 키 리터럴이 없음을 검증."""
    src_path = Path(__file__).resolve().parents[1] / "src" / "swarm_algorithms" / "sead_package_doctrine.py"
    text = src_path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    forbidden = ("zenoh", "swarm_core", "swarm_agent", "experiments")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(forbidden)
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(forbidden)
    for prefix in ("truth/", "sim/ctrl/", "link/", "swarm/", "onboard/", "onboard_batch/"):
        assert prefix not in text

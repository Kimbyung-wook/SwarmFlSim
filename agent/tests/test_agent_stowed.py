"""TC-AGT-184: 모기 발사 독립 FPV 예약 슬롯(stowed/dormant) 런타임 지연 활성화 및 onboard MissionPlan 수신 (IMP-AGT-076, DEC-138)."""

from swarm.v1 import c2_pb2, entity_pb2, fa_pb2, mp_pb2, sim_pb2, vi_pb2
from swarm_agent.plugins import PluginRegistry
from swarm_agent.testing import Harness, make_scenario
from swarm_api import MissionAutonomy, keys, protobuf_encoding

CARRIER = "uav-001"
FPV = "wpn-uav-001-01"


class SpyMa(MissionAutonomy):
    """on_init / on_step / on_shutdown 호출 시점과 수신한 MissionPlan을 기록하는 시험용 MA."""

    def __init__(self) -> None:
        self.init_frames: list[int] = []
        self.step_frames: list[int] = []
        self.shutdown_count = 0
        self.plans_at_init: list[mp_pb2.MissionPlan | None] = []
        self.plans_at_step: list[mp_pb2.MissionPlan | None] = []

    def on_init(self, ctx) -> None:
        self.init_frames.append(ctx.frame)
        self.plans_at_init.append(ctx.ports.mp.mission_plan())

    def on_step(self, ctx) -> None:
        self.step_frames.append(ctx.frame)
        self.plans_at_step.append(ctx.ports.mp.mission_plan())
        nav = ctx.ports.vi.nav()
        if nav is not None:
            cmd = vi_pb2.FlightCommand(command_id=f"{ctx.entity_id}-spy")
            cmd.hsa.heading_deg = 90.0
            cmd.hsa.speed_mps = 25.0
            cmd.hsa.altitude_m = nav.kinematics.position.alt_m
            ctx.ports.vi.command(cmd)

    def on_shutdown(self, ctx) -> None:
        self.shutdown_count += 1


def _make_stowed_scenario() -> sim_pb2.Scenario:
    sc = make_scenario(1, "hold")
    fpv = sc.entities.add(
        id=FPV,
        kind=entity_pb2.ENTITY_KIND_FPV,
        side=entity_pb2.SIDE_BLUE,
        dynamics=entity_pb2.DYNAMICS_KIND_DOF3,
        airframe="skywalker_x8",
        controlling_gcs="gcs-01",
        stowed=True,
        carrier_entity=CARRIER,
        carrier_payload_id="fpv0",
    )
    fpv.initial.position.lat_deg = 37.5
    fpv.initial.position.lon_deg = 127.0
    fpv.initial.position.alt_m = 500.0
    fpv.initial.velocity_ned_mps.x = 25.0
    fpv.autonomy.ma_plugin = "spy_fpv"
    fpv.payloads.add(id="cam0", type="camera", profile="eo_basic", count=0)
    return sc


def test_tc_agt_184_stowed_dormant_then_deploy_with_onboard_mission_plan():
    """stowed 중 on_init·on_step·송신·제어 0건 → 첫 NavigationBatch 프레임에 즉시 활성화 + MissionPlan 수신 + ControlBatch 발행."""
    instances: list[SpyMa] = []

    class TrackedSpy(SpyMa):
        def __init__(self) -> None:
            super().__init__()
            instances.append(self)

    sc = _make_stowed_scenario()
    reg = PluginRegistry(extra_ma={"spy_fpv": TrackedSpy})
    h = Harness(sc, registry=reg)

    # 1) load() 시 stowed 기체도 onboard/<fpv>/*(MissionPlan 포함)와 rx/** 구독을 미리 열어둔다 (DEC-100)
    sub_exprs = {s.keyexpr for s in h.rt._vehicle_subs}
    assert keys.onboard(FPV, "MissionPlan") in sub_exprs
    assert keys.rx_all(FPV) in sub_exprs

    v_fpv = h.rt.vehicles[FPV]
    assert v_fpv.dormant is True
    assert v_fpv.ma_initialized is False
    assert len(instances) == 1
    spy = instances[0]

    tx_fpv: list[str] = []
    controls: list[list[str]] = []
    dones: list[sim_pb2.FrameDone] = []
    h.bus.subscribe(f"swarm/{FPV}/tx/**", lambda s: tx_fpv.append(s.key))
    h.bus.subscribe(keys.CONTROL_BATCH_ALL, lambda s: controls.append(
        [c.header.source for c in fa_pb2.ControlBatch.FromString(s.payload).controls]
    ))
    h.bus.subscribe(keys.clock_done("agent-0"), lambda s: dones.append(sim_pb2.FrameDone.FromString(s.payload)))

    # 2) 미발사(stowed) 상태: Core가 NavigationBatch에서 FPV를 제외한다 (nav_outage로 모사)
    h.core.nav_outage = {FPV}
    h.core.step(5)

    assert v_fpv.dormant is True
    assert v_fpv.ma_initialized is False
    assert spy.init_frames == []
    assert spy.step_frames == []
    assert tx_fpv == []
    assert h.rt._tx_count.get(FPV, 0) == 0
    assert all(d.sent_count.get(FPV, 0) == 0 for d in dones)
    assert all(FPV not in batch for batch in controls)
    assert all(CARRIER in batch for batch in controls)

    # 3) 프레임 5: 발사(deploy) — Core가 onboard/<fpv>/MissionPlan 발행 후 NavigationBatch에 FPV 포함
    deploy_frame = h.core.frame
    assert deploy_frame == 5
    plan = mp_pb2.MissionPlan(plan_id="deploy-plan-1")
    plan.header.source = "core"
    plan.header.frame = deploy_frame
    plan.header.sim_time_us = deploy_frame * h.core.dt_us
    task = plan.tasks.add(task_id="strike-deploy-1", assignees=[FPV])
    task.strike.target_id = "tgt-01"
    task.strike.aim_point.lat_deg = 37.51
    task.strike.aim_point.lon_deg = 127.01
    task.strike.aim_point.alt_m = 0.0
    h.bus.put(keys.onboard(FPV, "MissionPlan"), plan.SerializeToString(), protobuf_encoding("swarm.v1.MissionPlan"))

    h.core.nav_outage = set()
    h.core.step(1)

    # 첫 NavigationBatch 수신 프레임에 즉시 활성화 + 지연된 on_init 1회 + MissionPlan 수신 + on_step + ControlBatch + GCS 보고
    assert v_fpv.dormant is False
    assert v_fpv.ma_initialized is True
    assert spy.init_frames == [deploy_frame]
    assert spy.step_frames == [deploy_frame]
    assert spy.plans_at_init[0] is not None
    assert spy.plans_at_init[0].plan_id == "deploy-plan-1"
    assert len(spy.plans_at_init[0].tasks) == 1
    assert spy.plans_at_init[0].tasks[0].strike.target_id == "tgt-01"
    assert FPV in controls[-1]
    assert len(tx_fpv) > 0
    assert any(k.endswith("/vi/FlightCapability") for k in tx_fpv)
    assert dones[-1].sent_count.get(FPV, 0) == len(tx_fpv)

    # 4) 이후 프레임에서도 on_init 중복 호출 없이 정상 동작
    h.core.step(2)
    assert spy.init_frames == [deploy_frame]
    assert spy.step_frames == [deploy_frame, deploy_frame + 1, deploy_frame + 2]
    assert FPV in controls[-1]

    h.rt.close()
    assert spy.shutdown_count == 1


def test_tc_agt_184_never_deployed_skips_shutdown():
    """끝까지 발사되지 않은 stowed 기체는 teardown 시 on_shutdown을 호출하지 않는다."""
    instances: list[SpyMa] = []

    class TrackedSpy(SpyMa):
        def __init__(self) -> None:
            super().__init__()
            instances.append(self)

    sc = _make_stowed_scenario()
    h = Harness(sc, registry=PluginRegistry(extra_ma={"spy_fpv": TrackedSpy}))
    h.core.nav_outage = {FPV}
    h.core.step(3)
    h.rt.close()
    assert instances[0].init_frames == []
    assert instances[0].step_frames == []
    assert instances[0].shutdown_count == 0

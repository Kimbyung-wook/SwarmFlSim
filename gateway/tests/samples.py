"""시험용 내부 메시지 표본과 rx 주입 도우미"""
from __future__ import annotations

from google.protobuf.message import Message
from swarm.v1 import c2_pb2, common_pb2, entity_pb2, link_pb2, ms_pb2, options_pb2, p2p_pb2, sim_pb2, vi_pb2
from swarm_api import keys
from swarm_api.bus import protobuf_encoding

GCS = "gcs-01"
UAV = "uav-001"

_IFACE = {v: k for k, v in {
    "c2": options_pb2.L1_INTERFACE_C2, "vi": options_pb2.L1_INTERFACE_VI, "ms": options_pb2.L1_INTERFACE_MS,
    "mp": options_pb2.L1_INTERFACE_MP, "p2p": options_pb2.L1_INTERFACE_P2P}.items()}


def _h(msg: Message, src: str = UAV) -> Message:
    msg.header.source = src
    msg.header.sim_time_us = 1_000_000
    return msg


def nav() -> vi_pb2.NavigationReport:
    m = _h(vi_pb2.NavigationReport())
    m.kinematics.position.lat_deg, m.kinematics.position.lon_deg, m.kinematics.position.alt_m = 37.5, 128.0, 1500
    m.kinematics.velocity_ned_mps.x = 20.0
    m.kinematics.velocity_ned_mps.y = -3.0
    m.kinematics.velocity_ned_mps.z = -1.0
    # 진북 기준 90° 방향(동쪽), 롤 0, 피치 0: q = (cos 45°, 0, 0, sin 45°)
    m.kinematics.attitude.w, m.kinematics.attitude.z = 0.7071067811865476, 0.7071067811865476
    m.position_sigma_m = 3.0
    return m


def system_status() -> vi_pb2.SystemStatus:
    m = _h(vi_pb2.SystemStatus(health=vi_pb2.HEALTH_DEGRADED, energy_frac=0.7))
    m.subsystems.add(name="engine", health=vi_pb2.HEALTH_NOMINAL)
    m.subsystems.add(name="cam0", health=vi_pb2.HEALTH_DEGRADED)
    return m


def flight_command_status() -> vi_pb2.FlightCommandStatus:
    return _h(vi_pb2.FlightCommandStatus(command_id="fc-7", state=common_pb2.COMMAND_STATE_REJECTED,
                                         reason="speed above limit"))


def flight_capability() -> vi_pb2.FlightCapability:
    return _h(vi_pb2.FlightCapability(min_speed_mps=15, max_speed_mps=35, supports_hsa=True,
                                      supports_waypoint=True, supports_curve=True))


def task_status() -> c2_pb2.TaskStatus:
    return _h(c2_pb2.TaskStatus(task_id="task-3", state=common_pb2.COMMAND_STATE_EXECUTING, progress=0.4))


def approval_request() -> c2_pb2.ApprovalRequest:
    return _h(c2_pb2.ApprovalRequest(request_id="req-1", task_id="task-9", target_id="tgt-001",
                                     description="strike approval"))


def peer_status() -> p2p_pb2.PeerStatus:
    m = _h(p2p_pb2.PeerStatus(current_task_id="task-3", group_id="grp-a", energy_frac=0.8))
    m.kinematics.position.lat_deg, m.kinematics.position.lon_deg, m.kinematics.position.alt_m = 37.5, 128.0, 520
    m.kinematics.velocity_ned_mps.y = 22.0
    return m


def leader_update() -> p2p_pb2.LeaderUpdate:
    return _h(p2p_pb2.LeaderUpdate(group_id="grp-a", leader="uav-002", term=4))


def track_share() -> p2p_pb2.TrackShare:
    m = _h(p2p_pb2.TrackShare(track_id="trk-1", target_id="tgt-001", kind=entity_pb2.ENTITY_KIND_GROUND_TARGET))
    m.position.lat_deg, m.position.lon_deg, m.position.alt_m = 37.6, 128.1, 300
    m.velocity_ned_mps.x = 5.0
    return m


def sensor_activity() -> ms_pb2.SensorActivity:
    m = _h(ms_pb2.SensorActivity(payload_id="cam0", active=True, hfov_deg=30, vfov_deg=20, max_range_m=5000))
    m.boresight_ned.x, m.boresight_ned.z = 0.8, 0.6
    return m


def jammer_activity() -> ms_pb2.JammerActivity:
    m = _h(ms_pb2.JammerActivity(payload_id="jam0", active=True))
    m.zone.radius_m = 2000
    return m


def strike_activity() -> ms_pb2.StrikeActivity:
    return _h(ms_pb2.StrikeActivity(payload_id="sta1", weapon_entity="wpn-uav-001-1",
                                    state=ms_pb2.STRIKE_STATE_LAUNCHED))


def store_loadout() -> ms_pb2.StoreLoadout:
    m = _h(ms_pb2.StoreLoadout())
    m.stores.add(id="sta1", type="agm_short", count=2)
    return m


def raft_vote_request() -> p2p_pb2.RaftVoteRequest:
    return _h(p2p_pb2.RaftVoteRequest(
        request_id="rv-1", group_id="grp-a", candidate=UAV, term=3, last_log_index=5, last_log_term=2))


def raft_vote_response() -> p2p_pb2.RaftVoteResponse:
    return _h(p2p_pb2.RaftVoteResponse(
        request_id="rv-1", group_id="grp-a", term=3, vote_granted=True,
        state=common_pb2.COMMAND_STATE_COMPLETED))


def raft_append_entries() -> p2p_pb2.RaftAppendEntries:
    return _h(p2p_pb2.RaftAppendEntries(
        request_id="rae-1", group_id="grp-a", leader=UAV, term=3, commit_index=5))


def group_assignment_status() -> c2_pb2.GroupAssignmentStatus:
    return _h(c2_pb2.GroupAssignmentStatus(
        command_id="pkg-cmd-1", group_id="grp-a", state=common_pb2.COMMAND_STATE_ACCEPTED))


def system_notification() -> c2_pb2.SystemNotification:
    return _h(c2_pb2.SystemNotification(
        notification_id="notif-1",
        kind=c2_pb2.NOTIFICATION_KIND_LINK_LOST,
        severity=c2_pb2.NOTIFICATION_SEVERITY_WARNING,
        subject_ids=[UAV],
        message="GCS link lost on uav-001",
        related_id="link-gcs",
    ))


def weapon_engagement_zone() -> ms_pb2.WeaponEngagementZone:
    m = _h(ms_pb2.WeaponEngagementZone(
        wez_id="wez-1", payload_id="sta1", target_id="tgt-001",
        time_to_release_s=4.5, fov_half_angle_rad=0.5))
    for field, r in (
        ("range_minimum", 500.0), ("range_turn_and_run", 3000.0), ("range_prob_intercept", 4500.0),
        ("range_max_guidance", 6000.0), ("range_optimal", 5000.0), ("range_max_aero", 8000.0),
    ):
        getattr(m, field).add(azimuth_rad=0.0, range_m=r)
    return m


# 1단계에서 내보내는 STD 상태 메시지 → 기대 UCI 메시지명
EXPORT_SAMPLES = {
    "MA_NavigationReport": nav,
    "SystemStatus": system_status,
    "MA_FlightCommandStatus": flight_command_status,
    "MA_FlightCapability": flight_capability,
    "MA_TaskStatus": task_status,
    "MA_ApprovalRequest": approval_request,
    "MA_PackageManagementCommandStatus": group_assignment_status,
    "MA_SystemNotification": system_notification,
    "MA_PackagePartnerStatusReport": peer_status,
    "MA_LeaderUpdateRequest": leader_update,
    "MA_RaftVoteRequest": raft_vote_request,
    "MA_RaftVoteRequestStatus": raft_vote_response,
    "MA_RaftAppendEntriesRequest": raft_append_entries,
    "MA_Entity": track_share,
    "PO_Activity": sensor_activity,
    "EA_Activity": jammer_activity,
    "StrikeActivity": strike_activity,
    "StoreLoadoutConfiguration": store_loadout,
    "MA_WEZ": weapon_engagement_zone,
}


# uci_also로 함께 나가는 UCI 메시지 (proto 옵션과 같아야 한다, DEC-072, DEC-141)
ALSO = {
    "MA_NavigationReport": ("MA_PositionReport", "PositionReport"),
    "MA_PackagePartnerStatusReport": ("MA_PositionReport",),
    "MA_FlightCapability": ("MA_FlightCapabilityStatus",),
    "SystemStatus": ("SubsystemStatus",),
}


def iface_of(msg: Message) -> str:
    return _IFACE[msg.DESCRIPTOR.GetOptions().Extensions[options_pb2.l1]]


def envelope(msg: Message, dst: str = GCS) -> link_pb2.LinkEnvelope:
    env = link_pb2.LinkEnvelope(dst=[dst], iface=msg.DESCRIPTOR.GetOptions().Extensions[options_pb2.l1],
                                msg_type=msg.DESCRIPTOR.full_name, payload=msg.SerializeToString(),
                                rx_time_us=1_000_000)
    env.header.source = msg.header.source
    return env


def rx_key(msg: Message, dst: str = GCS) -> str:
    return keys.rx(dst, keys.Iface(iface_of(msg)), msg.DESCRIPTOR.name)


# 시험 시나리오의 기체 (D-35: 외부 명령은 시나리오·수신 보고에 있는 기체만 가리킬 수 있다)
FLEET = (UAV, "uav-002", "uav-003")


def scenario_bytes(*uavs: str, name: str = "test", others: tuple[tuple[str, int], ...] = (),
                   epoch_utc_us: int = 0) -> bytes:
    sc = sim_pb2.Scenario(name=name)
    sc.run.epoch_utc_us = epoch_utc_us             # 0이면 기준 시각 없음 (DEC-098)
    sc.entities.add(id=GCS, kind=entity_pb2.ENTITY_KIND_GCS)
    for u in uavs or FLEET:
        sc.entities.add(id=u, kind=entity_pb2.ENTITY_KIND_UAV, controlling_gcs=GCS)
    for eid, kind in others:
        sc.entities.add(id=eid, kind=kind)
    return sc.SerializeToString()


def load_scenario(bus, *uavs: str, **kw) -> None:
    """Core가 sim/ctrl/scenario에 다시 발행하는 시나리오를 흉내 낸다"""
    bus.put(keys.SIM_CTRL_SCENARIO, scenario_bytes(*uavs, **kw), protobuf_encoding("swarm.v1.Scenario"))


def deliver(bus, msg: Message, dst: str = GCS) -> None:
    """FakeDatalink 대신 rx 키에 LinkEnvelope를 직접 싣는다"""
    env = envelope(msg, dst)
    bus.put(rx_key(msg, dst), env.SerializeToString(), protobuf_encoding(env.DESCRIPTOR.full_name))

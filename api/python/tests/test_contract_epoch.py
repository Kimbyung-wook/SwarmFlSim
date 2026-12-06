"""TC-API-010/011/013: 모의 시각 기준 RunSpec.epoch_utc_us (DEC-098) 및 계약 0.25.0/0.26.0 스키마 검증"""
import swarm_api
from swarm.v1 import c2_pb2, entity_pb2, ms_pb2, options_pb2, p2p_pb2, sim_pb2, vi_pb2


def test_contract_version():
    assert swarm_api.CONTRACT_VERSION == "0.26.0"


def test_epoch_field_roundtrip_and_default():
    sc = sim_pb2.Scenario()
    assert sc.run.epoch_utc_us == 0  # 0 = 비어 있음, Core가 적재 때 채움
    sc.run.epoch_utc_us = 1_767_225_600_000_000  # 2026-01-01T00:00:00Z
    back = sim_pb2.Scenario.FromString(sc.SerializeToString())
    assert back.run.epoch_utc_us == 1_767_225_600_000_000


def test_contract_025_std_messages_and_options():
    expected = {
        p2p_pb2.RaftVoteRequest: "MA_RaftVoteRequest",
        p2p_pb2.RaftVoteResponse: "MA_RaftVoteRequestStatus",
        p2p_pb2.RaftAppendEntries: "MA_RaftAppendEntriesRequest",
        c2_pb2.GroupAssignment: "MA_PackageManagementCommand",
        c2_pb2.GroupAssignmentStatus: "MA_PackageManagementCommandStatus",
        c2_pb2.SystemNotification: "MA_SystemNotification",
        ms_pb2.WeaponEngagementZone: "MA_WEZ",
    }
    for cls, uci_name in expected.items():
        opts = cls.DESCRIPTOR.GetOptions()
        assert opts.Extensions[options_pb2.uci_name] == uci_name
        assert opts.Extensions[options_pb2.mapping] == options_pb2.MAPPING_CLASS_STD

    sa = ms_pb2.StrikeActivity(payload_id="wpn-1", weapon_entity="wpn-uav-001-01", time_to_impact_s=12.5)
    assert sa.HasField("time_to_impact_s")
    assert sa.time_to_impact_s == 12.5


def test_contract_026_kinematic_acceleration():
    ks = entity_pb2.KinematicState()
    assert not ks.HasField("acceleration_ned_mps2")
    assert (ks.acceleration_ned_mps2.x, ks.acceleration_ned_mps2.y, ks.acceleration_ned_mps2.z) == (0.0, 0.0, 0.0)

    nav = vi_pb2.NavigationReport()
    nav.kinematics.acceleration_ned_mps2.x = 1.25
    nav.kinematics.acceleration_ned_mps2.y = -3.5
    nav.kinematics.acceleration_ned_mps2.z = 0.5
    back = vi_pb2.NavigationReport.FromString(nav.SerializeToString())
    assert back.kinematics.HasField("acceleration_ned_mps2")
    assert back.kinematics.acceleration_ned_mps2.x == 1.25
    assert back.kinematics.acceleration_ned_mps2.y == -3.5
    assert back.kinematics.acceleration_ned_mps2.z == 0.5

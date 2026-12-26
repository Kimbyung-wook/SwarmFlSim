"""P2P 변환기 (IMP-GW-007). GCS도 받는 기체 간 공유(브로드캐스트) 메시지를 UCI로 내보낸다."""
from __future__ import annotations

import math

from swarm.v1 import common_pb2, entity_pb2, p2p_pb2

from .base import ConvContext, ConversionError, Converter, finite, label_ok, lon_rad, rad, register

_REQUEST_PROCESSING = {
    common_pb2.COMMAND_STATE_UNSPECIFIED: "COMPLETED",
    common_pb2.COMMAND_STATE_ACCEPTED: "QUEUED",
    common_pb2.COMMAND_STATE_EXECUTING: "PROCESSING",
    common_pb2.COMMAND_STATE_COMPLETED: "COMPLETED",
    common_pb2.COMMAND_STATE_REJECTED: "REJECTED",
    common_pb2.COMMAND_STATE_FAILED: "FAILED",
    common_pb2.COMMAND_STATE_CANCELLED: "CANCELED",
}

_UINT32_MAX = 0xFFFFFFFF


def _uint32(value: int, field: str) -> int:
    if value < 0 or value > _UINT32_MAX:
        raise ConversionError(f"{field} out of xs:unsignedInt range: {value}")
    return int(value)

_IDENTITY = {
    entity_pb2.SIDE_BLUE: "FRIEND",
    entity_pb2.SIDE_RED: "HOSTILE",
    entity_pb2.SIDE_NEUTRAL: "NEUTRAL",
}

_ENVIRONMENT = {
    entity_pb2.ENTITY_KIND_UAV: "AIR",
    entity_pb2.ENTITY_KIND_AIR_TARGET: "AIR",
    entity_pb2.ENTITY_KIND_MISSILE: "AIR",
    entity_pb2.ENTITY_KIND_FPV: "AIR",
    entity_pb2.ENTITY_KIND_GCS: "GROUND",
    entity_pb2.ENTITY_KIND_GROUND_TARGET: "GROUND",
    entity_pb2.ENTITY_KIND_JAMMER_SITE: "GROUND",
}


@register
class PeerStatusConverter(Converter):
    """패키지(그룹) 동료 상태. 공개 XSD의 MA_PackagePartnerStatusReport에는 운동 상태 필드가 없어
    그룹·참여 상태만 싣는다. 위치·운동 상태는 uci_also의 MA_PositionReport로 따로 나간다 (DEC-072)."""
    proto = "swarm.v1.PeerStatus"

    def to_uci(self, msg: p2p_pb2.PeerStatus, ctx: ConvContext) -> dict:
        group = msg.group_id or msg.header.source
        return {
            "CommandID": ctx.ids.ref("command", f"{group}/partner-status"),
            "PackageID": ctx.ids.ref("package", group),
            "PackageStatus": "PROCESSING",
            "SystemStatus": [{"SystemID": ctx.system(msg.header.source),
                              "PackagePartnerStatus": "PROCESSING"}],
        }


@register
class LeaderUpdateConverter(Converter):
    proto = "swarm.v1.LeaderUpdate"

    def to_uci(self, msg: p2p_pb2.LeaderUpdate, ctx: ConvContext) -> dict:
        request: dict = {"RequestingSystemID": ctx.system(msg.header.source),
                         "Applicability": {"ApplicablePackageID": ctx.ids.ref("package", msg.group_id)}}
        if msg.leader:
            request["ProposedLeaderID"] = ctx.system(msg.leader)
        return {
            "RequestID": ctx.ids.ref("request", f"{msg.group_id}/leader/{msg.term}"),
            "RequestState": "NEW",
            "Status": "ASSIGN",
            "Request": request,
        }


@register
class TrackShareConverter(Converter):
    proto = "swarm.v1.TrackShare"

    def to_uci(self, msg: p2p_pb2.TrackShare, ctx: ConvContext) -> dict:
        ts = ctx.sim_ts(msg.observed_time_us) if msg.observed_time_us else ctx.ts()   # 관측 모의 시각 (D-36)
        p = msg.position
        finite(p.lat_deg, p.lon_deg, p.alt_m)
        v = msg.velocity_ned_mps
        identity: dict = {
            "Standard": [{"StandardIdentity": "UNKNOWN", "Confidence": 50.0}],
            "IdentityTimestamp": ts,
        }
        env = _ENVIRONMENT.get(msg.kind)
        if env:
            identity["Environment"] = [{"Environment": env, "Confidence": 100.0}]
        code = ctx.codes.platforms.get(entity_pb2.EntityKind.Name(msg.kind).removeprefix("ENTITY_KIND_"))
        if code is not None and (code.category or env):   # 번호표에 있는 종류만 (IMP-GW-040)
            platform: dict = {"PlatformType": code.platform_type, "PlatformTypeCategory": code.category or env}
            if code.threat:
                platform["ThreatType"] = code.threat
            platform["Confidence"] = 100.0
            identity["Platform"] = [platform]
        out: dict = {
            "EntityID": ctx.ids.ref("entity", msg.track_id),
            "CreationTimestamp": {"DateTime": ts},
            "Source": {"SystemID": ctx.system(msg.header.source), "SourceType": "FUSION_SYSTEM"},
            "EntityStatus": "CONFIRMED",
            "Identity": identity,
            "Mobility": "MOVER" if math.hypot(v.x, v.y, v.z) > 0.5 else "UNDETERMINED",
            "Kinematics": {
                "KinematicsTimeStamp": ts,
                "Position": {"FixedPositionType": {"FixedPoint": {
                    "Latitude": rad(p.lat_deg), "Longitude": lon_rad(p.lon_deg), "Altitude": p.alt_m,
                    "AltitudeReference": "MSL"}}},
                "Velocity": {"NorthSpeed": v.x, "EastSpeed": v.y, "DownSpeed": v.z},
            },
        }
        if msg.target_id:
            out["AssociatedID"] = [ctx.ids.ref("entity", msg.target_id)]
        return out


@register
class RaftVoteRequestConverter(Converter):
    """P2P 경량 Raft 투표 요청 (DEC-115, ActionRequest-2)"""
    proto = "swarm.v1.RaftVoteRequest"

    def to_uci(self, msg: p2p_pb2.RaftVoteRequest, ctx: ConvContext) -> dict:
        candidate = msg.candidate or msg.header.source
        if not candidate:
            raise ConversionError("candidate is empty")
        req_id = msg.request_id or f"{msg.group_id}/vote/{msg.term}/{candidate}"
        out: dict = {
            "RequestID": ctx.ids.ref("request", req_id),
            "RequestState": "NEW",
            "PackageID": ctx.ids.ref("package", msg.group_id or candidate),
            "CandidateID": ctx.system(candidate),
            "Term": _uint32(msg.term, "term"),
        }
        if msg.last_log_index:
            out["LastLogIndex"] = _uint32(msg.last_log_index, "last_log_index")
        if msg.last_log_term:
            out["LastLogTerm"] = _uint32(msg.last_log_term, "last_log_term")
        return out


@register
class RaftVoteResponseConverter(Converter):
    """P2P 경량 Raft 투표 응답 (DEC-115, ActionRequest-2)"""
    proto = "swarm.v1.RaftVoteResponse"

    def to_uci(self, msg: p2p_pb2.RaftVoteResponse, ctx: ConvContext) -> dict:
        if not msg.request_id:
            raise ConversionError("request_id is empty")
        state = _REQUEST_PROCESSING.get(msg.state, "COMPLETED")
        out: dict = {
            "RequestID": ctx.ids.ref("request", msg.request_id),
            "RequestProcessingState": state,
            "Term": _uint32(msg.term, "term"),
            "VoteGranted": bool(msg.vote_granted),
        }
        if state in ("REJECTED", "FAILED", "CANCELED") and msg.reason:
            out["RequestProcessingStateReason"] = {
                "Reason": "CAPABILITY_PERFORMANCE",
                "Description": label_ok(msg.reason),
            }
        return out


@register
class RaftAppendEntriesConverter(Converter):
    """P2P 경량 Raft 리더 하트비트/로그 복제 요청 (DEC-115, ActionRequest-2)"""
    proto = "swarm.v1.RaftAppendEntries"

    def to_uci(self, msg: p2p_pb2.RaftAppendEntries, ctx: ConvContext) -> dict:
        leader = msg.leader or msg.header.source
        if not leader:
            raise ConversionError("leader is empty")
        req_id = msg.request_id or f"{msg.group_id}/append/{msg.term}/{leader}"
        out: dict = {
            "RequestID": ctx.ids.ref("request", req_id),
            "RequestState": "NEW",
            "PackageID": ctx.ids.ref("package", msg.group_id or leader),
            "LeaderID": ctx.system(leader),
            "Term": _uint32(msg.term, "term"),
        }
        if msg.commit_index:
            out["LeaderCommit"] = _uint32(msg.commit_index, "commit_index")
        return out

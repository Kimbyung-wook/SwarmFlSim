"""VI 상태 변환기 (IMP-GW-005). 기체 → GCS로 온 VI 상태를 UCI로 내보낸다."""
from __future__ import annotations

from swarm.v1 import common_pb2, vi_pb2

from ..envelope import to_ascii
from .base import AlsoConverter, ConvContext, Converter, label_ok, register, register_also

_HEALTH_STATE = {
    vi_pb2.HEALTH_NOMINAL: "OPERATIONAL",
    vi_pb2.HEALTH_DEGRADED: "DEGRADED",
    vi_pb2.HEALTH_FAILED: "FAILED",
}

_SUBSYSTEM_STATE = {
    vi_pb2.HEALTH_UNSPECIFIED: "UNKNOWN",
    vi_pb2.HEALTH_NOMINAL: "OPERATE",
    vi_pb2.HEALTH_DEGRADED: "DEGRADED",
    vi_pb2.HEALTH_FAILED: "OFF",
}

# CommandState → CommandProcessingStateEnum (RECEIVED, ACCEPTED, REJECTED, CANCELED)
_PROCESSING = {
    common_pb2.COMMAND_STATE_UNSPECIFIED: "RECEIVED",
    common_pb2.COMMAND_STATE_ACCEPTED: "ACCEPTED",
    common_pb2.COMMAND_STATE_EXECUTING: "ACCEPTED",
    common_pb2.COMMAND_STATE_COMPLETED: "ACCEPTED",
    common_pb2.COMMAND_STATE_REJECTED: "REJECTED",
    common_pb2.COMMAND_STATE_FAILED: "REJECTED",
    common_pb2.COMMAND_STATE_CANCELLED: "CANCELED",
}


@register
class NavigationReportConverter(Converter):
    """MA_NavigationReport는 항법 모드·연속 비행 가능 시간 보고다. 공개 XSD에 위치 필드가 없어
    kinematics는 여기 싣지 않는다. 위치는 uci_also의 MA_PositionReport로 따로 나간다 (DEC-072)."""
    proto = "swarm.v1.NavigationReport"

    def to_uci(self, msg: vi_pb2.NavigationReport, ctx: ConvContext) -> dict:
        return {
            "SystemID": ctx.system(msg.header.source),
            "Source": "ESTIMATED",            # 잡음이 섞인 항법 해 (PRP-SIM-003)
            "ContingencyLevel": "NORMAL",
            "Endurance": {},
        }


@register
class SystemStatusConverter(Converter):
    proto = "swarm.v1.SystemStatus"

    def to_uci(self, msg: vi_pb2.SystemStatus, ctx: ConvContext) -> dict:
        out = {
            "SystemID": ctx.system(msg.header.source),
            "SystemState": _HEALTH_STATE.get(msg.health, "INACTIVE"),
            "Source": "ACTUAL",
            "Communications": {"MissionCommunicationsState": "ACTIVE"},
        }
        if msg.subsystems:
            out["SubsystemID"] = [ctx.ids.ref("subsystem", f"{msg.header.source}/{s.name}")
                                  for s in msg.subsystems]
        return out


@register
class FlightCommandStatusConverter(Converter):
    proto = "swarm.v1.FlightCommandStatus"

    def to_uci(self, msg: vi_pb2.FlightCommandStatus, ctx: ConvContext) -> dict:
        state = _PROCESSING.get(msg.state, "RECEIVED")
        out: dict = {"CommandID": ctx.ids.ref("command", msg.command_id),
                     "CommandProcessingState": state}
        if state == "REJECTED":
            reason = {"Reason": "CAPABILITY_PERFORMANCE"}
            if msg.reason:
                reason["Description"] = label_ok(msg.reason)
            out["CommandProcessingStateReason"] = reason
        return out


@register
class FlightCapabilityConverter(Converter):
    proto = "swarm.v1.FlightCapability"

    def to_uci(self, msg: vi_pb2.FlightCapability, ctx: ConvContext) -> dict:
        kinds = ["MUST_FLY"]
        if msg.supports_hsa:
            kinds.append("HSA_CSA")
        if msg.supports_waypoint:
            kinds.append("WAYPOINT_FOLLOWING")
        if msg.supports_curve:
            kinds.append("CURVE_FOLLOWING")
        return {"Capability": [{
            "CapabilityID": ctx.ids.ref("capability", f"{msg.header.source}/flight"),
            "AcceptedInterface": ["CAPABILITY_COMMAND"],
            "CapabilityType": kinds,
        }]}


@register_also
class FlightCapabilityStatusConverter(AlsoConverter):
    """MA_FlightCapabilityStatus 변환기 (IMP-GW-053, DEC-141). FlightCapability에 uci_also로 붙는다."""
    uci = "MA_FlightCapabilityStatus"
    protos = ("swarm.v1.FlightCapability",)

    def to_uci(self, msg: vi_pb2.FlightCapability, ctx: ConvContext) -> dict:
        avail = "AVAILABLE" if (msg.supports_hsa or msg.supports_waypoint or msg.supports_curve) else "UNAVAILABLE"
        return {
            "CapabilityStatus": [{
                "CapabilityID": ctx.ids.ref("capability", f"{msg.header.source}/flight"),
                "AvailabilityInfo": {"Availability": avail},
            }]
        }


@register_also
class SubsystemStatusConverter(AlsoConverter):
    """SubsystemStatus 변환기 (IMP-GW-053, DEC-141). SystemStatus.subsystems 항목마다 개별 메시지를 낸다."""
    uci = "SubsystemStatus"
    protos = ("swarm.v1.SystemStatus",)

    def to_uci(self, msg: vi_pb2.SystemStatus, ctx: ConvContext) -> list[dict]:
        out: list[dict] = []
        for sub in msg.subsystems:
            raw_name = sub.name or "subsystem"
            model = "".join(ch if 0x20 <= ord(ch) <= 0x7E else "_" for ch in to_ascii(raw_name)).strip()[:32]
            if not model:
                model = "subsystem"
            out.append({
                "SubsystemID": ctx.ids.ref("subsystem", f"{msg.header.source}/{raw_name}"),
                "SubsystemState": _SUBSYSTEM_STATE.get(sub.health, "UNKNOWN"),
                "About": {"Model": model},
            })
        return out

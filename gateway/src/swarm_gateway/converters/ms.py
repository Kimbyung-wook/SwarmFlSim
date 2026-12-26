"""MS 활동 변환기 (IMP-GW-008). Agent 런타임이 GCS로 보내는 임무장비 상태(DEC-051)를 UCI로 내보낸다."""
from __future__ import annotations

import math

from swarm.v1 import ms_pb2

from .base import ConvContext, ConversionError, Converter, finite, rad, register


def _xsd_duration(seconds: float) -> str:
    """초 단위 시간을 W3C xs:duration 문자열로 변환한다 (DEC-124, MunitionInFlight.TimeToImpact)"""
    finite(seconds)
    sign = "-" if seconds < 0 else ""
    frac = f"{abs(seconds):.6f}".rstrip("0").rstrip(".")
    return f"{sign}PT{frac}S"


def _xsd_time_z(seconds: float) -> str:
    """초 단위 상대 시각을 UCI TimeType(xs:time, .+Z) 문자열로 변환한다 (DEC-119, TimeToRelease)"""
    finite(seconds)
    if seconds < 0 or seconds >= 86400:
        raise ConversionError(f"time_to_release_s out of xs:time range [0, 86400): {seconds}")
    total_us = round(seconds * 1_000_000)
    if total_us >= 86_400_000_000:
        total_us = 86_399_999_999
    hh, rem = divmod(total_us, 3_600_000_000)
    mm, rem = divmod(rem, 60_000_000)
    ss, us = divmod(rem, 1_000_000)
    return f"{hh:02d}:{mm:02d}:{ss:02d}.{us:06d}Z"


def _wez_ranges(samples, field: str) -> list[dict]:
    if not samples:
        raise ConversionError(f"WEZ_Data requires non-empty {field}")
    out = []
    for s in samples:
        finite(s.range_m, s.azimuth_rad)
        if s.range_m < 0:
            raise ConversionError(f"{field}: negative range {s.range_m}")
        az = math.atan2(math.sin(s.azimuth_rad), math.cos(s.azimuth_rad))
        out.append({"Range": float(s.range_m), "Azimuth": az})
    return out

_STRIKE_STATE = {
    ms_pb2.STRIKE_STATE_UNSPECIFIED: "ENABLED",
    ms_pb2.STRIKE_STATE_LAUNCHED: "ACTIVE_UNCONSTRAINED",
    ms_pb2.STRIKE_STATE_IMPACT: "COMPLETED",   # 유도 객체 도달 (DEC-067)
    ms_pb2.STRIKE_STATE_MISSED: "FAILED",
    ms_pb2.STRIKE_STATE_REJECTED: "FAILED",
}


def _activity(ctx: ConvContext, msg, active: bool, capability: str) -> dict:
    src = msg.header.source
    return {
        "ActivityID": ctx.ids.ref("activity", f"{src}/{msg.payload_id}/{capability}"),
        "CapabilityID": [ctx.ids.ref("capability", f"{src}/{msg.payload_id}")],
        "Interactive": False,
        "ActivityState": "ACTIVE_UNCONSTRAINED" if active else "DISABLED",
        "Basis": "ACTUAL",
    }


def _subsystem(ctx: ConvContext, msg) -> dict:
    return ctx.ids.ref("subsystem", f"{msg.header.source}/{msg.payload_id}")


@register
class SensorActivityConverter(Converter):
    proto = "swarm.v1.SensorActivity"

    def to_uci(self, msg: ms_pb2.SensorActivity, ctx: ConvContext) -> dict:
        act = _activity(ctx, msg, msg.active, "po")
        b = msg.boresight_ned
        finite(b.x, b.y, b.z, msg.hfov_deg, msg.vfov_deg, msg.max_range_m)
        if (b.x, b.y, b.z) != (0.0, 0.0, 0.0) and msg.hfov_deg > 0 and msg.vfov_deg > 0:
            az = math.atan2(b.y, b.x) % (2 * math.pi)
            el = math.atan2(-b.z, math.hypot(b.x, b.y))
            fov: dict = {"LOS": {"Azimuth": az, "Elevation": el},
                         "AzimuthWidth": rad(msg.hfov_deg), "ElevationWidth": rad(msg.vfov_deg),
                         "FOV_Timestamp": ctx.ts()}
            if msg.max_range_m > 0:
                fov["MaximumEffectiveRange"] = msg.max_range_m
            act["FOV"] = fov
        return {"SubsystemID": _subsystem(ctx, msg), "Activity": [act]}


@register
class JammerActivityConverter(Converter):
    """재밍 구역(Circle)은 EA_Activity의 공개 필드로 옮길 곳이 정해지지 않아 활동 상태만 싣는다."""
    proto = "swarm.v1.JammerActivity"

    def to_uci(self, msg: ms_pb2.JammerActivity, ctx: ConvContext) -> dict:
        act = _activity(ctx, msg, msg.active, "ea")
        act["EA_Details"] = {"Unassigned": {"Emission": [{}], "Activation": "PREEMPTIVE"}}
        return {"SubsystemID": _subsystem(ctx, msg), "Activity": [act]}


@register
class StrikeActivityConverter(Converter):
    proto = "swarm.v1.StrikeActivity"

    def to_uci(self, msg: ms_pb2.StrikeActivity, ctx: ConvContext) -> dict:
        src = msg.header.source
        weapon = msg.weapon_entity or "none"
        state = _STRIKE_STATE.get(msg.state, "ENABLED")
        released = msg.state != ms_pb2.STRIKE_STATE_UNSPECIFIED and msg.state != ms_pb2.STRIKE_STATE_REJECTED
        act = {
            "ActivityID": ctx.ids.ref("activity", f"{src}/{msg.payload_id}/{weapon}"),
            "CapabilityID": [ctx.ids.ref("capability", f"{src}/{msg.payload_id}")],
            "Interactive": False,
            "ActivityState": state,
            "Basis": "ACTUAL",
            "SelectedForKeyLoad": False,
            "WeaponArmed": released,
            "ReadyForRelease": False,
            "SelectedForRelease": released,
            "SelectedForJettison": False,
        }
        if msg.state in (ms_pb2.STRIKE_STATE_REJECTED, ms_pb2.STRIKE_STATE_MISSED):
            reason = {"Reason": "CONSTRAINT_OP"}
            if msg.reason:
                reason["Description"] = msg.reason[:1024]
            act["ActivityReason"] = reason
        if msg.HasField("time_to_impact_s"):
            act["MunitionInFlight"] = {"TimeToImpact": _xsd_duration(msg.time_to_impact_s)}
        return {"SubsystemID": _subsystem(ctx, msg), "Activity": [act]}


@register
class WeaponEngagementZoneConverter(Converter):
    """무장 교전 범위 변환기 (DEC-119). 자발 발행 시 request_id가 비어 있으면 wez_id+payload_id 기반 결정론적 UUID 부여"""
    proto = "swarm.v1.WeaponEngagementZone"

    def to_uci(self, msg: ms_pb2.WeaponEngagementZone, ctx: ConvContext) -> dict:
        wez_key = msg.wez_id or f"{msg.header.source}/{msg.payload_id}"
        req_key = msg.request_id or f"wez/{wez_key}/{msg.payload_id}"
        out: dict = {
            "WEZ_ID": ctx.ids.ref("wez", wez_key),
            "WEZ_RequestID": ctx.ids.ref("request", req_key),
        }
        if msg.payload_id:
            out["CapabilityID"] = ctx.ids.ref("capability", f"{msg.header.source}/{msg.payload_id}")
        out["WEZ_Data"] = {
            "RangeMinimum": _wez_ranges(msg.range_minimum, "RangeMinimum"),
            "RangeTurnAndRun": _wez_ranges(msg.range_turn_and_run, "RangeTurnAndRun"),
            "RangeProbabilityOfIntercept": _wez_ranges(msg.range_prob_intercept, "RangeProbabilityOfIntercept"),
            "RangeMaxGuidance": _wez_ranges(msg.range_max_guidance, "RangeMaxGuidance"),
            "RangeOptimal": _wez_ranges(msg.range_optimal, "RangeOptimal"),
            "RangeMaxAero": _wez_ranges(msg.range_max_aero, "RangeMaxAero"),
            "TimeToRelease": _xsd_time_z(msg.time_to_release_s),
        }
        return out


MAX_HARDPOINTS = 256   # 한 무장의 Hardpoint 상한 (잔량이 이보다 크면 Mnemonic의 수량만 맞다)


@register
class StoreLoadoutConverter(Converter):
    """무장마다 Loadout 하나. Mnemonic `id:typexN`은 그대로 둔다(호환).
    번호표(`ctx.codes.stores`)에 그 종류가 있으면 잔량만큼 Hardpoint(Location 1..N)를 붙이고
    각 Hardpoint(추상 StoreLoadoutItemPET → StoreLoadoutItemType)의 PossibleStore.Mission에 StoreType{번호, StoreCategory}와 종류 이름을 싣는다 (IMP-GW-040).
    잔량 0이면 Hardpoint 없음. 번호가 없으면 그 전과 같다"""
    proto = "swarm.v1.StoreLoadout"

    def to_uci(self, msg: ms_pb2.StoreLoadout, ctx: ConvContext) -> dict:
        out: dict = {"StoreLoadoutConfigurationID": ctx.ids.ref("loadout", msg.header.source)}
        loadout = []
        for s in msg.stores:
            item: dict = {"Mnemonic": f"{s.id}:{s.type}x{s.count}"[:256]}
            code = ctx.codes.stores.get(s.type)
            if code is not None and s.count > 0:
                mission = {"StoreType": {"StoreType": code.store_type, "StoreCategory": code.category},
                           "Mnemonic": s.type[:256] or s.id[:256]}
                item["Hardpoint"] = [{"$type": "StoreLoadoutItemType", "Location": i, "PossibleStore": [{"Mission": mission}]}
                                     for i in range(1, min(s.count, MAX_HARDPOINTS) + 1)]
            loadout.append(item)
        if loadout:
            out["Loadout"] = loadout
        return out

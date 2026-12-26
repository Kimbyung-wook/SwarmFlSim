"""외부 명령·계획이 가리킬 수 있는 기체 (IMP-GW-029, QA D-35).

Gateway가 받을 수 있는 정보로만 정한다. truth는 읽지 않는다.
- 시나리오: Core가 `sim/ctrl/scenario`에 다시 발행하는 `Scenario`의 `ENTITY_KIND_UAV` 엔티티 (늦게 켠 참여자도 받는다)
- 수신 보고: GCS rx(`swarm/<gcs>/rx/**`)로 보고를 보낸 엔티티(`LinkEnvelope.header.source`)

시나리오가 바뀌면(엔티티 목록이 다르면) 두 목록을 모두 새로 시작한다.
"""
from __future__ import annotations

import logging
import threading

from google.protobuf.message import DecodeError
from swarm.v1 import c2_pb2, entity_pb2, sim_pb2

log = logging.getLogger("swarm_gateway")

COMMANDABLE_KINDS = (entity_pb2.ENTITY_KIND_UAV, entity_pb2.ENTITY_KIND_FPV)
NON_FRIENDLY_SIDES = (entity_pb2.SIDE_RED, entity_pb2.SIDE_NEUTRAL)


class KnownEntities:
    def __init__(self, gcs: str):
        self.gcs = gcs
        self._scenario: frozenset[str] = frozenset()
        self._reported: set[str] = set()
        self._packages: dict[str, list[str]] = {}
        self._lock = threading.Lock()

    def on_scenario(self, payload: bytes | sim_pb2.Scenario) -> bool:
        """sim/ctrl/scenario 표본(바이트 또는 해석한 Scenario). 해석하지 못하면 False"""
        if isinstance(payload, sim_pb2.Scenario):
            sc = payload
        else:
            sc = sim_pb2.Scenario()
            try:
                sc.ParseFromString(payload)
            except DecodeError:
                return False
        ids = frozenset(e.id for e in sc.entities
                        if e.kind in COMMANDABLE_KINDS and e.id and e.side not in NON_FRIENDLY_SIDES
                        and not getattr(e, "stowed", False))
        with self._lock:
            if ids == self._scenario:
                return True
            self._scenario = ids
            self._reported.clear()
            self._packages.clear()
        log.info("gateway: scenario %r: %d commandable entities %s", sc.name, len(ids), sorted(ids))
        return True

    def on_report(self, source: str) -> None:
        if source and source != self.gcs:
            with self._lock:
                self._reported.add(source)

    def all_uavs(self) -> list[str]:
        """알려진 아군 UAV 전체 (DEC-128 ApplicableToIDs/ALL)"""
        with self._lock:
            return sorted(self._scenario | self._reported)

    def apply_group_assignment(self, msg: c2_pb2.GroupAssignment) -> list[str]:
        """수신한 GroupAssignment로 패키지(그룹) 멤버십을 갱신한다 (DEC-118, DEC-128)"""
        gid = msg.group_id
        if not gid:
            return []
        members = list(dict.fromkeys(m for m in msg.members if m))
        ct = msg.change_type
        with self._lock:
            if ct in (c2_pb2.PACKAGE_CHANGE_TYPE_UNSPECIFIED, c2_pb2.PACKAGE_CHANGE_TYPE_FORM_NEW):
                if members:
                    self._packages[gid] = members
                else:
                    self._packages.pop(gid, None)
            elif ct == c2_pb2.PACKAGE_CHANGE_TYPE_JOIN:
                cur = list(self._packages.get(gid, ()))
                for m in members:
                    if m not in cur:
                        cur.append(m)
                if cur:
                    self._packages[gid] = cur
            elif ct == c2_pb2.PACKAGE_CHANGE_TYPE_LEAVE:
                drop = set(members)
                cur = [m for m in self._packages.get(gid, ()) if m not in drop]
                if cur:
                    self._packages[gid] = cur
                else:
                    self._packages.pop(gid, None)
            elif ct in (c2_pb2.PACKAGE_CHANGE_TYPE_UPDATE_LEADER, c2_pb2.PACKAGE_CHANGE_TYPE_REQUEST_ELECTION):
                if gid not in self._packages and members:
                    self._packages[gid] = members
            return list(self._packages.get(gid, ()))

    def package_members(self, group_id: str) -> list[str] | None:
        """추적 중인 그룹 멤버 목록. 알 수 없는 그룹이면 None (DEC-128)"""
        if not group_id:
            return None
        with self._lock:
            members = self._packages.get(group_id)
            return list(members) if members else None

    def known(self, entity: str) -> bool:
        with self._lock:
            return entity in self._scenario or entity in self._reported

    def unknown(self, entities) -> list[str]:
        return [e for e in entities if not self.known(e)]

    def snapshot(self) -> dict[str, list[str]]:
        with self._lock:
            return {"scenario": sorted(self._scenario), "reported": sorted(self._reported)}

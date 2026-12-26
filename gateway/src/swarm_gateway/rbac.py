"""Gateway 외부 C2 RBAC 캐시 및 인가 정책 (IMP-GW-055, DEC-141).

공개 A-GRA 6.0a XSD의 `MA_OperatorRole`·`MA_Authorization`을 캐싱하고,
외부 명령 수신 시 `Precedence` 순으로 발신자 권한을 평가한다.
- `MA_Authorization` 미수신 & `enforce=False`(기본) 상태에서는 모든 명령을 허용한다(하위 호환).
- `MA_Authorization` 1건 이상 수신 또는 `enforce=True`(`--rbac-enforce`)이면 발신자 UUID 권한을 검사한다.
"""
from __future__ import annotations

import datetime as dt
import threading
import uuid
from dataclasses import dataclass

RBAC_ROLE_UCI = "MA_OperatorRole"
RBAC_AUTH_UCI = "MA_Authorization"
RBAC_CACHE_UCIS = (RBAC_ROLE_UCI, RBAC_AUTH_UCI)

_PLAN_UCIS = frozenset({"MA_MissionPlan", "MA_RoutePlan", "MA_Task", "MA_TaskPlan", "MA_PlanModificationRequest"})
_REQ_EXEC_UCIS = frozenset({"MA_TaskCommand"})
_OP_REQ_UCIS = frozenset({"MA_ApprovalRequestStatus", "QueryDataRequest"})
_PKG_UCIS = frozenset({"MA_PackageManagementCommand"})


def _norm_uuid(val: object) -> str:
    if not val:
        return ""
    try:
        return str(uuid.UUID(str(val))).lower()
    except ValueError:
        return str(val).strip().lower()


def _parse_iso(ts: str) -> dt.datetime | None:
    if not ts:
        return None
    try:
        t = dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        return t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(dt.timezone.utc)


def _eval_choice_permission(block: dict | None) -> bool | None:
    """AuthorizedExceptFor / UnauthorizedExceptFor 기반 허용 판정.

    - `AuthorizedExceptFor`: 예외 목록이 비어 있으면 허용, 예외가 지정되어도 기본적으로 허용(단순화 모델)
    - `UnauthorizedExceptFor`: 예외 항목이 명시된 경우에만 허용, 비어 있으면 거부
    """
    if not isinstance(block, dict) or not block:
        return None
    if "AuthorizedExceptFor" in block:
        return True
    if "UnauthorizedExceptFor" in block:
        exc = block["UnauthorizedExceptFor"]
        if isinstance(exc, dict) and any(bool(v) for v in exc.values()):
            return True
        return False
    return None


@dataclass
class _RoleEntry:
    role_uuid: str
    system_uuids: frozenset[str]
    role_key: str


@dataclass
class _AuthEntry:
    auth_uuid: str
    precedence: int
    user_kind: str        # SystemID | OperatorRoleID | UserIdentifier
    user_key: str         # normalized UUID or user identifier
    data: dict


class RbacPolicy:
    """MA_OperatorRole · MA_Authorization 캐시 및 인가 평가기."""

    def __init__(self, enforce: bool = False):
        self.enforce = enforce
        self._roles: dict[str, _RoleEntry] = {}
        self._auths: dict[str, _AuthEntry] = {}
        self._lock = threading.Lock()

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self.enforce or bool(self._auths)

    def update_role(self, obj: dict) -> str:
        """XSD 검증을 통과한 MA_OperatorRole OMS JSON을 캐시에 반영한다."""
        body = obj[RBAC_ROLE_UCI]
        state = body.get("ObjectState", "NEW")
        data = body.get("MessageData", {})
        role_uuid = _norm_uuid((data.get("OperatorRoleID") or {}).get("UUID"))
        if not role_uuid:
            raise ValueError("MA_OperatorRole missing OperatorRoleID.UUID")
        with self._lock:
            if state == "REMOVED":
                self._roles.pop(role_uuid, None)
                return role_uuid
            sys_ids = frozenset(
                u for u in (_norm_uuid(s.get("UUID")) for s in data.get("SystemID", [])) if u
            )
            role_key = str((data.get("Role") or {}).get("Key", ""))
            self._roles[role_uuid] = _RoleEntry(role_uuid=role_uuid, system_uuids=sys_ids, role_key=role_key)
        return role_uuid

    def update_authorization(self, obj: dict) -> str:
        """XSD 검증을 통과한 MA_Authorization OMS JSON을 캐시에 반영한다."""
        body = obj[RBAC_AUTH_UCI]
        state = body.get("ObjectState", "NEW")
        data = body.get("MessageData", {})
        auth_uuid = _norm_uuid((data.get("AuthorizationID") or {}).get("UUID"))
        if not auth_uuid:
            raise ValueError("MA_Authorization missing AuthorizationID.UUID")
        with self._lock:
            if state == "REMOVED":
                self._auths.pop(auth_uuid, None)
                return auth_uuid
            user = data.get("UserIdentifier") or {}
            if "SystemID" in user:
                ukind, ukey = "SystemID", _norm_uuid(user["SystemID"].get("UUID"))
            elif "OperatorRoleID" in user:
                ukind, ukey = "OperatorRoleID", _norm_uuid(user["OperatorRoleID"].get("UUID"))
            elif "UserIdentifier" in user:
                ukind, ukey = "UserIdentifier", str(user["UserIdentifier"])
            else:
                raise ValueError(f"MA_Authorization unsupported UserIdentifier: {sorted(user)}")
            prec = int(data.get("Precedence", 0))
            self._auths[auth_uuid] = _AuthEntry(
                auth_uuid=auth_uuid, precedence=prec, user_kind=ukind, user_key=ukey, data=data
            )
        return auth_uuid

    def roles_for(self, sender_uuid: str) -> set[str]:
        norm = _norm_uuid(sender_uuid)
        if not norm:
            return set()
        with self._lock:
            return {r.role_uuid for r in self._roles.values() if norm in r.system_uuids}

    def authorize(self, sender_uuid: str, uci_name: str, *, now: dt.datetime | None = None) -> tuple[bool, str]:
        """발신자 UUID가 `uci_name` 명령을 수행할 권한이 있는지 `Precedence` 순으로 평가한다."""
        with self._lock:
            if not self.enforce and not self._auths:
                return True, ""
            norm_sender = _norm_uuid(sender_uuid)
            if not norm_sender:
                return False, "missing sender UUID"
            sender_roles = {r.role_uuid for r in self._roles.values() if norm_sender in r.system_uuids}
            matching = [
                a for a in self._auths.values()
                if (a.user_kind == "SystemID" and a.user_key == norm_sender)
                or (a.user_kind == "OperatorRoleID" and a.user_key in sender_roles)
            ]
        if not matching:
            return False, f"no authorization for sender {norm_sender}"

        matching.sort(key=lambda a: (a.precedence, a.auth_uuid))
        cur = now or dt.datetime.now(dt.timezone.utc)
        time_rejected = False
        for entry in matching:
            if not self._time_ok(entry.data.get("AuthorizedTime"), cur):
                time_rejected = True
                continue
            decision = self._eval_action(entry.data, uci_name)
            if decision is True:
                return True, ""
            if decision is False:
                return False, f"denied by authorization {entry.auth_uuid} (precedence {entry.precedence}) for {uci_name}"

        if time_rejected:
            return False, f"outside AuthorizedTime window for {uci_name}"
        return False, f"no matching permission for {uci_name} (sender {norm_sender})"

    @staticmethod
    def _time_ok(time_range: dict | None, cur: dt.datetime) -> bool:
        if not isinstance(time_range, dict) or not time_range:
            return True
        begin = _parse_iso(str(time_range.get("Begin", "")))
        end = _parse_iso(str(time_range.get("End", "")))
        if begin is not None and cur < begin:
            return False
        if end is not None and cur > end:
            return False
        return True

    @staticmethod
    def _eval_action(data: dict, uci_name: str) -> bool | None:
        if uci_name in _PKG_UCIS:
            if "PackageAuthorization" in data:
                return bool(data["PackageAuthorization"])
            return None
        if uci_name in _REQ_EXEC_UCIS:
            return _eval_choice_permission(data.get("ByRequirementExecution"))
        if uci_name in _PLAN_UCIS:
            plans = data.get("ByPlanActivation")
            if isinstance(plans, list):
                for p in plans:
                    res = _eval_choice_permission(p)
                    if res is not None:
                        return res
            elif isinstance(plans, dict):
                return _eval_choice_permission(plans)
            return None
        if uci_name in _OP_REQ_UCIS:
            return _eval_choice_permission(data.get("ByOperatorRequest"))
        return None

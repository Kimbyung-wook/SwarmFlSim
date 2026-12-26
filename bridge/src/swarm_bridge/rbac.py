"""IMP-BRG-001: WebSocket 브리지 역할 기반 인가(RBAC) 및 get 조회 화이트리스트 (DEC-020, DEC-027, DEC-109, DEC-141).

설계 근거: docs/63_ui_rbac_design.md §1~§3
- 4종 표준 역할: admin(control 별칭 정규화), operator, approver, observer
- gcs가 비어 있으면 요청 역할과 무관하게 observer로 강등한다(DEC-020).
- sim/ctrl/cmd는 operator에 한해 SimCommand.WhichOneof("cmd")를 경량 파싱해
  start/pause/resume/step/set_rate/set_params만 허용하고 load/fault/reset/shutdown을 거부한다.
"""

from __future__ import annotations

import re
from typing import Any

from google.protobuf.message import DecodeError

from swarm.v1 import sim_pb2
from swarm_api import keys

VALID_ROLES: tuple[str, ...] = ("admin", "operator", "approver", "observer")
ACCEPTED_ROLES: tuple[str, ...] = ("admin", "operator", "approver", "observer", "control")

ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "admin": (
        "sim_load",
        "sim_fault",
        "sim_run",
        "set_params",
        "c2_task",
        "c2_approval",
        "mp_plan",
        "bus_get",
    ),
    "operator": (
        "sim_run",
        "set_params",
        "c2_task",
        "mp_plan",
        "bus_get",
    ),
    "approver": (
        "c2_approval",
        "bus_get",
    ),
    "observer": (
        "bus_get",
    ),
}

OPERATOR_SIM_CMDS: frozenset[str] = frozenset({"start", "pause", "resume", "step", "set_rate", "set_params"})
ADMIN_ONLY_SIM_CMDS: frozenset[str] = frozenset({"load", "fault", "reset", "shutdown"})
OPERATOR_C2_MSGS: frozenset[str] = frozenset({"TaskCommand", "FormationCommand", "GroupAssignment"})
APPROVAL_C2_MSG = "ApprovalResponse"

GET_ALLOWED_KEYS: tuple[str, ...] = (keys.SIM_CTRL_SCENARIO, keys.SIM_CTRL_AGENT_STATE)
GET_TIMEOUT_MIN_MS = 100
GET_TIMEOUT_MAX_MS = 10000
GET_TIMEOUT_DEFAULT_MS = 2000

_OPERATOR_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")


def normalize_role(role: Any) -> str:
    """역할 문자열을 검증하고 'control'을 'admin'으로 정규화한다."""
    if not isinstance(role, str) or role not in ACCEPTED_ROLES:
        raise ValueError(f"role must be one of {ACCEPTED_ROLES}")
    return "admin" if role == "control" else role


def resolve_effective_role(role: Any, gcs: str | None) -> str:
    """유효 역할을 확정한다. gcs가 비어 있으면 observer로 강등한다 (DEC-020)."""
    norm = normalize_role(role)
    if not gcs:
        return "observer"
    return norm


def permissions_for(role: str) -> list[str]:
    """역할의 권한 토큰 목록을 반환한다."""
    return list(ROLE_PERMISSIONS[normalize_role(role)])


def check_operator_id(value: Any, fallback: str) -> str:
    """운용자 ID 검증(최대 32자, [a-zA-Z0-9_-]+). 미지정 시 fallback(client ID) 사용."""
    if value in (None, ""):
        return fallback
    if not isinstance(value, str) or not _OPERATOR_ID_RE.match(value):
        raise ValueError("operator must match ^[a-zA-Z0-9_-]{1,32}$")
    return value


def check_publish(key: str, role: str, gcs: str | None, payload: bytes | None = None) -> tuple[bool, str, str]:
    """발행 권한을 검사한다. 반환: (허용 여부, 오류 코드, 사유)."""
    try:
        norm = normalize_role(role)
    except ValueError:
        return False, "forbidden", f"unknown role: {role!r}"

    if not isinstance(key, str) or not key or "*" in key or "$" in key:
        return False, "forbidden", f"publish not allowed for role {norm}: {key}"

    if norm == "observer":
        return False, "forbidden", f"observer cannot publish: {key}"

    if key == keys.SIM_CTRL_CMD:
        if norm == "admin":
            return True, "", ""
        if norm == "operator":
            if payload is None:
                return False, "forbidden", f"publish not allowed for role operator without SimCommand payload: {key}"
            cmd = sim_pb2.SimCommand()
            try:
                cmd.ParseFromString(payload)
            except DecodeError as e:
                return False, "bad_request", f"invalid SimCommand payload: {e}"
            which = cmd.WhichOneof("cmd")
            if which in OPERATOR_SIM_CMDS:
                return True, "", ""
            return False, "forbidden", f"SimCommand.{which or 'empty'} not allowed for role operator: {key}"
        return False, "forbidden", f"publish not allowed for role {norm}: {key}"

    if bool(gcs) and keys.keyexpr_matches(f"swarm/{gcs}/tx/**", key) and key != f"swarm/{gcs}/tx":
        if norm == "admin":
            return True, "", ""
        parts = key.split("/")
        if norm == "approver":
            if len(parts) == 5 and parts[3] == "c2" and parts[4] == APPROVAL_C2_MSG:
                return True, "", ""
            return False, "forbidden", f"publish not allowed for role approver: {key}"
        if norm == "operator":
            if len(parts) >= 5 and parts[3] == "mp":
                return True, "", ""
            if len(parts) == 5 and parts[3] == "c2" and parts[4] in OPERATOR_C2_MSGS:
                return True, "", ""
            return False, "forbidden", f"publish not allowed for role operator: {key}"

    return False, "forbidden", f"publish not allowed for role {norm}: {key}"


def publish_allowed(key: str, role: str, gcs: str | None, payload: bytes | None = None) -> bool:
    """역할·GCS·(선택)페이로드 기준 발행 허용 여부를 반환한다."""
    return check_publish(key, role, gcs, payload)[0]


def get_allowed(key: Any) -> bool:
    """get 조회 프록시 화이트리스트 검사 (DEC-109, DEC-141). 와일드카드·허용 외 키 차단."""
    return isinstance(key, str) and "*" not in key and "$" not in key and key in GET_ALLOWED_KEYS

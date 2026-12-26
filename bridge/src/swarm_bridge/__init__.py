"""WP5 WebSocket 브리지 (DEC-027, DEC-020). 프로토콜은 docs/10_contracts.md §3.5 "브리지 프로토콜 v1"."""

from .frame import FrameError, decode_frame, encode_frame
from .rbac import (
    ACCEPTED_ROLES,
    GET_ALLOWED_KEYS,
    ROLE_PERMISSIONS,
    VALID_ROLES,
    check_publish,
    get_allowed,
    normalize_role,
    permissions_for,
    publish_allowed,
    resolve_effective_role,
)
from .server import DEFAULT_PORT, PROTOCOL_VERSION, WS_PATH, BridgeOptions, BridgeServer

__all__ = [
    "ACCEPTED_ROLES",
    "DEFAULT_PORT",
    "GET_ALLOWED_KEYS",
    "PROTOCOL_VERSION",
    "ROLE_PERMISSIONS",
    "VALID_ROLES",
    "WS_PATH",
    "BridgeOptions",
    "BridgeServer",
    "FrameError",
    "check_publish",
    "decode_frame",
    "encode_frame",
    "get_allowed",
    "normalize_role",
    "permissions_for",
    "publish_allowed",
    "resolve_effective_role",
]

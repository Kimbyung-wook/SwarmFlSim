"""IMP-UI-020, IMP-BRG-003: 브리지 바이너리 프레임 v1 / v2 (DEC-027, OPN-033).

- v1 (Little-Endian): uint16 키 길이 | 키(UTF-8) | uint16 인코딩 길이 | 인코딩(UTF-8) | 페이로드.
- v2 (Big-Endian, 기본 4 B 고정 헤더):
    ver=2 (1B) | sub_id (2B BE) | flags (1B) | [선택 확장] | payload
  flags:
    0x01 HAS_KEY        : [klen(2B BE)][key][elen(2B BE)][encoding] 부착 (C→S 발행, 고정 키 최초 1회, 폴백)
    0x02 HAS_TOPIC_ID   : [topic_id(2B BE)] 부착 (와일드카드 구독 topic_def 인턴 모드)
    0x04 COMPRESSED     : payload가 deflate-raw(zlib wbits=-15) 압축됨
    0x08 DROPPED_BEFORE : 이 프레임 직전 브리지 송신 큐 드롭 발생
    0x10 AGGREGATED     : 집계 메시지(link/stats/aggregate 등)
    0xE0 RESERVED       : 0 고정
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass

_U16 = struct.Struct("<H")
_U16_BE = struct.Struct(">H")
_V2_HDR = struct.Struct(">BHB")
_MAX_FIELD = 0xFFFF

PROTO_V1 = 1
PROTO_V2 = 2

FLAG_HAS_KEY = 0x01
FLAG_HAS_TOPIC_ID = 0x02
FLAG_COMPRESSED = 0x04
FLAG_DROPPED_BEFORE = 0x08
FLAG_AGGREGATED = 0x10
FLAG_RESERVED_MASK = 0xE0


class FrameError(ValueError):
    pass


@dataclass(frozen=True)
class V2Frame:
    sub_id: int
    flags: int
    payload: bytes
    key: str = ""
    encoding: str = ""
    topic_id: int = 0


def encode_frame(key: str, encoding: str, payload: bytes) -> bytes:
    k = key.encode("utf-8")
    e = encoding.encode("utf-8")
    if len(k) > _MAX_FIELD or len(e) > _MAX_FIELD:
        raise FrameError("key or encoding longer than 65535 bytes")
    return b"".join((_U16.pack(len(k)), k, _U16.pack(len(e)), e, payload))


def decode_frame(data: bytes) -> tuple[str, str, bytes]:
    """(키, 인코딩, 페이로드). 형식이 틀리면 FrameError"""
    view = memoryview(data)
    try:
        (klen,) = _U16.unpack_from(view, 0)
        kend = 2 + klen
        (elen,) = _U16.unpack_from(view, kend)
        eend = kend + 2 + elen
        if eend > len(view):
            raise FrameError("truncated frame")
        key = bytes(view[2:kend]).decode("utf-8")
        encoding = bytes(view[kend + 2 : eend]).decode("utf-8")
    except (struct.error, UnicodeDecodeError) as e:
        raise FrameError(f"malformed frame: {e}") from e
    if not key:
        raise FrameError("empty key")
    return key, encoding, bytes(view[eend:])


def encode_frame_v2(
    sub_id: int,
    payload: bytes,
    *,
    flags: int = 0,
    key: str = "",
    encoding: str = "",
    topic_id: int = 0,
    compress: bool = False,
) -> bytes:
    """v2 바이너리 프레임 인코딩 (Big-Endian, 기본 4 B 고정 헤더)."""
    if not (0 <= sub_id <= _MAX_FIELD):
        raise FrameError(f"sub_id out of uint16 range: {sub_id}")
    if flags & FLAG_RESERVED_MASK:
        raise FrameError(f"reserved flags set: 0x{flags:02x}")
    if (flags & FLAG_HAS_KEY) and (flags & FLAG_HAS_TOPIC_ID):
        raise FrameError("HAS_KEY and HAS_TOPIC_ID are mutually exclusive")

    body = payload
    if compress:
        comp = zlib.compressobj(level=1, method=zlib.DEFLATED, wbits=-15)
        body = comp.compress(payload) + comp.flush()
        flags |= FLAG_COMPRESSED

    hdr = _V2_HDR.pack(PROTO_V2, sub_id, flags)
    if flags & FLAG_HAS_KEY:
        if not key:
            raise FrameError("HAS_KEY requires non-empty key")
        k = key.encode("utf-8")
        e = encoding.encode("utf-8")
        if len(k) > _MAX_FIELD or len(e) > _MAX_FIELD:
            raise FrameError("key or encoding longer than 65535 bytes")
        return b"".join((hdr, _U16_BE.pack(len(k)), k, _U16_BE.pack(len(e)), e, body))
    if flags & FLAG_HAS_TOPIC_ID:
        if not (1 <= topic_id <= _MAX_FIELD):
            raise FrameError(f"topic_id out of range 1..65535: {topic_id}")
        return b"".join((hdr, _U16_BE.pack(topic_id), body))
    return hdr + body


def decode_frame_v2(data: bytes) -> V2Frame:
    """v2 바이너리 프레임 디코딩. 형식이 틀리면 FrameError."""
    view = memoryview(data)
    if len(view) < _V2_HDR.size:
        raise FrameError("truncated v2 header")
    ver, sub_id, flags = _V2_HDR.unpack_from(view, 0)
    if ver != PROTO_V2:
        raise FrameError(f"unsupported v2 frame version: {ver}")
    if flags & FLAG_RESERVED_MASK:
        raise FrameError(f"reserved flags set: 0x{flags:02x}")
    if (flags & FLAG_HAS_KEY) and (flags & FLAG_HAS_TOPIC_ID):
        raise FrameError("HAS_KEY and HAS_TOPIC_ID are mutually exclusive")

    pos = _V2_HDR.size
    key = ""
    encoding = ""
    topic_id = 0
    try:
        if flags & FLAG_HAS_KEY:
            (klen,) = _U16_BE.unpack_from(view, pos)
            pos += 2
            kend = pos + klen
            if kend + 2 > len(view):
                raise FrameError("truncated v2 key/encoding")
            key = bytes(view[pos:kend]).decode("utf-8")
            (elen,) = _U16_BE.unpack_from(view, kend)
            pos = kend + 2
            eend = pos + elen
            if eend > len(view):
                raise FrameError("truncated v2 encoding")
            encoding = bytes(view[pos:eend]).decode("utf-8")
            pos = eend
            if not key:
                raise FrameError("empty key")
        elif flags & FLAG_HAS_TOPIC_ID:
            (topic_id,) = _U16_BE.unpack_from(view, pos)
            pos += 2
            if topic_id == 0:
                raise FrameError("topic_id must be >= 1")
    except (struct.error, UnicodeDecodeError) as e:
        raise FrameError(f"malformed v2 frame: {e}") from e

    raw_payload = bytes(view[pos:])
    if flags & FLAG_COMPRESSED:
        try:
            payload = zlib.decompress(raw_payload, -15)
        except zlib.error as e:
            raise FrameError(f"invalid compressed v2 payload: {e}") from e
    else:
        payload = raw_payload
    return V2Frame(sub_id=sub_id, flags=flags, payload=payload, key=key, encoding=encoding, topic_id=topic_id)

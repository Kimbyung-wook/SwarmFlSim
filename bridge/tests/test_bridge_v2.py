"""TC-BRG-013: 브리지 바이너리 프로토콜 v2 프레이머·협상·topic_id 인턴·하위 호환 검증 (IMP-BRG-003, OPN-033)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable

import pytest
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from swarm.v1 import sim_pb2
from swarm_api import CONTRACT_VERSION, InMemoryBus, Sample, keys, protobuf_encoding
from swarm_bridge import (
    FLAG_AGGREGATED,
    FLAG_COMPRESSED,
    FLAG_DROPPED_BEFORE,
    FLAG_HAS_KEY,
    FLAG_HAS_TOPIC_ID,
    BridgeOptions,
    BridgeServer,
    FrameError,
    decode_frame,
    decode_frame_v2,
    encode_frame_v2,
)


def _run(fn: Callable[[BridgeServer, InMemoryBus], Awaitable[None]], options: BridgeOptions | None = None) -> None:
    async def go() -> None:
        bus = InMemoryBus()
        server = BridgeServer(bus, options)
        await server.start("127.0.0.1", 0)
        try:
            await asyncio.wait_for(fn(server, bus), 10)
        finally:
            await server.close()

    asyncio.run(go())


def _url(server: BridgeServer, path: str = "/bus") -> str:
    return f"ws://127.0.0.1:{server.port}{path}"


async def _recv_json(ws: ClientConnection) -> dict:
    raw = await ws.recv()
    assert isinstance(raw, str), raw
    return json.loads(raw)


async def _settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0.01)


# ---------------------------------------------------------------------- 코덱 단위
def test_tc_brg_013_v2_codec_layout_flags_and_errors():
    """v2 Big-Endian 4 B/6 B 헤더·HAS_KEY·COMPRESSED·예약 비트 오류 검증."""
    # 1) 4 B 고정 헤더 (sub_id=7, flags=0)
    raw = encode_frame_v2(7, b"\xaa\xbb")
    assert raw == bytes([2, 0, 7, 0, 0xAA, 0xBB])
    f = decode_frame_v2(raw)
    assert (f.sub_id, f.flags, f.payload, f.key, f.topic_id) == (7, 0, b"\xaa\xbb", "", 0)

    # 2) 6 B topic_id 헤더 (sub_id=3, topic_id=258 = 0x0102)
    raw_tid = encode_frame_v2(3, b"hi", flags=FLAG_HAS_TOPIC_ID | FLAG_DROPPED_BEFORE, topic_id=0x0102)
    assert raw_tid[:6] == bytes([2, 0, 3, FLAG_HAS_TOPIC_ID | FLAG_DROPPED_BEFORE, 1, 2])
    ft = decode_frame_v2(raw_tid)
    assert ft.sub_id == 3 and ft.topic_id == 0x0102 and ft.payload == b"hi"
    assert ft.flags & FLAG_DROPPED_BEFORE

    # 3) HAS_KEY (C->S 발행: sub_id=0, Big-Endian 길이)
    raw_key = encode_frame_v2(0, b"\x07", flags=FLAG_HAS_KEY, key="a/b", encoding="x")
    assert raw_key == bytes([2, 0, 0, FLAG_HAS_KEY, 0, 3, 97, 47, 98, 0, 1, 120, 7])
    fk = decode_frame_v2(raw_key)
    assert (fk.sub_id, fk.key, fk.encoding, fk.payload) == (0, "a/b", "x", b"\x07")

    # 4) deflate-raw 압축 왕복
    big = b"swarm-truth-payload-" * 200
    raw_cmp = encode_frame_v2(1, big, compress=True)
    assert len(raw_cmp) < len(big)
    fc = decode_frame_v2(raw_cmp)
    assert fc.flags & FLAG_COMPRESSED and fc.payload == big

    # 5) 잘못된 프레임 6종
    for bad in (
        b"",
        b"\x02\x00\x01",                                      # 3 B 절단
        bytes([1, 0, 1, 0]),                                  # 잘못된 버전
        bytes([2, 0, 1, 0x20]),                               # 예약 비트 설정
        bytes([2, 0, 1, FLAG_HAS_KEY | FLAG_HAS_TOPIC_ID]),   # 상호 배타 플래그
        bytes([2, 0, 1, FLAG_HAS_TOPIC_ID, 0, 0]),            # topic_id == 0
    ):
        with pytest.raises(FrameError):
            decode_frame_v2(bad)


# ---------------------------------------------------------------------- 협상 및 하위 호환
def test_tc_brg_013_protocol_negotiation_and_v1_compat():
    """hello.protocol=2, ?proto=2, protocol=99 다운협상, protocol=0 거부, 미지정 시 v1 하위 호환."""

    async def t(server: BridgeServer, bus: InMemoryBus) -> None:
        # 1) 미지정 구클라이언트 -> v1 유지 + v1 바이너리 수신
        async with connect(_url(server)) as ws1:
            await ws1.send(json.dumps({"op": "hello", "client": "ui-v1", "role": "observer"}))
            w1 = await _recv_json(ws1)
            assert w1["protocol"] == 1 and w1["contract"] == CONTRACT_VERSION
            await ws1.send(json.dumps({"op": "sub", "id": 1, "key": "truth/state"}))
            await _settle()
            bus.put("truth/state", b"v1-data", "e1")
            m = await asyncio.wait_for(ws1.recv(), 2)
            assert isinstance(m, bytes) and decode_frame(m) == ("truth/state", "e1", b"v1-data")

        # 2) URL ?proto=2 협상
        async with connect(_url(server, "/bus?proto=2")) as ws2:
            await ws2.send(json.dumps({"op": "hello", "client": "ui-v2q", "role": "observer"}))
            w2 = await _recv_json(ws2)
            assert w2["protocol"] == 2

        # 3) hello.protocol=99 다운협상 -> 2
        async with connect(_url(server)) as ws3:
            await ws3.send(json.dumps({"op": "hello", "client": "ui-v99", "role": "observer", "protocol": 99}))
            w3 = await _recv_json(ws3)
            assert w3["protocol"] == 2

        # 4) hello.protocol=0 거부
        async with connect(_url(server)) as ws4:
            await ws4.send(json.dumps({"op": "hello", "client": "ui-v0", "role": "observer", "protocol": 0}))
            err = await _recv_json(ws4)
            assert err["code"] == "bad_request"
            with pytest.raises(ConnectionClosed):
                await ws4.recv()

    _run(t)


# ---------------------------------------------------------------------- v2 단일 키 4 B · 와일드카드 6 B · sub_id 분리
def test_tc_brg_013_v2_fixed_4b_wildcard_6b_and_overlap_separation():
    """단일 고정 키 4 B 헤더·AGGREGATED 플래그, 겹치는 와일드카드 sub_id 분리 + topic_def 1회 인턴."""

    async def t(server: BridgeServer, bus: InMemoryBus) -> None:
        async with connect(_url(server, "/bus?proto=2")) as ws:
            await ws.send(json.dumps({"op": "hello", "client": "mon-01", "role": "observer"}))
            w = await _recv_json(ws)
            assert w["protocol"] == 2

            # 단일 고정 키 구독: link/stats/aggregate
            await ws.send(json.dumps({"op": "sub", "id": 10, "key": keys.LINK_STATS_AGGREGATE}))
            ack_agg = await _recv_json(ws)
            assert ack_agg["op"] == "sub_ack" and ack_agg["id"] == 10 and ack_agg["wildcard"] is False
            agg_sid = ack_agg["sub_id"]

            # 겹치는 와일드카드 2개 구독
            await ws.send(json.dumps({"op": "sub", "id": 20, "key": "swarm/gcs-01/rx/**"}))
            ack_w1 = await _recv_json(ws)
            assert ack_w1["op"] == "sub_ack" and ack_w1["wildcard"] is True
            w1_sid = ack_w1["sub_id"]

            await ws.send(json.dumps({"op": "sub", "id": 21, "key": "swarm/gcs-01/rx/c2/**"}))
            ack_w2 = await _recv_json(ws)
            w2_sid = ack_w2["sub_id"]
            assert w1_sid != w2_sid
            await _settle()

            # 1) 고정 키 2회 송신: 1회차 HAS_KEY+AGGREGATED, 2회차 순수 4 B + AGGREGATED
            enc_agg = protobuf_encoding("swarm.v1.LinkStatsAggregate")
            bus.put(keys.LINK_STATS_AGGREGATE, b"agg1", enc_agg)
            bus.put(keys.LINK_STATS_AGGREGATE, b"agg2", enc_agg)

            m1 = await asyncio.wait_for(ws.recv(), 2)
            m2 = await asyncio.wait_for(ws.recv(), 2)
            assert isinstance(m1, bytes) and isinstance(m2, bytes)
            f1, f2 = decode_frame_v2(m1), decode_frame_v2(m2)
            assert f1.sub_id == agg_sid and (f1.flags & FLAG_HAS_KEY) and (f1.flags & FLAG_AGGREGATED)
            assert f1.key == keys.LINK_STATS_AGGREGATE and f1.encoding == enc_agg and f1.payload == b"agg1"
            assert len(m2) == 4 + len(b"agg2")  # 정확히 4 B 헤더!
            assert f2.sub_id == agg_sid and f2.flags == FLAG_AGGREGATED and f2.payload == b"agg2"

            # 2) 와일드카드 겹침 키 송신: topic_def는 1회만 오고, 양쪽 구독에 각 sub_id + 6 B topic_id로 분리 전달
            enc_env = protobuf_encoding("swarm.v1.LinkEnvelope")
            bus.put("swarm/gcs-01/rx/c2/TaskStatus", b"ts1", enc_env)
            bus.put("swarm/gcs-01/rx/c2/TaskStatus", b"ts2", enc_env)

            topic_defs: list[dict] = []
            bin_frames: list[tuple[int, int, bytes]] = []
            while len(bin_frames) < 4:
                msg = await asyncio.wait_for(ws.recv(), 2)
                if isinstance(msg, str):
                    topic_defs.append(json.loads(msg))
                else:
                    fv = decode_frame_v2(msg)
                    assert len(msg) == 6 + len(fv.payload)  # 정확히 6 B 헤더!
                    assert fv.flags & FLAG_HAS_TOPIC_ID
                    bin_frames.append((fv.sub_id, fv.topic_id, fv.payload))

            assert len(topic_defs) == 1
            assert topic_defs[0]["op"] == "topic_def"
            assert topic_defs[0]["key"] == "swarm/gcs-01/rx/c2/TaskStatus"
            tid = topic_defs[0]["topic_id"]
            assert all(t == tid for _, t, _ in bin_frames)
            assert [p for sid, _, p in bin_frames if sid == w1_sid] == [b"ts1", b"ts2"]
            assert [p for sid, _, p in bin_frames if sid == w2_sid] == [b"ts1", b"ts2"]

    _run(t)


# ---------------------------------------------------------------------- v2 발행 + RBAC + 드롭 플래그 + 엔티티 필터
def test_tc_brg_013_v2_publish_rbac_dropped_flag_and_entity_filter():
    """v2 C->S 발행·RBAC 강제, 큐 오버플로 DROPPED_BEFORE(0x08), filter_entities 서버 필터링."""
    CENC = protobuf_encoding("swarm.v1.SimCommand")

    async def t(server: BridgeServer, bus: InMemoryBus) -> None:
        seen: list[Sample] = []
        bus.subscribe("sim/ctrl/cmd", seen.append)

        async with connect(_url(server, "/bus?proto=2")) as ws:
            await ws.send(json.dumps({"op": "hello", "client": "ui-op", "role": "operator", "gcs": "gcs-01"}))
            assert (await _recv_json(ws))["protocol"] == 2

            # 허용된 start 명령 v2 발행
            cmd_start = sim_pb2.SimCommand()
            cmd_start.start.seed = 7
            start_b = cmd_start.SerializeToString()
            await ws.send(encode_frame_v2(0, start_b, flags=FLAG_HAS_KEY, key="sim/ctrl/cmd", encoding=CENC))

            # 금지된 load 명령 v2 발행 -> forbidden
            cmd_load = sim_pb2.SimCommand()
            cmd_load.load.scenario.name = "x"
            await ws.send(encode_frame_v2(0, cmd_load.SerializeToString(), flags=FLAG_HAS_KEY, key="sim/ctrl/cmd", encoding=CENC))
            err = await _recv_json(ws)
            assert err["code"] == "forbidden" and err["role"] == "operator"

            # sub_id != 0 발행 -> bad_request
            await ws.send(encode_frame_v2(5, b"x", flags=FLAG_HAS_KEY, key="sim/ctrl/cmd", encoding=CENC))
            assert (await _recv_json(ws))["code"] == "bad_request"

            # filter_entities 서버 측 필터링 (uav-002 관련 outcome만 수신)
            await ws.send(json.dumps({
                "op": "sub",
                "id": 50,
                "key": "link/outcome/**",
                "filter_entities": ["uav-002"],
            }))
            ack_f = await _recv_json(ws)
            assert ack_f["op"] == "sub_ack"
            await _settle()
            bus.put("link/outcome/uav-001/uav-003", b"skip", "e")
            bus.put("link/outcome/uav-001/uav-002", b"keep", "e")
            tdef = await _recv_json(ws)
            assert tdef["op"] == "topic_def" and tdef["key"] == "link/outcome/uav-001/uav-002"
            kept_raw = await asyncio.wait_for(ws.recv(), 2)
            assert isinstance(kept_raw, bytes) and decode_frame_v2(kept_raw).payload == b"keep"

            # 큐 오버플로(queue_limit=4) -> DROPPED_BEFORE 플래그 확인
            (client,) = server.clients
            sub = client.subs[50]
            for i in range(8):
                client.send_sample(Sample("link/outcome/uav-001/uav-002", str(i).encode(), "e"), sub)
            got_flags: list[int] = []
            for _ in range(4):
                m = await asyncio.wait_for(ws.recv(), 2)
                if isinstance(m, bytes):
                    got_flags.append(decode_frame_v2(m).flags)
            assert client.dropped > 0
            assert any(fl & FLAG_DROPPED_BEFORE for fl in got_flags)

        assert [(s.key, s.payload) for s in seen] == [("sim/ctrl/cmd", start_b)]

    _run(t, BridgeOptions(queue_limit=4))

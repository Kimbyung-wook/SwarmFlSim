// TC-UI-102: 브리지 v2 코덱 · sub_id 중복 분리 · topic_id 인턴 · 협상 · v1 폴백 · 헤더 절감 회귀 (IMP-UI-105, OPN-033, docs/65 §3)
import { describe, expect, it } from "vitest";
import {
  BRIDGE_FLAG_AGGREGATED,
  BRIDGE_FLAG_COMPRESSED,
  BRIDGE_FLAG_DROPPED_BEFORE,
  BRIDGE_FLAG_HAS_KEY,
  BRIDGE_FLAG_HAS_TOPIC_ID,
  BRIDGE_PROTOCOL_V2,
  BridgeV2Decoder,
  decodeFrameV2,
  encodeFrame,
  encodeFrameV2,
  parseServerMsg,
} from "./bridgeFrame";
import { BridgeTransport, type WebSocketLike } from "./bridgeTransport";
import { parseProtocol } from "./sourceConfig";

class FakeSocket implements WebSocketLike {
  binaryType = "arraybuffer";
  readyState = 1;
  sent: (string | Uint8Array)[] = [];
  onopen: ((ev: unknown) => void) | null = null;
  onmessage: ((ev: { data: unknown }) => void) | null = null;
  onclose: ((ev: { code: number; reason: string }) => void) | null = null;
  onerror: ((ev: unknown) => void) | null = null;
  send(d: string | Uint8Array) {
    this.sent.push(d);
  }
  close() {}
  json() {
    return this.sent.filter((s): s is string => typeof s === "string").map((s) => JSON.parse(s));
  }
}

describe("TC-UI-102 @swarm/shared 브리지 v2 코덱", () => {
  it("Big-Endian 4B 고정 헤더 및 HAS_KEY/HAS_TOPIC_ID/플래그 왕복", () => {
    const payload = new Uint8Array([10, 20, 30]);
    const f4 = encodeFrameV2(0x0102, payload, { flags: BRIDGE_FLAG_AGGREGATED | BRIDGE_FLAG_DROPPED_BEFORE });
    expect([...f4]).toEqual([2, 0x01, 0x02, BRIDGE_FLAG_AGGREGATED | BRIDGE_FLAG_DROPPED_BEFORE, 10, 20, 30]);
    const d4 = decodeFrameV2(f4);
    expect(d4.subId).toBe(0x0102);
    expect(d4.aggregated).toBe(true);
    expect(d4.droppedBefore).toBe(true);
    expect(d4.compressed).toBe(false);
    expect([...d4.payload]).toEqual([10, 20, 30]);

    const fTopic = encodeFrameV2(7, payload, { topicId: 0x002a, flags: BRIDGE_FLAG_COMPRESSED });
    expect([...fTopic.subarray(0, 6)]).toEqual([2, 0, 7, BRIDGE_FLAG_HAS_TOPIC_ID | BRIDGE_FLAG_COMPRESSED, 0, 0x2a]);
    const dTopic = decodeFrameV2(fTopic);
    expect(dTopic.topicId).toBe(0x2a);
    expect(dTopic.compressed).toBe(true);

    // 잘못된 플래그 조합(HAS_KEY + HAS_TOPIC_ID) 거부
    expect(() => decodeFrameV2(new Uint8Array([2, 0, 1, BRIDGE_FLAG_HAS_KEY | BRIDGE_FLAG_HAS_TOPIC_ID]))).toThrow();
  });

  it("단일 고정 키 첫 프레임 HAS_KEY 캐시 → 이후 순수 4B 헤더 O(1) 조회 + topic_def 인턴", () => {
    const dec = new BridgeV2Decoder();
    const first = encodeFrameV2(1, new Uint8Array([1]), {
      key: "truth/state",
      encoding: "application/protobuf;swarm.v1.TruthFrame",
    });
    const r1 = dec.decode(first);
    expect(r1.key).toBe("truth/state");
    expect(r1.encoding).toBe("application/protobuf;swarm.v1.TruthFrame");

    // 2번째 프레임: 순수 4B 헤더
    const second = encodeFrameV2(1, new Uint8Array([2]));
    expect(second.length).toBe(5);
    const r2 = dec.decode(second);
    expect(r2.key).toBe("truth/state");
    expect(r2.encoding).toBe("application/protobuf;swarm.v1.TruthFrame");
    expect([...r2.payload]).toEqual([2]);

    // C->S 발행(sub_id=0)은 캐시하지 않는다
    dec.decode(encodeFrameV2(0, new Uint8Array([9]), { key: "sim/ctrl/cmd", encoding: "e" }));
    expect(dec.hasSub(0)).toBe(false);

    // topic_def 인턴 테이블
    const td = parseServerMsg('{"op":"topic_def","topic_id":5,"key":"swarm/uav-001/rx/p2p/PeerStatus","encoding":"application/protobuf;swarm.v1.LinkEnvelope"}');
    expect(td.op).toBe("topic_def");
    if (td.op === "topic_def") dec.registerTopicDef(td.topic_id, td.key, td.encoding);
    const r3 = dec.decode(encodeFrameV2(2, new Uint8Array([3]), { topicId: 5 }));
    expect(r3.key).toBe("swarm/uav-001/rx/p2p/PeerStatus");
    expect(r3.encoding).toBe("application/protobuf;swarm.v1.LinkEnvelope");

    // 헤더 절감률 검증 (docs/65 §3.4: 소형 텔레메트리 헤더 90%+ 절감)
    const key = "swarm/uav-001/rx/p2p/PeerStatus";
    const enc = "application/protobuf;swarm.v1.LinkEnvelope";
    const v1 = encodeFrame(key, enc, new Uint8Array(95));
    const v2 = encodeFrameV2(2, new Uint8Array(95), { topicId: 5 });
    const v1Header = v1.length - 95;
    const v2Header = v2.length - 95;
    expect(1 - v2Header / v1Header).toBeGreaterThan(0.9);
  });

  it("BridgeTransport: v2 협상 · 겹치는 와일드카드 sub_id 분리 · DROPPED_BEFORE 감지", async () => {
    expect(parseProtocol("")).toBe(2);
    expect(parseProtocol("?proto=2")).toBe(2);
    expect(parseProtocol("?proto=1")).toBe(1);

    let ws!: FakeSocket;
    let droppedKey = "";
    const t = new BridgeTransport({
      url: "ws://localhost:8765/bus",
      client: "ui-v2",
      role: "admin",
      gcs: "gcs-01",
      protocol: BRIDGE_PROTOCOL_V2,
      socketFactory: () => {
        ws = new FakeSocket();
        return ws;
      },
      onDroppedBefore: (k) => {
        droppedKey = k;
      },
    });
    const gotA: string[] = [];
    const gotB: string[] = [];
    t.subscribe("swarm/gcs-01/rx/**", (_p, k) => gotA.push(k));
    t.subscribe("swarm/gcs-01/rx/c2/**", (_p, k) => gotB.push(k));

    const openP = t.open();
    ws.onopen?.({});
    expect(ws.json()[0].protocol).toBe(2);
    ws.onmessage?.({ data: JSON.stringify({ op: "welcome", protocol: 2, contract: "0.30.0", role: "admin" }) });
    await openP;
    expect(t.activeProtocol).toBe(2);

    const subs = ws.json().filter((m) => m.op === "sub");
    ws.onmessage?.({ data: JSON.stringify({ op: "sub_ack", id: subs[0].id, sub_id: 11, key: subs[0].key, wildcard: true }) });
    ws.onmessage?.({ data: JSON.stringify({ op: "sub_ack", id: subs[1].id, sub_id: 12, key: subs[1].key, wildcard: true }) });
    ws.onmessage?.({ data: JSON.stringify({ op: "topic_def", topic_id: 3, key: "swarm/gcs-01/rx/c2/TaskStatus", encoding: "application/protobuf;swarm.v1.LinkEnvelope" }) });

    // sub_id=12로 온 프레임은 두 번째 구독자에게만 전달(중복 수신 방지)
    ws.onmessage?.({
      data: encodeFrameV2(12, new Uint8Array([1]), { topicId: 3, flags: BRIDGE_FLAG_DROPPED_BEFORE }),
    });
    expect(gotA).toEqual([]);
    expect(gotB).toEqual(["swarm/gcs-01/rx/c2/TaskStatus"]);
    expect(droppedKey).toBe("swarm/gcs-01/rx/c2/TaskStatus");
    expect(t.droppedBeforeCount).toBe(1);

    // 송신은 ver=2, sub_id=0, HAS_KEY
    t.put("sim/ctrl/cmd", new Uint8Array([7]), "enc");
    const bin = ws.sent.find((x): x is Uint8Array => x instanceof Uint8Array)!;
    const decOut = decodeFrameV2(bin);
    expect(decOut.subId).toBe(0);
    expect(decOut.key).toBe("sim/ctrl/cmd");
    expect(decOut.encoding).toBe("enc");
  });

  it("v1 서버 다운협상(welcome.protocol=1) 및 엄격 v1 서버 오류 시 자동 v1 폴백", async () => {
    let ws1!: FakeSocket;
    const t1 = new BridgeTransport({
      url: "ws://localhost:8765/bus",
      client: "ui-v2",
      role: "observer",
      protocol: 2,
      socketFactory: () => {
        ws1 = new FakeSocket();
        return ws1;
      },
    });
    const p1 = t1.open();
    ws1.onopen?.({});
    ws1.onmessage?.({ data: JSON.stringify({ op: "welcome", protocol: 1, contract: "0.29.0" }) });
    await p1;
    expect(t1.activeProtocol).toBe(1);

    const sockets: FakeSocket[] = [];
    const t2 = new BridgeTransport({
      url: "ws://localhost:8765/bus",
      client: "ui-v2",
      role: "observer",
      protocol: 2,
      socketFactory: () => {
        const s = new FakeSocket();
        sockets.push(s);
        return s;
      },
    });
    const p2 = t2.open();
    sockets[0].onopen?.({});
    expect(sockets[0].json()[0].protocol).toBe(2);
    // 엄격 v1 브리지가 unknown protocol 오류 반환 → 자동 1회 v1 재접속
    sockets[0].onmessage?.({ data: JSON.stringify({ op: "error", code: "bad_request", msg: "unsupported protocol" }) });
    expect(sockets).toHaveLength(2);
    sockets[1].onopen?.({});
    expect(sockets[1].json()[0].protocol).toBeUndefined();
    sockets[1].onmessage?.({ data: JSON.stringify({ op: "welcome", protocol: 1, contract: "0.29.0" }) });
    await p2;
    expect(t2.activeProtocol).toBe(1);
  });

  it("v2 디코드 성능 회귀: 10,000 프레임 < 250 ms", () => {
    const dec = new BridgeV2Decoder();
    dec.registerTopicDef(1, "swarm/uav-001/rx/p2p/PeerStatus", "application/protobuf;swarm.v1.LinkEnvelope");
    const frame = encodeFrameV2(2, new Uint8Array(64), { topicId: 1 });
    const t0 = performance.now();
    for (let i = 0; i < 10_000; i++) {
      dec.decode(frame);
    }
    const elapsedMs = performance.now() - t0;
    expect(elapsedMs).toBeLessThan(250);
  });
});

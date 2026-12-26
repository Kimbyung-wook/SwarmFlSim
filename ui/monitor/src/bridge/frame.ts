// IMP-MON-002, IMP-MON-031, IMP-MON-032: ui/shared/src/bridgeFrame.ts 단일 v1/v2 코덱 재사용 (OPN-032, OPN-033, DEC-027)
import {
  BRIDGE_DEFAULT_URL,
  BRIDGE_FLAG_AGGREGATED,
  BRIDGE_FLAG_COMPRESSED,
  BRIDGE_FLAG_DROPPED_BEFORE,
  BRIDGE_FLAG_HAS_KEY,
  BRIDGE_FLAG_HAS_TOPIC_ID,
  BRIDGE_FLAG_RESERVED,
  BRIDGE_PROTOCOL,
  BRIDGE_PROTOCOL_V2,
  BridgeV2Decoder,
  FrameError,
  PROTOBUF_ENCODING_PREFIX,
  decodeFrame as sharedDecodeFrame,
  decodeFrameV2,
  encodeBusFrame,
  encodeFrameV2,
  negotiateProtocol,
  parseServerMsg as sharedParseServerMsg,
  protobufTypeName,
  type BridgePermission,
  type BridgeRole,
  type BridgeRoleInput,
  type BusFrame,
  type ClientMessage,
  type ErrorMessage,
  type GetReplyMessage,
  type ResolvedV2Frame,
  type ServerMessage,
  type SubAckMessage,
  type TopicDefMessage,
  type V2DecodedFrame,
  type WelcomeMessage,
} from "../../../shared/src/bridgeFrame";

export {
  BRIDGE_FLAG_AGGREGATED,
  BRIDGE_FLAG_COMPRESSED,
  BRIDGE_FLAG_DROPPED_BEFORE,
  BRIDGE_FLAG_HAS_KEY,
  BRIDGE_FLAG_HAS_TOPIC_ID,
  BRIDGE_FLAG_RESERVED,
  BRIDGE_PROTOCOL,
  BRIDGE_PROTOCOL_V2,
  BridgeV2Decoder,
  FrameError,
  PROTOBUF_ENCODING_PREFIX,
  decodeFrameV2,
  encodeFrameV2,
  negotiateProtocol,
  protobufTypeName,
};
export type {
  BridgePermission,
  BridgeRole,
  BridgeRoleInput,
  BusFrame,
  ResolvedV2Frame,
  SubAckMessage,
  TopicDefMessage,
  V2DecodedFrame,
};
export const DEFAULT_BRIDGE_URL = BRIDGE_DEFAULT_URL;

export function encodeFrame(f: BusFrame): Uint8Array {
  return encodeBusFrame(f);
}

/** 페이로드는 입력 버퍼를 공유한다(복사하지 않음) */
export function decodeFrame(buf: Uint8Array): BusFrame {
  return sharedDecodeFrame(buf);
}

export type ClientRole = BridgeRoleInput;
export type HelloMsg = Extract<ClientMessage, { op: "hello" }>;
export type SubMsg = Extract<ClientMessage, { op: "sub" }>;
export type UnsubMsg = Extract<ClientMessage, { op: "unsub" }>;
export type WelcomeMsg = WelcomeMessage;
export type ErrorMsg = ErrorMessage;
export type GetReplyMsg = GetReplyMessage;

export type ClientMsg = HelloMsg | SubMsg | UnsubMsg;
export type ServerMsg = WelcomeMsg | ErrorMsg | GetReplyMsg | SubAckMessage | TopicDefMessage | Exclude<ServerMessage, WelcomeMsg | ErrorMsg | GetReplyMsg | SubAckMessage | TopicDefMessage>;

export function parseServerMsg(text: string): ServerMsg {
  const m = sharedParseServerMsg(text);
  if (
    m.op !== "welcome" &&
    m.op !== "error" &&
    m.op !== "get_reply" &&
    m.op !== "status_reply" &&
    m.op !== "sub_ack" &&
    m.op !== "topic_def"
  ) {
    throw new FrameError(`알 수 없는 op: ${String((m as { op: unknown }).op)}`);
  }
  return m;
}

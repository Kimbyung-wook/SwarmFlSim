// IMP-MON-002, IMP-MON-031: ui/shared/src/bridgeFrame.ts 단일 코덱 재사용 (OPN-032, DEC-027)
import {
  BRIDGE_DEFAULT_URL,
  BRIDGE_PROTOCOL,
  FrameError,
  PROTOBUF_ENCODING_PREFIX,
  decodeFrame as sharedDecodeFrame,
  encodeBusFrame,
  parseServerMsg as sharedParseServerMsg,
  protobufTypeName,
  type BridgePermission,
  type BridgeRole,
  type BridgeRoleInput,
  type BusFrame,
  type ClientMessage,
  type ErrorMessage,
  type GetReplyMessage,
  type ServerMessage,
  type WelcomeMessage,
} from "../../../shared/src/bridgeFrame";

export { BRIDGE_PROTOCOL, FrameError, PROTOBUF_ENCODING_PREFIX, protobufTypeName };
export type { BridgePermission, BridgeRole, BridgeRoleInput, BusFrame };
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
export type ServerMsg = WelcomeMsg | ErrorMsg | GetReplyMsg | Exclude<ServerMessage, WelcomeMsg | ErrorMsg | GetReplyMsg>;

export function parseServerMsg(text: string): ServerMsg {
  const m = sharedParseServerMsg(text);
  if (m.op !== "welcome" && m.op !== "error" && m.op !== "get_reply" && m.op !== "status_reply") {
    throw new FrameError(`알 수 없는 op: ${String((m as { op: unknown }).op)}`);
  }
  return m;
}

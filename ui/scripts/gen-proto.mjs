// IMP-UI-001, IMP-UI-101: ui/shared 단일 원천 proto 생성 → ui/src/gen 동기화 (OPN-032, REQ-NET-001)
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { generateSharedProto } from "../shared/scripts/gen-proto.mjs";

const uiDir = join(dirname(fileURLToPath(import.meta.url)), "..");
generateSharedProto([join(uiDir, "src", "gen")]);

// IMP-MON-001, IMP-MON-031: ui/shared 단일 원천 proto 생성 → ui/monitor/src/gen 동기화 (OPN-032, REQ-UI-005)
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { generateSharedProto } from "../../shared/scripts/gen-proto.mjs";

const monDir = join(dirname(fileURLToPath(import.meta.url)), "..");
generateSharedProto([join(monDir, "src", "gen")]);

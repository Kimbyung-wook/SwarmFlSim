// TC-MON-031: @swarm/shared 공용 패키지 통합 및 계약 0.29.0 공유 생성물 검증 (IMP-MON-031, OPN-032)
import { describe, expect, it } from "vitest";
import { PlanModificationRequestSchema, PlanModificationStatusSchema } from "./gen/swarm/v1/mp_pb";
import { AgentStateSnapshotSchema } from "./gen/swarm/v1/sim_pb";
import { decodeFrame, encodeFrame, parseServerMsg } from "./bridge/frame";
import { fmtBytes, fmtSimTime } from "./model/format";
import { ENTITY_KIND_LABELS, SIDE_LABELS } from "../../shared/src/entityLabels";

describe("TC-MON-031 ui/shared 통합 및 계약 0.29.0 정합", () => {
  it("ui/monitor 브리지 프레임 코덱이 @swarm/shared와 동일하게 동작하고 get_reply를 파싱한다", () => {
    const raw = encodeFrame({ key: "link/outcome/a/b", encoding: "application/protobuf;swarm.v1.LinkOutcome", payload: new Uint8Array([1, 2, 3]) });
    const d = decodeFrame(raw);
    expect(d.key).toBe("link/outcome/a/b");
    expect([...d.payload]).toEqual([1, 2, 3]);

    const reply = parseServerMsg('{"op":"get_reply","id":"r1","key":"sim/ctrl/scenario","samples":[{"key":"sim/ctrl/scenario","encoding":"e","payload_b64":""}]}');
    expect(reply.op).toBe("get_reply");
    if (reply.op === "get_reply") {
      expect(reply.samples).toHaveLength(1);
    }
  });

  it("포맷/라벨 공용 모듈과 계약 0.29.0 신규 proto 타입을 공유 참조한다", () => {
    expect(fmtSimTime(5_000_000n)).toBe("00:05.000");
    expect(fmtBytes(1024)).toBe("1.0 KiB");
    expect(ENTITY_KIND_LABELS.uav).toBe("UAV");
    expect(SIDE_LABELS.red).toBe("적군");
    expect(PlanModificationRequestSchema.typeName).toBe("swarm.v1.PlanModificationRequest");
    expect(PlanModificationStatusSchema.typeName).toBe("swarm.v1.PlanModificationStatus");
    expect(AgentStateSnapshotSchema.typeName).toBe("swarm.v1.AgentStateSnapshot");
  });
});

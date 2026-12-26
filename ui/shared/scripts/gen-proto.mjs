// IMP-UI-101: 단일 원천 proto/swarm/v1 → ui/shared/src/gen (protobuf-es, OPN-032)
// buf CLI와 protoc-gen-es는 ../node_modules (없으면 ../monitor/node_modules)에서 찾는다.
import { spawnSync } from "node:child_process";
import { cpSync, existsSync, rmSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const sharedDir = join(dirname(fileURLToPath(import.meta.url)), "..");
const uiDir = join(sharedDir, "..");

function findNodeModules() {
  const candidates = [
    join(uiDir, "node_modules"),
    join(uiDir, "monitor", "node_modules"),
  ];
  for (const nm of candidates) {
    if (existsSync(join(nm, "@bufbuild", "buf", "bin", "buf"))) return nm;
  }
  throw new Error("gen-proto: @bufbuild/buf를 ui/node_modules 또는 ui/monitor/node_modules에서 찾지 못했습니다.");
}

export function generateSharedProto(syncTargets = []) {
  const nm = findNodeModules();
  const bin = join(nm, ".bin");
  const sep = process.platform === "win32" ? ";" : ":";
  const env = { ...process.env, PATH: `${bin}${sep}${process.env.PATH ?? ""}` };
  const buf = join(nm, "@bufbuild", "buf", "bin", "buf");

  const r = spawnSync(process.execPath, [buf, "generate", "--template", "buf.gen.yaml"], {
    cwd: sharedDir,
    env,
    stdio: "inherit",
  });
  if (r.status !== 0) {
    console.error("gen-proto: shared buf generate 실패");
    process.exit(r.status ?? 1);
  }
  const srcGen = join(sharedDir, "src", "gen");
  for (const target of syncTargets) {
    const dest = resolve(target);
    rmSync(dest, { recursive: true, force: true });
    cpSync(srcGen, dest, { recursive: true });
    console.log(`gen-proto: ${srcGen} → ${dest} 동기화 완료`);
  }
  console.log("gen-proto: ui/shared/src/gen 생성 완료");
}

// 직접 실행 시 동기화 대상은 인자로 받는다.
if (process.argv[1] && resolve(process.argv[1]) === resolve(fileURLToPath(import.meta.url))) {
  generateSharedProto(process.argv.slice(2));
}

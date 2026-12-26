// IMP-UI-033, IMP-UI-099, IMP-UI-102: 데이터 소스·RBAC 역할 설정. URL 쿼리 > 환경변수 > 기본값 (DEC-020, DEC-027, docs/63)
// ?source=mock|bus  ?bridge=ws://host:8765/bus  ?gcs=gcs-01  ?role=admin|operator|approver|observer|control  ?operator=op-alpha
import {
  defaultBridgeUrl,
  isValidEntityId,
  normalizeBridgeRole,
  parseBridgeUrl,
  type BridgeRole,
} from "../shared/index";

export { defaultBridgeUrl };
export type { BridgeRole };

export type SourceKind = "mock" | "bus";

export const OPERATOR_ID_RE = /^[a-zA-Z0-9_-]{1,32}$/;

export interface SourceConfig {
  kind: SourceKind;
  bridgeUrl: string;
  /** null이면 C2 명령을 보내지 않는다(관찰만) */
  gcs: string | null;
  /** 정규화된 RBAC 역할 (`control` → `admin`, `?gcs=` 없으면 강제 `observer`) */
  role: BridgeRole;
  /** 선택 운용자 ID (`?operator=`, 최대 32자 `[a-zA-Z0-9_-]+`) */
  operator: string | null;
  /** 목 소스 UAV 수 (?uavs=N, 성능 확인용). null이면 기본 24대 */
  mockUavs: number | null;
}

/** 목 소스 UAV 수 → 편대 배치. 편대당 최대 10대 (IMP-UI-082) */
export function mockLayout(n: number): { flights: number; perFlight: number } {
  const perFlight = Math.min(10, Math.max(1, n));
  return { flights: Math.ceil(n / perFlight), perFlight };
}

export function parseSourceConfig(
  search: string,
  env: { VITE_BRIDGE_URL?: string; VITE_GCS?: string; VITE_ROLE?: string; VITE_OPERATOR?: string } = {},
  hostname?: string,
): SourceConfig {
  const q = new URLSearchParams(search);
  const kind: SourceKind = q.get("source") === "bus" ? "bus" : "mock";
  const bridgeUrl = parseBridgeUrl(search, env, hostname);
  const g = q.has("gcs") ? q.get("gcs")! : (env.VITE_GCS ?? "gcs-01");
  const gcs = g && isValidEntityId(g, 32) ? g : null;
  const rawRole = q.get("role") ?? env.VITE_ROLE;
  // docs/63 §1.1 불변식: ?gcs= 미지정이면 요청 역할과 무관하게 observer로 강등. ?role= 미지정 + 유효 ?gcs=면 admin(하위 호환).
  const role: BridgeRole = gcs ? (normalizeBridgeRole(rawRole) ?? "admin") : "observer";
  const rawOp = (q.get("operator") ?? env.VITE_OPERATOR ?? "").trim();
  const operator = rawOp && OPERATOR_ID_RE.test(rawOp) ? rawOp : null;
  const u = Number(q.get("uavs"));
  const mockUavs = Number.isInteger(u) && u >= 1 && u <= 200 ? u : null;
  return { kind, bridgeUrl, gcs, role, operator, mockUavs };
}

/** 소스를 바꾼 URL 쿼리. 다른 쿼리는 그대로 둔다 */
export function withSource(search: string, kind: SourceKind): string {
  const q = new URLSearchParams(search);
  q.set("source", kind);
  return `?${q.toString()}`;
}

/** 역할을 바꾼 URL 쿼리. 다른 쿼리는 그대로 둔다 */
export function withRole(search: string, role: BridgeRole): string {
  const q = new URLSearchParams(search);
  q.set("role", role);
  return `?${q.toString()}`;
}

/** IMP-UI-105: 브리지 프로토콜 버전 쿼리 (?proto=1|2, 기본 2 — docs/65 §5.2 권장 A) */
export function parseProtocol(search: string): 1 | 2 {
  const q = new URLSearchParams(search);
  return q.get("proto") === "1" ? 1 : 2;
}

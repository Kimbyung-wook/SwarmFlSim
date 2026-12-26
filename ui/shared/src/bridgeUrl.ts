// IMP-UI-099, IMP-UI-101: UI·Traffic Monitor 공용 WebSocket 브리지 주소 파싱 및 엔티티 ID 규칙 (OPN-032, DEC-027, DEC-050)

export const BRIDGE_DEFAULT_URL = "ws://localhost:8765/bus";

/** 계약 §2·시나리오 스키마 공통 엔티티 ID 패턴 (예: uav-001, gcs-01) */
export const ENTITY_ID_RE = /^[a-z][a-z0-9]*(-[a-z0-9]+)+$/;

/** 시나리오 엔티티 ID 최대 길이 (DEC-050: 무장 ID wpn-<id>-NN이 32자 안에 들도록 25자 제한) */
export const SCENARIO_ENTITY_ID_MAX_LEN = 25;

/** 일반 참여자/GCS ID 최대 길이 */
export const ENTITY_ID_MAX_LEN = 32;

export function isValidEntityId(id: string, maxLen: number = ENTITY_ID_MAX_LEN): boolean {
  return id.length > 0 && id.length <= maxLen && ENTITY_ID_RE.test(id);
}

export function defaultBridgeUrl(hostname?: string): string {
  return hostname ? `ws://${hostname}:8765/bus` : BRIDGE_DEFAULT_URL;
}

/**
 * URL 쿼리(`?bridge=` 또는 `?url=`) > 환경변수(`VITE_BRIDGE_URL`) > 호스트명 기본값 순으로 브리지 주소를 결정한다.
 */
export function parseBridgeUrl(
  search: string,
  env: { VITE_BRIDGE_URL?: string } = {},
  hostname?: string,
): string {
  const q = new URLSearchParams(search);
  return q.get("bridge") || q.get("url") || env.VITE_BRIDGE_URL || defaultBridgeUrl(hostname);
}

// IMP-UI-007: 카메라 시점 구조 (REQ-UI-007). 엔티티 자세 쿼터니언으로 카메라 자세를 만든다.
// IMP-UI-094: SensorStore의 boresightNed를 받아 짐벌 시점 방향을 계산한다 (없으면 기본 pan/tilt 폴백).
import type { EntityView } from "./entityView";
import { wrap2Pi } from "./attitude";

export type CameraMode = "free" | "chase" | "fpv" | "gimbal";

/** Cesium Camera.setView 규약: heading 북쪽 기준 시계방향, pitch 아래 −, roll 오른쪽 +. rad */
export interface CameraPose {
  lat: number;
  lon: number;
  alt: number;
  heading: number;
  pitch: number;
  roll: number;
}

export interface ChaseOptions {
  backM: number;
  upM: number;
}

export interface GimbalAngles {
  pan: number;  // 기체 기수 기준, 오른쪽 +
  tilt: number; // 아래 −
}

export interface GimbalOptions {
  pan?: number;
  tilt?: number;
  /** SensorActivity.boresight_ned (NED 벡터). 유효하면 pan/tilt보다 우선한다 */
  boresightNed?: readonly [number, number, number] | null;
}

const DEFAULT_GIMBAL: GimbalAngles = { pan: 0, tilt: -0.5 };
const R_EARTH = 6378137;

/** NED 지향 벡터를 Cesium 안정화 짐벌 자세(heading, pitch, roll=0)로 바꾼다. 영벡터·비유한이면 null */
export function boresightToOrientation(
  boresightNed: readonly [number, number, number],
  fallbackHeading: number,
): { heading: number; pitch: number; roll: number } | null {
  const [n, e, d] = boresightNed;
  if (!Number.isFinite(n) || !Number.isFinite(e) || !Number.isFinite(d)) return null;
  const norm = Math.hypot(n, e, d);
  if (norm <= 1e-9) return null;
  const horiz = Math.hypot(n, e);
  const heading = horiz > 1e-9 ? wrap2Pi(Math.atan2(e, n)) : wrap2Pi(fallbackHeading);
  const pitch = Math.atan2(-d, horiz);
  return { heading, pitch, roll: 0 };
}

/** 진행 방향 기준 (전방 f, 오른쪽 r, 위 u) m 만큼 옮긴 위치 */
export function offsetLocal(e: Pick<EntityView, "lat" | "lon" | "alt">, yaw: number, f: number, r: number, u: number) {
  const n = f * Math.cos(yaw) - r * Math.sin(yaw);
  const east = f * Math.sin(yaw) + r * Math.cos(yaw);
  const latRad = (e.lat * Math.PI) / 180;
  return {
    lat: e.lat + (n / R_EARTH) * (180 / Math.PI),
    lon: e.lon + (east / (R_EARTH * Math.cos(latRad))) * (180 / Math.PI),
    alt: e.alt + u,
  };
}

/** free 모드에서는 null (사용자가 카메라를 직접 조작) */
export function cameraPose(
  e: EntityView,
  mode: CameraMode,
  chase: ChaseOptions = { backM: 120, upM: 40 },
  gimbal: GimbalOptions = DEFAULT_GIMBAL,
): CameraPose | null {
  const { yaw, pitch, roll } = e.euler;
  switch (mode) {
    case "free":
      return null;
    case "fpv":
      return { lat: e.lat, lon: e.lon, alt: e.alt, heading: wrap2Pi(yaw), pitch, roll };
    case "gimbal": {
      const fromSensor = gimbal.boresightNed ? boresightToOrientation(gimbal.boresightNed, yaw) : null;
      if (fromSensor) return { lat: e.lat, lon: e.lon, alt: e.alt, ...fromSensor };
      const pan = gimbal.pan ?? DEFAULT_GIMBAL.pan;
      const tilt = gimbal.tilt ?? DEFAULT_GIMBAL.tilt;
      // 안정화 짐벌: 기체 롤·피치와 무관하게 수평 기준으로 pan/tilt
      return { lat: e.lat, lon: e.lon, alt: e.alt, heading: wrap2Pi(yaw + pan), pitch: tilt, roll: 0 };
    }
    case "chase": {
      // 지상 진행 방향 기준 뒤·위에서 기체를 내려다본다
      const p = offsetLocal(e, e.heading, -chase.backM, 0, chase.upM);
      return { ...p, heading: e.heading, pitch: -Math.atan2(chase.upM, chase.backM), roll: 0 };
    }
  }
}

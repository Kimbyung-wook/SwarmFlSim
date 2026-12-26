// IMP-UI-104: 절차적 3D 항공기 모델(glTF 2.0 data URI) 및 NED→Cesium 자세 변환 (docs/64 §5)
// 동체 + 주익 + 수평/수직 미익 삼각형을 하나의 glTF 2.0 버퍼로 생성해 오프라인에서 외부 파일 없이 렌더링한다.
import { encodeBase64 } from "../shared/index";
import type { EntityView } from "../model/entityView";

export type AircraftModelMode = "billboard" | "gltf3d";

/** 3D 모델 자동 폴백 기준 대수 (docs/64 §5: 50대 이상 시 LOD 자동 폴백) */
export const AIRCRAFT_3D_MAX_ENTITIES = 50;

export interface HeadingPitchRollRad {
  heading: number;
  pitch: number;
  roll: number;
}

/**
 * NED → FRD 오일러/자세를 Cesium HeadingPitchRoll(rad)로 변환한다.
 * Cesium: heading은 북쪽 기준 시계방향(+), pitch는 기수 들림(+), roll은 오른쪽 날개 내림(+).
 * (docs/10_contracts.md §2의 ZYX 오일러 규약과 동일)
 */
export function entityHeadingPitchRoll(e: Pick<EntityView, "euler" | "heading" | "speed">): HeadingPitchRollRad {
  const heading = e.speed > 0.5 ? e.heading : e.euler.yaw;
  return {
    heading,
    pitch: e.euler.pitch,
    roll: e.euler.roll,
  };
}

/**
 * 절차적 고정익 항공기 정점 좌표 (로컬 좌표계: +X 기수, +Y 좌측 날개, +Z 상방, 단위 m).
 * 동체 + 주익 + 수평 미익 + 수직 미익 = 12 삼각형 (36 정점).
 */
export function buildAircraftTriangles(): Float32Array {
  const tris: number[] = [];
  const tri = (
    a: [number, number, number],
    b: [number, number, number],
    c: [number, number, number],
  ) => {
    tris.push(...a, ...b, ...c);
  };

  // 동체 상/하/좌/우 피라미드 (기수 x=+10, 꼬리 x=-10)
  const nose: [number, number, number] = [10, 0, 0];
  const tail: [number, number, number] = [-10, 0, 0];
  const fTop: [number, number, number] = [1, 0, 1.4];
  const fBot: [number, number, number] = [1, 0, -1.0];
  const fLeft: [number, number, number] = [1, 1.2, 0];
  const fRight: [number, number, number] = [1, -1.2, 0];
  tri(nose, fRight, fTop);
  tri(nose, fTop, fLeft);
  tri(nose, fLeft, fBot);
  tri(nose, fBot, fRight);
  tri(tail, fTop, fRight);
  tri(tail, fLeft, fTop);
  tri(tail, fBot, fLeft);
  tri(tail, fRight, fBot);

  // 주익 (좌/우 양면)
  const wRootF: [number, number, number] = [3, 0, 0.2];
  const wRootB: [number, number, number] = [-2.5, 0, 0.2];
  const wTipL: [number, number, number] = [-1.5, 13, 0.4];
  const wTipR: [number, number, number] = [-1.5, -13, 0.4];
  tri(wRootF, wTipL, wRootB);
  tri(wRootF, wRootB, wTipR);

  // 수평 미익
  const hRootF: [number, number, number] = [-6.5, 0, 0.4];
  const hRootB: [number, number, number] = [-9.8, 0, 0.4];
  const hTipL: [number, number, number] = [-9.5, 4.5, 0.5];
  const hTipR: [number, number, number] = [-9.5, -4.5, 0.5];
  tri(hRootF, hTipL, hRootB);
  tri(hRootF, hRootB, hTipR);

  // 수직 미익
  const vF: [number, number, number] = [-6.2, 0, 0.3];
  const vB: [number, number, number] = [-10, 0, 0.3];
  const vTop: [number, number, number] = [-9.4, 0, 4.2];
  tri(vF, vB, vTop);

  return new Float32Array(tris);
}

/**
 * 절차적 고정익 항공기 glTF 2.0 JSON data URI 생성 (외부 파일 의존 없음).
 * 같은 색상 요청은 캐싱해 재사용한다.
 */
const uriCache = new Map<string, string>();

export function hexToRgbNorm(hex: string): [number, number, number] {
  const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex.trim());
  if (!m) return [0.22, 0.74, 0.97];
  return [
    Number.parseInt(m[1], 16) / 255,
    Number.parseInt(m[2], 16) / 255,
    Number.parseInt(m[3], 16) / 255,
  ];
}

export function proceduralAircraftGltfUri(colorHex = "#38bdf8"): string {
  const cached = uriCache.get(colorHex);
  if (cached) return cached;
  const positions = buildAircraftTriangles();
  const vertexCount = positions.length / 3;
  const bytes = new Uint8Array(positions.buffer);
  const b64 = encodeBase64(bytes);
  const [r, g, b] = hexToRgbNorm(colorHex);

  const gltf = {
    asset: { version: "2.0", generator: "SwarmFlSim-procedural" },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0 }],
    materials: [
      {
        pbrMetallicRoughness: {
          baseColorFactor: [r, g, b, 1.0],
          metallicFactor: 0.2,
          roughnessFactor: 0.55,
        },
        doubleSided: true,
      },
    ],
    meshes: [
      {
        primitives: [
          {
            attributes: { POSITION: 0 },
            material: 0,
            mode: 4, // TRIANGLES
          },
        ],
      },
    ],
    buffers: [{ uri: `data:application/octet-stream;base64,${b64}`, byteLength: bytes.byteLength }],
    bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: bytes.byteLength, target: 34962 }],
    accessors: [
      {
        bufferView: 0,
        componentType: 5126, // FLOAT
        count: vertexCount,
        type: "VEC3",
        min: [-10, -13, -1],
        max: [10, 13, 4.2],
      },
    ],
  };

  const uri = `data:model/gltf+json;base64,${encodeBase64(new TextEncoder().encode(JSON.stringify(gltf)))}`;
  uriCache.set(colorHex, uri);
  return uri;
}

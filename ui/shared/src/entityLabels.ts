// IMP-UI-099, IMP-UI-101: UI·Traffic Monitor 공용 엔티티 종류·진영 라벨 및 색상 (OPN-032)

export type ScenarioEntityKind =
  | "uav"
  | "gcs"
  | "ground_target"
  | "air_target"
  | "missile"
  | "fpv"
  | "jammer_site";

export type ScenarioSide = "blue" | "red" | "neutral";

export type EntityClass = "air" | "ground" | "unknown";

export const ENTITY_KIND_LABELS: Record<ScenarioEntityKind, string> = {
  uav: "UAV",
  gcs: "GCS",
  ground_target: "지상표적",
  air_target: "공중표적",
  missile: "발사체",
  fpv: "FPV",
  jammer_site: "재밍기지",
};

export const SIDE_LABELS: Record<ScenarioSide, string> = {
  blue: "청군",
  red: "적군",
  neutral: "중립",
};

export const SIDE_COLORS: Record<ScenarioSide | "unknown", string> = {
  blue: "#38bdf8",
  red: "#f43f5e",
  neutral: "#4ade80",
  unknown: "#facc15",
};

export const CLASS_LABELS: Record<EntityClass, string> = {
  air: "비행체",
  ground: "지상체",
  unknown: "미확인",
};

export function isAirborneKindName(kind: ScenarioEntityKind): boolean {
  return kind === "uav" || kind === "fpv" || kind === "air_target" || kind === "missile";
}

export function entityClassFromName(kind: ScenarioEntityKind | string): EntityClass {
  switch (kind) {
    case "uav":
    case "fpv":
    case "air_target":
    case "missile":
      return "air";
    case "gcs":
    case "ground_target":
    case "jammer_site":
      return "ground";
    default:
      return "unknown";
  }
}

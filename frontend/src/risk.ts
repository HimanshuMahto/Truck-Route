import type { Level, LevelLabel } from "./types";

export const LEVELS: { level: Level; label: LevelLabel; color: string; rgb: [number, number, number] }[] = [
  { level: 0, label: "Low", color: "#5b9a68", rgb: [91, 154, 104] },
  { level: 1, label: "Moderate", color: "#e9b300", rgb: [233, 179, 0] },
  { level: 2, label: "High", color: "#e5671b", rgb: [229, 103, 27] },
  { level: 3, label: "Severe", color: "#c1272d", rgb: [193, 39, 45] },
  { level: 4, label: "No Travel", color: "#1e1e1e", rgb: [30, 30, 30] },
];

export const levelColor = (l: number) => LEVELS[Math.max(0, Math.min(4, Math.round(l)))].color;
export const levelLabel = (l: number) => LEVELS[Math.max(0, Math.min(4, Math.round(l)))].label;

export function rampColor(v: number): [number, number, number, number] {
  const x = Math.max(0, Math.min(4, v));
  const i = Math.min(3, Math.floor(x));
  const t = x - i;
  const a = LEVELS[i].rgb;
  const b = LEVELS[i + 1].rgb;
  const alpha = 0.14 + Math.min(1, x) * 0.4;
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, alpha];
}

export function riskSummary(miles: Record<LevelLabel, number>): string {
  const parts = (["No Travel", "Severe", "High", "Moderate"] as LevelLabel[])
    .filter((l) => miles[l] >= 0.5)
    .map((l) => `${l} ${Math.round(miles[l])} mi`);
  return parts.length ? parts.join(", ") : "Low risk the whole way";
}

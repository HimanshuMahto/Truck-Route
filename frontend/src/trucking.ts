import { BROWSER_TZ } from "./format";
import type { BreakPreset, BreakRules, RulesMode, Truck } from "./types";

export const BREAK_PRESETS: Record<Exclude<BreakPreset, "custom">, BreakRules> = {
  india: { preset: "india", every_h: 5, break_min: 30, daily_h: 8, overnight_h: 10 },
  us: { preset: "us", every_h: 8, break_min: 30, daily_h: 11, overnight_h: 10 },
  none: { preset: "none", every_h: 0, break_min: 0, daily_h: 0, overnight_h: 0 },
};

export const BREAK_CHOICES: { value: BreakPreset; label: string }[] = [
  { value: "india", label: "India" },
  { value: "us", label: "US" },
  { value: "custom", label: "Custom" },
  { value: "none", label: "None" },
];

export const CUSTOM_LIMITS = {
  every_h: { min: 1, max: 12, step: 0.5, label: "Rest after", unit: "h" },
  break_min: { min: 10, max: 120, step: 5, label: "Rest for", unit: "min" },
  daily_h: { min: 1, max: 16, step: 0.5, label: "Drive a day", unit: "h" },
  overnight_h: { min: 4, max: 14, step: 0.5, label: "Overnight", unit: "h" },
} as const;

export type CustomKey = keyof typeof CUSTOM_LIMITS;

export const DEFAULT_TRUCK: Truck = { height_m: 3.8, width_m: 2.6, length_m: 12, weight_t: 25, hazmat: false };

export const TRUCK_FIELDS = {
  height_m: { min: 2, max: 5, step: 0.1, label: "Height", unit: "m" },
  width_m: { min: 1.5, max: 3.5, step: 0.1, label: "Width", unit: "m" },
  length_m: { min: 4, max: 30, step: 0.5, label: "Length", unit: "m" },
  weight_t: { min: 3.5, max: 60, step: 0.5, label: "Gross weight", unit: "t" },
} as const;

export type TruckKey = keyof typeof TRUCK_FIELDS;

export const DEFAULT_RULES: RulesMode = "extended";

export function defaultBreaks(tz: string = BROWSER_TZ): BreakRules {
  return tz.startsWith("America/") || tz.startsWith("US/") || tz === "Pacific/Honolulu" ? BREAK_PRESETS.us : BREAK_PRESETS.india;
}

function hours(h: number): string {
  const whole = Math.floor(h);
  const mins = Math.round((h - whole) * 60);
  if (!mins) return `${whole} h`;
  return whole ? `${whole} h ${mins} min` : `${mins} min`;
}

export function describeBreaks(b: BreakRules): string {
  if (b.preset === "none") return "No rest stops added. Times are pure driving time.";
  return `${b.break_min} min rest after every ${hours(b.every_h)} of driving. After ${hours(b.daily_h)} of driving in a day, ${hours(b.overnight_h)} overnight.`;
}

export function describeTruck(t: Truck): string {
  return `${t.height_m} m high, ${t.width_m} m wide, ${t.length_m} m long, ${t.weight_t} t${t.hazmat ? ", hazardous goods" : ""}`;
}

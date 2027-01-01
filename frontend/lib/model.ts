import type { AlertOut, ExcursionOut, ShipmentRow } from "./types";

export type Point = { ts: string; avg: number; min: number; max: number; humidity: number | null };
export type Series = { bucket_seconds: number; points: Point[] };
export type Report = {
  verdict: "needs_review" | "within_limits";
  reasons: string[];
  readings: number;
  min_c: number | null;
  max_c: number | null;
  mean_kinetic_c: number | null;
  minutes_outside: number;
  excursions: ExcursionOut[];
  gaps: { from: string; to: string; minutes: number }[];
  unusual: unknown[];
  limits: { min_c: number; max_c: number; allowed_excursion_minutes: number; source: string };
};
export type Reading = { shipment_id: string | null; device_id: string; ts: string; temperature: number; humidity: number | null };
export type Alert = AlertOut;

export const CONDITION: Record<string, { label: string; icon: string; tone: string }> = {
  critical: { label: "Outside the limits", icon: "!", tone: "text-out" },
  unknown: { label: "No signal", icon: "?", tone: "text-warn" },
  warning: { label: "Close to a limit", icon: "~", tone: "text-warn" },
  normal: { label: "Within the limits", icon: "✓", tone: "text-good" },
  finished: { label: "Arrived", icon: "■", tone: "text-soft" },
};
const ORDER = ["critical", "unknown", "warning", "normal", "finished"];
export const worstFirst = (a: ShipmentRow, b: ShipmentRow) =>
  ORDER.indexOf(a.condition) - ORDER.indexOf(b.condition) || a.reference.localeCompare(b.reference);

export const degrees = (value: number | null | undefined, digits = 1) =>
  value == null ? "–" : `${value.toFixed(digits).replace("-", "−")} °C`;

export const pointOf = (reading: Reading): Point => ({
  ts: reading.ts,
  avg: reading.temperature,
  min: reading.temperature,
  max: reading.temperature,
  humidity: reading.humidity,
});

/** The stored series followed by readings that arrived while the page was open. */
export function extend(series: Point[], live: Point[]): Point[] {
  const last = series.at(-1)?.ts ?? "";
  return [...series, ...live.filter((point) => new Date(point.ts) > new Date(last || 0))];
}

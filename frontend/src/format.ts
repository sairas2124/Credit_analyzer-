/** Display formatting only. Nothing here derives an official value. */
export const pct = (v: unknown, d = 1) => (num(v) === null ? "—" : `${(100 * (num(v) as number)).toFixed(d)}%`);
export const fix = (v: unknown, d = 3) => (num(v) === null ? "—" : (num(v) as number).toFixed(d));
export const int = (v: unknown) => (num(v) === null ? "—" : Math.round(num(v) as number).toLocaleString("en-US"));
export const usd = (v: unknown) => (num(v) === null ? "—" : `$${Math.round(num(v) as number).toLocaleString("en-US")}`);
export const pctAxis = (v: number) => `${(100 * v).toFixed(0)}%`;
export const pctAxis1 = (v: number) => `${(100 * v).toFixed(1)}%`;
export function num(v: unknown): number | null {
  if (v === null || v === undefined || v === "") return null;
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? n : null;
}
export const humanize = (s: string | null | undefined) => (s ? s.replace(/_/g, " ") : "—");
/** Colorblind-safe categorical palette (Okabe-Ito). */
export const SERIES = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#7A7A7A", "#000000"];
export const ACCENT = "#0072B2";
export const MUTED = "#9aa3af";

/** Saved evaluation reports, served read-only by GET /reports/{name} (whitelisted aggregate files). */
import Papa from "papaparse";
import { ApiError, call } from "./client";

export type Row = Record<string, string | number | boolean | null>;

export async function reportCsv(name: string, apiKey: string | null): Promise<Row[]> {
  const text = await call<string>(`/reports/${name}`, { apiKey });
  if (typeof text !== "string") throw new ApiError(500, `${name} is not CSV`);
  const out = Papa.parse<Row>(text, { header: true, dynamicTyping: true, skipEmptyLines: true });
  return out.data;
}

export async function reportJson<T>(name: string, apiKey: string | null): Promise<T> {
  return call<T>(`/reports/${name}`, { apiKey });
}

export async function reportText(name: string, apiKey: string | null): Promise<string> {
  const t = await call<unknown>(`/reports/${name}`, { apiKey });
  return typeof t === "string" ? t : JSON.stringify(t, null, 1);
}

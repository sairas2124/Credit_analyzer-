/** Typed client for the credit-risk API. Types come from src/api/schema.d.ts, generated from
 * api/openapi.json (`npm run gen:types`). This module only transports JSON: it never derives
 * a PD, score, band, decision, affordability status, SICR flag or referral route. */
import type { components } from "./schema";

type S = components["schemas"];
export type Prediction = S["Prediction"];
export type Reason = S["Reason"];
export type ModelInfo = S["ModelInfo"];
export type Health = S["Health"];
export type FeatureImportance = S["FeatureImportance"];
export type WhatIfResult = S["WhatIfResult"];
export type BatchResult = S["BatchResult"];
export type Referral = S["Referral"];
export type ReferralList = S["ReferralList"];
export type ReferralDetail = S["ReferralDetail"];
export type ResolveRequest = S["ResolveRequest"];
export type PolicySimulation = S["PolicySimulation"] & Record<string, unknown>;
export type Applicant = Record<string, string | number | null>;
export type FieldSpec = {
  type: "number" | "integer" | "category" | "enum_int" | "month" | "date";
  required?: boolean;
  gt?: number;
  ge?: number;
  le?: number;
  values?: (string | number)[];
  train_p001?: number;
  train_p999?: number;
  label?: string;
  unit?: string;
};

export const API_BASE = "/api";

export type FieldError = { loc: (string | number)[]; msg: string; type?: string };

/** An error response, kept apart by status so the UI can show the right banner. */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;
  readonly requestId?: string;
  constructor(status: number, detail: unknown, requestId?: string) {
    super(typeof detail === "string" ? detail : `HTTP ${status}`);
    this.status = status;
    this.detail = detail;
    this.requestId = requestId;
  }
  get fieldErrors(): FieldError[] {
    return Array.isArray(this.detail) ? (this.detail as FieldError[]) : [];
  }
}

export async function call<T>(path: string, opts: { method?: string; body?: unknown; apiKey?: string | null } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (opts.body !== undefined) headers["content-type"] = "application/json";
  if (opts.apiKey) headers["X-API-Key"] = opts.apiKey;
  let res: Response;
  try {
    res = await fetch(API_BASE + path, { method: opts.method ?? "GET", headers, body: opts.body === undefined ? undefined : JSON.stringify(opts.body) });
  } catch {
    throw new ApiError(0, "The API cannot be reached. Is it running (make up)?");
  }
  const text = await res.text();
  let data: unknown = text;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    /* non-JSON body (CSV, markdown) */
  }
  if (!res.ok) {
    const d = (data ?? {}) as { detail?: unknown; request_id?: string };
    throw new ApiError(res.status, d.detail ?? text, d.request_id);
  }
  return data as T;
}

export const api = {
  health: () => call<Health>("/health"),
  modelInfo: () => call<ModelInfo>("/model-info"),
  featureImportance: (top = 20) => call<FeatureImportance>(`/feature-importance?top=${top}`),
  predict: (a: Applicant) => call<Prediction>("/predict", { method: "POST", body: a }),
  explain: (a: Applicant) => call<Prediction>("/predict/explain", { method: "POST", body: a }),
  batch: (rows: Applicant[]) => call<BatchResult>("/predict/batch", { method: "POST", body: rows }),
  whatIf: (applicant: Applicant, feature: string, value: unknown) =>
    call<WhatIfResult>("/what-if", { method: "POST", body: { applicant, feature, value } }),
  referrals: (apiKey: string | null) => call<ReferralList>("/referrals", { apiKey }),
  referral: (id: string, apiKey: string | null) => call<ReferralDetail>(`/referrals/${encodeURIComponent(id)}`, { apiKey }),
  resolve: (id: string, body: ResolveRequest, apiKey: string | null) =>
    call<Referral>(`/referrals/${encodeURIComponent(id)}/resolve`, { method: "POST", body, apiKey }),
  simulateCutoff: (cutoff: number, apiKey: string | null) => call<PolicySimulation>(`/policy/simulate?cutoff_pd=${cutoff}`, { apiKey }),
  simulateMargin: (m: number, apiKey: string | null) => call<PolicySimulation>(`/policy/simulate?margin_of_safety=${m}`, { apiKey }),
};

/** UI_STUB: hand-written, API-shaped objects for component tests only. They are NOT data records:
 * values are deliberately artificial (PD 0.5, score 500, "UI stub" text), never reach reports/, and
 * exist only to exercise rendering paths. Real-data agreement between screen and API is tested
 * end to end on the golden records (e2e/workflows.spec.ts). */
import type { ModelInfo, Prediction } from "../api/client";

export const STUB_SCHEMA = {
  loan_amnt: { type: "number", required: true, gt: 0, le: 1000000, train_p001: 1000, train_p999: 40000, label: "Loan amount", unit: "usd" },
  term: { type: "enum_int", values: [36, 60], required: true, label: "Loan term (months)" },
  home_ownership: { type: "category", values: ["MORTGAGE", "OWN", "RENT"], required: true, label: "Home ownership" },
  application_month: { type: "month", required: true, label: "Application month (YYYY-MM)" },
  dti: { type: "number", required: false, ge: 0, le: 100, label: "Debt-to-income ratio" },
};

export const stubPrediction = (over: Partial<Prediction> = {}): Prediction => ({
  request_id: "uistub0000000000",
  model_version: "vSTUB",
  pd: 0.5,
  pd_raw_model: 0.5,
  score: 500,
  band: "High",
  decision: "refer",
  referral_reason: "near_cutoff",
  referral_reasons_all: ["near_cutoff"],
  committee_queue: "credit_committee",
  due_date: "2000-01-01",
  reasons_raise: [{ feature: "stub_a", group: "stub", text: "UI stub reason A", shap_log_odds: 0.5 }],
  reasons_lower: [{ feature: "stub_b", group: "stub", text: "UI stub reason B", shap_log_odds: -0.5 }],
  applicant_sentence: "UI stub sentence.",
  affordability_status: "ok",
  payment_to_income_pct: null,
  reliability: "normal",
  calibration_status: "calibrated",
  feature_tier: "A",
  data_staleness_warning: null,
  sicr_flag: "not_assessed",
  expected_loss: { amount: 1, assumptions: "UI stub" },
  regulatory: { mode: "stub_mode", compliance_claim: "none", status: "UI stub" },
  warnings: ["tier_b_unavailable: UI stub"],
  pd_interval: null,
  disclaimer: "UI stub disclaimer.",
  ...over,
});

export const stubInfo = (over: Partial<ModelInfo> = {}): ModelInfo => ({
  model_version: "vSTUB", model_name: "stub", status: "stub_status", built_utc: "2000-01-01", metrics_test: {},
  break_even_pd: 0.5, margin_of_safety: 0.5, approve_pd_max: 0.5, bands_pd_from: {}, regulatory_mode: "stub_mode", compliance_claim: "none",
  validation: "stub", pd_interval: "stub", known_weaknesses: [], feature_schema: STUB_SCHEMA as any,
  data_as_of: { latest_issue_month: "2000-01", retrieved: "2000-01-01", note: "stub" }, tier_b_available: false, monitoring_thresholds: {},
  disclaimer: "UI stub disclaimer.", ...over,
});

/** Routes fetch() to canned responses: { "/model-info": [200, body], ... } (prefix match, /api stripped). */
export function mockFetch(routes: Record<string, [number, unknown] | (() => Promise<never>)>) {
  const calls: { url: string; init?: RequestInit }[] = [];
  const fn = async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    const path = url.replace(/^\/api/, "");
    const key = Object.keys(routes).sort((a, b) => b.length - a.length).find((k) => path.startsWith(k));
    if (!key) return new Response(JSON.stringify({ detail: "no stub" }), { status: 404 });
    const r = routes[key];
    if (typeof r === "function") return r();
    const [status, body] = r;
    return new Response(typeof body === "string" ? body : JSON.stringify(body), { status });
  };
  (globalThis as any).fetch = fn;
  return calls;
}

/** Field-level checks that mirror the API's Pydantic rules (generated from the same training schema
 * that /model-info publishes). They only give early messages; the API remains the authority, and its
 * 422 errors are mapped back onto the fields. */
import type { Applicant, FieldSpec } from "../../api/client";

const MONTH = /^(19[5-9]\d|20\d\d)-(0[1-9]|1[0-2])$/;
const DATE = /^\d{4}-\d{2}-\d{2}$/;

export function validateField(spec: FieldSpec, raw: string): string | null {
  const v = raw.trim();
  if (v === "") return spec.required ? "Required." : null;
  switch (spec.type) {
    case "number":
    case "integer": {
      const n = Number(v);
      if (!Number.isFinite(n)) return "Enter a number.";
      if (spec.type === "integer" && !Number.isInteger(n)) return "Enter a whole number.";
      if (spec.gt !== undefined && !(n > spec.gt)) return `Must be greater than ${spec.gt}.`;
      if (spec.ge !== undefined && !(n >= spec.ge)) return `Must be at least ${spec.ge}.`;
      if (spec.le !== undefined && !(n <= spec.le)) return `Must be at most ${spec.le}.`;
      return null;
    }
    case "category":
    case "enum_int":
      return (spec.values ?? []).map(String).includes(v) ? null : `Choose one of: ${(spec.values ?? []).join(", ")}.`;
    case "month":
      return MONTH.test(v) ? null : "Use YYYY-MM (for example 2017-06).";
    case "date": {
      if (!DATE.test(v)) return "Use YYYY-MM-DD.";
      const d = new Date(v + "T00:00:00Z");
      return Number.isNaN(d.getTime()) || d.toISOString().slice(0, 10) !== v ? "Not a real date." : null;
    }
    default:
      return null;
  }
}

/** Informational only: the API flags such values for review; it does not reject them. */
export function rangeHint(spec: FieldSpec, raw: string): string | null {
  if (spec.train_p001 === undefined || spec.train_p999 === undefined || raw.trim() === "") return null;
  const n = Number(raw);
  if (!Number.isFinite(n)) return null;
  return n < spec.train_p001 || n > spec.train_p999
    ? `Outside the training range (${spec.train_p001} to ${spec.train_p999}): the API will flag it for review.`
    : null;
}

export function validateAll(schema: Record<string, FieldSpec>, values: Record<string, string>): Record<string, string> {
  const errs: Record<string, string> = {};
  for (const [name, spec] of Object.entries(schema)) {
    const e = validateField(spec, values[name] ?? "");
    if (e) errs[name] = e;
  }
  return errs;
}

/** Text inputs to the JSON the API expects (types only; no value is changed or derived). */
export function toPayload(schema: Record<string, FieldSpec>, values: Record<string, string>): Applicant {
  const out: Applicant = {};
  for (const [name, spec] of Object.entries(schema)) {
    const v = (values[name] ?? "").trim();
    if (v === "") {
      out[name] = null;
      continue;
    }
    out[name] = spec.type === "number" || spec.type === "integer" || spec.type === "enum_int" ? Number(v) : v;
  }
  return out;
}

export function fromPayload(schema: Record<string, FieldSpec>, payload: Record<string, unknown>): { values: Record<string, string>; unknown: string[] } {
  const values: Record<string, string> = {};
  for (const name of Object.keys(schema)) values[name] = payload[name] === null || payload[name] === undefined ? "" : String(payload[name]);
  return { values, unknown: Object.keys(payload).filter((k) => !(k in schema)) };
}

/** Maps API 422 errors ({loc: ["body", field], msg}) onto form fields. */
export function apiErrorsToFields(schema: Record<string, FieldSpec>, errors: { loc: (string | number)[]; msg: string }[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const e of errors) {
    const f = [...e.loc].reverse().find((x) => typeof x === "string" && x in schema) as string | undefined;
    out[f ?? "_form"] = (out[f ?? "_form"] ? out[f ?? "_form"] + " " : "") + e.msg;
  }
  return out;
}

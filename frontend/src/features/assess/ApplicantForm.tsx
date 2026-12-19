import { useMemo, useState } from "react";
import type { Applicant, FieldSpec } from "../../api/client";
import { apiErrorsToFields, fromPayload, rangeHint, toPayload, validateAll, validateField } from "./validation";

type Props = {
  schema: Record<string, FieldSpec>;
  busy: boolean;
  serverErrors?: { loc: (string | number)[]; msg: string }[];
  onSubmit: (a: Applicant) => void;
  submitLabel?: string;
};

export function ApplicantForm({ schema, busy, serverErrors = [], onSubmit, submitLabel = "Assess" }: Props) {
  const empty = useMemo(() => Object.fromEntries(Object.keys(schema).map((k) => [k, ""])), [schema]);
  const [values, setValues] = useState<Record<string, string>>(empty);
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const [submitted, setSubmitted] = useState(false);
  const [json, setJson] = useState("");
  const [jsonMsg, setJsonMsg] = useState<string | null>(null);
  const local = validateAll(schema, values);
  const server = apiErrorsToFields(schema, serverErrors);
  const required = Object.entries(schema).filter(([, s]) => s.required);
  const optional = Object.entries(schema).filter(([, s]) => !s.required);

  const set = (k: string, v: string) => setValues((s) => ({ ...s, [k]: v }));
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    if (Object.keys(validateAll(schema, values)).length === 0) onSubmit(toPayload(schema, values));
  };
  const loadJson = () => {
    try {
      const parsed = JSON.parse(json);
      const { values: v, unknown } = fromPayload(schema, parsed.payload ?? parsed);
      setValues(v);
      setJsonMsg(unknown.length ? `Loaded. Ignored unknown fields: ${unknown.join(", ")}.` : "Loaded.");
    } catch {
      setJsonMsg("That is not valid JSON.");
    }
  };

  const field = ([name, spec]: [string, FieldSpec]) => {
    const err = (touched[name] || submitted ? local[name] : null) ?? server[name] ?? null;
    const hint = !err ? rangeHint(spec, values[name]) : null;
    const id = `f-${name}`;
    const base = spec.label ?? name;
    const label = spec.unit && !base.includes(`(${spec.unit}`) ? `${base} (${spec.unit})` : base;
    const common = {
      id,
      name,
      value: values[name],
      "aria-invalid": !!err,
      "aria-describedby": err || hint ? `${id}-msg` : undefined,
      onBlur: () => setTouched((t) => ({ ...t, [name]: true })),
    };
    return (
      <div className={`field${err ? " has-error" : ""}`} key={name}>
        <label htmlFor={id}>
          {label}
          {spec.required && <span className="req" aria-hidden> *</span>}
        </label>
        {spec.values ? (
          <select {...common} onChange={(e) => set(name, e.target.value)}>
            <option value="">{spec.required ? "Choose…" : "(not provided)"}</option>
            {spec.values.map((v) => (
              <option key={String(v)} value={String(v)}>{String(v)}</option>
            ))}
          </select>
        ) : (
          <input
            {...common}
            type="text"
            inputMode={spec.type === "number" || spec.type === "integer" ? "decimal" : "text"}
            placeholder={spec.type === "month" ? "YYYY-MM" : spec.type === "date" ? "YYYY-MM-DD" : ""}
            autoComplete="off"
            onChange={(e) => set(name, e.target.value)}
          />
        )}
        {(err || hint) && (
          <div id={`${id}-msg`} className={err ? "field-error" : "field-hint"} role={err ? "alert" : undefined}>
            {err ?? hint}
          </div>
        )}
      </div>
    );
  };

  return (
    <form className="applicant-form" onSubmit={submit} noValidate aria-label="Applicant">
      <details className="json-load">
        <summary>Load an applicant from JSON</summary>
        <textarea aria-label="Applicant JSON" value={json} onChange={(e) => setJson(e.target.value)} rows={4} spellCheck={false} />
        <button type="button" className="btn-secondary" onClick={loadJson}>Load into form</button>
        {jsonMsg && <span className="field-hint" data-testid="json-msg"> {jsonMsg}</span>}
      </details>
      {server._form && <div className="field-error" role="alert">{server._form}</div>}
      <fieldset>
        <legend>Required ({required.length})</legend>
        <div className="field-grid">{required.map(field)}</div>
      </fieldset>
      <details className="optional-fields" open={submitted && optional.some(([n]) => local[n] || server[n]) ? true : undefined}>
        <summary>Credit bureau and optional fields ({optional.length})</summary>
        <div className="field-grid">{optional.map(field)}</div>
      </details>
      <div className="form-actions">
        <button type="submit" className="btn-primary" disabled={busy}>{busy ? "Scoring…" : submitLabel}</button>
        {submitted && Object.keys(local).length > 0 && (
          <span className="field-error" role="alert" data-testid="form-error-count">
            {Object.keys(local).length} field{Object.keys(local).length > 1 ? "s" : ""} need attention.
          </span>
        )}
        <button type="button" className="btn-link" onClick={() => { setValues(empty); setTouched({}); setSubmitted(false); }}>Clear</button>
      </div>
    </form>
  );
}

export { validateField };

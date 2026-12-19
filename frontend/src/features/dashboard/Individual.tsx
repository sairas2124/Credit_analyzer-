import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, ApiError, type Applicant, type FieldSpec, type Prediction, type WhatIfResult } from "../../api/client";
import { ChartCard } from "../../components/ChartCard";
import { ErrorBanner } from "../../components/ErrorBanner";
import { EmptyState, HypotheticalBadge, Skeleton } from "../../components/States";
import { fix, humanize, pct } from "../../format";
import { useSession } from "../../state/session";
import { ApplicantForm } from "../assess/ApplicantForm";
import { validateField } from "../assess/validation";
import { axisLabel, Page } from "./shared";

/** Waterfall of the API's SHAP contributions (log-odds). Bars are stacked for drawing only. */
export function Waterfall({ r, top = 12 }: { r: Prediction; top?: number }) {
  const data = useMemo(() => {
    const items = Object.entries(r.shap_log_odds ?? {}).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
    const head = items.slice(0, top);
    const rest = items.slice(top).reduce((s, [, v]) => s + v, 0);
    const rows = [...head, ...(items.length > top ? [[`${items.length - top} other inputs`, rest] as [string, number]] : [])];
    let run = r.shap_base_log_odds ?? 0;
    return rows.map(([f, v]) => {
      const start = run;
      run += v;
      return { feature: humanize(f), offset: Math.min(start, run), size: Math.abs(v), value: v };
    });
  }, [r, top]);
  return (
    <ResponsiveContainer width="100%" height={40 + data.length * 26}>
      <BarChart data={data} layout="vertical" margin={{ top: 8, right: 24, bottom: 24, left: 190 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false} />
        <XAxis type="number" domain={["auto", "auto"]} tickFormatter={(v) => fix(v, 1)} label={axisLabel("Model log-odds (base value plus contributions)")} />
        <YAxis type="category" dataKey="feature" width={180} tick={{ fontSize: 11 }} interval={0} />
        <Tooltip formatter={(_v, _k, p) => fix((p?.payload as { value: number }).value, 3)} />
        <ReferenceLine x={r.shap_base_log_odds ?? 0} stroke="#888" strokeDasharray="4 4" label={{ value: "base", fontSize: 11, position: "top" }} />
        <Bar dataKey="offset" stackId="w" fill="transparent" isAnimationActive={false} legendType="none" />
        <Bar dataKey="size" stackId="w" name="contribution" isAnimationActive={false}>
          {data.map((d, i) => <Cell key={i} fill={d.value > 0 ? "#D55E00" : "#0072B2"} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function WhatIf({ applicant, schema }: { applicant: Applicant; schema: Record<string, FieldSpec> }) {
  const fields = Object.keys(schema).filter((f) => f !== "application_month" && f !== "bureau_report_date");
  const [feature, setFeature] = useState(fields.includes("annual_inc") ? "annual_inc" : fields[0]);
  const [value, setValue] = useState("");
  const [res, setRes] = useState<WhatIfResult | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const spec = schema[feature];
  const local = validateField(spec, value);
  const run = async () => {
    if (local) return;
    setBusy(true); setErr(null);
    try {
      const v = value.trim() === "" ? null : spec.type === "number" || spec.type === "integer" || spec.type === "enum_int" ? Number(value) : value;
      setRes(await api.whatIf(applicant, feature, v));
    } catch (e) { setRes(null); setErr(e instanceof ApiError ? e : new ApiError(0, String(e))); } finally { setBusy(false); }
  };
  return (
    <div className="card what-if" data-testid="what-if">
      <h3>What if one input changed? <HypotheticalBadge /></h3>
      <div className="row">
        <label>Input <select value={feature} onChange={(e) => { setFeature(e.target.value); setValue(""); setRes(null); }}>{fields.map((f) => <option key={f} value={f}>{schema[f].label ?? f}</option>)}</select></label>
        <label>New value {spec.values ? (
          <select value={value} onChange={(e) => setValue(e.target.value)}><option value="">(not provided)</option>{spec.values.map((v) => <option key={String(v)}>{String(v)}</option>)}</select>
        ) : <input value={value} onChange={(e) => setValue(e.target.value)} aria-label="New value" />}</label>
        <button className="btn-primary" onClick={run} disabled={busy || !!local}>{busy ? "…" : "Re-score"}</button>
      </div>
      {value && local && <div className="field-error" role="alert">{local}</div>}
      <ErrorBanner error={err} />
      {res && (
        <div data-testid="what-if-result">
          <p>PD {pct(res.pd_before, 2)} → <strong>{pct(res.pd_after, 2)}</strong> ({res.pd_change >= 0 ? "+" : ""}{fix(100 * res.pd_change, 2)} points) · score {Math.round(res.score_before)} → {Math.round(res.score_after)} · decision {res.decision_before} → <strong>{res.decision_after}</strong> · band {res.band_before} → {res.band_after}</p>
          <p className="muted small">{res.warning}</p>
        </div>
      )}
    </div>
  );
}

export function Individual() {
  const { info } = useSession();
  const [r, setR] = useState<Prediction | null>(null);
  const [applicant, setApplicant] = useState<Applicant | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  if (!info) return <Skeleton />;
  const schema = info.feature_schema as Record<string, FieldSpec>;
  const submit = async (a: Applicant) => {
    setBusy(true); setErr(null);
    try { setR(await api.explain(a)); setApplicant(a); } catch (e) { setR(null); setErr(e instanceof ApiError ? e : new ApiError(0, String(e))); } finally { setBusy(false); }
  };
  return (
    <Page title="Individual prediction" intro="POST /predict/explain returns the official PD and decision plus the SHAP contributions behind them.">
      <div className="assess">
        <section className="assess-form"><ApplicantForm schema={schema} busy={busy} onSubmit={submit} serverErrors={err?.status === 422 ? err.fieldErrors : []} submitLabel="Explain" /></section>
        <section className="assess-result">
          <ErrorBanner error={err} />
          {!r ? <EmptyState title="Score an applicant to see the explanation." /> : (
            <>
              <p className="lead">PD <strong data-testid="pd" data-value={r.pd}>{pct(r.pd, 2)}</strong> · score {Math.round(r.score)} · band {r.band} · decision <strong>{r.decision}</strong></p>
              <ChartCard title="Contributions that raised the risk (orange) and lowered it (blue)" source="POST /predict/explain (TreeSHAP, log-odds)">
                <Waterfall r={r} />
              </ChartCard>
              {applicant && <WhatIf applicant={applicant} schema={schema} />}
            </>
          )}
        </section>
      </div>
    </Page>
  );
}

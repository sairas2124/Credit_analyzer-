import Papa from "papaparse";
import { useState } from "react";
import { api, ApiError, type Applicant, type BatchResult } from "../../api/client";
import { ErrorBanner } from "../../components/ErrorBanner";
import { EmptyState, Skeleton } from "../../components/States";
import { humanize, pct } from "../../format";
import { Page } from "./shared";

export function parseBatch(text: string, filename: string): Applicant[] {
  if (filename.toLowerCase().endsWith(".csv")) {
    const out = Papa.parse<Applicant>(text, { header: true, dynamicTyping: true, skipEmptyLines: true });
    return out.data.map((r) => Object.fromEntries(Object.entries(r).map(([k, v]) => [k, v === "" ? null : v])) as Applicant);
  }
  const j = JSON.parse(text);
  const arr = Array.isArray(j) ? j : [j];
  return arr.map((x) => (x && typeof x === "object" && "payload" in x ? x.payload : x));
}

export function Batch() {
  const [res, setRes] = useState<BatchResult | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const onFile = async (f: File | undefined) => {
    if (!f) return;
    setErr(null); setRes(null); setMsg(null);
    let rows: Applicant[];
    try { rows = parseBatch(await f.text(), f.name); } catch { setMsg("The file could not be read as JSON or CSV."); return; }
    setBusy(true);
    try { setRes(await api.batch(rows)); } catch (e) { setErr(e instanceof ApiError ? e : new ApiError(0, String(e))); } finally { setBusy(false); }
  };
  return (
    <Page title="Batch prediction" intro="Upload a JSON array of applicants, or a CSV with one column per input. The API scores each row and returns per-row errors. Files are read in the browser and sent only to the API; nothing is stored.">
      <input type="file" accept=".json,.csv" aria-label="Batch file" onChange={(e) => onFile(e.target.files?.[0])} />
      {msg && <div className="field-error" role="alert">{msg}</div>}
      <ErrorBanner error={err} />
      {busy ? <Skeleton /> : !res ? <EmptyState title="No batch scored yet." /> : (
        <>
          <p>{res.rows} rows · {res.results.length} scored · {res.errors.length} with errors · request {res.request_id.slice(0, 8)}</p>
          <table className="table small" data-testid="batch-table">
            <thead><tr><th>Row</th><th>PD</th><th>Score</th><th>Band</th><th>Decision</th><th>Referral reason</th></tr></thead>
            <tbody>
              {res.results.map((r: any) => (
                <tr key={r.row}><td>{r.row}</td><td>{pct(r.pd, 2)}</td><td>{Math.round(r.score)}</td><td>{r.band}</td><td>{r.decision}</td><td>{humanize(r.referral_reason)}</td></tr>
              ))}
            </tbody>
          </table>
          {res.errors.length > 0 && (
            <table className="table small">
              <thead><tr><th>Row</th><th>Errors</th></tr></thead>
              <tbody>{res.errors.map((e: any) => <tr key={e.row}><td>{e.row}</td><td>{(e.errors ?? []).map((x: any) => `${(x.loc ?? []).join(".")}: ${x.msg}`).join("; ")}</td></tr>)}</tbody>
            </table>
          )}
        </>
      )}
    </Page>
  );
}

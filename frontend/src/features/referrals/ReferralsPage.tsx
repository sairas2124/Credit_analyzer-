import { useState } from "react";
import { api, ApiError, type Referral, type ResolveRequest } from "../../api/client";
import { ErrorBanner } from "../../components/ErrorBanner";
import { KeyGate } from "../../components/KeyGate";
import { Badge, EmptyState, Skeleton } from "../../components/States";
import { humanize, pct } from "../../format";
import { useSession } from "../../state/session";
import { useLoad } from "../../state/useLoad";

const REVIEWER = /^[A-Za-z0-9_-]{3,40}$/;

export function ResolveForm({ referral, onDone }: { referral: Referral; onDone: (r: Referral) => void }) {
  const { apiKey } = useSession();
  const [finalDecision, setFinal] = useState<"" | "approve" | "decline">("");
  const [rationale, setRationale] = useState("");
  const [reviewer, setReviewer] = useState("");
  const [tried, setTried] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const correction = referral.status === "resolved";
  const errs: Record<string, string> = {};
  if (!finalDecision) errs.final = "Choose a final decision.";
  if (rationale.trim().length < 20) errs.rationale = `Write at least 20 characters (${rationale.trim().length} so far).`;
  if (!REVIEWER.test(reviewer)) errs.reviewer = "3-40 letters, digits, - or _. A pseudonymous ID, never a name.";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTried(true);
    if (Object.keys(errs).length) return;
    setBusy(true);
    setError(null);
    try {
      const body: ResolveRequest = { final_decision: finalDecision as "approve" | "decline", rationale: rationale.trim(), reviewer_id: reviewer, correction };
      onDone(await api.resolve(referral.request_id, body, apiKey));
    } catch (er) {
      setError(er instanceof ApiError ? er : new ApiError(0, String(er)));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="resolve-form card" onSubmit={submit} noValidate aria-label="Resolve referral">
      <h4>{correction ? "Append a correction" : "Resolve"}</h4>
      <p className="muted small">
        Score-only recommendation: <strong>{humanize(referral.score_only_recommendation)}</strong>. The API records an override
        when your final decision differs from it. Requires the committee or admin role.
      </p>
      <ErrorBanner error={error} />
      <fieldset className="radio-row">
        <legend>Final decision</legend>
        {(["approve", "decline"] as const).map((d) => (
          <label key={d}>
            <input type="radio" name="final" value={d} checked={finalDecision === d} onChange={() => setFinal(d)} /> {d}
          </label>
        ))}
        {tried && errs.final && <div className="field-error" role="alert">{errs.final}</div>}
      </fieldset>
      <div className="field">
        <label htmlFor="rationale">Rationale</label>
        <textarea id="rationale" rows={3} value={rationale} onChange={(e) => setRationale(e.target.value)} aria-invalid={tried && !!errs.rationale} />
        {tried && errs.rationale && <div className="field-error" role="alert">{errs.rationale}</div>}
      </div>
      <div className="field">
        <label htmlFor="reviewer">Reviewer ID</label>
        <input id="reviewer" value={reviewer} onChange={(e) => setReviewer(e.target.value)} autoComplete="off" aria-invalid={tried && !!errs.reviewer} />
        {tried && errs.reviewer && <div className="field-error" role="alert">{errs.reviewer}</div>}
      </div>
      <button className="btn-primary" type="submit" disabled={busy}>{busy ? "Sending…" : correction ? "Append correction" : "Resolve"}</button>
    </form>
  );
}

function Detail({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { apiKey } = useSession();
  const [tick, setTick] = useState(0);
  const d = useLoad(() => api.referral(id, apiKey), [id, apiKey, tick]);
  const [done, setDone] = useState<Referral | null>(null);
  if (d.loading) return <Skeleton lines={5} />;
  if (d.error) return <ErrorBanner error={d.error} />;
  const r = d.data!;
  return (
    <div className="referral-detail" data-testid="referral-detail">
      <h3>Referral <span className="mono">{r.request_id.slice(0, 12)}</span></h3>
      {done && (
        <div className="banner banner-ok" role="status" data-testid="resolve-ok">
          Recorded: final decision {done.final_decision}; override {done.overridden === "true" ? "yes" : "no"} (set by the API).
        </div>
      )}
      <dl className="kv">
        <dt>Reason</dt><dd>{humanize(r.referral_reason)}</dd>
        <dt>Queue</dt><dd>{humanize(r.committee_queue)}</dd>
        <dt>Due</dt><dd>{r.due_date}</dd>
        <dt>PD / band</dt><dd>{pct(r.pd, 2)} / {r.band}</dd>
        <dt>Main factors</dt><dd>{r.reason_features ? JSON.parse(r.reason_features).map(humanize).join(", ") : "—"}</dd>
        <dt>Status</dt><dd>{r.status}{r.final_decision ? `: ${r.final_decision} by ${r.reviewer_role} ${r.reviewer_id}` : ""}</dd>
      </dl>
      <h4>Decision log (append-only)</h4>
      <table className="table small">
        <thead><tr><th>#</th><th>Time (UTC)</th><th>Event</th><th>Final decision</th><th>Override</th><th>Reviewer</th></tr></thead>
        <tbody>
          {r.log_rows.map((x: any) => (
            <tr key={x.seq}><td>{x.seq}</td><td>{x.ts_utc}</td><td>{humanize(x.event)}</td><td>{x.final_decision ?? "—"}</td><td>{x.overridden ?? "—"}</td><td>{x.reviewer_id ?? "—"}</td></tr>
          ))}
        </tbody>
      </table>
      <ResolveForm referral={r} onDone={(x) => { setDone(x); setTick((t) => t + 1); onChanged(); }} />
    </div>
  );
}

export function ReferralsPage() {
  const { apiKey } = useSession();
  const [status, setStatus] = useState<"open" | "resolved" | "all">("open");
  const [sel, setSel] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const list = useLoad(() => api.referrals(apiKey), [apiKey, tick], !!apiKey);
  const rows = (list.data?.referrals ?? []).filter((r) => status === "all" || r.status === status);
  return (
    <KeyGate>
      <div className="referrals">
        <div className="referrals-list">
          <h2>Referral queue</h2>
          <div className="tabs" role="tablist">
            {(["open", "resolved", "all"] as const).map((s) => (
              <button key={s} role="tab" aria-selected={status === s} className={status === s ? "active" : ""} onClick={() => setStatus(s)}>{s}</button>
            ))}
          </div>
          <ErrorBanner error={list.error} />
          {list.loading ? <Skeleton lines={5} /> : rows.length === 0 && !list.error ? (
            <EmptyState title={`No ${status === "all" ? "" : status + " "}referrals.`}>Referrals appear when an assessment returns "refer".</EmptyState>
          ) : (
            <table className="table" data-testid="referral-table">
              <thead><tr><th>Request</th><th>Reason</th><th>Queue</th><th>Due</th><th>PD</th><th>Status</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.request_id} className={sel === r.request_id ? "selected" : ""} onClick={() => setSel(r.request_id)} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setSel(r.request_id)} data-request-id={r.request_id}>
                    <td className="mono">{r.request_id.slice(0, 8)}</td>
                    <td>{humanize(r.referral_reason)}</td>
                    <td>{humanize(r.committee_queue)}</td>
                    <td>{r.due_date}</td>
                    <td>{pct(r.pd, 2)}</td>
                    <td><Badge kind={r.status === "open" ? "warn" : "neutral"}>{r.status}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        <div className="referrals-detail">
          {sel ? <Detail key={sel} id={sel} onChanged={() => setTick((t) => t + 1)} /> : <EmptyState title="Select a referral to review it." />}
        </div>
      </div>
    </KeyGate>
  );
}

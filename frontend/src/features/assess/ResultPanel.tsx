/** Shows exactly what POST /predict returned. Formatting only: every official value (PD, score,
 * band, decision, affordability status, SICR flag, referral route) is displayed as received. */
import type { Prediction, Reason } from "../../api/client";
import { Badge, Stat } from "../../components/States";
import { fix, humanize, pct, usd } from "../../format";

const WARNING_LABELS: Record<string, string> = {
  tier_b_unavailable: "Tier B unavailable",
  out_of_training_range: "Outside the training population",
  missing_key_input: "Missing key input",
  imputed: "Imputed inputs",
  reason_direction_review: "Reason direction needs analyst review",
  stale_bureau: "Stale bureau report",
  bureau_staleness_not_assessed: "Bureau staleness not assessed",
  uncalibrated_stratum: "Uncalibrated stratum",
};

export function splitWarning(w: string): { code: string; text: string } {
  const i = w.indexOf(":");
  return i < 0 ? { code: w, text: "" } : { code: w.slice(0, i).trim(), text: w.slice(i + 1).trim() };
}

function Reasons({ title, items }: { title: string; items: Reason[] }) {
  return (
    <div>
      <h4>{title}</h4>
      {items.length === 0 ? (
        <p className="muted">None returned.</p>
      ) : (
        <ol className="reasons">
          {items.map((r) => (
            <li key={r.feature}>{r.text}</li>
          ))}
        </ol>
      )}
    </div>
  );
}

export function ResultPanel({ r }: { r: Prediction }) {
  const reg = r.regulatory as Record<string, any>;
  const el = r.expected_loss as Record<string, any> | null;
  const warnings = r.warnings.map(splitWarning);
  const flags = [
    ...warnings,
    ...(r.calibration_status !== "calibrated" ? [{ code: "uncalibrated_stratum", text: `calibration status: ${r.calibration_status}` }] : []),
    ...(r.data_staleness_warning
      ? [{ code: r.data_staleness_warning.startsWith("not_assessed") ? "bureau_staleness_not_assessed" : "stale_bureau", text: r.data_staleness_warning }]
      : []),
    ...(r.reliability === "review" ? [{ code: "out_of_training_range", text: "reliability: review (out-of-distribution flag)" }] : []),
  ];
  return (
    <section className="result" aria-label="Assessment result" data-testid="result-panel">
      <div className={`decision decision-${r.decision}`} data-testid="decision" data-value={r.decision}>
        <span className="decision-label">Recommendation</span>
        <span className="decision-value">{r.decision.toUpperCase()}</span>
        {r.decision === "refer" && <span className="decision-sub">to {humanize(r.committee_queue)}: {humanize(r.referral_reason)}</span>}
      </div>
      <div className="stats">
        <Stat label="Probability of default (12 months)" value={pct(r.pd, 2)} raw={r.pd} testId="pd" hint="calibrated" />
        <Stat label="Credit-risk score" value={Math.round(r.score)} raw={r.score} testId="score" hint="higher is lower risk" />
        <Stat label="Risk band" value={r.band} raw={r.band} testId="band" />
        <Stat
          label="Affordability"
          value={humanize(r.affordability_status)}
          raw={r.affordability_status}
          testId="affordability"
          hint={r.payment_to_income_pct === null || r.payment_to_income_pct === undefined ? "payment-to-income not assessable" : `payment-to-income ${fix(r.payment_to_income_pct, 1)}%`}
        />
      </div>

      {flags.length > 0 && (
        <div className="flags" data-testid="warnings">
          <h4>Warnings</h4>
          <ul>
            {flags.map((w, i) => (
              <li key={i} data-code={w.code}>
                <Badge kind="warn">{WARNING_LABELS[w.code] ?? humanize(w.code)}</Badge> {w.text}
              </li>
            ))}
          </ul>
        </div>
      )}

      {r.decision === "refer" && (
        <div className="card referral-box" data-testid="referral-details">
          <h4>Referral</h4>
          <dl className="kv">
            <dt>Main reason</dt><dd>{humanize(r.referral_reason)}</dd>
            <dt>All reasons</dt><dd>{r.referral_reasons_all.map(humanize).join(", ")}</dd>
            <dt>Queue</dt><dd>{humanize(r.committee_queue)}</dd>
            <dt>Due</dt><dd>{r.due_date ?? "—"}</dd>
            <dt>Request ID</dt><dd className="mono">{r.request_id}</dd>
          </dl>
        </div>
      )}

      <div className="two-col">
        <Reasons title="Factors that raised the risk" items={r.reasons_raise} />
        <Reasons title="Factors that lowered the risk" items={r.reasons_lower} />
      </div>
      <p className="applicant-sentence">{r.applicant_sentence}</p>

      <div className="two-col">
        <div className="card">
          <h4>Regulatory outputs: {reg.mode} <Badge kind="neutral">compliance claim: {reg.compliance_claim}</Badge></h4>
          <p className="muted small">{reg.status}</p>
          <dl className="kv">
            {reg.pd_12m && (<><dt>12-month PD (raw / floored)</dt><dd>{pct(reg.pd_12m.raw, 2)} / {pct(reg.pd_12m.floored, 2)} (floor {pct(reg.pd_12m.floor, 1)})</dd></>)}
            {reg.pd_lifetime_or_term_assumption && (<><dt>Lifetime / term PD</dt><dd>{pct(reg.pd_lifetime_or_term_assumption.value, 1)} <Badge kind="hypothetical">{reg.pd_lifetime_or_term_assumption.label}</Badge></dd></>)}
            {reg.lgd && (<><dt>LGD</dt><dd>{fix(reg.lgd.value, 3)} ({reg.lgd.flag})</dd></>)}
            {reg.ead && (<><dt>EAD</dt><dd>{usd(reg.ead.value)} ({reg.ead.basis})</dd></>)}
            <dt>SICR flag</dt><dd data-testid="sicr">{humanize(r.sicr_flag)}</dd>
            {reg.note && (<><dt>Note</dt><dd>{String(reg.note)}</dd></>)}
          </dl>
        </div>
        <div className="card">
          <h4>Expected loss and reliability</h4>
          <dl className="kv">
            {el && (<><dt>Expected loss</dt><dd>{usd(el.amount)}</dd><dt>Assumptions</dt><dd className="small">{el.assumptions}</dd></>)}
            <dt>Reliability</dt><dd>{humanize(r.reliability)}</dd>
            <dt>Calibration</dt><dd>{humanize(r.calibration_status)}</dd>
            <dt>PD interval</dt><dd>not published (coverage below nominal on test)</dd>
            <dt>Model</dt><dd>{r.model_version} · tier {r.feature_tier}</dd>
          </dl>
        </div>
      </div>
      <p className="disclaimer">{r.disclaimer}</p>
    </section>
  );
}

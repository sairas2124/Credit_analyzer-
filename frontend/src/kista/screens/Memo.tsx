/** Printable credit memo (browser print). Same API data as the analysis screen. */
import { useParams } from "react-router-dom";
import { useLang } from "../i18n";
import { Dates, ExampleBadge, Loaded, Money, Status, Unverified, pct, useK } from "../ui";

export function Memo() {
  const { id } = useParams();
  const { t, pick } = useLang();
  const a = useK<any>(`/applications/${id}/analysis`);
  const app = useK<any>(`/applications/${id}`);
  return (
    <Loaded q={a}>{(r) => (
      <Loaded q={app}>{(ap) => (
        <article className="k-memo" aria-label="credit memo">
          <div className="k-row k-noprint" style={{ justifyContent: "flex-end" }}><button className="k-btn" onClick={() => window.print()}>{t("print")}</button></div>
          <h1>{t("memo")} — #{id} <ExampleBadge show={ap.is_example} /></h1>
          <p className="k-small">Prepared {new Date().toISOString().slice(0, 10)} AD · Application <Dates ad={r.application_date.ad} bs={r.application_date.bs} /> · Rules {r.rule_version} <Unverified /></p>
          <h3>{t("borrower")}</h3>
          <p>{ap.borrower.full_name} · {ap.borrower.occupation ?? "—"} · {ap.borrower.sector ?? "—"} · DOB {ap.borrower.date_of_birth ?? "—"}</p>
          <h3>Loan requested</h3>
          <p>{t(ap.product)}: <Money value={ap.amount} /> at {ap.annual_rate_pct}% for {ap.term_months} months · {t("emi")} <Money value={r.metrics.emi} words={false} /></p>
          <h3>{t("outcome")}: <Status value={r.outcome} /> {r.in_force && <>· in force: <Status value={r.in_force.outcome} /></>}</h3>
          <table className="k-table"><tbody>
            <tr><td>{t("ltv")}</td><td>{pct(r.metrics.ltv)} (limit {pct(r.metrics.ltv_limit, 0)})</td></tr>
            <tr><td>{t("dti")}</td><td>{pct(r.metrics.dti)} (limit {pct(r.metrics.dti_limit, 0)})</td></tr>
            <tr><td>{t("counted_income")}</td><td><Money value={r.metrics.eligible_income} /> a month</td></tr>
            <tr><td>{t("max_safe")}</td><td><Money value={r.offers.max_safe.max_amount} /> ({r.offers.max_safe.binding ?? "—"})</td></tr>
            <tr><td>{t("realisable")}</td><td><Money value={r.collateral.total_realisable} /> ({pct(r.collateral.coverage, 0)} of loan)</td></tr>
            <tr><td>Stress (combined)</td><td>DTI {pct(r.stress.scenarios.find((s: any) => s.scenario === "combined")?.dti)}, LTV {pct(r.stress.scenarios.find((s: any) => s.scenario === "combined")?.ltv)}</td></tr>
          </tbody></table>
          <h3>{t("reasons")}</h3>
          <ul>{r.reasons.filter((x: any) => x.status !== "pass").map((x: any, i: number) => <li key={i}><Status value={x.status} /> {pick(x)}</li>)}</ul>
          <details open><summary>Checks passed</summary><ul className="k-small">{r.reasons.filter((x: any) => x.status === "pass").map((x: any, i: number) => <li key={i}>{pick(x)}</li>)}</ul></details>
          {r.missing.length > 0 && <><h3>{t("missing")}</h3><ul>{r.missing.map((m: any, i: number) => <li key={i}>{pick(m)}</li>)}</ul></>}
          {r.conflicts.length > 0 && <><h3>{t("conflicts")}</h3><ul>{r.conflicts.map((m: any, i: number) => <li key={i}>{pick(m)}</li>)}</ul></>}
          {r.flags.length > 0 && <><h3>{t("flags")}</h3><ul>{r.flags.map((m: any, i: number) => <li key={i}>{pick(m)}</li>)}</ul></>}
          <h3>{t("alternatives")}</h3>
          <ul>{r.offers.alternatives.map((o: any, i: number) => <li key={i}>{pick(o)}</li>)}</ul>
          <h3>{t("documents")}</h3>
          <ol>{r.documents.map((d: any, i: number) => <li key={i}>{pick({ en: d.doc, ne: d.doc_ne })}</li>)}</ol>
          <h3>Decision log</h3>
          <ul className="k-small">{ap.decisions.map((d: any) => <li key={d.seq}>#{d.seq} {d.ts.slice(0, 10)} {d.event} {d.outcome ?? d.later_outcome ?? ""} — {d.actor_name ?? d.actor}{d.rationale ? `: ${d.rationale}` : ""}</li>)}</ul>
          <h3>{t("rules_applied")}</h3>
          <ul className="k-small">{r.rules_applied.map((x: any) => <li key={x.rule}>{x.label} — {x.kind === "nrb" ? "NRB (from brief)" : "bank policy"}, {x.verified ? "verified" : "unverified"}</li>)}</ul>
          <div className="k-sign"><div>Prepared by (credit officer)</div><div>Approved by (manager / committee)</div></div>
          <p className="k-small k-muted" style={{ marginTop: "1.5rem" }}>{r.disclaimer}</p>
        </article>
      )}</Loaded>
    )}</Loaded>
  );
}

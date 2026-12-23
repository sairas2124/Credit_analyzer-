/** Analysis result. Everything shown is computed by the API; this screen lays it out and sends the
 * manager's actions (record decision, CIB entry, statement, override, disbursement). */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { kapi } from "../api";
import { useLang } from "../i18n";
import { Card, Dates, ErrorBox, ExampleBadge, Field, Loaded, Money, Status, Unverified, pct, useK } from "../ui";

export function Analysis() {
  const { id } = useParams();
  const { t, pick } = useLang();
  const a = useK<any>(`/applications/${id}/analysis`);
  const app = useK<any>(`/applications/${id}`);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const reload = () => { a.reload(); app.reload(); };
  const record = async () => {
    setErr(null);
    try { const r = await kapi<any>(`/applications/${id}/assess`, { method: "POST" }); setMsg(`${t("recorded")}: ${t(r.outcome)} (#${r.seq})`); reload(); } catch (x) { setErr(x); }
  };
  return (
    <Loaded q={a}>{(r) => (
      <>
        <div className="k-row" style={{ justifyContent: "space-between" }}>
          <h1>{t("analysis")} #{id} {app.data && <>· {app.data.borrower.full_name} <ExampleBadge show={app.data.is_example} /></>}</h1>
          <Link className="k-btn secondary k-noprint" to={`/k/applications/${id}/memo`}>{t("memo")}</Link>
        </div>
        <Card>
          <div className="k-row">
            <span className="k-muted">{t("outcome")}:</span> <Status value={r.outcome} big />
            <span className="k-small k-muted">rules {r.rule_version} (effective {r.effective_from}) · <Dates ad={r.application_date.ad} bs={r.application_date.bs} /></span>
          </div>
          {r.in_force && <p className="k-small">In force: <Status value={r.in_force.outcome} /> ({r.in_force.event}, #{r.in_force.seq}{r.in_force.rationale ? `: ${r.in_force.rationale}` : ""})</p>}
          <div className="k-stats" style={{ marginTop: ".6rem" }}>
            <div className="k-stat"><span className="k-muted">{t("emi")}</span><b><Money value={r.metrics.emi} /></b></div>
            <div className="k-stat"><span className="k-muted">{t("ltv")}</span><b>{pct(r.metrics.ltv)}</b><span className="k-small k-muted">limit {pct(r.metrics.ltv_limit, 0)}</span></div>
            <div className="k-stat"><span className="k-muted">{t("dti")}</span><b>{pct(r.metrics.dti)}</b><span className="k-small k-muted">limit {pct(r.metrics.dti_limit, 0)}</span></div>
            <div className="k-stat"><span className="k-muted">{t("counted_income")}</span><b><Money value={r.metrics.eligible_income} /></b>
              {r.metrics.excluded_rental > 0 && <span className="k-small k-muted">rental not counted: <Money value={r.metrics.excluded_rental} /></span>}</div>
          </div>
          <div className="k-row k-noprint" style={{ marginTop: ".8rem" }}>
            <button className="k-btn" onClick={record}>{t("record_decision")}</button>
            {msg && <span role="status">✔ {msg}</span>}
          </div>
          <ErrorBox error={err} />
        </Card>

        <Card title={t("reasons")}>
          {r.reasons.map((x: any, i: number) => (
            <div key={i} className="k-reason" data-testid="reason"><Status value={x.status} /><span>{pick(x)}</span></div>
          ))}
        </Card>
        {(r.missing.length > 0 || r.conflicts.length > 0) && (
          <div className="k-grid two">
            <Card title={t("missing")}>{r.missing.length ? <ul>{r.missing.map((m: any, i: number) => <li key={i}>{pick(m)}</li>)}</ul> : <p className="k-muted">{t("nothing")}</p>}</Card>
            <Card title={t("conflicts")}>{r.conflicts.length ? <ul>{r.conflicts.map((m: any, i: number) => <li key={i}>{pick(m)}</li>)}</ul> : <p className="k-muted">{t("nothing")}</p>}</Card>
          </div>
        )}
        {r.flags.length > 0 && <Card title={t("flags")}>{r.flags.map((f: any, i: number) => <div key={i} className="k-alert warn">⚠ {pick(f)}</div>)}</Card>}

        <div className="k-grid two k-noprint">
          <CibForm id={id!} onDone={reload} />
          <StatementForm id={id!} onDone={reload} />
        </div>

        <h2 style={{ marginTop: "1rem" }}>{t("manager_tools")}</h2>
        <div className="k-grid two">
          <Card title={t("max_safe")}>
            <p><b><Money value={r.offers.max_safe.max_amount} /></b> <span className="k-muted">limited by {r.offers.max_safe.binding ?? "—"}; EMI <Money value={r.offers.max_safe.emi} words={false} /></span></p>
            <h3>{t("alternatives")}</h3>
            {r.offers.alternatives.length ? <ul>{r.offers.alternatives.map((o: any, i: number) => <li key={i}>{pick(o)}</li>)}</ul> : <p className="k-muted">{t("nothing")}</p>}
          </Card>
          <Card title={t("trap")}><p>{pick(r.trap)}</p></Card>
          <Card title={t("stress")}>
            <div className="k-scroll"><table className="k-table"><thead><tr><th>Scenario</th><th className="num">EMI</th><th className="num">{t("dti")}</th><th className="num">{t("ltv")}</th></tr></thead>
              <tbody>{r.stress.scenarios.map((s: any) => (
                <tr key={s.scenario}><td>{s.scenario.replace(/_/g, " ")}</td><td className="num"><Money value={s.emi} words={false} /></td>
                  <td className="num">{pct(s.dti)} {s.dti_ok === null ? "" : <Status value={s.dti_ok ? "pass" : "decline"} />}</td>
                  <td className="num">{pct(s.ltv)} {s.ltv_ok === null ? "" : <Status value={s.ltv_ok ? "pass" : "decline"} />}</td></tr>))}</tbody></table></div>
            <p className="k-small k-muted">{r.stress.rule.label} · bank policy <Unverified /></p>
          </Card>
          <Card title={t("realisable")}>
            <p><b><Money value={r.collateral.total_realisable} /></b> {r.collateral.coverage !== null && <span className="k-muted">= {pct(r.collateral.coverage, 0)} of the loan</span>}</p>
            <ul className="k-small">{r.collateral.items.map((c: any, i: number) => <li key={i}>{c.kind}: <Money value={c.market_value} words={false} /> − {pct(c.haircut, 0)} haircut, {c.auction_months} months to auction, {pct(c.auction_cost, 0)} cost → <Money value={c.realisable} words={false} /></li>)}</ul>
          </Card>
          <Card title={t("documents")}>
            <ol>{r.documents.map((d: any, i: number) => <li key={i}><b>{pick({ en: d.doc, ne: d.doc_ne })}</b> <span className="k-small k-muted">— {pick({ en: d.why, ne: d.why_ne })}</span></li>)}</ol>
          </Card>
          {r.business && <Card title={t("business_analysis")}>
            <ul>
              <li>DSCR: <b>{r.business.dscr?.toFixed(2) ?? "—"}</b></li>
              <li>Current ratio: {r.business.current_ratio?.toFixed(2) ?? "—"}</li>
              <li>Debt / equity (incl. this loan): {r.business.debt_to_equity?.toFixed(2) ?? "—"}</li>
              <li>Net margin: {pct(r.business.net_margin)}</li>
              <li>Monthly cash flow after debt: <Money value={r.business.monthly_cash_flow_after_debt} /></li>
              {r.working_capital && <li>Working capital: 20% of sales = <Money value={r.working_capital.by_sales} />, method cap <Money value={r.working_capital.cap} /></li>}
            </ul>
          </Card>}
        </div>
        <WhatIf id={id!} r={r} />
        <Card title={t("schedule")}>
          <p className="k-small k-muted">{r.schedule_preview.n_instalments} instalments, total interest <Money value={r.schedule_preview.total_interest} />. First 12 shown.</p>
          <div className="k-scroll"><table className="k-table"><thead><tr><th>#</th><th>{t("due_date")}</th><th className="num">{t("instalment")}</th><th className="num">{t("principal")}</th><th className="num">{t("interest")}</th><th className="num">{t("balance")}</th></tr></thead>
            <tbody>{r.schedule_preview.rows.map((x: any) => <tr key={x.no}><td>{x.no}</td><td>{x.due_date}</td><td className="num"><Money value={x.instalment} words={false} /></td>
              <td className="num"><Money value={x.principal} words={false} /></td><td className="num"><Money value={x.interest} words={false} /></td><td className="num"><Money value={x.closing} words={false} /></td></tr>)}</tbody></table></div>
        </Card>
        <Card title={t("rules_applied")}>
          <div className="k-scroll"><table className="k-table"><thead><tr><th>{t("rule_path")}</th><th>Value</th><th>Source</th><th></th></tr></thead>
            <tbody>{r.rules_applied.map((x: any) => <tr key={x.rule}><td>{x.label}<div className="k-small k-muted">{x.rule} · {x.kind === "nrb" ? "NRB" : "bank policy"}</div></td>
              <td>{x.value === null ? <Status value="not_set" /> : String(typeof x.value === "object" ? "table" : x.value)}</td>
              <td className="k-small">{x.source} ({x.source_date})</td><td>{!x.verified && <Unverified />}</td></tr>)}</tbody></table></div>
        </Card>
        {app.data && <Actions app={app.data} onDone={reload} />}
        <p className="k-small k-muted">{r.disclaimer}</p>
      </>
    )}</Loaded>
  );
}

function CibForm({ id, onDone }: { id: string; onDone: () => void }) {
  const { t } = useLang();
  const [f, setF] = useState({ checked_on: new Date().toISOString().slice(0, 10), report_ref: "", cib_status: "clear", blacklist_status: "not_listed", notes: "" });
  const [err, setErr] = useState<unknown>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try { await kapi(`/applications/${id}/cib`, { body: Object.fromEntries(Object.entries(f).filter(([, v]) => v !== "")) }); onDone(); } catch (x) { setErr(x); }
  };
  return (
    <Card title={t("cib_entry")}>
      <form onSubmit={submit} aria-label="cib">
        <Field label={t("checked_on")}><input type="date" value={f.checked_on} onChange={(e) => setF({ ...f, checked_on: e.target.value })} required /></Field>
        <Field label={t("report_ref")}><input value={f.report_ref} onChange={(e) => setF({ ...f, report_ref: e.target.value })} /></Field>
        <Field label={t("cib_status")}><select value={f.cib_status} onChange={(e) => setF({ ...f, cib_status: e.target.value })}>{["clear", "adverse", "not_found", "not_checked"].map((k) => <option key={k} value={k}>{t(k)}</option>)}</select></Field>
        <Field label={t("blacklist_status")}><select value={f.blacklist_status} onChange={(e) => setF({ ...f, blacklist_status: e.target.value })}>{["not_listed", "listed", "not_checked"].map((k) => <option key={k} value={k}>{t(k)}</option>)}</select></Field>
        <ErrorBox error={err} /><button className="k-btn">{t("save")}</button>
      </form>
    </Card>
  );
}

function StatementForm({ id, onDone }: { id: string; onDone: () => void }) {
  const { t } = useLang();
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const onFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setErr(null);
    try { setRes(await kapi(`/applications/${id}/statement`, { body: { csv_text: await file.text() } })); onDone(); } catch (x) { setErr(x); }
  };
  return (
    <Card title={t("statement")}>
      <p className="k-small k-muted">Columns: date (AD), description, debit, credit, balance. Only a monthly summary is kept.</p>
      <input type="file" accept=".csv,text/csv" onChange={onFile} aria-label="statement file" />
      <ErrorBox error={err} />
      {res && <ul className="k-small">
        <li>{res.n_months} months ({res.from} – {res.to}); average credits <Money value={res.avg_monthly_credits} /> a month vs income given <Money value={res.declared_monthly_income} /> {res.income_gap !== null && `(gap ${pct(res.income_gap, 0)})`}</li>
        <li>Remittance credits: <Money value={res.avg_monthly_remittance} /> a month</li>
        <li>Possible hidden debt: {res.possible_hidden_debt.length ? res.possible_hidden_debt.map((g: any) => `Rs ${Math.round(g.amount)} × ${g.count}`).join(", ") : "none found"}</li>
        <li>Returned items: {res.returned_items}</li>
      </ul>}
    </Card>
  );
}

function WhatIf({ id, r }: { id: string; r: any }) {
  const { t, pick } = useLang();
  const [f, setF] = useState({ amount: String(r.metrics.amount), term_months: String(r.metrics.term_months), annual_rate_pct: String(r.metrics.annual_rate_pct) });
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const run = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try { setRes(await kapi(`/applications/${id}/what-if`, { body: { changes: { amount: Number(f.amount), term_months: Number(f.term_months), annual_rate_pct: Number(f.annual_rate_pct) } } })); } catch (x) { setErr(x); }
  };
  return (
    <Card title={t("what_if")}>
      <form onSubmit={run} className="k-fields" aria-label="what-if">
        <Field label={t("amount")}><input inputMode="decimal" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
        <Field label={t("term")}><input inputMode="numeric" value={f.term_months} onChange={(e) => setF({ ...f, term_months: e.target.value })} /></Field>
        <Field label={t("rate")}><input inputMode="decimal" value={f.annual_rate_pct} onChange={(e) => setF({ ...f, annual_rate_pct: e.target.value })} /></Field>
        <div><button className="k-btn">{t("run")}</button></div>
      </form>
      <ErrorBox error={err} />
      {res && <div>
        <p><Status value={res.outcome_before} /> → <Status value={res.outcome_after} /> · EMI <Money value={res.metrics_after.emi} words={false} />, DTI {pct(res.metrics_after.dti)}, LTV {pct(res.metrics_after.ltv)}</p>
        <ul className="k-small">{res.reasons_changed.map((x: any, i: number) => <li key={i}><Status value={x.status} /> {pick(x)}</li>)}</ul>
      </div>}
    </Card>
  );
}

function Actions({ app, onDone }: { app: any; onDone: () => void }) {
  const { t } = useLang();
  const decisions = app.decisions.filter((d: any) => ["decision", "referral_resolved", "override"].includes(d.event));
  const last = decisions[decisions.length - 1];
  const overrides = app.decisions.filter((d: any) => d.event === "override");
  const [o, setO] = useState({ outcome: "refer", reason: "" });
  const [later, setLater] = useState({ later_outcome: "performing", note: "" });
  const [disb, setDisb] = useState({ disbursed_on: new Date().toISOString().slice(0, 10), first_due_date: "" });
  const [err, setErr] = useState<unknown>(null);
  const call = (path: string, body: unknown) => async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try { await kapi(path, { body }); onDone(); } catch (x) { setErr(x); }
  };
  return (
    <Card title="Decision log">
      <div className="k-scroll"><table className="k-table"><thead><tr><th>#</th><th>Event</th><th>{t("outcome")}</th><th>By / reason</th></tr></thead>
        <tbody>{app.decisions.map((d: any) => <tr key={d.seq}><td>{d.seq}</td><td>{d.event}</td><td><Status value={d.outcome ?? d.later_outcome} /></td><td className="k-small">{d.actor}{d.rationale ? `: ${d.rationale}` : ""}</td></tr>)}</tbody></table></div>
      <ErrorBox error={err} />
      <div className="k-grid two k-noprint">
        {last && last.event !== "referral_opened" && (
          <form onSubmit={call(`/decisions/${last.seq}/override`, o)} className="k-sub" aria-label="override">
            <h3>{t("override")} #{last.seq}</h3>
            <Field label={t("outcome")}><select value={o.outcome} onChange={(e) => setO({ ...o, outcome: e.target.value })}>{["approve", "refer", "decline"].map((k) => <option key={k} value={k}>{t(k)}</option>)}</select></Field>
            <Field label={t("override_reason")}><textarea value={o.reason} onChange={(e) => setO({ ...o, reason: e.target.value })} minLength={10} required /></Field>
            <button className="k-btn danger">{t("override")}</button>
          </form>
        )}
        {overrides.length > 0 && (
          <form onSubmit={call(`/overrides/${overrides[overrides.length - 1].seq}/outcome`, later)} className="k-sub" aria-label="later outcome">
            <h3>{t("later_outcome")}</h3>
            <Field label={t("later_outcome")}><select value={later.later_outcome} onChange={(e) => setLater({ ...later, later_outcome: e.target.value })}>
              {["performing", "overdue", "restructured", "closed_repaid", "written_off"].map((k) => <option key={k} value={k}>{k.replace(/_/g, " ")}</option>)}</select></Field>
            <Field label="Note"><input value={later.note} onChange={(e) => setLater({ ...later, note: e.target.value })} /></Field>
            <button className="k-btn secondary">{t("save")}</button>
          </form>
        )}
        {!app.loan_id ? (
          <form onSubmit={call(`/applications/${app.id}/disburse`, disb)} className="k-sub" aria-label="disburse">
            <h3>{t("disburse")}</h3>
            <p className="k-small k-muted">Only when the outcome in force is approve. No money moves in the app.</p>
            <Field label={t("disbursed_on")}><input type="date" value={disb.disbursed_on} onChange={(e) => setDisb({ ...disb, disbursed_on: e.target.value })} required /></Field>
            <Field label={t("first_due")}><input type="date" value={disb.first_due_date} onChange={(e) => setDisb({ ...disb, first_due_date: e.target.value })} required /></Field>
            <button className="k-btn secondary">{t("disburse")}</button>
          </form>
        ) : <p><Link to={`/k/loans/${app.loan_id}`}>{t("loans")} #{app.loan_id} →</Link></p>}
      </div>
    </Card>
  );
}

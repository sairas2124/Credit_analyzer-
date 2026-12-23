/** Loan page: balance, schedule with principal/interest, payment confirmation (borrower) and
 * verification, rate changes and loan-use entries (manager). No money moves in the app. */
import { useState } from "react";
import { useParams } from "react-router-dom";
import { kapi } from "../api";
import { useMe } from "../KistaApp";
import { useLang } from "../i18n";
import { Card, Dates, ErrorBox, ExampleBadge, Field, Loaded, Money, Status, pct, useK } from "../ui";
import { Prepay } from "./BorrowerHome";

export function LoanSchedule() {
  const { id } = useParams();
  const { me } = useMe();
  const { t, pick } = useLang();
  const q = useK<any>(`/loans/${id}`);
  const manager = me?.role === "manager";
  const [all, setAll] = useState(false);
  return (
    <Loaded q={q}>{(s) => (
      <>
        <h1>{t(s.loan.product)} #{id} <ExampleBadge show={s.loan.is_example} /></h1>
        {s.alerts.map((a: any, i: number) => (
          <div key={i} className={`k-alert ${a.kind === "red" ? "" : a.kind === "warning" ? "warn" : "info"}`} role={a.kind === "red" ? "alert" : "status"}>
            <Status value={a.kind} /> {pick(a)}
          </div>
        ))}
        <Card>
          <div className="k-stats">
            <div className="k-stat"><span className="k-muted">{t("balance")}</span><b><Money value={s.outstanding} /></b></div>
            <div className="k-stat"><span className="k-muted">{t("principal")} paid</span><b><Money value={s.principal_paid} /></b></div>
            <div className="k-stat"><span className="k-muted">{t("interest")} paid</span><b><Money value={s.interest_paid} /></b></div>
            <div className="k-stat"><span className="k-muted">{t("overdue")}</span><b><Money value={s.overdue_amount} words={false} /></b><span className="k-small">{s.overdue_days} days · {s.classification.class} ({pct(s.classification.rate, 0)} provision)</span></div>
            <div className="k-stat"><span className="k-muted">Today</span><span><Dates ad={s.as_of.ad} bs={s.as_of.bs} /></span></div>
          </div>
          <p className="k-small k-muted">{t("principal")} <Money value={s.loan.principal} /> at {s.loan.annual_rate_pct}% for {s.loan.term_months} months; disbursed {s.loan.disbursed_on}.
            {s.schedule.extra_months ? ` Now runs ${s.schedule.extra_months} months longer than agreed.` : ""}{s.schedule.negative_amortization ? " The balance is not falling." : ""}</p>
        </Card>
        {!manager && <PayForm loanId={Number(id)} next={s.next_due} onDone={q.reload} />}
        {!manager && <Card><Prepay loanId={Number(id)} /></Card>}
        {manager && s.pending_confirmations.length > 0 && <Verify loanId={Number(id)} pending={s.pending_confirmations} onDone={q.reload} />}
        <Card title={t("schedule")}>
          <div className="k-scroll"><table className="k-table">
            <thead><tr><th>#</th><th>{t("due_date")}</th><th className="num">{t("instalment")}</th><th className="num">{t("principal")}</th><th className="num">{t("interest")}</th><th className="num">{t("balance")}</th><th>{t("state")}</th></tr></thead>
            <tbody>{(all ? s.schedule.rows : window12(s.schedule.rows)).map((r: any) => (
              <tr key={r.no}><td>{r.no}</td><td><Dates ad={r.due_date} bs={r.due_bs} /></td><td className="num"><Money value={r.instalment} words={false} /></td>
                <td className="num"><Money value={r.principal} words={false} /></td><td className="num"><Money value={r.interest} words={false} /></td>
                <td className="num"><Money value={r.closing} words={false} /></td><td><Status value={r.state} /></td></tr>))}</tbody>
          </table></div>
          {s.schedule.rows.length > 12 && <button className="k-btn secondary k-more" onClick={() => setAll(!all)}>{all ? t("show_less") : `${t("show_all")} (${s.schedule.rows.length})`}</button>}
        </Card>
        {manager && <ManagerLoanTools loanId={Number(id)} onDone={q.reload} />}
      </>
    )}</Loaded>
  );
}

/** Twelve rows around today: the last two settled and the next ones (layout only). */
function window12(rows: any[]) {
  const i = rows.findIndex((r) => r.state !== "paid");
  const start = Math.max(0, (i < 0 ? rows.length : i) - 2);
  return rows.slice(start, start + 12);
}

function PayForm({ loanId, next, onDone }: { loanId: number; next: any; onDone: () => void }) {
  const { t } = useLang();
  const [f, setF] = useState({ instalment_no: String(next?.no ?? 1), amount: String(next?.instalment ?? ""), paid_on: new Date().toISOString().slice(0, 10), reference: "" });
  const [ok, setOk] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setOk(false);
    try {
      await kapi(`/loans/${loanId}/payments`, { body: { instalment_no: Number(f.instalment_no), amount: Number(f.amount), paid_on: f.paid_on, reference: f.reference || undefined } });
      setOk(true); onDone();
    } catch (x) { setErr(x); }
  };
  return (
    <Card title={t("confirm_payment")}>
      <p className="k-small k-muted">{t("no_money")}</p>
      <form onSubmit={submit} className="k-fields" aria-label="confirm payment">
        <Field label={`${t("instalment")} #`}><input inputMode="numeric" value={f.instalment_no} onChange={(e) => setF({ ...f, instalment_no: e.target.value })} /></Field>
        <Field label={t("amount_paid")}><input inputMode="decimal" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
        <Field label={t("paid_on")}><input type="date" value={f.paid_on} onChange={(e) => setF({ ...f, paid_on: e.target.value })} /></Field>
        <Field label={t("reference")}><input value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value })} /></Field>
        <div><button className="k-btn">{t("confirm_payment")}</button></div>
      </form>
      {ok && <p role="status"><Status value="pending" /> Sent: the bank will check it.</p>}
      <ErrorBox error={err} />
    </Card>
  );
}

function Verify({ loanId, pending, onDone }: { loanId: number; pending: any[]; onDone: () => void }) {
  const { t } = useLang();
  const [err, setErr] = useState<unknown>(null);
  const act = (p: any, result: "verified" | "rejected") => async () => {
    setErr(null);
    try { await kapi(`/loans/${loanId}/payments/${p.instalment_no}/verify`, { body: { result, amount: p.amount, paid_on: p.paid_on, reference: p.reference ?? undefined } }); onDone(); } catch (x) { setErr(x); }
  };
  return (
    <Card title={`${t("pending")} (${pending.length})`}>
      {pending.map((p) => (
        <div key={p.instalment_no} className="k-row k-sub">
          <span>#{p.instalment_no}: <Money value={p.amount} words={false} /> on {p.paid_on} {p.reference && `(${p.reference})`}</span>
          <button className="k-btn" onClick={act(p, "verified")}>{t("verify")}</button>
          <button className="k-btn danger" onClick={act(p, "rejected")}>{t("reject")}</button>
        </div>
      ))}
      <ErrorBox error={err} />
    </Card>
  );
}

function ManagerLoanTools({ loanId, onDone }: { loanId: number; onDone: () => void }) {
  const { t, pick } = useLang();
  const use = useK<any>(`/loans/${loanId}/use`);
  const [rc, setRc] = useState({ effective_date: new Date().toISOString().slice(0, 10), new_rate_pct: "", new_instalment: "" });
  const [u, setU] = useState({ declared_purpose: "", amount: "", evidence: "", verified: false });
  const [flags, setFlags] = useState<any[] | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const addRc = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try { const r = await kapi<any>(`/loans/${loanId}/rate-changes`, { body: { ...rc, new_rate_pct: Number(rc.new_rate_pct), new_instalment: Number(rc.new_instalment) } }); setFlags(r.rate_rise_flags); onDone(); } catch (x) { setErr(x); }
  };
  const addUse = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try { await kapi(`/loans/${loanId}/use`, { body: { ...u, amount: Number(u.amount), evidence: u.evidence || undefined } }); use.reload(); } catch (x) { setErr(x); }
  };
  return (
    <div className="k-grid two">
      <Card title={t("rate_changes")}>
        <form onSubmit={addRc} aria-label="rate change">
          <Field label="Effective date (AD)"><input type="date" value={rc.effective_date} onChange={(e) => setRc({ ...rc, effective_date: e.target.value })} required /></Field>
          <Field label={t("rate")}><input inputMode="decimal" value={rc.new_rate_pct} onChange={(e) => setRc({ ...rc, new_rate_pct: e.target.value })} required /></Field>
          <Field label={`${t("instalment")} set by the bank`}><input inputMode="decimal" value={rc.new_instalment} onChange={(e) => setRc({ ...rc, new_instalment: e.target.value })} required /></Field>
          <button className="k-btn secondary">{t("save")}</button>
        </form>
        {flags && (flags.length ? flags.map((f, i) => <div key={i} className="k-alert warn">⚠ {pick(f)}</div>) : <p><Status value="pass" /> Instalment changed with the rate.</p>)}
      </Card>
      <Card title={t("loan_use")}>
        <Loaded q={use}>{(d) => <>
          <p>Verified use: <Money value={d.verified_use} /> of <Money value={d.principal} /> ({pct(d.verified_share, 0)})</p>
          <ul className="k-small">{d.entries.map((x: any, i: number) => <li key={i}><Status value={x.verified ? "pass" : "pending"} /> {x.declared_purpose}: <Money value={x.amount} words={false} /> {x.evidence && `(${x.evidence})`}</li>)}</ul>
        </>}</Loaded>
        <form onSubmit={addUse} aria-label="loan use">
          <Field label="Purpose"><input value={u.declared_purpose} onChange={(e) => setU({ ...u, declared_purpose: e.target.value })} required /></Field>
          <Field label={t("amount")}><input inputMode="decimal" value={u.amount} onChange={(e) => setU({ ...u, amount: e.target.value })} required /></Field>
          <Field label="Evidence"><input value={u.evidence} onChange={(e) => setU({ ...u, evidence: e.target.value })} /></Field>
          <label><input type="checkbox" checked={u.verified} onChange={(e) => setU({ ...u, verified: e.target.checked })} /> {t("verified")}</label>
          <div><button className="k-btn secondary">{t("save")}</button></div>
        </form>
      </Card>
      <ErrorBox error={err} />
    </div>
  );
}

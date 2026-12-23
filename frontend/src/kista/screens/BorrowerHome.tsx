import { useState } from "react";
import { Link } from "react-router-dom";
import { kapi } from "../api";
import { useLang } from "../i18n";
import { Card, Dates, ErrorBox, ExampleBadge, Field, Loaded, Money, Status, useK } from "../ui";

export function BorrowerHome() {
  const { t, pick } = useLang();
  const loans = useK<any[]>("/loans");
  const alerts = useK<any[]>("/my/alerts");
  return (
    <>
      <h1>{t("my_loans")}</h1>
      <Loaded q={alerts}>{(al) => <>{al.filter((a) => a.kind === "red").map((a, i) => (
        <div key={i} className="k-alert" role="alert"><Status value="red" /> {pick(a)}</div>
      ))}</>}</Loaded>
      <p className="k-small k-muted">{t("no_money")}</p>
      <Loaded q={loans}>{(rows) => rows.length === 0 ? <Card><p className="k-muted">{t("nothing")}</p></Card> : (
        <>{rows.map((l) => (
          <Card key={l.id} title={<>{t(l.product)} #{l.id} <ExampleBadge show={l.is_example} /></>} extra={<Link className="k-btn" to={`/k/loans/${l.id}`}>{t("schedule")}</Link>}>
            <div className="k-stats">
              <div className="k-stat"><span className="k-muted">{t("balance")}</span><b><Money value={l.outstanding} /></b></div>
              <div className="k-stat"><span className="k-muted">{t("next_due")}</span>
                <b>{l.next_due ? <Money value={l.next_due.instalment} words={false} /> : "—"}</b>
                {l.next_due && <span className="k-small"><Dates ad={l.next_due.due_date} bs={l.next_due.due_bs ?? undefined} /></span>}</div>
              <div className="k-stat"><span className="k-muted">{t("state")}</span><b><Status value={l.overdue_days ? "overdue" : "pass"} /></b>
                {l.overdue_days > 0 && <span className="k-small">{l.overdue_days} days</span>}</div>
            </div>
            <Prepay loanId={l.id} />
          </Card>
        ))}</>
      )}</Loaded>
    </>
  );
}

export function Prepay({ loanId }: { loanId: number }) {
  const { t } = useLang();
  const [amt, setAmt] = useState("");
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const run = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try { setRes(await kapi(`/loans/${loanId}/prepayment?lump_sum=${encodeURIComponent(Number(amt))}`)); } catch (x) { setErr(x); }
  };
  return (
    <details className="k-sub"><summary>{t("prepay")}</summary>
      <form onSubmit={run} className="k-row" aria-label={`prepay ${loanId}`}>
        <Field label={t("lump_sum")}><input inputMode="decimal" value={amt} onChange={(e) => setAmt(e.target.value)} required /></Field>
        <button className="k-btn secondary">{t("run")}</button>
      </form>
      <ErrorBox error={err} />
      {res && (res.closes_loan ? <p>✔ This would close the loan.</p> : <ul>
        <li><b>{t("keep_inst")}</b>: {res.keep_instalment.months_saved} {t("months_saved")}, <Money value={res.keep_instalment.interest_saved} /> {t("interest_saved")}</li>
        <li><b>{t("keep_term")}</b>: new instalment <Money value={res.keep_term.new_instalment} words={false} />, <Money value={res.keep_term.interest_saved} /> {t("interest_saved")}</li>
        <li className="k-small k-muted">{res.note}</li>
      </ul>)}
    </details>
  );
}

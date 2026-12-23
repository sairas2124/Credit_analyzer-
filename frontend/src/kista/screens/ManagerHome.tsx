import { useState } from "react";
import { Link } from "react-router-dom";
import { kapi } from "../api";
import { useLang } from "../i18n";
import { Card, Dates, ErrorBox, ExampleBadge, Field, Loaded, Money, Status, useK } from "../ui";

export function ManagerHome() {
  const { t, pick } = useLang();
  const apps = useK<any[]>("/applications");
  const refs = useK<any[]>("/referrals?status=open");
  const over = useK<any>("/monitoring/overdue");
  const ew = useK<any>("/monitoring/early-warning");
  const borrowers = useK<any[]>("/borrowers");
  return (
    <>
      <h1>{t("dashboard")}</h1>
      <div className="k-card k-stats" aria-label="summary">
        <div className="k-stat"><span className="k-muted">{t("applications")}</span><b>{apps.data?.length ?? "…"}</b></div>
        <div className="k-stat"><span className="k-muted">{t("referrals")}</span><b>{refs.data?.length ?? "…"}</b></div>
        <div className="k-stat"><span className="k-muted">{t("overdue")}</span><b>{over.data ? over.data.loans.filter((l: any) => l.overdue_days > 0).length : "…"}</b></div>
        <div className="k-stat"><span className="k-muted">{t("early_warning")}</span><b>{ew.data?.loans.length ?? "…"}</b></div>
        <div className="k-stat"><span className="k-muted">Provision</span><b><Money value={over.data?.total_provision} /></b></div>
      </div>
      <div className="k-row k-noprint" style={{ marginBottom: "1rem" }}>
        <Link className="k-btn" to="/k/consent">{t("new_borrower")}</Link>
        <Link className="k-btn secondary" to="/k/applications/new">{t("new_application")}</Link>
      </div>
      <Card title={t("referrals")}>
        <Loaded q={refs}>{(rows) => rows.length === 0 ? <p className="k-muted">{t("nothing")}</p> : (
          <div>{rows.map((r) => <ReferralRow key={r.seq} r={r} onDone={() => { refs.reload(); apps.reload(); }} />)}</div>
        )}</Loaded>
      </Card>
      <Card title={t("applications")}>
        <Loaded q={apps}>{(rows) => rows.length === 0 ? <p className="k-muted">{t("nothing")}</p> : (
          <div className="k-scroll"><table className="k-table">
            <thead><tr><th>#</th><th>{t("borrower")}</th><th>{t("product")}</th><th className="num">{t("amount")}</th><th>{t("application_date")}</th><th>{t("outcome")}</th></tr></thead>
            <tbody>{rows.map((a) => (
              <tr key={a.id}>
                <td><Link to={`/k/applications/${a.id}`}>{a.id}</Link></td>
                <td>{a.full_name} <ExampleBadge show={a.is_example} /></td>
                <td>{t(a.product)}</td><td className="num"><Money value={a.amount} /></td>
                <td><Dates ad={a.application_date} bs={a.application_date_bs} /></td>
                <td><Status value={a.outcome} />{a.loan_id && <> · <Link to={`/k/loans/${a.loan_id}`}>{t("loan_no")} #{a.loan_id}</Link></>}</td>
              </tr>))}</tbody>
          </table></div>
        )}</Loaded>
      </Card>
      <Card title={t("borrowers")}>
        <Loaded q={borrowers}>{(rows) => (
          <div className="k-scroll"><table className="k-table">
            <thead><tr><th>#</th><th>{t("full_name")}</th><th>{t("occupation")}</th><th>{t("link_login")}</th></tr></thead>
            <tbody>{rows.map((b) => <BorrowerRow key={b.id} b={b} onDone={borrowers.reload} />)}</tbody>
          </table></div>
        )}</Loaded>
      </Card>
      {ew.data && ew.data.loans.length > 0 && (
        <Card title={t("early_warning")}>
          {ew.data.loans.slice(0, 5).map((l: any) => (
            <div key={l.loan_id} className="k-alert warn"><Link to={`/k/loans/${l.loan_id}`}>{l.full_name}</Link>: {l.flags.map((f: any) => pick(f)).join(" ")}</div>
          ))}
        </Card>
      )}
    </>
  );
}

function ReferralRow({ r, onDone }: { r: any; onDone: () => void }) {
  const { t, pick } = useLang();
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ outcome: "approve", rationale: "" });
  const [err, setErr] = useState<unknown>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try { await kapi(`/referrals/${r.seq}/resolve`, { body: f }); onDone(); } catch (x) { setErr(x); }
  };
  return (
    <div className="k-sub" data-testid="referral">
      <div className="k-row"><Status value="refer" /> <Link to={`/k/applications/${r.application_id}`}>#{r.application_id} {r.full_name}</Link> <ExampleBadge show={r.is_example} /> <Money value={r.amount} /></div>
      <ul className="k-small">{(r.reasons ?? []).map((x: any, i: number) => <li key={i}>{pick(x)}</li>)}</ul>
      {!open ? <button className="k-btn secondary" onClick={() => setOpen(true)}>{t("resolve")}</button> : (
        <form onSubmit={submit} aria-label="resolve">
          <Field label={t("outcome")}><select value={f.outcome} onChange={(e) => setF({ ...f, outcome: e.target.value })}><option value="approve">{t("approve")}</option><option value="decline">{t("decline")}</option></select></Field>
          <Field label={t("rationale")}><textarea value={f.rationale} onChange={(e) => setF({ ...f, rationale: e.target.value })} minLength={10} required /></Field>
          <ErrorBox error={err} />
          <button className="k-btn">{t("resolve")}</button>
        </form>
      )}
    </div>
  );
}

function BorrowerRow({ b, onDone }: { b: any; onDone: () => void }) {
  const { t } = useLang();
  const [email, setEmail] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const link = async (e: React.FormEvent) => {
    e.preventDefault();
    try { await kapi(`/borrowers/${b.id}/link-login`, { body: { email, display_name: b.full_name } }); onDone(); } catch (x) { setErr(x); }
  };
  return (
    <tr>
      <td>{b.id}</td><td>{b.full_name} <ExampleBadge show={b.is_example} /></td><td>{b.occupation ?? "—"}</td>
      <td>{b.has_login ? <span>✔ {t("linked")}</span> : (
        <form onSubmit={link} className="k-row" aria-label={`link ${b.id}`}>
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="borrower@email" required />
          <button className="k-btn secondary">{t("save")}</button><ErrorBox error={err} />
        </form>)}
        <Link className="k-small" to={`/k/applications/new?borrower=${b.id}`}> {t("new_application")}</Link>
      </td>
    </tr>
  );
}

/** Monitoring. Every item is a flag for a person; none changes a decision. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { kapi } from "../api";
import { useLang } from "../i18n";
import { Card, ErrorBox, ExampleBadge, Field, Loaded, Money, Status, Unverified, pct, useK } from "../ui";

const TABS = ["overdue_dash", "early_warning", "concentration", "evergreening", "network", "hazards"] as const;

export function MonitoringScreen() {
  const { t } = useLang();
  const [tab, setTab] = useState<(typeof TABS)[number]>("overdue_dash");
  return (
    <>
      <h1>{t("monitoring")}</h1>
      <p className="k-muted k-small">Flags never decide: they point a manager to a file.</p>
      <div className="k-tabs" role="tablist">
        {TABS.map((k) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{t(k)}</button>)}
      </div>
      {tab === "overdue_dash" && <Overdue />}
      {tab === "early_warning" && <EarlyWarning />}
      {tab === "concentration" && <Concentration />}
      {tab === "evergreening" && <Evergreening />}
      {tab === "network" && <Network />}
      {tab === "hazards" && <Hazards />}
    </>
  );
}

function Overdue() {
  const { t } = useLang();
  const q = useK<any>("/monitoring/overdue");
  return <Loaded q={q}>{(d) => (
    <>
      <Card title={t("overdue_dash")}>
        <p className="k-small">{d.rule.label} <Unverified /> · {d.month_basis}</p>
        <div className="k-scroll"><table className="k-table"><thead><tr><th>Class</th><th className="num">Loans</th><th className="num">{t("balance")}</th><th className="num">Provision</th></tr></thead>
          <tbody>{d.by_class.map((c: any) => <tr key={c.class}><td>{c.class}</td><td className="num">{c.loans}</td><td className="num"><Money value={c.outstanding} /></td><td className="num"><Money value={c.provision} /></td></tr>)}</tbody></table></div>
        <p>Total provision: <b><Money value={d.total_provision} /></b></p>
      </Card>
      <Card>
        <div className="k-scroll"><table className="k-table"><thead><tr><th>{t("loans")}</th><th>{t("borrower")}</th><th className="num">Days</th><th className="num">{t("overdue")}</th><th>Class</th><th className="num">Provision</th></tr></thead>
          <tbody>{d.loans.map((l: any) => <tr key={l.loan_id}><td><Link to={`/k/loans/${l.loan_id}`}>{l.loan_id}</Link></td><td>{l.full_name} <ExampleBadge show={l.is_example} /></td>
            <td className="num">{l.overdue_days}</td><td className="num"><Money value={l.overdue_amount} words={false} /></td>
            <td><Status value={l.overdue_days ? "overdue" : "pass"} /> {l.class} ({pct(l.provision_rate, 0)})</td><td className="num"><Money value={l.provision} words={false} /></td></tr>)}</tbody></table></div>
      </Card>
    </>
  )}</Loaded>;
}

function EarlyWarning() {
  const { t, pick } = useLang();
  const q = useK<any>("/monitoring/early-warning");
  return <Loaded q={q}>{(d) => d.loans.length === 0 ? <Card><p className="k-muted">{t("nothing")}</p></Card> : (
    <>{d.loans.map((l: any) => (
      <Card key={l.loan_id} title={<><Link to={`/k/loans/${l.loan_id}`}>{t("loans")} {l.loan_id}</Link> · {l.full_name} <ExampleBadge show={l.is_example} /></>}>
        {l.flags.map((f: any, i: number) => <div key={i} className="k-reason"><Status value={f.level} /><span>{pick(f)}</span></div>)}
      </Card>
    ))}</>
  )}</Loaded>;
}

function ConcTable({ c, title }: { c: any; title: string }) {
  return (
    <Card title={title}>
      {c.groups.map((g: any) => (
        <div key={g.group} style={{ margin: ".35rem 0" }}>
          <div className="k-row" style={{ justifyContent: "space-between" }}><span>{g.group}</span><span><Money value={g.outstanding} words={false} /> · {pct(g.share)}</span></div>
          <div className="k-bar" style={{ width: `${Math.max(2, 100 * g.share)}%` }} aria-hidden="true" />
        </div>
      ))}
      <p className="k-small k-muted">HHI {c.hhi} (1 = all in one group)</p>
    </Card>
  );
}

function Concentration() {
  const q = useK<any>("/monitoring/concentration");
  return <Loaded q={q}>{(d) => (
    <div className="k-grid two">
      <ConcTable c={d.sector} title="By sector" />
      <ConcTable c={d.collateral} title="By collateral type" />
      <ConcTable c={d.product} title="By loan type" />
      <Card title="Single-obligor limit"><p><Status value="not_set" /> {d.single_obligor_limit.label} <Unverified /></p></Card>
    </div>
  )}</Loaded>;
}

function Evergreening() {
  const { t, pick } = useLang();
  const q = useK<any>("/monitoring/evergreening");
  return <Loaded q={q}>{(d) => <Card title={t("evergreening")}>
    <p className="k-small k-muted">New loan while another is overdue, overdue loan repaid soon after a new disbursement, or disbursement just before a BS quarter end.</p>
    {d.flags.length === 0 ? <p className="k-muted">{t("nothing")}</p> : d.flags.map((f: any, i: number) => <div key={i} className="k-alert warn">⚠ {pick(f)} <Link to={`/k/loans/${f.loan_id}`}>→</Link></div>)}
  </Card>}</Loaded>;
}

function Network() {
  const { t, pick } = useLang();
  const q = useK<any>("/monitoring/network");
  return <Loaded q={q}>{(d) => {
    const label = (id: string) => d.nodes.find((n: any) => n.id === id)?.label ?? id;
    return <>
      <Card title={t("network")}>
        {d.flags.map((f: any, i: number) => <div key={i} className="k-alert warn">⚠ {pick(f)}</div>)}
        <div className="k-scroll"><table className="k-table"><thead><tr><th>From</th><th>Link</th><th>To</th><th>Application</th></tr></thead>
          <tbody>{d.edges.map((e: any, i: number) => <tr key={i}><td>{label(e.from)}</td><td>{e.kind.replace(/_/g, " ")}</td><td>{label(e.to)}</td><td><Link to={`/k/applications/${e.application_id}`}>#{e.application_id}</Link></td></tr>)}</tbody></table></div>
        {d.edges.length === 0 && <p className="k-muted">{t("nothing")}</p>}
      </Card>
    </>;
  }}</Loaded>;
}

function Hazards() {
  const { t } = useLang();
  const list = useK<any[]>("/hazards");
  const exp = useK<any[]>("/monitoring/hazards");
  const [f, setF] = useState({ district: "", hazard: "flood", level: "medium", months: "", source_note: "" });
  const [err, setErr] = useState<unknown>(null);
  const add = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try {
      await kapi("/hazards", { body: { ...f, months: f.months.split(",").map((x) => Number(x.trim())).filter(Boolean) } });
      list.reload(); exp.reload();
    } catch (x) { setErr(x); }
  };
  return (
    <div className="k-grid two">
      <Card title={t("add_hazard")}>
        <p className="k-small k-muted">Manual entry by the branch (no hazard data feed). District is used only here.</p>
        <form onSubmit={add} aria-label="hazard">
          <Field label="District"><input value={f.district} onChange={(e) => setF({ ...f, district: e.target.value })} required /></Field>
          <Field label="Hazard"><select value={f.hazard} onChange={(e) => setF({ ...f, hazard: e.target.value })}>{["flood", "landslide", "other"].map((k) => <option key={k}>{k}</option>)}</select></Field>
          <Field label={t("level")}><select value={f.level} onChange={(e) => setF({ ...f, level: e.target.value })}>{["low", "medium", "high"].map((k) => <option key={k}>{k}</option>)}</select></Field>
          <Field label={t("months")}><input value={f.months} onChange={(e) => setF({ ...f, months: e.target.value })} required /></Field>
          <Field label={t("source_note")}><input value={f.source_note} onChange={(e) => setF({ ...f, source_note: e.target.value })} required /></Field>
          <ErrorBox error={err} /><button className="k-btn">{t("save")}</button>
        </form>
        <Loaded q={list}>{(rows) => <ul className="k-small">{rows.map((h) => <li key={h.id}>{h.district}: {h.hazard} ({h.level}) months {h.months.join(", ")} — {h.source_note}</li>)}</ul>}</Loaded>
      </Card>
      <Card title={t("hazards")}>
        <Loaded q={exp}>{(rows) => rows.length === 0 ? <p className="k-muted">{t("nothing")}</p> : (
          <ul>{rows.map((r) => <li key={r.loan_id}><Link to={`/k/loans/${r.loan_id}`}>{r.full_name}</Link> ({r.district}): <Money value={r.outstanding} /> · {r.hazards.map((h: any) => `${h.hazard} ${h.level}`).join(", ")}
            {r.overlap.length > 0 && <> · <Status value="medium" /> seasonal income in hazard months {r.overlap.join(", ")}</>}</li>)}</ul>
        )}</Loaded>
      </Card>
    </div>
  );
}

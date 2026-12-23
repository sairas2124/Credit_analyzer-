/** Dated rulebook with "unverified" on every value, and the rule-change impact check. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { kapi } from "../api";
import { useLang } from "../i18n";
import { Card, ErrorBox, ExampleBadge, Field, Loaded, Status, Unverified, useK } from "../ui";

export function Rulebook() {
  const { t } = useLang();
  const q = useK<any>("/rulebook");
  const [f, setF] = useState({ rule: "nrb.home_first.ltv_max", value: "0.7" });
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const check = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    const v = f.value.trim() === "null" ? null : Number.isNaN(Number(f.value)) ? f.value : Number(f.value);
    try { setRes(await kapi("/rulebook/impact", { body: { changes: { [f.rule]: v } } })); } catch (x) { setErr(x); }
  };
  return (
    <Loaded q={q}>{(rb) => (
      <>
        <h1>{t("rulebook")}</h1>
        <p className="k-small">compliance_claim: <b>{rb.compliance_claim}</b>. To change a rule, add a new dated version in <code>configs/nepal/nrb_rules.yaml</code>; old versions stay so past decisions remain explainable.</p>
        {rb.versions.map((v: any) => (
          <Card key={v.version} title={<>{v.version} {v.in_force && <Status value="pass" />}</>}>
            <p className="k-small k-muted">Effective from {v.effective_from}. {v.note}</p>
            <div className="k-scroll"><table className="k-table"><thead><tr><th>{t("rule_path")}</th><th>Value</th><th>Kind</th><th>Source</th><th></th></tr></thead>
              <tbody>{v.rules.map((r: any) => <tr key={r.rule}><td>{r.label}<div className="k-small k-muted">{r.rule}</div></td>
                <td>{r.value === null ? <Status value="not_set" /> : typeof r.value === "object" ? <code className="k-small">{JSON.stringify(r.value)}</code> : String(r.value)}</td>
                <td>{r.kind === "nrb" ? "NRB" : "bank policy"}</td><td className="k-small">{r.source} ({r.source_date})</td><td>{!r.verified && <Unverified />}</td></tr>)}</tbody></table></div>
          </Card>
        ))}
        <Card title={t("impact")}>
          <form onSubmit={check} className="k-fields" aria-label="impact">
            <Field label={t("rule_path")}><select value={f.rule} onChange={(e) => setF({ ...f, rule: e.target.value })}>
              {rb.versions.find((v: any) => v.in_force)?.rules.filter((r: any) => typeof r.value !== "object" || r.value === null).map((r: any) => <option key={r.rule} value={r.rule}>{r.rule}</option>)}</select></Field>
            <Field label={t("new_value")}><input value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} /></Field>
            <div><button className="k-btn">{t("check_impact")}</button></div>
          </form>
          <ErrorBox error={err} />
          {res && <>
            <p>{res.files_checked} files checked; {res.files_affected.length} use this rule; {res.files_affected.filter((x: any) => x.outcome_changes).length} would change outcome. Nothing was changed.</p>
            <div className="k-scroll"><table className="k-table"><thead><tr><th>File</th><th>Now</th><th>With change</th><th>In force</th></tr></thead>
              <tbody>{res.files_affected.map((x: any) => <tr key={x.application_id}><td><Link to={`/k/applications/${x.application_id}`}>#{x.application_id}</Link> {x.full_name} <ExampleBadge show={x.is_example} /></td>
                <td><Status value={x.outcome_now} /></td><td><Status value={x.outcome_with_change} /></td><td><Status value={x.outcome_in_force} /></td></tr>)}</tbody></table></div>
          </>}
        </Card>
      </>
    )}</Loaded>
  );
}

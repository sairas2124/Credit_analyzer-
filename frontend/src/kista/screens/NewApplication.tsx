/** Borrower and loan form. Field checks here are convenience only; the API validates everything and
 * its 422 messages are shown beside the form. */
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { KError, kapi } from "../api";
import { useLang } from "../i18n";
import { Card, ErrorBox, Field, Loaded, useK } from "../ui";

type Row = Record<string, string>;
const PRODUCTS = ["home_first", "home_other", "vehicle", "working_capital", "business_term", "personal"];
const INCOME_KINDS = ["salary", "business", "remittance", "rental", "agriculture", "pension", "other"];
const newIncome = (): Row => ({ kind: "salary", monthly_amount: "", basis: "declared", evidence: "", seasonal_months: "" });
const newOblig = (): Row => ({ lender: "", kind: "other_installment", monthly_installment: "", outstanding: "", source: "declared" });
const newColl = (): Row => ({ kind: "house_land", market_value: "", valuation_date: "", valuer: "", plot_ref: "" });
const newGuar = (): Row => ({ guarantor_name: "", amount: "" });

const num = (s: string) => (s.trim() === "" ? undefined : Number(s.replace(/,/g, "")));
const clean = (r: Row, numeric: string[]) => Object.fromEntries(Object.entries(r).filter(([, v]) => v !== "").map(([k, v]) => [k, numeric.includes(k) ? num(v) : v]));

export function NewApplication() {
  const { t } = useLang();
  const [sp] = useSearchParams();
  const nav = useNavigate();
  const borrowers = useK<any[]>("/borrowers");
  const [borrowerId, setBorrowerId] = useState(sp.get("borrower") ?? "");
  const [f, setF] = useState<Row>({ product: "home_first", amount: "", annual_rate_pct: "", term_months: "", purpose: "", property_value: "", floor_area_sqft: "",
    vehicle_kind: "private", vehicle_value: "", annual_sales: "", application_date: new Date().toISOString().slice(0, 10) });
  const [manufacturing, setManufacturing] = useState(false);
  const [example, setExample] = useState(false);
  const [incomes, setIncomes] = useState<Row[]>([newIncome()]);
  const [obligs, setObligs] = useState<Row[]>([]);
  const [colls, setColls] = useState<Row[]>([newColl()]);
  const [guars, setGuars] = useState<Row[]>([]);
  const [biz, setBiz] = useState<Row>({ annual_cash_for_debt: "", existing_annual_debt_service: "", current_assets: "", current_liabilities: "", total_debt: "", equity: "", net_profit: "" });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const p = f.product;
  const home = p === "home_first" || p === "home_other";
  const business = p === "working_capital" || p === "business_term";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    const body: Record<string, unknown> = {
      borrower_id: Number(borrowerId), product: p, amount: num(f.amount), annual_rate_pct: num(f.annual_rate_pct), term_months: num(f.term_months),
      purpose: f.purpose || undefined, application_date: f.application_date || undefined, is_example: example, is_manufacturing: manufacturing,
      incomes: incomes.filter((r) => r.monthly_amount).map((r) => ({ ...clean(r, ["monthly_amount"]), seasonal_months: r.seasonal_months ? r.seasonal_months.split(",").map((x) => Number(x.trim())) : undefined })),
      obligations: obligs.filter((r) => r.monthly_installment).map((r) => clean(r, ["monthly_installment", "outstanding"])),
      collateral: colls.filter((r) => r.market_value).map((r) => clean(r, ["market_value"])),
      guarantees: guars.filter((r) => r.guarantor_name).map((r) => clean(r, ["amount"])),
    };
    if (home) Object.assign(body, { property_value: num(f.property_value), floor_area_sqft: p === "home_first" ? num(f.floor_area_sqft) : undefined });
    if (p === "vehicle") Object.assign(body, { vehicle_kind: f.vehicle_kind, vehicle_value: num(f.vehicle_value) });
    if (business) Object.assign(body, { annual_sales: num(f.annual_sales), business: clean(biz, Object.keys(biz)) });
    try {
      const r = await kapi<{ application_id: number }>("/applications", { body });
      nav(`/k/applications/${r.application_id}`);
    } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  const fe = (name: string) => (err instanceof KError ? err.fieldErrors.find((x) => x.loc.includes(name))?.msg : undefined);
  const inp = (k: string, type = "text") => <input type={type} inputMode={type === "text" && k !== "purpose" ? "decimal" : undefined} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />;

  return (
    <form onSubmit={submit} aria-label="application">
      <h1>{t("new_application")}</h1>
      <Card title={t("borrower")}>
        <Loaded q={borrowers}>{(rows) => (
          <Field label={t("choose_borrower")}>
            <select value={borrowerId} onChange={(e) => setBorrowerId(e.target.value)} required>
              <option value="">—</option>
              {rows.map((b) => <option key={b.id} value={b.id}>{b.id} · {b.full_name}{b.is_example ? " (example)" : ""}</option>)}
            </select>
          </Field>
        )}</Loaded>
        <Link to="/k/consent">{t("new_borrower")} → {t("terms")}</Link>
      </Card>
      <Card title={t("product")}>
        <div className="k-fields">
          <Field label={t("product")}><select value={p} onChange={(e) => setF({ ...f, product: e.target.value })}>{PRODUCTS.map((x) => <option key={x} value={x}>{t(x)}</option>)}</select></Field>
          <Field label={t("amount")} error={fe("amount")}>{inp("amount")}</Field>
          <Field label={t("rate")} error={fe("annual_rate_pct")}>{inp("annual_rate_pct")}</Field>
          <Field label={t("term")} error={fe("term_months")}>{inp("term_months")}</Field>
          <Field label={t("application_date")}>{inp("application_date", "date")}</Field>
          <Field label="Purpose">{inp("purpose")}</Field>
          {home && <Field label={t("property_value")} error={fe("property_value")}>{inp("property_value")}</Field>}
          {p === "home_first" && <Field label={t("floor_area")}>{inp("floor_area_sqft")}</Field>}
          {p === "vehicle" && <Field label={t("vehicle_kind")}><select value={f.vehicle_kind} onChange={(e) => setF({ ...f, vehicle_kind: e.target.value })}>
            {["private", "private_ev", "large_public_ev", "other_public"].map((x) => <option key={x} value={x}>{x.replace(/_/g, " ")}</option>)}</select></Field>}
          {p === "vehicle" && <Field label={t("vehicle_value")}>{inp("vehicle_value")}</Field>}
          {business && <Field label={t("annual_sales")}>{inp("annual_sales")}</Field>}
        </div>
        {business && <label><input type="checkbox" checked={manufacturing} onChange={(e) => setManufacturing(e.target.checked)} /> {t("manufacturing")}</label>}
      </Card>
      <Rows title={t("incomes")} rows={incomes} set={setIncomes} make={newIncome} add={t("add_income")} render={(r, u) => <>
        <Field label={t("kind")}><select value={r.kind} onChange={(e) => u("kind", e.target.value)}>{INCOME_KINDS.map((k) => <option key={k} value={k}>{t(k)}</option>)}</select></Field>
        <Field label={t("monthly_amount")}><input inputMode="decimal" value={r.monthly_amount} onChange={(e) => u("monthly_amount", e.target.value)} /></Field>
        <Field label={t("basis")}><select value={r.basis} onChange={(e) => u("basis", e.target.value)}><option value="declared">{t("declared")}</option><option value="verified">{t("verified")}</option></select></Field>
        <Field label={t("seasonal")}><input value={r.seasonal_months} onChange={(e) => u("seasonal_months", e.target.value)} /></Field>
      </>} />
      <Rows title={t("obligations")} rows={obligs} set={setObligs} make={newOblig} add={t("add_obligation")} render={(r, u) => <>
        <Field label={t("lender")}><input value={r.lender} onChange={(e) => u("lender", e.target.value)} /></Field>
        <Field label={t("kind")}><select value={r.kind} onChange={(e) => u("kind", e.target.value)}>{["home_property", "other_installment", "business", "credit_card"].map((k) => <option key={k} value={k}>{k.replace(/_/g, " ")}</option>)}</select></Field>
        <Field label={t("instalment")}><input inputMode="decimal" value={r.monthly_installment} onChange={(e) => u("monthly_installment", e.target.value)} /></Field>
        <Field label={t("source")}><select value={r.source} onChange={(e) => u("source", e.target.value)}>{["declared", "cib", "statement"].map((k) => <option key={k} value={k}>{k}</option>)}</select></Field>
      </>} />
      <Rows title={t("collateral")} rows={colls} set={setColls} make={newColl} add={t("add_collateral")} render={(r, u) => <>
        <Field label={t("kind")}><select value={r.kind} onChange={(e) => u("kind", e.target.value)}>{["land", "house_land", "apartment", "vehicle", "fixed_deposit", "other"].map((k) => <option key={k} value={k}>{k.replace(/_/g, " ")}</option>)}</select></Field>
        <Field label={t("market_value")}><input inputMode="decimal" value={r.market_value} onChange={(e) => u("market_value", e.target.value)} /></Field>
        <Field label="Valuation date (AD)"><input type="date" value={r.valuation_date} onChange={(e) => u("valuation_date", e.target.value)} /></Field>
        <Field label={t("plot_ref")}><input value={r.plot_ref} onChange={(e) => u("plot_ref", e.target.value)} /></Field>
      </>} />
      <Rows title={t("guarantors")} rows={guars} set={setGuars} make={newGuar} add={t("add_guarantor")} render={(r, u) => <>
        <Field label={t("full_name")}><input value={r.guarantor_name} onChange={(e) => u("guarantor_name", e.target.value)} /></Field>
        <Field label={t("guarantee_amount")}><input inputMode="decimal" value={r.amount} onChange={(e) => u("amount", e.target.value)} /></Field>
      </>} />
      {business && <Card title={t("business_figures")}><div className="k-fields">
        {Object.keys(biz).map((k) => <Field key={k} label={t(({ annual_cash_for_debt: "cash_for_debt", existing_annual_debt_service: "existing_debt_service" } as Record<string, string>)[k] ?? k)}>
          <input inputMode="decimal" value={biz[k]} onChange={(e) => setBiz({ ...biz, [k]: e.target.value })} /></Field>)}
      </div></Card>}
      <Card>
        <label><input type="checkbox" checked={example} onChange={(e) => setExample(e.target.checked)} /> {t("example_record")}</label>
        <ErrorBox error={err} />
        <div className="k-row" style={{ marginTop: ".6rem" }}><button className="k-btn" disabled={busy || !borrowerId}>{t("save_application")}</button></div>
      </Card>
    </form>
  );
}

function Rows({ title, rows, set, make, add, render }: { title: string; rows: Row[]; set: (r: Row[]) => void; make: () => Row; add: string;
  render: (r: Row, update: (k: string, v: string) => void) => React.ReactNode }) {
  const { t } = useLang();
  return (
    <Card title={title}>
      {rows.map((r, i) => (
        <div key={i} className="k-sub"><div className="k-fields">{render(r, (k, v) => set(rows.map((x, j) => (j === i ? { ...x, [k]: v } : x))))}</div>
          <button type="button" className="k-btn secondary" onClick={() => set(rows.filter((_, j) => j !== i))}>{t("remove")}</button></div>
      ))}
      <button type="button" className="k-btn secondary" onClick={() => set([...rows, make()])}>{add}</button>
    </Card>
  );
}

/** Terms and consent. A manager records consent FIRST, then enters the borrower record (the API
 * refuses borrower data without a consent id). A borrower sees the same terms read-only. */
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { kapi } from "../api";
import { useLang } from "../i18n";
import { Card, ErrorBox, Field, Loaded, useK } from "../ui";

type Terms = { version: string; purposes: string[]; text_en: string; text_ne: string };

export function Consent({ readOnly }: { readOnly?: boolean }) {
  const { t, lang } = useLang();
  const q = useK<Terms>("/terms");
  const nav = useNavigate();
  const [c, setC] = useState({ given_by_name: "", method: "signed_paper", purposes: ["credit_assessment", "loan_servicing", "cib_check"] as string[] });
  const [consentId, setConsentId] = useState<number | null>(null);
  const [b, setB] = useState<Record<string, string | boolean>>({ full_name: "", date_of_birth: "", district: "", occupation: "", sector: "", employment_end: "", visa_end: "", lease_end: "", is_example: false });
  const [err, setErr] = useState<unknown>(null);

  const record = (terms: Terms) => async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try {
      const r = await kapi<{ consent_id: number }>("/consents", { body: { ...c, accepted_terms_version: terms.version } });
      setConsentId(r.consent_id);
      setB((x) => ({ ...x, full_name: c.given_by_name }));
    } catch (x) { setErr(x); }
  };
  const saveBorrower = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    const body: Record<string, unknown> = { consent_id: consentId };
    for (const [k, v] of Object.entries(b)) if (v !== "") body[k] = v;
    try {
      const r = await kapi<{ borrower_id: number }>("/borrowers", { body });
      nav(`/k/applications/new?borrower=${r.borrower_id}`);
    } catch (x) { setErr(x); }
  };

  return (
    <Loaded q={q}>
      {(terms) => (
        <>
          <Card title={t("terms")}>
            <p>{lang === "ne" ? terms.text_ne : terms.text_en}</p>
            <p className="k-small k-muted">Version {terms.version}. Data may be held on the bank's own server (banking secrecy).</p>
          </Card>
          {!readOnly && consentId === null && (
            <Card title={t("record_consent")}>
              <p className="k-muted">{t("consent_first")}</p>
              <form onSubmit={record(terms)} aria-label="consent">
                <Field label={t("consent_given_by")}><input value={c.given_by_name} onChange={(e) => setC({ ...c, given_by_name: e.target.value })} required minLength={2} /></Field>
                <Field label={t("method")}>
                  <select value={c.method} onChange={(e) => setC({ ...c, method: e.target.value })}>
                    <option value="signed_paper">{t("signed_paper")}</option><option value="in_app">{t("in_app")}</option>
                  </select>
                </Field>
                <fieldset className="k-sub"><legend>{t("purposes")}</legend>
                  {terms.purposes.map((p) => (
                    <label key={p} style={{ display: "block" }}>
                      <input type="checkbox" checked={c.purposes.includes(p)} onChange={(e) => setC({ ...c, purposes: e.target.checked ? [...c.purposes, p] : c.purposes.filter((x) => x !== p) })} /> {t(p)}
                    </label>
                  ))}
                </fieldset>
                <ErrorBox error={err} />
                <button className="k-btn" disabled={!c.purposes.length}>{t("record_consent")}</button>
              </form>
            </Card>
          )}
          {!readOnly && consentId !== null && (
            <Card title={t("new_borrower")}>
              <div className="k-alert info" role="status">✔ Consent #{consentId} recorded.</div>
              <form onSubmit={saveBorrower} aria-label="borrower">
                <div className="k-fields">
                  {(["full_name", "date_of_birth", "district", "occupation", "sector", "employment_end", "visa_end", "lease_end"] as const).map((k) => (
                    <Field key={k} label={t(k === "date_of_birth" ? "dob" : k)}>
                      <input type={/date|_end/.test(k) ? "date" : "text"} value={String(b[k])} onChange={(e) => setB({ ...b, [k]: e.target.value })} required={k === "full_name"} />
                    </Field>
                  ))}
                </div>
                <label><input type="checkbox" checked={Boolean(b.is_example)} onChange={(e) => setB({ ...b, is_example: e.target.checked })} /> {t("example_record")}</label>
                <p className="k-small k-muted">No caste, religion, gender or surname field exists: rules never use them.</p>
                <ErrorBox error={err} />
                <button className="k-btn">{t("save_borrower")}</button>
              </form>
            </Card>
          )}
        </>
      )}
    </Loaded>
  );
}

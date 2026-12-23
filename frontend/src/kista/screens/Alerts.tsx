import { Link } from "react-router-dom";
import { useLang } from "../i18n";
import { Card, Loaded, Status, useK } from "../ui";

export function Alerts() {
  const { t, pick } = useLang();
  const q = useK<any[]>("/my/alerts");
  return (
    <>
      <h1>{t("alerts")}</h1>
      <Loaded q={q}>{(rows) => rows.length === 0 ? <Card><p><Status value="pass" /> {t("nothing")}</p></Card> : (
        <Card>{rows.map((a, i) => (
          <div key={i} className={`k-alert ${a.kind === "red" ? "" : a.kind === "warning" ? "warn" : "info"}`} role={a.kind === "red" ? "alert" : "status"}>
            <Status value={a.kind} /> {pick(a)} <Link to={`/k/loans/${a.loan_id}`}>→</Link>
          </div>
        ))}</Card>
      )}</Loaded>
    </>
  );
}

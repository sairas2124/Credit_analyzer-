import { useState } from "react";
import { signIn, signUp } from "../api";
import { useMe } from "../KistaApp";
import { useLang } from "../i18n";
import { Card, ErrorBox, Field } from "../ui";

export function Login({ noRole }: { noRole?: boolean }) {
  const { t } = useLang();
  const { refresh, logout } = useMe();
  const [mode, setMode] = useState<"in" | "up">("in");
  const [f, setF] = useState({ name: "", email: "", password: "" });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  if (noRole) {
    return (
      <div className="k-login"><Card title={t("login")}>
        <div className="k-alert warn" role="status">⚠ {t("no_role")}</div>
        <button className="k-btn secondary" onClick={logout}>{t("logout")}</button>
      </Card></div>
    );
  }
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      if (mode === "in") await signIn(f.email, f.password);
      else await signUp(f.name, f.email, f.password);
      refresh();
    } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  return (
    <div className="k-login">
      <Card title={mode === "in" ? t("login") : t("signup")}>
        <form onSubmit={submit} aria-label="login">
          {mode === "up" && <Field label={t("name")}><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required minLength={2} /></Field>}
          <Field label={t("email")}><input type="email" autoComplete="username" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} required /></Field>
          <Field label={t("password")}><input type="password" autoComplete={mode === "in" ? "current-password" : "new-password"} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required minLength={10} /></Field>
          <ErrorBox error={err} />
          <div className="k-row">
            <button className="k-btn" disabled={busy}>{mode === "in" ? t("login") : t("signup")}</button>
            <button type="button" className="k-btn secondary" onClick={() => setMode(mode === "in" ? "up" : "in")}>{mode === "in" ? t("need_login") : t("have_login")}</button>
          </div>
        </form>
      </Card>
    </div>
  );
}

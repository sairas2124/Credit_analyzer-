/** KistaSathi app at /k/*. Roles come from the API (/me); the API enforces them, the UI only hides
 * what a role cannot use. */
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import "./kista.css";
import { KError, kapi, signOut } from "./api";
import { LangProvider, useLang } from "./i18n";
import { Login } from "./screens/Login";
import { Consent } from "./screens/Consent";
import { ManagerHome } from "./screens/ManagerHome";
import { NewApplication } from "./screens/NewApplication";
import { Analysis } from "./screens/Analysis";
import { Memo } from "./screens/Memo";
import { MonitoringScreen } from "./screens/Monitoring";
import { Rulebook } from "./screens/Rulebook";
import { BorrowerHome } from "./screens/BorrowerHome";
import { LoanSchedule } from "./screens/Schedule";
import { Alerts } from "./screens/Alerts";

export type Me = { id: string; role: "manager" | "borrower"; name: string; terms_version: string; borrower_id?: number | null };
type Sess = { me: Me | null; status: "loading" | "anon" | "norole" | "ok"; refresh: () => void; logout: () => void };
const SessionCtx = createContext<Sess>({ me: null, status: "loading", refresh: () => {}, logout: () => {} });
export const useMe = () => useContext(SessionCtx);

function SessionProvider({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [status, setStatus] = useState<Sess["status"]>("loading");
  const refresh = useCallback(() => {
    kapi<Me>("/me").then((m) => { setMe(m); setStatus("ok"); })
      .catch((e: KError) => { setMe(null); setStatus(e.status === 403 ? "norole" : "anon"); });
  }, []);
  const logout = useCallback(() => { signOut().finally(() => { setMe(null); setStatus("anon"); }); }, []);
  useEffect(refresh, [refresh]);
  return <SessionCtx.Provider value={{ me, status, refresh, logout }}>{children}</SessionCtx.Provider>;
}

function Header() {
  const { me, logout } = useMe();
  const { t, lang, setLang } = useLang();
  const links = me?.role === "manager"
    ? [["/k/manager", t("dashboard")], ["/k/applications/new", t("new_application")], ["/k/monitoring", t("monitoring")], ["/k/rulebook", t("rulebook")]]
    : me?.role === "borrower" ? [["/k/me", t("my_loans")], ["/k/alerts", t("alerts")], ["/k/terms", t("terms")]] : [];
  return (
    <header className="k-header">
      <span className="k-brand">KistaSathi<small>{t("app_tag")}</small></span>
      <nav className="k-nav" aria-label="main">
        {links.map(([to, label]) => <NavLink key={to} to={to}>{label}</NavLink>)}
      </nav>
      <div className="k-head-right">
        <button className="k-lang" onClick={() => setLang(lang === "en" ? "ne" : "en")} title="Language / भाषा" lang={lang === "en" ? "ne" : "en"}>
          {lang === "en" ? "नेपाली" : "English"}
        </button>
        {me && <span>{me.name}</span>}
        {me && <button className="k-btn secondary" onClick={logout}>{t("logout")}</button>}
      </div>
    </header>
  );
}

function Gate() {
  const { status, me } = useMe();
  const { t } = useLang();
  const nav = useNavigate();
  useEffect(() => {
    if (status === "ok" && me && window.location.pathname.replace(/\/$/, "") === "/k") nav(me.role === "manager" ? "/k/manager" : "/k/me", { replace: true });
  }, [status, me, nav]);
  if (status === "loading") return <p className="k-muted">{t("loading")}</p>;
  if (status !== "ok" || !me) return <Login noRole={status === "norole"} />;
  const manager = me.role === "manager";
  return (
    <Routes>
      {manager && <>
        <Route path="manager" element={<ManagerHome />} />
        <Route path="consent" element={<Consent />} />
        <Route path="applications/new" element={<NewApplication />} />
        <Route path="applications/:id" element={<Analysis />} />
        <Route path="applications/:id/memo" element={<Memo />} />
        <Route path="monitoring" element={<MonitoringScreen />} />
        <Route path="rulebook" element={<Rulebook />} />
      </>}
      {!manager && <>
        <Route path="me" element={<BorrowerHome />} />
        <Route path="alerts" element={<Alerts />} />
      </>}
      <Route path="terms" element={<Consent readOnly />} />
      <Route path="loans/:id" element={<LoanSchedule />} />
      <Route path="*" element={<Navigate to={manager ? "/k/manager" : "/k/me"} replace />} />
    </Routes>
  );
}

export default function KistaApp() {
  return (
    <LangProvider>
      <SessionProvider>
        <div className="kista">
          <Header />
          <main className="k-main"><Gate /></main>
          <Footer />
        </div>
      </SessionProvider>
    </LangProvider>
  );
}

function Footer() {
  const { t } = useLang();
  return <footer className="k-footer">{t("disclaimer")}</footer>;
}

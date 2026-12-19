import { NavLink } from "react-router-dom";
import { useSession } from "../state/session";

export function Header() {
  const { info, apiKey, setApiKey } = useSession();
  return (
    <header className="header">
      <div className="header-brand">
        <span className="brand-name">Credit-risk PD</span>
        <span className="brand-tag">research prototype · not a lending decision</span>
      </div>
      <nav className="header-nav" aria-label="Main">
        <NavLink to="/" end>Assess applicant</NavLink>
        <NavLink to="/referrals">Referral queue</NavLink>
        <NavLink to="/dashboard">Analyst dashboard</NavLink>
      </nav>
      <div className="header-meta" data-testid="header-meta">
        <span>Model <strong data-testid="model-version">{info?.model_version ?? "…"}</strong></span>
        <span>{info ? `status ${info.status.replace(/_/g, " ")}` : ""}</span>
        <span>
          Data as of <strong>{info?.data_as_of.latest_issue_month ?? "…"}</strong>
          {info ? ` (retrieved ${info.data_as_of.retrieved})` : ""}
        </span>
        <label className="key-input">
          API key
          <input
            type="password"
            autoComplete="off"
            placeholder="for referrals and reports"
            value={apiKey ?? ""}
            onChange={(e) => setApiKey(e.target.value || null)}
            aria-label="API key"
          />
        </label>
      </div>
    </header>
  );
}

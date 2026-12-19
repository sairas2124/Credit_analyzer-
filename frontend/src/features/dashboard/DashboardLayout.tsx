import { NavLink, Outlet } from "react-router-dom";
import { KeyGate } from "../../components/KeyGate";

export const PAGES = [
  ["overview", "Overview"], ["dataset", "Dataset"], ["eda", "EDA"], ["performance", "Model performance"], ["comparison", "Model comparison"],
  ["calibration", "Calibration"], ["importance", "Feature importance & SHAP"], ["individual", "Individual prediction"], ["batch", "Batch prediction"],
  ["policy", "Policy simulator"], ["stability", "Stability & fairness"], ["portfolio", "Portfolio & scenarios"], ["monitoring", "Monitoring"],
] as const;

export function DashboardLayout() {
  return (
    <div className="dashboard">
      <nav className="side-nav" aria-label="Dashboard">
        {PAGES.map(([path, label]) => <NavLink key={path} to={`/dashboard/${path}`}>{label}</NavLink>)}
      </nav>
      <div className="dash-main"><KeyGate><Outlet /></KeyGate></div>
    </div>
  );
}

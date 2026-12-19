import type { ReactNode } from "react";
import { reportCsv, reportJson, type Row } from "../../api/reports";
import { ErrorBanner } from "../../components/ErrorBanner";
import { Skeleton } from "../../components/States";
import { useSession } from "../../state/session";
import { useLoad, type Load } from "../../state/useLoad";

export const useCsv = (name: string) => {
  const { apiKey } = useSession();
  return useLoad<Row[]>(() => reportCsv(name, apiKey), [name, apiKey], !!apiKey);
};
export const useJson = <T,>(name: string) => {
  const { apiKey } = useSession();
  return useLoad<T>(() => reportJson<T>(name, apiKey), [name, apiKey], !!apiKey);
};

/** Renders children only when every load has data; otherwise a skeleton or the error banner. */
export function Loaded({ loads, children }: { loads: Load<unknown>[]; children: () => ReactNode }) {
  const err = loads.find((l) => l.error)?.error ?? null;
  if (err) return <ErrorBanner error={err} />;
  if (loads.some((l) => l.loading || l.data === null)) return <Skeleton lines={6} />;
  return <>{children()}</>;
}

export const axisLabel = (value: string, angle = 0) => ({ value, angle, position: angle ? ("insideLeft" as const) : ("insideBottom" as const), offset: angle ? 10 : -4, style: { fill: "#5b6575", fontSize: 12, textAnchor: "middle" as const } });
export const CHART_MARGIN = { top: 8, right: 16, bottom: 24, left: 16 };
export const n = (v: unknown) => (typeof v === "number" ? v : Number(v));
export const MODEL_ORDER = ["xgb_monotone", "lightgbm", "scorecard", "xgb_unconstrained", "catboost", "hist_gradient_boosting", "random_forest", "decision_tree"];
export const ROLE: Record<string, string> = { xgb_monotone: "champion", lightgbm: "challenger", scorecard: "benchmark" };
export const modelLabel = (m: string) => (ROLE[m] ? `${m} (${ROLE[m]})` : m);

export function Page({ title, intro, children }: { title: string; intro?: ReactNode; children: ReactNode }) {
  return (
    <div className="dash-page">
      <h2>{title}</h2>
      {intro && <p className="muted page-intro">{intro}</p>}
      {children}
    </div>
  );
}
/** CSV booleans written by pandas ("True"/"False") or parsed ones. */
export const truthy = (v: unknown) => v === true || String(v).toLowerCase() === "true";

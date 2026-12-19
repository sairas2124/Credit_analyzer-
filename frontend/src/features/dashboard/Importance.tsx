import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../../api/client";
import { ChartCard } from "../../components/ChartCard";
import { ErrorBanner } from "../../components/ErrorBanner";
import { Badge, Skeleton } from "../../components/States";
import { ACCENT, fix } from "../../format";
import { useLoad } from "../../state/useLoad";
import { axisLabel, Loaded, Page, useCsv } from "./shared";

export function Importance() {
  const fi = useLoad(() => api.featureImportance(20), []);
  const dir = useCsv("tables/shap_direction_check.csv");
  return (
    <Page title="Feature importance and SHAP" intro="TreeSHAP on a stratified test sample (at most 10,000 rows). SHAP explains the model, not the world; correlated features share credit.">
      <ErrorBanner error={fi.error} />
      {fi.loading ? <Skeleton /> : fi.data && (
        <ChartCard title="The credit score dominates; recent credit-seeking and loan terms follow" source={fi.data.source}>
          <ResponsiveContainer width="100%" height={520}>
            <BarChart data={fi.data.features} layout="vertical" margin={{ top: 8, right: 24, bottom: 24, left: 220 }}>
              <CartesianGrid strokeDasharray="3 3" horizontal={false} />
              <XAxis type="number" tickFormatter={(v) => fix(v, 2)} label={axisLabel("Mean |SHAP| (log-odds)")} />
              <YAxis type="category" dataKey="label" width={210} tick={{ fontSize: 11 }} interval={0} />
              <Tooltip formatter={(v) => fix(v, 4)} />
              <Bar dataKey="mean_abs_shap" fill={ACCENT} name="mean |SHAP|" />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>
      )}
      <h3>Does each feature push in the expected direction?</h3>
      <Loaded loads={[dir]}>
        {() => (
          <table className="table small">
            <thead><tr><th>Feature</th><th>Expected sign</th><th>Monotone constraint</th><th>Spearman (value vs SHAP)</th><th>Agrees</th></tr></thead>
            <tbody>
              {[...dir.data!].sort((a, b) => Number(b.mean_abs_shap) - Number(a.mean_abs_shap)).slice(0, 30).map((r) => (
                <tr key={String(r.feature)}>
                  <td>{r.feature}</td><td>{String(r.expected_sign)}</td><td>{String(r.monotone_constraint)}</td><td>{fix(r.spearman_value_vs_shap)}</td>
                  <td>{r.agrees === false || r.agrees === "False" ? <Badge kind="warn">contrary: analyst review</Badge> : r.agrees === true || r.agrees === "True" ? "yes" : "no expectation"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Loaded>
    </Page>
  );
}

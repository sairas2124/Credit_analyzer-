import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartCard } from "../../components/ChartCard";
import { Badge } from "../../components/States";
import { ACCENT, fix, int, pct, SERIES } from "../../format";
import { useSession } from "../../state/session";
import { axisLabel, CHART_MARGIN, Loaded, n, Page, useCsv, truthy } from "./shared";

export function Stability() {
  const seg = useCsv("final_test_segments.csv");
  const psi = useCsv("tables/psi_features.csv");
  const fair = useCsv("policy_fairness.csv");
  const imp = useCsv("shap_importance.csv");
  const { info } = useSession();
  const psiT = (info?.monitoring_thresholds as any)?.psi as { warn: number; action: number } | undefined;
  return (
    <Page title="Stability and fairness" intro="No protected attributes exist in the data, so fairness cannot be measured and no fairness claim is made. Region (kept out of the model) and income fifth are audit groups only.">
      <Loaded loads={[seg, psi, fair, imp]}>
        {() => {
          const vint = seg.data!.filter((r) => r.model === "xgb_monotone" && r.dimension === "vintage").map((r) => ({ v: String(r.group), auc: n(r.auc), slope: n(r.cal_slope) }));
          const inputs = new Set(imp.data!.map((r) => String(r.feature)));
          const p = psi.data!.filter((r) => inputs.has(String(r.feature))).map((r) => ({ feature: String(r.feature), psi: n(r.psi_values_test) })).sort((a, b) => b.psi - a.psi).slice(0, 15);
          const tol = n(fair.data![0]?.tolerance);
          const f = fair.data!.map((r) => ({ g: `${r.dimension === "income_band" ? "income " : ""}${r.group}`, ratio: n(r.policy_approval_ratio_to_highest), flag: truthy(r.flag) }));
          return (
            <>
              <div className="two-col">
                <ChartCard title="Test AUC is steady across issue months, while the calibration slope drifts down" source="reports/final_test_segments.csv">
                  <ResponsiveContainer width="100%" height={280}>
                    <LineChart data={vint} margin={CHART_MARGIN}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis dataKey="v" label={axisLabel("Issue month (test)")} />
                      <YAxis domain={["auto", "auto"]} tickFormatter={(v) => fix(v, 2)} label={axisLabel("AUC / slope", -90)} />
                      <Tooltip formatter={(v) => fix(v, 3)} />
                      <Legend verticalAlign="top" height={30} />
                      <Line dataKey="auc" name="AUC" stroke={SERIES[0]} />
                      <Line dataKey="slope" name="calibration slope" stroke={SERIES[5]} strokeDasharray="5 3" />
                    </LineChart>
                  </ResponsiveContainer>
                </ChartCard>
                <ChartCard title="Feature drift is small for most inputs; dashed lines mark the warning and action levels" source="reports/tables/psi_features.csv (model inputs, values only, train vs test); levels from /model-info">
                  <ResponsiveContainer width="100%" height={280}>
                    <BarChart data={p} layout="vertical" margin={{ top: 8, right: 24, bottom: 24, left: 150 }}>
                      <CartesianGrid strokeDasharray="3 3" horizontal={false} />
                      <XAxis type="number" tickFormatter={(v) => fix(v, 2)} label={axisLabel("PSI")} />
                      <YAxis type="category" dataKey="feature" width={140} tick={{ fontSize: 11 }} interval={0} />
                      <Tooltip formatter={(v) => fix(v, 4)} />
                      {psiT && <ReferenceLine x={psiT.warn} stroke="#E69F00" strokeDasharray="4 4" label={{ value: `warn ${psiT.warn}`, fontSize: 10, position: "top" }} />}
                      {psiT && <ReferenceLine x={psiT.action} stroke="#D55E00" strokeDasharray="4 4" label={{ value: `action ${psiT.action}`, fontSize: 10, position: "top" }} />}
                      <Bar dataKey="psi" fill={ACCENT} />
                    </BarChart>
                  </ResponsiveContainer>
                </ChartCard>
              </div>
              <ChartCard title="Under the policy, the lowest income fifth falls below the approval-ratio heuristic; regions do not" source="reports/policy_fairness.csv">
                <ResponsiveContainer width="100%" height={280}>
                  <BarChart data={f} margin={{ ...CHART_MARGIN, bottom: 40 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="g" interval={0} angle={-15} textAnchor="end" height={50} />
                    <YAxis domain={[0, 1]} tickFormatter={(v) => fix(v, 1)} label={axisLabel("Approval ratio to highest group", -90)} />
                    <Tooltip formatter={(v) => fix(v, 2)} />
                    <ReferenceLine y={tol} stroke="#D55E00" strokeDasharray="4 4" label={{ value: `heuristic ${tol}`, position: "insideTopRight", fontSize: 11 }} />
                    <Bar dataKey="ratio">{f.map((d, i) => <Cell key={i} fill={d.flag ? "#D55E00" : ACCENT} />)}</Bar>
                  </BarChart>
                </ResponsiveContainer>
              </ChartCard>
              <table className="table small">
                <thead><tr><th>Dimension</th><th>Group</th><th>Loans</th><th>Approve</th><th>Refer</th><th>Decline</th><th>Bad rate approved [95%]</th><th>Ratio</th><th></th></tr></thead>
                <tbody>
                  {fair.data!.map((r, i) => (
                    <tr key={i}><td>{r.dimension}</td><td>{r.group}</td><td>{int(r.loans)}</td><td>{pct(r.approve_rate)}</td><td>{pct(r.refer_rate)}</td><td>{pct(r.decline_rate)}</td><td>{pct(r.bad_rate_approved, 2)} [{pct(r.bad_rate_approved_lo, 2)}, {pct(r.bad_rate_approved_hi, 2)}]</td><td>{fix(r.policy_approval_ratio_to_highest, 2)}</td><td>{truthy(r.flag) && <Badge kind="warn">below heuristic: disclosed, legal review</Badge>}</td></tr>
                  ))}
                </tbody>
              </table>
            </>
          );
        }}
      </Loaded>
    </Page>
  );
}

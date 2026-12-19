import { Bar, BarChart, CartesianGrid, ErrorBar, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartCard } from "../../components/ChartCard";
import { ACCENT, fix, pct, SERIES } from "../../format";
import { axisLabel, CHART_MARGIN, Loaded, MODEL_ORDER, modelLabel, n, Page, useCsv, truthy } from "./shared";

export function Comparison() {
  const met = useCsv("final_test_metrics.csv");
  const cmp = useCsv("final_test_comparisons.csv");
  const bt = useCsv("backtest_metrics.csv");
  return (
    <Page title="Model comparison" intro="Selection used a rule dated before results (out-of-time ranking, calibration, stability, fairness, business value), never accuracy.">
      <Loaded loads={[met, cmp, bt]}>
        {() => {
          const rows: any[] = [...met.data!].sort((a, b) => n(b.auc) - n(a.auc)).map((r) => ({ ...r, err: [n(r.auc) - n(r.auc_lo), n(r.auc_hi) - n(r.auc)] }));
          const windows = [...new Set(bt.data!.map((r) => String(r.window)))].sort();
          const btRows = windows.map((w) => Object.fromEntries([["window", w], ...bt.data!.filter((r) => r.window === w).map((r) => [String(r.model), n(r.auc)])]));
          const lo = Math.min(...rows.map((r) => n(r.auc_lo))) - 0.01;
          return (
            <>
              <ChartCard title="Champion, challenger and the other boosted models overlap; all beat the scorecard" source="reports/final_test_metrics.csv (95% bootstrap intervals)">
                <ResponsiveContainer width="100%" height={300}>
                  <BarChart data={rows} margin={{ ...CHART_MARGIN, bottom: 50 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="model" interval={0} angle={-20} textAnchor="end" height={70} tick={{ fontSize: 11 }} />
                    <YAxis domain={[Number(lo.toFixed(2)), "auto"]} tickFormatter={(v) => fix(v, 2)} label={axisLabel("Test AUC", -90)} />
                    <Tooltip formatter={(v) => fix(v, 3)} />
                    <Bar dataKey="auc" fill={ACCENT} name="AUC"><ErrorBar dataKey="err" stroke="#333" width={4} /></Bar>
                  </BarChart>
                </ResponsiveContainer>
              </ChartCard>
              <table className="table">
                <thead><tr><th>Model</th><th>Role</th><th>AUC [95%]</th><th>KS</th><th>Brier</th><th>ECE</th><th>Calibration slope [95%]</th><th>Approval at break-even</th></tr></thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={String(r.model)}><td>{r.model}</td><td>{r.role}</td><td>{fix(r.auc)} [{fix(r.auc_lo)}, {fix(r.auc_hi)}]</td><td>{fix(r.ks)}</td><td>{fix(r.brier, 4)}</td><td>{fix(r.ece, 4)}</td><td>{fix(r.cal_slope)} [{fix(r.cal_slope_lo)}, {fix(r.cal_slope_hi)}]</td><td>{pct(r.cutoff_approval_rate)}</td></tr>
                  ))}
                </tbody>
              </table>
              <h3>Paired differences (champion minus other)</h3>
              <table className="table">
                <thead><tr><th>Other</th><th>Metric</th><th>Difference [95%]</th><th>Reading</th></tr></thead>
                <tbody>
                  {cmp.data!.map((r, i) => (
                    <tr key={i}><td>{r.other}</td><td>{r.metric}</td><td>{fix(r.diff_champion_minus_other, 4)} [{fix(r.diff_lo, 4)}, {fix(r.diff_hi, 4)}]</td><td>{truthy(r.interval_spans_zero) ? "tie (interval spans zero)" : "difference"}</td></tr>
                  ))}
                </tbody>
              </table>
              <ChartCard title="Rolling-origin backtests: the scorecard ranks last in every window; the boosted models stay close together" source="reports/backtest_metrics.csv (before the test opening)">
                <ResponsiveContainer width="100%" height={300}>
                  <LineChart data={btRows} margin={CHART_MARGIN}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="window" label={axisLabel("Backtest window")} />
                    <YAxis domain={["auto", "auto"]} tickFormatter={(v) => fix(v, 2)} label={axisLabel("AUC", -90)} />
                    <Tooltip formatter={(v) => fix(v, 3)} />
                    <Legend verticalAlign="top" height={30} />
                    {MODEL_ORDER.filter((m) => m in (btRows[0] ?? {})).map((m, i) => (
                      <Line key={m} dataKey={m} name={modelLabel(m)} stroke={SERIES[i % SERIES.length]} strokeWidth={m === "xgb_monotone" ? 2.5 : 1.2} />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              </ChartCard>
            </>
          );
        }}
      </Loaded>
    </Page>
  );
}

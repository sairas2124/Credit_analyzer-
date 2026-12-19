import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartCard } from "../../components/ChartCard";
import { EmptyState, HypotheticalBadge, Stat } from "../../components/States";
import { fix, humanize, int, pct, pctAxis, SERIES, usd } from "../../format";
import { axisLabel, CHART_MARGIN, Loaded, n, Page, useCsv } from "./shared";

/** Shown only when extension_plan.csv marks the module implemented or validated. */
export function moduleReady(plan: Record<string, unknown>[], module: string): { ok: boolean; status: string } {
  const row = plan.find((r) => r.module === module);
  const status = String(row?.status ?? "not in extension_plan.csv");
  return { ok: /^(implemented|validated)/.test(status), status };
}

export function Portfolio() {
  const plan = useCsv("extension_plan.csv");
  const sum = useCsv("portfolio_summary.csv");
  const conc = useCsv("concentration.csv");
  const loss = useCsv("loss_distribution.csv");
  const scen = useCsv("scenario_results.csv");
  return (
    <Page title="Portfolio and scenarios" intro="Portfolio statistics on the test book from saved reports. Expected loss is not a provision; realised loss on test was not run.">
      <Loaded loads={[plan]}>
        {() => {
          const port = moduleReady(plan.data!, "portfolio_analytics");
          const stress = moduleReady(plan.data!, "stress_scenarios");
          if (!port.ok) return <EmptyState title="Portfolio view unavailable.">extension_plan.csv status for portfolio_analytics: {port.status}</EmptyState>;
          return (
            <Loaded loads={[sum, conc, loss, scen]}>
              {() => {
                const books = sum.data!;
                const sc = scen.data!.filter((r) => r.segment_dimension === "all");
                return (
                  <>
                    <div className="stats">
                      {books.map((b) => (
                        <Stat key={String(b.book)} label={`Expected loss rate: ${humanize(String(b.book))}`} value={pct(b.expected_loss_rate, 2)} hint={`${int(b.loans)} loans · exposure ${usd(b.exposure)} · mean PD ${pct(b.mean_pd, 2)}`} />
                      ))}
                    </div>
                    <h3>Loss distribution (one-factor simulation)</h3>
                    <table className="table small">
                      <thead><tr><th>Book</th><th>ρ (source)</th><th>EL rate</th><th>p95</th><th>p99</th><th>p99.9</th><th>Note</th></tr></thead>
                      <tbody>{loss.data!.map((r, i) => <tr key={i}><td>{r.book}</td><td>{fix(r.rho, 4)} ({r.rho_source})</td><td>{pct(r.expected_loss_rate_analytic, 2)}</td><td>{pct(r.loss_rate_p95, 2)}</td><td>{pct(r.loss_rate_p99, 2)}</td><td>{pct(r["loss_rate_p99.9"], 2)}</td><td className="small">{r.note}</td></tr>)}</tbody>
                    </table>
                    <h3>Concentration</h3>
                    <table className="table small">
                      <thead><tr><th>Book</th><th>Dimension</th><th>Segments</th><th>Exposure share of the largest segments</th><th>HHI exposure</th><th>HHI if equal split</th></tr></thead>
                      <tbody>{conc.data!.map((r, i) => <tr key={i}><td>{r.book}</td><td>{r.dimension}</td><td>{r.segments}</td><td>{pct(r.top_n_exposure_share)} (top {r.top_n})</td><td>{fix(r.hhi_exposure, 3)}</td><td>{fix(r.hhi_equal_split, 3)}</td></tr>)}</tbody>
                    </table>
                    {stress.ok ? (
                      <ChartCard hypothetical title="Under the hypothetical scenarios, approvals fall sharply as feature shocks deepen" source="reports/scenario_results.csv (feature shocks on frozen test features; not a forecast)" note={<><HypotheticalBadge /> Scenarios are unanchored and labelled hypothetical in configs/scenario_definitions.yaml.</>}>
                        <ResponsiveContainer width="100%" height={280}>
                          <BarChart data={sc.map((r) => ({ s: String(r.scenario), approve: n(r.approval_rate), refer: n(r.refer_rate), decline: n(r.decline_rate) }))} margin={CHART_MARGIN}>
                            <CartesianGrid strokeDasharray="3 3" vertical={false} />
                            <XAxis dataKey="s" label={axisLabel("Hypothetical scenario")} />
                            <YAxis tickFormatter={pctAxis} domain={[0, 1]} label={axisLabel("Share of applicants", -90)} />
                            <Tooltip formatter={(v) => pct(v)} />
                            <Legend verticalAlign="top" height={30} />
                            <Bar dataKey="approve" stackId="a" fill={SERIES[2]} name="approve" />
                            <Bar dataKey="refer" stackId="a" fill={SERIES[1]} name="refer" />
                            <Bar dataKey="decline" stackId="a" fill={SERIES[5]} name="decline" />
                          </BarChart>
                        </ResponsiveContainer>
                      </ChartCard>
                    ) : <EmptyState title="Scenario view unavailable.">stress_scenarios status: {stress.status}</EmptyState>}
                  </>
                );
              }}
            </Loaded>
          );
        }}
      </Loaded>
    </Page>
  );
}

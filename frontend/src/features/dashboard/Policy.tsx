import { useEffect, useState } from "react";
import { CartesianGrid, ComposedChart, Legend, Line, ReferenceDot, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, ApiError, type PolicySimulation } from "../../api/client";
import { ChartCard } from "../../components/ChartCard";
import { ErrorBanner } from "../../components/ErrorBanner";
import { KeyGate } from "../../components/KeyGate";
import { HypotheticalBadge, Skeleton, Stat } from "../../components/States";
import { fix, int, pct, pctAxis, SERIES, usd } from "../../format";
import { useSession } from "../../state/session";
import { axisLabel, CHART_MARGIN, Loaded, n, Page, useCsv, truthy } from "./shared";

export function Policy() {
  const { apiKey } = useSession();
  const grid = useCsv("dashboard/cutoff_grid.csv");
  const tradeoff = useCsv("policy_tradeoff.csv");
  const [idx, setIdx] = useState<number | null>(null);
  const [sim, setSim] = useState<PolicySimulation | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const cutoffs = (grid.data ?? []).map((r) => n(r.cutoff_pd));
  useEffect(() => {
    if (grid.data && idx === null) setIdx(Math.max(0, grid.data.findIndex((r) => truthy(r.is_break_even))));
  }, [grid.data, idx]);
  useEffect(() => {
    if (idx === null || !cutoffs.length) return;
    let live = true;
    api.simulateCutoff(cutoffs[idx], apiKey).then((s) => live && (setSim(s), setErr(null)), (e) => live && setErr(e));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [idx, apiKey, grid.data]);
  return (
    <KeyGate>
      <Page title="Policy simulator" intro={<>Each cut-off was evaluated on the frozen test set and saved; the slider fetches /policy/simulate for the chosen point. Expected profit uses a margin that is an assumption <HypotheticalBadge text="assumption" /> and a flat LGD.</>}>
        <Loaded loads={[grid, tradeoff]}>
          {() => {
            const g = grid.data!.map((r) => ({ cut: n(r.cutoff_pd), approval: n(r.approval_rate), bad: n(r.bad_rate_approved), caught: n(r.defaults_caught_share), profit: n(r.expected_profit_per_usd_exposure) }));
            return (
              <>
                <label className="slider">
                  PD cut-off (approve at or below): <strong>{idx !== null ? pct(cutoffs[idx], 2) : "…"}</strong>
                  <input type="range" min={0} max={cutoffs.length - 1} step={1} value={idx ?? 0} onChange={(e) => setIdx(Number(e.target.value))} aria-label="PD cut-off" />
                </label>
                <ErrorBanner error={err} />
                {!sim ? <Skeleton lines={2} /> : (
                  <div className="stats" data-testid="policy-stats">
                    <Stat label="Approval rate" value={pct(sim.approval_rate)} hint={`${int(sim.approved_loans)} loans`} />
                    <Stat label="Bad rate among approved" value={pct(sim.bad_rate_approved, 2)} hint={`[${pct(sim.bad_rate_lo, 2)}, ${pct(sim.bad_rate_hi, 2)}]`} />
                    <Stat label="Expected profit (test)" value={usd(sim.expected_profit_usd)} hint={`${fix(100 * n(sim.expected_profit_per_usd_exposure), 2)} per 100 USD of exposure`} />
                    <Stat label="Share of defaults caught" value={pct(sim.defaults_caught_share)} hint="defaults above the cut-off" />
                  </div>
                )}
                {sim && <p className="muted small">{sim.label}. Policy in use approves at PD ≤ {pct(sim.approve_pd_max_in_use, 2)}.</p>}
                <ChartCard title="Raising the cut-off approves more loans, but each extra approval carries more risk" source="reports/dashboard/cutoff_grid.csv">
                  <ResponsiveContainer width="100%" height={320}>
                    <ComposedChart data={g} margin={CHART_MARGIN}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis dataKey="cut" type="number" domain={["dataMin", "dataMax"]} tickFormatter={(v) => pct(v, 1)} label={axisLabel("PD cut-off")} />
                      <YAxis yAxisId="l" tickFormatter={pctAxis} label={axisLabel("Share of applicants or defaults", -90)} />
                      <YAxis yAxisId="r" orientation="right" tickFormatter={(v) => pct(v, 1)} />
                      <Tooltip formatter={(v) => pct(v, 2)} labelFormatter={(v) => `cut-off ${pct(v, 2)}`} />
                      <Legend verticalAlign="top" height={30} />
                      <Line yAxisId="l" dataKey="approval" name="approval rate" stroke={SERIES[0]} />
                      <Line yAxisId="l" dataKey="caught" name="share of defaults caught" stroke={SERIES[2]} />
                      <Line yAxisId="r" dataKey="bad" name="bad rate among approved (right axis)" stroke={SERIES[5]} strokeDasharray="5 3" />
                      {idx !== null && <ReferenceDot yAxisId="l" x={cutoffs[idx]} y={g[idx].approval} r={6} fill={SERIES[0]} stroke="#fff" />}
                    </ComposedChart>
                  </ResponsiveContainer>
                </ChartCard>
                <h3>Full policy (PD cut-off plus affordability, out-of-distribution and missing-input referrals) by margin of safety</h3>
                <table className="table">
                  <thead><tr><th>Margin of safety</th><th>Approve PD ≤</th><th>Approve</th><th>Refer</th><th>Decline</th><th>Bad rate among approved [95%]</th><th>Chosen before test</th></tr></thead>
                  <tbody>
                    {tradeoff.data!.map((r) => (
                      <tr key={String(r.margin_of_safety)} className={truthy(r.chosen_before_test) ? "selected" : ""}><td>{r.margin_of_safety}</td><td>{pct(r.approve_pd_max, 2)}</td><td>{pct(r.approval_rate)}</td><td>{pct(r.refer_rate)}</td><td>{pct(r.decline_rate)}</td><td>{pct(r.bad_rate_approved, 2)} [{pct(r.bad_rate_approved_lo, 2)}, {pct(r.bad_rate_approved_hi, 2)}]</td><td>{truthy(r.chosen_before_test) ? "yes" : ""}</td></tr>
                    ))}
                  </tbody>
                </table>
              </>
            );
          }}
        </Loaded>
      </Page>
    </KeyGate>
  );
}

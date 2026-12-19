import { CartesianGrid, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartCard } from "../../components/ChartCard";
import { Badge, EmptyState } from "../../components/States";
import { fix, SERIES } from "../../format";
import { useSession } from "../../state/session";
import { axisLabel, CHART_MARGIN, Loaded, n, Page, useCsv } from "./shared";

export function Monitoring() {
  const mon = useCsv("monitoring_demo.csv");
  const { info } = useSession();
  const cs = (info?.monitoring_thresholds as any)?.calibration_slope as { warn_outside: [number, number]; action_outside: [number, number] } | undefined;
  return (
    <Page title="Monitoring" intro="Monitoring is a core Phase 10 deliverable (docs/monitoring.md), not an extension module. Each matured test month is treated as one monitoring period. Nothing retrains or redeploys automatically; an alarm proposes a rung of the action ladder and a human decides.">
      <Loaded loads={[mon]}>
        {() => {
          const rows = mon.data!;
          if (!rows.length) return <EmptyState title="Monitoring view unavailable: reports/monitoring_demo.csv is empty." />;
          const periods = [...new Set(rows.map((r) => String(r.period)))];
          const signals = [...new Set(rows.map((r) => String(r.signal)))];
          const worst = (p: string, s: string) => {
            const lv = rows.filter((r) => r.period === p && r.signal === s).map((r) => String(r.level));
            return lv.includes("action") ? "action" : lv.includes("warning") ? "warning" : lv[0] ?? "—";
          };
          const slope = rows.filter((r) => r.signal === "calibration").map((r) => ({ p: String(r.period), v: n(r.value) }));
          return (
            <>
              <table className="table monitor-grid" data-testid="monitor-grid">
                <thead><tr><th>Signal</th>{periods.map((p) => <th key={p}>{p}</th>)}</tr></thead>
                <tbody>
                  {signals.map((s) => (
                    <tr key={s}><th>{s}</th>{periods.map((p) => { const l = worst(p, s); return <td key={p}><Badge kind={l === "action" ? "danger" : l === "warning" ? "warn" : l === "ok" ? "ok" : "neutral"}>{l}</Badge></td>; })}</tr>
                  ))}
                </tbody>
              </table>
              {slope.length > 0 && (
                <ChartCard title="The calibration slope leaves the no-warning band (green) and drifts down through the warning zone (amber)" source="reports/monitoring_demo.csv; band from /model-info monitoring_thresholds">
                  <ResponsiveContainer width="100%" height={260}>
                    <LineChart data={slope} margin={CHART_MARGIN}>
                      <CartesianGrid strokeDasharray="3 3" />
                      {cs && <ReferenceArea y1={cs.action_outside[0]} y2={cs.warn_outside[0]} fill="#E69F00" fillOpacity={0.12} ifOverflow="extendDomain" label={{ value: "warning zone", position: "insideBottomLeft", fontSize: 11 }} />}
                      {cs && <ReferenceArea y1={cs.warn_outside[0]} y2={cs.warn_outside[1]} fill="#009E73" fillOpacity={0.1} ifOverflow="extendDomain" label={{ value: "no warning", position: "insideTopLeft", fontSize: 11 }} />}
                      <XAxis dataKey="p" label={axisLabel("Issue month")} />
                      <YAxis domain={["auto", "auto"]} tickFormatter={(v) => fix(v, 2)} label={axisLabel("Calibration slope", -90)} />
                      <Tooltip formatter={(v) => fix(v, 3)} />
                      <Line dataKey="v" name="slope" stroke={SERIES[5]} />
                    </LineChart>
                  </ResponsiveContainer>
                </ChartCard>
              )}
              <h3>Metric detail</h3>
              <table className="table small">
                <thead><tr><th>Period</th><th>Signal</th><th>Metric</th><th>Value</th><th>Level</th><th>Proposed action</th></tr></thead>
                <tbody>{rows.filter((r) => r.level !== "ok").map((r, i) => <tr key={i}><td>{r.period}</td><td>{r.signal}</td><td className="small">{r.metric}</td><td>{fix(r.value, 4)}</td><td>{r.level}</td><td>{r.proposed_action}</td></tr>)}</tbody>
              </table>
            </>
          );
        }}
      </Loaded>
    </Page>
  );
}

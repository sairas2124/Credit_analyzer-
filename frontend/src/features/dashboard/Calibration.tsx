import { useState } from "react";
import { CartesianGrid, ComposedChart, ErrorBar, Legend, Line, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from "recharts";
import { ChartCard } from "../../components/ChartCard";
import { ACCENT, fix, int, pct, pctAxis, SERIES } from "../../format";
import { axisLabel, CHART_MARGIN, Loaded, MODEL_ORDER, modelLabel, Page, useCsv, useJson } from "./shared";

type Bin = { bin: number; loans: number; defaults: number; mean_pd: number; observed: number; observed_lo: number; observed_hi: number };
type Rel = { overall: Record<string, Bin[]>; by_stratum: Record<string, Record<string, Bin[]>> };

function Reliability({ series, max }: { series: { name: string; bins: Bin[]; color: string }[]; max: number }) {
  return (
    <ResponsiveContainer width="100%" height={320}>
      <ComposedChart margin={CHART_MARGIN}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis type="number" dataKey="x" domain={[0, max]} tickFormatter={pctAxis} label={axisLabel("Mean predicted PD (bin)")} />
        <YAxis type="number" dataKey="y" domain={[0, max]} tickFormatter={pctAxis} label={axisLabel("Observed default rate", -90)} />
        <Tooltip formatter={(v) => pct(v, 2)} />
        <Legend verticalAlign="top" height={30} />
        <Line data={[{ x: 0, y: 0 }, { x: max, y: max }]} dataKey="y" stroke="#bbb" strokeDasharray="4 4" dot={false} name="perfect calibration" />
        {series.map((s) => (
          <Scatter key={s.name} name={s.name} fill={s.color} line={{ stroke: s.color }} data={s.bins.map((b) => ({ x: b.mean_pd, y: b.observed, err: [b.observed - b.observed_lo, b.observed_hi - b.observed] }))}>
            <ErrorBar dataKey="err" direction="y" stroke={s.color} width={3} />
          </Scatter>
        ))}
      </ComposedChart>
    </ResponsiveContainer>
  );
}

export function Calibration() {
  const rel = useJson<Rel>("dashboard/reliability_test.json");
  const seg = useCsv("final_test_segments.csv");
  const [model, setModel] = useState("xgb_monotone");
  const [dim, setDim] = useState("term_stratum");
  return (
    <Page title="Calibration" intro="Ten equal-frequency bins on the test set with 95% Wilson intervals. Strata are assessed for the champion; vintage is assessed, never fitted.">
      <Loaded loads={[rel, seg]}>
        {() => {
          const r = rel.data!;
          const max = (bins: Bin[]) => Math.max(...bins.map((b) => Math.max(b.mean_pd, b.observed_hi))) * 1.05;
          const strata = Object.entries(r.by_stratum[dim] ?? {});
          const slopes = seg.data!.filter((x) => x.model === "xgb_monotone");
          return (
            <>
              <div className="two-col">
                <ChartCard title="At the riskiest bins the model over-predicts: points fall below the diagonal" source="reports/dashboard/reliability_test.json">
                  <label className="inline-select">Model{" "}
                    <select value={model} onChange={(e) => setModel(e.target.value)}>{MODEL_ORDER.filter((m) => m in r.overall).map((m) => <option key={m} value={m}>{modelLabel(m)}</option>)}</select>
                  </label>
                  <Reliability series={[{ name: modelLabel(model), bins: r.overall[model], color: ACCENT }]} max={max(r.overall[model])} />
                </ChartCard>
                <ChartCard title="Calibration by stratum (champion): each stratum shown, good or bad" source="reports/dashboard/reliability_test.json">
                  <label className="inline-select">Stratum{" "}
                    <select value={dim} onChange={(e) => setDim(e.target.value)}>
                      <option value="term_stratum">product (term)</option><option value="census_region">region (audit only)</option><option value="vintage">vintage</option>
                    </select>
                  </label>
                  <Reliability series={strata.map(([k, bins], i) => ({ name: k, bins, color: SERIES[i % SERIES.length] }))} max={Math.max(...strata.map(([, b]) => max(b)))} />
                </ChartCard>
              </div>
              <h3>Champion slope and ECE by segment (test)</h3>
              <table className="table">
                <thead><tr><th>Dimension</th><th>Group</th><th>Loans</th><th>Defaults</th><th>Mean PD</th><th>Observed</th><th>ECE</th><th>Slope</th></tr></thead>
                <tbody>
                  {slopes.map((x, i) => (
                    <tr key={i}><td>{x.dimension}</td><td>{x.group}</td><td>{int(x.loans)}</td><td>{int(x.defaults)}</td><td>{pct(x.mean_pd, 2)}</td><td>{pct(x.observed_rate, 2)}</td><td>{fix(x.ece, 4)}</td><td>{fix(x.cal_slope)}</td></tr>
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

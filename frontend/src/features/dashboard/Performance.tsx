import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartCard } from "../../components/ChartCard";
import { fix, int, pct, SERIES } from "../../format";
import { axisLabel, CHART_MARGIN, Loaded, MODEL_ORDER, modelLabel, Page, useJson } from "./shared";

type Curves = { meta: { break_even_pd: number; confusion_rule: string }; models: Record<string, { fpr: number[]; tpr: number[]; recall: number[]; precision: number[]; confusion_at_break_even: { tn: number; fp: number; fn: number; tp: number; recall_of_defaults: number; precision: number }; loans: number; defaults: number }> };

export function Performance() {
  const c = useJson<Curves>("dashboard/curves_test.json");
  const [shown, setShown] = useState<string[]>(["xgb_monotone", "lightgbm", "scorecard"]);
  return (
    <Page title="Model performance" intro="Test set, every model scored once at the single opening. Points are taken at PD quantiles; nothing is re-scored in the browser.">
      <Loaded loads={[c]}>
        {() => {
          const models = MODEL_ORDER.filter((m) => m in c.data!.models);
          const roc = (m: string) => c.data!.models[m].fpr.map((x, i) => ({ x, y: c.data!.models[m].tpr[i] }));
          const pr = (m: string) => c.data!.models[m].recall.map((x, i) => ({ x, y: c.data!.models[m].precision[i] }));
          const toggle = (m: string) => setShown((s) => (s.includes(m) ? s.filter((x) => x !== m) : [...s, m]));
          const chart = (title: string, data: (m: string) => { x: number; y: number }[], xl: string, yl: string, diag: boolean) => (
            <ChartCard title={title} source="reports/dashboard/curves_test.json (from test_predictions.parquet)">
              <ResponsiveContainer width="100%" height={300}>
                <LineChart margin={CHART_MARGIN}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis type="number" dataKey="x" domain={[0, 1]} tickFormatter={(v) => fix(v, 1)} label={axisLabel(xl)} />
                  <YAxis type="number" dataKey="y" domain={[0, diag ? 1 : "auto"]} tickFormatter={(v) => fix(v, 2)} label={axisLabel(yl, -90)} />
                  <Tooltip formatter={(v) => fix(v, 3)} labelFormatter={(v) => `${xl} ${fix(v, 3)}`} />
                  <Legend verticalAlign="top" height={30} />
                  {diag && <Line data={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} dataKey="y" stroke="#bbb" strokeDasharray="4 4" dot={false} name="random" legendType="none" />}
                  {shown.map((m) => (
                    <Line key={m} data={data(m)} dataKey="y" name={modelLabel(m)} stroke={SERIES[MODEL_ORDER.indexOf(m) % SERIES.length]} dot={false} strokeWidth={m === "xgb_monotone" ? 2.5 : 1.5} />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </ChartCard>
          );
          return (
            <>
              <div className="chips" role="group" aria-label="Models shown">
                {models.map((m) => (
                  <label key={m} className="chip"><input type="checkbox" checked={shown.includes(m)} onChange={() => toggle(m)} /> {modelLabel(m)}</label>
                ))}
              </div>
              <div className="two-col">
                {chart("Gradient-boosted models rank defaults better than the scorecard (ROC)", roc, "False positive rate", "True positive rate (recall)", true)}
                {chart("Precision stays low at every recall level: defaults are rare (about 4%)", pr, "Recall of defaults", "Precision", false)}
              </div>
              <h3>Confusion matrices at break-even ({c.data!.meta.confusion_rule})</h3>
              <div className="cm-grid">
                {shown.map((m) => {
                  const x = c.data!.models[m].confusion_at_break_even;
                  return (
                    <div className="card cm" key={m}>
                      <h4>{modelLabel(m)}</h4>
                      <table className="table cm-table">
                        <thead><tr><th></th><th>Predicted good</th><th>Predicted default</th></tr></thead>
                        <tbody>
                          <tr><th>Actual good</th><td>{int(x.tn)}</td><td>{int(x.fp)}</td></tr>
                          <tr><th>Actual default</th><td>{int(x.fn)}</td><td>{int(x.tp)}</td></tr>
                        </tbody>
                      </table>
                      <p className="small muted">Recall of defaults {pct(x.recall_of_defaults)} · precision {pct(x.precision)}. Accuracy is not used for selection.</p>
                    </div>
                  );
                })}
              </div>
            </>
          );
        }}
      </Loaded>
    </Page>
  );
}

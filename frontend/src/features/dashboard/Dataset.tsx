import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartCard } from "../../components/ChartCard";
import { ACCENT, int, pct } from "../../format";
import { axisLabel, CHART_MARGIN, Loaded, Page, useCsv, useJson } from "./shared";

export function Dataset() {
  const splits = useCsv("split_summary.csv");
  const eda = useJson<{ rows: number; defaults: number; features: number; loans_by_year: Record<string, number> }>("tables/eda_overview.json");
  return (
    <Page title="Dataset" intro="LendingClub accepted loans 2007-2018 (Hugging Face mirror). Only approved, funded loans are observed. Splits are out-of-time, with gap months between them.">
      <Loaded loads={[splits, eda]}>
        {() => {
          const s = splits.data!.filter((r) => r.scheme === "out_of_time");
          const years = Object.entries(eda.data!.loans_by_year).map(([year, loans]) => ({ year, loans }));
          return (
            <>
              <table className="table">
                <thead><tr><th>Split</th><th>Issue months</th><th>Loans</th><th>Defaults</th><th>Default rate [95%]</th></tr></thead>
                <tbody>
                  {s.map((r) => (
                    <tr key={String(r.split)}><td>{r.split}</td><td>{r.first_issue_month} to {r.last_issue_month}</td><td>{int(r.loans)}</td><td>{int(r.defaults)}</td><td>{pct(r.default_rate, 2)} [{pct(r.rate_ci95_low, 2)}, {pct(r.rate_ci95_high, 2)}]</td></tr>
                  ))}
                </tbody>
              </table>
              <ChartCard title="Training data is concentrated in 2014-2016: those three years hold most training loans" source="reports/tables/eda_overview.json (train split)">
                <ResponsiveContainer width="100%" height={260}>
                  <BarChart data={years} margin={CHART_MARGIN}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="year" label={axisLabel("Issue year")} />
                    <YAxis tickFormatter={(v) => `${v / 1000}k`} label={axisLabel("Loans", -90)} />
                    <Tooltip formatter={(v) => int(v)} />
                    <Bar dataKey="loans" fill={ACCENT} name="Loans" />
                  </BarChart>
                </ResponsiveContainer>
              </ChartCard>
            </>
          );
        }}
      </Loaded>
    </Page>
  );
}

import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ErrorBar, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartCard } from "../../components/ChartCard";
import { ACCENT, int, pct, pctAxis1 } from "../../format";
import { axisLabel, CHART_MARGIN, Loaded, n, Page, useCsv } from "./shared";

export function Eda() {
  const month = useCsv("tables/target_by_issue_month.csv");
  const cat = useCsv("tables/eda_default_by_category.csv");
  const band = useCsv("tables/eda_default_by_band.csv");
  const [feature, setFeature] = useState("fico_range_low");
  return (
    <Page title="Exploratory analysis" intro="Training-split default rates (12-month target) with 95% Wilson intervals.">
      <Loaded loads={[month, cat, band]}>
        {() => {
          const m = month.data!.filter((r) => n(r.loans) >= 500).map((r) => ({ month: r.issue_month, rate: n(r.default_rate_12m), loans: n(r.loans) }));
          const all = [...band.data!, ...cat.data!];
          const features = [...new Set(all.map((r) => String(r.feature)))].sort();
          const rows = all.filter((r) => r.feature === feature).map((r) => ({ level: String(r.band ?? r.level), rate: n(r.default_rate), err: [n(r.default_rate) - n(r.ci_low), n(r.ci_high) - n(r.default_rate)], loans: n(r.loans) }));
          return (
            <>
              <ChartCard title="The 12-month default rate varies by issue month; months with under 500 loans are hidden" source="reports/tables/target_by_issue_month.csv">
                <ResponsiveContainer width="100%" height={260}>
                  <LineChart data={m} margin={CHART_MARGIN}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="month" minTickGap={40} label={axisLabel("Issue month")} />
                    <YAxis tickFormatter={pctAxis1} label={axisLabel("12-month default rate", -90)} />
                    <Tooltip formatter={(v, k) => (k === "rate" ? pct(v, 2) : int(v))} />
                    <Line dataKey="rate" stroke={ACCENT} dot={false} name="rate" />
                  </LineChart>
                </ResponsiveContainer>
              </ChartCard>
              <ChartCard title={`Default rate by ${feature}: bars show 95% intervals`} source="reports/tables/eda_default_by_band.csv, eda_default_by_category.csv">
                <label className="inline-select">Feature{" "}
                  <select value={feature} onChange={(e) => setFeature(e.target.value)}>{features.map((f) => <option key={f}>{f}</option>)}</select>
                </label>
                <ResponsiveContainer width="100%" height={280}>
                  <BarChart data={rows} margin={{ ...CHART_MARGIN, bottom: 40 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="level" interval={0} angle={-20} textAnchor="end" height={60} tick={{ fontSize: 11 }} />
                    <YAxis tickFormatter={pctAxis1} label={axisLabel("Default rate", -90)} />
                    <Tooltip formatter={(v, k) => (k === "rate" ? pct(v, 2) : String(v))} />
                    <Bar dataKey="rate" fill={ACCENT} name="rate"><ErrorBar dataKey="err" stroke="#333" width={4} /></Bar>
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

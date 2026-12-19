import { HypotheticalBadge, Stat } from "../../components/States";
import { fix, int, pct } from "../../format";
import { useSession } from "../../state/session";
import { Loaded, Page, useCsv, useJson, truthy } from "./shared";

type FinalTest = { loans: number; defaults: number; default_rate: number; champion: string; challenger: string; benchmark: string; break_even_pd: number; margin_of_safety: number; champion_metrics: Record<string, number> };

export function Overview() {
  const { info } = useSession();
  const ft = useJson<FinalTest>("final_test.json");
  const pol = useCsv("policy_tradeoff.csv");
  return (
    <Page title="Overview" intro="Headline results on the test set (2017-10 to 2018-03), opened once. Intervals are 95% bootstrap.">
      <Loaded loads={[ft, pol]}>
        {() => {
          const f = ft.data!;
          const m = f.champion_metrics;
          const chosen = pol.data!.find((r) => truthy(r.chosen_before_test))!;
          return (
            <>
              <div className="stats">
                <Stat label="Test loans / defaults" value={`${int(f.loans)} / ${int(f.defaults)}`} hint={`default rate ${pct(f.default_rate, 2)}`} />
                <Stat label={`Champion AUC (${f.champion})`} value={fix(m.auc, 3)} hint={`[${fix(m.auc_lo, 3)}, ${fix(m.auc_hi, 3)}]`} />
                <Stat label="KS" value={fix(m.ks, 3)} hint={`[${fix(m.ks_lo, 3)}, ${fix(m.ks_hi, 3)}]`} />
                <Stat label="Calibration slope" value={fix(m.cal_slope, 3)} hint={<>[{fix(m.cal_slope_lo, 3)}, {fix(m.cal_slope_hi, 3)}]: below the target range</>} />
              </div>
              <div className="stats">
                <Stat label="Break-even PD" value={pct(f.break_even_pd, 2)} hint={<>margin <HypotheticalBadge text="assumption" /></>} />
                <Stat label="Approve / refer / decline" value={`${pct(chosen.approval_rate)} / ${pct(chosen.refer_rate)} / ${pct(chosen.decline_rate)}`} hint={`margin of safety ${chosen.margin_of_safety}, set before the test`} />
                <Stat label="Bad rate among approved" value={pct(chosen.bad_rate_approved, 2)} hint={`[${pct(chosen.bad_rate_approved_lo, 2)}, ${pct(chosen.bad_rate_approved_hi, 2)}]`} />
                <Stat label="Benchmark / challenger" value={`${f.benchmark} / ${f.challenger}`} />
              </div>
              {info && (
                <div className="card">
                  <h3>Known weaknesses (from /model-info)</h3>
                  <ul>{info.known_weaknesses.map((w) => <li key={w}>{w}</li>)}</ul>
                  <p className="muted small">Validation: {info.validation}. Compliance claim: {info.compliance_claim}. PD interval: {info.pd_interval}.</p>
                </div>
              )}
            </>
          );
        }}
      </Loaded>
    </Page>
  );
}

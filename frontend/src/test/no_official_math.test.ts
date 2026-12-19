/** Static guard: React code formats and plots; it never derives the official PD, score, band,
 * decision, affordability status, SICR flag or referral route. Fails if source code compares a PD
 * or score with a threshold, or assigns one of those official fields. */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const ROOT = join(__dirname, "..");
const files = (d: string): string[] =>
  readdirSync(d).flatMap((f) => {
    const p = join(d, f);
    if (statSync(p).isDirectory()) return f === "test" ? [] : files(p);
    return /\.(ts|tsx)$/.test(f) && !/\.test\./.test(f) && !f.endsWith(".d.ts") ? [p] : [];
  });

const FORBIDDEN: [RegExp, string][] = [
  [/\b(pd|pd_cal|pd_raw|score)\s*[<>]=?\s*[\w.(]/, "compares a PD or score with a threshold"],
  [/[\w.)\]]\s*[<>]=?\s*\b(\w+\.)?(pd|score)\b(?!_)/, "compares a threshold with a PD or score"],
  [/\b(decision|band|affordability_status|sicr_flag|referral_reason|committee_queue)\s*[:=]\s*["'`]/, "assigns an official field"],
  [/\b(break_even_pd|approve_pd_max|bands_pd_from)\b\s*[*/+<>-]/, "uses a policy threshold in arithmetic or a comparison"],
  [/Math\.(exp|log)\(/, "transforms log-odds into a probability"],
];

describe("React computes nothing official", () => {
  for (const f of files(ROOT)) {
    it(f.replace(ROOT, "src"), () => {
      const src = readFileSync(f, "utf8");
      for (const [re, why] of FORBIDDEN) expect(re.test(src), `${why}: ${src.match(re)?.[0]}`).toBe(false);
    });
  }
});

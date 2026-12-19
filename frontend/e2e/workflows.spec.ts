/** Full workflows against the running Compose stack. Golden-record tests need data/processed/
 * golden_records.json (real rows, never committed) and skip with a reason in a clone without it. */
import { expect, test } from "@playwright/test";
import { assessViaForm, golden, setKey } from "./helpers";

const G = golden();
const needsGold = () => test.skip(G.length === 0, "golden records not built (python -m src.bundle); data/ is never committed");

test.describe("API versus screen consistency on the golden records", () => {
  test("PD, score and decision on screen equal the API response for every golden record", async ({ page, request }) => {
    needsGold();
    expect(G.length).toBeGreaterThanOrEqual(20);
    const seen = new Set<string>();
    for (const g of G) {
      const api = await (await request.post("/api/predict", { data: g.payload })).json();
      await assessViaForm(page, g.payload);
      const pd = Number(await page.getByTestId("pd").getAttribute("data-value"));
      const score = Number(await page.getByTestId("score").getAttribute("data-value"));
      const decision = await page.getByTestId("decision").getAttribute("data-value");
      expect(pd, `record ${g.id}`).toBe(api.pd);
      expect(score, `record ${g.id}`).toBe(api.score);
      expect(decision, `record ${g.id}`).toBe(api.decision);
      expect(await page.getByTestId("band").getAttribute("data-value")).toBe(api.band);
      expect(await page.getByTestId("affordability").getAttribute("data-value")).toBe(api.affordability_status);
      expect(Math.abs(api.pd - g.expected_pd_cal_phase7), "offline (Phase 7) vs served PD").toBeLessThan(1e-6);
      seen.add(api.decision);
    }
    expect([...seen].sort()).toEqual(["approve", "decline", "refer"]);
  });
});

test("referral workflow: assess, queue, resolve with rationale, override logged by the API", async ({ page, request }) => {
  needsGold();
  let g = G[0];
  for (const x of G) {
    const r = await (await request.post("/api/predict", { data: x.payload })).json();
    if (r.decision === "refer" && r.referral_reason === "near_cutoff") { g = x; break; }
  }
  await assessViaForm(page, g.payload);
  await expect(page.getByTestId("decision")).toHaveAttribute("data-value", "refer");
  await expect(page.getByTestId("referral-details")).toContainText("credit committee");
  const rid = (await page.getByTestId("referral-details").locator(".mono").innerText()).trim();

  await page.getByRole("link", { name: "Referral queue" }).click();
  await expect(page.getByTestId("empty-state")).toContainText("Enter an API key");
  await setKey(page, "analyst");
  await page.locator(`[data-request-id="${rid}"]`).click();
  await expect(page.getByTestId("referral-detail")).toContainText("near cutoff");
  // analyst may read but not resolve
  await page.getByLabel("approve").check();
  await page.getByLabel("Rationale").fill("E2E: analyst attempts a resolution, which must be refused.");
  await page.getByLabel("Reviewer ID").fill("e2e_analyst");
  await page.getByRole("button", { name: "Resolve" }).click();
  await expect(page.getByTestId("error-banner")).toContainText("403");

  await setKey(page, "committee");          // a new key re-reads the referral under the new role; the form starts empty
  await page.getByLabel("approve").check();
  await page.getByLabel("Rationale").fill("E2E: committee approves after reviewing the near-cutoff case.");
  await page.getByLabel("Reviewer ID").fill("e2e_committee");
  await page.getByRole("button", { name: "Resolve" }).click();
  await expect(page.getByTestId("resolve-ok")).toContainText("final decision approve");
  await expect(page.getByTestId("resolve-ok")).toContainText(/override (yes|no) \(set by the API\)/);
  await expect(page.getByTestId("referral-detail")).toContainText("referral resolved");
  // a second resolution without "correction" is a 409; the form sends a correction for resolved referrals
  await expect(page.getByRole("button", { name: "Append correction" })).toBeVisible();
});

test("field validation, error banners and the Tier B notice", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("tier-b-notice").first()).toContainText("Tier B data unavailable");
  await page.getByRole("button", { name: "Assess" }).click();
  await expect(page.getByTestId("form-error-count")).toBeVisible();
  await expect(page.getByText("Required.").first()).toBeVisible();
  await page.getByRole("link", { name: "Referral queue" }).click();
  await page.getByLabel("API key").fill("not-a-real-key");
  await expect(page.getByTestId("error-banner")).toContainText("401");
});

test("analyst dashboard pages load from the API and saved reports, with no error banner", async ({ page }) => {
  await page.goto("/dashboard");
  await setKey(page, "analyst");
  for (const [link, heading] of [
    ["Overview", "Overview"], ["Dataset", "Dataset"], ["EDA", "Exploratory analysis"], ["Model performance", "Model performance"],
    ["Model comparison", "Model comparison"], ["Calibration", "Calibration"], ["Feature importance & SHAP", "Feature importance and SHAP"],
    ["Policy simulator", "Policy simulator"], ["Stability & fairness", "Stability and fairness"], ["Portfolio & scenarios", "Portfolio and scenarios"], ["Monitoring", "Monitoring"],
  ]) {
    await page.getByRole("navigation", { name: "Dashboard" }).getByRole("link", { name: link, exact: true }).click();
    await expect(page.getByRole("heading", { level: 2, name: heading })).toBeVisible();
    await expect(page.getByTestId("skeleton")).toHaveCount(0, { timeout: 20_000 });
    await expect(page.getByTestId("error-banner")).toHaveCount(0);
  }
  await page.getByRole("navigation", { name: "Dashboard" }).getByRole("link", { name: "Portfolio & scenarios" }).click();
  await expect(page.getByTestId("hypothetical-badge").first()).toBeVisible();
});

test("policy simulator shows the saved /policy/simulate figures for the chosen cut-off", async ({ page, request }) => {
  await page.goto("/dashboard/policy");
  await setKey(page, "analyst");
  await expect(page.getByTestId("policy-stats")).toBeVisible();
  const slider = page.getByLabel("PD cut-off");
  await slider.focus();
  await page.keyboard.press("Home");
  const sim = await (await request.get("/api/policy/simulate?cutoff_pd=0.01", { headers: { "X-API-Key": (await import("./helpers")).keyFor("analyst") } })).json();
  await expect(page.getByTestId("policy-stats")).toContainText(`${(100 * sim.approval_rate).toFixed(1)}%`);
});

test("individual prediction: explanation waterfall and a single-variable what-if", async ({ page }) => {
  needsGold();
  await page.goto("/dashboard/individual");
  await setKey(page, "analyst");
  await page.getByText("Load an applicant from JSON", { exact: true }).click();
  await page.getByLabel("Applicant JSON").fill(JSON.stringify(G[0].payload));
  await page.getByRole("button", { name: "Load into form" }).click();
  await page.getByRole("button", { name: "Explain" }).click();
  await expect(page.getByText("Contributions that raised the risk")).toBeVisible();
  await page.getByLabel("New value").fill(String(Number(G[0].payload.annual_inc) * 2));
  await page.getByRole("button", { name: "Re-score" }).click();
  await expect(page.getByTestId("what-if-result")).toContainText("PD");
  await expect(page.getByTestId("what-if").getByTestId("hypothetical-badge")).toBeVisible();
});

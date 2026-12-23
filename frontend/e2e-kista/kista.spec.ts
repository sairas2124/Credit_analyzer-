/** Example logins (created for the demo; see docs/nepal/README.md). Every record is labelled example. */
import { expect, test, type Page } from "@playwright/test";

const MANAGER = { email: process.env.KISTA_E2E_MANAGER ?? "manager.example@example.com", password: process.env.KISTA_E2E_PASSWORD ?? "example-pass-123" };
const BORROWER = { email: process.env.KISTA_E2E_BORROWER ?? "borrower.example@example.com", password: MANAGER.password };
const SHOTS = process.env.KISTA_E2E_SHOTS;

async function login(page: Page, who: { email: string; password: string }) {
  await page.goto("/k");
  const form = page.getByRole("form", { name: "login" });
  await form.getByLabel("Email").fill(who.email);
  await form.getByLabel("Password").fill(who.password);
  await form.getByRole("button", { name: "Log in", exact: true }).click();
}

test("manager: dashboard, analysis with reasons and unverified rules, memo, Nepali", async ({ page }) => {
  await login(page, MANAGER);
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  await expect(page.getByTestId("referral").first()).toBeVisible();
  await expect(page.getByTestId("example-badge").first()).toBeVisible();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/manager_dashboard.png`, fullPage: true });
  await page.getByRole("link", { name: "3", exact: true }).click();                     // the decline example
  await expect(page.locator(".k-status.k-big")).toHaveAttribute("data-status", "decline");
  await expect(page.getByTestId("reason").first()).toContainText("Loan-to-value");
  await expect(page.getByText("unverified").first()).toBeVisible();
  await expect(page.getByText("Rental income of")).toBeVisible();                      // excluded for a first home
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/analysis.png`, fullPage: true });
  await page.getByRole("button", { name: "नेपाली" }).click();
  await expect(page.getByTestId("reason").first()).toContainText("कर्जा-मूल्य अनुपात");
  await page.getByRole("button", { name: "English" }).click();
  await page.getByRole("link", { name: "Credit memo" }).click();
  await expect(page.getByRole("article", { name: "credit memo" })).toContainText("Prepared by");
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/memo.png`, fullPage: true });
});

test("manager: consent first, then borrower and application, then analysis", async ({ page }) => {
  await login(page, MANAGER);
  await page.getByRole("link", { name: "New borrower" }).click();
  const consent = page.getByRole("form", { name: "consent" });
  await consent.getByLabel("Consent given by (full name)").fill("Example Playwright Person");
  await consent.getByRole("button", { name: "Record consent" }).click();
  const b = page.getByRole("form", { name: "borrower" });
  await b.getByLabel("Date of birth (AD)").fill("1991-02-03");
  await b.getByLabel("Example record (not a real person)").check();
  await b.getByRole("button", { name: "Save borrower" }).click();
  const a = page.getByRole("form", { name: "application" });
  await a.getByLabel("Loan amount (Rs)").fill("4000000");
  await a.getByLabel("Interest rate (% a year)").fill("10");
  await a.getByLabel("Term (months)").fill("240");
  await a.getByLabel("Property value (Rs)").fill("6000000");
  await a.getByLabel("Floor area (sq ft)").fill("1500");
  const income = a.locator(".k-sub").first();
  await income.getByLabel("Monthly amount (Rs)").fill("90000");
  await income.getByLabel("Declared or verified").selectOption("verified");
  const coll = a.locator(".k-sub").nth(1);
  await coll.getByLabel("Market value (Rs)").fill("6000000");
  await a.getByLabel("Example record (not a real person)").check();
  await a.getByRole("button", { name: "Save application" }).click();
  await expect(page.locator(".k-status.k-big")).toHaveAttribute("data-status", "refer");   // CIB not yet checked
  await expect(page.getByText("The CIB report has not been checked yet.")).toBeVisible();
  const cib = page.getByRole("form", { name: "cib" });
  await cib.getByRole("button", { name: "Save" }).click();
  await expect(page.locator(".k-status.k-big")).toHaveAttribute("data-status", "approve");
  await page.getByRole("button", { name: "Record decision" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Recorded" })).toBeVisible();
});

test("manager: monitoring and rulebook", async ({ page }) => {
  await login(page, MANAGER);
  await page.getByRole("link", { name: "Monitoring" }).click();
  await expect(page.locator(".k-table").first()).toContainText("substandard");
  await page.getByRole("tab", { name: "Guarantor and collateral network" }).click();
  await expect(page.getByText("is pledged for 2 different borrowers")).toBeVisible();
  await page.getByRole("tab", { name: "Early warning" }).click();
  await expect(page.getByText(/days overdue/).first()).toBeVisible();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/monitoring.png`, fullPage: true });
  await page.getByRole("link", { name: "Rulebook" }).click();
  await expect(page.getByText("First home: loan-to-value at most 80%").first()).toBeVisible();
  await page.getByRole("button", { name: "Check impact" }).click();
  await expect(page.getByText(/files checked/)).toBeVisible();
});

test("borrower: own loan only, schedule with BS dates, no manager pages", async ({ page }) => {
  await login(page, BORROWER);
  await expect(page.getByRole("heading", { name: "My loans" })).toBeVisible();
  const nav = page.getByRole("navigation", { name: "main" });
  await expect(nav).not.toContainText("Monitoring");
  await expect(page.locator(".k-card h2")).toHaveCount(1);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/borrower_home.png`, fullPage: true });
  await page.getByRole("link", { name: "Instalment schedule" }).click();
  await expect(page.locator("tbody tr").first()).toContainText("BS");
  await expect(page.locator('[data-status="paid"]').first()).toBeVisible();
  await page.goto("/k/loans/2");
  await expect(page.getByRole("alert")).toContainText("404");
  await page.goto("/k/monitoring");
  await expect(page.getByRole("heading", { name: "My loans" })).toBeVisible();          // redirected
});

test("borrower on a phone: confirm a payment", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await ctx.newPage();
  await login(page, BORROWER);
  await page.getByRole("link", { name: "Instalment schedule" }).click();
  const f = page.getByRole("form", { name: "confirm payment" });
  await f.getByRole("button", { name: "I have paid this instalment" }).click();
  await expect(page.getByText("Sent: the bank will check it.")).toBeVisible();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/borrower_phone.png`, fullPage: true });
  await ctx.close();
});

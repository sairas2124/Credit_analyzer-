import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import type { Page } from "@playwright/test";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");

/** Real calibration-split rows written by `python -m src.bundle` (data/ is never committed). */
export const GOLDEN = join(ROOT, "data", "processed", "golden_records.json");
export type Golden = { id: number; payload: Record<string, unknown>; expected_pd_cal_phase7: number };
export const golden = (): Golden[] => (existsSync(GOLDEN) ? JSON.parse(readFileSync(GOLDEN, "utf8")) : []);

/** Keys by role from the stack's .env (API_KEYS=key:role,...), falling back to .env.example placeholders. */
export function keyFor(role: string): string {
  for (const f of [".env", ".env.example"]) {
    const p = join(ROOT, f);
    if (!existsSync(p)) continue;
    const line = readFileSync(p, "utf8").split("\n").find((l) => l.startsWith("API_KEYS="));
    const pair = line?.slice("API_KEYS=".length).split(",").map((s) => s.trim().split(":")).find(([, r]) => r === role);
    if (pair) return pair[0];
  }
  throw new Error(`no key with role ${role}`);
}

export async function assessViaForm(page: Page, payload: Record<string, unknown>) {
  await page.goto("/");
  await page.getByText("Load an applicant from JSON", { exact: true }).click();
  await page.getByLabel("Applicant JSON").fill(JSON.stringify(payload));
  await page.getByRole("button", { name: "Load into form" }).click();
  await page.getByRole("button", { name: "Assess" }).click();
  await page.getByTestId("result-panel").waitFor();
}

export async function setKey(page: Page, role: string) {
  await page.getByLabel("API key").fill(keyFor(role));
}

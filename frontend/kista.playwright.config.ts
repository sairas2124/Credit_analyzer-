import { defineConfig } from "@playwright/test";

/** KistaSathi end-to-end tests: run against the real local stack (make kista-auth, make kista-api,
 * npm run dev) with the example data loaded (make kista-example). Never a mock. */
export default defineConfig({
  testDir: "e2e-kista",
  timeout: 60_000,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: process.env.KISTA_E2E_BASE_URL ?? "http://127.0.0.1:5173", viewport: { width: 1280, height: 900 }, trace: "off", screenshot: "off" },
});

import { defineConfig } from "@playwright/test";

/** End-to-end tests run against the Docker Compose stack (make up), never a mock. */
export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: process.env.E2E_BASE_URL ?? "http://127.0.0.1:8080", viewport: { width: 1440, height: 1000 }, trace: "off", screenshot: "off" },
});

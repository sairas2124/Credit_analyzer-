/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development /api is proxied to the FastAPI service; in the container nginx does the same.
const API = process.env.API_URL ?? "http://127.0.0.1:8000";
const KAPI = process.env.KISTA_API_URL ?? "http://127.0.0.1:8100";
const AUTH = process.env.KISTA_AUTH_SERVER ?? "http://127.0.0.1:3100";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: API, changeOrigin: true, rewrite: (p) => p.replace(/^\/api/, "") },
      // KistaSathi: its API and the self-hosted Better Auth server
      "/kapi": { target: KAPI, changeOrigin: true, rewrite: (p) => p.replace(/^\/kapi/, "") },
      "/auth": { target: AUTH, changeOrigin: false },
    },
  },
  test: { environment: "jsdom", globals: true, setupFiles: ["./src/test-setup.ts"], include: ["src/**/*.test.{ts,tsx}"] },
});

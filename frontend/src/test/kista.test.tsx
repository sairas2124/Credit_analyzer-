/** KistaSathi UI tests. API responses are labelled UI stubs (example values), not records. */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LangProvider, useLang } from "../kista/i18n";
import { Status, rs } from "../kista/ui";
import { _resetToken } from "../kista/api";

const UI_STUB = "UI stub (example)";

function mockFetch(routes: Record<string, unknown | ((init?: RequestInit) => unknown)>) {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    const key = Object.keys(routes).find((k) => url.endsWith(k) || url.includes(k + "?"));
    if (!key) return new Response(JSON.stringify({ detail: "not stubbed" }), { status: 404 });
    const v = routes[key];
    const body = typeof v === "function" ? (v as (i?: RequestInit) => unknown)(init) : v;
    if (body && typeof body === "object" && "__status" in (body as object)) {
      const b = body as { __status: number; detail?: unknown };
      return new Response(JSON.stringify({ detail: b.detail }), { status: b.__status });
    }
    return new Response(JSON.stringify(body), { status: 200 });
  }));
  return calls;
}

const fakeJwt = () => `x.${btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 900 }))}.y`;

afterEach(() => { vi.unstubAllGlobals(); _resetToken(); });

describe("formatting and status", () => {
  it("formats Rs with lakh and crore", () => {
    expect(rs(30000000)).toBe("Rs 3,00,00,000 (3.00 crore)");
    expect(rs(250000, "ne")).toBe("रु 2,50,000 (2.50 लाख)");
    expect(rs(999, "en", false)).toBe("Rs 999");
  });
  it("status always has text and an icon", () => {
    render(<LangProvider><Status value="decline" /><Status value="refer" /><Status value="approve" /></LangProvider>);
    for (const [v, text] of [["decline", "Decline"], ["refer", "Refer"], ["approve", "Approve"]]) {
      const el = document.querySelector(`[data-status="${v}"]`)!;
      expect(el.textContent).toContain(text);
      expect(el.querySelector(".k-ico")!.textContent!.length).toBeGreaterThan(0);
    }
  });
  it("switches to Nepali", () => {
    function Probe() {
      const { t, setLang } = useLang();
      return <><span>{t("approve")}</span><button onClick={() => setLang("ne")}>ne</button></>;
    }
    render(<LangProvider><Probe /></LangProvider>);
    expect(screen.getByText("Approve")).toBeTruthy();
    fireEvent.click(screen.getByText("ne"));
    expect(screen.getByText("स्वीकृत")).toBeTruthy();
  });
});

describe("KistaSathi app", () => {
  it("shows the login screen without a session", async () => {
    mockFetch({ "/auth/token": { __status: 401 }, "/kapi/me": { __status: 401, detail: "missing bearer token" } });
    const { default: KistaApp } = await import("../kista/KistaApp");
    render(<MemoryRouter initialEntries={["/k"]}><Routes><Route path="/k/*" element={<KistaApp />} /></Routes></MemoryRouter>);
    expect(await screen.findByRole("form", { name: "login" })).toBeTruthy();
  });

  it("borrower sees borrower navigation only", async () => {
    mockFetch({ "/auth/token": { token: fakeJwt() }, "/kapi/me": { id: "b1", role: "borrower", name: UI_STUB, terms_version: "v" },
      "/kapi/loans": [], "/kapi/my/alerts": [] });
    const { default: KistaApp } = await import("../kista/KistaApp");
    render(<MemoryRouter initialEntries={["/k/me"]}><Routes><Route path="/k/*" element={<KistaApp />} /></Routes></MemoryRouter>);
    const nav = await screen.findByRole("navigation", { name: "main" });
    await waitFor(() => expect(nav.textContent).toContain("My loans"));
    expect(nav.textContent).not.toContain("Monitoring");
    expect(nav.textContent).not.toContain("Rulebook");
  });

  it("records consent before the borrower form appears", async () => {
    const calls = mockFetch({ "/auth/token": { token: fakeJwt() }, "/kapi/me": { id: "m1", role: "manager", name: UI_STUB, terms_version: "t1" },
      "/kapi/terms": { version: "t1", purposes: ["credit_assessment"], text_en: "Terms " + UI_STUB, text_ne: "सर्त" },
      "/kapi/consents": { consent_id: 7, recorded_at: "x", terms_version: "t1" } });
    const { default: KistaApp } = await import("../kista/KistaApp");
    render(<MemoryRouter initialEntries={["/k/consent"]}><Routes><Route path="/k/*" element={<KistaApp />} /></Routes></MemoryRouter>);
    const form = await screen.findByRole("form", { name: "consent" });
    expect(screen.queryByRole("form", { name: "borrower" })).toBeNull();
    fireEvent.change(form.querySelector("input")!, { target: { value: "Example Person" } });
    fireEvent.submit(form);
    expect(await screen.findByRole("form", { name: "borrower" })).toBeTruthy();
    const sent = calls.find((c) => c.url.endsWith("/kapi/consents"))!;
    expect(JSON.parse(String(sent.init!.body))).toMatchObject({ given_by_name: "Example Person", accepted_terms_version: "t1" });
    expect(new Headers(sent.init!.headers).get("authorization")).toMatch(/^Bearer /);
  });
});

// KistaSathi screens lay out API results; they never apply a rule threshold themselves.
const KROOT = join(__dirname, "..", "kista");
const kfiles = (d: string): string[] => readdirSync(d).flatMap((f) => (statSync(join(d, f)).isDirectory() ? kfiles(join(d, f)) : /\.tsx?$/.test(f) ? [join(d, f)] : []));
const KFORBIDDEN: [RegExp, string][] = [
  [/\b(ltv|dti|dscr|ltv_limit|dti_limit)\s*[<>]=?/, "compares LTV/DTI/DSCR"],
  [/[<>]=?\s*(\w+\.)*(ltv|dti|dscr)\b/, "compares with LTV/DTI/DSCR"],
  [/\boutcome\s*[:=]\s*["'](approve|refer|decline)["']\s*[;,)]?\s*$/m, "sets an outcome outside a form default"],
  [/0\.(70|80|60|50)\b/, "hard-codes an NRB limit"],
];
describe("KistaSathi screens apply no rules", () => {
  for (const f of kfiles(KROOT)) {
    it(f.replace(KROOT, "kista"), () => {
      const src = readFileSync(f, "utf8").replace(/useState\(\{[^)]*outcome: "(approve|refer)"[^)]*\}\)/g, "");
      for (const [re, why] of KFORBIDDEN) expect(re.test(src), `${why}: ${src.match(re)?.[0]}`).toBe(false);
    });
  }
});

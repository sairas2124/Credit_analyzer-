/** KistaSathi transport: Better Auth login (cookie session at /auth) and a short-lived JWT sent as a
 * Bearer token to the KistaSathi API at /kapi. The token is kept in memory only. This module moves
 * JSON; every number and decision comes from the API. */

export const AUTH_BASE: string = ((import.meta as unknown as { env?: Record<string, string> }).env?.VITE_KISTA_AUTH_URL) ?? "/auth";
export const KAPI = "/kapi";

export class KError extends Error {
  constructor(readonly status: number, readonly detail: unknown) {
    super(typeof detail === "string" ? detail : `HTTP ${status}`);
  }
  get fieldErrors(): { loc: string[]; msg: string }[] {
    return Array.isArray(this.detail) ? (this.detail as { loc: string[]; msg: string }[]) : [];
  }
}

let token: { value: string; exp: number } | null = null;

async function authFetch(path: string, body?: unknown) {
  const r = await fetch(`${AUTH_BASE}${path}`, {
    method: body === undefined ? "GET" : "POST", credentials: "include",
    headers: body === undefined ? {} : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new KError(r.status, (data && (data.message || data.code)) || "login failed");
  return data;
}

export async function signIn(email: string, password: string) {
  token = null;
  await authFetch("/sign-in/email", { email, password });
}

export async function signUp(name: string, email: string, password: string) {
  token = null;
  await authFetch("/sign-up/email", { name, email, password });
}

export async function signOut() {
  token = null;
  await authFetch("/sign-out", {}).catch(() => undefined);
}

async function bearer(): Promise<string | null> {
  if (token && token.exp - 60 > Date.now() / 1000) return token.value;
  try {
    const d = await authFetch("/token");
    const payload = JSON.parse(atob(d.token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    token = { value: d.token, exp: payload.exp };
    return d.token;
  } catch {
    token = null;
    return null;
  }
}

export async function kapi<T = any>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const t = await bearer();
  const r = await fetch(`${KAPI}${path}`, {
    method: opts.method ?? (opts.body === undefined ? "GET" : "POST"),
    headers: { ...(t ? { authorization: `Bearer ${t}` } : {}), ...(opts.body === undefined ? {} : { "content-type": "application/json" }) },
    body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
  });
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new KError(r.status, data?.detail ?? null);
  return data as T;
}

/** For tests: forget the cached token. */
export function _resetToken() {
  token = null;
}

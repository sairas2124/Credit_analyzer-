/** Shared KistaSathi UI pieces. Formatting only: no rule, threshold or decision logic lives here. */
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { KError, kapi } from "./api";
import { useLang } from "./i18n";

const ICON: Record<string, string> = {
  approve: "✔", pass: "✔", paid: "✔", refer: "⚠", pending: "⏳", medium: "⚠", decline: "✖", overdue: "✖", high: "✖", red: "✖",
  not_set: "–", due: "○", low: "•", info: "ℹ", reminder: "🔔", warning: "⚠", open: "⚠", resolved: "✔",
};

/** Status always carries text and an icon, never colour alone. */
export function Status({ value, big }: { value: string | null | undefined; big?: boolean }) {
  const { t } = useLang();
  if (!value) return <span className="k-muted">—</span>;
  return (
    <span className={`k-status ${value}${big ? " k-big" : ""}`} data-status={value}>
      <span className="k-ico" aria-hidden="true">{ICON[value] ?? "•"}</span>
      {t(value)}
    </span>
  );
}

export function Unverified() {
  const { t } = useLang();
  return <span className="k-unverified" title="Not yet checked against the current NRB text">⚠ {t("unverified")}</span>;
}

export function ExampleBadge({ show }: { show?: boolean }) {
  const { t } = useLang();
  return show ? <span className="k-example" data-testid="example-badge">✎ {t("example")}</span> : null;
}

function groupIn(n: number): string {
  const s = String(Math.abs(Math.round(n)));
  if (s.length <= 3) return (n < 0 ? "-" : "") + s;
  let head = s.slice(0, -3);
  const parts: string[] = [];
  while (head.length > 2) {
    parts.unshift(head.slice(-2));
    head = head.slice(0, -2);
  }
  if (head) parts.unshift(head);
  return (n < 0 ? "-" : "") + parts.join(",") + "," + s.slice(-3);
}

/** Rs with lakh/crore grouping (display only). */
export function rs(x: number | null | undefined, lang: "en" | "ne" = "en", words = true): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "—";
  const base = `${lang === "ne" ? "रु" : "Rs"} ${groupIn(x)}`;
  if (!words) return base;
  const a = Math.abs(x);
  if (a >= 1e7) return `${base} (${(x / 1e7).toFixed(2)} ${lang === "ne" ? "करोड" : "crore"})`;
  if (a >= 1e5) return `${base} (${(x / 1e5).toFixed(2)} ${lang === "ne" ? "लाख" : "lakh"})`;
  return base;
}

export function Money({ value, words = true }: { value: number | null | undefined; words?: boolean }) {
  const { lang } = useLang();
  return <span className="k-money">{rs(value, lang, words)}</span>;
}

export const pct = (x: number | null | undefined, d = 1) => (x === null || x === undefined ? "—" : `${(100 * x).toFixed(d)}%`);

/** AD and BS together; the BS value comes from the API (null beyond the converter table). */
export function Dates({ ad, bs }: { ad: string | null | undefined; bs?: string | null }) {
  const { t } = useLang();
  if (!ad) return <span className="k-muted">—</span>;
  return (
    <span className="k-date">
      {ad} <span className="k-muted">{t("ad")}</span>
      {bs !== undefined && <span className="k-date-bs">{bs ?? "—"} {t("bs")}</span>}
    </span>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  const e = error as KError;
  const msg = typeof e.detail === "string" ? e.detail : e.fieldErrors?.length ? e.fieldErrors.map((f) => `${f.loc.slice(1).join(".")}: ${f.msg}`).join("; ") : e.message;
  return <div className="k-alert" role="alert"><strong>✖ {e.status ? `Error ${e.status}` : "Error"}:</strong> {msg}</div>;
}

export function useK<T = any>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const reload = useCallback(() => {
    if (!path) return;
    setLoading(true);
    kapi<T>(path).then((d) => { setData(d); setError(null); }).catch(setError).finally(() => setLoading(false));
  }, [path]);
  useEffect(reload, [reload]);
  return { data, error, loading, reload };
}

export function Loaded<T>({ q, children }: { q: { data: T | null; error: unknown; loading: boolean }; children: (d: T) => ReactNode }) {
  const { t } = useLang();
  if (q.error) return <ErrorBox error={q.error} />;
  if (!q.data) return <p className="k-muted">{t("loading")}</p>;
  return <>{children(q.data)}</>;
}

export function Field({ label, error, children }: { label: string; error?: string; children: ReactNode }) {
  return (
    <div className="k-field">
      <label><span className="k-l">{label}</span>{children}</label>
      {error && <span className="k-err" role="alert">{error}</span>}
    </div>
  );
}

export function Card({ title, children, extra }: { title?: ReactNode; children: ReactNode; extra?: ReactNode }) {
  return (
    <section className="k-card">
      {(title || extra) && <div className="k-row" style={{ justifyContent: "space-between" }}>{title && <h2>{title}</h2>}{extra}</div>}
      {children}
    </section>
  );
}

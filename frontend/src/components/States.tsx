import type { ReactNode } from "react";

export function Skeleton({ lines = 3, label = "Loading" }: { lines?: number; label?: string }) {
  return (
    <div className="skeleton" role="status" aria-label={label} data-testid="skeleton">
      {Array.from({ length: lines }, (_, i) => (
        <div key={i} className="skeleton-line" style={{ width: `${90 - i * 12}%` }} />
      ))}
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty" data-testid="empty-state">
      <p className="empty-title">{title}</p>
      {children && <div className="empty-body">{children}</div>}
    </div>
  );
}

/** Marks anything that is a scenario or assumption, never an actual model result. */
export function HypotheticalBadge({ text = "Hypothetical" }: { text?: string }) {
  return (
    <span className="badge badge-hypothetical" data-testid="hypothetical-badge" title="A scenario, not an observed or model result">
      {text}
    </span>
  );
}

export function Badge({ kind, children }: { kind: string; children: ReactNode }) {
  return <span className={`badge badge-${kind}`}>{children}</span>;
}

export function TierBNotice() {
  return (
    <div className="banner banner-notice" role="note" data-testid="tier-b-notice">
      <strong>Tier B data unavailable.</strong> No consented alternative data exists in this project. Every result is the
      Tier A (application-time) score only. A missing Tier B input never causes a referral.
    </div>
  );
}

export function Stat({ label, value, hint, testId, raw }: { label: string; value: ReactNode; hint?: ReactNode; testId?: string; raw?: string | number }) {
  return (
    <div className="stat">
      <div className="stat-label">{label}</div>
      <div className="stat-value" data-testid={testId} data-value={raw}>
        {value}
      </div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}

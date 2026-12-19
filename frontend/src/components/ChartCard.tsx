import type { ReactNode } from "react";
import { HypotheticalBadge } from "./States";

/** Every chart: its title states the takeaway, and the source file or endpoint is named under it. */
export function ChartCard({ title, source, note, children, hypothetical }: { title: string; source: string; note?: ReactNode; children: ReactNode; hypothetical?: boolean }) {
  return (
    <figure className={`card chart-card${hypothetical ? " is-hypothetical" : ""}`}>
      <figcaption>
        <h3 className="chart-title">{hypothetical && <><HypotheticalBadge /> </>}{title}</h3>
        <div className="chart-source">Source: {source}</div>
      </figcaption>
      <div className="chart-body">{children}</div>
      {note && <div className="chart-note">{note}</div>}
    </figure>
  );
}

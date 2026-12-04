"use client";

import { useEffect, useState } from "react";
import { CloudIcon, StormIcon, SunIcon } from "@/components/icons";
import { STATE_LOOK } from "@/components/StatusPill";
import { getStatus, type StatusView } from "@/lib/api";

const ICON = { operational: SunIcon, degraded: CloudIcon, outage: StormIcon };

// Public system status. The assistant reads the same data when someone asks "is it down?".
export default function StatusPage() {
  const [status, setStatus] = useState<StatusView | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getStatus().then(setStatus).catch(() => setFailed(true));
  }, []);

  if (failed) return <p className="text-sm text-muted">Status is unavailable right now.</p>;
  if (status === null) return <p className="text-sm text-muted">Loading…</p>;

  const look = STATE_LOOK[status.overall];
  const Overall = ICON[status.overall];
  return (
    <div className="mx-auto max-w-3xl space-y-8">
      <section className="chart-grid flex items-center gap-4 rounded-3xl border border-line bg-surface p-6 sm:p-8">
        <Overall className={`h-14 w-14 shrink-0 ${look.text}`} />
        <div>
          <p className="eyebrow">System status</p>
          <h1 className={`font-display text-3xl font-extrabold tracking-tight ${look.text}`}>{look.label}</h1>
          {status.updated && (
            <p className="readout mt-1 text-xs text-muted">
              Updated {new Date(status.updated).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
            </p>
          )}
        </div>
      </section>

      {status.incidents.length > 0 && (
        <section aria-labelledby="incidents-h" className="space-y-3">
          <h2 id="incidents-h" className="font-display text-lg font-bold">Open incidents</h2>
          {status.incidents.map((i) => (
            <div key={i.title} className="rounded-2xl border border-cloudy/40 bg-cloudy-soft p-4">
              <p className="flex flex-wrap items-center gap-2 font-semibold">
                {i.title}
                <span className="readout rounded-md border border-cloudy/50 px-1.5 py-0.5 text-[0.65rem] uppercase text-cloudy">{i.state}</span>
              </p>
              {i.update && <p className="mt-1 text-sm">{i.update}</p>}
            </div>
          ))}
        </section>
      )}

      <section aria-labelledby="components-h">
        <h2 id="components-h" className="font-display text-lg font-bold">Components</h2>
        <ul className="mt-3 divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface">
          {status.components.map((c) => {
            const l = STATE_LOOK[c.state];
            return (
              <li key={c.name} className="flex items-start justify-between gap-4 px-4 py-3">
                <div>
                  <p className="font-medium">{c.name}</p>
                  {c.note && <p className="mt-0.5 text-sm text-muted">{c.note}</p>}
                </div>
                <span className={`readout flex shrink-0 items-center gap-1.5 text-xs ${l.text}`}>
                  <span aria-hidden="true" className={`h-2 w-2 rounded-full ${l.dot}`} />
                  {c.state}
                </span>
              </li>
            );
          })}
        </ul>
      </section>

      {status.history && status.history.length > 0 && (
        <section aria-labelledby="history-h">
          <h2 id="history-h" className="font-display text-lg font-bold">Past incidents</h2>
          <ol className="mt-3 space-y-3 border-l border-line pl-4">
            {status.history.map((h) => (
              <li key={`${h.date}-${h.title}`} className="relative">
                <span aria-hidden="true" className="absolute -left-[21px] top-1.5 h-2 w-2 rounded-full bg-clear" />
                <p className="readout text-xs text-muted">
                  {new Date(`${h.date}T12:00:00Z`).toLocaleDateString(undefined, { dateStyle: "medium" })}
                  {h.duration ? ` · ${h.duration}` : ""} · resolved
                </p>
                <p className="font-medium">{h.title}</p>
                {h.summary && <p className="mt-0.5 text-sm text-muted">{h.summary}</p>}
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  );
}

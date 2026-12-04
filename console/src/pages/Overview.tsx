import { useEffect, useState } from "react";
import { Badge, Card, Empty, ErrorNote, Tile, sourceTone } from "../components/ui";
import { api } from "../lib/api";
import type { FeedItem } from "../lib/feed";
import { formatMs, formatPct, formatTokens, formatUsd, shortId, timeAgo } from "../lib/format";
import { href } from "../lib/route";
import type { Metrics, Provider } from "../lib/types";

const WINDOWS = [
  { s: 900, label: "15 min" },
  { s: 3600, label: "1 hour" },
  { s: 86400, label: "24 hours" },
];

export function Overview({ feed }: { feed: FeedItem[] }) {
  const [windowS, setWindowS] = useState(3600);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [error, setError] = useState<string | null>(null);
  const latestTurn = feed[0]?.trace.turn_id;

  useEffect(() => {
    let cancelled = false;
    const load = () =>
      Promise.all([api.metrics(windowS), api.providers()])
        .then(([m, p]) => {
          if (cancelled) return;
          setMetrics(m);
          setProviders(p);
          setError(null);
        })
        .catch(() => !cancelled && setError("Could not load metrics."));
    void load();
    const timer = window.setInterval(load, 30_000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [windowS, latestTurn]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold">Overview</h1>
        <div className="flex gap-1" role="group" aria-label="Time window">
          {WINDOWS.map((w) => (
            <button
              key={w.s}
              type="button"
              onClick={() => setWindowS(w.s)}
              aria-pressed={windowS === w.s}
              className={`rounded-md px-3 py-1 text-sm ${windowS === w.s ? "bg-sky-600 text-white" : "border border-zinc-300 dark:border-zinc-700"}`}
            >
              {w.label}
            </button>
          ))}
        </div>
      </div>
      <ErrorNote message={error} />

      {metrics && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Tile label="Turns" value={formatTokens(metrics.turns)} />
            <Tile label="Answered without the LLM" value={formatPct(metrics.no_llm_share)} hint="code, rules and templates" />
            <Tile label="Latency p50" value={formatMs(metrics.latency_p50_ms)} />
            <Tile label="Latency p95" value={formatMs(metrics.latency_p95_ms)} />
            <Tile label="LLM calls" value={formatTokens(metrics.llm_calls)} />
            <Tile label="Tokens" value={formatTokens(metrics.input_tokens + metrics.output_tokens)} hint={`${formatTokens(metrics.input_tokens)} in · ${formatTokens(metrics.output_tokens)} out`} />
            <Tile label="Est. cost" value={formatUsd(metrics.cost_usd_est)} hint={`actual ${formatUsd(metrics.cost_usd_actual)} (free tier)`} />
            <Tile label="Escalations" value={formatPct(metrics.escalation_rate)} hint={`fallbacks ${formatPct(metrics.fallback_rate)} · tool failures ${formatPct(metrics.tool_failure_rate)}`} />
          </div>

          <div className="grid grid-cols-2 gap-3 md:grid-cols-4" data-testid="customer-tiles">
            <Tile
              label="CSAT"
              value={metrics.csat === null ? "–" : formatPct(metrics.csat)}
              hint={`${metrics.csat_up} helpful · ${metrics.csat_down} not helpful`}
            />
            <Tile
              label="Resolved without a person"
              value={formatPct(metrics.resolution_rate)}
              hint={`${metrics.resolved_sessions} of ${metrics.sessions} conversations`}
            />
            <Tile label="Cost per resolution" value={formatUsd(metrics.cost_per_resolution_usd_est)} hint="estimated LLM spend" />
            <Tile
              label="Guardrail trips"
              value={formatTokens(Object.values(metrics.guard_trips).reduce((a, b) => a + b, 0))}
              hint="blocked or cleaned before the agent ran"
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Intent mix">
              <Bars data={metrics.intent_mix} colour="bg-sky-500/80" empty="No turns in this window yet." />
            </Card>
            <Card title="Guardrail trips by rule">
              <Bars data={metrics.guard_trips} colour="bg-amber-500/80" empty="No guardrail trips. Nothing was blocked or cleaned." />
            </Card>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Average latency per minute">
              <LatencyChart series={metrics.series} />
            </Card>
            <Card title="LLM providers">
              {providers.length === 0 ? (
                <Empty>No providers.</Empty>
              ) : (
                <table className="w-full text-sm">
                  <thead className="text-left text-xs text-zinc-500">
                    <tr><th className="pb-1">Provider</th><th className="pb-1">Model</th><th className="pb-1">Calls</th><th className="pb-1">Circuit</th></tr>
                  </thead>
                  <tbody>
                    {providers.map((p) => (
                      <tr key={p.name} className="border-t border-zinc-100 dark:border-zinc-800">
                        <td className="py-1.5">{p.name}</td>
                        <td className="py-1.5 font-mono text-xs">{p.model}</td>
                        <td className="py-1.5 tabular-nums">{metrics.providers[p.name] ?? 0}</td>
                        <td className="py-1.5">
                          <Badge tone={p.circuit === "closed" ? "good" : p.circuit === "open" ? "bad" : "warn"}>{p.circuit}</Badge>
                          {p.cooldown_until && <span className="ml-2 text-xs text-amber-600">cooling down</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          </div>
        </>
      )}

      <Card title="Live turns">
        {feed.length === 0 ? (
          <Empty>Waiting for conversations… Open the support chat in another tab.</Empty>
        ) : (
          <ul className="divide-y divide-zinc-100 text-sm dark:divide-zinc-800" data-testid="live-turns">
            {feed.slice(0, 10).map((item) => (
              <li key={item.trace.turn_id} className="flex flex-wrap items-center gap-2 py-2">
                <a href={href(`/sessions/${item.session_id}`)} className="font-mono text-xs text-sky-600 underline">{shortId(item.session_id)}</a>
                <span>{item.trace.outcome?.intent ?? "turn"}</span>
                <Badge tone={sourceTone(item.trace.outcome?.source)}>{item.trace.outcome?.source ?? "?"}</Badge>
                {item.trace.outcome?.escalation && <Badge tone="warn">escalated</Badge>}
                <span className="ml-auto tabular-nums text-zinc-500">
                  {formatMs(item.trace.totals.latency_ms)} · {item.trace.totals.llm_calls} LLM · {timeAgo(item.received_at)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

// Horizontal bars for a {label: count} map, largest first.
function Bars({ data, colour, empty }: { data: Record<string, number>; colour: string; empty: string }) {
  const rows = Object.entries(data).sort((a, b) => b[1] - a[1]);
  if (rows.length === 0) return <Empty>{empty}</Empty>;
  const max = Math.max(...rows.map(([, n]) => n), 1);
  return (
    <ul className="space-y-1.5 text-sm">
      {rows.map(([label, n]) => (
        <li key={label} className="grid grid-cols-[9rem_1fr_2.5rem] items-center gap-2">
          <span className="truncate text-zinc-600 dark:text-zinc-300" title={label}>{label.replace(/_/g, " ")}</span>
          <span className="h-2 rounded bg-zinc-100 dark:bg-zinc-800">
            <span className={`block h-2 rounded ${colour}`} style={{ width: `${(n / max) * 100}%` }} />
          </span>
          <span className="text-right tabular-nums text-zinc-500">{n}</span>
        </li>
      ))}
    </ul>
  );
}

function LatencyChart({ series }: { series: Metrics["series"] }) {
  if (series.length === 0) return <Empty>No turns in this window yet.</Empty>;
  const max = Math.max(...series.map((s) => s.avg_latency_ms), 1);
  return (
    <div className="flex h-32 items-end gap-1 overflow-hidden" aria-label="Latency chart">
      {series.slice(-60).map((s) => (
        <div
          key={s.minute}
          title={`${new Date(s.minute * 1000).toLocaleTimeString()} · ${s.turns} turns · ${formatMs(s.avg_latency_ms)}`}
          className="w-3 shrink-0 rounded-t bg-sky-500/80"
          style={{ height: `${Math.max(4, (s.avg_latency_ms / max) * 100)}%` }}
        />
      ))}
    </div>
  );
}

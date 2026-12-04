import { useEffect, useState } from "react";
import { formatMs, formatTokens, formatUsd } from "../lib/format";
import type { Span, Trace } from "../lib/types";
import { buildTree, flatten, spanLabel } from "../lib/waterfall";
import { Badge, sourceTone } from "./ui";

const KIND_COLOUR: Record<string, string> = {
  llm: "bg-violet-500",
  tool: "bg-sky-500",
  retrieval: "bg-amber-500",
  code: "bg-emerald-500",
  guard: "bg-amber-600",
  step: "bg-zinc-400",
};

// Collapsible observability drawer: turns of a session, each with a nested span waterfall.
export function TraceDrawer({
  traces,
  defaultOpen = true,
  focusTurn,
}: {
  traces: Trace[];
  defaultOpen?: boolean;
  focusTurn?: number; // set by the replay scrubber
}) {
  const [open, setOpen] = useState(defaultOpen);
  const [turn, setTurn] = useState(Math.max(0, traces.length - 1));
  const [spanId, setSpanId] = useState<string | null>(null);

  useEffect(() => setTurn(Math.max(0, traces.length - 1)), [traces.length]); // follow the newest turn
  useEffect(() => {
    if (focusTurn !== undefined && focusTurn >= 0 && focusTurn < traces.length) {
      setTurn(focusTurn);
      setSpanId(null);
    }
  }, [focusTurn, traces.length]);

  const trace = traces[turn];
  const rows = trace ? flatten(buildTree(trace.spans)) : [];
  const selected = trace?.spans.find((s) => s.span_id === spanId) ?? null;
  const total = Math.max(trace?.totals.latency_ms ?? 1, 1);

  return (
    <aside className="rounded-xl border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between px-4 py-3 text-left text-sm font-semibold"
      >
        <span>Traces ({traces.length} turns)</span>
        <span aria-hidden="true">{open ? "▾" : "▸"}</span>
      </button>

      {open && (
        <div className="space-y-4 border-t border-zinc-100 p-4 dark:border-zinc-800">
          {traces.length === 0 && <p className="text-sm text-zinc-500">No turns yet.</p>}

          <ol className="flex flex-wrap gap-1">
            {traces.map((t, i) => (
              <li key={t.turn_id}>
                <button
                  type="button"
                  onClick={() => { setTurn(i); setSpanId(null); }}
                  aria-pressed={i === turn}
                  className={`rounded-md border px-2 py-1 text-xs ${i === turn ? "border-sky-500 bg-sky-50 dark:bg-sky-950" : "border-zinc-200 dark:border-zinc-700"}`}
                >
                  {`#${i + 1} ${t.outcome?.intent ?? ""}`}
                </button>
              </li>
            ))}
          </ol>

          {trace && (
            <>
              <dl className="grid grid-cols-3 gap-2 text-xs">
                <Stat label="Latency" value={formatMs(trace.totals.latency_ms)} />
                <Stat label="LLM calls" value={String(trace.totals.llm_calls)} />
                <Stat label="Tokens" value={formatTokens(trace.totals.input_tokens + trace.totals.output_tokens)} />
                <Stat label="Est. cost" value={formatUsd(trace.totals.cost_usd_est)} />
                <Stat label="Tool calls" value={String(trace.totals.tool_calls)} />
                <div>
                  <dt className="text-zinc-500">Answer</dt>
                  <dd className="mt-0.5 space-x-1">
                    <Badge tone={sourceTone(trace.outcome?.source)}>{trace.outcome?.source ?? "?"}</Badge>
                    {trace.outcome?.escalation && <Badge tone="warn">{trace.outcome.escalation.replace(/_/g, " ")}</Badge>}
                    {(trace.outcome?.guards ?? []).map((g) => <Badge key={g} tone="bad">{`guard: ${g.replace(/_/g, " ")}`}</Badge>)}
                  </dd>
                </div>
              </dl>

              <ul className="space-y-1" aria-label="Span waterfall">
                {rows.map(({ span, depth }) => (
                  <li key={span.span_id} data-testid="span-row" data-depth={depth}>
                    <button
                      type="button"
                      onClick={() => setSpanId(span.span_id === spanId ? null : span.span_id)}
                      className={`w-full rounded px-1 py-0.5 text-left hover:bg-zinc-50 dark:hover:bg-zinc-800 ${span.span_id === spanId ? "bg-zinc-100 dark:bg-zinc-800" : ""}`}
                    >
                      <div className="flex items-center justify-between text-xs" style={{ paddingLeft: depth * 14 }}>
                        <span className={span.status === "error" ? "text-red-600" : ""}>
                          <span>{spanLabel(span)}</span> <span className="text-zinc-400">{span.kind}</span>
                        </span>
                        <span className="tabular-nums text-zinc-500">{formatMs(span.latency_ms)}</span>
                      </div>
                      <div className="relative mt-0.5 h-1.5 rounded bg-zinc-100 dark:bg-zinc-800">
                        <div
                          className={`absolute h-1.5 rounded ${KIND_COLOUR[span.kind] ?? "bg-zinc-400"} ${span.status === "error" ? "opacity-40" : ""}`}
                          style={{ left: `${(span.start_ms / total) * 100}%`, width: `${Math.max(1, (span.latency_ms / total) * 100)}%` }}
                        />
                      </div>
                    </button>
                  </li>
                ))}
              </ul>

              {selected && <SpanDetail span={selected} />}
            </>
          )}
        </div>
      )}
    </aside>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-zinc-500">{label}</dt>
      <dd className="mt-0.5 font-medium tabular-nums">{value}</dd>
    </div>
  );
}

function SpanDetail({ span }: { span: Span }) {
  const meta = span.meta as Record<string, unknown>;
  const prompt = meta.prompt as { role: string; content: string }[] | undefined;
  return (
    <div className="space-y-2 rounded-lg bg-zinc-50 p-3 text-xs dark:bg-zinc-950" data-testid="span-detail">
      <p className="font-semibold">{spanLabel(span)} <span className="font-normal text-zinc-500">({span.kind}, {span.status})</span></p>
      {span.kind === "llm" && meta.provider !== undefined && (
        <p className="text-zinc-600 dark:text-zinc-300">
          {String(meta.provider)} · {String(meta.model)} · {formatTokens(Number(meta.input_tokens ?? 0))} in /{" "}
          {formatTokens(Number(meta.output_tokens ?? 0))} out · {formatUsd(Number(meta.cost_usd_est ?? 0))}
          {meta.estimated ? " (estimated)" : ""}
        </p>
      )}
      {prompt && (
        <div>
          <p className="font-medium">Prompt</p>
          {prompt.map((m, i) => (
            <pre key={i} className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap rounded bg-white p-2 dark:bg-zinc-900">
              <span className="text-zinc-400">{m.role}: </span>{m.content}
            </pre>
          ))}
        </div>
      )}
      {typeof meta.response === "string" && (
        <div>
          <p className="font-medium">Response</p>
          <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap rounded bg-white p-2 dark:bg-zinc-900">{meta.response}</pre>
        </div>
      )}
      {!prompt && span.kind !== "llm" && (
        <pre className="max-h-48 overflow-auto whitespace-pre-wrap">{JSON.stringify(meta, null, 2)}</pre>
      )}
    </div>
  );
}

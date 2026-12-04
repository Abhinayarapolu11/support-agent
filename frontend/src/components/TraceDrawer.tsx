"use client";

import { useEffect, useState } from "react";
import { getTraces, type Span, type Trace } from "@/lib/api";
import { formatMs, formatTokens, formatUsd } from "@/lib/format";

const COLOUR: Record<Span["kind"], string> = {
  llm: "bg-sky",
  tool: "bg-clear",
  retrieval: "bg-cloudy",
  guard: "bg-muted",
  code: "bg-muted",
  step: "bg-muted",
};

/** Sums over the conversation, for the strip at the top of the drawer. */
export function totals(traces: Trace[]) {
  const sum = (pick: (t: Trace) => number) => traces.reduce((n, t) => n + pick(t), 0);
  return {
    latency: traces.length ? sum((t) => t.totals.latency_ms) / traces.length : 0,
    tokens: sum((t) => t.totals.input_tokens + t.totals.output_tokens),
    cost: sum((t) => t.totals.cost_usd_est),
    llmCalls: sum((t) => t.totals.llm_calls),
  };
}

// How this visitor's own answers were made: steps, prompts, latency, tokens and cost.
export function TraceDrawer({ sessionId, turnsDone }: { sessionId: string; turnsDone: number }) {
  const [open, setOpen] = useState(false);
  const [traces, setTraces] = useState<Trace[]>([]);
  const [picked, setPicked] = useState<number | null>(null); // null follows the newest turn
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    getTraces(sessionId)
      .then((t) => {
        if (cancelled) return;
        setTraces(t);
        setPicked(null);
        setFailed(false);
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, [open, sessionId, turnsDone]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  const index = picked ?? traces.length - 1;
  const trace = traces[index];
  const all = totals(traces);

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-controls="trace-drawer"
        className="shrink-0 rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-medium hover:border-sky hover:text-sky"
      >
        {open ? "Hide traces" : "Show traces"}
      </button>
      {open && (
        <aside
          id="trace-drawer"
          aria-label="Traces"
          className="fixed inset-x-0 bottom-0 z-50 flex max-h-[70dvh] flex-col rounded-t-2xl border border-line bg-surface shadow-2xl shadow-ink/10 lg:inset-y-0 lg:left-auto lg:right-0 lg:max-h-none lg:w-[25rem] lg:rounded-none lg:border-y-0 lg:border-r-0"
        >
          <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
            <div>
              <h2 className="font-display text-sm font-bold">How these answers were made</h2>
              <p className="text-xs text-muted">This conversation only</p>
            </div>
            <button type="button" onClick={() => setOpen(false)} className="rounded-lg border border-line px-3 py-1.5 text-xs hover:border-sky hover:text-sky">
              Close
            </button>
          </div>

          <div className="min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain p-4">
            {failed && <p role="alert" className="text-sm text-storm">The traces could not be loaded.</p>}
            {!failed && traces.length === 0 && <p className="text-sm text-muted">Send a message to see its trace.</p>}
            {traces.length > 0 && (
              <Stats
                label="Whole conversation"
                items={[
                  ["Avg. time", formatMs(all.latency)],
                  ["LLM calls", String(all.llmCalls)],
                  ["Tokens", formatTokens(all.tokens)],
                  ["Est. cost", formatUsd(all.cost)],
                ]}
              />
            )}
            {trace && (
              <>
                <label className="block text-xs text-muted">
                  Turn
                  <select
                    value={index}
                    onChange={(e) => setPicked(Number(e.target.value))}
                    className="mt-1 block w-full rounded-lg border border-line bg-bg px-2 py-1.5 text-sm text-ink"
                  >
                    {traces.map((t, i) => (
                      <option key={t.turn_id} value={i}>
                        {`${i + 1}. ${(t.outcome?.intent ?? "message").replace(/[_:]/g, " ")}${t.mode === "voice" ? " (voice)" : ""}`}
                      </option>
                    ))}
                  </select>
                </label>
                <Stats
                  label="This turn"
                  items={[
                    ["Time", formatMs(trace.totals.latency_ms)],
                    ["LLM calls", String(trace.totals.llm_calls)],
                    ["Tokens", formatTokens(trace.totals.input_tokens + trace.totals.output_tokens)],
                    ["Est. cost", formatUsd(trace.totals.cost_usd_est)],
                  ]}
                />
                {trace.totals.llm_calls === 0 && (
                  <p className="text-xs text-muted">Answered by code, with no LLM call.</p>
                )}
                <ul className="space-y-1.5" aria-label="Steps">
                  {[...trace.spans].sort((a, b) => a.start_ms - b.start_ms).map((span) => (
                    <SpanRow key={span.span_id} span={span} total={Math.max(trace.totals.latency_ms, 1)} />
                  ))}
                </ul>
              </>
            )}
          </div>
        </aside>
      )}
    </>
  );
}

function Stats({ label, items }: { label: string; items: [string, string][] }) {
  return (
    <section className="rounded-xl bg-sunken p-3">
      <h3 className="text-xs font-semibold">{label}</h3>
      <dl className="mt-2 grid grid-cols-4 gap-2">
        {items.map(([name, value]) => (
          <div key={name} className="min-w-0">
            <dt className="text-[0.68rem] text-muted">{name}</dt>
            <dd className="readout truncate text-xs font-medium">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function SpanRow({ span, total }: { span: Span; total: number }) {
  const { prompt, response, model, input_tokens, output_tokens, ...rest } = span.meta;
  const extra = span.kind !== "llm" && Object.keys(rest).length > 0;
  const opens = Boolean(prompt) || extra;
  const row = (
    <>
      <span className="flex items-baseline justify-between gap-2 text-xs">
        <span className={span.status === "error" ? "text-storm" : undefined}>
          {span.name.replace(/^step:/, "").replace(/_/g, " ")} <span className="text-muted">{span.kind}</span>
          {opens && <span className="ml-1.5 text-sky underline">details</span>}
        </span>
        <span className="readout text-muted">{formatMs(span.latency_ms)}</span>
      </span>
      <span className="relative mt-1 block h-1.5 overflow-hidden rounded bg-sunken">
        <span
          className={`absolute h-full rounded ${span.status === "error" ? "bg-storm" : (COLOUR[span.kind] ?? "bg-muted")}`}
          style={{ left: `${Math.min(99, (span.start_ms / total) * 100)}%`, width: `${Math.max(1, (span.latency_ms / total) * 100)}%` }}
        />
      </span>
    </>
  );
  if (!opens) return <li className={span.parent_id ? "pl-4" : undefined}>{row}</li>;
  return (
    <li className={span.parent_id ? "pl-4" : undefined}>
      <details>
        <summary className="cursor-pointer list-none rounded hover:bg-sunken">{row}</summary>
        <div className="mt-2 space-y-2 text-xs">
          {model && <p className="text-muted">{`${model}: ${formatTokens(input_tokens ?? 0)} tokens in, ${formatTokens(output_tokens ?? 0)} out`}</p>}
          {prompt?.map((m, i) => <Block key={i} title={`Prompt (${m.role})`} text={m.content} />)}
          {response && <Block title="Response" text={response} />}
          {extra && <Block title="Details" text={JSON.stringify(rest, null, 2)} />}
        </div>
      </details>
    </li>
  );
}

function Block({ title, text }: { title: string; text: string }) {
  return (
    <div>
      <p className="font-medium">{title}</p>
      <pre className="readout mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-sunken p-2 text-[0.7rem]">{text}</pre>
    </div>
  );
}

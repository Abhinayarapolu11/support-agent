import { useEffect, useState } from "react";
import { Badge, Card, Empty, ErrorNote } from "../components/ui";
import { api } from "../lib/api";
import { shortId } from "../lib/format";
import { filterLogs, mergeLogs, type LogFilter } from "../lib/logs";
import { href } from "../lib/route";
import type { LogLine } from "../lib/types";

const POLL_MS = 2000;
const tone = (level: string) => (level === "info" ? "neutral" : level === "warning" ? "warn" : "bad");

// What the server is doing, newest first: tool calls, models, voice, guardrails and errors.
export function Logs() {
  const [lines, setLines] = useState<LogLine[]>([]);
  const [filter, setFilter] = useState<LogFilter>("all");
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let stopped = false;
    let timer = 0;
    let last = 0;
    async function poll() {
      try {
        const fresh = await api.logs(last);
        if (stopped) return;
        if (fresh.length > 0) last = fresh[fresh.length - 1].id;
        setLines((prev) => mergeLogs(prev, fresh));
        setError(null);
      } catch {
        if (stopped) return;
        last = 0; // the server may have restarted and begun counting again
        setError("Could not reach the server. Trying again.");
      }
      timer = window.setTimeout(poll, POLL_MS);
    }
    void poll();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, []);

  const shown = filterLogs(lines, filter, search);

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Logs</h1>
      <p className="text-sm text-zinc-500">
        What the server is doing, newest first. Customer messages are not logged here; open the session to read them.
      </p>
      <div className="flex flex-wrap items-center gap-1">
        {(["all", "problems"] as LogFilter[]).map((f) => (
          <button
            key={f}
            type="button"
            aria-pressed={filter === f}
            onClick={() => setFilter(f)}
            className={`rounded-full px-3 py-1 text-sm capitalize ${filter === f ? "bg-sky-600 text-white" : "border border-zinc-300 dark:border-zinc-700"}`}
          >
            {f}
          </button>
        ))}
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search logs"
          aria-label="Search logs"
          className="ml-auto w-full rounded-md border border-zinc-300 bg-transparent px-3 py-1 text-sm sm:w-64 dark:border-zinc-700"
        />
      </div>
      <ErrorNote message={error} />
      <Card>
        {shown.length === 0 ? (
          <Empty>{lines.length === 0 ? "Nothing logged yet." : "No lines match."}</Empty>
        ) : (
          <ul className="text-sm" data-testid="logs">
            {shown.map((l) => (
              <li key={`${l.id}@${l.ts}`} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-t border-zinc-100 py-1.5 first:border-t-0 dark:border-zinc-800">
                <time className="text-xs tabular-nums text-zinc-500">{new Date(l.ts * 1000).toLocaleTimeString()}</time>
                <Badge tone={tone(l.level)}>{l.level}</Badge>
                <span className="min-w-0 flex-1 basis-60 break-words">{l.message}</span>
                {l.session_id && (
                  <a className="font-mono text-xs text-sky-600 underline" href={href(`/sessions/${l.session_id}`)}>{shortId(l.session_id)}</a>
                )}
                {l.detail && (
                  <details className="w-full">
                    <summary className="cursor-pointer text-xs text-zinc-500">Error details</summary>
                    <pre className="mt-1 overflow-x-auto rounded bg-zinc-100 p-2 text-xs dark:bg-zinc-800">{l.detail}</pre>
                  </details>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

import { useEffect, useState } from "react";
import { Badge, Card, Empty, ErrorNote } from "../components/ui";
import { api } from "../lib/api";
import type { FeedItem } from "../lib/feed";
import { shortId, timeAgo } from "../lib/format";
import { href } from "../lib/route";
import type { SessionRow } from "../lib/types";

type Filter = "all" | "escalated" | "verified";

export function Sessions({ feed }: { feed: FeedItem[] }) {
  const [rows, setRows] = useState<SessionRow[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const [error, setError] = useState<string | null>(null);
  const latestTurn = feed[0]?.trace.turn_id;

  useEffect(() => {
    api.sessions().then((r) => { setRows(r); setError(null); }).catch(() => setError("Could not load sessions."));
  }, [latestTurn]);

  const shown = rows.filter((r) => (filter === "all" ? true : filter === "escalated" ? r.escalated : r.verified));

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Sessions</h1>
      <div className="flex gap-1">
        {(["all", "escalated", "verified"] as Filter[]).map((f) => (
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
      </div>
      <ErrorNote message={error} />
      <Card>
        {shown.length === 0 ? (
          <Empty>No sessions yet.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm" data-testid="sessions-table">
              <thead className="text-left text-xs text-zinc-500">
                <tr>
                  <th className="pb-2">Session</th><th className="pb-2">Customer</th><th className="pb-2">Turns</th>
                  <th className="pb-2">Status</th><th className="pb-2">Last message</th><th className="pb-2">Updated</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.session_id} className="border-t border-zinc-100 align-top dark:border-zinc-800">
                    <td className="py-2"><a className="font-mono text-xs text-sky-600 underline" href={href(`/sessions/${r.session_id}`)}>{shortId(r.session_id)}</a></td>
                    <td className="py-2">{r.customer_name ?? <span className="text-zinc-400">unverified</span>}{r.tier && <span className="ml-1 text-xs text-zinc-500">({r.tier})</span>}</td>
                    <td className="py-2 tabular-nums">{r.turns}</td>
                    <td className="space-x-1 py-2">
                      {r.verified && <Badge tone="good">verified</Badge>}
                      {r.escalated && <Badge tone="warn">{r.ticket_id ?? "escalated"}</Badge>}
                      {r.locked && <Badge tone="bad">locked</Badge>}
                    </td>
                    <td className="max-w-xs truncate py-2 text-zinc-600 dark:text-zinc-300">{r.last_message}</td>
                    <td className="whitespace-nowrap py-2 text-zinc-500">{timeAgo(r.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

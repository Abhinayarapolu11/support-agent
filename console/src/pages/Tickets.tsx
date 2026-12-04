import { useEffect, useState } from "react";
import { Badge, Card, Empty, ErrorNote } from "../components/ui";
import { api } from "../lib/api";
import type { FeedItem } from "../lib/feed";
import { timeAgo } from "../lib/format";
import type { Ticket } from "../lib/types";

export function Tickets({ feed }: { feed: FeedItem[] }) {
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [error, setError] = useState<string | null>(null);
  const latestTurn = feed[0]?.trace.turn_id;

  useEffect(() => {
    api.tickets().then((t) => { setTickets(t); setError(null); }).catch(() => setError("Could not load tickets."));
  }, [latestTurn]);

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Tickets</h1>
      <p className="text-sm text-zinc-500">Conversations the agent handed to a human: approvals, locked accounts, tool failures and requests for a person.</p>
      <ErrorNote message={error} />
      <Card>
        {tickets.length === 0 ? (
          <Empty>No tickets yet.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-zinc-500">
                <tr><th className="pb-2">Ticket</th><th className="pb-2">Reason</th><th className="pb-2">Customer</th><th className="pb-2">Summary</th><th className="pb-2">Opened</th></tr>
              </thead>
              <tbody>
                {tickets.map((t) => (
                  <tr key={t.ticket_id} className="border-t border-zinc-100 align-top dark:border-zinc-800">
                    <td className="py-2 font-mono text-xs">{t.ticket_id}</td>
                    <td className="py-2"><Badge tone={t.reason === "tool_failure" ? "bad" : "warn"}>{t.reason.replace(/_/g, " ")}</Badge></td>
                    <td className="py-2">{t.customer_id ?? <span className="text-zinc-400">unknown</span>}</td>
                    <td className="py-2 text-zinc-600 dark:text-zinc-300">{t.summary}</td>
                    <td className="whitespace-nowrap py-2 text-zinc-500">{timeAgo(t.created_at)}</td>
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

import { useEffect, useState } from "react";
import { TraceDrawer } from "../components/TraceDrawer";
import { Badge, Card, ErrorNote, sourceTone } from "../components/ui";
import { api } from "../lib/api";
import type { FeedItem } from "../lib/feed";
import { shortId } from "../lib/format";
import { turnAt } from "../lib/replay";
import { href } from "../lib/route";
import type { SessionDetail } from "../lib/types";

const STEP_MS = 900;

export function SessionDetailPage({ sessionId, feed }: { sessionId: string; feed: FeedItem[] }) {
  const [detail, setDetail] = useState<SessionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Refetch when a new turn of *this* session arrives on the live feed.
  const latestHere = feed.find((f) => f.session_id === sessionId)?.trace.turn_id;

  useEffect(() => {
    api.session(sessionId).then((d) => { setDetail(d); setError(null); }).catch(() => setError("Could not load this session."));
  }, [sessionId, latestHere]);

  return (
    <div className="space-y-4">
      <a href={href("/sessions")} className="text-sm text-sky-700 underline dark:text-sky-400">← Sessions</a>
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-xl font-semibold">Session <span className="font-mono">{shortId(sessionId)}</span></h1>
        {detail?.session.customer_name && <Badge tone="good">{detail.session.customer_name}</Badge>}
        {detail?.session.escalated && <Badge tone="warn">{detail.session.ticket_id ?? "escalated"}</Badge>}
        {(detail?.session.feedback_up ?? 0) > 0 && <Badge tone="good">{`${detail?.session.feedback_up} helpful`}</Badge>}
        {(detail?.session.feedback_down ?? 0) > 0 && <Badge tone="bad">{`${detail?.session.feedback_down} not helpful`}</Badge>}
      </div>
      <ErrorNote message={error} />

      {detail && <Replay detail={detail} />}
    </div>
  );
}

// Conversation with a replay scrubber: drag (or play) through the messages and the trace
// panel follows to the turn that produced them.
function Replay({ detail }: { detail: SessionDetail }) {
  const total = detail.messages.length;
  const [pos, setPos] = useState(total);
  const [playing, setPlaying] = useState(false);

  useEffect(() => setPos(total), [total]); // a new turn arrived: jump to the end

  useEffect(() => {
    if (!playing) return;
    const timer = window.setInterval(() => {
      setPos((p) => {
        if (p >= total) {
          setPlaying(false);
          return p;
        }
        return p + 1;
      });
    }, STEP_MS);
    return () => window.clearInterval(timer);
  }, [playing, total]);

  const visible = detail.messages.slice(0, pos);
  const focusTurn = turnAt(detail.messages, pos);

  function togglePlay() {
    if (!playing && pos >= total) setPos(1);
    setPlaying(!playing);
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <Card
        title="Conversation"
        actions={
          total > 0 && (
            <div className="flex items-center gap-2" data-testid="replay">
              <button
                type="button"
                onClick={togglePlay}
                aria-label={playing ? "Pause replay" : "Play replay"}
                className="grid h-7 w-7 place-items-center rounded-full border border-zinc-300 text-xs dark:border-zinc-700"
              >
                {playing ? "❚❚" : "▶"}
              </button>
              <input
                type="range"
                min={1}
                max={total}
                value={pos}
                onChange={(e) => { setPlaying(false); setPos(Number(e.target.value)); }}
                aria-label="Replay position"
                className="w-28 accent-sky-600 sm:w-40"
              />
              <span className="w-12 text-right font-mono text-xs tabular-nums text-zinc-500">{pos}/{total}</span>
            </div>
          )
        }
      >
        <ol className="space-y-2" data-testid="transcript">
          {visible.map((m, i) => (
            <li key={i} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
              <div
                className={`max-w-[85%] rounded-xl px-3 py-2 text-sm ${m.role === "user" ? "bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900" : "bg-zinc-100 dark:bg-zinc-800"} ${i === pos - 1 && pos < total ? "ring-2 ring-sky-500" : ""}`}
              >
                {m.text || <span className="italic opacity-70">(confirmation)</span>}
                <div className="mt-1 flex gap-1 text-[10px] opacity-80">
                  <span>{m.mode}</span>
                  {m.role === "assistant" && m.source && <Badge tone={sourceTone(m.source)}>{m.source}</Badge>}
                  {m.truncated && <Badge tone="warn">interrupted</Badge>}
                </div>
              </div>
            </li>
          ))}
        </ol>
      </Card>
      <TraceDrawer traces={detail.traces} focusTurn={focusTurn} />
    </div>
  );
}

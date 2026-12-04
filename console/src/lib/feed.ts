// Live feed of finished turns from /api/console/stream.
import { useEffect, useState } from "react";
import type { LiveEvent, Trace } from "./types";

export interface FeedItem {
  session_id: string;
  trace: Trace;
  received_at: number; // epoch seconds
}

export function feedReducer(items: FeedItem[], event: LiveEvent, max = 50, now = Date.now()): FeedItem[] {
  if (event.type !== "trace" || !event.trace) return items;
  if (items.some((i) => i.trace.turn_id === event.trace.turn_id)) return items;
  return [{ session_id: event.session_id, trace: event.trace, received_at: now / 1000 }, ...items].slice(0, max);
}

export function useLiveFeed(enabled: boolean) {
  const [items, setItems] = useState<FeedItem[]>([]);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!enabled) return;
    // Seed with recent turns so the page is not empty, then keep only live events on top.
    void fetch("/api/console/turns?limit=20", { credentials: "same-origin" })
      .then((r) => (r.ok ? (r.json() as Promise<FeedItem[]>) : []))
      .then((recent) =>
        setItems((prev) => [...prev, ...recent.filter((r) => !prev.some((p) => p.trace.turn_id === r.trace.turn_id))]),
      )
      .catch(() => undefined);
    const source = new EventSource("/api/console/stream");
    source.onopen = () => setConnected(true);
    source.onerror = () => setConnected(false); // EventSource reconnects by itself
    source.addEventListener("trace", (e) => {
      const event = JSON.parse((e as MessageEvent).data) as LiveEvent;
      setItems((prev) => feedReducer(prev, event));
    });
    return () => source.close();
  }, [enabled]);

  return { items, connected };
}

import { describe, expect, it } from "vitest";
import { feedReducer } from "./feed";
import { formatMs, formatPct, formatUsd, timeAgo } from "./format";
import type { LiveEvent, Span, Trace } from "./types";
import { buildTree, flatten, spanLabel } from "./waterfall";

const span = (id: string, start: number, parent: string | null = null, name = id): Span => ({
  span_id: id, name, kind: "code", start_ms: start, end_ms: start + 1, latency_ms: 1, status: "ok", meta: {}, parent_id: parent,
});

describe("format", () => {
  it("formats numbers for tiles", () => {
    expect(formatMs(842)).toBe("842 ms");
    expect(formatMs(1530)).toBe("1.53 s");
    expect(formatUsd(0)).toBe("$0.00");
    expect(formatUsd(0.000217)).toBe("$0.000217");
    expect(formatPct(1 / 3)).toBe("33%");
    expect(timeAgo(100, 112_000)).toBe("12s ago");
    expect(timeAgo(0, 3 * 60_000)).toBe("3m ago");
    expect(timeAgo(0, 2 * 3_600_000)).toBe("2h ago");
  });
});

describe("waterfall", () => {
  it("nests spans under their parent in start order", () => {
    const spans = [span("tool-b", 5, "step"), span("step", 1, null, "step:verify_identity"), span("tool-a", 2, "step"), span("root2", 9)];
    const rows = flatten(buildTree(spans));
    expect(rows.map((r) => [r.span.span_id, r.depth])).toEqual([["step", 0], ["tool-a", 1], ["tool-b", 1], ["root2", 0]]);
    expect(spanLabel(rows[0].span)).toBe("verify_identity");
  });

  it("treats spans with a missing parent as roots", () => {
    expect(buildTree([span("orphan", 1, "gone")]).map((n) => n.span.span_id)).toEqual(["orphan"]);
  });
});

describe("live feed", () => {
  const trace = (id: string) => ({ turn_id: id, session_id: "s", mode: "chat", spans: [], totals: {} }) as unknown as Trace;
  const ev = (id: string): LiveEvent => ({ type: "trace", session_id: "s", trace: trace(id) });

  it("adds newest first, de-duplicates and caps the list", () => {
    let items = feedReducer([], ev("a"), 2, 1000);
    items = feedReducer(items, ev("b"), 2, 2000);
    items = feedReducer(items, ev("b"), 2, 3000);
    items = feedReducer(items, ev("c"), 2, 4000);
    expect(items.map((i) => i.trace.turn_id)).toEqual(["c", "b"]);
    expect(items[0].received_at).toBe(4);
    expect(feedReducer(items, { ...ev("d"), type: "escalation" })).toBe(items);
  });
});

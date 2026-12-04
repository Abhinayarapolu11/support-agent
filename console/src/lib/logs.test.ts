import { describe, expect, it } from "vitest";
import { filterLogs, mergeLogs } from "./logs";
import type { LogLine } from "./types";

const line = (id: number, level = "info", message = "tool ok", ts = id): LogLine => ({
  id, ts, level, message, source: "turn", session_id: "abc", detail: null,
});

describe("logs", () => {
  it("puts new lines on top, once, even after a server restart", () => {
    const first = mergeLogs([], [line(1), line(2)]);
    expect(first.map((l) => l.id)).toEqual([2, 1]);
    expect(mergeLogs(first, [line(1), line(2), line(3)]).map((l) => l.id)).toEqual([3, 2, 1]);
    expect(mergeLogs(first, [line(1, "info", "restarted", 99)])[0].message).toBe("restarted");
    expect(mergeLogs(first, [line(3)], 2)).toHaveLength(2);
  });

  it("filters by problems and by text", () => {
    const lines = [line(1), line(2, "warning", "guardrail: abuse"), line(3, "error", "turn crashed")];
    expect(filterLogs(lines, "problems", "").map((l) => l.id)).toEqual([2, 3]);
    expect(filterLogs(lines, "all", "GUARD").map((l) => l.id)).toEqual([2]);
  });
});

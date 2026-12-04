import type { LogLine } from "./types";

export type LogFilter = "all" | "problems";

/** Add new lines (oldest first) on top of the list (newest first). A restarted server counts from 1 again. */
export function mergeLogs(shown: LogLine[], fresh: LogLine[], max = 1000): LogLine[] {
  if (fresh.length === 0) return shown;
  const key = (l: LogLine) => `${l.id}@${l.ts}`;
  const have = new Set(shown.map(key));
  return [...fresh.filter((l) => !have.has(key(l))).reverse(), ...shown].slice(0, max);
}

export function filterLogs(lines: LogLine[], filter: LogFilter, search: string): LogLine[] {
  const wanted = search.trim().toLowerCase();
  return lines.filter(
    (l) =>
      (filter === "all" || l.level !== "info") &&
      (!wanted || `${l.source} ${l.message} ${l.session_id ?? ""}`.toLowerCase().includes(wanted)),
  );
}

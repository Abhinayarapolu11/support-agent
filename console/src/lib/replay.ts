// Replay maths: which turn (trace index) produced the message at a scrubber position.
// Every turn starts with one user message (a confirmation click is an empty one).
import type { Message } from "./types";

export function turnAt(messages: Pick<Message, "role">[], visibleCount: number): number {
  let users = 0;
  for (const m of messages.slice(0, Math.max(0, visibleCount))) {
    if (m.role === "user") users += 1;
  }
  return Math.max(0, users - 1);
}

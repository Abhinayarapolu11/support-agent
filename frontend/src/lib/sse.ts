// Incremental parser for text/event-stream bodies. Each completed event's `data:` JSON is returned.
import type { TurnEvent } from "@/lib/events";

export function createSSEParser() {
  let buffer = "";

  return {
    feed(chunk: string): TurnEvent[] {
      buffer += chunk.replace(/\r\n/g, "\n");
      const out: TurnEvent[] = [];
      let end: number;
      while ((end = buffer.indexOf("\n\n")) !== -1) {
        const block = buffer.slice(0, end);
        buffer = buffer.slice(end + 2);
        const dataLines = block
          .split("\n")
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).replace(/^ /, ""));
        if (dataLines.length > 0) {
          out.push(JSON.parse(dataLines.join("\n")) as TurnEvent);
        }
      }
      return out;
    },
  };
}

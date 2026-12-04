"use client";

import { useState } from "react";
import { ThumbIcon } from "@/components/icons";
import { sendFeedback } from "@/lib/api";

// "Did this solve it?" under the latest answer. Feeds the CSAT tile in the operator console.
export function Feedback({
  sessionId,
  messageId,
  onWantPerson,
}: {
  sessionId: string;
  messageId: string;
  onWantPerson: () => void;
}) {
  const [vote, setVote] = useState<boolean | null>(null);

  function choose(helpful: boolean) {
    setVote(helpful);
    sendFeedback(sessionId, helpful, messageId).catch(() => undefined);
  }

  const base = "grid h-7 w-7 place-items-center rounded-full border transition";
  return (
    <div className="flex flex-wrap items-center gap-2 pl-1 text-xs text-muted" data-testid="feedback">
      <span>{vote === null ? "Did this solve it?" : vote ? "Glad it helped." : "Sorry about that."}</span>
      <button
        type="button"
        aria-label="Yes, it helped"
        aria-pressed={vote === true}
        onClick={() => choose(true)}
        className={`${base} ${vote === true ? "border-clear bg-clear-soft text-clear" : "border-line hover:text-ink"}`}
      >
        <ThumbIcon className="h-3.5 w-3.5" />
      </button>
      <button
        type="button"
        aria-label="No, it didn't help"
        aria-pressed={vote === false}
        onClick={() => choose(false)}
        className={`${base} ${vote === false ? "border-storm bg-storm-soft text-storm" : "border-line hover:text-ink"}`}
      >
        <ThumbIcon down className="h-3.5 w-3.5" />
      </button>
      {vote === false && (
        <button type="button" onClick={onWantPerson} className="rounded-full border border-line px-2.5 py-1 text-ink hover:bg-sunken">
          Talk to a person
        </button>
      )}
    </div>
  );
}

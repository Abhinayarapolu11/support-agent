"use client";

import { CloudIcon } from "@/components/icons";
import type { ConfirmData } from "@/lib/events";

export function ConfirmCard({
  confirm,
  onDecision,
}: {
  confirm: ConfirmData;
  onDecision: (approve: boolean) => void;
}) {
  return (
    <div role="group" aria-label="Please confirm" className="rounded-xl border border-cloudy/50 bg-cloudy-soft p-3.5">
      <p className="eyebrow flex items-center gap-1.5 !text-cloudy">
        <CloudIcon className="h-4 w-4" /> Needs your OK
      </p>
      <p className="mt-1.5 text-sm font-medium text-ink">{confirm.summary}</p>
      <p className="mt-1 text-xs text-muted">Nothing changes until you confirm. This request expires in 10 minutes.</p>
      <div className="mt-3 flex gap-2">
        <button
          type="button"
          onClick={() => onDecision(true)}
          className="rounded-full bg-ink px-4 py-1.5 text-sm font-medium text-bg hover:opacity-90"
        >
          Confirm
        </button>
        <button
          type="button"
          onClick={() => onDecision(false)}
          className="rounded-full border border-line bg-surface px-4 py-1.5 text-sm hover:bg-sunken"
        >
          Cancel
        </button>
      </div>
    </div>
  );
}

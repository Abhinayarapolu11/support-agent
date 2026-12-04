"use client";

import { useRef, type KeyboardEvent } from "react";
import { SendIcon } from "@/components/icons";
import type { PreviewChip } from "@/lib/api";

const CHIP_TONE: Record<PreviewChip["kind"], string> = {
  invoice: "border-sky/40 text-sky",
  email: "border-clear/40 text-clear",
  card: "border-clear/40 text-clear",
  plan: "border-line text-ink",
  amount: "border-line text-ink",
};

// What the agent will pick up from the draft, shown before sending (same extraction code it runs).
export function EntityChips({ chips, warnings }: { chips: PreviewChip[]; warnings: string[] }) {
  if (chips.length === 0 && warnings.length === 0) return null;
  return (
    <div aria-live="polite" className="space-y-1.5">
      {chips.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5" data-testid="entity-chips">
          <span className="eyebrow !text-[0.6rem]">I&apos;ll use</span>
          {chips.map((c) => (
            <span key={`${c.kind}-${c.value}`} className={`readout rounded-md border bg-surface px-2 py-0.5 text-[0.72rem] ${CHIP_TONE[c.kind]}`}>
              <span className="text-muted">{c.label} </span>
              {c.value}
            </span>
          ))}
        </div>
      )}
      {warnings.map((w) => (
        <p key={w} role="alert" className="rounded-lg border border-cloudy/40 bg-cloudy-soft px-3 py-1.5 text-xs text-ink">
          {w}
        </p>
      ))}
    </div>
  );
}

export function Composer({
  value,
  onChange,
  onSend,
  disabled,
}: {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  disabled: boolean;
}) {
  const ref = useRef<HTMLTextAreaElement>(null);

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      onSend();
      ref.current?.focus();
    }
  }

  return (
    <div className="flex items-end gap-2 rounded-2xl border border-line bg-surface p-1.5 focus-within:border-sky">
      <textarea
        ref={ref}
        rows={1}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={onKeyDown}
        placeholder="Type a message…"
        aria-label="Message"
        className="min-h-[40px] flex-1 resize-none bg-transparent px-2.5 py-2 text-[0.92rem] outline-none placeholder:text-muted focus-visible:outline-none"
      />
      <button
        type="button"
        onClick={onSend}
        disabled={disabled || value.trim() === ""}
        aria-label="Send"
        className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-sky text-white hover:opacity-90 disabled:opacity-30 dark:text-bg"
      >
        <SendIcon className="h-[18px] w-[18px]" />
      </button>
    </div>
  );
}

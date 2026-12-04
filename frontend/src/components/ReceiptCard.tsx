"use client";

import { useState } from "react";
import { CopyIcon } from "@/components/icons";
import type { ReceiptData } from "@/lib/events";

export function receiptText(r: ReceiptData): string {
  return [`NimbusDesk: ${r.title}`, ...r.lines.map(([k, v]) => `${k}: ${v}`)].join("\n");
}

// A stub-style record of a completed change, with a copy button for the customer's own notes.
export function ReceiptCard({ receipt }: { receipt: ReceiptData }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(receiptText(receipt));
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // clipboard blocked: the reference is still on screen to copy by hand
    }
  }

  return (
    <section
      aria-label={`Receipt: ${receipt.title}`}
      data-testid="receipt"
      className="relative overflow-hidden rounded-xl border border-clear/40 bg-surface"
    >
      <div className="flex items-center justify-between gap-2 border-b border-dashed border-line bg-clear-soft px-3 py-2">
        <p className="text-sm font-semibold text-clear">{receipt.title}</p>
        <button
          type="button"
          onClick={copy}
          className="flex items-center gap-1 rounded-md px-2 py-0.5 text-xs text-muted hover:bg-surface hover:text-ink"
        >
          <CopyIcon className="h-3.5 w-3.5" />
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <dl className="readout grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 px-3 py-2.5 text-[0.78rem]">
        {receipt.lines.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted">{k}</dt>
            <dd className="text-right text-ink">{v}</dd>
          </div>
        ))}
      </dl>
      {receipt.rule && (
        <p className="border-t border-line px-3 py-2 text-xs text-muted">
          <span className="font-medium text-ink">Why: </span>
          {receipt.rule}
        </p>
      )}
    </section>
  );
}

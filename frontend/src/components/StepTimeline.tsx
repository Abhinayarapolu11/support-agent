"use client";

import type { StepView } from "@/store/chatReducer";

const READOUT: Record<StepView["status"], { word: string; tone: string; bar: string }> = {
  running: { word: "live", tone: "text-sky", bar: "bg-sky animate-pulse" },
  done: { word: "ok", tone: "text-clear", bar: "bg-clear" },
  failed: { word: "stop", tone: "text-storm", bar: "bg-storm" },
  skipped: { word: "skip", tone: "text-muted", bar: "bg-line" },
};

// Steps as instrument readouts: number, plain label, status. Labels only; how a step was handled
// (code or model, timings, tokens) is operator data and stays in the console.
export function StepTimeline({ steps }: { steps: StepView[] }) {
  if (steps.length === 0) return null;
  return (
    <ol className="readout overflow-hidden rounded-xl border border-line bg-sunken/60 text-[0.78rem]" aria-label="Agent steps">
      {steps.map((step, i) => {
        const r = READOUT[step.status];
        return (
          <li
            key={step.stepId}
            data-testid="step"
            data-status={step.status}
            className="flex items-center gap-3 border-b border-line/70 px-3 py-1.5 last:border-b-0"
          >
            <span aria-hidden="true" className="w-5 text-muted">{String(i + 1).padStart(2, "0")}</span>
            <span aria-hidden="true" className={`h-3 w-1 rounded-full ${r.bar}`} />
            <span className="flex-1 font-sans text-[0.82rem] text-ink">{step.label}</span>
            <span className={`uppercase tracking-wider ${r.tone}`}>
              <span className="sr-only">status: </span>{r.word}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

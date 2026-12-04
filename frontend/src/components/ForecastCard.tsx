"use client";

import { CloudIcon, CloudSunIcon, StormIcon, SunIcon } from "@/components/icons";

export type Forecast = "working" | "cloudy" | "storm" | "clear" | "idle";

const LOOK: Record<Forecast, { word: string; tone: string; Icon: typeof SunIcon }> = {
  idle: { word: "Clear skies", tone: "text-sky", Icon: SunIcon },
  working: { word: "Working on it", tone: "text-sky", Icon: CloudSunIcon },
  cloudy: { word: "Waiting on you", tone: "text-cloudy", Icon: CloudIcon },
  storm: { word: "With a person", tone: "text-storm", Icon: StormIcon },
  clear: { word: "Done", tone: "text-clear", Icon: SunIcon },
};

export function forecastOf(s: {
  busy: boolean;
  pendingConfirm: unknown;
  escalation: unknown;
  lastReceipt: unknown;
}): Forecast {
  if (s.busy) return "working";
  if (s.pendingConfirm) return "cloudy";
  if (s.escalation) return "storm";
  if (s.lastReceipt) return "clear";
  return "idle";
}

// One-line "forecast" for the request: is it moving, waiting on the customer, or with a person?
export function ForecastCard({ forecast, detail }: { forecast: Forecast; detail: string }) {
  const { word, tone, Icon } = LOOK[forecast];
  return (
    <div
      role="status"
      aria-label={`Request status: ${word}`}
      data-forecast={forecast}
      className="chart-grid flex min-w-0 flex-1 items-center gap-2.5 rounded-xl border border-line bg-surface px-3 py-2"
    >
      <Icon className={`h-6 w-6 shrink-0 ${tone} ${forecast === "working" ? "drift" : ""}`} />
      <div className="min-w-0 leading-tight">
        <p className={`eyebrow !text-[0.62rem] ${tone}`}>Forecast</p>
        <p className="truncate text-sm">
          <span className="font-semibold">{word}</span>
          <span className="text-muted"> · {detail}</span>
        </p>
      </div>
    </div>
  );
}

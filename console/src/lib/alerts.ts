// Turns provider and metric readings into operator alerts for the banner. Pure, so it is unit-tested.
import type { Metrics, Provider } from "./types";

export interface Alert {
  level: "warn" | "bad";
  text: string;
}

// Rates only mean something with a few turns behind them.
const MIN_TURNS = 5;

export function alertsFrom(providers: Provider[], metrics: Metrics | null): Alert[] {
  const alerts: Alert[] = [];
  const open = providers.filter((p) => p.circuit === "open");
  if (open.length > 0 && open.length === providers.length) {
    alerts.push({ level: "bad", text: "Every LLM provider's circuit is open. Answers fall back to quoting the policies." });
  } else if (open.length > 0) {
    alerts.push({ level: "warn", text: `Circuit open for ${open.map((p) => p.name).join(", ")}. Traffic is on the backup.` });
  }
  if (metrics && metrics.turns >= MIN_TURNS) {
    if (metrics.tool_failure_rate >= 0.2) {
      alerts.push({ level: "bad", text: `Tool failures at ${Math.round(metrics.tool_failure_rate * 100)}% in the last 15 minutes.` });
    }
    if (metrics.fallback_rate >= 0.25) {
      alerts.push({ level: "warn", text: `${Math.round(metrics.fallback_rate * 100)}% of answers used the fallback in the last 15 minutes.` });
    }
    if (metrics.escalation_rate >= 0.5) {
      alerts.push({ level: "warn", text: `Half or more of recent turns were handed to a person.` });
    }
  }
  return alerts;
}

import { describe, expect, it } from "vitest";
import { alertsFrom } from "./alerts";
import { turnAt } from "./replay";
import type { Metrics, Provider } from "./types";

const provider = (name: string, circuit: Provider["circuit"]): Provider => ({ name, model: "m", circuit, cooldown_until: null });

const metrics = (over: Partial<Metrics>): Metrics => ({
  window_s: 900, turns: 10, no_llm_share: 0.5, llm_calls: 5, input_tokens: 0, output_tokens: 0,
  cost_usd_est: 0, cost_usd_actual: 0, latency_p50_ms: 0, latency_p95_ms: 0, fallback_rate: 0,
  escalation_rate: 0, tool_failure_rate: 0, providers: {}, series: [], intent_mix: {}, guard_trips: {},
  csat_up: 0, csat_down: 0, csat: null, sessions: 0, resolved_sessions: 0, resolution_rate: 0,
  cost_per_resolution_usd_est: 0, ...over,
});

describe("alertsFrom", () => {
  it("is quiet when all is well", () => {
    expect(alertsFrom([provider("groq-main", "closed")], metrics({}))).toEqual([]);
  });

  it("warns about one open circuit and shouts when all are open", () => {
    const one = alertsFrom([provider("groq-main", "open"), provider("groq-backup", "closed")], null);
    expect(one).toEqual([{ level: "warn", text: expect.stringContaining("groq-main") }]);
    const all = alertsFrom([provider("groq-main", "open"), provider("groq-backup", "open")], null);
    expect(all[0].level).toBe("bad");
  });

  it("flags error spikes only with enough turns", () => {
    expect(alertsFrom([], metrics({ tool_failure_rate: 0.4 }))[0].level).toBe("bad");
    expect(alertsFrom([], metrics({ fallback_rate: 0.5 }))[0].text).toMatch(/fallback/);
    expect(alertsFrom([], metrics({ turns: 2, tool_failure_rate: 1 }))).toEqual([]);
  });
});

describe("turnAt", () => {
  const msgs = [
    { role: "user" as const }, { role: "assistant" as const },
    { role: "user" as const }, { role: "assistant" as const }, { role: "assistant" as const },
  ];
  it("maps a scrubber position to the turn that produced it", () => {
    expect(turnAt(msgs, 1)).toBe(0);
    expect(turnAt(msgs, 2)).toBe(0);
    expect(turnAt(msgs, 3)).toBe(1);
    expect(turnAt(msgs, 5)).toBe(1);
    expect(turnAt([], 0)).toBe(0);
  });
});

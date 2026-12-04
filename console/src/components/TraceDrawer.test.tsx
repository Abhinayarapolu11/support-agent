import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Trace } from "../lib/types";
import { TraceDrawer } from "./TraceDrawer";

const trace: Trace = {
  turn_id: "t1",
  session_id: "s1",
  mode: "chat",
  outcome: { intent: "policy_question", source: "llm", escalation: null },
  totals: { latency_ms: 800, llm_calls: 1, input_tokens: 900, output_tokens: 60, cached_tokens: 0,
    cost_usd_est: 0.00012, cost_usd_actual: 0, tool_calls: 0, code_steps: 2, llm_steps: 1 },
  spans: [
    { span_id: "a", name: "step:retrieve", kind: "retrieval", start_ms: 0, end_ms: 20, latency_ms: 20, status: "ok", meta: {}, parent_id: null },
    { span_id: "b", name: "step:generate", kind: "step", start_ms: 20, end_ms: 790, latency_ms: 770, status: "ok", meta: {}, parent_id: null },
    { span_id: "c", name: "answer", kind: "llm", start_ms: 21, end_ms: 789, latency_ms: 768, status: "ok", parent_id: "b",
      meta: { provider: "groq-main", model: "openai/gpt-oss-120b", input_tokens: 900, output_tokens: 60, cost_usd_est: 0.00012,
        prompt: [{ role: "user", content: "{\"question\":\"refund window?\"}" }], response: "14 days [E1]" } },
  ],
};

describe("TraceDrawer", () => {
  it("shows the nested waterfall and the prompt of a clicked LLM span", () => {
    render(<TraceDrawer traces={[trace]} />);
    const rows = screen.getAllByTestId("span-row");
    expect(rows.map((r) => r.getAttribute("data-depth"))).toEqual(["0", "0", "1"]);
    expect(screen.getByText("800 ms")).toBeInTheDocument();
    fireEvent.click(screen.getByText("answer"));
    const detail = screen.getByTestId("span-detail");
    expect(detail).toHaveTextContent("groq-main");
    expect(detail).toHaveTextContent("refund window?");
    expect(detail).toHaveTextContent("14 days [E1]");
  });

  it("collapses", () => {
    render(<TraceDrawer traces={[trace]} />);
    fireEvent.click(screen.getByRole("button", { name: /Traces/ }));
    expect(screen.queryAllByTestId("span-row")).toHaveLength(0);
  });
});

describe("TraceDrawer guardrails and replay focus", () => {
  const blocked: Trace = { ...trace, turn_id: "t2", outcome: { intent: "blocked", source: "template", escalation: null, guards: ["injection"] } };

  it("shows which guardrail tripped", () => {
    render(<TraceDrawer traces={[trace, blocked]} />);
    expect(screen.getByText("guard: injection")).toBeInTheDocument();
  });

  it("follows the turn the replay scrubber points at", () => {
    render(<TraceDrawer traces={[trace, blocked]} focusTurn={0} />);
    expect(screen.getByRole("button", { name: /#1 policy_question/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByText("guard: injection")).toBeNull();
  });
});

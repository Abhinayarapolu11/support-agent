import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { TraceDrawer } from "@/components/TraceDrawer";

const span = (over: object) => ({ span_id: "a", parent_id: null, name: "x", kind: "code", start_ms: 0, latency_ms: 5, status: "ok", meta: {}, ...over });
const turn = (id: string, intent: string, calls: number, spans: object[]) => ({
  turn_id: id, mode: "chat", spans, outcome: { intent },
  totals: { latency_ms: 100, llm_calls: calls, input_tokens: 300 * calls, output_tokens: 50 * calls, cost_usd_est: 0 },
});

beforeEach(() => {
  const traces = [
    turn("t1", "refund_request", 0, [span({ name: "step:verify_identity" })]),
    turn("t2", "policy_question", 1, [span({ name: "answer", kind: "llm", meta: { model: "m", input_tokens: 300, output_tokens: 50, prompt: [{ role: "system", content: "Answer from the evidence" }], response: "14 days" } })]),
  ];
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(traces))));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("loads only when opened, shows the newest turn, and can go back to an earlier one", async () => {
  render(<TraceDrawer sessionId="s1" turnsDone={2} />);
  expect(fetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Show traces" }));
  expect(await screen.findByText("Answer from the evidence")).toBeTruthy();
  expect(screen.getAllByText("350")).toHaveLength(2); // tokens: whole conversation and this turn
  fireEvent.change(screen.getByLabelText("Turn"), { target: { value: "0" } });
  expect(screen.getByText("verify identity")).toBeTruthy();
  expect(screen.getByText("Answered by code, with no LLM call.")).toBeTruthy();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByLabelText("Traces")).toBeNull();
});

// Component tests.
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { StepTimeline } from "@/components/StepTimeline";
import { ConfirmCard } from "@/components/ConfirmCard";
import { MessageBubble } from "@/components/MessageBubble";

describe("StepTimeline", () => {
  it("renders one row per step with its status and label only", () => {
    render(<StepTimeline steps={[
      { stepId: "s1", name: "verify_identity", label: "Verifying identity", status: "done" },
      { stepId: "s2", name: "generate", label: "Writing answer", status: "running" },
    ]} />);
    const rows = screen.getAllByTestId("step");
    expect(rows.map((r) => r.getAttribute("data-status"))).toEqual(["done", "running"]);
    expect(screen.getByText("Verifying identity")).toBeTruthy();
    expect(screen.queryByText("LLM")).toBeNull();
    expect(screen.queryByText("code")).toBeNull();
  });
});

describe("ConfirmCard", () => {
  it("calls onDecision", () => {
    const onDecision = vi.fn();
    render(<ConfirmCard confirm={{ action_id: "a1", action: "refund", params: {}, summary: "Refund $29.00 for INV-10001" }}
      onDecision={onDecision} />);
    expect(screen.getByText(/Refund \$29.00 for INV-10001/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onDecision.mock.calls).toEqual([[true], [false]]);
  });
});

describe("MessageBubble", () => {
  it("shows source, citations and truncation", () => {
    const { container } = render(<MessageBubble message={{ id: "m1", role: "assistant", text: "Pro refunds: 14 days.",
      mode: "voice", source: "llm", suggestions: [], truncated: true,
      citations: [{ eid: "E1", chunk_id: "refunds-pro#0", doc_id: "refunds-pro", title: "Refunds on the Pro plan" }] }} />);
    expect(container.querySelector("[data-source='llm']")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Refunds on the Pro plan/ })).toBeTruthy();
    expect(screen.getByText(/\(interrupted\)/)).toBeTruthy();
  });
});


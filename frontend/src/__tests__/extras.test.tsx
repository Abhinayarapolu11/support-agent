// Specs for the "Clear skies" extras: receipts, notices, forecast, entity chips, "Why this answer?",
// feedback, live captions and the phone handoff link.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { EntityChips } from "@/components/Composer";
import { Feedback } from "@/components/Feedback";
import { ForecastCard, forecastOf } from "@/components/ForecastCard";
import { handoffUrl } from "@/components/HandoffQR";
import { MessageBubble } from "@/components/MessageBubble";
import { ReceiptCard, receiptText } from "@/components/ReceiptCard";
import { Captions } from "@/components/VoiceOrb";
import type { TurnEvent } from "@/lib/events";
import { applyEvent, initialChatState } from "@/store/chatReducer";
import { captionWords } from "@/voice/tts";

afterEach(cleanup);

const ev = (type: TurnEvent["type"], data: Record<string, unknown>): TurnEvent => ({ type, turn_id: "t1", seq: 0, ts: 0, data });

const RECEIPT = {
  kind: "refund",
  title: "Refund issued",
  reference: "CONF-1234ABCD",
  lines: [["Invoice", "INV-10001"], ["Amount", "$29.00"], ["Confirmation", "CONF-1234ABCD"]] as [string, string][],
  rule: "Invoice INV-10001 for $29.00 is eligible for a refund.",
};

describe("reducer: receipts and notices", () => {
  it("places them before the next message", () => {
    let s = applyEvent(initialChatState, ev("notice", { level: "warning", text: "Removed a card number." }));
    s = applyEvent(s, ev("receipt", RECEIPT));
    expect(s.notices).toEqual([{ at: 0, data: { level: "warning", text: "Removed a card number." } }]);
    expect(s.receipts[0].at).toBe(0);
    expect(s.receipts[0].data.lines[1]).toEqual(["Amount", "$29.00"]);
    expect(initialChatState.receipts).toEqual([]); // not mutated
  });
});

describe("forecast", () => {
  it("picks the most pressing state", () => {
    const base = { busy: false, pendingConfirm: null, escalation: null, lastReceipt: null };
    expect(forecastOf(base)).toBe("idle");
    expect(forecastOf({ ...base, lastReceipt: RECEIPT })).toBe("clear");
    expect(forecastOf({ ...base, lastReceipt: RECEIPT, escalation: {} })).toBe("storm");
    expect(forecastOf({ ...base, escalation: {}, pendingConfirm: {} })).toBe("cloudy");
    expect(forecastOf({ ...base, busy: true, pendingConfirm: {} })).toBe("working");
  });

  it("announces itself as a status", () => {
    render(<ForecastCard forecast="cloudy" detail="Refund $29.00 for INV-10001" />);
    expect(screen.getByRole("status", { name: /Waiting on you/ })).toBeTruthy();
  });
});

describe("ReceiptCard", () => {
  it("lists the lines, the rule, and copies a plain-text record", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    render(<ReceiptCard receipt={RECEIPT} />);
    expect(screen.getByRole("region", { name: /Receipt: Refund issued/ })).toBeTruthy();
    expect(screen.getByText("$29.00")).toBeTruthy();
    expect(screen.getByText(/is eligible for a refund/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith(receiptText(RECEIPT));
    expect(receiptText(RECEIPT)).toContain("Amount: $29.00");
  });
});

describe("EntityChips", () => {
  it("shows what the agent will use and warns about full card numbers", () => {
    render(<EntityChips chips={[{ kind: "invoice", label: "Invoice", value: "INV-10001" }]}
      warnings={["That looks like a full card number."]} />);
    expect(screen.getByText("INV-10001")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toMatch(/full card number/);
  });

  it("renders nothing for an empty draft", () => {
    const { container } = render(<EntityChips chips={[]} warnings={[]} />);
    expect(container.innerHTML).toBe("");
  });
});

describe("MessageBubble: Why this answer?", () => {
  it("shows the policy sentence behind each citation", () => {
    render(<MessageBubble message={{ id: "m1", role: "assistant", text: "Pro refunds: 14 days.", mode: "chat",
      source: "llm", suggestions: [], truncated: false,
      citations: [{ eid: "E1", chunk_id: "refunds-pro#0", doc_id: "refunds-pro", title: "Refunds on the Pro plan",
        quote: "Pro customers can request a refund within 14 days of the invoice date." }] }} />);
    expect(screen.getByText("Why this answer?")).toBeTruthy();
    expect(screen.getByText(/within 14 days of the invoice date/)).toBeTruthy();
    expect(screen.getByText("From Refunds on the Pro plan")).toBeTruthy();
  });
});

describe("Feedback", () => {
  it("posts the vote and offers a person after a thumbs down", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const onWantPerson = vi.fn();
    render(<Feedback sessionId="s1" messageId="m1" onWantPerson={onWantPerson} />);
    fireEvent.click(screen.getByRole("button", { name: /didn't help/ }));
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toMatch(/\/api\/sessions\/s1\/feedback$/);
    expect(JSON.parse(init.body)).toEqual({ helpful: false, message_id: "m1" });
    fireEvent.click(screen.getByRole("button", { name: "Talk to a person" }));
    expect(onWantPerson).toHaveBeenCalled();
    vi.unstubAllGlobals();
  });
});

describe("live captions", () => {
  it("marks spoken words and the current one", () => {
    const words = captionWords({ text: "Refunds take five days", spoken: 12 });
    expect(words.map((w) => w.spoken)).toEqual([true, true, false, false]); // "take" is being spoken
    expect(words.map((w) => w.current)).toEqual([false, true, false, false]);
    expect(captionWords({ text: "All of it", spoken: 9 }).every((w) => w.spoken)).toBe(true);
  });

  it("keeps the full sentence for screen readers", () => {
    render(<Captions caption={{ text: "Refunds take five days", spoken: 7 }} />);
    expect(screen.getByTestId("captions").textContent).toContain("Refunds take five days");
  });
});

describe("phone handoff", () => {
  it("links to the same session on /support", () => {
    expect(handoffUrl("https://nimbus.example", "abc 123")).toBe("https://nimbus.example/support?s=abc%20123");
  });
});

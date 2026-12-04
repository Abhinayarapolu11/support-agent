// Pure logic tests.
import { describe, expect, it } from "vitest";
import { createSSEParser } from "@/lib/sse";
import { formatMs, formatTokens, formatUsd } from "@/lib/format";
import { addUserMessage, applyEvent, initialChatState, type ChatState } from "@/store/chatReducer";
import { initialVoiceState, voiceReducer, type VoiceEvent, type VoiceState } from "@/voice/bargeIn";
import { computeRms, toBars } from "@/voice/level";
import type { TurnEvent } from "@/lib/events";

let seq = 0;
const ev = (type: TurnEvent["type"], data: any = {}): TurnEvent => ({ type, turn_id: "t1", seq: seq++, ts: 0, data });
const run = (events: TurnEvent[], s: ChatState = initialChatState) => events.reduce(applyEvent, s);

describe("sse parser", () => {
  it("parses events split across chunks, CRLF and comments", () => {
    const p = createSSEParser();
    const a = JSON.stringify(ev("token", { text: "Hi" }));
    const b = JSON.stringify(ev("done", { interrupted: false }));
    expect(p.feed(`event: token\ndata: ${a.slice(0, 10)}`)).toEqual([]);
    const out = p.feed(`${a.slice(10)}\n\n: keepalive\n\nevent: done\r\ndata: ${b}\r\n\r\n`);
    expect(out.map((e) => e.type)).toEqual(["token", "done"]);
    expect(out[0].data.text).toBe("Hi");
  });
});

describe("format", () => {
  it("formats ms, usd, tokens", () => {
    expect(formatMs(842)).toBe("842 ms");
    expect(formatMs(1530)).toBe("1.53 s");
    expect(formatUsd(0)).toBe("$0.00");
    expect(formatUsd(0.000123)).toBe("$0.000123");
    expect(formatUsd(1.5)).toBe("$1.50");
    expect(formatTokens(1234)).toBe("1,234");
  });
});

describe("chat reducer", () => {
  it("runs a full streamed turn without mutating input", () => {
    const start = addUserMessage(initialChatState, "refund policy?", "chat");
    const frozen = JSON.stringify(start);
    const s = run([
      ev("turn_started", { session_id: "s", mode: "chat" }),
      ev("step", { step_id: "s1", name: "retrieve", label: "Searching policies", status: "running", handled_by: "code" }),
      ev("step", { step_id: "s1", name: "retrieve", label: "Searching policies", status: "done", handled_by: "code" }),
      ev("token", { text: "Pro " }),
      ev("token", { text: "plans" }),
    ], start);
    expect(JSON.stringify(start)).toBe(frozen);
    expect(s.busy).toBe(true);
    expect(s.steps).toHaveLength(1);
    expect(s.steps[0].status).toBe("done");
    expect(s.streaming).toBe("Pro plans");
    const done = run([
      ev("message", { message_id: "m1", text: "Pro plans can be refunded.", source: "llm",
        citations: [{ eid: "E1", chunk_id: "c", doc_id: "refunds-pro", title: "Refunds" }], suggestions: [] }),
      ev("trace" as any, { turn_id: "t1", spans: [], totals: {} }),   // operator-only: ignored if it ever arrives
      ev("done", { interrupted: false }),
    ], s);
    expect(done.messages.map((m) => m.role)).toEqual(["user", "assistant"]);
    expect(done.messages[1]).toMatchObject({ id: "m1", source: "llm", truncated: false, mode: "chat" });
    expect(done.streaming).toBeNull();
    expect(done.busy).toBe(false);
    expect("traces" in done).toBe(false);
  });

  it("handles confirm, escalation, reset, error and interrupts", () => {
    const s = run([
      ev("turn_started", { session_id: "s", mode: "voice" }),
      ev("confirm_request", { action_id: "a1", action: "refund", params: {}, summary: "Refund $29" }),
      ev("escalation", { ticket_id: "TCK-0001", reason: "user_request", summary: "x" }),
      ev("token", { text: "abc" }),
      ev("stream_reset", {}),
      ev("token", { text: "Partial answ" }),
      ev("error", { code: "x", message: "oops", recoverable: true }),
      ev("done", { interrupted: true }),
    ]);
    expect(s.pendingConfirm?.action_id).toBe("a1");
    expect(s.escalation?.ticket_id).toBe("TCK-0001");
    expect(s.error).toBe("oops");
    expect(s.messages.at(-1)).toMatchObject({ text: "Partial answ", truncated: true, mode: "voice" });
    expect(addUserMessage(s, "yes", "voice").pendingConfirm).toBeNull();
    expect(applyEvent(s, ev("turn_started", { session_id: "s", mode: "chat" })).steps).toEqual([]);
  });
});

describe("voice barge-in reducer", () => {
  const step = (s: VoiceState, e: VoiceEvent) => voiceReducer(s, e);
  it("follows the happy path", () => {
    let r = step(initialVoiceState, { type: "toggle_on" });
    expect(r.state.phase).toBe("listening");
    expect(r.effects).toEqual([{ type: "startRecognition" }]);
    r = step(r.state, { type: "interim", text: "what is" });
    expect(r.state.interim).toBe("what is");
    r = step(r.state, { type: "final", text: "what is my plan" });
    expect(r.state).toMatchObject({ phase: "thinking", interim: "" });
    expect(r.effects).toEqual([{ type: "sendUtterance", text: "what is my plan" }]);
    r = step(r.state, { type: "speak", text: "You are on Pro." });
    expect(r.state.phase).toBe("speaking");
    expect(r.effects).toEqual([{ type: "speak", text: "You are on Pro." }]);
    r = step(r.state, { type: "speech_ended" });
    expect(r.state.phase).toBe("thinking");
    r = step(r.state, { type: "speak", text: "Anything else?" });
    r = step(r.state, { type: "server_done" });
    expect(r.state).toMatchObject({ phase: "speaking", serverDone: true });
    r = step(r.state, { type: "speech_ended" });
    expect(r.state.phase).toBe("listening");
  });

  it("handles barge-in, blank finals and toggle off", () => {
    const speaking: VoiceState = { phase: "speaking", interim: "", serverDone: false };
    expect(step(speaking, { type: "user_speech_start" })).toEqual({
      state: { phase: "listening", interim: "", serverDone: false },
      effects: [{ type: "cancelSpeech" }, { type: "sendInterrupt" }],
    });
    const thinking: VoiceState = { phase: "thinking", interim: "", serverDone: false };
    expect(step(thinking, { type: "user_speech_start" }).effects).toEqual([{ type: "sendInterrupt" }]);
    expect(step(thinking, { type: "server_done" }).state.phase).toBe("listening");
    expect(step(speaking, { type: "final", text: "stop, cancel that" }).effects).toEqual([
      { type: "cancelSpeech" }, { type: "sendUtterance", text: "stop, cancel that" }]);
    const listening: VoiceState = { phase: "listening", interim: "", serverDone: false };
    expect(step(listening, { type: "final", text: "   " })).toEqual({ state: listening, effects: [] });
    expect(step(listening, { type: "user_speech_start" })).toEqual({ state: listening, effects: [] });
    expect(step(speaking, { type: "toggle_off" })).toEqual({
      state: { phase: "idle", interim: "", serverDone: false },
      effects: [{ type: "stopRecognition" }, { type: "cancelSpeech" }],
    });
    expect(step(initialVoiceState, { type: "toggle_off" }).effects).toEqual([]);
  });
});

describe("audio level", () => {
  it("computes rms and bars", () => {
    expect(computeRms(new Uint8Array(64).fill(128))).toBe(0);
    const loud = new Uint8Array(64).map((_, i) => (i % 2 ? 255 : 0));
    expect(computeRms(loud)).toBeCloseTo(0.996, 2);
    const bars = toBars(new Uint8Array([128, 128, 0, 255]), 2);
    expect(bars).toHaveLength(2);
    expect(bars[0]).toBe(0);
    expect(bars[1]).toBeGreaterThan(0.9);
    expect(bars[1]).toBeLessThanOrEqual(1);
  });
});

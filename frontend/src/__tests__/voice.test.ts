// Voice mode: finding speech in the microphone signal, and a speaker that can be interrupted.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initialVoiceState, voiceReducer } from "@/voice/bargeIn";
import { isStopWord, shouldDropFinal } from "@/voice/echo";
import { Speaker } from "@/voice/tts";
import { encodeWav, Vad } from "@/voice/vad";

const MS = 20;
function feed(vad: Vad, level: number, ms: number, agent = false) {
  const events: string[] = [];
  for (let t = 0; t < ms; t += MS) {
    const e = vad.push(level, MS, agent);
    if (e) events.push(e);
  }
  return events;
}

describe("speech detection", () => {
  it("finds one utterance and survives a short pause inside it", () => {
    const vad = new Vad();
    expect(feed(vad, 0.002, 1000)).toEqual([]);
    expect(feed(vad, 0.08, 800)).toEqual(["start"]);
    expect(feed(vad, 0.002, 500)).toEqual([]);
    expect(feed(vad, 0.08, 500)).toEqual([]);
    expect(feed(vad, 0.002, 1000)).toEqual(["end"]);
  });

  it("ignores a click", () => {
    const vad = new Vad();
    expect(feed(vad, 0.3, 60)).toEqual([]);
    expect(feed(vad, 0.002, 1500)).toEqual([]);
  });

  it("does not hear the agent's own voice as an interruption, but does hear the customer over it", () => {
    const vad = new Vad();
    expect(feed(vad, 0.05, 3000, true)).toEqual([]);
    expect(feed(vad, 0.2, 400, true)).toEqual(["start"]);
  });

  it("is harder to interrupt after a false alarm", () => {
    const vad = new Vad();
    vad.falseAlarm();
    feed(vad, 0.05, 1000, true);
    expect(feed(vad, 0.12, 600, true)).toEqual([]);
  });

  it("writes 16 kHz mono WAV", async () => {
    const wav = encodeWav(new Float32Array(48_000), 48_000);
    expect(wav.size).toBe(44 + 16_000 * 2);
  });
});

describe("speaker", () => {
  let said: { text: string; onstart?: () => void; onend?: () => void; onboundary?: (e: object) => void }[];
  beforeEach(() => {
    said = [];
    vi.useFakeTimers();
    vi.stubGlobal("SpeechSynthesisUtterance", class { constructor(public text: string) {} });
    vi.stubGlobal("speechSynthesis", { speak: (u: never) => said.push(u), cancel: () => undefined, getVoices: () => [] });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("goes quiet when held and carries on from the same word", () => {
    const ended = vi.fn();
    const s = new Speaker(ended);
    s.speak("Refunds take five days.");
    said[0].onstart?.();
    said[0].onboundary?.({ name: "word", charIndex: 13, charLength: 4 });
    s.hold();
    expect(s.audible).toBe(false);
    said[0].onend?.(); // late event from the cancelled utterance
    expect(ended).not.toHaveBeenCalled();
    s.resume();
    expect(said[1].text).toBe("five days.");
    said[1].onend?.();
    expect(ended).toHaveBeenCalledTimes(1);
  });

  it("does not start talking while the customer is talking", () => {
    const s = new Speaker(() => undefined);
    s.hold();
    s.speak("Hello.");
    expect(said).toHaveLength(0);
    s.resume();
    expect(said).toHaveLength(1);
  });

  it("moves on when the browser has no voice", () => {
    const ended = vi.fn();
    const noVoice = vi.fn();
    new Speaker(ended, undefined, noVoice).speak("Hello.");
    vi.advanceTimersByTime(5000);
    expect(noVoice).toHaveBeenCalledTimes(1);
    expect(ended).toHaveBeenCalledTimes(1);
  });
});

describe("voice controls", () => {
  it("treats a bare stop word as be quiet, not as an answer", () => {
    expect(isStopWord("Stop.")).toBe(true);
    expect(isStopWord("Hold on")).toBe(true);
    expect(isStopWord("Stop my subscription")).toBe(false);
    expect(isStopWord("No.")).toBe(false);
  });

  it("drops a short echo of the agent but keeps real short answers", () => {
    const agent = "Hello, I'm listening. How can I help? Reply yes or no.";
    expect(shouldDropFinal("I'm listening.", agent, true)).toBe(true);
    expect(shouldDropFinal("Yes.", agent, true)).toBe(false);
    expect(shouldDropFinal("Yes please.", agent, true)).toBe(false);
    expect(shouldDropFinal("I'm listening.", agent, false)).toBe(false);
  });

  it("answers a pressed Confirm button aloud", () => {
    const listening = { ...initialVoiceState, phase: "listening" as const };
    const r = voiceReducer(listening, { type: "confirm", actionId: "a1", approve: true });
    expect(r.state.phase).toBe("thinking");
    expect(r.effects).toContainEqual({ type: "sendConfirm", actionId: "a1", approve: true });
  });
});

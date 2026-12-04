// Voice state machine with barge-in. Pure: returns the next state and side effects.

export type VoicePhase = "idle" | "listening" | "thinking" | "speaking";

export interface VoiceState {
  phase: VoicePhase;
  interim: string;
  serverDone: boolean;
}

export type VoiceEvent =
  | { type: "toggle_on" }
  | { type: "toggle_off" }
  | { type: "interim"; text: string }
  | { type: "final"; text: string }
  | { type: "confirm"; actionId: string; approve: boolean }
  | { type: "user_speech_start" }
  | { type: "speak"; text: string }
  | { type: "speech_ended" }
  | { type: "server_done" };

export type Effect =
  | { type: "startRecognition" }
  | { type: "stopRecognition" }
  | { type: "cancelSpeech" }
  | { type: "sendInterrupt" }
  | { type: "sendUtterance"; text: string }
  | { type: "sendConfirm"; actionId: string; approve: boolean }
  | { type: "speak"; text: string };

export const initialVoiceState: VoiceState = { phase: "idle", interim: "", serverDone: false };

const idle = (phase: VoicePhase) => phase === "idle";

export function voiceReducer(s: VoiceState, e: VoiceEvent): { state: VoiceState; effects: Effect[] } {
  const unchanged = { state: s, effects: [] as Effect[] };

  switch (e.type) {
    case "toggle_on":
      if (!idle(s.phase)) return unchanged;
      return {
        state: { phase: "listening", interim: "", serverDone: false },
        effects: [{ type: "startRecognition" }],
      };

    case "toggle_off":
      if (idle(s.phase)) return unchanged;
      return {
        state: { phase: "idle", interim: "", serverDone: false },
        effects: [{ type: "stopRecognition" }, { type: "cancelSpeech" }],
      };

    case "interim":
      if (idle(s.phase)) return unchanged;
      return { state: { ...s, interim: e.text }, effects: [] };

    case "final": {
      if (e.text.trim() === "" || idle(s.phase)) return unchanged;
      const next: VoiceState = { phase: "thinking", interim: "", serverDone: false };
      if (s.phase === "listening") {
        return { state: next, effects: [{ type: "sendUtterance", text: e.text }] };
      }
      return {
        state: next,
        effects: [{ type: "cancelSpeech" }, { type: "sendUtterance", text: e.text }],
      };
    }

    // The customer pressed Confirm or Cancel on the card while in voice mode: answer aloud too.
    case "confirm":
      if (idle(s.phase)) return unchanged;
      return {
        state: { phase: "thinking", interim: "", serverDone: false },
        effects: [{ type: "cancelSpeech" }, { type: "sendConfirm", actionId: e.actionId, approve: e.approve }],
      };

    case "speak":
      if (s.phase !== "thinking" && s.phase !== "speaking") return unchanged;
      return { state: { ...s, phase: "speaking" }, effects: [{ type: "speak", text: e.text }] };

    case "server_done":
      if (s.phase === "thinking") {
        return { state: { ...s, phase: "listening" }, effects: [] };
      }
      if (s.phase === "speaking") {
        return { state: { ...s, serverDone: true }, effects: [] };
      }
      return unchanged;

    case "speech_ended":
      if (s.phase !== "speaking") return unchanged;
      return { state: { ...s, phase: s.serverDone ? "listening" : "thinking" }, effects: [] };

    case "user_speech_start":
      if (s.phase === "speaking") {
        return {
          state: { phase: "listening", interim: "", serverDone: false },
          effects: [{ type: "cancelSpeech" }, { type: "sendInterrupt" }],
        };
      }
      if (s.phase === "thinking") {
        return {
          state: { phase: "listening", interim: "", serverDone: false },
          effects: [{ type: "sendInterrupt" }],
        };
      }
      return unchanged;

    default:
      return unchanged;
  }
}

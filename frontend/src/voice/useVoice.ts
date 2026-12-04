"use client";

// Voice mode. The microphone finds each thing the customer says, the server turns it into text, the
// reply is spoken. Talking over the agent makes it go quiet at once; if that sound was only the agent's
// own voice in the microphone, it carries on from the same word.
import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { API_URL, transcribe } from "@/lib/api";
import type { TurnEvent } from "@/lib/events";
import { useChatStore } from "@/store/chatStore";
import type { Effect, VoiceEvent, VoiceState } from "@/voice/bargeIn";
import { initialVoiceState, voiceReducer } from "@/voice/bargeIn";
import { isStopWord, shouldDropFinal } from "@/voice/echo";
import { micErrorText, micProblem, openMic, type Mic } from "@/voice/mic";
import { createRecognizer, speechRecognitionSupported } from "@/voice/speech";
import { Speaker, type Caption } from "@/voice/tts";

// After the agent stops speaking, its last words can still be in the recording for a moment.
const ECHO_TAIL_MS = 1200;
const GREETING = "Hello, I'm listening. How can I help?";

function reduce(state: VoiceState, event: VoiceEvent): VoiceState {
  return voiceReducer(state, event).state;
}

interface Session {
  speaker: Speaker;
  socket: WebSocket;
  outbox: string[]; // messages waiting for the socket to open
  mic: Mic | null;
  recognizer: ReturnType<typeof createRecognizer>;
  userTalking: boolean;
  heard: string; // what the browser's own recognition made of the current utterance
}

export function useVoice(sessionId: string | null) {
  const [state, dispatch] = useReducer(reduce, initialVoiceState);
  const [caption, setCaption] = useState<Caption | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const live = useRef<Session | null>(null);
  const stateRef = useRef(state);
  const spokenRef = useRef(""); // what the agent has said since the customer last spoke
  const speechEndedAt = useRef(0);
  const staleTurn = useRef<string | null>(null); // a turn the customer interrupted: ignore the rest of it

  const agentAudible = () =>
    Boolean(live.current?.speaker.audible) || Date.now() - speechEndedAt.current < ECHO_TAIL_MS;

  const transmit = (message: object) => {
    const s = live.current;
    if (!s) return;
    const text = JSON.stringify(message);
    if (s.socket.readyState === WebSocket.OPEN) s.socket.send(text);
    else s.outbox.push(text);
  };

  // The server stops a turn that is interrupted without saying so; close it on screen too.
  const dropCurrentTurn = () => {
    const turn = useChatStore.getState().currentTurnId;
    if (!turn) return;
    staleTurn.current = turn;
    useChatStore.getState().handleEvent({ type: "done", turn_id: turn, seq: 0, ts: 0, data: { interrupted: true } });
  };

  const run = useCallback((effects: Effect[]) => {
    const s = live.current;
    for (const effect of effects) {
      switch (effect.type) {
        case "startRecognition":
          s?.recognizer?.start();
          break;
        case "stopRecognition":
          s?.recognizer?.stop();
          break;
        case "cancelSpeech":
          s?.speaker.cancel();
          speechEndedAt.current = Date.now();
          break;
        case "sendInterrupt":
          dropCurrentTurn();
          transmit({ type: "interrupt" });
          break;
        case "sendUtterance":
          s?.speaker.cancel();
          dropCurrentTurn();
          spokenRef.current = "";
          useChatStore.getState().userMessage(effect.text, "voice");
          transmit({ type: "user_utterance", text: effect.text });
          break;
        case "sendConfirm":
          dropCurrentTurn();
          spokenRef.current = "";
          transmit({ type: "confirm", action_id: effect.actionId, approve: effect.approve });
          break;
        case "speak":
          spokenRef.current = `${spokenRef.current} ${effect.text}`;
          s?.speaker.speak(effect.text);
          break;
      }
    }
  }, []);

  const send = useCallback(
    (event: VoiceEvent) => {
      const result = voiceReducer(stateRef.current, event);
      stateRef.current = result.state;
      dispatch(event);
      run(result.effects);
    },
    [run],
  );

  const stop = useCallback(() => {
    const s = live.current;
    if (!s) return;
    send({ type: "toggle_off" });
    live.current = null;
    s.mic?.close();
    s.socket.onclose = null;
    s.socket.close();
    spokenRef.current = "";
    setCaption(null);
  }, [send]);

  const start = useCallback(async () => {
    if (!sessionId || live.current) return;
    const cannot = micProblem();
    setProblem(cannot);
    if (cannot) return;

    const fail = (text: string) => {
      stop();
      setProblem(text);
    };
    const speaker = new Speaker(
      () => {
        speechEndedAt.current = Date.now();
        send({ type: "speech_ended" });
      },
      setCaption,
      () => setProblem("This browser has no voice to speak with, so replies are shown as text."),
    );
    const socket = new WebSocket(
      `${API_URL.replace(/^http/, "ws")}/api/voice?session_id=${encodeURIComponent(sessionId)}`);
    const s: Session = { speaker, socket, outbox: [], mic: null, recognizer: null, userTalking: false, heard: "" };
    live.current = s;
    socket.onopen = () => s.outbox.splice(0).forEach((m) => socket.send(m));
    socket.onclose = () => fail("The voice connection was lost. Turn voice on to reconnect.");
    socket.onmessage = (msg) => {
      const event = JSON.parse(String(msg.data)) as TurnEvent;
      if (event.turn_id === staleTurn.current) return;
      useChatStore.getState().handleEvent(event);
      if (event.type === "speak") send({ type: "speak", text: String(event.data.text ?? "") });
      else if (event.type === "done") send({ type: "server_done" });
    };
    // Browsers only allow speech that starts from a tap, so greet now, before waiting for the mic.
    spokenRef.current = GREETING;
    speaker.speak(GREETING);

    if (speechRecognitionSupported()) {
      let finals = "";
      s.recognizer = createRecognizer({
        onFinal: (text) => {
          finals = `${finals} ${text}`.trim();
          s.heard = finals;
        },
        onInterim: (text) => {
          if (!s.userTalking) {
            finals = "";
            return;
          }
          s.heard = `${finals} ${text}`.trim();
          send({ type: "interim", text: s.heard });
        },
        onSpeechStart: () => undefined,
      });
    }

    let overAgent = false;
    const onStart = () => {
      overAgent = speaker.busy || agentAudible();
      s.userTalking = true;
      s.heard = "";
      speaker.hold();
    };
    const onEnd = async (wav: Blob) => {
      const wasOverAgent = overAgent;
      const backup = s.heard;
      s.userTalking = false;
      let text: string;
      try {
        text = await transcribe(sessionId, wav);
        if (live.current === s) setProblem(null);
      } catch {
        text = backup;
        if (!text && live.current === s) setProblem("I couldn't make that out just now. Please say it again, or type it.");
      }
      if (live.current !== s) return;
      const spoken = text.trim();
      if (!spoken || shouldDropFinal(spoken, spokenRef.current, wasOverAgent)) {
        if (wasOverAgent) s.mic?.falseAlarm();
        send({ type: "interim", text: "" });
        if (!s.userTalking) speaker.resume();
      } else if (wasOverAgent && isStopWord(spoken)) {
        speaker.cancel();
        send({ type: "user_speech_start" });
      } else {
        send({ type: "final", text: spoken });
      }
    };
    try {
      const mic = await openMic({ agentAudible: () => speaker.audible, onStart, onEnd });
      if (live.current !== s) {
        mic.close(); // turned off while the browser was asking for permission
        return;
      }
      s.mic = mic;
      send({ type: "toggle_on" });
    } catch (err) {
      speaker.cancel();
      if (live.current === s) fail(micErrorText(err));
    }
  }, [sessionId, send, stop]);

  useEffect(() => () => stop(), [stop]);

  return {
    active: state.phase !== "idle",
    // The greeting plays while the state machine is already listening.
    phase: caption && state.phase === "listening" ? ("speaking" as const) : state.phase,
    interim: state.interim,
    caption,
    problem,
    start,
    stop,
    samples: useCallback(() => live.current?.mic?.samples() ?? null, []),
    say: useCallback((text: string) => send({ type: "final", text }), [send]),
    confirm: useCallback((actionId: string, approve: boolean) => send({ type: "confirm", actionId, approve }), [send]),
  };
}

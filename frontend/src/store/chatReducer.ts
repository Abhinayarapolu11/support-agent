// Pure reducer for the chat screen. Never mutates its input.
import type { Citation, ConfirmData, EscalationData, NoticeData, ReceiptData, TurnEvent } from "@/lib/events";

export interface UIMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  mode: "chat" | "voice";
  source?: "template" | "llm" | "fallback";
  citations: Citation[];
  suggestions: string[];
  truncated: boolean;
}

export interface StepView {
  stepId: string;
  name: string;
  label: string;
  status: "running" | "done" | "failed" | "skipped";
}

// Receipts and notices sit in the conversation just before message number `at`.
export interface Placed<T> {
  at: number;
  data: T;
}

export interface ChatState {
  messages: UIMessage[];
  receipts: Placed<ReceiptData>[];
  notices: Placed<NoticeData>[];
  steps: StepView[];
  streaming: string | null;
  pendingConfirm: ConfirmData | null;
  escalation: EscalationData | null;
  error: string | null;
  busy: boolean;
  turnsDone: number;
  currentTurnId: string | null;
  mode: "chat" | "voice";
}

export const initialChatState: ChatState = {
  messages: [],
  receipts: [],
  notices: [],
  steps: [],
  streaming: null,
  pendingConfirm: null,
  escalation: null,
  error: null,
  busy: false,
  turnsDone: 0,
  currentTurnId: null,
  mode: "chat",
};

export function addUserMessage(s: ChatState, text: string, mode: "chat" | "voice"): ChatState {
  const message: UIMessage = {
    id: `u-${s.messages.length}`,
    role: "user",
    text,
    mode,
    citations: [],
    suggestions: [],
    truncated: false,
  };
  return { ...s, messages: [...s.messages, message], pendingConfirm: null };
}

export function applyEvent(s: ChatState, e: TurnEvent): ChatState {
  // Event payloads are untyped JSON from the backend; this is the one place they are read.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const d: Record<string, any> = e.data ?? {};
  switch (e.type) {
    case "turn_started":
      return {
        ...s,
        busy: true,
        currentTurnId: e.turn_id,
        mode: d.mode === "voice" ? "voice" : "chat",
        steps: [],
        streaming: null,
        escalation: null, // the ticket stays in the message above; the next turn starts fresh
        error: null,
      };

    case "step": {
      const step: StepView = {
        stepId: d.step_id,
        name: d.name,
        label: d.label,
        status: d.status,
      };
      const index = s.steps.findIndex((x) => x.stepId === step.stepId);
      const steps =
        index === -1 ? [...s.steps, step] : s.steps.map((x, i) => (i === index ? step : x));
      return { ...s, steps };
    }

    case "token":
      return { ...s, streaming: (s.streaming ?? "") + (d.text ?? "") };

    case "stream_reset":
      return { ...s, streaming: "" };

    case "message": {
      const message: UIMessage = {
        id: d.message_id,
        role: "assistant",
        text: d.text,
        mode: s.mode,
        source: d.source,
        citations: d.citations ?? [],
        suggestions: d.suggestions ?? [],
        truncated: false,
      };
      return { ...s, messages: [...s.messages, message], streaming: null };
    }

    case "confirm_request":
      return {
        ...s,
        pendingConfirm: {
          action_id: d.action_id,
          action: d.action,
          params: d.params ?? {},
          summary: d.summary,
        },
      };

    case "escalation":
      return { ...s, escalation: { ticket_id: d.ticket_id, reason: d.reason, summary: d.summary } };

    case "receipt": {
      const receipt: ReceiptData = {
        kind: String(d.kind ?? "action"),
        title: String(d.title ?? "Done"),
        reference: String(d.reference ?? ""),
        lines: Array.isArray(d.lines) ? d.lines.map((l: unknown[]) => [String(l[0]), String(l[1])]) : [],
        rule: d.rule ?? null,
      };
      return { ...s, receipts: [...s.receipts, { at: s.messages.length, data: receipt }] };
    }

    case "notice":
      return {
        ...s,
        notices: [
          ...s.notices,
          { at: s.messages.length, data: { level: d.level === "info" ? "info" : "warning", text: String(d.text ?? "") } },
        ],
      };

    case "error":
      return { ...s, error: d.message ?? "Something went wrong." };

    case "done": {
      let messages = s.messages;
      if (d.interrupted && s.streaming && s.streaming.length > 0) {
        const partial: UIMessage = {
          id: `partial-${e.turn_id}`,
          role: "assistant",
          text: s.streaming,
          mode: s.mode,
          citations: [],
          suggestions: [],
          truncated: true,
        };
        messages = [...messages, partial];
      }
      return { ...s, messages, streaming: null, busy: false, turnsDone: s.turnsDone + 1, currentTurnId: null };
    }

    default:
      return s;
  }
}

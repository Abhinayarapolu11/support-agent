// Backend calls. Chat streams over SSE using fetch + ReadableStream.
import type { Citation, TurnEvent } from "@/lib/events";
import { createSSEParser } from "@/lib/sse";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, init);
  if (!res.ok) throw new Error(`${path} failed with ${res.status}`);
  return (await res.json()) as T;
}

export async function createSession(): Promise<string> {
  const body = await json<{ session_id: string }>("/api/sessions", { method: "POST" });
  return body.session_id;
}

export interface SessionMessage {
  role: "user" | "assistant";
  text: string;
  mode: "chat" | "voice";
  source?: string | null;
  citations?: Citation[];
  truncated?: boolean;
}

export interface SessionView {
  session_id: string;
  verified: boolean;
  customer_name: string | null;
  tier: string | null;
  messages: SessionMessage[];
}

export function getSession(sessionId: string): Promise<SessionView> {
  return json<SessionView>(`/api/sessions/${sessionId}`);
}

/** Text of one recorded utterance; "" when no words were heard. Throws when the server can't transcribe. */
export async function transcribe(sessionId: string, wav: Blob): Promise<string> {
  const path = `/api/voice/transcribe?session_id=${encodeURIComponent(sessionId)}`;
  return (await json<{ text: string }>(path, { method: "POST", body: wav })).text;
}

export async function sendChat(
  sessionId: string,
  text: string,
  onEvent: (event: TurnEvent) => void,
  confirm?: { action_id: string; approve: boolean },
): Promise<void> {
  const res = await fetch(`${API_URL}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, text, confirm: confirm ?? null }),
  });
  if (!res.ok || !res.body) throw new Error(`chat failed with ${res.status}`);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  const parser = createSSEParser();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    for (const event of parser.feed(decoder.decode(value, { stream: true }))) {
      onEvent(event);
    }
  }
}

export const getDocs = () =>
  json<{ doc_id: string; title: string; tier: string; topic: string }[]>("/api/kb/docs");
export const getDoc = (docId: string) =>
  json<{ doc_id: string; title: string; tier: string; topic: string; markdown: string }>(
    `/api/kb/docs/${docId}`,
  );
export const getPersonas = () =>
  json<{ customer_id: string; name: string; email: string; tier: string; card_last4: string }[]>(
    "/api/demo/customers",
  );
export interface PreviewChip {
  kind: "invoice" | "email" | "card" | "plan" | "amount";
  label: string;
  value: string;
}

// What the agent will pick up from a draft (same extraction code it runs; nothing is stored).
export const previewEntities = (text: string, signal?: AbortSignal) =>
  json<{ chips: PreviewChip[]; warnings: string[] }>("/api/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
    signal,
  });

export const sendFeedback = (sessionId: string, helpful: boolean, messageId: string) =>
  json<{ ok: boolean }>(`/api/sessions/${sessionId}/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ helpful, message_id: messageId }),
  });

export interface StatusView {
  overall: "operational" | "degraded" | "outage";
  components: { name: string; state: "operational" | "degraded" | "outage"; note?: string | null }[];
  incidents: { title: string; state: string; update?: string | null }[];
  history?: { title: string; date: string; duration?: string | null; summary?: string | null }[];
  updated: string | null;
}

export const getStatus = () => json<StatusView>("/api/status");

export interface Span {
  span_id: string;
  parent_id: string | null;
  name: string;
  kind: "code" | "llm" | "tool" | "retrieval" | "step" | "guard";
  start_ms: number;
  latency_ms: number;
  status: "ok" | "error";
  meta: {
    prompt?: { role: string; content: string }[];
    response?: string;
    model?: string;
    input_tokens?: number;
    output_tokens?: number;
    [key: string]: unknown;
  };
}

export interface Trace {
  turn_id: string;
  mode: string;
  spans: Span[];
  totals: { latency_ms: number; llm_calls: number; input_tokens: number; output_tokens: number; cost_usd_est: number };
  outcome?: { intent?: string | null };
}

/** How this conversation's answers were made. 404 when the server has SHOW_TRACES off. */
export const getTraces = (sessionId: string) => json<Trace[]>(`/api/sessions/${sessionId}/traces`);

// Operator calls (chaos, metrics, other people's sessions) live in the console app served by the backend, not here.

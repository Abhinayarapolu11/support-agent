// Shapes returned by /api/console/* (backend app/api/console.py).

export interface Span {
  span_id: string;
  name: string;
  kind: "code" | "llm" | "tool" | "retrieval" | "step" | "guard";
  start_ms: number;
  end_ms: number;
  latency_ms: number;
  status: "ok" | "error";
  meta: Record<string, unknown>;
  parent_id: string | null;
}

export interface Totals {
  latency_ms: number;
  llm_calls: number;
  input_tokens: number;
  output_tokens: number;
  cached_tokens: number;
  cost_usd_est: number;
  cost_usd_actual: number;
  tool_calls: number;
  code_steps: number;
  llm_steps: number;
}

export interface Trace {
  turn_id: string;
  session_id: string;
  mode: string;
  spans: Span[];
  totals: Totals;
  outcome?: { intent?: string | null; source?: string | null; escalation?: string | null; guards?: string[] };
  recorded_at?: number;
}

export interface SessionRow {
  session_id: string;
  created_at: number;
  updated_at: number;
  customer_name: string | null;
  tier: string | null;
  verified: boolean;
  locked: boolean;
  escalated: boolean;
  ticket_id: string | null;
  turns: number;
  last_message: string;
  feedback_up?: number;
  feedback_down?: number;
  guard_trips?: number;
  actions_done?: number;
}

export interface Message {
  role: "user" | "assistant";
  text: string;
  mode: "chat" | "voice";
  ts: number;
  truncated: boolean;
  source: string | null;
}

export interface SessionDetail {
  session: SessionRow;
  messages: Message[];
  traces: Trace[];
}

export interface Metrics {
  window_s: number;
  turns: number;
  no_llm_share: number;
  llm_calls: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd_est: number;
  cost_usd_actual: number;
  latency_p50_ms: number;
  latency_p95_ms: number;
  fallback_rate: number;
  escalation_rate: number;
  tool_failure_rate: number;
  providers: Record<string, number>;
  series: { minute: number; turns: number; avg_latency_ms: number }[];
  intent_mix: Record<string, number>;
  guard_trips: Record<string, number>;
  // From the session list: customer satisfaction ("Did this solve it?") and cost per resolution.
  csat_up: number;
  csat_down: number;
  csat: number | null;
  sessions: number;
  resolved_sessions: number;
  resolution_rate: number;
  cost_per_resolution_usd_est: number;
}

export interface Ticket {
  ticket_id: string;
  customer_id: string | null;
  reason: string;
  summary: string;
  priority: string;
  created_at: number;
}

export interface LogLine {
  id: number;
  ts: number; // epoch seconds
  level: string;
  source: string;
  message: string;
  session_id: string | null;
  detail: string | null;
}

export interface Provider {
  name: string;
  model: string;
  circuit: "closed" | "open" | "half_open";
  cooldown_until: number | null;
}

export interface Chaos {
  tool_failure_rate: Record<string, number>;
  tool_timeout_rate: Record<string, number>;
  tool_latency_ms: Record<string, number>;
  llm_force_error: Record<string, string>;
}

export interface LiveEvent {
  type: string;
  session_id: string;
  trace: Trace;
}

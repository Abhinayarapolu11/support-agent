// Event shapes sent by the backend. Traces are operator data and are not
// sent to the customer site; the console reads them from the backend.

export type EventType =
  | "turn_started"
  | "step"
  | "token"
  | "stream_reset"
  | "message"
  | "confirm_request"
  | "escalation"
  | "speak"
  | "receipt"
  | "notice"
  | "error"
  | "done";

export interface TurnEvent {
  type: EventType;
  turn_id: string;
  seq: number;
  ts: number;
  // Shape depends on `type`; read fields defensively.
  data: Record<string, unknown>;
}

export interface Citation {
  eid: string | null;
  chunk_id: string;
  doc_id: string;
  title: string;
  // The policy sentence the answer rests on (public help-center text), for "Why this answer?".
  quote?: string | null;
}

// A record of a completed change (refund, plan change, callback...), shown as a receipt card.
export interface ReceiptData {
  kind: string;
  title: string;
  reference: string;
  lines: [string, string][];
  rule?: string | null;
}

export interface NoticeData {
  level: "info" | "warning";
  text: string;
}

export interface ConfirmData {
  action_id: string;
  action: string;
  params: Record<string, unknown>;
  summary: string;
}

export interface EscalationData {
  ticket_id: string;
  reason: string;
  summary: string;
}

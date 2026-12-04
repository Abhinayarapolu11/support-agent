// Same-origin calls to the console API; the login cookie travels automatically.
import type { FeedItem } from "./feed";
import type { Chaos, LogLine, Metrics, Provider, SessionDetail, SessionRow, Ticket } from "./types";

export class AuthError extends Error {}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/console${path}`, {
    credentials: "same-origin",
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (res.status === 401) throw new AuthError("Log in to the console.");
  if (!res.ok) throw new Error(`${path} failed (${res.status})`);
  return (await res.json()) as T;
}

const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const api = {
  me: () => req<{ ok: boolean; mode: string }>("/me"),
  login: (token: string) => req<{ ok: boolean }>("/login", post({ token })),
  logout: () => req<{ ok: boolean }>("/logout", post({})),
  sessions: () => req<SessionRow[]>("/sessions"),
  session: (id: string) => req<SessionDetail>(`/sessions/${encodeURIComponent(id)}`),
  metrics: (windowS: number) => req<Metrics>(`/metrics?window=${windowS}`),
  turns: (limit = 20) => req<FeedItem[]>(`/turns?limit=${limit}`),
  tickets: () => req<Ticket[]>("/tickets"),
  logs: (after: number) => req<LogLine[]>(`/logs?after=${after}`),
  resetDemo: () => req<{ ok: boolean }>("/reset-demo", post({})),
  providers: () => req<Provider[]>("/providers"),
  chaos: () => req<Chaos>("/chaos"),
  setChaos: (config: Chaos) => req<Chaos>("/chaos", post(config)),
};

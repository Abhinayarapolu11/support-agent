"use client";

import { Fragment, useEffect, useRef, useState } from "react";
import { ConfirmCard } from "@/components/ConfirmCard";
import { Composer, EntityChips } from "@/components/Composer";
import { Feedback } from "@/components/Feedback";
import { ForecastCard, forecastOf, type Forecast } from "@/components/ForecastCard";
import { HandoffQR } from "@/components/HandoffQR";
import { ShieldIcon, StormIcon } from "@/components/icons";
import { MessageBubble } from "@/components/MessageBubble";
import { ReceiptCard } from "@/components/ReceiptCard";
import { StepTimeline } from "@/components/StepTimeline";
import { LiveTranscript } from "@/components/LiveTranscript";
import { Captions, VoiceOrb } from "@/components/VoiceOrb";
import { TraceDrawer } from "@/components/TraceDrawer";
import { VoiceToggle } from "@/components/VoiceToggle";
import { Waveform } from "@/components/Waveform";
import { createSession, getSession, previewEntities, sendChat, type PreviewChip } from "@/lib/api";
import { useChatStore } from "@/store/chatStore";
import type { UIMessage } from "@/store/chatReducer";
import { useVoice } from "@/voice/useVoice";

const SESSION_KEY = "nimbus-session-id";
const STARTERS = ["What is NimbusDesk?", "What is your refund policy?", "Is NimbusDesk down?", "Show me my invoices", "Talk to a human"];
// Only ask the backend for chips when the draft could hold something it extracts.
const MAYBE_ENTITY = /\d|@|\$|\b(free|pro|enterprise)\b/i;

export interface ArticleContext {
  docId: string;
  title: string;
}

function readSaved(): string | null {
  try {
    return window.localStorage.getItem(SESSION_KEY);
  } catch {
    return null;
  }
}

function saveSession(id: string) {
  try {
    window.localStorage.setItem(SESSION_KEY, id);
  } catch {
    // storage blocked (private window): the session still works for this page view
  }
}

// A session handed over from another device (`/support?s=<id>`, from the QR code). The id is
// removed from the address bar straight away so it doesn't end up in screenshots or history.
function takeHandoff(): string | null {
  const url = new URL(window.location.href);
  const id = url.searchParams.get("s");
  if (!id) return null;
  url.searchParams.delete("s");
  window.history.replaceState(null, "", url.pathname + url.search + url.hash);
  return id;
}

function useEntityPreview(text: string) {
  const [preview, setPreview] = useState<{ chips: PreviewChip[]; warnings: string[] }>({ chips: [], warnings: [] });
  useEffect(() => {
    if (!MAYBE_ENTITY.test(text)) {
      setPreview({ chips: [], warnings: [] });
      return;
    }
    const abort = new AbortController();
    const timer = setTimeout(() => {
      previewEntities(text, abort.signal).then(setPreview).catch(() => undefined);
    }, 350);
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [text]);
  return preview;
}

export function ChatPanel({ context = null }: { context?: ArticleContext | null }) {
  const store = useChatStore();
  const voice = useVoice(store.sessionId);
  const [input, setInput] = useState("");
  const preview = useEntityPreview(input);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const handoff = takeHandoff();
      const saved = handoff ?? readSaved();
      if (saved) {
        try {
          const session = await getSession(saved);
          if (cancelled) return;
          saveSession(saved);
          store.setSessionId(saved);
          useChatStore.setState({
            messages: session.messages.map((m, i) => ({
              id: `h-${i}`,
              role: m.role,
              text: m.text,
              mode: m.mode,
              source: (m.source ?? undefined) as UIMessage["source"],
              citations: m.citations ?? [],
              suggestions: [],
              truncated: Boolean(m.truncated),
            })),
          });
          return;
        } catch {
          // unknown or expired session: fall through and create a new one
        }
      }
      const id = await createSession();
      if (cancelled) return;
      saveSession(id);
      store.setSessionId(id);
    })().catch(() => {
      useChatStore.setState({ error: "The support agent is offline. Check that the backend is running." });
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [store.messages.length, store.streaming, store.steps.length, store.receipts.length, voice.caption]);

  async function send(text: string) {
    const clean = text.trim();
    if (!clean || !store.sessionId || store.busy) return;
    if (voice.active) {
      setInput("");
      voice.say(clean); // typed in voice mode: the answer is spoken too
      return;
    }
    store.userMessage(clean, "chat");
    setInput("");
    useChatStore.setState({ busy: true });
    try {
      await sendChat(store.sessionId, clean, (event) => useChatStore.getState().handleEvent(event));
    } catch {
      useChatStore.setState({
        busy: false,
        error: "We couldn't reach the agent. Please try again in a moment.",
      });
    }
  }

  async function decide(approve: boolean) {
    const pending = store.pendingConfirm;
    if (!pending || !store.sessionId) return;
    if (voice.active) {
      useChatStore.setState({ pendingConfirm: null });
      voice.confirm(pending.action_id, approve);
      return;
    }
    useChatStore.setState({ pendingConfirm: null, busy: true });
    try {
      await sendChat(store.sessionId, "", (event) => useChatStore.getState().handleEvent(event),
        { action_id: pending.action_id, approve });
    } catch {
      useChatStore.setState({ busy: false, error: "Something went wrong. Please try again." });
    }
  }

  const lastReceipt = store.receipts.at(-1)?.data ?? null;
  const forecast: Forecast = forecastOf({ ...store, lastReceipt });
  const running = store.steps.filter((s) => s.status === "running").at(-1);
  const detail = {
    idle: context ? `Reading "${context.title}" with you` : "A person is always one message away",
    working: running?.label ?? "Reading your message",
    cloudy: store.pendingConfirm?.summary ?? "",
    storm: `Ticket ${store.escalation?.ticket_id ?? ""}`,
    clear: lastReceipt?.title ?? "",
  }[forecast];

  const starters = context
    ? [`What does "${context.title}" say?`, `Does "${context.title}" apply to my plan?`, "Talk to a human"]
    : STARTERS;
  const lastAssistant = [...store.messages].reverse().find((m) => m.role === "assistant" && !m.truncated);

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex items-stretch gap-2">
        <ForecastCard forecast={forecast} detail={detail} />
        <HandoffQR sessionId={store.sessionId} />
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto pr-1">
        {store.messages.length === 0 && (
          <div className="chart-grid rounded-2xl border border-line bg-surface p-5 text-sm">
            <p className="font-display text-lg font-bold">Hi, I&apos;m the NimbusDesk assistant.</p>
            <p className="mt-1 text-muted">
              {context
                ? "Ask me anything about this article, or about your account."
                : "NimbusDesk is help-desk software for small teams. I answer questions about it, check your account, and handle refunds, plan changes, cancellations, 2FA resets and callbacks. Nothing changes until you confirm."}
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              {starters.map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => send(s)}
                  disabled={!store.sessionId || store.busy}
                  className="rounded-full border border-line bg-bg px-3 py-1.5 text-xs text-ink hover:border-sky hover:text-sky disabled:opacity-40"
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        {store.messages.map((m, i) => (
          <Fragment key={m.id}>
            {store.notices.filter((n) => n.at === i).map((n, j) => (
              <p key={`n-${i}-${j}`} role="note" className="flex items-start gap-2 rounded-lg border border-cloudy/40 bg-cloudy-soft px-3 py-2 text-xs text-ink">
                <ShieldIcon className="mt-px h-4 w-4 shrink-0 text-cloudy" />
                {n.data.text}
              </p>
            ))}
            <div className="space-y-2">
              <MessageBubble message={m} />
              {store.receipts.filter((r) => r.at === i).map((r, j) => (
                <ReceiptCard key={`r-${i}-${j}`} receipt={r.data} />
              ))}
              {m.role === "assistant" && m.suggestions.length > 0 && (
                <div className="flex flex-wrap gap-2 pl-1">
                  {m.suggestions.map((s) => (
                    <button
                      key={s}
                      type="button"
                      onClick={() => send(s)}
                      disabled={store.busy}
                      className="rounded-full border border-line bg-surface px-3 py-1 text-xs hover:border-sky hover:text-sky disabled:opacity-40"
                    >
                      {s}
                    </button>
                  ))}
                </div>
              )}
              {m === lastAssistant && !store.busy && store.sessionId && i > 0 && (
                <Feedback key={m.id} sessionId={store.sessionId} messageId={m.id} onWantPerson={() => send("Talk to a human")} />
              )}
            </div>
          </Fragment>
        ))}

        {store.busy && (store.streaming ?? "") !== "" && (
          <MessageBubble
            message={{
              id: "streaming",
              role: "assistant",
              text: store.streaming ?? "",
              mode: store.mode,
              source: "llm",
              citations: [],
              suggestions: [],
              truncated: false,
            }}
          />
        )}

        <StepTimeline steps={store.steps} />

        {store.pendingConfirm && (
          <ConfirmCard confirm={store.pendingConfirm} onDecision={decide} />
        )}

        {store.escalation && (
          <div role="status" className="flex items-start gap-2 rounded-xl border border-storm/40 bg-storm-soft p-3 text-sm">
            <StormIcon className="h-5 w-5 shrink-0 text-storm" />
            <span>{`Passed to a support agent. Your ticket is ${store.escalation.ticket_id}.`}</span>
          </div>
        )}

        {store.error && (
          <div role="alert" className="rounded-xl border border-storm/40 bg-storm-soft p-3 text-sm">
            {store.error}
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <div className="space-y-2">
        {voice.active && (
          <div className="rounded-2xl border border-line bg-surface p-3">
            <div className="flex items-center gap-4">
              <VoiceOrb phase={voice.phase} samples={voice.samples} />
              <Waveform phase={voice.phase} samples={voice.samples} />
            </div>
            <div className="mt-2 min-h-[1.5rem]">
              <Captions caption={voice.caption} />
              {!voice.caption && <LiveTranscript text={voice.interim} />}
            </div>
          </div>
        )}
        {voice.problem && (
          <p role="alert" className="rounded-lg border border-cloudy/40 bg-cloudy-soft px-3 py-2 text-xs text-ink">{voice.problem}</p>
        )}
        <EntityChips chips={preview.chips} warnings={preview.warnings} />
        <Composer
          value={input}
          onChange={setInput}
          onSend={() => send(input)}
          disabled={store.busy || !store.sessionId}
        />
        <div className="flex items-center justify-between gap-2">
          <VoiceToggle
            active={voice.active}
            onToggle={() => (voice.active ? voice.stop() : void voice.start())}
          />
          {store.sessionId && <TraceDrawer sessionId={store.sessionId} turnsDone={store.turnsDone} />}
        </div>
      </div>
    </div>
  );
}

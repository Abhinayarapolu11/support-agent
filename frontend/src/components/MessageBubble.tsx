"use client";

import Link from "next/link";
import { QuoteIcon } from "@/components/icons";
import type { UIMessage } from "@/store/chatReducer";

export function MessageBubble({ message }: { message: UIMessage }) {
  const isUser = message.role === "user";
  const quotes = message.citations.filter((c) => c.quote);
  return (
    <div
      data-source={isUser ? "user" : message.source ?? "template"}
      className={`flex ${isUser ? "justify-end" : "justify-start"}`}
    >
      <div
        className={`max-w-[88%] whitespace-pre-wrap px-4 py-2.5 text-[0.92rem] leading-relaxed ${
          isUser
            ? "rounded-2xl rounded-br-md bg-ink text-bg"
            : "rounded-2xl rounded-bl-md border border-line bg-surface text-ink"
        }`}
      >
        {message.mode === "voice" && (
          <span className="eyebrow mb-0.5 block !text-[0.6rem] opacity-70">{isUser ? "You said" : "Spoken"}</span>
        )}
        <span>{message.text}</span>
        {message.truncated && <span className="ml-2 text-xs opacity-60">(interrupted)</span>}
        {message.citations.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {message.citations.map((c) => (
              // Client-side navigation (no full reload). Styled and announced as a chip button.
              <Link
                key={c.chunk_id}
                href={`/help/${c.doc_id}`}
                role="button"
                className="rounded-full border border-sky/30 bg-sky-soft px-2.5 py-0.5 text-xs text-sky hover:border-sky"
              >
                {c.title}
              </Link>
            ))}
          </div>
        )}
        {quotes.length > 0 && (
          <details className="group mt-2 whitespace-normal">
            <summary className="flex cursor-pointer list-none items-center gap-1 text-xs font-medium text-muted hover:text-ink">
              <QuoteIcon className="h-3.5 w-3.5" />
              Why this answer?
              <span aria-hidden="true" className="transition group-open:rotate-90">›</span>
            </summary>
            <div className="mt-2 space-y-2">
              {quotes.map((c) => (
                <blockquote key={c.chunk_id} className="border-l-2 border-sky pl-3 text-[0.82rem]">
                  <p className="text-ink">&ldquo;{c.quote}&rdquo;</p>
                  <footer className="mt-0.5 text-xs text-muted">From {c.title}</footer>
                </blockquote>
              ))}
            </div>
          </details>
        )}
      </div>
    </div>
  );
}

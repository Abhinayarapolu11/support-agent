"use client";

import { ChatPanel } from "@/components/ChatPanel";

// Customer support chat, with a drawer showing how its own answers were made. Operator tools (every
// session, metrics, failure drills) live in the console served by the backend at /console.
export default function SupportPage() {
  return (
    <main className="mx-auto flex h-[calc(100dvh-11rem)] min-h-[440px] max-w-3xl flex-col">
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <h1 className="font-display text-xl font-bold tracking-tight">Support</h1>
        <p className="hidden text-xs text-muted sm:block">Chat or voice. Answers cite the policy they come from.</p>
      </div>
      <div className="min-h-0 flex-1">
        <ChatPanel />
      </div>
    </main>
  );
}

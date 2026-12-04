"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { ChatPanel, type ArticleContext } from "@/components/ChatPanel";
import { CloudIcon } from "@/components/icons";
import { getDoc } from "@/lib/api";

// On a help article, the chat knows which article you're reading and offers questions about it.
function useArticle(pathname: string): ArticleContext | null {
  const docId = pathname.startsWith("/help/") ? decodeURIComponent(pathname.slice(6)) : null;
  const [article, setArticle] = useState<ArticleContext | null>(null);
  useEffect(() => {
    if (!docId) {
      setArticle(null);
      return;
    }
    let cancelled = false;
    getDoc(docId)
      .then((d) => !cancelled && setArticle({ docId: d.doc_id, title: d.title }))
      .catch(() => !cancelled && setArticle(null));
    return () => {
      cancelled = true;
    };
  }, [docId]);
  return article;
}

// Floating chat on every page except /support (which already shows the full chat).
export function ChatWidget() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const article = useArticle(pathname);
  if (pathname === "/support") return null;

  return (
    <div className="fixed bottom-4 right-4 z-50 flex flex-col items-end gap-2">
      {open && (
        <div className="flex h-[min(560px,78dvh)] w-[min(92vw,390px)] flex-col rounded-2xl border border-line bg-bg p-3 shadow-2xl shadow-ink/10">
          <div className="mb-2 flex items-center justify-between text-sm">
            <span className="font-display font-bold">{article ? "Ask about this article" : "Ask NimbusDesk"}</span>
            <Link href="/support" className="text-xs text-muted underline hover:text-ink">Full screen</Link>
          </div>
          <div className="min-h-0 flex-1">
            <ChatPanel context={article} />
          </div>
        </div>
      )}
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="flex items-center gap-2 rounded-full bg-ink px-4 py-2.5 text-sm font-medium text-bg shadow-lg shadow-ink/20 hover:opacity-90"
      >
        <CloudIcon className="h-4 w-4" />
        {open ? "Close chat" : article ? "Ask about this article" : "Chat with support"}
      </button>
    </div>
  );
}

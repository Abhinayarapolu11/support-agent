"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { MarkdownLite } from "@/components/MarkdownLite";
import { getDoc } from "@/lib/api";

export default function HelpDocPage() {
  const params = useParams<{ docId: string }>();
  const [markdown, setMarkdown] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getDoc(params.docId)
      .then((d) => setMarkdown(d.markdown))
      .catch(() => setFailed(true));
  }, [params.docId]);

  if (failed) return <p className="text-sm text-muted">That article could not be found.</p>;
  if (markdown === null) return <p className="text-sm text-muted">Loading…</p>;
  return (
    <article className="mx-auto max-w-prose space-y-6">
      <Link href="/help" className="text-sm text-muted hover:text-ink">← Help center</Link>
      <div className="rounded-2xl border border-line bg-surface p-6 sm:p-8">
        <MarkdownLite markdown={markdown} />
      </div>
      <p className="text-sm text-muted">
        Questions about this article? Open the chat at the bottom right: it knows which article you&apos;re reading.
      </p>
    </article>
  );
}

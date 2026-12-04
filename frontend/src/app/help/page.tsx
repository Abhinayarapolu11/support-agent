"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getDocs } from "@/lib/api";

type Doc = { doc_id: string; title: string; tier: string; topic: string };

const TOPIC_NAMES: Record<string, string> = {
  billing: "Billing",
  cancellation: "Cancellation",
  data: "Your data",
  guides: "Guides",
  plans: "Plans",
  refunds: "Refunds",
  security: "Security",
  support: "Support",
};

export default function HelpIndexPage() {
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getDocs().then(setDocs).catch(() => setFailed(true));
  }, []);

  return (
    <div className="space-y-8">
      <div>
        <p className="eyebrow">Help center</p>
        <h1 className="mt-1 font-display text-4xl font-extrabold tracking-tight">Policies and guides</h1>
        <p className="mt-2 text-muted">
          The same articles the assistant answers from. Can&apos;t find it? <Link href="/support" className="text-sky underline">Ask the support assistant</Link>.
        </p>
      </div>
      {failed && <p className="text-sm text-muted">The help center is offline right now.</p>}
      {!failed && docs === null && <p className="text-sm text-muted">Loading…</p>}
      {docs && (
        <div className="grid gap-4 sm:grid-cols-2">
          {[...new Set(docs.map((d) => d.topic))].sort().map((topic) => (
            <section key={topic} className="rounded-2xl border border-line bg-surface p-5">
              <h2 className="eyebrow !text-sky">
                {TOPIC_NAMES[topic] ?? topic}
              </h2>
              <ul className="mt-3 space-y-2">
                {docs.filter((d) => d.topic === topic).map((d) => (
                  <li key={d.doc_id} className="flex items-baseline justify-between gap-2">
                    <Link href={`/help/${d.doc_id}`} className="hover:text-sky hover:underline">
                      {d.title}
                    </Link>
                    <span className="readout shrink-0 rounded-md border border-line px-2 py-0.5 text-[0.68rem] text-muted">
                      {d.tier === "all" ? "All plans" : d.tier[0].toUpperCase() + d.tier.slice(1)}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}

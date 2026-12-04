"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getStatus, type StatusView } from "@/lib/api";

export const STATE_LOOK: Record<StatusView["overall"], { label: string; dot: string; text: string }> = {
  operational: { label: "All systems normal", dot: "bg-clear", text: "text-clear" },
  degraded: { label: "Some systems slow", dot: "bg-cloudy", text: "text-cloudy" },
  outage: { label: "Service outage", dot: "bg-storm", text: "text-storm" },
};

// Small live status indicator for the footer; links to the full /status page.
export function StatusPill() {
  const [overall, setOverall] = useState<StatusView["overall"] | null>(null);
  useEffect(() => {
    getStatus().then((s) => setOverall(s.overall)).catch(() => setOverall(null));
  }, []);
  if (overall === null) return null;
  const look = STATE_LOOK[overall];
  return (
    <Link href="/status" className="flex items-center gap-2 rounded-full border border-line px-3 py-1 hover:bg-sunken">
      <span aria-hidden="true" className={`h-2 w-2 rounded-full ${look.dot}`} />
      <span>{look.label}</span>
    </Link>
  );
}

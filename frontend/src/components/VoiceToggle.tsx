"use client";

import { MicIcon } from "@/components/icons";

export function VoiceToggle({
  active,
  onToggle,
}: {
  active: boolean;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onToggle}
      className={`flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-3 py-1.5 text-sm ${
        active ? "border-clear bg-clear-soft text-clear" : "border-line bg-surface text-muted hover:text-ink"
      }`}
    >
      <MicIcon className="h-4 w-4" />
      {active ? "Voice on" : "Voice mode"}
    </button>
  );
}

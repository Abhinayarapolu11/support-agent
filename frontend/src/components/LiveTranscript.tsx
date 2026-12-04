"use client";

export function LiveTranscript({ text }: { text: string }) {
  if (!text) return null;
  return (
    <p aria-live="polite" className="text-sm italic text-muted">
      {text}
    </p>
  );
}

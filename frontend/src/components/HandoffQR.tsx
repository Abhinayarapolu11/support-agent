"use client";

import { useEffect, useRef, useState } from "react";
import { PhoneIcon } from "@/components/icons";

export function handoffUrl(origin: string, sessionId: string): string {
  return `${origin}/support?s=${encodeURIComponent(sessionId)}`;
}

// "Continue on your phone": a QR code that opens this same conversation on another device.
export function HandoffQR({ sessionId }: { sessionId: string | null }) {
  const [open, setOpen] = useState(false);
  const [image, setImage] = useState<string | null>(null);
  const boxRef = useRef<HTMLDivElement>(null);

  // Close on a click outside or Escape.
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!boxRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  useEffect(() => {
    if (!open || !sessionId) return;
    let cancelled = false;
    import("qrcode")
      .then((QR) =>
        QR.toDataURL(handoffUrl(window.location.origin, sessionId), {
          margin: 1,
          width: 220,
          color: { dark: "#0f1b2a", light: "#ffffff" },
        }),
      )
      .then((url) => !cancelled && setImage(url))
      .catch(() => !cancelled && setImage(null));
    return () => {
      cancelled = true;
    };
  }, [open, sessionId]);

  return (
    <div ref={boxRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        disabled={!sessionId}
        aria-expanded={open}
        aria-label="Continue on your phone"
        title="Continue on your phone"
        className="grid h-11 w-11 place-items-center rounded-xl border border-line bg-surface text-muted hover:text-ink disabled:opacity-40"
      >
        <PhoneIcon />
      </button>
      {open && (
        <div className="absolute right-0 top-12 z-20 w-60 rounded-xl border border-line bg-surface p-3 text-center shadow-xl">
          <p className="text-sm font-semibold">Continue on your phone</p>
          {image ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={image} alt="QR code that opens this conversation" width={180} height={180} className="mx-auto mt-2 rounded-lg" />
          ) : (
            <div className="mx-auto mt-2 h-[180px] w-[180px] animate-pulse rounded-lg bg-sunken" />
          )}
          <p className="mt-2 text-xs text-muted">
            Scan to pick up this same chat. Anyone with the code can read it, so keep it to yourself.
          </p>
        </div>
      )}
    </div>
  );
}

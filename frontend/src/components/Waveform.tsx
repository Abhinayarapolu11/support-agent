"use client";

import { useEffect, useRef } from "react";
import type { VoicePhase } from "@/voice/bargeIn";
import { toBars } from "@/voice/level";

const BARS = 28;
const TONE: Record<VoicePhase, string> = {
  idle: "bg-muted", listening: "bg-sky", thinking: "bg-cloudy", speaking: "bg-clear",
};

// Live microphone waveform. While the agent speaks the browser gives no audio to measure, so the bars
// show a steady wave instead of pretending to follow the voice.
export function Waveform({ phase, samples }: { phase: VoicePhase; samples: () => Uint8Array | null }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let frame = 0;
    const draw = (t: number) => {
      frame = requestAnimationFrame(draw);
      const bars = ref.current?.children;
      if (!bars) return;
      const audio = phase === "speaking" ? null : samples();
      const levels = audio ? toBars(audio, BARS) : null;
      for (let i = 0; i < bars.length; i++) {
        const level = levels ? Math.min(1, levels[i] * 7)
          : phase === "speaking" ? 0.35 + 0.3 * Math.sin(t / 180 + i * 0.55) : 0;
        (bars[i] as HTMLElement).style.transform = `scaleY(${Math.max(0.08, level).toFixed(3)})`;
      }
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [phase, samples]);
  return (
    <div ref={ref} aria-hidden="true" data-testid="waveform" className="flex h-10 min-w-0 flex-1 items-center gap-[3px]">
      {Array.from({ length: BARS }, (_, i) => (
        <span key={i} className={`h-full min-w-0 flex-1 rounded-full ${TONE[phase]}`} style={{ transform: "scaleY(0.08)" }} />
      ))}
    </div>
  );
}

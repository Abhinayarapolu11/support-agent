"use client";

import { useEffect, useRef } from "react";
import { captionWords, type Caption } from "@/voice/tts";
import type { VoicePhase } from "@/voice/bargeIn";
import { computeRms } from "@/voice/level";

const PHASE: Record<Exclude<VoicePhase, "idle">, { word: string; ring: string; core: string }> = {
  listening: { word: "Listening", ring: "bg-sky/25", core: "from-sky to-sky/60" },
  thinking: { word: "Thinking", ring: "bg-cloudy/25", core: "from-cloudy to-cloudy/60" },
  speaking: { word: "Speaking", ring: "bg-clear/25", core: "from-clear to-clear/60" },
};

// Voice mode as one breathing orb. While listening it swells with the microphone level;
// its colour says whose turn it is.
export function VoiceOrb({ phase, samples }: { phase: VoicePhase; samples: () => Uint8Array | null }) {
  const ringRef = useRef<HTMLSpanElement>(null);
  const active = phase !== "idle";

  useEffect(() => {
    if (!active) return;
    let frame = 0;
    let level = 0;
    const draw = () => {
      frame = requestAnimationFrame(draw);
      const audio = samples();
      level = level * 0.8 + (audio ? Math.min(1, computeRms(audio) * 6) : 0) * 0.2; // smoothed
      ringRef.current?.style.setProperty("--level", level.toFixed(3));
    };
    draw();
    return () => cancelAnimationFrame(frame);
  }, [active, samples]);

  if (!active) return null;
  const look = PHASE[phase as Exclude<VoicePhase, "idle">];
  return (
    <div className="flex items-center gap-3" data-testid="voice-orb" data-phase={phase}>
      <span className="relative grid h-12 w-12 place-items-center" aria-hidden="true">
        <span
          ref={ringRef}
          className={`absolute inset-0 rounded-full ${look.ring} transition-transform duration-100`}
          style={{ transform: "scale(calc(1 + var(--level, 0) * 0.6))" }}
        />
        <span className={`breathe relative h-8 w-8 rounded-full bg-gradient-to-br ${look.core} shadow-lg`} />
      </span>
      <span className="readout text-xs uppercase tracking-wider text-muted">{look.word}</span>
    </div>
  );
}

// Live captions: the words light up as the agent speaks them.
export function Captions({ caption }: { caption: Caption | null }) {
  if (!caption) return null;
  return (
    <p className="text-[0.95rem] leading-relaxed" data-testid="captions">
      <span className="sr-only">{caption.text}</span>
      <span aria-hidden="true">
        {captionWords(caption).map((w, i) => (
          <span
            key={i}
            className={`transition-colors duration-150 ${w.current ? "text-clear" : w.spoken ? "text-ink" : "text-muted/50"}`}
          >
            {w.word}{" "}
          </span>
        ))}
      </span>
    </p>
  );
}

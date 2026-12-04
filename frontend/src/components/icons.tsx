// Small line icons drawn for NimbusDesk (weather-instrument style). Decorative unless labelled.
type P = { className?: string; title?: string };

function Svg({ className, title, children }: P & { children: React.ReactNode }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7} strokeLinecap="round"
      strokeLinejoin="round" className={className ?? "h-5 w-5"} aria-hidden={title ? undefined : true}
      role={title ? "img" : undefined}>
      {title && <title>{title}</title>}
      {children}
    </svg>
  );
}

export const CloudIcon = (p: P) => (
  <Svg {...p}><path d="M7 18h10.5a4 4 0 0 0 .4-7.98A6 6 0 0 0 6.3 9.6 4.2 4.2 0 0 0 7 18Z" /></Svg>
);
export const SunIcon = (p: P) => (
  <Svg {...p}><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></Svg>
);
export const CloudSunIcon = (p: P) => (
  <Svg {...p}><path d="M12 3v1.5M5.6 5.6l1 1M3 12h1.5M18.4 5.6l-1 1" /><path d="M8.5 10.2A4 4 0 0 1 15.6 8" /><path d="M9 20h8.5a3.5 3.5 0 0 0 .3-7 5 5 0 0 0-9.6 1A3 3 0 0 0 9 20Z" /></Svg>
);
export const StormIcon = (p: P) => (
  <Svg {...p}><path d="M7 15h10.5a4 4 0 0 0 .4-7.98A6 6 0 0 0 6.3 6.6 4.2 4.2 0 0 0 7 15Z" /><path d="m12.5 15-2 3.5h3l-2 3.5" /></Svg>
);
export const MicIcon = (p: P) => (
  <Svg {...p}><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></Svg>
);
export const SendIcon = (p: P) => (
  <Svg {...p}><path d="M4 12 20 4l-6 16-2.5-6.5L4 12Z" /></Svg>
);
export const PhoneIcon = (p: P) => (
  <Svg {...p}><rect x="7" y="2.5" width="10" height="19" rx="2.5" /><path d="M11 18.5h2" /></Svg>
);
export const ShieldIcon = (p: P) => (
  <Svg {...p}><path d="M12 3 5 6v5c0 4.5 3 8 7 10 4-2 7-5.5 7-10V6l-7-3Z" /><path d="m9 12 2 2 4-4" /></Svg>
);
export const CopyIcon = (p: P) => (
  <Svg {...p}><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" /></Svg>
);
export const ThumbIcon = ({ down, ...p }: P & { down?: boolean }) => (
  <Svg {...p}>
    <g transform={down ? "rotate(180 12 12)" : undefined}>
      <path d="M7 11v9H4v-9h3Zm0 0 4-7a2 2 0 0 1 2 2v4h5a2 2 0 0 1 2 2.3l-1.2 6A2 2 0 0 1 16.8 20H7" />
    </g>
  </Svg>
);
export const QuoteIcon = (p: P) => (
  <Svg {...p}><path d="M6 17c-1.5-1-2-2.5-2-4.5C4 9 6 7 9 6.5M15 17c-1.5-1-2-2.5-2-4.5 0-3.5 2-5.5 5-6" /></Svg>
);

export function Wordmark() {
  return (
    <span className="flex items-center gap-2">
      <span aria-hidden="true" className="relative grid h-8 w-8 place-items-center rounded-xl bg-ink text-bg">
        <CloudIcon className="h-5 w-5" />
        <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full bg-cloudy ring-2 ring-bg" />
      </span>
      <span className="hidden font-display text-[1.05rem] font-bold tracking-tight min-[420px]:inline">NimbusDesk</span>
    </span>
  );
}

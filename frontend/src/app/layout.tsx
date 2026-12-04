import type { Metadata, Viewport } from "next";
import Link from "next/link";
import { Bricolage_Grotesque, Instrument_Sans, JetBrains_Mono } from "next/font/google";
import { ChatWidget } from "@/components/ChatWidget";
import { Wordmark } from "@/components/icons";
import { StatusPill } from "@/components/StatusPill";
import "./globals.css";

// Display face for headings, a plain sans for reading, and a mono "readout" face for
// the instrument-style details (steps, references, receipts).
const display = Bricolage_Grotesque({ variable: "--nf-display", subsets: ["latin"], weight: ["600", "700", "800"] });
const body = Instrument_Sans({ variable: "--nf-body", subsets: ["latin"] });
const readout = JetBrains_Mono({ variable: "--nf-readout", subsets: ["latin"], weight: ["400", "500"] });

export const metadata: Metadata = {
  title: "NimbusDesk support",
  description: "Help center and AI support agent for NimbusDesk (a fictional company).",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f2f5f8" },
    { media: "(prefers-color-scheme: dark)", color: "#0a111c" },
  ],
};

const NAV = [
  { href: "/pricing", label: "Pricing" },
  { href: "/help", label: "Help" },
  { href: "/status", label: "Status" },
];

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className={`${display.variable} ${body.variable} ${readout.variable} bg-bg font-sans text-ink antialiased`}>
        <header className="sticky top-0 z-40 border-b border-line bg-bg/85 backdrop-blur">
          <nav className="mx-auto flex max-w-5xl items-center justify-between gap-2 px-4 py-3">
            <Link href="/" aria-label="NimbusDesk home"><Wordmark /></Link>
            <div className="flex items-center gap-0.5 text-sm sm:gap-2">
              {NAV.map((n) => (
                <Link key={n.href} href={n.href} className="rounded-lg px-1.5 py-1.5 text-muted hover:bg-sunken hover:text-ink sm:px-2">
                  {n.label}
                </Link>
              ))}
              <Link href="/support" className="ml-1 whitespace-nowrap rounded-full bg-ink px-3 py-1.5 font-medium text-bg hover:opacity-90 sm:px-3.5">
                <span className="sm:hidden">Support</span>
                <span className="hidden sm:inline">Get support</span>
              </Link>
            </div>
          </nav>
        </header>
        <div className="mx-auto min-h-[70vh] max-w-5xl px-4 py-8">{children}</div>
        <footer className="border-t border-line">
          <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-6 text-xs text-muted">
            <span>NimbusDesk is a fictional company used for a support-agent demo.</span>
            <StatusPill />
          </div>
        </footer>
        <ChatWidget />
      </body>
    </html>
  );
}

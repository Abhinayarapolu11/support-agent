import Link from "next/link";

// Numbers match data/policies.yaml (tiers.*). The agent quotes the same values from the rendered docs.
const TIERS = [
  {
    name: "Free",
    price: "$0",
    per: "forever",
    seats: "Up to 3 seats",
    points: ["Email support, first reply in 72 hours", "CSV export", "No charges, so no refunds"],
    featured: false,
  },
  {
    name: "Pro",
    price: "$29",
    per: "per month",
    seats: "Up to 25 seats",
    points: ["Email and chat support, first reply in 24 hours", "CSV and JSON export", "99.5% uptime commitment", "14-day refund window, up to $500"],
    featured: true,
  },
  {
    name: "Enterprise",
    price: "Custom",
    per: "talk to sales",
    seats: "Unlimited seats",
    points: ["Email, chat and phone support, first reply in 4 hours", "99.9% uptime commitment", "SSO and SCIM", "30-day refund window, up to $5,000"],
    featured: false,
  },
];

export default function PricingPage() {
  return (
    <div className="space-y-8">
      <div className="text-center">
        <p className="eyebrow">Pricing</p>
        <h1 className="mt-1 font-display text-4xl font-extrabold tracking-tight">Simple, honest plans</h1>
        <p className="mt-2 text-muted">Start free. Upgrade when your team grows. The refund rules below are the same ones the assistant checks.</p>
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {TIERS.map((t) => (
          <div
            key={t.name}
            className={`relative flex flex-col rounded-2xl border p-6 ${t.featured ? "border-ink bg-surface shadow-xl shadow-ink/10" : "border-line bg-surface"}`}
          >
            {t.featured && (
              <span className="absolute -top-3 left-6 rounded-full bg-cloudy px-3 py-0.5 text-xs font-semibold text-white dark:text-bg">Most popular</span>
            )}
            <h2 className="font-display text-xl font-bold">{t.name}</h2>
            <p className="mt-3">
              <span className="readout text-4xl font-medium">{t.price}</span>
              <span className="ml-1 text-sm text-muted">{t.per}</span>
            </p>
            <p className="mt-1 text-sm text-muted">{t.seats}</p>
            <ul className="mt-5 flex-1 space-y-2 text-sm">
              {t.points.map((p) => (
                <li key={p} className="flex gap-2">
                  <span aria-hidden="true" className="text-clear">✓</span>
                  {p}
                </li>
              ))}
            </ul>
            <Link
              href="/support"
              className={`mt-6 rounded-full px-4 py-2 text-center text-sm font-medium ${t.featured ? "bg-ink text-bg hover:opacity-90" : "border border-line hover:border-ink"}`}
            >
              {t.name === "Enterprise" ? "Ask about Enterprise" : "Questions? Ask us"}
            </Link>
          </div>
        ))}
      </div>
    </div>
  );
}

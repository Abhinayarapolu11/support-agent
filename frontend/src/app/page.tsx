import Link from "next/link";
import { CloudIcon, ShieldIcon, StormIcon, SunIcon } from "@/components/icons";
import { PersonaPicker } from "@/components/PersonaPicker";

const FORECASTS = [
  { Icon: SunIcon, tone: "text-clear", soft: "bg-clear-soft", word: "Clear", body: "Done. You get a receipt you can copy." },
  { Icon: CloudIcon, tone: "text-cloudy", soft: "bg-cloudy-soft", word: "Cloudy", body: "Waiting for your OK before anything changes." },
  { Icon: StormIcon, tone: "text-storm", soft: "bg-storm-soft", word: "Storm", body: "A person has it, with a ticket number." },
];

const STEPS = [
  ["01", "Reads your message", "Invoice numbers, plans and amounts are picked out as you type."],
  ["02", "Checks the policy in code", "Refund windows and limits are rules, not guesses."],
  ["03", "Asks before it acts", "Refunds, plan changes and cancellations wait for your confirm."],
  ["04", "Shows its working", "Every answer can show the exact policy sentence it came from."],
];

export default function HomePage() {
  return (
    <div className="space-y-16">
      <section className="chart-grid relative overflow-hidden rounded-3xl border border-line bg-surface px-6 py-12 sm:px-10 sm:py-16">
        <div aria-hidden="true" className="drift pointer-events-none absolute -right-10 -top-6 text-sky/15">
          <CloudIcon className="h-56 w-56" />
        </div>
        <p className="eyebrow">Help-desk software for small teams</p>
        <h1 className="mt-3 max-w-2xl font-display text-4xl font-extrabold leading-[1.05] tracking-tight sm:text-6xl">
          Support with a clear forecast.
        </h1>
        <p className="mt-5 max-w-xl text-lg text-muted">
          Ask by chat or voice. You always see what the assistant is doing, why it answered, and
          what happens next. A person is one message away.
        </p>
        <div className="mt-8 flex flex-wrap gap-3">
          <Link href="/support" className="rounded-full bg-ink px-5 py-3 text-sm font-medium text-bg hover:opacity-90">
            Chat with support
          </Link>
          <Link href="/help" className="rounded-full border border-line bg-bg px-5 py-3 text-sm font-medium hover:border-ink">
            Browse the help center
          </Link>
        </div>
      </section>

      <section aria-labelledby="about-h" className="max-w-3xl">
        <h2 id="about-h" className="font-display text-2xl font-bold tracking-tight">What is NimbusDesk?</h2>
        <p className="mt-3 text-muted">
          NimbusDesk is help-desk software: a team&apos;s customer emails and chats arrive in one shared inbox.
          This is its support site, where an AI assistant answers customers&apos; questions and handles refunds,
          plan changes and cancellations.
        </p>
        <p className="mt-3 text-muted">
          It&apos;s a demo. The company, customers and payments are made up, so try anything: sign in with one of
          the <a href="#demo-accounts" className="text-sky underline">demo accounts</a> and ask for a refund.
        </p>
      </section>

      <section aria-labelledby="forecast-h">
        <p className="eyebrow">Every request has a forecast</p>
        <h2 id="forecast-h" className="mt-1 font-display text-2xl font-bold tracking-tight">Know where you stand at a glance</h2>
        <div className="mt-5 grid gap-3 sm:grid-cols-3">
          {FORECASTS.map(({ Icon, tone, soft, word, body }) => (
            <div key={word} className="rounded-2xl border border-line bg-surface p-5">
              <span className={`grid h-11 w-11 place-items-center rounded-xl ${soft} ${tone}`}>
                <Icon className="h-6 w-6" />
              </span>
              <h3 className={`mt-3 font-display text-lg font-bold ${tone}`}>{word}</h3>
              <p className="mt-1 text-sm text-muted">{body}</p>
            </div>
          ))}
        </div>
      </section>

      <section aria-labelledby="how-h" className="rounded-3xl bg-ink px-6 py-10 text-bg sm:px-10">
        <p className="eyebrow !text-bg/60">How it works</p>
        <h2 id="how-h" className="mt-1 font-display text-2xl font-bold tracking-tight">Code decides. The model only writes.</h2>
        <ol className="mt-6 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map(([n, title, body]) => (
            <li key={n} className="border-t border-bg/20 pt-3">
              <span className="readout text-xs text-bg/60">{n}</span>
              <h3 className="mt-1 font-semibold">{title}</h3>
              <p className="mt-1 text-sm text-bg/70">{body}</p>
            </li>
          ))}
        </ol>
        <p className="mt-8 flex items-center gap-2 text-sm text-bg/70">
          <ShieldIcon className="h-4 w-4" />
          Full card numbers and passwords are removed before the assistant reads your message.
        </p>
      </section>

      <section id="demo-accounts" className="scroll-mt-20 space-y-3 rounded-2xl border border-line bg-surface p-5">
        <h2 className="font-display text-lg font-bold">Demo accounts</h2>
        <p className="text-sm text-muted">
          Copy an email and the card&apos;s last 4 digits into the chat to verify as that customer.
        </p>
        <PersonaPicker />
      </section>
    </div>
  );
}

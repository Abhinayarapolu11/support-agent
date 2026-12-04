import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, AuthError } from "./lib/api";
import { alertsFrom, type Alert } from "./lib/alerts";
import { useLiveFeed } from "./lib/feed";
import { href, useHashRoute } from "./lib/route";
import { Drills } from "./pages/Drills";
import { Logs } from "./pages/Logs";
import { Overview } from "./pages/Overview";
import { SessionDetailPage } from "./pages/SessionDetail";
import { Sessions } from "./pages/Sessions";
import { Tickets } from "./pages/Tickets";

type Auth = "checking" | "in" | "out" | "off";

export default function App() {
  const [auth, setAuth] = useState<Auth>("checking");

  useEffect(() => {
    api.me()
      .then(() => setAuth("in"))
      .catch((e) => setAuth(e instanceof AuthError ? "out" : "off"));
  }, []);

  if (auth === "checking") return <Centered>Loading…</Centered>;
  if (auth === "off") return <Centered>The console is turned off on this server.</Centered>;
  if (auth === "out") return <Login onDone={() => setAuth("in")} />;
  return <Shell onLogout={() => setAuth("out")} />;
}

function Centered({ children }: { children: ReactNode }) {
  return <div className="flex min-h-screen items-center justify-center p-6 text-sm text-zinc-500">{children}</div>;
}

function Login({ onDone }: { onDone: () => void }) {
  const [token, setToken] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.login(token);
      onDone();
    } catch {
      setError("That token didn't work.");
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-2xl border border-zinc-200 bg-white p-6 dark:border-zinc-800 dark:bg-zinc-900">
        <div>
          <h1 className="text-lg font-semibold">NimbusDesk console</h1>
          <p className="text-sm text-zinc-500">For operators only. Enter the admin token.</p>
        </div>
        <input
          type="password"
          value={token}
          onChange={(e) => setToken(e.target.value)}
          aria-label="Admin token"
          autoFocus
          className="w-full rounded-md border border-zinc-300 bg-transparent px-3 py-2 text-sm dark:border-zinc-700"
        />
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        <button type="submit" className="w-full rounded-md bg-sky-600 px-3 py-2 text-sm font-medium text-white hover:bg-sky-500">
          Log in
        </button>
      </form>
    </div>
  );
}

const NAV = [
  { path: "/", label: "Overview" },
  { path: "/sessions", label: "Sessions" },
  { path: "/tickets", label: "Tickets" },
  { path: "/logs", label: "Logs" },
  { path: "/drills", label: "Failure drills" },
];

// Polls providers and the last 15 minutes of metrics; shows a banner when something needs a look.
function AlertBanner({ latestTurn }: { latestTurn?: string }) {
  const [alerts, setAlerts] = useState<Alert[]>([]);
  useEffect(() => {
    let cancelled = false;
    const load = () =>
      Promise.all([api.providers(), api.metrics(900)])
        .then(([p, m]) => !cancelled && setAlerts(alertsFrom(p, m)))
        .catch(() => undefined);
    void load();
    const timer = window.setInterval(load, 20_000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [latestTurn]);
  if (alerts.length === 0) return null;
  return (
    <div role="alert" data-testid="alert-banner" className="mb-4 space-y-1">
      {alerts.map((a) => (
        <p
          key={a.text}
          className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-sm ${a.level === "bad" ? "border-red-300 bg-red-50 text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200" : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-200"}`}
        >
          <span aria-hidden="true" className={`h-2 w-2 shrink-0 rounded-full ${a.level === "bad" ? "bg-red-500" : "bg-amber-500"}`} />
          {a.text}
          <a href={href("/drills")} className="ml-auto shrink-0 text-xs underline">Drills</a>
        </p>
      ))}
    </div>
  );
}

function Shell({ onLogout }: { onLogout: () => void }) {
  const path = useHashRoute();
  const feed = useLiveFeed(true);
  const sessionMatch = path.match(/^\/sessions\/([^/]+)$/);
  const active = (p: string) => (p === "/" ? path === "/" : path.startsWith(p));

  let page;
  if (sessionMatch) page = <SessionDetailPage sessionId={decodeURIComponent(sessionMatch[1])} feed={feed.items} />;
  else if (path.startsWith("/sessions")) page = <Sessions feed={feed.items} />;
  else if (path.startsWith("/tickets")) page = <Tickets feed={feed.items} />;
  else if (path.startsWith("/logs")) page = <Logs />;
  else if (path.startsWith("/drills")) page = <Drills />;
  else page = <Overview feed={feed.items} />;

  return (
    <div className="min-h-screen md:flex">
      <aside className="border-b border-zinc-200 bg-white p-4 md:min-h-screen md:w-56 md:border-b-0 md:border-r dark:border-zinc-800 dark:bg-zinc-900">
        <p className="font-semibold">NimbusDesk</p>
        <p className="text-xs text-zinc-500">Operator console</p>
        <nav className="mt-4 flex gap-1 overflow-x-auto md:flex-col">
          {NAV.map((item) => (
            <a
              key={item.path}
              href={href(item.path)}
              className={`whitespace-nowrap rounded-md px-3 py-1.5 text-sm ${active(item.path) ? "bg-sky-50 font-medium text-sky-700 dark:bg-sky-950 dark:text-sky-300" : "text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800"}`}
            >
              {item.label}
            </a>
          ))}
        </nav>
        <div className="mt-4 flex items-center gap-2 text-xs text-zinc-500 md:mt-8">
          <span className={`h-2 w-2 rounded-full ${feed.connected ? "bg-emerald-500" : "bg-zinc-400"}`} />
          {feed.connected ? "Live" : "Reconnecting…"}
        </div>
        <button
          type="button"
          onClick={() => api.logout().finally(onLogout)}
          className="mt-3 text-xs text-zinc-500 underline"
        >
          Log out
        </button>
      </aside>
      <main className="min-w-0 flex-1 p-4 md:p-6">
        <AlertBanner latestTurn={feed.items[0]?.trace.turn_id} />
        {page}
      </main>
    </div>
  );
}

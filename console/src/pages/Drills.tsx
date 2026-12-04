import { useEffect, useState } from "react";
import { Card, ErrorNote } from "../components/ui";
import { api } from "../lib/api";
import type { Chaos, Provider } from "../lib/types";

const TOOLS = ["verify_identity", "get_subscription", "get_contract", "list_invoices", "fetch_tier_docs", "execute_action", "create_ticket"];
const EMPTY: Chaos = { tool_failure_rate: {}, tool_timeout_rate: {}, tool_latency_ms: {}, llm_force_error: {} };
const LLM_ERRORS = ["", "timeout", "rate_limit", "server_error"];

// Failure drills: make tools fail or time out and force LLM errors, to show the fallbacks live.
export function Drills() {
  const [config, setConfig] = useState<Chaos>(EMPTY);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.chaos(), api.providers()])
      .then(([c, p]) => { setConfig({ ...EMPTY, ...c }); setProviders(p); })
      .catch(() => setError("Could not load the drill settings."));
  }, []);

  const setRate = (kind: "tool_failure_rate" | "tool_timeout_rate", tool: string, pct: number) =>
    setConfig((c) => ({ ...c, [kind]: { ...c[kind], [tool]: pct / 100 } }));

  const setLlm = (provider: string, kind: string) =>
    setConfig((c) => {
      const next = { ...c.llm_force_error };
      if (kind) next[provider] = kind;
      else delete next[provider];
      return { ...c, llm_force_error: next };
    });

  async function apply(next: Chaos) {
    try {
      setConfig({ ...EMPTY, ...(await api.setChaos(next)) });
      setStatus("Applied. New turns use these settings.");
    } catch {
      setStatus(null);
      setError("Could not apply the settings.");
    }
  }

  async function resetDemo() {
    if (!window.confirm("Undo every refund, cancellation and plan change, and delete all tickets?")) return;
    try {
      await api.resetDemo();
      setStatus("Demo data is back to how it started.");
    } catch {
      setError("Could not reset the demo data.");
    }
  }

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Failure drills</h1>
      <p className="text-sm text-zinc-500">
        Break things on purpose and watch the agent degrade gracefully: retries, fallbacks to the next LLM
        provider, evidence-only answers and escalation tickets.
      </p>
      <ErrorNote message={error} />

      <Card title="Tools">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-zinc-500">
            <tr><th className="pb-2">Tool</th><th className="pb-2">Failure rate</th><th className="pb-2">Timeout rate</th></tr>
          </thead>
          <tbody>
            {TOOLS.map((tool) => {
              const fail = Math.round((config.tool_failure_rate[tool] ?? 0) * 100);
              const timeout = Math.round((config.tool_timeout_rate[tool] ?? 0) * 100);
              return (
                <tr key={tool} className="border-t border-zinc-100 dark:border-zinc-800">
                  <td className="py-2 font-mono text-xs">{tool}</td>
                  <td className="py-2 pr-4">
                    <input type="range" min={0} max={100} step={10} value={fail} aria-label={`${tool} failure rate`}
                      onChange={(e) => setRate("tool_failure_rate", tool, Number(e.target.value))} className="w-32 align-middle" />
                    <span className="ml-2 tabular-nums text-xs">{fail}%</span>
                  </td>
                  <td className="py-2">
                    <input type="range" min={0} max={100} step={10} value={timeout} aria-label={`${tool} timeout rate`}
                      onChange={(e) => setRate("tool_timeout_rate", tool, Number(e.target.value))} className="w-32 align-middle" />
                    <span className="ml-2 tabular-nums text-xs">{timeout}%</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Card>

      <Card title="LLM providers">
        <div className="space-y-2">
          {providers.map((p) => (
            <label key={p.name} className="flex items-center gap-3 text-sm">
              <span className="w-32 font-mono text-xs">{p.name}</span>
              <select
                value={config.llm_force_error[p.name] ?? ""}
                onChange={(e) => setLlm(p.name, e.target.value)}
                className="rounded border border-zinc-300 bg-transparent px-2 py-1 text-sm dark:border-zinc-700"
              >
                {LLM_ERRORS.map((k) => <option key={k} value={k}>{k === "" ? "normal" : `force ${k}`}</option>)}
              </select>
            </label>
          ))}
        </div>
      </Card>

      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => void apply(config)} className="rounded-md bg-sky-600 px-4 py-2 text-sm font-medium text-white hover:bg-sky-500">
          Apply
        </button>
        <button type="button" onClick={() => void apply(EMPTY)} className="rounded-md border border-zinc-300 px-4 py-2 text-sm dark:border-zinc-700">
          Reset all
        </button>
        <button type="button" onClick={() => void resetDemo()} className="rounded-md border border-red-300 px-4 py-2 text-sm text-red-700 dark:border-red-900 dark:text-red-300">
          Reset demo data
        </button>
        {status && <p role="status" className="text-sm text-zinc-500">{status}</p>}
      </div>
    </div>
  );
}

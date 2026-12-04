"""Aggregate metrics over recent turn traces, for the console overview."""
from __future__ import annotations

import math
from collections import Counter, defaultdict


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile (q in 0..100). 0.0 for no values."""
    if not values:
        return 0.0
    ordered = sorted(values)
    k = max(0, math.ceil(q / 100 * len(ordered)) - 1)
    return float(ordered[k])


def _rate(count: int, total: int) -> float:
    return count / total if total else 0.0


def summarize(traces: list[dict]) -> dict:
    """Totals and rates across turns. Each trace is Tracer.to_dict() plus `recorded_at` (epoch s)."""
    n = len(traces)
    totals = [t["totals"] for t in traces]
    latencies = [float(x["latency_ms"]) for x in totals]
    outcome = [t.get("outcome") or {} for t in traces]

    providers: Counter[str] = Counter()
    for t in traces:
        for s in t["spans"]:
            if s["kind"] == "llm" and s["status"] == "ok":
                providers[s["meta"].get("provider", "unknown")] += 1

    buckets: dict[int, list[float]] = defaultdict(list)
    for t in traces:
        if "recorded_at" in t:
            buckets[int(t["recorded_at"] // 60)].append(float(t["totals"]["latency_ms"]))
    series = [
        {"minute": minute * 60, "turns": len(vals), "avg_latency_ms": sum(vals) / len(vals)}
        for minute, vals in sorted(buckets.items())
    ]

    return {
        "turns": n,
        "no_llm_share": _rate(sum(1 for x in totals if x["llm_steps"] == 0), n),
        "llm_calls": sum(x["llm_calls"] for x in totals),
        "input_tokens": sum(x["input_tokens"] for x in totals),
        "output_tokens": sum(x["output_tokens"] for x in totals),
        "cost_usd_est": sum(x["cost_usd_est"] for x in totals),
        "cost_usd_actual": sum(x["cost_usd_actual"] for x in totals),
        "latency_p50_ms": percentile(latencies, 50),
        "latency_p95_ms": percentile(latencies, 95),
        "fallback_rate": _rate(sum(1 for o in outcome if o.get("source") == "fallback"), n),
        "escalation_rate": _rate(sum(1 for o in outcome if o.get("escalation")), n),
        "tool_failure_rate": _rate(
            sum(1 for t in traces if any(s["kind"] == "tool" and s["status"] == "error" for s in t["spans"])), n),
        "providers": dict(providers),
        "series": series,
        "intent_mix": dict(Counter(o.get("intent") or "unknown" for o in outcome).most_common(8)),
        "guard_trips": dict(Counter(g for o in outcome for g in (o.get("guards") or []))),
    }


def summarize_sessions(sessions: list[dict], cost_usd_est: float) -> dict:
    """Customer satisfaction and cost per resolved conversation, from the console's session list."""
    up = sum(s.get("feedback_up", 0) for s in sessions)
    down = sum(s.get("feedback_down", 0) for s in sessions)
    active = [s for s in sessions if s.get("turns", 0) > 0]
    resolved = [s for s in active if not s.get("escalated")]
    return {
        "csat_up": up,
        "csat_down": down,
        "csat": up / (up + down) if up + down else None,
        "sessions": len(active),
        "resolved_sessions": len(resolved),
        "resolution_rate": len(resolved) / len(active) if active else 0.0,
        "cost_per_resolution_usd_est": cost_usd_est / len(resolved) if resolved else 0.0,
    }

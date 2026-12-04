"""Server log for the operator console: the last 1,000 lines, kept in memory and printed to the terminal.

Lines say what happened (tool calls, models, timings, guardrails, errors), never what the customer wrote.
"""
from __future__ import annotations

import itertools
import logging
from collections import deque

log = logging.getLogger("app.turn")


class LogBuffer(logging.Handler):
    def __init__(self, size: int = 1000) -> None:
        super().__init__(logging.INFO)
        self._lines: deque[dict] = deque(maxlen=size)
        self._ids = itertools.count(1)

    def emit(self, record: logging.LogRecord) -> None:
        if record.name == "uvicorn.access":
            # args: client, method, path, http version, status. Only failed requests are worth a line.
            _, method, path, _, status = record.args
            if int(status) < 400:
                return
            level, message = "warning", f"{method} {path.split('?')[0]} returned {status}"
        else:
            level, message = record.levelname.lower(), record.getMessage()
        detail = logging.Formatter().formatException(record.exc_info) if record.exc_info else None
        self._lines.append({"id": next(self._ids), "ts": record.created, "level": level,
                            "source": record.name.removeprefix("app."), "message": message,
                            "session_id": getattr(record, "session_id", None), "detail": detail})

    def after(self, last_id: int = 0) -> list[dict]:
        """Lines newer than `last_id`, oldest first."""
        return [line for line in list(self._lines) if line["id"] > last_id]


BUFFER = LogBuffer()
_TERMINAL = logging.StreamHandler()
_TERMINAL.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S"))


def install() -> None:
    """Safe to call more than once: adding the same handler again does nothing."""
    app = logging.getLogger("app")
    app.setLevel(logging.INFO)
    app.addHandler(BUFFER)
    app.addHandler(_TERMINAL)
    logging.getLogger("uvicorn.error").addHandler(BUFFER)
    logging.getLogger("uvicorn.access").addHandler(BUFFER)


def log_turn(trace: dict) -> None:
    """One line per tool call, model call and guardrail, then a summary of the turn."""
    extra = {"session_id": trace["session_id"]}
    for span in trace["spans"]:
        meta, took = span["meta"], f"{span['latency_ms']:.0f} ms"
        if span["kind"] == "tool":
            if span["status"] == "ok":
                log.info("tool %s: ok, %s", span["name"], took, extra=extra)
            else:
                log.warning("tool %s: failed after %s tries, %s", span["name"], meta.get("attempts", 1), took,
                            extra=extra)
        elif span["kind"] == "llm" and span["status"] == "ok":
            log.info("model %s (%s): %s tokens in, %s out, %s", meta["model"], span["name"],
                     meta["input_tokens"], meta["output_tokens"], took, extra=extra)
        elif span["kind"] == "llm":
            tried = ", ".join(f"{a['provider']} {a['reason']}" for a in meta.get("attempts", []))
            log.warning("model failed (%s): %s", span["name"], tried or "no provider", extra=extra)
    outcome = trace["outcome"]
    for guard in outcome.get("guards") or []:
        log.warning("guardrail: %s", guard, extra=extra)
    if outcome.get("escalation"):
        log.warning("handed to a person: %s", outcome["escalation"], extra=extra)
    log.info("%s turn done: %s, answered by %s, %.0f ms", trace["mode"], outcome.get("intent") or "no topic",
             outcome.get("source") or "nobody", trace["totals"]["latency_ms"], extra=extra)

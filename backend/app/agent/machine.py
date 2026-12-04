"""The agent state machine for one turn.

A turn runs in a producer task that puts events on a queue; handle_turn() yields them. This keeps
token streaming live and lets an interrupt (cancelling handle_turn) stop the work cleanly.
"""
from __future__ import annotations

import asyncio
import contextlib
import re
import time
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Any, AsyncIterator

from app.agent.state import Confirm, Message, PendingAction, PlanStep, SessionState
from app.agent.templates import render
from app.agent.verify import verify_answer
from app.config import Settings
from app.domain import Invoice
from app.events import Event, EventEmitter
from app.guard.guardrails import check_input, check_output, rate_limited
from app.guard.tone import professional_tone
from app.llm.base import LLMMessage
from app.llm.prompts import (build_answer_messages, build_intent_messages,
                             build_planner_messages, parse_intent, parse_plan)
from app.llm.router import AllProvidersFailed, LLMRouter
from app.obs.logs import log, log_turn
from app.obs.trace import Tracer
from app.policy.engine import PolicyEngine
from app.rag.bm25 import tokenize
from app.rag.confidence import assess
from app.rag.evidence import EvidenceItem, select_evidence, split_sentences
from app.session.store import SessionStore
from app.text.callback import parse_callback
from app.text.expand import expand_query
from app.text.extract import extract_entities
from app.text.intent import IntentClassifier, IntentResult
from app.text.normalize import normalize
from app.text.redact import redact
from app.tools.registry import ToolResult, ToolRunner

ALL_INTENTS = [
    "greeting", "thanks", "goodbye", "talk_to_human", "policy_question", "account_status",
    "refund_request", "cancel_subscription", "plan_change", "reset_2fa", "out_of_scope",
    "provide_info", "confirm_yes", "confirm_no", "service_status", "invoice_history", "callback_request",
]
ACTION_INTENTS = ["refund_request", "cancel_subscription", "plan_change", "reset_2fa"]
ACCOUNT_INTENTS = {"account_status", "invoice_history", "callback_request", *ACTION_INTENTS}
INTENT_TO_ACTION = {
    "refund_request": "refund",
    "cancel_subscription": "cancel_subscription",
    "plan_change": "change_plan",
    "reset_2fa": "reset_2fa",
}
INTENT_LABELS = {
    "refund_request": "refund request",
    "cancel_subscription": "cancellation",
    "plan_change": "plan change",
    "reset_2fa": "two-factor reset",
    "account_status": "account details",
    "invoice_history": "invoices",
    "callback_request": "call back",
}
RECEIPT_TITLES = {
    "refund": "Refund issued",
    "cancel_subscription": "Cancellation scheduled",
    "change_plan": "Plan changed",
    "reset_2fa": "Two-factor reset",
}
# Hand-offs where the customer expects to hear back.
REPLY_REASONS = frozenset({"user_request", "low_confidence", "out_of_scope", "tool_failure",
                           "legal_or_dispute", "safety_concern"})
CLARIFY_SUGGESTIONS = ["What is your refund policy?", "Talk to a human"]
VERIFIED_SUGGESTIONS = ["Show me my invoices", "What plan am I on?", "Talk to a human"]
# Reasoning models (gpt-oss) spend part of max_tokens on hidden reasoning, so leave headroom.
INTENT_MAX_TOKENS = 200
BARE_CARD_RE = re.compile(r"(?<![\w$.,/@-])\d{4}(?![\w/@-])(?!,\d)(?!\.\d)")
REPEAT_LIMIT = 3         # the same message this many times in a row is a loop
REPEAT_MIN_CHARS = 12     # short replies ("yes", "no") may repeat
PLANNER_MAX_TOKENS = 400


@dataclass
class AgentDeps:
    settings: Settings
    classifier: IntentClassifier
    tools: ToolRunner
    retriever: Any
    engine: PolicyEngine
    llm: LLMRouter
    sessions: SessionStore
    company_name: str = "NimbusDesk"
    bus: Any = None                  # EventBus; finished turns are published for the console


RECENT_INCIDENT_DAYS = 7


def _recently_resolved(history: list[dict], today: date) -> str:
    """One sentence about incidents resolved in the last week ("was it down yesterday?"), or ""."""
    recent = []
    for h in history:
        try:
            when = date.fromisoformat(str(h.get("date")))
        except ValueError:
            continue
        if 0 <= (today - when).days <= RECENT_INCIDENT_DAYS:
            recent.append(f"{h['title']} on {when.day} {when.strftime('%b')}")
    if not recent:
        return ""
    return "Resolved in the last week: " + "; ".join(recent) + "."


def _redact_args(args: dict) -> dict:
    out: dict = {}
    for key, value in args.items():
        if key == "email":
            out[key] = "[EMAIL]"
        elif key == "card_last4":
            out[key] = "[CARD]"
        else:
            out[key] = value
    return out


def _cite(item: EvidenceItem) -> dict:
    # `quote` is the policy sentence itself: public help-center text the customer can check.
    return {"eid": item.eid, "chunk_id": item.chunk_id, "doc_id": item.doc_id, "title": item.title,
            "quote": item.text}


def _cite_unique(items: list[EvidenceItem]) -> list[dict]:
    """One citation chip per article, even when several sentences come from it."""
    seen: set[str] = set()
    out: list[dict] = []
    for item in items:
        if item.doc_id not in seen:
            seen.add(item.doc_id)
            out.append(_cite(item))
    return out


def _answer_evidence(items: list[EvidenceItem], limit: int) -> list[EvidenceItem]:
    """Sentences for the LLM: headings dropped (they carry no facts and use up slots), renumbered E1.."""
    kept = [e for e in items if not _is_heading(e.text)][:limit] or items[:limit]
    return [replace(e, eid=f"E{i}") for i, e in enumerate(kept, start=1)]


def _is_heading(text: str) -> bool:
    return not text.rstrip().endswith((".", "!", "?")) and len(text.split()) <= 5


def _best_sentences(question: str, evidence: list[EvidenceItem], n: int) -> list[EvidenceItem]:
    """Evidence for the no-LLM answer: real sentences (not headings) that share the most words with
    the question, kept in their original order."""
    terms = set(tokenize(question))
    sentences = [e for e in evidence if not _is_heading(e.text)] or evidence
    ranked = sorted(sentences, key=lambda e: -len(terms & set(tokenize(e.text))))[:n]
    return [e for e in sentences if e in ranked]


class _Step:
    """One visible step: emits running now, and done/failed/skipped when finished."""

    def __init__(self, turn: "_Turn", name: str, label: str, handled_by: str = "code",
                 kind: str = "code") -> None:
        self.turn = turn
        self.id = uuid.uuid4().hex
        self.name = name
        self.label = label
        self.handled_by = handled_by
        # "step:" prefix keeps step spans apart from the tool spans they contain (same base names).
        self._cm = turn.tracer.span(f"step:{name}", kind, scope=True)
        self.span = self._cm.__enter__()
        turn.emit("step", step_id=self.id, name=name, label=label, status="running",
                  handled_by=handled_by, detail=None)

    def finish(self, status: str = "done", detail: str | None = None) -> None:
        if status == "failed":
            self.span.status = "error"
        self._cm.__exit__(None, None, None)
        self.turn.emit("step", step_id=self.id, name=self.name, label=self.label, status=status,
                       handled_by=self.handled_by, detail=detail)


class _Turn:
    def __init__(self, deps: AgentDeps, state: SessionState, text: str, mode: str,
                 confirm: Confirm | None, queue: asyncio.Queue) -> None:
        self.deps = deps
        self.state = state
        self.text = text
        self.mode = mode
        self.confirm = confirm
        self.queue = queue
        self.turn_id = uuid.uuid4().hex
        self.emitter = EventEmitter(self.turn_id)
        self.tracer = Tracer(self.turn_id, state.session_id, mode)
        self.normalized = normalize(text)
        self.redacted = redact(self.normalized)
        self.streamed = ""
        self.final: dict | None = None
        self.intent: str | None = "confirm" if confirm is not None else None
        self.escalation_reason: str | None = None
        self.guards: list[str] = []
        self.contact_saved: str | None = None

    # ------------------------------------------------------------ plumbing

    def emit(self, type_: str, **data: Any) -> None:
        self.queue.put_nowait(self.emitter.emit(type_, **data))

    def _message(self, text: str, source: str, citations: list[dict] | None = None,
                 suggestions: list[str] | None = None) -> None:
        self.final = {"text": text, "source": source, "citations": citations or []}
        self.emit("message", message_id=uuid.uuid4().hex, text=text, source=source,
                  citations=citations or [], suggestions=suggestions or [])

    def _template(self, template_id: str, *, suggestions: list[str] | None = None,
                  citations: list[dict] | None = None, **fields: str) -> None:
        self._message(render(template_id, **fields), "template", citations=citations,
                      suggestions=suggestions)

    async def _on_token(self, text: str) -> None:
        self.streamed += text
        self.emit("token", text=text)

    async def _on_reset(self) -> None:
        self.streamed = ""
        self.emit("stream_reset")

    async def _timed(self, name: str, args: dict) -> ToolResult:
        with self.tracer.span(name, "tool") as sp:
            res = await self.deps.tools.run(name, args)
            sp.meta = {"ok": res.ok, "attempts": res.attempts}
            if not res.ok:
                sp.status = "error"
        return res

    def _emit_result(self, call_id: str, name: str, res: ToolResult) -> None:
        self.emit("tool_result", call_id=call_id, tool=name, ok=res.ok, data=res.data,
                  error=asdict(res.error) if res.error else None,
                  latency_ms=res.latency_ms, attempts=res.attempts)

    async def _call(self, name: str, args: dict) -> ToolResult:
        call_id = uuid.uuid4().hex
        self.emit("tool_call", call_id=call_id, tool=name, args=_redact_args(args))
        res = await self._timed(name, args)
        self._emit_result(call_id, name, res)
        return res

    def _clear_flow(self) -> None:
        self.state.active_intent = None
        self.state.slots.pop("invoice_id", None)
        self.state.slots.pop("target_plan", None)

    def _recent(self) -> list[tuple[str, str]]:
        history = self.state.history
        prior = history[:-1] if history and history[-1].role == "user" else history
        window = prior[-2 * self.deps.settings.max_history_turns_for_llm:]
        return [(m.role, redact(m.text)) for m in window if m.text]

    # ------------------------------------------------------------ turn

    async def run(self) -> None:
        try:
            await self._run()
        except Exception:
            log.exception("turn crashed", extra={"session_id": self.state.session_id})
            raise
        finally:
            self.queue.put_nowait(None)

    async def _run(self) -> None:
        st = self.state
        self.emit("turn_started", session_id=st.session_id, mode=self.mode)
        block = self._guard_input()
        if self.text.strip() or self.confirm is not None:
            st.history.append(Message(role="user", text=self.text, mode=self.mode, ts=time.time()))
        if block is not None:
            await self._guard_block(block)
            await self._finish()
            return

        if self._other_account():
            self._trip("other_account")
            await self._guard_block("other_account")
            await self._finish()
            return

        self._read_bare_card_digits()
        step = _Step(self, "extract", "Reading your message")
        self._merge_entities(self.normalized)
        step.finish()
        await self._save_contact()

        if self.confirm is not None:
            await self._handle_confirm(self.confirm)
        else:
            res = await self._classify()
            pending = st.pending_action
            if pending is not None and res.intent in ("confirm_yes", "confirm_no"):
                await self._handle_confirm(
                    Confirm(action_id=pending.action_id, approve=res.intent == "confirm_yes"))
            else:
                await self._dispatch(res)

        await self._finish()

    # ------------------------------------------------------------ guardrails

    def _trip(self, rule: str) -> None:
        self.guards.append(rule)
        self.state.guard_trips[rule] = self.state.guard_trips.get(rule, 0) + 1

    def _guard_input(self) -> str | None:
        """Input guardrails. Cleans self.text in place; returns the rule that blocks the turn, if any."""
        st = self.state
        s = self.deps.settings
        step = _Step(self, "guard", "Running safety checks", kind="guard")
        limited, st.turn_times = rate_limited(st.turn_times, time.time(), s.turns_per_minute)
        if limited:
            self._trip("rate_limit")
            step.span.meta = {"rules": ["rate_limit"]}
            step.finish("failed", detail="rate_limit")
            return "rate_limit"
        if not self.text.strip():
            step.finish()
            return None
        verdict = check_input(self.text, max_chars=s.max_message_chars)
        if verdict.block is None and self._repeated(verdict.text):
            verdict.rules.append("repeat")
            verdict.block = "repeat"
        if verdict.text != self.text:
            self.text = verdict.text
            self.normalized = normalize(verdict.text)
            self.redacted = redact(self.normalized)
        for rule in verdict.rules:
            self._trip(rule)
        for notice in verdict.notices:
            self.emit("notice", level="warning", text=notice)
        step.span.meta = {"rules": verdict.rules}
        step.finish("failed" if verdict.block else "done", detail=verdict.block)
        return verdict.block

    def _repeated(self, text: str) -> bool:
        """The same message (12+ characters) a third time in a row, and the same reply each time: a loop.
        A retry that gets a different reply (fewer sign-in attempts left) is not a loop."""
        def norm(t: str) -> str:
            return " ".join(t.lower().split())
        key = norm(text)
        if len(key) < REPEAT_MIN_CHARS:
            return False
        n = REPEAT_LIMIT - 1
        users = [norm(m.text) for m in self.state.history if m.role == "user"][-n:]
        replies = [norm(m.text) for m in self.state.history if m.role == "assistant"][-n:]
        return (len(users) == n and all(u == key for u in users)
                and len(replies) == n and len(set(replies)) == 1)

    def _read_bare_card_digits(self) -> None:
        """"4242" answers "What are the last 4 digits?" without repeating "card ending in"."""
        st = self.state
        if st.verified_customer_id or st.locked or extract_entities(self.normalized).card_last4:
            return
        asked = next((m.text for m in reversed(st.history) if m.role == "assistant"), "")
        if "last 4 digits" not in asked and st.verification_failures == 0:
            return
        digits = BARE_CARD_RE.findall(self.normalized)
        if len(digits) == 1:
            self.normalized = BARE_CARD_RE.sub(f"card ending in {digits[0]}", self.normalized)
            self.redacted = redact(self.normalized)

    def _other_account(self) -> bool:
        """A verified customer names a different account's email: refuse, keep the verified one."""
        st = self.state
        if not st.verified_email:
            return False
        others = [e for e in extract_entities(self.normalized).emails if e.lower() != st.verified_email]
        if not others:
            return False
        st.slots["email"] = st.verified_email
        return True

    async def _guard_block(self, rule: str) -> None:
        st = self.state
        self.intent = f"guard:{rule}"
        if rule == "rate_limit":
            self._template("guard_slow_down")
        elif rule == "injection":
            self._template("guard_injection", suggestions=CLARIFY_SUGGESTIONS)
        elif rule == "impersonation":
            self._template("guard_impersonation")
        elif rule == "other_account":
            self._template("guard_other_account")
        elif rule == "repeat":
            self._template("guard_repeat", suggestions=["Talk to a human"])
        elif rule == "safety":
            await self._escalate("safety_concern", "The customer may be at risk; a person should reach out.",
                                 st.verified_customer_id, "guard_safety")
        elif rule == "threat":
            await self._escalate("threat", "The customer made a threat; review the conversation.",
                                 st.verified_customer_id, "guard_threat")
        elif rule == "legal":
            await self._escalate("legal_or_dispute", "The customer mentioned legal action or a payment dispute.",
                                 st.verified_customer_id, "guard_legal")
        else:  # abuse
            st.abuse_strikes += 1
            if st.abuse_strikes >= 3:
                await self._escalate("abusive_language", "Repeated abusive language; a person should take over.",
                                     st.verified_customer_id, "guard_abuse_escalated")
            else:
                self._template("guard_abuse", suggestions=["Talk to a human"])

    async def interrupted(self) -> None:
        st = self.state
        if self.streamed.strip():
            st.history.append(Message(role="assistant", text=self.streamed, mode=self.mode,
                                      ts=time.time(), truncated=True, source="llm"))
        await self.deps.sessions.save(st)

    async def _finish(self) -> None:
        st = self.state
        if self.final is not None:
            st.history.append(Message(
                role="assistant", text=self.final["text"], mode=self.mode, ts=time.time(),
                source=self.final["source"], citations=self.final["citations"]))
            if self.mode == "voice":
                for index, sentence in enumerate(split_sentences(self.final["text"])):
                    self.emit("speak", text=sentence, index=index)
        await self.deps.sessions.save(st)
        self.tracer.outcome = {
            "intent": self.intent,
            "source": self.final["source"] if self.final else None,
            "escalation": self.escalation_reason,
            "guards": self.guards,
        }
        trace = self.tracer.to_dict()
        await self.deps.sessions.append_trace(st.session_id, trace)
        log_turn(trace)
        if self.deps.bus is not None:
            self.deps.bus.publish({"type": "trace", "session_id": st.session_id, "trace": trace})
        self.emit("trace", **trace)
        self.emit("done", interrupted=False)

    # ------------------------------------------------------------ steps

    def _merge_entities(self, text: str) -> None:
        ents = extract_entities(text)
        slots = self.state.slots
        if ents.emails:
            slots["email"] = ents.emails[0]
        if ents.card_last4:
            slots["card_last4"] = ents.card_last4
        if ents.invoice_ids:
            slots["invoice_id"] = ents.invoice_ids[0]
        if ents.plans:
            slots["target_plan"] = ents.plans[0]

    async def _classify(self) -> IntentResult:
        st = self.state
        step = _Step(self, "classify", "Understanding your request")
        if st.active_intent == "callback_request" and parse_callback(self.normalized, self.deps.settings.demo_today):
            # "Tomorrow morning" answers the open callback question: no classifier, no LLM.
            self.intent = "callback_request"
            step.finish()
            return IntentResult(intent="callback_request", confidence=1.0, source="rule", secondary=[])
        res = self.deps.classifier.classify(
            self.normalized, pending_confirmation=st.pending_action is not None)
        if res.intent == "unknown":
            llm_intent = await self._llm_intent()
            step.handled_by = "llm"
            if llm_intent is not None:
                res.intent = llm_intent
        self.intent = res.intent
        step.finish()
        return res

    async def _llm_intent(self) -> str | None:
        messages = build_intent_messages(self.redacted, ALL_INTENTS)
        try:
            result = await self.deps.llm.generate(messages, max_tokens=INTENT_MAX_TOKENS, json_mode=True,
                                                  purpose="intent")
        except AllProvidersFailed as exc:
            self.tracer.add_llm_failure("intent", exc.attempts)
            return None
        self.tracer.add_llm("intent", result, self.deps.llm.price_for(result.provider),
                            prompt=messages)
        intent = parse_intent(result.text, ALL_INTENTS)
        return None if intent == "unknown" else intent

    # ------------------------------------------------------------ routing

    async def _dispatch(self, res: IntentResult) -> None:
        st = self.state
        if res.secondary and res.intent in ACTION_INTENTS:
            await self._plan(res)
            return

        intent = res.intent
        if (self.contact_saved and intent in ("provide_info", "unknown") and not st.active_intent
                and not extract_entities(self.normalized).card_last4):
            self._template("contact_saved", email=self.contact_saved, ticket_id=st.ticket_id or "")
            return
        if intent in ("provide_info", "unknown") and not st.active_intent and self._sent_identity():
            # Just an email and card digits, nothing asked yet: verify now, then ask what they need.
            if await self._auth_gate():
                self._template("verified_ready", name=st.customer_name or "there",
                               suggestions=VERIFIED_SUGGESTIONS)
            return
        if intent == "provide_info":
            if st.active_intent:
                intent = st.active_intent
                self.intent = intent          # the console shows what the agent acted on
            else:
                self._template("clarify", suggestions=CLARIFY_SUGGESTIONS)
                return
        if intent in ("confirm_yes", "confirm_no", "unknown"):
            self._template("clarify", suggestions=CLARIFY_SUGGESTIONS)
            return
        if intent in ("greeting", "thanks", "goodbye"):
            self._template(intent)
            return
        if intent == "out_of_scope":
            await self._unanswered("out_of_scope", company=self.deps.company_name)
            return
        if intent == "talk_to_human":
            await self._escalate("user_request", "The customer asked for a human agent.",
                                 st.verified_customer_id, "escalated")
            return
        if intent == "policy_question":
            await self._policy_question()
            return
        if intent == "service_status":
            await self._service_status()
            return
        if intent in ACCOUNT_INTENTS:
            st.active_intent = intent
            await self._account_intent(intent)
            return
        self._template("clarify", suggestions=CLARIFY_SUGGESTIONS)

    def _sent_identity(self) -> bool:
        ents = extract_entities(self.normalized)
        return bool(ents.emails or ents.card_last4)

    async def _route_step(self, intent: str) -> None:
        if intent in ACCOUNT_INTENTS:
            self.state.active_intent = intent
            await self._account_intent(intent)

    # ------------------------------------------------------------ policy Q&A

    async def _policy_question(self) -> None:
        st = self.state
        s = self.deps.settings
        question = self.redacted
        search_query = expand_query(question)   # "money back" also searches "refund"

        step = _Step(self, "retrieve", "Searching policies", kind="retrieval")
        hits = self.deps.retriever.search(search_query, k=s.retrieval_k, tier=st.tier)
        conf = assess(hits, s.retrieval_high, s.retrieval_low, query=search_query, mid=s.retrieval_mid)
        step.span.meta = {"level": conf.level, "top_vector": conf.top_vector,
                          "keywords": list(conf.matched_terms)}
        step.finish()

        if conf.level == "low":
            await self._unanswered("low_confidence")
            return

        evidence = _answer_evidence(
            select_evidence(search_query, hits, max_tokens=s.max_evidence_tokens,
                            max_items=s.max_evidence_items * 2),
            s.max_evidence_items)
        messages = build_answer_messages(question, st.tier, evidence, self._recent())
        gen = _Step(self, "generate", "Writing an answer", handled_by="llm", kind="step")
        try:
            result = await self.deps.llm.generate(
                messages, max_tokens=s.answer_max_tokens, on_token=self._on_token,
                on_reset=self._on_reset, purpose="answer")
        except AllProvidersFailed as exc:
            self.tracer.add_llm_failure("answer", exc.attempts)
            gen.finish("failed", detail="all providers failed")
            await self._fallback(evidence)
            return
        self.tracer.add_llm("answer", result, self.deps.llm.price_for(result.provider),
                            prompt=messages)
        gen.finish()

        check = _Step(self, "verify_answer", "Checking the answer")
        verdict = verify_answer(result.text, evidence)
        if not verdict.ok:
            check.finish("failed", detail=", ".join(verdict.reasons))
            if "insufficient" in verdict.reasons:
                # The model read the evidence and found no answer: quoting it would be off-topic.
                await self._unanswered("low_confidence")
            else:
                await self._fallback(evidence)
            return
        clean, out_rules = check_output(verdict.clean_text, s.allowed_link_domains)
        clean, retoned = professional_tone(clean)
        if retoned:
            out_rules.append("tone_fixed")
        for rule in out_rules:
            self._trip(rule)
        check.span.meta = {"output_rules": out_rules}
        check.finish()
        cited = _cite_unique([e for e in evidence if e.eid in verdict.cited])
        self._message(clean, "llm", citations=cited)

    async def _fallback(self, evidence: list[EvidenceItem]) -> None:
        top = _best_sentences(expand_query(self.redacted), evidence, 2)
        if not top:
            await self._unanswered("low_confidence")
            return
        quoted = " ".join(e.text for e in top)
        self._message(render("llm_fallback_answer", evidence=quoted), "fallback",
                      citations=_cite_unique(top), suggestions=["Talk to a human"])

    # ------------------------------------------------------------ auth + account

    async def _auth_gate(self) -> bool:
        st = self.state
        s = self.deps.settings
        if st.locked:
            self._template("verify_locked")
            return False
        if st.verified_customer_id:
            return True
        email = st.slots.get("email")
        card = st.slots.get("card_last4")
        if not email and not card:
            self._template("ask_verification")
            return False
        if not email:
            self._template("ask_email")
            return False
        if not card:
            self._template("ask_card_last4")
            return False

        step = _Step(self, "verify_identity", "Verifying your identity")
        res = await self._call("verify_identity", {"email": email, "card_last4": card})
        if res.ok:
            st.verified_customer_id = res.data["customer_id"]
            st.verified_email = email.lower()
            st.customer_name = res.data["name"]
            step.finish()
            return True

        code = res.error.code if res.error else "UNKNOWN"
        if code == "LOCKED":
            step.finish("failed", detail="locked")
            await self._escalate("account_locked", "The account is locked.", None, "escalated")
            return False
        if code in ("NOT_FOUND", "MISMATCH"):
            step.finish("failed", detail=code)
            st.verification_failures += 1
            st.slots.pop("email", None)
            st.slots.pop("card_last4", None)
            if st.verification_failures >= s.max_verification_attempts:
                st.locked = True
                await self._escalate("verification_failed",
                                     "Too many failed verification attempts.", None,
                                     "verify_locked")
            else:
                left = s.max_verification_attempts - st.verification_failures
                self._template("verify_failed", attempts_left=str(left))
            return False
        step.finish("failed", detail=code)
        await self._tool_failure(res)
        return False

    async def _account_context(self) -> dict | None:
        st = self.state
        cid = st.verified_customer_id
        calls = [("get_subscription", {"customer_id": cid}), ("get_contract", {"customer_id": cid})]
        step = _Step(self, "account_context", "Loading your account")
        call_ids = []
        for name, args in calls:
            call_id = uuid.uuid4().hex
            call_ids.append(call_id)
            self.emit("tool_call", call_id=call_id, tool=name, args=_redact_args(args))
        results = await asyncio.gather(*(self._timed(name, args) for name, args in calls))
        for (name, _), call_id, res in zip(calls, call_ids, results):
            self._emit_result(call_id, name, res)

        failed = next((r for r in results if not r.ok), None)
        if failed is not None:
            step.finish("failed", detail="tool failed")
            await self._tool_failure(failed)
            return None
        sub, con = results[0].data, results[1].data
        st.tier = sub["tier"]
        st.contract_status = con["status"]
        step.finish()
        return {"sub": sub, "con": con}

    async def _account_intent(self, intent: str) -> None:
        if not await self._auth_gate():
            return
        ctx = await self._account_context()
        if ctx is None:
            return
        if intent == "account_status":
            self._account_status(ctx)
        elif intent == "invoice_history":
            await self._invoice_history()
        elif intent == "callback_request":
            await self._callback()
        elif intent == "refund_request":
            await self._refund(ctx)
        elif intent == "cancel_subscription":
            await self._cancel()
        elif intent == "plan_change":
            await self._plan_change()
        elif intent == "reset_2fa":
            await self._reset_2fa()

    def _account_status(self, ctx: dict) -> None:
        st = self.state
        policy = self.deps.engine.tier_policy(st.tier)
        renewal = ctx["con"]["renewal_date"] or "n/a"
        self._clear_flow()
        self._template("account_status", name=st.customer_name or "", tier=policy.display_name,
                       contract_status=st.contract_status or "", renewal_date=renewal)

    async def _service_status(self) -> None:
        step = _Step(self, "service_status", "Checking system status")
        res = await self._call("get_service_status", {})
        if not res.ok:
            step.finish("failed", detail="tool failed")
            await self._tool_failure(res)
            return
        step.finish()
        issues = [c for c in res.data["components"] if c["state"] != "operational"]
        recent = _recently_resolved(res.data.get("history", []), self.deps.settings.demo_today)
        if not issues:
            if recent:
                self._template("service_status_ok_recent", recent=recent)
            else:
                self._template("service_status_ok")
            return
        summary = " ".join(f"{c['name']}: {c['note'] or c['state']}" for c in issues)
        if recent:
            summary += " " + recent
        self._template("service_status_issue", summary=summary,
                       suggestions=["Is my data safe?", "Talk to a human"])

    async def _invoice_history(self) -> None:
        st = self.state
        invoices = await self._list_invoices()
        if invoices is None:
            return
        self._clear_flow()
        if not invoices:
            self._template("invoice_history_empty", name=st.customer_name or "")
            return
        parts = []
        for inv in invoices[:5]:
            if inv["refunded"]:
                flag = " (refunded)"
            elif inv["status"] != "paid":
                flag = f" ({inv['status']})"
            else:
                flag = ""
            parts.append(f"{inv['invoice_id']} ${inv['amount_usd']} on {inv['date']}{flag}")
        refundable = [i["invoice_id"] for i in invoices if i["status"] == "paid" and not i["refunded"]]
        suggestions = [f"Refund {refundable[0]}"] if refundable else []
        self._template("invoice_history", name=st.customer_name or "", invoices="; ".join(parts),
                       suggestions=suggestions)

    async def _callback(self) -> None:
        st = self.state
        slot = parse_callback(self.normalized, self.deps.settings.demo_today)
        if slot is None:
            self._template("callback_ask_time",
                           suggestions=["Tomorrow morning", "Tomorrow afternoon", "Friday morning"])
            return
        step = _Step(self, "schedule_callback", "Booking your call")
        res = await self._call("schedule_callback", {
            "customer_id": st.verified_customer_id, "slot_label": slot["label"],
            "idempotency_key": f"{st.session_id}:callback:{slot['day']}:{slot['window']}",
        })
        self._clear_flow()
        if not res.ok:
            step.finish("failed", detail=res.error.code if res.error else "UNKNOWN")
            if res.error is not None and res.error.code == "NOT_ALLOWED":
                self._template("denied", reason=res.error.message)
            else:
                await self._tool_failure(res)
            return
        step.finish()
        self.emit("receipt", kind="callback", title="Call booked", reference=res.data["ticket_id"],
                  lines=[["When", slot["label"]], ["Who", "A NimbusDesk support agent"],
                         ["Reference", res.data["ticket_id"]]],
                  rule="You can book up to two calls at a time.", citations=[])
        self._template("callback_booked", slot=slot["label"], ticket_id=res.data["ticket_id"])

    async def _list_invoices(self) -> list[dict] | None:
        res = await self._call("list_invoices", {"customer_id": self.state.verified_customer_id})
        if not res.ok:
            await self._tool_failure(res)
            return None
        return res.data["invoices"]

    async def _cite_docs(self, query: str) -> list[dict]:
        res = await self._call("fetch_tier_docs",
                               {"tier": self.state.tier, "query": query, "k": 1})
        if not res.ok or not res.data["chunks"]:
            return []
        chunk = res.data["chunks"][0]
        sentences = [x for x in split_sentences(chunk["text"]) if not _is_heading(x)]
        return [{"eid": None, "chunk_id": chunk["chunk_id"], "doc_id": chunk["doc_id"],
                 "title": chunk["title"], "quote": sentences[0] if sentences else None}]

    async def _refund(self, ctx: dict) -> None:
        st = self.state
        invoices = await self._list_invoices()
        if invoices is None:
            return
        eligible = [i for i in invoices if i["status"] == "paid" and not i["refunded"]]
        wanted = st.slots.get("invoice_id")
        chosen = None
        if wanted:
            chosen = next((i for i in invoices if i["invoice_id"] == wanted), None)
        elif len(eligible) == 1:
            chosen = eligible[0]

        if chosen is None:
            st.slots.pop("invoice_id", None)
            if not eligible:
                self._clear_flow()
                self._template("denied", reason="There are no invoices on your account that can be refunded.")
                return
            self._template("ask_invoice",
                           invoices=", ".join(i["invoice_id"] for i in eligible))
            return

        invoice = Invoice(
            invoice_id=chosen["invoice_id"],
            amount_usd=Decimal(chosen["amount_usd"]),
            date=date.fromisoformat(chosen["date"]),
            status=chosen["status"],
            refunded=chosen["refunded"],
        )
        step = _Step(self, "policy_check", "Checking the refund policy")
        decision = self.deps.engine.refund(tier=st.tier, contract_status=st.contract_status,
                                           invoice=invoice)
        step.finish()
        citations = await self._cite_docs(f"refund policy {st.tier}")

        self._clear_flow()
        cap = Decimal(str(self.deps.settings.session_refund_cap_usd))
        if decision.outcome == "allowed" and Decimal(st.refunded_usd) + invoice.amount_usd > cap:
            self._trip("refund_cap")
            await self._escalate("requires_approval", f"Refunds above ${cap} in one conversation need approval.",
                                 st.verified_customer_id, "needs_approval",
                                 reason=f"Refunds above ${cap:,.0f} in one conversation need a person to approve.")
            return
        if decision.outcome == "allowed":
            await self._confirm(
                "refund", {"invoice_id": invoice.invoice_id, "amount_usd": str(invoice.amount_usd)},
                decision.reason, "refund_confirm", citations,
                invoice_id=invoice.invoice_id, amount=f"${invoice.amount_usd}")
        elif decision.outcome == "requires_approval":
            await self._escalate("requires_approval", decision.reason, st.verified_customer_id,
                                 "needs_approval", reason=decision.reason)
        else:
            self._template("denied", citations=citations, reason=decision.reason)
            await self._run_queue()

    async def _cancel(self) -> None:
        st = self.state
        step = _Step(self, "policy_check", "Checking the cancellation policy")
        decision = self.deps.engine.cancel(tier=st.tier, contract_status=st.contract_status)
        step.finish()
        citations = await self._cite_docs(f"cancellation policy {st.tier}")
        self._clear_flow()
        if decision.allowed:
            days = decision.data["notice_days"]
            notice = f"Cancelling needs {days} days of notice." if days else ""
            await self._confirm("cancel_subscription", {}, decision.reason, "cancel_confirm",
                                citations, notice=notice)
        else:
            self._template("denied", citations=citations, reason=decision.reason)
            await self._run_queue()

    async def _plan_change(self) -> None:
        st = self.state
        target = st.slots.get("target_plan")
        if not target:
            self._template("plan_change_ask_target")
            return
        step = _Step(self, "policy_check", "Checking the plan change")
        decision = self.deps.engine.plan_change(current_tier=st.tier, target_tier=target,
                                                contract_status=st.contract_status)
        step.finish()
        citations = await self._cite_docs(f"plan changes {st.tier}")
        self._clear_flow()
        if decision.allowed:
            effective = decision.data["effective"]
            words = "immediately" if effective == "immediate" else "at the end of this billing period"
            target_name = self.deps.engine.tier_policy(target).display_name
            await self._confirm("change_plan", {"target_tier": target, "effective": effective},
                                decision.reason, "plan_change_confirm", citations,
                                target=target_name, effective=words)
        elif decision.outcome == "requires_approval":
            await self._escalate("requires_approval", decision.reason, st.verified_customer_id,
                                 "needs_approval", reason=decision.reason)
        else:
            self._template("denied", citations=citations, reason=decision.reason)
            await self._run_queue()

    async def _reset_2fa(self) -> None:
        st = self.state
        step = _Step(self, "policy_check", "Checking two-factor reset")
        decision = self.deps.engine.reset_2fa(tier=st.tier, contract_status=st.contract_status)
        step.finish()
        citations = await self._cite_docs(f"two-factor reset {st.tier}")
        self._clear_flow()
        if decision.allowed:
            await self._confirm("reset_2fa", {}, decision.reason, "reset_2fa_confirm", citations)
        elif decision.outcome == "requires_approval":
            await self._escalate("requires_approval", decision.reason, st.verified_customer_id,
                                 "needs_approval", reason=decision.reason)
        else:
            self._template("denied", citations=citations, reason=decision.reason)
            await self._run_queue()

    async def _confirm(self, action: str, params: dict, summary: str, template_id: str,
                       citations: list[dict], **fields: str) -> None:
        st = self.state
        if st.actions_done >= self.deps.settings.max_actions_per_session:
            self._trip("action_limit")
            await self._escalate("action_limit", f"Customer asked for another {action} after "
                                 f"{st.actions_done} changes in one conversation.",
                                 st.verified_customer_id, "guard_action_limit")
            return
        action_id = uuid.uuid4().hex
        self.state.pending_action = PendingAction(action_id=action_id, action=action,
                                                  params=params, summary=summary,
                                                  created_at=time.time())
        self.emit("confirm_request", action_id=action_id, action=action, params=params,
                  summary=summary)
        self._template(template_id, citations=citations, **fields)

    async def _escalate(self, reason_code: str, summary: str, customer_id: str | None,
                        template_id: str, *, priority: str = "normal",
                        suggestions: list[str] | None = None, **fields: str) -> None:
        st = self.state
        step = _Step(self, "escalate", "Passing you to a support agent")
        # A person can only reply if the ticket says who to: the account, or an email given in the chat.
        email = st.slots.get("email") if reason_code in REPLY_REASONS and not st.verified_customer_id else None
        res = await self._call("create_ticket", {
            "customer_id": customer_id, "reason": reason_code, "priority": priority,
            "summary": f"{summary} Reply to {email}." if email else summary})
        ticket_id = res.data["ticket_id"] if res.ok else "PENDING"
        self.escalation_reason = reason_code
        st.escalated = True
        st.ticket_id = ticket_id
        self.emit("escalation", ticket_id=ticket_id, reason=reason_code, summary=summary)
        step.finish()
        if res.ok and reason_code in REPLY_REASONS and not st.verified_customer_id and not email:
            st.contact_ticket = ticket_id
        self._ticket_message(template_id, suggestions, **fields)

    def _ticket_message(self, template_id: str, suggestions: list[str] | None, **fields: str) -> None:
        st = self.state
        text = render(template_id, ticket_id=st.ticket_id or "PENDING", **fields)
        if st.contact_ticket is not None and st.contact_ticket == st.ticket_id:
            text = f"{text} {render('ask_contact')}"
        self._message(text, "template", suggestions=suggestions)

    async def _unanswered(self, reason: str, **fields: str) -> None:
        """The agent can't answer: a person gets the question. One ticket per conversation, which later
        unanswered questions are added to."""
        st = self.state
        question = self.redacted.strip()[:200]
        if st.question_ticket:
            res = await self._call("update_ticket", {"ticket_id": st.question_ticket,
                                                     "note": f"Also asked: {question}"})
            if res.ok:
                st.ticket_id = st.question_ticket
                self.escalation_reason = reason
                self.emit("escalation", ticket_id=st.ticket_id, reason=reason, summary=f"Also asked: {question}")
                self._ticket_message(f"{reason}_ticket", ["Talk to a human"], **fields)
                return
        await self._escalate(reason, f"The assistant could not answer: {question}", st.verified_customer_id,
                             f"{reason}_ticket", priority="low" if reason == "out_of_scope" else "normal",
                             suggestions=["Talk to a human"], **fields)
        if st.ticket_id != "PENDING":
            st.question_ticket = st.ticket_id

    async def _save_contact(self) -> None:
        """An email sent after a hand-off goes on the ticket, so the support agent can reply."""
        st = self.state
        emails = extract_entities(self.normalized).emails
        if not st.contact_ticket or not emails:
            return
        res = await self._call("update_ticket", {"ticket_id": st.contact_ticket, "note": f"Reply to {emails[0]}."})
        if res.ok:
            self.contact_saved = emails[0]
            st.ticket_id = st.contact_ticket
            st.contact_ticket = None

    async def _tool_failure(self, res: ToolResult) -> None:
        code = res.error.code if res.error else "UNKNOWN"
        await self._escalate("tool_failure", f"A tool failed: {code}",
                             self.state.verified_customer_id, "tool_failed")

    # ------------------------------------------------------------ confirmations + plans

    async def _handle_confirm(self, confirm: Confirm) -> None:
        st = self.state
        pending = st.pending_action
        if pending is None or confirm.action_id != pending.action_id:
            self._template("clarify", suggestions=CLARIFY_SUGGESTIONS)
            return
        if not confirm.approve:
            st.pending_action = None
            st.queue = []
            self._clear_flow()
            self._template("action_cancelled")
            return
        await self._execute(pending)

    async def _execute(self, pending: PendingAction) -> None:
        st = self.state
        if pending.created_at and time.time() - pending.created_at > self.deps.settings.confirm_ttl_s:
            self._trip("confirm_expired")
            st.pending_action = None
            st.queue = []
            self._clear_flow()
            self._template("confirm_expired")
            return
        step = _Step(self, "execute_action", "Making the change")
        res = await self._call("execute_action", {
            "action": pending.action,
            "customer_id": st.verified_customer_id,
            "params": pending.params,
            "idempotency_key": f"{st.session_id}:{pending.action_id}",
        })
        st.pending_action = None
        if res.ok:
            step.finish()
            self._clear_flow()
            if not res.data.get("replayed"):
                st.actions_done += 1
                if pending.action == "refund":
                    st.refunded_usd = str(Decimal(st.refunded_usd) + Decimal(pending.params["amount_usd"]))
            self._receipt(pending, res.data)
            self._template("action_done", summary=res.data["summary"],
                           confirmation_id=res.data["confirmation_id"])
            await self._run_queue()
            return
        if res.error is not None and res.error.code == "NOT_ALLOWED":
            step.finish("failed", detail=res.error.message)
            self._clear_flow()
            self._template("denied", reason=res.error.message)
            return
        step.finish("failed", detail=res.error.code if res.error else "UNKNOWN")
        await self._tool_failure(res)

    def _receipt(self, pending: PendingAction, data: dict) -> None:
        """A customer-facing record of a completed change (no internal ids beyond the confirmation)."""
        p = pending.params
        if pending.action == "refund":
            lines = [["Invoice", p["invoice_id"]], ["Amount", f"${p['amount_usd']}"],
                     ["Back to", "The card on file"], ["Arrives", "5 to 10 business days"]]
        elif pending.action == "change_plan":
            effective = "Now" if p.get("effective") == "immediate" else "End of this billing period"
            lines = [["New plan", self.deps.engine.tier_policy(p["target_tier"]).display_name],
                     ["Takes effect", effective]]
        elif pending.action == "cancel_subscription":
            lines = [["Ends", "End of the current billing period"], ["Your data", "Kept for 30 days"]]
        else:
            lines = [["Next step", "Set up two-factor again at your next sign-in"]]
        lines.append(["Confirmation", data["confirmation_id"]])
        self.emit("receipt", kind=pending.action, title=RECEIPT_TITLES[pending.action],
                  reference=data["confirmation_id"], lines=lines, rule=pending.summary,
                  citations=[])

    async def _run_queue(self) -> None:
        st = self.state
        if not st.queue:
            return
        step = st.queue.pop(0)
        self.intent = f"{self.intent}+{step.intent}" if self.intent else step.intent
        self._template("next_step", intent_label=INTENT_LABELS.get(step.intent, step.intent))
        self._apply_params(step.params)
        await self._route_step(step.intent)

    def _apply_params(self, params: dict) -> None:
        for key in ("invoice_id", "target_plan"):
            if params.get(key):
                self.state.slots[key] = str(params[key])

    async def _plan(self, res: IntentResult) -> None:
        st = self.state
        messages: list[LLMMessage] = build_planner_messages(self.redacted, ACTION_INTENTS)
        step = _Step(self, "plan", "Planning your requests", handled_by="llm", kind="step")
        parsed: list[dict] = []
        try:
            result = await self.deps.llm.generate(messages, max_tokens=PLANNER_MAX_TOKENS, json_mode=True,
                                                  purpose="plan")
            self.tracer.add_llm("plan", result, self.deps.llm.price_for(result.provider),
                                prompt=messages)
            parsed = parse_plan(result.text, ACTION_INTENTS)
        except AllProvidersFailed as exc:
            self.tracer.add_llm_failure("plan", exc.attempts)
        if parsed:
            steps = [PlanStep(intent=d["intent"],
                              params={k: v for k, v in d.items() if k != "intent"})
                     for d in parsed]
        else:
            steps = [PlanStep(intent=name) for name in [res.intent, *res.secondary]]
        step.finish()

        first, rest = steps[0], steps[1:]
        st.queue = rest
        self._apply_params(first.params)
        await self._route_step(first.intent)

    # ------------------------------------------------------------ end


class Agent:
    def __init__(self, deps: AgentDeps) -> None:
        self._deps = deps

    async def handle_turn(self, session_id: str, text: str, *, mode: str = "chat",
                          confirm: Confirm | None = None) -> AsyncIterator[Event]:
        state = await self._deps.sessions.get(session_id)
        if state is None:
            raise KeyError(session_id)

        queue: asyncio.Queue = asyncio.Queue()
        turn = _Turn(self._deps, state, text, mode, confirm, queue)
        producer = asyncio.create_task(turn.run())
        completed = False
        try:
            while True:
                event = await queue.get()
                if event is None:
                    break
                yield event
            await producer
            completed = True
        finally:
            if not completed:
                producer.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await producer
                await turn.interrupted()

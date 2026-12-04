"""Tool implementations. Each takes (ctx, args, idem) and returns a dict.

Raise ToolFailure for expected business errors; the registry turns it into a ToolResult.
"""
from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from app.tools.registry import ToolContext

ACTIONS = frozenset({"refund", "cancel_subscription", "change_plan", "reset_2fa"})
VERIFY_MSG = "We couldn't verify those details."
PRIORITIES = frozenset({"low", "normal", "high"})


class ToolFailure(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


def _customer(ctx: "ToolContext", customer_id: str):
    customer = ctx.store.get(customer_id)
    if customer is None:
        raise ToolFailure("NOT_FOUND", "No customer with that id.")
    return customer


def verify_identity(ctx: "ToolContext", args: dict, idem: dict) -> dict[str, Any]:
    customer = ctx.store.find_by_email(args["email"])
    if customer is None:
        raise ToolFailure("NOT_FOUND", VERIFY_MSG)
    if customer.card_last4 != args["card_last4"]:
        raise ToolFailure("MISMATCH", VERIFY_MSG)
    if customer.locked:
        raise ToolFailure("LOCKED", "This account is locked.")
    return {"customer_id": customer.customer_id, "name": customer.name}


def get_subscription(ctx: "ToolContext", args: dict, idem: dict) -> dict[str, Any]:
    customer = _customer(ctx, args["customer_id"])
    policy = ctx.engine.tier_policy(customer.tier)
    return {
        "tier": customer.tier,
        "seats": customer.seats,
        "billing_status": customer.billing_status,
        "price_usd_month": policy.price_usd_month,
    }


def get_contract(ctx: "ToolContext", args: dict, idem: dict) -> dict[str, Any]:
    customer = _customer(ctx, args["customer_id"])
    contract = customer.contract
    policy = ctx.engine.tier_policy(customer.tier)
    return {
        "status": contract.status,
        "start_date": contract.start_date.isoformat(),
        "end_date": contract.end_date.isoformat(),
        "renewal_date": contract.renewal_date.isoformat() if contract.renewal_date else None,
        "cancel_at_period_end": contract.cancel_at_period_end,
        "notice_days": policy.cancel_notice_days,
    }


def list_invoices(ctx: "ToolContext", args: dict, idem: dict) -> dict[str, Any]:
    customer = _customer(ctx, args["customer_id"])
    newest_first = sorted(customer.invoices, key=lambda i: i.date, reverse=True)
    return {"invoices": [
        {
            "invoice_id": inv.invoice_id,
            "amount_usd": str(inv.amount_usd),
            "date": inv.date.isoformat(),
            "status": inv.status,
            "refunded": inv.refunded,
        }
        for inv in newest_first
    ]}


def fetch_tier_docs(ctx: "ToolContext", args: dict, idem: dict) -> dict[str, Any]:
    hits = ctx.retriever.search(args["query"], k=int(args.get("k", 3)), tier=args["tier"])
    return {"chunks": [
        {
            "chunk_id": hit.chunk.chunk_id,
            "doc_id": hit.chunk.doc_id,
            "title": hit.chunk.title,
            "tier": hit.chunk.tier,
            "text": hit.chunk.text,
            "score": round(hit.score, 6),
        }
        for hit in hits
    ]}


def execute_action(ctx: "ToolContext", args: dict, idem: dict) -> dict[str, Any]:
    key = args["idempotency_key"]
    if key in idem:
        return {**idem[key], "replayed": True}

    action = args["action"]
    if action not in ACTIONS:
        raise ToolFailure("NOT_ALLOWED", "That action is not supported.")
    customer = _customer(ctx, args["customer_id"])
    params = args["params"]
    status = customer.contract.status

    if action == "refund":
        invoice = next((i for i in customer.invoices if i.invoice_id == params.get("invoice_id")), None)
        if invoice is None:
            raise ToolFailure("NOT_ALLOWED", "That invoice is not on this account.")
        decision = ctx.engine.refund(tier=customer.tier, contract_status=status, invoice=invoice)
        if not decision.allowed:
            raise ToolFailure("NOT_ALLOWED", decision.reason)
        ctx.store.mark_refunded(customer.customer_id, invoice.invoice_id)
        summary = f"Refunded ${invoice.amount_usd} for {invoice.invoice_id}."
    elif action == "cancel_subscription":
        decision = ctx.engine.cancel(tier=customer.tier, contract_status=status)
        if not decision.allowed:
            raise ToolFailure("NOT_ALLOWED", decision.reason)
        ctx.store.set_cancel_at_period_end(customer.customer_id)
        summary = "Your subscription will end at the close of the current billing period."
    elif action == "change_plan":
        target = params.get("target_tier")
        if not isinstance(target, str):
            raise ToolFailure("NOT_ALLOWED", "Which plan would you like?")
        decision = ctx.engine.plan_change(current_tier=customer.tier, target_tier=target,
                                          contract_status=status)
        if not decision.allowed:
            raise ToolFailure("NOT_ALLOWED", decision.reason)
        ctx.store.set_tier(customer.customer_id, target)
        summary = f"Your plan is now {target}."
    else:  # reset_2fa
        decision = ctx.engine.reset_2fa(tier=customer.tier, contract_status=status)
        if not decision.allowed:
            raise ToolFailure("NOT_ALLOWED", decision.reason)
        summary = "Two-factor authentication has been reset."

    confirmation_id = "CONF-" + hashlib.sha1(key.encode()).hexdigest()[:8].upper()
    result = {
        "confirmation_id": confirmation_id,
        "action": action,
        "status": "completed",
        "summary": summary,
        "replayed": False,
    }
    idem[key] = result
    return result


def get_service_status(ctx: "ToolContext", args: dict, idem: dict) -> dict[str, Any]:
    """Public system status (no customer data). Empty config means everything is operational."""
    status = ctx.status or {}
    components = [
        {"name": c["name"], "state": c.get("state", "operational"), "note": c.get("note")}
        for c in status.get("components", [])
    ]
    incidents = [
        {"title": i["title"], "state": i.get("state", "investigating"), "update": i.get("update")}
        for i in status.get("incidents", [])
    ]
    worst = "operational"
    for c in components:
        if c["state"] == "outage" or (c["state"] == "degraded" and worst == "operational"):
            worst = c["state"]
    history = [
        {"title": h["title"], "date": str(h["date"]), "duration": h.get("duration"), "summary": h.get("summary")}
        for h in status.get("history", [])[:10]
    ]
    return {"overall": worst, "components": components, "incidents": incidents, "history": history,
            "updated": status.get("updated")}


def schedule_callback(ctx: "ToolContext", args: dict, idem: dict) -> dict[str, Any]:
    """Book a call from a support agent: a ticket with the time window, once per idempotency key."""
    key = args["idempotency_key"]
    if key in idem:
        return {**idem[key], "replayed": True}
    customer = _customer(ctx, args["customer_id"])
    open_calls = [t for t in ctx.store.tickets
                  if t.customer_id == customer.customer_id and t.reason == "callback"]
    if len(open_calls) >= 2:
        raise ToolFailure("NOT_ALLOWED", "You already have two calls booked. A support agent will be in touch.")
    ticket = ctx.store.add_ticket(customer_id=customer.customer_id, reason="callback",
                                  summary=f"Call {customer.name}: {args['slot_label']}", priority="normal")
    result = {"ticket_id": ticket.ticket_id, "slot_label": args["slot_label"], "replayed": False}
    idem[key] = result
    return result


def create_ticket(ctx: "ToolContext", args: dict, idem: dict) -> dict[str, Any]:
    priority = args.get("priority", "normal")
    if priority not in PRIORITIES:
        raise ToolFailure("INVALID_ARGS", "priority must be low, normal or high")
    ticket = ctx.store.add_ticket(
        customer_id=args.get("customer_id"),
        reason=args["reason"],
        summary=args["summary"],
        priority=priority,
    )
    return {"ticket_id": ticket.ticket_id}


def update_ticket(ctx: "ToolContext", args: dict, idem: dict) -> dict[str, Any]:
    if not ctx.store.add_ticket_note(args["ticket_id"], args["note"]):
        raise ToolFailure("NOT_FOUND", "That ticket does not exist.")
    return {"ticket_id": args["ticket_id"]}


IMPLS: dict[str, Callable[..., dict[str, Any]]] = {
    "verify_identity": verify_identity,
    "get_subscription": get_subscription,
    "get_contract": get_contract,
    "list_invoices": list_invoices,
    "fetch_tier_docs": fetch_tier_docs,
    "execute_action": execute_action,
    "create_ticket": create_ticket,
    "update_ticket": update_ticket,
    "get_service_status": get_service_status,
    "schedule_callback": schedule_callback,
}

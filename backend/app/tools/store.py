"""In-memory customer store loaded from data/customers.json."""
from __future__ import annotations

import json
from pathlib import Path

from app.domain import Customer, Ticket

MAX_TICKET_CHARS = 2000


class CustomerStore:
    def __init__(self, customers: list[Customer]) -> None:
        self._customers: dict[str, Customer] = {c.customer_id: c for c in customers}
        self._order: list[str] = [c.customer_id for c in customers]
        self.tickets: list[Ticket] = []
        self._start = [c.model_copy(deep=True) for c in customers]

    @classmethod
    def from_json(cls, path: Path) -> "CustomerStore":
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls([Customer.model_validate(item) for item in raw["customers"]])

    def reset(self) -> None:
        """Put the demo data back as it started, and delete all tickets."""
        self._customers = {c.customer_id: c.model_copy(deep=True) for c in self._start}
        self.tickets = []

    def get(self, customer_id: str) -> Customer | None:
        return self._customers.get(customer_id)

    def find_by_email(self, email: str) -> Customer | None:
        wanted = email.strip().lower()
        for cid in self._order:
            if self._customers[cid].email.lower() == wanted:
                return self._customers[cid]
        return None

    def mark_refunded(self, customer_id: str, invoice_id: str) -> None:
        for invoice in self._customers[customer_id].invoices:
            if invoice.invoice_id == invoice_id:
                invoice.refunded = True

    def set_tier(self, customer_id: str, tier: str) -> None:
        self._customers[customer_id].tier = tier

    def set_cancel_at_period_end(self, customer_id: str) -> None:
        self._customers[customer_id].contract.cancel_at_period_end = True

    def add_ticket(self, customer_id: str | None, reason: str, summary: str,
                   priority: str = "normal") -> Ticket:
        ticket = Ticket(
            ticket_id=f"TCK-{len(self.tickets) + 1:04d}",
            customer_id=customer_id,
            reason=reason,
            summary=summary,
            priority=priority,
        )
        self.tickets.append(ticket)
        return ticket

    def add_ticket_note(self, ticket_id: str, note: str) -> bool:
        for ticket in self.tickets:
            if ticket.ticket_id == ticket_id:
                ticket.summary = f"{ticket.summary} {note}"[:MAX_TICKET_CHARS]
                return True
        return False

    def list_personas(self) -> list[dict]:
        """The demo sign-in picker: featured customers only (all of them if none is featured)."""
        everyone = [self._customers[cid] for cid in self._order]
        shown = [c for c in everyone if c.featured] or everyone
        return [
            {
                "customer_id": c.customer_id,
                "name": c.name,
                "email": c.email,
                "tier": c.tier,
                "card_last4": c.card_last4,
            }
            for c in shown
        ]

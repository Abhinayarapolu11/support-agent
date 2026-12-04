"""Domain models shared across the app."""
from __future__ import annotations

import time
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

Tier = Literal["free", "pro", "enterprise"]
TIER_ORDER: dict[str, int] = {"free": 0, "pro": 1, "enterprise": 2}


class Invoice(BaseModel):
    invoice_id: str
    amount_usd: Decimal
    date: date
    status: Literal["paid", "unpaid", "void"]
    refunded: bool = False


class Contract(BaseModel):
    status: Literal["active", "past_due", "expired"]
    start_date: date
    end_date: date
    renewal_date: date | None = None
    cancel_at_period_end: bool = False


class Customer(BaseModel):
    customer_id: str
    name: str
    email: str
    card_last4: str
    tier: Tier
    seats: int
    billing_status: Literal["ok", "past_due"]
    locked: bool = False
    contract: Contract
    invoices: list[Invoice] = []
    featured: bool = False      # shown in the demo sign-in picker


class Ticket(BaseModel):
    ticket_id: str
    customer_id: str | None
    reason: str
    summary: str
    priority: Literal["low", "normal", "high"] = "normal"
    created_at: float = Field(default_factory=time.time)

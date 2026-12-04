"""Policy book models; the shape of data/policies.yaml."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from app.domain import Tier


class Company(BaseModel):
    name: str
    product: str
    support_email: str
    support_hours: str


class TierPolicy(BaseModel):
    name: Tier
    display_name: str
    price_usd_month: int | None
    seats_max: int | None
    refund_window_days: int
    refund_cap_usd: int
    refund_approval_over_usd: int | None
    sla_first_response_hours: int
    uptime_sla_pct: float | None
    channels: list[str]
    cancel_notice_days: int
    self_serve_2fa_reset: bool
    data_export: list[str]


class DocSpec(BaseModel):
    doc_id: str
    title: str
    tier: Literal["all", "free", "pro", "enterprise"]
    topic: str
    body: str


class PolicyBook(BaseModel):
    company: Company
    tiers: dict[str, TierPolicy]
    docs: list[DocSpec]

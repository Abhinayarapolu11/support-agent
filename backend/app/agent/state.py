"""Session state models shared by chat and voice."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ActionName = Literal["refund", "cancel_subscription", "change_plan", "reset_2fa"]


class Message(BaseModel):
    role: Literal["user", "assistant"]
    text: str
    mode: Literal["chat", "voice"]
    ts: float
    truncated: bool = False
    source: str | None = None
    citations: list[dict] = Field(default_factory=list)


class PendingAction(BaseModel):
    action_id: str
    action: ActionName
    params: dict
    summary: str
    created_at: float = 0.0            # confirmations expire (guardrail)


class PlanStep(BaseModel):
    intent: str
    params: dict = Field(default_factory=dict)


class Confirm(BaseModel):
    action_id: str
    approve: bool


class SessionState(BaseModel):
    session_id: str
    created_at: float
    verified_customer_id: str | None = None
    verified_email: str | None = None
    customer_name: str | None = None
    verification_failures: int = 0
    locked: bool = False
    tier: str | None = None
    contract_status: str | None = None
    active_intent: str | None = None
    slots: dict[str, str] = Field(default_factory=dict)
    pending_action: PendingAction | None = None
    queue: list[PlanStep] = Field(default_factory=list)
    escalated: bool = False
    ticket_id: str | None = None
    question_ticket: str | None = None     # holds every question the agent could not answer
    contact_ticket: str | None = None      # waiting for an email address to reply to
    history: list[Message] = Field(default_factory=list)
    # guardrails
    turn_times: list[float] = Field(default_factory=list)
    actions_done: int = 0
    refunded_usd: str = "0"
    abuse_strikes: int = 0
    guard_trips: dict[str, int] = Field(default_factory=dict)
    # customer feedback ("Did this solve it?")
    feedback: list[dict] = Field(default_factory=list)

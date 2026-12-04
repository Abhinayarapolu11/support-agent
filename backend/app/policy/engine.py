"""Deterministic policy rules: refunds, cancellations, plan changes, 2FA resets."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal

from app.domain import TIER_ORDER, Invoice
from app.policy.models import PolicyBook, TierPolicy


@dataclass
class Decision:
    outcome: Literal["allowed", "requires_approval", "denied"]
    reason_code: str
    reason: str
    policy_doc_id: str | None
    data: dict = field(default_factory=dict)

    @property
    def allowed(self) -> bool:
        return self.outcome == "allowed"


class PolicyEngine:
    def __init__(self, book: PolicyBook, today: date) -> None:
        self._book = book
        self._today = today

    def _tier(self, tier: str) -> TierPolicy:
        return self._book.tiers[tier]

    def tier_policy(self, tier: str) -> TierPolicy:
        """Public read-only accessor used by the tools."""
        return self._tier(tier)

    # ------------------------------------------------------------------ refund

    def refund(self, *, tier: str, contract_status: str, invoice: Invoice) -> Decision:
        p = self._tier(tier)
        age = (self._today - invoice.date).days
        amount = invoice.amount_usd
        doc = f"refunds-{tier}"
        data = {
            "invoice_id": invoice.invoice_id,
            "amount_usd": str(amount),
            "age_days": age,
            "window_days": p.refund_window_days,
        }

        if contract_status != "active":
            if contract_status == "past_due":
                return Decision("denied", "CONTRACT_NOT_ACTIVE",
                                "Your account is past due, so refunds are on hold until the balance is paid.",
                                "billing-past-due", data)
            return Decision("denied", "CONTRACT_NOT_ACTIVE",
                            "Your contract has ended, so refunds are not available.",
                            "refunds-overview", data)
        if p.refund_window_days == 0:
            return Decision("denied", "FREE_TIER_NO_REFUNDS",
                            f"The {p.display_name} plan has no charges, so there is nothing to refund.",
                            "free-limits", data)
        if invoice.status != "paid":
            return Decision("denied", "INVOICE_NOT_PAID",
                            f"Invoice {invoice.invoice_id} has not been paid, so it cannot be refunded.",
                            "invoices-billing", data)
        if invoice.refunded:
            return Decision("denied", "ALREADY_REFUNDED",
                            f"Invoice {invoice.invoice_id} has already been refunded.",
                            "refunds-overview", data)
        if age > p.refund_window_days:
            return Decision("denied", "OUTSIDE_WINDOW",
                            f"{p.display_name} refunds must be requested within {p.refund_window_days} days "
                            f"of the invoice date. This invoice is {age} days old.",
                            doc, data)
        if amount > Decimal(p.refund_cap_usd):
            return Decision("denied", "OVER_CAP",
                            f"The {p.display_name} refund limit is ${p.refund_cap_usd} per refund.",
                            doc, data)
        if p.refund_approval_over_usd is not None and amount > Decimal(p.refund_approval_over_usd):
            return Decision("requires_approval", "NEEDS_APPROVAL",
                            f"Refunds over ${p.refund_approval_over_usd} need approval from our billing team.",
                            doc, data)
        return Decision("allowed", "OK",
                        f"Invoice {invoice.invoice_id} for ${amount} is eligible for a refund.",
                        doc, data)

    # ------------------------------------------------------------------ cancel

    def cancel(self, *, tier: str, contract_status: str) -> Decision:
        p = self._tier(tier)
        balance_due = contract_status == "past_due"
        data = {"notice_days": p.cancel_notice_days, "balance_due": balance_due}
        if contract_status == "expired":
            return Decision("denied", "ALREADY_ENDED",
                            "Your subscription has already ended.", "cancellation", data)
        reason = "Your subscription can be cancelled."
        if p.cancel_notice_days > 0:
            reason += f" Cancelling needs {p.cancel_notice_days} days of notice."
        if balance_due:
            reason += " Any past-due balance must still be paid."
        return Decision("allowed", "OK", reason, "cancellation", data)

    # ------------------------------------------------------------------ plan change

    def plan_change(self, *, current_tier: str, target_tier: str, contract_status: str) -> Decision:
        doc = "plan-changes"
        data: dict = {}
        if target_tier in TIER_ORDER and target_tier != current_tier:
            upgrade = TIER_ORDER[target_tier] > TIER_ORDER[current_tier]
            data = {
                "direction": "upgrade" if upgrade else "downgrade",
                "effective": "immediate" if upgrade else "end_of_period",
            }

        if target_tier not in TIER_ORDER:
            return Decision("denied", "UNKNOWN_PLAN", f"There is no {target_tier} plan.", doc, data)
        if target_tier == current_tier:
            return Decision("denied", "SAME_PLAN", "You are already on that plan.", doc, data)
        if contract_status == "expired":
            return Decision("denied", "CONTRACT_NOT_ACTIVE",
                            "Your contract has ended, so you cannot change plans.", doc, data)
        if contract_status == "past_due":
            return Decision("denied", "PAST_DUE",
                            "Your account is past due. Please pay the balance before changing plans.",
                            doc, data)
        if "enterprise" in (current_tier, target_tier):
            return Decision("requires_approval", "ENTERPRISE_CHANGE",
                            "Moving to or from Enterprise is handled by our sales team.", doc, data)
        return Decision("allowed", "OK",
                        f"Your plan will change to {self._tier(target_tier).display_name}.", doc, data)

    # ------------------------------------------------------------------ 2FA

    def reset_2fa(self, *, tier: str, contract_status: str) -> Decision:
        p = self._tier(tier)
        if not p.self_serve_2fa_reset:
            return Decision("requires_approval", "ADMIN_APPROVAL",
                            "On your plan, a two-factor reset needs approval from your workspace admin.",
                            "2fa-reset")
        return Decision("allowed", "OK",
                        "We can reset two-factor authentication after verifying your identity.",
                        "2fa-reset")

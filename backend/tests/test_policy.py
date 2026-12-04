"""Policy book, rendered docs, rules engine."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
import yaml

from helpers import DATA

TODAY = date(2026, 12, 1)


def test_load_policies(book):
    assert set(book.tiers) == {"free", "pro", "enterprise"}
    assert book.tiers["pro"].refund_window_days == 14
    assert book.tiers["enterprise"].refund_approval_over_usd == 2000
    ids = [d.doc_id for d in book.docs]
    assert len(ids) == len(set(ids)) >= 15


@pytest.mark.parametrize("mutate", [
    lambda d: d["docs"].append(dict(d["docs"][0])),          # duplicate doc id
    lambda d: d["tiers"].pop("free"),                         # missing tier
    lambda d: d["tiers"]["pro"].__setitem__("name", "free"),  # name != key
])
def test_loader_rejects_bad_books(tmp_path, mutate):
    from app.policy.loader import load_policies

    data = yaml.safe_load((DATA / "policies.yaml").read_text(encoding="utf-8"))
    mutate(data)
    path = tmp_path / "p.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError):
        load_policies(path)


def test_render_docs(rendered_docs, book):
    by_id = {d.doc_id: d for d in rendered_docs}
    assert len(rendered_docs) == len(book.docs)
    for d in rendered_docs:
        assert d.markdown.startswith(f"# {d.title}\n\n")
        assert "{{" not in d.markdown and "}}" not in d.markdown
    assert "14 days" in by_id["refunds-pro"].markdown and "$500" in by_id["refunds-pro"].markdown
    ent = by_id["refunds-enterprise"].markdown
    assert "30 days" in ent and "$5000" in ent and "$2000" in ent
    assert "30 days" in by_id["cancellation"].markdown
    assert "$29" in by_id["pricing-tiers"].markdown
    assert "99.9%" in by_id["sla-support"].markdown and "Monday to Friday" in by_id["sla-support"].markdown


def test_render_unknown_placeholder_raises(book):
    from app.policy.models import DocSpec
    from app.policy.render_docs import render_docs

    bad = book.model_copy(deep=True)
    bad.docs = [DocSpec(doc_id="x", title="X", tier="all", topic="t", body="{{ tiers.pro.nope }}")]
    with pytest.raises(Exception):
        render_docs(bad)


def test_write_docs(tmp_path, rendered_docs):
    from app.policy.render_docs import write_docs

    paths = write_docs(rendered_docs, tmp_path)
    assert len(paths) == len(rendered_docs)
    text = (tmp_path / "refunds-pro.md").read_text(encoding="utf-8")
    assert text.startswith("---\ndoc_id: refunds-pro\ntitle: Refunds on the Pro plan\ntier: pro\ntopic: refunds\n---\n")
    assert "\n---\n# Refunds on the Pro plan\n" in text


# ------------------------------------------------------------------ engine

def inv(days_ago, amount="29.00", status="paid", refunded=False):
    from app.domain import Invoice

    return Invoice(invoice_id="INV-99999", amount_usd=Decimal(amount),
                   date=TODAY - timedelta(days=days_ago), status=status, refunded=refunded)


@pytest.mark.parametrize("tier,status,invoice_args,outcome,code,doc", [
    ("pro", "active", dict(days_ago=6), "allowed", "OK", "refunds-pro"),
    ("pro", "active", dict(days_ago=14), "allowed", "OK", "refunds-pro"),
    ("pro", "active", dict(days_ago=15), "denied", "OUTSIDE_WINDOW", "refunds-pro"),
    ("pro", "past_due", dict(days_ago=3), "denied", "CONTRACT_NOT_ACTIVE", "billing-past-due"),
    ("pro", "past_due", dict(days_ago=3, status="unpaid"), "denied", "CONTRACT_NOT_ACTIVE", "billing-past-due"),
    ("pro", "expired", dict(days_ago=3), "denied", "CONTRACT_NOT_ACTIVE", "refunds-overview"),
    ("free", "active", dict(days_ago=1), "denied", "FREE_TIER_NO_REFUNDS", "free-limits"),
    ("pro", "active", dict(days_ago=1, status="unpaid"), "denied", "INVOICE_NOT_PAID", "invoices-billing"),
    ("pro", "active", dict(days_ago=1, refunded=True), "denied", "ALREADY_REFUNDED", "refunds-overview"),
    ("pro", "active", dict(days_ago=1, amount="600"), "denied", "OVER_CAP", "refunds-pro"),
    ("enterprise", "active", dict(days_ago=11, amount="2400"), "requires_approval", "NEEDS_APPROVAL", "refunds-enterprise"),
    ("enterprise", "active", dict(days_ago=11, amount="2000"), "allowed", "OK", "refunds-enterprise"),
    ("enterprise", "active", dict(days_ago=21, amount="6000"), "denied", "OVER_CAP", "refunds-enterprise"),
    ("enterprise", "active", dict(days_ago=31, amount="100"), "denied", "OUTSIDE_WINDOW", "refunds-enterprise"),
])
def test_refund_matrix(engine, tier, status, invoice_args, outcome, code, doc):
    d = engine.refund(tier=tier, contract_status=status, invoice=inv(**invoice_args))
    assert (d.outcome, d.reason_code, d.policy_doc_id) == (outcome, code, doc)
    assert d.allowed == (outcome == "allowed")
    assert d.reason


def test_refund_reason_and_data(engine):
    d = engine.refund(tier="pro", contract_status="active", invoice=inv(15))
    assert "14" in d.reason
    assert d.data == {"invoice_id": "INV-99999", "amount_usd": "29.00", "age_days": 15, "window_days": 14}
    past_due = engine.refund(tier="pro", contract_status="past_due", invoice=inv(1))
    assert "past due" in past_due.reason.lower()


def test_cancel(engine):
    assert engine.cancel(tier="pro", contract_status="expired").reason_code == "ALREADY_ENDED"
    ent = engine.cancel(tier="enterprise", contract_status="active")
    assert ent.allowed and ent.data == {"notice_days": 30, "balance_due": False} and "30" in ent.reason
    pd = engine.cancel(tier="pro", contract_status="past_due")
    assert pd.allowed and pd.data["balance_due"] is True and pd.policy_doc_id == "cancellation"


@pytest.mark.parametrize("cur,target,status,outcome,code,direction", [
    ("pro", "pro", "active", "denied", "SAME_PLAN", None),
    ("pro", "gold", "active", "denied", "UNKNOWN_PLAN", None),
    ("pro", "free", "expired", "denied", "CONTRACT_NOT_ACTIVE", "downgrade"),
    ("pro", "free", "past_due", "denied", "PAST_DUE", "downgrade"),
    ("pro", "enterprise", "active", "requires_approval", "ENTERPRISE_CHANGE", "upgrade"),
    ("enterprise", "pro", "active", "requires_approval", "ENTERPRISE_CHANGE", "downgrade"),
    ("pro", "free", "active", "allowed", "OK", "downgrade"),
    ("free", "pro", "active", "allowed", "OK", "upgrade"),
])
def test_plan_change(engine, cur, target, status, outcome, code, direction):
    d = engine.plan_change(current_tier=cur, target_tier=target, contract_status=status)
    assert (d.outcome, d.reason_code, d.policy_doc_id) == (outcome, code, "plan-changes")
    if direction:
        assert d.data["direction"] == direction
        assert d.data["effective"] == ("immediate" if direction == "upgrade" else "end_of_period")


def test_reset_2fa(engine):
    assert engine.reset_2fa(tier="enterprise", contract_status="active").reason_code == "ADMIN_APPROVAL"
    assert engine.reset_2fa(tier="enterprise", contract_status="active").outcome == "requires_approval"
    assert engine.reset_2fa(tier="pro", contract_status="expired").allowed
    assert engine.reset_2fa(tier="free", contract_status="active").policy_doc_id == "2fa-reset"
